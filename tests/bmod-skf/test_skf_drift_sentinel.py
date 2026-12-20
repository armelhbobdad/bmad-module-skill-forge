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
import json
import random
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
        "def formatted(a: int, b: dict[str, int] = {}, *args, **kwargs) -> list[int]: return []\n"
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
        # unread: `constant` and `Private`, which no recipe records
        assert result["counts"] == {"new": 2, "new_outside_scope": 0, "documented_removed": 1,
                                    "documented_changed": 1, "unread": 2}

    def test_typescript_lists_exactly_what_changed(self, typescript_pair, tmp_path) -> None:
        result, reason = mod.compare(*typescript_pair, _skill(tmp_path))
        assert reason is None
        assert _names(result, "added") == ["brandNew", "hiddenEarlier", "shownLater"]
        assert _names(result, "removed") == ["gone", "hiddenLater"]
        assert _names(result, "changed") == TS_CHANGED
        assert result["counts"]["unread"] == 0

    def test_an_entry_names_the_definition_on_each_side(self, python_pair, tmp_path) -> None:
        result, _ = mod.compare(*python_pair, _skill(tmp_path, "# demo\n\nCall `moved_and_changed()` or `gone`.\n"))
        assert result["names"]["added"][0] == {"name": "brand_new", "at": "demo/api.py:41"}
        assert result["names"]["removed"][0] == {"name": "gone", "covered": True, "documented": "SKILL.md:3",
                                                 "pinned_at": "demo/api.py:8"}
        assert {"name": "moved_and_changed", "covered": True, "documented": "SKILL.md:3",
                "pinned_at": "demo/old.py:2", "at": "demo/new.py:2"} in result["names"]["changed"]

    @pytest.mark.parametrize("pair", ["python_pair", "typescript_pair"])
    def test_a_side_does_not_differ_from_itself(self, pair, request, tmp_path) -> None:
        for side in request.getfixturevalue(pair):
            result, _ = mod.compare(side, copy.deepcopy(side), _skill(tmp_path))
            assert result["names"] == {"added": [], "removed": [], "changed": []}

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
            "src/lib.rs": "pub fn same<'a>(x: &'a str, y: u8) -> &'a str { x }\npub async fn sync() {}\n"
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
        assert result["names"]["changed"] == []

    @pytest.mark.parametrize(("pinned", "upstream"), [
        ("export function f() {}", "export function* f() {}"),
        ("export const f: One = load();", "export const f: Two = load();"),
        ("export const f: Handler = (a) => a;", "export const f: Other = (a) => a;"),
        ("export const f = (a: 'x, y') => a;", "export const f = (a: 'x,y') => a;"),
        ("export function f(): Array<{\n  a: string;\n}> {}", "export function f(): Promise<{\n  a: string;\n}> {}"),
        ("export class T {}", "export abstract class T {}"),
        ("export class T\n  extends One\n{}", "export abstract class T extends One {}"),
        ("export class T\n  extends One\n{}", "export class T<A> extends One {}"),
        ("export type T = One;", "export type T = One | Two;"),
        ("export type T = One", "export type T = One | Two"),
        ("export type T = One & {\n  a: string;\n};", "export type T = Two & {\n  a: string;\n};"),
        ("export enum T { A }", "export enum T { A, B }"),
        ("export interface T { a: string }", "export type T = { a: string };"),
    ])
    def test_declared_otherwise(self, pinned, upstream, tmp_path) -> None:
        result = _compare(tmp_path, _ts(index=pinned + "\n"), _ts(index=upstream + "\n"))
        assert len(result["names"]["changed"]) == 1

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

    def test_a_namespace_counts_as_its_members(self, tmp_path) -> None:
        extraction = _extract(tmp_path, _ts(index="export * as tools from './tools';\nexport * as other from 'other';\n",
                                            tools="export const a = 1;\nexport function b() {}\n"))
        names = mod.public_names(extraction)
        assert set(names) == {"a", "b", "other"}
        assert sum(held["covered"] for held in names.values()) == extraction["counts"]["effective_denominator"]
        assert names["b"]["at"] == "src/tools.ts:2"
        assert names["other"]["at"] is None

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
        for n, (seen, unseen, unread) in enumerate([(star, other, 2), (space, other_space, 3), (sub, lost, 2)]):
            seen, unseen = _pair(tmp_path / str(n), seen, unseen)
            for sides in ((seen, unseen), (unseen, seen)):
                result, _ = mod.compare(*sides, _skill(tmp_path, "`a`, `b` and `tools`\n"))
                assert result["names"] == {"added": [], "removed": [], "changed": []}, n
                assert result["counts"]["unread"] == unread, n

    def test_what_neither_side_could_follow_hides_no_change(self, tmp_path) -> None:
        both = "export * from 'other';\n"
        result = _compare(tmp_path, _ts(index=both + "export const a = 1;\n"), _ts(index=both + "export const b = 1;\n"))
        assert (_names(result, "added"), _names(result, "removed")) == (["b"], ["a"])


# --------------------------------------------------------------------------
# No counts
# --------------------------------------------------------------------------


def _plain_extraction(**changes) -> dict:
    """The least of an extraction that compare() gives counts for."""
    return {
        "status": "ok", "truncated": False, "errors": [], "warnings": [], "file_issues": [], "exports": [],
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
                                    "unread": 1}  # the name has no record on either side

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
                           "unresolved": []}}, "no-public-names"),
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


# --------------------------------------------------------------------------
# What the skill documents
# --------------------------------------------------------------------------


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

    def test_a_skill_with_no_file_is_an_error(self, tmp_path) -> None:
        with pytest.raises(FileNotFoundError):
            mod.documented(tmp_path)

    def test_every_line_of_any_text_keeps_its_place(self) -> None:
        """Code stays, all else is blanked, and no line moves, in texts made of
        the marks that open and close code."""
        pieces = ["`", "``", "```", "~~~", "\\`", "\\", "x", " ", "\n", "\n\n", "    ", "- ", "> ", "|", "|---|", "<!--",
                  "-->", "<div>", "](", "://"]
        for seed in range(3000):
            order = random.Random(seed)
            text = "".join(order.choice(pieces) for _ in range(order.randrange(1, 40)))
            code = mod._code(text)
            assert [len(line) for line in code.split("\n")] <= [len(line) for line in text.split("\n")]
            assert len(code.split("\n")) == len(text.split("\n"))
            assert code.count("x") <= text.count("x")
