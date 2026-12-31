#!/usr/bin/env python3
"""The first `|api:` line of a docs-only skill and of a reference app.

- #1268: Create Skill's compile.md §3 took the `|api:` names from the top 10
  exports of the extraction inventory. A docs-only inventory holds no export
  and no `top_exports`; its only names are the `t3_items` names, which
  metadata.json `exports` also lists and which are often ids such as
  `page#concept-0`. Since #1259 Export Skill keeps a docs-only skill's prior
  `|api:` names first on every export and Update Skill never reads one as
  stale, so ids written here stayed ahead of the table's real API names. For
  a `docs-only` brief §3 now takes the first 10 names of the
  `## Key API Summary` rows §2 assembled, read with the words Export Skill
  §3b item 2 uses, marks a name `()` only when the provenance map gives it a
  function kind, never takes a `t3_items` name the table does not give, and
  omits the line when the table gives no name. A source brief's line is
  unchanged.
- A reference app teaches the surfaces of its `## Pattern Surface` table, and
  its inventory's top exports are the app's internal functions: a CLI's skill
  named `NewCmdApi()` where it teaches `gh api`. §3 now takes 10 surfaces of
  that table, a command by its words before the first argument or option, and
  Export Skill reads a row the same way. The tables of two real skills, kept in
  test/fixtures/pattern-surface/, show which names that gives: `names` and
  `rank` below follow the words of the rule, step by step.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parent.parent
SRC = REPO / "skills"
FRAGMENT = REPO / "changes" / "create-snippet-api-docs-only.yaml"
COMPILE = SRC / "skf-create-skill" / "references" / "compile.md"
# The snippet's content rules: export's snippet step and update-skill's write.md §5 both follow them.
SNIPPET = SRC / "bmod-skf" / "scripts" / "shared" / "references" / "snippet-content-rules.md"

CODE = "- **api**: Top 10 exports from extraction inventory, append `()` to function names. "
DOCS_ONLY = ("For a `docs-only` brief (`source_type: \"docs-only\"`), take instead the first 10 names of the rows of the "
             "`## Key API Summary` table §2 assembled, in row order, each once, and for a reference app (`scope.type: \"reference-app\"`) "
             "10 surfaces of its `## Pattern Surface` table, each once: ")
ORDER = ("first one name for each row, the first its cell gives, and only one for all commands of three words or more that share their "
         "first two (`qmd collection add` and `qmd collection list`), then, in a second pass over the rows, the names left")
READING = ("without backticks, `()`, a module qualifier (`cognee.add` is `add`) or generic parameters "
           "(`Meta<T = Args>` is `Meta`), a command by its words before the first argument or option "
           "(`qmd get FILE [-l N]` is `qmd get`, and options alone give no name), and split a cell that names several on `/`, "
           "one that names commands on commas too, where a part that holds only a subcommand takes the command words before it "
           "(`qmd collection list` / `show NAME` is `qmd collection list` and `qmd collection show`)")
SAME = ("A `prior_api` name stands for a row's name when it is that part of the cell as the table writes it, or is the same once read "
        "this way (`qmd get FILE` for `qmd get`, `show NAME` for `qmd collection show`): it stays as written, and the row adds no "
        "second one.")
KIND = ("Such a name takes `()` when its `export_type` in the provenance map §1c staged is a function, and is written "
        "bare for any other kind or when the map gives no kind for it.")
NEVER = ("Never take a name the table does not give (a `t3_items` id such as `page#concept-0`, or an internal function of "
         "the app), and omit the line when the table gives no name.")


def _section(text: str, start: str, end: str | None) -> str:
    """The text from marker `start` up to marker `end` (or the end of the text)."""
    assert text.count(start) == 1, f"marker {start!r} must occur once"
    body = text[text.index(start):]
    if end is not None:
        assert end in body, f"marker {end!r} missing after {start!r}"
        body = body[:body.index(end)]
    return body


def _line(text: str, start: str) -> str:
    """The one line of `text` that starts with `start`."""
    [line] = [line for line in text.split("\n") if line.startswith(start)]
    return line


def _api_line() -> str:
    snippet = _section(COMPILE.read_text(encoding="utf-8"), "### 3. Build context-snippet.md Content", "### 4. ")
    return _line(snippet, "- **api**:")


def test_a_docs_only_brief_and_a_reference_app_take_their_tables_rows():
    """#1268: the code-skill clause stays word for word; a docs-only brief takes the table's row names, each once,
    with `()` only for a function kind the provenance map gives, and never a `t3_items` name the table does not.
    A reference app does the same with the table its assembly writes."""
    assembly = COMPILE.with_name("assembly-reference-app.md").read_text(encoding="utf-8")
    assert "\n## Pattern Surface\n\n| # | File | Surface | Purpose |\n" in assembly
    assert _api_line() == CODE + DOCS_ONLY + ORDER + ". Read a row's name " + READING + ". " + KIND + " " + NEVER


def test_the_row_name_reading_is_export_skills():
    """#1268: Create Skill reads a row's name with the words Export Skill §3b item 2 uses, so the first export
    finds the names the first line wrote and adds no second spelling of one."""
    single = _section(SNIPPET.read_text(encoding="utf-8"), "### 3b. Single Skills", "### 3c. ")
    rank = _line(single, "2. ")
    assert rank.count(f"{READING}. Split a Key Components cell on commas. {SAME} Take each name once,") == 1
    assert rank.count(f"for a reference app, the surfaces of its `## Pattern Surface` rows: {ORDER}); then the metadata.json") == 1
    assert _api_line().count(READING) == 1


def cells(table: str, column: str) -> list[str]:
    head, _, *rows = [[cell.strip() for cell in re.split(r"(?<!\\)\|", line)[1:-1]] for line in table.strip().splitlines()]
    return [row[head.index(column)] for row in rows]


def cut(command: str) -> str:
    """The words of a command before its first argument or option."""
    words = command.split()
    end = next((at for at, word in enumerate(words) if re.match(r"[-\[<{(]|[A-Z][A-Z_]*(?![a-z_])", word)), len(words))
    return " ".join(words[:end])


def names(cell: str) -> list[tuple[str, str]]:
    """(the name, the part of the cell as it is written) of each command of a cell, in order."""
    parts = re.split(r"[/,](?=(?:[^`]*`[^`]*`)*[^`]*\Z)", cell)
    written = [span[1] if (span := re.search("`([^`]*)`", part)) else part.strip() for part in parts]
    first = cut(written[0]).split()
    found = [(cut(text) if not at or cut(text).split()[:1] == first[:1] else " ".join([*first[:-1], cut(text)]).strip(), text)
             for at, text in enumerate(written)]
    return [(name, text) for name, text in found if name and cut(text)]


def rank(prior: list[str], rows: list[str], limit: int = 10) -> list[str]:
    line, groups = list(prior), set()
    known = {spelling for name in prior for spelling in (name, cut(name))}
    late = []
    for row in rows:
        for at, (name, written) in enumerate(names(row)):
            group = tuple(name.split()[:2]) if len(name.split()) > 2 else None
            if {name, written, cut(written)} & known:
                continue
            (late if at or group in groups else line).append(name)
            groups |= {group} - {None}
    return list(dict.fromkeys(line + late))[:limit]


TABLES = REPO / "test" / "fixtures" / "pattern-surface"


@pytest.mark.parametrize(("skill", "expected"), [
    ("qmd-cli", ["qmd", "qmd collection add", "qmd context add", "qmd ls", "qmd update", "qmd embed", "qmd search", "qmd vsearch",
                 "qmd query", "qmd get"]),
    ("cocoindex-code-cli", ["ccc", "ccc init", "ccc index", "ccc search", "ccc grep", "ccc duplicates", "ccc status", "ccc doctor",
                            "ccc reset", "ccc mcp"]),
])
def test_the_ten_names_of_two_real_tables(skill, expected):
    """Each is a command that exists, and no group of commands fills the line."""
    assert rank([], cells((TABLES / f"{skill}.md").read_text(encoding="utf-8"), "Surface")) == expected


@pytest.mark.parametrize(("cell", "expected"), [
    ("`qmd collection list` / `show NAME` / `rename OLD NEW`", ["qmd collection list", "qmd collection show", "qmd collection rename"]),
    ("`ccc daemon status` / `restart` / `stop`", ["ccc daemon status", "ccc daemon restart", "ccc daemon stop"]),
    ("`qmd pull [--refresh]` / `qmd cleanup [--dry-run]`", ["qmd pull", "qmd cleanup"]),
    ("`status`, `doctor`, `cleanup [--dry-run]`, `pull`", ["status", "doctor", "cleanup", "pull"]),
    ("`qmd ls [COLLECTION[/PATH]]`", ["qmd ls"]),
    ("`-n`, `--all`, `--filter JSON`", []),
])
def test_what_a_cell_names(cell, expected):
    assert [name for name, _ in names(cell)] == expected


def test_a_second_pass_takes_the_names_left():
    rows = ["`x db list` / `drop NAME`", "`x db add NAME`", "`x run`"]
    assert rank([], rows) == ["x db list", "x run", "x db drop", "x db add"]
    assert rank([], rows, 3) == ["x db list", "x run", "x db drop"]


@pytest.mark.parametrize("rows", [
    ["`acme init [DIR]`", "`acme db list` / `show NAME`", "`acme build TARGET [--watch]`", "`acme deploy`"],
    cells((TABLES / "cocoindex-code-cli.md").read_text(encoding="utf-8"), "Surface")[1:12],
])
def test_a_line_an_earlier_release_wrote_stays_as_it_is(rows):
    """That release took each part of a cell with its arguments, also for a docs-only skill of a command-line tool."""
    prior = [text for row in rows for _, text in names(row)]
    assert any(cut(name) != name for name in prior)
    assert rank(prior, rows, 20) == prior
    assert rank(prior[:-1], rows, 20) == [*prior[:-1], names(rows[-1])[-1][0]]


def test_the_fragment_says_to_edit_a_line_an_earlier_run_filled_with_ids():
    """#1268: ids an earlier run wrote into the `|api:` line stay as prior names on every export, so the fragment
    says to delete the line by hand and export again."""
    fragment = yaml.safe_load(FRAGMENT.read_text(encoding="utf-8"))
    assert (fragment["type"], fragment["scope"], fragment["issues"]) == ("fixed", "skf-create-skill", [1268])
    summary = fragment["summary"]
    for claim in ("Create Skill now writes the first `|api:` line of a docs-only skill from the names of its "
                  "`## Key API Summary` table, in row order.",
                  "A line an earlier run already filled with item ids keeps them: delete the `|api:` line from the "
                  "`context-snippet.md` of the skill's active version, then export the skill again, which takes "
                  "the line's names from the table."):
        assert claim in summary, claim
    assert "\u2014" not in summary and "\u00a7" not in summary
