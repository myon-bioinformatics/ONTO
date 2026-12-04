"""Resolution order, markers, and errors for the canonical ontolib/onto_path.py."""
import importlib.util
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

_REPO = Path(__file__).resolve().parents[1]
if str(_REPO) not in sys.path:
    sys.path.insert(0, str(_REPO))

from ontolib import onto_path


def _touch(path, text="marker\n"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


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


if __name__ == "__main__":
    unittest.main()


class ResolverProfileTests(unittest.TestCase):
    def test_exact_same_source_supports_each_consumer_profile(self):
        source = Path(onto_path.__file__).read_text(encoding="utf-8")
        import json
        for root_names, dirname in (
            (["ONTO"], "ONTO"),
            (["ONTO", "TaxOntOy"], "."),
            (["ONTO", "TaxOntOy", "OnTautoLogy"], "ONTO"),
        ):
            with self.subTest(roots=root_names), tempfile.TemporaryDirectory() as tmp:
                base = Path(tmp)
                module_path = _touch(base / "lib" / "onto_path.py", source)
                _touch(module_path.with_name("checkout-roots.json"), json.dumps({"onto_dirname": dirname, "roots": root_names}))
                spec = importlib.util.spec_from_file_location("onto_profile_test", module_path)
                module = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(module)
                self.assertEqual(list(module.ROOTS), root_names)
                expected = {"ONTO": "--onto-root", "TaxOntOy": "--taxontoy-root", "OnTautoLogy": "--otl-root"}
                self.assertEqual(module.FLAGS, tuple((expected[name], name) for name in root_names))
                self.assertEqual([module.ROOTS[name]["flag"] for name in root_names],
                                 [expected[name] for name in root_names])
                self.assertEqual(module.ONTO_DIRNAME, dirname)
                self.assertEqual(set(module.explicit_from_argv([])), set(root_names))
                self.assertEqual(module.import_roots(), tuple(name for name in root_names if name != "TaxOntOy"))
                if "OnTautoLogy" in root_names:
                    self.assertEqual(module.explicit_from_argv(["--otl-root", "fixture"])["OnTautoLogy"], "fixture")
