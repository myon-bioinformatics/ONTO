"""Hand-calculated, cross-algorithm and negative graph regressions."""
from __future__ import annotations

import math
import unittest
from itertools import combinations, product

from ontolib import graph_algorithms as ga
from onto import CycleError, Graph, GraphError


def graph(nodes, edges):
    result = Graph()
    for node in nodes:
        result.add(node, "Concept")
    for s, p, t in edges:
        result.link(s, p, t)
    return result


class SignedOccurrenceTests(unittest.TestCase):
    def test_signed_orientation_invariance_against_incidence_and_laplacian(self):
        count = 0
        for n in (3, 4, 5, 6, 8):
            nodes = [str(j) for j in range(n)] + ["isolated"]
            edges = [(str(j), "edge", str((j + 1) % n)) for j in range(n)]
            potentials = {node: float(j*j - 2*j) for j, node in enumerate(nodes)}
            # Only this fixture assumes a linear positive edge coefficient.
            weights = [2.0 ** -(j % 3) for j in range(n)]
            drops = ga.edge_potential_drops(edges, potentials)
            self.assertEqual(math.fsum(drops), 0.0)
            self.assertEqual(drops, [potentials[s]-potentials[t] for s, _, t in edges])
            fluxes = [d*w for d, w in zip(drops, weights, strict=True)]
            balance = ga.edge_signed_balance(edges, fluxes, nodes=nodes)
            self.assertEqual(balance, {
                node: math.fsum(f*((t == node)-(s == node))
                                for (s, _, t), f in zip(edges, fluxes, strict=True))
                for node in nodes})
            self.assertEqual(math.fsum(balance.values()), 0.0)
            g = graph(nodes, edges)
            matrix = ga.graph_matrices(g, weights=dict(zip(edges, weights, strict=True)))
            for node, row in zip(matrix["node_ids"], matrix["laplacian"], strict=True):
                self.assertEqual(balance[node], math.fsum(
                    -v*potentials[k] for k, v in zip(matrix["node_ids"], row, strict=True)))
            for flips in product((False, True), repeat=n):
                oriented = [(t,p,s) if flip else (s,p,t) for (s,p,t),flip in zip(edges,flips,strict=True)]
                signs = [(-1 if flip else 1) for flip in flips]
                new_drops = ga.edge_potential_drops(oriented, potentials)
                self.assertEqual(new_drops, [d*sign for d,sign in zip(drops,signs,strict=True)])
                self.assertEqual(ga.edge_signed_balance(oriented, [f*sign for f,sign in zip(fluxes,signs,strict=True)], nodes=nodes), balance)
                count += 1
        self.assertEqual(count, 376)

    def test_cyclic_rotations_and_reflections_orders_one_to_sixteen(self):
        count = 0
        for n in range(1,17):
            nodes = [str(j) for j in range(n)]
            edges = [(str(j), "r", str((j+1)%n)) for j in range(n)]
            g = graph(nodes, edges)
            potentials = {node: float(j*j-2*j) for j,node in enumerate(nodes)}
            # Arbitrary signed values, independent of any constitutive law.
            flows = [float((j%5)-2) for j in range(n)]
            drops = ga.edge_potential_drops(edges,potentials)
            balance = ga.edge_signed_balance(edges,flows,nodes=nodes)
            for shift in range(n):
                for reflected in (False,True):
                    mapping = {node:str((shift + (-j if reflected else j))%n) for j,node in enumerate(nodes)}
                    if reflected:
                        self.assertTrue(ga.graph_anti_automorphism(g,mapping))
                        transformed = [(mapping[t],p,mapping[s]) for s,p,t in edges]
                        sign = -1
                    else:
                        self.assertTrue(ga.graph_automorphism(g,mapping))
                        transformed = [(mapping[s],p,mapping[t]) for s,p,t in edges]
                        sign = 1
                    transformed_phi = {mapping[k]:v for k,v in potentials.items()}
                    self.assertEqual(ga.edge_potential_drops(transformed,transformed_phi), [sign*d for d in drops])
                    self.assertEqual(ga.edge_signed_balance(transformed,[sign*f for f in flows]), {mapping[k]:v for k,v in balance.items()})
                    count += 1
        self.assertEqual(count,272)

    def test_parallel_loop_isolated_and_explicit_source_example(self):
        edges = [("A","edge","B"),("A","edge","B"),("B","edge","A"),("A","loop","A")]
        potentials = {"A":4.0,"B":2.0,"isolated":9.0}
        fluxes = [2.0,3.0,-1.0,1e308]
        original = (list(edges), dict(potentials), list(fluxes))
        self.assertEqual(ga.edge_potential_drops(edges,potentials), [2.,2.,-2.,0.])
        self.assertEqual(ga.edge_signed_balance(edges,fluxes,nodes=["isolated"]), {"A":-6., "B":6., "isolated":0.})
        self.assertEqual((edges,potentials,fluxes),original)
        self.assertEqual(ga.edge_signed_balance([],[],nodes=["isolated"]), {"isolated":0.})
        self.assertEqual(ga.edge_potential_drops([],{}), [])
        ring = [("A","r","B"),("B","r","C"),("C","r","A")]
        drops = ga.edge_potential_drops(ring,{"A":4.,"B":2.,"C":0.})
        # Positive unit-consistent conductance is the fixture's choice, not a graph law.
        self.assertEqual(ga.edge_signed_balance(ring,[d/2 for d in drops]), {"A":-3.,"B":0.,"C":3.})
        self.assertEqual(ga.edge_signed_balance(ring, [(d+e)/2 for d,e in zip(drops,[0.,0.,6.],strict=True)]), {"A":0.,"B":0.,"C":0.})

    def test_signed_occurrence_invalid_and_finite_boundaries(self):
        edge = [("A","r","B")]
        for potentials in ({"A":1}, {"A":1,"B":math.nan}, {"A":1,"B":True}, {"A":1e308,"B":-1e308}, {"A":1,"B":2,"":3}, []):
            with self.subTest(potentials=potentials), self.assertRaises(ValueError):
                ga.edge_potential_drops(edge,potentials)
        for fluxes in ([],[1,2],[math.inf],[math.nan],[True],"1"):
            with self.subTest(fluxes=fluxes), self.assertRaises(ValueError):
                ga.edge_signed_balance(edge,fluxes)
        for nodes in ("isolated",[""],[False]):
            with self.subTest(nodes=nodes), self.assertRaises(ValueError):
                ga.edge_signed_balance(edge,[1],nodes=nodes)
        with self.assertRaises(ValueError):
            ga.edge_signed_balance(edge*2,[1e308,1e308])
        for bad_edges in ([("A","r","")],[("A","B")]):
            with self.assertRaises(ValueError): ga.edge_potential_drops(bad_edges, {})
            with self.assertRaises(ValueError): ga.edge_signed_balance(bad_edges, [0])


class GraphAlgorithmsTest(unittest.TestCase):
    def test_unweighted_lookup_hoist_preserves_order_and_exact_accumulation(self):
        import random
        from collections import deque

        def reference(adj, start):
            dist, sigma, parents = {start: 0}, {start: 1}, {start: []}
            queue, order = deque([start]), []
            while queue:
                node = queue.popleft()
                order.append(node)
                for other in adj[node]:
                    if other not in dist:
                        dist[other], sigma[other], parents[other] = dist[node] + 1, 0, []
                        queue.append(other)
                    if dist[other] == dist[node] + 1:
                        sigma[other] += sigma[node]
                        parents[other].append(node)
            return dist, sigma, parents, order

        rng = random.Random(601)
        for _ in range(24):
            nodes = list("abcdefghij")
            rng.shuffle(nodes)
            edges = [(a, p, b) for a in nodes for b in nodes for p in ("r", "s")
                     if rng.random() < .08]
            rng.shuffle(edges)
            g = graph(nodes, edges)
            for direction in ("out", "in", "both"):
                for predicates in (None, ("r",), ("s",)):
                    adj = ga._adjacency(g, predicates, direction)
                    scores = dict.fromkeys(adj, 0.0)
                    closeness, harmonic = {}, {}
                    for start in adj:
                        expected = reference(adj, start)
                        self.assertEqual(ga._unweighted(adj, start), expected)
                        distances, sigma, parents, order = expected
                        reached, total = len(distances) - 1, sum(distances.values())
                        closeness[start] = reached / total * reached / (len(adj) - 1) if total else 0.0
                        harmonic[start] = math.fsum(1 / d for d in distances.values() if d)
                        delta = dict.fromkeys(order, 0.0)
                        for node in reversed(order):
                            for parent in parents[node]:
                                delta[parent] += (sigma[parent] / sigma[node]) * (1 + delta[node])
                            if node != start:
                                scores[node] += delta[node]
                    if direction == "both":
                        scores = {node: value / 2 for node, value in scores.items()}
                    expected_maps = {"closeness": closeness, "harmonic": harmonic, "betweenness": scores}
                    options = dict(predicates=predicates, direction=direction)
                    combined = ga.path_centralities(g, **options)
                    self.assertEqual(list(combined), list(expected_maps))
                    for name, expected_map in expected_maps.items():
                        for got in (combined[name], getattr(ga, name + "_centrality")(g, **options)):
                            self.assertEqual(list(got), list(expected_map))
                            self.assertEqual([v.hex() for v in got.values()],
                                             [v.hex() for v in expected_map.values()])

    def test_path_centralities_reuses_projection_and_traversal_without_caching(self):
        from unittest.mock import patch

        g = graph("abcdz", [("a", "r", "b"), ("a", "s", "b"), ("b", "r", "c"),
                            ("c", "r", "c"), ("c", "s", "d")])
        options = dict(direction="both", predicates=("r",))
        before = (list(g.nodes), list(g.edges))
        with (patch.object(ga, "_adjacency", wraps=ga._adjacency) as projection,
              patch.object(ga, "_unweighted", wraps=ga._unweighted) as search,
              patch.object(ga, "_breadth_first", wraps=ga._breadth_first) as bfs):
            combined = ga.path_centralities(g, **options)
            self.assertEqual(projection.call_count, 1)
            self.assertEqual(search.call_count, len(g.nodes))
            self.assertEqual(bfs.call_count, 0)
            projection.reset_mock()
            search.reset_mock()
            bfs.reset_mock()
            separate = {name: getattr(ga, name + "_centrality")(g, **options) for name in combined}
            self.assertEqual(combined, separate)
            self.assertEqual(projection.call_count, 3)
            self.assertEqual(search.call_count, len(g.nodes))
            self.assertEqual(bfs.call_count, 2 * len(g.nodes))
        self.assertEqual(before, (list(g.nodes), list(g.edges)))
        self.assertTrue(all(scores["z"] == 0.0 for scores in combined.values()))
        g.link("c", "r", "z")
        refreshed = ga.path_centralities(g, **options)
        self.assertGreater(refreshed["closeness"]["z"], 0.0)
        self.assertEqual(combined["closeness"]["z"], 0.0)
        for nodes in ("", "x"):
            empty_or_single = graph(nodes, [])
            self.assertEqual(ga.path_centralities(empty_or_single),
                             {name: dict.fromkeys(nodes, 0.0) for name in combined})
        with self.assertRaisesRegex(ValueError, "invalid direction"):
            ga.path_centralities(g, direction="invalid")
        for predicates in ("r", ("",), (1,)):
            with self.subTest(predicates=predicates), self.assertRaises(ValueError):
                ga.path_centralities(g, predicates=predicates)

    def test_path_centralities_independent_scores_under_renaming(self):
        from unittest.mock import patch

        edges = [("a", "r", "b"), ("a", "r", "c"), ("b", "r", "d"),
                 ("c", "r", "d"), ("c", "r", "c"), ("a", "s", "d"), ("z", "s", "a")]
        # Filtered diamond and isolate: two equal shortest paths, a self-loop,
        # and excluded shortcut/connection. Values are independent of the solver.
        expected = {
            "out": ((9/16, 1/4, 1/4, 0, 0), (2.5, 1, 1, 0, 0), (0, .5, .5, 0, 0)),
            "in": ((0, 1/4, 1/4, 9/16, 0), (0, 1, 1, 2.5, 0), (0, .5, .5, 0, 0)),
            "both": ((9/16, 9/16, 9/16, 9/16, 0), (2.5, 2.5, 2.5, 2.5, 0),
                     (.5, .5, .5, .5, 0)),
        }
        for labels in (tuple("abcdzrs"),
                       ("起点", "甲", "乙", "終点", "孤立", "依存", "除外")):
            names = dict(zip("abcdzrs", labels))
            ns = [names[n] for n in "abcdz"]
            es = [(names[s], names[p], names[t]) for s, p, t in edges]
            for reverse in (False, True):
                g = graph(ns[::-1] if reverse else ns, es[::-1] if reverse else es)
                before = (list(g.nodes), list(g.edges))
                for direction, scores in expected.items():
                    for selected in (True, False):
                        predicates = (names["r"],) if selected else ()
                        with self.subTest(labels=labels, reverse=reverse, direction=direction,
                                          predicates=predicates):
                            with (patch.object(ga, "_adjacency", wraps=ga._adjacency) as projection,
                                  patch.object(ga, "_unweighted", wraps=ga._unweighted) as search):
                                actual = ga.path_centralities(g, predicates=predicates,
                                                              direction=direction)
                                self.assertEqual(projection.call_count, 1)
                                self.assertEqual(search.call_count, len(ns))
                            want = {measure: dict(zip(ns, values if selected else (0,) * 5))
                                    for measure, values in zip(
                                        ("closeness", "harmonic", "betweenness"), scores)}
                            self.assertEqual(actual, want)
                            for measure in ("closeness", "harmonic"):
                                with (patch.object(ga, "_unweighted", side_effect=AssertionError("unexpected path counting")),
                                      patch.object(ga, "_breadth_first", wraps=ga._breadth_first) as bfs):
                                    score = getattr(ga, measure + "_centrality")(
                                        g, predicates=predicates, direction=direction)
                                    self.assertEqual(score, want[measure])
                                    self.assertEqual(bfs.call_count, len(ns))
                self.assertEqual(before, (list(g.nodes), list(g.edges)))

    def test_longest_selected_shortest_path_matches_nested_public_calls(self):
        import random

        def baseline(g, nodes, **options):
            chosen = None
            for i, left in enumerate(nodes):
                for right in nodes[i + 1:]:
                    path = ga.shortest_path(g, left, right, **options)
                    if path is not None and (chosen is None or len(path) > len(chosen)):
                        chosen = path
            return chosen

        rng = random.Random(578)
        for _ in range(20):
            nodes = list("abcdefghi")
            edges = [(a, p, b) for a in nodes for b in nodes for p in ("r", "s")
                     if rng.random() < .08]
            rng.shuffle(edges)
            g = graph(nodes, edges)
            rng.shuffle(nodes)
            for selected in ([], nodes[:1], nodes[:5], nodes + nodes[:2], [nodes[0]] * 2):
                for direction in ("out", "in", "both"):
                    for predicates in (None, ("r",), ("s",)):
                        options = dict(direction=direction, predicates=predicates)
                        with self.subTest(selected=selected, **options):
                            self.assertEqual(
                                ga.longest_selected_shortest_path(g, selected, **options),
                                baseline(g, selected, **options))
        diamond = graph("abcdez", [("a", "r", "c"), ("a", "r", "b"), ("c", "r", "d"),
                                   ("b", "r", "d"), ("b", "r", "e")])
        self.assertEqual(ga.longest_selected_shortest_path(diamond, ["a", "d", "e", "z"]),
                         ["a", "c", "d"])
        self.assertIsNone(ga.longest_selected_shortest_path(diamond, ["a", "z"], direction="both"))
        with self.assertRaisesRegex(ValueError, "unknown node"):
            ga.longest_selected_shortest_path(diamond, ["a", "missing"])

    def test_longest_selected_shortest_path_reuses_projection_and_search(self):
        from unittest.mock import patch
        g = graph("abcde", [("a", "r", "b"), ("b", "r", "c"), ("c", "r", "d")])
        selected = ["a", "b", "c", "d", "e"]
        before = (list(g.nodes), list(g.edges))
        with (patch.object(ga, "_adjacency", wraps=ga._adjacency) as projection,
              patch.object(ga, "_dijkstra", wraps=ga._dijkstra) as search,
              patch.object(ga, "_restore_path", wraps=ga._restore_path) as restore):
            self.assertEqual(ga.longest_selected_shortest_path(g, selected, direction="both"),
                             ["a", "b", "c", "d"])
            self.assertEqual(projection.call_count, 1)
            self.assertEqual(search.call_count, len(selected) - 1)
            self.assertEqual(restore.call_count, 1)
        self.assertEqual(before, (list(g.nodes), list(g.edges)))

    def test_longest_selected_shortest_path_skips_repeated_sources(self):
        from unittest.mock import patch

        g = graph("abcde", [("a", "r", "b"), ("b", "r", "c"), ("c", "r", "d")])
        before = (list(g.nodes), list(g.edges))
        for selected, expected, sources in (
            (["a", "b", "a", "c", "b", "d", "e"], ["a", "b", "c", "d"], ["a", "b", "c", "d"]),
            (["a"] * 5, ["a"], ["a"]),
            (["e", "a", "e", "a"], ["e"], ["e", "a"]),
        ):
            with self.subTest(selected=selected):
                with patch.object(ga, "_dijkstra", wraps=ga._dijkstra) as search:
                    self.assertEqual(
                        ga.longest_selected_shortest_path(g, iter(selected), direction="both"),
                        expected)
                    self.assertEqual([call.args[1] for call in search.call_args_list], sources)
        self.assertEqual(before, (list(g.nodes), list(g.edges)))

    def test_all_pairs_unit_distances_reuse_bfs_and_preserve_contract(self):
        from unittest.mock import patch

        edges = [("a", "r", "b"), ("a", "s", "b"), ("b", "r", "c"),
                 ("c", "r", "a"), ("c", "s", "c")]
        for names in ("abcd", ("始点", "中間", "終点", "孤立"), ()):
            mapping = dict(zip("abcd", names))
            renamed = [(mapping[s], p, mapping[t]) for s, p, t in edges] if names else []
            for order in (names, tuple(reversed(names))):
                g = graph(order, renamed)
                before = (list(g.nodes), list(g.edges))
                weights = dict.fromkeys(renamed, 1.0)
                for direction, predicates in product(("out", "in", "both"),
                                                      (None, ("r",), ("s",), ())):
                    options = dict(direction=direction, predicates=predicates)
                    with self.subTest(order=order, **options):
                        expected = {n: ga.dijkstra(g, n, **options)["distance"]
                                    for n in g.nodes}
                        with (patch.object(ga, "_adjacency", wraps=ga._adjacency) as projection,
                              patch.object(ga, "_breadth_first", wraps=ga._breadth_first) as bfs,
                              patch.object(ga, "_dijkstra", side_effect=AssertionError("unexpected heap search"))):
                            actual = ga.all_pairs_shortest_paths(g, **options)
                        self.assertEqual(projection.call_count, 1)
                        self.assertEqual(bfs.call_count, len(g.nodes))
                        self.assertEqual(list(actual), list(expected))
                        self.assertEqual(actual, expected)
                        for n, row in actual.items():
                            self.assertEqual(list(row), list(expected[n]))
                            for target, value in row.items():
                                if value is not None:
                                    self.assertIs(type(value), float)
                                    self.assertEqual(value.hex(), expected[n][target].hex())
                        self.assertEqual(ga.all_pairs_shortest_paths(g, weights=weights, **options),
                                         expected)
                self.assertEqual(before, (list(g.nodes), list(g.edges)))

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

    def test_dijkstra_trace_projected_edges_and_actual_queue_order(self):
        import json
        from unittest.mock import patch

        edges = [("S", "heavy", "A"), ("S", "light", "A"),
                 ("S", "link", "B"), ("B", "link", "A"),
                 ("B", "link", "G"), ("A", "link", "G")]
        g = graph("SABGZ", edges)
        weights = dict(zip(edges, [9, 4, 1, 1, 3, 2]))
        before = (list(g.nodes), list(g.edges))
        with patch.object(ga, "_adjacency", wraps=ga._adjacency) as projection:
            trace = ga.dijkstra_trace(g, "S", weights=weights)
            self.assertEqual(projection.call_count, 1)
        self.assertEqual(trace["nodes"], list("SABGZ"))
        self.assertEqual(trace["edges"], [
            {"source": a, "target": b, "weight": w}
            for a, b, w in [("S", "A", 4), ("S", "B", 1), ("A", "G", 2),
                            ("B", "A", 1), ("B", "G", 3)]])
        self.assertEqual([(e["kind"], e["node"], e["cost"])
                          for e in trace["events"] if e["kind"] != "relax"],
                         [("settle", "S", 0), ("settle", "B", 1),
                          ("settle", "A", 2), ("stale", "A", 4),
                          ("settle", "G", 4)])
        relaxations = [e for e in trace["events"] if e["kind"] == "relax"]
        self.assertEqual([(e["source"], e["target"], e["weight"], e["candidate"],
                           e["previous"], e["improved"]) for e in relaxations],
                         [("S", "A", 4, 4, None, True), ("S", "B", 1, 1, None, True),
                          ("B", "A", 1, 2, 4, True), ("B", "G", 3, 4, None, True),
                          ("A", "G", 2, 4, 4, False)])
        self.assertEqual(trace["result"], {
            "distance": dict(zip("SABGZ", [0, 2, 1, 4, None])),
            "predecessor": dict(zip("SABGZ", [None, "B", "S", "B", None]))})
        self.assertEqual(trace["result"], ga.dijkstra(g, "S", weights=weights))
        self.assertEqual(ga.shortest_path(g, "S", "G", weights=weights), ["S", "B", "G"])
        self.assertEqual(json.loads(json.dumps(trace, allow_nan=False)), trace)
        self.assertEqual(before, (list(g.nodes), list(g.edges)))

    def test_dijkstra_trace_replay_and_validation(self):
        import random
        rng = random.Random(902)
        for _ in range(10):
            nodes = list("abcdef")
            edges = [(a, p, b) for a in nodes for b in nodes for p in ("r", "s")
                     if rng.random() < .12]
            rng.shuffle(edges)
            g = graph(nodes, edges)
            weights = {edge: rng.randrange(5) for edge in edges}
            for direction in ("out", "in", "both"):
                for predicates in (None, ("r",), ("s",)):
                    opts = dict(direction=direction, predicates=predicates, weights=weights)
                    with self.subTest(**opts):
                        trace = ga.dijkstra_trace(g, "a", **opts)
                        dist, parent = dict.fromkeys(nodes), dict.fromkeys(nodes)
                        dist["a"] = 0.0
                        settled = set()
                        projected = {(e["source"], e["target"]): e["weight"]
                                     for e in trace["edges"]}
                        for event in trace["events"]:
                            if event["kind"] == "relax":
                                a, b = event["source"], event["target"]
                                self.assertIn(a, settled)
                                self.assertEqual(projected[a, b], event["weight"])
                                self.assertEqual(event["candidate"], dist[a] + event["weight"])
                                self.assertEqual(event["previous"], dist[b])
                                improve = dist[b] is None or event["candidate"] < dist[b]
                                self.assertEqual(event["improved"], improve)
                                if improve:
                                    dist[b], parent[b] = event["candidate"], a
                            elif event["kind"] == "settle":
                                self.assertNotIn(event["node"], settled)
                                self.assertEqual(event["cost"], dist[event["node"]])
                                settled.add(event["node"])
                            else:
                                self.assertEqual(event["kind"], "stale")
                                self.assertGreater(event["cost"], dist[event["node"]])
                        self.assertEqual({"distance": dist, "predecessor": parent},
                                         ga.dijkstra(g, "a", **opts))
                        self.assertEqual(trace["result"], ga.dijkstra(g, "a", **opts))
                        self.assertEqual(settled, {n for n, d in dist.items() if d is not None})
        edge = ("b", "r", "c")
        g = graph("abc", [edge])
        for start, opts in [("missing", {}), ("a", {"direction": "invalid"}),
                            ("a", {"weights": {}}), ("a", {"weights": {edge: -1}}),
                            ("a", {"weights": {edge: float("inf")}}),
                            ("a", {"weights": {edge: True}})]:
            errors = []
            for fn in (ga.dijkstra, ga.dijkstra_trace):
                with self.assertRaises(ValueError) as cm:
                    fn(g, start, **opts)
                errors.append(str(cm.exception))
            self.assertEqual(*errors)

    def test_a_star_trace_exact_events_and_early_goal(self):
        import json
        from unittest.mock import patch

        edges = [("S", "heavy", "A"), ("S", "light", "A"),
                 ("S", "r", "B"), ("B", "r", "A"), ("B", "r", "G"),
                 ("A", "r", "G"), ("G", "r", "Z")]
        g = graph("SABGZQ", edges)
        weights = dict(zip(edges, [9, 4, 1, 1, 6, 5, 0]))
        heuristic = dict(zip("SABGZQ", [2, 1, 2, 0, 0, 0]))
        opts = dict(weights=weights, heuristic=heuristic)
        before = (list(g.nodes), list(g.edges), dict(weights), dict(heuristic))
        with (patch.object(ga, "_adjacency", wraps=ga._adjacency) as projection,
              patch.object(ga, "_a_star", wraps=ga._a_star) as search):
            trace = ga.a_star_trace(g, "S", "G", **opts)
            self.assertEqual(projection.call_count, 1)
            self.assertEqual(search.call_count, 1)
            self.assertEqual(trace["result"], ga.a_star(g, "S", "G", **opts))
            self.assertEqual(search.call_count, 2)
            self.assertNotIn("events", search.call_args.kwargs)
        self.assertEqual(trace["nodes"], list("SABGZQ"))
        self.assertEqual(trace["heuristic"], heuristic)
        self.assertEqual(trace["edges"], [
            {"source": a, "target": b, "weight": w}
            for a, b, w in [("S", "A", 4), ("S", "B", 1), ("A", "G", 5),
                            ("B", "A", 1), ("B", "G", 6), ("G", "Z", 0)]])
        self.assertEqual([(e["kind"], e["node"], e["cost"], e["priority"])
                          for e in trace["events"] if e["kind"] != "relax"],
                         [("settle", "S", 0, 2), ("settle", "B", 1, 3),
                          ("settle", "A", 2, 3), ("stale", "A", 4, 5),
                          ("settle", "G", 7, 7)])
        self.assertEqual([(e["source"], e["target"], e["candidate"],
                           e["previous"], e["improved"])
                          for e in trace["events"] if e["kind"] == "relax"],
                         [("S", "A", 4, None, True), ("S", "B", 1, None, True),
                          ("B", "A", 2, 4, True), ("B", "G", 7, None, True),
                          ("A", "G", 7, 7, False)])
        self.assertEqual(trace["result"], {"path": ["S", "B", "G"], "distance": 7})
        self.assertEqual(json.loads(json.dumps(trace, allow_nan=False)), trace)
        self.assertEqual(before, (list(g.nodes), list(g.edges), weights, heuristic))

    def test_a_star_trace_replay_and_validation(self):
        import random

        rng = random.Random(168)
        for _ in range(12):
            nodes = list("abcdef")
            edges = [(a, p, b) for a in nodes for b in nodes for p in ("r", "s")
                     if rng.random() < .14]
            rng.shuffle(edges)
            g = graph(nodes, edges)
            weights = {edge: rng.randrange(5) for edge in edges}
            for direction in ("out", "in", "both"):
                for predicates in (None, ("r",), ("s",)):
                    for goal in ("a", "c", "f"):
                        opts = dict(direction=direction, predicates=predicates, weights=weights,
                                    heuristic=dict.fromkeys(nodes, 0))
                        with self.subTest(direction=direction, predicates=predicates, goal=goal):
                            trace = ga.a_star_trace(g, "a", goal, **opts)
                            dist, parent = dict.fromkeys(nodes), dict.fromkeys(nodes)
                            dist["a"] = 0.0
                            projected = {(e["source"], e["target"]): e["weight"]
                                         for e in trace["edges"]}
                            settled = set()
                            for event in trace["events"]:
                                if event["kind"] == "relax":
                                    a, b = event["source"], event["target"]
                                    self.assertIn(a, settled)
                                    self.assertEqual(projected[a, b], event["weight"])
                                    self.assertEqual(event["candidate"], dist[a] + event["weight"])
                                    self.assertEqual(event["previous"], dist[b])
                                    improve = dist[b] is None or event["candidate"] < dist[b]
                                    self.assertEqual(event["improved"], improve)
                                    if improve:
                                        dist[b], parent[b] = event["candidate"], a
                                elif event["kind"] == "settle":
                                    node = event["node"]
                                    self.assertNotIn(node, settled)
                                    self.assertEqual(event["cost"], dist[node])
                                    self.assertEqual(event["priority"], dist[node])
                                    settled.add(node)
                                else:
                                    self.assertEqual(event["kind"], "stale")
                                    self.assertGreater(event["cost"], dist[event["node"]])
                            path = None
                            if goal in settled:
                                self.assertEqual(trace["events"][-1]["node"], goal)
                                path = [goal]
                                while path[-1] != "a":
                                    path.append(parent[path[-1]])
                                path.reverse()
                            self.assertEqual(trace["result"], {
                                "path": path, "distance": dist[goal] if path else None})
                            self.assertEqual(trace["result"], ga.a_star(g, "a", goal, **opts))
                            self.assertEqual(trace["result"]["distance"], ga.dijkstra(
                                g, "a", direction=direction, predicates=predicates,
                                weights=weights)["distance"][goal])
        edge = ("b", "r", "c")
        g = graph("abc", [edge])
        for start, goal, opts in [
            ("missing", "c", {}), ("a", "missing", {}),
            ("a", "c", {"direction": "invalid"}), ("a", "c", {"weights": {}}),
            ("a", "c", {"weights": {edge: -1}}), ("a", "c", {"weights": {edge: float("inf")}}),
            ("a", "c", {"weights": {edge: True}}),
            ("a", "c", {"heuristic": {"a": 0, "c": 0}}),
            ("a", "c", {"heuristic": {"a": 0, "b": 2, "c": 0}}),
            ("a", "c", {"heuristic": {"a": 0, "b": 0, "c": 1}}),
            ("a", "c", {"heuristic": {"a": -1, "b": 0, "c": 0}}),
            ("a", "c", {"heuristic": {"a": 0, "b": float("nan"), "c": 0}}),
        ]:
            errors = []
            for fn in (ga.a_star, ga.a_star_trace):
                with self.assertRaises(ValueError) as cm:
                    fn(g, start, goal, **{"heuristic": dict.fromkeys("abc", 0), **opts})
                errors.append(str(cm.exception))
            self.assertEqual(*errors)

    def test_minimum_spanning_forest_trace_exact_events_and_validation(self):
        import json
        from unittest.mock import patch

        edges = [("a", "heavy", "b"), ("b", "r", "a"), ("a", "r", "c"),
                 ("b", "r", "c"), ("d", "r", "e"), ("c", "r", "c")]
        g = graph("abcdef", edges)
        weights = dict(zip(edges, [4, -1, 2, 2, 0, -9]))
        before = (list(g.nodes), list(g.edges), dict(weights))
        with (patch.object(ga, "_adjacency", wraps=ga._adjacency) as projection,
              patch.object(ga, "_minimum_spanning_forest", wraps=ga._minimum_spanning_forest) as search):
            trace = ga.minimum_spanning_forest_trace(g, weights=weights)
            self.assertEqual(projection.call_count, 1)
            self.assertEqual(search.call_count, 1)
            self.assertEqual(trace["result"], ga.minimum_spanning_forest(g, weights=weights))
            self.assertNotIn("events", search.call_args.kwargs)
        self.assertEqual(trace["nodes"], list("abcdef"))
        self.assertEqual([(e["kind"], e["source"], e["target"], e["weight"], e["components"])
                          for e in trace["events"]],
                         [("accept", "a", "b", -1, 5), ("accept", "d", "e", 0, 4),
                          ("accept", "a", "c", 2, 3), ("skip", "b", "c", 2, 3)])
        self.assertEqual(trace["edges"], [
            {"source": a, "target": b, "weight": w}
            for a, b, w in [("a", "b", -1), ("d", "e", 0), ("a", "c", 2), ("b", "c", 2)]])
        self.assertEqual(trace["result"], {
            "edges": [("a", "b", -1), ("d", "e", 0), ("a", "c", 2)], "weight": 1, "components": 3})
        # The existing forest API exposes triples as tuples, represented as arrays in JSON.
        decoded = json.loads(json.dumps(trace, allow_nan=False))
        self.assertEqual(decoded["events"], trace["events"])
        self.assertEqual(decoded["result"]["edges"], [list(e) for e in trace["result"]["edges"]])
        self.assertEqual(before, (list(g.nodes), list(g.edges), weights))
        for invalid in ({}, {**weights, edges[-1]: float("inf")},
                        {**weights, edges[-1]: True}, {**weights, edges[-1]: float("nan")}):
            errors = []
            for fn in (ga.minimum_spanning_forest, ga.minimum_spanning_forest_trace):
                with self.assertRaises(ValueError) as cm:
                    fn(g, weights=invalid)
                errors.append(str(cm.exception))
            self.assertEqual(*errors)
        self.assertEqual(ga.minimum_spanning_forest_trace(graph("", [])),
                         {"nodes": [], "edges": [], "events": [],
                          "result": {"edges": [], "weight": 0.0, "components": 0}})

    def test_minimum_spanning_forest_trace_replay(self):
        import random

        rng = random.Random(168)
        for _ in range(20):
            nodes = list("abcdef")
            rng.shuffle(nodes)
            edges = [(a, p, b) for a in nodes for b in nodes for p in ("r", "s")
                     if rng.random() < .15]
            rng.shuffle(edges)
            g = graph(nodes, edges)
            weights = {edge: rng.randrange(-3, 5) for edge in edges}
            for predicates in (None, ("r",), ("s",)):
                trace = ga.minimum_spanning_forest_trace(g, predicates=predicates, weights=weights)
                projected = {}
                for a, p, b in edges:
                    if a == b or (predicates is not None and p not in predicates):
                        continue
                    key = (a, b) if nodes.index(a) < nodes.index(b) else (b, a)
                    projected[key] = min(projected.get(key, math.inf), weights[(a, p, b)])
                actual = [(e["source"], e["target"], e["weight"]) for e in trace["events"]]
                self.assertEqual(len(actual), len(projected))
                self.assertEqual({(a, b): w for a, b, w in actual}, projected)
                self.assertEqual([w for _, _, w in actual], sorted(projected.values()))
                # Independent replay uses component sets, not the solver's union-find.
                groups = [{node} for node in nodes]
                accepted = []
                for event in trace["events"]:
                    a, b, w = event["source"], event["target"], event["weight"]
                    left = next(group for group in groups if a in group)
                    right = next(group for group in groups if b in group)
                    if left is right:
                        self.assertEqual(event["kind"], "skip")
                    else:
                        self.assertEqual(event["kind"], "accept")
                        left.update(right)
                        groups.remove(right)
                        accepted.append((a, b, w))
                    self.assertEqual(event["components"], len(groups))
                self.assertEqual(trace["result"], {
                    "edges": accepted, "weight": math.fsum(w for _, _, w in accepted),
                    "components": len(groups)})
                self.assertEqual(trace["result"], ga.minimum_spanning_forest(
                    g, predicates=predicates, weights=weights))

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

    def test_closure_reuses_projection_with_cycles_and_renames(self):
        from itertools import product
        from unittest.mock import patch

        # Exhaust all directed graphs on three nodes, including loops.
        # The independent Boolean closure starts with edges, not identity.
        for names in (("a", "b", "c"), ("甲", "乙", "丙")):
            pairs = list(product(names, repeat=2))
            for mask in range(1 << len(pairs)):
                selected = {pair for i, pair in enumerate(pairs) if mask & (1 << i)}
                closure = selected.copy()
                for k in names:
                    closure |= {(a, b) for a, b in pairs
                                if (a, k) in closure and (k, b) in closure}
                edges = [(a, "r", b) for a, b in pairs if (a, b) in selected]
                edges += [(a, "other", b) for a, b in pairs]
                for order in (names, names[::-1]):
                    g = graph(order, edges if order == names else edges[::-1])
                    before = (list(g.nodes), list(g.edges))
                    expected = [(a, b) for a in order for b in order
                                if (a, b) in closure]
                    with self.subTest(names=names, mask=mask, order=order):
                        self.assertEqual(ga.transitive_closure(g, "r"), expected)
                        self.assertEqual(ga.transitive_closure(g, "missing"), [])
                        self.assertEqual((list(g.nodes), list(g.edges)), before)

        g = graph("abcd", [("a", "r", "b"), ("b", "r", "a"),
                           ("c", "other", "d"), ("d", "other", "d")])
        with (patch.object(ga, "_adjacency", wraps=ga._adjacency) as projection,
              patch.object(ga, "_breadth_first", wraps=ga._breadth_first) as search):
            self.assertEqual(ga.transitive_closure(g, "r"),
                             [("a", "a"), ("a", "b"), ("b", "a"), ("b", "b")])
            self.assertEqual(projection.call_count, 1)
            self.assertEqual(search.call_count, 2)
            self.assertIs(search.call_args_list[0].args[0],
                          search.call_args_list[1].args[0])

    def test_closure_sparse_and_dense_results_keep_declaration_order(self):
        # Disjoint three-cycles and a longer chain in the same projection.
        # Expected reachability follows the construction, not another search.
        for prefix in ("node-", "節点-"):
            names = [f"{prefix}{i}" for i in range(96)]
            order = list(range(94, -1, -2)) + list(range(1, 96, 2))
            edges = [(names[i], "r", names[i // 3 * 3 + (i + 1) % 3])
                     for i in range(48)]
            edges += [(names[i], "r", names[i + 1]) for i in range(48, 95)]
            edges += [(names[95], "other", names[0]),
                      (names[0], "other", names[48])]
            expected = [(names[i], names[j]) for i in order for j in order
                        if (i < 48 and j < 48 and i // 3 == j // 3)
                        or (48 <= i < j)]
            g = graph([names[i] for i in order], edges[::-1])
            before = (list(g.nodes), list(g.edges))
            with self.subTest(prefix=prefix):
                self.assertEqual(ga.transitive_closure(g, "r"), expected)
                self.assertEqual(ga.transitive_closure(g, "missing"), [])
                self.assertEqual((list(g.nodes), list(g.edges)), before)

    def test_reduction_against_independent_edge_removal(self):
        # Two opposite topological orders, deliberately different from the
        # graph's insertion order; an unselected predicate may create cycles.
        for order in ("abcd", "dcba"):
            possible = list(combinations(order, 2))
            for mask in range(1 << len(possible)):
                selected = [(s, "r", t) for i, (s, t) in enumerate(possible)
                            if mask & (1 << i)]
                edges = selected[::-1] + [(order[-1], "other", order[0])]
                g = graph("bdac", edges)
                before = (list(g.nodes), list(g.edges))
                expected = []
                for node in g.nodes:
                    for s, p, t in edges:
                        if s != node or p != "r":
                            continue
                        removed = graph(g.nodes, [e for e in edges if e != (s, p, t)])
                        if t not in removed.traverse(s, ("r",)):
                            expected.append((s, t))
                with self.subTest(order=order, mask=mask):
                    self.assertEqual(ga.transitive_reduction(g, "r"), expected)
                    self.assertEqual((list(g.nodes), list(g.edges)), before)
                    data = {"nodes": list(g.nodes.values()),
                            "edges": [{"source": s, "relation": p, "target": t} for s, p, t in edges]}
                    report = ga.dependency_report(data, relation="r")
                    self.assertIsNone(report["cycle"])
                    self.assertEqual(report["duplicates"], [])
                    self.assertEqual({(r["source"], r["target"]) for r in report["redundant"]},
                                     {(s, t) for s, _, t in selected} - set(expected))
                    for row in report["redundant"]:
                        path = row["path"]
                        self.assertGreaterEqual(len(path), 3)
                        self.assertEqual((path[0], path[-1]), (row["source"], row["target"]))
                        self.assertTrue(set(zip(path, path[1:])) <= set(expected))

    def test_dependency_report_cycles_occurrences_and_invalid_input(self):
        from copy import deepcopy
        nodes = [{"id": n, "type": "Module"} for n in "abc"]
        edges = [{"source": s, "target": t, "relation": "imports"}
                 for s, t in ("ab", "bc", "ca", "ab")]
        data = {"nodes": nodes, "edges": edges}
        before = deepcopy(data)
        report = ga.dependency_report(data, relation="imports")
        self.assertEqual(data, before)
        self.assertEqual(report["duplicates"], [{"source": "a", "target": "b", "count": 2}])
        self.assertIsNone(report["redundant"])
        cycle = report["cycle"]
        self.assertEqual(cycle[0], cycle[-1])
        self.assertEqual(set(zip(cycle, cycle[1:])), {("a", "b"), ("b", "c"), ("c", "a")})
        for altered in (dict(data, nodes=nodes[:-1]), dict(data, nodes=nodes * 2),
                        dict(data, nodes=nodes + [{"id": "d"}]),
                        dict(data, edges=[dict(edges[0], relation="")])):
            with self.subTest(altered=altered), self.assertRaises(ValueError):
                ga.dependency_report(altered, relation="imports")
        with self.assertRaises(ValueError):
            ga.dependency_report(data, relation=" ")

    def test_dependency_report_coordinated_renames_and_projection(self):
        # Known graph contract, not an expected result generated by the report.
        # The alternate path is unique; reversing input order must not change it.
        from copy import deepcopy
        from itertools import product

        for renamed, reverse_nodes, reverse_edges, scenario in product(
            (False, True), (False, True), (False, True),
            ("dag", "cycle", "dangling"),
        ):
            names = dict(zip("abcd", ("入口", "pkg.core", "新しいモジュール", "独立")
                             if renamed else ("a", "b", "c", "d"), strict=True))
            relation = "depends_on" if renamed else "imports"
            a, b, c, d = (names[n] for n in "abcd")
            nodes = [{"id": n, "type": kind} for n, kind in
                     ((a, "Entry"), (b, "Module"), (c, "API"), (d, "Module"))]
            edges = [{"source": s, "relation": r, "target": t} for s, r, t in
                     ((a, relation, b), (b, relation, c), (a, relation, c),
                      (a, relation, c), (c, "observes", a), (a, "observes", c))]
            if scenario == "cycle":
                edges.append({"source": c, "relation": relation, "target": a})
            elif scenario == "dangling":
                # Deliberately leave one stale name after a coordinated rename.
                edges[0]["target"] = "missing"
            data = {"nodes": nodes[::-1] if reverse_nodes else nodes,
                    "edges": edges[::-1] if reverse_edges else edges}
            before = deepcopy(data)
            with self.subTest(renamed=renamed, reverse_nodes=reverse_nodes,
                              reverse_edges=reverse_edges, scenario=scenario):
                if scenario == "dangling":
                    with self.assertRaises(ValueError):
                        ga.dependency_report(data, relation=relation)
                else:
                    report = ga.dependency_report(data, relation=relation)
                    self.assertEqual(report["relation"], relation)
                    self.assertEqual(report["duplicates"],
                                     [{"source": a, "target": c, "count": 2}])
                    if scenario == "dag":
                        self.assertIsNone(report["cycle"])
                        self.assertEqual(report["redundant"],
                                         [{"source": a, "target": c, "path": [a, b, c]}])
                    else:
                        self.assertIsNone(report["redundant"])
                        cycle = report["cycle"]
                        self.assertGreaterEqual(len(cycle), 3)
                        self.assertEqual(cycle[0], cycle[-1])
                        self.assertTrue(set(zip(cycle, cycle[1:])) <=
                                        {(a, b), (b, c), (a, c), (c, a)})
                self.assertEqual(data, before)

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
        tied = ga.centrality_ranking({"a": 0, "b": .5, "c": .5, "d": 0}, limit=1)
        self.assertEqual([row["node"] for row in tied], ["b", "c"])
        self.assertEqual({row["rank"] for row in tied}, {1})
        self.assertEqual(ga.shortest_path(g, "a", "c", direction="both"), ["a", "b", "c"])
        self.assertIsNone(ga.shortest_path(g, "a", "d", direction="both"))
        with self.assertRaises(ValueError):
            ga.centrality_ranking({"a": 1}, limit=0)
        with self.assertRaises(ValueError):
            ga.shortest_path(g, "a", "missing")
        model = graph("abcdefghijz", [])
        for left, right in (
            ("a", "b"), ("b", "c"), ("c", "a"), ("c", "d"), ("d", "e"),
            ("e", "f"), ("f", "g"), ("g", "e"), ("h", "a"), ("h", "i"), ("h", "j"),
        ):
            model.link(left, "r", right)
        between = ga.betweenness_centrality(model, direction="both")
        degree = ga.degree_centrality(model, direction="both")
        top = ga.centrality_ranking(between, limit=3)
        self.assertEqual([row["node"] for row in top], ["c", "a", "d"])
        self.assertEqual(top[1]["rank"], top[2]["rank"])
        self.assertEqual(between["z"], 0)
        self.assertNotEqual(
            [row["node"] for row in ga.centrality_ranking(degree, limit=1)],
            [top[0]["node"]],
        )
        self.assertEqual(ga.shortest_path(model, "a", "d", direction="both"), ["a", "c", "d"])

    def test_centrality_ranking_matches_strictly_higher_reference(self):
        import random

        def reference(scores, limit=None):
            rows = sorted(((node, float(score)) for node, score in scores.items()),
                          key=lambda item: (-item[1], item[0]))
            ranked = [{"node": node, "score": score,
                       "rank": 1 + sum(other > score for _, other in rows)}
                      for node, score in rows]
            if limit is None or not ranked:
                return ranked
            cutoff = ranked[min(limit, len(ranked)) - 1]["score"]
            return [row for row in ranked if row["score"] >= cutoff]

        rng = random.Random(701)
        cases = [{}, {"z": -0.0, "a": 0.0, "b": -2, "c": 2, "d": 2, "e": -2},
                 {str(i): 7 for i in range(12)}]
        for count in range(1, 41):
            ids = [f"n{i:03}" for i in range(count)]
            rng.shuffle(ids)
            cases.append({node: rng.choice((-10, -1.25, -0.0, 0, 0.0, 0.5, 5, 10, 10))
                          for node in ids})
        for scores in cases:
            before = list(scores.items())
            for limit in [None, *range(1, len(scores) + 3)]:
                with self.subTest(size=len(scores), limit=limit):
                    got, want = ga.centrality_ranking(scores, limit=limit), reference(scores, limit)
                    self.assertEqual(got, want)
                    # -0.0 and +0.0 tie but their individual output scores
                    # preserve the supplied IEEE sign after float conversion.
                    self.assertEqual([math.copysign(1, row["score"]) for row in got],
                                     [math.copysign(1, row["score"]) for row in want])
                    self.assertEqual(list(scores.items()), before)

    def test_centrality_ranking_validation_and_cutoff(self):
        for scores, message in (([], "scores must be a mapping"), ({"": 1}, "score nodes"),
                                ({1: 1}, "score nodes"), ({"a": True}, "finite numeric"),
                                ({"a": "1"}, "finite numeric"), ({"a": None}, "finite numeric"),
                                ({"a": float("nan")}, "finite numeric"),
                                ({"a": float("inf")}, "finite numeric"),
                                ({"a": -float("inf")}, "finite numeric"),
                                ({"a": 10 ** 1000}, "finite numeric")):
            with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                ga.centrality_ranking(scores, limit=0)  # score validation precedes limit validation
        for scores in ({}, {"a": 1}):
            for limit in (False, True, -1, 0, 1.0, "1", [], float("nan"), float("inf")):
                with self.subTest(scores=scores, limit=limit), self.assertRaisesRegex(ValueError, "limit must be a positive integer"):
                    ga.centrality_ranking(scores, limit=limit)
        scores = {"e": -3, "d": 0, "b": 5, "a": 5, "c": 0}
        self.assertEqual([row["rank"] for row in ga.centrality_ranking(scores)], [1, 1, 3, 3, 5])
        self.assertEqual([row["node"] for row in ga.centrality_ranking(scores, limit=3)],
                         ["a", "b", "c", "d"])
        self.assertEqual(ga.centrality_ranking(scores, limit=100), ga.centrality_ranking(scores))
        self.assertEqual(ga.centrality_ranking({}, limit=1), [])

    def test_triangle_counts_shared_intersections_under_renaming(self):
        # Independently count triples, not neighbor intersections. A second
        # predicate, reciprocal edges and loops exercise the simple projection.
        for names in ("abcd", "甲乙丙丁"):
            nodes = list(names)
            pairs = list(combinations(nodes, 2))
            for mask in range(1 << len(pairs)):
                edges = [(b, "r" if mask & (1 << i) else "q", a)
                         for i, (a, b) in enumerate(pairs)]
                edges += [(a, "q", b) for i, (a, b) in enumerate(pairs)
                          if mask & (1 << i) and i % 2 == 0]
                edges += [(nodes[0], "r", nodes[0])]
                for order in (nodes, nodes[::-1]):
                    g = graph(order, edges if order == nodes else edges[::-1])
                    before = (list(g.nodes), list(g.edges))
                    for selected in (None, ("r",), ("q",)):
                        with self.subTest(names=names, mask=mask,
                                          reversed=order != nodes, selected=selected):
                            projected = {frozenset((a, b)) for a, p, b in edges
                                         if a != b and (selected is None or p in selected)}
                            counts = dict.fromkeys(order, 0)
                            for a, b, c in combinations(nodes, 3):
                                if all(frozenset(pair) in projected
                                       for pair in ((a, b), (a, c), (b, c))):
                                    for node in (a, b, c):
                                        counts[node] += 1
                            expected = {"per_node": counts, "total": sum(counts.values()) // 3}
                            actual = ga.triangle_count(g, predicates=selected)
                            self.assertEqual(actual, expected)
                            self.assertEqual(list(actual["per_node"]), order)
                            # Reuse the independent projection and triple oracle.
                            singleton = dict.fromkeys(order, 1)
                            degrees = {node: sum(node in pair for pair in projected)
                                       for node in order}
                            for k, expected_counts in ((1, singleton), (2, degrees), (3, counts)):
                                clique = ga.clique_count(g, k, predicates=selected)
                                self.assertEqual(clique, {"per_node": expected_counts,
                                                          "total": sum(expected_counts.values()) // k})
                                self.assertEqual(list(clique["per_node"]), order)
                            clustering = ga.clustering_coefficient(g, predicates=selected)
                            self.assertEqual(list(clustering), order)
                            for node in nodes:
                                degree = sum(node in pair for pair in projected)
                                coefficient = 2 * counts[node] / (degree * (degree - 1)) if degree > 1 else 0.0
                                self.assertEqual(clustering[node], coefficient)
                            self.assertEqual((list(g.nodes), list(g.edges)), before)

    def test_small_clique_count_boundaries(self):
        for n in range(3):
            nodes = list("abc"[:n])
            g = graph(nodes, [(a, "r", b) for a, b in combinations(nodes, 2)])
            for k in range(1, 5):
                expected = dict.fromkeys(nodes, math.comb(n - 1, k - 1) if n >= k else 0)
                self.assertEqual(ga.clique_count(g, k),
                                 {"per_node": expected, "total": math.comb(n, k)})
        for k in (0, -1, True, 2.0):
            with self.assertRaises(ValueError):
                ga.clique_count(graph("a", []), k)
        complete = graph("abcd", [(a, "r", b) for a, b in combinations("abcd", 2)])
        self.assertEqual(ga.clique_count(complete, 4),
                         {"per_node": dict.fromkeys("abcd", 1), "total": 1})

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
        self.assertEqual(ga.proper_coloring_count(g, 3), 0)
        triangle = graph("abc", [("a", "r", "b"), ("b", "r", "c"), ("c", "r", "a")])
        self.assertEqual(ga.proper_coloring_count(triangle, 3), 6)
        self.assertEqual(ga.proper_coloring_count(triangle, 2), 0)
        edge = graph("ab", [("a", "r", "b")])
        self.assertEqual(ga.proper_coloring_count(edge, 4), 12)
        self.assertEqual(ga.proper_coloring_count(graph("", []), 0), 1)
        faces = ("U", "D", "N", "S", "E", "W")
        opposite = {("U", "D"), ("N", "S"), ("E", "W")}
        cube = graph(faces, [
            (left, "share", right)
            for i, left in enumerate(faces)
            for right in faces[i + 1:]
            if (left, right) not in opposite and (right, left) not in opposite
        ])
        self.assertEqual(ga.proper_coloring_count(cube, 4), 96)
        with self.assertRaisesRegex(ValueError, "colors"):
            ga.proper_coloring_count(edge, -1)
        wide = graph([f"n{i}" for i in range(ga.MAX_PROPER_COLORING_NODES + 1)], [])
        with self.assertRaisesRegex(ValueError, "limited"):
            ga.proper_coloring_count(wide, 2)

    def test_proper_coloring_reuses_filtered_projection_after_renaming(self):
        from unittest.mock import patch

        for names in (("a", "b", "c"), ("right", "middle", "left")):
            a, b, c = names
            g = graph(names, [(a, "r", b), (b, "r", c), (c, "r", a),
                              (a, "other", a)])
            before = (list(g.nodes), list(g.edges))
            for colors, expected in ((2, 0), (3, 6)):
                for form in (list, tuple, iter):
                    with self.subTest(names=names, colors=colors, form=form.__name__):
                        with patch.object(ga, "_adjacency", wraps=ga._adjacency) as observed:
                            self.assertEqual(ga.proper_coloring_count(
                                g, colors, predicates=form(["r"])), expected)
                            self.assertEqual(observed.call_count, 1)
            self.assertEqual(ga.proper_coloring_count(g, 2, predicates=[]), 8)
            self.assertEqual(ga.proper_coloring_count(g, 3), 0)
            self.assertEqual((list(g.nodes), list(g.edges)), before)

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


class CriticalPathAndIndependentSetTests(unittest.TestCase):
    def test_critical_path_ties_filters_and_reverse(self):
        g = graph("abcde", [("a", "r", "b"), ("b", "r", "d"),
                           ("c", "r", "d"), ("a", "parallel", "b"),
                           ("e", "ignored", "d")])
        durations = dict(zip("abcde", [0.1, 0.2, 0.3, 2, 1]))
        before = list(g.edges)
        result = ga.critical_path(g, durations=durations, predicates=["r", "parallel"])
        self.assertEqual(result["total_duration"], 2.3)
        self.assertEqual(set(result["critical_nodes"]), set("abcd"))
        self.assertEqual(result["shadowed_nodes"], ["e"])
        self.assertEqual(result["slack"], {"a": 0, "b": 0, "c": 0, "d": 0, "e": 1.3})
        self.assertEqual(set(result["critical_edges"]), {("a", "b"), ("b", "d"), ("c", "d")})
        self.assertEqual(result["critical_path_count"], 2)
        reverse = graph("abcde", [(t, p, s) for s, p, t in g.edges])
        self.assertEqual(result, ga.critical_path(reverse, durations=durations,
                                                 predicates=["r", "parallel"], direction="in"))
        self.assertEqual(before, g.edges)

    def test_critical_path_unknown_zero_and_invalid(self):
        g = graph("abc", [("a", "r", "b")])
        unknown = ga.critical_path(g, durations={"a": None, "b": 2, "c": 3})
        self.assertEqual(unknown["missing_duration_nodes"], ["a"])
        self.assertEqual(unknown["earliest_start"], {"a": 0, "b": None, "c": 0})
        self.assertEqual(unknown["earliest_finish"], {"a": None, "b": None, "c": 3})
        for key in ("total_duration", "critical_nodes", "critical_edges", "critical_path_count"):
            self.assertIsNone(unknown[key])
        self.assertEqual(unknown["slack"], dict.fromkeys("abc"))
        zero = ga.critical_path(g, durations=dict.fromkeys("abc", 0))
        self.assertEqual(zero["critical_path_count"], 2)
        self.assertEqual(zero["total_duration"], 0)
        self.assertEqual(ga.critical_path(graph("", []), durations={})["critical_path_count"], 0)
        for bad in (-1, True, math.nan, math.inf, "3", 10**1000):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                ga.critical_path(g, durations={"a": bad, "b": 2, "c": 3})
        with self.assertRaises(ValueError):
            ga.critical_path(g, durations={"a": 0})
        with self.assertRaises(ValueError):
            ga.critical_path(g, durations={"a": 1e308, "b": 1e308, "c": 0})
        with self.assertRaises(ValueError):
            ga.critical_path(g, durations=dict.fromkeys("abc", 1), direction="both")
        g.link("b", "r", "a")
        with self.assertRaises(CycleError):
            ga.critical_path(g, durations=dict.fromkeys("abc", 1))

    def test_critical_path_exhaustive_small_dags(self):
        nodes = "abcd"
        pairs = list(combinations(nodes, 2))
        for mask in range(1 << len(pairs)):
            edges = [pair for i, pair in enumerate(pairs) if mask & (1 << i)]
            g = graph(nodes, [(s, "r", t) for s, t in edges])
            for weights in ((0, 0, 0, 0), (2, 0, 3, 1), (1, 1, 1, 1)):
                durations = dict(zip(nodes, weights))
                paths = []
                # Independent exhaustive enumeration of all source-to-sink paths.
                pending = [(n,) for n in nodes if not any(t == n for s, t in edges)]
                while pending:
                    path = pending.pop()
                    successors = [t for s, t in edges if s == path[-1]]
                    if successors:
                        pending.extend(path + (t,) for t in successors)
                    else:
                        paths.append(path)
                costs = {p: sum(durations[n] for n in p) for p in paths}
                total = max(costs.values())
                critical = [p for p in paths if costs[p] == total]
                result = ga.critical_path(g, durations=durations)
                with self.subTest(mask=mask, weights=weights):
                    self.assertEqual(result["total_duration"], total)
                    self.assertEqual(result["critical_path_count"], len(critical))
                    self.assertEqual(set(result["critical_nodes"]), {n for p in critical for n in p})
                    self.assertEqual(set(result["critical_edges"]),
                                     {e for p in critical for e in zip(p, p[1:])})
                    self.assertEqual(result["slack"],
                                     {n: total - max(costs[p] for p in paths if n in p)
                                      for n in nodes})

    def test_transitive_reduction_preserves_only_declared_invariants(self):
        g = graph("abc", [("a", "r", "b"), ("b", "r", "c"), ("a", "r", "c")])
        reduced = graph("abc", [(s, "r", t) for s, t in ga.transitive_reduction(g, "r")])
        self.assertEqual(set(g.nodes), set(reduced.nodes))
        self.assertEqual(set(ga.transitive_closure(g, "r")), set(ga.transitive_closure(reduced, "r")))
        self.assertEqual(set(g.traverse("a")), set(reduced.traverse("a")))
        self.assertEqual(ga.dijkstra(g, "a")["distance"]["c"], 1)
        self.assertEqual(ga.dijkstra(reduced, "a")["distance"]["c"], 2)
        weights = {edge: 10 if edge == ("a", "r", "c") else 1 for edge in g.edges}
        self.assertEqual(ga.dag_longest_paths(g, weights=weights)["distance"]["c"], 10)
        self.assertEqual(ga.dag_longest_paths(reduced, weights=weights)["distance"]["c"], 2)
        # Zero-lag precedence preserves node-duration timing, not path counts.
        durations = {"a": 1, "b": 0, "c": 2}
        before = ga.critical_path(g, durations=durations)
        after = ga.critical_path(reduced, durations=durations)
        for key in ("total_duration", "earliest_start", "earliest_finish", "slack"):
            self.assertEqual(before[key], after[key])
        self.assertEqual((before["critical_path_count"], after["critical_path_count"]), (2, 1))

    def test_independent_set_exhaustive_five_vertices(self):
        nodes = "abcde"
        pairs = list(combinations(nodes, 2))
        subsets = [set(row) for size in range(len(nodes)+1)
                   for row in combinations(nodes, size)]
        for mask in range(1 << len(pairs)):
            edges = [pair for i, pair in enumerate(pairs) if mask & (1 << i)]
            g = graph(nodes, [(s, "r", t) for s, t in edges])
            chosen = ga.maximum_independent_set(g)
            expected = max(len(row) for row in subsets
                           if all(not {s, t} <= row for s, t in edges))
            with self.subTest(mask=mask):
                self.assertEqual(len(chosen), expected)
                self.assertEqual(len(set(chosen)), expected)
                self.assertTrue(all(not {s, t} <= set(chosen) for s, t in edges))

    def test_independent_set_predicates_loops_ties_and_budget(self):
        g = graph("abcd", [("b", "r", "a"), ("a", "r", "b"),
                           ("a", "parallel", "b"), ("c", "r", "c"),
                           ("d", "ignored", "a")])
        before = list(g.edges)
        self.assertEqual(ga.maximum_independent_set(g, predicates=["r", "parallel"]), ["a", "d"])
        self.assertEqual(ga.maximum_independent_set(g, predicates=[]), list("abcd"))
        self.assertEqual(ga.maximum_independent_set(graph("", [])), [])
        self.assertEqual(ga.maximum_independent_set(graph("a", [("a", "r", "a")])), [])
        with self.assertRaisesRegex(ValueError, "budget"):
            ga.maximum_independent_set(g, max_states=1)
        with self.assertRaises(ValueError):
            ga.maximum_independent_set(g, max_states=0)
        self.assertEqual(g.edges, before)


class SearchTraceTests(unittest.TestCase):
    EDGES = [("S", "heavy", "A"), ("S", "light", "A"), ("S", "link", "B"),
             ("B", "link", "A"), ("B", "link", "G"), ("A", "link", "G")]

    BFS_EVENTS = [("visit", "S", None, 0), ("discover", "A", "S", 1),
                  ("discover", "B", "S", 1), ("visit", "A", "S", 1),
                  ("discover", "G", "A", 2), ("visit", "B", "S", 1),
                  ("seen", "A", "B", None), ("seen", "G", "B", None),
                  ("visit", "G", "A", 2)]
    DFS_EVENTS = [("visit", "S", None, 0), ("visit", "A", "S", 1),
                  ("visit", "G", "A", 2), ("visit", "B", "S", 1),
                  ("seen", "A", "B", None), ("seen", "G", "B", None)]

    def assert_trace_events(self, trace, expected, names=None):
        if names is None:
            names = dict(zip("SABGZ", "SABGZ"))
        events = []
        for kind, node, parent, depth in expected:
            event = {"kind": kind, "node": names[node],
                     "parent": None if parent is None else names[parent]}
            if depth is not None:
                event["depth"] = depth
            events.append(event)
        self.assertEqual(trace["events"], events)

    def test_breadth_first_matches_layers_and_trace_replays_it(self):
        g = graph("SABGZ", self.EDGES)
        self.assertEqual(ga.breadth_first(g, "S"), ["A", "B", "G"])
        trace = ga.breadth_first_trace(g, "S")
        self.assertEqual(trace["result"]["order"], ["S", *ga.breadth_first(g, "S")])
        self.assertEqual(trace["edges"], [{"source": a, "target": b}
                                          for a, b in [("S", "A"), ("S", "B"), ("A", "G"),
                                                       ("B", "A"), ("B", "G")]])
        self.assert_trace_events(trace, self.BFS_EVENTS)
        self.assertNotIn("Z", trace["result"]["order"])

    def test_depth_first_trace_keeps_depth_first_order_and_skipped_entries(self):
        g = graph("SABGZ", self.EDGES)
        trace = ga.depth_first_trace(g, "S")
        self.assertEqual(trace["result"]["order"], ["S", *ga.depth_first(g, "S")])
        visits = [e["node"] for e in trace["events"] if e["kind"] == "visit"]
        self.assertEqual(visits, trace["result"]["order"])
        self.assert_trace_events(trace, self.DFS_EVENTS)

    def test_search_trace_coordinated_rename_preserves_events(self):
        names = dict(zip("SABGZ", ("起点", "甲", "乙", "終点", "孤立")))
        g = graph(names.values(), [(names[a], p, names[b]) for a, p, b in self.EDGES])
        before = (list(g.nodes), list(g.edges))
        for search, expected in ((ga.breadth_first_trace, self.BFS_EVENTS),
                                 (ga.depth_first_trace, self.DFS_EVENTS)):
            with self.subTest(search=search.__name__):
                trace = search(g, names["S"])
                self.assert_trace_events(trace, expected, names)
                self.assertEqual(trace["result"]["order"],
                                 [names[node] for kind, node, _, _ in expected if kind == "visit"])
                self.assertEqual(trace["nodes"], list(names.values()))
        self.assertEqual(before, (list(g.nodes), list(g.edges)))


    def test_search_trace_projection_is_independent_of_shared_solver(self):
        from unittest.mock import patch

        edges = [("S", "r", "A"), ("B", "r", "S"), ("S", "s", "B"),
                 ("S", "r", "S"), ("S", "s", "A"), ("A", "s", "Z")]
        root = ("visit", "S", None, 0)
        loop = ("seen", "S", "S", None)
        a = ("visit", "A", "S", 1)
        b = ("visit", "B", "S", 1)
        da = ("discover", "A", "S", 1)
        db = ("discover", "B", "S", 1)
        sa = ("seen", "S", "A", None)
        sb = ("seen", "S", "B", None)
        cases = {
            "out": ([("S", "A"), ("S", "S"), ("B", "S")],
                    [root, da, loop, a], [root, a, loop]),
            "in": ([("S", "B"), ("S", "S"), ("A", "S")],
                   [root, db, loop, b], [root, b, loop]),
            "both": ([("S", "A"), ("S", "B"), ("S", "S"), ("A", "S"), ("B", "S")],
                     [root, da, db, loop, a, sa, b, sb], [root, a, sa, b, sb, loop]),
        }
        for labels in (("S", "A", "B", "Z", "r", "s"),
                       ("起点", "甲", "乙", "孤立", "依存", "除外")):
            names = dict(zip("SABZrs", labels))
            g = graph([names[n] for n in "SABZ"],
                      [(names[x], names[p], names[y]) for x, p, y in edges])
            before = (list(g.nodes), list(g.edges))
            for direction, (arcs, bfs, dfs) in cases.items():
                for selected in (True, False):
                    predicates = (names["r"],) if selected else ()
                    projected = arcs if selected else []
                    for kind, expected in (("breadth_first", bfs), ("depth_first", dfs)):
                        expected = expected if selected else [root]
                        with self.subTest(labels=labels, direction=direction, predicates=predicates, kind=kind):
                            with patch.object(ga, "_adjacency", wraps=ga._adjacency) as projection, \
                                 patch.object(ga, "_" + kind, wraps=getattr(ga, "_" + kind)) as solver:
                                trace = getattr(ga, kind + "_trace")(g, names["S"],
                                    predicates=predicates, direction=direction)
                                self.assertEqual(projection.call_count, 1)
                                self.assertEqual(solver.call_count, 1)
                            self.assertEqual(trace["start"], names["S"])
                            self.assertEqual(trace["nodes"], [names[n] for n in "SABZ"])
                            self.assertEqual(trace["edges"], [{"source": names[x], "target": names[y]}
                                                               for x, y in projected])
                            self.assert_trace_events(trace, expected, names)
                            self.assertEqual(trace["result"]["order"],
                                             [names[n] for event, n, _, _ in expected if event == "visit"])
            self.assertEqual(before, (list(g.nodes), list(g.edges)))


    def test_search_traces_replay_canonical_orders_under_filters(self):
        import json
        import random
        rng = random.Random(902)
        for _ in range(10):
            nodes = list("abcdef")
            edges = [(a, p, b) for a in nodes for b in nodes for p in ("r", "s")
                     if rng.random() < .15]
            rng.shuffle(edges)
            g = graph(nodes, edges)
            before = (list(g.nodes), list(g.edges))
            for direction in ("out", "in", "both"):
                for predicates in (None, ("r",), ("s",)):
                    opts = dict(direction=direction, predicates=predicates)
                    for trace_name, plain in (("breadth_first_trace", ga.breadth_first),
                                              ("depth_first_trace", ga.depth_first)):
                        with self.subTest(trace=trace_name, **opts):
                            trace = getattr(ga, trace_name)(g, "a", **opts)
                            self.assertEqual(trace["result"]["order"], ["a", *plain(g, "a", **opts)])
                            visited = [e["node"] for e in trace["events"] if e["kind"] == "visit"]
                            self.assertEqual(visited, trace["result"]["order"])
                            self.assertEqual(json.loads(json.dumps(trace)), trace)
            self.assertEqual(before, (list(g.nodes), list(g.edges)))
        for name in ("breadth_first", "breadth_first_trace", "depth_first_trace"):
            with self.assertRaises(ValueError):
                getattr(ga, name)(g, "missing")
            with self.assertRaises(ValueError):
                getattr(ga, name)(g, "a", predicates="r")


if __name__ == "__main__":
    unittest.main()
