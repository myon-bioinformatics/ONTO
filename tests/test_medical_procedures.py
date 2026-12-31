"""Medical procedure temporal provenance and inter-candidate relations (github.io#1100)."""
from __future__ import annotations

import copy
import datetime
import importlib.util
import json
import unittest
from pathlib import Path

from ontolib import graph_algorithms, knowledgegraph as kg, ontology

from _cli import cli_args

ROOT = Path(__file__).resolve().parents[1]
GRAPH = ROOT / "examples/procedure-guide/medical-procedures.toon"
toon = cli_args.load_vendored("onto_medical_procedures_toon", ROOT / "vendor/ironmate/ironlib/json_structure.py")
PROCEDURES = {
    "proc-medical-deduction-2026",
    "proc-self-medication-2026",
    "proc-high-cost-medical-2026",
}


def load():
    return toon.parse_toon(GRAPH.read_text(encoding="utf-8"))


class MedicalProceduresTests(unittest.TestCase):
    def test_vocabulary_holds_and_graph_builds(self):
        data = load()
        self.assertEqual(data["schema"], "onto.medical-procedures/1")
        self.assertEqual(ontology.violations(data, data["vocabulary"]), [])
        built = kg.build_graph(data["nodes"], data["edges"], schema=data["schema"])
        self.assertEqual(len(built["nodes"]), len(data["nodes"]))
        self.assertEqual(len(built["edges"]), len(data["edges"]))

    def test_procedures_record_tax_year_as_of_verified_on_and_sources(self):
        data = load()
        nodes = {n["id"]: n for n in data["nodes"]}
        procedures = [n for n in data["nodes"] if n["type"] == "Procedure"]
        self.assertEqual({n["id"] for n in procedures}, PROCEDURES)
        for proc in procedures:
            with self.subTest(procedure=proc["id"]):
                self.assertEqual(type(proc["tax_year"]), int)
                self.assertEqual(proc["tax_year"], 2026)
                self.assertEqual(proc["jurisdiction"], "JP")
                self.assertTrue(proc["as_of"])
                self.assertTrue(proc["as_of_label"])
                datetime.date.fromisoformat(proc["verified_on"])
                years = {e["target"] for e in data["edges"]
                         if e["relation"] == "applies_to_year" and e["source"] == proc["id"]}
                self.assertEqual(years, {"year-2026"})
                authorities = {e["source"] for e in data["edges"]
                               if e["relation"] == "administers" and e["target"] == proc["id"]}
                self.assertTrue(authorities)
                for auth in authorities:
                    self.assertEqual(nodes[auth]["type"], "Authority")
                sources = {e["target"] for e in data["edges"]
                           if e["relation"] == "based_on" and e["source"] == proc["id"]}
                self.assertTrue(sources)
                for src in sources:
                    self.assertEqual(nodes[src]["type"], "Source")
                    self.assertTrue(nodes[src]["url"].startswith("https://"))
                    datetime.date.fromisoformat(nodes[src]["verified_on"])
        self.assertEqual(
            nodes["proc-medical-deduction-2026"]["procedure_key"],
            "jp-medical-expense-deduction-ordinary",
        )
        # Every source records as_of/applicable_year; unknown values stay
        # explicitly 未確認 instead of being guessed.
        for src in (n for n in data["nodes"] if n["type"] == "Source"):
            with self.subTest(source=src["id"]):
                if src["as_of"] != "未確認":
                    datetime.date.fromisoformat(src["as_of"])
                if src["applicable_year"] != "未確認":
                    self.assertEqual(type(src["applicable_year"]), int)
        # No procedure keeps an unconfirmed as_of any more: the high-cost
        # benefit records the 2026-08 revision from its MHLW source, and
        # self-medication is backed by NTA No.1129 as well.
        for proc in procedures:
            datetime.date.fromisoformat(proc["as_of"])
        self.assertEqual(nodes["proc-high-cost-medical-2026"]["as_of"], "2026-08-01")
        self.assertEqual(nodes["src-mhlw-kougakuiryou"]["as_of"], "2026-08-01")
        self.assertEqual(nodes["src-mhlw-kougakuiryou"]["applicable_year"], 2026)
        self.assertEqual(nodes["src-nta-1129"]["as_of"], "2026-04-01")
        self.assertEqual(nodes["src-nta-1129"]["applicable_year"], 2026)
        based_on = {(e["source"], e["target"]) for e in data["edges"] if e["relation"] == "based_on"}
        self.assertIn(("proc-high-cost-medical-2026", "src-mhlw-kougakuiryou"), based_on)
        self.assertIn(("proc-self-medication-2026", "src-nta-1129"), based_on)
        # Sources without a pinned content digest stay explicitly unconfirmed.
        self.assertEqual(len(nodes["src-nta-1120"]["content_sha256"]), 64)
        self.assertEqual(len(nodes["src-nta-tebiki-2026-24"]["content_sha256"]), 64)
        self.assertEqual(nodes["src-mhlw-selfmed-r8"]["content_sha256"], "未確認")

    def test_mutually_exclusive_is_symmetric_and_leaves_high_cost_combinable(self):
        data = load()
        pairs = {(e["source"], e["target"]) for e in data["edges"] if e["relation"] == "mutually_exclusive"}
        self.assertEqual(pairs, {
            ("proc-medical-deduction-2026", "proc-self-medication-2026"),
            ("proc-self-medication-2026", "proc-medical-deduction-2026"),
        })
        for src, dst in pairs:
            self.assertNotEqual(src, dst)
            self.assertIn((dst, src), pairs)
        self.assertTrue(all("proc-high-cost-medical-2026" not in pair for pair in pairs))

    def test_deducted_before_is_acyclic_and_orders_benefit_first(self):
        data = load()
        nodes = {n["id"]: n for n in data["nodes"]}
        deduction_edges = [e for e in data["edges"] if e["relation"] == "deducted_before"]
        result = graph_algorithms.topological_order(deduction_edges)
        self.assertIsNone(result["cycle"])
        order = result["order"]
        self.assertEqual(set(order), PROCEDURES)
        idx = {node_id: pos for pos, node_id in enumerate(order)}
        self.assertLess(idx["proc-high-cost-medical-2026"], idx["proc-medical-deduction-2026"])
        self.assertLess(idx["proc-high-cost-medical-2026"], idx["proc-self-medication-2026"])
        self.assertIn("上限", nodes["proc-high-cost-medical-2026"]["deduction_cap_rule"])

    def test_negative_vocabulary_and_cycle_violations(self):
        base = load()
        wrong_range = copy.deepcopy(base)
        wrong_range["edges"].append({
            "source": "proc-medical-deduction-2026",
            "relation": "mutually_exclusive",
            "target": "src-nta-1120",
        })
        findings = ontology.violations(wrong_range, wrong_range["vocabulary"])
        self.assertTrue(any(f["kind"] == "domain-range" for f in findings), findings)

        missing_ref = copy.deepcopy(base)
        missing_ref["edges"].append({
            "source": "proc-medical-deduction-2026",
            "relation": "based_on",
            "target": "src-nonexistent",
        })
        findings = ontology.violations(missing_ref, missing_ref["vocabulary"])
        self.assertTrue(any(f["kind"] == "missing-reference" for f in findings), findings)

        cyclic = [e for e in base["edges"] if e["relation"] == "deducted_before"] + [{
            "source": "proc-medical-deduction-2026",
            "relation": "deducted_before",
            "target": "proc-high-cost-medical-2026",
        }]
        cycle_result = graph_algorithms.topological_order(cyclic)
        self.assertEqual(cycle_result["order"], [])
        self.assertIsNotNone(cycle_result["cycle"])

    @unittest.skipUnless(importlib.util.find_spec("rdflib"), "reading Turtle back needs the exchange extra")
    def test_turtle_round_trip(self):
        import rdflib

        order = lambda rows: sorted(rows, key=lambda row: json.dumps(row, sort_keys=True, ensure_ascii=False))
        data = load()
        back = ontology.typed_graph(
            rdflib.Graph().parse(data=ontology.turtle(data, relations=data["vocabulary"]), format="turtle")
        )
        self.assertEqual((order(back["nodes"]), order(back["edges"])), (order(data["nodes"]), order(data["edges"])))


if __name__ == "__main__":
    unittest.main()
