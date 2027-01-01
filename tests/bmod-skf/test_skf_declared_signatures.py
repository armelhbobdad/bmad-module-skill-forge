#!/usr/bin/env python3
"""Tests for the signatures audit-skill compares: what a function declared at the commit the skill was built from
against what it declares today.

The provenance map holds a function's parameters as a list and the snapshot holds one signature text, so until now an
audit never compared them. skf-extraction-snapshot.py build reads both declarations (`declared_then`,
`declared_now`), skf-structural-diff.py compares them with the map, and skf-severity-classify.py's proven_change says
what they prove. Each rule has an input it grades and a near one it only lists: a wrong CRITICAL stops `maintain`,
while a listed difference still stands in the report.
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


snapshot = _module("declared_snapshot", SCRIPTS / "skf-extraction-snapshot.py")
differ = _module("declared_diff", SCRIPTS / "skf-structural-diff.py")
classifier = _module("declared_classify", SCRIPTS / "skf-severity-classify.py")
runner = _module("declared_runner", SCRIPTS / "skf-extract-public-api.py")
render = _module("declared_render", REPO / "skills" / "skf-audit-skill" / "scripts" / "render-drift-tables.py")

SOURCE_REPO = "https://example.com/acme/lib"
CLONE = "repos/example.com/acme/lib"  # where SKF keeps its clone of it


# --------------------------------------------------------------------------
# what two declarations prove
# --------------------------------------------------------------------------


def _read(text: str, file: str, name: str = "f") -> dict | None:
    source = snapshot._Declarations(text, runner._file_language(file))
    read = source.read(name)
    return read and {**read, **source.doubt(name)}


def _proves(before: str, after: str, file: str) -> str | None:
    sides = [_read(text.replace(": ...", ":\n    pass"), file) for text in (before, after)]
    assert None not in sides, sides
    return classifier.proven_change(*sides, file)


PY = [
    # a parameter that is gone, and the one a `**kwargs` still takes
    ("def f(a: int): ...", "def f(b: int): ...", "parameter_count"),
    ("def f(a, b): ...", "def f(a): ...", "parameter_count"),
    ("def f(a, b=1): ...", "def f(a): ...", "parameter_count"),
    ("def f(a, *, b): ...", "def f(a): ...", "parameter_count"),
    ("def f(a, b): ...", "def f(a, *args): ...", "parameter_count"),
    ("def f(a, b=1): ...", "def f(a, *args): ...", "parameter_count"),
    ("def f(a, b=1): ...", "def f(a, **kwargs): ...", "kwargs_parameter"),
    ("def f(a, *, b=1): ...", "def f(a, **options): ...", "kwargs_parameter"),
    ("def f(a, b): ...", "def f(a, **kwargs): ...", "parameter_count"),
    ("def f(a, b, c=1): ...", "def f(a, **kwargs): ...", "parameter_count"),
    ("def f(a, b=1, /): ...", "def f(a, /, **kwargs): ...", "parameter_count"),
    ("def f(a, *args): ...", "def f(a): ...", None),
    ("def f(a, **kwargs): ...", "def f(a): ...", None),
    ("def f(a, **kwargs): ...", "def f(a, b): ...", None),
    ("def f(a, *args): ...", "def f(a, *names): ...", None),
    ("def f(a, /): ...", "def f(b, /): ...", None),
    # a new one a call must give, wherever it stands, and one that lost its default
    ("def f(a): ...", "def f(a, b): ...", "required_parameter"),
    ("def f(a): ...", "def f(b, a): ...", "required_parameter"),
    ("def f(a): ...", "def f(a, *, b): ...", "required_parameter"),
    ("def f(a=1): ...", "def f(a): ...", "required_parameter"),
    ("def f(a, b=1): ...", "def f(b, a): ...", "required_parameter"),
    # a new one a call may leave out
    ("def f(a): ...", "def f(a, b=1): ...", "optional_parameter"),
    ("def f(a): ...", "def f(a, *args): ...", "optional_parameter"),
    ("def f(a): ...", "def f(a=1): ...", "optional_parameter"),
    # a default is compared by its value
    ("def f(a=1): ...", "def f(a=2): ...", "default_value"),
    ("def f(a='x'): ...", "def f(a='y'): ...", "default_value"),
    ("def f(a=None): ...", "def f(a=False): ...", "default_value"),
    ("def f(a=(1)): ...", "def f(a=(1,)): ...", "default_value"),
    ("def f(a='x'): ...", 'def f(a="x"): ...', None),
    ("def f(a=1000): ...", "def f(a=1_000): ...", None),
    ("def f(a=16): ...", "def f(a=0x10): ...", None),
    ("def f(a=30): ...", "def f(a=30.0): ...", None),
    ("def f(a=None): ...", "def f(a=[]): ...", None),
    ("def f(a=''): ...", "def f(a=None): ...", None),
    ("def f(a=ONE): ...", "def f(a=TWO): ...", None),
    ("def f(a=ONE): ...", "def f(a=1): ...", None),
    ("def f(a=...): ...", "def f(a=1): ...", None),
    # async, with one stated return type that says what the caller gets
    ("def f(a) -> int: ...", "async def f(a) -> int: ...", "signature"),
    ("async def f(a) -> 'int': ...", "def f(a) -> int: ...", "signature"),
    ("def f(a): ...", "async def f(a): ...", None),
    ("def f(a) -> int: ...", "async def f(a) -> str: ...", None),
    ("def f(a) -> Awaitable[int]: ...", "async def f(a) -> Awaitable[int]: ...", None),
    ("def f(a) -> AsyncIterator[int]: ...", "async def f(a) -> AsyncIterator[int]: ...", None),
    ("def f(a) -> Items: ...", "async def f(a) -> Items:\n    yield 1", None),
    ("def f(a) -> Items:\n    yield 1", "async def f(a) -> Items: ...", "signature"),
    ("def f(a) -> int: ...", "@tool\nasync def f(a) -> int: ...", None),
    ("@tool\nasync def f(a) -> int: ...", "def f(a) -> int: ...", None),
    ("def f(a) -> int: ...", "async def f(a) -> int: ...\n\nprint 'python 2'", None),
    ("def f(a) -> int: ...", "@tool(\n    1,\n)\n# why\nasync def f(a) -> int: ...", None),
    ("def f(a) -> int: ...", "async def f(a, b) -> int: ...", "signature"),
    ("def f(a) -> Items: ...", "async def f(a, b) -> Items:\n    yield 1", "required_parameter"),
    # a decorator may give a parameter itself, or take others: each beside the same change without one
    ("@cli.command()\ndef f(a): ...", "@cli.command()\n@click.option('--b')\ndef f(a, b): ...", None),
    ("def f(a): ...", "def f(a, b): ...", "required_parameter"),
    ("@with_session\ndef f(a, session): ...", "@with_session\ndef f(a): ...", None),
    ("def f(a, session): ...", "def f(a): ...", "parameter_count"),
    ("def f(a, b=1): ...", "@tool\ndef f(a, b=2): ...", None),
    ("@tool\ndef f(a, b=1): ...", "def f(a, b=2): ...", None),
    ("def f(a, b=1): ...", "def f(a, b=2): ...", "default_value"),
    ("@tool\ndef g(): ...\n\n\ndef f(a, b): ...", "@tool\ndef g(): ...\n\n\ndef f(a): ...", "parameter_count"),
    ("@tool\nasync def f(a, b):\n    yield 1", "@tool\nasync def f(a):\n    yield 1", None),
    ("async def f(a, b):\n    yield 1", "async def f(a):\n    yield 1", "parameter_count"),
    ("def f(a, b): ...\n\nprint 'python 2'", "def f(a): ...", None),
    ("def f(a, b): ...", "def f(a): ...\n\nprint 'python 2'", None),
    ("""'''\ndef f(a, b): ...\n'''\nf = make()""", "def f(a): ...", None),  # the older one is an example in a text
    # no caller need notice
    ("def f(a: int): ...", "def f(a: str): ...", None),
    ("def f(a) -> int: ...", "def f(a) -> str: ...", None),
    ("def f(a): ...", "def f(a: int): ...", None),
    ("def f(a, b): ...", "def f(b, a): ...", None),
    ("def f(a, b): ...", "def f(a, *, b): ...", None),
    ("def f(a, b=1): ...", "def f(a, *, b=2): ...", None),
]
TS = [
    ("export function f(a: string, b: number): void {", "export function f(a: string): void {", "parameter_count"),
    ("export function f(a: string, b?: number): void {", "export function f(a: string): void {", "parameter_count"),
    ("export const f = (a: string) => a", "export const f = () => 1", "parameter_count"),
    ("export async function f(a: string): Promise<string> {", "export function f(a: string): Promise<string> {", None),
    (r"export function f(a = '\d') {", "export function f(a = 'd') {", None),
    ("export function f(a: string, ...b: string[]) {", "export function f(a: string) {", None),
    ("export function f(a: string) {", "export function f(a: string, b: number) {", "required_parameter"),
    ("export function f(a: string, b?: number) {", "export function f(a: string, b: number) {", "required_parameter"),
    ("export function f(a: string) {", "export function f(b: number, a: string) {", None),
    ("export function f(a: string) {", "export function f(a: string, { b }: Options) {", None),
    ("export function f(a: string) {", "export function f(b: string) {", None),
    ("export function f({ a }: Props) {", "export function f({ a, b }: Props) {", None),
    ("export function f(a: string) {", "export function f(a: string, b?: number) {", "optional_parameter"),
    ("export function f(a: string) {", "export function f(a: string, ...b: string[]) {", "optional_parameter"),
    ("export function f(a = 1) {", "export function f(a = 2) {", "default_value"),
    ("export function f(a = true) {", "export function f(a = false) {", "default_value"),
    ("export function f(a = 'x') {", 'export function f(a = "x") {', None),
    ("export function f(a = '\\x41') {", "export function f(a = 'A') {", None),
    ("export function f(a = null) {", "export function f(a = '') {", None),
    ("export function f(a: string): number {", "export async function f(a: string): number {", None),
    ("export function f(a: string): void {", "export function f(a: number): void {", None),
]
JS = [
    ("export function f(a, b) {", "export function f(a) {", "parameter_count"),
    ("export function f(a) {", "export function f(a, b) {", None),
    ("export function f(a = 1) {", "export function f(a) {", None),
    ("export function f(a) {", "export function f(a, b = 1) {", "optional_parameter"),
]
RUST = [
    ("pub fn f(a: u8) -> u8 {", "pub fn f(a: u8, b: u8) -> u8 {", "required_parameter"),
    ("pub fn f(a: u8, b: u8) -> u8 {", "pub fn f(a: u8) -> u8 {", "parameter_count"),
    ("pub fn f(a: u8) -> u8 {", "pub async fn f(a: u8) -> u8 {", "signature"),
    ("pub fn f(a: u8) {", "pub async fn f(a: u8) {", None),
    ("pub fn f(a: u8) -> BoxFuture<u8> {", "pub async fn f(a: u8) -> BoxFuture<u8> {", None),
    ("pub fn f(a: u8) {", "pub fn f(a: u16) {", None),
]
GO = [
    ("func f(a string) {", "func f(a string, b int) {", "required_parameter"),
    ("func f(a string, b int) {", "func f(a string) {", "parameter_count"),
    ("func f(a string) {", "func f(a string, opts ...Option) {", "optional_parameter"),
    ("func f(a string, opts ...Option) {", "func f(a string) {", None),
    ("func f(a string) {", "func f(b string) {", None),
]


@pytest.mark.parametrize("before, after, category, file", [
    (*row, file) for file, rows in (("a.py", PY), ("a.ts", TS), ("a.js", JS), ("a.rs", RUST), ("a.go", GO))
    for row in rows], ids=lambda value: value if isinstance(value, str) else "listed")
def test_two_declarations_prove_what_a_caller_must_notice(before, after, category, file):
    assert _proves(before, after, file) == category
    assert category is None or any(category in rule["categories"] for rule in classifier.RULES)


@pytest.mark.parametrize("text, file", [
    ("if NEW:\n    def f(a):\n    pass\nelse:\n    def f(b):\n    pass\n", "a.py"),
    ("@overload\ndef f(a: int):\n    pass\n@overload\ndef f(a: str):\n    pass\ndef f(a):\n    pass\n", "a.py"),
    ("f = partial(g, 1)\n", "a.py"),
    ("export const f: Handler = (a) => a;\n", "a.ts"),
    ("export function f(a: string /* the name */): void {\n}\n", "a.ts"),
    ("export function f(a: string): void;\nexport function f(a: number): void;\n", "a.ts"),
    ("export const f = memo(g);\n", "a.ts"),
    ("def f(" + ", ".join(f"a{i}=1" for i in range(3000)) + "):\n    pass\n", "a.py"),
    ("def f(a): return a\n", "a.py"),
], ids=["two-arms", "overloads", "no-def", "a-stated-type", "a-block-comment", "ts-overloads", "a-wrapped-one",
        "a-line-too-long", "a-body-on-the-same-line"])
def test_what_is_not_one_plain_declaration_is_not_read(text, file):
    assert _read(text, file) is None


def test_the_declaration_at_the_margin_is_the_exported_one():
    text = "class A:\n    def f(self, b):\n    pass\n\ndef f(a):\n    pass\n"
    assert _read(text, "a.py")["params"] == ["a"]
    source = snapshot._Declarations(text, "python")
    assert source.read("f", 5)["params"] == ["a"] and source.read("f", 2) is None
    assert _read("if NEW:\n    def f(a):\n        pass\n", "a.py")["params"] == ["a"]  # the one declaration, inside an `if`


def test_a_python_text_that_reads_as_a_comment_elsewhere_is_a_default():
    assert _read("def f(a, files='src/*'):\n    pass\n", "a.py")["params"] == ["a", "files = 'src/*'"]


# --------------------------------------------------------------------------
# an audit: the snapshot, its diff and the findings
# --------------------------------------------------------------------------


def _write(root: Path, files: dict[str, str]) -> None:
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_bytes(text.encode("utf-8"))


def _git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.com", "-c",
                           "commit.gpgsign=false", "-c", "core.autocrlf=false", *args], capture_output=True, text=True,
                          check=True, timeout=60, env={**os.environ, "HUSKY": "0"}).stdout.strip()


def _commit(root: Path, files: dict[str, str]) -> str:
    _write(root, files)
    if not (root / ".git").exists():
        _git(root, "init", "-q")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "--no-verify", "--allow-empty", "-m", "x")
    return _git(root, "rev-parse", "HEAD")


FUNCTION_RE = re.compile(r"(?:export |pub |async )*(?:def|function|fn|func) (\w+)")


def _functions(files: dict[str, str]):
    """(file, name, row) of each function at the margin of `files`."""
    for file, text in files.items():
        for row, line in enumerate(text.split("\n")):
            if found := FUNCTION_RE.match(line):
                yield file, found[1], row


def _map(files: dict[str, str], **held) -> list[dict]:
    """The provenance map's entry of each function of `files`, as the recipe runner reads it; `held` gives the
    parameters of the ones someone wrote otherwise."""
    entries = []
    for file, name, row in _functions(files):
        language, rows = runner._file_language(file), files[file].split("\n")
        signature = runner._joined_declaration(rows, row, language)[0]
        params, return_type = runner.signature_parts(signature, language, name)
        entries.append({"export_name": name, "export_type": "function", "source_file": file, "source_line": row + 1,
                        "params": held.get(name, differ._typed_params(params, language)), "return_type": return_type,
                        "confidence": "T1", "extraction_method": "ast-grep",
                        **({"async": True} if runner.signature_async(signature, language, name) else {})})
    return entries


def _exports(files: dict[str, str]) -> list[dict]:
    """What the recipe runner writes of each function of `files`."""
    out = []
    for file, name, row in _functions(files):
        language, rows = runner._file_language(file), files[file].split("\n")
        signature = runner._declaration_signature(rows, row, language)
        out.append({"export_name": name, "source_file": file, "source_line": row + 1, "signature_line": rows[row],
                    "signature": signature, "export_type": "function", "confidence": "T1",
                    "extraction_method": "ast-grep", "ast_node_type": "function_definition",
                    **({"async": True} if runner.signature_async(signature, language, name) else {})})
    return out


def _audit(tmp_path: Path, then, now, entries=None, clone=CLONE, commit=None, at_own=False, **header):
    """(snapshot, diff, graded findings) of an audit whose map was made of `then` and that reads `now`."""
    then, now = ({"api.py": side} if isinstance(side, str) else side for side in (then, now))
    root = tmp_path / clone
    sha = _commit(root, then)
    tree = root if at_own else tmp_path / "tree"
    if not at_own:
        _write(tree, now)
    provenance = {"source_repo": SOURCE_REPO, "source_commit": commit or sha, "signature_format": 2,
                  "entries": _map(then) if entries is None else entries, **header}
    snap = snapshot.build(tree, "Forge", "t", provenance, {"status": "ok", "exports": _exports(now)}, [], [],
                          recorded_root=root)
    return (snap, *_diffed(snap, provenance))


def _diffed(snap: dict, provenance: dict):
    form = provenance.get("signature_format")
    diff = differ.diff_inventories(
        provenance["entries"], snap["exports"], variants=differ.variants_from_data(snap),
        same=differ.same_from_data(snap), signature_format=form, at_commit=differ.at_commit_from_data(snap),
        declared=differ.declared_from_data(snap, {}, differ.legacy_signatures(form)))
    return diff, classifier.classify_all(classifier.project_diff(diff))


def _listed(diff: dict) -> list[tuple]:
    return [(row["name"], row["field"], row["why"]) for row in diff["signature_differs"]]


def _graded(result: dict) -> list[tuple]:
    return [(f["severity"], f["name"], f["category"]) for f in result["findings"]]


def test_a_changed_signature_is_graded_and_its_neighbour_listed(tmp_path):
    then = "def gone(a, b):\n    pass\n\ndef typed(a: int) -> int:\n    pass\n\ndef same(a):\n    pass\n"
    now = "def gone(a):\n    pass\n\ndef typed(a: str) -> int:\n    pass\n\ndef same(a):\n    pass\n"
    snap, diff, result = _audit(tmp_path, then, now)
    assert _graded(result) == [("CRITICAL", "gone", "parameter_count")] and result["drift_score"] == "CRITICAL"
    assert [(row["field"], row["proven"], row["baseline_value"], row["current_value"]) for row in diff["changed"]] == [
        ("params", "parameter_count", ["a", "b"], ["a"])]
    assert _listed(diff) == [("typed", "params", "nothing-proven")]
    assert diff["summary"]["signature_differs"] == 1 and diff["signature_unverified"] == []
    # only what differs is written
    assert [(row["name"]) for row in snap["declared_then"]] == ["gone", "typed"]
    assert [(row["name"]) for row in snap["declared_now"]] == ["gone", "typed"]


def test_a_source_with_nothing_changed_writes_nothing_and_is_clean(tmp_path):
    text = "def one(a: int = 1, *, b: str) -> int:\n    pass\n\nasync def two(a):\n    pass\n"
    snap, diff, result = _audit(tmp_path, text, "import os\n\n" + text)
    assert (snap["declared_then"], snap["declared_now"]) == ([], [])
    assert (diff["signature_differs"], diff["signature_unverified"]) == ([], [])
    assert {row["field"] for row in diff["changed"]} == {"line"} and result["drift_score"] == "MINOR"


def test_what_the_declarations_prove_is_the_category(tmp_path):
    """The two lists of parameters alone read as one gone."""
    _, _, result = _audit(tmp_path, "def f(a, b=1):\n    pass\n", "def f(a, **options):\n    pass\n")
    assert _graded(result) == [("HIGH", "f", "kwargs_parameter")]


@pytest.mark.parametrize("language, then, now, category", [
    ("api.py", "def f(a) -> int:\n    pass\n", "async def f(a) -> int:\n    pass\n", "signature"),
    ("api.ts", "export function f(a: string) {\n}\n", "export function f(a: string, b: number) {\n}\n",
     "required_parameter"),
    ("lib.rs", "pub fn f(a: u8) -> u8 {\n}\n", "pub fn f() -> u8 {\n}\n", "parameter_count"),
    ("main.go", "func F(a string) {\n}\n", "func F(a string, b int) {\n}\n", "required_parameter"),
])
def test_each_language_is_read_at_both_commits(tmp_path, language, then, now, category):
    _, diff, result = _audit(tmp_path, {language: then}, {language: now})
    assert [f["category"] for f in result["findings"]] == [category] and diff["signature_differs"] == []


@pytest.mark.parametrize("case", ["an-unknown-commit", "a-branch-of-that-name", "a-stack", "a-file-it-lacks"])
def test_without_the_older_source_every_difference_is_listed_with_one_reason(tmp_path, case):
    then, now = "def f(a, b):\n    pass\n\ndef g(a):\n    pass\n", "def f(a):\n    pass\n\ndef g(a):\n    pass\n"
    header = {"skill_type": "stack", "source_commit": None} if case == "a-stack" else {}
    entries = _map({"api.py": then})
    if case == "a-branch-of-that-name":
        root = tmp_path / CLONE
        _commit(root, {"api.py": then})
        _git(root, "branch", "deadbeef")
    files = {"other.py": then} if case == "a-file-it-lacks" else then
    _, diff, result = _audit(tmp_path, files, {"api.py": now}, entries=entries,
                             commit={"an-unknown-commit": "0" * 40, "a-branch-of-that-name": "deadbeef"}.get(case),
                             **header)
    assert _listed(diff) == [("f", "params", "commit-not-read")] and result["findings"] == []


def test_a_commit_written_short_is_read(tmp_path):
    root = tmp_path / CLONE
    sha = _commit(root, {"api.py": "def f(a, b):\n    pass\n"})
    _, _, result = _audit(tmp_path, "def f(a, b):\n    pass\n\n", "def f(a):\n    pass\n",
                          entries=_map({"api.py": "def f(a, b):\n    pass\n"}), commit=sha[:9].upper())
    assert _graded(result) == [("CRITICAL", "f", "parameter_count")]


def test_a_local_folders_commit_is_read_when_the_map_says_what_it_says(tmp_path):
    """Its map may hold an edit no commit shows, so an entry that says otherwise is listed."""
    then, now = "def f(a, b):\n    pass\n\ndef g(a, b):\n    pass\n", "def f(a):\n    pass\n\ndef g(a):\n    pass\n"
    _, diff, result = _audit(tmp_path, then, now, entries=_map({"api.py": then}, g=["a", "b", "c"]), clone="work/lib",
                             source_repo="local")
    assert _graded(result) == [("CRITICAL", "f", "parameter_count")]
    assert _listed(diff) == [("g", "params", "map-otherwise")]


def test_a_map_that_does_not_say_what_its_commit_declares_is_listed(tmp_path):
    text = "def f(a, b):\n    pass\n"
    _, diff, result = _audit(tmp_path, text, text, entries=_map({"api.py": text}, f=["a"]))
    assert _listed(diff) == [("f", "params", "map-otherwise")] and result["drift_score"] == "CLEAN"
    entries = _map({"api.py": text.replace("b)", "b) -> int")})
    entries[0]["return_type"] = "str"
    _, diff, _ = _audit(tmp_path / "type", text.replace("b)", "b) -> int"), text.replace("b)", "b) -> int"), entries)
    assert _listed(diff) == [("f", "return_type", "map-otherwise")]


def test_a_function_this_audit_cannot_read_counts_as_not_compared(tmp_path):
    """One whose body is on its own line, for which the runner gives no parameters, and one the map holds none for."""
    entry = {**_map({"api.py": "def f(a) -> int:\n    pass\n"})[0], "params": None}
    for case, then, now, entries in (
            ("body", "def f(a, b):\n    pass\n", "def f(a): return a\n", None),
            ("map", "def f(a) -> int:\n    pass\n", "def f(a) -> str:\n    pass\n", [entry])):
        _, diff, result = _audit(tmp_path / case, then, now, entries=entries)
        assert diff["summary"]["signature_unverified"] == 1, case
        assert (diff["signature_differs"], result["findings"]) == ([], []), case
    assert ("**Signatures not compared:** 1 matched exports have parameters or a return type this audit could not read "
            "as one function's, so a change there cannot be seen.") in render.render_structural(diff)


def test_a_second_name_in_the_map_needs_the_same_proof(tmp_path):
    """Two entries of one export that differ from it alike are one difference."""
    then = "def f(a: int, b):\n    pass\n"
    entry = _map({"api.py": then})[0]
    second = {**entry, "export_name": "f_def"}
    _, diff, result = _audit(tmp_path, then, then.replace("int", "str"), entries=[second, entry])
    assert _listed(diff) == [("f", "params", "nothing-proven")] and result["findings"] == []
    _, diff, result = _audit(tmp_path / "gone", then, then.replace(", b", ""), entries=[second])
    assert _graded(result) == [("CRITICAL", "f", "parameter_count")] and diff["signature_differs"] == []
    _, diff, _ = _audit(tmp_path / "lines", then, then.replace("int", "str"), entries=[{**second, "source_line": 9}, entry])
    assert _listed(diff) == [("f", "params", "nothing-proven")]


def test_the_sources_own_text_is_compared_whoever_read_the_export(tmp_path):
    then = "def f(a, b):\n    pass\n"
    snap, _, _ = _audit(tmp_path, then, "def f(a):\n    pass\n")
    snap["exports"][0]["signature"] = None  # as for an export read by eye
    _, result = _diffed(snap, {"signature_format": 2, "entries": _map({"api.py": then})})
    assert _graded(result) == [("CRITICAL", "f", "parameter_count")]


@pytest.mark.parametrize("other", ["a\nb.py", "a.js", "a.py"], ids=["two-lines", "a-folder", "missing"])
def test_a_file_git_gives_no_text_of_keeps_no_other_file_from_being_read(tmp_path, other):
    """Git takes one name a line, answers a folder with its own content, and one it lacks with a line alone."""
    then = {"a.js/index.js": "export function g(a) {\n}\n", "api.py": "def f(a, b):\n    pass\n"}
    entries = _map({"api.py": then["api.py"]})
    entries.append({**entries[0], "export_name": "g", "source_file": other})
    snap, _, result = _audit(tmp_path, then, {"api.py": "def f(a):\n    pass\n"}, entries=entries)
    assert ("CRITICAL", "f", "parameter_count") in _graded(result)
    assert {"name": "g", "file": other, "unread": "commit-not-read"} in snap["declared_then"]


def test_a_typescript_async_is_no_difference(tmp_path):
    """The return type tells a caller there."""
    then = "export async function f(a: number): Promise<number> {\n"
    _, diff, result = _audit(tmp_path, {"a.ts": then}, {"a.ts": then.replace("async ", "")})
    assert (diff["signature_differs"], diff["changed"], result["findings"]) == ([], [], [])


def test_a_function_declared_more_than_once_is_listed(tmp_path):
    then = "if NEW:\n    def f(a):\n        pass\nelse:\n    def f(b):\n        pass\n"
    entry = {"export_name": "f", "export_type": "function", "source_file": "api.py", "source_line": 2,
             "params": ["a"], "return_type": None, "confidence": "T1", "extraction_method": "ast-grep"}
    runner_row = {**_exports({"api.py": "def f(a, c):\n    pass\n"})[0], "source_line": 2}
    root = tmp_path / CLONE
    sha = _commit(root, {"api.py": then})
    _write(tmp_path / "tree", {"api.py": then.replace("f(a)", "f(a, c)")})
    provenance = {"source_repo": SOURCE_REPO, "source_commit": sha, "signature_format": 2, "entries": [entry]}
    snap = snapshot.build(tmp_path / "tree", "Forge", "t", provenance, {"status": "ok", "exports": [runner_row]}, [],
                          [], recorded_root=root)
    diff, result = _diffed(snap, provenance)
    assert _listed(diff) == [("f", "params", "no-one-declaration")] and result["findings"] == []


def test_at_the_maps_own_commit_a_difference_is_the_maps_and_counts_once(tmp_path):
    """Nothing can have changed there: read_differently[] holds the entry, which the report and the warning count."""
    text = "def f(a, b) -> int:\n    pass\n\ndef g(a):\n    pass\n"
    entries = _map({"api.py": text}, f=["a"])
    entries[0]["return_type"] = "str"
    snap, diff, result = _audit(tmp_path, text, text, entries=entries, at_own=True)
    assert snap["files_at_map_commit"] == ["api.py"]
    assert [(r["read_as"], r["name"], r["field"]) for r in diff["read_differently"]] == [
        ("changed", "f", "params"), ("changed", "f", "return_type")]
    assert all("why" not in row for row in diff["read_differently"])
    assert diff["summary"]["read_differently"] == 1 and diff["signature_differs"] == [] and diff["changed"] == []
    assert result["drift_score"] == "CLEAN"
    note = render.render_structural(diff)
    assert "other parameters, another return type" in note and "Signatures that differ" not in note


@pytest.mark.parametrize("before, after, why, said", [
    ("@tool\n", "@tool\n", "decorated", "decorated: what a caller passes may differ"),
    ("@tool\n", "\n", "decorated", "decorated: what a caller passes may differ"),
    ("\n", "@tool\n", "decorated", "decorated: what a caller passes may differ"),
    ("\n", "print 'python 2'\n", "not-parsed", "Python's parser reads no function there, so it may be decorated"),
    ("print 'python 2'\n", "@tool\n", "decorated", "decorated: what a caller passes may differ"),
    ("", "", None, None)], ids=["both", "goes", "comes", "not-parsed", "either", "neither"])
def test_a_decorated_function_is_listed_with_its_reason(tmp_path, before, after, why, said):
    _, diff, result = _audit(tmp_path, before + "def f(a, b):\n    pass\n", after + "def f(a):\n    pass\n")
    if why is None:
        assert _graded(result) == [("CRITICAL", "f", "parameter_count")] and diff["signature_differs"] == []
        return
    assert _listed(diff) == [("f", "params", why)] and result["findings"] == [] and result["drift_score"] == "CLEAN"
    assert f"`(a)` in the source ({said})" in render.render_structural(diff)


def test_a_moved_function_is_compared_with_the_declaration_it_had(tmp_path):
    then = {"a.py": "def f(x, y):\n    pass\n", "b.py": "def g(x):\n    pass\n"}
    now = {"a.py": "\n", "b.py": "def g(x):\n    pass\n\n\ndef f(x):\n    pass\n"}
    _, diff, result = _audit(tmp_path, then, now)
    assert sorted(_graded(result)) == [("CRITICAL", "f", "parameter_count"), ("MEDIUM", "f", "export")]
    assert [row["current_file"] for row in diff["moved"]] == ["b.py"]


@pytest.mark.parametrize("text, doubt", [("def f(x):\n    pass\n", {}),
                                         ("@tool\ndef f(x):\n    pass\n", {"doubt": "decorated"})])
def test_relocate_reads_the_declaration_of_an_export_it_adds(tmp_path, text, doubt):
    """By the command step 3 runs. `g`, whose older declaration nothing could read, has nothing to be compared with."""
    root = tmp_path / CLONE
    then = "def f(x, y):\n    pass\n"
    sha = _commit(root, {"a.py": then + "def g(x): return x\n"})
    tree = tmp_path / "tree"
    _write(tree, {"a.py": "\n", "c.py": text + "def g(x):\n    pass\n"})
    found = {"status": "ok", "exports": _exports({"c.py": text + "def g(x):\n    pass\n"})}
    provenance = {"source_repo": SOURCE_REPO, "source_commit": sha, "signature_format": 2,
                  "entries": _map({"a.py": then + "def g(x):\n    pass\n"})}
    snap = snapshot.build(tree, "Forge", "t", provenance, {"status": "ok", "exports": []}, [], [], recorded_root=root)
    diff, _ = _diffed(snap, provenance)
    assert [row["name"] for row in diff["removed"]] == ["f", "g"] and snap["declared_now"] == []
    at = {name: tmp_path / f"{name}.json" for name in ("snap", "diff", "found")}
    for name, data in (("snap", snap), ("diff", diff), ("found", found)):
        at[name].write_text(json.dumps(data), encoding="utf-8")
    done = subprocess.run([sys.executable, str(SCRIPTS / "skf-extraction-snapshot.py"), "relocate", str(at["snap"]),
                           "--diff", str(at["diff"]), "--extraction", str(at["found"]), "--source-root", str(tree)],
                          capture_output=True, text=True, encoding="utf-8", timeout=120, check=False)
    assert done.returncode == 0, done.stdout + done.stderr
    snap = json.loads(at["snap"].read_text(encoding="utf-8"))
    assert snap["declared_now"] == [{"name": "f", "file": "c.py", "params": ["x"], "return_type": None, "async": False,
                                     **doubt}]
    _, result = _diffed(snap, provenance)
    assert (("CRITICAL", "f", "parameter_count") in _graded(result)) == (not doubt)


def test_git_reads_every_older_file_in_one_process(tmp_path, monkeypatch):
    """One for each folder that may hold the commit: the source read, then the recorded clone."""
    then = {f"m{i}.py": f"def f{i}(a, b):\n    pass\n" for i in range(12)}
    asked = []
    run = snapshot._Pinned._run
    monkeypatch.setattr(snapshot._Pinned, "_run", staticmethod(
        lambda root, *args, **given: asked.append((root.name, *args[:2])) or run(root, *args, **given)))
    _, _, result = _audit(tmp_path, then, {name: text.replace(", b", "") for name, text in then.items()})
    assert len(result["findings"]) == 12
    assert [call for call in asked if "cat-file" in call] == [(root, "cat-file", "--batch") for root in ("tree", "lib")]


def test_a_file_with_windows_line_ends_and_a_byte_order_mark_reads_the_same(tmp_path):
    """Git gives the older source as it is, byte order mark included."""
    text = "def f(\n    a,\n    b=1,\n):\n    pass\n"
    older, entries = {"api.py": "\ufeff" + text.replace("\n", "\r\n")}, _map({"api.py": text})
    snap, diff, _ = _audit(tmp_path, older, text, entries=entries)
    assert (snap["declared_then"], diff["signature_differs"], diff["changed"]) == ([], [], [])
    _, _, result = _audit(tmp_path / "other", older, text.replace("    b=1,\n", ""), entries=entries)
    assert _graded(result) == [("CRITICAL", "f", "parameter_count")]


def test_spacing_and_a_return_type_someone_inferred_are_no_difference(tmp_path):
    """The map may hold a return type neither declaration states; one the source stated and dropped is listed."""
    then = "def f(a: 'int|str'):\n    pass\n\ndef g(a: dict[str,int]) -> int:\n    pass\n"
    entries = _map({"api.py": then})
    entries[0]["return_type"] = "str"
    entries[1]["params"] = ["a: dict[str, int]"]
    _, diff, result = _audit(tmp_path, then, then, entries=entries)
    assert (diff["signature_differs"], diff["signature_unverified"], result["findings"]) == ([], [], [])
    _, diff, result = _audit(tmp_path / "other", then, then.replace(" -> int", ""), entries=entries)
    assert _listed(diff) == [("g", "return_type", "nothing-proven")] and result["findings"] == []
    entries[1]["return_type"] = None  # nor is one the map does not hold and both declarations state
    _, diff, _ = _audit(tmp_path / "unheld", then, then.replace("dict[str,int]", "dict[str,str]"), entries=entries)
    assert _listed(diff) == [("g", "params", "nothing-proven")]
    _, diff, _ = _audit(tmp_path / "more", then, then.replace("'int|str'", "'int|str', b=1"), entries=entries)
    assert [(row["field"], row["proven"]) for row in diff["changed"]] == [("params", "optional_parameter")]
    _, _, result = _audit(tmp_path / "text", "def f(a='x  y'):\n    pass\n", "def f(a='x y'):\n    pass\n")
    assert _graded(result) == [("HIGH", "f", "default_value")]  # spacing inside a text is its value


def test_an_older_map_is_compared_in_its_own_shape(tmp_path):
    """A map with no signature_format lacks the `*` marker and may lack `async`: neither is a difference."""
    text = "async def f(a, *, b=1) -> int:\n    pass\n"
    entries = _map({"api.py": text}, f=["a", "b = 1"])
    entries[0].pop("async")
    snap, diff, result = _audit(tmp_path, text, text, entries=entries, signature_format=None)
    assert (diff["signature_differs"], diff["changed"], result["drift_score"]) == ([], [], "CLEAN")
    assert (snap["declared_then"], snap["declared_now"]) == ([], [])  # the snapshot holds only what differs


def test_a_helper_that_cannot_load_leaves_signatures_uncompared(tmp_path, monkeypatch):
    def gone():
        raise snapshot.SnapshotError("cannot load")

    monkeypatch.setattr(snapshot, "_differ", gone)
    snap, diff, result = _audit(tmp_path, "def f(a, b):\n    pass\n", "def f(a):\n    pass\n")
    assert "declared_then" not in snap and "signature_differs" not in diff and result["findings"] == []
    assert diff["summary"]["signature_unverified"] == 1


def test_an_inventory_with_no_declarations_is_compared_as_before():
    """Update Skill's own diff: params against params, no `proven`, no new list, and now `async`."""
    base = {"export_name": "f", "source_file": "a.py", "export_type": "function", "params": ["a"], "return_type": None,
            "confidence": "T1", "extraction_method": "ast-grep"}
    diff = differ.diff_inventories([base], [{**base, "params": ["a", "b"], "async": True}], signature_format=2)
    assert "signature_differs" not in diff and "signature_differs" not in diff["summary"]
    assert [(row["field"], "proven" in row) for row in diff["changed"]] == [("params", False), ("async", False)]
    for file, form in (("a.ts", 2), ("a.py", None)):  # a return type tells it there; such a map may lack the mark
        held = {**base, "source_file": file}
        assert differ.diff_inventories([held], [{**held, "async": True}], signature_format=form)["changed"] == []
    held = {**base, "extraction_method": "manual"}  # nor does an entry someone wrote say that it is not async
    assert differ.diff_inventories([held], [{**base, "async": True}], signature_format=2)["changed"] == []


def test_async_is_compared_and_shown_in_no_other_list():
    """Who reads the added and the removed exports, or the map's to fix, finds the fields they always had."""
    entry = {"export_name": "f", "source_file": "a.py", "export_type": "function", "params": ["a"], "async": True}
    diff = differ.diff_inventories([entry], [{**entry, "export_name": "g"}], signature_format=2)
    unnamed = {key: value for key, value in entry.items() if key != "source_file"}
    to_fix = differ.diff_inventories([entry, {**unnamed, "export_name": "h"}], [entry], signature_format=2,
                                     unsourced=({"h": True}, {}, {}))
    rows = [*diff["added"], *diff["removed"], *to_fix["no_source_file"]]
    assert [row["name"] for row in rows] == ["g", "f", "h"] and all("async" not in row for row in rows)


# --------------------------------------------------------------------------
# the report, and `maintain`
# --------------------------------------------------------------------------


def test_the_note_lists_the_differences_and_says_a_missing_commit_once(tmp_path):
    then = "".join(f"def f{i:02}(a: int):\n    pass\n\n" for i in range(12))
    _, diff, _ = _audit(tmp_path, then, then.replace("int", "str"))
    out = render.render_structural(diff)
    note = next(line for line in out.split("\n") if line.startswith("**Signatures that differ, not graded:**"))
    assert "12 exports have another signature than the provenance map records" in note
    assert ("`f00` (`api.py:1`): parameters `(a: int)` in the map, `(a: str)` in the source (a caller may not notice)"
            in note)
    assert note.count("in the source (") == 10 and note.endswith("; and 2 more.")
    assert "| **Total Drift Items** | 0 |" in out and "could not be read" not in note
    then, now = "async def f(a: int):\n    pass\n", "def f(a: str):\n    pass\n"
    _, diff, _ = _audit(tmp_path / "async", then, now)
    assert len(diff["signature_differs"]) == 2 and diff["summary"]["signature_differs"] == 1  # two parts, one export
    assert "async in the map, not async in the source (a caller may not notice)" in render.render_structural(diff)
    then = "".join(f"def f{i:02}(a: int):\n    pass\n\n" for i in range(12))
    _, diff, _ = _audit(tmp_path / "other", then, then.replace("int", "str"), commit="0" * 40)
    note = render.render_structural(diff)
    assert note.count("the source at the map's commit could not be read") == 1 and "a caller may not notice" not in note


NEW = "".join(f"\n\ndef new{i}():\n    pass\n" for i in range(4))


@pytest.mark.parametrize("then, stamp, now, severity, decision", [
    ("def f(a, b):\n    pass\n", {"signature_format": 2}, "def f(a):\n    pass\n", "CRITICAL", "halt"),
    ("def f(a, b):\n    pass\n", {"signature_format": 2}, "def f(a, b, c=1):\n    pass\n", "SIGNIFICANT", "continue"),
    ("def f(a, *, b):\n    pass\n", {}, "def f(a):\n    pass\n", "CRITICAL", "halt"),
], ids=["a-parameter-gone", "an-optional-one-added", "an-older-map-without-the-star"])
def test_maintain_stops_at_an_audit_that_grades_a_lost_parameter(tmp_path, then, stamp, now, severity, decision):
    """The whole path by the commands step 2, 3 and 5 run. Four new exports alone are SIGNIFICANT, and `maintain` goes
    on to update the skill by itself; a parameter that is gone stops it at the audit."""
    now += NEW
    root = tmp_path / CLONE
    sha = _commit(root, {"api.py": then})
    _write(tmp_path / "tree", {"api.py": now})
    files = {"map": {"source_repo": SOURCE_REPO, "source_commit": sha, **stamp, "source_root": str(root),
                     "entries": _map({"api.py": then}, f=["a", "b"])},
             "extraction": {"status": "ok", "exports": _exports({"api.py": now})}}
    for name, data in files.items():
        (tmp_path / f"{name}.json").write_text(json.dumps(data), encoding="utf-8")

    def run(script: Path, *args) -> str:
        done = subprocess.run([sys.executable, str(script), *map(str, args)], capture_output=True, text=True,
                              encoding="utf-8", timeout=120, check=False)
        assert done.returncode in (0, 1, 3), done.stdout + done.stderr
        return done.stdout

    at = {name: tmp_path / f"{name}.json" for name in ("map", "extraction", "snap", "diff", "findings", "severity")}
    run(SCRIPTS / "skf-extraction-snapshot.py", "build", "--source-root", tmp_path / "tree", "--source-path", root,
        "--tier", "Forge", "--date", "t", "--provenance-map", at["map"], "--extraction", at["extraction"],
        "-o", at["snap"])
    run(SCRIPTS / "skf-structural-diff.py", at["map"], at["snap"], "-o", at["diff"])
    run(SCRIPTS / "skf-severity-classify.py", "--from-diff", at["diff"], "-o", at["findings"])
    run(SCRIPTS / "skf-severity-classify.py", at["findings"], "-o", at["severity"])
    score = json.loads(at["severity"].read_text(encoding="utf-8"))["drift_score"]
    assert score == severity
    gate = _module("declared_gate", REPO / "skills" / "skf-forger" / "scripts" / "pipeline-gate.py")
    envelope = {"status": "success", "skill_name": "demo", "drift_score": score, "report_path": "/f/drift-report.md",
                "next_workflow": "update-skill", "exit_code": 0, "halt_reason": None}
    assert gate.gate("AS", f"{gate.ENVELOPES['AS']}: {json.dumps(envelope)}", next_code="US")["decision"] == decision
