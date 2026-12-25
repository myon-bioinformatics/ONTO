"""Measure optional document-TF saturation against the existing QueRyu corpus.

Evaluation only: no runtime caller changes and no threshold calibration. Aoi
supplies the cycle directory explicitly; QueRyu supplies its existing loader
and 35 question fixture (both at main). The fixture blob check prevents silent test-set drift.
"""
from __future__ import annotations

import argparse
import json
import statistics
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ontolib import knowledgegraph as kg

QUESTIONS_BLOB = "5f734aae4843ec572cf06ba98333ecb8a406b1ba"
CONFIGS = (
    (48, (2, 3), None),
    (128, (2,), None),
    (48, (2, 3), 1),
    (48, (2,), 1),
    (64, (2,), 1),
    (48, (2,), 2),
    (64, (2,), 2),
    (128, (2,), 1),
)


def _sha(root: Path) -> str:
    return subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=root, text=True
    ).strip()


def _fixture_sha(path: Path, cwd: Path) -> str:
    return subprocess.check_output(
        ["git", "hash-object", str(path.resolve())], cwd=cwd, text=True
    ).strip()


def load_cases_and_docs(queryu_root: Path, results: Path, *, strict: bool = True):
    # Reuse QueRyu's public fixture/loader rather than reimplementing the Aoi schema.
    import importlib.util
    path = queryu_root / "queryulib" / "suggest.py"
    if str(queryu_root) not in sys.path:  # suggest.py imports QueRyu's own root module (queryu.py)
        sys.path.insert(0, str(queryu_root))
    spec = importlib.util.spec_from_file_location("onto_evaluation_suggest", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    docs = module.load_docs(results)
    fixture = queryu_root / "tests" / "fixtures" / "id_suggest_questions.jsonl"
    cases = [json.loads(line) for line in fixture.read_text(encoding="utf-8").splitlines()
             if line.strip()]
    if strict and (len(docs), len(cases)) != (145, 35):
        raise ValueError(f"inputs should be 145 documents and 35 questions; got {len(docs)}, {len(cases)}")
    if len(dict(docs)) != len(docs):
        raise ValueError("duplicate document IDs")
    return docs, cases, module


def validate_inputs(queryu_root: Path) -> None:
    """The reviewed question fixture; QueRyu and Aoi themselves follow main."""
    fixture = queryu_root / "tests" / "fixtures" / "id_suggest_questions.jsonl"
    got = _fixture_sha(fixture, queryu_root)
    if got != QUESTIONS_BLOB:
        raise ValueError(f"question fixture drift: {got}")


def _json_bytes(data) -> int:
    return len(json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def evaluate(queryu_root: Path, results: Path, *, repeats: int = 3, aoi_root: Path | None = None) -> dict:
    if repeats < 1:
        raise ValueError("repeats must be positive")
    docs, cases, suggest = load_cases_and_docs(queryu_root, results)
    ids = set(dict(docs))
    comparable = [c for c in cases if c["type"] == "paraphrase" and c["expect"] in ids]
    missing = [c["expect"] for c in cases if c["type"] == "paraphrase" and c["expect"] not in ids]
    explicit = [c for c in cases if c["type"] == "explicit"]
    outside = [c for c in cases if c["type"] in (
        "negative", "negative_unregistered", "part7_unregistered")]
    if len(comparable) != 14 or len(missing) != 9 or len(explicit) != 4 or len(outside) != 7:
        raise ValueError("question category contract changed")
    exact_id = sum(suggest.written_id(c["q"]) == c["expect"] for c in explicit)
    variants = {}

    for keep, sizes, cap in CONFIGS:
        builds = []
        for _ in range(repeats):
            begin = time.perf_counter()
            index = kg.vector_index(dict(docs), keep=keep, sizes=sizes, doc_tf_cap=cap)
            builds.append((time.perf_counter() - begin) * 1000)
        first = {}
        timings = []
        for rep in range(repeats):
            for case in cases:
                begin = time.perf_counter()
                rank = kg.search(index, case["q"], k=5)
                timings.append((time.perf_counter() - begin) * 1000)
                if rep == 0:
                    first[id(case)] = rank
        positions = {}
        for c in comparable:
            ranked = [ident for ident, _ in first[id(c)]]
            target = c["expect"]
            positions[target] = ranked.index(target) + 1 if target in ranked else None
        e25 = next(c for c in comparable if c["expect"] == "E25")
        full = [ident for ident, _ in kg.search(index, e25["q"], k=len(docs))]
        variant = {
            "keep": keep,
            "sizes": list(sizes),
            "doc_tf_cap": cap,
            "top1": sum(p == 1 for p in positions.values()),
            "top5": sum(p is not None for p in positions.values()),
            "e25_rank": full.index("E25") + 1 if "E25" in full else None,
            "positions": positions,
            "missing_ids": sorted(k for k, p in positions.items() if p is None),
            "index_json_utf8_bytes": _json_bytes(index),
            "build_median_ms": round(statistics.median(builds), 4),
            "query_median_ms": round(statistics.median(timings), 4),
            "unknown_nonempty": sum(bool(first[id(c)]) for c in outside),
            "unknown_total": len(outside),
            "empty_probe": kg.search(index, ""),
            "unmatched_probe": kg.search(index, "🦄🛸🦄"),
            "cases": [
                {"q": c["q"], "type": c["type"], "expected": c["expect"],
                 "expected_present": c["expect"] in ids if c["expect"] is not None else None,
                 "top5": first[id(c)]}
                for c in cases
            ],
        }
        label = f"keep={keep},sizes={','.join(map(str, sizes))},doc_tf_cap={cap}"
        variants[label] = variant

    baseline = variants["keep=48,sizes=2,3,doc_tf_cap=None"]
    current_caller = variants["keep=128,sizes=2,doc_tf_cap=None"]
    opt_in = variants["keep=48,sizes=2,doc_tf_cap=1"]
    previously_found = {k for k, p in current_caller["positions"].items() if p is not None}
    newly_missing = sorted(k for k in previously_found if opt_in["positions"][k] is None)
    regression = not newly_missing and opt_in["top5"] >= current_caller["top5"]
    complete = (regression and opt_in["top1"] >= current_caller["top1"]
                and opt_in["empty_probe"] == [] and opt_in["unmatched_probe"] == []
                and exact_id == len(explicit))
    return {
        "schema": "onto-document-tf-cap-comparison/1",
        "inputs": {"aoi_sha": _sha(aoi_root) if aoi_root else None, "queryu_sha": _sha(queryu_root),
                   "questions_blob": QUESTIONS_BLOB, "docs": len(docs),
                   "cases": len(cases), "comparable": len(comparable),
                   "missing_targets": missing, "outside": len(outside),
                   "explicit_id": [exact_id, len(explicit)]},
        "variants": variants,
        "candidate_gate": {
            "passes_fixed_fixture": complete,
            "newly_missing": newly_missing,
            "candidate": "keep=48,sizes=2,doc_tf_cap=1",
            "production_ready": False,
            "reason": "Existing 35 questions are not an independent holdout; no no-answer threshold is calibrated",
        },
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--queryu-root", type=Path, required=True)
    parser.add_argument("--aoi-root", type=Path, required=True)
    parser.add_argument("--results", type=Path, required=True)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--verify-inputs", action="store_true", help="check the reviewed question fixture blob")
    parser.add_argument("--assert-fixed-gate", action="store_true")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    if args.verify_inputs:
        validate_inputs(args.queryu_root)
    report = evaluate(args.queryu_root, args.results, repeats=args.repeats, aoi_root=args.aoi_root)
    rendered = json.dumps(report, ensure_ascii=False, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered + "\n", encoding="utf-8")
    else:
        print(rendered)
    if args.assert_fixed_gate and not report["candidate_gate"]["passes_fixed_fixture"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
