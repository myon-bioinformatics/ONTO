"""Independent leaf-clade and unrooted split regressions."""
import unittest
from onto import Graph
from ontolib.graph_algorithms import common_ancestors, rooted_tree, tree_lca, tree_partition_distance, tree_partitions


def graph(edges, extra=()):
    g = Graph()
    for n in extra:
        g.add(n, "vertex")
    for a, b in edges:
        g.add(a, "vertex")
        g.add(b, "vertex")
        g.link(a, "edge", b)
    return g


class TreePartitionTests(unittest.TestCase):
    def test_rooted_clades_and_unrooted_split(self):
        edges = [("A", "x"), ("B", "x"), ("C", "y"), ("D", "y"), ("x", "r"), ("y", "r")]
        g = graph(edges)
        self.assertEqual(tree_partitions(g, root="r"),
                         {"rooted": True, "leaves": list("ABCD"), "partitions": [list("AB"), list("CD")]})
        self.assertEqual(tree_partitions(g),
                         {"rooted": False, "leaves": list("ABCD"), "partitions": [list("AB")]})
        self.assertEqual(tree_partitions(graph([(b, a) for a, b in reversed(edges)])), tree_partitions(g))
        self.assertEqual(tree_partitions(g, root="x")["partitions"], [list("CD")])

    def test_star_and_subdivisions(self):
        star = graph([(x, "r") for x in "ABCD"])
        self.assertEqual(tree_partitions(star)["partitions"], [])
        self.assertEqual(tree_partitions(star, root="r")["partitions"], [])
        two = graph([("A", "x"), ("x", "B")])
        self.assertEqual(tree_partitions(two)["partitions"], [])
        g = graph([("A", "x"), ("B", "x"), ("x", "y"), ("C", "y"), ("D", "z"), ("E", "z"), ("y", "z")])
        self.assertEqual(tree_partitions(g)["partitions"], [list("AB"), list("DE")])
        self.assertEqual(tree_partitions(g, root="y")["partitions"], [list("AB"), list("DE")])
        g.link("y", "other", "x")
        self.assertEqual(tree_partitions(g)["partitions"], [list("AB"), list("DE")])
        self.assertEqual(tree_partitions(g, predicates=["edge"])["partitions"], [list("AB"), list("DE")])

    def test_invalid_and_disconnected_cycle(self):
        for g in (graph([]), graph([], extra=["A"]), graph([("A", "B"), ("B", "C"), ("C", "A")]),
                  graph([("A", "B")], extra=["C"]),
                  graph([("A", "B"), ("B", "C"), ("C", "A")], extra=["D"]),
                  graph([("A", "B"), ("A", "A")])):
            with self.subTest(edges=g.edges), self.assertRaises(ValueError):
                tree_partitions(g)
        with self.assertRaises(ValueError):
            tree_partitions(graph([("A", "B")]), root="missing")
        with self.assertRaises(ValueError):
            tree_partitions(graph([("A", "B")]), predicates="edge")


class RootedTreeTests(unittest.TestCase):
    def test_rooted_snapshot_orientation_and_repeat_queries(self):
        edges = [("A", "x"), ("B", "x"), ("x", "r"), ("C", "r")]
        g = graph(edges)
        g.link("r", "unrelated", "A")
        before = list(g.edges)
        tree = rooted_tree(g, predicate="edge")
        self.assertEqual(tree["root"], "r")
        self.assertEqual(tree["leaves"], list("ABC"))
        self.assertEqual(tree["parent"], {"r": None, "x": "r", "A": "x", "B": "x", "C": "r"})
        self.assertEqual(tree["children"], {"A": [], "B": [], "C": [], "r": ["C", "x"], "x": ["A", "B"]})
        self.assertEqual(tree["depth"], {"r": 0, "C": 1, "x": 1, "A": 2, "B": 2})
        for child, parent in edges:
            self.assertLess(tree["order"].index(child), tree["order"].index(parent))
        for nodes in (["A", "B"], ["A", "C"], ["r", "A"], ["x", "A"], ["A", "A"], ["A", "B", "C"]):
            reference = common_ancestors(g, nodes, predicate="edge")
            result = tree_lca(tree, nodes)
            ancestor, = reference["lowest_common_ancestors"]
            self.assertEqual(result["lowest_common_ancestor"], ancestor)
            self.assertEqual(result["ancestor_distances"],
                             {n: reference["ancestor_distances"][n][ancestor] for n in nodes})
        reverse = rooted_tree(graph([(b, a) for a, b in reversed(edges)]),
                              predicate="edge", parent_direction="in", root="r")
        self.assertEqual(reverse, dict(tree, parent_direction="in"))
        self.assertEqual(before, g.edges)
        g.add("D", "vertex")
        g.link("D", "edge", "r")
        self.assertNotIn("D", tree["parent"])
        self.assertIn("D", rooted_tree(g, predicate="edge")["leaves"])

    def test_rooted_invalid_and_deep_tree(self):
        single = rooted_tree(graph([], extra=["a"]), predicate="edge")
        self.assertEqual(tree_lca(single, ["a"]), {"lowest_common_ancestor": "a", "ancestor_distances": {"a": 0}})
        for invalid in (graph([]), graph([("a", "b")], extra=["c"]),
                        graph([("a", "b"), ("a", "c"), ("b", "c")]),
                        graph([("a", "b"), ("x", "y"), ("y", "x")]),
                        graph([("a", "a")])):
            with self.subTest(edges=invalid.edges), self.assertRaises(ValueError):
                rooted_tree(invalid, predicate="edge")
        g = graph([("a", "b")])
        for kwargs in ({"root": "a"}, {"root": "missing"}, {"parent_direction": "both"}):
            with self.assertRaises(ValueError):
                rooted_tree(g, predicate="edge", **kwargs)
        for nodes in ([], "a", ["missing"]):
            with self.assertRaises(ValueError):
                tree_lca(rooted_tree(g, predicate="edge"), nodes)
        deep = rooted_tree(graph([(str(i), str(i+1)) for i in range(1500)]), predicate="edge")
        self.assertEqual(deep["depth"]["0"], 1500)
        self.assertEqual(tree_lca(deep, ["0", "750"])["ancestor_distances"], {"0": 750, "750": 0})

    def test_partition_distance_and_subdivisions(self):
        a = graph([("A", "x"), ("B", "x"), ("C", "y"), ("D", "y"), ("x", "r"), ("y", "r")])
        b = graph([("A", "u"), ("C", "u"), ("B", "v"), ("D", "v"), ("u", "s"), ("v", "s")])
        c = graph([("A", "z"), ("z", "u"), ("B", "u"), ("C", "v"), ("D", "v"), ("u", "s"), ("v", "s")])
        result = tree_partition_distance(a, b, left_root="r", right_root="s")
        self.assertEqual(result["distance"], 4)
        self.assertEqual(result["normalized_distance"], 1)
        self.assertEqual(result["left_only"], [list("AB"), list("CD")])
        self.assertEqual(result["right_only"], [list("AC"), list("BD")])
        self.assertEqual(tree_partition_distance(a, b)["distance"], 2)
        self.assertEqual(tree_partition_distance(a, c, left_root="r", right_root="s")["distance"], 0)
        self.assertEqual(tree_partition_distance(a, c)["distance"], 0)
        star = graph([(x, "r") for x in "ABCD"])
        self.assertEqual(tree_partition_distance(star, star)["normalized_distance"], 0)
        self.assertEqual(tree_partition_distance(a, star)["distance"], 1)
        with self.assertRaises(ValueError):
            tree_partition_distance(a, b, left_root="r")
        with self.assertRaises(ValueError):
            tree_partition_distance(a, graph([("A", "r"), ("E", "r")]))


if __name__ == "__main__":
    unittest.main()
