"""Unit tests for skills/skf-test-skill/scripts/check-claims.py.

The advisory claim checks (Claim Check, deterministic slice): the labeled set
in fixtures/claim-check-labeled-set.json pins what each detector reports on
short package excerpts the claim ledgers labeled, and the cases below pin each
rule, the report section, the envelope warnings and the CLI. Nothing here may
move a score, a verdict or an exit code: the last tests pin that the report
step keeps the checks out of the gap ledger.
"""

import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
TEST_SKILL = REPO / "skills" / "skf-test-skill"
SCRIPT = TEST_SKILL / "scripts" / "check-claims.py"
REPORT_STEP = TEST_SKILL / "references" / "report.md"
LABELED_SET = Path(__file__).resolve().parent / "fixtures" / "claim-check-labeled-set.json"

spec = importlib.util.spec_from_file_location("check_claims", SCRIPT)
cc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cc)

ROWS = json.loads(LABELED_SET.read_text(encoding="utf-8"))["rows"]


def make_package(root: Path, metadata: dict | None, files: dict, qmd_citations: int = 0) -> Path:
    """Write a minimal skill package: metadata.json, each file (a list of
    lines) and, when asked, a references file of synthesized [QMD:] notes."""
    root.mkdir(parents=True, exist_ok=True)
    if metadata is not None:
        (root / "metadata.json").write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
    for rel, lines in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    if qmd_citations:
        notes = [f"- annotation {i} [QMD:pkg-temporal:changelog.md]" for i in range(qmd_citations)]
        (root / "references").mkdir(exist_ok=True)
        (root / "references" / "annotations.md").write_text("# Notes\n\n" + "\n".join(notes) + "\n", encoding="utf-8")
    return root


def skill_md(body, description="A skill.", name="pkg"):
    return ["---", f"name: {name}", f"description: {description}", "---", "", "# Pkg", ""] + list(body)


def findings_of(root: Path, shape: str | None = None) -> list[dict]:
    found = cc.run_checks(root)["findings"]
    return [f for f in found if shape is None or f["shape"] == shape]


def _line_of(root: Path, rel: str, needle: str) -> int:
    lines = (root / rel).read_text(encoding="utf-8").splitlines()
    hits = [i for i, line in enumerate(lines, 1) if needle in line]
    assert len(hits) == 1, (rel, needle, hits)
    return hits[0]


# --------------------------------------------------------------------------
# The labeled set
# --------------------------------------------------------------------------


@pytest.mark.parametrize("row", ROWS, ids=[row["id"] for row in ROWS])
def test_labeled_set_row(tmp_path, row):
    pkg = row["package"]
    root = make_package(tmp_path / "pkg", pkg["metadata"], pkg["files"], pkg.get("qmd_citations", 0))
    got = {(f["shape"], f["rule"], f["file"], f["line"]) for f in findings_of(root)}
    want = {(e["shape"], e["rule"], e["file"], _line_of(root, e["file"], e["contains"])) for e in row["expect"]}
    assert got == want


def test_labeled_set_flags_no_confirmed_row():
    """Precision on the labeled set: a row the ledger confirmed is never flagged,
    and every flag carries the shape the ledger gave its row."""
    for row in ROWS:
        for expected in row["expect"]:
            assert row["label"]["verdict"] not in ("confirmed",), row["id"]
            assert expected["shape"] == row["label"]["shape"], row["id"]
    shapes = {row["label"]["shape"] for row in ROWS} - {"none"}
    assert shapes == set(cc.SHAPES)
    assert any(row["label"]["verdict"] == "confirmed" for row in ROWS)


def test_labeled_set_holds_no_em_dash_or_local_path():
    text = LABELED_SET.read_text(encoding="utf-8")
    assert "\u2014" not in text
    assert "/home/" not in text and "/tmp/" not in text


# --------------------------------------------------------------------------
# Doc provenance not pinned
# --------------------------------------------------------------------------


@pytest.mark.parametrize("url, expected", [
    ("https://raw.githubusercontent.com/cli/cli/trunk/docs/README.md", ("cli/cli", "trunk")),
    ("https://raw.githubusercontent.com/tobi/qmd/main/docs/SYNTAX.md", ("tobi/qmd", "main")),
    ("https://raw.githubusercontent.com/o/r/HEAD/README.md", ("o/r", "HEAD")),
    ("https://raw.githubusercontent.com/o/r/refs/heads/release-1/README.md", ("o/r", "release-1")),
    ("https://raw.githubusercontent.com/o/r/refs/tags/v1.0.0/README.md", None),
    ("https://raw.githubusercontent.com/tobi/qmd/v2.9.0/README.md", None),
    ("https://raw.githubusercontent.com/o/r/a30839cf1583b720b0785d51b3b8b73a7cedacf1/README.md", None),
    ("https://github.com/thedaviddias/skill-check/blob/main/docs/x.md", ("thedaviddias/skill-check", "main")),
    ("https://github.com/o/r/tree/master/docs", ("o/r", "master")),
    ("https://github.com/o/r/blob/v1.2.0/docs/x.md", None),
    ("https://github.com/o/r/issues/12", None),
    ("https://gitlab.com/g/sub/r/-/blob/develop/README.md", ("g/sub/r", "develop")),
    ("https://gitlab.com/g/r/-/raw/1.4.0/README.md", None),
    ("https://bitbucket.org/o/r/src/master/README.md", ("o/r", "master")),
    ("https://codeberg.org/o/r/src/branch/main/README.md", ("o/r", "main")),
    ("https://docs.tessl.io/reference/cli-commands.md", None),
    ("not a url", None),
])
def test_moving_ref(url, expected):
    assert cc.moving_ref(url) == expected


def test_a_docs_page_doc_sources_records_with_hash_and_date_is_pinned(tmp_path):
    url = "https://docs.example.dev/reference/cli.md"
    entry = {"url": url, "content_hash": "sha256:00", "recorded_at": "2026-12-16T00:00:00Z"}
    body = [f"- `tool run` runs it [EXT:{url}]", f"- `tool stop` stops it [EXT:{url}#stop]"]
    pinned = make_package(tmp_path / "a", {"name": "pkg", "version": "1.0.0", "doc_sources": [entry]},
                          {"SKILL.md": skill_md(body)})
    assert findings_of(pinned) == []
    unhashed = make_package(tmp_path / "b", {"name": "pkg", "version": "1.0.0",
                                             "doc_sources": [{**entry, "content_hash": None}]},
                            {"SKILL.md": skill_md(body)})
    found = findings_of(unhashed)
    assert [(f["rule"], f["line"]) for f in found] == [("unversioned docs page", 8)]
    assert "(2 citations)" in found[0]["reason"]  # an anchor on the same page is the same page


def test_a_versioned_docs_url_and_a_repo_url_at_a_tag_are_pinned(tmp_path):
    body = ["- a [EXT:https://docs.python.org/3.11/library/json.html]",
            "- b [EXT:https://github.com/o/r/blob/v1.0.0/README.md]",
            "- c [EXT:https://pypi.org/project/pkg/1.0.0/]",
            "- d [EXT:docs/local.md]"]
    root = make_package(tmp_path / "p", {"name": "pkg", "version": "1.0.0"}, {"SKILL.md": skill_md(body)})
    assert findings_of(root) == []


def test_a_moving_citation_is_one_finding_per_url_with_its_count(tmp_path):
    url = "https://github.com/o/r/blob/main/docs/x.md"
    body = [f"- a [EXT:{url}]", f"- b [EXT:{url}]", "", "```text", f"[EXT:{url}]", "```"]
    root = make_package(tmp_path / "p", {"name": "pkg", "version": "1.0.0", "source_ref": "v1.0.0"},
                        {"SKILL.md": skill_md(body)})
    found = findings_of(root, "unpinned-doc-provenance")
    assert len(found) == 1
    assert found[0]["rule"] == "moving branch in a citation" and found[0]["line"] == 8
    assert "(2 citations)" in found[0]["reason"] and "`main`" in found[0]["reason"] and "v1.0.0" in found[0]["reason"]


def test_moving_doc_sources_group_by_repository_and_branch(tmp_path):
    sources = [{"url": f"https://raw.githubusercontent.com/cli/cli/trunk/docs/{n}.md", "content_hash": "sha256:0",
                "recorded_at": "2026-12-12T00:00:00Z"} for n in ("a", "b", "c")]
    sources.append({"url": "https://raw.githubusercontent.com/cli/cli/v2.107.0/README.md", "content_hash": "sha256:0",
                    "recorded_at": "2026-12-12T00:00:00Z"})
    root = make_package(tmp_path / "p", {"name": "gh-cli", "version": "2.107.0", "source_ref": "v2.107.0",
                                         "doc_sources": sources}, {"SKILL.md": skill_md(["x"])})
    found = findings_of(root)
    assert len(found) == 1 and found[0]["file"] == "metadata.json"
    assert "(and 2 more of its entries)" in found[0]["reason"]
    assert found[0]["line"] == _line_of(root, "metadata.json", "trunk/docs/a.md")


def test_no_pin_no_provenance_rules(tmp_path):
    root = make_package(tmp_path / "p", {"name": "pkg"},
                        {"SKILL.md": skill_md(["- a [EXT:https://github.com/o/r/blob/main/x.md]"])})
    result = cc.run_checks(root)
    assert result["findings"] == [] and result["checked"]["unpinned-doc-provenance"] == []
    assert "not run: the package pins no version" in cc.render_section(result)


@pytest.mark.parametrize("meta, label", [
    ({"source_ref": "v1.2.0", "source_commit": "a" * 40, "version": "1.2.0"}, "v1.2.0"),
    ({"source_ref": "HEAD", "source_commit": "51d5a23f025c73c02032a98748dc06942548c5e1", "version": "0.1.0"},
     "51d5a23f025c"),
    ({"source_ref": "83021e2be457a9b6679148719c1f6074f0ad975e", "version": "0.1.0"}, "83021e2be457"),
    ({"version": "0.129.0"}, "0.129.0"),
    ({}, None),
])
def test_pin_label(meta, label):
    assert cc._pin_label(meta) == label


# --------------------------------------------------------------------------
# History stated as present
# --------------------------------------------------------------------------

LATER_NOTE = ("- `--json` failures: from 2.0.0 they print an `{\"error\": ...}` document on stdout, where older CLIs "
              "reported them on stderr [EXT:https://docs.example.dev/changelog.md]")
OLD_CLAIM = ("Since 1.4.0 every `--json` command writes one document to stdout and routes warnings and errors to "
             "stderr, so stdout stays parseable [EXT:https://docs.example.dev/changelog.md]")


def history_package(tmp_path, claim_lines, note_lines=(LATER_NOTE,), version="2.1.0", heading="## Streams"):
    meta = {"name": "tool-cli", "version": version, "scope_type": "docs-only",
            "doc_sources": [{"url": "https://docs.example.dev/changelog.md", "content_hash": "sha256:0",
                             "recorded_at": "2026-12-16T00:00:00Z"}]}
    files = {"SKILL.md": skill_md(["## Gotchas", "", *note_lines]),
             "references/json.md": ["# JSON", "", heading, "", *claim_lines]}
    return make_package(tmp_path / "p", meta, files)


def test_an_old_note_a_later_note_contradicts_is_flagged(tmp_path):
    root = history_package(tmp_path, [OLD_CLAIM])
    found = findings_of(root, "history-as-present")
    assert len(found) == 1
    assert found[0]["file"] == "references/json.md" and found[0]["line"] == 5
    assert "1.4.0" in found[0]["reason"] and "2.0.0 note at SKILL.md:10" in found[0]["reason"]
    assert "the skill pins 2.1.0" in found[0]["reason"]


@pytest.mark.parametrize("claim_lines, heading, why", [
    ([OLD_CLAIM.replace("Since 1.4.0", "Since 2.0.0")], "## Streams", "the note is not later than the claim"),
    ([OLD_CLAIM.replace("[EXT:https://docs.example.dev/changelog.md]", "[EXT:https://docs.example.dev/cli.md]")],
     "## Streams", "not cited to a changelog"),
    ([OLD_CLAIM], "## History", "under a history heading"),
    (["- 1.4.0: every `--json` command routes warnings and errors to stderr [EXT:https://docs.example.dev/changelog.md]"],
     "## Streams", "a dated entry"),
    (["- T2-past: since 1.4.0 every `--json` command routes warnings and errors to stderr, so stdout stays parseable "
      "[QMD:tool-temporal:changelog.md]"], "## Streams", "a T2-past note"),
    (["Until 1.4.0 every `--json` command routed warnings and errors to stderr, so stdout stayed parseable "
      "[EXT:https://docs.example.dev/changelog.md]"], "## Streams", "past tense"),
    ([OLD_CLAIM + " " + LATER_NOTE.lstrip("- ")], "## Streams", "the correction is in the same paragraph"),
    (["Since 1.4.0 large `--json` output piped to another program is cut short no more "
      "[EXT:https://docs.example.dev/changelog.md]"], "## Streams", "no shared subject with the later note"),
])
def test_history_rule_leaves_alone(tmp_path, claim_lines, heading, why):
    root = history_package(tmp_path, claim_lines, heading=heading)
    assert findings_of(root, "history-as-present") == [], why


def test_no_later_note_no_finding(tmp_path):
    root = history_package(tmp_path, [OLD_CLAIM], note_lines=("- `--json` prints one document.",))
    assert findings_of(root, "history-as-present") == []


def test_a_version_newer_than_the_pin_is_no_later_note(tmp_path):
    root = history_package(tmp_path, [OLD_CLAIM], version="1.9.0")
    assert findings_of(root, "history-as-present") == []


def test_no_semver_pin_no_history_rule(tmp_path):
    root = history_package(tmp_path, [OLD_CLAIM], version="main")
    result = cc.run_checks(root)
    assert result["checked"]["history-as-present"] == []
    assert [f for f in result["findings"] if f["shape"] == "history-as-present"] == []


# --------------------------------------------------------------------------
# Report section, warnings, CLI
# --------------------------------------------------------------------------


def _three_findings(tmp_path):
    url = "https://github.com/o/r/blob/main/docs/x.md"
    meta = {"name": "pkg", "version": "1.0.0", "source_ref": "v1.0.0",
            "confidence_distribution": {"t1": 79, "t1_low": 0, "t2": 0, "t3": 0}}
    body = ["- 80 exports, all T1 (ast-grep)", f"- a | b [EXT:{url}]"]
    return make_package(tmp_path / "p", meta, {"SKILL.md": skill_md(body)})


def test_render_section_lists_each_finding_and_says_it_is_advice(tmp_path):
    result = cc.run_checks(_three_findings(tmp_path))
    section = cc.render_section(result)
    assert section.startswith("## Claim Checks (advisory)\n")
    assert "no finding here changes the score, the verdict, the hard gate or the exit code" in section
    assert "| # | Where | Shape | Finding |" in section
    rows = [line for line in section.splitlines() if re.match(r"\| \d+ \|", line)]
    assert len(rows) == result["counts"]["total"] == 3
    assert "package disagrees with itself 2" in section and "doc provenance not pinned 1" in section


def test_a_pipe_in_a_finding_cannot_break_the_table():
    finding = {"shape": "self-disagreement", "file": "a|b.md", "line": 3, "reason": "x | y"}
    result = {"checked": {s: ["x"] for s in cc.SHAPES}, "counts": {"self-disagreement": 1, "total": 1},
              "findings": [finding]}
    row = [line for line in cc.render_section(result).splitlines() if line.startswith("| 1 |")][0]
    assert row.count("|") - row.count("\\|") == 5


def test_render_section_with_no_findings():
    result = {"checked": {s: ["x"] for s in cc.SHAPES}, "counts": {s: 0 for s in cc.SHAPES}, "findings": []}
    assert "No claim-check findings." in cc.render_section(result)


def test_write_section_appends_then_replaces(tmp_path):
    report = tmp_path / "report.md"
    report.write_text("# Test Report: pkg\n\n## Gap Report\n\nNo gaps.\n", encoding="utf-8")
    cc.write_section(report, "## Claim Checks (advisory)\n\nfirst\n")
    cc.write_section(report, "## Claim Checks (advisory)\n\nsecond\n")
    text = report.read_text(encoding="utf-8")
    assert text.count("## Claim Checks (advisory)") == 1
    assert "second" in text and "first" not in text
    assert text.startswith("# Test Report: pkg\n\n## Gap Report\n\nNo gaps.\n\n## Claim Checks (advisory)")
    # A section between two others keeps the one after it.
    report.write_text("# T\n\n## Claim Checks (advisory)\n\nold\n\n## Later\n\nkeep\n", encoding="utf-8")
    cc.write_section(report, "## Claim Checks (advisory)\n\nnew\n")
    assert report.read_text(encoding="utf-8") == "# T\n\n## Claim Checks (advisory)\n\nnew\n\n## Later\n\nkeep\n"


def test_warnings_one_per_finding_capped():
    findings = [{"shape": "unpinned-doc-provenance", "file": "SKILL.md", "line": i, "reason": "r  x"}
                for i in range(cc.MAX_WARNINGS + 3)]
    warnings = cc.warnings_for({"findings": findings})
    assert len(warnings) == cc.MAX_WARNINGS + 1
    assert warnings[0] == "claim-check: unpinned-doc-provenance at SKILL.md:0: r x"
    assert warnings[-1].startswith("claim-check: 3 more findings")
    assert all(w.startswith("claim-check: ") for w in warnings)
    assert cc.warnings_for({"findings": []}) == []


def _run(*args):
    return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True, check=False)


def test_cli_writes_the_section_the_warnings_and_the_result(tmp_path):
    root = _three_findings(tmp_path)
    report = tmp_path / "report.md"
    report.write_text("# Test Report: pkg\n\n## Gap Report\n\nNo gaps.\n", encoding="utf-8")
    warnings, output = tmp_path / "w.json", tmp_path / "out.json"
    proc = _run("--skill-dir", str(root), "--report", str(report), "--warnings-file", str(warnings),
                "--output", str(output))
    assert proc.returncode == 0, proc.stderr
    result = json.loads(proc.stdout)
    assert result["advisory"] is True and result["counts"]["total"] == 3
    assert json.loads(output.read_text(encoding="utf-8")) == result
    assert len(json.loads(warnings.read_text(encoding="utf-8"))) == 3
    assert "## Claim Checks (advisory)" in report.read_text(encoding="utf-8")


def test_cli_exit_codes(tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    proc = _run("--skill-dir", str(empty))
    assert proc.returncode == 2 and json.loads(proc.stdout)["code"] == "INVALID_INPUT"
    assert _run().returncode == 2  # --skill-dir is required
    root = make_package(tmp_path / "p", {"name": "pkg", "version": "1.0.0"}, {"SKILL.md": skill_md(["x"])})
    proc = _run("--skill-dir", str(root), "--report", str(tmp_path / "missing" / "report.md"))
    assert proc.returncode == 1 and json.loads(proc.stdout)["code"] == "WRITE_FAILED"


def test_a_package_with_no_metadata_still_runs(tmp_path):
    root = make_package(tmp_path / "p", None, {"SKILL.md": skill_md(["- 3 fields:", "", "- a", "- b"])})
    result = cc.run_checks(root)
    assert result["counts"]["self-disagreement"] == 1
    assert result["checked"]["unpinned-doc-provenance"] == []


def test_an_oversized_file_is_left_out_and_named(tmp_path, monkeypatch):
    root = make_package(tmp_path / "p", {"name": "pkg", "version": "1.0.0"},
                        {"SKILL.md": skill_md(["x"]), "references/big.md": ["y" * 200]})
    monkeypatch.setattr(cc.coherence(), "MAX_FILE_BYTES", 100)
    result = cc.run_checks(root)
    assert result["skipped"] == ["references/big.md"]


# --------------------------------------------------------------------------
# Advisory only: the report step keeps the checks out of every verdict input
# --------------------------------------------------------------------------


def _section(text: str, start: str, end: str) -> str:
    return text[text.index(start):text.index(end)]


def test_the_report_step_runs_the_checks_after_the_gap_counts_and_outside_the_ledger():
    text = REPORT_STEP.read_text(encoding="utf-8")
    front = text.split("\n---\n", 1)[0]
    assert "claimCheckScript: 'scripts/check-claims.py'" in front
    step = _section(text, "**Run the claim checks (advisory).**", "**Enforce step completeness.**")
    assert text.index('summary --ledger "{ledgerFile}"') < text.index("**Run the claim checks (advisory).**")
    assert ('uv run {claimCheckScript} --skill-dir "{skillDir}" --report "{outputFile}" '
            '--warnings-file "{run_dir}/claim-check-warnings.json" --output "{run_dir}/claim-checks.json"') in step
    assert 'record --run-dir "{run_dir}" --warnings-file "{run_dir}/claim-check-warnings.json"' in step
    assert "nothing they find is a gap" in step
    assert "they change no score, verdict, hard gate, frontmatter field or exit code" in step
    assert "never halts the run" in step
    assert "{ledgerFile}" not in step and "gap-ledger" not in step and "HALT" not in step
    # The script itself takes no ledger and no score: it cannot write either.
    flags = set(re.findall(r'add_argument\(\s*"(--[a-z-]+)"', SCRIPT.read_text(encoding="utf-8")))
    assert flags == {"--skill-dir", "--report", "--warnings-file", "--output"}


def test_the_claim_check_heading_is_not_a_checked_report_heading():
    headings = (TEST_SKILL / "assets" / "report-headings.txt").read_text(encoding="utf-8").splitlines()
    assert cc.SECTION_HEADING not in headings
    assert "<!-- Populated by" not in cc.render_section({"checked": {}, "counts": {}, "findings": []})


def test_the_warnings_file_reaches_the_envelope_through_the_emitter(tmp_path):
    """report.md §4c records the warnings file with the shared emitter: each
    finding becomes one `claim-check` warning of the envelope, and nothing else
    in the envelope moves."""
    emitter = REPO / "skills" / "bmod-skf" / "scripts" / "skf-emit-result-envelope.py"
    root = _three_findings(tmp_path)
    run_dir = tmp_path / "_bmad-output" / ".skf-run" / "skf-test-skill-20260101T000000Z-abcdef12"
    run_dir.mkdir(parents=True)
    warnings = run_dir / "claim-check-warnings.json"
    assert _run("--skill-dir", str(root), "--warnings-file", str(warnings)).returncode == 0
    proc = subprocess.run([sys.executable, str(emitter), "record", "--run-dir", str(run_dir),
                           "--warnings-file", str(warnings)], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr
    halt = subprocess.run([sys.executable, str(emitter), "emit-halt", "--workflow", "skf-test-skill", "--run-dir",
                           str(run_dir), "--target", "stderr"],
                          input=json.dumps({"phase": "test:record", "reason": "r", "halt_reason": "helper-failed",
                                            "skill_name": "demo"}),
                          capture_output=True, text=True, encoding="utf-8", check=False)
    assert halt.returncode == 0, halt.stderr
    envelope = json.loads(halt.stderr.strip().split(": ", 1)[1])
    assert envelope["warnings"] == json.loads(warnings.read_text(encoding="utf-8"))
    assert len(envelope["warnings"]) == 3 and all(w.startswith("claim-check: ") for w in envelope["warnings"])
