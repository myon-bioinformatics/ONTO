"""🧮 knowledgegraph's vectors: a word finds its node with no model; packed embeddings keep their nearest neighbours."""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ontolib import graph_algorithms as ga
from ontolib import knowledgegraph as kg

TEXTS = {"ModuleNotFoundError": "ModuleNotFoundError No module named モジュールが見つからない",
         "ImportError": "ImportError cannot import name インポートできない",
         "TimeoutError": "TimeoutError timed out 時間切れ",
         "KeyError": "KeyError missing key キーが無い"}


class VectorTests(unittest.TestCase):
    def test_grams_take_identifiers_apart_and_fold_width_and_case(self):
        grams = kg.text_grams("ModuleNotFoundError ｉｍｐｏｒｔ_ERROR")
        for word in ("w:modulenotfounderror", "w:module", "w:not", "w:found", "w:error", "w:import", "w:import_error"):
            self.assertIn(word, grams)
        self.assertIn(" mo", grams)
        self.assertEqual(kg.text_grams("モジュール")["モジ"], 1)

    def test_a_word_or_a_part_of_one_finds_its_text(self):
        index = kg.vector_index(TEXTS)
        self.assertEqual(index["schema"], "kg-vectors/1")
        json.dumps(index)                                                        # plain JSON: built once, read anywhere
        for query, first in (("ImportError", "ImportError"), ("importerror", "ImportError"), ("module not found", "ModuleNotFoundError"),
                             ("No module named 'yaml'", "ModuleNotFoundError"), ("モジュールが見つからない", "ModuleNotFoundError"),
                             ("timed out after 60s", "TimeoutError"), ("キー", "KeyError")):
            self.assertEqual(kg.search(index, query)[0][0], first, query)
        scores = [score for _, score in kg.search(index, "ImportError", k=4)]
        self.assertEqual(scores, sorted(scores, reverse=True))
        self.assertTrue(0 < scores[0] <= 1)
        self.assertEqual(kg.search(index, "zzzz qqqq"), [])
        self.assertEqual(kg.search(index, ""), [])
        self.assertLessEqual(max(len(v) for v in kg.vector_index(TEXTS, keep=8)["docs"].values()), 8)


    def test_optional_document_tf_saturation_does_not_change_default_contract(self):
        texts = {"one": "Alpha alpha alpha alpha beta", "two": "gamma"}
        baseline = kg.vector_index(texts, keep=64)
        self.assertEqual(baseline, kg.vector_index(texts, keep=64, doc_tf_cap=None))
        self.assertNotIn("doc_tf_cap", baseline)
        cap = kg.vector_index(texts, keep=64, doc_tf_cap=1)
        self.assertEqual(cap["schema"], "kg-vectors/1")
        self.assertEqual(cap["doc_tf_cap"], 1)
        self.assertEqual(json.loads(json.dumps(cap, ensure_ascii=False)), cap)
        self.assertNotEqual(baseline["docs"]["one"], cap["docs"]["one"])
        # Both words appear in only one document. With binary document TF
        # neither repetition nor case variations can dominate the other.
        self.assertGreater(baseline["docs"]["one"]["w:alpha"],
                           baseline["docs"]["one"]["w:beta"])
        self.assertEqual(cap["docs"]["one"]["w:alpha"],
                         cap["docs"]["one"]["w:beta"])
        self.assertEqual(kg.search(cap, "beta", k=1)[0][0], "one")
        self.assertEqual(kg.search(cap, ""), [])
        self.assertEqual(kg.search(cap, "🦄🛸🦄"), [])
        # Large caps preserve every original weight, apart from the explicit metadata.
        uncapped = kg.vector_index(texts, keep=64, doc_tf_cap=100000)
        self.assertEqual({k: v for k, v in uncapped.items() if k != "doc_tf_cap"},
                         baseline)
        self.assertEqual(texts["one"], "Alpha alpha alpha alpha beta")

    def test_doc_tf_cap_validation(self):
        for invalid in (0, -1, True, False, 1.5, "1", [], {}):
            with self.subTest(value=invalid):
                with self.assertRaises(ValueError):
                    kg.vector_index(TEXTS, doc_tf_cap=invalid)
        for cap in (1, 2, 3):
            index = kg.vector_index(TEXTS, doc_tf_cap=cap, keep=8)
            self.assertTrue(all(len(row) <= 8 for row in index["docs"].values()))

    def test_hybrid_keyword_priority_scope_dedup_and_missing_vector(self):
        texts = {"exact": "unrelated field", "candidate": "開発行為許可申請",
                 "outside": "開発行為許可申請", "keyword2": "別の原稿"}
        index = kg.vector_index(texts)
        before = json.dumps(index, ensure_ascii=False)
        q = "開発行為許可申請"
        pure = kg.search(index, q, k=4)
        self.assertIn("candidate", dict(pure))
        self.assertNotIn("exact", dict(pure))  # compact index may lack exact label
        rows = kg.hybrid_search(index, q, keyword_ids=["exact", "keyword2", "exact"],
                                eligible_ids=["exact", "candidate"], k=3)
        self.assertEqual(rows, [
            {"id": "exact", "keyword_match": True, "vector_score": None},
            {"id": "candidate", "keyword_match": False, "vector_score": dict(pure)["candidate"]},
        ])
        self.assertEqual(kg.hybrid_search(index, q, keyword_ids=["exact", "keyword2"], k=1),
                         [{"id": "exact", "keyword_match": True, "vector_score": None}])
        self.assertEqual(kg.search(index, q, k=4), pure)
        self.assertEqual(json.dumps(index, ensure_ascii=False), before)

    def test_hybrid_keeps_vector_score_separate_and_floor_only_filters_candidates(self):
        index = kg.vector_index({"exact": "Tokyo NPO", "candidate": "Tokyo", "near": "Tokyo NPO application"})
        q = "Tokyo NPO"
        pure = dict(kg.search(index, q, k=3))
        self.assertGreater(pure["exact"], pure["candidate"])
        cutoff = (pure["exact"] + pure["candidate"]) / 2
        rows = kg.hybrid_search(index, q, keyword_ids=["candidate"], vector_floor=cutoff, k=3)
        self.assertEqual(rows[0], {"id": "candidate", "keyword_match": True, "vector_score": pure["candidate"]})
        self.assertEqual(rows[1]["id"], "exact")
        self.assertFalse(rows[1]["keyword_match"])
        self.assertTrue(all(row["vector_score"] >= cutoff for row in rows[1:]))
        self.assertEqual([row["id"] for row in kg.hybrid_search(index, q, k=3)],
                         [key for key, _ in kg.search(index, q, k=3)])
        self.assertEqual(kg.hybrid_search(index, "🦄🛸🦄"), [])
        self.assertEqual(kg.hybrid_search(index, " ", keyword_ids=["exact"]), [])
        self.assertEqual(kg.hybrid_search(index, q, k=0), [])
        self.assertEqual(kg.hybrid_search(index, q, eligible_ids=[]), [])

    def test_hybrid_rejects_bad_scope_and_parameters(self):
        index = kg.vector_index(TEXTS)
        for kw in ({"keyword_ids": ["missing"]}, {"keyword_ids": "ImportError"},
                   {"eligible_ids": ["missing"]}, {"eligible_ids": [1]}, {"k": -1},
                   {"k": True}, {"k": 1.5}, {"vector_floor": -0.1}, {"vector_floor": True},
                   {"vector_floor": 1.1}, {"vector_floor": float("nan")},
                   {"vector_floor": float("inf")}, {"vector_floor": "0.2"}):
            with self.subTest(kw=kw), self.assertRaises(ValueError):
                kg.hybrid_search(index, "import", **kw)
        with self.assertRaises(ValueError):
            kg.hybrid_search(index, None)
        with self.assertRaises(ValueError):
            kg.hybrid_search({}, "import")

    def test_vector_algorithms_have_one_owner(self):
        for name in ("neighbors", "weighted_rms", "numeric_search"):
            self.assertIn(name, ga.__all__)
            self.assertFalse(hasattr(kg, name))
            self.assertNotIn(name, kg.__all__)

    def test_packed_embeddings_keep_their_neighbours(self):
        vectors = {"a": [1.0, 0.1, 0.0], "b": [0.9, 0.2, 0.0], "c": [0.0, 0.0, 1.0], "d": [-1.0, 0.0, 0.0]}
        packed = {key: kg.pack_vector(v) for key, v in vectors.items()}
        self.assertTrue(all(p.startswith("int8:") for p in packed.values()))
        back = kg.unpack_vector(packed["a"])
        self.assertAlmostEqual(sum(x * x for x in back), 1.0, places=1)
        for table in (ga.neighbors(vectors, k=2), ga.neighbors(packed, k=2)):
            self.assertEqual([o for o, _ in table["a"]], ["b", "c"])
            self.assertEqual([o for o, _ in table["c"]], ["a", "b"])                 # all at 0: ties by id
        self.assertEqual([o for o, _ in ga.neighbors(vectors, k=3, floor=0.5)["a"]], ["b"])
        with self.assertRaises(ValueError):
            ga.neighbors({"a": [1.0], "b": [1.0, 0.0]})
        with self.assertRaises(ValueError):
            kg.unpack_vector("float:AAAA")


if __name__ == "__main__":
    unittest.main()
