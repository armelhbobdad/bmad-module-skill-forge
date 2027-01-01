#!/usr/bin/env python3
"""Tests for skills/skf-forger/scripts/pipeline-gate.py.

The circuit breaker Pipeline Mode (pipeline-mode.md step 4d) runs after AN,
TS, AS or VS instead of reading the result by hand, through
`pipeline-journal.py step --envelope`, which loads these rules in process:
  - every verdict of each gated workflow: TS continues only on PASS routed to
    export (a capped FAIL whose score clears the threshold halts, a fallback
    PASS below the threshold continues, a PASS with an error status halts),
    AN on enough units, AS skips a next US on CLEAN and halts on CRITICAL, VS
    halts on zero coverage and lets NOT_FEASIBLE with coverage on to RA
  - an AS that found upstream moved hands US the new ref in `handoff`, on a
    continue and on a CRITICAL halt alike; every other decision hands on none
  - #1170: given the forge data folder, the skills folder, the sidecar and the
    skill, a CLEAN AS with no upstream move passes over US, TS and EX of a
    skill forge-status.py calls current whose forge-tier.yaml, and
    preferences.yaml when it exists, are no newer than its verdict (`skip`
    `US TS EX`, reason `current`, a message that names TS and EX only where
    they come right after US), without pyyaml; a newer or missing tier
    file, a newer preferences.yaml, an untimed record, a skill with a next
    code, one not in the inventory or a value missing keeps the US skip
  - the envelope line and the result record, errored results, and input the
    gate cannot read, UTF-8 with a byte-order mark included (it halts)
  - step 4d records the envelope the step just printed, never a -latest.json
    record, which may be an earlier run's
  - the gate's fields and value sets match the workflows' own result
    contracts (their envelope schemas once they have them) and the Circuit
    Breakers table, and the call step 4d documents runs as written
  - a stack skill: an AS that halts at CRITICAL or goes on to US, and an AN
    redirect, name the `SS` code that builds it again in their message, and
    decide what they decide for any other skill
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import shlex
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SRC = REPO / "skills"
SCRIPT = SRC / "skf-forger" / "scripts" / "pipeline-gate.py"
PIPELINE_MODE = SRC / "skf-forger" / "references" / "pipeline-mode.md"
CONTRACTS = SRC / "bmod-skf" / "scripts" / "shared" / "references" / "pipeline-contracts.md"
SCHEMAS = SRC / "bmod-skf" / "scripts" / "schemas"
JOURNAL = SRC / "skf-forger" / "scripts" / "pipeline-journal.py"

spec = importlib.util.spec_from_file_location("skf_pipeline_gate", SCRIPT)
mod = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(mod)


def envelope(code: str, **fields) -> str:
    return f"{mod.ENVELOPES[code]}: {json.dumps(fields)}"


def ts_envelope(verdict, next_workflow, **extra) -> str:
    fields = {"status": "success", "skill_name": "demo", "verdict": verdict, "score": 91,
              "threshold": 90, "report_path": "/f/demo/1.0.0/test-report-demo-x.md",
              "next_workflow": next_workflow, "exit_code": 0, "halt_reason": None}
    fields.update(extra)
    return envelope("TS", **fields)


def decide(code: str, text: str, **kwargs) -> dict:
    return mod.gate(code, text, **kwargs)


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


# --------------------------------------------------------------------------
# TS: only PASS goes on to export
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "verdict,next_workflow,exit_code,reason",
    [
        pytest.param("FAIL", "update-skill", 2, "FAIL", id="fail"),
        pytest.param("INCONCLUSIVE", None, 3, "INCONCLUSIVE", id="inconclusive"),
        pytest.param("pass-with-drift", "update-skill", 4, "pass-with-drift", id="pass-with-drift"),
    ],
)
def test_ts_halts_on_every_verdict_but_pass(verdict, next_workflow, exit_code, reason):
    d = decide("TS", ts_envelope(verdict, next_workflow, exit_code=exit_code))
    assert d["decision"] == "halt"
    assert d["reason"] == reason
    assert "not exported" in d["message"]


def test_ts_continues_on_pass_routed_to_export():
    d = decide("TS", ts_envelope("PASS", "export-skill"))
    assert d == {"code": "TS", "decision": "continue", "reason": None, "skip": None,
                 "message": "TS verdict PASS: the skill goes on to export.", "handoff": None}


def test_ts_halts_on_a_capped_fail_whose_score_clears_the_threshold():
    """A post-score cap forces FAIL without lowering the score: the verdict decides."""
    d = decide("TS", ts_envelope("FAIL", "update-skill", score=94, threshold=80, exit_code=2))
    assert (d["decision"], d["reason"]) == ("halt", "FAIL")


def test_ts_continues_on_a_fallback_pass_below_the_threshold():
    """TS's 80% floor settles 85 against 90 as PASS; the gate compares no score."""
    text = ts_envelope("PASS", "export-skill", score=85, threshold=90,
                       threshold_fallback=True, original_threshold=90)
    assert decide("TS", text)["decision"] == "continue"


def test_ts_hard_gate_block_halts_with_the_verdict():
    text = ts_envelope("FAIL", "update-skill", status="error", score=None, threshold=None,
                       exit_code=2, halt_reason="hard-gate-blocked")
    d = decide("TS", text)
    assert (d["decision"], d["reason"]) == ("halt", "FAIL")
    assert "hard-gate-blocked" in d["message"]


def test_ts_error_before_a_verdict_halts_with_its_reason():
    text = ts_envelope(None, None, status="error", score=None, threshold=None,
                       report_path=None, exit_code=1, halt_reason="forge-tier-missing")
    assert decide("TS", text)["reason"] == "forge-tier-missing"


def test_ts_pass_not_routed_to_export_halts():
    d = decide("TS", ts_envelope("PASS", "update-skill"))
    assert (d["decision"], d["reason"]) == ("halt", "not-routed-to-export")


@pytest.mark.parametrize(
    "text,reason",
    [
        pytest.param(json.dumps({"status": "failed", "summary": {"result": "PASS"}}), "failed",
                     id="failed-record"),
        pytest.param(ts_envelope("PASS", "export-skill", status="error", exit_code=1,
                                 halt_reason="report-anchor-missing"), "report-anchor-missing",
                     id="error-envelope"),
    ],
)
def test_ts_pass_with_an_error_status_halts(text, reason):
    """An errored result halts, as the gate's contract says, a PASS included."""
    d = decide("TS", text, next_code="EX")
    assert (d["decision"], d["reason"]) == ("halt", reason)
    assert "not exported" in d["message"]


@pytest.mark.parametrize(
    "result,decision,reason",
    [
        pytest.param("PASS", "continue", None, id="pass"),
        pytest.param("PASS_WITH_DRIFT", "halt", "pass-with-drift", id="pass-with-drift"),
        pytest.param("FAIL", "halt", "FAIL", id="fail"),
        pytest.param("INCONCLUSIVE", "halt", "INCONCLUSIVE", id="inconclusive"),
    ],
)
def test_ts_reads_the_result_record(result, decision, reason):
    """skf-test-skill-result-latest.json spells the verdict in summary.result."""
    record = {"status": "success", "outputs": [{"type": "report", "path": "test-report-demo-x.md"}],
              "summary": {"score": 88, "threshold": 80, "result": result, "testMode": "naive"}}
    d = decide("TS", json.dumps(record, indent=2))
    assert (d["decision"], d["reason"]) == (decision, reason)


@pytest.mark.parametrize(
    "verdict,reason",
    [pytest.param("MAYBE", "unknown-verdict", id="unknown"), pytest.param(None, "no-verdict", id="missing")],
)
def test_ts_halts_without_a_verdict_it_knows(verdict, reason):
    assert decide("TS", ts_envelope(verdict, None))["reason"] == reason


# --------------------------------------------------------------------------
# AN: enough skillable units
# --------------------------------------------------------------------------


def an_envelope(confirmed, **extra) -> str:
    fields = {"status": "success", "report_path": "/f/analysis-report.md",
              "brief_paths": [f"/f/u{i}/skill-brief.yaml" for i in range(confirmed)],
              "unit_counts": {"confirmed": confirmed, "skipped": 0, "maybe": 0},
              "exit_code": 0, "halt_reason": None, "mode": "auto"}
    fields.update(extra)
    return envelope("AN", **fields)


def test_an_halts_on_zero_units():
    d = decide("AN", an_envelope(0))
    assert (d["decision"], d["reason"]) == ("halt", "no-skillable-units")


@pytest.mark.parametrize("confirmed", [1, 3])
def test_an_continues_with_units(confirmed):
    d = decide("AN", an_envelope(confirmed))
    assert d["decision"] == "continue"
    assert f"{confirmed} skillable unit(s)" in d["message"]


def test_an_min_raises_the_bar():
    assert decide("AN", an_envelope(2), minimum=3)["reason"] == "units-below-min"
    assert decide("AN", an_envelope(3), minimum=3)["decision"] == "continue"


def test_an_counts_the_briefs_of_a_record():
    record = {"status": "success", "outputs": [
        {"type": "report", "path": "analysis-report.md"},
        {"type": "config", "path": "/f/a/skill-brief.yaml"},
        {"type": "config", "path": "/f/b/skill-brief.yaml"},
    ], "summary": {}}
    d = decide("AN", json.dumps(record))
    assert d["decision"] == "continue"
    assert "2 skillable unit(s)" in d["message"]


def test_an_counts_brief_paths_without_unit_counts():
    text = envelope("AN", status="success", brief_paths=["/f/a/skill-brief.yaml"])
    assert decide("AN", text)["decision"] == "continue"


@pytest.mark.parametrize(
    "fields,reason",
    [
        pytest.param({"status": "redirect", "redirect_to": "US", "skill_name": "hono"}, "redirect", id="redirect"),
        pytest.param({"status": "skipped", "brief_paths": [], "unit_counts": {"confirmed": 0},
                      "skipped_reason": "Existing skill for hono"}, "skipped", id="skipped"),
        pytest.param({"status": "error", "exit_code": 3, "halt_reason": "pin-invalid"}, "pin-invalid", id="error"),
        pytest.param({"status": "success"}, "units-unknown", id="no-count"),
    ],
)
def test_an_halts_without_a_brief_to_go_on_with(fields, reason):
    d = decide("AN", envelope("AN", **fields))
    assert (d["decision"], d["reason"]) == ("halt", reason)


# --------------------------------------------------------------------------
# AS: CLEAN skips a next US, CRITICAL halts
# --------------------------------------------------------------------------


def as_envelope(drift_score, **extra) -> str:
    fields = {"status": "success", "skill_name": "demo", "drift_score": drift_score,
              "report_path": "/f/drift-report.md", "next_workflow": None, "exit_code": 0,
              "halt_reason": None}
    fields.update(extra)
    return envelope("AS", **fields)


@pytest.mark.parametrize(
    "severity,next_code,decision,skip",
    [
        pytest.param("CLEAN", "US", "skip", "US", id="clean-before-us"),
        pytest.param("CLEAN", "TS", "continue", None, id="clean-before-ts"),
        pytest.param("CLEAN", None, "continue", None, id="clean-last"),
        pytest.param("MINOR", "US", "continue", None, id="minor"),
        pytest.param("SIGNIFICANT", "US", "continue", None, id="significant"),
        pytest.param("CRITICAL", "US", "halt", None, id="critical"),
    ],
)
def test_as_severities(severity, next_code, decision, skip):
    d = decide("AS", as_envelope(severity), next_code=next_code)
    assert (d["decision"], d["skip"]) == (decision, skip)
    if decision == "skip":
        assert d["reason"] == "CLEAN"
        assert d["message"] == "No drift detected: skipping update."
    if decision == "halt":
        assert d["reason"] == "CRITICAL"


def test_as_reads_the_record_severity():
    record = {"status": "success", "outputs": [], "summary": {"drift_count": 0, "severity": "CLEAN"}}
    assert decide("AS", json.dumps(record), next_code="us")["decision"] == "skip"


@pytest.mark.parametrize(
    "fields,decision",
    [
        pytest.param({"next_workflow": "update-skill", "upstream_moved": True, "upstream_ref": "v1.3.0"},
                     "continue", id="upstream-moved"),
        pytest.param({"next_workflow": None, "upstream_moved": False, "upstream_ref": None}, "skip",
                     id="upstream-unchanged"),
    ],
)
def test_a_clean_audit_reaches_us_when_upstream_moved(fields, decision):
    """#588: a headless `maintain` after an upstream release reaches US. The
    audited tree can read CLEAN while the skill is pinned to an older ref;
    AS then routes to update-skill, and the gate follows the route."""
    d = decide("AS", as_envelope("CLEAN", **fields), next_code="US")
    assert d["decision"] == decision
    if decision == "continue":
        assert d["skip"] is None and "v1.3.0" in d["message"]
        assert d["handoff"] == {"target_ref": "v1.3.0"}
    else:
        assert d["handoff"] is None
    record = {"status": "success", "summary": {"severity": "CLEAN", "next_workflow": fields["next_workflow"]}}
    assert decide("AS", json.dumps(record), next_code="US")["decision"] == decision


@pytest.mark.parametrize(
    "severity,decision",
    [
        pytest.param("CLEAN", "continue", id="clean"),
        pytest.param("MINOR", "continue", id="minor"),
        pytest.param("SIGNIFICANT", "continue", id="significant"),
        pytest.param("CRITICAL", "halt", id="critical"),
    ],
)
def test_an_audit_that_found_upstream_moved_hands_us_the_new_ref(severity, decision):
    """determinism-1: the gate, not the model, carries AS's `upstream_ref` on as
    `handoff.target_ref`, so a `maintain` update reads the ref the audit found. A
    CRITICAL halt carries it too: its review-drift-report repair resumes at US."""
    moved = {"next_workflow": "update-skill", "upstream_moved": True, "upstream_ref": " v1.3.0 "}
    d = decide("AS", as_envelope(severity, **moved), next_code="US")
    assert (d["decision"], d["handoff"]) == (decision, {"target_ref": "v1.3.0"})
    record = {"status": "success", "summary": {"severity": severity, "next_workflow": "update-skill",
                                                "upstream_moved": True, "upstream_ref": "v1.3.0"}}
    assert decide("AS", json.dumps(record), next_code="US")["handoff"] == {"target_ref": "v1.3.0"}


@pytest.mark.parametrize(
    "fields",
    [
        pytest.param({"upstream_moved": False, "upstream_ref": "v1.3.0"}, id="not-moved"),
        pytest.param({"upstream_moved": True, "upstream_ref": None}, id="no-ref"),
        pytest.param({"upstream_moved": True, "upstream_ref": "  "}, id="blank-ref"),
        pytest.param({"upstream_moved": "true", "upstream_ref": "v1.3.0"}, id="moved-not-a-boolean"),
        pytest.param({}, id="no-fields"),
    ],
)
def test_an_audit_hands_on_no_ref_unless_upstream_moved_to_one(fields):
    d = decide("AS", as_envelope("MINOR", next_workflow="update-skill", **fields), next_code="US")
    assert (d["decision"], d["handoff"]) == ("continue", None)


def test_a_skipped_update_and_the_other_gates_hand_on_nothing():
    clean = decide("AS", as_envelope("CLEAN", upstream_moved=True, upstream_ref="v1.3.0"), next_code="US")
    assert (clean["decision"], clean["handoff"]) == ("skip", None)
    for d in (decide("TS", ts_envelope("FAIL", "update-skill")), decide("AN", "", next_code=None),
              decide("AS", as_envelope(None, status="error", halt_reason="skill-not-found"))):
        assert d["handoff"] is None, d


@pytest.mark.parametrize(
    "text,reason",
    [
        pytest.param(as_envelope(None, status="error", exit_code=3, halt_reason="skill-not-found"),
                     "skill-not-found", id="error"),
        pytest.param(as_envelope("HIGH"), "unknown-severity", id="unknown"),
        pytest.param(as_envelope(None), "no-severity", id="missing"),
    ],
)
def test_as_halts_without_a_severity_it_knows(text, reason):
    assert decide("AS", text, next_code="US")["reason"] == reason


# --------------------------------------------------------------------------
# VS: zero coverage halts, NOT_FEASIBLE with coverage goes on to RA
# --------------------------------------------------------------------------


# --------------------------------------------------------------------------
# AS: a CLEAN audit of a skill that is current passes over US, TS and EX (#1170)
# --------------------------------------------------------------------------

TESTED = datetime(2026, 3, 1, 12, 0, 0, tzinfo=timezone.utc)  # the demo skill's test record
TEST_RESULT = "skf-test-skill-result-latest.json"
CURRENT_MESSAGE = ("No drift detected and demo is current: its active version 1.0.0 passed its test and is the "
                   "exported one, and the forge tier has not changed since that test: skipping US, and TS and EX "
                   "where they come right after it. Run TS demo to test it again.")


def _write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(json.dumps(value).encode("utf-8"))


def _link_active(active_link: Path, version: str) -> None:
    """active -> version, with the Windows junction fallback test-skf-skill-inventory.py uses."""
    try:
        active_link.symlink_to(version)
        return
    except OSError as e:
        if os.name != "nt" or getattr(e, "winerror", None) not in (1314, 5):
            raise
    abs_target = (active_link.parent / version).resolve()
    done = subprocess.run(["cmd", "/c", "mklink", "/J", str(active_link), str(abs_target)],
                          capture_output=True, text=True, timeout=30)
    assert done.returncode == 0, done.stderr or done.stdout


def _set_time(path: Path, when: datetime) -> None:
    os.utime(path, (when.timestamp(), when.timestamp()))


def current_project(root: Path, name: str = "demo", *, verdict: str = "PASS", exported: str | None = "1.0.0",
                    tested: str | None = "2026-03-01T12:00:00Z", tier_at: datetime | None = TESTED - timedelta(hours=1),
                    prefs_at: datetime | None = None, drift: bool = False) -> dict:
    """A project whose skill forge-status.py calls current by default: version 1.0.0 is active, PASSed its test at
    TESTED and is the exported one, with no audit on record, and forge-tier.yaml was last written an hour before
    the test; preferences.yaml is written, at `prefs_at`, only when that is given. Returns the gate's four keyword
    arguments."""
    forge, skills, sidecar = root / "forge", root / "skills", root / "sidecar"
    package = skills / name / "1.0.0" / name
    package.mkdir(parents=True)
    package.joinpath("SKILL.md").write_bytes(f"---\nname: {name}\n---\n# {name}\n".encode("utf-8"))
    _write_json(package / "metadata.json", {"name": name, "version": "1.0.0", "generated_by": "create-skill"})
    _link_active(skills / name / "active", "1.0.0")
    if exported is not None:
        _write_json(skills / ".export-manifest.json", {
            "schema_version": "2", "updated_at": "2026-03-01T13:00:00Z",
            "exports": {name: {"active_version": exported,
                               "versions": {exported: {"last_exported": "2026-03-01", "status": "active"}}}}})
    record = {"runId": "20260301T120000Z-0000beef", "summary": {"result": verdict}}
    if tested is not None:
        record["timestamp"] = tested
    _write_json(forge / name / "1.0.0" / TEST_RESULT, record)
    if drift:
        _write_json(forge / name / "1.0.0" / "audit-skill-result-latest.json",
                    {"timestamp": "2026-03-02T09:00:00Z", "summary": {"severity": "MINOR"}})
    sidecar.mkdir(parents=True)
    if tier_at is not None:
        tier = sidecar / "forge-tier.yaml"
        tier.write_bytes(b"tier: Forge\n")
        _set_time(tier, tier_at)
    if prefs_at is not None:
        preferences = sidecar / "preferences.yaml"
        preferences.write_bytes(b"tier_override: Deep\n")
        _set_time(preferences, prefs_at)
    return {"forge_data_folder": str(forge), "skills_output_folder": str(skills), "sidecar": str(sidecar),
            "skill": name}


def _today(d: dict) -> None:
    """The CLEAN skip of a skill not known to be current: US alone, as before #1170."""
    assert (d["decision"], d["reason"], d["skip"], d["message"]) == (
        "skip", "CLEAN", "US", "No drift detected: skipping update."), d


def test_a_clean_audit_of_a_current_skill_passes_over_us_ts_and_ex(tmp_path):
    folders = current_project(tmp_path)
    d = decide("AS", as_envelope("CLEAN"), next_code="US", **folders)
    assert (d["decision"], d["reason"], d["skip"], d["handoff"]) == ("skip", "current", "US TS EX", None), d
    assert d["message"] == CURRENT_MESSAGE
    assert mod.current_skill(**folders)["name"] == "demo"


def test_a_clean_skip_says_when_upstream_was_not_checked(tmp_path):
    """A skill with no clone to ask through read CLEAN on every `maintain` run, and nothing said that a newer upstream
    would not show. An envelope that holds no `upstream_moved` at all gets the message of before."""
    unasked = " The audit did not check whether upstream moved."
    folders = current_project(tmp_path)
    for moved, added in ((None, unasked), (False, "")):
        d = decide("AS", as_envelope("CLEAN", upstream_moved=moved, upstream_ref=None), next_code="US")
        assert (d["decision"], d["skip"], d["message"]) == ("skip", "US", "No drift detected: skipping update." + added)
        d = decide("AS", as_envelope("CLEAN", upstream_moved=moved, upstream_ref=None), next_code="US", **folders)
        assert (d["decision"], d["skip"], d["message"]) == ("skip", "US TS EX", CURRENT_MESSAGE + added)
    for severity in ("MINOR", "CRITICAL"):
        assert unasked not in decide("AS", as_envelope(severity, upstream_moved=None), next_code="US")["message"]


def test_a_result_record_says_it_too():
    """The record keeps `upstream_moved` in its `summary`, where the gate reads every other value of it."""
    for moved, added in ((None, " The audit did not check whether upstream moved."), (False, "")):
        record = {"status": "success", "summary": {"severity": "CLEAN", "upstream_moved": moved}}
        d = mod._gate_as(record, "US")
        assert (d["skip"], d["message"]) == ("US", "No drift detected: skipping update." + added)
    for summary in ({"severity": "CLEAN"}, {"severity": "CLEAN", "next_workflow": None}):
        assert mod._gate_as({"summary": summary}, "US")["message"] == "No drift detected: skipping update."


def test_drift_measured_against_another_commit_is_said():
    """No decision moves: the message alone tells such drift from the skill's own."""
    said = " The drift was measured against another commit than the one the skill was built from."
    warning = "baseline_tree_unavailable: fetch-failed, read ddddddd instead"
    for severity, message in (("MINOR", "AS drift severity MINOR."), ("SIGNIFICANT", "AS drift severity SIGNIFICANT."),
                              ("CRITICAL", "AS found CRITICAL drift: review the drift report, then run US on the skill.")):
        plain, warned = (decide("AS", as_envelope(severity, next_workflow="update-skill", warnings=warnings), next_code="US")
                         for warnings in (["upstream_tree_unavailable: fetch-failed"], [warning]))
        assert (plain["message"], warned["message"]) == (message, message + said)
        assert {**plain, "message": ""} == {**warned, "message": ""}


@pytest.mark.parametrize("warnings, said", [
    (["map_entries_not_confirmed: 76"], " The audit could not confirm 76 exports of the provenance map."),
    (["snapshot_warning: x", "map_entries_not_confirmed: 1"],
     " The audit could not confirm 1 export of the provenance map."),
    (["map_entries_not_confirmed: {count}"],
     " The audit could not confirm some exports of the provenance map."),
    (["signatures_not_graded: 3"],
     " The audit read another signature for 3 exports and graded none: see the drift report."),
    (["signatures_not_graded: 1", "map_entries_not_confirmed: 2"],
     " The audit could not confirm 2 exports of the provenance map. The audit read another signature for 1 export and "
     "graded none: see the drift report."),
    (["map_entries_without_source_file: a"], ""), ([], ""), (None, ""),
], ids=["count", "one", "no number", "signatures", "both", "another warning", "empty", "none"])
def test_a_clean_skip_says_what_the_audit_could_not_confirm(tmp_path, warnings, said):
    """CLEAN leaves those exports out, and a current skill's skip passes over the test that would check them. No
    decision moves, and the upstream sentence still comes last."""
    folders, asked = current_project(tmp_path), " The audit did not check whether upstream moved."
    for given, reason in (({}, "CLEAN"), (folders, "current")):
        for extra, last in (({"upstream_moved": False}, ""), ({"upstream_moved": None}, asked)):
            plain, warned = (decide("AS", as_envelope("CLEAN", **extra, **more), next_code="US", **given)
                             for more in ({}, {"warnings": warnings}))
            assert plain["reason"] == reason and plain["message"].endswith(last)
            assert warned["message"] == plain["message"].removesuffix(last) + said + last
            assert {**plain, "message": ""} == {**warned, "message": ""}


def test_a_tier_file_written_at_the_verdicts_time_still_counts_as_unchanged(tmp_path):
    folders = current_project(tmp_path, tier_at=TESTED)
    assert decide("AS", as_envelope("CLEAN"), next_code="US", **folders)["skip"] == "US TS EX"


@pytest.mark.parametrize("prefs_at", [TESTED - timedelta(days=3), TESTED], ids=["older", "at-the-verdict"])
def test_a_preferences_file_no_newer_than_the_verdict_keeps_the_skip(tmp_path, prefs_at):
    """preferences.yaml's `tier_override` sets the tier TS runs at: one written before the test changed nothing."""
    folders = current_project(tmp_path, prefs_at=prefs_at)
    d = decide("AS", as_envelope("CLEAN"), next_code="US", **folders)
    assert (d["skip"], d["reason"]) == ("US TS EX", "current"), d


@pytest.mark.parametrize("state", [
    pytest.param({"tier_at": TESTED + timedelta(seconds=1)}, id="tier-file-newer"),
    pytest.param({"tier_at": None}, id="tier-file-missing"),
    pytest.param({"prefs_at": TESTED + timedelta(seconds=1)}, id="preferences-newer"),
    pytest.param({"tier_at": TESTED - timedelta(days=1), "prefs_at": TESTED + timedelta(days=1)},
                 id="tier-override-changed-after-the-test"),
    pytest.param({"tested": None}, id="untimed-record"),
    pytest.param({"tested": "yesterday"}, id="unreadable-record-time"),
    pytest.param({"verdict": "FAIL"}, id="fail"),
    pytest.param({"verdict": "INCONCLUSIVE"}, id="inconclusive"),
    pytest.param({"exported": None}, id="not-exported"),
    pytest.param({"exported": "0.9.0"}, id="older-version-exported"),
    pytest.param({"drift": True}, id="drift-on-record"),
])
def test_a_skill_that_is_not_current_keeps_ts_and_ex(tmp_path, state):
    folders = current_project(tmp_path, **state)
    _today(decide("AS", as_envelope("CLEAN"), next_code="US", **folders))


def test_a_skill_not_in_the_inventory_keeps_ts_and_ex(tmp_path):
    folders = {**current_project(tmp_path), "skill": "ghost"}
    _today(decide("AS", as_envelope("CLEAN"), next_code="US", **folders))
    for skill in ("../demo", "demo/1.0.0", ".."):
        _today(decide("AS", as_envelope("CLEAN"), next_code="US", **{**folders, "skill": skill}))


def test_upstream_moved_keeps_the_rule_of_today(tmp_path):
    folders = current_project(tmp_path)
    _today(decide("AS", as_envelope("CLEAN", upstream_moved=True, upstream_ref="v2"), next_code="US", **folders))
    moved = decide("AS", as_envelope("CLEAN", upstream_moved=True, upstream_ref="v2", next_workflow="update-skill"),
                   next_code="US", **folders)
    assert (moved["decision"], moved["handoff"]) == ("continue", {"target_ref": "v2"})


@pytest.mark.parametrize("missing", ["forge_data_folder", "skills_output_folder", "sidecar", "skill"])
def test_a_value_missing_keeps_the_rule_of_today(tmp_path, missing):
    folders = {**current_project(tmp_path), missing: None}
    _today(decide("AS", as_envelope("CLEAN"), next_code="US", **folders))


STACK = "a stack skill, which Update Skill refuses and Create Stack Skill builds again"
INPUTS = "with the inputs the stack was built with"


def _stack(folders: dict, *, composed: bool = False) -> str:
    """Makes the project's skill a stack; returns the code that builds it again."""
    name = folders["skill"]
    package = Path(folders["skills_output_folder"]) / name / "1.0.0" / name
    _write_json(package / "metadata.json", {"name": name, "version": "1.0.0", "generated_by": "create-stack-skill",
                                            "skill_type": "stack"})
    _write_json(Path(folders["forge_data_folder"]) / name / "1.0.0" / "provenance-map.json",
                {"entries": [], **({"constituents": [{"skill_name": "hono"}]} if composed else {})})
    return f"SS {name} mode=compose" if composed else f"SS {name}"


@pytest.mark.parametrize("composed", [False, True], ids=["code-mode", "compose-mode"])
@pytest.mark.parametrize("severity,fields", [
    pytest.param("CRITICAL", {"next_workflow": "update-skill"}, id="critical"),
    pytest.param("SIGNIFICANT", {}, id="significant"),
    pytest.param("MINOR", {}, id="minor"),
    pytest.param("CLEAN", {"next_workflow": "update-skill", "upstream_moved": True, "upstream_ref": "v2.0.0"},
                 id="upstream-moved"),
    pytest.param("CLEAN", {"next_workflow": "create-stack-skill", "upstream_moved": True, "upstream_ref": "v2.0.0"},
                 id="upstream-moved-stack-route"),
])
def test_an_audit_of_a_stack_names_create_stack_skill(tmp_path, severity, fields, composed):
    """The message alone changes: the decision, reason, skip and handoff are those of any other skill."""
    folders = current_project(tmp_path)
    before = decide("AS", as_envelope(severity, **fields), next_code="US", **folders)
    code = _stack(folders, composed=composed)
    after = decide("AS", as_envelope(severity, **fields), next_code="US", **folders)
    assert {**after, "message": None} == {**before, "message": None}
    if severity == "CRITICAL":
        assert before["message"] == "AS found CRITICAL drift: review the drift report, then run US on the skill."
        assert after["message"] == (f"AS found CRITICAL drift: review the drift report, then run {code}, {INPUTS}: it is "
                                    f"{STACK}.")
    else:
        assert after["message"] == f"{before['message']} demo is {STACK}: run {code} in place of US, {INPUTS}."


def test_a_stack_with_no_us_step_ahead_gets_the_message_of_any_other_skill(tmp_path):
    folders = current_project(tmp_path)
    _stack(folders)
    assert decide("AS", as_envelope("MINOR"), next_code="TS", **folders)["message"] == "AS drift severity MINOR."
    assert decide("AS", as_envelope("CLEAN"), next_code="US", **folders)["message"] == CURRENT_MESSAGE


def test_the_message_needs_no_sidecar(tmp_path):
    """The sidecar says whether a skill is current, never whether it is a stack."""
    folders = {**current_project(tmp_path), "sidecar": None}
    _stack(folders)
    assert "then run SS demo, " in decide("AS", as_envelope("CRITICAL"), next_code="US", **folders)["message"]


def test_an_audit_given_a_path_names_the_stack_its_result_names(tmp_path):
    """The chain's bracket holds the path; only the look-up of the stack takes the name from the audit's line."""
    folders = current_project(tmp_path)
    by_path = {**folders, "skill": f"{folders['skills_output_folder']}/demo/1.0.0/demo"}
    _today(decide("AS", as_envelope("CLEAN", skill_name="demo"), next_code="US", **by_path))
    assert "then run US on the skill." in decide("AS", as_envelope("CRITICAL", skill_name="demo"), next_code="US",
                                                 **by_path)["message"]
    code = _stack(folders)
    moved = {"next_workflow": "update-skill", "upstream_moved": True, "upstream_ref": "v2.0.0"}
    for severity, fields in (("CRITICAL", {}), ("MINOR", {}), ("CLEAN", moved)):
        line = as_envelope(severity, skill_name="demo", **fields)
        assert decide("AS", line, next_code="US", **by_path) == decide("AS", line, next_code="US", **folders)
        assert f"run {code}" in decide("AS", line, next_code="US", **by_path)["message"]
    for unnamed in (None, "a/b", 3):
        line = as_envelope("CRITICAL", skill_name=unnamed)
        assert decide("AS", line, next_code="US", **by_path)["message"].endswith("then run US on the skill.")
    # A bracket that names a skill wins over the line, and with no skill given nothing is looked up.
    for skill in ("other", None):
        given = {**folders, "skill": skill}
        assert decide("AS", as_envelope("CRITICAL", skill_name="demo"), next_code="US", **given)["message"].endswith(
            "then run US on the skill.")


@pytest.mark.parametrize("missing", ["forge_data_folder", "skills_output_folder", "skill"])
def test_with_a_value_missing_the_message_names_us(tmp_path, missing):
    folders = current_project(tmp_path)
    _stack(folders)
    d = decide("AS", as_envelope("CRITICAL"), next_code="US", **{**folders, missing: None})
    assert d["message"].endswith("then run US on the skill.")
    assert decide("AS", as_envelope("MINOR"), next_code="US", **{**folders, missing: None})["message"] == (
        "AS drift severity MINOR.")


@pytest.mark.parametrize("composed", [False, True], ids=["code-mode", "compose-mode"])
def test_an_redirect_to_a_stack_names_create_stack_skill(tmp_path, composed):
    folders = current_project(tmp_path)
    line = envelope("AN", status="redirect", redirect_to="US", skill_name="demo", skill_path="/skills/demo")
    # AN's own `skill` is the target it was given, never the skill it redirects to.
    values = {**folders, "skill": "https://github.com/acme/demo"}
    before = decide("AN", line, **values)
    assert (before["reason"], before["message"]) == ("redirect", "AN routed the target to an update of demo: run US demo.")
    code = _stack(folders, composed=composed)
    after = decide("AN", line, **values)
    assert after == {**before, "message": f"AN routed the target to an update of demo, {STACK}: run {code}, {INPUTS}."}
    assert decide("AN", line) == before
    unnamed = decide("AN", envelope("AN", status="redirect"), **values)
    assert unnamed["message"] == "AN routed the target to an update of the existing skill: run US the existing skill."


def test_no_forge_status_or_no_inventory_names_us_for_a_stack(tmp_path, monkeypatch):
    folders = current_project(tmp_path)
    _stack(folders)
    with monkeypatch.context() as m:
        m.setattr(mod, "FORGE_STATUS", tmp_path / "missing.py")
        assert "run US on the skill" in decide("AS", as_envelope("CRITICAL"), next_code="US", **folders)["message"]
    empty = {**folders, "skills_output_folder": str(tmp_path / "none")}
    assert "run US on the skill" in decide("AS", as_envelope("CRITICAL"), next_code="US", **empty)["message"]


def test_no_forge_status_or_no_inventory_keeps_the_rule_of_today(tmp_path, monkeypatch):
    folders = current_project(tmp_path)
    _today(decide("AS", as_envelope("CLEAN"), next_code="US", **{**folders,
                                                                "skills_output_folder": str(tmp_path / "none")}))
    monkeypatch.setattr(mod, "FORGE_STATUS", tmp_path / "absent.py")
    _today(decide("AS", as_envelope("CLEAN"), next_code="US", **folders))


@pytest.mark.parametrize(("severity", "next_code", "decision"), [
    ("MINOR", "US", "continue"), ("SIGNIFICANT", "US", "continue"), ("CLEAN", "TS", "continue"),
    ("CLEAN", None, "continue"), ("CRITICAL", "US", "halt")])
def test_the_folders_change_no_other_as_decision(tmp_path, severity, next_code, decision):
    folders = current_project(tmp_path)
    d = decide("AS", as_envelope(severity), next_code=next_code, **folders)
    assert d == decide("AS", as_envelope(severity), next_code=next_code) and d["decision"] == decision


def test_the_folders_are_read_for_as_only(tmp_path):
    folders = current_project(tmp_path)
    assert decide("TS", ts_envelope("PASS", "export-skill"), next_code="EX", **folders)["decision"] == "continue"


def test_cli_passes_the_four_values_to_the_as_gate(tmp_path):
    folders = current_project(tmp_path)
    flags = ["--forge-data-folder", folders["forge_data_folder"], "--skills-output-folder",
             folders["skills_output_folder"], "--sidecar", folders["sidecar"], "--skill", "demo"]
    p = _run("--code", "AS", "--next", "US", *flags, stdin=as_envelope("CLEAN") + "\n")
    assert p.returncode == 0, p.stdout + p.stderr
    assert (json.loads(p.stdout)["skip"], json.loads(p.stdout)["reason"]) == ("US TS EX", "current")
    p = _run("--code", "AS", "--next", "US", *flags[:-2], stdin=as_envelope("CLEAN") + "\n")
    assert json.loads(p.stdout)["skip"] == "US"
    help_text = _run("--help").stdout
    for flag in ("--forge-data-folder", "--skills-output-folder", "--sidecar", "--skill"):
        assert flag in help_text, flag


def test_the_current_skill_rule_runs_without_pyyaml(tmp_path):
    """The gate declares no dependency: forge-status.py's rules it loads read no YAML."""
    folders = current_project(tmp_path)
    code = (
        "import importlib.util, json, sys\n"
        "sys.modules['yaml'] = None  # any `import yaml` now raises\n"
        f"spec = importlib.util.spec_from_file_location('gate', {str(SCRIPT)!r})\n"
        "gate = importlib.util.module_from_spec(spec)\n"
        "spec.loader.exec_module(gate)\n"
        f"d = gate.gate('AS', {as_envelope('CLEAN')!r}, next_code='US', **json.loads({json.dumps(folders)!r}))\n"
        "print(d['skip'])\n"
    )
    p = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, encoding="utf-8", timeout=120)
    assert p.returncode == 0 and p.stdout.strip() == "US TS EX", p.stdout + p.stderr
    assert re.search(r'^# dependencies = \[\]$', _read(SCRIPT), re.M)


def vs_envelope(verdict, **extra) -> str:
    fields = {"status": "success", "report_path": "/f/feasibility-report-p-x.md",
              "report_latest_path": "/f/feasibility-report-p-latest.md", "overall_verdict": verdict,
              "coverage_percentage": 100, "recommendation_count": 0, "exit_code": 0, "halt_reason": None}
    fields.update(extra)
    return envelope("VS", **fields)


@pytest.mark.parametrize(
    "verdict,coverage,decision,reason",
    [
        pytest.param("FEASIBLE", 100, "continue", None, id="feasible"),
        pytest.param("CONDITIONALLY_FEASIBLE", 75, "continue", None, id="conditionally-feasible"),
        pytest.param("NOT_FEASIBLE", 60, "continue", None, id="not-feasible-blocked-pair"),
        pytest.param("NOT_FEASIBLE", 0, "halt", "zero-coverage", id="not-feasible-zero-coverage"),
    ],
)
def test_vs_verdicts(verdict, coverage, decision, reason):
    """RA takes a Blocked integration as a critical issue, so only a VS that
    verified nothing (zero coverage, the rollup's first rung) stops it."""
    d = decide("VS", vs_envelope(verdict, coverage_percentage=coverage), next_code="RA")
    assert (d["decision"], d["reason"]) == (decision, reason)


@pytest.mark.parametrize(
    "coverage,decision",
    [pytest.param(0, "halt", id="zero-coverage"), pytest.param(50, "continue", id="blocked-pair")],
)
def test_vs_reads_the_record_verdict_and_coverage(coverage, decision):
    record = {"status": "success", "summary": {"overallVerdict": "NOT_FEASIBLE", "coveragePercentage": coverage}}
    assert decide("VS", json.dumps(record))["decision"] == decision


@pytest.mark.parametrize(
    "text,reason",
    [
        pytest.param(vs_envelope(None, status="error", exit_code=4, halt_reason="write-failed"),
                     "write-failed", id="error"),
        pytest.param(vs_envelope("BLOCKED"), "unknown-verdict", id="unknown"),
        pytest.param(vs_envelope(None), "no-verdict", id="missing"),
        pytest.param(vs_envelope("FEASIBLE", coverage_percentage=None), "no-coverage", id="no-coverage"),
        pytest.param(vs_envelope("FEASIBLE", coverage_percentage=150), "unknown-coverage", id="coverage-over-100"),
        pytest.param(vs_envelope("FEASIBLE", coverage_percentage=True), "unknown-coverage", id="coverage-not-a-number"),
    ],
)
def test_vs_halts_without_a_verdict_it_knows(text, reason):
    assert decide("VS", text)["reason"] == reason


# --------------------------------------------------------------------------
# Reading the input
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text,reason",
    [
        pytest.param("", "no-result", id="empty"),
        pytest.param("  \n", "no-result", id="blank"),
        pytest.param("the workflow crashed", "result-unreadable", id="prose"),
        pytest.param("[1, 2]", "result-unreadable", id="not-an-object"),
        pytest.param("SKF_TEST_RESULT_JSON: {not json}", "result-unreadable", id="bad-envelope"),
        pytest.param(envelope("AS", status="success", drift_score="CLEAN"), "wrong-result", id="other-workflow"),
    ],
)
def test_a_result_the_gate_cannot_read_halts(text, reason):
    d = decide("TS", text)
    assert (d["decision"], d["reason"]) == ("halt", reason)


def test_the_last_envelope_of_the_code_wins_among_other_lines():
    text = "\n".join([
        "Pipeline [4/5]: Starting TS (Test Skill)...",
        ts_envelope("FAIL", "update-skill"),
        envelope("AN", status="success", unit_counts={"confirmed": 1}),
        "  " + ts_envelope("PASS", "export-skill") + "  ",
        "Pipeline [4/5]: TS complete.",
    ])
    assert decide("TS", text)["decision"] == "continue"


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------


def _run(*args, stdin=""):
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        input=stdin, capture_output=True, text=True, encoding="utf-8", timeout=60,
    )


def test_cli_reads_stdin():
    p = _run("--code", "ts", stdin=ts_envelope("INCONCLUSIVE", None) + "\n")
    assert p.returncode == 0, p.stderr
    out = json.loads(p.stdout)
    assert (out["code"], out["decision"], out["reason"]) == ("TS", "halt", "INCONCLUSIVE")


def test_cli_reads_a_result_file(tmp_path):
    saved = tmp_path / "audit-record.json"
    saved.write_text(json.dumps({"status": "success", "summary": {"severity": "CLEAN"}}), encoding="utf-8")
    p = _run("--code", "AS", "--next", "US", "--result", str(saved))
    assert p.returncode == 0, p.stderr
    assert json.loads(p.stdout)["skip"] == "US"


def _run_bytes(*args, stdin: bytes):
    return subprocess.run([sys.executable, str(SCRIPT), *args], input=stdin, capture_output=True, timeout=60)


def test_cli_halts_on_input_that_is_not_utf8(tmp_path):
    raw = b'SKF_TEST_RESULT_JSON: {"status":"success","verdict":"PASS\xff"}\n'
    p = _run_bytes("--code", "TS", stdin=raw)
    assert p.returncode == 0, p.stderr
    assert json.loads(p.stdout.decode("utf-8"))["reason"] == "result-unreadable"
    saved = tmp_path / "envelope.txt"
    saved.write_bytes(raw)
    assert json.loads(_run("--code", "TS", "--result", str(saved)).stdout)["reason"] == "result-unreadable"


def test_cli_drops_a_byte_order_mark(tmp_path):
    record = b"\xef\xbb\xbf" + json.dumps({"status": "success", "summary": {"severity": "CLEAN"}}).encode("utf-8")
    p = _run_bytes("--code", "AS", "--next", "US", stdin=record)
    assert p.returncode == 0, p.stderr
    assert json.loads(p.stdout.decode("utf-8"))["skip"] == "US"
    saved = tmp_path / "audit-record.json"
    saved.write_bytes(record)
    assert json.loads(_run("--code", "AS", "--next", "US", "--result", str(saved)).stdout)["skip"] == "US"


def test_cli_passes_the_an_minimum():
    p = _run("--code", "AN", "--min", "4", stdin=an_envelope(3))
    assert json.loads(p.stdout)["reason"] == "units-below-min"


def test_cli_reads_non_ascii_as_utf8():
    p = _run("--code", "AN", stdin=an_envelope(1, report_path="/f/Proyecto café → report.md"))
    assert p.returncode == 0, p.stderr
    assert json.loads(p.stdout)["decision"] == "continue"


def test_cli_halts_on_an_unreadable_result_file(tmp_path):
    p = _run("--code", "VS", "--result", str(tmp_path / "missing.json"))
    assert p.returncode == 0, p.stderr
    assert json.loads(p.stdout)["reason"] == "result-unreadable"


@pytest.mark.parametrize(
    "args",
    [pytest.param(["--code", "EX"], id="ungated-code"), pytest.param([], id="no-code"),
     pytest.param(["--code", "TS", "--min", "many"], id="bad-min")],
)
def test_cli_usage_errors_exit_two(args):
    p = _run(*args)
    assert p.returncode == 2
    assert p.stdout == ""


# --------------------------------------------------------------------------
# The gate matches the contracts it enforces
# --------------------------------------------------------------------------


def _section(text: str, heading: str) -> str:
    m = re.search(rf"^{re.escape(heading)}\s*$(.*?)(?=^## |\Z)", text, re.M | re.S)
    assert m, f"section {heading!r} not found"
    return m.group(1)


def _workflow_text(skill: str) -> str:
    """Every Markdown file of a workflow: its result contract may live in any."""
    return "\n".join(_read(p) for p in sorted((SRC / skill).rglob("*.md")))


def _envelope_schema(stem: str) -> dict | None:
    """A workflow's envelope schema, once a later package adds it (W3 to W5)."""
    path = SCHEMAS / f"skf-{stem}-result-envelope.v1.json"
    return json.loads(_read(path)) if path.exists() else None


def _schema_fields(schema: dict) -> dict:
    """The envelope's properties, inside the wrapper the schema names, if any."""
    meta = schema.get("$defs", {}).get("skf-envelope", {}).get("const", {})
    props = schema.get("properties", {})
    return props[meta["wrapper"]].get("properties", {}) if meta.get("wrapper") else props


def _schema_values(node: dict) -> set[str]:
    """The strings a schema property allows, through anyOf and oneOf."""
    values = {v for v in node.get("enum", []) if isinstance(v, str)}
    for key in ("anyOf", "oneOf"):
        for sub in node.get(key, []):
            values |= _schema_values(sub)
    return values


# Each gated workflow: its envelope schema's stem, its skill folder, the
# envelope fields the gate reads, and the field whose values the rule knows.
GATED = {
    "TS": ("test", "skf-test-skill", ("verdict", "next_workflow"), "verdict"),
    "AN": ("analyze", "skf-analyze-source", ("unit_counts", "brief_paths"), None),
    "AS": ("audit", "skf-audit-skill", ("drift_score", "next_workflow", "upstream_ref"), "drift_score"),
    "VS": ("verify-stack", "skf-verify-stack", ("overall_verdict", "coverage_percentage"), "overall_verdict"),
}
RULE_VALUES = {
    "TS": set(mod.TS_VERDICTS.values()),
    "AS": set(mod.AS_SEVERITIES),
    "VS": set(mod.VS_VERDICTS),
}


def _prose_values(code: str, text: str) -> list[set[str]]:
    """The value sets a workflow's prose lists for the field its rule reads."""
    if code == "TS":
        return [set(m.split("|")) for m in re.findall(r'"verdict":"([A-Za-z-]+(?:\|[A-Za-z-]+)+)"', text)]
    if code == "AS":
        return [set(m.split("|")) for m in re.findall(r'"drift_score":"([A-Z]+(?:\|[A-Z]+)+)\|null"', text)]
    return [set(re.findall(r"`(FEASIBLE|CONDITIONALLY_FEASIBLE|NOT_FEASIBLE)`", text))]


def test_every_gated_code_is_described():
    assert set(GATED) == set(mod.GATED_CODES) == set(mod.ENVELOPES)


@pytest.mark.parametrize("code", sorted(GATED))
def test_each_workflow_prints_the_envelope_fields_the_gate_reads(code):
    """The envelope prefix and fields come from the workflow's envelope schema
    once it has one, else from the envelope lines its prose shows."""
    stem, skill, fields, _ = GATED[code]
    schema = _envelope_schema(stem)
    if schema is not None:
        assert schema["$defs"]["skf-envelope"]["const"]["prefix"] == mod.ENVELOPES[code]
        missing = [f for f in fields if f not in _schema_fields(schema)]
    else:
        lines = [line for line in _workflow_text(skill).splitlines() if f"{mod.ENVELOPES[code]}: {{" in line]
        assert lines, f"{skill} prints no {mod.ENVELOPES[code]} line"
        missing = [f for f in fields if not any(f'"{f}"' in line for line in lines)]
    assert not missing, (code, missing)


@pytest.mark.parametrize("code", sorted(RULE_VALUES))
def test_the_value_sets_match_the_workflow_contracts(code):
    """The values each rule knows are the ones the workflow's own contract lists."""
    stem, skill, _, field = GATED[code]
    schema = _envelope_schema(stem)
    if schema is not None:
        assert _schema_values(_schema_fields(schema).get(field, {})) == RULE_VALUES[code]
    else:
        found = _prose_values(code, _workflow_text(skill))
        assert RULE_VALUES[code] in found, found


def test_ts_routes_only_pass_to_export():
    """The TS rule rests on TS naming export-skill as the route of PASS."""
    lines = _workflow_text("skf-test-skill").splitlines()
    schema = _envelope_schema("test")
    if schema is not None:
        lines.append("next_workflow " + json.dumps(_schema_fields(schema).get("next_workflow", {})))
    assert any(re.search(r"next_workflow.*export-skill.*\bPASS\b", line) for line in lines)


def test_the_circuit_breaker_table_names_what_the_gate_decides():
    rows = {}
    for line in _section(_read(CONTRACTS), "## Circuit Breakers").splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) == 4 and re.fullmatch(r"[A-Z]{2}", cells[0]):
            rows[cells[0]] = " ".join(cells[1:])
    # CS and EX halt on a status of their own, which the journal reads (#1168).
    assert set(rows) - {"CS", "EX"} == set(mod.GATED_CODES)
    for code, tokens in {"TS": ("PASS", "FAIL", "INCONCLUSIVE", "pass-with-drift", "`verdict`",
                                "`summary.result`", "next_workflow"),
                         "AN": ("unit_counts.confirmed", "min: 1"),
                         "AS": ("CRITICAL", "CLEAN", "`drift_score`", "`summary.severity`"),
                         "VS": ("`zero-coverage`", "NOT_FEASIBLE", "`coverage_percentage`",
                                "`summary.coveragePercentage`", "`overall_verdict`",
                                "`summary.overallVerdict`")}.items():
        for token in tokens:
            assert token in rows[code], (code, token)
    assert "score below" not in rows["TS"].lower()
    assert "All integrations blocked" not in rows["VS"]
    assert "pipeline-gate.py" in _section(_read(CONTRACTS), "## Circuit Breakers")


def _step_4d() -> str:
    text = _read(PIPELINE_MODE)
    start = text.index("   - d. **Record the step**")
    return text[start:text.index("   - e. **", start)]


def _documented_step_call() -> tuple[str, str]:
    """The call step 4d documents: its words after the script and its heredoc delimiter."""
    m = re.search(r"```bash\n\s*uv run \"\{skill-root\}/scripts/pipeline-journal\.py\" (step .+?--envelope) <<'(\w+)'\n.*?\n\s*\2\n\s*```",
                  _step_4d(), re.S)
    assert m, "step 4d must show the journal's step --envelope call with a quoted heredoc"
    return m.group(1), m.group(2)


def _journal(*args, stdin=""):
    p = subprocess.run([sys.executable, str(JOURNAL), *args], input=stdin, capture_output=True, text=True,
                       encoding="utf-8", timeout=60)
    assert p.returncode == 0, p.stdout + p.stderr
    return json.loads(p.stdout)


@pytest.mark.parametrize(("severity", "decision"), [("CLEAN", "skip"), ("MINOR", "continue")])
def test_step_4d_call_runs_the_gate_as_written(tmp_path, severity, decision):
    """`maintain`: the journal hands the gate the next plan code, so a CLEAN audit passes over US."""
    synopsis, _ = _documented_step_call()
    started = _journal("start", "--run-root", str(tmp_path / "runs"), stdin="maintain demo\n")
    values = {"<journal>": started["journal"], "<code>": "AS", "{forge_data_folder}": str(tmp_path / "forge"),
              "{skills_output_folder}": str(tmp_path / "skills"), "{sidecar_path}": str(tmp_path / "sidecar")}
    argv = [values.get(word, word) for word in shlex.split(synopsis)]
    assert not [w for w in argv if re.search(r"[{<][a-z_-]+[}>]", w)], argv
    out = _journal(*argv, stdin=as_envelope(severity) + "\n")
    assert out["gate"] == decide("AS", as_envelope(severity), next_code="US")
    assert out["gate"]["decision"] == decision
    expected = ("TS", True) if decision == "skip" else ("US", False)
    assert (out["next"]["code"], bool(out["skipped"])) == expected


def test_step_4d_gates_the_envelope_the_step_just_printed():
    """A -latest.json record may not describe this run: TS writes its record
    before its health-check halt, whose envelope carries no verdict, and its
    coverage and coherence aborts and its step-completeness and report-anchor
    halts write none, leaving an earlier run's record in place. Gated on this
    run's envelope, the pipeline halts; the earlier PASS record would export."""
    this_run = ts_envelope(None, None, status="error", score=None, threshold=None, exit_code=1,
                           halt_reason="step-completeness-violation")
    earlier_record = json.dumps({"status": "success", "summary": {"result": "PASS", "score": 92}})
    assert decide("TS", this_run, next_code="EX")["decision"] == "halt"
    assert decide("TS", earlier_record, next_code="EX")["decision"] == "continue"
    step = _step_4d()
    assert "--result" not in step
    assert "never a `-latest.json` result file" in step
    # A step that printed no envelope: the empty heredoc halts.
    assert "leave the heredoc empty" in step and "`no-result`" in step
    assert (decide("TS", "", next_code="EX")["decision"], decide("TS", "")["reason"]) == ("halt", "no-result")


def test_step_4d_passes_an_min_only_when_the_plan_has_one(tmp_path):
    """The journal hands the gate AN's plan `min`, and the default 1 for forge-auto's AN, whose `min` is
    null (`--min null` is a usage error of the gate's own CLI)."""
    assert "with the next code in the plan and AN's plan `min`" in _step_4d()
    assert _run("--code", "AN", "--min", "null", stdin=an_envelope(1)).returncode == 2
    for invocation, decision in (("AN[min:2] CS TS EX", "halt"), ("forge-auto https://github.com/a/b", "continue")):
        started = _journal("start", "--run-root", str(tmp_path), stdin=invocation + "\n")
        out = _journal("step", "--journal", started["journal"], "--code", "AN", "--envelope", stdin=an_envelope(1))
        assert out["gate"]["decision"] == decision, invocation


def test_step_4d_acts_on_the_decision_and_compares_no_score():
    step = _step_4d()
    for word in ("`continue`", "`skip`", "`halt`", "`reason`", "`message`", "--threshold",
                 "`FAIL`", "`INCONCLUSIVE`", "`pass-with-drift`"):
        assert word in step, word
    assert "Compare no score with a threshold here" in step
    assert "validate it against the threshold" not in _read(PIPELINE_MODE)


def test_the_ts_to_ex_rule_has_one_home_in_the_contracts():
    """Step 4d runs the gate; the contracts state when EX runs after TS, and
    the run procedure keeps no copy of that rule."""
    assert "`TS` followed by `EX`" not in _section(_read(PIPELINE_MODE), "## Special behaviors")
    contracts = _read(CONTRACTS)
    ts_ex = next(line for line in _section(contracts, "## Data Flow").splitlines() if line.startswith("| TS | EX |"))
    assert "below the circuit-breaker threshold" not in ts_ex
    assert "`next_workflow` is `export-skill`" in ts_ex
    ts_row = next(line for line in _section(contracts, "## Circuit Breakers").splitlines() if line.startswith("| TS |"))
    for verdict in ("FAIL", "INCONCLUSIVE", "pass-with-drift", "post-score cap"):
        assert verdict in ts_ex + ts_row, verdict
