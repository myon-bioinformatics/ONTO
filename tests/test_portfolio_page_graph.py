"""The stored portfolio page graph keeps its published links and the scores measured from them."""
from __future__ import annotations

import math
import subprocess
import sys
import unittest
from pathlib import Path

from ontolib import graph_algorithms as ga
from ontolib import knowledgegraph as kg
from onto import Graph

from _cli import cli_args

ROOT = Path(__file__).resolve().parents[1]
GRAPH = ROOT / "examples/portfolio-page-graph.toon"
MEASURES = ("degree", "closeness", "harmonic", "betweenness", "pagerank", "eigenvector")
toon = cli_args.load_vendored("onto_page_graph_toon", ROOT / "vendor/ironmate/ironlib/json_structure.py")


def load_graph():
    return toon.parse_toon(GRAPH.read_text(encoding="utf-8"))


def typed_graph(record):
    graph = Graph()
    for node in record["nodes"]:
        graph.add(node["id"], node["type"], name=node["name"])
    for edge in record["edges"]:
        graph.link(edge["source"], edge["kind"], edge["target"])
    return graph


class PortfolioPageGraphTests(unittest.TestCase):
    def test_stored_scores_match_the_published_links(self):
        record = load_graph()
        built = kg.build_graph(record["nodes"], record["edges"], schema=record["schema"])
        self.assertEqual(built["schema"], "onto.portfolio-page-graph/1")
        self.assertEqual(record["evaluation"]["direction"], "both")
        self.assertEqual(tuple(record["evaluation"]["measures"]), MEASURES)
        graph = typed_graph(record)
        pagerank = ga.pagerank(graph, direction="both")
        eigenvector = ga.eigenvector_centrality(graph, direction="both")
        self.assertTrue(pagerank["converged"] and eigenvector["converged"])
        measured = {
            "degree": ga.degree_centrality(graph, direction="both"),
            "closeness": ga.closeness_centrality(graph, direction="both"),
            "harmonic": ga.harmonic_centrality(graph, direction="both"),
            "betweenness": ga.betweenness_centrality(graph, direction="both"),
            "pagerank": pagerank["scores"],
            "eigenvector": eigenvector["scores"],
        }
        self.assertEqual({node["id"] for node in record["nodes"]}, set(graph.nodes))
        for node in record["nodes"]:
            for measure in MEASURES:
                self.assertTrue(
                    math.isclose(node[measure], measured[measure][node["id"]], rel_tol=0, abs_tol=1e-12),
                    (node["id"], measure, node[measure], measured[measure][node["id"]]),
                )

    def test_cli_reads_the_stored_graph(self):
        result = subprocess.run(
            [sys.executable, "-S", str(ROOT / "onto.py"), "build", str(GRAPH)],
            cwd=ROOT, check=True, capture_output=True, text=True)
        self.assertIn('"schema": "onto.portfolio-page-graph/1"', result.stdout)
        self.assertIn('"id": "better-than-word"', result.stdout)
        self.assertIn('"betweenness": 25.75', result.stdout)


if __name__ == "__main__":
    unittest.main()
