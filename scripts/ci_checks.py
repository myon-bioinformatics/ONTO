"""Declarative CI entry points for ONTO wheel/consumer verification and TF-cap evaluation."""

from __future__ import annotations

import argparse
import glob
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _temp_dir() -> Path:
    return Path(os.environ.get("RUNNER_TEMP") or "/tmp")


def _consumer_dir() -> Path:
    return _temp_dir() / "consumer"


def _consumer_python() -> Path:
    consumer = _consumer_dir()
    win = consumer / "Scripts" / "python.exe"
    return win if win.is_file() else consumer / "bin" / "python"


def _consumer_onto() -> Path:
    consumer = _consumer_dir()
    win = consumer / "Scripts" / "onto.exe"
    return win if win.is_file() else consumer / "bin" / "onto"


def _run(args: list[str], *, cwd: Path = ROOT, stdin_text: str | None = None,
         capture_stdout: bool = False) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        args,
        cwd=cwd,
        input=stdin_text,
        capture_output=capture_stdout,
        text=True,
    )
    if result.returncode != 0:
        if capture_stdout and result.stderr:
            sys.stderr.write(result.stderr)
        raise SystemExit(result.returncode)
    return result


def cmd_consumer_build(root: Path, python_version: str) -> int:
    """Build wheel, create isolated consumer venv, install --no-deps, and run CLI smoke checks."""
    temp_dir = _temp_dir()
    wheels_dir = temp_dir / "wheels"
    if wheels_dir.exists():
        shutil.rmtree(wheels_dir)
    wheels_dir.mkdir(parents=True, exist_ok=True)
    consumer = _consumer_dir()
    if consumer.exists():
        shutil.rmtree(consumer)

    _run(["uv", "build", "--wheel", "--out-dir", str(wheels_dir)], cwd=root)
    wheels = sorted(glob.glob(str(wheels_dir / "*.whl")))
    if not wheels:
        raise SystemExit("No wheel produced by uv build")
    _run(["uv", "venv", "--python", python_version, str(consumer)], cwd=temp_dir)
    py = _consumer_python()
    onto = _consumer_onto()
    _run(["uv", "pip", "install", "--python", str(py), "--no-deps", wheels[0]], cwd=temp_dir)
    _run([str(py), "-I", str(root / "examples/shared_taxonomy.py")], cwd=temp_dir)
    for subcmd in (["--help"], ["exchange", "--help"], ["versions", "--json"], ["otl", "--help"]):
        _run([str(onto), *subcmd], cwd=temp_dir)
    return 0


def cmd_consumer_query(root: Path) -> int:
    """Install optional extras and reviewed queryulib files, then verify SPARQL/RDF query parity."""
    temp_dir = _temp_dir()
    wheels = sorted(glob.glob(str(temp_dir / "wheels" / "*.whl")))
    if not wheels:
        raise SystemExit("Missing built wheel under RUNNER_TEMP/wheels")
    py = _consumer_python()
    onto = _consumer_onto()
    _run(["uv", "pip", "install", "--python", str(py), f"{wheels[0]}[exchange]"], cwd=temp_dir)
    _run(["uv", "pip", "install", "--python", str(py), f"{wheels[0]}[shacl]"], cwd=temp_dir)

    purelib_res = _run([str(py), "-c", "import sysconfig; print(sysconfig.get_path('purelib'))"],
                       cwd=temp_dir, capture_stdout=True)
    pkg_dir = Path(purelib_res.stdout.strip()) / "queryulib"
    pkg_dir.mkdir(parents=True, exist_ok=True)
    for filename in ("__init__.py", "graph_query.py"):
        shutil.copy2(root / ".test-deps/queryu/queryulib" / filename, pkg_dir / filename)

    _run([str(py), "-I", "-c", "import sys; from queryulib import graph_query; assert 'graph_query' not in sys.modules"],
         cwd=temp_dir)
    sample = temp_dir / "sample.nt"
    sample.write_text("<urn:A> <urn:narrower> <urn:B> .\n", encoding="utf-8")
    query = "SELECT ?x WHERE { <urn:A> <urn:narrower> ?x }"
    direct = _run([str(py), "-I", "-m", "ontology", "query", str(sample), query], cwd=temp_dir, capture_stdout=True)
    via_cli = _run([str(onto), "exchange", "query", str(sample), query], cwd=temp_dir, capture_stdout=True)
    if direct.stdout != via_cli.stdout:
        raise SystemExit("exchange query CLI output differed from module output")
    parsed = json.loads(via_cli.stdout)
    assert parsed["results"]["bindings"] == [{"x": {"type": "uri", "value": "urn:B"}}]
    return 0


def cmd_consumer_unittest(root: Path) -> int:
    """Run ONTO unittest suite against the isolated consumer interpreter."""
    py = _consumer_python()
    _run([str(py), "-I", "-m", "unittest", "discover", "-s", str(root / "tests")], cwd=_temp_dir())
    return 0


def cmd_consumer_junit(root: Path) -> int:
    """Install pytest into consumer venv and emit native JUnit XML."""
    temp_dir = _temp_dir()
    py = _consumer_python()
    _run(["uv", "pip", "install", "--python", str(py), "pytest==9.1.1"], cwd=temp_dir)
    junit = root / "reports/consumer.xml"
    junit.parent.mkdir(parents=True, exist_ok=True)
    _run([str(py), "-I", "-m", "pytest", "--import-mode=append", "-q", str(root / "tests"), f"--junitxml={junit}"],
         cwd=temp_dir)
    return 0


def cmd_consumer_entails(root: Path) -> int:
    """Verify installed `onto otl entails` JSON and Turtle outputs inside consumer venv."""
    temp_dir = _temp_dir()
    py = _consumer_python()
    onto = _consumer_onto()
    payload = '{"premises":[["OR",["NOT","cat"],"mammal"],"cat"],"conclusion":"mammal"}\n'
    json_res = _run([str(onto), "otl", "entails", "-"], cwd=temp_dir, stdin_text=payload, capture_stdout=True)
    ttl_res = _run([str(onto), "otl", "entails", "-", "--ttl"], cwd=temp_dir, stdin_text=payload, capture_stdout=True)
    (temp_dir / "entails.json").write_text(json_res.stdout, encoding="utf-8")
    (temp_dir / "entails.ttl").write_text(ttl_res.stdout, encoding="utf-8")
    checker = (
        "import json\n"
        "from pathlib import Path\n"
        "from rdflib import Graph, Namespace, RDF\n"
        "result = json.loads(Path('entails.json').read_text())\n"
        "assert result == {'verdict': 'entailed', 'atoms': ['cat', 'mammal'], 'counterexample': None}\n"
        "ot = Namespace('urn:otl:')\n"
        "graph = Graph().parse('entails.ttl', format='turtle')\n"
        "check, = graph.subjects(RDF.type, ot.InferenceCheck)\n"
        "assert set(graph.objects(check, ot.verdict)) == {ot.entailed}\n"
        "assert len(set(graph.objects(check, ot.premise))) == 2\n"
        "conclusion, = graph.objects(check, ot.conclusion)\n"
        "assert json.loads(str(graph.value(conclusion, ot.rule))) == 'mammal'\n"
    )
    _run([str(py), "-I", "-c", checker], cwd=temp_dir)
    return 0


def cmd_tf_cap_eval(root: Path) -> int:
    """Run pinned lexical TF-cap comparison and publish summary table to GITHUB_STEP_SUMMARY."""
    out_path = root / "reports/document-tf-cap.json"
    _run([
        sys.executable, "-S", str(root / "tests/evaluate_doc_tf_cap.py"),
        "--queryu-root", str(root / ".test-deps/queryu-retention"),
        "--aoi-root", str(root / ".test-deps/aoi-retention"),
        "--results", str(root / ".test-deps/aoi-retention/cycles/c001-chunichi/outputs"),
        "--require-pins", "--assert-fixed-gate", "--repeats", "5",
        "--output", str(out_path),
    ], cwd=root)
    report = json.loads(out_path.read_text(encoding="utf-8"))
    modes = (
        ("ONTO default", "keep=48,sizes=2,3,doc_tf_cap=None"),
        ("QueRyu candidate", "keep=128,sizes=2,doc_tf_cap=None"),
        ("Capped 2-3gram", "keep=48,sizes=2,3,doc_tf_cap=1"),
        ("Capped bigram", "keep=48,sizes=2,doc_tf_cap=1"),
        ("Capped bigram 2", "keep=48,sizes=2,doc_tf_cap=2"),
    )
    summary_file = os.environ.get("GITHUB_STEP_SUMMARY", "").strip()
    if summary_file:
        with open(summary_file, "a", encoding="utf-8") as output:
            output.write("## Optional document TF saturation — pinned evidence\n\n")
            output.write("| Profile | Top-1/14 | Top-5/14 | E25 rank | Build median ms | Search median ms | Compact UTF-8 JSON bytes |\n")
            output.write("| --- | ---: | ---: | ---: | ---: | ---: | ---: |\n")
            for name, key in modes:
                row = report["variants"][key]
                output.write(f'| {name} | {row["top1"]} | {row["top5"]} | {row["e25_rank"]} | {row["build_median_ms"]} | {row["query_median_ms"]} | {row["index_json_utf8_bytes"]} |\n')
            output.write(f'\nFixed fixture gate: **{report["candidate_gate"]["passes_fixed_fixture"]}**; production-ready: **False**.\n')
    print("Measured modes:")
    for name, key in modes:
        row = report["variants"][key]
        print(json.dumps({
            "profile": name,
            "top1": row["top1"],
            "top5": row["top5"],
            "e25_rank": row["e25_rank"],
            "build_ms": row["build_median_ms"],
            "query_ms": row["query_median_ms"],
            "bytes": row["index_json_utf8_bytes"],
            "outside_nonempty": row["unknown_nonempty"],
        }, ensure_ascii=False))
    print("Candidate gate:", report["candidate_gate"])
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    build = sub.add_parser("consumer-build", help="Build wheel and smoke-test isolated consumer CLI.")
    build.add_argument("--python", required=True, help="Target Python version for uv venv.")
    sub.add_parser("consumer-query", help="Install optional extras + queryulib and check RDF query parity.")
    sub.add_parser("consumer-unittest", help="Run unittest against the isolated consumer venv.")
    sub.add_parser("consumer-junit", help="Publish native JUnit from the isolated consumer venv.")
    sub.add_parser("consumer-entails", help="Verify installed onto otl entails JSON and TTL outputs.")
    sub.add_parser("tf-cap-eval", help="Run pinned TF-cap evaluation and publish step summary.")
    args = parser.parse_args(argv)
    if args.command == "consumer-build":
        return cmd_consumer_build(ROOT, args.python)
    if args.command == "consumer-query":
        return cmd_consumer_query(ROOT)
    if args.command == "consumer-unittest":
        return cmd_consumer_unittest(ROOT)
    if args.command == "consumer-junit":
        return cmd_consumer_junit(ROOT)
    if args.command == "consumer-entails":
        return cmd_consumer_entails(ROOT)
    if args.command == "tf-cap-eval":
        return cmd_tf_cap_eval(ROOT)
    raise SystemExit(2)


if __name__ == "__main__":
    raise SystemExit(main())
