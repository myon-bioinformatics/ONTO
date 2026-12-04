"""Builder, focus/slice, visual rotation, masking and adversarial graph regression."""
import json
import subprocess
import sys
import unittest
from copy import deepcopy
from pathlib import Path

import knowledgegraph as kg
import ontology

ROOT = Path(__file__).resolve().parents[1]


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
        self.assertEqual(kg.relation_cycles(relations), [["a:x", "a:y", "a:x"]])

    def test_empty_and_a_chain_have_no_cycle(self):
        self.assertEqual(kg.relation_cycles([]), [])
        self.assertEqual(kg.relation_cycles([edge("a", "b"), edge("b", "c")]), [])

    def test_self_loop_and_limit(self):
        self.assertEqual(kg.relation_cycles([edge("x", "x")]), [["x", "x"]])
        pairs = [edge(a, b) for a, b in ("ab", "ba", "cd", "dc", "ef", "fe")]
        found = kg.relation_cycles(pairs, limit=2)
        self.assertEqual(len(found), 2)
        self.assertTrue(all(c[0] == c[-1] for c in found))


class Keys(unittest.TestCase):
    def test_a_handle_becomes_a_key_only_while_it_is_complete_and_unique(self):
        rows = [{"id": "a", "run": 1, "job": "x"}, {"id": "b", "run": 1, "job": None}, {"id": "c", "run": 2, "job": "x"}]
        report = ontology.key_report(rows, [("id",), ("run",), ("job",), ("run", "id")])
        self.assertEqual([report[k]["verdict"] for k in ("id", "run", "job", "run+id")], ["key", "collides", "incomplete", "key"])
        again = ontology.key_report(rows + [dict(rows[0])], [("id",)])["id"]
        self.assertEqual((again["verdict"], again["repeats"], again["collisions"]), ("repeat", 1, 0))
        broken = ontology.key_report(rows + [{"id": "a", "run": 9, "job": "y"}], [("id",)])["id"]  # one more entry demotes it
        self.assertEqual((broken["verdict"], broken["examples"]), ("collides", ["a"]))


if __name__ == "__main__":
    unittest.main()
