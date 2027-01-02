#!/usr/bin/env python3
"""Tests for skf-verify-provenance-completeness.py.

Covers:
  - extract_export_names: string items, dict items, non-string skips
  - extract_reexport_map / canon: top-level + per-entry, idempotence
  - check_citation: valid, file-missing, line-out-of-bounds, line-invalid,
    null-tolerated
  - resolve_source_root: override wins, provenance fallback, None when absent
  - verify end-to-end:
      * single-skill fixture — missing==[C], orphaned==[D], stale B is
        line-out-of-bounds, null-citation E tolerated, summary counts
      * stack-skill fixture — reexport_map canonicalization collapses an
        internal-named entry, plus a file-missing stale reason
      * skipped stale check when no source root resolves
  - definition lines (#530 AC 2): a line one early (blank above an
    `async def`) and a line inside a three-line decorator get
    `line-not-definition` with the def line; exact lines, import aliases,
    parenthesized imports, assignments and dotted names pass; TS/JS
    declarations and `export { ... }` lists; `module` / `package` entries
    and other languages are skipped and counted; the older reasons win
  - shapes added in review pass 1: TS class members for dotted names (calls
    excluded), CommonJS exports, `namespace`, `export import`, `export * as`,
    `export default NAME`, Python try-block, annotation-only, target-list,
    chained and PEP 695 assignments, backslash imports, BOM and CRLF files,
    the column-0 rule for local shadows, docstring / keyword-argument lines
    that never match, and a barrel-internal name
  - citation prefixes with `--skill-dir` (#530 AC 3): `prefix-mismatch`,
    `ast-without-ast-grep`, ranges, ignored line-less citations, ordering,
    `ast_bridge` / `source_reading`, a non-string method,
    `skill_citations_matched`
  - CLI smoke: exit 0 clean, exit 1 findings, exit 2 on bad input (including
    a `--skill-dir` with no SKILL.md) and on an `-o` file that cannot be
    written, for each subcommand
  - node kinds with `--check-node-kinds` (#530 BH4), ast-grep mocked: one
    test per I/O matrix row (invalid kind, valid kinds, `ERROR`, entries
    not checked, flag absent, no ast-grep, one call per (language, kind)),
    `ERROR` and kinds not shaped like a kind judged without ast-grep, no
    lookup when nothing is left to ask, the call shape (`--config` naming
    the temporary folder's minimal sgconfig.yml), the calibration kind, the
    first timeout ending the calls, a temporary-folder error, failures
    listed in `node_kinds_unchecked[]`, entry index and line on each item,
    the extension map, the CWD-shim guard and its pinned copy; with the
    ast-grep version package.json pins on PATH, its verdicts on real and
    invented kinds in every mapped language and a CLI run under a broken
    ancestor sgconfig.yml
  - definition shapes the recipes cite (#560): later declarators, on one
    line and over several as Prettier writes them (after a comma, inside a
    bracket, after `=`, before a line starting `?`, `:` or `.`, after a
    split keyword and a multi-line arrow), quoted export names, a name on
    the line after its keyword (and the Python `def \\` form), decorators;
    the negatives (a name in a string, a comment, a regular expression, a
    generic's type parameters or JSX on a declarator line, a destructuring
    default, a decorator argument, a line after the statement ended) and
    the column-0 rule for a split name and a later declarator
  - destructured bindings (#785, #806): the names a `const` / `let` /
    `var` pattern binds, on one line or over several (each on its own
    line), with a type annotation after it (whose keys bind nothing), every
    binding shape (shorthand, `key: target`, default, rest, holes, nested,
    number and string keys) and what binds nothing (a renamed or computed
    key, a default value, a string, a comment), an import value under
    classify-stale's lookup (its `=` on a later line, `=>` in the
    annotation) while verify and definition-lines keep it, the column-0
    rule at the statement's column, an unclosed pattern, a pattern nested
    past the recursion limit, a pattern as a later declarator or after a
    split keyword, the binder's offsets and a copy of it run alone (no
    module state); classify-stale over storybook's
    `testing-library.ts` shape finding every name defined, and fix moving
    an entry at the `export const {` line to its name's line
  - @overload groups (#782): every stub and the implementation verify
    (`@overload`, `@typing.overload`, `@typing_extensions.overload`, a
    method's `@overload @staticmethod` stubs, async stubs, a decorator
    over several lines), a miss gives the first stub in verify and
    definition-lines, for a group of stubs alone (a `.pyi`, a Protocol)
    and through `@t.overload` too, verify then `fix --dry-run` plans that
    move, and `def` lines that are no group (both branches of an `if`, a
    stub between other lines, a blank line under the decorator, two
    indentations, two classes in a `.py` or a `.pyi`) keep every line,
    `several-definition-lines` in fix
  - reference apps (#549): no missing / orphaned set-diff and
    `summary.set_diff: not-applicable`; `entry_index` on each stale item
  - definition-lines: each `line_check`, `line_is_definition`, the dropped
    indented line, the default source root
  - classify-stale (test-skill's fabricated-signature test): every entry
    file-missing, one entry defining the name, no entry, a checked file
    without the name, an unchecked export type, a file-less entry alone
    and in either place beside a missing file, the first cited entry's
    citation, a repeated name, a bare name list, and exit 2 on bad input
  - classify-stale's `defined_at` (#678): column-0 declarations that count
    (Python and TS/JS, an `as` alias that renames included) and the
    imports, re-exports, same-name aliases, import-valued bindings
    (`require(...)`, `(await) import(...)`, on the line or the next),
    locals, comments and untokenizable files that do not; a cited file
    first, else exactly one declaring file of the walk (a homonym gives
    null); the walk root, the entries' shared folder widened to its
    package root (`__init__.py` chain, nearest `package.json`), leaving
    out an entry outside every package, else the source root; the skipped
    places (installed and built output, test configuration, `*.min.js`),
    judged below the walk root, and `lib/` walked; the rule families the
    map cites; no lookup for a fabricated or dotted name; a cited path
    outside the root and a symlink anywhere on a path never read; a
    lookup error gives null with exit 0; one pass, each file read once
    and no walk after cited hits; the lookup rules opt-in, the default
    `require` declarator kept; and the skip sets pinned to their sources;
    a module or package named after the name declaring it (at line 1 when
    no line of it does), and `declared_in` listing every walked
    declaration of a name the walk looked for, a stub beside its
    implementation counted once; no package root at the source root
    (a stray `__init__.py`), a walk that never leaves the source root,
    and an untokenizable file that holds the name making it ambiguous
  - classify-stale's walk and module rule (#698): `e2e` and
    `__fixtures__` skipped anywhere; `example`, `demo(s)`, `sample(s)`,
    `scripts`, `playground`, `bench`, `benchmark` and `migrations` skipped
    as the first folder below the walk root (a TS/JS package at the source
    root, a Python package) and below each package root it passes through
    (a monorepo's workspace packages, two top-level Python packages),
    walked deeper down (cognee's live `modules/migrations/`) and when it
    holds a cited file, and a file the map cites in one still read; with
    `--inventory`, a name it gives a function, hook, class, interface, enum
    or type kind (any of several, a method kind not read) taking no line 1
    from a module so named, in a cited file or in the walk, its text
    holding the name or not, while any other kind, no inventory entry, no
    flag, a `module` or `package` entry of the name's own or a TS/JS file
    that is itself the export (`export default`, `module.exports =`)
    keeps it, the homonym that then settles, validate-inventory.py's whole
    result read, the kinds pinned to its enum, and exit 2 on an inventory
    that is missing or holds no `exports` list
  - classify-stale's alias (#886): a name no cited file defines that an
    export-list item (on one line, in a multi-line list, or in a local
    list after its import) or a Python `from X import L as NAME` item (on
    one line, in parentheses or after a backslash) renames from a name the
    cited file declares is `aliased`, not fabricated, at the alias, beside
    a homonym too, and a cited module with no default export does not
    settle it first; a homonym (with `as NAME` in a comment or a string
    too), a list item whose comment or string alone holds the rename, a TS
    type assertion, an alias of a name the cited file lacks or of the
    cited module itself, a missing cited file and a lookup error keep it
    fabricated with both null, and an error in its own lookup clears no
    settled name
  - classify-stale's rename forms (#910): `default as NAME` (over
    `export { X as default }`, `exports.default =`, a column-0
    `export default`, the React barrel), `const`, `let` or `type NAME = L`
    and Python `NAME = L`, an import that renames then a plain re-export
    (a default import too), a quoted side, a comment that opens the line,
    a Python import one level in a column-0 `try`/`except` or `if`/`else`
    block (in parentheses too, the first that passes), a file that declares
    the name before it renames to it (listed at the first line, aliased at
    the rename), a cited module that is itself the export, a cited file in
    `dist`, `build`, `vendor`, `_vendor`, `tests` or `testing`, and a
    module the resolver cannot read (a package name, a missing path, a
    barrel that re-exports `L`) are `aliased` at the rename; a rename whose
    `from` (`./other`, `./other.js`, Python `.other`) or binding import
    resolves to another file declaring `L`, `default as NAME` from an
    uncited module, `NAME = L` with an `L` no cited file declares, a call,
    a value that goes on over the next line, and a Python import in a
    `def`, a `class` or two levels deep stay fabricated with both null; an
    error reading a file a rename resolves to keeps it fabricated and
    clears no settled name
  - classify-stale's `renames` (#911): an `aliased` item names the `L` its
    rename renames (`API_Entry`, `_Impl`, `default` for a default export,
    a quoted side unquoted), and no other item has the key
  - classify-stale's cited files and docs folders (#924): a file the map
    cites read in any folder the walk skips (tests, dist, build, vendor,
    node_modules, a hidden one) while an uncited name in or beside it stays
    unfound; a cited test file, test configuration file or `*.min.js` still
    not read; `docs`, `examples` and `benchmarks` skipped only as the first
    folder below the walk root or a package root, walked deeper down
    (Storybook's `code/addons/docs/`) and when one holds a cited file
  - classify-stale's `--brief` (#1007): a file a `scope.exclude` glob
    matches, or no `scope.include` glob covers, declares a name that is not
    fabricated only when no walked file in scope does (a docs app's copy of
    a provider file declares nothing beside it, nor makes it unsure, while
    a name declared only out of scope keeps its declarations), the globs
    normalized and an SKF 1.x closing `---` read; a file the name's entry
    cites still settles it and an alias in a scoped-out file still clears
    its name; a brief that is missing, not YAML, not a mapping, two
    documents or not UTF-8 exits 2
  - declared_line (#682): the defined_at rule for one file, read below the
    source root or from lines given (a dunder, a renaming alias, a module
    or package named after the name, that module rule optional), None for
    an import, a local, a dotted name, another language, a missing file,
    a path outside the root, a symlink on the path or a skipped file, one
    read per file over one SourceCache, and the lookup's own answer
  - baseline_gaps (#687): the map entries an extraction left out that their
    file still declares (a dunder, a renaming alias, a module or package),
    a real deletion left out, and the held, re-exported, listed, dotted,
    unchecked-file and other-language entries
  - kind-at: recipes from markdown fences and each YAML file shape, the
    language forms, and with the pinned ast-grep: every language the
    recipes cover, the name filter, ambiguous, incomplete and skipped
    answers, the Prettier layout's line; mocked: no ast-grep, the rule
    passed in a file, the first timeout ending the calls, a backslash
    `--file`
  - fix (#584): a byte-for-byte fixture with the LIMIT/DEFAULT one-pass
    move, ranges, a normalized path, a shared line and a [MANUAL] block
    that must not change (manual-verify ok), a second verify and fix;
    dry run, --no-line-moves, findings left for a person, entry lookup,
    CRLF / BOM / non-UTF-8 bytes, writes through skf-atomic-write.py,
    input errors, a failed re-check or `-o` after the writes (exit 2,
    naming the files written), and the [MANUAL] markers pinned to
    skf-hash-content.py (ASCII whitespace included)
"""

from __future__ import annotations

import ast
import builtins
import copy
import importlib.util
import json
import os
import re
import subprocess
import sys
import types
import warnings
from pathlib import Path
from types import SimpleNamespace
from typing import NamedTuple

import pytest


REPO_ROOT = Path(__file__).parents[2]
SCRIPT_PATH = (
    REPO_ROOT
    / "skills"
    / "bmod-skf"
    / "scripts"
    / "skf-verify-provenance-completeness.py"
)

spec = importlib.util.spec_from_file_location(
    "skf_verify_provenance_completeness", SCRIPT_PATH
)
mod = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(mod)


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------


def _write_json(path: Path, payload: object) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def _write_source(
    root: Path, rel: str, lines: int, defs: dict[int, str] | None = None
) -> Path:
    """Write `lines` filler lines; `defs` puts real source text at given lines."""
    defs = defs or {}
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(
        "\n".join(defs.get(i, f"// line {i}") for i in range(1, lines + 1)),
        encoding="utf-8",
    )
    return p


def _write_text(root: Path, rel: str, text: str) -> Path:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    return p


# --------------------------------------------------------------------------
# extract_export_names
# --------------------------------------------------------------------------


class TestExtractExportNames:
    def test_string_list(self) -> None:
        assert mod.extract_export_names({"exports": ["A", "B"]}) == ["A", "B"]

    def test_dict_items(self) -> None:
        meta = {"exports": [{"name": "A"}, {"export_name": "B"}]}
        assert mod.extract_export_names(meta) == ["A", "B"]

    def test_skips_empty_and_non_string(self) -> None:
        meta = {"exports": ["A", "", 42, None, {"name": ""}, {"nope": "x"}]}
        assert mod.extract_export_names(meta) == ["A"]

    def test_missing_exports_key(self) -> None:
        assert mod.extract_export_names({}) == []

    def test_exports_not_list(self) -> None:
        assert mod.extract_export_names({"exports": "A"}) == []


# --------------------------------------------------------------------------
# extract_reexport_map / canon
# --------------------------------------------------------------------------


class TestReexportMap:
    def test_top_level(self) -> None:
        assert mod.extract_reexport_map({"reexport_map": {"_I": "Pub"}}) == {"_I": "Pub"}

    def test_per_entry_reexported_as(self) -> None:
        prov = {"entries": [{"export_name": "_I", "reexported_as": "Pub"}]}
        assert mod.extract_reexport_map(prov) == {"_I": "Pub"}

    def test_top_level_wins(self) -> None:
        prov = {
            "reexport_map": {"_I": "FromTop"},
            "entries": [{"export_name": "_I", "reexported_as": "FromEntry"}],
        }
        assert mod.extract_reexport_map(prov) == {"_I": "FromTop"}

    def test_canon_maps_internal_to_public(self) -> None:
        assert mod.canon("_I", {"_I": "Pub"}) == "Pub"

    def test_canon_idempotent_on_public(self) -> None:
        assert mod.canon("Pub", {"_I": "Pub"}) == "Pub"


# --------------------------------------------------------------------------
# check_citation
# --------------------------------------------------------------------------


class TestCheckCitation:
    def test_valid(self, tmp_path: Path) -> None:
        _write_source(tmp_path, "src/a.ts", 10)
        assert mod.check_citation("src/a.ts", 5, tmp_path) is None

    def test_line_out_of_bounds(self, tmp_path: Path) -> None:
        _write_source(tmp_path, "src/a.ts", 10)
        assert mod.check_citation("src/a.ts", 999, tmp_path) == mod.STALE_LINE_OOB

    def test_line_zero_out_of_bounds(self, tmp_path: Path) -> None:
        _write_source(tmp_path, "src/a.ts", 10)
        assert mod.check_citation("src/a.ts", 0, tmp_path) == mod.STALE_LINE_OOB

    def test_file_missing(self, tmp_path: Path) -> None:
        assert mod.check_citation("src/gone.ts", 1, tmp_path) == mod.STALE_FILE_MISSING

    def test_null_line_tolerated(self, tmp_path: Path) -> None:
        _write_source(tmp_path, "src/a.ts", 10)
        assert mod.check_citation("src/a.ts", None, tmp_path) is None

    def test_null_file_tolerated(self, tmp_path: Path) -> None:
        assert mod.check_citation(None, 5, tmp_path) is None

    def test_line_as_numeric_string(self, tmp_path: Path) -> None:
        _write_source(tmp_path, "src/a.ts", 10)
        assert mod.check_citation("src/a.ts", "5", tmp_path) is None
        assert mod.check_citation("src/a.ts", "999", tmp_path) == mod.STALE_LINE_OOB

    def test_line_invalid_string(self, tmp_path: Path) -> None:
        _write_source(tmp_path, "src/a.ts", 10)
        assert mod.check_citation("src/a.ts", "abc", tmp_path) == mod.STALE_LINE_INVALID

    def test_backslash_path_normalized(self, tmp_path: Path) -> None:
        _write_source(tmp_path, "src/win.ts", 4)
        assert mod.check_citation("src\\win.ts", 2, tmp_path) is None


# --------------------------------------------------------------------------
# resolve_source_root
# --------------------------------------------------------------------------


class TestResolveSourceRoot:
    def test_override_wins(self, tmp_path: Path) -> None:
        override = tmp_path / "override"
        override.mkdir()
        prov = {"source_root": str(tmp_path / "other")}
        assert mod.resolve_source_root(prov, str(override)) == override

    def test_provenance_fallback(self, tmp_path: Path) -> None:
        prov = {"source_root": str(tmp_path)}
        assert mod.resolve_source_root(prov, None) == tmp_path

    def test_none_when_absent(self) -> None:
        assert mod.resolve_source_root({}, None) is None

    def test_none_when_not_a_dir(self, tmp_path: Path) -> None:
        missing = tmp_path / "nope"
        assert mod.resolve_source_root({"source_root": str(missing)}, None) is None


# --------------------------------------------------------------------------
# verify — single-skill fixture (the core scenario)
# --------------------------------------------------------------------------


class TestVerifySingleSkill:
    def _fixture(self, tmp_path: Path) -> dict:
        src = tmp_path / "source"
        _write_source(
            src, "src/a.ts", 10,
            {3: "export const D = 1;", 5: "export function A() {}"},
        )
        metadata = {"exports": ["A", "B", "C", "E"]}
        prov = {
            "source_root": str(src),
            "entries": [
                {"export_name": "A", "source_file": "src/a.ts", "source_line": 5},
                {"export_name": "B", "source_file": "src/a.ts", "source_line": 999},
                {"export_name": "D", "source_file": "src/a.ts", "source_line": 3},
                {"export_name": "E", "source_file": "src/a.ts", "source_line": None},
            ],
        }
        return mod.verify(metadata, prov, src)

    def test_missing_is_c(self, tmp_path: Path) -> None:
        assert self._fixture(tmp_path)["missing"] == ["C"]

    def test_orphaned_is_d(self, tmp_path: Path) -> None:
        assert self._fixture(tmp_path)["orphaned"] == ["D"]

    def test_stale_b_line_out_of_bounds(self, tmp_path: Path) -> None:
        stale = self._fixture(tmp_path)["stale"]
        assert len(stale) == 1
        assert stale[0]["export_name"] == "B"
        assert stale[0]["reason"] == mod.STALE_LINE_OOB
        assert stale[0]["source_line"] == 999

    def test_null_citation_e_tolerated(self, tmp_path: Path) -> None:
        # E is neither missing (it has an entry) nor stale (null citation).
        result = self._fixture(tmp_path)
        assert "E" not in result["missing"]
        assert not any(s["export_name"] == "E" for s in result["stale"])

    def test_summary_counts(self, tmp_path: Path) -> None:
        summary = self._fixture(tmp_path)["summary"]
        assert summary["exports_checked"] == 4
        assert summary["entries_checked"] == 4
        assert summary["missing_count"] == 1
        assert summary["orphaned_count"] == 1
        assert summary["stale_count"] == 1
        # A, B, D have resolvable citations; E's null line is not counted.
        assert summary["citations_checked"] == 3
        assert summary["stale_check"] == "checked"

    def test_status_findings(self, tmp_path: Path) -> None:
        assert self._fixture(tmp_path)["status"] == "findings"


# --------------------------------------------------------------------------
# verify — stack skill: reexport canonicalization + file-missing
# --------------------------------------------------------------------------


class TestVerifyStackSkill:
    def _fixture(self, tmp_path: Path) -> dict:
        src = tmp_path / "multi"
        _write_source(src, "lib/foo.ts", 5, {2: "export class _FooImpl {}"})
        metadata = {"exports": ["Foo", "Bar"]}
        prov = {
            "source_root": str(src),
            "reexport_map": {"_FooImpl": "Foo"},
            "entries": [
                # internal name; canonicalizes to public "Foo"
                {"export_name": "_FooImpl", "source_file": "lib/foo.ts", "source_line": 2},
                # citation points at a file that does not exist → stale
                {"export_name": "Bar", "source_file": "lib/missing.ts", "source_line": 1},
            ],
        }
        return mod.verify(metadata, prov, src)

    def test_canonicalization_no_missing(self, tmp_path: Path) -> None:
        # _FooImpl canonicalizes to Foo, so Foo is not "missing".
        assert self._fixture(tmp_path)["missing"] == []

    def test_canonicalization_no_orphan(self, tmp_path: Path) -> None:
        # The internal-named entry is not an orphan after canonicalization.
        assert self._fixture(tmp_path)["orphaned"] == []

    def test_file_missing_stale(self, tmp_path: Path) -> None:
        stale = self._fixture(tmp_path)["stale"]
        assert len(stale) == 1
        assert stale[0]["export_name"] == "Bar"
        assert stale[0]["reason"] == mod.STALE_FILE_MISSING


# --------------------------------------------------------------------------
# verify — stale check skipped when no source root
# --------------------------------------------------------------------------


class TestVerifyNoSourceRoot:
    def test_stale_skipped(self) -> None:
        metadata = {"exports": ["A"]}
        prov = {
            "entries": [
                {"export_name": "A", "source_file": "src/a.ts", "source_line": 999},
            ]
        }
        result = mod.verify(metadata, prov, None)
        assert result["stale"] == []
        assert result["summary"]["stale_check"] == "skipped-no-source-root"
        assert result["summary"]["citations_checked"] == 0
        # completeness + orphan diffs still run
        assert result["missing"] == []
        assert result["orphaned"] == []
        assert result["status"] == "pass"


# --------------------------------------------------------------------------
# CLI integration
# --------------------------------------------------------------------------


def _run_cli(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SCRIPT_PATH), *args],
        capture_output=True,
        text=True,
        check=False,
    )


class TestCli:
    def test_clean_exit_0(self, tmp_path: Path) -> None:
        src = tmp_path / "src"
        _write_source(src, "a.ts", 10, {3: "export function A() {}"})
        meta = _write_json(tmp_path / "metadata.json", {"exports": ["A"]})
        prov = _write_json(
            tmp_path / "provenance-map.json",
            {
                "source_root": str(src),
                "entries": [
                    {"export_name": "A", "source_file": "a.ts", "source_line": 3}
                ],
            },
        )
        result = _run_cli(
            "verify", "--metadata", str(meta), "--provenance", str(prov)
        )
        assert result.returncode == 0, result.stderr
        payload = json.loads(result.stdout)
        assert payload["status"] == "pass"
        assert payload["summary"]["stale_check"] == "checked"

    def test_findings_exit_1(self, tmp_path: Path) -> None:
        meta = _write_json(tmp_path / "metadata.json", {"exports": ["A", "B"]})
        prov = _write_json(
            tmp_path / "provenance-map.json",
            {"entries": [{"export_name": "A"}]},
        )
        result = _run_cli(
            "verify", "--metadata", str(meta), "--provenance", str(prov)
        )
        assert result.returncode == 1, result.stderr
        payload = json.loads(result.stdout)
        assert payload["status"] == "findings"
        assert payload["missing"] == ["B"]

    def test_output_flag_writes_file(self, tmp_path: Path) -> None:
        meta = _write_json(tmp_path / "metadata.json", {"exports": ["A"]})
        prov = _write_json(
            tmp_path / "provenance-map.json",
            {"entries": [{"export_name": "A"}]},
        )
        out = tmp_path / "out.json"
        result = _run_cli(
            "verify",
            "--metadata",
            str(meta),
            "--provenance",
            str(prov),
            "-o",
            str(out),
        )
        assert result.returncode == 0, result.stderr
        payload = json.loads(out.read_text(encoding="utf-8"))
        assert payload["status"] == "pass"

    def test_source_root_override(self, tmp_path: Path) -> None:
        src = tmp_path / "actual-src"
        _write_source(src, "a.ts", 4)
        meta = _write_json(tmp_path / "metadata.json", {"exports": ["A"]})
        prov = _write_json(
            tmp_path / "provenance-map.json",
            {
                "source_root": str(tmp_path / "nonexistent"),
                "entries": [
                    {"export_name": "A", "source_file": "a.ts", "source_line": 99}
                ],
            },
        )
        result = _run_cli(
            "verify",
            "--metadata",
            str(meta),
            "--provenance",
            str(prov),
            "--source-root",
            str(src),
        )
        assert result.returncode == 1, result.stderr
        payload = json.loads(result.stdout)
        assert payload["summary"]["stale_check"] == "checked"
        assert payload["stale"][0]["reason"] == mod.STALE_LINE_OOB

    def test_missing_metadata_exit_2(self, tmp_path: Path) -> None:
        prov = _write_json(tmp_path / "provenance-map.json", {"entries": []})
        result = _run_cli(
            "verify",
            "--metadata",
            str(tmp_path / "nope.json"),
            "--provenance",
            str(prov),
        )
        assert result.returncode == 2
        assert "not found" in result.stderr

    def test_malformed_provenance_exit_2(self, tmp_path: Path) -> None:
        meta = _write_json(tmp_path / "metadata.json", {"exports": []})
        bad = tmp_path / "provenance-map.json"
        bad.write_text("{nope", encoding="utf-8")
        result = _run_cli(
            "verify", "--metadata", str(meta), "--provenance", str(bad)
        )
        assert result.returncode == 2
        assert "malformed JSON" in result.stderr


# --------------------------------------------------------------------------
# Definition lines: Python (#530 AC 2)
# --------------------------------------------------------------------------

# A blank line above an `async def`, and a three-line decorator above a def.
PY_API = """\
from typing import Any
from pkg.impl import helper as run_helper

LIMIT: int = 10
DEFAULT = 3

async def search(query: str) -> list:
    return []

@deprecated(
    reason="use remove",
)
async def delete(item_id: int) -> None:
    return None


class Client:
    def update(self) -> None:
        pass
"""
# Line numbers in PY_API.
PY_SEARCH_DEF = 7
PY_DECORATOR = (10, 11, 12)
PY_DELETE_DEF = 13


def _py_verify(tmp_path: Path, entries: list[dict]) -> dict:
    src = tmp_path / "src"
    _write_text(src, "pkg/api.py", PY_API)
    metadata = {"exports": sorted({e["export_name"] for e in entries})}
    return mod.verify(metadata, {"entries": entries}, src)


def _stale_for(result: dict, name: str) -> list[dict]:
    return [s for s in result["stale"] if s["export_name"] == name]


class TestDefinitionLinesPython:
    def test_line_one_early_blank(self, tmp_path: Path) -> None:
        result = _py_verify(tmp_path, [
            {"export_name": "search", "source_file": "pkg/api.py",
             "source_line": PY_SEARCH_DEF - 1},
        ])
        (item,) = _stale_for(result, "search")
        assert item["reason"] == mod.STALE_LINE_NOT_DEFINITION
        assert item["definition_lines"] == [PY_SEARCH_DEF]
        assert item["source_line"] == PY_SEARCH_DEF - 1
        assert result["status"] == "findings"

    def test_line_inside_decorator(self, tmp_path: Path) -> None:
        for line in PY_DECORATOR:
            result = _py_verify(tmp_path, [
                {"export_name": "delete", "source_file": "pkg/api.py",
                 "source_line": line},
            ])
            (item,) = _stale_for(result, "delete")
            assert item["reason"] == mod.STALE_LINE_NOT_DEFINITION
            assert item["definition_lines"] == [PY_DELETE_DEF]

    def test_exact_lines_and_import_alias_pass(self, tmp_path: Path) -> None:
        result = _py_verify(tmp_path, [
            {"export_name": "search", "source_file": "pkg/api.py", "source_line": 7},
            {"export_name": "delete", "source_file": "pkg/api.py", "source_line": 13},
            {"export_name": "run_helper", "source_file": "pkg/api.py", "source_line": 2},
            {"export_name": "Any", "source_file": "pkg/api.py", "source_line": 1},
            {"export_name": "Client", "source_file": "pkg/api.py", "source_line": 17},
            {"export_name": "LIMIT", "source_file": "pkg/api.py", "source_line": 4},
            {"export_name": "DEFAULT", "source_file": "pkg/api.py", "source_line": 5},
        ])
        assert result["stale"] == []
        assert result["status"] == "pass"
        assert result["summary"]["line_check_skipped"] == 0

    def test_import_original_name_is_not_bound(self, tmp_path: Path) -> None:
        # `from pkg.impl import helper as run_helper` binds run_helper, not helper.
        result = _py_verify(tmp_path, [
            {"export_name": "helper", "source_file": "pkg/api.py", "source_line": 2},
        ])
        (item,) = _stale_for(result, "helper")
        assert item["definition_lines"] == []

    def test_dotted_name_uses_last_segment_indented(self, tmp_path: Path) -> None:
        result = _py_verify(tmp_path, [
            {"export_name": "Client.update", "source_file": "pkg/api.py",
             "source_line": 18},
        ])
        assert result["stale"] == []

    def test_dotted_name_line_off_by_one(self, tmp_path: Path) -> None:
        result = _py_verify(tmp_path, [
            {"export_name": "Client.update", "source_file": "pkg/api.py",
             "source_line": 19},
        ])
        (item,) = _stale_for(result, "Client.update")
        assert item["definition_lines"] == [18]

    def test_name_gone(self, tmp_path: Path) -> None:
        result = _py_verify(tmp_path, [
            {"export_name": "vanished", "source_file": "pkg/api.py", "source_line": 7},
        ])
        (item,) = _stale_for(result, "vanished")
        assert item["reason"] == mod.STALE_LINE_NOT_DEFINITION
        assert item["definition_lines"] == []

    def test_every_defining_line_listed(self, tmp_path: Path) -> None:
        src = tmp_path / "src"
        _write_text(src, "m.py", "def f():\n    pass\n\n\ndef f():\n    pass\n")
        result = mod.verify(
            {"exports": ["f"]},
            {"entries": [{"export_name": "f", "source_file": "m.py", "source_line": 2}]},
            src,
        )
        assert result["stale"][0]["definition_lines"] == [1, 5]

    def test_rules_unit(self, tmp_path: Path) -> None:
        src = tmp_path / "src"
        _write_text(src, "rules.py", "\n".join([
            "import os",                                  # 1  binds os
            "import numpy as np",                         # 2  binds np
            "import a.b.c",                               # 3  binds a
            "from x import (",                            # 4
            "    first,",                                 # 5  binds first
            "    second as renamed,  # trailing comment", # 6  binds renamed
            ")",                                          # 7
            "from y import (third, fourth)",              # 8  binds third, fourth
            "value = 1",                                  # 9  binds value (col 0)
            "    value = 2",                              # 10 indented: not for a plain name
            "if value == 1:",                             # 11 comparison, not assignment
            "typed: dict[str, int] = {}",                 # 12 binds typed
            "value += 3",                                 # 13 augmented, not a definition
            "class Thing:",                               # 14
            "    async def run(self):",                   # 15
            "        pass",                               # 16
            "def valueless():",                           # 17 other name
        ]) + "\n")

        def lines(name: str) -> list[int] | None:
            return mod.find_definition_lines("rules.py", name, src)

        assert lines("os") == [1]
        assert lines("np") == [2]
        assert lines("numpy") == []
        assert lines("a") == [3]
        assert lines("first") == [5]
        assert lines("renamed") == [6]
        assert lines("second") == []
        assert lines("third") == [8] and lines("fourth") == [8]
        assert lines("value") == [9]
        assert lines("Thing.value") == [9, 10]
        assert lines("typed") == [12]
        assert lines("Thing") == [14]
        assert lines("run") == [15]

    def test_pyi_extension(self, tmp_path: Path) -> None:
        src = tmp_path / "src"
        _write_text(src, "stub.pyi", "\ndef f() -> int: ...\n")
        assert mod.find_definition_lines("stub.pyi", "f", src) == [2]


# --------------------------------------------------------------------------
# Definition lines: TS/JS
# --------------------------------------------------------------------------


TS_API = """\
export async function fetchAll(): Promise<void> {}
export default class Store {}
export interface Options { a: number }
export type Id = string;
export const enum Mode { A }
export declare const VERSION: string;
export abstract class Base {}
let counter = 0;
var legacy = 1;
function* walk() {}
export function *gen() {}
enum Color { Red }
export { counter as count, legacy };
export {
  walk,
  gen as generate,
} from "./walk";
export type { Options as Opts } from "./opts";
const notCounter = 2;
"""


class TestDefinitionLinesTsJs:
    def _lines(self, tmp_path: Path, name: str, rel: str = "src/api.ts") -> list[int] | None:
        src = tmp_path / "src-root"
        _write_text(src, rel, TS_API)
        return mod.find_definition_lines(rel, name, src)

    def test_declarations(self, tmp_path: Path) -> None:
        expect = {
            "fetchAll": [1], "Store": [2], "Options": [3], "Id": [4],
            "Mode": [5], "VERSION": [6], "Base": [7], "walk": [10, 15],
            "gen": [11], "Color": [12], "notCounter": [19],
        }
        for name, lines in expect.items():
            assert self._lines(tmp_path, name) == lines, name

    def test_export_lists_use_exposed_name(self, tmp_path: Path) -> None:
        assert self._lines(tmp_path, "count") == [13]
        assert self._lines(tmp_path, "counter") == [8]  # `counter as count` exposes count
        assert self._lines(tmp_path, "legacy") == [9, 13]
        assert self._lines(tmp_path, "generate") == [16]
        assert self._lines(tmp_path, "Opts") == [18]

    def test_other_extensions(self, tmp_path: Path) -> None:
        for rel in ("a.tsx", "a.mts", "a.cts", "a.js", "a.jsx", "a.mjs", "a.cjs"):
            assert self._lines(tmp_path, "Store", rel) == [2], rel

    def test_verify_flags_line_off_by_one(self, tmp_path: Path) -> None:
        src = tmp_path / "src-root"
        _write_text(src, "src/api.ts", TS_API)
        result = mod.verify(
            {"exports": ["Store"]},
            {"entries": [{"export_name": "Store", "source_file": "src/api.ts",
                          "source_line": 3}]},
            src,
        )
        (item,) = result["stale"]
        assert item["reason"] == mod.STALE_LINE_NOT_DEFINITION
        assert item["definition_lines"] == [2]


# --------------------------------------------------------------------------
# Line check: skipped entries and the older reasons
# --------------------------------------------------------------------------


class TestLineCheckScope:
    def test_module_package_and_other_languages_skipped(self, tmp_path: Path) -> None:
        src = tmp_path / "src"
        _write_text(src, "pkg/__init__.py", "import os\n")
        _write_text(src, "lib.rs", "pub fn nothing_here() {}\n")
        entries = [
            {"export_name": "pkg", "export_type": "module",
             "source_file": "pkg/__init__.py", "source_line": 1},
            {"export_name": "pkg.sub", "export_type": "package",
             "source_file": "pkg/__init__.py", "source_line": 1},
            {"export_name": "run", "export_type": "function",
             "source_file": "lib.rs", "source_line": 1},
        ]
        result = mod.verify(
            {"exports": ["pkg", "pkg.sub", "run"]}, {"entries": entries}, src
        )
        assert result["stale"] == []
        assert result["status"] == "pass"
        assert result["summary"]["line_check_skipped"] == 3
        assert result["summary"]["citations_checked"] == 3

    def test_existing_reasons_win(self, tmp_path: Path) -> None:
        src = tmp_path / "src"
        _write_text(src, "a.py", "def a():\n    pass\n")
        entries = [
            {"export_name": "gone", "source_file": "missing.py", "source_line": 1},
            {"export_name": "a", "source_file": "a.py", "source_line": 99},
        ]
        result = mod.verify({"exports": ["gone", "a"]}, {"entries": entries}, src)
        reasons = {s["export_name"]: s for s in result["stale"]}
        assert reasons["gone"]["reason"] == mod.STALE_FILE_MISSING
        assert reasons["a"]["reason"] == mod.STALE_LINE_OOB
        assert all("definition_lines" not in s for s in result["stale"])
        assert result["summary"]["line_check_skipped"] == 0

    def test_null_line_not_checked(self, tmp_path: Path) -> None:
        src = tmp_path / "src"
        _write_text(src, "a.py", "x = 1\n")
        result = mod.verify(
            {"exports": ["a"]},
            {"entries": [{"export_name": "a", "source_file": "a.py", "source_line": None}]},
            src,
        )
        assert result["stale"] == []
        assert result["summary"]["line_check_skipped"] == 0

    def test_no_source_root_skips_line_check(self) -> None:
        result = mod.verify(
            {"exports": ["a"]},
            {"entries": [{"export_name": "a", "source_file": "a.py", "source_line": 2}]},
            None,
        )
        assert result["stale"] == []
        assert result["summary"]["line_check_skipped"] == 0


# --------------------------------------------------------------------------
# Citation prefixes (--skill-dir, #530 AC 3)
# --------------------------------------------------------------------------


def _skill(tmp_path: Path, skill_md: str, refs: dict[str, str] | None = None) -> Path:
    skill = tmp_path / "skill"
    _write_text(skill, "SKILL.md", skill_md)
    for rel, text in (refs or {}).items():
        _write_text(skill / "references", rel, text)
    return skill


READ_ENTRY = {"export_name": "search", "source_file": "pkg/api.py",
              "source_line": 7, "extraction_method": "source-read"}
AST_ENTRY = {"export_name": "delete", "source_file": "pkg/api.py",
             "source_line": 13, "extraction_method": "ast-grep"}


class TestCitationPrefixes:
    def test_prefix_mismatch_on_source_read_entry(self, tmp_path: Path) -> None:
        skill = _skill(tmp_path, "# S\n\nUse `search` [AST:pkg/api.py:L7].\n")
        result = mod.verify(
            {"exports": ["search", "delete"]},
            {"entries": [READ_ENTRY, AST_ENTRY]}, None, skill,
        )
        (item,) = result["citations"]
        assert item == {
            "file": "SKILL.md", "line": 3,
            "citation": "[AST:pkg/api.py:L7]", "prefix": "AST",
            "cited_file": "pkg/api.py", "cited_line": 7,
            "reason": mod.CITATION_PREFIX_MISMATCH,
            "expected_prefix": "SRC", "export_name": "search",
        }
        assert result["status"] == "findings"
        assert result["summary"]["citation_check"] == "checked"

    def test_src_citation_on_ast_grep_entry(self, tmp_path: Path) -> None:
        skill = _skill(tmp_path, "[SRC:pkg/api.py:L13]\n")
        result = mod.verify(
            {"exports": ["delete"]}, {"entries": [AST_ENTRY]}, None, skill
        )
        (item,) = result["citations"]
        assert item["reason"] == mod.CITATION_PREFIX_MISMATCH
        assert item["expected_prefix"] == "AST"
        assert item["export_name"] == "delete"

    def test_ast_without_ast_grep(self, tmp_path: Path) -> None:
        skill = _skill(
            tmp_path,
            "[AST:pkg/other.py:L3] and [AST:pkg/api.py:L7]\n",
            {"api.md": "[AST:pkg/api.py:L9-12]\n"},
        )
        result = mod.verify(
            {"exports": ["search"]}, {"entries": [READ_ENTRY]}, None, skill
        )
        by_citation = {(c["file"], c["citation"]): c for c in result["citations"]}
        assert len(by_citation) == 3
        unmatched = by_citation[("SKILL.md", "[AST:pkg/other.py:L3]")]
        assert unmatched["reason"] == mod.CITATION_AST_WITHOUT_AST_GREP
        assert unmatched["expected_prefix"] == "SRC"
        assert unmatched["export_name"] is None
        # One finding per citation, and prefix-mismatch wins.
        matched = by_citation[("SKILL.md", "[AST:pkg/api.py:L7]")]
        assert matched["reason"] == mod.CITATION_PREFIX_MISMATCH
        ranged = by_citation[("references/api.md", "[AST:pkg/api.py:L9-12]")]
        assert ranged["reason"] == mod.CITATION_AST_WITHOUT_AST_GREP
        assert ranged["cited_line"] == 9

    def test_matching_prefixes_pass(self, tmp_path: Path) -> None:
        skill = _skill(
            tmp_path,
            "[SRC:pkg/api.py:L7] [AST:./pkg/api.py:L13-L20]\n",
            {"deep/nested.md": "[SRC:pkg\\api.py:L7]\n"},
        )
        result = mod.verify(
            {"exports": ["search", "delete"]},
            {"entries": [READ_ENTRY, AST_ENTRY]}, None, skill,
        )
        assert result["citations"] == []
        assert result["status"] == "pass"
        assert result["summary"]["skill_citations_scanned"] == 3

    def test_unmatched_and_lineless_citations_ignored(self, tmp_path: Path) -> None:
        skill = _skill(
            tmp_path,
            "[SRC:pkg/other.py:L1] [AST:pkg/api.py] [AST:pkg/unknown.py:L4]\n",
        )
        result = mod.verify(
            {"exports": ["delete"]}, {"entries": [AST_ENTRY]}, None, skill
        )
        # The map has an ast-grep entry, so an unmatched [AST:] is no finding.
        assert result["citations"] == []
        assert result["summary"]["skill_citations_scanned"] == 2

    def test_shared_line_agrees_with_one_entry(self, tmp_path: Path) -> None:
        other = dict(READ_ENTRY, export_name="search_alias",
                     extraction_method="ast-grep")
        skill = _skill(tmp_path, "[AST:pkg/api.py:L7]\n")
        result = mod.verify(
            {"exports": ["search", "search_alias"]},
            {"entries": [READ_ENTRY, other]}, None, skill,
        )
        assert result["citations"] == []

    def test_no_skill_dir(self, tmp_path: Path) -> None:
        result = mod.verify({"exports": ["search"]}, {"entries": [READ_ENTRY]}, None)
        assert result["citations"] == []
        assert result["summary"]["citation_check"] == "skipped-no-skill-dir"
        assert result["summary"]["skill_citations_scanned"] == 0
        assert result["status"] == "pass"

    def test_sorted_by_file_line_column(self, tmp_path: Path) -> None:
        skill = _skill(
            tmp_path,
            "x\n[AST:b.py:L2] [AST:a.py:L1]\n",
            {"z.md": "[AST:c.py:L1]\n", "a.md": "[AST:d.py:L1]\n"},
        )
        result = mod.verify({"exports": []}, {"entries": []}, None, skill)
        order = [(c["file"], c["line"], c["citation"]) for c in result["citations"]]
        assert order == [
            ("SKILL.md", 2, "[AST:b.py:L2]"),
            ("SKILL.md", 2, "[AST:a.py:L1]"),
            ("references/a.md", 1, "[AST:d.py:L1]"),
            ("references/z.md", 1, "[AST:c.py:L1]"),
        ]


# --------------------------------------------------------------------------
# CLI: the new checks
# --------------------------------------------------------------------------


class TestCliNewChecks:
    def _files(self, tmp_path: Path, line: int) -> tuple[Path, Path, Path]:
        src = tmp_path / "src"
        _write_text(src, "pkg/api.py", PY_API)
        meta = _write_json(tmp_path / "metadata.json", {"exports": ["search"]})
        prov = _write_json(
            tmp_path / "provenance-map.json",
            {"entries": [dict(READ_ENTRY, source_line=line)]},
        )
        return src, meta, prov

    def test_line_not_definition_exit_1(self, tmp_path: Path) -> None:
        src, meta, prov = self._files(tmp_path, PY_SEARCH_DEF - 1)
        result = _run_cli(
            "verify", "--metadata", str(meta), "--provenance", str(prov),
            "--source-root", str(src),
        )
        assert result.returncode == 1, result.stderr
        payload = json.loads(result.stdout)
        assert payload["stale"][0]["definition_lines"] == [PY_SEARCH_DEF]
        assert payload["summary"]["citation_check"] == "skipped-no-skill-dir"

    def test_exact_line_exit_0(self, tmp_path: Path) -> None:
        src, meta, prov = self._files(tmp_path, PY_SEARCH_DEF)
        result = _run_cli(
            "verify", "--metadata", str(meta), "--provenance", str(prov),
            "--source-root", str(src),
        )
        assert result.returncode == 0, result.stdout

    def test_skill_dir_prefix_mismatch_exit_1(self, tmp_path: Path) -> None:
        src, meta, prov = self._files(tmp_path, PY_SEARCH_DEF)
        skill = _skill(tmp_path, "[AST:pkg/api.py:L7]\n")
        result = _run_cli(
            "verify", "--metadata", str(meta), "--provenance", str(prov),
            "--source-root", str(src), "--skill-dir", str(skill),
        )
        assert result.returncode == 1, result.stderr
        payload = json.loads(result.stdout)
        assert payload["stale"] == []
        assert payload["citations"][0]["reason"] == mod.CITATION_PREFIX_MISMATCH
        assert payload["summary"]["citation_check"] == "checked"

    def test_missing_skill_dir_exit_2(self, tmp_path: Path) -> None:
        _, meta, prov = self._files(tmp_path, PY_SEARCH_DEF)
        result = _run_cli(
            "verify", "--metadata", str(meta), "--provenance", str(prov),
            "--skill-dir", str(tmp_path / "nope"),
        )
        assert result.returncode == 2
        assert "skill dir not found" in result.stderr


# --------------------------------------------------------------------------
# Review pass 1: shapes the rules now cover (matrix row "Covered shapes")
# --------------------------------------------------------------------------


TS_STORE = """\
export class Store {
  private state = 0;
  static readonly VERSION = "1";

  update(next: number): void {
    this.state = next;
    update(next);
  }

  get size(): number {
    return 1;
  }

  static create(): Store {
    return new Store();
  }
}
export namespace Utils {
  export function helper() {}
}
export import Alias = Utils.helper;
export * as ns from "./ns";
export default Store;
function local() {
  const handlers = {
    update: 1,
  };
}
"""

CJS_API = """\
exports.bar = function bar() {};
module.exports.baz = 2;
module.exports = {
  qux,
  quux: 1,
  corge(a) {
    return { grault: 1 };
  },
  "garply": 2,
};
"""

PY_SHAPES = '''\
"""Module docstring.

search = not a definition
"""
try:
    FAST = True
except ImportError:
    FAST = False
x: int
first, second = 1, 2
left = right = 3
type Alias = int
type Pair[T] = tuple[T, T]
from pkg import \\
    alpha, \\
    beta as gamma


def build(
    query: str,
    top_k: int = 10,
):
    return call(
        search=query,
    )
'''


def _verify_one(tmp_path: Path, rel: str, text: str, name: str, line: int,
                **entry: object) -> dict:
    src = tmp_path / "src"
    _write_text(src, rel, text)
    return mod.verify(
        {"exports": [name]},
        {"entries": [dict({"export_name": name, "source_file": rel,
                           "source_line": line}, **entry)]},
        src,
    )


class TestCoveredShapes:
    def test_ts_class_members_for_dotted_names(self, tmp_path: Path) -> None:
        src = tmp_path / "src"
        _write_text(src, "store.ts", TS_STORE)

        def lines(name: str) -> list[int] | None:
            return mod.find_definition_lines("store.ts", name, src)

        assert lines("Store.update") == [5]  # line 7 `update(next);` is a call
        assert lines("Store.state") == [2]
        assert lines("Store.VERSION") == [3]
        assert lines("Store.size") == [10]
        assert lines("Store.create") == [14]
        # an undotted name never matches a class member
        assert lines("update") == []

    def test_ts_member_exit_0_at_its_line(self, tmp_path: Path) -> None:
        result = _verify_one(tmp_path, "store.ts", TS_STORE, "Store.update", 5)
        assert result["status"] == "pass"
        result = _verify_one(tmp_path, "store.ts", TS_STORE, "Store.update", 4)
        assert result["stale"][0]["definition_lines"] == [5]

    def test_ts_export_forms(self, tmp_path: Path) -> None:
        src = tmp_path / "src"
        _write_text(src, "store.ts", TS_STORE)

        def lines(name: str) -> list[int] | None:
            return mod.find_definition_lines("store.ts", name, src)

        assert lines("Utils") == [18]          # namespace
        assert lines("Utils.helper") == [19]
        assert lines("Alias") == [21]          # export import NAME =
        assert lines("ns") == [22]             # export * as NAME from
        assert lines("Store") == [1, 23]       # class and export default NAME

    def test_commonjs(self, tmp_path: Path) -> None:
        src = tmp_path / "src"
        _write_text(src, "api.cjs", CJS_API)

        def lines(name: str) -> list[int] | None:
            return mod.find_definition_lines("api.cjs", name, src)

        assert lines("bar") == [1]
        assert lines("baz") == [2]
        assert lines("qux") == [4]      # shorthand
        assert lines("quux") == [5]     # key
        assert lines("corge") == [6]    # method shorthand
        assert lines("garply") == [9]   # quoted key
        assert lines("grault") == []    # nested object key is not an export
        assert _verify_one(tmp_path, "api.cjs", CJS_API, "bar", 1)["status"] == "pass"

    def test_python_shapes(self, tmp_path: Path) -> None:
        src = tmp_path / "src"
        _write_text(src, "shapes.py", PY_SHAPES)

        def lines(name: str) -> list[int] | None:
            return mod.find_definition_lines("shapes.py", name, src)

        assert lines("FAST") == [6, 8]      # under try: / except:
        assert lines("x") == [9]            # annotation only
        assert lines("first") == [10] and lines("second") == [10]
        assert lines("left") == [11] and lines("right") == [11]
        assert lines("Alias") == [12]       # PEP 695
        assert lines("Pair") == [13]
        assert lines("alpha") == [15]       # backslash-continued import
        assert lines("gamma") == [16]
        assert lines("beta") == []
        # a docstring line, parameters and a keyword argument never match
        assert lines("search") == []
        assert lines("query") == []
        assert lines("top_k") == []

    def test_try_block_and_annotation_exit_0(self, tmp_path: Path) -> None:
        assert _verify_one(tmp_path, "shapes.py", PY_SHAPES, "FAST", 6)["status"] == "pass"
        assert _verify_one(tmp_path, "shapes.py", PY_SHAPES, "x", 9)["status"] == "pass"

    def test_bom_hides_no_line_1(self, tmp_path: Path) -> None:
        src = tmp_path / "src"
        (src).mkdir(parents=True)
        (src / "bom.ts").write_bytes(b"\xef\xbb\xbfexport function first() {}\n")
        (src / "bom.py").write_bytes(b"\xef\xbb\xbfdef first():\n    pass\n")
        assert mod.find_definition_lines("bom.ts", "first", src) == [1]
        assert mod.find_definition_lines("bom.py", "first", src) == [1]
        result = mod.verify(
            {"exports": ["first"]},
            {"entries": [{"export_name": "first", "source_file": "bom.ts",
                          "source_line": 1}]},
            src,
        )
        assert result["status"] == "pass"

    def test_crlf_lines_number_like_the_citation_check(self, tmp_path: Path) -> None:
        src = tmp_path / "src"
        src.mkdir(parents=True)
        (src / "crlf.py").write_bytes(b"import os\r\n\r\ndef run():\r\n    pass\r\n")
        (src / "crlf.ts").write_bytes(b"// head\r\nexport const run = 1;\r\n")
        assert mod.find_definition_lines("crlf.py", "run", src) == [3]
        assert mod.find_definition_lines("crlf.ts", "run", src) == [2]
        assert mod.check_citation("crlf.py", 4, src) is None
        assert mod.check_citation("crlf.py", 5, src) == mod.STALE_LINE_OOB

    def test_untokenizable_python_is_matched_line_by_line(self, tmp_path: Path) -> None:
        src = tmp_path / "src"
        _write_text(src, "broken.py", 'def run():\n    x = """never closed\n')
        assert mod.find_definition_lines("broken.py", "run", src) == [1]


class TestLocalShadow:
    PY = "config = load()\n\n\ndef build():\n    config = {}\n    return config\n"
    TS = "export const config = {};\nfunction build() {\n  const config = 1;\n}\n"

    def test_python_column_0_wins(self, tmp_path: Path) -> None:
        result = _verify_one(tmp_path, "m.py", self.PY, "config", 1)
        assert result["status"] == "pass"
        result = _verify_one(tmp_path, "m.py", self.PY, "config", 2)
        assert result["stale"][0]["definition_lines"] == [1]

    def test_ts_column_0_wins(self, tmp_path: Path) -> None:
        result = _verify_one(tmp_path, "m.ts", self.TS, "config", 1)
        assert result["status"] == "pass"
        result = _verify_one(tmp_path, "m.ts", self.TS, "config", 2)
        assert result["stale"][0]["definition_lines"] == [1]

    def test_recorded_indented_match_is_kept(self, tmp_path: Path) -> None:
        # The recorded line is the local shadow the column-0 rule dropped:
        # the finding keeps it, so it lists two lines and is never auto-moved.
        result = _verify_one(tmp_path, "m.py", self.PY, "config", 5)
        (item,) = result["stale"]
        assert item["reason"] == mod.STALE_LINE_NOT_DEFINITION
        assert item["definition_lines"] == [1, 5]
        result = _verify_one(tmp_path, "m.ts", self.TS, "config", 3)
        assert result["stale"][0]["definition_lines"] == [1, 3]
        # find_definition_lines itself still applies the column-0 rule.
        assert mod.find_definition_lines("m.ts", "config", tmp_path / "src") == [1]

    def test_undotted_method_beside_module_function(self, tmp_path: Path) -> None:
        text = "def update():\n    pass\n\n\nclass Store:\n    def update(self):\n        pass\n"
        result = _verify_one(tmp_path, "m.py", text, "update", 6)
        assert result["stale"][0]["definition_lines"] == [1, 6]

    def test_indented_only_matches_count(self, tmp_path: Path) -> None:
        src = tmp_path / "src"
        _write_text(src, "m.py", "def build():\n    config = {}\n")
        assert mod.find_definition_lines("m.py", "config", src) == [2]

    def test_dotted_name_keeps_every_match(self, tmp_path: Path) -> None:
        src = tmp_path / "src"
        _write_text(src, "m.py", self.PY)
        assert mod.find_definition_lines("m.py", "Builder.config", src) == [1, 5]

    def test_multiline_import_line_takes_its_statement_column(self, tmp_path: Path) -> None:
        # `run,` sits indented inside a column-0 import, so it counts as
        # module level and the indented local `def run` is dropped.
        src = tmp_path / "src"
        _write_text(src, "m.py", "from x import (\n    run,\n)\n\n\ndef f():\n    def run():\n        pass\n")
        assert mod.find_definition_lines("m.py", "run", src) == [2]


# --------------------------------------------------------------------------
# Review pass 1: helper hygiene
# --------------------------------------------------------------------------


class TestHelperHygiene:
    def test_export_type_case_insensitive(self, tmp_path: Path) -> None:
        src = tmp_path / "src"
        _write_text(src, "pkg/__init__.py", "import os\n")
        result = mod.verify(
            {"exports": ["pkg"]},
            {"entries": [{"export_name": "pkg", "export_type": "Module",
                          "source_file": "pkg/__init__.py", "source_line": 1}]},
            src,
        )
        assert result["status"] == "pass"
        assert result["summary"]["line_check_skipped"] == 1

    def test_blank_source_file_tolerated_not_counted(self, tmp_path: Path) -> None:
        src = tmp_path / "src"
        src.mkdir()
        result = mod.verify(
            {"exports": ["a"]},
            {"entries": [{"export_name": "a", "source_file": "  ", "source_line": 3}]},
            src,
        )
        assert result["stale"] == []
        assert result["summary"]["line_check_skipped"] == 0
        assert result["summary"]["citations_checked"] == 0

    def test_barrel_internal_name_uses_raw_name(self, tmp_path: Path) -> None:
        src = tmp_path / "src"
        _write_text(src, "lib/foo.ts", "// head\nexport class _FooImpl {}\n\n")
        prov = {
            "reexport_map": {"_FooImpl": "Foo"},
            "entries": [{"export_name": "_FooImpl", "source_file": "lib/foo.ts",
                         "source_line": 3}],
        }
        result = mod.verify({"exports": ["Foo"]}, prov, src)
        (item,) = result["stale"]
        assert item["export_name"] == "_FooImpl"
        assert item["reason"] == mod.STALE_LINE_NOT_DEFINITION
        assert item["definition_lines"] == [2]
        assert result["missing"] == [] and result["orphaned"] == []
        prov["entries"][0]["source_line"] = 2
        assert mod.verify({"exports": ["Foo"]}, prov, src)["status"] == "pass"

    def test_no_rule_match_is_an_empty_list(self, tmp_path: Path) -> None:
        src = tmp_path / "src"
        _write_text(src, "m.ts", "export default function () {}\n")
        result = mod.verify(
            {"exports": ["handler"]},
            {"entries": [{"export_name": "handler", "source_file": "m.ts",
                          "source_line": 1}]},
            src,
        )
        (item,) = result["stale"]
        assert item["reason"] == mod.STALE_LINE_NOT_DEFINITION
        assert item["definition_lines"] == []
        assert result["status"] == "findings"


class TestCitationHygiene:
    def test_ast_bridge_and_source_reading(self, tmp_path: Path) -> None:
        bridge = {"export_name": "a", "source_file": "m.py", "source_line": 1,
                  "extraction_method": "ast_bridge"}
        reading = {"export_name": "b", "source_file": "m.py", "source_line": 2,
                   "extraction_method": "source_reading"}
        skill = _skill(tmp_path, "[AST:m.py:L1] [SRC:m.py:L2]\n[SRC:m.py:L1] [AST:m.py:L2]\n")
        result = mod.verify({"exports": ["a", "b"]}, {"entries": [bridge, reading]},
                            None, skill)
        got = [(c["line"], c["citation"], c["reason"], c["expected_prefix"])
               for c in result["citations"]]
        assert got == [
            (2, "[SRC:m.py:L1]", mod.CITATION_PREFIX_MISMATCH, "AST"),
            (2, "[AST:m.py:L2]", mod.CITATION_PREFIX_MISMATCH, "SRC"),
        ]

    def test_non_string_method_is_unknown(self, tmp_path: Path) -> None:
        odd = {"export_name": "a", "source_file": "m.py", "source_line": 1,
               "extraction_method": ["ast-grep"]}
        obj = {"export_name": "b", "source_file": "m.py", "source_line": 2,
               "extraction_method": {"tool": "ast-grep"}}
        skill = _skill(tmp_path, "[SRC:m.py:L1] [AST:m.py:L2]\n")
        result = mod.verify({"exports": ["a", "b"]}, {"entries": [odd, obj]},
                            None, skill)
        # No crash. Both methods are unknown, so nothing proves the map has
        # no ast-grep entry: the [AST:] citation is not flagged.
        assert result["citations"] == []
        assert result["summary"]["skill_citations_matched"] == 2

    def test_skill_citations_matched(self, tmp_path: Path) -> None:
        skill = _skill(tmp_path, "[SRC:pkg/api.py:L7] [SRC:other/root/api.py:L7]\n")
        result = mod.verify({"exports": ["search"]}, {"entries": [READ_ENTRY]},
                            None, skill)
        assert result["summary"]["skill_citations_scanned"] == 2
        assert result["summary"]["skill_citations_matched"] == 1
        skill2 = _skill(tmp_path / "b", "[SRC:elsewhere/api.py:L7]\n")
        result = mod.verify({"exports": ["search"]}, {"entries": [READ_ENTRY]},
                            None, skill2)
        assert result["summary"]["skill_citations_scanned"] == 1
        assert result["summary"]["skill_citations_matched"] == 0
        no_dir = mod.verify({"exports": ["search"]}, {"entries": [READ_ENTRY]}, None)
        assert no_dir["summary"]["skill_citations_matched"] == 0

    def test_bom_markdown(self, tmp_path: Path) -> None:
        skill = tmp_path / "skill"
        skill.mkdir()
        (skill / "SKILL.md").write_bytes("﻿[AST:pkg/api.py:L7]\n".encode("utf-8"))
        result = mod.verify({"exports": ["search"]}, {"entries": [READ_ENTRY]},
                            None, skill)
        (item,) = result["citations"]
        assert item["line"] == 1 and item["reason"] == mod.CITATION_PREFIX_MISMATCH

    def test_skill_dir_without_skill_md_exit_2(self, tmp_path: Path) -> None:
        meta = _write_json(tmp_path / "metadata.json", {"exports": []})
        prov = _write_json(tmp_path / "provenance-map.json", {"entries": []})
        empty = tmp_path / "empty-skill"
        (empty / "references").mkdir(parents=True)
        result = _run_cli(
            "verify", "--metadata", str(meta), "--provenance", str(prov),
            "--skill-dir", str(empty),
        )
        assert result.returncode == 2
        assert result.stdout == ""
        assert "no SKILL.md" in result.stderr


# --------------------------------------------------------------------------
# Review pass 2: comments and strings, heuristics, star imports, CLI errors
# --------------------------------------------------------------------------


def _ts_lines(tmp_path: Path, rel: str, text: str, name: str) -> list[int] | None:
    src = tmp_path / "src"
    _write_text(src, rel, text)
    return mod.find_definition_lines(rel, name, src)


class TestTsMemberHeuristics:
    def test_wrapped_parameter_list(self, tmp_path: Path) -> None:
        text = "export class Store {\n  update(\n    next: number,\n  ): void {}\n}\n"
        assert _ts_lines(tmp_path, "s.ts", text, "Store.update") == [2]

    def test_parameter_types_with_brackets(self, tmp_path: Path) -> None:
        text = ("export class Store {\n"
                "  update(cb: () => void, opts: { a: number }): void {}\n"
                "}\n")
        assert _ts_lines(tmp_path, "s.ts", text, "Store.update") == [2]

    def test_arrow_tail_is_not_a_member(self, tmp_path: Path) -> None:
        text = ("export class Store {\n"
                "  run() {\n"
                "    return this.items.map(\n"
                "      update => apply(update)\n"
                "    );\n"
                "  }\n"
                "}\n")
        assert _ts_lines(tmp_path, "s.ts", text, "Store.update") == []

    def test_jsdoc_line_is_not_a_member(self, tmp_path: Path) -> None:
        text = ("export class Store {\n"
                "  /**\n"
                "   * update\n"
                "   * @param next the value\n"
                "   */\n"
                "  update(next: number): void {}\n"
                "}\n")
        assert _ts_lines(tmp_path, "s.ts", text, "Store.update") == [6]


class TestJsCommentsAndStrings:
    def test_block_commented_export(self, tmp_path: Path) -> None:
        text = ("/*\n"
                "export const foo = 1;\n"
                "*/\n"
                "export const foo = 2;\n"
                "/* export const bar = 1; */ export const baz = 2;\n"
                "// export const qux = 1;\n")
        assert _ts_lines(tmp_path, "c.ts", text, "foo") == [4]
        assert _ts_lines(tmp_path, "c.ts", text, "bar") == []
        assert _ts_lines(tmp_path, "c.ts", text, "baz") == [5]
        assert _ts_lines(tmp_path, "c.ts", text, "qux") == []

    def test_comment_markers_inside_strings(self, tmp_path: Path) -> None:
        text = ('const glob = "src/**/*.ts";\n'
                "export const after = 1;\n"
                "const re = /\\/*/;\n"
                "export const later = 2;\n")
        assert _ts_lines(tmp_path, "c.ts", text, "after") == [2]
        assert _ts_lines(tmp_path, "c.ts", text, "later") == [4]

    def test_url_string_in_module_exports_object(self, tmp_path: Path) -> None:
        text = ("module.exports = {\n"
                '  url: "http://example.com/a",\n'
                '  brace: "{(",\n'
                "  a,\n"
                "};\n"
                "exports.b = 2;\n")
        assert _ts_lines(tmp_path, "u.js", text, "url") == [2]
        assert _ts_lines(tmp_path, "u.js", text, "a") == [4]
        assert _ts_lines(tmp_path, "u.js", text, "b") == [6]

    def test_one_line_module_exports_object(self, tmp_path: Path) -> None:
        text = ('module.exports = { qux, quux: 1, url: "http://x" };\n'
                "exports.b = 2;\n")
        assert _ts_lines(tmp_path, "o.js", text, "qux") == [1]
        assert _ts_lines(tmp_path, "o.js", text, "quux") == [1]
        assert _ts_lines(tmp_path, "o.js", text, "b") == [2]


class TestStarImportFallback:
    def test_star_import_counts_when_nothing_else_does(self, tmp_path: Path) -> None:
        text = "from .impl import *  # re-export\nfrom .other import helper\n"
        result = _verify_one(tmp_path, "pkg/__init__.py", text, "search", 1)
        assert result["status"] == "pass"
        src = tmp_path / "src"
        assert mod.find_definition_lines("pkg/__init__.py", "search", src) == [1]

    def test_star_import_ignored_when_the_file_defines_the_name(self, tmp_path: Path) -> None:
        text = "from .impl import *\n\n\ndef search():\n    pass\n"
        result = _verify_one(tmp_path, "pkg/__init__.py", text, "search", 1)
        assert result["stale"][0]["definition_lines"] == [4]


class TestAstWithoutAstGrepNeedsKnownMethods:
    def test_missing_method_blocks_the_reason(self, tmp_path: Path) -> None:
        no_method = {"export_name": "a", "source_file": "m.py", "source_line": 1}
        skill = _skill(tmp_path, "[AST:m.py:L1] [AST:other.py:L9]\n")
        result = mod.verify({"exports": ["a"]}, {"entries": [no_method, READ_ENTRY]},
                            None, skill)
        assert result["citations"] == []

    def test_unknown_method_blocks_the_reason(self, tmp_path: Path) -> None:
        odd = dict(READ_ENTRY, export_name="b", source_line=9,
                   extraction_method="direct-read")
        skill = _skill(tmp_path, "[AST:pkg/other.py:L3]\n")
        result = mod.verify({"exports": ["search", "b"]},
                            {"entries": [READ_ENTRY, odd]}, None, skill)
        assert result["citations"] == []

    def test_all_known_and_none_ast(self, tmp_path: Path) -> None:
        qmd = dict(READ_ENTRY, export_name="b", source_line=9,
                   extraction_method="qmd_bridge")
        # An entry with no source line does not need a known method.
        loose = {"export_name": "c", "extraction_method": "direct-read"}
        skill = _skill(tmp_path, "[AST:pkg/other.py:L3]\n")
        result = mod.verify({"exports": ["search", "b", "c"]},
                            {"entries": [READ_ENTRY, qmd, loose]}, None, skill)
        (item,) = result["citations"]
        assert item["reason"] == mod.CITATION_AST_WITHOUT_AST_GREP

    def test_non_dict_entries_are_skipped(self, tmp_path: Path) -> None:
        skill = _skill(tmp_path, "[AST:pkg/api.py:L7]\n")
        result = mod.verify({"exports": ["search"]},
                            {"entries": ["junk", None, 3, ["x"], READ_ENTRY]},
                            None, skill)
        (item,) = result["citations"]
        assert item["reason"] == mod.CITATION_PREFIX_MISMATCH
        assert item["export_name"] == "search"


class TestCliErrors:
    def _inputs(self, tmp_path: Path) -> tuple[Path, Path]:
        meta = _write_json(tmp_path / "metadata.json", {"exports": []})
        prov = _write_json(tmp_path / "provenance-map.json", {"entries": []})
        return meta, prov

    def test_unexpected_error_exits_2(self, tmp_path: Path, monkeypatch, capsys) -> None:
        meta, prov = self._inputs(tmp_path)

        def boom(*_args: object, **_kwargs: object) -> dict:
            raise PermissionError("denied:\nreferences/api.md")

        monkeypatch.setattr(mod, "verify", boom)
        code = mod.main(["verify", "--metadata", str(meta), "--provenance", str(prov)])
        out, err = capsys.readouterr()
        assert code == 2
        assert out == ""
        assert err.strip() == (
            "error: verification failed: PermissionError: denied: references/api.md"
        )

    def test_file_as_skill_dir(self, tmp_path: Path) -> None:
        meta, prov = self._inputs(tmp_path)
        not_dir = _write_text(tmp_path, "SKILL.md", "# S\n")
        result = _run_cli(
            "verify", "--metadata", str(meta), "--provenance", str(prov),
            "--skill-dir", str(not_dir),
        )
        assert result.returncode == 2
        assert "skill dir is not a directory" in result.stderr
        assert "not found" not in result.stderr

    def test_an_unwritable_result_exits_2(self, tmp_path: Path) -> None:
        # never exit 1, which verify and kind-at give as an answer
        meta, prov = self._inputs(tmp_path)
        src = tmp_path / "src"
        _write_text(src, "a.py", "def a(): pass\n")
        gone = str(tmp_path / "gone" / "out.json")
        runs = [
            ["verify", "--metadata", str(meta), "--provenance", str(prov)],
            ["definition-lines", "--source-root", str(src), "--file", "a.py", "--name", "a"],
            ["kind-at", "--source-root", str(src), "--file", "a.py", "--line", "1",
             "--recipes", str(EXTRACTION_PATTERNS)],
        ]
        for args in runs:
            result = _run_cli(*args, "-o", gone)
            assert (result.returncode, result.stdout) == (2, ""), args
            assert result.stderr.startswith(f"error: writing {gone} failed: "), args
            assert result.stderr.count("\n") == 1, args


# --------------------------------------------------------------------------
# Node kinds (--check-node-kinds, #530 BH4): ast-grep is mocked
# --------------------------------------------------------------------------

MERGE_CCC = REPO_ROOT / "skills" / "bmod-skf" / "scripts" / "skf-merge-ccc-exclusions.py"
REJECTION = (
    "Error: Cannot parse rule INLINE_RULES\n"
    "Help: The file is not a valid ast-grep rule.\n\n"
    "✖ Caused by\n"
    "╰▻ Rule contains invalid kind matcher.\n"
    "╰▻ Invalid Kind\n"
    "╰▻ Kind `{kind}` is invalid.\n"
)
REAL_KINDS = {
    "python": {"function_definition", "class_definition"},
    "typescript": {"export_statement"},
    "tsx": {"export_statement", "call_expression"},
    "javascript": {"export_statement"},
    "rust": {"function_item"},
    "go": {"function_declaration"},
    "java": {"method_declaration"},
}


# Which ast-grep the real runs expect: package.json's test:python pin, or
# ast-grep's minimum under SKF_AST_GREP_AT_MINIMUM=1 (test/ast_grep_pin.py).
_AST_GREP_PIN_SPEC = importlib.util.spec_from_file_location("ast_grep_pin", REPO_ROOT / "test" / "ast_grep_pin.py")
AST_GREP_PIN = importlib.util.module_from_spec(_AST_GREP_PIN_SPEC)
_AST_GREP_PIN_SPEC.loader.exec_module(AST_GREP_PIN)


def _pinned_ast_grep_version() -> str:
    """The ast-grep-cli version package.json's test:python installs."""
    return AST_GREP_PIN.pinned_version()


def _pinned_ast_grep() -> str | None:
    """The ast-grep on PATH when it is the version the real runs use, else None."""
    return AST_GREP_PIN.binary()


class FakeAstGrep:
    """`subprocess.run` stand-in answering like ast-grep 0.45.3 does.

    `overrides` maps a kind to the result (or exception) every call about
    that kind gets; the calibration kind answers like the real binary unless
    it is overridden too.
    """

    def __init__(self, overrides: dict | None = None) -> None:
        self.calls: list[tuple[list[str], dict]] = []
        self.overrides = overrides or {}
        self.folder_files: list[list[str]] = []
        self.configs: list[str] = []

    def __call__(self, cmd: list[str], **kwargs: object) -> SimpleNamespace:
        self.calls.append((list(cmd), dict(kwargs)))
        cwd = kwargs.get("cwd")
        self.folder_files.append(sorted(p.name for p in Path(str(cwd)).iterdir()))
        config = Path(cmd[cmd.index("--config") + 1])
        self.configs.append(config.read_text(encoding="utf-8") if config.is_file() else "")
        rule = json.loads(cmd[cmd.index("--inline-rules") + 1])
        kind = rule["rule"]["kind"]
        if kind in self.overrides:
            answer = self.overrides[kind]
            if isinstance(answer, BaseException):
                raise answer
            return answer
        if kind in REAL_KINDS.get(rule["language"], set()):
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        return SimpleNamespace(returncode=8, stdout="", stderr=REJECTION.format(kind=kind))

    def asked(self, calibration: bool = False) -> list[tuple[str, str]]:
        out = []
        for cmd, _ in self.calls:
            rule = json.loads(cmd[cmd.index("--inline-rules") + 1])
            pair = (rule["language"], rule["rule"]["kind"])
            if calibration or pair[1] != mod.BOGUS_NODE_KIND:
                out.append(pair)
        return out


def _which_ast_grep(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mod.shutil, "which", lambda name: "/opt/bin/ast-grep" if name == "ast-grep" else None)


@pytest.fixture
def ast_grep(monkeypatch: pytest.MonkeyPatch) -> FakeAstGrep:
    fake = FakeAstGrep()
    _which_ast_grep(monkeypatch)
    monkeypatch.setattr(mod.subprocess, "run", fake)
    return fake


def _use(monkeypatch: pytest.MonkeyPatch, fake: FakeAstGrep) -> FakeAstGrep:
    _which_ast_grep(monkeypatch)
    monkeypatch.setattr(mod.subprocess, "run", fake)
    return fake


def _ast_entry(name: str, rel: str, kind: object, method: str = "ast-grep", line: object = 1) -> dict:
    return {"export_name": name, "source_file": rel, "source_line": line,
            "confidence": "T1", "extraction_method": method, "ast_node_type": kind}


def _kinds(entries: list, check: bool = True) -> dict:
    names = [e["export_name"] for e in entries
             if isinstance(e, dict) and isinstance(e.get("export_name"), str)]
    return mod.verify({"exports": names}, {"entries": entries}, None, None, check)


def _main(tmp_path: Path, entries: list[dict], capsys, *flags: str) -> tuple[int, dict]:
    names = [e["export_name"] for e in entries]
    meta = _write_json(tmp_path / "metadata.json", {"exports": names})
    prov = _write_json(tmp_path / "provenance-map.json", {"entries": entries})
    code = mod.main(["verify", "--metadata", str(meta), "--provenance", str(prov), *flags])
    return code, json.loads(capsys.readouterr().out)


class TestNodeKindMatrix:
    def test_invalid_kind(self, tmp_path: Path, ast_grep: FakeAstGrep, capsys) -> None:
        entries = [_ast_entry("add", "cognee/x.py", "async_function_definition", line=42)]
        code, out = _main(tmp_path, entries, capsys, "--check-node-kinds")
        assert code == 1
        assert out["status"] == "findings"
        assert out["node_kinds"] == [{
            "export_name": "add", "entry_index": 0, "source_file": "cognee/x.py",
            "source_line": 42, "ast_node_type": "async_function_definition",
            "language": "python", "reason": mod.NODE_KIND_INVALID,
        }]
        assert out["node_kinds_unchecked"] == []
        assert out["summary"]["node_kind_check"] == "checked"
        assert out["summary"]["node_kinds_checked"] == 1
        assert out["summary"]["node_kind_findings_count"] == 1

    def test_valid_kinds(self, tmp_path: Path, ast_grep: FakeAstGrep, capsys) -> None:
        entries = [
            _ast_entry("search", "pkg/api.py", "function_definition"),
            _ast_entry("createServer", "src/server.ts", "export_statement"),
            _ast_entry("props", "src/Button.tsx", "call_expression"),
        ]
        code, out = _main(tmp_path, entries, capsys, "--check-node-kinds")
        assert code == 0, out
        assert out["status"] == "pass"
        assert out["node_kinds"] == [] and out["node_kinds_unchecked"] == []
        assert out["summary"]["node_kinds_checked"] == 3
        assert ast_grep.asked() == [
            ("python", "function_definition"), ("tsx", "call_expression"),
            ("typescript", "export_statement")]

    def test_error_kind(self, tmp_path: Path, ast_grep: FakeAstGrep, capsys) -> None:
        entries = [_ast_entry("broken", "pkg/api.py", "ERROR")]
        code, out = _main(tmp_path, entries, capsys, "--check-node-kinds")
        assert code == 1
        (item,) = out["node_kinds"]
        assert item["reason"] == mod.NODE_KIND_ERROR
        assert item["language"] == "python"
        assert out["summary"]["node_kinds_checked"] == 1
        assert ast_grep.calls == []  # ast-grep accepts ERROR, so it is not asked

    def test_not_checked(self, tmp_path: Path, ast_grep: FakeAstGrep, capsys) -> None:
        entries = [
            _ast_entry("read", "pkg/api.py", "import_alias", method="source-read"),
            _ast_entry("nokind", "pkg/api.py", None),
            _ast_entry("blank", "pkg/api.py", "  "),
            _ast_entry("scala", "src/Main.scala", "function_definition"),
        ]
        code, out = _main(tmp_path, entries, capsys, "--check-node-kinds")
        assert code == 0, out
        assert out["node_kinds"] == []
        assert out["summary"]["node_kind_check"] == "checked"
        assert out["summary"]["node_kinds_checked"] == 0
        assert out["summary"]["node_kind_check_skipped"] == 1
        assert ast_grep.calls == []

    def test_flag_absent_leaves_output_unchanged(self, tmp_path: Path, ast_grep: FakeAstGrep, capsys) -> None:
        entries = [_ast_entry("add", "cognee/x.py", "async_function_definition")]
        code, out = _main(tmp_path, entries, capsys)
        assert code == 0
        assert list(out) == ["status", "missing", "orphaned", "stale", "citations", "summary"]
        assert [k for k in out["summary"] if "kind" in k] == ["node_kind_check"]
        assert out["summary"]["node_kind_check"] == "not-requested"
        assert ast_grep.calls == []

    def test_no_ast_grep(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
        fake = FakeAstGrep()
        monkeypatch.setattr(mod.shutil, "which", lambda name: None)
        monkeypatch.setattr(mod.subprocess, "run", fake)
        entries = [_ast_entry("add", "cognee/x.py", "async_function_definition")]
        code, out = _main(tmp_path, entries, capsys, "--check-node-kinds")
        assert code == 0
        assert out["node_kinds"] == [] and out["node_kinds_unchecked"] == []
        assert out["summary"]["node_kind_check"] == "skipped-no-ast-grep"
        assert out["summary"]["node_kinds_checked"] == 0
        assert fake.calls == []

    def test_dedupe(self, ast_grep: FakeAstGrep) -> None:
        entries = [_ast_entry(f"f{i}", f"pkg/m{i % 5}.py", "function_definition") for i in range(35)]
        result = _kinds(entries)
        assert result["status"] == "pass"
        assert ast_grep.asked() == [("python", "function_definition")]
        assert result["summary"]["node_kinds_checked"] == 35


class TestNodeKindWithoutAstGrep:
    """ERROR and kinds that are not kind-shaped are judged without ast-grep."""

    def test_error_flagged_without_ast_grep(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(mod.shutil, "which", lambda name: None)
        result = _kinds([_ast_entry("add", "x.py", "async_function_definition"),
                         _ast_entry("broken", "y.py", "ERROR")])
        assert result["summary"]["node_kind_check"] == "skipped-no-ast-grep"
        assert [(i["export_name"], i["reason"]) for i in result["node_kinds"]] == [
            ("broken", mod.NODE_KIND_ERROR)]
        assert result["status"] == "findings"

    def test_no_candidates_is_checked_without_lookup(self, monkeypatch: pytest.MonkeyPatch) -> None:
        looked_up: list[str] = []
        monkeypatch.setattr(mod.shutil, "which", lambda name: looked_up.append(name))
        for entries in ([], [_ast_entry("read", "x.py", "import_alias", method="source-read")],
                        [_ast_entry("broken", "x.py", "ERROR")]):
            summary = _kinds(entries)["summary"]
            assert summary["node_kind_check"] == "checked"
            assert summary["node_kind_check_errors"] == 0
        assert looked_up == []

    @pytest.mark.parametrize("kind", [
        " function_definition", "function_definition ", "function_definition\n",
        "a&b", "a|b", "%PATH%", "a^b", "a-b", "1abc", "fn()", 'we"ird', "ké",
    ])
    def test_kind_not_shaped_like_a_kind(self, ast_grep: FakeAstGrep, kind: str) -> None:
        result = _kinds([_ast_entry("q", "a/b.py", kind)])
        assert [(i["ast_node_type"], i["reason"]) for i in result["node_kinds"]] == [
            (kind, mod.NODE_KIND_INVALID)]
        assert result["summary"]["node_kinds_checked"] == 1
        assert ast_grep.calls == []


class TestNodeKindAstGrepCalls:
    def test_call_shape(self, ast_grep: FakeAstGrep) -> None:
        _kinds([_ast_entry("q", "a/b.py", "function_definition")])
        assert ast_grep.asked(calibration=True) == [
            ("python", mod.BOGUS_NODE_KIND), ("python", "function_definition")]
        for cmd, kwargs in ast_grep.calls:
            folder = kwargs["cwd"]
            assert cmd[:3] == ["/opt/bin/ast-grep", "scan", "--config"]
            assert cmd[3] == str(Path(folder) / "sgconfig.yml")
            assert cmd[4] == "--inline-rules" and cmd[6:] == ["--stdin"]
            assert kwargs["input"] == ""
            assert kwargs["timeout"] == mod.NODE_KIND_TIMEOUT_SEC
            assert kwargs["check"] is False
        assert json.loads(ast_grep.calls[1][0][5]) == {
            "id": "skf-node-kind", "language": "python", "rule": {"kind": "function_definition"}}
        assert ast_grep.folder_files == [["sgconfig.yml"], ["sgconfig.yml"]]
        assert ast_grep.configs == [mod.MINIMAL_SGCONFIG] * 2

    def test_each_language_is_asked_its_own_kinds(self, ast_grep: FakeAstGrep) -> None:
        entries = [
            _ast_entry("a", "x.py", "export_statement"),
            _ast_entry("b", "x.ts", "export_statement"),
            _ast_entry("c", "x.mjs", "export_statement"),
            _ast_entry("d", "x.rs", "function_item"),
            _ast_entry("e", "x.go", "function_declaration"),
            _ast_entry("f", "x.go", "function_item"),
            _ast_entry("g", "X.java", "method_declaration"),
        ]
        result = _kinds(entries)
        assert [(i["export_name"], i["language"]) for i in result["node_kinds"]] == [
            ("a", "python"), ("f", "go")]
        assert len(ast_grep.asked()) == 7

    def test_ast_bridge_checked_other_methods_not(self, ast_grep: FakeAstGrep) -> None:
        entries = [
            _ast_entry("bridge", "x.py", "import_alias", method="ast_bridge"),
            _ast_entry("cased", "x.py", "import_alias", method="Ast-Grep"),
            _ast_entry("stack", "x.py", "import_alias", method="source_reading"),
            dict(_ast_entry("listy", "x.py", "import_alias"), extraction_method=["ast-grep"]),
        ]
        result = _kinds(entries)
        assert [i["export_name"] for i in result["node_kinds"]] == ["bridge"]

    def test_names_indexes_and_order(self, ast_grep: FakeAstGrep) -> None:
        entries = [
            _ast_entry("num", "x.py", 7),
            {"source_file": "z.py", "extraction_method": "ast-grep", "ast_node_type": "bogus"},
            _ast_entry("b", "a.py", "bogus"),
            "not-a-dict",
            _ast_entry("a", "b.py", "bogus", line=9),
            _ast_entry("a", "b.py", "bogus", line=3),
        ]
        result = _kinds(entries)
        assert [(i["export_name"], i["source_file"], i["entry_index"], i["source_line"])
                for i in result["node_kinds"]] == [
            (None, "z.py", 1, None), ("a", "b.py", 4, 9), ("a", "b.py", 5, 3), ("b", "a.py", 2, 1)]
        assert ast_grep.asked() == [("python", "bogus")]

    def test_other_failures_are_listed_unchecked(self, monkeypatch: pytest.MonkeyPatch) -> None:
        for answer in (
            SimpleNamespace(returncode=2, stdout="", stderr="error: unexpected argument '--stdin' found\n"),
            SimpleNamespace(returncode=8, stdout="", stderr="Error: Cannot parse configuration\n"),
            FileNotFoundError("gone"),
        ):
            fake = _use(monkeypatch, FakeAstGrep({"function_definition": answer}))
            result = _kinds([_ast_entry("a", "x.py", "function_definition", line=5),
                             _ast_entry("b", "y.py", "function_definition"),
                             _ast_entry("e", "y.py", "ERROR")])
            assert [i["reason"] for i in result["node_kinds"]] == [mod.NODE_KIND_ERROR]
            assert [(i["export_name"], i["source_line"], i["reason"])
                    for i in result["node_kinds_unchecked"]] == [
                ("a", 5, mod.UNCHECKED_AST_GREP_ERROR), ("b", 1, mod.UNCHECKED_AST_GREP_ERROR)]
            assert result["summary"]["node_kind_check_errors"] == 2
            assert result["summary"]["node_kinds_checked"] == 1
            assert fake.asked() == [("python", "function_definition")]

    def test_first_timeout_stops_asking(self, monkeypatch: pytest.MonkeyPatch) -> None:
        timeout = subprocess.TimeoutExpired(cmd="ast-grep", timeout=1)
        fake = _use(monkeypatch, FakeAstGrep({"class_definition": timeout}))
        result = _kinds([_ast_entry("a", "x.py", "class_definition"),
                         _ast_entry("b", "x.py", "function_definition"),
                         _ast_entry("c", "x.py", "zzz_bogus")])
        # pairs are asked in sorted order: class_definition first
        assert fake.asked() == [("python", "class_definition")]
        assert {i["export_name"]: i["reason"] for i in result["node_kinds_unchecked"]} == {
            "a": mod.UNCHECKED_TIMEOUT, "b": mod.UNCHECKED_TIMEOUT, "c": mod.UNCHECKED_TIMEOUT}
        assert result["node_kinds"] == []
        assert result["summary"]["node_kind_check"] == "checked"

    def test_temp_folder_error(self, monkeypatch: pytest.MonkeyPatch) -> None:
        fake = _use(monkeypatch, FakeAstGrep())

        def no_folder(*_args: object, **_kwargs: object) -> None:
            raise PermissionError("no temp folder")

        monkeypatch.setattr(mod.tempfile, "TemporaryDirectory", no_folder)
        result = _kinds([_ast_entry("a", "x.py", "import_alias"),
                         _ast_entry("e", "x.py", "ERROR")])
        assert [i["reason"] for i in result["node_kinds"]] == [mod.NODE_KIND_ERROR]
        assert [(i["export_name"], i["reason"]) for i in result["node_kinds_unchecked"]] == [
            ("a", mod.UNCHECKED_TEMP_FOLDER)]
        assert result["summary"]["node_kind_check"] == "checked"
        assert fake.calls == []

    def test_config_write_error(self, monkeypatch: pytest.MonkeyPatch) -> None:
        fake = _use(monkeypatch, FakeAstGrep())
        real_open = open

        def failing_open(path, *args, **kwargs):
            if str(path).endswith("sgconfig.yml"):
                raise OSError("read-only")
            return real_open(path, *args, **kwargs)

        monkeypatch.setattr("builtins.open", failing_open)
        result = _kinds([_ast_entry("a", "x.py", "import_alias")])
        assert [i["reason"] for i in result["node_kinds_unchecked"]] == [mod.UNCHECKED_TEMP_FOLDER]
        assert fake.calls == []

    @pytest.mark.parametrize("answer", [
        SimpleNamespace(returncode=0, stdout="", stderr=""),
        SimpleNamespace(returncode=8, stdout="", stderr="Error: Cannot parse configuration\n"),
        subprocess.TimeoutExpired(cmd="ast-grep", timeout=1),
    ], ids=["accepts-anything", "other-error", "timeout"])
    def test_unrecognized_ast_grep_flags_nothing(self, monkeypatch: pytest.MonkeyPatch, answer) -> None:
        fake = _use(monkeypatch, FakeAstGrep({mod.BOGUS_NODE_KIND: answer}))
        result = _kinds([_ast_entry("a", "x.py", "import_alias"),
                         _ast_entry("e", "x.py", "ERROR")])
        assert result["summary"]["node_kind_check"] == "skipped-unrecognized-ast-grep"
        assert [i["reason"] for i in result["node_kinds"]] == [mod.NODE_KIND_ERROR]
        assert result["node_kinds_unchecked"] == []
        assert fake.asked(calibration=True) == [("python", mod.BOGUS_NODE_KIND)]

    def test_findings_join_other_findings(self, ast_grep: FakeAstGrep) -> None:
        result = mod.verify({"exports": ["gone"]},
                            {"entries": [_ast_entry("add", "x.py", "import_alias")]}, None, None, True)
        assert result["missing"] == ["gone"] and result["orphaned"] == ["add"]
        assert result["node_kinds"][0]["reason"] == mod.NODE_KIND_INVALID
        assert result["status"] == "findings"
        assert list(result) == ["status", "missing", "orphaned", "stale", "citations",
                                "node_kinds", "node_kinds_unchecked", "summary"]


class TestNodeKindHelpers:
    def test_extension_mapping(self) -> None:
        expected = {
            "a.py": "python", "a.pyi": "python", "a.ts": "typescript", "a.mts": "typescript",
            "a.cts": "typescript", "a.tsx": "tsx", "a.js": "javascript", "a.jsx": "javascript",
            "a.mjs": "javascript", "a.cjs": "javascript", "a.rs": "rust", "a.go": "go",
            "A.java": "java", "a.kt": "kotlin", "a.kts": "kotlin", "a.cs": "csharp",
            "a.rb": "ruby", "a.swift": "swift", "a.php": "php",
            "./src/A.PY": "python", "src\\win\\x.Tsx": "tsx",
            "a.scala": None, "a.d.ts.map": None, "Makefile": None, "": None, "  ": None,
        }
        for path, language in expected.items():
            assert mod.ast_grep_language(path) == language, path
        assert mod.ast_grep_language(None) is None
        assert mod.ast_grep_language(3) is None

    def test_cwd_shim_reads_as_missing(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.chdir(tmp_path)
        monkeypatch.setattr(mod.shutil, "which", lambda name: str(tmp_path / "ast-grep.cmd"))
        fake = FakeAstGrep()
        monkeypatch.setattr(mod.subprocess, "run", fake)
        result = _kinds([_ast_entry("a", "x.py", "import_alias")])
        assert result["summary"]["node_kind_check"] == "skipped-no-ast-grep"
        assert fake.calls == []

    def test_cwd_guard_code_matches_merge_helper(self) -> None:
        def body(path: Path) -> str:
            tree = ast.parse(path.read_text(encoding="utf-8"))
            (fn,) = [n for n in tree.body if isinstance(n, ast.FunctionDef)
                     and n.name == "_resolve_outside_cwd"]
            fn = copy.deepcopy(fn)
            fn.body = fn.body[1:]  # drop the docstring
            return ast.dump(fn)

        assert body(SCRIPT_PATH) == body(MERGE_CCC)

    def test_parser_flag(self) -> None:
        args = mod._build_parser().parse_args(
            ["verify", "--metadata", "m", "--provenance", "p", "--check-node-kinds"])
        assert args.check_node_kinds is True
        args = mod._build_parser().parse_args(["verify", "--metadata", "m", "--provenance", "p"])
        assert args.check_node_kinds is False

    def test_pinned_version_is_read_from_package_json(self) -> None:
        assert re.fullmatch(r"\d+\.\d+\.\d+", _pinned_ast_grep_version())


AST_GREP = _pinned_ast_grep()


@pytest.mark.skipif(AST_GREP is None, reason="no ast-grep of the version package.json pins on PATH")
class TestNodeKindsRealAstGrep:
    """The answers the helper reads, from the pinned ast-grep on PATH."""

    def _folder(self, tmp_path: Path) -> str:
        (tmp_path / "sgconfig.yml").write_text(mod.MINIMAL_SGCONFIG, encoding="utf-8")
        return str(tmp_path)

    def test_judges_real_kinds(self, tmp_path: Path) -> None:
        folder = self._folder(tmp_path)
        judge = mod.ast_grep_judges_kind
        cases = {
            ("python", "function_definition"): "valid",
            ("python", mod.BOGUS_NODE_KIND): "invalid",
            ("python", "async_function_definition"): "invalid",
            ("python", "import_alias"): "invalid",
            ("typescript", "export_statement"): "valid",
            ("typescript", "function_definition"): "invalid",
            ("tsx", "call_expression"): "valid",
            ("go", "function_declaration"): "valid",
            ("rust", "function_item"): "valid",
            ("javascript", "export_statement"): "valid",
            ("java", "method_declaration"): "valid",
            ("kotlin", "function_declaration"): "valid",
            ("csharp", "method_declaration"): "valid",
            ("ruby", "method"): "valid",
            ("swift", "function_declaration"): "valid",
            ("php", "function_definition"): "valid",
        }
        for (language, kind), verdict in cases.items():
            assert judge(AST_GREP, language, kind, folder) == verdict, (language, kind)

    def test_every_mapped_language_rejects_the_bogus_kind(self, tmp_path: Path) -> None:
        folder = self._folder(tmp_path)
        for language in sorted(set(mod.AST_GREP_LANGUAGES.values())):
            assert mod.ast_grep_judges_kind(AST_GREP, language, mod.BOGUS_NODE_KIND, folder) == "invalid"

    def test_cli_with_broken_sgconfig_above_cwd_and_temp(self, tmp_path: Path) -> None:
        # A broken sgconfig.yml in an ancestor of both the working folder and
        # the temporary folder: without --config, every ast-grep call exits 8.
        (tmp_path / "sgconfig.yml").write_text("bogus: [\n", encoding="utf-8")
        work = tmp_path / "work"
        temp = tmp_path / "temp"
        work.mkdir()
        temp.mkdir()
        entries = [_ast_entry("add", "cognee/x.py", "async_function_definition"),
                   _ast_entry("search", "cognee/y.py", "function_definition")]
        meta = _write_json(work / "metadata.json", {"exports": ["add", "search"]})
        prov = _write_json(work / "provenance-map.json", {"entries": entries})
        env = dict(os.environ, TMPDIR=str(temp), TEMP=str(temp), TMP=str(temp))
        result = subprocess.run(
            [sys.executable, str(SCRIPT_PATH), "verify", "--metadata", str(meta),
             "--provenance", str(prov), "--check-node-kinds"],
            capture_output=True, text=True, check=False, cwd=work, env=env,
        )
        assert result.returncode == 1, result.stderr
        payload = json.loads(result.stdout)
        assert payload["summary"]["node_kind_check"] == "checked"
        assert [(i["export_name"], i["reason"]) for i in payload["node_kinds"]] == [
            ("add", mod.NODE_KIND_INVALID)]
        assert payload["node_kinds_unchecked"] == []
        assert payload["summary"]["node_kinds_checked"] == 2


# --------------------------------------------------------------------------
# Definition shapes the recipes cite (#560)
# --------------------------------------------------------------------------

# The repro in #560: each line is the one the recipes cite for its name.
SHAPES_TS = """\
export const a1 = 1, B2 = () => 2;
export { "str-name" as strAlias, four as "quoted-out" } from "./m";
export * as "strNs" from "./s";
export function
  Multi() {}
@dec export class H {}
export @sealed class Inner {}
"""
# Prettier 3.8's layout of declarator lists: a declarator with an
# initializer goes on a line of its own, and a long one breaks inside its
# brackets (type arguments included), after its `=` or before a `?`, `:`,
# `.` or `|`. The local `B2` below is dropped: a later declarator takes the
# column of its statement's line.
PRETTIER_TS = """\
export const a1 = 1,
  B2 = () => 2;
export const handler = (a: number) => {
    return a + 1;
  },
  Next = 2;
export const first = someVeryLongFunctionCall(
    argumentOne,
    argumentTwo,
    argumentThree,
  ),
  Short = 2;
export const cond = someCondition
    ? someVeryLongConsequentExpression
    : someVeryLongAlternateExpression,
  After = 3;
export const sum =
    someVeryLongOperandNumberOne + someVeryLongOperandNumberTwo + three,
  Later = 1;
export const chain = someObject
    .someVeryLongMethodName()
    .anotherVeryLongMethodName()
    .third(),
  NextOne = 2;
export const typed: Record<string, number> = { alpha: 1 },
  Typed2: Map<string, number> = new Map();
export const prevVal = previousValueFromTheStore as
    | FieldState<
        TParentDataTypeName,
        TFieldNameType,
        TFieldDataType,
        TOnMountHandlerType
      >
    | undefined,
  AfterCast = 2;
export const handlers: Record<
    SomeVeryLongKeyTypeName,
    SomeVeryLongHandlerTypeName<WithArgument>
  > = {},
  AfterRecord = 1;
function outer() {
  const B2 = 3;
}
"""


class TestDefinitionShapes:
    def test_issue_repro(self, tmp_path: Path) -> None:
        src = tmp_path / "src"
        _write_text(src, "shapes.ts", SHAPES_TS)
        _write_text(src, "split.py", "def \\\n    spaced():\n    pass\n")
        cases = [
            ("shapes.ts", 1, "B2"), ("shapes.ts", 2, "strAlias"),
            ("shapes.ts", 2, "quoted-out"), ("shapes.ts", 3, "strNs"),
            ("shapes.ts", 5, "Multi"), ("shapes.ts", 6, "H"),
            ("shapes.ts", 7, "Inner"), ("split.py", 2, "spaced"),
        ]
        for rel, line, name in cases:
            assert mod.find_definition_lines(rel, name, src) == [line], (rel, name)

    def test_later_declarators(self, tmp_path: Path) -> None:
        text = ("export const a1 = 1, B2 = () => 2;\n"
                "export let x, Y;\n"
                "export var p = f(1, 2), Q: number = 3;\n"
                "export const { de } = obj, AfterDestr = 3;\n"
                "export declare const amb: number, Other!: string;\n"
                'export const s = "a, b", T = `c, ${d}`, U = [1, 2];\n'
                "const local = 1, Hidden = 2;\n"
                "export const half = total / 2, R = total / 4;\n"
                "export const m = new Map<string, number>(), S = 1;\n"
                "export const FLAG = 1 << 3, MASK = FLAG << 1;\n")
        cases = {"a1": [1], "B2": [1], "x": [2], "Y": [2], "Q": [3],
                 "de": [4], "obj": [], "AfterDestr": [4], "Other": [5], "T": [6], "U": [6],
                 "Hidden": [7], "R": [8], "S": [9], "MASK": [10], "number": []}
        for name, lines in cases.items():
            assert _ts_lines(tmp_path, "d.ts", text, name) == lines, name

    def test_declarator_line_negatives(self, tmp_path: Path) -> None:
        # the name inside a string, a comment, a destructuring default (the
        # pattern's own name `g` is declared), a call's arguments, an
        # array, a regular expression, a generic arrow function's type
        # parameters, JSX or type arguments: none of them declares it
        text = ('export const a = "B, C = 1", d = 2;\n'
                "export const e = 1, /* B = 2 */ f = 3; // , C = 4\n"
                "export const { g = B } = obj;\n"
                "export const h = call(x, B = 2), i = [C, 1];\n"
                "export const j = `${B}, C = 1`, k = 1;\n"
                "export const l = 1; const m = 2, C = 3;\n"
                "export const n = <T, U = string>(a: T) => a;\n"
                "export const re = /[/,]x, B = 1/g, o = 2;\n"
                "export const el = <A>x, B = 2</A>;\n"
                "export let q = this.get<A, B, C>(hash), p = 1;\n"
                "export const s: Handler<A, U, C> = h, t = 2;\n")
        for name in ("B", "C", "U"):
            assert _ts_lines(tmp_path, "n.ts", text, name) == [], name
        cases = {"d": [1], "f": [2], "g": [3], "i": [4], "k": [5], "n": [7], "o": [8],
                 "el": [9], "p": [10], "t": [11]}
        for name, lines in cases.items():
            assert _ts_lines(tmp_path, "n.ts", text, name) == lines, name

    def test_prettier_declarator_lists(self, tmp_path: Path) -> None:
        # the recipes cite each later declarator's own line
        cases = {"a1": [1], "B2": [2], "handler": [3], "Next": [6], "first": [7],
                 "Short": [12], "cond": [13], "After": [16], "sum": [17],
                 "Later": [19], "chain": [20], "NextOne": [24], "typed": [25],
                 "Typed2": [26], "prevVal": [27], "AfterCast": [35],
                 "handlers": [36], "AfterRecord": [40]}
        for name, lines in cases.items():
            assert _ts_lines(tmp_path, "p.ts", PRETTIER_TS, name) == lines, name
        # what finishes a declarator declares nothing, a type argument
        # alone on its line included
        for name in ("argumentOne", "someCondition", "someVeryLongConsequentExpression",
                     "three", "someObject", "alpha", "number", "TParentDataTypeName",
                     "TFieldNameType", "SomeVeryLongKeyTypeName", "WithArgument"):
            assert _ts_lines(tmp_path, "p.ts", PRETTIER_TS, name) == [], name
        assert _verify_one(tmp_path, "p.ts", PRETTIER_TS, "B2", 2)["stale"] == []

    def test_split_keyword_list_over_several_lines(self, tmp_path: Path) -> None:
        text = ("export const\n"   # 1
                "  e = 1,\n"       # 2
                "  F = 2;\n"       # 3
                "export\n"         # 4
                "let\n"            # 5
                "  g,\n"           # 6
                "  H;\n"           # 7
                "export var\n"     # 8
                "  i =\n"          # 9
                "    j,\n"         # 10
                "  K = 3;\n")      # 11
        cases = {"e": [2], "F": [3], "g": [6], "H": [7], "i": [9], "j": [], "K": [11]}
        for name, lines in cases.items():
            assert _ts_lines(tmp_path, "s.ts", text, name) == lines, name

    def test_later_declarator_after_a_multi_line_arrow(self, tmp_path: Path) -> None:
        # every line of the initializer still goes through the other rules:
        # a local, a list nested in it (at its own column), a method
        text = ("export const handler = async (request: Request) => {\n"  # 1
                "    const inner = 1,\n"                                   # 2
                "      nested = 2;\n"                                      # 3
                "    return [inner, nested].map((n) => n * 2);\n"          # 4
                "  },\n"                                                   # 5
                "  Next = 2;\n"                                            # 6
                "export const api = {\n"                                   # 7
                "    get(url: string) {\n"                                 # 8
                "      return url;\n"                                      # 9
                "    },\n"                                                 # 10
                "  },\n"                                                   # 11
                "  Other = 1;\n")                                          # 12
        cases = {"handler": [1], "inner": [2], "nested": [3], "Next": [6], "api": [7],
                 "api.get": [8], "Other": [12], "request": [], "n": [], "url": []}
        for name, lines in cases.items():
            assert _ts_lines(tmp_path, "a.ts", text, name) == lines, name

    def test_a_list_ends_where_its_statement_does(self, tmp_path: Path) -> None:
        text = ("export const a = 1\n"   # 1  no `;`, and the next line starts
                "foo(x), B = 2\n"        # 2  a statement of its own
                "export const c = 1;\n"  # 3
                "  D = 2,\n"             # 4
                "  E = 3;\n"             # 5
                "export const f = x\n"   # 6  a comma put first goes on
                "  , G = 3;\n"           # 7
                "export const q = `\n"   # 8  a template literal over several
                "  H = 1,\n"             # 9  lines is not followed
                "`;\n")                  # 10
        cases = {"B": [], "D": [], "E": [], "G": [7], "H": []}
        for name, lines in cases.items():
            assert _ts_lines(tmp_path, "e.ts", text, name) == lines, name

    def test_const_enum_is_not_a_declarator_list(self, tmp_path: Path) -> None:
        text = "export const enum Dir { Up, Down }\n"
        assert _ts_lines(tmp_path, "e.ts", text, "Dir") == [1]
        assert _ts_lines(tmp_path, "e.ts", text, "Down") == []

    def test_quoted_export_names(self, tmp_path: Path) -> None:
        text = ("export {\n"
                "  one,\n"
                '  "str-name" as strAlias,\n'
                '  four as "quoted-out",\n'
                "  'single' as 'also-quoted',\n"
                '  "bare-string",\n'
                '} from "./multi";\n'
                "export * as \"strNs\" from './s';\n"
                "export * as 'sq' from \"./t\";\n"
                'export { x as "a,b", y };\n')
        cases = {"one": [2], "strAlias": [3], "quoted-out": [4],
                 "also-quoted": [5], "bare-string": [6], "strNs": [8],
                 "sq": [9], "a,b": [10], "y": [10]}
        for name, lines in cases.items():
            assert _ts_lines(tmp_path, "q.ts", text, name) == lines, name
        # the name before `as` is not exposed
        for name in ("str-name", "four", "single", "x"):
            assert _ts_lines(tmp_path, "q.ts", text, name) == [], name

    def test_name_on_the_line_after_its_keyword(self, tmp_path: Path) -> None:
        text = ("export function\n"        # 1
                "  Multi<P>(p: P) {}\n"    # 2
                "export interface\n"       # 3
                "  MultiLineProps\n"       # 4
                "  extends A {}\n"         # 5
                "export\n"                 # 6
                "const\n"                  # 7
                "  Spread =\n"             # 8
                "  1;\n"                   # 9
                "export default class\n"   # 10
                "  Deferred {}\n"          # 11
                "export async function*\n"  # 12
                "  gen() {}\n"             # 13
                "export const\n"           # 14
                "  first = 1, Second = 2;\n"  # 15
                "export type\n"            # 16
                "export const Z = 1;\n")   # 17
        cases = {"Multi": [2], "MultiLineProps": [4], "Spread": [8],
                 "Deferred": [11], "gen": [13], "first": [15],
                 "Second": [15], "Z": [17]}
        for name, lines in cases.items():
            assert _ts_lines(tmp_path, "s.ts", text, name) == lines, name

    def test_split_name_negatives(self, tmp_path: Path) -> None:
        # `default` is not a declaration keyword, and the name must be on
        # the very next line
        text = ("export default\n"
                "  C\n"
                "export function\n"
                "\n"
                "  Late() {}\n")
        assert _ts_lines(tmp_path, "n.ts", text, "C") == []
        assert _ts_lines(tmp_path, "n.ts", text, "Late") == []

    def test_split_name_takes_the_keyword_line_column(self, tmp_path: Path) -> None:
        # the name line is indented, but its statement starts at column 0,
        # so a local of the same name is still dropped
        text = ("function outer() {\n"
                "  const Multi = 1;\n"
                "}\n"
                "export function\n"
                "  Multi() {}\n")
        assert _ts_lines(tmp_path, "c.ts", text, "Multi") == [5]

    def test_decorators(self, tmp_path: Path) -> None:
        text = ("@dec export class H {}\n"
                "export @sealed class Inner {}\n"
                "@a.b() @c export default class D {}\n"
                "export @x.y({ z: 1 }) abstract class E {}\n"
                "@Inject(Foo) export class Bar {}\n"
                "@a.b(Baz, { k: Qux(1) }) export class Quux {}\n")
        cases = {"H": [1], "Inner": [2], "D": [3], "E": [4], "Bar": [5],
                 "Quux": [6]}
        for name, lines in cases.items():
            assert _ts_lines(tmp_path, "d.ts", text, name) == lines, name
        # a decorator's argument is not declared
        for name in ("Foo", "Baz", "Qux", "dec", "sealed"):
            assert _ts_lines(tmp_path, "d.ts", text, name) == [], name

    @pytest.mark.parametrize("text, line", [
        ("import { storybookTest } from './test';\nexport default storybookTest;\n", 2),
        ("export default async function postinstall() {}\n", 1),
        ("export default function () {}\n", 1),
        ("export default class {}\n", 1),
        ("export default class Foo {}\n", 1),
        ("export default interface Props {}\n", 1),
        ("const a = 1;\nexport default {\n  a,\n  b: 2,\n};\n", 2),
        ("export default () => 1;\n", 1),
        ("export default\n  storybookTest;\n", 1),
        ("@dec export default class D {}\n", 1),
    ], ids=["identifier", "async-function", "anonymous-function", "anonymous-class", "named-class", "interface",
            "object-over-lines", "arrow", "value-on-the-next-line", "decorated"])
    def test_export_default_defines_default(self, tmp_path: Path, text: str, line: int) -> None:
        # #929: the export named `default`, as SKF's extraction records a default export
        assert _ts_lines(tmp_path, "a.ts", text, "default") == [line]
        # and with imports left out, as classify-stale reads it
        assert mod.declared_line("a.ts", "default", tmp_path / "src", module_fallback=False) == line

    @pytest.mark.parametrize("text", [
        "declare module 'm' {\n  export default foo;\n}\n",
        "// export default foo\n",
        "/* export default foo */\n",
        "module.exports = foo;\n",
        "switch (x) {\ndefault:\n  break;\n}\n",
        "export defaultish = 1\n",
    ], ids=["indented-in-declare-module", "line-comment", "block-comment", "module-exports", "switch-default",
            "longer-word"])
    def test_export_default_negatives_for_default(self, tmp_path: Path, text: str) -> None:
        assert _ts_lines(tmp_path, "n.ts", text, "default") == []
        assert mod.declared_line("n.ts", "default", tmp_path / "src", module_fallback=False) is None

    def test_export_default_keeps_the_other_names(self, tmp_path: Path) -> None:
        # `export default foo` still defines the local `foo`, and is still no declaration of it
        assert _ts_lines(tmp_path, "k.ts", "export default foo;\n", "foo") == [1]
        assert mod.declared_line("k.ts", "foo", tmp_path / "src", module_fallback=False) is None
        # `exports.default =` defines `default` as it did, through the `exports.NAME =` rule
        assert _ts_lines(tmp_path, "c.js", "const API = {};\nexports.default = API;\n", "default") == [2]
        # a dotted `X.default` gains nothing: its class member alone
        text = "export default class X {\n  default() {}\n}\n"
        assert _ts_lines(tmp_path, "x.ts", text, "X.default") == [2]

    def test_export_default_at_a_wrong_line_gets_that_line(self, tmp_path: Path) -> None:
        text = "import { storybookTest } from './test';\nexport default storybookTest;\n"
        assert _verify_one(tmp_path / "right", "a.ts", text, "default", 2)["stale"] == []
        (item,) = _verify_one(tmp_path / "wrong", "a.ts", text, "default", 1)["stale"]
        assert item["reason"] == mod.STALE_LINE_NOT_DEFINITION
        assert item["definition_lines"] == [2]

    def test_python_split_def_and_class(self, tmp_path: Path) -> None:
        text = ("def \\\n"                  # 1
                "    spaced (a,\n"          # 2
                "            b): pass\n"    # 3
                "class \\\n"                # 4
                "  Split:\n"                # 5
                "    pass\n"                # 6
                "async def \\\n"            # 7
                "    later(): pass\n"       # 8
                '"""\n'                     # 9
                "def \\\n"                  # 10
                "    in_doc(): pass\n"      # 11
                '"""\n')                    # 12
        src = tmp_path / "src"
        _write_text(src, "s.py", text)
        cases = {"spaced": [2], "Split": [5], "later": [8], "in_doc": []}
        for name, lines in cases.items():
            assert mod.find_definition_lines("s.py", name, src) == lines, name

    def test_split_def_recorded_at_the_keyword_line(self, tmp_path: Path) -> None:
        result = _verify_one(tmp_path, "s.py", "def \\\n    spaced(): pass\n", "spaced", 1)
        (item,) = result["stale"]
        assert item["reason"] == mod.STALE_LINE_NOT_DEFINITION
        assert item["definition_lines"] == [2]


# --------------------------------------------------------------------------
# Destructured bindings (#785, #806) and @overload groups (#782)
# --------------------------------------------------------------------------

# storybook/test's `testing-library.ts`, in a `lib/` folder the lookup reads.
TESTING_LIBRARY_TS = """\
import * as domTestingLibrary from '@testing-library/dom';
import _userEvent from '@testing-library/user-event';
import { instrument } from 'storybook/internal/instrumenter';
import type { UserEvent } from './user-event';

type TestingLibraryDom = typeof domTestingLibrary;

const testingLibrary = instrument(
  { ...domTestingLibrary },
  {
    intercept: (method, path) =>
      path[0] === 'fireEvent' || method.startsWith('find') || method.startsWith('waitFor'),
  }
) as TestingLibraryDom;

/** The queries, `screen` and the event helpers, each instrumented. */
export const {
  buildQueries,
  configure,
  fireEvent,
  screen,
  waitFor,
  within,
  prettyDOM,
} = testingLibrary;

export const { userEvent }: { userEvent: UserEvent['setup'] } = instrument(
  { userEvent: _userEvent.setup() },
  { intercept: true }
);
"""
# Line numbers in TESTING_LIBRARY_TS.
TL_PATTERN_OPEN = 17
TL_LINES = {"buildQueries": 18, "configure": 19, "fireEvent": 20, "screen": 21, "waitFor": 22,
            "within": 23, "prettyDOM": 24, "userEvent": 27}


class TestDestructuredBindings:
    def test_a_multi_line_pattern_binds_each_name_on_its_line(self, tmp_path: Path) -> None:
        text = ("export const {\n"   # 1
                "  fireEvent,\n"     # 2
                "  within,\n"        # 3
                "} = lib;\n")        # 4
        cases = {"fireEvent": [2], "within": [3], "lib": []}
        for name, lines in cases.items():
            assert _ts_lines(tmp_path, "t.ts", text, name) == lines, name
        assert _verify_one(tmp_path, "t.ts", text, "within", 3)["stale"] == []
        (item,) = _verify_one(tmp_path, "t.ts", text, "within", 1)["stale"]
        assert (item["reason"], item["definition_lines"]) == (mod.STALE_LINE_NOT_DEFINITION, [3])

    def test_the_type_annotation_after_the_pattern_binds_nothing(self, tmp_path: Path) -> None:
        text = "export const { userEvent }: { userEvent: T; setup: S } = f(x);\n"
        cases = {"userEvent": [1], "setup": [], "T": [], "S": [], "f": [], "x": []}
        for name, lines in cases.items():
            assert _ts_lines(tmp_path, "a.ts", text, name) == lines, name

    def test_every_binding_shape(self, tmp_path: Path) -> None:
        text = ("export const { a: alias } = o1;\n"                           # 1
                "export const { b = 2, c = DEFAULT_C } = o2;\n"               # 2
                "export let { ...rest } = o3;\n"                              # 3
                "export var [first, , third = 3, ...others] = list;\n"        # 4
                "export const { n: { deep }, l: [elem] } = o4;\n"             # 5
                "export const { 0: zero, 'q-r': quoted, f = () => 1 } = o5;\n"  # 6
                "const [[inner] = [], { tail } = {}] = o6;\n")                # 7
        cases = {"alias": [1], "b": [2], "c": [2], "rest": [3], "first": [4], "third": [4],
                 "others": [4], "deep": [5], "elem": [5], "zero": [6], "quoted": [6], "f": [6],
                 "inner": [7], "tail": [7]}
        for name, lines in cases.items():
            assert _ts_lines(tmp_path, "s.ts", text, name) == lines, name
        # a renamed key, a nested pattern's key, a number or string key, a
        # default value and the value bound
        for name in ("a", "n", "l", "q-r", "DEFAULT_C", "list", "o4"):
            assert _ts_lines(tmp_path, "s.ts", text, name) == [], name

    def test_strings_and_computed_keys(self, tmp_path: Path) -> None:
        text = ('export const { x = "}, fake", y = `], ${fake2}` } = o;\n'
                "export const { [k]: comp, [`${k2}`]: comp2 } = o;\n")
        cases = {"x": [1], "y": [1], "comp": [2], "comp2": [2]}
        for name, lines in cases.items():
            assert _ts_lines(tmp_path, "c.ts", text, name) == lines, name
        for name in ("fake", "fake2", "k", "k2"):
            assert _ts_lines(tmp_path, "c.ts", text, name) == [], name

    def test_a_name_in_a_comment_inside_the_pattern_binds_nothing(self, tmp_path: Path) -> None:
        text = ("export const {\n"
                "  // ghost,\n"
                "  real, /* phantom, */\n"
                "} = o;\n")
        assert _ts_lines(tmp_path, "m.ts", text, "real") == [3]
        for name in ("ghost", "phantom"):
            assert _ts_lines(tmp_path, "m.ts", text, name) == [], name

    @pytest.mark.parametrize("text, line, declared", [
        ("export const { X } = require('./m');\n", 1, False),
        ("export const { X } = await import('./m');\n", 1, False),
        ("const { X }: Mod =\n  require('./m');\n", 1, False),
        ("export const {\n  X,\n} = require('./m');\n", 2, False),
        ("export const { X }: { X: () => void } = require('./m');\n", 1, False),
        ("export const [X] = make();\n", 1, True),
        ("export const { X } = make();\n", 1, True),
    ], ids=["require", "await-import", "annotated-line-broken-require", "multi-line-require",
            "arrow-typed-require", "array-make", "object-make"])
    def test_an_import_value_is_no_declaration(
        self, tmp_path: Path, capsys, text: str, line: int, declared: bool
    ) -> None:
        rel = "pkg/m.mjs"
        files = {**PKG, rel: text}
        assert _defined_at(tmp_path, capsys, files, ["X"], [MAIN_ENTRY, TS_ENTRY]) == {
            "X": f"{rel}:{line}" if declared else None}
        # verify and definition-lines keep the import-valued binding
        src = tmp_path / "src"
        assert mod.find_definition_lines(rel, "X", src) == [line]
        assert mod.definition_lines_report(rel, "X", src, line)["line_is_definition"] is True
        entry = {"export_name": "X", "source_file": rel, "source_line": line}
        assert mod.verify({"exports": ["X"]}, {"entries": [entry]}, src)["stale"] == []

    def test_a_local_shadow_is_dropped(self, tmp_path: Path) -> None:
        text = ("export const { x } = obj;\n"     # 1
                "function f(props) {\n"           # 2
                "  const { x } = props;\n"        # 3
                "  const {\n"                     # 4
                "    y,\n"                        # 5
                "  } = props;\n"                  # 6
                "  const z = 1;\n"                # 7
                "}\n"                             # 8
                "export const {\n"                # 9
                "  z,\n"                          # 10
                "} = obj;\n")                     # 11
        # the name's line takes its statement's column, so `z` on line 10
        # outranks the local on line 7
        cases = {"x": [1], "y": [5], "z": [10]}
        for name, lines in cases.items():
            assert _ts_lines(tmp_path, "l.ts", text, name) == lines, name

    def test_what_binds_nothing(self, tmp_path: Path) -> None:
        # an unclosed pattern, a pattern as a later declarator and one after
        # a split keyword are not covered
        text = ("export const { kept } = o;\n"     # 1
                "export const a = 1, { later } = c;\n"  # 2
                "export const\n"                   # 3
                "  { split } = c;\n"               # 4
                "export const { open,\n"           # 5
                "  more\n")                        # 6
        assert _ts_lines(tmp_path, "u.ts", text, "kept") == [1]
        for name in ("later", "split", "open", "more"):
            assert _ts_lines(tmp_path, "u.ts", text, name) == [], name
        assert mod._js_pattern_bindings("{ a, b: [c", 0) == ([], None)
        assert mod._js_pattern_bindings('{ a = "}', 0) == ([], None)
        assert mod._js_pattern_bindings("{ a ]", 0) == ([], None)
        assert mod._js_pattern_bindings("x = { a }", 0) == ([], None)

    def test_classify_stale_finds_each_destructured_export(self, tmp_path: Path, capsys) -> None:
        # storybook/test's shape (#785): no destructured name is fabricated,
        # and verify finds every entry at its definition line (#806)
        rel = "lib/testing-library.ts"
        entries = [{"export_name": name, "source_file": rel, "source_line": line}
                   for name, line in TL_LINES.items()]
        out = _classified(tmp_path, capsys, {rel: TESTING_LIBRARY_TS}, list(TL_LINES), entries)
        for name, line in TL_LINES.items():
            got = out[name]
            assert (got["fabricated"], got["reason"], got["source"], got["defined_at"]) == (
                False, "defined", f"{rel}:{line}", f"{rel}:{line}"), name
            assert got["entries"][0]["definition_lines"] == [line], name
        result = mod.verify({"exports": list(TL_LINES)}, {"entries": entries}, tmp_path / "src")
        assert result["stale"] == [] and result["status"] == "pass"

    def test_fix_moves_an_entry_at_the_pattern_line_to_its_name(self, tmp_path: Path) -> None:
        rel = "src/lib/testing-library.ts"
        entries = [
            {"export_name": "within", "source_file": rel, "source_line": TL_PATTERN_OPEN,
             "extraction_method": "ast-grep"},
            {"export_name": "userEvent", "source_file": rel, "source_line": TL_LINES["userEvent"],
             "extraction_method": "ast-grep"},
        ]
        pkg = _fix_package(tmp_path, skill_md=f"`within` [AST:{rel}:L{TL_PATTERN_OPEN}]\n", api_md="",
                           entries=entries)
        _write_bytes(pkg.root, rel, TESTING_LIBRARY_TS)
        verify = _verify_to_file(pkg, tmp_path / "verify.json")
        assert [(s["export_name"], s["reason"], s["definition_lines"]) for s in verify["stale"]] == [
            ("within", mod.STALE_LINE_NOT_DEFINITION, [TL_LINES["within"]])]
        code, out = _fix(pkg, tmp_path / "verify.json")
        assert code == 0 and out["left_as_warn"] == []
        assert [(a["kind"], a["export_name"], a["from"], a["to"]) for a in out["applied"]
                if a["kind"] == "source-line"] == [("source-line", "within", TL_PATTERN_OPEN, TL_LINES["within"])]
        assert (pkg.skill / "SKILL.md").read_text(encoding="utf-8") == (
            f"`within` [AST:{rel}:L{TL_LINES['within']}]\n")
        assert _verify_to_file(pkg, tmp_path / "again.json")["stale"] == []

    def test_a_pattern_nested_past_the_recursion_limit_binds_nothing(self, tmp_path: Path) -> None:
        depth = sys.getrecursionlimit() + 10
        text = ("export function keep() {}\n"
                "export const " + "[" * depth + "deep" + "]" * depth + " = x;\n")
        assert _ts_lines(tmp_path, "d.ts", text, "keep") == [1]
        assert _ts_lines(tmp_path, "d.ts", text, "deep") == []
        assert _verify_one(tmp_path, "d.ts", text, "keep", 1)["stale"] == []

    def test_the_binder_offsets_and_end(self) -> None:
        text = "const {\n  a,\n  b: [c, ...d],\n} = e;"
        start = text.index("{")
        names, end = mod._js_pattern_bindings(text, start)
        assert [(name, text[offset : offset + len(name)]) for name, offset in names] == [
            ("a", "a"), ("c", "c"), ("d", "d")]
        assert text[end:] == " = e;"

    def test_the_binder_runs_alone(self) -> None:
        # a pure function of its arguments: a copy of it, with nothing else of
        # the script, gives the same answers (the public-API runner will carry one)
        tree = ast.parse(SCRIPT_PATH.read_text(encoding="utf-8"))
        (fn,) = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_js_pattern_bindings"]
        bound = {a.arg for n in ast.walk(fn) if isinstance(n, ast.arguments)
                 for a in n.posonlyargs + n.args + n.kwonlyargs}
        bound |= {n.name for n in ast.walk(fn) if isinstance(n, ast.FunctionDef)}
        bound |= {n.id for n in ast.walk(fn) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}
        loaded = {n.id for n in ast.walk(fn) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)}
        assert loaded - bound - set(dir(builtins)) == set()
        assert not [n for n in ast.walk(fn) if isinstance(n, ast.Global)]
        namespace: dict = {}
        exec(compile(ast.Module(body=[fn], type_ignores=[]), "copy", "exec"), namespace)
        copied = namespace["_js_pattern_bindings"]
        for text in ("{ a: b, c = 1, ...d }", "[x, , [y] = [], { z }]", '{ s = "}", [k]: v }', "{ open,"):
            assert copied(text, 0) == mod._js_pattern_bindings(text, 0), text


PARSERS_PY = '''\
"""Parsers."""
import typing
from typing import overload

import typing_extensions
from warnings import deprecated


@overload
def parse(data: bytes) -> bytes: ...
@typing.overload
def parse(data: str) -> str: ...
def parse(data):
    return data


class Loader:
    @overload
    @staticmethod
    def load(path: str) -> str: ...

    @typing_extensions.overload  # bytes in, bytes out
    @staticmethod
    def load(path: bytes) -> bytes: ...

    @staticmethod
    def load(path):
        return path


@overload
@deprecated(
    "pass a str",
)
async def fetch(url: bytes) -> bytes: ...
@overload
async def fetch(url: str) -> str: ...
async def fetch(url):
    return url
'''
# Line numbers in PARSERS_PY: a blank line above parse's group, and each
# group's first stub and every line.
PARSE_BLANK = 8
PARSE_FIRST = 10
LOAD_FIRST = 20
FETCH_FIRST = 35
PARSERS_GROUPS = {"parse": [10, 12, 13], "Loader.load": [20, 24, 27], "fetch": [35, 37, 38]}
# Appended to PARSERS_PY: `def` lines that are no @overload group.
NOT_GROUPS_PY = '''\


if typing.TYPE_CHECKING:
    def f(x: int) -> int: ...
else:
    def f(x): return x


@overload
def g(x: int) -> int: ...
def g(x): return x
def g(x): return x

@overload
def h(x: int) -> int: ...
def h(x): return x
@overload
def h(x: str) -> str: ...

@overload

def i(x: int) -> int: ...
def i(x): return x

class J:
    @overload
    def j(self, x: int) -> int: ...
@overload
def j(x: int) -> int: ...
def j(x): return x
'''


class TestOverloadGroups:
    def test_every_line_verifies_and_a_miss_gives_the_first_stub(self, tmp_path: Path) -> None:
        src = tmp_path / "src"
        _write_text(src, "pkg/parsers.py", PARSERS_PY)
        for name, lines in PARSERS_GROUPS.items():
            assert mod.find_definition_lines("pkg/parsers.py", name, src) == lines, name
            for line in lines:
                result = _verify_one(tmp_path, "pkg/parsers.py", PARSERS_PY, name, line)
                assert result["stale"] == [], (name, line)
        cases = [
            # parse: two stubs (`@overload`, `@typing.overload`) and the implementation
            ("parse", PARSE_BLANK, [PARSE_FIRST]), ("parse", PARSE_FIRST - 1, [PARSE_FIRST]),
            ("parse", PARSE_FIRST + 1, [PARSE_FIRST]),
            # a method whose stubs are `@overload @staticmethod` (`@typing_extensions.overload`)
            ("Loader.load", LOAD_FIRST - 2, [LOAD_FIRST]), ("Loader.load", LOAD_FIRST + 1, [LOAD_FIRST]),
            # async stubs, one with a decorator whose arguments span lines
            ("fetch", FETCH_FIRST - 1, [FETCH_FIRST]), ("fetch", FETCH_FIRST - 3, [FETCH_FIRST]),
        ]
        for name, line, lines in cases:
            (item,) = _verify_one(tmp_path, "pkg/parsers.py", PARSERS_PY, name, line)["stale"]
            assert (item["reason"], item["definition_lines"]) == (mod.STALE_LINE_NOT_DEFINITION, lines), \
                (name, line)

    def test_definition_lines_command(self, tmp_path: Path, capsys) -> None:
        src = tmp_path / "src"
        _write_text(src, "pkg/parsers.py", PARSERS_PY)
        args = ["definition-lines", "--source-root", str(src), "--file", "pkg/parsers.py", "--name", "parse"]
        _, out = _main_json(capsys, *args, "--line", str(PARSE_BLANK))
        assert (out["definition_lines"], out["line_is_definition"]) == ([PARSE_FIRST], False)
        _, out = _main_json(capsys, *args, "--line", str(PARSE_FIRST + 2))
        assert (out["definition_lines"], out["line_is_definition"]) == (PARSERS_GROUPS["parse"], True)
        _, out = _main_json(capsys, *args)
        assert out["definition_lines"] == PARSERS_GROUPS["parse"]

    def test_def_lines_that_are_no_group(self, tmp_path: Path) -> None:
        text = PARSERS_PY + NOT_GROUPS_PY
        base = PARSERS_PY.count("\n")
        cases = [
            # `def f` in both branches of an `if`
            ("f", base + 3, [base + 4, base + 6]),
            # a stub, the implementation, then a redefinition: the second line is no stub
            ("g", base + 9, [base + 10, base + 11, base + 12]),
            # a stub, then the implementation, then a stub
            ("h", base + 14, [base + 15, base + 16, base + 18]),
            # a blank line parts the decorator from its `def`
            ("i", base + 20, [base + 22, base + 23]),
            # lines at two indentations
            ("J.j", base + 25, [base + 27, base + 29, base + 30]),
        ]
        for name, line, lines in cases:
            (item,) = _verify_one(tmp_path, "pkg/parsers.py", text, name, line)["stale"]
            assert item["definition_lines"] == lines, name
        # beside them, the group still gives its first stub
        (item,) = _verify_one(tmp_path, "pkg/parsers.py", text, "parse", PARSE_BLANK)["stale"]
        assert item["definition_lines"] == [PARSE_FIRST]

    def test_a_group_of_stubs_alone(self, tmp_path: Path) -> None:
        # a type stub, and a Protocol's methods: every line an @overload stub
        stub = ("from typing import overload\n"         # 1
                "\n"                                    # 2
                "@overload\n"                           # 3
                "def parse(data: bytes) -> bytes: ...\n"  # 4
                "@overload\n"                           # 5
                "def parse(data: str) -> str: ...\n")   # 6
        protocol = ("from typing import Protocol, overload\n"    # 1
                    "\n"                                         # 2
                    "class Reader(Protocol):\n"                  # 3
                    "    @overload\n"                            # 4
                    "    def get(self, key: int) -> int: ...\n"  # 5
                    "    @overload\n"                            # 6
                    "    def get(self, key: str) -> str: ...\n")  # 7
        for rel, text, name, line, first in [("m.pyi", stub, "parse", 2, 4),
                                             ("r.py", protocol, "Reader.get", 3, 5)]:
            (item,) = _verify_one(tmp_path, rel, text, name, line)["stale"]
            assert item["definition_lines"] == [first], rel

    def test_a_group_through_a_renamed_typing_module(self, tmp_path: Path) -> None:
        # Flask, Click and Werkzeug write `@t.overload` after `import typing as t`
        text = ("import typing as t\n"                 # 1
                "\n"                                   # 2
                "@t.overload\n"                        # 3
                "def get(key: int) -> int: ...\n"      # 4
                "@t.overload\n"                        # 5
                "def get(key: str) -> str: ...\n"      # 6
                "def get(key):\n"                      # 7
                "    return key\n")                    # 8
        (item,) = _verify_one(tmp_path, "t.py", text, "get", 2)["stale"]
        assert item["definition_lines"] == [4]

    @pytest.mark.parametrize("rel, text, line, lines", [
        ("s.py", "from typing import Protocol, overload\n"   # 1
                 "\n"                                        # 2
                 "\n"                                        # 3
                 "class Reader(Protocol):\n"                 # 4
                 "    @overload\n"                           # 5
                 "    def get(self, key: int) -> int: ...\n"  # 6
                 "    @overload\n"                           # 7
                 "    def get(self, key: str) -> str: ...\n"  # 8
                 "\n"                                        # 9
                 "\n"                                        # 10
                 "class Store:\n"                            # 11
                 "    @overload\n"                           # 12
                 "    def get(self, key: int) -> int: ...\n"  # 13
                 "    @overload\n"                           # 14
                 "    def get(self, key: str) -> str: ...\n"  # 15
                 "    def get(self, key):\n"                 # 16
                 "        return key\n",                     # 17
         12, [6, 8, 13, 15, 16]),
        ("s.pyi", "from typing import Protocol, overload\n"   # 1
                  "\n"                                        # 2
                  "class Reader(Protocol):\n"                 # 3
                  "    @overload\n"                           # 4
                  "    def get(self, key: int) -> int: ...\n"  # 5
                  "    @overload\n"                           # 6
                  "    def get(self, key: str) -> str: ...\n"  # 7
                  "\n"                                        # 8
                  "class Store:\n"                            # 9
                  "    @overload\n"                           # 10
                  "    def get(self, key: int) -> int: ...\n"  # 11
                  "    @overload\n"                           # 12
                  "    def get(self, key: str) -> str: ...\n",  # 13
         10, [5, 7, 11, 13]),
    ], ids=["py", "pyi"])
    def test_two_classes_are_no_group(self, tmp_path: Path, rel: str, text: str, line: int,
                                      lines: list[int]) -> None:
        # each class's stubs sit at one indentation, but in two blocks: a miss
        # keeps every line, so nobody moves the entry into the other class
        (item,) = _verify_one(tmp_path, rel, text, "Store.get", line)["stale"]
        assert item["definition_lines"] == lines

    def test_verify_then_fix_dry_run_plans_the_move_to_the_first_stub(self, tmp_path: Path) -> None:
        rel = "src/lib/parsers.py"
        base = PARSERS_PY.count("\n")
        entries = [
            {"export_name": "parse", "source_file": rel, "source_line": PARSE_FIRST - 1,
             "extraction_method": "ast-grep"},
            {"export_name": "Loader.load", "source_file": rel, "source_line": LOAD_FIRST + 1,
             "extraction_method": "ast-grep"},
            {"export_name": "f", "source_file": rel, "source_line": base + 3,
             "extraction_method": "ast-grep"},
        ]
        pkg = _fix_package(tmp_path, skill_md=f"`parse` [AST:{rel}:L{PARSE_FIRST - 1}]\n", api_md="",
                           entries=entries)
        _write_bytes(pkg.root, rel, PARSERS_PY + NOT_GROUPS_PY)
        verify = _verify_to_file(pkg, tmp_path / "verify.json")
        assert [(s["export_name"], s["definition_lines"]) for s in verify["stale"]] == [
            ("Loader.load", [LOAD_FIRST]), ("f", [base + 4, base + 6]), ("parse", [PARSE_FIRST])]
        before = {p: p.read_bytes() for p in (pkg.skill / "SKILL.md", pkg.prov)}
        code, out = _fix(pkg, tmp_path / "verify.json", "--dry-run")
        assert code == 1 and out["dry_run"] is True and out["files_written"] == []
        assert {p: p.read_bytes() for p in before} == before
        assert [(a["export_name"], a["from"], a["to"]) for a in out["applied"] if a["kind"] == "source-line"] == [
            ("parse", PARSE_FIRST - 1, PARSE_FIRST), ("Loader.load", LOAD_FIRST + 1, LOAD_FIRST)]
        assert [a["fixed"] for a in out["applied"] if a["kind"] == "citation-line"] == [
            f"[AST:{rel}:L{PARSE_FIRST}]"]
        # `def f` in both branches of an `if` is no group: nobody moves it
        assert [(w["export_name"], w["why"]) for w in out["left_as_warn"]] == [("f", "several-definition-lines")]


# --------------------------------------------------------------------------
# Reference apps: no exports-vs-entries set-diff (#549)
# --------------------------------------------------------------------------


class TestReferenceAppSetDiff:
    def _fixture(self, tmp_path: Path, metadata: dict, layout_line: int = 3) -> dict:
        src = tmp_path / "src"
        _write_text(src, "app.ts", "export function render() {}\n\nexport const Layout = 1;\n")
        prov = {"entries": [
            {"export_name": "render", "source_file": "app.ts", "source_line": 1},
            {"export_name": "Layout", "source_file": "app.ts", "source_line": layout_line},
        ]}
        return mod.verify(metadata, prov, src)

    def test_reference_app_skips_missing_and_orphaned(self, tmp_path: Path) -> None:
        result = self._fixture(tmp_path, {"scope_type": "reference-app", "exports": []})
        assert result["missing"] == [] and result["orphaned"] == []
        assert result["status"] == "pass"
        summary = result["summary"]
        assert summary["set_diff"] == "not-applicable"
        assert summary["missing_count"] == 0 and summary["orphaned_count"] == 0
        assert summary["entries_checked"] == 2

    def test_reference_app_still_reports_stale_lines(self, tmp_path: Path) -> None:
        result = self._fixture(
            tmp_path, {"scope_type": "reference-app", "exports": ["Other"]}, layout_line=9)
        assert result["missing"] == [] and result["orphaned"] == []
        assert [(s["export_name"], s["reason"]) for s in result["stale"]] == [
            ("Layout", mod.STALE_LINE_OOB)]
        assert result["status"] == "findings"

    def test_other_scope_types_keep_the_set_diff(self, tmp_path: Path) -> None:
        for metadata in ({"scope_type": "full-library", "exports": []}, {"exports": []},
                         {"scope_type": ["reference-app"], "exports": []}):
            result = self._fixture(tmp_path, metadata)
            assert result["orphaned"] == ["Layout", "render"]
            assert result["summary"]["set_diff"] == "checked"
            assert result["status"] == "findings"

    def test_cli_reads_scope_type_from_metadata(self, tmp_path: Path) -> None:
        src = tmp_path / "src"
        _write_text(src, "app.ts", "export function render() {}\n")
        meta = _write_json(tmp_path / "metadata.json",
                           {"scope_type": "reference-app", "exports": []})
        prov = _write_json(tmp_path / "provenance-map.json", {
            "source_root": str(src),
            "entries": [{"export_name": "render", "source_file": "app.ts", "source_line": 1}],
        })
        result = _run_cli("verify", "--metadata", str(meta), "--provenance", str(prov))
        assert result.returncode == 0, result.stderr
        payload = json.loads(result.stdout)
        assert payload["summary"]["set_diff"] == "not-applicable"
        assert payload["orphaned"] == []


class TestStaleEntryIndex:
    def test_each_stale_item_names_its_entry(self, tmp_path: Path) -> None:
        src = tmp_path / "src"
        _write_text(src, "a.ts", "// head\nexport const A = 1;\n")
        prov = {"entries": [
            "not an entry",
            {"export_name": "A", "source_file": "a.ts", "source_line": 1},
            {"export_name": "B", "source_file": "gone.ts", "source_line": 1},
        ]}
        result = mod.verify({"exports": ["A", "B"]}, prov, src)
        assert [(s["export_name"], s["entry_index"]) for s in result["stale"]] == [
            ("A", 1), ("B", 2)]


# --------------------------------------------------------------------------
# definition-lines
# --------------------------------------------------------------------------

PY_CONFIG = '''\
"""Config."""

import os


# the limit
LIMIT = 10
DEFAULT = 3


def search(query):
    return []
'''


def _main_json(capsys, *argv: str) -> tuple[int, dict]:
    code = mod.main(list(argv))
    return code, json.loads(capsys.readouterr().out)


class TestDefinitionLinesCommand:
    def _src(self, tmp_path: Path) -> Path:
        src = tmp_path / "src"
        _write_text(src, "lib/config.py", PY_CONFIG)
        return src

    def test_recorded_line_one_early(self, tmp_path: Path, capsys) -> None:
        src = self._src(tmp_path)
        code, out = _main_json(capsys, "definition-lines", "--source-root", str(src),
                               "--file", "lib/config.py", "--name", "LIMIT", "--line", "6")
        assert code == 0
        assert out == {"source_file": "lib/config.py", "export_name": "LIMIT",
                       "line_check": "checked", "definition_lines": [7],
                       "source_line": 6, "line_is_definition": False}

    def test_recorded_line_is_the_definition(self, tmp_path: Path, capsys) -> None:
        src = self._src(tmp_path)
        _, out = _main_json(capsys, "definition-lines", "--source-root", str(src),
                            "--file", "lib/config.py", "--name", "search", "--line", "11")
        assert out["definition_lines"] == [11] and out["line_is_definition"] is True

    def test_without_a_line(self, tmp_path: Path, capsys) -> None:
        src = self._src(tmp_path)
        _, out = _main_json(capsys, "definition-lines", "--source-root", str(src),
                            "--file", "lib/config.py", "--name", "DEFAULT")
        assert out["definition_lines"] == [8]
        assert out["source_line"] is None and out["line_is_definition"] is None

    def test_no_definition_line_is_an_empty_list(self, tmp_path: Path, capsys) -> None:
        src = self._src(tmp_path)
        _, out = _main_json(capsys, "definition-lines", "--source-root", str(src),
                            "--file", "lib/config.py", "--name", "nothing", "--line", "3")
        assert out["line_check"] == "checked"
        assert out["definition_lines"] == [] and out["line_is_definition"] is False

    def test_skips(self, tmp_path: Path, capsys) -> None:
        src = self._src(tmp_path)
        _write_text(src, "lib.rs", "pub fn add() {}\n")
        cases = [
            (["--file", "gone.py", "--name", "x"], "file-missing"),
            (["--file", "lib/config.py", "--name", "config", "--export-type", "Module"],
             "skipped-export-type"),
            (["--file", "lib.rs", "--name", "add", "--line", "1"], "skipped-language"),
        ]
        for args, status in cases:
            code, out = _main_json(capsys, "definition-lines", "--source-root", str(src), *args)
            assert code == 0
            assert out["line_check"] == status, args
            assert out["definition_lines"] is None and out["line_is_definition"] is None

    def test_a_dropped_indented_line_joins_the_answer(self, tmp_path: Path, capsys) -> None:
        # as in verify: a method recorded under an undotted name beside a
        # module-level function gives several lines, so nobody moves it
        src = tmp_path / "src"
        _write_text(src, "m.py", "def update():\n    pass\n\nclass App:\n    def update(self):\n        pass\n")
        _, out = _main_json(capsys, "definition-lines", "--source-root", str(src),
                            "--file", "m.py", "--name", "update", "--line", "5")
        assert out["definition_lines"] == [1, 5] and out["line_is_definition"] is False
        result = _verify_one(tmp_path, "m.py", (src / "m.py").read_text(encoding="utf-8"),
                             "update", 5)
        assert result["stale"][0]["definition_lines"] == out["definition_lines"]

    def test_source_root_defaults_to_the_current_folder(
        self, tmp_path: Path, capsys, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        src = self._src(tmp_path)
        monkeypatch.chdir(src)
        _, out = _main_json(capsys, "definition-lines", "--file", "lib/config.py",
                            "--name", "LIMIT")
        assert out["definition_lines"] == [7]

    def test_missing_source_root_exit_2(self, tmp_path: Path) -> None:
        result = _run_cli("definition-lines", "--source-root", str(tmp_path / "nope"),
                          "--file", "a.py", "--name", "x")
        assert result.returncode == 2
        assert result.stdout == "" and "source root not found" in result.stderr


# --------------------------------------------------------------------------
# Bookkeeping variants (#847): `X_def`, `X_exact`, `a11y_X` checked as `X`
# --------------------------------------------------------------------------

MOCK_TS = (
    "// mock helpers\n"
    "\n"
    "export function mockChannel() {\n"
    "}\n"
    "export function parse_exact() {\n"
    "}\n"
    "export function parse() {}\n"
)
PREVIEW_TSX = "export const decorators = [1];\n"
LOAD_COVERAGE_INPUTS = REPO_ROOT / "skills" / "skf-test-skill" / "scripts" / "load-coverage-inputs.py"


class TestBookkeepingVariantFold:
    def _src(self, tmp_path: Path) -> Path:
        src = tmp_path / "src"
        _write_text(src, "code/mock.ts", MOCK_TS)
        _write_text(src, "code/preview.tsx", PREVIEW_TSX)
        _write_text(src, "code/app.py", "class App:\n    def update(self):\n        pass\n")
        return src

    def _verify(self, tmp_path: Path, entries: list[dict]) -> dict:
        return mod.verify({"exports": [e["export_name"] for e in entries]}, {"entries": entries},
                          self._src(tmp_path))

    def test_a_variant_whose_line_defines_its_base_is_verified(self, tmp_path: Path) -> None:
        result = self._verify(tmp_path, [
            {"export_name": "mockChannel_def", "source_file": "code/mock.ts", "source_line": 3},
            {"export_name": "a11y_decorators", "source_file": "code/preview.tsx", "source_line": 1},
            {"export_name": "mockChannel_exact", "source_file": "code/mock.ts", "source_line": 1},
            {"export_name": "parse_exact", "source_file": "code/mock.ts", "source_line": 5},
        ])
        # only the variant at a wrong line is stale, and it takes its base's definition line
        assert result["stale"] == [
            {"export_name": "mockChannel_exact", "entry_index": 2, "source_file": "code/mock.ts",
             "source_line": 1, "reason": "line-not-definition", "definition_lines": [3],
             "folded_to": "mockChannel"}]
        assert result["summary"]["line_check_skipped"] == 0
        # every fold leaves a trace, the two it verified included; parse_exact is judged as written
        assert result["summary"]["line_check_folded"] == 3

    def test_the_raw_name_comes_first(self, tmp_path: Path) -> None:
        """A real export named like a variant is judged as written: `parse_exact` at `parse`'s line is stale at
        its own definition line, never folded to `parse`."""
        result = self._verify(tmp_path, [
            {"export_name": "parse_exact", "source_file": "code/mock.ts", "source_line": 7}])
        assert result["stale"] == [
            {"export_name": "parse_exact", "entry_index": 0, "source_file": "code/mock.ts", "source_line": 7,
             "reason": "line-not-definition", "definition_lines": [5]}]

    def test_a_variant_whose_base_is_not_defined_either_stays_unverified(self, tmp_path: Path) -> None:
        result = self._verify(tmp_path, [
            {"export_name": "ghost_def", "source_file": "code/mock.ts", "source_line": 3},
            {"export_name": "plain", "source_file": "code/mock.ts", "source_line": 3}])
        assert [(s["export_name"], s["definition_lines"], "folded_to" in s) for s in result["stale"]] == [
            ("ghost_def", [], False), ("plain", [], False)]

    def test_a_dotted_variant_folds_to_its_dotted_base(self, tmp_path: Path) -> None:
        result = self._verify(tmp_path, [
            {"export_name": "App.update_def", "source_file": "code/app.py", "source_line": 1},
            {"export_name": "App.update_exact", "source_file": "code/app.py", "source_line": 2}])
        assert result["stale"] == [
            {"export_name": "App.update_def", "entry_index": 0, "source_file": "code/app.py", "source_line": 1,
             "reason": "line-not-definition", "definition_lines": [2], "folded_to": "App.update"}]

    def test_the_definition_lines_command_folds(self, tmp_path: Path, capsys) -> None:
        src = self._src(tmp_path)
        code, out = _main_json(capsys, "definition-lines", "--source-root", str(src),
                               "--file", "code/mock.ts", "--name", "mockChannel_def", "--line", "3")
        assert code == 0
        assert out == {"source_file": "code/mock.ts", "export_name": "mockChannel_def", "line_check": "checked",
                       "definition_lines": [3], "source_line": 3, "line_is_definition": True,
                       "folded_to": "mockChannel"}
        # update-skill's R5 spot-check reads the same answer: a variant at a wrong line moves to its base's line
        _, out = _main_json(capsys, "definition-lines", "--source-root", str(src),
                            "--file", "code/mock.ts", "--name", "mockChannel_exact", "--line", "1")
        assert (out["definition_lines"], out["line_is_definition"], out["folded_to"]) == ([3], False, "mockChannel")
        # a raw-name match carries no folded_to key
        _, out = _main_json(capsys, "definition-lines", "--source-root", str(src),
                            "--file", "code/mock.ts", "--name", "mockChannel", "--line", "3")
        assert "folded_to" not in out and out["line_is_definition"] is True

    def test_no_fold_judges_the_name_as_written(self, tmp_path: Path) -> None:
        report = mod.definition_lines_report("code/mock.ts", "mockChannel_def", self._src(tmp_path), 3, fold=False)
        assert (report["definition_lines"], report["line_is_definition"]) == ([], False)
        assert "folded_to" not in report

    def test_classify_stale_never_folds(self, tmp_path: Path, capsys) -> None:
        """The fabricated-signature test keeps its verdict: a documented variant the cited file never defines is
        fabricated, though its base is defined there."""
        src = self._src(tmp_path)
        names = _write_json(tmp_path / "run" / "coverage.json", {"branch": "enumerated", "stale": ["mockChannel_def"]})
        prov = _write_json(tmp_path / "provenance-map.json", {"entries": [
            {"export_name": "mockChannel_def", "source_file": "code/mock.ts", "source_line": 3}]})
        code, [out] = _main_json(capsys, "classify-stale", "--names", str(names), "--provenance", str(prov),
                                 "--source-root", str(src))
        assert code == 0
        assert (out["fabricated"], out["reason"], out["source"]) == (True, "not-defined", "code/mock.ts:3")
        assert out["entries"] == [{"source_file": "code/mock.ts", "source_line": 3, "line_check": "checked",
                                   "definition_lines": []}]

    @pytest.mark.parametrize("name, base", [
        ("mockChannel_def", "mockChannel"), ("mockChannel_exact", "mockChannel"), ("a11y_Checkbox", "Checkbox"),
        ("a11y_x_def", "a11y_x"),  # a suffix first, as fold_names orders the rules
        ("App.update_def", "App.update"),
        ("_def", None), ("_exact", None), ("a11y_", None), ("mobile_Button", None), ("parse", None),
    ])
    def test_fold_base(self, name: str, base: str | None) -> None:
        assert mod.fold_base(name) == base

    def test_the_fold_is_test_skills(self) -> None:
        """The line check folds by the rules test-skill's `surface --fold` applies: the same constants, and over a
        set of names `fold_base` folds exactly what load-coverage-inputs.py's `fold_names` folds (no
        `--fold-prefix`, no `--keep`), to the same base."""
        pin = importlib.util.spec_from_file_location("skf_pin_load_coverage_inputs", LOAD_COVERAGE_INPUTS)
        loader = importlib.util.module_from_spec(pin)
        assert pin.loader is not None
        pin.loader.exec_module(loader)
        assert (mod.FOLD_SUFFIXES, mod.FOLD_PREFIX) == (loader.FOLD_SUFFIXES, loader.FOLD_PREFIX)
        names = ["mockChannel", "mockChannel_def", "mockChannel_exact", "a11y_Checkbox", "a11y_x_def",
                 "a11y_x_exact", "x_def_exact", "_def", "_exact", "a11y_", "a11y__def", "def", "exact",
                 "mobile_Button", "App.update_def", "a11y_App.update", "plain"]
        variants, _ = loader.fold_names(names, [], set())
        assert {n: mod.fold_base(n) for n in names if mod.fold_base(n) is not None} == variants

    @pytest.mark.parametrize("rel, text, line", [
        ("code/reg.py", "def mockChannel():\n    pass\n\n\nglobals()['mockChannel_def'] = mockChannel\n", 5),
        ("code/def.ts", "export function mockChannel() {}\nexport default { mockChannel_def: mockChannel };\n", 2),
        ("code/use.ts", "export function mockChannel() {}\nconst x = mockChannel_def;\n", 1),
        ("code/inner.ts", "export function mockChannel() {\n  const mockChannel_def = 1;\n}\n", 1),
    ], ids=["globals-key", "default-object-key", "read-only", "indented-only"])
    def test_a_file_that_names_the_variant_never_folds(self, tmp_path: Path, rel: str, text: str,
                                                        line: int) -> None:
        """A variant its file names, in a shape the rules miss or only as an indented match, may be bound right
        there: it is judged as written, so its citation is never moved to the base's line."""
        src = tmp_path / "src"
        _write_text(src, rel, text)
        entry = {"export_name": "mockChannel_def", "source_file": rel, "source_line": line}
        result = mod.verify({"exports": ["mockChannel_def"]}, {"entries": [entry]}, src)
        assert result["summary"]["line_check_folded"] == 0
        assert all("folded_to" not in s and s["definition_lines"] != [1] for s in result["stale"]), result["stale"]
        report = mod.definition_lines_report(rel, "mockChannel_def", src, line)
        assert "folded_to" not in report

    def test_a_variant_of_an_overload_group_moves_to_its_first_stub(self, tmp_path: Path) -> None:
        src = tmp_path / "src"
        _write_text(src, "code/parse.py", "from typing import overload\n\n\n@overload\n"
                    "def parse(data: bytes) -> bytes: ...\n@overload\ndef parse(data: str) -> str: ...\n"
                    "def parse(data):\n    return data\n")
        entry = {"export_name": "parse_def", "source_file": "code/parse.py", "source_line": 1}
        result = mod.verify({"exports": ["parse_def"]}, {"entries": [entry]}, src)
        [item] = result["stale"]
        assert (item["definition_lines"], item["folded_to"]) == ([5], "parse")
        report = mod.definition_lines_report("code/parse.py", "parse_def", src, 1)
        assert (report["definition_lines"], report["folded_to"]) == ([5], "parse")

    def test_a_line_below_1_reaches_the_ledger_out_of_range(self, tmp_path: Path) -> None:
        """#832: line 0 is `line-out-of-bounds`, and test-skill records it as a Low provenance-line gap."""
        entry = {"export_name": "mockChannel", "source_file": "code/mock.ts", "source_line": 0}
        result = self._verify(tmp_path, [entry])
        assert result["stale"] == [{"export_name": "mockChannel", "entry_index": 0, "source_file": "code/mock.ts",
                                    "source_line": 0, "reason": mod.STALE_LINE_OOB}]
        ledger_path = REPO_ROOT / "skills" / "skf-test-skill" / "scripts" / "gap-ledger.py"
        pin = importlib.util.spec_from_file_location("skf_pin_gap_ledger_for_verify", ledger_path)
        ledger = importlib.util.module_from_spec(pin)
        assert pin.loader is not None
        pin.loader.exec_module(ledger)
        [record] = ledger.from_provenance_line(result)
        assert (record["severity"], record["category"], record["title"], record["source"], record["export"]) == (
            "Low", "provenance-line", "Provenance line is out of range for mockChannel", "code/mock.ts:0",
            "mockChannel")


# --------------------------------------------------------------------------
# classify-stale
# --------------------------------------------------------------------------


class TestImportListLines:
    """A line of a TS/JS import list reads like a declaration (`type NAME,`) or a class member (`NAME`) and is
    neither: no command proposes it, and an entry already recorded at one passes as before."""

    # as Storybook's code/core/src/test/spy.ts: the name is cited at line 6, the star that exports it
    SPY_TS = ("import {\n  type Mock,\n  type MaybeMocked,\n} from '@vitest/spy';\n\n"
              "export type * from '@vitest/spy';\n")
    # each file holds `MaybeMocked` on line N of an import list and nowhere else
    LISTS = {
        "an-item": (SPY_TS, 3),
        "the-last-item": ("import {\n  a,\n  type MaybeMocked\n} from 'm';\n", 3),
        "renamed": ("import {\n  type MaybeMocked as Spied,\n} from 'm';\n", 2),
        "after-a-default": ("import spy, {\n  type MaybeMocked,\n} from 'm';\n", 2),
        "closed-on-its-line": ("import {\n  type MaybeMocked } from 'm';\n", 2),
        "the-brace-below": ("import spy,\n{\n  type MaybeMocked,\n}\nfrom 'm';\n", 3),
        "the-keyword-above": ("import {\n  type\n  MaybeMocked,\n} from 'm';\n", 3),
        "a-comment-and-a-quoted-name": (
            "import {\n  'a-{-b' as c, // the } of c\n  type MaybeMocked,\n} from 'm';\n", 3),
        "not-indented": ("import {\ntype MaybeMocked,\n} from 'm';\n", 2),
        "in-a-module-block": ("declare module 'x' {\n  import {\n    type MaybeMocked,\n  } from 'm';\n}\n", 3),
    }

    @staticmethod
    def _entry(line: int, name: str = "MaybeMocked") -> dict:
        return {"export_name": name, "source_file": "spy.ts", "source_line": line, "export_type": "type"}

    @pytest.mark.parametrize("text, line", LISTS.values(), ids=LISTS)
    def test_no_command_proposes_it(self, tmp_path: Path, capsys, text: str, line: int) -> None:
        src = tmp_path / "src"
        # the entry's line is one the file holds outside the list
        _write_text(src, "spy.ts", text + "export const other = 1;\n")
        wrong = text.count("\n") + 1
        prov = _write_json(tmp_path / "provenance-map.json", {"entries": [self._entry(wrong)]})
        meta = _write_json(tmp_path / "metadata.json", {"exports": ["MaybeMocked"]})
        skill = _write_text(tmp_path, "skill/SKILL.md", f"`MaybeMocked` [SRC:spy.ts:L{wrong}]\n").parent

        code, out = _main_json(capsys, "verify", "--metadata", str(meta), "--provenance", str(prov),
                               "--source-root", str(src))
        assert code == 1
        assert [(s["reason"], s["definition_lines"]) for s in out["stale"]] == [("line-not-definition", [])]

        verify_json = _write_json(tmp_path / "verify.json", out)
        before = prov.read_bytes()
        _, fixed = _main_json(capsys, "fix", "--verify", str(verify_json), "--provenance", str(prov),
                              "--skill-dir", str(skill))
        assert fixed["applied"] == [] and [i["why"] for i in fixed["left_as_warn"]] == ["no-definition-line"]
        assert prov.read_bytes() == before

        for at in ([], ["--line", str(wrong)]):
            _, report = _main_json(capsys, "definition-lines", "--source-root", str(src), "--file", "spy.ts",
                                   "--name", "MaybeMocked", *at)
            assert report["definition_lines"] == [] and not report["line_is_definition"]

        # classify-stale lists no line either, and the name stays no fabrication: the file holds it
        [item] = mod.classify_stale(["MaybeMocked"], {"entries": [self._entry(wrong)]}, src)
        assert item["entries"][0]["definition_lines"] == []
        assert (item["fabricated"], item["reason"], item["defined_at"]) == (False, "defined", None)

    @pytest.mark.parametrize("text, line", LISTS.values(), ids=LISTS)
    def test_an_entry_recorded_there_still_passes(self, tmp_path: Path, capsys, text: str, line: int) -> None:
        """An earlier `fix` may have moved it there: what passed stays as it was."""
        result = _verify_one(tmp_path, "spy.ts", text, "MaybeMocked", line)
        assert (result["status"], result["stale"]) == ("pass", [])
        _, report = _main_json(capsys, "definition-lines", "--source-root", str(tmp_path / "src"), "--file",
                               "spy.ts", "--name", "MaybeMocked", "--line", str(line))
        assert (report["line_is_definition"], report["definition_lines"]) == (True, [line])
        [item] = mod.classify_stale(["MaybeMocked"], {"entries": [self._entry(line)]}, tmp_path / "src")
        assert (item["fabricated"], item["reason"]) == (False, "defined")
        assert item["entries"][0]["definition_lines"] == [line]

    def test_the_star_line_reaches_the_reading_of_a_star(self, tmp_path: Path) -> None:
        """Storybook's four `MaybeMocked` gaps asked to move a right citation to the import: each is now the Info
        gap that asks no change, gap-ledger.py's reading of an `export *` line (#1070)."""
        src, prov = tmp_path / "src", {"entries": [self._entry(6)]}
        _write_text(src, "spy.ts", self.SPY_TS)
        stale = mod.classify_stale(["MaybeMocked"], prov, src)
        assert stale[0]["entries"][0]["star"] == "@vitest/spy"
        [gap] = self._ledger().from_provenance_line(mod.verify({"exports": ["MaybeMocked"]}, prov, src), stale)
        assert (gap["severity"], gap["category"], gap["source"]) == ("Info", "provenance-unverified", "spy.ts:6")
        assert gap["remediation"].startswith("No change unless `@vitest/spy` does not export `MaybeMocked`")

    def _ledger(self):
        path = REPO_ROOT / "skills" / "skf-test-skill" / "scripts" / "gap-ledger.py"
        ledger_spec = importlib.util.spec_from_file_location("skf_gap_ledger_for_import_lists", path)
        ledger = importlib.util.module_from_spec(ledger_spec)
        ledger_spec.loader.exec_module(ledger)
        return ledger

    @staticmethod
    def _fix(tmp_path: Path, capsys, name: str, text: str, wrong: int) -> tuple[dict, dict, int]:
        """(the `stale` item of an entry at line `wrong`, `fix`'s output over it, the line it stands at then)."""
        src = tmp_path / "src"
        _write_text(src, "a.ts", text)
        prov = _write_json(tmp_path / "provenance-map.json", {"entries": [
            {"export_name": name, "source_file": "a.ts", "source_line": wrong, "export_type": "type"}]})
        meta = _write_json(tmp_path / "metadata.json", {"exports": [name]})
        skill = _write_text(tmp_path, "skill/SKILL.md", f"`{name}` [SRC:a.ts:L{wrong}]\n").parent
        _, out = _main_json(capsys, "verify", "--metadata", str(meta), "--provenance", str(prov), "--source-root",
                            str(src))
        [item] = out["stale"]
        verify_json = _write_json(tmp_path / "verify.json", out)
        _, fixed = _main_json(capsys, "fix", "--verify", str(verify_json), "--provenance", str(prov), "--skill-dir",
                              str(skill))
        at = json.loads(prov.read_text(encoding="utf-8"))["entries"][0]["source_line"]
        assert (skill / "SKILL.md").read_text(encoding="utf-8") == f"`{name}` [SRC:a.ts:L{at}]\n"
        return item, fixed, at

    def test_a_declaration_at_column_0_is_the_move_target(self, tmp_path: Path, capsys) -> None:
        """The import renames the module's own name away, and the file declares that name itself."""
        text = "import {\n  type Props as Base,\n} from './base';\n\nexport interface Props extends Base {}\n"
        item, fixed, at = self._fix(tmp_path, capsys, "Props", text, 1)
        assert item["definition_lines"] == [5] and "move_by_hand" not in item
        assert (fixed["left_as_warn"], at) == ([], 5)

    # (name, file, a line that defines nothing, the one line left once the import's is gone)
    BY_HAND = {
        "an-augmented-module": (
            "Register", "import {\n  type Register,\n} from '@tanstack/react-router';\n\nexport const other = 1;\n"
                        "declare module '@tanstack/react-router' {\n  export interface Register {\n    a: 1;\n  }\n}\n",
            5, 7),
        "a-renamed-type-beside-a-namespace": (
            "Options", "import {\n  type Options as BaseOptions,\n} from './base';\n\nexport const other = 1;\n"
                       "export namespace Runner {\n  export interface Options extends BaseOptions {\n  }\n}\n", 5, 7),
        "a-bundled-d-ts": (
            "Props", "declare module 'a' {\n  import {\n    type Props,\n  } from 'b';\n  export const x: Props;\n}\n"
                     "declare module 'b' {\n  export interface Props {\n  }\n}\n", 5, 8),
        "a-local": (
            "Node", "import {\n  type Node,\n} from 'm';\nexport type * from 'm';\nexport function f() {\n"
                    "  const Node = 1;\n  return Node;\n}\n", 4, 6),
        "a-local-and-a-list-at-column-0": (
            "Node", "import {\ntype Node,\n} from 'm';\nexport type * from 'm';\nexport function f() {\n"
                    "  const Node = 1;\n  return Node;\n}\n", 4, 6),
        "a-class-member": (
            "App.update", "import {\n  create,\n  update\n} from './ops';\n\nexport class App {\n  update() {}\n}\n",
            1, 7),
        "another-class-s-line": (
            "App.close", "import {\n  type close,\n} from './ops';\n\nexport class App {}\n"
                         "export function close() {}\n", 1, 6),
    }

    @pytest.mark.parametrize("name, text, wrong, left", BY_HAND.values(), ids=BY_HAND)
    def test_one_line_left_that_may_be_no_export_is_listed_and_never_moved_to(
        self, tmp_path: Path, capsys, name: str, text: str, wrong: int, left: int,
    ) -> None:
        """Two lines kept every entry where it was, as nobody picks between two. With the import's line gone the
        other is still named, and stays for a person: it may be the export or a local of its name."""
        item, fixed, at = self._fix(tmp_path, capsys, name, text, wrong)
        assert (item["definition_lines"], item.get("move_by_hand")) == ([left], True)
        assert (fixed["applied"], [w["why"] for w in fixed["left_as_warn"]], at) == ([], ["needs-decision"], wrong)

        src = tmp_path / "src"
        report = mod.definition_lines_report("a.ts", name, src, wrong)
        assert (report["definition_lines"], report.get("move_by_hand")) == ([left], True)
        assert mod.definition_lines_report("a.ts", name, src)["definition_lines"] == [left]

        prov = {"entries": [{"export_name": name, "source_file": "a.ts", "source_line": wrong}]}
        [gap] = self._ledger().from_provenance_line(mod.verify({"exports": [name]}, prov, src), None)
        assert (gap["severity"], gap["category"]) == ("Low", "provenance-line")
        assert gap["issue"].endswith(f"the lines that define it are {left}.")
        assert f"to its definition line ({left})" in gap["remediation"]
        assert "applies this" not in gap["remediation"] and "leaves this to you" in gap["remediation"]

        # an entry recorded at that line passes, as beside an import on one line
        assert _verify_one(tmp_path, "a.ts", text, name, left)["stale"] == []

    @pytest.mark.parametrize("text, expected", [
        ("import { type X } from 'm';\n", []),
        ("import type { X } from 'm';\n", []),
        ("import { type X as Y } from 'm';\n", []),
        ("import Z, { type X } from 'm';\n", []),
        ("import type {\n  X,\n} from 'm';\n", []),
        # a real export stays one, its `from` or not
        ("export { type X } from 'm';\n", [1]),
        ("export {\n  type X,\n} from 'm';\n", [2]),
        ("import { type X } from 'm';\nexport {\n  type X,\n};\n", [3]),
        # no import list: each reads as it did
        ("export type Pair = [\n  type X,\n  string,\n];\n", [2]),
        ("export function f<\n  const X,\n>(x: X) {}\n", [2]),
        ("const map = {\n  import: {\n    run() {\n      type X = string;\n    },\n  },\n};\n", [4]),
        ("const load = () => import('m');\n{\n  type X = string;\n}\n", [3]),
        ("import './m';\nexport type X = {\n  a: 1;\n};\n", [2]),
    ], ids=["one-line", "one-line-type", "one-line-renamed", "one-line-after-a-default", "a-type-list",
            "an-export-from", "an-export-list-from", "an-export-list", "a-tuple", "a-type-parameter",
            "a-key-named-import", "a-dynamic-import", "a-bare-import"])
    def test_the_lines_around_stay_as_they_were(self, tmp_path: Path, text: str, expected: list[int]) -> None:
        assert _ts_lines(tmp_path, "a.ts", text, "X") == expected

    def test_a_declaration_is_taken_before_an_import_line_at_column_0(self, tmp_path: Path) -> None:
        """`declared_line` reads a list written at column 0 as before when nothing else declares the name, so an
        update drops no map entry over it; a declaration of the file comes first."""
        text = "import {\ntype X as Y,\n} from 'm';\n"
        assert mod.declared_line("a.ts", "X", lines=text.split("\n")) == 2
        assert mod.declared_line("a.ts", "X", lines=(text + "export type X = Y;\n").split("\n")) == 4


class TestClassifyStale:
    def _run(self, tmp_path: Path, capsys, stale: list[str], entries: list[dict]) -> tuple[int, list[dict]]:
        """classify-stale over reconcile-coverage.py's result, as coverage-check §2c runs it."""
        src = tmp_path / "src"
        _write_text(src, "lib/config.py", PY_CONFIG)
        names = _write_json(tmp_path / "run" / "coverage.json", {"branch": "enumerated", "stale": stale})
        prov = _write_json(tmp_path / "provenance-map.json", {"entries": entries})
        code = mod.main(["classify-stale", "--names", str(names), "--provenance", str(prov),
                         "--source-root", str(src)])
        return code, json.loads(capsys.readouterr().out)

    def test_every_entry_file_missing_is_fabricated(self, tmp_path: Path, capsys) -> None:
        code, out = self._run(tmp_path, capsys, ["ghost"], [
            {"export_name": "ghost", "source_file": "lib/gone.py", "source_line": 4},
            {"export_name": "ghost", "source_file": "lib/other.py", "source_line": 9}])
        assert code == 0
        assert out == [{"name": "ghost", "fabricated": True, "source": "lib/gone.py:4", "defined_at": None,
                        "declared_in": None, "reason": "not-defined", "entries": [
                            {"source_file": "lib/gone.py", "source_line": 4, "line_check": "file-missing",
                             "definition_lines": None},
                            {"source_file": "lib/other.py", "source_line": 9, "line_check": "file-missing",
                             "definition_lines": None}]}]

    def test_a_checked_file_without_the_name_is_fabricated(self, tmp_path: Path, capsys) -> None:
        _, [out] = self._run(tmp_path, capsys, ["ghost"], [
            {"export_name": "ghost", "source_file": "lib/config.py", "source_line": 11}])
        assert (out["fabricated"], out["reason"], out["entries"][0]["definition_lines"]) == (True, "not-defined", [])

    def test_one_entry_defining_the_name_is_not_fabricated(self, tmp_path: Path, capsys) -> None:
        _, [out] = self._run(tmp_path, capsys, ["search"], [
            {"export_name": "search", "source_file": "lib/gone.py", "source_line": 2},
            {"export_name": "search", "source_file": "lib/config.py", "source_line": 11}])
        assert (out["fabricated"], out["reason"], out["source"]) == (False, "defined", "lib/gone.py:2")
        assert [e["line_check"] for e in out["entries"]] == ["file-missing", "checked"]
        assert out["entries"][1]["definition_lines"] == [11]

    def test_no_entry_is_not_fabricated(self, tmp_path: Path, capsys) -> None:
        _, [out] = self._run(tmp_path, capsys, ["unmapped"], [
            {"export_name": "search", "source_file": "lib/config.py", "source_line": 11}])
        # the walk looked for it and found no declaration
        assert out == {"name": "unmapped", "fabricated": False, "source": None, "defined_at": None,
                       "declared_in": [], "reason": "no-entry", "entries": []}

    def test_an_unchecked_entry_is_not_fabricated(self, tmp_path: Path, capsys) -> None:
        _write_text(tmp_path / "src", "lib.rs", "pub fn add() {}\n")
        _, out = self._run(tmp_path, capsys, ["config", "add"], [
            {"export_name": "config", "source_file": "lib/config.py", "source_line": 1, "export_type": "module"},
            {"export_name": "add", "source_file": "lib.rs", "source_line": 1}])
        assert [(o["name"], o["fabricated"], o["reason"], o["entries"][0]["line_check"]) for o in out] == [
            ("config", False, "unchecked", "skipped-export-type"),
            ("add", False, "unchecked", "skipped-language")]

    def test_a_file_less_entry_alone_is_unchecked(self, tmp_path: Path, capsys) -> None:
        # update-skill writes an `unknown` NEW_EXPORT's entry with no source_file or source_line
        _, out = self._run(tmp_path, capsys, ["ghost", "spectre"], [
            {"export_name": "ghost", "export_type": "function"},
            {"export_name": "spectre", "source_file": None, "source_line": None}])
        assert out == [
            {"name": "ghost", "fabricated": False, "source": None, "defined_at": None, "declared_in": [],
             "reason": "unchecked",
             "entries": [{"source_file": None, "source_line": None, "line_check": "no-file",
                          "definition_lines": None}]},
            {"name": "spectre", "fabricated": False, "source": None, "defined_at": None, "declared_in": [],
             "reason": "unchecked",
             "entries": [{"source_file": None, "source_line": None, "line_check": "no-file",
                          "definition_lines": None}]}]

    @pytest.mark.parametrize("file_less_first", [True, False], ids=["file-less-first", "file-less-last"])
    def test_a_file_less_entry_beside_a_missing_file(self, tmp_path: Path, capsys, file_less_first: bool) -> None:
        """A file-less entry neither proves the name fabricated nor clears it, and its place changes nothing:
        the name is unchecked, at the citation of the entry that has a file."""
        entries = [{"export_name": "ghost", "source_file": "lib/gone.py", "source_line": 4},
                   {"export_name": "ghost", "source_file": "", "source_line": None}]
        _, [out] = self._run(tmp_path, capsys, ["ghost"], entries[::-1] if file_less_first else entries)
        assert (out["fabricated"], out["reason"], out["source"]) == (False, "unchecked", "lib/gone.py:4")
        assert sorted(e["line_check"] for e in out["entries"]) == ["file-missing", "no-file"]

    def test_a_file_less_entry_beside_a_defining_file(self, tmp_path: Path, capsys) -> None:
        _, [out] = self._run(tmp_path, capsys, ["search"], [
            {"export_name": "search"},
            {"export_name": "search", "source_file": "lib/config.py", "source_line": 11}])
        assert (out["fabricated"], out["reason"], out["source"]) == (False, "defined", "lib/config.py:11")

    def test_the_source_is_the_file_alone_when_the_line_is_not_a_number(self, tmp_path: Path, capsys) -> None:
        _, [out] = self._run(tmp_path, capsys, ["ghost"], [
            {"export_name": "ghost", "source_file": "lib/gone.py", "source_line": "near the top"}])
        assert (out["fabricated"], out["source"]) == (True, "lib/gone.py")

    # #1070: spy.ts passes on @vitest/spy's names at line 4, as oms-storybook's does; lines 5 to 10 and 12 to 16
    # write other star forms
    STAR_TS = ("import type { Mock } from '@vitest/spy';\n\nexport type MaybeMocked<T> = T;\n"
               "export type * from '@vitest/spy'; // types\n"
               "export * from \"x\"\n"
               "/* c */ export * from 'x';\n"
               "  export * from 'x';\n"
               "export * as ns from 'x';\n"
               "export * from\n  'x';\n"
               "export const fn = () => 1;\n"
               "export*from'x';\n"
               "export type*from \"x\"\n"
               "/*\nexport * from 'x';\n*/\n")

    @pytest.mark.parametrize("rel, line, star", [
        ("code/spy.ts", 4, "@vitest/spy"), ("code/spy.ts", 5, "x"), ("code/spy.ts", 6, "x"),
        ("code/spy.ts", 7, None), ("code/spy.ts", 8, None), ("code/spy.ts", 9, None), ("code/spy.ts", 10, None),
        ("code/spy.ts", 11, None), ("code/spy.ts", 12, "x"), ("code/spy.ts", 13, "x"), ("code/spy.ts", 15, None),
        ("code/spy.ts", 40, None), ("code/star.py", 1, None), ("code/star.mjs", 1, "x"),
    ], ids=["export-type-star", "double-quotes-no-semicolon", "a-comment-opens-it", "indented", "a-namespace",
            "split-first-line", "split-second-line", "a-const", "no-spaces", "export-type-no-spaces",
            "inside-a-block-comment", "past-the-end", "a-python-file", "a-mjs-file"])
    def test_a_star_line_is_named_and_changes_no_verdict(self, tmp_path: Path, capsys, rel: str, line: int,
                                                         star: str | None) -> None:
        """A `checked` entry with no definition line at a column-0 `export *` or `export type *` line, the whole
        statement on it once comments are removed, gains `star`, the module it names; the item stays fabricated,
        every other key as it was."""
        _write_text(tmp_path / "src", "code/spy.ts", self.STAR_TS)
        _write_text(tmp_path / "src", "code/star.py", "export * from 'x'\n")
        _write_text(tmp_path / "src", "code/star.mjs", "export * from 'x'\n")
        _, [out] = self._run(tmp_path, capsys, ["Mock"], [
            {"export_name": "Mock", "source_file": rel, "source_line": line, "export_type": "type"}])
        assert {k: v for k, v in out.items() if k != "entries"} == {
            "name": "Mock", "fabricated": True, "source": f"{rel}:{line}", "defined_at": None, "declared_in": None,
            "reason": "not-defined"}
        assert out["entries"] == [{"source_file": rel, "source_line": line, "line_check": "checked",
                                   "definition_lines": [], **({"star": star} if star else {})}]

    def test_star_lines_are_the_lines_that_pass_every_name_on(self) -> None:
        text = self.STAR_TS + "export * from './near';\n"
        assert mod.star_lines(text.split("\n")) == [
            (4, "@vitest/spy"), (5, "x"), (6, "x"), (12, "x"), (13, "x"), (text.count("\n"), "./near")]
        assert mod.star_lines([]) == []

    @pytest.mark.parametrize("name, forms", [
        ("Splitter", ["Splitter"]), ("text", ["text", ""]), ("ops.text", ["ops.text", "text", ""]),
        ("ops.text.Splitter.run", ["ops.text.Splitter.run", "text.Splitter.run", "Splitter.run"]),
        ("text.ops.x", ["text.ops.x", "ops.x"]), ("other.Splitter", ["other.Splitter"])])
    def test_unprefixed_takes_off_what_the_path_names_in_order(self, name: str, forms: list) -> None:
        assert mod.unprefixed(name, "pkg/ops/text.py") == forms

    def test_a_star_line_with_no_rule_or_beside_a_file_less_entry(self, tmp_path: Path, capsys) -> None:
        """A file no rule checks, and an entry no rule checks (a `module` one), get no `star`; an `unchecked` name
        (another entry has no file) keeps it on the entry at the star line."""
        _write_text(tmp_path / "src", "code/spy.ts", self.STAR_TS)
        _write_text(tmp_path / "src", "code/star.vue", "export * from 'x'\n")
        _, out = self._run(tmp_path, capsys, ["Mock", "Spy", "Spied"], [
            {"export_name": "Mock"},
            {"export_name": "Mock", "source_file": "code/spy.ts", "source_line": 4},
            {"export_name": "Spy", "source_file": "code/star.vue", "source_line": 1},
            {"export_name": "Spied", "source_file": "code/spy.ts", "source_line": 4, "export_type": "module"}])
        assert [(o["fabricated"], o["reason"], o["source"]) for o in out] == [
            (False, "unchecked", "code/spy.ts:4"), (False, "unchecked", "code/star.vue:1"),
            (False, "unchecked", "code/spy.ts:4")]
        assert [e.get("star") for e in out[0]["entries"]] == [None, "@vitest/spy"]
        assert out[1]["entries"] == [{"source_file": "code/star.vue", "source_line": 1,
                                      "line_check": "skipped-language", "definition_lines": None}]
        assert out[2]["entries"] == [{"source_file": "code/spy.ts", "source_line": 4,
                                      "line_check": "skipped-export-type", "definition_lines": None}]

    def test_the_names_are_raw_and_each_once(self, tmp_path: Path, capsys) -> None:
        # a bare array of names, a repeat and a dotted name whose last segment is defined
        src = tmp_path / "src"
        _write_text(src, "m.py", "class App:\n    def update(self):\n        pass\n")
        names = _write_json(tmp_path / "names.json", ["App.update", "App.update", "update"])
        prov = _write_json(tmp_path / "provenance-map.json", {"entries": [
            {"export_name": "App.update", "source_file": "m.py", "source_line": 2}]})
        code = mod.main(["classify-stale", "--names", str(names), "--provenance", str(prov),
                         "--source-root", str(src)])
        out = json.loads(capsys.readouterr().out)
        assert code == 0
        assert [(o["name"], o["reason"]) for o in out] == [("App.update", "defined"), ("update", "no-entry")]

    def test_output_file(self, tmp_path: Path) -> None:
        src = tmp_path / "src"
        src.mkdir()
        names = _write_json(tmp_path / "coverage.json", {"stale": ["ghost"]})
        prov = _write_json(tmp_path / "provenance-map.json", {"entries": [
            {"export_name": "ghost", "source_file": "gone.py", "source_line": 1}]})
        out = tmp_path / "run" / "stale.json"
        out.parent.mkdir()
        result = _run_cli("classify-stale", "--names", str(names), "--provenance", str(prov),
                          "--source-root", str(src), "-o", str(out))
        assert result.returncode == 0 and result.stdout == "", result.stderr
        assert json.loads(out.read_bytes())[0]["fabricated"] is True

    @pytest.mark.parametrize("names, prov, root, message", [
        ({"stale": "ghost"}, {"entries": []}, "src", "--names must hold"),
        ({"branch": "scalar"}, {"entries": []}, "src", "--names must hold"),
        ("not json", {"entries": []}, "src", "malformed JSON"),
        (["ghost"], ["not", "an", "object"], "src", "must be a JSON object"),
        (["ghost"], {"entries": []}, "nope", "source root not found"),
    ], ids=["stale-not-a-list", "no-stale", "malformed-names", "map-not-an-object", "no-source-root"])
    def test_bad_input_exit_2(self, tmp_path: Path, names, prov, root, message) -> None:
        (tmp_path / "src").mkdir()
        names_path = tmp_path / "names.json"
        if isinstance(names, str):
            names_path.write_bytes(names.encode("utf-8"))
        else:
            _write_json(names_path, names)
        prov_path = _write_json(tmp_path / "provenance-map.json", prov)
        result = _run_cli("classify-stale", "--names", str(names_path), "--provenance", str(prov_path),
                          "--source-root", str(tmp_path / root))
        assert result.returncode == 2
        assert result.stdout == "" and message in result.stderr, result.stderr

    def test_a_missing_names_file_exit_2(self, tmp_path: Path) -> None:
        (tmp_path / "src").mkdir()
        prov = _write_json(tmp_path / "provenance-map.json", {"entries": []})
        result = _run_cli("classify-stale", "--names", str(tmp_path / "nope.json"), "--provenance", str(prov),
                          "--source-root", str(tmp_path / "src"))
        assert result.returncode == 2 and "names not found" in result.stderr

    @pytest.mark.parametrize("inventory, message", [
        (None, "error: inventory not found: "),
        ({"references": []}, "holds no `exports` list"),
        ({"exports": {"client": "function"}}, "holds no `exports` list"),
        ({"valid": False, "inventory": None}, "holds no `exports` list"),
        ([{"name": "client", "kind": "function"}], "must be a JSON object"),
        ("{not json", "malformed JSON in inventory"),
    ], ids=["missing", "no-exports", "exports-not-a-list", "no-inventory-in-the-result", "a-list", "malformed"])
    def test_a_bad_inventory_exit_2(self, tmp_path: Path, inventory, message: str) -> None:
        (tmp_path / "src").mkdir()
        names = _write_json(tmp_path / "names.json", ["client"])
        prov = _write_json(tmp_path / "provenance-map.json", {"entries": []})
        path = tmp_path / "run" / "inventory.json"
        if isinstance(inventory, str):
            path.parent.mkdir(parents=True)
            path.write_bytes(inventory.encode("utf-8"))
        elif inventory is not None:
            _write_json(path, inventory)
        result = _run_cli("classify-stale", "--names", str(names), "--provenance", str(prov),
                          "--source-root", str(tmp_path / "src"), "--inventory", str(path))
        assert result.returncode == 2
        assert result.stdout == "" and len(result.stderr.splitlines()) == 1 and message in result.stderr, \
            result.stderr

    @pytest.mark.parametrize("brief, message", [
        (None, "error: brief not found: "),
        ("scope: [unclosed\n", "malformed YAML in brief"),
        ("- packages/**\n", "is not a YAML mapping"),
        ("scope: {}\n---\nscope: {}\n", "malformed YAML in brief"),
        (b"scope:\n  include:\n    - \xff\n", "failed to read brief"),
    ], ids=["missing", "malformed", "a-list", "two-documents", "not-utf-8"])
    def test_a_bad_brief_exit_2(self, tmp_path: Path, brief: str | bytes | None, message: str) -> None:
        # #1007: like the other inputs, a brief classify-stale cannot read is an input error, never a walk
        # with no scope
        (tmp_path / "src").mkdir()
        names = _write_json(tmp_path / "names.json", ["client"])
        prov = _write_json(tmp_path / "provenance-map.json", {"entries": []})
        path = tmp_path / "skill-brief.yaml"
        if brief is not None:
            path.write_bytes(brief if isinstance(brief, bytes) else brief.encode("utf-8"))
        result = _run_cli("classify-stale", "--names", str(names), "--provenance", str(prov),
                          "--source-root", str(tmp_path / "src"), "--brief", str(path))
        assert result.returncode == 2
        assert result.stdout == "" and len(result.stderr.splitlines()) == 1 and message in result.stderr, \
            result.stderr

    @pytest.mark.parametrize("text", [
        "import { storybookTest } from './test';\nexport default storybookTest;\n",
        "// the postinstall hook\nexport default async function postinstall() {}\n",
    ], ids=["identifier", "async-function"])
    def test_a_stale_default_its_cited_file_exports_is_defined(self, tmp_path: Path, capsys, text: str) -> None:
        # #929: the export named `default` is declared by its cited file's `export default` line
        entries = [{"export_name": "default", "source_file": "pkg/a.ts", "source_line": 2}]
        out = _classified(tmp_path, capsys, {"pkg/a.ts": text}, ["default"], entries)["default"]
        assert (out["fabricated"], out["reason"], out["defined_at"], out["declared_in"]) == (
            False, "defined", "pkg/a.ts:2", None)

    def test_a_stale_default_its_cited_file_lacks_is_fabricated(self, tmp_path: Path, capsys) -> None:
        # other walked files' default exports do not save a name the cited file does not declare
        files = {"pkg/a.ts": "export const a = 1;\n", "pkg/b.ts": "export default function () {}\n",
                 "pkg/c.ts": "export default class {}\n"}
        entries = [{"export_name": "default", "source_file": "pkg/a.ts", "source_line": 1}]
        out = _classified(tmp_path, capsys, files, ["default"], entries)["default"]
        assert (out["fabricated"], out["reason"], out["defined_at"], out["declared_in"]) == (
            True, "not-defined", None, None)

    def test_a_stale_default_a_barrel_re_exports_lists_each_default_export(self, tmp_path: Path, capsys) -> None:
        # the barrel's re-export is no declaration: the walk lists every module that has a default export
        files = {"pkg/index.ts": "export { default } from './a';\n", "pkg/a.ts": "export default {};\n",
                 "pkg/b.ts": "import x from './x';\nexport default x;\n"}
        entries = [{"export_name": "default", "source_file": "pkg/index.ts", "source_line": 1}]
        out = _classified(tmp_path, capsys, files, ["default"], entries)["default"]
        assert (out["fabricated"], out["reason"], out["defined_at"], out["declared_in"]) == (
            False, "defined", None, ["pkg/a.ts:1", "pkg/b.ts:2"])


# --------------------------------------------------------------------------
# classify-stale: defined_at, the documented-extra lookup (#678)
# --------------------------------------------------------------------------

# A package whose map's one entry cites `pkg/main.py`: the walk root is `pkg/`.
PKG = {"pkg/__init__.py": "from .main import main\n", "pkg/main.py": "def main():\n    pass\n"}
MAIN_ENTRY = {"export_name": "main", "source_file": "pkg/main.py", "source_line": 1}
# An entry of a TS/JS file outside every package: the map then cites both families.
TS_ENTRY = {"export_name": "y", "source_file": "pkg/y.ts", "source_line": 1}
# validate-inventory.py's `kind` enum, which the module rule reads (#698).
_validate_inventory_spec = importlib.util.spec_from_file_location(
    "skf_validate_inventory_kinds", REPO_ROOT / "skills" / "skf-test-skill" / "scripts" / "validate-inventory.py")
_validate_inventory = importlib.util.module_from_spec(_validate_inventory_spec)
_validate_inventory_spec.loader.exec_module(_validate_inventory)
VALID_INVENTORY_KINDS = tuple(_validate_inventory.VALID_KINDS)


def _classified(tmp_path: Path, capsys, files: dict[str, str], stale: list[str], entries: list[dict] | None = None,
                inventory: dict[str, str | tuple[str, ...]] | None = None,
                brief: str | None = None) -> dict[str, dict]:
    """classify-stale over `files` (below src/), as coverage-check §2c runs it: name -> its result. With
    `inventory` (name -> its kind or kinds), `--inventory` reads it as validate-inventory.py writes it; with
    `brief` (a skill brief's YAML text), `--brief` reads it."""
    src = tmp_path / "src"
    src.mkdir(parents=True, exist_ok=True)
    for rel, text in files.items():
        _write_text(src, rel, text)
    names = _write_json(tmp_path / "run" / "coverage.json", {"branch": "enumerated", "stale": stale})
    prov = _write_json(tmp_path / "provenance-map.json", {"entries": [MAIN_ENTRY] if entries is None else entries})
    argv = ["classify-stale", "--names", str(names), "--provenance", str(prov), "--source-root", str(src)]
    if inventory is not None:
        exports = [{"name": name, "kind": kind} for name, kinds in inventory.items()
                   for kind in ((kinds,) if isinstance(kinds, str) else kinds)]
        argv += ["--inventory", str(_write_json(tmp_path / "run" / "inventory.json", {"exports": exports}))]
    if brief is not None:
        argv += ["--brief", str(_write_text(tmp_path, "skill-brief.yaml", brief))]
    assert mod.main(argv) == 0
    return {o["name"]: o for o in json.loads(capsys.readouterr().out)}


def _defined_at(tmp_path: Path, capsys, files: dict[str, str], stale: list[str], entries: list[dict] | None = None,
                inventory: dict[str, str | tuple[str, ...]] | None = None) -> dict[str, str | None]:
    """name -> defined_at (`_classified`)."""
    out = _classified(tmp_path, capsys, files, stale, entries, inventory)
    return {name: o["defined_at"] for name, o in out.items()}


def _found(tmp_path: Path, capsys, files: dict[str, str], stale: list[str], entries: list[dict] | None = None,
           inventory: dict[str, str | tuple[str, ...]] | None = None, brief: str | None = None) -> dict[str, tuple]:
    """name -> (defined_at, declared_in) (`_classified`)."""
    out = _classified(tmp_path, capsys, files, stale, entries, inventory, brief)
    return {name: (o["defined_at"], o["declared_in"]) for name, o in out.items()}


def _declares(rel: str) -> str:
    return "class X:\n    pass\n" if rel.endswith(".py") else "export class X {}\n"


class TestDefinedAt:
    """Where the source declares a stale name that is not fabricated: a documented extra to test-skill."""

    def test_an_extra_with_an_entry_is_at_its_cited_declaration(self, tmp_path: Path, capsys) -> None:
        files = {**PKG, "pkg/tasks/task.py": "class Task:\n    pass\n"}
        entries = [MAIN_ENTRY, {"export_name": "Task", "source_file": "pkg/tasks/task.py", "source_line": 1}]
        assert _defined_at(tmp_path, capsys, files, ["Task"], entries) == {"Task": "pkg/tasks/task.py:1"}

    def test_an_extra_with_no_entry_is_found_in_the_walk(self, tmp_path: Path, capsys) -> None:
        # the cognee shape: names the package root re-exports from a nested package, with no entry of their own
        files = {
            **PKG,
            "pkg/__init__.py": "from .main import main\nfrom .modules.pipelines import Task, run_tasks\n",
            "pkg/modules/pipelines/__init__.py": "from .tasks.task import Task\nfrom .operations import run_tasks\n",
            "pkg/modules/pipelines/tasks/task.py": "from typing import Any\n\n\nclass Task:\n    pass\n",
            "pkg/modules/pipelines/operations.py": "import asyncio\n\n\nasync def run_tasks(tasks):\n    pass\n",
            "pkg/models/data_point.py": "import uuid\n\n\nclass DataPoint:\n    id: uuid.UUID\n",
        }
        out = _defined_at(tmp_path, capsys, files, ["Task", "run_tasks", "DataPoint"])
        assert out == {"Task": "pkg/modules/pipelines/tasks/task.py:4",
                       "run_tasks": "pkg/modules/pipelines/operations.py:4",
                       "DataPoint": "pkg/models/data_point.py:4"}

    @pytest.mark.parametrize("rel, text, line", [
        ("pkg/m.py", "from .base import Base\n\nX = Base()\n", 3),
        ("pkg/m.py", "X: int = 1\n", 1),
        ("pkg/m.py", "X: int\n", 1),
        ("pkg/m.py", "A, X = 1, 2\n", 1),
        ("pkg/m.py", "type X = int\n", 1),
        ("pkg/m.py", "async def X():\n    pass\n", 1),
        ("pkg/m.py", "from .impl import Impl as X\n", 1),
        ("pkg/m.py", "import json as X\n", 1),
        ("pkg/m.py", "from .impl import (\n    a,\n    Impl as X,\n)\n", 3),
        ("pkg/m.py", "from .impl import X\n\n\nclass X(X):\n    pass\n", 4),
        ("pkg/m.py", "class X:\n    pass\n\n\nX = 1\n", 1),
        ("pkg/m.ts", "export class X {}\n", 1),
        ("pkg/m.ts", "export default class X {}\n", 1),
        ("pkg/m.ts", "export declare const X: number;\n", 1),
        ("pkg/m.ts", "export const a = 1,\n  X = 2;\n", 2),
        ("pkg/m.ts", "export { impl as X } from './impl';\n", 1),
        ("pkg/m.ts", "export { default as X } from './impl';\n", 1),
        ("pkg/m.ts", "export * as X from './impl';\n", 1),
        ("pkg/m.js", "exports.X = function () {};\n", 1),
        ("pkg/m.js", "const X = requireAll('./x');\n", 1),
        ("pkg/m.js", "module.exports = {\n  X: impl,\n};\n", 2),
        ("pkg/m.js", "module.exports = {\n  X() {},\n};\n", 2),
    ], ids=["assignment", "annotated", "annotation-only", "target-list", "type-alias", "async-def", "from-as",
            "import-as", "parenthesized-as", "after-its-import", "first-of-two", "ts-class", "export-default-class",
            "declare-const", "later-declarator", "export-list-as", "default-as", "export-star-as", "exports-dot",
            "a-call-named-like-require", "module-exports-key", "module-exports-method"])
    def test_a_column_0_declaration_counts(self, tmp_path: Path, capsys, rel: str, text: str, line: int) -> None:
        files = {**PKG, rel: text}
        assert _defined_at(tmp_path, capsys, files, ["X"], [MAIN_ENTRY, TS_ENTRY]) == {"X": f"{rel}:{line}"}

    @pytest.mark.parametrize("rel, text", [
        ("pkg/m.py", "from .models import *\n"),
        ("pkg/m.py", "from pydantic import X\n"),
        ("pkg/m.py", "import X\n"),
        ("pkg/m.py", "from .impl import (\n    a,\n    X,\n)\n"),
        ("pkg/m.py", "from .impl import X as X\n"),
        ("pkg/m.py", "import pkg.impl.X as X\n"),
        ("pkg/m.py", "def build():\n    X = 1\n    return X\n"),
        ("pkg/m.py", "try:\n    from fast import X\nexcept ImportError:\n    class X:\n        pass\n"),
        ("pkg/m.py", '"""Docs.\n\nX: the thing.\n"""\n'),
        ("pkg/m.py", "X = (\n"),  # does not tokenize: every line would be a candidate
        ("pkg/m.ts", "import { X } from './x';\n"),
        ("pkg/m.ts", "export { X } from './x';\n"),
        ("pkg/m.ts", "export { X as X } from './x';\n"),
        ("pkg/m.ts", "export {\n  X,\n};\n"),
        ("pkg/m.ts", "export default X;\n"),
        ("pkg/m.ts", "export import X = Impl.X;\n"),
        ("pkg/m.ts", "// export class X {}\n"),
        ("pkg/m.ts", "namespace N {\n  export const X = 1;\n}\n"),
        ("pkg/m.js", "module.exports = { X };\n"),
        ("pkg/m.js", "const X = require('./x');\n"),
        ("pkg/m.ts", "const X: Mod = require('./x');\n"),
        ("pkg/m.js", "const a = 1, X = require('./x');\n"),
        ("pkg/m.js", "const X =\n  require('./x');\n"),
        ("pkg/m.js", "exports.X = require('./x');\n"),
        ("pkg/m.js", "module.exports.X = require('./x').X;\n"),
        ("pkg/m.js", "exports.X =\n  require('./x');\n"),
        ("pkg/m.js", "module.exports = {\n  X: require('./x'),\n};\n"),
        ("pkg/m.js", "module.exports = { X: require('./x') };\n"),
        ("pkg/m.mjs", "export const X = await import('./x');\n"),
        ("pkg/m.mjs", "const X = (await import('./x')).default;\n"),
        ("pkg/m.mjs", "const X = (\n  await import('./x')\n).default;\n"),
        ("pkg/m.js", "const X = import('./x');\n"),
        ("pkg/m.ts", "const X: () => void = require('./x');\n"),
        ("pkg/m.js", "const X = __importDefault(require('./x'));\n"),
        ("pkg/m.js", "exports.X = _interopRequireDefault(require('./x'));\n"),
        ("pkg/m.js", "const X = tslib.__importStar(\n  require('./x'));\n"),
        ("pkg/m.js", "const a = 1,\n  X = require('./x');\n"),
        ("pkg/m.js", "export const\n  X = require('./x');\n"),
        ("pkg/m.js", "class A {\n  X() {}\n}\n"),
    ], ids=["star-import", "from-import", "import", "parenthesized-import", "from-as-same-name",
            "import-as-same-name", "indented-local", "try-block", "docstring", "untokenizable", "ts-import",
            "export-list", "export-list-as-same-name", "export-list-lines", "export-default", "export-import",
            "comment", "namespace-member", "shorthand-key", "require", "annotated-require",
            "later-declarator-require", "line-broken-require", "exports-dot-require", "module-exports-dot-require",
            "line-broken-exports-require", "object-key-require", "inline-object-key-require", "await-import",
            "parenthesized-await-import", "line-broken-await-import", "dynamic-import", "arrow-typed-require",
            "import-default-helper", "interop-helper", "line-broken-helper", "continuation-line-require",
            "split-declaration-require", "class-member"])
    def test_anything_else_is_no_declaration(self, tmp_path: Path, capsys, rel: str, text: str) -> None:
        files = {**PKG, rel: text}
        assert _defined_at(tmp_path, capsys, files, ["X"], [MAIN_ENTRY, TS_ENTRY]) == {"X": None}

    @pytest.mark.parametrize("rel", [
        "pkg/tests/m.py", "pkg/test/m.py", "pkg/__tests__/m.js", "pkg/spec/m.ts", "pkg/Tests/m.py",
        "pkg/testing/m.py", "pkg/fixtures/m.py", "pkg/__mocks__/m.js",
        "pkg/vendor/m.py", "pkg/_vendor/m.py", "pkg/third_party/m.py",
        "pkg/examples/m.py", "pkg/docs/m.py", "pkg/benchmarks/m.py",
        "pkg/node_modules/m.js", "pkg/bower_components/m.js", "pkg/site-packages/m.py", "pkg/env/m.py",
        "pkg/venv/m.py", "pkg/build/m.py", "pkg/dist/m.js", "pkg/esm/m.js", "pkg/cjs/m.js", "pkg/umd/m.js",
        "pkg/.hidden/m.py",
        "pkg/example/m.py", "pkg/demo/m.py", "pkg/demos/m.js", "pkg/sample/m.py", "pkg/samples/m.py",
        "pkg/scripts/m.py", "pkg/playground/m.ts", "pkg/e2e/m.ts", "pkg/__fixtures__/m.js", "pkg/bench/m.py",
        "pkg/benchmark/m.py", "pkg/migrations/m.py", "pkg/Migrations/m.py", "pkg/E2E/m.ts",
        "pkg/web/e2e/m.ts", "pkg/web/__fixtures__/m.js",
        "pkg/test_m.py", "pkg/m_test.py", "pkg/m.test.ts", "pkg/m.spec.js", "pkg/conftest.py",
        "pkg/jest.config.js", "pkg/vitest.config.ts", "pkg/m.min.js", "pkg/M.MIN.JS",
        "other/m.py", "m.py",
    ], ids=lambda rel: rel.replace("/", "-"))
    def test_a_skipped_place_is_never_walked(self, tmp_path: Path, capsys, rel: str) -> None:
        # `other/m.py` and `m.py` lie outside `pkg/`, the walk root
        files = {**PKG, rel: _declares(rel)}
        assert _defined_at(tmp_path, capsys, files, ["X"], [MAIN_ENTRY, TS_ENTRY]) == {"X": None}

    @pytest.mark.parametrize("rel", ["pkg/lib/m.py", "pkg/src/lib/m.ts", "pkg/library/m.js"])
    def test_lib_is_walked(self, tmp_path: Path, capsys, rel: str) -> None:
        files = {**PKG, rel: _declares(rel)}
        assert _defined_at(tmp_path, capsys, files, ["X"], [MAIN_ENTRY, TS_ENTRY]) == {"X": f"{rel}:1"}

    @pytest.mark.parametrize("rel", [
        "pkg/modules/migrations/m.py", "pkg/cli/samples/m.py", "pkg/sub/scripts/m.py", "pkg/a/example/m.js",
        "pkg/a/bench/m.py", "pkg/a/docs/m.ts", "pkg/sub/examples/m.py", "pkg/a/benchmarks/m.py",
    ], ids=lambda rel: rel.replace("/", "-"))
    def test_a_first_folder_skip_is_walked_deeper_down(self, tmp_path: Path, capsys, rel: str) -> None:
        # example, scripts, migrations, docs and the like are skipped only as the first folder below the walk root
        files = {**PKG, rel: _declares(rel)}
        assert _defined_at(tmp_path, capsys, files, ["X"], [MAIN_ENTRY, TS_ENTRY]) == {"X": f"{rel}:1"}

    def test_a_removed_api_in_an_example_folder_is_no_declaration(self, tmp_path: Path, capsys) -> None:
        """#698: a TS/JS package at the source root (the walk root) and a Python package: an example, an
        end-to-end test, a build script or a migration still declaring a removed name declares nothing."""
        files = {"package.json": "{}", "src/index.ts": "export function run() {}\n",
                 "example/old.ts": "export function oldApi() {}\n", "e2e/h.ts": "export function helper() {}\n",
                 "scripts/build.ts": "export function build() {}\n"}
        entries = [{"export_name": "run", "source_file": "src/index.ts", "source_line": 1}]
        assert _found(tmp_path / "ts", capsys, files, ["oldApi", "helper", "build"], entries) == {
            "oldApi": (None, []), "helper": (None, []), "build": (None, [])}
        files = {**PKG, "pkg/migrations/__init__.py": "", "pkg/migrations/0001.py": "def upgrade():\n    pass\n"}
        assert _found(tmp_path / "py", capsys, files, ["upgrade"]) == {"upgrade": (None, [])}

    def test_a_live_migrations_package_deeper_down_is_walked(self, tmp_path: Path, capsys) -> None:
        # cognee v1.6.2: cognee/modules/migrations/ is the migration framework, and documents MigrationError
        files = {"cognee/__init__.py": "", "cognee/api/__init__.py": "", "cognee/api/v1/__init__.py": "",
                 "cognee/api/v1/add/__init__.py": "", "cognee/api/v1/add/add.py": "async def add(data):\n    pass\n",
                 "cognee/modules/__init__.py": "", "cognee/modules/migrations/__init__.py": "",
                 "cognee/modules/migrations/startup.py": "\n" * 67 + "class MigrationError(Exception):\n    pass\n"}
        entries = [{"export_name": "add", "source_file": "cognee/api/v1/add/add.py", "source_line": 1}]
        assert _found(tmp_path, capsys, files, ["MigrationError"], entries) == {
            "MigrationError": ("cognee/modules/migrations/startup.py:68", ["cognee/modules/migrations/startup.py:68"])}

    def test_the_first_folder_skip_holds_below_each_package_root(self, tmp_path: Path, capsys) -> None:
        """A walk root wider than one package: a monorepo whose map cites two workspace packages, and a map
        citing two top-level Python packages. Each package's own example, script, migration or docs folder is
        skipped (and an e2e folder anywhere), while such a folder deeper in a package is walked."""
        files = {"package.json": "{}", "packages/a/package.json": "{}", "packages/b/package.json": "{}",
                 "packages/a/src/index.ts": "export function run() {}\n",
                 "packages/b/src/index.ts": "export function stop() {}\n",
                 "packages/a/example/old.ts": "export function oldApi() {}\n",
                 "packages/a/e2e/h.ts": "export function helper() {}\n",
                 "packages/b/scripts/build.ts": "export function build() {}\n",
                 "packages/a/docs/old.ts": "export function oldDoc() {}\n",
                 "packages/a/src/scripts/live.ts": "export function live() {}\n"}
        entries = [{"export_name": "run", "source_file": "packages/a/src/index.ts", "source_line": 1},
                   {"export_name": "stop", "source_file": "packages/b/src/index.ts", "source_line": 1}]
        assert _found(tmp_path / "ts", capsys, files, ["oldApi", "helper", "build", "oldDoc", "live"], entries) == {
            "oldApi": (None, []), "helper": (None, []), "build": (None, []), "oldDoc": (None, []),
            "live": ("packages/a/src/scripts/live.ts:1", ["packages/a/src/scripts/live.ts:1"])}
        files = {"a/__init__.py": "", "a/main.py": "def run():\n    pass\n", "b/__init__.py": "",
                 "b/main.py": "def stop():\n    pass\n", "a/migrations/__init__.py": "",
                 "a/migrations/0001.py": "def upgrade():\n    pass\n", "a/modules/__init__.py": "",
                 "a/modules/migrations/__init__.py": "",
                 "a/modules/migrations/startup.py": "class MigrationError(Exception):\n    pass\n"}
        entries = [{"export_name": "run", "source_file": "a/main.py", "source_line": 1},
                   {"export_name": "stop", "source_file": "b/main.py", "source_line": 1}]
        assert _found(tmp_path / "py", capsys, files, ["upgrade", "MigrationError"], entries) == {
            "upgrade": (None, []),
            "MigrationError": ("a/modules/migrations/startup.py:1", ["a/modules/migrations/startup.py:1"])}

    def test_a_first_folder_that_holds_a_cited_file_is_walked(self, tmp_path: Path, capsys) -> None:
        # every cited file under scripts/, package.json at the walk root: scripts/ is the package's code
        files = {"package.json": "{}", "scripts/cli.ts": "export function run() {}\n",
                 "scripts/util.ts": "export function helper() {}\n",
                 "example/old.ts": "export function oldApi() {}\n"}
        entries = [{"export_name": "run", "source_file": "scripts/cli.ts", "source_line": 1}]
        assert _found(tmp_path, capsys, files, ["helper", "oldApi"], entries) == {
            "helper": ("scripts/util.ts:1", ["scripts/util.ts:1"]), "oldApi": (None, [])}

    def test_a_cited_file_in_a_first_folder_skip_is_read(self, tmp_path: Path, capsys) -> None:
        # the skip is the walk's alone: a file the map cites under scripts/ is read, below the walk root or not
        files = {"package.json": "{}", "src/index.ts": "export function run() {}\n",
                 "scripts/build.ts": "export function build() {}\n"}
        entries = [{"export_name": "run", "source_file": "src/index.ts", "source_line": 1},
                   {"export_name": "build", "source_file": "scripts/build.ts", "source_line": 1}]
        assert _defined_at(tmp_path / "ts", capsys, files, ["build"], entries) == {"build": "scripts/build.ts:1"}
        files = {**PKG, "pkg/scripts/tool.py": "def tool():\n    pass\n"}
        entries = [MAIN_ENTRY, {"export_name": "tool", "source_file": "pkg/scripts/tool.py", "source_line": 1}]
        assert _defined_at(tmp_path / "py", capsys, files, ["tool"], entries) == {"tool": "pkg/scripts/tool.py:1"}

    def test_the_skips_are_judged_below_the_walk_root(self, tmp_path: Path, capsys) -> None:
        # the source root itself sits in a tests/ folder, and the walk root in an examples/ one
        files = {"examples/pkg/__init__.py": "", "examples/pkg/main.py": "def main():\n    pass\n",
                 "examples/pkg/m.py": "class X:\n    pass\n"}
        entries = [{"export_name": "main", "source_file": "examples/pkg/main.py", "source_line": 1}]
        assert _defined_at(tmp_path / "tests", capsys, files, ["X"], entries) == {"X": "examples/pkg/m.py:1"}

    @pytest.mark.parametrize("rel", [
        "pkg/tests/m.py", "pkg/dist/m.js", "pkg/build/m.py", "pkg/vendor/m.py", "pkg/node_modules/m.js",
        "pkg/.hidden/m.py",
    ], ids=lambda rel: rel.replace("/", "-"))
    def test_a_cited_file_in_any_skipped_folder_is_read(self, tmp_path: Path, capsys, rel: str) -> None:
        """#924: the walk alone skips these folders. A file the map cites in one settles its name's
        defined_at, while a name no entry cites, declared in that file or beside it, is still not found."""
        sibling = rel.replace("/m.", "/n.")
        files = {**PKG, rel: _declares(rel) + _declares(rel).replace("X", "Y"),
                 sibling: _declares(sibling).replace("X", "Z")}
        entries = [MAIN_ENTRY, {"export_name": "X", "source_file": rel, "source_line": 1}]
        assert _found(tmp_path, capsys, files, ["X", "Y", "Z"], entries) == {
            "X": (f"{rel}:1", None), "Y": (None, []), "Z": (None, [])}

    @pytest.mark.parametrize("rel", [
        "pkg/tests/test_m.py", "pkg/docs/m.test.ts", "pkg/dist/m.min.js", "pkg/conftest.py", "pkg/m.spec.js",
    ], ids=lambda rel: rel.replace("/", "-"))
    def test_a_cited_test_file_is_still_not_read(self, tmp_path: Path, capsys, rel: str) -> None:
        # whatever its folder, a test file, a test configuration file or a minified bundle is never read
        files = {**PKG, rel: _declares(rel)}
        entries = [MAIN_ENTRY, {"export_name": "X", "source_file": rel, "source_line": 1}]
        assert _found(tmp_path, capsys, files, ["X"], entries) == {"X": (None, [])}

    def test_a_cited_file_under_a_nested_docs_folder_settles_defined_at(self, tmp_path: Path, capsys) -> None:
        """#924, Storybook 10.3.5: the map's entries share only `code/`, so the walk root is `code/` and
        `addons/docs/` lies two folders below it. The cited file settles CheckboxControl, and the walk finds
        RadioControl, which no entry cites, in the same addon."""
        files = {"code/package.json": "{}", "code/core/package.json": "{}",
                 "code/core/src/index.ts": "export function start() {}\n",
                 "code/addons/docs/package.json": "{}",
                 "code/addons/docs/src/controls.ts": "import { x } from './x';\n\nexport const CheckboxControl = 1;\n",
                 "code/addons/docs/src/blocks/radio.ts": "export const RadioControl = 2;\n"}
        entries = [{"export_name": "start", "source_file": "code/core/src/index.ts", "source_line": 1},
                   {"export_name": "CheckboxControl", "source_file": "code/addons/docs/src/controls.ts",
                    "source_line": 3}]
        assert _found(tmp_path, capsys, files, ["CheckboxControl", "RadioControl"], entries) == {
            "CheckboxControl": ("code/addons/docs/src/controls.ts:3", None),
            "RadioControl": ("code/addons/docs/src/blocks/radio.ts:1", ["code/addons/docs/src/blocks/radio.ts:1"])}

    @pytest.mark.parametrize("folder", ["docs", "examples", "benchmarks"])
    def test_a_docs_folder_that_holds_a_cited_file_is_walked(self, tmp_path: Path, capsys, folder: str) -> None:
        # right below the walk root, a first-folder skip like scripts/: its cited file is read and it is walked
        files = {"package.json": "{}", "src/index.ts": "export function run() {}\n",
                 f"{folder}/x.ts": "export function shown() {}\n", f"{folder}/y.ts": "export function also() {}\n"}
        entries = [{"export_name": "run", "source_file": "src/index.ts", "source_line": 1},
                   {"export_name": "shown", "source_file": f"{folder}/x.ts", "source_line": 1}]
        assert _found(tmp_path, capsys, files, ["shown", "also"], entries) == {
            "shown": (f"{folder}/x.ts:1", None), "also": (f"{folder}/y.ts:1", [f"{folder}/y.ts:1"])}

    def test_clustered_entries_widen_to_the_package_root(self, tmp_path: Path, capsys) -> None:
        # every entry under cognee/api/v1/: the walk still reads cognee/modules/
        files = {"cognee/__init__.py": "", "cognee/api/__init__.py": "", "cognee/api/v1/__init__.py": "",
                 "cognee/api/v1/add/__init__.py": "", "cognee/api/v1/add/add.py": "async def add(data):\n    pass\n",
                 "cognee/api/v1/search/search.py": "async def search(q):\n    pass\n",
                 "cognee/modules/pipelines/task.py": "class Task:\n    pass\n"}
        entries = [{"export_name": "add", "source_file": "cognee/api/v1/add/add.py", "source_line": 1},
                   {"export_name": "search", "source_file": "cognee/api/v1/search/search.py", "source_line": 1}]
        assert _defined_at(tmp_path, capsys, files, ["Task"], entries) == {"Task": "cognee/modules/pipelines/task.py:1"}

    def test_an_entry_outside_every_package_is_left_out(self, tmp_path: Path, capsys) -> None:
        # a script and a setup.py beside the package do not widen the walk to the source root
        files = {**PKG, "scripts/tool.py": "def tool():\n    pass\n", "setup.py": "setup()\n",
                 "other/__init__.py": "", "other/x.py": "class X:\n    pass\n",
                 "pkg/sub/y.py": "class Y:\n    pass\n"}
        entries = [MAIN_ENTRY, {"export_name": "tool", "source_file": "scripts/tool.py", "source_line": 1},
                   {"export_name": "setup", "source_file": "setup.py", "source_line": 1}]
        # X lives in a sibling package, Y in the package the entries cite
        assert _defined_at(tmp_path, capsys, files, ["X", "Y"], entries) == {"X": None, "Y": "pkg/sub/y.py:1"}

    def test_a_stray_init_at_the_source_root_makes_no_package_of_the_tree(self, tmp_path: Path, capsys) -> None:
        # the source root's own __init__.py: the script beside the package stays outside every package
        files = {**PKG, "__init__.py": "", "scripts/tool.py": "def tool():\n    pass\n",
                 "other/__init__.py": "", "other/x.py": "class X:\n    pass\n",
                 "pkg/sub/y.py": "class Y:\n    pass\n"}
        entries = [MAIN_ENTRY, {"export_name": "tool", "source_file": "scripts/tool.py", "source_line": 1}]
        assert _defined_at(tmp_path, capsys, files, ["X", "Y"], entries) == {"X": None, "Y": "pkg/sub/y.py:1"}

    def test_a_cited_file_outside_every_package_is_read(self, tmp_path: Path, capsys) -> None:
        files = {**PKG, "scripts/tool.py": "def tool():\n    pass\n"}
        entries = [MAIN_ENTRY, {"export_name": "tool", "source_file": "scripts/tool.py", "source_line": 1}]
        assert _defined_at(tmp_path, capsys, files, ["tool"], entries) == {"tool": "scripts/tool.py:1"}

    def test_with_no_entry_in_a_package_the_walk_reads_the_source_root(self, tmp_path: Path, capsys) -> None:
        files = {"lib/a/one.py": "", "lib/b/two.py": "", "lib/c/X.py": "class X:\n    pass\n",
                 "elsewhere/y.py": "class Y:\n    pass\n"}
        entries = [{"export_name": n, "source_file": f, "source_line": 1}
                   for n, f in (("one", "lib/a/one.py"), ("two", "lib/b/two.py"))]
        assert _defined_at(tmp_path, capsys, files, ["X", "Y"], entries) == {"X": "lib/c/X.py:1",
                                                                             "Y": "elsewhere/y.py:1"}

    def test_entries_in_two_packages_walk_the_folder_they_share(self, tmp_path: Path, capsys) -> None:
        files = {"src/a/__init__.py": "", "src/a/one.py": "", "src/b/__init__.py": "", "src/b/two.py": "",
                 "src/b/deep/x.py": "class X:\n    pass\n", "tools/x.py": "class Y:\n    pass\n"}
        entries = [{"export_name": n, "source_file": f, "source_line": 1}
                   for n, f in (("one", "src/a/one.py"), ("two", "src/b/two.py"))]
        assert _defined_at(tmp_path, capsys, files, ["X", "Y"], entries) == {"X": "src/b/deep/x.py:1", "Y": None}

    def test_a_folder_that_is_gone_starts_the_walk_above_it(self, tmp_path: Path, capsys) -> None:
        files = {**PKG, "pkg/c/x.py": "class X:\n    pass\n"}
        entries = [{"export_name": "gone", "source_file": "pkg/gone/deeper/g.py", "source_line": 1}]
        assert _defined_at(tmp_path, capsys, files, ["X"], entries) == {"X": "pkg/c/x.py:1"}

    def test_a_typescript_walk_root_is_the_nearest_package_json(self, tmp_path: Path, capsys) -> None:
        files = {"package.json": "{}", "packages/a/package.json": "{}",
                 "packages/a/src/index.ts": "export function run() {}\n",
                 "packages/a/lib/task.ts": "export class Task {}\n",
                 "packages/b/package.json": "{}", "packages/b/src/other.ts": "export class Other {}\n"}
        entries = [{"export_name": "run", "source_file": "packages/a/src/index.ts", "source_line": 1}]
        assert _defined_at(tmp_path, capsys, files, ["Task", "Other"], entries) == {
            "Task": "packages/a/lib/task.ts:1", "Other": None}

    def test_the_walk_root_warns_nothing(self, tmp_path: Path, capsys) -> None:
        """os.path.commonprefix, which Python 3.15 deprecates, found the shared folder and warned on each run."""
        files = {"package.json": "{}", "packages/a/package.json": "{}",
                 "packages/a/src/index.ts": "export function run() {}\n",
                 "packages/a/src/util.ts": "export function util() {}\n",
                 "packages/a/lib/task.ts": "export class Task {}\n"}
        entries = [{"export_name": "run", "source_file": "packages/a/src/index.ts", "source_line": 1},
                   {"export_name": "util", "source_file": "packages/a/src/util.ts", "source_line": 1}]
        with warnings.catch_warnings():
            warnings.simplefilter("error", DeprecationWarning)
            assert _defined_at(tmp_path, capsys, files, ["Task"], entries) == {"Task": "packages/a/lib/task.ts:1"}

    @pytest.mark.parametrize("folders, expected", [
        ([("packages", "a", "src"), ("packages", "a", "lib")], ["packages", "a"]),
        ([("packages", "a"), ("packages", "ab")], ["packages"]),
        ([("src",), ("lib",)], []),
    ], ids=["shared-folders", "no-partial-segment", "none-shared"])
    def test_common_prefix_compares_whole_segments(self, folders, expected) -> None:
        assert mod._common_prefix(folders) == expected

    # #1007: oms-uitripled's shape. The entries span two packages and `packages/` holds no package.json, so the
    # walk root is the source root, and the docs app keeps a copy of the provider file the brief leaves out.
    PROVIDER = "packages/components/react-shadcn/src/ui-library-provider.tsx"
    DOCS_COPY = "apps/docs/components/ui-library-provider.tsx"
    UITRIPLED = {
        "package.json": "{}\n", "packages/components/react-shadcn/package.json": "{}\n",
        "packages/cli/package.json": "{}\n", "apps/docs/package.json": "{}\n",
        PROVIDER: "import React from 'react';\n" + "\n" * 12
        + "export interface UILibraryContextValue {\n  lib: string;\n}\nexport function UILibraryProvider() {}\n",
        DOCS_COPY: "import React from 'react';\n" + "\n" * 12
        + "export interface UILibraryContextValue {\n  lib: string;\n}\nexport function DocsOnly() {}\n",
        "packages/cli/src/add.ts": "export function add() {}\n",
    }
    UITRIPLED_ENTRIES = [{"export_name": "UILibraryProvider", "source_file": PROVIDER, "source_line": 17},
                         {"export_name": "add", "source_file": "packages/cli/src/add.ts", "source_line": 1}]

    @pytest.mark.parametrize("brief, expected", [
        (None, (None, [f"{DOCS_COPY}:14", f"{PROVIDER}:14"])),
        ("scope:\n  include:\n    - packages/**\n", (f"{PROVIDER}:14", [f"{PROVIDER}:14"])),
        ("scope:\n  exclude:\n    - ./apps/**\n", (f"{PROVIDER}:14", [f"{PROVIDER}:14"])),
        ("scope:\n  include:\n    - '**'\n  exclude:\n    - apps/**\n---\n", (f"{PROVIDER}:14", [f"{PROVIDER}:14"])),
        # no file in scope declares it: the files the brief scopes out keep their declarations
        ("scope:\n  include:\n    - packages/cli/**\n    - 3\n", (None, [f"{DOCS_COPY}:14", f"{PROVIDER}:14"])),
        ("name: uitripled\n", (None, [f"{DOCS_COPY}:14", f"{PROVIDER}:14"])),
    ], ids=["no-brief", "include", "exclude", "both-and-a-closing-document-marker", "only-out-of-scope",
            "no-scope"])
    def test_a_brief_leaves_the_files_it_scopes_out_from_the_walk(self, tmp_path: Path, capsys, brief: str | None,
                                                                  expected: tuple) -> None:
        # the copy no scope.include glob covers, or a scope.exclude glob matches, declares nothing beside the file
        # in scope: the one declaration in scope is the defined_at, an Info documented extra instead of a Medium
        # homonym
        out = _found(tmp_path, capsys, self.UITRIPLED, ["UILibraryContextValue"], self.UITRIPLED_ENTRIES,
                     brief=brief)
        assert out == {"UILibraryContextValue": expected}

    def test_a_name_declared_only_outside_the_brief_keeps_its_declaration(self, tmp_path: Path, capsys) -> None:
        # #1007 review: a scoped-out file declares a name no file in scope declares, as without a brief, so an
        # internal name stays a documented extra and a function the brief scopes out keeps the file the gap
        # ledger's scoped-out record names; an untokenizable copy the brief scopes out makes no name unsure
        # beside its declaration in scope
        files = {**PKG, "pkg/internal/__init__.py": "", "pkg/internal/helper.py": "class Helper:\n    pass\n",
                 "pkg/core.py": "class Config:\n    pass\n", "pkg/internal/broken.py": "Config = (\n"}
        brief = "scope:\n  exclude:\n    - pkg/internal/**\n"
        assert _found(tmp_path / "a", capsys, files, ["Helper", "Config"], [MAIN_ENTRY], brief=brief) == {
            "Helper": ("pkg/internal/helper.py:1", ["pkg/internal/helper.py:1"]),
            "Config": ("pkg/core.py:1", ["pkg/core.py:1"])}
        assert _found(tmp_path / "b", capsys, files, ["Helper", "Config"], [MAIN_ENTRY]) == {
            "Helper": ("pkg/internal/helper.py:1", ["pkg/internal/helper.py:1"]),
            "Config": (None, ["pkg/core.py:1"])}

    def test_a_brief_leaves_a_cited_file_and_an_alias_in_the_walk(self, tmp_path: Path, capsys) -> None:
        brief = "scope:\n  include:\n    - packages/**\n"
        # a file the name's entry cites settles it wherever it lies
        cited = [*self.UITRIPLED_ENTRIES, {"export_name": "UILibraryContextValue", "source_file": self.DOCS_COPY,
                                           "source_line": 14}]
        assert _found(tmp_path / "a", capsys, self.UITRIPLED, ["UILibraryContextValue"], cited, brief=brief) == {
            "UILibraryContextValue": (f"{self.DOCS_COPY}:14", None)}
        # the suspects' walk reads the files the brief scopes out: a rename there of the cited declaration
        # stays an alias, never a fabricated signature
        files = {**self.UITRIPLED, "packages/cli/src/api.ts": "export interface API_Entry {}\n",
                 "apps/docs/root.ts": "export type { API_Entry as Entry } from '../../packages/cli/src/api';\n"}
        entries = [*self.UITRIPLED_ENTRIES, {"export_name": "Entry", "source_file": "packages/cli/src/api.ts",
                                             "source_line": 1}]
        out = _classified(tmp_path / "b", capsys, files, ["Entry"], entries, brief=brief)["Entry"]
        assert (out["fabricated"], out["reason"], out["defined_at"], out["renames"]) == (
            False, "aliased", "apps/docs/root.ts:1", "API_Entry")

    def test_a_homonym_needs_a_cited_file(self, tmp_path: Path, capsys) -> None:
        files = {**PKG, "pkg/a.py": "class Config:\n    pass\n", "pkg/b.py": "\nConfig = dict\n",
                 "pkg/c.py": "from .a import Config\n"}
        # two walked files declare it: no single declaration
        assert _defined_at(tmp_path, capsys, files, ["Config"]) == {"Config": None}
        # a cited file that declares it settles it
        cited = [MAIN_ENTRY, {"export_name": "Config", "source_file": "pkg/b.py", "source_line": 2}]
        assert _defined_at(tmp_path, capsys, files, ["Config"], cited) == {"Config": "pkg/b.py:2"}
        # a cited file that only imports it does not
        cited = [MAIN_ENTRY, {"export_name": "Config", "source_file": "pkg/c.py", "source_line": 1}]
        assert _defined_at(tmp_path, capsys, files, ["Config"], cited) == {"Config": None}

    @pytest.mark.parametrize("rel, text, name, line", [
        ("pkg/low_level.py", "from .models import DataPoint\n", "low_level", 1),
        ("pkg/tools/__init__.py", "", "tools", 1),
        ("pkg/web/helpers.ts", "export const a = 1;\n", "helpers", 1),
        ("pkg/web/widgets/index.js", "module.exports = {};\n", "widgets", 1),
        ("pkg/ops/run_tasks.py", "import asyncio\n\n\nasync def run_tasks(tasks):\n    pass\n", "run_tasks", 4),
    ], ids=["module", "package", "ts-module", "js-index", "a-line-of-it-first"])
    def test_a_module_or_package_declares_its_name(self, tmp_path: Path, capsys, rel: str, text: str, name: str,
                                                    line: int) -> None:
        files = {**PKG, rel: text}
        assert _defined_at(tmp_path, capsys, files, [name], [MAIN_ENTRY, TS_ENTRY]) == {name: f"{rel}:{line}"}

    @pytest.mark.parametrize("rel", ["pkg/low_level.pyi", "pkg/low_level.txt", "pkg/low_level.d.ts",
                                     "pkg/tests/low_level.py", "pkg/low_level/__main__.py", "low_level.py"])
    def test_any_other_file_is_no_module(self, tmp_path: Path, capsys, rel: str) -> None:
        files = {**PKG, rel: ""}
        assert _defined_at(tmp_path, capsys, files, ["low_level"], [MAIN_ENTRY, TS_ENTRY]) == {"low_level": None}

    @pytest.mark.parametrize("kind", VALID_INVENTORY_KINDS)
    def test_a_documented_callable_or_class_takes_no_module_so_named(self, tmp_path: Path, capsys,
                                                                      kind: str) -> None:
        """#698: a removed `client()` does not hide behind `pkg/client.py`. A name the inventory gives a
        function, hook, class, interface, enum or type kind takes no line 1 from a module so named, in
        `defined_at` or in `declared_in`; any other kind keeps it (the inventory has no `module` kind, and a
        `method` is never stale)."""
        files = {**PKG, "pkg/client.py": "def other():\n    pass\n"}
        out = _found(tmp_path, capsys, files, ["client"], inventory={"client": kind})
        if kind in {"function", "hook", "class", "interface", "enum", "type"}:
            assert out == {"client": (None, [])}
        else:
            assert out == {"client": ("pkg/client.py:1", ["pkg/client.py:1"])}

    @pytest.mark.parametrize("rel, name, text", [
        ("pkg/widgets/__init__.py", "widgets", ""),
        ("pkg/web/useThing.ts", "useThing", "export const other = 1;\n"),
        ("pkg/web/Store/index.js", "Store", "exports.other = 1;\n// export default Store\n"),
    ], ids=["package", "ts-module", "js-index"])
    def test_a_package_or_ts_module_follows_the_same_rule(self, tmp_path: Path, capsys, rel: str, name: str,
                                                          text: str) -> None:
        files = {**PKG, rel: text}
        assert _found(tmp_path / "a", capsys, files, [name], [MAIN_ENTRY, TS_ENTRY], {name: "hook"}) == {
            name: (None, [])}
        assert _found(tmp_path / "b", capsys, files, [name], [MAIN_ENTRY, TS_ENTRY], {name: "constant"}) == {
            name: (f"{rel}:1", [f"{rel}:1"])}

    @pytest.mark.parametrize("rel, text, kind", [
        ("pkg/web/useThing.ts", "import { x } from './x';\n\nexport default function () {}\n", "hook"),
        ("pkg/web/Store.ts", "export default class {}\n", "class"),
        ("pkg/web/answer.ts", "export default () => 1;\n", "function"),
        ("pkg/web/legacy.js", "module.exports = function () {};\n", "function"),
        ("pkg/web/Thing/index.js", "module.exports = class {};\n", "class"),
    ], ids=["export-default-function", "export-default-class", "export-default-arrow", "module-exports-function",
            "module-exports-class"])
    def test_a_ts_js_file_that_is_the_export_keeps_its_module(self, tmp_path: Path, capsys, rel: str, text: str,
                                                              kind: str) -> None:
        # the file itself is the documented function or class, whatever kind the inventory gives it
        name = mod._module_name(tuple(rel.split("/")))
        files = {**PKG, rel: text}
        assert _found(tmp_path / "walk", capsys, files, [name], [MAIN_ENTRY, TS_ENTRY], {name: kind}) == {
            name: (f"{rel}:1", [f"{rel}:1"])}
        # a cited file: an entry that cites it and a file-less one leave the name unchecked, and looked up
        entries = [MAIN_ENTRY, TS_ENTRY, {"export_name": name, "source_file": rel, "source_line": 1},
                   {"export_name": name}]
        assert _found(tmp_path / "cited", capsys, files, [name], entries, {name: kind}) == {name: (f"{rel}:1", None)}

    def test_a_removed_interface_behind_its_module_is_no_declaration(self, tmp_path: Path, capsys) -> None:
        files = {"package.json": "{}", "src/index.ts": "export function run() {}\n",
                 "src/UserProfile.ts": "export interface Other {}\n"}
        entries = [{"export_name": "run", "source_file": "src/index.ts", "source_line": 1}]
        assert _found(tmp_path, capsys, files, ["UserProfile"], entries, {"UserProfile": "interface"}) == {
            "UserProfile": (None, [])}

    def test_a_method_kind_is_not_read(self, tmp_path: Path, capsys) -> None:
        # a documented module that shares a method's name keeps its module
        files = {**PKG, "pkg/tasks/__init__.py": "from .queue import Queue\n"}
        hit = {"tasks": ("pkg/tasks/__init__.py:1", ["pkg/tasks/__init__.py:1"])}
        assert _found(tmp_path / "a", capsys, files, ["tasks"], inventory={"tasks": ("constant", "method")}) == hit
        assert _found(tmp_path / "b", capsys, files, ["tasks"], inventory={"tasks": "method"}) == hit

    def test_a_module_whose_text_holds_the_name_is_no_declaration(self, tmp_path: Path, capsys) -> None:
        files = {**PKG, "pkg/client.py": '"""The client module."""\nclient_id = 1\n\n\ndef other():\n    pass\n'}
        assert _found(tmp_path, capsys, files, ["client"], inventory={"client": "function"}) == {"client": (None, [])}

    def test_without_the_flag_or_an_entry_the_module_still_counts(self, tmp_path: Path, capsys) -> None:
        files = {**PKG, "pkg/client.py": "def other():\n    pass\n", "pkg/widgets/__init__.py": ""}
        hit = {"client": ("pkg/client.py:1", ["pkg/client.py:1"]),
               "widgets": ("pkg/widgets/__init__.py:1", ["pkg/widgets/__init__.py:1"])}
        # no --inventory: as before #698
        assert _found(tmp_path / "a", capsys, files, ["client", "widgets"]) == hit
        # an inventory with no entry for the names, or another kind
        assert _found(tmp_path / "b", capsys, files, ["client", "widgets"], inventory={"other": "function"}) == hit
        assert _found(tmp_path / "c", capsys, files, ["client", "widgets"], inventory={"widgets": "constant"}) == hit

    def test_any_callable_kind_of_several_drops_the_module(self, tmp_path: Path, capsys) -> None:
        files = {**PKG, "pkg/client.py": "def other():\n    pass\n"}
        for kinds in (("constant", "function"), ("class", "type")):
            assert _found(tmp_path / kinds[0], capsys, files, ["client"], inventory={"client": kinds}) == {
                "client": (None, [])}, kinds

    def test_a_module_entry_keeps_the_module(self, tmp_path: Path, capsys) -> None:
        # the map types it a module or package: the inventory's kind, which has no `module`, does not overrule it
        files = {**PKG, "pkg/pipelines/__init__.py": "from .tasks import Task\n",
                 "pkg/pipelines/tasks.py": "class Task:\n    pass\n", "pkg/tools.py": "import os\n",
                 "pkg/client.py": "def other():\n    pass\n"}
        entries = [MAIN_ENTRY,
                   {"export_name": "pipelines", "export_type": "module", "source_file": "pkg/pipelines/__init__.py",
                    "source_line": 1},
                   {"export_name": "tools", "export_type": " Package "}, {"export_name": "tools"}]
        out = _found(tmp_path, capsys, files, ["pipelines", "tools", "client"], entries,
                     {"pipelines": "class", "tools": "function", "client": "function"})
        # a cited file settles pipelines; the walk finds tools; only a name's own entries keep its module
        assert out == {"pipelines": ("pkg/pipelines/__init__.py:1", None),
                       "tools": ("pkg/tools.py:1", ["pkg/tools.py:1"]), "client": (None, [])}

    def test_a_cited_module_so_named_is_no_declaration_either(self, tmp_path: Path, capsys) -> None:
        # an entry that cites the module and a file-less one: the name is unchecked, and looked up
        files = {**PKG, "pkg/client.py": "def other():\n    pass\n"}
        entries = [MAIN_ENTRY, {"export_name": "client", "export_type": "function", "source_file": "pkg/client.py",
                                "source_line": 1}, {"export_name": "client"}]
        assert _found(tmp_path / "a", capsys, files, ["client"], entries) == {"client": ("pkg/client.py:1", None)}
        assert _found(tmp_path / "b", capsys, files, ["client"], entries, {"client": "function"}) == {
            "client": (None, [])}

    def test_a_homonym_with_its_module_settles_on_the_declaration(self, tmp_path: Path, capsys) -> None:
        files = {**PKG, "pkg/client.py": "def other():\n    pass\n", "pkg/api.py": "def client():\n    pass\n"}
        assert _found(tmp_path / "a", capsys, files, ["client"]) == {
            "client": (None, ["pkg/api.py:1", "pkg/client.py:1"])}
        assert _found(tmp_path / "b", capsys, files, ["client"], inventory={"client": "function"}) == {
            "client": ("pkg/api.py:1", ["pkg/api.py:1"])}

    def test_a_declaration_in_the_module_still_counts(self, tmp_path: Path, capsys) -> None:
        files = {**PKG, "pkg/ops/run_tasks.py": "import asyncio\n\n\nasync def run_tasks(tasks):\n    pass\n"}
        assert _defined_at(tmp_path, capsys, files, ["run_tasks"], inventory={"run_tasks": "function"}) == {
            "run_tasks": "pkg/ops/run_tasks.py:4"}

    def test_the_whole_validator_result_is_an_inventory(self, tmp_path: Path, capsys) -> None:
        # validate-inventory.py's stdout result: the inventory under `inventory`
        src = tmp_path / "src"
        for rel, text in {**PKG, "pkg/client.py": "def other():\n    pass\n"}.items():
            _write_text(src, rel, text)
        names = _write_json(tmp_path / "names.json", ["client"])
        prov = _write_json(tmp_path / "provenance-map.json", {"entries": [MAIN_ENTRY]})
        inventory = _write_json(tmp_path / "result.json", {"valid": True, "violations": [], "inventory": {
            "exports": ["not an item", {"name": "client"}, {"name": 3, "kind": "function"},
                        {"name": "client", "kind": "Function"}], "references": []}})
        assert mod.main(["classify-stale", "--names", str(names), "--provenance", str(prov), "--source-root", str(src),
                         "--inventory", str(inventory)]) == 0
        [out] = json.loads(capsys.readouterr().out)
        assert (out["defined_at"], out["declared_in"]) == (None, [])

    def test_declared_in_lists_every_walked_declaration(self, tmp_path: Path, capsys) -> None:
        files = {**PKG, "pkg/models/Task.py": "from .base import Base\n\n\nclass Task(Base):\n    pass\n",
                 "pkg/tasks/task.py": "class Task:\n    pass\n", "pkg/tasks/__init__.py": "from .task import Task\n",
                 "pkg/tools.py": "", "pkg/tools/__init__.py": "", "pkg/one.py": "class One:\n    pass\n",
                 "pkg/app.py": "def update():\n    pass\n"}
        entries = [MAIN_ENTRY, {"export_name": "One", "source_file": "pkg/one.py", "source_line": 1},
                   {"export_name": "App.update", "source_file": "pkg/app.py", "source_line": 1},
                   {"export_name": "Ghost", "source_file": "pkg/gone.py", "source_line": 1}]
        src = tmp_path / "src"
        for rel, text in files.items():
            _write_text(src, rel, text)
        names = _write_json(tmp_path / "names.json", ["Task", "tools", "Nowhere", "One", "App.update", "Ghost"])
        prov = _write_json(tmp_path / "provenance-map.json", {"entries": entries})
        assert mod.main(["classify-stale", "--names", str(names), "--provenance", str(prov),
                         "--source-root", str(src)]) == 0
        out = {o["name"]: (o["defined_at"], o["declared_in"]) for o in json.loads(capsys.readouterr().out)}
        assert out == {
            # a homonym: every walked declaration, sorted, and no defined_at
            "Task": (None, ["pkg/models/Task.py:4", "pkg/tasks/task.py:1"]),
            # a module beside a package of the same name
            "tools": (None, ["pkg/tools.py:1", "pkg/tools/__init__.py:1"]),
            "Nowhere": (None, []),
            # a cited hit needs no walk; a dotted or fabricated name is not looked up
            "One": ("pkg/one.py:1", None), "App.update": (None, None), "Ghost": (None, None),
        }

    def test_a_stub_and_its_implementation_are_one_declaring_file(self, tmp_path: Path, capsys) -> None:
        files = {**PKG, "pkg/task.py": "\n\nclass Task:\n    pass\n", "pkg/task.pyi": "class Task: ...\n",
                 "pkg/web/client.js": "class Client {}\nexports.Client = Client;\n",
                 "pkg/web/client.d.ts": "export declare class Client {}\n",
                 "pkg/web/only.d.ts": "export declare class Typed {}\n"}
        src = tmp_path / "src"
        for rel, text in files.items():
            _write_text(src, rel, text)
        names = _write_json(tmp_path / "names.json", ["Task", "Client", "Typed"])
        prov = _write_json(tmp_path / "provenance-map.json", {"entries": [MAIN_ENTRY, TS_ENTRY]})
        assert mod.main(["classify-stale", "--names", str(names), "--provenance", str(prov),
                         "--source-root", str(src)]) == 0
        out = {o["name"]: (o["defined_at"], o["declared_in"]) for o in json.loads(capsys.readouterr().out)}
        # the implementation stands for both; a stub with no implementation beside it stays
        assert out == {"Task": ("pkg/task.py:3", ["pkg/task.py:3"]),
                       "Client": ("pkg/web/client.js:1", ["pkg/web/client.js:1"]),
                       "Typed": ("pkg/web/only.d.ts:1", ["pkg/web/only.d.ts:1"])}

    def test_an_untokenizable_file_that_holds_the_name_makes_it_ambiguous(self, tmp_path: Path, capsys) -> None:
        files = {**PKG, "pkg/a.py": "class Task:\n    pass\n", "pkg/broken.py": "class Task(\n",
                 "pkg/c.py": "class Other:\n    pass\n", "pkg/d.py": "Other = (\n"}
        src = tmp_path / "src"
        for rel, text in files.items():
            _write_text(src, rel, text)
        names = _write_json(tmp_path / "names.json", ["Task", "Other", "Plain"])
        prov = _write_json(tmp_path / "provenance-map.json", {"entries": [MAIN_ENTRY]})
        _write_text(src, "pkg/e.py", "class Plain:\n    pass\n")
        assert mod.main(["classify-stale", "--names", str(names), "--provenance", str(prov),
                         "--source-root", str(src)]) == 0
        out = {o["name"]: (o["defined_at"], o["declared_in"]) for o in json.loads(capsys.readouterr().out)}
        # broken.py may declare Task and d.py Other; neither holds Plain, which stays unique
        assert out == {"Task": (None, ["pkg/a.py:1"]), "Other": (None, ["pkg/c.py:1"]),
                       "Plain": ("pkg/e.py:1", ["pkg/e.py:1"])}

    def test_only_the_families_the_map_cites_are_read(self, tmp_path: Path, capsys) -> None:
        files = {**PKG, "pkg/ui/task.ts": "export interface Task {}\n", "pkg/lib.rs": "pub struct Task;\n"}
        # a Python map never reads a TS/JS file
        assert _defined_at(tmp_path, capsys, files, ["Task"]) == {"Task": None}
        # a map that cites no Python or TS/JS file reads nothing
        rust = [{"export_name": "lib", "source_file": "pkg/lib.rs", "source_line": 1}]
        assert _defined_at(tmp_path, capsys, {"pkg/task.py": "class Task:\n    pass\n"}, ["Task"], rust) == \
            {"Task": None}

    def test_a_fabricated_name_is_not_looked_up(self, tmp_path: Path, capsys) -> None:
        files = {**PKG, "pkg/other.py": "class Ghost:\n    pass\n"}
        entries = [MAIN_ENTRY, {"export_name": "Ghost", "source_file": "pkg/gone.py", "source_line": 3}]
        src = tmp_path / "src"
        for rel, text in files.items():
            _write_text(src, rel, text)
        names = _write_json(tmp_path / "names.json", ["Ghost"])
        prov = _write_json(tmp_path / "provenance-map.json", {"entries": entries})
        mod.main(["classify-stale", "--names", str(names), "--provenance", str(prov), "--source-root", str(src)])
        [out] = json.loads(capsys.readouterr().out)
        assert (out["fabricated"], out["defined_at"]) == (True, None)
        assert "renames" not in out

    # #886: oms-storybook's `export type { API_Entry as Entry }`, with `Entry` cited at the declaration it renames
    # (`defaults` is for the type-assertion probe: a name the cited file declares)
    TS_API = {"pkg/package.json": "{}\n", "pkg/api.ts": "export interface API_Entry {}\nexport const defaults = {};\n"}
    ENTRY = [{"export_name": "Entry", "source_file": "pkg/api.ts", "source_line": 1}]

    @staticmethod
    def _verdict(out: dict) -> tuple:
        return out["fabricated"], out["reason"], out["defined_at"], out["declared_in"]

    @pytest.mark.parametrize("root, line", [
        ("export type {\n  API_Entry as Entry,\n} from './api';\n", 2),
        ("export { API_Entry as Entry };\n", 1),
        ("import type { API_Entry } from './api';\n\nexport { API_Entry as Entry };\n", 3),
    ], ids=["multi-line-list", "one-line-list", "local-list-after-its-import"])
    def test_an_export_list_alias_of_the_cited_declaration_is_not_fabricated(self, tmp_path: Path, capsys,
                                                                            root: str, line: int) -> None:
        out = _classified(tmp_path, capsys, {**self.TS_API, "pkg/root.ts": root}, ["Entry"], self.ENTRY)["Entry"]
        alias = f"pkg/root.ts:{line}"
        assert self._verdict(out) == (False, "aliased", alias, [alias])
        assert out["source"] == "pkg/api.ts:1"  # the citation itself is unchanged
        assert out["renames"] == "API_Entry"  # #911: the name the alias renames, for test-skill's gap

    @pytest.mark.parametrize("init, line", [
        ("from .impl import _Impl as Impl\n", 1),
        ("from .impl import (\n    _Impl as Impl,\n)\n", 2),
        ("from .impl import _A, \\\n    _Impl as Impl\n", 2),
    ], ids=["one-line", "parenthesized", "backslash-continued"])
    def test_a_python_import_alias_of_the_cited_declaration_is_not_fabricated(self, tmp_path: Path, capsys,
                                                                             init: str, line: int) -> None:
        files = {"pkg/__init__.py": init, "pkg/impl.py": "class _Impl:\n    pass\n\n\nclass _A:\n    pass\n"}
        entries = [{"export_name": "Impl", "source_file": "pkg/impl.py", "source_line": 1}]
        out = _classified(tmp_path, capsys, files, ["Impl"], entries)["Impl"]
        alias = f"pkg/__init__.py:{line}"
        assert self._verdict(out) == (False, "aliased", alias, [alias])
        assert out["renames"] == "_Impl"

    def test_an_alias_beside_a_homonym_is_at_the_alias(self, tmp_path: Path, capsys) -> None:
        files = {**self.TS_API, "pkg/a.ts": "export interface Entry {}\n",
                 "pkg/root.ts": "export { API_Entry as Entry };\n"}
        out = _classified(tmp_path, capsys, files, ["Entry"], self.ENTRY)["Entry"]
        assert self._verdict(out) == (False, "aliased", "pkg/root.ts:1", ["pkg/a.ts:1", "pkg/root.ts:1"])

    def test_a_cited_module_with_no_default_export_does_not_settle_a_suspect(self, tmp_path: Path,
                                                                            capsys) -> None:
        # `api.ts` is the module `api`, which would settle `api` at its line 1 before the walk found the alias
        files = {"pkg/package.json": "{}\n", "pkg/api.ts": "export function createApi() {}\n",
                 "pkg/root.ts": "export { createApi as api } from './api';\n"}
        entries = [{"export_name": "api", "source_file": "pkg/api.ts", "source_line": 1}]
        out = _classified(tmp_path, capsys, files, ["api"], entries)["api"]
        assert self._verdict(out) == (False, "aliased", "pkg/root.ts:1", ["pkg/root.ts:1"])

    # #910: every form that renames the cited declaration, its `L` resolved through the rename's `from` or the
    # import that binds it. `Impl` is cited at `pkg/impl.py:1` unless a row says otherwise.
    PY_IMPL = {"pkg/__init__.py": "", "pkg/impl.py": "class _Impl:\n    pass\n"}
    API_DEFAULT = "export interface API_Entry {}\nexport default API_Entry;\n"
    BUTTON = {"pkg/package.json": "{}\n",
              "pkg/Button.tsx": "export function ButtonComponent() {}\nexport default ButtonComponent;\n"}
    PURE = {"pkg/__init__.py": "", "pkg/_pure.py": "class _Impl:\n    pass\n"}
    # #954: a rename of a rename across files, `Impl` cited at `pkg/impl/_core.py:1`, `Entry` at `pkg/api.ts:1`
    PY_CHAIN = {"pkg/__init__.py": "from .impl import _Impl as Impl\n",
                "pkg/impl/__init__.py": "from ._core import _CoreImpl as _Impl\n",
                "pkg/impl/_core.py": "class _CoreImpl:\n    pass\n"}
    TS_CHAIN = {**TS_API, "pkg/internal.ts": "export { API_Entry as Internal } from './api';\n",
                "pkg/root.ts": "export { Internal as Entry } from './internal';\n"}
    # a middle file that renames `L` and declares none at column 0: a compatibility try/except import, an import
    # then a plain re-export, and three steps (`Impl` cited at `pkg/_core.py:1`) mixing a column-0 import, a
    # try/except import and a `L = M.L2`
    PY_CHAIN_TRY = {**PY_CHAIN, "pkg/impl/_pure.py": "class _CoreImpl:\n    pass\n",
                    "pkg/impl/__init__.py": "try:\n    from ._core import _CoreImpl as _Impl\n"
                                            "except ImportError:\n    from ._pure import _CoreImpl as _Impl\n"}
    TS_CHAIN_REEXPORT = {**TS_CHAIN,
                         "pkg/internal.ts": "import { API_Entry as Internal } from './api';\nexport { Internal };\n"}
    PY_CHAIN_MIXED = {"pkg/__init__.py": "from .mid import _Mid as Impl\n",
                      "pkg/mid.py": "try:\n    from ._deep import _Deep as _Mid\nexcept ImportError:\n    raise\n",
                      "pkg/_deep.py": "from . import _core\n_Deep = _core._CoreImpl\n",
                      "pkg/_core.py": "class _CoreImpl:\n    pass\n"}
    # a chain inside the renaming file: the first step's `L` has no module, and that file renames it again
    PY_CHAIN_SELF = {"pkg/__init__.py": "from ._core import _CoreImpl\n_Impl = _CoreImpl\nImpl = _Impl\n",
                     "pkg/_core.py": "class _CoreImpl:\n    pass\n"}
    TS_CHAIN_SELF = {**TS_API, "pkg/api.ts": "export function createEntry() {}\n",
                     "pkg/root.ts": "import { createEntry } from './api';\nconst inner = createEntry;\n"
                                    "export const Entry = inner;\n"}
    # #974: a middle file that exports as its default a bare `L` an import or a declaration of its own binds
    TS_CHAIN_DEFAULT = {**TS_API, "pkg/api.ts": "export function createEntry() {}\n",
                        "pkg/mid.ts": "import { createEntry } from './api';\nexport default createEntry;\n",
                        "pkg/root.ts": "export { default as Entry } from './mid';\n"}
    # #974: a documented `default` whose own line is `export default L`, `x` cited at `pkg/a.ts:1`
    TS_DEFAULT_OF_X = {"pkg/package.json": "{}\n", "pkg/a.ts": "export const x = 1;\n",
                       "pkg/b.ts": "import { x } from './a';\nexport default x;\n"}

    @pytest.mark.parametrize("files, name, cited, alias, declared_in", [
        # `default as NAME`: the cited file's column-0 `export default`, `export { X as default }` or
        # `exports.default =` (#929's rule)
        ({**TS_API, "pkg/root.ts": "export { default as Entry } from './api';\n",
          "pkg/api.ts": "interface API_Entry {}\nexport { API_Entry as default };\n"},
         "Entry", "pkg/api.ts", "pkg/root.ts:1", ["pkg/root.ts:1"]),
        ({**TS_API, "pkg/root.ts": "export { default as Entry } from './api';\n",
          "pkg/api.ts": "const API_Entry = {};\nexports.default = API_Entry;\n"},
         "Entry", "pkg/api.ts", "pkg/root.ts:1", ["pkg/root.ts:1"]),
        ({**TS_API, "pkg/root.ts": "export { default as Entry } from './api';\n", "pkg/api.ts": API_DEFAULT},
         "Entry", "pkg/api.ts", "pkg/root.ts:1", ["pkg/root.ts:1"]),
        ({"pkg/package.json": "{}\n", "pkg/index.ts": "export { default as Button } from './Button';\n",
          "pkg/Button.tsx": "function ButtonComponent() {}\nexport default ButtonComponent;\n"},
         "Button", "pkg/Button.tsx", "pkg/index.ts:1", ["pkg/Button.tsx:1", "pkg/index.ts:1"]),
        # `NAME = L`, `L` a bare identifier bound by an import of the cited file
        ({**TS_API, "pkg/root.ts": "import { defaults } from './api';\nexport const Entry = defaults;\n"},
         "Entry", "pkg/api.ts", "pkg/root.ts:2", ["pkg/root.ts:2"]),
        ({**TS_API, "pkg/api.ts": "export function createEntry() {}\n",
          "pkg/root.ts": "import { createEntry } from './api';\nlet Entry = createEntry\n"},
         "Entry", "pkg/api.ts", "pkg/root.ts:2", ["pkg/root.ts:2"]),
        ({**TS_API, "pkg/root.ts": "import type { API_Entry } from './api';\nexport type Entry = API_Entry;\n"},
         "Entry", "pkg/api.ts", "pkg/root.ts:2", ["pkg/root.ts:2"]),
        ({**PY_IMPL, "pkg/__init__.py": "from .impl import _Impl\n\nImpl = _Impl\n"},
         "Impl", "pkg/impl.py", "pkg/__init__.py:3", ["pkg/__init__.py:3"]),
        # an import that renames, then a plain re-export, at the export
        ({**TS_API, "pkg/root.ts": "import { API_Entry as Entry } from './api';\nexport { Entry };\n"},
         "Entry", "pkg/api.ts", "pkg/root.ts:2", ["pkg/root.ts:2"]),
        ({**TS_API, "pkg/root.ts": "import type { API_Entry as Entry } from './api';\nexport type { Entry };\n"},
         "Entry", "pkg/api.ts", "pkg/root.ts:2", ["pkg/root.ts:2"]),
        ({**TS_API, "pkg/api.ts": API_DEFAULT, "pkg/root.ts": "import Entry from './api';\nexport {\n  Entry,\n};\n"},
         "Entry", "pkg/api.ts", "pkg/root.ts:3", ["pkg/root.ts:3"]),
        # a string that is the whole side, and a comment that opens the line
        ({**TS_API, "pkg/root.ts": "export { API_Entry as \"Entry\" } from './api';\n"},
         "Entry", "pkg/api.ts", "pkg/root.ts:1", ["pkg/root.ts:1"]),
        ({**TS_API, "pkg/root.ts": "export { 'API_Entry' as Entry } from './api';\n"},
         "Entry", "pkg/api.ts", "pkg/root.ts:1", ["pkg/root.ts:1"]),
        ({**TS_API, "pkg/root.ts": "/* public */ export { API_Entry as Entry } from './api';\n"},
         "Entry", "pkg/api.ts", "pkg/root.ts:1", ["pkg/root.ts:1"]),
        # a compatibility import one level in a column-0 block: the first that passes (`_speedups` is a C
        # extension, unresolved, so step 1 passes it; `_new` too)
        ({**PURE, "pkg/__init__.py": "try:\n    from ._speedups import _Impl as Impl\n"
                                     "except ImportError:\n    from ._pure import _Impl as Impl\n"},
         "Impl", "pkg/_pure.py", "pkg/__init__.py:2", ["pkg/__init__.py:2"]),
        ({**PURE, "pkg/_speedups.py": "class _Impl:\n    pass\n",
          "pkg/__init__.py": "try:\n    from ._speedups import _Impl as Impl\n"
                             "except ImportError:\n    from ._pure import _Impl as Impl\n"},
         "Impl", "pkg/_pure.py", "pkg/__init__.py:4", ["pkg/__init__.py:2"]),
        ({**PURE, "pkg/__init__.py": "import sys\nif sys.version_info >= (3, 11):\n"
                                     "    from ._new import _Impl as Impl\nelse:\n    from ._pure import _Impl as Impl\n"},
         "Impl", "pkg/_pure.py", "pkg/__init__.py:3", ["pkg/__init__.py:3"]),
        ({**PURE, "pkg/__init__.py": "try:\n    from ._pure import (\n        _A,\n        _Impl as Impl,\n    )\n"
                                     "except ImportError:\n    pass\n"},
         "Impl", "pkg/_pure.py", "pkg/__init__.py:4", ["pkg/__init__.py:4"]),
        # a file that declares the name before it renames to it: listed at the first, aliased at the rename
        ({**PY_IMPL, "pkg/__init__.py": "Impl = None\nfrom .impl import _Impl as Impl\n"},
         "Impl", "pkg/impl.py", "pkg/__init__.py:2", ["pkg/__init__.py:1"]),
        # a cited module that is itself the export no longer settles the name at its line 1 before the walk
        ({**BUTTON, "pkg/index.ts": "export { ButtonComponent as Button } from './Button';\n"},
         "Button", "pkg/Button.tsx", "pkg/index.ts:1", ["pkg/Button.tsx:1", "pkg/index.ts:1"]),
        # a cited file in a folder the walk skips (#924), the rename outside it
        ({"pkg/package.json": "{}\n", "pkg/dist/api.d.ts": "export interface API_Entry {}\n",
          "pkg/index.ts": "export { API_Entry as Entry } from './dist/api';\n"},
         "Entry", "pkg/dist/api.d.ts", "pkg/index.ts:1", ["pkg/index.ts:1"]),
        ({"pkg/package.json": "{}\n", "pkg/build/api.js": "export function API_Entry() {}\n",
          "pkg/index.js": "export { API_Entry as Entry } from './build/api.js';\n"},
         "Entry", "pkg/build/api.js", "pkg/index.js:1", ["pkg/index.js:1"]),
        *[({"pkg/__init__.py": f"from .{folder}.{module} import _Impl as Impl\n",
            f"pkg/{folder}/{module}.py": "class _Impl:\n    pass\n"},
           "Impl", f"pkg/{folder}/{module}.py", "pkg/__init__.py:1", ["pkg/__init__.py:1"])
          for folder, module in (("vendor", "x"), ("_vendor", "x"), ("tests", "helpers"), ("testing", "_utils"))],
        # a module the resolver cannot read keeps step 1: a package name, a path with no file, a barrel that
        # re-exports `L` (it declares none)
        ({**TS_API, "pkg/root.ts": "export { API_Entry as Entry } from '@scope/api';\n"},
         "Entry", "pkg/api.ts", "pkg/root.ts:1", ["pkg/root.ts:1"]),
        ({**TS_API, "pkg/root.ts": "export { API_Entry as Entry } from './missing';\n"},
         "Entry", "pkg/api.ts", "pkg/root.ts:1", ["pkg/root.ts:1"]),
        ({**TS_API, "pkg/internal.ts": "export { API_Entry } from './api';\n",
          "pkg/root.ts": "export { API_Entry as Entry } from './internal';\n"},
         "Entry", "pkg/api.ts", "pkg/root.ts:1", ["pkg/root.ts:1"]),
        # a multi-line import that renames, then a plain re-export; `var NAME = L`
        ({**TS_API,
          "pkg/root.ts": "import {\n  defaults,\n  API_Entry as Entry,\n} from './api';\nexport { Entry };\n"},
         "Entry", "pkg/api.ts", "pkg/root.ts:5", ["pkg/root.ts:5"]),
        ({**TS_API, "pkg/api.ts": "export function createEntry() {}\n",
          "pkg/root.ts": "import { createEntry } from './api';\nvar Entry = createEntry;\n"},
         "Entry", "pkg/api.ts", "pkg/root.ts:2", ["pkg/root.ts:2"]),
        # an `else` or `elif` block import after one that resolves to another file declaring `_Impl`
        ({**PURE, "pkg/_other.py": "class _Impl:\n    pass\n",
          "pkg/__init__.py": "import sys\nif sys.version_info >= (3, 11):\n    from ._other import _Impl as Impl\n"
                             "else:\n    from ._pure import _Impl as Impl\n"},
         "Impl", "pkg/_pure.py", "pkg/__init__.py:5", ["pkg/__init__.py:3"]),
        ({**PURE, "pkg/_other.py": "class _Impl:\n    pass\n",
          "pkg/__init__.py": "import sys\nif sys.version_info >= (3, 11):\n    from ._other import _Impl as Impl\n"
                             "elif sys.version_info >= (3, 8):\n    from ._pure import _Impl as Impl\n"},
         "Impl", "pkg/_pure.py", "pkg/__init__.py:5", ["pkg/__init__.py:3"]),
        # #954: a rename of a rename, followed through the files it resolves to the cited declaration: a middle
        # `__init__.py` that renames by import, by `L = M.L2` (`M` bound by `from . import M`) or by `L = L2`
        (PY_CHAIN, "Impl", "pkg/impl/_core.py", "pkg/__init__.py:1", ["pkg/__init__.py:1"]),
        ({**PY_CHAIN, "pkg/impl/__init__.py": "from . import _core\n_Impl = _core._Impl\n",
          "pkg/impl/_core.py": "class _Impl:\n    pass\n"},
         "Impl", "pkg/impl/_core.py", "pkg/__init__.py:1", ["pkg/__init__.py:1"]),
        ({**PY_CHAIN, "pkg/impl/__init__.py": "from ._core import _CoreImpl\n\n_Impl = _CoreImpl\n"},
         "Impl", "pkg/impl/_core.py", "pkg/__init__.py:1", ["pkg/__init__.py:1"]),
        (TS_CHAIN, "Entry", "pkg/api.ts", "pkg/root.ts:1", ["pkg/root.ts:1"]),
        # three steps, the last a `const B = A` of an import
        ({**TS_API, "pkg/api.ts": "export function createEntry() {}\n",
          "pkg/mid.ts": "import { createEntry } from './api';\nexport const Inner = createEntry;\n",
          "pkg/internal.ts": "export { Inner as Internal } from './mid';\n",
          "pkg/root.ts": "export { Internal as Entry } from './internal';\n"},
         "Entry", "pkg/api.ts", "pkg/root.ts:1", ["pkg/root.ts:1"]),
        # a generic alias that passes its bare parameters on in order
        ({**TS_API, "pkg/root.ts": "import type { API_Entry } from './api';\nexport type Entry<T> = API_Entry<T>;\n"},
         "Entry", "pkg/api.ts", "pkg/root.ts:2", ["pkg/root.ts:2"]),
        ({**TS_API,
          "pkg/root.ts": "import type { API_Entry } from './api';\nexport type Entry<K, V> = API_Entry<K, V>;\n"},
         "Entry", "pkg/api.ts", "pkg/root.ts:2", ["pkg/root.ts:2"]),
        # an annotated `const`, `let` or Python name
        ({**TS_API, "pkg/api.ts": "export function createEntry() {}\n",
          "pkg/root.ts": "import { createEntry } from './api';\nexport const Entry: typeof createEntry = createEntry;\n"},
         "Entry", "pkg/api.ts", "pkg/root.ts:2", ["pkg/root.ts:2"]),
        ({**TS_API, "pkg/api.ts": "export function createEntry() {}\n",
          "pkg/root.ts": "import { createEntry } from './api';\nlet Entry: (x?: number) => void = createEntry\n"},
         "Entry", "pkg/api.ts", "pkg/root.ts:2", ["pkg/root.ts:2"]),
        ({**PY_IMPL, "pkg/__init__.py": "from .impl import _Impl\n\nImpl: type[_Impl] = _Impl\n"},
         "Impl", "pkg/impl.py", "pkg/__init__.py:3", ["pkg/__init__.py:3"]),
        # a block header's one-line body (`_speedups` declares another `_Impl`, so line 2 is passed)
        ({**PY_IMPL, "pkg/__init__.py": "try: from .impl import _Impl as Impl\nexcept ImportError: pass\n"},
         "Impl", "pkg/impl.py", "pkg/__init__.py:1", ["pkg/__init__.py:1"]),
        ({**PURE, "pkg/_speedups.py": "class _Impl:\n    pass\n",
          "pkg/__init__.py": "try:\n    from ._speedups import _Impl as Impl\n"
                             "except ImportError: from ._pure import _Impl as Impl  # pure Python\n"},
         "Impl", "pkg/_pure.py", "pkg/__init__.py:3", ["pkg/__init__.py:2"]),
        # an import one level in a module-level `with` or `finally` block
        ({**PY_IMPL, "pkg/__init__.py": "import contextlib\n\nwith contextlib.suppress(ImportError):\n"
                                        "    from .impl import _Impl as Impl\n"},
         "Impl", "pkg/impl.py", "pkg/__init__.py:4", ["pkg/__init__.py:4"]),
        ({**PY_IMPL, "pkg/__init__.py": "try:\n    import _speedups\nfinally:\n    from .impl import _Impl as Impl\n"},
         "Impl", "pkg/impl.py", "pkg/__init__.py:4", ["pkg/__init__.py:4"]),
        # a middle file that renames the same `L` from two modules, the second cited
        ({"pkg/__init__.py": "from .impl import _Impl as Impl\n",
          "pkg/impl/__init__.py": "from ._pure import _CoreImpl as _Impl\ntry:\n"
                                  "    from ._speedups import _CoreImpl as _Impl\nexcept ImportError:\n    pass\n",
          "pkg/impl/_pure.py": "class _CoreImpl:\n    pass\n", "pkg/impl/_speedups.py": "class _CoreImpl:\n    pass\n"},
         "Impl", "pkg/impl/_speedups.py", "pkg/__init__.py:1", ["pkg/__init__.py:1"]),
        # an annotated `L: <type> = M.L2` middle step
        ({**PY_CHAIN, "pkg/impl/__init__.py": "from . import _core\n_Impl: type = _core._Impl\n",
          "pkg/impl/_core.py": "class _Impl:\n    pass\n"},
         "Impl", "pkg/impl/_core.py", "pkg/__init__.py:1", ["pkg/__init__.py:1"]),
        # a generic alias with a trailing comma in its parameters
        ({**TS_API, "pkg/root.ts": "import type { API_Entry } from './api';\nexport type Entry<T,> = API_Entry<T>;\n"},
         "Entry", "pkg/api.ts", "pkg/root.ts:2", ["pkg/root.ts:2"]),
        # the one-line body of an `if`, `else`, `with` or `finally` header
        ({**PY_IMPL, "pkg/__init__.py": "import sys\nif sys.version_info >= (3, 8): from .impl import _Impl as Impl\n"},
         "Impl", "pkg/impl.py", "pkg/__init__.py:2", ["pkg/__init__.py:2"]),
        ({**PY_IMPL, "pkg/__init__.py": "import sys\nif sys.version_info >= (3, 8):\n    pass\n"
                                        "else: from .impl import _Impl as Impl\n"},
         "Impl", "pkg/impl.py", "pkg/__init__.py:4", ["pkg/__init__.py:4"]),
        ({**PY_IMPL, "pkg/__init__.py": "import contextlib\n"
                                        "with contextlib.suppress(ImportError): from .impl import _Impl as Impl\n"},
         "Impl", "pkg/impl.py", "pkg/__init__.py:2", ["pkg/__init__.py:2"]),
        ({**PY_IMPL, "pkg/__init__.py": "try:\n    import _speedups\nfinally: from .impl import _Impl as Impl\n"},
         "Impl", "pkg/impl.py", "pkg/__init__.py:3", ["pkg/__init__.py:3"]),
        # a header's one-line import binds nothing, as an indented one: `_Impl` resolves to no file
        ({**PY_IMPL, "pkg/other.py": "class _Impl:\n    pass\n",
          "pkg/__init__.py": "try: from .other import _Impl\nexcept ImportError: pass\n\nImpl = _Impl\n"},
         "Impl", "pkg/impl.py", "pkg/__init__.py:4", ["pkg/__init__.py:4"]),
        # a middle file that renames `L` only by a form the per-file reader reads, declaring no `L` at column 0:
        # a compatibility try/except import, an import then a plain re-export, and three steps mixing forms
        (PY_CHAIN_TRY, "Impl", "pkg/impl/_core.py", "pkg/__init__.py:1", ["pkg/__init__.py:1"]),
        (TS_CHAIN_REEXPORT, "Entry", "pkg/api.ts", "pkg/root.ts:1", ["pkg/root.ts:1"]),
        (PY_CHAIN_MIXED, "Impl", "pkg/_core.py", "pkg/__init__.py:1", ["pkg/__init__.py:1"]),
        # a chain inside the renaming file, then out of it
        (PY_CHAIN_SELF, "Impl", "pkg/_core.py", "pkg/__init__.py:3", ["pkg/__init__.py:3"]),
        (TS_CHAIN_SELF, "Entry", "pkg/api.ts", "pkg/root.ts:3", ["pkg/root.ts:3"]),
        # a middle `L = M.L2` whose `M` a dotted module holds (`from .sub import _core`), or an `as` alias binds
        ({**PY_CHAIN, "pkg/impl/__init__.py": "from .sub import _core\n_Impl = _core._Impl\n",
          "pkg/impl/sub/__init__.py": "", "pkg/impl/sub/_core.py": "class _Impl:\n    pass\n"},
         "Impl", "pkg/impl/sub/_core.py", "pkg/__init__.py:1", ["pkg/__init__.py:1"]),
        ({**PY_CHAIN, "pkg/impl/__init__.py": "from . import _core as core\n_Impl = core._Impl\n",
          "pkg/impl/_core.py": "class _Impl:\n    pass\n"},
         "Impl", "pkg/impl/_core.py", "pkg/__init__.py:1", ["pkg/__init__.py:1"]),
        # #974: a middle `export default L` of an import (with or without its `;`, the import hoisted from below),
        # of a name the middle file declares, or of a default import; a documented `default` at its own such line
        (TS_CHAIN_DEFAULT, "Entry", "pkg/api.ts", "pkg/root.ts:1", ["pkg/root.ts:1"]),
        ({**TS_CHAIN_DEFAULT, "pkg/mid.ts": "import { createEntry } from './api';\nexport default createEntry\n"},
         "Entry", "pkg/api.ts", "pkg/root.ts:1", ["pkg/root.ts:1"]),
        ({**TS_CHAIN_DEFAULT, "pkg/mid.ts": "export default createEntry;\nimport { createEntry } from './api';\n"},
         "Entry", "pkg/api.ts", "pkg/root.ts:1", ["pkg/root.ts:1"]),
        ({**TS_CHAIN_DEFAULT,
          "pkg/mid.ts": "import { createEntry } from './api';\nconst inner = createEntry;\nexport default inner;\n"},
         "Entry", "pkg/api.ts", "pkg/root.ts:1", ["pkg/root.ts:1"]),
        ({**TS_CHAIN_DEFAULT, "pkg/api.ts": "export default function createEntry() {}\n",
          "pkg/mid.ts": "import createEntry from './api';\nexport default createEntry;\n"},
         "Entry", "pkg/api.ts", "pkg/root.ts:1", ["pkg/root.ts:1"]),
        # a default import of the middle file, re-exported
        ({**TS_CHAIN_DEFAULT, "pkg/root.ts": "import Entry from './mid';\nexport { Entry };\n"},
         "Entry", "pkg/api.ts", "pkg/root.ts:2", ["pkg/root.ts:2"]),
        (TS_DEFAULT_OF_X, "default", "pkg/a.ts", "pkg/b.ts:2", ["pkg/b.ts:2"]),
    ], ids=["default-as-NAME-export-list", "default-as-NAME-commonjs", "default-as-NAME-export-default",
            "default-as-NAME-react-barrel", "const-NAME-is-L", "let-NAME-is-L-no-semicolon", "type-NAME-is-L",
            "python-NAME-is-L", "import-then-re-export", "import-type-then-re-export",
            "default-import-then-re-export", "quoted-NAME", "quoted-L", "comment-opens-the-line",
            "try-except-import", "try-except-import-first-resolves-elsewhere", "if-else-import",
            "parenthesized-block-import", "declared-before-the-rename", "cited-module-is-the-export",
            "cited-in-dist", "cited-in-build", "cited-in-vendor", "cited-in-_vendor", "cited-in-tests",
            "cited-in-testing", "package-name", "missing-path", "re-exporting-barrel",
            "multi-line-import-then-re-export", "var-NAME-is-L", "if-else-import-first-resolves-elsewhere",
            "if-elif-import-first-resolves-elsewhere", "python-chain-import", "python-chain-member",
            "python-chain-NAME-is-L", "ts-chain", "ts-chain-three-steps", "generic-type-alias",
            "generic-type-alias-two-parameters", "annotated-const", "annotated-let-no-semicolon",
            "python-annotated-NAME-is-L", "one-line-try-body", "one-line-except-body", "with-block-import",
            "finally-block-import", "python-chain-middle-renames-from-two-modules",
            "python-chain-annotated-member", "generic-type-alias-trailing-comma", "one-line-if-body",
            "one-line-else-body", "one-line-with-body", "one-line-finally-body", "one-line-body-binds-nothing",
            "python-chain-try-except-middle", "ts-chain-import-then-re-export-middle",
            "python-chain-three-mixed-steps", "python-chain-in-the-renaming-file", "ts-chain-in-the-renaming-file",
            "python-chain-member-of-a-submodule", "python-chain-member-import-as",
            "ts-chain-export-default-middle", "ts-chain-export-default-middle-no-semicolon",
            "ts-chain-export-default-middle-hoisted-import", "ts-chain-export-default-of-a-declaration-middle",
            "ts-chain-export-default-of-a-default-import-middle",
            "ts-chain-default-import-of-an-export-default-middle", "documented-default-is-export-default-L"])
    def test_a_rename_of_the_cited_declaration_is_aliased_at_the_rename(self, tmp_path: Path, capsys,
                                                                      files: dict[str, str], name: str, cited: str,
                                                                      alias: str, declared_in: list[str]) -> None:
        entries = [{"export_name": name, "source_file": cited, "source_line": 1}]
        out = _classified(tmp_path, capsys, files, [name], entries)[name]
        assert self._verdict(out) == (False, "aliased", alias, declared_in)
        assert isinstance(out["renames"], str) and out["renames"], out

    @pytest.mark.parametrize("files, name, cited, renames", [
        ({**TS_API, "pkg/root.ts": "export { default as Entry } from './api';\n", "pkg/api.ts": API_DEFAULT},
         "Entry", "pkg/api.ts", "default"),
        ({**TS_API, "pkg/api.ts": API_DEFAULT, "pkg/root.ts": "import Entry from './api';\nexport { Entry };\n"},
         "Entry", "pkg/api.ts", "default"),
        ({**TS_API, "pkg/root.ts": "import { defaults } from './api';\nexport const Entry = defaults;\n"},
         "Entry", "pkg/api.ts", "defaults"),
        ({**TS_API, "pkg/root.ts": "import { API_Entry as Entry } from './api';\nexport { Entry };\n"},
         "Entry", "pkg/api.ts", "API_Entry"),
        ({**TS_API, "pkg/root.ts": "export { 'API_Entry' as Entry } from './api';\n"}, "Entry", "pkg/api.ts",
         "API_Entry"),
        ({**PY_IMPL, "pkg/__init__.py": "from .impl import _Impl\n\nImpl = _Impl\n"}, "Impl", "pkg/impl.py", "_Impl"),
        ({**BUTTON, "pkg/index.ts": "export { ButtonComponent as Button } from './Button';\n"},
         "Button", "pkg/Button.tsx", "ButtonComponent"),
        # #954: a chain's end, the name the cited file declares, not the `L` of the first step at `defined_at`
        (PY_CHAIN, "Impl", "pkg/impl/_core.py", "_CoreImpl"),
        (TS_CHAIN, "Entry", "pkg/api.ts", "API_Entry"),
        (PY_CHAIN_TRY, "Impl", "pkg/impl/_core.py", "_CoreImpl"),
        (TS_CHAIN_REEXPORT, "Entry", "pkg/api.ts", "API_Entry"),
        (PY_CHAIN_MIXED, "Impl", "pkg/_core.py", "_CoreImpl"),
        ({**TS_API, "pkg/root.ts": "import type { API_Entry } from './api';\nexport type Entry<T> = API_Entry<T>;\n"},
         "Entry", "pkg/api.ts", "API_Entry"),
        ({**TS_API, "pkg/api.ts": "export function createEntry() {}\n",
          "pkg/root.ts": "import { createEntry } from './api';\nexport const Entry: typeof createEntry = createEntry;\n"},
         "Entry", "pkg/api.ts", "createEntry"),
        ({**PY_IMPL, "pkg/__init__.py": "from .impl import _Impl\n\nImpl: type[_Impl] = _Impl\n"},
         "Impl", "pkg/impl.py", "_Impl"),
        ({**PY_CHAIN, "pkg/impl/__init__.py": "from . import _core\n_Impl = _core._Impl\n",
          "pkg/impl/_core.py": "class _Impl:\n    pass\n"}, "Impl", "pkg/impl/_core.py", "_Impl"),
        ({**PY_CHAIN, "pkg/impl/__init__.py": "from ._core import _CoreImpl\n\n_Impl = _CoreImpl\n"},
         "Impl", "pkg/impl/_core.py", "_CoreImpl"),
        ({**PY_CHAIN, "pkg/impl/__init__.py": "from . import _core\n_Impl: type = _core._Impl\n",
          "pkg/impl/_core.py": "class _Impl:\n    pass\n"}, "Impl", "pkg/impl/_core.py", "_Impl"),
        (PY_CHAIN_SELF, "Impl", "pkg/_core.py", "_CoreImpl"),
        (TS_CHAIN_SELF, "Entry", "pkg/api.ts", "createEntry"),
        ({**TS_API,
          "pkg/root.ts": "import type { API_Entry } from './api';\nexport type Entry<K, V> = API_Entry<K, V>;\n"},
         "Entry", "pkg/api.ts", "API_Entry"),
        ({**TS_API, "pkg/api.ts": "export function createEntry() {}\n",
          "pkg/mid.ts": "import { createEntry } from './api';\nexport const Inner = createEntry;\n",
          "pkg/internal.ts": "export { Inner as Internal } from './mid';\n",
          "pkg/root.ts": "export { Internal as Entry } from './internal';\n"},
         "Entry", "pkg/api.ts", "createEntry"),
        # a chain that ends at the cited file's default export
        ({**TS_API, "pkg/api.ts": "export default function createEntry() {}\n",
          "pkg/internal.ts": "export { default as Internal } from './api';\n",
          "pkg/root.ts": "export { Internal as Entry } from './internal';\n"}, "Entry", "pkg/api.ts", "default"),
        # #974: a chain through a middle `export default L`, and a documented `default` at its own such line
        (TS_CHAIN_DEFAULT, "Entry", "pkg/api.ts", "createEntry"),
        ({**TS_CHAIN_DEFAULT, "pkg/mid.ts": "import { createEntry } from './api';\nexport default createEntry\n"},
         "Entry", "pkg/api.ts", "createEntry"),
        ({**TS_CHAIN_DEFAULT, "pkg/mid.ts": "export default createEntry;\nimport { createEntry } from './api';\n"},
         "Entry", "pkg/api.ts", "createEntry"),
        ({**TS_CHAIN_DEFAULT,
          "pkg/mid.ts": "import { createEntry } from './api';\nconst inner = createEntry;\nexport default inner;\n"},
         "Entry", "pkg/api.ts", "createEntry"),
        ({**TS_CHAIN_DEFAULT, "pkg/api.ts": "export default function createEntry() {}\n",
          "pkg/mid.ts": "import createEntry from './api';\nexport default createEntry;\n"},
         "Entry", "pkg/api.ts", "default"),
        (TS_DEFAULT_OF_X, "default", "pkg/a.ts", "x"),
    ], ids=["default-as-NAME", "default-import-then-re-export", "const-NAME-is-L", "import-then-re-export",
            "quoted-L", "python-NAME-is-L", "cited-module-is-the-export", "python-chain", "ts-chain",
            "python-chain-try-except-middle", "ts-chain-import-then-re-export-middle",
            "python-chain-three-mixed-steps", "generic-type-alias", "annotated-const", "python-annotated-NAME-is-L",
            "python-chain-member", "python-chain-NAME-is-L", "python-chain-annotated-member",
            "python-chain-in-the-renaming-file", "ts-chain-in-the-renaming-file", "generic-type-alias-two-parameters",
            "ts-chain-three-steps", "ts-chain-ends-at-default", "ts-chain-export-default-middle",
            "ts-chain-export-default-middle-no-semicolon", "ts-chain-export-default-middle-hoisted-import",
            "ts-chain-export-default-of-a-declaration-middle", "ts-chain-export-default-of-a-default-import-middle",
            "documented-default-is-export-default-L"])
    def test_an_aliased_item_renames_the_name_its_alias_renames(self, tmp_path: Path, capsys, files: dict[str, str],
                                                                 name: str, cited: str, renames: str) -> None:
        """#911: `renames` holds the name the cited file declares where the rename's chain ends, for a one-step
        rename the `L` the rename at `defined_at` renames (a quoted side unquoted, `default` for a default export),
        for test-skill's provenance line gap."""
        entries = [{"export_name": name, "source_file": cited, "source_line": 1}]
        out = _classified(tmp_path, capsys, files, [name], entries)[name]
        assert (out["reason"], out["renames"]) == ("aliased", renames)

    def test_only_an_aliased_item_has_renames(self, tmp_path: Path, capsys) -> None:
        """#911: the key is an aliased item's alone; a defined, fabricated, no-entry or unchecked item has none."""
        files = {**self.TS_API, "pkg/root.ts": "export type {\n  API_Entry as Entry,\n} from './api';\n"}
        entries = [*self.ENTRY, {"export_name": "defaults", "source_file": "pkg/api.ts", "source_line": 2},
                   {"export_name": "Ghost", "source_file": "pkg/api.ts", "source_line": 1},
                   {"export_name": "Gone", "source_file": "pkg/gone.ts", "source_line": 1},
                   {"export_name": "Loose", "source_file": None, "source_line": None}]
        out = _classified(tmp_path, capsys, files, ["Entry", "defaults", "Ghost", "Gone", "Unmapped", "Loose"],
                          entries)
        assert {n: (o["reason"], o.get("renames")) for n, o in out.items()} == {
            "Entry": ("aliased", "API_Entry"), "defaults": ("defined", None), "Ghost": ("not-defined", None),
            "Gone": ("not-defined", None), "Unmapped": ("no-entry", None), "Loose": ("unchecked", None)}
        assert [n for n, o in out.items() if "renames" in o] == ["Entry"]

    @pytest.mark.parametrize("files, name, cited", [
        # `L` resolves to another file that declares it: not the cited declaration
        ({**TS_API, "pkg/other.ts": "export interface API_Entry {}\n",
          "pkg/root.ts": "export type { API_Entry as Entry } from './other';\n"}, "Entry", "pkg/api.ts"),
        ({**TS_API, "pkg/other.ts": "export interface API_Entry {}\n",
          "pkg/root.ts": "export type { API_Entry as Entry } from './other.js';\n"}, "Entry", "pkg/api.ts"),
        ({**TS_API, "pkg/other.ts": "export interface API_Entry {}\n",
          "pkg/root.ts": "import type { API_Entry } from './other';\nexport type { API_Entry as Entry };\n"},
         "Entry", "pkg/api.ts"),
        ({**TS_API, "pkg/other.ts": "export interface API_Entry {}\n",
          "pkg/root.ts": "import { API_Entry as Entry } from './other';\nexport { Entry };\n"}, "Entry", "pkg/api.ts"),
        ({**PY_IMPL, "pkg/other.py": "class _Impl:\n    pass\n",
          "pkg/__init__.py": "from .other import _Impl as Impl\n"}, "Impl", "pkg/impl.py"),
        ({**PY_IMPL, "pkg/other.py": "class _Impl:\n    pass\n",
          "pkg/__init__.py": "from .other import _Impl\n\nImpl = _Impl\n"}, "Impl", "pkg/impl.py"),
        # the default export of a module the map does not cite
        ({**TS_API, "pkg/other.ts": "export default function Other() {}\n",
          "pkg/root.ts": "export { default as Entry } from './other';\n"}, "Entry", "pkg/api.ts"),
        # `NAME = L` with an `L` no cited file declares, and a value that is not a bare identifier
        ({**TS_API, "pkg/root.ts": "import { makeEntry } from '@scope/x';\nexport const Entry = makeEntry;\n"},
         "Entry", "pkg/api.ts"),
        ({**TS_API, "pkg/api.ts": "export function createEntry() {}\n",
          "pkg/root.ts": "import { createEntry } from './api';\nexport const Entry = createEntry();\n"},
         "Entry", "pkg/api.ts"),
        ({**TS_API, "pkg/api.ts": "export function createEntry() {}\n",
          "pkg/root.ts": "import { createEntry } from './api';\nexport const Entry = createEntry\n  .bind(null);\n"},
         "Entry", "pkg/api.ts"),
        # an import in a `def`, in a `class`, or two levels deep in a block
        ({**PY_IMPL, "pkg/__init__.py": "def load():\n    from .impl import _Impl as Impl\n    return Impl\n"},
         "Impl", "pkg/impl.py"),
        ({**PY_IMPL, "pkg/__init__.py": "class Box:\n    from .impl import _Impl as Impl\n"}, "Impl", "pkg/impl.py"),
        ({**PY_IMPL, "pkg/__init__.py": "try:\n    if True:\n        from .impl import _Impl as Impl\n"
                                        "except ImportError:\n    pass\n"}, "Impl", "pkg/impl.py"),
        # a rename of a namespace import's module: it binds no name, so it renames none
        ({**TS_API, "pkg/other.ts": "export const x = 1;\n",
          "pkg/root.ts": "import * as API_Entry from './other';\nexport const Entry = API_Entry;\n"},
         "Entry", "pkg/api.ts"),
        ({**TS_API, "pkg/other.ts": "export const x = 1;\n",
          "pkg/root.ts": "import API_Entry = require('./other');\nexport const Entry = API_Entry;\n"},
         "Entry", "pkg/api.ts"),
        ({**TS_API, "pkg/other.ts": "export const x = 1;\n",
          "pkg/root.ts": "import * as API_Entry from './other';\nexport { API_Entry as Entry };\n"},
         "Entry", "pkg/api.ts"),
        ({**PY_IMPL, "pkg/other.py": "X = 1\n", "pkg/__init__.py": "import pkg.other as _Impl\n\nImpl = _Impl\n"},
         "Impl", "pkg/impl.py"),
        # a rename of an `L` the renaming file declares itself
        ({**TS_API, "pkg/root.ts": "interface API_Entry { x: 1 }\nexport type Entry = API_Entry;\n"},
         "Entry", "pkg/api.ts"),
        ({**TS_API, "pkg/root.ts": "interface API_Entry { x: 1 }\nexport { API_Entry as Entry };\n"},
         "Entry", "pkg/api.ts"),
        ({**PY_IMPL, "pkg/__init__.py": "class _Impl:\n    pass\n\n\nImpl = _Impl\n"}, "Impl", "pkg/impl.py"),
        # each module form the resolver reads, resolved to another file that declares `L`
        ({**PY_IMPL, "pkg/other.py": "class _Impl:\n    pass\n",
          "pkg/__init__.py": "from pkg.other import _Impl as Impl\n"}, "Impl", "pkg/impl.py"),
        ({**PY_IMPL, "pkg/other/__init__.py": "class _Impl:\n    pass\n",
          "pkg/__init__.py": "from .other import _Impl as Impl\n"}, "Impl", "pkg/impl.py"),
        ({**PY_IMPL, "pkg/other.py": "class _Impl:\n    pass\n",
          "pkg/sub/__init__.py": "from ..other import _Impl as Impl\n"}, "Impl", "pkg/impl.py"),
        ({**PY_IMPL, "pkg/sub/__init__.py": "class _Impl:\n    pass\n",
          "pkg/sub/x.py": "from . import _Impl as Impl\n"}, "Impl", "pkg/impl.py"),
        ({**TS_API, "pkg/other/index.ts": "export interface API_Entry {}\n",
          "pkg/root.ts": "export { API_Entry as Entry } from './other';\n"}, "Entry", "pkg/api.ts"),
        ({**TS_API, "pkg/other.ts": "export interface API_Entry {}\n",
          "pkg/sub/root.ts": "export { API_Entry as Entry } from '../other';\n"}, "Entry", "pkg/api.ts"),
        ({**TS_API, "pkg/other.ts": "export interface API_Entry {}\n",
          "pkg/root.ts": "export type Entry = API_Entry;\nimport type { API_Entry } from './other';\n"},
         "Entry", "pkg/api.ts"),
        ({**TS_API, "pkg/other.mts": "export interface API_Entry {}\n",
          "pkg/root.mts": "export { API_Entry as Entry } from './other.mjs';\n"}, "Entry", "pkg/api.ts"),
        # #954: a chain that loops, leaves the files the resolver reads or ends at another declaration
        ({**PY_IMPL, "pkg/__init__.py": "from .a import _A as Impl\n", "pkg/a.py": "from .b import _B as _A\n",
          "pkg/b.py": "from .a import _A as _B\n"}, "Impl", "pkg/impl.py"),
        ({**TS_API, "pkg/a.ts": "export { B as A } from './b';\n", "pkg/b.ts": "export { A as B } from './a';\n",
          "pkg/root.ts": "export { A as Entry } from './a';\n"}, "Entry", "pkg/api.ts"),
        ({**TS_CHAIN, "pkg/internal.ts": "export { API_Entry as Internal } from '@scope/api';\n"},
         "Entry", "pkg/api.ts"),
        ({**TS_CHAIN, "pkg/internal.ts": "export { API_Entry as Internal } from './missing';\n"},
         "Entry", "pkg/api.ts"),
        ({**PY_CHAIN, "pkg/impl/__init__.py": "from somepkg import _CoreImpl as _Impl\n"},
         "Impl", "pkg/impl/_core.py"),
        ({**TS_CHAIN, "pkg/other.ts": "export interface API_Entry {}\n",
          "pkg/internal.ts": "export { API_Entry as Internal } from './other';\n"}, "Entry", "pkg/api.ts"),
        ({**TS_CHAIN, "pkg/internal.ts": "export interface Internal {}\n"}, "Entry", "pkg/api.ts"),
        ({**PY_IMPL, "pkg/__init__.py": "from .mid import _Mid as Impl\n",
          "pkg/mid.py": "from .other import _Impl as _Mid\n", "pkg/other.py": "class _Impl:\n    pass\n"},
         "Impl", "pkg/impl.py"),
        # a generic alias whose parameters are swapped, instantiated, constrained or defaulted
        ({**TS_API,
          "pkg/root.ts": "import type { API_Entry } from './api';\nexport type Entry<K, V> = API_Entry<V, K>;\n"},
         "Entry", "pkg/api.ts"),
        ({**TS_API, "pkg/root.ts": "import type { API_Entry } from './api';\nexport type Entry = API_Entry<string>;\n"},
         "Entry", "pkg/api.ts"),
        ({**TS_API,
          "pkg/root.ts": "import type { API_Entry } from './api';\nexport type Entry<T extends object> = API_Entry<T>;\n"},
         "Entry", "pkg/api.ts"),
        ({**TS_API,
          "pkg/root.ts": "import type { API_Entry } from './api';\nexport type Entry<T = string> = API_Entry<T>;\n"},
         "Entry", "pkg/api.ts"),
        # an annotated call
        ({**TS_API, "pkg/api.ts": "export function createEntry() {}\n",
          "pkg/root.ts": "import { createEntry } from './api';\n"
                         "export const Entry: typeof createEntry = createEntry();\n"}, "Entry", "pkg/api.ts"),
        ({**PY_IMPL, "pkg/__init__.py": "from .impl import _Impl\n\nImpl: type[_Impl] = _Impl()\n"},
         "Impl", "pkg/impl.py"),
        # `NAME = M.L2` at the documented name's own line: a step of a chain only
        ({**PY_IMPL, "pkg/__init__.py": "from . import impl\n\nImpl = impl._Impl\n"}, "Impl", "pkg/impl.py"),
        # an import two levels deep in a `with` block
        ({**PY_IMPL, "pkg/__init__.py": "import contextlib\n\nwith contextlib.suppress(ImportError):\n"
                                        "    if True:\n        from .impl import _Impl as Impl\n"},
         "Impl", "pkg/impl.py"),
        # an annotation that would run past a `,` that opens another declarator, a `=` or a `;`
        ({**TS_API,
          "pkg/root.ts": "import { API_Entry } from './api';\nexport let Entry: number, Other = API_Entry;\n"},
         "Entry", "pkg/api.ts"),
        ({**TS_API,
          "pkg/root.ts": "import { API_Entry } from './api';\nexport const Entry: T = make(), Other = API_Entry;\n"},
         "Entry", "pkg/api.ts"),
        ({**PY_IMPL, "pkg/__init__.py": "from .impl import _Impl\n\nImpl: int; Other = _Impl\n"},
         "Impl", "pkg/impl.py"),
        ({**PY_IMPL, "pkg/__init__.py": "from .impl import _Impl\n\nImpl: T = f(base=_Impl\n)\n"},
         "Impl", "pkg/impl.py"),
        # an annotation type that holds a `;`
        ({**TS_API, "pkg/api.ts": "export function createEntry() {}\n",
          "pkg/root.ts": "import { createEntry } from './api';\n"
                         "export const Entry: { (): void; extra?: number } = createEntry;\n"}, "Entry", "pkg/api.ts"),
        # a middle `L = M.L2` whose `M` an `import a.b as M` binds
        ({**PY_CHAIN, "pkg/impl/__init__.py": "import pkg.impl._core as _core\n_Impl = _core._Impl\n",
          "pkg/impl/_core.py": "class _Impl:\n    pass\n"}, "Impl", "pkg/impl/_core.py"),
        # the one-line body of a `def` or a `class` header
        ({**PY_IMPL, "pkg/__init__.py": "def load(): from .impl import _Impl as Impl\n"}, "Impl", "pkg/impl.py"),
        ({**PY_IMPL, "pkg/__init__.py": "class Box: from .impl import _Impl as Impl\n"}, "Impl", "pkg/impl.py"),
        # a generic alias with parameters and no arguments
        ({**TS_API, "pkg/root.ts": "import type { API_Entry } from './api';\nexport type Entry<T> = API_Entry;\n"},
         "Entry", "pkg/api.ts"),
        # #974: a middle default export of any other expression, of an `L` nothing binds or a namespace import
        # binds, an indented one, or one whose chain ends at another declaration; a documented `default` whose
        # own `export default x` binds no `x`
        ({**TS_CHAIN_DEFAULT, "pkg/mid.ts": "import { createEntry } from './api';\nexport default createEntry();\n"},
         "Entry", "pkg/api.ts"),
        ({**TS_CHAIN_DEFAULT, "pkg/mid.ts": "import { createEntry } from './api';\nexport default { createEntry };\n"},
         "Entry", "pkg/api.ts"),
        ({**TS_CHAIN_DEFAULT,
          "pkg/mid.ts": "import { createEntry } from './api';\nexport default () => createEntry;\n"},
         "Entry", "pkg/api.ts"),
        ({**TS_CHAIN_DEFAULT,
          "pkg/mid.ts": "import { createEntry } from './api';\nexport default createEntry\n  .bind(null);\n"},
         "Entry", "pkg/api.ts"),
        ({**TS_CHAIN_DEFAULT, "pkg/mid.ts": "import { createEntry } from './api';\n  export default createEntry;\n"},
         "Entry", "pkg/api.ts"),
        ({**TS_CHAIN_DEFAULT, "pkg/mid.ts": "export default createEntry;\n"}, "Entry", "pkg/api.ts"),
        ({**TS_CHAIN_DEFAULT, "pkg/mid.ts": "import * as createEntry from './api';\nexport default createEntry;\n"},
         "Entry", "pkg/api.ts"),
        ({**TS_CHAIN_DEFAULT, "pkg/mid.ts": "function createEntry() {}\nexport default createEntry;\n"},
         "Entry", "pkg/api.ts"),
        ({**TS_CHAIN_DEFAULT, "pkg/other.ts": "export function createEntry() {}\n",
          "pkg/mid.ts": "import { createEntry } from './other';\nexport default createEntry;\n"},
         "Entry", "pkg/api.ts"),
        # a middle file whose default export is its own default import (a loop)
        ({**TS_CHAIN_DEFAULT, "pkg/mid.ts": "import self from './mid';\nexport default self;\n"},
         "Entry", "pkg/api.ts"),
        ({**TS_DEFAULT_OF_X, "pkg/b.ts": "export default x;\n"}, "default", "pkg/a.ts"),
    ], ids=["export-list-from-another-file", "export-list-from-another-file-js-specifier",
            "local-list-of-another-file's-import", "re-export-of-another-file's-import",
            "python-from-another-module", "python-NAME-is-L-from-another-module", "default-as-NAME-uncited-module",
            "const-NAME-is-L-no-cited-file-declares", "const-NAME-is-a-call", "const-NAME-is-L-going-on",
            "python-import-in-a-def", "python-import-in-a-class", "python-import-two-levels-deep",
            "const-NAME-is-a-namespace-import", "const-NAME-is-an-import-require", "export-list-of-a-namespace-import",
            "python-NAME-is-a-module-import", "type-NAME-is-L-declared-in-the-renaming-file",
            "export-list-of-L-declared-in-the-renaming-file", "python-NAME-is-L-declared-in-the-renaming-file",
            "python-absolute-in-package-module", "python-relative-package", "python-parent-relative-module",
            "python-from-dot-import", "export-list-from-another-folder-index", "export-list-from-a-parent-folder",
            "type-NAME-is-L-of-a-hoisted-import", "export-list-from-an-mjs-specifier", "python-chain-cycle",
            "ts-chain-cycle", "ts-chain-leaves-for-a-package", "ts-chain-leaves-for-a-missing-path",
            "python-chain-leaves-for-a-package", "ts-chain-ends-at-another-file", "ts-chain-ends-at-its-middle-file",
            "python-chain-ends-at-another-file", "generic-type-alias-swapped", "generic-type-alias-instantiated",
            "generic-type-alias-constrained", "generic-type-alias-defaulted", "annotated-const-call",
            "python-annotated-call", "python-NAME-is-a-member-at-the-documented-name",
            "python-with-import-two-levels-deep", "let-annotation-then-another-declarator",
            "const-annotation-then-another-declarator", "python-annotation-then-a-semicolon",
            "python-annotation-then-a-call", "annotation-type-holds-a-semicolon",
            "python-chain-member-of-an-import-as", "python-def-one-line-body", "python-class-one-line-body",
            "generic-type-alias-parameters-without-arguments", "ts-chain-export-default-call-middle",
            "ts-chain-export-default-object-middle", "ts-chain-export-default-arrow-middle",
            "ts-chain-export-default-going-on-middle", "ts-chain-export-default-indented-middle",
            "ts-chain-export-default-unbound-middle", "ts-chain-export-default-namespace-import-middle",
            "ts-chain-export-default-of-its-own-declaration-middle",
            "ts-chain-export-default-of-another-file's-import-middle", "ts-chain-export-default-self-loop-middle",
            "documented-default-is-export-default-unbound"])
    def test_a_rename_of_another_declaration_stays_fabricated(self, tmp_path: Path, capsys, files: dict[str, str],
                                                              name: str, cited: str) -> None:
        entries = [{"export_name": name, "source_file": cited, "source_line": 1}]
        out = _classified(tmp_path, capsys, files, [name], entries)[name]
        assert self._verdict(out) == (True, "not-defined", None, None)
        assert "renames" not in out

    @pytest.mark.parametrize("files, cited, alias, alias_at", [
        ({**PY_IMPL, "pkg/__init__.py": "from .a import _A as Loop\nfrom .impl import _Impl as Impl\n",
          "pkg/a.py": "from .b import _B as _A\n", "pkg/b.py": "from .a import _A as _B\n"},
         "pkg/impl.py", "Impl", "pkg/__init__.py:2"),
        ({**TS_API, "pkg/a.ts": "export { B as A } from './b';\n", "pkg/b.ts": "export { A as B } from './a';\n",
          "pkg/root.ts": "export { A as Loop } from './a';\nexport { API_Entry as Entry } from './api';\n"},
         "pkg/api.ts", "Entry", "pkg/root.ts:2"),
    ], ids=["python", "ts"])
    def test_a_chain_that_loops_ends_and_keeps_another_suspect_s_alias(self, tmp_path: Path, capsys,
                                                                     files: dict[str, str], cited: str, alias: str,
                                                                     alias_at: str) -> None:
        # #954: the visited set ends the loop, so the suspects' pass raises no error that would clear every alias
        entries = [{"export_name": name, "source_file": cited, "source_line": 1} for name in ("Loop", alias)]
        out = _classified(tmp_path, capsys, files, ["Loop", alias], entries)
        assert self._verdict(out["Loop"]) == (True, "not-defined", None, None)
        assert self._verdict(out[alias]) == (False, "aliased", alias_at, [alias_at])

    def test_an_error_reading_a_resolved_module_keeps_the_name_fabricated(self, tmp_path: Path, capsys,
                                                                         monkeypatch: pytest.MonkeyPatch) -> None:
        # only the alias check reads vendor/api.ts, a barrel no entry cites and the walk skips: read, it declares
        # no API_Entry, and step 1 would clear the name
        files = {**self.TS_API, "pkg/foo.ts": "export interface Foo {}\n",
                 "pkg/vendor/api.ts": "export { API_Entry } from '../api';\n",
                 "pkg/root.ts": "export { API_Entry as Entry } from './vendor/api';\n"}
        entries = [*self.ENTRY, {"export_name": "Foo", "source_file": "pkg/foo.ts", "source_line": 1}]
        out = _classified(tmp_path, capsys, files, ["Foo", "Entry"], entries)
        assert self._verdict(out["Entry"]) == (False, "aliased", "pkg/root.ts:1", ["pkg/root.ts:1"])
        real_read = mod._read_source

        def fail(path: Path) -> str:
            if path.parent.name == "vendor":
                raise OSError(13, "denied", str(path))
            return real_read(path)

        monkeypatch.setattr(mod, "_read_source", fail)
        out = _classified(tmp_path, capsys, files, ["Foo", "Entry"], entries)
        assert self._verdict(out["Foo"]) == (False, "defined", "pkg/foo.ts:1", None)
        assert self._verdict(out["Entry"]) == (True, "not-defined", None, None)

    def test_an_error_reading_a_chain_s_middle_file_keeps_the_name_fabricated(self, tmp_path: Path, capsys,
                                                                             monkeypatch: pytest.MonkeyPatch) -> None:
        # #954: only the chain's second step reads vendor/mid.ts, which the walk skips; root.ts renames
        # internal.ts's `Internal`, which renames vendor/mid.ts's `Mid`, which renames the cited `API_Entry`
        files = {**self.TS_API, "pkg/foo.ts": "export interface Foo {}\n",
                 "pkg/vendor/mid.ts": "export { API_Entry as Mid } from '../api';\n",
                 "pkg/internal.ts": "export { Mid as Internal } from './vendor/mid';\n",
                 "pkg/root.ts": "export { Internal as Entry } from './internal';\n"}
        entries = [*self.ENTRY, {"export_name": "Foo", "source_file": "pkg/foo.ts", "source_line": 1}]
        out = _classified(tmp_path, capsys, files, ["Foo", "Entry"], entries)
        assert self._verdict(out["Entry"]) == (False, "aliased", "pkg/root.ts:1", ["pkg/root.ts:1"])
        assert out["Entry"]["renames"] == "API_Entry"  # the chain's end, the name the cited file declares
        real_read = mod._read_source

        def fail(path: Path) -> str:
            if path.parent.name == "vendor":
                raise OSError(13, "denied", str(path))
            return real_read(path)

        monkeypatch.setattr(mod, "_read_source", fail)
        out = _classified(tmp_path, capsys, files, ["Foo", "Entry"], entries)
        assert self._verdict(out["Foo"]) == (False, "defined", "pkg/foo.ts:1", None)
        assert self._verdict(out["Entry"]) == (True, "not-defined", None, None)
        assert "renames" not in out["Entry"]

    @pytest.mark.parametrize("root, cited, api", [
        ("export interface Entry {}\n", "pkg/api.ts", None),
        ("export { Other as Entry } from './other';\n", "pkg/api.ts", None),
        ("export { API_Entry as Entry };\n", "pkg/gone.ts", None),
        ("export interface Entry {} // not API_Entry as Entry\n", "pkg/api.ts", None),
        ("export const Entry = 'API_Entry as Entry';\n", "pkg/api.ts", None),
        ("export const Entry = defaults as Entry;\n", "pkg/api.ts", None),
        # the module `api` declares no `api` line: no module or package so named counts
        ("import * as api from './api';\nexport { api as Entry };\n", "pkg/api.ts", None),
        # the hit is a list item: only the comment or the string holds `API_Entry as Entry`
        ("export {\n  Other as Entry, // was, API_Entry as Entry\n} from './other';\n", "pkg/api.ts", None),
        ("export {\n  Other as Entry, 'a, API_Entry as Entry, b' as c,\n} from './other';\n", "pkg/api.ts", None),
    ], ids=["homonym", "alias-of-another-name", "cited-file-missing", "homonym-with-a-comment",
            "homonym-with-a-string", "type-assertion", "namespace-of-the-cited-module", "list-item-comment",
            "list-item-string"])
    def test_an_alias_of_a_name_the_cited_file_lacks_stays_fabricated(self, tmp_path: Path, capsys, root: str,
                                                                     cited: str, api: str | None) -> None:
        files = {**self.TS_API, "pkg/root.ts": root, **({"pkg/api.ts": api} if api else {})}
        entries = [{"export_name": "Entry", "source_file": cited, "source_line": 1}]
        out = _classified(tmp_path, capsys, files, ["Entry"], entries)["Entry"]
        assert self._verdict(out) == (True, "not-defined", None, None)

    @pytest.mark.parametrize("init", [
        "from . import impl as Impl\n",  # the module `impl`: no module or package so named counts
        "from .other import (\n    Other as Impl,  # was, _Impl as Impl\n)\n",
    ], ids=["alias-of-the-cited-module", "list-item-comment"])
    def test_a_python_rename_the_rule_does_not_cover_stays_fabricated(self, tmp_path: Path, capsys,
                                                                      init: str) -> None:
        files = {"pkg/__init__.py": init, "pkg/impl.py": "class _Impl:\n    pass\n"}
        entries = [{"export_name": "Impl", "source_file": "pkg/impl.py", "source_line": 1}]
        out = _classified(tmp_path, capsys, files, ["Impl"], entries)["Impl"]
        assert self._verdict(out) == (True, "not-defined", None, None)

    def test_a_lookup_error_keeps_an_alias_fabricated(self, tmp_path: Path, capsys,
                                                     monkeypatch: pytest.MonkeyPatch) -> None:
        def fail(path: Path) -> str:
            raise OSError(13, "denied", str(path))

        monkeypatch.setattr(mod, "_read_source", fail)
        files = {**self.TS_API, "pkg/root.ts": "export { API_Entry as Entry };\n"}
        out = _classified(tmp_path, capsys, files, ["Entry"], self.ENTRY)["Entry"]
        assert self._verdict(out) == (True, "not-defined", None, None)

    def test_an_error_in_the_alias_lookup_clears_no_settled_name(self, tmp_path: Path, capsys,
                                                                monkeypatch: pytest.MonkeyPatch) -> None:
        # only the walk the suspect `Entry` needs reads root.ts: `Foo`, settled by its cited file, keeps its line
        real_read = mod._read_source

        def fail(path: Path) -> str:
            if path.name == "root.ts":
                raise OSError(13, "denied", str(path))
            return real_read(path)

        monkeypatch.setattr(mod, "_read_source", fail)
        files = {**self.TS_API, "pkg/foo.ts": "export interface Foo {}\n",
                 "pkg/root.ts": "export { API_Entry as Entry };\n"}
        entries = [*self.ENTRY, {"export_name": "Foo", "source_file": "pkg/foo.ts", "source_line": 1}]
        out = _classified(tmp_path, capsys, files, ["Foo", "Entry"], entries)
        assert self._verdict(out["Foo"]) == (False, "defined", "pkg/foo.ts:1", None)
        assert self._verdict(out["Entry"]) == (True, "not-defined", None, None)

    def test_a_dotted_name_is_not_looked_up(self, tmp_path: Path, capsys) -> None:
        files = {**PKG, "pkg/app.py": "def update():\n    pass\n"}
        entries = [MAIN_ENTRY, {"export_name": "App.update", "source_file": "pkg/app.py", "source_line": 1}]
        assert _defined_at(tmp_path, capsys, files, ["App.update"], entries) == {"App.update": None}

    def test_the_answer_is_deterministic(self, tmp_path: Path, capsys) -> None:
        src = tmp_path / "src"
        for rel, text in (("pkg/z/x.py", "\n\nclass X:\n    pass\n\n\nX = 2\n"), ("pkg/b/y.py", "class Y:\n    pass\n"),
                          ("pkg/a/y.py", "Y = 1\n"), *PKG.items()):  # written out of order
            _write_text(src, rel, text)
        expected = {"X": "pkg/z/x.py:3", "Y": None}
        assert _defined_at(tmp_path, capsys, {}, ["X", "Y"]) == expected == _defined_at(tmp_path, capsys, {},
                                                                                       ["Y", "X"])
        # a cited file comes before the walk, written however the map writes it
        cited = [MAIN_ENTRY, {"export_name": "Y", "source_file": "./pkg/b/y.py", "source_line": 1}]
        assert _defined_at(tmp_path, capsys, {}, ["Y"], cited) == {"Y": "pkg/b/y.py:1"}

    def test_a_cited_path_outside_the_root_is_never_read(self, tmp_path: Path, capsys) -> None:
        outside = _write_text(tmp_path, "outside/task.py", "class Task:\n    pass\n")
        for cited in ("../outside/task.py", outside.as_posix(), "pkg/../../outside/task.py"):
            entries = [MAIN_ENTRY, {"export_name": "Task", "source_file": cited, "source_line": 1}]
            assert _defined_at(tmp_path, capsys, PKG, ["Task"], entries) == {"Task": None}, cited

    def test_the_walk_never_leaves_the_source_root(self, tmp_path: Path, capsys) -> None:
        # the map's only in-package entry lies outside the source root: the walk stays inside it
        _write_text(tmp_path, "outside/pkg/__init__.py", "")
        _write_text(tmp_path, "outside/pkg/m.py", "def m():\n    pass\n")
        _write_text(tmp_path, "outside/pkg/secret.py", "class Secret:\n    pass\n")
        src = tmp_path / "src"
        _write_text(src, "lib/plain.py", "VALUE = 1\n")
        names = _write_json(tmp_path / "names.json", ["Secret"])
        prov = _write_json(tmp_path / "provenance-map.json", {"entries": [
            {"export_name": "m", "source_file": "../outside/pkg/m.py", "source_line": 1}]})
        assert mod.main(["classify-stale", "--names", str(names), "--provenance", str(prov),
                         "--source-root", str(src)]) == 0
        [out] = json.loads(capsys.readouterr().out)
        assert (out["defined_at"], out["declared_in"]) == (None, [])

    @pytest.mark.skipif(not hasattr(os, "symlink") or os.name == "nt", reason="needs POSIX symlinks")
    def test_a_symlink_anywhere_on_the_path_is_never_read(self, tmp_path: Path, capsys) -> None:
        outside = _write_text(tmp_path, "outside/task.py", "class Task:\n    pass\n")
        src = tmp_path / "src"
        for rel, text in {**PKG, "elsewhere/job.py": "class Job:\n    pass\n"}.items():
            _write_text(src, rel, text)
        (src / "pkg" / "task.py").symlink_to(outside)
        (src / "pkg" / "linked").symlink_to(outside.parent, target_is_directory=True)
        # a folder link that stays inside the source root is not followed either
        (src / "pkg" / "jobs").symlink_to(src / "elsewhere", target_is_directory=True)
        entries = [MAIN_ENTRY, {"export_name": "Task", "source_file": "pkg/task.py", "source_line": 1},
                   {"export_name": "Job", "source_file": "pkg/jobs/job.py", "source_line": 1}]
        assert _defined_at(tmp_path, capsys, {}, ["Task", "Job"], entries) == {"Task": None, "Job": None}

    @pytest.mark.parametrize("error", [PermissionError, OSError, UnicodeDecodeError])
    def test_a_lookup_error_gives_null(self, tmp_path: Path, capsys, monkeypatch: pytest.MonkeyPatch,
                                       error: type[Exception]) -> None:
        def fail(path: Path) -> str:
            if error is UnicodeDecodeError:
                raise UnicodeDecodeError("utf-8", b"\xff", 0, 1, "invalid start byte")
            raise error(13, "denied", str(path))

        monkeypatch.setattr(mod, "_read_source", fail)
        files = {**PKG, "pkg/task.py": "class Task:\n    pass\n"}
        entries = [MAIN_ENTRY, {"export_name": "Ghost", "source_file": "pkg/gone.py", "source_line": 1}]
        src = tmp_path / "src"
        for rel, text in files.items():
            _write_text(src, rel, text)
        names = _write_json(tmp_path / "names.json", ["Task", "Ghost"])
        prov = _write_json(tmp_path / "provenance-map.json", {"entries": entries})
        code = mod.main(["classify-stale", "--names", str(names), "--provenance", str(prov),
                         "--source-root", str(src)])
        out = json.loads(capsys.readouterr().out)
        # the exit code and the fabricated test stand; no name gets a defined_at
        assert code == 0
        assert [(o["name"], o["fabricated"], o["defined_at"]) for o in out] == [("Task", False, None),
                                                                                ("Ghost", True, None)]

    @pytest.mark.skipif(os.name == "nt" or (hasattr(os, "geteuid") and os.geteuid() == 0),
                        reason="needs POSIX permissions that bind the user")
    def test_a_folder_the_walk_cannot_list_gives_null(self, tmp_path: Path, capsys) -> None:
        files = {**PKG, "pkg/task.py": "class Task:\n    pass\n", "pkg/locked/m.py": ""}
        src = tmp_path / "src"
        for rel, text in files.items():
            _write_text(src, rel, text)
        (src / "pkg" / "locked").chmod(0)
        try:
            assert _defined_at(tmp_path, capsys, {}, ["Task"]) == {"Task": None}
        finally:
            (src / "pkg" / "locked").chmod(0o755)

    def test_one_pass_reads_each_file_once(self, tmp_path: Path, capsys, monkeypatch: pytest.MonkeyPatch) -> None:
        reads: list[str] = []
        split: list[int] = []
        real_read, real_split = mod._read_source, mod._text_lines
        monkeypatch.setattr(mod, "_read_source", lambda path: reads.append(path.name) or real_read(path))
        monkeypatch.setattr(mod, "_text_lines", lambda text: split.append(1) or real_split(text))
        files = {**PKG, "pkg/a.py": "class A:\n    pass\n", "pkg/b.py": "from .a import A\n\n\nclass B:\n    pass\n",
                 "pkg/c.py": "value = 1\n"}
        # A's cited file only imports it: the walk reuses that file, and reads every other one once for A, B, C
        entries = [MAIN_ENTRY, {"export_name": "A", "source_file": "pkg/b.py", "source_line": 1}]
        assert _defined_at(tmp_path, capsys, files, ["A", "B", "C"], entries) == {"A": "pkg/a.py:1",
                                                                                   "B": "pkg/b.py:4", "C": None}
        assert sorted(reads) == ["__init__.py", "a.py", "b.py", "c.py", "main.py"]
        # only the cited file and the one walked text that holds a name are split into lines
        assert len(split) == 2

    def test_a_cited_hit_needs_no_walk(self, tmp_path: Path, capsys, monkeypatch: pytest.MonkeyPatch) -> None:
        walks: list[int] = []
        real_tree = mod._DeclarationLookup._tree
        monkeypatch.setattr(mod._DeclarationLookup, "_tree", lambda self: walks.append(1) or real_tree(self))
        files = {**PKG, "pkg/a.py": "class A:\n    pass\n", "pkg/b.py": "class B:\n    pass\n"}
        entries = [MAIN_ENTRY, {"export_name": "A", "source_file": "pkg/a.py", "source_line": 1},
                   {"export_name": "B", "source_file": "pkg/b.py", "source_line": 1}]
        assert _defined_at(tmp_path, capsys, files, ["A", "B"], entries) == {"A": "pkg/a.py:1", "B": "pkg/b.py:1"}
        assert walks == []
        assert _defined_at(tmp_path, capsys, files, ["A", "B", "C"], entries)["C"] is None
        assert walks == [1]  # one walk for every name a cited file did not settle

    def test_a_map_that_cites_no_file_walks_the_source_root(self, tmp_path: Path, capsys) -> None:
        files = {"pkg/models/data_point.py": "import uuid\n\n\nclass DataPoint:\n    pass\n",
                 "web/point.ts": "export interface WebPoint {}\n"}
        out = _defined_at(tmp_path, capsys, files, ["DataPoint", "WebPoint"], [{"export_name": "DataPoint"}])
        assert out == {"DataPoint": "pkg/models/data_point.py:4", "WebPoint": "web/point.ts:1"}

    def test_the_lookup_rules_are_opt_in(self, tmp_path: Path) -> None:
        # verify, fix and definition-lines keep the import, star-import, re-export and indented matches
        src = tmp_path / "src"
        _write_text(src, "m.py", "from x import *\n")
        _write_text(src, "n.py", "from x import X\n\n\ndef f():\n    X = 1\n")
        _write_text(src, "o.py", "from .x import X as X\n")
        _write_text(src, "r.js", "const X = require('./x');\n")
        _write_text(src, "q.js", "const a = 1, X = require('./x');\n")
        _write_text(src, "p.js", "const X =\n  require('./x');\n")
        _write_text(src, "s.js", "exports.X = require('./x');\n")
        _write_text(src, "t.ts", "export { X as X } from './x';\n")
        _write_text(src, "u.js", "module.exports = {\n  X: require('./x'),\n};\n")
        # the default-mode `require` declarator, as a statement, a later declarator or a broken line
        for rel in ("m.py", "n.py", "o.py", "r.js", "q.js", "p.js", "s.js", "t.ts"):
            assert mod.find_definition_lines(rel, "X", src) == [1], rel
        assert mod.find_definition_lines("u.js", "X", src) == [2]
        for rel in ("m.py", "n.py", "o.py", "r.js", "q.js", "p.js", "s.js", "t.ts", "u.js"):
            assert mod._definition_matches(rel, "X", src, declarations_only=True)[:3] == ([], set(), set()), rel


class TestDeclaredLine:
    """declared_line: the defined_at rule for one file, public for skf-extraction-snapshot.py's
    baseline gaps (#682), and the rule the lookup itself runs."""

    @pytest.mark.parametrize("rel, text, name, line", [
        ("cognee/__init__.py", "from .version import get_cognee_version\n\n__version__ = get_cognee_version()\n",
         "__version__", 3),
        ("cognee/api/v1/__init__.py", "from cognee.api.v1.visualize import visualize_graph as visualize\n",
         "visualize", 1),
        ("pkg/m.py", "import os\n\n\nasync def add(x):\n    pass\n", "add", 4),
        ("pkg/m.ts", "export const a = 1;\nexport class X {}\n", "X", 2),
        # a module or package named after the name declares it at line 1
        ("cognee/api/v1/session/session.py", "def get_session():\n    pass\n", "session", 1),
        ("cognee/modules/pipelines/__init__.py", "from .tasks import Task\n", "pipelines", 1),
        ("pkg/widget/index.ts", "export const a = 1;\n", "widget", 1),
    ], ids=["dunder", "alias-that-renames", "async-def", "ts-class", "module", "package", "ts-package"])
    def test_a_declaration_gives_its_line(self, tmp_path: Path, rel: str, text: str, name: str, line: int) -> None:
        _write_text(tmp_path, rel, text)
        assert mod.declared_line(rel, name, tmp_path) == line
        # lines read already are not read again: the same answer for the file's segments
        lines = (tmp_path / rel).read_text(encoding="utf-8").split("\n")
        assert mod.declared_line(tuple(rel.split("/")), name, lines=lines) == line

    @pytest.mark.parametrize("rel, text, name", [
        ("pkg/m.py", "from .version import __version__\n", "__version__"),
        ("pkg/m.py", "from .models import *\n", "X"),
        ("pkg/m.py", "def outer():\n    X = 1\n", "X"),
        ("pkg/m.py", "# X = 1\n", "X"),
        ("pkg/m.ts", "export { X } from './x';\n", "X"),
        ("pkg/m.js", "const X = require('./x');\n", "X"),
        ("pkg/m.py", "class App:\n    def update(self):\n        pass\n", "App.update"),
        ("pkg/m.go", "func X() {}\n", "X"),
        ("pkg/m.py", "def run_startup_migrations():\n    pass\n", "run_migrations"),
    ], ids=["plain-import", "star-import", "indented-local", "comment", "export-list", "require-binding", "dotted",
            "no-rule-family", "removed"])
    def test_no_declaration_gives_none(self, tmp_path: Path, rel: str, text: str, name: str) -> None:
        _write_text(tmp_path, rel, text)
        assert mod.declared_line(rel, name, tmp_path) is None

    def test_an_export_default_line_declares_default(self, tmp_path: Path) -> None:
        # #929: the export named `default`; an indented one (a `declare module` block) does not count
        _write_text(tmp_path, "pkg/m.ts", "import { storybookTest } from './test';\nexport default storybookTest;\n")
        assert mod.declared_line("pkg/m.ts", "default", tmp_path) == 2
        _write_text(tmp_path, "pkg/d.ts", "declare module 'm' {\n  export default foo;\n}\n")
        assert mod.declared_line("pkg/d.ts", "default", tmp_path) is None
        _write_text(tmp_path, "pkg/c.js", "module.exports = function () {};\n")
        assert mod.declared_line("pkg/c.js", "default", tmp_path) is None

    def test_a_file_it_cannot_read_or_outside_the_root_gives_none(self, tmp_path: Path) -> None:
        _write_text(tmp_path, "outside.py", "X = 1\n")
        root = tmp_path / "src"
        root.mkdir()
        assert mod.declared_line("pkg/gone.py", "X", root) is None
        assert mod.declared_line("../outside.py", "X", root) is None
        assert mod.declared_line(str(tmp_path / "outside.py"), "X", root) is None
        assert mod.declared_line("pkg/m.py", "", root) is None
        with pytest.raises(ValueError, match="source_root"):
            mod.declared_line("pkg/m.py", "X")

    def test_the_module_rule_is_optional(self, tmp_path: Path) -> None:
        # a removed function named after its file is no declaration without the module rule
        _write_text(tmp_path, "pkg/widget.py", "def other():\n    pass\n")
        assert mod.declared_line("pkg/widget.py", "widget", tmp_path) == 1
        assert mod.declared_line("pkg/widget.py", "widget", tmp_path, module_fallback=False) is None
        _write_text(tmp_path, "pkg/widget.py", "import os\n\n\ndef widget():\n    pass\n")
        assert mod.declared_line("pkg/widget.py", "widget", tmp_path, module_fallback=False) == 4

    @pytest.mark.skipif(not hasattr(os, "symlink"), reason="no symlinks")
    def test_a_symlinked_cited_file_is_not_read(self, tmp_path: Path) -> None:
        """The lookup's guards hold when declared_line reads the file: no
        symlink on its path (into the root or out of it), its real path
        inside the root, and no file the lookup skips."""
        outside = _write_text(tmp_path, "outside/secret.py", "X = 1\n")
        root = tmp_path / "src"
        inside = _write_text(root, "pkg/real.py", "X = 1\n")
        try:
            (root / "pkg" / "out.py").symlink_to(outside)
            (root / "pkg" / "in.py").symlink_to(inside)
            (root / "linked").symlink_to(root / "pkg", target_is_directory=True)
        except OSError as exc:
            pytest.skip(f"cannot create a symlink: {exc}")
        assert mod.declared_line("pkg/real.py", "X", root) == 1
        for rel in ("pkg/out.py", "pkg/in.py", "linked/real.py"):
            assert mod.declared_line(rel, "X", root) is None, rel
        for rel in ("pkg/test_m.py", "pkg/conftest.py"):
            _write_text(root, rel, "X = 1\n")
            assert mod.declared_line(rel, "X", root) is None, rel

    def test_one_cache_reads_each_file_once(self, tmp_path: Path, monkeypatch) -> None:
        _write_text(tmp_path, "pkg/m.py", "A = 1\nB = 2\n")
        reads: list[Path] = []
        real = mod._read_lines
        monkeypatch.setattr(mod, "_read_lines", lambda path: reads.append(path) or real(path))
        cache = mod.SourceCache()
        assert [mod.declared_line("pkg/m.py", n, tmp_path, cache=cache) for n in ("A", "B", "C")] == [1, 2, None]
        assert len(reads) == 1

    def test_the_lookup_runs_it(self, tmp_path: Path, capsys) -> None:
        # classify-stale's defined_at for a cited file is declared_line's line
        files = {**PKG, "pkg/m.py": "import os\n\nX = 1\n"}
        entries = [MAIN_ENTRY, {"export_name": "X", "source_file": "pkg/m.py", "source_line": 1}]
        assert _defined_at(tmp_path, capsys, files, ["X"], entries) == {"X": "pkg/m.py:3"}
        assert mod.declared_line("pkg/m.py", "X", tmp_path / "src") == 3


class TestBaselineGaps:
    """baseline_gaps (#687): the map entries an extraction left out whose cited file still declares them, the one
    selection skf-extraction-snapshot.py and skf-build-change-manifest.py baseline-gaps both call."""

    # cognee's shape: the runner reports none of these, the diff would read each as deleted
    COGNEE = {
        "cognee/__init__.py": ("from .version import get_cognee_version\nfrom .api.v1 import visualize\n\n"
                               "__version__ = get_cognee_version()\n"),
        "cognee/api/v1/__init__.py": "from cognee.api.v1.visualize import visualize_graph as visualize\n",
        "cognee/api/v1/session/session.py": "def get_session():\n    pass\n",
        "cognee/modules/pipelines/__init__.py": "from .tasks import Task\n",
        "cognee/run_migrations.py": "async def run_migrations():\n    pass\n",
    }
    ENTRIES = [
        {"export_name": "__version__", "export_type": "variable", "source_file": "cognee/__init__.py"},
        {"export_name": "visualize", "export_type": "alias", "source_file": "cognee/api/v1/__init__.py"},
        {"export_name": "session", "export_type": "module", "source_file": "cognee/api/v1/session/session.py"},
        {"export_name": "pipelines", "export_type": "module", "source_file": "cognee/modules/pipelines/__init__.py"},
        {"export_name": "run_startup_migrations", "export_type": "async_function",
         "source_file": "cognee/run_migrations.py"},
    ]

    def _root(self, tmp_path: Path, files: dict) -> Path:
        for rel, text in files.items():
            _write_text(tmp_path, rel, text)
        return tmp_path

    def test_the_names_the_runner_leaves_out_and_a_real_deletion(self, tmp_path: Path) -> None:
        root = self._root(tmp_path, self.COGNEE)
        files = {e["source_file"] for e in self.ENTRIES}
        gaps, unchecked = mod.baseline_gaps({"entries": self.ENTRIES}, root, set(), files)
        assert [(g["name"], g["file"], g["line"], g["export_type"]) for g in gaps] == [
            ("__version__", "cognee/__init__.py", 4, "variable"),
            ("visualize", "cognee/api/v1/__init__.py", 1, "alias"),
            ("session", "cognee/api/v1/session/session.py", 1, "module"),
            ("pipelines", "cognee/modules/pipelines/__init__.py", 1, "module"),
        ]
        assert all(g["entry"] is None for g in gaps) and unchecked == []
        # run_startup_migrations is declared no more: no gap, so the diff reports it deleted

    def test_what_is_left_out(self, tmp_path: Path) -> None:
        root = self._root(tmp_path, {"pkg/a.py": "_x = 1\n_y = 2\n_z = 3\n_w = 4\nclass C:\n    m = 1\n",
                                     "pkg/b.py": "_q = 1\n"})
        entries = [
            {"export_name": "_x", "source_file": "pkg/a.py"},             # held under its name
            {"export_name": "_impl", "source_file": "pkg/a.py", "reexported_as": "_y"},  # held under its target
            {"export_name": "_z", "source_file": "pkg/a.py"},             # listed already
            {"export_name": "C.gone", "source_file": "pkg/a.py"},         # a member its file names nowhere
            {"export_name": "_q", "source_file": "pkg/b.py"},             # a file not checked
            {"export_name": "_w", "source_file": ".\\pkg\\a.py"},         # the one gap, its path normalized
            {"export_name": "_w", "source_file": "pkg/a.py"},             # once per name and file
            {"export_name": "a", "export_type": "function", "source_file": "pkg/a.py"},  # no module rule
            "not an entry", {"export_name": 3, "source_file": "pkg/a.py"},
        ]
        gaps, unchecked = mod.baseline_gaps({"entries": entries}, root, {("_x", "pkg/a.py"), ("_y", "pkg/a.py")},
                                            {"pkg/a.py"}, {("_z", "pkg/a.py")})
        assert gaps == [{"name": "_w", "file": "pkg/a.py", "line": 4, "entry": None}] and unchecked == []

    def test_a_top_level_reexport_map_holds_the_target(self, tmp_path: Path) -> None:
        root = self._root(tmp_path, {"pkg/a.py": "_impl = 1\n"})
        prov = {"reexport_map": {"_impl": "Public"}, "entries": [{"export_name": "_impl", "source_file": "pkg/a.py"}]}
        assert mod.baseline_gaps(prov, root, {("Public", "pkg/a.py")}, {"pkg/a.py"}) == ([], [])
        assert mod.baseline_gaps(prov, root, set(), {"pkg/a.py"})[0][0]["name"] == "_impl"

    def test_another_language_is_unchecked(self, tmp_path: Path) -> None:
        root = self._root(tmp_path, {"src/lib.rs": "pub const _X: u8 = 1;\n", "web/a.ts": "export const _y = 1;\n"})
        entries = [{"export_name": "_X", "source_file": "src/lib.rs"}, {"export_name": "_y", "source_file": "web/a.ts"}]
        gaps, unchecked = mod.baseline_gaps({"entries": entries}, root, set(), {"src/lib.rs", "web/a.ts"})
        assert [(g["name"], g["line"]) for g in gaps] == [("_y", 1)] and "export_type" not in gaps[0]
        assert unchecked == [{"name": "_X", "file": "src/lib.rs", "export_type": None}]

    def test_a_file_the_lookup_will_not_read_and_a_dotted_module_are_unchecked(self, tmp_path: Path) -> None:
        """declared_line refuses a test file, a symlinked path and one outside the root, and a dotted module name
        its path does not end in has no declaring line: each is listed to read by eye rather than read as deleted. A file that is gone is
        neither (its entries are deleted), and neither is a member its file names nowhere."""
        root = self._root(tmp_path / "src", {"pkg/test_util.py": "_helper = 1\n", "pkg/real.py": "_x = 1\n",
                                             "pkg/api/v1/__init__.py": "", "outside.py": ""})
        (tmp_path / "elsewhere.py").write_text("_out = 1\n", encoding="utf-8")
        (root / "pkg" / "link.py").symlink_to(root / "pkg" / "real.py")
        entries = [
            {"export_name": "_helper", "export_type": "variable", "source_file": "pkg/test_util.py"},
            {"export_name": "_x", "source_file": "pkg/link.py"},
            {"export_name": "_out", "source_file": "../elsewhere.py"},
            {"export_name": "core.v1", "export_type": "module", "source_file": "pkg/api/v1/__init__.py"},
            {"export_name": "App.run", "export_type": "method", "source_file": "pkg/real.py"},
            {"export_name": "_gone", "source_file": "pkg/gone.py"},
        ]
        files = {"pkg/test_util.py", "pkg/link.py", "../elsewhere.py", "pkg/api/v1/__init__.py", "pkg/real.py",
                 "pkg/gone.py"}
        gaps, unchecked = mod.baseline_gaps({"entries": entries}, root, set(), files)
        assert gaps == []
        assert unchecked == [
            {"name": "_helper", "file": "pkg/test_util.py", "export_type": "variable"},
            {"name": "_x", "file": "pkg/link.py", "export_type": None},
            {"name": "_out", "file": "../elsewhere.py", "export_type": None},
            {"name": "core.v1", "file": "pkg/api/v1/__init__.py", "export_type": "module"},
        ]

    # (the file, its text, {a member it declares: its line}, the members it proves gone, the ones it does not settle)
    MEMBERS = {
        "python": ("pkg/app.py", """\
import abc
from typing import TYPE_CHECKING, Generic, T, overload

class Base(abc.ABC, Generic[T]):
    def close(self):
        pass


class Other:
    def stop(self):
        pass


class App(Base):
    name: str
    LIMIT = 3

    async def update(self, *, live=False):
        pass

    @classmethod
    def from_env(cls):
        pass

    @overload
    def split(self, text: str) -> list: ...

    @overload
    def split(self, text: bytes) -> list: ...

    def split(self, text):
        size = len(text)
        return [size]

    class Meta:
        order = 1

    if TYPE_CHECKING:
        def typed(self): ...


App.patched = App.update
""", {"App.name": 15, "App.LIMIT": 16, "App.update": 18, "App.from_env": 22, "App.split": 26, "App.Meta.order": 36,
      "App.typed": 39, "App.patched": 42, "App.close": 5, "Other.stop": 10},
            ["App.stop", "Base.update", "App.gone", "Other.name", "Gone.drop"], ["Gone.stop", "App.size"]),
        "tsjs": ("src/client.ts", """\
export class Pool {
  drain(): void {}
}

/* class Client { drain() {} } */
export abstract class Client<
  T extends {
    play?: () => void;
  } = { play: () => void },
> extends Base<T> {
  static readonly LIMIT = 3;
  url?: string;
  private cb = () => { const depth = `}${[1].map((x) => `{${x}`)}`; };
  constructor(url: string) { super(); }
  get size(): number { return /[{]/.test('}') ? 1 : 0; }
  @log() async send<B>(
    body: B,
  ): Promise<void> {
    later(body);
  }
  abstract flush(): void;
}

export interface Options {
  retry: number;
  'max-age': number;
  onDone(): void;
}

export enum Mode {
  Fast = 'fast',
  Slow,
}

export const tools = {
  run() {},
  walk: () => {},
};

export namespace Text {
  export function trim(s: string) { return s; }
}

export const Menu = () => {
  Item();
};
Menu.Item = Item;

export interface Sub<T = {}> extends Pool, Spare {
  own: 1;
}

export type Event =
  | {
      type: 'a';
    }
  | {
      bar: string;
    };

export const docs = enabled
  ? {}
  : {
      page: 1,
    };

interface Spare {
  drain(): void;
}

export const modes = {
  light: 1,
} as const;

export class Timer extends Pair<string, number> implements Clock {
  start() {}
}

class Pair<A, B> {
  first() {}
}
""", {"Pool.drain": 2, "Client.LIMIT": 11, "Client.url": 12, "Client.cb": 13, "Client.size": 15, "Client.send": 16,
      "Client.flush": 21, "Options.retry": 25, "Options.onDone": 27, "Mode.Fast": 31, "Mode.Slow": 32,
      "tools.run": 36, "tools.walk": 37, "Text.trim": 41, "Menu.Item": 47, "Sub.drain": 2, "Event.type": 55,
      "Event.bar": 58, "docs.page": 64, "modes.light": 72, "Timer.start": 76,
      "Timer.first": 80},
                 ["Pool.gone", "Sub.gone", "Options.gone", "Mode.gone", "tools.gone", "Text.gone", "Event.gone",
                  "Gone.drop", "modes.gone", "Timer.gone"],
                 # the file still holds the word, or the class has a base from elsewhere
                 ["Client.drain", "Pool.send", "Options.url", "Mode.run", "tools.trim", "Gone.run", "Client.gone",
                  "docs.gone"]),
    }

    @pytest.mark.parametrize("language", sorted(MEMBERS))
    def test_a_member_is_a_gap_only_while_its_own_class_declares_it(self, tmp_path: Path, language: str) -> None:
        """The runner reports no class member, so a diff read each dotted entry as removed and an update deleted what
        the skill wrote for it. A member its class (or one of the file that class extends) declares is a gap at its
        line, an overload at its first; one another class of the file has does not count, and one the file does not
        prove gone is left to a by-eye read."""
        file, text, declared, gone, unsettled = self.MEMBERS[language]
        root = self._root(tmp_path, {file: text})
        entries = [{"export_name": n, "export_type": "method", "source_file": file} for n in [*declared, *gone, *unsettled]]
        gaps, unchecked = mod.baseline_gaps({"entries": entries}, root, set(), {file})
        assert {g["name"]: g["line"] for g in gaps} == declared
        assert [u["name"] for u in unchecked] == unsettled
        assert all(g["export_type"] == "method" and g["entry"] is None and g["file"] == file for g in gaps)

    @pytest.mark.parametrize("file, text, name", [
        ("pkg/a.py", "from .base import Base\n\n\nclass App(Base):\n    pass\n", "App.stop"),
        ("pkg/a.py", "import base\n\n\nclass Near(base.Base):\n    pass\n\n\nclass App(Near):\n    pass\n", "App.stop"),
        ("pkg/a.py", "from ._core import App\n", "App.stop"),
        ("pkg/a.py", "from ._core import *\n", "App.stop"),
        ("src/a.ts", "export * from './app';\n", "App.stop"),
        ("pkg/a.py", "from .new import NewApp\n\nApp = NewApp\n", "App.stop"),
        ("pkg/a.py", "try:\n    from ._fast import App\nexcept ImportError:\n    class App:\n        pass\n", "App.stop"),
        ("pkg/a.py", "class _App:\n    def stop(self):\n        pass\n", "App.stop"),
        ("pkg/a.py", "class App:\n    def run(self):\n        stop = 1\n        return stop\n", "App.stop"),
        ("src/a.ts", "import { Base } from './base';\n\nexport class App extends Base {\n  run() {}\n}\n", "App.stop"),
        ("src/a.ts", "import type { P } from './p';\nexport interface App extends P {\n  run: 1;\n}\n", "App.stop"),
        ("src/a.ts", "import type { P } from './p';\nexport type App = Omit<P, 'x'>;\n", "App.stop"),
        ("src/a.ts", "export type App =\n  | {\n      run: 1;\n    }\n  | Other;\n", "App.stop"),
        ("src/a.ts", "export const App =\n  class extends Base {\n    run() {}\n  };\n", "App.stop"),
        ("src/a.ts", "export const App = {\n  ...base,\n  run() {},\n};\n", "App.stop"),
        ("src/a.ts", "export { App } from './app';\n", "App.stop"),
        ("src/a.ts", "export type App =\n  | { ok: true; run: 1 }\n  | { ok: false; stop: 1 };\n", "App.stop"),
        ("src/a.ts", "export class App {\n  a = () => `\n    x/*\n  `;\n  stop() {}\n  /** b */\n  b() {}\n}\n", "App.stop"),
        ("src/a.ts", "export default class {\n  stop() {}\n}\n", "App.stop"),
        ("src/a.ts", "export class App {\n  run() {}\n", "App.stop"),
        ("pkg/a.py", "class App:\n    def run(self):\n        self.stop()\n", "App.stop"),
        ("pkg/a.py", "class App:\n    def __init__(self):\n        self.name = 1\n", "App.name"),
        ("pkg/a.py", "class App:\n    pass\n\n\nsetattr(App, 'stop', None)\n", "App.stop"),
        ("pkg/a.py", "class App:\n    def stop(self) print\n", "App.stop"),
        ("pkg/a.py", "from .impl import App\n\nstop = App.stop\n", "App.stop"),
        ("src/a.ts", "export class App {\n  constructor(readonly name: string) {}\n}\n", "App.name"),
        ("src/a.ts", "export class App {\n  stop() {}\n", "App.stop"),
        ("src/a.ts", "export class App { stop() {} }\n", "App.stop"),
        ("pkg/a.py", "from .protocol import Protocol\n\n\nclass App(Protocol):\n    pass\n", "App.stop"),
        ("pkg/a.py", "from . import abc\n\n\nclass App(abc.ABC):\n    pass\n", "App.stop"),
        ("pkg/a.py", "import asyncio\n\n\nclass App(asyncio.Protocol):\n    pass\n", "App.stop"),
        ("pkg/a.py", "from asyncio import Protocol\n\n\nclass App(Protocol):\n    pass\n", "App.stop"),
        ("pkg/a.py", "try:\n    from ._fast import Protocol\nexcept ImportError:\n    from typing impo"
         "rt Protocol\n\n\nclass App(Protocol):\n    pass\n", "App.stop"),
        ("pkg/a.py", "from .base import Base\n\nobject = Base\n\n\nclass App(object):\n    pass\n", "App.stop"),
        ("src/a.ts", "export type * from './app';\n", "App.stop"),
        ("src/a.ts", "class Base {\n  stop() {}\n}\nexport class App { make() { return class extends B"
         "ase {}; } }\n", "App.stop"),
        ("src/a.ts", "export type App = {\n  [P in K]: string;\n};\n", "App.stop"),
        ("src/a.ts", "export type App = {\n  readonly [P in K]?: string;\n};\n", "App.stop"),
        ("src/a.ts", "import { Far } from './far';\n\nclass Base extends Far {\n  run() {}\n}\nexport "
         "class App extends Base {\n  go() {}\n}\n", "App.stop"),
        ("pkg/a.py", "from typing import TYPE_CHECKING\n\nif TYPE_CHECKING:\n    from typing import Protocol\nelse:\n"
         "    from ._compat import Runtime\n    Protocol = Runtime\n\n\nclass App(Protocol):\n    pass\n", "App.stop"),
        ("pkg/a.py", "import typing as t\n\nfrom ._compat import shim\n\nt, other = shim(t)\n\n\nclass App(t.Protocol):\n"
         "    pass\n", "App.stop"),
        ("src/a.ts", "import { Far } from './far';\n\nexport class App<T = { x: '<' }> extends Far<T> {\n  go() {}\n}\n",
         "App.stop"),
        ("src/a.ts", "export class $App {\n  // $zap() went to the plugin\n  go() {}\n}\n", "$App.$zap"),
        ("pkg/a.go", "package a\n\nfunc (a *App) Stop() {}\n", "App.Stop"),
    ], ids=["py-imported-base", "py-base-of-base", "py-moved", "py-star", "ts-star", "py-alias", "py-stub",
            "py-unnamed-owner", "py-local", "ts-imported-base", "ts-interface-base", "ts-type-of-another", "ts-union-arm-elsewhere", "ts-class-value",
            "ts-spread", "ts-barrel", "ts-one-line-arm", "ts-comment-in-template", "ts-unnamed-owner",
            "ts-unbalanced-word-absent", "py-called", "py-attribute", "py-setattr", "py-syntax-error", "py-imported",
            "ts-parameter", "ts-unbalanced", "ts-one-line", "py-own-protocol", "py-own-abc-by-module",
            "py-asyncio-protocol", "py-protocol-from-asyncio", "py-protocol-from-two-places", "py-own-object",
            "ts-star-type", "ts-one-line-other-base", "ts-mapped-key", "ts-readonly-mapped-key", "ts-base-of-base",
            "py-protocol-else", "py-typing-rebound", "ts-bracket-in-type-default", "ts-dollar-names", "go"])
    def test_a_member_the_rule_cannot_settle_is_unchecked(self, tmp_path: Path, file: str, text: str,
                                                          name: str) -> None:
        # never read as removed in silence, also when the file exports a function of the member's name: a by-eye read
        # settles it
        root = self._root(tmp_path, {file: text})
        prov = {"entries": [{"export_name": name, "export_type": "method", "source_file": file}]}
        for held in (set(), {(name.split(".")[1], file)}):
            assert mod.baseline_gaps(prov, root, held, {file}) == (
                [], [{"name": name, "file": file, "export_type": "method"}])

    @pytest.mark.parametrize("imports, bases", [
        ("from typing import Generic, Protocol, T", "Protocol, Generic[T]"), ("import typing", "typing.Protocol"),
        ("import typing as t", "t.Generic[t.T]"), ("from typing_extensions import Protocol", "Protocol"),
        ("from abc import ABC", "ABC"), ("import abc", "abc.ABC"), ("X = 1", "object"),
        ("from typing import Protocol as P", "P"),
        ("try:\n    from typing import Protocol\nexcept ImportError:\n    from typing_extensions import Protocol", "Protocol"),
    ])
    def test_a_standard_base_adds_no_member(self, tmp_path: Path, imports: str, bases: str) -> None:
        # the other side of the own and asyncio `Protocol` rows above: these say nothing of a member, so it is gone
        root = self._root(tmp_path, {"pkg/a.py": f"{imports}\n\n\nclass App({bases}):\n    run = 1\n"})
        entries = [{"export_name": n, "source_file": "pkg/a.py"} for n in ("App.run", "App.stop")]
        gaps, unchecked = mod.baseline_gaps({"entries": entries}, root, set(), {"pkg/a.py"})
        assert [g["name"] for g in gaps] == ["App.run"] and unchecked == []

    @pytest.mark.skipif(sys.platform == "win32", reason="Windows looks the long name up as a missing file")
    def test_a_path_that_cannot_be_looked_up_is_unchecked(self, tmp_path: Path) -> None:
        # Python 3.11 to 3.13 raise from Path.exists() here, which halted a run that 14.1.0 finished
        file = "x" * 300 + ".py"
        gaps, unchecked = mod.baseline_gaps({"entries": [{"export_name": "App.stop", "source_file": file}]},
                                            tmp_path, set(), {file})
        assert gaps == [] and [u["name"] for u in unchecked] == ["App.stop"]

    @pytest.mark.parametrize("text", [
        "".join(f"V{i} = {i}\n" for i in range(300)) + "class App:\n    run = 1\n",
        "class App:\n" + "".join(f"    v{i} = {i}\n" for i in range(300)),
    ], ids=["module", "class"])
    def test_a_deleted_member_does_not_read_the_whole_file_again(self, tmp_path: Path, monkeypatch, text: str) -> None:
        # 200 names gone from a file of 20,000 statements took 17 s when each name went through them all
        root = self._root(tmp_path, {"pkg/a.py": text})
        counts = []
        for names in (1, 50):
            seen = {"_py_block": 0, "_word_lines": 0}
            with monkeypatch.context() as patch:
                for helper in seen:
                    def counted(value, helper=helper, rule=getattr(mod, helper)):
                        seen[helper] += 1
                        return rule(value)
                    patch.setattr(mod, helper, counted)
                entries = [{"export_name": f"App.gone{i}", "source_file": "pkg/a.py"} for i in range(names)]
                assert mod.baseline_gaps({"entries": entries}, root, set(), {"pkg/a.py"}) == ([], [])
            counts.append(seen)
        assert counts == [{"_py_block": 3, "_word_lines": 1}] * 2  # the module for two facts, and the class

    def test_a_member_in_another_unicode_form_is_declared(self, tmp_path: Path) -> None:
        # Python reads `\ufb01nd` (one ligature) as `find`, so the file's text does not hold the name its class declares
        root = self._root(tmp_path, {"pkg/a.py": "class App:\n    x = 1\n\n    def \ufb01nd(self):\n        pass\n"})
        gaps, unchecked = mod.baseline_gaps(
            {"entries": [{"export_name": "App.find", "source_file": "pkg/a.py"}]}, root, set(), {"pkg/a.py"})
        assert [(g["name"], g["line"]) for g in gaps] == [("App.find", 4)] and unchecked == []

    def test_a_long_call_chain_does_not_stop_a_run(self, tmp_path: Path) -> None:
        # `ast.unparse` raised RecursionError on it, in `verify` too, which 14.1.0 finished
        # an assignment counts only for the class its whole chain names
        text = ("x" + ".a()" * 250 + ".stop = 1\n\n\nclass App:\n    class Meta:\n        pass\n\n\nclass Pool:\n"
                "    def stop(self):\n        pass\n\n\nPool.halt = 1\nApp.halt = 2\nApp.Else.limit = 3\n"
                "App.Meta.limit = 4\nApp.Meta.stop = 5\n")
        root, names = self._root(tmp_path, {"pkg/a.py": text}), ["App.Meta.limit", "App.halt", "App.stop"]
        prov = {"entries": [{"export_name": n, "export_type": "method", "source_file": "pkg/a.py", "source_line": 4}
                            for n in names]}
        gaps, unchecked = mod.baseline_gaps(prov, root, set(), {"pkg/a.py"})
        assert {g["name"]: g["line"] for g in gaps} == {"App.halt": 15, "App.Meta.limit": 17} and unchecked == []
        assert [(s["export_name"], s["definition_lines"]) for s in mod.verify({"exports": names}, prov, root)["stale"]] == [
            (n, []) for n in names]

    def test_a_file_that_is_there_but_cannot_be_read_proves_nothing(self, tmp_path: Path, monkeypatch) -> None:
        root = self._root(tmp_path, {"pkg/a.py": "class App:\n    pass\n"})
        monkeypatch.setattr(mod, "_read_lines", lambda path: None)
        entries = [{"export_name": "App.stop", "source_file": f} for f in ("pkg/a.py", "pkg/deleted.py")]
        _, unchecked = mod.baseline_gaps({"entries": entries}, root, set(), {"pkg/a.py", "pkg/deleted.py"})
        assert [u["file"] for u in unchecked] == ["pkg/a.py"]

    def test_a_long_elif_chain_does_not_halt_the_lookup(self, tmp_path: Path) -> None:
        # each `elif` nests one level deeper in the syntax tree
        chain = "if K == 0:\n    A = 0\n" + "".join(f"elif K == {i}:\n    A = {i}\n" for i in range(1, 1200))
        root = self._root(tmp_path, {"pkg/a.py": chain + "class App:\n    def run(self):\n        pass\n"})
        entries = [{"export_name": n, "source_file": "pkg/a.py"} for n in ("App.run", "App.stop")]
        gaps, unchecked = mod.baseline_gaps({"entries": entries}, root, set(), {"pkg/a.py"})
        assert ([(g["name"], g["line"]) for g in gaps], unchecked) == ([("App.run", 2402)], [])

    def test_a_long_line_is_scanned_in_linear_time(self, monkeypatch) -> None:
        # each `/` of a one-line bundle looked for a keyword from the start of the line
        seen, rule = [], mod._JS_REGEX_AFTER_RE
        monkeypatch.setattr(mod, "_JS_REGEX_AFTER_RE", types.SimpleNamespace(search=lambda s: seen.append(s) or rule.search(s)))
        assert mod._js_line_depths(["a/b;" * 500 + "function f() { return /[{]/; }"]) == [0, 0]
        assert len(seen) == 501 and max(map(len, seen)) <= 40

    def test_a_prefixed_name_is_never_held_twice(self, tmp_path: Path) -> None:
        """A map may write a module-level name with its module (`ops.text.Splitter`). When the extraction holds it
        under its plain name, a gap would put it in the map twice, so it is left to the diff as before; a member
        behind the prefix, and a name the extraction lacks, are gaps. A prefix that is not on the path is none."""
        file = "pkg/ops/text.py"
        root = self._root(tmp_path, {file: "class Splitter:\n    def split(self):\n        pass\n\n\n_LIMIT = 1\n"})
        entries = [{"export_name": n, "source_file": file} for n in (
            "ops.text.Splitter", "pkg.Splitter", "ops.text.Splitter.split", "ops.text._LIMIT", "ops.text.gone",
            "other.Splitter", "other._LIMIT")]
        gaps, unchecked = mod.baseline_gaps({"entries": entries}, root, {("Splitter", file)}, {file})
        assert {g["name"]: g["line"] for g in gaps} == {"ops.text.Splitter.split": 2, "ops.text._LIMIT": 6}
        assert [u["name"] for u in unchecked] == ["other.Splitter", "other._LIMIT"]
        # no runner (Quick tier): the plain name is held nowhere, so the entry itself is the gap
        gaps, _ = mod.baseline_gaps({"entries": entries[:1]}, root, set(), {file})
        assert gaps == [{"name": "ops.text.Splitter", "file": file, "line": 1, "entry": None}]

    def test_no_entries(self, tmp_path: Path) -> None:
        assert mod.baseline_gaps({}, tmp_path, set(), {"x.py"}) == ([], [])
        assert mod.baseline_gaps({"entries": None}, tmp_path, set(), {"x.py"}) == ([], [])

    def test_one_cache_reads_each_file_once(self, tmp_path: Path, monkeypatch) -> None:
        root = self._root(tmp_path, {"pkg/m.py": "_a = 1\n_b = 2\n"})
        reads: list[Path] = []
        real = mod._read_lines
        monkeypatch.setattr(mod, "_read_lines", lambda path: reads.append(path) or real(path))
        entries = [{"export_name": n, "source_file": "pkg/m.py"} for n in ("_a", "_b", "_c")]
        gaps, _ = mod.baseline_gaps({"entries": entries}, root, set(), {"pkg/m.py"})
        assert [g["name"] for g in gaps] == ["_a", "_b"] and len(reads) == 1


class TestAMemberStaysWithItsOwnClass:
    """A member its class inherits from another file, or that moved with its class, is recorded at the line that names
    the class. `fix` moved such an entry onto the one other class of the file with a member of that name, so every
    later audit read drift on unchanged source."""

    FILES = {
        "app.py": ("from .stats import _View\n\n\nclass UpdateHandle:\n    def stats(self): ...\n\n"
                   "    async def watch(self): ...\n\n\nclass DropHandle(_View):\n    pass\n"),
        "app.ts": ("import { View } from './stats';\n\n\nexport class UpdateHandle {\n  stats() {}\n\n"
                   "  watch() {}\n}\n\nexport class DropHandle extends View {\n}\n"),
    }

    @pytest.mark.parametrize("rel", sorted(FILES))
    def test_fix_moves_a_member_only_to_the_line_its_own_class_declares(self, tmp_path: Path, rel: str) -> None:
        src, skill = tmp_path / "src", tmp_path / "skill"
        _write_text(src, rel, self.FILES[rel])
        _write_text(skill, "SKILL.md", f"`watch` [SRC:{rel}:L6] and [SRC:{rel}:L10]\n")
        prov = {"entries": [{"export_name": n, "export_type": "method", "source_file": rel, "source_line": line}
                            for n, line in (("UpdateHandle.watch", 6), ("DropHandle.watch", 10), ("UpdateHandle.stats", 5))]}
        result = mod.verify({"exports": [e["export_name"] for e in prov["entries"]]}, prov, src, skill)
        # the base's file is not there, so whether the class has the member is not checked
        assert [(s["export_name"], s["definition_lines"]) for s in result["stale"]] == [("UpdateHandle.watch", [7])]
        assert result["summary"]["line_check_skipped"] == 1
        plan = mod.plan_fixes(result, prov, skill)
        assert [e["source_line"] for e in plan["provenance"]["entries"]] == [7, 10, 5]
        assert plan["left_as_warn"] == []
        # with a base that lacks it, the entry is listed and still moves nowhere
        _write_text(src, "stats" + rel[3:], "class _View:\n    pass\n" if rel == "app.py" else "export class View {\n}\n")
        result = mod.verify({"exports": [e["export_name"] for e in prov["entries"]]}, prov, src, skill)
        assert [(s["export_name"], s["definition_lines"]) for s in result["stale"]] == [
            ("DropHandle.watch", []), ("UpdateHandle.watch", [7])]
        plan = mod.plan_fixes(result, prov, skill)
        assert [e["source_line"] for e in plan["provenance"]["entries"]] == [7, 10, 5]
        assert [(x["export_name"], x["why"]) for x in plan["left_as_warn"]] == [("DropHandle.watch", "no-definition-line")]
        # the gap-driven update's spot check of an entry the map holds reads the same answer, with the variant fold
        # (a provenance-line gap) or without it (any other gap)
        for fold in (True, False):
            report = mod.definition_lines_report(rel, "DropHandle.watch", src, 10, None, fold)
            assert report["definition_lines"] == [], fold

    @pytest.mark.parametrize("rel", sorted(FILES))
    def test_classify_stale_reads_no_class(self, tmp_path: Path, rel: str) -> None:
        # Test Skill's gate reads its answer: a name no line of the file defines stays fabricated, save when the class
        # has a base from a file that is not there, and another class's line still clears one
        src = tmp_path / "src"
        _write_text(src, rel, self.FILES[rel])
        names = ["DropHandle.close", "UpdateHandle.close", "DropHandle.watch"]
        prov = {"entries": [{"export_name": n, "source_file": rel, "source_line": 10} for n in names]}
        found = {r["name"]: (r["fabricated"], r["reason"], r["entries"][0]["definition_lines"])
                 for r in mod.classify_stale(names, prov, src)}
        assert found == {"DropHandle.close": (False, "unchecked", []), "UpdateHandle.close": (True, "not-defined", []),
                         "DropHandle.watch": (False, "defined", [7])}


# What a class that inherits gives: (the files, the member `update` of App, the invented member `ghost` of App), each
# answer a `file:line`, _PYTHON (a class of Python itself declares it), the class that is not read, or None (every base
# is read, none declares it).
def _unread(name: str | None, module: str | None = None) -> list[dict]:
    """What classify-stale says of a member whose class it cannot follow: the classes it did not read."""
    return [{"name": name, "module": module}]


_PYTHON = "declared, with no file:line"
_PY_BASE = "class Base(object):\n    def update(self): ...\n"
_PY_AT = "pkg/base.py:2"
_TS_BASE = "export class Base {\n  update() {}\n}\n"
_TS_AT = "src/base.ts:2"


def _py_app(imports: str, bases: str = "Base", **files: str) -> dict[str, str]:
    """pkg/app.py with `class App(<bases>)`, beside the modules `files` give and, without a Base.py, pkg/base.py."""
    return {"pkg/__init__.py": "", **({} if "Base" in files else {"pkg/base.py": _PY_BASE}),
            "pkg/app.py": f"{imports}\n\n\nclass App({bases}):\n    x = 1\n",
            **{f"pkg/{name}.py": text for name, text in files.items()}}


def _ts_app(imports: str, heritage: str = "extends Base", kind: str = "class", **files: str) -> dict[str, str]:
    """src/app.ts with `export class App <heritage>`, beside src/base.ts and the other modules `files` give."""
    return {"src/base.ts": _TS_BASE, "src/app.ts": f"{imports}\n\nexport {kind} App {heritage} {{\n}}\n",
            **{f"src/{name}.ts": text for name, text in files.items()}}


# A base of Python itself: the imports, the bases of App, its members a base has, those none has, those another
# version may have, and the class these name as not read.
PYTHON_BASES = {
    "builtin": ("", "Exception", "args add_note with_traceback __cause__ mro", "ghost", "__notes__", _unread("Exception")),
    "builtins-module": ("import builtins", "builtins.ValueError", "args", "ghost", "_ghost", _unread("ValueError", "builtins")),
    "enum": ("from enum import Enum", "Enum", "name value _missing_ __members__ mro", "ghost upper", "_ghost",
             _unread("Enum", "enum")),
    "enum-and-a-builtin": ("from enum import Enum", "str, Enum", "value upper", "ghost", "", None),
    "enum-module": ("import enum as e", "e.IntFlag", "value bit_length", "ghost", "_ghost", _unread("IntFlag", "enum")),
    "enum-metaclass": ("from enum import EnumMeta", "EnumMeta", "__members__ mro", "ghost", "_ghost", _unread("EnumMeta", "enum")),
    "a-class-of-an-unread-one": ("from django.db import models", "models.Model.__class__", "", "", "add_to_class ghost",
                                 _unread("__class__", "django.db.models.Model")),
    "enum-no-enum": ("from enum import property", "property", "", "", "fget ghost", _unread("property", "enum")),
    "named-tuple": ("from typing import NamedTuple", "NamedTuple", "_asdict _field_defaults _fields _make _replace count",
                    "ghost", "_ghost", _unread("NamedTuple", "typing")),
    "typed-dict": ("from typing_extensions import TypedDict", "TypedDict", "keys", "ghost", "_asdict",
                   _unread("TypedDict", "typing_extensions")),
    "typing-other": ("from typing import SupportsInt", "SupportsInt", "", "", "real ghost", _unread("SupportsInt", "typing")),
    "standard-library-other": ("from threading import Thread", "Thread", "", "", "start ghost", _unread("Thread", "threading")),
    "another-version": ("", "int", "bit_length", "ghost", "take_bytes", _unread("int")),
    "no-such-builtin": ("", "NewerError", "", "", "args ghost", _unread("NewerError")),
    "no-class": ("", "len", "", "", "args ghost", _unread("len")),
    "assigned": ("Exception = make()", "Exception", "", "", "args ghost", _unread("Exception")),
    "imported": ("from errors import Exception", "Exception", "", "", "args ghost", _unread("Exception", "errors")),
}
# What a method sets on `self` (the files, {member of App: the first line that sets it, or its declaration, or None}).
_SETS = "    def __init__(self, status):\n        self.status = status\n"
ON_SELF = {
    "own": ({"app.py": "class App(Exception):\n" + _SETS + "        self.first, self.second = 1, 2\n        self.bare: int\n"
             "        other.elsewhere = self.read\n        self.part.inner = 'told'\n"
             "    if FAST:\n        async def run(self):\n            self.late = self.status = 1\n"
             "    class Meta:\n        def __init__(self):\n            self.nested = 1\n\n\n"
             "def patch(self):\n    self.loose = 1\n"},
            {"status": "app.py:3", "first": "app.py:4", "second": "app.py:4", "bare": "app.py:5", "late": "app.py:10"}
            | dict.fromkeys(("elsewhere", "read", "part", "inner", "told", "nested", "loose", "ghost"))),
    "a-base-of-the-file": ({"app.py": "class App(Base):\n    pass\n\n\nclass Base:\n" + _SETS}, {"status": "app.py:7", "ghost": None}),
    "a-base-of-another-file": (_py_app("from .base import Base", base="class Base:\n" + _SETS),
                               {"status": "pkg/base.py:3", "ghost": None}),
    "beside-a-base-not-read": ({"app.py": "from requests import Session\n\n\nclass App(Session):\n" + _SETS},
                               {"status": "app.py:6"}),
    "typescript": ({"src/app.ts": "export class App {\n  constructor() {\n    this.status = 1;\n  }\n}\n"}, {"status": None}),
}
# What a TS/JS base declares beside something else on the line (the text of src/base.ts, {member of App: its line or None}).
SHARED_LINES = {
    "interface": ("export interface Base { id: string }\n", {"id": 1, "string": None, "ghost": None}),
    "class": ("export class Base { update() { this.ghost(); } stop() {} }\n", {"update": 1, "stop": 1, "ghost": None}),
    "enum": ("export enum Base { Red = 'ghost', Green }\n", {"Red": 1, "Green": 1, "ghost": None}),
    "two-on-a-line": ("export class Base {\n  a: string; b: Map<x, ghost, y>; c = [ghost, 1]\n  get<K, V>(): V {} last\n  z\n}\n",
                      {"a": 2, "b": 2, "c": 2, "get": 3, "last": 3, "z": 4, "ghost": None, "V": None}),
    "type-arguments": ("export interface Base {\n  a: Map<{ b: 1 }, ghost, V>; c: Map<() => void, ghost, V>, d: 1 }\n",
                       {"a": 2, "c": 2, "d": 2, "b": None, "ghost": None}),
    "an-initializer-with-an-angle": ("export class Base {\n  a = 1 > 2; b: Map<x, ghost, y>; c = 1 < 2; d: 1\n}\n",
                                     {"a": 2, "b": 2, "c": 2, "d": 2, "ghost": None}),
    "an-angle-before-the-last-brace": ("export class Base { a = 1 < 2 }\n", {"a": 1, "ghost": None}),
    "flags": ("export enum Base { Red = 1 << 0, Green = 1 << 1, Blue }\n", {"Red": 1, "Green": 1, "Blue": 1}),
    "two-on-one-line": ("export interface Base { id: string } export interface Own { ghost: 1 }\n", {"id": 1, "ghost": None}),
    "commas": ("export interface Base {\n  a: string, 'b': number,\n  f: (x: ghost) => void, 'c-d': 1, e?: 2 }\n",
               {"a": 2, "b": 2, "f": 3, "e": 3, "x": None, "ghost": None}),
    "a-member-beside-the-brace": ("export interface Base { a: string;\n  b: number; c(ghost: x): void }\n",
                                  {"a": 1, "b": 2, "c": 2, "ghost": None, "x": None}),
    "type-parameters": ("export class Base<T extends { ghost: 1 }> extends Own<{ no: 1 }> { id = 1 }\nclass Own<T> { up() {} }\n",
                        {"id": 1, "up": 2, "ghost": None, "no": None}),
    "a-lone-brace-in-a-regular-expression": (
        "export class Base {\n  static V = /\\$\\{([^}]+)\\}/g;\n  constructor(public name: string, readonly id = 1) {}\n"
        "  esc(s) { return s.replace(/}/g, ''); }\n  run() {} stop() {}\n}\nexport class Own { ghost() {} }\n",
        {"V": 2, "name": 3, "id": 3, "esc": 4, "run": 5, "stop": 5, "ghost": None}),
    "constructor-beside-others": ("export class Base { constructor(public id: string) { ghost(); } meth() {} }\n",
                                  {"constructor": 1, "id": 1, "meth": 1, "ghost": None}),
    "a-text-over-lines": ("export class Base {\n  a = `\n  {{ ghost; }} stop }\n  `; b = 1\n  c = 2; d = '; ghost;'\n}\n",
                          {"a": 2, "c": 5, "d": 5, "ghost": None, "stop": None}),
    "constructor": ("export class Base {\n  constructor(@Log public name: string, private readonly id = 1, public bare, plain: ghost) {}\n"
                    "  run() {} go() {}\n}\n",
                    {"name": 2, "id": 2, "bare": 2, "run": 3, "go": 3, "readonly": None, "plain": None, "ghost": None}),
    "constructor-over-lines": (
        "export class Base {\n  private constructor(\n    @Inject(TOKEN) private readonly id: Map<K, V>,\n    @Optional()\n"
        "    public name?: string, plain = { public: 1, ghost },\n    readonly data: {\n      ghost: 1;\n    },\n  ) { this.late = 1; }\n"
        "  other(public_: X, ghost: Y) {} more: {\n  }\n}\n",
        {"id": 3, "name": 5, "data": 6, "other": 10, "more": 10, "plain": None, "ghost": None, "TOKEN": None, "late": None, "V": None}),
    "made-by-a-call": ("export class Base extends mixin(ghost, 1) { a = 1 }\n", {"a": 1, "ghost": _unread(None)}),
    # what a type or a variable holds is not read there: neither found nor gone
    "a-type": ("export type Base = { a: 1, b: 2 };\n", {"a": _unread("Base"), "ghost": _unread("Base")}),
    "a-constant": ("export const Base = { a: 1, b: 2 };\n", {"a": _unread("Base"), "ghost": _unread("Base")}),
}
INHERITED = {
    "py-absolute": (_py_app("from pkg.base import Base"), _PY_AT, None),
    "py-relative": (_py_app("from .base import Base"), _PY_AT, None),
    "py-as": (_py_app("from .base import Base as Root", "Root"), _PY_AT, None),
    "py-module": (_py_app("from . import base", "base.Base"), _PY_AT, None),
    "py-dotted-module": (_py_app("import pkg.base", "pkg.base.Base"), _PY_AT, None),
    "py-two-files": (_py_app("from .mid import Mid", "Mid", mid="from .base import Base\n\n\nclass Mid(Base):\n    pass\n"),
                     _PY_AT, None),
    "py-package": (_py_app("from pkg import Base", __init__="from .base import Base\n"), _PY_AT, None),
    "py-package-star": (_py_app("from pkg import Base", __init__="from .base import *\n"), _PY_AT, None),
    "py-same-file": (_py_app("from .base import Base\n\n\nclass Mid(Base):\n    pass", "Mid"), _PY_AT, None),
    "py-marker-bases": (_py_app("from typing import Generic, TypeVar\nfrom .base import Base\nT = TypeVar('T')",
                                "Base, Generic[T]"), _PY_AT, None),
    "py-parent-package": ({**_py_app(""), "pkg/sub/__init__.py": "", "pkg/app.py": "",
                           "pkg/sub/app.py": "from ..base import Base\n\n\nclass App(Base):\n    pass\n"}, _PY_AT, None),
    "py-one-unread": (_py_app("from requests import Session\nfrom .base import Base", "Session, Base"), _PY_AT,
                      _unread("Session", "requests")),
    "py-rebound": (_py_app("try:\n    from .base import Base\nexcept ImportError:\n    Base = make()"), _PY_AT, _unread("Base")),
    "py-package-unread": (_py_app("from requests import Session", "Session"),
                          *[_unread("Session", "requests")] * 2),
    "py-package-unread-as": (_py_app("from requests import Session as Http", "Http"), *[_unread("Session", "requests")] * 2),
    "py-not-in-the-package": (_py_app("from . import Gone", "Gone"), *[_unread("Gone", ".")] * 2),
    "py-builtin": (_py_app("", "dict"), _PYTHON, None),
    "py-builtin-a-star-may-hide": (_py_app("from .mid import Mid", "Mid", mid="from .gone import *\n\n\nclass Mid(dict): ...\n"),
                                   *[_unread("dict")] * 2),
    "py-call": (_py_app("from .base import make", "make()"), _unread(None), _unread(None)),
    "py-no-file": (_py_app("from .gone import Base"), _unread("Base", ".gone"), _unread("Base", ".gone")),
    "py-not-in-the-module": (_py_app("from .other import Base", other="x = 1\n"), *[_unread("Base", ".other")] * 2),
    "py-a-value": (_py_app("from .other import Base", other="Base = make()\n"), *[_unread("Base")] * 2),
    "py-two-unread": (_py_app("from requests import Session\nfrom pydantic import BaseModel\nfrom .mid import Mid",
                              "Session, BaseModel, Mid", mid="from requests import Session\n\n\nclass Mid(Session): ...\n"),
                      *[_unread("Session", "requests") + _unread("BaseModel", "pydantic")] * 2),
    "py-package-star-unread": (_py_app("from pkg import Base", __init__="from ._core import *\n"), *[_unread("Base", "pkg")] * 2),
    "py-beside-a-star-unread": (_py_app("from ._core import Base", __init__="from ._core import *\n"),
                                *[_unread("Base", "._core")] * 2),
    "py-named-as-its-unread-module": (_py_app("from pkg import Base", __init__="from .Base import Base\n"),
                                      *[_unread("Base", ".Base")] * 2),
    "py-named-as-its-module": (_py_app("from pkg import Base", __init__="from .Base import Base\n", Base=_PY_BASE),
                               "pkg/Base.py:2", None),
    "py-named-as-its-module-by-a-star": (_py_app("from . import Base", __init__="from .Base import *\n", Base=_PY_BASE),
                                         "pkg/Base.py:2", None),
    "py-module-of-a-package-with-a-star": (_py_app("from . import base", "base.Base", __init__="from .own import *\n", own=(
        "from . import base\n\n\nclass Own(base.Base): ...\n")), _PY_AT, None),
    "py-module-in-a-circle-of-stars": (_py_app("from .own import Own", "Own", __init__="from .own import *\n", own=(
        "from . import base\n\n\nclass Own(base.Base): ...\n")), _PY_AT, None),
    # the module of an import is asked first, and what it has is the answer
    "py-module-named-as-a-function": (_py_app("from pkg.base import Base", __init__="def base(): ...\n", base=_PY_BASE), _PY_AT, None),
    "py-function-over-its-module": (_py_app("from pkg import Base", __init__="def Base(): ...\n", Base="def update(): ...\n"),
                                    *[_unread("Base")] * 2),
    "py-builtin-bound-in-a-block": (_py_app("import sys\nif sys.platform == 'x':\n    Warning = make()", "Warning"),
                                    *[_unread("Warning")] * 2),
    "py-class-over-its-module": (_py_app("from pkg import Base", __init__="class Base: ...\n", Base="def update(): ...\n"),
                                 None, None),
    "py-named-as-its-base": (_py_app("") | {"pkg/base.py": _PY_BASE.replace("Base", "App"),
                                            "pkg/app.py": "from .base import App\n\n\nclass App(App): ...\n"}, _PY_AT, None),
    "py-named-as-its-base-beside-a-circle": (_py_app("") | {
        "pkg/base.py": _PY_BASE.replace("Base", "App"), "pkg/loop.py": "from .app import Loop\n",
        "pkg/app.py": "from .base import App\nfrom .loop import Loop\n\n\nclass App(App, Loop): ...\n"}, _PY_AT, _unread("Loop")),
    "py-named-as-its-base-a-value": (_py_app("") | {"pkg/base.py": "App = make()\n",
                                                    "pkg/app.py": "from .base import App\n\n\nclass App(App): ...\n"},
                                     *[_unread("App")] * 2),
    "py-declared-beside-a-star": (_py_app("from .mid import Base", mid="from ._core import *\n\n\ndef Base(): ...\n"),
                                  *[_unread("Base")] * 2),
    "py-unparsed": (_py_app("from .base import Base", base="class Base(:\n    def update(self): ...\n"),
                    *[_unread(None, "pkg/base.py")] * 2),
    "py-relative-is-not-pythons-own": ({"app.py": "from .builtins import dict\n\n\nclass App(dict):\n    pass\n"},
                                       *[_unread("dict", ".builtins")] * 2),
    "py-circle": (_py_app("from .ring import Base", ring="from .app import Base\n"), *[_unread("Base")] * 2),
    "py-named-as-its-import": ({"app.py": "from app import Base\n\n\nclass App(Base):\n    pass\n"},
                               *[_unread("Base", "app")] * 2),
    # a file that imports its own class has answered for it
    "py-imports-its-own": (_py_app("from .base import Base", base=(
        _PY_BASE + "\n\nif __name__ == '__main__':\n    from .base import Base as Base\n")), _PY_AT, None),
    "py-imports-its-own-from-the-package": (_py_app("from .base import Base", base=(
        _PY_BASE + "\n\nif __name__ == '__main__':\n    from pkg.base import Base\n")), _PY_AT, None),
    "py-imports-its-own-as": (_py_app("from .base import Own", "Own", base=(
        _PY_BASE + "\n\nfrom .base import Base as Old\n\n\nclass Own(Old): ...\n")), _PY_AT, None),
    "py-package-imports-its-own": (_py_app("from pkg import Base", __init__=_PY_BASE + "\n\nfrom . import Base\n"),
                                   "pkg/__init__.py:2", None),
    "ts-imports-its-own-as": (_ts_app("import { Own } from './base';", "extends Own", base=(
        _TS_BASE + "import { Base as Old } from './base';\nexport class Own extends Old {\n}\n")), _TS_AT, None),
    "ts-imports-itself": (_ts_app("import { Own } from './base';", "extends Own", base=(
        _TS_BASE + "import * as self from './base';\nexport class Own extends self.Base {\n}\n")), _TS_AT, None),
    "py-stars-in-order": (_py_app("from pkg import Base", __init__="".join(f"from .m{i} import *\n" for i in range(8)), **{
        f"m{i}": f"from x{i} import P\n\n\nclass Base(P): ...\n" for i in range(8)}),
                          *[sum((_unread("P", f"x{i}") for i in range(8)), [])] * 2),
    "ts-default-as": (_ts_app("import Base from './base';", base=(
        "class Foo {\n  update() {}\n}\nexport default Foo as any;\n")), "src/base.ts:2", None),
    "ts-default-satisfies": (_ts_app("import Base from './base';", base=(
        "class Foo {\n  update() {}\n}\nexport default Foo satisfies Maker<Foo>;\n")), "src/base.ts:2", None),
    "ts-default-call-named-as": (_ts_app("import Base from './base';", base=(
        "class Canv {\n  update() {}\n}\nexport default Canvas({});\n")), *[_unread("Base")] * 2),
    "ts-default-no-name-beside-others": (_ts_app("import Base from './base';", base=(
        "export class Helper { // the default helper\n  ghost() {}\n}\nexport class extendsOpts { default: string; ghost: string }\n"
        "export default class {\n  update() {}\n}\n")), "src/base.ts:6", None),
    "py-no-base": (_py_app("from .base import Base", "object"), None, None),
    "py-other-class": (_py_app("from .base import Other", "Other", base=_PY_BASE + "\n\nclass Other:\n    pass\n"), None, None),
    "py-from-the-package": (_py_app("from . import Base", __init__=_PY_BASE), "pkg/__init__.py:2", None),
    "py-stub": (_py_app("from .base import Base", base="from _fast import Base\n") | {"pkg/base.pyi": _PY_BASE},
                "pkg/base.pyi:2", _unread("Base", "_fast")),
    "py-class-before-a-star": (_py_app("from .own import Base", own="from .base import *\n\n\nclass Base:\n    pass\n"),
                               None, None),
    "py-marker-of-a-file": (_py_app("from .compat import Generic", "Generic[int]", compat="from typing import Generic\n"),
                            None, None),
    "py-a-file-named-typing": (_py_app("from .typing import Generic", "Generic", typing=_PY_BASE.replace("Base", "Generic")),
                               "pkg/typing.py:2", None),
    "ts-named": (_ts_app("import { Base } from './base';"), _TS_AT, None),
    "ts-js-path": (_ts_app("import { Base } from './base.js';"), _TS_AT, None),
    "ts-type-as": (_ts_app("import type { Base as Root } from './base';", "extends Root<string>"), _TS_AT, None),
    "ts-namespace": (_ts_app("import * as base from './base';", "extends base.Base"), _TS_AT, None),
    "ts-default-class": (_ts_app("import Base from './base';", base="export default class Base {\n  update() {}\n}\n"),
                         _TS_AT, None),
    "ts-default-name": (_ts_app("import Root from './base';", "extends Root",
                                base="class Base {\n  update() {}\n}\nexport default Base;\n"), _TS_AT, None),
    "ts-list": (_ts_app("import { Root } from './base';", "extends Root",
                        base="class Base {\n  update() {}\n}\nexport { Base as Root };\n"), _TS_AT, None),
    "ts-barrel": (_ts_app("import { Root } from './index';", "extends Root", index="export { Base as Root } from './base';\n"),
                  _TS_AT, None),
    "ts-barrel-star": (_ts_app("import { Base } from '.';", index="export * from './base';\n"), _TS_AT, None),
    "ts-two-files": (_ts_app("import { Mid } from './mid';", "extends Mid",
                             mid="import { Base } from './base';\nexport class Mid extends Base {\n}\n"), _TS_AT, None),
    "ts-interface": (_ts_app("import { Base } from './base';", kind="interface",
                             base="export interface Base {\n  update(): void;\n}\n"), _TS_AT, None),
    "ts-package-unread": (_ts_app("import { EventEmitter } from 'events';", "extends EventEmitter"),
                          *[_unread("EventEmitter", "events")] * 2),
    "ts-default-unread": (_ts_app("import Widget from 'acme';", "extends Widget"), *[_unread("Widget", "acme")] * 2),
    "ts-named-as-a-python-builtin": (_ts_app("", "extends Exception"), *[_unread("Exception")] * 2),
    "ts-builtin": (_ts_app("", "extends Error"), _unread("Error"), _unread("Error")),
    "ts-call": (_ts_app("import { mixin } from './base';", "extends mixin(Object)"), _unread(None), _unread(None)),
    "ts-no-file": (_ts_app("import { Base } from './gone';"), _unread("Base", "./gone"), _unread("Base", "./gone")),
    "ts-require": (_ts_app("import Base = require('base');"), _unread("Base"), _unread("Base")),
    "ts-barrel-lacks-it": (_ts_app("import { Base } from './index';", index="export * from 'base';\n"),
                           *[_unread("Base", "./index")] * 2),
    "ts-unclosed": (_ts_app("import { Base } from './base';", base="export class Base {\n  update() {}\n"),
                    *[_unread(None, "src/base.ts")] * 2),
    "ts-no-base": (_ts_app("import { Base } from './base';", ""), None, None),
    "ts-other-class": (_ts_app("import { Other } from './base';", "extends Other",
                               base=_TS_BASE + "export class Other {\n}\n"), None, None),
    "ts-two-stars": (_ts_app("import { Base } from '.';", other="export const x = 1;\n",
                             index="export * from './other';\nexport * from './base';\n"), _TS_AT, None),
    "ts-default-beside-a-star": (_ts_app("import { Base } from '.';", other="export class Other {}\n", index=(
        "import { Other } from './other';\nexport default Other;\nexport * from './base';\n")), _TS_AT, None),
    "ts-star-circle": (_ts_app("import { Base } from '.';", index="export * from './ring';\nexport * from './base';\n",
                               ring="import type { Base } from '.';\nexport type Ring = Base;\n"), _TS_AT, None),
    "ts-list-of-nothing": (_ts_app("import { Base } from './base';", base="export { Root as Base };\n"),
                           _unread("Root"), _unread("Root")),
    "ts-extends-a-type": (_ts_app("import type { Base } from './base';", kind="interface",
                                  base="export type Base = {\n  update(): void;\n};\n"), _TS_AT, None),
    "ts-made-by-a-call": (_ts_app("import { Base } from './base';", base="export const Base = mixin(Object);\n"),
                          *[_unread("Base")] * 2),
    "ts-default-with-no-name": (_ts_app("import Base from './base';", base="export default class {\n  update() {}\n}\n"),
                                _TS_AT, None),
    "ts-default-with-no-name-generic": (_ts_app("import Base from './base';", base="export default class<T> {\n  update() {}\n}\n"),
                                        "src/base.ts:2", None),
    "ts-default-with-no-name-over-lines": (_ts_app("import Base from './base';", base="export default class\n{\n  update() {}\n}\n"),
                                           "src/base.ts:3", None),
    "ts-default-with-no-name-implements": (_ts_app("import Base from './base';", base=(
        "export default class implements Shape {\n  update() {}\n}\n")), "src/base.ts:2", None),
    "ts-default-with-no-name-extends": (_ts_app("import Root from './mid';", "extends Root", mid=(
        "import { Base } from './base';\nexport default abstract class extends Base {\n}\n")), _TS_AT, None),
    "ts-default-with-no-name-unread": (_ts_app("import Base from './base';", base=(
        "import { Controller } from 'stimulus';\nexport default class extends Controller {\n}\n")),
                                       *[_unread("Controller", "stimulus")] * 2),
    "ts-default-interface": (_ts_app("import Base from './base';", kind="interface", base=(
        "export default interface Base {\n  update(): void;\n}\n")), _TS_AT, None),
    "ts-default-made-by-a-call": (_ts_app("import Base from './base';", base=(
        "import { make } from 'acme';\nexport default make(class {\n  update() {}\n});\n")), *[_unread("Base")] * 2),
    "ts-default-a-name": (_ts_app("import Root from './base';", "extends Root", base=_TS_BASE.replace(
        "export ", "") + "export default Base ;  // the root\n"), _TS_AT, None),
    "ts-default-a-value": (_ts_app("import Base from './base';", base="export default new Base();\nexport * from 'acme';\n"),
                           *[_unread("Base")] * 2),
    "ts-no-default": (_ts_app("import Base from './base';", base="export * from './other';\n", other=(
        "export default class Base {\n  update() {}\n}\n")), *[_unread("Base", "./base")] * 2),
    # a `type` is no class: its member is judged as before
    "ts-type-owner": (_ts_app("import { Base } from './base';") | {
        "src/app.ts": "import { Base } from './base';\n\nexport type App = Base & { x: 1 };\n"}, None, None),
}


def _package(manifest: str = "{}", folder: str = "packages/acme", **files: str) -> dict[str, str]:
    """A TS/JS package named acme (its package.json with `manifest`'s other keys) with the modules `files` give."""
    body = json.dumps({"name": "acme"} | json.loads(manifest))
    return {f"{folder}/package.json": body, **{f"{folder}/{name.replace('__', '/')}.ts": x for name, x in files.items()}}


_VENV = ".venv/lib/python3.12/site-packages/acme"
_PY_ACME = "from acme.base import Base"
_TS_ACME = "import { Base } from 'acme';"
_TS_DEEP = "import { Base } from 'acme/base';"
_EXPORTS = '{"exports": {".": "./dist/index.js", "./base": {"types": "./dist/base.d.ts", "default": "./dist/base.js"}}}'
# where a base's package is in the source tree -> the files of the case, what the lookup says of App.update
PACKAGES = {
    "py-of-the-repository": (_py_app(_PY_ACME) | {"lib/acme/__init__.py": "", "lib/acme/base.py": _PY_BASE}, "lib/acme/base.py:2"),
    "py-beside-a-folder-with-no-init": (_py_app("") | {
        "lib/acme/__init__.py": "", "lib/acme/base.py": _PY_BASE,
        "pkg/app.py": "", "lib/acme/extra/app.py": f"{_PY_ACME}\n\n\nclass App(Base):\n    x = 1\n"}, "lib/acme/base.py:2"),
    "py-installed": (_py_app(_PY_ACME) | {f"{_VENV}/base.py": _PY_BASE}, f"{_VENV}/base.py:2"),
    "py-installed-on-windows": (_py_app(_PY_ACME) | {"pkg/venv/Lib/site-packages/acme/base.py": _PY_BASE},
                                "pkg/venv/Lib/site-packages/acme/base.py:2"),
    "py-the-repository-s-own-first": (_py_app(_PY_ACME) | {
        "lib/acme/__init__.py": "", "lib/acme/base.py": _PY_BASE, f"{_VENV}/base.py": "\n" + _PY_BASE}, "lib/acme/base.py:2"),
    "py-two-of-one-name": (_py_app(_PY_ACME) | {
        "a/acme/__init__.py": "", "a/acme/base.py": _PY_BASE, "b/acme/__init__.py": "", "b/acme/base.py": _PY_BASE},
                           _unread("Base", "acme.base")),
    "py-inside-another-package": (_py_app(_PY_ACME) | {
        "lib/top/__init__.py": "", "lib/top/acme/__init__.py": "", "lib/top/acme/base.py": _PY_BASE},
                                  _unread("Base", "acme.base")),
    "py-below-a-package-s-plain-folder": (_py_app(_PY_ACME) | {
        "lib/top/__init__.py": "", "lib/top/plain/acme/__init__.py": "", "lib/top/plain/acme/base.py": _PY_BASE},
                                          _unread("Base", "acme.base")),
    "py-in-a-hidden-folder": (_py_app(_PY_ACME) | {".old/acme/__init__.py": "", ".old/acme/base.py": _PY_BASE},
                              _unread("Base", "acme.base")),
    "py-named-as-the-standard-library": (_py_app("from enum import Base") | {"lib/enum/__init__.py": _PY_BASE},
                                         _unread("Base", "enum")),
    "py-the-nearest-module-first": (_py_app("from tools.base import Base") | {
        "tools/base.py": _PY_BASE, "other/tools/__init__.py": "", "other/tools/base.py": "\n" + _PY_BASE}, "tools/base.py:2"),
    "py-a-relative-import-is-no-package": (_py_app("from .gone import Base") | {
        ".venv/lib/python3.12/site-packages/gone.py": _PY_BASE}, _unread("Base", ".gone")),
    "ts-a-relative-import-is-no-package": (_ts_app("import { Base } from './gone';") | _package(
        folder="node_modules", gone=_TS_BASE), _unread("Base", "./gone")),
    "ts-of-the-repository": (_ts_app(_TS_ACME) | _package(src__index=_TS_BASE), "packages/acme/src/index.ts:2"),
    "ts-scoped": (_ts_app("import { Base } from '@acme/ui';") | _package('{"name": "@acme/ui"}', index=_TS_BASE),
                  "packages/acme/index.ts:2"),
    "ts-main-field": (_ts_app(_TS_ACME) | _package('{"main": "./dist/main.js"}', src__main=_TS_BASE),
                      "packages/acme/src/main.ts:2"),
    "ts-exports-map": (_ts_app(_TS_DEEP) | _package(_EXPORTS, src__base=_TS_BASE, src__index="export {};\n"),
                       "packages/acme/src/base.ts:2"),
    "ts-not-in-the-exports-map": (_ts_app("import { Base } from 'acme/src/base';") | _package(
        _EXPORTS, src__base=_TS_BASE), _unread("Base", "acme/src/base")),
    "ts-a-path-with-no-exports-map": (_ts_app("import { Base } from 'acme/src/base';") | _package(src__base=_TS_BASE),
                                      "packages/acme/src/base.ts:2"),
    "ts-two-of-one-name": (_ts_app(_TS_ACME) | _package(index=_TS_BASE) | _package(folder="old/acme", index=_TS_BASE),
                           _unread("Base", "acme")),
    "ts-a-broken-manifest": (_ts_app(_TS_ACME) | {"a/package.json": "{", "b/package.json": "[]", "c/package.json": '{"name": ["acme"]}'}
                             | _package(index=_TS_BASE), "packages/acme/index.ts:2"),
    "ts-installed": (_ts_app(_TS_ACME) | _package('{"types": "index.d.ts"}', "node_modules/acme", **{"index.d": _TS_BASE}),
                     "node_modules/acme/index.d.ts:2"),
    "ts-installed-with-no-manifest": (_ts_app("import { Base } from 'acme/base';") | {
        "node_modules/acme/base.ts": _TS_BASE}, _unread("Base", "acme/base")),
    "ts-installed-beside-the-file": (_ts_app(_TS_ACME) | _package("{}", "src/node_modules/acme", index=_TS_BASE),
                                     "src/node_modules/acme/index.ts:2"),
    "ts-installed-types": (_ts_app("import { Base } from '@acme/ui';") | _package(
        '{"name": "@types/acme__ui", "types": "index.d.ts"}', "node_modules/@types/acme__ui", **{"index.d": _TS_BASE}),
                           "node_modules/@types/acme__ui/index.d.ts:2"),
    "ts-the-repository-s-own-first": (_ts_app(_TS_ACME) | _package(index=_TS_BASE) | _package(
        "{}", "node_modules/acme", index="\n" + _TS_BASE), "packages/acme/index.ts:2"),
    "ts-a-path-alias": (_ts_app("import { Base } from '@/base';"), _unread("Base", "@/base")),
    # a stand-in a test folder holds is no package of the repository
    "py-a-fake-for-tests": (_py_app(_PY_ACME) | {"tests/fakes/acme/__init__.py": "", "tests/fakes/acme/base.py": "class Base: ...\n",
                                                 f"{_VENV}/base.py": _PY_BASE}, f"{_VENV}/base.py:2"),
    "ts-a-fake-for-tests": (_ts_app(_TS_ACME) | _package(folder="test/fixtures/acme", index="export class Base {}\n") | _package(
        "{}", "node_modules/acme", index=_TS_BASE), "node_modules/acme/index.ts:2"),
}


class TestAnInheritedMember:
    """A member a class inherits from another file has no line in the file the skill cites: classify-stale called it
    fabricated, a gap that says to remove it, and verify listed it on every run."""

    @staticmethod
    def _app(tmp_path: Path, files: dict[str, str]) -> tuple[Path, str, int]:
        """The source tree, and the file and line of `App`."""
        # Windows and macOS keep one file for two names that differ only in case
        assert len({rel.lower() for rel in files}) == len(files), sorted(files)
        for rel, text in files.items():
            _write_text(tmp_path / "src", rel, text)
        rel, text = next((r, t) for r, t in files.items() if re.search(r"\bapp\.\w+$", r) and " App" in t)
        return tmp_path / "src", rel, next(i for i, x in enumerate(text.split("\n"), 1) if re.search(r"(class|face|type) App", x))

    @staticmethod
    def _entries(rel: str, line: int, *names: str) -> dict:
        return {"entries": [{"export_name": n, "export_type": "method", "source_file": rel, "source_line": line}
                            for n in names]}

    @staticmethod
    def _classified(prov: dict, src: Path) -> dict[str, object]:
        """Each name's answer in INHERITED's words, its item's keys held against each other."""
        found: dict[str, object] = {}
        for item in mod.classify_stale([e["export_name"] for e in prov["entries"]], prov, src):
            key = (item["fabricated"], item["reason"], item["defined_at"] is not None, "unread_classes" in item)
            if key == (False, "unchecked", True, False):
                found[item["name"]] = f"self at {item['defined_at']}"
                continue
            assert key in ((True, "not-defined", False, False), (False, "unchecked", False, True),
                           (False, "defined", True, False), (False, "defined", False, False)), item
            assert item["declared_in"] is None and "renames" not in item, item
            assert item.get("python_class", False) is (key == (False, "defined", False, False)), item
            found[item["name"]] = item["defined_at"] or item.get("unread_classes") or (
                None if item["fabricated"] else _PYTHON)
        return found

    @pytest.mark.parametrize("case", INHERITED)
    def test_classify_stale_follows_the_bases(self, tmp_path: Path, case: str) -> None:
        files, update, ghost = INHERITED[case]
        src, rel, line = self._app(tmp_path, files)
        assert self._classified(self._entries(rel, line, "App.update", "App.ghost"), src) == {
            "App.update": update, "App.ghost": ghost}

    @pytest.mark.parametrize("case", INHERITED)
    def test_verify_accepts_the_class_line_by_the_same_rule(self, tmp_path: Path, case: str) -> None:
        files, *answers = INHERITED[case]
        src, rel, line = self._app(tmp_path, files)
        names = ["App.update", "App.ghost"]
        result = mod.verify({"exports": names}, self._entries(rel, line, *names), src)
        assert [s["export_name"] for s in result["stale"]] == [n for n, a in sorted(zip(names, answers)) if a is None]
        assert all(s["reason"] == "line-not-definition" and s["definition_lines"] == [] for s in result["stale"])
        assert result["summary"]["line_check_skipped"] == sum(isinstance(a, list) for a in answers)
        assert result["summary"]["citations_checked"] == 2
        # a line that is not the class's own is listed as before
        result = mod.verify({"exports": names}, self._entries(rel, line - 1, *names), src)
        assert [s["export_name"] for s in result["stale"]] == sorted(names)
        assert result["summary"]["line_check_skipped"] == 0

    @pytest.mark.parametrize("case", SHARED_LINES)
    def test_a_member_that_shares_its_line_is_read(self, tmp_path: Path, case: str) -> None:
        base, members = SHARED_LINES[case]
        src, rel, line = self._app(tmp_path, _ts_app("import { Base } from './base';", base=base))
        assert self._classified(self._entries(rel, line, *(f"App.{name}" for name in members)), src) == {
            f"App.{name}": f"src/base.ts:{at}" if isinstance(at, int) else at for name, at in members.items()}

    def test_a_member_of_the_cited_class_that_shares_its_line_belongs_there(self, tmp_path: Path) -> None:
        src, rel, _ = self._app(tmp_path, {"src/app.ts": "export class App {\n  constructor(public name: string) {}\n  a = 1; b = 2\n}\n"})
        entries = [("App.name", 2), ("App.b", 3), ("App.a", 3), ("App.name", 3), ("App.b", 1), ("App.ghost", 2)]
        prov = {"entries": [e for name, line in entries for e in self._entries(rel, line, name)["entries"]]}
        assert self._classified({"entries": prov["entries"][:2] + prov["entries"][-1:]}, src) == {
            "App.name": "src/app.ts:2", "App.b": "src/app.ts:3", "App.ghost": None}
        # the lines `definition-lines` and the audit's baseline gaps read stay as they are
        assert [mod._dotted_line(rel, name, src, mod._SourceCache())[0] for name in ("App.a", "App.b", "App.name")] == [3, None, None]
        result = mod.verify({"exports": []}, prov, src)
        assert {(s["export_name"], s["source_line"]) for s in result["stale"]} == {("App.name", 3), ("App.b", 1), ("App.ghost", 2)}
        assert result["summary"]["line_check_skipped"] == 0

    def test_an_enum_of_the_cited_file_is_read(self, tmp_path: Path) -> None:
        src, rel, _ = self._app(tmp_path, {"src/app.ts": (
            "export enum Color {\n  Red = 'red',\n  Blue = 'blue',\n}\nexport const enum Flag { On, Off = 2 }\nexport class App {}\n")})
        names = ("Color.Red", "Color.Blue", "Flag.Off", "Color.ghost", "Flag.ghost")
        assert self._classified(self._entries(rel, 1, *names), src) == dict(zip(names, (
            "src/app.ts:2", "src/app.ts:3", "src/app.ts:5", None, None)))
        prov = {"entries": [e for name, at in (("Color.Red", 2), ("Flag.Off", 5), ("Color.ghost", 1))
                            for e in self._entries(rel, at, name)["entries"]]}
        assert [s["export_name"] for s in mod.verify({"exports": []}, prov, src)["stale"]] == ["Color.ghost"]

    def test_a_name_a_file_that_is_read_has_for_something_else_is_no_class(self, tmp_path: Path) -> None:
        # what the file declares under the name shows it is no class, a name the file lacks shows nothing
        src, _, _ = self._app(tmp_path, _py_app(
            "from .base import Client, Gone, VALUE, make\ntry:\n    from .base import opt\nexcept ImportError:\n    opt = None",
            base="def make(): ...\n\n\ndef opt(): ...\n\n\nclass Client: ...\n\n\nVALUE = 3\n") | _ts_app(
            "import made, { Gone, Props, VALUE, client, make } from './index';", "", index=(
                "export * from './other';\nexport * from './base';\nexport { default } from './base';\n"), other="export {};\n", base=(
                "export function make() {}\nexport const VALUE = 3;\nexport const client = create();\n"
                "export type Props = Other & { x: 1 };\nexport default create({});\n")))
        gone = dict.fromkeys(("make.ghost", "VALUE.ghost"))
        assert self._classified(self._entries("pkg/app.py", 1, *gone, "opt.ghost", "Client.sessions.ghost", "Gone.ghost"), src) == {
            **gone, "opt.ghost": None, "Client.sessions.ghost": None, "Gone.ghost": _unread("Gone", ".base")}
        assert self._classified(self._entries("src/app.ts", 1, *gone, "client.ghost", "Props.ghost", "made.ghost", "Gone.ghost"), src) == {
            **gone, "client.ghost": None, "Props.ghost": None, "made.ghost": None, "Gone.ghost": _unread("Gone", "./index")}

    @pytest.mark.parametrize("value", [
        "function assertNever(x) {\n}", "function asyncHandler(fn) {\n}", "function satisfies (v) {\n}", "function\n  assertNever(x) {}",
        "new assets.Loader()", "new as.Loader()", "await asyncInit()", "await as()", "async assets => 1", "async as => 1",
        "typeof assets", "typeof as", "void as", "delete assets.Loader", "assets.Loader", "asserts(1)"])
    def test_a_default_that_names_no_class_leaves_an_invented_member_gone(self, tmp_path: Path, value: str) -> None:
        src, _, _ = self._app(tmp_path, {"src/app.ts": "import made from './base';\nexport { made };\nexport class App {}\n",
                                         "src/base.ts": f"export default {value}\n"})
        assert self._classified(self._entries("src/app.ts", 2, "made.ghost"), src) == {"made.ghost": None}

    @pytest.mark.parametrize("name, value", [
        ("Foo", "Foo;"), ("Foo", "Foo"), ("Foo", "Foo as any;"), ("Foo", "Foo satisfies Bar"), ("Foo", "Foo as\n  Bar;"),
        ("functionName", "functionName as X"), ("newest", "newest as X"), ("async$", "async$ as X")])
    def test_a_default_that_names_a_class_leads_to_it(self, tmp_path: Path, name: str, value: str) -> None:
        src, _, _ = self._app(tmp_path, {"src/app.ts": "import made from './base';\nexport { made };\nexport class App {}\n",
                                         "src/base.ts": f"class {name} {{\n  update() {{}}\n}}\nexport default {value}\n"})
        assert self._classified(self._entries("src/app.ts", 2, "made.update", "made.ghost"), src) == {
            "made.update": "src/base.ts:2", "made.ghost": None}

    def test_a_file_name_counts_with_its_case_on_every_system(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        # Windows and macOS open base.py for Base.py, where `from pkg import Base` names the class
        src, rel, line = self._app(tmp_path, _py_app("from pkg import Base", __init__="from .base import *\n") | _ts_app(
            "import { Base } from './Base';"))
        (src / "src/app.ts").write_text((src / "src/app.ts").read_text() + (
            "import { Far } from './Lib/far';\nexport class Low extends Far {\n}\n"
            "import { Base as Pack } from 'acme/Base';\nexport class Own extends Pack {\n}\n"), encoding="utf-8")
        for name, text in _package("{}", "node_modules/acme", base=_TS_BASE).items():
            (src / name).parent.mkdir(parents=True, exist_ok=True)
            (src / name).write_text(text, encoding="utf-8")
        (src / "src/lib").mkdir()
        (src / "src/lib/far.ts").write_text(_TS_BASE.replace("Base", "Far"), encoding="utf-8")
        real = Path.is_file

        def found(path: Path) -> bool:
            at = src
            for name in path.relative_to(src).parts if path.is_relative_to(src) else ():
                same = [p for p in at.iterdir() if p.name.lower() == name.lower()] if at.is_dir() else []
                at = same[0] if same else at / name
            return real(at if path.is_relative_to(src) else path)

        monkeypatch.setattr(Path, "is_file", found)
        assert self._classified(self._entries(rel, line, "App.update", "App.ghost"), src) == {"App.update": _PY_AT, "App.ghost": None}
        assert self._classified(self._entries("src/app.ts", 3, "App.update", "Low.update", "Own.update"), src) == {
            "App.update": _unread("Base", "./Base"), "Low.update": _unread("Far", "./Lib/far"),
            "Own.update": _unread("Base", "acme/Base")}

    def test_a_chain_too_long_or_a_file_not_read_proves_nothing(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        links = {f"m{i}": f"from .m{i + 1} import *\n" for i in range(600)}
        src, rel, line = self._app(tmp_path, _py_app("from .m0 import Base", **links, m600=_PY_BASE))
        prov = self._entries(rel, line, "App.update")
        assert self._classified(prov, src) == {"App.update": _unread("App")}
        assert mod.verify({"exports": []}, prov, src)["summary"]["line_check_skipped"] == 1
        src, rel, line = self._app(tmp_path / "other", _py_app("from .base import Base"))
        read = mod._read_source
        monkeypatch.setattr(mod, "_read_source", lambda path: (_ for _ in ()).throw(PermissionError(13, "denied"))
                            if path.name == "base.py" else read(path))
        assert self._classified(prov, src) == {"App.update": _unread("App")}

    @pytest.mark.parametrize("case", ON_SELF)
    def test_an_attribute_a_method_sets_on_self_is_not_checked(self, tmp_path: Path, case: str) -> None:
        files, members = ON_SELF[case]
        src, rel, line = self._app(tmp_path, files)
        wanted = {f"App.{name}": at and f"self at {at}" for name, at in members.items()}
        prov = self._entries(rel, line, *wanted)
        assert self._classified(prov, src) == wanted
        result = mod.verify({"exports": list(wanted)}, prov, src)
        assert [s["export_name"] for s in result["stale"]] == sorted(name for name, at in wanted.items() if at is None)
        assert result["summary"]["line_check_skipped"] == sum(at is not None for at in wanted.values())

    def test_the_first_line_that_sets_it_on_self_is_a_right_line_too(self, tmp_path: Path) -> None:
        src, rel, _ = self._app(tmp_path, ON_SELF["own"][0])
        for line, listed in ((3, []), (10, ["App.status"]), (2, ["App.status"])):
            result = mod.verify({"exports": ["App.status"]}, self._entries(rel, line, "App.status"), src)
            assert [s["export_name"] for s in result["stale"]] == listed
            assert result["summary"]["line_check_skipped"] == (not listed)

    def test_a_declaration_comes_before_a_line_that_sets_it_on_self(self, tmp_path: Path) -> None:
        src, rel, line = self._app(tmp_path, _py_app("") | {
            "pkg/app.py": "from .base import Base\n\n\nclass App(Exception, Base):\n    def stop(self):\n"
                          "        self.update = self.args = None\n"})
        assert self._classified(self._entries(rel, line, "App.update", "App.args"), src) == {
            "App.update": _PY_AT, "App.args": _PYTHON}

    @pytest.mark.parametrize("case", PYTHON_BASES)
    def test_a_class_of_python_itself_is_read_from_the_interpreter(self, tmp_path: Path, case: str) -> None:
        imports, bases, has, lacks, unsure, unread = PYTHON_BASES[case]
        src, rel, line = self._app(tmp_path, _py_app(imports, bases))
        wanted = {f"App.{name}": answer for names, answer in ((has, _PYTHON), (lacks, None), (unsure, unread))
                  for name in names.split()}
        prov = self._entries(rel, line, *wanted)
        assert self._classified(prov, src) == wanted
        result = mod.verify({"exports": list(wanted)}, prov, src)
        assert [s["export_name"] for s in result["stale"]] == sorted(f"App.{name}" for name in lacks.split())
        assert result["summary"]["line_check_skipped"] == len(unsure.split())

    def test_a_member_only_another_version_or_system_has_is_not_gone(self) -> None:
        # int has none of these on any version, but for `is_integer`
        assert {name: mod._py_known("builtins.int", name) for name in mod._PY_ELSEWHERE} == {
            name: mod._MEMBER_PYTHON if hasattr(int, name) else mod._MEMBER_NO_FILE for name in mod._PY_ELSEWHERE}

    @pytest.mark.parametrize("case", PACKAGES)
    def test_a_base_in_a_package_the_source_tree_holds_is_read(self, tmp_path: Path, case: str) -> None:
        files, update = PACKAGES[case]
        src, rel, line = self._app(tmp_path, files)
        assert self._classified(self._entries(rel, line, "App.update", "App.ghost"), src) == {
            "App.update": update, "App.ghost": update if isinstance(update, list) else None}

    @pytest.mark.skipif(os.name == "nt", reason="needs POSIX symlinks")
    @pytest.mark.parametrize("error", [RuntimeError, OSError])  # Python 3.11 and 3.12 raise the first
    def test_a_manifest_linked_to_itself_hides_no_other(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, error: type) -> None:
        src, rel, line = self._app(tmp_path, _ts_app(_TS_ACME) | _package(folder="packages/zeta", index=_TS_BASE))
        loop, real = src / "packages" / "alpha" / "package.json", Path.resolve
        loop.parent.mkdir()
        loop.symlink_to(loop)

        def resolve(path: Path, *args: bool) -> Path:
            if path.name == "package.json" and path.parent.name == "alpha":
                raise error("Symlink loop")
            return real(path, *args)

        monkeypatch.setattr(Path, "resolve", resolve)
        assert self._classified(self._entries(rel, line, "App.ghost", "App.update"), src) == {
            "App.ghost": None, "App.update": "packages/zeta/index.ts:2"}

    @pytest.mark.skipif(os.name == "nt", reason="needs POSIX symlinks")
    def test_a_linked_package_is_read_only_inside_the_source_tree(self, tmp_path: Path) -> None:
        store = "node_modules/.pnpm/acme@1.0.0/node_modules/acme"
        src, rel, line = self._app(tmp_path, _ts_app(_TS_ACME) | _package("{}", store, index=_TS_BASE))
        (src / "node_modules" / "acme").symlink_to(src / store, target_is_directory=True)
        prov = self._entries(rel, line, "App.update")
        assert self._classified(prov, src) == {"App.update": f"{store}/index.ts:2"}
        (src / store).rename(tmp_path / "acme")
        (src / "node_modules" / "acme").unlink()
        (src / "node_modules" / "acme").symlink_to(tmp_path / "acme", target_is_directory=True)
        assert self._classified(prov, src) == {"App.update": _unread("Base", "acme")}

    @pytest.mark.skipif(os.name == "nt", reason="needs POSIX symlinks")
    @pytest.mark.parametrize("folder", ["packages/acme", "node_modules/acme"])
    def test_a_manifest_linked_from_outside_is_not_read(self, tmp_path: Path, folder: str) -> None:
        src, rel, line = self._app(tmp_path, _ts_app(_TS_ACME) | _package("{}", folder, index=_TS_BASE))
        manifest, prov = src / folder / "package.json", self._entries(rel, line, "App.update")
        manifest.rename(src / "manifest.json")
        manifest.symlink_to(src / "manifest.json")
        assert self._classified(prov, src) == {"App.update": f"{folder}/index.ts:2"}
        (src / "manifest.json").rename(tmp_path / "manifest.json")
        manifest.unlink()
        manifest.symlink_to(tmp_path / "manifest.json")
        assert self._classified(prov, src) == {"App.update": _unread("Base", "acme")}

    def test_a_package_is_listed_once(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        # ten files that import three modules of one package
        src, _, _ = self._app(tmp_path, _ts_app(_TS_ACME) | _package(
            _EXPORTS, src__index=_TS_BASE, src__base=_TS_BASE) | {f"src/a{i}.ts": _ts_app(
                (_TS_ACME, _TS_DEEP, "import { Base } from 'acme/gone';")[i % 3])["src/app.ts"] for i in range(10)})
        real, walked = os.walk, []
        monkeypatch.setattr(mod.os, "walk", lambda top, **kw: walked.append(top) or real(top, **kw))
        lookup = mod._DeclarationLookup([{"export_name": "App", "source_file": "src/app.ts"}], src)
        assert [lookup.member(f"src/a{i}.ts", "App.update") for i in range(10)] == [
            ("packages/acme/src/index.ts:2", "packages/acme/src/base.ts:2", ((("Base", "acme/gone"),),))[i % 3] for i in range(10)]
        assert walked == [src, src / "packages" / "acme"]

    def test_a_missing_helper_leaves_the_package_unread(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        def gone(*_):
            raise ImportError("no such helper")

        src, rel, line = self._app(tmp_path, _ts_app(_TS_ACME) | _package(index=_TS_BASE))
        monkeypatch.setattr(mod, "_load_sibling_module", gone)
        assert self._classified(self._entries(rel, line, "App.update"), src) == {"App.update": _unread("Base", "acme")}

    def test_a_class_the_file_imports_is_the_one_not_read(self, tmp_path: Path) -> None:
        src, _, _ = self._app(tmp_path, _py_app("from requests import Session", ring="from .ring import Ring\n") | _ts_app(
            "import { Client as Http } from 'acme';\nimport Old = require('old');"))
        assert self._classified(self._entries("pkg/ring.py", 1, "Ring.get"), src) == {"Ring.get": _unread("Ring")}
        assert self._classified(self._entries("pkg/app.py", 1, "Session.get"), src) == {
            "Session.get": _unread("Session", "requests")}
        assert self._classified(self._entries("src/app.ts", 1, "Http.get", "Old.get"), src) == {
            "Http.get": _unread("Client", "acme"), "Old.get": _unread("Old")}

    def test_a_circle_of_exports_spoils_no_later_answer(self, tmp_path: Path) -> None:
        # the first question goes through one.ts to two.ts and back, the second starts at two.ts
        src, _, _ = self._app(tmp_path, _ts_app("import { Base } from './one';", **{
            "one": "export * from './two';\nexport * from './base';\n", "two": "export * from './one';\n",
            "late": "import { Base } from './two';\nexport class Late extends Base {\n}\n"}))
        prov = {"entries": self._entries("src/app.ts", 3, "App.update", "App.ghost")["entries"]
                + self._entries("src/late.ts", 2, "Late.update", "Late.ghost")["entries"]}
        assert self._classified(prov, src) == {"App.update": _TS_AT, "App.ghost": None, "Late.update": _TS_AT, "Late.ghost": None}

    def test_a_class_the_file_imports_or_declares_is_both(self, tmp_path: Path) -> None:
        src, rel, line = self._app(tmp_path, _py_app("") | {
            "pkg/app.py": "try:\n    from .base import Base as App\nexcept ImportError:\n    class App:\n        pass\n"})
        assert self._classified(self._entries(rel, line, "App.update", "App.ghost"), src) == {
            "App.update": _PY_AT, "App.ghost": None}

    def test_a_module_the_file_imports_owns_its_functions(self, tmp_path: Path) -> None:
        src, _, _ = self._app(tmp_path, _py_app("from . import base", "base.Base", base="def make(): ...\n") | _ts_app(
            "import * as base from './base';", base="export function make() {}\n"))
        assert self._classified(self._entries("pkg/app.py", 1, "base.make", "base.ghost"), src) == {
            "base.make": "pkg/base.py:1", "base.ghost": None}
        assert self._classified(self._entries("src/app.ts", 1, "base.make", "base.ghost"), src) == {
            "base.make": "src/base.ts:1", "base.ghost": None}

    def test_a_name_or_a_file_it_cannot_ask_about_gets_no_answer(self, tmp_path: Path) -> None:
        src, rel, _ = self._app(tmp_path, _py_app("from requests import Session", "Session"))
        lookup = mod._DeclarationLookup([{"export_name": "App", "source_file": rel}], src)
        assert lookup.member(rel, "App.get") == ((("Session", "requests"),),)
        assert [lookup.member(*asked) for asked in (
            (rel, "App.get it"), (rel, "App..get"), (rel, "App"), (rel, ""), ("../app.py", "App.get"),
            (str(src / rel), "App.get"), ("pkg/gone.py", "App.get"))] == [None] * 7

    def test_a_file_that_only_imports_the_class(self, tmp_path: Path) -> None:
        src, _, _ = self._app(tmp_path, _py_app("from .base import Base", api="from .app import App\n") | _ts_app(
            "import { Base } from './base';", api=(
                "export { App } from './app';\nimport { App as Shown } from './app';\nexport * from './base';\n")))
        assert self._classified(self._entries("pkg/api.py", 1, "App.update", "App.ghost"), src) == {
            "App.update": _PY_AT, "App.ghost": None}
        # a TS/JS file that only passes the class on does not hold it
        names = ["Shown.update", "Shown.ghost", "App.update", "Base.update"]
        assert self._classified(self._entries("src/api.ts", 2, *names), src) == {
            "Shown.update": _TS_AT, "Shown.ghost": None, "App.update": None, "Base.update": None}

    def test_a_star_import_clears_the_name_as_before_and_verify_follows_it(self, tmp_path: Path) -> None:
        # the definition-line rules take a star import's line for any name, so classify-stale has nothing to look up
        src, rel, line = self._app(tmp_path, _py_app("from .base import *"))
        prov = self._entries(rel, line, "App.update", "App.ghost")
        assert [(i["fabricated"], i["reason"], i["defined_at"]) for i in mod.classify_stale(
            ["App.update", "App.ghost"], prov, src)] == [(False, "defined", None)] * 2
        assert [s["export_name"] for s in mod.verify({"exports": []}, prov, src)["stale"]] == ["App.ghost"]

    def test_the_first_base_that_declares_it_gives_the_line(self, tmp_path: Path) -> None:
        src, rel, line = self._app(tmp_path, _py_app(
            "from .other import Other\nfrom .base import Base", "Other, Base", other=_PY_BASE.replace("Base", "Other")))
        assert self._classified(self._entries(rel, line, "App.update"), src) == {"App.update": "pkg/other.py:2"}

    def test_a_name_may_carry_the_module_or_a_nested_class(self, tmp_path: Path) -> None:
        files = _py_app("from .base import Base")
        files["pkg/app.py"] += "\n    class Meta(Base):\n        pass\n"
        src, rel, line = self._app(tmp_path, files)
        names = ["pkg.app.App.update", "app.App.update", "app.App.ghost", "gone.App.update", "App.Meta.update", "App.Meta.ghost"]
        assert self._classified(self._entries(rel, line, *names), src) == dict(
            zip(names, [_PY_AT, _PY_AT, None, None, _PY_AT, None]))
        prov = self._entries(rel, line + 3, "App.Meta.update", "App.update")
        assert [s["export_name"] for s in mod.verify({"exports": []}, prov, src)["stale"]] == ["App.update"]

    def test_one_entry_that_reaches_it_is_enough(self, tmp_path: Path) -> None:
        # the name is recorded at a file whose class has an installed base, and at one whose base declares it
        src, rel, line = self._app(tmp_path, _py_app(
            "from .base import Base", old="from requests import Base\n\n\nclass App(Base):\n    pass\n"))
        prov = {"entries": self._entries("pkg/old.py", 4, "App.update", "App.ghost")["entries"]
                + self._entries(rel, line, "App.update", "App.ghost")["entries"]}
        assert self._classified(prov, src) == {"App.update": _PY_AT, "App.ghost": _unread("Base", "requests")}

    def test_an_error_in_one_lookup_clears_no_name(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        src, rel, line = self._app(tmp_path, _py_app("from .base import Base"))
        real = mod._DeclarationLookup.member

        def member(lookup, file, name):
            if name == "App.ghost":
                raise OSError("no such disk")
            return real(lookup, file, name)

        monkeypatch.setattr(mod._DeclarationLookup, "member", member)
        prov = self._entries(rel, line, "App.ghost", "App.update")
        assert self._classified(prov, src) == {"App.ghost": None, "App.update": _PY_AT}
        assert [s["export_name"] for s in mod.verify({"exports": []}, prov, src)["stale"]] == ["App.ghost"]

    def test_a_member_the_file_itself_declares_still_moves_to_its_line(self, tmp_path: Path) -> None:
        # App inherits it from a class of its own file: that line is known, so the entry belongs there
        src, rel, line = self._app(tmp_path, {"app.py": "class App:\n    def update(self): ...\n"})
        result = mod.verify({"exports": []}, self._entries(rel, line, "App.update"), src)
        assert [(s["export_name"], s["definition_lines"]) for s in result["stale"]] == [("App.update", [2])]

    def test_a_variant_is_checked_as_its_base_name(self, tmp_path: Path) -> None:
        # a variant folds only where the file has a line for its base name, another class's here
        files = _py_app("from .base import Base")
        files["pkg/app.py"] += "\n\nclass Other:\n    def update(self): ...\n\n    def ghost(self): ...\n"
        src, rel, line = self._app(tmp_path, files)
        result = mod.verify({"exports": []}, self._entries(rel, line, "App.update_def", "App.ghost_def"), src)
        assert [(s["export_name"], s["folded_to"]) for s in result["stale"]] == [("App.ghost_def", "App.ghost")]

    def test_the_bases_of_a_name_outside_the_source_root_are_not_read(self, tmp_path: Path) -> None:
        _write_text(tmp_path, "base.py", _PY_BASE)
        src, rel, line = self._app(tmp_path, {"app.py": "from ..base import Base\n\n\nclass App(Base):\n    pass\n"})
        assert self._classified(self._entries(rel, line, "App.update"), src) == {
            "App.update": _unread("Base", "..base")}

    @pytest.mark.parametrize("suffix", ["py", "ts"])
    def test_the_lookup_takes_time_in_step_with_the_members(self, tmp_path: Path, cpu_growth, suffix: str) -> None:
        # n classes, ten to a file, that share a base of another file, then n names recorded at the line of one of them
        opens, member, close, under, imports = (
            ("class {}:", "    def m{}(self): ...", "    pass", "{}(Base)", "from .base import Base") if suffix == "py" else
            ("export class {} {{", "  m{}() {{}}", "}", "{} extends Base", "import { Base } from './base';"))

        def tree(n: int) -> tuple[Path, int]:
            root = tmp_path / f"{suffix}{n}"
            _write_text(root, f"base.{suffix}", "\n".join(
                [opens.format("Base"), *(member.format(i) for i in range(10)), close, ""]))
            for f in range(n // 10):
                _write_text(root, f"app{f}.{suffix}", "\n".join(
                    [imports, *(x for i in range(10) for x in (opens.format(under.format(f"A{i}")), close)), ""]))
            return root, n

        def run(given: tuple[Path, int]) -> None:
            root, n = given
            entries = mod._InheritedMembers([], root, mod._SourceCache())
            for i in range(n):
                file, name = f"app{i // 10}.{suffix}", f"A{i % 10}"
                assert entries.at(file, f"{name}.m{i % 10}", 2 + 2 * (i % 10)) == f"base.{suffix}:{2 + i % 10}"
                assert entries.at(f"app0.{suffix}", f"A0.ghost{i}", 2) is None

        assert cpu_growth(run, tree(100), tree(800)) < 24


class TestAnInternalExportIsNoOrphan:
    """Create Skill records the exports no entry point gives and keeps them out of `exports[]`: verify listed each."""

    @staticmethod
    def _orphaned(*entries: dict) -> list[str]:
        result = mod.verify({"exports": ["shown"]}, {"entries": [{"export_name": "shown"}, *entries]}, None)
        assert result["missing"] == [] and result["summary"]["orphaned_count"] == len(result["orphaned"])
        assert result["status"] == ("findings" if result["orphaned"] else "pass")
        return result["orphaned"]

    def test_the_mark_leaves_it_out(self) -> None:
        assert self._orphaned({"export_name": "helper", "internal": True}) == []

    @pytest.mark.parametrize("mark", [{}, {"internal": False}, {"internal": None}, {"internal": "true"}, {"internal": 1}])
    def test_a_map_with_no_mark_lists_it_as_before(self, mark: dict) -> None:
        assert self._orphaned({"export_name": "helper"} | mark) == ["helper"]

    def test_a_name_with_an_unmarked_entry_is_listed(self) -> None:
        assert self._orphaned({"export_name": "helper", "internal": True}, {"export_name": "helper"}) == ["helper"]

    def test_a_marked_entry_still_answers_for_a_documented_export(self) -> None:
        result = mod.verify({"exports": ["helper"]}, {"entries": [{"export_name": "helper", "internal": True}]}, None)
        assert (result["missing"], result["orphaned"]) == ([], [])


class TestLookupSkipsPinnedToTheirSources:
    """Each skip set the defined_at lookup copies stays identical to the one it names."""

    @staticmethod
    def _source(script: str):
        path = REPO_ROOT / "skills" / "bmod-skf" / "scripts" / script
        pin = importlib.util.spec_from_file_location("skf_pin_" + script[:-3].replace("-", "_"), path)
        source = importlib.util.module_from_spec(pin)
        pin.loader.exec_module(source)
        return source

    @pytest.mark.parametrize("script, name", [
        ("skf-resolve-authoritative-files.py", "EXCLUDED_DIR_NAMES"),
        ("skf-detect-language.py", "_VENDORED_SEGMENTS"),
        ("skf-disqualify-candidates.py", "TEST_FOLDERS"),
        ("skf-disqualify-candidates.py", "TEST_CONFIG_NAMES"),
        ("skf-disqualify-candidates.py", "TEST_CONFIG_PREFIXES"),
        ("skf-disqualify-candidates.py", "TEST_FILE_RE"),
        ("skf-extract-public-api.py", "PY_NON_CORE_TOPS"),
    ])
    def test_the_copy_matches(self, script: str, name: str) -> None:
        assert f"# Keep identical to {name} in {script}." in SCRIPT_PATH.read_text(encoding="utf-8")
        mine, theirs = getattr(mod, name), getattr(self._source(script), name)
        if isinstance(theirs, re.Pattern):
            mine, theirs = (mine.pattern, mine.flags), (theirs.pattern, theirs.flags)
        assert mine == theirs

    @pytest.mark.parametrize("filename", [
        "conftest.py", "pytest.ini", "jest.config.js", "Vitest.Config.ts", "karma.conf.js", "playwright.config.ts",
        "cypress.config.mjs", "test_m.py", "m_test.go", "m.test.ts", "m.spec.js", "m_spec.rb", "m.py", "index.ts",
        "testing.py", "contest.py",
    ])
    def test_a_test_file_is_what_disqualify_candidates_calls_one(self, filename: str) -> None:
        assert mod._lookup_skips_file(filename) is self._source("skf-disqualify-candidates.py")._is_test_file(filename)

    def test_the_walk_skips_each_copy_and_its_own_folders(self) -> None:
        assert mod.LOOKUP_EXTRA_FOLDERS == {"_vendor", "testing", "fixtures", "__mocks__", "site-packages", "env",
                                            "bower_components", "esm", "cjs", "umd"}
        assert mod.LOOKUP_SKIPPED_FOLDERS == (set(mod.EXCLUDED_DIR_NAMES) | mod._VENDORED_SEGMENTS
                                              | mod.TEST_FOLDERS | mod.LOOKUP_EXTRA_FOLDERS)
        # #924: docs, examples and benchmarks are first-folder skips (LOOKUP_TOP_FOLDERS), not skipped everywhere
        assert not mod.PY_NON_CORE_TOPS & mod.LOOKUP_SKIPPED_FOLDERS
        assert "lib" not in mod.LOOKUP_SKIPPED_FOLDERS
        assert mod._lookup_skips_file("bundle.min.js") and not mod._lookup_skips_file("admin.js")

    def test_the_first_folder_skips_are_the_walks_alone(self) -> None:
        # #698: skipped only right below the walk root and a package root, never wherever they lie
        # (LOOKUP_SKIPPED_FOLDERS); #924: the runner's own top-folder skips (PY_NON_CORE_TOPS) are among them
        assert mod.LOOKUP_TOP_FOLDERS == {"example", "demo", "demos", "sample", "samples", "scripts", "playground",
                                          "bench", "benchmark", "migrations", "docs", "examples", "benchmarks"}
        assert mod.PY_NON_CORE_TOPS <= mod.LOOKUP_TOP_FOLDERS
        assert mod.LOOKUP_WALK_FOLDERS == {"e2e", "__fixtures__"}
        walk_only = mod.LOOKUP_TOP_FOLDERS | mod.LOOKUP_WALK_FOLDERS
        assert not walk_only & mod.LOOKUP_SKIPPED_FOLDERS
        assert not any(map(mod._lookup_skips_folder, walk_only))

    def test_the_kinds_that_drop_the_module_are_inventory_kinds(self) -> None:
        assert mod.NO_MODULE_KINDS == {"function", "hook", "class", "interface", "enum", "type"}
        assert mod.NO_MODULE_KINDS <= set(VALID_INVENTORY_KINDS) and "module" not in VALID_INVENTORY_KINDS


# --------------------------------------------------------------------------
# kind-at
# --------------------------------------------------------------------------

EXTRACTION_PATTERNS = (
    REPO_ROOT / "skills" / "bmod-skf" / "scripts" / "shared" / "references" / "extraction-patterns.md"
)
FUNCTION_RECIPE = {
    "id": "py-fn", "language": "python",
    "rule": {"kind": "function_definition", "has": {"field": "name", "pattern": "$NAME"}},
}
NAME_RECIPE = {
    "id": "py-name", "language": "python",
    "rule": {"kind": "identifier", "pattern": "$NAME",
             "inside": {"kind": "function_definition", "field": "name"}},
}


def _kind_at(tmp_path: Path, capsys, rel: str, text: str, line: int,
             *flags: str, recipes: Path = EXTRACTION_PATTERNS) -> tuple[int, dict]:
    src = tmp_path / "src"
    _write_text(src, rel, text)
    return _main_json(capsys, "kind-at", "--source-root", str(src), "--file", rel,
                      "--line", str(line), "--recipes", str(recipes), *flags)


class TestKindAtEntry:
    """`--provenance` with `--entry` stands for the file, line and name of one entry."""

    REL = "lib/it's $HOME `x.py"
    TEXT = "def run():\n    pass\n"

    def _map(self, tmp_path: Path, *entries: object) -> str:
        return str(_write_json(tmp_path / "provenance-map.json", {"entries": list(entries)}))

    def test_an_entry_answers_as_the_typed_values_do(self, tmp_path: Path, capsys) -> None:
        typed = _kind_at(tmp_path, capsys, self.REL, self.TEXT, 1, "--name", "run", "--language", "python")
        listed = self._map(tmp_path, {}, {"source_file": self.REL, "source_line": 1, "export_name": "run"})
        from_map = _main_json(capsys, "kind-at", "--source-root", str(tmp_path / "src"), "--recipes",
                              str(EXTRACTION_PATTERNS), "--language", "python", "--provenance", listed, "--entry", "1")
        assert from_map == typed

    @pytest.mark.parametrize(("entry", "message"), [
        ("2", "holds 2 entries, so none at index 2"), ("-1", "so none at index -1"),
        ("0", "entry 0 of the provenance map names no source_file and source_line"),
        ("1", "entry 1 of the provenance map names no source_file and source_line"),
    ])
    def test_an_entry_it_cannot_place_exits_2(self, tmp_path: Path, capsys, entry: str, message: str) -> None:
        _write_text(tmp_path / "src", self.REL, self.TEXT)
        listed = self._map(tmp_path, {"source_file": self.REL}, {"source_file": self.REL, "source_line": True})
        code = mod.main(["kind-at", "--source-root", str(tmp_path / "src"), "--recipes", str(EXTRACTION_PATTERNS),
                         "--provenance", listed, "--entry", entry])
        captured = capsys.readouterr()
        assert (code, captured.out) == (2, "") and message in captured.err

    @pytest.mark.parametrize("args", [
        (), ("--file", "a.py"), ("--line", "1"), ("--provenance", "map.json"), ("--entry", "0"),
        ("--file", "a.py", "--line", "1", "--provenance", "map.json", "--entry", "0"),
        ("--name", "run", "--provenance", "map.json", "--entry", "0"),
    ])
    def test_it_takes_one_of_the_two_forms(self, tmp_path: Path, capsys, args: tuple[str, ...]) -> None:
        code = mod.main(["kind-at", "--source-root", str(tmp_path), "--recipes", str(EXTRACTION_PATTERNS), *args])
        captured = capsys.readouterr()
        assert (code, captured.out) == (2, "") and "--file and --line, or --provenance and --entry" in captured.err


class TestLoadRecipes:
    def test_markdown_fences(self) -> None:
        recipes = mod.load_recipes(EXTRACTION_PATTERNS)
        kinds = {(r["id"], r["language"]): r["rule"]["kind"] for r in recipes}
        assert kinds[("python-public-functions", "python")] == "function_definition"
        assert kinds[("js-reexports", "typescript")] == "export_specifier"
        assert kinds[("js-exported-functions", "javascript")] == "export_statement"

    def test_templates_and_duplicates_are_skipped(self, tmp_path: Path) -> None:
        md = _write_text(tmp_path, "r.md", (
            "```yaml\nid: {recipe_id}\nlanguage: {lang}\n```\n\n"
            "```yaml\nnot: [valid\n```\n\n"
            "```yaml\nid: a\nlanguage: python\nrule:\n  kind: function_definition\n```\n\n"
            "```yaml\nid: a\nlanguage: python\nrule:\n  kind: class_definition\n```\n\n"
            "```yaml\nid: b\nlanguage: python\nrule:\n  pattern: $NAME\n```\n"))
        assert [(r["id"], r["rule"]["kind"]) for r in mod.load_recipes(md)] == [
            ("a", "function_definition")]

    def test_yaml_file_shapes(self, tmp_path: Path) -> None:
        import yaml

        docs = _write_text(tmp_path, "docs.yaml", yaml.safe_dump(FUNCTION_RECIPE)
                           + "---\n" + yaml.safe_dump(NAME_RECIPE))
        listed = _write_text(tmp_path, "list.yaml", yaml.safe_dump([FUNCTION_RECIPE, NAME_RECIPE]))
        keyed = _write_text(tmp_path, "keyed.yaml",
                            yaml.safe_dump({"recipes": [FUNCTION_RECIPE, NAME_RECIPE]}))
        for path in (docs, listed, keyed):
            assert [r["id"] for r in mod.load_recipes(path)] == ["py-fn", "py-name"], path

    def test_malformed_yaml_file_raises(self, tmp_path: Path) -> None:
        bad = _write_text(tmp_path, "bad.yaml", "id: [\n")
        with pytest.raises(ValueError):
            mod.load_recipes(bad)

    def test_language_forms(self) -> None:
        recipes = [
            {"id": "x", "language": "typescript", "rule": {"kind": "k1"}},
            {"id": "x", "language": "javascript", "rule": {"kind": "k2"}},
            {"id": "y", "language": "tsx", "rule": {"kind": "k3"}},
            {"id": "z", "language": "python", "rule": {"kind": "k4"}},
        ]

        def runs(language: str) -> list[tuple[str, str, bool]]:
            return [(r["id"], r["rule"]["kind"], r["_rewritten"])
                    for r in mod.recipe_runs(recipes, language)]

        assert runs("typescript") == [("x", "k1", False), ("y", "k3", True)]
        assert runs("tsx") == [("x", "k1", True), ("y", "k3", False)]
        assert runs("javascript") == [("x", "k2", False), ("y", "k3", True)]
        assert runs("python") == [("z", "k4", False)]
        assert runs("rust") == []
        assert all(r["language"] == "tsx" for r in mod.recipe_runs(recipes, "tsx"))


@pytest.mark.skipif(AST_GREP is None, reason="no ast-grep of the version package.json pins on PATH")
class TestKindAtRealAstGrep:
    def test_python(self, tmp_path: Path, capsys) -> None:
        text = "def search():\n    pass\n\n\nclass Client:\n    pass\n"
        code, out = _kind_at(tmp_path, capsys, "api.py", text, 1)
        assert code == 0
        assert out == {"file": "api.py", "language": "python", "line": 1, "name": None,
                       "status": "found", "kind": "function_definition",
                       "matches": [{"recipe": "python-public-functions",
                                    "kind": "function_definition", "name": "search"}],
                       "errors": []}
        _, out = _kind_at(tmp_path, capsys, "api.py", text, 5, "--name", "Client")
        assert (out["status"], out["kind"]) == ("found", "class_definition")

    def test_typescript_tsx_and_javascript(self, tmp_path: Path, capsys) -> None:
        ts = ("export const a1 = 1, B2 = () => 2;\n"
              "export { a, b as c } from './x';\n"
              "export interface ButtonProps { label: string }\n")
        _, out = _kind_at(tmp_path, capsys, "m.ts", ts, 1, "--name", "B2")
        assert (out["status"], out["kind"]) == ("found", "export_statement")
        assert [m["recipe"] for m in out["matches"]] == [
            "js-exported-arrow-functions", "react-component-arrow-functions"]
        _, out = _kind_at(tmp_path, capsys, "m.ts", ts, 2, "--name", "c")
        assert (out["status"], out["kind"]) == ("found", "export_specifier")
        _, out = _kind_at(tmp_path, capsys, "m.ts", ts, 3, "--name", "ButtonProps")
        assert out["matches"][0]["recipe"] == "react-props-interfaces"
        # tsx runs the typescript forms
        _, out = _kind_at(tmp_path, capsys, "c.tsx",
                          "export function Card() { return <div />; }\n", 1)
        assert out["language"] == "tsx"
        assert {m["recipe"] for m in out["matches"]} == {
            "js-exported-functions", "react-component-functions"}
        # javascript: its own forms, TypeScript-only recipes skipped quietly
        _, out = _kind_at(tmp_path, capsys, "a.js",
                          "export const A = () => 1;\nexport function f() {}\n", 2)
        assert (out["status"], out["kind"], out["errors"]) == ("found", "export_statement", [])

    def test_prettier_layout(self, tmp_path: Path, capsys) -> None:
        # the recipes cite a later declarator's own line, the line the
        # definition-line rules give
        _, out = _kind_at(tmp_path, capsys, "p.ts", PRETTIER_TS, 2, "--name", "B2")
        assert (out["status"], out["kind"]) == ("found", "export_statement")
        assert mod.find_definition_lines("p.ts", "B2", tmp_path / "src") == [2]

    def test_rust_and_go(self, tmp_path: Path, capsys) -> None:
        _, out = _kind_at(tmp_path, capsys, "lib.rs", "pub fn add() {}\n", 1)
        assert (out["status"], out["kind"]) == ("found", "function_item")
        _, out = _kind_at(tmp_path, capsys, "main.go",
                          "package main\n\nfunc Exported() {}\n", 3)
        assert (out["status"], out["kind"]) == ("found", "function_declaration")

    def test_name_filter_and_no_match(self, tmp_path: Path, capsys) -> None:
        text = "export const a = 1, B = () => 2;\n\n"
        _, out = _kind_at(tmp_path, capsys, "m.ts", text, 1, "--name", "a")
        assert [m["recipe"] for m in out["matches"]] == ["js-exported-constants"]
        code, out = _kind_at(tmp_path, capsys, "m.ts", text, 1, "--name", "Z")
        assert (code, out["status"], out["kind"]) == (1, "no-match", None)
        code, out = _kind_at(tmp_path, capsys, "m.ts", text, 2)
        assert (code, out["status"]) == (1, "no-match")

    def test_ambiguous(self, tmp_path: Path, capsys) -> None:
        import yaml

        recipes = _write_text(tmp_path, "r.yaml", yaml.safe_dump([FUNCTION_RECIPE, NAME_RECIPE]))
        code, out = _kind_at(tmp_path, capsys, "a.py", "def run():\n    pass\n", 1,
                             recipes=recipes)
        assert code == 1
        assert (out["status"], out["kind"]) == ("ambiguous", None)
        assert [(m["recipe"], m["kind"]) for m in out["matches"]] == [
            ("py-fn", "function_definition"), ("py-name", "identifier")]

    def test_a_recipe_ast_grep_rejects_makes_it_incomplete(self, tmp_path: Path, capsys) -> None:
        import yaml

        bad = dict(FUNCTION_RECIPE, id="bad",
                   rule={"kind": "async_function_definition"})
        recipes = _write_text(tmp_path, "r.yaml", yaml.safe_dump([FUNCTION_RECIPE, bad]))
        code, out = _kind_at(tmp_path, capsys, "a.py", "def run():\n    pass\n", 1,
                             recipes=recipes)
        assert code == 1
        assert (out["status"], out["kind"]) == ("incomplete", None)
        assert [m["recipe"] for m in out["matches"]] == ["py-fn"]
        assert [(e["recipe"], e["reason"]) for e in out["errors"]] == [
            ("bad", mod.UNCHECKED_AST_GREP_ERROR)]

    def test_skips(self, tmp_path: Path, capsys) -> None:
        code, out = _kind_at(tmp_path, capsys, "notes.txt", "def run(): pass\n", 1)
        assert (code, out["status"], out["language"]) == (1, "skipped-no-language", None)
        _, out = _kind_at(tmp_path, capsys, "notes.txt", "def run(): pass\n", 1,
                          "--language", "Python")
        assert (out["status"], out["kind"]) == ("found", "function_definition")
        _, out = _kind_at(tmp_path, capsys, "a.rb", "def run; end\n", 1)
        assert out["status"] == "skipped-no-recipes"

    def test_many_targets_in_one_file(self, tmp_path: Path) -> None:
        recipes = mod.load_recipes(EXTRACTION_PATTERNS)
        source = b"def a():\n    pass\n\nclass B:\n    pass\n"
        results = mod.kinds_at(source, "python", [(1, "a"), (4, None), (2, None)], recipes)
        assert [(r["status"], r["kind"]) for r in results] == [
            ("found", "function_definition"), ("found", "class_definition"),
            ("no-match", None)]


class FakeScan:
    """`subprocess.run` stand-in for kind-at: records each call and its rule
    file, answers with `answer` (a result, or an exception to raise)."""

    def __init__(self, answer: object) -> None:
        self.answer = answer
        self.calls: list[list[str]] = []
        self.rules: list[dict] = []

    def __call__(self, cmd: list[str], **kwargs: object) -> SimpleNamespace:
        self.calls.append(list(cmd))
        rule = Path(cmd[cmd.index("-r") + 1])
        self.rules.append(json.loads(rule.read_text(encoding="utf-8")))
        if isinstance(self.answer, BaseException):
            raise self.answer
        return self.answer


class TestKindAtWithoutAstGrep:
    RECIPES = [dict(FUNCTION_RECIPE), dict(NAME_RECIPE, id="second")]

    def test_no_ast_grep(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(mod.shutil, "which", lambda name: None)
        fake = FakeScan(AssertionError("ast-grep was run"))
        monkeypatch.setattr(mod.subprocess, "run", fake)
        (result,) = mod.kinds_at(b"def a(): pass\n", "python", [(1, None)], self.RECIPES)
        assert result["status"] == "skipped-no-ast-grep" and fake.calls == []

    def test_the_rule_goes_in_a_file(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _which_ast_grep(monkeypatch)
        line = json.dumps({"metaVariables": {"single": {"NAME": {
            "text": "a", "range": {"start": {"line": 0}}}}}})
        fake = FakeScan(SimpleNamespace(returncode=0, stdout=(line + "\n").encode(), stderr=b""))
        monkeypatch.setattr(mod.subprocess, "run", fake)
        recipes = [{"id": "t", "language": "typescript",
                    "rule": {"kind": "export_statement", "regex": "^[^_]|x"}}]
        (result,) = mod.kinds_at(b"export const a = 1;\n", "tsx", [(1, "a")], recipes)
        assert (result["status"], result["kind"]) == ("found", "export_statement")
        (cmd,) = fake.calls
        assert cmd[1:3] == ["scan", "--config"] and "--stdin" in cmd
        assert "--json=stream" in cmd and "--inline-rules" not in cmd
        assert fake.rules == [{"id": "t", "language": "tsx",
                               "rule": {"kind": "export_statement", "regex": "^[^_]|x"}}]

    def test_first_timeout_ends_the_calls(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _which_ast_grep(monkeypatch)
        fake = FakeScan(subprocess.TimeoutExpired(["ast-grep"], 30))
        monkeypatch.setattr(mod.subprocess, "run", fake)
        (result,) = mod.kinds_at(b"def a(): pass\n", "python", [(1, None)], self.RECIPES)
        assert result["status"] == "incomplete" and result["kind"] is None
        assert len(fake.calls) == 1
        assert [(e["recipe"], e["reason"]) for e in result["errors"]] == [
            ("py-fn", mod.UNCHECKED_TIMEOUT), ("second", mod.UNCHECKED_TIMEOUT)]

    def test_unreadable_output_is_an_error(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _which_ast_grep(monkeypatch)
        fake = FakeScan(SimpleNamespace(returncode=0, stdout=b"not json\n", stderr=b""))
        monkeypatch.setattr(mod.subprocess, "run", fake)
        (result,) = mod.kinds_at(b"def a(): pass\n", "python", [(1, None)], self.RECIPES)
        assert result["status"] == "incomplete"
        assert {e["reason"] for e in result["errors"]} == {mod.UNCHECKED_AST_GREP_ERROR}

    @pytest.mark.parametrize("mark", ["\x85", "\u2028", "\u2029"], ids=["U+0085", "U+2028", "U+2029"])
    def test_a_line_separator_in_the_source_does_not_cut_a_match(
        self, mark: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # ast-grep writes these characters raw in its JSON, and str.splitlines() ends a line at each
        _which_ast_grep(monkeypatch)
        source = f"def a(sep='x{mark}y'): pass"
        line = json.dumps({"text": source, "metaVariables": {"single": {"NAME": {
            "text": "a", "range": {"start": {"line": 0}}}}}}, ensure_ascii=False)
        fake = FakeScan(SimpleNamespace(returncode=0, stdout=(line + "\n").encode("utf-8"), stderr=b""))
        monkeypatch.setattr(mod.subprocess, "run", fake)
        (result,) = mod.kinds_at((source + "\n").encode("utf-8"), "python", [(1, "a")], self.RECIPES[:1])
        assert (result["status"], result["kind"], result["errors"]) == ("found", "function_definition", [])

    def test_a_backslash_path_resolves(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys
    ) -> None:
        # a source_file as an entry may record it, read as verify reads it
        monkeypatch.setattr(mod.shutil, "which", lambda name: None)
        src = tmp_path / "src"
        _write_text(src, "lib/a.py", "def a(): pass\n")
        code, out = _main_json(capsys, "kind-at", "--source-root", str(src),
                               "--file", "lib\\a.py", "--line", "1",
                               "--recipes", str(EXTRACTION_PATTERNS))
        assert (code, out["file"], out["language"], out["status"]) == (
            1, "lib\\a.py", "python", "skipped-no-ast-grep")

    def test_input_errors_exit_2(self, tmp_path: Path) -> None:
        src = tmp_path / "src"
        _write_text(src, "a.py", "def a(): pass\n")
        empty = _write_text(tmp_path, "empty.md", "# no recipes\n")
        cases = [
            (["--file", "gone.py", "--recipes", str(EXTRACTION_PATTERNS)], "source file not found"),
            (["--file", "a.py", "--recipes", str(tmp_path / "gone.md")], "recipes not found"),
            (["--file", "a.py", "--recipes", str(empty)], "no ast-grep recipe"),
        ]
        for args, message in cases:
            result = _run_cli("kind-at", "--source-root", str(src), "--line", "1", *args)
            assert result.returncode == 2, args
            assert result.stdout == "" and message in result.stderr


# --------------------------------------------------------------------------
# fix: a byte-for-byte fixture (#584)
# --------------------------------------------------------------------------

UTIL_TS = "export const WIDTH = 1;\n\nexport function size() {}\n"
FIX_SKILL_MD = """\
# demo

`LIMIT` caps results [AST:src/lib/config.py:L6] and `DEFAULT` sets the page [AST:./src/lib/config.py:L7].
Both at once [AST:src/lib/config.py:L6-L7] and [SRC:src\\lib\\config.py:L6-9].
`search` [AST:src/lib/config.py:L11] finds.
`size` [AST:src/lib/util.ts:L1] shares a line with `WIDTH`.

<!-- [MANUAL:notes] -->
Keep: [AST:src/lib/config.py:L6] and [AST:src/lib/config.py:L11].
<!-- [/MANUAL:notes] -->
"""
FIX_API_MD = """\
## API

- `LIMIT` [AST:src/lib/config.py:L6]
- `DEFAULT` [AST:src/lib/config.py:L7]
- `search` [AST:src/lib/config.py:L11]
"""
FIX_ENTRIES = [
    {"export_name": "LIMIT", "source_file": "src/lib/config.py", "source_line": 6,
     "extraction_method": "ast-grep"},
    {"export_name": "DEFAULT", "source_file": "src/lib/config.py", "source_line": 7,
     "extraction_method": "ast-grep"},
    {"export_name": "search", "source_file": "src/lib/config.py", "source_line": 11,
     "extraction_method": "source-read"},
    {"export_name": "WIDTH", "source_file": "src/lib/util.ts", "source_line": 1,
     "extraction_method": "ast-grep"},
    {"export_name": "size", "source_file": "src/lib/util.ts", "source_line": 1,
     "extraction_method": "ast-grep"},
]
# LIMIT moves 6 -> 7 and DEFAULT 7 -> 8 in one pass: a citation of line 6
# goes to 7 and stops there. search's [AST:] becomes [SRC:]. The util.ts
# line 1 citation stays (WIDTH records that line too), and nothing inside
# the [MANUAL] block changes.
FIXED_SKILL_MD = """\
# demo

`LIMIT` caps results [AST:src/lib/config.py:L7] and `DEFAULT` sets the page [AST:./src/lib/config.py:L8].
Both at once [AST:src/lib/config.py:L7-L8] and [AST:src\\lib\\config.py:L7-10].
`search` [SRC:src/lib/config.py:L11] finds.
`size` [AST:src/lib/util.ts:L1] shares a line with `WIDTH`.

<!-- [MANUAL:notes] -->
Keep: [AST:src/lib/config.py:L6] and [AST:src/lib/config.py:L11].
<!-- [/MANUAL:notes] -->
"""
FIXED_API_MD = """\
## API

- `LIMIT` [AST:src/lib/config.py:L7]
- `DEFAULT` [AST:src/lib/config.py:L8]
- `search` [SRC:src/lib/config.py:L11]
"""
FIXED_PROVENANCE = """\
{
  "source_root": "unused",
  "entries": [
    {
      "export_name": "LIMIT",
      "source_file": "src/lib/config.py",
      "source_line": 7,
      "extraction_method": "ast-grep"
    },
    {
      "export_name": "DEFAULT",
      "source_file": "src/lib/config.py",
      "source_line": 8,
      "extraction_method": "ast-grep"
    },
    {
      "export_name": "search",
      "source_file": "src/lib/config.py",
      "source_line": 11,
      "extraction_method": "source-read"
    },
    {
      "export_name": "WIDTH",
      "source_file": "src/lib/util.ts",
      "source_line": 1,
      "extraction_method": "ast-grep"
    },
    {
      "export_name": "size",
      "source_file": "src/lib/util.ts",
      "source_line": 3,
      "extraction_method": "ast-grep"
    }
  ]
}
"""
HASH_CONTENT = REPO_ROOT / "skills" / "bmod-skf" / "scripts" / "skf-hash-content.py"


def _write_bytes(root: Path, rel: str, text: str) -> Path:
    """Write text as UTF-8 bytes, so LF line ends stay LF on Windows too."""
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(text.encode("utf-8"))
    return p


class FixPackage(NamedTuple):
    root: Path
    skill: Path
    prov: Path
    meta: Path


def _fix_package(tmp_path: Path, skill_md: str = FIX_SKILL_MD, api_md: str = FIX_API_MD,
                 entries: list | None = None) -> FixPackage:
    root = tmp_path / "source"
    _write_bytes(root, "src/lib/config.py", PY_CONFIG)
    _write_bytes(root, "src/lib/util.ts", UTIL_TS)
    skill = tmp_path / "skill"
    _write_bytes(skill, "SKILL.md", skill_md)
    _write_bytes(skill, "references/api.md", api_md)
    entries = copy.deepcopy(FIX_ENTRIES if entries is None else entries)
    names = [e["export_name"] for e in entries]
    meta = _write_json(skill / "metadata.json", {"exports": names})
    prov = _write_json(skill / "provenance-map.json", {"source_root": "unused", "entries": entries})
    return FixPackage(root, skill, prov, meta)


def _verify_to_file(pkg: FixPackage, out: Path) -> dict:
    result = _run_cli("verify", "--metadata", str(pkg.meta), "--provenance", str(pkg.prov),
                      "--source-root", str(pkg.root), "--skill-dir", str(pkg.skill), "-o", str(out))
    assert result.returncode in (0, 1), result.stderr
    return json.loads(out.read_text(encoding="utf-8"))


def _fix(pkg: FixPackage, verify_json: Path, *flags: str) -> tuple[int, dict]:
    result = _run_cli("fix", "--verify", str(verify_json), "--provenance", str(pkg.prov),
                      "--skill-dir", str(pkg.skill), *flags)
    assert result.returncode in (0, 1), result.stderr
    return result.returncode, json.loads(result.stdout)


def _manual_inventory(skill: Path, out: Path) -> Path:
    result = subprocess.run([sys.executable, str(HASH_CONTENT), "manual-inventory",
                             str(skill / "SKILL.md")], capture_output=True, check=True)
    out.write_bytes(result.stdout)
    return out


class TestFixByteForByte:
    def test_fixture(self, tmp_path: Path) -> None:
        pkg = _fix_package(tmp_path)
        verify_json = tmp_path / "verify.json"
        _verify_to_file(pkg, verify_json)
        inventory = _manual_inventory(pkg.skill, tmp_path / "inventory.json")
        code, out = _fix(pkg, verify_json, "--manual-inventory", str(inventory))

        assert (pkg.skill / "SKILL.md").read_bytes() == FIXED_SKILL_MD.encode("utf-8")
        assert (pkg.skill / "references" / "api.md").read_bytes() == FIXED_API_MD.encode("utf-8")
        assert pkg.prov.read_bytes() == FIXED_PROVENANCE.encode("utf-8")

        assert code == 1  # the [MANUAL] and shared-line citations are left
        assert out["applied"] == [
            {"kind": "citation-prefix", "file": "SKILL.md", "line": 4,
             "citation": "[SRC:src\\lib\\config.py:L6-9]",
             "fixed": "[AST:src\\lib\\config.py:L7-10]"},
            {"kind": "citation-prefix", "file": "SKILL.md", "line": 5,
             "citation": "[AST:src/lib/config.py:L11]",
             "fixed": "[SRC:src/lib/config.py:L11]"},
            {"kind": "citation-prefix", "file": "references/api.md", "line": 5,
             "citation": "[AST:src/lib/config.py:L11]",
             "fixed": "[SRC:src/lib/config.py:L11]"},
            {"kind": "source-line", "entry_index": 0, "export_name": "LIMIT",
             "source_file": "src/lib/config.py", "from": 6, "to": 7},
            {"kind": "source-line", "entry_index": 1, "export_name": "DEFAULT",
             "source_file": "src/lib/config.py", "from": 7, "to": 8},
            {"kind": "source-line", "entry_index": 4, "export_name": "size",
             "source_file": "src/lib/util.ts", "from": 1, "to": 3},
            {"kind": "citation-line", "file": "SKILL.md", "line": 3,
             "citation": "[AST:src/lib/config.py:L6]",
             "fixed": "[AST:src/lib/config.py:L7]", "export_names": ["LIMIT"]},
            {"kind": "citation-line", "file": "SKILL.md", "line": 3,
             "citation": "[AST:./src/lib/config.py:L7]",
             "fixed": "[AST:./src/lib/config.py:L8]", "export_names": ["DEFAULT"]},
            {"kind": "citation-line", "file": "SKILL.md", "line": 4,
             "citation": "[AST:src/lib/config.py:L6-L7]",
             "fixed": "[AST:src/lib/config.py:L7-L8]", "export_names": ["LIMIT"]},
            {"kind": "citation-line", "file": "SKILL.md", "line": 4,
             "citation": "[SRC:src\\lib\\config.py:L6-9]",
             "fixed": "[AST:src\\lib\\config.py:L7-10]", "export_names": ["LIMIT"]},
            {"kind": "citation-line", "file": "references/api.md", "line": 3,
             "citation": "[AST:src/lib/config.py:L6]",
             "fixed": "[AST:src/lib/config.py:L7]", "export_names": ["LIMIT"]},
            {"kind": "citation-line", "file": "references/api.md", "line": 4,
             "citation": "[AST:src/lib/config.py:L7]",
             "fixed": "[AST:src/lib/config.py:L8]", "export_names": ["DEFAULT"]},
        ]
        assert [(w["kind"], w["file"], w["line"], w["citation"], w["why"])
                for w in out["left_as_warn"]] == [
            ("citation-prefix", "SKILL.md", 9, "[AST:src/lib/config.py:L11]",
             "inside-manual-block"),
            ("citation-line", "SKILL.md", 6, "[AST:src/lib/util.ts:L1]", "shared-line"),
            ("citation-line", "SKILL.md", 9, "[AST:src/lib/config.py:L6]",
             "inside-manual-block"),
        ]
        assert out["left_as_warn"][1]["export_names"] == ["WIDTH", "size"]
        expected_files = [str(pkg.skill / "SKILL.md"), str(pkg.skill / "references" / "api.md"),
                          str(pkg.prov)]
        assert out["files_changed"] == expected_files
        assert out["files_written"] == expected_files
        assert out["dry_run"] is False
        assert out["manual_verify"]["ok"] is True
        assert out["manual_verify"]["preserved"] == ["notes"]
        assert out["summary"] == {"citation_prefixes_fixed": 3, "source_lines_moved": 3,
                                  "citations_moved": 6, "left_as_warn_count": 3}

    def test_verify_again_leaves_only_the_manual_citation(self, tmp_path: Path) -> None:
        pkg = _fix_package(tmp_path)
        verify_json = tmp_path / "verify.json"
        _verify_to_file(pkg, verify_json)
        _fix(pkg, verify_json)
        again = _verify_to_file(pkg, tmp_path / "again.json")
        assert again["stale"] == []
        assert [(c["file"], c["line"], c["citation"]) for c in again["citations"]] == [
            ("SKILL.md", 9, "[AST:src/lib/config.py:L11]")]
        # and a second fix changes nothing
        code, out = _fix(pkg, tmp_path / "again.json")
        assert out["applied"] == [] and out["files_written"] == []
        assert pkg.prov.read_bytes() == FIXED_PROVENANCE.encode("utf-8")

    def test_dry_run_writes_nothing(self, tmp_path: Path) -> None:
        pkg = _fix_package(tmp_path)
        verify_json = tmp_path / "verify.json"
        _verify_to_file(pkg, verify_json)
        before = {p: p.read_bytes() for p in (pkg.skill / "SKILL.md", pkg.prov)}
        _, out = _fix(pkg, verify_json, "--dry-run")
        assert {p: p.read_bytes() for p in before} == before
        assert out["dry_run"] is True and out["files_written"] == []
        assert len(out["files_changed"]) == 3
        assert out["summary"]["source_lines_moved"] == 3

    def test_no_line_moves(self, tmp_path: Path) -> None:
        pkg = _fix_package(tmp_path)
        verify_json = tmp_path / "verify.json"
        _verify_to_file(pkg, verify_json)
        _, out = _fix(pkg, verify_json, "--no-line-moves")
        assert out["summary"]["source_lines_moved"] == 0
        assert out["summary"]["citations_moved"] == 0
        assert out["summary"]["citation_prefixes_fixed"] == 3
        assert sorted(w["export_name"] for w in out["left_as_warn"]
                      if w["why"] == "line-moves-skipped") == ["DEFAULT", "LIMIT", "size"]
        assert json.loads(pkg.prov.read_text(encoding="utf-8"))["entries"] == FIX_ENTRIES


def _fix_json(tmp_path: Path, verify_result: dict) -> Path:
    return _write_json(tmp_path / "verify.json", verify_result)


def _stale(name: str, source_file: str, line: int, defs: list[int], **extra: object) -> dict:
    return dict({"export_name": name, "source_file": source_file, "source_line": line,
                 "reason": mod.STALE_LINE_NOT_DEFINITION, "definition_lines": defs}, **extra)


class TestFixPlan:
    def test_findings_nobody_can_decide_alone_are_left(self, tmp_path: Path) -> None:
        pkg = _fix_package(tmp_path, skill_md="# s\n", api_md="")
        verify_json = _fix_json(tmp_path, {"stale": [
            _stale("LIMIT", "src/lib/config.py", 6, []),
            _stale("DEFAULT", "src/lib/config.py", 7, [8, 9]),
            {"export_name": "search", "source_file": "gone.py", "source_line": 1,
             "reason": mod.STALE_FILE_MISSING},
            _stale("size", "src/lib/util.ts", 1, [0]),
            _stale("nobody", "src/lib/util.ts", 1, [3]),
        ], "citations": []})
        code, out = _fix(pkg, verify_json)
        assert code == 1 and out["applied"] == []
        assert [(w["export_name"], w["why"]) for w in out["left_as_warn"]] == [
            ("LIMIT", "no-definition-line"), ("DEFAULT", "several-definition-lines"),
            ("search", "needs-decision"), ("size", "needs-decision"),
            ("nobody", "entry-not-found")]
        assert out["files_written"] == []

    def test_entry_index_falls_back_to_name_file_and_line(self, tmp_path: Path) -> None:
        entries = copy.deepcopy(FIX_ENTRIES)
        entries.insert(0, {"export_name": "extra", "source_file": "x.py", "source_line": 1})
        pkg = _fix_package(tmp_path, skill_md="# s\n", api_md="", entries=entries)
        # a stale entry_index (the map gained an entry since) and none at all
        verify_json = _fix_json(tmp_path, {"stale": [
            _stale("LIMIT", "src/lib/config.py", 6, [7], entry_index=0),
            _stale("DEFAULT", "src/lib/config.py", 7, [8]),
        ], "citations": []})
        _, out = _fix(pkg, verify_json)
        assert [(a["entry_index"], a["export_name"]) for a in out["applied"]] == [
            (1, "LIMIT"), (2, "DEFAULT")]

    def test_entries_moving_together_take_the_citation(self, tmp_path: Path) -> None:
        # two entries on one line: moving to the same line, the citation
        # follows; moving apart, it may cite either, so it stays
        entries = [
            {"export_name": "LIMIT", "source_file": "src/lib/config.py", "source_line": 6},
            {"export_name": "LIMIT", "source_file": "src/lib/config.py", "source_line": 6},
            {"export_name": "DEFAULT", "source_file": "src/lib/config.py", "source_line": 5},
            {"export_name": "search", "source_file": "src/lib/config.py", "source_line": 5},
        ]
        pkg = _fix_package(tmp_path, skill_md="a [SRC:src/lib/config.py:L6] b [SRC:src/lib/config.py:L5]\n",
                           api_md="", entries=entries)
        verify_json = _fix_json(tmp_path, {"stale": [
            _stale("LIMIT", "src/lib/config.py", 6, [7], entry_index=0),
            _stale("LIMIT", "src/lib/config.py", 6, [7], entry_index=1),
            _stale("DEFAULT", "src/lib/config.py", 5, [8], entry_index=2),
            _stale("search", "src/lib/config.py", 5, [11], entry_index=3),
        ], "citations": []})
        _, out = _fix(pkg, verify_json)
        assert (pkg.skill / "SKILL.md").read_text(encoding="utf-8") == (
            "a [SRC:src/lib/config.py:L7] b [SRC:src/lib/config.py:L5]\n")
        (left,) = out["left_as_warn"]
        assert (left["why"], left["export_names"]) == ("shared-line", ["DEFAULT", "search"])

    def test_prefix_fix_needs_the_citation_on_its_line(self, tmp_path: Path) -> None:
        pkg = _fix_package(tmp_path, skill_md="x\n[AST:src/lib/config.py:L11]\n", api_md="")
        verify_json = _fix_json(tmp_path, {"stale": [], "citations": [
            {"file": "SKILL.md", "line": 1, "citation": "[AST:src/lib/config.py:L11]",
             "expected_prefix": "SRC"},
            {"file": "../outside.md", "line": 1, "citation": "[AST:a:L1]",
             "expected_prefix": "SRC"},
            {"file": "SKILL.md", "line": "2", "citation": "[AST:src/lib/config.py:L11]",
             "expected_prefix": "SRC"},
        ]})
        code, out = _fix(pkg, verify_json)
        assert code == 1 and out["applied"] == []
        assert [w["why"] for w in out["left_as_warn"]] == ["citation-not-found"] * 3
        assert (pkg.skill / "SKILL.md").read_text(encoding="utf-8") == (
            "x\n[AST:src/lib/config.py:L11]\n")

    def test_line_ends_bom_and_other_bytes_survive(self, tmp_path: Path) -> None:
        pkg = _fix_package(tmp_path, skill_md="# s\n", api_md="")
        raw = ("\ufeffone [AST:src/lib/config.py:L6]\r\n"
               "two\rthree [AST:src/lib/config.py:L6-8]\n").encode("utf-8") + b"\xff\xfe end\r\n"
        (pkg.skill / "SKILL.md").write_bytes(raw)
        verify_json = _fix_json(tmp_path, {"stale": [
            _stale("LIMIT", "src/lib/config.py", 6, [7], entry_index=0)], "citations": []})
        code, out = _fix(pkg, verify_json)
        assert code == 0 and out["left_as_warn"] == []
        assert (pkg.skill / "SKILL.md").read_bytes() == raw.replace(b"L6]", b"L7]").replace(
            b"L6-8]", b"L7-9]")
        assert [a["line"] for a in out["applied"] if a["kind"] == "citation-line"] == [1, 3]

    def test_writes_go_through_the_atomic_helper(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys
    ) -> None:
        pkg = _fix_package(tmp_path)
        verify_json = tmp_path / "verify.json"
        _verify_to_file(pkg, verify_json)
        real_run = subprocess.run
        targets: list[str] = []

        def spy(cmd: list[str], **kwargs: object):
            assert Path(cmd[1]).name == "skf-atomic-write.py" and cmd[2] == "write"
            targets.append(cmd[cmd.index("--target") + 1])
            return real_run(cmd, **kwargs)

        monkeypatch.setattr(mod.subprocess, "run", spy)
        code = mod.main(["fix", "--verify", str(verify_json), "--provenance", str(pkg.prov),
                         "--skill-dir", str(pkg.skill)])
        assert code == 1
        assert targets == [str(pkg.skill / "SKILL.md"), str(pkg.skill / "references" / "api.md"),
                           str(pkg.prov)]
        assert json.loads(capsys.readouterr().out)["files_written"] == targets
        assert not list(pkg.skill.rglob("*.skf-tmp"))

    def test_no_atomic_helper_writes_nothing(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys
    ) -> None:
        pkg = _fix_package(tmp_path)
        verify_json = tmp_path / "verify.json"
        _verify_to_file(pkg, verify_json)
        before = pkg.prov.read_bytes()
        monkeypatch.setattr(mod, "_sibling_helper", lambda filename: None)
        code = mod.main(["fix", "--verify", str(verify_json), "--provenance", str(pkg.prov),
                         "--skill-dir", str(pkg.skill)])
        captured = capsys.readouterr()
        assert code == 2 and captured.out == ""
        assert "skf-atomic-write.py not found" in captured.err
        assert pkg.prov.read_bytes() == before
        assert (pkg.skill / "SKILL.md").read_bytes() == FIX_SKILL_MD.encode("utf-8")

    def test_a_failed_write_names_what_was_written(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys
    ) -> None:
        pkg = _fix_package(tmp_path)
        verify_json = tmp_path / "verify.json"
        _verify_to_file(pkg, verify_json)
        calls: list[str] = []

        def fail_second(helper: Path, target: Path, data: bytes) -> None:
            calls.append(str(target))
            if len(calls) == 2:
                raise OSError(f"atomic write of {target} failed: disk full")
            target.write_bytes(data)

        monkeypatch.setattr(mod, "atomic_write", fail_second)
        code = mod.main(["fix", "--verify", str(verify_json), "--provenance", str(pkg.prov),
                         "--skill-dir", str(pkg.skill)])
        captured = capsys.readouterr()
        assert code == 2 and captured.out == ""
        assert "disk full" in captured.err
        assert f"already written: {pkg.skill / 'SKILL.md'}" in captured.err

    def test_manual_verify_catches_a_changed_block(self, tmp_path: Path) -> None:
        pkg = _fix_package(tmp_path)
        verify_json = tmp_path / "verify.json"
        _verify_to_file(pkg, verify_json)
        inventory = _manual_inventory(pkg.skill, tmp_path / "inventory.json")
        data = json.loads(inventory.read_text(encoding="utf-8"))
        data["blocks"][0]["content_hash"] = "sha256:" + "0" * 64
        inventory.write_text(json.dumps(data), encoding="utf-8")
        code, out = _fix(pkg, verify_json, "--manual-inventory", str(inventory))
        assert code == 1
        assert out["manual_verify"]["ok"] is False
        assert out["manual_verify"]["modified"] == ["notes"]

    def test_a_failed_manual_recheck_exits_2(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys
    ) -> None:
        # after the writes: exit 2 naming what was written, never exit 1
        # (read as something left as a WARN)
        pkg = _fix_package(tmp_path)
        verify_json = tmp_path / "verify.json"
        _verify_to_file(pkg, verify_json)
        inventory = _manual_inventory(pkg.skill, tmp_path / "inventory.json")
        real_load = mod._load_sibling_module

        def load(filename: str, module_name: str):
            module = real_load(filename, module_name)

            def unreadable(data: bytes) -> list:
                raise OSError("SKILL.md vanished")

            module.find_manual_blocks = unreadable
            return module

        monkeypatch.setattr(mod, "_load_sibling_module", load)
        code = mod.main(["fix", "--verify", str(verify_json), "--provenance", str(pkg.prov),
                         "--skill-dir", str(pkg.skill), "--manual-inventory", str(inventory)])
        out, err = capsys.readouterr()
        assert (code, out) == (2, "")
        assert err.startswith(
            "error: the [MANUAL] re-check failed: OSError: SKILL.md vanished; "
            f"already written: {pkg.skill / 'SKILL.md'}, ")
        assert err.rstrip("\n").endswith(str(pkg.prov)) and err.count("\n") == 1

    def test_an_unwritable_result_exits_2(self, tmp_path: Path) -> None:
        pkg = _fix_package(tmp_path)
        verify_json = tmp_path / "verify.json"
        _verify_to_file(pkg, verify_json)
        gone = str(tmp_path / "gone" / "out.json")
        result = _run_cli("fix", "--verify", str(verify_json), "--provenance", str(pkg.prov),
                          "--skill-dir", str(pkg.skill), "-o", gone)
        assert (result.returncode, result.stdout) == (2, "")
        assert result.stderr.startswith(f"error: writing {gone} failed: FileNotFoundError: ")
        assert f"; already written: {pkg.skill / 'SKILL.md'}, " in result.stderr
        assert result.stderr.count("\n") == 1

    def test_input_errors_exit_2(self, tmp_path: Path) -> None:
        pkg = _fix_package(tmp_path)
        verify_json = tmp_path / "verify.json"
        _verify_to_file(pkg, verify_json)
        not_verify = _write_json(tmp_path / "other.json", {"status": "pass"})
        bad_inventory = _write_text(tmp_path, "inv.json", "{nope")
        no_skill = tmp_path / "empty"
        no_skill.mkdir()
        before = pkg.prov.read_bytes()
        cases = [
            (["--verify", str(not_verify), "--provenance", str(pkg.prov),
              "--skill-dir", str(pkg.skill)], "is not a verify result"),
            (["--verify", str(tmp_path / "gone.json"), "--provenance", str(pkg.prov),
              "--skill-dir", str(pkg.skill)], "verify result not found"),
            (["--verify", str(verify_json), "--provenance", str(pkg.prov),
              "--skill-dir", str(no_skill)], "has no SKILL.md"),
            (["--verify", str(verify_json), "--provenance", str(pkg.prov),
              "--skill-dir", str(pkg.skill), "--manual-inventory", str(bad_inventory)],
             "failed to read inventory"),
        ]
        for args, message in cases:
            result = _run_cli("fix", *args)
            assert result.returncode == 2, args
            assert result.stdout == "" and message in result.stderr, result.stderr
        assert pkg.prov.read_bytes() == before

    def test_manual_markers_match_hash_content(self) -> None:
        spec = importlib.util.spec_from_file_location("skf_hash_content_pin", HASH_CONTENT)
        hash_content = importlib.util.module_from_spec(spec)
        assert spec.loader is not None
        spec.loader.exec_module(hash_content)
        assert mod._MANUAL_OPEN_RE.pattern.encode() == hash_content._OPEN_RE.pattern
        assert mod._MANUAL_CLOSE_RE.pattern.encode() == hash_content._CLOSE_RE.pattern
        # `\s` as the bytes patterns read it: ASCII whitespace only
        assert mod._MANUAL_OPEN_RE.flags & re.ASCII
        assert mod._MANUAL_CLOSE_RE.flags & re.ASCII
        text = ("a <!-- [MANUAL:x] -->in<!-- [/MANUAL:y] --> <!-- [/MANUAL:x] -->"
                " <!-- [MANUAL:open] --> tail")
        (span,) = mod.manual_interiors(text)
        assert text[span[0]:span[1]] == "in<!-- [/MANUAL:y] --> "
        (block,) = hash_content.find_manual_blocks(text.encode("utf-8"))
        assert block["name"] == "x"
        # a marker spaced with U+00A0 is no marker to either
        for nbsp in ("a <!--\u00a0[MANUAL:x] -->in<!-- [/MANUAL:x] -->",
                     "a <!-- [MANUAL:x] -->in<!-- [/MANUAL:x]\u00a0-->"):
            assert mod.manual_interiors(nbsp) == []
            assert hash_content.find_manual_blocks(nbsp.encode("utf-8")) == []


# --------------------------------------------------------------------------
# fix --moves: a run's moved exports (#1191 determinism-1)
# --------------------------------------------------------------------------

MOVES_ENTRIES = [
    {"export_name": "LIMIT", "source_file": "src/lib/config.py", "source_line": 6, "extraction_method": "ast-grep"},
    {"export_name": "DEFAULT", "source_file": "src/lib/config.py", "source_line": 7, "extraction_method": "ast-grep"},
    {"export_name": "search", "source_file": "src/lib/old.py", "source_line": 5, "extraction_method": "source-read"},
]


def _manifest(*per_file: tuple) -> dict:
    """A change manifest: one per_file item per (file_path, [change, ...])."""
    return {"counts": {"exports_moved": 1}, "per_file": [
        {"file_path": path, "status": "MODIFIED", "exports_affected": list(changes)} for path, changes in per_file]}


def _move(name: str, old: int, new: int, **extra: object) -> dict:
    return dict({"name": name, "change_type": "MOVED_EXPORT", "old_line": old, "new_line": new}, **extra)


def _moves(pkg: FixPackage, moves: dict, *flags: str) -> tuple[int, dict]:
    moves_json = _write_json(pkg.root.parent / "moves.json", moves)
    result = _run_cli("fix", "--moves", str(moves_json), "--provenance", str(pkg.prov),
                      "--skill-dir", str(pkg.skill), *flags)
    assert result.returncode in (0, 1), result.stderr
    return result.returncode, json.loads(result.stdout)


class TestFixMoves:
    def test_a_chain_moves_each_citation_once_and_leaves_the_map(self, tmp_path: Path) -> None:
        # LIMIT 6 -> 7 and DEFAULT 7 -> 8 in one pass: L6 becomes L7 and L7 becomes L8, never L6 -> L8
        pkg = _fix_package(tmp_path, skill_md="`LIMIT` [AST:src/lib/config.py:L6], `DEFAULT` "
                           "[SRC:./src/lib/config.py:L7]\n", api_md="- [AST:src/lib/config.py:L7]\n",
                           entries=MOVES_ENTRIES)
        before = pkg.prov.read_bytes()
        code, out = _moves(pkg, _manifest(("src/lib/config.py", [_move("LIMIT", 6, 7), _move("DEFAULT", 7, 8)])))
        assert code == 0 and out["left_as_warn"] == [] and out["warnings"] == []
        assert (pkg.skill / "SKILL.md").read_text(encoding="utf-8") == (
            "`LIMIT` [AST:src/lib/config.py:L7], `DEFAULT` [SRC:./src/lib/config.py:L8]\n")
        assert (pkg.skill / "references" / "api.md").read_text(encoding="utf-8") == "- [AST:src/lib/config.py:L8]\n"
        assert pkg.prov.read_bytes() == before  # the map is read, never written
        assert out["files_written"] == [str(pkg.skill / "SKILL.md"), str(pkg.skill / "references" / "api.md")]
        assert [(a["kind"], a["citation"], a["fixed"], a["export_names"]) for a in out["applied"]] == [
            ("citation-line", "[AST:src/lib/config.py:L6]", "[AST:src/lib/config.py:L7]", ["LIMIT"]),
            ("citation-line", "[SRC:./src/lib/config.py:L7]", "[SRC:./src/lib/config.py:L8]", ["DEFAULT"]),
            ("citation-line", "[AST:src/lib/config.py:L7]", "[AST:src/lib/config.py:L8]", ["DEFAULT"])]
        assert out["summary"] == {"citation_prefixes_fixed": 0, "source_lines_moved": 0, "citations_moved": 3,
                                  "left_as_warn_count": 0}

    def test_a_move_across_files_rewrites_the_path_and_shifts_a_range(self, tmp_path: Path) -> None:
        pkg = _fix_package(tmp_path, skill_md="`search` [SRC:src/lib/old.py:L5-8] and [AST: src\\lib\\old.py :L5]\n",
                           api_md="", entries=MOVES_ENTRIES)
        code, out = _moves(pkg, _manifest(("src/lib/new.py", [_move("search", 5, 9, old_file="src/lib/old.py")])))
        assert code == 0, out
        # the new file as the manifest writes it, the prefix kept, both ends of the range shifted
        assert (pkg.skill / "SKILL.md").read_text(encoding="utf-8") == (
            "`search` [SRC:src/lib/new.py:L9-12] and [AST: src/lib/new.py :L9]\n")

    def test_a_file_rename_rewrites_the_path_at_the_same_line(self, tmp_path: Path) -> None:
        # a `git mv`: the export keeps its line, so only the path changes
        pkg = _fix_package(tmp_path, skill_md="`search` [SRC:src/lib/old.py:L5]\n", api_md="", entries=MOVES_ENTRIES)
        code, out = _moves(pkg, _manifest(("src/lib/new.py", [_move("search", 5, 5, old_file="src/lib/old.py")])))
        assert code == 0, out
        assert (pkg.skill / "SKILL.md").read_text(encoding="utf-8") == "`search` [SRC:src/lib/new.py:L5]\n"
        assert out["files_written"] == [str(pkg.skill / "SKILL.md")]

    def test_a_claimed_line_stays_with_a_warning(self, tmp_path: Path) -> None:
        # a function inserted at line 6 above LIMIT: merge wrote its citation at L6 before the move runs, so
        # neither L6 citation can be told apart and both stay
        pkg = _fix_package(tmp_path, skill_md="`fresh` [AST:src/lib/config.py:L6] `LIMIT` "
                           "[AST:src/lib/config.py:L6]\n", api_md="", entries=MOVES_ENTRIES)
        code, out = _moves(pkg, _manifest(("src/lib/config.py", [
            {"name": "fresh", "change_type": "NEW_EXPORT", "old_line": None, "new_line": 6},
            _move("LIMIT", 6, 7)])))
        assert code == 1 and out["applied"] == [] and out["files_written"] == []
        assert [(w["line"], w["why"], w["export_names"]) for w in out["left_as_warn"]] == [
            (1, "shared-line", ["LIMIT", "fresh"]), (1, "shared-line", ["LIMIT", "fresh"])]
        assert out["warnings"][0] == ("provenance: citation [AST:src/lib/config.py:L6] at SKILL.md:1 not moved "
                                      "(shared-line): LIMIT, fresh")
        assert len(out["warnings"]) == 2
        # one citation of the claimed line: it stays, with one warning line
        pkg = _fix_package(tmp_path / "one", skill_md="`LIMIT` [AST:src/lib/config.py:L6]\n", api_md="",
                           entries=MOVES_ENTRIES)
        code, out = _moves(pkg, _manifest(("src/lib/config.py", [
            {"name": "fresh", "change_type": "NEW_EXPORT", "old_line": None, "new_line": 6},
            _move("LIMIT", 6, 7)])))
        assert code == 1 and [w["why"] for w in out["left_as_warn"]] == ["shared-line"]
        assert out["warnings"] == ["provenance: citation [AST:src/lib/config.py:L6] at SKILL.md:1 not moved "
                                   "(shared-line): LIMIT, fresh"]
        assert (pkg.skill / "SKILL.md").read_text(encoding="utf-8") == "`LIMIT` [AST:src/lib/config.py:L6]\n"

    def test_other_claims_keep_a_citation(self, tmp_path: Path) -> None:
        # a map entry of another name at the line, a MODIFIED_EXPORT placed there, and moves to two targets
        entries = MOVES_ENTRIES + [{"export_name": "OTHER", "source_file": "src/lib/config.py", "source_line": 6}]
        pkg = _fix_package(tmp_path, skill_md="a [AST:src/lib/config.py:L6] b [AST:src/lib/config.py:L7] "
                           "c [AST:src/lib/old.py:L5]\n", api_md="", entries=entries)
        code, out = _moves(pkg, _manifest(
            ("src/lib/config.py", [_move("LIMIT", 6, 9),
                                   {"name": "mod", "change_type": "MODIFIED_EXPORT", "old_line": 2, "new_line": 7},
                                   _move("DEFAULT", 7, 8)]),
            ("src/lib/a.py", [_move("search", 5, 1, old_file="src/lib/old.py")]),
            ("src/lib/b.py", [_move("search", 5, 2, old_file="src/lib/old.py")])))
        assert code == 1 and out["applied"] == []
        assert [(w["citation"], w["export_names"]) for w in out["left_as_warn"]] == [
            ("[AST:src/lib/config.py:L6]", ["LIMIT", "OTHER"]),
            ("[AST:src/lib/config.py:L7]", ["DEFAULT", "mod"]),
            ("[AST:src/lib/old.py:L5]", ["search"])]

    def test_a_manual_block_stays(self, tmp_path: Path) -> None:
        skill_md = ("a [AST:src/lib/config.py:L6]\n<!-- [MANUAL:notes] -->\nKeep [AST:src/lib/config.py:L6].\n"
                    "<!-- [/MANUAL:notes] -->\n")
        pkg = _fix_package(tmp_path, skill_md=skill_md, api_md="", entries=MOVES_ENTRIES)
        inventory = _manual_inventory(pkg.skill, tmp_path / "inventory.json")
        code, out = _moves(pkg, _manifest(("src/lib/config.py", [_move("LIMIT", 6, 7)])),
                           "--manual-inventory", str(inventory))
        assert code == 1 and out["manual_verify"]["ok"] is True
        assert (pkg.skill / "SKILL.md").read_text(encoding="utf-8") == skill_md.replace("a [AST:src/lib/config.py:L6]",
                                                                                       "a [AST:src/lib/config.py:L7]")
        assert [(w["line"], w["why"]) for w in out["left_as_warn"]] == [(3, "inside-manual-block")]
        assert out["warnings"] == ["provenance: citation [AST:src/lib/config.py:L6] at SKILL.md:3 not moved "
                                   "(inside-manual-block): LIMIT"]

    @staticmethod
    def _file(new: object, old: object, *changes: dict, same: object = True) -> dict:
        """A MOVED item of a change manifest."""
        return {"file_path": new, "status": "MOVED", "old_path": old, "same_content": same,
                "exports_affected": list(changes)}

    def test_a_file_that_only_moved_takes_every_citation_along(self, tmp_path: Path) -> None:
        """At an export's line or not, a range, no line, either prefix, however the path is written, in every file.
        `config.py.bak`, `lib/config.py` and an `[EXT:]` citation name other things."""
        skill_md = ("[AST:src/lib/config.py:L6] [SRC:./src/lib/config.py:L99] [SRC: src\\lib\\config.py :L7-L9]\n"
                    "[SRC:src/lib/config.py] [AST:src/lib/old.py:L5]\n"
                    "[SRC:src/lib/config.py.bak:L6] [SRC:lib/config.py] [EXT:src/lib/config.py] [SRC:]\n")
        pkg = _fix_package(tmp_path, skill_md=skill_md, api_md="- [AST:src/lib/config.py:L7-8] [AST:src/lib/config.py]\n",
                           entries=MOVES_ENTRIES)
        before = pkg.prov.read_bytes()
        code, out = _moves(pkg, {"per_file": [self._file("src/core/config.py", "src/lib/config.py")]})
        assert code == 0 and out["warnings"] == [] and out["summary"]["citations_moved"] == 6
        assert (pkg.skill / "SKILL.md").read_text(encoding="utf-8") == (
            "[AST:src/core/config.py:L6] [SRC:src/core/config.py:L99] [SRC: src/core/config.py :L7-L9]\n"
            "[SRC:src/core/config.py] [AST:src/lib/old.py:L5]\n"
            "[SRC:src/lib/config.py.bak:L6] [SRC:lib/config.py] [EXT:src/lib/config.py] [SRC:]\n")
        assert (pkg.skill / "references" / "api.md").read_text(encoding="utf-8") == (
            "- [AST:src/core/config.py:L7-8] [AST:src/core/config.py]\n")
        assert [(a["fixed"], a["export_names"]) for a in out["applied"]][:4] == [
            ("[AST:src/core/config.py:L6]", ["LIMIT"]), ("[SRC:src/core/config.py:L99]", []),
            ("[SRC: src/core/config.py :L7-L9]", ["DEFAULT"]), ("[SRC:src/core/config.py]", [])]
        assert pkg.prov.read_bytes() == before

    def test_two_exports_at_one_line_move_with_their_file(self, tmp_path: Path) -> None:
        """A line several entries record is no `shared-line` here: all of them move."""
        pkg = _fix_package(tmp_path, skill_md="[AST:src/lib/util.ts:L1]\n", api_md="", entries=FIX_ENTRIES)
        code, out = _moves(pkg, {"per_file": [self._file("src/util.ts", "src/lib/util.ts")]})
        assert code == 0 and out["applied"][0]["export_names"] == ["WIDTH", "size"]
        assert (pkg.skill / "SKILL.md").read_text(encoding="utf-8") == "[AST:src/util.ts:L1]\n"

    def test_files_that_move_in_a_chain_move_each_citation_once(self, tmp_path: Path) -> None:
        """`a` to `b` and `b` to `c`, beside an export that moves inside a third file: one pass. A line of `b` where
        the update has just cited an export new to `a`'s copy may be either one's."""
        skill_md = "[SRC:a.py:L1] [SRC:b.py:L1] [SRC:b.py:L2] [SRC:a.py] [SRC:b.py] [AST:src/lib/config.py:L6]\n"
        chain = [self._file("b.py", "a.py"), self._file("c.py", "b.py"),
                 *_manifest(("src/lib/config.py", [_move("LIMIT", 6, 7)]))["per_file"]]
        pkg = _fix_package(tmp_path / "1", skill_md=skill_md, api_md="", entries=MOVES_ENTRIES)
        code, out = _moves(pkg, {"per_file": chain})
        assert code == 0 and (pkg.skill / "SKILL.md").read_text(encoding="utf-8") == (
            "[SRC:b.py:L1] [SRC:c.py:L1] [SRC:c.py:L2] [SRC:b.py] [SRC:c.py] [AST:src/lib/config.py:L7]\n")
        chain[0]["exports_affected"] = [{"name": "fresh", "change_type": "NEW_EXPORT", "new_line": 2}]
        pkg = _fix_package(tmp_path / "2", skill_md=skill_md, api_md="", entries=MOVES_ENTRIES)
        code, out = _moves(pkg, {"per_file": chain})
        assert code == 1 and out["warnings"] == [
            "provenance: citation [SRC:b.py:L2] at SKILL.md:1 not moved (shared-line): fresh"]
        assert (pkg.skill / "SKILL.md").read_text(encoding="utf-8") == (
            "[SRC:b.py:L1] [SRC:c.py:L1] [SRC:b.py:L2] [SRC:b.py] [SRC:c.py] [AST:src/lib/config.py:L7]\n")

    def test_a_moved_file_leaves_a_manual_block_and_says_so(self, tmp_path: Path) -> None:
        skill_md = ("a [AST:src/lib/config.py:L6]\n<!-- [MANUAL:notes] -->\nKeep [AST:src/lib/config.py:L6] and "
                    "[SRC:src/lib/config.py].\n<!-- [/MANUAL:notes] -->\n")
        pkg = _fix_package(tmp_path, skill_md=skill_md, api_md="", entries=MOVES_ENTRIES)
        code, out = _moves(pkg, {"per_file": [self._file("config.py", "src/lib/config.py")]})
        assert code == 1 and out["warnings"] == [
            "provenance: citation [AST:src/lib/config.py:L6] at SKILL.md:3 not moved (inside-manual-block): LIMIT",
            "provenance: citation [SRC:src/lib/config.py] at SKILL.md:3 not moved (inside-manual-block): no export named"]
        assert (pkg.skill / "SKILL.md").read_text(encoding="utf-8") == skill_md.replace(
            "a [AST:src/lib/config.py:L6]", "a [AST:config.py:L6]")

    def test_what_moves_no_citation_of_a_file(self, tmp_path: Path) -> None:
        """A pair made by likeness, a move with no old path, one to the same path, and one file at two places."""
        skill_md = "[AST:src/lib/config.py:L6] [SRC:src/lib/config.py] [SRC: ]\n"
        old = "src/lib/config.py"
        cases = [([self._file("n.py", old, same=None)], 0), ([self._file("n.py", old, same="true")], 0),
                 ([self._file("n.py", None)], 0), ([self._file("n.py", " ")], 0), ([self._file(None, old)], 0),
                 ([self._file("./src/lib/config.py", old)], 0),
                 ([self._file("n.py", old), self._file("m.py", old)], 1)]
        for number, (items, want) in enumerate(cases):
            pkg = _fix_package(tmp_path / str(number), skill_md=skill_md, api_md="", entries=MOVES_ENTRIES)
            code, out = _moves(pkg, {"per_file": items})
            assert (code, out["applied"], [w["why"] for w in out["left_as_warn"]]) == (
                want, [], ["shared-line"] * 2 * want), items
            assert (pkg.skill / "SKILL.md").read_text(encoding="utf-8") == skill_md

    def test_an_export_that_leaves_a_moved_file_goes_its_own_way(self, tmp_path: Path) -> None:
        pkg = _fix_package(tmp_path, skill_md="[AST:src/lib/config.py:L6] [AST:src/lib/config.py:L7]\n", api_md="",
                           entries=MOVES_ENTRIES)
        code, _out = _moves(pkg, {"per_file": [
            self._file("n.py", "src/lib/config.py"),
            *_manifest(("other.py", [_move("LIMIT", 6, 2, old_file="src/lib/config.py")]))["per_file"]]})
        assert code == 0
        assert (pkg.skill / "SKILL.md").read_text(encoding="utf-8") == "[AST:other.py:L2] [AST:n.py:L7]\n"

    def test_a_citation_with_no_line_is_no_line_of_another_fix(self, tmp_path: Path) -> None:
        """`fix --verify` and a moved export read lines alone: `[SRC:path]` stays, and `verify` does not count it."""
        pkg = _fix_package(tmp_path, skill_md="[AST:src/lib/config.py:L6] [SRC:src/lib/config.py]\n", api_md="",
                           entries=MOVES_ENTRIES)
        code, _out = _moves(pkg, _manifest(("src/lib/config.py", [_move("LIMIT", 6, 7)])))
        assert code == 0 and (pkg.skill / "SKILL.md").read_text(encoding="utf-8") == (
            "[AST:src/lib/config.py:L7] [SRC:src/lib/config.py]\n")
        assert len(mod.scan_skill_citations(pkg.skill)) == 1
        # an entry a map puts at line 0 has a citation with that line, not with none
        entry = {"export_name": "Z", "source_file": "src/lib/config.py", "source_line": 0}
        plan = mod.plan_fixes({"citations": [], "stale": [
            {**entry, "entry_index": 0, "reason": "line-not-definition", "definition_lines": [7]}]},
            {"entries": [entry]}, pkg.skill)
        assert plan["provenance"]["entries"][0]["source_line"] == 7 and plan["markdown"] == {}

    def test_gap_records_move_only_the_moved_in_map_records(self, tmp_path: Path) -> None:
        def record(name: str, outcome: str, citation: str, new: str | None = None, in_map: bool = True,
                   category: str = "MODIFIED_EXPORT") -> dict:
            return {"gap_id": name, "export_name": name, "gap_category": category, "verification": outcome,
                    "in_map": in_map, "provenance_citation": citation, "new_location": new}

        skill_md = ("[AST:src/lib/config.py:L6] [AST:src/lib/config.py:L7] [SRC:src/lib/old.py:L5] "
                    "[SRC:src/lib/old.py:L9]\n")
        pkg = _fix_package(tmp_path, skill_md=skill_md, api_md="", entries=MOVES_ENTRIES)
        records = {"mode": "gap-driven", "files": [], "verification": [
            # two R5 moves in a chain: a moved MOVED_EXPORT's new line is no claim
            record("LIMIT", "moved", "src/lib/config.py:6", "src/lib/config.py:7", category="MOVED_EXPORT"),
            record("DEFAULT", "moved", "src/lib/config.py:7", "src/lib/config.py:8", category="MOVED_EXPORT"),
            record("search", "verified", "src/lib/old.py:5"),  # verified: its citation stays
            # a NEW_EXPORT the map does not hold: merge wrote its citation, nothing to move
            record("fresh", "moved", "src/lib/old.py:2", "src/lib/old.py:9", in_map=False, category="NEW_EXPORT"),
        ]}
        code, out = _moves(pkg, records)
        assert code == 0, out
        assert (pkg.skill / "SKILL.md").read_text(encoding="utf-8") == (
            "[AST:src/lib/config.py:L7] [AST:src/lib/config.py:L8] [SRC:src/lib/old.py:L5] [SRC:src/lib/old.py:L9]\n")
        # a moved MODIFIED_EXPORT's new line is a claim (merge rewrote its citation there): DEFAULT stays
        records["verification"][0]["gap_category"] = "MODIFIED_EXPORT"
        pkg = _fix_package(tmp_path / "again", skill_md=skill_md, api_md="", entries=MOVES_ENTRIES)
        code, out = _moves(pkg, records)
        assert code == 1
        assert [(w["citation"], w["why"]) for w in out["left_as_warn"]] == [
            ("[AST:src/lib/config.py:L7]", "shared-line")]
        # a verified record claims its citation, a re-extracted one its new location: a move from that line stays
        for claim in (record("fresh", "verified", "src/lib/config.py:6", category="NEW_EXPORT"),
                      record("fresh", "re-extracted", "src/lib/config.py:6", "src/lib/config.py:6",
                             in_map=False, category="NEW_EXPORT")):
            pkg = _fix_package(tmp_path / claim["verification"], skill_md="`fresh` [AST:src/lib/config.py:L6] "
                               "`LIMIT` [AST:src/lib/config.py:L6]\n", api_md="", entries=MOVES_ENTRIES)
            code, out = _moves(pkg, {"mode": "gap-driven", "files": [], "verification": [
                claim, record("LIMIT", "moved", "src/lib/config.py:6", "src/lib/config.py:7",
                              category="MOVED_EXPORT")]})
            assert code == 1 and out["applied"] == [], claim["verification"]
            assert [(w["why"], w["export_names"]) for w in out["left_as_warn"]] == [
                ("shared-line", ["LIMIT", "fresh"]), ("shared-line", ["LIMIT", "fresh"])]
            assert (pkg.skill / "SKILL.md").read_text(encoding="utf-8") == (
                "`fresh` [AST:src/lib/config.py:L6] `LIMIT` [AST:src/lib/config.py:L6]\n")

    def test_the_moves_file_must_be_a_manifest_or_gap_records(self, tmp_path: Path) -> None:
        pkg = _fix_package(tmp_path, entries=MOVES_ENTRIES)
        for bad in ({"mode": "normal", "files": []}, {"stale": [], "citations": []}):
            moves_json = _write_json(tmp_path / "bad.json", bad)
            result = _run_cli("fix", "--moves", str(moves_json), "--provenance", str(pkg.prov),
                              "--skill-dir", str(pkg.skill))
            assert result.returncode == 2 and result.stdout == ""
            assert "neither a change manifest" in result.stderr

    def test_the_inputs_are_one_or_the_other(self, tmp_path: Path) -> None:
        pkg = _fix_package(tmp_path, entries=MOVES_ENTRIES)
        moves = _write_json(tmp_path / "m.json", _manifest(("src/lib/config.py", [_move("LIMIT", 6, 7)])))
        before = (pkg.skill / "SKILL.md").read_bytes()
        cases = [
            (["--verify", str(moves), "--moves", str(moves)], "not allowed with argument"),
            ([], "one of the arguments --verify --moves is required"),
            (["--moves", str(moves), "--no-line-moves"], "--no-line-moves goes with --verify"),
        ]
        for args, message in cases:
            result = _run_cli("fix", *args, "--provenance", str(pkg.prov), "--skill-dir", str(pkg.skill))
            assert result.returncode == 2 and result.stdout == "", args
            assert message in result.stderr, result.stderr
        assert (pkg.skill / "SKILL.md").read_bytes() == before

    def test_dry_run_writes_nothing(self, tmp_path: Path) -> None:
        pkg = _fix_package(tmp_path, skill_md="[AST:src/lib/config.py:L6]\n", api_md="", entries=MOVES_ENTRIES)
        code, out = _moves(pkg, _manifest(("src/lib/config.py", [_move("LIMIT", 6, 7)])), "--dry-run")
        assert code == 0 and out["files_written"] == [] and out["files_changed"] == [str(pkg.skill / "SKILL.md")]
        assert (pkg.skill / "SKILL.md").read_text(encoding="utf-8") == "[AST:src/lib/config.py:L6]\n"


# --------------------------------------------------------------------------
# relabel: the Relabel Rule (#1191 determinism-5)
# --------------------------------------------------------------------------

STATS_SCRIPT = REPO_ROOT / "skills" / "bmod-skf" / "scripts" / "skf-render-metadata-stats.py"
_stats_spec = importlib.util.spec_from_file_location("skf_render_metadata_stats_for_relabel", STATS_SCRIPT)
stats_mod = importlib.util.module_from_spec(_stats_spec)
assert _stats_spec.loader is not None
_stats_spec.loader.exec_module(stats_mod)


def _entry(name: str, method: str | None, confidence: str = "T1", kind: str | None = None,
           sig: str = "T1", source_file: str = "pkg/api.py", line: int = 5) -> dict:
    return {"export_name": name, "export_type": "function", "source_file": source_file, "source_line": line,
            "confidence": confidence, "extraction_method": method, "ast_node_type": kind,
            "signature_source": sig}


def _relabel(tmp_path: Path, entries: list, *flags: str, records: dict | None = None,
             node_kinds: list | None = None, violations: bool = True) -> tuple[int, dict, list]:
    prov = _write_json(tmp_path / "prov.json", {"entries": entries})
    args = ["relabel", "--provenance", str(prov), "--recipes", str(EXTRACTION_PATTERNS)]
    if violations:
        stats = _write_json(tmp_path / "stats.json", {"coherence": {
            "ok": False, "violations": stats_mod.check_label_agreement({"entries": entries})}})
        args += ["--violations", str(stats)]
    if node_kinds is not None:
        args += ["--node-kinds", str(_write_json(tmp_path / "verify.json", {"node_kinds": node_kinds}))]
    if records is not None:
        args += ["--records", str(_write_json(tmp_path / "records.json", records))]
    result = _run_cli(*args, *flags)
    assert result.returncode in (0, 1), result.stderr
    return result.returncode, json.loads(result.stdout), json.loads(prov.read_text(encoding="utf-8"))["entries"]


def _records_of(*records: tuple) -> dict:
    """reextract-records.json: one block per (file, name, line, method, recipe)."""
    files: dict[str, list] = {}
    for path, name, line, method, recipe in records:
        files.setdefault(path, []).append({"name": name, "location": f"{path}:{line}", "extraction_method": method,
                                           "ast_recipe": recipe})
    return {"mode": "normal", "files": [{"file_path": p, "exports": e} for p, e in files.items()]}


class TestRelabel:
    def test_labels_follow_the_method(self, tmp_path: Path) -> None:
        code, out, entries = _relabel(tmp_path, [_entry("search", "source-read", kind="function_definition",
                                                        sig="T1")])
        assert code == 0 and out["left_as_warn"] == []
        assert [(r["field"], r["from"], r["to"]) for r in out["relabeled"]] == [
            ("confidence", "T1", "T1-low"), ("signature_source", "T1", "T1-low"),
            ("ast_node_type", "function_definition", None)]
        assert (entries[0]["confidence"], entries[0]["signature_source"], entries[0]["ast_node_type"]) == (
            "T1-low", "T1-low", None)
        assert stats_mod.check_label_agreement({"entries": entries}) == []
        assert out["summary"] == {"relabeled_count": 3, "left_as_warn_count": 0}

    def test_the_map_is_written_through_the_atomic_helper(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys
    ) -> None:
        entries = [_entry("search", "source-read", sig="T1-low", kind=None)]  # confidence T1: T1-low
        prov = _write_json(tmp_path / "prov.json", {"entries": entries})
        stats = _write_json(tmp_path / "stats.json", {"coherence": {
            "ok": False, "violations": stats_mod.check_label_agreement({"entries": entries})}})
        real = mod.atomic_write
        writes: list[tuple[str, str]] = []

        def spy(helper: Path, target: Path, data: bytes) -> None:
            writes.append((helper.name, str(target)))
            real(helper, target, data)

        monkeypatch.setattr(mod, "atomic_write", spy)
        code = mod.main(["relabel", "--provenance", str(prov), "--violations", str(stats),
                         "--recipes", str(EXTRACTION_PATTERNS)])
        assert code == 0 and json.loads(capsys.readouterr().out)["files_written"] == [str(prov)]
        assert writes == [("skf-atomic-write.py", str(prov))]
        assert json.loads(prov.read_text(encoding="utf-8"))["entries"][0]["confidence"] == "T1-low"
        assert not list(tmp_path.glob("*.skf-tmp"))

    def test_an_unknown_method_takes_the_records_tool_then_its_labels(self, tmp_path: Path) -> None:
        # no record: source-read, then the labels that method needs
        code, out, entries = _relabel(tmp_path, [_entry("search", "direct-read")])
        assert code == 0
        assert [(r["field"], r["to"]) for r in out["relabeled"]] == [
            ("extraction_method", "source-read"), ("confidence", "T1-low"), ("signature_source", "T1-low")]
        # a record that says ast-grep: ast-grep, and the kind of the recipe it names
        code, out, entries = _relabel(tmp_path, [_entry("search", None)],
                                      records=_records_of(("pkg/api.py", "search", 5, "ast-grep",
                                                           "python-public-functions")))
        assert code == 0
        assert [(r["field"], r["to"]) for r in out["relabeled"]] == [
            ("extraction_method", "ast-grep"), ("ast_node_type", "function_definition")]
        assert stats_mod.check_label_agreement({"entries": entries}) == []

    def test_the_recipe_wins_over_kind_at(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
        entries = [_entry("search", "ast-grep", kind=None)]
        prov = _write_json(tmp_path / "prov.json", {"entries": entries})
        stats = _write_json(tmp_path / "stats.json", {"coherence": {
            "ok": False, "violations": stats_mod.check_label_agreement({"entries": entries})}})
        records = _write_json(tmp_path / "records.json", _records_of(
            ("pkg/api.py", "search", 5, "ast-grep", "python-public-functions")))
        monkeypatch.setattr(mod, "kinds_at", lambda *a, **k: pytest.fail("kind-at ran"))
        code = mod.main(["relabel", "--provenance", str(prov), "--violations", str(stats), "--recipes",
                         str(EXTRACTION_PATTERNS), "--records", str(records), "--source-root", str(tmp_path)])
        out = json.loads(capsys.readouterr().out)
        assert code == 0 and [(r["field"], r["to"]) for r in out["relabeled"]] == [
            ("ast_node_type", "function_definition")]
        # the map: two-space JSON, non-ASCII kept, a final newline, through the atomic helper
        text = prov.read_text(encoding="utf-8")
        assert text.endswith("}\n") and text.startswith('{\n  "entries": [\n')
        assert out["files_written"] == [str(prov)]

    def test_no_kind_at_leaves_a_warn(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        code, out, entries = _relabel(tmp_path, [_entry("search", "ast-grep", kind=None)], "--no-kind-at",
                                      "--source-root", str(tmp_path))
        assert code == 1 and out["relabeled"] == [] and out["files_written"] == []
        assert out["left_as_warn"] == [{"entry_index": 0, "export_name": "search", "source_file": "pkg/api.py",
                                        "field": "ast_node_type", "why": "kind-at-skipped"}]
        assert entries[0]["ast_node_type"] is None
        # with no --source-root, no kind is looked up either
        code, out, _ = _relabel(tmp_path, [_entry("search", "ast-grep", kind=None)])
        assert code == 1 and [w["why"] for w in out["left_as_warn"]] == ["no-source-root"]

    def test_node_kinds_take_kind_at_and_never_change_the_method(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        src = tmp_path / "src"
        (src / "pkg").mkdir(parents=True)
        (src / "pkg" / "api.py").write_bytes(b"def search():\n    pass\n")  # bytes: the same file on Windows
        entries = [_entry("search", "ast-grep", kind="ERROR", line=1), _entry("gone", "ast-grep", kind="ERROR",
                                                                             source_file="pkg/gone.py", line=1)]
        items = [{"entry_index": 0, "export_name": "search", "source_file": "pkg/api.py"},
                 {"entry_index": 1, "export_name": "gone", "source_file": "pkg/gone.py"},
                 {"entry_index": 0, "export_name": "search", "source_file": "pkg/other.py"},
                 {"entry_index": 7, "export_name": "search", "source_file": "pkg/api.py"}]
        calls: list[tuple] = []

        def fake(source, language, targets, recipes):
            calls.append((source, language, targets))
            return [{"line": line, "name": name, "status": "found", "kind": "function_definition",
                     "matches": [], "errors": []} for line, name in targets]

        monkeypatch.setattr(mod, "kinds_at", fake)
        prov = _write_json(tmp_path / "prov.json", {"entries": entries})
        verify = _write_json(tmp_path / "verify.json", {"node_kinds": items})
        code = mod.main(["relabel", "--provenance", str(prov), "--node-kinds", str(verify), "--recipes",
                         str(EXTRACTION_PATTERNS), "--source-root", str(src), "-o", str(tmp_path / "out.json")])
        out = json.loads((tmp_path / "out.json").read_text(encoding="utf-8"))
        assert code == 1
        assert calls == [(b"def search():\n    pass\n", "python", [(1, "search")])]
        assert [(r["entry_index"], r["from"], r["to"]) for r in out["relabeled"]] == [
            (0, "ERROR", "function_definition")]
        # a file kind-at cannot read, an item whose file is not its entry's, an index past the map
        assert [(w["entry_index"], w["why"]) for w in out["left_as_warn"]] == [
            (0, "entry-not-found"), (7, "entry-not-found"), (1, "kind-at-failed")]
        written = json.loads(prov.read_text(encoding="utf-8"))["entries"]
        assert [(e["ast_node_type"], e["extraction_method"]) for e in written] == [
            ("function_definition", "ast-grep"), ("ERROR", "ast-grep")]

    def test_a_kind_at_status_is_the_why(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
        src = tmp_path / "src"
        _write_text(src, "pkg/api.py", "x = 1\n")
        entries = [_entry("search", "ast-grep", kind=None, line=1)]
        prov = _write_json(tmp_path / "prov.json", {"entries": entries})
        stats = _write_json(tmp_path / "stats.json", {"coherence": {
            "ok": False, "violations": stats_mod.check_label_agreement({"entries": entries})}})
        monkeypatch.setattr(mod.shutil, "which", lambda name: None)  # no ast-grep: skipped-no-ast-grep
        code = mod.main(["relabel", "--provenance", str(prov), "--violations", str(stats),
                         "--recipes", str(EXTRACTION_PATTERNS), "--source-root", str(src)])
        out = json.loads(capsys.readouterr().out)
        assert code == 1 and [w["why"] for w in out["left_as_warn"]] == ["skipped-no-ast-grep"]
        assert json.loads(prov.read_text(encoding="utf-8"))["entries"] == entries

    def test_a_violation_on_another_entry_is_not_found(self, tmp_path: Path) -> None:
        entries = [_entry("search", "source-read")]
        prov = _write_json(tmp_path / "prov.json", {"entries": entries})
        stats = _write_json(tmp_path / "stats.json", {"coherence": {"ok": False, "violations": [
            {"field": "provenance.entries[0].confidence", "export_name": "other", "expected": "T1-low",
             "actual": "T1"},
            {"field": "stats.exports_total", "expected": 1, "actual": 2}]}})
        result = _run_cli("relabel", "--provenance", str(prov), "--violations", str(stats),
                          "--recipes", str(EXTRACTION_PATTERNS))
        out = json.loads(result.stdout)
        assert result.returncode == 1 and out["relabeled"] == []
        assert [(w["entry_index"], w["export_name"], w["field"], w["why"]) for w in out["left_as_warn"]] == [
            (0, "other", "confidence", "entry-not-found")]
        assert json.loads(prov.read_text(encoding="utf-8"))["entries"] == entries

    def test_input_errors_exit_2(self, tmp_path: Path) -> None:
        prov = _write_json(tmp_path / "prov.json", {"entries": [_entry("search", "source-read")]})
        stats = _write_json(tmp_path / "stats.json", {"coherence": {"ok": True, "violations": []}})
        not_stats = _write_json(tmp_path / "not-stats.json", {"stats": {}})
        not_verify = _write_json(tmp_path / "not-verify.json", {"stale": []})
        empty = _write_text(tmp_path, "empty.md", "# no recipes\n")
        before = prov.read_bytes()
        cases = [
            (["--recipes", str(EXTRACTION_PATTERNS)], "needs --violations, --node-kinds or both"),
            (["--violations", str(not_stats), "--recipes", str(EXTRACTION_PATTERNS)], "no coherence.violations[]"),
            (["--node-kinds", str(not_verify), "--recipes", str(EXTRACTION_PATTERNS)], "node_kinds[]"),
            (["--violations", str(stats), "--recipes", str(empty)], "no ast-grep recipe"),
            (["--violations", str(stats), "--recipes", str(tmp_path / "gone.md")], "recipes not found"),
            (["--violations", str(stats), "--recipes", str(EXTRACTION_PATTERNS), "--records",
              str(tmp_path / "gone.json")], "records not found"),
        ]
        for args, message in cases:
            result = _run_cli("relabel", "--provenance", str(prov), *args)
            assert result.returncode == 2 and result.stdout == "", args
            assert message in result.stderr, result.stderr
        assert prov.read_bytes() == before

    def test_no_atomic_helper_writes_nothing(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
        entries = [_entry("search", "source-read")]
        prov = _write_json(tmp_path / "prov.json", {"entries": entries})
        stats = _write_json(tmp_path / "stats.json", {"coherence": {
            "ok": False, "violations": stats_mod.check_label_agreement({"entries": entries})}})
        before = prov.read_bytes()
        monkeypatch.setattr(mod, "_sibling_helper", lambda filename: None)
        code = mod.main(["relabel", "--provenance", str(prov), "--violations", str(stats),
                         "--recipes", str(EXTRACTION_PATTERNS)])
        captured = capsys.readouterr()
        assert code == 2 and captured.out == "" and "skf-atomic-write.py not found" in captured.err
        assert prov.read_bytes() == before

    def test_no_stats_helper_writes_nothing(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
        # an extraction_method violation needs the stats helper's label check: without it nothing is relabeled
        entries = [_entry("search", "direct-read")]
        prov = _write_json(tmp_path / "prov.json", {"entries": entries})
        stats = _write_json(tmp_path / "stats.json", {"coherence": {
            "ok": False, "violations": stats_mod.check_label_agreement({"entries": entries})}})
        before = prov.read_bytes()

        def gone(filename: str, module_name: str):
            raise FileNotFoundError(filename)

        monkeypatch.setattr(mod, "_load_sibling_module", gone)
        code = mod.main(["relabel", "--provenance", str(prov), "--violations", str(stats),
                         "--recipes", str(EXTRACTION_PATTERNS)])
        captured = capsys.readouterr()
        assert code == 2 and captured.out == ""
        assert "skf-render-metadata-stats.py could not be loaded" in captured.err and "nothing written" in captured.err
        assert prov.read_bytes() == before

    def test_the_record_at_the_entrys_line_is_its_record(self, tmp_path: Path) -> None:
        # two records of one name in one file: each entry takes the one at its own source_line
        records = _records_of(("pkg/api.py", "search", 5, "ast-grep", "python-public-functions"),
                              ("pkg/api.py", "search", 20, "source-read", None))
        code, out, entries = _relabel(tmp_path, [_entry("search", "direct-read", line=20),
                                                 _entry("search", None, line=5)], records=records)
        assert code == 0, out
        assert [(e["source_line"], e["extraction_method"], e["confidence"], e["signature_source"],
                 e["ast_node_type"]) for e in entries] == [
            (20, "source-read", "T1-low", "T1-low", None), (5, "ast-grep", "T1", "T1", "function_definition")]
        assert stats_mod.check_label_agreement({"entries": entries}) == []
