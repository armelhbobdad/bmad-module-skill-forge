#!/usr/bin/env python3
"""Tests for skf-drift-sentinel.py check --sarif: the SARIF 2.1.0 file of a check.

The projects, the remotes (bare repositories served through url.<file uri>.insteadOf, so no host is asked) and the
saved results come from test_skf_drift_sentinel_check.py. The file is checked against the official SARIF 2.1.0
schema, kept in test/fixtures/sarif-2.1.0/ (its README says where it comes from).
"""

from __future__ import annotations

import contextlib
import errno
import hashlib
import importlib.util
import io
import json
import ntpath
import os
import re
import signal
import stat
import subprocess
import sys
import tempfile
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import jsonschema
import pytest

REPO = Path(__file__).resolve().parents[2]
SCHEMA = json.loads((REPO / "test" / "fixtures" / "sarif-2.1.0" / "sarif-schema-2.1.0.json").read_text("utf-8"))
_SPEC = importlib.util.spec_from_file_location("skf_drift_sentinel_check_tests", Path(__file__).with_name(
    "test_skf_drift_sentinel_check.py"))
checks = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(checks)
mod, Remote, ONE, TWO, NEWS, FOUND = checks.mod, checks.Remote, checks.ONE, checks.TWO, checks.NEWS, checks.FOUND
project = checks.project  # the fixture
needs_ast_grep = checks.needs_ast_grep
# A relative reference of RFC 3986 with no scheme, query or fragment: unreserved characters, percent-encoded bytes,
# sub-delims, ":" and "@", and "/" between the parts.
RELATIVE_URI_RE = re.compile(r"(?:[A-Za-z0-9\-._~!$&'()*+,;=@]|%[0-9A-F]{2})+(?:/(?:[A-Za-z0-9\-._~!$&'()*+,;=:@]"
                             r"|%[0-9A-F]{2})+)*")


def _sarif(project, *flags: str, target: Path | None = None) -> tuple[SimpleNamespace, dict | None]:
    """One check, and the file it wrote: at a `target` of its own, no file of an earlier check is there to be read."""
    if target is None:
        target = project.tmp / "drift.sarif"
        target.unlink(missing_ok=True)
    ran = project.run("check", "--sarif", str(target), *flags)
    return ran, json.loads(target.read_text(encoding="utf-8")) if target.is_file() else None


def _valid(log: dict) -> list[dict]:
    """The results of a log the official schema takes, none of them an error."""
    jsonschema.Draft4Validator(SCHEMA).validate(log)
    results = log["runs"][0]["results"]
    assert {result["level"] for result in results} <= {"warning", "note"}
    assert [rule["defaultConfiguration"]["level"] for rule in log["runs"][0]["tool"]["driver"]["rules"]] == [
        "warning", "warning", "note"]
    return results


def _where(result: dict) -> tuple[str, int]:
    place = result["locations"][0]["physicalLocation"]
    return place["artifactLocation"]["uri"], place["region"]["startLine"]


def _failures(log: dict) -> list[str] | None:
    """What the run says of the checks that failed, or None when it says that all went well."""
    [ran] = log["runs"][0]["invocations"]
    said = ran["toolExecutionNotifications"]
    assert ran["executionSuccessful"] is (said == []) and {one["level"] for one in said} <= {"error"}
    return [one["message"]["text"] for one in said] or None


def _print(result: dict) -> str:
    prints = result["partialFingerprints"]
    assert set(prints) == {"skfDriftName/v1", "primaryLocationLineHash"} and len(set(prints.values())) == 1
    return prints["skfDriftName/v1"]


def _texts(project, saved: dict, failure: str | None = None) -> list[str]:
    return [r["message"]["text"] for r in mod._sarif_results(_skill(project), saved, project.root, failure)]


def _resolved(root: Path, uri: str) -> Path:
    assert RELATIVE_URI_RE.fullmatch(uri), uri
    return root.joinpath(*(os.fsdecode(urllib.parse.unquote_to_bytes(part)) for part in uri.split("/")))


def _skill(project, name: str = "demo") -> object:
    return next(skill for skill in mod.skills_of(project.root, []) if skill.name == name)


# --------------------------------------------------------------------------
# What the file holds
# --------------------------------------------------------------------------


@needs_ast_grep
def test_a_check_writes_a_valid_file_whose_results_stand_where_the_fix_goes(project) -> None:
    library = Remote(project.tmp, "lib")
    first = library.push(ONE, "v1.0.0")
    library.push(TWO, "v1.1.0")
    project.skill("demo", library, "v1.0.0", first, text="# demo\n\n`run`\n\n`stop`\n")
    project.skill("same", library, "v1.1.0", library.push({}, "v1.1.0"))
    ran, log = _sarif(project)
    assert (ran.code, ran.lines["demo"]) == (0, f"pinned to v1.0.0, upstream is v1.1.0 {NEWS} (checked today).")
    results = _valid(log)
    assert _failures(log) is None
    driver = log["runs"][0]["tool"]["driver"]
    assert (driver["name"], [rule["id"] for rule in driver["rules"]]) == (
        "skf-drift-sentinel", ["api-removed", "api-changed", "upstream-moved"])
    for rule in driver["rules"]:
        texts = [rule[key]["text"] for key in ("shortDescription", "fullDescription", "help")]
        assert all(texts) and len(set(texts)) == 3
    skill_md = "skills/demo/1.0.0/demo/SKILL.md"
    assert [(r["ruleId"], r["message"]["text"], _where(r)) for r in results] == [
        ("upstream-moved", "demo: pinned to v1.0.0, upstream is v1.1.0 with 1 new name; 2 names this skill documents "
                           "changed or went. New names: `start` (lib/api.py:2).", (skill_md, 1)),
        ("api-removed", "demo: `stop` is gone in v1.1.0: it was public in v1.0.0 (lib/api.py:2).", (skill_md, 5)),
        ("api-changed", "demo: `run` is declared differently in v1.1.0 (lib/api.py:1) than in v1.0.0 "
                        "(lib/api.py:1).", (skill_md, 3))]
    for result in results:
        assert _resolved(project.root, _where(result)[0]) == project.skills / "demo" / "1.0.0" / "demo" / "SKILL.md"
    name = {"upstream-moved": "", "api-removed": "stop", "api-changed": "run"}
    assert [_print(r) for r in results] == [hashlib.sha256(f"demo|{r['ruleId']}|{name[r['ruleId']]}".encode())
                                            .hexdigest()[:16] for r in results]


def test_every_skill_of_the_run_is_taken_from_its_saved_result(project, monkeypatch) -> None:
    """Also a skill whose check failed: it keeps the result saved before."""
    library = Remote(project.tmp, "lib")
    first = library.push(ONE, "v1.0.0")
    paths = {name: project.skill(name, library, "v1.0.0", first, text="`gone0` `changed0`\n")
             for name in ("failed", "fine", "fresh")}
    for name in ("failed", "fine"):
        paths[name].parent.mkdir(parents=True)
        paths[name].write_text(json.dumps(checks._result(pinned={"ref": "v1.0.0", "commit": first})), "utf-8")
    ask = mod._ask

    def fails_for_one(source: dict, run) -> dict:
        if run_skill[0] == "failed":
            raise mod._CheckFailed("the remote did not answer")
        return ask(source, run)

    run_skill = [None]
    check = mod.check

    def named(skill, source, saved, run):
        run_skill[0] = skill.name
        return check(skill, source, saved, run)

    monkeypatch.setattr(mod, "_ask", fails_for_one)
    monkeypatch.setattr(mod, "check", named)
    ran, log = _sarif(project)
    assert ran.code == 1
    results = _valid(log)
    assert sorted({r["message"]["text"].split(":")[0] for r in results}) == ["failed"]  # fine and fresh are up to date
    assert [r["ruleId"] for r in results] == ["upstream-moved", "api-removed", "api-changed"]
    assert _failures(log) == ["failed: This check failed: the remote did not answer"]


def test_a_file_with_no_result_says_which_checks_failed(project, monkeypatch) -> None:
    """In a fresh checkout nothing is saved, so a failed check has no result: the file must not read as a clean one."""
    monkeypatch.setattr(Path, "home", lambda: project.tmp)
    for name in ("one", "two"):
        library = Remote(project.tmp, name)
        project.skill(name, library, "v1.0.0", library.push(ONE, "v1.0.0"), source_repo=(
            f"https://me:s3cret@github.com/acme/{name}"))
        library.vanish()
    fine = Remote(project.tmp, "fine")
    project.skill("fine", fine, "v1.0.0", fine.push(ONE, "v1.0.0"))
    with open(os.environ["GIT_CONFIG_GLOBAL"], "a", encoding="utf-8", newline="\n") as config:
        config.write(f'[url "{(project.tmp / "remotes").as_uri()}/"]\n\tinsteadOf = https://me:s3cret@github.com/acme/\n')
    ran, log = _sarif(project)
    assert (ran.code, _valid(log)) == (1, [])
    failures = _failures(log)
    assert [text.split(": This check failed: ")[0] for text in failures] == ["one", "two"]
    for text in failures:
        assert ran.lines[text.split(":")[0]].endswith(text.split(": ", 1)[1])  # as the line says it
        assert "s3cret" not in text and str(project.tmp) not in text and "\n" not in text


def test_a_file_with_no_result_is_whole_and_takes_the_place_of_the_last(project) -> None:
    library = Remote(project.tmp, "lib")
    project.skill("demo", library, "v1.0.0", library.push(ONE, "v1.0.0"))
    target, old = project.tmp / "drift.sarif", '{"version": "2.1.0", "runs": [{"results": ["an old alert"]}]}'
    target.write_text(old, encoding="utf-8")
    ran, log = _sarif(project, target=target)
    assert (ran.code, _valid(log)) == (0, [])
    project.skills.joinpath("demo", "active").unlink()  # no skill at all
    target.write_text(old, encoding="utf-8")
    ran, log = _sarif(project, target=target)
    assert (ran.code, ran.lines, _valid(log)) == (0, {}, [])
    assert [path.name for path in target.parent.iterdir() if ".skf-tmp" in path.name] == []


def _saved_with(**names: list[dict]) -> dict:
    counts = checks._counts(len(names.get("added", [])), sum(r["documented"] is not None for r in names.get(
        "removed", [])), sum(r["documented"] is not None for r in names.get("changed", [])), len(names.get("unread",
                                                                                                         [])))
    return checks._result(counts=counts, names={"added": [], "removed": [], "changed": [], "unread": [], **names})


def test_a_saved_result_of_every_null_place_says_none_of_them(project) -> None:
    path = project.skill("demo", None, "v1", "a" * 40, text="`r` `c`\n", source_repo="https://github.com/acme/lib")
    saved = _saved_with(added=[{"name": "n", "at": None}],
                        removed=[{"name": "r", "covered": False, "documented": "SKILL.md:1", "pinned_at": None},
                                 {"name": "x", "covered": False, "documented": None, "pinned_at": None}],
                        changed=[{"name": "c", "covered": True, "documented": "SKILL.md:1", "pinned_at": None,
                                  "at": None}],
                        unread=[{"name": "u", "covered": True, "documented": None, "pinned_at": None, "at": None}])
    assert mod._is_result(saved)
    texts = _texts(project, saved)
    assert texts == ["demo: pinned to v1, upstream is v2 with 1 new name; 2 names this skill documents changed or "
                     "went; 1 name could not be compared. New names: `n`. Not compared: `u`.",
                     "demo: `r` is gone in v2: it was public in v1.", "demo: `c` is declared differently in v2 than in v1."]
    assert not any("None" in text or "null" in text for text in texts)
    assert path.parent.exists() is False  # nothing was written


def test_up_to_twenty_names_then_how_many_more(project) -> None:
    project.skill("demo", None, "v1", "a" * 40, source_repo="https://github.com/acme/lib")
    saved = _saved_with(added=[{"name": f"n{n:02}", "at": f"lib/a.py:{n}"} for n in range(1, 26)])
    text = _texts(project, saved)[0]
    assert text.endswith("New names: " + ", ".join(f"`n{n:02}` (lib/a.py:{n})" for n in range(1, 21)) + " and 5 more.")
    saved = _saved_with(added=[{"name": f"n{n:02}", "at": None} for n in range(1, 21)])
    text = _texts(project, saved)[0]
    assert text.endswith("New names: " + ", ".join(f"`n{n:02}`" for n in range(1, 21)) + ".")  # all, no "0 more"
    lost = checks._result(status="not-compared", reason="no-public-names", counts=None, names=None,
                          unmatched_include=[{"pattern": "src/**", "side": "upstream"},
                                             {"pattern": "old/**", "side": "pinned"}],
                          not_followed=[{"entry": "lib/index.js", "from": "@acme/core", "side": "both"}])
    assert _texts(project, lost)[0] == (
        "demo: pinned to v1, upstream is v2, names not compared: the brief covers no public name Skill Forge can read. "
        "1 include pattern of its brief no longer matches a file upstream: correct the brief. Not followed: "
        "`@acme/core` in `lib/index.js`. Patterns to correct: `src/**`.")


def test_a_name_not_compared_says_whose_place_it_has_and_what_the_list_leaves_out(project) -> None:
    project.skill("demo", None, "v1", "a" * 40, source_repo="https://github.com/acme/lib")
    unread = [{"name": "a", "covered": True, "documented": None, "pinned_at": "lib/a.py:1", "at": "lib/b.py:2"},
              {"name": "b", "covered": True, "documented": None, "pinned_at": "lib/a.py:3"}]
    saved = _saved_with(unread=unread)
    assert _texts(project, saved)[0].endswith(" Not compared: `a` (lib/b.py:2), `b` (in v1: lib/a.py:3).")
    saved["counts"]["unread_outside_scope"] = 2
    assert _texts(project, saved)[0].endswith("`b` (in v1: lib/a.py:3), and 2 outside the brief's scope.")
    saved = _saved_with(unread=[{"name": f"n{n:02}", "covered": True, "documented": None} for n in range(22)])
    saved["counts"]["unread_outside_scope"] = 1
    assert _texts(project, saved)[0].endswith(", `n19` and 2 more, and 1 outside the brief's scope.")
    saved = _saved_with()
    saved["counts"]["unread_outside_scope"] = 1
    assert _texts(project, saved)[0].endswith("could not be compared. Not compared: 1 outside the brief's scope.")


def test_a_long_place_keeps_its_file_name_and_its_line() -> None:
    shown = mod._place("lib/" + "very_long_package_name/" * 8 + "implementation.py:1234")
    assert shown.startswith(" (lib/very_long") and shown.endswith("/implementation.py:1234)")
    assert "..." in shown and len(shown) == mod.SHOWN_CHARACTERS + 3
    assert "s3cret" not in mod._place("https://me:s3cret" + "x" * 60 + "@h.example/" + "a" * 60 + ".py:1")


def test_what_the_file_says_of_a_failed_check_is_clean(project) -> None:
    """A failure is often what a remote sent."""
    project.skill("demo", None, "v1", "a" * 40, source_repo="https://github.com/acme/lib")
    log = mod.to_sarif([(_skill(project), None, "fatal: \x1b[2J\u202eno https://me:s3cret@h.example/x")], project.root)
    [said] = _failures(log)
    assert _valid(log) == [] and said.startswith("demo: This check failed: fatal: ")
    assert said.endswith("no https://h.example/x") and not re.search("[\x00-\x1f\u202e]", said), said


def test_a_place_in_the_library_is_shown_whole_whatever_the_home_folder_is(project, monkeypatch) -> None:
    """A container's home is /app, and `src/(g)/app/y.js` a library's file."""
    monkeypatch.setattr(mod, "_homes", lambda: ["/app"])
    project.skill("demo", None, "v1", "a" * 40, text="`r` `c`\n", source_repo="https://github.com/acme/lib")
    place = {"covered": True, "documented": "SKILL.md:1", "pinned_at": "src/(g)/app/y.js:1"}
    saved = _saved_with(added=[{"name": "n", "at": "c++/app/n.js:2"}], removed=[{"name": "r", **place}],
                        changed=[{"name": "c", **place, "at": "[slug]/app/y.js:3"}])
    saved["not_followed"] = [{"entry": "(g)/app/i.js", "from": "react", "side": "both"}]
    log = mod.to_sarif([(_skill(project), saved, "cannot read /app/lib")], project.root)
    texts = [r["message"]["text"] for r in _valid(log)]
    assert "`n` (c++/app/n.js:2)." in texts[0] and "`react` in `(g)/app/i.js`." in texts[0]
    assert "(src/(g)/app/y.js:1)" in texts[1]
    assert "in v2 ([slug]/app/y.js:3) than in v1 (src/(g)/app/y.js:1)." in texts[2]
    assert _failures(log) == ["demo: This check failed: cannot read ~/lib"]


def test_hostile_text_reaches_no_message(project, monkeypatch) -> None:
    project.skill("demo", None, "v1", "a" * 40, text="`r\\n\\nok`\n", source_repo="https://github.com/acme/lib")
    saved = _saved_with(
        added=[{"name": "a\x1b]0;x\x07\u202e`b` [c](http://d)", "at": "lib/a.py:1"}],
        removed=[{"name": "r\n\nok", "covered": True, "documented": "SKILL.md:2",
                  "pinned_at": "https://me:s3cret@h.example/x:1"}])
    monkeypatch.setattr(mod, "documented", lambda package: lambda name: "SKILL.md:2")
    saved["upstream"]["ref"] = "v2\u200f\x1b[2J"
    log = mod.to_sarif([(_skill(project), saved, None)], project.root)
    texts = [r["message"]["text"] for r in _valid(log)]
    for text in texts:
        assert not re.search("[\x00-\x1f\x7f\u200e\u200f\u202a-\u202e]", text), text
        assert "s3cret" not in text
    assert "`a\\x1b]0;x\\x07\\u202e'b' [c](http://d)` (lib/a.py:1)" in texts[0]
    assert texts[1] == "demo: `r ok` is gone in v2\\u200f\\x1b[2J: it was public in v1 (https://h.example/x:1)."


def test_a_saved_name_or_ref_of_half_a_character_ends_no_check(project, monkeypatch) -> None:
    """JSON can hold a lone surrogate, which has no UTF-8 bytes and which a strict reader of JSON refuses."""
    project.skill("demo", None, "v1", "a" * 40, source_repo="https://github.com/acme/lib")
    saved = _saved_with(removed=[{"name": name, "covered": True, "documented": "references/\udcff.md:1",
                                  "pinned_at": "\udfff"} for name in ("\ud800", "\udc80", "\udfff")])
    monkeypatch.setattr(mod, "documented", lambda package: lambda name: "references/\udcff.md:1")
    saved["upstream"]["ref"] = "v\ud800"
    assert mod._is_result(json.loads(json.dumps(saved)))
    text = json.dumps(mod.to_sarif([(_skill(project), saved, None)], project.root))
    results = _valid(json.loads(text))
    assert len({_print(r) for r in results}) == len(results) == 4
    assert not re.search(r"(?<!\\)(?:\\\\)*\\ud[89a-f]", text), text  # each is shown as its escape, not as itself
    assert _where(results[1])[0].endswith("/references/%FF.md")


@pytest.mark.parametrize("names", [None, 3, "x", [3], {"added": 3}])
def test_the_names_of_a_result_that_was_not_compared_are_not_read(names, project) -> None:
    project.skill("demo", None, "v1", "a" * 40, source_repo="https://github.com/acme/lib")
    saved = checks._result(status="not-compared", reason="no-brief", counts=None, names=names)
    assert mod._is_result(saved)  # its line does not read them
    assert [r["ruleId"] for r in _valid(mod.to_sarif([(_skill(project), saved, None)], project.root))] == ["upstream-moved"]


def test_a_name_of_the_most_characters_is_shown_whole() -> None:
    longest = "n" * mod.SHOWN_CHARACTERS
    assert (mod._quoted(longest), mod._quoted(longest + "x")) == (f"`{longest}`", f"`{longest[:-3]}...`")
    assert mod._place(longest) == f" ({longest})"


def _edited(project) -> tuple[Remote, Path]:
    """A comparison saved three days ago, of a skill whose text was then edited, and a remote that is away."""
    library = Remote(project.tmp, "lib")
    first = library.push(ONE, "v1.0.0")
    library.push(TWO, "v1.1.0")
    result = project.skill("demo", library, "v1.0.0", first, text="# demo\n\n`run`\n")
    package = project.skills / "demo" / "1.0.0" / "demo"
    checks._write(package / "references", {"io.md": "\n\n`stop`\n"})
    assert [(r["ruleId"], *_where(r)[0].rsplit("/", 1)[1:], _where(r)[1]) for r in _valid(_sarif(project)[1])] == [
        ("upstream-moved", "SKILL.md", 1), ("api-removed", "io.md", 3), ("api-changed", "SKILL.md", 3)]
    checks._older(result, 3)
    library.vanish()
    return library, package


@needs_ast_grep
def test_a_failed_check_looks_the_names_up_again_and_says_how_old_the_answer_is(project) -> None:
    _, package = _edited(project)
    (package / "SKILL.md").write_text("`run`\n", encoding="utf-8")  # another line
    (package / "references" / "io.md").unlink()  # the alert of `stop` is settled
    ran, log = _sarif(project)
    results = _valid(log)
    assert (ran.code, len(_failures(log))) == (1, 1)
    assert [(r["ruleId"], _where(r)[1]) for r in results] == [("upstream-moved", 1), ("api-changed", 1)]
    assert "changed or went (checked 3 days ago)." in results[0]["message"]["text"]
    assert results[1]["message"]["text"].endswith("(lib/api.py:1). Checked 3 days ago.")


@needs_ast_grep
def test_a_skill_that_cannot_be_read_keeps_the_places_of_its_saved_result(project) -> None:
    """Dropping the alerts would close them, and an exception would take the lines of every skill."""
    _, package = _edited(project)
    text = package / "SKILL.md"
    text.write_bytes(text.read_bytes() + b"\xff")
    other = Remote(project.tmp, "fine")
    project.skill("fine", other, "v1.0.0", other.push(ONE, "v1.0.0"))
    ran, log = _sarif(project)
    assert (ran.code, ran.lines["fine"]) == (1, "up to date with v1.0.0 (checked today).")
    results = _valid(log)
    assert [(r["ruleId"], _where(r)[1]) for r in results] == [
        ("upstream-moved", 1), ("api-removed", 3), ("api-changed", 3)]
    assert "changed or went (checked 3 days ago)." in results[0]["message"]["text"]
    assert all(r["message"]["text"].endswith(" Checked 3 days ago.") for r in results[1:])


@needs_ast_grep
@pytest.mark.parametrize("text", [None, b"one line\n\n", b"\xff\r\n\r\n`stop`"])
def test_a_saved_place_stays_only_while_its_file_and_line_are_there(text, project) -> None:
    """Else the alert stands at line 1 of SKILL.md, and is not closed."""
    _, package = _edited(project)
    (package / "references" / "z.md").write_bytes(b"\xff")  # the skill cannot be read
    io_md = package / "references" / "io.md"
    io_md.unlink() if text is None else io_md.write_bytes(text)
    ran, log = _sarif(project)
    removed = ("io.md", 3) if text and text.endswith(b"`stop`") else ("SKILL.md", 1)
    assert (ran.code, [(r["ruleId"], (_where(r)[0].rsplit("/", 1)[1], _where(r)[1])) for r in _valid(log)]) == (
        1, [("upstream-moved", ("SKILL.md", 1)), ("api-removed", removed), ("api-changed", ("SKILL.md", 3))])


@pytest.mark.skipif(os.name == "nt" or os.geteuid() == 0, reason="the mode of a file stops no one here")
def test_a_saved_place_stays_in_a_file_that_may_not_be_read(project) -> None:
    project.skill("demo", None, "v1", "a" * 40, source_repo="https://github.com/acme/lib")
    references = project.skills / "demo" / "1.0.0" / "demo" / "references"
    checks._write(references, {"io.md": "`r`\n"})
    saved = _saved_with(removed=[{"name": "r", "covered": True, "documented": "references/io.md:1", "pinned_at": None}])
    (references / "io.md").chmod(0)
    results = _valid(mod.to_sarif([(_skill(project), saved, "away")], project.root))
    assert [_where(r)[0].rsplit("/", 1)[1] for r in results] == ["SKILL.md", "io.md"]


def test_a_name_with_no_saved_place_gets_none_when_the_skill_cannot_be_read(project) -> None:
    project.skill("demo", None, "v1", "a" * 40, source_repo="https://github.com/acme/lib")
    (project.skills / "demo" / "1.0.0" / "demo" / "SKILL.md").write_bytes(b"\xff")
    saved = _saved_with(removed=[{"name": "r", "covered": True, "documented": None, "pinned_at": None}])
    assert len(_texts(project, saved, "away")) == 1  # upstream-moved


@needs_ast_grep
def test_a_newer_upstream_that_could_not_be_compared_leaves_the_note_alone(project) -> None:
    """Also with exit 0 and no failure in the file: the page says that the other alerts close then."""
    library = Remote(project.tmp, "lib")
    first = library.push(ONE, "v1.0.0")
    library.push(TWO, "v1.1.0")
    project.skill("demo", library, "v1.0.0", first)
    assert len(_valid(_sarif(project)[1])) == 3
    (library.work / "lib").rename(library.work / "src")
    library.push({}, "v1.2.0")
    ran, log = _sarif(project)
    [note] = _valid(log)
    assert (ran.code, _failures(log), note["ruleId"]) == (0, None, "upstream-moved")
    assert "upstream is v1.2.0, names not compared: " in note["message"]["text"]


@needs_ast_grep
@pytest.mark.skipif(os.name == "nt", reason="Windows allows no such file name")
@pytest.mark.parametrize("name", ["a\\b.md", "a\nb.md", "a:1.md"])
def test_a_reference_of_any_file_name_is_read_and_cited(name, project) -> None:
    library = Remote(project.tmp, "lib")
    first = library.push(ONE, "v1.0.0")
    library.push(TWO, "v1.1.0")
    project.skill("demo", library, "v1.0.0", first, text="nothing\n")
    references = project.skills / "demo" / "1.0.0" / "demo" / "references"
    checks._write(references, {name: "`run`\n`stop`\n"})
    ran, log = _sarif(project)
    assert (ran.code, [(_resolved(project.root, _where(r)[0]), _where(r)[1]) for r in _valid(log)[1:]]) == (
        0, [(references / name, 2), (references / name, 1)])
    assert project.run("line").lines == ran.lines
    assert project.run("check").git == ["ls-remote"]  # the saved comparison is read


def test_a_file_that_cannot_be_built_ends_no_run_without_its_lines(project, monkeypatch) -> None:
    library = Remote(project.tmp, "lib")
    project.skill("demo", library, "v1.0.0", library.push(ONE, "v1.0.0"))

    def breaks(*args: object) -> dict:
        raise TypeError("'NoneType' object is not subscriptable")

    monkeypatch.setattr(mod, "to_sarif", breaks)
    ran, log = _sarif(project)
    assert (ran.code, ran.lines, log) == (1, {"demo": "up to date with v1.0.0 (checked today)."}, None)
    assert ran.err == ("the SARIF file could not be written, and the results are saved: TypeError: 'NoneType' object "
                       "is not subscriptable\n")


def test_a_skill_outside_the_project_has_no_place_and_shows_no_folder(project) -> None:
    """A path that leaves the project says nothing to a scanner, and may name the user's home folder."""
    project.skill("demo", None, "v1", "a" * 40, text="\n`r`\n", source_repo="https://github.com/acme/lib")
    saved = _saved_with(removed=[{"name": "r", "covered": True, "documented": "SKILL.md:2", "pinned_at": None}])
    log = mod.to_sarif([(_skill(project), saved, None)], project.root / "sub" / "project")
    results = _valid(log)
    assert all("locations" not in r for r in results) and str(project.skills) not in json.dumps(log)
    assert [r["message"]["text"].split(". ", 1)[1:] for r in results][1] == ["The skill writes it at SKILL.md:2."]


# --------------------------------------------------------------------------
# Fingerprints
# --------------------------------------------------------------------------


def _keyed(results: list[dict]) -> dict[tuple[str, str], tuple[str, int, str]]:
    """{(rule, name): (fingerprint, line, text)} of one skill's results."""
    return {(r["ruleId"], r["message"]["text"].split("`")[1] if r["ruleId"] != "upstream-moved" else ""):
            (_print(r), _where(r)[1], r["message"]["text"]) for r in results}


@needs_ast_grep
def test_an_alert_stays_the_same_one_for_a_later_upstream_another_line_and_another_pin(project) -> None:
    library = Remote(project.tmp, "lib")
    first = library.push(ONE, "v1.0.0")
    library.push(TWO, "v1.1.0")
    project.skill("demo", library, "v1.0.0", first)
    project.skill("other", library, "v1.0.0", first)
    results = _valid(_sarif(project)[1])
    prints = [_print(r) for r in results]
    assert len(set(prints)) == len(prints) == 6  # three for each skill, none the same
    before = _keyed([r for r in results if r["message"]["text"].startswith("demo:")])
    assert sorted(before) == [("api-changed", "run"), ("api-removed", "stop"), ("upstream-moved", "")]

    library.push({"lib/api.py": "\n\n" + TWO["lib/api.py"]}, "v1.2.0")  # a later upstream, its lines further down
    later = _keyed([r for r in _valid(_sarif(project)[1]) if r["message"]["text"].startswith("demo:")])
    pin = library.push({**ONE, "lib/api.py": "\n" + ONE["lib/api.py"]}, "v1.0.1")
    project.skill("demo", library, "v1.0.1", pin, text="# demo\n\n`run`, `stop`\n")  # another pin, another line
    moved = _keyed([r for r in _valid(_sarif(project)[1]) if r["message"]["text"].startswith("demo:")])
    assert sorted(later) == sorted(moved) == sorted(before)
    for key in before:
        assert before[key][0] == later[key][0] == moved[key][0], key
    assert "(lib/api.py:3)" in later[("api-changed", "run")][2] and "v1.2.0" in later[("api-changed", "run")][2]
    assert "than in v1.0.1 (lib/api.py:2)" in moved[("api-changed", "run")][2]
    assert (before[("api-removed", "stop")][1], moved[("api-removed", "stop")][1]) == (1, 3)


# --------------------------------------------------------------------------
# Where a result stands
# --------------------------------------------------------------------------


def test_a_folder_name_of_any_letter_gives_a_uri_that_resolves_to_the_file(project) -> None:
    folder = "out put/#skills %25 \u00e9\u4e2d"
    checks.v7.make_v7_project(project.root, extra_skf={"skills_output_folder": "{project-root}/" + folder})
    project.skills.rmdir()
    project.skills = project.root.joinpath(*folder.split("/"))
    project.skills.mkdir(parents=True)
    project.skill("demo", None, "v1", "a" * 40, source_repo="https://github.com/acme/lib")
    references = project.skills / "demo" / "1.0.0" / "demo" / "references"
    checks._write(references, {"../SKILL.md": "nothing\n", "r\u00e9f #1.md": "`r`\n"})
    saved = _saved_with(removed=[{"name": "r", "covered": True, "documented": "references/r\u00e9f #1.md:1",
                                  "pinned_at": None}])
    results = _valid(mod.to_sarif([(_skill(project), saved, None)], project.root))
    uris = [_where(r)[0] for r in results]
    assert uris == ["out%20put/%23skills%20%2525%20%C3%A9%E4%B8%AD/demo/1.0.0/demo/SKILL.md",
                    "out%20put/%23skills%20%2525%20%C3%A9%E4%B8%AD/demo/1.0.0/demo/references/r%C3%A9f%20%231.md"]
    assert [_resolved(project.root, uri) for uri in uris] == [references.parent / "SKILL.md",
                                                               references / "r\u00e9f #1.md"]


def test_a_windows_path_gives_the_same_uri() -> None:
    uri = mod._uri("C:\\proj\\out put\\#s %25\\demo", "references/\u00e9 1.md", "C:\\proj", ntpath)
    assert uri == "out%20put/%23s%20%2525/demo/references/%C3%A9%201.md"
    assert mod._uri("D:\\skills\\demo", "SKILL.md", "C:\\proj", ntpath) is None  # another drive: no place


# --------------------------------------------------------------------------
# The rest of a check is as it was, and a file that cannot be written
# --------------------------------------------------------------------------


@needs_ast_grep
def test_without_sarif_the_lines_the_exit_code_and_the_saved_files_are_the_same(project, monkeypatch) -> None:
    class Fixed(datetime):
        @classmethod
        def now(cls, tz=None):
            moment = datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc)
            return moment.astimezone(tz) if tz else moment.astimezone().replace(tzinfo=None)

    monkeypatch.setattr(mod, "datetime", Fixed)
    library = Remote(project.tmp, "lib")
    first = library.push(ONE, "v1.0.0")
    library.push(TWO, "v1.1.0")
    paths = [project.skill(name, library, "v1.0.0", first) for name in ("a", "b")]
    project.skill("c", None, "v1", "a" * 40, source_repo="../lib")
    runs = []
    for flags in (["--sarif", str(project.tmp / "drift.sarif")], []):
        for path in paths:
            path.unlink(missing_ok=True)
        ran = project.run("check", *flags)
        runs.append((ran.code, ran.lines, ran.err, ran.git, [path.read_bytes() for path in paths]))
    assert runs[0] == runs[1]


def test_a_target_that_cannot_be_written_stops_the_check_before_any_request(project, tmp_path) -> None:
    library = Remote(project.tmp, "lib")
    result = project.skill("demo", library, "v1.0.0", library.push(ONE, "v1.0.0"))
    folder = tmp_path / "out"
    folder.mkdir()
    for target, says in ((folder, "is a folder"), (tmp_path / "none" / "x.sarif", "no folder")):
        ran = project.run("check", "--sarif", str(target))
        assert (ran.code, ran.lines, ran.git, result.exists()) == (2, {}, [], False)
        assert mod._clean(f"--sarif {target}") in ran.err and says in ran.err  # ~ for a home folder, as on Windows
    ran = project.run("check", "--sarif", str(folder / ("n" * 300)))
    assert (ran.code, ran.lines, ran.git, "cannot be written: " in ran.err) == (2, {}, [], True), ran.err
    assert list(folder.iterdir()) == []


@pytest.mark.skipif(os.name == "nt" or os.geteuid() == 0, reason="the mode of a folder stops no one here")
@pytest.mark.parametrize("mode", [0, stat.S_IRUSR | stat.S_IXUSR, stat.S_IRUSR | stat.S_IWUSR])
def test_a_folder_the_user_may_not_write_or_search_is_a_usage_error(mode, project, monkeypatch) -> None:
    library = Remote(project.tmp, "lib")
    project.skill("demo", library, "v1.0.0", library.push(ONE, "v1.0.0"))
    monkeypatch.setattr(Path, "home", lambda: project.tmp)
    folder = project.tmp / "out"
    folder.mkdir()
    folder.chmod(mode)
    try:
        ran = project.run("check", "--sarif", str(folder / "x.sarif"))
    finally:
        folder.chmod(stat.S_IRWXU)
    assert (ran.code, ran.lines, ran.git) == (2, {}, [])
    assert ran.err == "--sarif ~/out/x.sarif cannot be written: Permission denied\n"
    assert list(folder.iterdir()) == []


def test_a_refusal_is_asked_for_once_on_windows_too(project, monkeypatch) -> None:
    """Python 3.11 to 3.13 try a temporary file of `tempfile` again, up to 2147483647 times, when Windows refuses it
    and os.access says that the folder can be written, which it says of any folder there. That branch, on any system."""
    tries = []

    class Windows:
        name, TMP_MAX, O_TEMPORARY = "nt", 2147483647, 0

        def __getattr__(self, name: str) -> object:
            return getattr(os, name)

        def access(self, *args: object) -> bool:
            return True

        def open(self, path: object, *args: object, **kwargs: object) -> int:
            return refuse(path)

    def refuse(path: object, *args: object, **kwargs: object) -> int:
        tries.append(str(path))
        if len(tries) > 50:
            pytest.fail(f"still trying: {tries[-1]}")
        raise PermissionError(errno.EACCES, "Permission denied", str(path))

    monkeypatch.setattr(tempfile, "_os", Windows())
    monkeypatch.setattr(tempfile, "TMP_MAX", Windows.TMP_MAX)
    monkeypatch.setattr(mod, "open", refuse, raising=False)
    with pytest.raises(mod._UsageError, match="x.sarif cannot be written: Permission denied"):
        mod._sarif_target(project.tmp / "x.sarif", [])
    assert len(tries) == 1 and Path(tries[0]).name.startswith("x.sarif.skf-tmp-")


def test_a_target_check_that_is_interrupted_leaves_no_file(project, monkeypatch) -> None:
    def interrupted(path: object, mode: str) -> None:
        open(path, mode).close()
        assert len(list(folder.iterdir())) == 1
        raise KeyboardInterrupt

    folder = project.tmp / "out"
    folder.mkdir()
    monkeypatch.setattr(mod, "open", interrupted, raising=False)
    with pytest.raises(KeyboardInterrupt):
        mod._sarif_target(folder / "x.sarif", [])
    assert list(folder.iterdir()) == []


@pytest.mark.parametrize("target", ["SKILL.md", "new.sarif", "references", "active", "brief", "result", "left-out"])
def test_a_file_of_a_skill_is_no_target(target, project) -> None:
    """Also one of a skill that --skill leaves out, and one that is not there yet: a check would write it."""
    library = Remote(project.tmp, "lib")
    first = library.push(ONE, "v1.0.0")
    result = project.skill("demo", library, "v1.0.0", first)
    project.skill("other", library, "v1.0.0", first)
    package = project.skills / "demo" / "1.0.0" / "demo"
    (package / "references").mkdir()
    path = {"SKILL.md": package / "SKILL.md", "new.sarif": package / "new.sarif",
            "references": package / "references" / "io.md", "active": project.skills / "demo" / "active" / "demo" / "SKILL.md",
            "brief": project.forge / "demo" / "skill-brief.yaml", "result": result,
            "left-out": project.skills / "other" / "1.0.0" / "other" / "metadata.json"}[target]
    result.parent.mkdir(parents=True)

    def files() -> dict[str, bytes]:
        return {str(one): one.read_bytes() for one in project.root.rglob("*") if one.is_file()}

    before = files()
    ran = project.run("check", "--skill", "demo", "--sarif", str(path))
    assert (ran.code, ran.lines, ran.git, files() == before) == (2, {}, [], True)
    assert ran.err.endswith(f" is a file of the skill {'other' if target == 'left-out' else 'demo'}\n"), ran.err


def test_another_spelling_of_a_skill_s_folder_is_no_target(project, monkeypatch) -> None:
    """On a file system that ignores case, or through a bind mount, two paths that no link joins name one folder."""
    project.skill("demo", None, "v1", "a" * 40)
    package, other = project.skills / "demo" / "1.0.0" / "demo", project.tmp.resolve() / "mounted"
    other.mkdir()
    same = os.path.samefile
    monkeypatch.setattr(os.path, "samefile", lambda one, two: same(*(package if Path(path) == other else path
                                                                     for path in (one, two))))
    with pytest.raises(mod._UsageError, match="is a file of the skill demo"):
        mod._sarif_target(other / "SKILL.md", mod.skills_of(project.root, []))
    assert mod._sarif_target(project.tmp / "x.sarif", mod.skills_of(project.root, [])).name == "x.sarif"


def test_a_file_beside_the_saved_results_is_a_target(project) -> None:
    library = Remote(project.tmp, "lib")
    result = project.skill("demo", library, "v1.0.0", library.push(ONE, "v1.0.0"))
    result.parent.mkdir(parents=True)
    ran, log = _sarif(project, target=result.with_name("drift.sarif"))
    assert (ran.code, _valid(log)) == (0, [])


@pytest.mark.parametrize("there", [True, False])
def test_a_link_stays_and_the_file_it_names_is_written(there, project) -> None:
    library = Remote(project.tmp, "lib")
    project.skill("demo", library, "v1.0.0", library.push(ONE, "v1.0.0"))
    (project.tmp / "reports").mkdir()
    real, link = project.tmp / "reports" / "real.sarif", project.tmp / "x.sarif"
    if there:
        real.write_text("an old report", encoding="utf-8")
    try:
        link.symlink_to(real)
    except OSError:
        pytest.skip("no symbolic link can be made here")
    ran, log = _sarif(project, target=link)
    assert (ran.code, link.is_symlink(), real.is_symlink(), _valid(log)) == (0, True, False, [])
    assert [path.name for path in real.parent.iterdir()] == ["real.sarif"]


@pytest.mark.skipif(os.name == "nt", reason="Windows has no such files in a folder")
def test_what_is_no_regular_file_is_no_target(project) -> None:
    library = Remote(project.tmp, "lib")
    project.skill("demo", library, "v1.0.0", library.push(ONE, "v1.0.0"))
    pipe, loop = project.tmp / "pipe", project.tmp / "loop"
    os.mkfifo(pipe)
    loop.symlink_to(loop)
    for target, says in ((pipe, "is no regular file"), (Path(os.devnull), "is no regular file"),
                         (loop, "cannot be written: ")):
        ran = project.run("check", "--sarif", str(target))
        assert (ran.code, ran.lines, ran.git, says in ran.err) == (2, {}, [], True), ran.err
    assert stat.S_ISFIFO(pipe.stat().st_mode) and loop.is_symlink()


@pytest.mark.parametrize("stream", ["stdout", "stderr"])
def test_the_file_the_lines_go_to_is_no_target(stream, project) -> None:
    """The one write would take the place of the other: `--sarif out.txt > out.txt`, or /dev/stdout."""
    library = Remote(project.tmp, "lib")
    project.skill("demo", library, "v1.0.0", library.push(ONE, "v1.0.0"))
    out, other = project.tmp / "out.txt", project.tmp / "other.txt"
    with open(out, "wb") as lines, open(other, "wb") as rest:
        done = subprocess.run([sys.executable, str(checks.SCRIPT), "check", "--project-root", str(project.root),
                               "--sarif", str(out)], timeout=60, **{"stdout": rest, "stderr": rest, stream: lines})
    said = (out if stream == "stderr" else other).read_text(encoding="utf-8")
    assert (done.returncode, said.endswith("out.txt is where this command's own lines go\n")) == (2, True), said


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="only Linux names an open file by a path of /proc")
@pytest.mark.parametrize("stdout", ["pipe", "file with no name"])
def test_dev_stdout_is_no_target_whatever_it_leads_to(stdout, project) -> None:
    library = Remote(project.tmp, "lib")
    project.skill("demo", library, "v1.0.0", library.push(ONE, "v1.0.0"))
    folder = project.tmp / "out"
    folder.mkdir()
    with tempfile.TemporaryFile(dir=folder) as unnamed:
        done = subprocess.run([sys.executable, str(checks.SCRIPT), "check", "--project-root", str(project.root),
                               "--sarif", "/dev/stdout"], stdout=subprocess.PIPE if stdout == "pipe" else unnamed,
                              stderr=subprocess.PIPE, timeout=60, encoding="utf-8")
        unnamed.seek(0)
        said = "is no regular file" if stdout == "pipe" else "is where this command's own lines go"
        assert (done.returncode, done.stderr, done.stdout or "", unnamed.read()) == (
            2, f"--sarif /dev/stdout {said}\n", "", b"")
        assert list(folder.iterdir()) == []


def test_a_closed_stdout_does_not_stop_the_file(project, monkeypatch) -> None:
    library = Remote(project.tmp, "lib")
    project.skill("demo", library, "v1.0.0", library.push(ONE, "v1.0.0"))
    target = project.tmp / "x.sarif"
    target.write_text("an old report", encoding="utf-8")
    monkeypatch.setattr(sys, "stdout", None)  # as Python has it for `>&-`
    code = mod.main(["check", "--project-root", str(project.root), "--sarif", str(target)])
    assert (code, _valid(json.loads(target.read_text(encoding="utf-8")))) == (0, [])


def test_a_file_that_could_not_be_written_at_the_end_keeps_the_results(project, monkeypatch) -> None:
    library = Remote(project.tmp, "lib")
    result = project.skill("demo", library, "v1.0.0", library.push(ONE, "v1.0.0"))
    target, whole = project.tmp / "drift.sarif", mod._write_whole

    def full(path: Path, text: str, run) -> None:
        if path == target:
            raise OSError(28, "No space left on device")
        whole(path, text, run)

    monkeypatch.setattr(mod, "_write_whole", full)
    ran, log = _sarif(project, target=target)
    assert (ran.code, ran.lines, log) == (1, {"demo": "up to date with v1.0.0 (checked today)."}, None)
    assert ran.err == ("the SARIF file could not be written, and the results are saved: [Errno 28] No space left on "
                       "device\n")
    assert checks._saved(result)["status"] == "up-to-date"


@pytest.mark.parametrize("when", ["during-a-check", "after-the-last-check"])
def test_a_stopped_run_writes_no_file(when, project, monkeypatch) -> None:
    library = Remote(project.tmp, "lib")
    project.skill("demo", library, "v1.0.0", library.push(ONE, "v1.0.0"))

    def stopped(skill, source, saved, run):
        run.stopped = 15  # what the signal handler does
        if when == "during-a-check":
            raise mod._Stopped("check", 0)
        return saved, None

    monkeypatch.setattr(mod, "check", stopped)
    handlers = {number: signal.getsignal(number) for number in mod.STOP_SIGNALS}
    try:
        ran, log = _sarif(project)
    finally:  # a stopped run leaves its signals ignored, which this test process must not keep
        for number, handler in handlers.items():
            signal.signal(number, handler)
    assert (ran.code, log) == (143, None)


def test_line_takes_no_sarif(project) -> None:
    with pytest.raises(SystemExit) as stopped, contextlib.redirect_stderr(io.StringIO()):
        mod.main(["line", "--project-root", str(project.root), "--sarif", "x.sarif"])
    assert stopped.value.code == 2
