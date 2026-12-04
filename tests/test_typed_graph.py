"""Canonical typed graph: stdlib-only source and consumer regression contract."""
from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from ontolib.typed_graph import CycleError, Graph, GraphError, aggregate, dependency_order

ROOT = Path(__file__).resolve().parents[1]


class TypedGraphContract(unittest.TestCase):
    def graph(self):
        g = Graph()
        for name, kind in (("a", "Form"), ("b", "Form"), ("c", "Candidate"), ("en", "EnglishSource")):
            g.add(name, kind)
        g.link("c", "proposesForm", "a")
        g.link("c", "forSource", "en")
        g.link("a", "follows", "b")
        g.link("a", "follows", "b")
        return g

    def test_types_and_non_overwriting_properties(self):
        g = self.graph()
        g.add("a", "Form", status="pass")
        g.add("a", "Form", status="fail")
        self.assertEqual(g.nodes["a"]["status"], "pass")
        self.assertEqual([x["id"] for x in g.of_type("Form")], ["a", "b"])
        with self.assertRaises(GraphError):
            g.add("a", "Candidate")

    def test_duplicate_edge_and_direction(self):
        g = self.graph()
        self.assertEqual(len(g.edges), 3)
        self.assertEqual(g.out("c"), ["a", "en"])
        self.assertEqual(g.out("c", "forSource"), ["en"])
        self.assertEqual(g.inc("a"), ["c"])
        self.assertEqual(g.in_edges("b"), [("follows", "a")])
        self.assertEqual(g.reverse_index("forSource"), {"en": ["c"]})

    def test_filter_depth_and_invalid_direction(self):
        g = self.graph()
        self.assertEqual(g.traverse("c", ["proposesForm", "follows"]), ["a", "b"])
        self.assertEqual(g.traverse("b", ["follows", "proposesForm"], direction="in"), ["a", "c"])
        self.assertEqual(g.traverse("c", None, max_depth=1), ["a", "en"])
        with self.assertRaises(ValueError):
            g.traverse("c", direction="up")

    def test_dangling_raises(self):
        g = self.graph()
        g.link("c", "rejectedBy", "missing")
        with self.assertRaisesRegex(GraphError, "dangling"):
            g.validate()

    def test_aggregation_and_dependency_cycle(self):
        items = [{"lang": "pt", "status": "pass"}, {"lang": "de", "status": "untested"}, {"lang": "pt", "status": "pass"}]
        result = aggregate(items, "lang", "status")
        self.assertEqual(list(result), ["de", "pt"])
        self.assertEqual(result["pt"]["pass"], 2)
        order = dependency_order({"follow": {"base"}, "derived": {"follow"}})
        self.assertLess(order.index("base"), order.index("follow"))
        self.assertLess(order.index("follow"), order.index("derived"))
        with self.assertRaises(CycleError):
            dependency_order({"a": {"b"}, "b": {"a"}})

    def test_self_contained_implementation_under_isolation(self):
        with tempfile.TemporaryDirectory() as temporary:
            target = Path(temporary) / "typed_graph.py"
            target.write_bytes((ROOT / "ontolib/typed_graph.py").read_bytes())
            script = (
                "import sys; sys.path.insert(0,'.'); import typed_graph as t;"
                "g=t.Graph();g.add('x','Node');g.add('y','Node');g.link('x','child','y');"
                "assert g.traverse('x',['child'])==['y'];"
                "assert t.dependency_order({'y':{'x'}})==['x','y']"
            )
            result = subprocess.run([sys.executable, "-I", "-S", "-c", script],
                                    cwd=temporary, text=True, capture_output=True, timeout=15)
            self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
