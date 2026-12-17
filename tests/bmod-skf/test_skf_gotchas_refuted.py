"""Export drops a gotcha the latest test report shows wrong, or one SKILL.md no longer names.

The N06 re-baseline (14.0.2) exported tessl-cli with "`--workspace` is required whenever `--json` is set" on the
snippet's `|gotchas:` line, a claim its own review refuted, because SKILL.md:35 still stated it and the model judged
the prior pitfall backed. `gotchas resolve --test-report` now reads the latest test report's gap ledger and Claim
Checks table and drops, before any slot is given, each pitfall a refuting finding cites; `--skill-md` drops a backed
prior pitfall naming what SKILL.md no longer holds. Neither is left to the model's judgment.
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
REPORT_NAME = f"test-report-tessl-cli-{RUN_ID}.md"


def _put(path: Path, text: str | bytes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text if isinstance(text, bytes) else text.encode("utf-8"))
    return path


class Forge:
    """A tessl-cli package with its prior snippet, an export manifest and a forge-data folder for its report."""

    def __init__(self, root: Path, *, exported: bool = False, line: str | None = None, skill_md: str = SKILL_MD):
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
        self.root = root

    def report(self, claim_rows: list[tuple[str, str, str]] = (), *, run_id_in_frontmatter: bool = True) -> Path:
        lines = ["---", f"runId: {RUN_ID}" if run_id_in_frontmatter else "skillName: tessl-cli", "---", "",
                 "# Test Report: tessl-cli", "", "## Gap Report", "", "No gaps.", ""]
        if claim_rows:
            lines += ["## Claim Checks (advisory)", "", "| # | Where | Shape | Finding |", "|---|---|---|---|"]
            lines += [f"| {n} | `{where}` | {shape} | {finding} |" for n, (where, shape, finding)
                      in enumerate(claim_rows, start=1)]
            lines += ["", "## After", "", "| 9 | `SKILL.md:9` | package disagrees with itself | out of the section |"]
        return _put(self.forge / REPORT_NAME, "\n".join(lines) + "\n")

    def ledger(self, records: list[dict]) -> Path:
        full = [{"id": f"GAP-{n:03d}", "group": "Coherence", "remediation": "fix it", "stage": "coherence-check",
                 **record} for n, record in enumerate(records, start=1)]
        return _put(self.forge / f"test-findings-{RUN_ID}.json",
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
    def test_the_n06_tessl_cli_pitfall_a_gap_cites_is_dropped_before_any_slot(self, tmp_path):
        """The re-baseline case: SKILL.md still states the pitfall and the model judged it backed, yet the gap at its
        line refutes it, so the line keeps the other two and says why it dropped the third."""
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
        assert "| 9 | `SKILL.md:9` | package disagrees with itself |" in report.read_text(encoding="utf-8")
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
