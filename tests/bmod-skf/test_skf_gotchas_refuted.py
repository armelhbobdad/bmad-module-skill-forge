"""Export drops a gotcha the latest test report shows wrong, or one SKILL.md no longer names.

The N06 re-baseline (14.0.2) exported tessl-cli with "`--workspace` is required whenever `--json` is set" on the
snippet's `|gotchas:` line, a claim a review outside Test Skill refuted, because SKILL.md:35 still stated it and the
model judged the prior pitfall backed. `gotchas resolve --test-report` now reads the latest test report's gap ledger
and Claim Checks table and drops, before any slot is given, each pitfall a refuting finding cites; `--skill-md` drops
a backed prior pitfall naming what SKILL.md no longer holds. Neither is left to the model's judgment. The reports
here are written for the tests: tessl-cli's real 14.0.2 report records no finding against that pitfall, so it
refutes nothing there (test_the_real_n06_split_body_gaps_refute_nothing uses that report's GAP-008 record, as
copied into GAP_008, with a table row written for the test).
"""

from __future__ import annotations

import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).parents[2]
SCRIPTS = REPO / "skills" / "bmod-skf" / "scripts"
SCRIPT = SCRIPTS / "skf-rebuild-managed-sections.py"
RULES = SCRIPTS / "shared" / "references" / "snippet-content-rules.md"
EXPORT = REPO / "skills" / "skf-export-skill" / "references"
TEST_SKILL = REPO / "skills" / "skf-test-skill" / "scripts"


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


rms = _load("skf_rebuild_managed_sections_refuted", SCRIPT)

WORKSPACE = "`--workspace` is required whenever `--json` is set"
REVIEW = "`tessl skill review` was removed in 0.106.0 and exits non-zero: use `tessl review run` with `--workspace`"
ERROR_DOC = ("since 0.129.0 a failing `--json` command prints an `{\"error\": ...}` document on stdout, where older "
             "CLIs used stderr")
SKILL_MD = "\n".join([
    "---",
    "name: tessl-cli",
    "---",
    "# Tessl CLI 0.129.0",
    "",
    "## Gotchas",
    "",
    f"- {REVIEW} [EXT:https://docs.tessl.io/improving-your-skills/migrate-from-skill-review.md]",
    f"- {WORKSPACE}, because a non-interactive run cannot prompt for one "
    "[EXT:https://docs.tessl.io/codifying-and-enforcing/gate-skill-quality-in-ci.md]",
    f"- {ERROR_DOC} [EXT:https://docs.tessl.io/reference/cli-commands.md]",
    "",
]) + "\n"
WORKSPACE_LINE = 9  # SKILL_MD's line that states WORKSPACE
RUN_ID = "20261217T100000Z-abcd1234"
GENERATED = "2026-12-17T09:00:00Z"  # the package's metadata.json generation_date, before the test
REPORT_NAME = f"test-report-tessl-cli-{RUN_ID}.md"


def _put(path: Path, text: str | bytes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text if isinstance(text, bytes) else text.encode("utf-8"))
    return path


class Forge:
    """A tessl-cli package with its prior snippet, an export manifest and a forge-data folder for its report."""

    def __init__(self, root: Path, *, exported: bool = False, line: str | None = None, skill_md: str = SKILL_MD,
                 generated: str | None = GENERATED):
        self.skills = root / "skills"
        self.package = self.skills / "tessl-cli" / "0.129.0" / "tessl-cli"
        self.forge = root / "forge-data" / "tessl-cli" / "0.129.0"
        versions = {"0.129.0": {"ides": [], "last_exported": "2026-12-16", "status": "active"}} if exported else {}
        entry = {"active_version": "0.129.0", "versions": versions} if exported else None
        _put(self.skills / ".export-manifest.json",
             json.dumps({"schema_version": "2", "exports": {"tessl-cli": entry} if entry else {}}))
        self.snippet = _put(self.package / "context-snippet.md", "\n".join([
            "[tessl-cli v0.129.0]|root: .claude/skills/tessl-cli/",
            "|IMPORTANT: tessl-cli v0.129.0: read SKILL.md before writing tessl-cli code.",
            f"|gotchas: {line if line is not None else '; '.join([REVIEW, ERROR_DOC, WORKSPACE])}",
        ]) + "\n")
        self.skill_md = _put(self.package / "SKILL.md", skill_md)
        meta = {"name": "tessl-cli", "version": "0.129.0"}
        _put(self.package / "metadata.json", json.dumps({**meta, "generation_date": generated} if generated else meta))
        self.root = root

    def report(self, claim_rows: list[tuple[str, str, str]] = (), *, run_id_in_frontmatter: bool = True,
               split_body: list[str] = (), folder: Path | None = None, test_date: str | None = None) -> Path:
        lines = ["---", f"runId: {RUN_ID}" if run_id_in_frontmatter else "skillName: tessl-cli"]
        lines += [f"testDate: '{test_date}'"] if test_date else []
        lines += ["---", "", "# Test Report: tessl-cli", ""]
        if split_body:
            lines += ["## Coherence Analysis", "", "### Reference Consistency (split-body)", "",
                      "| # | Reference File | Export | Issue | Other Side | Reference Line | Contradicted Side |",
                      "|---|---------------|--------|-------|------------|---------------|-------------------|",
                      *split_body, ""]
        lines += ["## Gap Report", "", "No gaps.", ""]
        if claim_rows:
            lines += ["## Claim Checks (advisory)", "", "| # | Where | Shape | Finding |", "|---|---|---|---|"]
            lines += [f"| {n} | `{where}` | {shape} | {finding} |" for n, (where, shape, finding)
                      in enumerate(claim_rows, start=1)]
            lines += ["", "## After", "", "| 9 | `SKILL.md:9` | history stated as present | out of the section |"]
        return _put((folder or self.forge) / REPORT_NAME, "\n".join(lines) + "\n")

    def ledger(self, records: list[dict], folder: Path | None = None) -> Path:
        full = [{"id": f"GAP-{n:03d}", "group": "Coherence", "remediation": "fix it", "stage": "coherence-check",
                 **record} for n, record in enumerate(records, start=1)]
        return _put((folder or self.forge) / f"test-findings-{RUN_ID}.json",
                    json.dumps({"schema_version": 1, "run_id": RUN_ID, "stages": ["coherence-check"],
                                "records": full}))

    def resolve(self, backed: list, new: list | None = None, *extra: str, code: int = 0) -> dict:
        judgments = _put(self.root / "stage" / "gotchas" / "tessl-cli.json",
                         json.dumps({"backed": backed, "new_gotchas": new or []}))
        proc = subprocess.run(
            [sys.executable, str(SCRIPT), "gotchas", "resolve", str(self.snippet), "--skills-folder",
             str(self.skills), "--skill", "tessl-cli", "--judgments", str(judgments), *extra],
            capture_output=True, text=True, encoding="utf-8", timeout=60)
        assert proc.returncode == code, proc.stdout + proc.stderr
        return json.loads(proc.stdout) if proc.stdout.strip() else {"stderr": proc.stderr}

    def export(self, backed: list, new: list | None = None, report: Path | None = None) -> dict:
        extra = ["--skill-md", str(self.skill_md)] + (["--test-report", str(report)] if report else [])
        return self.resolve(backed, new, *extra)


def _gap(source: str, category: str = "inaccurate-reference", severity: str = "Medium",
         title: str = "--workspace is scoped to review run, review run security and review fix") -> dict:
    return {"severity": severity, "category": category, "title": title, "source": source,
            "issue": "page-1.md:856 rejects --workspace on review view with a run id"}


class TestRefutedByTheTestReport:
    def test_a_pitfall_a_gap_shows_wrong_is_dropped_before_any_slot(self, tmp_path):
        """SKILL.md still states the pitfall and the model judged it backed, yet a gap at its line refutes it, so the
        line keeps the other two and says why it dropped the third. The gap is written for the test: the N06
        re-baseline's own report holds none against this pitfall, and Export keeps it there."""
        forge = Forge(tmp_path)
        forge.ledger([_gap(f"SKILL.md:{WORKSPACE_LINE}")])
        placed = forge.export([True, True, True], report=forge.report())
        assert placed["line"] == f"{REVIEW}; {ERROR_DOC}"
        assert placed["dropped"] == [{
            "text": WORKSPACE, "reason": "refuted",
            "by": f"{REPORT_NAME} GAP-001, inaccurate-reference at SKILL.md:{WORKSPACE_LINE}: --workspace is scoped "
                  "to review run, review run security and review fix page-1.md:856 rejects --workspace on review "
                  "view with a run id"}]
        assert placed["carried"] == [] and placed["left_off"] == [] and placed["warnings"] == []

    def test_a_refuted_pitfall_is_never_carried_on_a_re_export(self, tmp_path):
        """Judged unbacked on a re-export, it would be carried `[CARRIED]` into a free slot; refuted, it is not."""
        forge = Forge(tmp_path, exported=True)
        forge.ledger([_gap(f"SKILL.md:{WORKSPACE_LINE}-{WORKSPACE_LINE}")])
        placed = forge.export([True, True, False], report=forge.report())
        assert placed["line"] == f"{REVIEW}; {ERROR_DOC}"
        assert [(d["text"], d["reason"]) for d in placed["dropped"]] == [(WORKSPACE, "refuted")]
        assert placed["carried"] == []
        without = forge.export([True, True, False])
        assert without["carried"] == [WORKSPACE], "with no report the unbacked pitfall is carried as before"

    def test_a_claim_check_row_refutes_the_pitfall_its_cited_line_states(self, tmp_path):
        forge = Forge(tmp_path)
        report = forge.report([(f"SKILL.md:{WORKSPACE_LINE}", "history stated as present", "0.99.0 behavior"),
                               ("SKILL.md:8", "doc provenance not pinned", "the page is not pinned")])
        placed = forge.export([True, True, True], report=report)
        assert [(d["text"], d["reason"]) for d in placed["dropped"]] == [(WORKSPACE, "refuted")]
        assert placed["dropped"][0]["by"] == (f"{REPORT_NAME} claim check, history stated as present at "
                                              f"SKILL.md:{WORKSPACE_LINE}: 0.99.0 behavior")
        assert placed["line"] == f"{REVIEW}; {ERROR_DOC}", "an unpinned citation refutes nothing"

    def test_a_snippet_line_finding_refutes_only_the_pitfall_its_text_quotes(self, tmp_path):
        """The gotchas line holds every pitfall, so a finding on it refutes only the one it quotes."""
        forge = Forge(tmp_path)
        forge.ledger([_gap("context-snippet.md:3", title=f"wrong: {WORKSPACE}"),
                      _gap("context-snippet.md:3", title="the gotchas line is wrong somewhere")])
        placed = forge.export([True, True, True], report=forge.report())
        assert placed["line"] == f"{REVIEW}; {ERROR_DOC}"
        assert [d["text"] for d in placed["dropped"]] == [WORKSPACE]

    @pytest.mark.parametrize("record", [
        pytest.param(_gap(f"SKILL.md:{WORKSPACE_LINE}", category="observation"), id="observation"),
        pytest.param(_gap(f"SKILL.md:{WORKSPACE_LINE}", category="stale-documentation"), id="stale-documentation"),
        pytest.param(_gap(f"SKILL.md:{WORKSPACE_LINE}", severity="Info"), id="info"),
        pytest.param(_gap("SKILL.md:4", title="stale line number"), id="a-line-that-states-none"),
        pytest.param(_gap("Section 7b", title="no line"), id="a-section-reference"),
        pytest.param(_gap(f"../../outside/SKILL.md:{WORKSPACE_LINE}"), id="a-file-outside-the-package"),
    ])
    def test_a_finding_that_does_not_show_the_pitfall_wrong_refutes_nothing(self, tmp_path, record):
        forge = Forge(tmp_path)
        _put(tmp_path / "skills" / "tessl-cli" / "outside" / "SKILL.md", SKILL_MD)
        forge.ledger([record])
        placed = forge.export([True, True, True], report=forge.report())
        assert placed["line"] == f"{REVIEW}; {ERROR_DOC}; {WORKSPACE}"
        assert placed["dropped"] == [] and placed["warnings"] == []

    def test_a_row_outside_the_claim_checks_section_refutes_nothing(self, tmp_path):
        forge = Forge(tmp_path)
        report = forge.report([("SKILL.md:8", "doc provenance not pinned", "the page is not pinned")])
        assert "| 9 | `SKILL.md:9` | history stated as present |" in report.read_text(encoding="utf-8")
        placed = forge.export([True, True, True], report=report)
        assert placed["line"] == f"{REVIEW}; {ERROR_DOC}; {WORKSPACE}" and placed["dropped"] == []

    def test_a_finding_on_a_line_refutes_the_pitfall_that_line_states(self, tmp_path):
        """The same gap, at the line that states REVIEW, drops REVIEW and keeps the rest."""
        forge = Forge(tmp_path)
        forge.ledger([_gap("SKILL.md:8", title="another claim")])
        placed = forge.export([True, True, True], report=forge.report())
        assert placed["line"] == f"{ERROR_DOC}; {WORKSPACE}"

    def test_a_new_gotcha_a_finding_refutes_takes_no_slot(self, tmp_path):
        forge = Forge(tmp_path, line=REVIEW)
        forge.ledger([_gap(f"SKILL.md:{WORKSPACE_LINE}")])
        placed = forge.export([True], [WORKSPACE, ERROR_DOC], report=forge.report())
        assert placed["line"] == f"{REVIEW}; {ERROR_DOC}"
        assert [(d["text"], d["reason"]) for d in placed["dropped"]] == [(WORKSPACE, "refuted")]

    def test_the_run_id_comes_from_the_report_name_without_frontmatter(self, tmp_path):
        forge = Forge(tmp_path)
        forge.ledger([_gap(f"SKILL.md:{WORKSPACE_LINE}")])
        placed = forge.export([True, True, True], report=forge.report(run_id_in_frontmatter=False))
        assert [d["text"] for d in placed["dropped"]] == [WORKSPACE]

    def test_a_report_with_no_ledger_beside_it_refutes_only_by_its_claim_checks(self, tmp_path):
        forge = Forge(tmp_path)
        placed = forge.export([True, True, True], report=forge.report())
        assert placed["dropped"] == [] and placed["warnings"] == []

    @pytest.mark.parametrize("ledger, warning", [
        pytest.param(b"{not json", "cannot read the gap ledger", id="not-json"),
        pytest.param(b"\xff\xfe\x00", "cannot read the gap ledger", id="not-utf8"),
        pytest.param(b'{"records": 3}', "holds no `records` list", id="no-records"),
    ])
    def test_a_ledger_it_cannot_use_gives_a_warning_and_refutes_nothing(self, tmp_path, ledger, warning):
        forge = Forge(tmp_path)
        _put(forge.forge / f"test-findings-{RUN_ID}.json", ledger)
        placed = forge.export([True, True, True], report=forge.report())
        assert placed["line"] == f"{REVIEW}; {ERROR_DOC}; {WORKSPACE}"
        assert len(placed["warnings"]) == 1 and warning in placed["warnings"][0]

    def test_a_report_it_cannot_read_gives_a_warning_and_the_export_goes_on(self, tmp_path):
        forge = Forge(tmp_path)
        report = _put(forge.forge / REPORT_NAME, b"\xff\xfe bad")
        placed = forge.export([True, True, True], report=report)
        assert placed["line"] == f"{REVIEW}; {ERROR_DOC}; {WORKSPACE}"
        assert placed["warnings"] and "it refutes no gotcha" in placed["warnings"][0]


CORRECTED = "`--workspace` is required for `review run` and `review fix` with `--json`"
# The N06 tessl-cli 0.129.0 report's GAP-008, as its ledger holds it, and the line it cites.
REGION = ("`--region` works on every command, is not shown in `tessl --help`, and takes precedence over "
          "`TESSL_REGION`")
REGION_LINE = (f"- {REGION}, the `region` field in `tessl.json` and the region last logged in to "
               "[EXT:https://docs.tessl.io/reference/cli-commands.md]")
GAP_008 = {
    "severity": "High", "category": "split-body-mismatch", "source": "references/auth-and-install.md:63",
    "title": "Split-body mismatch: tessl (references/auth-and-install.md)", "export": "tessl",
    "issue": "SKILL.md says `tessl --help` and `tessl <command> --help` show every command and flag; "
             "references/auth-and-install.md says the `--region` flag, which works on every command, is not shown "
             "in `tessl --help`",
    "remediation": "No source settled it: a docs-only skill has no pinned source to read. Edit "
                   "references/auth-and-install.md:63, taking the form of SKILL.md:132 (`tessl --help` and "
                   "`tessl <command> --help` show every command and flag)",
}
HELP = "`tessl --help` and `tessl <command> --help` show every command and flag"


def _split_row(side: str) -> str:
    return (f"| 1 | references/auth-and-install.md | `tessl` | SKILL.md says {HELP}; the reference says the `--region` "
            f"flag is not shown | SKILL.md:132 | 63 | {side} |")


class TestTheReportMustBeTheOneOfThisPackage:
    """A report refutes only the package it tested: its version's, written no earlier than the package's last write."""

    def test_a_repair_in_place_since_the_report_refutes_nothing(self, tmp_path):
        """TS failed on SKILL.md:9, US --from-test-report rewrote that line in the same version, then EX ran with no
        re-test: the report's GAP-001 cites a line that now holds the corrected gotcha (fails before 14.1, which
        dropped it as refuted)."""
        repaired = SKILL_MD.replace(f"{WORKSPACE}, because a non-interactive run cannot prompt for one", CORRECTED)
        assert repaired.splitlines()[WORKSPACE_LINE - 1].startswith(f"- {CORRECTED}")
        forge = Forge(tmp_path, line=f"{REVIEW}; {ERROR_DOC}", skill_md=repaired, generated="2026-12-17T11:00:00Z")
        forge.ledger([_gap(f"SKILL.md:{WORKSPACE_LINE}", title=f"Inaccurate reference: {WORKSPACE}")])
        placed = forge.export([True, True], [CORRECTED], report=forge.report())
        assert placed["line"] == f"{REVIEW}; {ERROR_DOC}; {CORRECTED}"
        assert placed["dropped"] == []
        assert placed["warnings"] == [
            f"the test report {REPORT_NAME} refutes no gotcha: it is older than the package's last change "
            "(metadata.json `generation_date` 2026-12-17T11:00:00Z), so the lines it cites may hold other text now: "
            "run `@Ferris TS` again, then re-run export"]

    def test_a_report_of_the_same_second_still_refutes(self, tmp_path):
        forge = Forge(tmp_path, generated="2026-12-17T10:00:00Z")
        forge.ledger([_gap(f"SKILL.md:{WORKSPACE_LINE}")])
        placed = forge.export([True, True, True], report=forge.report())
        assert [d["text"] for d in placed["dropped"]] == [WORKSPACE] and placed["warnings"] == []

    def test_a_later_test_date_counts_as_the_report_s_time(self, tmp_path):
        forge = Forge(tmp_path, generated="2026-12-17T10:30:00Z")
        forge.ledger([_gap(f"SKILL.md:{WORKSPACE_LINE}")])
        placed = forge.export([True, True, True], report=forge.report(test_date="2026-12-17T11:00:00Z"))
        assert [d["text"] for d in placed["dropped"]] == [WORKSPACE]

    def test_the_flat_report_of_another_version_never_refutes(self, tmp_path):
        """skf-find-test-report.py falls back to forge-data/<skill>/test-report-*.md when the version folder holds
        none: such a report may be of any version (fails before 14.1)."""
        forge = Forge(tmp_path)
        flat = forge.forge.parent
        forge.ledger([_gap(f"SKILL.md:{WORKSPACE_LINE}")], folder=flat)
        placed = forge.export([True, True, True], report=forge.report(folder=flat))
        assert placed["line"] == f"{REVIEW}; {ERROR_DOC}; {WORKSPACE}" and placed["dropped"] == []
        assert placed["warnings"] == [f"the test report {REPORT_NAME} refutes no gotcha: it is not in the forge data "
                                      "folder of version 0.129.0, the package's"]

    @pytest.mark.parametrize("meta, reason", [
        pytest.param(None, "the package has no metadata.json", id="no-metadata"),
        pytest.param({"name": "tessl-cli", "version": "0.129.0"}, "records no readable `generation_date`", id="no-date"),
        pytest.param({"name": "tessl-cli", "generation_date": GENERATED}, "records no version", id="no-version"),
        pytest.param({"name": "tessl-cli", "version": "0.129.0", "generation_date": "2026-12-17"},
                     "older than the package's last change", id="a-date-alone-is-read-as-its-end"),
    ])
    def test_a_package_it_cannot_date_refutes_nothing(self, tmp_path, meta, reason):
        forge = Forge(tmp_path)
        if meta is None:
            (forge.package / "metadata.json").unlink()
        else:
            _put(forge.package / "metadata.json", json.dumps(meta))
        forge.ledger([_gap(f"SKILL.md:{WORKSPACE_LINE}")])
        placed = forge.export([True, True, True], report=forge.report())
        assert placed["dropped"] == [] and len(placed["warnings"]) == 1 and reason in placed["warnings"][0]

    @pytest.mark.parametrize("text, latest, expected", [
        ("20261216T140343Z-5c0e8df4", False, "2026-12-16T14:03:43+00:00"),
        ("2026-12-16T14:03:43Z", True, "2026-12-16T14:03:43+00:00"),
        ("2026-12-16T14:03:43+02:00", True, "2026-12-16T12:03:43+00:00"),
        ("2026-12-16", True, "2026-12-17T12:00:00+00:00"),
        ("2026-12-16", False, "2026-12-15T10:00:00+00:00"),
        ("2026-12-16T14:03:43", True, "2026-12-17T02:03:43+00:00"),
        ("yesterday", True, None),
        ("9999-12-31", True, None),
        ("0001-01-01", False, None),
        ("9999-12-31T23:00:00", True, None),
        ("0001-01-01T01:00:00", False, None),
        ("9999-12-31T23:00:00-05:00", True, None),
        ("0001-01-01T00:00:00+05:00", False, None),
    ])
    def test_times_are_read_cautiously(self, text, latest, expected):
        moment = rms._instant(text, latest)
        assert (moment.isoformat() if moment else None) == expected


class TestTwoPlacesThatDisagree:
    """A split-body gap or a self-disagreement row says two places disagree, not which is wrong (fails before 14.1)."""

    def _forge(self, tmp_path: Path) -> Forge:
        forge = Forge(tmp_path, line=f"{REVIEW}; {REGION}; {HELP}")
        lines = forge.skill_md.read_text(encoding="utf-8").splitlines()
        # added so the names rule does not drop REGION: the real SKILL.md names `--region` but not `TESSL_REGION`
        lines += ["- `--region` takes precedence over `TESSL_REGION`"]
        lines += [""] * (131 - len(lines)) + [f"| {HELP} | Every command and flag |"]
        _put(forge.skill_md, "\n".join(lines) + "\n")
        _put(forge.package / "references" / "auth-and-install.md", "\n" * 62 + REGION_LINE + "\n")
        return forge

    def test_the_real_n06_split_body_gaps_refute_nothing(self, tmp_path):
        """GAP-008 of tessl-cli's 14.0.2 report, which no source settled: neither side, nor the text that quotes
        both, drops a pitfall."""
        forge = self._forge(tmp_path)
        forge.ledger([GAP_008])
        placed = forge.export([True, True, True], report=forge.report(split_body=[_split_row("not settled")]))
        assert placed["line"] == f"{REVIEW}; {REGION}; {HELP}"
        assert placed["dropped"] == [] and placed["warnings"] == []

    def test_a_side_the_source_settled_as_wrong_refutes_by_its_line_alone(self, tmp_path):
        forge = self._forge(tmp_path)
        forge.ledger([GAP_008])
        placed = forge.export([True, True, True],
                              report=forge.report(split_body=[_split_row("references/auth-and-install.md")]))
        assert placed["line"] == f"{REVIEW}; {HELP}", "the other side, which the gap's text quotes, is kept"
        assert [(d["text"], d["reason"]) for d in placed["dropped"]] == [(REGION, "refuted")]

    def test_a_settled_other_side_is_not_the_gap_s_line(self, tmp_path):
        """The row settles SKILL.md, so the gap's Source would be SKILL.md:132: a gap at the reference refutes nothing."""
        forge = self._forge(tmp_path)
        forge.ledger([GAP_008])
        placed = forge.export([True, True, True], report=forge.report(split_body=[_split_row("SKILL.md")]))
        assert placed["dropped"] == []

    @pytest.mark.parametrize("side", ["none", "not settled"])
    def test_a_row_that_names_no_side_settles_nothing(self, side):
        report = "\n".join(["### Reference Consistency (split-body)", "",
                            "| # | Reference File | Export | Issue | Other Side | Reference Line | Contradicted Side |",
                            "|---|---|---|---|---|---|---|", _split_row(side)])
        assert rms._contradicted_sides(report) == set()

    def test_a_self_disagreement_row_refutes_nothing(self, tmp_path):
        forge = self._forge(tmp_path)
        report = forge.report([(f"SKILL.md:{WORKSPACE_LINE}", "package disagrees with itself",
                                f"SKILL.md:8 says {REVIEW}; SKILL.md:9 says {WORKSPACE}")])
        placed = forge.export([True, True, True], report=report)
        assert placed["dropped"] == []


V5_HEADER = "| # | Reference File | Export | Issue | SKILL.md Line | Reference Line | Contradicted Side |"
OLD_HEADER = "| # | Reference File | Export | Issue | SKILL.md Line | Reference Line |"


class TestAReportNoReaderForesawNeverHaltsTheExport:
    """resolve exits 0 with its JSON and places the gotchas, whatever the report holds (fails on 7c7405d0c, which
    raised KeyError or OverflowError, so Export halted where 14.0 finished)."""

    def _report(self, forge: Forge, table: list[str], **front) -> Path:
        report = forge.report(**front)
        text = report.read_text(encoding="utf-8").replace(
            "## Gap Report", "\n".join(["### Reference Consistency (split-body)", "", *table, "", "## Gap Report"]), 1)
        return _put(report, text)

    @pytest.mark.parametrize("table", [
        pytest.param([V5_HEADER, "|---|---|---|---|---|---|---|",
                      "| 1 | references/auth.md | `tessl` | differs | 132 | 63 | SKILL.md |"], id="skf-5-header"),
        pytest.param([OLD_HEADER, "|---|---|---|---|---|---|",
                      "| 1 | references/auth.md | `tessl` | `--region us|eu` differs | 132 | 63 |"],
                     id="pre-14-header-and-an-unescaped-pipe"),
        pytest.param([V5_HEADER.replace("Contradicted Side", "Contradicted side"), "|---|---|---|---|---|---|---|",
                      "| 1 | references/auth.md | `tessl` | differs | SKILL.md:132 | 63 | references/auth.md |"],
                     id="a-header-word-changed"),
    ])
    def test_a_split_body_table_it_cannot_read_settles_nothing(self, tmp_path, table):
        forge = Forge(tmp_path)
        forge.ledger([_gap(f"SKILL.md:{WORKSPACE_LINE}"),
                      {**GAP_008, "source": "references/auth.md:63"}])
        placed = forge.export([True, True, True], report=self._report(forge, table))
        assert placed["status"] == "ok" and placed["warnings"] == []
        assert placed["line"] == f"{REVIEW}; {ERROR_DOC}", "the rest of the report still refutes"
        assert [d["text"] for d in placed["dropped"]] == [WORKSPACE]

    def test_a_v5_row_settling_the_reference_side_still_settles_it(self):
        report = "\n".join(["### Reference Consistency (split-body)", "", V5_HEADER, "|---|---|---|---|---|---|---|",
                            "| 1 | references/auth.md | `tessl` | differs | 132 | 63 | references/auth.md |"])
        assert rms._contradicted_sides(report) == {"references/auth.md:63"}

    def test_a_generation_date_out_of_range_sets_the_report_aside(self, tmp_path):
        forge = Forge(tmp_path, generated="9999-12-31")
        forge.ledger([_gap(f"SKILL.md:{WORKSPACE_LINE}")])
        placed = forge.export([True, True, True], report=forge.report())
        assert placed["status"] == "ok" and placed["dropped"] == []
        assert placed["line"] == f"{REVIEW}; {ERROR_DOC}; {WORKSPACE}"
        assert placed["warnings"] == [f"the test report {REPORT_NAME} refutes no gotcha: the package's metadata.json "
                                      "records no readable `generation_date` to date its last change"]

    def test_a_test_date_out_of_range_is_left_for_the_run_id_s_time(self, tmp_path):
        forge = Forge(tmp_path)
        forge.ledger([_gap(f"SKILL.md:{WORKSPACE_LINE}")])
        placed = forge.export([True, True, True], report=forge.report(test_date="0001-01-01"))
        assert placed["status"] == "ok" and placed["warnings"] == []
        assert [d["text"] for d in placed["dropped"]] == [WORKSPACE]

    def test_any_other_failure_to_read_the_report_refutes_nothing_and_says_why(self, tmp_path, monkeypatch):
        forge = Forge(tmp_path)
        forge.ledger([_gap(f"SKILL.md:{WORKSPACE_LINE}")])
        report = forge.report()
        judgments = _put(tmp_path / "stage" / "gotchas" / "tessl-cli.json",
                         json.dumps({"backed": [True, True, True], "new_gotchas": []}))

        def broken(*_args):
            raise RecursionError("a table nested past any limit")

        monkeypatch.setattr(rms, "read_refutations", broken)
        placed = rms.cmd_gotchas_resolve(str(forge.snippet), str(forge.skills), "tessl-cli", str(judgments),
                                         skill_md=str(forge.skill_md), test_report=str(report))
        assert placed["status"] == "ok" and placed["dropped"] == []
        assert placed["line"] == f"{REVIEW}; {ERROR_DOC}; {WORKSPACE}"
        assert placed["warnings"] == [f"the test report {REPORT_NAME} refutes no gotcha: reading it failed "
                                      "(RecursionError: a table nested past any limit)"]


class TestNotStatedTheSameWay:
    def test_a_backed_pitfall_naming_what_skill_md_no_longer_holds_is_dropped(self, tmp_path):
        """SKILL.md renamed the flag: the model judged the old wording backed, the names say otherwise."""
        forge = Forge(tmp_path, skill_md=SKILL_MD.replace("`--workspace`", "`--org`"))
        placed = forge.export([True, True, True])
        assert placed["line"] == ERROR_DOC
        assert placed["dropped"] == [
            {"text": REVIEW, "reason": "not-stated", "missing": ["--workspace"]},
            {"text": WORKSPACE, "reason": "not-stated", "missing": ["--workspace"]},
        ]

    def test_an_unbacked_pitfall_keeps_its_one_cycle_carry(self, tmp_path):
        """The names check overrides only a backed judgment: an unbacked pitfall is carried once, as before."""
        forge = Forge(tmp_path, exported=True, skill_md=SKILL_MD.replace("`--workspace`", "`--org`"))
        placed = forge.export([False, True, False])
        assert placed["line"] == f"{ERROR_DOC}; [CARRIED] {REVIEW}; [CARRIED] {WORKSPACE}"
        assert placed["carried"] == [REVIEW, WORKSPACE] and placed["dropped"] == []

    @pytest.mark.parametrize("pitfall, skill_md", [
        pytest.param("v0.3.37's `QueryInfo.similarity_metric` field is removed",
                     "| `QueryInfo` | dataclass | v0.3.37's `similarity_metric` field is **removed**. |",
                     id="dotted-parts-oms-cocoindex"),
        pytest.param("`resolveConfig()` and `analyzeWithConfig()` are async: await each call",
                     "const config = await resolveConfig(cwd); await analyzeWithConfig(config)", id="call-parens"),
        pytest.param("React 19 / Next.js 16 peer deps are required.", "nothing about it", id="no-code-span"),
    ])
    def test_a_pitfall_whose_names_skill_md_holds_is_kept(self, tmp_path, pitfall, skill_md):
        """Every prior pitfall of the OMS and N06 packages on disk names only what its SKILL.md holds this way."""
        assert rms.missing_names(pitfall, skill_md) == []

    def test_without_the_new_options_resolve_answers_as_before(self, tmp_path):
        forge = Forge(tmp_path, skill_md=SKILL_MD.replace("`--workspace`", "`--org`"))
        forge.ledger([_gap(f"SKILL.md:{WORKSPACE_LINE}")])
        placed = forge.resolve([True, True, True])
        assert placed["line"] == f"{REVIEW}; {ERROR_DOC}; {WORKSPACE}"
        assert "warnings" not in placed and placed["dropped"] == []

    def test_a_skill_md_it_cannot_read_is_an_error(self, tmp_path):
        forge = Forge(tmp_path)
        forge.skill_md.unlink()
        placed = forge.resolve([True, True, True], [], "--skill-md", str(forge.skill_md), code=1)
        assert placed["status"] == "error" and "cannot read SKILL.md" in placed["error"]

    @pytest.mark.parametrize("option", ["--skill-md", "--test-report"])
    def test_prior_takes_neither_option(self, tmp_path, option):
        forge = Forge(tmp_path)
        proc = subprocess.run(
            [sys.executable, str(SCRIPT), "gotchas", "prior", str(forge.snippet), "--skills-folder",
             str(forge.skills), "--skill", "tessl-cli", option, str(forge.skill_md)],
            capture_output=True, text=True, encoding="utf-8", timeout=60)
        assert proc.returncode == 2 and f"gotchas prior takes no {option}" in proc.stderr


class TestTheExportReadsThem:
    def test_the_export_passes_the_current_skill_md_and_the_latest_test_report(self):
        rules = RULES.read_text(encoding="utf-8")
        assert ('--judgments "{export_stage_dir}/gotchas/{skill-name}.json" --skill-md '
                '"{resolved_skill_package}/SKILL.md" [--test-report "{test_report_path}"]') in rules
        load = (EXPORT / "load-skill.md").read_text(encoding="utf-8")
        four_b = load[load.index("### 4b."):load.index("Continue to §5 regardless")]
        assert 'Bind `{test_report_path}` ← its `path` when `status` is `"found"`, else null' in four_b
        assert "- **When `dropped` holds a pitfall of the reason `refuted` or `not-stated`**" in rules
        assert "`gotchas_dropped_refuted` and `gotchas_refutation_unread`" in rules

    def test_update_skill_passes_neither_option(self):
        """Update Skill rewrites SKILL.md first, so the report's line numbers name the lines it replaced."""
        write = (REPO / "skills" / "skf-update-skill" / "references" / "write.md").read_text(encoding="utf-8")
        [call] = re.findall(r"uv run \{rebuildManagedSectionsHelper\} gotchas resolve [^`]+", write)
        assert "--test-report" not in call and "--skill-md" not in call

    def test_the_refuting_kinds_are_ones_test_skill_writes(self):
        claims = (TEST_SKILL / "check-claims.py").read_text(encoding="utf-8")
        for title in rms.REFUTING_SHAPES:
            assert f'": "{title}",' in claims, title
        ledger = (TEST_SKILL / "gap-ledger.py").read_text(encoding="utf-8")
        for category in rms.REFUTING_CATEGORIES:
            assert f'    "{category}": (' in ledger, category
        assert f'SECTION_HEADING = "{rms.CLAIM_CHECKS_HEADING}"' in claims

    def test_citations_are_folded_as_the_claim_check_reads_them(self):
        coherence = (TEST_SKILL / "check-metadata-coherence.py").read_text(encoding="utf-8")
        assert f"CITATION_RE = re.compile(r\"{rms.CITATION_RE.pattern}\")" in coherence
