"""Reference algorithms: independent small oracles, edge cases and read-only inputs."""
from __future__ import annotations

import math, random, subprocess, sys, unittest
from itertools import combinations
from pathlib import Path

from ontolib import graph_algorithms as ga
from ontolib import knowledgegraph as kg
from onto import Graph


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

    def test_k_tree_reuses_one_projection_for_renamed_components(self):
        from copy import deepcopy
        from unittest.mock import patch

        for names in (("a", "b", "c", "d", "e"),
                      ("入口", "中継", "提供元", "別", "端")):
            a, b, c, d, e = names
            g = graph(names, [(a, b), (b, c), (a, c), (d, e)])
            g.link(b, "parallel", a)
            g.link(a, "r", a)
            g.link(c, "ignored", d)
            weights = {(a, "r", b): 5, (b, "r", c): 2, (a, "r", c): 8,
                       (d, "r", e): 1, (b, "parallel", a): -1, (a, "r", a): -9}
            before = deepcopy((g.nodes, g.edges, weights))
            for form in (list, tuple, iter):
                with self.subTest(names=names, form=form.__name__):
                    with patch.object(ga, "_adjacency", wraps=ga._adjacency) as observed:
                        result = ga.k_spanning_tree(
                            g, a, 2, predicates=form(["r", "parallel"]), weights=weights)
                        self.assertEqual(observed.call_count, 1)
                    self.assertEqual(result, {"nodes": [a, b], "edges": [(a, b, -1.0)],
                                              "weight": -1.0, "complete": True})
                    self.assertEqual(ga.k_spanning_tree(
                        g, a, 4, predicates=form(["r", "parallel"]), weights=weights),
                        {"nodes": [a, b, c], "edges": [(a, b, -1.0), (b, c, 2.0)],
                         "weight": 1.0, "complete": False})
            self.assertEqual(ga.k_spanning_tree(g, a, 2, predicates=[], weights={}),
                             {"nodes": [a], "edges": [], "weight": 0.0, "complete": False})
            self.assertEqual(ga.minimum_spanning_forest(
                g, predicates=iter(["r", "parallel"]), weights=weights),
                {"edges": [(a, b, -1.0), (d, e, 1.0), (b, c, 2.0)],
                 "weight": 2.0, "components": 2})
            with self.assertRaisesRegex(ValueError, "missing edge weight"):
                ga.k_spanning_tree(g, a, 2, predicates=["ignored"], weights=weights)
            self.assertEqual((g.nodes, g.edges, weights), before)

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

    def test_graph_automorphism_directed_and_explicit_undirected_ring(self):
        from itertools import permutations
        for size in (4, 6):
            nodes = list(map(str, range(size)))
            ring = graph(nodes, [(nodes[i], nodes[(i+1) % size]) for i in range(size)])
            original = (list(ring.edges), {n: dict(v) for n, v in ring.nodes.items()})
            directed, undirected = 0, 0
            for targets in permutations(nodes):
                p = dict(zip(nodes, targets))
                # Independent oracle: exact arc images, not a group enumerator in the implementation.
                d = all((p[s], label, p[t]) in ring.edges for s, label, t in ring.edges)
                u = all((p[s], label, p[t]) in ring.edges or (p[t], label, p[s]) in ring.edges
                        for s, label, t in ring.edges)
                self.assertEqual(ga.graph_automorphism(ring, p), d)
                self.assertEqual(ga.graph_automorphism(ring, p, direction="both"), u)
                directed += d
                undirected += u
            self.assertEqual((directed, undirected), (size, size*2))
            self.assertEqual((ring.edges, ring.nodes), original)

    def test_graph_automorphism_supplied_rotation_generators(self):
        for size in (2, 3, 4, 5, 6, 8, 12, 16):
            nodes = list(map(str, range(size)))
            raw = kg.build_graph([{"id":n,"type":"Site"} for n in nodes],
                [{"source":nodes[i],"relation":"next","target":nodes[(i+1)%size]} for i in range(size)])
            rotate = {n:nodes[(i+1)%size] for i,n in enumerate(nodes)}
            mirror = {n:nodes[-i%size] for i,n in enumerate(nodes)}
            with self.subTest(size=size):
                self.assertTrue(ga.graph_automorphism(raw, rotate))
                self.assertEqual(ga.graph_automorphism(raw, mirror), size == 2)
                self.assertTrue(ga.graph_automorphism(raw, mirror, direction="both"))

    def test_graph_anti_automorphism_all_rotation_orders_and_mixed_orientation(self):
        for size in range(1, 17):
            ns = list(map(str, range(size)))
            g = graph(ns, [(ns[i], ns[(i+1)%size]) for i in range(size)])
            for phase in range(size):
                r = {n:ns[(i+phase)%size] for i,n in enumerate(ns)}
                m = {n:ns[(phase-i)%size] for i,n in enumerate(ns)}
                with self.subTest(size=size, phase=phase):
                    self.assertTrue(ga.graph_automorphism(g, r))
                    self.assertTrue(ga.graph_anti_automorphism(g, m))
                    self.assertEqual(ga.graph_anti_automorphism(g, r), size <= 2)
                    self.assertEqual(ga.graph_automorphism(g, m), size <= 2)
        # Reflection can preserve the unordered graph while failing to
        # reverse EVERY original arrow in an asymmetrically oriented ring.
        g = graph("abcd", [("b","a"),("b","c"),("c","d"),("d","a")])
        m = dict(zip("abcd","adcb"))
        self.assertTrue(ga.graph_automorphism(g,m,direction="both"))
        self.assertFalse(ga.graph_anti_automorphism(g,m))

    def test_graph_anti_automorphism_occurrences_predicates_types_and_invalid(self):
        from copy import deepcopy
        nodes = [{"id": n, "type":"Site"} for n in "ab"]
        raw = kg.build_graph(nodes, [{"source":"a","relation":"flow+","target":"b","value":2},
                                    {"source":"a","relation":"flow+","target":"b","value":2},
                                    {"source":"a","relation":"flow-","target":"b","value":-1}])
        swap = {"a":"b","b":"a"}
        identity = {"a":"a","b":"b"}
        before = deepcopy(raw)
        self.assertTrue(ga.graph_anti_automorphism(raw,swap))
        self.assertFalse(ga.graph_automorphism(raw,swap))
        self.assertFalse(ga.graph_anti_automorphism(raw,identity))
        self.assertEqual(raw,before)  # numeric signs and evidence are not transformed
        raw["edges"].append({"source":"b","relation":"flow+","target":"a","value":1})
        self.assertTrue(ga.graph_anti_automorphism(raw,swap))
        raw["edges"].append({"source":"a","relation":"loop","target":"a"})
        self.assertFalse(ga.graph_anti_automorphism(raw,swap))
        self.assertTrue(ga.graph_anti_automorphism(raw,swap,predicates=["flow+","flow-"]))
        raw["edges"].append({"source":"b","relation":"other","target":"b"})
        self.assertFalse(ga.graph_anti_automorphism(raw,swap))
        raw["edges"][-1]["relation"]="loop"
        self.assertTrue(ga.graph_anti_automorphism(raw,swap))
        raw["nodes"][0]["type"]="Other"
        self.assertFalse(ga.graph_anti_automorphism(raw,swap))
        self.assertTrue(ga.graph_anti_automorphism(raw,swap,match_types=False))
        with self.assertRaises(ValueError):ga.graph_anti_automorphism(raw,{"a":"a"})
        with self.assertRaises(ValueError):ga.graph_anti_automorphism(raw,swap,match_types=1)
        with self.assertRaises(ValueError):ga.graph_anti_automorphism(raw,swap,predicates="flow+")
        # Identity reverses only if reciprocal multiplicities agree.
        self.assertFalse(ga.graph_anti_automorphism(raw,identity,match_types=False,predicates=["flow+"]))
        raw["edges"].append({"source":"b","relation":"flow+","target":"a","value":1})
        self.assertTrue(ga.graph_anti_automorphism(raw,identity,match_types=False,predicates=["flow+"]))
        self.assertTrue(ga.graph_anti_automorphism({"nodes":[],"edges":[]},{}))

    def test_graph_automorphism_preserves_occurrence_types_and_predicates(self):
        from copy import deepcopy
        nodes = [{"id": n, "type": "Concept"} for n in "ab"]
        edges = [{"source": s, "relation": p, "target": t} for s,p,t in
                 [("a","r","b"),("b","r","a"),("a","r","b"),
                  ("a","loop","a"),("b","loop","b")]]
        raw = kg.build_graph(nodes, edges)
        copy = deepcopy(raw)
        swap = {"a":"b", "b":"a"}
        self.assertFalse(ga.graph_automorphism(raw, swap))
        self.assertTrue(ga.graph_automorphism(raw, swap, direction="both"))
        self.assertTrue(ga.graph_automorphism(raw, swap, predicates=["loop"]))
        self.assertEqual(raw, copy)
        # Graph.link deduplicates identical triples, so its result is only
        # about the stored graph, not the source's repeated assertion.
        g = Graph()
        for n in nodes:g.add(n["id"],n["type"])
        for e in edges:g.link(e["source"],e["relation"],e["target"])
        self.assertTrue(ga.graph_automorphism(g, swap))
        self.assertEqual(len(g.edges), 4)
        raw["edges"].append({"source":"a","relation":"loop","target":"a"})
        self.assertFalse(ga.graph_automorphism(raw, swap, direction="both"))
        raw["edges"].pop()
        raw["nodes"][0]["type"] = "Gene"
        self.assertFalse(ga.graph_automorphism(raw, swap, direction="both"))
        self.assertTrue(ga.graph_automorphism(raw, swap, match_types=False, direction="both"))
        raw["nodes"][0]["type"] = "Concept"
        raw["edges"].append({"source":"a","relation":"other","target":"a"})
        self.assertFalse(ga.graph_automorphism(raw, swap, direction="both"))
        self.assertTrue(ga.graph_automorphism(raw, swap, direction="both", predicates=["r","loop"]))
        # Reciprocal occurrences are not collapsed to a single undirected edge.
        r = kg.build_graph([{"id": n, "type": "T"} for n in "abcd"],
            [{"source":s,"relation":"r","target":t} for s,t in [("a","b"),("b","a"),("c","d")]])
        self.assertFalse(ga.graph_automorphism(r, dict(zip("abcd","cdab")), direction="both"))

    def test_graph_automorphism_invalid_inputs_and_false_matches(self):
        g = graph("abc", [("a","b")])
        for invalid in (None, [], {"a":"b","b":"a"}, {"a":"b","b":"b","c":"c"},
                        {"a":"b","b":"a","c":"d"}, {"a":[],"b":"b","c":"c"},
                        {"a":"a","b":"b","c":"c","d":"d"}):
            with self.subTest(mapping=invalid), self.assertRaises(ValueError):
                ga.graph_automorphism(g, invalid)
        identity = dict(zip("abc","abc"))
        self.assertTrue(ga.graph_automorphism(g, identity))
        self.assertFalse(ga.graph_automorphism(g, dict(zip("abc","acb"))))
        for kwargs in ({"match_types":1}, {"direction":"in"}, {"predicates":"r"},
                       {"predicates":[[]]}, {"predicates":[""]}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                ga.graph_automorphism(g, identity, **kwargs)
        for raw in ({"nodes":[{"id":"a","type":"T"}],"edges":[{"source":"a","target":"a"}]},
                    {"nodes":[{"id":"a","type":"T"}],"edges":[{"source":"a","relation":"r","target":"b"}]},
                    {"nodes":[{"id":"a"},{"id":"a","type":"T"}],"edges":[]},
                    {"nodes":[{"id":"a"}],"edges":[]}, None):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                ga.graph_automorphism(raw, {"a":"a"})
        self.assertTrue(ga.graph_automorphism(graph("", []), {}))
        self.assertTrue(ga.graph_automorphism({"nodes":[],"edges":[]}, {}))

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

    def test_full_match_validates_configuration_before_size_mismatch(self):
        small = graph("a", [])
        large = graph("xy", [("x", "y")])
        empty = graph("", [])
        invalid = (
            {"max_states": 0},
            {"max_states": True},
            {"match_types": "yes"},
            {"predicates": "r"},
            {"predicates": [""]},
            {"predicates": [1]},
        )
        for left, right in ((small, large), (large, small), (small, empty),
                            (small, small), (empty, empty)):
            for kwargs in invalid:
                with self.subTest(left=list(left.nodes), right=list(right.nodes), kwargs=kwargs):
                    with self.assertRaises(ValueError):
                        ga.graph_isomorphism(left, right, **kwargs)
        self.assertIsNone(ga.graph_isomorphism(small, large))
        self.assertIsNone(ga.graph_isomorphism(large, small))
        self.assertEqual(ga.graph_isomorphism(empty, empty), {})
        self.assertEqual(ga.graph_isomorphism(small, small, max_states=1), {"a": "a"})

    def test_dependency_projection_uses_canonical_predicate_selection(self):
        from copy import deepcopy
        from unittest.mock import patch

        # The expected topology is declared independently of the graph algorithms.
        p = graph("abc", [("a", "b")], {"a": "Gene", "c": "Evidence"})
        q = graph("xyz", [("x", "y")], {"x": "Gene", "z": "Evidence"})
        p.link("b", "observes", "c")
        q.link("z", "observes", "x")
        before = deepcopy((p.nodes, p.edges, q.nodes, q.edges))
        operations = (
            lambda predicates: ga.graph_isomorphism(p, q, predicates=predicates),
            lambda predicates: ga.subgraph_isomorphism(p, q, predicates=predicates),
            lambda predicates: ga.weakly_connected_components(p, predicates=predicates),
            lambda predicates: ga.dag_inventory(p, predicates=predicates),
        )
        for operation in operations:
            for invalid in (42, True, 3.5, object(), "r", b"r", [""], [1], [[]]):
                with self.subTest(operation=operation, invalid=invalid):
                    with self.assertRaises(ValueError):
                        operation(invalid)
        mapping = dict(zip("abc", "xyz"))
        expected = (mapping, mapping, [["a", "b"], ["c"]],
                    {"nodes": 3, "edges": 1, "roots": ["a", "c"],
                     "leaves": ["b", "c"], "layers": [["a", "c"], ["b"]],
                     "max_depth": 2, "is_dag": True})
        for operation, result in zip(operations, expected, strict=True):
            for form in (list, tuple, iter, frozenset):
                with self.subTest(operation=operation, form=form):
                    self.assertEqual(operation(form(["r", "r"])), result)
        self.assertIsNone(operations[0](None))
        self.assertIsNone(operations[1](None))
        self.assertEqual(operations[2](iter(())), [["a"], ["b"], ["c"]])
        self.assertEqual(operations[3](iter(()))["edges"], 0)
        # Weak connectivity uses the canonical traversal indexes, not a
        # discarded projected edge list. Dangling edges still fail validation.
        with patch.object(ga, "_edges", wraps=ga._edges) as projected:
            self.assertEqual(operations[2](iter(["r"])), expected[2])
        self.assertEqual(projected.call_count, 0)
        self.assertEqual((p.nodes, p.edges, q.nodes, q.edges), before)
        p.link("a", "ignored", "missing")
        with self.assertRaises(ValueError):
            ga.weakly_connected_components(p, predicates=["r"])

    def test_full_match_prunes_impossible_relation_signatures_before_search(self):
        # Equal node counts but different selected labelled-edge counts.
        p = graph("abcd", [])
        q = graph("wxyz", [("w", "x")])
        self.assertIsNone(ga.graph_isomorphism(p, q, max_states=1))
        self.assertIsNone(ga.graph_isomorphism(q, p, max_states=1))

        # Equal relation counts, but different per-node directed signatures.
        p = graph("abcd", [("a", "b"), ("c", "d")])
        q = graph("wxyz", [("w", "x"), ("w", "y")])
        self.assertIsNone(ga.graph_isomorphism(p, q, max_states=1))
        self.assertIsNone(ga.graph_isomorphism(q, p, max_states=1))

        # Preserve parallel predicates, self-loops, types and projections.
        p.link("a", "extra", "b")
        q = graph("wxyz", [("w", "x"), ("y", "z")])
        q.link("w", "extra", "x")
        q.link("z", "ignored", "z")
        self.assertIsNone(ga.graph_isomorphism(p, q, max_states=1))
        mapping = ga.graph_isomorphism(p, q, predicates=["r", "extra"])
        self.assertIsNotNone(mapping)
        self.assertEqual({(mapping[s], rel, mapping[t]) for s, rel, t in p.edges},
                         {edge for edge in q.edges if edge[1] != "ignored"})
        # A possible full match still raises when the search budget is too small.
        with self.assertRaisesRegex(ValueError, "budget"):
            ga.graph_isomorphism(p, q, predicates=["r", "extra"], max_states=1)

    def test_full_match_prunes_signature_multiplicity_mismatch(self):
        # Every vertex has at least one candidate, but there are too few
        # candidates of one type for a bijection. No search is required.
        p = graph("abcd", [], {"a": "Gene", "b": "Gene", "c": "Gene"})
        q = graph("wxyz", [], {"w": "Gene", "x": "Gene"})
        before = (list(p.nodes), list(p.edges), list(q.nodes), list(q.edges))
        for left, right in ((p, q), (q, p)):
            self.assertIsNone(ga.graph_isomorphism(left, right, max_states=1))
        self.assertEqual(ga.graph_isomorphism(p, q, match_types=False),
                         dict(zip("abcd", "wxyz")))
        # A genuine typed rename and an induced subgraph still match.
        renamed = graph("wxyz", [], {"w": "Gene", "x": "Gene", "y": "Gene"})
        self.assertEqual(ga.graph_isomorphism(p, renamed), dict(zip("abcd", "wxyz")))
        self.assertEqual(ga.subgraph_isomorphism(graph("a", [], {"a": "Gene"}), renamed),
                         {"a": "w"})
        with self.assertRaisesRegex(ValueError, "budget"):
            ga.graph_isomorphism(p, renamed, max_states=1)
        self.assertEqual((list(p.nodes), list(p.edges), list(q.nodes), list(q.edges)),
                         before)

    def test_full_match_hashes_selected_self_loop_labels(self):
        p = graph("ab", [("a", "a")])
        q = graph("xy", [("y", "y")])
        p.link("a", "extra", "a")
        q.link("y", "extra", "y")
        self.assertEqual(ga.graph_isomorphism(p, q), {"a": "y", "b": "x"})
        different = graph("xy", [("y", "y")])
        different.link("y", "other", "y")
        self.assertIsNone(ga.graph_isomorphism(p, different, max_states=1))
        self.assertEqual(ga.graph_isomorphism(p, different, predicates=["r"]),
                         {"a": "y", "b": "x"})
        self.assertEqual(ga.subgraph_isomorphism(graph("a", [("a", "a")]),
                                                 q, predicates=["r"]), {"a": "y"})

    def test_dependency_rename_and_direct_edge_removal_are_distinct(self):
        """Reachability alone cannot authorize removal of a direct contract."""
        from copy import deepcopy

        baseline = Graph()
        kinds = {"entry": "Module", "adapter": "Module", "provider": "Module",
                 "receipt": "Evidence"}
        for node, kind in kinds.items():
            baseline.add(node, kind)
        for edge in (("entry", "imports", "adapter"),
                     ("adapter", "imports", "provider"),
                     ("entry", "imports", "provider"),
                     ("receipt", "observes", "entry")):
            baseline.link(*edge)
        before = deepcopy((baseline.nodes, baseline.edges))
        names = {"entry": "renamed_entry", "adapter": "renamed_adapter",
                 "provider": "renamed_provider", "receipt": "renamed_receipt"}
        direct = ("entry", "imports", "provider")

        def candidate(*, remove=False, replace=False, wrong_type=False):
            result = Graph()
            for node, kind in reversed(tuple(kinds.items())):
                result.add(names[node], "Evidence" if wrong_type and node == "provider" else kind)
            for s, rel, t in reversed(baseline.edges):
                if (s, rel, t) == direct:
                    if remove:
                        continue
                    if replace:
                        rel = "declares"
                result.link(names[s], rel, names[t])
            return result

        renamed = candidate()
        self.assertEqual(ga.graph_isomorphism(baseline, renamed), names)
        expected_reduced = {("entry", "adapter"), ("adapter", "provider")}
        self.assertEqual(set(ga.transitive_reduction(baseline, "imports")), expected_reduced)
        self.assertEqual(set(ga.transitive_closure(baseline, "imports")),
                         expected_reduced | {("entry", "provider")})
        reachable = {(names[s], names[t]) for s, t in
                     ga.transitive_closure(baseline, "imports")}
        for changed in (candidate(remove=True), candidate(replace=True)):
            with self.subTest(edges=changed.edges):
                self.assertEqual(set(ga.transitive_closure(changed, "imports")), reachable)
                self.assertIsNone(ga.graph_isomorphism(baseline, changed))
                self.assertIsNone(ga.graph_isomorphism(baseline, changed, predicates=["imports"]))
        self.assertIsNone(ga.graph_isomorphism(baseline, candidate(wrong_type=True)))
        self.assertEqual(ga.graph_isomorphism(
            baseline, candidate(wrong_type=True), match_types=False), names)
        self.assertEqual((baseline.nodes, baseline.edges), before)

    def test_joint_predicate_alignment_after_renaming(self):
        # Each relation alone is isomorphic, and all per-node labelled
        # in/out degrees agree. A joint bijection must preserve both.
        def candidate(names, offset, reverse=False):
            result = graph(names[::-1] if reverse else names, [])
            edges = [(node, rel, names[(i + shift) % 6])
                     for i, node in enumerate(names)
                     for rel, shift in (("imports", 1), ("observes", offset))]
            for edge in reversed(edges) if reverse else edges:
                result.link(*edge)
            return result

        baseline = candidate("abcdef", 2)
        before = (list(baseline.nodes), list(baseline.edges))
        for names in ("uvwxyz", ("甲", "乙", "丙", "丁", "戊", "己")):
            for reverse in (False, True):
                for offset in (2, 4):
                    target = candidate(names, offset, reverse)
                    target_before = (list(target.nodes), list(target.edges))
                    for predicates in (None, ("imports",), ("observes",), ()):
                        # imports forces a rotation, which cannot change +2
                        # into +4. observes alone allows reversing the cycle.
                        expected = offset == 2 or predicates is not None
                        for mode in ("full", "induced", "noninduced"):
                            with self.subTest(names=names, reverse=reverse, offset=offset,
                                              predicates=predicates, mode=mode):
                                if mode == "full":
                                    mapping = ga.graph_isomorphism(
                                        baseline, target, predicates=predicates)
                                else:
                                    mapping = ga.subgraph_isomorphism(
                                        baseline, target, predicates=predicates,
                                        induced=mode == "induced")
                                if not expected:
                                    self.assertIsNone(mapping)
                                    continue
                                self.assertIsNotNone(mapping)
                                self.assertEqual(set(mapping), set(baseline.nodes))
                                self.assertEqual(set(mapping.values()), set(target.nodes))
                                self.assertEqual(
                                    {(mapping[s], rel, mapping[t])
                                     for s, rel, t in baseline.edges
                                     if predicates is None or rel in predicates},
                                    {edge for edge in target.edges
                                     if predicates is None or edge[1] in predicates})
                    self.assertEqual((list(target.nodes), list(target.edges)), target_before)
        self.assertEqual((list(baseline.nodes), list(baseline.edges)), before)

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


class GraphMeasuresTests(unittest.TestCase):
    def test_core_numbers_reuse_k_core_and_match_independent_peeling(self):
        rng = random.Random(52)
        for case in range(20):
            nodes = list("abcdefg")
            edges = [(a, b) for a, b in combinations(nodes, 2) if rng.random() < .4]
            g = graph(nodes, edges)
            g.link("a", "r", "a")
            g.link("a", "other", "a")
            if edges:
                a, b = edges[0]
                g.link(b, "other", a)
            expected = dict.fromkeys(nodes, 0)
            for k in range(len(nodes)):
                remaining = set(nodes)
                while True:
                    counts = {n: 0 for n in remaining}
                    for a, b in edges:
                        if a in remaining and b in remaining:
                            counts[a] += 1
                            counts[b] += 1
                    removed = {n for n, degree in counts.items() if degree < k}
                    if not removed:
                        break
                    remaining -= removed
                for n in remaining:
                    expected[n] = k
                with self.subTest(case=case, k=k):
                    self.assertEqual(ga.k_core(g, k), [n for n in nodes if n in remaining])
            self.assertEqual(ga.core_numbers(g), expected)
        self.assertEqual(ga.core_numbers(graph("", [])), {})

    def test_density_and_distance_summary(self):
        g = graph("abcd", [("a", "b"), ("b", "c"), ("c", "d")])
        self.assertAlmostEqual(ga.density(g), .5)
        self.assertAlmostEqual(ga.density(g, direction="out"), .25)
        self.assertEqual(ga.distance_summary(g),
                         {"eccentricity": dict(zip("abcd", [3, 2, 2, 3])),
                          "radius": 2, "diameter": 3})
        self.assertIsNone(ga.distance_summary(g, direction="out")["diameter"])
        self.assertEqual(ga.distance_summary(g, direction="out")["eccentricity"],
                         dict(zip("abcd", [3, None, None, None])))
        g.link("a", "other", "a")
        g.link("b", "other", "a")
        self.assertAlmostEqual(ga.density(g, predicates=["r"]), .5)
        self.assertAlmostEqual(ga.density(g), .5)
        weights = dict(zip(g.edges[:3], [1, 2, 4]))
        self.assertEqual(ga.distance_summary(g, predicates=["r"], weights=weights),
                         {"eccentricity": dict(zip("abcd", [7, 6, 4, 7])),
                          "radius": 4, "diameter": 7})
        g.add("q", "Concept")
        self.assertIsNone(ga.distance_summary(g)["radius"])
        self.assertEqual(ga.distance_summary(graph("a", [])),
                         {"eccentricity": {"a": 0}, "radius": 0, "diameter": 0})
        self.assertEqual(ga.distance_summary(graph("", [])),
                         {"eccentricity": {}, "radius": None, "diameter": None})
        self.assertEqual(ga.density(graph("a", [])), 0)

    def test_distance_summary_reuses_distance_only_bfs(self):
        from unittest.mock import patch

        rng = random.Random(578)
        for case in range(12):
            nodes = [f"node-{i}" for i in range(case)]
            edges = [(s, t) for s in nodes for t in nodes if rng.random() < .25]
            g = graph(nodes, edges)
            if len(nodes) > 1:
                g.link(nodes[0], "other", nodes[-1])
            before = (list(g.nodes), list(g.edges))
            weights = dict.fromkeys(g.edges, 1)
            for direction in ("out", "in", "both"):
                for predicates in (None, ["r"], ["other"], []):
                    with self.subTest(case=case, direction=direction, predicates=predicates):
                        expected = ga.distance_summary(
                            g, predicates=predicates, direction=direction, weights=weights)
                        with (
                            patch.object(ga, "_unweighted", side_effect=AssertionError(
                                "distance summary must not count shortest paths")),
                            patch.object(ga, "_breadth_first", wraps=ga._breadth_first) as search,
                        ):
                            actual = ga.distance_summary(
                                g, predicates=predicates, direction=direction)
                            self.assertEqual(actual, expected)
                            self.assertEqual([call.args[1] for call in search.call_args_list], nodes)
            self.assertEqual(before, (list(g.nodes), list(g.edges)))

    def test_same_community_checks_partition_and_distinct_endpoints(self):
        g = graph("abc", [("a", "b")])
        labels = {"a": 1, "b": 1, "c": 2}
        self.assertEqual(ga.same_community(g, "a", "b", labels=labels), 1)
        self.assertEqual(ga.same_community(g, "a", "c", labels=labels), 0)
        with self.assertRaises(ValueError):
            ga.same_community(g, "a", "b", labels={"a": 1})
        with self.assertRaises(ValueError):
            ga.same_community(g, "a", "a", labels=labels)
        with self.assertRaises(ValueError):
            ga.same_community(g, "a", "missing", labels=labels)


class CutAndMatchingTests(unittest.TestCase):
    def test_low_links_and_blocks(self):
        g = graph("abcdefq", [("a", "b"), ("b", "c"), ("c", "a"),
                             ("c", "d"), ("d", "e"), ("e", "f"), ("f", "d")])
        g.link("d", "other", "c")
        g.link("q", "r", "q")
        before = list(g.edges)
        self.assertEqual(ga.bridges(g), [("c", "d")])
        self.assertEqual(ga.articulation_points(g), ["c", "d"])
        self.assertEqual(ga.biconnected_components(g),
                         [["a", "b", "c"], ["c", "d"], ["d", "e", "f"], ["q"]])
        self.assertEqual(ga.articulation_points(g, predicates=["other"]), [])
        self.assertEqual(before, g.edges)
        chain = graph([str(i) for i in range(1500)],
                      [(str(i), str(i+1)) for i in range(1499)])
        self.assertEqual(len(ga.articulation_points(chain)), 1498)
        self.assertEqual(len(ga.biconnected_components(chain)), 1499)

    def test_articulation_against_vertex_deletion_oracle(self):
        nodes = list("abcde")
        potential = list(combinations(nodes, 2))
        rng = random.Random(31)
        for case in range(48):
            edges = [pair for pair in potential if rng.random() < .45]
            g = graph(nodes, edges)
            base = len(ga.weakly_connected_components(g))
            expected = []
            for node in nodes:
                cut = graph([n for n in nodes if n != node],
                            [(a, b) for a, b in edges if node not in (a, b)])
                if len(ga.weakly_connected_components(cut)) > base:
                    expected.append(node)
            with self.subTest(case=case):
                self.assertEqual(ga.articulation_points(g), expected)
                blocks = ga.biconnected_components(g)
                self.assertEqual(set(n for block in blocks for n in block), set(nodes))
                for a, b in edges:
                    self.assertEqual(sum(a in group and b in group for group in blocks), 1)

    def test_bipartite_matching_exhaustive_small_oracle(self):
        left, right = "ab", "xyz"
        possible = [(a, b) for a in left for b in right]
        for mask in range(1 << len(possible)):
            edges = [e for i, e in enumerate(possible) if mask & (1 << i)]
            g = graph(left + right, edges)
            result = ga.hopcroft_karp(g, left=list(left))
            optimum = max((len(pairs) for k in range(3) for pairs in combinations(edges, k)
                           if len({a for a, _ in pairs}) == len(pairs)
                           and len({b for _, b in pairs}) == len(pairs)), default=0)
            with self.subTest(mask=mask):
                self.assertEqual(result["cardinality"], optimum)
                cover = set(result["minimum_vertex_cover"])
                self.assertEqual(len(cover), optimum)
                self.assertTrue(all(a in cover or b in cover for a, b in edges))
                self.assertTrue(all(pair in edges for pair in result["pairs"]))
                self.assertEqual(len({a for a, _ in result["pairs"]}), optimum)
                self.assertEqual(len({b for _, b in result["pairs"]}), optimum)
                self.assertEqual(ga.hopcroft_karp(g)["cardinality"], optimum)
        g = graph("abxy", [("a", "x"), ("a", "y"), ("b", "x")])
        self.assertEqual(set(ga.hopcroft_karp(g, left=["a", "b"])["pairs"]),
                         {("a", "y"), ("b", "x")})

    def test_bipartite_partition_invalid(self):
        g = graph("abcq", [("a", "b"), ("b", "c")])
        self.assertEqual(ga.bipartite_partition(g), {"left": ["a", "c", "q"], "right": ["b"]})
        with self.assertRaises(ValueError):
            ga.hopcroft_karp(g, left=["a", "b"])
        g.link("c", "r", "a")
        self.assertIsNone(ga.bipartite_partition(g))
        with self.assertRaises(ValueError):
            ga.hopcroft_karp(g)
        g = graph("a", [("a", "a")])
        self.assertIsNone(ga.bipartite_partition(g))
        self.assertEqual(ga.hopcroft_karp(graph("", []))["cardinality"], 0)


class ExtraTraversalTests(unittest.TestCase):
    def test_eulerian_occurrences_and_direction(self):
        g = graph("abcq", [("a", "b"), ("b", "a"), ("a", "a"), ("a", "c")])
        g.link("a", "other", "b")
        g.link("b", "other", "a")
        for directed in (True, False):
            report = ga.eulerian_trail(g, directed=directed, start="a")
            self.assertIsNotNone(report)
            self.assertEqual(report["nodes"][0], "a")
            self.assertEqual(report["nodes"][-1], "c")
            self.assertFalse(report["circuit"])
            self.assertCountEqual(report["edges"], g.edges)
            for u, v, (s, _, t) in zip(report["nodes"], report["nodes"][1:], report["edges"]):
                self.assertTrue((u, v) == (s, t) or not directed and (u, v) == (t, s))
        self.assertIsNone(ga.eulerian_trail(g, start="c"))
        self.assertIsNone(ga.eulerian_trail(g, start="q", directed=False))
        self.assertTrue(ga.eulerian_trail(g, predicates=["other"])["circuit"])
        bad = graph("abcd", [("a", "b"), ("b", "a"), ("c", "d"), ("d", "c")])
        self.assertIsNone(ga.eulerian_trail(bad))
        self.assertIsNone(ga.eulerian_trail(bad, directed=False))
        self.assertEqual(ga.eulerian_trail(graph("ab", []), start="b"),
                         {"nodes": ["b"], "edges": [], "circuit": True})
        self.assertIsNone(ga.eulerian_trail(graph("abc", [("a", "b"), ("a", "c")])))

    def test_floyd_warshall_cross_algorithm(self):
        g = graph("abcdq", [("a", "b"), ("b", "c"), ("a", "c"), ("c", "d")])
        weights = dict(zip(g.edges, [3, 2, 9, 1]))
        self.assertEqual(ga.floyd_warshall(g, weights=weights),
                         ga.all_pairs_shortest_paths(g, weights=weights))
        weights[g.edges[1]] = -2
        result = ga.floyd_warshall(g, weights=weights)
        self.assertEqual(result["a"]["d"], 2)
        for n in g.nodes:
            self.assertEqual(result[n], ga.bellman_ford(g, n, weights=weights)["distance"])
        g.link("q", "r", "q")
        weights[g.edges[-1]] = -1
        with self.assertRaisesRegex(ValueError, "negative cycle"):
            ga.floyd_warshall(g, weights=weights)

    def test_maximal_cliques_exhaustive_subset_oracle(self):
        nodes = list("abcde")
        rng = random.Random(47)
        for case in range(32):
            edges = [e for e in combinations(nodes, 2) if rng.random() < .55]
            pairs = {frozenset(e) for e in edges}
            g = graph(nodes, edges)
            all_cliques = [frozenset(group) for k in range(1, len(nodes)+1)
                           for group in combinations(nodes, k)
                           if all(frozenset(pair) in pairs for pair in combinations(group, 2))]
            expected = {group for group in all_cliques if not any(group < c for c in all_cliques)}
            actual = ga.maximal_cliques(g)
            with self.subTest(case=case):
                self.assertEqual({frozenset(c) for c in actual}, expected)
                self.assertEqual(len(actual), len(expected))
                self.assertEqual(len(ga.maximum_clique(g)), max(map(len, expected)))
        self.assertEqual(ga.maximal_cliques(graph("", [])), [])
        self.assertEqual(ga.maximum_clique(graph("q", [])), ["q"])
        with self.assertRaisesRegex(ValueError, "budget"):
            ga.maximal_cliques(graph("abc", [("a", "b"), ("b", "c")]), max_states=1)


class WeightedAndHamiltonianTests(unittest.TestCase):
    def test_weighted_matching_cardinality_then_cost(self):
        from itertools import combinations as subsets
        rng = random.Random(29)
        pairs = [(a, b) for a in "abc" for b in "xyz"]
        for case in range(25):
            edges = [e for e in pairs if rng.random() < .65]
            g = graph("abcxyzq", edges)
            costs = {e: rng.randrange(-5, 8) for e in g.edges}
            result = ga.weighted_bipartite_matching(g, costs=costs, left=list("abc"))
            feasible = [(0, 0)]
            for k in range(1, 4):
                for chosen in subsets(g.edges, k):
                    if len({s for s, _, _ in chosen}) == k and len({t for _, _, t in chosen}) == k:
                        feasible.append((k, sum(costs[e] for e in chosen)))
            optimum = min(feasible, key=lambda x: (-x[0], x[1]))
            with self.subTest(case=case):
                self.assertEqual((result["cardinality"], result["cost"]), optimum)
                self.assertEqual(result["cardinality"], ga.hopcroft_karp(g, left=list("abc"))["cardinality"])
                self.assertEqual(sum(costs[e] for e in result["edges"]), result["cost"])
                self.assertIn("q", result["unmatched_right"])
        g = graph("ab", [("a", "b")])
        g.link("b", "other", "a")
        costs = dict(zip(g.edges, [4, -2]))
        result = ga.weighted_bipartite_matching(g, costs=costs, left=["a"])
        self.assertEqual(result["pairs"], [("a", "b")])
        self.assertEqual(result["edges"], [g.edges[1]])
        self.assertEqual(result["cost"], -2)
        with self.assertRaises(ValueError):
            ga.weighted_bipartite_matching(g, costs={})
        with self.assertRaises(ValueError):
            ga.weighted_bipartite_matching(g, costs={e: True for e in g.edges})
        with self.assertRaises(ValueError):
            ga.weighted_bipartite_matching(g, costs=costs, left=["a", "b"])

    def test_held_karp_against_permutations(self):
        from itertools import permutations
        rng = random.Random(34)
        nodes = list("abcde")
        for case in range(30):
            edges = [(a, b) for a in nodes for b in nodes if a != b and rng.random() < .6]
            g = graph(nodes, edges)
            weights = {e: rng.randrange(0, 10) for e in g.edges}
            by_pair = {(a, b): weights[a, "r", b] for a, b in edges}
            candidates = []
            for tail in permutations(nodes[1:]):
                path = ["a", *tail, "a"]
                arcs = list(zip(path, path[1:]))
                if all(e in by_pair for e in arcs):
                    candidates.append(sum(by_pair[e] for e in arcs))
            with self.subTest(case=case):
                result = ga.traveling_salesman(g, start="a", direction="out", weights=weights)
                hamilton = ga.hamiltonian_path(g, start="a", cycle=True)
                if not candidates:
                    self.assertIsNone(result)
                    self.assertIsNone(hamilton)
                else:
                    self.assertEqual(result["distance"], min(candidates))
                    path = result["path"]
                    self.assertEqual(path[0], path[-1])
                    self.assertCountEqual(path[:-1], nodes)
                    self.assertEqual(sum(by_pair[e] for e in zip(path, path[1:])), min(candidates))
                    self.assertCountEqual(hamilton[:-1], nodes)
        chain = graph("abc", [("a", "b"), ("b", "c")])
        self.assertEqual(ga.hamiltonian_path(chain, end="c"), list("abc"))
        self.assertIsNone(ga.hamiltonian_path(chain, end="a"))
        self.assertIsNone(ga.hamiltonian_path(chain, cycle=True))
        self.assertIsNone(ga.hamiltonian_path(graph("ab", [("a", "b")]), cycle=True, direction="both"))
        self.assertEqual(ga.hamiltonian_path(graph("a", [])), ["a"])
        self.assertEqual(ga.traveling_salesman(graph("a", [])), {"path": ["a", "a"], "distance": 0})
        self.assertIsNone(ga.traveling_salesman(graph("", [])))
        self.assertEqual(ga.traveling_salesman(graph("ab", [("a", "b")]))["distance"], 2)
        with self.assertRaisesRegex(ValueError, "budget"):
            ga.traveling_salesman(chain, max_states=1)

    def test_all_simple_paths_against_permutations(self):
        from itertools import permutations
        g = graph("abcd", [("a", "b"), ("a", "c"), ("b", "c"),
                           ("c", "b"), ("b", "d"), ("c", "d"), ("b", "a")])
        g.link("a", "other", "b")
        actual = ga.all_simple_paths(g, "a", "d")
        arcs = {(a, b) for a, _, b in g.edges}
        expected = []
        for k in range(3):
            for middle in permutations("bc", k):
                path = ["a", *middle, "d"]
                if all(e in arcs for e in zip(path, path[1:])):
                    expected.append(path)
        self.assertCountEqual(actual, expected)
        self.assertEqual(ga.all_simple_paths(g, "a", "d", cutoff=2),
                         [["a", "b", "d"], ["a", "c", "d"]])
        self.assertEqual(ga.all_simple_paths(g, "a", "a", cutoff=0), [["a"]])
        self.assertEqual(ga.all_simple_paths(g, "d", "a"), [])
        with self.assertRaisesRegex(ValueError, "budget"):
            ga.all_simple_paths(g, "a", "d", max_states=1)
        with self.assertRaisesRegex(ValueError, "budget"):
            ga.all_simple_paths(g, "a", "d", max_paths=1)


class MatrixAndKatzTests(unittest.TestCase):
    def test_graph_matrices_invariants(self):
        g = graph("abcd", [("a", "b"), ("b", "c"), ("a", "a")])
        g.link("b", "other", "a")
        weights = dict(zip(g.edges, [2, 3, 100, 5]))
        m = ga.graph_matrices(g, weights=weights)
        self.assertEqual(m["node_ids"], list("abcd"))
        self.assertEqual(m["adjacency"], [[0, 2, 0, 0], [2, 0, 3, 0],
                                          [0, 3, 0, 0], [0, 0, 0, 0]])
        self.assertEqual(m["degree"], [[2, 0, 0, 0], [0, 5, 0, 0],
                                       [0, 0, 3, 0], [0, 0, 0, 0]])
        for i, row in enumerate(m["laplacian"]):
            self.assertAlmostEqual(sum(row), 0)
            for j, value in enumerate(row):
                self.assertEqual(value, m["degree"][i][j] - m["adjacency"][i][j])
                self.assertEqual(value, m["laplacian"][j][i])
        norm = m["normalized_laplacian"]
        self.assertEqual(norm[3], [0, 0, 0, 0])
        self.assertAlmostEqual(norm[0][1], -2 / math.sqrt(10))
        self.assertAlmostEqual(norm[1][1], 1)
        self.assertEqual(ga.graph_matrices(graph("", []))["laplacian"], [])

    def test_katz_infinite_tail_and_finite_reuse(self):
        g = graph("ab", [("a", "b"), ("b", "a")])
        result = ga.katz_score(g, "a", "b", attenuation=.5, tolerance=1e-9)
        self.assertTrue(result["converged"])
        expected = .5 / (1 - .25)
        self.assertLessEqual(abs(expected-result["score"]), result["tail_bound"]+1e-15)
        self.assertAlmostEqual(result["score"], ga.katz_walk_score(
            g, "a", "b", attenuation=.5, max_length=result["iterations"]))
        incomplete = ga.katz_score(g, "a", "b", attenuation=.5, max_iterations=1)
        self.assertFalse(incomplete["converged"])
        self.assertEqual(incomplete["score"], .5)
        g.link("a", "r", "a")
        with self.assertRaisesRegex(ValueError, "contraction"):
            ga.katz_score(g, "a", "b", attenuation=.5)


class OccurrenceGraphTests(unittest.TestCase):
    def test_occurrences_parallel_loop_and_directed_witness(self):
        edges = [("a", "r", "b"), ("a", "r", "b"), ("b", "r", "a"), ("a", "r", "a"),
                 ("c", "r", "d")]
        basis = ga.edge_cycle_basis(edges)
        self.assertEqual(basis["counts"], {"nodes": 4, "edges": 5, "components": 2})
        self.assertEqual(basis["independent_cycles"], 3)
        self.assertEqual(len(basis["cycles"]), 3)
        masks = {sum(1 << i for i in cycle) for cycle in basis["cycles"]}
        self.assertEqual(len(masks), 3)
        self.assertEqual(ga.edge_directed_cycle(edges), [3])
        self.assertIsNone(ga.edge_directed_cycle(edges[:2]))
        self.assertEqual(ga.edge_directed_cycle(edges[:3], keys=[3, 1, 2]), [1, 2])
        self.assertEqual(ga.edge_articulation_points(edges), [])
        g = graph("abcd", [("a", "b"), ("b", "a"), ("a", "a"), ("c", "d")])
        self.assertEqual(ga.cycle_basis(g)["independent_cycles"], 2)
        self.assertEqual(ga.directed_cycle(g), [("a", "r", "a")])
        self.assertIsNone(ga.directed_cycle(g, predicates=["other"]))

    def test_dominance_against_vertex_removal_and_cut_reuse(self):
        rng = random.Random(721)
        for _ in range(50):
            nodes = list("abcdef")
            edges = [(s, t) for s in nodes for t in nodes if rng.random() < .22]
            g = graph(nodes, edges)
            roots = rng.sample(nodes, rng.randrange(1, 3))
            base = set(roots)
            for root in roots:
                base.update(g.traverse(root))
            result = ga.immediate_dominators(g, roots)
            self.assertEqual(result["unreachable"], sorted(set(nodes)-base))
            for skip in nodes:
                reachable = set(roots)-{skip}
                stack = list(reachable)
                while stack:
                    n = stack.pop()
                    for s, t in edges:
                        if s == n and t != skip and t not in reachable:
                            reachable.add(t)
                            stack.append(t)
                self.assertEqual(result["dominated"].get(skip, []), sorted(base-reachable))
            self.assertEqual(ga.edge_articulation_points(g.edges, nodes=nodes),
                             sorted(ga.articulation_points(g)))
        g = graph(["a", "b", "c", "d", "z"],
                  [("a", "b"), ("a", "c"), ("b", "d"), ("c", "d")])
        self.assertEqual(ga.immediate_dominators(g, ["a"])["immediate_dominators"],
                         {"a": None, "b": "a", "c": "a", "d": "a"})
        self.assertEqual(ga.immediate_dominators(g, ["d"], direction="in")["immediate_dominators"],
                         {"d": None, "b": "d", "c": "d", "a": "d"})
        chain = [(str(i), "r", str(i+1)) for i in range(1200)]
        deep = ga.edge_dominators(chain, ["0"])
        self.assertEqual(len(deep["dominated"]["0"]), 1201)
        self.assertEqual(deep["immediate_dominators"]["1200"], "1199")
        for invalid in ([], "a", ["missing"]):
            with self.assertRaises(ValueError):
                ga.immediate_dominators(g, invalid)
        with self.assertRaises(ValueError):
            ga.edge_cycle_basis([("a", "r", "b")], keys=[])
        with self.assertRaises(ValueError):
            ga.edge_directed_cycle([("a", "", "b")])


    def test_fold_preserves_occurrence_policy_and_selected_relations(self):
        edges = [("b", "s", "a"), ("a", "s", "b"), ("b", "s", "a"),
                 ("a", "s", "b"), ("a", "s", "a"), ("b", "r", "a"),
                 ("a", "r", "b"), ("d", "s", "c")]
        self.assertEqual(ga.edge_collapse_reciprocal(edges, {"s": "mutual"}),
                         [6, 5, 4, 1, 3, 7])
        self.assertEqual(ga.edge_collapse_reciprocal(edges, {"s": "undirected"},
                                                     keys=list(reversed(range(8)))),
                         [7, 6, 5, 4, 3, 1])
        g = Graph()
        for node in "abcd":
            g.add(node, "Concept")
        for source, predicate, target in edges:
            g.link(source, predicate, target)
        self.assertEqual(ga.collapse_reciprocal(g, {"s": "mutual"}, predicates=["s"]),
                         [("a", "s", "a"), ("a", "s", "b"), ("d", "s", "c")])
        for invalid in ([], {"": "mutual"}, {"s": "wrong"}, {"s": []}):
            with self.assertRaises(ValueError):
                ga.edge_collapse_reciprocal(edges, invalid)
        self.assertEqual(len(edges), 8)

    def test_missing_chord_matches_independent_pair_enumeration(self):
        rng = random.Random(73)
        for _ in range(100):
            edges = [(rng.choice("abc"), rng.choice("rs"), rng.choice("abc"))
                     for _ in range(rng.randrange(12))]
            keys = list(reversed(range(len(edges))))
            witnesses = [(i, j) for i, (a, _, b) in enumerate(edges)
                         for j, (c, _, d) in enumerate(edges)
                         if b == c and a != d
                         and all((s, t) != (a, d) for s, _, t in edges)]
            expected = min(witnesses, key=lambda ij: (keys[ij[0]], ij[0], keys[ij[1]], ij[1]),
                           default=None)
            self.assertEqual(ga.edge_transitivity_witness(edges, keys=keys),
                             None if expected is None else list(expected))
        g = graph("abc", [("a", "b"), ("b", "c")])
        self.assertEqual(ga.transitivity_witness(g), [("a", "r", "b"), ("b", "r", "c")])
        g.link("a", "other", "c")
        self.assertIsNone(ga.transitivity_witness(g))
        self.assertIsNotNone(ga.transitivity_witness(g, predicates=["r"]))
        self.assertIsNone(ga.edge_transitivity_witness([("a", "r", "b"), ("b", "r", "a")]))


class GraphAnalysisCoverageTests(unittest.TestCase):
    def test_multi_source_distances_and_forest(self):
        g = graph("abcdef", [("a", "c"), ("b", "c"), ("c", "d"), ("d", "e")])
        weights = dict(zip(g.edges, [5, 0, 2, 0]))
        before = (list(g.nodes), list(g.edges))
        result = ga.multi_source_dijkstra(g, ["a", "b", "a"], weights=weights)
        self.assertEqual(result["distance"], dict(zip("abcdef", [0, 0, 0, 2, 2, None])))
        self.assertEqual(result["predecessor"], dict(zip("abcdef", [None, None, "b", "c", "d", None])))
        for direction in ("out", "in", "both"):
            result = ga.multi_source_dijkstra(g, ["a", "e"], weights=weights, direction=direction)
            single = [ga.dijkstra(g, n, weights=weights, direction=direction)["distance"]
                      for n in ("a", "e")]
            for node in g.nodes:
                candidates = [row[node] for row in single if row[node] is not None]
                self.assertEqual(result["distance"][node], min(candidates, default=None))
        self.assertEqual(ga.multi_source_dijkstra(g, ["a"]), ga.dijkstra(g, "a"))
        for invalid in ([], "a", ["missing"]):
            with self.assertRaises(ValueError):
                ga.multi_source_dijkstra(g, invalid)
        with self.assertRaises(ValueError):
            ga.multi_source_dijkstra(g, ["a"], weights={**weights, g.edges[0]: -1})
        self.assertEqual(before, (list(g.nodes), list(g.edges)))

    def test_global_cut_against_all_partitions(self):
        rng = random.Random(21)
        nodes = list("abcd")
        for _ in range(20):
            g = graph(nodes, [(s, t) for s in nodes for t in nodes if rng.random() < .45])
            g.link("a", "extra", "b")
            capacities = {e: rng.randrange(4) for e in g.edges}
            original = list(g.edges)
            for directed in (True, False):
                for predicates in (None, ["r"]):
                    selected = [e for e in g.edges if predicates is None or e[1] in predicates]

                    def cost(side):
                        return sum(capacities[s, p, t] for s, p, t in selected
                                   if (s in side and t not in side)
                                   or (not directed and s not in side and t in side))

                    expected = min(cost(set(side)) for k in range(1, len(nodes))
                                   for side in combinations(nodes, k))
                    result = ga.global_minimum_cut(g, capacities=capacities, directed=directed,
                                                  predicates=predicates)
                    a, b = set(result["source_side"]), set(result["sink_side"])
                    self.assertEqual(result["value"], expected)
                    self.assertEqual(cost(a), expected)
                    self.assertTrue(a and b)
                    self.assertEqual(a | b, set(nodes))
                    self.assertFalse(a & b)
            self.assertEqual(g.edges, original)
        self.assertEqual(ga.global_minimum_cut(graph("ab", []))["value"], 0)
        with self.assertRaises(ValueError):
            ga.global_minimum_cut(graph("a", []))
        with self.assertRaises(ValueError):
            ga.global_minimum_cut(graph("ab", [("a", "b")]), capacities={("a", "r", "b"): -1})

    def test_wl_renaming_projection_and_known_collision(self):
        g = graph("abc", [("a", "b"), ("b", "c")], {"a": "Start"})
        renamed = graph("zyx", [("y", "z"), ("x", "y")], {"x": "Start"})
        self.assertEqual(ga.weisfeiler_lehman_hash(g), ga.weisfeiler_lehman_hash(renamed))
        reversed_graph = graph("abc", [("b", "a"), ("c", "b")], {"a": "Start"})
        self.assertNotEqual(ga.weisfeiler_lehman_hash(g), ga.weisfeiler_lehman_hash(reversed_graph))
        g.link("a", "extra", "c")
        self.assertEqual(ga.weisfeiler_lehman_hash(g, predicates=["r"]),
                         ga.weisfeiler_lehman_hash(renamed))
        self.assertNotEqual(ga.weisfeiler_lehman_hash(g), ga.weisfeiler_lehman_hash(renamed))
        ring = graph("abcdef", list(zip("abcdef", "bcdefa")))
        triangles = graph("abcdef", list(zip("abcdef", "bcaefd")))
        self.assertEqual(ga.weisfeiler_lehman_hash(ring), ga.weisfeiler_lehman_hash(triangles))
        with self.assertRaises(ValueError):
            ga.weisfeiler_lehman_hash(g, iterations=-1)

    def test_fastrp_neighborhood_means_and_existing_knn(self):
        g = graph("abcz", [("a", "b"), ("b", "c")])
        original = list(g.edges)
        seed, dimensions = 9, 32
        initial = ga.fast_random_projection(g, dimensions, seed=seed, direction="out",
                                           iteration_weights=(), self_influence=1)
        one = ga.fast_random_projection(g, dimensions, seed=seed, direction="out",
                                       iteration_weights=(1,))
        two = ga.fast_random_projection(g, dimensions, seed=seed, direction="out",
                                       iteration_weights=(0, 1))
        for actual, expected in ((one["a"], initial["b"]), (one["b"], initial["c"]),
                                 (two["a"], initial["c"])):
            for a, b in zip(actual, expected):
                self.assertAlmostEqual(a, b)
        self.assertEqual(one["z"], [0.0]*dimensions)
        self.assertEqual(two["b"], [0.0]*dimensions)
        twin = graph("zcba", [("b", "c"), ("a", "b")])
        self.assertEqual(one, ga.fast_random_projection(twin, dimensions, seed=seed,
                                                        direction="out", iteration_weights=(1,)))
        g.link("a", "r", "c")
        averaged = ga.fast_random_projection(g, dimensions, seed=seed, direction="out",
                                            iteration_weights=(1,))
        # Independent seeded raw projection oracle for the two-neighbor mean.
        rng = random.Random(seed)
        raw = {n: [1.0 if (v := rng.randrange(6)) == 0 else -1.0 if v == 1 else 0.0
                   for _ in range(dimensions)] for n in sorted(g.nodes)}
        vector = [(a + b)/2 for a, b in zip(raw["b"], raw["c"])]
        norm = math.sqrt(sum(v*v for v in vector))
        for a, b in zip(averaged["a"], vector):
            self.assertAlmostEqual(a, b/norm if norm else 0.0)
        self.assertEqual(set(ga.neighbors(one, k=2)), set(g.nodes))
        self.assertEqual(g.edges[:-1], original)
        for kwargs in ({"iteration_weights": ()}, {"iteration_weights": (float("nan"),)},
                       {"seed": True}):
            with self.assertRaises(ValueError):
                ga.fast_random_projection(g, dimensions, **kwargs)
        with self.assertRaises(ValueError):
            ga.fast_random_projection(g, 0)


    def test_fastrp_shared_neighbor_order_against_seeded_oracle(self):
        from itertools import product

        for prefix, reverse in product(("", "節点"), (False, True)):
            nodes = [prefix + n for n in "abcdz"]
            edges = [(prefix + u, p, prefix + v) for u, p, v in (
                ("a", "r", "b"), ("a", "r", "c"), ("b", "r", "a"),
                ("b", "r", "b"), ("c", "r", "d"), ("d", "r", "a"),
                ("a", "other", "b"), ("c", "other", "a"),
            )]
            if reverse:
                nodes.reverse()
                edges.reverse()
            g = Graph()
            for n in nodes:
                g.add(n, "Concept")
            for edge in edges:
                g.link(*edge)
            before = (list(g.nodes), list(g.edges))
            for direction, predicates, dimensions, seed, (weights, influence) in product(
                ("out", "in", "both"), (None, ("r",), ()), (1, 16), (0, 9),
                (((), 1.0), ((0.0, 1.0, -.5), .25)),
            ):
                with self.subTest(prefix=prefix, reverse=reverse, direction=direction,
                                  predicates=predicates, dimensions=dimensions,
                                  seed=seed, weights=weights):
                    # Derive the projection independently from selected edge triples.
                    neighbors = {n: set() for n in nodes}
                    for u, p, v in edges:
                        if predicates is not None and p not in predicates:
                            continue
                        if direction in ("out", "both"):
                            neighbors[u].add(v)
                        if direction in ("in", "both"):
                            neighbors[v].add(u)
                    rng = random.Random(seed)
                    rows = {n: [1.0 if (v := rng.randrange(6)) == 0
                                else -1.0 if v == 1 else 0.0
                                for _ in range(dimensions)] for n in sorted(nodes)}
                    expected = {n: [0.0] * dimensions for n in nodes}

                    def accumulate(weight):
                        if weight:
                            for n, row in rows.items():
                                norm = math.hypot(*row)
                                if norm:
                                    expected[n] = [a + weight * (b / norm)
                                                   for a, b in zip(expected[n], row)]

                    accumulate(influence)
                    for weight in weights:
                        rows = {n: [math.fsum(col) / len(neighbors[n])
                                    for col in zip(*(rows[v] for v in sorted(neighbors[n])))]
                                if neighbors[n] else [0.0] * dimensions for n in nodes}
                        accumulate(weight)
                    actual = ga.fast_random_projection(
                        g, dimensions, predicates=predicates, direction=direction,
                        iteration_weights=weights, self_influence=influence, seed=seed)
                    self.assertEqual(list(actual), nodes)
                    self.assertEqual({n: [v.hex() for v in row] for n, row in actual.items()},
                                     {n: [v.hex() for v in row] for n, row in expected.items()})
                    self.assertEqual((list(g.nodes), list(g.edges)), before)


class OccurrenceOwnershipTests(unittest.TestCase):
    def test_no_old_occurrence_exports(self):
        for name in ("edge_articulation_points", "edge_collapse_reciprocal",
                     "edge_cycle_basis", "edge_directed_cycle", "edge_dominators",
                     "edge_transitivity_witness", "relation_cycles", "topological_order"):
            self.assertIn(name, ga.__all__)
            self.assertFalse(hasattr(kg, name))

    def test_raw_algorithms_run_from_single_file_without_package(self):
        # -I -S excludes the installed package and checkout. The path is the
        # actual module under test, including when the wheel is being tested.
        script = """
from runpy import run_path
import sys
api = run_path(sys.argv[1])
edges = [("a", "r", "b"), ("a", "r", "b"), ("b", "r", "a")]
assert api["edge_directed_cycle"](edges) is not None
assert api["edge_cycle_basis"](edges)["cycles"]
assert api["edge_articulation_points"](edges) == []
assert api["edge_dominators"](edges, ["a"])["immediate_dominators"]["b"] == "a"
assert api["edge_transitivity_witness"]([("a", "r", "b"), ("b", "r", "c")]) == [0, 1]
assert api["edge_collapse_reciprocal"](edges, {"r": "mutual"}) == [0, 1]
rows = [{"source": "b", "target": "c"}, {"source": "a", "target": "c"}]
assert api["topological_order"](rows) == {"order": ["a", "b", "c"], "cycle": None}
assert api["relation_cycles"](rows) == []
cyclic = [{"source": "a", "target": "b"}, {"source": "b", "target": "a"}]
assert api["relation_cycles"](cyclic) == [["a", "b", "a"]]
assert api["topological_order"](cyclic)["order"] == []
assert api["topological_order"](cyclic)["cycle"][0] == api["topological_order"](cyclic)["cycle"][-1]
assert "onto" not in sys.modules and "ontolib" not in sys.modules
"""
        subprocess.run([sys.executable, "-I", "-S", "-c", script,
                        str(Path(ga.__file__).resolve())], check=True)


if __name__ == "__main__":
    unittest.main()
