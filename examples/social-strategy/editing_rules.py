"""Select hypothetical editing operations from explicit observations.

Model callbacks are injected; no network, model downloads or private input storage.
"""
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

def evaluate(data, observations, conditions, *, rank=None):
    """Rank only rule-authorized candidates; never override a blocker."""
    result = select(data, observations, conditions)
    if result["status"] != "hypothesis" or rank is None:
        return result
    ids = [r["id"] for r in result["rules"]]
    proposed = rank(tuple(ids))
    if not isinstance(proposed, (list, tuple)) or len(proposed) != len(ids) or any(not isinstance(x, str) for x in proposed) or set(proposed) != set(ids):
        return {**result, "ranking_status": "invalid"}
    by_id = {r["id"]: r for r in result["rules"]}
    return {**result, "rules": [by_id[x] for x in proposed], "ranking_status": "model_proposed"}

def from_model(data, text, conditions, *, extract, rank=None):
    """Accept only vocabulary IDs; absence of evidence is not a safety verdict."""
    known = {r["feature"] for r in data["rules"]}
    observed = extract(text)
    if not isinstance(observed, (list, tuple)) or any(not isinstance(x, str) or x not in known for x in observed):
        return {"status": "unknown", "rules": [], "extraction_status": "invalid"}
    return {**evaluate(data, set(observed), conditions, rank=rank),
            "extraction_status": "model_proposed", "publication_status": "review_required"}
