"""Independent leaf-clade and unrooted split regressions."""
import unittest
from onto import Graph
from ontolib.graph_algorithms import tree_partitions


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


if __name__ == "__main__":
    unittest.main()
