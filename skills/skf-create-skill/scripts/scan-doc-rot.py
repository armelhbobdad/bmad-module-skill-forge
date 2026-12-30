#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = ["pyyaml"]
# ///
"""Doc-rot correction-candidate scan (step-doc-rot.md §2).

Step 5c writes a `## CORRECTION` block for each live upstream correction to an
export the compiled skill documents. This helper finds the candidates: it
walks the resolved feeder artifacts, matches every line against the fixed
13-row keyword table with case-insensitive substring containment (no regex,
no semantics), and emits each hit with the kind of change its keyword
suggests (`candidate_category`), a ranking hint. A keyword is not a
correction: "No breaking changes in this release" holds one, and so do a pull
request template checkbox and a bug fix that mentions a deprecation warning.
Nor is every correction worded with one: a Keep a Changelog "### Removed"
bullet that names `Client.close_all`, or "Renamed `load` to `read`", holds
none. So with --provenance (the staged provenance map), a line of the
project's own announcements (the temporal feeder's changelog.md,
releases.md and prs.md) that names an export the map lists is a candidate
too. An export whose name reads as a plain word (`Session`) counts only
where the line marks it as a name (backticks, a link's or bold text that is
the name alone, as in `**Session:**` or `**[Session](url)**`, a call such
as `Session(` but not `Session (#12)`),
announces a change (a keyword, a change verb as in
"Deprecate Session", or a change section above it), is code, or is a
heading that is the name: "Session handling changed" uses the word. Every
candidate carries the nearest headings above it: `release`, the nearest one
naming a version (`## [2.3.0] - 2024-05-01`, `## v2.3.0`), and `section`,
the nearest one under that (`### Removed`). A release ends at the next
heading above its level (fewer `#`s) that names no version, and at a pull
request's heading in prs.md (`## #11: Rename Client`, never a release
itself, even when its title names versions): the lines under either have
no release. A
heading of the release's own level does not end it, since GitHub's release
notes open with `## What's Changed`. The step's judgment pass decides
which candidates are live corrections, then caps the blocks at 10. Running the scan here (instead of in-prompt) keeps
the candidate list identical for identical feeders: the model never
hand-greps multi-KB artifacts.

Before it returns, the script drops matches that land inside the compiled
SKILL.md's own YAML frontmatter or its own `## Migration & Deprecation
Warnings` section (both are self-authored: compile §2 wrote the frontmatter
`description` and compile §4b wrote the migration bullets, so re-emitting
either would be circular), and then bounds what survives. The section is
found by that exact level-2 heading only: one in another case, or with more
text after it, opens no excluded window.

Bounding matters because the temporal feeder is a verbatim upstream dump
(changelog, release notes, issue and pull request bodies), so an unbounded
run can hand the judgment pass hundreds of "breaking" and "deprecated" lines.
Two deterministic bounds run after the exclusions: duplicate collapse (same
candidate category + same normalized line text) and a cap on the candidate
pool. Keyword hits, and export mentions under a change section, come first;
a plain export mention (an "### Added" bullet) gets only the places left. A
change section is a heading whose whole text is a change name (Keep a
Changelog's `### Deprecated`, `### Removed` and `### Changed`, `## Breaking
Changes`, `## Migration Guide`), never one with such a word inside it:
GitHub's generated `## What's Changed` and a pull request template's
`## Type of change` head every line of their feeder. Within each of those two
ranks the feeders share the cap in turns, so a years-deep changelog cannot
crowd out the release notes, and the compiled SKILL.md's own lines of a rank
come after every other feeder's lines of that rank, so the skill's own text
never outranks an upstream line of the same rank. With --version (the version
the skill documents), the upstream candidates whose `release` starts with a
version older than that version's release series (below 2.0.0 for 2.3.1,
below 0.17.0 for 0.17.2) take only the places every other candidate leaves,
keyword lines first: an old release's line is mostly history the extracted
API already reflects, while a line of the skill's own series may be the live
change. A line that may still be in force keeps its rank: a deprecation or
a supersession, a line with the `deprecat` stem, a removal still to come ("will be removed in 4.0"), an alias or shim kept, an end of
support ("no longer supported", "will stop working", "obsolete"), a line
that names a release of the series or a later one as when a change lands
("alias kept until 4.0", "in v8"), and a line under a heading that names a
deprecation or a removal (`### Deprecated`, `### Deprecations and Removals`,
or one nested under them). Only a heading that starts with its version
(after a `Version` word, marks, or the documented package's name that
--package gives, as in `## lib@2.3.0`) dates a line for this:
`### Upgrading from 2.9`, `## Python 3.12` and `## typescript@5.0 required`
do not. Every pattern here reads a line in linear time: a heading's closing
`#`s, its marks and its version are read with string code or anchored
patterns, and the link and bold patterns stop at the next mark, so a long
crafted line in a pull request body cannot stall the scan. Nor can a crafted
number stop it: no version part longer than 9 digits is read, so the
version ends before one (a line's `until v4.1234567890` names v4, a
heading's `1.2.1234567890` is 1.2), and there is none when it is the first
part, or the minor part of a release heading, which needs both.
Nothing is silently destroyed: a collapsed record carries `occurrences` and
`duplicate_of`, and the counts of what was collapsed and capped are reported
so the step can log them.

CLI usage:
  uv run scan-doc-rot.py --skill-md <staged SKILL.md> [--provenance <map>] [--brief <skill-brief.yaml>] [FEEDER ...]
  uv run scan-doc-rot.py --feeder evidence-report.md --feeder provenance-map.json

  --skill-md         the compiled/staged SKILL.md feeder (feeder #4); matches
                     inside its YAML frontmatter or its `## Migration &
                     Deprecation Warnings` section (that exact heading only)
                     are excluded, and its other candidates come last when
                     the pool is capped. It is also scanned like any other
                     feeder.
  FEEDER             any other feeder artifact (evidence-report.md,
                     provenance-map.json, temporal-context files). Repeatable
                     positionally or via --feeder.
  --provenance       the staged provenance-map.json: its entries[].export_name
                     values are the exports a changelog.md, releases.md or
                     prs.md line may name (`default` aside). Missing, empty or
                     unreadable: no export is known, as without the flag.
  --max-candidates   cap on emitted candidates (default 50). 0 or negative
                     means unlimited.
  --version          the version the skill documents (`2.3.1`, `v0.17.2`):
                     when the pool is capped, an upstream candidate under a
                     release heading that starts with a version older than
                     its release series (the same major version, or the
                     same minor version below 1.0.0) takes only the places
                     the others leave, unless it may still be in force (a
                     deprecation, supersession, removal still to come, alias
                     kept or end of support, a line naming a release of the
                     series or a later one, or a line under a heading
                     naming a deprecation or a removal). Unreleased, a
                     later release and no release are not older. A value
                     with no `major.minor` changes nothing, as without the
                     flag.
  --package          the documented package's name or its repository
                     (`owner/repo`, a URL, a folder), repeatable: a release
                     heading that starts with that name before its version
                     (`lib@2.3.0`, `@scope/lib@2.3.0`, `lib-v2.3.0`) is
                     dated for --version. Without it, or under another name
                     (`typescript@5.0`), such a heading dates nothing.
  --brief            the skill brief: its source_repo counts as one more
                     --package, as the brief writes it (`.`, the project itself,
                     names none), so no command holds it. A brief that names
                     no repository adds nothing.

  Missing or empty files are skipped silently (not an error), matching §1's
  "attempt to load; if it does not exist or is empty, skip it."

  A feeder (positional or --feeder, never --skill-md) named issues.md or
  targeted-issues.md is not scanned: it holds reports anyone can open, never
  the project's own announcement of a change, so its lines would only take
  places under the cap. One that exists and is non-empty is listed in
  `scanned_skipped`; a missing or empty one is skipped silently as above.

Output (stdout, one object):
  {
    "scanned": ["<path>", ...],        # feeders that existed and were non-empty
    "scanned_skipped": ["<path>", ...],  # issue feeders left unscanned, in the given order
    "matches": [                        # the candidates step 5c's judgment pass reviews
      {"source": "<path>", "pattern": "deprecated" | null,  # null: an export mention
       "candidate_category": "Deprecation" | null,
       "context_line": "<line text>", "line_number": <1-indexed int>,
       "exports": ["<export_name>", ...],  # the known exports the line names
       "release": "<heading>" | null,     # nearest heading above naming a version
       "section": "<heading>" | null,     # nearest heading below that one
       "occurrences": <int>,            # 1 unless duplicates collapsed into this record
       "duplicate_of": [{"source": "<path>", "line_number": <int>}, ...]},
      ...
    ],
    "match_count": <int>,               # len(matches), after exclusions/collapse/cap
    "excluded_count": <int>,            # SKILL.md matches dropped (frontmatter + §4b)
    "deduped_count": <int>,             # matches collapsed into a surviving record
    "capped_count": <int>,              # candidates dropped because the cap was reached
    "cap": <int>,                       # effective cap (0 = unlimited)
    "exports_known": <int>              # export names --provenance gave
  }

Exit codes:
  0: scan emitted successfully (including the zero-match case)
  1: invalid arguments (no feeders supplied), or a --brief that cannot be read
     or parsed
"""

from __future__ import annotations

import argparse
import bisect
import importlib.util
import itertools
import json
import re
import sys
from pathlib import Path

# Shipped scripts are consumer files, not a place for interpreter caches.
sys.dont_write_bytecode = True

# SKF's shared scripts: this skill's folder and bmod-skf/ sit side by side, in an agent skills folder as in the repository.
SHARED_SCRIPTS = Path(__file__).resolve().parent.parent.parent / "bmod-skf" / "scripts"

# Fixed keyword table: (pattern, candidate_category). A hit makes the line a
# candidate for step-doc-rot.md §2's judgment pass, never a correction by itself.
# Order is the table order; scanning is per-pattern so overlapping patterns
# (e.g. "deprecated" ⊂ "@deprecated") each record their own hit, exactly as the
# 13-row table enumerates them.
PATTERN_TABLE: list[tuple[str, str]] = [
    ("deprecated", "Deprecation"),
    ("@deprecated", "Deprecation"),
    ("breaking change", "Breaking change"),
    ("BREAKING", "Breaking change"),
    ("removed in", "Removal"),
    ("was removed", "Removal"),
    ("renamed to", "Rename"),
    ("renamed from", "Rename"),
    ("superseded by", "Supersession"),
    ("replaced by", "Supersession"),
    ("no longer supported", "End of life"),
    ("migration required", "Migration"),
    ("signature changed", "Signature change"),
]

# The compiled SKILL.md's own Section 4b heading: the one compile-assembly-rules.md
# has create-skill emit verbatim, read as skf-shard-body.py and Test Skill's
# Section 4b rule read it (level 2, exact text and case, nothing after it), so a
# section under any other heading is not excluded.
_MIGRATION_HEADING = re.compile(r"^\s*##\s+Migration & Deprecation Warnings\s*$")

# The temporal feeder files that carry the project's own announcements: a line
# of one that names a known export is a candidate.
EXPORT_FEEDERS = frozenset({"changelog.md", "releases.md", "prs.md"})
# The temporal feeder files that hold reports anyone can open, never the
# project's own announcement of a change: they are not scanned, so their lines
# take no place under the cap, and are listed in `scanned_skipped`.
SKIPPED_FEEDERS = frozenset({"issues.md", "targeted-issues.md"})
# An export name too common to mean the export when a line says it.
IGNORED_EXPORT_NAMES = frozenset({"default"})
# A heading line: its `#`s and its text. heading_words strips the closing
# `#`s and the whitespace around them with string code, so no heading backtracks.
_HEADING = re.compile(r"^(#{1,6})\s+(.*)$")
_FENCE = re.compile(r"^\s*(```|~~~)")
# A heading that names a release: a version (`[2.3.0]`, `v2.3.0`, `2.3`) or Unreleased.
_RELEASE_HEADING = re.compile(r"\bv?\d+\.\d+|\bunreleased\b", re.IGNORECASE)
# A pull request's heading, as skf-fetch-temporal.py writes each one in prs.md:
# `## #11: Rename Client`. In prs.md it ends a release and never starts one: a
# version in its title (`Bump libfoo from 5.1.0 to 5.2.0`) is no release of the
# project. Elsewhere `## #12` is an ordinary heading.
_PR_HEADING = re.compile(r"#\d+\b")
PR_FEEDER = "prs.md"
# A change section: a heading whose whole text, its marks stripped, is one of
# these names. Its export mentions rank with the keyword hits.
_CHANGE_SECTION = re.compile(
    r"deprecated|deprecations?|removed|removals?|changed|breaking(?: changes?)?|migrations?(?: guide)?",
    re.IGNORECASE,
)
# A heading above a line, within its release, that keeps the line's rank for
# an old release (ranked_down): a deprecation from any release can still be in
# force, and so can a removal announced for a later one. `### Deprecated`,
# `### Deprecations and Removals`, `## Upcoming removals`, and a `#### Client`
# nested under `### Deprecated` all keep it.
_KEPT_HEADING = re.compile(r"deprecat|remov(?:al|ed)", re.IGNORECASE)
# A line that keeps its rank whatever heading it is under: one that holds the
# `deprecat` stem ("Deprecate Session in favour of Client"), announces a
# removal still to come ("will be removed in 4.0", "scheduled for removal"),
# keeps an old name working ("stays as an alias", "a compatibility shim",
# "for backwards compatibility") or ends one's support ("no longer
# supported", "will stop working", "obsolete", "end of life").
_IN_FORCE_LINE = re.compile(
    r"deprecat|\b(?:will|shall) (?:be )?(?:remov|drop|delet)|\bto be (?:remov|drop|delet)"
    r"|\b(?:scheduled|slated|planned|marked) for (?:removal|deletion)|\bpending removal"
    r"|\balias(?:e[sd])?\b|\bshims?\b|\bbackwards?[- ]compat|\bfor compat(?:ibility)?\b"
    r"|\bno longer (?:be )?supported|\bstops? working|\bobsolete|\bend[- ]of[- ]life\b",
    re.IGNORECASE,
)
# A version a line names after a word that says when a change lands: "until
# 4.0", "in v8", "from version 4", "as of 4.1.0". A bare number with no `v`,
# `version` or minor version ("in 4 places") names none. An old line that
# names one of the skill's release series or later keeps its rank: it
# announces a change still to come when its release was made. Each part of
# the version is 9 digits at most, as _VERSION_PART explains.
_NAMED_VERSION = re.compile(
    r"\b(?:until|till|in|from|before|after|as of)\s+(version\s+|v)?(\d{1,9})(?!\d)"
    r"(?:\.(\d{1,9})(?!\d))?(?:\.(\d{1,9})(?!\d))?",
    re.IGNORECASE,
)
# Candidate categories that keep their rank for an old release: what they
# announce stays in force after the release that announced it.
IN_FORCE_CATEGORIES = frozenset({"Deprecation", "Supersession", "End of life"})
_IDENTIFIER = re.compile(r"[A-Za-z_$][\w$]*(?:\.[A-Za-z_$][\w$]*)*")
# An export name that reads as a plain word (letters only, no inner capital:
# `Session`, `parse`), which prose uses as the word as often as for the export.
_PLAIN_WORD = re.compile(r"[A-Za-z][a-z]*")
# Where a line marks a name as a name: an inline code span (`Session`, or a
# name inside `Session.close()`), and a link's or bold text that is the name
# and nothing else ([Session](url), **Session**).
_CODE_SPAN = re.compile(r"`[^`]+`")
# A link's or bold text. Each class stops at the mark that opens the next
# span, so a line with an unclosed `[` or `**` is read once, never
# backtracked over; _bare_span then trims the text to the name it holds.
_NAME_SPAN = re.compile(r"\[([^\[\]]+)\]\(|\*\*([^*]+)\*\*|__([^_]+)__")
# What _bare_span trims from a link's or bold text: whitespace, the marks of
# an emphasis, code span or link nested in it, and trailing punctuation.
_NAME_LEAD = " \t*_`["
_NAME_TRAIL = " \t*_`]:.,;"
# A call, with or without a space before its parenthesis (`Session(`,
# `Session (`), unless the parenthesis opens a reference: `Session (#12)`,
# `Session ([#12](url))`, `Session (https://...)`.
_CALL = re.compile(r"\s*\((?![#\[]|https?:)", re.IGNORECASE)
# The stems of the verbs a change is announced with, each at a word's start: a
# line that holds one ("Deprecate Session in favour of Client") names a
# plain-word export wherever it says it. "Undo" and "unremovable" hold none.
_CHANGE_VERB = re.compile(r"\b(?:deprecat|remov|renam|replac|drop)", re.IGNORECASE)

# Cap on the candidate pool one run hands the judgment pass (step-doc-rot.md §2).
# The pass keeps at most 10 corrections (step 5b budgets the compiled body at 400
# lines and each block is ~7 lines), so 50 candidates leaves room for the many
# keyword lines that are no correction at all.
DEFAULT_MAX_CANDIDATES = 50


def heading_words(heading: re.Match) -> str:
    """The text of a _HEADING match without its closing `#`s and the
    whitespace around them: `## Removed ##` gives `Removed`."""
    return heading.group(2).rstrip().rstrip("#").rstrip()


def strip_marks(text: str) -> str:
    """`text` without the marks around its words, every character but a
    letter or a digit at either end: `[Removed]`, `Removed:` and
    `⚠ BREAKING CHANGES` give `Removed`, `Removed` and `BREAKING CHANGES`."""
    start, end = 0, len(text)
    while start < end and not text[start].isalnum():
        start += 1
    while end > start and not text[end - 1].isalnum():
        end -= 1
    return text[start:end]


def _bare_span(line: str, start: int, end: int) -> tuple[int, int]:
    """The span of the name a link's or bold text from `start` to `end`
    holds: without whitespace, trailing `:.,;`, and the marks of an
    emphasis, code span or link nested in it, so `**Session:**`,
    `**[Session](url)**` and `[**Session**](url)` each mark `Session`."""
    while start < end and line[start] in _NAME_LEAD:
        start += 1
    while end > start and line[end - 1] in _NAME_TRAIL:
        end -= 1
    if end > start and line[end - 1] == ")":
        link = line.rfind("](", start, end)
        if link != -1:
            end = link
            while end > start and line[end - 1] in _NAME_TRAIL:
                end -= 1
    return start, end


def named_exports(line: str, exports: frozenset[str], plain_words: bool = False) -> list[str]:
    """The known export names `line` names: each dotted identifier on it
    (`Client.close_all`) and each of its parts (`close_all`), checked
    against the set. A one-word identifier that reads as a plain word
    (`Session`: letters only, no `_`, digit or inner capital) names its
    export only when the line marks it as a name, in backticks, as a link's
    or bold text that is the name alone (`**Session:**` and
    `**[Session](url)**` are), or as a call (`Session(`,
    `Session (`, not `Session (#12)`): "Session handling changed" uses the
    word. With `plain_words` (scan_text's lines that
    announce a change or sit in code, see there) such a word counts wherever
    the line says it. Sorted, each once."""
    code = [m.span() for m in _CODE_SPAN.finditer(line)]
    # The spans are sorted and disjoint, so only the last one that opens
    # before an identifier can hold it: bisect finds it in log time.
    code_starts = [start for start, _ in code]
    names = {_bare_span(line, *m.span(group)) for m in _NAME_SPAN.finditer(line) for group in (1, 2, 3)
             if m.group(group)}
    found: set[str] = set()
    for match in _IDENTIFIER.finditer(line):
        token = match.group()
        if not plain_words and "." not in token and _PLAIN_WORD.fullmatch(token):
            enclosing = bisect.bisect_left(code_starts, match.start()) - 1
            marked = match.span() in names or (enclosing >= 0 and match.end() < code[enclosing][1])
            if not marked and not _CALL.match(line, match.end()):
                continue
        for name in (token, *token.split(".")):
            if name in exports:
                found.add(name)
    return sorted(found)


def scan_text(
    text: str, source: str, exports: frozenset[str] = frozenset(), export_feeder: bool = False
) -> list[dict]:
    """Case-insensitive substring scan of `text` against PATTERN_TABLE.

    Returns one record per (line, pattern) hit, in file order then table
    order, and, when `export_feeder`, one record for a line with no hit that
    names an export of `exports` (pattern and candidate_category null).
    Every record carries the line's `exports` and the nearest `release` and
    `section` headings above it (headings inside a code fence do not count).
    A release heading holds the lines up to the next release heading, a
    heading above its level (fewer `#`s) or, in prs.md, a pull request's
    heading (`## #11: Rename Client`): the lines under either of the last two
    have no release, and the heading is their section. Each record also
    carries `_sections`, every heading above the line under its release (or
    since the last heading that ended one), outermost first, which
    ranked_down reads and scan_files drops before it returns. A heading of the release's own
    level does not end it: GitHub's generated release notes open with
    `## What's Changed` under the `## v2.3.0` releases.md writes.
    A plain-word export counts wherever the line says it (named_exports'
    `plain_words`) on a line that holds a keyword or a change verb
    (`Deprecate Session`), sits under a change section or inside a code
    fence, or is a heading whose whole text is the name (`### Session`).
    line_number is 1-indexed. Pure: no I/O.
    """
    matches: list[dict] = []
    release: str | None = None
    release_level = 0
    section: str | None = None
    sections: list[tuple[int, str]] = []
    pr_feed = Path(source).name == PR_FEEDER
    fenced = False
    for idx, line in enumerate(_split_lines(text), start=1):
        if _FENCE.match(line):
            fenced = not fenced
        heading = None if fenced else _HEADING.match(line)
        words = heading_words(heading) if heading else ""
        if heading:
            title = line.strip()
            level = len(heading.group(1))
            if pr_feed and _PR_HEADING.match(words):
                release, release_level, section, sections = None, 0, title, [(level, title)]
            elif _RELEASE_HEADING.search(words):
                release, release_level, section, sections = title, level, None, []
            else:
                if release is not None and level < release_level:
                    release, release_level, sections = None, 0, []
                section = title
                sections = [(lvl, text_) for lvl, text_ in sections if lvl < level] + [(level, title)]
        lowered = line.lower()
        hits = [(pattern, category) for pattern, category in PATTERN_TABLE if pattern.lower() in lowered]
        plain_words = bool(
            hits or fenced or change_section(section) or _CHANGE_VERB.search(line)
            or (heading and _IDENTIFIER.fullmatch(strip_marks(words)))
        )
        named = named_exports(line, exports, plain_words) if exports else []
        context = {"context_line": line.strip(), "line_number": idx, "exports": named,
                   "release": release, "section": None if heading else section,
                   "_sections": [text_ for _, text_ in (sections[:-1] if heading else sections)]}
        for pattern, candidate_category in hits:
            matches.append({"source": source, "pattern": pattern,
                            "candidate_category": candidate_category, **context})
        if not hits and export_feeder and named:
            matches.append({"source": source, "pattern": None, "candidate_category": None, **context})
    return matches


def _split_lines(text: str) -> list[str]:
    """The lines of `text` as an editor numbers them: `str.splitlines()` also ends one at a form feed, a vertical tab
    or a Unicode separator such as U+2028."""
    lines = re.split(r"\r\n|\n|\r", text)
    return lines if lines[-1] else lines[:-1]


def frontmatter_range(text: str) -> tuple[int, int] | None:
    """1-indexed [start, end] inclusive window of the leading YAML frontmatter
    block (both `---` fences included), or None when the file has no frontmatter.

    Delimiter handling mirrors the established SKF convention (see
    `skf-shard-body.py` `split_frontmatter` and
    `skf-validate-feasibility-report.py` `split_frontmatter`): the opening fence
    must be the FIRST line and the closing fence is the next line that is
    exactly `---` once surrounding whitespace is stripped. A `---` horizontal
    rule further down the body therefore cannot open a block, and an unterminated
    opening fence yields None rather than swallowing the file.
    """
    lines = _split_lines(text)
    if not lines or lines[0].strip() != "---":
        return None
    for idx in range(2, len(lines) + 1):
        if lines[idx - 1].strip() == "---":
            return (1, idx)
    return None


def migration_section_range(skill_md_text: str) -> tuple[int, int] | None:
    """1-indexed [start, end) line window of the `## Migration & Deprecation
    Warnings` section, or None if the section is absent.

    start = the heading line; end = the next level-2 (`## `) heading, or EOF.
    A `### ` subsection inside the section does NOT close it (only a sibling
    `## ` heading does), matching §2's "before the next `##` heading".

    The search starts after any YAML frontmatter. `_MIGRATION_HEADING` tolerates
    leading whitespace, so an indented restatement of the heading inside a folded
    `description:` would otherwise anchor the window in the frontmatter and leave
    the real body section unexcluded.
    """
    lines = _split_lines(skill_md_text)
    front = frontmatter_range(skill_md_text)
    first_body_line = front[1] + 1 if front else 1
    start = None
    for idx in range(first_body_line, len(lines) + 1):
        if _MIGRATION_HEADING.match(lines[idx - 1]):
            start = idx
            break
    if start is None:
        return None
    end = len(lines) + 1
    for idx in range(start + 1, len(lines) + 1):
        if lines[idx - 1].lstrip().startswith("## "):
            end = idx
            break
    return (start, end)


def apply_frontmatter_exclusion(
    matches: list[dict], skill_md_source: str | None, skill_md_text: str | None
) -> tuple[list[dict], int]:
    """Drop matches whose source is the compiled SKILL.md and whose line sits
    inside its YAML frontmatter. Returns (kept, dropped).

    Same circularity argument as the §4b exclusion below: compile (step 5 §2)
    authors the frontmatter `description` from the very annotations this scan
    looks for, so a `breaking change` / `deprecated` phrase there is already
    surfaced, not a new correction. The frontmatter is also a closed key set of
    pipeline scalars (`name`, `description`), so a match in it can never be an
    upstream correction the body has missed.

    Scoped to the compiled SKILL.md deliberately. evidence-report.md also carries
    frontmatter, but its frontmatter holds pinned counts rather than authored
    prose, so it cannot restate an upstream correction and is left in scope.
    """
    if skill_md_source is None or skill_md_text is None:
        return matches, 0
    window = frontmatter_range(skill_md_text)
    if window is None:
        return matches, 0
    start, end = window
    kept, dropped = [], 0
    for m in matches:
        if m["source"] == skill_md_source and start <= m["line_number"] <= end:
            dropped += 1
            continue
        kept.append(m)
    return kept, dropped


def apply_migration_exclusion(
    matches: list[dict], skill_md_source: str | None, skill_md_text: str | None
) -> tuple[list[dict], int]:
    """Drop matches whose source is the compiled SKILL.md and whose line sits
    inside its Migration & Deprecation Warnings section. Returns (kept, dropped)."""
    if skill_md_source is None or skill_md_text is None:
        return matches, 0
    window = migration_section_range(skill_md_text)
    if window is None:
        return matches, 0
    start, end = window
    kept, dropped = [], 0
    for m in matches:
        if m["source"] == skill_md_source and start <= m["line_number"] < end:
            dropped += 1
            continue
        kept.append(m)
    return kept, dropped


def collapse_duplicates(matches: list[dict]) -> tuple[list[dict], int]:
    """Collapse matches that repeat the same text under the same candidate category.

    Returns (kept, collapsed). The dedup key is
    `(candidate_category, whitespace-normalized lowercased context_line)`: a
    temporal changelog restates the same deprecation across many releases, and
    a pull request template repeats the same checkbox in every pull request, so
    each restatement would otherwise be its own candidate saying the same thing.

    The first occurrence in scan order survives and gains two fields:
    `occurrences` (how many keyword hits collapsed into it, itself included)
    and `duplicate_of` (the `{source, line_number}` of every later hit), so
    nothing is silently destroyed. Two keywords of one candidate category on
    one line count twice, and the second hit points back at the same line.
    Records are copies: the inputs are untouched.
    """
    seen: dict[tuple[str, str], dict] = {}
    kept: list[dict] = []
    for m in matches:
        key = (m["candidate_category"], " ".join(m["context_line"].split()).lower())
        survivor = seen.get(key)
        if survivor is not None:
            survivor["occurrences"] += 1
            survivor["duplicate_of"].append(
                {"source": m["source"], "line_number": m["line_number"]}
            )
            continue
        record = dict(m, occurrences=1, duplicate_of=[])
        seen[key] = record
        kept.append(record)
    return kept, len(matches) - len(kept)


def change_section(section: str | None) -> bool:
    """True when `section` (a heading line) is a change section: its text,
    without its `#`s and the marks around its words, is a change name as a
    whole. `### Removed` and `## Breaking Changes` are; `## What's Changed`
    and `## Type of change` are not."""
    return bool(_CHANGE_SECTION.fullmatch(strip_marks((section or "").strip().lstrip("#"))))


def rank(match: dict) -> int:
    """0 for a keyword hit or a line under a change section, 1 for a plain
    export mention (an "### Added" bullet)."""
    if match.get("pattern") is not None:
        return 0
    return 0 if change_section(match.get("section")) else 1


# One part of a version: at most 9 digits, and not followed by another. A
# longer run is no version part, so int() never reads past its 4,300-digit
# limit, which a crafted line or heading in a pull request body could reach.
_VERSION_PART = r"(\d{1,9})(?!\d)"
# The first `major.minor[.patch]` of a version.
_VERSION = re.compile(rf"(?<![\d.])v?{_VERSION_PART}\.{_VERSION_PART}(?:\.{_VERSION_PART})?")
# What release_version reads a release heading with, each piece anchored
# where the last one ended, so no heading backtracks: the marks before its
# words, a `Version` or `Release` word, a package's name before the version
# (`lib@`, `@scope/lib@`, `lib-v`) and the version itself.
_RELEASE_MARKS = " \t[*_`"
_RELEASE_WORD = re.compile(r"(?:version|release)\s+", re.IGNORECASE)
_PACKAGE_PREFIX = re.compile(r"(@[\w.-]+/[\w.-]+|[A-Za-z][\w.-]*?)(?:@|-v)(?=v?\d)")
_VERSION_START = re.compile(rf"[vV]?{_VERSION_PART}\.{_VERSION_PART}(?:\.{_VERSION_PART})?")


def package_names(values: list[str] | tuple[str, ...] | None) -> frozenset[str]:
    """The names a release heading may give the documented package before
    its version, lowercased: each value as given, the last path part of a
    repository (`owner/repo`, a URL, a folder), and `lib` for a scoped
    `@scope/lib`."""
    names: set[str] = set()
    for value in values or ():
        value = value.strip().rstrip("/\\")
        value = value[:-4] if value.endswith(".git") else value
        if value.startswith("@") and value.count("/") == 1:
            names.update({value, value.split("/")[1]})
        elif value:
            names.add(re.split(r"[/\\]", value)[-1])
    return frozenset(name.lower() for name in names if name)


def release_version(release: str | None, packages: frozenset[str] = frozenset()) -> tuple[int, int, int] | None:
    """The version a release heading starts with, after its `#`s, a `[`,
    emphasis or code marks, a `Version` or `Release` word, and a `v`:
    `## [2.3.0] - 2024-05-01`, `## v2.3.0: Spring release`,
    `## Version 3.2.0 (2026-11-01)`, `## **2.3.0**`, `### 0.17.2`. A name
    before the version (`lib@2.3.0`, `@scope/lib@2.3.0`, `lib-v2.3.0`)
    counts only when it is one of `packages`, the documented package's: a
    dependency's or another component's version (`## typescript@5.0
    required`, `## node-v18.0 support`, `## upgrade-from-v2.9`) dates
    nothing. None when the heading names a version only after other words
    (`### Upgrading from 2.9`, `## Python 3.12`) or names none."""
    text = (release or "").lstrip("#").lstrip(_RELEASE_MARKS)
    word = _RELEASE_WORD.match(text)
    if word:
        text = text[word.end():].lstrip(_RELEASE_MARKS)
    prefix = _PACKAGE_PREFIX.match(text)
    if prefix:
        if prefix.group(1).lower() not in packages:
            return None
        text = text[prefix.end():]
    found = _VERSION_START.match(text)
    if not found:
        return None
    return int(found.group(1)), int(found.group(2)), int(found.group(3) or 0)


def series_start(version: str | None) -> tuple[int, int, int] | None:
    """The first release of `version`'s release series: (major, 0, 0), or
    (0, minor, 0) below 1.0.0, as step-doc-rot.md reads a series (2.0.0 to
    2.3.1 for 2.3.1, 0.17.0 to 0.17.2 for 0.17.2). None when `version` holds
    no `major.minor`."""
    found = _VERSION.search(version or "")
    if not found:
        return None
    major, minor = int(found.group(1)), int(found.group(2))
    return (major, 0, 0) if major else (0, minor, 0)


def older_release(match: dict, start: tuple[int, int, int] | None,
                  packages: frozenset[str] = frozenset()) -> bool:
    """True when the candidate's `release` starts with a version below
    `start` (release_version). Unreleased, a heading that names a version
    after other words (`### Upgrading from 2.9`) or after another package's
    name, and no release are never older."""
    found = release_version(match.get("release"), packages) if start is not None else None
    return found is not None and found < start


def names_a_series_version(line: str, start: tuple[int, int, int]) -> bool:
    """True when `line` names a version of `start`'s series or a later one
    after a word that says when a change lands (_NAMED_VERSION): "kept
    until 4.0", "removed in v8"."""
    for found in _NAMED_VERSION.finditer(line):
        if found.group(1) or found.group(3) is not None:
            if (int(found.group(2)), int(found.group(3) or 0), int(found.group(4) or 0)) >= start:
                return True
    return False


def ranked_down(match: dict, start: tuple[int, int, int] | None,
                packages: frozenset[str] = frozenset()) -> bool:
    """True when apply_cap ranks the candidate lower: its release is older
    than `start`'s series, and nothing marks it as still in force
    (step-doc-rot.md's liveness rule). These keep their rank:
    - a deprecation, a supersession or an end of support
      (IN_FORCE_CATEGORIES)
    - a line that holds the `deprecat` stem, a removal still to come, an
      alias, shim or compatibility layer, or an end of support
      (_IN_FORCE_LINE)
    - a line that names a version of the series or a later one as when a
      change lands ("alias kept until 4.0", names_a_series_version)
    - a line under a heading that names a deprecation or a removal
      (_KEPT_HEADING: its `section`, or any heading above it in
      `_sections`)."""
    if not older_release(match, start, packages):
        return False
    if match.get("candidate_category") in IN_FORCE_CATEGORIES:
        return False
    line = match.get("context_line") or ""
    if _IN_FORCE_LINE.search(line) or names_a_series_version(line, start):
        return False
    headings = [*(match.get("_sections") or []), match.get("section") or ""]
    return not any(_KEPT_HEADING.search(heading) for heading in headings)


def apply_cap(
    matches: list[dict], cap: int, skill_md_source: str | None, version: str | None = None,
    packages: frozenset[str] = frozenset(),
) -> tuple[list[dict], int]:
    """Keep at most `cap` candidates. Returns (kept, dropped).

    A cap of 0 or less means unlimited. Rank 0 (keyword hits, and export
    mentions under a change section) fills the cap before rank 1 (plain
    export mentions). Within a rank the feeders share the cap in turns: each
    turn takes the next candidate of every feeder, in scan order, so one long
    feeder (a years-deep changelog) cannot crowd out the rest. The compiled
    SKILL.md's own candidates take only the places of their rank left after
    every other feeder's, because its body restates what compile wrote: the
    skill's own text never outranks an upstream line of its rank.

    With `version`, the upstream candidates ranked_down (under a release
    older than its series, read with `packages`, and nothing marking them as
    still in force) take
    only the places every other candidate leaves, keyword lines first, so an
    old release's history never crowds out a line of the skill's own series
    from any feeder. The feeders share those places in turns too. The
    compiled SKILL.md's lines of a rank still come right after the upstream
    lines of that rank, which are never the old ones. The kept records are
    returned in scan order, so a run that does not hit the cap is ordered
    exactly as the scan.
    """
    if cap <= 0 or len(matches) <= cap:
        return matches, 0
    start = series_start(version)
    feeders: dict[tuple[bool, int], dict[str, list[int]]] = {}
    own: dict[int, list[int]] = {}
    for i, m in enumerate(matches):
        if m["source"] == skill_md_source:
            own.setdefault(rank(m), []).append(i)
        else:
            feeders.setdefault((ranked_down(m, start, packages), rank(m)), {}).setdefault(m["source"], []).append(i)
    order: list[int] = []
    for down in (False, True):
        for level in (0, 1):
            turns = feeders.get((down, level), {}).values()
            order += [i for turn in itertools.zip_longest(*turns) for i in turn if i is not None]
            if not down:
                order += own.get(level, [])
    keep = sorted(order[:cap])
    return [matches[i] for i in keep], len(matches) - cap


def _load(path: str) -> str | None:
    """Read a feeder file as UTF-8. Returns None for missing/empty (skip, not
    an error). UTF-8 avoids cp1252 mojibake on Windows."""
    p = Path(path)
    if not p.is_file():
        return None
    text = p.read_text(encoding="utf-8")
    if not text.strip():
        return None
    return text


def load_exports(path: str | None) -> frozenset[str]:
    """The entries[].export_name values of a provenance map; empty when the
    path is None, missing, empty or not a provenance map."""
    text = _load(path) if path else None
    if text is None:
        return frozenset()
    try:
        data = json.loads(text)
    except ValueError:
        return frozenset()
    entries = data.get("entries") if isinstance(data, dict) else None
    names = {e.get("export_name") for e in entries or [] if isinstance(e, dict)}
    return frozenset(n for n in names if isinstance(n, str) and n and n not in IGNORED_EXPORT_NAMES)


def brief_source_repo(path: str) -> str:
    """The source_repo of the skill brief at `path`, as the brief writes it, empty when it names none, read by
    skf-resolve-authoritative-files.py's parse_brief_yaml, as skf-source-tree.py reads a brief. Raises ValueError for a
    file that cannot be read or parsed."""
    label, helper = Path(path).as_posix(), SHARED_SCRIPTS / "skf-resolve-authoritative-files.py"
    if not helper.is_file():
        raise ValueError(f"cannot read --brief {label}: {helper.name} not found in {SHARED_SCRIPTS.as_posix()}")
    spec = importlib.util.spec_from_file_location("skf_resolve_authoritative_files", helper)
    resolver = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(resolver)
    try:
        brief = resolver.parse_brief_yaml(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError, resolver.yaml.YAMLError) as exc:
        raise ValueError(f"cannot read --brief {label}: {' '.join(str(exc).split())}") from exc
    value = brief.get("source_repo") if isinstance(brief, dict) else None
    return value if isinstance(value, str) else ""


def scan_files(
    feeders: list[str],
    skill_md: str | None,
    *,
    max_candidates: int = DEFAULT_MAX_CANDIDATES,
    provenance: str | None = None,
    version: str | None = None,
    packages: list[str] | tuple[str, ...] | None = None,
) -> dict:
    """Scan every feeder + the skill-md feeder, apply the self-authorship
    exclusions, collapse duplicates, cap the candidate pool, and return the
    result object. Deterministic: feeders scanned in the given order."""
    scanned: list[str] = []
    scanned_skipped: list[str] = []
    matches: list[dict] = []
    skill_md_text = None
    exports = load_exports(provenance)

    ordered = list(feeders)
    if skill_md is not None:
        ordered.append(skill_md)

    for path in ordered:
        text = _load(path)
        if text is None:
            continue
        if path != skill_md and Path(path).name in SKIPPED_FEEDERS:
            scanned_skipped.append(path)
            continue
        scanned.append(path)
        if path == skill_md:
            skill_md_text = text
        export_feeder = path != skill_md and Path(path).name in EXPORT_FEEDERS
        matches.extend(scan_text(text, path, exports, export_feeder))

    # Frontmatter first, then the §4b section: the two windows are disjoint, so
    # the total is order-independent, but running them in file order keeps the
    # attribution obvious when debugging a run.
    matches, front_excluded = apply_frontmatter_exclusion(matches, skill_md, skill_md_text)
    matches, section_excluded = apply_migration_exclusion(matches, skill_md, skill_md_text)
    matches, deduped = collapse_duplicates(matches)
    matches, capped = apply_cap(matches, max_candidates, skill_md, version, package_names(packages))
    for match in matches:
        match.pop("_sections", None)
    return {
        "scanned": scanned,
        "scanned_skipped": scanned_skipped,
        "matches": matches,
        "match_count": len(matches),
        "excluded_count": front_excluded + section_excluded,
        "deduped_count": deduped,
        "capped_count": capped,
        "cap": max(max_candidates, 0),
        "exports_known": len(exports),
    }


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="scan-doc-rot",
        description=(
            "Doc-rot correction-candidate scan (step-doc-rot.md §2): "
            "case-insensitive substring match of feeder artifacts against the fixed "
            "keyword table, with the compiled SKILL.md's frontmatter and "
            "Migration & Deprecation Warnings section excluded, duplicates collapsed, "
            "and the candidate pool capped. The step's judgment pass decides which "
            "candidates are corrections."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "positional_feeders",
        nargs="*",
        metavar="FEEDER",
        help="Feeder artifact paths (evidence-report.md, provenance-map.json, temporal files).",
    )
    parser.add_argument(
        "--feeder",
        action="append",
        default=[],
        dest="feeders",
        help="Feeder artifact path (repeatable). Equivalent to a positional FEEDER.",
    )
    parser.add_argument(
        "--skill-md",
        dest="skill_md",
        default=None,
        help="Compiled/staged SKILL.md feeder; its frontmatter and its Migration & "
        "Deprecation Warnings section (that exact heading only) are excluded from "
        "matches, and its other candidates come last when the pool is capped.",
    )
    parser.add_argument(
        "--provenance",
        dest="provenance",
        default=None,
        help="The staged provenance-map.json: a changelog.md, releases.md or prs.md line "
        "that names one of its entries[].export_name values is a candidate too.",
    )
    parser.add_argument(
        "--version",
        dest="version",
        default=None,
        help="The version the skill documents: when the pool is capped, an upstream candidate under a release "
        "older than its release series takes only the places the others leave, unless it may still be in force "
        "(a deprecation, supersession, removal still to come, alias kept or end of support, a line naming a "
        "release of the series or a later one, or a line under a heading naming a deprecation or a removal).",
    )
    parser.add_argument(
        "--package",
        action="append",
        default=[],
        dest="packages",
        help="The documented package's name, or its repository (`owner/repo`, a URL or a folder), repeatable: "
        "a release heading that starts with that name before its version (`lib@2.3.0`, `lib-v2.3.0`) is dated "
        "for --version. Another name before a version dates nothing.",
    )
    parser.add_argument(
        "--brief",
        dest="brief",
        default=None,
        help="The skill brief, whose source_repo counts as one more --package.",
    )
    parser.add_argument(
        "--max-candidates",
        dest="max_candidates",
        type=int,
        default=DEFAULT_MAX_CANDIDATES,
        help=(
            f"Maximum candidates to emit (default {DEFAULT_MAX_CANDIDATES}). "
            "0 or negative means unlimited."
        ),
    )
    return parser


def main(argv=None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    feeders = list(args.positional_feeders) + list(args.feeders)
    if not feeders and args.skill_md is None:
        parser.print_usage(file=sys.stderr)
        print("error: supply at least one feeder path or --skill-md", file=sys.stderr)
        return 1
    try:
        packages = [*args.packages, brief_source_repo(args.brief)] if args.brief else args.packages
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    result = scan_files(feeders, args.skill_md, max_candidates=args.max_candidates, provenance=args.provenance,
                        version=args.version, packages=packages)
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
