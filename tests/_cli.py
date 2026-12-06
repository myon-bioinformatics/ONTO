"""Load the test-only CLI runner without changing the installed package's import path."""
import runpy
import sys
from pathlib import Path

_path = Path(__file__).resolve().parents[1] / "vendor" / "cli_args.py"
_load = getattr(sys.modules.get("_onto_test_cli_args"), "load_vendored", None) or runpy.run_path(str(_path))["load_vendored"]
cli_args = _load("_onto_test_cli_args", _path)  # vendored cli_args loads and source-checks itself (its README bootstrap)
run_cli = cli_args.run_cli
