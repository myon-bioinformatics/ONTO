"""OWL named-axiom inspection and SHACL optional validation boundaries."""
import contextlib
import io
import json
import os
import stat
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

import onto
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

    def shapes_with(self, *triples):
        g = Graph()
        shape = URIRef("urn:food:FoodShape")
        g.add((shape, RDF.type, SH.NodeShape))
        g.add((shape, SH.targetClass, URIRef("urn:food:Food")))
        for predicate, obj in triples:
            g.add((shape, predicate, obj))
        return g

    def test_unknown_shacl_terms_are_input_error_not_silent_pass(self):
        # SHACL 1.2 draft terms and a misspelling: a SHACL 1.0 validator
        # would ignore them and pass, so the adapter must refuse by name
        # before the engine runs.
        engine = types.ModuleType("pyshacl")
        def validate(**kwargs):
            raise AssertionError("engine must not run on unknown sh: terms")
        engine.validate = validate
        cases = [
            (URIRef("http://www.w3.org/ns/shacl#uniqueValuesFor"),
             URIRef("urn:food:serial"), "uniqueValuesFor"),
            (URIRef("http://www.w3.org/ns/shacl#singleLine"),
             Literal(True), "singleLine"),
            (URIRef("http://www.w3.org/ns/shacl#minCuont"),
             Literal(1), "minCuont"),
        ]
        for predicate, obj, name in cases:
            with self.subTest(term=name), \
                    patch.dict(sys.modules, {"pyshacl": engine}):
                got = shacl.check(Graph(), self.shapes_with((predicate, obj)))
            self.assertFalse(got["conforms"])
            self.assertEqual(got["error"], "input-error")
            self.assertEqual(got["engine"], "pyshacl")
            self.assertIn("engine_version", got)
            self.assertIn(name, got["results"][0]["message"][0])

    def test_unknown_shacl_class_and_object_terms_are_named(self):
        engine = types.ModuleType("pyshacl")
        engine.validate = lambda **kwargs: (_ for _ in ()).throw(
            AssertionError("engine must not run on unknown sh: terms"))
        g = Graph()
        g.add((URIRef("urn:food:FoodShape"), RDF.type,
               URIRef("http://www.w3.org/ns/shacl#ShapeClass")))
        g.add((URIRef("urn:food:FoodShape"), SH.closed,
               URIRef("http://www.w3.org/ns/shacl#ByTypes")))
        with patch.dict(sys.modules, {"pyshacl": engine}):
            got = shacl.check(Graph(), g)
        self.assertEqual(got["error"], "input-error")
        messages = " ".join(row["message"][0] for row in got["results"])
        self.assertIn("ShapeClass", messages)
        self.assertIn("ByTypes", messages)

    def test_known_core_terms_reach_the_engine_and_record_version(self):
        engine = types.ModuleType("pyshacl")
        engine.validate = lambda **kwargs: (True, self.report(True), "ok")
        shapes = ontology.read_graph(ROOT / "examples/food-shapes.ttl")
        with patch.dict(sys.modules, {"pyshacl": engine}):
            got = shacl.check(Graph(), shapes)
        self.assertTrue(got["conforms"])
        self.assertNotIn("error", got)
        self.assertIn("engine_version", got)

    def test_broken_pattern_is_skipped_not_passed(self):
        # Read but not executable: skipped with conforms null, distinct
        # from input-error, and never a silent pass.
        engine = types.ModuleType("pyshacl")
        engine.validate = lambda **kwargs: (True, self.report(True), "ok")
        shapes = self.shapes_with(
            (SH.property, URIRef("urn:food:proteinShape")))
        shapes.add((URIRef("urn:food:proteinShape"), SH.path,
                    URIRef("urn:food:protein_g")))
        shapes.add((URIRef("urn:food:proteinShape"), SH.pattern,
                    Literal("[unclosed")))
        with patch.dict(sys.modules, {"pyshacl": engine}):
            got = shacl.check(Graph(), shapes)
        self.assertIsNone(got["conforms"])
        self.assertNotIn("error", got)
        self.assertEqual(len(got["skipped"]), 1)
        self.assertEqual(got["skipped"][0]["kind"], "skipped")
        self.assertIn("pattern", got["skipped"][0]["component"][0])
        self.assertIn("not evaluated", got["skipped"][0]["message"][0])

    def test_bad_count_literal_is_skipped_not_passed(self):
        engine = types.ModuleType("pyshacl")
        engine.validate = lambda **kwargs: (True, self.report(True), "ok")
        for value in (Literal("one"), Literal(-1), Literal(1.5)):
            shapes = self.shapes_with((SH.minCount, value))
            with self.subTest(value=str(value)), \
                    patch.dict(sys.modules, {"pyshacl": engine}):
                got = shacl.check(Graph(), shapes)
            self.assertIsNone(got["conforms"])
            self.assertEqual(len(got["skipped"]), 1)
            self.assertIn("minCount", got["skipped"][0]["component"][0])

    def test_engine_crash_over_skipped_constraint_is_no_verdict(self):
        engine = types.ModuleType("pyshacl")
        def validate(**kwargs):
            raise ValueError("bad pattern")
        engine.validate = validate
        shapes = self.shapes_with((SH.pattern, Literal("[unclosed")))
        with patch.dict(sys.modules, {"pyshacl": engine}):
            got = shacl.check(Graph(), shapes)
        self.assertIsNone(got["conforms"])
        self.assertEqual(len(got["skipped"]), 1)
        self.assertEqual(got["results"], [])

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

    def test_negative_fixture_per_food_shape_rule(self):
        # One record that must fail per rule in examples/food-shapes.ttl,
        # so a rule silently stopping being checked turns this red.
        try:
            import pyshacl
        except ModuleNotFoundError:
            self.skipTest("pyshacl optional extra not installed")
        from decimal import Decimal
        from rdflib.namespace import XSD
        shapes = ontology.read_graph(ROOT / "examples/food-shapes.ttl")
        protein = URIRef("urn:food:protein_g")
        bad = URIRef("urn:food:bad")
        cases = {
            "minCount": [],
            "maxCount": [Literal(Decimal("1.0"), datatype=XSD.decimal),
                         Literal(Decimal("2.0"), datatype=XSD.decimal)],
            "datatype": [Literal("three")],
            "minInclusive": [Literal(Decimal("-1.0"), datatype=XSD.decimal)],
        }
        for rule, values in cases.items():
            with self.subTest(rule=rule):
                data = Graph()
                data.add((bad, RDF.type, URIRef("urn:food:Food")))
                for value in values:
                    data.add((bad, protein, value))
                got = shacl.check(data, shapes)
                self.assertFalse(got["conforms"], rule)
                self.assertNotIn("error", got)
                self.assertTrue(any(
                    rule.lower() in component.lower()
                    for row in got["results"]
                    for component in row.get("component", ())), got)


FAKE_LEANRDF = """#!{python}
import json
import sys

args = sys.argv[1:]
assert args[0] == "validate" and "--json" in args, args
data = open(args[args.index("--data") + 1]).read()
shapes = open(args[args.index("--shapes") + 1]).read()
if "minCuont" in shapes:
    print("error: shapes: _:shapes_genid1 uses "
          "<http://www.w3.org/ns/shacl#minCuont>, which LeanRDF does not "
          "support; it is refused, not ignored", file=sys.stderr)
    raise SystemExit(3)
if "sh:pattern" in shapes:
    print(json.dumps({{"verdict": "proven", "conforms": True, "results": [],
        "undetermined": [{{"focus": "urn:food:ok",
                           "shape": "urn:food:FoodShape",
                           "source": "urn:food:proteinShape"}}]}}))
    raise SystemExit(0)
if "urn:food:bad" in data:
    print(json.dumps({{"verdict": "rejected", "conforms": False, "results": [{{
        "focus": "urn:food:bad", "path": "urn:food:protein_g", "value": "-1",
        "source": "urn:food:FoodShape", "component": "MinInclusiveConstraintComponent",
        "severity": "Violation", "messages": ["must be nonnegative"]}}],
        "undetermined": []}}))
    raise SystemExit(1)
print(json.dumps({{"verdict": "proven", "conforms": True, "results": [],
                   "undetermined": []}}))
"""

MISSPELLED_SHAPES = """@prefix sh: <http://www.w3.org/ns/shacl#> .
@prefix food: <urn:food:> .
food:FoodShape a sh:NodeShape ;
    sh:targetClass food:Food ;
    sh:property [ sh:path food:protein_g ; sh:minCuont 1 ] .
"""


class LeanrdfEngineTests(unittest.TestCase):
    """LeanRDF optional engine via a fake binary; the real binary is unverified."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.binary = root / "leanrdf-shacl"
        self.binary.write_text(FAKE_LEANRDF.format(python=sys.executable))
        self.binary.chmod(self.binary.stat().st_mode | stat.S_IXUSR)
        self.data = root / "data.ttl"
        self.shapes = root / "shapes.ttl"
        self.shapes.write_text((ROOT / "examples/food-shapes.ttl").read_text())

    def check(self, data_text):
        self.data.write_text(data_text)
        return shacl.check(self.data, self.shapes, engine="leanrdf", binary=self.binary)

    def test_conforms_exit_0(self):
        got = self.check("@prefix food: <urn:food:> .\nfood:ok a food:Food .\n")
        self.assertTrue(got["conforms"])
        self.assertEqual(got["engine"], "leanrdf")
        self.assertEqual(got["pinned_engine_version"], shacl.LEANRDF_VERSION)
        self.assertEqual(got["exit_code"], 0)
        self.assertEqual(set(got["input_sha256"]), {"data", "shapes"})
        self.assertEqual(got["results"], [])
        self.assertEqual(got["skipped"], [])

    def test_violation_exit_1_normalized(self):
        got = self.check("@prefix food: <urn:food:> .\nfood:bad a food:Food .\n"
                         .replace("food:bad", "<urn:food:bad>"))
        self.assertFalse(got["conforms"])
        self.assertEqual(got["exit_code"], 1)
        self.assertNotIn("error", got)
        self.assertEqual(got["results"][0]["focus"], ["urn:food:bad"])
        self.assertEqual(got["results"][0]["path"], ["urn:food:protein_g"])
        self.assertEqual(got["results"][0]["message"], ["must be nonnegative"])

    def test_undetermined_becomes_skipped_with_null_conforms(self):
        self.shapes.write_text(
            "@prefix sh: <http://www.w3.org/ns/shacl#> .\n"
            "@prefix food: <urn:food:> .\n"
            "food:FoodShape a sh:NodeShape ; sh:targetClass food:Food ;\n"
            "    sh:property [ sh:path food:protein_g ; sh:pattern \"[unclosed\" ] .\n")
        got = self.check("@prefix food: <urn:food:> .\nfood:ok a food:Food .\n")
        self.assertIsNone(got["conforms"])
        self.assertNotIn("error", got)
        self.assertEqual(got["results"], [])
        self.assertEqual(len(got["skipped"]), 1)
        self.assertEqual(got["skipped"][0]["kind"], "skipped")
        self.assertEqual(got["skipped"][0]["shape"], ["urn:food:FoodShape"])
        # The CLI maps a skipped constraint to exit code 2 (no verdict).
        self.data.write_text("@prefix food: <urn:food:> .\nfood:ok a food:Food .\n")
        completed = subprocess.run(
            [sys.executable, "-S", "onto.py", "shacl", str(self.data),
             str(self.shapes), "--engine", "leanrdf",
             "--leanrdf-bin", str(self.binary)],
            cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(completed.returncode, 2, completed.stderr)
        self.assertIsNone(json.loads(completed.stdout)["conforms"])

    def test_misspelled_constraint_exit_3_keeps_name(self):
        self.shapes.write_text(MISSPELLED_SHAPES)
        got = self.check("@prefix food: <urn:food:> .\nfood:ok a food:Food .\n")
        self.assertFalse(got["conforms"])
        self.assertEqual(got["error"], "input-error")
        self.assertEqual(got["exit_code"], 3)
        self.assertIn("minCuont", got["results"][0]["message"][0])

    def test_missing_binary_is_explicit_error_not_pass(self):
        with patch.dict(os.environ, {}, clear=True), \
                patch("ontolib.shacl.shutil.which", return_value=None):
            with self.assertRaisesRegex(RuntimeError, "unverified, not a pass"):
                shacl.check(self.data, self.shapes, engine="leanrdf")

    def test_timeout_is_explicit_error_exit_2(self):
        self.binary.write_text(f"#!{sys.executable}\nimport time\ntime.sleep(30)\n")
        self.data.write_text("@prefix food: <urn:food:> .\nfood:ok a food:Food .\n")
        with patch("ontolib.shacl.LEANRDF_TIMEOUT", 0.5):
            with self.assertRaisesRegex(RuntimeError, "timed out.*unverified, not a pass"):
                shacl.check(self.data, self.shapes, engine="leanrdf", binary=self.binary)
            # In-process so the patched timeout applies to the CLI path too.
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr), self.assertRaises(SystemExit) as caught:
                onto.main(["shacl", str(self.data), str(self.shapes),
                           "--engine", "leanrdf", "--leanrdf-bin", str(self.binary)])
        self.assertEqual(caught.exception.code, 2, stderr.getvalue())
        self.assertIn("timed out", stderr.getvalue())
        self.assertNotIn("Traceback", stderr.getvalue())

    def test_engine_and_inference_are_explicit(self):
        with self.assertRaisesRegex(ValueError, "engine"):
            shacl.check(object(), object(), engine="magic")
        with self.assertRaisesRegex(ValueError, "inference"):
            shacl.check(self.data, self.shapes, engine="leanrdf",
                        binary=self.binary, inference="rdfs")

    def test_cli_exit_codes(self):
        cases = [
            ("@prefix food: <urn:food:> .\nfood:ok a food:Food .\n",
             (ROOT / "examples/food-shapes.ttl").read_text(), 0),
            ("<urn:food:bad> a <urn:food:Food> .\n",
             (ROOT / "examples/food-shapes.ttl").read_text(), 1),
            ("@prefix food: <urn:food:> .\nfood:ok a food:Food .\n",
             MISSPELLED_SHAPES, 2),
        ]
        for data_text, shapes_text, expected in cases:
            self.data.write_text(data_text)
            self.shapes.write_text(shapes_text)
            completed = subprocess.run(
                [sys.executable, "-S", "onto.py", "shacl", str(self.data),
                 str(self.shapes), "--engine", "leanrdf",
                 "--leanrdf-bin", str(self.binary)],
                cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(completed.returncode, expected, completed.stderr)
            self.assertEqual(json.loads(completed.stdout)["engine"], "leanrdf")


if __name__ == "__main__":
    unittest.main()
