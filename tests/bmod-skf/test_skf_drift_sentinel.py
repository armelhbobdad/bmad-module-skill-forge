#!/usr/bin/env python3
"""Tests for skf-drift-sentinel.py.

Each pair is two small source trees, the pin and upstream, whose differences
are written beside them: skf-extract-public-api.py reads both, and compare()
must name exactly those. The names that only look different (moved, formatted
otherwise, another body or value) sit in the same trees as the ones that
changed. The refusals and the lookup in the skill's files need no extraction,
or edit one.
"""

from __future__ import annotations

import contextlib
import copy
import importlib.util
import io
import itertools
import json
import random
import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SCRIPTS = REPO / "skills" / "bmod-skf" / "scripts"


def _script(name: str, filename: str):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


mod = _script("skf_drift_sentinel", "skf-drift-sentinel.py")
extractor = _script("skf_extract_public_api_for_drift", "skf-extract-public-api.py")

# The ast-grep the extractor must find: package.json's pin, or its minimum (test/ast_grep_pin.py).
_AST_GREP_PIN_SPEC = importlib.util.spec_from_file_location("ast_grep_pin", REPO / "test" / "ast_grep_pin.py")
AST_GREP_PIN = importlib.util.module_from_spec(_AST_GREP_PIN_SPEC)
_AST_GREP_PIN_SPEC.loader.exec_module(AST_GREP_PIN)
# The scripts the commands find the skills, ask a remote, read a source and clean a text with.
NO_ANSWER = {"skf-preflight.py", "skf-skill-inventory.py", "skf-check-workspace-drift.py", "skf-source-tree.py",
             "skf-skill-check.py"}
needs_ast_grep = pytest.mark.skipif(AST_GREP_PIN.binary() is None,
                                    reason="no ast-grep of the version package.json pins")


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------


def _write(root: Path, files: dict[str, str | bytes]) -> Path:
    """Write `files` under `root` as bytes, so they keep their line ends on Windows."""
    for rel, content in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content if isinstance(content, bytes) else content.encode("utf-8"))
    return root


def _extract(root: Path, files: dict[str, str | bytes], *flags: str) -> dict:
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        extractor.main(["--mode", "full", "--source-root", str(_write(root, files)), "--head-cap", "0", *flags])
    return json.loads(out.getvalue())


def _pair(root: Path, pinned: dict, upstream: dict, *flags: str) -> tuple[dict, dict]:
    return _extract(root / "pin", pinned, *flags), _extract(root / "up", upstream, *flags)


def _skill(root: Path, text: str = "# demo\n", **references: str) -> Path:
    return _write(root / "skill", {"SKILL.md": text, **{f"references/{k}.md": v for k, v in references.items()}})


def _compare(root: Path, pinned: dict, upstream: dict, *flags: str, skill: str = "# demo\n") -> dict:
    result, reason = mod.compare(*_pair(root, pinned, upstream, *flags), _skill(root, skill))
    assert reason is None
    return result


def _names(result: dict, key: str) -> list[str]:
    return [item["name"] for item in result["names"][key]]


def _news(result: dict) -> list[str]:
    return [name for key in ("added", "removed", "changed") for name in _names(result, key)]


TS_MANIFEST = json.dumps({"name": "demo", "exports": {".": "./src/index.ts"}})


def _ts(**modules: str) -> dict[str, str]:
    """A package whose entry point is src/index.ts, with `modules` under src/."""
    return {"package.json": TS_MANIFEST, **{f"src/{name}.ts": text for name, text in modules.items()}}


def _py(**modules: str) -> dict[str, str]:
    return {f"demo/{name}.py": text for name, text in modules.items()}


# --------------------------------------------------------------------------
# A Python and a TypeScript pair: every name says what happens to it
# --------------------------------------------------------------------------

PYTHON_PIN = _py(
    __init__=(
        "from .api import (added_parameter, body_only, case_default, constant, fewer_bases, formatted, gone,\n"
        "    grew_async, hidden_later, lost_return, new_default, one_line, renamed_parameter, same, new_type,\n"
        "    Grown, Empty, keyword_only, commented)\n"
        "from .api import OldClient as Client, _Private as Private\n"
        "from .old import moved, moved_and_changed\n"
        "from .twice import twice\n"
    ),
    api=(
        "def added_parameter(a): return a\n"
        "def body_only(a):\n    return 1\n"
        "def case_default(a='x, y'): return a\n"
        "constant = 1\n"
        "class fewer_bases(Base, Mixin): pass\n"
        "def formatted(a: int, b: dict[str, int] = {}, \\\n    *args, **kwargs) -> list[int]: return []\n"
        "def gone(): pass\n"
        "def grew_async(a): pass\n"
        "def hidden_later(): pass\n"
        "def shown_later(): pass\n"
        "def lost_return() -> int: return 1\n"
        "def new_default(a=1): return a\n"
        "def new_type(a: int): return a\n"
        "def one_line(a): return a\n"
        "def renamed_parameter(a): return a\n"
        "def same(a): return a\n"
        "class Grown:\n    def m(self): pass\n"
        "class Empty: pass\n"
        "def keyword_only(a, b=1): pass\n"
        "def commented(a, b): pass\n"
        "class OldClient(Base): pass\nclass _Private: pass\n"
    ),
    old="def moved(a: int) -> int: return a\ndef moved_and_changed(a): pass\n",
    twice="def twice(a): pass\n",
    inner="def same(a): pass\ndef moved(x): pass\n",
)
PYTHON_UP = _py(
    __init__=(
        "from .api import added_parameter, body_only, case_default, constant, fewer_bases, formatted, grew_async\n"
        "from .api import lost_return, new_default, one_line, renamed_parameter, same, new_type, Grown, Empty\n"
        "from .api import keyword_only, commented, shown_later, brand_new\n"
        "from .api import NewClient as Client, _Private as Private\n"
        "from .new import moved, moved_and_changed\n"
        "from .twice import twice\n"
    ),
    api=(
        "# The file starts with other lines now.\n\n\n"
        "class NewClient(Base):\n    pass\nclass _Private(Base): pass\n"
        "def added_parameter(a, b=None): return a\n"
        "def body_only(a):\n    '''Other words.'''\n    return 2\n"
        'def case_default(a="x, y"): return a\n'
        "constant = 2\n"
        "class fewer_bases(Base): pass\n"
        "def formatted(\n    a: int,  # the first\n    b: dict[str,int] = {},\n    *args,\n    **kwargs,\n) -> list[int]:\n"
        "    return []\n"
        "async def grew_async(a): pass\n"
        "def hidden_later(): pass\n"
        "def shown_later(): pass\n"
        "def lost_return(): return 1\n"
        "def new_default(a=2): return a\n"
        "def new_type(a: str): return a\n"
        "def one_line(a):\n    return a\n"
        "def renamed_parameter(b): return b\n"
        "def same(a): return a\n"
        "class Grown():\n    def m(self): pass\n    def n(self): pass\n"
        "class Empty:\n    '''Now with a docstring.'''\n"
        "def keyword_only(a, *, b=1): pass\n"
        "def commented(\n    a,  # it's the first\n    b,\n): pass\n"
        "def brand_new(): pass\n"
    ),
    new="def moved(a: int) -> int: return a\ndef moved_and_changed(a, b): pass\n",
    twice="def twice(a): pass\n",
    inner="def same(a, b, c): pass\ndef twice(a, b): pass\ndef moved(x, y): pass\n",
)
PYTHON_CHANGED = ["added_parameter", "fewer_bases", "grew_async", "keyword_only", "lost_return", "moved_and_changed",
                  "new_default", "new_type", "renamed_parameter"]

TS_PIN = _ts(
    index=(
        "export * from './api';\n"
        "export { inner as renamedInside } from './named';\n"
        "export { VALUE } from './constants';\n"
        "export { gone, hiddenLater } from './named';\n"
        "export { moved, movedAndChanged } from './old';\n"
        "export { Listed, listed } from './list';\n"
        "export { twice } from './twice';\n"
    ),
    api=(
        "export function addedParameter(a: string): void {}\n"
        "export function arrow(a: string, b = 1): number { return 1; }\n"
        "export const asyncNow = (a: string) => a;\n"
        "export class Based extends Base { run() {} }\n"
        "export class Reflowed<T> extends Base<T> implements One {}\n"
        "export const commented = (a: { b: string; c?: number }) => a;\n"
        "export const given = load('x');\n"
        "export interface Grown { a: string }\n"
        "export interface Heir extends One {\n  a: string;\n}\n"
        "export type Literal = { a: string };\n"
        "export type Narrowed = 'a' | 'b';\n"
        "export type Reflow = One | Two;\n"
        "export const oneLine = (a: string) => ({ a });\n"
        "export const options: Options = { a: 1 };\n"
        "export const retyped: string = load('x');\n"
        "export enum State { On }\n"
        "export function typed<T>(a: T): T { return a; }\n"
        "export const wrapped = memo((a: string) => a);\n"
    ),
    constants="export const VALUE = 1;\n",
    named=(
        "export function inner(a: string) {}\nexport function gone() {}\nexport function hiddenLater() {}\n"
        "export function shownLater() {}\n"
    ),
    old="export function moved(a: string) {}\nexport function movedAndChanged(a: string) {}\n",
    list="class Listed extends Base {}\nconst listed = (a: string) => a;\nexport { Listed, listed };\n",
    twice="export function twice(a: string) {}\n",
    internal="export function arrow(x: number) {}\nexport class Based {}\n",
)
TS_UP = _ts(
    index=(
        "export * from './api.ts';\n"
        "export { outer as renamedInside } from './named.ts';\n"
        "export {\n  VALUE,\n} from './constants.ts';\n"
        "export { hiddenEarlier, shownLater } from './named.ts';\n"
        "export { moved, movedAndChanged } from './new';\n"
        "export { Listed, listed } from './list';\n"
        "export { twice } from './twice';\n"
    ),
    api=(
        "// Other lines first.\n\n"
        "export function addedParameter(a: string, b?: number): void {}\n"
        "export const arrow = (\n  a: string, // it's the first\n  b = 1,\n): number => {\n  return 2;\n};\n"
        "export const asyncNow = async (a: string) => a;\n"
        "export class Based extends Other {\n  run() {}\n}\n"
        "export class Reflowed<T>\n  extends Base<T>\n  implements One\n{\n  x = 1;\n}\n"
        "export const commented = (a: {\n  /** It's here. */\n  b: string;\n  c?: number;\n}) => a;\n"
        "export const given = save('y');\n"
        "export interface Grown {\n  a: string;\n  b: string;\n}\n"
        "export interface Heir extends One, Two {\n  a: string;\n}\n"
        "export type Literal = {\n  a: string;\n};\n"
        "export type Narrowed = 'a';\n"
        "export type Reflow =\n  | One\n  | Two;\n"
        "export const oneLine = (a: string) => ({ a, b: 2 });\n"
        "export const options: Options = { b: 2 };\n"
        "export const retyped: number = load('x');\n"
        "export enum State {\n  On,\n}\n"
        "export function typed<T extends One>(a: T): T { return a; }\n"
        "export const wrapped = memo((a: number) => a);\n"
        "export const brandNew = 1;\n"
    ),
    constants="export const VALUE = 2;\n",
    named=(
        "export function outer(a: string) {}\nexport function hiddenLater() {}\nexport function hiddenEarlier() {}\n"
        "export function shownLater() {}\n"
    ),
    new="export function moved(a: string) {}\nexport function movedAndChanged(a: string[]) {}\n",
    list="class Listed extends Base {}\nconst listed = (a: string) => a;\nconst extra = 1;\nexport { Listed, extra, listed };\n",
    twice="export function twice(a: string) {}\n",
    internal="export function arrow(x: string) {}\nexport class Based extends Deep {}\nexport function twice(a: number) {}\n",
)
TS_CHANGED = ["Based", "Heir", "Narrowed", "addedParameter", "asyncNow", "movedAndChanged", "retyped", "typed"]


@pytest.fixture(scope="module")
def python_pair(tmp_path_factory) -> tuple[dict, dict]:
    return _pair(tmp_path_factory.mktemp("python"), PYTHON_PIN, PYTHON_UP)


@pytest.fixture(scope="module")
def typescript_pair(tmp_path_factory) -> tuple[dict, dict]:
    return _pair(tmp_path_factory.mktemp("typescript"), TS_PIN, TS_UP)


@needs_ast_grep
class TestWhatChanged:
    def test_python_lists_exactly_what_changed(self, python_pair, tmp_path) -> None:
        result, reason = mod.compare(*python_pair, _skill(tmp_path, "Call `gone()` or `new_type(1)`.\n"))
        assert reason is None
        assert _names(result, "added") == ["brand_new", "shown_later"]
        assert _names(result, "removed") == ["gone", "hidden_later"]
        assert _names(result, "changed") == PYTHON_CHANGED
        # unread: no recipe records `constant` and `Private`
        assert _names(result, "unread") == ["Private", "constant"]
        assert result["counts"] == {"new": 2, "new_outside_scope": 0, "documented_removed": 1,
                                    "documented_changed": 1, "unread": 2, "unread_outside_scope": 0}
        assert (result["not_followed"], result["unmatched_include"]) == ([], [])

    def test_typescript_lists_exactly_what_changed(self, typescript_pair, tmp_path) -> None:
        result, reason = mod.compare(*typescript_pair, _skill(tmp_path))
        assert reason is None
        assert _names(result, "added") == ["brandNew", "hiddenEarlier", "shownLater"]
        assert _names(result, "removed") == ["gone", "hiddenLater"]
        assert _names(result, "changed") == TS_CHANGED
        # unread: one side has the rest of the declaration on lines an extraction does not hold
        assert _names(result, "unread") == ["Grown", "Literal", "Reflow", "Reflowed", "State"]

    def test_an_entry_names_the_definition_on_each_side(self, python_pair, tmp_path) -> None:
        result, _ = mod.compare(*python_pair, _skill(tmp_path, "# demo\n\nCall `moved_and_changed()` or `gone`.\n"))
        assert result["names"]["added"][0] == {"name": "brand_new", "at": "demo/api.py:41"}
        assert result["names"]["removed"][0] == {"name": "gone", "covered": True, "documented": "SKILL.md:3",
                                                 "pinned_at": "demo/api.py:9"}
        assert {"name": "moved_and_changed", "covered": True, "documented": "SKILL.md:3",
                "pinned_at": "demo/old.py:2", "at": "demo/new.py:2"} in result["names"]["changed"]

    @pytest.mark.parametrize("pair", ["python_pair", "typescript_pair"])
    def test_a_side_does_not_differ_from_itself(self, pair, request, tmp_path) -> None:
        for side in request.getfixturevalue(pair):
            result, _ = mod.compare(side, copy.deepcopy(side), _skill(tmp_path))
            assert not _news(result)

    @pytest.mark.parametrize("pair", ["python_pair", "typescript_pair"])
    def test_the_order_of_files_changes_nothing(self, pair, request, tmp_path) -> None:
        def shuffled(value, order):
            if isinstance(value, dict):
                return {k: v if k == "params" else shuffled(v, order) for k, v in value.items()}
            if isinstance(value, list):
                return order.sample([shuffled(v, order) for v in value], len(value))
            return value

        sides, skill = request.getfixturevalue(pair), _skill(tmp_path, "`gone`, `movedAndChanged`\n")
        expected = json.dumps(mod.compare(*sides, skill))
        for seed in range(5):
            order = random.Random(seed)
            assert json.dumps(mod.compare(*(shuffled(side, order) for side in sides), skill)) == expected

    def test_other_languages(self, tmp_path) -> None:
        manifest = "[package]\nname = 'demo'\nversion = '1.0.0'\n"
        result = _compare(tmp_path / "rust", {
            "Cargo.toml": manifest,
            "src/lib.rs": "pub fn same<'a>(x: &'a str, mut y: u8) -> &'a str { x }\npub async fn sync() {}\n"
                          "pub fn typed(a: u8) {}\n",
        }, {
            "Cargo.toml": manifest,
            "src/lib.rs": "pub fn same<'a>(\n    x: &'a str,\n    y: u8,\n) -> &'a str {\n    x\n}\npub fn sync() {}\n"
                          "pub fn typed(a: u16) {}\n",
        })
        assert _names(result, "changed") == ["sync", "typed"]
        result = _compare(tmp_path / "go", {
            "go.mod": "module demo\n", "a.go": "package demo\nfunc Same(a, b int) error { return nil }\nfunc Out() {}\n",
        }, {
            "go.mod": "module demo\n",
            "a.go": "package demo\nfunc Same(a int, b int) error {\n\treturn nil\n}\nfunc Out() string { return \"\" }\n",
        })
        assert _names(result, "changed") == ["Out"]


@needs_ast_grep
class TestTypeScriptForms:
    """One pair of forms each, of a name `f` (or `T`) that index.ts exports."""

    @pytest.mark.parametrize(("pinned", "upstream"), [
        ("export const f = function (a: string) { return 1; };", "export const f = (a: string) => 1;"),
        ("export const f = a => a;", "export const f = (a) => { return a; };"),
        ("export function f(a: { b: string; c: number }) {}", "export function f(a: {\n  b: string\n  c: number\n}) {}"),
        ("export const f: { a: string } = load();", "export const f: {\n  a: string;\n} = load();"),
        ("export const f: Handler = (a) => a;", "export const f: Handler =\n  (a) => a;"),
        ("export const f: FC<Props> = ({ a }) => a;", "export const f: FC<Props> = memo(({ a, b }) => b);"),
        ("export const f = function (a: string) {};", "export const f =\n  function (a: string) {};"),
        ("export function f(a: { b: string, c: number }) {}", "export function f(a: { b: string; c: number }) {}"),
        ("export type T = { b: string, c: number };", "export type T = { b: string; c: number };"),
        ("export function f(): Array<{ a: string }> {}", "export function f(): Array<{\n  a: string;\n}> {}"),
        ("export type T<A> = A extends One ? Two : never;", "export type T<A> = A extends One\n  ? Two\n  : never;"),
        ("export type T = One & { a: string };", "export type T = One & {\n  a: string;\n};"),
        ("export interface T extends One, Two { a: string }", "export interface T\n  extends One,\n    Two {\n  a: string;\n}"),
        ("export type T = One | Two;", "export type T = One\n  | Two;"),
        ("export enum T { A }", "export enum T {\n  A,\n  B,\n}"),
        ("export function f(a = x < 1) { return 1; }", "export function f(a = x < 1) { return 2; }"),
    ])
    def test_written_otherwise(self, pinned, upstream, tmp_path) -> None:
        result = _compare(tmp_path, _ts(index=pinned + "\n"), _ts(index=upstream + "\n"))
        assert not _news(result)

    @pytest.mark.parametrize(("pinned", "upstream"), [
        ("export class T\n  extends One\n  implements A, B\n{\n}", "export class T\n  extends Two\n  implements A\n{\n}"),
        ("export class T extends One<A> {\n}", "export class T\n  extends Two<A>\n{\n}"),
        ("export class T\n  extends One\n{\n}", "export class T {\n}"),
        ("export class T extends One {\n}", "export class T extends One\n  implements Two\n{\n}"),
        ("export class T extends One\n  implements Two\n{\n}", "export class T extends One {\n}"),
        ("export interface T\n  extends One,\n    Two {\n}", "export interface T\n  extends Three,\n    Four {\n}"),
        ("export const T:\n  | One\n  | Two = load();", "export const T:\n  | One = load();"),
        ("export type T = One", "export type T = One | Two;"),
        ("function f({\n  a,\n}: One) {}\nexport { f as T };", "function f({\n  b,\n}: One) {}\nexport { f as T };"),
    ])
    def test_not_read_to_its_end(self, pinned, upstream, tmp_path) -> None:
        result = _compare(tmp_path, _ts(index=pinned + "\n"), _ts(index=upstream + "\n"))
        assert not _news(result)
        assert "T" in _names(result, "unread")

    @pytest.mark.parametrize(("pinned", "upstream"), [
        ("export function f() {}", "export function* f() {}"),
        ("export const f: One = load();", "export const f: Two = load();"),
        ("export const f: Handler = (a) => a;", "export const f: Other = (a) => a;"),
        ("export const f: Handler = (a) => a;", "export const f: HandlerOf = (a) => a;"),
        ("export const f = (a: 'x, y') => a;", "export const f = (a: 'x,y') => a;"),
        ("export function f(): Array<{\n  a: string;\n}> {}", "export function f(): Promise<{\n  a: string;\n}> {}"),
        ("export class T {}", "export abstract class T {}"),
        ("export class T<A> extends One<\n  A\n> {\n}", "export class T<A> extends One<\n  B\n> {\n}"),
        ("export const T: Pair<\n  One\n> = load();", "export const T: Pair<\n  Two\n> = load();"),
        ("export class T\n  extends One\n{}", "export abstract class T extends One {}"),
        ("export class T extends One {\n}", "export class T<A> extends One {\n}"),
        ("export type T = One;", "export type T = One | Two;"),
        ("export type T = One", "export type T = Only"),
        ("export type T = One", "export type T = OneMore"),
        ("export type T = One & {\n  a: string;\n};", "export type T = Two & {\n  a: string;\n};"),
        ("export enum T { A }", "export enum T { A, B }"),
        ("export interface T { a: string }", "export type T = { a: string };"),
    ])
    def test_declared_otherwise(self, pinned, upstream, tmp_path) -> None:
        result = _compare(tmp_path, _ts(index=pinned + "\n"), _ts(index=upstream + "\n"))
        assert len(result["names"]["changed"]) == 1

    @pytest.mark.parametrize(("pinned", "upstream"), [
        ("export class T<A = 'x'> extends One {\n  a = 1;\n}", 'export class T<A = "x"> extends One {\n  b = 2;\n}'),
        ("export interface T extends One {\n  a: 1;\n}", "export interface T extends One, {\n  b: 1;\n}"),
        ("export const T: One = load();", "export const T: One =\n  (a) => a;"),
        ("export function f(a: One, b = 1) {}", "export const f = (\n  a: One,\n  b = 1,\n) => {};"),
    ])
    def test_read_far_enough_to_say_nothing_changed(self, pinned, upstream, tmp_path) -> None:
        result = _compare(tmp_path, _ts(index=pinned + "\n"), _ts(index=upstream + "\n"))
        assert (_news(result), _names(result, "unread")) == ([], [])

    def test_a_list_of_names_is_read_at_each_declaration(self, tmp_path) -> None:
        pinned = "function f(a: string) {}\nfunction long({\n  a,\n}: One) {}\nexport { f, long };\n"
        upstream = "function f(a: number) {}\nfunction long({\n  a,\n  b,\n}: One) {}\nexport { f, long };\n"
        result = _compare(tmp_path, _ts(index=pinned), _ts(index=upstream))
        assert _names(result, "changed") == ["f"]
        assert result["counts"]["unread"] == 1  # one line of `long` is all an extraction has

    def test_a_list_may_rename_what_it_exports(self, tmp_path) -> None:
        result = _compare(tmp_path, _ts(index="class Inner extends One {}\nexport { Inner as T };\n"),
                          _ts(index="class Other extends Two {}\nexport { Other as T };\n"))
        assert _names(result, "changed") == ["T"]

    def test_another_name_of_the_file_is_not_the_one_exported(self, tmp_path) -> None:
        pair = [_ts(index="export { a as b } from './m';\n", m=f"export let a;\nexport function b(x: {kind}) {{}}\n")
                for kind in ("string", "number")]
        result = _compare(tmp_path, *pair)
        assert (_news(result), _names(result, "unread")) == ([], ["b"])

    def test_one_open_definition_leaves_a_name_open(self, tmp_path) -> None:
        manifest = json.dumps({"exports": {".": "./src/index.ts", "./more": "./src/more.ts"}})
        files = {"package.json": manifest, "src/index.ts": "export function f(a: string) {}\n",
                 "src/more.ts": "function f({\n  a,\n}: One) {}\nexport { f };\n"}
        result = _compare(tmp_path, files, files)
        assert result["names"]["changed"] == []
        assert result["counts"]["unread"] == 1

    def test_a_value_and_a_type_of_one_name_are_left_open(self, tmp_path) -> None:
        value, kind = "export const T = z.object({});\n", "export type T = z.infer<typeof T>;\n"
        result = _compare(tmp_path, _ts(index=value + kind), _ts(index=kind + value))
        assert result["names"]["changed"] == []
        assert result["counts"]["unread"] == 1


WIDE = "{ " + "; ".join(f"option{i}: string" for i in range(90)) + " }"
ICONS = "export type T = " + " | ".join(f"'icon-{i}'" for i in range(900)) + ";"
FEWER = ICONS[:ICONS.index(" | 'icon-750'")] + ";"
BODIES = ";".join(f"function h{i}(a) {{ return a + {i} }}" for i in range(450))
BESIDE = f"export function f(options: {WIDE}): void {{ }};{BODIES};export class T extends One {{ a = 1 }};export const C: One = one as C;"
MINIFIED = f"function a(e){{return e}};{BODIES};class b extends c{{}};export{{a as f,h1 as Tall,b as T}};"
TYPED = ICONS.replace("export type T =", "export const T:").replace(";", " = load();")


@needs_ast_grep
class TestALineTheExtractionHoldsAPartOf:
    """A line of more than 10,000 characters: no part of a declaration is read out of what is left of it."""

    @pytest.mark.parametrize(("pinned", "upstream"), [
        (BESIDE, BESIDE.replace("return a + 449", "return a - 449")),
        (BESIDE, BESIDE.replace("a = 1", "a = 2")),
        (BESIDE, BESIDE + "\nconst later = 1;"),
        (BESIDE, BESIDE.replace("one as C", "two as C")),
        (BESIDE, BESIDE.replace("option89: string", "option89: /* new */ string")),
        (BESIDE, BESIDE.replace("): void", "): /* new */ void")),
        (ICONS, ICONS),
        (ICONS, ICONS.replace("'", '"')),
        (ICONS, ICONS.replace(" | ", "  |  ")),
        (TYPED, TYPED.replace("'", '"')),
        (FEWER.replace(" | ", "|"), FEWER.replace(" | ", "  |  ")),
        (FEWER.replace(" | ", "  |  "), FEWER.replace(" | ", "|")),
        (MINIFIED, MINIFIED),
        (MINIFIED, MINIFIED.replace(";function", "; function")),
    ], ids=["another-body", "its-body", "one-more-line", "its-value", "a-comment", "a-comment-in-the-return-type", "the-same",
            "only-quotes", "only-spacing", "only-quotes-of-a-stated-type", "past-the-limit-by-spacing",
            "under-the-limit-by-spacing", "a-list", "a-list-only-spacing"])
    def test_no_change(self, pinned, upstream, tmp_path) -> None:
        assert max(map(len, f"{pinned}\n{upstream}".split("\n"))) > 10000
        result = _compare(tmp_path, _ts(index=pinned + "\n"), _ts(index=upstream + "\n"))
        assert not _news(result)
        assert _names(result, "unread") == []

    @pytest.mark.parametrize(("pinned", "upstream", "name"), [
        (BESIDE, BESIDE.replace("option89: string", "option89: number"), "f"),
        (BESIDE, BESIDE.replace("): void", "): never"), "f"),
        (BESIDE, BESIDE.replace("export function f", "export async function f"), "f"),
        (BESIDE, BESIDE.replace("function f(", "function f<A>("), "f"),
        (BESIDE, BESIDE.replace("extends One", "extends Two"), "T"),
        (ICONS, ICONS.replace("'icon-3'", "'icon-3x'"), "T"),
        (ICONS, ICONS.replace("'icon-890'", "'icon-890x'"), "T"),
        (TYPED, TYPED.replace("'icon-890'", "'icon-890x'"), "T"),
        (BESIDE, BESIDE.replace("C: One", "C: Two"), "C"),
        (FEWER, ICONS, "T"),
    ], ids=["a-parameter", "the-return-type", "async", "a-type-parameter", "what-it-extends", "in-the-kept-part",
            "past-the-cut", "a-stated-type-past-the-cut", "a-stated-type", "grown-past-the-limit"])
    def test_a_change_of_the_name_itself(self, pinned, upstream, name, tmp_path) -> None:
        result = _compare(tmp_path, _ts(index=pinned + "\n"), _ts(index=upstream + "\n"))
        assert _names(result, "changed") == [name]
        assert _names(result, "unread") == []

    def test_a_line_that_grows_past_the_limit_changes_no_function_on_it(self, tmp_path) -> None:
        """The side that holds the whole line is read as the other one is: at the name's own declaration."""
        line = ";".join(f"export function f{i}(a{i}: string): R{i} {{ return a{i} }}" for i in range(400))
        short = ";".join(line.split(";")[:150])
        assert len(short) < 10000 < len(line)
        for pinned, upstream in ((short, line), (line, short)):
            result = _compare(tmp_path / str(len(pinned)), _ts(index=pinned + "\n"), _ts(index=upstream + "\n"))
            assert (_names(result, "changed"), _names(result, "unread")) == ([], [])

    def test_a_list_whose_parameters_no_record_has_is_never_a_change(self, tmp_path) -> None:
        """Beside `export { a as f }` no parameters are recorded, so a line that changed settles nothing for `f`; the
        class it lists is read at its own declaration."""
        result = _compare(tmp_path, _ts(index=MINIFIED + "\n"), _ts(index=MINIFIED.replace("a(e)", "a(e,t)") + "\n"))
        assert (_names(result, "changed"), _names(result, "unread")) == ([], ["Tall", "f"])
        result = _compare(tmp_path / "2", _ts(index=MINIFIED + "\n"), _ts(index=MINIFIED.replace("extends c", "extends d") + "\n"))
        assert (_names(result, "changed"), _names(result, "unread")) == (["T"], ["Tall", "f"])

    def test_type_parameters_that_go_on_past_the_kept_part_settle_nothing(self, tmp_path) -> None:
        listed = ", ".join(f"T{i} extends {{ a{i}: string }}" for i in range(90))
        line = f"export function f<{listed}>(a: T0): void {{ }};{BODIES};"
        for number, (now, unread) in enumerate(((line, []), (line.replace(", T", ",  T"), []),
                                                (line.replace("a89: string", "a89: number"), ["f"]))):
            result = _compare(tmp_path / str(number), _ts(index=line + "\n"), _ts(index=now + "\n"))
            assert (_names(result, "changed"), _names(result, "unread")) == ([], unread)

    def test_a_name_the_file_declares_no_more_is_compared_with_nothing(self, tmp_path) -> None:
        for number, now in enumerate(("import{a}from'./other.js'", "const{a}=load()")):
            result = _compare(tmp_path / str(number), _ts(index=MINIFIED + "\n"),
                              _ts(index=MINIFIED.replace("function a(e){return e}", now) + "\n"))
            assert "f" not in _names(result, "changed")


@needs_ast_grep
class TestPublicNames:
    SCOPED = {
        "demo/__init__.py": "from .api import run, stop\nfrom .more import extra\nfrom .tests import check\nfrom os import path\n",
        "demo/api.py": "def run(): pass\ndef stop(): pass\n",
        "demo/more.py": "def extra(): pass\ndef run(): pass\n",
        "demo/tests.py": "def check(): pass\n",
    }

    @pytest.mark.parametrize(("flags", "covered"), [
        ((), {"run", "stop", "extra", "check"}),
        (("--include", "demo/*.py"), {"run", "stop", "extra", "check"}),
        (("--include", "demo/api.py"), {"run", "stop"}),
        (("--include", "demo/**", "--exclude", "**/tests.py"), {"run", "stop", "extra"}),
        (("--include", "demo/**", "--exclude", "**/tests.py", "--tier-a-include", "demo/more.py"), {"extra"}),
        (("--include", "demo/**", "--tier-a-include", "demo/nothing.py"), {"run", "stop", "extra", "check"}),
    ])
    def test_the_covered_names_are_the_effective_denominator(self, flags, covered, tmp_path) -> None:
        extraction = _extract(tmp_path, self.SCOPED, *flags)
        names = mod.public_names(extraction)
        assert {name for name, held in names.items() if held["covered"]} == covered
        assert len(covered) == extraction["counts"]["effective_denominator"]

    @pytest.mark.parametrize("flags", [(), ("--tier-a-include", "a.py"), ("--tier-a-include", "b.py")])
    def test_the_same_with_no_entry_point(self, flags, tmp_path) -> None:
        extraction = _extract(tmp_path, {"a.py": "def run(): pass\n", "b.py": "def run(): pass\ndef stop(): pass\n"}, *flags)
        assert extraction["entry_points"]["by_language"] == {"python": "no-entry-point"}
        names = mod.public_names(extraction)
        assert names["run"]["definitions"] == {("a.py", "run"), ("b.py", "run")}
        assert sum(held["covered"] for held in names.values()) == extraction["counts"]["effective_denominator"]

    def test_a_namespace_counts_as_its_members(self, tmp_path) -> None:
        extraction = _extract(tmp_path, _ts(index="export * as tools from './tools';\nexport * as other from 'other';\n",
                                            tools="export const a = 1;\nexport function b() {}\n"))
        names = mod.public_names(extraction)
        assert set(names) == {"a", "b", "other", "tools"}
        assert sum(held["covered"] for held in names.values()) == extraction["counts"]["effective_denominator"]
        assert names["b"]["at"] == "src/tools.ts:2"
        assert names["other"]["at"] is None
        assert not names["tools"]["covered"]

    @pytest.mark.parametrize(("pinned", "upstream"), [
        ("import * as z from './m';\nexport * from './m';\nexport { z };\n", "export * from './m';\n"),
        ("export * as z from './m';\n", "export * as tools from './m';\n"),
        ("export * as z from './m';\n", "export * from './m';\n"),
    ])
    def test_a_namespace_that_goes_is_gone(self, pinned, upstream, tmp_path) -> None:
        member = "export function string() {}\n"
        result = _compare(tmp_path, _ts(index=pinned, m=member), _ts(index=upstream, m=member), skill="`z.string()`\n")
        assert [(row["name"], row["covered"]) for row in result["names"]["removed"]] == [("z", False)]
        assert (_names(result, "added"), _names(result, "changed"), _names(result, "unread")) == ([], [], [])

    def test_a_namespace_that_stays_is_settled(self, tmp_path) -> None:
        source = _ts(index="export * as tools from './m';\n", m="export function f() {}\n")
        result = _compare(tmp_path / "other", source, source, skill="`tools`\n")
        assert (result["counts"]["unread"], result["counts"]["unread_outside_scope"]) == (0, 0)
        # a member of the namespace's own name is compared as any other, and this one is not read to its end
        source = _ts(index="export * as tools from './m';\n", m="function f({\n  a,\n}: One) {}\nexport { f as tools };\n")
        assert _names(_compare(tmp_path / "same", source, source), "unread") == ["tools"]

    def test_one_definition_without_a_declaration_leaves_a_name_open(self, tmp_path) -> None:
        """Though another package's definition of the name is compared."""
        source = {"pkg_a/__init__.py": "from .m import run\n", "pkg_a/m.py": "run = 1\n",
                  "pkg_b/__init__.py": "def run(): pass\n"}
        result = _compare(tmp_path, source, source)
        assert (_news(result), _names(result, "unread")) == ([], ["run"])

    def test_a_name_is_settled_wherever_it_comes_from(self, tmp_path) -> None:
        """An extraction holds one entry point for a name, so the place says nothing."""
        x = "export function f() {}\nexport function g(a: string) {}\n"
        only = {"package.json": json.dumps({"exports": {".": "./src/index.ts"}}),
                "src/index.ts": "export * from './x';\n", "src/x.ts": x}
        added = {**only, "package.json": json.dumps({"exports": {"./x": "./src/x.ts", ".": "./src/index.ts"}})}
        go = {"go.mod": "module d\n", "a/a.go": "package a\nfunc F() {}\nfunc G(a string) {}\n"}
        moved = {"go.mod": "module d\n", "a/a.go": "package a\nfunc F() {}\n", "a/z.go": "package a\nfunc G(a string) {}\n"}
        for n, pair in enumerate([(only, added), (go, moved)]):
            result = _compare(tmp_path / str(n), *pair)
            assert (_news(result), _names(result, "unread")) == ([], []), n
        moved["a/z.go"] = moved["a/z.go"].replace("string", "int")
        assert _names(_compare(tmp_path / "changed", go, moved), "changed") == ["G"]

    def test_every_file_defines_a_name_where_there_is_no_entry_point(self, tmp_path) -> None:
        one, two = "def run(a): pass\n", "def run(a, b): pass\n"
        both = {"a.py": one, "b.py": one}
        assert _names(_compare(tmp_path / "second", both, {**both, "b.py": two}), "changed") == ["run"]
        result = _compare(tmp_path / "first gone", {"a.py": one, "b.py": two}, {"b.py": two})
        assert (_news(result), _names(result, "unread")) == ([], [])

    def test_covered_on_either_side_is_covered(self, tmp_path) -> None:
        pinned = {"demo/__init__.py": "from .api import f, g\n", "demo/api.py": "def f(a): pass\ndef g(): pass\n"}
        upstream = {"demo/__init__.py": "from .api import g\nfrom .core import f\n", "demo/api.py": "def g(): pass\n",
                    "demo/core.py": "def f(a, b): pass\n"}
        for n, pair in enumerate([(pinned, upstream), (upstream, pinned)]):
            result = _compare(tmp_path / str(n), *pair, "--include", "demo/api.py")
            assert [(row["name"], row["covered"]) for row in result["names"]["unread"]] == [("f", True)]

    def test_unread_names_outside_the_scope_are_counted_apart(self, tmp_path) -> None:
        result = _compare(tmp_path, self.SCOPED, self.SCOPED, "--include", "demo/api.py", skill="`extra`, `run`\n")
        assert result["names"]["unread"] == []
        # `extra`, which the skill writes: `check` is neither covered nor written
        assert (result["counts"]["unread"], result["counts"]["unread_outside_scope"]) == (0, 1)

    def test_a_place_the_brief_covers_is_named_before_any_other(self) -> None:
        extraction = _plain_extraction(scope={"include": ["demo/b.py", "demo/c.py"], "exclude": [],
                                              "tier_a_include": None})
        row = extraction["entry_point_diff"]["public"][0]
        extraction["entry_point_diff"]["other_definitions"] = [{**row, "file": f"demo/{f}.py", "line": line}
                                                               for f, line in (("c", 1), ("b", 9), ("b", 4))]
        assert mod.public_names(extraction)["a"]["at"] == "demo/b.py:4"

    def test_a_new_name_out_of_scope_is_counted_and_not_listed(self, tmp_path) -> None:
        upstream = {**self.SCOPED, "demo/__init__.py": "from .api import run\nfrom .more import extra, late\n",
                    "demo/more.py": "def extra(): pass\ndef late(): pass\n"}
        result = _compare(tmp_path, self.SCOPED, upstream, "--include", "demo/api.py", skill="Use `check`.\n")
        assert result["names"]["added"] == []
        assert result["counts"]["new_outside_scope"] == 1
        # gone: `stop` is covered, `check` is documented, `path` is another package's and neither
        assert result["names"]["removed"] == [
            {"name": "check", "covered": False, "documented": "SKILL.md:1", "pinned_at": "demo/tests.py:1"},
            {"name": "stop", "covered": True, "documented": None, "pinned_at": "demo/api.py:2"},
        ]

    def test_a_name_behind_something_the_other_side_could_not_follow_is_left_open(self, tmp_path) -> None:
        a = "export const a = 1;\nexport const b = 1;\n"
        star = _ts(index="export * from './a';\nexport const z = 1;\n", a=a)
        other = _ts(index="export * from 'other';\nexport const z = 1;\n")
        space = _ts(index="export * as tools from './a';\nexport const z = 1;\n", a=a)
        other_space = _ts(index="export * as tools from 'other';\nexport const z = 1;\n")
        files = {"src/index.ts": "export const z = 1;\n", "src/sub.ts": a}
        sub = {"package.json": json.dumps({"exports": {".": "./src/index.ts", "./sub": "./src/sub.ts"}}), **files}
        lost = {"package.json": json.dumps({"exports": {".": "./src/index.ts", "./*": "./gen/*.ts"}}),
                "src/index.ts": files["src/index.ts"]}
        for n, (seen, unseen) in enumerate([(star, other), (space, other_space), (sub, lost)]):
            seen, unseen = _pair(tmp_path / str(n), seen, unseen)
            for sides in ((seen, unseen), (unseen, seen)):
                result, _ = mod.compare(*sides, _skill(tmp_path, "`a`, `b` and `tools`\n"))
                assert not _news(result), n
                assert _names(result, "unread") == ["a", "b"], n
                assert [row["side"] for row in result["not_followed"]] == ["pinned" if sides[0] is unseen else "upstream"]

    def test_a_name_gone_from_an_entry_point_both_sides_read(self, tmp_path) -> None:
        """Though another subpath of the package has no file upstream."""
        def package(target: str, index: str) -> dict:
            return {"package.json": json.dumps({"exports": {".": "./src/index.ts", "./x": target}}),
                    "src/index.ts": index, "src/x.ts": "export const x = 1;\n"}

        result = _compare(tmp_path, package("./src/x.ts", "export const z = 1;\nexport const q = 1;\n"),
                          package("./gen/x.ts", "export const z = 1;\n"))
        assert (_names(result, "removed"), _names(result, "unread")) == (["q"], ["x"])

    def test_one_name_with_no_definition_is_no_place(self, tmp_path) -> None:
        source = _ts(index="export { q } from './nowhere';\nexport const z = 1;\n")
        result = _compare(tmp_path, source, source)
        assert _extract(tmp_path / "pin", {})["entry_points"]["unresolved"]
        assert result["not_followed"] == []

    def test_what_neither_side_could_follow_is_named(self, tmp_path) -> None:
        both = "export * from 'other';\n"
        result = _compare(tmp_path, _ts(index=both + "export const a = 1;\n"), _ts(index=both + "export const b = 1;\n"))
        assert (_names(result, "added"), _names(result, "removed")) == (["b"], ["a"])
        assert result["not_followed"] == [{"entry": "src/index.ts", "from": "other", "side": "both"}]

    def test_a_package_one_side_did_not_read(self, tmp_path) -> None:
        def packages(a: str, source: str = "src") -> dict:
            files = {}
            passed_on = "export function f() {}\nexport { g } from '../../../shared/g';\n"
            for folder, where, text in ((a, source, passed_on), ("b", "src", "export const z = 1;\n")):
                files[f"packages/{folder}/package.json"] = json.dumps({"exports": {".": f"./{where}/index.ts"}})
                files[f"packages/{folder}/{where}/index.ts"] = text
            return {**files, "shared/g.ts": "export function g() {}\n"}

        include = ("--include", "packages/a/src/**", "--include", "packages/b/src/**", "--include", "packages/none/**")
        for n, upstream in enumerate((packages("core"), packages("a", "lib"))):
            pinned, upstream = _pair(tmp_path / str(n), packages("a"), upstream, *include)
            for sides in ((pinned, upstream), (upstream, pinned)):
                result, _ = mod.compare(*sides, _skill(tmp_path, "`f` and `g`\n"))
                assert (_news(result), _names(result, "unread")) == ([], ["f"])
                assert result["counts"]["unread_outside_scope"] == 1  # `g`, which that package passes on
                assert result["unmatched_include"] == [{"pattern": "packages/a/src/**",
                                                        "side": "pinned" if sides[0] is upstream else "upstream"}]

    def test_every_name_of_a_package_one_side_did_not_read(self, tmp_path) -> None:
        """Though the brief names one file of it, and the names come from others."""
        def packages(folder: str) -> dict:
            return {f"{folder}/package.json": json.dumps({"exports": {".": "./src/index.ts", "./more": "./src/more.ts"}}),
                    f"{folder}/src/index.ts": "export * from './api';\nexport * from './deep/mount';\n",
                    f"{folder}/src/api.ts": "export function f() {}\n",
                    f"{folder}/src/deep/mount.ts": "export function mount() {}\n",
                    f"{folder}/src/more.ts": "export function render() {}\n",
                    "packages/ab/package.json": json.dumps({"exports": {".": "./index.ts"}}),
                    "packages/ab/index.ts": "export const z = 1;\n"}

        include = ("--include", "packages/a/src/api.ts", "--include", "packages/ab/**")
        pinned, upstream = _pair(tmp_path, packages("packages/a"), packages("packages/core"), *include)
        for sides in ((pinned, upstream), (upstream, pinned)):
            result, _ = mod.compare(*sides, _skill(tmp_path, "`f`, `mount` and `render`\n"))
            assert (_news(result), _names(result, "unread")) == ([], ["f"])
            assert (result["counts"]["new_outside_scope"], result["counts"]["unread_outside_scope"]) == (0, 2)

    def test_a_name_of_two_packages_of_which_one_was_not_read(self, tmp_path) -> None:
        """`f` left the package both sides read, and the other one, renamed, may give it still."""
        def package(folder: str, text: str) -> dict:
            return {f"packages/{folder}/package.json": json.dumps({"exports": {".": "./index.ts"}}),
                    f"packages/{folder}/index.ts": text}

        both = {**package("p", "export function f() {}\nexport function g() {}\nexport function h() {}\n"),
                **package("q", "export function f() {}\n")}
        less = package("p", "export function h() {}\n")
        for other, lost in ((package("q2", "export function f() {}\n"), ["f"]), (package("q", "export const z = 1;\n"), [])):
            pinned, upstream = _pair(tmp_path / str(len(lost)), both, {**less, **other},
                                     "--include", "packages/p/**", "--include", "packages/q/**")
            for sides in ((pinned, upstream), (upstream, pinned)):
                result, _ = mod.compare(*sides, _skill(tmp_path))
                gone = set(_names(result, "removed") + _names(result, "added")) - {"z"}
                assert (gone, _names(result, "unread")) == ({"f", "g"} - set(lost), lost)

    def test_a_package_at_the_root_that_one_side_did_not_read(self, tmp_path) -> None:
        other = {"b/package.json": json.dumps({"exports": {".": "./index.ts"}}), "b/index.ts": "export const z = 1;\n"}
        pinned = {**_ts(index="export { f } from './f';\nexport { g } from './g';\n", f="export function f() {}\n",
                        g="export function g() {}\n"), **other}
        result = _compare(tmp_path, pinned, other, "--include", "src/f.ts", "--include", "b/**", skill="`f`, `g`\n")
        assert (_names(result, "removed"), _names(result, "unread")) == ([], ["f"])
        assert result["counts"]["unread_outside_scope"] == 1

    def test_a_package_that_goes_while_its_pattern_still_matches_is_gone(self, tmp_path) -> None:
        """A limit the docstring states: the pattern matches another package's files."""
        def package(folder: str, text: str, source: str = "src") -> dict:
            return {f"packages/{folder}/package.json": json.dumps({"exports": {".": f"./{source}/index.ts"}}),
                    f"packages/{folder}/{source}/index.ts": text}

        z = package("b", "export const z = 1;\n")
        pinned = {**package("a", "export function f() {}\n"), **package("ab", "export function g() {}\n", "lib"), **z}
        result = _compare(tmp_path, pinned, z, "--include", "packages/*/src/**", "--include", "packages/ab/lib/**")
        # the pattern of `packages/ab` matches nothing now, and that one is not a file of `packages/a`
        assert (_names(result, "removed"), _names(result, "unread")) == (["f"], ["g"])

    @pytest.mark.parametrize("files", [
        {"go.mod": "module d\n", "p/a.go": "package p\nfunc F() {}\n", "p/b.go": "package p\nfunc G() {}\nfunc H() {}\n"},
        {"a.py": "def F(): pass\n", "b.py": "def G(): pass\ndef H(): pass\n"},
    ])
    def test_the_pattern_alone_decides_where_only_files_in_scope_are_read(self, files, tmp_path) -> None:
        less = {file: text.rpartition("\n")[0].rpartition("\n")[0] + "\n" if "b." in file else text
                for file, text in files.items() if "a." not in file}
        include = [flag for file in files if file != "go.mod" for flag in ("--include", file)]
        pinned, upstream = _pair(tmp_path, files, less, *include)
        for sides in ((pinned, upstream), (upstream, pinned)):
            result, _ = mod.compare(*sides, _skill(tmp_path))
            # `H` left a file both sides read, `F` went with the only file its pattern matches
            assert (_names(result, "added") + _names(result, "removed"), _names(result, "unread")) == (["H"], ["F"])

    def test_a_folder_that_goes_from_a_package_both_sides_read(self, tmp_path) -> None:
        pinned = {**_ts(index="export * from './a/x';\nexport * from './b/y';\n"),
                  "src/a/x.ts": "export const x = 1;\n", "src/b/y.ts": "export const y = 1;\n"}
        upstream = {**_ts(index="export * from './a/x';\n"), "src/a/x.ts": "export const x = 1;\n"}
        result = _compare(tmp_path, pinned, upstream, "--include", "src/a/**", "--include", "src/b/**")
        assert (_names(result, "removed"), _names(result, "unread")) == (["y"], [])
        assert result["unmatched_include"] == [{"pattern": "src/b/**", "side": "upstream"}]

    BARREL = {"index": "export { a, b, c } from './m';\nexport * from './n';\nexport const z = 1;\n",
              "m": "export const a = 1;\nexport const b = 1;\nexport const c = 1;\n", "n": "export * from './deep';\n",
              "deep": "export const d = 1;\nexport function e(a: string) {}\n"}

    @pytest.mark.parametrize(("module", "text", "lost"), [
        ("index", "<<<<<<< HEAD\nexport { a, b, c } from './m';\n=======\nexport { a, b } from './m';\n>>>>>>> next\n"
                  "export * from './n';\nexport const z = 1;\n", {"a", "b", "c"}),
        ("index", "export { a, b c } from './m';\nexport * from './n';\nexport const z = 1;\n", {"c"}),
        ("deep", "export const d = 1;\nexport functio e(a: string) {}\n", {"e"}),
        ("n", "<<<<<<< HEAD\nexport * from './deep';\n=======\n>>>>>>> next\n", {"d", "e"}),
    ])
    def test_a_broken_barrel_loses_names_it_still_exports(self, module, text, lost, tmp_path) -> None:
        whole, broken = _pair(tmp_path, _ts(**self.BARREL), _ts(**{**self.BARREL, module: text}))
        assert [item["issue"] for item in broken["file_issues"]] == ["syntax-errors"]
        for sides in ((whole, broken), (broken, whole)):
            result, _ = mod.compare(*sides, _skill(tmp_path, "`a`, `b`, `c`, `d` and `e`\n"))
            assert not _news(result)
            assert set(_names(result, "unread")) == lost


# --------------------------------------------------------------------------
# No counts
# --------------------------------------------------------------------------


_CORE_AT = {"package.json": '{"name": "lib", "main": "./index.js"}', "src/one.js": "export function one() {}\nexport function two() {}\n"}
_MAKES = "function make(a) {}\nexport { make as default };\n"
_NAMES_BOTH = "export {{ default }} from '{}';\nexport {{ {} }} from './src/one.js';\n"


@needs_ast_grep
@pytest.mark.parametrize("flags, moved_to, unread", [
    (("--include", "index.js", "--include", "src/**"), "lib/core.js", ["default"]),
    (("--include", "**", "--tier-a-include", "src/*.js"), "src/next/core.js", ["default"]),
    (("--include", "**"), "src/next/core.js", []),
    (("--include", "index.js", "--include", "src/**"), None, []),
], ids=["out-of-the-brief", "out-of-tier-a", "within-the-brief", "gone"])
def test_a_default_that_only_left_the_brief_is_not_gone(tmp_path, flags, moved_to, unread):
    """The extractor leaves a default a .js file lists out of the names when the brief leaves out its file, so that one
    side alone names it: not compared, as any name there, and no removal. Nor is it new the other way round. Any other name is compared."""
    old = {**_CORE_AT, "index.js": _NAMES_BOTH.format("./src/core.js", "one, two"), "src/core.js": _MAKES}
    new = {**_CORE_AT, "index.js": _NAMES_BOTH.format(f"./{moved_to}", "one"), moved_to: _MAKES} if moved_to else {
        **_CORE_AT, "index.js": "export { one } from './src/one.js';\n"}
    there = _compare(tmp_path / "a", old, new, *flags, skill="Call `default(a)`.\n")
    assert (_names(there, "removed"), _names(there, "unread"), there["counts"]["documented_removed"]) == (
        ["two"] if moved_to else ["default", "two"], unread, 0 if moved_to else 1)
    back = _compare(tmp_path / "b", new, old, *flags, skill="Call `default(a)`.\n")
    assert (_names(back, "added"), _names(back, "unread")) == (["two"] if moved_to else ["default", "two"], unread)


@needs_ast_grep
@pytest.mark.parametrize("no_one_name", [
    "import * as all from './src/one.js';\nexport { all as default };\n",
    "export { default } from './gone.js';\n",
    "export { default } from 'elsewhere';\n",
], ids=["a-whole-module", "a-file-the-tree-lacks", "another-library-s"])
def test_a_listed_default_that_turns_into_no_one_name_is_not_gone(tmp_path, no_one_name):
    """index.js lists a default on both sides, and on one of them the extractor leaves it out: `default` is not
    compared, in neither direction."""
    files = {"package.json": '{"name": "lib", "version": "1.0.0", "main": "index.js"}', "src/core.js": "export default function make(a) {}\n",
             "src/one.js": "export const in_one = 1;\n"}
    old = {**files, "index.js": "export { default } from './src/core.js';\nexport const one = 1;\n"}
    new = {**files, "index.js": f"{no_one_name}export const one = 1;\n"}
    for name, before, after in (("there", old, new), ("back", new, old)):
        out = _compare(tmp_path / name, before, after, skill="Call `default(a)`.\n")
        assert (_names(out, "removed"), _names(out, "added"), _names(out, "unread")) == ([], [], ["default"])


@pytest.mark.parametrize("index", ["function make(a) {}\nexport { make as default };\n", "export { default } from './src/core.js';\n"],
                         ids=["its-own", "passed-on"])
def test_a_default_beside_an_added_whole_module_is_not_gone(tmp_path, index):
    """An added entry point whose default is a whole module leaves the library with no one default, as in TypeScript:
    `default` is not compared, though index.js lists it as before."""
    old = {"package.json": '{"name": "lib", "exports": {".": "./index.js"}}', "index.js": index + "export const one = 1;\n", "src/core.js": _MAKES}
    new = {**old, "package.json": '{"name": "lib", "exports": {".": "./index.js", "./all": "./all.js"}}',
           "all.js": "import * as all from './index.js';\nexport { all as default };\n"}
    for name, before, after in (("there", old, new), ("back", new, old)):
        out = _compare(tmp_path / name, before, after, skill="Call `default(a)`.\n")
        assert (_names(out, "removed"), _names(out, "added"), _names(out, "unread")) == ([], [], ["default"])


def _plain_extraction(**changes) -> dict:
    """The least of an extraction that compare() gives counts for."""
    return {
        "status": "ok", "truncated": False, "errors": [], "warnings": [], "file_issues": [], "exports": [],
        "files_in_scope_list": [],
        "scope": {"include": [], "exclude": [], "tier_a_include": None},
        "entry_points": {"by_language": {"python": "barrel"}, "files": [], "unresolved": []},
        "entry_point_diff": {
            "public": [{"name": "a", "language": "python", "entry": "demo/__init__.py", "via": "declaration",
                        "local": None, "file": "demo/__init__.py", "line": 1}],
            "other_definitions": [],
        },
        "counts": {"effective_denominator": 1, "effective_denominator_basis": "all-files"},
        **changes,
    }


class TestRefusals:
    def test_the_plain_extraction_gives_counts(self, tmp_path) -> None:
        result, reason = mod.compare(_plain_extraction(), _plain_extraction(), _skill(tmp_path))
        assert reason is None
        assert result["counts"] == {"new": 0, "new_outside_scope": 0, "documented_removed": 0, "documented_changed": 0,
                                    "unread": 1, "unread_outside_scope": 0}  # the name has no record on either side

    @pytest.mark.parametrize(("changes", "reason"), [
        ({"status": "incomplete"}, "extraction-failed"),
        ({"status": "no-ast-grep", "entry_point_diff": None, "counts": None}, "extraction-failed"),
        ({"errors": [{"reason": "time-limit", "unread": ["demo/a.py"]}]}, "extraction-failed"),
        ({"truncated": True}, "extraction-failed"),
        ({"counts": None}, "extraction-failed"),
        ({"entry_point_diff": None}, "extraction-failed"),
        *[({"file_issues": [{"file": "demo/a.py", "issue": issue}]}, "extraction-failed")
          for issue in ("missing", "not-utf8", "unreadable")],
        *[({"warnings": [f"demo/a.py: {sign}: more"]}, "extraction-failed") for sign in mod.UNREAD_WARNINGS],
        ({"counts": {"effective_denominator": 0, "effective_denominator_basis": "all-files"}}, "no-public-names"),
        ({"entry_points": {"by_language": {"python": "barrel", "javascript": "empty-barrel"}, "files": [],
                           "unresolved": []}}, "entry-point-without-names"),
        ({"entry_points": {"by_language": {"python": "no-entry-point"}, "files": [], "unresolved": []}},
         "entry-points-differ"),
    ])
    def test_one_side_that_cannot_be_trusted(self, changes, reason, tmp_path) -> None:
        skill = _skill(tmp_path)
        assert mod.compare(_plain_extraction(**changes), _plain_extraction(), skill) == (None, reason)
        assert mod.compare(_plain_extraction(), _plain_extraction(**changes), skill) == (None, reason)

    def test_nothing_at_all_is_a_failed_extraction(self, tmp_path) -> None:
        assert mod.compare({}, _plain_extraction(), _skill(tmp_path)) == (None, "extraction-failed")

    @pytest.mark.parametrize("changes", [
        {"file_issues": [{"file": "demo/a.py", "issue": "syntax-errors", "count": 1, "line": 3}]},
        {"warnings": ["scope.include pattern 'x/**' matches no file",
                      "scope.tier_a_include counts no public name: effective_denominator counts scope.include"]},
        {"entry_points": {"by_language": {"python": "barrel", "go": "no-entry-point"}, "files": [], "unresolved": []}},
    ])
    def test_what_is_no_reason_to_refuse(self, changes, tmp_path) -> None:
        assert mod.compare(_plain_extraction(), _plain_extraction(**changes), _skill(tmp_path))[1] is None

    def test_the_extractor_still_writes_each_warning(self) -> None:
        """Less the line breaks of a string written over two lines."""
        source = (SCRIPTS / "skf-extract-public-api.py").read_text(encoding="utf-8")
        for sign in mod.UNREAD_WARNINGS:
            assert sign in source, sign

    @needs_ast_grep
    @pytest.mark.parametrize(("broken", "reason"), [
        (_py(__init__="from .a import f\n", a="def f(): pass\ndef (\n"), "extraction-failed"),
        ({**_py(__init__="from .a import f\n"), "demo/a.py": "# caf\u00e9\ndef f(): pass\n".encode("latin-1")},
         "extraction-failed"),
        (_py(__init__=""), "no-public-names"),
        ({"a.py": "def f(): pass\n"}, "entry-points-differ"),
    ])
    def test_a_source_the_extractor_could_not_read(self, broken, reason, tmp_path) -> None:
        whole, part = _pair(tmp_path, _py(__init__="from .a import f\n", a="def f(): pass\n"), broken)
        assert mod.compare(whole, part, _skill(tmp_path)) == (None, reason)

    @needs_ast_grep
    @pytest.mark.parametrize("broken", [
        {"package.json": "{", "src/index.ts": "export const a = 1;\n"},
        {"package.json": '{"name": "demo", "main": "index.js"}', "index.js": "module.exports = { a };\nfunction a() {}\n"},
    ])
    def test_a_package_the_extractor_could_not_read(self, broken, tmp_path) -> None:
        sides = _pair(tmp_path, _ts(index="export const a = 1;\n"), broken)
        assert mod.compare(*sides, _skill(tmp_path))[1] in ("extraction-failed", "no-public-names")


class TestTheStructuralDiff:
    def test_a_row_or_a_list_it_does_not_know_counts_for_nothing(self, monkeypatch, tmp_path) -> None:
        export = {"export_name": "a", "source_file": "demo/__init__.py", "source_line": 1, "signature": "def a():",
                  "language": "python", "export_type": "function", "ast_node_type": "function_definition"}
        side = _plain_extraction(exports=[export])
        diff = mod._sibling("skf-structural-diff.py")
        given = {"name": "a", "file": "demo/__init__.py", "baseline_value": 1, "current_value": 2}
        real = diff.diff_inventories

        def later(*args, **kwargs):
            found = real(*args, **kwargs)
            return {**found, "changed": [{**given, "field": "line"}, {**given, "field": "deprecated"}],
                    "deprecated": [given]}

        monkeypatch.setattr(diff, "diff_inventories", later)
        result, _ = mod.compare(side, copy.deepcopy(side), _skill(tmp_path))
        assert result["names"]["changed"] == []
        assert result["counts"]["unread"] == 0

    def test_the_scripts_the_answer_depends_on_are_named(self, monkeypatch, tmp_path) -> None:
        loaded = {"skf-drift-sentinel.py"}
        real = importlib.util.spec_from_file_location

        def spec(name, path, *args, **kwargs):
            loaded.add(Path(path).name)
            return real(name, path, *args, **kwargs)

        fresh = _script("skf_drift_sentinel_fresh", "skf-drift-sentinel.py")
        monkeypatch.setattr(importlib.util, "spec_from_file_location", spec)
        side = _plain_extraction(exports=[{"export_name": "a", "source_file": "demo/__init__.py", "source_line": 1,
                                           "signature": "def a(b: int):", "language": "python", "export_type": "function",
                                           "ast_node_type": "function_definition"}])
        assert fresh.compare(side, copy.deepcopy(side), _skill(tmp_path, "`a`\n"))[1] is None
        source = (SCRIPTS / "skf-drift-sentinel.py").read_text(encoding="utf-8")
        loaded |= set(re.findall(r'_sibling\("([^"]+)"\)', source))
        # An extraction loads the workspace script alone: test_skf_drift_sentinel_check.py runs one.
        assert sorted(loaded - NO_ANSWER | {"skf-detect-workspaces.py"}) == list(mod.ANSWER_SCRIPTS)


# --------------------------------------------------------------------------
# What the skill documents
# --------------------------------------------------------------------------


def _marked(order: random.Random) -> tuple[str, list[list[str]]]:
    """A Markdown text, and for each of its lines the words written there as
    code: they start with `c`, and every other word with `p`."""
    numbers, lines, code = itertools.count(), [], []

    def words(kind: str, most: int = 3) -> list[str]:
        return [f"{kind}{next(numbers)}" for _ in range(order.randint(1, most))]

    def add(line: str, *inside: str) -> None:
        lines.append(line)
        code.append(list(inside))

    def prose() -> None:
        parts, inside = [order.choice(["", "# ", "- ", "1. ", "| "]) + " ".join(words("p"))], []
        for _ in range(order.randrange(4)):
            shape = order.choice(["plain", "escaped", "link", "span", "span", "longer span"])
            if shape in ("span", "longer span"):
                held = words("c")
                inside += held
                run = "`" * order.randint(2 if shape == "longer span" else 1, 3)
                parts.append(run + (" ` " if shape == "longer span" else " ").join(held) + run)
            else:
                mark = {"plain": "{}", "escaped": "\\`{}", "link": "[{}](p.md)"}[shape]
                parts.append(mark.format(" ".join(words("p"))))
        add(" ".join([*parts, *words("p")]), *inside)

    def span_over_lines() -> None:
        (first, *_), (second, *_) = words("c"), words("c")
        add(f"{words('p')[0]} `{first}", first)
        add(f"{second}` {words('p')[0]}", second)

    def fence(last: bool) -> None:
        mark, size, indent = order.choice("`~"), order.randint(3, 5), " " * order.randrange(4)
        add(indent + mark * size + order.choice(["", words("p")[0], " " + words("p")[0]]))
        for _ in range(order.randrange(5)):
            inner = order.choice(["words", "words", "blank", "other fence", "shorter fence", "lone mark"])
            held = [] if inner in ("blank", "other fence", "shorter fence") else words("c")
            add(indent + {"blank": "", "other fence": ("~" if mark == "`" else "`") * 3, "shorter fence": mark * (size - 1),
                          "lone mark": "` " + " ".join(held)}.get(inner, " ".join(held)), *held)
        if not (last and order.random() < 0.5):  # else it goes on to the end of the text
            add(indent + mark * (size + order.randrange(2)))

    count = order.randint(1, 6)
    for n in range(count):
        order.choice([prose, prose, span_over_lines, lambda last=n == count - 1: fence(last)])()
        add("")
    return "\n".join(lines), code


class TestDocumented:
    @pytest.mark.parametrize("text", [
        "Call `load()` first.\n",
        "Call ``load(`x`)`` first.\n",
        "Call `the\nfunction load` first.\n",
        "| name |\n|---|\n| `load` |\n",
        "```python\nload()\n```\n",
        "~~~\nload()\n~~~\n",
        "````markdown\n```python\nx()\n```\nload()\n````\n",
        "~~~markdown\n```\nload()\n~~~\n",
        "- first\n\n  ```bash\n  load\n  ```\n",
        "```python\nload()\n",
        "```\r\nload()\r\n```\r\n",
    ])
    def test_written_as_code(self, text, tmp_path) -> None:
        line = next(n for n, row in enumerate(text.split("\n"), start=1) if "load" in row)
        assert mod.documented(_skill(tmp_path, text))("load") == f"SKILL.md:{line}"

    @pytest.mark.parametrize("text", [
        "This is load-bearing: load it.\n",
        "Call `loader()`, `x_load` or `$load`.\n",
        "Use `x` to load.\n",
        "```load\nx()\n```\nThen load it.\n",
        "````markdown\n```\nx()\n```\n````\nThen load it.\n",
        "```\nx()\n````\nThen load it.\n",
        "- first\n\n  ```bash\n  x\n- then load it\n",
        "A lone ` and then load.\n",
        "[load](https://example.com/load)\n",
    ])
    def test_not_written_as_code(self, text, tmp_path) -> None:
        assert mod.documented(_skill(tmp_path, text))("load") is None

    def test_the_first_line_of_the_first_file(self, tmp_path) -> None:
        package = _skill(tmp_path, "# demo\n", b="`load`\n", a="Prose: load.\n\n`load`\n`load`\n")
        _write(package, {"references/deep/c.md": "`dump`\n", "references/notes.txt": "`dump`\n"})
        lookup = mod.documented(package)
        assert lookup("load") == "references/a.md:3"
        assert lookup("dump") is None

    def test_a_byte_order_mark_is_no_text(self, tmp_path) -> None:
        package = _write(_skill(tmp_path), {"references/a.md": b"\xef\xbb\xbf```python\nrun()\n```\n\nThen stop.\n"})
        lookup = mod.documented(package)
        assert (lookup("run"), lookup("stop")) == ("references/a.md:2", None)

    def test_a_file_that_cannot_be_read_is_an_error(self, tmp_path) -> None:
        def message(package: Path) -> str:
            with pytest.raises(OSError) as caught:
                mod.documented(package)
            assert str(tmp_path) not in str(caught.value)
            return str(caught.value)

        assert message(tmp_path).startswith("cannot read SKILL.md of the skill: ")
        package = _write(_skill(tmp_path), {"references/wide.md": "`f`\n".encode("utf-16"), "references/dir.md/x.txt": ""})
        assert message(package) == "cannot read references/wide.md of the skill: it is not UTF-8"
        (package / "references" / "wide.md").unlink()
        assert mod.documented(package)("f") is None  # a folder is no reference
        try:
            (package / "references" / "gone.md").symlink_to(Path("nowhere.md"))
        except OSError:
            pytest.skip("no right to make a link")
        assert message(package).startswith("cannot read references/gone.md of the skill: ")

    def test_what_is_written_as_code_stays_and_nothing_else(self) -> None:
        for seed in range(1500):
            text, code = _marked(random.Random(seed))
            kept = [re.findall(r"[cp]\d+", line) for line in mod._code(text).split("\n")]
            assert kept == code, f"seed {seed}\n{text}"

    def test_no_mix_of_marks_fails_or_moves_a_line(self) -> None:
        pieces = ["`", "``", "```", "~~~", "\\`", "\\", "x", " ", "\n", "\n\n", "    ", "- ", "> ", "|", "|---|", "<!--",
                  "-->", "<div>", "](", "://"]
        for seed in range(1500):
            order = random.Random(seed)
            text = "".join(order.choice(pieces) for _ in range(order.randrange(1, 40)))
            for kept, line in zip(mod._code(text).split("\n"), text.split("\n"), strict=True):
                assert len(kept) <= len(line)
