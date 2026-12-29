"""Campaign --fail-on-skill-failure (14.1, opt-in): a campaign with a failed skill can end as failed.

Without the flag nothing changes: a campaign whose skills failed finishes
with status success, exit code 0, and skills_failed counting them. With it,
Setup (campaign-state.py init) or a resume (set-campaign) records
campaign.fail_on_skill_failure, and campaign-report.py then writes the
finished campaign's payload as status completed-with-failures and
halt_reason skills-failed, which the shared emitter maps to exit code 14,
the report still written. That is the line 15.0 plans to make the default,
so the flag's users see no change then. The docs, the skill's
flag rows and the step files name the flag, and the docs say 15.0 plans to
make it the default, as ROADMAP does.
"""

from __future__ import annotations

import importlib.util
import json
import pathlib
import re
import subprocess
import sys

import pytest
import yaml
from jsonschema import Draft202012Validator

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
SKILL = REPO_ROOT / "skills" / "skf-campaign"
SCRIPTS = SKILL / "scripts"
EMITTER = REPO_ROOT / "skills" / "bmod-skf" / "scripts" / "skf-emit-result-envelope.py"
ENVELOPE_SCHEMA = REPO_ROOT / "skills" / "bmod-skf" / "scripts" / "schemas" / "skf-campaign-result-envelope.v1.json"
STATE_SCHEMA = SKILL / "assets" / "campaign-state-schema.json"
FLAG = "--fail-on-skill-failure"


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_") + "_fail_on_test", SCRIPTS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


state_helper = _load("campaign-state")
report = _load("campaign-report")


def _skill(name: str, status: str, score: int | None = None) -> dict:
    return {"name": name, "status": status, "depends_on": [], "tier": "A", "pin": None, "brief_path": None,
            "skill_path": f"skills/{name}" if status == "completed" else None, "quality_score": score,
            "workarounds_applied": [], "started_at": "2026-10-01T10:00:00+00:00",
            "completed_at": "2026-10-01T11:00:00+00:00", "commit_sha": None}


def _state(*, failed: bool, flag: bool | None) -> dict:
    campaign = {"name": "demo", "started_at": "2026-10-01T10:00:00+00:00",
                "last_updated": "2026-10-01T12:00:00+00:00", "current_stage": 10,
                "quality_gate": {"hard": "zero-critical-high", "soft_target": 90, "soft_fallback": 80}}
    if flag is not None:
        campaign["fail_on_skill_failure"] = flag
    skills = [_skill("core", "completed", 92), _skill("web", "failed" if failed else "completed", None if failed else 91)]
    return {"campaign": campaign, "skills": skills,
            "dependency_graph": {"execution_order": ["core", "web"], "circular_deps_detected": False}}


def _write_state(tmp_path: pathlib.Path, state: dict) -> pathlib.Path:
    path = tmp_path / "_campaign-state.yaml"
    path.write_text(yaml.safe_dump(state, sort_keys=False), encoding="utf-8")
    return path


def _envelope(context: pathlib.Path) -> dict:
    proc = subprocess.run([sys.executable, str(EMITTER), "emit", "--workflow", "skf-campaign"],
                          input=context.read_text(encoding="utf-8"), capture_output=True, text=True,
                          encoding="utf-8", timeout=30)
    assert proc.returncode == 0, proc.stderr
    [line] = proc.stdout.splitlines()
    prefix = "SKF_CAMPAIGN_RESULT_JSON: "
    assert line.startswith(prefix)
    envelope = json.loads(line[len(prefix):])
    schema = json.loads(ENVELOPE_SCHEMA.read_text(encoding="utf-8"))
    assert not list(Draft202012Validator(schema).iter_errors(envelope))
    return envelope


def _report(tmp_path: pathlib.Path, capsys, state: dict) -> tuple[dict, dict]:
    context = tmp_path / "_result-context.json"
    output = tmp_path / "campaign-report.md"
    rc = report.run(str(_write_state(tmp_path, state)), str(SKILL / "assets" / "campaign-report-template.md"),
                    str(output), str(context), "ws/_campaign-decision-log.md")
    assert rc == 0
    assert output.is_file()
    return json.loads(capsys.readouterr().out), _envelope(context)


# ---------------------------------------------------------------------------
# The finished campaign's envelope
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("flag", [None, False], ids=["absent", "false"])
def test_without_the_flag_a_failed_skill_keeps_exit_code_0(tmp_path, capsys, flag):
    result, envelope = _report(tmp_path, capsys, _state(failed=True, flag=flag))
    assert result["failed_run"] is False
    assert (envelope["status"], envelope["exit_code"], envelope["halt_reason"]) == ("success", 0, None)
    assert (envelope["skills_completed"], envelope["skills_failed"]) == (1, 1)


def test_with_the_flag_a_failed_skill_ends_the_campaign_with_exit_code_14(tmp_path, capsys):
    result, envelope = _report(tmp_path, capsys, _state(failed=True, flag=True))
    assert result["failed_run"] is True
    assert (envelope["status"], envelope["exit_code"], envelope["halt_reason"]) == ("completed-with-failures", 14,
                                                                                   "skills-failed")
    # Every other field is the success one: the report is written and the counts are the run's.
    assert envelope["campaign_report_path"] == result["report_path"]
    assert (envelope["skills_completed"], envelope["skills_failed"]) == (1, 1)
    assert envelope["quality_scores"] == {"core": 92}
    assert "error" not in envelope and "phase" not in envelope


def test_with_the_flag_a_campaign_with_no_failed_skill_still_succeeds(tmp_path, capsys):
    result, envelope = _report(tmp_path, capsys, _state(failed=False, flag=True))
    assert result["failed_run"] is False
    assert (envelope["status"], envelope["exit_code"], envelope["halt_reason"]) == ("success", 0, None)


def test_a_report_that_fails_keeps_report_failure(tmp_path, capsys):
    # The degraded finish wins: the report is missing, which completed-with-failures would hide.
    context = tmp_path / "_result-context.json"
    rc = report.run(str(_write_state(tmp_path, _state(failed=True, flag=True))), str(tmp_path / "missing.md"),
                    str(tmp_path / "r.md"), str(context), "ws/log.md")
    assert rc == 2
    capsys.readouterr()
    envelope = _envelope(context)
    assert (envelope["status"], envelope["exit_code"], envelope["halt_reason"]) == ("error", 10, "report-failure")


def test_the_schema_gives_the_flag_s_finish_its_own_status_and_keeps_every_earlier_value():
    """The flag's finish is a status of its own, the one 15.0 plans as the default, kebab-case like every other
    multi-word status. It keeps halt_reason skills-failed, from which the emitter derives exit code 14 as it
    derives every campaign exit code, and which no other status may carry."""
    schema = json.loads(ENVELOPE_SCHEMA.read_text(encoding="utf-8"))
    meta = schema["$defs"]["skf-envelope"]["const"]
    assert meta["exit_codes"]["skills-failed"] == 14
    assert meta["finish_halt_reasons"] == {"completed-with-failures": "skills-failed"}
    assert meta["success_exit_code"] == 0
    assert schema["properties"]["exit_code"]["enum"] == list(range(0, 1)) + list(range(2, 15))
    # 14.0's values first, unchanged; the new status is added after them
    assert schema["properties"]["status"]["enum"] == ["success", "error", "completed-with-failures"]
    assert schema["properties"]["halt_reason"]["enum"][-1] == "skills-failed"
    status = schema["properties"]["status"]["description"]
    assert "--fail-on-skill-failure" in status and "'completed-with-failures'" in status
    assert "on the completed-with-failures line" in schema["properties"]["halt_reason"]["description"]


@pytest.mark.parametrize("status, halt_reason, exit_code, message", [
    ("error", "skills-failed", 14, "halt_reason 'skills-failed' comes only with status 'completed-with-failures'"),
    ("completed-with-failures", None, 0, "halt_reason must be 'skills-failed' when status is "
                                         "'completed-with-failures'; got None"),
    ("completed-with-failures", "report-failure", 10, "halt_reason must be 'skills-failed'"),
], ids=["the-14.1-pre-release-shape", "no-halt-reason", "another-halt-reason"])
def test_the_emitter_refuses_a_finish_whose_status_and_halt_reason_disagree(tmp_path, status, halt_reason,
                                                                            exit_code, message):
    payload = {"status": status, "halt_reason": halt_reason, "exit_code": exit_code, "skills_completed": 1,
               "skills_failed": 1, "decision_log": "ws/_campaign-decision-log.md"}
    proc = subprocess.run([sys.executable, str(EMITTER), "emit", "--workflow", "skf-campaign"],
                          input=json.dumps(payload), capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert proc.returncode != 0 and message in proc.stdout + proc.stderr, proc.stdout + proc.stderr


def test_the_flag_changes_only_the_status_and_the_exit_code(tmp_path, capsys):
    """Without the flag a campaign with a failed skill still succeeds; with it, the line is the same but for
    its status, halt_reason and exit code (the report written, the counts and scores the run's)."""
    plain_dir, flagged_dir = tmp_path / "plain", tmp_path / "flagged"
    plain_dir.mkdir()
    flagged_dir.mkdir()
    _result, plain = _report(plain_dir, capsys, _state(failed=True, flag=None))
    _result, flagged = _report(flagged_dir, capsys, _state(failed=True, flag=True))
    assert (plain["status"], plain["exit_code"], plain["halt_reason"]) == ("success", 0, None)
    assert (flagged["status"], flagged["exit_code"], flagged["halt_reason"]) == ("completed-with-failures", 14,
                                                                                 "skills-failed")
    differ = {k for k in plain.keys() | flagged.keys()
              if k != "campaign_report_path" and plain.get(k) != flagged.get(k)}
    assert differ == {"status", "exit_code", "halt_reason"}


# ---------------------------------------------------------------------------
# The state keeps the flag
# ---------------------------------------------------------------------------

def _run(capsys, *argv: str) -> tuple[int, dict]:
    rc = state_helper.main(list(argv))
    captured = capsys.readouterr()
    return rc, json.loads(captured.out or captured.err)


TARGETS = {"targets": [{"name": "core", "repo_url": "https://github.com/acme/core", "tier": "A", "pin": "1.0.0",
                        "depends_on": []}], "errors": [], "filled_names": [], "dangling_depends_on": [],
           "tier_inversions": []}


def _init(tmp_path, capsys, *extra):
    targets = tmp_path / "targets.json"
    targets.write_text(json.dumps(TARGETS), encoding="utf-8")
    path = tmp_path / "_campaign-state.yaml"
    rc, out = _run(capsys, "init", "--state-file", str(path), "--targets-file", str(targets), "--name", "demo",
                   "--soft-target", "90", "--soft-fallback", "80", *extra)
    return rc, out, path


def test_init_records_the_flag(tmp_path, capsys):
    rc, out, path = _init(tmp_path, capsys, FLAG)
    assert rc == 0 and "campaign.fail_on_skill_failure=true" in out["changed"]
    state = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert state["campaign"]["fail_on_skill_failure"] is True
    assert state_helper.validation_errors(state) == []


def test_init_without_the_flag_writes_nothing_new(tmp_path, capsys):
    rc, out, path = _init(tmp_path, capsys)
    assert rc == 0 and out["changed"] == ["skills=1", "campaign.quality_gate"]
    assert "fail_on_skill_failure" not in yaml.safe_load(path.read_text(encoding="utf-8"))["campaign"]


def test_set_campaign_records_it_and_later_writes_keep_it(tmp_path, capsys):
    path = _write_state(tmp_path, _state(failed=False, flag=None))
    rc, out = _run(capsys, "set-campaign", "--state-file", str(path), FLAG)
    assert rc == 0 and out["changed"] == ["campaign.fail_on_skill_failure=true"]
    assert _run(capsys, "set-campaign", "--state-file", str(path), "--unattended")[0] == 0
    assert _run(capsys, "set-stage", "--state-file", str(path), "--stage", "10")[0] == 0
    assert yaml.safe_load(path.read_text(encoding="utf-8"))["campaign"]["fail_on_skill_failure"] is True


def test_the_state_schema_takes_it_and_an_older_state_needs_none():
    schema = json.loads(STATE_SCHEMA.read_text(encoding="utf-8"))
    campaign = schema["properties"]["campaign"]
    assert campaign["properties"]["fail_on_skill_failure"]["type"] == ["boolean", "null"]
    assert "fail_on_skill_failure" not in campaign["required"]
    assert state_helper.validation_errors(_state(failed=True, flag=None)) == []
    bad = _state(failed=True, flag=None)
    bad["campaign"]["fail_on_skill_failure"] = "yes"
    assert state_helper.validation_errors(bad)


# ---------------------------------------------------------------------------
# A resume of a finished campaign gives the line it finished with
# ---------------------------------------------------------------------------

def _emit(payload: dict) -> dict:
    context = pathlib.Path(payload.pop("_path"))
    context.write_text(json.dumps(payload), encoding="utf-8")
    return _envelope(context)


def _finish(capsys, state_file: pathlib.Path, context: pathlib.Path) -> dict:
    rc, payload = _run(capsys, "finish-payload", "--state-file", str(state_file), "--context-file", str(context))
    assert rc == 0
    return payload


@pytest.mark.parametrize("flag, expected", [(True, ("completed-with-failures", 14, "skills-failed")),
                                            (None, ("success", 0, None))], ids=["flag", "no-flag"])
def test_a_from_resume_that_finds_nothing_open_keeps_the_finish(tmp_path, capsys, flag, expected):
    # The review's case: skill a completed, b failed, `resume --from b --next` finds nothing after b, and no
    # payload from step-11 is on disk.
    path = _write_state(tmp_path, _state(failed=True, flag=flag))
    rc, point = _run(capsys, "resume", "--state-file", str(path), "--from", "web", "--next")
    assert rc == 0 and (point["complete"], point["reason"]) == (True, "nothing-after-from")
    payload = _finish(capsys, path, tmp_path / "_result-context.json")
    envelope = _emit({**payload, "_path": str(tmp_path / "probe.json")})
    assert (envelope["status"], envelope["exit_code"], envelope["halt_reason"]) == expected
    assert (envelope["skills_completed"], envelope["skills_failed"]) == (1, 1)
    assert envelope["decision_log"] == (tmp_path / "_campaign-decision-log.md").as_posix()


def test_the_payload_step_11_wrote_is_replayed_at_stage_10(tmp_path, capsys):
    state = _state(failed=True, flag=True)
    _result, written = _report(tmp_path, capsys, state)
    path = tmp_path / "_campaign-state.yaml"
    payload = _finish(capsys, path, tmp_path / "_result-context.json")
    assert payload == json.loads((tmp_path / "_result-context.json").read_text(encoding="utf-8"))
    assert _emit({**payload, "_path": str(tmp_path / "probe.json")}) == written


def test_a_payload_an_earlier_campaign_left_is_not_replayed(tmp_path, capsys):
    # Before stage 10 this campaign's step-11 has not run, so a payload on disk is an archived campaign's.
    state = _state(failed=True, flag=True)
    state["campaign"]["current_stage"] = 4
    path = _write_state(tmp_path, state)
    context = tmp_path / "_result-context.json"
    context.write_text('{"status": "success", "skills_completed": 9, "skills_failed": 0}', encoding="utf-8")
    payload = _finish(capsys, path, context)
    assert (payload["status"], payload["halt_reason"]) == ("completed-with-failures", "skills-failed")


def test_a_payload_that_does_not_parse_falls_back_to_the_state(tmp_path, capsys):
    path = _write_state(tmp_path, _state(failed=False, flag=True))
    context = tmp_path / "_result-context.json"
    context.write_text("[half", encoding="utf-8")
    assert _finish(capsys, path, context) == {
        "status": "success", "skills_completed": 2, "skills_failed": 0,
        "decision_log": (tmp_path / "_campaign-decision-log.md").as_posix()}


# ---------------------------------------------------------------------------
# Where the flag is named
# ---------------------------------------------------------------------------

def _text(path: pathlib.Path) -> str:
    return path.read_text(encoding="utf-8")


def test_the_skill_lists_the_flag_in_its_overrides_and_its_inputs_row():
    skill = _text(SKILL / "SKILL.md")
    [row] = [line for line in skill.splitlines() if line.strip().startswith(f"| `{FLAG}` |")]
    assert "exit code 14" in row and "`completed-with-failures`" in row and "`skills-failed`" in row
    assert "instead of `success` and exit code 0" in row and "`error`" not in row
    [inputs] = [line for line in skill.splitlines() if line.startswith("| **Inputs** |")]
    assert f"`{FLAG}` on `campaign` or `campaign resume`" in inputs


def test_setup_and_resume_record_it_and_step_11_reports_it():
    setup = _text(SKILL / "references" / "step-01-setup.md")
    assert "--brief-out \"{briefFile}\" [--notes '<operator notes>'] [--fail-on-skill-failure]" in setup
    resume = _text(SKILL / "references" / "step-resume.md")
    assert f'uv run {{stateScript}} set-campaign --state-file "{{stateFile}}" {FLAG}' in resume
    assert "the four writes below" in resume
    maintenance = _text(SKILL / "references" / "step-11-maintenance.md")
    assert "`failed_run`" in maintenance and "Without the flag a failed skill never fails the campaign." in maintenance
    contracts = _text(SKILL / "references" / "campaign-contracts.md")
    assert re.search(r"^\| 14 +\| skills-failed +\| \*\*with `--fail-on-skill-failure` only\*\*.*"
                     r"\(`status` `completed-with-failures`\)", contracts, re.M)


def test_the_docs_list_the_flag_and_the_15_0_default():
    docs = _text(REPO_ROOT / "docs" / "campaign.md")
    [row] = [line for line in docs.splitlines() if line.startswith(f"| `{FLAG}` |")]
    assert "`exit_code` 14" in row and "`skills_failed` counts it" in row
    assert ("`status` `completed-with-failures`, `halt_reason` `skills-failed` and `exit_code` 14 instead of "
            "`success` and 0") in row
    assert ("15.0 plans to make this the default, with the same status and exit code, so the flag already gives the "
            "line 15.0 will print without it.") in row
    assert "`14` skills-failed, only with `--fail-on-skill-failure`" in docs
    assert "its line's `status` is `completed-with-failures`" in docs
    assert "completed_with_failures" not in docs and "`status` `error`, `halt_reason` `skills-failed`" not in docs
    workflows = _text(REPO_ROOT / "docs" / "workflows.md")
    assert f"Add `{FLAG}` to `campaign` or `campaign resume`" in workflows
    roadmap = _text(REPO_ROOT / "ROADMAP.md")
    assert "Campaign gets an opt-in `--fail-on-skill-failure` flag" in roadmap
    assert ("with exit code 14 and the `completed-with-failures` status. `--fail-on-skill-failure` already gives "
            "that line from 14.1, so the flag's users see no change.") in roadmap
    assert "completed_with_failures" not in roadmap
