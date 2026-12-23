import contextlib
import io
import json
import os
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from pathlib import Path
from unittest.mock import patch

import onto

from _cli import cli_args, run_cli


class Launcher(unittest.TestCase):
    def test_help_and_versions_do_not_load_rdf_or_uv(self):
        for args, name in [([], "onto.py"), (["--help"], "onto.py"), (["exchange", "--help"], "onto exchange"), (["focus", "--help"], "onto.py focus"), (["shacl", "--help"], "onto.py shacl")]:
            result = run_cli(Path(__file__).resolve().parents[1] / "onto.py", *args, python_options=("-S",))
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn(f"usage: {name}", result.stdout)
        with patch.object(onto.shutil, "which", side_effect=AssertionError), contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(onto.main(["versions", "--json"]), 0)
        self.assertEqual(json.loads(out.getvalue())["otl"]["commit"], onto._OTL_COMMIT)

    def test_retired_cli_paths_are_not_public_entry_points(self):
        import ast
        import tomllib
        root = Path(__file__).resolve().parents[1]
        self.assertFalse((root / "ontolib/onto_cli.py").exists())
        self.assertFalse((root / "ontolib/typed_graph.py").exists())
        self.assertFalse((root / "typed_graph.py").exists())
        self.assertFalse((root / "ontolib/graph.py").exists())
        self.assertFalse((root / "graph.py").exists())
        for name in ("ontology", "knowledgegraph", "graph_algorithms"):
            self.assertFalse((root / f"{name}.py").exists())
            self.assertTrue((root / "ontolib" / f"{name}.py").is_file())
        project = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
        self.assertEqual(project["project"]["scripts"], {"onto": "onto:main"})
        self.assertEqual(project["tool"]["setuptools"]["py-modules"], ["onto"])
        for path in ("ontolib/ontology.py", "ontolib/shacl.py"):
            parsed = ast.parse((root / path).read_text(encoding="utf-8"))
            self.assertFalse(any(isinstance(n, ast.If) and "__main__" in ast.unparse(n.test)
                                 for n in parsed.body), path)
        result = run_cli(root / "onto.py", "graph", "--help", python_options=("-S",))
        self.assertEqual(result.returncode, 2)

    def test_exchange_forwards_args_and_keeps_stdout(self):
        args = ["export", "neo4j", "trial", "--format", "json"]
        def run(received, *, prog):
            self.assertEqual(received, args)
            self.assertEqual(prog, "onto exchange")
            print('{"nodes":[],"rels":[]}')
            return 7
        with patch("ontolib.ontology.main", side_effect=run), contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(onto.main(["exchange", *args]), 7)
        self.assertEqual(json.loads(out.getvalue()), {"nodes": [], "rels": []})

    def test_public_cli_and_api_work_without_checkout_helpers(self):
        source = Path(__file__).resolve().parents[1]
        graph = {"nodes": [{"id": "before", "type": "Step"}, {"id": "after", "type": "Step"}],
                 "edges": [{"source": "before", "relation": "next", "target": "after"}]}
        order = {"order": ["before", "after"], "cycle": None}
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "ontolib").mkdir()
            for name in ("onto.py", "ontolib/__init__.py", "ontolib/knowledgegraph.py",
                         "ontolib/ontology.py", "ontolib/graph_algorithms.py", "ontolib/shacl.py"):
                (root / name).write_bytes((source / name).read_bytes())
            result = run_cli(root / "onto.py", "order", "-", cwd=root,
                             python_options=("-E", "-s", "-S"), stdin=json.dumps(graph), timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout), order)
            # 📜 TOON needs vendor/ironmate; without it JSON keeps working and TOON stops with a hint
            for args, stdin in ((("--format", "toon"), json.dumps(graph)), ((), "order[2]: a,b\n")):
                result = run_cli(root / "onto.py", "order", "-", *args, cwd=root,
                                 python_options=("-E", "-s", "-S"), stdin=stdin, timeout=10)
                self.assertEqual((result.returncode, result.stdout), (2, ""))
                self.assertIn("vendor/ironmate", result.stderr)

            inputs = {"nodes": [{"id": n, "type": "Module"} for n in ("入口", "lib", "core")],
                      "edges": [{"source": s, "relation": r, "target": t} for s, r, t in (
                          ("入口", "imports", "core"), ("入口", "declares", "core"),
                          ("入口", "imports", "lib"), ("lib", "imports", "core"),
                          ("入口", "imports", "core"), ("core", "observes", "入口"))]}
            result = run_cli(root / "onto.py", "dependencies", "-", "--relation", "imports",
                             cwd=root, python_options=("-E", "-s", "-S"), stdin=json.dumps(inputs))
            self.assertEqual(result.returncode, 0, result.stderr)
            edge = {"source": "入口", "target": "core"}
            self.assertEqual(json.loads(result.stdout), {
                "relation": "imports", "cycle": None, "duplicates": [dict(edge, count=2)],
                "redundant": [dict(edge, path=["入口", "lib", "core"])]})

            script = (
                "import json, sys\n"
                "sys.path.insert(0, '.')\n"
                "from ontolib import knowledgegraph, ontology, graph_algorithms, shacl\n"
                "from onto import Graph\n"
                "graph = json.load(sys.stdin)\n"
                "typed = Graph()\n"
                "for node in graph['nodes']:\n"
                "    typed.add(node['id'], node['type'])\n"
                "for edge in graph['edges']:\n"
                "    typed.link(edge['source'], edge['relation'], edge['target'])\n"
                "typed.validate()\n"
                "print(json.dumps({'order': graph_algorithms.topological_order(graph['edges']),\n"
                "    'violations': ontology.violations(graph, {'next': (('Step',), 'Step')}),\n"
                "    'reachable': typed.traverse('before'),\n"
                "    'distance': graph_algorithms.dijkstra(typed, 'before')['distance']['after']}))\n"
            )
            result = cli_args.run_command(
                cli_args.Command((sys.executable, "-I", "-S", "-c", script)),
                cwd=root, stdin=json.dumps(graph), timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout),
                             {"order": order, "violations": [], "reachable": ["after"], "distance": 1.0})

    def test_query_engine_uses_only_the_canonical_package(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "graph_query.py").write_text("raise AssertionError('legacy module loaded')\n")
            package = root / "queryulib"
            package.mkdir()
            (package / "__init__.py").write_text("")
            env = {**os.environ, "PYTHONPATH": os.pathsep.join((folder, str(Path(__file__).resolve().parents[1])))}
            script = "from ontolib import ontology; ontology._query_engine()"
            missing = cli_args.run_command(cli_args.Command((sys.executable, "-S", "-c", script)),
                                           cwd=folder, env=env)
            self.assertEqual(missing.returncode, 1, missing.stderr)
            self.assertIn("requires QueRyu queryulib.graph_query", missing.stderr)
            self.assertNotIn("legacy module loaded", missing.stderr)
            (package / "graph_query.py").write_text("MARKER = True\n")
            result = cli_args.run_command(
                cli_args.Command((sys.executable, "-S", "-c",
                                   "import sys; from ontolib import ontology; engine = ontology._query_engine(); "
                                  "assert engine.__name__ == 'queryulib.graph_query' and engine.MARKER; "
                                  "assert 'graph_query' not in sys.modules")),
                cwd=folder, env=env)
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_exact_child_dispatch_inherits_offline_and_streams(self):
        pin = "git+https://github.com/myon-bioinformatics/OnTautoLogy.git@2c0d12bdcb80258c261bf13849728b9a6891bde3"
        for args, source in [(["--help"], pin), (["entails", "-"], pin),
                             (["entails", "-", "--ttl"], "ontautology[exchange] @ " + pin),
                             (["exchange", "export", "neo4j", "space scope", "out.json"], "ontautology[exchange] @ " + pin)]:
            def run(argv, **kwargs):
                self.assertEqual(argv, ["/bin/uv", "tool", "run", "--from", source, "ontautology", *args])
                self.assertEqual(kwargs, {"check": False})
                self.assertEqual(os.environ["UV_OFFLINE"], "1")
                return subprocess.CompletedProcess(argv, 9)
            with self.subTest(args=args), patch.dict(os.environ, UV_OFFLINE="1"), patch.object(
                onto.shutil, "which", return_value="/bin/uv"
            ), patch.object(onto.subprocess, "run", side_effect=run):
                self.assertEqual(onto.main(["otl", *args]), 9)

    def test_missing_uv_is_reported_on_stderr(self):
        with patch.object(onto.shutil, "which", return_value=None), contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(onto.main(["otl", "--help"]), 127)
        self.assertIn("requires uv", err.getvalue())


if __name__ == "__main__":
    unittest.main()
