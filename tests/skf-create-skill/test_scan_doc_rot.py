#!/usr/bin/env python3
"""Unit tests for skills/skf-create-skill/scripts/scan-doc-rot.py (step-doc-rot.md §2).

Covers the case-insensitive substring scan against the 13-row keyword table,
the per-(line, pattern) candidate record shape (`candidate_category`, never a
verdict), the export mentions --provenance adds from the changelog, release
and pull request feeders with the release and section headings above each
line, the `## Migration & Deprecation Warnings` and frontmatter positional
exclusions, duplicate collapse and the candidate cap the feeders share
(keyword hits and change sections first, the compiled SKILL.md's own lines
last), missing/empty-feeder skipping, and the subprocess CLI (exit codes +
JSON-on-stdout).
"""

from __future__ import annotations

import importlib.util
import itertools
import json
import random
import re
import subprocess
import sys
import time
from pathlib import Path

import pytest

SCRIPT_PATH = (
    Path(__file__).resolve().parents[2]
    / "skills"
    / "skf-create-skill"
    / "scripts"
    / "scan-doc-rot.py"
)

spec = importlib.util.spec_from_file_location("scan_doc_rot", SCRIPT_PATH)
mod = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(mod)

scan_text = mod.scan_text
migration_section_range = mod.migration_section_range
apply_migration_exclusion = mod.apply_migration_exclusion
frontmatter_range = mod.frontmatter_range
apply_frontmatter_exclusion = mod.apply_frontmatter_exclusion
collapse_duplicates = mod.collapse_duplicates
apply_cap = mod.apply_cap
scan_files = mod.scan_files
PATTERN_TABLE = mod.PATTERN_TABLE
DEFAULT_MAX_CANDIDATES = mod.DEFAULT_MAX_CANDIDATES


# --------------------------------------------------------------------------
# Pattern table contract
# --------------------------------------------------------------------------


def test_pattern_table_has_13_rows():
    assert len(PATTERN_TABLE) == 13


def test_step_doc_does_not_restate_the_pattern_table():
    """The keyword table lives only in the script: step-doc-rot.md §2 judges the
    candidates the script returns and never needs the rows, so it keeps no copy
    to hold in lockstep."""
    step = (SCRIPT_PATH.parent.parent / "references" / "step-doc-rot.md").read_text(
        encoding="utf-8"
    )
    assert "| Pattern |" not in step
    assert "PATTERN_TABLE" not in step


# --------------------------------------------------------------------------
# scan_text — case-insensitive substring, per-(line, pattern) records
# --------------------------------------------------------------------------


def test_case_insensitive_match():
    matches = scan_text("This API was DEPRECATED last year.", "f.md")
    patterns = {m["pattern"] for m in matches}
    assert "deprecated" in patterns


def test_records_full_field_shape():
    matches = scan_text("foo removed in v2", "f.md")
    m = next(x for x in matches if x["pattern"] == "removed in")
    assert m == {
        "source": "f.md",
        "pattern": "removed in",
        "candidate_category": "Removal",
        "context_line": "foo removed in v2",
        "line_number": 1,
        "exports": [],
        "release": None,
        "section": None,
        "_sections": [],
    }


def test_scan_files_drops_the_headings_kept_for_the_cap(tmp_path):
    """`_sections` serves the cap only: the printed candidates keep their documented fields."""
    feeder = tmp_path / "changelog.md"
    feeder.write_text("## [2.5.0]\n\n### Deprecated\n\n#### Client\n\n- Client.connect is deprecated.\n",
                      encoding="utf-8")
    out = scan_files([str(feeder)], None, version="3.2.1", max_candidates=1)
    assert out["matches"] and all("_sections" not in m for m in out["matches"])


def test_sections_list_every_heading_above_a_line_under_its_release():
    text = ("## [2.5.0]\n\n### Deprecated\n\n#### Client\n\n- `Client.connect` now warns.\n\n"
            "### Added\n\n- `Client.open` was added.\n")
    found = {m["line_number"]: m for m in scan_text(text, "changelog.md", frozenset({"Client.connect", "Client.open"}),
                                                    True)}
    assert (found[7]["section"], found[7]["_sections"]) == ("#### Client", ["### Deprecated", "#### Client"])
    assert (found[11]["section"], found[11]["_sections"]) == ("### Added", ["### Added"])


@pytest.mark.parametrize("source, text, line_number", [
    ("changelog.md", "## [1.0.0]\n\n### Deprecated\n\n- `y` warns.\n\n## [0.9.0]\n\n- `x` no longer hangs.\n", 9),
    ("changelog.md", "## [1.0.0]\n\n### Deprecated\n\n- `y` warns.\n\n## [0.9.0]\n\n#### Notes\n\n- `x` no longer hangs.\n",
     11),
    ("releases.md", "## v1.0.0\n\n## Deprecations\n\n- `y` goes.\n\n## v0.9.0\n\n- `x` no longer hangs.\n", 9),
])
def test_a_release_heading_ends_the_headings_that_keep_a_line_in_force(source, text, line_number):
    """R2-F5: 1.0.0's `### Deprecated` (or `## Deprecations`) keeps no line
    of the older 0.9.0 release below it in force."""
    found = {m["line_number"]: m for m in scan_text(text, source, frozenset({"x", "y"}), True)}
    old = found[line_number]
    assert old["release"] in ("## [0.9.0]", "## v0.9.0")
    assert not any("eprecat" in heading for heading in old["_sections"])
    assert mod.ranked_down(old, mod.series_start("1.2.0")) is True
    assert mod.ranked_down(found[5], mod.series_start("2.0.0")) is False


# --------------------------------------------------------------------------
# --provenance: the export mentions of the project's own announcements
# --------------------------------------------------------------------------

# #582's Keep a Changelog sample: only `### Deprecated` holds a keyword.
KEEP_A_CHANGELOG = (
    "# Changelog\n\n## [Unreleased]\n\n## [2.3.0] - 2024-05-01\n\n"
    "### Deprecated\n- `parse_legacy` is deprecated; use `parse`.\n\n"
    "### Removed\n- `Client.close_all`, use `Client.close` per client.\n\n"
    "### Changed\n- Renamed `load` to `read`.\n- Dropped support for Python 3.8.\n"
)
SAMPLE_EXPORTS = frozenset({"parse_legacy", "parse", "Client.close_all", "Client.close", "load", "read"})


def _lines(matches):
    return [(m["line_number"], m["pattern"], m["section"]) for m in matches]


def test_a_change_bullet_naming_an_export_is_a_candidate():
    matches = scan_text(KEEP_A_CHANGELOG, "changelog.md", SAMPLE_EXPORTS, True)
    assert _lines(matches) == [
        (7, "deprecated", None),  # the heading line itself
        (8, "deprecated", "### Deprecated"),
        (11, None, "### Removed"),
        (14, None, "### Changed"),
    ]
    assert {m["release"] for m in matches} == {"## [2.3.0] - 2024-05-01"}
    by_line = {m["line_number"]: m for m in matches}
    assert by_line[8]["exports"] == ["parse", "parse_legacy"]
    assert by_line[11]["exports"] == ["Client.close", "Client.close_all"]
    assert by_line[14]["exports"] == ["load", "read"]
    assert by_line[11]["candidate_category"] is None


# A pull request feed, as skf-fetch-temporal.py writes prs.md: a bump whose
# title names versions and whose body quotes the bumped package's `### 4.13.19`
# notes, then a pull request whose title names none.
PRS_WITH_A_BUMP = (
    "# Pull requests\n\n## #10: Bump foo from 4.13.13 to 4.13.19\n\n- Client.close_all is deprecated upstream.\n\n"
    "### 4.13.19\n\n- Client.close_all is deprecated in this bump.\n\n"
    "## #11: Rename Client helper\n\n- Client.close_all was renamed to Client.close in this pull request.\n"
)


def test_a_pull_request_heading_ends_a_release_and_starts_none():
    """A pull request's heading is no release of the project, whatever
    version its title names: the line under `## #10` has no release, the
    quoted `### 4.13.19` notes keep theirs, and `## #11` ends them, its
    lines having no release and that heading as their section."""
    matches = {m["line_number"]: m for m in scan_text(PRS_WITH_A_BUMP, "prs.md", SAMPLE_EXPORTS, True)}
    assert (matches[5]["release"], matches[5]["section"]) == (None, "## #10: Bump foo from 4.13.13 to 4.13.19")
    assert (matches[9]["release"], matches[9]["section"]) == ("### 4.13.19", None)
    assert (matches[13]["release"], matches[13]["section"]) == (None, "## #11: Rename Client helper")


@pytest.mark.parametrize("heading, source, release", [
    ("#### Notes", "changelog.md", "### 2.0.0"),            # deeper: a section of the release
    ("### Features", "changelog.md", "### 2.0.0"),          # its own level: a section too
    ("## Contributors", "changelog.md", None),               # above it
    ("### #12: Fix load", "prs.md", None),                   # a pull request's heading
    ("### #12: Fix load", "changelog.md", "### 2.0.0"),      # outside prs.md, an ordinary heading
    ("### 1.9.0", "changelog.md", "### 1.9.0"),              # another release replaces it
])
def test_a_release_ends_at_a_heading_above_its_level_or_a_pull_request_heading(heading, source, release):
    text = f"## Changelog\n\n### 2.0.0\n\n{heading}\n\n- `load` is deprecated now.\n"
    (match,) = scan_text(text, source, frozenset({"load"}), True)
    assert match["release"] == release
    assert match["section"] == (None if heading.endswith("1.9.0") else heading)


def _fetch_temporal():
    path = SCRIPT_PATH.parents[2] / "bmod-skf" / "scripts" / "skf-fetch-temporal.py"
    loader_spec = importlib.util.spec_from_file_location("skf_fetch_temporal_for_doc_rot", path)
    module = importlib.util.module_from_spec(loader_spec)
    loader_spec.loader.exec_module(module)
    return module


# GitHub's generated release notes, which open with level-2 headings of their own.
GENERATED_NOTES = (
    "## What's Changed\n"
    "* `Client.close_all` was removed, use `Client.close` by @a in https://github.com/o/r/pull/12\n"
    "* `Client.reconnect` now retries on its own by @b in https://github.com/o/r/pull/13\n\n"
    "## New Contributors\n* @b made their first contribution in https://github.com/o/r/pull/13\n\n"
    "**Full Changelog**: https://github.com/o/r/compare/v3.1.0...v3.2.0"
)


def test_release_notes_keep_their_release_under_their_own_headings():
    """skf-fetch-temporal.py writes each release as `## <tag>` and its body
    verbatim, so the body's `## What's Changed` must not end the release."""
    fetch = _fetch_temporal()
    text = fetch.render_releases("o/r", [
        fetch.render_release({"tagName": "v3.2.0", "publishedAt": "2026-11-01T00:00:00Z", "body": GENERATED_NOTES}),
        fetch.render_release({"tagName": "v1.4.0", "name": "Spring release", "publishedAt": "2025-04-01T00:00:00Z",
                              "body": "## What's Changed\n* `old_helper` was removed by @c in https://github.com/o/r/pull/9"}),
    ])
    found = scan_text(text, "releases.md", frozenset({"Client.close_all", "Client.reconnect", "old_helper"}), True)
    by_text = {m["context_line"].split(" by @")[0]: m for m in found}
    assert by_text["* `Client.close_all` was removed, use `Client.close`"]["release"] == "## v3.2.0"
    assert by_text["* `Client.reconnect` now retries on its own"]["release"] == "## v3.2.0"
    assert by_text["* `Client.reconnect` now retries on its own"]["section"] == "## What's Changed"
    assert by_text["* `old_helper` was removed"]["release"] == "## v1.4.0: Spring release"


@pytest.mark.parametrize("line, named", [
    ("Session handling changed in this PR.", []),          # the word, not the export
    ("The session pool is closed now.", []),
    ("Session (the class) handling changed.", ["Session"]),  # a call, spaced
    ("`Session` was reworked.", ["Session"]),               # in backticks
    ("[Session](https://example.org/session) pools now.", ["Session"]),  # a link's text
    ("**Session**: pools now.", ["Session"]),               # bold
    ("**Session:** pools now.", ["Session"]),               # R2-F4: punctuation inside the bold
    ("**Session.** Pools now.", ["Session"]),
    ("**[Session](https://example.org/s)**: pools now.", ["Session"]),  # a link inside the bold
    ("[**Session**](https://example.org/s) pools now.", ["Session"]),   # bold inside the link
    ("**Session, Client**: pool now.", []),                 # more than the name
    ("[Session handling](https://example.org/s) improved.", []),  # link text that is more than the name
    ("**Session handling** improved.", []),                 # bold text that is more than the name
    ("Session() now takes a timeout.", ["Session"]),        # a call
    ("Session () now takes a timeout.", ["Session"]),
    ("Faster Session (#12)", []),                           # a reference, not a call
    ("Faster Session ([#12](https://github.com/o/r/pull/12))", []),
    ("Faster Session (https://github.com/o/r/pull/12)", []),
    ("An irreplaceable Session helper.", []),               # a change verb's stem inside a word
    ("Use `Session.open()` instead.", ["Session", "Session.open"]),  # dotted, in backticks
    ("Session.open gained a timeout.", ["Session", "Session.open"]),  # dotted: matched as before
    ("Added close_all to the pool.", ["close_all"]),         # not a plain word: an underscore
    ("Client.close_all gained a timeout.", ["Client", "Client.close_all", "close_all"]),
    ("HTTPClient now retries.", ["HTTPClient"]),             # an inner capital
    ("parse2 replaces the old one.", ["parse2"]),            # a digit
])
def test_a_plain_word_names_its_export_only_where_the_line_marks_it_as_a_name(line, named):
    exports = frozenset({"Session", "Session.open", "close_all", "Client", "Client.close_all", "HTTPClient",
                         "parse2"})
    found = scan_text(f"## [3.1.0]\n\n### Added\n\n- {line}\n", "changelog.md", exports, True)
    assert [m["exports"] for m in found if m["line_number"] == 5] == ([named] if named else [])


def test_a_scoped_commit_label_names_its_export():
    """R2-F4, consola changelog.md:438: conventional-changelog's scoped
    commit line puts the colon inside the bold."""
    line = "* **error:** always strip first line from stack ([3afa9aa](https://github.com/o/r/commit/3afa9aa))"
    found = scan_text(f"## [2.0.2]\n\n### Bug Fixes\n\n{line}\n", "changelog.md", frozenset({"error"}), True)
    assert [m["exports"] for m in found] == [["error"]]


def test_a_keyword_line_still_lists_a_plain_word_export():
    """The guard decides only whether a line with no keyword is a candidate:
    a keyword line is one already, and its `exports` tell the judgment pass
    what it may touch."""
    (match,) = scan_text("- Session was deprecated in 3.0.\n", "changelog.md", frozenset({"Session"}), True)
    assert (match["pattern"], match["exports"]) == ("deprecated", ["Session"])


@pytest.mark.parametrize("heading, line", [
    ("### Removed", "- The Config class; use Settings instead."),     # a change section
    ("### Changed", "- load now reads lazily."),
    ("## Breaking Changes", "- get now returns None for a missing key."),
    ("### Added", "- Deprecate Session in favour of Client."),       # a change verb
    ("### Added", "- Settings replaces Config."),
    ("### Added", "- Dropped load from the public API."),
])
def test_a_line_that_announces_a_change_names_a_plain_word_export_anywhere(heading, line):
    """Under a change section, or with a change verb, the line is the
    project's announcement of a change, and a plain word in it is the export."""
    exports = frozenset({"Config", "Settings", "load", "get", "Session", "Client"})
    found = scan_text(f"## [3.2.0]\n\n{heading}\n\n{line}\n", "changelog.md", exports, True)
    assert [m["line_number"] for m in found if m["exports"]] == [5]


def test_a_pull_request_title_or_body_that_announces_a_change_names_a_plain_word_export():
    text = ("# Pull requests\n\n## #123: Deprecate Session in favour of Client\n\n"
            "This deprecates Session; callers should move to Client.\n\n"
            "## #124: Docs\n\nSession handling docs were expanded.\n")
    found = scan_text(text, "prs.md", frozenset({"Session", "Client"}), True)
    assert [(m["line_number"], m["exports"]) for m in found] == [(3, ["Client", "Session"]), (5, ["Client", "Session"])]


def test_code_and_a_heading_that_is_the_name_name_a_plain_word_export():
    text = ("## [3.2.0]\n\n### Session\n\n```python\nfrom lib import Session\ns = Session (url)\n```\n\n"
            "Session handling is faster.\n")
    found = scan_text(text, "changelog.md", frozenset({"Session"}), True)
    assert [m["line_number"] for m in found] == [3, 6, 7]


def test_without_provenance_only_keywords_are_candidates():
    """The scan as it was: the sample gives only `### Deprecated`'s lines."""
    assert [m["line_number"] for m in scan_text(KEEP_A_CHANGELOG, "changelog.md")] == [7, 8]


@pytest.mark.parametrize(
    "feeder",
    ["evidence-report.md", "provenance-map.json", "SKILL.md"],
    ids=["evidence-report", "provenance-map", "skill-md"],
)
def test_only_the_announcement_feeders_give_export_mentions(tmp_path, feeder):
    """Every entries[] line of the map names an export: it is no announcement."""
    path = tmp_path / ".skf-temporal" / feeder
    path.parent.mkdir()
    path.write_text("- Renamed `load` to `read`.\n", encoding="utf-8")
    provenance = tmp_path / "map.json"
    provenance.write_text(json.dumps({"entries": [{"export_name": "load"}, {"export_name": "read"}]}),
                          encoding="utf-8")
    out = scan_files([str(path)], None, provenance=str(provenance))
    assert (out["match_count"], out["exports_known"]) == (0, 2)
    assert out["scanned"] == [str(path)] and out["scanned_skipped"] == []
    path.rename(path.with_name("prs.md"))
    out = scan_files([str(path.with_name("prs.md"))], None, provenance=str(provenance))
    assert out["match_count"] == 1 and out["matches"][0]["exports"] == ["load", "read"]


def test_headings_in_a_code_fence_and_the_default_export_do_not_count(tmp_path):
    """A `# comment` in a fence is no heading, and the map's `default` (an
    anonymous default export) is no name a line means when it says it."""
    text = ("## v2.0.0\n\n### Removed\n```bash\n# Migration\n```\n- `old_api` and the default value.\n")
    provenance = tmp_path / "provenance-map.json"
    provenance.write_text(json.dumps({"entries": [{"export_name": "old_api"}, {"export_name": "default"}]}),
                          encoding="utf-8")
    exports = mod.load_exports(str(provenance))
    assert exports == frozenset({"old_api"})
    [hit] = scan_text(text, "releases.md", exports, True)
    assert (hit["release"], hit["section"], hit["exports"]) == ("## v2.0.0", "### Removed", ["old_api"])


@pytest.mark.parametrize(
    "content",
    ["", "not json", json.dumps({"entries": "x"}), json.dumps([1, 2])],
    ids=["empty", "not-json", "entries-not-a-list", "not-a-map"],
)
def test_an_unreadable_provenance_map_knows_no_export(tmp_path, content):
    path = tmp_path / "provenance-map.json"
    path.write_bytes(content.encode("utf-8"))
    assert mod.load_exports(str(path)) == frozenset()
    assert mod.load_exports(str(tmp_path / "missing.json")) == frozenset()
    assert mod.load_exports(None) == frozenset()


def _deep_feeders(tmp_path: Path) -> tuple[list[str], str, str]:
    """The full Deep feeder set: a provenance map of 44 exports, a changelog
    whose `### Added` section names 40 of them (more than one feeder's share
    of the cap) before its Deprecated, Removed and Changed sections, release
    notes, merged pull requests and issues naming exports, the evidence
    report and the compiled SKILL.md."""
    names = [f"fn_{i:02d}" for i in range(40)]
    exports = [*names, "parse_legacy", "Client.close_all", "load", "read"]
    temporal = tmp_path / ".skf-temporal"
    stage = tmp_path / "stage"
    temporal.mkdir()
    stage.mkdir()
    (stage / "provenance-map.json").write_text(
        json.dumps({"entries": [{"export_name": n, "source_file": "src/a.py"} for n in exports]}, indent=2),
        encoding="utf-8")
    (stage / "evidence-report.md").write_text("# Evidence\n\n- `fn_03` signature changed upstream.\n",
                                              encoding="utf-8")
    (stage / "SKILL.md").write_text("---\nname: demo\n---\n\n- `load` was removed in 2.3.\n", encoding="utf-8")
    (temporal / "changelog.md").write_text(
        "# Changelog\n\n## [2.3.0] - 2024-05-01\n\n### Added\n"
        + "".join(f"- `{n}` helper.\n" for n in names)
        + "\n### Deprecated\n- `parse_legacy` is deprecated; use `parse`.\n"
        "\n### Removed\n- `Client.close_all`, use `Client.close`.\n"
        "\n### Changed\n- Renamed `load` to `read`.\n", encoding="utf-8")
    (temporal / "releases.md").write_text(
        "# Releases: o/r\n\n## v2.3.0: v2.3.0\n\n- Published: 2024-05-01\n\n### New Features\n"
        + "".join(f"* `{n}` gained an option by @dev in #1{i:02d}\n" for i, n in enumerate(names[:20]))
        + "* BREAKING: `fn_02` now returns a tuple\n", encoding="utf-8")
    (temporal / "prs.md").write_text(
        "# Merged pull requests: o/r\n\n"
        + "".join(f"## #{200 + i}: Tidy {n}\n\n- Merged: 2024-04-01\n\nTouches `{n}`.\n\n"
                  for i, n in enumerate(names[20:40])), encoding="utf-8")
    (temporal / "issues.md").write_text(
        "# Issues: o/r\n\n" + "".join(f"## #{i}: `{n}` crashes\n\n" for i, n in enumerate(names[:10])),
        encoding="utf-8")
    feeders = [str(stage / "evidence-report.md"), str(stage / "provenance-map.json")] + sorted(
        str(p) for p in temporal.glob("*.md"))
    return feeders, str(stage / "SKILL.md"), str(stage / "provenance-map.json")


def test_the_full_feeder_set_keeps_the_changes_inside_the_cap(tmp_path):
    """#582: with the export mentions in, the cap of 50 is reached, and the
    Added bullets alone would fill the changelog's share of it. Keyword hits
    and change sections rank first, so the Deprecated, Removed and Changed
    bullets and the release notes' keyword line all survive."""
    feeders, skill_md, provenance = _deep_feeders(tmp_path)
    out = scan_files(feeders, skill_md, provenance=provenance)
    assert out["exports_known"] == 44 and out["capped_count"] > 0
    assert out["match_count"] == DEFAULT_MAX_CANDIDATES
    kept = {(Path(m["source"]).name, m["context_line"]) for m in out["matches"]}
    for line in ("- `parse_legacy` is deprecated; use `parse`.", "- `Client.close_all`, use `Client.close`.",
                 "- Renamed `load` to `read`."):
        assert ("changelog.md", line) in kept, line
    assert ("releases.md", "* BREAKING: `fn_02` now returns a tuple") in kept
    # the plain mentions share what is left in turns, and the issues are not scanned
    plain = [m for m in out["matches"] if mod.rank(m) == 1]
    assert {Path(m["source"]).name for m in plain} == {"changelog.md", "releases.md", "prs.md"}
    assert not any(Path(m["source"]).name == "issues.md" for m in out["matches"])
    assert [Path(p).name for p in out["scanned_skipped"]] == ["issues.md"]
    # a flat turn order, as the cap had before, loses the Deprecated bullet to the Added ones
    flat = [dict(m, pattern="x") for m in scan_files(feeders, skill_md, provenance=provenance,
                                                       max_candidates=0)["matches"]]
    kept_flat, _ = apply_cap(flat, DEFAULT_MAX_CANDIDATES, skill_md)
    assert "- `parse_legacy` is deprecated; use `parse`." not in {m["context_line"] for m in kept_flat}


def test_the_cap_puts_plain_mentions_after_every_keyword_hit():
    matches = ([dict(_candidate("changelog.md", i, None, None), section="### Added") for i in range(1, 5)]
               + [_candidate("changelog.md", 9)]
               + [dict(_candidate("prs.md", 3, None, None), section="### Removed")]
               + [_candidate("SKILL.md", 40, "replaced by", "Supersession")])
    kept, dropped = apply_cap(matches, 4, "SKILL.md")
    assert dropped == 3
    assert _kept(kept) == [("changelog.md", 1), ("changelog.md", 9), ("prs.md", 3), ("SKILL.md", 40)]


@pytest.mark.parametrize(
    "section,expected",
    [
        ("### Deprecated", True),
        ("### Removed", True),
        ("### Changed", True),
        ("## Breaking Changes", True),
        ("### \u26a0 BREAKING CHANGES", True),
        ("## [Removed]", True),
        ("### Migration Guide", True),
        ("## What's Changed", False),
        ("## Type of change", False),
        ("## Changes in this PR", False),
        ("## #4: Remove the legacy client", False),
        ("### Added", False),
        (None, False),
    ],
    ids=["deprecated", "removed", "changed", "breaking-changes", "conventional-breaking", "bracketed",
         "migration-guide", "github-whats-changed", "pr-template-type-of-change", "changes-in-this-pr",
         "pr-title", "added", "none"],
)
def test_a_change_section_is_a_whole_heading(section, expected):
    """A heading ranks its export mentions with the keyword hits only when
    its whole text names a change: GitHub's generated release notes and pull
    request templates carry `Changed` and `change` inside headings that head
    every line of their feeder."""
    assert mod.change_section(section) is expected
    assert mod.rank({"pattern": None, "section": section}) == (0 if expected else 1)


def test_github_release_notes_keep_their_keyword_lines_inside_the_cap(tmp_path):
    """A release body as `gh release view` gives it (`## What's Changed`, then
    one bullet per pull request, more of them naming an export than the
    release notes' share of the cap) and pull request bodies under a
    template's `## Type of change`: their plain mentions rank after every
    keyword line, so the deprecation and the removal survive the cap."""
    names = [f"fn_{i:02d}" for i in range(60)]
    provenance = tmp_path / "provenance-map.json"
    provenance.write_text(json.dumps({"entries": [{"export_name": n} for n in names]}), encoding="utf-8")
    temporal = tmp_path / ".skf-temporal"
    temporal.mkdir()
    (temporal / "changelog.md").write_bytes(b"# Changelog\n\n## [2.3.0] - 2024-05-01\n\n### Fixed\n- A typo.\n")
    (temporal / "releases.md").write_bytes((
        "# Releases: o/r\n\n## v2.3.0\n\n## What's Changed\n"
        + "".join(f"* Improve `{n}` output by @dev in https://github.com/o/r/pull/{i}\n" for i, n in enumerate(names))
        + "* `fn_02` is deprecated, use `fn_03` by @dev in https://github.com/o/r/pull/99\n").encode("utf-8"))
    (temporal / "prs.md").write_bytes((
        "# Merged pull requests: o/r\n\n"
        + "".join(f"## #{100 + i}: Tidy the {i}th helper\n\n## Type of change\n\n- [x] Refactor of `{n}`\n\n"
                  for i, n in enumerate(names[:30]))
        + "## #200: Drop a helper\n\n## Type of change\n\n- [x] `fn_40` was removed in 2.3\n").encode("utf-8"))
    feeders = [str(temporal / name) for name in ("changelog.md", "prs.md", "releases.md")]
    out = scan_files(feeders, None, provenance=str(provenance))
    assert out["capped_count"] > 0 and out["match_count"] == DEFAULT_MAX_CANDIDATES
    kept = {m["context_line"] for m in out["matches"]}
    assert "* `fn_02` is deprecated, use `fn_03` by @dev in https://github.com/o/r/pull/99" in kept
    assert "- [x] `fn_40` was removed in 2.3" in kept
    plain = [m for m in out["matches"] if m["pattern"] is None]
    assert plain and {m["section"] for m in plain} == {"## What's Changed", "## Type of change"}
    assert all(mod.rank(m) == 1 for m in plain)


@pytest.mark.parametrize(
    "line,candidate_category",
    [
        ("- No breaking changes in this release.", "Breaking change"),
        ("- Non-breaking: `parse()` accepts a Path.", "Breaking change"),
        ("- Fixed a bug where the deprecated-warning banner was shown twice.", "Deprecation"),
        ("- Support for Python 2 was removed in 0.3.", "Removal"),
        ("- [x] Bug fix (non-breaking change which fixes an issue)", "Breaking change"),
    ],
    ids=["negation", "non-breaking", "bug-fix", "old-history", "pr-template-checkbox"],
)
def test_keyword_lines_are_candidates_not_corrections(line, candidate_category):
    """#582: a negated, passing, bug-fix, historical or checkbox line holds a
    keyword, so the scan proposes it, labelled only as a candidate. Deciding
    that it is no correction is step 5c's judgment pass, not the script's."""
    matches = scan_text(line, "changelog.md")
    assert matches
    assert {m["candidate_category"] for m in matches} == {candidate_category}
    assert all("category" not in m for m in matches)


def test_line_numbers_are_1_indexed():
    text = "clean\nclean\nrenamed to bar\n"
    m = next(x for x in scan_text(text, "f.md") if x["pattern"] == "renamed to")
    assert m["line_number"] == 3


def test_at_deprecated_and_deprecated_both_fire_on_same_line():
    """Overlapping table patterns each record their own hit (13-row contract)."""
    matches = scan_text("`@deprecated` marks it", "f.md")
    patterns = [m["pattern"] for m in matches]
    assert "deprecated" in patterns
    assert "@deprecated" in patterns


def test_no_false_positive_on_clean_text():
    assert scan_text("A perfectly current stable API.\nNothing to see.", "f.md") == []


def test_context_line_is_stripped():
    m = scan_text("   breaking change ahead   ", "f.md")[0]
    assert m["context_line"] == "breaking change ahead"


# --------------------------------------------------------------------------
# Migration & Deprecation Warnings exclusion (§4b guard)
# --------------------------------------------------------------------------


SKILL_MD = (
    "# Skill\n"
    "\n"
    "## API\n"
    "foo was removed in v2\n"  # line 4 — OUTSIDE migration section → kept
    "\n"
    "## Migration & Deprecation Warnings\n"  # line 6 — heading
    "- bar deprecated since v3\n"  # line 7 — INSIDE → excluded
    "- baz superseded by qux\n"  # line 8 — INSIDE → excluded
    "\n"
    "## Footer\n"  # line 10 — closes the section
    "old note renamed to new\n"  # line 11 — OUTSIDE → kept
)


def test_migration_section_range():
    assert migration_section_range(SKILL_MD) == (6, 10)


def test_migration_range_none_when_absent():
    assert migration_section_range("# Skill\n## API\nfoo deprecated\n") is None


def test_exclusion_drops_only_in_section_matches():
    matches = scan_text(SKILL_MD, "SKILL.md")
    kept, dropped = apply_migration_exclusion(matches, "SKILL.md", SKILL_MD)
    kept_lines = {m["line_number"] for m in kept}
    assert 4 in kept_lines  # "removed in" before the section
    assert 11 in kept_lines  # "renamed to" after the section
    assert 7 not in kept_lines  # "deprecated" inside → dropped
    assert 8 not in kept_lines  # "superseded by" inside → dropped
    assert dropped == 2


def test_exclusion_only_applies_to_skill_md_source():
    """An identical line from a NON-skill-md feeder is never excluded."""
    other = scan_text("bar deprecated since v3", "evidence-report.md")
    kept, dropped = apply_migration_exclusion(other, "SKILL.md", SKILL_MD)
    assert dropped == 0
    assert len(kept) == len(other)


def test_subsection_does_not_close_migration_window():
    text = (
        "## Migration & Deprecation Warnings\n"  # 1
        "### Details\n"  # 2 — ### must NOT close the section
        "old renamed to new\n"  # 3 — still inside
        "## Next\n"  # 4 — closes
    )
    assert migration_section_range(text) == (1, 4)


def test_exclusion_is_keyed_to_the_canonical_heading():
    """A retitled §4b section is deliberately NOT recognized.

    The exact heading is a module-wide structural key (skf-shard-body.py's
    TIER1_HEADINGS, step-auto-shard.md §3, validate.md's Tier-1 preservation
    check, skf-test-skill's migration-section-rules.md), so broadening only this
    matcher would desync it from the gates that share the vocabulary. Retitling
    is drift to fix at the producer, not a variant to absorb here. Widening this
    is a reviewed, module-wide change — not a local tweak.
    """
    retitled = (
        "# Skill\n"
        "\n"
        "## Deprecations & pre-1.0 hazards\n"
        "- bar deprecated since v3\n"
    )
    assert migration_section_range(retitled) is None


@pytest.mark.parametrize(
    "heading, opens",
    [
        ("## Migration & Deprecation Warnings", True),
        ("## Migration & Deprecation Warnings   ", True),
        ("  ## Migration & Deprecation Warnings", True),
        ("##\tMigration & Deprecation Warnings", True),
        ("## migration & deprecation warnings", False),
        ("## MIGRATION & DEPRECATION WARNINGS", False),
        ("## Migration & Deprecation Warnings (pre-1.0)", False),
        ("## Migration&Deprecation Warnings", False),
        ("## Migration & Deprecation Warnings ##", False),
        ("### Migration & Deprecation Warnings", False),
    ],
    ids=["exact", "trailing-spaces", "indented", "tab", "lower", "upper", "suffix", "no-spaces", "closing-hashes",
         "level-3"],
)
def test_only_the_exact_heading_opens_the_window(heading, opens):
    """#1069: the window opens under the exact level-2 heading create-skill emits, read as skf-shard-body.py and
    Test Skill's Section 4b rule read it (any indent, any blank after `##`, trailing blanks), never under one at
    another level, in another case, with other spacing around `&` or with more text after it."""
    assert migration_section_range(f"{heading}\n- old renamed to new\n") == ((1, 3) if opens else None)


def test_a_lower_case_heading_keeps_its_keyword_lines():
    """#1069: a section under `## migration & deprecation warnings` is not the skill's own Section 4b, so its
    keyword lines stay doc-rot candidates."""
    text = (
        "## migration & deprecation warnings\n"  # 1
        "- bar deprecated since v3\n"  # 2
        "- baz superseded by qux\n"  # 3
    )
    matches = scan_text(text, "SKILL.md")
    kept, dropped = apply_migration_exclusion(matches, "SKILL.md", text)
    assert dropped == 0
    assert [m["line_number"] for m in kept] == [2, 3]


# --------------------------------------------------------------------------
# Frontmatter exclusion (self-authored description guard)
# --------------------------------------------------------------------------


FM_SKILL_MD = (
    "---\n"  # 1
    "name: katex\n"  # 2
    "description: KaTeX 0.17.0 — its only breaking change is internal.\n"  # 3 → excluded
    "---\n"  # 4
    "\n"
    "## API\n"
    "foo was removed in v2\n"  # 7 — body → kept
)


def test_frontmatter_range_covers_both_fences():
    assert frontmatter_range(FM_SKILL_MD) == (1, 4)


def test_frontmatter_range_none_when_absent():
    assert frontmatter_range("# Skill\n\n## API\nfoo deprecated\n") is None


def test_frontmatter_range_none_when_unterminated():
    """An unterminated opening fence must not swallow the whole file."""
    assert frontmatter_range("---\nname: x\n\n## API\nfoo deprecated\n") is None


def test_body_horizontal_rule_does_not_open_frontmatter():
    """`---` further down the body is a horizontal rule, not a fence."""
    text = "# Skill\n\n---\n\n## API\nfoo deprecated\n"
    assert frontmatter_range(text) is None


def test_frontmatter_exclusion_drops_description_keeps_body():
    matches = scan_text(FM_SKILL_MD, "SKILL.md")
    kept, dropped = apply_frontmatter_exclusion(matches, "SKILL.md", FM_SKILL_MD)
    kept_lines = {m["line_number"] for m in kept}
    # The description line hits both "breaking change" and "BREAKING" — the
    # overlapping-pattern contract records each separately, so both drop.
    assert dropped == 2
    assert 3 not in kept_lines  # description → dropped
    assert 7 in kept_lines  # body "removed in" → kept


def test_frontmatter_exclusion_only_applies_to_skill_md_source():
    other = scan_text(FM_SKILL_MD, "evidence-report.md")
    kept, dropped = apply_frontmatter_exclusion(other, "SKILL.md", FM_SKILL_MD)
    assert dropped == 0
    assert len(kept) == len(other)


def test_migration_search_starts_after_frontmatter():
    """An indented heading restated in a folded description must not anchor the
    window — otherwise the real body section goes unexcluded."""
    text = (
        "---\n"  # 1
        "description: >\n"  # 2
        "  ## Migration & Deprecation Warnings\n"  # 3: decoy, the exact heading indented
        "---\n"  # 4
        "\n"
        "## Migration & Deprecation Warnings\n"  # 6 — the real section
        "- bar deprecated since v3\n"  # 7
        "\n"
        "## Footer\n"  # 9
    )
    assert migration_section_range(text) == (6, 9)


# --------------------------------------------------------------------------
# Bounding — duplicate collapse + cap
# --------------------------------------------------------------------------


def test_collapse_merges_same_category_and_normalized_text():
    matches = [
        {"source": "a.md", "pattern": "deprecated", "candidate_category": "Deprecation",
         "context_line": "foo is deprecated", "line_number": 1},
        {"source": "b.md", "pattern": "deprecated", "candidate_category": "Deprecation",
         "context_line": "  foo   is    deprecated  ", "line_number": 42},
    ]
    kept, collapsed = collapse_duplicates(matches)
    assert collapsed == 1
    assert len(kept) == 1
    assert kept[0]["occurrences"] == 2
    assert kept[0]["duplicate_of"] == [{"source": "b.md", "line_number": 42}]
    assert kept[0]["line_number"] == 1  # first occurrence survives


def test_collapse_merges_overlapping_patterns_on_one_line():
    """`breaking change` and `BREAKING` share a candidate category, so one line
    yields one candidate rather than two saying the same thing. `scan_text` still
    records both (the 13-row overlapping-pattern contract is unchanged): only
    the emitted candidate set is collapsed. `occurrences` counts keyword hits,
    so the second hit counts and points back at the same line."""
    raw = scan_text("v2: this is a breaking change", "changelog.md")
    assert len(raw) == 2
    kept, collapsed = collapse_duplicates(raw)
    assert collapsed == 1
    assert len(kept) == 1
    assert kept[0]["occurrences"] == 2
    assert kept[0]["duplicate_of"] == [{"source": "changelog.md", "line_number": 1}]


def test_collapse_keeps_distinct_categories_apart():
    matches = [
        {"source": "a.md", "pattern": "deprecated", "candidate_category": "Deprecation",
         "context_line": "same text", "line_number": 1},
        {"source": "a.md", "pattern": "BREAKING", "candidate_category": "Breaking change",
         "context_line": "same text", "line_number": 1},
    ]
    kept, collapsed = collapse_duplicates(matches)
    assert collapsed == 0
    assert len(kept) == 2


def test_collapse_does_not_mutate_input():
    matches = scan_text("foo removed in v2", "f.md")
    before = json.dumps(matches, sort_keys=True)
    collapse_duplicates(matches)
    assert json.dumps(matches, sort_keys=True) == before


def _candidate(source, line_number, pattern="deprecated", candidate_category="Deprecation"):
    return {"source": source, "pattern": pattern, "candidate_category": candidate_category,
            "context_line": f"{source} line {line_number} {pattern}", "line_number": line_number}


def _cap_fixture():
    """Scan order: a long changelog, a short release feed, then the compiled SKILL.md."""
    return (
        [_candidate("changelog.md", i) for i in range(1, 7)]
        + [_candidate("releases.md", i, "renamed to", "Rename") for i in range(1, 3)]
        + [_candidate("SKILL.md", i, "replaced by", "Supersession") for i in (40, 41)]
    )


def _kept(kept):
    return [(m["source"], m["line_number"]) for m in kept]


def test_cap_zero_means_unlimited():
    matches = _cap_fixture()
    kept, dropped = apply_cap(matches, 0, "SKILL.md")
    assert dropped == 0
    assert kept == matches


def test_cap_gives_every_feeder_its_turn():
    """A long feeder cannot crowd out a short one: each turn takes the next
    candidate of every feeder, and the survivors come back in scan order."""
    kept, dropped = apply_cap(_cap_fixture(), 4, "SKILL.md")
    assert dropped == 6
    assert _kept(kept) == [
        ("changelog.md", 1), ("changelog.md", 2), ("releases.md", 1), ("releases.md", 2),
    ]


def test_cap_puts_the_skill_md_lines_last():
    """#582: the compiled SKILL.md's own lines never outrank an upstream line,
    although the old cap kept them first."""
    matches = _cap_fixture()
    kept, dropped = apply_cap(matches, 8, "SKILL.md")
    assert dropped == 2
    assert {m["source"] for m in kept} == {"changelog.md", "releases.md"}


def test_cap_gives_the_skill_md_lines_the_places_left():
    kept, dropped = apply_cap(_cap_fixture(), 9, "SKILL.md")
    assert dropped == 1
    assert _kept(kept)[-1] == ("SKILL.md", 40)


def test_cap_without_a_skill_md_feeder_shares_by_turns():
    matches = [m for m in _cap_fixture() if m["source"] != "SKILL.md"]
    kept, dropped = apply_cap(matches, 3, None)
    assert dropped == 5
    assert _kept(kept) == [("changelog.md", 1), ("changelog.md", 2), ("releases.md", 1)]


def _old_keywords_and_a_current_mention():
    """60 rename lines under 1.x releases, then one plain export mention under 3.2.0."""
    matches = [dict(_candidate("changelog.md", i, "renamed to", "Rename"), release=f"## [1.{i}.0]")
               for i in range(60)]
    mention = dict(_candidate("changelog.md", 500, None, None), release="## [3.2.0] - 2026-11-01",
                   section="### Added")
    return matches + [mention]


def test_cap_with_version_keeps_a_current_series_mention_over_old_keyword_lines():
    """A keyword line of an old release is history the extracted API already
    reflects; an export mention under the skill's own series may be the live
    change, so it takes its place first."""
    matches = _old_keywords_and_a_current_mention()
    kept, dropped = apply_cap(matches, 50, None)
    assert 500 not in [m["line_number"] for m in kept] and dropped == 11
    kept, dropped = apply_cap(matches, 50, None, "3.2.1")
    assert ("changelog.md", 500) in _kept(kept) and dropped == 11
    assert _kept(kept)[:49] == [("changelog.md", i) for i in range(49)]


@pytest.mark.parametrize("others", ["changelog", "prs"])
def test_cap_with_version_never_ranks_a_deprecation_down(others):
    """A deprecation from an old release can still be in force: it keeps its
    rank, ahead of 60 lines that are not old, whether they are plain
    mentions above it in the changelog or keyword lines of the pull
    requests, which still share the cap in turns."""
    deprecation = dict(_candidate("changelog.md", 900), release="## [2.5.0] - 2024-09-01", section="### Deprecated")
    if others == "changelog":
        rest = [dict(_candidate("changelog.md", i, None, None), release="## [3.2.0]", section="### Added")
                for i in range(60)]
    else:
        rest = [dict(_candidate("prs.md", i), release=None) for i in range(60)]
    kept, dropped = apply_cap(rest + [deprecation] if others == "changelog" else [deprecation] + rest,
                              50, None, "3.2.1")
    assert ("changelog.md", 900) in _kept(kept) and dropped == 11


@pytest.mark.parametrize("line, category, section, sections", [
    ("* Deprecate `Client.connect` in favour of `Client.open` by @c", None, "## What's Changed",
     ["## What's Changed"]),                                                       # GitHub notes' title
    ("- Deprecation: `Session` warns on use.", None, "### Changed", ["### Changed"]),
    ("- `Client.connect` is superseded by `Client.open`.", "Supersession", "### Changed", ["### Changed"]),
    ("- `Client.connect` was replaced by `Client.open`.", "Supersession", "### Changed", ["### Changed"]),
    ("- `Session` will be removed in 4.0.", "Removal", "### Changed", ["### Changed"]),   # still to come
    ("- `Session` is to be removed.", None, "### Changed", ["### Changed"]),
    ("- `Session` is scheduled for removal.", None, "### Changed", ["### Changed"]),
    ("- `Session` warns on use.", None, "### Deprecations and Removals", ["### Deprecations and Removals"]),
    ("- `Session` warns on use.", None, "### Deprecated features", ["### Deprecated features"]),
    ("- `Session` warns on use.", None, "### Upcoming removals", ["### Upcoming removals"]),
    ("- `Client.connect` warns on use.", None, "#### Client", ["### Deprecated", "#### Client"]),  # nested
    # R2-F3: an alias or shim kept, an end of support, a change still to come in a named version
    ("- `Client.connect` renamed to `Client.open` (alias kept until 4.0).", "Rename", "### Changed",
     ["### Changed"]),
    ("- `Client.connect` was renamed to `Client.open`; the old name stays as an alias.", None, "### Fixed",
     ["### Fixed"]),
    ("- `Client.connect` is now an alias of `Client.open`.", None, "### Fixed", ["### Fixed"]),
    ("- `Client.connect` stays as a compatibility shim.", None, "### Fixed", ["### Fixed"]),
    ("- `Client.connect` is kept for backwards compatibility.", None, "### Fixed", ["### Fixed"]),
    ("- `Session` is no longer supported; use `Client`.", "End of life", "### Fixed", ["### Fixed"]),
    ("- `Session` will no longer be supported; use `Client`.", None, "### Fixed", ["### Fixed"]),
    ("- `Client.connect` will stop working; use `Client.open`.", None, "### Fixed", ["### Fixed"]),
    ("- `Session` is obsolete; use `Client` instead.", None, "### Fixed", ["### Fixed"]),
    ("- `Session` reaches end of life.", None, "### Fixed", ["### Fixed"]),
    ("- Support for `Session` ends in 4.0.", None, "### Fixed", ["### Fixed"]),
    ("- `Session` is going away in v8.", None, "### Fixed", ["### Fixed"]),
    ("- `Session` changes its default from version 4.", None, "### Fixed", ["### Fixed"]),
    ("- `Session` keeps its default until 3.0.", None, "### Fixed", ["### Fixed"]),  # the series' own release
])
def test_ranked_down_spares_a_line_that_may_still_be_in_force(line, category, section, sections):
    """R1-F1, R2-F3: a deprecation, a supersession, a removal still to come,
    an alias or shim kept, an end of support, a change set for a release of
    the skill's series or a later one, and a line under a heading that
    names a deprecation or a removal keep their rank."""
    start = mod.series_start("3.2.1")
    match = dict(_candidate("releases.md", 1, None, category), context_line=line, release="## [2.5.0]",
                 section=section, _sections=sections)
    assert mod.ranked_down(match, start) is False


@pytest.mark.parametrize("line, section", [
    ("- `Session` was removed in 2.0.", "### Changed"),      # a removal already made
    ("- `Client.open` now retries.", "### Added"),
    ("- Renamed `load` to `read`.", "### Changed"),
    ("- `Session` no longer pools.", "### Fixed"),
    ("- `Session` stopped working on Windows; fixed.", "### Fixed"),  # a bug, not an end of support
    ("- `Session` is faster in 4 places.", "### Fixed"),             # a number, not a version
    ("- `Session` keeps its default until 2.9.", "### Changed"),     # a version before the series
    ("- `Session` moved from 1.2 behaviour.", "### Changed"),
])
def test_ranked_down_takes_an_old_line_nothing_keeps_in_force(line, section):
    start = mod.series_start("3.2.1")
    match = dict(_candidate("changelog.md", 1, None, None), context_line=line, release="## [2.5.0]",
                 section=section, _sections=[section])
    assert mod.ranked_down(match, start) is True


@pytest.mark.parametrize("heading, line", [
    ("## What's Changed", "* Deprecate `Client.connect` in favour of `Client.open` by @c in https://github.com/o/r/pull/9"),
    ("### Changed", "- Deprecation: `Session` warns on use."),
    ("### Changed", "- `Client.connect` is superseded by `Client.open`."),
    ("### Changed", "- `Session` will be removed in 4.0; use `Client`."),
    ("### Deprecations and Removals", "- `Session` warns on use."),
    ("### Deprecated features", "- `Session` warns on use."),
    ("### Deprecated\n\n#### Client", "- `Client.connect` warns on use."),
    # R2-F3, the reviewer's residual.py: none holds the `deprecat` stem
    ("### Changed", "- `Client.connect` was renamed to `Client.open`; the old name stays as an alias until 4.0."),
    ("### Fixed", "- `Client.connect` renamed to `Client.open` (alias kept until 4.0)."),
    ("### ⚠ BREAKING CHANGES", "- `Session` will no longer be supported in 4.0; use `Client`."),
    ("### Fixed", "- `Client.connect` will stop working in 4.0; use `Client.open`."),
    ("### Changed", "- `Session` is obsolete; use `Client` instead."),
    ("### Fixed", "- `Client.connect` is now an alias of `Client.open`."),
    ("### Fixed", "- Support for `Session` ends in 4.0."),
    ("### ⚠ BREAKING CHANGES", "- `Session` is going away in 4.0."),
    ("### Fixed", "- `Session` is no longer supported; use `Client`."),
])
def test_cap_with_version_keeps_an_old_line_still_in_force(tmp_path, heading, line):
    """fx1 dep and sup, residual.py: main kept each of these 2.5.0 lines
    against 60 current-series mentions in another feeder, and so does
    --version."""
    exports = ["Client", "Client.connect", "Client.open", "Session"]
    provenance = tmp_path / "provenance-map.json"
    provenance.write_text(json.dumps({"entries": [{"export_name": name} for name in exports]}), encoding="utf-8")
    releases = tmp_path / "releases.md"
    releases.write_text("## v3.2.0\n\n## What's Changed\n\n"
                        + "".join(f"* `Client.open` gained option {i} by @a\n" for i in range(60)), encoding="utf-8")
    changelog = tmp_path / "changelog.md"
    changelog.write_text(f"# Changelog\n\n## [2.5.0] - 2024-09-01\n\n{heading}\n\n{line}\n", encoding="utf-8")
    out = scan_files([str(changelog), str(releases)], None, provenance=str(provenance), version="3.2.1")
    assert line in [m["context_line"] for m in out["matches"]]
    changelog.write_text(f"# Changelog\n\n## [2.5.0] - 2024-09-01\n\n### Fixed\n\n- `Client.connect` no longer hangs.\n",
                         encoding="utf-8")
    out = scan_files([str(changelog), str(releases)], None, provenance=str(provenance), version="3.2.1")
    assert "- `Client.connect` no longer hangs." not in [m["context_line"] for m in out["matches"]]


@pytest.mark.parametrize("section", ["### Deprecated", "### Removed", "### Removals"])
def test_ranked_down_spares_a_line_under_a_deprecated_or_removed_heading(section):
    start = mod.series_start("3.2.1")
    line = dict(_candidate("changelog.md", 1, None, None), release="## [2.5.0]", section=section)
    assert mod.ranked_down(line, start) is False
    assert mod.ranked_down(dict(line, section="### Changed"), start) is True
    assert mod.ranked_down(dict(line, section=None, pattern="renamed to", candidate_category="Rename"), start) is True
    assert mod.ranked_down(dict(line, section=None, pattern="deprecated", candidate_category="Deprecation"),
                           start) is False


def test_cap_with_version_puts_old_lines_after_the_current_lines_of_every_feeder():
    """R1-F3 (fx1 rr): an old release's keyword line takes only the places
    the current lines of every feeder leave, plain mentions included, and
    the old lines of several feeders still share those places in turns."""
    old = [dict(_candidate("changelog.md", i, "renamed to", "Rename"), release="## [1.0.0]") for i in range(5)]
    old_notes = [dict(_candidate("releases.md", i, "renamed to", "Rename"), release="## v1.0.0") for i in range(5)]
    mentions = [dict(_candidate("prs.md", i, None, None), release=None) for i in range(5)]
    kept, dropped = apply_cap(old + old_notes + mentions, 4, None, "3.2.1")
    assert _kept(kept) == [("prs.md", 0), ("prs.md", 1), ("prs.md", 2), ("prs.md", 3)] and dropped == 11
    kept, _ = apply_cap(old + old_notes + mentions, 9, None, "3.2.1")
    assert sorted(_kept(kept)) == sorted([("prs.md", i) for i in range(5)] + [
        ("changelog.md", 0), ("changelog.md", 1), ("releases.md", 0), ("releases.md", 1)])


def test_cap_with_version_keeps_the_skill_md_lines_after_the_current_upstream_lines_of_their_rank():
    """The compiled SKILL.md's text never outranks an upstream line of its
    rank that is not old: here a 2.5.0 deprecation keeps its place, and the
    skill's own keyword lines come before a 2.0.0 rename."""
    upstream = [dict(_candidate("changelog.md", 5, "renamed to", "Rename"), release="## [2.0.0]"),
                dict(_candidate("changelog.md", 7), release="## [2.5.0] - 2024-09-01", section="### Deprecated")]
    own = [_candidate("SKILL.md", i, "removed in", "Removal") for i in (10, 11, 12)]
    kept, dropped = apply_cap(upstream + own, 3, "SKILL.md", "3.2.1")
    assert _kept(kept) == [("changelog.md", 7), ("SKILL.md", 10), ("SKILL.md", 11)] and dropped == 2


def test_cap_with_version_keeps_a_skill_md_keyword_line_when_nothing_is_old():
    """R1-F2 (fx1 own): with nothing old upstream, the compiled SKILL.md's
    keyword line keeps its rank, ahead of 60 current plain mentions."""
    mentions = [dict(_candidate("releases.md", i, None, None), release="## v3.2.0") for i in range(60)]
    own = [dict(_candidate("SKILL.md", 10), context_line="| `Client.open(retries)` | deprecated since 3.1 [EXT:x] |")]
    kept, dropped = apply_cap(mentions + own, 50, "SKILL.md", "3.2.1")
    assert ("SKILL.md", 10) in _kept(kept) and dropped == 11


def _cap_as_main_had_it(matches, cap, skill_md_source):
    """apply_cap before --version, kept here to pin that a run without it ranks the same."""
    if cap <= 0 or len(matches) <= cap:
        return matches, 0
    order = []
    for level in (0, 1):
        by_feeder = {}
        for i, m in enumerate(matches):
            if m["source"] != skill_md_source and mod.rank(m) == level:
                by_feeder.setdefault(m["source"], []).append(i)
        order += [i for turn in itertools.zip_longest(*by_feeder.values()) for i in turn if i is not None]
        order += [i for i, m in enumerate(matches) if m["source"] == skill_md_source and mod.rank(m) == level]
    return [matches[i] for i in sorted(order[:cap])], len(matches) - cap


def test_cap_without_version_ranks_as_before_the_flag():
    rng = random.Random(1332)
    for _ in range(500):
        matches = []
        for n in range(rng.randint(0, 40)):
            source = rng.choice(["changelog.md", "releases.md", "prs.md", "SKILL.md"])
            pattern = rng.choice([None, "deprecated", "renamed to"])
            matches.append(dict(_candidate(source, n, pattern, pattern and "Rename"),
                                release=rng.choice([None, "## [1.0.0]", "## [3.2.0]"]),
                                section=rng.choice([None, "### Removed", "### Added"])))
        cap = rng.randint(0, 30)
        for version in (None, "latest"):
            assert apply_cap(matches, cap, "SKILL.md", version) == _cap_as_main_had_it(matches, cap, "SKILL.md")


@pytest.mark.parametrize("version, start", [
    ("2.3.1", (2, 0, 0)), ("v2.3.1", (2, 0, 0)), ("0.17.2", (0, 17, 0)), ("1.0", (1, 0, 0)),
    ("2.3.1-rc.1", (2, 0, 0)), ("latest", None), ("", None), (None, None),
])
def test_series_start(version, start):
    assert mod.series_start(version) == start


@pytest.mark.parametrize("release, older", [
    ("## [1.9.0] - 2020-01-01", True),   # an earlier major
    ("## [2.0.0]", False),               # the series' first release
    ("## v2.3.1", False),                 # the version itself
    ("## [3.0.0]", False),               # a later release
    ("## [Unreleased]", False),
    ("## What's Changed", False),        # no version
    ("## [v1.9.0](https://example.org/v1.9.0)", True),
    ("### Upgrading from 1.9", False),   # names a version after other words
    ("## #12: Bump libfoo from 1.1.0 to 1.2.0", False),
    (None, False),
])
def test_older_release_reads_the_heading_version(release, older):
    assert mod.older_release({"release": release}, mod.series_start("2.3.1")) is older


@pytest.mark.parametrize("release, older", [
    ("## Version 3.2.0 (2026-11-01)", True),   # a Version word
    ("## Release v3.2.0", True),
    ("## **3.2.0**", True),                   # emphasis
    ("## `v3.2.0`", True),                    # a code span
    ("## lib@3.2.0", True),                   # a package's name
    ("## @scope/lib@3.2.0", True),
    ("## lib-v3.2.0", True),
    ("## my-lib-v3.2.0", True),
    ("## Python 3.12", False),                # names a version it is not
    ("### Upgrading from 2.9", False),
    ("## Requires Node 3.1", False),
])
def test_older_release_reads_a_version_after_a_word_mark_or_package_name(release, older):
    """R1-F4: these heading shapes date a line; a heading that names a
    version after other words still does not."""
    packages = mod.package_names(["@scope/lib", "my-lib"])
    assert mod.older_release({"release": release}, mod.series_start("4.0.0"), packages) is older


@pytest.mark.parametrize("release", [
    "## typescript@5.0 required", "## @types/node@20.1 note", "## node-v18.0 support", "## python-v3.12 support",
    "## upgrade-from-v2.9", "## v1-to-v2.0 migration", "## release-v2.0", "## cli-v2.0.0", "## @scope/utils@1.4.0",
    "## [v2.0.0-to-v3.0.0 migration]",
])
def test_older_release_dates_nothing_after_another_package_name(release):
    """R2-F6: a dependency's, a sibling package's or any other name before
    a version dates no line; only the documented package's does."""
    packages = mod.package_names(["@scope/lib", "o/lib"])
    assert mod.release_version(release, packages) is None
    assert mod.older_release({"release": release}, mod.series_start("25.0.0"), packages) is False


def test_older_release_reads_a_package_name_only_when_it_is_given():
    start = mod.series_start("4.0.0")
    assert mod.older_release({"release": "## lib@3.2.0"}, start) is False
    assert mod.older_release({"release": "## lib@3.2.0"}, start, mod.package_names(["lib"])) is True
    assert mod.older_release({"release": "## LIB-v3.2.0"}, start, mod.package_names(["Lib"])) is True
    # a release-please compare link names the package after the version: the heading starts with it
    link = "## [1.4.0](https://github.com/o/r/compare/lib-v1.3.0...lib-v1.4.0) (2024-01-01)"
    assert mod.release_version(link) == (1, 4, 0)


@pytest.mark.parametrize("values, names", [
    (["consola"], {"consola"}),
    (["unjs/consola"], {"consola"}),
    (["https://github.com/unjs/consola.git"], {"consola"}),
    (["https://github.com/unjs/consola/"], {"consola"}),
    (["/home/me/src/consola"], {"consola"}),
    (["C:\\src\\consola"], {"consola"}),
    (["@Scope/Lib"], {"@scope/lib", "lib"}),
    (["", "  "], set()),
    ([".", "./"], {"."}),
    (None, set()),
])
def test_package_names(values, names):
    assert mod.package_names(values) == names


def _scan(work: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(SCRIPT_PATH), *args], cwd=work, capture_output=True, text=True,
                          encoding="utf-8", timeout=60)


@pytest.mark.parametrize("form, named", [
    (".", False), ("./", False), ("{project}", True), ("{project}/", True), ("{url}", True), ("../myproj", True),
    ("./sub", False), ("..", False), ("sub/..", False), ("{project}/sub/..", False), ("o/myproj", True), ("o/lib", False), ("https://github.com/o/myproj.git", True),
    ("https://docs.example.com/myproj/", True), ("C:\\src\\myproj", True),
])
def test_the_brief_names_the_package_as_its_source_repo_typed_did(tmp_path, form, named):
    """A folder `myproj`, a release headed `myproj@1.0.0` and one place: the line of that old release gives it up only
    when the brief's source_repo names `myproj`. --brief gives what --package gives for the same text, whatever folder
    the scan runs in and whatever the provenance map records for it."""
    project, elsewhere = tmp_path / "myproj", tmp_path / "elsewhere"
    for folder in (project / "sub", elsewhere):
        folder.mkdir(parents=True)
    releases, brief, provenance = project / "releases.md", project / "skill-brief.yaml", project / "provenance-map.json"
    releases.write_text("## myproj@1.0.0\n- `a` was renamed to `x`.\n\n## 4.1.0\n- `b` was renamed to `y`.\n", encoding="utf-8")
    source_repo = form.replace("{project}", project.as_posix()).replace("{url}", project.as_uri())
    # The map records `.` for each form of the project's own path, and a folder's name for `..`.
    provenance.write_text(json.dumps({"source_repo": "/src/myproj" if form == ".." else ".", "entries": []}), encoding="utf-8")
    call = ["--provenance", str(provenance), "--version=4.1.0", "--package=demo", "--max-candidates", "1", str(releases)]
    for text in (f"---\nname: demo\nsource_repo: '{source_repo}'\n---\n", f"\ufeffsource_repo: '{source_repo}'\n"):
        brief.write_text(text, encoding="utf-8")
        for work in (project, elsewhere):
            read, typed = _scan(work, "--brief", str(brief), *call), _scan(work, f"--package={source_repo}", *call)
            assert (read.returncode, read.stderr, read.stdout) == (0, "", typed.stdout), read.stderr
            [match] = json.loads(read.stdout)["matches"]
            assert match["context_line"] == ("- `b` was renamed to `y`." if named else "- `a` was renamed to `x`."), work


def test_the_brief_and_each_package_flag_name_the_package_together(tmp_path):
    releases, brief = tmp_path / "releases.md", tmp_path / "skill-brief.yaml"
    releases.write_text("## one@1.0.0\n- `a` was renamed to `x`.\n\n## two@1.0.0\n- `b` was renamed to `y`.\n\n## 4.1.0\n"
                        "- `c` was renamed to `z`.\n", encoding="utf-8")
    brief.write_text("source_repo: o/two\n", encoding="utf-8")
    done = _scan(tmp_path, "--version=4.1.0", "--package=one", "--brief", str(brief), "--max-candidates", "1", str(releases))
    assert [match["line_number"] for match in json.loads(done.stdout)["matches"]] == [8], done.stderr


@pytest.mark.parametrize("text", ["name: demo\n", "source_repo:\n", "source_repo: 3\n", "source_repo: [o/lib]\n", "", "- a\n"])
def test_a_brief_that_names_no_repository_adds_no_name(tmp_path, text):
    brief = tmp_path / "skill-brief.yaml"
    brief.write_text(text, encoding="utf-8")
    assert mod.brief_source_repo(str(brief)) == ""


def test_a_brief_that_cannot_be_read_is_one_error_line(tmp_path):
    changelog = tmp_path / "changelog.md"
    changelog.write_text("- `a` was renamed to `x`.\n", encoding="utf-8")
    (tmp_path / "bytes.yaml").write_bytes(b"source_repo: \xff\n")
    (tmp_path / "broken.yaml").write_text("source_repo: [\n", encoding="utf-8")
    for name in ("missing.yaml", "bytes.yaml", "broken.yaml"):
        done = _scan(tmp_path, "--brief", name, str(changelog))
        assert (done.returncode, done.stdout) == (1, ""), name
        [line] = done.stderr.splitlines()
        assert line.startswith(f"error: cannot read --brief {name}: ")


def test_a_brief_without_the_shared_reader_names_the_missing_script(tmp_path, monkeypatch):
    monkeypatch.setattr(mod, "SHARED_SCRIPTS", tmp_path)
    with pytest.raises(ValueError, match="skf-resolve-authoritative-files.py not found in "):
        mod.brief_source_repo(str(tmp_path / "skill-brief.yaml"))


def test_cli_package_flag_dates_a_release_under_the_package_name(tmp_path):
    lines = ["# Changelog", "", "## lib@3.2.0", "", "### Added", "", "- `Client.reconnect` now retries.", ""]
    for i in range(60):
        lines += [f"## lib@1.{i}.0", "", f"- helper_{i} was renamed to tool_{i}.", ""]
    changelog = tmp_path / "changelog.md"
    changelog.write_text("\n".join(lines) + "\n", encoding="utf-8")
    provenance = tmp_path / "provenance-map.json"
    provenance.write_text(json.dumps({"entries": [{"export_name": "Client.reconnect"}]}), encoding="utf-8")
    base = [sys.executable, str(SCRIPT_PATH), "--provenance", str(provenance), "--version", "3.2.0", str(changelog)]
    for extra, kept in (([], False), (["--package", "o/lib"], True), (["--package", "other"], False)):
        out = json.loads(subprocess.run(base + extra, capture_output=True, text=True, check=True).stdout)
        assert any(m["line_number"] == 7 for m in out["matches"]) is kept


# --------------------------------------------------------------------------
# Every line is read in linear time: no pattern backtracks over a long run
# --------------------------------------------------------------------------

# The regexes these helpers replaced, kept here to prove the rewrite reads every heading the same.
OLD_HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
OLD_HEADING_MARKS = re.compile(r"^[\W_]+|[\W_]+$")


def test_heading_words_and_strip_marks_read_every_heading_as_the_old_patterns():
    rng = random.Random(1332)
    alphabet = ["#", " ", "\t", "a", "B", "1", "_", "*", "[", "]", ":", "!", "-", "é", "⚠", "\u00a0", "`"]
    for _ in range(20000):
        line = "".join(rng.choice(alphabet) for _ in range(rng.randint(0, 14)))
        old, new = OLD_HEADING.match(line), mod._HEADING.match(line)
        assert bool(old) == bool(new), line
        if old:
            assert mod.heading_words(new) == old.group(2), line
        assert mod.strip_marks(line) == OLD_HEADING_MARKS.sub("", line), line


def _seconds(call) -> float:
    started = time.perf_counter()
    call()
    return time.perf_counter() - started


@pytest.mark.parametrize("line", [
    "See [" + " " * 20000 + "x",       # R2-F1: an unclosed link
    "See **" + " " * 20000 + "x",
    "See __" + " " * 20000 + "x",
    "[" * 20000 + "x",
    "**a](" * 4000 + "x",
    "`y`a" * 2500,                     # R3-F2: many code spans, many words
])
def test_an_unclosed_name_mark_is_read_in_linear_time(line):
    """R2-F1: the link and bold patterns backtracked cubically on an
    unclosed mark (17 s for 3,000 spaces); each line now takes
    milliseconds, so a second is a wide margin. R3-F2: the code span
    around each word was looked for in every span (0.9 s for 10,000
    characters); bisect now finds it."""
    assert _seconds(lambda: mod.named_exports(line, frozenset({"x", "Session"}))) < 1


@pytest.mark.parametrize("heading", [
    "## " + "_" * 20000 + "x 1.0",       # R2-F2
    "## " + "*_`[" * 5000 + "x 1.0",
    "## " + "a-" * 10000 + "x 1.0",
    "## @" + "a" * 20000 + "x 1.0",
    "# a" + " " * 20000 + "b",          # the heading pattern itself
    "## " + "!" * 20000 + "x",
])
def test_a_long_heading_is_read_in_linear_time(heading):
    """R2-F2: the release pattern backtracked cubically on a long run of
    marks (21 s for 1,200 underscores); dating, heading and mark reads now
    take milliseconds."""
    packages = mod.package_names(["lib"])
    assert _seconds(lambda: (mod.release_version(heading, packages), mod.strip_marks(heading),
                             mod.change_section(heading), mod._HEADING.match(heading))) < 1


def test_a_long_line_is_scanned_in_linear_time(tmp_path):
    """R2-F1 and R2-F2 end to end: the reviewer's lines, ten times longer,
    through scan_files with --provenance, --version and a cap of 1."""
    provenance = tmp_path / "provenance-map.json"
    provenance.write_text(json.dumps({"entries": [{"export_name": "Client.open"}]}), encoding="utf-8")
    prs = tmp_path / "prs.md"
    prs.write_text("## #1: Fix\n\nSee [" + " " * 30000 + "x\n- `Client.open` is deprecated.\n", encoding="utf-8")
    releases = tmp_path / "releases.md"
    releases.write_text("## v3.2.0\n\n## " + "_" * 12000 + "x 1.0\n"
                        + "".join(f"- `Client.open` gained option {i}.\n" for i in range(4)), encoding="utf-8")
    assert _seconds(lambda: scan_files([str(prs), str(releases)], None, provenance=str(provenance),
                                       version="3.2.1", max_candidates=1)) < 1


def _named_exports_by_scan(line, exports, plain_words=False):
    """named_exports as it read before R3-F2, checking every code span for
    each word, to prove the bisect reads every line the same."""
    code = [m.span() for m in mod._CODE_SPAN.finditer(line)]
    names = {mod._bare_span(line, *m.span(group)) for m in mod._NAME_SPAN.finditer(line) for group in (1, 2, 3)
             if m.group(group)}
    found = set()
    for match in mod._IDENTIFIER.finditer(line):
        token = match.group()
        if not plain_words and "." not in token and mod._PLAIN_WORD.fullmatch(token):
            marked = match.span() in names or any(start < match.start() and match.end() < end for start, end in code)
            if not marked and not mod._CALL.match(line, match.end()):
                continue
        for name in (token, *token.split(".")):
            if name in exports:
                found.add(name)
    return sorted(found)


def test_named_exports_finds_a_code_span_as_the_scan_of_every_span_did():
    rng = random.Random(3)
    alphabet = ["`", "`", "Session", "parse", "Client.open", " ", "(", "**", "[", "](u)", "x", "_"]
    exports = frozenset({"Session", "parse", "Client.open", "open", "x"})
    for _ in range(20000):
        line = "".join(rng.choice(alphabet) for _ in range(rng.randint(0, 12)))
        assert mod.named_exports(line, exports) == _named_exports_by_scan(line, exports), line


# A run of more digits than int() reads (4,300) after a version's dot.
LONG_DIGITS = "1" * 5000


def test_a_version_part_longer_than_nine_digits_is_no_version():
    """R3-F1: int() raised on a version part over 4,300 digits and ended
    the scan. A part over 9 digits now names no version; 9 still does."""
    start = (7, 0, 0)
    assert mod.release_version("## 1." + LONG_DIGITS) is None
    assert mod.release_version("## v6." + LONG_DIGITS) is None
    assert mod.release_version("## " + LONG_DIGITS + ".0") is None
    assert mod.release_version("## 1234567890.0") is None
    assert mod.release_version("## 123456789.1") == (123456789, 1, 0)
    assert mod.names_a_series_version("as in v" + LONG_DIGITS, start) is False
    assert mod.names_a_series_version("removed in 1." + LONG_DIGITS, start) is False
    assert mod.names_a_series_version("kept until 1234567890.0", start) is False
    assert mod.names_a_series_version("kept until 123456789.0", start) is True
    assert mod.series_start(LONG_DIGITS + ".0") is None
    assert mod.series_start("v8." + LONG_DIGITS) is None


@pytest.mark.parametrize("where", ["line", "heading"])
def test_a_long_version_number_does_not_stop_the_scan(tmp_path, where):
    """R3-F1 end to end: a 5,000-digit version on an old candidate's line or
    in its release heading, through the CLI with --version and a cap below
    the pool, which ranks every old line. The scan exits 0 with its JSON."""
    lines = ["# Changelog", "", "## 3.2.0", "", "- `Client.open` gained a timeout.", ""]
    lines += ["## 1.0.0", ""] + [f"- `Client.open` was renamed, step {i}." for i in range(4)] + [""]
    if where == "line":
        lines += ["## 1.1.0", "", "- `Client.open` behaviour documented, as in v" + LONG_DIGITS + ".", ""]
    else:
        lines += ["## 1." + LONG_DIGITS, "", "- `Client.open` was renamed again.", ""]
    changelog = tmp_path / "changelog.md"
    changelog.write_text("\n".join(lines) + "\n", encoding="utf-8")
    provenance = tmp_path / "provenance-map.json"
    provenance.write_text(json.dumps({"entries": [{"export_name": "Client.open"}]}), encoding="utf-8")
    run = subprocess.run([sys.executable, str(SCRIPT_PATH), "--provenance", str(provenance), "--version", "3.2.1",
                          "--max-candidates", "2", str(changelog)], capture_output=True, text=True)
    assert run.returncode == 0, run.stderr
    out = json.loads(run.stdout)
    assert out["match_count"] == 2 and out["capped_count"] == 4
    assert out["matches"][0]["line_number"] == 5


def test_older_release_below_1_0_reads_the_minor_version():
    start = mod.series_start("0.17.2")
    assert mod.older_release({"release": "## 0.16.4"}, start) is True
    assert mod.older_release({"release": "## 0.17.0"}, start) is False


def test_cap_with_version_keeps_the_skill_md_lines_after_upstream_lines_of_their_rank():
    matches = _cap_fixture()
    kept, _ = apply_cap(matches, 8, "SKILL.md", "2.3.1")
    assert {m["source"] for m in kept} == {"changelog.md", "releases.md"}


def test_cap_without_a_series_in_the_version_is_the_plain_cap():
    matches = _old_keywords_and_a_current_mention()
    assert apply_cap(matches, 50, None, "latest") == apply_cap(matches, 50, None)


def test_cap_at_or_above_total_is_a_no_op():
    matches = _cap_fixture()
    kept, dropped = apply_cap(matches, len(matches), "SKILL.md")
    assert dropped == 0
    assert kept == matches


# --------------------------------------------------------------------------
# scan_files — missing/empty skip + scanned list
# --------------------------------------------------------------------------


def test_scan_files_skips_missing_and_empty(tmp_path):
    good = tmp_path / "evidence-report.md"
    good.write_text("thing removed in v9\n", encoding="utf-8")
    empty = tmp_path / "empty.md"
    empty.write_text("   \n", encoding="utf-8")
    missing = tmp_path / "nope.md"
    out = scan_files([str(good), str(empty), str(missing)], None)
    assert out["scanned"] == [str(good)]
    assert out["match_count"] == 1
    assert out["matches"][0]["pattern"] == "removed in"


def test_scan_files_skips_the_issue_feeders(tmp_path):
    """#1145: an issue is a report anyone can open, never the project's own
    announcement, so its lines take no place under the cap: the helper skips
    issues.md and targeted-issues.md and names them, instead of the step
    dropping their candidates by filename after the cap."""
    temporal = tmp_path / ".skf-temporal"
    temporal.mkdir()
    (temporal / "changelog.md").write_text("- `old` deprecated in 2.0\n", encoding="utf-8")
    (temporal / "issues.md").write_text("## #1: `old` deprecated warning is noisy\n", encoding="utf-8")
    (temporal / "targeted-issues.md").write_text("## #2: BREAKING change in `old`?\n", encoding="utf-8")
    missing = temporal / "nope" / "issues.md"
    (tmp_path / "empty").mkdir()
    empty = tmp_path / "empty" / "targeted-issues.md"
    empty.write_text("\n", encoding="utf-8")
    feeders = [str(temporal / "targeted-issues.md"), str(temporal / "changelog.md"), str(missing),
               str(temporal / "issues.md"), str(empty)]
    out = scan_files(feeders, None)
    assert out["scanned"] == [str(temporal / "changelog.md")]
    assert out["scanned_skipped"] == [str(temporal / "targeted-issues.md"), str(temporal / "issues.md")]
    assert [Path(m["source"]).name for m in out["matches"]] == ["changelog.md"]
    assert out["match_count"] == 1


def test_scan_files_never_skips_the_skill_md_feeder(tmp_path):
    skill = tmp_path / "issues.md"
    skill.write_text("# Skill\n\n- `foo()` is replaced by `bar()`\n", encoding="utf-8")
    out = scan_files([], str(skill))
    assert out["scanned"] == [str(skill)] and out["scanned_skipped"] == []
    assert out["match_count"] == 1


def test_scan_files_applies_exclusion_end_to_end(tmp_path):
    skill = tmp_path / "SKILL.md"
    skill.write_text(SKILL_MD, encoding="utf-8")
    out = scan_files([], str(skill))
    lines = {m["line_number"] for m in out["matches"]}
    assert out["excluded_count"] == 2
    assert 4 in lines and 11 in lines
    assert 7 not in lines and 8 not in lines
    assert out["scanned"] == [str(skill)]


def test_scan_files_counts_both_exclusion_windows(tmp_path):
    """excluded_count is the combined frontmatter + §4b total."""
    skill = tmp_path / "SKILL.md"
    skill.write_text(
        "---\n"  # 1
        "description: the only breaking change is internal\n"  # 2 → frontmatter
        "---\n"  # 3
        "\n"
        "## Migration & Deprecation Warnings\n"  # 5
        "- bar deprecated since v3\n"  # 6 → §4b
        "\n"
        "## API\n"  # 8
        "foo was removed in v2\n",  # 9 → kept
        encoding="utf-8",
    )
    out = scan_files([], str(skill))
    # 2 from the description line ("breaking change" + "BREAKING"), 1 from §4b.
    assert out["excluded_count"] == 3
    assert [m["line_number"] for m in out["matches"]] == [9]


def test_scan_files_collapses_and_caps(tmp_path):
    changelog = tmp_path / "changelog.md"
    # 80 distinct deprecations + 40 verbatim restatements of one of them.
    lines = [f"v{i}: api_{i} deprecated" for i in range(80)]
    lines += ["v0: api_0 deprecated"] * 40
    changelog.write_text("\n".join(lines) + "\n", encoding="utf-8")

    out = scan_files([str(changelog)], None)
    assert out["cap"] == DEFAULT_MAX_CANDIDATES
    assert out["deduped_count"] == 40  # the restatements collapse away
    assert out["capped_count"] == 80 - DEFAULT_MAX_CANDIDATES
    assert out["match_count"] == DEFAULT_MAX_CANDIDATES
    assert len(out["matches"]) == DEFAULT_MAX_CANDIDATES
    assert out["matches"][0]["occurrences"] == 41  # 1 original + 40 restatements

    unlimited = scan_files([str(changelog)], None, max_candidates=0)
    assert unlimited["capped_count"] == 0
    assert unlimited["match_count"] == 80


def test_scan_files_hands_over_more_candidates_than_blocks(tmp_path):
    """The judgment pass keeps at most 10 corrections, so the pool it reviews
    must be larger: a feeder with 30 distinct keyword lines hands over all 30."""
    changelog = tmp_path / "changelog.md"
    changelog.write_text("".join(f"- api_{i} deprecated\n" for i in range(30)), encoding="utf-8")
    out = scan_files([str(changelog)], None)
    assert DEFAULT_MAX_CANDIDATES > 10
    assert (out["match_count"], out["capped_count"]) == (30, 0)


def test_scan_files_caps_the_skill_md_lines_before_upstream_lines(tmp_path):
    """End to end: when the pool overflows, the compiled SKILL.md's body lines
    (scanned last) are the ones left out, and every upstream feeder keeps a share."""
    changelog = tmp_path / "changelog.md"
    changelog.write_text("".join(f"- api_{i} deprecated\n" for i in range(6)), encoding="utf-8")
    releases = tmp_path / "releases.md"
    releases.write_text("## v2.0.0\n- old_a renamed to new_a\n", encoding="utf-8")
    skill = tmp_path / "SKILL.md"
    skill.write_text("# Skill\n\n## API\n- `foo()` is replaced by `bar()`\n", encoding="utf-8")

    out = scan_files([str(changelog), str(releases)], str(skill), max_candidates=4)
    assert out["capped_count"] == 4
    assert [Path(m["source"]).name for m in out["matches"]] == [
        "changelog.md", "changelog.md", "changelog.md", "releases.md",
    ]


def test_scan_files_unique_matches_report_single_occurrence(tmp_path):
    feeder = tmp_path / "evidence-report.md"
    feeder.write_text("thing removed in v9\n", encoding="utf-8")
    out = scan_files([str(feeder)], None)
    assert out["deduped_count"] == 0
    assert out["capped_count"] == 0
    assert out["matches"][0]["occurrences"] == 1
    assert out["matches"][0]["duplicate_of"] == []


# --------------------------------------------------------------------------
# CLI (subprocess) — exit codes + JSON on stdout
# --------------------------------------------------------------------------


def _run(args):
    return subprocess.run(
        [sys.executable, str(SCRIPT_PATH), *args],
        capture_output=True,
        text=True,
    )


def test_cli_emits_json(tmp_path):
    feeder = tmp_path / "provenance-map.json"
    feeder.write_text('{"note": "api migration required now"}\n', encoding="utf-8")
    proc = _run([str(feeder)])
    assert proc.returncode == 0
    data = json.loads(proc.stdout)
    assert data["match_count"] == 1
    assert data["matches"][0]["candidate_category"] == "Migration"


def test_cli_hands_over_the_reproduced_lines_as_candidates(tmp_path):
    """The #582 reproduction: both lines hold a keyword and come back as
    `Breaking change` candidates, for step 5c's judgment pass to drop. No
    record carries the old `category` field, which read as a verdict."""
    changelog = tmp_path / "CHANGELOG.md"
    changelog.write_text(
        "- No breaking changes in this release.\n- Non-breaking: `parse()` accepts a Path.\n",
        encoding="utf-8",
    )
    proc = _run([str(changelog)])
    assert proc.returncode == 0
    data = json.loads(proc.stdout)
    assert sorted(m["line_number"] for m in data["matches"]) == [1, 2]
    assert {m["candidate_category"] for m in data["matches"]} == {"Breaking change"}
    assert all("category" not in m for m in data["matches"])


def test_cli_zero_matches_is_success(tmp_path):
    feeder = tmp_path / "clean.md"
    feeder.write_text("all current, nothing to correct\n", encoding="utf-8")
    proc = _run([str(feeder)])
    assert proc.returncode == 0
    assert json.loads(proc.stdout)["match_count"] == 0


def test_cli_no_args_exits_1():
    proc = _run([])
    assert proc.returncode == 1


def test_cli_max_candidates_flag(tmp_path):
    feeder = tmp_path / "changelog.md"
    feeder.write_text(
        "".join(f"v{i}: api_{i} deprecated\n" for i in range(5)), encoding="utf-8"
    )
    proc = _run(["--max-candidates", "2", str(feeder)])
    assert proc.returncode == 0
    data = json.loads(proc.stdout)
    assert data["cap"] == 2
    assert data["match_count"] == 2
    assert data["capped_count"] == 3


def test_cli_provenance_flag_adds_the_export_mentions(tmp_path):
    changelog = tmp_path / "changelog.md"
    changelog.write_bytes(KEEP_A_CHANGELOG.encode("utf-8"))
    provenance = tmp_path / "provenance-map.json"
    provenance.write_text(json.dumps({"entries": [{"export_name": n} for n in sorted(SAMPLE_EXPORTS)]}),
                          encoding="utf-8")
    proc = _run(["--provenance", str(provenance), str(changelog)])
    assert proc.returncode == 0
    data = json.loads(proc.stdout)
    assert [m["line_number"] for m in data["matches"]] == [7, 8, 11, 14]
    assert data["exports_known"] == 6


def test_cli_version_flag_ranks_old_releases_lower(tmp_path):
    lines = ["# Changelog", "", "## [3.2.0]", "", "### Added", "", "- `Client.reconnect` now retries.", ""]
    for i in range(60):
        lines += [f"## [1.{i}.0]", "", f"- helper_{i} was renamed to tool_{i}.", ""]
    changelog = tmp_path / "changelog.md"
    changelog.write_text("\n".join(lines) + "\n", encoding="utf-8")
    provenance = tmp_path / "provenance-map.json"
    provenance.write_text(json.dumps({"entries": [{"export_name": "Client.reconnect"}]}), encoding="utf-8")
    base = [sys.executable, str(SCRIPT_PATH), "--provenance", str(provenance), str(changelog)]
    for extra, kept in (([], False), (["--version", "3.2.0"], True)):
        out = json.loads(subprocess.run(base + extra, capture_output=True, text=True, check=True).stdout)
        assert (out["match_count"], any(m["line_number"] == 7 for m in out["matches"])) == (50, kept)


def test_cli_default_cap_is_the_candidate_pool(tmp_path):
    feeder = tmp_path / "changelog.md"
    feeder.write_text("api_0 deprecated\n", encoding="utf-8")
    proc = _run([str(feeder)])
    assert proc.returncode == 0
    assert json.loads(proc.stdout)["cap"] == DEFAULT_MAX_CANDIDATES == 50


RARE_SEPARATORS = [  # what str.splitlines() also ends a line at, and no editor does
    "\x0b", "\x0c", "\x1c", "\x1d", "\x1e", "\x85", "\u2028", "\u2029"]


@pytest.mark.parametrize("sep", RARE_SEPARATORS, ids=ascii)
def test_a_rare_separator_moves_no_line_number(sep):
    text = f"---\nname: a{sep}---\nversion: 1\n---\nx{sep}y\n## Migration & Deprecation Warnings\n\n`run` is deprecated.\n"
    plain = text.replace(sep, " ")
    assert [m["line_number"] for m in scan_text(text, "SKILL.md")] == [
        m["line_number"] for m in scan_text(plain, "SKILL.md")] != []
    assert mod.frontmatter_range(text) == (1, 4)
    assert migration_section_range(text) == migration_section_range(plain) is not None


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-v"]))
