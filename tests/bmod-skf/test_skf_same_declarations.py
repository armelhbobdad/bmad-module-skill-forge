#!/usr/bin/env python3
"""Tests for what an audit of a newer commit makes of a provenance map another reader wrote.

Such a map names an export by another type word than the audit, with its module's path, or a package as `lib (package)`.
Each read as a changed or removed export: CRITICAL, with nothing changed in the source. skf-extraction-snapshot.py build
now compares the declaration at the map's commit with today's. A row leaves the graded list only on proof that nothing
changed, so each case it settles has near ones it must grade.
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SCRIPTS = REPO / "skills" / "bmod-skf" / "scripts"


def _module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


snapshot = _module("same_snapshot", SCRIPTS / "skf-extraction-snapshot.py")
differ = _module("same_diff", SCRIPTS / "skf-structural-diff.py")
classifier = _module("same_classify", SCRIPTS / "skf-severity-classify.py")
manifests = _module("same_manifest", SCRIPTS / "skf-build-change-manifest.py")

SOURCE_REPO = "https://example.com/acme/lib"
CLONE = "repos/example.com/acme/lib"  # where SKF keeps its clone of it


def _git(root: Path, *args: str) -> str:
    done = subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.com", "-c",
                           "commit.gpgsign=false", "-c", "core.autocrlf=false", *args],
                          capture_output=True, text=True, check=True, timeout=60, env={**os.environ, "HUSKY": "0"})
    return done.stdout.strip()


def _put(root: Path, files: dict[str, str | bytes]) -> Path:
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text if isinstance(text, bytes) else text.encode())
    return root


def _entry(name: str, file: str | None, kind: str, **extra) -> dict:
    return {"export_name": name, "export_type": kind, "source_file": file, "source_line": 1, "confidence": "T1",
            "extraction_method": "ast-grep", "params": None, "return_type": None, **extra}


def _audit(tmp_path: Path, then: dict, now: dict, entries: list[dict], found: list[tuple] = (), clone: str = CLONE,
           issues: list[dict] = (), **header) -> tuple[dict, dict, dict]:
    """(the snapshot, step 3's diff, step 5's score) of `entries` built from `then`, whose source is `now` today; the
    recipe runner gives `found`, each a (name, file, type)."""
    root = _put(tmp_path / clone, then)
    _git(root, "init", "-q")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "--no-verify", "-m", "then")
    tree = _put(tmp_path / "tree", now)
    provenance = {"source_repo": SOURCE_REPO, "source_commit": _git(root, "rev-parse", "HEAD"), "entries": entries,
                  **header}
    exports = [{"export_name": name, "source_file": file, "export_type": kind, "source_line": 1, "signature": "",
                "confidence": "T1", "extraction_method": "ast-grep", "ast_node_type": None} for name, file, kind in found]
    snap = snapshot.build(tree, "Forge", "t", provenance, {"status": "ok", "exports": exports, "file_issues": [*issues]}, [], [],
                          recorded_root=root)
    (tmp_path / "map.json").write_text(json.dumps(provenance), encoding="utf-8")
    (tmp_path / "snap.json").write_text(json.dumps(snap), encoding="utf-8")
    code = differ.main([str(tmp_path / "map.json"), str(tmp_path / "snap.json"), "-o", str(tmp_path / "diff.json")])
    assert code in (0, 1)
    assert sum(entry["exports"] for entry in snap["files"]) >= len(set(found))  # the helper hands the runner's on
    diff = json.loads((tmp_path / "diff.json").read_text(encoding="utf-8"))
    return snap, diff, classifier.classify_all(classifier.project_diff(diff))


def _names(diff: dict, key: str) -> list[str]:
    return [row["name"] for row in diff.get(key, [])]


def _types(diff: dict) -> list[str]:
    return [row["name"] for row in diff["changed"] if row["field"] == "type"]


X = "def go(a):\n    return a\n\n\ndef k():\n    pass\n"
TOOL = ("from fastmcp import FastMCP\n\n\ndef register(mcp):\n    @mcp.tool()\n    def go(q: str) -> str:\n"
        "        return q\n\n\ndef main(mcp):\n    register(mcp)\n    mcp.run()\n")


def _file(files: dict) -> str:
    return next(iter(files))


# --------------------------------------------------------------------------
# an export whose type word differs
# --------------------------------------------------------------------------

DATA = "from dataclasses import dataclass\n\n\n@dataclass(\n    frozen=True,\n)\nclass Opts:\n    a: int\n    b: int = 1\n"
DEEP = {"lib.ts": "import { Opts } from './types';\nexport { Opts as Shown };\n",
        "types.ts": "export type { Opts } from './deep';\n", "deep/index.ts": "export interface Opts {\n  a: string;\n}\n"}
# A value on the row after the arrow, which reads as a statement of its own.
ARROW = "export const go = (a: string) =>\nfunction made() {\n  return a;\n};\n"
STAR = {"lib.ts": "export { Opts } from './x';\n", "x/index.ts": "export * from './a';\nexport * from './b';\n",
        "x/a.ts": "export class Opts { a = 1 }\n", "x/b.ts": "export class Other {}\n"}


def _same(file: str, text: str, others: dict | None = None) -> tuple[dict, dict]:
    """One file as it was and as it is, a comment apart."""
    return {file: text, **(others or {})}, {file: ("# x\n" if file.endswith(".py") else "// x\n") + text, **(others or {})}


SAME_KIND = {
    "a-dataclass": ("Opts", "dataclass", "class", {"lib.py": DATA},
                    {"lib.py": "# x\n" + DATA.replace("(\n    frozen=True,\n)", "(frozen=True)")}),
    "its-methods'-docstrings": ("Opts", "protocol", "class",
                                {"lib.py": "class Opts(Protocol):\n    def a(self):\n        '''Old.'''\n"},
                                {"lib.py": "class Opts(Protocol):\n    '''New.'''\n    def a(self):\n        '''New.'''\n"}),
    "an-interface": ("Opts", "type", "interface", {"lib.ts": "export interface Opts {\r\n  a: string; // one\r\n}\r\n"},
                     {"lib.ts": "export interface Opts { a: string; }\n"}),
    "through-two-files": ("Shown", "interface", "re-export", DEEP, {**DEEP, "types.ts": "// x\n" + DEEP["types.ts"]}),
    "an-arrow-that-goes-on": ("go", "hook", "const", {"lib.ts": ARROW}, {"lib.ts": "// x\n" + ARROW}),
    "through-a-star": ("Opts", "interface", "re-export", STAR, {**STAR, "x/index.ts": "// x\n" + STAR["x/index.ts"]}),
    "comments-and-docstrings": ("go", "constant", "variable", {"lib.py": '"""Old."""\ngo = make(  # one\n    1)\n'},
                                {"lib.py": '"""go is new."""\n\ngo = make(1)  # two\n'}),
    "under-an-if": ("go", "constant", "variable", {"lib.py": "if A:\n    go = 1\nelse:\n    go = 2\n"},
                    {"lib.py": "# x\nif A:\n    go = 1\nelse:\n    go = 2\n"}),
    "a-list": ("go", "constant", "re-export",
               {"lib.ts": "export { a as go, b } from './x';\n", "x.ts": "export const a = 1, b = 2;\n"},
               {"lib.ts": "// x\nexport {\n  a as go,\n  b\n} from './x';\n", "x.ts": "export const a = 1, b = 2;\n"}),
    "a-mark-and-windows-line-ends": (
        "go", "hook", "const", {"lib.ts": b"\xef\xbb\xbfexport const { go, k } = make({\r\n  a: 1,\r\n});\r\n"},
        {"lib.ts": "export const { go, k } = make({\n  a: 1,\n});\n"}),
    "a-last-statement-that-looks-open": ("go", "element", "const", {"lib.ts": "export const go = document.body!"},
                                         {"lib.ts": "// x\nexport const go = document.body!"}),
    "beside-a-star-that-imports-it": ("Opts", "class", "re-export", *({
        **STAR, "x/b.ts": "import { Opts } from './a';\nexport const b = new Opts();\n"},) * 2),
    "two-stars-give-it": ("Opts", "class", "re-export", *({**STAR, "x/b.ts": STAR["x/a.ts"]},) * 2),
    "a-list-alone": ("Opts", "interface", "re-export", *({"lib.ts": "export { Opts };\n"},) * 2),
    "beside-a-package's-star-by-a-list-of-its-own": ("Opts", "class", "re-export", *({
        "lib.ts": "export { Opts } from './x';\nexport * from 'ext';\n", "x.ts": "export class Opts {}\n"},) * 2),
    "beside-a-module-loaded-later": ("Opts", "component", "class", *({
        "lib.ts": "export class Opts {}\nexport const k = lazy(() => import('./x'));\n"},) * 2),
    "beside-a-text-that-holds-an-import": ("Opts", "component", "class", *({
        "lib.ts": "export class Opts {}\nconst k = `write: import { Opts } from './x'`;\n"},) * 2),
    "beside-more-exports": ("go", "tool", "function", {"lib/__init__.py": "from .x import *\n", "lib/x.py": "__all__ = ['go']\n" + X},
                            {"lib/__init__.py": "from .x import *\n", "lib/x.py": "__all__ = ['go', 'n']\nn = 1\n" + X}),
    "a-second-name": ("go", "tool", "function", *({"lib.py": "from .x import _go\ngo = _go\n", "x.py": "def _go(a): pass\n"},) * 2),
    "through-two-stars": ("Opts", "class", "re-export", *({
        **STAR, "x/a.ts": "export * from './c';\n", "x/c.ts": "class Opts {}\nexport { Opts };\n"},) * 2),
    **{f"through-{old}-then-{new}": ("Opts", "class", "re-export", *(
        {"lib.ts": f"export {{ Opts }} from '{path}';\n", file: "export interface Opts {}\n"} for path in (old, new)))
       for old, new, file in (
           ("./x.js", "./x.js", "x.ts"), ("./x", "./x.ts", "x.ts"), ("./x/index", "./x", "x/index.ts"), ("./x", "./y/../x", "x.ts"))},
    # each of these has something beside the name that says nothing of it
    "beside-a-package's-star-by-a-list-of-types": ("Opts", "class", "re-export", *({
        "lib.ts": "export type { Opts } from './x';\nexport * from 'ext';\n", "x.ts": "export class Opts {}\n"},) * 2),
    "after-more-statements": ("go", "constant", "variable", *(
        {"lib.py": "".join(f"k{at} = 0\n" for at in range(count)) + "go = 1\ngo = go + 1\n"} for count in (7, 8))),
    "beside-a-package's-name-under-one-if": ("go", "tool", "function", *({
        "lib/__init__.py": "if A:\n    from .x import go\n    from ext import k\n", "lib/x.py": X},) * 2),
    "beside-a-new-import": ("go", "tool", "function", *(
        {"lib/__init__.py": f"from .x import go{more}\n", "lib/x.py": X} for more in ("", ", k"))),
    "beside-a-new-star-in-python": ("go", "tool", "function", *(
        {"lib/__init__.py": "def go(a): pass\n" + star, "lib/x.py": "k = 1\n"} for star in ("", "\n\nfrom .x import *\n"))),
    "beside-a-new-star": ("Opts", "component", "class", *(
        {"lib.ts": "export class Opts {}\n" + star, "x.ts": "export const k = 1;\n"} for star in ("", "export * from './x';\n"))),
    "beside-a-default-import": ("Opts", "component", "class", *({"lib.ts": "import k from 'ext';\nexport class Opts {}\n"},) * 2),
    "after-an-import-on-its-row": ("Opts", "component", "class", *({
        "lib.ts": "import { a } from 'ext'; export class Opts {}\n"},) * 2),
    "a-fallback-for-a-package": ("go", "tool", "function", *({
        "lib.py": "try:\n    from ext import alt\nexcept ImportError:\n    def go(a): pass\n"},) * 2),
    "a-fallback-for-a-name-that-never-was": ("go", "tool", "function", *({
        "lib/__init__.py": "try:\n    from .x import alt\nexcept ImportError:\n    def go(a): pass\n", "lib/x.py": "k = 1\n"},) * 2),
    "a-body-that-tries-an-import": ("go", "tool", "function", *({
        "lib/__init__.py": "def go(a):\n    try:\n        from .x import alt\n    except ImportError:\n        alt = a\n    return alt\n",
        "lib/x.py": f"alt = {value}\n"} for value in (1, 2))),
    "an-alias-in-python": ("go", "tool", "function", *({"lib/__init__.py": "from .x import k as go\n", "lib/x.py": "def k(a): pass\n"},) * 2),
    "from-the-package-above": ("go", "tool", "function", *({"lib/a/b.py": "from ..x import go\n", "lib/x.py": X},) * 2),
    "from-its-own-package-beside-a-file-of-that-name": ("go", "tool", "function", *({
        "lib/x.py": "from . import go\n", "lib/__init__.py": "def go(a): pass\n", "lib.py": "k = 1\n"},) * 2),
    "a-member-of-the-files-own-class": ("go", "tool", "variable", *_same("lib.py", "class Made:\n    go = 1\n\n\ngo = Made.go\n")),
    "a-member-of-the-files-own-object": ("Opts", "schema", "const", *_same("lib.ts", "const Made = { Opts: 1 };\nexport const Opts = Made.Opts;\n")),
    "a-second-name-in-typescript": ("Opts", "schema", "const", *_same("lib.ts", "class Impl {}\nexport const Opts = Impl;\n")),
    "a-number": ("Opts", "schema", "const", *({"lib.ts": f"export const Opts: number = 1;\nexport const k = [1, {k}];\n"} for k in "23")),
    **{f"an-import-of-{module}-in-{file}": ("go", "tool", "function", *({file: f"{line}@tool\ndef go(a): pass\n"} for line in (
        "", f"from {module} import k\n\n\n"))) for file, module in (("lib/__init__.py", "other.go"), ("lib/x.py", ".go"))},
    "an-annotated-value": ("Opts", "schema", "const", *(
        {"lib.ts": f"export const Opts: boolean = true;\nexport const k: number = 1;\nexport const {name} = true, n = 1;\n"}
        for name in ("one", "two"))),
    "a-list-of-one-module-that-grows": ("go", "tool", "function", *({
        "lib/__init__.py": f"from .go import go\n{more}", "lib/go.py": "def go(a): pass\n\n\nclass Opt: pass\n"}
        for more in ("", "from .go import Opt\n"))),
    "a-list-after-a-regular-expression": ("Opts", "schema", "const", *_same("lib.ts", "export const Opts = split(/[ ,]+/, [1]); // x\n")),
    "from-a-folder-named-as-a-file": ("Opts", "class", "re-export", *(
        {"lib.ts": "export { Opts } from './x.ts';\n", "x.ts/index.ts": "export class Opts {}\n"},) * 2),
    "from-the-folder-above": ("Opts", "class", "re-export", *(
        {"lib/a/b.ts": "export { Opts } from '../x';\n", "lib/x.ts": "export class Opts {}\n"},) * 2),
    "through-python": ("go", "tool", "function", {"lib/__init__.py": "from .x import go\n", "lib/x.py": X},
                       {"lib/__init__.py": "from .x import go\nY = 1\n", "lib/x.py": X + "\nY = 1\n"}),
}


@pytest.mark.parametrize("case", SAME_KIND)
def test_another_word_for_an_unchanged_declaration_is_no_change(tmp_path, case):
    name, kind, today, then, now = SAME_KIND[case]
    snap, diff, score = _audit(tmp_path, then, now, [_entry(name, _file(then), kind)], [(name, _file(then), today)])
    assert snap["same_declarations"] == [{"name": name, "file": _file(then)}]
    assert (_types(diff), score["drift_score"]) == ([], "CLEAN")


PASSED = {"lib.ts": "export { Opts } from './x';\n"}
STARS = {**PASSED, "x.ts": "export * from './a';\nexport * from './b';\n", "a.ts": "export class Opts {}\n"}
CARD = "import { Component, Pipe } from 'ng';\n@Component({\n  a: 1,\n})\nexport class Card {}\n"
TYPE = "export type Opts = { a: 1 };\n"
TABLE = "if TYPE_CHECKING:\n    from .x import go\nT = {'go': '.x'}\n\n\ndef __getattr__(name):\n    return load(T, name)\n"


def _either(before: str, *texts: str, file: str | None = None) -> tuple[dict, dict]:
    """A Python or a TS file as it was and as it is, each `before` and one of `texts`."""
    file = file or ("lib.ts" if before == TYPE else "lib.py")
    return tuple({file: before + text} for text in texts)


LEFT, RIGHT = "export interface Opts { a: 1 }\n", "export interface Opts { b: 1 }\n"
OTHER_KIND = {
    "a-function's-body": ("go", "tool", "function", *_either("@tool\ndef go(a):\n", "    return a\n", "    return [a]\n")),
    "a-class's-decorator-on-its-own-row": ("Card", "component", "class", {"lib.ts": CARD}, {"lib.ts": CARD.replace("@Component", "@Pipe")}),
    "a-class's-decorator-is-gone": ("Card", "component", "class", {"lib.ts": CARD.replace("@Component", "@Pipe()\n@Component")},
                                    {"lib.ts": CARD.replace("@Component({\n  a: 1,\n})", "@Pipe()")}),
    "a-later-star-gives-it-too": ("go", "tool", "function", *(
        {"lib/__init__.py": "def go(a): pass\n\n\nfrom .x import *\n", "lib/x.py": text} for text in ("k = 1\n", "class go: pass\n"))),
    "a-star-behind-it-is-new": ("go", "tool", "function", *(
        {"lib/__init__.py": "def go(a): pass\n" + text, "lib/x.py": "class go: pass\n"} for text in ("", "\n\nfrom .x import *\n"))),
    "a-star-that-no-longer-gives-it": ("go", "tool", "function", *(
        {"lib/__init__.py": "from .x import *\n", "lib/x.py": f"__all__ = [{names}]\n" + X} for names in ("'go', 'k'", "'k'"))),
    "a-star-whose-list-is-built-otherwise": ("go", "tool", "function", *(
        {"lib/__init__.py": "from .x import *\n", "lib/x.py": f"__all__ = ['k'] + {names}\n" + X} for names in ("a", "b"))),
    "a-name-made-at-run-time": ("go", "tool", "function", *_either("def go(a): pass\n\n\nglobals()", "['go'] = f(1)\n", ".update(a)\n")),
    "names-made-at-run-time": ("go", "tool", "function", *_either("def go(a): pass\n\n\nglobals()", ".update(a)\n", ".update(b)\n")),
    "a-table-that-lost-it": ("go", "tool", "function", *({"lib/__init__.py": text, "lib/x.py": X} for text in (
        TABLE, TABLE.replace("'go': '.x'", "")))),
    "two-bindings-in-another-order": ("go", "constant", "function", *_either("import a\n", "def go(a): pass\n\n\ngo = f(1)\n",
                                                                            "go = f(1)\n\n\ndef go(a): pass\n")),
    "two-imports-in-another-order": ("go", "constant", "function", *(
        {"lib/__init__.py": text, "lib/a.py": "def go(a): pass\n", "lib/b.py": "class go: pass\n"} for text in (
            "from .a import go\nfrom .b import go\n", "from .b import go\nfrom .a import go\n"))),
    "a-second-star-gives-it-now": ("Opts", "class", "re-export", {**STARS, "b.ts": "export class K {}\n"},
                                   {**STARS, "b.ts": "export class K {}\nexport class Opts {}\n"}),
    "a-class-nothing-exports-beside-a-star": ("Opts", "class", "re-export", *(
        {**STARS, "x.ts": "class Opts {}\nexport * from './a';\n", "a.ts": text} for text in (STARS["a.ts"], "export function Opts() {}\n"))),
    "a-package's-star": ("Opts", "class", "re-export", *({**STARS, "b.ts": "export * from 'ext';\n"},) * 2),
    "a-second-declarator": ("Opts", "schema", "type", *_either(TYPE, *(f"export const k = 1, Opts = f({n});\n" for n in (1, 2)))),
    "an-array-pattern": ("Opts", "schema", "type", *_either(TYPE, *(f"export const [Opts, k] = f({n});\n" for n in (1, 2)))),
    "an-import-of-a-namespace's": ("Opts", "schema", "type", *_either(TYPE, *(f"export import Opts = {n}.Opts;\n" for n in "AB"))),
    "the-second-statement-of-a-row": ("Opts", "schema", "type", *_either(TYPE, *(
        f"export const k = 1; export const Opts = f({n});\n" for n in (1, 2)))),
    "behind-a-comment-on-its-row": ("Opts", "schema", "type", *_either(TYPE, *(f"/* x */ export const Opts = f({n});\n" for n in (1, 2)))),
    "behind-a-glob-in-a-template": ("Opts", "schema", "type", *_either(TYPE, *(
        f"export const k = `a/*.ts`;\nexport const Opts = f({n});\n" for n in (1, 2)))),
    "an-import-behind-another-statement": ("Opts", "schema", "class", *(
        {"lib.ts": "f(); import { Opts } from './x'; export { Opts };\n", "x.ts": text} for text in (LEFT, RIGHT))),
    "a-with": ("go", "constant", "variable", *_either("go = None\n", *(f"with f({n}) as go: pass\n" for n in (1, 2)))),
    "a-walrus": ("go", "constant", "variable", *_either("go = None\n", *(f"if (go := f({n})): pass\n" for n in (1, 2)))),
    "a-function-that-sets-it": ("go", "constant", "variable", *_either("go = None\n\n\ndef k():\n    global go\n", *(
        f"    go = f({n})\n" for n in (1, 2)))),
    "the-second-name-of-another-kind": ("go", "tool", "function", *_either("go = _go\n", "\n\ndef _go(a): pass\n", "\n\nclass _go: pass\n")),
    "a-constant-that-is-a-second-name": ("Opts", "schema", "const", *(
        {"lib.ts": "import { Impl } from './x';\nexport const Opts = Impl;\n", "x.ts": f"export {kind} Impl {{}}\n"} for kind in ("class", "enum"))),
    "a-module-loaded-at-run-time": ("Opts", "schema", "const", *(
        {"lib.ts": "export const Opts = lazy(() => import('./x'));\n", "x.ts": text} for text in (LEFT, RIGHT))),
    "an-expression-too-deep-to-read": ("go", "constant", "variable", *({"lib.py": f"go = {'-' * 900}1\n"},) * 2),
    "more-dots-than-folders": ("go", "tool", "function", *({"sub/a.py": "from ...x import go\n", "x.py": X},) * 2),
    "a-package-of-a-file's-name": ("Opts", "class", "re-export", *({"lib.ts": "export { Opts } from 'x';\n", "x.ts": LEFT},) * 2),
    "an-index-beside-a-file-of-its-folder's-name": (
        "Opts", "class", "re-export", *({"lib.ts": "export { Opts } from './x/index';\n", "x.ts": LEFT, "x/index.ts": text}
                                        for text in (LEFT, RIGHT))),
    "another-of-two-files-that-stand": (
        "Opts", "class", "re-export", *({"lib.ts": f"export {{ Opts }} from '{path}';\n", "x.ts": LEFT, "x/index.ts": RIGHT}
                                        for path in ("./x", "./x/index"))),
    "a-path-that-may-now-name-a-new-file": (
        "Opts", "class", "re-export", {"lib.ts": "export { Opts } from './x/index';\n", "x/index.ts": LEFT},
        {"lib.ts": "export { Opts } from './x';\n", "x/index.ts": LEFT, "x.ts": RIGHT}),
    "two-files-the-path-can-name": ("Opts", "class", "re-export", *({**PASSED, "x.ts": LEFT, "x/index.ts": RIGHT},) * 2),
    "a-python-module-and-a-package-of-its-name": (
        "go", "tool", "function", *({"lib/__init__.py": "from .x import go\n", "lib/x.py": X, "lib/x/__init__.py": text}
                                    for text in (X, X.replace("go(a)", "go(a, b)")))),
    "a-field-is-gone": ("Opts", "dataclass", "class", {"lib.py": DATA}, {"lib.py": DATA.replace("    b: int = 1\n", "")}),
    "a-decorator-over-lines": ("Opts", "dataclass", "class", {"lib.py": DATA}, {"lib.py": DATA.replace("frozen", "slots")}),
    "a-parameter": ("go", "tool", "function", {"lib.py": "def go(a): pass\n"}, {"lib.py": "def go(b): pass\n"}),
    "one-of-two-definitions": ("go", "tool", "function", {"lib.py": "if A:\n    def go(a): pass\nelse:\n    def go(b): pass\n"},
                               {"lib.py": "if A:\n    def go(c): pass\nelse:\n    def go(b): pass\n"}),
    # whether the function a tool is declared in still runs, nothing here tells
    "a-tool-in-a-function": ("go", "tool", "function", {"lib.py": TOOL}, {"lib.py": TOOL.replace("    register(mcp)\n", "")}),
    "another-condition": ("go", "tool", "function", {"lib.py": "if A:\n    from .x import go\n", "x.py": X},
                          {"lib.py": "if B:\n    from .x import go\n", "x.py": X}),
    "the-file-behind-lost-it": (
        "go", "tool", "function", {"lib.py": "try:\n    from .x import go\nexcept ImportError:\n    go = None\n", "x.py": X},
        {"lib.py": "try:\n    from .x import go\nexcept ImportError:\n    go = None\n", "x.py": X[X.index("def k"):]}),
    "a-fallback-that-another-name-decides": (
        "go", "tool", "function", *({"lib.py": "try:\n    from .x import k\nexcept ImportError:\n    def go(): pass\n",
                                     "x.py": text} for text in (X, X[:X.index("def k")]))),
    "not-parsed-today": ("go", "constant", "variable", {"lib.py": "go = make()\n"}, {"lib.py": "go = make()\nprint 'x'\n"}),
    "not-utf-8-then": ("go", "constant", "variable", {"lib.py": b"# caf\xe9\ngo = make()\n"}, {"lib.py": "go = make()\n"}),
    "rust": ("go", "fn", "function", *({"lib.rs": "pub fn go() {}\n"},) * 2),
    "an-option-on-the-same-line": ("go", "hook", "const", {"lib.ts": "export const { go, k } = make(1);\n"},
                                   {"lib.ts": "export const { go, k } = make(2);\n"}),
    "text-of-an-element-after-two-slashes": (
        "go", "hook", "const", {"lib.tsx": "export const { go } = <p>http://x<b k='1'/></p>;\n"},
        {"lib.tsx": "export const { go } = <p>http://x</p>;\n"}),
    "a-member-of-an-imported-module": ("go", "function", "variable", *({
        "lib/__init__.py": "from . import _impl\n\ngo = _impl.go\n", "lib/_impl.py": made} for made in ("def go(a): pass\n", "class go: pass\n"))),
    "a-member-of-a-module-under-another-name": ("go", "function", "variable", *_same("lib.py", "import ext as _x\n\ngo = _x.go\n")),
    "a-member-of-an-imported-class": ("go", "function", "variable", *_same(
        "lib.py", "from .x import Made\n\ngo = Made.go\n", {"x.py": "class Made:\n    go = 1\n"})),
    "a-member-of-an-imported-class-in-typescript": ("Opts", "class", "const", *_same(
        "lib.ts", "import { Made } from './x';\nexport const Opts = Made.Opts;\n", {"x.ts": "export class Made {}\n"})),
    "a-member-of-a-member": ("Opts", "class", "const", *_same("lib.ts", "import * as x from 'x';\nexport const Opts = x.y.Opts;\n")),
    "a-name-that-starts-like-a-value": ("Opts", "class", "const", *_either(
        "export const Opts = trueOpts;\n", "class trueOpts {}\n", "function trueOpts() {}\n", file="lib.ts")),
    "a-name-with-another-second-name": ("Impl", "component", "class", *_either(
        "export class Impl {}\n", "export const Opts = Impl;\n", "export const Alt = Impl;\n", file="lib.ts")),
    "a-member-of-a-module-under-its-own-name": ("go", "function", "variable", *_same("lib.py", "import ext.impl\n\ngo = ext.impl.go\n")),
    "a-member-of-a-namespace": ("Opts", "class", "const", *_same(
        "lib.ts", "export const Opts = x.Opts;\nimport * as x from './x';\n", {"x.ts": "export class Opts {}\n"})),
    "a-member-of-a-module-that-a-call-loads": ("Opts", "class", "const", *_same(
        "lib.js", "const x = require('./x');\nexport const Opts = x.Opts;\n", {"x.js": "export class Opts {}\n"})),
    "a-member-of-a-package": ("useState", "hook", "const", *_same("lib.ts", "import React from 'react';\nexport const useState = React.useState;\n")),
    "an-annotated-member-of-a-package": ("useState", "hook", "const", *_same(
        "lib.ts", "import React from 'react';\nexport const useState: typeof React.useState = React.useState;\n")),
    **{f"a-second-name-{label}": ("Opts", "schema", "const", *_either(
        f"{row}\n", "class Impl {}\n", "function Impl() {}\n", file="lib.ts")) for label, row in {
            "behind-a-comment": "export const Opts = /* @__PURE__ */ Impl; // the public name",
            "before-a-web-address": "export const Opts = Impl; // see https://example.com/a",
            "behind-a-comment-and-before-a-web-address": "export const Opts = /* @__PURE__ */ Impl; // see https://example.com/a",
            "between-comments-and-before-a-web-address": "export const Opts = /* a */ Impl /* b */; // see https://example.com/a",
            "before-an-example": "export const Opts = Impl; // alias\n/**\n * import { Opts } from 'lib/opts'; // or 'lib'\n */\nexport const b = 1;",
            "before-a-row-of-two-comments": "export const Opts = Impl; // alias\n/* eslint-disable */ // generated"}.items()},
    **{f"a-member-before-a-web-address-in-{label}": ("Opts", "class", "const", *_same(
        "lib.ts", f"import * as x from './x';\nexport const Opts = x.Opts; // {rest}\n", {"x.ts": "export class Opts {}\n"}))
       for label, rest in (("its-comment", "see https://example.com/a"), ("the-next", "alias\n/** See https://example.com/a */\nexport const b = 1;"))},
    "a-list-between-comments": ("Opts", "component", "re-export", *(
        {"lib.ts": "export { Opts } /* the options */ from './x'; // public\n", "x.ts": made} for made in (LEFT, RIGHT))),
    "an-annotated-second-name": ("Opts", "class", "const", *_either(
        "export const Opts: () => void = Impl;\n", "class Impl {}\n", "function Impl() {}\n", file="lib.ts")),
    "an-annotated-second-name-in-python": ("go", "tool", "variable", *_either("go: Made = _go\n", "\n\ndef _go(a): pass\n", "\n\nclass _go: pass\n")),
    **{f"a-regular-expression-behind-{label}": ("Opts", "component", "const", *(
        {"lib.ts": f"export const Opts = {code.replace('RE', '/[ //]+/').replace('MADE', made)};\n"} for made in ("() => 1", "class {}")))
       for label, code in {
           "a-comma": "f(1, RE, MADE)", "an-equals-sign": "RE.test(MADE)", "a-colon": "f({ a: RE, b: MADE })", "a-bracket": "[RE, MADE]",
           "a-not": "!RE.test(MADE)", "an-and": "a && RE.test(MADE)", "an-or": "a || RE.test(MADE)", "a-question-mark": "a ? RE : MADE",
           "a-brace": "() => { RE.test(MADE); }", "a-closing-brace": "() => {\n  if (a) {} RE.test(MADE);\n  if (b) {} /]/.test(b);\n}",
           "a-semicolon": "() => { a(); RE.test(MADE); }", "an-arrow": "() => RE.test(MADE)", "a-return": "() => { return RE.test(MADE); }",
           "the-start-of-a-row": "f(\n    RE, MADE)"}.items()},
    "a-regular-expression-with-two-slashes": ("Opts", "component", "const", *(
        {"lib.ts": f"export const Opts = split(/[ //]+/, {made});\n"} for made in ("() => 1", "class {}"))),
    "a-regular-expression-that-opens-no-comment": ("Opts", "component", "const", *(
        {"lib.ts": f"export const Opts = split(/[ /*]+/, {made});\n/** k */\nexport const k = 1;\n"}
        for made in ("() => 1", "class {}"))),
    "a-name-the-import-of-a-module-takes": ("go", "tool", "function", *({
        "lib/__init__.py": f"from .x import go\n{more}", "lib/x.py": "def go(a): pass\n", "lib/go.py": "class Opt: pass\n"}
        for more in ("", "from .go import Opt\n"))),
    "a-name-the-import-of-a-module-takes-in-full": ("go", "tool", "function", *({
        "lib/__init__.py": f"from .x import go\n{more}", "lib/x.py": "def go(a): pass\n", "lib/go.py": "class Opt: pass\n"}
        for more in ("", "import lib.go\n"))),
    "a-name-the-import-of-a-module-no-longer-takes": ("go", "tool", "function", *({
        "lib/__init__.py": made, "lib/x.py": "def go(a): pass\n", "lib/go.py": "class Opt: pass\n"}
        for made in ("from .x import go\nfrom .go import Opt\n", "from .go import Opt\nfrom .x import go\n"))),
    "a-template-literal": ("go", "hook", "const", {"lib.ts": "export const { go } = f`\n  // 1\n`;\n"},
                           {"lib.ts": "export const { go } = f`\n  // 2\n`;\n"}),
    "a-member-made-optional": ("Opts", "type", "interface", {"lib.ts": "export interface Opts {\n  a: string;\n}\n"},
                               {"lib.ts": "export interface Opts {\n  a?: string;\n}\n"}),
    "after-a-slash-star-in-a-regular-expression": (
        "Opts", "type", "interface", {"lib.ts": "const re = /[/*]/;\nexport interface Opts {\n  a: 1;\n  b: 1; /* x */\n}\n"},
        {"lib.ts": "const re = /[/*]/;\nexport interface Opts {\n  a: 1;\n  b: 2; /* x */\n}\n"}),
    "after-an-arrow-that-goes-on": ("go", "hook", "const", {"lib.ts": ARROW}, {"lib.ts": ARROW.replace("return a", "return 1")}),
    "one-overload": ("go", "component", "function",
                     {"lib.ts": "export function go(a: 1): void;\nexport function go(a: 2): void;\nexport function go(a: any) {}\n"},
                     {"lib.ts": "export function go(a: 1): void;\nexport function go(a: 3): void;\nexport function go(a: any) {}\n"}),
    "the-declaration-behind": ("Opts", "interface", "re-export", {**PASSED, "x.ts": "export interface Opts { a: 1 }\n"},
                               {**PASSED, "x.ts": "export interface Opts { a: 2 }\n"}),
    "two-files-behind": ("Shown", "interface", "re-export", DEEP,
                         {**DEEP, "deep/index.ts": "export interface Opts {\n  a?: string;\n}\n"}),
    "behind-a-star": ("Opts", "class", "re-export", STAR, {**STAR, "x/a.ts": "export class Opts { a = 2 }\n"}),
    "a-star-that-imports-another": (
        "Opts", "class", "re-export", {**STAR, "x/b.ts": "import { Opts } from './c';\n", "x/c.ts": "export class Opts {}\n"},
        {**STAR, "x/a.ts": "export class Opts { a = 2 }\n", "x/b.ts": "import { Opts } from './c';\n",
         "x/c.ts": "export class Opts {}\n"}),
    "another-star": ("Opts", "class", "re-export", STAR, {**STAR, "x/index.ts": "export * from './a';\nexport * from './c';\n"}),
    "a-star-of-types-now": ("Opts", "class", "re-export", STAR,
                            {**STAR, "x/index.ts": "export type * from './a';\nexport * from './b';\n"}),
    "a-default-import-beside-a-star": ("Shown", "class", "re-export", *({
        "lib.ts": "import Opts from './y';\nexport * from './x';\nexport { Opts as Shown };\n", "x.ts": "export class Opts {}\n",
        "y.ts": "export default f(1);\n"},) * 2),
    "a-namespace-beside-a-star": ("Shown", "class", "re-export", *({
        "lib.ts": "import * as Opts from './y';\nexport * from './x';\nexport { Opts as Shown };\n",
        "x.ts": "export class Opts {}\n", "y.ts": "export const a = 1;\n"},) * 2),
    "a-default-export-beside-a-star": (
        "Opts", "class", "re-export", {"lib.ts": "export { default as Opts } from './x';\n",
                                       "x.ts": "export default f(1);\nexport * from './y';\n", "y.ts": "class Y {}\nexport { Y as default };\n"},
        {"lib.ts": "export { default as Opts } from './x';\n", "x.ts": "export default f(2);\nexport * from './y';\n",
         "y.ts": "class Y {}\nexport { Y as default };\n"}),
    "a-file-outside-the-source": ("Opts", "class", "re-export", {"lib.ts": "export { Opts } from '../outside';\n"},
                                  {"lib.ts": "export { Opts } from '../outside';\n", "../outside.ts": "export class Opts {}\n"}),
    "a-star-gives-no-default": ("Opts", "class", "re-export", *({
        **STAR, "lib.ts": "export { default as Opts } from './x';\n", "x/a.ts": "export default class Opts {}\n"},) * 2),
    "a-type-alone-now": ("Opts", "class", "re-export", {**PASSED, "x.ts": "export class Opts {}\n"},
                         {"lib.ts": "export type { Opts } from './x';\n", "x.ts": "export class Opts {}\n"}),
    "a-type-alone-in-the-list": ("Opts", "class", "re-export", {**PASSED, "x.ts": "export class Opts {}\n"},
                                 {"lib.ts": "export { type Opts } from './x';\n", "x.ts": "export class Opts {}\n"}),
    "the-import-of-a-local-list": (
        "Shown", "class", "re-export", {"lib.ts": "import { Opts } from './x';\nexport { Opts as Shown };\n", "x.ts": "export class Opts {}\n"},
        {"lib.ts": "import type { Opts } from './x';\nexport { Opts as Shown };\n", "x.ts": "export class Opts {}\n"}),
    "another-module": ("Opts", "class", "re-export", {**PASSED, "x.ts": "export class Opts {}\n", "y.ts": "export class Opts {}\n"},
                       {"lib.ts": "export { Opts } from './y';\n", "x.ts": "export class Opts {}\n", "y.ts": "export class Opts {}\n"}),
    "another-source-name": ("Opts", "class", "re-export", {"lib.ts": "export { A as Opts } from './x';\n", "x.ts": "export class A {}\nexport class B {}\n"},
                            {"lib.ts": "export { B as Opts } from './x';\n", "x.ts": "export class A {}\nexport class B {}\n"}),
    "a-package's-declaration": ("Opts", "interface", "re-export", *({"lib.ts": "export { Opts } from 'ext/types';\n"},) * 2),
    # a default export is never followed, so this one keeps the grade it always had
    "a-default-export": ("Opts", "component", "re-export", *({
        "lib.ts": "export { default as Opts } from './x';\n", "x.ts": "const Opts = f(1);\nexport default Opts;\n"},) * 2),
    "a-default-export-by-that-name": ("default", "function", "class", *(
        {"lib.ts": f"{text}\nexport default Opts;\n"} for text in ("function Opts() {}", "class Opts {}"))),
    "a-file-of-the-package-it-comes-from": ("text", "function", "re-export", *(  # lib/ops/__init__.py never names it
        {"lib/__init__.py": "from .ops import text\n", "lib/ops/__init__.py": "k = 1\n", "lib/ops/text.py": text}
        for text in ("def go(a): pass\n", "class go: pass\n"))),
    "a-star-that-never-gives-it": ("Opts", "class", "re-export", *({"lib.ts": "export * from './x';\n", "x.ts": "export const k = 1;\n"},) * 2),
    "a-tried-star-that-never-gives-it": ("go", "tool", "function", *({
        "lib/__init__.py": "try:\n    from .x import *\n    from .x import k\nexcept ImportError:\n    pass\n",
        "lib/x.py": "k = 1\n"},) * 2),
    "a-star-whose-names-are-made-at-run-time": ("go", "tool", "function", *({
        "lib/__init__.py": "def go(a): pass\n\n\nfrom .x import *\n", "lib/x.py": f"globals()['go'] = f({value})\n"} for value in (1, 2))),
    "a-star-under-an-if-gives-it-too": ("go", "tool", "function", *({
        "lib/__init__.py": "def go(a): pass\n\n\nif A:\n    from .x import *\n", "lib/x.py": text} for text in ("k = 1\n", "class go: pass\n"))),
    "a-package-or-nothing": ("go", "module", "variable", *({"lib.py": "try:\n    import go\nexcept ImportError:\n    go = None\n"},) * 2),
    "a-class-made-in-a-function": ("go", "tool", "class", *({
        "lib.py": "__all__ = ['make']\n\n\ndef make():\n    class go:\n        pass\n    return go\n"},) * 2),
    "a-module-loaded-by-require": ("Opts", "class", "const", *({"lib.ts": "export const Opts = require('ext').Opts;\n"},) * 2),
    "a-name-that-is-a-text-there": ("Opts", "class", "re-export", *({
        "lib.ts": f"import {{ '{name}' as Opts }} from './x';\nexport {{ Opts }};\n", "x.ts": "export class A {}\n"} for name in ("a b", "b c"))),
    "after-a-text-that-looks-like-a-comment": ("Opts", "component", "class", *({
        "lib.ts": f"export class Opts {{}}\nconst k = `\n/* `;\nlet a = Opts.{name};\n"} for name in ("one", "two"))),
    "a-path-no-folder-can-hold": ("Opts", "class", "re-export", {**PASSED, "x.ts": "export class Opts {}\n"},
                                  {"lib.ts": f"export {{ Opts }} from './{'x' * 300}';\n", "x.ts": "export class Opts {}\n"}),
    "a-namespace-of-a-file-with-a-star": ("Opts", "namespace", "re-export", *({
        "lib.ts": "export * as Opts from './x';\n", "x.ts": "export * from './y';\n" + text, "y.ts": "export const b = 1;\n"}
        for text in ("export const a = 1;\n", ""))),
    "two-files-in-a-circle": ("Opts", "class", "re-export", *({**PASSED, "x.ts": "export { Opts } from './lib';\n"},) * 2),
    "a-namespace": ("Opts", "namespace", "re-export", *({"lib.ts": "export * as Opts from './x';\n", "x.ts": "export const a = 1;\n"},) * 2),
}


@pytest.mark.parametrize("case", OTHER_KIND)
def test_a_declaration_nothing_proves_the_same_keeps_its_changed_type(tmp_path, case):
    name, kind, today, then, now = OTHER_KIND[case]
    snap, diff, _ = _audit(tmp_path, then, now, [_entry(name, _file(then), kind)], [(name, _file(then), today)])
    assert snap["same_declarations"] == [] and _types(diff) == [name]


def test_a_name_once_unproven_is_so_for_the_next_entry(tmp_path):
    files = {"a.ts": "export { Opts } from './x';\n", "x.ts": "export { Opts } from 'ext';\n",
             **dict.fromkeys(("b.ts", "c.ts"), "export class Opts {}\nexport * from './x';\n")}
    snap, diff, _ = _audit(tmp_path, files, files, [_entry("Opts", file, "type") for file in ("a.ts", "b.ts", "c.ts")],
                           [("Opts", "a.ts", "re-export"), ("Opts", "b.ts", "class"), ("Opts", "c.ts", "class")])
    assert (snap["same_declarations"], _types(diff)) == ([], ["Opts"] * 3)


@pytest.mark.parametrize("now", [{"lib.py": "from .x import go\n", "x.py": X}, {"lib.py": "k = 1\n", "x.py": X}],
                         ids=["nothing-changed", "its-import-is-gone"])
def test_an_export_the_audit_does_not_find_stays_removed(tmp_path, now):
    """Whatever its source says: the proof is for another type word alone."""
    _, diff, score = _audit(tmp_path, {"lib.py": "from .x import go\n", "x.py": X}, now, [_entry("go", "lib.py", "function")])
    assert (_names(diff, "removed"), score["drift_score"]) == (["go"], "CRITICAL")


@pytest.mark.parametrize("header", [dict(source_commit=None), dict(clone="work/lib"), dict(source_commit="a" * 40)],
                         ids=["no-commit", "not-a-clone", "a-commit-git-lacks"])
def test_without_the_maps_commit_a_changed_type_keeps_its_grade(tmp_path, header):
    files = {"lib.py": DATA}
    _, diff, score = _audit(tmp_path, files, files, [_entry("Opts", "lib.py", "dataclass")], [("Opts", "lib.py", "class")], **header)
    assert (_types(diff), score["drift_score"]) == (["Opts"], "CRITICAL")


def _git_calls(monkeypatch) -> list:
    calls, run = [], snapshot.subprocess.run
    monkeypatch.setattr(snapshot.subprocess, "run", lambda args, *rest, **more: calls.append(args) or run(args, *rest, **more))
    return calls


def test_git_reads_a_barrel_once_however_many_names_it_passes_on(tmp_path, monkeypatch):
    """One process for each name and star took minutes for a barrel of 50 stars and 200 names."""
    counts = []
    for size in (2, 20):
        names = [f"C{at}" for at in range(size)]
        files = {"lib.ts": f"export {{ {', '.join(names)} }} from './x';\n", "x.ts": "".join(
            f"export * from './s{at}';\n" for at in range(size)), **{f"s{at}.ts": f"export class {name} {{}}\n" for at, name in enumerate(names)}}
        with monkeypatch.context() as patch:
            calls = _git_calls(patch)
            snap, _, _ = _audit(tmp_path / str(size), files, files, [_entry(name, "lib.ts", "class") for name in names],
                                [(name, "lib.ts", "re-export") for name in names])
        assert len(snap["same_declarations"]) == size
        counts.append(len(calls))
    assert counts[0] == counts[1]


@pytest.mark.parametrize("size, steps", [(40, (1, 2)), (450, (1,))], ids=["barrels-that-star-each-other", "a-long-row"])
def test_a_name_is_not_followed_through_files_without_end(tmp_path, monkeypatch, size, steps):
    """Every path of such a circle was walked again, and a long row of stars ended the audit in a RecursionError."""
    files = {**PASSED, "x.ts": "export * from './s0';\n", **{f"s{at}.ts": "".join(
        f"export * from './s{(at + step) % size}';\n" for step in steps) for at in range(size)}}
    monkeypatch.setattr(snapshot, "MOST_FILES", 60)
    calls = _git_calls(monkeypatch)
    snap, diff, _ = _audit(tmp_path, files, files, [_entry("Opts", "lib.ts", "class")], [("Opts", "lib.ts", "re-export")])
    assert (snap["same_declarations"], _types(diff)) == ([], ["Opts"]) and len(calls) < 150


def test_a_default_export_asks_git_for_nothing_more(tmp_path, monkeypatch):
    calls = _git_calls(monkeypatch)
    files = {"lib.ts": "export { default as Opts } from './x';\n", "x.ts": "export default f(1);\n"}
    _audit(tmp_path, files, files, [_entry("Opts", "lib.ts", "class")], [("Opts", "lib.ts", "re-export")])
    assert not [args for args in calls if "x.ts" in str(args)] and len([args for args in calls if "--batch" in args]) == 0


# --------------------------------------------------------------------------
# an export the map names with its module's path
# --------------------------------------------------------------------------

TEXT = "class Splitter:\n    def __init__(self, size):\n        pass\n\n\ndef cut(a):\n    pass\n"


def _splitter(tmp_path, then=TEXT, now="# x\n" + TEXT, name="ops.text.Splitter", file="lib/ops/text.py", kind="class",
              today="class", plain="Splitter", more=()):
    return _audit(tmp_path, {file: then}, {file: now}, [_entry(name, file, kind), *more], [(plain, file, today)])


def test_a_name_with_its_modules_path_is_the_plain_export(tmp_path):
    """One export, neither removed nor added, and compared under its plain name."""
    snap, diff, score = _splitter(tmp_path)
    assert snap["variants"] == [{"name": "ops.text.Splitter", "base": "Splitter", "file": "lib/ops/text.py"}]
    assert ([diff["summary"][key] for key in ("added", "removed", "folded_variants")], score["drift_score"]) == \
        ([0, 0, 1], "CLEAN")
    assert not [gap for gap in snap["extraction_gaps"] + snap["unchecked"] if gap["name"] == "ops.text.Splitter"]


@pytest.mark.parametrize("row", [
    dict(name="ops.Splitter", file="lib/ops/__init__.py"), dict(then="import text\n" + TEXT),
    dict(then=TEXT + "\n\ndef text():\n    pass\n"),
], ids=["in-a-package's-own-file", "beside-a-module-of-its-name", "beside-a-function-of-its-name"])
def test_what_has_no_members_is_no_bar_to_a_pair(tmp_path, row):
    _, diff, score = _splitter(tmp_path, **row)
    assert ([diff["summary"][key] for key in ("added", "removed", "folded_variants")], score["drift_score"]) == \
        ([0, 0, 1], "CLEAN")


def test_the_type_of_such_a_pair_is_compared_and_proven(tmp_path):
    data = DATA.replace("Opts", "Splitter")
    for folder, now, graded in (("same", "# x\n" + data, []), ("lost", data.replace("    b: int = 1\n", ""), ["Splitter"])):
        _, diff, _ = _splitter(tmp_path / folder, data, now, kind="dataclass")
        assert (_types(diff), diff["removed"]) == (graded, [])


@pytest.mark.parametrize("row", [
    dict(name="ops.text.Card.Splitter"), dict(name="other.Splitter"),
    dict(name="ops.text.Splitter", then="from .x import Splitter\n"),
    dict(name="ops.text.Splitter", then="def cut():\n    class Splitter:\n        pass\n"),
    dict(name="ops.text.Splitter", then=TEXT + "\n\nclass text:\n    class Splitter:\n        pass\n"),
    dict(name="ops.text", kind="module", plain="text", then=TEXT + "\n\ndef text():\n    pass\n"),
    dict(name="ops.Splitter", file="lib/ops/_text.py"), dict(name="ops.text.Splitter", then="from ._x import text\n" + TEXT),
    dict(name="ops.text.Splitter", then="text = Card()\n" + TEXT),
], ids=["a-longer-name", "another-module", "only-imported-then", "inside-a-function-then", "a-member-of-a-class", "a-module",
        "a-package's-public-name", "a-member-of-an-imported-class", "a-member-of-a-value"])
def test_a_dotted_name_that_may_be_something_else_is_no_pair(tmp_path, row):
    snap, diff, _ = _splitter(tmp_path, **row)
    assert snap["variants"] == [] and _names(diff, "added") == [row.get("plain", "Splitter")]


def test_a_dotted_name_the_snapshot_holds_stands_for_itself(tmp_path):
    """A reader may record the export under the map's own name."""
    file, names = "lib/ops/text.py", ("ops.text.Splitter", "Splitter")
    snap, diff, _ = _audit(tmp_path, {file: TEXT}, {file: TEXT}, [_entry(names[0], file, "class")],
                           [(name, file, "class") for name in names])
    assert (snap["variants"], diff["removed"], _names(diff, "added")) == ([], [], ["Splitter"])


def test_a_file_the_runner_could_not_read_gives_no_pair(tmp_path):
    """Until a reader has read it, what the runner found there is not all it holds."""
    file = "lib/ops/text.py"
    snap, _, _ = _audit(tmp_path, {file: TEXT}, {file: TEXT}, [_entry("ops.text.Splitter", file, "class")],
                        [("Splitter", file, "class")], issues=[{"file": file, "issue": "syntax-error"}])
    assert ([item["status"] for item in snap["files"]], snap["variants"]) == (["parse-failed"], [])


def test_a_plain_entry_with_no_file_beside_the_pair_is_the_same_export(tmp_path):
    """cocoindex's map holds `Chunk` with no file and `resources.chunk.Chunk`: one export under two entries."""
    snap, diff, score = _splitter(tmp_path, more=[_entry("Splitter", None, "class")])
    assert (len(snap["variants"]), diff["removed"], diff["added"], score["drift_score"]) == (1, [], [], "CLEAN")


@pytest.mark.parametrize("name", ["ops.text.Splitter", "Splitter_def"])
@pytest.mark.parametrize("kind", [None, "", ["class"], 5])
@pytest.mark.parametrize("more", [[], [("Splitter", None, "class")], [("Splitter", None, None)], [("Splitter", None, "")],
                                  [("Splitter", "lib/ops/text.py", None)]],
                         ids=["alone", "beside-one-with-no-file", "neither-with-a-type", "beside-an-empty-type", "beside-the-plain-one"])
def test_an_entry_with_no_type_word_is_folded_without_a_stop(tmp_path, name, kind, more):
    """A map may lack a type or hold no text there: no entry without a file is this export on that alone."""
    snap, diff, _ = _splitter(tmp_path, name=name, kind=kind, more=[_entry(*each) for each in more])
    assert [item["name"] for item in snap["variants"]] == [name] and diff["added"] == []
    assert _names(diff, "removed") == [each[0] for each in more if each[1] is None]


def test_a_plain_entry_with_no_file_is_not_the_one_the_map_gives_a_file(tmp_path):
    _, diff, _ = _splitter(tmp_path, more=[_entry("Splitter", "lib/ops/text.py", "class"), _entry("Splitter", None, "class")])
    assert (_names(diff, "removed"), diff["added"]) == (["Splitter"], [])


def test_a_plain_entry_of_another_type_with_no_file_is_not_the_pair(tmp_path):
    """Another file's function of that name went, and only this entry stood for it."""
    files = {"lib/ops/text.py": TEXT, "lib/other.py": "def Splitter(): pass\n"}
    _, diff, score = _audit(tmp_path, files, {**files, "lib/other.py": "k = 1\n"}, [
        _entry("ops.text.Splitter", "lib/ops/text.py", "class"), _entry("Splitter", None, "function")],
        [("Splitter", "lib/ops/text.py", "class")])
    assert (_names(diff, "removed"), score["drift_score"]) == (["Splitter"], "CRITICAL")


def test_a_plain_entry_with_no_file_may_be_another_files_export(tmp_path):
    """Its name stands in two files, so the map still has to say which one it means."""
    files = {"lib/ops/text.py": TEXT, "lib/other.py": TEXT}
    entries = [_entry("ops.text.Splitter", "lib/ops/text.py", "class"), _entry("Splitter", None, "class"),
               _entry("Splitter", "lib/other.py", "class")]
    _, diff, _ = _audit(tmp_path, files, files, entries, [("Splitter", file, "class") for file in files])
    assert (_names(diff, "no_source_file"), diff["removed"], diff["added"]) == (["Splitter"], [], [])


# --------------------------------------------------------------------------
# a module's entry, and the kind a gap carries
# --------------------------------------------------------------------------


PACKAGE = pytest.mark.parametrize("name", ["lib_x (package)", "lib_x (module)", "lib_x", "lib-x", "@acme/lib-x (Package)",
                                           "src.lib_x", "src.lib-x (package)"])


@PACKAGE
def test_a_module_entry_stands_while_its_file_does(tmp_path, name):
    entry = _entry(name, "src/lib_x/__init__.py", "module")
    _, diff, score = _audit(tmp_path / "kept", {"src/lib_x/__init__.py": "a = 1\n"}, {"src/lib_x/__init__.py": "b = 1\n"}, [entry])
    assert (diff["removed"], score["drift_score"]) == ([], "CLEAN")
    _, diff, score = _audit(tmp_path / "gone", {"src/lib_x/__init__.py": "a = 1\n"}, {"src/lib_x/b.py": "b = 1\n"}, [entry])
    assert (_names(diff, "removed"), score["drift_score"]) == ([name], "CRITICAL")


@PACKAGE
def test_update_skill_keeps_a_module_entry_while_its_file_stands(tmp_path, name):
    """Its baseline gaps hold the entry at line 1: one they leave out reads as a deleted export."""
    tree, entry = _put(tmp_path, {"src/lib_x/__init__.py": "b = 1\n"}), _entry(name, "src/lib_x/__init__.py", "module")
    found = manifests.baseline_gaps({"entries": [entry]}, {"exports": []}, [entry["source_file"]], tree, manifests._verifier())
    assert ([(gap["name"], gap["line"]) for gap in found["gaps"]], found["unchecked"]) == ([(name, 1)], [])


OWN_NAME = {"pkg.cli": ("pkg/cli.py", "import click\n\n\n@click.command()\ndef cli():\n    pass\n", "cli", "function"),
            "pkg.app": ("pkg/app.py", "from fastapi import FastAPI\n\napp = FastAPI()\n", "app", "variable"),
            "pkg.config": ("pkg/config/__init__.py", "from .c import Config\n\nconfig = Config()\n", "config", "variable"),
            "cli (module)": ("pkg/cli.py", "k = 1\n\n\ndef cli(): pass\n", "cli", "function"),
            "my-lib": ("my_lib/index.ts", "// x\nexport const my_lib = 1;\n", "my_lib", "const")}


@pytest.mark.parametrize("name", OWN_NAME)
def test_a_module_entry_is_its_file_and_no_declaration_of_its_last_word(tmp_path, name):
    """cli.py declares `cli` too: an entry that says by its path that it is the module is at line 1, in both helpers."""
    file, text, word, kind = OWN_NAME[name]
    entries, files = [_entry(name, file, "module"), _entry(word, file, kind)], {file: text}
    snap, diff, score = _audit(tmp_path, files, {file: text + ("// x\n" if file.endswith("ts") else "# x\n")}, entries, [(word, file, kind)])
    assert (snap["extraction_gaps"], diff["removed"], diff["changed"], score["drift_score"]) == ([], [], [], "CLEAN")
    found = manifests.baseline_gaps({"entries": entries}, {"exports": []}, [file], tmp_path / "tree", manifests._verifier())
    line = next(at for at, row in enumerate(text.split("\n"), 1) if re.search(rf"\b{word}(?: =|\()", row))
    assert ({gap["name"]: gap["line"] for gap in found["gaps"]}, found["unchecked"]) == ({name: 1, word: line}, [])


def test_a_module_entry_of_the_plain_name_is_still_found_where_its_file_declares_it(tmp_path):
    file, text, *_ = OWN_NAME["pkg.cli"]
    tree, entry = _put(tmp_path, {file: text}), _entry("cli", file, "module")
    found = manifests.baseline_gaps({"entries": [entry]}, {"exports": []}, [file], tree, manifests._verifier())
    assert [(gap["name"], gap["line"]) for gap in found["gaps"]] == [("cli", 5)]


@pytest.mark.parametrize("name, file, then", [
    ("Events", "src/events.ts", "export namespace Events {}\n"), ("FooBar", "src/foo-bar.ts", "export namespace FooBar {}\n"),
    ("Events", "src/events/index.ts", "export * as Events from './e';\n"), ("foobar", "src/foo_bar.py", "foobar = make()\n")])
def test_a_namespace_named_like_its_file_is_not_the_file(tmp_path, name, file, then):
    _, diff, score = _audit(tmp_path, {file: then + "k = 1\n"}, {file: "k = 1\n"}, [_entry(name, file, "module")])
    assert (_names(diff, "removed"), score["drift_score"]) == ([name], "CRITICAL")


@pytest.mark.parametrize("name, file, stands", [
    ("ops.text", "lib/ops/text/__init__.py", True), ("lib.ops.text", "lib/ops/text/__init__.py", True),
    ("ops.text", "lib/ops/text.py", True), ("ops.text", "lib/ops/text/index.ts", True), ("lib.foo.bar", "lib/foo.bar.ts", False),
    ("lib.text", "lib/ops/text/__init__.py", False), ("lib.ops", "lib/ops/text/__init__.py", False),
    ("ps.text", "lib/ops/text/__init__.py", False), ("lib.ops", "lib/ops/text.py", False),
    ("a.lib.ops.text", "lib/ops/text/__init__.py", False)])
def test_a_dotted_module_entry_is_the_end_of_its_files_path(tmp_path, name, file, stands):
    """Any other is for a read by eye: no gap of the baseline settles it."""
    tree, entry = _put(tmp_path, {file: "b = 1\n"}), _entry(name, file, "package")
    found = manifests.baseline_gaps({"entries": [entry]}, {"exports": []}, [file], tree, manifests._verifier())
    assert [[gap["name"] for gap in found[key]] for key in ("gaps", "unchecked")] == ([[name], []] if stands else [[], [name]])


def test_an_export_named_as_its_file_is_no_module(tmp_path):
    tree, entry = _put(tmp_path, {"lib/text.py": "k = 1\n\n\nclass Text:\n    pass\n"}), _entry("Text", "lib/text.py", "class")
    found = manifests.baseline_gaps({"entries": [entry]}, {"exports": []}, ["lib/text.py"], tree, manifests._verifier())
    assert [(gap["name"], gap["line"]) for gap in found["gaps"]] == [("Text", 4)]


def test_a_package_under_any_other_name_is_still_reported(tmp_path):
    files = {"src/index.ts": "export const a = 1;\n"}
    _, diff, _ = _audit(tmp_path, files, files, [_entry("@acme/core", "src/index.ts", "module")])
    assert _names(diff, "removed") == ["@acme/core"]


def test_a_gap_the_runner_lists_carries_the_maps_kind(tmp_path):
    """The read by eye records the kind a gap gives: without one it wrote its own word, and step 3 a changed type."""
    tree = _put(tmp_path, {"lib.py": "from ext import go\n"})
    gaps = [{"name": "go", "file": "lib.py", "line": 1, "entry": "lib.py"}, *(
        {"name": name, "file": None, "line": None, "entry": "lib.py"} for name in ("one", "two", "k"))]
    entries = [_entry("go", "lib.py", "sentinel"), _entry("one", "a.py", "namespace"), _entry("two", "a.py", "class"),
               _entry("two", "b.py", "type")]
    runner = {"status": "ok", "exports": [], "entry_point_diff": {"extraction_gaps": gaps}}
    snap = snapshot.build(tree, "Forge", "t", {"entries": entries}, runner, [], [])
    assert {gap["name"]: gap.get("export_type") for gap in snap["extraction_gaps"] if gap["entry"]} == \
        {"go": "sentinel", "one": "namespace", "two": None, "k": None}


def test_a_gap_the_map_gives_keeps_its_own_kind(tmp_path):
    """A map that holds an export twice, by two type words: its gap carries the first, as before."""
    tree = _put(tmp_path, {"lib.py": "go = object()\n"})
    snap = snapshot.build(tree, "Forge", "t", {"entries": [_entry("go", "lib.py", kind) for kind in ("sentinel", "class")]},
                          {"status": "ok", "exports": []}, [], [])
    assert [(gap["name"], gap.get("export_type")) for gap in snap["extraction_gaps"]] == [("go", "sentinel")]
