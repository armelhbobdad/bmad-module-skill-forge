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

  1. Files are read in package order, SKILL.md first. Left out: frontmatter,
     fenced lines, HTML comment lines, the separator row of a table and the
     header row above it.
  2. A block is a paragraph, a list item at any depth or a table row. A blank
     line, a heading, a fence or a new item ends it, and so do a comment, a
     rule (`---`) and the start of a quote. The mark of a quote (`>`) is no
     text. After its separator, a table's rows need no bar at the start. A
     heading is a line of `#`: an underlined one is read as a paragraph.
  3. A citation is [SRC:x], [AST:x], [EXT:x], [QMD:x] or [DOC:x], each with an
     optional -low, with or without backticks. [:L12] and [:L12-L20] take the
     path of the SRC or AST citation before them in the block.
  4. Citations with only spaces, any of , ; · . & ( ) / and the words "and" or
     "to" between them are one run.
  5. The claim is the text from the end of the run before to the start of this
     one. A table row is one claim with all its citations.
  6. Text under 12 characters is a label: its citations join the claim before
     it in the block, or the block counts as uncited.
  7. A block with no citation, or with 25 or more characters after its last
     run, counts as uncited. A block counts once. It is counted, never judged.

A text is compared without its citations and its list marker, with each run of
whitespace as one space and none of ` .;,·|:()` at either end. Case and
Markdown marks stay. The id is "c1-" and the first 12 hex digits of the SHA-256
of heading + newline + text, the heading being the nearest one above. It holds
no file, line or citation, so a claim keeps its id when the text around it, its
place or its citation changes, and gets a new one when a word of it changes.
"c1" names this recipe: a change that moves an id makes it "c2".

CLI:
  uv run claims-ledger.py list --skill-dir <package>
                          [--source-root <dir> --commit <commit>] [--output <file>]

  --source-root  the source tree the skill was made from, or a folder of its
                 git repository; with --commit, a claim whose citations name no
                 file of that commit is marked no-source. Files are looked up
                 in the commit, never in the working tree.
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
           "manual": true inside a [MANUAL] block. The same text under the
           same heading in two places is one claim.
  unread   not-sampled, qmd-only (it cites QMD notes alone) or no-source (no
           SRC, AST or DOC citation names a file, or none names one that
           exists at --commit)

Exit codes:
  0: the ledger was written
  1: it could not be written, a sibling script or git is missing, or the
     listing failed
  2: usage error, the folder holds no SKILL.md to read, or --source-root is in
     no git repository that holds --commit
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

# A cited path may hold a pair of brackets: app/[slug]/page.tsx.
CITE = r"\[(?:(?:SRC|AST|EXT|QMD|DOC)(?:-low)?:|(?=:L\d))(?:[^\[\]]|\[[^\[\]]*\])*\]"
CITE_RE = re.compile(CITE)
# Backticks around a citation, or around a run of them.
WRAPPED_RE = re.compile(rf"`({CITE}(?:(?:[\s,;·.&()/]|and\b|to\b)*{CITE})*)`")
CITED_LINE_RE = re.compile(r":L\d.*$")
FILE_KINDS = ("SRC", "AST", "DOC")

QUOTE_RE = re.compile(r"\s*(?:>\s*)+")
ITEM_RE = re.compile(r"^\s*(?:[-*+]|[0-9]{1,9}[.)])(?:\s+|$)")
# A fence may open on the line of a list item: "- ```sh".
FENCE_RE = re.compile(r"\s*(?:(?:[-*+]|[0-9]{1,9}[.)])[ \t]+)*(`{3,}(?=[^`]*$)|~{3,})")
FENCE_END_RE = re.compile(r"\s*(`{3,}|~{3,})\s*$")
RULE_RE = re.compile(r"\s*([-*_=])(?:[ \t]*\1){2,}\s*$")
BAR_RE = re.compile(r"(?<!\\)\|")
SEPARATOR_CELL_RE = re.compile(r"\s*:?-+:?\s*")
# No "<" in a name: a run of broken markers is then read once, not once each.
MANUAL_OPEN_RE = re.compile(r"<!--\s*\[MANUAL:([^\]<]+)\]\s*-->")
MANUAL_CLOSE_RE = re.compile(r"<!--\s*\[/MANUAL:([^\]<]+)\]\s*-->")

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


def _frontmatter_end(lines: list[str]) -> int:
    """The line number that closes the file's frontmatter, or 0 when it has
    none. A file that opens with a rule (`---`) has no key under it."""
    if not lines or lines[0].rstrip() != "---":
        return 0
    if len(lines) < 2 or not re.match(r"#|[\w-]+[ \t]*:", lines[1]):
        return 0
    return next((no for no, line in enumerate(lines[1:], 2) if line.rstrip() == "---"), 0)


def _drop_comment(line: str, inside: bool) -> tuple[str, bool]:
    """The line without the HTML comments it starts with (or continues), and
    whether one is still open at its end."""
    while True:
        if inside:
            _, closed, line = line.partition("-->")
            if not closed:
                return "", True
            inside = False
        elif line.lstrip().startswith("<!--"):
            line = line.lstrip()[4:]
            inside = True
        else:
            return line, False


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
    current: list[tuple[int, str]] = []
    heading = ""
    fence: tuple[str, bool] | None = None
    comment = table = quoted = False

    def end_block() -> None:
        if current:
            text = " ".join(part.strip() for _, part in current)
            blocks.append(Block(current[0][0], current[-1][0], text, heading, False))
            current.clear()

    start = _frontmatter_end(lines)
    for no, line in enumerate(lines[start:], start + 1):
        if len(line) > max_chars:  # the loader names it in `skipped`
            end_block()
            continue
        quote = QUOTE_RE.match(line)
        body = line[quote.end():] if quote else line
        enters_quote = bool(quote) and not quoted
        quoted = bool(quote)
        if fence:
            if quoted or not fence[1]:
                closing = FENCE_END_RE.match(body)
                if closing and closing.group(1).startswith(fence[0]):
                    fence = None
                continue
            fence = None  # the quote that held the fence ended
        rest, comment = _drop_comment(body, comment)
        if rest != body or enters_quote:
            end_block()
            table = False
        body = rest
        opening = FENCE_RE.match(body)
        title = checks.HEADING_RE.match(body)
        if opening:
            end_block()
            table = False
            fence = (opening.group(1), quoted)
        elif title:
            end_block()
            table = False
            heading = checks._heading_text(title)
        elif not body.strip() or RULE_RE.match(body):
            end_block()
            table = False
        elif _is_separator(body):
            if not table:  # the line above is the header row
                if current and current[-1][0] == no - 1:
                    if BAR_RE.search(current[-1][1]) and not ITEM_RE.match(current[-1][1]):
                        current.pop()
                elif blocks and blocks[-1].row and blocks[-1].last == no - 1:
                    blocks.pop()
            end_block()
            table = True
        elif ITEM_RE.match(body):
            end_block()
            table = False
            current.append((no, body))
        elif body.lstrip().startswith("|") or (table and BAR_RE.search(body)):
            end_block()
            blocks.append(Block(no, no, body.strip(), heading, True))
        else:
            table = False
            current.append((no, body))
    end_block()
    return blocks


# --- claims -------------------------------------------------------------------


def normalize(text: str) -> str:
    """The text an id is made from."""
    text = ITEM_RE.sub("", CITE_RE.sub(" ", text))
    return " ".join(text.split()).strip(" .;,·|:()")


def claim_id(heading: str, text: str) -> str:
    """The id of a claim, from its normalized heading and text."""
    digest = hashlib.sha256(f"{heading}\n{text}".encode("utf-8")).hexdigest()
    return f"{ID_RECIPE}-{digest[:12]}"


def claims_of(block: Block) -> tuple[list[tuple[str, list[str]]], bool]:
    """The (text, citations) of each claim of a block, and whether the block
    counts as uncited (rules 3 to 7 above)."""
    text = WRAPPED_RE.sub(r"\1", block.text)
    found = list(CITE_RE.finditer(text))
    if not found:
        return [], bool(normalize(text))
    cites = []
    path = ""
    for match in found:
        kind, _, target = match.group()[1:-1].partition(":")
        if not kind:
            cites.append(f"{path}:{target}")
            continue
        cites.append(f"{kind}:{target.strip()}")
        if kind.startswith(("SRC", "AST")):
            path = CITED_LINE_RE.sub("", cites[-1])
    if block.row:
        prose = normalize(text)
        return ([(prose, cites)], False) if len(prose) >= MIN_CLAIM_CHARS else ([], True)
    claims: list[tuple[str, list[str]]] = []
    uncited = False
    start = 0
    # Rule 4 needs no line of its own: what stands between two citations of one
    # run is under 12 characters, so rule 6 joins them.
    for match, cite in zip(found, cites):
        prose = normalize(text[start:match.start()])
        start = match.end()
        if len(prose) >= MIN_CLAIM_CHARS:
            claims.append((prose, [cite]))
        elif claims:
            claims[-1][1].append(cite)
        else:
            uncited = True
    return claims, uncited or len(normalize(text[start:])) >= MIN_TAIL_CHARS


def manual_lines(lines: list[str]) -> set[int]:
    """The line numbers of every [MANUAL] block, markers included. A block is
    an open marker and the first close marker of its name after it, as
    skf-hash-content.py pairs them."""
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
    "text", "cites"}: the same heading and text in two places is one claim,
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
            heading = normalize(block.heading)
            for text, cites in found:
                key = claim_id(heading, text)
                claim = claims.setdefault(key, {"id": key, "places": [], "heading": heading, "text": text, "cites": {}})
                if claim["places"][-1:] != [place]:
                    claim["places"].append(place)
                claim["cites"].update(dict.fromkeys(cites))
    return [{**claim, "cites": list(claim["cites"])} for claim in claims.values()], uncited


# --- the source at its commit ---------------------------------------------------


def _git(source_root: str, *args: str, stdin: bytes | None = None) -> bytes | None:
    """git's output, or None when the command fails. It never fetches."""
    env = {k: v for k, v in os.environ.items() if k not in GIT_LOCATION_VARS}
    proc = subprocess.run(
        ["git", "-C", str(source_root), *args],
        input=stdin, stdin=None if stdin is not None else subprocess.DEVNULL,
        capture_output=True, env={**env, "GIT_NO_LAZY_FETCH": "1"},
    )
    return proc.stdout if proc.returncode == 0 else None


def resolve_commit(source_root: str, commit: str) -> str:
    """The full id of the commit. Raises ValueError when no repository at
    source_root holds it."""
    out = _git(source_root, "rev-parse", "--verify", "--quiet", f"{commit}^{{commit}}")
    if not out:
        raise ValueError(f"{source_root} is in no git repository that holds the commit {commit}")
    return out.decode("ascii").strip()


def files_at(source_root: str, commit: str, paths) -> set[str]:
    """Which of the paths, taken from source_root, name a file of the commit."""
    prefix = _git(source_root, "rev-parse", "--show-prefix")
    if prefix is None:
        raise ValueError(f"{source_root} is in no git repository")
    folder = prefix.decode("utf-8", "surrogateescape").rstrip("\n")
    # One `cat-file` for all. It stops at a ./ path that leaves the repository,
    # so each path is given from the repository's root, and those are left out.
    asked = {path: posixpath.normpath(f"./{folder}{path}") for path in paths}
    asked = {path: full for path, full in asked.items() if full.split("/")[0] not in (".", "..")}
    lines = "".join(f"{commit}:{full}\n" for full in asked.values())
    out = _git(source_root, "cat-file", "--batch-check=%(objecttype)", stdin=lines.encode("utf-8", "surrogateescape"))
    if out is None:
        raise ValueError(f"git cannot read the commit {commit} in {source_root}")
    return {path for path, kind in zip(asked, out.split(b"\n")) if kind == b"blob"}


def cited_files(claim: dict) -> list[str]:
    """The source files a claim cites, without their lines."""
    parts = [cite.partition(":") for cite in claim["cites"]]
    files = [CITED_LINE_RE.sub("", target) for kind, _, target in parts if kind.removesuffix("-low") in FILE_KINDS]
    return [path for path in files if path]


# --- the ledger -----------------------------------------------------------------


def build_ledger(skill_dir, source_root: str | None = None, commit: str | None = None,
                 run_id: str | None = None) -> dict:
    """The ledger of a package with every claim unread. Raises ValueError when
    the package or the commit cannot be read."""
    package = claim_checks().coherence().load_package(skill_dir)
    claims, uncited = list_claims(package)
    source = present = None
    if source_root is not None:
        source = resolve_commit(source_root, commit or "")
        present = files_at(source_root, source, dict.fromkeys(f for claim in claims for f in cited_files(claim)))

    def unread(claim: dict) -> str:
        if any(present is None or path in present for path in cited_files(claim)):
            return "not-sampled"
        return "qmd-only" if all(cite.startswith("QMD") for cite in claim["cites"]) else "no-source"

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
    print(json.dumps({"error": " ".join(message.split())[:300], "code": code}, indent=2))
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
    except OSError as exc:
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
