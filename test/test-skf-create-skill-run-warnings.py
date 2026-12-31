#!/usr/bin/env python3
"""What Create Skill knows reaches the warnings of its result line.

- Step 7 §3a kept the license helper's warnings for the evidence report alone,
  so SKF_CREATE_SKILL_RESULT_JSON lacked them, while Update Skill records the
  same ones.
- Step 6 §7a records the note that the recorded commit does not hold the
  source files as they were read.

The calls the steps give run here with the real helpers.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parent.parent
REFS = REPO / "skills" / "skf-create-skill" / "references"
SCRIPTS = REPO / "skills" / "bmod-skf" / "scripts"
GENERATE, VALIDATE = REFS / "generate-artifacts.md", REFS / "validate.md"
RECORD = 'uv run {emitEnvelopeHelper} record --run-dir "{run_dir}" --warnings-file '
LICENSE_JSON, VERIFY_JSON = '"{run_dir}/upstream-license.json"', '"{verify_json}"'


def _section(path: Path, start: str, end: str) -> str:
    text = path.read_text(encoding="utf-8")
    assert text.count(start) == 1, start
    body = text[text.index(start):]
    return body[:body.index(end, len(start))]


def _run(script: str, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-B", str(SCRIPTS / script), *args], capture_output=True, text=True,
                          encoding="utf-8", timeout=300)


def _sink(run_dir: Path) -> list[str]:
    path = run_dir / "warnings.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []


@pytest.mark.parametrize("path", [GENERATE, VALIDATE])
def test_the_step_binds_the_helper_that_records(path):
    front = yaml.safe_load(path.read_text(encoding="utf-8").split("---\n")[1])
    assert front["emitEnvelopeHelper"] == "{project-root}/_bmad/skf/scripts/skf-emit-result-envelope.py"


def test_step_7_records_the_license_warnings():
    section = _section(GENERATE, "### 3a. Ship the Upstream License", "\n### ")
    assert f'ship --package "{{skill_package}}" --source-root "{{source_root}}" > {LICENSE_JSON}\n' in section
    [done] = [line for line in section.splitlines() if line.startswith("- **0:**")]
    assert f"{RECORD}{LICENSE_JSON}` from `{{project-root}}`, and continue to §4." in done
    [unread] = [line for line in section.splitlines() if line.startswith("- **1** ")]
    # The code and the words Update Skill has, by the way §4b records a skipped scan: never through the shell's words.
    assert "upstream-license-not-shipped: {the message the helper printed on stderr}" in unread
    assert "record it as §4b records a skipped scan, from `{run_dir}/license-warning.txt`, and continue to §4." in unread
    scan = _section(GENERATE, "**A skipped scan goes to the run log too**", "\n\n")
    assert "with a file write, never `echo`" in scan and '--warning "$(cat "{run_dir}/security-warning.txt")"' in scan
    # The user sees them, and the evidence report keeps them.
    assert "Display each of its `warnings` and keep them for §4b, which writes them into the evidence report" in section


def test_the_license_warnings_reach_the_run_log(tmp_path):
    source, package, run_dir = tmp_path / "src", tmp_path / "demo", tmp_path / "run"
    (source / "bin").mkdir(parents=True)
    (package / "scripts").mkdir(parents=True)
    run_dir.mkdir()
    for folder in (source / "bin", package / "scripts"):
        (folder / "cli.js").write_text("run();\n", encoding="utf-8")
    (package / "metadata.json").write_text(json.dumps(
        {"name": "demo", "version": "1.0.0", "scripts": [{"file": "scripts/cli.js", "source_file": "bin/cli.js"}]}), encoding="utf-8")
    ship = _run("skf-upstream-license.py", "ship", "--package", str(package), "--source-root", str(source))
    assert ship.returncode == 0, ship.stderr
    saved = run_dir / "upstream-license.json"
    saved.write_text(ship.stdout, encoding="utf-8")
    record = _run("skf-emit-result-envelope.py", "record", "--run-dir", str(run_dir), "--warnings-file", str(saved))
    assert (record.returncode, record.stderr) == (0, "")
    [warning] = _sink(run_dir)
    assert warning.startswith("upstream-license: ") and warning == json.loads(ship.stdout)["warnings"][0]


def test_step_6_notes_what_the_recorded_commit_does_not_hold():
    section = _section(VALIDATE, "### 7a. Verify Provenance Lines and Citation Prefixes", "\n### ")
    call = section[section.index("uv run {verifyProvenanceCompletenessHelper} verify"):]
    assert "    --check-commit \\\n" in call[:call.index("```")]
    [note] = [line for line in section.splitlines() if line.startswith("**The recorded commit.**")]
    assert "add it to the evidence report's Remaining Warnings" in note
    assert f"record it with `{RECORD}{VERIFY_JSON}`. The second run repeats it: record nothing from that one." in note
    assert "It is a note only: it changes neither the `Provenance lines` result nor anything else." in note
    assert section.rstrip().endswith("This section never halts.")
    # The second run removes the first run's JSON and can leave none, so the note is recorded before the fixes.
    assert "this first run's `warnings` hold one line" in note and "Before any fix, display it" in note
    assert section.index("When no JSON is there after the call") < section.index(note) < section.index("Fix the findings that have one answer")


@pytest.mark.parametrize("changed", [False, True])
def test_the_note_reaches_the_run_log_once(tmp_path, changed):
    source, run_dir = tmp_path / "src", tmp_path / "run"
    source.mkdir()
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")

    def git(*args: str) -> str:
        options = ["-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false", "-c", "core.autocrlf=false"]
        return subprocess.run(["git", "-C", str(source), *options, *args], env=env, capture_output=True, text=True, check=True).stdout.strip()

    (source / "a.py").write_bytes(b"def core():\n    return 1\n")
    git("init", "-q")
    git("add", "-A")
    git("commit", "-qm", "one")
    if changed:
        (source / "a.py").write_bytes(b"def core():\n    return 2\n")
    metadata, prov, out = tmp_path / "metadata.json", tmp_path / "provenance-map.json", tmp_path / "demo.verify.json"
    metadata.write_text(json.dumps({"source_commit": git("rev-parse", "HEAD"), "exports": ["core"]}), encoding="utf-8")
    prov.write_text(json.dumps({"entries": [{"export_name": "core", "export_type": "function", "source_file": "a.py",
                                             "source_line": 1}]}), encoding="utf-8")
    verify = _run("skf-verify-provenance-completeness.py", "verify", "--metadata", str(metadata), "--provenance", str(prov),
                  "--source-root", str(source), "--check-commit", "-o", str(out))
    assert verify.returncode == 0, verify.stderr
    record = _run("skf-emit-result-envelope.py", "record", "--run-dir", str(run_dir), "--warnings-file", str(out))
    assert (record.returncode, record.stderr) == (0, "")
    assert [text.split(":")[0] for text in _sink(run_dir)] == (["source-not-committed"] if changed else [])


def test_the_result_schema_names_the_warnings():
    schema = json.loads((SCRIPTS / "schemas" / "skf-create-skill-result-envelope.v1.json").read_text(encoding="utf-8"))
    said = schema["properties"]["warnings"]["description"]
    for code in ("upstream-license: entries (generate-artifacts.md §3a", "upstream-license-not-shipped: entries (generate-artifacts.md §3a",
                 "a source-not-committed: entry (validate.md §7a"):
        assert code in said, code
