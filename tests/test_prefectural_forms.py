"""Prefecture-specific administrative forms (ONTO #138) stay linked to their procedures and authorities."""
from __future__ import annotations

import importlib.util
import json
import unittest
from pathlib import Path

from ontolib import knowledgegraph as kg
from ontolib import ontology

from _cli import cli_args

ROOT = Path(__file__).resolve().parents[1]
GRAPH = ROOT / "examples/procedure-guide/prefectural-forms.toon"
toon = cli_args.load_vendored("onto_prefectural_forms_toon", ROOT / "vendor/ironmate/ironlib/json_structure.py")
TOKYO_KEYS = {"geometry", "kantei", "toroku", "saikofu", "jusho", "naiyo", "shoyusha"}


def load():
    return toon.parse_toon(GRAPH.read_text(encoding="utf-8"))


class PrefecturalFormsTests(unittest.TestCase):
    def test_vocabulary_holds_and_graph_builds(self):
        data = load()
        self.assertEqual(data["schema"], "onto.prefectural-forms/1")
        self.assertEqual(ontology.violations(data, data["vocabulary"]), [])
        built = kg.build_graph(data["nodes"], data["edges"], schema=data["schema"])
        self.assertEqual(len(built["nodes"]), len(data["nodes"]))

    @unittest.skipUnless(importlib.util.find_spec("rdflib"), "reading Turtle back needs the exchange extra")
    def test_the_guides_are_already_graphs_and_come_back_from_turtle(self):
        """🐢 A definition whose original is ``nodes`` and ``edges`` needs no ``graph:`` entry; nothing is registered again for RDF."""
        import rdflib

        order = lambda rows: sorted(rows, key=lambda row: json.dumps(row, sort_keys=True, ensure_ascii=False))
        for path in (GRAPH, GRAPH.with_name("housing-contract.toon"), ROOT / "examples/social-strategy/case.toon"):
            data = toon.parse_toon(path.read_text(encoding="utf-8"))
            with self.subTest(path=path.name):
                back = ontology.typed_graph(rdflib.Graph().parse(data=ontology.turtle(data, relations=data["vocabulary"]), format="turtle"))
                self.assertEqual((order(back["nodes"]), order(back["edges"])), (order(data["nodes"]), order(data["edges"])))

    def test_every_prefecture_has_one_board_administering_each_procedure(self):
        data = load()
        prefs = [n for n in data["nodes"] if n["type"] == "Prefecture"]
        boards = [n for n in data["nodes"] if n["type"] == "Authority"]
        procedures = {n["id"] for n in data["nodes"] if n["type"] == "Procedure"}
        self.assertEqual(len(prefs), 47)
        self.assertEqual(len(boards), 47)
        self.assertEqual(len({n["name"] for n in prefs}), 47)
        self.assertIn("proc-toroku", procedures)
        self.assertIn("proc-license", procedures)
        authority_of = [e for e in data["edges"] if e["relation"] == "authority_of"]
        self.assertEqual(len(authority_of), 47)
        self.assertEqual({e["target"] for e in authority_of}, {n["id"] for n in prefs})
        for board in boards:
            administered = {e["target"] for e in data["edges"]
                            if e["relation"] == "administers" and e["source"] == board["id"]}
            self.assertEqual(administered, procedures, board["id"])
            self.assertTrue(board["name"].endswith("教育委員会"))

    def test_pdf_studio_forms_are_tokyo_board_forms(self):
        data = load()
        nodes = {n["id"]: n for n in data["nodes"]}
        replicated = {e["target"] for e in data["edges"]
                      if e["relation"] == "replicates" and e["source"] == "pdf-studio"}
        self.assertEqual({nodes[f]["studio_key"] for f in replicated}, TOKYO_KEYS)
        for form_id in replicated:
            form = nodes[form_id]
            self.assertEqual(form["addressee"], "東京都教育委員会 殿")
            self.assertTrue(form["name"].endswith("（東京都）"))
            self.assertTrue(form["source_url"].startswith("https://www.kyoiku.metro.tokyo.lg.jp/"))
            self.assertEqual(len(form["source_sha256"]), 64)
            prescribed = {e["source"] for e in data["edges"] if e["relation"] == "prescribes" and e["target"] == form_id}
            addressed = {e["target"] for e in data["edges"] if e["relation"] == "addressed_to" and e["source"] == form_id}
            self.assertEqual(prescribed, {"boe-tokyo"})
            self.assertEqual(addressed, {"boe-tokyo"})

    def test_chiba_and_kanagawa_forms_differ_from_tokyo(self):
        data = load()
        nodes = {n["id"]: n for n in data["nodes"]}
        for form_id, board in (("form-chiba-toroku", "boe-chiba"), ("form-chiba-genbutsu", "boe-chiba"),
                               ("form-chiba-license", "boe-chiba"), ("form-kanagawa-toroku", "boe-kanagawa"),
                               ("form-kanagawa-license", "boe-kanagawa")):
            prescribed = {e["source"] for e in data["edges"]
                          if e["relation"] == "prescribes" and e["target"] == form_id}
            self.assertEqual(prescribed, {board})
            self.assertNotIn("東京都", nodes[form_id]["addressee"])
            self.assertTrue(nodes[form_id]["source_url"].startswith("https://www.pref."))
        self.assertEqual(nodes["form-chiba-genbutsu"]["name"], "銃砲刀剣類現物確認審査申請書（千葉県）")
        for form in (n for n in data["nodes"] if n["type"] == "Form"):
            for field in ("addressee", "application_method", "fee", "source_url"):
                self.assertTrue(form[field], (form["id"], field))
        # Each form is prescribed by the same authority it is addressed to.
        for edge in (e for e in data["edges"] if e["relation"] == "addressed_to"):
            prescribed = {e["source"] for e in data["edges"]
                          if e["relation"] == "prescribes" and e["target"] == edge["source"]}
            self.assertEqual(prescribed, {edge["target"]})


if __name__ == "__main__":
    unittest.main()
