"""Builder, focus/slice, visual rotation, masking and adversarial graph regression."""
import json
import random
import re
import subprocess
import sys
import unittest
from copy import deepcopy
from pathlib import Path

from ontolib import graph_algorithms as ga
from ontolib import knowledgegraph as kg
from ontolib import ontology

from _cli import cli_args

try:
    import rdflib as ontology_rdf
except ModuleNotFoundError:
    ontology_rdf = None

ROOT = Path(__file__).resolve().parents[1]
# 📜 Ironmate's JSON/TOON reader-writer as vendored beside onto.py (vendor.lock.json)
toon = cli_args.load_vendored("onto_ironmate_json_structure", ROOT / "vendor/ironmate/ironlib/json_structure.py")


class DefinitionGraph(unittest.TestCase):
    def source(self, raw, path="definition.toon"):
        import hashlib
        return {"id": path, "sha256": hashlib.sha256(raw.encode("utf-8")).hexdigest()}

    def test_same_toon_is_recovered_with_order_types_and_evidence(self):
        raw = """calculation:
  symbols[2]{symbol,label,value,unit}:
    P,送る電力,1000,W
    V,電圧,100,V
  results[1]{symbol,label,expression,unit}:
    I,電流,P / V,A
"""
        record = toon.parse_toon(raw)
        graph = kg.record_graph(record, source=self.source(raw))
        self.assertEqual(kg.record_from_graph(graph), record)
        self.assertEqual(kg.record_from_graph(toon.parse_toon(toon.dump_toon(graph))), record)
        by_path = {n["pointer"]: n for n in graph["nodes"]}
        self.assertEqual(by_path["/calculation/results/0/expression"]["value"], "P / V")
        self.assertEqual(by_path["/calculation/symbols/0/value"]["type"], "Integer")
        self.assertEqual({e["kind"] for e in graph["edges"]}, {"hasField", "hasItem"})
        self.assertEqual(graph["source"], self.source(raw))
        self.assertEqual(len(graph["nodes"]), len(graph["edges"]) + 1)
        self.assertNotEqual(graph["root"], kg.record_graph(record, source=self.source(raw, "other.toon"))["root"])

    def test_record_projection_preserves_empty_and_escaped_paths_and_scalar_types(self):
        value = {"a/b": [1, True, 1.0, -0.0, None, "", {}], "~": {"": []}}
        raw = json.dumps(value, ensure_ascii=False)
        graph = kg.record_graph(value, source=self.source(raw))
        restored = kg.record_from_graph(graph)
        self.assertEqual(json.dumps(restored, ensure_ascii=False), raw)
        restored_toon = kg.record_from_graph(toon.parse_toon(toon.dump_toon(graph)))
        self.assertEqual(json.dumps(restored_toon, ensure_ascii=False), raw)  # signed/whole floats retain type through TOON
        self.assertEqual({n["pointer"] for n in graph["nodes"]}, {"", "/a~1b", *[f"/a~1b/{i}" for i in range(7)], "/~0", "/~0/"})
        types = {n["pointer"]: n["type"] for n in graph["nodes"]}
        self.assertEqual((types["/a~1b/0"], types["/a~1b/1"], types["/a~1b/2"]), ("Integer", "Boolean", "Number"))

    def test_actual_project_toon_graph_roundtrip_and_rejected_partial_graph(self):
        raw = (ROOT / "examples/portfolio-page-graph.toon").read_text(encoding="utf-8")
        original = toon.parse_toon(raw)
        graph = kg.record_graph(original, source=self.source(raw, "examples/portfolio-page-graph.toon"))
        self.assertEqual(kg.record_from_graph(graph), original)
        for corrupt in (kg.slice_graph(graph, graph["root"], depth=1), {**graph, "root": []},
                        {**graph, "edges": graph["edges"][:-1]}):
            with self.subTest(), self.assertRaises(ValueError):
                kg.record_from_graph(corrupt)
        cycle = []; cycle.append(cycle)
        for invalid in (cycle, {1: "nonstring key"}, float("nan")):
            with self.subTest(), self.assertRaises(ValueError):
                kg.record_graph(invalid, source=self.source("invalid"))

    def test_record_source_metadata_rejects_lossy_json_coercion(self):
        value = {"title": "計算"}
        source = self.source(json.dumps(value, ensure_ascii=False))
        for metadata in ({}, {"labels": ["日本語", None, True, 1, 1.0, -0.0]},
                         {"fields": {"1": "value", "array": [{}, []]}}):
            with self.subTest(valid=metadata):
                original = {**source, **metadata}
                graph = kg.record_graph(value, source=original)
                self.assertEqual(json.dumps(graph["source"], ensure_ascii=False),
                                 json.dumps(original, ensure_ascii=False))
                self.assertEqual(kg.record_from_graph(graph), value)
        graph = kg.record_graph(value, source=source)
        for metadata in ({"labels": ("a", "b")}, {"fields": {1: "value"}},
                         {"fields": {1: "lost", "1": "keep"}},
                         {"fields": {True: "value"}}, {"fields": {None: "value"}},
                         {"label": "\ud800"}, {"fields": {"\udfff": "value"}},
                         {"n": float("nan")}):
            with self.subTest(invalid=metadata):
                invalid = {**source, **metadata}
                with self.assertRaises(ValueError):
                    kg.record_graph(value, source=invalid)
                with self.assertRaises(ValueError):
                    kg.record_from_graph({**graph, "source": invalid})

    def test_record_graph_rejects_each_tampered_source_and_structure(self):
        value = {"title": "計算", "items": [1, {"unit": "W"}], "note": None, "ratio": 1.5}
        source = self.source(json.dumps(value, ensure_ascii=False))
        graph = kg.record_graph(value, source=source)
        self.assertEqual(kg.record_from_graph(graph), value)
        root = graph["root"]

        def node(pointer):
            return next(n for n in graph["nodes"] if n["pointer"] == pointer)

        def tampered(change):
            corrupt = deepcopy(graph)
            change(corrupt)
            return corrupt

        def set_edge(pointer, **fields):
            target = node(pointer)["id"]
            return lambda g: next(e for e in g["edges"] if e["target"] == target).update(fields)

        def set_node_value(pointer, spelled):
            identifier = node(pointer)["id"]
            return lambda g: next(n for n in g["nodes"] if n["id"] == identifier).update(value=spelled)

        def drop_value(pointer):
            identifier = node(pointer)["id"]
            return lambda g: next(n for n in g["nodes"] if n["id"] == identifier).pop("value")

        digest = source["sha256"]
        for bad_source in (None, "definition.toon", {**source, "id": ""}, {**source, "id": 1},
                           {**source, "sha256": digest.upper()}, {**source, "sha256": digest[:-1]}):
            with self.subTest(source=bad_source), self.assertRaisesRegex(
                    ValueError, "^source needs an id and SHA-256 of the original bytes$"):
                kg.record_graph(value, source=bad_source)
        with self.assertRaisesRegex(ValueError, "^source needs an id and SHA-256 of the original bytes$"):
            kg.record_from_graph(tampered(lambda g: g.update(source={**source, "sha256": "not-a-digest"})))

        cases = [
            ("schema mismatch", lambda g: g.update(schema="kg-record-graph/2"), "expected kg-record-graph/1"),
            ("schema missing", lambda g: g.pop("schema"), "expected kg-record-graph/1"),
            ("not a graph", None, "expected kg-record-graph/1"),
            ("dangling target", set_edge("/title", target=root + "/missing"), "dangling record graph edge"),
            ("dangling source", set_edge("/title", source=root + "/missing"), "dangling record graph edge"),
            ("negative position", set_edge("/title", position=-1), "invalid record graph position"),
            ("boolean position", set_edge("/title", position=True), "invalid record graph position"),
            ("missing root node", lambda g: g.update(root=root + "/missing"), "missing or repeated record graph node"),
            ("repeated node", set_edge("/note", target=node("/title")["id"]), "missing or repeated record graph node"),
            ("position gap", set_edge("/note", position=5), "record graph positions must be consecutive"),
            ("object edge kind", set_edge("/title", kind="hasItem"), "invalid record object edge"),
            ("object edge key", set_edge("/title", key=1), "invalid record object edge"),
            ("duplicate field", set_edge("/note", key="title"), "duplicate record field"),
            ("array edge kind", set_edge("/items/0", kind="hasField"), "invalid record array edge"),
            ("scalar without value", drop_value("/title"), "invalid record scalar node"),
            ("scalar with children", set_edge("/items/1/unit", source=node("/title")["id"]),
             "invalid record scalar node"),
            ("number without spelling", set_node_value("/ratio", 1.5), "invalid record Number"),
            ("number spelling not a string", set_node_value("/ratio", None), "invalid record Number"),
            ("number spelling not numeric", set_node_value("/ratio", "abc"), "invalid record Number"),
            ("number spelling not canonical", set_node_value("/ratio", "1.50"), "record Number is not canonical and finite"),
            ("number spelling infinite", set_node_value("/ratio", "inf"), "record Number is not canonical and finite"),
        ]
        for label, change, message in cases:
            corrupt = [] if change is None else tampered(change)
            with self.subTest(label), self.assertRaisesRegex(ValueError, "^" + re.escape(message) + "$"):
                kg.record_from_graph(corrupt)


class GraphManipulation(unittest.TestCase):
    def setUp(self):
        self.graph = {
            "schema": "test/1",
            "nodes": [
                {"id": "A", "name": "Alice", "x": 1, "y": 0, "properties": {"name": "private A"}},
                {"id": "B", "name": "Bob", "position": {"x": 0, "y": 1}},
                {"id": "C", "name": "Carol", "x": -1, "y": 0},
                {"id": "D", "name": "Dan", "x": 5, "y": 5}
            ],
            "edges": [
                {"source": "A", "relation": "contains", "target": "B"},
                {"source": "B", "relation": "depends", "target": "C"},
                {"source": "C", "relation": "depends", "target": "A"}
            ]
        }
        self.original = deepcopy(self.graph)

    def tearDown(self):
        self.assertEqual(self.graph, self.original, "operations must never mutate input")

    def test_build_and_validation(self):
        data = kg.build_graph(self.graph["nodes"], self.graph["edges"], schema="test/1")
        self.assertEqual(data, self.graph)
        data["nodes"][0]["name"] = "changed"
        self.assertEqual(self.graph["nodes"][0]["name"], "Alice")
        with self.assertRaisesRegex(ValueError, "duplicate node"):
            kg.build_graph([{"id": "A"}, {"id": "A"}], [])
        with self.assertRaisesRegex(ValueError, "dangling"):
            kg.build_graph([{"id": "A"}], [{"source": "A", "target": "absent"}])

    def test_focus_out_in_and_relation_filter(self):
        self.assertEqual([n["id"] for n in kg.slice_graph(self.graph, "A", depth=0)["nodes"]], ["A"])
        self.assertEqual([n["id"] for n in kg.slice_graph(self.graph, "A", depth=1, direction="out")["nodes"]], ["A", "B"])
        self.assertEqual([n["id"] for n in kg.slice_graph(self.graph, "A", depth=1, direction="in")["nodes"]], ["A", "C"])
        self.assertEqual([n["id"] for n in kg.slice_graph(self.graph, "A", depth=2, direction="out")["nodes"]], ["A", "B", "C"])
        limited = kg.slice_graph(self.graph, ["A"], depth=2, relations=["contains"])
        self.assertEqual(len(limited["edges"]), 1)
        self.assertEqual(limited["schema"], "test/1")
        for invalid in (-1, True):
            with self.assertRaises(ValueError):
                kg.slice_graph(self.graph, "A", depth=invalid)
        with self.assertRaisesRegex(ValueError, "unknown seed"):
            kg.slice_graph(self.graph, "absent")

    def test_slice_reuses_adjacency_without_losing_edge_evidence(self):
        from unittest.mock import patch

        graph = {"nodes": [{"id": str(i)} for i in range(8)],
                 "edges": [{"source": str(i), "target": str(i + 1), "kind": "walk"}
                           for i in range(7)]}
        graph["edges"] += [
            {"source": "0", "target": "1", "kind": "walk", "lock": "repeat"},
            {"source": "2", "target": "2", "kind": "walk"},
            {"source": "0", "target": "7", "kind": "other"},
            {"source": "0", "target": "missing", "kind": "walk"},
            {"source": "missing", "target": "7", "kind": "walk"},
        ]

        def reference(seeds, depth, direction, relations):
            known = {node["id"] for node in graph["nodes"]}
            reached = set(seeds)
            frontier = reached.copy()
            for _ in range(depth):
                near = set()
                for edge in graph["edges"]:
                    if relations is not None and edge["kind"] not in relations:
                        continue
                    if direction != "in" and edge["source"] in frontier:
                        near.add(edge["target"])
                    if direction != "out" and edge["target"] in frontier:
                        near.add(edge["source"])
                frontier = (near & known) - reached
                reached.update(frontier)
            return {"nodes": [n for n in graph["nodes"] if n["id"] in reached],
                    "edges": [e for e in graph["edges"] if e["source"] in reached
                              and e["target"] in reached
                              and (relations is None or e["kind"] in relations)]}

        before = deepcopy(graph)
        for seeds in (["0"], ["4", "7"]):
            for depth in (0, 1, 4, 10):
                for direction in ("in", "out", "both"):
                    for relations in (None, ["walk"], []):
                        with self.subTest(seeds=seeds, depth=depth, direction=direction, relations=relations):
                            self.assertEqual(kg.slice_graph(graph, seeds, depth=depth,
                                                           direction=direction, relations=relations),
                                             reference(seeds, depth, direction, relations))
        self.assertEqual(graph, before)

        class CountedEdges(list):
            scans = 0

            def __iter__(self):
                self.scans += 1
                return super().__iter__()

        # Isolate traversal from the separately retained graph validation/copy.
        prepared = deepcopy(graph)
        edges = prepared["edges"] = CountedEdges(prepared["edges"])
        with patch.object(kg, "_graph_copy", return_value=prepared):
            result = kg.slice_graph(graph, "0", depth=6, direction="out", relations=["walk"])
        self.assertEqual(result, reference(["0"], 6, "out", ["walk"]))
        self.assertEqual(edges.scans, 2)  # adjacency preparation and ordered projection

    def test_mask_preserves_identity_and_edges(self):
        result = kg.mask_graph(self.graph, node_ids=["A"], keys=["name"], replacement="***")
        self.assertEqual(result["nodes"][0]["name"], "***")
        self.assertEqual(result["nodes"][0]["properties"]["name"], "***")
        self.assertEqual(result["nodes"][1]["name"], "Bob")
        self.assertEqual(result["edges"], self.graph["edges"])
        with self.assertRaises(ValueError):
            kg.mask_graph(self.graph, keys=["id"])
        with self.assertRaises(ValueError):
            kg.mask_graph(self.graph, node_ids=["missing"])

    def test_visual_rotation_preserves_semantics(self):
        result = kg.rotate_graph(self.graph)
        self.assertEqual([result["nodes"][0][k] for k in ("x", "y")], [0, 1])
        self.assertEqual(result["nodes"][1]["position"], {"x": -1, "y": 0})
        self.assertEqual(result["edges"], self.graph["edges"])
        restored = kg.rotate_graph(result, quarter_turns=3)
        self.assertEqual(restored, self.graph)
        with self.assertRaises(ValueError):
            kg.rotate_graph({"nodes": [{"id": "A"}], "edges": []})
        with self.assertRaises(ValueError):
            kg.rotate_graph(self.graph, quarter_turns=True)

    def test_perturbations_support_negative_tests(self):
        removed = kg.perturb_graph(self.graph, mode="remove-edge")
        self.assertEqual(len(removed["edges"]), 2)
        reversed_graph = kg.perturb_graph(self.graph, mode="reverse-edge", edge_index=0)
        self.assertEqual((reversed_graph["edges"][0]["source"], reversed_graph["edges"][0]["target"]), ("B", "A"))
        dangling = kg.perturb_graph(self.graph, mode="dangling-edge", edge_index=0)
        self.assertNotIn("B", [n["id"] for n in dangling["nodes"]])
        self.assertIn("B", [e["target"] for e in dangling["edges"]])
        with self.assertRaises(ValueError):
            kg.perturb_graph(self.graph, edge_index=99)

    def test_concept_view_preserves_statements_and_shared_concept(self):
        graph = deepcopy(self.graph)
        graph["nodes"] += [{"id": "concept:commands", "name": "コマンド実行"},
                           {"id": "concept:validation", "name": "検証"},
                           {"id": "view:statement:0", "name": "Existing ID"}]
        graph["edges"][0].update(topics=["concept:commands", "concept:validation"],
                                 asserted_by="lock/a", state="success")
        graph["edges"][1].update(topics=["concept:commands"], asserted_by="test/b",
                                 state="not_collected")
        graph["edges"].append(deepcopy(graph["edges"][1]))  # retain parallel observations
        before = deepcopy(graph)
        result = kg.concept_view(graph)
        self.assertEqual(graph, before)
        self.assertEqual(result, kg.concept_view(graph))
        self.assertTrue(result["view_only"])
        self.assertEqual(result["source_schema"], "test/1")
        self.assertEqual(result["spine"], ["concept:commands", "concept:validation", "view:unclassified"])
        statement_nodes = [n for n in result["nodes"] if n.get("view_role") == "statement"]
        self.assertEqual([n["statement"] for n in statement_nodes], graph["edges"])
        self.assertNotEqual(statement_nodes[0]["id"], "view:statement:0")
        # Exact source/target leg per observation, not a Cartesian product
        # across all participants in a shared concept.
        for node in statement_nodes:
            statement = node["statement"]
            self.assertIn({"source": statement["source"], "target": node["id"],
                           "relation": "view:source"}, result["edges"])
            self.assertIn({"source": node["id"], "target": statement["target"],
                           "relation": "view:target"}, result["edges"])
        self.assertEqual(len(result["edges"]), 13)
        self.assertEqual(len([e for e in result["edges"]
                              if e["source"] == "concept:commands"]), 3)
        self.assertIn("D", {n["id"] for n in result["nodes"]})  # isolated original node
        self.assertFalse(any(e["source"] == "A" and e["target"] == "C" for e in result["edges"]))
        self.assertEqual(len({n["id"] for n in result["nodes"]}), len(result["nodes"]))
        result["nodes"][0]["name"] = "changed"
        statement_nodes[0]["statement"]["state"] = "changed"
        self.assertEqual(graph, before)

    def test_concept_view_invalid_topics_and_unclassified(self):
        for topics in ("A", ["missing"], ["A", "A"], [None], None):
            graph = deepcopy(self.graph)
            graph["edges"][0]["topics"] = topics
            with self.subTest(topics=topics), self.assertRaises(ValueError):
                kg.concept_view(graph)
        graph = deepcopy(self.graph)
        graph["edges"][0].pop("relation")
        with self.assertRaisesRegex(ValueError, "named relation"):
            kg.concept_view(graph)
        with self.assertRaisesRegex(ValueError, "dangling"):
            kg.concept_view({"nodes": [{"id": "A"}],
                             "edges": [{"source": "A", "target": "B", "relation": "x"}]})
        self.assertEqual(kg.concept_view({"nodes": [{"id": "A"}], "edges": []})["spine"], [])
        self.assertEqual(kg.concept_view(self.graph)["spine"], ["view:unclassified"])

    def test_concept_view_cli_uses_same_projection(self):
        run = subprocess.run([sys.executable, "-S", str(ROOT / "onto.py"), "concept-view", "-"],
                             input=json.dumps(self.graph), text=True, capture_output=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(json.loads(run.stdout), kg.concept_view(self.graph))

    def test_concept_memberships_is_many_to_many_with_exact_evidence(self):
        graph = deepcopy(self.graph)
        graph["nodes"] += [{"id": "topic:x"}, {"id": "topic:y"}]
        graph["edges"][0]["topics"] = ["topic:x", "topic:y"]
        graph["edges"][1]["topics"] = ["topic:x"]
        graph["edges"][2]["topics"] = ["topic:y"]
        graph["edges"].append(deepcopy(graph["edges"][0]))
        before = deepcopy(graph)
        result = kg.concept_memberships(graph)
        self.assertTrue(result["view_only"])
        self.assertEqual(result["spine"], ["topic:x", "topic:y"])
        self.assertEqual([n["statement"] for n in result["statements"]], graph["edges"])
        by = {(e["source"], e["target"]): e for e in result["edges"]}
        self.assertEqual(set(by), {(t, p) for t in ("topic:x", "topic:y") for p in ("A", "B", "C")})
        self.assertEqual(by[("topic:x", "B")]["roles"],
                         {"source": ["view:statement:1"], "target": ["view:statement:0", "view:statement:3"]})
        self.assertEqual(by[("topic:x", "B")]["count"], 3)
        self.assertTrue(all(e["relation"] == "view:membership" for e in result["edges"]))
        filtered = kg.concept_memberships(graph, topics=["topic:y"])
        self.assertEqual(filtered["spine"], ["topic:y"])
        self.assertEqual(len(filtered["statements"]), 3)
        self.assertEqual(len(filtered["edges"]), 3)
        self.assertEqual(kg.concept_memberships(graph, topics=[])["edges"], [])
        with self.assertRaises(ValueError):
            kg.concept_memberships(graph, topics=["missing"])
        result["statements"][0]["statement"]["source"] = "other"
        self.assertEqual(graph, before)

    def test_membership_self_edge_counts_once(self):
        graph = {"nodes": [{"id": "a", "view_role": "statement", "statement": {"fake": True}}],
                 "edges": [{"source": "a", "target": "a", "relation": "self"}]}
        result = kg.concept_memberships(graph)
        self.assertEqual(len(result["statements"]), 1)
        self.assertEqual(result["edges"][0]["count"], 1)
        self.assertEqual(result["edges"][0]["roles"]["source"], result["edges"][0]["roles"]["target"])

    def test_cli_reads_and_writes_toon(self):
        # 📜 a TOON graph reads like its JSON; --format toon writes what parse_toon reads back
        graph = deepcopy(self.graph)
        for node in graph["nodes"]:
            node["weight"] = random.randint(1, 9) * 10 ** -random.randint(1, 12)
        source = toon.dump_toon(graph)
        self.assertIn("edges[3]{source,relation,target}:", source)
        onto = [sys.executable, "-S", str(ROOT / "onto.py")]
        for args in (["build", "-"], ["focus", "-", "A", "--depth", "2"], ["order", "-"],
                     ["rotate", "-"], ["mask", "-", "--node", "A"], ["concept-view", "-"], ["cycles", "-"]):
            with self.subTest(args=args):
                runs = {}
                for spelling, text in (("json", json.dumps(graph)), ("toon", source)):
                    for form in ("json", "toon"):
                        run = subprocess.run([*onto, *args, "--format", form], input=text, text=True, capture_output=True)
                        self.assertEqual(run.returncode, 0, run.stderr)
                        runs[spelling, form] = (json.loads if form == "json" else toon.parse_toon)(run.stdout)
                self.assertEqual(len({json.dumps(value, sort_keys=True) for value in runs.values()}), 1, runs)
        mermaid = subprocess.run([*onto, "mermaid", "-"], input=source, text=True, capture_output=True)
        self.assertEqual(mermaid.returncode, 0, mermaid.stderr)
        self.assertTrue(mermaid.stdout.startswith("```mermaid"))
        for bad in ("nodes[2]{id}:\n  A\n", '{"nodes": [], "nodes": []}'):
            with self.subTest(bad=bad):
                run = subprocess.run([*onto, "order", "-"], input=bad, text=True, capture_output=True)
                self.assertEqual((run.returncode, run.stdout), (2, ""))

    def test_cli_stdin_and_error(self):
        command = [sys.executable, "-S", str(ROOT / "onto.py"), "focus", "-", "A", "--depth", "1", "--direction", "out"]
        hit = subprocess.run(command, input=json.dumps(self.graph), text=True, capture_output=True)
        self.assertEqual(hit.returncode, 0, hit.stderr)
        self.assertEqual([n["id"] for n in json.loads(hit.stdout)["nodes"]], ["A", "B"])
        failure = subprocess.run([*command[:-4], "absent"], input=json.dumps(self.graph), text=True, capture_output=True)
        self.assertEqual(failure.returncode, 2)
        self.assertEqual(failure.stdout, "")


def edge(source, target):
    return {"source": source, "target": target}


class RelationCyclesTests(unittest.TestCase):
    def test_parent_cycle_is_reported_and_an_acyclic_branch_is_omitted(self):
        relations = [{"kind": "derived_from", "source": "a:x", "target": "a:y", "lock": "a:r"},
                     {"kind": "derived_from", "source": "a:y", "target": "a:x", "lock": "a:r"},
                     {"kind": "derived_from", "source": "b:p", "target": "b:q", "lock": "b:r"}]
        self.assertEqual(ga.relation_cycles(relations), [["a:x", "a:y", "a:x"]])

    def test_empty_and_a_chain_have_no_cycle(self):
        self.assertEqual(ga.relation_cycles([]), [])
        self.assertEqual(ga.relation_cycles([edge("a", "b"), edge("b", "c")]), [])

    def test_self_loop_and_limit(self):
        self.assertEqual(ga.relation_cycles([edge("x", "x")]), [["x", "x"]])
        pairs = [edge(a, b) for a, b in ("ab", "ba", "cd", "dc", "ef", "fe")]
        found = ga.relation_cycles(pairs, limit=2)
        self.assertEqual(len(found), 2)
        self.assertTrue(all(c[0] == c[-1] for c in found))


class Keys(unittest.TestCase):
    def test_collision_is_visible_even_with_missing_fields(self):
        rows = [{"id": "a", "value": 1}, {"id": "a", "value": 2}, {}, {"id": None}, {"id": ""}]
        result = ontology.key_report(rows, [("id",)])["id"]
        self.assertEqual((result["verdict"], result["collisions"], result["missing"]), ("collides", 1, 3))

    def test_json_types_are_distinct_and_object_order_is_irrelevant(self):
        values = [1, "1", True, 1.0, False, 0, "False", [1], "[1]", {"a": 1, "b": 2}]
        rows = [{"id": value} for value in values]
        result = ontology.key_report(rows, [("id",)])["id"]
        self.assertEqual((result["verdict"], result["distinct"]), ("key", len(values)))
        rows.append({"id": {"b": 2, "a": 1}})
        self.assertEqual(ontology.key_report(rows, [("id",)])["id"]["verdict"], "repeat")

    def test_composite_values_do_not_merge_on_display_separator(self):
        rows = [{"a": "x+y", "b": "z"}, {"a": "x", "b": "y+z"}, {"a": "x+y", "b": "q"}]
        result = ontology.key_report(rows, [("a",), ("a", "b")])
        self.assertEqual(result["a"]["verdict"], "collides")
        self.assertEqual(result["a+b"]["verdict"], "key")

    def test_repeats_collisions_and_missing_are_counted_independently(self):
        rows = [{"id": "a"}, {"id": "a"}, {"id": "b", "v": 1}, {"id": "b", "v": 2}, {}]
        result = ontology.key_report(rows, [("id",)])["id"]
        self.assertEqual((result["verdict"], result["repeats"], result["collisions"], result["missing"]),
                         ("collides", 1, 1, 1))

    def test_additional_observations_demote_keys_without_mutating_history(self):
        rows = [{"id": "a", "source": "one"}]
        before = ontology.key_report(rows, [("id",), ("id", "source")])
        rows.append({"id": "a", "source": "two"})
        after = ontology.key_report(rows, [("id",), ("id", "source")])
        rows.append({"id": "b"})
        missing = ontology.key_report(rows, [("id", "source")])
        self.assertEqual(before["id"]["verdict"], "key")
        self.assertEqual(after["id"]["verdict"], "collides")
        self.assertEqual(after["id+source"]["verdict"], "key")
        self.assertEqual(missing["id+source"]["verdict"], "incomplete")

    def test_empty_observations_do_not_promote_and_candidates_are_unambiguous(self):
        self.assertEqual(ontology.key_report([], [("id",)])["id"]["verdict"], "incomplete")
        for candidate in [(), ("id", "id"), ("a+b",), ("",)]:
            with self.subTest(candidate=candidate), self.assertRaises(ValueError):
                ontology.key_report([{"id": 1}], [candidate])

    def test_iterator_is_shared_across_candidates_and_input_is_not_changed(self):
        rows = [{"id": "a", "source": "one"}, {"id": "b", "source": "one"}]
        original = json.dumps(rows)
        result = ontology.key_report(iter(rows), [("id",), ("source",)])
        self.assertEqual(result["source"]["verdict"], "collides")
        self.assertEqual(json.dumps(rows), original)

    def test_a_handle_becomes_a_key_only_while_it_is_complete_and_unique(self):
        rows = [{"id": "a", "run": 1, "job": "x"}, {"id": "b", "run": 1, "job": None}, {"id": "c", "run": 2, "job": "x"}]
        report = ontology.key_report(rows, [("id",), ("run",), ("job",), ("run", "id")])
        self.assertEqual([report[k]["verdict"] for k in ("id", "run", "job", "run+id")], ["key", "collides", "collides", "key"])
        self.assertEqual((report["job"]["collisions"], report["job"]["missing"]), (1, 1))
        again = ontology.key_report(rows + [dict(rows[0])], [("id",)])["id"]
        self.assertEqual((again["verdict"], again["repeats"], again["collisions"]), ("repeat", 1, 0))
        broken = ontology.key_report(rows + [{"id": "a", "run": 9, "job": "y"}], [("id",)])["id"]  # one more entry demotes it
        self.assertEqual((broken["verdict"], broken["examples"]), ("collides", ["a"]))

    def test_identity_refuses_empty_and_preserves_typed_candidates(self):
        self.assertIsNone(ontology.identity([], [("id",)])["key"])
        self.assertEqual(ontology.identity([{"id": 1}, {"id": "1"}], [("id",)])["key"], ["id"])


SHEET = """
graph:
  type: Calculation
  name: title
  nodes[2]{table,id,type,name}:
    symbols,symbol,Quantity,label
    results,symbol,Quantity,label
  edges[3]{table,column,relation,type}:
    results,uses,uses,Quantity
    symbols,unit,unit,Unit
    results,unit,unit,Unit
title: 送電
condition: 抵抗だけの送電線とみなす。
note: null
symbols[2]{symbol,label,value,unit}:
  P,送る電力,1000,W
  V,電圧,100,V
results[2]:
  - symbol: I
    label: 電流
    expression: P / V
    unit: A
    uses[2]: P,V
  - label: ""
    expression: I^2
    uses[1]: I
"""


class TableGraph(unittest.TestCase):
    """🗂️ One definition, read as it is by whoever uses it and as a graph by its own ``graph`` entry."""

    def setUp(self):
        self.sheet = toon.parse_toon(SHEET.lstrip())

    def test_rows_are_nodes_and_their_cells_point(self):
        before = deepcopy(self.sheet)
        graph = kg.table_graph(self.sheet, scope="note")
        self.assertEqual(self.sheet, before)
        nodes = {node["id"]: node for node in graph["nodes"]}
        self.assertEqual(list(nodes), ["note", "note/P", "note/V", "note/I", "note/results-2", "Unit:W", "Unit:V", "Unit:A"])
        self.assertEqual(nodes["note"], {"id": "note", "type": "Calculation", "name": "送電", "condition": "抵抗だけの送電線とみなす。"})
        self.assertEqual(nodes["note/P"], {"id": "note/P", "type": "Quantity", "name": "送る電力", "symbol": "P", "value": 1000})
        self.assertEqual(nodes["note/results-2"], {"id": "note/results-2", "type": "Quantity", "expression": "I^2"})
        said = {(edge["source"], edge["relation"], edge["target"]) for edge in graph["edges"]}
        self.assertEqual({row for row in said if row[1] == "uses"},
                         {("note/I", "uses", "note/P"), ("note/I", "uses", "note/V"), ("note/results-2", "uses", "note/I")})
        self.assertEqual(len([row for row in said if row[1] == "partOf"]), 4)
        self.assertEqual([n["id"] for n in kg.slice_graph(graph, "note/V", depth=2, direction="in", relations=["uses"])["nodes"]],
                         ["note/V", "note/I", "note/results-2"])

    def test_the_same_symbol_twice_is_two_nodes_until_a_key_is_chosen(self):
        other = {**self.sheet, "symbols": [{"symbol": "V", "label": "体積", "value": 2, "unit": "L"}], "results": []}
        joined = kg.join_graphs([kg.table_graph(self.sheet, scope="a"), kg.table_graph(other, scope="b")])
        rows = [node for node in joined["nodes"] if node.get("symbol") == "V"]
        self.assertEqual([(node["id"], node["name"]) for node in rows], [("a/V", "電圧"), ("b/V", "体積")])
        named = [node for node in joined["nodes"] if node["type"] == "Quantity" and "symbol" in node]
        self.assertEqual(ontology.identity(named, [("symbol",), ("symbol", "name")])["key"], ["symbol", "name"])
        same = kg.table_graph(self.sheet, scope="a")
        self.assertEqual(len(kg.join_graphs([same, kg.table_graph({**self.sheet, "symbols": []} | {"results": []}, scope="c")])["nodes"]),
                         len(same["nodes"]) + 1)
        with self.assertRaisesRegex(ValueError, "differs"):
            kg.join_graphs([same, *({"nodes": [{"id": "Unit:V", "type": "Unit", "name": name}], "edges": []} for name in ("volt", "voltage"))])

    def test_other_tables_need_only_their_own_shape(self):
        catalog = {"categories": {"physics": "物理", "health": "生命"},
                   "library": [{"case": "heat", "category": "physics", "tags": ["2d", "map"], "note": "板"}, {"case": "dose", "category": "health"}]}
        shape = {"nodes": [{"table": "categories", "id": "key", "type": "Category", "name": "value"}, {"table": "library", "id": "case", "type": "Topic"}],
                 "edges": [{"table": "library", "column": "category", "relation": "in", "type": "Category"},
                           {"table": "library", "column": "tags", "relation": "tagged", "type": "Tag"}]}
        graph = kg.table_graph(catalog, shape)
        self.assertEqual([node["id"] for node in graph["nodes"]], ["physics", "health", "heat", "dose", "Tag:2d", "Tag:map"])
        self.assertIn({"source": "heat", "relation": "in", "target": "physics"}, graph["edges"])
        named = kg.table_graph({"params": [{"name": "D", "label": "拡散率", "min": 0}, {"name": "t"}]}, {"nodes": [{"table": "params", "id": "name", "type": "Quantity", "name": "label"}]})
        self.assertEqual(named["nodes"], [{"id": "D", "type": "Quantity", "name": "拡散率", "min": 0}, {"id": "t", "type": "Quantity"}])
        written = {"nodes": [{"id": "a", "type": "Food", "name": "りんご"}, {"id": "b", "type": "Class"}], "edges": []}
        self.assertEqual(kg.table_graph(written, {"nodes": [{"table": "nodes", "id": "id", "name": "name"}]})["nodes"], written["nodes"])

    def test_a_key_makes_rows_of_several_tables_one_node_and_says_which_column_did(self):
        shape = {"nodes": [{"table": "tools", "id": "id", "type": "Tool", "name": "title", "key": True}, {"table": "names", "id": "tool", "type": "Tool", "key": True},
                           {"table": "repos", "id": "name", "type": "Repository", "key": True}, {"table": "site.shelves", "id": "label", "type": "Shelf"},
                           {"table": "site.shelves.cards", "id": "id", "type": "Card", "relation": "on"}],
                 "edges": [{"table": "tools", "column": "from", "relation": "madeFrom", "type": "Repository", "split": " "},
                           {"table": "site.shelves.cards", "column": "tool", "relation": "opens", "type": "Tool"}]}
        site = {"tools": [{"id": "maps", "title": "地図", "from": "ONTO  Aoi"}, {"id": "chat", "from": ""}], "names": [{"tool": "maps", "en": "Maps"}],
                "repos": [{"name": "ONTO", "language": "Python"}, {"name": "Aoi"}],
                "site": {"shelves": [{"label": "上", "cards": [{"id": "c1", "tool": "maps"}]}, {"label": "下", "cards": []}, {"label": "奥"}]}}
        graph = kg.table_graph(site, shape, scope="top")
        nodes = {node["id"]: node for node in graph["nodes"]}
        self.assertEqual(nodes["Tool:maps"], {"id": "Tool:maps", "type": "Tool", "name": "地図", "en": "Maps", "key": ["tools.id", "names.tool"]})
        self.assertEqual(nodes["Tool:chat"], {"id": "Tool:chat", "type": "Tool", "name": "chat", "key": ["tools.id"]})
        said = [tuple(edge.values()) for edge in graph["edges"]]
        self.assertEqual(said, [("top/c1", "on", "top/上"), ("Tool:maps", "madeFrom", "Repository:ONTO"), ("Tool:maps", "madeFrom", "Repository:Aoi"),
                                ("top/c1", "opens", "Tool:maps")])
        # another definition points at the same value: the node that describes it is the one that stays, whichever comes first
        page = kg.table_graph({"uses": "maps", "repo": "ONTO"}, {"type": "Page", "edges": [{"column": "uses", "relation": "in", "type": "Tool"}]}, scope="p")
        for order in ([graph, page], [page, graph]):
            joined = kg.join_graphs(order)
            self.assertEqual([node for node in joined["nodes"] if node["type"] == "Tool" and node["id"] == "Tool:maps"], [nodes["Tool:maps"]])
        for change, reason in (({"names": [{"tool": "maps", "title": "x", "from": "x"}, {"tool": "maps", "title": "y"}]}, "described twice, with another title"),
                               ({"tools": [{"title": "無名"}]}, "its key"), ({"tools": [{"id": "maps", "from": "Aio"}]}, "no Repository has that id"),
                               ({"repos": [{"name": "ONTO", "key": 1}, {"name": "Aoi"}]}, "column key")):
            with self.subTest(reason=reason), self.assertRaisesRegex(ValueError, reason):
                kg.table_graph({**site, **change}, shape)

    def test_nested_table_containment_is_independent_of_declaration_order(self):
        from itertools import permutations, product

        for keyed, rooted, order in product((False, True), (False, True), permutations(range(3))):
            with self.subTest(keyed=keyed, rooted=rooted, order=order):
                data = {"shelves": [
                    {"id": "a", "cards": [{"id": "b", "items": [{"id": "c"}]}]},
                    {"id": "d", "cards": [{"id": "e", "items": [{"id": "f"}]}]},
                ]}
                places = [
                    {"table": "shelves", "id": "id", "type": "Shelf", "key": keyed},
                    {"table": "shelves.cards", "id": "id", "type": "Card", "key": keyed, "relation": "on"},
                    {"table": "shelves.cards.items", "id": "id", "type": "Item", "key": keyed},
                ]
                shape = {"nodes": [places[i] for i in order], **({"type": "Root"} if rooted else {})}
                original = deepcopy((data, shape))
                def node_id(kind, value):
                    return f"{kind}:{value}" if keyed else f"s/{value}"

                expected = {(node_id("Card", b), "on", node_id("Shelf", a))
                            for a, b in (("a", "b"), ("d", "e"))}
                expected |= {(node_id("Item", c), "partOf", node_id("Card", b))
                             for b, c in (("b", "c"), ("e", "f"))}
                if rooted:
                    expected |= {(node_id("Shelf", a), "partOf", "s") for a in ("a", "d")}
                graph = kg.table_graph(data, shape, scope="s")
                actual = {(e["source"], e["relation"], e["target"]) for e in graph["edges"]}
                self.assertEqual(actual, expected)
                self.assertEqual(len(graph["edges"]), len(expected))
                self.assertEqual({n["id"] for n in graph["nodes"]},
                                 {node_id(k, v) for k, v in (("Shelf", "a"), ("Shelf", "d"),
                                  ("Card", "b"), ("Card", "e"), ("Item", "c"), ("Item", "f"))}
                                 | ({"s"} if rooted else set()))
                self.assertEqual((data, shape), original)

    def test_two_repositories_tables_with_one_key_add_up_and_a_contradiction_is_refused(self):
        """🗝️ A mapping's own keys are a key column too: names kept in one repository reach the node another one describes."""
        faces = kg.table_graph({"faces": [{"emoji": "😀", "feeling": "喜び"}, {"emoji": "🫥", "feeling": "無"}]},
                               {"nodes": [{"table": "faces", "id": "emoji", "type": "Emoji", "key": True}],
                                "edges": [{"table": "faces", "column": "feeling", "relation": "shows", "type": "Feeling"}]})
        shape = {"nodes": [{"table": "names", "id": "key", "type": "Emoji", "name": "value", "key": True}]}
        names = kg.table_graph({"names": {"😀": "grinning face", "🔥": "fire"}}, shape)
        before = deepcopy([faces, names])
        for order in ([faces, names], [names, faces]):
            joined = {node["id"]: node for node in kg.join_graphs(order)["nodes"] if node["type"] == "Emoji"}
            self.assertEqual({key: (node["name"], sorted(node["key"])) for key, node in joined.items()}, {
                "Emoji:😀": ("grinning face", ["faces.emoji", "names.key"]), "Emoji:🫥": ("🫥", ["faces.emoji"]), "Emoji:🔥": ("fire", ["names.key"])})
        self.assertEqual([faces, names], before)
        with self.assertRaisesRegex(ValueError, "Emoji:😀 is described twice, with another name in another graph"):
            kg.join_graphs([names, kg.table_graph({"names": {"😀": "smile"}}, shape)])
        handles = {"nodes": [{"table": "names", "id": "key", "type": "Emoji", "name": "value"}]}   # no key: a handle, and nothing is said of keys
        self.assertEqual(kg.table_graph({"names": {"fire": "火", "wind": {"value": None, "since": 1}}}, handles)["nodes"],
                         [{"id": "fire", "type": "Emoji", "name": "火"}, {"id": "wind", "type": "Emoji", "since": 1}])
        with self.assertRaisesRegex(ValueError, "fire differs"):
            kg.join_graphs([kg.table_graph({"names": {"fire": name}}, handles) for name in ("火", "炎")])

    def test_joined_attributes_do_not_erase_json_types(self):
        pairs = (
            (True, 1, False), (False, 0, False), (1, 1.0, False),
            (0.0, -0.0, False), ([True], [1], False), ([1], [1.0], False),
            ("1", 1, False), (1, 2, False), (True, True, True),
            (1, 1, True), (1.0, 1.0, True), ([1, True], [1, True], True),
        )
        for left, right, equal in pairs:
            for first, second in ((left, right), (right, left)):
                for mode in ("one-table", "keyed-join", "unkeyed-join"):
                    with self.subTest(first=repr(first), second=repr(second), mode=mode):
                        rows = [{"symbol": "x", "value": value} for value in (first, second)]
                        shape = {"nodes": [{"table": "values", "id": "symbol", "type": "Quantity",
                                            "key": mode != "unkeyed-join"}]}
                        data = {"values": rows}
                        before = deepcopy(data)
                        def merge():
                            if mode == "one-table":
                                return kg.table_graph(data, shape)
                            graphs = [kg.table_graph({"values": [row]}, shape) for row in rows]
                            snapshot = repr(graphs)
                            try:
                                return kg.join_graphs(graphs)
                            finally:
                                self.assertEqual(repr(graphs), snapshot)
                        if equal:
                            self.assertEqual(repr(merge()["nodes"][0]["value"]), repr(first))
                        else:
                            with self.assertRaisesRegex(ValueError, "described twice|differs between"):
                                merge()
                        self.assertEqual(repr(data), repr(before))

    def test_a_value_is_one_key_with_or_without_a_variation_selector(self):
        """🔣 U+FE0F and U+FE0E only choose how a character is drawn: ⚙ kept in one table is ⚙️ pointed at by another."""
        gear, coloured, text = "\u2699", "\u2699\ufe0f", "\u2699\ufe0e"
        named = {"nodes": [{"table": "names", "id": "key", "type": "Emoji", "name": "value", "key": True}]}
        shown = {"nodes": [{"table": "signs", "id": "id", "type": "Sign"}],
                 "edges": [{"table": "signs", "column": "emoji", "relation": "shownAs", "type": "Emoji"}]}
        for kept, used in ((gear, coloured), (coloured, gear), (text, coloured), (gear, gear)):
            names = kg.table_graph({"names": {kept: "gear", "👨\u200d💻": "technologist"}}, named)
            signs = kg.table_graph({"signs": [{"id": "settings", "emoji": used}, {"id": "work", "emoji": "👨\u200d💻"}, {"id": "man", "emoji": "👨"}]}, shown)
            for order in ([names, signs], [signs, names]):
                with self.subTest(kept=ascii(kept), used=ascii(used), first=order[0]["nodes"][0]["type"]):
                    joined = kg.join_graphs(order)
                    self.assertEqual({node["id"]: node["name"] for node in joined["nodes"] if node["type"] == "Emoji"},
                                     {f"Emoji:{gear}": "gear", "Emoji:👨\u200d💻": "technologist", "Emoji:👨": "👨"})   # a joiner is part of the emoji
                    self.assertEqual([edge["target"] for edge in joined["edges"]], [f"Emoji:{gear}", "Emoji:👨\u200d💻", "Emoji:👨"])
        alone = kg.table_graph({"signs": [{"id": "settings", "emoji": coloured}, {"id": "again", "emoji": gear}]}, shown)
        self.assertEqual([node for node in alone["nodes"] if node["type"] == "Emoji"], [{"id": f"Emoji:{gear}", "type": "Emoji", "name": coloured}])
        faces = {"nodes": [{"table": "faces", "id": "emoji", "type": "Emoji", "key": True}]}
        rows = [{"emoji": coloured, "mood": "calm"}, {"emoji": gear, "use": "settings"}]
        for one in (kg.table_graph({"faces": rows}, faces), kg.join_graphs([kg.table_graph({"faces": [row]}, faces) for row in rows])):
            self.assertEqual(one["nodes"], [{"id": f"Emoji:{gear}", "type": "Emoji", "name": coloured, "mood": "calm", "use": "settings", "key": ["faces.emoji"]}])
        with self.assertRaisesRegex(ValueError, "described twice, with another name"):
            kg.table_graph({"names": {gear: "gear", coloured: "cog"}}, named)
        handles = {"nodes": [{"table": "names", "id": "key", "type": "Emoji", "name": "value"}]}   # no key: ids stay as written
        self.assertEqual([node["id"] for node in kg.table_graph({"names": {gear: "gear", coloured: "cog"}}, handles)["nodes"]], [gear, coloured])

    def test_mapping_keys_cannot_be_replaced_by_row_columns(self):
        cases = (
            ({"a": "value"}, True), ({"a": {"value": 1}}, True),
            ({"a": {"key": "a", "value": 1}}, True),
            ({"a": {"key": "b", "value": 1}}, False),
            ({"a": {"key": True}}, False), ({"a": {"key": None}}, False),
            ({"a": {"key": []}}, False), ({"a": {"key": ""}}, False),
            ({"a": {"key": "b"}, "b": {"key": "a"}}, False),
            ({"a": {"key": "a"}, "b": {"key": "b"}}, True),
            ({"⚙": {"key": "⚙️"}}, False), ({}, True),
        )
        for rows, valid in cases:
            for keyed in (False, True):
                for nested in (False, True):
                    with self.subTest(rows=rows, keyed=keyed, nested=nested):
                        place = {"table": "groups.entries" if nested else "entries",
                                 "id": "key", "type": "Entry", "key": keyed}
                        data = {"groups": [{"id": "g", "entries": rows}]} if nested else {"entries": rows}
                        shape = {"nodes": ([{"table": "groups", "id": "id", "type": "Group"}]
                                           if nested else []) + [place]}
                        before = deepcopy((data, shape))
                        if valid:
                            graph = kg.table_graph(data, shape, scope="s")
                            expected = [f"Entry:{key}" if keyed else f"s/{key}" for key in rows]
                            self.assertEqual([n["id"] for n in graph["nodes"] if n["type"] == "Entry"], expected)
                            self.assertEqual(graph["edges"], [
                                {"source": identity, "relation": "partOf", "target": "s/g"}
                                for identity in expected if nested
                            ])
                        else:
                            with self.assertRaisesRegex(ValueError, "row key contradicts its mapping key"):
                                kg.table_graph(data, shape, scope="s")
                        self.assertEqual((data, shape), before)

    def test_scalar_table_values_are_not_silently_treated_as_absent(self):
        cases = (
            (None, True), ([], True), ({}, True),
            ([{"key": "a"}], True), ({"a": {"value": 1}}, True),
            (False, False), (0, False), (0.0, False), (-0.0, False),
            ("", False), (True, False), (1, False), ("x", False), ([1], False),
        )
        for nested in (False, True):
            table = "groups.entries" if nested else "entries"
            shape = {"nodes": ([{"table": "groups", "id": "id", "type": "Group"}]
                               if nested else []) + [{"table": table, "id": "key", "type": "Entry"}]}
            for index, (rows, valid) in enumerate((*cases, (None, True))):
                holder = {"id": "g"} if nested else {}
                if index < len(cases):
                    holder["entries"] = deepcopy(rows)
                data = {"groups": [holder]} if nested else holder
                before = deepcopy((data, shape))
                with self.subTest(nested=nested, case=index, rows=rows):
                    if valid:
                        graph = kg.table_graph(data, shape, scope="s")
                        expected = ["s/a"] if index in (3, 4) else []
                        self.assertEqual([n["id"] for n in graph["nodes"] if n["type"] == "Entry"], expected)
                        self.assertEqual(graph["edges"], [
                            {"source": identity, "relation": "partOf", "target": "s/g"}
                            for identity in expected if nested
                        ])
                    else:
                        with self.assertRaisesRegex(ValueError, "not a table of rows"):
                            kg.table_graph(data, shape, scope="s")
                    self.assertEqual((data, shape), before)

    def test_shape_row_containers_are_not_silently_discarded(self):
        data = {"entries": [{"id": "a"}], "uses": "x"}
        for part, row, target, relation in (
                ("nodes", {"table": "entries", "id": "id", "type": "Entry"}, "s/a", "partOf"),
                ("edges", {"column": "uses", "relation": "uses", "type": "External"}, "External:x", "uses")):
            cases = (
                (None, True), ([], True), ((), True), ([row], True), ((row,), True),
                (False, False), (0, False), (0.0, False), (-0.0, False), ("", False),
                ({}, False), (True, False), (1, False), ("x", False),
                ({"table": "entries"}, False), ([None], False), ([1], False),
            )
            for index, (value, valid) in enumerate((*cases, (None, True))):
                shape = {"type": "Document"}
                if index < len(cases):
                    shape[part] = deepcopy(value)
                before = deepcopy((data, shape))
                with self.subTest(part=part, case=index):
                    if valid:
                        graph = kg.table_graph(data, shape, scope="s")
                        has_row = index in (3, 4)
                        self.assertEqual([node["id"] for node in graph["nodes"]],
                                         ["s", target] if has_row else ["s"])
                        expected = {"source": target if part == "nodes" else "s", "relation": relation,
                                    "target": "s" if part == "nodes" else target}
                        self.assertEqual(graph["edges"], [expected] if has_row else [])
                    else:
                        with self.assertRaisesRegex(ValueError, "a row of a table graph's shape takes"):
                            kg.table_graph(data, shape, scope="s")
                    self.assertEqual((data, shape), before)

    def test_typed_handles_do_not_depend_on_table_declaration_order(self):
        from itertools import product

        for handle, reverse, mode in product(("a", "日本語", "⚙"), (False, True),
                                              ("ambiguous", "same", "different", "different-kind")):
            with self.subTest(handle=handle, reverse=reverse, mode=mode):
                left = {"table": "left", "id": "id", "type": "Thing", "key": True}
                right = {"table": "right", "id": "id",
                         "type": "Other" if mode == "different-kind" else "Thing",
                         "key": mode == "same"}
                data = {"left": [{"id": handle}],
                        "right": [{"id": handle + "2" if mode == "different" else handle}],
                        "uses": handle}
                shape = {"type": "Document", "nodes": [right, left] if reverse else [left, right],
                         "edges": [{"column": "uses", "relation": "uses", "type": "Thing"}]}
                before = deepcopy((data, shape))
                if mode == "ambiguous":
                    with self.assertRaisesRegex(ValueError, "ambiguous row id"):
                        kg.table_graph(data, shape, scope="s")
                else:
                    graph = kg.table_graph(data, shape, scope="s")
                    self.assertEqual([edge for edge in graph["edges"] if edge["relation"] == "uses"],
                                     [{"source": "s", "relation": "uses", "target": "Thing:" + handle}])
                    self.assertEqual(len(graph["nodes"]), 2 if mode == "same" else 3)
                self.assertEqual((data, shape), before)

    def test_containment_does_not_choose_between_multiple_parent_identities(self):
        from itertools import permutations, product

        for handle, mode, order in product(("a", "日本語", "⚙"),
                                            ("ambiguous", "same", "no-child"), permutations(range(3))):
            with self.subTest(handle=handle, mode=mode, order=order):
                places = [
                    {"table": "groups", "id": "id", "type": "Group", "key": True},
                    {"table": "groups", "id": "id",
                     "type": "Group" if mode == "same" else "Category", "key": True},
                    {"table": "groups.entries", "id": "id", "type": "Entry"},
                ]
                data = {"groups": [{"id": handle,
                                    "entries": [] if mode == "no-child" else [{"id": "child"}]}]}
                shape = {"type": "Document", "nodes": [places[i] for i in order]}
                before = deepcopy((data, shape))
                if mode == "ambiguous":
                    with self.assertRaisesRegex(ValueError, "ambiguous containing row"):
                        kg.table_graph(data, shape, scope="s")
                else:
                    graph = kg.table_graph(data, shape, scope="s")
                    expected = ([{"source": "s/child", "relation": "partOf", "target": "Group:" + handle}]
                                if mode == "same" else [])
                    self.assertEqual([e for e in graph["edges"] if e["source"] == "s/child"], expected)
                    self.assertEqual({n["id"] for n in graph["nodes"]},
                                     {"s", "Group:" + handle,
                                      "s/child" if mode == "same" else "Category:" + handle})
                self.assertEqual((data, shape), before)

    def test_a_shape_that_does_not_fit_is_refused(self):
        def change(part, row, **cells):
            sheet = deepcopy(self.sheet)
            sheet["graph"][part][row].update(cells)
            return sheet
        for sheet, reason in (
                ({"symbols": []}, "takes nodes"), (change("nodes", 0, column="x"), "takes table id"), (change("edges", 0, type=""), "needs"),
                (change("edges", 0, table="other"), "no node: other"), (change("nodes", 0, type=""), "no type"),
                ({**self.sheet, "symbols": [*self.sheet["symbols"], self.sheet["symbols"][0]]}, "listed twice"),
                ({**self.sheet, "symbols": self.sheet["symbols"][:1]}, "no Quantity has that id"),
                ({**self.sheet, "symbols": [{"symbol": "P", "name": "x"}], "results": []}, "column name needs its place"),
                ({**self.sheet, "symbols": ["P"]}, "not a table"),
                ({**self.sheet, "results": [{"symbol": "I", "uses": [{"P": 1}]}]}, "plain values")):
            with self.subTest(reason=reason), self.assertRaisesRegex(ValueError, reason):
                kg.table_graph(sheet)

    def test_random_tables_come_back_from_their_graph(self):
        """🎲 What the graph says, put back into rows, is what the tables said: nothing is lost and nothing is added."""
        rng, letters = random.Random(20261227), "aZ9 _é電圧/%<>\"\\|{}#:²🌊"
        for _ in range(300):
            word = lambda: "".join(rng.choice(letters) for _ in range(rng.randint(1, 5))).strip() or "x"
            names = list(dict.fromkeys(word() for _ in range(rng.randint(1, 6))))
            symbols = [{"symbol": name, **({"label": word()} if rng.random() < 0.7 else {}), **({"unit": word()} if rng.random() < 0.7 else {}),
                        "value": rng.choice([rng.randint(-9, 9), rng.uniform(-1, 1) * 10 ** rng.randint(-30, 30), word(), rng.random() < 0.5])} for name in names]
            results = [{"expression": word(), "uses": rng.sample(names, rng.randint(1, len(names)))} for _ in range(rng.randint(0, 4))]
            sheet, scope = {**self.sheet, "symbols": symbols, "results": results}, word()
            if any(f"{scope}/{name}" == f"{scope}/results-{n}" for name in names for n in range(1, 5)):
                continue
            graph = kg.table_graph(sheet, scope=scope)
            to = lambda node, relation: [edge["target"] for edge in graph["edges"] if edge["source"] == node["id"] and edge["relation"] == relation]
            back = {True: [], False: []}
            for node in graph["nodes"]:
                if node["type"] == "Quantity":
                    row = {key: cell for key, cell in node.items() if key not in ("id", "type", "name")}
                    row |= {"label": node["name"]} if "name" in node else {}
                    row |= {"unit": unit.removeprefix("Unit:") for unit in to(node, "unit")}
                    row |= {"uses": [used.removeprefix(scope + "/") for used in to(node, "uses")]} if to(node, "uses") else {}
                    back["symbol" in node].append(row)
            self.assertEqual((back[True], back[False]), (symbols, results))
            if ontology_rdf:
                text = ontology.turtle(graph)
                read = ontology.typed_graph(ontology_rdf.Graph().parse(data=text, format="turtle"))
                order = lambda edge: json.dumps(edge, sort_keys=True, ensure_ascii=False)
                self.assertEqual(read, {"nodes": sorted(graph["nodes"], key=lambda n: n["id"]), "edges": sorted(graph["edges"], key=order)})

    def test_cli_reads_a_definition_as_its_graph(self):
        run = lambda *args, text="": subprocess.run([sys.executable, str(ROOT / "onto.py"), *args], input=text, capture_output=True, encoding="utf-8")
        built = run("build", "-", text=SHEET.lstrip())
        self.assertEqual(json.loads(built.stdout), kg.table_graph(self.sheet))
        self.assertEqual(json.loads(run("focus", "-", "V", "--relation", "uses", text=SHEET.lstrip()).stdout)["nodes"][-1]["id"], "I")
        turtle = run("build", "-", "--format", "turtle", text=SHEET.lstrip()).stdout
        self.assertIn('<urn:onto:V> a onto:Quantity ;\n    rdfs:label "電圧" ;\n    onto:symbol "V" ;\n    onto:value 100 ;', turtle)
        self.assertEqual(run("order", "-", "--format", "turtle", text=SHEET.lstrip()).returncode, 2)


@unittest.skipUnless(ontology_rdf, "optional exchange dependency rdflib is not installed")
class TurtleText(unittest.TestCase):
    def test_evidence_and_vocabulary_survive_and_foreign_statements_are_refused(self):
        graph = {"nodes": [{"id": "a", "type": "PR", "files": ["x", "y"], "gone": None, "日本語": True}, {"id": "b/1", "type": "PR"}, {"id": "c"}],
                 "edges": [{"source": "a", "relation": "dependsOn", "target": "b/1", "at": "2026-12-27"}, {"source": "a", "relation": "近い", "target": "c"}]}
        relations = {"dependsOn": (("PR",), "PR")}
        read = lambda text: ontology_rdf.Graph().parse(data=text, format="turtle")
        text = ontology.turtle(graph, relations=relations)
        del graph["nodes"][0]["gone"]
        self.assertEqual(ontology.typed_graph(read(text)), {"nodes": graph["nodes"], "edges": graph["edges"]})
        self.assertIn("a rdf:Statement", text)
        self.assertNotIn("onto:dependsOn <", text)
        self.assertIn("onto:dependsOn a rdf:Property ; rdfs:range onto:PR ; rdfs:domain onto:PR .", text)
        self.assertIn("ot:seen <urn:x:b%201> .", ontology.turtle({"nodes": [{"id": "a", "type": "PR", "seen": "b 1"}], "edges": []},
                                                                 prefix="ot", resources="urn:x:", references=("seen",)))
        seen = {"nodes": graph["nodes"], "edges": [{"source": "a", "relation": "dependsOn", "target": "b/1", "seen": "c"}]}
        self.assertEqual(ontology.typed_graph(read(ontology.turtle(seen, references=("seen",)))), seen)   # a claim's id comes back as an id
        for foreign in ("<urn:x> a <urn:onto-terms:T> .", "<urn:onto:x> a <urn:other:T> ."):
            with self.assertRaisesRegex(ValueError, "is not under"):
                ontology.typed_graph(read(foreign))
        with self.assertRaisesRegex(ValueError, "names no relation"):
            ontology.turtle({"nodes": [{"id": "a"}], "edges": [{"source": "a", "target": "a"}]})


if __name__ == "__main__":
    unittest.main()
