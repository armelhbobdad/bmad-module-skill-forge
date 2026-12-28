"""Unit tests for skills/skf-test-skill/scripts/check-claims.py.

The advisory claim checks (Claim Check, deterministic slice): the labeled set
in test/fixtures/claim-check-labeled-set.json pins what each detector reports on
short package excerpts the claim ledgers labeled, and the cases below pin each
rule, the report section, the envelope warnings and the CLI. Nothing here may
move a score, a verdict or an exit code: the last tests pin that the report
step keeps the checks out of the gap ledger.
"""

import importlib.util
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
TEST_SKILL = REPO / "skills" / "skf-test-skill"
SCRIPT = TEST_SKILL / "scripts" / "check-claims.py"
REPORT_STEP = TEST_SKILL / "references" / "report.md"
LABELED_SET = REPO / "test" / "fixtures" / "claim-check-labeled-set.json"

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
    ("https://github.com/o/r/blob/refs/heads/main/x.md", ("o/r", "main")),
    ("https://github.com/o/r/blob/refs/heads/release-1/x.md", ("o/r", "release-1")),
    ("https://github.com/o/r/blob/refs/tags/v1.0.0/x.md", None),
    ("https://github.com/o/r/blame/master/x.md", ("o/r", "master")),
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


@pytest.mark.parametrize(("cited", "recorded"), [("$state", "%24state"), ("%24state", "$state"), ("it's", "it%27s")])
def test_a_page_is_the_same_page_however_the_shell_characters_are_spelled(tmp_path, cited, recorded):
    """skf-detect-docs.py records `$state` as `%24state`, and a brief an older release wrote cites it raw."""
    base = "https://docs.example.dev/docs/"
    entry = {"url": base + recorded, "content_hash": "sha256:00", "recorded_at": "2026-12-16T00:00:00Z"}
    root = make_package(tmp_path / "p", {"name": "pkg", "version": "1.0.0", "doc_sources": [entry]},
                        {"SKILL.md": skill_md([f"- a [EXT:{base}{cited}]"])})
    assert findings_of(root) == []
    other = make_package(tmp_path / "q", {"name": "pkg", "version": "1.0.0", "doc_sources": [entry]},
                         {"SKILL.md": skill_md([f"- a [EXT:{base}{cited}2]"])})
    assert [f["rule"] for f in findings_of(other)] == ["unversioned docs page"]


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
    assert result["notRun"]["history-as-present"] == "its version main is not comparable"
    assert [f for f in result["findings"] if f["shape"] == "history-as-present"] == []
    assert "history stated as present (not run: its version main is not comparable)" in cc.render_section(result)


@pytest.mark.parametrize("version, flagged", [("2.1.0-rc.1", True), ("2.1", True), ("v2.1.0", True),
                                              ("2.0.0-rc.1", False)])
def test_a_prerelease_or_two_part_pin_is_compared(tmp_path, version, flagged):
    """2.0.0-rc.1 comes before 2.0.0, so the 2.0.0 note is no later note up to that pin."""
    root = history_package(tmp_path, [OLD_CLAIM], version=version)
    result = cc.run_checks(root)
    assert result["notRun"] == {}
    assert bool(result["counts"]["history-as-present"]) is flagged


def test_a_change_note_is_no_candidate(tmp_path):
    """Two correct change notes on different behaviors: the older one states a
    change, not current behavior, so it is never flagged."""
    notes = ("- From 0.110.0 `tessl review run` sends its score document to stdout instead of stderr "
             "[EXT:https://docs.example.dev/changelog.md]",
             "- From 0.129.0 `--json` failures send an error document to stdout instead of stderr "
             "[EXT:https://docs.example.dev/changelog.md]")
    root = history_package(tmp_path, ["Nothing here."], note_lines=notes, version="0.129.0")
    assert findings_of(root, "history-as-present") == []


def test_many_history_notes_stay_fast(tmp_path, monkeypatch):
    """Past MAX_HISTORY_ITEMS claims and as many notes, no further one is read to be compared with the others."""
    claims = [f"- Since 1.{i}.0 `cmd{i}` routes warnings and errors to stderr so stdout stays parseable "
              "[EXT:https://docs.example.dev/changelog.md]" for i in range(1500)]
    notes = [f"- From 2.0.{i} `cmd{i}` failures print a document on stdout instead of stderr "
             "[EXT:https://docs.example.dev/changelog.md]" for i in range(1500)]
    root = history_package(tmp_path, claims, note_lines=notes, version="2.1.0")
    compared, words = [], cc._content_words
    monkeypatch.setattr(cc, "_content_words", lambda text, *rest: compared.append(text) or words(text, *rest))
    result = cc.run_checks(root)
    assert len(compared) == 2 * cc.MAX_HISTORY_ITEMS == 1000
    assert any("past the 500 it compares" in s for s in result["skipped"])


def test_a_long_heading_is_read_in_linear_time(tmp_path):
    import time
    root = make_package(tmp_path / "p", {"name": "pkg", "version": "1.0.0"},
                        {"SKILL.md": skill_md(["## Notes" + " " * 30_000 + "x", "",
                                               "### Title ###", "", "text 0.9.0 [EXT:https://x.dev/changelog]"])})
    start = time.perf_counter()
    cc.run_checks(root)
    assert time.perf_counter() - start < 3
    assert cc._heading_text(cc.HEADING_RE.match("### Title ###")) == "Title"
    assert cc._heading_text(cc.HEADING_RE.match("## C#")) == "C#"
    assert cc._heading_text(cc.HEADING_RE.match("##")) == ""


# --------------------------------------------------------------------------
# Round 1: versioned URLs, docs-only pages, stack skills
# --------------------------------------------------------------------------


@pytest.mark.parametrize("url, docs_page", [
    ("https://unpkg.com/@vitest/spy@3.2.4/dist/index.d.ts", False),
    ("https://cdn.jsdelivr.net/npm/pkg@1.4.2/README.md", False),
    ("https://docs.site.io/v1/guide", False),
    ("https://docs.site.io/v1.x/guide", False),
    ("https://docs.site.io/1.x/guide", False),
    ("https://docs.python.org/3/library/json.html", False),
    ("https://docs.site.io/v2.0.0-rc.1/guide", False),
    ("https://web.archive.org/web/20240101000000/https://docs.site.io/guide", False),
    ("https://unpkg.com/pkg@latest/README.md", True),
    ("https://docs.site.io/guide", True),
    ("https://storybook.js.org/docs/api", True),
])
def test_is_docs_page(url, docs_page):
    assert cc._is_docs_page(url) is docs_page


def test_a_hashed_page_matches_its_citation_across_scheme_query_and_anchor(tmp_path):
    entry = {"url": "https://docs.site.io/guide", "content_hash": "sha256:0", "recorded_at": "2026-12-16T00:00:00Z"}
    body = ["- a [EXT:http://docs.site.io/guide]", "- b [EXT:https://DOCS.site.io/guide/?tab=1]",
            "- c [EXT:https://docs.site.io/guide#part]"]
    root = make_package(tmp_path / "p", {"name": "pkg", "version": "1.0.0", "doc_sources": [entry]},
                        {"SKILL.md": skill_md(body)})
    assert findings_of(root) == []


BRANCH_PAGE = "https://raw.githubusercontent.com/o/r/main/docs/guide.md"


@pytest.mark.parametrize("meta_extra, cited_as, flagged", [
    # a docs-only skill pins the pages it fetched by their hash and date, a branch included
    ({"scope_type": "docs-only"}, "EXT", []),
    ({"source_type": "docs-only"}, "EXT", []),
    ({}, "EXT", []),  # no source pinned and only [EXT:] citations: the citation census says docs-only
    # a code skill's docs can be read at its pin: a branch is flagged, hashed or not
    ({"source_ref": "v3.1.0"}, "EXT", ["moving branch in doc_sources", "moving branch in a citation"]),
    ({}, "SRC", ["moving branch in doc_sources", "moving branch in a citation"]),
])
def test_doc_sources_on_a_branch(tmp_path, meta_extra, cited_as, flagged):
    entry = {"url": BRANCH_PAGE, "content_hash": "sha256:0", "recorded_at": "2026-12-16T00:00:00Z"}
    body = [f"- guide [EXT:{BRANCH_PAGE}]"]
    if cited_as == "SRC":
        body.append("- `run()` [SRC:src/run.py:L3]")
    root = make_package(tmp_path / "p", {"name": "pkg", "version": "3.1.0", "doc_sources": [entry], **meta_extra},
                        {"SKILL.md": skill_md(body)})
    assert sorted(f["rule"] for f in findings_of(root)) == sorted(flagged)


def test_an_unhashed_branch_page_of_a_docs_only_skill_is_flagged(tmp_path):
    entry = {"url": BRANCH_PAGE, "content_hash": None, "recorded_at": "2026-12-16T00:00:00Z"}
    root = make_package(tmp_path / "p", {"name": "pkg", "version": "3.1.0", "scope_type": "docs-only",
                                         "doc_sources": [entry]},
                        {"SKILL.md": skill_md([f"- guide [EXT:{BRANCH_PAGE}]"])})
    assert sorted(f["rule"] for f in findings_of(root)) == ["moving branch in a citation", "moving branch in doc_sources"]


def test_a_stack_skill_runs_no_version_rule(tmp_path):
    body = ["- since 0.40.0 `--json` match output goes to stdout and progress lines go to stderr "
            "[EXT:https://github.com/ast-grep/ast-grep/releases] [from skill: ast-grep-cli]",
            "- from 0.129.0 `--json` match failures send progress to stdout instead of stderr "
            "[EXT:https://docs.tessl.io/changelog-cli.md] [from skill: tessl-cli]",
            "- page [EXT:https://github.com/o/r/blob/main/x.md]"]
    root = make_package(tmp_path / "p", {"name": "stack", "version": "1.0.0", "skill_type": "stack"},
                        {"SKILL.md": skill_md(body)})
    result = cc.run_checks(root)
    assert result["findings"] == []
    assert result["notRun"] == {"unpinned-doc-provenance": cc.STACK_NOT_RUN, "history-as-present": cc.STACK_NOT_RUN}
    assert "skill" not in cc._content_words(body[0])


# --------------------------------------------------------------------------
# Round 1: never raise on package content, keep the report's mode
# --------------------------------------------------------------------------


def test_a_symlinked_skill_md_is_a_one_line_not_run(tmp_path):
    real = make_package(tmp_path / "real", {"name": "pkg"}, {"SKILL.md": skill_md(["x"])})
    linked = tmp_path / "linked"
    linked.mkdir()
    (linked / "SKILL.md").symlink_to(real / "SKILL.md")
    proc = _run("--skill-dir", str(linked))
    assert proc.returncode == 2 and "Traceback" not in proc.stderr
    error = json.loads(proc.stdout)["error"]
    assert "symlink" in error and "\n" not in error


def test_a_failing_check_is_a_one_line_not_run(tmp_path, monkeypatch, capsys):
    root = make_package(tmp_path / "p", {"name": "pkg", "version": "1.0.0"}, {"SKILL.md": skill_md(["x"])})

    def boom(package):
        raise KeyError("SKILL.md")

    monkeypatch.setattr(cc, "provenance_findings", boom)
    assert cc.main(["--skill-dir", str(root)]) == 1
    out = json.loads(capsys.readouterr().out)
    assert out == {"error": "a claim check failed: KeyError: 'SKILL.md'", "code": "CHECK_FAILED"}


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX permission bits")
def test_writing_the_section_keeps_the_report_mode(tmp_path):
    report = tmp_path / "report.md"
    report.write_text("# T\n", encoding="utf-8")
    report.chmod(0o644)
    cc.write_section(report, "## Claim Checks (advisory)\n\nx\n")
    assert (report.stat().st_mode & 0o777) == 0o644
    report.chmod(0o640)
    cc.write_section(report, "## Claim Checks (advisory)\n\ny\n")
    assert (report.stat().st_mode & 0o777) == 0o640
    fresh = tmp_path / "fresh.json"
    cc._write_atomic(fresh, "[]\n")
    umask = os.umask(0)
    os.umask(umask)
    assert (fresh.stat().st_mode & 0o777) == 0o666 & ~umask


# --------------------------------------------------------------------------
# Report section, warnings, CLI
# --------------------------------------------------------------------------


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


def test_write_section_keeps_a_section_of_another_heading(tmp_path):
    report = tmp_path / "report.md"
    report.write_text("# T\n", encoding="utf-8")
    for text in ("first", "second"):
        cc.write_section(report, "## Claim Checks (advisory)\n\none\n")
        cc.write_section(report, f"## Claims Ledger (advisory)\n\n{text}\n", "## Claims Ledger (advisory)")
    assert report.read_text(encoding="utf-8") == (
        "# T\n\n## Claim Checks (advisory)\n\none\n\n## Claims Ledger (advisory)\n\nsecond\n")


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
    summary = json.loads(proc.stdout)
    result = json.loads(output.read_text(encoding="utf-8"))
    # stdout carries only what report.md §4c binds; the full result is in --output
    assert summary == {"advisory": True, "pin": "v1.0.0", "counts": result["counts"], "notRun": {},
                       "output": str(output)}
    assert result["advisory"] is True and result["counts"]["total"] == 3 and len(result["findings"]) == 3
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
    # The step ends where the judge of the claims begins, whose lock renewals may halt.
    step = _section(text, "**Run the claim checks (advisory).**", "**Judge the claims (advisory).**")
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


EMITTER = REPO / "skills" / "bmod-skf" / "scripts" / "skf-emit-result-envelope.py"
RESULT_CONTEXT = TEST_SKILL / "scripts" / "build-result-context.py"
GAP_LEDGER = TEST_SKILL / "scripts" / "gap-ledger.py"
RUN_ID = "20260601T120000Z-ab12cd34"
LEDGER_RECORD = [{"severity": "Low", "category": "broken-reference", "title": "a reference names a missing file",
                  "source": "references/api.md:4", "issue": "references/old.md is gone", "remediation": "Fix."}]


def _py(*args, stdin=None):
    return subprocess.run([sys.executable, *map(str, args)], input=stdin, capture_output=True, text=True,
                          encoding="utf-8", check=False)


def _finished_run(base: Path, package: Path | None) -> tuple[dict, dict, bytes, str]:
    """One Test Skill run's report step, from the gap counts to the emitted envelope,
    with report.md §4c's claim-check commands when `package` is given."""
    forge = base / "forge" / "demo" / "1.0.0"
    run_dir = base / "_bmad-output" / ".skf-run" / f"skf-test-skill-{RUN_ID}"
    forge.mkdir(parents=True)
    run_dir.mkdir(parents=True)
    report = forge / f"test-report-demo-{RUN_ID}.md"
    report.write_text("---\nworkflowType: 'test-skill'\nskillName: 'demo'\nrunId: '" + RUN_ID + "'\n"
                      "testMode: 'naive'\nhardGate: 'passed'\nanalysisConfidence: 'full'\ntestResult: 'pass'\n"
                      "score: '84%'\nthreshold: '80%'\nstepsCompleted: ['init']\n---\n# R\n\n## Gap Report\n\nx\n",
                      encoding="utf-8")
    ledger = forge / f"test-findings-{RUN_ID}.json"
    assert _py(GAP_LEDGER, "append", "--ledger", ledger, "--stage", "coverage-check",
               stdin=json.dumps(LEDGER_RECORD)).returncode == 0
    summary_before = _py(GAP_LEDGER, "summary", "--ledger", ledger).stdout
    ledger_before = ledger.read_bytes()
    (run_dir / "score.json").write_text(json.dumps({"result": "PASS", "totalScore": 84, "threshold": 80,
                                                    "activeCategories": ["exportCoverage"]}), encoding="utf-8")
    if package is not None:
        ran = _py(SCRIPT, "--skill-dir", package, "--report", report, "--warnings-file",
                  run_dir / "claim-check-warnings.json", "--output", run_dir / "claim-checks.json")
        assert ran.returncode == 0, ran.stdout
        assert _py(EMITTER, "record", "--run-dir", run_dir, "--warnings-file",
                   run_dir / "claim-check-warnings.json").returncode == 0
    # the claim checks touched neither the gap ledger nor its counts
    assert ledger.read_bytes() == ledger_before
    assert _py(GAP_LEDGER, "summary", "--ledger", ledger).stdout == summary_before
    built = _py(RESULT_CONTEXT, "--report", report, "--ledger", ledger, "--score", run_dir / "score.json",
                "--output", run_dir / "result-context.json")
    assert built.returncode == 0, built.stdout
    emitted = _py(EMITTER, "emit", "--workflow", "skf-test-skill", "--run-dir", run_dir, "--result-dir", forge,
                  "--target", "stdout", stdin=(run_dir / "result-context.json").read_text(encoding="utf-8"))
    assert emitted.returncode == 0, emitted.stderr
    line = next(x for x in emitted.stdout.splitlines() if x.startswith("SKF_TEST_RESULT_JSON: "))
    envelope = json.loads(line.split(": ", 1)[1])
    latest = json.loads((forge / "skf-test-skill-result-latest.json").read_text(encoding="utf-8"))
    return envelope, latest, ledger.read_bytes(), report.read_text(encoding="utf-8")


def test_claim_check_findings_move_nothing_in_a_finished_run(tmp_path):
    """The advisory guarantee, end to end: the same run with and without claim-check
    findings emits the same status, verdict, score, threshold, exit code and route,
    writes the same gap ledger and the same result-file summary; only `warnings`
    differs, and the report gains its advisory section after the Gap Report."""
    package = _three_findings(tmp_path / "pkg")
    plain_env, plain_latest, plain_ledger, plain_report = _finished_run(tmp_path / "plain", None)
    claim_env, claim_latest, claim_ledger, claim_report = _finished_run(tmp_path / "claims", package)

    # `cost` carries the wall time since the run started, which moves between the two emits.
    volatile = {"warnings", "report_path", "result_path", "cost"}
    assert {k: v for k, v in claim_env.items() if k not in volatile} == \
        {k: v for k, v in plain_env.items() if k not in volatile}
    assert (claim_env["status"], claim_env["verdict"], claim_env["exit_code"], claim_env["score"]) == \
        ("success", "PASS", 0, 84)
    assert "warnings" not in plain_env
    assert len(claim_env["warnings"]) == 3 and all(w.startswith("claim-check: ") for w in claim_env["warnings"])
    assert claim_latest["summary"] == plain_latest["summary"]
    assert json.loads(claim_ledger) == json.loads(plain_ledger)
    assert claim_report.index("## Gap Report") < claim_report.index("## Claim Checks (advisory)")
    assert "## Claim Checks (advisory)" not in plain_report
