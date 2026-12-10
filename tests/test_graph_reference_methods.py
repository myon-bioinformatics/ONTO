"""Reference algorithms: independent small oracles, edge cases and read-only inputs."""
from __future__ import annotations

import math
import random
import unittest
from itertools import combinations

from ontolib import graph_algorithms as ga
from ontolib.typed_graph import Graph


def graph(nodes, edges, kinds=None):
    g = Graph()
    for n in nodes:
        g.add(n, (kinds or {}).get(n, "Concept"))
    for s, t in edges:
        g.link(s, "r", t)
    return g


class PathsAndCentralityTests(unittest.TestCase):
    def test_delta_against_dijkstra_generated_graphs(self):
        rng = random.Random(8)
        for i in range(12):
            nodes = list("abcdef")
            edges = [(s, t) for s in nodes for t in nodes if rng.random() < .32]
            g = graph(nodes, edges)
            weights = {e: rng.choice((0, .25, 1, 2.5, 7)) for e in g.edges}
            before = list(g.edges)
            for direction in ("out", "in", "both"):
                expected = ga.dijkstra(g, "a", weights=weights, direction=direction)["distance"]
                for delta in (.125, 1, 4, 100):
                    with self.subTest(case=i, delta=delta, direction=direction):
                        result = ga.delta_stepping(g, "a", delta=delta, weights=weights, direction=direction)
                        self.assertEqual(result["distance"], expected)
                        for n, d in expected.items():
                            if d is None or n == "a":
                                self.assertIsNone(result["predecessor"][n])
                                continue
                            path, seen = n, set()
                            while path != "a":
                                self.assertNotIn(path, seen)
                                seen.add(path)
                                prior = result["predecessor"][path]
                                self.assertIsNotNone(prior)
                                selected = [w for (s, _, t), w in weights.items()
                                            if (direction in ("out", "both") and (s, t) == (prior, path))
                                            or (direction in ("in", "both") and (s, t) == (path, prior))]
                                self.assertEqual(expected[prior] + min(selected), expected[path])
                                path = prior
            self.assertEqual(before, g.edges)

    def test_delta_invalid(self):
        g = graph("ab", [("a", "b")])
        for delta in (0, -1, True, float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                ga.delta_stepping(g, "a", delta=delta)
        with self.assertRaises(ValueError):
            ga.delta_stepping(g, "a", weights={g.edges[0]: -1})

    def test_article_rank_fixed_point(self):
        g = graph("abc", [("a", "b"), ("b", "a")])
        r = ga.article_rank(g, damping=.5)
        self.assertTrue(r["converged"])
        self.assertAlmostEqual(r["scores"]["a"], 5/7)
        self.assertAlmostEqual(r["scores"]["b"], 5/7)
        self.assertEqual(r["scores"]["c"], .5)
        self.assertEqual(ga.article_rank(g, damping=0)["scores"], dict.fromkeys("abc", 1.0))
        self.assertFalse(ga.article_rank(g, damping=.5, max_iterations=1)["converged"])
        self.assertEqual(ga.article_rank(graph("", []))["scores"], {})


class StructureTests(unittest.TestCase):
    def test_bridges_exhaustive_edge_removal(self):
        g = graph("abcdef", [("a", "b"), ("b", "c"), ("c", "a"), ("c", "d"),
                             ("d", "e"), ("c", "d"), ("e", "e")])
        g.link("d", "other", "c")
        self.assertEqual(ga.bridges(g), [("c", "d"), ("d", "e")])
        for a, b in ga.bridges(g):
            filtered = [(s, t) for s, _, t in g.edges if {s, t} != {a, b}]
            cut = graph(g.nodes, filtered)
            self.assertNotIn(b, cut.traverse(a, direction="both"))
        # Deep path does not depend on Python's recursion limit.
        nodes = [str(n) for n in range(1500)]
        chain = graph(nodes, zip(nodes, nodes[1:]))
        self.assertEqual(len(ga.bridges(chain)), 1499)

    def test_slpa_overlap_and_reproducibility(self):
        g = graph("abcxyzq", list(combinations("abc", 2)) + list(combinations("xyz", 2))
                  + [("c", "x")])
        r = ga.speaker_listener_label_propagation(g, iterations=1, min_association=.4, seed=2)
        self.assertEqual(r, ga.speaker_listener_label_propagation(
            g, iterations=1, min_association=.4, seed=2))
        self.assertEqual(r["q"], {"q": 1.0})
        self.assertTrue(any(len(row) > 1 for n, row in r.items() if n != "q"))
        for row in r.values():
            self.assertTrue(all(.4 <= p <= 1 for p in row.values()))
            self.assertAlmostEqual(sum(row.values()), 1)
        self.assertEqual(ga.speaker_listener_label_propagation(g, iterations=0),
                         {n: {n: 1.0} for n in g.nodes})
        with self.assertRaises(ValueError):
            ga.speaker_listener_label_propagation(g, min_association=0)

    def test_kcut_local_optimum(self):
        g = graph("abcd", list(combinations("abcd", 2)))
        r = ga.maximum_k_cut(g, 2)
        self.assertTrue(r["converged"])
        self.assertEqual(r["cut"], 4)
        self.assertEqual(r["edges"], 6)
        for n in g.nodes:
            for label in range(2):
                labels = {**r["labels"], n: label}
                self.assertLessEqual(sum(labels[s] != labels[t] for s, _, t in g.edges), r["cut"])
        self.assertEqual(ga.maximum_k_cut(g, 4)["cut"], 6)
        self.assertEqual(ga.maximum_k_cut(g, 1)["cut"], 0)


class TreeTests(unittest.TestCase):
    def test_k_tree_prunes_and_handles_small_component(self):
        g = graph("abcde", [("a", "b"), ("b", "c"), ("c", "d"), ("a", "d")])
        weights = dict(zip(g.edges, [5, 1, 2, 9]))
        result = ga.k_spanning_tree(g, "a", 3, weights=weights)
        self.assertEqual(result["nodes"], list("bcd"))
        self.assertEqual(result["weight"], 3)
        self.assertTrue(result["complete"])
        self.assertEqual(ga.k_spanning_tree(g, "a", 1, weights=weights)["weight"], 0)
        self.assertFalse(ga.k_spanning_tree(g, "e", 2, weights=weights)["complete"])
        self.assertEqual(ga.k_spanning_tree(g, "e", 1)["nodes"], ["e"])

    def test_directed_steiner_shares_branch(self):
        g = graph("rsabq", [("r", "a"), ("r", "b"), ("r", "s"),
                             ("s", "a"), ("s", "b"), ("b", "r")])
        weights = dict(zip(g.edges, [4, 4, 3, 2, 2, 0]))
        result = ga.directed_steiner_tree(g, "r", ["a", "b"], weights=weights)
        self.assertEqual(result["weight"], 7)
        self.assertEqual(set((a, b) for a, b, _ in result["edges"]),
                         {("r", "s"), ("s", "a"), ("s", "b")})
        self.assertIsNone(ga.directed_steiner_tree(g, "r", ["q"]))
        self.assertEqual(ga.directed_steiner_tree(g, "r", [])["nodes"], ["r"])
        with self.assertRaises(ValueError):
            ga.directed_steiner_tree(g, "r", ["missing"])
        big = graph(list("abcdef"), [(s, t) for s in "abcdef" for t in "abcdef" if s != t])
        with self.assertRaisesRegex(ValueError, "limited"):
            ga.directed_steiner_tree(big, "a", ["f"])

    def test_prize_tree_ignores_expensive_branch(self):
        g = graph("abcq", [("a", "b"), ("b", "c")])
        weights = dict(zip(g.edges, [2, 20]))
        prizes = dict(zip("abcq", [7, 5, 1, 8]))
        result = ga.prize_collecting_steiner_tree(g, prizes=prizes, weights=weights)
        self.assertEqual(result["nodes"], ["a", "b"])
        self.assertEqual(result["weight"], 2)
        self.assertEqual(result["collected_prize"], 12)
        self.assertEqual(result["uncollected_prize"], 9)
        self.assertEqual(result["objective"], 11)
        prizes["q"] = 100
        result = ga.prize_collecting_steiner_tree(g, prizes=prizes, weights=weights)
        self.assertEqual(result["nodes"], ["q"])
        with self.assertRaises(ValueError):
            ga.prize_collecting_steiner_tree(g, prizes={"a": 1})
        with self.assertRaises(ValueError):
            ga.prize_collecting_steiner_tree(g, prizes={**prizes, "q": -1})


class InfluenceAndMatchingTests(unittest.TestCase):
    def test_celf_exact_probability_endpoints(self):
        g = graph("abcdef", [("a", "b"), ("b", "c"), ("d", "e")])
        result = ga.celf(g, 2, probability=1, simulations=4)
        self.assertEqual(result["seeds"], [{"node": "a", "marginal_spread": 3},
                                           {"node": "d", "marginal_spread": 2}])
        self.assertEqual(result["estimated_spread"], 5)
        self.assertEqual(ga.celf(g, 3, probability=0, simulations=3)["estimated_spread"], 3)
        trial = ga.celf(g, 3, probability=.5, simulations=7, seed=8)
        self.assertEqual(trial, ga.celf(g, 3, probability=.5, simulations=7, seed=8))
        self.assertAlmostEqual(sum(s["marginal_spread"] for s in trial["seeds"]),
                               trial["estimated_spread"])
        with self.assertRaises(ValueError):
            ga.celf(g, 7)

    def test_subgraph_typed_direction_predicates_and_induced(self):
        p = graph("ab", [("a", "b")], {"a": "Gene"})
        p.link("a", "second", "b")
        t = graph("xyz", [("x", "y"), ("y", "x"), ("x", "z")], {"x": "Gene"})
        t.link("x", "second", "y")
        self.assertIsNone(ga.subgraph_isomorphism(p, t))
        self.assertEqual(ga.subgraph_isomorphism(p, t, induced=False), {"a": "x", "b": "y"})
        self.assertEqual(ga.subgraph_isomorphism(p, t, predicates=["second"]), {"a": "x", "b": "y"})
        self.assertIsNone(ga.graph_isomorphism(p, t))
        q = graph("xy", [("x", "y")], {"x": "Gene"})
        q.link("x", "second", "y")
        self.assertEqual(ga.graph_isomorphism(p, q), {"a": "x", "b": "y"})
        q.link("x", "r", "x")
        self.assertIsNone(ga.graph_isomorphism(p, q))
        self.assertEqual(ga.subgraph_isomorphism(graph("", []), t), {})
        self.assertIsNone(ga.subgraph_isomorphism(p, graph("xy", [("x", "y")])))

    def test_match_backtrack_and_budget(self):
        p = graph("abc", [("a", "b"), ("b", "c")])
        t = graph("wxyz", [("w", "x"), ("x", "w"), ("y", "x"), ("x", "z")])
        mapping = ga.subgraph_isomorphism(p, t)
        self.assertIsNotNone(mapping)
        self.assertEqual(len(set(mapping.values())), 3)
        for s, _, t_ in p.edges:
            self.assertIn((mapping[s], "r", mapping[t_]), t.edges)
        with self.assertRaisesRegex(ValueError, "budget"):
            ga.subgraph_isomorphism(p, t, max_states=1)


if __name__ == "__main__":
    unittest.main()
