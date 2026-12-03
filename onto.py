"""Graph manipulation entry point; pass JSON graph files, never perform query fetching.

Examples:
  python -S onto.py focus graph.json food:11288 --depth 2
  python -S onto.py rotate graph.json --quarter-turns 1
  python -S onto.py mask graph.json --node food:11288 --key name
  python -S onto.py perturb graph.json --mode dangling-edge
"""
import argparse
import json
import sys
from pathlib import Path

import knowledgegraph as kg


def main(argv=None):
    parser = argparse.ArgumentParser(prog="onto.py", description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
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
    args = parser.parse_args(argv)
    try:
        if args.action in ("owl", "shacl"):
            import ontology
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
