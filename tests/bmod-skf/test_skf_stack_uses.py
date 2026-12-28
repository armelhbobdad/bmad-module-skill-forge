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
and one edit to that project. It runs through the real chain, the pinned
ast-grep included: scan-list, the recipe runner, build, the diff by library,
the severity helper and the report's renderer. `verdict` says what became of
the record: with no commit in the map, and with the project's commit there.

Then the stack of a real run (tests/fixtures/stack-uses/accept-run.json, the
map Create Stack Skill 14.4.0 wrote over a small project), and the maps the
rule must not touch: a single skill, a stack whose records are all
definitions and a compose-mode stack give the same JSON and the same tables,
byte for byte, with the rule and without it.
"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import subprocess
import sys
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
tables = _load(REPO / "skills" / "skf-audit-skill" / "scripts" / "render-drift-tables.py")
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


def audit(root: Path, provenance: dict, tier: str = "Forge", details: tuple[list, list] = ([], [])) -> dict:
    """The JSON of each helper the audit's steps 2, 3 and 5 run, and the tables of steps 3 and 5."""
    work = root.parent / f"{root.name}-audit"
    work.mkdir(exist_ok=True)
    extraction = None
    if tier != "Quick":
        (work / "scan.json").write_text(json.dumps(snapshots._provenance().bounded_scan_files(provenance)),
                                        encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()):
            runner.main(["--mode", "full", "--source-root", str(root), "--files-from", str(work / "scan.json"),
                         "--head-cap", "0", "-o", str(work / "extraction.json")])
        extraction = json.loads((work / "extraction.json").read_text(encoding="utf-8"))
    snapshot = snapshots.build(root, tier, "20261228-000000", provenance, extraction, *details, root_text="src")
    diff = diffs.diff_inventories(
        provenance["entries"], snapshot["exports"], diffs.extract_reexport_map(provenance),
        "source_library" if provenance.get("skill_type") == "stack" else None,
        signature_format=provenance.get("signature_format"), variants=diffs.variants_from_data(snapshot),
        same=diffs.same_from_data(snapshot), unsourced=diffs.unsourced_from_data(snapshot),
        uses=diffs.uses_from_data(snapshot))
    findings = severity.project_diff(diff)
    classified = severity.classify_all(findings)
    return {"snapshot": snapshot, "diff": diff, "severity": classified,
            "structural": tables.render_structural(diff), "graded": tables.render_severity(classified)}


def verdict(result: dict, name: str) -> str:
    """What the audit says of the one record `name`."""
    diff = result["diff"]
    for key, word in (("removed", "removed"), ("uses_gone", "gone"), ("uses_unchecked", "unchecked")):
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
    given)."""
    return pytest.param(cited, files, after, bare, bare if with_commit is None else with_commit, how, id=title)


A_JS, A_PY = {"src/a.js": JS}, {"app/a.py": PY}
CASES = [
    # A use nobody touched, and one that only moved
    case("js use, untouched", cyan, A_JS, {}, "named"),
    case("js use cited at its import, untouched", ms, A_JS, {}, "named"),
    case("py use, untouched", safe_load, A_PY, {}, "named"),
    case("py use cited at its import, untouched", command, A_PY, {}, "named"),
    case("py use under its bare name, untouched", ("safe_load", *safe_load[1:]), A_PY, {}, "named"),
    case("go use, untouched", gin, {"main.go": GO}, {}, "named"),
    case("go use under its bare name, untouched", ("Default", *gin[1:]), {"main.go": GO}, {}, "named"),
    case("rust use, untouched", from_str, {"src/lib.rs": RUST}, {}, "named"),
    case("java use, untouched", gson, {"src/App.java": JAVA}, {}, "named"),
    case("js use, two lines down", cyan, A_JS, put(A_JS, ("import ms", "// a\n// b\nimport ms")), "named, line 7"),
    case("py use, one line down", safe_load, A_PY, put(A_PY, ("import yaml", "import os\nimport yaml")),
         "named, line 8"),
    case("a use with no line", ("ms", "ms", "src/a.js", None), A_JS, {}, "named"),
    case("js use in the callback of a dynamic import", ("cyan", "kleur", "src/a.js", 2),
         {"src/a.js": "import('kleur').then((kleur) => {\n  kleur.cyan('x');\n});\n"}, {}, "named"),
    case("js use after an import list over several lines", ("cyan", "kleur", "src/a.js", 6),
         {"src/a.js": "import {\n  cyan,\n  red,\n} from 'kleur';\n\ncyan(red('x'));\n"}, {}, "named"),
    case("js call gone, its import list over several lines", ("cyan", "kleur", "src/a.js", 6),
         {"src/a.js": "import {\n  cyan,\n  red,\n} from 'kleur';\n\ncyan(red('x'));\n"},
         {"src/a.js": "import {\n  cyan,\n  red,\n} from 'kleur';\n\nred('x');\n"}, "unchecked", "gone"),
    case("js call in a dynamic import's callback gone", ("cyan", "kleur", "src/a.js", 2),
         {"src/a.js": "import('kleur').then((kleur) => {\n  kleur.cyan('x');\n});\n"},
         {"src/a.js": "import('kleur').then((kleur) => {\n  kleur.red('x');\n});\n"}, "unchecked", "gone"),
    case("the nearest of several lines", cyan,
         {"src/a.js": "import kleur from 'kleur';\n\n\n\nkleur.cyan('x');\n"},
         {"src/a.js": "import kleur from 'kleur';\nkleur.cyan('a');\n\n\n\nkleur.cyan('x');\n\n\nkleur.cyan('b');\n"},
         "named, line 6"),
    # A use that is gone
    case("go call gone, a comment names it", gin, {"main.go": GO},
         put({"main.go": GO}, ("gin.Default()", "gin.New() // not gin.Default")), "unchecked", "gone"),
    case("rust call gone, a comment names it", from_str, {"src/lib.rs": RUST},
         put({"src/lib.rs": RUST}, ("serde_json::from_str(text).unwrap()", "Value::Null // not serde_json::from_str")),
         "unchecked", "gone"),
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
    case("js call gone", cyan, A_JS, put(A_JS, ("kleur.cyan(ms('5m'))", "ms('5m')")), "unchecked", "gone"),
    case("py call gone", safe_load, A_PY, put(A_PY, ("yaml.safe_load('a: 1')", "yaml.dump({})")), "unchecked", "gone"),
    case("go call gone", gin, {"main.go": GO}, put({"main.go": GO}, ("gin.Default()", "gin.New()")), "unchecked",
         "gone"),
    case("rust call gone", from_str, {"src/lib.rs": RUST},
         put({"src/lib.rs": RUST}, ("serde_json::from_str(text).unwrap()", "Value::Null")), "unchecked", "gone"),
    case("java call gone", gson, {"src/App.java": JAVA},
         put({"src/App.java": JAVA}, ("new Gson().toJson(1)", '"1"')), "unchecked", "gone"),
    case("js import and call gone", ms, A_JS,
         put(A_JS, ("import ms from 'ms';\n", ""), ("ms('5m')", "'5m'")), "gone"),
    case("py import and call gone, its import name known", safe_load, A_PY,
         put(A_PY, ("import yaml\n", ""), ("yaml.safe_load('a: 1')", "{}")), "gone"),
    case("py import and call gone, its import name a guess", command, A_PY,
         put(A_PY, ("from click import command\n", ""), ("@command()\n", "")), "unchecked", "gone"),
    case("go import and call gone", gin, {"main.go": GO},
         {"main.go": "package main\n\nfunc main() {\n}\n"}, "unchecked", "gone"),
    case("js import now a local module", ms, A_JS, put(A_JS, ("from 'ms'", "from './ms.js'")), "unchecked", "gone"),
    case("only its import is left", ("command", "click", "app/a.py", 5), A_PY, put(A_PY, ("@command()\n", "")),
         "unchecked", "gone"),
    case("only a comment names it", cyan, A_JS,
         put(A_JS, ("  return kleur.cyan(ms('5m'));", "  // kleur.cyan\n  return ms('5m');")), "unchecked", "gone"),
    case("only a docstring names it", safe_load, A_PY,
         put(A_PY, ("    return yaml.safe_load('a: 1')", '    """yaml.safe_load"""')), "unchecked", "gone"),
    case("another object has a method of that name", ("safe_load", *safe_load[1:]), A_PY,
         put(A_PY, ("yaml.safe_load('a: 1')", "other.safe_load('a: 1')")), "unchecked", "gone"),
    case("the file of a use is gone", cyan, A_JS, {"src/a.js": None}, "gone"),
    case("the file of a go use is gone", gin, {"main.go": GO}, {"main.go": None}, "unchecked", "gone"),
    # A use no rule can follow
    case("a chained call", ("kleur.bold", "kleur", "src/a.js", 5), put(A_JS, ("kleur.cyan(", "kleur.red().bold(")), {},
         "unchecked"),
    case("an aliased import, cited at the call", ("cyan", "kleur", "src/a.js", 3),
         {"src/a.js": "import { cyan as paint } from 'kleur/colors';\n\npaint('x');\n"}, {}, "unchecked", "named"),
    case("a cited line that never named it", ("kleur.cyan", "kleur", "src/a.js", 4), A_JS, {}, "named, line 5",
         "named"),
    case("a file that is not UTF-8", ms, A_JS, {"src/a.js": "\udcff"}, "unchecked"),
    case("a library its import name does not show", ("send", "acme-sdk", "app/a.py", 4),
         {"app/a.py": "import acme\n\n\nacme.send('x')\n"}, {}, "unchecked"),
    # A definition in a package of the project
    case("js package, untouched", ("createCore", "@demo/core", "packages/core/src/index.js", 1),
         {"packages/core/package.json": '{"name": "@demo/core"}\n', "packages/core/src/index.js": CORE_JS}, {}, "same"),
    case("js package, export removed", ("createCore", "@demo/core", "packages/core/src/index.js", 1),
         {"packages/core/package.json": '{"name": "@demo/core"}\n', "packages/core/src/index.js": CORE_JS},
         {"packages/core/src/index.js": "export const x = 1;\n"}, "removed", added=["x"]),
    case("js package, file removed", ("createCore", "@demo/core", "packages/core/src/index.js", 1),
         {"packages/core/package.json": '{"name": "@demo/core"}\n', "packages/core/src/index.js": CORE_JS},
         {"packages/core/src/index.js": None}, "removed"),
    case("py package, untouched", ("connect", "liba", "libs/liba/liba/api.py", 1),
         {"libs/liba/pyproject.toml": '[project]\nname = "liba"\n', "libs/liba/liba/api.py": CORE_PY}, {}, "same"),
    case("py package, export removed", ("connect", "liba", "libs/liba/liba/api.py", 1),
         {"libs/liba/pyproject.toml": '[project]\nname = "liba"\n', "libs/liba/liba/api.py": CORE_PY},
         {"libs/liba/liba/api.py": "import liba\n"}, "removed"),
    case("py package whose folder has another name, export removed", ("connect", "my-lib", "libs/m/core/api.py", 1),
         {"libs/m/pyproject.toml": '[project]\nname = "my-lib"\n', "libs/m/core/api.py": CORE_PY},
         {"libs/m/core/api.py": "X = 1\n"}, "removed"),
    case("go package, untouched", ("NewClient", "example.com/lib", "lib/client.go", 3),
         {"lib/go.mod": "module example.com/lib\n", "lib/client.go": CORE_GO}, {}, "same"),
    case("go package, export removed", ("NewClient", "example.com/lib", "lib/client.go", 3),
         {"lib/go.mod": "module example.com/lib\n", "lib/client.go": CORE_GO}, {"lib/client.go": "package lib\n"},
         "removed"),
    case("go package of a module, export removed", ("NewClient", "example.com/lib/http", "lib/http/client.go", 3),
         {"lib/go.mod": "module example.com/lib\n", "lib/http/client.go": CORE_GO},
         {"lib/http/client.go": "package lib\n"}, "removed"),
    case("go file with no manifest of its library, untouched", ("NewClient", "example.com/lib", "in/lib/client.go", 3),
         {"in/lib/client.go": CORE_GO}, {}, "same"),
    case("go file with no manifest of its library, export removed",
         ("NewClient", "example.com/lib", "in/lib/client.go", 3),
         {"in/lib/client.go": CORE_GO}, {"in/lib/client.go": "package lib\n"}, "unchecked", "removed"),
    case("go constant in a group, removed with no manifest of its library",
         ("MaxSize", "example.com/lib", "in/lib/size.go", 4),
         {"in/lib/size.go": "package lib\n\nconst (\n\tMaxSize = 10\n)\n"}, {"in/lib/size.go": "package lib\n"},
         "unchecked", "removed"),
    case("a call of the go package in its own examples",
         ("lib.NewClient", "example.com/lib", "lib/examples/main.go", 6),
         {"lib/go.mod": "module example.com/lib\n", "lib/client.go": CORE_GO, "lib/examples/main.go":
          'package main\n\nimport lib "example.com/lib"\n\nfunc main() {\n\tlib.NewClient("u")\n}\n'}, {}, "named"),
    case("rust crate, untouched", ("connect", "my-crate", "crates/c/src/lib.rs", 1),
         {"crates/c/Cargo.toml": '[package]\nname = "my-crate"\n', "crates/c/src/lib.rs": CORE_RUST}, {}, "same"),
    case("rust crate, export removed", ("connect", "my-crate", "crates/c/src/lib.rs", 1),
         {"crates/c/Cargo.toml": '[package]\nname = "my-crate"\n', "crates/c/src/lib.rs": CORE_RUST},
         {"crates/c/src/lib.rs": "mod x {}\n"}, "removed"),
    case("rust file with no manifest of its library, export removed", ("connect", "other", "src/copied.rs", 1),
         {"src/copied.rs": CORE_RUST}, {"src/copied.rs": "mod x {}\n"}, "unchecked", "removed"),
    case("rust function of a type, removed with no manifest of its library",
         ("Client::new", "other", "src/copied.rs", 4),
         {"src/copied.rs": "pub struct Client;\n\nimpl Client {\n    pub fn new() -> Self { Client }\n}\n"},
         {"src/copied.rs": "pub struct Client;\n"}, "unchecked", "removed"),
    case("java class, removed", ("Client", "lib:lib", "lib/Client.java", 3), {"lib/Client.java": CORE_JAVA},
         {"lib/Client.java": "package lib;\n"}, "unchecked", "removed"),
    # A definition in an installed copy
    case("npm copy, untouched", ("init", "kleur", "node_modules/kleur/index.mjs", 1),
         {"node_modules/kleur/index.mjs": "export function init(a) {\n  return a;\n}\n"}, {}, "same"),
    case("npm copy, export removed", ("init", "kleur", "node_modules/kleur/index.mjs", 1),
         {"node_modules/kleur/index.mjs": "export function init(a) {\n  return a;\n}\n"},
         {"node_modules/kleur/index.mjs": "export function setup(a) {\n  return a;\n}\n"}, "removed", added=["setup"]),
    case("npm copy, file removed", ("init", "kleur", "node_modules/kleur/index.mjs", 1),
         {"node_modules/kleur/index.mjs": "export function init(a) {\n  return a;\n}\n"},
         {"node_modules/kleur/index.mjs": None}, "removed"),
    case("site-packages with no RECORD, export removed", ("connect", "click", f"{SITE}/click/core.py", 1),
         {f"{SITE}/click/core.py": CORE_PY}, {f"{SITE}/click/core.py": "X = 1\n"}, "removed"),
    case("a RECORD that lists the file, untouched", ("connect", "click", "libs/click/core.py", 1),
         {"libs/click/core.py": CORE_PY, "libs/click-8.1.7.dist-info/RECORD": RECORD}, {}, "same"),
    case("a RECORD that lists the file, export removed", ("connect", "click", "libs/click/core.py", 1),
         {"libs/click/core.py": CORE_PY, "libs/click-8.1.7.dist-info/RECORD": RECORD},
         {"libs/click/core.py": "X = 1\n"}, "removed"),
    case("a RECORD that lists a module of one file, export removed", ("ensure", "six", "libs/six.py", 1),
         {"libs/six.py": "def ensure(s):\n    return s\n", "libs/six-1.16.0.dist-info/RECORD": "six.py,sha256=x,1\n"},
         {"libs/six.py": "X = 1\n"}, "removed"),
    case("an upgrade that dropped the file, now gone", ("connect", "click", "libs/click/old.py", 1),
         {"libs/click/old.py": CORE_PY, "libs/click-8.1.7.dist-info/RECORD": RECORD + "click/old.py,,\n"},
         {"libs/click/old.py": None, "libs/click-8.1.7.dist-info/RECORD": None,
          "libs/click-8.2.0.dist-info/RECORD": RECORD}, "removed"),
    case("an upgrade that dropped the file, left behind", ("connect", "click", "libs/click/old.py", 1),
         {"libs/click/old.py": CORE_PY, "libs/click-8.1.7.dist-info/RECORD": RECORD + "click/old.py,,\n"},
         {"libs/click-8.1.7.dist-info/RECORD": None, "libs/click-8.2.0.dist-info/RECORD": RECORD}, "same"),
    case("a copy with no install record, untouched", ("connect", "pyyaml", "libs/yaml/api.py", 1),
         {"libs/yaml/api.py": CORE_PY}, {}, "same"),
    case("a copy with no install record, export removed", ("connect", "pyyaml", "libs/yaml/api.py", 1),
         {"libs/yaml/api.py": CORE_PY}, {"libs/yaml/api.py": "X = 1\n"}, "unchecked", "removed"),
    # A project file that defines the name of the library export it calls
    case("a wrapper with the library's name, untouched", ("get", "axios", "src/w.js", 3),
         {"src/w.js": "import * as axios from 'axios';\n\nexport function get(u) {\n  return axios.get(u);\n}\n"}, {},
         "same"),
    case("a wrapper with the library's name, gone while the library's is called", ("get", "axios", "src/w.js", 3),
         {"src/w.js": "import * as axios from 'axios';\n\nexport function get(u) {\n  return axios.get(u);\n}\n"},
         {"src/w.js": "import * as axios from 'axios';\n\nexport const x = 1;\naxios.get('/x');\n"}, "unchecked",
         "removed", commit_added=["x"]),
    # which no text can tell from a call recorded under its bare name that moved: only the commit can
    case("a call recorded under its bare name, one line down", ("safe_load", "pyyaml", "app/a.py", 3),
         {"app/a.py": "import yaml\n\nyaml.safe_load('a: 1')\n"},
         {"app/a.py": "import yaml\n\n\nyaml.safe_load('a: 1')\n"}, "unchecked", "named, line 4"),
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
    result = audit(root, stack_map([record(*cited)], sha))
    expected = with_commit if commit else bare
    assert verdict(result, cited[0]) == expected, json.dumps(result["snapshot"].get("uses"), indent=1)
    # The project's own functions are no exports of a library, and the score follows the verdict.
    assert [item["name"] for item in result["diff"]["added"]] == how.get(
        "commit_added" if commit and "commit_added" in how else "added", [])
    word = expected.partition(",")[0]
    score = {"removed": "CRITICAL", "gone": "SIGNIFICANT"}.get(word, "MINOR" if "line" in expected else "CLEAN")
    assert result["severity"]["drift_score"] == score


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
        "1 recorded use of a library could not be checked, so step 3 reports it as unchecked, neither gone nor still "
        "named: kleur.bold (src/log.js: the file does not name it, and the source at the map's commit cannot be read)"]
    shown = result["structural"]
    assert ("the provenance map cites 10 places where the project's own code uses a library: 9 still named in the "
            "cited file, 0 gone, 1 not checked. A use is checked by name in the file the map cites, not by its "
            "signature or the library's version, and one not checked is neither drift nor known to be unchanged."
            ) in shown
    assert ("### Uses Not Checked (1)\n\n| Use | Cited At | Why |\n|-----|----------|-----|\n"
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
def test_a_wrapper_keeps_the_other_functions_of_its_file_out(tmp_path):
    """A project file defines `get` and uses `axios.post`: `get` is compared, `main` is no export of axios."""
    root = tmp_path / "proj"
    _write(root, {**APP, "src/w.js": (
        "import axios from 'axios';\n\nexport function get(u) {\n  return axios.get(u);\n}\n\n"
        "export function main() {\n  return axios.post('/x');\n}\n")})
    result = audit(root, stack_map([record("get", "axios", "src/w.js", 3),
                                    record("axios.post", "axios", "src/w.js", 8)]))
    assert [verdict(result, name) for name in ("get", "axios.post")] == ["same", "named"]
    assert result["severity"]["drift_score"] == "CLEAN" and result["diff"]["added"] == []
    assert [(f["status"], f["exports"]) for f in result["snapshot"]["files"]] == [("extracted", 1)]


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
    monkeypatch.setattr(snapshots, "_uses", lambda *args: ([], {}))
    without = audit(root, CONTROLS[title])
    assert json.dumps(with_rule) == json.dumps(without)
    assert "uses" not in with_rule["snapshot"] and "use-checked" not in with_rule["snapshot"]["files_by_status"]
    assert not [key for key in [*with_rule["diff"], *with_rule["diff"]["summary"]] if key.startswith("uses")]
    assert "ses" not in with_rule["structural"].replace("bases", "")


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


def test_a_gone_use_alone_makes_the_diff_exit_1(tmp_path, capsys):
    use = {"name": "ms", "source_library": "ms", "file": "src/a.js", "recorded_line": 1, "line": None, "reason": "r"}
    _write(tmp_path, {"map.json": json.dumps(stack_map([record(*ms)]))})
    for state, code in (("gone", 1), ("unchecked", 0), ("still-named", 0), ("no such state", 1)):
        _write(tmp_path, {"snap.json": json.dumps({"exports": [], "uses": [{**use, "state": state}]})})
        assert diffs.main([str(tmp_path / "map.json"), str(tmp_path / "snap.json")]) == code, state
        summary = json.loads(capsys.readouterr().out)["summary"]
        assert summary["removed"] == (state == "no such state")
        assert summary.get("uses_named") == {"no such state": None, "still-named": 1}.get(state, 0)
