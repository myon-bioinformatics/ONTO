"""Ontology-repository datasets keep their graph edges and the scores measured from them."""
from __future__ import annotations

import math
import unittest
from pathlib import Path

from ontolib import graph_algorithms as ga
from ontolib import knowledgegraph as kg
from onto import CycleError, Graph

from _cli import cli_args

ROOT = Path(__file__).resolve().parents[1]
GRAPH = ROOT / "examples/ontology-registry-graph.toon"
MEASURES = ("degree", "closeness", "harmonic", "betweenness", "pagerank", "eigenvector")
LOUVAIN_LIMIT = 80
CUT_LIMIT = 40
PAIR_LIMIT = 200
CLIQUE_LIMIT = 40
EXACT_LIMIT = 12
NEEDS_INPUT = (
    "a_star",
    "all_simple_paths",
    "bellman_ford",
    "celf",
    "common_ancestors",
    "critical_path",
    "delta_stepping",
    "dependency_report",
    "depth_first",
    "dijkstra",
    "directed_steiner_tree",
    "filtered_node_similarity",
    "graph_isomorphism",
    "k_spanning_tree",
    "katz_score",
    "katz_walk_score",
    "link_scores",
    "maximum_flow",
    "maximum_k_cut",
    "minimum_cost_maximum_flow",
    "multi_source_dijkstra",
    "node_similarity",
    "prize_collecting_steiner_tree",
    "random_walk",
    "same_community",
    "shortest_path",
    "subgraph_isomorphism",
    "transitive_closure",
    "transitive_reduction",
    "traveling_salesman",
    "yen_shortest_paths",
)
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


def graph_form(item):
    types = {node["type"] for node in item["nodes"]}
    return "containment" if types & {"Record", "Value"} else "native"


def _close(left, right):
    if isinstance(left, float) or isinstance(right, float):
        return math.isclose(float(left), float(right), rel_tol=0, abs_tol=1e-12)
    return left == right


def evaluate_containment(graph):
    """Run the generic algorithms that need only the graph, and name the rest."""
    nodes = len(graph.nodes)
    feasible = []
    blocked = []
    limited = []

    def accept(name):
        feasible.append(name)

    def refuse(name, reason):
        blocked.append({"name": name, "reason": reason})

    def bound(name, reason):
        limited.append({"name": name, "reason": reason})

    density = ga.density(graph)
    accept("density")
    weak = ga.weakly_connected_components(graph)
    accept("weakly_connected_components")
    strong = ga.strongly_connected_components(graph)
    accept("strongly_connected_components")
    triangles = ga.triangle_count(graph)["total"]
    accept("triangle_count")
    ga.clustering_coefficient(graph)
    accept("clustering_coefficient")
    cores = ga.core_numbers(graph)
    accept("core_numbers")
    max_core = max(cores.values(), default=0)
    ga.k_core(graph, max_core)
    accept("k_core")
    bridges = ga.bridges(graph)
    accept("bridges")
    cuts = ga.articulation_points(graph)
    accept("articulation_points")
    ga.biconnected_components(graph)
    accept("biconnected_components")
    basis = ga.cycle_basis(graph)
    accept("cycle_basis")
    directed = ga.directed_cycle(graph)
    accept("directed_cycle")
    partition = ga.bipartite_partition(graph)
    accept("bipartite_partition")
    try:
        colors = ga.greedy_coloring(graph)
        accept("greedy_coloring")
        color_count = 0 if not colors else max(colors.values()) + 1
    except ValueError as error:
        refuse("greedy_coloring", str(error))
        color_count = 0
    trail = ga.eulerian_trail(graph)
    accept("eulerian_trail")
    labels = ga.label_propagation(graph)
    accept("label_propagation")
    ga.modularity(graph, labels["labels"])
    accept("modularity")
    hits = ga.hits(graph, max_iterations=5000)
    if hits["converged"]:
        accept("hits")
    else:
        refuse("hits", "did not converge")
    rank = ga.article_rank(graph, direction="both", max_iterations=5000)
    if rank["converged"]:
        accept("article_rank")
    else:
        refuse("article_rank", "did not converge")
    ga.weisfeiler_lehman_hash(graph)
    accept("weisfeiler_lehman_hash")
    ga.degree_counts(graph)
    accept("degree_counts")
    distances = ga.distance_summary(graph)
    accept("distance_summary")
    try:
        dag = ga.dag_inventory(graph)
        accept("dag_inventory")
        ga.dag_longest_paths(graph)
        accept("dag_longest_paths")
        is_dag = True
        layers = dag["max_depth"]
    except CycleError:
        refuse("dag_inventory", "directed cycle")
        refuse("dag_longest_paths", "directed cycle")
        is_dag = False
        layers = 0
    try:
        ga.tree_partitions(graph)
        accept("tree_partitions")
        is_tree = True
    except ValueError as error:
        refuse("tree_partitions", str(error))
        is_tree = False
    predicates = sorted({edge[1] for edge in graph.edges})
    if len(predicates) == 1:
        try:
            ga.rooted_tree(graph, predicate=predicates[0])
            accept("rooted_tree")
        except ValueError as error:
            refuse("rooted_tree", str(error))
    else:
        refuse("rooted_tree", "needs exactly one relation")
    roots = [node for node, row in ga.degree_counts(graph).items() if row["in"] == 0]
    if roots:
        ga.immediate_dominators(graph, roots)
        accept("immediate_dominators")
    else:
        refuse("immediate_dominators", "no root")
    if partition is None:
        refuse("hopcroft_karp", "not bipartite")
    else:
        ga.hopcroft_karp(graph)
        accept("hopcroft_karp")
    if nodes <= LOUVAIN_LIMIT:
        communities = ga.louvain(graph)
        if communities["converged"]:
            accept("louvain")
            louvain_modularity = communities["modularity"]
        else:
            refuse("louvain", "did not converge")
            louvain_modularity = None
    else:
        bound("louvain", "graph is larger than the small-graph Louvain limit")
        louvain_modularity = None
    if 2 <= nodes <= CUT_LIMIT:
        ga.global_minimum_cut(graph)
        accept("global_minimum_cut")
    elif nodes < 2:
        refuse("global_minimum_cut", "fewer than two nodes")
    else:
        bound("global_minimum_cut", "graph is larger than the small reference limit")
    if nodes <= PAIR_LIMIT:
        ga.floyd_warshall(graph, direction="both")
        accept("floyd_warshall")
        ga.all_pairs_shortest_paths(graph, direction="both")
        accept("all_pairs_shortest_paths")
    else:
        bound("floyd_warshall", "cubic all-pairs search")
        bound("all_pairs_shortest_paths", "all-pairs search")
    if nodes <= CLIQUE_LIMIT:
        cliques = ga.maximal_cliques(graph)
        accept("maximal_cliques")
        ga.maximum_clique(graph)
        accept("maximum_clique")
        ga.maximum_independent_set(graph)
        accept("maximum_independent_set")
        clique_count = len(cliques)
    else:
        bound("maximal_cliques", "exponential clique search")
        bound("maximum_clique", "exponential clique search")
        bound("maximum_independent_set", "exponential independent-set search")
        clique_count = 0
    if nodes <= EXACT_LIMIT:
        ga.hamiltonian_path(graph, direction="both")
        accept("hamiltonian_path")
        if color_count:
            ga.proper_coloring_count(graph, color_count)
            accept("proper_coloring_count")
        else:
            refuse("proper_coloring_count", "no proper coloring")
    else:
        bound("hamiltonian_path", "exact path search")
        bound("proper_coloring_count", "exact coloring count")

    diameter_defined = distances["diameter"] is not None
    return {
        "feasible": sorted(feasible),
        "blocked": sorted(blocked, key=lambda row: row["name"]),
        "limited": sorted(limited, key=lambda row: row["name"]),
        "needs_input": list(NEEDS_INPUT),
        "measures": {
            "density": density,
            "weak_components": len(weak),
            "strong_components": len(strong),
            "triangles": triangles,
            "max_core": max_core,
            "bridges": len(bridges),
            "articulation_points": len(cuts),
            "cycle_basis": len(basis["cycles"]),
            "directed_cycle": directed is not None,
            "bipartite": partition is not None,
            "coloring_colors": color_count,
            "eulerian": trail is not None,
            "label_propagation": labels["converged"],
            "dag": is_dag,
            "layers": layers,
            "tree": is_tree,
            "diameter_defined": diameter_defined,
            "diameter": distances["diameter"] if diameter_defined else 0,
            "radius": distances["radius"] if diameter_defined else 0,
            "louvain_modularity": 0.0 if louvain_modularity is None else louvain_modularity,
            "maximal_cliques": clique_count,
        },
    }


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
        self.assertEqual(len(names), 354)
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
            "simulation:ffss-boot",
            "simulation:ffss-ic-card",
            "simulation:ffss-stave-frame",
            "simulation:ffss-stave-roof",
        ):
            self.assertIn(expected, names)
        containment = 0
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
            form = graph_form(item)
            self.assertEqual(item["form"], form, item["name"])
            if form != "containment":
                self.assertNotIn("algorithms", item)
                continue
            containment += 1
            fresh = evaluate_containment(graph)
            stored = item["algorithms"]
            self.assertEqual(stored["feasible"], fresh["feasible"], item["name"])
            self.assertEqual(stored["blocked"], fresh["blocked"], item["name"])
            self.assertEqual(stored["limited"], fresh["limited"], item["name"])
            self.assertEqual(stored["needs_input"], fresh["needs_input"], item["name"])
            self.assertEqual(set(stored["measures"]), set(fresh["measures"]))
            for key, value in fresh["measures"].items():
                self.assertTrue(_close(stored["measures"][key], value), (item["name"], key))
        self.assertEqual(containment, 85)
        wave = next(item for item in record["graphs"] if item["name"] == "ontautology:examples/wave-profiles.json")
        self.assertEqual(wave["form"], "containment")
        self.assertIn("dag_inventory", wave["algorithms"]["feasible"])
        self.assertIn("louvain", {row["name"] for row in wave["algorithms"]["limited"]})
        native = next(item for item in record["graphs"] if item["name"] == "topontology:tests/fixtures/graph.json")
        self.assertEqual(native["form"], "native")


if __name__ == "__main__":
    unittest.main()
