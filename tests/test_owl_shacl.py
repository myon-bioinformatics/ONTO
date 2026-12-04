"""OWL named-axiom inspection and SHACL optional validation boundaries."""
import json
import subprocess
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch

from ontolib import ontology
from ontolib import shacl

ROOT = Path(__file__).resolve().parents[1]

try:
    from rdflib import BNode, Graph, Literal, URIRef
    from rdflib.namespace import OWL, RDF, RDFS, SH
except ModuleNotFoundError:
    Graph = None


class OptionalDependency(unittest.TestCase):
    def test_shacl_inference_is_explicit(self):
        with self.assertRaisesRegex(ValueError, "inference"):
            shacl.check(object(), object(), inference="magic")

    def test_core_does_not_require_pyshacl(self):
        completed = subprocess.run(
            [sys.executable, "-S", "-c",
             "from ontolib import ontology, knowledgegraph, shacl; print(ontology.classes({'x':(['A'],'B')}))"],
            cwd=ROOT, capture_output=True, text=True,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIn("A", completed.stdout)

    def test_shacl_missing_engine_fails_not_automatic_pass(self):
        with patch.dict(sys.modules, {"pyshacl": None}):
            with self.assertRaisesRegex(RuntimeError, r"onto-shared\[shacl\]"):
                shacl.check(object(), object())


@unittest.skipUnless(Graph is not None, "rdflib optional dependency is not installed")
class OwlAxiomTests(unittest.TestCase):
    def test_named_axioms_from_real_turtle_without_inference(self):
        graph = ontology.read_graph(ROOT / "examples/food-ontology.ttl")
        got = ontology.named_axioms(graph)
        self.assertEqual([(row["kind"], row["subject"], row["object"]) for row in got], [
            ("subClassOf", "urn:food:ChickenBreast", "urn:food:Meat"),
            ("subClassOf", "urn:food:Meat", "urn:food:Food"),
        ])
        self.assertFalse(any(row["subject"] == "urn:food:ChickenBreast" and
                             row["object"] == "urn:food:Food" for row in got))
        self.assertEqual(got, ontology.named_axioms(graph))
        self.assertEqual({row["predicate"] for row in got}, {str(RDFS.subClassOf)})

    def test_unsupported_anonymous_axioms_raise(self):
        g = Graph()
        g.add((URIRef("urn:child"), RDFS.subClassOf, BNode()))
        with self.assertRaisesRegex(ValueError, "anonymous or complex"):
            ontology.named_axioms(g)

    def test_disjointness_is_not_closed_world_validation(self):
        g = Graph()
        g.add((URIRef("urn:A"), OWL.disjointWith, URIRef("urn:B")))
        self.assertEqual(ontology.named_axioms(g)[0]["kind"], "disjointWith")
        # No instance typing is supplied; lack of facts is NOT a violation.
        self.assertEqual(ontology.named_axioms(g)[0]["object"], "urn:B")


@unittest.skipUnless(Graph is not None, "rdflib optional dependency is not installed")
class ShaclAdapterTests(unittest.TestCase):
    def report(self, conforms, *, include_result=False):
        g = Graph()
        report = URIRef("urn:report")
        g.add((report, RDF.type, SH.ValidationReport))
        g.add((report, SH.conforms, Literal(conforms)))
        if include_result:
            result = URIRef("urn:r")
            g.add((report, SH.result, result))
            g.add((result, SH.focusNode, URIRef("urn:food:bad")))
            g.add((result, SH.resultPath, URIRef("urn:food:protein_g")))
            g.add((result, SH.resultMessage, Literal("must be nonnegative")))
        return g

    def test_report_and_explicit_inference(self):
        engine = types.ModuleType("pyshacl")
        received = []
        def validate(**kwargs):
            received.append(kwargs)
            return False, self.report(False, include_result=True), "failed"
        engine.validate = validate
        with patch.dict(sys.modules, {"pyshacl": engine}):
            got = shacl.check(Graph(), Graph())
        self.assertEqual(got["conforms"], False)
        self.assertEqual(got["results"][0]["focus"], ["urn:food:bad"])
        self.assertEqual(received[0]["inference"], "none")
        self.assertFalse(received[0]["advanced"])
        self.assertFalse(received[0]["do_owl_imports"])

    def test_inconsistent_report_never_claims_success(self):
        engine = types.ModuleType("pyshacl")
        engine.validate = lambda **kwargs: (True, self.report(False), "contradiction")
        with patch.dict(sys.modules, {"pyshacl": engine}):
            with self.assertRaisesRegex(ValueError, "contradicts"):
                shacl.check(Graph(), Graph())

    def test_real_validation_when_opt_in_engine_is_installed(self):
        try:
            import pyshacl
        except ModuleNotFoundError:
            self.skipTest("pyshacl optional extra not installed")
        data = ontology.read_graph(ROOT / "examples/food-data.ttl")
        shapes = ontology.read_graph(ROOT / "examples/food-shapes.ttl")
        invalid = shacl.check(data, shapes)
        self.assertFalse(invalid["conforms"])
        self.assertTrue(any("protein_g" in path for row in invalid["results"]
                            for path in row.get("path", ())))
        data.remove((URIRef("urn:food:bad"), URIRef("urn:food:protein_g"), None))
        data.add((URIRef("urn:food:bad"), URIRef("urn:food:protein_g"), Literal(3.0)))
        # xsd:double may not satisfy an xsd:decimal shape; use decimal explicitly.
        from decimal import Decimal
        from rdflib.namespace import XSD
        data.remove((URIRef("urn:food:bad"), URIRef("urn:food:protein_g"), None))
        data.add((URIRef("urn:food:bad"), URIRef("urn:food:protein_g"),
                  Literal(Decimal("3.0"), datatype=XSD.decimal)))
        self.assertTrue(shacl.check(data, shapes)["conforms"])


if __name__ == "__main__":
    unittest.main()
