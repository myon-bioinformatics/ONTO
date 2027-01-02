import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location("editing_rules", Path(__file__).resolve().parents[1] / "examples/social-strategy/editing_rules.py")
rules = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rules)

class EditingRulesTest(unittest.TestCase):
    def test_audience_changes_operation(self):
        for audience, expected in [("general_audience", "simplify_terms"), ("expert_audience", "preserve_terms")]:
            result = rules.select(rules.load(), {"technical_terms"}, {audience})
            self.assertEqual(result["rules"][0]["operation"], expected)

    def test_privacy_blocks_humor(self):
        result = rules.select(rules.load(), {"identifying_detail", "flat_ending"}, {"public", "humor"})
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(result["rules"][0]["criterion"], "privacy")

    def test_unknown(self):
        self.assertEqual(rules.select(rules.load(), {"unknown"}, {"humor"})["status"], "unknown")

    def test_unmeasured(self):
        data = rules.load()
        data["evaluation_status"] = "confirmed"
        with self.assertRaises(ValueError):
            rules.select(data, set(), set())

    def test_examples_chain(self):
        examples = rules.load()["examples"]
        for left, right in zip(examples, examples[1:]):
            self.assertEqual(left["output"], right["input"])

class HybridEditingTest(unittest.TestCase):
    def test_blocker_precedes_ranker(self):
        def forbidden(_):
            self.fail("ranker must not run")
        result = rules.evaluate(rules.load(), {"identifying_detail", "flat_ending"}, {"public", "humor"}, rank=forbidden)
        self.assertEqual(result["status"], "blocked")

    def test_ranker_cannot_invent_rules(self):
        result = rules.evaluate(rules.load(), {"flat_ending"}, {"humor"}, rank=lambda ids: ["invented"])
        self.assertEqual(result["ranking_status"], "invalid")
        self.assertEqual(result["rules"][0]["operation"], "add_punchline")

    def test_model_unknown_feature(self):
        result = rules.from_model(rules.load(), "架空の文章", {"humor"}, extract=lambda text: ["invented"])
        self.assertEqual(result["status"], "unknown")

    def test_valid_ranking_requires_review(self):
        result = rules.from_model(rules.load(), "冷蔵庫をリロードする。", {"humor"}, extract=lambda text: ["flat_ending", "weak_contrast"], rank=lambda ids: list(reversed(ids)))
        self.assertEqual(result["ranking_status"], "model_proposed")
        self.assertEqual(result["publication_status"], "review_required")
        self.assertEqual(result["rules"][0]["operation"], "add_punchline")
