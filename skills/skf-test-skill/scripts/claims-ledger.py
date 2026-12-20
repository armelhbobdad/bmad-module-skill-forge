#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Claims ledger: every cited claim of a skill package, under an id that lasts.

`list` reads a skill package and writes its ledger with every claim unread. It
runs no model and fetches nothing. No workflow calls it yet: choosing claims,
reading them and recording what was found come in later 14.x releases.

A claim is the prose that one run of citations closes, inside one block:

  1. Files are read in package order, SKILL.md first. A linked file is not
     listed, and `skipped` names neither it nor a references folder that cannot
     be read. Left out: frontmatter, fenced lines, HTML comments, the separator
     row of a table and the header row above it. Frontmatter is a first line
     `---` with a key under it, blank lines and `#` lines aside. So a file that
     opens with a rule and whose first text begins like `Note: ` loses what
     stands above the next `---`.
  2. A block is a paragraph, a list item at any depth or a table row. A blank
     line, a heading, a fence or a new item ends it, and so do a comment at the
     start of a line, a rule (`---`) and the start of a quote. The mark of a
     quote (`>`) is no text. Inside a paragraph, a number starts an item only
     when it is 1. Each line right under a table's separator or rows is a row,
     with or without a bar. A heading is a line of `#` or a paragraph underlined
     with `=` or `-`; `#` on the line of a list marker is text. In a list item,
     columns count from the item's text. A heading, a fence or a comment ends
     with the quote or the list item it stands in.
  3. A citation is [SRC:x], [AST:x], [EXT:x], [QMD:x] or [DOC:x], each with an
     optional -low, with or without backticks. [:L12] and [:L12-L20] take the
     path of the SRC or AST citation before them in the block. A path may hold
     two levels of brackets and up to 4,096 characters.
  4. Citations with only spaces, any of , ; · . & ( ) / and the words "and" or
     "to" between them are one run.
  5. The claim is the text from the end of the run before to the start of this
     one. A table row is one claim with all its citations.
  6. Text under 12 characters is a label: its citations join the claim before
     it in the block, or the block counts as uncited.
  7. A block with no citation, or with 25 or more characters after its last
     run, counts as uncited. A block counts once. It is counted, never judged.

The [from skill: x] tags of a stack skill are no citation, so a stack skill
lists nothing to judge and each of its blocks counts as uncited.

The id is "c1-" and the first 12 hex digits of the SHA-256 of heading + newline
+ text, the heading being the nearest one above. Both are read the same way: no
list marker at the start, no comment, and one space for a whole run, with the
backticks or parentheses that hold nothing else. Right before one of `,.;:)`
and right after a `(`, a run leaves no space, so a citation may stand on either
side of the mark. Each run of whitespace is one space, and so is the space on
each side of a bar between cells. Neither end keeps any of ` .;,·|:()`. A `.`
that begins a name is part of a word and none of these marks: before a letter,
a digit or a `/`, as in `.env` and `.5`, or before `./`, as in `../lib`.
Letters are in Unicode form NFC. Case and Markdown marks stay.

So a claim keeps its id when its place, its citations or the text around it
change, and gets a new one when a word, a number or a mark in it changes. Three
changes do not show: `main()` and `main` at an end are one text when no
backticks hold them, a label of rule 6 is in no id, and neither is text of
under 25 characters after the last run of a block (rule 7). "c1" names this
recipe: a change that moves an id makes it "c2".

CLI:
  uv run claims-ledger.py list --skill-dir <package>
                          [--source-root <dir> --commit <commit>] [--output <file>]

  --source-root  the source tree the skill was made from, or a folder of its
                 git repository; with --commit, a claim whose citations name no
                 file of that commit is marked no-source. Files are looked up
                 in the commit, never in the working tree. A link is not
                 followed, and is no file.
  --output       write the ledger to this file (claims-ledger-{run_id}.json in
                 the version's forge folder); stdout then carries its summary

Ledger (one claim a line, in package order):
  {
    "schema_version": 1,
    "run_id": "<from the name of --output, else null>",
    "source": "<the full commit id, else null>",
    "rules": 1,
    "sample": null,
    "counts": {"claims": N, "uncited": N, "read": 0, "carried": 0, "confirmed": 0,
               "refuted": 0, "unsupported": 0, "cannot-tell": 0, "unread": N},
    "skipped": ["<files or lines the loader left out>"],      # only when it did
    "claims": [
      {"id": "c1-...", "places": [{"file": "SKILL.md", "line": 130}], "unread": "not-sampled"}
    ]
  }

  places   the first line of each block that holds the claim, with
           "manual": true inside a [MANUAL] block (its name at most 200
           characters). The same text under the same heading in two places is
           one claim.
  unread   not-sampled, qmd-only (it cites QMD notes alone) or no-source (no
           SRC, AST or DOC citation names a file, or none names one that
           exists at --commit)

Exit codes:
  0: the ledger was written
  1: it could not be written, a sibling script or git is missing, or the
     listing failed
  2: usage error, the folder holds no SKILL.md to read, or git finds no such
     --commit in --source-root or cannot list its files
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import posixpath
import re
import secrets
import subprocess
import sys
import unicodedata
from bisect import bisect_left, bisect_right
from pathlib import Path
from typing import NamedTuple

# The sibling scripts this loads must leave no __pycache__ in the installed skill.
sys.dont_write_bytecode = True

SCHEMA_VERSION = 1
ID_RECIPE = "c1"
# Raised when the judge rules or the excerpt recipe change: every claim is then read again.
RULES = 1
MIN_CLAIM_CHARS = 12
MIN_TAIL_CHARS = 25
READINGS = ("confirmed", "refuted", "unsupported", "cannot-tell")

# A longer path is no citation: a short citation repeats the path before it.
MAX_PATH_CHARS = 4096

# A cited path may hold two levels of brackets: app/[[...slug]]/page.tsx.
CITE_RE = re.compile(
    r"\[(?:(?:SRC|AST|EXT|QMD|DOC)(?:-low)?:|(?=:L\d))"
    r"(?:[^\[\]]++|\[(?:[^\[\]]++|\[[^\[\]]*+\])*+\])*+\]"
)
CITED_LINE_RE = re.compile(r":L\d.*$")
FILE_KINDS = ("SRC", "AST", "DOC")
# Below, a NUL stands for a citation: see read_citations.
JOINER = r"[\s,;·.&/]|\b(?:and|to)\b"
JOINERS_RE = re.compile(rf"(?:{JOINER}|[()])*+")
RUN_RE = re.compile(rf"\0(?:(?:{JOINER}|[()])*+\0)*+")
GAP_RE = re.compile(rf"( ?){RUN_RE.pattern}( ?)")
CODE_RUN_RE = re.compile(rf"(?<!`)(`+)(\0(?:(?:{JOINER}|[()])*+\0)*+)\1(?!`)")
PAREN_RUN_RE = re.compile(rf"\(\s*(\0(?:(?:{JOINER})*+\0)*+)\s*\)")
# A "." that begins a name: .env, .5 or ../lib, and not the dots of "... then".
NAME_DOT = r"\.(?=[^\W_]|/|\./)"
CLOSING_MARK_RE = re.compile(rf"[,;:)]|(?!{NAME_DOT})\.")
LONE_MARK_RE = re.compile(r"[,.;:)](?: |$)")
# What no text keeps at either end. A "." that begins a name stays.
EDGE_CHARS = " .;,·|:()"
START_RE = re.compile(rf"(?:[ ;,·|:()]|(?!{NAME_DOT})\.|(?<=\.)\.)+")
MARK_RE = re.compile(r"\\[\\`<]|`+|<!--")

QUOTE_RE = re.compile(r" *> ?")
ITEM_RE = re.compile(r"\s*(?:[-*+]|[0-9]{1,9}[.)])(?:\s+|$)")
MARKERS_RE = re.compile(rf"^(?:{ITEM_RE.pattern})++")
# The only items that may start inside a paragraph, as in CommonMark.
FIRST_ITEM_RE = re.compile(r"\s*(?:[-*+]|0{0,8}1[.)])\s+\S")
FENCE_RE = re.compile(r"\s*(`{3,}(?=[^`]*$)|~{3,})")
FENCE_END_RE = re.compile(r"\s*(`{3,}|~{3,})\s*$")
UNDERLINE_RE = re.compile(r"\s*(?:=+|-+)\s*$")
RULE_RE = re.compile(r"\s*([-*_])(?:[ \t]*\1){2,}\s*$")
BAR_RE = re.compile(r"(?<!\\)\|")
SEPARATOR_CELL_RE = re.compile(r"\s*:?-+:?\s*")
# The markers of skf-hash-content.py. The bound on the name keeps a file of
# broken markers from being read once for each.
MANUAL_OPEN_RE = re.compile(r"<!--\s*\[MANUAL:([^\]]{1,200})\]\s*-->")
MANUAL_CLOSE_RE = re.compile(r"<!--\s*\[/MANUAL:([^\]]{1,200})\]\s*-->")

LEDGER_NAME_RE = re.compile(r"claims-ledger-(.+)\.json")
# Keep identical to GIT_LOCATION_VARS in skf-merge-ccc-exclusions.py.
GIT_LOCATION_VARS = (
    "GIT_DIR",
    "GIT_WORK_TREE",
    "GIT_INDEX_FILE",
    "GIT_PREFIX",
    "GIT_COMMON_DIR",
    "GIT_OBJECT_DIRECTORY",
    "GIT_ALTERNATE_OBJECT_DIRECTORIES",
    "GIT_NAMESPACE",
)

_CHECKS = None


def claim_checks():
    """check-claims.py, loaded once from beside this script."""
    global _CHECKS
    if _CHECKS is None:
        path = Path(__file__).resolve().parent / "check-claims.py"
        if not path.is_file():
            raise FileNotFoundError(f"check-claims.py not found beside {Path(__file__).name}")
        spec = importlib.util.spec_from_file_location("skf_check_claims", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _CHECKS = module
    return _CHECKS


# --- blocks -------------------------------------------------------------------


class Block(NamedTuple):
    first: int
    last: int
    text: str
    heading: str
    row: bool


class Held(NamedTuple):
    """An open fence or comment: what closes it, the quote depth it stands at
    and the number of list items it stands in."""
    mark: str
    depth: int
    items: int


def _frontmatter_end(lines: list[str]) -> int:
    """The line number that closes the file's frontmatter, or 0 when it has
    none. Only a key makes it one: a file may open with a rule (`---`)."""
    if not lines or lines[0].rstrip() != "---":
        return 0
    first = next((line for line in lines[1:] if line.strip() and not line.lstrip().startswith("#")), "")
    if not re.match(r"""(?:[\w-]+|"[^"]*"|'[^']*')[ \t]*:""", first):
        return 0
    return next((no for no, line in enumerate(lines[1:], 2) if line.rstrip() == "---"), 0)


def _unquote(line: str, most: int) -> tuple[str, list[int]]:
    """The line without its first quote marks, `most` at the most, and how far
    each was indented."""
    at = 0
    marks: list[int] = []
    while len(marks) < most and (mark := QUOTE_RE.match(line, at)):
        marks.append(mark[0].index(">"))
        at = mark.end()
    return line[at:], marks


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip())


def _still_open(items: list[tuple[int, int]], marks: list[int], body: str) -> int:
    """How many of the open list items a line stands in. Each is (quote depth,
    text column), outer ones first, so the list is sorted."""
    for depth, indent in enumerate([*marks, _indent(body) if body.strip() else sys.maxsize]):
        count = bisect_right(items, (depth, indent))
        if count < len(items) and items[count][0] == depth:
            break
    return count


def _is_separator(line: str) -> bool:
    """Whether the line is a table's separator row: `|---|:--:|`, `--- | ---`."""
    cells = line.strip().removeprefix("|").removesuffix("|").split("|")
    return "|" in line and all(SEPARATOR_CELL_RE.fullmatch(cell) for cell in cells)


def blocks_of(lines: list[str]) -> list[Block]:
    """Every prose block of a file (rules 1 and 2 above).

    Fences are followed here, not taken from the loader's marks: it does not
    see a fence that opens on a list item's line or in a quote, and reads the
    prose after one as code.
    """
    checks = claim_checks()
    max_chars = checks.coherence().MAX_LINE_CHARS
    blocks: list[Block] = []
    current: list[tuple[int, str]] = []  # the lines of the open paragraph or item
    # The headings, each with its quote depth and the number of list items it
    # stands in. The last one is in force.
    headings = [(0, 0, "")]
    items: list[tuple[int, int]] = []  # see _still_open
    held: Held | None = None
    depth = 0
    table = False

    def end_block() -> None:
        if current:
            text = " ".join(part.strip() for _, part in current)
            blocks.append(Block(current[0][0], current[-1][0], text, headings[-1][2], False))
            current.clear()

    def enter(found: int, kept: int, body: str, item: bool) -> None:
        """End the block, go to the quote depth and the number of list items
        that a line stands in, and open the items it starts."""
        nonlocal depth
        end_block()
        del items[kept:]
        depth = found
        while headings[-1][0] > depth or headings[-1][1] > len(items):
            headings.pop()
        at = 0
        while item and (mark := ITEM_RE.match(body, at)):
            text_at = at + len(mark[0].rstrip()) + 1
            at = mark.end()
            # Text five or more spaces after its marker starts one after it.
            items.append((depth, at if text_at <= at < text_at + 4 else text_at))

    start = _frontmatter_end(lines)
    for no, line in enumerate(lines[start:], start + 1):
        if len(line) > max_chars:  # the loader names it in `skipped`
            end_block()
            continue
        line = line.expandtabs(4)
        body, marks = _unquote(line, held.depth if held else len(line))
        if held and (len(marks) < held.depth or _still_open(items, marks, body) < held.items):
            held = None  # the quote or the item that held it ended
            body, marks = _unquote(line, len(line))
        if held and held.mark != "-->":
            closing = FENCE_END_RE.match(body)
            if closing and closing[1].startswith(held.mark):
                held = None
            continue
        if held:
            _, closed, rest = body.partition("-->")
            if not closed:
                continue
            held = None
            body = body[:_indent(body)] + rest.lstrip()
        found, kept = len(marks), _still_open(items, marks, body)
        # Whether the line stands in the quote and the list items of the one above.
        same = found == depth and kept == len(items)
        inside = same and bool(current)
        under, table = table, table and same
        while True:
            item = not RULE_RE.match(body) and bool((FIRST_ITEM_RE if inside else ITEM_RE).match(body))
            at = 0
            while item and (mark := ITEM_RE.match(body, at)):
                at = mark.end()
            rest, marks = _unquote(body[at:], len(line))
            if not marks:
                break
            enter(found, kept, body, item)  # a quote on the line of an item: - > text
            found, kept, body = found + len(marks), len(items), rest
            inside = table = False
        rest = body[at:].lstrip()
        if rest.startswith("<!--"):
            lead = body[:len(body) - len(rest)]
            enter(found, kept, body, item)
            inside = table = False
            while rest.startswith("<!--"):
                _, closed, rest = rest[2:].partition("-->")  # "<!-->" closes itself
                if not closed:
                    held = Held("-->", depth, len(items))
                    break
                rest = rest.lstrip()
            if held:
                continue
            body = lead + rest
        if inside and UNDERLINE_RE.match(body):
            headings.append((depth, len(items), " ".join(part.strip() for _, part in current)))
            current.clear()
            continue
        opening = FENCE_RE.match(body, at)
        # Columns count from the item that a heading stands in.
        title = checks.HEADING_RE.match(body[items[kept - 1][1] if kept and items[kept - 1][0] == found else 0:])
        separator = not item and _is_separator(body)
        text = bool(body[at:].strip()) and not (opening or title or separator or RULE_RE.match(body, at))
        row = text and not item and (table or body.lstrip().startswith("|"))
        if text and not (item or row) and current and found <= depth:
            current.append((no, body))
            table = False
            continue
        if separator and not under:  # the line above is the header row
            if current and current[-1][0] == no - 1:
                if BAR_RE.search(current[-1][1]) and not ITEM_RE.match(current[-1][1]):
                    current.pop()
            elif blocks and blocks[-1].row and blocks[-1].last == no - 1:
                blocks.pop()
        enter(found, kept, body, item)
        if opening:
            held = Held(opening[1], depth, len(items))
        elif title:
            headings.append((depth, len(items), checks._heading_text(title)))
        elif row:
            blocks.append(Block(no, no, body.strip(), headings[-1][2], True))
        elif text:
            current.append((no, body))
        table = separator or (table and row)
    end_block()
    return blocks


# --- claims -------------------------------------------------------------------


def _parts(text: str) -> list[tuple[str, str]]:
    """The text in order, as ("text" or "code" or "comment", piece). A code
    span is backticks up to the next run of as many."""
    runs: dict[int, list[int]] = {}
    for run in re.finditer("`+", text):
        runs.setdefault(len(run[0]), []).append(run.start())
    last_close = text.rfind("-->")
    parts = []
    at = done = 0
    while mark := MARK_RE.search(text, at):
        at = mark.end()
        size = len(mark[0])
        end = 0
        if mark[0] == "<!--":
            if mark.start() + 2 <= last_close:
                end = text.find("-->", mark.start() + 2) + 3
        elif mark[0][0] == "`":
            starts = runs.get(size, [])
            nth = bisect_left(starts, at)
            if nth < len(starts):
                end = starts[nth] + size
        if end:
            kind = "comment" if mark[0] == "<!--" else "code"
            parts += [("text", text[done:mark.start()]), (kind, text[mark.start():end])]
            at = done = end
    return [*parts, ("text", text[done:])]


def read_citations(text: str) -> tuple[str, list[tuple[str, str, str]]]:
    """The text of a block or a heading with each citation as one NUL, and the
    citations as (kind, path, lines). Its list marker, its comments, and the
    backticks and parentheses that hold nothing but a run are gone."""
    cites: list[tuple[str, str, str]] = []
    source = ("", "")  # what a short citation takes over

    def take(match: re.Match) -> str:
        nonlocal source
        kind, _, target = match[0][1:-1].partition(":")
        if not kind:
            cites.append((*source, target))
            return "\0"
        target = target.strip()
        path = CITED_LINE_RE.sub("", target)
        if len(path) > MAX_PATH_CHARS:
            return match[0]
        cites.append((kind, path, target[len(path) + 1:]))
        if kind.startswith(("SRC", "AST")):
            source = (kind, path)
        return "\0"

    text = MARKERS_RE.sub("", text.replace("\0", "\ufffd"))
    if "<!--" in text:
        text = "".join(piece for kind, piece in _parts(text) if kind != "comment")
    text = CITE_RE.sub(take, text)
    for _ in range(4):  # a pair in a pair, as deep as anyone writes
        text = PAREN_RUN_RE.sub(r"\1", CODE_RUN_RE.sub(r"\2", text))
    return text, cites


def _left_by(run: re.Match) -> str:
    """What a run leaves in a row or a heading: one space, and each of its
    parentheses that pairs with one outside it. Before one of , . ; : ) and
    after a ( it leaves the text's own space only: the one between the run and
    that mark, if there is one."""
    closing = opening = 0
    for mark in re.findall("[()]", run[0]):
        if mark == "(":
            opening += 1
        elif opening:
            opening -= 1
        else:
            closing += 1
    inside = run.string.endswith("(", 0, run.start())
    start = run[1] if inside else " "
    end = run[2] if CLOSING_MARK_RE.match(run.string, run.end()) else " "
    own = run[2] if LONE_MARK_RE.match(run.string, run.end()) else ""
    if opening:
        return (")" * closing + " " if closing else start) + "(" * opening + own
    if closing:
        return ")" * closing + end
    return (start or own) if inside else end


def tidy(text: str, row: bool = False) -> str:
    """The text an id is made from. `text` comes from read_citations."""
    text = GAP_RE.sub(_left_by, " ".join(unicodedata.normalize("NFC", text).split()))
    if row:
        text = "".join(piece if kind == "code" else BAR_RE.sub(" | ", piece) for kind, piece in _parts(text))
        text = " ".join(text.split())
    start = START_RE.match(text)
    return text[start.end() if start else 0:].rstrip(EDGE_CHARS)


def claim_id(heading: str, text: str) -> str:
    """The id of a claim, from its normalized heading and text."""
    digest = hashlib.sha256(f"{heading}\n{text}".encode("utf-8")).hexdigest()
    return f"{ID_RECIPE}-{digest[:12]}"


def claims_of(block: Block) -> tuple[list[tuple[str, list[tuple[str, str, str]]]], bool]:
    """The (text, citations) of each claim of a block, and whether the block
    counts as uncited (rules 3 to 7 above)."""
    text, cites = read_citations(block.text)
    if not cites:
        return [], bool(tidy(text))

    def says(prose: str, least: int) -> bool:
        return len(prose) >= least and not JOINERS_RE.fullmatch(prose)

    if block.row:
        prose = tidy(text, row=True)
        return ([(prose, cites)], False) if says(prose, MIN_CLAIM_CHARS) else ([], True)
    claims: list[tuple[str, list[tuple[str, str, str]]]] = []
    uncited = False
    end = taken = 0
    for run in RUN_RE.finditer(text):
        prose = tidy(text[end:run.start()])
        end = run.end()
        first, taken = taken, taken + run[0].count("\0")
        if says(prose, MIN_CLAIM_CHARS):
            claims.append((prose, cites[first:taken]))
        elif claims:
            claims[-1][1].extend(cites[first:taken])
        else:
            uncited = True
    return claims, uncited or says(tidy(text[end:]), MIN_TAIL_CHARS)


def manual_lines(lines: list[str]) -> set[int]:
    """The line numbers of every [MANUAL] block, markers included. A block is
    an open marker and the first close marker of its name after it, as
    skf-hash-content.py pairs them. A name is 200 characters at the most."""
    text = "\n".join(lines)
    closes: dict[str, list[int]] = {}
    for match in MANUAL_CLOSE_RE.finditer(text):
        closes.setdefault(match.group(1).strip(), []).append(match.start())
    starts = [0, *(match.end() for match in re.finditer("\n", text))]
    found: set[int] = set()
    last = 0
    for match in MANUAL_OPEN_RE.finditer(text):
        ends = closes.get(match.group(1).strip(), [])
        at = bisect_left(ends, match.end())
        if at == len(ends):
            continue  # no close marker: no block
        first = max(bisect_right(starts, match.start()), last + 1)
        last = max(last, bisect_right(starts, ends[at]))
        found.update(range(first, last + 1))
    return found


def list_claims(package) -> tuple[list[dict], list[tuple[str, int]]]:
    """Every claim of a package in package order, and the (file, line) of each
    block that counts as uncited. A claim is {"id", "places", "heading",
    "text", "cites"}, its cites (kind, path, lines): the same heading and text in two places is one claim,
    with both places and the citations of both."""
    claims: dict[str, dict] = {}
    uncited = []
    for rel in package.ordered_files():
        lines = package.files[rel]
        manual = manual_lines(lines)
        for block in blocks_of(lines):
            found, bare = claims_of(block)
            if bare:
                uncited.append((rel, block.first))
            place = {"file": rel, "line": block.first}
            if not manual.isdisjoint(range(block.first, block.last + 1)):
                place["manual"] = True
            heading = tidy(read_citations(block.heading)[0])
            for text, cites in found:
                key = claim_id(heading, text)
                claim = claims.setdefault(key, {"id": key, "places": [], "heading": heading, "text": text, "cites": {}})
                if claim["places"][-1:] != [place]:
                    claim["places"].append(place)
                claim["cites"].update(dict.fromkeys(cites))
    return [{**claim, "cites": list(claim["cites"])} for claim in claims.values()], uncited


# --- the source at its commit ---------------------------------------------------


def _git(source_root: str, *args: str) -> bytes:
    """git's output. It never fetches. Raises ValueError, with git's own last
    error, when the command fails."""
    env = {k: v for k, v in os.environ.items() if k not in GIT_LOCATION_VARS}
    proc = subprocess.run(
        ["git", "-C", str(source_root), *args],
        stdin=subprocess.DEVNULL, capture_output=True, env={**env, "GIT_NO_LAZY_FETCH": "1"},
    )
    if proc.returncode:
        raise ValueError(proc.stderr.decode("utf-8", "replace").strip().rpartition("fatal: ")[2])
    return proc.stdout


def resolve_commit(source_root: str, commit: str) -> str:
    """The full id of the commit. Raises ValueError when git finds none."""
    try:
        out = _git(source_root, "rev-parse", "--verify", "--quiet", f"{commit}^{{commit}}").decode("ascii", "replace")
    except ValueError as exc:
        raise ValueError(f"git finds no commit {commit!r} in {source_root}. {exc}") from exc
    if not re.fullmatch(r"(?:[0-9a-f]{40}|[0-9a-f]{64})\n", out):
        raise ValueError(f"{commit!r} names no one commit in {source_root}")
    return out.strip()


def files_at(source_root: str, commit: str, paths) -> set[str]:
    """Which of the paths, taken from source_root, name a file of the commit.
    The commit's trees say it, so a clone without the files' contents answers
    too. A link is no file, and neither is a path that ends in a slash."""
    folder = _git(source_root, "rev-parse", "--show-prefix").decode("utf-8", "surrogateescape").rstrip("\n")
    try:
        tree = _git(source_root, "ls-tree", "-r", "-z", "--full-tree", commit)
    except ValueError as exc:
        raise ValueError(f"git cannot list the files of {commit} in {source_root}. {exc}") from exc
    files = set()
    for entry in tree.split(b"\0"):
        mode, _, name = entry.partition(b"\t")
        if mode.startswith(b"100"):
            files.add(name.decode("utf-8", "surrogateescape"))
    return {path for path in paths
            if not path.endswith("/") and posixpath.normpath(f"./{folder}{path}") in files}


def cited_files(claim: dict) -> list[str]:
    """The source files a claim cites, without their lines."""
    return [path for kind, path, _ in claim["cites"] if path and kind.removesuffix("-low") in FILE_KINDS]


# --- the ledger -----------------------------------------------------------------


def build_ledger(skill_dir, source_root: str | None = None, commit: str | None = None,
                 run_id: str | None = None) -> dict:
    """The ledger of a package with every claim unread. Raises ValueError when
    the package or the commit cannot be read."""
    package = claim_checks().coherence().load_package(skill_dir)
    if "SKILL.md" not in package.files:
        raise ValueError(f"the SKILL.md in {skill_dir} cannot be read")
    claims, uncited = list_claims(package)
    source = present = None
    if source_root is not None:
        source = resolve_commit(source_root, commit or "")
        present = files_at(source_root, source, dict.fromkeys(f for claim in claims for f in cited_files(claim)))

    def unread(claim: dict) -> str:
        if any(present is None or path in present for path in cited_files(claim)):
            return "not-sampled"
        return "qmd-only" if all(kind.startswith("QMD") for kind, _, _ in claim["cites"]) else "no-source"

    ledger = {
        "schema_version": SCHEMA_VERSION,
        "run_id": run_id,
        "source": source,
        "rules": RULES,
        "sample": None,
        "counts": {"claims": len(claims), "uncited": len(uncited), "read": 0, "carried": 0,
                   **dict.fromkeys(READINGS, 0), "unread": len(claims)},
    }
    if package.skipped:
        ledger["skipped"] = package.skipped
    ledger["claims"] = [{"id": c["id"], "places": c["places"], "unread": unread(c)} for c in claims]
    return ledger


def render(ledger: dict) -> str:
    """The ledger as JSON, one claim a line."""
    head = "".join(f" {json.dumps(key)}: {json.dumps(value, ensure_ascii=False)},\n"
                   for key, value in ledger.items() if key != "claims")
    rows = ",\n".join(f"  {json.dumps(claim, ensure_ascii=False)}" for claim in ledger["claims"])
    return f'{{\n{head} "claims": [\n{rows}\n ]\n}}\n'


def write_ledger(path: Path, text: str) -> None:
    """Write through a temporary file and a rename. The temporary name holds
    `.skf-`, which Rename Skill and Drop Skill take for SKF's own."""
    tmp = path.with_name(f"{path.name}.{os.getpid()}-{secrets.token_hex(4)}.skf-tmp")
    try:
        with open(tmp, "xb") as fh:
            # A file name that is no UTF-8 is written as a JSON escape.
            fh.write(text.encode("utf-8", "backslashreplace"))
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="claims-ledger",
        description="The claims ledger of a skill package: every cited claim, under an id that lasts.",
        epilog="Example:\n  uv run claims-ledger.py list --skill-dir skills/my-skill/1.0.0/my-skill",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    commands = parser.add_subparsers(dest="command", required=True)
    listing = commands.add_parser("list", help="Write the ledger of a package with every claim unread.")
    listing.add_argument("--skill-dir", required=True, metavar="DIR", help="The skill package (the folder with SKILL.md).")
    listing.add_argument("--source-root", metavar="DIR", help="The source tree the skill was made from (with --commit).")
    listing.add_argument("--commit", metavar="COMMIT", help="The commit the skill pins (with --source-root).")
    listing.add_argument("--output", metavar="FILE",
                         help="Write the ledger to this file; stdout then carries only its summary.")
    return parser


def _fail(exit_code: int, code: str, message: str) -> int:
    """Print the error as JSON, the home folder in it as `~`: git names paths in full."""
    home = os.path.expanduser("~").rstrip("/\\")
    for path in {home, os.path.realpath(home)} if os.path.isabs(home) else ():
        for form in {path, path.replace("\\", "/"), path.replace("\\", "\\\\")}:  # as Python, git and repr() write it
            message = re.sub(rf"(?<![\w.-]){re.escape(form)}(?![\w.-])", lambda _: "~", message)
    print(json.dumps({"error": " ".join(message.split())[:600], "code": code}, indent=2))
    return exit_code


def main(argv=None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    if (args.source_root is None) != (args.commit is None):
        parser.error("--source-root and --commit go together")
    name = LEDGER_NAME_RE.fullmatch(Path(args.output).name) if args.output else None
    try:
        ledger = build_ledger(args.skill_dir, args.source_root, args.commit, name.group(1) if name else None)
    except FileNotFoundError as exc:
        return _fail(1, "HELPER_MISSING", str(exc))
    except ValueError as exc:
        return _fail(2, "INVALID_INPUT", str(exc))
    except Exception as exc:  # reported in one line, never a traceback
        return _fail(1, "LIST_FAILED", f"{type(exc).__name__}: {exc}")
    text = render(ledger)
    if not args.output:
        print(text, end="")
        return 0
    try:
        write_ledger(Path(args.output), text)
    except (OSError, ValueError) as exc:  # a ValueError: the path names no file
        return _fail(1, "WRITE_FAILED", f"cannot write the ledger: {exc}")
    summary = {"source": ledger["source"], "counts": ledger["counts"], "skipped": ledger.get("skipped", []),
               "output": args.output}
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    raise SystemExit(main())
