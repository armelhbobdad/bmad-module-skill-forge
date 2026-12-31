#!/usr/bin/env python3
"""Tests for skf-emit-result-envelope.py.

The envelope is a public contract that pipelines depend on. Two test
priorities:

1. Output validates against the JSON Schema at
   skills/bmod-skf/scripts/schemas/skf-setup-result-envelope.v1.json, for
   every input shape the script accepts.
2. Derived fields (tools_added/removed, tier_changed, warnings) match
   the documented step 4 §4 rules exactly.
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from unittest import mock

import pytest


ROOT = Path(__file__).parents[2]
SCRIPT_PATH = ROOT / "skills" / "bmod-skf" / "scripts" / "skf-emit-result-envelope.py"
SCHEMA_PATH = ROOT / "skills" / "bmod-skf" / "scripts" / "schemas" / "skf-setup-result-envelope.v1.json"

spec = importlib.util.spec_from_file_location("skf_emit_result_envelope", SCRIPT_PATH)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


# ─── Fixtures ────────────────────────────────────────────────────────────────


def _baseline_payload() -> dict:
    """Minimal valid payload covering every required envelope field."""
    return {
        "tier": "Deep",
        "previous_tier": None,
        "tools": {"ast_grep": True, "gh_cli": True, "qmd": True, "ccc": True},
        "previous_tools": None,
        "config_path": "/abs/path/_bmad/_memory/forger-sidecar/forge-tier.yaml",
        "ccc_index": {"status": "fresh", "indexed_path": "/abs/path", "file_count": 1234},
        "files_written": ["forge-tier.yaml"],
        "tier_override_active": False,
        "tier_override_invalid": False,
        "require_tier_satisfied": None,
        "error": None,
    }


# ─── Schema sanity ───────────────────────────────────────────────────────────


def test_schema_file_exists_and_parses():
    assert SCHEMA_PATH.exists(), f"schema missing: {SCHEMA_PATH}"
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    assert schema["$schema"].startswith("https://json-schema.org/")
    assert schema["title"].startswith("SKF_SETUP_RESULT_JSON envelope")


# ─── assemble_envelope: derivation rules ────────────────────────────────────


def test_baseline_envelope_assembles_and_validates():
    env = mod.assemble_envelope(_baseline_payload())
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    errors = mod._validate_against_schema(env, schema)
    assert errors == [], f"baseline envelope failed schema: {errors}"


# ─── status derivation ─────────────────────────────────────────────────────


def test_status_success_on_clean_run():
    env = mod.assemble_envelope(_baseline_payload())
    assert env["skf_setup"]["status"] == "success"


def test_status_tier_failure_when_require_tier_not_satisfied():
    p = _baseline_payload()
    p["require_tier_satisfied"] = False
    p["require_tier_failure_missing"] = ["qmd"]
    assert mod.assemble_envelope(p)["skf_setup"]["status"] == "tier_failure"


# The two step 2 write halts (write-config.md). A write failure has no
# status of its own: it is `blocked`, and error.phase names it.
STEP2_WRITE_ERRORS = [
    {"phase": "step 2:write-tools", "path": "/p/_bmad/_memory/forger-sidecar/forge-tier.yaml",
     "reason": "Permission denied"},
    {"phase": "step 2:forge-data-dir", "path": "/p/forge-data", "reason": "Permission denied"},
]


def _error(phase: str) -> dict:
    return {"phase": phase, "path": "/p/x", "reason": "r"}


@pytest.mark.parametrize("error", STEP2_WRITE_ERRORS, ids=lambda e: e["phase"])
def test_write_failure_phase_is_blocked_through_assemble_envelope(error):
    p = _baseline_payload()
    p["error"] = dict(error)
    env = mod.assemble_envelope(p)
    assert env["skf_setup"]["status"] == "blocked"
    assert mod._validate_against_schema(env, _schema()) == []


@pytest.mark.parametrize("phase", ["step 1:detect-tools", "on-activation:uv-missing",
                                   "step 3:overwrite-check", "write-config:forge-tier.yaml"])
def test_status_is_blocked_whatever_the_phase_says(phase):
    p = _baseline_payload()
    p["error"] = _error(phase)
    assert mod.assemble_envelope(p)["skf_setup"]["status"] == "blocked"


def test_error_outranks_a_tier_miss():
    p = _baseline_payload()
    p["error"] = dict(STEP2_WRITE_ERRORS[0])
    p["require_tier_satisfied"] = False
    p["require_tier_failure_missing"] = ["ccc"]
    e = mod.assemble_envelope(p)["skf_setup"]
    assert e["status"] == "blocked"
    assert "require_tier_failed: missing ccc" in e["warnings"]


def test_status_enum_lists_exactly_what_the_helper_emits():
    """Closure both ways: every status either builder can produce is in the
    schema enum, and the enum holds nothing the helper never emits."""
    enum = _schema()["properties"]["skf_setup"]["properties"]["status"]["enum"]
    assert enum == ["success", "tier_failure", "blocked"]
    errors = [None, *STEP2_WRITE_ERRORS, _error("write-config:forge-tier.yaml"),
              _error("Step 3:overwrite-check")]
    produced = {mod._compute_status(e, tier) for e in errors for tier in (None, True, False)}
    produced.add(mod.assemble_blocked_envelope("step 2:forge-data-dir", "r")["skf_setup"]["status"])
    assert produced == set(enum)


def test_schema_documents_the_blocked_envelope_placeholders():
    blocked = mod.assemble_blocked_envelope("on-activation:uv-missing", "r")["skf_setup"]
    props = _schema()["properties"]["skf_setup"]["properties"]
    assert f"'{blocked['tier']}'" in props["tier"]["description"]
    assert f"'{blocked['config_path']}'" in props["config_path"]["description"]
    error_path = props["error"]["oneOf"][1]["properties"]["path"]["description"]
    assert f"'{blocked['error']['path']}'" in error_path
    assert blocked["files_written"] == [] and "empty array" in props["files_written"]["description"]
    assert "exit code" not in json.dumps(_schema())


def test_envelope_helper_and_schema_cite_no_issue_or_pr_numbers():
    for path in (SCRIPT_PATH, SCHEMA_PATH):
        text = path.read_text(encoding="utf-8")
        assert re.search(r"\b(?:PR|issue) #\d+|\bthis PR\b", text) is None, path.name


def test_docstring_lists_every_subcommand():
    subs = re.findall(r'sub\.add_parser\("([a-z-]+)"', SCRIPT_PATH.read_text(encoding="utf-8"))
    assert subs == ["emit", "emit-halt", "emit-blocked", "record", "validate", "render-report", "sweep-runs",
                    "claim-run"]
    section = mod.__doc__.split("Subcommands:")[1].split("Context payload shape")[0]
    for name in subs:
        assert re.search(rf"^  {re.escape(name)}\b", section, re.M), name


# ─── assemble_blocked_envelope: early-halt envelopes ────────────────────────


def test_blocked_envelope_validates_against_schema():
    env = mod.assemble_blocked_envelope("on-activation:uv-missing", "uv is not installed")
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    errors = mod._validate_against_schema(env, schema)
    assert errors == [], f"blocked envelope failed schema: {errors}"


def test_blocked_envelope_carries_status_and_error():
    env = mod.assemble_blocked_envelope(
        "on-activation:config-missing",
        "config.yaml not found",
        path="/abs/_bmad/skf/config.yaml",
    )
    e = env["skf_setup"]
    assert e["status"] == "blocked"
    assert e["error"]["phase"] == "on-activation:config-missing"
    assert e["error"]["path"] == "/abs/_bmad/skf/config.yaml"
    assert e["error"]["reason"] == "config.yaml not found"


def test_blocked_envelope_path_optional():
    env = mod.assemble_blocked_envelope("phase", "reason")
    e = env["skf_setup"]
    assert e["error"]["path"] == "<n/a>"
    assert e["config_path"].startswith("<unknown")


def test_tier_changed_false_on_first_run():
    env = mod.assemble_envelope(_baseline_payload())
    assert env["skf_setup"]["tier_changed"] is False
    assert env["skf_setup"]["previous_tier"] is None


def test_tier_changed_true_on_upgrade():
    p = _baseline_payload()
    p["previous_tier"] = "Forge"  # was Forge, now Deep
    env = mod.assemble_envelope(p)
    assert env["skf_setup"]["tier_changed"] is True


def test_tier_changed_false_on_same_tier_rerun():
    p = _baseline_payload()
    p["previous_tier"] = "Deep"  # unchanged
    env = mod.assemble_envelope(p)
    assert env["skf_setup"]["tier_changed"] is False


def test_first_run_tools_added_lists_all_available_tools():
    """Per step 4 §4 rule: on first runs, tools_added equals currently-detected tools."""
    p = _baseline_payload()
    p["previous_tools"] = None
    env = mod.assemble_envelope(p)
    assert env["skf_setup"]["tools_added"] == sorted(["ast_grep", "gh_cli", "qmd", "ccc"])
    assert env["skf_setup"]["tools_removed"] == []


def test_tools_added_surfaces_newly_installed():
    """User installed ccc on a Deep host — same tier, but tools_added shows ccc."""
    p = _baseline_payload()
    p["previous_tools"] = {"ast_grep": True, "gh_cli": True, "qmd": True, "ccc": False}
    env = mod.assemble_envelope(p)
    assert env["skf_setup"]["tools_added"] == ["ccc"]
    assert env["skf_setup"]["tools_removed"] == []


def test_tools_removed_surfaces_uninstalled():
    p = _baseline_payload()
    p["tools"] = {"ast_grep": True, "gh_cli": True, "qmd": False, "ccc": False}
    p["previous_tools"] = {"ast_grep": True, "gh_cli": True, "qmd": True, "ccc": True}
    env = mod.assemble_envelope(p)
    assert env["skf_setup"]["tools_added"] == []
    assert env["skf_setup"]["tools_removed"] == ["ccc", "qmd"]  # sorted


def test_normalize_tools_accepts_detect_tools_output_shape():
    """skf-detect-tools.py emits {key: {available: bool, version: ...}} — must work too."""
    p = _baseline_payload()
    p["tools"] = {
        "ast_grep": {"available": True, "version": "0.39.5"},
        "gh_cli":   {"available": False, "version": None},
        "qmd":      {"available": True, "status": "healthy"},
        "ccc":      {"available": True, "daemon": "healthy"},
    }
    env = mod.assemble_envelope(p)
    assert env["skf_setup"]["tools"] == {
        "ast_grep": True, "gh_cli": False, "qmd": True, "ccc": True,
    }


# ─── Warnings assembly (per step 4 §4 documented rules) ────────────────────


def test_warnings_empty_on_clean_run():
    env = mod.assemble_envelope(_baseline_payload())
    assert env["skf_setup"]["warnings"] == []


def test_warnings_includes_tier_override_invalid():
    p = _baseline_payload()
    p["tier_override_invalid"] = True
    p["tier_override_invalid_value"] = "forge+"
    env = mod.assemble_envelope(p)
    assert any("tier_override_invalid: forge+" in w for w in env["skf_setup"]["warnings"])


def test_warnings_includes_tier_override_invalid_suggestion_when_present():
    p = _baseline_payload()
    p["tier_override_invalid"] = True
    p["tier_override_invalid_value"] = "forge+"
    p["tier_override_invalid_suggestion"] = "Forge+"
    env = mod.assemble_envelope(p)
    assert any("tier_override_invalid: forge+ (did you mean Forge+?)" in w
               for w in env["skf_setup"]["warnings"])


def test_warnings_omits_did_you_mean_when_suggestion_null():
    """No suggestion → fall back to the bare warning shape (no parenthetical)."""
    p = _baseline_payload()
    p["tier_override_invalid"] = True
    p["tier_override_invalid_value"] = "xyzzy"
    p["tier_override_invalid_suggestion"] = None
    env = mod.assemble_envelope(p)
    invalid_warnings = [w for w in env["skf_setup"]["warnings"] if "tier_override_invalid" in w]
    assert len(invalid_warnings) == 1
    assert "did you mean" not in invalid_warnings[0]
    assert "tier_override_invalid: xyzzy" in invalid_warnings[0]


def test_warnings_includes_tier_override_unsafe():
    p = _baseline_payload()
    p["tier_override_unsafe"] = True
    p["tier_override_unsafe_missing"] = ["gh", "qmd"]
    env = mod.assemble_envelope(p)
    assert any("tier_override_unsafe: missing gh, qmd" in w for w in env["skf_setup"]["warnings"])


def test_warnings_includes_ccc_exclusion_warnings():
    p = _baseline_payload()
    p["ccc_exclusion_warnings"] = [
        "skills_output_folder is empty; refused for ccc exclusion",
        "forge_data_folder contains glob meta; refused",
    ]
    env = mod.assemble_envelope(p)
    assert env["skf_setup"]["warnings"] == [
        "skills_output_folder is empty; refused for ccc exclusion",
        "forge_data_folder contains glob meta; refused",
    ]


def test_warnings_includes_ccc_registry_stale_removed():
    p = _baseline_payload()
    p["ccc_registry_stale_removed"] = ["/repo/old", "/repo/gone"]
    env = mod.assemble_envelope(p)
    assert "ccc_registry_stale_removed: /repo/old" in env["skf_setup"]["warnings"]
    assert "ccc_registry_stale_removed: /repo/gone" in env["skf_setup"]["warnings"]


def test_warnings_includes_qmd_daemon_stopped():
    p = _baseline_payload()
    p["qmd_status"] = "daemon_stopped"
    env = mod.assemble_envelope(p)
    assert "qmd_daemon_stopped" in env["skf_setup"]["warnings"]


@pytest.mark.parametrize("ccc,expected", [
    ({"available": True, "daemon": "error"}, True),
    ({"available": True, "daemon": "healthy"}, False),
    ({"available": False, "daemon": "error"}, False),
    (True, False),
], ids=["daemon-error", "daemon-healthy", "ccc-unavailable", "no-daemon-state"])
def test_warnings_include_ccc_daemon_error_as_the_banner_does(ccc, expected):
    """The FORGE STATUS banner's `ccc doctor` line had no envelope warning, so a headless setup never said that
    the ccc index will fail until the daemon is fixed. Same condition: ccc available and its daemon `error`."""
    p = _baseline_payload()
    p["tools"] = {**p["tools"], "ccc": ccc}
    env = mod.assemble_envelope(p)
    assert ("ccc_daemon_error" in env["skf_setup"]["warnings"]) is expected
    assert mod._validate_against_schema(env, _schema()) == []
    # The schema's warnings description names it.
    assert "ccc_daemon_error" in _schema()["properties"]["skf_setup"]["properties"]["warnings"]["description"]


def test_warnings_includes_ccc_indexing_failed_reason():
    p = _baseline_payload()
    p["ccc_indexing_failed_reason"] = "out of disk space"
    env = mod.assemble_envelope(p)
    assert "ccc_indexing_failed: out of disk space" in env["skf_setup"]["warnings"]


def test_warnings_includes_require_tier_failure():
    p = _baseline_payload()
    p["require_tier_satisfied"] = False
    p["require_tier_failure_missing"] = ["ccc"]
    env = mod.assemble_envelope(p)
    assert any("require_tier_failed: missing ccc" in w for w in env["skf_setup"]["warnings"])


def test_warnings_includes_orphan_auto_resolution_remove():
    p = _baseline_payload()
    p["orphan_auto_resolution"] = {
        "action": "remove",
        "count": 2,
        "source": "orphan-action-flag",
    }
    env = mod.assemble_envelope(p)
    assert any(
        "orphan_auto_resolution: remove 2 orphaned collection(s) "
        "(non-interactive, orphan-action-flag)" in w
        for w in env["skf_setup"]["warnings"]
    )


def test_warnings_includes_orphan_auto_resolution_headless_default_keep():
    p = _baseline_payload()
    p["orphan_auto_resolution"] = {
        "action": "keep",
        "count": 1,
        "source": "headless-default",
    }
    env = mod.assemble_envelope(p)
    assert any(
        "orphan_auto_resolution: keep 1 orphaned collection(s) "
        "(non-interactive, headless-default)" in w
        for w in env["skf_setup"]["warnings"]
    )


def test_warnings_includes_orphan_auto_resolution_quiet_default_keep():
    """`--quiet` alone keeps orphans without prompting and records its own source."""
    p = _baseline_payload()
    p["orphan_auto_resolution"] = {
        "action": "keep",
        "count": 3,
        "source": "quiet-default",
    }
    env = mod.assemble_envelope(p)
    assert (
        "orphan_auto_resolution: keep 3 orphaned collection(s) "
        "(non-interactive, quiet-default)"
    ) in env["skf_setup"]["warnings"]
    assert mod._validate_against_schema(env, mod._load_schema()) == []


def test_no_orphan_warning_when_resolution_absent_or_null():
    p = _baseline_payload()
    env = mod.assemble_envelope(p)
    assert not any("orphan_auto_resolution" in w for w in env["skf_setup"]["warnings"])
    p["orphan_auto_resolution"] = None
    env = mod.assemble_envelope(p)
    assert not any("orphan_auto_resolution" in w for w in env["skf_setup"]["warnings"])


# ─── files_written normalization ────────────────────────────────────────────


def test_files_written_dict_form_filtered_to_canonical_order():
    p = _baseline_payload()
    p["files_written"] = {
        "ccc_index": True,
        "preferences.yaml": False,  # falsy → excluded
        "forge-tier.yaml": True,
        "settings.yml": True,
        "unknown_key": True,        # not in VALID_FILES → excluded
    }
    env = mod.assemble_envelope(p)
    # Canonical order: forge-tier.yaml, preferences.yaml, settings.yml, ccc_index
    assert env["skf_setup"]["files_written"] == ["forge-tier.yaml", "settings.yml", "ccc_index"]


def test_files_written_list_form_normalized():
    p = _baseline_payload()
    p["files_written"] = ["ccc_index", "forge-tier.yaml"]
    env = mod.assemble_envelope(p)
    # Reordered to canonical order regardless of input order
    assert env["skf_setup"]["files_written"] == ["forge-tier.yaml", "ccc_index"]


def test_files_written_unknown_names_dropped():
    p = _baseline_payload()
    p["files_written"] = ["forge-tier.yaml", "unknown.yaml"]
    env = mod.assemble_envelope(p)
    assert env["skf_setup"]["files_written"] == ["forge-tier.yaml"]


# ─── error normalization ────────────────────────────────────────────────────


def test_error_null_serializes_as_null():
    env = mod.assemble_envelope(_baseline_payload())
    assert env["skf_setup"]["error"] is None


def test_error_object_includes_required_fields():
    p = _baseline_payload()
    p["error"] = {"phase": "step 2:write-tools", "path": "/x/forge-tier.yaml", "reason": "permission denied"}
    env = mod.assemble_envelope(p)
    err = env["skf_setup"]["error"]
    assert err == {
        "phase": "step 2:write-tools",
        "path": "/x/forge-tier.yaml",
        "reason": "permission denied",
    }


def test_error_object_missing_field_is_user_error():
    p = _baseline_payload()
    p["error"] = {"phase": "step 2", "path": "/x"}  # missing 'reason'
    with pytest.raises(SystemExit) as exc:
        mod.assemble_envelope(p)
    assert exc.value.code == 1


# ─── Validation rejects bad inputs ──────────────────────────────────────────


def test_invalid_tier_value_rejected():
    p = _baseline_payload()
    p["tier"] = "Sparkle"
    with pytest.raises(SystemExit):
        mod.assemble_envelope(p)


def test_invalid_previous_tier_value_rejected():
    p = _baseline_payload()
    p["previous_tier"] = "Sparkle"
    with pytest.raises(SystemExit):
        mod.assemble_envelope(p)


def test_invalid_ccc_index_status_rejected():
    p = _baseline_payload()
    p["ccc_index"]["status"] = "exploded"
    with pytest.raises(SystemExit):
        mod.assemble_envelope(p)


def test_empty_config_path_rejected():
    p = _baseline_payload()
    p["config_path"] = ""
    with pytest.raises(SystemExit):
        mod.assemble_envelope(p)


# ─── emit_envelope_line: output shape and determinism ───────────────────────


def test_envelope_line_starts_with_documented_prefix():
    env = mod.assemble_envelope(_baseline_payload())
    line = mod.emit_envelope_line(env)
    assert line.startswith("SKF_SETUP_RESULT_JSON: ")


def test_envelope_line_has_no_embedded_newline():
    env = mod.assemble_envelope(_baseline_payload())
    line = mod.emit_envelope_line(env)
    assert "\n" not in line
    # Body parses as JSON
    body = line[len("SKF_SETUP_RESULT_JSON: "):]
    parsed = json.loads(body)
    assert parsed == env


def test_envelope_line_is_deterministic_byte_for_byte():
    """Same input → byte-identical output (sort_keys=True ensures stability)."""
    p = _baseline_payload()
    line_a = mod.emit_envelope_line(mod.assemble_envelope(p))
    line_b = mod.emit_envelope_line(mod.assemble_envelope(p))
    assert line_a == line_b


# ─── Built-in stdlib JSON Schema validator ──────────────────────────────────


def _schema():
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


def test_validator_accepts_valid_envelope():
    env = mod.assemble_envelope(_baseline_payload())
    assert mod._validate_against_schema(env, _schema()) == []


def test_validator_rejects_missing_required_property():
    env = mod.assemble_envelope(_baseline_payload())
    del env["skf_setup"]["tier"]
    errors = mod._validate_against_schema(env, _schema())
    assert any("missing required property 'tier'" in e for e in errors)


def test_validator_rejects_unexpected_property():
    env = mod.assemble_envelope(_baseline_payload())
    env["skf_setup"]["surprise"] = "yes"
    errors = mod._validate_against_schema(env, _schema())
    assert any("unexpected property 'surprise'" in e for e in errors)


def test_validator_rejects_wrong_enum_value():
    env = mod.assemble_envelope(_baseline_payload())
    env["skf_setup"]["tier"] = "Sparkle"
    errors = mod._validate_against_schema(env, _schema())
    assert any("not in enum" in e for e in errors)


def test_validator_rejects_wrong_type():
    env = mod.assemble_envelope(_baseline_payload())
    env["skf_setup"]["tier_changed"] = "true"  # string, not bool
    errors = mod._validate_against_schema(env, _schema())
    assert any("expected type boolean" in e for e in errors)


def test_validator_rejects_duplicate_array_items():
    env = mod.assemble_envelope(_baseline_payload())
    env["skf_setup"]["tools_added"] = ["ccc", "ccc"]
    errors = mod._validate_against_schema(env, _schema())
    assert any("not unique" in e for e in errors)


def test_validator_accepts_error_object_branch_of_oneOf():
    env = mod.assemble_envelope(_baseline_payload())
    env["skf_setup"]["error"] = {"phase": "x", "path": "y", "reason": "z"}
    assert mod._validate_against_schema(env, _schema()) == []


def test_validator_rejects_error_object_missing_field():
    env = mod.assemble_envelope(_baseline_payload())
    env["skf_setup"]["error"] = {"phase": "x"}
    errors = mod._validate_against_schema(env, _schema())
    # Should NOT match either oneOf branch (null-branch fails type, object-branch fails required)
    assert any("oneOf" in e for e in errors)


# ─── End-to-end CLI subprocess tests ────────────────────────────────────────


def _run_emit(payload: dict) -> tuple[int, str, str]:
    result = subprocess.run(
        [sys.executable, str(SCRIPT_PATH), "emit"],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        timeout=10,
    )
    return result.returncode, result.stdout, result.stderr


def _run_validate(envelope: dict) -> tuple[int, str, str]:
    result = subprocess.run(
        [sys.executable, str(SCRIPT_PATH), "validate"],
        input=json.dumps(envelope),
        capture_output=True,
        text=True,
        timeout=10,
    )
    return result.returncode, result.stdout, result.stderr


def test_cli_emit_produces_prefixed_one_line_output():
    rc, stdout, stderr = _run_emit(_baseline_payload())
    assert rc == 0, f"stderr: {stderr}"
    lines = stdout.strip().split("\n")
    assert len(lines) == 1
    assert lines[0].startswith(mod.ENVELOPE_PREFIX)
    body = json.loads(lines[0][len(mod.ENVELOPE_PREFIX):])
    assert body["skf_setup"]["tier"] == "Deep"


def test_cli_emit_default_subcommand_is_emit():
    """`skf-emit-result-envelope.py` with no subcommand should default to emit."""
    result = subprocess.run(
        [sys.executable, str(SCRIPT_PATH)],  # no subcommand
        input=json.dumps(_baseline_payload()),
        capture_output=True, text=True, timeout=10,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.startswith(mod.ENVELOPE_PREFIX)


def test_cli_emit_rejects_invalid_payload():
    bad = _baseline_payload()
    bad["tier"] = "Sparkle"
    rc, _, stderr = _run_emit(bad)
    assert rc == 1
    err = json.loads(stderr)
    assert "tier" in err["message"]


def test_cli_validate_accepts_well_formed_envelope():
    env = mod.assemble_envelope(_baseline_payload())
    rc, stdout, stderr = _run_validate(env)
    assert rc == 0, f"stderr: {stderr}"
    assert stdout == ""


def test_cli_validate_rejects_malformed_envelope():
    env = mod.assemble_envelope(_baseline_payload())
    env["skf_setup"]["tier"] = "Sparkle"
    rc, _, stderr = _run_validate(env)
    assert rc == 1
    err = json.loads(stderr)
    assert "tier" in err["message"]


def test_cli_emit_raw_utf8_stdin_survives_cp1252_stdio():
    # Issue #465: raw UTF-8 bytes (emoji NOT ASCII-escaped) on stdin plus
    # non-ASCII envelope output, under a cp1252 console (PYTHONIOENCODING
    # simulates it on any platform). Without the sys.stdin reconfigure the
    # emoji mojibakes and the round-trip assert fails; without the sys.stdout
    # reconfigure the ensure_ascii=False emit crashes with UnicodeEncodeError.
    payload = _baseline_payload()
    payload["config_path"] = "/abs/path \U0001F4CA/forge-tier.yaml"
    proc = subprocess.run(
        [sys.executable, str(SCRIPT_PATH), "emit"],
        input=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        capture_output=True,
        timeout=10,
        env={**os.environ, "PYTHONIOENCODING": "cp1252"},
    )
    assert proc.returncode == 0, proc.stderr.decode("utf-8", "replace")
    line = proc.stdout.decode("utf-8").strip()
    assert line.startswith(mod.ENVELOPE_PREFIX)
    body = json.loads(line[len(mod.ENVELOPE_PREFIX):])
    assert body["skf_setup"]["config_path"] == "/abs/path \U0001F4CA/forge-tier.yaml"


def _run_emit_blocked(payload: dict) -> tuple[int, str, str]:
    result = subprocess.run(
        [sys.executable, str(SCRIPT_PATH), "emit-blocked"],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=10,
    )
    return result.returncode, result.stdout, result.stderr


def _envelope_of(stdout: str) -> dict:
    lines = stdout.splitlines()
    assert len(lines) == 1 and lines[0].startswith(mod.ENVELOPE_PREFIX), stdout
    return json.loads(lines[0][len(mod.ENVELOPE_PREFIX):])


@pytest.mark.parametrize("error", STEP2_WRITE_ERRORS, ids=lambda e: e["phase"])
def test_cli_emit_and_emit_blocked_agree_on_step2_write_errors(error):
    """The halt emits through emit-blocked; emit, given the same error, must
    not report a status the halt never produces."""
    p = _baseline_payload()
    p["error"] = dict(error)
    rc, stdout, stderr = _run_emit(p)
    assert rc == 0, stderr
    emitted = _envelope_of(stdout)["skf_setup"]
    rc, stdout, stderr = _run_emit_blocked(error)
    assert rc == 0, stderr
    blocked = _envelope_of(stdout)
    assert mod._validate_against_schema(blocked, _schema()) == []
    blocked = blocked["skf_setup"]
    assert emitted["status"] == blocked["status"] == "blocked"
    assert emitted["error"] == blocked["error"] == error
    assert blocked["files_written"] == []


def test_cli_validate_rejects_the_retired_write_failure_status():
    env = mod.assemble_envelope(_baseline_payload())
    env["skf_setup"]["status"] = "write_failure"
    rc, _, stderr = _run_validate(env)
    assert rc == 1
    assert "write_failure" in json.loads(stderr)["message"]


# ─── customization_resolver_unavailable (setup payload key) ─────────────────


def test_warnings_include_customization_resolver_unavailable():
    p = _baseline_payload()
    p["customization_resolver_unavailable"] = "resolve_customization.py exited 3 (Python 3.10)"
    env = mod.assemble_envelope(p)
    assert env["skf_setup"]["warnings"] == [
        "customization_resolver_unavailable: resolve_customization.py exited 3 (Python 3.10)"
    ]
    assert mod._validate_against_schema(env, _schema()) == []


@pytest.mark.parametrize("value", [None, "", False])
def test_no_resolver_warning_when_the_resolver_ran(value):
    p = _baseline_payload()
    p["customization_resolver_unavailable"] = value
    assert mod.assemble_envelope(p)["skf_setup"]["warnings"] == []


def test_resolver_warning_without_a_reason_says_unknown():
    p = _baseline_payload()
    p["customization_resolver_unavailable"] = True
    assert mod.assemble_envelope(p)["skf_setup"]["warnings"] == [
        "customization_resolver_unavailable: <unknown>"
    ]


def test_cli_emit_blocked_carries_the_resolver_warning():
    rc, stdout, stderr = _run_emit_blocked({
        "phase": "on-activation:config-missing", "reason": "config.yaml not found",
        "customization_resolver_unavailable": "resolver not installed",
    })
    assert rc == 0, stderr
    env = _envelope_of(stdout)
    assert env["skf_setup"]["warnings"] == ["customization_resolver_unavailable: resolver not installed"]
    assert mod._validate_against_schema(env, _schema()) == []


def test_resolver_payload_key_is_documented():
    doc = mod.__doc__
    assert '"customization_resolver_unavailable": "string|null"' in doc
    props = _schema()["properties"]["skf_setup"]["properties"]
    assert "customization_resolver_unavailable" in props["warnings"]["description"]


# ─── generic emitter: schema lookup ─────────────────────────────────────────


UPDATE_SCHEMA = SCHEMA_PATH.parent / "skf-update-result-envelope.v1.json"
BRIEF_SCHEMA = SCHEMA_PATH.parent / "skf-brief-result-envelope.v1.json"


@pytest.mark.parametrize("name,path", [
    ("skf-init-forge", SCHEMA_PATH), ("skf-update-skill", UPDATE_SCHEMA), ("skf-update", UPDATE_SCHEMA),
    ("skf-brief-skill", BRIEF_SCHEMA), ("skf-brief", BRIEF_SCHEMA),
])
def test_workflow_resolves_by_folder_name_or_schema_stem(name, path):
    schema, found = mod.load_workflow_schema(name)
    assert found == path
    assert schema == json.loads(path.read_text(encoding="utf-8"))


def test_unknown_workflow_is_a_user_error():
    with pytest.raises(SystemExit) as exc:
        mod.load_workflow_schema("skf-no-such-workflow")
    assert exc.value.code == 1


def test_the_highest_schema_version_wins(tmp_path, monkeypatch):
    for version in (1, 3, 2):
        schema = _demo_schema()
        schema["title"] = f"SKF_DEMO_RESULT_JSON envelope (v{version})"
        (tmp_path / f"skf-demo-result-envelope.v{version}.json").write_text(json.dumps(schema), encoding="utf-8")
    monkeypatch.setattr(mod, "SCHEMA_DIR", tmp_path)
    schema, path = mod.load_workflow_schema("skf-demo")
    assert path.name == "skf-demo-result-envelope.v3.json"
    assert mod.load_workflow_schema("skf-demo-workflow")[1] == path


# ─── generic emitter: building an envelope ──────────────────────────────────


def _demo_schema() -> dict:
    """A flat envelope that declares every field the emitter stamps or derives."""
    decision = {
        "type": "object", "additionalProperties": False, "required": ["gate", "taken_action"],
        "properties": {"gate": {"type": "string", "minLength": 1}, "taken_action": {"type": "string"}},
    }
    error = {
        "type": "object", "additionalProperties": False, "required": ["code", "message"],
        "properties": {"code": {"type": "string"}, "message": {"type": "string"}, "phase": {"type": "string"}},
    }
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "SKF_DEMO_RESULT_JSON envelope (v1)",
        "$defs": {mod.META_KEY: {"const": {
            "workflow": "skf-demo-workflow", "prefix": "SKF_DEMO_RESULT_JSON", "wrapper": None,
            "halt_status": "error", "exit_codes": {"input-missing": 2, "write-failed": 4},
            "success_exit_code": 0, "result_file": "demo-result",
        }}},
        "type": "object",
        "additionalProperties": False,
        "required": ["status", "skill_name", "count", "files", "mode", "timestamp", "run_id", "result_path",
                     "exit_code", "halt_reason", "headless_decisions", "warnings", "error"],
        "properties": {
            "status": {"type": "string", "enum": ["success", "error"]},
            "skill_name": {"type": "string", "minLength": 1},
            "count": {"type": "integer", "minimum": 0},
            "files": {"type": "array", "items": {"type": "string"}},
            "mode": {"type": "string", "enum": ["interactive", "auto"], "default": "interactive"},
            "timestamp": {"type": "string", "minLength": 1},
            "run_id": {"type": ["string", "null"]},
            "result_path": {"type": ["string", "null"]},
            "exit_code": {"type": "integer", "enum": [0, 2, 4]},
            "halt_reason": {"type": ["string", "null"], "enum": [None, "input-missing", "write-failed"]},
            "headless_decisions": {"type": "array", "items": decision},
            "warnings": {"type": "array", "items": {"type": "string"}},
            "error": {"oneOf": [{"type": "null"}, error]},
        },
    }


STAMPS = {"timestamp": "2026-09-30T12:00:00Z", "run_id": "RUN42", "result_path": None}


def test_halt_envelope_maps_the_halt_and_fills_placeholders():
    schema = _demo_schema()
    halt = {"phase": "step-2:write", "reason": "disk full", "halt_reason": "write-failed",
            "path": "/p/out", "skill_name": "demo"}
    env = mod.build_envelope(schema, halt, halt=True, stamps=STAMPS, decisions=[], warnings=[])
    assert env == {
        "status": "error", "skill_name": "demo", "count": 0, "files": [], "mode": "interactive",
        "timestamp": "2026-09-30T12:00:00Z", "run_id": "RUN42", "result_path": None,
        "exit_code": 4, "halt_reason": "write-failed", "headless_decisions": [], "warnings": [],
        "error": {"code": "write-failed", "message": "disk full", "phase": "step-2:write"},
    }
    assert list(env) == list(schema["properties"])
    assert mod.contract_errors(schema, env) == []


def test_halt_details_fill_the_error_object_that_declares_them():
    """A halt stages `details` beside its halt_reason and reason, never a hand-typed `error` object."""
    schema = _demo_schema()
    error = schema["properties"]["error"]["oneOf"][1]
    error["properties"]["details"] = {"description": "phase-specific context"}
    halt = {"phase": "step-2:write", "reason": "Write failed: could not write /p/out.", "halt_reason": "write-failed",
            "skill_name": "demo", "details": {"failed_path": "/p/out", "error": "it's full"}}
    env = mod.build_envelope(schema, halt, halt=True, stamps=STAMPS, decisions=[], warnings=[])
    assert env["error"] == {"code": "write-failed", "message": "Write failed: could not write /p/out.",
                            "phase": "step-2:write", "details": {"failed_path": "/p/out", "error": "it's full"}}
    assert "details" not in env
    assert mod.contract_errors(schema, env) == []
    # A schema whose error object has no place for details drops them, as any halt key.
    plain = mod.build_envelope(_demo_schema(), halt, halt=True, stamps=STAMPS, decisions=[], warnings=[])
    assert "details" not in plain and "details" not in plain["error"]
    assert mod.contract_errors(_demo_schema(), plain) == []
    # An error object the payload gives itself stays whole.
    given = {"code": "write-failed", "message": "typed", "details": {"kept": True}}
    env = mod.build_envelope(schema, {**halt, "error": given}, halt=True, stamps=STAMPS, decisions=[], warnings=[])
    assert env["error"] == given


def test_quick_skill_halt_details_land_in_error_details():
    schema = json.loads((SCHEMA_PATH.parent / "skf-quick-skill-result-envelope.v1.json").read_text(encoding="utf-8"))
    halt = {"phase": "resolve-target", "halt_reason": "resolution-failure", "reason": "Tag 0.5.0 not found in acme/lib.",
            "skill_package": None, "details": {"requested_version": "0.5.0", "available_tags": ["v0.4.0"]}}
    env = mod.build_envelope(schema, halt, halt=True, stamps=STAMPS, decisions=[], warnings=[])
    assert env["error"] == {"code": "resolution-failure", "message": "Tag 0.5.0 not found in acme/lib.",
                            "details": {"requested_version": "0.5.0", "available_tags": ["v0.4.0"]}}
    assert mod.contract_errors(schema, env) == []


def test_halt_payload_may_name_its_status_and_exit_code():
    schema = _demo_schema()
    schema["properties"]["status"]["enum"].append("halted-for-review")
    halt = {"phase": "p", "reason": "r", "halt_reason": "input-missing", "exit_code": 2,
            "status": "halted-for-review", "skill_name": "demo"}
    env = mod.build_envelope(schema, halt, halt=True, stamps=STAMPS, decisions=[], warnings=[])
    assert env["status"] == "halted-for-review" and env["exit_code"] == 2


def test_a_halt_never_takes_the_success_exit_code():
    """Quick-skill's shape: exit_code and an error object, no halt_reason field."""
    schema = _demo_schema()
    del schema["properties"]["halt_reason"]
    schema["required"].remove("halt_reason")
    halt = {"phase": "p", "reason": "r", "skill_name": "demo"}
    env = mod.build_envelope(schema, halt, halt=True, stamps=STAMPS, decisions=[], warnings=[])
    assert "exit_code" not in env
    assert "$: missing required property 'exit_code'" in mod.contract_errors(schema, env)
    env = mod.build_envelope(schema, {**halt, "halt_reason": "write-failed"}, halt=True, stamps=STAMPS,
                             decisions=[], warnings=[])
    assert env["exit_code"] == 4 and env["error"]["code"] == "write-failed"
    env = mod.build_envelope(schema, {**halt, "exit_code": 2}, halt=True, stamps=STAMPS,
                             decisions=[], warnings=[])
    assert env["exit_code"] == 2


def test_a_finished_run_gets_no_halt_placeholders():
    schema = _demo_schema()
    ctx = {"status": "success", "skill_name": "demo", "halt_reason": None, "error": None}
    env = mod.build_envelope(schema, ctx, halt=False, stamps=STAMPS, decisions=[], warnings=[])
    assert "count" not in env and "files" not in env
    assert env["exit_code"] == 0 and env["mode"] == "interactive"
    errors = mod.contract_errors(schema, env)
    assert "$: missing required property 'count'" in errors


def test_stamps_replace_what_the_payload_typed():
    schema = _demo_schema()
    ctx = {"status": "success", "skill_name": "demo", "count": 1, "files": [], "halt_reason": None,
           "error": None, "timestamp": "typed by hand", "run_id": "typed", "result_path": "/typed"}
    env = mod.build_envelope(schema, ctx, halt=False, stamps=STAMPS, decisions=[], warnings=[])
    assert (env["timestamp"], env["run_id"], env["result_path"]) == ("2026-09-30T12:00:00Z", "RUN42", None)


def test_optional_lists_stay_out_while_empty():
    schema = _demo_schema()
    schema["required"] = [k for k in schema["required"] if k not in ("headless_decisions", "warnings")]
    ctx = {"status": "success", "skill_name": "demo", "count": 1, "files": [], "halt_reason": None,
           "error": None, "warnings": []}
    env = mod.build_envelope(schema, ctx, halt=False, stamps=STAMPS, decisions=[], warnings=[])
    assert "warnings" not in env and "headless_decisions" not in env
    env = mod.build_envelope(schema, ctx, halt=False, stamps=STAMPS, decisions=[], warnings=["w"])
    assert env["warnings"] == ["w"]


@pytest.mark.parametrize("status,halt_reason,message", [
    ("error", None, "halt_reason must be set when status is 'error'"),
    ("success", "write-failed", "halt_reason must be null when status is 'success'"),
])
def test_status_and_halt_reason_must_agree(status, halt_reason, message):
    schema = _demo_schema()
    ctx = {"status": status, "skill_name": "demo", "count": 1, "files": [], "halt_reason": halt_reason,
           "error": None}
    env = mod.build_envelope(schema, ctx, halt=False, stamps=STAMPS, decisions=[], warnings=[])
    assert any(message in e for e in mod.contract_errors(schema, env))


def test_exit_code_must_match_the_mapping():
    schema = _demo_schema()
    ctx = {"status": "error", "skill_name": "demo", "count": 0, "files": [], "halt_reason": "input-missing",
           "exit_code": 4, "error": None}
    env = mod.build_envelope(schema, ctx, halt=False, stamps=STAMPS, decisions=[], warnings=[])
    [error] = mod.contract_errors(schema, env)
    assert "does not match canonical mapping for halt_reason 'input-missing' (expected 2)" in error


def _finish_schema() -> dict:
    """The demo envelope with a finish of its own, `partly-done`, which carries halt_reason `write-failed` and so
    exits 4 (as skf-campaign's completed-with-failures carries skills-failed and exits 14)."""
    schema = _demo_schema()
    schema["$defs"][mod.META_KEY]["const"]["finish_halt_reasons"] = {"partly-done": "write-failed"}
    schema["properties"]["status"]["enum"] = ["success", "error", "partly-done"]
    return schema


def test_a_finish_status_carries_its_halt_reason_and_that_reason_s_exit_code():
    schema = _finish_schema()
    ctx = {"status": "partly-done", "halt_reason": "write-failed", "skill_name": "demo", "count": 1, "files": [],
           "error": None}
    env = mod.build_envelope(schema, ctx, halt=False, stamps=STAMPS, decisions=[], warnings=[])
    assert (env["status"], env["halt_reason"], env["exit_code"]) == ("partly-done", "write-failed", 4)
    assert mod.contract_errors(schema, env) == []
    # the halt status still takes any halt_reason but the finish's, and success none
    halt = {**ctx, "status": "error", "halt_reason": "input-missing"}
    env = mod.build_envelope(schema, halt, halt=False, stamps=STAMPS, decisions=[], warnings=[])
    assert mod.contract_errors(schema, env) == []


@pytest.mark.parametrize("status, halt_reason, message", [
    ("partly-done", None, "halt_reason must be 'write-failed' when status is 'partly-done'; got None"),
    ("partly-done", "input-missing", "halt_reason must be 'write-failed' when status is 'partly-done'; "
                                     "got 'input-missing'"),
    ("error", "write-failed", "halt_reason 'write-failed' comes only with status 'partly-done'; got 'error'"),
    ("success", "write-failed", "halt_reason 'write-failed' comes only with status 'partly-done'; got 'success'"),
])
def test_a_finish_status_and_its_halt_reason_come_together(status, halt_reason, message):
    schema = _finish_schema()
    ctx = {"status": status, "halt_reason": halt_reason, "skill_name": "demo", "count": 1, "files": [],
           "error": None}
    env = mod.build_envelope(schema, ctx, halt=False, stamps=STAMPS, decisions=[], warnings=[])
    assert message in mod.contract_errors(schema, env)


def test_halt_needs_a_phase_and_a_reason():
    with pytest.raises(SystemExit) as exc:
        mod.build_envelope(json.loads(SCHEMA_PATH.read_text(encoding="utf-8")), {"phase": "p"}, halt=True)
    assert exc.value.code == 1


def test_a_halt_reason_of_the_wrong_type_is_a_schema_error_not_a_crash():
    schema = _demo_schema()
    ctx = {"status": "error", "skill_name": "demo", "count": 0, "files": [], "halt_reason": ["write-failed"],
           "error": None}
    env = mod.build_envelope(schema, ctx, halt=False, stamps=STAMPS, decisions=[], warnings=[])
    assert "exit_code" not in env
    assert "$.halt_reason: expected type ['string', 'null'], got list" in mod.contract_errors(schema, env)


def test_tolerant_payload_drops_what_the_envelope_cannot_take():
    ctx = {"status": "error", "skill_name": "demo", "halt_reason": "write-failed", "exit_code": 1,
           "reason": "disk full", "customization_resolver_unavailable": "no uv"}
    kept, notes = mod.tolerant_payload(_demo_schema(), ctx)
    assert kept == {"status": "error", "skill_name": "demo", "halt_reason": "write-failed",
                    "customization_resolver_unavailable": "no uv"}
    assert notes == ["payload_key_ignored: reason",
                     "exit_code_overridden: 1 (halt_reason write-failed maps to 4)"]


@pytest.mark.parametrize("extra", [{}, {"exit_code": 4}])
def test_tolerant_payload_is_silent_when_nothing_changes(extra):
    ctx = {"status": "error", "skill_name": "demo", "halt_reason": "write-failed", **extra}
    kept, notes = mod.tolerant_payload(_demo_schema(), ctx)
    assert notes == [] and "exit_code" not in kept


def test_tolerant_payload_keeps_an_exit_code_no_mapping_decides():
    schema = _demo_schema()
    del schema["$defs"][mod.META_KEY]["const"]["exit_codes"]
    kept, notes = mod.tolerant_payload(schema, {"status": "error", "halt_reason": "write-failed", "exit_code": 4})
    assert kept["exit_code"] == 4 and notes == []


# ─── generic emitter: run sink, clock and result files ──────────────────────


@pytest.fixture
def demo(tmp_path, monkeypatch):
    """The demo schema installed as the only envelope schema, and a run folder."""
    schemas = tmp_path / "schemas"
    schemas.mkdir()
    (schemas / "skf-demo-result-envelope.v1.json").write_text(json.dumps(_demo_schema()), encoding="utf-8")
    monkeypatch.setattr(mod, "SCHEMA_DIR", schemas)
    run_dir = tmp_path / ".skf-run" / "skf-demo-workflow-20260930T120000Z-7-beef"
    run_dir.mkdir(parents=True)
    return tmp_path, run_dir


def _run_in_process(monkeypatch, capsys, payload, halt=False, **kwargs):
    import io
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(payload)))
    mod.run_emit("skf-demo-workflow", halt=halt, label="emit-halt" if halt else "emit", **kwargs)
    out, err = capsys.readouterr()
    [line] = out.splitlines()
    assert line.startswith("SKF_DEMO_RESULT_JSON: ")
    return json.loads(line[len("SKF_DEMO_RESULT_JSON: "):])


def _write_sink(run_dir: Path, decisions: list[str], warnings: list[str]) -> None:
    (run_dir / mod.SINK_DECISIONS).write_text("".join(f"{d}\n" for d in decisions), encoding="utf-8")
    (run_dir / mod.SINK_WARNINGS).write_text("".join(f"{w}\n" for w in warnings), encoding="utf-8")


HALT = {"phase": "step-1:input", "reason": "no target", "halt_reason": "input-missing", "skill_name": "demo"}


def test_halt_folds_the_sink_and_stamps_the_run(demo, monkeypatch, capsys):
    _, run_dir = demo
    _write_sink(run_dir,
                ['{"gate":"g1","taken_action":"C"}', '{"gate":"g1", "taken_action":"C"}',
                 '{"gate":"g2"', '{"gate":"","taken_action":"C"}', '{"gate":"g3","taken_action":"S"}'],
                ['"w1"', '"w1"', "7"])
    env = _run_in_process(monkeypatch, capsys, {**HALT, "headless_decisions": [{"gate": "g0", "taken_action": "C"}]},
                          halt=True, run_dir=str(run_dir))
    assert env["headless_decisions"] == [{"gate": "g0", "taken_action": "C"}, {"gate": "g1", "taken_action": "C"},
                                         {"gate": "g3", "taken_action": "S"}]
    assert env["warnings"][0] == "w1"
    assert f"sink_line_unreadable: {mod.SINK_DECISIONS}:3" in env["warnings"]
    assert f"sink_line_unreadable: {mod.SINK_WARNINGS}:3" in env["warnings"]
    assert any(w.startswith(f"headless_decision_invalid: {mod.SINK_DECISIONS}:4: ") for w in env["warnings"])
    assert env["run_id"] == "20260930T120000Z-7-beef"
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", env["timestamp"])
    assert env["result_path"] is None


def test_resolver_payload_key_becomes_a_warning_in_any_workflow(demo, monkeypatch, capsys):
    _, run_dir = demo
    env = _run_in_process(monkeypatch, capsys, {**HALT, "customization_resolver_unavailable": "no uv"},
                          halt=True, run_dir=str(run_dir))
    assert env["warnings"] == ["customization_resolver_unavailable: no uv"]
    assert "customization_resolver_unavailable" not in env


ISO_UTC = r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z"


def test_the_timestamp_is_the_system_clock(demo, monkeypatch, capsys):
    _, run_dir = demo
    monkeypatch.setattr(mod.time, "time", lambda: 1790000000.9)
    env = _run_in_process(monkeypatch, capsys, HALT, halt=True, run_dir=str(run_dir))
    assert env["timestamp"] == mod._stamps(1790000000)[0] == "2026-09-21T14:13:20Z"


def test_a_halt_needs_no_run_folder_and_makes_none(demo, monkeypatch, capsys):
    """An early halt can fire before any `record` made the run folder: the
    clock needs no folder, so the call leaves the disk as it found it."""
    tmp_path, _ = demo
    project = tmp_path / "project"
    project.mkdir()
    monkeypatch.chdir(project)
    run_dir = project / "_bmad-output" / ".skf-run" / "skf-demo-workflow-RUN9"
    env = _run_in_process(monkeypatch, capsys, HALT, halt=True, run_dir=str(run_dir))
    assert re.fullmatch(ISO_UTC, env["timestamp"]) and env["run_id"] == "RUN9"
    assert list(project.iterdir()) == []
    env = _run_in_process(monkeypatch, capsys, HALT, halt=True)
    assert re.fullmatch(ISO_UTC, env["timestamp"]) and env["run_id"] is None
    assert list(project.iterdir()) == []


def test_the_clock_no_longer_probes_the_filesystem():
    assert not hasattr(mod, "_clock") and not hasattr(mod, "_clock_fallbacks")
    assert ".skf-emit-clock" not in SCRIPT_PATH.read_text(encoding="utf-8")
    assert "time.time()" in mod.__doc__


def _home_elsewhere(monkeypatch, tmp_path):
    """A home folder the test's paths do not lie in: on Windows the temporary folder is under the user's own."""
    for name in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(name, str(tmp_path / "home"))


def test_result_files_hold_the_envelope_when_no_contract_is_given(demo, monkeypatch, capsys):
    tmp_path, run_dir = demo
    _home_elsewhere(monkeypatch, tmp_path)
    version = tmp_path / "demo" / "1.0.0"
    version.mkdir(parents=True)
    env = _run_in_process(monkeypatch, capsys, HALT, halt=True, run_dir=str(run_dir), result_dir=str(version))
    [per_run] = [p for p in version.glob("demo-result-*.json") if not p.name.endswith("-latest.json")]
    assert re.fullmatch(r"demo-result-\d{8}-\d{6}\.json", per_run.name)
    assert env["result_path"] == per_run.as_posix()
    stamp = per_run.name[len("demo-result-"):-len(".json")]
    assert env["timestamp"] == (f"{stamp[:4]}-{stamp[4:6]}-{stamp[6:8]}T"
                                f"{stamp[9:11]}:{stamp[11:13]}:{stamp[13:15]}Z")
    record = json.loads(per_run.read_text(encoding="utf-8"))
    assert record == env
    assert (version / "demo-result-latest.json").read_text(encoding="utf-8") == per_run.read_text(encoding="utf-8")
    assert sorted(p.name for p in version.iterdir()) == sorted([per_run.name, "demo-result-latest.json"])


def test_result_contract_gets_the_run_stamps(demo, monkeypatch, capsys):
    tmp_path, run_dir = demo
    version = tmp_path / "v"
    version.mkdir()
    _write_sink(run_dir, ['{"gate":"g1","taken_action":"C"}'], ['"w1"'])
    ctx = {"status": "success", "skill_name": "demo", "count": 2, "files": ["SKILL.md"], "halt_reason": None,
           "error": None, "result_contract": {"skill": "skf-demo-workflow", "status": "success",
                                              "timestamp": "typed", "outputs": [], "summary": {"n": 2}}}
    env = _run_in_process(monkeypatch, capsys, ctx, run_dir=str(run_dir), result_dir=str(version))
    record = json.loads((version / "demo-result-latest.json").read_text(encoding="utf-8"))
    assert record == {"skill": "skf-demo-workflow", "status": "success", "timestamp": env["timestamp"],
                      "outputs": [], "summary": {"n": 2}, "run_id": "20260930T120000Z-7-beef",
                      "headless_decisions": [{"gate": "g1", "taken_action": "C"}], "warnings": ["w1"]}
    assert "result_contract" not in env


def test_result_contract_takes_the_payloads_summary_and_status_when_it_leaves_them_out(demo, monkeypatch, capsys):
    """A workflow lists its summary once: the record defaults to the payload's own."""
    tmp_path, run_dir = demo
    version = tmp_path / "v"
    version.mkdir()
    ctx = {"status": "success", "skill_name": "demo", "count": 2, "files": [], "halt_reason": None, "error": None,
           "summary": {"n": 2, "note": "it's done"},
           "result_contract": {"skill": "skf-demo-workflow", "outputs": [{"type": "skill", "path": "/p/SKILL.md"}]}}
    schema = _demo_schema()
    schema["properties"]["summary"] = {"type": "object"}
    (tmp_path / "schemas" / "skf-demo-result-envelope.v1.json").write_text(json.dumps(schema), encoding="utf-8")
    env = _run_in_process(monkeypatch, capsys, ctx, run_dir=str(run_dir), result_dir=str(version))
    record = json.loads((version / "demo-result-latest.json").read_text(encoding="utf-8"))
    assert record["status"] == "success" and record["summary"] == {"n": 2, "note": "it's done"}
    assert record["outputs"] == [{"type": "skill", "path": "/p/SKILL.md"}]
    assert env["summary"] == record["summary"]
    # A contract's own status and summary win over the payload's.
    ctx["result_contract"] = {**ctx["result_contract"], "status": "partial", "summary": {"n": 1}}
    _run_in_process(monkeypatch, capsys, ctx, run_dir=str(run_dir), result_dir=str(version))
    record = json.loads((version / "demo-result-latest.json").read_text(encoding="utf-8"))
    assert (record["status"], record["summary"]) == ("partial", {"n": 1})


def test_no_result_files_when_the_folder_does_not_exist(demo, monkeypatch, capsys):
    tmp_path, run_dir = demo
    env = _run_in_process(monkeypatch, capsys, HALT, halt=True, run_dir=str(run_dir),
                          result_dir=str(tmp_path / "not-created-yet"))
    assert env["result_path"] is None
    assert not (tmp_path / "not-created-yet").exists()
    # Nothing is written and no warning is added: eight result_path descriptions say so.
    assert env["warnings"] == []


def test_a_failed_record_write_is_a_warning(demo, monkeypatch, capsys):
    tmp_path, run_dir = demo
    version = tmp_path / "v"
    version.mkdir()

    def refuse(path, value):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(mod, "_write_json_atomic", refuse)
    env = _run_in_process(monkeypatch, capsys, HALT, halt=True, run_dir=str(run_dir), result_dir=str(version))
    assert env["result_path"] is None
    [warning] = env["warnings"]
    assert warning.startswith("result_file_write_failed: ") and warning.endswith(": No space left on device")
    assert list(version.iterdir()) == []


def test_a_result_folder_that_refuses_the_record_is_a_warning(demo, monkeypatch, capsys):
    """The clock no longer probes the folder, so claiming the record is the first write it sees."""
    tmp_path, run_dir = demo
    version = tmp_path / "v"
    version.mkdir()

    def refuse(result_dir, stem, stamp):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(mod, "_claim_result_path", refuse)
    env = _run_in_process(monkeypatch, capsys, HALT, halt=True, run_dir=str(run_dir), result_dir=str(version))
    assert env["result_path"] is None and re.fullmatch(ISO_UTC, env["timestamp"])
    assert env["warnings"] == [f"result_file_write_failed: {version.as_posix()}: Permission denied"]
    assert list(version.iterdir()) == []


def test_a_failed_latest_copy_keeps_the_record(demo, monkeypatch, capsys):
    """The per-run record was written: result_path keeps naming it."""
    tmp_path, run_dir = demo
    _home_elsewhere(monkeypatch, tmp_path)
    version = tmp_path / "v"
    version.mkdir()
    write = mod._write_json_atomic

    def refuse_latest(path, value):
        if path.name.endswith("-latest.json"):
            raise OSError(28, "No space left on device")
        write(path, value)

    monkeypatch.setattr(mod, "_write_json_atomic", refuse_latest)
    env = _run_in_process(monkeypatch, capsys, HALT, halt=True, run_dir=str(run_dir), result_dir=str(version))
    [per_run] = list(version.iterdir())
    assert re.fullmatch(r"demo-result-\d{8}-\d{6}\.json", per_run.name)
    assert env["result_path"] == per_run.as_posix()
    assert env["warnings"] == [f"result_file_write_failed: {(version / 'demo-result-latest.json').as_posix()}: "
                               "No space left on device"]
    record = json.loads(per_run.read_text(encoding="utf-8"))
    assert record["result_path"] == per_run.as_posix() and record["warnings"] == []


def test_no_report_step_ties_any_failed_write_to_a_null_result_path():
    """#909: the emitter nulls result_path only when the per-run record could not be written and stops at the
    first write that fails, so a failed -latest copy leaves it set; no report step says any failed write nulls
    it, a hook runs after both result files were written, or a blocked run's -latest copy always holds its FAIL."""
    src = ROOT / "skills"
    texts = {f"{wf}/references/report.md": (src / wf / "references" / "report.md").read_text(encoding="utf-8")
             for wf in ("skf-verify-stack", "skf-audit-skill", "skf-test-skill", "skf-refine-architecture")}
    texts["skf-export-skill/references/summary.md"] = (
        src / "skf-export-skill" / "references" / "summary.md").read_text(encoding="utf-8")
    texts["skf-refine-architecture/customize.toml"] = (
        src / "skf-refine-architecture" / "customize.toml").read_text(encoding="utf-8")
    for name, text in texts.items():
        assert "result file that could not be written" not in text, name
        assert "both result files" not in text, name
    rule = ("A per-run record that could not be written leaves `result_path` null, and a `-latest` copy that could "
            "not be written leaves it set; either adds a `result_file_write_failed` warning to the line, and the run "
            "still finishes.")
    for wf in ("skf-verify-stack", "skf-audit-skill", "skf-test-skill"):
        assert rule in texts[f"{wf}/references/report.md"], wf
    assert ("never an earlier run's verdict, unless the run's line holds a `result_file_write_failed` warning "
            "(the emitter stops at the first write that fails).") in texts["skf-test-skill/references/report.md"]
    refine = texts["skf-refine-architecture/references/report.md"]
    assert ("Bind `{result_path}` ← the line's `result_path`: a per-run record that could not be written leaves it "
            "null, and a `-latest` copy that could not be written leaves it set; either adds a "
            "`result_file_write_failed` warning to the line, and the run still finishes.") in refine
    assert "after the emitter wrote the per-run record" in refine
    assert "after the emitter wrote the per-run record" in texts["skf-export-skill/references/summary.md"]
    assert "the per-run result file is written" in texts["skf-refine-architecture/customize.toml"]


def test_the_latest_copy_and_the_hooks_follow_the_per_run_record():
    """Test Skill's invocation contract qualifies the blocked run's -latest copy as its report step does, and
    Audit's on_complete comment and Rename's hook paragraph tie the hook to the per-run record, the
    `result_path` each hook checks, never to both result files."""
    src = ROOT / "skills"
    contract = (src / "skf-test-skill" / "references" / "invocation-contract.md").read_text(encoding="utf-8")
    assert ("so its `skf-test-skill-result-latest.json` holds that FAIL, not an earlier run's verdict, unless the "
            "run's line holds a `result_file_write_failed` warning (the emitter stops at the first write that "
            "fails).") in contract
    audit = (src / "skf-audit-skill" / "customize.toml").read_text(encoding="utf-8")
    comments = " ".join(re.sub(r"^# ?", "", line) for line in audit.splitlines() if line.startswith("#"))
    assert "after the emitter wrote the per-run record (`result_path` not null)" in comments
    assert "It never runs on a halt, nor when the per-run record could not be written." in comments
    assert "the result files" not in comments and "the result file could not be written" not in comments
    rename = (src / "skf-rename-skill" / "references" / "report.md").read_text(encoding="utf-8")
    assert "The hook runs after the emitter wrote the per-run record (`result_path` not null)" in rename
    assert "after the result files are written" not in rename


@pytest.mark.parametrize("run_name,stamped", [
    ("skf-demo-workflow-20260930-120000", True),
    ("skf-demo-workflow-20260930T120000Z-7-beef", False),
    ("skf-demo-workflow-2026093O-120000", False),
], ids=["run-stamp", "not-a-stamp", "letter-o"])
def test_result_stamp_run_id_names_the_record_after_the_run(demo, monkeypatch, capsys, run_name, stamped):
    """The W3 handoff: with `result_stamp: "run_id"`, the per-run record carries
    the run's own YYYYMMDD-HHmmss stamp, the one its report files carry, and
    keeps the -2 suffix of a name another run took; any other run_id falls
    back to the clock."""
    tmp_path, _ = demo
    schema = _demo_schema()
    schema["$defs"][mod.META_KEY]["const"]["result_stamp"] = "run_id"
    (tmp_path / "schemas" / "skf-demo-result-envelope.v1.json").write_text(json.dumps(schema), encoding="utf-8")
    run_dir = tmp_path / ".skf-run" / run_name
    run_dir.mkdir(parents=True, exist_ok=True)
    version = tmp_path / "v"
    version.mkdir()
    monkeypatch.setattr(mod.time, "time", lambda: 1790000000)
    first = _run_in_process(monkeypatch, capsys, HALT, halt=True, run_dir=str(run_dir), result_dir=str(version))
    second = _run_in_process(monkeypatch, capsys, HALT, halt=True, run_dir=str(run_dir), result_dir=str(version))
    stamp = "20260930-120000" if stamped else mod._stamps(1790000000)[1]
    assert first["result_path"] == (version / f"demo-result-{stamp}.json").as_posix()
    assert second["result_path"] == (version / f"demo-result-{stamp}-2.json").as_posix()
    # The envelope's own timestamp stays the clock's.
    assert first["timestamp"] == mod._stamps(1790000000)[0]


def test_verify_stack_names_its_record_after_the_run():
    schema, _ = mod.load_workflow_schema("skf-verify-stack")
    assert mod._meta_of(schema)["result_stamp"] == "run_id"
    assert "run's own stamp" in schema["properties"]["result_path"]["description"]


def test_same_second_records_never_share_a_name(tmp_path):
    first = mod._claim_result_path(tmp_path, "demo-result", "20260930-120000")
    second = mod._claim_result_path(tmp_path, "demo-result", "20260930-120000")
    third = mod._claim_result_path(tmp_path, "demo-result", "20260930-120000")
    assert [p.name for p in (first, second, third)] == [
        "demo-result-20260930-120000.json", "demo-result-20260930-120000-2.json",
        "demo-result-20260930-120000-3.json"]


@pytest.mark.parametrize("args,payload,prefix,workflow", [
    (("emit",), _baseline_payload(), "SKF_SETUP_RESULT_JSON: ", "skf-init-forge"),
    (("emit-halt", "--workflow", "skf-brief-skill"),
     {"phase": "step-1:input", "reason": "no target", "halt_reason": "input-missing", "skill_name": "demo"},
     "SKF_BRIEF_RESULT_JSON: ", "skf-brief-skill"),
])
def test_result_dir_for_a_workflow_without_result_files_is_ignored(tmp_path, args, payload, prefix, workflow):
    """A halt that passes the flag by mistake still reports, and says so."""
    proc = subprocess.run([sys.executable, str(SCRIPT_PATH), *args, "--result-dir", str(tmp_path)],
                          input=json.dumps(payload), capture_output=True, text=True, timeout=10)
    assert proc.returncode == 0, proc.stderr
    env = json.loads(proc.stdout[len(prefix):])
    assert f"result_dir_ignored: {workflow} writes no result file" in env.get("skf_setup", env)["warnings"]
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("seconds", [0, 951782400, 951868799, 1709164800, 1790000000, 4102444800,
                                     253402300799])
def test_utc_parts_match_the_calendar(seconds):
    from datetime import datetime, timedelta, timezone
    # Epoch arithmetic, not datetime.fromtimestamp: Windows' C runtime
    # rejects timestamps this far out (OSError, errno 22).
    expected = datetime(1970, 1, 1, tzinfo=timezone.utc) + timedelta(seconds=seconds)
    assert mod._utc_parts(seconds) == (expected.year, expected.month, expected.day,
                                       expected.hour, expected.minute, expected.second)
    iso, stamp = mod._stamps(seconds)
    assert iso == expected.strftime("%Y-%m-%dT%H:%M:%SZ")
    assert stamp == expected.strftime("%Y%m%d-%H%M%S")


# ─── generic emitter: CLI (record, emit-halt, validate) ─────────────────────


def _cli(*args, payload=None, timeout=10):
    return subprocess.run([sys.executable, str(SCRIPT_PATH), *args],
                          input=None if payload is None else json.dumps(payload),
                          capture_output=True, text=True, encoding="utf-8", timeout=timeout)


UPDATE_DECISION = {"gate": "init.update-confirmation", "default_action": "C", "taken_action": "C",
                   "reason": "headless: no user to prompt"}
UPDATE_HALT = {"phase": "merge:new-version-folder", "reason": "the version folder already exists",
               "path": "/p/skills/demo/1.0.1", "status": "halted-for-write-failure",
               "skill_name": "demo", "version": "1.0.1", "previous_version": "1.0.0", "update_mode": "normal"}


def test_cli_record_appends_decisions_and_warnings(tmp_path):
    run_dir = tmp_path / "skf-update-skill-RUN1"
    assert _cli("record", "--workflow", "skf-update-skill", "--run-dir", str(run_dir), "--decision",
                payload=UPDATE_DECISION).returncode == 0
    assert _cli("record", "--run-dir", str(run_dir), "--warning", "  source-not-fetched: offline ").returncode == 0
    assert (run_dir / mod.SINK_DECISIONS).read_text(encoding="utf-8").splitlines() == [
        json.dumps(UPDATE_DECISION, separators=(",", ":"))]
    assert (run_dir / mod.SINK_WARNINGS).read_text(encoding="utf-8") == '"source-not-fetched: offline"\n'


CREATE_DECISION = {"step": "extract", "gate": "review-gate", "decision": "continue",
                   "rationale": "headless mode: no person to review the extraction summary"}


@pytest.mark.parametrize("given", [{}, {"timestamp": None}, {"timestamp": ""}], ids=["absent", "null", "empty"])
def test_cli_record_stamps_a_decision_with_no_timestamp(tmp_path, given):
    """#1145: create-skill's stage files stop typing a time; record stamps it before the schema check."""
    run_dir = tmp_path / "skf-create-skill-RUN1"
    before = int(time.time())
    proc = _cli("record", "--workflow", "skf-create-skill", "--run-dir", str(run_dir), "--decision",
                payload={**CREATE_DECISION, **given})
    after = int(time.time())
    assert proc.returncode == 0, proc.stderr
    [line] = (run_dir / mod.SINK_DECISIONS).read_text(encoding="utf-8").splitlines()
    recorded = json.loads(line)
    assert recorded["timestamp"] in {mod._stamps(t)[0] for t in range(before, after + 1)}
    assert {k: v for k, v in recorded.items() if k != "timestamp"} == CREATE_DECISION
    schema, _ = mod.load_workflow_schema("skf-create-skill")
    assert mod._validate_against_schema(recorded, mod._decision_schema(schema)) == []


def test_cli_record_keeps_a_given_timestamp(tmp_path):
    run_dir = tmp_path / "skf-create-skill-RUN1"
    decision = {**CREATE_DECISION, "timestamp": "2026-11-13T09:00:00+00:00"}
    proc = _cli("record", "--workflow", "skf-create-skill", "--run-dir", str(run_dir), "--decision",
                payload=decision)
    assert proc.returncode == 0, proc.stderr
    assert json.loads((run_dir / mod.SINK_DECISIONS).read_text(encoding="utf-8")) == decision


def test_cli_record_stamps_only_a_schema_that_holds_a_timestamp(tmp_path):
    """Update Skill's decisions have no timestamp field (additionalProperties false): none is added."""
    run_dir = tmp_path / "skf-update-skill-RUN1"
    assert _cli("record", "--workflow", "skf-update-skill", "--run-dir", str(run_dir), "--decision",
                payload=UPDATE_DECISION).returncode == 0
    assert _cli("record", "--run-dir", str(run_dir), "--decision", payload=CREATE_DECISION).returncode == 0
    assert [json.loads(l) for l in (run_dir / mod.SINK_DECISIONS).read_text(encoding="utf-8").splitlines()] == [
        UPDATE_DECISION, CREATE_DECISION]


def test_cli_record_appends_every_warning(tmp_path):
    """#825: a repeated --warning records each one, in order, where the flag used to keep only the last."""
    run_dir = tmp_path / "skf-update-skill-RUN1"
    proc = _cli("record", "--run-dir", str(run_dir), "--warning", "a", "--warning", " b ")
    assert proc.returncode == 0, proc.stderr
    assert (run_dir / mod.SINK_WARNINGS).read_text(encoding="utf-8") == '"a"\n"b"\n'
    _, warnings, problems = mod.read_sink(run_dir)
    assert warnings == ["a", "b"] and problems == []


@pytest.mark.parametrize("content", [
    {"status": "written", "gap_count": 1, "not_routed": [], "warnings": ["x", "y"]},
    ["x", "y"],
], ids=["helper-stdout", "array"])
def test_cli_record_reads_a_warnings_file(tmp_path, content):
    """#825: --warnings-file records every warning a helper printed (skf-parse-gaps.py translate's stdout, which
    gap-driven.md saves) in one call, and the halt line carries each one."""
    run_dir = tmp_path / "skf-update-skill-RUN1"
    run_dir.mkdir()
    source = run_dir / "translate.json"
    source.write_bytes(("\ufeff" + json.dumps(content, indent=2)).encode("utf-8"))
    proc = _cli("record", "--run-dir", str(run_dir), "--warnings-file", str(source))
    assert proc.returncode == 0, proc.stderr
    assert (run_dir / mod.SINK_WARNINGS).read_text(encoding="utf-8") == '"x"\n"y"\n'
    proc = _cli("emit-halt", "--workflow", "skf-update-skill", "--run-dir", str(run_dir), payload=UPDATE_HALT)
    assert proc.returncode == 0, proc.stderr
    [line] = proc.stdout.splitlines()
    assert json.loads(line[len("SKF_UPDATE_RESULT_JSON: "):])["skf_update"]["warnings"] == ["x", "y"]
    # a file with no warning records nothing and is no error
    source.write_bytes(json.dumps({"status": "written", "warnings": []}).encode("utf-8"))
    proc = _cli("record", "--run-dir", str(run_dir), "--warnings-file", str(source))
    assert proc.returncode == 0, proc.stderr
    assert (run_dir / mod.SINK_WARNINGS).read_text(encoding="utf-8") == '"x"\n"y"\n'


@pytest.mark.parametrize("args,payload", [
    (("--decision", "--workflow", "skf-update-skill"), {"gate": "not.a.gate", "default_action": "C",
                                                          "taken_action": "C", "reason": "r"}),
    (("--decision",), ["not", "an", "object"]),
    (("--decision",), {}),
    (("--warning", "   "), None),
    (("--warning", "a", "--warning", " "), None),
    (("--decision", "--workflow", "skf-brief-skill"), {"gate": "g"}),
    (("--warnings-file", {"status": "written", "warnings": ["x", " "]}), None),
    (("--warnings-file", {"status": "written", "warnings": ["x", 3]}), None),
    (("--warnings-file", {"status": "needs-judgment", "needs_judgment": []}), None),
    (("--warnings-file", {"status": "written", "warnings": "x"}), None),
    (("--warnings-file", "x"), None),
    (("--warnings-file", None), None),
], ids=["decision-schema", "decision-array", "decision-empty", "blank-warning", "one-blank-of-two",
        "decision-no-items", "blank-entry", "non-string-entry", "no-warnings-key", "warnings-not-a-list",
        "not-a-list", "unreadable-file"])
def test_cli_record_refuses_what_the_sink_cannot_hold(tmp_path, args, payload):
    run_dir = tmp_path / "run"
    if args[0] == "--warnings-file":
        source = tmp_path / "warnings.json"
        if args[1] is not None:
            source.write_bytes(json.dumps(args[1]).encode("utf-8"))
        args = ("--warnings-file", str(source))
    proc = _cli("record", "--run-dir", str(run_dir), *args, payload=payload)
    assert proc.returncode == 1, proc.stderr
    assert not (run_dir / mod.SINK_DECISIONS).exists() and not (run_dir / mod.SINK_WARNINGS).exists()


def test_cli_record_takes_one_kind_per_call(tmp_path):
    """--decision, --warning and --warnings-file stay exclusive: one call records one kind of entry."""
    run_dir = tmp_path / "run"
    proc = _cli("record", "--run-dir", str(run_dir), "--warning", "a", "--warnings-file", str(tmp_path / "w.json"))
    assert proc.returncode == 2 and "not allowed with" in proc.stderr
    assert not run_dir.exists()


def test_cli_update_halt_carries_the_wrapper_and_the_sink(tmp_path):
    run_dir = tmp_path / "skf-update-skill-RUN1"
    _cli("record", "--run-dir", str(run_dir), "--decision", payload=UPDATE_DECISION)
    _cli("record", "--run-dir", str(run_dir), "--warning", "customization_resolver_unavailable: no uv")
    proc = _cli("emit-halt", "--workflow", "skf-update-skill", "--run-dir", str(run_dir), payload=UPDATE_HALT)
    assert proc.returncode == 0, proc.stderr
    [line] = proc.stdout.splitlines()
    assert line.startswith("SKF_UPDATE_RESULT_JSON: {\"skf_update\":{\"status\":")
    env = json.loads(line[len("SKF_UPDATE_RESULT_JSON: "):])
    assert env == {"skf_update": {
        "status": "halted-for-write-failure", "skill_name": "demo", "version": "1.0.1",
        "previous_version": "1.0.0", "update_mode": "normal", "files_written": [],
        "headless_decisions": [UPDATE_DECISION], "warnings": ["customization_resolver_unavailable: no uv"],
        "error": {"phase": "merge:new-version-folder", "path": "/p/skills/demo/1.0.1",
                  "reason": "the version folder already exists"},
    }}
    assert _cli("validate", "--workflow", "skf-update-skill", payload=env).returncode == 0


def test_cli_update_line_names_the_references_it_wrote():
    """A merge or body split that wrote references/*.md files reports them as one `references` value: the
    emitter takes the payload instead of refusing it (#799)."""
    payload = {"status": "success", "skill_name": "demo", "version": "1.0.1", "previous_version": "1.0.0",
               "update_mode": "gap-driven", "files_written": ["SKILL.md", "references", "metadata.json"],
               "error": None}
    proc = _cli("emit", "--workflow", "skf-update-skill", payload=payload)
    assert proc.returncode == 0, proc.stderr
    [line] = proc.stdout.splitlines()
    env = json.loads(line[len("SKF_UPDATE_RESULT_JSON: "):])
    assert env["skf_update"]["files_written"] == ["SKILL.md", "references", "metadata.json"]
    assert _cli("validate", "--workflow", "skf-update-skill", payload=env).returncode == 0
    # a value the enum does not hold is still refused
    proc = _cli("emit", "--workflow", "skf-update-skill",
                payload={**payload, "files_written": ["SKILL.md", "references/api.md"]})
    assert proc.returncode == 1 and "references/api.md" in proc.stderr


# str.splitlines() breaks a line at each of these, and json.dumps leaves them
# raw when it keeps non-ASCII text.
LINE_BREAKS = "one\u2028two\x85three\u2029four"


def test_cli_record_then_halt_keeps_line_breaks_inside_values(tmp_path):
    run_dir = tmp_path / "skf-update-skill-RUN1"
    decision = {**UPDATE_DECISION, "reason": f"headless: {LINE_BREAKS}"}
    assert _cli("record", "--workflow", "skf-update-skill", "--run-dir", str(run_dir), "--decision",
                payload=decision).returncode == 0
    assert _cli("record", "--run-dir", str(run_dir), "--warning", f"w: {LINE_BREAKS}").returncode == 0
    for name in (mod.SINK_DECISIONS, mod.SINK_WARNINGS):
        raw = (run_dir / name).read_bytes()
        assert raw.isascii() and raw.count(b"\n") == 1, name
    proc = _cli("emit-halt", "--workflow", "skf-update-skill", "--run-dir", str(run_dir), payload=UPDATE_HALT)
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.isascii()
    [line] = proc.stdout.splitlines()
    env = json.loads(line[len("SKF_UPDATE_RESULT_JSON: "):])["skf_update"]
    assert env["headless_decisions"] == [decision]
    assert env["warnings"] == [f"w: {LINE_BREAKS}"]


def test_a_raw_line_break_in_a_sink_line_stays_in_its_line(tmp_path):
    """A sink line written by hand may hold one raw inside a string."""
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    _write_sink(run_dir, [json.dumps({"gate": "g", "note": LINE_BREAKS}, ensure_ascii=False)],
                [json.dumps(LINE_BREAKS, ensure_ascii=False)])
    decisions, warnings, problems = mod.read_sink(run_dir)
    assert decisions == [(f"{mod.SINK_DECISIONS}:1", {"gate": "g", "note": LINE_BREAKS})]
    assert warnings == [LINE_BREAKS] and problems == []


def test_workflow_lines_are_ascii_json():
    halt = {**UPDATE_HALT, "skill_name": "d\u00e9mo-\u65e5\u672c"}
    proc = _cli("emit-halt", "--workflow", "skf-update-skill", payload=halt)
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.isascii() and "d\\u00e9mo" in proc.stdout
    env = json.loads(proc.stdout[len("SKF_UPDATE_RESULT_JSON: "):])
    assert env["skf_update"]["skill_name"] == "d\u00e9mo-\u65e5\u672c"


def test_setup_line_escapes_only_the_line_breaks():
    p = _baseline_payload()
    p["ccc_exclusion_warnings"] = [f"caf\u00e9 {LINE_BREAKS}"]
    proc = _cli("emit", payload=p)
    assert proc.returncode == 0, proc.stderr
    assert "caf\u00e9 one\\u2028two\\u0085three\\u2029four" in proc.stdout
    assert _envelope_of(proc.stdout)["skf_setup"]["warnings"] == [f"caf\u00e9 {LINE_BREAKS}"]


def test_setup_emit_appends_the_sink_warnings_it_lacks(tmp_path):
    """Setup's own warnings stay as its builders made them, repeats included."""
    run_dir = tmp_path / "skf-setup-RUN1"
    run_dir.mkdir()
    _write_sink(run_dir, [], ['"qmd_daemon_stopped"', '"customization_resolver_unavailable: no uv"'])
    p = _baseline_payload()
    p["qmd_status"] = "daemon_stopped"
    p["ccc_exclusion_warnings"] = ["same", "same"]
    proc = _cli("emit", "--run-dir", str(run_dir), payload=p)
    assert proc.returncode == 0, proc.stderr
    env = _envelope_of(proc.stdout)
    assert env["skf_setup"]["warnings"] == ["same", "same", "qmd_daemon_stopped",
                                            "customization_resolver_unavailable: no uv"]
    assert mod._validate_against_schema(env, _schema()) == []
    proc = _cli("emit", payload=p)
    assert _envelope_of(proc.stdout)["skf_setup"]["warnings"] == ["same", "same", "qmd_daemon_stopped"]


def test_cli_update_halt_defaults_to_blocked():
    halt = {k: v for k, v in UPDATE_HALT.items() if k not in ("status", "path")}
    proc = _cli("emit-halt", "--workflow", "skf-update", payload=halt)
    assert proc.returncode == 0, proc.stderr
    env = json.loads(proc.stdout[len("SKF_UPDATE_RESULT_JSON: "):])["skf_update"]
    assert env["status"] == "blocked"
    assert env["error"] == {"phase": "merge:new-version-folder", "reason": "the version folder already exists"}


def test_cli_validate_rejects_an_unwrapped_update_halt_line():
    unwrapped = {"status": "blocked", "error": {"phase": "init:concurrency", "reason": "another run"}}
    proc = _cli("validate", "--workflow", "skf-update-skill", payload=unwrapped)
    assert proc.returncode == 1
    assert "missing required property 'skf_update'" in json.loads(proc.stderr)["message"]


def test_cli_update_halt_missing_required_fields_is_a_user_error():
    proc = _cli("emit-halt", "--workflow", "skf-update-skill",
                payload={"phase": "init:source-tree", "reason": "no commit"})
    assert proc.returncode == 1 and proc.stdout == ""
    assert "missing required property 'skill_name'" in json.loads(proc.stderr)["message"]


def test_cli_emit_halt_needs_a_workflow():
    proc = _cli("emit-halt", payload={"phase": "p", "reason": "r"})
    assert proc.returncode == 2 and "--workflow" in proc.stderr


def test_cli_setup_halt_through_emit_halt_matches_emit_blocked():
    payload = {"phase": "step 2:write-tools", "path": "/p/forge-tier.yaml", "reason": "Permission denied"}
    halt = _cli("emit-halt", "--workflow", "skf-init-forge", payload=payload)
    blocked = _cli("emit-blocked", payload=payload)
    assert halt.returncode == blocked.returncode == 0
    assert halt.stdout == blocked.stdout


def test_cli_stack_empty_scope_halt_exits_2():
    """Stack Skill's scope gate halts an empty headless scope with `empty-scope`, which the schema maps to 2."""
    halt = {"phase": "rank-and-confirm:scope", "halt_reason": "empty-scope", "skill_name": "acme-stack",
            "mode": "code", "reason": "Cannot proceed. No library is in scope: lodash (under 2 files)."}
    proc = _cli("emit-halt", "--workflow", "skf-create-stack-skill", payload=halt)
    assert proc.returncode == 0, proc.stderr
    env = json.loads(proc.stdout.strip()[len("SKF_STACK_RESULT_JSON: "):])
    assert (env["status"], env["exit_code"], env["halt_reason"]) == ("error", 2, "empty-scope")
    assert env["error"] == {"phase": "rank-and-confirm:scope", "reason": halt["reason"]}
    assert _cli("validate", "--workflow", "skf-create-stack-skill", payload=env).returncode == 0


def test_cli_emit_to_stderr(tmp_path):
    proc = _cli("emit-halt", "--workflow", "skf-brief-skill", "--target", "stderr",
                payload={"phase": "step-1:input", "reason": "no target", "halt_reason": "input-missing",
                         "skill_name": "demo"})
    assert proc.returncode == 0 and proc.stdout == ""
    assert proc.stderr.startswith("SKF_BRIEF_RESULT_JSON: ")


def test_installed_layout_finds_the_sibling_schemas(tmp_path):
    """Installed under _bmad/skf/scripts/, with no src/ tree above it."""
    import shutil
    scripts = tmp_path / "_bmad" / "skf" / "scripts"
    shutil.copytree(SCHEMA_PATH.parent, scripts / "schemas")
    shutil.copy2(SCRIPT_PATH, scripts / SCRIPT_PATH.name)
    proc = subprocess.run([sys.executable, str(scripts / SCRIPT_PATH.name), "emit-halt", "--workflow",
                           "skf-update-skill"], input=json.dumps(UPDATE_HALT), capture_output=True,
                          text=True, encoding="utf-8", timeout=10, cwd=tmp_path)
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.startswith("SKF_UPDATE_RESULT_JSON: ")


# ─── the docs describe the emitter and the sink ─────────────────────────────


REFS = ROOT / "skills" / "bmod-skf" / "scripts" / "shared" / "references"


def test_headless_gate_convention_describes_the_emitter_and_the_sink():
    text = (REFS / "headless-gate-convention.md").read_text(encoding="utf-8")
    for token in (mod.SINK_DECISIONS, mod.SINK_WARNINGS, "_bmad-output/.skf-run/<workflow>-<run_id>/",
                  " record ", " emit-halt ", "customization_resolver_unavailable", mod.META_KEY):
        assert token in text, token


def test_output_contract_names_what_the_emitter_stamps():
    text = (REFS / "output-contract-schema.md").read_text(encoding="utf-8")
    for token in ("result_contract", "--result-dir", '"run_id"', '"headless_decisions"', '"warnings"',
                  "-2", "result_file_write_failed", "Do not reuse"):
        assert (token in text) == (token != "Do not reuse"), token


def test_output_contract_tells_consumers_to_read_the_runs_own_line():
    """A run cut off before its emitter call (the 6.0.0 gate run that ended its turn with a subagent in the
    background), or one that could not write its result, prints no line, so the -latest copy is an earlier run's."""
    text = (REFS / "output-contract-schema.md").read_text(encoding="utf-8")
    [consumers] = [line for line in text.splitlines() if line.startswith("**Consumers (forger, CI, chained workflows):**")]
    assert ("a caller that started a run reads that run's own `SKF_<NAME>_RESULT_JSON` envelope line. A run that printed no envelope line has no "
            "result to read, whatever the process exit code: it was cut off, or could not write its result, and "
            "`{skill-name}-result-latest.json` may then describe an earlier run, so it is never read in its place.") in consumers
    assert "read from `{skill-name}-result-latest.json`" not in text and "Always present" not in text
    assert "it holds the last run whose emitter wrote this copy" in text
    # a tool that looks up a skill's last run, rather than one it started, may still read the copy
    assert "A tool that looks up the last run of a skill rather than one it started" in consumers
    # #889: a --batch run is read from its own summary event, never its -batch-latest.json copy
    assert ("Under `--batch` (skf-quick-skill, skf-create-skill), a batch's result is its `batch_summary` event and "
            "the summary file its `summary_path` names, never the `quick-skill-batch-latest.json` or "
            "`create-skill-batch-latest.json` copy: that copy holds the last batch summary written, which may be "
            "another batch's, and a batch that printed no `batch_summary` event has no batch result") in consumers


def test_docstring_names_every_envelope_block_field_and_sink_file():
    for token in (*mod.META_FIELDS, mod.SINK_DECISIONS, mod.SINK_WARNINGS, mod.HALT_STATE, *mod.PAYLOAD_ONLY_KEYS):
        assert token in mod.__doc__, token


# ─── skf-init-forge: orphan removals by name, files_written derived ──────────────


def test_unprompted_orphan_removals_name_each_collection():
    p = _baseline_payload()
    p["orphan_auto_resolution"] = {"action": "remove", "count": 3, "source": "orphan-action-flag",
                                   "removed": ["a-docs", "b-brief"], "failed": ["c-temporal"]}
    env = mod.assemble_envelope(p)
    assert env["skf_setup"]["warnings"] == [
        "orphan_auto_resolution: remove 3 orphaned collection(s) (non-interactive, orphan-action-flag)",
        "orphan_removed: a-docs", "orphan_removed: b-brief", "orphan_remove_failed: c-temporal"]
    assert mod._validate_against_schema(env, _schema()) == []


def test_a_kept_orphan_decision_names_no_collection():
    p = _baseline_payload()
    p["orphan_auto_resolution"] = {"action": "keep", "count": 2, "source": "quiet-default"}
    assert mod.assemble_envelope(p)["skf_setup"]["warnings"] == [
        "orphan_auto_resolution: keep 2 orphaned collection(s) (non-interactive, quiet-default)"]


@pytest.mark.parametrize("flags,expected", [
    ({}, ["forge-tier.yaml"]),
    # The payload's old preferences_yaml_created flag is ignored: preferences.yaml is listed only when
    # step 2's skf-seed-sidecar.py staged that it created the file (preferences_created).
    ({"preferences_yaml_created": True}, ["forge-tier.yaml"]),
    ({"settings_yml_written": True, "ccc_index": {"status": "created", "indexed_path": "/p", "file_count": 9}},
     ["forge-tier.yaml", "settings.yml", "ccc_index"]),
    ({"ccc_index": {"status": "fresh", "indexed_path": "/p", "file_count": 9}}, ["forge-tier.yaml"]),
    # #1315: what step 2's seeder wrote, folded from its staged result.
    ({"preferences_created": True}, ["forge-tier.yaml", "preferences.yaml"]),
    ({"sidecar_gitignore_added": True}, ["forge-tier.yaml", ".gitignore"]),
    ({"gitignore_updated": True}, ["forge-tier.yaml", ".gitignore"]),
    ({"preferences_created": True, "sidecar_gitignore_added": True, "gitignore_updated": True,
      "settings_yml_written": True, "ccc_index": {"status": "created", "indexed_path": "/p", "file_count": 9}},
     ["forge-tier.yaml", "preferences.yaml", "settings.yml", ".gitignore", "ccc_index"]),
], ids=["minimal", "old-prefs-flag-ignored", "settings-and-new-index", "fresh-index", "preferences-created",
        "sidecar-gitignore-line", "ccc-init-gitignore-line", "every-file"])
def test_files_written_is_derived_when_the_payload_leaves_it_out(flags, expected):
    p = {k: v for k, v in _baseline_payload().items() if k != "files_written"}
    p.update(flags)
    assert mod.assemble_envelope(p)["skf_setup"]["files_written"] == expected


def test_a_derived_files_written_is_empty_with_an_error():
    p = {k: v for k, v in _baseline_payload().items() if k != "files_written"}
    p["error"] = {"phase": "step 2:write-tools", "path": "/p/x", "reason": "r"}
    assert mod.assemble_envelope(p)["skf_setup"]["files_written"] == []


# ─── skf-init-forge: staged helper outputs ───────────────────────────────────────


GIT_BELOW = {"tool": "git", "name": "git", "version": "2.10.0", "minimum": "2.15",
             "upgrade": "Install the latest release from https://git-scm.com/downloads", "tier": None}


def _detect_output() -> dict:
    """skf-detect-tools.py's output for a Forge re-run that gained gh, on a git below its minimum."""
    return {
        "status": "ok", "version": "v1",
        "tools": {"ast_grep": {"available": True, "version": "ast-grep 0.45.3"},
                  "gh_cli": {"available": True, "version": "gh version 2.91.0 (2026-04-22)"},
                  "qmd": {"available": False, "status": "absent", "version": None},
                  "ccc": {"available": False, "daemon": None, "version": None},
                  "git": {"available": True, "version": "git version 2.10.0", "minimum": "2.15",
                          "meets_minimum": False, "below_minimum": True},
                  "security_scan": {"available": True}},
        "tools_below_minimum": [GIT_BELOW],
        "tier": {"calculated": "Forge", "detected": "Forge", "override_applied": False, "override_value": None,
                 "override_invalid": True, "override_invalid_value": "deep",
                 "override_invalid_suggestion": "Deep", "override_unsafe": False, "override_unsafe_missing": []},
        "require_tier": {"requested": "Forge+", "satisfied": False, "missing_tools": ["ccc"]},
        "prior": {"previous_tier": "Forge", "previous_detection_date": "2026-09-01T10:00:00Z",
                  "previous_tools": {"ast_grep": True, "gh_cli": False, "qmd": False, "ccc": False},
                  "previous_ccc_index_status": None, "previous_ccc_indexed_path": None,
                  "previous_ccc_last_indexed": None, "previous_ccc_staleness_threshold_hours": None,
                  "previous_ccc_file_count": None, "ccc_index_fresh": False},
        "deltas": {"tools_added": ["gh_cli"], "tools_removed": [], "tier_changed": False},
    }


# The paths --project-root, --sidecar-path and --forge-data-folder give, as a payload: report.md
# passes no payload since #1119, and these tests give the paths without the options.
REPORT_CONTEXT = {
    "project_root": "/p", "config_path": "/p/_bmad/_memory/forger-sidecar/forge-tier.yaml",
    "forge_data_folder": "/p/forge-data", "orphan_auto_resolution": None, "error": None,
}
CLASSIFIED = {"status": "ok", "version": "v1", "live_names": ["a-docs"], "healthy": ["a-docs"],
              "orphaned": [], "orphaned_paths": {}, "stale": [], "foreign_filtered_count": 0,
              "foreign_filtered_sample": []}
# skf-merge-ccc-exclusions.py --build-index's result, as its --result-to file holds it.
# skf-seed-sidecar.py's result on a first run, as step 2 stages it (#1315).
SEED_RESULT = {"status": "ok", "preferences": "created",
               "preferences_path": "/p/_bmad/_memory/forger-sidecar/preferences.yaml",
               "gitignore": "added", "gitignore_path": "/p/.gitignore"}
CCC_RESULT = {"status": "ok", "version": "v2", "written": True, "patterns_added": 3, "patterns_removed": 1,
              "gitignore_updated": True, "warnings": ["add /.cocoindex_code/ to the .gitignore at the project root"],
              "effective_patterns": ["**/_bmad", "skills"], "index_action": "index",
              "index": {"status": "created", "indexed_path": "/p", "last_indexed": "2026-10-01T10:00:00+00:00",
                        "file_count": 12, "failed_reason": None}}


def _stage(run_dir: Path, detect=None, classify=None, clean_stale=None, ccc=None, remove=None, seed=None) -> Path:
    """A setup run folder: each helper output given (a string is written as it is)."""
    run_dir.mkdir(parents=True, exist_ok=True)
    for name, value in ((mod.STAGED_DETECT, detect), (mod.STAGED_CLASSIFY, classify),
                        (mod.STAGED_CLEAN_STALE, clean_stale), (mod.STAGED_CCC, ccc),
                        (mod.STAGED_REMOVE, remove), (mod.STAGED_SEED, seed)):
        if value is not None:
            (run_dir / name).write_text(value if isinstance(value, str) else json.dumps(value), encoding="utf-8")
    return run_dir


@pytest.mark.parametrize("seed,expected", [
    (SEED_RESULT, (True, True)),
    ({**SEED_RESULT, "preferences": "kept", "gitignore": "covered"}, (False, False)),
    ({**SEED_RESULT, "preferences": "kept", "gitignore": "not-applicable", "gitignore_path": None}, (False, False)),
    (None, (False, False)),
], ids=["first-run", "re-run", "sidecar-elsewhere", "seeder-failed"])
def test_fold_staged_reads_what_the_sidecar_seeder_wrote(seed, expected):
    """#1315: step 2 stages skf-seed-sidecar.py's result, so the envelope and banner name what it wrote."""
    folded = mod.fold_staged({}, {mod.STAGED_SEED: seed})
    assert (folded["preferences_created"], folded["sidecar_gitignore_added"]) == expected
    assert "preferences_created" not in mod.fold_staged({}, {}), "no staged file leaves the payload's own"


def test_fold_staged_takes_every_detector_field_from_the_file():
    folded = mod.fold_staged({"tier": "Deep", "qmd_status": "healthy", "tools": {}},
                             {mod.STAGED_DETECT: _detect_output()})
    assert (folded["tier"], folded["previous_tier"]) == ("Forge", "Forge")
    assert folded["tools"]["gh_cli"] == {"available": True, "version": "gh version 2.91.0 (2026-04-22)"}
    assert folded["previous_tools"] == {"ast_grep": True, "gh_cli": False, "qmd": False, "ccc": False}
    assert (folded["tier_override_invalid"], folded["tier_override_invalid_value"],
            folded["tier_override_invalid_suggestion"]) == (True, "deep", "Deep")
    assert folded["tier_override_active"] is False and folded["tier_override_unsafe"] is False
    assert folded["tier_override_unsafe_missing"] == []
    assert (folded["require_tier_satisfied"], folded["require_tier_failure_missing"]) == (False, ["ccc"])
    assert folded["require_tier"] == "Forge+"
    assert folded["qmd_status"] == "absent"
    assert folded["tools_below_minimum"] == [GIT_BELOW]


def test_a_first_run_detector_output_reads_as_no_previous_tools():
    detect = _detect_output()
    detect["prior"].update(previous_tier=None, previous_tools={})
    folded = mod.fold_staged({}, {mod.STAGED_DETECT: detect})
    assert folded["previous_tier"] is None and folded["previous_tools"] is None


@pytest.mark.parametrize("classify,result,healthy", [
    (CLASSIFIED, "completed", 1),
    ({**CLASSIFIED, "healthy": []}, "completed", 0),
    (None, "qmd_unavailable", 0),
], ids=["classified", "none-healthy", "classifier-failed"])
def test_fold_staged_reads_the_qmd_classification(classify, result, healthy):
    folded = mod.fold_staged({}, {mod.STAGED_CLASSIFY: classify})
    assert (folded["hygiene_result"], folded["hygiene_healthy"]) == (result, healthy)


def test_fold_staged_reads_the_registry_cleanup():
    folded = mod.fold_staged({}, {mod.STAGED_CLEAN_STALE: {"qmd_removed": ["x-docs"],
                                                           "ccc_removed": ["/gone", "/old"], "wrote": True}})
    assert (folded["hygiene_stale_cleaned"], folded["ccc_registry_stale_cleaned"],
            folded["ccc_registry_stale_removed"]) == (1, 2, ["/gone", "/old"])
    failed = mod.fold_staged({}, {mod.STAGED_CLEAN_STALE: None})
    assert (failed["hygiene_stale_cleaned"], failed["ccc_registry_stale_cleaned"],
            failed["ccc_registry_stale_removed"]) == (0, 0, [])


def test_fold_staged_reads_the_ccc_result_and_keeps_its_notes_verbatim():
    """The W2 handoff: the merge helper's result passes by file, so no step
    binds or re-types written, patterns_added, patterns_removed,
    gitignore_updated or warnings, and each note stays as the helper wrote it."""
    folded = mod.fold_staged({}, {mod.STAGED_CCC: CCC_RESULT})
    assert (folded["settings_yml_written"], folded["settings_yml_patterns_added"],
            folded["settings_yml_patterns_removed"], folded["gitignore_updated"]) == (True, 3, 1, True)
    assert folded["ccc_exclusion_warnings"] == ["add /.cocoindex_code/ to the .gitignore at the project root"]
    assert folded["ccc_index"] == {"status": "created", "indexed_path": "/p", "file_count": 12}
    assert folded["ccc_indexing_failed_reason"] is None
    env = mod.assemble_envelope({**_baseline_payload(), **folded})["skf_setup"]
    assert "add /.cocoindex_code/ to the .gitignore at the project root" in env["warnings"]


@pytest.mark.parametrize("result,reason", [
    ({"status": "error", "message": "settings.yml is not a mapping"}, "settings.yml is not a mapping"),
    (None, "the ccc settings helper returned no result"),
    ({**CCC_RESULT, "index": {"status": "failed", "indexed_path": None, "last_indexed": None,
                              "file_count": None, "failed_reason": "ccc index exited 1: daemon down"}},
     "ccc index exited 1: daemon down"),
], ids=["helper-error", "empty-file", "index-failed"])
def test_fold_staged_reads_a_failed_ccc_preparation(result, reason):
    folded = mod.fold_staged({}, {mod.STAGED_CCC: result})
    assert folded["ccc_index"]["status"] == "failed"
    assert folded["ccc_indexing_failed_reason"] == reason
    env = mod.assemble_envelope({**_baseline_payload(), **folded})["skf_setup"]
    assert f"ccc_indexing_failed: {reason}" in env["warnings"]
    if result is None or result["status"] == "error":
        assert (folded["settings_yml_written"], folded["settings_yml_patterns_added"],
                folded["settings_yml_patterns_removed"], folded["gitignore_updated"],
                folded["ccc_exclusion_warnings"]) == (False, 0, 0, False, [])


def test_no_ccc_result_leaves_the_index_none():
    folded = mod.fold_staged({}, {mod.STAGED_DETECT: _detect_output()})
    assert "ccc_index" not in folded and "settings_yml_written" not in folded
    env = mod.assemble_envelope({**folded, "config_path": "/p/x", "error": None})["skf_setup"]
    assert env["ccc_index"] == {"status": "none", "indexed_path": None, "file_count": None}
    assert env["files_written"] == ["forge-tier.yaml"]


def test_a_missing_ccc_result_with_ccc_available_reads_as_a_failed_index():
    """Step 1b runs the helper whenever ccc is available, so no result file
    means it wrote nothing (a usage error, or a call its host stopped)."""
    detect = _detect_output()
    detect["tools"]["ccc"] = {"available": True, "daemon": "healthy", "version": "0.2.41"}
    folded = mod.fold_staged({}, {mod.STAGED_DETECT: detect})
    assert folded["ccc_index"] == {"status": "failed", "indexed_path": None, "file_count": None}
    assert folded["ccc_indexing_failed_reason"] == mod.CCC_NO_RESULT
    env = mod.assemble_envelope({**folded, "config_path": "/p/x", "error": None})["skf_setup"]
    assert env["ccc_index"]["status"] == "failed"
    assert f"ccc_indexing_failed: {mod.CCC_NO_RESULT}" in env["warnings"]
    assert env["files_written"] == ["forge-tier.yaml"]


ORPHANS = {**CLASSIFIED, "orphaned": ["a-brief", "b-docs", "c-temporal"]}


@pytest.mark.parametrize("staged,removed,kept,trail", [
    ({mod.STAGED_CLASSIFY: ORPHANS}, 0, 3, {"action": "keep", "source": "quiet-default", "count": 3}),
    ({mod.STAGED_CLASSIFY: ORPHANS,
      mod.STAGED_REMOVE: {"status": "ok", "removed": ["a-brief", "b-docs"], "failed": ["c-temporal"], "errors": {}}},
     2, 1, {"action": "remove", "source": "orphan-action-flag", "count": 3, "removed": ["a-brief", "b-docs"],
            "failed": ["c-temporal"]}),
    ({mod.STAGED_CLASSIFY: ORPHANS, mod.STAGED_REMOVE: None}, 0, 3,
     {"action": "remove", "source": "orphan-action-flag", "count": 3, "removed": [],
      "failed": ["a-brief", "b-docs", "c-temporal"]}),
], ids=["kept", "removed", "removal-printed-nothing"])
def test_fold_staged_counts_the_orphans_and_fills_the_audit_trail(staged, removed, kept, trail):
    """remove-orphans stages what it deleted: setup's payload names only the
    decision, and the emitter fills the count and the names."""
    decision = {key: trail[key] for key in ("action", "source")}
    folded = mod.fold_staged({"orphan_auto_resolution": decision}, staged)
    assert (folded["hygiene_orphaned_removed"], folded["hygiene_orphaned_kept"]) == (removed, kept)
    assert folded["orphan_auto_resolution"] == trail


def test_an_interactive_orphan_decision_stays_null():
    folded = mod.fold_staged({"orphan_auto_resolution": None},
                             {mod.STAGED_CLASSIFY: ORPHANS,
                              mod.STAGED_REMOVE: {"status": "ok", "removed": ["a-brief"], "failed": []}})
    assert folded["orphan_auto_resolution"] is None
    assert (folded["hygiene_orphaned_removed"], folded["hygiene_orphaned_kept"]) == (1, 0)


def test_read_staged_tells_a_failed_helper_from_one_that_never_ran(tmp_path):
    _stage(tmp_path / "run", detect=_detect_output(), classify="")
    staged = mod.read_staged(tmp_path / "run")
    assert staged[mod.STAGED_DETECT]["tier"]["calculated"] == "Forge"
    assert staged[mod.STAGED_CLASSIFY] is None
    assert mod.STAGED_CLEAN_STALE not in staged
    assert mod.read_staged(None) == {} and mod.read_staged(tmp_path / "missing") == {}


def test_read_staged_tolerates_a_byte_order_mark(tmp_path):
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    (run_dir / mod.STAGED_DETECT).write_bytes(b"\xef\xbb\xbf" + json.dumps(_detect_output()).encode("utf-8"))
    assert mod.read_staged(run_dir)[mod.STAGED_DETECT]["tier"]["calculated"] == "Forge"


def _cli_in(args, stdin: str):
    return subprocess.run([sys.executable, str(SCRIPT_PATH), *args], input=stdin, capture_output=True,
                          text=True, encoding="utf-8", timeout=10)


def test_emit_from_staged_files_matches_the_hand_built_payload(tmp_path):
    """The envelope is unchanged: staging moves only where its values come from."""
    detect = _detect_output()
    run_dir = _stage(tmp_path / "skf-setup-RUN", detect=detect, classify=CLASSIFIED,
                     clean_stale={"qmd_removed": [], "ccc_removed": ["/gone"], "wrote": True})
    staged = _cli_in(["emit", "--run-dir", str(run_dir)], json.dumps(REPORT_CONTEXT))
    assert staged.returncode == 0, staged.stderr
    full = {**REPORT_CONTEXT, "tier": "Forge", "previous_tier": "Forge", "tools": detect["tools"],
            "ccc_index": {"status": "none", "indexed_path": None, "file_count": None},
            "previous_tools": detect["prior"]["previous_tools"], "tier_override_active": False,
            "tier_override_invalid": True, "tier_override_invalid_value": "deep",
            "tier_override_invalid_suggestion": "Deep", "tier_override_unsafe": False,
            "tier_override_unsafe_missing": [], "require_tier_satisfied": False,
            "require_tier_failure_missing": ["ccc"], "qmd_status": "absent",
            "tools_below_minimum": [GIT_BELOW],
            "ccc_registry_stale_removed": ["/gone"], "files_written": ["forge-tier.yaml"]}
    rc, stdout, stderr = _run_emit(full)
    assert rc == 0, stderr
    assert staged.stdout == stdout
    env = _envelope_of(stdout)
    assert mod._validate_against_schema(env, _schema()) == []
    env = env["skf_setup"]
    assert env["status"] == "tier_failure" and env["tools_added"] == ["gh_cli"]
    assert "tier_override_invalid: deep (did you mean Deep?)" in env["warnings"]
    assert "ccc_registry_stale_removed: /gone" in env["warnings"]
    assert "tool_below_minimum: git 2.10.0 (minimum 2.15)" in env["warnings"]


def test_emit_reads_every_value_from_the_staged_files(tmp_path):
    """A Deep run with ccc whose step 4 payload holds only the paths, the
    orphan decision and a null error: every other value comes from a file."""
    detect = _detect_output()
    detect["tools"]["ccc"] = {"available": True, "daemon": "healthy", "version": "0.2.41"}
    detect["require_tier"] = {"requested": None, "satisfied": None, "missing_tools": []}
    run_dir = _stage(tmp_path / "skf-setup-RUN", detect=detect, classify=ORPHANS, ccc=CCC_RESULT,
                     remove={"status": "ok", "removed": ["a-brief", "b-docs", "c-temporal"], "failed": [],
                             "errors": {}},
                     clean_stale={"qmd_removed": [], "ccc_removed": [], "wrote": False}, seed=SEED_RESULT)
    context = {**REPORT_CONTEXT, "orphan_auto_resolution": {"action": "remove", "source": "orphan-action-flag"}}
    done = _cli_in(["emit", "--run-dir", str(run_dir)], json.dumps(context))
    assert done.returncode == 0, done.stderr
    env = _envelope_of(done.stdout)
    assert mod._validate_against_schema(env, _schema()) == []
    env = env["skf_setup"]
    assert env["status"] == "success"
    assert env["files_written"] == ["forge-tier.yaml", "preferences.yaml", "settings.yml", ".gitignore", "ccc_index"]
    assert env["ccc_index"] == {"status": "created", "indexed_path": "/p", "file_count": 12}
    assert env["warnings"][-4:] == [
        "orphan_auto_resolution: remove 3 orphaned collection(s) (non-interactive, orphan-action-flag)",
        "orphan_removed: a-brief", "orphan_removed: b-docs", "orphan_removed: c-temporal"]
    assert "add /.cocoindex_code/ to the .gitignore at the project root" in env["warnings"]
    banner = _cli_in(["render-report", "--run-dir", str(run_dir)], json.dumps(context))
    assert banner.returncode == 0, banner.stderr
    for line in ("  3 orphaned collection(s) removed", "  indexed this run, semantic discovery ready",
                 "  - add /.cocoindex_code/ to the .gitignore at the project root",
                 "  - .cocoindex_code/settings.yml: /p/.cocoindex_code/settings.yml (3 SKF exclusion pattern(s) "
                 "merged, 1 stale SKF pattern(s) removed)",
                 "  - preferences.yaml: /p/_bmad/_memory/forger-sidecar/preferences.yaml (created from Skill Forge's "
                 "defaults)",
                 "  - .gitignore: /p/.gitignore (`_bmad/_memory/` added)",
                 "  - .cocoindex_code/ ccc index: 12 files indexed"):
        assert line in banner.stdout.splitlines(), line


# ─── skf-init-forge: FORGE STATUS banner (render-report) ─────────────────────────


TIER_RULES = ROOT / "skills" / "bmod-skf" / "scripts" / "shared" / "references" / "tier-rules.md"
MERGE_HELPER = ROOT / "skills" / "bmod-skf" / "scripts" / "skf-merge-ccc-exclusions.py"
# The banner template render_report follows. report.md no longer holds it:
# the step displays what the script prints, and these tests keep the two in step.
BANNER_TEMPLATE = ROOT / "test" / "fixtures" / "setup-report" / "forge-status-template.txt"
COPY = mod.load_tier_rules(TIER_RULES)
RULE = "═" * 39

AST = {"available": True, "version": "ast-grep 0.45.3"}
GH = {"available": True, "version": "gh version 2.91.0 (2026-04-22)"}
QMD = {"available": True, "status": "healthy", "version": "qmd 2.8.3 (facd35e)"}
CCC = {"available": True, "daemon": "healthy", "version": None}
NO_AST = {"available": False, "version": None}
NO_GH = {"available": False, "version": None}
NO_QMD = {"available": False, "status": "absent", "version": None}
NO_CCC = {"available": False, "daemon": None, "version": None}


def _probes(ast=AST, gh=GH, qmd=NO_QMD, ccc=NO_CCC) -> dict:
    return {"ast_grep": ast, "gh_cli": gh, "qmd": qmd, "ccc": ccc}


def _banner_payload(**over) -> dict:
    """A same-tier Forge re-run with ast-grep and gh, and nothing else to report."""
    payload = {**REPORT_CONTEXT, "ccc_index": {"status": "none", "indexed_path": None, "file_count": None},
               "settings_yml_written": False, "settings_yml_patterns_added": 0, "settings_yml_patterns_removed": 0,
               "gitignore_updated": False, "ccc_exclusion_warnings": [], "ccc_indexing_failed_reason": None,
               "hygiene_orphaned_removed": 0, "hygiene_orphaned_kept": 0,
               "tier": "Forge", "previous_tier": "Forge", "tools": _probes(),
               "previous_tools": {"ast_grep": True, "gh_cli": True, "qmd": False, "ccc": False},
               "tier_override_active": False, "tier_override_invalid": False, "tier_override_unsafe": False,
               "require_tier_satisfied": None, "qmd_status": "absent", "hygiene_result": "skipped"}
    payload.update(over)
    return payload


def _banner(**over) -> list[str]:
    return mod.render_report(_banner_payload(**over), COPY)


def _ccc(daemon="healthy", index="fresh", count=None, **over) -> dict:
    """A same-tier Forge+ re-run with ccc (ast-grep, gh and ccc)."""
    return {"tier": "Forge+", "previous_tier": "Forge+",
            "tools": _probes(ccc={"available": True, "daemon": daemon, "version": None}),
            "previous_tools": {"ast_grep": True, "gh_cli": True, "qmd": False, "ccc": True},
            "ccc_index": {"status": index, "indexed_path": "/p" if index in ("fresh", "created") else None,
                          "file_count": count}, **over}


def _hygiene(**counts) -> dict:
    return {"hygiene_result": "completed", "hygiene_healthy": 2, **counts}


def _empty(cause=None) -> dict:
    """Completed hygiene with one empty collection, a-docs, of `cause` (None: no cause entry)."""
    return _hygiene(hygiene_empty=1, hygiene_empty_collections=["a-docs"],
                    hygiene_empty_causes={"a-docs": cause} if cause else {})


# The embedder ccc indexes with, as skf-merge-ccc-exclusions.py reads it from global_settings.yml.
VOYAGE = {"provider": "litellm", "model": "voyage/voyage-4-large", "local": False}
LOCAL = {"provider": "sentence-transformers", "model": "Snowflake/snowflake-arctic-embed-xs", "local": True}
QUICK = {"tier": "Quick", "previous_tier": "Quick", "tools": _probes(ast=NO_AST, gh=NO_GH),
         "previous_tools": {"ast_grep": False, "gh_cli": False, "qmd": False, "ccc": False}}
DEEP = {"tier": "Deep", "previous_tier": "Deep", "tools": _probes(qmd=QMD), "qmd_status": "healthy",
        "previous_tools": {"ast_grep": True, "gh_cli": True, "qmd": True, "ccc": False}}
GAINED_GH = {"previous_tools": {"ast_grep": True, "gh_cli": False, "qmd": False, "ccc": False}}
LOST_GH = {"tools": _probes(gh=NO_GH)}


def _below(tool: str, name: str, version: str, minimum: str, upgrade: str, tier=None) -> dict:
    """One entry of skf-detect-tools.py's tools_below_minimum."""
    return {"tool": tool, "name": name, "version": version, "minimum": minimum, "upgrade": upgrade, "tier": tier}


AST_BELOW = _below("ast_grep", "ast-grep", "0.42.2", "0.45.3", "npm install -g @ast-grep/cli@latest", "Forge")
# A tier tool below its minimum is installed, and reads unavailable, as the detector reports it.
QUICK_OLD_AST = {**QUICK, "tools": _probes(ast={"available": False, "version": "ast-grep 0.42.2"}, gh=NO_GH),
                 "tools_below_minimum": [AST_BELOW]}
OLD_CCC = {"tools": _probes(ccc={"available": False, "daemon": "healthy", "version": "0.1.0"}),
           "tools_below_minimum": [_below("ccc", "ccc", "0.1.0", "0.2", "uv tool upgrade cocoindex-code", "Forge+")]}
OLD_GH = {"tools": _probes(gh={"available": False, "version": "gh version 2.10.0"}),
          "tools_below_minimum": [_below("gh_cli", "gh", "2.10.0", "2.40",
                                         "Install the latest release from https://cli.github.com", "Deep")]}
OLD_QMD = {"qmd_status": "daemon_stopped",
           "tools_below_minimum": [_below("qmd", "qmd", "1.0.0", "2.0", "bun install -g @tobilu/qmd@latest", "Deep")]}
TIER_MISS = {"require_tier": "Forge+", "require_tier_satisfied": False, "require_tier_failure_missing": ["ccc"]}
# A same-tier Forge re-run with ccc installed: a tier_override, or ccc without a usable ast-grep at Quick.
FORGE_WITH_CCC = {"tier": "Forge", "previous_tier": "Forge"}

# One case per `{if ...}` of the FORGE STATUS template (BANNER_TEMPLATE), in
# the template's order: the condition as the template writes it, the payload
# changes that make it hold, the changes that make it fail, and the line the
# banner shows only when it holds.
BANNER_CASES = [
    ("no tools are available and ast-grep is not below its minimum", QUICK, QUICK_OLD_AST,
     '  (none yet, see "Climb to next tier" below)'),
    ("no tools are available and ast-grep is below its minimum", QUICK_OLD_AST, QUICK,
     '  (none yet, see "Tool upgrades" below)'),
    ("a tool is below its minimum", {"tools_below_minimum": [GIT_BELOW]}, {}, "  Tool upgrades:"),
    ("calculated_tier is not Deep and a hint below holds", {}, QUICK_OLD_AST, "  Climb to next tier:"),
    ("not tools.ast_grep and ast-grep is not below its minimum", QUICK, QUICK_OLD_AST,
     "  - Install ast-grep (https://ast-grep.github.io): unlocks AST-backed code analysis (Forge tier)"),
    ("tools.ast_grep and not tools.ccc and ccc is not below its minimum", {}, OLD_CCC,
     "  - Install cocoindex-code (https://github.com/cocoindex-io/cocoindex-code): adds semantic-guided "
     "precision compilation (Forge+ tier)"),
    ("tools.ast_grep and not tools.gh_cli and gh is not below its minimum", LOST_GH, OLD_GH,
     "  - Install GitHub CLI (https://cli.github.com): required for Deep tier (cross-repository synthesis)"),
    ('tools.ast_grep and not tools.qmd and qmd_status is "absent"', {}, {"qmd_status": "daemon_stopped"},
     "  - Install qmd (https://github.com/tobi/qmd): required for Deep tier (knowledge search)"),
    ('tools.ast_grep and not tools.qmd and qmd_status is "daemon_stopped" and qmd is not below its minimum',
     {"qmd_status": "daemon_stopped"}, OLD_QMD,
     "  - Start the qmd daemon (already installed): run `qmd start` (or your distribution's qmd service "
     "command) to unlock Deep tier (knowledge search)"),
    ('tools.ccc and ccc_daemon is "error"', _ccc(daemon="error"), _ccc(),
     "  - The ccc daemon is reporting errors: run `ccc doctor` to diagnose. CCC index will fail until resolved"),
    ('hygiene_result is "completed"', _hygiene(), {}, "  QMD Registry:"),
    ("hygiene_healthy, hygiene_empty and hygiene_pending are all 0",
     _hygiene(hygiene_healthy=0),
     _hygiene(hygiene_healthy=0, hygiene_empty=1, hygiene_empty_collections=["a-docs"]),
     "  QMD Registry: empty. Collections are created automatically when you run /skf-create-skill."),
    ("hygiene_healthy, hygiene_empty or hygiene_pending is above 0",
     _hygiene(hygiene_healthy=0, hygiene_pending=1, hygiene_pending_collections=["c-brief"]),
     _hygiene(hygiene_healthy=0), "  0 collection(s) healthy"),
    ("hygiene_empty > 0", _hygiene(hygiene_empty=2, hygiene_empty_collections=["a-docs", "b-temporal"]), _hygiene(),
     "  2 registered collection(s) hold no indexed files, so Deep-tier searches find nothing in them: a-docs, "
     "b-temporal"),
    ('an empty name\'s cause is "folder missing"', _empty("folder missing"), _empty("folder present"),
     "  Folder missing: a-docs. Re-indexing cannot refill a collection whose folder is gone: run "
     "`qmd collection remove <name>` for each, and the next Deep-tier setup drops its registry entry"),
    ('an empty name\'s cause is "folder present"', _empty("folder present"), _empty("folder missing"),
     "  Folder present: a-docs. When the folder holds files its pattern matches (as after a reset index), run "
     "`qmd update` (it re-indexes every collection on this machine and empties any whose folder is gone), then "
     "`qmd embed -c <name>`; when it holds none, run `qmd collection remove <name>`"),
    ('an empty name\'s cause is "folder in another project"', _empty("folder in another project"),
     _empty("folder missing"),
     "  Folder in another project: a-docs. QMD's index is shared by every project on this machine, so setup "
     "leaves them to the project that owns the folder"),
    ('an empty name\'s cause is "folder unknown" (or it has none)', _empty(), _empty("folder missing"),
     "  Folder unknown: a-docs. `qmd collection show <name>` gives each one's folder. When that folder is gone "
     "or holds no file its pattern matches, re-indexing cannot refill it: run `qmd collection remove <name>`, "
     "and the next Deep-tier setup drops its registry entry"),
    ('an empty name\'s cause is "folder unknown" (or it has none)', _empty("folder unknown"),
     _empty("folder present"),
     "  When the folder does hold such files, run `qmd update` (it re-indexes every collection on this "
     "machine and empties any whose folder is gone), then `qmd embed -c <name>`"),
    ("hygiene_pending > 0", _hygiene(hygiene_pending=1, hygiene_pending_collections=["c-brief"]), _hygiene(),
     "  1 registered collection(s) still marked pending, since neither the workflow that marked them nor setup "
     "could confirm them (QMD's listing gives no file count, the `qmd embed -c <name>` setup ran did not finish, "
     "or setup's embed budget left no time for it): c-brief. "
     "Re-embed each one with `qmd embed -c <name>`, or run /skf-brief-skill again for c-brief. The mark clears "
     "only once QMD's listing gives a file count and that embed finishes, so a qmd that lists bare names keeps it "
     "until you upgrade qmd"),
    ("hygiene_orphaned_removed > 0", _hygiene(hygiene_orphaned_removed=2), _hygiene(),
     "  2 orphaned collection(s) removed"),
    ("hygiene_orphaned_kept > 0", _hygiene(hygiene_orphaned_kept=3), _hygiene(),
     "  3 orphaned collection(s) kept"),
    ("hygiene_stale_cleaned > 0", _hygiene(hygiene_stale_cleaned=1), _hygiene(),
     "  1 stale QMD registry entry/entries cleaned"),
    ("hygiene_pending_cleared > 0",
     _hygiene(hygiene_pending_cleared=1, hygiene_pending_cleared_collections=["d-brief"]), _hygiene(),
     "  1 collection(s) no longer marked pending, since QMD now lists files for them and their embed finished: "
     "d-brief"),
    ("ccc_registry_stale_cleaned > 0", {"ccc_registry_stale_cleaned": 2}, {"ccc_registry_stale_cleaned": 0},
     "  CCC Registry: 2 stale entry/entries cleaned"),
    ('hygiene_result is "qmd_unavailable"', {"hygiene_result": "qmd_unavailable"}, {},
     "  QMD Registry: skipped (qmd unavailable; if the daemon is stopped, `qmd start` restores it)."),
    ("tools.ccc is true", _ccc(), {}, "  CCC Index:"),
    ('ccc_index_result is "fresh"', _ccc(), _ccc(index="created", count=5),
     "  up to date, semantic discovery ready"),
    ('ccc_index_result is "created"', _ccc(index="created", count=5), _ccc(),
     "  indexed this run, semantic discovery ready"),
    ("ccc_index_tier_unused is true", _ccc(**FORGE_WITH_CCC, index="none", ccc_index_tier_unused=True),
     _ccc(index="skipped"),
     "  not used at Forge tier, so setup ran no `ccc init` and built no index; Forge+ and Deep tiers use it"),
    ('ccc_index_result is "skipped" and ccc_index_deferred is false and ccc_index_held is false '
     'and ccc_index_tier_unused is false',
     _ccc(index="skipped"), _ccc(**FORGE_WITH_CCC, index="skipped", ccc_index_tier_unused=True),
     "  skipped (--ccc-skip-index). Run `/skf-init-forge` without --ccc-skip-index to build or refresh the "
     "index when you're ready"),
    ('ccc_index_result is "skipped" and ccc_index_deferred is true', _ccc(index="skipped", ccc_index_deferred=True),
     _ccc(index="skipped"),
     "  skipped (--require-tier not met). The next `/skf-init-forge` run that meets the required tier builds or "
     "refreshes the index"),
    ('ccc_index_result is "skipped" and ccc_index_held is true', _ccc(index="skipped", ccc_index_held=True),
     _ccc(index="skipped"),
     "  skipped at your choice before the first index. The next `/skf-init-forge` run asks again; the first ccc "
     "search, from any SKF workflow or your own `ccc` use, builds it without asking"),
    ('ccc_index_result is "failed"', _ccc(index="failed", ccc_indexing_failed_reason="daemon down"), _ccc(),
     "  indexing failed, semantic discovery unavailable this session (daemon down)"),
    ('ccc_embedder.provider is not "sentence-transformers"', _ccc(ccc_embedder=VOYAGE), _ccc(ccc_embedder=LOCAL),
     "  Embedder: litellm voyage/voyage-4-large. ccc sends the chunks of every file it indexes to this embedder, "
     "which can be a hosted API; to keep the code on this machine, name a sentence-transformers model in ccc's "
     "global_settings.yml"),
    ('ccc_index_estimate >= 1000 and ccc_index_result is "created"',
     _ccc(index="created", count=2096, ccc_index_estimate=2095),
     _ccc(index="created", count=999, ccc_index_estimate=999),
     "  First index: about 2095 files, embedded this run. To drop folders from it, add them to exclude_patterns in "
     ".cocoindex_code/settings.yml, then run `ccc index` in the project root"),
    ('ccc_index_estimate >= 1000 and ccc_index_result is "failed"',
     _ccc(index="failed", ccc_index_estimate=2095, ccc_indexing_failed_reason="ccc index timed out"),
     _ccc(index="skipped", ccc_index_estimate=2095),
     "  First index: about 2095 files; the build failed this run, and part of it may already be embedded. To leave "
     "folders out of the next build, add them to exclude_patterns in .cocoindex_code/settings.yml"),
    ('ccc_index_estimate >= 1000 and ccc_index_result is "skipped"',
     _ccc(index="skipped", ccc_index_estimate=2095), _ccc(index="created", count=2096, ccc_index_estimate=2095),
     "  First index: about 2095 files, not built yet. To leave folders out of it, add them to exclude_patterns in "
     ".cocoindex_code/settings.yml before the index is built (the next `/skf-init-forge` run, or the first ccc "
     "search, from any SKF workflow or your own `ccc` use)"),
    ("ccc_exclusion_warnings is non-empty", _ccc(ccc_exclusion_warnings=["a note"]), _ccc(),
     "  CCC exclusion notes:"),
    ("preferences_created is true", {"preferences_created": True}, {"preferences_created": False},
     "  - preferences.yaml: /p/_bmad/_memory/forger-sidecar/preferences.yaml (created from Skill Forge's defaults)"),
    ("settings_yml_written is true", {"settings_yml_written": True, "settings_yml_patterns_added": 3}, {},
     "  - .cocoindex_code/settings.yml: /p/.cocoindex_code/settings.yml (3 SKF exclusion pattern(s) merged)"),
    ("settings_yml_patterns_removed > 0",
     {"settings_yml_written": True, "settings_yml_patterns_added": 3, "settings_yml_patterns_removed": 2},
     {"settings_yml_written": True, "settings_yml_patterns_added": 3},
     "  - .cocoindex_code/settings.yml: /p/.cocoindex_code/settings.yml (3 SKF exclusion pattern(s) merged, "
     "2 stale SKF pattern(s) removed)"),
    ("gitignore_updated is true", {"gitignore_updated": True}, {},
     "  - .gitignore: /p/.gitignore (`/.cocoindex_code/` added by `ccc init`)"),
    ("sidecar_gitignore_added is true", {"sidecar_gitignore_added": True}, {"gitignore_updated": True},
     "  - .gitignore: /p/.gitignore (`_bmad/_memory/` added)"),
    ('ccc_index_result is "created"', _ccc(index="created", count=42), _ccc(),
     "  - .cocoindex_code/ ccc index: 42 files indexed"),
    ("tier_override is active", {"tier_override_active": True}, {},
     "  Note: Tier override active (set in preferences.yaml)"),
    ("tier_override_invalid is true", {"tier_override_invalid": True, "tier_override_invalid_value": "deep"}, {},
     '  Note: tier_override value "deep" in preferences.yaml is not valid.'),
    ("tier_override_invalid_suggestion is non-null",
     {"tier_override_invalid": True, "tier_override_invalid_value": "deep",
      "tier_override_invalid_suggestion": "Deep"},
     {"tier_override_invalid": True, "tier_override_invalid_value": "xyz"},
     '        Did you mean "Deep"?'),
    ("tier_override_unsafe is true",
     {"tier_override_unsafe": True, "tier_override_unsafe_missing": ["gh", "qmd"]}, {},
     "  Warning: tier_override is forcing Forge but the underlying tool prerequisites are not satisfied."),
    ("{previous_tier} is null", {"previous_tier": None, "previous_tools": None}, {},
     "  Initial detection: Forge tier established."),
    ("{tier_changed} is true",
     {"previous_tier": "Quick", "previous_tools": {"ast_grep": False, "gh_cli": True, "qmd": False, "ccc": False}},
     {}, "  " + COPY["upgrade"].replace("{previous}", "Quick").replace("{current}", "Forge")
     .replace("{newly available tool(s)}", "ast-grep")),
    ("{tier_changed} is false and {tools_added} is empty and {tools_removed} is empty and {previous_tier} "
     "is non-null", {}, {"previous_tier": None, "previous_tools": None},
     "  " + COPY["same"].replace("{current}", "Forge")),
    ('settings_yml_written is false and ccc_index_result is "fresh"',
     _ccc(), _ccc(settings_yml_written=True),
     "  Your ccc settings were left untouched, and the ccc index was already current."),
    ('settings_yml_written is false and ccc_index_result is "skipped" and ccc_index_deferred is false '
     'and ccc_index_held is false and ccc_index_tier_unused is false',
     _ccc(index="skipped"), _ccc(**FORGE_WITH_CCC, index="skipped", ccc_index_tier_unused=True),
     "  Your ccc settings were left untouched; the ccc index was not checked (--ccc-skip-index)."),
    ("{tier_changed} is false and ({tools_added} or {tools_removed} is non-empty) and {previous_tier} "
     "is non-null", GAINED_GH, {}, "  Tier unchanged: Forge."),
    ("{tools_added} non-empty", GAINED_GH, LOST_GH, "  Newly detected: gh."),
    ("ccc was added and tier is Deep", {**DEEP, "tools": _probes(qmd=QMD, ccc=CCC)},
     {**_ccc(), "previous_tools": {"ast_grep": True, "gh_cli": True, "qmd": False, "ccc": False}},
     "  Newly detected: ccc. ccc enhances Deep tier transparently."),
    ("a tool in {tools_removed} is not below its minimum", LOST_GH, OLD_GH,
     "  No longer detected: gh. Re-install to restore those capabilities."),
    ("require_tier_satisfied is false", TIER_MISS, {}, "  REQUIRED TIER NOT MET"),
]


def test_the_pending_line_names_the_workflow_that_marked_each_collection():
    """item1-rest F2: Create Skill marks its -temporal, -docs and -extraction
    collections pending too, so the advice names each one's own workflow."""
    text = "\n".join(_banner(**_hygiene(hygiene_pending=4, hygiene_pending_collections=[
        "a-brief", "lib-temporal", "lib-extraction", "b-brief"])))
    assert ("or run /skf-brief-skill again for a-brief, b-brief, or /skf-create-skill again for lib-temporal, "
            "lib-extraction. The mark clears") in text
    assert "or run /skf-create-skill again for lib-docs. The mark" in "\n".join(_banner(
        **_hygiene(hygiene_pending=1, hygiene_pending_collections=["lib-docs"])))


def _case_id(n: int, condition: str) -> str:
    return f"{n:02d}-" + re.sub(r"[^a-z0-9]+", "-", condition.lower()).strip("-")[:48]


@pytest.mark.parametrize("condition,holds,fails,line", BANNER_CASES,
                         ids=[_case_id(n, case[0]) for n, case in enumerate(BANNER_CASES)])
def test_banner_line_shows_exactly_when_its_condition_holds(condition, holds, fails, line):
    assert line in _banner(**holds), condition
    assert line not in _banner(**fails), condition


def _template_lines() -> list[str]:
    """The FORGE STATUS template, one string per line."""
    return BANNER_TEMPLATE.read_text(encoding="utf-8").strip("\n").splitlines()


def _tokens(text: str) -> list[tuple[str, str]]:
    """Split a template line into ("text", ...) and ("token", <inside of a {...}, nested braces kept>)."""
    out, i = [], 0
    while i < len(text):
        if text[i] != "{":
            j = text.find("{", i)
            j = len(text) if j < 0 else j
            out.append(("text", text[i:j]))
            i = j
            continue
        depth, j = 0, i
        while True:
            depth += {"{": 1, "}": -1}.get(text[j], 0)
            j += 1
            if depth == 0:
                break
        out.append(("token", text[i + 1:j - 1]))
        i = j
    return out


def _is_if(line: str) -> bool:
    return line.strip().startswith(("{if ", "{end if}"))


def _template_entries() -> list[tuple[str, str]]:
    """(condition, the template line it shows) for every `{if ...}`, in template order.

    `{if C: T}` shows T in its own line; `{if C:}` alone on a line opens a
    block whose first line other than a rule is what it shows; `{if C:} T`
    and a condition inside a line show that line.
    """
    lines = _template_lines()
    entries = []
    for n, line in enumerate(lines):
        tokens = _tokens(line.strip())
        for kind, value in tokens:
            if kind != "token" or not value.startswith("if "):
                continue
            condition, _, shown = value[3:].partition(":")
            if not shown.strip() and len(tokens) == 1:
                line = next(later for later in lines[n + 1:]
                            if later.strip() and not _is_if(later) and later.strip() != RULE)
            entries.append((condition, line))
    return entries


def _shown(line: str, condition: str) -> str:
    """A regex for what a template line shows when `condition` holds.

    Placeholders match any text, the text of any other condition in the
    line is optional, and a space matches any run of spaces.
    """
    out, opened = [], []
    for kind, value in _tokens(re.sub(r"\s+", " ", line)):
        if kind == "text":
            out.append(re.escape(value).replace("\\ ", "\\s*"))
        elif value == "end if":
            out.append(")" if opened.pop() else ")?")
        elif value.startswith("if "):
            cond, _, text = value[3:].partition(":")
            text = text.strip()
            if not text:
                out.append("(?:")
                opened.append(cond == condition)
                continue
            if len(text) > 1 and text[0] == text[-1] == '"':
                text = text[1:-1]
            out.append(f"(?:{_shown(text, condition)})" + ("" if cond == condition else "?"))
        else:
            out.append(".+?")
    out += [")" if required else ")?" for required in reversed(opened)]
    return "".join(out)


def test_every_template_condition_has_its_case_in_template_order():
    """The template is what render-report prints: 59 conditions, a case for each."""
    entries = _template_entries()
    assert len(entries) == 59
    assert [condition for condition, _ in entries] == [case[0] for case in BANNER_CASES]
    assert "{headless_mode}" not in "\n".join(_template_lines())


def test_each_case_line_is_the_template_line_of_its_condition():
    """A wording change on either side, in report.md or in the script, fails here or above."""
    for (condition, line), case in zip(_template_entries(), BANNER_CASES):
        expected = " ".join(case[3].split())
        assert re.fullmatch(_shown(line, condition), expected), (condition, line, expected)


def _wild(text: str) -> str:
    return ".+?".join(re.escape(part) for part in re.split(r"\{[^{}]*\}", text))


def _copy_pattern(message: str, cut: str | None = None) -> str:
    """A tier-rules.md message with its placeholders as any text; past `cut` it may stop."""
    head, sep, tail = message.partition(cut) if cut else (message, "", "")
    return _wild(head + sep) + (f"(?:{_wild(tail)})?" if sep else "")


# What a descriptive template token stands for.
DESCRIBED = {
    "tier capability description from tier-rules.md":
        "(?:" + "|".join(re.escape(COPY[tier]) for tier in mod.VALID_TIERS) + ")",
    "appropriate upgrade/downgrade message from tier-rules.md, naming no tool below its minimum":
        "(?:" + "|".join(_copy_pattern(COPY[key], "{current}.") for key in ("upgrade", "downgrade")) + ")",
    "same-tier message from tier-rules.md": _copy_pattern(COPY["same"]),
}
# The more specific prefix first: the first one a `{for each ...}` line starts with wins.
FOR_EACH = {"for each tool below its minimum": r"- Upgrade \S+ \S+ to \S+ or newer(?: \(.+?\))?(?: to use the \S+ tier)?",
            "for each tool ": r"- (?:ast-grep|gh|qmd|ccc)(?: .+)?", "for each entry ": r"- .+"}


def _template_text(text: str) -> str:
    """A regex for a template line's text: a placeholder is any text, and an
    inline `{if C: T}` or `{if C:}...{end if}` may be left out."""
    parts, opened = [], []
    for kind, value in _tokens(text):
        if kind == "text":
            parts.append(re.escape(value))
        elif value == "end if":
            start = opened.pop()
            parts[start:] = ["(?:" + "".join(parts[start:]) + ")?"]
        elif value.startswith("if ") and value.endswith(":"):
            opened.append(len(parts))
        elif value.startswith("if "):
            shown = value[3:].partition(":")[2].strip()
            if len(shown) > 1 and shown[0] == shown[-1] == '"':
                shown = shown[1:-1]
            parts.append(f"(?:{_template_text(shown)})?")
        else:
            parts.append(DESCRIBED.get(value, ".+?"))
    assert not opened, text
    return "".join(parts)


def _template_pattern() -> tuple[str, list[str]]:
    """The whole template as one regex over a banner's non-blank lines (runs
    of spaces collapsed), and the regex of each line it can print.

    A `{if C:}` line opens a block that may be left out: an indented one runs
    to its `{end if}`, one at the left margin to the end of its paragraph. A
    line led by `{if C: T}` or `{if C:} T` may be left out, and a
    `{for each ...}` line repeats.
    """
    whole, lines, depth, paragraph = [], [], 0, False
    for raw in [*_template_lines(), ""]:
        line = " ".join(raw.split())
        tokens = _tokens(line)
        kind, value = tokens[0] if tokens else ("text", "")
        if not line:
            if paragraph:
                whole.append(")?")
                paragraph = False
        elif kind == "token" and value == "end if":
            depth -= 1
            whole.append(")?")
        elif kind == "token" and value.startswith("if ") and value.endswith(":") and len(tokens) == 1:
            if raw.startswith("{"):
                paragraph = True
            else:
                depth += 1
            whole.append("(?:")
        else:
            each = next((p for prefix, p in FOR_EACH.items() if kind == "token" and value.startswith(prefix)), None)
            if each:
                body, repeat = each, "*"
            elif kind == "token" and value.startswith("if "):
                assert value.endswith(":") or len(tokens) == 1, line
                shown = line[len(value) + 2:] if value.endswith(":") else value[3:].partition(":")[2]
                body, repeat = _template_text(shown.strip()), "?"
            else:
                body, repeat = _template_text(line), ""
            lines.append(body)
            whole.append(f"(?:{body}\n){repeat}")
    assert depth == 0 and not paragraph
    return "".join(whole), lines


def _banners() -> list[list[str]]:
    """The banner for each payload a case makes its condition hold or fail with, and a first Deep run."""
    first_deep = dict(tier="Deep", previous_tier=None, previous_tools=None, qmd_status="healthy",
                      tools=_probes(qmd=QMD, ccc=CCC), settings_yml_written=True,
                      ccc_index={"status": "created", "indexed_path": "/p", "file_count": 1},
                      settings_yml_patterns_added=6, gitignore_updated=True, hygiene_result="completed",
                      hygiene_healthy=0, hygiene_orphaned_kept=23)
    return [_banner(**over) for case in BANNER_CASES for over in case[1:3]] + [_banner(**first_deep)]


def test_every_banner_line_is_a_template_line_in_template_order():
    """Unconditional and continuation lines too: a wording change in any line
    of the template, or in any line the script prints, fails here."""
    whole, lines = _template_pattern()
    shown = []
    for banner in _banners():
        text = "".join(" ".join(line.split()) + "\n" for line in banner if line.strip())
        assert re.fullmatch(whole, text), text
        shown += text.splitlines()
    for line in lines:
        assert any(re.fullmatch(line, printed) for printed in shown), f"no banner prints {line!r}"


def test_a_first_deep_run_renders_the_whole_banner():
    lines = _banner(tier="Deep", previous_tier=None, previous_tools=None, qmd_status="healthy",
                    tools=_probes(qmd=QMD, ccc=CCC),
                    ccc_index={"status": "created", "indexed_path": "/p", "file_count": 1},
                    settings_yml_written=True, settings_yml_patterns_added=6,
                    gitignore_updated=True, hygiene_result="completed", hygiene_healthy=0,
                    hygiene_orphaned_kept=23)
    assert lines == [
        RULE, "  FORGE STATUS", RULE, "",
        "  Tier:  Deep", f"  {COPY['Deep']}", "",
        "  Tools Detected:", "  - ast-grep 0.45.3", "  - gh 2.91.0 (2026-04-22)", "  - qmd 2.8.3 (facd35e)",
        "  - ccc (daemon healthy)", "",
        "  QMD Registry: empty. Collections are created automatically when you run /skf-create-skill.",
        "  23 orphaned collection(s) kept", "",
        "  CCC Index:", "  indexed this run, semantic discovery ready", "",
        "  Files written this run:",
        "  - forge-tier.yaml: /p/_bmad/_memory/forger-sidecar/forge-tier.yaml",
        "  - /p/forge-data/ (directory ensured)",
        "  - .cocoindex_code/settings.yml: /p/.cocoindex_code/settings.yml (6 SKF exclusion pattern(s) merged)",
        "  - .gitignore: /p/.gitignore (`/.cocoindex_code/` added by `ccc init`)",
        "  - .cocoindex_code/ ccc index: 1 files indexed", "",
        "  Initial detection: Deep tier established.", "",
        RULE, "  Forge ready. Deep tier active.", RULE, "",
        mod.NEXT_STEPS,
    ]


def test_the_banner_prints_one_qmd_registry_heading():
    """#1315: a completed hygiene with no healthy, empty or pending collection
    printed "QMD Registry:" and "0 collection(s) healthy", then a second
    "QMD Registry: empty." heading. The empty heading is now the block's only
    one, and what hygiene removed, kept or cleaned follows under it."""
    for banner in _banners():
        headings = [line for line in banner if line.startswith("  QMD Registry")]
        assert len(headings) <= 1, headings
    lines = _banner(**_hygiene(hygiene_healthy=0, hygiene_orphaned_removed=1, hygiene_orphaned_kept=2,
                                hygiene_stale_cleaned=3))
    start = lines.index("  QMD Registry: empty. Collections are created automatically when you run /skf-create-skill.")
    assert lines[start + 1:start + 5] == ["  1 orphaned collection(s) removed", "  2 orphaned collection(s) kept",
                                          "  3 stale QMD registry entry/entries cleaned", ""]
    assert "  0 collection(s) healthy" not in lines


@pytest.mark.parametrize("key,probe,daemon,line", [
    ("ast_grep", AST, None, "  - ast-grep 0.45.3"),
    ("gh_cli", GH, None, "  - gh 2.91.0 (2026-04-22)"),
    ("qmd", {"available": True, "version": "2.0.1"}, None, "  - qmd 2.0.1"),
    ("qmd", {"available": True, "version": None}, None, "  - qmd"),
    ("gh_cli", True, None, "  - gh"),
    ("ccc", {"available": True, "daemon": "error"}, "error", "  - ccc (daemon error)"),
    ("ccc", {"available": True, "daemon": "healthy", "version": "0.2.41"}, "healthy", "  - ccc 0.2.41 (daemon healthy)"),
    ("ccc", True, None, "  - ccc"),
], ids=["ast-grep", "gh-version-word", "bare-version", "no-version", "bool-shape", "ccc-daemon", "ccc-uv-version",
        "ccc-bool"])
def test_tools_detected_lines(key, probe, daemon, line):
    assert mod._tool_line(key, probe, daemon) == line


def test_a_tier_change_names_the_tools_that_changed_or_stops_after_one_sentence():
    lost_ccc = _banner(previous_tier="Forge+",
                       previous_tools={"ast_grep": True, "gh_cli": True, "qmd": False, "ccc": True})
    assert "  " + COPY["downgrade"].replace("{previous}", "Forge+").replace("{current}", "Forge").replace(
        "{tool}", "ccc") in lost_ccc
    # A tier_override moved the tier, so no tool changed and there is none to name.
    assert "  Tier changed from Deep to Forge." in _banner(previous_tier="Deep", tier_override_active=True)
    assert "  Tier upgraded from Quick to Forge." in _banner(previous_tier="Quick", tier_override_active=True)


# ─── skf-init-forge: tools below their minimum version ───────────────────────────


def test_each_tool_below_its_minimum_is_a_warning_and_no_envelope_field_changes():
    p = _baseline_payload()
    p["tools_below_minimum"] = [AST_BELOW, GIT_BELOW]
    env = mod.assemble_envelope(p)
    assert env["skf_setup"]["warnings"] == ["tool_below_minimum: ast-grep 0.42.2 (minimum 0.45.3)",
                                            "tool_below_minimum: git 2.10.0 (minimum 2.15)"]
    assert mod._validate_against_schema(env, _schema()) == []
    # `cost` is the one field the run stamps (run_emit), never setup's own payload.
    assert set(env["skf_setup"]) == set(_schema()["properties"]["skf_setup"]["properties"]) - {"cost"}


def test_a_tier_tool_below_its_minimum_reads_false_in_the_envelope(tmp_path):
    """The detector reports it unavailable, so it counts toward no tier and the
    envelope's tools say false, as they do for a stopped qmd."""
    detect = _detect_output()
    detect["tools"]["ast_grep"] = {"available": False, "version": "ast-grep 0.42.2", "minimum": "0.45.3",
                                   "meets_minimum": False, "below_minimum": True}
    detect["tools_below_minimum"] = [AST_BELOW, GIT_BELOW]
    detect["tier"].update(calculated="Quick", detected="Quick")
    detect["require_tier"] = {"requested": "Forge", "satisfied": False, "missing_tools": ["ast-grep"]}
    run_dir = _stage(tmp_path / "skf-setup-RUN", detect=detect)
    proc = _cli_in(["emit", "--run-dir", str(run_dir)], json.dumps(REPORT_CONTEXT))
    assert proc.returncode == 0, proc.stderr
    env = _envelope_of(proc.stdout)
    assert mod._validate_against_schema(env, _schema()) == []
    env = env["skf_setup"]
    assert env["status"] == "tier_failure" and env["tier"] == "Quick" and env["tools"]["ast_grep"] is False
    # The tool no longer counts, so a re-run lists it as removed; the banner, not the envelope, says why.
    assert env["tools_removed"] == ["ast_grep"]
    assert env["warnings"][-3:] == ["tool_below_minimum: ast-grep 0.42.2 (minimum 0.45.3)",
                                    "tool_below_minimum: git 2.10.0 (minimum 2.15)",
                                    "require_tier_failed: missing ast-grep"]


@pytest.mark.parametrize("tool,line", [
    (AST_BELOW, "  - Upgrade ast-grep 0.42.2 to 0.45.3 or newer (npm install -g @ast-grep/cli@latest) "
                "to use the Forge tier"),
    (GIT_BELOW, "  - Upgrade git 2.10.0 to 2.15 or newer "
                "(Install the latest release from https://git-scm.com/downloads)"),
    ({**GIT_BELOW, "upgrade": None}, "  - Upgrade git 2.10.0 to 2.15 or newer"),
], ids=["tier-tool", "warn-only", "no-upgrade-text"])
def test_tool_upgrade_lines(tool, line):
    lines = _banner(tools_below_minimum=[tool])
    assert lines[lines.index("  Tool upgrades:") + 1] == line


def test_the_upgrade_block_shows_at_every_tier_even_deep():
    """Climb to next tier renders only below Deep, and a ccc on Deep still needs its line."""
    old_ccc = _below("ccc", "ccc", "0.1.0", "0.2", "uv tool upgrade cocoindex-code", "Forge+")
    lines = _banner(**DEEP, tools_below_minimum=[old_ccc])
    assert "  Climb to next tier:" not in lines
    assert "  - Upgrade ccc 0.1.0 to 0.2 or newer (uv tool upgrade cocoindex-code) to use the Forge+ tier" in lines
    assert lines.index("  Tools Detected:") < lines.index("  Tool upgrades:")


def test_a_tool_that_dropped_below_its_minimum_is_not_called_no_longer_detected():
    # Forge to Quick: ast-grep still answers, but below its minimum it counts toward no tier.
    downgraded = _banner(**{**QUICK_OLD_AST, "previous_tier": "Forge",
                            "previous_tools": {"ast_grep": True, "gh_cli": False, "qmd": False, "ccc": False}})
    assert "  Tier changed from Forge to Quick." in downgraded
    assert not any("no longer detected" in line.lower() for line in downgraded)
    assert '  (none yet, see "Tool upgrades" below)' in downgraded
    assert not any(line.startswith("  - Install ast-grep") for line in downgraded)
    # Same tier: the delta block keeps its first line and names no tool.
    same = _banner(**OLD_GH)
    assert "  Tier unchanged: Forge." in same
    assert not any("No longer detected" in line for line in same)
    assert "  - Upgrade gh 2.10.0 to 2.40 or newer (Install the latest release from https://cli.github.com) " \
           "to use the Deep tier" in same
    # A tool that is really gone is still named next to one below its minimum.
    both = _banner(tools=_probes(ast={"available": False, "version": "ast-grep 0.42.2"}, gh=NO_GH),
                   tools_below_minimum=[AST_BELOW], tier="Quick")
    assert "  Tier changed from Forge to Quick. gh no longer detected. Run the tool's installation to restore " \
           "capabilities." in both


def test_the_required_tier_block_ends_the_banner():
    lines = _banner(**{**DEEP, **TIER_MISS, "require_tier_failure_missing": ["ast-grep", "ccc"]})
    assert lines[-10:] == [
        RULE, "  REQUIRED TIER NOT MET", RULE, "",
        "  Required:  Forge+", "  Detected:  Deep", "  Missing:   ast-grep, ccc", "",
        "  Install or upgrade the missing tool(s) and re-run, or relax `--require-tier`.", RULE,
    ]
    assert lines[-12] == mod.NEXT_STEPS
    # Deep can miss Forge+ (Deep does not need ccc): the block points at no Climb section.
    assert "  Climb to next tier:" not in lines
    assert "  REQUIRED TIER NOT MET" not in _banner(**DEEP)


def test_the_required_tier_comes_from_the_staged_detector_output(tmp_path):
    run_dir = _stage(tmp_path / "skf-setup-RUN", detect=_detect_output())
    proc = _cli_in(["render-report", "--run-dir", str(run_dir), "--tier-rules", str(TIER_RULES)],
                   json.dumps(REPORT_CONTEXT))
    assert proc.returncode == 0, proc.stderr
    lines = proc.stdout.splitlines()
    for line in ("  Tool upgrades:", "  Required:  Forge+", "  Detected:  Forge", "  Missing:   ccc"):
        assert line in lines, line


def _placeholder_refusal() -> str:
    """The refusal skf-merge-ccc-exclusions.py itself writes for a value that holds a placeholder."""
    spec = importlib.util.spec_from_file_location("skf_merge_ccc_exclusions", MERGE_HELPER)
    merge = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(merge)
    kept, refusal = merge.validate_config_value("skills_output_folder", "{output_folder}/skills")
    assert kept is None and refusal
    return refusal


def test_exclusion_notes_show_as_the_helper_wrote_them():
    # #1315: the merge helper names the project root in words, so the banner
    # shows each note as the envelope holds it and resolves nothing. A
    # `{project-root}` a note quotes (from ccc or git output) stays as written.
    refusal = _placeholder_refusal()
    assert "{project-root}" not in refusal and "project-root placeholder" in refusal
    notes = ["add /.cocoindex_code/ to the .gitignore at the project root", refusal,
             "ccc init failed in /elsewhere", "ccc init: {project-root} is not a folder"]
    lines = _banner(**_ccc(ccc_exclusion_warnings=notes))
    for note in notes:
        assert f"  - {note}" in lines, note
    assert not hasattr(mod, "PLACEHOLDER_REFUSAL")


def test_a_failure_reason_on_several_lines_stays_on_its_banner_line():
    lines = _banner(**_ccc(index="failed", ccc_indexing_failed_reason="ccc index failed:\n  daemon down\n"))
    assert "  indexing failed, semantic discovery unavailable this session (ccc index failed: daemon down)" in lines


def test_the_banner_takes_the_hygiene_counts_from_the_staged_outputs():
    payload = mod.fold_staged(_banner_payload(hygiene_result="skipped"),
                              {mod.STAGED_CLASSIFY: CLASSIFIED,
                               mod.STAGED_CLEAN_STALE: {"qmd_removed": ["x-docs"], "ccc_removed": ["/gone"]}})
    lines = mod.render_report(payload, COPY)
    for line in ("  QMD Registry:", "  1 collection(s) healthy", "  1 stale QMD registry entry/entries cleaned",
                 "  CCC Registry: 1 stale entry/entries cleaned"):
        assert line in lines, line


def test_tier_rules_copy_is_read_from_its_file():
    assert set(COPY) == {"Quick", "Forge", "Forge+", "Deep", "upgrade", "downgrade", "same"}
    assert COPY["Quick"].startswith("Quick tier active.") and not COPY["Quick"].endswith('"')
    assert "{previous}" in COPY["upgrade"] and "{current}" in COPY["same"]
    assert mod.TIER_RULES_FILE.resolve() == TIER_RULES.resolve()


def test_tier_rules_without_one_of_its_headings_is_a_user_error(tmp_path, capsys):
    broken = tmp_path / "tier-rules.md"
    broken.write_text(TIER_RULES.read_text(encoding="utf-8").replace("### Same", "### Unchanged"),
                      encoding="utf-8")
    with pytest.raises(SystemExit) as exc:
        mod.load_tier_rules(broken)
    assert exc.value.code == 1 and "Same" in capsys.readouterr().err
    with pytest.raises(SystemExit) as exc:
        mod.load_tier_rules(tmp_path / "missing.md")
    assert exc.value.code == 1


def test_cli_render_report_reads_the_run_folder(tmp_path):
    run_dir = _stage(tmp_path / "skf-setup-RUN", detect=_detect_output(), classify=CLASSIFIED,
                     clean_stale={"qmd_removed": ["x-docs"], "ccc_removed": [], "wrote": True})
    proc = _cli_in(["render-report", "--run-dir", str(run_dir), "--tier-rules", str(TIER_RULES)],
                   json.dumps(REPORT_CONTEXT))
    assert proc.returncode == 0, proc.stderr
    lines = proc.stdout.splitlines()
    for line in ("  - gh 2.91.0 (2026-04-22)", '        Did you mean "Deep"?', "  1 collection(s) healthy",
                 "  1 stale QMD registry entry/entries cleaned", "  Newly detected: gh."):
        assert line in lines, line
    # The detector output misses --require-tier=Forge+, so the tier-miss block ends the banner.
    assert lines[0] == RULE and lines[-1] == RULE and lines[-9] == "  REQUIRED TIER NOT MET"
    assert mod.NEXT_STEPS in lines


def test_cli_render_report_finds_the_tier_copy_in_an_installed_project(tmp_path):
    """Installed under _bmad/skf/, with references/ beside scripts/ in shared/."""
    import shutil
    scripts = tmp_path / "_bmad" / "skf" / "scripts"
    shutil.copytree(SCHEMA_PATH.parent, scripts / "schemas")
    shutil.copy2(SCRIPT_PATH, scripts / SCRIPT_PATH.name)
    references = tmp_path / "_bmad" / "skf" / "scripts" / "shared" / "references"
    references.mkdir(parents=True)
    shutil.copy2(TIER_RULES, references / TIER_RULES.name)
    proc = subprocess.run([sys.executable, str(scripts / SCRIPT_PATH.name), "render-report"],
                          input=json.dumps(_banner_payload()), capture_output=True, text=True,
                          encoding="utf-8", timeout=10, cwd=tmp_path)
    assert proc.returncode == 0, proc.stderr
    assert f"  {COPY['Forge']}" in proc.stdout.splitlines()


@pytest.mark.parametrize("args,payload,needle", [
    (["--tier-rules", "does-not-exist.md"], _banner_payload(), "tier copy"),
    ([], _banner_payload(tier="Sparkle"), "tier must be one of"),
], ids=["missing-tier-copy", "bad-tier"])
def test_cli_render_report_refuses_what_it_cannot_render(tmp_path, args, payload, needle):
    proc = subprocess.run([sys.executable, str(SCRIPT_PATH), "render-report", *args],
                          input=json.dumps(payload), capture_output=True, text=True, encoding="utf-8",
                          timeout=10, cwd=tmp_path)
    assert proc.returncode == 1 and proc.stdout == ""
    assert needle in json.loads(proc.stderr)["message"]


# ─── emit-blocked: the payload from options, the reason from stderr ──────────


def _blocked(*args: str, stdin: bytes = b"") -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(SCRIPT_PATH), "emit-blocked", *args], input=stdin,
                          capture_output=True, timeout=10)


def _blocked_envelope(done: subprocess.CompletedProcess) -> dict:
    assert done.returncode == 0, done.stderr.decode("utf-8", "replace")
    env = _envelope_of(done.stdout.decode("utf-8"))
    assert mod._validate_against_schema(env, _schema()) == []
    return env["skf_setup"]


# A failed helper's stderr, as `2>` saved it: uv's own lines may come first.
STDERR_CASES = [
    (b'{"status": "error", "message": "Permission denied: /p/forge-tier.yaml"}\n',
     "Permission denied: /p/forge-tier.yaml"),
    (b'Installed 1 package in 3ms\n{"status":"error","message":"two\\nlines   and \\"quotes\\""}\n',
     'two lines and "quotes"'),
    (b'{\n  "status": "error",\n  "message": "pretty printed"\n}\n', "pretty printed"),
    (b"\nmkdir: cannot create directory: Read-only file system\nsecond line\n",
     "mkdir: cannot create directory: Read-only file system"),
    (b'{"status": "error"}\nTraceback (most recent call last):\n', '{"status": "error"}'),
    (b"", mod.NO_STDERR_MESSAGE),
    (b"\xef\xbb\xbf\xff bad byte\n", "\ufffd bad byte"),
]


@pytest.mark.parametrize("raw,message", STDERR_CASES,
                         ids=["json", "uv-lines-first", "pretty-json", "first-line", "json-without-message",
                              "empty", "bom-and-bad-byte"])
def test_stderr_from_takes_the_message_on_one_line(tmp_path, raw, message):
    err = tmp_path / "write-tools.err"
    err.write_bytes(raw)
    env = _blocked_envelope(_blocked("--phase", "step 2:write-tools", "--path", "/p/forge-tier.yaml",
                                     "--reason", "Setup cannot proceed: <message>", "--stderr-from", str(err)))
    assert env["error"] == {"phase": "step 2:write-tools", "path": "/p/forge-tier.yaml",
                            "reason": f"Setup cannot proceed: {message}"}
    assert env["config_path"] == "/p/forge-tier.yaml" and env["status"] == "blocked"


def test_stderr_from_dash_reads_the_pipe():
    env = _blocked_envelope(_blocked("--phase", "on-activation:run-folder", "--reason",
                                     "Setup cannot proceed: the run folder could not be created: <message>",
                                     "--stderr-from", "-", stdin=b"mkdir: /p/_bmad-output: Not a directory\n"))
    assert env["error"] == {"phase": "on-activation:run-folder", "path": "<n/a>",
                            "reason": "Setup cannot proceed: the run folder could not be created: "
                                      "mkdir: /p/_bmad-output: Not a directory"}


def test_a_stderr_file_that_is_gone_reads_as_no_message(tmp_path):
    env = _blocked_envelope(_blocked("--phase", "step 1:detect-tools", "--reason", "failed: <message>",
                                     "--stderr-from", str(tmp_path / "missing.err")))
    assert env["error"]["reason"] == f"failed: {mod.NO_STDERR_MESSAGE}"


def test_options_and_a_typed_payload_build_the_same_envelope():
    """The On Activation halts still pipe JSON until they switch to the options."""
    payload = {"phase": "step 3:helper-missing", "reason": "Setup cannot proceed: x was not found.",
               "path": "/p/_bmad/skf/scripts/x.py"}
    typed = _blocked_envelope(_blocked(stdin=json.dumps(payload).encode("utf-8")))
    options = _blocked_envelope(_blocked("--phase", payload["phase"], "--reason", payload["reason"],
                                         "--path", payload["path"]))
    assert typed == options


@pytest.mark.parametrize("args,needle", [
    (("--reason", "r"), "need --phase"),
    (("--stderr-from", "-"), "need --phase"),
    (("--customization-resolver-unavailable", "r"), "need --phase"),
    (("--phase", "p"), "must be non-empty"),
    (("--phase", "p", "--reason", "no placeholder", "--stderr-from", "-"), "<message>"),
    (("--phase", "p", "--reason", "x <message>"), "needs --stderr-from"),
], ids=["reason-alone", "stderr-alone", "resolver-alone", "no-reason", "no-placeholder", "placeholder-unfilled"])
def test_emit_blocked_refuses_options_it_cannot_use(args, needle):
    done = _blocked(*args)
    assert done.returncode == 1 and done.stdout == b""
    assert needle in json.loads(done.stderr)["message"]


@pytest.mark.parametrize("value,warning", [
    ('resolve_customization.py: "tomllib"\n  missing', 'customization_resolver_unavailable: resolve_customization.py: '
                                                       '"tomllib" missing'),
    ("  ", None),
], ids=["reason", "blank"])
def test_a_halt_after_the_resolver_carries_its_warning(value, warning):
    """A halt after On Activation's resolver failed still says the overrides were not applied."""
    env = _blocked_envelope(_blocked("--phase", "step 2:write-tools", "--reason", "Setup cannot proceed: x",
                                     "--customization-resolver-unavailable", value))
    assert env["warnings"] == ([warning] if warning else [])
    piped = {"phase": "step 2:write-tools", "reason": "Setup cannot proceed: x",
             "customization_resolver_unavailable": " ".join(value.split()) or None}
    assert _blocked_envelope(_blocked(stdin=json.dumps(piped).encode("utf-8")))["warnings"] == env["warnings"]


def test_stderr_message_is_documented():
    doc = mod.__doc__
    for token in ("--phase, --reason and --path", "--stderr-from", "`<message>`", "`(no error message)`",
                  "with no --stderr-from is refused", "--customization-resolver-unavailable"):
        assert token in doc, token
    assert mod.STDERR_MESSAGE == "<message>" and mod.NO_STDERR_MESSAGE == "(no error message)"


# ─── emit and render-report: the run's paths from the project ───────────────


PREFLIGHT_PATH = ROOT / "skills" / "bmod-skf" / "scripts" / "skf-preflight.py"


_v7_spec = importlib.util.spec_from_file_location(
    "v7_project", ROOT / "test" / "fixtures" / "bmad-v7" / "v7_project.py")
v7 = importlib.util.module_from_spec(_v7_spec)
_v7_spec.loader.exec_module(v7)


def _project(tmp_path: Path, skf: dict) -> Path:
    """A BMAD v7 project whose [modules.skf] table is `skf`, read through BMAD's resolver."""
    return v7.make_v7_project(tmp_path / "project", skf=skf)


def _preflight_config(project: Path) -> dict:
    """The `config` skf-preflight.py prints, whose folders setup's On Activation binds."""
    pytest.importorskip("yaml")
    spec_pf = importlib.util.spec_from_file_location("skf_preflight_paths", PREFLIGHT_PATH)
    preflight = importlib.util.module_from_spec(spec_pf)
    spec_pf.loader.exec_module(preflight)
    # BMAD's resolver also reads the skill records under HOME: keep this machine's out.
    home = project.parent / "home"
    home.mkdir(exist_ok=True)
    with mock.patch.dict(os.environ, {"HOME": str(home), "USERPROFILE": str(home)}):
        return preflight.run_preflight(str(project), allow_missing_sidecar=True)["config"]


def _path_options(project: Path) -> list[str]:
    """The path options report.md passes, filled in with what activation bound."""
    config = _preflight_config(project)
    return ["--project-root", str(project), "--sidecar-path", config["sidecar_path_resolved"],
            "--forge-data-folder", config["forge_data_folder_resolved"]]


# [modules.skf] as `bmad setup skf` and a hand edit in _bmad/custom/config.toml leave it: relative and
# {project-root} values, a placeholder left in, an empty value.
CONFIGS = [
    ({"skills_output_folder": "skills", "forge_data_folder": "forge-data",
      "sidecar_path": "_bmad/_memory/forger-sidecar", "ides": ["claude-code"]}, "relative-values"),
    ({"forge_data_folder": "{project-root}/forge-data", "sidecar_path": "{project-root}/_bmad/_memory/forger-sidecar"},
     "bmad-setup"),
    ({"forge_data_folder": "{project-root}/data/forge", "sidecar_path": "_bmad/_memory/forger-sidecar"},
     "moved-forge-data"),
    ({"forge_data_folder": "{project-root}/{output_folder}/forge", "sidecar_path": "_bmad/_memory/forger-sidecar"},
     "placeholder-left-in-forge-data"),
    ({"forge_data_folder": "", "sidecar_path": "_bmad/_memory/forger-sidecar"}, "empty-forge-data"),
]


@pytest.mark.parametrize("config", [c for c, _ in CONFIGS], ids=[i for _, i in CONFIGS])
def test_the_paths_are_the_folders_preflight_resolved(tmp_path, config):
    """The emitter reads no config: config_path is the forge-tier.yaml in the
    sidecar folder activation bound from skf-preflight.py, and forge_data_folder
    that folder too, whatever form the [modules.skf] values take."""
    project = _project(tmp_path, config)
    expected = _preflight_config(project)
    paths = mod.setup_paths(*_path_options(project)[1::2])
    assert paths["project_root"] == Path(expected["project_root"]).as_posix()
    assert paths["config_path"] == (Path(expected["sidecar_path_resolved"]) / "forge-tier.yaml").as_posix()
    if expected["forge_data_folder_resolved"]:
        assert paths["forge_data_folder"] == Path(expected["forge_data_folder_resolved"]).as_posix()
    else:
        assert "forge_data_folder" not in paths


def test_setup_paths_join_a_relative_folder_to_the_project_root(tmp_path):
    root = tmp_path.resolve()
    paths = mod.setup_paths(str(tmp_path), "_bmad/_memory/forger-sidecar", "forge-data")
    assert paths == {"project_root": root.as_posix(),
                     "config_path": (root / "_bmad" / "_memory" / "forger-sidecar" / "forge-tier.yaml").as_posix(),
                     "forge_data_folder": (root / "forge-data").as_posix()}
    assert mod.setup_paths(str(tmp_path), None, None) == {"project_root": root.as_posix()}


@pytest.mark.parametrize("args", [(None, "/p/sidecar", None), (None, None, "/p/forge-data"), ("/p", " ", None)],
                         ids=["sidecar-without-root", "forge-data-without-root", "empty-sidecar"])
def test_setup_paths_refuse_what_they_cannot_place(args):
    with pytest.raises(SystemExit) as exc:
        mod.setup_paths(*args)
    assert exc.value.code == 1
    assert mod.setup_paths(None, None, None) == {}


def test_emit_and_render_report_derive_the_paths_the_payload_no_longer_carries(tmp_path):
    """determinism-2: report.md stages no path, so no escaping rule and no repair retry."""
    project = _project(tmp_path, CONFIGS[1][0])
    run_dir = _stage(project / "_bmad-output" / ".skf-run" / "skf-setup-RUN", detect=_detect_output())
    payload = json.dumps({"orphan_auto_resolution": None, "customization_resolver_unavailable": None,
                          "error": None})
    paths = _path_options(project)
    root = project.resolve().as_posix()
    done = _cli_in(["emit", "--run-dir", str(run_dir), *paths], payload)
    assert done.returncode == 0, done.stderr
    env = _envelope_of(done.stdout)["skf_setup"]
    assert env["config_path"] == f"{root}/_bmad/_memory/forger-sidecar/forge-tier.yaml"
    assert env["status"] == "tier_failure" and "require_tier_failed: missing ccc" in env["warnings"]
    banner = _cli_in(["render-report", "--run-dir", str(run_dir), *paths], payload)
    assert banner.returncode == 0, banner.stderr
    lines = banner.stdout.splitlines()
    assert f"  - forge-tier.yaml: {root}/_bmad/_memory/forger-sidecar/forge-tier.yaml" in lines
    assert f"  - {root}/forge-data/ (directory ensured)" in lines
    # Without the options the payload must carry config_path itself, as before.
    bare = _cli_in(["emit", "--run-dir", str(run_dir)], payload)
    assert bare.returncode == 1 and "config_path" in json.loads(bare.stderr)["message"]


def test_a_resolver_reason_in_the_report_payload_becomes_its_warning(tmp_path):
    project = _project(tmp_path, CONFIGS[0][0])
    run_dir = _stage(project / "run" / "skf-setup-RUN", detect=_detect_output())
    payload = json.dumps({"orphan_auto_resolution": None,
                          "customization_resolver_unavailable": 'resolve_customization.py: "tomllib" missing',
                          "error": None})
    done = _cli_in(["emit", "--run-dir", str(run_dir), *_path_options(project)], payload)
    assert done.returncode == 0, done.stderr
    warnings = _envelope_of(done.stdout)["skf_setup"]["warnings"]
    assert warnings[0] == 'customization_resolver_unavailable: resolve_customization.py: "tomllib" missing'


def test_a_recorded_on_complete_warning_reaches_the_quiet_setup_envelope(tmp_path):
    """report.md section 4 records the on_complete hook in the run folder before a quiet run's emit (#1315):
    the envelope, the only line a quiet run displays, names it, and nothing else in it changes."""
    project = _project(tmp_path, CONFIGS[0][0])
    run_dir = _stage(project / "run" / "skf-setup-RUN", detect=_detect_output())
    payload = json.dumps({"orphan_auto_resolution": None, "error": None})
    plain = _cli_in(["emit", "--run-dir", str(run_dir), *_path_options(project)], payload)
    assert plain.returncode == 0, plain.stderr
    # the fixed entry of shared/references/on-complete-disclosure.md section 1: it holds nothing of the value
    warning = "on_complete: set by your customization; this workflow runs it as it ends, unless it reports skipping it"
    recorded = _cli("record", "--run-dir", str(run_dir), "--warning", warning)
    assert recorded.returncode == 0, recorded.stderr
    named = _cli_in(["emit", "--run-dir", str(run_dir), *_path_options(project)], payload)
    assert named.returncode == 0, named.stderr
    before, after = _envelope_of(plain.stdout)["skf_setup"], _envelope_of(named.stdout)["skf_setup"]
    assert after["warnings"] == [*before["warnings"], warning]
    assert {k: v for k, v in after.items() if k != "warnings"} == {k: v for k, v in before.items() if k != "warnings"}


@pytest.mark.parametrize("args", [["--workflow", "skf-update-skill"], []], ids=["other-workflow", "sidecar-alone"])
def test_the_path_options_are_setups_alone(tmp_path, args):
    extra = ["--sidecar-path", str(tmp_path / "sidecar")]
    if args:
        extra = ["--project-root", str(tmp_path), *extra]
    done = _cli_in(["emit", *args, *extra], json.dumps(_baseline_payload()))
    assert done.returncode == 1 and done.stdout == ""


# ─── a --require-tier miss defers a due index build ─────────────────────────


def test_a_deferred_index_build_reads_as_skipped_and_says_why(tmp_path):
    """The merge helper's `defer` action: the index status is an existing one
    (`skipped`), and the banner names the tier miss, not --ccc-skip-index."""
    deferred = {**CCC_RESULT, "written": False, "index_action": "defer",
                "index": {"status": "skipped", "indexed_path": None, "last_indexed": None, "file_count": None,
                          "failed_reason": None}}
    folded = mod.fold_staged({}, {mod.STAGED_CCC: deferred})
    assert folded["ccc_index_deferred"] is True
    assert folded["ccc_index"] == {"status": "skipped", "indexed_path": None, "file_count": None}
    assert mod.fold_staged({}, {mod.STAGED_CCC: CCC_RESULT})["ccc_index_deferred"] is False
    lines = mod.render_report(_banner_payload(**_ccc(index="skipped"), **TIER_MISS, ccc_index_deferred=True), COPY)
    assert ("  skipped (--require-tier not met). The next `/skf-init-forge` run that meets the required tier builds or "
            "refreshes the index") in lines
    assert not any("--ccc-skip-index" in line for line in lines), lines
    detect = _detect_output()
    detect["tools"]["ccc"] = {"available": True, "daemon": "healthy", "version": None}
    run_dir = _stage(tmp_path / "skf-setup-RUN", detect=detect, ccc=deferred)
    done = _cli_in(["emit", "--run-dir", str(run_dir)], json.dumps(REPORT_CONTEXT))
    assert done.returncode == 0, done.stderr
    env = _envelope_of(done.stdout)["skf_setup"]
    assert (env["status"], env["ccc_index"]["status"]) == ("tier_failure", "skipped")
    assert "ccc_index" not in env["files_written"]


# ─── Quick and Forge use no ccc index ───────────────────────────────────────


@pytest.mark.parametrize("action,status", [("none", "none"), ("tier", "skipped")])
def test_a_tier_without_ccc_reads_as_unused_not_as_skip_index(tmp_path, action, status):
    """The merge helper's --tier Quick or Forge: no settings.yml gives `none`, an existing one `tier` (its
    exclusions kept current, no index built). The banner names the tier, not --ccc-skip-index, and the envelope
    records no failed index and no file the run did not write."""
    result = {**CCC_RESULT, "written": action == "tier", "index_action": action,
              "index": {"status": status, "indexed_path": None, "last_indexed": None, "file_count": None,
                        "failed_reason": None}}
    folded = mod.fold_staged({}, {mod.STAGED_CCC: result})
    assert (folded["ccc_index_tier_unused"], folded["ccc_index_deferred"]) == (True, False)
    assert folded["ccc_index"]["status"] == status and folded["ccc_indexing_failed_reason"] is None
    assert mod.fold_staged({}, {mod.STAGED_CCC: CCC_RESULT})["ccc_index_tier_unused"] is False
    lines = mod.render_report(_banner_payload(**_ccc(**FORGE_WITH_CCC, index=status), ccc_index_tier_unused=True),
                              COPY)
    assert "  not used at Forge tier, so setup ran no `ccc init` and built no index; Forge+ and Deep tiers use it" in (
        lines)
    assert not any("--ccc-skip-index" in line or "semantic discovery" in line for line in lines), lines
    detect = _detect_output()
    detect["tools"]["ccc"] = {"available": True, "daemon": "healthy", "version": None}
    run_dir = _stage(tmp_path / "skf-setup-RUN", detect=detect, ccc=result)
    done = _cli_in(["emit", "--run-dir", str(run_dir)], json.dumps(REPORT_CONTEXT))
    assert done.returncode == 0, done.stderr
    env = _envelope_of(done.stdout)["skf_setup"]
    assert env["ccc_index"]["status"] == status and "ccc_index" not in env["files_written"]
    assert not any(w.startswith("ccc_indexing_failed") for w in env["warnings"])


def test_the_ccc_init_note_reaches_the_envelope_and_the_banner(tmp_path):
    """The merge helper's `ccc_project_initialized` note (ccc init made .cocoindex_code/ on a run that built no
    index) is an exclusion note like the others: a --headless run gets it in `warnings`, an interactive one under
    "CCC exclusion notes"."""
    note = ("ccc_project_initialized: ccc init created .cocoindex_code/ and setup built no index; a ccc plugin or "
            "hook that runs ccc index whenever that folder exists (...) will index this project")
    skipped = {**CCC_RESULT, "index_action": "skip", "warnings": [note],
               "index": {"status": "skipped", "indexed_path": None, "last_indexed": None, "file_count": None,
                         "failed_reason": None}}
    detect = _detect_output()
    detect["tools"]["ccc"] = {"available": True, "daemon": "healthy", "version": None}
    run_dir = _stage(tmp_path / "skf-setup-RUN", detect=detect, ccc=skipped)
    done = _cli_in(["emit", "--run-dir", str(run_dir)], json.dumps(REPORT_CONTEXT))
    assert done.returncode == 0, done.stderr
    assert note in _envelope_of(done.stdout)["skf_setup"]["warnings"]
    lines = mod.render_report(_banner_payload(**_ccc(index="skipped"), ccc_exclusion_warnings=[note]), COPY)
    assert lines[lines.index("  CCC exclusion notes:") + 1] == f"  - {note}"


# ─── emit-halt: the payload from options, the reason from stdin or stderr ────


RENAME_RUN = "skf-rename-skill-20261001T000000Z-0123abcd"


def _halt(tmp_path: Path, *args: str, stdin: bytes = b"") -> subprocess.CompletedProcess:
    """emit-halt for skf-rename-skill, its line on stderr, as Rename's halt procedure runs it."""
    return subprocess.run([sys.executable, str(SCRIPT_PATH), "emit-halt", "--workflow", "skf-rename-skill",
                           "--run-dir", str(tmp_path / RENAME_RUN), "--target", "stderr", *args],
                          input=stdin, capture_output=True, timeout=10)


def _rename_line(done: subprocess.CompletedProcess) -> dict:
    assert done.returncode == 0, done.stderr.decode("utf-8", "replace")
    assert done.stdout == b""
    [line] = done.stderr.decode("utf-8").splitlines()
    assert line.startswith("SKF_RENAME_SKILL_RESULT_JSON: ")
    envelope = json.loads(line.removeprefix("SKF_RENAME_SKILL_RESULT_JSON: "))
    schema, _ = mod.load_workflow_schema("skf-rename-skill")
    assert mod.contract_errors(schema, envelope) == []
    # The emitter's clock sets `cost.wall_time_s`, so two calls a second apart differ there alone.
    assert envelope.pop("cost")["started_at"] == "2026-10-01T00:00:00Z"
    return envelope


# A failed call's stderr as Rename's `2> "{run_dir}/call.err"` saves it.
TRACEBACK = (b'Traceback (most recent call last):\n  File "C:\\Users\\x\\skf-manifest-ops.py", line 9\n'
             b"    raise OSError('it\\'s \"locked\"')\nOSError: it's \"locked\" at C:\\Users\\x\\.export-manifest.json\n")
UV_THEN_JSON = (b'Installed 1 package in 3ms\n'
                b'{"status":"error","message":"cannot write \\"C:\\\\x\\":\\nPermission denied"}\n')
# Text a halt displays, with every character a shell or a hand-typed JSON string trips on.
FREE_TEXT = "**`demo` is SKF's own** \"quoted\" $(touch pwned) `id` C:\\Users\\x\\ back\\slash"


@pytest.mark.parametrize("raw,diagnostic", [
    (UV_THEN_JSON, 'cannot write "C:\\x": Permission denied'),
    (TRACEBACK, "Traceback (most recent call last):"),
    (b'error: failed to spawn "C:\\Users\\x\\it\'s.py": $(touch pwned) `id`\n  Caused by: gone\n',
     'error: failed to spawn "C:\\Users\\x\\it\'s.py": $(touch pwned) `id`'),
], ids=["json-error-after-uv", "traceback", "quoted-first-line"])
def test_emit_halt_takes_the_message_from_the_stderr_file(tmp_path, raw, diagnostic):
    """#1119: --stderr-from fills `<message>` in the --reason stdin carries, folded to one line."""
    err = tmp_path / "call.err"
    err.write_bytes(raw)
    env = _rename_line(_halt(tmp_path, "--phase", "execute:manifest", "--halt-reason", "manifest-write-failed",
                             "--old-name", "demo", "--new-name", "demo-kit", "--stderr-from", str(err),
                             "--reason", "-", stdin=b"**Manifest update failed:** <message>.\nRolled back.\n"))
    assert env["error"] == {"phase": "execute:manifest", "reason": f"**Manifest update failed:** {diagnostic}. "
                                                                  "Rolled back."}
    assert (env["exit_code"], env["halt_reason"], env["status"]) == (4, "manifest-write-failed", "error")
    assert (env["old_name"], env["new_name"], env["run_id"]) == ("demo", "demo-kit", "20261001T000000Z-0123abcd")


def test_emit_halt_reads_its_reason_on_stdin_unchanged(tmp_path):
    """`--reason -`: the text arrives as written, a byte-order mark dropped and a bad byte replaced."""
    env = _rename_line(_halt(tmp_path, "--phase", "select:source-authority", "--halt-reason",
                             "source-authority-blocked", "--old-name", "demo", "--reason", "-",
                             stdin=FREE_TEXT.encode("utf-8") + b"\n"))
    assert env["error"]["reason"] == FREE_TEXT
    assert (env["exit_code"], env["new_name"]) == (5, None)
    odd = _rename_line(_halt(tmp_path, "--phase", "select:confirm", "--halt-reason", "user-cancelled",
                             "--reason", "-", stdin=b"\xef\xbb\xbfCancelled \xff here\n"))
    assert odd["error"]["reason"] == "Cancelled \ufffd here"


def test_emit_halt_options_build_the_envelope_a_typed_payload_builds(tmp_path):
    """Without --phase the payload is stdin's, as before: both forms give one envelope."""
    payload = {"phase": "select:concurrency-guard", "halt_reason": "halted-for-concurrent-run",
               "reason": "Another rename of demo is in progress.", "path": "/p/forge/.skf-rename-demo.lock",
               "old_name": "demo"}
    typed = _rename_line(_halt(tmp_path, stdin=json.dumps(payload).encode("utf-8")))
    options = _rename_line(_halt(tmp_path, "--phase", payload["phase"], "--halt-reason", payload["halt_reason"],
                                 "--path", payload["path"], "--old-name", "demo", "--reason", payload["reason"]))
    assert typed == options
    assert options["error"]["path"] == "/p/forge/.skf-rename-demo.lock"
    # An option given empty is left out, as a key the halt does not know.
    blank = _rename_line(_halt(tmp_path, "--phase", payload["phase"], "--halt-reason", payload["halt_reason"],
                               "--path", "", "--old-name", "", "--reason", payload["reason"]))
    assert "path" not in blank["error"] and blank["old_name"] is None


# ─── skf-rename-skill: a finished rename's versions and outputs from its record ─


RENAME_RECORD = {"renamed_versions": ["2.0.0", "1.0.0"],
                 "files_rewritten": [{"kind": "skill-md", "path": "C:\\s\\demo-kit\\2.0.0\\demo-kit\\SKILL.md"},
                                     {"kind": "provenance-json", "path": "/p/forge/demo-kit/1.0.0/provenance-map.json"}],
                 "counts": {"skill-md": 1, "provenance-json": 1}, "package_warnings": [], "missing_files": []}
RENAME_SUCCESS = {"status": "success", "old_name": "demo", "new_name": "demo-kit", "manifest_rekeyed": True,
                  "context_files_updated": ["CLAUDE.md"], "halt_reason": None,
                  "result_contract": {"skill": "skf-rename-skill", "status": "success",
                                      "summary": {"old_name": "demo", "new_name": "demo-kit",
                                                  "manifest_rekeyed": True, "context_files_updated": ["CLAUDE.md"],
                                                  "context_files_failed": [], "forge_left_in_place": None}}}


def _rename_emit(tmp_path: Path, payload: dict, record=None, run_dir: bool = True,
                 result_dir: bool = True) -> subprocess.CompletedProcess:
    """`emit --workflow skf-rename-skill` as report.md §1 runs it, with `record` staged as rename-rewrite.json
    (bytes as given, anything else as JSON; None stages nothing)."""
    folder = tmp_path / RENAME_RUN
    folder.mkdir(exist_ok=True)
    if record is not None:
        (folder / "rename-rewrite.json").write_bytes(
            record if isinstance(record, bytes) else json.dumps(record).encode("utf-8"))
    group = tmp_path / "skills" / "demo-kit"
    group.mkdir(parents=True, exist_ok=True)
    args = ["emit", "--workflow", "skf-rename-skill"]
    args += ["--run-dir", str(folder)] if run_dir else []
    args += ["--result-dir", str(group)] if result_dir else []
    return subprocess.run([sys.executable, str(SCRIPT_PATH), *args], input=json.dumps(payload).encode("utf-8"),
                          capture_output=True, timeout=10)


def _stdout_envelope(done: subprocess.CompletedProcess) -> dict:
    assert done.returncode == 0, done.stderr.decode("utf-8", "replace")
    [line] = done.stdout.decode("utf-8").splitlines()
    envelope = json.loads(line.removeprefix("SKF_RENAME_SKILL_RESULT_JSON: "))
    schema, _ = mod.load_workflow_schema("skf-rename-skill")
    assert mod.contract_errors(schema, envelope) == []
    return envelope


def test_a_finished_rename_takes_its_versions_and_outputs_from_the_record(tmp_path):
    """#1180 determinism-3: the record's versions replace the payload's, and each rewritten file is an output
    written with `/`, a Windows path included. Typed values, a dry run's versions say, never win."""
    contract = RENAME_SUCCESS["result_contract"]
    contract = {**contract, "outputs": [{"type": "skill", "path": "typed/SKILL.md"}],
                "summary": {**contract["summary"], "versions_renamed": ["9.9.9"]}}
    payload = {**RENAME_SUCCESS, "versions_renamed": ["9.9.9"], "result_contract": contract}
    env = _stdout_envelope(_rename_emit(tmp_path, payload, RENAME_RECORD))
    assert env["versions_renamed"] == ["2.0.0", "1.0.0"]
    latest = json.loads((tmp_path / "skills" / "demo-kit" / "rename-skill-result-latest.json").read_text("utf-8"))
    assert latest["outputs"] == [{"type": "skill", "path": "C:/s/demo-kit/2.0.0/demo-kit/SKILL.md"},
                                 {"type": "skill", "path": "/p/forge/demo-kit/1.0.0/provenance-map.json"}]
    assert latest["summary"]["versions_renamed"] == ["2.0.0", "1.0.0"]
    assert latest["summary"]["forge_left_in_place"] is None and latest["skill"] == "skf-rename-skill"


def test_the_fold_reads_the_record_skf_rewrite_skill_name_writes(tmp_path):
    """execute.md §2's batch writes the record report.md §1's emit folds: a change to the record's shape fails
    here, not as a finished rename with no result line."""
    group, forge = tmp_path / "skills" / "demo-kit", tmp_path / "forge" / "demo-kit"
    for version in ("2.0.0", "1.0.0"):
        package = group / version / "demo"
        package.mkdir(parents=True)
        (package / "SKILL.md").write_bytes(b"---\nname: demo\ndescription: x\n---\n# demo\n")
        (package / "metadata.json").write_bytes(json.dumps({"name": "demo"}).encode("utf-8"))
        (forge / version).mkdir(parents=True)
        (forge / version / "provenance-map.json").write_bytes(
            json.dumps({"skill_name": "demo", "entries": []}).encode("utf-8"))
    run = tmp_path / RENAME_RUN
    run.mkdir()
    rewrite = subprocess.run(
        [sys.executable, str(SCRIPT_PATH.with_name("skf-rewrite-skill-name.py")), "--skill-group", str(group),
         "--versions", "2.0.0,1.0.0", "--old-name", "demo", "--new-name", "demo-kit",
         "--moved-folder", str(tmp_path / "skills"), "--forge-group", str(forge),
         "--moved-folder", str(tmp_path / "forge"), "--result-to", str(run / "rename-rewrite.json")],
        capture_output=True, timeout=30)
    assert rewrite.returncode == 0, rewrite.stderr.decode("utf-8", "replace")
    record = json.loads((run / "rename-rewrite.json").read_text("utf-8"))
    env = _stdout_envelope(_rename_emit(tmp_path, RENAME_SUCCESS))
    assert env["versions_renamed"] == record["renamed_versions"] == ["2.0.0", "1.0.0"]
    latest = json.loads((group / "rename-skill-result-latest.json").read_text("utf-8"))
    assert len(record["files_rewritten"]) == 6, "SKILL.md, metadata.json and provenance-map.json of each version"
    assert latest["outputs"] == [{"type": "skill", "path": entry["path"].replace("\\", "/")}
                                 for entry in record["files_rewritten"]]
    assert latest["summary"]["versions_renamed"] == record["renamed_versions"]


def test_a_payload_without_a_result_contract_records_the_envelope(tmp_path):
    """The fold adds no `result_contract`: a finished rename whose payload has none records its envelope, as the
    Result files rule says, never a contract with no `skill`."""
    payload = {k: v for k, v in RENAME_SUCCESS.items() if k != "result_contract"}
    (tmp_path / "rename-rewrite.json").write_text(json.dumps(RENAME_RECORD), encoding="utf-8")
    folded = mod.fold_rename_record(payload, tmp_path, "emit")
    assert folded["versions_renamed"] == ["2.0.0", "1.0.0"] and "result_contract" not in folded
    assert "versions_renamed" not in payload, "the payload given is not changed"
    env = _stdout_envelope(_rename_emit(tmp_path, payload, RENAME_RECORD))
    latest = json.loads((tmp_path / "skills" / "demo-kit" / "rename-skill-result-latest.json").read_text("utf-8"))
    assert (latest["status"], latest["old_name"], latest["versions_renamed"]) == ("success", "demo", ["2.0.0", "1.0.0"])
    assert latest["versions_renamed"] == env["versions_renamed"] and "outputs" not in latest
    assert "a payload with no `result_contract` gets none, so its result file is the envelope" in _folded_doc().lower()


def test_the_rename_paragraph_follows_the_setup_section():
    """One section per workflow: skf-rename-skill's paragraph comes after skf-init-forge's last line, not inside it."""
    doc = _folded_doc()
    assert (doc.index("Setup's step 4 passes no `error`") < doc.index("skf-rename-skill. Step 2 stages")
            < doc.index("CLI: the step files invoke it"))


@pytest.mark.parametrize("record, run_dir, needle", [
    (RENAME_RECORD, False, "rename-rewrite.json"),
    (None, True, "no rewrite record at"),
    (b"{not json", True, "cannot read the rewrite record"),
    (b"\xff\xfe", True, "cannot read the rewrite record"),
    (["2.0.0"], True, "is not an object with"),
    ({"renamed_versions": "2.0.0", "files_rewritten": []}, True, "is not an object with"),
    ({"renamed_versions": [2], "files_rewritten": []}, True, "is not an object with"),
    ({"renamed_versions": ["2.0.0"]}, True, "is not an object with"),
    ({"renamed_versions": ["2.0.0"], "files_rewritten": ["SKILL.md"]}, True, "is not an object with"),
    ({"renamed_versions": ["2.0.0"], "files_rewritten": [{"kind": "skill-md"}]}, True, "is not an object with"),
], ids=["no-run-dir", "no-record", "not-json", "not-utf8", "not-an-object", "versions-not-a-list",
        "version-not-a-string", "no-files", "file-not-an-object", "file-without-path"])
def test_a_finished_rename_without_a_readable_record_is_refused(tmp_path, record, run_dir, needle):
    """Exit 1 before any result file is written, with a message that names the record."""
    done = _rename_emit(tmp_path, RENAME_SUCCESS, record, run_dir=run_dir)
    assert done.returncode == 1 and done.stdout == b""
    message = json.loads(done.stderr.decode("utf-8"))["message"]
    assert needle in message and "rename-rewrite.json" in message
    assert list((tmp_path / "skills" / "demo-kit").iterdir()) == [], "no result file"


def test_a_dry_run_and_a_halt_read_no_record(tmp_path):
    """Only a finished rename folds the record: a dry run emits as before, and a halt never needs one."""
    dry = {"status": "dry-run", "old_name": "demo", "new_name": "demo-kit", "versions_renamed": ["2.0.0"],
           "manifest_rekeyed": False, "context_files_updated": [], "halt_reason": None}
    env = _stdout_envelope(_rename_emit(tmp_path, dry, result_dir=False))
    assert (env["status"], env["versions_renamed"], env["result_path"]) == ("dry-run", ["2.0.0"], None)
    halt = _rename_line(_halt(tmp_path, "--phase", "execute:copy", "--halt-reason", "copy-failed",
                              "--old-name", "demo", "--reason", "Copy failed."))
    assert (halt["status"], halt["versions_renamed"]) == ("error", [])
    assert not (tmp_path / RENAME_RUN / "rename-rewrite.json").exists()


def test_emit_halt_takes_the_skill_name_as_an_option(tmp_path):
    """A Test Skill halt before its run folder exists, whose message quotes a helper's error, names the skill
    with --skill-name, so its envelope keeps `skill_name` with no payload typed as JSON."""
    done = subprocess.run([sys.executable, str(SCRIPT_PATH), "emit-halt", "--workflow", "skf-test-skill",
                           "--target", "stderr", "--phase", "init:resolve", "--halt-reason", "helper-failed",
                           "--skill-name", "demo", "--reason", "-"],
                          input=FREE_TEXT.encode("utf-8") + b"\n", capture_output=True, timeout=10, cwd=tmp_path)
    assert done.returncode == 0, done.stderr.decode("utf-8", "replace")
    [line] = done.stderr.decode("utf-8").splitlines()
    env = json.loads(line.removeprefix("SKF_TEST_RESULT_JSON: "))
    assert (env["skill_name"], env["halt_reason"], env["exit_code"]) == ("demo", "helper-failed", 1)
    assert env["error"] == {"phase": "init:resolve", "reason": FREE_TEXT}
    # Before §1 names the skill, an empty --skill-name is left out, as the halt names none.
    blank = subprocess.run([sys.executable, str(SCRIPT_PATH), "emit-halt", "--workflow", "skf-test-skill",
                            "--target", "stderr", "--phase", "init:skill-name", "--halt-reason", "input-missing",
                            "--skill-name", "", "--reason", "x"], capture_output=True, timeout=10, cwd=tmp_path)
    assert blank.returncode == 0, blank.stderr.decode("utf-8", "replace")
    assert json.loads(blank.stderr.decode("utf-8").removeprefix("SKF_TEST_RESULT_JSON: "))["skill_name"] is None


@pytest.mark.parametrize("args,stdin,needle", [
    (("--reason", "x"), b"", "--reason needs --phase"),
    (("--old-name", "demo", "--stderr-from", "-"), b"", "--stderr-from and --old-name need --phase"),
    (("--skill-name", "demo"), b"", "--skill-name needs --phase"),
    # Rename's envelope has no skill_name, so the schema check refuses the option there.
    (("--phase", "p", "--halt-reason", "copy-failed", "--skill-name", "demo", "--reason", "x"), b"",
     "unexpected property 'skill_name'"),
    (("--phase", "p", "--halt-reason", "write-failed"), b"", "must be non-empty"),
    (("--phase", "p", "--halt-reason", "write-failed", "--reason", "-"), b"  \n", "must be non-empty"),
    (("--phase", "p", "--halt-reason", "write-failed", "--reason", "failed: <message>"), b"", "needs --stderr-from"),
    (("--phase", "p", "--halt-reason", "write-failed", "--reason", "no placeholder", "--stderr-from", "f"), b"",
     "<message>"),
    (("--phase", "p", "--halt-reason", "write-failed", "--reason", "-", "--stderr-from", "-"), b"x <message>",
     "would both read stdin"),
    # #1134: --mode needs --phase or --halt-reason, the halt-reason form takes no other option, and a workflow
    # whose envelope has an `error` still needs its phase and reason.
    (("--mode", "auto"), b"", "--mode needs --phase"),
    (("--halt-reason", "copy-failed", "--path", "p"), b"",
     "--path needs --phase (the --halt-reason form takes only --mode)"),
    (("--halt-reason", "copy-failed"), b'{"phase": "p", "reason": "r"}', "'phase' must be a non-empty string"),
    (("--halt-reason", " "), b"", "--halt-reason must be non-empty"),
    (("--phase", "p", "--halt-reason", "copy-failed", "--mode", "auto", "--reason", "x"), b"",
     "unexpected property 'mode'"),
], ids=["reason-alone", "options-alone", "skill-name-alone", "skill-name-off-schema", "no-reason",
        "blank-stdin-reason", "placeholder-unfilled",
        "no-placeholder", "both-on-stdin", "mode-alone", "halt-reason-form-extra-option",
        "halt-reason-form-needs-phase-here", "halt-reason-form-blank", "mode-off-schema"])
def test_emit_halt_refuses_options_it_cannot_use(tmp_path, args, stdin, needle):
    done = _halt(tmp_path, *args, stdin=stdin)
    assert done.returncode == 1 and done.stdout == b""
    [line] = done.stderr.decode("utf-8").splitlines()
    assert needle in json.loads(line)["message"], line
    assert "SKF_RENAME_SKILL_RESULT_JSON" not in line


def _folded_doc() -> str:
    """The module docstring with its whitespace folded, so a rewrap breaks no pin."""
    return " ".join(mod.__doc__.split())


@pytest.mark.parametrize("reason,stderr,outcome", [
    ("failed: <message>", None, "<message> in --reason needs --stderr-from to fill it"),
    ("no placeholder", b"anything\n", "--stderr-from fills <message> in --reason, which has none"),
    ("x:\n  <message>", b'Installed 1 package\n{"message": "a\\n  b"}\n', "x: a b"),
    ("y: <message> (end)", b"", "y: (no error message) (end)"),
], ids=["placeholder-unfilled", "no-placeholder", "json-message-folded", "empty-stderr"])
def test_emit_halt_and_emit_blocked_share_the_reason_rule(tmp_path, reason, stderr, outcome):
    """#1119: both subcommands refuse the same reasons with the same words and fill and
    fold the same `<message>`, checked by what they do, not by their source text."""
    stderr_args = []
    if stderr is not None:
        (tmp_path / "call.err").write_bytes(stderr)
        stderr_args = ["--stderr-from", str(tmp_path / "call.err")]
    halt = _halt(tmp_path, "--phase", "execute:copy", "--halt-reason", "copy-failed", "--reason", reason,
                 *stderr_args)
    blocked = _blocked("--phase", "step 2:write-tools", "--reason", reason, *stderr_args)
    if halt.returncode:
        assert (halt.returncode, blocked.returncode) == (1, 1)
        assert json.loads(halt.stderr)["message"] == f"emit-halt: {outcome}"
        assert json.loads(blocked.stderr)["message"] == f"emit-blocked: {outcome}"
    else:
        assert _rename_line(halt)["error"]["reason"] == outcome
        assert _blocked_envelope(blocked)["error"]["reason"] == outcome


def test_emit_halt_options_are_documented():
    doc = _folded_doc()
    for token in ("--halt-reason, --path, --skill-name, --old-name and --new-name",
                  "--reason takes the text, or `-` to read it on",
                  "`-` for both --reason and --stderr-from is refused", "<<'SKF_REASON'"):
        assert token in doc, token


def test_the_halt_reason_form_the_halt_state_and_object_warnings_are_documented():
    """#1134: the docstring states each rule a caller relies on."""
    doc = _folded_doc()
    for token in ("and `mode` for --mode", "--halt-reason with no --phase builds the payload {\"halt_reason\"} "
                  "(plus `mode` from --mode) and reads no stdin",
                  "only when the workflow's envelope declares an `error`, `phase` or `reason` property",
                  "`\"interactive\": true` prints nothing and exits 0", "`halt_state_field_invalid: <key>`",
                  "`halt_state_unreadable: halt-state.json`", "`emit` never does",
                  "halt_defaults (optional) gives a halt the value of each envelope field",
                  "is the warning `<field>: <message>`", "is recorded as `<field>: <message>`",
                  "--workflow skf-brief-skill --run-dir \"{run_dir}\" --target stderr "
                  "--halt-reason target-inaccessible"):
        assert token in doc, token


# ─── #1134: {field, message} warnings, the halt state, the halt-reason form ──


OBJECT_WARNING = {"field": "source_authority", "message": "docs-only briefs are always community"}
OBJECT_LINE = "source_authority: docs-only briefs are always community"


def test_a_field_message_warning_is_one_line_in_every_payload_reader():
    """determinism-2: emit, a stdin emit-halt payload and a wrapped workflow read a {field, message} warning as
    its `field: message` line, so a validator's warning never costs a run its line."""
    ctx = {"status": "success", "skill_name": "demo", "halt_reason": None, "warnings": ["plain", OBJECT_WARNING]}
    done = _cli("emit", "--workflow", "skf-brief-skill", payload=ctx)
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout[len("SKF_BRIEF_RESULT_JSON: "):])["warnings"] == ["plain", OBJECT_LINE]
    halt = {"status": "error", "skill_name": "demo", "halt_reason": "input-invalid", "warnings": [OBJECT_WARNING]}
    done = _cli("emit-halt", "--workflow", "skf-brief-skill", "--target", "stderr", payload=halt)
    assert done.returncode == 0 and done.stdout == "", done.stderr
    assert json.loads(done.stderr[len("SKF_BRIEF_RESULT_JSON: "):])["warnings"] == [OBJECT_LINE]
    done = _cli("emit-halt", "--workflow", "skf-update-skill", payload={**UPDATE_HALT, "warnings": [OBJECT_WARNING]})
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout[len("SKF_UPDATE_RESULT_JSON: "):])["skf_update"]["warnings"] == [OBJECT_LINE]
    assert mod.warning_text(OBJECT_WARNING) == OBJECT_LINE and mod.warning_text("x") == "x"


@pytest.mark.parametrize("content", [
    ["plain", OBJECT_WARNING],
    {"valid": True, "errors": [], "warnings": ["plain", OBJECT_WARNING], "halt_reason": None, "brief": {}},
], ids=["array", "validator-stdout"])
def test_record_reads_a_field_message_warning_as_its_line(tmp_path, content):
    run_dir = tmp_path / "skf-brief-skill-abc12345"
    run_dir.mkdir()
    (run_dir / "saved.json").write_bytes(json.dumps(content).encode("utf-8"))
    done = _cli("record", "--run-dir", str(run_dir), "--warnings-file", str(run_dir / "saved.json"))
    assert done.returncode == 0, done.stderr
    assert mod.read_sink(run_dir)[1:] == (["plain", OBJECT_LINE], [])


@pytest.mark.parametrize("entry", [{"field": "f"}, {"field": 1, "message": "m"}, {"not": "a string"},
                                   {"field": "f", "message": None}],
                         ids=["no-message", "field-not-a-string", "no-field", "message-null"])
def test_a_malformed_warning_object_is_still_refused(tmp_path, entry):
    run_dir = tmp_path / "run"
    source = tmp_path / "w.json"
    source.write_bytes(json.dumps(["ok", entry]).encode("utf-8"))
    done = _cli("record", "--run-dir", str(run_dir), "--warnings-file", str(source))
    assert done.returncode == 1 and "(entry 1)" in done.stderr
    assert not run_dir.exists()
    ctx = {"status": "success", "skill_name": "demo", "halt_reason": None, "warnings": [entry]}
    done = _cli("emit", "--workflow", "skf-brief-skill", payload=ctx)
    assert done.returncode == 1 and done.stdout == ""
    assert "warnings must be a list of strings" in done.stderr


def test_the_sink_reader_stays_strict(tmp_path):
    """A sink line is what `record` wrote, a string: an object there is a hand-written line, left out and named."""
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    (run_dir / mod.SINK_WARNINGS).write_bytes((json.dumps(OBJECT_WARNING) + "\n").encode("utf-8"))
    _, warnings, problems = mod.read_sink(run_dir)
    assert warnings == [] and problems == [f"sink_line_unreadable: {mod.SINK_WARNINGS}:1"]


def test_an_interactive_halt_state_silences_any_workflows_halt(tmp_path):
    run_dir = tmp_path / RENAME_RUN
    run_dir.mkdir()
    (run_dir / mod.HALT_STATE).write_bytes(b'{"interactive": true}')
    done = _halt(tmp_path, "--phase", "execute:copy", "--halt-reason", "copy-failed", "--reason", "x")
    assert (done.returncode, done.stdout, done.stderr) == (0, b"", b"")


def test_emit_never_reads_the_halt_state(tmp_path):
    run_dir = tmp_path / "skf-brief-skill-abc12345"
    run_dir.mkdir()
    (run_dir / mod.HALT_STATE).write_bytes(b'{"interactive": true, "skill_name": "other", "mode": "auto"}')
    done = _cli("emit", "--workflow", "skf-brief-skill", "--run-dir", str(run_dir),
                payload={"status": "success", "skill_name": "demo", "halt_reason": None})
    assert done.returncode == 0, done.stderr
    env = json.loads(done.stdout[len("SKF_BRIEF_RESULT_JSON: "):])
    assert (env["skill_name"], env["mode"]) == ("demo", None)


def test_halt_defaults_fill_a_halt_and_never_a_finished_run():
    """skf-brief-skill's halt_defaults name the skill `unknown` on a halt; a finished run must still give it."""
    schema, _ = mod.load_workflow_schema("skf-brief-skill")
    assert mod._meta(schema)["halt_defaults"] == {"skill_name": "unknown"}
    halt = mod.build_envelope(schema, {"halt_reason": "input-missing"}, halt=True)
    assert (halt["skill_name"], halt["status"], halt["exit_code"]) == ("unknown", "error", 2)
    named = mod.build_envelope(schema, {"halt_reason": "input-missing", "skill_name": "demo"}, halt=True)
    assert named["skill_name"] == "demo"
    finished = mod.build_envelope(schema, {"status": "success", "halt_reason": None}, halt=False)
    assert "skill_name" not in finished and mod.contract_errors(schema, finished)


# ─── the resolver reason from a file: emit, render-report and emit-blocked ───


# What setup's item 6 saves with `2> "{run_dir}/resolver.err"`, every character a typed
# argument or JSON string would need escaped: backticks, `$( )`, quotes, backslashes.
RESOLVER_ERR = (b"error: Python 3.11+ is required (stdlib `tomllib` not found) in \"C:\\py\" $(touch pwned) "
                b"it's `id`\n  hint: second line\n")
RESOLVER_REASON = ("error: Python 3.11+ is required (stdlib `tomllib` not found) in \"C:\\py\" $(touch pwned) "
                   "it's `id`")
RESOLVER_WARNING = f"customization_resolver_unavailable: {RESOLVER_REASON}"


def test_emit_blocked_reads_the_resolver_reason_from_its_file(tmp_path):
    err = tmp_path / "resolver.err"
    err.write_bytes(RESOLVER_ERR)
    env = _blocked_envelope(_blocked("--phase", "step 2:write-tools", "--reason", "Setup cannot proceed: x",
                                     "--customization-resolver-unavailable-from", str(err)))
    assert env["warnings"] == [RESOLVER_WARNING]
    gone = _blocked_envelope(_blocked("--phase", "step 2:write-tools", "--reason", "Setup cannot proceed: x",
                                      "--customization-resolver-unavailable-from", str(tmp_path / "missing.err")))
    assert gone["warnings"] == [f"customization_resolver_unavailable: {mod.NO_STDERR_MESSAGE}"]
    (tmp_path / "empty.err").write_bytes(b"")
    empty = _blocked_envelope(_blocked("--phase", "step 2:write-tools", "--reason", "Setup cannot proceed: x",
                                       "--customization-resolver-unavailable-from", str(tmp_path / "empty.err")))
    assert empty["warnings"] == gone["warnings"]


@pytest.mark.parametrize("args,needle", [
    (("--customization-resolver-unavailable-from", "f"), "need --phase"),
    (("--phase", "p", "--reason", "r", "--customization-resolver-unavailable", "x",
      "--customization-resolver-unavailable-from", "f"), "not both"),
], ids=["without-phase", "with-the-text-option"])
def test_emit_blocked_refuses_the_resolver_file_it_cannot_use(args, needle):
    done = _blocked(*args)
    assert done.returncode == 1 and done.stdout == b""
    assert needle in json.loads(done.stderr)["message"]


def test_emit_and_render_report_read_the_resolver_reason_from_its_file(tmp_path):
    """The file's reason replaces the payload's own, and the banner and the envelope agree."""
    run_dir = _stage(tmp_path / "skf-setup-RUN", detect=_detect_output())
    (run_dir / "resolver.err").write_bytes(RESOLVER_ERR)
    payload = json.dumps({**REPORT_CONTEXT, "customization_resolver_unavailable": "typed by hand"})
    option = ["--customization-resolver-unavailable-from", str(run_dir / "resolver.err")]
    done = _cli_in(["emit", "--run-dir", str(run_dir), *option], payload)
    assert done.returncode == 0, done.stderr
    warnings = _envelope_of(done.stdout)["skf_setup"]["warnings"]
    assert warnings[0] == RESOLVER_WARNING and "typed by hand" not in " ".join(warnings)
    banner = _cli_in(["render-report", "--run-dir", str(run_dir), "--tier-rules", str(TIER_RULES), *option], payload)
    assert banner.returncode == 0, banner.stderr
    assert "typed by hand" not in banner.stdout
    assert not (tmp_path / "pwned").exists()
    # Any workflow's emit takes it: the payload key is every envelope's.
    rename = subprocess.run([sys.executable, str(SCRIPT_PATH), "emit", "--workflow", "skf-rename-skill", *option],
                            input=json.dumps({"status": "dry-run", "old_name": "a", "new_name": "b",
                                              "versions_renamed": [], "manifest_rekeyed": False,
                                              "context_files_updated": [], "halt_reason": None}),
                            capture_output=True, text=True, encoding="utf-8", timeout=10)
    assert rename.returncode == 0, rename.stderr
    assert RESOLVER_WARNING in json.loads(rename.stdout.split(": ", 1)[1])["warnings"]


def test_the_resolver_file_option_is_documented():
    doc = _folded_doc()
    for token in ("--customization-resolver-unavailable-from FILE", "(emit, emit-halt, render-report and emit-blocked)",
                  "`(no error message)` for a missing or empty file"):
        assert token in doc, token


# ─── setup's orphan decision from the flags that made it ────────────────────


TWO_ORPHANS = {**CLASSIFIED, "orphaned": ["a-docs", "b-brief"]}


@pytest.mark.parametrize("flags,expected", [
    ((None, False, True), {"action": "keep", "source": "quiet-default"}),
    ((None, True, True), {"action": "keep", "source": "headless-default"}),
    ((None, True, False), {"action": "keep", "source": "headless-default"}),
    (("remove", True, True), {"action": "remove", "source": "orphan-action-flag"}),
    (("keep", False, False), {"action": "keep", "source": "orphan-action-flag"}),
], ids=["quiet", "headless-quiet", "headless", "orphan-action-wins", "orphan-action-interactive"])
def test_orphan_decision_follows_the_flags(flags, expected):
    assert mod.orphan_decision({mod.STAGED_CLASSIFY: TWO_ORPHANS}, *flags) == expected
    # No orphan, a failed classifier or no classification at all: no gate fired.
    for staged in ({mod.STAGED_CLASSIFY: CLASSIFIED}, {mod.STAGED_CLASSIFY: None}, {}):
        assert mod.orphan_decision(staged, *flags) is None


@pytest.mark.parametrize("flags,staged,trail", [
    (["--quiet"], {}, ["orphan_auto_resolution: keep 2 orphaned collection(s) (non-interactive, quiet-default)"]),
    (["--headless", "--quiet"], {},
     ["orphan_auto_resolution: keep 2 orphaned collection(s) (non-interactive, headless-default)"]),
    (["--orphan-action", "remove", "--quiet"],
     {"remove": {"status": "ok", "removed": ["a-docs", "b-brief"], "failed": [], "errors": {}}},
     ["orphan_auto_resolution: remove 2 orphaned collection(s) (non-interactive, orphan-action-flag)",
      "orphan_removed: a-docs", "orphan_removed: b-brief"]),
    ([], {}, []),
    (["--quiet"], {"classify": CLASSIFIED}, []),
], ids=["quiet", "headless", "orphan-action-remove", "no-flag", "no-orphans"])
def test_emit_derives_the_orphan_decision_from_the_flags(tmp_path, flags, staged, trail):
    """#1119: the emitter sets orphan_auto_resolution itself, in place of the payload's, and
    fold_staged adds the count and the names; with no flag the payload's value stands."""
    run_dir = _stage(tmp_path / "skf-setup-RUN", detect=_detect_output(), classify=staged.get("classify", TWO_ORPHANS),
                     remove=staged.get("remove"))
    typed = {**REPORT_CONTEXT, "orphan_auto_resolution": {"action": "remove", "source": "typed"}} if flags else \
        REPORT_CONTEXT
    done = _cli_in(["emit", "--run-dir", str(run_dir), *flags], json.dumps(typed))
    assert done.returncode == 0, done.stderr
    env = _envelope_of(done.stdout)
    assert mod._validate_against_schema(env, _schema()) == []
    assert [w for w in env["skf_setup"]["warnings"] if w.startswith("orphan_")] == trail
    banner = _cli_in(["render-report", "--run-dir", str(run_dir), "--tier-rules", str(TIER_RULES), *flags],
                     json.dumps(typed))
    assert banner.returncode == 0, banner.stderr


def test_a_typed_orphan_decision_stands_without_the_flags():
    payload = {"orphan_auto_resolution": {"action": "keep", "source": "quiet-default"}}
    folded = mod.setup_payload(payload, {mod.STAGED_CLASSIFY: TWO_ORPHANS}, None, None, None, None)
    assert folded["orphan_auto_resolution"] == {"action": "keep", "source": "quiet-default", "count": 2}
    flagged = mod.setup_payload(payload, {mod.STAGED_CLASSIFY: CLASSIFIED}, (None, False, True), None, None, None)
    assert flagged["orphan_auto_resolution"] is None


@pytest.mark.parametrize("args", [["--quiet"], ["--headless"], ["--orphan-action", "keep"]],
                         ids=["quiet", "headless", "orphan-action"])
def test_the_orphan_flags_are_setups_alone(args):
    done = _cli_in(["emit", "--workflow", "skf-update-skill", *args], json.dumps(_baseline_payload()))
    assert done.returncode == 1 and done.stdout == ""
    assert "--orphan-action, --headless and --quiet" in json.loads(done.stderr)["message"]


# ─── setup's emit and render-report need no payload ──────────────────────────


def test_setup_reads_an_empty_stdin_as_an_empty_payload(tmp_path):
    """#1119: report.md passes no payload; an empty stdin, or a terminal, is `{}`."""
    project = _project(tmp_path, CONFIGS[0][0])
    detect = _detect_output()
    detect["require_tier"] = {"requested": None, "satisfied": None, "missing_tools": []}
    run_dir = _stage(project / "run" / "skf-setup-RUN", detect=detect)
    paths = _path_options(project)
    empty = _cli_in(["emit", "--run-dir", str(run_dir), *paths], "")
    braces = _cli_in(["emit", "--run-dir", str(run_dir), *paths], "{}")
    assert empty.returncode == 0, empty.stderr
    assert empty.stdout == braces.stdout
    env = _envelope_of(empty.stdout)
    assert mod._validate_against_schema(env, _schema()) == []
    assert (env["skf_setup"]["status"], env["skf_setup"]["error"]) == ("success", None)
    nothing = subprocess.run([sys.executable, str(SCRIPT_PATH), "render-report", "--run-dir", str(run_dir), *paths],
                             stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", timeout=10)
    assert nothing.returncode == 0, nothing.stderr
    assert nothing.stdout.splitlines()[0] == RULE
    # Every other emit still needs its payload, and so does a setup halt.
    for args in (["emit", "--workflow", "skf-update-skill"], ["emit-halt", "--workflow", "skf-init-forge"]):
        done = _cli_in(args, "")
        assert done.returncode == 1 and "empty stdin" in json.loads(done.stderr)["message"], args


def test_setup_never_reads_a_terminal(monkeypatch):
    class Terminal:
        def isatty(self):
            return True

        def read(self):
            raise AssertionError("a terminal is never read")

    monkeypatch.setattr(mod.sys, "stdin", Terminal())
    assert mod._read_setup_payload("emit") == {}


def test_the_setup_payload_rules_are_documented():
    doc = _folded_doc()
    assert "report-context" not in doc
    for token in ("an empty stdin, or a terminal, which it never reads, is the payload {}",
                  "setup's step 4 passes `< /dev/null`, so an open stdin the host left is never read",
                  "step 4 passes no payload at all", '"source": "headless-default"} with --headless'):
        assert token in doc, token


# ─── run root hygiene (sweep-runs, #1315) ────────────────────────────────────


DAY = 86400


def _age(path: Path, days: float) -> None:
    """Set the modification time of `path` and each entry directly in it `days` days back.

    A link's own time is set where the platform can (not on Windows, whose
    os.utime cannot leave a link unfollowed); elsewhere a link is left as it is.
    """
    when = time.time() - days * DAY
    own_link_time = os.utime in os.supports_follow_symlinks
    for entry in [*path.iterdir(), path] if path.is_dir() else [path]:
        if own_link_time:
            os.utime(entry, (when, when), follow_symlinks=False)
        elif not entry.is_symlink():
            os.utime(entry, (when, when))


def _run_folder(root: Path, name: str, days: float) -> Path:
    folder = root / name
    folder.mkdir(parents=True)
    (folder / "detect-tools.json").write_text("{}", encoding="utf-8")
    _age(folder, days)
    return folder


def test_sweep_runs_gives_the_run_root_a_self_ignoring_gitignore(tmp_path):
    root = tmp_path / "_bmad-output" / ".skf-run"
    first = mod.sweep_runs(root, "skf-setup-")
    assert (first["gitignore"], first["removed"], first["failed"]) == ("created", [], [])
    assert (root / ".gitignore").read_bytes() == b"*\n"
    assert mod.sweep_runs(root, "skf-setup-")["gitignore"] == "kept"
    (root / ".gitignore").write_text("# mine\n", encoding="utf-8")
    assert mod.sweep_runs(root, "skf-setup-")["gitignore"] == "kept"
    assert (root / ".gitignore").read_text(encoding="utf-8") == "# mine\n", "a .gitignore there is never edited"


def test_sweep_runs_removes_only_setup_folders_unchanged_for_seven_days(tmp_path):
    root = tmp_path / ".skf-run"
    stale = _run_folder(root, "skf-setup-old11111", 8)
    _run_folder(root, "skf-setup-new22222", 6)
    touched = _run_folder(root, "skf-setup-touched3", 30)
    (touched / "envelope.line").write_text("x", encoding="utf-8")  # changed now
    other = _run_folder(root, "skf-create-skill-20260101T000000Z-abcd1234", 30)
    loose = root / "skf-setup-a-file"
    loose.write_text("x", encoding="utf-8")
    _age(loose, 30)
    result = mod.sweep_runs(root, "skf-setup-")
    assert (result["removed"], result["failed"]) == (["skf-setup-old11111"], [])
    assert not stale.exists() and other.is_dir() and loose.is_file()
    assert sorted(p.name for p in root.iterdir()) == [".gitignore", "skf-create-skill-20260101T000000Z-abcd1234",
                                                     "skf-setup-a-file", "skf-setup-new22222", "skf-setup-touched3"]
    assert mod.sweep_runs(root, "skf-setup-", days=5)["removed"] == ["skf-setup-new22222"]


@pytest.mark.skipif(os.name == "nt", reason="POSIX symlinks")
def test_sweep_runs_never_follows_a_link(tmp_path):
    root = tmp_path / ".skf-run"
    root.mkdir()
    target = _run_folder(tmp_path, "elsewhere", 30)
    (root / "skf-setup-linked00").symlink_to(target, target_is_directory=True)
    assert mod.sweep_runs(root, "skf-setup-")["removed"] == []
    assert (target / "detect-tools.json").is_file() and (root / "skf-setup-linked00").is_symlink()


@pytest.mark.skipif(os.name == "nt", reason="POSIX symlinks")
def test_sweep_runs_leaves_a_linked_run_root_alone(tmp_path):
    """A run root that is a link is not followed: no .gitignore is written there and nothing is removed."""
    elsewhere = tmp_path / "elsewhere"
    old = _run_folder(elsewhere, "skf-setup-old00000", 30)
    root = tmp_path / "_bmad-output" / ".skf-run"
    root.parent.mkdir()
    root.symlink_to(elsewhere, target_is_directory=True)
    assert mod.sweep_runs(root, "skf-setup-") == {"status": "ok", "run_root": str(root), "gitignore": "kept",
                                                  "removed": [], "failed": []}
    assert old.is_dir() and not (elsewhere / ".gitignore").exists()


@pytest.mark.skipif(os.name != "nt", reason="Windows junctions")
def test_sweep_runs_never_follows_a_junction(tmp_path):
    """Python 3.11 has no os.path.isjunction and its islink is False for a junction: a real
    junction as the run root is still left alone."""
    import _winapi  # Windows only

    elsewhere = tmp_path / "elsewhere"
    old = _run_folder(elsewhere, "skf-setup-old00000", 30)
    root = tmp_path / "_bmad-output" / ".skf-run"
    root.parent.mkdir()
    _winapi.CreateJunction(str(elsewhere), str(root))
    assert mod._is_junction(str(root)) and not os.path.islink(root)
    assert mod.sweep_runs(root, "skf-setup-")["gitignore"] == "kept"
    assert old.is_dir() and not (elsewhere / ".gitignore").exists()

    # A junction among the run folders is recognised too (Windows cannot age its own time to test the sweep).
    _winapi.CreateJunction(str(old), str(tmp_path / "skf-setup-link0000"))
    assert mod._is_junction(str(tmp_path / "skf-setup-link0000"))


def test_is_junction_reads_no_junction_where_there_is_none(tmp_path):
    folder = tmp_path / "folder"
    folder.mkdir()
    assert not mod._is_junction(str(folder)) and not mod._is_junction(str(tmp_path / "missing"))


def test_the_contract_says_what_setup_still_does_through_a_linked_run_root():
    """sweep-runs leaves a linked or junction `.skf-run` alone, but the run folder is still made and removed
    through it (SKILL.md's mkdir and mktemp, report.md's rmdir), so the contract names both halves."""
    refs = ROOT / "skills" / "skf-init-forge"
    contract = " ".join((refs / "references" / "invocation-contract.md").read_text(encoding="utf-8").split())
    assert ("When `.skf-run` is itself a link or junction, setup writes no `.gitignore` there and removes no old run "
            "folder, though it still makes its own run folder through the link and removes it when the run ends"
            ) in contract
    assert 'mktemp -d "{project-root}/_bmad-output/.skf-run/skf-setup-XXXXXXXX"' in (refs / "SKILL.md").read_text(
        encoding="utf-8")
    assert 'rmdir "{run_dir}"' in (refs / "references" / "report.md").read_text(encoding="utf-8")


@pytest.mark.parametrize("args,message", [
    (["--run-root", "{tmp}/_bmad-output", "--prefix", "skf-setup-"], "--run-root must name the .skf-run folder"),
    (["--run-root", "{tmp}/.skf-run", "--prefix", "skf-"], "--prefix must be skf- plus a workflow name"),
    (["--run-root", "{tmp}/.skf-run", "--prefix", "setup-"], "--prefix must be skf- plus a workflow name"),
    (["--run-root", "{tmp}/.skf-run", "--prefix", "skf-setup-", "--days", "0"], "--days must be 1 or more"),
], ids=["not-the-run-root", "every-workflow", "not-skf", "zero-days"])
def test_sweep_runs_refuses_what_could_remove_another_folder(tmp_path, args, message):
    done = _cli(*["sweep-runs", *(arg.replace("{tmp}", str(tmp_path)) for arg in args)])
    assert (done.returncode, done.stdout) == (1, "")
    assert message in json.loads(done.stderr)["message"]
    assert not (tmp_path / ".skf-run").exists() and not (tmp_path / "_bmad-output").exists()


@pytest.mark.skipif(shutil.which("git") is None, reason="git")
def test_after_a_sweep_git_lists_nothing_under_the_run_root_and_still_lists_bmad_output(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    subprocess.run(["git", "init", "-q", str(project)], check=True)
    output = project / "_bmad-output"
    (output / "planning").mkdir(parents=True)
    (output / "planning" / "prd.md").write_text("# PRD\n", encoding="utf-8")
    _run_folder(output / ".skf-run", "skf-setup-halted00", 1)
    _run_folder(output / ".skf-run", "skf-create-skill-run", 1)
    done = _cli("sweep-runs", "--run-root", str(output / ".skf-run"), "--prefix", "skf-setup-")
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout) == {"status": "ok", "run_root": str(output / ".skf-run"), "gitignore": "created",
                                       "removed": [], "failed": []}
    status = subprocess.run(["git", "-C", str(project), "status", "--porcelain", "--untracked-files=all"],
                            capture_output=True, text=True, check=True).stdout.splitlines()
    assert status == ["?? _bmad-output/planning/prd.md"]


# ─── run folders named for a second (claim-run) ─────────────────────────────


def test_two_runs_started_in_the_same_second_get_two_run_folders(tmp_path):
    """The second run never adopts the first one's folder: it takes the next second's name, and both names keep
    the `<prefix><YYYYMMDD-HHmmss>` shape that what reads a run's start back from its folder name parses."""
    root = tmp_path / "_bmad-output" / ".skf-run"
    first = mod.claim_run(root, "skf-audit-skill-", "20261216-101500")
    second = mod.claim_run(root, "skf-audit-skill-", "20261216-101500")
    assert (first["timestamp"], second["timestamp"]) == ("20261216-101500", "20261216-101501")
    assert first["run_dir"] != second["run_dir"]
    assert first["requested"] == second["requested"] == "20261216-101500"
    for claimed in (first, second):
        folder = Path(claimed["run_dir"])
        assert folder.is_dir() and folder.parent == root and folder.is_absolute()
        assert folder.name == f"skf-audit-skill-{claimed['timestamp']}"
        # Verify Stack's result file takes the run's stamp from its run id (result_stamp "run_id").
        assert mod._is_file_stamp(folder.name[len("skf-audit-skill-"):])
    assert sorted(entry.name for entry in root.iterdir()) == ["skf-audit-skill-20261216-101500",
                                                             "skf-audit-skill-20261216-101501"]


def test_runs_started_together_never_share_a_run_folder(tmp_path):
    """Four processes started at once with one stamp each make a folder of their own, as two headless audits
    started in one second must."""
    root = tmp_path / ".skf-run"
    calls = [subprocess.Popen([sys.executable, str(SCRIPT_PATH), "claim-run", "--run-root", str(root),
                               "--prefix", "skf-audit-skill-", "--stamp", "20261216-101500"],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8")
             for _ in range(4)]
    results = []
    for call in calls:
        out, err = call.communicate(timeout=60)
        assert call.returncode == 0, err
        results.append(json.loads(out))
    assert sorted(r["timestamp"] for r in results) == [f"20261216-10150{n}" for n in range(4)]
    assert len({r["run_dir"] for r in results}) == 4
    assert all(Path(r["run_dir"]).is_dir() for r in results)


@pytest.mark.parametrize("stamp,after", [
    ("20261216-101559", "20261216-101600"),
    ("20261216-105959", "20261216-110000"),
    ("20261216-235959", "20261217-000000"),
    ("20260430-235959", "20260501-000000"),
    ("20240228-235959", "20240229-000000"),
    ("20230228-235959", "20230301-000000"),
    ("21000228-235959", "21000301-000000"),
    ("20000228-235959", "20000229-000000"),
    ("20261231-235959", "20270101-000000"),
])
def test_a_taken_name_moves_on_by_one_calendar_second(tmp_path, stamp, after):
    root = tmp_path / ".skf-run"
    (root / f"skf-verify-stack-{stamp}").mkdir(parents=True)
    assert mod.claim_run(root, "skf-verify-stack-", stamp)["timestamp"] == after


def test_a_file_that_holds_the_name_counts_as_taken(tmp_path):
    root = tmp_path / ".skf-run"
    root.mkdir()
    (root / "skf-refine-architecture-20261216-101500").write_text("", encoding="utf-8")
    claimed = mod.claim_run(root, "skf-refine-architecture-", "20261216-101500")
    assert claimed["timestamp"] == "20261216-101501" and Path(claimed["run_dir"]).is_dir()


@pytest.mark.parametrize("stamp", [None, "", "now", "2026-12-16T10:15:00Z", "20261216T101500Z", "20261316-101500",
                                   "20260230-101500", "20261216-246000", "20261216-101500-3f9a1c2e"])
def test_no_stamp_or_one_that_names_no_second_takes_the_utc_clock(tmp_path, stamp):
    now = 1797416100  # 2026-12-16T10:15:00Z
    claimed = mod.claim_run(tmp_path / ".skf-run", "skf-audit-skill-", stamp, now=now)
    assert claimed["timestamp"] == mod._stamps(now)[1] == "20261216-101500"
    assert claimed["requested"] == stamp


def test_claim_run_gives_up_after_sixty_taken_names_and_makes_nothing(tmp_path):
    root = tmp_path / ".skf-run"
    names = []
    fields = mod._stamp_fields("20261216-101500")
    for _ in range(mod.CLAIM_RUN_TRIES):
        names.append("skf-audit-skill-{:04d}{:02d}{:02d}-{:02d}{:02d}{:02d}".format(*fields))
        (root / names[-1]).mkdir(parents=True)
        fields = mod._next_stamp(fields)
    done = _cli("claim-run", "--run-root", str(root), "--prefix", "skf-audit-skill-", "--stamp", "20261216-101500")
    assert (done.returncode, done.stdout) == (2, "")
    message = json.loads(done.stderr)["message"]
    assert f"every run folder name from {names[0]} to {names[-1]} is taken" in message
    assert sorted(entry.name for entry in root.iterdir()) == names


@pytest.mark.parametrize("args,message", [
    (["--run-root", "{tmp}/_bmad-output", "--prefix", "skf-audit-skill-"], "--run-root must name the .skf-run folder"),
    (["--run-root", "{tmp}/.skf-run", "--prefix", "skf-"], "--prefix must be skf- plus a workflow name"),
    (["--run-root", "{tmp}/.skf-run", "--prefix", "../skf-audit-skill-"], "--prefix must be skf- plus a workflow name"),
], ids=["not-the-run-root", "no-workflow", "a-path"])
def test_claim_run_refuses_a_root_or_prefix_of_another_shape(tmp_path, args, message):
    done = _cli(*["claim-run", *(arg.replace("{tmp}", str(tmp_path)) for arg in args)])
    assert (done.returncode, done.stdout) == (1, "")
    assert message in json.loads(done.stderr)["message"]
    assert not (tmp_path / ".skf-run").exists() and not (tmp_path / "_bmad-output").exists()


def test_claim_run_prints_the_folder_it_made(tmp_path):
    root = tmp_path / "_bmad-output" / ".skf-run"
    done = _cli("claim-run", "--run-root", str(root), "--prefix", "skf-verify-stack-", "--stamp", "20261216-101500")
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout) == {"status": "ok", "run_dir": str((root / "skf-verify-stack-20261216-101500")
                                                                      .absolute()),
                                       "timestamp": "20261216-101500", "requested": "20261216-101500"}


# Each workflow whose run folder is named for the second it started, with the file that makes the folder.
SECOND_NAMED_RUNS = {
    "skf-audit-skill": "SKILL.md",
    "skf-verify-stack": "references/init.md",
    "skf-refine-architecture": "references/init.md",
}


def test_every_run_folder_named_for_a_second_is_claimed():
    """A workflow that binds `{run_dir}` to `.skf-run/<workflow>-{timestamp}` makes it with claim-run, never with
    a mkdir that a run started in the same second would find taken, and rebinds its timestamp from the call."""
    skills = ROOT / "skills"
    binding = re.compile(r"`run_dir` ← `\{project-root\}/_bmad-output/\.skf-run/(skf-[a-z-]+)-\{timestamp\}`")
    named = {m.group(1) for path in skills.glob("*/SKILL.md") for m in binding.finditer(path.read_text(
        encoding="utf-8"))}
    assert named == set(SECOND_NAMED_RUNS)
    for workflow, maker in SECOND_NAMED_RUNS.items():
        folder = skills / workflow
        texts = {path: path.read_text(encoding="utf-8") for path in folder.rglob("*.md")}
        claim = (f'uv run {{emitEnvelopeHelper}} claim-run --run-root "{{project-root}}/_bmad-output/.skf-run" '
                 f'--prefix {workflow}- --stamp "{{timestamp}}"')
        assert [path.relative_to(folder).as_posix() for path, text in texts.items() if claim in text] == [maker]
        text = " ".join(texts[folder / maker].split())
        after = text[text.index(claim):]
        assert after.index("Bind `{timestamp}` ← its `timestamp` and `{run_dir}` ← its `run_dir`") < 600
        assert not any('mkdir "{run_dir}"' in t for t in texts.values()), workflow


# ─── tool versions, the ccc embedder and a large first index ───────────────


def test_tool_versions_come_from_the_detector_probes_and_validate(tmp_path):
    detect = _detect_output()
    detect["tools"]["ccc"] = {"available": True, "daemon": "healthy", "version": "0.2.44"}
    detect["tools"]["uv"] = {"available": True, "version": "uv 0.13.15 (8e1f6c2a3 2026-12-01)"}
    run_dir = _stage(tmp_path / "skf-setup-RUN", detect=detect)
    done = _cli_in(["emit", "--run-dir", str(run_dir)], json.dumps(REPORT_CONTEXT))
    assert done.returncode == 0, done.stderr
    env = _envelope_of(done.stdout)
    assert mod._validate_against_schema(env, _schema()) == []
    # git is below its minimum: it keeps its version; qmd is missing; gh's date and uv's build are dropped.
    assert env["skf_setup"]["tool_versions"] == {"ast_grep": "0.45.3", "gh_cli": "2.91.0", "qmd": None,
                                                 "ccc": "0.2.44", "git": "2.10.0", "uv": "0.13.15"}


def test_tool_versions_of_a_hand_built_payload_are_null_and_a_blocked_envelope_has_none():
    env = mod.assemble_envelope(_baseline_payload())["skf_setup"]
    assert env["tool_versions"] == {key: None for key in ("ast_grep", "gh_cli", "qmd", "ccc", "git", "uv")}
    blocked = mod.assemble_blocked_envelope("on-activation:uv-missing", "uv is not installed")
    assert "tool_versions" not in blocked["skf_setup"]
    assert mod._validate_against_schema(blocked, _schema()) == []
    props = _schema()["properties"]["skf_setup"]
    assert "tool_versions" not in props["required"], "optional: a v1 consumer and a blocked line stay valid"
    assert "required" not in props["properties"]["tool_versions"]


def test_a_first_run_reports_no_previous_tier_and_no_tier_change():
    env = mod.assemble_envelope(_baseline_payload())["skf_setup"]
    assert (env["previous_tier"], env["tier_changed"]) == (None, False)
    assert env["tools_added"] == ["ast_grep", "ccc", "gh_cli", "qmd"]


@pytest.mark.parametrize("embedder,warning", [
    (VOYAGE, "ccc_embedder_remote: litellm voyage/voyage-4-large"),
    ({"provider": "litellm", "model": None, "local": False}, "ccc_embedder_remote: litellm"),
    (LOCAL, None),
    (None, None),
], ids=["hosted", "no-model", "local", "unread"])
def test_a_litellm_embedder_is_a_warning(embedder, warning):
    warnings = mod.assemble_envelope({**_baseline_payload(), "ccc_embedder": embedder})["skf_setup"]["warnings"]
    assert [w for w in warnings if w.startswith("ccc_embedder")] == ([warning] if warning else [])


@pytest.mark.parametrize("estimate,index,warning", [
    (2095, "created", "ccc_index_large: about 2095 files in the first index, built this run"),
    (2095, "skipped", "ccc_index_large: about 2095 files in the first index, not built yet"),
    (2095, "failed", "ccc_index_large: about 2095 files in the first index, the build failed this run"),
    (1000, "skipped", "ccc_index_large: about 1000 files in the first index, not built yet"),
    ((100000, True), "skipped", "ccc_index_large: at least 100000 files in the first index, not built yet"),
    ((1500, True), "created", "ccc_index_large: at least 1500 files in the first index, built this run"),
    (999, "skipped", None), ((999, True), "skipped", None), (None, "skipped", None), (True, "skipped", None),
])
def test_a_first_index_of_a_thousand_files_or_more_is_a_warning(estimate, index, warning):
    """The warning says how this run's first index ended, and "at least" for a count the walk cut short."""
    estimate, partial = estimate if isinstance(estimate, tuple) else (estimate, False)
    payload = {**_baseline_payload(), "ccc_index_estimate": estimate, "ccc_index_estimate_partial": partial,
               "ccc_index": {"status": index, "indexed_path": None, "file_count": None}}
    warnings = mod.assemble_envelope(payload)["skf_setup"]["warnings"]
    assert [w for w in warnings if w.startswith("ccc_index_large")] == ([warning] if warning else [])


NOT_BUILT = ("  First index: about 2095 files, not built yet. To leave folders out of it, add them to exclude_patterns "
             "in .cocoindex_code/settings.yml before the index is built (the next `/skf-init-forge` run, or the first "
             "ccc search, from any SKF workflow or your own `ccc` use)")


@pytest.mark.parametrize("index,flags,line", [
    ("created", {}, "  First index: about 2095 files, embedded this run. To drop folders from it, add them to "
                    "exclude_patterns in .cocoindex_code/settings.yml, then run `ccc index` in the project root"),
    ("failed", {}, "  First index: about 2095 files; the build failed this run, and part of it may already be "
                   "embedded. To leave folders out of the next build, add them to exclude_patterns in "
                   ".cocoindex_code/settings.yml"),
    ("skipped", {}, NOT_BUILT),
    ("skipped", {"ccc_index_deferred": True}, NOT_BUILT),
    ("skipped", {"ccc_index_held": True}, NOT_BUILT),
], ids=["index", "index-failed", "skip", "defer", "held"])
def test_the_first_index_line_follows_how_the_index_ended(index, flags, line):
    lines = _banner(**_ccc(index=index, count=2096 if index == "created" else None, ccc_index_estimate=2095,
                           ccc_indexing_failed_reason="ccc index timed out" if index == "failed" else None, **flags))
    assert line in lines
    assert sum(entry.startswith("  First index:") for entry in lines) == 1


def test_a_count_the_walk_cut_short_reads_at_least():
    lines = _banner(**_ccc(index="skipped", ccc_index_estimate=100000, ccc_index_estimate_partial=True))
    assert NOT_BUILT.replace("about 2095", "at least 100000") in lines


def test_the_drop_advice_names_the_command_the_skip_lane_names():
    """A setup re-run keeps an index under a day old, so the advice for a built index is the
    command the merge helper's --ccc-skip-index warning names, not another setup run."""
    merge = (Path(mod.__file__).parent / "skf-merge-ccc-exclusions.py").read_text(encoding="utf-8")
    joined = re.sub(r'"\s*\n\s*f?"', "", merge)  # adjacent string literals as one
    assert f"but the index was not rebuilt; {mod.REINDEX_ADVICE.replace('`', '')} or re-run" in joined


def test_fold_staged_takes_the_embedder_and_the_estimate_from_the_ccc_result():
    result = {**CCC_RESULT, "index_estimate": 2095, "index_estimate_partial": True, "index_held": True,
              "embedder": VOYAGE}
    folded = mod.fold_staged({}, {mod.STAGED_CCC: result})
    assert (folded["ccc_embedder"], folded["ccc_index_estimate"]) == (VOYAGE, 2095)
    assert (folded["ccc_index_estimate_partial"], folded["ccc_index_held"]) == (True, True)
    failed = mod.fold_staged({}, {mod.STAGED_CCC: {"status": "error", "message": "boom", "embedder": VOYAGE}})
    assert (failed["ccc_embedder"], failed["ccc_index_estimate"]) == (None, None)
    older = mod.fold_staged({}, {mod.STAGED_CCC: CCC_RESULT})
    assert (older["ccc_embedder"], older["ccc_index_estimate"]) == (None, None), "a result with neither key"


# ─── cost: what a run can know of its cost, never estimated (N12) ───────────────

COST_SCHEMAS = sorted((ROOT / "skills" / "bmod-skf" / "scripts" / "schemas").glob("*-result-envelope.v1.json"))


@pytest.mark.parametrize("run_id,start", [
    ("20261001T120000Z-0123abcd", "2026-10-01T12:00:00Z"),  # skf-run-lock.py's run id (TS, RS)
    ("20261001-120000", "2026-10-01T12:00:00Z"),  # a {timestamp} run folder (AS, VS, RA)
    ("20240229T235959Z-ffffffff", "2024-02-29T23:59:59Z"),
    ("19991231-000000", "1999-12-31T00:00:00Z"),
])
def test_a_run_id_with_a_clock_stamp_names_the_run_start(run_id, start):
    assert mod._stamps(mod.run_start(run_id))[0] == start


@pytest.mark.parametrize("run_id", [
    None, "", "aB3dE6gH", "Xz1Q9k2L", "20261001", "20261301T120000Z-0123abcd", "20260231-120000",
    "20261001T250000Z-0123abcd", "20261001-1200001", "202610011-20000", "x20261001-120000",
])
def test_a_run_id_without_a_clock_stamp_names_no_start(run_id):
    """A mktemp run folder's suffix, and anything that is not a real UTC time, records no start."""
    assert mod.run_start(run_id) is None


def test_run_cost_holds_only_what_its_sources_give():
    start = mod.run_start("20261001T120000Z-0123abcd")
    assert mod.run_cost("20261001T120000Z-0123abcd", start + 1690, {}) == {
        "started_at": "2026-10-01T12:00:00Z", "wall_time_s": 1690}
    assert mod.run_cost("aB3dE6gH", start, {"CLAUDE_EFFORT": "xhigh"}) == {"effort": "xhigh"}
    assert mod.run_cost("aB3dE6gH", start, {}) == {}
    # A clock that reads before the start gives no wall time rather than a negative one.
    assert mod.run_cost("20261001T120000Z-0123abcd", start - 5, {}) == {}
    for odd in ("", "  ", "High", "x" * 40, "high effort", "$(id)"):
        assert mod.run_cost("aB3dE6gH", start, {"CLAUDE_EFFORT": odd}) == {}, odd


def _ts_halt(tmp_path: Path, run_dir: str, env: dict) -> dict:
    run = tmp_path / run_dir
    run.mkdir()
    done = subprocess.run([sys.executable, str(SCRIPT_PATH), "emit-halt", "--workflow", "skf-test-skill",
                           "--run-dir", str(run), "--target", "stderr", "--phase", "init:resolve",
                           "--halt-reason", "helper-failed", "--skill-name", "demo", "--reason", "x"],
                          capture_output=True, timeout=10, cwd=tmp_path, env=env)
    assert done.returncode == 0, done.stderr.decode("utf-8", "replace")
    [line] = done.stderr.decode("utf-8").splitlines()
    return json.loads(line.removeprefix("SKF_TEST_RESULT_JSON: "))


def test_an_envelope_carries_the_cost_its_run_can_know(tmp_path):
    """The run id's clock stamp gives the start and the wall time up to the line, CLAUDE_EFFORT the effort;
    the key comes last, as the schema orders it."""
    env = {k: v for k, v in os.environ.items() if k != "CLAUDE_EFFORT"}
    before = int(time.time())
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime(before - 90))
    envelope = _ts_halt(tmp_path, f"skf-test-skill-{stamp}-0123abcd", {**env, "CLAUDE_EFFORT": "high"})
    cost = envelope["cost"]
    assert list(envelope)[-1] == "cost" and list(cost) == ["started_at", "wall_time_s", "effort"]
    assert cost["started_at"] == time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(before - 90))
    assert 90 <= cost["wall_time_s"] <= 90 + int(time.time()) - before
    assert cost["effort"] == "high"
    # A mktemp run folder records no start, and with no effort set there is no cost at all.
    assert "cost" not in _ts_halt(tmp_path, "skf-test-skill-aB3dE6gH", env)


def _timestamp_bindings() -> dict[str, str]:
    """Each workflow whose run folder is named `<workflow>-{timestamp}`, with the binding its SKILL.md gives the stamp."""
    out = {}
    for skill_md in sorted((ROOT / "skills").glob("skf-*/SKILL.md")):
        text = skill_md.read_text(encoding="utf-8")
        if re.search(r"^\s*- `run_dir` ← `[^`]*-\{timestamp\}`", text, re.M):
            [binding] = re.findall(r"^\s*- `timestamp` ← (.+)$", text, re.M)
            out[skill_md.parent.name] = binding
    return out


def test_every_run_folder_named_for_its_start_is_stamped_in_utc():
    """1381-cost-envelope-1: the emitter reads a `YYYYMMDD-HHmmss` run id as UTC, so each workflow whose run folder
    carries one stamps it in UTC. Audit Skill bound `now`, which runs stamped in local time: east of UTC its cost lost
    the start, west of UTC the wall time grew by the zone's offset."""
    bindings = _timestamp_bindings()
    assert sorted(bindings) == ["skf-audit-skill", "skf-refine-architecture", "skf-verify-stack"]
    for workflow, binding in bindings.items():
        assert "date -u +%Y%m%d-%H%M%S" in binding or binding.startswith("UTC `YYYYMMDD-HHmmss`"), (workflow, binding)
    assert bindings["skf-audit-skill"].startswith("the output of `date -u +%Y%m%d-%H%M%S`")


@pytest.mark.parametrize("tz", ["GST-4", "EST5", "UTC0"], ids=["east-of-utc", "west-of-utc", "utc"])
def test_a_run_stamped_as_audit_skill_binds_it_gives_its_start_in_every_time_zone(tmp_path, tz):
    """1381-cost-envelope-1: an Audit Skill run folder stamped as SKILL.md binds it (`date -u`) gives the same
    start and a wall time of seconds east of UTC, west of UTC and at UTC: the emitter reads the stamp as UTC, never
    in the machine's zone, and an explicit `Z` stamp reads the same."""
    env = {k: v for k, v in os.environ.items() if k != "CLAUDE_EFFORT"}
    env["TZ"] = tz
    before = int(time.time())
    for run_dir, prefix in ((f"skf-audit-skill-{time.strftime('%Y%m%d-%H%M%S', time.gmtime(before - 30))}",
                             "SKF_AUDIT_RESULT_JSON: "),
                            (f"skf-test-skill-{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime(before - 30))}-0123abcd",
                             "SKF_TEST_RESULT_JSON: ")):
        run = tmp_path / run_dir
        run.mkdir()
        workflow = "skf-audit-skill" if run_dir.startswith("skf-audit-skill-") else "skf-test-skill"
        done = subprocess.run([sys.executable, str(SCRIPT_PATH), "emit-halt", "--workflow", workflow,
                               "--run-dir", str(run), "--target", "stderr", "--phase", "init:resolve",
                               "--halt-reason", "helper-missing" if workflow == "skf-audit-skill" else "helper-failed",
                               "--skill-name", "demo", "--reason", "x"],
                              capture_output=True, timeout=10, cwd=tmp_path, env=env)
        assert done.returncode == 0, done.stderr.decode("utf-8", "replace")
        [line] = done.stderr.decode("utf-8").splitlines()
        cost = json.loads(line.removeprefix(prefix))["cost"]
        assert cost["started_at"] == time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(before - 30)), (tz, workflow)
        assert 30 <= cost["wall_time_s"] <= 30 + int(time.time()) - before, (tz, workflow)


def test_a_typed_cost_is_dropped_for_the_stamped_one():
    schema, _ = mod.load_workflow_schema("skf-audit-skill")
    payload = {"status": "success", "skill_name": "demo", "drift_score": "CLEAN", "report_path": "/r.md",
               "next_workflow": None, "audit_ref": "v1", "upstream_moved": False, "upstream_ref": None,
               "cost": {"wall_time_s": 1, "effort": "max"}}
    assert "cost" not in mod.build_envelope(schema, payload, halt=False, stamps={})
    stamped = mod.build_envelope(schema, payload, halt=False, stamps={"cost": {"effort": "low"}})
    assert stamped["cost"] == {"effort": "low"}
    setup, _ = mod.load_workflow_schema("skf-init-forge")
    inner = mod.build_envelope(setup, _baseline_payload(), halt=False, stamps={"cost": {"effort": "low"}})
    assert inner["skf_setup"]["cost"] == {"effort": "low"}
    assert mod._validate_against_schema(inner, setup) == []


@pytest.mark.parametrize("path", COST_SCHEMAS, ids=lambda p: p.name)
def test_every_envelope_schema_declares_the_same_optional_cost_last(path):
    schema = json.loads(path.read_text(encoding="utf-8"))
    wrapper = schema["$defs"]["skf-envelope"]["const"]["wrapper"]
    inner = schema["properties"][wrapper] if wrapper else schema
    assert list(inner["properties"])[-1] == "cost"
    assert "cost" not in inner.get("required", [])
    cost = inner["properties"]["cost"]
    reference = json.loads(COST_SCHEMAS[0].read_text(encoding="utf-8"))["properties"]["cost"]
    assert cost == reference
    assert (cost["type"], cost["additionalProperties"], list(cost["properties"])) == (
        "object", False, ["started_at", "wall_time_s", "effort"])
    # The emitter's own validator reads every keyword the definition uses.
    assert mod._validate_against_schema({"cost": {"wall_time_s": -1}}, {"properties": {"cost": cost}}) != []
    assert mod._validate_against_schema({"cost": {"tokens": 1}}, {"properties": {"cost": cost}}) != []
