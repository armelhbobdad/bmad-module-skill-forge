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

HEADINGS = {"missing": "No Longer Named", "changed": "Citations That Read Differently (not graded)",
            "not_compared": "Not Compared (not graded)", "same": "Citations That Read The Same"}
NOT_NAMED, NOT_THERE = "the file does not name it", "there is no file at this path"
NO_NAME = "the file is there; its name cannot be looked for"
# Why a record is not compared.
NOTHING_NAMED, NOT_READ, NO_TEXT_CITED = (f"when the stack was built, {why}" for why in (
    "no line of its file named it", "its file could not be read", "it cited no line that holds text"))
NO_TEXT_NOW, NOT_INSTALLED = "there is no text to compare with today", "its file is gone, and it lay in a folder that package managers fill"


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
    (tmp_path / "proj").mkdir()
    write(tmp_path / "proj", files, end)
    path = tmp_path / "provenance-map.json"
    path.write_text(json.dumps({"provenance_version": "2.0", "skill_name": "s", "skill_type": "stack",
                                "generated_at": "2026-12-14T15:04:00Z", "entries": entries}), encoding="utf-8")
    if stamped:
        code, out = call(citations, "stamp", path, "--project-root", tmp_path / "proj")
        assert code == 0, out
        written = json.loads(path.read_text(encoding="utf-8"))
        hashes = [entry["source_line_hash"] for entry in written["entries"] or [] if isinstance(entry, dict)] \
            if isinstance(written["entries"], list) else []
        assert json.loads(out) == {"status": "ok", "entries": len(hashes), "recorded": sum(value is not None for value in hashes),
                                   "cited_files": len(written["cited_files"]), "library_versions": False}
    return path


@pytest.fixture(autouse=True)
def no_libraries(monkeypatch):
    """What a stack's libraries say is test_skf_library_versions.py's."""
    monkeypatch.setattr(citations, "library_versions", lambda *_args: (([], [], [], (0, 0)), None))


def audit(tmp_path: Path) -> dict:
    """Steps 1d and 5 and the report's tables, each helper by its `main`. The score is None when nothing was compared:
    step 1d stops the run there, and step 5's helper refuses the file too."""
    saved, findings, severity = (tmp_path / name for name in ("stack-citations.json", "findings.json", "severity.json"))
    code, out = call(citations, "compare", tmp_path / "provenance-map.json", "--project-root", tmp_path / "proj", "-o", saved)
    assert code == 0, out
    result = json.loads(saved.read_text(encoding="utf-8"))
    printed = json.loads(out)  # the line step 1d reads
    for key in ("compared", "not_compared", "warnings", "stats", "beside_score"):
        assert printed[key] == result[key], key
    left, total = result["stats"]["not_compared"], result["stats"]["total"]
    assert result["compared"] == total - left and bool(result["not_compared"]) == bool(left)
    assert [each for each in result["warnings"] if each.startswith("citations")] == (
        [f"citations_not_compared: {left} of {total}"] if left else [])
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


@pytest.mark.skipif(sys.platform != "linux", reason="needs a file name that is no UTF-8")
def test_a_path_that_is_no_utf_8_stops_no_table(tmp_path):
    file = os.fsdecode(b"src\xe9/u.js")
    stack(tmp_path, {file: JS}, [record("kleur.cyan", file, 4)])
    write(tmp_path / "proj", {file: COMMENTED.replace("cyan", "red")})
    result = audit(tmp_path)
    assert (result["score"], result["files_changed"]) == ("SIGNIFICANT", ["src\\udce9/u.js"]) and "udce9/u.js" in result["tables"]
    (tmp_path / "stack-citations.json").read_text(encoding="utf-8").encode("utf-8")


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

OWN = "export function foo(a) {\n  return a;\n}\nexport const bar = foo(1);\n"  # a definition of the project's own, and its use
MACRO = "macro_rules! v {\n    () => {};\n}\nfn main() {\n    v!();\n}\n"
VENV = ".venv/lib/python3.12/site-packages/yaml/__init__.py"

# id: (the project, the record's name, file and line, the edit, its status, what `today` says, why it is not compared)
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
                        "not_compared", NOT_NAMED, NOTHING_NAMED),
    "a barrel": ({"index.js": "export * from './a.js';\n"}, "parse", "index.js", 1, {}, "not_compared", NOT_NAMED, NOTHING_NAMED),
    "a defined method": ({"a.rb": "%w[a b].each { |n| define_method(\"get_#{n}\") {} }\n"}, "get_a", "a.rb", 1, {},
                         "not_compared", NOT_NAMED, NOTHING_NAMED),
    "an inherited member": ({"a.js": "export class Client extends Base {}\n"}, "Client.send", "a.js", 1, {},
                            "not_compared", NOT_NAMED, NOTHING_NAMED),
    "a file that was not there": ({"a.js": JS}, "kleur.cyan", "b.js", 1, {"b.js": JS}, "not_compared", "line 4 names it", NOT_READ),
    "a binary file": ({"a.js": b"kleur.cyan\0"}, "kleur.cyan", "a.js", 1, {"a.js": b"cyan\0\0"}, "not_compared", "the file is no text",
                      NOTHING_NAMED),
    "a file that is binary now": ({"a.js": JS}, "kleur.cyan", "a.js", 4, {"a.js": b"cyan\0"}, "not_compared", "the file is no text",
                                  NO_TEXT_NOW),
    "a file in UTF-16 now": ({"a.js": JS}, "kleur.cyan", "a.js", 4, {"a.js": JS.encode("utf-16")}, "not_compared",
                             "the file is no text", NO_TEXT_NOW),
    "a class name in PHP": ({"a.php": "$c = App\\User::class;\nclass Kernel {}\n"}, "App\\User::class", "a.php", 1,
                            {"a.php": "class Kernel {}\n"}, "changed", NO_NAME),
    "a definition that lost its return type": (
        {"a.ts": "export function parse(text: string): Config {\n}\n"}, "parse(text:string):Config", "a.ts", 1,
        {"a.ts": "export function parse(text: string) {\n}\n"}, "changed", "line 1 names it"),
    "a name right after an emoji": ({"a.js": "log('\u2764\ufe0fkleur');\n"}, "kleur", "a.js", 1, {}, "same", "line 1 reads the same"),
    "a path out of the project": ({"a.js": JS}, "kleur.cyan", "../proj2/a.js", 4, {}, "not_compared", None,
                                  "the path leads out of the project"),
    "an absolute path": ({"a.js": JS}, "kleur.cyan", "/etc/hosts", 1, {}, "not_compared", None, "the path leads out of the project"),
    "no file": ({"a.js": JS}, "kleur.cyan", None, 4, {}, "not_compared", None, "the record names no file"),
    **{f"an export default cited {where}": ({"a.js": "\nexport default 1;\n"}, "default", "a.js", line, {}, "not_compared", NO_NAME,
                                            NO_TEXT_CITED)
       for where, line in {"on no line": 0, "on a blank line": 1, "past the end": 9}.items()},
    # A folder package managers fill is not in a fresh clone, which says nothing about the project. `vendor` is committed.
    **{f"an installed copy that is gone, {file}": ({file: PY}, "yaml.load", file, 4, {file: None}, "not_compared",
                                                                 NOT_THERE, NOT_INSTALLED)
       for file in (".venv/src/yaml/a.py", VENV, "venv/lib/a.py", "env/Lib/site-packages/a.py", "usr/lib/python3/dist-packages/a.py",
                    "app/node_modules/kleur/index.js", "__pypackages__/3.12/lib/yaml/__init__.py", "bower_components/jquery/jquery.js")},
    "a vendored copy that is gone": ({"vendor/a.py": PY}, "yaml.load", "vendor/a.py", 4, {"vendor/a.py": None}, "missing", NOT_THERE),
    "a file named like such a folder": ({"src/venv": PY}, "yaml.load", "src/venv", 4, {"src/venv": None}, "missing", NOT_THERE),
    "an installed copy that lost the export": ({VENV: PY}, "yaml.load", VENV, 4, {VENV: "import yaml\n"}, "missing", NOT_NAMED),
    # The name is gone, or the file: the one finding.
    **{f"an export removed, {lang}": ({file: text}, name, file, line, {file: left}, "missing", NOT_NAMED)
       for lang, (file, text, name, line, left) in DEFINED.items()},
    **{f"its file gone, {lang}": ({file: text}, name, file, line, {file: None}, "missing", NOT_THERE)
       for lang, (file, text, name, line, _left) in DEFINED.items()},
    "the call is gone, the import stays": ({"a.js": JS}, "kleur.cyan", "a.js", 4, {"a.js": JS.replace("kleur.cyan(x)", "x")},
                                           "missing", NOT_NAMED),
    "a member cited at its import, its call gone": (
        {"a.js": JS}, "kleur.cyan", "a.js", 1, {"a.js": JS.replace("kleur.cyan(x)", "x")}, "missing", NOT_NAMED),
    "an export default, its file gone": ({"a.js": "export default 1;\n"}, "default", "a.js", 1, {"a.js": None}, "missing",
                                         NOT_THERE),
    "a folder in its place": ({"a.js": JS}, "kleur.cyan", "a.js", 4, {"a.js": None, "a.js/b.js": JS}, "missing",
                              NOT_THERE),
    "a file in place of its folder": ({"src/a.js": JS}, "kleur.cyan", "src/a.js", 4, {"src/a.js": None, "src": JS}, "missing",
                                      NOT_THERE),
    # The one result that can rise (it was CLEAN, or LOW): the export is still there, but no text names it any more.
    "an inherited member, its only call gone": (
        {"a.js": "class Client extends Base {}\nclient.send(1);\n"}, "Client.send", "a.js", 1,
        {"a.js": "class Client extends Base {}\n"}, "missing", NOT_NAMED),
    "a Vue component a comment named": (
        {"MyButton.vue": "<!-- MyButton -->\n<template/>\n"}, "MyButton", "MyButton.vue", 2,
        {"MyButton.vue": "<template/>\n"}, "missing", NOT_NAMED),
    # The text is gone, the name is not: listed, never graded.
    "only a comment names it": ({"a.js": JS}, "kleur.cyan", "a.js", 4, {"a.js": COMMENTED}, "changed", "line 4 names it"),
    "a wrapper gone, its call stays": ({"a.js": WRAP}, "get", "a.js", 3, {"a.js": "import axios from 'axios';\naxios.get(1);\n"
                                                                                 "axios.get(2);\n"}, "changed", "lines 2, 3 name it"),
    "a changed signature": ({"a.py": PY}, "load", "a.py", 4, {"a.py": PY.replace("(text)", "(text, *more)")}, "changed",
                            "line 4 names it"),
    "an export default, edited": ({"a.js": "export default 1;\n"}, "default", "a.js", 1, {"a.js": "export default 2;\n"},
                                  "changed", NO_NAME),
    "a label, its line gone": ({"a.js": JS}, "color helpers (kleur)", "a.js", 4, {"a.js": "x\n"}, "changed", NO_NAME),
    "the same text on several lines": ({"a.js": "cyan(x)\n" * 9}, "cyan", "a.js", 4, {"a.js": "cyan(x)\n1\n2\n3\ncyan(x)\n4\ncyan(x)\n"},
                                       "same", "line 5 reads the same"),
    "a name after a longer word that starts like it": ({"a.js": JS}, "kleur.cyan", "a.js", 4, {"a.js": "cyanide; cyan;\n"}, "changed",
                                                       "line 1 names it"),
    "a longer hyphenated name stays": (
        {"a.js": "import React from 'react';\nimport { createRoot } from 'react-dom/client';\n"}, "react", "a.js", 1,
        {"a.js": "import { createRoot } from 'react-dom/client';\n"}, "changed", "line 1 names it"),
    # A definition that moved: graded only when its old file names it no more.
    "a definition moved": ({"a.js": OWN}, "foo", "a.js", 1, {"a.js": "export const bar = 1;\n", "b.js": OWN}, "missing", NOT_NAMED),
    "a definition moved, its old file calls it": (
        {"a.js": OWN}, "foo", "a.js", 1, {"a.js": "import { foo } from './b.js';\nexport const bar = foo(1);\n", "b.js": OWN},
        "changed", "lines 1, 2 name it"),
    "a definition moved, its old file re-exports it": (
        {"a.js": OWN}, "foo", "a.js", 1, {"a.js": "export { foo } from './b.js';\n", "b.js": OWN}, "changed", "line 1 names it"),
    # A Rust macro stands without its `!` where it is defined or imported; Ruby's `!` is part of the name.
    "a macro whose only call is gone": ({"a.rs": MACRO}, "v!", "a.rs", 1, {"a.rs": MACRO.replace("    v!();\n", "")}, "same",
                                        "line 1 reads the same"),
    "an imported macro, never called": ({"a.rs": "x;\npub(crate) use anyhow::bail;\n"}, "anyhow::bail!", "a.rs", 2, {}, "same",
                                        "line 2 reads the same"),
    "a macro that is gone": ({"a.rs": MACRO}, "v!", "a.rs", 1, {"a.rs": "fn v() {}\n// use v\n"}, "missing", NOT_NAMED),
    "a macro whose definition changed": ({"a.rs": MACRO}, "v!", "a.rs", 1, {"a.rs": "#[macro_export] macro_rules! v { () => { 1 } }\n"},
                                         "changed", "line 1 names it"),
    "a Ruby method with a mark": ({"a.rb": "def save!\nend\n"}, "User#save!", "a.rb", 1, {"a.rb": "def save\nend\nuse save\n"},
                                  "missing", NOT_NAMED),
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
    files, name, file, line, edit, status, today, why = (*ROWS[row], None)[:8]
    stack(tmp_path, files, [record(name, file, line)], ends[0])
    write(tmp_path / "proj", {**files, **edit}, ends[1])
    result = audit(tmp_path)
    (got,) = result["records"]
    assert (got["status"], got["today"]) == (status, today), got
    assert result["score"] == {"missing": "SIGNIFICANT", "not_compared": None}.get(status, "CLEAN")
    assert [(f["type"], f["category"], f["severity"]) for f in result["findings"]] == (
        [("changed", "citation", "MEDIUM")] if status == "missing" else [])
    assert in_tables(result["tables"]) == {**dict.fromkeys(HEADINGS, 0), status: 1}
    assert result["stats"]["not_found_today"] == (status == "not_compared" and today in (NOT_NAMED, NOT_THERE))
    if status == "not_compared":
        assert got["why"] == why
        assert result["not_compared"] == [f"{file or name}: {why}"]
    if status == "missing":
        assert got["why"] == ("its file named it when the stack was built" if citations.parts_of(name) else
                              "its file was there when the stack was built")
        # The finding step 5 grades names the library and the line, as the report's table does.
        (found,) = result["findings"]
        assert (found["name"], found["source_library"], found["file"], found["line"]) == (name, "lib", file, line)
    if file and line:
        assert f"| lib: `{name}` | `{file}:{line}` |" in result["tables"]
    # An edit of the cited file is counted, whatever the record's own status is; a copy not installed here is no edit.
    touched = file in edit and file in files and why != NOT_INSTALLED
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
    assert result["beside_score"] == ("1 of 10 citations reads differently, 1 of "
                                      f"{result['stats']['files_compared']} cited files has changed since the build")
    assert "**Cited files changed since the build:** 1 of " in result["tables"] and "`src/log.js`." in result["tables"]
    assert "had when the stack was built (2026-12-14T15:04:00Z)" in result["tables"]
    for title, count in (("No Longer Named", 1), ("Citations That Read Differently (not graded)", 1), ("Not Compared (not graded)", 0),
                         ("Citations That Read The Same", 8), ("**Total**", "**10**")):
        assert f"| {title} | {count} |" in result["tables"], title


def test_two_records_of_one_line_are_two_citations(tmp_path):
    stack(tmp_path, {"a.js": JS}, [record("kleur", "a.js", 4), record("kleur.cyan", "a.js", 4)])
    write(tmp_path / "proj", {"a.js": JS.replace("cyan(x)", "cyan(x, 1)")})
    result = audit(tmp_path)
    assert result["beside_score"] == "2 of 2 citations read differently, 1 of 1 cited files has changed since the build"
    assert "| Citations | Count |" in result["tables"] and "| **Total** | **2** |" in result["tables"]


def test_each_spelling_of_a_path_is_one_file(tmp_path):
    spellings = ["src/a.js", "./src/a.js", "././src/a.js", "src//a.js", "src/../src/a.js", "src\\a.js", str(tmp_path / "proj/src/a.js"),
                 f"{tmp_path.as_posix()}/proj/lib/../src/a.js", "../proj/src/a.js"]
    path = stack(tmp_path, {"src/a.js": JS, "b.js": JS}, [record("kleur.cyan", file, 4) for file in (*spellings, "b.js")])
    assert sorted(json.loads(path.read_text(encoding="utf-8"))["cited_files"]) == ["b.js", "src/a.js"]
    write(tmp_path / "proj", {"src/a.js": COMMENTED})
    result = audit(tmp_path)
    assert result["beside_score"] == "9 of 10 citations read differently, 1 of 2 cited files has changed since the build"
    assert result["files_changed"] == ["src/a.js"] and {row["file"] for row in result["records"]} == {"b.js", "src/a.js"}


def test_an_unchanged_file_is_never_drift(tmp_path):
    """A stack may be built by a release that read fewer spellings of a name: its record was hashed as a label, and the
    file, which nobody touched, does not hold what this release takes for the name."""
    path = stack(tmp_path, {"a.x": "first\nsecond\n"}, [record("a label", "a.x", 2)])
    provenance = json.loads(path.read_text(encoding="utf-8"))
    provenance["entries"][0]["export_name"] = "Client.get"
    path.write_text(json.dumps(provenance), encoding="utf-8")
    result = audit(tmp_path)
    assert (result["score"], result["records"][0]["status"], result["records"][0]["today"]) == ("CLEAN", "same", "line 2 reads the same")
    write(tmp_path / "proj", {"a.x": "first\nsecond\nthird\n"})
    assert audit(tmp_path)["records"][0]["status"] == "missing", "a changed file is compared by the rules of this release"
    write(tmp_path / "proj", {"a.x": "first\nsecond\n"})
    provenance["entries"][0]["source_line_hash"] = citations.digest(b"text no line of the file holds")
    path.write_text(json.dumps(provenance), encoding="utf-8")
    assert audit(tmp_path)["records"][0]["status"] == "same"


def test_the_report_says_what_the_comparison_leaves_out(tmp_path):
    """A deleted file that only shows an integration changes nothing, so the note has to say it is not read."""
    path = stack(tmp_path, {"a.js": JS, "b.js": JS}, [record("kleur.cyan", "a.js", 4)], stamped=False)
    provenance = json.loads(path.read_text(encoding="utf-8"))
    provenance["integrations"] = [{"libraries": ["kleur", "ms"], "co_import_files": [{"path": "b.js", "line_a": 1, "line_b": 2}]}]
    path.write_text(json.dumps(provenance), encoding="utf-8")
    assert call(citations, "stamp", path, "--project-root", tmp_path / "proj")[0] == 0
    write(tmp_path / "proj", {"b.js": None})
    result = audit(tmp_path)
    assert (result["score"], result["beside_score"], result["stats"]["files_compared"]) == ("CLEAN", "", 1)
    note = result["tables"].split("**What this does not say:**")[1]
    for said in ("A name counts wherever it stands in its file, comments included", "a longer hyphenated name counts too (`react-dom` "
                 "for `react`)", "its signature, new exports and the files that show the integrations (`co_import_files`) were not "
                 "checked."):
        assert said in note, said


def test_the_text_beside_the_score_counts_what_the_score_leaves_out(tmp_path):
    files = {"a.js": JS, "b.js": WRAP, "c.js": JS}
    stack(tmp_path, files, [record("kleur.blue", "a.js", 9), record("kleur.cyan", "a.js", 4), record("get", "b.js", 3),
                            record("kleur.cyan", "c.js", 4), record("absent", "c.js", 1), record("blue", "gone.js", 1)])
    write(tmp_path / "proj", {"a.js": COMMENTED + "blue\n", "b.js": WRAP.replace("get(url)", "get(url, more)")})
    result = audit(tmp_path)
    assert result["beside_score"] == ("2 of 6 citations read differently, 3 of 6 citations not compared (2 not found today), "
                                      "2 of 3 cited files have changed since the build")
    assert result["stats"] == {"total": 6, "missing": 0, "changed": 2, "not_compared": 3, "same": 1, "not_found_today": 2,
                               "files_compared": 3, "files_changed": 2,
                               "libraries": {"total": 0, "moved": 0, "not_compared": 0, "changed": 0, "same": 0}}
    skipped = result["tables"].split("### Not Compared (not graded) (3)")[1].split("###")[0]
    assert max(map(skipped.index, ("absent", "gone.js"))) < skipped.index("kleur.blue"), "not found today come first"
    assert "| Export | Cited At | Why | Today |" in skipped


def test_the_result_json_holds_the_counts_for_these_stacks_only(tmp_path):
    stack(tmp_path, {"a.js": JS}, [record("kleur.cyan", "a.js", 4)])
    write(tmp_path / "proj", {"a.js": COMMENTED})
    stats = audit(tmp_path)["stats"]
    report = tmp_path / "forge" / "drift-report.md"  # a run keeps it apart from the stage data folder
    report.parent.mkdir()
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
        assert (got["status"], got["today"]) == ("missing", NOT_THERE)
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
    ("kleur", "\u2764\ufe0fkleur", True), ("kleur", "\u2764\ufe0f\u0301kleur", True), ("kleur", "\ufe0fkleur", True),
    ("kleur", "e\u0301kleur", False), ("kleur", "e\u0301\u0302kleur", False), ("kleur", "kleur\u0301", False),
    ("kleur", "a\u200dkleur", False), ("kleur", "kleur\u200da", False), ("empty?", "empty?\ufe0f", True),
    ("größe", "größe = 1", True), ("größe", "größen = 1", False), ("a.b", "A.B", False)])
def test_a_file_names_an_export_by_the_last_part_as_a_whole_word(tmp_path, name, text, named):
    write(tmp_path, {"a.x": "first\n" + text + "\n"})
    assert citations.File(tmp_path / "a.x").naming(citations.parts_of(name)) == ([2] if named else [])


# spelling: (the export's own name, its cited line, the text without it)
SPELLINGS = {
    "Illuminate\\Support\\Facades\\Route": ("Route", "use Illuminate\\Support\\Facades\\Route;", "use Illuminate\\Support\\Str;"),
    "\\Monolog\\Logger": ("Logger", "$log = new \\Monolog\\Logger('a');", "$log = null; // LoggerInterface"),
    "Facades\\Route::get": ("get", "Route::get('/', $home);", "Route::post('/', $home);"),
    "A.bar(String)": ("bar", "new A().bar(\"x\");", "new A().foo(\"x\");"),
    "kleur.red().bold(x)": ("bold", "kleur.red().bold(x);", "kleur.red(x);"),
    "List<int>": ("List", "List<int> all;", "ListView all;"),
    "Map<string, List<int>>": ("Map", "Map<string, List<int>> all;", "List<int> all;"),
    "parse(text:string):Config": ("parse", "function parse(text: string): Config {", "function read(text: string): Config {"),
    "all(): Promise<Map<K, V> | null>": ("all", "all(): Promise<Map<K, V> | null> {", "one(): Promise<Map<K, V> | null> {"),
    "Pool<T>(size)": ("Pool", "new Pool<T>(4)", "new Bool<T>(4)"),
    "Foo(a)::bar": ("bar", "Foo(a)::bar", "Foo(a)::baz"),
    "obj():send()": ("send", "obj():send()", "obj():post()"),
    "Foo::<T>::bar": ("bar", "Foo::<u8>::bar();", "Foo::<u8>::baz();"),
    "Foo::<T>::bar::<U>()": ("bar", "Foo::<u8>::bar::<u16>();", "Foo::<u8>::baz::<u16>();"),
    "foo::<T>()": ("foo", "foo::<u8>();", "food::<u8>();"),
    "foo(Bar).baz": ("baz", "foo(Bar).baz", "foo(Bar).bat"),
    "dataclass": ("dataclass", "@dataclass", "class A:"),
    "operator.itemgetter": ("itemgetter", "operator.itemgetter(1)", "operator.attrgetter(1)"),
    "kopf.operator": ("operator", "kopf.operator(ns)", "kopf.operators(ns)"),
    "rxjs.operators": ("operators", "import { map } from 'rxjs/operators'", "import { operator } from 'rxjs'"),
    "default!": ("default!", "default!(a)", "default(a)"),
    "Foo.class": ("class", "load(Foo.class)", "load(Foo)"),
    "Enum.map/2": ("map", "Enum.map(all, f)", "Enum.each(all, f)"),
    "frame(width:height:)": ("frame", ".frame(width: 1, height: 2)", ".padding(width: 1)"),
    "(*Engine).GET": ("GET", "r.GET(\"/\", home)", "r.POST(\"/\", home)"),
    "(*Stack[T]).Push": ("Push", "s.Push(1)", "s.Pop()"),
    "::std::move": ("move", "auto b = std::move(a);", "auto b = a;"),
    "example.com/client/v3": ("v3", "import \"example.com/client/v3\"", "import \"example.com/client/v2\""),
    "\u0645\u06cc\u200c\u062e\u0648\u0627\u0647\u0645": (  # Persian, with the mark that keeps two letters apart
        "\u0645\u06cc\u200c\u062e\u0648\u0627\u0647\u0645", "x = \u0645\u06cc\u200c\u062e\u0648\u0627\u0647\u0645()", "x = \u0645\u06cc()"),
    "नमस्ते.हिन्दी": ("हिन्दी", "नमस्ते.हिन्दी()", "नमस्ते.हिन्दीभाषा()"),
}


def test_a_line_that_names_the_receiver_is_the_cited_one():
    """A record's own line stands when it holds any part of the name, the type before it included."""
    assert [citations.parts_of(name) for name in ("(*Engine).GET", "Map<string, List<int>>.get(key)", "Facades\\Route::get", "@a/b-c.d",
                                                  "Client.parse(a):Config", "app.use(json).listen(80)", "User.class", "foo(Bar).baz",
                                                  "Vec::<Option::<T>>::new")] \
        == [["Engine", "GET"], ["Map", "get"], ["Facades", "Route", "get"], ["a", "b-c", "d"], ["Client", "parse"],
            ["app", "use", "listen"], ["User", "class"], ["foo", "baz"], ["Vec", "new"]]


@pytest.mark.parametrize("name", SPELLINGS)
def test_each_spelling_of_a_name_is_looked_for(tmp_path, name):
    own, line, gone = SPELLINGS[name]
    assert citations.parts_of(name)[-1] == own
    stack(tmp_path, {"a.x": f"first\n{line}\n"}, [record(name, "a.x", 2)])
    for text, status, today, score in ((f"{line}\n", "same", "line 1 reads the same", "CLEAN"),
                                       (f"x {own} y\n", "changed", "line 1 names it", "CLEAN"),
                                       (f"first\n{gone}\n", "missing", NOT_NAMED, "SIGNIFICANT")):
        write(tmp_path / "proj", {"a.x": text})
        result = audit(tmp_path)
        (got,) = result["records"]
        assert (got["status"], got["today"], result["score"]) == (status, today, score), text


@pytest.mark.parametrize("name", ["default", "lib.default", "default()", "color helpers", "helpers (kleur)", "GET /users", "/users", "v1.2",
                                  "example.com/api/2", "size()I", "NewClient(ctx)error", "use<Endpoint>Query", "Nullable<T>?", "f(x) -> T",
                                  "(a)b", "<T as Into<U>>::into", "get(): (a) => b", "App\\Models\\User::class", "Foo<T>::class", "\u2764\ufe0fkleur", "operator<",
                                  "V.operator[]", "operator []", "operator==", "operator()", "operator!", "V.operator [](int i)",
                                  "<T as Trait>::method", "::<T>", "Foo.<init>", "[Symbol.iterator]", "(x)", "@", ".", "a.", "", None, 7])
def test_a_label_names_nothing(tmp_path, name, file="a.x"):
    """Its record is compared by its line alone: never graded while the file is there, and the report says why."""
    assert citations.parts_of(name, file != "a.x") == []
    stack(tmp_path, {file: "first\nsecond\n"}, [record(name, file, 2)])
    for text, status, today in (("second\n", "same", "line 1 reads the same"), ("", "changed", NO_NAME)):
        write(tmp_path / "proj", {file: text})
        result = audit(tmp_path)
        assert [(row["status"], row["today"]) for row in result["records"]] == [(status, today)] and result["score"] == "CLEAN"


@pytest.mark.parametrize("file", ["a.cpp", "a.H", "lib/a.hpp", "a.mm", "a.cu", "a.inl"])
@pytest.mark.parametrize("name", ["operator()", "Foo::operator[]", "operator!", "Foo::operator!()", "Foo::operator"])
def test_an_operator_of_c_names_nothing(tmp_path, name, file):
    """The word `operator` stands before each of them there; elsewhere it is a name when nothing follows it (SPELLINGS)."""
    test_a_label_names_nothing(tmp_path, name, file)


def test_many_names_in_a_long_file_take_no_search_each(tmp_path, monkeypatch):
    """500 names in 20,000 lines took 30 s: only a line that holds a name's text is looked at letter by letter."""
    looked, in_word = [], citations._in_word
    monkeypatch.setattr(citations, "_in_word", lambda line, at: looked.append(at) or in_word(line, at))
    write(tmp_path, {"a.x": "export const other = 1;\n" * 2000 + "blue, blueish;\n"})
    file = citations.File(tmp_path / "a.x")
    assert [file.naming([f"name{n}"]) for n in range(50)] == [[]] * 50 and not looked
    assert file.naming(["blue"]) == [2001] and file.naming(["blueis"]) == [] and len(looked) < 10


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
@pytest.mark.parametrize("root", ["", "{project_root}", "nowhere", "a file"])
def test_a_project_root_that_is_no_folder_is_exit_1(tmp_path, monkeypatch, command, root):
    """`stamp` would record nothing and say ok, and `compare` call every record missing."""
    path = stack(tmp_path, {"a.js": JS}, [record("kleur.cyan", "a.js", 4)])
    monkeypatch.chdir(tmp_path)
    write(tmp_path, {"a file": "x"})
    before = path.read_bytes()
    code, out = call(citations, command, path, "--project-root", root, *(["-o", "out.json"] if command == "compare" else []))
    assert (code, json.loads(out)) == (1, {"status": "error", "error": f"the project root {root!r} is not a folder"})
    assert path.read_bytes() == before and not (tmp_path / "out.json").exists()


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


def bash_block(text: str) -> list[list[str]]:
    """The commands of a step's one bash block that names a stage data file, each split as a shell does."""
    (block,) = [block for block in re.findall(r"```bash\n(.*?)```", text, re.DOTALL) if "stack-citations.json" in block]
    return [shlex.split(line) for line in block.strip().splitlines()]


def test_the_step_runs_as_written(tmp_path):
    """Step 1d's blocks and step 5's, whole and in order, on a stack step 7 of Create Stack Skill stamped. Nothing has
    made the stage data folder yet."""
    stack(tmp_path, {"a.js": JS}, [record("kleur.cyan", "a.js", 4)])
    values = {"{provenanceMap}": tmp_path / "provenance-map.json", "{project-root}": tmp_path / "proj",
              "{auditDataFolder}": tmp_path / ".skf-audit" / "20261228-160500"}
    helpers = {"{stackCitationsHelper}": citations, "{severityClassifyHelper}": classify, "{renderDriftTablesScript}": render}
    step, severity = ((AUDIT / "references" / name).read_text(encoding="utf-8") for name in ("stack-citations.md", "severity-classify.md"))
    one, two = step.split("### 2. ")
    ran = []
    for argv in bash_block(one) + bash_block(severity) + bash_block(two):
        for placeholder, value in values.items():
            argv = [arg.replace(placeholder, value.as_posix()) for arg in argv]
        if argv[:2] == ["mkdir", "-p"]:
            Path(argv[2]).mkdir(parents=True, exist_ok=True)
        else:
            assert argv[:2] == ["uv", "run"], argv
            code, out = call(helpers[argv[2]], *argv[3:])
            assert code == 0, out
        assert "{" not in "".join(argv[3:]), argv
        ran.append(argv[3] if argv[0] == "uv" else argv[0])
    assert ran == ["mkdir", "compare", "--citations", "citations"]
    assert re.findall(r"^nextStepFile: '(.+)'$", step, re.MULTILINE) == ["severity-classify.md"]
    assert "load, read fully, and execute `{nextStepFile}` (severity classification)" in two


def test_step_1d_says_what_each_failure_of_its_helper_means():
    text = STEP_1D.read_text(encoding="utf-8").split("When it does not exit 0,")[1].split("**Once the comparison is saved,**")[0]
    root, output, other, crash = (line for line in text.splitlines() if line.startswith("- **"))
    assert "`the project root`" in root and "run it again" in root and "HALT" not in root
    assert "`Cannot write output`" in output and '**exit 4**, `halt_reason: "write-failed"`, phase `stack-citations:save`' in output
    assert 'any other `error`' in other and '**exit 3**, `halt_reason: "provenance-invalid"`, phase `stack-citations:compare`' in other
    assert crash.startswith("- **Any other exit, or no JSON:**") and "showing its first stderr line" in crash
    assert '**exit 3**, `halt_reason: "helper-missing"`, phase `stack-citations:compare`' in crash


def test_the_steps_route_these_stacks_and_say_what_was_not_compared():
    init, report, skill = ((AUDIT / name).read_text(encoding="utf-8")
                           for name in ("references/init.md", "references/report.md", "SKILL.md"))
    assert "codeStackStepFile: 'stack-citations.md'" in init and "or `{codeStackStepFile}` when `{code_mode_stack}` is true" in init
    # A session compacted at step 1's question reads the route back from the report.
    assert "Read the three flags from {outputFile}'s frontmatter, not from memory" in init.split("### 7. ")[1]
    assert "§6 records all four in the drift report's frontmatter" in init
    assert "| 1d | Stack Citations (code-mode stacks only) | references/stack-citations.md | Yes |" in skill
    assert "its `beside_score` is not empty, write that text after the score, as it stands" in report
    assert "with the text §1 wrote after it" in report, "the closing message gives the score alone"
    assert "**No cited export went missing and no library moved to another major version**, among those that could be compared." in report


# What a file must say of these stacks for a run, or a reader, to act right: (the file, its words).
SAID = {
    "the route": ("skf-audit-skill/references/init.md", "If `{code_mode_stack}` is true (a v2 stack built from this project), its provenance "
                  "entries mostly cite"),
    "the plan shown": ("skf-audit-skill/references/init.md", "- {Code-mode stack, at any tier: the project lines the stack cites, compared as "
                       "text with what they held when the stack was built, and the versions of its libraries (step 1d), with no source re-index}"),
    "why there is no baseline, in the order of its two causes": (
        "skf-audit-skill/references/init.md", "{was built before Skill Forge recorded the lines a stack cites / cites no line of this project}"),
    "step 1d as done": ("skf-audit-skill/references/stack-citations.md", "append `'stack-citations'` to `stepsCompleted`"),
    "one source of findings": ("skf-audit-skill/references/severity-classify.md", "A code-mode stack has none either: when "
                               "`{auditDataFolder}/stack-citations.json` exists, step 1d saved it, so the command projects that file alone:"),
    "what to do, also at CLEAN": ("skf-audit-skill/references/report.md", "and there is a finding or a `beside_score`:}"),
    "where, for a library that moved": (
        "skf-audit-skill/references/report.md", "or, for a library that moved to another major version, which has no line, the manifest or "
        "lock file its row of the **Library Versions** table names"),
    "a broken manifest comes first": (
        "skf-audit-skill/references/report.md", "says that a manifest cannot be read, and not that it did not change since the stack was built:}\n**First:** Repair {each such manifest}. Until it "
        "can be read, neither an audit nor a new build can tell which versions it gives.\n\n{IF `{auditDataFolder}/stack-citations.json` exists "
        "(a code-mode stack), and there is a finding"),
    "why a stack has no documents to compare": (
        "skf-audit-skill/references/doc-drift.md", "\"`[SS] Create Stack Skill` records none, so the audit of a stack compares no documents.\""),
    "the repository of a project with no remote": (
        "skf-create-stack-skill/assets/provenance-map-schema.md", 'For a project with no remote they are `["."]` and `{".": "{hash}"}`, the '
        "project root itself, with `null` for the hash outside git."),
    "the form of a folder in the map": (
        "skf-create-stack-skill/assets/provenance-map-schema.md", "writes the path of a folder in the form `skf-source-root.py` gives: `.` for "
        "the project root, `./<path>` inside it, `~/<path>` under the home folder, and an absolute path for any other folder. It cuts the login and "
        "the `?...` query of an address, leaves out any other text that can hold a login or an absolute path, and warns when the absolute path of the project or the home folder is left in the map."),
    "a repository with no remote": (
        "skf-create-stack-skill/references/generate-output.md", "a repository with no remote by its path: the call writes the form the schema gives. "
        "On exit `0`, append a `workflow_warnings[]` entry (`severity: \"warn\"`, `code: \"provenance-map-repository\"`, `message`: the line) for "
        "each `warning:` line on its stderr."),
    "a line check that could not look at uses": (
        "skf-create-stack-skill/references/generate-output.md", "and a `summary.use_check` that starts with `skipped`, since a line that only uses "
        "its export is then listed too"),
    "which line is right": (
        "skf-create-stack-skill/references/generate-output.md", "in a file that the import counts list for the library, imports the library or "
        "names the export (of a dotted name, its last part)"),
    "each library, for a reader": ("../docs/workflows.md", "The report lists each library with the versions it compared."),
    "a remote without its token": (
        "skf-create-stack-skill/assets/provenance-map-schema.md", "for each repository its remote URL, without a password or token in it (the "
        "`git@` of an ssh address belongs to it)"),
    "the counts of a stack": (
        "skf-create-stack-skill/assets/metadata-contract.md", "\n`stats` stays all zero, as above"),
    "the range a run fills in": (
        "skf-create-stack-skill/assets/metadata-contract.md", '"compatibility": "{library} {semver-range}, or empty"'),
    "the range of a stack": (
        "skf-create-stack-skill/assets/metadata-contract.md", "`compatibility` names the library that gave the stack its version (step 7 §1) "
        "and the range its manifest declares, `zod ^3.23.8`, or is `\"\"` when the version came from no library."),
    "the counts beside the score": ("skf-audit-skill/references/report.md", "`CLEAN, 1 of 10 citations reads differently`"),
    "not Update Skill": ("skf-audit-skill/references/report.md", "to build the stack again from the project as it is now: `[US] Update Skill` "
                         "does not take a stack."),
    "the stages skipped": ("skf-audit-skill/SKILL.md", "Stage 1d replaces them in the same way for a code-mode stack."),
    "the re-index skipped": ("skf-audit-skill/references/structural-diff.md", "Nor does a stack built from this project: step 1 sends it to "
                             "step 1d (`stack-citations.md`)."),
    "the halt of step 1d": ("skf-audit-skill/references/headless-contract.md", "step 1d §1 (no cited line of a code-mode stack could be compared)"),
    "the halt of step 1": ("skf-audit-skill/references/headless-contract.md", "a code-mode stack that cites no line or was built before SKF "
                           "recorded the lines it cites"),
    "the counts for a caller": ("skf-audit-skill/references/headless-contract.md", "its `summary` also holds `citations`: how many citations read "
                                "the same, read differently, are named no longer or could not be compared, and how many cited files changed. A line "
                                "that reads differently is listed but not graded, so neither `drift_score` nor `warnings` shows it"),
    "the warning": ("bmod-skf/scripts/schemas/skf-audit-result-envelope.v1.json", "citations_not_compared (with their count of all) when a "
                    "code-mode stack's score leaves out citations that could not be compared"),
    "the helper a build needs": ("skf-create-stack-skill/references/invocation-contract.md", "`skf-stack-citations.py` (step 7 §7, code mode, also when it crashes)"),
    "the file of the comparison": ("bmod-skf/scripts/knowledge/version-paths.md", "or, for a stack built from the project, "
                                   "`stack-citations.json`,"),
    "a stack is built again": ("skf-update-skill/references/init.md", "the drift report says what changed: which constituent skills, or, for a "
                               "stack built from your project's code, which of the lines it cites and which libraries moved to "
                               "another major version."),
    "the map's two fields": ("../docs/architecture.md", "For a stack built from your project's code, each entry has a `source_line_hash` and the "
                             "map a `cited_files` table: hashes of the lines and files of your project the stack cites"),
    "when a hash is null": ("skf-create-stack-skill/assets/provenance-map-schema.md", "null when the file could not be read, when no line there "
                            "names the export, or, for a name that cannot be looked for (`default`, a label, a name with an operator in it), when "
                            "the recorded line is 0, blank or past the end of the file"),
    "which files": ("skf-create-stack-skill/assets/provenance-map-schema.md", "the sha256 of the text of each cited file inside the project "
                    "(line endings as one), by its normalised path relative to `{project_root}`, null when it could not be read. "
                    "`co_import_files` are not hashed."),
    "a hash, never the text": ("skf-create-stack-skill/assets/provenance-map-schema.md", "the sha256 of the cited line"),
    "the field of an entry": ("skf-create-stack-skill/assets/provenance-map-schema.md", '"source_line_hash": "sha256:{hash of the cited line}"'),
    "what is checked": ("../docs/concepts.md", "A stack built from your project's code is checked by the lines of your project it cites: does each "
                        "still read as it did when the stack was built, and does the project still use the same major version of each library?"),
}


@pytest.mark.parametrize("what", SAID)
def test_the_files_say(what):
    file, words = SAID[what]
    assert (REPO / "skills" / file).read_text(encoding="utf-8").count(words) >= 1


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
    assert "- **`compared` is 0:**" in nothing and "record its `warnings`" in some
    return [nothing, some]


def test_a_stack_none_of_whose_lines_can_be_compared_stops_in_step_1d(tmp_path):
    stack(tmp_path, {"a.js": JS, "b.js": JS}, [record("kleur.cyan", "a.js", 4), record("kleur", "a.js", 1), record("absent", "b.js", 1)])
    write(tmp_path / "proj", {"a.js": b"\0"})
    result = audit(tmp_path)
    assert (result["compared"], result["score"]) == (0, None)
    assert result["not_compared"] == [
        "a.js: there is no text to compare with today",
        f"b.js: {NOTHING_NAMED}"]
    assert halted(tmp_path, step_1d_rules()[0], "; ".join(result["not_compared"])) == {
        "reason": "source-unreadable", "phase": "stack-citations:compare"}


def test_a_stack_built_with_no_text_recorded_is_only_ever_told_to_build_again(tmp_path):
    """No file read today can help: its hashes stay null. So the halt does not offer another audit."""
    path = stack(tmp_path, {"b.js": JS}, [record("kleur.cyan", "a.js", 4), record("absent", "b.js", 1), record("default", "b.js", 99)])
    assert [entry["source_line_hash"] for entry in json.loads(path.read_text(encoding="utf-8"))["entries"]] == [None] * 3
    write(tmp_path / "proj", {"a.js": JS})  # readable now
    result = audit(tmp_path)
    assert result["compared"] == 0 and len(result["not_compared"]) == 3
    assert advice_for(result["not_compared"]) == "Build the stack again with `[SS] Create Stack Skill`."


def advice_for(items: list[str]) -> str:
    """What the halt of step 1d says last, by the rule as it is written."""
    message, rule = step_1d_rules()[0].split(" `{advice}` is ")
    assert message.endswith(' {advice}"')
    build_again, rerun = re.findall(r'"((?:Build|Run)[^"]+)"', rule.split("When `stats.libraries`")[0])
    assert rule.startswith(f'"{build_again}"') and "Run the audit again" not in build_again
    said, folder = re.search(r"Only when an item says `([^`]+)` or names (a folder that package managers fill), it is ", rule).groups()
    assert (said, folder in NOT_INSTALLED) == (NO_TEXT_NOW, True)
    return rerun if any(item.endswith(said) or folder in item for item in items) else build_again


def test_the_halt_offers_another_audit_only_where_one_can_read_more(tmp_path):
    """A path out of the project, and a record without a file, are the stack's: no file read tomorrow changes them."""
    entries = [record("a", "../x.js", 1), record("a", None, 1), record("absent", "b.js", 1)]
    path = stack(tmp_path, {"b.js": JS, "c.js": JS, VENV: PY}, [*entries, record("kleur", "c.js", 1), record("yaml", VENV, 1)])
    write(tmp_path / "proj", {"c.js": b"\0", VENV: None})
    whole = json.loads(path.read_text(encoding="utf-8"))
    for keep, again in (([0, 1, 2], False), ([0, 3], True), ([1, 4], True), ([3], True), ([4], True)):
        path.write_text(json.dumps({**whole, "entries": [whole["entries"][n] for n in keep]}), encoding="utf-8")
        result = audit(tmp_path)
        assert result["compared"] == 0 and len(result["not_compared"]) == len(keep)
        advice = advice_for(result["not_compared"])
        assert ("Run the audit again once those files can be read" in advice) == again and "uild the stack again" in advice


def test_a_stack_of_installed_copies_only_stops_until_they_are_installed(tmp_path):
    """A fresh clone holds no `.venv`: the project has not changed, so nothing is graded and the halt says what to do."""
    stack(tmp_path, {VENV: PY}, [record("yaml.load", VENV, 4), record("yaml", VENV, 1)])
    write(tmp_path / "proj", {VENV: None})
    result = audit(tmp_path)
    assert (result["compared"], result["score"], result["files_changed"]) == (0, None, [])
    assert result["not_compared"] == [f"{VENV}: {NOT_INSTALLED}"]
    rule = step_1d_rules()[0]
    assert "when an item names a folder that package managers fill, install the project's dependencies first" in rule
    assert halted(tmp_path, rule, "; ".join(result["not_compared"]))["reason"] == "source-unreadable"


@pytest.mark.parametrize("left", [0, 1])
def test_a_score_that_leaves_lines_out_goes_on_with_a_warning(tmp_path, left):
    stack(tmp_path, {"a.js": JS}, [record("kleur.cyan", "a.js", 4), record("kleur", "a.js", 1), *[record("absent", "a.js", 1)] * left])
    result = audit(tmp_path)
    assert (result["score"], result["warnings"]) == ("CLEAN", ["citations_not_compared: 1 of 3"] * left)
    run, report = tmp_path / "run", tmp_path / "drift-report.md"
    run.mkdir()
    (command,) = re.findall(r"`uv run \{emitEnvelopeHelper\} (record [^`]+)`", step_1d_rules()[1])
    assert shlex.split(command) == ["record", "--run-dir", "{run_dir}", "--warnings-file", "{auditDataFolder}/stack-citations.json"]
    emitter(run, "record", "--warnings-file", tmp_path / "stack-citations.json")
    report.write_text("---\nskill_name: s\nupstream_moved: null\n---\n", encoding="utf-8")
    payload = context.build(str(report), str(tmp_path / "severity.json"))
    line = emitter(run, "emit", "--workflow", "skf-audit-skill", "--result-dir", tmp_path, payload=payload)
    assert json.loads(line.partition(": ")[2]).get("warnings", []) == result["warnings"]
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
