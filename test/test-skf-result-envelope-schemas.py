#!/usr/bin/env python3
"""Every headless result-envelope schema is one the shared emitter can serve.

skf-emit-result-envelope.py builds a workflow's SKF_<NAME>_RESULT_JSON line
from the schema under skills/bmod-skf/scripts/schemas/ whose emitter settings
(the `const` of its `$defs` entry `skf-envelope`) name the workflow. A
workflow adopts the emitter by adding that schema, so these checks run on
every *-result-envelope.v<N>.json there, today's and the ones later
workflows add:

- the schema is valid Draft 2020-12 and uses only standard keywords, so a
  strict validator (Ajv's default mode) compiles the installed file; it
  uses only the keywords the emitter's built-in validator enforces (the
  rest are annotations, and `$defs`, which holds only the settings); and
  the settings are complete and agree with the schema: the prefix opens the
  title, the wrapper is the one required object, the halt status is a
  status, and every halt_reason has an exit code the schema allows;
- the emitter's halt envelope, for every halt_reason the schema lists (one
  halt when it lists none), validates against the schema under jsonschema,
  an independent validator, and carries the exit code the settings map.

Across the workflows (#593):

- every workflow but the forger has its schema, so each one's halts go
  through the emitter;
- every halt_reason a workflow's step files and contracts name is one its
  schema lists, every one its schema lists is named there, and an
  exit-code table row that names a halt_reason carries the code the schema
  maps it to; the emitter then emits each of them (above), audit's
  `no-baseline` included;
- docs/_internal/STABILITY.md names every envelope schema, and the
  workflow it belongs to, as covered surface.
"""

from __future__ import annotations

import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "skills"
SCHEMA_DIR = SRC / "bmod-skf" / "scripts" / "schemas"
SCRIPT_PATH = SRC / "bmod-skf" / "scripts" / "skf-emit-result-envelope.py"

spec = importlib.util.spec_from_file_location("skf_emit_result_envelope_schemas", SCRIPT_PATH)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

ENVELOPE_SCHEMAS = sorted(SCHEMA_DIR.glob("*-result-envelope.v*.json"))
IDS = [p.name for p in ENVELOPE_SCHEMAS]


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _meta(schema: dict) -> dict:
    """The schema's emitter settings, which every envelope schema must carry."""
    meta = mod._meta_of(schema)
    assert meta is not None, f"{schema.get('title')}: no $defs.{mod.META_KEY}.const object"
    return meta


def _inner(schema: dict) -> dict:
    wrapper = _meta(schema).get("wrapper")
    return schema["properties"][wrapper] if wrapper else schema


def _halt_reasons(schema: dict) -> list:
    prop = _inner(schema).get("properties", {}).get("halt_reason")
    if not prop:
        return [None]
    return [r for r in prop.get("enum", []) if r is not None]


# Every workflow under src/: the forger is an agent, with no headless contract.
WORKFLOWS = sorted(d.name for d in SRC.iterdir()
                   if d.is_dir() and d.name.startswith("skf-") and d.name != "skf-forger")
STABILITY = ROOT / "docs" / "_internal" / "STABILITY.md"


def test_the_known_envelope_schemas_are_found():
    names = {p.name for p in ENVELOPE_SCHEMAS}
    assert {"skf-setup-result-envelope.v1.json", "skf-brief-result-envelope.v1.json",
            "skf-update-result-envelope.v1.json"} <= names


def test_every_workflow_has_an_envelope_schema():
    claimed = {_meta(_load(p))["workflow"] for p in ENVELOPE_SCHEMAS}
    assert len(WORKFLOWS) == 15, WORKFLOWS
    assert claimed == set(WORKFLOWS), sorted(set(WORKFLOWS) ^ claimed)


@pytest.mark.parametrize("path", ENVELOPE_SCHEMAS, ids=IDS)
def test_schema_is_valid_draft_2020_12(path):
    schema = _load(path)
    assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
    Draft202012Validator.check_schema(schema)


def _schema_nodes(node, where="$"):
    """Yield (pointer, subschema) for every subschema, skipping property names
    and the values of `const`, `enum` and `default`, which are data."""
    yield where, node
    for key in ("properties", "$defs"):
        for name, child in (node.get(key) or {}).items():
            yield from _schema_nodes(child, f"{where}.{key}.{name}")
    for key in ("items", "additionalProperties"):
        if isinstance(node.get(key), dict):
            yield from _schema_nodes(node[key], f"{where}.{key}")
    for key in ("oneOf", "anyOf"):
        for i, child in enumerate(node.get(key) or []):
            yield from _schema_nodes(child, f"{where}.{key}[{i}]")


# The keywords of the Draft 2020-12 vocabularies: core, applicator,
# unevaluated, validation, meta-data, format-annotation and content. Ajv's
# default strict mode refuses to compile a schema that uses any other
# keyword, so a pipeline that checks envelopes against the installed schema
# files would fail on the first unknown one.
DRAFT_2020_12_KEYWORDS = frozenset({
    "$schema", "$id", "$ref", "$anchor", "$dynamicRef", "$dynamicAnchor", "$vocabulary", "$comment",
    "$defs",
    "prefixItems", "items", "contains", "additionalProperties", "properties", "patternProperties",
    "dependentSchemas", "propertyNames", "if", "then", "else", "allOf", "anyOf", "oneOf", "not",
    "unevaluatedItems", "unevaluatedProperties",
    "type", "const", "enum", "multipleOf", "maximum", "exclusiveMaximum", "minimum", "exclusiveMinimum",
    "maxLength", "minLength", "pattern", "maxItems", "minItems", "uniqueItems", "maxContains",
    "minContains", "maxProperties", "minProperties", "required", "dependentRequired",
    "title", "description", "default", "deprecated", "readOnly", "writeOnly", "examples",
    "format",
    "contentEncoding", "contentMediaType", "contentSchema",
})


@pytest.mark.parametrize("path", ENVELOPE_SCHEMAS, ids=IDS)
def test_schema_uses_only_standard_keywords(path):
    for where, node in _schema_nodes(_load(path)):
        unknown = set(node) - DRAFT_2020_12_KEYWORDS
        assert not unknown, f"{path.name} {where}: {sorted(unknown)} is not a Draft 2020-12 keyword"


def test_the_emitter_skips_only_standard_keywords():
    """What the built-in validator enforces or skips stays inside the standard set."""
    assert mod.VALIDATOR_KEYWORDS | mod.ANNOTATION_KEYWORDS <= DRAFT_2020_12_KEYWORDS


@pytest.mark.parametrize("path", ENVELOPE_SCHEMAS, ids=IDS)
def test_schema_uses_only_keywords_the_emitter_enforces(path):
    known = mod.VALIDATOR_KEYWORDS | mod.ANNOTATION_KEYWORDS
    for where, node in _schema_nodes(_load(path)):
        unknown = set(node) - known
        assert not unknown, f"{path.name} {where}: the emitter does not enforce {sorted(unknown)}"
        if isinstance(node.get("additionalProperties"), dict):
            pytest.fail(f"{path.name} {where}: additionalProperties must be true or false")


@pytest.mark.parametrize("path", ENVELOPE_SCHEMAS, ids=IDS)
def test_defs_hold_only_the_emitter_settings(path):
    """`$defs` is skipped by the built-in validator, so it may hold nothing a
    field could use: only the settings entry, a `const` with a description."""
    schema = _load(path)
    assert set(schema["$defs"]) == {mod.META_KEY}
    assert set(schema["$defs"][mod.META_KEY]) <= {"const", "description"}
    for where, node in _schema_nodes(schema):
        if where != "$":
            assert "$defs" not in node, f"{path.name} {where}: $defs belongs at the top level only"


@pytest.mark.parametrize("path", ENVELOPE_SCHEMAS, ids=IDS)
def test_envelope_block_agrees_with_the_schema(path):
    schema = _load(path)
    meta = _meta(schema)
    assert set(meta) <= set(mod.META_FIELDS), set(meta) - set(mod.META_FIELDS)
    assert (SRC / meta["workflow"] / "SKILL.md").is_file(), meta["workflow"]
    assert re.fullmatch(r"SKF_[A-Z_]+_RESULT_JSON", meta["prefix"]), meta["prefix"]
    assert schema["title"].startswith(f"{meta['prefix']} envelope"), schema["title"]
    wrapper = meta.get("wrapper")
    if wrapper is not None:
        assert schema["required"] == [wrapper]
        assert schema["properties"][wrapper]["type"] == "object"
    props = _inner(schema)["properties"]
    assert meta["halt_status"] in props["status"]["enum"]
    codes = meta.get("exit_codes")
    if codes is not None:
        assert set(codes) == set(_halt_reasons(schema)), "every halt_reason needs an exit code"
        allowed = props["exit_code"].get("enum")
        for reason, code in codes.items():
            assert isinstance(code, int) and not isinstance(code, bool), reason
            assert allowed is None or code in allowed, (reason, code)
        if "success_exit_code" in meta:
            assert allowed is None or meta["success_exit_code"] in allowed
    # A finish of its own: a status the envelope allows, neither the halt status nor success, with the one
    # halt_reason it carries, which exit_codes maps (skf-campaign's completed-with-failures, skills-failed, 14).
    finishes = meta.get("finish_halt_reasons") or {}
    assert len(set(finishes.values())) == len(finishes), finishes
    for status, reason in finishes.items():
        assert status in props["status"]["enum"] and status not in (meta["halt_status"], "success"), status
        assert reason in (codes or {}) and reason in _halt_reasons(schema), (status, reason)
    result_file = meta.get("result_file")
    assert result_file is None or re.fullmatch(r"[a-z][a-z-]*-result", result_file), result_file
    # #1134: each halt default names an envelope field and gives it a value the field accepts.
    for key, value in (meta.get("halt_defaults") or {}).items():
        assert key in props, key
        assert mod._validate_against_schema(value, props[key]) == [], (key, value)


def test_no_two_schemas_claim_one_workflow_at_one_version():
    seen = {}
    for path in ENVELOPE_SCHEMAS:
        stem, version = mod._schema_version(path)
        key = (_meta(_load(path))["workflow"], version)
        assert key not in seen, f"{path.name} and {seen[key]} both claim {key}"
        seen[key] = path.name


@pytest.mark.parametrize("path", ENVELOPE_SCHEMAS, ids=IDS)
def test_the_emitter_resolves_the_workflow_to_its_schema(path):
    schema = _load(path)
    workflow = _meta(schema)["workflow"]
    stem, version = mod._schema_version(path)
    newest = max(mod._schema_version(p)[1] for p in ENVELOPE_SCHEMAS
                 if _meta(_load(p))["workflow"] == workflow)
    if version == newest:
        for name in (workflow, stem):
            found, found_path = mod.load_workflow_schema(name)
            assert found_path == path and found == schema, name


def _synthetic(prop: dict):
    """A value the property accepts, for a required field a halt must supply."""
    if "enum" in prop:
        return next(v for v in prop["enum"] if v is not None)
    kind = prop.get("type")
    kind = kind[0] if isinstance(kind, list) else kind
    return {"string": "x", "integer": 1, "number": 1, "boolean": True, "array": [], "object": {}}[kind]


def _halt_payload(schema: dict, halt_reason) -> dict:
    meta = _meta(schema)
    payload = {"phase": "test:halt", "reason": "the step halted", "path": "/p/x"}
    if halt_reason is not None:
        payload["halt_reason"] = halt_reason
        payload["exit_code"] = meta["exit_codes"][halt_reason]
    inner = _inner(schema)
    for key in inner.get("required", []):
        prop = inner["properties"][key]
        if key in mod.HALT_KEYS or key in ("status", "error", "headless_decisions", "warnings"):
            continue
        if mod._placeholder(prop, halt=True) is mod._MISSING:
            payload[key] = _synthetic(prop)
    return payload


def _finish_reasons(schema: dict) -> set:
    """The halt_reasons a finish of its own carries (finish_halt_reasons): no halt ever takes them."""
    return set((_meta(schema).get("finish_halt_reasons") or {}).values())


HALTS = [(path, reason) for path in ENVELOPE_SCHEMAS for reason in _halt_reasons(_load(path))
         if reason not in _finish_reasons(_load(path))]
FINISHES = [(path, reason) for path in ENVELOPE_SCHEMAS for reason in sorted(_finish_reasons(_load(path)))]


@pytest.mark.parametrize("path,halt_reason", HALTS,
                         ids=[f"{p.name}:{r}" for p, r in HALTS])
def test_every_halt_reason_emits_a_schema_valid_envelope(path, halt_reason):
    schema = _load(path)
    meta = _meta(schema)
    proc = subprocess.run(
        [sys.executable, str(SCRIPT_PATH), "emit-halt", "--workflow", meta["workflow"]],
        input=json.dumps(_halt_payload(schema, halt_reason)),
        capture_output=True, text=True, encoding="utf-8", timeout=20,
    )
    assert proc.returncode == 0, proc.stderr
    [line] = proc.stdout.splitlines()
    prefix = f"{meta['prefix']}: "
    assert line.startswith(prefix)
    envelope = json.loads(line[len(prefix):])
    errors = sorted(Draft202012Validator(schema).iter_errors(envelope), key=str)
    assert not errors, [e.message for e in errors]
    inner = envelope[meta["wrapper"]] if meta.get("wrapper") else envelope
    assert inner["status"] == meta["halt_status"]
    if halt_reason is not None:
        assert inner["halt_reason"] == halt_reason
        assert inner["exit_code"] == meta["exit_codes"][halt_reason]


@pytest.mark.parametrize("path,halt_reason", FINISHES, ids=[f"{p.name}:{r}" for p, r in FINISHES])
def test_a_finish_s_halt_reason_is_no_halt(path, halt_reason):
    """skf-campaign's skills-failed comes only on its completed-with-failures line, never on a halt's."""
    schema = _load(path)
    proc = subprocess.run(
        [sys.executable, str(SCRIPT_PATH), "emit-halt", "--workflow", _meta(schema)["workflow"]],
        input=json.dumps(_halt_payload(schema, halt_reason)),
        capture_output=True, text=True, encoding="utf-8", timeout=20,
    )
    assert proc.returncode != 0 and f"halt_reason {halt_reason!r} comes only with status" in proc.stderr, \
        proc.stdout + proc.stderr


def test_setup_prefix_matches_the_emitter_constant():
    meta = _meta(_load(SCHEMA_DIR / "skf-setup-result-envelope.v1.json"))
    assert f"{meta['prefix']}: " == mod.ENVELOPE_PREFIX


# ---------------------------------------------------------------------------
# security_result: the security scan's outcome, beside its finding count (#902)
# ---------------------------------------------------------------------------

# Each schema that carries the field, and the object that holds it: the line's summary, the wrapper or the top level.
SECURITY_RESULT = [("skf-quick-skill-result-envelope.v1.json", ("summary",)),
                   ("skf-create-skill-result-envelope.v1.json", ("summary",)),
                   ("skf-update-result-envelope.v1.json", ("skf_update",)),
                   ("skf-stack-result-envelope.v1.json", ())]


@pytest.mark.parametrize("name,where", SECURITY_RESULT, ids=[name for name, _ in SECURITY_RESULT])
def test_security_result_is_the_scan_outcome(name, where):
    """#902: an optional `pass`, `warn` or `skipped`, so a pipeline tells a scan that could not run from one that
    ran; a halt carries none, and `pass` is a scan that read every file and found nothing (#892). Since 14.0 SKF's
    built-in checks, which need no account or token, set it: no Snyk or token wording is left."""
    schema = _load(SCHEMA_DIR / name)
    holder = schema
    for key in where:
        holder = holder["properties"][key]
    prop = holder["properties"]["security_result"]
    assert prop["type"] == "string" and prop["enum"] == ["pass", "warn", "skipped"]
    # optional everywhere: no required list of the schema names it, so a v1 consumer and a halt line stay valid
    for pointer, node in _schema_nodes(schema):
        assert "security_result" not in node.get("required", []), pointer
    for value in ("pass", "warn", "skipped"):
        assert mod._validate_against_schema(value, prop) == [], value
    for value in ("passed", "SKIP", None):
        assert mod._validate_against_schema(value, prop), value
    assert ("'pass': SKF's built-in security checks, which skf-security-scan.py runs with no account or token, read "
            "every file of the package, less the image, font, audio and video files they count without reading, "
            "and found nothing.") in prop["description"]
    # #1375: a pass can include a text file read only in part, its bad bytes replaced; the note names it
    assert ("A pass can include a text file whose bytes do not decode, which the checks read only in part (its bad "
            "bytes replaced): the scan's note names it.") in prop["description"]
    assert "(a file they could not read is one)" in prop["description"]
    assert "ran out of time before any finding" in prop["description"]
    for gone in ("skill-check", "Snyk", "SNYK_TOKEN", "uvx", "rejected token"):
        assert gone not in prop["description"], gone
    # no scan step runs at a halt: the halt line validates and leaves the field out
    meta = _meta(schema)
    proc = subprocess.run(
        [sys.executable, str(SCRIPT_PATH), "emit-halt", "--workflow", meta["workflow"]],
        input=json.dumps(_halt_payload(schema, _halt_reasons(schema)[0])),
        capture_output=True, text=True, encoding="utf-8", timeout=20,
    )
    assert proc.returncode == 0, proc.stderr
    envelope = json.loads(proc.stdout.strip().split(": ", 1)[1])
    assert not list(Draft202012Validator(schema).iter_errors(envelope))
    halted = envelope
    for key in where:
        halted = halted.get(key, {})
    assert "security_result" not in halted


# ---------------------------------------------------------------------------
# Every halt_reason a workflow names, against its schema (#593)
# ---------------------------------------------------------------------------


def _newest_schema(workflow: str) -> dict:
    paths = [p for p in ENVELOPE_SCHEMAS if _meta(_load(p))["workflow"] == workflow]
    return _load(max(paths, key=lambda p: mod._schema_version(p)[1]))


def _workflow_markdown(workflow: str) -> list[Path]:
    skill = SRC / workflow
    return [skill / "SKILL.md", *sorted((skill / "references").rglob("*.md"))]


def _token(reason: str) -> re.Pattern:
    return re.compile(rf"(?<![\w-]){re.escape(reason)}(?![\w-])")


# A halt_reason a payload or a HALT names outright. The other mentions (a
# script's own halt_reason that a step maps to another, a class name in an
# exit-code table) are not a value the emitter receives.
EXPLICIT_REASON_RES = (
    re.compile(r'`halt_reason: "([a-z][a-z0-9-]*)"`'),
    re.compile(r'"halt_reason": "([a-z][a-z0-9-]*)"'),
    re.compile(r"--halt-reason ([a-z][a-z0-9-]*)\b"),
)
CODED = [w for w in WORKFLOWS if _meta(_newest_schema(w)).get("exit_codes")]


def _explicit_reasons(workflow: str) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    for path in _workflow_markdown(workflow):
        text = path.read_text(encoding="utf-8")
        for pattern in EXPLICIT_REASON_RES:
            for reason in pattern.findall(text):
                found.setdefault(reason, []).append(path.relative_to(SRC).as_posix())
    return found


@pytest.mark.parametrize("workflow", CODED)
def test_every_halt_reason_a_workflow_names_is_in_its_schema(workflow):
    """The emitter refuses a halt_reason its schema does not list, so a halt
    that names one would print no envelope."""
    reasons = set(_meta(_newest_schema(workflow))["exit_codes"])
    unknown = {r: sorted(set(w)) for r, w in _explicit_reasons(workflow).items() if r not in reasons}
    assert not unknown, f"{workflow}: halt_reason values its schema does not list: {unknown}"


@pytest.mark.parametrize("workflow", CODED)
def test_every_schema_halt_reason_is_named_by_the_workflow(workflow):
    """A halt_reason no step or contract names is one no run can raise."""
    text = "\n".join(p.read_text(encoding="utf-8") for p in _workflow_markdown(workflow))
    unnamed = [r for r in _meta(_newest_schema(workflow))["exit_codes"] if not _token(r).search(text)]
    assert not unnamed, f"{workflow}: schema halt_reason values no step names: {unnamed}"


def _exit_code_rows(workflow: str):
    """(file, code, row text) for each row of the workflow's exit-code tables."""
    for path in _workflow_markdown(workflow):
        lines = path.read_text(encoding="utf-8").splitlines()
        for i, line in enumerate(lines):
            if not re.match(r"^\|\s*Code\s*\|\s*Meaning\b", line):
                continue
            for row in lines[i + 2:]:
                if not row.startswith("|"):
                    break
                cells = [c.strip() for c in row.strip().strip("|").split("|")]
                if cells[0].isdigit():
                    yield path.relative_to(SRC).as_posix(), int(cells[0]), " | ".join(cells[1:])


@pytest.mark.parametrize("workflow", CODED)
def test_exit_code_tables_map_each_halt_reason_as_the_schema_does(workflow):
    codes = _meta(_newest_schema(workflow))["exit_codes"]
    rows = list(_exit_code_rows(workflow))
    # "every `halt_reason` below but `hard-gate-blocked`" names a reason the row excludes.
    wrong = [f"{where}: exit {code} names `{reason}`, which the schema maps to {codes[reason]}"
             for where, code, text in rows
             if not where.endswith("step-shape-detect.md")
             for reason in codes
             if _token(reason).search(text) and f"but `{reason}`" not in text and codes[reason] != code]
    assert not wrong, "\n".join(wrong)


def test_audit_no_baseline_is_a_documented_exit_3_halt():
    """A skill with no provenance map halts with `no-baseline` (exit 3); the
    exit-code table, the step that raises it and the schema agree."""
    codes = _meta(_newest_schema("skf-audit-skill"))["exit_codes"]
    assert codes["no-baseline"] == 3
    table = [text for _, code, text in _exit_code_rows("skf-audit-skill") if code == 3]
    assert len(table) == 1 and "`no-baseline`" in table[0], table
    init = (SRC / "skf-audit-skill" / "references" / "init.md").read_text(encoding="utf-8")
    assert 'HALT with **exit 3**, `halt_reason: "no-baseline"`, phase `init:provenance`' in init
    assert ("skf-audit-result-envelope.v1.json", "no-baseline") in HALTS_BY_NAME


HALTS_BY_NAME = {(path.name, reason) for path, reason in HALTS}


# The schemas whose result_path description names the failed-write case (#909).
RESULT_PATH_WRITE_CASE = {
    "skf-analyze-result-envelope.v1.json", "skf-audit-result-envelope.v1.json",
    "skf-drop-skill-result-envelope.v1.json", "skf-export-result-envelope.v1.json",
    "skf-refine-architecture-result-envelope.v1.json", "skf-stack-result-envelope.v1.json",
    "skf-test-result-envelope.v1.json", "skf-verify-stack-result-envelope.v1.json",
}


def test_result_path_says_which_failed_write_nulls_it():
    """#909: the emitter nulls result_path only when the per-run record could not be written, and a -latest
    copy that could not be written leaves it set, so no schema says any failed write nulls it."""
    descriptions = {p.name: prop.get("description", "") for p in ENVELOPE_SCHEMAS
                    if (prop := _load(p)["properties"].get("result_path"))}
    assert set(descriptions) >= RESULT_PATH_WRITE_CASE, sorted(RESULT_PATH_WRITE_CASE - set(descriptions))
    for name, text in descriptions.items():
        assert "when the write failed" not in text, name
    for name in sorted(RESULT_PATH_WRITE_CASE):
        assert ("when the per-run record could not be written (a result_file_write_failed warning says why); "
                "a -latest copy that could not be written leaves it set, and a result_file_write_failed warning "
                "names the copy") in descriptions[name], name
        # The emitter writes nothing into a --result-dir that names no folder, and adds no warning for it.
        assert ("when --result-dir names no folder (nothing is written, and no warning is added), and when the "
                "per-run record could not be written") in descriptions[name], name


def test_quick_skill_names_its_batch_level_lines_and_a_null_run_id():
    """A --batch run also prints halt lines of its own (batch-mode.md: the on-activation refusal, the batch-mode
    halts), and the emitter stamps run_id only from --run-dir, which On Activation's run-folder halt and batch
    mode's write-failure halts do not pass."""
    schema = _load(SCHEMA_DIR / "skf-quick-skill-result-envelope.v1.json")
    top = schema["description"]
    assert "A --batch run prints one per target, and a batch-level halt line of its own" in top
    assert "phase on-activation when a single-target flag came with --batch" in top
    assert "phase batch-mode when the batch cannot start or stops because next, a second record or summarize" in top
    run_id = schema["properties"]["run_id"]["description"]
    assert ("Null on a line emitted without --run-dir (On Activation's run-folder halt, batch mode's write-failure "
            "halts).") in run_id


def test_update_skill_names_the_result_file_warning_it_can_carry():
    """skf-update-skill's line carries result_file_write_failed (report.md records it itself), never
    result_dir_ignored, which the emitter adds only for a workflow with no result file stem."""
    schema = _load(SCHEMA_DIR / "skf-update-result-envelope.v1.json")
    assert _meta(schema)["result_file"]
    warnings = schema["properties"]["skf_update"]["properties"]["warnings"]["description"]
    assert ("result_file_write_failed (a result file not written, or a version forge folder not created), etc. "
            "Empty when none.") in warnings
    assert "result_dir_ignored" not in warnings


def test_update_skill_lists_the_upstream_license_codes_spelled_one_way():
    """The license helper writes `upstream-license: ` warnings, and Create and Update keep a helper that could not
    read the package or the source as `upstream-license-not-shipped: `: one spelling, which the Update envelope's
    warnings description lists."""
    refs = {
        "create": SRC / "skf-create-skill" / "references" / "generate-artifacts.md",
        "update": SRC / "skf-update-skill" / "references" / "write-metadata.md",
    }
    for name, path in refs.items():
        text = path.read_text(encoding="utf-8")
        assert "upstream-license-not-shipped: {the message" in text, name
        assert "upstream license not shipped" not in text, name
    schema = _load(SCHEMA_DIR / "skf-update-result-envelope.v1.json")
    warnings = schema["properties"]["skf_update"]["properties"]["warnings"]["description"]
    assert "upstream-license: entries (write-metadata.md §3b: the license helper's own warnings" in warnings
    assert "upstream-license-not-shipped: entries (write-metadata.md §3b: the helper could not read" in warnings


def test_test_skill_indeterminate_surface_gives_the_contract_causes():
    """The schema's indeterminate-surface causes are the invocation contract's row word for word (the row puts the
    flag and the brief key in backticks). select() keeps the export surface when no command was found (the static reader
    runs only on a local source), even on a run that asked for the command surface, and coverage-check.md halts a docs-only skill that documents
    nothing the same way."""
    halt = _load(SCHEMA_DIR / "skf-test-result-envelope.v1.json")["properties"]["halt_reason"]["description"]
    [causes] = re.findall(r"indeterminate-surface \((.*?): no score can be attached\)", halt)
    contract = (SRC / "skf-test-skill" / "references" / "invocation-contract.md").read_text(encoding="utf-8")
    [row] = [line for line in contract.splitlines() if line.startswith("| `indeterminate-surface` |")]
    assert row.replace("`", "") == f"| indeterminate-surface | coverage-check.md §2b: {causes}, so no score can be attached |"
    for cause in (
        "zero exports where no command was found (the static reader runs only on a local source), even on a run that "
        "asked for the command surface",
        "zero exports where the static reader finds commands only in a dispatch switch and the run did not ask for the command surface",
        "zero exports on a run that asked for the export surface with --surface=export or scope.coverage_surface: "
        "export in the brief",
        "an empty stack surface",
        "a docs-only skill that documents nothing",
    ):
        assert cause in causes, cause


# ---------------------------------------------------------------------------
# STABILITY.md names every envelope schema as covered surface
# ---------------------------------------------------------------------------


def _stability_schema_entry() -> str:
    text = STABILITY.read_text(encoding="utf-8")
    [entry] = [line for line in text.splitlines()
               if line.startswith("- **Schema enum values and properties.**")]
    return entry


@pytest.mark.parametrize("path", ENVELOPE_SCHEMAS, ids=IDS)
def test_stability_names_the_schema_and_its_workflow(path):
    entry = _stability_schema_entry()
    workflow = _meta(_load(path))["workflow"]
    assert f"`{workflow}` (`{path.name}`" in entry, f"STABILITY.md does not name {workflow}'s {path.name}"


def test_stability_covers_the_envelope_values_from_3_0_0():
    entry = _stability_schema_entry()
    assert "covered from 3.0.0 with its `status`, `exit_code` and `halt_reason` values and its properties" in entry
    for token in ("`helper-missing`", "`provenance-invalid`", "`source-unreadable`", "`no-baseline`",
                  "`upstream_moved`", "`upstream_ref`", "`run_id`", "`result_path`", "`headless_decisions`",
                  "`warnings`"):
        assert token in entry, token
