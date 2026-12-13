#!/usr/bin/env python3
"""Tests for skills/bmod-skf/scripts/skf-find-test-report.py.

The one test-report lookup export-skill and update-skill share:
  - versioned glob: newest run id first, another skill's reports with the
    same name prefix ignored, an unfinished report skipped
  - flat glob when the version folder has none, or no --version is given
  - skf-test-skill-result-latest.json (versioned, then flat): the report its
    outputs[] names, or its summary when that report is gone
  - not-found, verdict and score normalization, CLI argument checks
  - --newer-than (the later of the run id and testDate against the skill's
    generation_date) and --provenance-map (a report a gap-driven repair
    recorded as applied)
  - cap_reason: the report's **Cap:** line, else the result file's
    summary.capReason
"""

from __future__ import annotations

import doctest
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "skills" / "bmod-skf" / "scripts" / "skf-find-test-report.py"

spec = importlib.util.spec_from_file_location("skf_find_test_report", SCRIPT)
mod = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(mod)

SKILL = "demo"
VERSION = "1.2.0"


def write_report(folder: Path, run_id: str, *, result: str = "fail", score: str = "'72'", skill: str = SKILL,
                 body: str = "") -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"test-report-{skill}-{run_id}.md"
    path.write_text(
        "---\n"
        "workflowType: 'test-skill'\n"
        f"skillName: '{skill}'\n"
        f"runId: '{run_id}'\n"
        f"testResult: '{result}'\n"
        f"score: {score}\n"
        "testDate: '2026-09-30T10:10:10Z'\n"
        "stepsCompleted: ['init', 'report']\n"
        "---\n\n# Test Report\n" + body,
        encoding="utf-8",
    )
    return path


CAP = "tooling degraded (toolingStatus: frontmatter-validator-timeout): capped below threshold until the tooling is restored"
SCORE_SECTION = f"\n## Completeness Score\n\n### Result\n\n**Score:** 92%\n**Result:** **FAIL**\n**Cap:** {CAP}\n"


def write_latest(folder: Path, outputs: list, summary: dict | None = None) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "skf-test-skill-result-latest.json"
    path.write_text(
        json.dumps(
            {
                "skill": "skf-test-skill",
                "status": "success",
                "timestamp": "2026-09-30T10:10:10Z",
                "runId": "20260930T101010Z-1-aaaa",
                "outputs": outputs,
                "summary": summary or {},
            }
        ),
        encoding="utf-8",
    )
    return path


def find(forge: Path, version: str | None = VERSION) -> dict:
    return mod.find_test_report(forge, SKILL, version)


@pytest.fixture
def forge(tmp_path: Path) -> Path:
    return tmp_path / "forge-data"


def test_embedded_doctests_pass():
    results = doctest.testmod(mod, verbose=False)
    assert results.failed == 0, f"{results.failed} doctest(s) failed"


class TestGlobs:
    def test_versioned_newest_wins(self, forge: Path):
        folder = forge / SKILL / VERSION
        write_report(folder, "20260901T080000Z-11-aaaa", result="pass", score="'95'")
        newest = write_report(folder, "20260930T101010Z-22-bbbb", result="fail", score="'71.5'")
        write_report(folder, "20260915T000000Z-33-cccc", result="pass")
        out = find(forge)
        assert out["status"] == "found"
        assert out["source"] == "versioned-glob"
        assert out["path"] == str(newest)
        assert out["testResult"] == "fail"
        assert out["score"] == 71.5
        assert out["run_id"] == "20260930T101010Z-22-bbbb"
        assert out["test_date"] == "2026-09-30T10:10:10Z"
        assert out["result_path"] is None
        assert out["report_exists"] is True

    def test_other_skill_with_same_prefix_is_ignored(self, forge: Path):
        folder = forge / SKILL / VERSION
        mine = write_report(folder, "20260901T080000Z-11-aaaa")
        write_report(folder, "20260930T101010Z-22-bbbb", skill=f"{SKILL}-extra")
        assert find(forge)["path"] == str(mine)

    def test_unfinished_report_is_skipped(self, forge: Path):
        folder = forge / SKILL / VERSION
        finished = write_report(folder, "20260901T080000Z-11-aaaa", result="fail")
        unfinished = write_report(folder, "20260930T101010Z-22-bbbb", result="", score="''")
        out = find(forge)
        assert out["path"] == str(finished)
        assert out["skipped"] == [{"path": str(unfinished), "reason": "unfinished"}]

    def test_flat_when_versioned_folder_has_none(self, forge: Path):
        (forge / SKILL / VERSION).mkdir(parents=True)
        flat = write_report(forge / SKILL, "20260901T080000Z-11-aaaa", result="pass", score="88")
        out = find(forge)
        assert out["source"] == "flat-glob"
        assert out["path"] == str(flat)
        assert out["testResult"] == "pass"
        assert out["score"] == 88

    def test_flat_without_a_version(self, forge: Path):
        flat = write_report(forge / SKILL, "20260901T080000Z-11-aaaa")
        out = find(forge, version=None)
        assert out["source"] == "flat-glob"
        assert out["path"] == str(flat)
        assert out["version"] is None

    def test_versioned_wins_over_a_newer_flat_report(self, forge: Path):
        versioned = write_report(forge / SKILL / VERSION, "20260901T080000Z-11-aaaa")
        write_report(forge / SKILL, "20260930T101010Z-22-bbbb")
        assert find(forge)["path"] == str(versioned)

    def test_run_id_from_file_name_when_frontmatter_has_none(self, forge: Path):
        folder = forge / SKILL / VERSION
        folder.mkdir(parents=True)
        path = folder / f"test-report-{SKILL}-20260930T101010Z-22-bbbb.md"
        path.write_text("---\ntestResult: \"PASS_WITH_DRIFT\"\nscore: 91\n---\n", encoding="utf-8")
        out = find(forge)
        assert out["run_id"] == "20260930T101010Z-22-bbbb"
        assert out["testResult"] == "pass-with-drift"
        assert out["score"] == 91


class TestLatestJson:
    def test_versioned_result_file_names_the_report(self, forge: Path):
        folder = forge / SKILL / VERSION
        report = folder / "archive" / f"test-report-{SKILL}-20260930T101010Z-22-bbbb.md"
        write_report(report.parent, "20260930T101010Z-22-bbbb", result="inconclusive", score="''")
        latest = write_latest(
            folder,
            [{"type": "report", "path": str(report)}],
            {"result": "INCONCLUSIVE", "score": 64},
        )
        out = find(forge)
        assert out["source"] == "latest-json"
        assert out["path"] == str(report)
        assert out["result_path"] == str(latest)
        assert out["testResult"] == "inconclusive"
        assert out["score"] == 64  # frontmatter score empty: taken from the summary
        assert out["report_exists"] is True

    def test_relative_output_path_resolves_beside_the_result_file(self, forge: Path):
        folder = forge / SKILL / VERSION
        write_report(folder / "kept", "20260930T101010Z-22-bbbb", result="pass", score="'93'")
        write_latest(folder, [{"type": "report", "path": f"kept/test-report-{SKILL}-20260930T101010Z-22-bbbb.md"}])
        out = find(forge)
        assert out["source"] == "latest-json"
        assert out["testResult"] == "pass"
        assert out["score"] == 93

    def test_flat_result_file_after_versioned(self, forge: Path):
        (forge / SKILL / VERSION).mkdir(parents=True)
        report = write_report(forge / SKILL / "old", "20260101T000000Z-1-aaaa", result="fail")
        latest = write_latest(forge / SKILL, [{"type": "report", "path": str(report)}])
        out = find(forge)
        assert out["source"] == "latest-json"
        assert out["result_path"] == str(latest)

    def test_missing_report_falls_back_to_the_summary(self, forge: Path):
        folder = forge / SKILL / VERSION
        write_latest(
            folder,
            [{"type": "report", "path": "gone/test-report-demo-20260930T101010Z-22-bbbb.md"}],
            {"result": "FAIL", "score": "70"},
        )
        out = find(forge)
        assert out["status"] == "found"
        assert out["path"] == "gone/test-report-demo-20260930T101010Z-22-bbbb.md"
        assert out["testResult"] == "fail"
        assert out["score"] == 70
        assert out["run_id"] == "20260930T101010Z-1-aaaa"
        assert out["report_exists"] is False  # update-skill takes no gap from a report that is gone
        assert any("missing" in w for w in out["warnings"])

    def test_report_found_by_name_without_a_type(self, forge: Path):
        folder = forge / SKILL / VERSION
        report = write_report(folder / "x", "20260930T101010Z-22-bbbb")
        write_latest(folder, [{"type": "manifest", "path": "m.json"}, {"path": str(report)}])
        assert find(forge)["path"] == str(report)

    def test_result_file_without_a_report_is_not_a_match(self, forge: Path):
        write_latest(forge / SKILL / VERSION, [{"type": "manifest", "path": "m.json"}])
        out = find(forge)
        assert out["status"] == "not-found"
        assert any("names no report" in w for w in out["warnings"])

    def test_a_report_without_a_cap_line_takes_the_summary_cap(self, forge: Path):
        folder = forge / SKILL / VERSION
        report = write_report(folder / "x", "20260930T101010Z-22-bbbb")
        write_latest(folder, [{"type": "report", "path": str(report)}], {"result": "FAIL", "capReason": CAP})
        assert find(forge)["cap_reason"] == CAP

    def test_a_missing_report_takes_the_summary_cap(self, forge: Path):
        folder = forge / SKILL / VERSION
        write_latest(folder, [{"type": "report", "path": "gone/test-report-demo-20260930T101010Z-22-bbbb.md"}],
                     {"result": "FAIL", "score": 92, "capReason": CAP})
        out = find(forge)
        assert out["report_exists"] is False and out["cap_reason"] == CAP

    def test_unreadable_result_file(self, forge: Path):
        folder = forge / SKILL / VERSION
        folder.mkdir(parents=True)
        (folder / "skf-test-skill-result-latest.json").write_text("{", encoding="utf-8")
        out = find(forge)
        assert out["status"] == "not-found"
        assert out["warnings"]


def run_cli(forge: Path, *extra: str) -> tuple[int, dict]:
    proc = subprocess.run(
        [sys.executable, str(SCRIPT), "find", "--forge-data-folder", str(forge), "--skill-name", SKILL,
         "--version", VERSION, *extra],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    return proc.returncode, json.loads(proc.stdout)


class TestCapReason:
    """A FAIL a cap forced: update-skill offers no repair first, since no skill edit lifts a cap."""

    def test_the_completeness_score_cap_line(self, forge: Path):
        write_report(forge / SKILL / VERSION, "20260930T101010Z-22-bbbb", score="'92'", body=SCORE_SECTION)
        assert find(forge)["cap_reason"] == CAP

    def test_no_cap_line_is_null(self, forge: Path):
        body = "\n## Completeness Score\n\n**Result:** **FAIL**\n"
        write_report(forge / SKILL / VERSION, "20260930T101010Z-22-bbbb", body=body)
        assert find(forge)["cap_reason"] is None

    def test_a_cap_line_outside_the_section_is_not_read(self, forge: Path):
        body = "\n## Gap Report\n\n**Cap:** quoted in a gap\n\n## Completeness Score\n\n**Result:** **FAIL**\n"
        write_report(forge / SKILL / VERSION, "20260930T101010Z-22-bbbb", body=body)
        assert find(forge)["cap_reason"] is None

    def test_the_cli_prints_it(self, forge: Path):
        write_report(forge / SKILL / VERSION, "20260930T101010Z-22-bbbb", score="'92'", body=SCORE_SECTION)
        code, out = run_cli(forge)
        assert code == 0 and out["cap_reason"] == CAP


class TestNewerThan:
    """update-skill asks whether the newest report came after the skill's generation_date."""

    @pytest.mark.parametrize(
        ("generation_date", "newer"),
        [
            ("2026-09-30T09:00:00Z", True),
            ("2026-09-30T10:10:10Z", False),  # the same instant is not newer
            ("2026-09-30T11:00:00+00:00", False),
            ("2026-09-30T12:00:00+02:00", True),  # 10:00 UTC
            ("2026-09-30", True),  # a date alone: the earliest instant of that day
            ("2026-10-01", True),  # that day starts at 2026-09-30T10:00Z in UTC+14
            ("2026-10-02", False),
            ("2026-09-30T23:00:00", True),  # no zone: 09:00 UTC at the earliest
            ("not a date", None),
            ("", None),
        ],
        ids=["before", "same-instant", "after", "zone-offset", "date-alone", "next-day", "two-days-later", "no-zone",
             "unreadable", "empty"],
    )
    def test_the_report_time_against_generation_date(self, forge: Path, generation_date: str, newer):
        write_report(forge / SKILL / VERSION, "20260930T101010Z-22-bbbb")
        code, out = run_cli(forge, "--newer-than", generation_date)
        assert code == 0
        assert out["newer"] is newer

    def test_run_id_stands_in_for_a_missing_test_date(self, forge: Path):
        folder = forge / SKILL / VERSION
        folder.mkdir(parents=True)
        (folder / f"test-report-{SKILL}-20260930T101010Z-22-bbbb.md").write_bytes(
            b"---\ntestResult: 'fail'\n---\n")
        assert run_cli(forge, "--newer-than", "2026-09-30T10:00:00Z")[1]["newer"] is True
        assert run_cli(forge, "--newer-than", "2026-09-30T10:20:00Z")[1]["newer"] is False

    def test_a_date_only_test_date_never_hides_a_later_run(self, forge: Path):
        # testDate 2026-09-30 reads as that day's midnight; the run id dates the report 10:10:10.
        folder = forge / SKILL / VERSION
        folder.mkdir(parents=True)
        (folder / f"test-report-{SKILL}-20260930T101010Z-22-bbbb.md").write_bytes(
            b"---\ntestResult: 'fail'\ntestDate: '2026-09-30'\n---\n")
        assert run_cli(forge, "--newer-than", "2026-09-30T08:00:00Z")[1]["newer"] is True
        assert run_cli(forge, "--newer-than", "2026-09-30T10:30:00Z")[1]["newer"] is False

    def test_a_repair_later_the_same_day_consumes_the_report(self, forge: Path):
        # update-skill writes generation_date to the second, so the report a repair applied reads older.
        write_report(forge / SKILL / VERSION, "20260930T101010Z-22-bbbb")
        assert run_cli(forge, "--newer-than", "2026-09-30T10:42:07Z")[1]["newer"] is False

    def test_no_report_is_null(self, forge: Path):
        code, out = run_cli(forge, "--newer-than", "2026-09-30T10:00:00Z")
        assert code == 0 and out["status"] == "not-found" and out["newer"] is None

    def test_absent_without_the_flag(self, forge: Path):
        write_report(forge / SKILL / VERSION, "20260930T101010Z-22-bbbb")
        assert "newer" not in run_cli(forge)[1]


def write_map(folder: Path, **update) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "provenance-map.json"
    path.write_bytes(json.dumps({"entries": [], **update}).encode("utf-8"))
    return path


class TestApplied:
    """update-skill asks whether its last gap-driven repair applied the newest report."""

    RUN = "20260930T101010Z-22-bbbb"

    @pytest.mark.parametrize(
        ("update", "applied"),
        [
            ({"update_type": "gap-driven", "test_report_run_id": RUN}, True),
            ({"update_type": "gap-driven", "test_report_run_id": "20260901T000000Z-1-aaaa"}, False),
            ({"update_type": "incremental", "test_report_run_id": RUN}, False),
            ({"update_type": "gap-driven", "test_report_run_id": None}, False),
            ({}, False),
        ],
        ids=["this-report", "an-older-report", "not-gap-driven", "no-run-id", "no-update-block"],
    )
    def test_the_update_block_names_the_report(self, forge: Path, tmp_path: Path, update: dict, applied: bool):
        write_report(forge / SKILL / VERSION, self.RUN)
        code, out = run_cli(forge, "--provenance-map", str(write_map(tmp_path / "map", **update)))
        assert code == 0 and out["applied"] is applied

    def test_an_unreadable_map_is_null(self, forge: Path, tmp_path: Path):
        write_report(forge / SKILL / VERSION, self.RUN)
        bad = tmp_path / "provenance-map.json"
        bad.write_bytes(b"[1, 2]")
        assert run_cli(forge, "--provenance-map", str(bad))[1]["applied"] is None
        assert run_cli(forge, "--provenance-map", str(tmp_path / "absent.json"))[1]["applied"] is None

    def test_no_report_is_null(self, forge: Path, tmp_path: Path):
        update = {"update_type": "gap-driven", "test_report_run_id": self.RUN}
        out = run_cli(forge, "--provenance-map", str(write_map(tmp_path / "map", **update)))[1]
        assert out["status"] == "not-found" and out["applied"] is None

    def test_absent_without_the_flag(self, forge: Path):
        write_report(forge / SKILL / VERSION, self.RUN)
        assert "applied" not in run_cli(forge)[1]


def test_not_found(forge: Path):
    out = find(forge)
    assert out == {
        "status": "not-found",
        "skill_name": SKILL,
        "version": VERSION,
        "path": None,
        "report_exists": None,
        "source": None,
        "testResult": None,
        "score": None,
        "cap_reason": None,
        "run_id": None,
        "test_date": None,
        "result_path": None,
        "last_halt": None,
        "skipped": [],
        "warnings": [],
    }


# ts-halt-leaves-no-result-file (13.0.0 dogfood): Test Skill's indeterminate-surface HALT now writes its result files
# through the shared emitter's `emit-halt --result-dir`, a record like this one.
HALT_REASON = "Error: indeterminate API surface: 0 exports discovered in source for demo."


def write_halt(folder: Path, stamp: str = "20261213-045734", halt_reason: str = "indeterminate-surface") -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "skf-test-skill-result-latest.json"
    path.write_text(json.dumps({
        "status": "error", "skill_name": SKILL, "verdict": None, "score": None, "threshold": None,
        "report_path": str(folder / f".skf-test-report-{SKILL}-20261212T212504Z-9e69db02.md"), "next_workflow": None,
        "exit_code": 1, "halt_reason": halt_reason, "run_id": "skf-test-skill-20261212T212504Z-9e69db02",
        "result_path": str(folder / f"skf-test-skill-result-{stamp}.json"),
        "error": {"phase": "coverage-check:denominator", "reason": HALT_REASON}}), encoding="utf-8")
    return path


def test_a_halted_run_with_no_report_is_its_last_halt(forge: Path):
    """ts-halt-leaves-no-result-file: skillspector-cli's Test Skill halted on `indeterminate-surface` and left no
    result file, so Export Skill said no test report was found, as if TS had never run. The halt's record is now
    `last_halt` beside a `not-found` status (a halt is no report), with no warning that it names no report, and its
    time is read from the per-run record's name."""
    latest = write_halt(forge / SKILL / VERSION)
    out = find(forge)
    assert (out["status"], out["path"], out["warnings"]) == ("not-found", None, [])
    assert out["last_halt"] == {"halt_reason": "indeterminate-surface", "phase": "coverage-check:denominator",
                                "reason": HALT_REASON, "run_id": "skf-test-skill-20261212T212504Z-9e69db02",
                                "time": "2026-12-13T04:57:34Z", "result_path": str(latest)}
    assert run_cli(forge)[1]["last_halt"]["halt_reason"] == "indeterminate-surface"


@pytest.mark.parametrize("stamp, halted", [("20261213-045734", True), ("20260930-090000", False)],
                         ids=["a-later-halt", "an-earlier-halt"])
def test_a_halt_is_given_beside_a_report_only_when_it_is_later(forge: Path, stamp: str, halted: bool):
    """ts-halt-leaves-no-result-file: a finished report keeps its status and verdict; the halt is `last_halt` beside
    it only when the halt came after it (the report's run id and test date read 2026-09-30T10:10:10Z)."""
    write_report(forge / SKILL / VERSION, "20260930T101010Z-1-aaaa")
    write_halt(forge / SKILL / VERSION, stamp)
    out = find(forge)
    assert (out["status"], out["testResult"], out["source"]) == ("found", "fail", "versioned-glob")
    assert (out["last_halt"] is not None) is halted


def test_a_hard_gate_blocked_record_is_no_halt(forge: Path):
    """A run the hard gate blocked is a FAIL with its report: its record is no `last_halt`."""
    write_halt(forge / SKILL / VERSION, halt_reason="hard-gate-blocked")
    out = find(forge)
    assert out["last_halt"] is None
    assert out["warnings"] == [f"{forge / SKILL / VERSION / 'skf-test-skill-result-latest.json'} names no report "
                               "in outputs[]"]


def test_the_emitted_halt_record_is_the_finder_s_last_halt(tmp_path: Path, forge: Path):
    """ts-halt-leaves-no-result-file, end to end: coverage-check.md's `emit-halt`, given `--result-dir`, writes the
    per-run record and its `-latest.json` copy holding the `halt_reason`, and the finder gives that halt."""
    emitter = SCRIPT.parent / "skf-emit-result-envelope.py"
    run_dir = tmp_path / "run" / "skf-test-skill-20261212T212504Z-9e69db02"
    run_dir.mkdir(parents=True)
    version = forge / SKILL / VERSION
    version.mkdir(parents=True)
    halt = {"phase": "coverage-check:denominator", "reason": HALT_REASON, "halt_reason": "indeterminate-surface",
            "skill_name": SKILL, "report_path": str(version / f".skf-test-report-{SKILL}-20261212T212504Z-9e69db02.md")}
    proc = subprocess.run([sys.executable, str(emitter), "emit-halt", "--workflow", "skf-test-skill", "--run-dir",
                           str(run_dir), "--result-dir", str(version), "--target", "stderr"], input=json.dumps(halt),
                          capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert proc.returncode == 0, proc.stderr
    assert "SKF_TEST_RESULT_JSON" in proc.stderr
    [record] = version.glob("skf-test-skill-result-2*.json")
    assert json.loads(record.read_text(encoding="utf-8"))["halt_reason"] == "indeterminate-surface"
    out = find(forge)
    assert (out["status"], out["testResult"], out["warnings"]) == ("not-found", None, [])
    assert out["last_halt"]["halt_reason"] == "indeterminate-surface"
    assert out["last_halt"]["phase"] == "coverage-check:denominator"
    assert out["last_halt"]["time"] is not None


def _flow(text: str) -> str:
    return " ".join(text.split())


def test_the_indeterminate_surface_halt_writes_its_result_files_and_export_says_so():
    """ts-halt-leaves-no-result-file: the halt passes `--result-dir` in either mode, and Export Skill reads the
    finder's `last_halt` as a halted test, never as no test at all."""
    root = SCRIPT.parents[3] / "skills"
    coverage = _flow((root / "skf-test-skill" / "references" / "coverage-check.md").read_text(encoding="utf-8"))
    assert ("An `indeterminate-surface` HALT (§2b) also leaves the run's result files, so Export Skill reads that "
            "the last test halted, not that none ran: in either mode, write `{run_dir}/halt.json` as above and run "
            "that command with `--result-dir \"{forge_version}\"` after its `--run-dir \"{run_dir}\"`") in coverage
    load = _flow((root / "skf-export-skill" / "references" / "load-skill.md").read_text(encoding="utf-8"))
    assert ("When its `last_halt` is set, the skill's last Test Skill run halted before a verdict (an "
            "`indeterminate-surface` halt writes its result files), so a test did run: warn (code "
            "`test_report_halted`) \"**Note:** This skill's last test halted before a verdict: "
            "{last_halt.halt_reason} (at {last_halt.phase}).") in load
    assert "With `status: \"not-found\"` this note replaces the not-found note" in load
    assert "`halted ({last_halt.halt_reason})` when no report was found but a test halted" in load
    assert "`not-found` or `not-checked`, but `halted` in place of `not-found` when `last_halt` is set" in load


def test_cli_prints_the_result(forge: Path):
    report = write_report(forge / SKILL / VERSION, "20260930T101010Z-22-bbbb")
    proc = subprocess.run(
        [sys.executable, str(SCRIPT), "find", "--forge-data-folder", str(forge), "--skill-name", SKILL, "--version", VERSION],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert proc.returncode == 0, proc.stderr
    out = json.loads(proc.stdout)
    assert out["path"] == str(report)
    assert out["source"] == "versioned-glob"


@pytest.mark.parametrize(("flag", "value"), [("--skill-name", "../demo"), ("--version", "..")])
def test_cli_refuses_a_path_as_a_name(forge: Path, flag: str, value: str):
    args = {"--skill-name": SKILL, "--version": VERSION, flag: value}
    proc = subprocess.run(
        [sys.executable, str(SCRIPT), "find", "--forge-data-folder", str(forge), *[x for kv in args.items() for x in kv]],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert proc.returncode == 1
    assert "single folder name" in proc.stderr


def test_cli_usage_error_exits_2(forge: Path):
    proc = subprocess.run(
        [sys.executable, str(SCRIPT), "find", "--forge-data-folder", str(forge)],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert proc.returncode == 2
    assert proc.stdout == ""
    assert "--skill-name" in proc.stderr
