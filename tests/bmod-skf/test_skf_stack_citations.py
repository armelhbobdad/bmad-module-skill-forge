#!/usr/bin/env python3
"""Audit on a code-mode stack: does the project still hold the lines the stack cites?

Such a stack mostly cites lines that USE a library, so nothing asks what a
record is. `stamp` records a hash of each cited line and file when the stack
is built, and `compare` looks for that text in the project later (#1496).

ROWS is what an audit says, one record and one edit each, from `stamp`
through the severity helper and the report's renderer, with LF and with CRLF
files, in both directions. The stack of a real run follows (tests/fixtures/stack-citations/accept-run.json,
the map Create Stack Skill 14.4.0 wrote over a small project). Last come
generated projects in eight languages, for what must hold whatever the edit.
An audit with nothing to compare gives no score but stops: that is run through
the steps' own rules, the emitter, and the pipeline's gate and journal.
"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import random
import re
import shlex
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SCRIPTS = REPO / "skills" / "bmod-skf" / "scripts"
AUDIT = REPO / "skills" / "skf-audit-skill"
FIXTURE = REPO / "tests" / "fixtures" / "stack-citations" / "accept-run.json"


def _load(path: Path):
    spec = importlib.util.spec_from_file_location("citations_" + path.stem.replace("-", "_"), path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


citations = _load(SCRIPTS / "skf-stack-citations.py")
classify = _load(SCRIPTS / "skf-severity-classify.py")
render = _load(AUDIT / "scripts" / "render-drift-tables.py")
context = _load(AUDIT / "scripts" / "build-result-context.py")
provenance_helper = _load(SCRIPTS / "skf-load-provenance.py")
gate, journal = (_load(REPO / "skills" / "skf-forger" / "scripts" / f"pipeline-{name}.py") for name in ("gate", "journal"))

HEADINGS = {"missing": "No Longer Named", "changed": "Lines That Read Differently (not graded)",
            "not_compared": "Not Compared (not graded)", "same": "Lines That Read The Same"}


def call(module, *args) -> tuple[int, str]:
    """A helper's exit code and what it printed."""
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = module.main([str(arg) for arg in args])
    return code, out.getvalue()


def write(root: Path, files: dict, end: str = "\n") -> None:
    """Write each file; None deletes it, bytes are written as they are."""
    for name, text in files.items():
        path = root / name
        if text is None:
            path.unlink()
            continue
        if path.is_dir():
            path.rmdir()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text if isinstance(text, bytes) else text.replace("\n", end).encode("utf-8"))


def record(name, file, line, library="lib") -> dict:
    return {"export_name": name, "source_library": library, "source_file": file, "source_line": line,
            "extraction_method": "source_reading"}


def stack(tmp_path: Path, files: dict, entries: list, end: str = "\n", stamped: bool = True) -> Path:
    """A project and the map of the stack built from it, `stamp` included."""
    write(tmp_path / "proj", files, end)
    path = tmp_path / "provenance-map.json"
    path.write_text(json.dumps({"provenance_version": "2.0", "skill_name": "s", "skill_type": "stack",
                                "generated_at": "2026-12-14T15:04:00Z", "entries": entries}), encoding="utf-8")
    if stamped:
        code, out = call(citations, "stamp", path, "--project-root", tmp_path / "proj")
        assert code == 0, out
    return path


def audit(tmp_path: Path) -> dict:
    """Steps 1d and 5 and the report's tables, each helper by its `main`. The score is None when nothing was compared:
    step 1d stops the run there, and step 5's helper refuses the file too."""
    saved, findings, severity = (tmp_path / name for name in ("stack-citations.json", "findings.json", "severity.json"))
    code, out = call(citations, "compare", tmp_path / "provenance-map.json", "--project-root", tmp_path / "proj", "-o", saved)
    assert code == 0, out
    result = json.loads(saved.read_text(encoding="utf-8"))
    printed = json.loads(out)  # the line step 1d reads
    for key in ("compared", "not_compared", "warning", "stats", "beside_score"):
        assert printed[key] == result[key], key
    left, total = result["stats"]["not_compared"], result["stats"]["total"]
    assert result["compared"] == total - left and bool(result["not_compared"]) == bool(left)
    assert result["warning"] == (f"citations_not_compared: {left} of {total}" if left else None)
    code, tables = call(render, "citations", saved)
    assert code == 0, tables
    code, out = call(classify, "--citations", saved, "-o", findings)
    if not result["compared"]:
        assert code == 1 and "no cited line could be compared" in json.loads(out)["error"] and not findings.exists()
        return {**result, "score": None, "findings": [], "tables": tables}
    assert code == 0, out
    code, out = call(classify, findings, "-o", severity)
    assert code == 0, out
    graded = json.loads(severity.read_text(encoding="utf-8"))
    return {**result, "score": graded["drift_score"], "findings": graded["findings"], "tables": tables}


def in_tables(tables: str) -> dict[str, int]:
    """How many rows each status's table shows."""
    shown = dict.fromkeys(HEADINGS, 0)
    for status, heading in HEADINGS.items():
        part = tables.split(f"### {heading} (")
        if len(part) == 2:
            rows = [line for line in part[1].split("\n### ")[0].splitlines() if line.startswith("|")][2:]
            shown[status] = len(rows)
            assert part[1].startswith(f"{len(rows)})")
    return shown


JS = "import kleur from 'kleur';\n\nexport function log(x) {\n  console.log(kleur.cyan(x));\n}\n"
WRAP = "import axios from 'axios';\n\nexport function get(url) {\n  return axios.get(url);\n}\n"
PY = "import yaml\n\n\ndef load(text):\n    return yaml.safe_load(text)\n"
TWIN = "class A:\n    def run(self):\n        return 1\n\n\nclass B:\n    def run(self):\n        return 2\n"
DOC = "/*\nexport function parse(a) {\n*/\nexport function parse(a) {\n  return a;\n}\n"
COMMENTED = JS.replace("  console.log(kleur.cyan(x));", "  console.log(x); // was cyan")
DEFINED = {  # language: (file, its text, the exported name, its line, the text without the export)
    "js": ("lib/a.js", "export const a = 1;\nexport function parse(x) {\n  return x;\n}\n", "parse", 2, "export const a = 1;\n"),
    "python": ("lib/a.py", "A = 1\n\n\ndef parse(x):\n    return x\n", "parse", 4, "A = 1\n"),
    "go": ("lib/a.go", "package a\n\nfunc Parse(x int) int {\n\treturn x\n}\n", "Parse", 3, "package a\n"),
    "rust": ("src/lib.rs", "mod b;\n\npub fn parse(x: i32) -> i32 {\n    x\n}\n", "parse", 3, "mod b;\n"),
    "java": ("src/A.java", "package a;\n\npublic class Parser {\n}\n", "Parser", 3, "package a;\n"),
    "ruby": ("lib/a.rb", "class A\n  def empty?\n  end\nend\n", "A#empty?", 2, "class A\n  def empty\n  end\nend\n"),
}

# id: (the project, the record's name, file and line, the edit, its status, what `today` says)
ROWS = {
    # Nothing that matters changed: no finding, whatever the record is.
    "a use, untouched": ({"a.js": JS}, "kleur.cyan", "a.js", 4, {}, "same", "line 4 reads the same"),
    "a use, moved": ({"a.js": JS}, "kleur.cyan", "a.js", 4, {"a.js": "// note\n\n" + JS}, "same", "line 6 reads the same"),
    "a use, indented": ({"a.js": JS}, "kleur.cyan", "a.js", 4, {"a.js": JS.replace("  console", "\t   console")}, "same",
                        "line 4 reads the same"),
    "a bare name, moved": ({"a.py": PY}, "safe_load", "a.py", 5, {"a.py": "# note\n" + PY}, "same", "line 6 reads the same"),
    "a chained call": ({"a.js": "import k from 'k';\nk.red().bold('x');\n"}, "k.bold", "a.js", 2, {}, "same",
                       "line 2 reads the same"),
    "a wrapper": ({"a.js": WRAP}, "get", "a.js", 3, {}, "same", "line 3 reads the same"),
    "an import line": ({"a.js": JS}, "kleur", "a.js", 1, {}, "same", "line 1 reads the same"),
    "an import over lines": ({"a.ts": "import {\n  dim,\n  red,\n} from 'kleur';\n"}, "red", "a.ts", 1, {}, "same",
                             "line 3 reads the same"),
    "a decorator": ({"a.py": "@app.route('/')\ndef home():\n    pass\n"}, "home", "a.py", 1, {}, "same", "line 2 reads the same"),
    "an export default": ({"a.js": "export default class {\n}\n"}, "default", "a.js", 1, {}, "same", "line 1 reads the same"),
    "a label": ({"a.js": JS}, "color helpers (kleur)", "a.js", 4, {}, "same", "line 4 reads the same"),
    # The file never spells the name: nothing to compare, and no false finding.
    "a Vue component": ({"MyButton.vue": "<template>\n  <button/>\n</template>\n"}, "MyButton", "MyButton.vue", 1, {},
                        "not_compared", "the file does not name it"),
    "a barrel": ({"index.js": "export * from './a.js';\n"}, "parse", "index.js", 1, {}, "not_compared", "the file does not name it"),
    "a defined method": ({"a.rb": "%w[a b].each { |n| define_method(\"get_#{n}\") {} }\n"}, "get_a", "a.rb", 1, {},
                         "not_compared", "the file does not name it"),
    "an inherited member": ({"a.js": "export class Client extends Base {}\n"}, "Client.send", "a.js", 1, {},
                            "not_compared", "the file does not name it"),
    "a file that was not there": ({"a.js": JS}, "kleur.cyan", "b.js", 1, {"b.js": JS}, "not_compared", "line 4 names it"),
    "a binary file": ({"a.js": b"kleur.cyan\0"}, "kleur.cyan", "a.js", 1, {"a.js": b"cyan\0\0"}, "not_compared", "the file is no text"),
    "a file that is binary now": ({"a.js": JS}, "kleur.cyan", "a.js", 4, {"a.js": b"cyan\0"}, "not_compared", "the file is no text"),
    "a file in UTF-16 now": ({"a.js": JS}, "kleur.cyan", "a.js", 4, {"a.js": JS.encode("utf-16")}, "not_compared",
                             "the file is no text"),
    "a path out of the project": ({"a.js": JS}, "kleur.cyan", "../proj2/a.js", 4, {}, "not_compared", None),
    "an absolute path": ({"a.js": JS}, "kleur.cyan", "/etc/hosts", 1, {}, "not_compared", None),
    "no file": ({"a.js": JS}, "kleur.cyan", None, 4, {}, "not_compared", None),
    # The name is gone, or the file: the one finding.
    **{f"an export removed, {lang}": ({file: text}, name, file, line, {file: left}, "missing", "the file does not name it")
       for lang, (file, text, name, line, left) in DEFINED.items()},
    **{f"its file gone, {lang}": ({file: text}, name, file, line, {file: None}, "missing", "there is no file at this path")
       for lang, (file, text, name, line, _left) in DEFINED.items()},
    "the call is gone, the import stays": ({"a.js": JS}, "kleur.cyan", "a.js", 4, {"a.js": JS.replace("kleur.cyan(x)", "x")},
                                           "missing", "the file does not name it"),
    "a member cited at its import, its call gone": (
        {"a.js": JS}, "kleur.cyan", "a.js", 1, {"a.js": JS.replace("kleur.cyan(x)", "x")}, "missing", "the file does not name it"),
    "an export default, its file gone": ({"a.js": "export default 1;\n"}, "default", "a.js", 1, {"a.js": None}, "missing",
                                         "there is no file at this path"),
    "a folder in its place": ({"a.js": JS}, "kleur.cyan", "a.js", 4, {"a.js": None, "a.js/b.js": JS}, "missing",
                              "there is no file at this path"),
    "a file in place of its folder": ({"src/a.js": JS}, "kleur.cyan", "src/a.js", 4, {"src/a.js": None, "src": JS}, "missing",
                                      "there is no file at this path"),
    # The one result that can rise (it was CLEAN, or LOW): the export is still there, but no text names it any more.
    "an inherited member, its only call gone": (
        {"a.js": "class Client extends Base {}\nclient.send(1);\n"}, "Client.send", "a.js", 1,
        {"a.js": "class Client extends Base {}\n"}, "missing", "the file does not name it"),
    "a Vue component a comment named": (
        {"MyButton.vue": "<!-- MyButton -->\n<template/>\n"}, "MyButton", "MyButton.vue", 2,
        {"MyButton.vue": "<template/>\n"}, "missing", "the file does not name it"),
    # The text is gone, the name is not: listed, never graded.
    "only a comment names it": ({"a.js": JS}, "kleur.cyan", "a.js", 4, {"a.js": COMMENTED}, "changed", "line 4 names it"),
    "a wrapper gone, its call stays": ({"a.js": WRAP}, "get", "a.js", 3, {"a.js": "import axios from 'axios';\naxios.get(1);\n"
                                                                                 "axios.get(2);\n"}, "changed", "lines 2, 3 name it"),
    "a changed signature": ({"a.py": PY}, "load", "a.py", 4, {"a.py": PY.replace("(text)", "(text, *more)")}, "changed",
                            "line 4 names it"),
    "an export default, edited": ({"a.js": "export default 1;\n"}, "default", "a.js", 1, {"a.js": "export default 2;\n"},
                                  "changed", "the file is there"),
    # Another line reads as the cited one did: the record reads the same, and the file is counted.
    "a twin line": ({"a.py": TWIN}, "A.run", "a.py", 2, {"a.py": TWIN.replace("    def run(self):\n        return 1", "    pass")},
                    "same", "line 6 reads the same"),
    "the nearest of two twins": ({"a.py": TWIN}, "B.run", "a.py", 7, {"a.py": "\n" + TWIN}, "same", "line 8 reads the same"),
    "a copy in a comment": ({"a.js": DOC}, "parse", "a.js", 4, {"a.js": "/*\nexport function parse(a) {\n*/\n"}, "same",
                            "line 2 reads the same"),
    "an import whose calls are gone": ({"a.js": JS}, "kleur", "a.js", 1, {"a.js": "import kleur from 'kleur';\n"}, "same",
                                       "line 1 reads the same"),
}


@pytest.mark.parametrize("ends", [("\n", "\n"), ("\n", "\r\n"), ("\r\n", "\n")], ids=["lf", "lf-crlf", "crlf-lf"])
@pytest.mark.parametrize("row", ROWS)
def test_what_an_audit_says(tmp_path, row, ends):
    files, name, file, line, edit, status, today = ROWS[row]
    stack(tmp_path, files, [record(name, file, line)], ends[0])
    write(tmp_path / "proj", {**files, **edit}, ends[1])
    result = audit(tmp_path)
    (got,) = result["records"]
    assert (got["status"], got["today"]) == (status, today), got
    assert result["score"] == {"missing": "SIGNIFICANT", "not_compared": None}.get(status, "CLEAN")
    assert [(f["type"], f["category"], f["severity"]) for f in result["findings"]] == (
        [("changed", "citation", "MEDIUM")] if status == "missing" else [])
    assert in_tables(result["tables"]) == {**dict.fromkeys(HEADINGS, 0), status: 1}
    unseen = status == "not_compared" and today in ("the file does not name it", "there is no file at this path")
    assert result["stats"]["not_found_today"] == unseen
    if status == "not_compared":
        assert got["why"] == ("there is no text to compare with today" if row.endswith(" now") else
                              "when the stack was built, its file could not be read or had no line that names it" if today else
                              "the path leads out of the project" if file else "the record names no file")
        assert result["not_compared"] == [f"{file or name}: {got['why']}"]
    # An edit of the cited file is counted, whatever the record's own status is.
    touched = file in edit and file in files
    assert result["files_changed"] == ([file] if touched else [])
    assert ("1 of 1 cited files has changed since the build" in result["beside_score"]) == touched
    assert bool(result["beside_score"]) == (touched or status in ("changed", "not_compared"))


def test_the_stack_of_a_real_run(tmp_path):
    """Main called this stack CRITICAL with nothing changed: 10 exports removed and 6 added."""
    run = json.loads(FIXTURE.read_text(encoding="utf-8"))
    stack(tmp_path, run["files"], run["provenance"]["entries"])
    result = audit(tmp_path)
    assert (result["score"], result["stats"]["same"], result["beside_score"]) == ("CLEAN", 10, "")
    write(tmp_path / "proj", {"src/log.js": run["files"]["src/log.js"].replace("kleur.cyan(", "kleur.blue(")
                              .replace("ms(elapsedMs, { long: true })", "ms(elapsedMs)")})
    result = audit(tmp_path)
    assert [f["name"] for f in result["findings"]] == ["kleur.cyan"]
    assert result["findings"][0]["detail"] == ("its file named it when the stack was built; today the file does not name it")
    assert result["beside_score"] == ("1 of 10 cited lines reads differently, 1 of "
                                      f"{result['stats']['files_compared']} cited files has changed since the build")
    assert "**Cited files changed since the build:** 1 of " in result["tables"] and "`src/log.js`." in result["tables"]


def test_the_text_beside_the_score_counts_what_the_score_leaves_out(tmp_path):
    files = {"a.js": JS, "b.js": WRAP, "c.js": JS}
    stack(tmp_path, files, [record("kleur.blue", "a.js", 9), record("kleur.cyan", "a.js", 4), record("get", "b.js", 3),
                            record("kleur.cyan", "c.js", 4), record("absent", "c.js", 1), record("blue", "gone.js", 1)])
    write(tmp_path / "proj", {"a.js": COMMENTED + "blue\n", "b.js": WRAP.replace("get(url)", "get(url, more)")})
    result = audit(tmp_path)
    assert result["beside_score"] == ("2 of 6 cited lines read differently, 3 of 6 cited lines not compared (2 not found today), "
                                      "2 of 3 cited files have changed since the build")
    assert result["stats"] == {"total": 6, "missing": 0, "changed": 2, "not_compared": 3, "same": 1, "not_found_today": 2,
                               "files_compared": 3, "files_changed": 2}
    skipped = result["tables"].split("### Not Compared (not graded) (3)")[1].split("###")[0]
    assert max(map(skipped.index, ("absent", "gone.js"))) < skipped.index("kleur.blue"), "not found today come first"
    assert "| Export | Cited At | Why | Today |" in skipped


def test_the_result_json_holds_the_counts_for_these_stacks_only(tmp_path):
    stack(tmp_path, {"a.js": JS}, [record("kleur.cyan", "a.js", 4)])
    write(tmp_path / "proj", {"a.js": COMMENTED})
    stats = audit(tmp_path)["stats"]
    report = tmp_path / "drift-report.md"
    report.write_text("---\nskill_name: s\nupstream_moved: null\n---\n", encoding="utf-8")
    payload = context.build(str(report), str(tmp_path / "severity.json"))
    assert payload["result_contract"]["summary"]["citations"] == stats and payload["next_workflow"] is None
    (tmp_path / "stack-citations.json").unlink()
    assert "citations" not in context.build(str(report), str(tmp_path / "severity.json"))["result_contract"]["summary"]


def test_the_map_holds_hashes_and_never_the_text(tmp_path):
    secret = "client = connect('sk-live-0123456789')\n"
    path = stack(tmp_path, {"é/a.py": secret, "b.py": JS}, [
        {**record("connect", ".\\é\\a.py", 1), "return_type": "größer"}, record("connect", "b.py", 1), record("x", "../x.py", 1)])
    text = path.read_text(encoding="utf-8")
    assert "sk-live" not in text and "größer" in text
    written = json.loads(text)
    assert [entry["source_line_hash"] is None for entry in written["entries"]] == [False, True, True]
    assert sorted(written["cited_files"]) == ["b.py", "é/a.py"] and None not in written["cited_files"].values()
    call(citations, "stamp", path, "--project-root", tmp_path / "proj")
    assert path.read_text(encoding="utf-8") == text, "a second run changes the map"


@pytest.mark.parametrize("change", [
    {"source_line_hash": 7}, {"source_line_hash": "sha256:"}, {"source_line_hash": ...}, {"cited_files": ...}, {"cited_files": {}},
    {"cited_files": []}, {"cited_files": {"a.js": "x"}}], ids=str)
def test_a_record_whose_hashes_cannot_be_read_is_not_compared(tmp_path, change):
    path = stack(tmp_path, {"a.js": JS}, [record("kleur.cyan", "a.js", 4), record("kleur", "a.js", 1)])
    provenance = json.loads(path.read_text(encoding="utf-8"))
    ((key, value),) = change.items()
    target = provenance if key == "cited_files" else provenance["entries"][0]
    if value is ...:
        del target[key]
    else:
        target[key] = value
    path.write_text(json.dumps(provenance), encoding="utf-8")
    write(tmp_path / "proj", {"a.js": None})
    result = audit(tmp_path)
    assert result["records"][0]["why"] == "the stack does not hold its text"
    assert result["beside_score"] and result["stats"]["missing"] == (key == "source_line_hash")


@pytest.mark.parametrize("entries", [[], None, "x", ["x", None]], ids=str)
def test_a_stack_that_cites_no_line_gets_no_score(tmp_path, entries):
    stack(tmp_path, {}, entries)
    result = audit(tmp_path)
    assert (result["score"], result["compared"], result["not_compared"]) == (None, 0, [])


@pytest.mark.skipif(sys.platform == "win32" or not hasattr(os, "geteuid") or os.geteuid() == 0, reason="POSIX modes, no root")
@pytest.mark.parametrize("kind", ["pipe", "file", "folder"])
def test_a_file_that_cannot_be_read_is_never_called_gone(tmp_path, kind):
    stack(tmp_path, {"src/a.js": JS}, [record("kleur.cyan", "src/a.js", 4)])
    file = tmp_path / "proj" / "src" / "a.js"
    if kind == "pipe":
        file.unlink()
        os.mkfifo(file)
    locked = file if kind == "file" else file.parent
    if kind != "pipe":
        locked.chmod(0)
    try:
        (got,), stats = (result := audit(tmp_path))["records"], result["stats"]
    finally:
        locked.chmod(0o755)
    if kind == "pipe":  # no file any more, and reading it would hang
        assert (got["status"], got["today"]) == ("missing", "there is no file at this path")
    else:
        assert (got["status"], got["today"], stats["files_compared"]) == ("not_compared", "the file cannot be read", 0)


@pytest.mark.parametrize("file", ["a\nb.js", "a\0b.js", "\ud800.js", "x" * 5000 + ".js"], ids=["newline", "nul", "surrogate", "long"])
def test_a_path_no_file_can_have_stops_nothing(tmp_path, file):
    stack(tmp_path, {"a.js": JS}, [record("kleur.cyan", file, 1)])
    for command in (["stamp"], ["compare", "-o", tmp_path / "out.json"]):
        code, out = call(citations, *command, tmp_path / "provenance-map.json", "--project-root", tmp_path / "proj")
        assert code == 0, out
    (got,) = json.loads((tmp_path / "out.json").read_text(encoding="utf-8"))["records"]
    assert got["status"] == "not_compared"


@pytest.mark.parametrize("before, after", [(b"x = '\xe9'\n", b"x = '\xe8'\n"), (b"x = 1\n", b"x = 1\n\n"), (b"x\r\ny", b"x\n\ny")],
                         ids=["latin-1", "a last empty line", "an empty line"])
def test_any_edit_of_a_cited_file_is_counted(tmp_path, before, after):
    stack(tmp_path, {"a.py": before}, [record("x", "a.py", 1)])
    write(tmp_path / "proj", {"a.py": after})
    assert audit(tmp_path)["files_changed"] == ["a.py"]


@pytest.mark.parametrize("after", [b"\xef\xbb\xbfx = 1\ny = 2\n", b"x = 1\r\ny = 2\r\n", b"x = 1\ry = 2\r"], ids=["bom", "crlf", "cr"])
def test_a_byte_order_mark_and_line_endings_are_no_edit(tmp_path, after):
    stack(tmp_path, {"a.py": b"x = 1\ny = 2\n"}, [record("y", "a.py", 2)])
    write(tmp_path / "proj", {"a.py": after})
    result = audit(tmp_path)
    assert (result["stats"]["same"], result["beside_score"]) == (1, "")


@pytest.mark.parametrize("name, text, named", [
    ("kleur.dim", "x.dim(1)", True), ("kleur.dim", "kleur.dimmer(1)", False), ("kleur.dim", "$dim", False),
    ("Foo::bar", "bar()", True), ("A#empty?", "a.empty? && b", True), ("A#empty?", "a.empty", False), ("$get", "$get()", True),
    ("my-button", "<my-button/>", True), ("my-button", "<my button/>", False), ("@scope/pkg", "from '@scope/pkg'", True),
    ("@Component", "import { Component }", True),
    ("größe", "größe = 1", True), ("größe", "größen = 1", False), ("a.b", "A.B", False)])
def test_a_file_names_an_export_by_the_last_part_as_a_whole_word(tmp_path, name, text, named):
    write(tmp_path, {"a.x": "first\n" + text + "\n"})
    assert citations.File(tmp_path / "a.x").naming(citations.parts_of(name)) == ([2] if named else [])


@pytest.mark.parametrize("name", ["default", "lib.default", "color helpers", "get(url)", "v1.2", "", None, 7])
def test_a_label_names_nothing(name):
    assert citations.parts_of(name) == []


def test_the_nearest_line_stands_for_a_cited_line_that_names_nothing(tmp_path):
    """Create Stack Skill's own check can leave a record on a line beside the one that names its export."""
    text = "dim(1);\n\n\n\nkleur;\n\ndim(2);\n"
    write(tmp_path, {"a.js": text})
    file = citations.File(tmp_path / "a.js")
    assert [file.cited(line, ["kleur", "dim"]) for line in (1, 3, 5, 6, 99, None)] == [
        "dim(1);", "dim(1);", "kleur;", "dim(2);", "dim(2);", "dim(1);"]
    assert file.cited(5, []) == "kleur;" and file.cited(99, []) == "" and file.cited(1, ["blue"]) == ""


def test_many_lines_that_name_it_are_cut(tmp_path):
    stack(tmp_path, {"a.js": "dim(0);\n"}, [record("dim", "a.js", 1)])
    write(tmp_path / "proj", {"a.js": "dim(1);\n" * 12})
    assert audit(tmp_path)["records"][0]["today"] == "lines 1, 2, 3, 4, 5, 6, 7, 8, 9, 10 and 2 more name it"


@pytest.mark.parametrize("command", ["stamp", "compare"])
def test_an_input_or_output_that_fails_is_exit_1(tmp_path, command, monkeypatch):
    path, out = tmp_path / "map.json", tmp_path / "out.json"
    tail = ["--project-root", tmp_path, *(["-o", out] if command == "compare" else [])]
    for text, said in ((None, "cannot be read"), ("{", "cannot be read"), ("[]", "is not a JSON object")):
        if text is not None:
            path.write_text(text, encoding="utf-8")
        code, printed = call(citations, command, path, *tail)
        assert code == 1 and said in json.loads(printed)["error"]
        assert not out.exists()
    path.write_text("{}", encoding="utf-8")
    if command == "stamp":
        monkeypatch.setattr(citations, "__file__", str(tmp_path / "skf-stack-citations.py"))  # no atomic writer beside it
    else:
        out.mkdir()
    code, printed = call(citations, command, path, *tail)
    assert code == 1 and json.loads(printed)["error"].startswith("Cannot write output: ")
    assert path.read_text(encoding="utf-8") == "{}"


def test_the_step_runs_as_written(tmp_path):
    """Step 1d's commands and step 5's, their placeholders filled, on the stack step 7 of Create Stack Skill stamped."""
    stack(tmp_path, {"a.js": JS}, [record("kleur.cyan", "a.js", 4)])
    values = {"{provenanceMap}": tmp_path / "provenance-map.json", "{project-root}": tmp_path / "proj", "{auditDataFolder}": tmp_path}
    steps = [(AUDIT / "references" / name).read_text(encoding="utf-8") for name in ("stack-citations.md", "severity-classify.md")]
    ran = []
    for helper, module, text in (("stackCitationsHelper", citations, steps[0]), ("severityClassifyHelper", classify, steps[1]),
                                 ("renderDriftTablesScript", render, steps[0])):
        (line,) = [line for line in text.splitlines() if line.startswith(f"uv run {{{helper}}} ") and "citations" in line]
        argv = shlex.split(line)[3:]
        for placeholder, value in values.items():
            argv = [arg.replace(placeholder, value.as_posix()) for arg in argv]
        code, out = call(module, *argv)
        assert code == 0 and "{" not in "".join(argv), out
        ran.append(argv[0])
    assert ran == ["compare", "--citations", "citations"]
    for halt in ('`halt_reason: "helper-missing"`, phase `stack-citations:compare`', '`halt_reason: "write-failed"`, phase '
                 '`stack-citations:save`', '`halt_reason: "provenance-invalid"`, phase `stack-citations:compare`'):
        assert halt in steps[0], halt


def test_the_steps_route_these_stacks_and_say_what_was_not_compared():
    init, report, skill = ((AUDIT / name).read_text(encoding="utf-8")
                           for name in ("references/init.md", "references/report.md", "SKILL.md"))
    assert "codeStackStepFile: 'stack-citations.md'" in init and "or `{codeStackStepFile}` when `{code_mode_stack}` is true" in init
    assert "| 1d | Stack Citations (code-mode stacks only) | references/stack-citations.md | Yes |" in skill
    assert "its `beside_score` is not empty, write that text after the score, as it stands" in report
    assert "with the text §1 wrote after it" in report, "the closing message gives the score alone"
    assert "**No cited export went missing**, among the lines that could be compared." in report


# --------------------------------------------------------------------------
# Nothing compared is never CLEAN: the run stops, and so does a pipeline
# --------------------------------------------------------------------------

STEP_1, STEP_1D = (AUDIT / "references" / name for name in ("init.md", "stack-citations.md"))
EMITTER = SCRIPTS / "skf-emit-result-envelope.py"
HALT = re.compile(r'HALT with \*\*exit (\d)\*\*, `halt_reason: "([a-z-]+)"`, phase `([a-z:-]+)`, `"path": "\{provenanceMap\}"`')


def emitter(run: Path, *args, payload: dict | None = None) -> str:
    """What the shared emitter printed: the envelope line of a run or a halt."""
    done = subprocess.run([sys.executable, str(EMITTER), *map(str, args), "--run-dir", str(run)], capture_output=True, text=True,
                          encoding="utf-8", input=json.dumps(payload) if payload is not None else None, check=False)
    assert done.returncode == 0, done.stdout + done.stderr
    return next((row for row in (done.stdout + done.stderr).splitlines() if row.startswith("SKF_AUDIT_RESULT_JSON: ")), "")


def piped(tmp_path: Path, line: str) -> dict:
    """What a `maintain` pipeline does with the envelope line: the gate's answer, which its journal must share."""
    decision, runs = gate.gate("AS", line, next_code="US"), tmp_path / "runs"
    started = {}
    for stdin, args in (("maintain s\n", ["start", "--run-root", runs]), (line, ["step", "--code", "AS", "--envelope"])):
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(sys, "stdin", io.StringIO(stdin))
            code, out = call(journal, *args, *(["--journal", started["journal"]] if started else []))
        assert code == 0, out
        started = started or json.loads(out)
    step = json.loads(out)
    assert step["gate"] == decision
    return {**decision, "recorded": step["recorded"], "skipped": [skipped["code"] for skipped in step.get("skipped") or []]}


def halted(tmp_path: Path, rule: str, message: str) -> dict:
    """The pipeline's answer to the halt a step's rule words, through the emitter."""
    ((code, reason, phase),) = HALT.findall(rule)
    run = tmp_path / "run"
    run.mkdir()
    line = emitter(run, "emit-halt", "--workflow", "skf-audit-skill", "--target", "stderr", payload={
        "phase": phase, "reason": message, "halt_reason": reason, "skill_name": "s", "path": str(tmp_path / "provenance-map.json")})
    envelope = json.loads(line.partition(": ")[2])
    assert (envelope["status"], envelope["exit_code"], envelope["drift_score"], code) == ("error", 3, None, "3")
    answer = piped(tmp_path, line)
    assert (answer["decision"], answer["reason"], answer["skip"], answer["skipped"]) == ("halt", reason, None, [])
    assert (answer["recorded"]["status"], answer["recorded"]["reason"]) == ("halted", reason)
    return {"reason": reason, "phase": phase}


def baseline_of(tmp_path: Path) -> dict:
    """Step 1 section 3's helper call, on a stack compiled at Deep tier years before."""
    metadata = tmp_path / "metadata.json"
    metadata.write_text(json.dumps({"name": "s", "forge_tier": "Deep"}), encoding="utf-8")
    code, out = call(provenance_helper, "baseline", "--metadata", metadata, "--provenance-map", tmp_path / "provenance-map.json",
                     "--current-tier", "Quick", "--project-root", tmp_path, "--now", "2030-01-01T00:00:00Z")
    assert code == 0, out
    return json.loads(out)


@pytest.mark.parametrize("entries, stamped, reason", [
    ([record("kleur.cyan", "a.js", 4)], False, "no-line-hashes"),
    ([record("kleur.cyan", "a.js", 4)], True, None),
    ([record("absent", None, None)], True, None),
    ([], False, "no-cited-lines"), ([], True, "no-cited-lines"), (None, True, "no-cited-lines"), (["x"], False, "no-cited-lines"),
], ids=["built-before", "stamped", "stamped-with-null", "empty", "empty-stamped", "null", "no-record"])
def test_a_stack_with_no_baseline_stops_in_step_1(tmp_path, entries, stamped, reason):
    """It stops in section 3, before section 7 asks about the tier or the map's age, and a pipeline halts with it."""
    stack(tmp_path, {"a.js": JS}, entries, stamped=stamped)
    assert baseline_of(tmp_path)["no_baseline"] == reason
    if reason:
        section = STEP_1.read_text(encoding="utf-8").split("### 3. Load Skill Artifacts")[1].split("### 4.")[0]
        (rule,) = section.split("**`no-line-hashes`**")[1:]
        assert "**`no-cited-lines`**" in rule and "in either mode" in rule and "`[SS] Create Stack Skill`" in rule
        assert halted(tmp_path, rule, "nothing to audit against") == {"reason": "no-baseline", "phase": "init:baseline"}


@pytest.mark.parametrize("change", [{"entries": [{"source_line_hash": None}]}, {"cited_files": {}, "entries": [{}]}], ids=str)
def test_either_field_shows_that_the_hashes_were_recorded(change):
    assert provenance_helper._stack_no_baseline(change) is None


@pytest.mark.parametrize("change", [{"provenance_version": "1"}, {"constituents": []}, {"skill_type": "single"}], ids=str)
def test_no_other_skill_is_stopped_for_hashes_it_never_records(tmp_path, change):
    path = stack(tmp_path, {"a.js": JS}, [record("kleur.cyan", "a.js", 4)], stamped=False)
    path.write_text(json.dumps({**json.loads(path.read_text(encoding="utf-8")), **change}), encoding="utf-8")
    assert baseline_of(tmp_path)["no_baseline"] is None


def step_1d_rules() -> list[str]:
    """Step 1d's two rules on a saved comparison: nothing compared, and something left out."""
    text = STEP_1D.read_text(encoding="utf-8").split("**Once the comparison is saved,**")[1].split("### 2.")[0]
    nothing, some = text.split("- **Otherwise,**")
    assert "- **`compared` is 0:**" in nothing and "when `warning` is not null, record it" in some
    return [nothing, some]


def test_a_stack_none_of_whose_lines_can_be_compared_stops_in_step_1d(tmp_path):
    stack(tmp_path, {"a.js": JS, "b.js": JS}, [record("kleur.cyan", "a.js", 4), record("kleur", "a.js", 1), record("absent", "b.js", 1)])
    write(tmp_path / "proj", {"a.js": b"\0"})
    result = audit(tmp_path)
    assert (result["compared"], result["score"]) == (0, None)
    assert result["not_compared"] == [
        "a.js: there is no text to compare with today",
        "b.js: when the stack was built, its file could not be read or had no line that names it"]
    assert halted(tmp_path, step_1d_rules()[0], "; ".join(result["not_compared"])) == {
        "reason": "source-unreadable", "phase": "stack-citations:compare"}


@pytest.mark.parametrize("left", [0, 1])
def test_a_score_that_leaves_lines_out_goes_on_with_a_warning(tmp_path, left):
    stack(tmp_path, {"a.js": JS}, [record("kleur.cyan", "a.js", 4), record("kleur", "a.js", 1), *[record("absent", "a.js", 1)] * left])
    result = audit(tmp_path)
    assert (result["score"], result["warning"]) == ("CLEAN", "citations_not_compared: 1 of 3" if left else None)
    run, report = tmp_path / "run", tmp_path / "drift-report.md"
    if left:
        (command,) = re.findall(r"`uv run \{emitEnvelopeHelper\} (record [^`]+)`", step_1d_rules()[1])
        assert shlex.split(command) == ["record", "--run-dir", "{run_dir}", "--warning", "{warning}"]
        emitter(run, "record", "--warning", result["warning"])
    run.mkdir(exist_ok=True)
    report.write_text("---\nskill_name: s\nupstream_moved: null\n---\n", encoding="utf-8")
    payload = context.build(str(report), str(tmp_path / "severity.json"))
    line = emitter(run, "emit", "--workflow", "skf-audit-skill", "--result-dir", tmp_path, payload=payload)
    assert json.loads(line.partition(": ")[2]).get("warnings") == ([result["warning"]] if left else None)
    answer = piped(tmp_path, line)
    assert (answer["decision"], answer["reason"], answer["skipped"]) == ("skip", "CLEAN", ["US"])


LANGUAGES = {  # extension: (an import, a call, a definition's lines, a comment mark)
    "js": ("import {{ {m} }} from 'lib';", "  {m}({n});", ("export function {d}(a) {{", "  return a + {n};", "}}"), "//"),
    "ts": ("import {{ {m} }} from 'lib';", "  {m}({n});", ("export function {d}(a: number): number {{", "  return {n};", "}}"), "//"),
    "py": ("from lib import {m}", "    {m}({n})", ("def {d}(a):", "    return a + {n}"), "#"),
    "rs": ("use lib::{m};", "    {m}({n});", ("pub fn {d}(a: i32) -> i32 {{", "    a + {n}", "}}"), "//"),
    "go": ('import "x/lib" // {m}', "\tlib.{m}({n})", ("func {d}(a int) int {{", "\treturn a + {n}", "}}"), "//"),
    "java": ("import lib.{m};", "    {m}.call({n});", ("public class {d} {{", "  int a = {n};", "}}"), "//"),
    "kt": ("import lib.{m}", "  {m}({n})", ("fun {d}(a: Int) = a", "// {n}"), "//"),
    "rb": ("require 'lib' # {m}", "  Lib.{m}({n})", ("def {d}(a)", "  a + {n}", "end"), "#"),
}
DEFINES = re.compile(r"^(?:export function|def|pub fn|func|public class|fun) (\w+)")
NAMES = "alpha beta gamma delta omega sigma kappa".split()


def generated(rng: random.Random) -> tuple[dict, list, dict]:
    """A project, the records of a stack built from it, and the project after an edit."""
    ext = rng.choice(list(LANGUAGES))
    brings, calls, defines, mark = LANGUAGES[ext]
    files, records = {}, []
    for k in range(rng.randint(1, 3)):
        lines, file, used = [], f"src/f{k}.{ext}", rng.sample(NAMES, rng.randint(1, 2))
        for name in used:
            lines.append(brings.format(m=name))
            records.append(record(rng.choice([name, name, "default", f"lib.{name}", "never"]), file, len(lines)))
        for name in rng.sample(NAMES, rng.randint(1, 3)):  # at times a name the file uses: a wrapper
            lines += ["", defines[0].format(d=name)]
            records += [record(name, file, len(lines), "@app/own")] * (rng.random() < .5)
            for use in used:
                if rng.random() < .6:
                    lines.append(calls.format(m=use, n=rng.randint(1, 99)))
                    records.append(record(f"lib.{use}", file, len(lines) - (rng.random() < .15)))
            lines += [line.format(d=name, n=rng.randint(1, 99)) for line in defines[1:]]
        files[file] = "\n".join(lines) + "\n"
    now, kind = dict(files), rng.choice(["none", "edit", "edit", "edit", "gone", "moved"])
    if kind in ("gone", "moved"):
        file = rng.choice(list(now))
        text, now[file] = now[file], None
        if kind == "moved":
            now[f"src/moved.{ext}"] = text
    for _ in range(rng.randint(1, 4) if kind == "edit" else 0):
        file, edit = rng.choice(list(now)), rng.randrange(5)
        lines = now[file].split("\n")
        at, old = rng.randrange(len(lines)), rng.choice(NAMES)
        if edit == 0:
            del lines[at]
        elif edit == 1:
            lines[at] = f"{mark} {lines[at]}"
        elif edit == 2:
            lines.insert(at, f"{mark} note")
        elif edit == 3:
            lines = [re.sub(rf"\b{old}\b", "other", line) if rng.random() < .7 else line for line in lines]
        else:
            lines[at] += f" {mark} x"
        now[file] = "\n".join(lines)
    return files, records, now


@pytest.mark.parametrize("block", range(10))
def test_what_holds_whatever_the_edit(tmp_path, block):
    rng = random.Random(1496 + block)
    for n in range(50):
        folder = tmp_path / str(n)
        folder.mkdir()
        files, records, now = generated(rng)
        stack(folder, files, records)
        write(folder / "proj", now)
        result = audit(folder)  # no helper stops, and none prints a traceback
        rows, where = result["records"], f"block {block}, project {n}"
        # Every record is in one row, and that row in one table.
        assert sorted((r["name"], r["file"], r["line"]) for r in rows) == sorted(
            (r["export_name"], r["source_file"], r["source_line"]) for r in records), where
        assert in_tables(result["tables"]) == {status: sum(r["status"] == status for r in rows) for status in HEADINGS}, where
        assert (result["score"] is None) == all(row["status"] == "not_compared" for row in rows), where
        # Each edited file is counted and named, and no other.
        edited = {file for file in files if now[file] != files[file]}
        assert set(result["files_changed"]) == edited & {r["source_file"] for r in records}, where
        if not edited:
            assert not result["findings"] and result["stats"]["changed"] == 0, where
            assert bool(result["beside_score"]) == (result["stats"]["not_compared"] > 0), where
        for row in rows:
            if row["file"] not in edited:
                assert row["status"] in ("same", "not_compared"), (where, row)
                continue
            defined = DEFINES.match(files[row["file"]].split("\n")[row["line"] - 1])
            left = (now[row["file"]] or "").split("\n")
            if defined and defined[1] == row["name"] and not any((d := DEFINES.match(x)) and d[1] == row["name"] for x in left):
                assert row["status"] != "not_compared", (where, "a removed definition is not mentioned", row)
