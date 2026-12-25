"""Select hypothetical editing operations from explicit observations."""
from pathlib import Path
import runpy

ROOT = Path(__file__).resolve().parents[2]
# 📜 Ironmate's TOON reader as vendored beside onto.py (vendor.lock.json), loaded through the vendored cli_args
TOON = runpy.run_path(str(ROOT / "vendor/cli_args.py"))["load_vendored"](
    "onto_ironmate_json_structure", ROOT / "vendor/ironmate/ironlib/json_structure.py")

def select(data, features, conditions):
    if data.get("synthetic") is not True or data.get("evaluation_status") != "unverified":
        raise ValueError("Expected synthetic, unverified rules")
    matches = [r for r in data["rules"] if r["feature"] in features and r["condition"] in conditions]
    blockers = [r for r in matches if r["criterion"] in {"privacy", "accuracy"}]
    if blockers:
        return {"status": "blocked", "rules": blockers}
    return {"status": "hypothesis" if matches else "unknown", "rules": matches}

def load():
    return TOON.parse_toon(Path(__file__).with_name("editing-rules.toon").read_text(encoding="utf-8"))
