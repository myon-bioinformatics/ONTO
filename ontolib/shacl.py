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
import importlib.metadata
import json
import os
import re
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


SHACL_NAMESPACE = "http://www.w3.org/ns/shacl#"

# Terms the default pyshacl path actually checks: the SHACL 1.0 Core
# vocabulary (W3C Recommendation, https://www.w3.org/TR/shacl/) that
# pyshacl evaluates with advanced=False. SHACL-AF terms (sh:rule,
# sh:target, sh:sparql, functions, JS) are deliberately absent because
# this adapter does not enable them, and SHACL 1.2 draft terms
# (sh:uniqueValuesFor, sh:someValue, sh:singleLine, sh:subsetOf,
# sh:ShapeClass, sh:ByTypes, sh:reifierShape, ...) are absent because
# a SHACL 1.0 validator silently ignores them, so a shapes graph using
# one would pass without the rule ever being checked. Any sh: term in
# the shapes graph outside this set is therefore reported as an
# input-error naming the term, mirroring the LeanRDF engine's exit 3,
# instead of being silently ignored (a misspelling such as
# sh:minCuont is caught by the same check). Adopting a new term means
# adding it here together with a negative fixture proving the engine
# rejects data that violates it.
PYSHACL_KNOWN_TERMS = frozenset({
    # Shapes, targets and property paths (SHACL Core sections 2-3).
    "Shape", "NodeShape", "PropertyShape", "PropertyGroup",
    "targetClass", "targetNode", "targetSubjectsOf", "targetObjectsOf",
    "deactivated", "severity", "message",
    "name", "description", "order", "group", "defaultValue",
    "path", "inversePath", "alternativePath",
    "zeroOrMorePath", "oneOrMorePath", "zeroOrOnePath",
    # Severity and node-kind instances (sections 2.1.3, 4.4.1).
    "Severity", "Violation", "Warning", "Info",
    "NodeKind", "BlankNode", "IRI", "Literal",
    "BlankNodeOrIRI", "BlankNodeOrLiteral", "IRIOrLiteral",
    # Constraint parameters (section 4).
    "class", "datatype", "nodeKind",
    "minCount", "maxCount",
    "minExclusive", "minInclusive", "maxExclusive", "maxInclusive",
    "minLength", "maxLength", "pattern", "flags",
    "languageIn", "uniqueLang",
    "equals", "disjoint", "lessThan", "lessThanOrEquals",
    "not", "and", "or", "xone", "node", "property",
    "qualifiedValueShape", "qualifiedMinCount", "qualifiedMaxCount",
    "qualifiedValueShapesDisjoint",
    "closed", "ignoredProperties", "hasValue", "in",
})


def _pyshacl_version():
    """Measured installed pyshacl version (not a pin; pyproject sets a floor)."""
    try:
        return importlib.metadata.version("pyshacl")
    except importlib.metadata.PackageNotFoundError:
        return "unknown"


def _unknown_shacl_terms(shapes_graph):
    """Sorted sh: terms in the shapes graph outside PYSHACL_KNOWN_TERMS."""
    graph = _parsed_graph(shapes_graph)
    unknown = set()
    for triple in graph:
        for term in triple:
            text = str(term)
            if text.startswith(SHACL_NAMESPACE):
                name = text[len(SHACL_NAMESPACE):]
                if name not in PYSHACL_KNOWN_TERMS:
                    unknown.add(name)
    return sorted(unknown)


# Constraint parameters whose value must be a non-negative integer literal
# (SHACL Core sections 4.2 and 4.4). A value outside that shape is read but
# cannot be executed as written, so it is reported as skipped, not passed.
_COUNT_TERMS = ("minCount", "maxCount", "minLength", "maxLength",
                "qualifiedMinCount", "qualifiedMaxCount")


def _parsed_graph(graph):
    if isinstance(graph, (str, Path, bytes, bytearray)):
        from rdflib import Graph

        parsed = Graph()
        if isinstance(graph, (bytes, bytearray)):
            parsed.parse(data=bytes(graph), format="turtle")
        else:
            parsed.parse(str(graph))
        return parsed
    return graph


def _skipped_constraints(shapes_graph):
    """Constraints read but not executable as written, as skipped rows.

    A broken ``sh:pattern`` regular expression and a count/length value
    that is not a non-negative integer literal cannot be evaluated, so
    they are listed here instead of being silently passed; any skipped
    row makes the report's ``conforms`` null (no verdict). This is
    distinct from input-error, which refuses terms the engine does not
    check at all. Patterns using XPath-only constructs Python's ``re``
    cannot judge (``\\p{...}`` classes, character-class subtraction)
    are left to the engine rather than guessed at.
    """
    graph = _parsed_graph(shapes_graph)
    rows = []
    for shape, predicate, obj in graph:
        name = str(predicate)[len(SHACL_NAMESPACE):] \
            if str(predicate).startswith(SHACL_NAMESPACE) else None
        if name == "pattern":
            pattern = str(obj)
            if "\\p{" in pattern or "\\P{" in pattern or "-[" in pattern:
                continue
            from rdflib import URIRef

            flags = "".join(str(value) for value in
                            graph.objects(shape, URIRef(SHACL_NAMESPACE + "flags")))
            re_flags = 0
            for flag, bit in (("i", re.IGNORECASE), ("m", re.MULTILINE),
                              ("s", re.DOTALL), ("x", re.VERBOSE)):
                if flag in flags:
                    re_flags |= bit
            try:
                re.compile(pattern, re_flags)
            except re.error as exc:
                rows.append({
                    "kind": "skipped",
                    "component": [SHACL_NAMESPACE + "pattern"],
                    "shape": [str(shape)],
                    "message": [f"sh:pattern {pattern!r} is not a regular "
                                f"expression this engine reads ({exc}); "
                                f"it was not evaluated"],
                })
        elif name in _COUNT_TERMS:
            value = obj.toPython() if hasattr(obj, "toPython") else obj
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                rows.append({
                    "kind": "skipped",
                    "component": [SHACL_NAMESPACE + name],
                    "shape": [str(shape)],
                    "message": [f"sh:{name} value {obj!r} is not a "
                                f"non-negative integer literal; "
                                f"it was not evaluated"],
                })
    return sorted(rows, key=lambda row: json.dumps(row, sort_keys=True))


def check(data_graph, shapes_graph, *, inference="none", engine="pyshacl", binary=None):
    """Run SHACL Core using an explicitly installed engine; return a JSON report.

    The data graph is checked as supplied: no default OWL imports or inference.
    pyshacl (and rdflib) are opt-in dependencies, not needed for ONTO graphs.
    On the pyshacl path the shapes graph is first scanned against
    ``PYSHACL_KNOWN_TERMS``: an sh: term outside the SHACL 1.0 Core set
    pyshacl actually checks (a SHACL 1.2 draft term, a SHACL-AF term, or
    a misspelling) is an ``input-error`` naming the term, never a silent
    pass, and the report records the measured ``engine_version``.
    Constraints read but not executable as written (a broken
    ``sh:pattern``, a count/length value that is not a non-negative
    integer literal, or a LeanRDF ``undetermined`` entry) are listed in
    the report's ``skipped`` array and make ``conforms`` null: no
    verdict, never a pass. The CLI maps that to exit code 2, distinct
    from a violation (1) and from input-error.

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

    engine_version = _pyshacl_version()
    unknown = _unknown_shacl_terms(shapes_graph)
    if unknown:
        # No verdict: the engine would ignore these terms, so a conforms
        # result would not cover the rules they were meant to express.
        return {
            "conforms": False,
            "engine": "pyshacl",
            "engine_version": engine_version,
            "error": "input-error",
            "results": [
                {"kind": "input-error",
                 "message": [f"shapes graph uses <{SHACL_NAMESPACE}{name}>, "
                             f"which the pyshacl path does not check; "
                             f"it is refused, not ignored"]}
                for name in unknown
            ],
            "skipped": [],
        }
    skipped = _skipped_constraints(shapes_graph)
    try:
        conforms, report_graph, _ = validate(
            data_graph=data_graph,
            shacl_graph=shapes_graph,
            inference=inference,
            advanced=False,
            do_owl_imports=False,
            abort_on_first=False,
        )
    except Exception:
        if not skipped:
            raise
        # The engine could not run over a constraint already named as
        # skipped; that is no verdict, never a pass or a crash verdict.
        return {"conforms": None, "engine": "pyshacl",
                "engine_version": engine_version,
                "results": [], "skipped": skipped}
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
    return {"conforms": None if skipped else bool(conforms),
            "engine": "pyshacl",
            "engine_version": engine_version,
            "results": sorted(rows, key=lambda row: json.dumps(row, sort_keys=True)),
            "skipped": skipped}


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
                "results": [{"kind": kind, "message": [message]}],
                "skipped": []}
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
    skipped = []
    for entry in payload.get("undetermined") or []:
        row = {"kind": "skipped"}
        for name in ("focus", "shape", "source"):
            if entry.get(name) is not None:
                row[name] = [str(entry[name])]
        row["message"] = ["the engine left this constraint undetermined; "
                          "it was not evaluated"]
        skipped.append(row)
    return {**report, "conforms": None if skipped else conforms,
            "results": sorted(rows, key=lambda row: json.dumps(row, sort_keys=True)),
            "skipped": sorted(skipped,
                               key=lambda row: json.dumps(row, sort_keys=True))}
