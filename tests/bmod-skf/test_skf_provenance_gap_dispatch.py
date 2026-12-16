#!/usr/bin/env python3
"""Tests for skf-provenance-gap-dispatch.py.

Covers:
  - discover_drift_report: missing dir, no reports, single report, multiple
    reports (returns the latest finished one by name DESC), a newer partial
    report skipped for a finished one, only unfinished reports giving None,
    each stepsCompleted shape, a report it cannot open, the finished step
    id report.md appends, the reader left unloaded with no candidate
  - extract_out_of_scope_section: top-level heading, nested under
    Remediation Suggestions, missing section, multiple matches
  - parse_candidates: bullet format, table format, mixed formats,
    em-dash / en-dash / hyphen separators, empty section
  - reconcile: already-in-scope, pre-decided-skipped,
    pre-decided-demoted (both flavors), unresolved, most-recent-wins
    when same path has multiple amendments, and a deferred-headless or
    legacy headless skip left unresolved for a person
  - dispatch end-to-end: no-report, no-candidates, candidates-found
  - CLI: happy path, bad paths exit 1, a frontmatter reader it cannot load
    exits 1
"""

from __future__ import annotations

import importlib.util
import json
import re
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest
import yaml


REPO_ROOT = Path(__file__).parents[2]
SCRIPT_PATH = REPO_ROOT / "skills" / "bmod-skf" / "scripts" / "skf-provenance-gap-dispatch.py"

spec = importlib.util.spec_from_file_location("skf_provenance_gap_dispatch", SCRIPT_PATH)
mod = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(mod)


# --------------------------------------------------------------------------
# Fixture helpers
# --------------------------------------------------------------------------


def _make_report_dir(tmp_path: Path, skill: str, version: str) -> Path:
    d = tmp_path / skill / version
    d.mkdir(parents=True, exist_ok=True)
    return d


# The frontmatter of a report whose audit finished: report.md appends
# `report` to stepsCompleted last.
FINISHED = "---\nstepsCompleted: ['init', 'report']\n---\n"


def _write_report(report_dir: Path, name: str, body: str, finished: bool = True) -> Path:
    p = report_dir / name
    text = textwrap.dedent(body).lstrip("\n")
    p.write_text((FINISHED if finished else "") + text, encoding="utf-8")
    return p


def _write_brief(tmp_path: Path, amendments: list[dict]) -> Path:
    brief = {
        "name": "x",
        "version": "1.0.0",
        "scope": {"include": [], "exclude": [], "notes": "", "amendments": amendments},
    }
    p = tmp_path / "brief.yaml"
    p.write_text(yaml.safe_dump(brief), encoding="utf-8")
    return p


# --------------------------------------------------------------------------
# discover_drift_report
# --------------------------------------------------------------------------


class TestDiscover:
    def test_missing_directory_returns_none(self, tmp_path: Path) -> None:
        assert mod.discover_drift_report(tmp_path, "missing", "1.0.0") is None

    def test_empty_directory_returns_none(self, tmp_path: Path) -> None:
        _make_report_dir(tmp_path, "my-skill", "1.0.0")
        assert mod.discover_drift_report(tmp_path, "my-skill", "1.0.0") is None

    def test_single_report(self, tmp_path: Path) -> None:
        d = _make_report_dir(tmp_path, "my-skill", "1.0.0")
        report = _write_report(d, "drift-report-2026-04-01T120000.md", "# Report")
        result = mod.discover_drift_report(tmp_path, "my-skill", "1.0.0")
        assert result == report

    def test_picks_latest_by_name_desc(self, tmp_path: Path) -> None:
        d = _make_report_dir(tmp_path, "my-skill", "1.0.0")
        _write_report(d, "drift-report-2026-04-01T120000.md", "# Old")
        _write_report(d, "drift-report-2026-05-01T120000.md", "# New")
        _write_report(d, "drift-report-2026-04-15T120000.md", "# Middle")
        result = mod.discover_drift_report(tmp_path, "my-skill", "1.0.0")
        assert result.name == "drift-report-2026-05-01T120000.md"

    def test_ignores_non_matching_files(self, tmp_path: Path) -> None:
        d = _make_report_dir(tmp_path, "my-skill", "1.0.0")
        _write_report(d, "other.md", "# Other")
        _write_report(d, "drift-report-A.md", "# A")
        result = mod.discover_drift_report(tmp_path, "my-skill", "1.0.0")
        assert result.name == "drift-report-A.md"

    def test_a_newer_partial_report_does_not_shadow_a_finished_one(self, tmp_path: Path) -> None:
        # A gate [X] or a HALT after init leaves a baseline-only report.
        d = _make_report_dir(tmp_path, "my-skill", "1.0.0")
        _write_report(d, "drift-report-2026-04-01T120000.md", "# Finished")
        _write_report(d, "drift-report-2026-05-01T120000.md",
                      "---\nstepsCompleted: ['init']\n---\n# Partial\n", finished=False)
        result = mod.discover_drift_report(tmp_path, "my-skill", "1.0.0")
        assert result.name == "drift-report-2026-04-01T120000.md"

    def test_only_unfinished_reports_give_none(self, tmp_path: Path) -> None:
        forge = tmp_path / "forge"
        d = _make_report_dir(forge, "my-skill", "1.0.0")
        for name, body in (("A", "---\nstepsCompleted: ['init']\n---\n"), ("B", "---\nstepsCompleted: []\n---\n"),
                           ("C", "# No frontmatter\n\n## Out-of-Scope Observations\n- `src/x.py` - 1 export\n")):
            _write_report(d, f"drift-report-{name}.md", body, finished=False)
        # A report that is not UTF-8 cannot be read, so it is not finished either.
        (d / "drift-report-D.md").write_bytes(FINISHED.encode("utf-8") + b"\xff\xfe\n")
        assert mod.discover_drift_report(forge, "my-skill", "1.0.0") is None
        result = mod.dispatch(forge_data_folder=forge, skill_name="my-skill", baseline_version="1.0.0",
                              brief_path=_write_brief(tmp_path, []))
        assert (result["status"], result["report_path"]) == ("no-report", None)

    @pytest.mark.parametrize("raw", [
        b"---\nstepsCompleted:\n  - init\n  - report\n---\n# Block list\n",
        b"---\r\nstepsCompleted: ['init', 'report']\r\n---\r\n# CRLF\r\n",
        b"\xef\xbb\xbf---\nstepsCompleted: ['init', 'report']\n---\n# BOM\n",
    ], ids=["block-list", "crlf", "bom"])
    def test_each_steps_completed_shape_reads_as_finished(self, tmp_path: Path, raw: bytes) -> None:
        d = _make_report_dir(tmp_path, "my-skill", "1.0.0")
        (d / "drift-report-A.md").write_bytes(raw)
        # A newer partial report in the same shape, which discovery must pass over.
        (d / "drift-report-B.md").write_bytes(raw.replace(b"report", b"init"))
        result = mod.discover_drift_report(tmp_path, "my-skill", "1.0.0")
        assert result is not None and result.name == "drift-report-A.md"

    def test_a_report_it_cannot_open_is_not_finished(self, tmp_path: Path) -> None:
        # A directory under a report's name raises OSError on read: it is passed over.
        d = _make_report_dir(tmp_path, "my-skill", "1.0.0")
        _write_report(d, "drift-report-A.md", "# Finished")
        (d / "drift-report-B.md").mkdir()
        result = mod.discover_drift_report(tmp_path, "my-skill", "1.0.0")
        assert result is not None and result.name == "drift-report-A.md"

    def test_the_finished_step_is_the_one_audit_report_appends(self) -> None:
        # Audit Skill's report step appends this id last; a rename there would
        # make every report read as unfinished here.
        report = (REPO_ROOT / "skills" / "skf-audit-skill" / "references" / "report.md").read_text(encoding="utf-8")
        assert re.findall(r"Append `'([^']+)'` to `stepsCompleted`", report) == [mod._FINISHED_STEP]

    def test_no_candidate_never_loads_the_reader(self, tmp_path: Path, monkeypatch) -> None:
        def _fail():
            pytest.fail("the frontmatter reader was loaded with no candidate report")

        monkeypatch.setattr(mod, "_reader", _fail)
        d = _make_report_dir(tmp_path, "my-skill", "1.0.0")
        assert mod.discover_drift_report(tmp_path, "my-skill", "1.0.0") is None
        _write_report(d, "other.md", "# Other")
        assert mod.discover_drift_report(tmp_path, "my-skill", "1.0.0") is None


# --------------------------------------------------------------------------
# extract_out_of_scope_section
# --------------------------------------------------------------------------


class TestExtractSection:
    def test_top_level_heading(self) -> None:
        report = textwrap.dedent("""
            # Drift Report

            ## Summary
            Some summary text.

            ## Out-of-Scope Observations
            - `path/to/new.py` — 4 new exports
            - `path/to/other.py` — 2 new exports

            ## Other Section
            Not part of out-of-scope.
        """).strip()
        section = mod.extract_out_of_scope_section(report)
        assert section is not None
        assert "path/to/new.py" in section
        assert "Other Section" not in section

    def test_nested_under_remediation(self) -> None:
        report = textwrap.dedent("""
            # Drift Report

            ## Remediation Suggestions

            ### Out-of-Scope New Public API
            - `lib/new_module.py` — 3 exports added

            ### Other Subsection
            Unrelated content.

            ## Next Top-Level
            Other content.
        """).strip()
        section = mod.extract_out_of_scope_section(report)
        assert section is not None
        assert "lib/new_module.py" in section
        assert "Other Subsection" not in section

    def test_no_section_returns_none(self) -> None:
        report = "# Drift Report\n\n## Summary\nNothing relevant.\n"
        assert mod.extract_out_of_scope_section(report) is None

    def test_remediation_without_nested_heading_returns_none(self) -> None:
        report = (
            "# Drift Report\n\n## Remediation Suggestions\n"
            "General suggestions but no Out-of-Scope subsection.\n"
        )
        assert mod.extract_out_of_scope_section(report) is None


# --------------------------------------------------------------------------
# parse_candidates
# --------------------------------------------------------------------------


class TestParseCandidates:
    def test_bullet_em_dash(self) -> None:
        section = "- `src/foo.py` — 3 new exports"
        result = mod.parse_candidates(section)
        assert result == [{"path": "src/foo.py", "evidence": "3 new exports"}]

    def test_bullet_en_dash(self) -> None:
        section = "- `src/foo.py` – 3 new exports"
        result = mod.parse_candidates(section)
        assert result == [{"path": "src/foo.py", "evidence": "3 new exports"}]

    def test_bullet_plain_hyphen(self) -> None:
        section = "- `src/foo.py` - 3 new exports"
        result = mod.parse_candidates(section)
        assert result == [{"path": "src/foo.py", "evidence": "3 new exports"}]

    def test_bullet_with_asterisk(self) -> None:
        section = "* `src/foo.py` — 3 new exports"
        result = mod.parse_candidates(section)
        assert result == [{"path": "src/foo.py", "evidence": "3 new exports"}]

    def test_multiple_bullets(self) -> None:
        section = textwrap.dedent("""
            - `src/a.py` — 5 exports
            - `lib/b.py` — 2 exports
            - `tools/c.py` — 1 export
        """).strip()
        result = mod.parse_candidates(section)
        assert len(result) == 3
        assert {c["path"] for c in result} == {"src/a.py", "lib/b.py", "tools/c.py"}

    def test_glob_path(self) -> None:
        section = "- `python/cocoindex/resources/**` — restructured public API"
        result = mod.parse_candidates(section)
        assert result == [
            {"path": "python/cocoindex/resources/**", "evidence": "restructured public API"}
        ]

    def test_table_format(self) -> None:
        section = textwrap.dedent("""
            | Path | Evidence |
            | --- | --- |
            | `src/foo.py` | 3 new exports |
            | `lib/bar.py` | 1 new export |
        """).strip()
        result = mod.parse_candidates(section)
        assert len(result) == 2
        assert result[0]["path"] == "src/foo.py"
        assert result[0]["evidence"] == "3 new exports"

    def test_empty_section(self) -> None:
        assert mod.parse_candidates("") == []
        assert mod.parse_candidates("   \n\n   ") == []

    def test_mixed_with_prose(self) -> None:
        # narrative paragraphs between bullets — only bullets match
        section = textwrap.dedent("""
            The following paths fell out of scope after refactor:

            - `src/foo.py` — 3 new exports

            Some explanation text here.

            - `lib/bar.py` — 1 new export
        """).strip()
        result = mod.parse_candidates(section)
        assert len(result) == 2


# --------------------------------------------------------------------------
# reconcile
# --------------------------------------------------------------------------


def _scoped(include: list[str], exclude: list[str] = (), amendments: list[dict] = ()) -> dict:
    return {"name": "x", "scope": {"include": list(include), "exclude": list(exclude),
                                   "amendments": list(amendments)}}


class TestReconcile:
    @pytest.mark.parametrize("path, include, exclude, covered", [
        ("src/pkg/new.py", ["src/**/*.py"], [], "src/**/*.py"),
        ("./src/pkg/new.py", ["./src/**"], [], "./src/**"),  # compared in Category A's normalized form
        ("src/pkg/new.py", ["docs/**", "src/pkg/*.py"], [], "src/pkg/*.py"),  # the first glob that takes it
        ("src/pkg/new.py", ["src/**/*.ts"], [], None),  # no include takes it
        ("src/pkg/new.py", [], [], None),  # no include at all: asked, as before
        ("src/pkg/*.py", ["src/**"], [], None),  # a glob candidate is asked
        ("src/pkg/?.py", ["src/**"], [], None),
        ("src/pkg/*.py", ["src/**"], ["src/pkg/**"], None),  # even one an exclude takes
    ], ids=["include", "normalized", "first-glob", "not-included", "no-include", "glob", "glob-?", "glob-excluded"])
    def test_an_unresolved_path_an_include_takes_is_in_scope(self, path, include, exclude, covered) -> None:
        [result] = mod.reconcile([{"path": path, "evidence": "x"}], _scoped(include, exclude))
        assert (result["status"], result["prior_action"], result["covered_by"], result["excluded_by"]) == (
            ("already-in-scope", None, covered, None) if covered else ("unresolved", None, None, None))

    @pytest.mark.parametrize("path, include, exclude, excluded", [
        ("src/pkg/new.py", ["src/**"], ["src/pkg/**"], "src/pkg/**"),  # an exclude wins over the include
        ("src/pkg/new.py", ["src/**/*.ts"], ["src/pkg/**"], "src/pkg/**"),  # and over no include
        ("src/pkg/new.py", [], ["src/pkg/**"], "src/pkg/**"),  # an empty include takes every file but this
        ("./src/pkg/new.py", ["src/**"], ["./src/pkg/*.py"], "./src/pkg/*.py"),  # normalized, as Category A
        ("src/pkg/new.py", ["src/**"], ["docs/**", "**/new.py", "src/**"], "**/new.py"),  # the first that takes it
    ], ids=["over-include", "no-include-takes-it", "empty-include", "normalized", "first-glob"])
    def test_an_unresolved_path_an_exclude_takes_is_not_asked(self, path, include, exclude, excluded) -> None:
        """A promotion appends to scope.include, but an exclude wins over an include in Category A's in-scope
        test, so [P] could not bring the path in: the exclude already decides it."""
        [result] = mod.reconcile([{"path": path, "evidence": "x"}], _scoped(include, exclude))
        assert (result["status"], result["prior_action"], result["covered_by"], result["excluded_by"]) == (
            "pre-decided-skipped", None, None, excluded)

    @pytest.mark.parametrize("action, expected", [
        ("deferred-headless", ("already-in-scope", "deferred-headless", "src/**")),  # nothing left to ask
        ("skipped", ("pre-decided-skipped", "skipped", None)),
        ("demoted-include", ("pre-decided-demoted", "demoted-include", None)),
        ("promoted", ("already-in-scope", "promoted", None)),
    ])
    def test_an_amendment_decides_before_the_include(self, action, expected) -> None:
        brief = _scoped(["src/**"], amendments=[{"action": action, "path": "src/new.py"}])
        [result] = mod.reconcile([{"path": "src/new.py", "evidence": "x"}], brief)
        assert (result["status"], result["prior_action"], result["covered_by"]) == expected

    @pytest.mark.parametrize("action, expected", [
        ("deferred-headless", ("pre-decided-skipped", "deferred-headless", "src/new.py")),  # nothing left to ask
        ("skipped", ("pre-decided-skipped", "skipped", None)),
        ("demoted-exclude", ("pre-decided-demoted", "demoted-exclude", None)),
        ("promoted", ("already-in-scope", "promoted", None)),  # the decision recorded stands, as before
    ])
    def test_an_amendment_decides_before_the_exclude(self, action, expected) -> None:
        brief = _scoped(["src/**"], ["src/new.py"], amendments=[{"action": action, "path": "src/new.py"}])
        [result] = mod.reconcile([{"path": "src/new.py", "evidence": "x"}], brief)
        assert (result["status"], result["prior_action"], result["excluded_by"]) == expected

    def test_already_in_scope(self, tmp_path: Path) -> None:
        brief_path = _write_brief(tmp_path, [
            {"action": "promoted", "path": "src/foo.py"}
        ])
        brief = mod.load_brief(brief_path)
        result = mod.reconcile([{"path": "src/foo.py", "evidence": "x"}], brief)
        assert result[0]["status"] == "already-in-scope"
        assert result[0]["prior_action"] == "promoted"

    def test_pre_decided_skipped(self, tmp_path: Path) -> None:
        brief_path = _write_brief(tmp_path, [
            {"action": "skipped", "path": "src/foo.py"}
        ])
        brief = mod.load_brief(brief_path)
        result = mod.reconcile([{"path": "src/foo.py", "evidence": "x"}], brief)
        assert result[0]["status"] == "pre-decided-skipped"
        assert result[0]["prior_action"] == "skipped"

    def test_pre_decided_demoted_include(self, tmp_path: Path) -> None:
        brief_path = _write_brief(tmp_path, [
            {"action": "demoted-include", "path": "src/foo.py"}
        ])
        brief = mod.load_brief(brief_path)
        result = mod.reconcile([{"path": "src/foo.py", "evidence": "x"}], brief)
        assert result[0]["status"] == "pre-decided-demoted"
        assert result[0]["prior_action"] == "demoted-include"

    def test_pre_decided_demoted_exclude(self, tmp_path: Path) -> None:
        brief_path = _write_brief(tmp_path, [
            {"action": "demoted-exclude", "path": "src/foo.py"}
        ])
        brief = mod.load_brief(brief_path)
        result = mod.reconcile([{"path": "src/foo.py", "evidence": "x"}], brief)
        assert result[0]["prior_action"] == "demoted-exclude"

    def test_unresolved_when_no_match(self, tmp_path: Path) -> None:
        brief_path = _write_brief(tmp_path, [
            {"action": "promoted", "path": "other.py"}
        ])
        brief = mod.load_brief(brief_path)
        result = mod.reconcile([{"path": "src/foo.py", "evidence": "x"}], brief)
        assert result[0]["status"] == "unresolved"
        assert result[0]["prior_action"] is None

    def test_most_recent_action_wins(self, tmp_path: Path) -> None:
        # User promoted, then later demoted-exclude. Most-recent wins.
        brief_path = _write_brief(tmp_path, [
            {"action": "promoted", "path": "src/foo.py"},
            {"action": "demoted-exclude", "path": "src/foo.py"},
        ])
        brief = mod.load_brief(brief_path)
        result = mod.reconcile([{"path": "src/foo.py", "evidence": "x"}], brief)
        assert result[0]["status"] == "pre-decided-demoted"
        assert result[0]["prior_action"] == "demoted-exclude"

    def test_deferred_headless_stays_unresolved(self, tmp_path: Path) -> None:
        # A headless run met the path and left it for a person: the next
        # interactive run asks, so it is not pre-decided.
        brief_path = _write_brief(tmp_path, [
            {"action": "deferred-headless", "category": "scope-expansion", "path": "src/foo.py",
             "reason": "headless: no user to prompt; left for the next interactive run"}
        ])
        brief = mod.load_brief(brief_path)
        result = mod.reconcile([{"path": "src/foo.py", "evidence": "x"}], brief)
        assert result[0]["status"] == "unresolved"
        assert result[0]["prior_action"] == "deferred-headless"

    @pytest.mark.parametrize(("reason", "status", "prior"), [
        ("headless: no user to prompt", "unresolved", "deferred-headless"),
        ("  headless: no user to prompt\n", "unresolved", "deferred-headless"),
        ("user declined promotion at update-skill §1c", "pre-decided-skipped", "skipped"),
        (None, "pre-decided-skipped", "skipped"),
    ], ids=["legacy-headless", "legacy-headless-padded", "person", "no-reason"])
    def test_a_legacy_headless_skip_is_a_deferral(self, tmp_path: Path, reason, status, prior) -> None:
        # A headless run wrote `skipped` with this reason before deferred-headless
        # existed: no person declined the path.
        amendment = {"action": "skipped", "category": "scope-expansion", "path": "src/foo.py"}
        if reason is not None:
            amendment["reason"] = reason
        brief = mod.load_brief(_write_brief(tmp_path, [amendment]))
        result = mod.reconcile([{"path": "src/foo.py", "evidence": "x"}], brief)
        assert (result[0]["status"], result[0]["prior_action"]) == (status, prior)

    def test_a_decision_after_a_deferral_wins(self, tmp_path: Path) -> None:
        # An interactive run answered the path a headless run deferred.
        brief_path = _write_brief(tmp_path, [
            {"action": "deferred-headless", "path": "src/foo.py"},
            {"action": "skipped", "path": "src/foo.py", "reason": "user declined promotion at update-skill §1c"},
        ])
        result = mod.reconcile([{"path": "src/foo.py", "evidence": "x"}], mod.load_brief(brief_path))
        assert (result[0]["status"], result[0]["prior_action"]) == ("pre-decided-skipped", "skipped")

    def test_missing_scope_field(self, tmp_path: Path) -> None:
        # brief without scope — everything is unresolved
        p = tmp_path / "brief.yaml"
        p.write_text("name: x\nversion: 1.0.0\n", encoding="utf-8")
        brief = mod.load_brief(p)
        result = mod.reconcile([{"path": "src/foo.py", "evidence": "x"}], brief)
        assert result[0]["status"] == "unresolved"


# --------------------------------------------------------------------------
# dispatch end-to-end
# --------------------------------------------------------------------------


class TestDispatch:
    def test_no_report(self, tmp_path: Path) -> None:
        brief_path = _write_brief(tmp_path, [])
        forge = tmp_path / "forge"
        forge.mkdir()
        result = mod.dispatch(
            forge_data_folder=forge,
            skill_name="x",
            baseline_version="1.0.0",
            brief_path=brief_path,
        )
        assert result["status"] == "no-report"
        assert result["report_path"] is None
        assert result["candidates_total"] == 0

    def test_no_candidates_when_section_missing(self, tmp_path: Path) -> None:
        brief_path = _write_brief(tmp_path, [])
        forge = tmp_path / "forge"
        d = _make_report_dir(forge, "x", "1.0.0")
        _write_report(d, "drift-report-A.md", "# Drift Report\n\nNo out-of-scope.\n")
        result = mod.dispatch(
            forge_data_folder=forge,
            skill_name="x",
            baseline_version="1.0.0",
            brief_path=brief_path,
        )
        assert result["status"] == "no-candidates"
        assert result["report_path"].endswith("drift-report-A.md")

    def test_candidates_found_with_classification(self, tmp_path: Path) -> None:
        brief_path = _write_brief(tmp_path, [
            {"action": "skipped", "path": "src/already_skipped.py"},
        ])
        forge = tmp_path / "forge"
        d = _make_report_dir(forge, "x", "1.0.0")
        _write_report(d, "drift-report-A.md", """
            # Drift Report

            ## Out-of-Scope Observations
            - `src/unresolved.py` — 3 exports
            - `src/already_skipped.py` — 2 exports
        """)
        result = mod.dispatch(
            forge_data_folder=forge,
            skill_name="x",
            baseline_version="1.0.0",
            brief_path=brief_path,
        )
        assert result["status"] == "candidates-found"
        assert result["candidates_total"] == 2
        statuses = {c["path"]: c["status"] for c in result["classified"]}
        assert statuses["src/unresolved.py"] == "unresolved"
        assert statuses["src/already_skipped.py"] == "pre-decided-skipped"
        assert result["summary"]["unresolved_count"] == 1
        assert result["summary"]["pre_decided_count"] == 1

    def test_headless_deferrals_count_as_unresolved(self, tmp_path: Path) -> None:
        # Both a deferred-headless amendment and the legacy headless skip reach
        # the prompt again, and the summary counts them as unresolved.
        brief_path = _write_brief(tmp_path, [
            {"action": "deferred-headless", "category": "scope-expansion", "path": "src/deferred.py"},
            {"action": "skipped", "category": "scope-expansion", "path": "src/legacy.py",
             "reason": "headless: no user to prompt"},
            {"action": "skipped", "category": "scope-expansion", "path": "src/declined.py",
             "reason": "user declined promotion at update-skill §1c"},
        ])
        forge = tmp_path / "forge"
        d = _make_report_dir(forge, "x", "1.0.0")
        _write_report(d, "drift-report-A.md", """
            # Drift Report

            ## Out-of-Scope Observations
            - `src/deferred.py` - 1 export
            - `src/legacy.py` - 2 exports
            - `src/declined.py` - 3 exports
        """)
        result = mod.dispatch(forge_data_folder=forge, skill_name="x", baseline_version="1.0.0",
                              brief_path=brief_path)
        by_path = {c["path"]: (c["status"], c["prior_action"]) for c in result["classified"]}
        assert by_path == {
            "src/deferred.py": ("unresolved", "deferred-headless"),
            "src/legacy.py": ("unresolved", "deferred-headless"),
            "src/declined.py": ("pre-decided-skipped", "skipped"),
        }
        assert result["summary"] == {"pre_decided_count": 1, "covered_count": 0, "excluded_count": 0,
                                     "unresolved_count": 2}

    def test_a_path_an_include_takes_is_not_asked(self, tmp_path: Path) -> None:
        """cocoindex v1.4.0 and cognee v1.6.14: the drift report lists files an existing scope.include glob already
        takes. Category A extracts them with no promotion, so dispatch asks nothing about them; nor about one an
        exclude takes too (storybook v11.0.6: 150 of its 452), which a promotion could not bring in. One no glob
        takes is asked about as before."""
        brief = {"name": "x", "version": "1.0.0", "scope": {
            "include": ["python/cocoindex/connectors/**/*.py", "cognee/api/v1/**", "cognee/infrastructure/**"],
            "exclude": ["cognee/infrastructure/**"],
            "amendments": [{"action": "skipped", "path": "cognee/api/v1/memify/memify.py",
                            "reason": "already in scope through cognee/api/v1/**"}]}}
        brief_path = tmp_path / "brief.yaml"
        brief_path.write_text(yaml.safe_dump(brief), encoding="utf-8")
        forge = tmp_path / "forge"
        d = _make_report_dir(forge, "x", "1.0.0")
        _write_report(d, "drift-report-A.md", """
            # Drift Report

            ## Out-of-Scope Observations
            - `python/cocoindex/connectors/localfs/_common.py` - FilePath
            - `cognee/api/v1/serve/serve.py` - serve
            - `cognee/api/v1/memify/memify.py` - memify
            - `cognee/infrastructure/session/session_node_set.py` - SessionNodeSetConflictError
            - `cognee/modules/conflicts/methods.py` - 2 exports
        """)
        result = mod.dispatch(forge_data_folder=forge, skill_name="x", baseline_version="1.0.0",
                              brief_path=brief_path)
        by_path = {c["path"]: (c["status"], c["prior_action"], c["covered_by"], c["excluded_by"])
                   for c in result["classified"]}
        assert by_path == {
            "python/cocoindex/connectors/localfs/_common.py": ("already-in-scope", None,
                                                               "python/cocoindex/connectors/**/*.py", None),
            "cognee/api/v1/serve/serve.py": ("already-in-scope", None, "cognee/api/v1/**", None),
            # a decision a person recorded stands
            "cognee/api/v1/memify/memify.py": ("pre-decided-skipped", "skipped", None, None),
            # an exclude wins over an include, and over the include a promotion would append
            "cognee/infrastructure/session/session_node_set.py": ("pre-decided-skipped", None, None,
                                                                  "cognee/infrastructure/**"),
            "cognee/modules/conflicts/methods.py": ("unresolved", None, None, None),
        }
        assert result["summary"] == {"pre_decided_count": 1, "covered_count": 2, "excluded_count": 1,
                                     "unresolved_count": 1}


# --------------------------------------------------------------------------
# CLI integration
# --------------------------------------------------------------------------


def _run_cli(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SCRIPT_PATH), *args],
        capture_output=True,
        text=True,
        check=False,
    )


class TestCli:
    def test_no_report_exits_0(self, tmp_path: Path) -> None:
        brief_path = _write_brief(tmp_path, [])
        forge = tmp_path / "forge"
        forge.mkdir()
        result = _run_cli(
            "dispatch",
            "--skill-name", "x",
            "--baseline-version", "1.0.0",
            "--forge-data-folder", str(forge),
            "--brief", str(brief_path),
        )
        assert result.returncode == 0, result.stderr
        payload = json.loads(result.stdout)
        assert payload["status"] == "no-report"

    def test_candidates_found_via_cli(self, tmp_path: Path) -> None:
        brief_path = _write_brief(tmp_path, [])
        forge = tmp_path / "forge"
        d = _make_report_dir(forge, "x", "1.0.0")
        _write_report(d, "drift-report-A.md", """
            # Report

            ## Out-of-Scope Observations
            - `src/new.py` — 1 export
        """)
        result = _run_cli(
            "dispatch",
            "--skill-name", "x",
            "--baseline-version", "1.0.0",
            "--forge-data-folder", str(forge),
            "--brief", str(brief_path),
        )
        assert result.returncode == 0
        payload = json.loads(result.stdout)
        assert payload["status"] == "candidates-found"
        assert payload["candidates_total"] == 1

    def test_a_covered_file_that_did_not_change_is_still_extracted(self, tmp_path: Path) -> None:
        """1377 review M2, cocoindex's localfs/_common.py: the same bytes at v1.0.0 and v1.4.0, but its FilePath is
        newly re-exported. An include glob takes it, so §1c asks nothing; Category A still adds an untracked file
        only when it changed or a promoted scope-expansion amendment names it. --covered-amendments writes that
        amendment, `amend` takes the file as written, and Category A then adds the file; without it, it does not."""
        root = tmp_path / "src"
        for rel in ("pkg/a.py", "pkg/localfs/_common.py"):
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            (root / rel).write_bytes(b"def f():\n    pass\n")
        brief_path = tmp_path / "skill-brief.yaml"
        brief_path.write_bytes(b"name: x\nversion: 1.0.0\nscope:\n  type: public-api\n  include:\n  - pkg/**/*.py\n")
        forge = tmp_path / "forge"
        _write_report(_make_report_dir(forge, "x", "1.0.0"), "drift-report-A.md", """
            # Report

            ## Out-of-Scope Observations
            - `pkg/localfs/_common.py` - exports `FilePath` through `pkg/localfs/__init__.py`
            - `pkg/other.py` - 1 export
        """)
        out = tmp_path / "run" / "covered-amendments.json"
        result = _run_cli("dispatch", "--skill-name", "x", "--baseline-version", "1.0.0",
                          "--forge-data-folder", str(forge), "--brief", str(brief_path),
                          "--covered-amendments", str(out), "--date", "2026-12-17")
        assert result.returncode == 0, result.stderr
        payload = json.loads(result.stdout)
        assert payload["covered_amendments"] == str(out) and payload["summary"]["covered_count"] == 2
        assert json.loads(out.read_bytes()) == {"amendments": [
            {"path": path, "action": "promoted", "category": "scope-expansion", "evidence": evidence,
             "date": "2026-12-17", "workflow": "skf-update-skill",
             "reason": "in scope through scope.include glob pkg/**/*.py: recorded so detect-changes extracts it"}
            for path, evidence in (("pkg/localfs/_common.py", "exports `FilePath` through `pkg/localfs/__init__.py`"),
                                   ("pkg/other.py", "1 export"))]}

        spec = importlib.util.spec_from_file_location(
            "skf_classify_for_dispatch", SCRIPT_PATH.parent / "skf-classify-changed-files.py")
        classify = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(classify)

        def added() -> list[str]:
            brief = yaml.safe_load(brief_path.read_bytes())
            provenance = {"provenance_version": "2.0", "source_commit": "a", "generated_at": "2026-01-01T00:00:00Z",
                          "entries": [{"export_name": "f", "source_file": "pkg/a.py"}], "file_entries": []}
            changed = {"base": "b" * 40, "target": "c" * 40, "files": [{"status": "M", "path": "pkg/a.py"}]}
            r = classify.classify(root, provenance, brief, diff_status="ok", changed=changed)
            return sorted(r["category_a"]["added"])

        assert added() == []  # the include alone: the unchanged file is never extracted
        amended = subprocess.run([sys.executable, str(SCRIPT_PATH.parent / "skf-write-skill-brief.py"), "amend",
                                  "--target", str(brief_path)], input=out.read_text(encoding="utf-8"),
                                 capture_output=True, text=True, check=False)
        assert amended.returncode == 0, amended.stderr
        assert json.loads(amended.stdout)["appended"] == 2 and json.loads(amended.stdout)["included"] == []
        assert added() == ["pkg/localfs/_common.py"]  # pkg/other.py is no file here
        # the next run's dispatch reads them as decided, and writes none again
        result = _run_cli("dispatch", "--skill-name", "x", "--baseline-version", "1.0.0",
                          "--forge-data-folder", str(forge), "--brief", str(brief_path),
                          "--covered-amendments", str(tmp_path / "again.json"))
        again = json.loads(result.stdout)
        assert (again["covered_amendments"], again["summary"]["pre_decided_count"]) == (None, 2)
        assert not (tmp_path / "again.json").exists()

    def test_missing_forge_dir_exits_1(self, tmp_path: Path) -> None:
        brief_path = _write_brief(tmp_path, [])
        result = _run_cli(
            "dispatch",
            "--skill-name", "x",
            "--baseline-version", "1.0.0",
            "--forge-data-folder", str(tmp_path / "missing"),
            "--brief", str(brief_path),
        )
        assert result.returncode == 1
        assert "not a directory" in result.stderr

    def test_missing_brief_exits_1(self, tmp_path: Path) -> None:
        forge = tmp_path / "forge"
        forge.mkdir()
        result = _run_cli(
            "dispatch",
            "--skill-name", "x",
            "--baseline-version", "1.0.0",
            "--forge-data-folder", str(forge),
            "--brief", str(tmp_path / "missing.yaml"),
        )
        assert result.returncode == 1
        assert "brief not found" in result.stderr

    def test_no_subcommand_exits_2(self) -> None:
        result = _run_cli()
        assert result.returncode == 2

    def test_a_reader_it_cannot_load_exits_1(self, tmp_path: Path) -> None:
        # The script copied alone: skf-validate-feasibility-report.py is not beside it.
        alone = tmp_path / "alone"
        alone.mkdir()
        script = alone / SCRIPT_PATH.name
        shutil.copyfile(SCRIPT_PATH, script)
        brief_path = _write_brief(tmp_path, [])
        forge = tmp_path / "forge"
        _write_report(_make_report_dir(forge, "x", "1.0.0"), "drift-report-A.md", "# Report")
        result = subprocess.run(
            [sys.executable, str(script), "dispatch", "--skill-name", "x", "--baseline-version", "1.0.0",
             "--forge-data-folder", str(forge), "--brief", str(brief_path)],
            capture_output=True, text=True, check=False,
        )
        assert result.returncode == 1, result.stdout + result.stderr
        assert result.stdout == ""
        # The helper's own one-line error, never an uncaught traceback.
        assert result.stderr.startswith(
            "error: cannot load skf-validate-feasibility-report.py beside skf-provenance-gap-dispatch.py"
        ), result.stderr
        assert "Traceback" not in result.stderr
