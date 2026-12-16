#!/usr/bin/env python3
"""A workflow never runs its on_complete customization without saying so (#1315, Skill Forge 14.1).

`workflow.on_complete` runs as the run ends: a shell command in most workflows, an instruction in
Setup Forge and Verify Stack. One shared reference, skills/bmod-skf/scripts/shared/references/on-complete-disclosure.md,
holds the two things every run does about it, and each step that runs the hook points at it:

- section 1: before the emitter builds the result envelope, record a fixed warning that says a hook is
  set, so a headless or quiet caller, which reads only the envelope, sees it (Campaign records it after
  its hook, which runs before its envelope);
- section 2: once the hook has run, display "Ran the on_complete hook from your customization: ...", the
  value's first 80 characters in an interactive run only.

The value never reaches a result file or headless output (review round 1 of #1375): a user may keep a
webhook URL or a token in it, in the `.user.toml` file git ignores, while result files sit in committed
folders and headless output lands in CI logs.

This file finds every step file that runs the hook and checks that it points at both sections in that
order, and it runs section 1's command against the real emitter: the entry reaches the envelope as
written, holds nothing of the value, and changes nothing but `warnings`.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
SRC = REPO / "skills"
SHARED = SRC / "bmod-skf" / "scripts" / "shared" / "references" / "on-complete-disclosure.md"
POINTER = "{project-root}/_bmad/skf/scripts/shared/references/on-complete-disclosure.md"
EMITTER = SRC / "bmod-skf" / "scripts" / "skf-emit-result-envelope.py"

# A step runs the hook where it hands it to the shell or carries out the instruction.
RUNS_HOOK = re.compile(r"\{onCompleteCommand\} --result-path|run `\{onComplete\}|carry out that instruction now")
# The emitter call that builds the run's envelope (Setup Forge's names no --workflow).
EMITS = re.compile(r"uv run \{emitEnvelopeHelper\} emit ")

SITES = {
    "skf-analyze-source/references/auto-docs-only.md",
    "skf-analyze-source/references/generate-briefs.md",
    "skf-analyze-source/references/step-auto-scope.md",
    "skf-audit-skill/references/report.md",
    "skf-brief-skill/references/step-auto-validate.md",
    "skf-brief-skill/references/write-brief.md",
    "skf-campaign/references/step-11-maintenance.md",
    "skf-create-skill/references/report.md",
    "skf-create-stack-skill/references/report.md",
    "skf-drop-skill/references/report.md",
    "skf-export-skill/references/summary.md",
    "skf-init-forge/references/report.md",
    "skf-quick-skill/references/finalize.md",
    "skf-refine-architecture/references/report.md",
    "skf-rename-skill/references/report.md",
    "skf-test-skill/references/report.md",
    "skf-update-skill/references/report.md",
    "skf-verify-stack/references/report.md",
}
# Campaign runs its hook before its envelope, so it names the hook after running it.
HOOK_BEFORE_ENVELOPE = {"skf-campaign/references/step-11-maintenance.md"}


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _hook_files() -> set[str]:
    found = set()
    for path in SRC.glob("skf-*/**/*.md"):
        if RUNS_HOOK.search(_read(path)):
            found.add(path.relative_to(SRC).as_posix())
    return found


def test_the_test_knows_every_step_that_runs_the_hook():
    """A new step that runs on_complete fails here until it is added, and so must disclose it."""
    assert _hook_files() == SITES


@pytest.mark.parametrize("site", sorted(SITES))
def test_each_step_that_runs_the_hook_points_at_both_sections(site):
    text = _read(SRC / site)
    assert f"{POINTER} section 2 gives" in text, site
    assert "section 1 says" in text, site
    record = text.index("section 1 says")
    hook = RUNS_HOOK.search(text).start()
    shown = text.index(f"{POINTER} section 2 gives", hook)
    assert hook < shown, f"{site}: the line is displayed before the hook runs"
    emits = [m.start() for m in EMITS.finditer(text)]
    assert emits, site
    if site in HOOK_BEFORE_ENVELOPE:
        assert hook < record < emits[-1], f"{site}: the hook is named after it runs and before the envelope"
        assert "uv run {emitEnvelopeHelper} emit --workflow skf-campaign < {resultContextFile}\n```" in text
        assert 'add `--run-dir "{run_dir}"` to the emit command, whichever payload it reads' in text
        assert "_on-complete" not in text
        # a run folder of its own under .skf-run, never in the committed campaign workspace, removed either way
        assert 'mktemp -d "{project-root}/_bmad-output/.skf-run/skf-campaign-XXXXXXXX"' in text
        assert 'remove that folder whether or not the emitter printed a line: `rm -rf "{run_dir}"`' in text
    else:
        assert any(record < e < hook for e in emits), f"{site}: the warning is recorded before the envelope is built"


ENTRY = "on_complete: set by your customization; this workflow runs it as it ends, unless it reports skipping it"


def test_the_shared_reference_gives_the_line_and_the_warning():
    text = _read(SHARED)
    assert re.findall(r"^## (\d)\. ", text, flags=re.M) == ["1", "2"]
    first = text[text.index("## 1. "):text.index("## 2. ")]
    second = text[text.index("## 2. "):]
    # Section 1 records fixed text: the value, which can hold a URL or a token, never reaches a result file.
    assert f"--warning '{ENTRY}'" in _record_command()
    assert "{onCompleteCommand}" not in first and "80 characters" not in first
    assert "holds nothing of the value" in first
    assert "a warning never changes a run's `status` or exit code" in first
    # Section 2: the value only in an interactive run; a headless run's output lands in CI logs.
    assert ('- In an interactive run: "Ran the on_complete hook from your customization: <its first 80 '
            'characters>"') in second
    assert '- In a headless run: "Ran the on_complete hook from your customization.", without the value.' in second
    assert "cut after its 80th character, with `...` added when it was longer" in second
    assert "instruction from your customization" not in text
    assert "a quiet Setup Forge run, which displays nothing but its envelope, displays neither line" in " ".join(
        second.split()).replace("A quiet", "a quiet")


def test_stack_and_export_record_the_entry_in_their_own_warning_forms():
    """Stack's warnings read `[<step>/<severity>] <code>: <message>` and Export's `<code>: <skill>: <detail>`."""
    text = " ".join(_read(SHARED).split())
    schemas = SRC / "bmod-skf" / "scripts" / "schemas"
    stack = json.loads(_read(schemas / "skf-stack-result-envelope.v1.json"))["properties"]["warnings"]["description"]
    export = json.loads(_read(schemas / "skf-export-result-envelope.v1.json"))["properties"]["warnings"]["description"]
    assert "'[<step>/<severity>] <code>: <message>'" in stack and "'<code>: <skill>: <detail>'" in export
    assert "so it records `[step-09/info] on_complete: set by your customization; ...`" in text
    assert "so it records `on_complete: -: set by your customization; ...` (`-` because the hook names no skill)" in text
    assert "# Step 9: Stack Skill Report" in _read(SRC / "skf-create-stack-skill" / "references" / "report.md")
    run_folder = _read(SRC / "skf-export-skill" / "references" / "result-envelope.md")
    assert "summary.md \u00a76 also records `on_complete: -: ...` before its emitter" in run_folder
    campaign = json.loads(_read(schemas / "skf-campaign-result-envelope.v1.json"))["properties"]["warnings"]
    assert "the on_complete entry step 11 \u00a74 records" in campaign["description"]


def test_update_skill_names_the_hook_only_when_a_run_can_run_it():
    text = _read(SRC / "skf-update-skill" / "references" / "report.md")
    assert ("When it is non-empty, and `detect_only_mode` and `dry_run_mode` are both false (a read-only run never "
            "runs the hook), name it among the run's warnings") in text


def test_no_record_command_carries_the_value():
    """No step hands the hook's value to the run sink, the result file or the result line."""
    for site in sorted(SITES):
        for line in _read(SRC / site).splitlines():
            if "record --run-dir" in line:
                assert "onComplete" not in line and "on_complete}" not in line, (site, line)


def test_setup_forge_names_the_hook_only_in_the_quiet_envelope():
    """A quiet Setup Forge run displays nothing but its envelope, so the envelope carries the hook instead."""
    text = _read(SRC / "skf-init-forge" / "references" / "report.md")
    section_4 = text[text.index("### 4. "):text.index("### 5. ")]
    assert ("When `{quiet_mode}` is true, `{onCompleteCommand}` is non-empty and `{require_tier_satisfied}` is not "
            "`false` (only then does section 5 carry out the hook)") in section_4
    # The record leaves warnings.jsonl in the run folder; section 4 deletes it so section 5's rmdir succeeds.
    assert 'delete the warning it read with `rm -f "{run_dir}/warnings.jsonl"`' in section_4
    assert section_4.index("**On-complete disclosure.**") < section_4.index("uv run {emitEnvelopeHelper} emit")
    assert "a quiet run displays nothing about it but its envelope, which section 4 made name the hook." in text


def test_the_module_installs_the_shared_reference():
    record = _read(SRC / "bmod-skf" / "bmod.toml")
    assert '"scripts/shared/references/on-complete-disclosure.md",' in record


def _record_command() -> str:
    text = _read(SHARED)
    [fence] = re.findall(r"```bash\n(.*?)```", text, flags=re.S)
    return fence


def _emit(run_dir: Path | None, payload: dict, cwd: Path) -> dict:
    args = [sys.executable, str(EMITTER), "emit", "--workflow", "skf-campaign"]
    if run_dir is not None:
        args += ["--run-dir", str(run_dir)]
    proc = subprocess.run(args, input=json.dumps(payload), capture_output=True, text=True, encoding="utf-8",
                          timeout=60, cwd=cwd)
    assert proc.returncode == 0, proc.stderr
    [line] = [l for l in proc.stdout.splitlines() if l.startswith("SKF_CAMPAIGN_RESULT_JSON: ")]
    return json.loads(line.split(": ", 1)[1])


@pytest.mark.skipif(os.name == "nt" or shutil.which("bash") is None, reason="POSIX shell")
def test_the_recorded_warning_reaches_the_envelope_and_changes_nothing_else(tmp_path):
    run_dir = tmp_path / ".skf-run" / "skf-campaign-abcd1234"
    run_dir.mkdir(parents=True)
    command = (_record_command().replace("uv run {emitEnvelopeHelper}", f'"{sys.executable}" "{EMITTER.as_posix()}"')
               .replace("{run_dir}", run_dir.as_posix()))
    proc = subprocess.run(["bash", "-c", command], capture_output=True, text=True, encoding="utf-8", timeout=60,
                          cwd=tmp_path)
    assert proc.returncode == 0, proc.stderr
    [recorded] = (run_dir / "warnings.jsonl").read_text(encoding="utf-8").splitlines()
    assert json.loads(recorded) == ENTRY
    warning = ENTRY

    payload = {"status": "success", "skills_completed": 2, "skills_failed": 1,
               "campaign_report_path": "/w/campaign-report.md", "decision_log": "/w/_campaign-decision-log.md"}
    named = _emit(run_dir, payload, tmp_path)
    plain = _emit(None, payload, tmp_path)
    assert named["warnings"] == [warning]
    assert {k: v for k, v in named.items() if k != "warnings"} == plain
    assert named["status"] == "success" and named["exit_code"] == 0
