"""🎚 examples/variables.ttl: every registered variable names itself, says what it is for, and sits inside its own range."""

import math
import unittest
from pathlib import Path

from ontolib import ontology

try:
    from rdflib import RDF, RDFS, Namespace, URIRef
except ModuleNotFoundError:
    RDF = None

REGISTRY = Path(__file__).resolve().parents[1] / "examples/variables.ttl"


@unittest.skipUnless(RDF is not None, "optional exchange dependency rdflib is not installed")
class VariableRegistryTests(unittest.TestCase):
    def test_each_variable_has_a_label_a_purpose_and_a_value_inside_its_range(self):
        graph, sh = ontology.read_graph(REGISTRY), Namespace("http://www.w3.org/ns/shacl#")
        variables = set(graph.subjects(RDF.type, URIRef("urn:onto:Variable")))
        self.assertEqual(variables, set(graph.subjects(RDF.value, None)))        # registered ⇔ has a value
        self.assertIn(URIRef("urn:onto:variable:epsilon"), variables)
        for variable in sorted(variables):
            with self.subTest(variable=str(variable)):
                number = lambda predicate: [float(o) for o in graph.objects(variable, predicate)]
                (value,) = number(RDF.value)
                lows, highs = number(sh.minInclusive) + number(sh.minExclusive), number(sh.maxInclusive) + number(sh.maxExclusive)
                self.assertEqual((len(lows), len(highs)), (1, 1))                 # one bound on each side: a range, decided
                self.assertTrue(all(math.isfinite(x) for x in (value, *lows, *highs)) and lows[0] < highs[0])
                self.assertTrue(all(value >= x for x in number(sh.minInclusive)) and all(value > x for x in number(sh.minExclusive)))
                self.assertTrue(all(value <= x for x in number(sh.maxInclusive)) and all(value < x for x in number(sh.maxExclusive)))
                self.assertIn("ja", {label.language for label in graph.objects(variable, RDFS.label)})
                self.assertTrue(any(str(comment).strip() for comment in graph.objects(variable, RDFS.comment)))
        ontology.statements(graph)                                                # named IRIs only: it survives an exchange

    def test_epsilon_is_registered_as_aoi_decided_it(self):
        """0 < ε ≤ 1/100, at 1e-9 unless moved (Aoi research/epsilon-generality: EPS_LIMIT and the reference ε)."""
        graph, sh = ontology.read_graph(REGISTRY), Namespace("http://www.w3.org/ns/shacl#")
        epsilon = URIRef("urn:onto:variable:epsilon")
        facts = {str(p).rsplit("#", 1)[-1]: float(o) for p, o in graph.predicate_objects(epsilon) if p == RDF.value or str(p).startswith(str(sh))}
        self.assertEqual(facts, {"value": 1e-9, "minExclusive": 0.0, "maxInclusive": 1e-2})


if __name__ == "__main__":
    unittest.main()
