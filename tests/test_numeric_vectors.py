"""Measured numeric vectors keep magnitude, provenance, and deterministic nearest results."""
import json
import math
from itertools import product
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ontolib import graph_algorithms as ga
from ontolib import knowledgegraph as kg


class NumericTests(unittest.TestCase):
    def setUp(self):
        self.sha = "a" * 64
        self.index = kg.numeric_index(
            {"a": [100, 10, 2, 10], "b": [200, 20, 4, 20],
             "c": [100, 10, 2, 10], "d": [100, 7, 2, 11]},
            dimensions=["kcal", "P", "F", "C"], source_sha256=self.sha)

    def test_json_and_source_identity(self):
        self.assertEqual(json.loads(json.dumps(self.index)), self.index)
        self.assertEqual(self.index["schema"], "kg-numeric-vectors/1")
        with self.assertRaisesRegex(ValueError, "SHA256 mismatch"):
            ga.numeric_search(self.index, [100, 10, 2, 10], expected_source_sha256="b" * 64)

    def test_magnitude_is_preserved(self):
        self.assertGreater(ga.weighted_rms([100, 10, 2, 10], [200, 20, 4, 20],
                                           weights=[1] * 4, scales=[100, 10, 10, 25]), 0)
        hits = ga.numeric_search(self.index, [100, 10, 2, 10], exclude=("a",),
                                 weights=[1] * 4, scales=[100, 10, 10, 25])
        self.assertEqual([h[0] for h in hits], ["c", "d", "b"])
        self.assertEqual(hits[0][1], 0)

    def test_fixed_calorie_axis_can_be_ignored(self):
        self.assertEqual(ga.weighted_rms([100, 10, 2, 10], [100, 10, 2, 10],
                                         weights=[1] * 4, scales=[100, 10, 10, 25],
                                         active=(1, 2, 3)), 0)
        with self.assertRaises(ValueError):
            ga.weighted_rms([100, 10, 2, 10], [100, 10, 2, 10],
                            weights=[1, 0, 0, 0], scales=[100, 10, 10, 25], active=(1, 2, 3))

    def test_zero_weight_does_not_evaluate_extreme_difference(self):
        for extreme, scale, axis, prefix, reverse, factory in product(
            (1e308, 1e200, 1.0), (1.0, 1e-308), (0, 1),
            ("", "節点"), (False, True), (lambda _: None, tuple, iter),
        ):
            with self.subTest(extreme=extreme, scale=scale, axis=axis,
                              prefix=prefix, reverse=reverse, factory=factory.__name__):
                def vector(x, y):
                    return [x, y] if axis == 0 else [y, x]
                query = vector(extreme, 2)
                weights, scales = vector(0, 1), vector(scale, 1)
                docs = {prefix + "a": vector(-extreme, 4), prefix + "b": vector(extreme, 7)}
                index = kg.numeric_index(docs, source_sha256=self.sha)
                if reverse:
                    index["docs"] = dict(reversed(list(index["docs"].items())))
                before = json.dumps(index)
                self.assertEqual(ga.weighted_rms(
                    query, docs[prefix + "a"], weights=weights, scales=scales,
                    active=factory((1, 0))), 2.0)
                self.assertEqual(ga.numeric_search(
                    index, query, weights=weights, scales=scales, active=factory((1, 0)),
                    expected_source_sha256=self.sha), [(prefix + "a", 2.0), (prefix + "b", 5.0)])
                self.assertEqual(json.dumps(index), before)

    def test_zero_weight_retains_input_validation(self):
        for a, b, weights, scales in (
            ([float("nan"), 2], [1, 4], [0, 1], [1, 1]),
            ([True, 2], [1, 4], [0, 1], [1, 1]),
            ([1, 2], [1, 4], [0, 0], [1, 1]),
            ([1, 2], [1, 4], [0, 1], [0, 1]),
            ([1, 2], [1, 4], [-1, 1], [1, 1]),
            ([1e308, 2], [-1e308, 4], [1, 1], [1, 1]),
        ):
            with self.subTest(a=a, b=b, weights=weights, scales=scales):
                with self.assertRaises((ValueError, OverflowError)):
                    ga.weighted_rms(a, b, weights=weights, scales=scales)

    def test_active_iterable_shared_across_candidates(self):
        query = [100, 10, 2, 10]
        for prefix, reverse, axes, k, excluded, factory in product(
            ("", "節点"), (False, True), ((1, 3), (3, 1)), (1, 3, 10),
            ((), ("a",), ("a", "b", "c", "d")),
            (list, tuple, iter, lambda values: (v for v in values)),
        ):
            with self.subTest(prefix=prefix, reverse=reverse, axes=axes, k=k,
                              excluded=excluded, factory=factory.__name__):
                index = kg.numeric_index(
                    {prefix + key: vector for key, vector in self.index["docs"].items()},
                    dimensions=self.index["dimensions"], source_sha256=self.sha)
                if reverse:
                    index["docs"] = dict(reversed(list(index["docs"].items())))
                before = json.dumps(index)
                # Independent distances on axes 1 and 3; ignore energy and fat.
                expected = [(prefix + key, score) for key, score in
                            (("a", 0.0), ("c", 0.0), ("d", math.sqrt(5)), ("b", 10.0))
                            if key not in excluded][:k]
                actual = ga.numeric_search(
                    index, query, k=k, active=factory(axes),
                    exclude=tuple(prefix + key for key in excluded),
                    expected_source_sha256=self.sha)
                self.assertEqual(actual, expected)
                self.assertEqual(json.dumps(index), before)

    def test_active_iterator_invalid_selection(self):
        for axes, factory in product(
            ((), (1, 1), (4,), (-1,), (True,), ("1",)), (list, tuple, iter),
        ):
            with self.subTest(axes=axes, factory=factory.__name__):
                with self.assertRaisesRegex(ValueError, "active dimensions"):
                    ga.numeric_search(self.index, [100, 10, 2, 10], active=factory(axes))

    def test_unhashable_active_axes_are_rejected_as_invalid_dimensions(self):
        for prefix, reverse, factory, axes in product(
            ("", "節点"), (False, True),
            (list, tuple, iter, lambda values: (v for v in values)),
            (([0],), ({"x": 0},), ({0},), (0, [1]), (0, {}), (0, set())),
        ):
            with self.subTest(prefix=prefix, reverse=reverse, factory=factory.__name__, axes=axes):
                docs = {prefix + "a": [1, 2], prefix + "b": [3, 4]}
                index = kg.numeric_index(docs, source_sha256=self.sha)
                if reverse:
                    index["docs"] = dict(reversed(list(index["docs"].items())))
                before = json.dumps(index)
                with self.assertRaisesRegex(ValueError, "active dimensions"):
                    ga.weighted_rms([1, 2], [3, 4], weights=[1, 1], scales=[1, 1],
                                    active=factory(axes))
                for exclude in ((), tuple(docs)):
                    with self.assertRaisesRegex(ValueError, "active dimensions"):
                        ga.numeric_search(index, [1, 2], active=factory(axes), exclude=exclude)
                self.assertEqual(json.dumps(index), before)

    def test_search_rejects_invalid_parameters_even_without_candidates(self):
        for prefix, reverse, factory, kind in product(
            ("", "節点"), (False, True), (list, tuple, iter), range(10),
        ):
            with self.subTest(prefix=prefix, reverse=reverse, factory=factory.__name__, kind=kind):
                docs = {prefix + "a": [2, 4], prefix + "b": [3, 6]}
                index = kg.numeric_index(docs, source_sha256=self.sha)
                if reverse:
                    index["docs"] = dict(reversed(list(index["docs"].items())))
                before = json.dumps(index)
                params = (
                    {"active": factory(())}, {"active": factory((0, 0))},
                    {"active": factory((2,))}, {"active": factory((True,))},
                    {"weights": [0, 0]}, {"weights": [-1, 1]}, {"weights": [1]},
                    {"scales": [0, 1]}, {"scales": [1, float("inf")]},
                    {"weights": [True, 1]},
                )[kind]
                with self.assertRaises(ValueError):
                    ga.numeric_search(index, [1, 2], exclude=tuple(docs), **params)
                self.assertEqual(json.dumps(index), before)

    def test_prepared_distance_preserves_candidate_validation(self):
        for invalid in ([1], [1, True], [1, float("nan")], [1, float("inf")]):
            with self.subTest(invalid=invalid):
                index = kg.numeric_index({"a": [1, 2], "b": [2, 4]})
                index["docs"]["b"] = invalid
                with self.assertRaises(ValueError):
                    ga.numeric_search(index, [1, 2], weights=[1, 0])
                self.assertEqual(ga.numeric_search(index, [1, 2], exclude=("b",),
                                                  weights=[1, 0]), [("a", 0.0)])

    def test_invalid_values_never_become_zero(self):
        for invalid in (None, float("nan"), float("inf"), True):
            with self.subTest(value=invalid), self.assertRaises(ValueError):
                kg.numeric_index({"a": [100, invalid]})
        with self.assertRaises(ValueError):
            kg.numeric_index({"a": [1, 2], "b": [1]})
        with self.assertRaises(ValueError):
            kg.numeric_index({"a": [1, 2]}, dimensions=["x", "x"])
        with self.assertRaises(ValueError):
            ga.numeric_search(self.index, [100, 10, None, 10])

    def test_invalid_numeric_ids_before_sorting(self):
        for prefix, reverse, invalid in product(
            ("a", "節点"), (False, True), (1, None, (), False, 1.5, ""),
        ):
            with self.subTest(prefix=prefix, reverse=reverse, invalid=invalid):
                pairs = [(prefix, [1, 2]), (invalid, [3, 4])]
                docs = dict(reversed(pairs) if reverse else pairs)
                before = list(docs.items())
                with self.assertRaisesRegex(ValueError, "ids must be nonempty strings"):
                    kg.numeric_index(docs)
                self.assertEqual(list(docs.items()), before)

    def test_unrepresentable_numeric_values_use_existing_diagnostic(self):
        for prefix, reverse, extreme, axis, factory in product(
            ("a", "節点"), (False, True), (10**400, -10**400),
            (0, 1), (list, tuple),
        ):
            with self.subTest(prefix=prefix, reverse=reverse, extreme=extreme,
                              axis=axis, factory=factory.__name__):
                query = [1, 2]
                query[axis] = extreme
                query = factory(query)
                pairs = [(prefix + "a", factory([1, 2])),
                         (prefix + "b", factory([3, 4]))]
                docs = dict(reversed(pairs) if reverse else pairs)
                index = kg.numeric_index(docs, source_sha256=self.sha)
                before = json.dumps(index)
                invalid_docs = dict(docs)
                invalid_docs[prefix + "a"] = query
                for call in (
                    lambda: kg.numeric_index(invalid_docs),
                    lambda: ga.numeric_search(index, query),
                    lambda: ga.weighted_rms(query, [1, 2], weights=[1, 1], scales=[1, 1]),
                ):
                    with self.assertRaisesRegex(ValueError, "finite numbers only"):
                        call()
                self.assertEqual(json.dumps(index), before)
                self.assertEqual(list(docs.items()), list(reversed(pairs) if reverse else pairs))

    def test_persisted_index_metadata_rejected_even_without_candidates(self):
        from copy import deepcopy

        for prefix, reverse, exclude_all in product(
            ("a", "節点"), (False, True), (False, True),
        ):
            pairs = [(prefix + "a", [1, 2]), (prefix + "b", [3, 4])]
            docs = dict(reversed(pairs) if reverse else pairs)
            index = kg.numeric_index(docs, dimensions=["x", "y"], source_sha256=self.sha)
            index = json.loads(json.dumps(index))
            index["docs"] = dict(docs)
            exclude = tuple(docs) if exclude_all else ()
            expected = [] if exclude_all else [(prefix + "a", 0.0), (prefix + "b", 2.0)]
            self.assertEqual(ga.numeric_search(index, [1, 2], exclude=exclude), expected)
            cases = [
                ("dimensions", value) for value in
                (None, [], "xy", ["x", "x"], ["x", ""], ["x", 1], {})
            ] + [
                ("docs", value) for value in
                (None, [], {}, dict(docs, **{"": [1, 2]}), {**docs, 1: [1, 2]})
            ] + [
                ("source_sha256", value) for value in ("bad", 12, "A" * 64)
            ]
            for key, value in cases:
                with self.subTest(prefix=prefix, reverse=reverse, exclude_all=exclude_all,
                                  key=key, value=value):
                    bad = deepcopy(index)
                    bad[key] = value
                    before = deepcopy(bad)
                    excluded = (tuple(value) if key == "docs" and exclude_all
                                and isinstance(value, dict) else exclude)
                    with self.assertRaises(ValueError):
                        ga.numeric_search(bad, [1, 2], exclude=excluded)
                    self.assertEqual(bad, before)
            for key in ("dimensions", "docs"):
                with self.subTest(prefix=prefix, reverse=reverse, exclude_all=exclude_all,
                                  missing=key):
                    bad = deepcopy(index)
                    del bad[key]
                    before = deepcopy(bad)
                    with self.assertRaises(ValueError):
                        ga.numeric_search(bad, [1, 2], exclude=exclude)
                    self.assertEqual(bad, before)

    def test_invalid_parameters_rejected(self):
        for weights, scales in (([0, 0, 0, 0], [1] * 4), ([-1, 1, 1, 1], [1] * 4),
                                ([1] * 4, [1, 0, 1, 1]), ([1, 1], [1] * 4)):
            with self.assertRaises(ValueError):
                ga.numeric_search(self.index, [100, 10, 2, 10], weights=weights, scales=scales)
        with self.assertRaises(ValueError):
            ga.numeric_search(self.index, [100, 10, 2, 10], k=0)


if __name__ == "__main__":
    unittest.main()
