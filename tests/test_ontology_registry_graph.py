"""Ontology-repository datasets keep their graph edges and the scores measured from them."""
from __future__ import annotations

import math
import unittest
from pathlib import Path

from ontolib import graph_algorithms as ga
from ontolib import knowledgegraph as kg
from onto import Graph

from _cli import cli_args

ROOT = Path(__file__).resolve().parents[1]
GRAPH = ROOT / "examples/ontology-registry-graph.toon"
MEASURES = ("degree", "closeness", "harmonic", "betweenness", "pagerank", "eigenvector")
toon = cli_args.load_vendored("onto_ontology_registry_toon", ROOT / "vendor/ironmate/ironlib/json_structure.py")


def load_record():
    return toon.parse_toon(GRAPH.read_text(encoding="utf-8"))


def typed_graph(record):
    graph = Graph()
    for node in record["nodes"]:
        graph.add(node["id"], node["type"], name=node["name"])
    for edge in record["edges"]:
        graph.link(edge["source"], edge["kind"], edge["target"])
    return graph


class OntologyRegistryGraphTests(unittest.TestCase):
    def test_stored_scores_match_the_registered_graphs(self):
        record = load_record()
        self.assertEqual(record["schema"], "onto.ontology-registry-graph/1")
        self.assertEqual(record["evaluation"]["direction"], "both")
        self.assertEqual(tuple(record["evaluation"]["measures"]), MEASURES)
        self.assertEqual(record["evaluation"]["max_iterations"], 20000)
        repositories = {row["repository"] for row in record["source"]["repositories"]}
        self.assertEqual(
            repositories,
            {
                "myon-bioinformatics/ONTO",
                "myon-bioinformatics/TaxOntOy",
                "myon-bioinformatics/TopOntoLogy",
                "myon-bioinformatics/OnTautoLogy",
            },
        )
        names = [graph["name"] for graph in record["graphs"]]
        self.assertEqual(len(names), len(set(names)))
        self.assertEqual(len(names), 348)
        for expected in (
            "onto-family",
            "onto-food-ontology",
            "onto:examples/food-shapes.ttl",
            "onto:examples/portfolio-page-graph.toon",
            "taxontoy-relations",
            "taxontoy-repos",
            "taxontoy:taxolib/emoji-moods.toon",
            "topontology:tests/fixtures/graph.json",
            "otl-audit",
            "otl-concepts-20261115",
            "otl-lexical-gender",
            "otl-pokedex",
            "ontautology:examples/wave-profiles.json",
            "simulation:ffss-sir",
        ):
            self.assertIn(expected, names)
        for item in record["graphs"]:
            built = kg.build_graph(item["nodes"], item["edges"], schema=record["schema"])
            self.assertEqual(built["schema"], "onto.ontology-registry-graph/1")
            graph = typed_graph(item)
            limit = record["evaluation"]["max_iterations"]
            pagerank = ga.pagerank(graph, direction="both", max_iterations=limit)
            eigenvector = ga.eigenvector_centrality(graph, direction="both", max_iterations=limit)
            self.assertTrue(pagerank["converged"] and eigenvector["converged"], item["name"])
            measured = {
                "degree": ga.degree_centrality(graph, direction="both"),
                "closeness": ga.closeness_centrality(graph, direction="both"),
                "harmonic": ga.harmonic_centrality(graph, direction="both"),
                "betweenness": ga.betweenness_centrality(graph, direction="both"),
                "pagerank": pagerank["scores"],
                "eigenvector": eigenvector["scores"],
            }
            self.assertEqual({node["id"] for node in item["nodes"]}, set(graph.nodes))
            for node in item["nodes"]:
                for measure in MEASURES:
                    self.assertTrue(
                        math.isclose(node[measure], measured[measure][node["id"]], rel_tol=0, abs_tol=1e-12),
                        (item["name"], node["id"], measure),
                    )


if __name__ == "__main__":
    unittest.main()
