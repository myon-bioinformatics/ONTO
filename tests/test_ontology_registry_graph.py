"""Ontology-repository datasets keep their graph edges and the scores measured from them."""
from __future__ import annotations

import math
import unittest
from unittest.mock import patch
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
    if left is None or right is None:
        return left is right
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

    def bounded_search(name, operation, budget_error):
        # State-budget exhaustion is a resource limit, not absence of a solution.
        # Unexpected ValueErrors remain errors instead of being masked as limits.
        try:
            result = operation()
        except ValueError as error:
            if str(error) != budget_error:
                raise
            bound(name, budget_error)
            return None
        accept(name)
        return result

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
        failures = []
        for direction in ("out", "in"):
            try:
                ga.rooted_tree(graph, predicate=predicates[0], parent_direction=direction)
            except ValueError as error:
                failures.append(f"{direction}: {error}")
            else:
                accept("rooted_tree")
                break
        else:
            refuse("rooted_tree", "; ".join(failures))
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
        clique_error = "clique search state budget exhausted"
        cliques = bounded_search("maximal_cliques", lambda: ga.maximal_cliques(graph), clique_error)
        bounded_search("maximum_clique", lambda: ga.maximum_clique(graph), clique_error)
        bounded_search("maximum_independent_set", lambda: ga.maximum_independent_set(graph), clique_error)
        clique_count = None if cliques is None else len(cliques)
    else:
        bound("maximal_cliques", "exponential clique search")
        bound("maximum_clique", "exponential clique search")
        bound("maximum_independent_set", "exponential independent-set search")
        clique_count = None
    if nodes <= EXACT_LIMIT:
        path_error = "Hamiltonian state budget exhausted"
        bounded_search("hamiltonian_path", lambda: ga.hamiltonian_path(graph, direction="both"), path_error)
        bounded_search("traveling_salesman", lambda: ga.traveling_salesman(graph), path_error)
        if color_count:
            ga.proper_coloring_count(graph, color_count)
            accept("proper_coloring_count")
        else:
            refuse("proper_coloring_count", "no proper coloring")
    else:
        bound("hamiltonian_path", "exact path search")
        bound("traveling_salesman", "exact tour search")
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
            "louvain_modularity": louvain_modularity,
            "maximal_cliques": clique_count,
        },
    }


class GenericContainmentEvaluationTests(unittest.TestCase):
    @staticmethod
    def graph(nodes, edges):
        graph = Graph()
        for node in nodes:
            graph.add(node, "Record")
        for left, right in edges:
            graph.link(left, "contains", right)
        return graph

    def test_rooted_tree_accepts_either_orientation_and_rejects_cycle(self):
        for edges in ((("root", "left"), ("root", "right")),
                      (("left", "root"), ("right", "root"))):
            graph = self.graph(("root", "left", "right"), edges)
            self.assertIn("rooted_tree", evaluate_containment(graph)["feasible"])
        cycle = self.graph(("a", "b", "c"), (("a", "b"), ("b", "c"), ("c", "a")))
        result = evaluate_containment(cycle)
        self.assertIn("rooted_tree", {row["name"] for row in result["blocked"]})
        self.assertIn("traveling_salesman", result["feasible"])
        self.assertNotIn("traveling_salesman", result["needs_input"])
        self.assertEqual(ga.traveling_salesman(cycle)["distance"], 3.0)

    def test_tour_can_return_no_solution_without_needing_extra_input(self):
        disconnected = self.graph(("a", "b"), ())
        result = evaluate_containment(disconnected)
        self.assertIsNone(ga.traveling_salesman(disconnected))
        self.assertIn("traveling_salesman", result["feasible"])
        self.assertIsNone(result["measures"]["louvain_modularity"])
        self.assertFalse(_close(0.0, None))
        self.assertTrue(_close(None, None))
        graph = self.graph(tuple(map(str, range(EXACT_LIMIT + 1))), ())
        result = evaluate_containment(graph)
        self.assertIn("traveling_salesman", {row["name"] for row in result["limited"]})
        self.assertNotIn("traveling_salesman", result["needs_input"])

    def test_exact_search_budget_does_not_become_blocked_or_zero(self):
        # Actual generic worst-case multipartite clique enumeration below the
        # node-count threshold still exhausts the provider's exact state budget.
        nodes = tuple(map(str, range(39)))
        graph = self.graph(nodes, ((left, right) for i, left in enumerate(nodes)
                                   for j, right in enumerate(nodes) if i < j and i // 3 != j // 3))
        result = evaluate_containment(graph)
        limited = {row["name"]: row["reason"] for row in result["limited"]}
        for name in ("maximal_cliques", "maximum_clique"):
            self.assertEqual(limited[name], "clique search state budget exhausted")
            self.assertNotIn(name, result["feasible"])
            self.assertNotIn(name, {row["name"] for row in result["blocked"]})
        self.assertIsNone(result["measures"]["maximal_cliques"])

    def test_only_known_budget_errors_are_limited(self):
        graph = self.graph(("a", "b"), (("a", "b"),))
        with patch.object(ga, "traveling_salesman", side_effect=ValueError("Hamiltonian state budget exhausted")):
            result = evaluate_containment(graph)
            self.assertIn("traveling_salesman", {row["name"] for row in result["limited"]})
        with patch.object(ga, "traveling_salesman", side_effect=ValueError("unrelated invalid input")):
            with self.assertRaisesRegex(ValueError, "unrelated invalid input"):
                evaluate_containment(graph)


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
