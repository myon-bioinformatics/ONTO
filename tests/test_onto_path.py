"""Resolution order, markers, and errors for the canonical ontolib/onto_path.py."""
import hashlib
import importlib.util
import json
import os
import sys
import tempfile
import types
import unittest
from collections import Counter
from pathlib import Path
from unittest.mock import patch

_REPO = Path(__file__).resolve().parents[1]
if str(_REPO) not in sys.path:
    sys.path.insert(0, str(_REPO))

from _cli import cli_args
from ontolib import onto_path

_conditions = cli_args.load_vendored(
    "onto_pythdragoras_conditions", _REPO / "vendor" / "pythdragoras_conditions.py"
)
compare_condition = _conditions.compare_condition
compare_conditions = _conditions.compare_conditions


# Enabled only in the existing CI JUnit execution. Mutant code has a
# different filename and must never earn canonical coverage.
_TRACE = None
_TRACE_TOOLS = None
_SOURCE = _REPO / "ontolib" / "onto_path.py"
_CONDITIONS = _REPO / "vendor" / "pythdragoras_conditions.py"
_PROFILES = {}


def _track_resolver(path):
    if _TRACE is None:
        return
    if path.read_bytes() != _SOURCE.read_bytes():
        raise AssertionError("cannot credit a modified resolver: " + str(path))
    key = str(path.resolve())
    profile = json.loads(path.with_name("checkout-roots.json").read_text(encoding="utf-8"))
    identity = (profile["onto_dirname"], tuple(profile["roots"]))
    if key in _PROFILES and _PROFILES[key] != identity:
        raise AssertionError("cannot rebind resolver observation to a different profile: " + key)
    _TRACE.lines.setdefault(key, set())
    _TRACE.arcs.setdefault(key, set())
    _TRACE.entries.setdefault(key, {"function": Counter(), "resumable": Counter()})
    _PROFILES[key] = identity


def _observed_profiles(profiles, lines, expected_lines):
    condition = {"col": "lines", "op": "intersects", "value": expected_lines}
    return {profile for key, profile in profiles.items()
            if compare_condition({"lines": lines.get(key)}, condition) is True}


def _coverage_propositions(profiles, required, expected_lines, expected_arcs, lines, arcs):
    """Domain contracts over one already measured canonical resolver receipt."""
    return compare_conditions({"profiles": profiles, "lines": lines, "arcs": arcs}, {
        "required_profiles": {"col": "profiles", "op": "covers_nonempty", "value": required},
        "lines_complete": {"col": "lines", "op": "covers_nonempty", "value": expected_lines},
        "arcs_complete": {"col": "arcs", "op": "covers_nonempty", "value": expected_arcs},
    })


def setUpModule():
    global _TRACE, _TRACE_TOOLS
    if not os.environ.get("ONTO_RESOLVER_COVERAGE"):
        return
    from runpy import run_path
    _TRACE_TOOLS = run_path(str(_REPO / "vendor" / "branch_trace.py"))
    _TRACE = _TRACE_TOOLS["BranchTrace"]([_CONDITIONS], count_entries=True)
    _PROFILES.clear()
    _track_resolver(Path(onto_path.__file__))
    _TRACE.start()


def tearDownModule():
    global _TRACE
    if _TRACE is None:
        return
    trace, _TRACE = _TRACE, None
    trace.stop()
    source = _SOURCE.read_bytes()
    code = compile(source, str(_SOURCE), "exec")
    expected_lines = _TRACE_TOOLS["executable_lines"](code)
    expected_arcs = _TRACE_TOOLS["static_arcs"](code)
    # Only the registered resolver profiles can earn resolver coverage.
    lines = set().union(*(trace.lines[key] for key in _PROFILES))
    arcs = set().union(*(trace.arcs[key] for key in _PROFILES))
    missing_lines = sorted(expected_lines - lines)
    missing_arcs = sorted(expected_arcs - arcs)
    profiles = sorted(_observed_profiles(_PROFILES, trace.lines, expected_lines))
    lock = json.loads((_REPO / "vendor.lock.json").read_text(encoding="utf-8"))
    provider, = (row for row in lock["files"]
                 if row["destination"] == "vendor/pythdragoras_conditions.py"
                 and row["repository"] == "myon-bioinformatics/PythDRagoras")
    data = _CONDITIONS.read_bytes()
    if (hashlib.sha256(data).hexdigest() != provider["sha256"]
            or hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest() != provider["blob_sha"]):
        raise AssertionError("cannot credit modified PythDRagoras conditions")
    entries = trace.entries[str(_CONDITIONS.resolve())]
    report = {
        "schema": "onto-resolver-coverage/1",
        "source": "ontolib/onto_path.py",
        "sha256": hashlib.sha256(source).hexdigest(),
        "git_blob_sha": hashlib.sha1(b"blob " + str(len(source)).encode() + b"\0" + source).hexdigest(),
        "python": ".".join(map(str, sys.version_info[:3])),
        "profiles": [{"onto_dirname": dirname, "roots": list(names)} for dirname, names in profiles],
        "statements": {"total": len(expected_lines), "executed": len(expected_lines & lines), "missing": missing_lines},
        "branches": {"total": len(expected_arcs), "executed": len(expected_arcs & arcs), "missing": missing_arcs},
        "specialist_activity": {
            "basis": "cpython_trace_call_events",
            "scope": "test_onto_path_current_thread",
            "consumer": "myon-bioinformatics/ONTO",
            "provider": provider["repository"],
            "source": provider["source"],
            "destination": provider["destination"],
            "provider_revision": provider["commit"],
            "blob_sha": provider["blob_sha"],
            "sha256": provider["sha256"],
            "function_entries": sum(entries["function"].values()),
            "resumable_entries": sum(entries["resumable"].values()),
        },
    }
    output = Path(os.environ["ONTO_RESOLVER_COVERAGE"])
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    if not report["specialist_activity"]["function_entries"]:
        raise AssertionError("PythDRagoras reuse was not observed in the resolver tests")
    required = {(".", ("ONTO", "TaxOntOy")), ("ONTO", ("ONTO",)), ("ONTO", ("ONTO", "TaxOntOy", "OnTautoLogy"))}
    propositions = _coverage_propositions(profiles, required, expected_lines, expected_arcs,
                                          lines, arcs)
    if not all(result is True for result in propositions.values()):
        raise AssertionError("incomplete canonical resolver coverage: " + json.dumps(report))


def _touch(path, text="marker\n"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


class ResolverCoverageEvidenceTests(unittest.TestCase):
    def test_registered_profile_requires_canonical_line_observation(self):
        first = ("ONTO", ("ONTO",))
        second = (".", ("ONTO", "TaxOntOy"))
        third = ("ONTO", ("ONTO", "TaxOntOy", "OnTautoLogy"))
        profiles = {"first": first, "second": second, "third": third, "copy": first}
        lines = {"first": set(), "second": {999}, "copy": {10}, "mutant": {10}}
        self.assertEqual(_observed_profiles(profiles, lines, {10, 20}), {first})
        lines["second"] = {20}
        lines["third"] = {10}
        self.assertEqual(_observed_profiles(profiles, lines, {10, 20}), {first, second, third})
        self.assertEqual(_observed_profiles(profiles, lines, set()), set())

    def test_multiple_profile_propositions_reuse_one_observation(self):
        profile = ("ONTO", ("ONTO", "TaxOntOy"))
        profiles = {"registered": profile, "missing": ("ONTO", ("ONTO",))}
        lines = {"registered": {10, 30}, "mutant": {20}}
        before = {key: values.copy() for key, values in lines.items()}
        # No execution/tracing can be triggered by these predicates.
        with patch.dict(globals(), {"_TRACE": None}):
            observed = _observed_profiles(profiles, lines, {10, 20})
            facts = {"profiles": observed}
            self.assertEqual(compare_conditions(facts, {
                "present": {"col": "profiles", "op": "intersects", "value": [profile]},
                "all": {"col": "profiles", "op": "contains_all", "value": list(profiles.values())},
                "mutant_absent": {"col": "profiles", "op": "disjoint", "value": [profiles["missing"]]},
                "exact": {"col": "profiles", "op": "set_equals", "value": [profile]},
                "unobserved": {"col": "unknown", "op": "set_equals", "value": []},
            }), {"present": True, "all": False, "mutant_absent": True, "exact": True, "unobserved": None})
            self.assertEqual(_observed_profiles(profiles, lines, {20}), set())
        self.assertEqual(lines, before)
        self.assertEqual(observed, {profile})

    def test_named_coverage_propositions_reject_incomplete_domains_and_receipts(self):
        profile = ("ONTO", ("ONTO",))
        args = [{profile}, {profile}, {10}, {(10, 20)}, {10}, {(10, 20)}]
        good = _coverage_propositions(*args)
        self.assertEqual(good, dict.fromkeys(("required_profiles", "lines_complete", "arcs_complete"), True))
        for index, bad, name, expected in (
            (0, None, "required_profiles", None),
            (0, set(), "required_profiles", False),
            (1, set(), "required_profiles", False),
            (2, set(), "lines_complete", False),
            (3, set(), "arcs_complete", False),
            (4, set(), "lines_complete", False),
            (4, {999}, "lines_complete", False),
            (4, None, "lines_complete", None),
            (5, set(), "arcs_complete", False),
            (5, {(20, 10)}, "arcs_complete", False),
            (5, None, "arcs_complete", None),
        ):
            with self.subTest(name=name, bad=bad):
                changed = args.copy()
                changed[index] = bad
                before = repr(changed)
                result = _coverage_propositions(*changed)
                self.assertIs(result[name], expected)
                self.assertFalse(all(value is True for value in result.values()))
                self.assertEqual(repr(changed), before)
        self.assertEqual(_coverage_propositions(*args), good)

    def test_same_path_cannot_rebind_observation_to_another_profile(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "onto_path.py"
            path.write_bytes(_SOURCE.read_bytes())
            profile = path.with_name("checkout-roots.json")
            profile.write_text(json.dumps({"onto_dirname": "ONTO", "roots": ["ONTO"]}), encoding="utf-8")
            trace = types.SimpleNamespace(lines={}, arcs={}, entries={})
            profiles = {}
            with patch.dict(globals(), {"_TRACE": trace, "_PROFILES": profiles}):
                _track_resolver(path)
                key = str(path.resolve())
                trace.lines[key].add(10)
                trace.entries[key]["function"]["1:resolve"] += 1
                _track_resolver(path)
                self.assertEqual(trace.entries[key]["function"], {"1:resolve": 1})
                profile.write_text(json.dumps({"onto_dirname": ".", "roots": ["ONTO", "TaxOntOy"]}),
                                   encoding="utf-8")
                with self.assertRaisesRegex(AssertionError, "cannot rebind"):
                    _track_resolver(path)
                self.assertEqual(profiles[key], ("ONTO", ("ONTO",)))
                self.assertEqual(trace.lines[key], {10})


class PathTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ))
        os.environ.pop(onto_path.ONTO_ENV, None)
        os.environ.pop(onto_path.TAXONTOY_ENV, None)

    def test_explicit_beats_env_beats_sibling_beats_walk_up(self):
        marker = onto_path.ONTO_MARKER
        dirname = onto_path.ONTO_DIRNAME
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            explicit = base / "explicit"
            via_env = base / "from-env"
            tree = base / "tree"
            # Neighbor check is anchor.parent / dirname; walk-up is a higher hit.
            anchor = tree / "proj" / "nested" / "tool.py"
            sibling = anchor.parent / dirname
            walked = tree / dirname
            _touch(explicit / marker, "explicit\n")
            _touch(via_env / marker, "env\n")
            _touch(sibling / marker, "sibling\n")
            _touch(walked / marker, "walk\n")
            _touch(anchor, "")
            with patch.dict(os.environ, {onto_path.ONTO_ENV: str(via_env)}):
                self.assertEqual(
                    onto_path.resolve_root("ONTO", explicit, anchor=anchor),
                    explicit.resolve(),
                    "explicit",
                )
                self.assertEqual(onto_path.resolve_root("ONTO", anchor=anchor), via_env.resolve(), "env")
            os.environ.pop(onto_path.ONTO_ENV, None)
            self.assertEqual(onto_path.resolve_root("ONTO", anchor=anchor), sibling.resolve(), "sibling")
            (sibling / marker).unlink()
            self.assertEqual(onto_path.resolve_root("ONTO", anchor=anchor), walked.resolve(), "walk-up")

    def test_onto_resolves_to_its_own_root(self):
        marker = onto_path.ONTO_MARKER
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            own = base / "this-checkout"
            _touch(base / "ONTO" / marker, "named-sibling\n")
            _touch(own / marker, "own\n")
            anchor = _touch(own / "pkg" / "tool.py", "")
            self.assertEqual(onto_path.resolve_root("ONTO", anchor=anchor), own.resolve())
            self.assertEqual(onto_path.resolve_root("ONTO", anchor=own), own.resolve())
            self.assertEqual(onto_path.marker_file("ONTO", anchor=anchor), (own / marker).resolve())
        expected_root = Path(onto_path.__file__).resolve().parents[1]
        self.assertEqual(onto_path.resolve_root("ONTO"), expected_root)
        self.assertEqual(onto_path.marker_file("ONTO", anchor=_REPO / "tests" / "test_onto_path.py"), _REPO / marker)
        canonical = _REPO / "ontolib" / "onto_path.py"
        spec = importlib.util.spec_from_file_location("onto_path_canonical_checkout", canonical)
        loaded = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(loaded)
        self.assertEqual(Path(loaded.__file__).resolve(), canonical.resolve())
        self.assertEqual(loaded.resolve_root("ONTO"), _REPO)

    def test_sibling_directory_beats_a_nested_copy_and_walks_up(self):
        marker = onto_path.TAXONTOY_MARKER
        name = onto_path.TAXONTOY_DIRNAME
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            project = base / "proj"
            _touch(base / name / marker, "sibling\n")
            _touch(project / name / marker, "nested\n")
            anchor = _touch(project / "tool.py", "")
            self.assertEqual(onto_path.resolve_root("TaxOntOy", anchor=anchor), (base / name).resolve())
            (base / name / marker).unlink()
            nested = base / "parent" / "vendor" / "app"
            _touch(base / "parent" / name / marker, "ancestor\n")
            deep = _touch(nested / "tool.py", "")
            self.assertEqual(onto_path.resolve_root("TaxOntOy", anchor=deep), (base / "parent" / name).resolve())

    def test_marker_must_be_a_file(self):
        marker = onto_path.ONTO_MARKER
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            directory = base / "decoy" / marker
            directory.mkdir(parents=True)
            anchor = _touch(base / "decoy" / "app" / "tool.py", "")
            with self.assertRaises(onto_path.RootError) as raised:
                onto_path.resolve_root("ONTO", anchor=anchor)
            self.assertEqual(
                str(raised.exception),
                f"ONTO が見つからない。ONTO_ROOT= を渡す（{marker} がある checkout）",
            )
            unmarked = base / "empty"
            unmarked.mkdir()
            with self.assertRaises(onto_path.RootError) as raised:
                onto_path.resolve_root("ONTO", unmarked, anchor=anchor)
            self.assertEqual(
                str(raised.exception),
                f"ONTO が見つからない（{unmarked.resolve()} に {marker} がない）。ONTO_ROOT= を渡す",
            )

    def test_error_messages_name_the_env_var(self):
        marker = onto_path.ONTO_MARKER
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            anchor = _touch(base / "alone" / "tool.py", "")
            with self.assertRaises(onto_path.RootError) as raised:
                onto_path.resolve_root("ONTO", anchor=anchor)
            self.assertEqual(
                str(raised.exception),
                f"ONTO が見つからない。ONTO_ROOT= を渡す（{marker} がある checkout）",
            )
            with self.assertRaises(onto_path.RootError) as raised:
                onto_path.resolve_root("TaxOntOy", anchor=anchor)
            self.assertEqual(
                str(raised.exception),
                f"TaxOntOy が見つからない。TAXONTOY_ROOT= を渡す（{onto_path.TAXONTOY_MARKER} がある checkout）",
            )
            with self.assertRaises(onto_path.RootError) as raised:
                onto_path.resolve_root("missing", anchor=anchor)
            self.assertEqual(str(raised.exception), "未知の checkout 名: missing（ONTO, TaxOntOy）")
            via_env = base / "from-env"
            _touch(via_env / marker, "env\n")
            bad = base / "not-a-checkout"
            bad.mkdir()
            _touch(base / "ONTO" / marker, "would-infer\n")
            with patch.dict(os.environ, {onto_path.ONTO_ENV: str(bad)}):
                with self.assertRaises(onto_path.RootError) as raised:
                    onto_path.resolve_root("ONTO", anchor=anchor)
            self.assertEqual(
                str(raised.exception),
                f"ONTO が見つからない（{bad.resolve()} に {marker} がない）。ONTO_ROOT= を渡す",
            )
            with patch.dict(os.environ, {onto_path.ONTO_ENV: str(via_env)}):
                with self.assertRaises(onto_path.RootError) as raised:
                    onto_path.resolve_root("ONTO", "   ", anchor=anchor)
            self.assertEqual(
                str(raised.exception),
                f"ONTO が見つからない。ONTO_ROOT= を渡す（{marker} がある checkout）",
            )
            self.assertNotIn(str(via_env), str(raised.exception))
        with self.assertRaises(onto_path.RootError) as raised:
            onto_path.explicit_from_argv(["--onto-root"])
        self.assertEqual(str(raised.exception), "--onto-root の値が無い。ONTO_ROOT= を渡す")
        with self.assertRaises(onto_path.RootError) as raised:
            onto_path.explicit_from_argv(["--taxontoy-root"])
        self.assertEqual(str(raised.exception), "--taxontoy-root の値が無い。TAXONTOY_ROOT= を渡す")
        blank = {"ONTO": None, "TaxOntOy": None}
        self.assertEqual(onto_path.explicit_from_argv([]), blank)
        self.assertEqual(
            onto_path.explicit_from_argv(["graph", "--onto-root", "/onto", "--taxontoy-root", "/tax"]),
            {"ONTO": "/onto", "TaxOntOy": "/tax"},
        )
        self.assertEqual(
            onto_path.explicit_from_argv(["--onto-root=/onto", "--taxontoy-root=/tax", "audit"]),
            {"ONTO": "/onto", "TaxOntOy": "/tax"},
        )
        self.assertEqual(
            onto_path.explicit_from_argv(["--onto-root", "/first", "--onto-root", "/second"]),
            {"ONTO": "/second", "TaxOntOy": None},
        )
        self.assertEqual(onto_path.explicit_from_argv(["--", "--onto-root", "/ignored"]), blank)
        self.assertEqual(
            onto_path.explicit_from_argv(["--onto-root", "/onto", "--", "--taxontoy-root", "/tax"]),
            {"ONTO": "/onto", "TaxOntOy": None},
        )
        self.assertEqual(onto_path.explicit_from_argv(["--onto-root-extra", "/nope"]), blank)
        self.assertEqual(onto_path.explicit_from_argv(["--onto-root="]), {"ONTO": "", "TaxOntOy": None})

    def test_dot_dirname_prefers_the_anchor_directory_over_a_parent_decoy(self):
        marker = onto_path.ONTO_MARKER
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            _touch(base / marker, "decoy\n")
            checkout = base / "checkout"
            anchor = _touch(
                checkout / "ontolib" / "onto_path.py",
                (_REPO / "ontolib" / "onto_path.py").read_text(encoding="utf-8"),
            )
            _touch(anchor.with_name("checkout-roots.json"), (_REPO / "ontolib/checkout-roots.json").read_text(encoding="utf-8"))
            _touch(checkout / marker, "own\n")
            self.assertEqual(onto_path.infer_checkout(".", marker, anchor), checkout.resolve())
            self.assertEqual(onto_path.resolve_root("ONTO", anchor=anchor), checkout.resolve())
            spec = importlib.util.spec_from_file_location("onto_path_default_anchor", anchor)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            self.assertEqual(module.infer_checkout(".", marker), checkout.resolve())
            self.assertEqual(module.resolve_root("ONTO"), checkout.resolve())

    def test_named_dirname_still_prefers_a_sibling_then_walks_up(self):
        marker = onto_path.ONTO_MARKER
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            project = base / "child"
            _touch(base / "ONTO" / marker, "sibling\n")
            _touch(project / "ONTO" / marker, "nested\n")
            anchor = _touch(project / "tool.py", "")
            self.assertEqual(onto_path.infer_checkout("ONTO", marker, anchor), (base / "ONTO").resolve())
            (base / "ONTO" / marker).unlink()
            self.assertEqual(onto_path.infer_checkout("ONTO", marker, anchor), (project / "ONTO").resolve())
            _touch(base / "parent" / "ONTO" / marker, "ancestor\n")
            deep = _touch(base / "parent" / "vendor" / "app" / "tool.py", "")
            self.assertEqual(
                onto_path.infer_checkout("ONTO", marker, deep),
                (base / "parent" / "ONTO").resolve(),
            )

    def test_blank_env_falls_through_and_tilde_explicit_expands(self):
        marker = onto_path.ONTO_MARKER
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            home = base / "home"
            checkout = home / "checkout"
            _touch(checkout / marker, "home\n")
            anchor = _touch(base / "empty" / "tool.py", "")
            _touch(base / "inferred" / marker, "inferred\n")
            with patch.dict(os.environ, {onto_path.ONTO_ENV: "  \t "}):
                self.assertEqual(
                    onto_path.resolve_root("ONTO", anchor=base / "inferred" / "tool.py"),
                    (base / "inferred").resolve(),
                )
            with patch.dict(os.environ, {"HOME": str(home), onto_path.ONTO_ENV: ""}):
                os.environ.pop(onto_path.ONTO_ENV, None)
                self.assertEqual(
                    onto_path.resolve_root("ONTO", "~/checkout", anchor=anchor),
                    checkout.resolve(),
                )
                self.assertEqual(
                    onto_path.resolve_root("ONTO", Path("~/checkout"), anchor=anchor),
                    checkout.resolve(),
                )

    def test_bind_installs_onto_and_checks_origin(self):
        marker = onto_path.ONTO_MARKER
        table = onto_path.TAXONTOY_MARKER
        name = onto_path.TAXONTOY_DIRNAME
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            checkout = base / "checkout"
            tax = base / name
            _touch(checkout / marker, "marker = True\n")
            _touch(checkout / "ontolib/__init__.py", "")
            _touch(tax / table, "{}\n")
            anchor = _touch(checkout / "tool.py", "")
            with (
                patch.dict(sys.modules),
                patch.object(sys, "path", sys.path.copy()),
                patch.object(onto_path, "RESOLVED", {}),
            ):
                sys.modules.pop("ontolib", None)
                sys.modules.pop("ontolib.knowledgegraph", None)
                found = onto_path.bind(anchor, {"ONTO": checkout, "TaxOntOy": tax})
                self.assertEqual(found["ONTO"], checkout.resolve())
                self.assertEqual(found["TaxOntOy"], tax.resolve())
                self.assertEqual(os.environ[onto_path.ONTO_ENV], str(checkout.resolve()))
                self.assertEqual(os.environ[onto_path.TAXONTOY_ENV], str(tax.resolve()))
                self.assertEqual(onto_path.RESOLVED["ONTO"], checkout.resolve())
                self.assertEqual(onto_path.import_roots(), ("ONTO",))
                entry = str(checkout.resolve())
                self.assertEqual(sys.path[0], entry)
                onto_path.install_root(checkout)
                self.assertEqual(sys.path[0], entry)
                self.assertEqual(sys.path.count(entry), 1)
                sys.modules.pop("ontolib.knowledgegraph", None)
                self.assertEqual(
                    onto_path.verify_origin(checkout, onto_path.ONTO_MODULES, onto_path.ONTO_ENV),
                    checkout.resolve(),
                )
                self.assertEqual(
                    onto_path.verify_origin(checkout, (), onto_path.ONTO_ENV),
                    checkout.resolve(),
                )
                with patch.dict(os.environ, {onto_path.ONTO_ENV: "keep-onto", onto_path.TAXONTOY_ENV: "keep-tax"}):
                    kept = onto_path.bind(anchor, {"ONTO": checkout, "TaxOntOy": tax})
                    self.assertEqual(kept["ONTO"], checkout.resolve())
                    self.assertEqual(os.environ[onto_path.ONTO_ENV], "keep-onto")
                    self.assertEqual(os.environ[onto_path.TAXONTOY_ENV], "keep-tax")
                sys.modules.pop("ontolib.knowledgegraph", None)
                only_tax = onto_path.bind(anchor, names=("TaxOntOy",))
                self.assertEqual(set(only_tax), {"TaxOntOy"})
                self.assertEqual(only_tax["TaxOntOy"], tax.resolve())
                self.assertNotIn("ontolib.knowledgegraph", sys.modules)

    def test_verify_origin_names_a_missing_or_foreign_module(self):
        marker = onto_path.ONTO_MARKER
        with tempfile.TemporaryDirectory() as tmp:
            checkout = Path(tmp) / "checkout"
            _touch(checkout / marker, "marker = True\n")
            with patch.dict(sys.modules):
                missing = types.ModuleType("ontolib.knowledgegraph")
                missing.__file__ = None
                sys.modules["ontolib.knowledgegraph"] = missing
                with self.assertRaises(onto_path.RootError) as raised:
                    onto_path.verify_origin(checkout, ("ontolib.knowledgegraph",), onto_path.ONTO_ENV)
                self.assertEqual(
                    str(raised.exception),
                    "モジュールの出どころが不正（ontolib.knowledgegraph=(なし)）。ONTO_ROOT= を渡す",
                )
                wrong = types.ModuleType("ontolib.knowledgegraph")
                wrong.__file__ = str(checkout.parent / marker)
                other = types.ModuleType("other_mod")
                other.__file__ = None
                sys.modules["ontolib.knowledgegraph"] = wrong
                sys.modules["other_mod"] = other
                with self.assertRaises(onto_path.RootError) as raised:
                    onto_path.verify_origin(checkout, ("ontolib.knowledgegraph", "other_mod"), onto_path.ONTO_ENV)
                message = str(raised.exception)
                self.assertIn(f"ontolib.knowledgegraph={checkout.parent / marker}", message)
                self.assertIn("other_mod=(なし)", message)
                self.assertIn("ONTO_ROOT= を渡す", message)


    def test_verify_origin_rejects_same_directory_renamed_source(self):
        with tempfile.TemporaryDirectory(prefix="onto-移設-") as tmp:
            checkout = Path(tmp).resolve()
            for name in ("onto", "ontolib.knowledgegraph", "tautolib.ontautology_graphs"):
                canonical = checkout.joinpath(*name.split(".")).with_suffix(".py")
                renamed = canonical.with_name(canonical.stem + "_old.py")
                _touch(canonical, "value = 1\n")
                _touch(renamed, "value = 1\n")
                for source, accepted in ((canonical, True), (renamed, False)):
                    with self.subTest(name=name, source=source.name), patch.dict(sys.modules):
                        spec = importlib.util.spec_from_file_location(name, source)
                        module = importlib.util.module_from_spec(spec)
                        spec.loader.exec_module(module)
                        sys.modules[name] = module
                        if accepted:
                            self.assertEqual(onto_path.verify_origin(checkout, (name,), onto_path.ONTO_ENV), checkout)
                        else:
                            with self.assertRaises(onto_path.RootError) as raised:
                                onto_path.verify_origin(checkout, (name,), onto_path.ONTO_ENV)
                            self.assertIn(str(source), str(raised.exception))
                self.assertEqual(canonical.read_text(encoding="utf-8"), renamed.read_text(encoding="utf-8"))

    def test_verify_origin_accepts_dotted_module_and_rejects_wrong_nested_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            checkout = Path(tmp) / "checkout"
            name = "_onto_origin_fixture.graph"
            _touch(checkout / "_onto_origin_fixture/__init__.py", "")
            marker = _touch(checkout / "_onto_origin_fixture/graph.py", "value = 1\n")
            with patch.dict(sys.modules), patch.object(sys, "path", sys.path.copy()):
                onto_path.install_root(checkout)
                self.assertEqual(onto_path.verify_origin(checkout, (name,), onto_path.ONTO_ENV), checkout.resolve())
                self.assertEqual(Path(sys.modules[name].__file__).resolve(), marker.resolve())
                wrong = types.ModuleType(name)
                wrong.__file__ = str(checkout / "graph.py")
                sys.modules[name] = wrong
                with self.assertRaises(onto_path.RootError) as raised:
                    onto_path.verify_origin(checkout, (name,), onto_path.ONTO_ENV)
                self.assertIn(name, str(raised.exception))



def _load_profile(root, dirname, names):
    """Load the canonical source with an isolated consumer checkout profile."""
    source = (_REPO / "ontolib" / "onto_path.py").read_text(encoding="utf-8")
    path = _touch(root / "lib" / "onto_path.py", source)
    _touch(path.with_name("checkout-roots.json"),
           json.dumps({"onto_dirname": dirname, "roots": names}))
    _track_resolver(path)
    spec = importlib.util.spec_from_file_location("_onto_consumer_resolver", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class ResolverFixture(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ))
        for key in ("ONTO_ROOT", "TAXONTOY_ROOT", "OTL_ROOT", "ONTO_CHECKOUT"):
            os.environ.pop(key, None)
        self.enterContext(patch.dict(sys.modules))
        self.enterContext(patch.object(sys, "path", sys.path.copy()))
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def load_profile(self, names, dirname="ONTO"):
        return _load_profile(self.root, dirname, names)


class ResolverProfileTests(ResolverFixture):
    def test_exact_same_source_supports_each_consumer_profile(self):
        for index, (names, dirname) in enumerate((
            (["ONTO"], "ONTO"),
            (["ONTO", "TaxOntOy"], "."),
            (["ONTO", "TaxOntOy", "OnTautoLogy"], "ONTO"),
        )):
            with self.subTest(roots=names):
                module = _load_profile(self.root / str(index), dirname, names)
                self.assertEqual(list(module.ROOTS), names)
                expected = {"ONTO": "--onto-root", "TaxOntOy": "--taxontoy-root", "OnTautoLogy": "--otl-root"}
                self.assertEqual(module.FLAGS, tuple((expected[name], name) for name in names))
                self.assertEqual([module.ROOTS[name]["flag"] for name in names],
                                 [expected[name] for name in names])
                self.assertEqual(module.ONTO_DIRNAME, dirname)
                self.assertEqual(set(module.explicit_from_argv([])), set(names))
                self.assertEqual(module.import_roots(), tuple(name for name in names if name != "TaxOntOy"))
                if "OnTautoLogy" in names:
                    self.assertEqual(module.explicit_from_argv(["--otl-root", "fixture"])["OnTautoLogy"], "fixture")

    def test_resolver_propagates_unexpected_mapping_error_and_accepts_tuple_iterator(self):
        module = self.load_profile(["ONTO"])

        class BrokenRoots(dict):
            def __getitem__(self, key):
                raise RuntimeError("mapping failure")

        with patch.object(module, "ROOTS", BrokenRoots(module.ROOTS)):
            with self.assertRaisesRegex(RuntimeError, "mapping failure"):
                module.resolve_root("ONTO")
        # Exercise the iterator path as well as CPython's optimized tuple call.
        with patch.object(module, "tuple", new=lambda items: tuple(items), create=True):
            self.assertEqual(module.import_roots(), ("ONTO",))

    def test_consumer_resolution_layouts_and_errors(self):
        for index, names in enumerate((["ONTO"], ["ONTO", "TaxOntOy", "OnTautoLogy"])):
            with self.subTest(roots=names):
                base = self.root / str(index)
                module = _load_profile(base / "consumer", "ONTO", names)
                self.assertEqual(module._anchor_dir(None), base / "consumer")
                own = base / "dot" / "checkout"
                marker = _touch(own / module.ONTO_MARKER)
                _touch(own.parent / module.ONTO_MARKER)
                self.assertEqual(module.infer_checkout(".", module.ONTO_MARKER, own), own)
                marker.unlink()
                self.assertEqual(module.infer_checkout(".", module.ONTO_MARKER, own), own.parent)
                for name, spec in module.ROOTS.items():
                    with self.subTest(name=name), patch.dict(os.environ):
                        child = base / "child" / spec["dirname"]
                        _touch(child / spec["marker"])
                        anchor = _touch(child.parent / "tool.py", "")
                        self.assertEqual(module.resolve_root(name, anchor=anchor), child)
                        self.assertEqual(module.marker_file(name, anchor=anchor), child / spec["marker"])
                        ancestor = base / "ancestor" / spec["dirname"]
                        _touch(ancestor / spec["marker"])
                        deep = _touch(ancestor.parent / "vendor" / "consumer" / "tool.py", "")
                        self.assertEqual(module.resolve_root(name, anchor=deep), ancestor)
                        self.assertEqual(module.resolve_root(name, anchor=deep.parent), ancestor)
                        os.environ[spec["env"]] = str(child)
                        with self.assertRaises(module.RootError) as error:
                            module.resolve_root(name, " ", anchor=deep)
                        self.assertIn(spec["env"], str(error.exception))
                        self.assertNotIn(str(child), str(error.exception))
                        os.environ[spec["env"]] = " \t "
                        self.assertEqual(module.resolve_root(name, anchor=deep), ancestor)
                        os.environ.pop(spec["env"], None)
                        with self.assertRaises(module.RootError) as error:
                            module.resolve_root(name, anchor=base / "alone" / "tool.py")
                        self.assertIn(spec["env"] + "= を渡す", str(error.exception))
                        self.assertIn(spec["marker"], str(error.exception))

    def test_consumer_flags_forms_stop_and_missing_values(self):
        for index, names in enumerate((["ONTO"], ["ONTO", "TaxOntOy", "OnTautoLogy"])):
            module = _load_profile(self.root / str(index), "ONTO", names)
            blank = dict.fromkeys(names)
            self.assertEqual(module.explicit_from_argv([]), blank)
            for flag, name in module.FLAGS:
                with self.subTest(flag=flag, roots=names):
                    for args, expected in (
                        ([flag, "/first"], "/first"),
                        ([flag + "=/first"], "/first"),
                        ([flag + "=/first", flag, "/second"], "/second"),
                        ([flag, "/first", flag, "/second"], "/second"),
                        ([flag + "="], ""),
                    ):
                        self.assertEqual(module.explicit_from_argv(args), {**blank, name: expected})
                    self.assertEqual(module.explicit_from_argv(["--", flag, "/ignored"]), blank)
                    self.assertEqual(module.explicit_from_argv([flag + "-extra", "/ignored"]), blank)
                    with self.assertRaises(module.RootError) as error:
                        module.explicit_from_argv([flag])
                    self.assertIn(module.ROOTS[name]["env"], str(error.exception))
            argv = [flag + "=/" + name for flag, name in module.FLAGS]
            self.assertEqual(module.explicit_from_argv(argv), {name: "/" + name for name in names})


class ConsumerResolverMutationTests(ResolverFixture):
    """Exercise the exact ONTO source under the TaxOntOy vendor profile."""

    def setUp(self):
        super().setUp()
        self.resolver = self.load_profile(["ONTO"])

    def load_path_mutant(self, old, new):
        source = Path(self.resolver.__file__).read_text(encoding="utf-8")
        self.assertEqual(source.count(old), 1, old)
        spec = importlib.util.spec_from_loader("_onto_consumer_mutant", loader=None)
        module = importlib.util.module_from_spec(spec)
        module.__file__ = self.resolver.__file__
        exec(compile(source.replace(old, new, 1), "<onto_consumer_mutant>", "exec"), module.__dict__)
        return module

    def touch(self, path, text="marker\n"):
        _touch(path, text)
        if path.name == "knowledgegraph.py" and path.parent.name == "ontolib":
            (path.parent / "__init__.py").touch()
        return path

    def forget_onto_module(self):
        sys.modules.pop(self.resolver.ONTO_MODULES[0], None)
        sys.modules.pop("ontolib", None)

    def test_swapped_explicit_and_env_is_killed(self):
        mutant = self.load_path_mutant(
            "    chosen = _explicit_text(explicit)\n"
            "    if chosen is not None:\n"
            "        if chosen == \"\":\n"
            "            raise RootError(_missing(label, env_name, marker))\n"
            "        return _require_marker(chosen, marker, env_name, label)\n"
            "    chosen = _env_text(env_name)\n",
            "    chosen = _env_text(env_name)\n"
            "    if chosen is not None:\n"
            "        if chosen == \"\":\n"
            "            raise RootError(_missing(label, env_name, marker))\n"
            "        return _require_marker(chosen, marker, env_name, label)\n"
            "    chosen = _explicit_text(explicit)\n",
        )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            explicit = root / "explicit"
            via_env = root / "env"
            self.touch(explicit / self.resolver.ONTO_MARKER, "explicit\n")
            self.touch(via_env / self.resolver.ONTO_MARKER, "env\n")
            anchor = self.touch(root / "tool.py", "")
            with patch.dict(os.environ, {self.resolver.ONTO_ENV: str(via_env)}):
                self.assertEqual(self.resolver.resolve_root("ONTO", explicit, anchor=anchor), explicit.resolve())
                self.assertEqual(mutant.resolve_root("ONTO", explicit, anchor=anchor), via_env.resolve())

    def test_blank_explicit_falling_through_is_killed(self):
        mutant = self.load_path_mutant(
            "    if not text:\n        return \"\"\n",
            "    if not text:\n        return None\n",
        )
        with tempfile.TemporaryDirectory() as tmp:
            via_env = Path(tmp) / "env"
            self.touch(via_env / self.resolver.ONTO_MARKER)
            anchor = self.touch(Path(tmp) / "tool.py", "")
            with patch.dict(os.environ, {self.resolver.ONTO_ENV: str(via_env)}):
                with self.assertRaises(self.resolver.RootError):
                    self.resolver.resolve_root("ONTO", " ", anchor=anchor)
                self.assertEqual(mutant.resolve_root("ONTO", " ", anchor=anchor), via_env.resolve())

    def test_skipping_the_marker_check_is_killed(self):
        mutant = self.load_path_mutant(
            "    if not (path / marker).is_file():\n",
            "    if False and not (path / marker).is_file():\n",
        )
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "empty"
            bad.mkdir()
            with self.assertRaises(self.resolver.RootError):
                self.resolver.resolve_root("ONTO", bad, anchor=Path(tmp))
            self.assertEqual(mutant.resolve_root("ONTO", bad, anchor=Path(tmp)), bad.resolve())

    def test_dropping_the_env_name_from_the_message_is_killed(self):
        mutant = self.load_path_mutant(
            '    return f"{label} が見つからない。{env_name}= を渡す（{marker} がある checkout）"\n',
            '    return f"{label} が見つからない。checkout を渡す（{marker}）"\n',
        )
        with tempfile.TemporaryDirectory() as tmp:
            anchor = self.touch(Path(tmp) / "tool.py", "")
            with patch.dict(os.environ):
                with self.assertRaises(self.resolver.RootError) as real:
                    self.resolver.resolve_root("ONTO", anchor=anchor)
                with self.assertRaises(mutant.RootError) as changed:
                    mutant.resolve_root("ONTO", anchor=anchor)
        self.assertIn("ONTO_ROOT=", str(real.exception))
        self.assertNotIn("ONTO_ROOT", str(changed.exception))

    def test_skipping_the_origin_check_is_killed(self):
        self.enterContext(patch.dict(sys.modules))
        mutant = self.load_path_mutant(
            "    root = Path(root).resolve()\n    problems = []\n",
            "    return Path(root).resolve()\n    problems = []\n",
        )
        with tempfile.TemporaryDirectory() as tmp:
            onto = Path(tmp) / "ONTO"
            self.touch(onto / self.resolver.ONTO_MARKER, "marker = True\n")
            saved = sys.modules.get(self.resolver.ONTO_MODULES[0])
            try:
                wrong = types.ModuleType(self.resolver.ONTO_MODULES[0])
                wrong.__file__ = str(Path(tmp) / "other" / self.resolver.ONTO_MARKER)
                sys.modules[self.resolver.ONTO_MODULES[0]] = wrong
                with self.assertRaises(self.resolver.RootError):
                    self.resolver.verify_origin(onto, self.resolver.ONTO_MODULES, self.resolver.ONTO_ENV)
                self.assertEqual(
                    mutant.verify_origin(onto, self.resolver.ONTO_MODULES, self.resolver.ONTO_ENV),
                    onto.resolve(),
                )
            finally:
                if saved is None:
                    self.forget_onto_module()
                else:
                    sys.modules[self.resolver.ONTO_MODULES[0]] = saved

    def test_not_walking_ancestors_is_killed(self):
        mutant = self.load_path_mutant(
            "    for candidate in (here, *here.parents):\n",
            "    for candidate in (here,):\n",
        )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            nested = root / "parent" / "vendor" / "TaxOntOy"
            self.touch(root / "parent" / "ONTO" / self.resolver.ONTO_MARKER)
            anchor = self.touch(nested / "tool.py", "")
            self.assertEqual(
                self.resolver.infer_checkout("ONTO", self.resolver.ONTO_MARKER, anchor),
                (root / "parent" / "ONTO").resolve(),
            )
            self.assertIsNone(mutant.infer_checkout("ONTO", self.resolver.ONTO_MARKER, anchor))

    def test_preferring_the_nested_copy_is_killed(self):
        mutant = self.load_path_mutant(
            "    found = _dir_if_marked(here.parent / dirname, marker)\n"
            "    if found is not None:\n"
            "        return found\n",
            "    found = None\n"
            "    if found is not None:\n"
            "        return found\n",
        )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            project = root / "TaxOntOy"
            self.touch(root / "ONTO" / self.resolver.ONTO_MARKER, "sibling\n")
            self.touch(project / "ONTO" / self.resolver.ONTO_MARKER, "child\n")
            anchor = self.touch(project / "tool.py", "")
            self.assertEqual(self.resolver.infer_checkout("ONTO", self.resolver.ONTO_MARKER, anchor), (root / "ONTO").resolve())
            self.assertEqual(mutant.infer_checkout("ONTO", self.resolver.ONTO_MARKER, anchor), (project / "ONTO").resolve())

    def test_invalid_env_falling_through_to_inference_is_killed(self):
        mutant = self.load_path_mutant(
            "    chosen = _env_text(env_name)\n"
            "    if chosen is not None:\n"
            "        return _require_marker(chosen, marker, env_name, label)\n",
            "    chosen = _env_text(env_name)\n"
            "    if False and chosen is not None:\n"
            "        return _require_marker(chosen, marker, env_name, label)\n",
        )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bad = root / "bad"
            bad.mkdir()
            parent = root / "workspace"
            self.touch(parent / "ONTO" / self.resolver.ONTO_MARKER)
            anchor = self.touch(parent / "TaxOntOy" / "tool.py", "")
            with patch.dict(os.environ, {self.resolver.ONTO_ENV: str(bad)}):
                with self.assertRaises(self.resolver.RootError):
                    self.resolver.resolve_root("ONTO", anchor=anchor)
                self.assertEqual(
                    mutant.resolve_root("ONTO", anchor=anchor),
                    (parent / "ONTO").resolve(),
                )

    def test_appending_onto_to_sys_path_is_killed(self):
        mutant = self.load_path_mutant(
            "    sys.path.insert(0, entry)\n",
            "    sys.path.append(entry)\n",
        )
        with tempfile.TemporaryDirectory() as tmp:
            onto = Path(tmp) / "ONTO"
            onto.mkdir()
            saved = list(sys.path)
            try:
                entry = str(onto.resolve())
                while entry in sys.path:
                    sys.path.remove(entry)
                decoy = str(Path(tmp) / "decoy")
                sys.path.insert(0, decoy)
                placed = mutant.install_root(onto)
                self.assertEqual(placed, entry)
                self.assertLess(sys.path.index(decoy), sys.path.index(entry))
                while entry in sys.path:
                    sys.path.remove(entry)
                sys.path.insert(0, decoy)
                self.assertEqual(self.resolver.install_root(onto), entry)
                self.assertEqual(sys.path[0], entry)
            finally:
                sys.path[:] = saved

    def test_overwriting_a_preset_root_env_is_killed(self):
        self.enterContext(patch.dict(sys.modules))
        mutant = self.load_path_mutant(
            '        os.environ.setdefault(spec["env"], str(root))\n',
            '        os.environ[spec["env"]] = str(root)\n',
        )
        with tempfile.TemporaryDirectory() as tmp:
            onto = Path(tmp) / "ONTO"
            self.touch(onto / self.resolver.ONTO_MARKER, "marker = True\n")
            anchor = self.touch(Path(tmp) / "app" / "tool.py", "")
            saved = sys.modules.get(self.resolver.ONTO_MODULES[0])
            saved_path = list(sys.path)
            self.forget_onto_module()
            try:
                with patch.dict(os.environ, {self.resolver.ONTO_ENV: "keep-onto"}):
                    self.resolver.bind(anchor, {"ONTO": onto})
                    self.assertEqual(os.environ[self.resolver.ONTO_ENV], "keep-onto")
                    mutant.bind(anchor, {"ONTO": onto})
                    self.assertEqual(os.environ[self.resolver.ONTO_ENV], str(onto.resolve()))
            finally:
                sys.path[:] = saved_path
                if saved is None:
                    self.forget_onto_module()
                else:
                    sys.modules[self.resolver.ONTO_MODULES[0]] = saved

    def test_skipping_module_installation_is_killed(self):
        self.enterContext(patch.dict(sys.modules))
        mutant = self.load_path_mutant(
            '        if spec["modules"]:\n',
            '        if False and spec["modules"]:\n',
        )
        with tempfile.TemporaryDirectory() as tmp:
            onto = Path(tmp) / "ONTO"
            self.touch(onto / self.resolver.ONTO_MARKER, "marker = True\n")
            anchor = self.touch(Path(tmp) / "app" / "tool.py", "")
            saved = sys.modules.get(self.resolver.ONTO_MODULES[0])
            saved_path = list(sys.path)
            saved_root = os.environ.get("ONTO_ROOT")
            try:
                wrong = types.ModuleType(self.resolver.ONTO_MODULES[0])
                wrong.__file__ = str(Path(tmp) / "other" / self.resolver.ONTO_MARKER)
                sys.modules[self.resolver.ONTO_MODULES[0]] = wrong
                with self.assertRaises(self.resolver.RootError):
                    self.resolver.bind(anchor, {"ONTO": onto}, names=("ONTO",))
                self.assertEqual(
                    mutant.bind(anchor, {"ONTO": onto}, names=("ONTO",))["ONTO"],
                    onto.resolve(),
                )
            finally:
                sys.path[:] = saved_path
                if saved is None:
                    self.forget_onto_module()
                else:
                    sys.modules[self.resolver.ONTO_MODULES[0]] = saved
                if saved_root is None:
                    os.environ.pop("ONTO_ROOT", None)
                else:
                    os.environ["ONTO_ROOT"] = saved_root

    def test_skipping_the_argument_after_equals_is_killed(self):
        mutant = self.load_path_mutant(
            "                index += 1\n"
            "                handled = True\n",
            "                index += 2\n"
            "                handled = True\n",
        )
        argv = ["--onto-root=/first", "--onto-root", "/second"]
        self.assertEqual(self.resolver.explicit_from_argv(argv), {"ONTO": "/second"})
        self.assertEqual(mutant.explicit_from_argv(argv), {"ONTO": "/first"})

    def test_equals_form_marking_itself_unhandled_is_killed(self):
        mutant = self.load_path_mutant(
            "                index += 1\n"
            "                handled = True\n",
            "                index += 1\n"
            "                handled = False\n",
        )
        argv = ["--onto-root=/first", "--onto-root", "/second"]
        self.assertEqual(self.resolver.explicit_from_argv(argv), {"ONTO": "/second"})
        self.assertEqual(mutant.explicit_from_argv(argv), {"ONTO": "/first"})

    def test_ignoring_the_equals_form_is_killed(self):
        mutant = self.load_path_mutant(
            "            if token.startswith(prefix):\n",
            "            if False and token.startswith(prefix):\n",
        )
        argv = ["--onto-root=/onto"]
        self.assertEqual(self.resolver.explicit_from_argv(argv), {"ONTO": "/onto"})
        self.assertEqual(mutant.explicit_from_argv(argv), {"ONTO": None})

    def test_skipping_tilde_expansion_is_killed(self):
        mutant = self.load_path_mutant(
            "def _require_marker(root, marker, env_name, label):\n    path = Path(root).expanduser().resolve()\n",
            "def _require_marker(root, marker, env_name, label):\n    path = Path(root).resolve()\n",
        )
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            onto = home / "ONTO"
            self.touch(onto / self.resolver.ONTO_MARKER)
            anchor = self.touch(Path(tmp) / "tool.py", "")
            with patch.dict(os.environ, {"HOME": str(home), self.resolver.ONTO_ENV: ""}):
                os.environ.pop(self.resolver.ONTO_ENV, None)
                self.assertEqual(self.resolver.resolve_root("ONTO", "~/ONTO", anchor=anchor), onto.resolve())
                with self.assertRaises(mutant.RootError):
                    mutant.resolve_root("ONTO", "~/ONTO", anchor=anchor)

if __name__ == "__main__":
    unittest.main()
