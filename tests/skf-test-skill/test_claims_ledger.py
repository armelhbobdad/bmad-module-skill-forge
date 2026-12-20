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
    loaded = led.claim_checks().coherence().load_package(package(root, body, **files))
    return led.list_claims(loaded)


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
        "And a closing sentence,\nwith a | b in it [SRC:a.py:L2]",
        [(1, "Some text before it", ["SRC:a.py:L3"]), (4, "`x` | does a thing", ["SRC:a.py:L1"]),
         (6, "And a closing sentence, with a | b in it", ["SRC:a.py:L2"])], [5]),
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
        "The first ten, `x[:10]`, are kept [:L12]", [(1, "The first ten, `x[:10]`, are kept", [":L12"])], []),
    "a citation with no path": ("It has no path to show [SRC:]", [(1, "It has no path to show", ["SRC:"])], []),
    "brackets in a path": (
        "The page reads the slug [SRC:app/[slug]/page.tsx:L3]", [(1, "The page reads the slug", ["SRC:app/[slug]/page.tsx:L3"])], []),
    "a fence between blocks": (
        "The text before it [SRC:a.py:L1]\n```sh\necho not a claim [SRC:a.py:L2]\n```\nthe text after it [SRC:a.py:L3]",
        [(1, "The text before it", ["SRC:a.py:L1"]), (5, "the text after it", ["SRC:a.py:L3"])], []),
    "a tilde fence that holds a backtick fence": (
        "~~~md\n```\nnot a claim, but code [SRC:a.py:L1]\n```\n~~~\n\nThis one is a claim [SRC:a.py:L2]",
        [(7, "This one is a claim", ["SRC:a.py:L2"])], []),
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


def test_the_heading_of_a_claim_is_the_nearest_one_above(tmp_path):
    claims, _ = listed(tmp_path, "# One\n### Two [SRC:a.py:L1] ##\nA claim under two [SRC:a.py:L2]\n", more="A claim under none [SRC:a.py:L2]")
    assert [claim["heading"] for claim in claims] == ["Two", ""]


def test_files_are_listed_in_package_order(tmp_path):
    claims, _ = listed(tmp_path, "The last is first [SRC:a.py:L1]", b="Then comes the b [SRC:a.py:L1]", a="Then comes the a [SRC:a.py:L1]")
    assert [claim["places"][0]["file"] for claim in claims] == ["SKILL.md", "references/a.md", "references/b.md"]


@pytest.mark.parametrize(
    ("raw", "text"),
    [
        pytest.param(b"\xef\xbb\xbf" + HEAD.encode() + b"A claim with a mark [SRC:a.py:L1]\n", "A claim with a mark", id="a byte order mark"),
        pytest.param(HEAD.encode() + b"A claim with a \xff byte [SRC:a.py:L1]\n", "A claim with a \ufffd byte", id="a byte that is no UTF-8"),
        pytest.param(b"One line and no end [SRC:a.py:L1]", "One line and no end", id="one line"),
        pytest.param(b"---\nAfter a rule, no key [SRC:a.py:L1]\n\n---\n", "After a rule, no key", id="a rule on the first line"),
    ],
)
def test_odd_files_are_read(tmp_path, raw, text):
    claims, uncited = listed(tmp_path, raw)
    assert [claim["text"] for claim in claims] == [text]
    assert uncited == []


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
    """A repository whose folder `lib` is the source root; the working tree
    has moved on since the commit."""
    repo = tmp_path / "repo"
    (repo / "lib" / "src").mkdir(parents=True)
    (repo / "lib" / "src" / "a b.py").write_text("x = 1\n", encoding="utf-8")
    (repo / "shared.py").write_text("y = 1\n", encoding="utf-8")
    git(repo, "init", "-q")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "one")
    git(repo, "tag", "v1")
    (repo / "lib" / "src" / "a b.py").unlink()
    (repo / "lib" / "later.py").write_text("z = 1\n", encoding="utf-8")
    return repo / "lib", git(repo, "rev-parse", "HEAD")


CITED = {
    "a file of the commit": ("[SRC:src/a b.py:L1]", "not-sampled"),
    "a line past its end": ("[AST-low:src/a b.py:L999]", "not-sampled"),
    "one file of two": ("[SRC:gone.py:L1] [DOC:src/a b.py]", "not-sampled"),
    "a file beside the source root": ("[SRC:../shared.py:L1]", "not-sampled"),
    "a file outside the repository": ("[SRC:../../../outside.py:L1]", "no-source"),
    "a file of the working tree": ("[SRC:later.py:L1]", "no-source"),
    "a folder": ("[SRC:src]", "no-source"),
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


def test_a_commit_the_repository_lacks_is_refused(tmp_path, source, capsys):
    root, _ = source
    skill = package(tmp_path / "pkg", "A claim of some length [SRC:a.py:L1]")
    out = tmp_path / "claims-ledger-x.json"
    for where, commit in ((root, "0" * 40), (root, "--since=2020"), (tmp_path / "none", "v1")):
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
    assert led.resolve_commit(str(root), "v1") == commit
    assert led.files_at(str(root), commit, ["src/a b.py", "gone.py"]) == {"src/a b.py"}
    assert {env["GIT_NO_LAZY_FETCH"] for env in seen} == {"1"}


def test_the_git_location_variables_are_the_ones_every_script_drops():
    text = (REPO / "skills" / "bmod-skf" / "scripts" / "skf-merge-ccc-exclusions.py").read_text(encoding="utf-8")
    names = re.search(r"^GIT_LOCATION_VARS = \((.*?)^\)", text, re.S | re.M).group(1)
    assert tuple(re.findall(r'"(\w+)"', names)) == led.GIT_LOCATION_VARS


# --- the file and the command -------------------------------------------------------


def run(*args) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(SCRIPT), *map(str, args)], capture_output=True, encoding="utf-8")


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
        "schema_version": 1, "run_id": "20261220T101500Z-0a1b2c3d", "source": None, "rules": 1, "sample": None,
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


def test_usage_errors(tmp_path):
    skill = package(tmp_path / "pkg", "A claim of some length [SRC:a.py:L1]")
    assert run().returncode == 2
    assert run("list").returncode == 2
    assert run("list", "--skill-dir", skill, "--commit", "v1").returncode == 2
    missing = run("list", "--skill-dir", tmp_path / "none")
    assert missing.returncode == 2
    assert json.loads(missing.stdout)["code"] == "INVALID_INPUT"
