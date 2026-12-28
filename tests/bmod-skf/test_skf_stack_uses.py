#!/usr/bin/env python3
"""Audit on a code-mode stack: a use of a library is no definition of it.

A code-mode stack's map holds two kinds of record under one shape: a
definition, in the library's own source (a package of the project, an
installed copy), and a use, in a file of the project that only imports or
calls the library. Nothing in the map says which. Audit's re-index lists
what the cited files define, so every use read as a removed export
(CRITICAL), on a stack nobody had touched, and the project's own functions
as added ones.

Each case of CASES is one record of such a map, a project it was read from
and one edit to that project. It runs through the real chain, each helper by
its `main` and the pinned ast-grep included: scan-list, the recipe runner,
build, the diff by library, the severity helper and the report's renderer.
`verdict` says what became of the record: with no commit in the map (what most
real stacks give, whose commits are their libraries'), and with the project's
commit there. ROWS is the table of the pull request that wrote the rule: each
case that holds one of its rows names it.

Then the stack of a real run (tests/fixtures/stack-uses/accept-run.json, the
map Create Stack Skill 14.4.0 wrote over a small project), and the maps the
rule must not touch: a single skill, a stack whose records are all
definitions and a compose-mode stack give the same JSON and the same tables,
byte for byte, with the rule and without it. Last, generated projects: no
record is lost, and no audit stops that finished without the rule.
"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import random
import re
import subprocess
import sys
import time
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SCRIPTS = REPO / "skills" / "bmod-skf" / "scripts"
FIXTURES = REPO / "tests" / "fixtures" / "stack-uses"


def _load(path: Path):
    spec = importlib.util.spec_from_file_location(path.stem.replace("-", "_") + "_for_stack_uses", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


snapshots = _load(SCRIPTS / "skf-extraction-snapshot.py")
diffs = _load(SCRIPTS / "skf-structural-diff.py")
severity = _load(SCRIPTS / "skf-severity-classify.py")
runner = _load(SCRIPTS / "skf-extract-public-api.py")
AUDIT = REPO / "skills" / "skf-audit-skill"
tables = _load(AUDIT / "scripts" / "render-drift-tables.py")
contexts = _load(AUDIT / "scripts" / "build-result-context.py")
# Which ast-grep the real runs expect: package.json's test:python pin, or ast-grep's minimum under
# SKF_AST_GREP_AT_MINIMUM=1 (test/ast_grep_pin.py).
_AST_GREP_PIN_SPEC = importlib.util.spec_from_file_location("ast_grep_pin", REPO / "test" / "ast_grep_pin.py")
AST_GREP_PIN = importlib.util.module_from_spec(_AST_GREP_PIN_SPEC)
_AST_GREP_PIN_SPEC.loader.exec_module(AST_GREP_PIN)
real_run = pytest.mark.skipif(AST_GREP_PIN.binary() is None, reason=AST_GREP_PIN.skip_reason())


def _write(root: Path, files: dict[str, str]) -> None:
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_bytes(text.encode("utf-8"))


def _git(root: Path, *args: str) -> str:
    done = subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.com",
                           "-c", "commit.gpgsign=false", "-c", "core.autocrlf=false", *args],
                          capture_output=True, text=True, check=True, timeout=60, env={**os.environ, "HUSKY": "0"})
    return done.stdout.strip()


def _commit(root: Path) -> str:
    _git(root, "init", "-q")
    _git(root, "add", "-A", "-f")
    _git(root, "commit", "-q", "--no-verify", "-m", "x")
    return _git(root, "rev-parse", "HEAD")


def record(name: str, library: str, file: str, line: int, kind: str = "function", low: bool = False) -> dict:
    """A stack's record as Create Stack Skill writes it: `low` as it does since #1490 for one read from a use."""
    label = "T1-low" if low else "T1"
    return {"export_name": name, "export_type": kind, "params": [], "return_type": None, "source_file": file,
            "source_line": line, "extraction_method": "source_reading" if low else "ast_bridge", "confidence": label,
            "signature_source": label, "source_library": library}


def stack_map(entries: list[dict], commit: str | None = None) -> dict:
    return {"provenance_version": "2.0", "skill_name": "s", "skill_type": "stack", "source_repo": ["demo"],
            "source_commit": {"demo": commit}, "generated_at": "2026-12-01T00:00:00Z", "entries": entries,
            "integrations": []}


def _main(module, *args) -> int:
    """The exit code of a helper's command line, run here."""
    with contextlib.redirect_stdout(io.StringIO()) as said:
        code = module.main([str(arg) for arg in args])
    assert code in (0, 1), said.getvalue()
    return code


def audit(root: Path, provenance: dict, tier: str = "Forge", details: tuple[list, list] = ([], [])) -> dict:
    """The JSON of each helper the audit's steps 2, 3 and 5 run, and the tables of steps 3 and 5."""
    work = root.parent / f"{root.name}-audit"
    work.mkdir(exist_ok=True)
    at = {name: work / f"{name}.json" for name in ("map", "scan", "extraction", "details", "snapshot", "diff", "found",
                                                   "severity")}
    at["map"].write_text(json.dumps(provenance), encoding="utf-8")
    build = ["build", "--source-root", root, "--source-path", root, "--project-root", root.parent, "--tier", tier,
             "--date", "20261228-000000", "--provenance-map", at["map"], "-o", at["snapshot"]]
    if tier != "Quick":
        _main(snapshots, "scan-list", at["map"], "-o", at["scan"])
        _main(runner, "--mode", "full", "--source-root", root, "--files-from", at["scan"], "--head-cap", 0, "-o",
              at["extraction"])
        build += ["--extraction", at["extraction"]]
    if any(details):
        at["details"].write_text(json.dumps({"files": details[0], "exports": details[1]}), encoding="utf-8")
        build += ["--details", at["details"]]
    _main(snapshots, *build)
    grouped = ["--group-by", "source_library"] if provenance.get("skill_type") == "stack" else []
    code = _main(diffs, at["map"], at["snapshot"], *grouped, "-o", at["diff"])
    _main(severity, "--from-diff", at["diff"], "-o", at["found"])
    _main(severity, at["found"], "-o", at["severity"])
    read = {name: json.loads(at[name].read_text(encoding="utf-8")) for name in ("snapshot", "diff", "severity")}
    return {**read, "code": code, "structural": tables.render_structural(read["diff"]),
            "graded": tables.render_severity(read["severity"])}


def verdict(result: dict, name: str) -> str:
    """What the audit says of the one record `name`."""
    diff = result["diff"]
    for key, word in (("removed", "removed"), ("uses_gone", "gone"), ("uses_unchecked", "unchecked"),
                      ("moved", "moved")):
        if any(item["name"] == name for item in diff.get(key, [])):
            return word
    changes = [item for item in diff["changed"] if item["name"] == name]
    if any(item["field"] != "line" for item in changes):
        return "changed"
    named = any(use["name"] == name and use["state"] == "still-named" for use in result["snapshot"].get("uses", []))
    said = "named" if named else "same" if any(e["name"] == name for e in result["snapshot"]["exports"]) else "lost"
    return f"{said}, line {changes[0]['current_value']}" if changes else said



# --------------------------------------------------------------------------
# One record, one edit, one verdict
# --------------------------------------------------------------------------

APP = {"package.json": '{"name": "demo", "workspaces": ["packages/*"]}\n',
       "pyproject.toml": '[project]\nname = "demo"\nversion = "0"\n',
       "go.mod": "module example.com/demo\n\ngo 1.22\n",
       "Cargo.toml": '[package]\nname = "demo"\nversion = "0.1.0"\n'}

JS = ("import ms from 'ms';\nimport kleur from 'kleur';\n\nexport function start() {\n"
      "  return kleur.cyan(ms('5m'));\n}\n")
PY = "import yaml\nfrom click import command\n\n\n@command()\ndef main():\n    return yaml.safe_load('a: 1')\n"
GO = 'package main\n\nimport "github.com/gin-gonic/gin"\n\nfunc main() {\n\tr := gin.Default()\n\tr.Run()\n}\n'
RUST = "use serde_json::Value;\n\npub fn read(text: &str) -> Value {\n    serde_json::from_str(text).unwrap()\n}\n"
JAVA = ("package demo;\n\nimport com.google.gson.Gson;\n\npublic class App {\n"
        "    String out() { return new Gson().toJson(1); }\n}\n")
CORE_JS = "export function createCore(options) {\n  return options;\n}\n"
CORE_PY = "def connect(url: str) -> str:\n    return url\n"
CORE_GO = "package lib\n\nfunc NewClient(url string) string {\n\treturn url\n}\n"
CORE_RUST = "pub fn connect(url: &str) -> String {\n    url.to_string()\n}\n"
CORE_JAVA = "package lib;\n\npublic class Client {\n    public String send(String url) { return url; }\n}\n"
RECORD = "click/__init__.py,,\nclick/core.py,sha256=x,1\nclick-8.1.7.dist-info/METADATA,,\n"
SITE = ".venv/lib/python3.12/site-packages"

ms, cyan = ("ms", "ms", "src/a.js", 1), ("kleur.cyan", "kleur", "src/a.js", 5)
safe_load, command = ("yaml.safe_load", "pyyaml", "app/a.py", 7), ("command", "click", "app/a.py", 2)
gin, from_str = ("gin.Default", "github.com/gin-gonic/gin", "main.go", 6), ("from_str", "serde_json", "src/lib.rs", 4)
gson = ("Gson", "com.google.code.gson:gson", "src/App.java", 6)
guzzle = ("Client", "guzzlehttp/guzzle", "src/a.php", 4)


def put(files: dict[str, str], *swaps: tuple[str, str]) -> dict[str, str]:
    """`files` after the one swap each of `swaps` makes in them: an edit that finds nothing to change tests nothing."""
    out = dict(files)
    for old, new in swaps:
        assert sum(text.count(old) for text in out.values()) == 1, old
        out = {name: text.replace(old, new) for name, text in out.items()}
    return out


def case(title: str, cited: tuple, files: dict[str, str], after: dict[str, str | None], bare: str,
         with_commit: str | None = None, **how):
    """`bare` is the verdict with no commit in the map, `with_commit` the one with the project's (the same when not
    given). `how` may hold the `row` of ROWS it stands for, the names `added` (`commit_added`: with the commit), and
    what step 2 `read` by eye in the cited file as (name, line, type)."""
    return pytest.param(cited, files, after, bare, bare if with_commit is None else with_commit, how, id=title)


# The rows of the pull request's table: what the record cites, and what then happened to it.
ROWS = {
    "use": ("a use of a library in the project's code", "nothing changed"),
    "import line": ("a use, cited at the line that imports the library", "nothing changed"),
    "moved": ("a use", "it moved to another line"),
    "call gone": ("a use", "the call is gone, the import stays"),
    "comment": ("a use", "the import stays, only a comment names it"),
    "known": ("a use in JS, or in Python when the library's import name is known", "import and call are gone"),
    "guess": ("a use in another language, or in Python when the import name is a guess", "import and call are gone"),
    "file gone": ("a use in JS or Python", "its file is gone"),
    "other file gone": ("a use in another language", "its file is gone"),
    "package": ("a definition below a manifest that names the library", "nothing changed"),
    "package export": ("the same", "the export is removed"),
    "package file": ("the same", "its file is gone, a manifest still names the library"),
    "package gone": ("the same", "the file and every manifest that named the library are gone"),
    "package gone, like": ("the same, in a folder named as the library is imported",
                           "the file and every manifest that named the library are gone"),
    "untied": ("a definition no manifest ties to its library", "nothing changed"),
    "untied export": ("the same", "the export is removed"),
    "install": ("`node_modules`, or `site-packages` with no `RECORD`", "the export is removed"),
    "record": ("a copy elsewhere, listed in the library's `RECORD`", "the export is removed"),
    "dropped": ("the same", "an upgrade drops the file"),
    "left": ("the same", "an upgrade drops the file from `RECORD` and leaves it on disk"),
    "uninstalled": ("the same", "the copy and its `RECORD` are gone"),
    "vendored": ("a copy elsewhere, with no `RECORD`", "the export is removed"),
    "wrapper": ("a project function with the library's name (`get` calling `axios.get`)", "nothing changed"),
    "wrapper gone": ("the same", "the function is gone or renamed, the library's is still called"),
    "wrapper gone, line": ("the same", "the function is gone, its line now holds a call of the library's"),
    "bare moved": ("a call recorded under its bare name (`safe_load` for `yaml.safe_load`)",
                   "it moved to another line"),
    "hidden": ("a chained call (`kleur.red().bold()` for `kleur.bold`)", "nothing changed"),
}

A_JS, A_PY = {"src/a.js": JS}, {"app/a.py": PY}
ACME = "in/client/src/main"  # a package of the project in a language no manifest is read for
KT_DEF = ("package com.acme.client\n\nimport com.acme.client.net.Socket\n\nclass Api {\n"
          "    fun connect(url: String): Socket = Socket(url)\n    fun close() {}\n}\n")
JAVA_DEF = ("package com.acme.client;\n\nimport com.acme.client.net.Socket;\n\npublic class Client {\n"
            "    public Socket send(String url) { return new Socket(url); }\n    public void close() {}\n}\n")
RB_DEF = "require 'acme/socket'\n\nclass Client\n  def connect(url)\n    Socket.new(url)\n  end\nend\n"
KT_USE = ("package demo\n\nimport okhttp3.OkHttpClient\n\nclass Fetch {\n"
          "    fun get() = OkHttpClient().newCall(null)\n}\n")
RB_USE = "require 'httparty'\n\nclass Fetch\n  def go\n    HTTParty.get('/x')\n  end\nend\n"
java_def = ("send", "com.acme:client", f"{ACME}/java/com/acme/client/Client.java", 6)
kt_def = ("connect", "com.acme:client", f"{ACME}/kotlin/com/acme/client/Api.kt", 6)
rb_def = ("connect", "acme", "in/acme/client.rb", 4)
kt_use, rb_use = ("OkHttpClient", "com.squareup.okhttp3:okhttp", "src/Fetch.kt", 6), ("HTTParty.get", "httparty",
                                                                                      "app/fetch.rb", 5)
# No recipe reads these languages: step 2 reads the file by eye and records what it defines, never a use.
BY_EYE = [
    case("java definition, read by eye, untouched", java_def, {java_def[2]: JAVA_DEF}, {}, "same", row="untied",
         read=[("Client", 5, "class"), ("send", 6, "function"), ("close", 7, "function")], added=["Client", "close"]),
    case("java definition, removed, the read records the rest", java_def, {java_def[2]: JAVA_DEF},
         {java_def[2]: JAVA_DEF.replace("send(", "sent(")}, "unchecked", "removed", row="untied export",
         read=[("Client", 5, "class"), ("sent", 6, "function"), ("close", 7, "function")],
         commit_added=["Client", "close", "sent"]),
    case("java definition, removed, a comment names it", java_def, {java_def[2]: JAVA_DEF},
         {java_def[2]: JAVA_DEF.replace("public Socket send(String url) { return new Socket(url); }",
                                        "/* send(url) went to Mailer */")}, "unchecked", "removed",
         row="untied export", read=[("Client", 5, "class"), ("close", 7, "function")],
         commit_added=["Client", "close"]),
    case("java class recorded, a logger still names it", ("Client", *java_def[1:3], 5), {java_def[2]: JAVA_DEF},
         {java_def[2]: "package com.acme.client;\n\nimport com.acme.client.log.Log;\n\npublic class Mailer {\n"
                       "    Object log = Log.of(Client.class);\n}\n"}, "unchecked", "removed", row="untied export",
         read=[("Mailer", 5, "class")], commit_added=["Mailer"]),
    # The library's own file imports its neighbours, which proves no use, even where the cited line still holds the name
    case("java class recorded, its line now names it for a logger", ("Client", *java_def[1:3], 5),
         {java_def[2]: JAVA_DEF},
         {java_def[2]: "package com.acme.client;\n\nimport com.acme.client.log.Log;\n\n"
                       "final class Mailer { Object log = Log.of(Client.class); }\n"}, "unchecked", "removed",
         row="untied export", read=[("Mailer", 5, "class")], commit_added=["Mailer"]),
    case("java use, read by eye, untouched", gson, {"src/App.java": JAVA}, {}, "named", row="use",
         read=[("App", 5, "class"), ("out", 6, "function")]),
    case("java use, read by eye, the call gone", gson, {"src/App.java": JAVA},
         put({"src/App.java": JAVA}, ("new Gson().toJson(1)", '"1"')), "unchecked", "gone", row="call gone",
         read=[("App", 5, "class"), ("out", 6, "function")]),
    case("kotlin definition, read by eye, untouched", kt_def, {kt_def[2]: KT_DEF}, {}, "same", row="untied",
         read=[("Api", 5, "class"), ("connect", 6, "function"), ("close", 7, "function")], added=["Api", "close"]),
    case("kotlin definition, removed, the read records the rest", kt_def, {kt_def[2]: KT_DEF},
         {kt_def[2]: KT_DEF.replace("fun connect(url: String): Socket = Socket(url)", "// connect went to Net")},
         "unchecked", "removed", row="untied export", read=[("Api", 5, "class"), ("close", 7, "function")],
         commit_added=["Api", "close"]),
    case("kotlin use, read by eye, untouched", kt_use, {"src/Fetch.kt": KT_USE}, {}, "named", row="use",
         read=[("Fetch", 5, "class"), ("get", 6, "function")]),
    case("kotlin use, read by eye, import and call gone", kt_use, {"src/Fetch.kt": KT_USE},
         {"src/Fetch.kt": "package demo\n\nclass Fetch {\n    fun get() = null\n}\n"}, "unchecked", "gone",
         row="guess", read=[("Fetch", 3, "class"), ("get", 4, "function")]),
    case("ruby definition, read by eye, untouched", rb_def, {rb_def[2]: RB_DEF}, {}, "same", row="untied",
         read=[("Client", 3, "class"), ("connect", 4, "function")], added=["Client"]),
    case("ruby definition, removed, the read records the rest", rb_def, {rb_def[2]: RB_DEF},
         {rb_def[2]: RB_DEF.replace("def connect(url)", "def open(url) # was connect")}, "unchecked", "removed",
         row="untied export", read=[("Client", 3, "class"), ("open", 4, "function")],
         commit_added=["Client", "open"]),
    case("ruby definition, removed, its line now names it for an alias", rb_def, {rb_def[2]: RB_DEF},
         {rb_def[2]: "require 'acme/socket'\n\nclass Client\n  alias_method :open, :connect\nend\n"}, "unchecked",
         "removed", row="untied export", read=[("Client", 3, "class")], commit_added=["Client"]),
    case("swift definition, removed, its line now calls it", ("connect", "Acme", "in/Acme/Net/Client.swift", 3),
         {"in/Acme/Net/Client.swift": "import Acme\n\nfunc connect() {}\n"},
         {"in/Acme/Net/Client.swift": "import Acme\n\nlet open = connect\n"}, "unchecked", "removed",
         row="untied export"),
    case("ruby use, read by eye, untouched", rb_use, {"app/fetch.rb": RB_USE}, {}, "named", row="use",
         read=[("Fetch", 3, "class"), ("go", 4, "function")]),
    case("ruby use, read by eye, the call gone", rb_use, {"app/fetch.rb": RB_USE},
         {"app/fetch.rb": RB_USE.replace("HTTParty.get", "HTTParty.head")}, "unchecked", "gone", row="call gone",
         read=[("Fetch", 3, "class"), ("go", 4, "function")]),
    # Rails loads a gem's names with no `require`, so nothing in the file shows a use
    case("ruby use with no require, untouched", rb_use, {"app/fetch.rb": RB_USE.replace("require 'httparty'\n", "\n")},
         {}, "unchecked", read=[("Fetch", 3, "class"), ("go", 4, "function")]),
]


def comment(title: str, cited: tuple, before: str, after: str):
    """A use whose call only a comment names after the edit, in one language."""
    return case(f"{title} call gone, a comment names it", cited, {cited[2]: before}, {cited[2]: after}, "unchecked",
                "gone", row="comment")


CASES = [
    # A use nobody touched, and one that only moved
    case("js use, untouched", cyan, A_JS, {}, "named", row="use"),
    case("js use cited at its import, untouched", ms, A_JS, {}, "named", row="import line"),
    case("py use, untouched", safe_load, A_PY, {}, "named", row="use"),
    case("py use cited at its import, untouched", command, A_PY, {}, "named", row="import line"),
    case("py use under its bare name, untouched", ("safe_load", *safe_load[1:]), A_PY, {}, "named", row="use"),
    case("go use, untouched", gin, {"main.go": GO}, {}, "named", row="use"),
    case("go use under its bare name, untouched", ("Default", *gin[1:]), {"main.go": GO}, {}, "named", row="use"),
    case("rust use, untouched", from_str, {"src/lib.rs": RUST}, {}, "named", row="use"),
    case("java use, untouched", gson, {"src/App.java": JAVA}, {}, "named", row="use"),
    case("js use, two lines down", cyan, A_JS, put(A_JS, ("import ms", "// a\n// b\nimport ms")), "named, line 7",
         row="moved"),
    case("py use, one line down", safe_load, A_PY, put(A_PY, ("import yaml", "import os\nimport yaml")),
         "named, line 8", row="moved"),
    case("a use with no line", ("ms", "ms", "src/a.js", None), A_JS, {}, "named"),
    case("js use in the callback of a dynamic import", ("cyan", "kleur", "src/a.js", 2),
         {"src/a.js": "import('kleur').then((kleur) => {\n  kleur.cyan('x');\n});\n"}, {}, "named"),
    case("js use after an import list over several lines", ("cyan", "kleur", "src/a.js", 6),
         {"src/a.js": "import {\n  cyan,\n  red,\n} from 'kleur';\n\ncyan(red('x'));\n"}, {}, "named"),
    case("js call gone, its import list over several lines", ("cyan", "kleur", "src/a.js", 6),
         {"src/a.js": "import {\n  cyan,\n  red,\n} from 'kleur';\n\ncyan(red('x'));\n"},
         {"src/a.js": "import {\n  cyan,\n  red,\n} from 'kleur';\n\nred('x');\n"}, "unchecked", "gone"),
    case("js call gone, its require list over several lines", ("cyan", "kleur", "src/a.js", 6),
         {"src/a.js": "const {\n  cyan,\n  red,\n} = require('kleur');\n\ncyan(red('x'));\n"},
         {"src/a.js": "const {\n  cyan,\n  red,\n} = require('kleur');\n\nred('x');\n"}, "unchecked", "gone"),
    case("js call in a dynamic import's callback gone", ("cyan", "kleur", "src/a.js", 2),
         {"src/a.js": "import('kleur').then((kleur) => {\n  kleur.cyan('x');\n});\n"},
         {"src/a.js": "import('kleur').then((kleur) => {\n  kleur.red('x');\n});\n"}, "unchecked", "gone"),
    case("the nearest of several lines", cyan,
         {"src/a.js": "import kleur from 'kleur';\n\n\n\nkleur.cyan('x');\n"},
         {"src/a.js": "import kleur from 'kleur';\nkleur.cyan('a');\n\n\n\nkleur.cyan('x');\n\n\nkleur.cyan('b');\n"},
         "named, line 6"),
    # A use that is gone
    case("go call gone, a comment names it", gin, {"main.go": GO},
         put({"main.go": GO}, ("gin.Default()", "gin.New() // not gin.Default")), "unchecked", "gone", row="comment"),
    case("rust call gone, a comment names it", from_str, {"src/lib.rs": RUST},
         put({"src/lib.rs": RUST}, ("serde_json::from_str(text).unwrap()", "Value::Null // not serde_json::from_str")),
         "unchecked", "gone", row="comment"),
    case("rust call by its path gone, the import still names it", ("from_str", "serde_json", "src/lib.rs", 4),
         {"src/lib.rs": "use serde_json::{from_str, Value};\n\npub fn read(text: &str) -> Value {\n"
                        "    serde_json::from_str(text).unwrap()\n}\n"},
         {"src/lib.rs": "use serde_json::{from_str, Value};\n\npub fn read(text: &str) -> Value {\n"
                        "    Value::Null\n}\n"}, "unchecked", "gone"),
    case("py call gone, its import list over several lines", ("command", "click", "app/a.py", 6),
         {"app/a.py": "from click import (\n    command,\n    group,\n)\n\n@command()\ndef main():\n    group()\n"},
         {"app/a.py": "from click import (\n    command,\n    group,\n)\n\n\ndef main():\n    group()\n"},
         "unchecked", "gone"),
    case("js call gone, the callback's list still names it", ("cyan", "kleur", "src/a.js", 2),
         {"src/a.js": "import('kleur').then(({ cyan, red }) => {\n  cyan('x');\n});\n"},
         {"src/a.js": "import('kleur').then(({ cyan, red }) => {\n  red('x');\n});\n"}, "unchecked", "gone"),
    case("js call gone, a longer name begins with it", cyan, A_JS, put(A_JS, ("kleur.cyan(", "kleur.cyanBright(")),
         "unchecked", "gone"),
    case("js call gone", cyan, A_JS, put(A_JS, ("kleur.cyan(ms('5m'))", "ms('5m')")), "unchecked", "gone",
         row="call gone"),
    case("py call gone", safe_load, A_PY, put(A_PY, ("yaml.safe_load('a: 1')", "yaml.dump({})")), "unchecked", "gone",
         row="call gone"),
    case("go call gone", gin, {"main.go": GO}, put({"main.go": GO}, ("gin.Default()", "gin.New()")), "unchecked",
         "gone", row="call gone"),
    case("rust call gone", from_str, {"src/lib.rs": RUST},
         put({"src/lib.rs": RUST}, ("serde_json::from_str(text).unwrap()", "Value::Null")), "unchecked", "gone",
         row="call gone"),
    case("java call gone", gson, {"src/App.java": JAVA},
         put({"src/App.java": JAVA}, ("new Gson().toJson(1)", '"1"')), "unchecked", "gone", row="call gone"),
    case("js import and call gone", ms, A_JS,
         put(A_JS, ("import ms from 'ms';\n", ""), ("ms('5m')", "'5m'")), "gone", row="known"),
    case("py import and call gone, its import name known", safe_load, A_PY,
         put(A_PY, ("import yaml\n", ""), ("yaml.safe_load('a: 1')", "{}")), "gone", row="known"),
    case("py import and call gone, its import name a guess", command, A_PY,
         put(A_PY, ("from click import command\n", ""), ("@command()\n", "")), "unchecked", "gone", row="guess"),
    case("go import and call gone", gin, {"main.go": GO},
         {"main.go": "package main\n\nfunc main() {\n}\n"}, "unchecked", "gone", row="guess"),
    case("js import now a local module", ms, A_JS, put(A_JS, ("from 'ms'", "from './ms.js'")), "unchecked", "gone"),
    case("only its import is left", ("command", "click", "app/a.py", 5), A_PY, put(A_PY, ("@command()\n", "")),
         "unchecked", "gone"),
    case("only a comment names it", cyan, A_JS,
         put(A_JS, ("  return kleur.cyan(ms('5m'));", "  // kleur.cyan\n  return ms('5m');")), "unchecked", "gone",
         row="comment"),
    case("only a docstring names it", safe_load, A_PY,
         put(A_PY, ("    return yaml.safe_load('a: 1')", '    """yaml.safe_load"""')), "unchecked", "gone",
         row="comment"),
    case("another object has a method of that name", ("safe_load", *safe_load[1:]), A_PY,
         put(A_PY, ("yaml.safe_load('a: 1')", "other.safe_load('a: 1')")), "unchecked", "gone"),
    case("the file of a use is gone", cyan, A_JS, {"src/a.js": None}, "gone", row="file gone"),
    case("the file of a go use is gone", gin, {"main.go": GO}, {"main.go": None}, "unchecked", "gone",
         row="other file gone"),
    # The comments of each language, and the strings that look like one
    comment("ts", ("cyan", "kleur", "src/a.ts", 3), "import { cyan } from 'kleur';\n\ncyan('x');\n",
            "import kleur from 'kleur';\n\n/* cyan('x')\n   cyan */ kleur.red('x'); // cyan\n"),
    comment("jsx", ("Button", "acme-ui", "src/a.jsx", 4),
            "import * as ui from 'acme-ui';\n\nexport const A = () => (\n  <ui.Button>x</ui.Button>\n);\n",
            "import * as ui from 'acme-ui';\n\nexport const A = () => (\n  <p>it's {/* ui.Button */} here</p>\n);\n"),
    comment("vue", ("ref", "vue", "src/a.vue", 4),
            "<script setup>\nimport * as vue from 'vue'\n\nconst n = vue.ref(0)\n</script>\n",
            "<script setup>\nimport * as vue from 'vue'\n</script>\n<!-- vue.ref(0)\n  vue.ref -->\n"),
    comment("kotlin", kt_use, KT_USE,
            KT_USE.replace("import okhttp3.OkHttpClient", "import okhttp3.*").replace(
                "OkHttpClient().newCall(null)", "null /* a /* b */ OkHttpClient */ // OkHttpClient")),
    comment("scala", ("Gson", gson[1], "src/A.scala", 5),
            "package demo\n\nimport com.google.gson._\n\nobject A { val j = new Gson() }\n",
            "package demo\n\nimport com.google.gson._\n\nobject A { val j = 1 } // new Gson()\n"),
    comment("java", gson, JAVA.replace("gson.Gson;", "gson.*;"),
            JAVA.replace("gson.Gson;", "gson.*;").replace("new Gson().toJson(1)", '"\\"" /* Gson */')),
    comment("swift", ("AF.request", "Alamofire", "src/a.swift", 3), 'import Alamofire\n\nlet r = AF.request("u")\n',
            'import Alamofire\n\nlet r = "\\(f("u"))" // AF.request("u")\n/* /* x */ AF.request */\n'),
    comment("php", ("Client", "guzzlehttp/guzzle", "src/a.php", 6),
            "<?php\nnamespace Demo;\n\nuse GuzzleHttp\\{Client, Psr7};\n\n$c = new Client();\n",
            "<?php\nnamespace Demo;\n\nuse GuzzleHttp\\Psr7;\n\n#[Attr]\n$c = 'a'; # new Client()\n"
            "// Client ?> <p>it's</p> <?php /* Client */\n"),
    comment("ruby", rb_use, RB_USE, RB_USE.replace("HTTParty.get('/x')", "\"#{x}\" # HTTParty.get('/x')\n=begin\n"
                                                   "HTTParty.get\n=end")),
    case("a call after a template that holds a glob", ("kleur.cyan", "kleur", "src/a.js", 7),
         {"src/a.js": "import kleur from 'kleur';\n\nconst help = `\n  lint src/*.js\n`;\n\nkleur.cyan(help);\n"}, {},
         "named"),
    case("a call inside a template", ("kleur.cyan", "kleur", "src/a.js", 3),
         {"src/a.js": "import kleur from 'kleur';\n\nconst s = `see // ${kleur.cyan(`a ${1} // b`)}`;\n"}, {}, "named"),
    case("a call on a line of JSX with a bare URL", ("Button", "acme-ui", "src/a.jsx", 4),
         {"src/a.jsx": "import { Button } from 'acme-ui';\n\nexport const A = () => (\n"
                       "  <p>see https://example.com <Button>x</Button></p>\n);\n"}, {}, "named"),
    case("a call after a quote no line closes", ("Button", "acme-ui", "src/a.jsx", 5),
         {"src/a.jsx": "import { Button } from 'acme-ui';\n\nexport const A = () => (\n  <p>don't\n"
                       "    <Button>it is</Button></p>\n);\n"}, {}, "named"),
    case("a call after a regular expression that holds a quote", ("ms", "ms", "src/a.js", 4),
         {"src/a.js": "import ms from 'ms';\n\nconst q = /['\"`]\\/*/;\nms('1d'); // '\n"}, {}, "named"),
    case("a call after a heredoc", ("HTTParty.get", "httparty", "app/a.rb", 6),
         {"app/a.rb": "require 'httparty'\n\nq = <<~SQL\n  it's # x\nSQL\nHTTParty.get(q)\n"}, {}, "named"),
    case("an empty file", ("Client", "guzzlehttp/guzzle", "src/a.php", 4),
         {"src/a.php": "<?php\nuse GuzzleHttp\\Client;\n\n$c = new Client();\n"}, {"src/a.php": ""}, "unchecked",
         "gone"),
    case("a call after text outside PHP", ("Client", "guzzlehttp/guzzle", "src/a.php", 4),
         {"src/a.php": "<p>don't</p>\n<?php\nuse GuzzleHttp\\Client;\n$c = new Client(); // it's\n"}, {}, "named"),
    case("a call in a language whose comments nothing tells", ("Gson", gson[1], "src/a.groovy", 3),
         {"src/a.groovy": "import com.google.gson.Gson\n\nnew Gson()\n"}, {}, "unchecked"),
    case("a call in that language gone", ("Gson", gson[1], "src/a.groovy", 3),
         {"src/a.groovy": "import com.google.gson.*\n\nnew Gson()\n"},
         {"src/a.groovy": "import com.google.gson.*\n\n"}, "unchecked", "gone"),
    # What the cited line shows
    case("a dotted name cited at its import, untouched", ("requests.get", "requests", "app/a.py", 1),
         {"app/a.py": "import requests\n\n\ndef go():\n    requests.get('/x')\n"}, {}, "named", row="import line"),
    case("a bare name cited at its import, untouched", ("safe_load", "pyyaml", "app/a.py", 1),
         {"app/a.py": "import yaml\n\n\ndef read(t):\n    return yaml.safe_load(t)\n"}, {}, "named",
         row="import line"),
    case("a bare go name cited at its import, untouched", ("Default", *gin[1:3], 3), {"main.go": GO}, {}, "named",
         row="import line"),
    case("a use cited at its import, which moved", ms, A_JS, put(A_JS, ("import ms", "// a\nimport ms")),
         "named, line 2"),
    case("a call as far from its line as the import", ("cyan", "kleur", "src/a.js", 3),
         {"src/a.js": "import { cyan } from 'kleur';\n\ncyan('x');\n"},
         {"src/a.js": "import { cyan } from 'kleur';\n\n\n\ncyan('x');\n"}, "named, line 5"),
    case("a file that starts with a byte order mark", ms, {"src/a.js": "\ufeff" + JS}, {}, "named"),
    case("a file with Windows line ends", cyan, {"src/a.js": JS.replace("\n", "\r\n")}, {}, "named"),
    case("a call by optional chaining", ("kleur.cyan", "kleur", "src/a.js", 3),
         {"src/a.js": "import kleur from 'kleur';\n\nkleur?.cyan('x');\n"}, {}, "named"),
    # A use no rule can follow
    case("a chained call", ("kleur.bold", "kleur", "src/a.js", 5), put(A_JS, ("kleur.cyan(", "kleur.red().bold(")), {},
         "unchecked", row="hidden"),
    case("an aliased import, cited at the call", ("cyan", "kleur", "src/a.js", 3),
         {"src/a.js": "import { cyan as paint } from 'kleur/colors';\n\npaint('x');\n"}, {}, "unchecked", "named"),
    case("a cited line that never named it", ("kleur.cyan", "kleur", "src/a.js", 4), A_JS, {}, "named, line 5",
         "named"),
    case("a file that is not UTF-8", ms, A_JS, {"src/a.js": "\udcff"}, "unchecked"),
    case("a library its import name does not show", ("send", "acme-sdk", "app/a.py", 4),
         {"app/a.py": "import acme\n\n\nacme.send('x')\n"}, {}, "unchecked"),
    # A definition in a package of the project
    case("py package named by setup.py, export removed, a list still names it",
         ("connect", "liba", "libs/a/core.py", 3),
         {"libs/a/setup.py": "raise SystemExit('never run')\next = Extension(name='liba._fast')\nsetup(\n"
                           "    name='liba',\n)\n",
          "libs/a/core.py": "__all__ = ['connect']\n\n" + CORE_PY},
         {"libs/a/core.py": "__all__ = ['connect']\n\nprint('no connect')\n"}, "removed", row="package export"),
    case("py package named by setup.cfg, export removed", ("connect", "lib-a", "libs/a/core.py", 1),
         {"libs/a/setup.cfg": "[metadata]\nname = lib_a\n", "libs/a/setup.py": "setup()\n",
          "libs/a/core.py": CORE_PY}, {"libs/a/core.py": "X = 1\n"}, "removed", row="package export"),
    case("py package whose pyproject names nothing, named by setup.py", ("connect", "liba", "libs/a/core.py", 1),
         {"libs/a/pyproject.toml": "[build-system]\nrequires = []\n", "libs/a/setup.py": "setup(name=\"liba\")\n",
          "libs/a/core.py": CORE_PY}, {"libs/a/core.py": "X = 1\n"}, "removed", row="package export"),
    case("py package whose setup.py names no literal, export removed", ("connect", "liba", "libs/a/core.py", 1),
         {"libs/a/setup.py": "setup(name=NAME)  # name='liba'\n", "libs/a/core.py": CORE_PY},
         {"libs/a/core.py": "X = 1\n"}, "unchecked", "removed"),
    case("py package, export removed, another file of it called", ("connect", "liba", "libs/a/liba/core.py", 1),
         {"libs/a/pyproject.toml": '[project]\nname = "liba"\n', "libs/a/liba/core.py": CORE_PY},
         {"libs/a/liba/core.py": "import liba.net\n\nliba.net.connect('u')\n"}, "removed", row="package export"),
    case("a use of the package in its own tests, the call gone", ("liba.connect", "liba", "libs/a/tests/test_a.py", 3),
         {"libs/a/pyproject.toml": '[project]\nname = "liba"\n', "libs/a/core.py": CORE_PY,
          "libs/a/tests/test_a.py": "import liba\n\nliba.connect('u')\n"},
         {"libs/a/tests/test_a.py": "import liba\n"}, "unchecked", "gone"),
    case("a use of another library in a package, untouched", ("yaml.safe_load", "pyyaml", "libs/a/core.py", 4),
         {"libs/a/setup.py": "setup(name='liba')\n", "libs/a/core.py":
          "import yaml\n\n\nyaml.safe_load('a')\n"}, {}, "named"),
    case("js package renamed with its folder, the name in its new manifest",
         ("createCore", "@demo/core", "packages/core/src/index.js", 1),
         {"packages/core/package.json": '{"name": "@demo/core"}\n', "packages/core/src/index.js": CORE_JS},
         {"packages/core/package.json": None, "packages/core/src/index.js": None,
          "packages/kernel/package.json": '{"name": "@demo/core"}\n', "packages/kernel/src/index.js": CORE_JS},
         "removed", row="package file"),
    case("go package, file removed", ("NewClient", "example.com/lib", "lib/client.go", 3),
         {"lib/go.mod": "module example.com/lib\n", "lib/client.go": CORE_GO}, {"lib/client.go": None}, "removed",
         row="package file"),
    case("py package, file removed", ("connect", "my-lib", "libs/m/core/api.py", 1),
         {"libs/m/setup.cfg": "[metadata]\nname = my-lib\n", "libs/m/core/api.py": CORE_PY},
         {"libs/m/core/api.py": None}, "removed", row="package file"),
    case("js package, gone with its manifest", ("createCore", "@demo/core", "packages/core/src/index.js", 1),
         {"packages/core/package.json": '{"name": "@demo/core"}\n', "packages/core/src/index.js": CORE_JS},
         {"packages/core/package.json": None, "packages/core/src/index.js": None}, "gone", "removed",
         row="package gone"),
    case("py package, gone with its manifest", ("connect", "liba", "libs/liba/liba/api.py", 1),
         {"libs/liba/pyproject.toml": '[project]\nname = "liba"\n', "libs/liba/liba/api.py": CORE_PY},
         {"libs/liba/pyproject.toml": None, "libs/liba/liba/api.py": None}, "unchecked", "removed",
         row="package gone, like"),
    # Which manifest ties a file to a library
    case("js package in a hidden folder, file removed", ("createCore", "@demo/core", ".kit/core/src/index.js", 1),
         {".kit/core/package.json": '{"name": "@demo/core"}\n', ".kit/core/src/index.js": CORE_JS},
         {".kit/core/src/index.js": None}, "removed", row="package file"),
    case("a py file gone, a js package has the library's name", ("connect", "shared", "app/a.py", 3),
         {"packages/shared/package.json": '{"name": "shared"}\n',
          "app/a.py": "from shared import connect\n\nconnect('x')\n"}, {"app/a.py": None}, "gone", row="file gone"),
    case("a js file gone, the installed copy has a manifest", ms,
         {**A_JS, "node_modules/ms/package.json": '{"name": "ms"}\n'}, {"src/a.js": None}, "gone", row="file gone"),
    case("a use in a package inside the library's own", ("createCore", "@demo/core", "packages/core/plugin/a.js", 3),
         {"packages/core/package.json": '{"name": "@demo/core"}\n',
          "packages/core/plugin/package.json": '{"name": "plugin"}\n',
          "packages/core/plugin/a.js": "import { createCore } from '@demo/core';\n\ncreateCore({});\n"}, {}, "named",
         row="use"),
    case("a use in a script of the library's own package", ("createCore", "@demo/core",
         "packages/core/scripts/a.js", 3),
         {"packages/core/package.json": '{"name": "@demo/core"}\n',
          "packages/core/scripts/a.js": "import { createCore } from '@demo/core';\n\ncreateCore({});\n"}, {}, "named",
         row="use"),
    case("a use in a package whose scoped name ends like the library", ("make", "core", "packages/core/a.js", 3),
         {"packages/core/package.json": '{"name": "@demo/core"}\n',
          "packages/core/a.js": "import { make } from 'core';\n\nmake();\n"}, {}, "named", row="use"),
    case("a use in a module whose path starts like the library's", ("libs.New", "example.com/libs", "lib/main.go", 6),
         {"lib/go.mod": "module example.com/lib\n",
          "lib/main.go": 'package main\n\nimport "example.com/libs"\n\nfunc main() {\n\tlibs.New()\n}\n'}, {},
         "named", row="use"),
    case("a definition in a package's examples, removed", ("make", "@demo/core", "packages/core/examples/make.js", 1),
         {"packages/core/package.json": '{"name": "@demo/core"}\n',
          "packages/core/examples/make.js": "export function make(a) {\n  return a;\n}\n"},
         {"packages/core/examples/make.js": "const a = 1;\n"}, "removed", row="package export"),
    case("py package whose setup.cfg starts with a byte order mark, export removed, a list still names it",
         ("connect", "my-lib", "libs/m/core/api.py", 3),
         {"libs/m/setup.cfg": "\ufeff[metadata]\nname = my-lib\n",
          "libs/m/core/api.py": "__all__ = ['connect']\n\n" + CORE_PY},
         {"libs/m/core/api.py": "__all__ = ['connect']\n"}, "removed", row="package export"),
    case("js use in a file named like the library, import and call gone", ("ms", "ms", "src/ms.js", 1),
         {"src/ms.js": JS}, {"src/ms.js": "export const a = 1;\n"}, "unchecked", "gone"),
    case("a php class recorded, its line now names it, beside an import of its own package",
         ("Client", guzzle[1], "in/http/Client.php", 6),
         {"in/http/Client.php": "<?php\nnamespace GuzzleHttp;\n\nuse GuzzleHttp\\Psr7\\Request;\n\nclass Client {}\n"},
         {"in/http/Client.php": "<?php\nnamespace GuzzleHttp;\n\nuse GuzzleHttp\\Psr7\\Request;\n\n"
                                "$c = Client::class;\n"}, "unchecked", "removed", row="untied export"),
    case("a module recorded, its file gone", ("api", "my-lib", "libs/x/api.py", 1, "module"),
         {"libs/x/api.py": CORE_PY}, {"libs/x/api.py": None}, "gone", "removed"),
    case("a second name of an export, both gone", ("connect_def", "my-lib", "libs/x/api.py", 1),
         {"libs/x/api.py": CORE_PY}, {"libs/x/api.py": "x = 1\n"}, "unchecked", "removed"),
    # Rows that hold the name in another way
    case("a use in a spread", ("ms", "ms", "src/a.js", 3),
         {"src/a.js": "import ms from 'ms';\n\nconst all = [...ms];\n"}, {}, "named", row="use"),
    case("the call gone, another object's name ends like the library's", ("kleur.cyan", "kleur", "src/a.js", 3),
         {"src/a.js": "import kleur from 'kleur';\nkleur.red('x');\nkleur.cyan('x');\n"},
         {"src/a.js": "import kleur from 'kleur';\nkleur.red('x');\nmykleur.cyan('x');\n"}, "unchecked", "gone",
         row="call gone"),
    case("the call gone, its import goes on after a backslash", ("safe_load", "pyyaml", "app/a.py", 4),
         {"app/a.py": "from yaml import \\\n    safe_load\n\nsafe_load('a')\n"},
         {"app/a.py": "from yaml import \\\n    safe_load\n"}, "unchecked", "gone", row="call gone"),
    # Texts whose comments and strings are easily misread
    case("a call after a pattern that holds a slash and a star", ("ms", "ms", "src/a.js", 4),
         {"src/a.js": "import ms from 'ms';\n\nconst re = /[/*]/;\nms('5m');\n"}, {}, "named"),
    case("a call after a template inside a template", ("ms", "ms", "src/a.js", 3),
         {"src/a.js": "import ms from 'ms';\n\nconst s = `${`//x`}`; ms('5m');\n"}, {}, "named"),
    case("a call after a java text block", ("Gson", gson[1], "src/App.java", 9),
         {"src/App.java": 'package demo;\n\nimport com.google.gson.Gson;\n\npublic class App {\n    String s = """\n'
                          '        /* x\n        """;\n    String out() { return new Gson().toJson(1); }\n}\n'}, {},
         "named"),
    case("a call after a php comment that a tag ends", guzzle,
         {"src/a.php": "<?php\nuse GuzzleHttp\\Client;\n\n// a ?><?php $c = new Client();\n"}, {}, "named"),
    case("a call after a php attribute", guzzle,
         {"src/a.php": "<?php\nuse GuzzleHttp\\Client;\n\n#[Pure] fn() => new Client();\n"}, {}, "named"),
    case("a call after a php heredoc", ("Client", guzzle[1], "src/a.php", 7),
         {"src/a.php": "<?php\nuse GuzzleHttp\\Client;\n\n$s = <<<EOT\n/* x\nEOT;\n$c = new Client();\n"}, {},
         "named"),
    case("a ruby call that now stands below __END__", rb_use, {"app/fetch.rb": RB_USE},
         {"app/fetch.rb": "require 'httparty'\n\n__END__\nHTTParty.get('/x')\n"}, "unchecked", "gone",
         row="call gone"),
    case("a call in the code of a ruby heredoc", ("HTTParty.get", "httparty", "app/a.rb", 4),
         {"app/a.rb": "require 'httparty'\n\nq = <<~SQL\n  a # b #{HTTParty.get('/x')}\nSQL\n"}, {}, "named"),
    case("js use in a folder named like the library, import and call gone", ("ms", "ms", "src/ms/a.js", 1),
         {"src/ms/a.js": JS}, {"src/ms/a.js": "export const a = 1;\n"}, "unchecked", "gone"),
    case("rust crate whose authors come before its name, export removed", ("connect", "my-crate", "crates/c/lib.rs", 1),
         {"crates/c/Cargo.toml": '[package]\nauthors = ["a <a@b.c>"]\nname = "my_crate"\n',
          "crates/c/lib.rs": CORE_RUST}, {"crates/c/lib.rs": "mod x {}\n"}, "removed", row="package export"),
    case("a go use beside a function of its last name", ("uuid.New", "github.com/google/uuid", "main.go", 6),
         {"main.go": 'package main\n\nimport "github.com/google/uuid"\n\nfunc New() string {\n'
                     "\treturn uuid.New().String()\n}\n"}, {}, "named", row="use"),
    case("a go use named like a field of a struct", ("gin.Engine", gin[1], "main.go", 6),
         {"main.go": 'package main\n\nimport "github.com/gin-gonic/gin"\n\ntype App struct {\n'
                     "\tEngine *gin.Engine\n}\n"}, {}, "named", row="use"),
    case("a go type in a group", ("Client", "example.com/lib", "in/lib/c.go", 4),
         {"in/lib/c.go": "package lib\n\ntype (\n\tClient struct {\n\t\tURL string\n\t}\n)\n"},
         {"in/lib/c.go": "package lib\n\ntype (\n\tServer struct {\n\t\tClient string\n\t}\n)\n"}, "unchecked",
         "removed", row="untied export"),
    case("js package, untouched", ("createCore", "@demo/core", "packages/core/src/index.js", 1),
         {"packages/core/package.json": '{"name": "@demo/core"}\n', "packages/core/src/index.js": CORE_JS}, {}, "same",
         row="package"),
    case("js package, export removed", ("createCore", "@demo/core", "packages/core/src/index.js", 1),
         {"packages/core/package.json": '{"name": "@demo/core"}\n', "packages/core/src/index.js": CORE_JS},
         {"packages/core/src/index.js": "export const x = 1;\n"}, "removed", added=["x"], row="package export"),
    case("js package, file removed", ("createCore", "@demo/core", "packages/core/src/index.js", 1),
         {"packages/core/package.json": '{"name": "@demo/core"}\n', "packages/core/src/index.js": CORE_JS},
         {"packages/core/src/index.js": None}, "removed", row="package file"),
    case("py package, untouched", ("connect", "liba", "libs/liba/liba/api.py", 1),
         {"libs/liba/pyproject.toml": '[project]\nname = "liba"\n', "libs/liba/liba/api.py": CORE_PY}, {}, "same",
         row="package"),
    case("py package, export removed", ("connect", "liba", "libs/liba/liba/api.py", 1),
         {"libs/liba/pyproject.toml": '[project]\nname = "liba"\n', "libs/liba/liba/api.py": CORE_PY},
         {"libs/liba/liba/api.py": "import liba\n"}, "removed", row="package export"),
    case("py package whose folder has another name, export removed", ("connect", "my-lib", "libs/m/core/api.py", 1),
         {"libs/m/pyproject.toml": '[project]\nname = "my-lib"\n', "libs/m/core/api.py": CORE_PY},
         {"libs/m/core/api.py": "X = 1\n"}, "removed", row="package export"),
    case("go package, untouched", ("NewClient", "example.com/lib", "lib/client.go", 3),
         {"lib/go.mod": "module example.com/lib\n", "lib/client.go": CORE_GO}, {}, "same", row="package"),
    case("go package, export removed", ("NewClient", "example.com/lib", "lib/client.go", 3),
         {"lib/go.mod": "module example.com/lib\n", "lib/client.go": CORE_GO}, {"lib/client.go": "package lib\n"},
         "removed", row="package export"),
    case("go package of a module, export removed", ("NewClient", "example.com/lib/http", "lib/http/client.go", 3),
         {"lib/go.mod": "module example.com/lib\n", "lib/http/client.go": CORE_GO},
         {"lib/http/client.go": "package lib\n"}, "removed"),
    case("a go use of another package of the same module, untouched",
         ("client.New", "example.com/demo/client", "main.go", 6),
         {"main.go": 'package main\n\nimport "example.com/demo/client"\n\nfunc main() {\n\tclient.New()\n}\n'}, {},
         "named"),
    case("a go file of another package of the same module, gone",
         ("client.New", "example.com/demo/client", "main.go", 6),
         {"main.go": 'package main\n\nimport "example.com/demo/client"\n\nfunc main() {\n\tclient.New()\n}\n'},
         {"main.go": None}, "unchecked", "gone"),
    case("go file with no manifest of its library, untouched", ("NewClient", "example.com/lib", "in/lib/client.go", 3),
         {"in/lib/client.go": CORE_GO}, {}, "same", row="untied"),
    case("go file with no manifest of its library, export removed",
         ("NewClient", "example.com/lib", "in/lib/client.go", 3),
         {"in/lib/client.go": CORE_GO}, {"in/lib/client.go": "package lib\n"}, "unchecked", "removed",
         row="untied export"),
    case("go constant in a group, removed with no manifest of its library",
         ("MaxSize", "example.com/lib", "in/lib/size.go", 4),
         {"in/lib/size.go": "package lib\n\nconst (\n\tMaxSize = 10\n)\n"}, {"in/lib/size.go": "package lib\n"},
         "unchecked", "removed"),
    case("a call of the go package in its own examples",
         ("lib.NewClient", "example.com/lib", "lib/examples/main.go", 6),
         {"lib/go.mod": "module example.com/lib\n", "lib/client.go": CORE_GO, "lib/examples/main.go":
          'package main\n\nimport lib "example.com/lib"\n\nfunc main() {\n\tlib.NewClient("u")\n}\n'}, {}, "named"),
    case("rust crate, untouched", ("connect", "my-crate", "crates/c/src/lib.rs", 1),
         {"crates/c/Cargo.toml": '[package]\nname = "my-crate"\n', "crates/c/src/lib.rs": CORE_RUST}, {}, "same",
         row="package"),
    case("rust crate, export removed", ("connect", "my-crate", "crates/c/src/lib.rs", 1),
         {"crates/c/Cargo.toml": '[package]\nname = "my-crate"\n', "crates/c/src/lib.rs": CORE_RUST},
         {"crates/c/src/lib.rs": "mod x {}\n"}, "removed", row="package export"),
    case("rust file with no manifest of its library, export removed", ("connect", "other", "src/copied.rs", 1),
         {"src/copied.rs": CORE_RUST}, {"src/copied.rs": "mod x {}\n"}, "unchecked", "removed", row="untied export"),
    case("rust function of a type, removed with no manifest of its library",
         ("Client::new", "other", "src/copied.rs", 4),
         {"src/copied.rs": "pub struct Client;\n\nimpl Client {\n    pub fn new() -> Self { Client }\n}\n"},
         {"src/copied.rs": "pub struct Client;\n"}, "unchecked", "removed"),
    case("java class, removed", ("Client", "lib:lib", "lib/Client.java", 3), {"lib/Client.java": CORE_JAVA},
         {"lib/Client.java": "package lib;\n"}, "unchecked", "removed", row="untied export"),
    *BY_EYE,
    # A definition in an installed copy
    case("npm copy, untouched", ("init", "kleur", "node_modules/kleur/index.mjs", 1),
         {"node_modules/kleur/index.mjs": "export function init(a) {\n  return a;\n}\n"}, {}, "same"),
    case("npm copy, export removed", ("init", "kleur", "node_modules/kleur/index.mjs", 1),
         {"node_modules/kleur/index.mjs": "export function init(a) {\n  return a;\n}\n"},
         {"node_modules/kleur/index.mjs": "export function setup(a) {\n  return a;\n}\n"}, "removed", added=["setup"],
         row="install"),
    case("npm copy, file removed", ("init", "kleur", "node_modules/kleur/index.mjs", 1),
         {"node_modules/kleur/index.mjs": "export function init(a) {\n  return a;\n}\n"},
         {"node_modules/kleur/index.mjs": None}, "removed"),
    case("site-packages with no RECORD, export removed", ("connect", "click", f"{SITE}/click/core.py", 1),
         {f"{SITE}/click/core.py": CORE_PY}, {f"{SITE}/click/core.py": "X = 1\n"}, "removed", row="install"),
    case("a RECORD that lists the file, untouched", ("connect", "click", "libs/click/core.py", 1),
         {"libs/click/core.py": CORE_PY, "libs/click-8.1.7.dist-info/RECORD": RECORD}, {}, "same"),
    case("a RECORD that lists the file, export removed", ("connect", "click", "libs/click/core.py", 1),
         {"libs/click/core.py": CORE_PY, "libs/click-8.1.7.dist-info/RECORD": RECORD},
         {"libs/click/core.py": "X = 1\n"}, "removed", row="record"),
    case("a RECORD that lists a module of one file, export removed", ("ensure", "six", "libs/six.py", 1),
         {"libs/six.py": "def ensure(s):\n    return s\n", "libs/six-1.16.0.dist-info/RECORD": "six.py,sha256=x,1\n"},
         {"libs/six.py": "X = 1\n"}, "removed"),
    case("an upgrade that dropped the file, now gone", ("connect", "click", "libs/click/old.py", 1),
         {"libs/click/old.py": CORE_PY, "libs/click-8.1.7.dist-info/RECORD": RECORD + "click/old.py,,\n"},
         {"libs/click/old.py": None, "libs/click-8.1.7.dist-info/RECORD": None,
          "libs/click-8.2.0.dist-info/RECORD": RECORD}, "removed", row="dropped"),
    case("an upgrade that dropped the file, left behind", ("connect", "click", "libs/click/old.py", 1),
         {"libs/click/old.py": CORE_PY, "libs/click-8.1.7.dist-info/RECORD": RECORD + "click/old.py,,\n"},
         {"libs/click-8.1.7.dist-info/RECORD": None, "libs/click-8.2.0.dist-info/RECORD": RECORD}, "same", row="left"),
    case("a copy with no install record, untouched", ("connect", "pyyaml", "libs/yaml/api.py", 1),
         {"libs/yaml/api.py": CORE_PY}, {}, "same"),
    case("a copy with no install record, export removed", ("connect", "pyyaml", "libs/yaml/api.py", 1),
         {"libs/yaml/api.py": CORE_PY}, {"libs/yaml/api.py": "X = 1\n"}, "unchecked", "removed", row="vendored"),
    case("an uninstalled copy, its RECORD gone too", ("echo", "click", "libs/click/utils.py", 1),
         {"libs/click/utils.py": "def echo(m):\n    print(m)\n", "libs/click-8.1.7.dist-info/RECORD":
          RECORD + "click/utils.py,,\n"},
         {"libs/click/utils.py": None, "libs/click-8.1.7.dist-info/RECORD": None}, "unchecked", "removed",
         row="uninstalled"),
    case("a copy with no install record that imports itself, export removed, a list still names it",
         ("connect", "pyyaml", "libs/yaml/api.py", 4),
         {"libs/yaml/api.py": "import yaml.reader\n\n__all__ = ['connect']\n" + CORE_PY},
         {"libs/yaml/api.py": "import yaml.reader\n\n__all__ = ['connect']\n"}, "unchecked", "removed",
         row="vendored"),
    case("a use by a star import, untouched", ("safe_load", "pyyaml", "app/a.py", 3),
         {"app/a.py": "from yaml import *\n\nsafe_load('a')\n"}, {}, "named", row="use"),
    case("a use by a star import, one line down", ("safe_load", "pyyaml", "app/a.py", 3),
         {"app/a.py": "from yaml import *\n\nsafe_load('a')\n"},
         {"app/a.py": "from yaml import *\n\n\nsafe_load('a')\n"}, "unchecked", "named, line 4"),
    # A project file that defines the name of the library export it calls
    *(case(f"a wrapper on one line, {title} renamed", ("get", library, file, 3), {file: head + before},
           {file: head + before.replace("get(url)", "fetchIt(url)", 1).replace("get = ", "fetchIt = ", 1)}, "unchecked",
           "removed", row="wrapper gone", commit_added=[] if "lambda" in title else ["fetchIt"])
      for title, library, file, head, before in (
          ("a js function", "axios", "src/w.js", "import axios from 'axios';\n\n",
           "export function get(url) { return axios.get(url); }\n"),
          ("a js arrow", "axios", "src/w.js", "import axios from 'axios';\n\n",
           "export const get = (url) => axios.get(url);\n"),
          ("a py function", "requests", "app/w.py", "import requests\n\n", "def get(url): return requests.get(url)\n"),
          ("a py lambda", "requests", "app/w.py", "import requests\n\n", "get = lambda url: requests.get(url)\n"))),
    case("a wrapper moved to another module, its name imported from there", ("get", "axios", "src/w.js", 4),
         {"src/w.js": "import axios from 'axios';\n\n\nexport function get(u) {\n  return axios.get(u);\n}\n"},
         {"src/w.js": "import axios from 'axios';\nimport { get } from './http.js';\n\n"
                      "get('/x') || axios.post('/y');\n"},
         "unchecked", "removed", row="wrapper gone"),
    case("a wrapper gone, a call of its name left", ("get", "requests", "app/w.py", 4),
         {"app/w.py": "import requests\n\n\ndef get(url):\n    return requests.get(url)\n\n\nget('/x')\n"},
         {"app/w.py": "import requests\n\n\nget('/x')\nrequests.post('/x')\n\nget('/y')\n".replace(
             "\nget('/x')\n", "\n")}, "unchecked", "removed", row="wrapper gone"),
    case("a wrapper gone, its line now holds the library's call", ("get", "requests", "app/w.py", 4),
         {"app/w.py": "import requests\n\n\ndef get(url):\n    return requests.get(url)\n"},
         {"app/w.py": "import requests\n\n\nrequests.get('/x')\n"}, "named", "removed", row="wrapper gone, line"),
    case("a wrapper with the library's name, untouched", ("get", "axios", "src/w.js", 3),
         {"src/w.js": "import * as axios from 'axios';\n\nexport function get(u) {\n  return axios.get(u);\n}\n"}, {},
         "same", row="wrapper"),
    case("a wrapper with the library's name, gone while the library's is called", ("get", "axios", "src/w.js", 3),
         {"src/w.js": "import * as axios from 'axios';\n\nexport function get(u) {\n  return axios.get(u);\n}\n"},
         {"src/w.js": "import * as axios from 'axios';\n\nexport const x = 1;\naxios.get('/x');\n"}, "unchecked",
         "removed", commit_added=["x"], row="wrapper gone"),
    # which no text can tell from a call recorded under its bare name that moved: only the commit can
    case("a call recorded under its bare name, one line down", ("safe_load", "pyyaml", "app/a.py", 3),
         {"app/a.py": "import yaml\n\nyaml.safe_load('a: 1')\n"},
         {"app/a.py": "import yaml\n\n\nyaml.safe_load('a: 1')\n"}, "unchecked", "named, line 4", row="bare moved"),
    case("a call of an imported name, one line down", ("cyan", "kleur", "src/a.js", 3),
         {"src/a.js": "import { cyan } from 'kleur';\n\ncyan('x');\n"},
         {"src/a.js": "import { cyan } from 'kleur';\n\n\ncyan('x');\n"}, "named, line 4"),
]


@real_run
@pytest.mark.parametrize("commit", [False, True], ids=["no commit", "commit"])
@pytest.mark.parametrize("cited, files, after, bare, with_commit, how", CASES)
def test_what_an_audit_says_of_one_record(tmp_path, cited, files, after, bare, with_commit, how, commit):
    root = tmp_path / "proj"
    _write(root, {**APP, **files})
    sha = _commit(root) if commit else None
    for name, text in after.items():
        if text is None:
            (root / name).unlink()
        else:
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).write_bytes(text.encode("utf-8", "surrogateescape"))
    read = [{"name": name, "file": cited[2], "line": line, "type": kind} for name, line, kind in how.get("read", ())]
    result = audit(root, stack_map([record(*cited)], sha), details=([cited[2]] if read else [], read))
    expected = with_commit if commit else bare
    assert verdict(result, cited[0]) == expected, json.dumps(result["snapshot"].get("uses"), indent=1)
    # The project's own functions are no exports of a library, and the score follows the verdict.
    added = how.get("commit_added" if commit and "commit_added" in how else "added", [])
    assert sorted(item["name"] for item in result["diff"]["added"]) == added
    word = expected.partition(",")[0]
    score = {"removed": "CRITICAL", "gone": "SIGNIFICANT"}.get(
        word, "SIGNIFICANT" if added else "MINOR" if "line" in expected else "CLEAN")
    assert result["severity"]["drift_score"] == score
    # What nothing settles is listed with its reason, never silent.
    assert (word == "unchecked") == ("### Records Not Checked (1)" in result["structural"])


def test_every_row_of_the_table_has_one_answer():
    """ROWS is the pull request's table: each row is held by a case, and the cases of one row agree."""
    held: dict[str, set] = {}
    for param in CASES:
        _, _, _, bare, with_commit, how = param.values
        if "row" in how:
            held.setdefault(how["row"], set()).add((bare.partition(" ")[0], with_commit.partition(" ")[0]))
    assert set(held) == set(ROWS)
    assert {row: answers for row, answers in held.items() if len(answers) != 1} == {}


@real_run
def test_a_record_label_changes_nothing(tmp_path):
    """A stack built since #1490 labels a record read from a use `T1-low`, an older one `T1`: both are uses."""
    for low in (False, True):
        root = tmp_path / str(low)
        _write(root, {**APP, "src/a.js": JS})
        result = audit(root, stack_map([record(*cyan, low=low), record(*ms, low=low)]))
        assert [verdict(result, name) for name in ("kleur.cyan", "ms")] == ["named", "named"]
        assert result["severity"]["drift_score"] == "CLEAN"


@real_run
def test_the_accept_runs_stack_is_clean_and_says_what_it_checked(tmp_path):
    """Ten records of a real map, each cited where the project uses the library. Audit called every one removed, and
    the project's six functions added: CRITICAL, on a project nobody had touched."""
    held = json.loads((FIXTURES / "accept-run.json").read_text(encoding="utf-8"))
    root = tmp_path / "proj"
    _write(root, held["files"])
    result = audit(root, held["provenance"])
    names = [entry["export_name"] for entry in held["provenance"]["entries"]]
    assert len(names) == 10
    assert {name: verdict(result, name) for name in names} == {
        name: "unchecked" if name == "kleur.bold" else "named" for name in names}  # `kleur.red().bold(...)`
    assert (result["severity"]["drift_score"], result["severity"]["findings"]) == ("CLEAN", [])
    assert result["diff"]["summary"] | {"uses_named": 9, "uses_gone": 0, "uses_unchecked": 1} == {
        key: {"uses_named": 9, "uses_unchecked": 1}.get(key, 0) for key in result["diff"]["summary"]}
    assert result["snapshot"]["unchecked"] == [], "nothing is left to read by eye"
    assert result["snapshot"]["files_by_status"]["use-checked"] == 4 and result["snapshot"]["complete"] is True
    assert result["snapshot"]["warnings"] == [
        "1 record of the stack's map could not be checked (a use of a library or a definition), so step 3 lists it "
        "under Records Not Checked, neither gone nor still named: kleur.bold (src/log.js: the file does not name it, "
        "and the source at the map's commit cannot be read)"]
    shown = result["structural"]
    assert ("**Uses of the libraries:** 9 records of the map are uses of a library in the project's own code: 9 still "
            "named in the cited file, 0 gone. A use is checked by name in the file the map cites, not by its signature "
            "or the library's version. 1 more record is not checked (a use or a definition): neither drift nor known "
            "to be unchanged.") in shown
    assert ("### Records Not Checked (1)\n\n| Record | Cited At | Why |\n|--------|----------|-----|\n"
            "| kleur: `kleur.bold` |") in shown
    assert "### Uses Gone" not in shown and "| kleur | 0 | 0 | 0 | 0 | 6 | 0 | 1 |" in shown


@real_run
def test_a_gone_use_is_one_medium_finding_and_one_row(tmp_path):
    root = tmp_path / "proj"
    _write(root, {**APP, "src/a.js": JS})
    provenance = stack_map([record(*cyan), record(*ms)])
    (root / "src/a.js").write_text("import kleur from 'kleur';\n\nkleur.cyan('x');\n", encoding="utf-8")
    result = audit(root, provenance)
    gone, moved = sorted(result["severity"]["findings"], key=lambda finding: finding["severity"] != "MEDIUM")
    assert (gone["severity"], gone["type"], gone["category"], gone["name"], gone["source_library"], gone["file"],
            gone["line"], gone["detail"]) == ("MEDIUM", "removed", "use", "ms", "ms", "src/a.js", 1,
                                              "use gone: the file does not import ms")
    assert "category_choices" not in gone, "nothing is left to judgment"
    assert (moved["severity"], moved["name"], moved["detail"]) == ("LOW", "kleur.cyan", "line 5 -> 3")
    assert ("### Uses Gone (1)\n\n| Use | Cited At | What the File Shows | Confidence |\n"
            "|-----|----------|---------------------|------------|\n"
            "| ms: `ms` | `src/a.js:1` | the file does not import ms | T1 |") in result["structural"]
    assert "| Uses gone | 1 |\n| **Total Drift Items** | 2 |" in result["structural"]
    assert "ms: `ms`" in result["graded"]
    summary = result["diff"]["summary"]
    assert [group["summary"]["uses_gone"] for group in result["diff"]["groups"]] == [0, 1]
    assert (summary["changed"], summary["unchanged"], summary["removed"]) == (1, 0, 0)


@real_run
def test_a_file_that_defines_one_library_and_uses_another(tmp_path):
    """The library's own new export stays an added one; the project's new function in a file that only uses does not."""
    root = tmp_path / "proj"
    core = "import ms from 'ms';\n\nexport function createCore(o) {\n  return ms(o);\n}\n"
    _write(root, {**APP, "packages/core/package.json": '{"name": "@demo/core"}\n', "packages/core/src/i.js": core,
                  "src/a.js": JS})
    # ms first: the file's exports belong to the library that defines them, whatever entry names the file first
    entries = [record("ms", "ms", "packages/core/src/i.js", 1), record(*ms),
               record("createCore", "@demo/core", "packages/core/src/i.js", 3)]
    for name in ("packages/core/src/i.js", "src/a.js"):
        with (root / name).open("a", encoding="utf-8") as handle:
            handle.write("\nexport function fresh() {\n  return 1;\n}\n")
    result = audit(root, stack_map(entries))
    assert verdict(result, "createCore") == "same" and result["diff"]["removed"] == []
    assert [(item["name"], item["file"], item["source_library"]) for item in result["diff"]["added"]] == [
        ("fresh", "packages/core/src/i.js", "@demo/core")]
    assert {f["file"]: (f["status"], f["exports"]) for f in result["snapshot"]["files"]} == {
        "packages/core/src/i.js": ("extracted", 2), "src/a.js": ("use-checked", 0)}


@real_run
def test_a_go_package_that_uses_another_library_keeps_its_exports(tmp_path):
    root = tmp_path / "proj"
    text = ('package lib\n\nimport "github.com/gin-gonic/gin"\n\nfunc NewClient() { gin.Default() }\n\n'
            "func Fresh() {}\n")
    _write(root, {**APP, "lib/go.mod": "module example.com/lib\n", "lib/client.go": text})
    result = audit(root, stack_map([record("NewClient", "example.com/lib", "lib/client.go", 5),
                                    record("gin.Default", "github.com/gin-gonic/gin", "lib/client.go", 5)]))
    assert [verdict(result, name) for name in ("NewClient", "gin.Default")] == ["same", "named"]
    assert [(item["name"], item["source_library"]) for item in result["diff"]["added"]] == [
        ("Fresh", "example.com/lib")]


def test_a_go_use_is_not_left_to_be_read_by_eye(tmp_path):
    root = tmp_path / "proj"
    _write(root, {**APP, "main.go": GO})
    snapshot = snapshots.build(root, "Quick", "t", stack_map([record(*gin)]), None, ["main.go"], [])
    assert snapshot["unchecked"] == [] and [use["state"] for use in snapshot["uses"]] == ["still-named"]


def test_a_declaration_no_recipe_finds_is_left_to_the_read_as_before(tmp_path):
    """No recipe finds a Rust struct, so step 2 reads for it by eye. The file declares it: it is no use, nor is it
    said to be unchecked."""
    root = tmp_path / "proj"
    _write(root, {**APP, "src/copied.rs": "pub struct Client;\n"})
    snapshot = snapshots.build(root, "Quick", "t", stack_map([record("Client", "other", "src/copied.rs", 1)]), None,
                               ["src/copied.rs"], [])
    assert "uses" not in snapshot and [item["name"] for item in snapshot["unchecked"]] == ["Client"]


def test_an_import_of_a_type_declares_nothing(tmp_path):
    """`import type Config` reads like `type Config`, in a file no recipe has read."""
    root = tmp_path / "proj"
    _write(root, {**APP, "src/a.ts": "import type Config from 'acme';\n\nexport const c: Config = {};\n"})
    provenance = stack_map([record("Config", "acme", "src/a.ts", 1, "type")])
    snapshot = snapshots.build(root, "Quick", "t", provenance, None, [], [])
    assert [use["state"] for use in snapshot["uses"]] == ["still-named"]


def test_an_entry_the_snapshot_holds_under_its_public_name_is_a_definition(tmp_path):
    root = tmp_path / "proj"
    _write(root, {**APP, "src/i.js": "import { impl } from 'acme';\nexport { impl as Public };\n"})
    provenance = stack_map([{**record("impl", "acme", "src/i.js", 1), "reexported_as": "Public"}])
    details = (["src/i.js"], [{"name": "Public", "file": "src/i.js", "line": 1, "type": "function"}])
    result = audit(root, provenance, "Quick", details)
    assert "uses" not in result["snapshot"]
    assert result["severity"]["drift_score"] == "CLEAN" and result["diff"]["summary"]["unchanged"] == 1


def test_a_gap_of_a_project_file_is_not_read_by_eye(tmp_path):
    """An entry point of the project exports a name no recipe finds: it is no export of the library the file uses."""
    root = tmp_path / "proj"
    _write(root, {**APP, "src/a.js": JS})
    gap = {"name": "paint", "file": "src/a.js", "line": 4, "entry": "src/a.js"}
    ran = {"status": "ok", "exports": [], "file_issues": [], "recipes": [], "truncated": False,
           "entry_point_diff": {"extraction_gaps": [gap]}}
    assert snapshots.build(root, "Forge", "t", {**stack_map([record(*cyan)]), "skill_type": "single"}, ran, [], [])[
        "extraction_gaps"] == [gap], "a single skill's is"
    assert snapshots.build(root, "Forge", "t", stack_map([record(*cyan)]), ran, [], [])["extraction_gaps"] == []


@real_run
def test_a_use_the_map_cites_twice_is_compared_at_its_first_line(tmp_path):
    root = tmp_path / "proj"
    _write(root, {**APP, "src/a.js": JS})
    for entries in ([record(*cyan), record(*cyan[:3], 9)], [record(*cyan[:3], 9), record(*cyan)]):
        result = audit(root, stack_map(entries))
        assert (verdict(result, "kleur.cyan"), result["diff"]["summary"]["uses_named"]) == ("named", 1)
        assert [use["recorded_line"] for use in result["snapshot"]["uses"]] == [5]


@real_run
def test_a_file_with_one_definition_keeps_all_its_exports(tmp_path):
    """A project file defines `get` and uses `axios.post`: `get` is compared, so `main` is a new export as before."""
    root = tmp_path / "proj"
    _write(root, {**APP, "src/w.js": (
        "import axios from 'axios';\n\nexport function get(u) {\n  return axios.get(u);\n}\n\n"
        "export function main() {\n  return axios.post('/x');\n}\n")})
    result = audit(root, stack_map([record("get", "axios", "src/w.js", 3),
                                    record("axios.post", "axios", "src/w.js", 8)]))
    assert [verdict(result, name) for name in ("get", "axios.post")] == ["same", "named"]
    assert [(item["name"], item["source_library"]) for item in result["diff"]["added"]] == [("main", "axios")]
    assert [(f["status"], f["exports"]) for f in result["snapshot"]["files"]] == [("extracted", 2)]


def test_quick_tier_reads_no_file_of_the_project_by_eye(tmp_path):
    """With no recipe runner every file is read by eye; one that only uses cite holds nothing to read for."""
    root = tmp_path / "proj"
    _write(root, {**APP, "src/a.js": JS, "app/b.py": "import acme\n\nacme.send('x')\n",
                  "lib/go.mod": "module x.y/lib\n", "lib/client.go": CORE_GO,
                  "packages/core/package.json": '{"name": "@demo/core"}\n',
                  "packages/core/i.js": CORE_JS})
    entries = [record(*cyan), record("send", "acme-sdk", "app/b.py", 3),
               record("NewClient", "x.y/lib", "lib/client.go", 3),
               record("createCore", "@demo/core", "packages/core/i.js", 1)]
    result = audit(root, stack_map(entries), "Quick")
    status = {f["file"]: f["status"] for f in result["snapshot"]["files"]}
    # acme-sdk's import name is a guess, so nothing in b.py shows a use before someone reads it
    assert status == {"src/a.js": "use-checked", "app/b.py": "unread", "lib/client.go": "unread",
                      "packages/core/i.js": "unread"}
    assert result["snapshot"]["complete"] is False
    read = (["app/b.py", "lib/client.go", "packages/core/i.js"], [
        {"name": "NewClient", "file": "lib/client.go", "line": 3, "type": "function"},
        {"name": "createCore", "file": "packages/core/i.js", "line": 1, "type": "function"}])
    result = audit(root, stack_map(entries), "Quick", read)
    assert result["snapshot"]["complete"] is True and result["severity"]["drift_score"] == "CLEAN"
    assert [verdict(result, name) for name in ("kleur.cyan", "send", "NewClient", "createCore")] == [
        "named", "unchecked", "same", "same"]


@real_run
def test_what_nothing_settles_is_read_by_eye_and_is_a_definition_once_found(tmp_path):
    root = tmp_path / "proj"
    _write(root, {**APP, "lib/Client.java": CORE_JAVA.replace("send(String url)", "sent(String url)")})
    provenance = stack_map([record("send", "lib:lib", "lib/Client.java", 4)])
    result = audit(root, provenance, details=(["lib/Client.java"], []))
    assert [item["name"] for item in result["snapshot"]["unchecked"]] == ["send"], "step 2 reads it"
    assert verdict(result, "send") == "unchecked"
    assert not any("may report" in warning for warning in result["snapshot"]["warnings"])
    found = (["lib/Client.java"], [{"name": "send", "file": "lib/Client.java", "line": 4, "type": "function"}])
    assert verdict(audit(root, provenance, details=found), "send") == "same"


# --------------------------------------------------------------------------
# The commit
# --------------------------------------------------------------------------


@pytest.mark.parametrize("recorded, state", [
    (lambda sha: sha, "gone"),
    (lambda sha: {"other": "0" * 40, "demo": sha}, "gone"),
    (lambda sha: {"demo": sha[:12]}, "gone"),
    (lambda sha: {"demo": "0" * 40}, "unchecked"),
    (lambda sha: {"demo": "HEAD"}, "unchecked"),
    (lambda sha: {"demo": 7}, "unchecked"),
    (lambda sha: None, "unchecked"),
], ids=["one commit", "one per repository", "a short one", "not in this repository", "a name git knows",
        "no string", "none"])
def test_the_commit_is_looked_for_in_the_projects_own_repository(tmp_path, recorded, state):
    """The project may lie in a folder of its repository, as a stack's root does in a monorepo."""
    root = tmp_path / "mono" / "apps" / "web"
    _write(root, {"src/a.js": JS})
    sha = _commit(tmp_path / "mono")
    _write(root, {"src/a.js": JS.replace("kleur.cyan(ms('5m'))", "ms('5m')")})
    provenance = {**stack_map([record(*cyan)]), "source_commit": recorded(sha)}
    (use,) = snapshots.build(root, "Quick", "t", provenance, None, [], [])["uses"]
    assert use["state"] == state


def test_an_edit_no_commit_shows_proves_nothing(tmp_path):
    """The map was built from a tree with an uncommitted call: at the commit the file does not name it either."""
    root = tmp_path / "proj"
    before = JS.replace("kleur.cyan(ms('5m'))", "ms('5m')")
    _write(root, {"src/a.js": before})
    provenance = stack_map([record(*cyan)], _commit(root))
    (use,) = snapshots.build(root, "Quick", "t", provenance, None, [], [])["uses"]
    assert (use["state"], use["reason"]) == ("unchecked", "the file does not name it, nor did it at the map's commit")


@real_run
def test_each_file_is_read_at_the_commit_from_its_own_part_of_gits_answer(tmp_path):
    """One git call gives the texts of all the cited files, one after the other, and says which ones it lacks."""
    root, calls = tmp_path / "proj", ("cyan", "red", "bold")
    texts = {f"src/{name}.js": f"import kleur from 'kleur';\n\nkleur.{name}('x');\n" for name in calls}
    _write(root, {**APP, **texts})
    sha = _commit(root)
    _write(root, {file: "import kleur from 'kleur';\n\nkleur.dim('x');\n" for file in (*texts, "src/a.js")})
    entries = [record(f"kleur.{name}", "kleur", f"src/{name}.js", 3) for name in calls]
    result = audit(root, stack_map([*entries, record("kleur.blue", "kleur", "src/a.js", 3)], sha))
    assert [verdict(result, f"kleur.{name}") for name in (*calls, "blue")] == ["gone", "gone", "gone", "unchecked"]


def test_all_calls_of_git_share_one_time_limit(tmp_path, monkeypatch):
    """A stack's map may name fifteen libraries' commits, and git may hang: one call asks for all of them, one reads all
    the files, and the second has only what the first left of the time."""
    root = tmp_path / "proj"
    _write(root, {"src/a.js": JS, "app/a.py": PY})
    commits = {f"lib{n}": f"{n:040x}" for n in range(15)} | {"demo": _commit(root)}
    asked, clock, run = [], [100.0], subprocess.run

    def slow(command, *args, **how):
        asked.append((command[-2:], how["timeout"]))
        clock[0] += 25
        return run(command, *args, **{**how, "timeout": 60})

    monkeypatch.setattr(snapshots.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(snapshots.subprocess, "run", slow)
    provenance = {**stack_map([record(*cyan), record(*ms), record(*safe_load)]), "source_commit": commits}
    uses, _ = snapshots._uses(provenance, root, [root], set(), set())
    assert [use["state"] for use in uses] == ["still-named"] * 3
    assert asked == [(["cat-file", "--batch-check"], snapshots.BLOB_TIMEOUT),
                     (["cat-file", "--batch"], snapshots.BLOB_TIMEOUT - 25)]

    def hangs(command, *args, **how):
        raise subprocess.TimeoutExpired(command, how["timeout"])

    monkeypatch.setattr(snapshots.subprocess, "run", hangs)
    _write(root, {"src/a.js": "import kleur from 'kleur';\n"})
    uses, _ = snapshots._uses(provenance, root, [root], set(), set())
    assert {use["name"]: use["state"] for use in uses}["kleur.cyan"] == "unchecked"


# --------------------------------------------------------------------------
# Reading the files
# --------------------------------------------------------------------------


@pytest.mark.parametrize("file, text, name, may", [
    ("a.js", "exports.make = function () {};", "make", True), ("a.js", "A.make = () => 1;", "A.make", True),
    ("a.py", "from x import y as make", "make", True), ("a.py", "class A:\n    b = 1\n\nA.make = 1", "A.make", True),
    ("a.js", "export default (a) => 1;", "default", True), ("a.js", "module.exports = 1;", "default", False),
    ("a.js", "import { make } from './x.js';\nconst x = lib.make;\nuse(make(1));", "make", False),
    ("a.py", "from x import make\nx = make(lib.make(1))", "make", False)])
def test_only_a_name_a_row_may_declare_is_looked_up(tmp_path, file, text, name, may):
    """The filter before the verifier's lookup, which reads the whole file for each name."""
    _write(tmp_path, {file: text + "\n"})
    assert snapshots._CitedText(file, text).may_declare(name) == may
    entry = {"export_name": name, "source_file": file, "export_type": "function"}
    assert bool(snapshots._verifier().baseline_gaps({"entries": [entry]}, tmp_path, set(), {file})[0]) == may


@real_run
def test_a_use_named_like_a_second_name_is_not_announced_as_removed(tmp_path):
    """`make_def` may be a map's second name of `make`, which the file exports; here it is the library's own name."""
    root = tmp_path / "proj"
    text = "import { make_def } from 'lib';\nObject.assign(exports, { make() {} });\nmake_def();\n"
    _write(root, {**APP, "src/a.js": text})
    read = [{"name": "make", "file": "src/a.js", "line": 2, "type": "function"}]
    result = audit(root, stack_map([record("make_def", "lib", "src/a.js", 3)]), details=(["src/a.js"], read))
    assert verdict(result, "make_def") == "named"
    assert not any("another name" in warning for warning in result["snapshot"]["warnings"])


def test_unclosed_heredocs_take_time_in_step_with_their_number():
    """Looking for the end of each one again took 91 s for 16,000."""
    took = {}
    for count in (1000, 8000):
        text = "<?php\n" + "$a = <<<EOT;\n" * count
        began = time.process_time()
        assert snapshots._CitedText("a.php", text).readable
        took[count] = time.process_time() - began
    assert took[8000] < 24 * max(took[1000], 0.05), took


def test_a_large_file_is_read_once_for_all_its_records(tmp_path, monkeypatch):
    """The verifier goes through the whole file for each name it is asked about: 200 records of one file of 20,000 lines
    took half a minute. A name the file only calls or imports cannot be declared there, so it is not asked about."""
    names = [f"fn{n}" for n in range(60)]
    calls = [f"export function local{n}(x) {{ return {'lib.' * (n % 2)}{name}(x); }}" for n, name in enumerate(names)]
    _write(tmp_path, {"package.json": APP["package.json"], "src/big.js": "\n".join(
        ["import * as lib from 'lodash';", f"import {{ {', '.join(names)} }} from 'lodash';", *calls,
         "export function own() {}"])})
    read, asked, verifier = [], [], snapshots._verifier()
    text, gaps = snapshots._CitedText.__init__, verifier.baseline_gaps
    monkeypatch.setattr(snapshots._CitedText, "__init__", lambda self, file, body: (read.append(file),
                                                                                text(self, file, body))[1])
    monkeypatch.setattr(verifier, "baseline_gaps", lambda provenance, *args: (
        asked.extend(entry["export_name"] for entry in provenance["entries"]), gaps(provenance, *args))[1])
    entries = [record(name if n % 2 == 0 else f"lib.{name}", "lodash", "src/big.js", n + 3)
               for n, name in enumerate(names)] + [record("own", "lodash", "src/big.js", 63)]
    uses, _ = snapshots._uses(stack_map(entries), tmp_path, [tmp_path], set(), set())
    assert [use["state"] for use in uses] == ["still-named"] * 60
    assert (read, asked) == (["src/big.js"], ["own"])


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="no named pipes here")
@pytest.mark.parametrize("kind", ["a pipe", "a link to a device"])
def test_a_cited_pipe_or_device_is_never_opened(tmp_path, kind):
    """Opening a pipe waits for a writer and a device never ends: the build must say so and go on."""
    root = tmp_path / "proj"
    _write(root, {**APP, "app/a.py": PY})
    for name in ("src/a.js", "libs/a/setup.py", "libs/a/setup.cfg"):
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        os.mkfifo(root / name) if kind == "a pipe" else os.symlink("/dev/zero", root / name)
    _write(tmp_path, {"map.json": json.dumps(stack_map([
        record(*cyan), record(*ms), record("connect", "liba", "libs/a/core.py", 1), record(*safe_load)]))})
    done = subprocess.run([sys.executable, str(SCRIPTS / "skf-extraction-snapshot.py"), "build", "--source-root",
                           str(root), "--tier", "Quick", "--date", "t", "--provenance-map", str(tmp_path / "map.json"),
                           "-o", str(tmp_path / "snap.json")], capture_output=True, text=True, timeout=60, check=True)
    assert json.loads(done.stdout)["status"] == "ok"
    uses = json.loads((tmp_path / "snap.json").read_text(encoding="utf-8"))["uses"]
    assert {use["name"]: (use["state"], use["reason"]) for use in uses if use["file"] == "src/a.js"} == {
        name: ("unchecked", "the file cannot be read") for name in ("kleur.cyan", "ms")}


def test_every_helper_the_rule_loads_must_hold_what_it_uses(monkeypatch):
    """A helper of another release beside this one is an error step 2 stops on, never a traceback."""
    source = (SCRIPTS / "skf-extraction-snapshot.py").read_text(encoding="utf-8")
    rule = source[source.index("def _import_rules()"):source.index("def _run_date(")]
    for loader, aliases in (("_verifier", r"_verifier\(\)|\blines"), ("_file_rules", r"self\.rules"),
                            ("_import_rules", r"_import_rules\(\)|self\.counts|(?<!self\.)\brules"),
                            ("_runner_rules", r"_runner_rules\(\)")):
        used = set(re.findall(rf"(?:{aliases})\.([A-Za-z_]\w*)", rule))
        asked: list = []
        monkeypatch.setattr(snapshots, "_sibling", lambda name, *needs, asked=asked: asked.extend(needs))
        getattr(snapshots, loader)()
        assert used and used <= set(asked), loader


# --------------------------------------------------------------------------
# The maps the rule leaves alone
# --------------------------------------------------------------------------

OWN = [record("createCore", "@demo/core", "packages/core/src/index.js", 1),
       record("connect", "liba", "libs/liba/liba/api.py", 1), record("gone", "liba", "libs/liba/liba/api.py", 9)]
OWN_FILES = {**APP, "packages/core/package.json": '{"name": "@demo/core"}\n', "packages/core/src/index.js": CORE_JS,
             "libs/liba/pyproject.toml": '[project]\nname = "liba"\n',
             "libs/liba/liba/api.py": CORE_PY + "\n\ndef fresh():\n    pass\n"}
USES = [record(*cyan), record(*ms)]
CONTROLS = {
    "a stack of definitions only": stack_map(OWN),
    "a single skill": {**stack_map(OWN + USES), "skill_type": "single"},
    "a map of version 1": {**stack_map(USES), "provenance_version": "1.0"},
    "a compose-mode stack": {**stack_map([{**entry, "extraction_method": "compose-from-skill"} for entry in USES]),
                             "constituents": []},
    "a compose-mode stack whose entries name no method": {
        **stack_map([{**entry, "extraction_method": None} for entry in USES]), "constituents": []},
    "a stack with compose entries and no constituents":
        stack_map([{**entry, "extraction_method": "compose-from-skill"} for entry in USES]),
    "a stack whose records name no library": stack_map([{**entry, "source_library": None} for entry in USES]),
    "a stack whose records leave the source root": stack_map([{**USES[0], "source_file": "../a.js"},
                                                              {**USES[1], "source_file": "/etc/a.js"}]),
}


@real_run
@pytest.mark.parametrize("title", CONTROLS)
def test_every_other_map_gives_the_same_bytes_with_the_rule_and_without_it(tmp_path, monkeypatch, title):
    root = tmp_path / "proj"
    _write(root, {**OWN_FILES, "src/a.js": JS})
    with_rule = audit(root, CONTROLS[title])
    monkeypatch.setattr(snapshots, "_uses", lambda *args: ([], set()))
    without = audit(root, CONTROLS[title])
    assert json.dumps(with_rule) == json.dumps(without)
    assert "uses" not in with_rule["snapshot"] and "use-checked" not in with_rule["snapshot"]["files_by_status"]
    assert not [key for key in [*with_rule["diff"], *with_rule["diff"]["summary"]] if key.startswith("uses")]
    for shown in ("### Uses Gone", "### Records Not Checked", "**Uses of the libraries:**"):
        assert shown not in with_rule["structural"]


def test_the_command_line_carries_the_uses_from_step_to_step(tmp_path):
    root, work = tmp_path / "proj", tmp_path / "work"
    _write(root, {**APP, "src/a.js": JS.replace("ms('5m')", "'5m'").replace("import ms from 'ms';\n", "")})
    _write(work, {"map.json": json.dumps(stack_map([record(*cyan), record(*ms)])),
                  "details.json": json.dumps({"files": ["src/a.js"], "exports": []})})

    def run(script: str, *args: str) -> tuple[int, dict]:
        done = subprocess.run([sys.executable, str(SCRIPTS / script), *args], capture_output=True, text=True,
                              encoding="utf-8", timeout=120, check=False)
        return done.returncode, json.loads(done.stdout)

    build = ["build", "--source-root", str(root), "--tier", "Quick", "--date", "t", "--provenance-map",
             str(work / "map.json"), "-o", str(work / "snap.json")]
    code, line = run("skf-extraction-snapshot.py", *build)
    # nothing in the unread file shows that it ever used ms, so step 2 reads it once
    assert line["uses"] == {"still-named": 1, "unchecked": 1}
    assert [item["file"] for item in line["to_read"]] == ["src/a.js"]
    code, line = run("skf-extraction-snapshot.py", *build, "--details", str(work / "details.json"))
    assert (code, line["uses"], line["to_read"], line["complete"]) == (0, {"still-named": 1, "gone": 1}, [], True)
    code, line = run("skf-structural-diff.py", str(work / "map.json"), str(work / "snap.json"), "--group-by",
                     "source_library", "-o", str(work / "diff.json"))
    assert (code, line["summary"]["uses_gone"], line["summary"]["removed"]) == (1, 1, 0)
    code, line = run("skf-severity-classify.py", "--from-diff", str(work / "diff.json"), "-o", str(work / "found.json"))
    assert (code, line["findings"], line["needs_judgment"]) == (0, 2, 0)
    code, line = run("skf-severity-classify.py", str(work / "found.json"), "-o", str(work / "severity.json"))
    assert (code, line["drift_score"], line["by_severity"]["MEDIUM"], line["by_severity"]["LOW"]) == (
        0, "SIGNIFICANT", 1, 1)


def test_a_diff_limited_to_files_lists_the_uses_of_those_files_only(tmp_path, capsys):
    uses = [{"name": name, "source_library": "ms", "file": file, "recorded_line": 1, "line": None, "state": "gone",
             "reason": "r"} for name, file in (("a", "src/a.js"), ("b", "src/b.js"))]
    _write(tmp_path, {"map.json": json.dumps(stack_map([record(use["name"], "ms", use["file"], 1) for use in uses])),
                      "snap.json": json.dumps({"exports": [], "uses": uses}), "files.json": '["src/a.js"]'})
    assert diffs.main([str(tmp_path / "map.json"), str(tmp_path / "snap.json"), "--files",
                       str(tmp_path / "files.json")]) == 1
    out = json.loads(capsys.readouterr().out)
    assert [use["name"] for use in out["uses_gone"]] == ["a"] and out["summary"]["removed"] == 0


@real_run
def test_a_snapshot_whose_uses_alone_name_a_library_is_grouped(tmp_path):
    """Of a map with a use, a record that names no library and one cited outside the project, only the one with no
    library is left as an export: the uses show that the snapshot knows its libraries."""
    root = tmp_path / "proj"
    wrapper = "import axios from 'axios';\n\nexport function get(u) {\n  return axios.get(u);\n}\n"
    _write(root, {**APP, "src/a.js": JS, "src/w.js": wrapper})
    unnamed = {**record("get", "axios", "src/w.js", 3), "source_library": None}
    result = audit(root, stack_map([record(*ms), unnamed, record("createCore", "@demo/core", "../x.js", 1)]))
    assert [(e["name"], e.get("source_library")) for e in result["snapshot"]["exports"]] == [("get", None)]
    assert (verdict(result, "ms"), verdict(result, "get")) == ("named", "same")
    assert [(item["name"], item["file"]) for item in result["diff"]["removed"]] == [("createCore", "../x.js")]


# --------------------------------------------------------------------------
# The count beside the score
# --------------------------------------------------------------------------


def _finished(root: Path, provenance: dict) -> tuple[dict, dict]:
    """(what the audit found, the result JSON's summary step 6 writes of it)."""
    result = audit(root, provenance)
    work = root.parent / f"{root.name}-audit"
    (work / "structural-diff.json").write_bytes((work / "diff.json").read_bytes())
    report = work / "drift-report.md"
    report.write_text("---\nskill_name: s\naudit_ref: v1\n---\n\n# Drift Report: s\n", encoding="utf-8")
    out = work / "result-context.json"
    assert _main(contexts, "--report", report, "--classification", work / "severity.json", "--output", out) == 0
    return result, json.loads(out.read_text(encoding="utf-8"))["result_contract"]["summary"]


@real_run
def test_the_result_json_counts_the_records_not_checked(tmp_path):
    """A stack can score CLEAN while a record nothing could check may be a definition that was removed. With none,
    the summary is the one every other audit writes."""
    _write(tmp_path / "proj", {**APP, "src/a.js": JS, "in/lib/client.go": "package lib\n"})
    checked = [record(*cyan), record(*ms)]
    result, summary = _finished(tmp_path / "proj", stack_map(
        [*checked, record("NewClient", "example.com/lib", "in/lib/client.go", 3)]))
    assert result["severity"]["drift_score"] == summary["severity"] == "CLEAN"
    assert summary["records_not_checked"] == result["diff"]["summary"]["uses_unchecked"] == 1
    _, summary = _finished(tmp_path / "proj", stack_map(checked))
    assert set(summary) == {"drift_count", "severity", "next_workflow", "audit_ref", "upstream_moved", "upstream_ref"}


def test_the_reports_summary_gives_the_count_beside_the_score():
    """Step 6 section 1 fills the top of the report. The frontmatter keeps the bare score, which other helpers read."""
    report = (AUDIT / "references" / "report.md").read_text(encoding="utf-8")
    section = report[report.index("### 1. Complete Audit Summary"):report.index("### 1b.")]
    line = next(line for line in section.splitlines() if line.startswith("- Set the overall drift score"))
    assert "`{auditDataFolder}/structural-diff.json` exists and its `summary.uses_unchecked` is above 0" in line
    assert "`**Overall Drift Score:** {drift_score}, {uses_unchecked} records not checked`" in line
    assert "- Set `drift_score` to the score from step 5's classification helper\n" in report
    clean = report[report.index("{IF CLEAN:}"):]
    assert "{, except for the {uses_unchecked} records that could not be checked, when that count is above 0}" in clean


def test_the_closing_message_gives_the_count_beside_the_score():
    report = (AUDIT / "references" / "report.md").read_text(encoding="utf-8")
    section = report[report.index("### 5. Present Final Report Summary"):report.index("### Result Contract")]
    assert ("the **overall drift score** (CLEAN / MINOR / SIGNIFICANT / CRITICAL), with the count of records not "
            "checked beside it when §1 wrote one") in section


def test_a_gone_use_alone_makes_the_diff_exit_1(tmp_path, capsys):
    use = {"name": "ms", "source_library": "ms", "file": "src/a.js", "recorded_line": 1, "line": None, "reason": "r"}
    _write(tmp_path, {"map.json": json.dumps(stack_map([record(*ms)]))})
    for state, code in (("gone", 1), ("unchecked", 0), ("still-named", 0), ("no such state", 1)):
        _write(tmp_path, {"snap.json": json.dumps({"exports": [], "uses": [{**use, "state": state}]})})
        assert diffs.main([str(tmp_path / "map.json"), str(tmp_path / "snap.json")]) == code, state
        summary = json.loads(capsys.readouterr().out)["summary"]
        assert summary["removed"] == (state == "no such state")
        assert summary.get("uses_named") == {"no such state": None, "still-named": 1}.get(state, 0)


# --------------------------------------------------------------------------
# Generated projects
# --------------------------------------------------------------------------


def _edited(rng: random.Random, text: str, others: list[str]) -> str | None:
    """`text` after one random edit, None for a file that is gone."""
    lines = text.split("\n")
    at = rng.randrange(len(lines))
    word = rng.choice(re.findall(r"\w+", text) or ["x"])
    return rng.choice([
        lambda: None, lambda: "", lambda: rng.choice(others), lambda: "\udcff\x00" + text,
        lambda: "\n".join(lines[:at] + lines[at + 1:]),
        lambda: "\n".join(lines[:at] + ["", "// a", "# b"] + lines[at:]),
        lambda: "\n".join(lines[:at] + ["/* " + lines[at] + " */"] + lines[at + 1:]), lambda: "\n".join(lines[:at]),
        lambda: "\n".join(lines[:at] + ["`'\"" + lines[at]] + lines[at + 1:]),
        lambda: re.sub(rf"\b{word}\b", "zz", text), lambda: text.replace("\n", "\r\n")])()


def generated(rng: random.Random, root: Path) -> tuple[dict, tuple[list, list], bool]:
    """A project of the files of up to four cases, some of them edited, with a map of their records, some of them
    damaged: (the map, what step 2 read by eye, True when nothing was edited or damaged)."""
    picked, files = [], {**APP}
    for param in rng.sample(CASES, rng.randint(1, 4)):
        if not files.keys() & param.values[1].keys():  # a case whose file another one wrote would cite the wrong text
            picked.append(param.values)
            files.update(param.values[1])
    _write(root, files)
    sha = _commit(root) if rng.random() < 0.15 else None
    entries = [record(*cited, low=rng.random() < 0.5) for cited, *_ in picked]
    untouched = rng.random() < 0.3
    for entry in entries if not untouched else ():
        if rng.random() < 0.4:
            field, value = rng.choice([
                ("source_line", None), ("source_line", 0), ("source_line", 10 ** 6), ("source_line", "3"),
                ("source_library", None), ("source_library", rng.choice(entries)["source_library"]),
                ("source_library", " "), ("source_file", rng.choice(sorted(files))), ("source_file", "../x.py"),
                ("export_name", rng.choice(entries)["export_name"]), ("export_name", "a.*[("),
                ("export_type", "module"), ("reexported_as", "Public")])
            entry[field] = value
    if rng.random() < 0.2:
        entries.append(dict(rng.choice(entries)))
    for name in [] if untouched else rng.sample(sorted(files), rng.randint(1, len(files))):
        text = _edited(rng, files[name], sorted(files.values()))
        if text is None:
            (root / name).unlink()
        else:
            (root / name).write_bytes(text.encode("utf-8", "surrogateescape"))
    read = [file for file in files if rng.random() < 0.5]
    names = [entry["export_name"] for entry in entries] + ["fresh"]
    exports = [{"name": rng.choice(names), "file": file, "line": rng.randint(1, 9), "type": "function"}
               for file in read for _ in range(rng.randint(0, 2))] if not untouched and rng.random() < 0.5 else []
    # What the recipe runner would list: the functions and classes the files hold now.
    exports += [{"name": found[1], "file": file, "line": text.count("\n", 0, found.start()) + 1, "type": "function"}
                for file in read if (root / file).is_file()
                for text in [(root / file).read_bytes().decode("utf-8", "replace")]
                for found in re.finditer(r"\b(?:function|def|func|fn|class)\s+(\w+)", text)]
    return stack_map(entries, sha), (read, exports), untouched


@pytest.mark.parametrize("block", range(20))
def test_no_generated_project_stops_the_audit_or_loses_a_record(tmp_path, monkeypatch, block):
    """25 projects a block, 500 in all, at Quick tier: `audit` fails on any exit code but 0 and 1. The audit without
    the rule is the one before it. That one stops when no record is left with a library; the new one never may where
    that one finished."""
    rule = snapshots._uses
    for number in range(25):
        rng = random.Random(block * 1000 + number)
        root = tmp_path / str(number) / "proj"
        provenance, details, untouched = generated(rng, root)
        why = f"block {block}, number {number}"
        monkeypatch.setattr(snapshots, "_uses", lambda *args: ([], set()))
        try:
            without = audit(root, provenance, "Quick", details)["diff"]
        except AssertionError as stopped:
            assert "has no entry with source_library" in str(stopped), why
            without = None
        monkeypatch.setattr(snapshots, "_uses", rule)
        try:
            result = audit(root, provenance, "Quick", details)
        except AssertionError:
            assert without is None, why
            continue
        listed = {key: {(item["name"], item["file"]) for item in result["diff"].get(key, [])}
                  for key in ("removed", "added", "uses_gone", "uses_unchecked")}
        uses = {(name, use["file"]) for use in result["snapshot"].get("uses", []) for name in (use["name"], "Public")}
        if without is not None:
            # The rule only takes away, but for a move from or to a file whose exports it leaves out. A record it takes
            # from the removed ones is in its own list, or was also an added one: of a file two libraries are cited
            # in, an export matches its record once the other library's is known to be a use.
            before = {key: {(item["name"], item["file"]) for item in without[key]} for key in ("removed", "added")}
            moved = {item["name"] for item in without["moved"]}
            for key in ("removed", "added"):
                assert {item for item in listed[key] - before[key] if item[0] not in moved} == set(), why
            assert before["removed"] - listed["removed"] <= uses | (before["added"] - listed["added"]), why
        assert listed["uses_gone"] | listed["uses_unchecked"] <= uses, why
        assert all(use["reason"] for use in result["snapshot"].get("uses", [])), why
        assert not (untouched and listed["uses_gone"]), why
