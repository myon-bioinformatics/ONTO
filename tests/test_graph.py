"""Canonical typed graph: stdlib-only source and consumer regression contract."""
from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from onto import (
    CycleError, Graph, GraphError, aggregate, dependency_order, execution_conformance,
)

ROOT = Path(__file__).resolve().parents[1]


class TypedGraphContract(unittest.TestCase):
    def graph(self):
        g = Graph()
        for name, kind in (("a", "Form"), ("b", "Form"), ("c", "Candidate"), ("en", "EnglishSource")):
            g.add(name, kind)
        g.link("c", "proposesForm", "a")
        g.link("c", "forSource", "en")
        g.link("a", "follows", "b")
        g.link("a", "follows", "b")
        return g

    def test_types_and_non_overwriting_properties(self):
        g = self.graph()
        g.add("a", "Form", status="pass")
        g.add("a", "Form", status="fail")
        self.assertEqual(g.nodes["a"]["status"], "pass")
        self.assertEqual([x["id"] for x in g.of_type("Form")], ["a", "b"])
        with self.assertRaises(GraphError):
            g.add("a", "Candidate")

    def test_duplicate_edge_and_direction(self):
        g = self.graph()
        self.assertEqual(len(g.edges), 3)
        self.assertEqual(g.out("c"), ["a", "en"])
        self.assertEqual(g.out("c", "forSource"), ["en"])
        self.assertEqual(g.inc("a"), ["c"])
        self.assertEqual(g.in_edges("b"), [("follows", "a")])
        self.assertEqual(g.reverse_index("forSource"), {"en": ["c"]})

    def test_filter_depth_and_invalid_direction(self):
        g = self.graph()
        self.assertEqual(g.traverse("c", ["proposesForm", "follows"]), ["a", "b"])
        self.assertEqual(g.traverse("b", ["follows", "proposesForm"], direction="in"), ["a", "c"])
        self.assertEqual(g.traverse("c", None, max_depth=1), ["a", "en"])
        with self.assertRaises(ValueError):
            g.traverse("c", direction="up")

    def test_dangling_raises(self):
        g = self.graph()
        g.link("c", "rejectedBy", "missing")
        with self.assertRaisesRegex(GraphError, "dangling"):
            g.validate()

    def test_aggregation_and_dependency_cycle(self):
        items = [{"lang": "pt", "status": "pass"}, {"lang": "de", "status": "untested"}, {"lang": "pt", "status": "pass"}]
        result = aggregate(items, "lang", "status")
        self.assertEqual(list(result), ["de", "pt"])
        self.assertEqual(result["pt"]["pass"], 2)
        order = dependency_order({"follow": {"base"}, "derived": {"follow"}})
        self.assertLess(order.index("base"), order.index("follow"))
        self.assertLess(order.index("follow"), order.index("derived"))
        with self.assertRaises(CycleError):
            dependency_order({"a": {"b"}, "b": {"a"}})


    def test_execution_conformance_by_id_and_dependency_not_declaration_order(self):
        g = Graph()
        for name in ("join", "left", "right"):
            g.add(name, "Step")
        g.link("join", "depends", "left")
        g.link("join", "depends", "right")

        def report(*events, verified=()):
            return execution_conformance(
                g, [{"id": nid, "status": status} for nid, status in events],
                step_type="Step", dependency_predicate="depends",
                verified_restorations=verified)

        for a, b in (("left", "right"), ("right", "left")):
            with self.subTest(order=(a, b)):
                result = report((a, "completed"), (b, "completed"), ("join", "completed"))
                self.assertTrue(result["passed"], result)
                self.assertEqual(result["satisfied_ids"], ["join", "left", "right"])
        result = report(("left", "restored"), ("right", "completed"), ("join", "completed"),
                        verified=("left",))
        self.assertTrue(result["passed"], result)
        result = report(("left", "restored"), ("right", "completed"), ("join", "completed"))
        self.assertFalse(result["passed"])
        self.assertEqual([f["kind"] for f in result["findings"]],
                         ["unverified_restoration", "prerequisites_unsatisfied"])
        for events, expected in (
            ((("join", "completed"), ("left", "completed"), ("right", "completed")),
             "prerequisites_unsatisfied"),
            ((("left", "completed"), ("left", "completed")), "duplicate_id"),
            ((("wrong-id", "completed"),), "unexpected_id"),
            ((("left", "failed"),), "failed"),
            ((("left", "skipped"),), "skipped"),
        ):
            with self.subTest(events=events):
                result = report(*events)
                self.assertFalse(result["passed"])
                self.assertEqual(result["findings"][0]["kind"], expected)
        result = report()
        self.assertFalse(result["complete"])
        self.assertFalse(result["passed"])
        self.assertEqual(result["missing_ids"], ["join", "left", "right"])
        with self.assertRaises(ValueError):
            report(("left", "unknown"))
        with self.assertRaises(ValueError):
            report(verified=("unrelated",))
        g.link("left", "depends", "join")
        with self.assertRaises(CycleError):
            report()

    def test_self_contained_implementation_under_isolation(self):
        with tempfile.TemporaryDirectory() as temporary:
            target = Path(temporary) / "onto.py"
            target.write_bytes((ROOT / "onto.py").read_bytes())
            script = (
                "import sys; sys.path.insert(0,'.'); import onto as t; assert 'ontolib' not in sys.modules;"
                "g=t.Graph();g.add('x','Node');g.add('y','Node');g.link('x','child','y');"
                "assert g.traverse('x',['child'])==['y'];"
                "assert t.dependency_order({'y':{'x'}})==['x','y']"
            )
            result = subprocess.run([sys.executable, "-I", "-S", "-c", script],
                                    cwd=temporary, text=True, capture_output=True, timeout=15)
            self.assertEqual(result.returncode, 0, result.stderr)
            help_result = subprocess.run([sys.executable, "-I", "-S", str(target), "--help"],
                                         cwd=temporary, text=True, capture_output=True, timeout=15)
            self.assertEqual(help_result.returncode, 0, help_result.stderr)
            self.assertIn("usage: onto.py", help_result.stdout)
            runpy_result = subprocess.run(
                [sys.executable, "-I", "-S", "-c",
                 "import runpy,sys; api=runpy.run_path('onto.py'); "
                 "g=api['Graph'](); g.add('x','Node'); "
                 "assert 'ontolib' not in sys.modules"],
                cwd=temporary, text=True, capture_output=True, timeout=15)
            self.assertEqual(runpy_result.returncode, 0, runpy_result.stderr)

    def test_optional_graph_formats_in_a_single_file_checkout(self):
        with tempfile.TemporaryDirectory() as temporary:
            target = Path(temporary) / "onto.py"
            target.write_bytes((ROOT / "onto.py").read_bytes())
            script = """
import json
import runpy
from pathlib import Path

api = runpy.run_path("onto.py")
read, dump = api["_read_graph"], api["_dump"]
graph = {"nodes": [{"id": "n"}], "edges": []}
path = Path("graph.json")
path.write_text(json.dumps(graph), encoding="utf-8")
assert read(path) == graph
assert json.loads(dump(graph, "json")) == graph

path.write_text('{"graph": {}}', encoding="utf-8")
for operation, args, message in (
    (read, (path,), "project table definitions"),
    (read, (Path("graph.ttl"),), "read or write RDF graphs"),
    (dump, (graph, "turtle"), "read or write RDF graphs"),
):
    try:
        operation(*args)
    except ValueError as exc:
        assert message in str(exc), str(exc)
    else:
        raise AssertionError(message)
"""
            result = subprocess.run([sys.executable, "-I", "-S", "-c", script],
                                    cwd=temporary, text=True, capture_output=True, timeout=15)
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_ironmate_provider_does_not_leak_between_checkouts(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            relative = Path("vendor/ironmate/ironlib/json_structure.py")
            provider = (ROOT / relative).read_bytes()
            source = (ROOT / "onto.py").read_bytes()
            for name in ("first", "移設 second", "standalone", "broken"):
                checkout = root / name
                checkout.mkdir()
                (checkout / "onto.py").write_bytes(source)
                if name != "standalone":
                    path = checkout / relative
                    path.parent.mkdir(parents=True)
                    path.write_bytes(provider if name != "broken" else b'raise RuntimeError("broken provider")\n')
            script = """
import runpy
import sys
from pathlib import Path

def loader(name):
    return runpy.run_path(str(Path(name) / "onto.py"))["_ironmate"]

first, second, standalone, broken = map(loader, ("first", "移設 second", "standalone", "broken"))
relative = Path("vendor/ironmate/ironlib/json_structure.py")
a = first()
assert a is first()
assert a.parse_json('{"x": 1}') == {"x": 1}
assert standalone() is None
b = second()
assert Path(b.__file__).resolve() == (Path("移設 second") / relative).resolve()
assert b is second()
assert b.parse_json('{"x": 1}') == {"x": 1}
try:
    broken()
except RuntimeError as exc:
    assert str(exc) == "broken provider"
else:
    raise AssertionError("borrowed the previous provider")
assert sys.modules["onto_ironmate_json_structure"] is b
assert Path(first().__file__).resolve() == (Path("first") / relative).resolve()
assert standalone() is None
"""
            result = subprocess.run([sys.executable, "-I", "-S", "-c", script],
                                    cwd=temporary, text=True, capture_output=True, timeout=15)
            self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
