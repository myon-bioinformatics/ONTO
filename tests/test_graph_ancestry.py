"""DAG ancestry and broader graph algorithm reference regressions."""
from __future__ import annotations

import math
import unittest
from itertools import combinations

from ontolib import graph_algorithms as ga
from onto import CycleError, Graph


def graph(nodes, edges, predicate="parent"):
    g = Graph()
    for node in nodes:
        g.add(node, "Concept")
    for a, b in edges:
        g.link(a, predicate, b)
    return g


class AncestryTest(unittest.TestCase):
    def test_multiple_lowest_ancestors_and_disconnected_nodes(self):
        # Two unrelated recent shared ancestors, both descending from root.
        g = graph("rabxyzq", [("a", "r"), ("b", "r"), ("x", "a"),
                             ("x", "b"), ("y", "a"), ("y", "b"), ("z", "a")])
        g.link("q", "similar", "r")
        before = list(g.edges)
        result = ga.common_ancestors(g, ["x", "y"], predicate="parent")
        self.assertEqual(result["common_ancestors"], ["r", "a", "b"])
        self.assertEqual(result["lowest_common_ancestors"], ["a", "b"])
        self.assertEqual(result["ancestor_distances"]["x"], {"r": 2, "a": 1, "b": 1, "x": 0})
        self.assertEqual(result["depth"]["x"], 3)
        self.assertEqual(result["max_depth"], 3)
        self.assertEqual(ga.common_ancestors(g, ["x", "y", "z"], predicate="parent")[
            "lowest_common_ancestors"], ["a"])
        self.assertEqual(ga.common_ancestors(g, ["x", "a"], predicate="parent")[
            "lowest_common_ancestors"], ["a"])
        self.assertEqual(ga.common_ancestors(g, ["x", "q"], predicate="parent")[
            "lowest_common_ancestors"], [])
        self.assertEqual(ga.common_ancestors(g, ["x", "x"], predicate="parent")[
            "lowest_common_ancestors"], ["x"])
        self.assertEqual(before, g.edges)

    def test_reversed_orientation_and_shortcuts(self):
        g = graph("rabxy", [("r", "a"), ("r", "b"), ("a", "x"), ("b", "y"),
                            ("a", "y"), ("r", "x")])
        result = ga.common_ancestors(g, ["x", "y"], predicate="parent", parent_direction="in")
        self.assertEqual(result["lowest_common_ancestors"], ["a"])
        self.assertEqual(result["ancestor_distances"]["x"]["r"], 1)
        self.assertEqual(result["depth"]["x"], 3)
        reduced = ga.transitive_reduction(g, "parent")
        other = graph("rabxy", reduced)
        self.assertEqual(ga.common_ancestors(other, ["x", "y"], predicate="parent",
                                           parent_direction="in")["lowest_common_ancestors"], ["a"])

    def test_long_shared_ancestry_preserves_order_under_renaming(self):
        size = 128
        for prefix in ("node-", "節点"):
            chain = [f"{prefix}{i}" for i in range(size)]
            left, right, isolated = (prefix + suffix for suffix in ("L", "R", "I"))
            edges = list(zip(chain[1:], chain)) + [(left, chain[-1]), (right, chain[-1])]
            for reverse in (False, True):
                declared = chain + [left, right, isolated]
                if reverse:
                    declared.reverse()
                for direction in ("out", "in"):
                    with self.subTest(prefix=prefix, reverse=reverse, direction=direction):
                        selected = edges if direction == "out" else [(b, a) for a, b in edges]
                        g = graph(declared, reversed(selected) if reverse else selected)
                        g.link(left, "unselected", isolated)
                        before = list(g.edges)
                        result = ga.common_ancestors(g, [left, right], predicate="parent",
                                                     parent_direction=direction)
                        expected_common = chain[::-1] if reverse else chain
                        self.assertEqual(result["common_ancestors"], expected_common)
                        self.assertEqual(result["lowest_common_ancestors"], [chain[-1]])
                        self.assertEqual(result["max_depth"], size + 1)
                        self.assertEqual(result["depth"], {
                            **{node: i + 1 for i, node in enumerate(chain)},
                            left: size + 1, right: size + 1, isolated: 1,
                        })
                        for leaf in (left, right):
                            self.assertEqual(result["ancestor_distances"][leaf], {
                                **{node: size - i for i, node in enumerate(chain)}, leaf: 0,
                            })
                        self.assertEqual(g.edges, before)

    def test_invalid_and_unrelated_cycle(self):
        g = graph("abc", [("a", "b")])
        for nodes in ([], "a", ["missing"]):
            with self.subTest(nodes=nodes), self.assertRaises(ValueError):
                ga.common_ancestors(g, nodes, predicate="parent")
        with self.assertRaises(ValueError):
            ga.common_ancestors(g, ["a"], predicate="parent", parent_direction="both")
        g.link("c", "parent", "c")
        with self.assertRaises(CycleError):
            ga.common_ancestors(g, ["a", "b"], predicate="parent")


class AdditionalAlgorithmsTest(unittest.TestCase):
    def test_astar_and_yen(self):
        g = graph("abcde", [("a", "b"), ("a", "c"), ("b", "c"), ("c", "b"),
                            ("b", "d"), ("c", "d"), ("a", "d")], "r")
        weights = dict(zip(g.edges, [1, 2, 1, 1, 4, 1, 8]))
        heuristic = dict(zip("abcde", [3, 2, 1, 0, 0]))
        best = ga.a_star(g, "a", "d", weights=weights, heuristic=heuristic)
        self.assertEqual(best["distance"], ga.dijkstra(g, "a", weights=weights)["distance"]["d"])
        self.assertEqual(best["distance"], 3)
        paths = ga.yen_shortest_paths(g, "a", "d", 10, weights=weights)
        self.assertEqual([row["distance"] for row in paths], [3, 3, 5, 7, 8])
        self.assertEqual({tuple(row["path"]) for row in paths},
                         {("a", "b", "c", "d"), ("a", "c", "d"), ("a", "b", "d"),
                          ("a", "c", "b", "d"), ("a", "d")})
        self.assertEqual(ga.yen_shortest_paths(g, "a", "a", 4), [{"path": ["a"], "distance": 0}])
        self.assertEqual(ga.yen_shortest_paths(g, "a", "e", 3), [])
        self.assertIsNone(ga.a_star(g, "a", "e", heuristic=dict.fromkeys("abcde", 0))["path"])
        with self.assertRaisesRegex(ValueError, "inconsistent"):
            ga.a_star(g, "a", "d", weights=weights, heuristic={**heuristic, "a": 9})

    def test_personalized_pagerank(self):
        g = graph("abc", [("a", "b"), ("b", "a")], "r")
        p = ga.pagerank(g, personalization={"a": 2})
        self.assertTrue(p["converged"])
        self.assertAlmostEqual(p["scores"]["a"], 1 / 1.85)
        self.assertAlmostEqual(p["scores"]["b"], .85 / 1.85)
        self.assertEqual(p["scores"]["c"], 0)
        self.assertAlmostEqual(sum(p["scores"].values()), 1)
        self.assertEqual(ga.pagerank(g, personalization=dict.fromkeys("abc", 1)), ga.pagerank(g))
        for invalid in ({}, {"a": -1}, {"missing": 1}, {"a": float("nan")}):
            with self.assertRaises(ValueError):
                ga.pagerank(g, personalization=invalid)

    def test_hits_and_eigenvector(self):
        g = graph("abxyz", [("a", "x"), ("a", "y"), ("b", "x"), ("b", "y")], "r")
        result = ga.hits(g)
        self.assertTrue(result["converged"])
        for node in "ab":
            self.assertAlmostEqual(result["hubs"][node], 1 / math.sqrt(2))
        for node in "xy":
            self.assertAlmostEqual(result["authorities"][node], 1 / math.sqrt(2))
        self.assertEqual(result["hubs"]["z"], 0)
        g = graph("abc", [("a", "b"), ("b", "c")], "r")
        eigen = ga.eigenvector_centrality(g, direction="both")
        self.assertTrue(eigen["converged"])
        self.assertAlmostEqual(eigen["scores"]["b"], 1 / math.sqrt(2))
        self.assertAlmostEqual(eigen["scores"]["a"], .5)
        self.assertAlmostEqual(eigen["scores"]["c"], .5)
        self.assertFalse(ga.eigenvector_centrality(g, direction="both", max_iterations=1)["converged"])

    def test_clique_and_katz(self):
        g = graph("abcde", list(combinations("abcd", 2)) + [("d", "e")], "r")
        result = ga.clique_count(g, 3)
        self.assertEqual(result["total"], ga.triangle_count(g)["total"])
        self.assertEqual(result["total"], 4)
        self.assertEqual(result["per_node"], dict(zip("abcde", [3, 3, 3, 3, 0])))
        self.assertEqual(ga.clique_count(g, 4)["total"], 1)
        self.assertEqual(ga.clique_count(g, 6)["total"], 0)
        self.assertEqual(ga.clique_count(g, 1)["total"], 5)
        g = graph("abc", [("a", "b"), ("b", "c"), ("a", "c")], "r")
        self.assertAlmostEqual(ga.katz_walk_score(g, "a", "c", max_length=2, attenuation=.5), .75)
        self.assertEqual(ga.katz_walk_score(g, "c", "a", max_length=5), 0)


if __name__ == "__main__":
    unittest.main()
