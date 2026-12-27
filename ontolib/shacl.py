"""Standards-based SHACL validation at the ONTO boundary.

Only explicitly installed optional engines implement the standard: pyshacl
(the default, in-process) or LeanRDF's ``leanrdf-shacl`` executable
(subprocess). The adapter never implements a partial home-made substitute,
and a missing engine is an explicit error, never a silent pass. OWL
reasoning and SWRL execution belong to a separate reasoning layer
(OnTautoLogy); LeanRDF's OWL/SPARQL tools are not used here, only
``leanrdf-shacl validate``.
"""
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

# Pinned LeanRDF release (Volland/rdf-lean, MIT OR Apache-2.0). The binary is
# distributed as a release tarball; ONTO does not vendor it and takes no Lake
# dependency, so the fleet Lean toolchain pin stays uncoupled. Verify a
# downloaded tarball against these SHA-256 digests (the release SHA256SUMS)
# before putting ``leanrdf-shacl`` on PATH. Linux/macOS only; no Windows
# tarball is published.
LEANRDF_VERSION = "0.15.0"
# Seconds before a hung leanrdf-shacl subprocess is stopped and reported as an
# error (exit code 2 at the CLI), never as a conformance verdict.
LEANRDF_TIMEOUT = 300
LEANRDF_TARBALL_SHA256 = {
    "leanrdf-0.15.0-linux-x86_64.tar.gz":
        "eb295afc3982c287b4137ed7e80484afde3127d6f8a5a8dff65687c82405ed8f",
    "leanrdf-0.15.0-darwin-arm64.tar.gz":
        "9d7c5d2d072bfb0ee8fcfce735752ad364635d1cb4982403bda63ad4472a09c6",
}


def check(data_graph, shapes_graph, *, inference="none", engine="pyshacl", binary=None):
    """Run SHACL Core using an explicitly installed engine; return a JSON report.

    The data graph is checked as supplied: no default OWL imports or inference.
    pyshacl (and rdflib) are opt-in dependencies, not needed for ONTO graphs.

    With ``engine="leanrdf"`` the pinned LeanRDF ``leanrdf-shacl`` executable
    is called as a subprocess. ``data_graph``/``shapes_graph`` may then be RDF
    file paths (passed through as-is, no rdflib needed), turtle ``bytes``, or
    rdflib graphs (serialized to a temporary turtle file). Inference is not
    offered on this engine. The report keeps ``{conforms, results}`` and adds
    ``engine``, ``pinned_engine_version``, ``exit_code`` and ``input_sha256``.
    LeanRDF exit 3 (input error, e.g. an unsupported or misspelled constraint
    such as ``sh:minCuont``) and exit 2 (certificate rejected) are reported as
    ``error`` findings with the engine's message preserved, not as conformance
    verdicts; the CLI maps them to exit code 2.
    """
    if inference not in {"none", "rdfs", "owlrl", "both"}:
        raise ValueError("inference must be one of none, rdfs, owlrl, both")
    if engine not in {"pyshacl", "leanrdf"}:
        raise ValueError("engine must be one of pyshacl, leanrdf")
    if engine == "leanrdf":
        if inference != "none":
            raise ValueError("leanrdf engine does not offer inference; use inference='none'")
        return _check_leanrdf(data_graph, shapes_graph, binary=binary)
    return _check_pyshacl(data_graph, shapes_graph, inference=inference)


def _check_pyshacl(data_graph, shapes_graph, *, inference):
    try:
        from pyshacl import validate
    except ModuleNotFoundError as exc:
        if exc.name != "pyshacl":
            raise
        raise RuntimeError("Install onto-shared[shacl] for standards-based SHACL validation") from exc
    from rdflib.namespace import RDF, SH

    conforms, report_graph, _ = validate(
        data_graph=data_graph,
        shacl_graph=shapes_graph,
        inference=inference,
        advanced=False,
        do_owl_imports=False,
        abort_on_first=False,
    )
    reports = set(report_graph.subjects(RDF.type, SH.ValidationReport))
    if len(reports) != 1:
        raise ValueError("SHACL engine must return one sh:ValidationReport")
    report, = reports
    marked = set(report_graph.objects(report, SH.conforms))
    if len(marked) != 1 or bool(next(iter(marked)).toPython()) != bool(conforms):
        raise ValueError("SHACL engine report contradicts sh:conforms")
    rows = []
    fields = {
        "focus": SH.focusNode,
        "path": SH.resultPath,
        "severity": SH.resultSeverity,
        "component": SH.sourceConstraintComponent,
        "value": SH.value,
        "message": SH.resultMessage,
    }
    for result in report_graph.objects(report, SH.result):
        row = {}
        for name, predicate in fields.items():
            values = sorted(str(value) for value in report_graph.objects(result, predicate))
            if values:
                row[name] = values
        rows.append(row)
    return {"conforms": bool(conforms), "engine": "pyshacl",
            "results": sorted(rows, key=lambda row: json.dumps(row, sort_keys=True))}


def _leanrdf_binary(binary):
    if binary:
        return str(binary)
    env = os.environ.get("LEANRDF_SHACL_BIN")
    if env:
        return env
    bin_dir = os.environ.get("LEANRDF_BIN")
    if bin_dir:
        candidate = Path(bin_dir) / "leanrdf-shacl"
        if candidate.is_file():
            return str(candidate)
    found = shutil.which("leanrdf-shacl")
    if found:
        return found
    raise RuntimeError(
        f"leanrdf-shacl not found (unverified, not a pass): install LeanRDF "
        f"{LEANRDF_VERSION} from Volland/rdf-lean releases, verify the tarball "
        f"against LEANRDF_TARBALL_SHA256, and put leanrdf-shacl on PATH or set "
        f"LEANRDF_SHACL_BIN / LEANRDF_BIN"
    )


def _input_bytes(value, label):
    """Return (path_or_None, bytes) for a leanrdf input."""
    if isinstance(value, (str, Path)):
        path = Path(value)
        return path, path.read_bytes()
    if isinstance(value, (bytes, bytearray)):
        return None, bytes(value)
    serialize = getattr(value, "serialize", None)
    if serialize is not None:
        text = serialize(format="turtle")
        return None, text.encode("utf-8") if isinstance(text, str) else bytes(text)
    raise TypeError(f"{label} must be an RDF file path, turtle bytes, or an rdflib graph")


def _check_leanrdf(data_graph, shapes_graph, *, binary):
    executable = _leanrdf_binary(binary)
    inputs = {}
    for label, value in (("data", data_graph), ("shapes", shapes_graph)):
        inputs[label] = _input_bytes(value, label)
    digests = {label: hashlib.sha256(content).hexdigest()
               for label, (_, content) in inputs.items()}
    with tempfile.TemporaryDirectory(prefix="onto-leanrdf-") as tmp:
        paths = {}
        for label, (path, content) in inputs.items():
            if path is None:
                path = Path(tmp) / f"{label}.ttl"
                path.write_bytes(content)
            paths[label] = path
        try:
            completed = subprocess.run(
                [executable, "validate", "--data", str(paths["data"]),
                 "--shapes", str(paths["shapes"]), "--json"],
                capture_output=True, text=True, timeout=LEANRDF_TIMEOUT,
            )
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError(
                f"leanrdf-shacl timed out after {LEANRDF_TIMEOUT} s "
                f"(unverified, not a pass)"
            ) from exc
    report = {
        "engine": "leanrdf",
        "pinned_engine_version": LEANRDF_VERSION,
        "exit_code": completed.returncode,
        "input_sha256": digests,
    }
    if completed.returncode in (2, 3):
        # No verdict: preserve the engine's naming of the offending
        # shape/property (exit 3) or the certificate rejection (exit 2).
        message = (completed.stderr or completed.stdout).strip()
        kind = "input-error" if completed.returncode == 3 else "certificate-rejected"
        return {**report, "conforms": False, "error": kind,
                "results": [{"kind": kind, "message": [message]}]}
    if completed.returncode not in (0, 1):
        raise RuntimeError(
            f"leanrdf-shacl exited {completed.returncode}: "
            f"{(completed.stderr or completed.stdout).strip()}"
        )
    try:
        payload = json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError(
            f"leanrdf-shacl --json output is not JSON (exit {completed.returncode}): "
            f"{completed.stdout.strip()[:200]}"
        ) from exc
    conforms = completed.returncode == 0
    if "conforms" in payload and bool(payload["conforms"]) != conforms:
        raise ValueError("leanrdf-shacl report contradicts its exit code")
    rows = []
    for result in payload.get("results") or []:
        row = {}
        for name in ("focus", "path", "value", "source", "component", "severity"):
            if result.get(name) is not None:
                row[name] = [str(result[name])]
        messages = result.get("messages") or result.get("message")
        if messages:
            row["message"] = [str(m) for m in messages] if isinstance(messages, list) else [str(messages)]
        rows.append(row)
    for entry in payload.get("undetermined") or []:
        row = {"kind": "undetermined"}
        for name in ("focus", "shape", "source"):
            if entry.get(name) is not None:
                row[name] = [str(entry[name])]
        rows.append(row)
    return {**report, "conforms": conforms,
            "results": sorted(rows, key=lambda row: json.dumps(row, sort_keys=True))}
