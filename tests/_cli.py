"""Load the test-only CLI runner without changing the installed package's import path."""
import importlib.util
import sys
from pathlib import Path

_path = Path(__file__).resolve().parents[1] / "vendor" / "cli_args.py"
_spec = importlib.util.spec_from_file_location("_onto_test_cli_args", _path)
cli_args = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = cli_args
try:
    _spec.loader.exec_module(cli_args)
except BaseException:
    sys.modules.pop(_spec.name, None)
    raise
run_cli = cli_args.run_cli
