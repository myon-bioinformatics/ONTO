"""Community detection, filtered similarity and minimum-cost flow regressions."""
from __future__ import annotations

import math
import unittest
from itertools import combinations, product

from ontolib import graph_algorithms as ga
from onto import Graph


def graph(nodes, edges):
    g = Graph()
    for n in nodes:
        g.add(n, "Concept")
    for s, t in edges:
        g.link(s, "r", t)
    return g


class CommunityTests(unittest.TestCase):
    def test_louvain_and_quality_measures(self):
        g = graph("abcxyzq", list(combinations("abc", 2))
                  + list(combinations("xyz", 2)) + [("c", "x")])
        expected = dict(zip("abcxyzq", ["a"]*3 + ["x"]*3 + ["q"]))
        result = ga.louvain(g)
        self.assertTrue(result["converged"])
        labels = result["labels"]
        self.assertEqual(len({labels[n] for n in "abc"}), 1)
        self.assertEqual(len({labels[n] for n in "xyz"}), 1)
        self.assertNotEqual(labels["a"], labels["x"])
        self.assertAlmostEqual(ga.modularity(g, expected), 5/14)
        self.assertAlmostEqual(result["modularity"], ga.modularity(g, labels))
        self.assertAlmostEqual(result["modularity"], 5/14)
        self.assertGreaterEqual(result["levels"], 2)
        self.assertAlmostEqual(ga.conductance(g, list("abc")), 1/7)
        self.assertIsNone(ga.conductance(g, ["q"]))
        self.assertEqual(result, ga.louvain(g))
        self.assertFalse(ga.louvain(g, max_levels=1)["converged"])
        self.assertIsNone(ga.louvain(graph("ab", []))["modularity"])
        with self.assertRaises(ValueError):
            ga.modularity(g, {})
        with self.assertRaises(ValueError):
            ga.conductance(g, ["unknown"])

    def test_simrank_shared_predecessors(self):
        g = graph("rabcq", [("r", "a"), ("r", "b"), ("a", "c")])
        result = ga.simrank(g)
        self.assertTrue(result["converged"])
        scores = result["scores"]
        self.assertAlmostEqual(scores["a"]["b"], .8)
        self.assertEqual(scores["a"]["c"], 0)
        self.assertEqual(scores["r"]["q"], 0)
        for a in g.nodes:
            self.assertEqual(scores[a][a], 1)
            for b in g.nodes:
                self.assertEqual(scores[a][b], scores[b][a])
        self.assertFalse(ga.simrank(g, max_iterations=1)["converged"])
        with self.assertRaises(ValueError):
            ga.simrank(g, decay=1)

    def test_filtered_similarity_bounded_top_k_keeps_target_order(self):
        for prefix in ("node-", "節点-"):
            source, empty, x, y, z = (prefix + n for n in ("s", "empty", "x", "y", "z"))
            candidates = [prefix + str(i) for i in range(16)]
            nodes = [source, empty, x, y, z, *candidates]
            edges = [(source, x), (source, y)]
            for i, node in enumerate(candidates):
                # Equal scores across several candidates; include disjoint and empty.
                for neighbor in ((x, y), (x, z), (z,), ())[i % 4]:
                    edges.append((node, neighbor))
            for reverse in (False, True):
                order = nodes[::-1] if reverse else nodes
                g = graph(order, edges[::-1] if reverse else edges)
                g.link(candidates[-1], "other", x)
                before = (list(g.nodes), list(g.edges))
                sources = [source, empty, source]
                targets = [source, empty, *candidates, candidates[0]]
                if reverse:
                    targets.reverse()
                for direction in ("out", "in", "both"):
                    for metric in ("jaccard", "overlap", "cosine"):
                        # Use the existing pair API as a reference, independently
                        # of the bounded selection. Compute once for all k/floors.
                        pairs = {
                            s: [{"node": t, "score": ga.node_similarity(
                                g, s, t, predicates=("r",), direction=direction)[metric]}
                                for t in dict.fromkeys(targets) if s != t]
                            for s in dict.fromkeys(sources)
                        }
                        for floor in (0.0, 0.5, 1.0):
                            for k in (1, 2, 8, 40):
                                with self.subTest(prefix=prefix, reverse=reverse,
                                                  direction=direction, metric=metric,
                                                  floor=floor, k=k):
                                    expected = {
                                        s: sorted((row for row in rows
                                                   if row["score"] is not None
                                                   and row["score"] >= floor),
                                                  key=lambda row: -row["score"])[:k]
                                        for s, rows in pairs.items()
                                    }
                                    actual = ga.filtered_node_similarity(
                                        g, sources, targets, predicates=("r",),
                                        direction=direction, metric=metric, k=k, floor=floor)
                                    self.assertEqual(list(actual), list(expected))
                                    self.assertEqual(actual, expected)
                self.assertEqual((list(g.nodes), list(g.edges)), before)

    def test_filtered_similarity_reuses_pairwise_scores(self):
        g = graph("abcxyzq", [("a", "x"), ("a", "y"), ("b", "x"),
                              ("b", "y"), ("c", "x"), ("c", "z")])
        before = list(g.edges)
        result = ga.filtered_node_similarity(g, ["a", "q"], ["q", "a", "c", "b"],
                                             k=2, floor=.1)
        self.assertEqual(result, {"a": [{"node": "b", "score": 1.0},
                                       {"node": "c", "score": 1/3}], "q": []})
        for row in result["a"]:
            self.assertEqual(row["score"], ga.node_similarity(g, "a", row["node"])["jaccard"])
        self.assertEqual(before, g.edges)
        with self.assertRaises(ValueError):
            ga.filtered_node_similarity(g, ["a"], ["unknown"])


    def test_similarity_cardinality_under_coordinated_renaming(self):
        for labels in ("abc", "甲乙丙"):
            left, right = labels + "-L", labels + "-R"
            subsets = [row for size in range(4)
                       for row in combinations(labels, size)]
            for direction, a_ids, b_ids in product(("out", "in", "both"), subsets, subsets):
                with self.subTest(labels=labels, direction=direction, a=a_ids, b=b_ids):
                    a, b = set(a_ids), set(b_ids)
                    declared = [left, right, *labels]
                    if labels == "甲乙丙":
                        declared.reverse()
                    edges = [(left, n) for n in labels if n in a]
                    edges += [(right, n) for n in labels if n in b]
                    if direction == "in":
                        edges = [(t, s) for s, t in edges]
                    g = graph(declared, edges)
                    g.link(left, "ignored", right)
                    before = list(g.edges)
                    common = len(a & b)
                    expected = {
                        "jaccard": common / len(a | b) if a or b else None,
                        "overlap": common / min(len(a), len(b)) if a and b else None,
                        "cosine": common / math.sqrt(len(a) * len(b)) if a and b else None,
                    }
                    self.assertEqual(ga.node_similarity(g, left, right, predicates=("r",),
                                                        direction=direction), expected)
                    for metric, score in expected.items():
                        result = ga.filtered_node_similarity(
                            g, [left], [right, left, right], predicates=("r",),
                            direction=direction, metric=metric, k=1)
                        self.assertEqual(result, {left: [] if score is None else
                                                 [{"node": right, "score": score}]})
                    self.assertEqual(g.edges, before)


class MinimumCostFlowTests(unittest.TestCase):
    def test_rerouting_with_reverse_arcs_and_exhaustive_oracle(self):
        g = graph("sabxyt", [("s", "a"), ("s", "b"), ("a", "x"), ("a", "y"),
                             ("b", "x"), ("b", "y"), ("x", "t"), ("y", "t")])
        caps = dict.fromkeys(g.edges, 1)
        costs = dict(zip(g.edges, [0, 0, 0, 1, 1, 100, 0, 0]))
        result = ga.minimum_cost_maximum_flow(g, "s", "t", capacities=caps, costs=costs)
        self.assertEqual(result["value"], ga.maximum_flow(g, "s", "t", capacities=caps)["value"])
        self.assertEqual(result["value"], 2)
        self.assertEqual(result["cost"], 2)
        candidates = []
        for amounts in product((0, 1), repeat=len(g.edges)):
            balance = dict.fromkeys(g.nodes, 0)
            for (s, _, t), amount in zip(g.edges, amounts):
                balance[s] -= amount
                balance[t] += amount
            if balance["s"] == -balance["t"] and all(balance[n] == 0 for n in "abxy"):
                candidates.append((-balance["t"], sum(costs[e]*f for e, f in zip(g.edges, amounts))))
        self.assertEqual((-result["value"], result["cost"]), min(candidates))
        rows = {(r["source"], r["predicate"], r["target"]): r["flow"] for r in result["flows"]}
        self.assertEqual(rows["a", "r", "x"], 0)
        self.assertEqual(rows["a", "r", "y"], 1)
        self.assertEqual(rows["b", "r", "x"], 1)

    def test_parallel_antiparallel_and_invalid(self):
        g = graph("sab", [("s", "a"), ("a", "b"), ("a", "s")])
        g.link("s", "q", "a")
        g.link("s", "r", "s")
        caps = dict(zip(g.edges, [1, 2, 2, 3, 7]))
        costs = dict(zip(g.edges, [4, 1, 0, 2, 0]))
        result = ga.minimum_cost_maximum_flow(g, "s", "b", capacities=caps, costs=costs)
        self.assertEqual((result["value"], result["cost"]), (2, 6))
        self.assertEqual(result["flows"][-1]["flow"], 0)
        with self.assertRaises(ValueError):
            ga.minimum_cost_maximum_flow(g, "s", "b", capacities=caps, costs={})
        with self.assertRaises(ValueError):
            ga.minimum_cost_maximum_flow(g, "s", "b", capacities=caps,
                                        costs={**costs, g.edges[0]: -1})


if __name__ == "__main__":
    unittest.main()
