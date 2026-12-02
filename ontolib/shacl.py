"""Standards-based SHACL validation at the ONTO boundary.

Only the optional pyshacl engine implements the standard. The adapter never
implements a partial home-made substitute. OWL reasoning and SWRL execution
belong to a separate reasoning layer (OnTautoLogy).
"""
import argparse
import json
import sys
from pathlib import Path

if __package__ in (None, ""):
    _ROOT = str(Path(__file__).resolve().parents[1])
    if _ROOT not in sys.path:
        sys.path.insert(0, _ROOT)


def check(data_graph, shapes_graph, *, inference="none"):
    """Run SHACL Core using an explicitly installed engine; return a JSON report.

    The data graph is checked as supplied: no default OWL imports or inference.
    pyshacl (and rdflib) are opt-in dependencies, not needed for ONTO graphs.
    """
    if inference not in {"none", "rdfs", "owlrl", "both"}:
        raise ValueError("inference must be one of none, rdfs, owlrl, both")
    try:
        from pyshacl import validate
    except ModuleNotFoundError as exc:
        if exc.name != "pyshacl":
            raise
        raise RuntimeError("Install onto-shared[shacl] for standards-based SHACL validation") from exc
    from rdflib.namespace import RDF, SH

    conforms, report_graph, _ = validate(
        data_graph=data_graph,
        shacl_graph=shapes_graph,
        inference=inference,
        advanced=False,
        do_owl_imports=False,
        abort_on_first=False,
    )
    reports = set(report_graph.subjects(RDF.type, SH.ValidationReport))
    if len(reports) != 1:
        raise ValueError("SHACL engine must return one sh:ValidationReport")
    report, = reports
    marked = set(report_graph.objects(report, SH.conforms))
    if len(marked) != 1 or bool(next(iter(marked)).toPython()) != bool(conforms):
        raise ValueError("SHACL engine report contradicts sh:conforms")
    rows = []
    fields = {
        "focus": SH.focusNode,
        "path": SH.resultPath,
        "severity": SH.resultSeverity,
        "component": SH.sourceConstraintComponent,
        "value": SH.value,
        "message": SH.resultMessage,
    }
    for result in report_graph.objects(report, SH.result):
        row = {}
        for name, predicate in fields.items():
            values = sorted(str(value) for value in report_graph.objects(result, predicate))
            if values:
                row[name] = values
        rows.append(row)
    return {"conforms": bool(conforms), "results": sorted(rows, key=lambda row: json.dumps(row, sort_keys=True))}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data", type=Path)
    parser.add_argument("shapes", type=Path)
    parser.add_argument("--inference", choices=("none", "rdfs", "owlrl", "both"), default="none")
    args = parser.parse_args(argv)
    try:
        from ontology import read_graph
        result = check(read_graph(args.data), read_graph(args.shapes), inference=args.inference)
    except (ValueError, OSError, RuntimeError, ImportError) as exc:
        parser.exit(2, f"{parser.prog}: {exc}\n")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["conforms"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
