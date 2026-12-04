"""ONTO public CLI: graph manipulation, optional RDF exchange and pinned OTL delegation.

Examples:
  python -S onto.py focus graph.json food:11288 --depth 2
  python -S onto.py rotate graph.json --quarter-turns 1
  python -S onto.py mask graph.json --node food:11288 --key name
  python -S onto.py perturb graph.json --mode dangling-edge
"""
import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

from ontolib import knowledgegraph as kg


_OTL_URL = "https://github.com/myon-bioinformatics/OnTautoLogy.git"
_OTL_COMMIT = "2c0d12bdcb80258c261bf13849728b9a6891bde3"


def _otl(args):
    uv = shutil.which("uv")
    if uv is None:
        print("onto otl requires uv: https://docs.astral.sh/uv/", file=sys.stderr)
        return 127
    source = f"git+{_OTL_URL}@{_OTL_COMMIT}"
    if args[:1] == ["exchange"] or (args[:1] == ["entails"] and "--ttl" in args):
        source = f"ontautology[exchange] @ {source}"
    # Keep the process environment, including UV_OFFLINE, and leave all
    # standard streams attached to the caller.
    return subprocess.run(
        [uv, "tool", "run", "--from", source, "ontautology", *args], check=False
    ).returncode


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if args[:1] == ["exchange"]:
        from ontolib import ontology

        try:
            return ontology.main(args[1:], prog="onto exchange")
        except ModuleNotFoundError as exc:
            if exc.name not in {"rdflib", "neo4j", "queryulib"}:
                raise
            print(("Set PYTHONPATH to QueRyu for queryulib.graph_query" if exc.name == "queryulib" else
                   f"Install onto-shared[exchange] to use this route (missing {exc.name})."), file=sys.stderr)
            return 1
    if args[:1] == ["otl"]:
        return _otl(args[1:])
    parser = argparse.ArgumentParser(prog="onto.py", description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("exchange", help="RDF lexical encoding and QueRyu query transport")
    commands.add_parser("otl", help="run the pinned standalone OnTautoLogy CLI")
    versions = commands.add_parser("versions", help="report the pinned OTL source")
    versions.add_argument("--json", action="store_true", help="print JSON rather than text")
    for action in ("build", "concept-view", "concept-memberships", "focus", "slice", "rotate", "mask", "perturb", "mermaid", "cycles", "order", "owl", "shacl"):
        cmd = commands.add_parser(action)
        cmd.add_argument("graph", type=Path, help="nodes/edges JSON, or RDF file for owl/shacl")
        if action == "shacl":
            cmd.add_argument("shapes", type=Path, help="SHACL shapes RDF file")
            cmd.add_argument("--inference", choices=("none", "rdfs", "owlrl", "both"), default="none")
        if action == "concept-memberships":
            cmd.add_argument("--topic", action="append", help="select an existing topic ID; repeat to include more")
        if action == "focus":
            cmd.add_argument("node", help="the focus node id")
        if action in ("focus", "slice"):
            cmd.add_argument("--depth", type=int, default=1)
            cmd.add_argument("--direction", choices=("both", "in", "out"), default="both")
            cmd.add_argument("--relation", action="append")
        if action == "slice":
            cmd.add_argument("--seed", action="append", required=True)
        if action == "rotate":
            cmd.add_argument("--quarter-turns", type=int, default=1)
        if action == "mask":
            cmd.add_argument("--node", action="append")
            cmd.add_argument("--key", action="append")
            cmd.add_argument("--replacement", default="[MASKED]")
        if action == "perturb":
            cmd.add_argument("--mode", choices=("remove-edge", "reverse-edge", "dangling-edge"), default="remove-edge")
            cmd.add_argument("--edge-index", type=int, default=0)
        if action == "mermaid":
            cmd.add_argument("--focus")
    if not args:
        parser.print_help()
        return 0
    args = parser.parse_args(args)
    if args.action == "versions":
        if args.json:
            print(json.dumps({"otl": {"repository": _OTL_URL, "commit": _OTL_COMMIT}}))
        else:
            print(f"otl {_OTL_URL}@{_OTL_COMMIT}")
        return 0
    try:
        if args.action in ("owl", "shacl"):
            from ontolib import ontology
            rdf = ontology.read_graph(args.graph)
            if args.action == "owl":
                result = ontology.named_axioms(rdf)
                print(json.dumps(result, ensure_ascii=False, indent=2))
                return 0
            from ontolib import shacl
            result = shacl.check(rdf, ontology.read_graph(args.shapes), inference=args.inference)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0 if result["conforms"] else 1
        graph = json.load(sys.stdin) if args.graph == Path("-") else json.loads(args.graph.read_text(encoding="utf-8"))
        if args.action == "build":
            result = kg.build_graph(graph["nodes"], graph["edges"], schema=graph.get("schema"))
        elif args.action == "concept-view":
            result = kg.concept_view(graph)
        elif args.action == "concept-memberships":
            result = kg.concept_memberships(graph, topics=args.topic)
        elif args.action == "focus":
            result = kg.slice_graph(graph, args.node, depth=args.depth, direction=args.direction, relations=args.relation)
        elif args.action == "slice":
            result = kg.slice_graph(graph, args.seed, depth=args.depth, direction=args.direction, relations=args.relation)
        elif args.action == "rotate":
            result = kg.rotate_graph(graph, quarter_turns=args.quarter_turns)
        elif args.action == "mask":
            result = kg.mask_graph(graph, node_ids=args.node, keys=args.key or ("name", "label"), replacement=args.replacement)
        elif args.action == "perturb":
            result = kg.perturb_graph(graph, mode=args.mode, edge_index=args.edge_index)
        elif args.action == "mermaid":
            result = kg.graph_mermaid(graph, focus=args.focus)
        elif args.action == "cycles":
            result = kg.relation_cycles(graph["edges"])
        else:
            result = kg.topological_order(graph["edges"])
    except (OSError, ValueError, TypeError, KeyError, RuntimeError, ImportError, json.JSONDecodeError) as exc:
        parser.exit(2, f"{parser.prog}: {exc}\n")
    print(result if isinstance(result, str) else json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
