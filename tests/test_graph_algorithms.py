"""Hand-calculated, cross-algorithm and negative graph regressions."""
from __future__ import annotations

import math
import unittest
from itertools import combinations

from ontolib import graph_algorithms as ga
from onto import CycleError, Graph, GraphError


def graph(nodes, edges):
    result = Graph()
    for node in nodes:
        result.add(node, "Concept")
    for s, p, t in edges:
        result.link(s, p, t)
    return result


class GraphAlgorithmsTest(unittest.TestCase):
    def test_paths_filters_and_negative_cycles(self):
        edges = [("a", "r", "b"), ("a", "r", "c"), ("c", "r", "b"),
                 ("b", "r", "d"), ("d", "other", "a")]
        g = graph("abcde", edges)
        weights = dict(zip(edges, [5, 1, 1, 2, 7]))
        before = (list(g.nodes), list(g.edges))
        self.assertEqual(ga.depth_first(g, "a", predicates=["r"]), ["b", "d", "c"])
        self.assertEqual(ga.random_walk(g, "d", 3, predicates=["r"]), ["d"])
        self.assertEqual(ga.random_walk(g, "b", 2, predicates=["r"]), ["b", "d"])
        result = ga.dijkstra(g, "a", predicates=["r"], weights=weights)
        self.assertEqual(result["distance"], dict(zip("abcde", [0, 2, 1, 4, None])))
        self.assertEqual(result["predecessor"]["b"], "c")
        self.assertEqual(ga.bellman_ford(g, "a", predicates=["r"], weights=weights), result)
        self.assertEqual(ga.all_pairs_shortest_paths(g, predicates=["r"], weights=weights)["a"],
                         result["distance"])
        self.assertEqual(ga.dijkstra(g, "d", predicates=["r"], direction="in",
                                     weights=weights)["distance"]["a"], 4)
        weights[edges[2]] = -3
        self.assertEqual(ga.bellman_ford(g, "a", predicates=["r"], weights=weights)["distance"]["d"], 0)
        with self.assertRaisesRegex(ValueError, "negative"):
            ga.dijkstra(g, "a", predicates=["r"], weights=weights)
        weights[edges[-1]] = -2
        with self.assertRaisesRegex(ValueError, "negative cycle"):
            ga.bellman_ford(g, "a", weights=weights)
        self.assertEqual(before, (list(g.nodes), list(g.edges)))

    def test_closure_reduction_components(self):
        edges = [("a", "r", "b"), ("b", "r", "c"), ("a", "r", "c"),
                 ("c", "other", "a")]
        g = graph("abcd", edges)
        self.assertEqual(ga.strongly_connected_components(g), [["a", "b", "c"], ["d"]])
        self.assertEqual(ga.strongly_connected_components(g, predicates=["r"]),
                         [["a"], ["b"], ["c"], ["d"]])
        self.assertEqual(ga.transitive_closure(g, "r"), [("a", "b"), ("a", "c"), ("b", "c")])
        reduction = ga.transitive_reduction(g, "r")
        self.assertEqual(reduction, [("a", "b"), ("b", "c")])
        reduced = graph("abcd", [(s, "r", t) for s, t in reduction])
        self.assertEqual(ga.transitive_closure(reduced, "r"), ga.transitive_closure(g, "r"))
        g.link("c", "r", "a")
        self.assertEqual(len(ga.transitive_closure(g, "r")), 9)
        with self.assertRaises(CycleError):
            ga.transitive_reduction(g, "r")
        g.link("d", "r", "d")
        self.assertIn(("d", "d"), ga.transitive_closure(g, "r"))

    def test_long_scc_does_not_recurse(self):
        nodes = list(map(str, range(1500)))
        g = graph(nodes, [(a, "r", b) for a, b in zip(nodes, nodes[1:] + nodes[:1])])
        self.assertEqual(ga.strongly_connected_components(g), [nodes])

    def test_scc_forest_preserves_components_and_insertion_order(self):
        g = graph("fecdba", [("a", "r", "b"), ("b", "r", "a"),
                            ("b", "r", "c"), ("c", "r", "d"),
                            ("d", "r", "c"), ("e", "r", "e")])
        before = (list(g.nodes), list(g.edges))
        self.assertEqual(ga.strongly_connected_components(g),
                         [["f"], ["e"], ["c", "d"], ["b", "a"]])
        self.assertEqual(before, (list(g.nodes), list(g.edges)))
        self.assertEqual(ga.strongly_connected_components(graph([], [])), [])

    def test_centralities(self):
        g = graph("abcd", [("a", "r", "b"), ("b", "r", "c")])
        self.assertEqual(ga.betweenness_centrality(g, direction="both"),
                         {"a": 0, "b": 1, "c": 0, "d": 0})
        self.assertEqual(ga.harmonic_centrality(g), {"a": 1.5, "b": 1, "c": 0, "d": 0})
        self.assertAlmostEqual(ga.closeness_centrality(g)["a"], 4 / 9)
        rank = ga.pagerank(g)
        self.assertTrue(rank["converged"])
        self.assertAlmostEqual(sum(rank["scores"].values()), 1)
        self.assertGreater(rank["scores"]["c"], rank["scores"]["b"])
        self.assertFalse(ga.pagerank(g, max_iterations=1)["converged"])
        self.assertEqual(ga.pagerank(graph("", []))["scores"], {})
        diamond = graph("abcd", [("a", "r", "b"), ("a", "r", "c"),
                                 ("b", "r", "d"), ("c", "r", "d")])
        self.assertEqual(ga.betweenness_centrality(diamond), {"a": 0, "b": .5, "c": .5, "d": 0})

    def test_similarity_links_triangles_core_and_coloring(self):
        g = graph("abcde", [("a", "r", "b"), ("b", "r", "c"), ("c", "r", "a"),
                           ("c", "r", "d"), ("b", "other", "a")])
        sim = ga.node_similarity(g, "a", "d", direction="both")
        self.assertAlmostEqual(sim["jaccard"], .5)
        self.assertEqual(sim["overlap"], 1)
        self.assertAlmostEqual(sim["cosine"], 1 / math.sqrt(2))
        self.assertIsNone(ga.node_similarity(g, "e", "e")["jaccard"])
        scores = ga.link_scores(g, "a", "d")
        self.assertEqual(scores["common_neighbors"], 1)
        self.assertEqual(scores["total_neighbors"], 2)
        self.assertEqual(scores["preferential_attachment"], 2)
        self.assertAlmostEqual(scores["resource_allocation"], 1 / 3)
        self.assertAlmostEqual(scores["adamic_adar"], 1 / math.log(3))
        self.assertEqual(ga.triangle_count(g), {"total": 1, "per_node": dict(zip("abcde", [1, 1, 1, 0, 0]))})
        self.assertAlmostEqual(ga.clustering_coefficient(g)["c"], 1 / 3)
        self.assertEqual(ga.k_core(g, 2), ["a", "b", "c"])
        self.assertEqual(ga.k_core(g, 0), list("abcde"))
        self.assertEqual(ga.k_core(g, 3), [])
        colors = ga.greedy_coloring(g)
        self.assertEqual(len({colors[n] for n in "abc"}), 3)
        self.assertTrue(all(colors[s] != colors[t] for s, _, t in g.edges))
        g.link("a", "r", "a")
        self.assertEqual(ga.triangle_count(g)["total"], 1)
        with self.assertRaisesRegex(ValueError, "self-loop"):
            ga.greedy_coloring(g)

    def test_communities(self):
        g = graph("abcxyzq", [(a, "r", b) for nodes in ("abc", "xyz")
                               for a, b in combinations(nodes, 2)])
        result = ga.label_propagation(g)
        labels = result["labels"]
        self.assertTrue(result["converged"])
        self.assertEqual(len({labels[n] for n in "abc"}), 1)
        self.assertEqual(len({labels[n] for n in "xyz"}), 1)
        self.assertEqual(len({labels[n] for n in "axq"}), 3)
        self.assertEqual(result, ga.label_propagation(g))

    def test_forest_and_flow_cut_oracle(self):
        edges = [("a", "r", "b"), ("a", "r", "c"), ("b", "r", "c"),
                 ("b", "r", "d"), ("c", "r", "d"), ("c", "q", "d"),
                 ("c", "r", "b")]
        g = graph("abcde", edges)
        weights = dict(zip(edges, [3, 2, 1, 5, 4, 1, 2]))
        forest = ga.minimum_spanning_forest(g, weights=weights)
        self.assertEqual(forest["weight"], 4)
        self.assertEqual(forest["components"], 2)
        self.assertEqual(len(forest["edges"]), 3)
        flow = ga.maximum_flow(g, "a", "d", capacities=weights)
        self.assertEqual(flow["value"], 5)
        side = set(flow["source_side"])
        self.assertEqual(flow["value"], sum(weights[e] for e in edges if e[0] in side and e[2] not in side))
        # Independent exhaustive min-cut oracle for the small fixture.
        cuts = []
        for n in range(4):
            for extra in combinations("bce", n):
                side = {"a", *extra}
                cuts.append(sum(weights[e] for e in edges if e[0] in side and e[2] not in side))
        self.assertEqual(flow["value"], min(cuts))
        self.assertEqual(ga.maximum_flow(g, "a", "e", capacities=weights)["value"], 0)

    def test_reject_invalid_inputs(self):
        edge = ("a", "r", "b")
        g = graph("ab", [edge])
        for invalid in (True, float("inf"), float("nan"), "2"):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                ga.dijkstra(g, "a", weights={edge: invalid})
        with self.assertRaises(ValueError):
            ga.dijkstra(g, "a", weights={})
        with self.assertRaises(ValueError):
            ga.depth_first(g, "missing")
        with self.assertRaises(ValueError):
            ga.depth_first(g, "a", predicates="r")
        with self.assertRaises(ValueError):
            ga.k_core(g, -1)
        with self.assertRaises(ValueError):
            ga.random_walk(g, "a", True)
        with self.assertRaises(ValueError):
            ga.pagerank(g, damping=1)
        with self.assertRaises(ValueError):
            ga.maximum_flow(g, "a", "a", capacities={edge: 1})
        with self.assertRaises(ValueError):
            ga.maximum_flow(g, "a", "b", capacities={edge: 1.5})
        g.link("b", "r", "missing")
        with self.assertRaises(GraphError):
            ga.pagerank(g)


class StructuralTransferTests(unittest.TestCase):
    def test_degree_multiplicity_self_loop_and_isolates(self):
        g = graph("abcd", [("a", "r", "b"), ("a", "q", "b"), ("b", "r", "a"),
                           ("b", "r", "b"), ("b", "r", "c")])
        self.assertEqual(ga.degree_counts(g),
                         {"a": {"in": 1, "out": 2, "total": 3},
                          "b": {"in": 3, "out": 3, "total": 6},
                          "c": {"in": 1, "out": 0, "total": 1},
                          "d": {"in": 0, "out": 0, "total": 0}})
        self.assertEqual(ga.degree_centrality(g, direction="in", predicates=["r"]),
                         {"a": 1, "b": 2, "c": 1, "d": 0})
        self.assertEqual(ga.degree_centrality(g, normalized=True)["b"], 2.0)
        self.assertEqual(ga.degree_centrality(graph("a", []), normalized=True), {"a": 0.0})
        self.assertEqual(ga.degree_counts(graph("", [])), {})
        with self.assertRaises(ValueError):
            ga.degree_centrality(g, direction="unknown")
        with self.assertRaises(ValueError):
            ga.degree_centrality(g, normalized=1)

    def test_weak_components_filters_and_read_only(self):
        g = graph("abcdex", [("c", "r", "a"), ("a", "r", "b"), ("d", "q", "b"),
                             ("d", "q", "e"), ("e", "r", "d"), ("x", "q", "x")])
        before = list(g.edges)
        self.assertEqual(ga.weakly_connected_components(g), [list("abcde"), ["x"]])
        self.assertEqual(ga.weakly_connected_components(g, predicates=iter(["r"])),
                         [list("abc"), list("de"), ["x"]])
        self.assertEqual(ga.weakly_connected_components(g, predicates=[]),
                         [[n] for n in "abcdex"])
        self.assertEqual(ga.weakly_connected_components(graph("", [])), [])
        self.assertEqual(before, g.edges)
        with self.assertRaises(ValueError):
            ga.weakly_connected_components(g, predicates="r")
        g.link("a", "q", "missing")
        with self.assertRaises(GraphError):
            ga.weakly_connected_components(g, predicates=["r"])

    def test_dag_inventory_order_parallel_isolate_and_cycle(self):
        g = graph("edcba", [("a", "r", "b"), ("a", "parallel", "b"),
                            ("a", "r", "c"), ("c", "r", "d")])
        before = (list(g.nodes), list(g.edges))
        expected = {"nodes": 5, "edges": 4, "roots": ["e", "a"],
                    "leaves": ["e", "d", "b"], "layers": [["e", "a"], ["c", "b"], ["d"]],
                    "max_depth": 3, "is_dag": True}
        self.assertEqual(ga.dag_inventory(g), expected)
        self.assertEqual(ga.dag_inventory(g, predicates=iter(["r"])), {**expected, "edges": 3})
        self.assertEqual(ga.dag_inventory(graph("", [])),
                         {"nodes": 0, "edges": 0, "roots": [], "leaves": [],
                          "layers": [], "max_depth": 0, "is_dag": True})
        self.assertEqual(before, (list(g.nodes), list(g.edges)))
        g.link("d", "cycle", "a")
        with self.assertRaises(CycleError):
            ga.dag_inventory(g)
        self.assertEqual(ga.dag_inventory(g, predicates=["r"]), {**expected, "edges": 3})

    def test_dag_longest_paths_weighted_parallel_and_negative(self):
        g = graph("abcde", [("a", "r", "b"), ("a", "q", "b"), ("a", "r", "c"),
                            ("b", "r", "d"), ("c", "r", "d")])
        weights = dict(zip(g.edges, [2, 5, 7, 4, -2]))
        result = ga.dag_longest_paths(g, weights=weights, start="a")
        self.assertEqual(result["distance"], {"a": 0, "b": 5, "c": 7, "d": 9, "e": None})
        self.assertEqual(result["predecessor"]["d"], "b")
        self.assertEqual(ga.dag_longest_paths(g, predicates=["r"])["distance"],
                         dict(zip("abcde", [0, 1, 1, 2, 0])))
        self.assertEqual(ga.dag_longest_paths(g, weights=weights, start="c")["distance"]["d"], -2)
        self.assertEqual(ga.dag_longest_paths(graph("", []))["distance"], {})
        with self.assertRaises(ValueError):
            ga.dag_longest_paths(g, weights={})
        g.link("e", "r", "e")
        with self.assertRaises(CycleError):
            ga.dag_longest_paths(g, start="a")


if __name__ == "__main__":
    unittest.main()
