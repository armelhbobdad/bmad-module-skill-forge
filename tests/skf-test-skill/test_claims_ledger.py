"""Unit tests for skills/skf-test-skill/scripts/claims-ledger.py.

The claims of a package and their ids are what later runs compare, so most of
this pins them: ids of real skills (test/fixtures/claims-ledger-ids.json), the
edits that must not move an id and the one that must, and the listing rules on
the Markdown shapes that could hide a claim or split one.
"""

import importlib.util
import json
import os
import re
import subprocess
import sys
import unicodedata
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "skills" / "skf-test-skill" / "scripts" / "claims-ledger.py"
PINNED = json.loads((REPO / "test" / "fixtures" / "claims-ledger-ids.json").read_text(encoding="utf-8"))["rows"]

spec = importlib.util.spec_from_file_location("claims_ledger", SCRIPT)
led = importlib.util.module_from_spec(spec)
spec.loader.exec_module(led)

HEAD = "---\nname: pkg\ndescription: A skill.\n---\n"


def package(root: Path, body, **files) -> Path:
    """A skill package: SKILL.md holds the frontmatter and the body (text, or
    bytes as they are); each other file is references/<name>.md."""
    root.mkdir(parents=True, exist_ok=True)
    (root / "SKILL.md").write_bytes(body if isinstance(body, bytes) else (HEAD + body).encode("utf-8"))
    for name, text in files.items():
        (root / "references").mkdir(exist_ok=True)
        (root / "references" / f"{name}.md").write_bytes(text.encode("utf-8"))
    return root


def listed(root: Path, body, **files) -> tuple[list[dict], list]:
    """The claims of a package, each citation written as KIND:path:lines, and
    its uncited blocks."""
    loaded = led.claim_checks().coherence().load_package(package(root, body, **files))
    claims, uncited = led.list_claims(loaded)
    for claim in claims:
        claim["cites"] = [f"{kind}:{path}" + (f":{lines}" if lines else "") for kind, path, lines in claim["cites"]]
    return claims, uncited


def ids(root: Path, body, **files) -> list[str]:
    return [claim["id"] for claim in listed(root, body, **files)[0]]


# --- ids ------------------------------------------------------------------------


@pytest.mark.parametrize("row", PINNED, ids=[f"{row['skill']} {row['place']}" for row in PINNED])
def test_the_id_of_a_real_claim_holds(tmp_path, row):
    text = f"# Top\n\n## {row['heading']}\n\n" + "\n".join(row["lines"]) + "\n"
    assert ids(tmp_path / "lf", text) == row["ids"]
    assert ids(tmp_path / "crlf", (HEAD + text).replace("\n", "\r\n").encode("utf-8")) == row["ids"]


def test_twenty_real_claims_are_pinned():
    assert len({claim for row in PINNED for claim in row["ids"]}) >= 20


FETCH = "## Fetch\n\n1. `fetch(url)` retries three times [SRC:net.py:L10].\n2. It raises `Timeout` after that [AST:net.py:L20]\n"
STORE = "## Store\n\n| Key | Meaning |\n|---|---|\n| `ttl` | seconds to keep a page | [SRC:store.py:L5] |\n"


@pytest.mark.parametrize(
    "body",
    [
        pytest.param("## Fetch\n\nA new paragraph, with no source.\n\n" + FETCH[10:] + STORE, id="a paragraph before"),
        pytest.param(STORE + "\n" + FETCH, id="a moved section"),
        pytest.param("\n\n\n" + FETCH + "\n\n" + STORE, id="other line numbers"),
        pytest.param((FETCH + STORE).replace("[SRC:net.py:L10]", "[SRC:net.py:L11] [SRC:new.py:L1-L9]"), id="another cited path"),
        pytest.param((FETCH + STORE).replace("[SRC:net.py:L10]", "`[SRC:net.py:L10] · [:L12]`"), id="backticks"),
        pytest.param((FETCH + STORE).replace("1. ", "3. ").replace("2. ", "* "), id="another list marker"),
        pytest.param((FETCH + STORE).replace("retries three", "retries\n   three"), id="another line break"),
        pytest.param((FETCH + STORE).replace("## Fetch", "#### 2. Fetch ##"), id="another heading level and number"),
    ],
)
def test_an_edit_elsewhere_keeps_every_id(tmp_path, body):
    before = ids(tmp_path / "before", FETCH + STORE)
    assert len(before) == 3
    assert sorted(ids(tmp_path / "after", body)) == sorted(before)


RUNS = [
    "`[SRC:a.py:L1]`", "``[SRC:a.py:L1]``", "([SRC:a.py:L1])", "( [SRC:a.py:L1] )", "(`[SRC:a.py:L1]`)", "`([SRC:a.py:L1])`",
    "[SRC:a.py:L1] [AST:b.py:L2]", "[SRC:a.py:L1], [AST:b.py:L2]", "[SRC:a.py:L1]; [:L2]", "[SRC:a.py:L1] · [:L2]", "[SRC:a.py:L1]. [:L2]",
    "[SRC:a.py:L1] & [:L2]", "[SRC:a.py:L1]/[:L2]", "[SRC:a.py:L1] and [:L2]", "[SRC:a.py:L1] to [:L2]", "[SRC:a.py:L1] ([:L2])",
    "([SRC:a.py:L1]) ([:L2])", "([SRC:a.py:L1]), [:L2]", "([SRC:a.py:L1] and [:L2])", "([SRC:a.py:L1] ([:L2]))",
    "`[SRC:a.py:L1]` and `[:L2]`", "`[SRC:a.py:L1] · [:L2]`", "(`[SRC:a.py:L1]` · `[:L2]`)", "[SRC:app/[[...slug]]/page.tsx:L1]",
    "[SRC:a.py:L1] and, to ( / ) and & to / and [:L2]",
]
PLACES = {
    "a text": "## Run\n\nIt opens the store once @ and then it closes it again [SRC:z.py:L9]\n",
    "a row": "## Run\n\n| `x` | it opens the store @ once | a note |\n",
    "a cell": "## Run\n\n| `x` | it opens the store, then | @ | a note |\n",
    "a parenthesis": "## Run\n\n| `x` | it opens the store (once @) | a note |\n",
    "a parenthesis at its start": "## Run\n\n| `x` | it opens the store (@ once) | a note |\n",
    "a row before a comma": "## Run\n\n| `x` | it opens the store @, once | a note |\n",
    "a heading before a colon": "## Run @: it\n\nIt opens the store once [SRC:z.py:L9]\n",
    "a heading": "## Run @ it\n\nIt opens the store once [SRC:z.py:L9]\n",
    "an underlined heading": "Run @ it\n---\n\nIt opens the store once [SRC:z.py:L9]\n",
}


@pytest.mark.parametrize("place", PLACES)
def test_a_run_of_citations_is_one_space_however_it_is_written(tmp_path, place):
    body = PLACES[place]
    before = ids(tmp_path / "before", body.replace("@", "[SRC:a.py:L1]"))
    assert before
    moved = [run for nth, run in enumerate(RUNS) if ids(tmp_path / str(nth), body.replace("@", run)) != before]
    assert moved == []


def test_a_heading_has_the_same_text_with_and_without_a_citation(tmp_path):
    claim = "\n\nIt opens the store once [SRC:z.py:L9]\n"
    want = ids(tmp_path / "bare", "## Fetch a page" + claim)
    for nth, title in enumerate(("## Fetch a page [SRC:a.py:L1]", "## Fetch a page (`[SRC:a.py:L1]` and `[:L2]`)", "## Fetch a page <!-- old -->",
                                 "Fetch a page `[SRC:a.py:L1]`\n===", "Fetch\na page\n-")):
        assert ids(tmp_path / str(nth), title + claim) == want, title


def test_a_parenthesis_that_opens_outside_the_run_stays(tmp_path):
    row = "| `x` | it opens the store (once {}{} and closes it | a note |\n"
    claims, _ = listed(tmp_path / "one", row.format("[SRC:a.py:L1]", ")"))
    assert claims[0]["text"] == "`x` | it opens the store (once) and closes it | a note"
    assert ids(tmp_path / "two", row.format("[SRC:a.py:L1]", "), [SRC:b.py:L2]")) == [claims[0]["id"]]
    claims, _ = listed(tmp_path / "after", "| `x` | it opens [SRC:a.py:L1] ([:L2] once) and closes it | a note |\n")
    assert claims[0]["text"] == "`x` | it opens (once) and closes it | a note"


MOVED = {
    "one thing, with care": ["one thing, with care @", "one thing @, with care", "one thing, @ with care", "one thing (@), with care", "one thing@, with care"],
    "one thing. With care": ["one thing. With care @", "one thing @. With care", "one thing. @ With care"],
    "one thing; with care": ["one thing; with care @", "one thing @; with care", "one thing; @ with care"],
    "one thing: with care": ["one thing: with care @", "one thing @: with care", "one thing: @ with care"],
    "one thing (with care) here": [
        "one thing (with care) here @", "one thing (with care @) here", "one thing (@ with care) here", "one thing @ (with care) here",
        "one thing (with care) @ here", "one thing (with care @), @ here", "one thing @ (@ with care) here", "one thing@ (@ with care) here", "one thing (with @ care) here",
    ],
    "one (thing) (with care)": ["one (thing @) (@ with care)", "one (thing) (with care) @", "one (thing @) (with care)"],
    "one thing (with care), here": ["one thing (with care), here @", "one thing (with care @), @, here", "one thing (with care @), here"],
    "one thing ((with care) here)": ["one thing ((with care) here) @", "one thing (@ (@ with care) here)", "one thing (@ (with care) here)"],
    "one thing here": ["one thing here @", "one thing@here", "one thing @here", "one thing@ here"],
    "one thing -here": ["one thing -here @", "one thing @-here"],
    # The text's own spaces beside a mark are no citation's, so they stay.
    "one thing ( (with care) here)": ["one thing ( (with care) here) @", "one thing ( @ (@ with care) here)"],
    "one thing , with care": ["one thing , with care @", "one thing @ , with care", "one thing , @ with care"],
    "one thing ( with care ) here": ["one thing ( with care ) here @", "one thing ( @ with care ) here", "one thing ( with care @ ) here"],
    "one thing in .env files": ["one thing in .env files @", "one thing in @ .env files", "one thing in@ .env files", "one thing in @.env files", "one thing in .env @ files"],
    "one thing (.env wins) here": ["one thing (.env wins) here @", "one thing (@ .env wins) here", "one thing @ (@ .env wins) here"],
    "one thing (.5 wins) here": ["one thing (.5 wins @) here", "one thing (@ .5 wins) here"],
    "one thing (../lib wins) here": ["one thing (../lib wins) here @", "one thing (@ ../lib wins) here"],
    "one thing (... then) here": ["one thing (... then) here @", "one thing (@ ... then) here", "one thing (... @ then) here"],
    "one thing (:root wins) here": ["one thing (:root wins) here @", "one thing (@ :root wins) here"],
    "one thing... then here": ["one thing... then here @", "one thing @... then here"],
    "one thing ((, with care) here)": ["one thing ((, with care) here) @", "one thing (@ (@, with care) here)"],
    "one thing (( , with care) here)": ["one thing (( , with care) here) @", "one thing (@ (@ , with care) here)"],
    "one thing ( , with care": ["one thing ( , with care @", "one thing ( @, with care", "one thing (@ , with care"],
    "one thing (, with care": ["one thing (, with care @", "one thing (@, with care"],
}


@pytest.mark.parametrize("text", MOVED)
def test_a_citation_may_stand_on_either_side_of_a_mark(tmp_path, text):
    row = "## Run\n\n| `x` | {} | a note |\n"
    title = "## {}\n\nIt opens the store once [SRC:z.py:L9]\n"
    in_heading = ids(tmp_path / "bare", title.format(text))
    for nth, written in enumerate(MOVED[text]):
        cited = written.replace("@", "[SRC:a.py:L1]")
        claims, _ = listed(tmp_path / f"row{nth}", row.format(cited))
        assert [claim["text"] for claim in claims] == [f"`x` | {text} | a note"], written
        assert ids(tmp_path / f"heading{nth}", title.format(cited)) == in_heading, written


@pytest.mark.parametrize("row", [False, True])
def test_a_text_read_twice_stays_the_same(row):
    for text in [*MOVED, *(written for lists in MOVED.values() for written in lists), "( ... .env | `a|b`|c ) ...", ". ../lib |", "|\u0065\u0301 (.", "...5 .. / ."]:
        once = led.tidy(led.read_citations(text.replace("@", "[SRC:a.py:L1]"))[0], row)
        assert led.tidy(once, row) == once, text


def test_the_form_of_a_letter_and_the_spaces_round_a_bar_move_no_id(tmp_path):
    body = "## Café\n\nThe café opens at nine [SRC:a.py:L1]\n\n|`a|b`|it opens é \\| ü|[SRC:a.py:L1]|\n"
    claims, _ = listed(tmp_path / "nfc", body)
    assert [claim["text"] for claim in claims] == ["The café opens at nine", "`a|b` | it opens é \\| ü"]
    want = [claim["id"] for claim in claims]
    assert ids(tmp_path / "nfd", unicodedata.normalize("NFD", body)) == want
    assert ids(tmp_path / "wide", body.replace("|`a|b`|it", "|  `a|b` |   it").replace("ü|[", "ü  |  [")) == want
    rows = "|``a`b|c``|it keeps the bar|[SRC:a.py:L1]|\n|it says \\`|two ` marks|[SRC:a.py:L1]|\n"
    assert [claim["text"] for claim in listed(tmp_path / "marks", rows)[0]] == ["``a`b|c`` | it keeps the bar", "it says \\` | two ` marks"]
    assert ids(tmp_path / "zero-width", body.replace("opens at", "opens\u200b at")) != want


@pytest.mark.parametrize(
    ("one", "other", "same"),
    [
        (".5 seconds is the default wait", "5 seconds is the default wait", False),
        ("(.5 seconds is the default wait)", ".5 seconds is the default wait", True),
        ("... seconds is the default wait", "seconds is the default wait", True),
        ("It runs at once [SRC:a.py:L1] - 5 seconds is the floor", "It runs at once [SRC:a.py:L1] 5 seconds is the floor", False),
        ("It runs at once [SRC:a.py:L1] 3. seconds is the floor", "It runs at once [SRC:a.py:L1] 7. seconds is the floor", False),
        ("- 1. the store opens at once", "* 2) the store opens at once", True),
        (".env files are read first", "env files are read first", False),
        (".NET 8 is the floor here", "NET 8 is the floor here", False),
        ("._priv is read first here", "_priv is read first here", True),
        (".\u00e9t\u00e9 is the floor here", "\u00e9t\u00e9 is the floor here", False),
        ("../lib is searched first", "/lib is searched first", False),
        ("./lib is searched first", "/lib is searched first", False),
        ("(.env files are read first)", ".env files are read first", True),
        ("... then it stops at once", "then it stops at once", True),
        ("...then it stops at once", "then it stops at once", True),
        (". then it stops at once", "then it stops at once", True),
        ("It holds up to 10\u00b2 items", "It holds up to 102 items", False),
        # The three limits that the docstring names.
        ("The default handler is main()", "The default handler is main", True),
        ("The default handler is `main()`", "The default handler is `main`", False),
        ("The call runs at once [SRC:a.py:L1], not async", "The call runs at once [SRC:a.py:L1], but async", True),
    ],
)
def test_what_an_id_tells_apart(tmp_path, one, other, same):
    assert (ids(tmp_path / "a", one + " [SRC:a.py:L1]\n") == ids(tmp_path / "b", other + " [SRC:a.py:L1]\n")) is same


def test_a_claim_keeps_its_id_in_another_file(tmp_path):
    assert ids(tmp_path / "a", "", store=STORE) == ids(tmp_path / "b", STORE)


@pytest.mark.parametrize(
    ("old", "new"),
    [("three times", "four times"), ("`fetch(url)`", "`fetch(url, *)`"), ("fetch(url) ", "Fetch(url) "), ("## Fetch", "## Get")],
)
def test_one_changed_word_changes_the_id(tmp_path, old, new):
    before = ids(tmp_path / "before", "## Fetch\n\nfetch(url) is `fetch(url)`, tried three times [SRC:net.py:L10]")
    after = ids(tmp_path / "after", "## Fetch\n\nfetch(url) is `fetch(url)`, tried three times [SRC:net.py:L10]".replace(old, new))
    assert len(before) == len(after) == 1
    assert before != after


def test_marks_inside_code_are_part_of_the_text(tmp_path):
    body = "Call `f(a, *, b)` to begin [SRC:a.py:L1]\n\nCall `f(a, b)` to begin [SRC:a.py:L1]\n\nuse a - b here [SRC:a.py:L1]\n"
    claims, _ = listed(tmp_path, body)
    assert [claim["text"] for claim in claims] == ["Call `f(a, *, b)` to begin", "Call `f(a, b)` to begin", "use a - b here"]


def test_the_same_text_under_the_same_heading_is_one_claim(tmp_path):
    twin = "## Limits\n\nAt most ten items [SRC:a.py:L1]\n"
    claims, _ = listed(tmp_path, twin + "\n## Other\n\nAt most ten items [SRC:c.py:L3]\n", more=twin.replace("a.py:L1", "b.py:L2"))
    assert [claim["cites"] for claim in claims] == [["SRC:a.py:L1", "SRC:b.py:L2"], ["SRC:c.py:L3"]]
    assert claims[0]["places"] == [{"file": "SKILL.md", "line": 7}, {"file": "references/more.md", "line": 3}]
    twice, _ = listed(tmp_path / "twice", "It is said twice [SRC:a.py:L1]. It is said twice [SRC:a.py:L2].")
    assert [(claim["places"], claim["cites"]) for claim in twice] == [([{"file": "SKILL.md", "line": 5}], ["SRC:a.py:L1", "SRC:a.py:L2"])]


# --- listing --------------------------------------------------------------------

CASES = {
    # name: (body, [(line of the body, text, citations)], [uncited lines of the body])
    "nested items": (
        "- The outer item says this [SRC:a.py:L1]\n  - the inner item says that [SRC:a.py:L2]\n    1. and a third one here [SRC:a.py:L3]",
        [(1, "The outer item says this", ["SRC:a.py:L1"]), (2, "the inner item says that", ["SRC:a.py:L2"]),
         (3, "and a third one here", ["SRC:a.py:L3"])], []),
    "a row with citations in two cells": (
        "| Name | Says |\n|---|:--:|\n| `x` | does a thing [SRC:a.py:L1] | [AST:b.py:L2] |",
        [(3, "`x` | does a thing", ["SRC:a.py:L1", "AST:b.py:L2"])], []),
    "a header row with a citation": (
        "| Name | Says, as in the source [SRC:a.py:L1] |\n|---|---|\n| `x` | does a thing | [SRC:a.py:L1] |",
        [(3, "`x` | does a thing", ["SRC:a.py:L1"])], []),
    "a table without outer bars": (
        "Some text before it [SRC:a.py:L3]\nName of the thing | What it says of it\n--- | ---\n`x` | does a thing [SRC:a.py:L1]\n`y` | does another\n"
        "The line right under it is a row [SRC:a.py:L2]\nand so is the next one\n---\n\nIt closes the store twice [SRC:a.py:L4]",
        [(1, "Some text before it", ["SRC:a.py:L3"]), (4, "`x` | does a thing", ["SRC:a.py:L1"]),
         (6, "The line right under it is a row", ["SRC:a.py:L2"]), (10, "It closes the store twice", ["SRC:a.py:L4"])], [5, 7]),
    "a table that ends with its item": (
        "- One\n\n  | a | b |\n  |---|---|\n  | `x` | does one thing [SRC:a.py:L1] |\nThe list has ended here and\nthe text goes on [SRC:a.py:L2]",
        [(5, "`x` | does one thing", ["SRC:a.py:L1"]), (6, "The list has ended here and the text goes on", ["SRC:a.py:L2"])], [1]),
    "an item above what looks like a separator": (
        "- It reads a | b at once [SRC:a.py:L1]\n--- | ---", [(1, "It reads a | b at once", ["SRC:a.py:L1"])], []),
    "an escaped bar": (
        "| `x` | `int \\| None`, the default [SRC:a.py:L1] |\n\nName \\| says\n--- | ---\na \\| b is plain text here [SRC:a.py:L2]",
        [(1, "`x` | `int \\| None`, the default", ["SRC:a.py:L1"]), (5, "a \\| b is plain text here", ["SRC:a.py:L2"])], [3]),
    "two runs in one paragraph": (
        "The first fact is here [SRC:a.py:L1] [SRC:a.py:L2], [AST:b.py:L3] and [DOC:c.md]. The second\nfact is there ([EXT:https://x.dev/a#b]).",
        [(1, "The first fact is here", ["SRC:a.py:L1", "SRC:a.py:L2", "AST:b.py:L3", "DOC:c.md"]),
         (1, "The second fact is there", ["EXT:https://x.dev/a#b"])], []),
    "a label joins the claim before it": (
        "It opens the store once [SRC:a.py:L1] · `close` [SRC:a.py:L2]", [(1, "It opens the store once", ["SRC:a.py:L1", "SRC:a.py:L2"])], []),
    "a label with no claim before it": (
        "`open` [SRC:a.py:L1] · `close` [SRC:a.py:L2] · then it frees the lock [SRC:a.py:L3] and the rest has no source at all",
        [(1, "then it frees the lock", ["SRC:a.py:L3"])], [1]),
    "text of 11 and of 12 characters": (
        "12345678901 [SRC:a.py:L1]\n\n123456789012 [SRC:a.py:L1]", [(3, "123456789012", ["SRC:a.py:L1"])], [1]),
    "a tail of 24 and of 25 characters": (
        "A claim of some length [SRC:a.py:L1]. 123456789012345678901234.\n\nA claim of some length [SRC:a.py:L1]. 1234567890123456789012345.",
        [(1, "A claim of some length", ["SRC:a.py:L1"]), (3, "A claim of some length", ["SRC:a.py:L1"])], [3]),
    "a short block with no citation, and blocks with no text": ("Options:\n\n---\n\n***\n\n-\n\n...", [], [1]),
    "a short citation": (
        "`mount` is the first form [AST:a/api.py:L333] [:L335] · [:L337-L340]. `unmount` is the other [:L350], [SRC-low:b.py:L1] [QMD:n:c.md] [:L2]",
        [(1, "`mount` is the first form", ["AST:a/api.py:L333", "AST:a/api.py:L335", "AST:a/api.py:L337-L340"]),
         (1, "`unmount` is the other", ["AST:a/api.py:L350", "SRC-low:b.py:L1", "QMD:n:c.md", "SRC-low:b.py:L2"])], []),
    "a short citation with no path, and a slice": (
        "The first ten, `x[:10]`, are kept [:L12]", [(1, "The first ten, `x[:10]`, are kept", ["::L12"])], []),
    "a citation with no path": ("It has no path to show [SRC:]", [(1, "It has no path to show", ["SRC:"])], []),
    "brackets in a path": (
        "The page reads the slug [SRC:app/[slug]/page.tsx:L3] and the page with none [AST:app/[[...slug]]/[id]/page.tsx:L4] [:L5]",
        [(1, "The page reads the slug", ["SRC:app/[slug]/page.tsx:L3"]),
         (1, "and the page with none", ["AST:app/[[...slug]]/[id]/page.tsx:L4", "AST:app/[[...slug]]/[id]/page.tsx:L5"])], []),
    "a path of 4096 characters and a longer one": (
        f"The path is long enough [SRC:{'a' * 4096}:L1] [:L1] [:L1] [SRC:{'b' * 4097}]",
        [(1, "The path is long enough", [f"SRC:{'a' * 4096}:L1"])], [1]),
    "a short citation after a page or a document": (
        "The text of the first page [EXT:https://x.dev] [:L2] and of another [SRC:a.py:L1] [DOC:b.md:L5] [:L3]",
        [(1, "The text of the first page", ["EXT:https://x.dev", "::L2"]), (1, "and of another", ["SRC:a.py:L1", "DOC:b.md:L5", "SRC:a.py:L3"])], []),
    "joiners alone are no text": (
        "and to & / and to & / and [SRC:a.py:L1]\n\nIt opens the store once [SRC:a.py:L1] and, to ( / ) and & to / and & to and\n\nand to and to and to and to",
        [(3, "It opens the store once", ["SRC:a.py:L1"])], [1, 5]),
    "a fence between blocks": (
        "The text before it [SRC:a.py:L1]\n```sh\necho not a claim [SRC:a.py:L2]\n```\nthe text after it [SRC:a.py:L3]",
        [(1, "The text before it", ["SRC:a.py:L1"]), (5, "the text after it", ["SRC:a.py:L3"])], []),
    "a tilde fence that holds a backtick fence": (
        "~~~md\n```\nnot a claim, but code [SRC:a.py:L1]\n```\n~~~\n\nThis one is a claim [SRC:a.py:L2]",
        [(7, "This one is a claim", ["SRC:a.py:L2"])], []),
    "a fence that holds a quoted fence": (
        "```md\n> Run it first:\n> ```sh\n> pkg init\n> ```\n```\n\n## Limits\n\nAt most ten items fit [SRC:a.py:L1]\n\nNo source here",
        [(10, "At most ten items fit", ["SRC:a.py:L1"])], [12]),
    "a quoted fence that holds a deeper one": (
        "> ```md\n> > ```\n> no claim, but code [SRC:a.py:L1]\n> ```\n> This one is a claim [SRC:a.py:L2]",
        [(5, "This one is a claim", ["SRC:a.py:L2"])], []),
    "a fence that ends with its quote or its item": (
        "> ```\n> no claim, but code [SRC:a.py:L1]\n\nThe quote has ended here [SRC:a.py:L2]\n\n- one\n  - ~~~\n    no claim, but code [SRC:a.py:L3]\n"
        "\n    still the same code [SRC:a.py:L3]\n  - The item has ended here [SRC:a.py:L4]\n"
        "    ```\n    no claim, but code [SRC:a.py:L3]\n> - A quote after the list [SRC:a.py:L5]\n> 30. And its next item [SRC:a.py:L6]",
        [(4, "The quote has ended here", ["SRC:a.py:L2"]), (11, "The item has ended here", ["SRC:a.py:L4"]),
         (14, "A quote after the list", ["SRC:a.py:L5"]), (15, "And its next item", ["SRC:a.py:L6"])], [6]),
    "a fence that ends with an item, by the column of its text": (
        "- <!-- one --> one\n  ```\n  no claim, but code [SRC:a.py:L1]\nThe item has ended here [SRC:a.py:L2]\n\n"
        "-\ttwo\n\t```\n\tno claim, but code [SRC:a.py:L1]\nThe second has ended here [SRC:a.py:L3]\n\n"
        "-       three\n  ```\n  no claim, but code [SRC:a.py:L1]\nThe third has ended here [SRC:a.py:L4]\n\n"
        "-   four\n  ```\nno claim, but code [SRC:a.py:L1]\n  ```\nThe fence has ended here [SRC:a.py:L5]\n\n"
        "-\n  30. ~~~\n      no claim, but code [SRC:a.py:L1]\n      ~~~\nThe last has ended here [SRC:a.py:L6]",
        [(4, "The item has ended here", ["SRC:a.py:L2"]), (9, "The second has ended here", ["SRC:a.py:L3"]), (14, "The third has ended here", ["SRC:a.py:L4"]),
         (20, "The fence has ended here", ["SRC:a.py:L5"]), (26, "The last has ended here", ["SRC:a.py:L6"])], [1, 6, 11, 16]),
    "a longer fence that holds a shorter one": (
        "````md\n```js\nnot a claim, but code [SRC:a.py:L1]\n```\n````\nThis one is a claim [SRC:a.py:L2]",
        [(6, "This one is a claim", ["SRC:a.py:L2"])], []),
    "a fence in a list item": (
        "1. Run the first command [SRC:a.py:L1]\n   ```sh\n   echo not a claim [SRC:a.py:L2]\n   ```\n   and read what it prints [SRC:a.py:L3]",
        [(1, "Run the first command", ["SRC:a.py:L1"]), (5, "and read what it prints", ["SRC:a.py:L3"])], []),
    "a fence that opens on the item's line": (
        "- ```sh\n  echo not a claim [SRC:a.py:L1]\n  ```\n- This one is a claim [SRC:a.py:L2]",
        [(4, "This one is a claim", ["SRC:a.py:L2"])], []),
    "a list inside a quote": (
        "The text before it has no source\n> - The first item says this [SRC:a.py:L1]\n> - the second one says\n>   that [SRC:a.py:L2]\n>\n> ```\n> no claim, but code [SRC:a.py:L3]\nThe quote has ended here [SRC:a.py:L4]\n> and a new one begins [SRC:a.py:L5]",
        [(2, "The first item says this", ["SRC:a.py:L1"]), (3, "the second one says that", ["SRC:a.py:L2"]),
         (8, "The quote has ended here", ["SRC:a.py:L4"]), (9, "and a new one begins", ["SRC:a.py:L5"])], [1]),
    "a comment over several lines": (
        "The text before it [SRC:a.py:L1]\n<!-- a note\n\nnot a claim, but a note [SRC:a.py:L2]\n```\nend --> and this is text [SRC:a.py:L3]\n<!-- one --> <!-- two -->\nthe text after it [SRC:a.py:L4]\n<!-- three --> and some more text [SRC:a.py:L5]",
        [(1, "The text before it", ["SRC:a.py:L1"]), (6, "and this is text", ["SRC:a.py:L3"]), (8, "the text after it", ["SRC:a.py:L4"]),
         (9, "and some more text", ["SRC:a.py:L5"])], []),
    "a comment after text": (
        "Text one is here <!-- a note\nno claim, but hidden [SRC:a.py:L1]\n--> and the rest [SRC:b.py:L2]\n\n"
        "The marker `<!--` opens it, `-->` ends it [SRC:a.py:L3] <!-- checked [SRC:a.py:L4] -->\n\n"
        "An open one <!-- is text to the end\n\nof its paragraph, and no further --> [SRC:a.py:L5]\n\n| `x` <!-- | --> | does one thing | [SRC:a.py:L6] |\n"
        "\nThe shortest <!--> ends at once [SRC:a.py:L7] <!-- a -->",
        [(1, "Text one is here and the rest", ["SRC:b.py:L2"]), (5, "The marker `<!--` opens it, `-->` ends it", ["SRC:a.py:L3"]),
         (9, "of its paragraph, and no further -->", ["SRC:a.py:L5"]), (11, "`x` | does one thing", ["SRC:a.py:L6"]),
         (13, "The shortest ends at once", ["SRC:a.py:L7"])], [7]),
    "a comment after a list marker": (
        "- <!-- no claim, but hidden [SRC:a.py:L1] -->\n- <!-- no claim\n\n  ```\n  but hidden [SRC:a.py:L2] --> and this is text [SRC:a.py:L3]\n"
        "- <!--> The text after it [SRC:a.py:L4]\n- <!-- open to the end\n  of its item [SRC:a.py:L5]\n\nThe list has ended here [SRC:a.py:L6]\n"
        "> <!-- open to the end\n> of its quote [SRC:a.py:L7]\n\nThe quote has ended here [SRC:a.py:L8]",
        [(5, "and this is text", ["SRC:a.py:L3"]), (6, "The text after it", ["SRC:a.py:L4"]), (10, "The list has ended here", ["SRC:a.py:L6"]),
         (14, "The quote has ended here", ["SRC:a.py:L8"])], []),
    "a comment or a quote ends a table": (
        "a | b\n--|--\n`x` | does one thing [SRC:a.py:L1]\n<!-- a\nnote --> c | d and the\nrest of it [SRC:a.py:L2]\n\n"
        "> a | b\n> --|--\n> `x` | does one thing more [SRC:a.py:L1]\ne | f and the\nrest of it [SRC:a.py:L2]",
        [(3, "`x` | does one thing", ["SRC:a.py:L1"]), (5, "c | d and the rest of it", ["SRC:a.py:L2"]),
         (10, "`x` | does one thing more", ["SRC:a.py:L1"]), (11, "e | f and the rest of it", ["SRC:a.py:L2"])], []),
    "a dash where a table could be": (
        "one | two is plain text [SRC:a.py:L1]\n- | -\n\na | b\n--|--\n- | no flag is needed here [SRC:a.py:L2] and\n`x` | one flag is needed here [SRC:a.py:L3]",
        [(1, "one | two is plain text", ["SRC:a.py:L1"]), (6, "no flag is needed here", ["SRC:a.py:L2"]), (6, "and `x` | one flag is needed here", ["SRC:a.py:L3"])], [2]),
    "a number in a paragraph": (
        "The timeout in seconds is always\n30. After that the call raises [SRC:a.py:L1]\n1. The first item of a list [SRC:a.py:L2]\n"
        "   2. and its second line [SRC:a.py:L3]\n7) The next item of the list [SRC:a.py:L4]\n\n30. An item after a blank [SRC:a.py:L5]\n\n"
        "It ends with the version\n1.\nof the format [SRC:a.py:L6]\n\n> The quote says in seconds\n30. An item outside the quote [SRC:a.py:L7]\n\n"
        "> - A quoted item is here [SRC:a.py:L8]\n\n  The timeout in seconds is\n30. and after that it raises [SRC:a.py:L9]",
        [(1, "The timeout in seconds is always 30. After that the call raises", ["SRC:a.py:L1"]), (3, "The first item of a list", ["SRC:a.py:L2"]),
         (3, "2. and its second line", ["SRC:a.py:L3"]), (5, "The next item of the list", ["SRC:a.py:L4"]), (7, "An item after a blank", ["SRC:a.py:L5"]),
         (9, "It ends with the version 1. of the format", ["SRC:a.py:L6"]), (14, "An item outside the quote", ["SRC:a.py:L7"]),
         (16, "A quoted item is here", ["SRC:a.py:L8"]), (18, "The timeout in seconds is 30. and after that it raises", ["SRC:a.py:L9"])], [13]),
    "a quote on the line of an item": (
        "- > The quoted words of one [SRC:a.py:L1]\n- > The quoted words of two\n  > and more of them [SRC:a.py:L2]\n- > ```\n  > no claim, but code [SRC:a.py:L3]",
        [(1, "The quoted words of one", ["SRC:a.py:L1"]), (2, "The quoted words of two and more of them", ["SRC:a.py:L2"])], []),
    "a list in a quote on the line of an item": (
        "- > 1. It opens the store once [SRC:a.py:L1]\n  > 2. It closes the store twice [SRC:a.py:L2]\n  >    and then it ends [SRC:a.py:L3]\n"
        "- > - > 7. The inner quote says this [SRC:a.py:L4]\n  >   > 8. and that as well [SRC:a.py:L5]\n  > 30. The outer quote has the last word [SRC:a.py:L6]\n- > ---\n  > No text but this [SRC:a.py:L7]",
        [(1, "It opens the store once", ["SRC:a.py:L1"]), (2, "It closes the store twice", ["SRC:a.py:L2"]), (2, "and then it ends", ["SRC:a.py:L3"]),
         (4, "The inner quote says this", ["SRC:a.py:L4"]), (5, "and that as well", ["SRC:a.py:L5"]), (6, "The outer quote has the last word", ["SRC:a.py:L6"]),
         (8, "No text but this", ["SRC:a.py:L7"])], []),
    "a quote on an item's line after a table and after text": (
        "| a | b |\n|---|---|\n| `x` | does one thing [SRC:a.py:L1] |\n- > The quoted text is no row\n  > and it goes on [SRC:a.py:L2]\n\n"
        "Some text has no source\n- > 30. The first item of a list [SRC:a.py:L3]\n  > 31. and the second of it [SRC:a.py:L4]",
        [(3, "`x` | does one thing", ["SRC:a.py:L1"]), (4, "The quoted text is no row and it goes on", ["SRC:a.py:L2"]),
         (8, "The first item of a list", ["SRC:a.py:L3"]), (9, "and the second of it", ["SRC:a.py:L4"])], [7]),
    "a # four columns in": (
        "    # This line is text [SRC:a.py:L1]\n\n- One\n\n      # and so is this one [SRC:a.py:L2]\n\n  <!-- a --> a ## in the text is no heading [SRC:a.py:L3]",
        [(1, "# This line is text", ["SRC:a.py:L1"]), (5, "# and so is this one", ["SRC:a.py:L2"]),
         (7, "a ## in the text is no heading", ["SRC:a.py:L3"])], [3]),
    "a line of = that underlines nothing": (
        "- The item says this\n===\nand goes on [SRC:a.py:L1]\n> > The inner quote says\n> ===\n> > as much as this\n\n===",
        [(1, "The item says this === and goes on", ["SRC:a.py:L1"])], [4, 8]),
    "a rule that starts like an item": (
        "- ---\n  ```\n  no claim, but code [SRC:a.py:L1]\nand still no claim [SRC:a.py:L2]\n```\nThis one is a claim [SRC:a.py:L3]\n\n"
        "2. ---\n   The item goes on [SRC:a.py:L4]\n3. <!-- a --> ***",
        [(6, "This one is a claim", ["SRC:a.py:L3"]), (9, "The item goes on", ["SRC:a.py:L4"])], []),
    "a line with a bar right under text": (
        "The options are listed below\n| `ttl` | the life of a page [SRC:a.py:L1] |", [(2, "`ttl` | the life of a page", ["SRC:a.py:L1"])], [1]),
    "a citation in the heading": (
        "# One\n### Two [SRC:a.py:L1]\nA claim under two [SRC:a.py:L2]", [(3, "A claim under two", ["SRC:a.py:L2"])], []),
}


@pytest.mark.parametrize("case", CASES)
def test_listing(tmp_path, case):
    body, want, want_uncited = CASES[case]
    claims, uncited = listed(tmp_path, body)
    offset = HEAD.count("\n")
    got = [(place["line"] - offset, claim["text"], claim["cites"]) for claim in claims for place in claim["places"]]
    if case.startswith("a tail"):  # one text in two blocks: one claim with two places
        want = [(line, text, want[0][2]) for line, text, _ in want]
    assert got == want
    assert [(file, line - offset) for file, line in uncited] == [("SKILL.md", line) for line in want_uncited]


@pytest.mark.parametrize("under", ["|---|---|", "> |---|---|", "- > |---|---|"])
@pytest.mark.parametrize("pad", ["  ", "    "], ids=["an item", "a nested item"])
def test_a_separator_outside_the_item_of_a_table_drops_no_row(tmp_path, pad, under):
    table = ["| Key | Meaning |", "|---|---|", "| `x` | does a thing twice [SRC:a.py:L2] |", "| `y` | does another thing [SRC:a.py:L3] |"]
    items = ["- The options of the store [SRC:a.py:L1]", "  - The deeper options of it [SRC:a.py:L1]"][:len(pad) // 2]
    claims, uncited = listed(tmp_path, "\n".join([*items, "", *(pad + line for line in table), under]))
    assert [claim["text"] for claim in claims][-2:] == ["`x` | does a thing twice", "`y` | does another thing"]
    assert (len(claims), uncited) == (len(items) + 2, [])


def test_the_heading_of_a_claim_is_the_nearest_one_above(tmp_path):
    claims, _ = listed(tmp_path, "# One\n### Two [SRC:a.py:L1] ##\nA claim under two [SRC:a.py:L2]\n", more="A claim under none [SRC:a.py:L2]")
    assert [claim["heading"] for claim in claims] == ["Two", ""]


def test_an_underlined_heading_is_a_heading(tmp_path):
    body = (
        "First\n=====\n\nIt retries three times [SRC:a.py:L1]\n\nSecond\nof them\n--\nIt retries three times [SRC:b.py:L1]\n\n"
        "- An item and a rule here [SRC:c.py:L1]\n---\nIt is under the second [SRC:c.py:L1]\n<!-- a --> ---\nIt is still under it [SRC:c.py:L1]\n\n- Third\n  ---\n  It is under the third [SRC:c.py:L1]\n"
        "> A quote and a rule here [SRC:c.py:L1]\n---\nIt is under the second again [SRC:c.py:L1]\n"
    )
    claims, uncited = listed(tmp_path, body)
    assert [(claim["heading"], claim["text"]) for claim in claims] == [
        ("First", "It retries three times"), ("Second of them", "It retries three times"), ("Second of them", "An item and a rule here"),
        ("Second of them", "It is under the second"), ("Second of them", "It is still under it"), ("Third", "It is under the third"),
        ("Second of them", "A quote and a rule here"), ("Second of them", "It is under the second again"),
    ]
    assert uncited == []


def test_a_heading_in_a_quote_ends_with_the_quote(tmp_path):
    body = (
        "## Alpha\n\n> ## Note\n> The quoted text is here [SRC:a.py:L1]\n> > Deep\n> > ---\n> > The deeper text is here [SRC:a.py:L1]\n>\n"
        "> The quoted text goes on [SRC:a.py:L1]\nand ends on a lazy line [SRC:a.py:L2]\n\nIt retries three times [SRC:a.py:L1]\n\n"
        "> Another quote is here [SRC:a.py:L1]\n\n> ## Last\nThe text right after it [SRC:a.py:L1]\n"
    )
    claims, _ = listed(tmp_path, body)
    assert [(claim["heading"], claim["text"]) for claim in claims] == [
        ("Note", "The quoted text is here"), ("Deep", "The deeper text is here"), ("Note", "The quoted text goes on"), ("Note", "and ends on a lazy line"),
        ("Alpha", "It retries three times"), ("Alpha", "Another quote is here"), ("Alpha", "The text right after it"),
    ]


def test_the_heading_of_an_item_holds_after_a_quote_and_a_comment(tmp_path):
    body = (
        "## Top\n\n- > The item opens with a quote [SRC:a.py:L1]\n\n  ### Inner\n\n  <!-- a --> Text after a comment [SRC:a.py:L1]\n\n"
        "  <!-- a\n  note --> Text after a longer one [SRC:a.py:L1]\n\n  The item goes on [SRC:a.py:L1]\n\nThe list has ended here [SRC:a.py:L1]\n"
    )
    claims, _ = listed(tmp_path, body)
    assert [(claim["heading"], claim["text"]) for claim in claims] == [
        ("Top", "The item opens with a quote"), ("Inner", "Text after a comment"), ("Inner", "Text after a longer one"), ("Inner", "The item goes on"),
        ("Top", "The list has ended here"),
    ]


@pytest.mark.parametrize("marker", ["-", "-   ", "10.", "1.  "])
def test_a_heading_in_an_item_ends_with_the_item(tmp_path, marker):
    pad = " " * (len(marker) + 1 if marker.strip() == marker else len(marker))
    inner = ["Step one is here", "", "### Inner", "The text in the item [SRC:a.py:L1]", "", "> A quote in the item [SRC:a.py:L1]", "",
             "The item goes on [SRC:a.py:L1]", "- A deeper item [SRC:a.py:L1]", "", "  Deeper", "  ---", "  The deeper text [SRC:a.py:L1]", "", "The item again [SRC:a.py:L1]", "> #### Said", "> The quoted text [SRC:a.py:L1]", "", "The item at last [SRC:a.py:L1]"]
    lines = [marker.ljust(len(pad)) + inner[0], *(pad + line if line else "" for line in inner[1:])]
    claims, _ = listed(tmp_path, "\n".join(["## Top", "", *lines, "", marker.ljust(len(pad)) + "The next item is here [SRC:a.py:L1]", "", "After the list is done [SRC:a.py:L1]"]))
    assert [(claim["heading"], claim["text"]) for claim in claims] == [
        ("Inner", "The text in the item"), ("Inner", "A quote in the item"), ("Inner", "The item goes on"), ("Inner", "A deeper item"),
        ("Deeper", "The deeper text"), ("Inner", "The item again"), ("Said", "The quoted text"), ("Inner", "The item at last"),
        ("Top", "The next item is here"), ("Top", "After the list is done"),
    ]


def test_files_are_listed_in_package_order(tmp_path):
    claims, _ = listed(tmp_path, "The last is first [SRC:a.py:L1]", b="Then comes the b [SRC:a.py:L1]", a="Then comes the a [SRC:a.py:L1]")
    assert [claim["places"][0]["file"] for claim in claims] == ["SKILL.md", "references/a.md", "references/b.md"]


@pytest.mark.parametrize(
    ("raw", "text"),
    [
        pytest.param(b"\xef\xbb\xbf" + HEAD.encode() + b"A claim with a mark [SRC:a.py:L1]\n", "A claim with a mark", id="a byte order mark"),
        pytest.param(HEAD.encode() + b"A claim with a \xff byte [SRC:a.py:L1]\n", "A claim with a \ufffd byte", id="a byte that is no UTF-8"),
        pytest.param(HEAD.encode() + b"A claim with a \x00 byte [SRC:a.py:L1]\n", "A claim with a \ufffd byte", id="a NUL"),
        pytest.param(b"One line and no end [SRC:a.py:L1]", "One line and no end", id="one line"),
        pytest.param(b'---\n"name": pkg\ndescription: no claim here [SRC:a.py:L1]\n---\nAfter a quoted key [SRC:a.py:L1]\n', "After a quoted key", id="a quoted key"),
        pytest.param(b"---\n\n'a b' : pkg\n---\nAfter a blank line [SRC:a.py:L1]\n", "After a blank line", id="a blank line in the frontmatter"),
        pytest.param(b"---\nAfter a rule, no key [SRC:a.py:L1]\n\n---\n", "After a rule, no key", id="a rule on the first line"),
        pytest.param(b"---\n#made by hand\nname: pkg\n---\nAfter a bare comment [SRC:a.py:L1]\n", "After a bare comment", id="a comment with no space"),
        pytest.param(b"---\n# a comment\n\n  # and: another\nname: pkg\n---\nAfter two comments [SRC:a.py:L1]\n", "After two comments", id="a comment in the frontmatter"),
    ],
)
def test_odd_files_are_read(tmp_path, raw, text):
    claims, uncited = listed(tmp_path, raw)
    assert [(claim["heading"], claim["text"], claim["cites"]) for claim in claims] == [("", text, ["SRC:a.py:L1"])]
    assert uncited == []


@pytest.mark.parametrize(
    "opening",
    ["---\n\n# Store\n\n", "---\n# Store\n", "---\n\n\n## Store ##\n"],
)
@pytest.mark.parametrize("later", ["---", "```yaml\n---\nname: x\n---\n```"], ids=["a rule", "a fenced example"])
def test_a_title_under_a_rule_is_no_frontmatter(tmp_path, opening, later):
    text = f"{opening}It opens the store once [SRC:a.py:L1]\n\n{later}\n\nIt closes the store twice [SRC:b.py:L2]\n"
    claims, uncited = listed(tmp_path, "", a=text)
    assert [(claim["heading"], claim["text"]) for claim in claims] == [("Store", "It opens the store once"), ("Store", "It closes the store twice")]
    assert uncited == []


def test_a_manual_block_ends_at_the_marker_of_its_own_name(tmp_path):
    name = "n" * 199
    body = (
        "<!-- [MANUAL:a<b] -->\n<!-- [/MANUAL:other] -->\nThe text of the first [SRC:a.py:L1]\n<!-- [/MANUAL: a<b ] -->\nThe text between them [SRC:a.py:L1]\n"
        f"<!-- [MANUAL:{name}x] -->\nThe text of the second [SRC:a.py:L1]\n<!-- [/MANUAL:{name}x] -->\n"
        f"<!-- [MANUAL:{name}xy] -->\nA name over the bound [SRC:a.py:L1]\n<!-- [/MANUAL:{name}xy] -->\n"
    )
    claims, _ = listed(tmp_path, body)
    assert [claim["places"][0].get("manual", False) for claim in claims] == [True, False, True, False]


def test_a_place_in_a_manual_block_is_marked(tmp_path):
    body = (
        "## H\n\nThe text of both places [SRC:a.py:L1]\n\n<!-- [MANUAL:notes] -->\nThe text of both places [SRC:a.py:L1]\n\n"
        "- Only the user wrote this [SRC:a.py:L2]\n<!-- [/MANUAL:notes] -->\nThis is outside again [SRC:a.py:L3]\n\n"
        "<!-- [MANUAL:never-closed] -->\nAn open marker alone [SRC:a.py:L4]\n"
    )
    claims, _ = listed(tmp_path, body)
    assert [claim["places"] for claim in claims] == [
        [{"file": "SKILL.md", "line": 7}, {"file": "SKILL.md", "line": 10, "manual": True}],
        [{"file": "SKILL.md", "line": 12, "manual": True}],
        [{"file": "SKILL.md", "line": 14}],
        [{"file": "SKILL.md", "line": 17}],
    ]


# --- the source at its commit -----------------------------------------------------


def git(repo: Path, *args: str) -> str:
    env = {k: v for k, v in os.environ.items() if k not in led.GIT_LOCATION_VARS}
    command = ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false", *args]
    return subprocess.run(command, check=True, capture_output=True, text=True, env=env).stdout.strip()


@pytest.fixture
def source(tmp_path) -> tuple[Path, str]:
    """A repository whose folder `lib` is the source root, and its first
    commit; a second commit and the working tree have moved on since."""
    repo = tmp_path / "repo"
    (repo / "lib" / "src").mkdir(parents=True)
    (repo / "lib" / "src" / "a b.py").write_text("x = 1\n", encoding="utf-8")
    (repo / "lib" / "src" / "caf\u00e9.py").write_text("x = 2\n", encoding="utf-8")
    (repo / "lib" / "run.py").write_text("x = 3\n", encoding="utf-8")
    (repo / "shared.py").write_text("y = 1\n", encoding="utf-8")
    git(repo, "init", "-q")
    git(repo, "config", "uploadpack.allowFilter", "true")
    git(repo, "add", "-A")
    # A link to a file and a submodule, written so that no file system has to hold one.
    git(repo, "update-index", "--add", "--cacheinfo", f"120000,{git(repo, 'rev-parse', ':shared.py')},lib/link.py")
    git(repo, "update-index", "--add", "--cacheinfo", f"160000,{'1' * 40},lib/module")
    git(repo, "update-index", "--chmod=+x", "lib/run.py")
    git(repo, "commit", "-q", "-m", "one")
    git(repo, "tag", "v1")
    first = git(repo, "rev-parse", "HEAD")
    (repo / "lib" / "src" / "a b.py").unlink()
    (repo / "lib" / "new.py").write_text("x = 4\n", encoding="utf-8")
    git(repo, "update-index", "--add", "--remove", "lib/src/a b.py", "lib/new.py")
    git(repo, "commit", "-q", "-m", "two")
    (repo / "lib" / "later.py").write_text("z = 1\n", encoding="utf-8")
    return repo / "lib", first


CITED = {
    "a file of the commit": ("[SRC:src/a b.py:L1]", "not-sampled"),
    "a line past its end": ("[AST-low:src/a b.py:L999]", "not-sampled"),
    "one file of two": ("[SRC:gone.py:L1] [DOC:src/a b.py]", "not-sampled"),
    "a file beside the source root": ("[SRC:../shared.py:L1]", "not-sampled"),
    "a file outside the repository": ("[SRC:../../../outside.py:L1]", "no-source"),
    "a file above the repository with the name of one in it": ("[SRC:../../shared.py:L1]", "no-source"),
    "a file of the working tree": ("[SRC:later.py:L1]", "no-source"),
    "a file of a later commit": ("[SRC:new.py:L1]", "no-source"),
    "a file that can be run": ("[SRC:run.py:L1]", "not-sampled"),
    "a file in another case": ("[SRC:SRC/a b.py:L1]", "no-source"),
    "a file with an accent": ("[SRC:src/caf\u00e9.py:L1]", "not-sampled"),
    "a path in another form": ("[SRC:./src/../src/a b.py:L1]", "not-sampled"),
    "a folder": ("[SRC:src]", "no-source"),
    "a file with a slash after it": ("[SRC:src/a b.py/:L1]", "no-source"),
    "a link": ("[SRC:link.py:L1]", "no-source"),
    "a submodule": ("[SRC:module:L1]", "no-source"),
    "no path": ("[SRC:]", "no-source"),
    "a page": ("[EXT:https://x.dev] [QMD:notes:a.md]", "no-source"),
    "notes alone": ("[QMD:notes:a.md] [QMD:notes:b.md]", "qmd-only"),
}


def test_a_claim_is_marked_by_the_files_of_the_commit(tmp_path, source):
    root, commit = source
    body = "".join(f"This cites {name} {cites}\n\n" for name, (cites, _) in CITED.items())
    skill = package(tmp_path / "pkg", body)
    for name in (commit, commit[:12], "v1"):
        ledger = led.build_ledger(skill, str(root), name)
        assert ledger["source"] == commit
        assert [claim["unread"] for claim in ledger["claims"]] == [mark for _, mark in CITED.values()]
    unchecked = led.build_ledger(skill)
    assert unchecked["source"] is None
    assert [claim["unread"] for claim in unchecked["claims"]] == [
        "no-source" if name in ("no path", "a page") else "qmd-only" if name == "notes alone" else "not-sampled" for name in CITED
    ]


def test_a_clone_without_the_contents_gives_the_same_marks(tmp_path, source):
    root, commit = source
    skill = package(tmp_path / "pkg", "".join(f"This cites {name} {cites}\n\n" for name, (cites, _) in CITED.items()))
    clone = ["-c", "protocol.file.allow=always", "clone", "-q", "--no-checkout"]
    git(tmp_path, *clone, "--filter=blob:none", root.parent.as_uri(), str(tmp_path / "blobless"))
    assert " blob " not in git(tmp_path / "blobless", "cat-file", "--batch-check", "--batch-all-objects")
    (tmp_path / "blobless" / "lib").mkdir()
    ledger = led.build_ledger(skill, str(tmp_path / "blobless" / "lib"), "v1")
    assert ledger["claims"] == led.build_ledger(skill, str(root), commit)["claims"]
    # Without the folders either, git cannot say which files there are: refused, never guessed.
    git(tmp_path, *clone, "--filter=tree:0", root.parent.as_uri(), str(tmp_path / "treeless"))
    git(tmp_path / "treeless", "remote", "set-url", "origin", (tmp_path / "gone").as_uri())
    with pytest.raises(ValueError, match=f"cannot list the files of {commit} in .*treeless. ."):
        led.build_ledger(skill, str(tmp_path / "treeless"), commit)


def test_the_refusal_of_a_commit_holds_what_git_said(tmp_path, source, monkeypatch, capsys):
    monkeypatch.setenv("LC_ALL", "C")
    root, _ = source
    with pytest.raises(ValueError, match="'v2' in .*lib"):
        led.resolve_commit(str(root), "v2")
    with pytest.raises(ValueError, match="names no one commit"):
        led.resolve_commit(str(root), "^v1")
    assert led.main(["list", "--skill-dir", str(package(tmp_path / "pkg", "")), "--source-root", str(tmp_path / "none"), "--commit", "v1"]) == 2
    assert "cannot change to" in json.loads(capsys.readouterr().out)["error"]


def test_an_error_names_the_home_folder_as_a_tilde(tmp_path, source, monkeypatch, capsys):
    home = tmp_path / "home"
    home.mkdir()
    (home / ".gitconfig").write_text("no config\n", encoding="utf-8")
    skill = package(tmp_path / "pkg", "It opens the store once [SRC:a.py:L1]\n")
    for name in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(name, str(home))
    for name in ("GIT_CONFIG_GLOBAL", "XDG_CONFIG_HOME"):
        monkeypatch.delenv(name, raising=False)

    def error(*args) -> str:
        assert led.main(["list", "--skill-dir", str(skill), *map(str, args)]) != 0
        return json.loads(capsys.readouterr().out)["error"]

    for message in (
        error("--source-root", source[0], "--commit", "v1"),  # git names its broken settings file
        error("--source-root", home / "none", "--commit", "v1"),
        error("--output", home / "none" / "ledger.json"),
    ):
        assert "~" in message
        assert not [form for form in (str(home), home.as_posix(), repr(str(home))[1:-1]) if form in message], message
    # git may name the folder that a linked home folder leads to.
    with monkeypatch.context() as patch:
        patch.setattr(led.os.path, "realpath", lambda path: str(tmp_path / "disk"))
        led._fail(1, "ANY", f"{home / 'a'} is {tmp_path / 'disk' / 'a'}")
    assert json.loads(capsys.readouterr().out)["error"].replace("\\", "/") == "~/a is ~/a"
    # Such a folder may end in the path of the home folder: /home is a link to /var/home.
    linked = f"{tmp_path.as_posix()}/var{home.as_posix().removeprefix(home.drive)}"
    with monkeypatch.context() as patch:
        patch.setattr(led.os.path, "realpath", lambda path: linked)
        led._fail(1, "ANY", f"{linked}/a and {home.as_posix()}/b, not /mnt{linked}/c")
    assert json.loads(capsys.readouterr().out)["error"] == f"~/a and ~/b, not /mnt{linked}/c"
    # A folder beside it whose name begins the same is another folder.
    assert "home-two" in error("--source-root", tmp_path / "home-two", "--commit", "v1")
    assert "~-two" not in error("--source-root", tmp_path / "home-two", "--commit", "v1")


def test_the_commit_of_a_sha256_repository(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q", "--object-format=sha256")
    git(repo, "commit", "-q", "--allow-empty", "-m", "one")
    commit = led.resolve_commit(str(repo), "HEAD")
    assert (len(commit), commit) == (64, git(repo, "rev-parse", "HEAD"))


def test_a_commit_the_repository_lacks_is_refused(tmp_path, source, capsys):
    root, _ = source
    skill = package(tmp_path / "pkg", "A claim of some length [SRC:a.py:L1]")
    out = tmp_path / "claims-ledger-x.json"
    for where, commit in ((root, "0" * 40), (root, "--since=2020"), (root, "^v1"), (root, ""), (root, "v1^{tree}"), (tmp_path / "none", "v1")):
        args = ["list", "--skill-dir", str(skill), "--source-root", str(where), f"--commit={commit}", "--output", str(out)]
        assert led.main(args) == 2
        assert json.loads(capsys.readouterr().out)["code"] == "INVALID_INPUT"
    assert not out.exists()


def test_git_reads_the_given_repository_and_fetches_nothing(tmp_path, source, monkeypatch):
    root, commit = source
    seen = []
    real = subprocess.run
    monkeypatch.setattr(led.subprocess, "run", lambda *args, **kw: (seen.append(kw["env"]), real(*args, **kw))[1])
    monkeypatch.setenv("GIT_DIR", str(tmp_path / "elsewhere"))
    tree = led.Source(str(root), "v1")
    assert (tree.commit, tree.find("src/a b.py"), tree.find("gone.py")) == (commit, "src/a b.py", None)
    assert tree.lines("src/a b.py") == ["x = 1"]
    assert {env["GIT_NO_LAZY_FETCH"] for env in seen} == {"1"}


def test_the_git_location_variables_are_the_ones_every_script_drops():
    text = (REPO / "skills" / "bmod-skf" / "scripts" / "skf-merge-ccc-exclusions.py").read_text(encoding="utf-8")
    names = re.search(r"^GIT_LOCATION_VARS = \((.*?)^\)", text, re.S | re.M).group(1)
    assert tuple(re.findall(r'"(\w+)"', names)) == led.GIT_LOCATION_VARS


# --- the file and the command -------------------------------------------------------


def run(*args, script: Path = SCRIPT, **env) -> subprocess.CompletedProcess:
    command = [sys.executable, str(script), *map(str, args)]
    return subprocess.run(command, capture_output=True, encoding="utf-8", env={**os.environ, **env})


def test_the_ledger_file(tmp_path):
    skill = package(tmp_path / "pkg", "The first claim of two [SRC:a.py:L1]\n\nThe second claim of two [QMD:n:a.md]\n\nNo source here\n")
    out = tmp_path / "claims-ledger-20261220T101500Z-0a1b2c3d.json"
    done = run("list", "--skill-dir", skill, "--output", out)
    assert done.returncode == 0, done.stdout + done.stderr
    text = out.read_bytes().decode("utf-8")
    ledger = json.loads(text)
    none_read = {"read": 0, "carried": 0, "confirmed": 0, "refuted": 0, "unsupported": 0, "cannot-tell": 0}
    first, second = ledger.pop("claims")
    assert ledger == {
        "schema_version": 1, "run_id": "20261220T101500Z-0a1b2c3d", "source": None, "source_folder": None, "rules": 1,
        "sample": None,
        "counts": {"claims": 2, "uncited": 1, **none_read, "unread": 2},
    }
    assert first == {"id": first["id"], "places": [{"file": "SKILL.md", "line": 5}], "unread": "not-sampled"}
    assert second == {"id": second["id"], "places": [{"file": "SKILL.md", "line": 7}], "unread": "qmd-only"}
    assert re.fullmatch(r"c1-[0-9a-f]{12}", first["id"])
    assert sum(line.strip().startswith('{"id": ') for line in text.splitlines()) == 2
    assert "\r" not in text
    assert json.loads(done.stdout) == {"source": None, "counts": ledger["counts"], "skipped": [], "output": str(out)}
    printed = run("list", "--skill-dir", skill)
    assert json.loads(printed.stdout) == json.loads(text) | {"run_id": None}
    assert sorted(path.name for path in tmp_path.iterdir()) == [out.name, "pkg"]


def test_a_line_the_loader_leaves_out_is_named(tmp_path):
    ledger = led.build_ledger(package(tmp_path, "The text before it [SRC:a.py:L1]\n" + "x" * 32_001 + "\nthe text after it [SRC:a.py:L1]\n"))
    assert ledger["skipped"] == ["SKILL.md (1 line(s) over 32000 characters)"]
    assert [claim["places"][0]["line"] for claim in ledger["claims"]] == [5, 7]
    assert json.loads(led.render(ledger)) == ledger


def test_the_summary_names_what_was_left_out(tmp_path):
    skill = package(tmp_path / "pkg", "x" * 32_001 + "\nThe text after it [SRC:a.py:L1]\n")
    done = run("list", "--skill-dir", skill, "--output", tmp_path / "ledger.json")
    assert json.loads(done.stdout)["skipped"] == ["SKILL.md (1 line(s) over 32000 characters)"]
    assert json.loads((tmp_path / "ledger.json").read_text(encoding="utf-8"))["run_id"] is None


def test_a_name_outside_the_code_page_is_printed(tmp_path):
    skill = package(tmp_path / "pkg", "", **{"a\u2192b": "A claim of some length [SRC:a.py:L1]"})
    done = run("list", "--skill-dir", skill, PYTHONIOENCODING="cp1252")
    assert json.loads(done.stdout)["claims"][0]["places"] == [{"file": "references/a\u2192b.md", "line": 1}]


def test_a_file_name_that_is_no_text_is_written_as_an_escape(tmp_path):
    led.write_file(tmp_path / "ledger.json", '"a\udc80"')
    assert (tmp_path / "ledger.json").read_bytes() == b'"a\\udc80"'


def test_a_package_with_no_claim_gives_an_empty_ledger(tmp_path):
    ledger = led.build_ledger(package(tmp_path, ""))
    assert ledger["claims"] == []
    assert json.loads(led.render(ledger)) == ledger


def test_a_failed_write_leaves_the_old_ledger_and_nothing_else(tmp_path, monkeypatch, capsys):
    skill = package(tmp_path / "pkg", "A claim of some length [SRC:a.py:L1]")
    out = tmp_path / "out" / "claims-ledger-x.json"
    out.parent.mkdir()
    out.write_text("old", encoding="utf-8")
    names = []

    def refuse(tmp, target):
        names.append(Path(tmp).name)
        raise PermissionError("no")

    monkeypatch.setattr(led.os, "replace", refuse)
    assert led.main(["list", "--skill-dir", str(skill), "--output", str(out)]) == 1
    assert json.loads(capsys.readouterr().out)["code"] == "WRITE_FAILED"
    assert names[0].startswith("claims-ledger-x.json.")
    assert names[0].endswith(".skf-tmp")
    assert [path.name for path in out.parent.iterdir()] == [out.name]
    assert out.read_text(encoding="utf-8") == "old"


@pytest.mark.parametrize("output", [".", "nul\0.json", "missing/ledger.json"])
def test_an_output_that_names_no_file_is_a_failed_write(tmp_path, monkeypatch, capsys, output):
    skill = package(tmp_path / "pkg", "A claim of some length [SRC:a.py:L1]")
    monkeypatch.chdir(tmp_path)
    assert led.main(["list", "--skill-dir", str(skill), "--output", output]) == 1
    assert json.loads(capsys.readouterr().out)["code"] == "WRITE_FAILED"


def test_a_skill_md_that_cannot_be_read_is_refused(tmp_path, monkeypatch, capsys):
    skill = package(tmp_path / "pkg", "", more="A claim of some length [SRC:a.py:L1]")
    read = Path.read_bytes

    def refuse(path):
        if path.name == "SKILL.md":
            raise PermissionError("no")
        return read(path)

    monkeypatch.setattr(Path, "read_bytes", refuse)
    assert led.main(["list", "--skill-dir", str(skill)]) == 2
    assert json.loads(capsys.readouterr().out)["code"] == "INVALID_INPUT"


def test_a_missing_helper_and_a_failed_listing(tmp_path, monkeypatch, capsys):
    skill = package(tmp_path / "pkg", "A claim of some length [SRC:a.py:L1]")
    alone = tmp_path / "alone" / SCRIPT.name
    alone.parent.mkdir()
    alone.write_bytes(SCRIPT.read_bytes())
    done = run("list", "--skill-dir", skill, script=alone)
    assert (done.returncode, json.loads(done.stdout)["code"]) == (1, "HELPER_MISSING")
    monkeypatch.setenv("PATH", str(alone.parent))
    assert led.main(["list", "--skill-dir", str(skill), "--source-root", str(tmp_path), "--commit", "v1"]) == 1
    assert json.loads(capsys.readouterr().out)["code"] == "HELPER_MISSING"
    monkeypatch.setattr(led, "list_claims", lambda package: 1 / 0)
    assert led.main(["list", "--skill-dir", str(skill)]) == 1
    assert json.loads(capsys.readouterr().out)["code"] == "LIST_FAILED"


def test_usage_errors(tmp_path):
    skill = package(tmp_path / "pkg", "A claim of some length [SRC:a.py:L1]")
    assert run().returncode == 2
    assert run("list").returncode == 2
    assert run("list", "--skill-dir", skill, "--commit", "v1").returncode == 2
    missing = run("list", "--skill-dir", tmp_path / "none")
    assert missing.returncode == 2
    assert json.loads(missing.stdout)["code"] == "INVALID_INPUT"


def test_plan_reads_the_commit_the_package_records(tmp_path, source):
    """init.md passes no --commit: metadata.json's source_commit is it, and a value git would take for an option or
    prose is a commit git does not find."""
    root, commit = source
    skill = package(tmp_path / "pkg", "This cites a file [SRC:src/a b.py:L1]\n")

    def plan(name: str, *flags: str) -> tuple[int, str, str]:
        folder = tmp_path / name
        folder.mkdir()
        done = subprocess.run([sys.executable, str(led.__file__), "plan", "--skill-dir", str(skill), "--source-root",
                               str(root), "--ledger", str(folder / "claims-ledger-20261220T101500Z-0a1b2c3d.json"), "--plan",
                               str(folder / "plan.json"), "--batch", str(folder / "batch.json"), *flags],
                              capture_output=True, text=True, encoding="utf-8")
        planned = folder / "plan.json"
        return (done.returncode, planned.read_text(encoding="utf-8").replace(name, "") if planned.exists() else "",
                done.stdout)

    (skill / "metadata.json").write_text(json.dumps({"source_commit": commit}), encoding="utf-8")
    code, recorded, out = plan("recorded")
    assert code == 0 and commit in recorded, out
    assert recorded == plan("typed", "--commit", commit)[1]
    for at, value in enumerate((None, "", "the user's $HOME", "--all", {"a": commit})):
        (skill / "metadata.json").write_text(json.dumps({"source_commit": value}), encoding="utf-8")
        code, planned, out = plan(f"bad-{at}")
        assert (code, planned) == (2, "") and "error" in json.loads(out), value
        assert ("records no one source_commit" in out) == (value in (None, "") or isinstance(value, dict)), out
