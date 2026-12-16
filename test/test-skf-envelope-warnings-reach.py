#!/usr/bin/env python3
"""Warnings a step showed or wrote to a report but never recorded now reach the result envelope.

Each workflow's envelope `warnings` are read from the run sink (`{run_dir}/warnings.jsonl`, written by
`skf-emit-result-envelope.py record`), or for Setup Forge from its payload. These sites raised a warning
that never got there:

- Setup Forge: the FORGE STATUS banner's `ccc doctor` line had no envelope warning (the emitter's
  own test covers `ccc_daemon_error`).
- Create Skill step 5a: the evidence notes that say doc detection went wrong (the 14.0.0 acceptance run
  saw `skf-detect-docs.py` exit 2 in the evidence report with envelope `warnings` empty).
- Create Skill step 7, Update Skill and Stack Skill: a skipped security scan, whose reason went only to
  the evidence report or the validation results (Quick Skill already records it).
- Quick Skill step 3: the extractor's `warnings[]`, which §3 left for §5 and §5 never showed or recorded.
  §5 shows them, less the advice for a star from another package (`external_stars`), and step 4 records
  them on [C], once the extraction is final.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SKILLS = REPO / "skills"
EMITTER = SKILLS / "bmod-skf" / "scripts" / "skf-emit-result-envelope.py"
EXTRACTOR = SKILLS / "bmod-skf" / "scripts" / "skf-extract-public-api.py"
RECORD_TEMPLATE = 'uv run {emitEnvelopeHelper} record --run-dir "{run_dir}" --warning "$(cat "{run_dir}/%s")"'


def _read(*parts: str) -> str:
    return (SKILLS.joinpath(*parts)).read_text(encoding="utf-8")


def _section(text: str, start: str, end: str) -> str:
    begin = text.index(start)
    return text[begin:text.index(end, begin + len(start))]


def _record(run_dir: Path, *args: str) -> list[str]:
    """Run the emitter's `record` and return what the run sink holds."""
    proc = subprocess.run([sys.executable, str(EMITTER), "record", "--run-dir", str(run_dir), *args],
                          capture_output=True, text=True, timeout=60)
    assert proc.returncode == 0, proc.stderr
    sink = run_dir / "warnings.jsonl"
    return [json.loads(line) for line in sink.read_text(encoding="utf-8").splitlines()] if sink.exists() else []


def test_create_skill_records_the_doc_detection_notes_that_say_something_went_wrong():
    text = _read("skf-create-skill", "references", "step-doc-sources.md")
    rule = next(line for line in _section(text, "## Rules", "## MANDATORY SEQUENCE").splitlines()
                if line.startswith("- An evidence note that says doc detection went wrong is also a warning"))
    prefixes = ("Doc sources: detection partial", "Doc sources: not recorded",
                "Doc sources: README and docs/ read on the default branch")
    for prefix in prefixes:
        assert f"`{prefix}`" in rule, prefix
    assert RECORD_TEMPLATE % "doc-sources-warning.txt" in rule
    assert "with a file write, never `echo`" in rule
    # Every failure note the steps add starts with one of the prefixes, so the rule covers it.
    notes = [line for line in text.splitlines() if "add evidence note" in line]
    failures = [line for line in notes if "error" in line or "default branch" in line]
    assert len(failures) == 4, failures
    for line in failures:
        quoted = line[line.index('"Doc sources:') + 1:]
        assert quoted.startswith(prefixes), line


def test_create_skill_records_a_skipped_security_scan():
    section = _section(_read("skf-create-skill", "references", "generate-artifacts.md"),
                       "### 4b. Scan the Promoted Package", "### 5.")
    assert "**A skipped scan goes to the run log too**" in section
    assert "write `security-scan-skipped: {security_note}` to `{run_dir}/security-warning.txt`" in section
    assert RECORD_TEMPLATE % "security-warning.txt" in section
    # Quick Skill's wording, so a pipeline reads one code from both.
    quick = _read("skf-quick-skill", "references", "write-and-validate.md")
    assert "write `security-scan-skipped: {security_note}` to `{run_dir}/security-warning.txt`" in quick


def test_create_skill_step_8_shows_each_recorded_warning_once():
    """Step 8 lists the run log beside the scan row, so the skipped scan it now records shows once, and the
    embedder entry step 2b already showed in this run is not shown again (the envelope still carries it)."""
    report = _read("skf-create-skill", "references", "report.md")
    section = _section(report, "### 3. Display Warnings", "### 4.")
    assert ("A skipped security scan is one warning: show the log's `security-scan-skipped: <note>` entry, "
            "not the scan row's note again.") in section
    assert ("Leave out the log's `ccc_embedder_remote` entry, whose Embedder line step 2b showed in this run"
            in section)
    discover = _read("skf-create-skill", "references", "ccc-discover.md")
    assert "which the result envelope carries (step 8 does not list it again)" in discover


def test_update_skill_records_a_skipped_security_scan():
    text = _read("skf-update-skill", "references", "verify-publish.md")
    assert "**Warnings go to the run log.**" in text
    assert ("**A skipped scan goes to the run log too**, so a headless caller reads why "
            "`skf_update.security_result` is `skipped`: add `security-scan-skipped: {the note in the SKIP row}` "
            "to `warnings[]`, recorded as **Warnings go to the run log** says, these two cases included.") in text


def test_stack_skill_records_a_skipped_security_scan():
    section = _section(_read("skf-create-stack-skill", "references", "validate.md"),
                       "### 9. Security Scan", "### 10.")
    assert ('append a `workflow_warnings[]` entry (`step: "step-08"`, `severity: "warn"`, '
            '`code: "security-scan-skipped"`') in section
    assert "recorded at once as §2's `skill-check-unavailable` entry is" in section


def test_quick_skill_shows_and_records_the_extractor_warnings():
    section = _section(_read("skf-quick-skill", "references", "quick-extract.md"),
                       "### 5. Report Extraction Summary", "### 6.")
    assert "- **Extractor warnings:**" in section
    assert "then of each `{run_dir}/extract-module-<n>.json`'s, in order" in section
    # An external star adds no name (§3), so its advice to pass the module as an entry is left out.
    assert ("leaving out the warning of each record §4 lists in `external_stars`, the one that starts with the "
            "record's `file`, then `line`, its `line` and a colon, then its `statement` in backticks") in section
    # Recorded once the extraction is final: a re-extraction under another scope runs §5 again.
    assert "record --run-dir" not in section
    assert "Step 4 records these warnings in the result envelope once the extraction is final, on its [C]" in section
    compile_step = _read("skf-quick-skill", "references", "compile.md")
    assert "- **IF C**: Record the extractor warnings (below), then load" in compile_step
    record = _section(compile_step, "**Record the extractor warnings** on [C]", "#### Gate:")
    assert "headless included, and only then" in record
    assert "the `external_stars` ones left out" in record
    assert ('uv run {emitEnvelopeHelper} record --run-dir "{run_dir}" --warnings-file '
            '"{run_dir}/extract-warnings.json"') in record
    # §1 of step 3 deletes `extract*.json`, the staged list included, before a re-extraction.
    assert "-name 'extract*.json' -delete" in _read("skf-quick-skill", "references", "quick-extract.md")


def test_an_external_star_warning_names_its_record(tmp_path):
    """The warning for `export * from 'other-pkg'` starts with the file, line and statement of its
    `unlisted[]` record, which §4 keeps in `external_stars`, so step 3 §5 can leave it out exactly."""
    src = tmp_path / "src"
    src.mkdir()
    (src / "index.ts").write_text("export * from 'other-pkg';\nexport const a = 1;\n", encoding="utf-8")
    proc = subprocess.run([sys.executable, str(EXTRACTOR), "--mode", "quick", "--language", "ts",
                           "--source-root", str(src), "--entry-file", "index.ts"],
                          capture_output=True, text=True, timeout=120)
    assert proc.returncode == 0, proc.stderr
    out = json.loads(proc.stdout)
    [star] = [r for r in out["unlisted"] if r["specifier"] == "other-pkg"]
    prefix = f"{star['file']} line {star['line']}: `{star['statement']}`"
    assert [w for w in out["warnings"] if w.startswith(prefix)] == [
        f"{prefix} passes on names from a module quick mode does not read: "
        "pass that module as an entry too, or read it by eye"]
    # The list step 4 stages leaves it out, and records the rest as written.
    kept = [w for w in out["warnings"] if not w.startswith(prefix)]
    staged = tmp_path / "extract-warnings.json"
    staged.write_text(json.dumps({"warnings": kept}), encoding="utf-8")
    assert _record(tmp_path / "run", "--warnings-file", str(staged)) == kept


def test_the_extractor_output_records_as_it_stands(tmp_path):
    """`record --warnings-file` reads the extractor's own output: its `warnings[]` strings, verbatim."""
    out = tmp_path / "extract.json"
    proc = subprocess.run([sys.executable, str(EXTRACTOR), "--mode", "quick", "--language", "python",
                           "--empty-envelope", "no source file was fetched"],
                          capture_output=True, text=True, timeout=120)
    assert proc.returncode == 0, proc.stderr
    out.write_text(proc.stdout, encoding="utf-8")
    warnings = json.loads(proc.stdout)["warnings"]
    assert warnings, "the empty envelope carries its reason as a warning"
    assert _record(tmp_path / "run", "--warnings-file", str(out)) == warnings
