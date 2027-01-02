"""skf-extraction-inventory.py: create-skill's extraction inventory, written, extended and read on disk.

Step 3 starts the inventory with `init` from the recipe runner's JSON and
the script/asset detector's JSON, then sends only what it produced: `patch`
(signatures), `add` (exports read by eye, warnings) and `set` (top exports,
co-imports, the authoritative-files records, a free-text intent's
mapping). Step 3c appends its T3 items and step 4 its T2 annotations
through `add`, `summary` counts it (step 3c's zero-content check reads
`items`, step 5 its `t2_future`), step 5 writes the provenance map with
`provenance` (an entry per inventory export, T1 and T1-low, the runner's
params as the map's typed strings, per language) and merges its T2, T3 and
file entries with `provenance --add-entries`, then metadata.json with
`metadata` (every field but those it decides, which it sends on stdin), and
step 7 writes extraction-rules.yaml with `rules`. A T3 item never overrides
an export the inventory already holds, and an entry added twice is kept
once. Step 3 records the run's source with `set`'s `run`, which `init`
keeps for the same skill, `summary` prints, and `provenance` and `metadata`
read when stdin leaves the source or the version out (#1144).
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "skills" / "bmod-skf" / "scripts" / "skf-extraction-inventory.py"
RUNNER = REPO / "skills" / "bmod-skf" / "scripts" / "skf-extract-public-api.py"
FETCH_TEMPORAL = REPO / "skills" / "bmod-skf" / "scripts" / "skf-fetch-temporal.py"

spec = importlib.util.spec_from_file_location("skf_extraction_inventory", SCRIPT)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

INVENTORY = {
    "skill_name": "demo",
    "extraction_mode": "source",
    "tier": "Forge",
    "files_scanned": 4,
    "exports": [
        {"export_name": "parse", "export_type": "function", "source_file": "src/a.py", "confidence": "T1",
         "ast_recipe": "py-function-defs"},
        {"export_name": "Client", "export_type": "class", "source_file": "src/b.py", "confidence": "T1-low",
         "ast_recipe": None},
    ],
    "top_exports": ["parse", "Client"],
    "scripts_inventory": [{"name": "run.sh", "source_file": "bin/run.sh"}],
    "assets_inventory": [],
}

# The fields of skf-extract-public-api.py --mode full that init reads.
RUNNER_JSON = {
    "mode": "full",
    "status": "ok",
    "recipe_set": "standard",
    "ast_grep": {"path": "/usr/bin/ast-grep", "version": "0.45.3"},
    "scope": {"include": ["src/**"], "exclude": [], "tier_a_include": None, "type": "full-library",
              "languages": ["python"], "files_from": None},
    "files_in_scope": 3,
    "files_without_recipes": {".java": 2},
    "file_issues": [{"file": "src/broken.py", "issue": "syntax-errors", "count": 1, "line": 4}],
    "head_cap": 200,
    "truncated": True,
    "recipes": [{"id": "py-function-defs", "languages": ["python"], "matches": 201, "truncated": True},
                {"id": "py-class-defs", "languages": ["python"], "matches": 1, "truncated": False}],
    "exports": [
        {"export_name": "alpha", "source_file": "src/pkg/core.py", "source_line": 1, "signature_line": "def alpha(x):",
         "citation": "[AST:src/pkg/core.py:L1]", "ast_recipe": "py-function-defs", "ast_node_type": "function_definition",
         "export_type": "function", "language": "python", "from": None, "from_file": None, "confidence": "T1",
         "extraction_method": "ast-grep"},
        {"export_name": "helper", "source_file": "src/pkg/core.py", "source_line": 9, "signature_line": "def helper():",
         "citation": "[AST:src/pkg/core.py:L9]", "ast_recipe": "py-function-defs", "ast_node_type": "function_definition",
         "export_type": "function", "language": "python", "from": None, "from_file": None, "confidence": "T1",
         "extraction_method": "ast-grep"},
    ],
    "aggregates": {"exports": 2, "by_type": {"function": 2}, "t1": 2, "t1_low": 0},
    "entry_point_diff": {"public": [], "internal": [{"name": "helper", "language": "python",
                                                     "source_file": "src/pkg/core.py", "source_line": 9}],
                         "extraction_gaps": [], "outside_scope": []},
    "counts": {"exports_public_api": 1, "exports_internal": 1, "effective_denominator": 1,
               "effective_denominator_basis": "scope.include", "denominator_files": 1},
    "arms": {"monorepo": False, "monorepo_kind": None, "specific_modules": False, "multi_subpath_exports": False},
    "errors": [{"reason": "ast-grep-timeout", "files": 5, "first_file": "src/big.py", "detail": "timed out"}],
    "warnings": ["no recipe reads java files"],
}

DETECTED_JSON = {
    "scripts_inventory": [
        {"name": "run.sh", "source_file": "bin/run.sh", "purpose": "runner", "content_hash": "sha256:aa",
         "confidence": "T1-low", "lines": 3, "size_flag": None},
        {"name": "release.sh", "source_file": "scripts/release.sh", "purpose": "release",
         "content_hash": "sha256:bb", "confidence": "T1-low", "lines": 9, "size_flag": None},
    ],
    "assets_inventory": [{"name": "a.schema.json", "source_file": "schemas/a.schema.json", "purpose": "schema",
                          "content_hash": "sha256:cc", "confidence": "T1-low", "lines": 4, "size_flag": None}],
    "scripts_skipped": False,
    "assets_skipped": False,
    "stats": {"scripts_found": 2, "assets_found": 1, "files_scanned": 40},
}


def _write(tmp_path: Path, data: dict = INVENTORY, name: str = "demo.inventory.json") -> Path:
    path = tmp_path / name
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def _run(*args: str, stdin: str = "", home: Path | None = None) -> subprocess.CompletedProcess:
    """The helper on args; with home, that folder is the user's home (where a global install's record would be)."""
    env = None if home is None else {**os.environ, "HOME": str(home), "USERPROFILE": str(home)}
    return subprocess.run([sys.executable, str(SCRIPT), *args], input=stdin, capture_output=True, text=True,
                          encoding="utf-8", timeout=60, env=env)


def _ok(proc: subprocess.CompletedProcess) -> dict:
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


# --------------------------------------------------------------------------
# summary and add
# --------------------------------------------------------------------------


def test_summary_counts_the_inventory(tmp_path):
    out = _ok(_run("summary", "--inventory", str(_write(tmp_path))))
    assert out["extraction_mode"] == "source"
    assert out["counts"] == {"files_scanned": 4, "exports": 2, "not_public": 0, "t1": 1, "t1_low": 1,
                             "by_type": {"class": 1, "function": 1}, "top_exports": 2, "co_imports": 0,
                             "scripts": 1, "assets": 0, "t2_annotations": 0, "t2_past": 0, "t2_future": 0,
                             "functions_enriched": 0, "t3_items": 0, "items": 2}


def test_t2_annotations_are_appended_once_and_counted(tmp_path):
    """Enrich displays its summary from these counts, and compile takes t2_future_count from them."""
    path = _write(tmp_path)
    notes = [{"export_name": "parse", "temporal": "T2-future", "citation": "[QMD:demo-temporal:CHANGELOG.md]"},
             {"export_name": "parse", "temporal": "T2-past", "citation": "[QMD:demo-temporal:issue-4.md]"},
             {"export_name": "Client", "temporal": "T2-past", "citation": "[QMD:demo-temporal:issue-9.md]"}]
    out = _ok(_run("add", "--inventory", str(path), "--field", "t2_annotations", stdin=json.dumps(notes)))
    assert (out["added"], out["duplicates"], out["dropped"]) == (3, 0, [])
    assert {k: out["counts"][k] for k in ("t2_annotations", "t2_past", "t2_future", "functions_enriched")} == \
        {"t2_annotations": 3, "t2_past": 2, "t2_future": 1, "functions_enriched": 2}
    # the same call again, after its output was lost, adds nothing
    again = _ok(_run("add", "--inventory", str(path), "--field", "t2_annotations", stdin=json.dumps(notes)))
    assert (again["added"], again["duplicates"], again["counts"]["t2_annotations"]) == (0, 3, 3)
    data = _load(path)
    assert data["t2_annotations"] == notes
    # every other field is left as it was
    assert {k: v for k, v in data.items() if k != "t2_annotations"} == INVENTORY


def test_a_t3_item_never_overrides_an_export(tmp_path):
    path = _write(tmp_path)
    items = [{"export_name": "parse", "citation": "[EXT:https://docs]"},
             {"export_name": "configure", "citation": "[EXT:https://docs]"},
             {"kind": "example", "citation": "[EXT:https://docs]"},
             {"kind": "example", "citation": "[EXT:https://docs]"}]
    out = _ok(_run("add", "--inventory", str(path), "--field", "t3_items", stdin=json.dumps(items)))
    assert (out["added"], out["duplicates"], out["dropped"]) == (2, 1, ["parse"])
    assert out["counts"]["items"] == 4
    names = [i.get("export_name") for i in _load(path)["t3_items"]]
    assert names == ["configure", None]


def test_an_export_read_by_eye_gets_the_by_eye_labels_once(tmp_path):
    path = _write(tmp_path)
    by_eye = [{"export_name": "gap", "export_type": "function", "source_file": "src/c.py", "source_line": 3,
               "signature": "def gap(x: int) -> str", "citation": "[SRC:src/c.py:L3]"}]
    out = _ok(_run("add", "--inventory", str(path), "--field", "exports", stdin=json.dumps(by_eye)))
    assert (out["added"], out["counts"]["exports"], out["counts"]["t1_low"]) == (1, 3, 2)
    added = _load(path)["exports"][-1]
    assert (added["confidence"], added["extraction_method"], added["ast_node_type"], added["ast_recipe"]) == \
        ("T1-low", "source-read", None, None)
    # the same export again (same name and file) is a duplicate, whatever else it says
    again = _ok(_run("add", "--inventory", str(path), "--field", "exports",
                     stdin=json.dumps([{**by_eye[0], "signature": "def gap(x)"}])))
    assert (again["added"], again["duplicates"], again["counts"]["exports"]) == (0, 1, 3)
    refused = _run("add", "--inventory", str(path), "--field", "exports", stdin='[{"source_file": "x.py"}]')
    assert refused.returncode == 1 and "export_name" in json.loads(refused.stderr)["message"]


@pytest.mark.parametrize("form", ["./src/a.py", "src\\a.py", "././src/a.py"], ids=["dot-slash", "backslash",
                                                                                   "dot-slash-twice"])
def test_an_export_read_by_eye_in_another_path_form_merges_with_the_runners(tmp_path, form):
    """#747: the file is compared and written as the runner writes it (`/` separators, no leading `./`), so an
    export the inventory holds at `src/a.py`, read again by eye as `./src/a.py` or `src\\a.py`, is no T1-low twin."""
    path = _write(tmp_path)
    read = [{"export_name": "parse", "export_type": "function", "source_file": form, "source_line": 1,
             "citation": f"[SRC:{form}:L1]"},
            {"export_name": "fresh", "export_type": "function", "source_file": form, "source_line": 9}]
    out = _ok(_run("add", "--inventory", str(path), "--field", "exports", stdin=json.dumps(read)))
    assert (out["added"], out["duplicates"], out["counts"]["exports"], out["counts"]["t1"]) == (1, 1, 3, 1)
    exports = _load(path)["exports"]
    assert [(e["export_name"], e["source_file"], e["confidence"]) for e in exports] == [
        ("parse", "src/a.py", "T1"), ("Client", "src/b.py", "T1-low"), ("fresh", "src/a.py", "T1-low")]
    # a patch sent with the same path lands on the record, as one sent with the runner's
    patches = [{"export_name": name, "source_file": form, "signature": f"def {name}()"} for name in ("parse", "fresh")]
    patched = _ok(_run("patch", "--inventory", str(path), stdin=json.dumps(patches)))
    assert (patched["patched"], patched["unmatched"], patched["ambiguous"]) == (2, [], [])
    assert [e.get("signature") for e in _load(path)["exports"]] == ["def parse()", None, "def fresh()"]
    target = tmp_path / "provenance-map.json"
    assert _provenance(path, target)["entries"] == 3


@pytest.mark.parametrize("form", ["/work/src/a.py", "C:\\work\\src\\a.py", "c:/work/src/a.py"],
                         ids=["posix", "windows", "windows-slash"])
def test_an_export_read_by_eye_at_an_absolute_path_is_refused(tmp_path, form):
    """#747: an absolute source_file never matches the runner's relative one, nor the public surface's pairs:
    `add` refuses the whole call, and its message says what to send."""
    path = _write(tmp_path)
    before = path.read_bytes()
    read = [{"export_name": "fresh", "export_type": "function", "source_file": "src/c.py", "source_line": 1},
            {"export_name": "parse", "export_type": "function", "source_file": form, "source_line": 1}]
    proc = _run("add", "--inventory", str(path), "--field", "exports", stdin=json.dumps(read))
    assert proc.returncode == 1 and not proc.stdout
    assert json.loads(proc.stderr)["message"] == (
        f"parse: source_file {form} is absolute; send it relative to the source root, with / separators, as the "
        "runner writes its files")
    assert path.read_bytes() == before


def test_the_refusal_names_every_absolute_source_file_the_call_sends(tmp_path):
    """#747: every exports entry is checked before the refusal, so one fix of the payload is enough."""
    path = _write(tmp_path)
    before = path.read_bytes()
    read = [{"export_name": "parse", "export_type": "function", "source_file": "/work/src/a.py", "source_line": 1},
            {"export_name": "fresh", "export_type": "function", "source_file": "src/c.py", "source_line": 1},
            {"export_name": "gap", "export_type": "function", "source_file": "C:\\work\\src\\c.py", "source_line": 3}]
    proc = _run("add", "--inventory", str(path), "--field", "exports", stdin=json.dumps(read))
    assert proc.returncode == 1 and not proc.stdout
    assert json.loads(proc.stderr)["message"] == (
        "parse: source_file /work/src/a.py, gap: source_file C:\\work\\src\\c.py are absolute; send them relative "
        "to the source root, with / separators, as the runner writes its files")
    assert path.read_bytes() == before
    # past ten, the message names the first ten and counts the rest
    many = [{"export_name": f"f{i}", "export_type": "function", "source_file": f"/work/src/m{i}.py", "source_line": 1}
            for i in range(12)]
    proc = _run("add", "--inventory", str(path), "--field", "exports", stdin=json.dumps(many))
    assert proc.returncode == 1 and not proc.stdout
    shown = ", ".join(f"f{i}: source_file /work/src/m{i}.py" for i in range(10))
    assert json.loads(proc.stderr)["message"] == (
        f"{shown} and 2 more are absolute; send them relative to the source root, with / separators, as the runner "
        "writes its files")
    assert path.read_bytes() == before


def test_warnings_are_strings_kept_once(tmp_path):
    path = _write(tmp_path)
    out = _ok(_run("add", "--inventory", str(path), "--field", "warnings",
                   stdin=json.dumps(["Degraded to source reading", "Degraded to source reading"])))
    assert (out["added"], out["duplicates"]) == (1, 1)
    assert _load(path)["warnings"] == ["Degraded to source reading"]
    assert _run("add", "--inventory", str(path), "--field", "warnings", stdin='[{"w": 1}]').returncode == 1


def test_an_empty_docs_only_inventory_has_no_item(tmp_path):
    """Step 3c's zero-content check halts a docs-only brief whose inventory holds no item."""
    path = tmp_path / "docs.inventory.json"
    _ok(_run("init", "--inventory", str(path), "--skill", "docs", "--mode", "docs-only", "--tier", "Quick"))
    out = _ok(_run("summary", "--inventory", str(path)))
    assert out["extraction_mode"] == "docs-only" and out["counts"]["items"] == 0
    proc = _run("add", "--inventory", str(path), "--field", "t3_items", stdin="[]")
    assert _ok(proc)["counts"]["items"] == 0


@pytest.mark.parametrize("content,needle", [
    ("not json", "cannot read the inventory"),
    ('{"top_exports": []}', "not an object with an exports list"),
    ('{"exports": [], "t3_items": {}}', "t3_items is not a list"),
], ids=["not-json", "no-exports", "field-not-a-list"])
def test_a_bad_inventory_is_refused(tmp_path, content, needle):
    path = tmp_path / "inv.json"
    path.write_text(content, encoding="utf-8")
    proc = _run("summary", "--inventory", str(path))
    assert proc.returncode == 1
    assert needle in json.loads(proc.stderr)["message"]


@pytest.mark.parametrize("command,stdin", [
    (["add", "--field", "t2_annotations"], '{"export_name": "x"}'),
    (["add", "--field", "t2_annotations"], '["x"]'),
    (["add", "--field", "t2_annotations"], "not json"),
    (["patch"], '[{"export_name": "parse", "citation": "[AST:x:L1]"}]'),
    (["set"], '{"exports": []}'),
    (["set"], '{"files_scanned": true}'),
    (["set"], '{"intent_mapping": {"scripts": {"intent": "the CLI", "kept": ["bin/none.sh"]}}}'),
], ids=["add-object", "add-list-of-strings", "add-not-json", "patch-other-field", "set-unknown-key",
        "set-wrong-type", "set-unknown-kept-file"])
def test_a_bad_payload_changes_nothing(tmp_path, command, stdin):
    path = _write(tmp_path)
    before = path.read_bytes()
    proc = _run(command[0], "--inventory", str(path), *command[1:], stdin=stdin)
    assert proc.returncode == 1
    assert path.read_bytes() == before


def test_a_missing_inventory_is_refused(tmp_path):
    proc = _run("add", "--inventory", str(tmp_path / "none.json"), "--field", "t3_items", stdin="[]")
    assert proc.returncode == 1


# --------------------------------------------------------------------------
# init: the runner's and the detector's records, never typed again
# --------------------------------------------------------------------------


def test_init_seeds_the_inventory_from_the_runner_and_the_detector(tmp_path):
    runner = _write(tmp_path, RUNNER_JSON, "demo.extraction.json")
    detected = _write(tmp_path, DETECTED_JSON, "demo.detected.json")
    path = tmp_path / "demo.inventory.json"
    path.write_text('{"exports": [{"export_name": "stale"}]}', encoding="utf-8")
    out = _ok(_run("init", "--inventory", str(path), "--skill", "demo", "--mode", "source", "--tier", "Forge+",
                   "--extraction", str(runner), "--detected", str(detected)))
    assert out["counts"]["exports"] == 2 and out["counts"]["files_scanned"] == 3
    data = _load(path)
    assert (data["skill_name"], data["extraction_mode"], data["tier"]) == ("demo", "source", "Forge+")
    # each runner record is kept as the runner wrote it; only the internal mark is added
    assert [{k: v for k, v in e.items() if k != "internal"} for e in data["exports"]] == RUNNER_JSON["exports"]
    assert [e.get("internal", False) for e in data["exports"]] == [False, True]
    for key in ("aggregates", "counts", "arms"):
        assert data[key] == RUNNER_JSON[key], key
    assert data["extraction_rules"] == {"recipe_set": "standard", "recipes": ["py-function-defs", "py-class-defs"],
                                        "scope": RUNNER_JSON["scope"], "ast_grep_version": "0.45.3"}
    assert data["warnings"] == [
        "Extraction hit the head cap: `py-function-defs` matched more than 200 exports, so some exports were read "
        "by eye or left out. Narrow `scope.include` in the brief until no recipe reaches the cap.",
        "ast-grep did not finish on 5 files from `src/big.py` (timed out): their exports are read by eye",
        "`src/broken.py` (syntax-errors): its exports are read by eye",
        "2 `.java` files in scope are in a language no recipe reads",
        "no recipe reads java files",
    ]
    assert data["scripts_inventory"] == DETECTED_JSON["scripts_inventory"]
    assert data["assets_inventory"] == DETECTED_JSON["assets_inventory"]
    for key in ("top_exports", "co_imports", "promoted_docs", "t2_annotations", "t3_items"):
        assert data[key] == [], key
    assert data["intent_mapping"] == {} and data["authoritative_files_scan"] is None
    assert data["public_surface"] is None  # a full-library run: no public surface, no export marked


@pytest.mark.parametrize("flag", ["--extraction", "--detected"])
def test_init_refuses_a_file_it_cannot_read(tmp_path, flag):
    path = tmp_path / "demo.inventory.json"
    proc = _run("init", "--inventory", str(path), "--skill", "demo", "--mode", "source", "--tier", "Forge",
                flag, str(tmp_path / "missing.json"))
    assert proc.returncode == 1 and not path.exists()


# Which ast-grep the real runs expect: package.json's test:python pin, or
# ast-grep's minimum under SKF_AST_GREP_AT_MINIMUM=1 (test/ast_grep_pin.py).
_AST_GREP_PIN_SPEC = importlib.util.spec_from_file_location("ast_grep_pin", REPO / "test" / "ast_grep_pin.py")
AST_GREP_PIN = importlib.util.module_from_spec(_AST_GREP_PIN_SPEC)
_AST_GREP_PIN_SPEC.loader.exec_module(AST_GREP_PIN)


def _pinned_ast_grep() -> bool:
    """True when the ast-grep on PATH is the version the real runs use."""
    return AST_GREP_PIN.binary() is not None


@pytest.mark.skipif(not _pinned_ast_grep(), reason="no ast-grep of the version package.json pins")
def test_init_reads_what_the_runner_writes(tmp_path):
    """The runner's real -o JSON goes through init unchanged: no field init reads is renamed."""
    src = tmp_path / "src" / "pkg"
    src.mkdir(parents=True)
    (src / "__init__.py").write_text('from .core import alpha\n\n__all__ = ["alpha"]\n', encoding="utf-8")
    (src / "core.py").write_text("def alpha(x):\n    return x\n\n\ndef helper():\n    pass\n", encoding="utf-8")
    runner_json = tmp_path / "demo.extraction.json"
    ran = subprocess.run([sys.executable, str(RUNNER), "--mode", "full", "--source-root", str(tmp_path),
                          "--language", "python", "--tier", "Forge", "-o", str(runner_json)],
                         capture_output=True, text=True, encoding="utf-8", timeout=300, check=False)
    assert ran.returncode == 0, ran.stderr
    path = tmp_path / "demo.inventory.json"
    _ok(_run("init", "--inventory", str(path), "--skill", "demo", "--mode", "source", "--tier", "Forge",
             "--extraction", str(runner_json)))
    data = _load(path)
    by_name = {e["export_name"]: e for e in data["exports"]}
    assert set(by_name) == {"alpha", "helper"}
    assert by_name["alpha"]["citation"] == "[AST:src/pkg/core.py:L1]"
    assert by_name["alpha"]["confidence"] == "T1" and "internal" not in by_name["alpha"]
    assert by_name["helper"]["internal"] is True
    assert data["files_scanned"] == 2
    assert data["extraction_rules"]["recipe_set"] == "standard" and data["extraction_rules"]["ast_grep_version"]
    assert data["counts"]["exports_public_api"] == 1


@pytest.mark.skipif(not _pinned_ast_grep(), reason="no ast-grep of the version package.json pins")
@pytest.mark.parametrize("beside", ["export const one = 1;\n", ""], ids=["beside-a-name", "alone"])
def test_what_a_listed_default_stands_for_is_no_internal_export(tmp_path, beside):
    """The runner keeps `createFoo` among its internal names, where Test Skill looks for a documented signature. Create
    Skill stores it as the default's record all the same, and leaves out what no entry point gives."""
    src = tmp_path / "lib"
    src.mkdir()
    (src / "package.json").write_text('{"name": "foo-bar", "main": "./index.js"}', encoding="utf-8")
    (src / "index.js").write_text("import createFoo from './core.js';\nexport { createFoo as default };\n" + beside,
                                  encoding="utf-8")
    (src / "core.js").write_text("export default function createFoo(options) {}\nexport function helper() {}\n",
                                 encoding="utf-8")
    ran = subprocess.run([sys.executable, str(RUNNER), "--mode", "full", "--source-root", str(src), "--tier", "Forge",
                          "-o", str(tmp_path / "x.json")], capture_output=True, text=True, encoding="utf-8",
                         timeout=300, check=False)
    assert ran.returncode == 0, ran.stderr
    assert {i["name"] for i in _load(tmp_path / "x.json")["entry_point_diff"]["internal"]} == {"createFoo", "helper"}
    _ok(_run("init", "--inventory", str(tmp_path / "i.json"), "--skill", "demo", "--mode", "source", "--tier", "Forge",
             "--extraction", str(tmp_path / "x.json")))
    marks = {e["export_name"]: e.get("internal", False) for e in _load(tmp_path / "i.json")["exports"]}
    assert marks == {"createFoo": False, "helper": True, **({"one": False} if beside else {})}


@pytest.mark.skipif(not _pinned_ast_grep(), reason="no ast-grep of the version package.json pins")
@pytest.mark.skipif(os.name == "nt", reason="the shim is a POSIX script")
def test_a_call_cut_while_it_prints_is_read_by_eye_and_merged(tmp_path):
    """#731: a shim first on PATH runs the real ast-grep, prints every match
    but `pkg/api.py`'s class and exits 1, as #722's does. The runner lists
    both files of the call in `unread`, `init`'s warning says their exports
    are read by eye, and §5's `add` of that read adds only the lost class
    (T1-low), keeping the runner's records T1."""
    cut = tmp_path / "cut.py"
    cut.write_text(f"""import json, os, subprocess, sys
real = {shutil.which("ast-grep")!r}
if sys.argv[1:2] != ["scan"]:
    os.execv(real, [real, *sys.argv[1:]])
res = subprocess.run([real, *sys.argv[1:]], capture_output=True, text=True)
for line in res.stdout.splitlines():
    match = json.loads(line)
    if (match["file"], match["ruleId"]) != ("pkg/api.py", "python-public-classes"):
        print(line)
sys.stderr.write("killed\\n")
sys.exit(1)
""", encoding="utf-8")
    shim = tmp_path / "bin" / "ast-grep"
    shim.parent.mkdir()
    shim.write_bytes(f"#!/bin/sh\nexec '{sys.executable}' '{cut}' \"$@\"\n".encode("utf-8"))
    shim.chmod(0o755)
    root = tmp_path / "src"
    (root / "pkg").mkdir(parents=True)
    (root / "pkg" / "api.py").write_text("def ping():\n    return 1\n\n\nclass Search:\n    pass\n", encoding="utf-8")
    (root / "pkg" / "other.py").write_text("def helper():\n    return 2\n", encoding="utf-8")
    runner_json = tmp_path / "demo.extraction.json"
    ran = subprocess.run([sys.executable, str(RUNNER), "--mode", "full", "--source-root", str(root),
                          "--head-cap", "0", "-o", str(runner_json)], capture_output=True, text=True,
                         encoding="utf-8", timeout=300, check=False,
                         env={**os.environ, "PATH": f"{shim.parent}{os.pathsep}{os.environ['PATH']}"})
    assert ran.returncode == 1, ran.stderr
    out = _load(runner_json)
    assert out["status"] == "incomplete"
    assert [(e["files"], e["first_file"], e["unread"]) for e in out["errors"]] == [
        (2, "pkg/api.py", ["pkg/api.py", "pkg/other.py"])]
    path = tmp_path / "demo.inventory.json"
    _ok(_run("init", "--inventory", str(path), "--skill", "demo", "--mode", "source", "--tier", "Forge",
             "--extraction", str(runner_json)))
    assert ("ast-grep did not finish on 2 files from `pkg/api.py` (exit 1: killed): their exports are read by eye"
            in _load(path)["warnings"])
    read = [{"export_name": "ping", "export_type": "function", "source_file": "pkg/api.py", "source_line": 1},
            {"export_name": "Search", "export_type": "class", "source_file": "pkg/api.py", "source_line": 5},
            {"export_name": "helper", "export_type": "function", "source_file": "pkg/other.py", "source_line": 1}]
    added = _ok(_run("add", "--inventory", str(path), "--field", "exports", stdin=json.dumps(read)))
    assert (added["added"], added["duplicates"]) == (1, 2)
    assert {(e["export_name"], e["source_file"]): e["confidence"] for e in _load(path)["exports"]} == {
        ("ping", "pkg/api.py"): "T1", ("Search", "pkg/api.py"): "T1-low", ("helper", "pkg/other.py"): "T1"}


# --------------------------------------------------------------------------
# provenance: the provenance map, written from the inventory, never typed by hand
# --------------------------------------------------------------------------

HEADER = {"source_repo": "https://github.com/o/r", "source_commit": "0123abcd", "source_ref": "v2.3.0",
          "generated_at": "2026-10-01T12:00:00Z"}


def _provenance(path: Path, target: Path, header: dict = HEADER) -> dict:
    return _ok(_run("provenance", "--inventory", str(path), "--target", str(target), stdin=json.dumps(header)))

_runner_spec = importlib.util.spec_from_file_location("skf_extract_public_api_for_inventory", RUNNER)
runner = importlib.util.module_from_spec(_runner_spec)
_runner_spec.loader.exec_module(runner)


def _t1(name: str, language: str, signature: str, export_type: str = "function", **extra) -> dict:
    """A runner export record, its params and return_type read as the runner reads them."""
    params, returns = (runner.signature_parts(signature, language, name) if export_type == "function"
                       else (None, None))
    return {"export_name": name, "export_type": export_type, "language": language, "source_file": f"src/{name}",
            "source_line": 3, "signature": signature, "params": params, "return_type": returns,
            "ast_recipe": "r", "ast_node_type": "export_statement", "confidence": "T1",
            "extraction_method": "ast-grep", **extra}


@pytest.mark.parametrize(
    ("language", "signature", "name", "params", "return_type"),
    [
        ("python", "def fetch(url: str, *, retries: int = 3, **kw) -> bytes:", "fetch",
         ["url: str", "*", "retries: int = 3", "**kw"], "bytes"),
        ("typescript", "export function getToken(userId: string, options?: TokenOptions): Token {", "getToken",
         ["userId: string", "options?: TokenOptions"], "Token"),
        ("tsx", "export const Card = ({ title }: CardProps, ref?: Ref<HTMLDivElement>) => {", "Card",
         ["{ title }: CardProps", "ref?: Ref<HTMLDivElement>"], None),
        ("javascript", "export function label(text, sep = '-', ...rest) {", "label",
         ["text", "sep = '-'", "...rest"], None),
        ("rust", "pub fn parse(&self, input: &str) -> Result<Ast, Error> {", "parse",
         ["&self", "input: &str"], "Result<Ast, Error>"),
        ("go", "func New(a, b int, opts ...Option) (*Client, error) {", "New",
         ["a: int", "b: int", "opts: ...Option"], "(*Client, error)"),
        ("python", "def split(a, b=1, /, c=2, *, d) -> None:", "split",
         ["a", "b = 1", "/", "c = 2", "*", "d"], "None"),
    ],
    ids=["python", "typescript", "tsx", "javascript", "rust", "go", "python-markers"],
)
def test_provenance_writes_each_language_as_the_maps_typed_strings(tmp_path, language, signature, name, params,
                                                                   return_type):
    """skill-sections.md's form: 'userId: string', 'options?: TokenOptions',
    and a Python def's `/` and bare `*` markers where it writes them."""
    path = _write(tmp_path, {**INVENTORY, "exports": [_t1(name, language, signature)]})
    target = tmp_path / "provenance-map.json"
    out = _provenance(path, target)
    assert (out["entries"], out["unsigned"]) == (1, [])
    assert _load(target)["entries"] == [{
        "export_name": name, "export_type": "function", "params": params, "return_type": return_type,
        "source_file": f"src/{name}", "source_line": 3, "confidence": "T1", "extraction_method": "ast-grep",
        "ast_node_type": "export_statement", "signature_source": "T1"}]


def test_provenance_writes_an_entry_for_every_inventory_export(tmp_path):
    """The map's entries[] are the inventory's exports, T1 and T1-low alike,
    each labeled by the tool that found it; a function nobody read the
    signature of is listed, and a class carries no params."""
    exports = [
        _t1("run", "python", "def run(a: int) -> str:"),
        _t1("Engine", "python", "class Engine(Base):", export_type="class"),
        _t1("cut", "python", "def cut(a: int,"),
        {**_t1("patched", "python", "def patched("), "params": ["text: str"], "return_type": "Node"},
        {"export_name": "by_eye", "export_type": "function", "source_file": "src/b.py", "source_line": 7,
         "confidence": "T1-low", "extraction_method": "source-read", "ast_node_type": None, "params": ["x"],
         "return_type": None},
        # a by-eye entry that claims T1 is labeled by its method, never the reverse
        {"export_name": "mislabeled", "export_type": "const", "source_file": "src/c.py", "confidence": "T1",
         "extraction_method": "source-read", "ast_node_type": "expression_statement"},
    ]
    path = _write(tmp_path, {**INVENTORY, "exports": exports})
    before = path.read_bytes()
    target = tmp_path / "provenance-map.json"
    out = _provenance(path, target)
    assert (out["entries"], out["unsigned"]) == (6, ["cut (src/cut)"])
    written = _load(target)
    assert [(e["export_name"], e["source_file"]) for e in written["entries"]] == [
        (e["export_name"], e["source_file"]) for e in exports]
    entries = {e["export_name"]: e for e in written["entries"]}
    assert (entries["run"]["params"], entries["run"]["return_type"]) == (["a: int"], "str")
    assert (entries["Engine"]["params"], entries["Engine"]["return_type"]) == (None, None)
    assert (entries["cut"]["params"], entries["cut"]["return_type"]) == (None, None)
    assert (entries["patched"]["params"], entries["patched"]["return_type"]) == (["text: str"], "Node")
    t1 = ("T1", "ast-grep", "export_statement", "T1")
    t1_low = ("T1-low", "source-read", None, "T1-low")
    labels = {name: (e["confidence"], e["extraction_method"], e["ast_node_type"], e["signature_source"])
              for name, e in entries.items()}
    assert labels == {"run": t1, "Engine": t1, "cut": t1, "patched": t1, "by_eye": t1_low, "mislabeled": t1_low}
    assert entries["by_eye"]["params"] == ["x"] and entries["by_eye"]["source_line"] == 7
    assert path.read_bytes() == before, "the inventory is not changed"


def test_provenance_keeps_the_mark_of_an_internal_export(tmp_path):
    """An export no entry point gives has an entry and no place in `exports[]`: with its mark in the map, the
    completeness check does not call it orphaned."""
    internal = {"internal": True}
    exports = [_t1("run", "python", "def run(a: int) -> str:"), _t1("helper", "python", "def helper():") | internal,
               _t1("Hidden", "python", "class Hidden:", export_type="class") | internal,
               _t1("odd", "python", "def odd():") | {"internal": False}]
    path, target = _write(tmp_path, {**INVENTORY, "exports": exports}), tmp_path / "provenance-map.json"
    _provenance(path, target)
    written = _load(target)
    assert {e["export_name"]: e.get("internal", "no key") for e in written["entries"]} == {
        "run": "no key", "helper": True, "Hidden": True, "odd": "no key"}
    metadata = tmp_path / "metadata.json"
    metadata.write_text(json.dumps({"exports": ["run", "odd"]}), encoding="utf-8")
    ran = subprocess.run([sys.executable, str(SCRIPT.with_name("skf-verify-provenance-completeness.py")), "verify",
                          "--metadata", str(metadata), "--provenance", str(target)],
                         capture_output=True, text=True, encoding="utf-8", timeout=60, check=False)
    result = json.loads(ran.stdout)
    assert (result["status"], result["missing"], result["orphaned"]) == ("pass", [], []), ran.stderr


def test_provenance_writes_the_maps_header(tmp_path):
    """skill-sections.md's header: stdin gives the source, the rest defaults."""
    path = _write(tmp_path)
    target = tmp_path / "provenance-map.json"
    _provenance(path, target, {"source_repo": "https://github.com/o/r", "source_commit": None})
    written = _load(target)
    assert list(written) == ["provenance_version", "signature_format", "skill_name", "skill_type", "source_repo",
                             "source_commit", "source_ref", "generated_at", "entries"]
    assert (written["provenance_version"], written["skill_name"], written["skill_type"]) == ("2.0", "demo", "single")
    # the shape of its signatures, which the structural diff reads to tell an older map (N08)
    assert written["signature_format"] == 2
    assert (written["source_commit"], written["source_ref"]) == (None, None)
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", written["generated_at"])
    _provenance(path, target)
    assert {k: _load(target)[k] for k in HEADER} == HEADER


@pytest.mark.parametrize(
    "header",
    [None, [], {"source_repo": "r"}, {**HEADER, "entries": []}],
    ids=["none", "not-an-object", "no-commit", "unknown-key"],
)
def test_provenance_refuses_a_bad_header(tmp_path, header):
    path = _write(tmp_path)
    target = tmp_path / "provenance-map.json"
    proc = _run("provenance", "--inventory", str(path), "--target", str(target),
                stdin="" if header is None else json.dumps(header))
    assert proc.returncode == 1 and not target.exists()


def test_provenance_adds_the_entries_compile_writes(tmp_path):
    """T2 and T3 entries and the file entries go through the same helper; an
    entry the map holds (an inventory export's) is never replaced."""
    path = _write(tmp_path)
    target = tmp_path / "provenance-map.json"
    _provenance(path, target)
    inventory_entries = _load(target)["entries"]
    t3 = {"export_name": "configure", "export_type": "function", "params": None, "return_type": None,
          "source_file": None, "source_line": None, "confidence": "T3", "extraction_method": "doc-fetch",
          "ast_node_type": None, "signature_source": "T3"}
    clash = {"export_name": "parse", "source_file": "src/a.py", "confidence": "T2", "signature_source": "T2"}
    script = {"file_name": "scripts/run.sh", "file_type": "script", "source_file": "bin/run.sh",
              "content_hash": "sha256:00", "confidence": "T1-low", "extraction_method": "file-copy"}
    payload = {"entries": [t3, clash], "file_entries": [script]}
    out = _ok(_run("provenance", "--inventory", str(path), "--target", str(target), "--add-entries",
                   stdin=json.dumps(payload)))
    assert (out["entries"], out["file_entries"], out["added"], out["duplicates"]) == (3, 1, 2, 1)
    written = _load(target)
    assert written["entries"] == [*inventory_entries, t3] and written["file_entries"] == [script]
    again = _ok(_run("provenance", "--inventory", str(path), "--target", str(target), "--add-entries",
                     stdin=json.dumps(payload)))
    assert (again["added"], again["duplicates"]) == (0, 3)


def test_provenance_adds_no_entry_for_an_export_off_the_surface(tmp_path):
    """The map left out an export marked `public: false`, so no duplicate check catches a T2 or T3 entry of it: the
    helper skips the entry and lists it in `not_public`."""
    path = _init_from(tmp_path, _fixture_run())
    target = tmp_path / "provenance-map.json"
    _provenance(path, target)
    off = {"export_name": "bar", "export_type": "function", "params": None, "return_type": None,
           "source_file": "pkg/a.py", "source_line": 5, "confidence": "T2", "extraction_method": "qmd_bridge",
           "ast_node_type": None, "signature_source": "T2"}
    other = {**off, "export_name": "configure", "source_file": None, "source_line": None, "confidence": "T3",
             "extraction_method": "doc-fetch", "signature_source": "T3"}
    out = _ok(_run("provenance", "--inventory", str(path), "--target", str(target), "--add-entries",
                   stdin=json.dumps({"entries": [off, other]})))
    assert (out["added"], out["duplicates"], out["not_public"]) == (1, 0, [{"name": "bar", "file": "pkg/a.py"}])
    assert [e["export_name"] for e in _load(target)["entries"]] == ["foo", "baz", "configure"]


@pytest.mark.parametrize(
    "payload",
    ["", "[]", json.dumps({"entries": [{"source_file": "x"}]}), json.dumps({"rows": []}),
     json.dumps({"file_entries": [{"file_type": "script"}]})],
    ids=["empty", "a-list", "no-export-name", "unknown-key", "no-file-name"],
)
def test_provenance_add_entries_refuses_a_bad_payload(tmp_path, payload):
    path = _write(tmp_path)
    target = tmp_path / "provenance-map.json"
    _provenance(path, target)
    before = target.read_bytes()
    proc = _run("provenance", "--inventory", str(path), "--target", str(target), "--add-entries", stdin=payload)
    assert proc.returncode == 1 and target.read_bytes() == before


def test_provenance_add_entries_needs_the_map(tmp_path):
    path = _write(tmp_path)
    proc = _run("provenance", "--inventory", str(path), "--target", str(tmp_path / "none.json"), "--add-entries",
                stdin=json.dumps({"entries": []}))
    assert proc.returncode == 1 and "provenance map" in proc.stderr


COMPILE = REPO / "skills" / "skf-create-skill" / "references" / "compile.md"


# step 3 §2a's record of the run's source, as its `set` sends it (#1144)
RUN = {"run_dir": "/proj/_bmad-output/.skf-run/skf-create-skill-a1b2c3d4", "source_ref": "v2.3.0",
       "source_commit": "89abcdef01234567", "tag_resolution": {"tag": "v2.3.0", "version": "2.3.0"},
       "source_tree": "/proj/_bmad-output/.skf-trees/demo-89abcdef", "resolved_source_path": "/ws/o/demo",
       "version": "2.3.1"}


def _compile_section(start: str, end: str) -> str:
    text = COMPILE.read_text(encoding="utf-8")
    begin = text.index(start)
    return text[begin:text.index(end, begin + len(start))]


def _payloads(section: str) -> list:
    """The SKF_JSON payload of each fenced bash block of a compile.md section."""
    return [json.loads(block.split("<<'SKF_JSON'\n")[1].split("\nSKF_JSON")[0])
            for block in re.findall(r"```bash\n(.*?)```", section, re.S) if "<<'SKF_JSON'" in block]


def test_compile_writes_the_map_through_the_helper(tmp_path):
    """compile.md §1c never types an entry the inventory holds: the helper
    writes the staged map, an unsigned function goes back through extract's
    patch, and the T2, T3 and file entries go through --add-entries. Each
    documented payload is one the helper takes, the header's commit and ref
    the inventory run's (#1144)."""
    one_c = _compile_section("### 1c. Stage the Provenance Map", "### 2. Build SKILL.md Content")
    write, add = re.findall(r"```bash\n(.*?)```", one_c, re.S)
    target = '--target "{project-root}/_bmad-output/.skf-stage/{skill-name}/provenance-map.json"'
    assert target in write and "--add-entries" not in write
    assert target in add and "--add-entries <<'SKF_JSON'" in add
    assert "never type an entry the inventory holds" in one_c and "Start `entries[]`" not in one_c
    assert "send them through that `patch` call as extract.md §5 says, and run the command above again" in one_c
    assert "it takes `source_commit` and `source_ref` from the inventory's `run`, which step 3 §2a recorded" in one_c
    payloads = _payloads(one_c)
    assert payloads[0] == {"source_repo": "<source_repo>"}
    path = _write(tmp_path, {**INVENTORY, "run": RUN})
    map_path = tmp_path / "provenance-map.json"
    _provenance(path, map_path, payloads[0])
    header = _load(map_path)
    assert (header["source_commit"], header["source_ref"]) == (RUN["source_commit"], RUN["source_ref"])
    out = _ok(_run("provenance", "--inventory", str(path), "--target", str(map_path), "--add-entries",
                   stdin=json.dumps(payloads[1])))
    assert (out["added"], out["file_entries"]) == (2, 1)


def test_compile_stages_the_map_before_it_assembles_skill_md(tmp_path):
    """#1144 architecture-2: §1c, after §1a creates the staging folder and before §2 assembles SKILL.md, stages
    the map and sends each function its `unsigned` lists back through `patch`, so SKILL.md gives that function's
    parameters and return type. §6 is a one-line stub, so every "step 5 §6" citation still resolves, and §4 reads
    the map §1c staged, with no forward reference."""
    text = COMPILE.read_text(encoding="utf-8")
    assert (text.index("### 1a. Create Staging Directory") < text.index("### 1b. Signature Fidelity Rule")
            < text.index("### 1c. Stage the Provenance Map") < text.index("### 2. Build SKILL.md Content"))
    assert "All artifacts produced in sections 1c to 7 below are written here:" in text
    six = _compile_section("### 6. Build provenance-map.json Content", "### 7. ")
    assert six.strip().splitlines() == ["### 6. Build provenance-map.json Content", "",
                                        "§1c staged the provenance map before §2 assembled SKILL.md."]
    four = _compile_section("### 4. Build metadata.json Content", "### 5. ")
    assert "(§6) first" not in four and "the `entries[]` of the `provenance-map.json` §1c staged" in four
    # #1147: the frontmatter keeps no comment the body states; §1c runs `provenance` itself
    assert "uv run {extractionInventoryHelper} provenance --inventory" in _compile_section(
        "### 1c. Stage the Provenance Map", "### 2. Build SKILL.md Content")
    # the unsigned function: listed, patched as extract §5 says, then the call again gives its signature
    one_c = _compile_section("### 1c. Stage the Provenance Map", "### 2. Build SKILL.md Content")
    f = {"export_name": "f", "export_type": "function", "source_file": "a.py", "source_line": 4,
         "confidence": "T1", "extraction_method": "ast-grep", "ast_node_type": "function_definition",
         "params": None, "return_type": None}
    path = _write(tmp_path, {**INVENTORY, "exports": [f], "run": RUN})
    map_path = tmp_path / "provenance-map.json"
    header = _payloads(one_c)[0]
    assert _provenance(path, map_path, header)["unsigned"] == ["f (a.py)"]
    sent = [{"export_name": "f", "source_file": "a.py", "signature": "def f(x: int) -> str",
             "params": [{"name": "x", "type": "int", "default": None, "optional": False}], "return_type": "str"}]
    assert _ok(_run("patch", "--inventory", str(path), stdin=json.dumps(sent)))["patched"] == 1
    again = _provenance(path, map_path, header)
    assert again["unsigned"] == []
    [entry] = _load(map_path)["entries"]
    assert (entry["params"], entry["return_type"]) == (["x: int"], "str")


def test_provenance_refuses_a_missing_inventory(tmp_path):
    proc = _run("provenance", "--inventory", str(tmp_path / "none.json"), "--target", str(tmp_path / "e.json"),
                stdin=json.dumps(HEADER))
    assert proc.returncode == 1 and not (tmp_path / "e.json").exists()


@pytest.mark.skipif(not _pinned_ast_grep(), reason="no ast-grep of the version package.json pins")
def test_provenance_reads_what_the_runner_writes(tmp_path):
    """The runner's -o JSON, through init, gives entries with the signature parts."""
    src = tmp_path / "src"
    src.mkdir(parents=True)
    (src / "api.py").write_bytes(b"def fetch(\n    url: str,\n    retries: int = 3,\n) -> bytes:\n    return b''\n")
    (src / "client.ts").write_bytes(b"export function connect(host: string, port?: number): Client {\n  return c;\n}\n")
    runner_json = tmp_path / "demo.extraction.json"
    ran = subprocess.run([sys.executable, str(RUNNER), "--mode", "full", "--source-root", str(tmp_path),
                          "--tier", "Forge", "-o", str(runner_json)],
                         capture_output=True, text=True, encoding="utf-8", timeout=300, check=False)
    assert ran.returncode == 0, ran.stderr
    path = tmp_path / "demo.inventory.json"
    _ok(_run("init", "--inventory", str(path), "--skill", "demo", "--mode", "source", "--tier", "Forge",
             "--extraction", str(runner_json)))
    target = tmp_path / "provenance-map.json"
    _provenance(path, target)
    entries = {e["export_name"]: (e["params"], e["return_type"]) for e in _load(target)["entries"]}
    assert entries == {"fetch": (["url: str", "retries: int = 3"], "bytes"),
                       "connect": (["host: string", "port?: number"], "Client")}


# --------------------------------------------------------------------------
# a public-api skill: the map, exports[] and SKILL.md keep to the public surface (#699)
# --------------------------------------------------------------------------

STATS = REPO / "skills" / "bmod-skf" / "scripts" / "skf-render-metadata-stats.py"
MANIFEST = REPO / "skills" / "bmod-skf" / "scripts" / "skf-build-change-manifest.py"
EXTRACT = REPO / "skills" / "skf-create-skill" / "references" / "extract.md"
_stats_spec = importlib.util.spec_from_file_location("skf_render_metadata_stats_for_inventory", STATS)
stats = importlib.util.module_from_spec(_stats_spec)
_stats_spec.loader.exec_module(stats)
_manifest_spec = importlib.util.spec_from_file_location("skf_build_change_manifest_for_inventory", MANIFEST)
manifest = importlib.util.module_from_spec(_manifest_spec)
_manifest_spec.loader.exec_module(manifest)
COHERENCE = REPO / "skills" / "skf-test-skill" / "scripts" / "check-metadata-coherence.py"
_coherence_spec = importlib.util.spec_from_file_location("check_metadata_coherence_for_inventory", COHERENCE)
coherence = importlib.util.module_from_spec(_coherence_spec)
_coherence_spec.loader.exec_module(coherence)


def _fixture_export(name: str, path: str, line: int) -> dict:
    return {"export_name": name, "source_file": path, "source_line": line, "signature_line": f"def {name}():",
            "signature": f"def {name}():", "params": [], "return_type": None, "citation": f"[AST:{path}:L{line}]",
            "ast_recipe": "python-public-functions", "ast_node_type": "function_definition", "export_type": "function",
            "language": "python", "from": None, "from_file": None, "confidence": "T1", "extraction_method": "ast-grep"}


def _fixture_run(scope_type: str = "public-api") -> dict:
    """The issue's fixture as the runner records it: pkg/__init__.py re-exports foo from a.py and imports the
    submodule sub (a namespace, whose member baz, users' `pkg.sub.baz`, the runner counts in its place, #703);
    a.py also defines bar, helpers.py helper and sub.py baz."""
    return {
        "mode": "full", "status": "ok", "recipe_set": "standard", "ast_grep": {"version": "0.45.3"},
        "scope": {"include": [], "exclude": [], "tier_a_include": None, "type": scope_type, "languages": ["python"]},
        "files_in_scope": 4, "files_without_recipes": {}, "file_issues": [], "head_cap": 200, "truncated": False,
        "recipes": [{"id": "python-public-functions", "languages": ["python"], "matches": 4, "truncated": False}],
        "exports": [_fixture_export("foo", "pkg/a.py", 1), _fixture_export("bar", "pkg/a.py", 5),
                    _fixture_export("helper", "pkg/helpers.py", 1), _fixture_export("baz", "pkg/sub.py", 1)],
        "aggregates": {"exports": 4, "by_type": {"function": 4}, "t1": 4, "t1_low": 0},
        "entry_points": {"status": "barrel", "by_language": {"python": "barrel"}, "files": [], "unresolved": []},
        "entry_point_diff": {
            "public": [{"name": "foo", "entry": "pkg/__init__.py", "via": "re-export", "from": ".a", "local": None,
                        "file": "pkg/a.py", "line": 1, "language": "python"},
                       {"name": "sub", "entry": "pkg/__init__.py", "via": "namespace", "from": ".", "local": None,
                        "file": "pkg/sub.py", "line": None, "language": "python",
                        "members": [{"name": "baz", "local": None, "file": "pkg/sub.py", "line": 1}]}],
            "internal": [{"name": "bar", "language": "python", "source_file": "pkg/a.py", "source_line": 5},
                         {"name": "helper", "language": "python", "source_file": "pkg/helpers.py", "source_line": 1}],
            "extraction_gaps": [], "outside_scope": []},
        "counts": {"exports_public_api": 2, "exports_internal": 2, "effective_denominator": 2,
                   "effective_denominator_basis": "all-files", "denominator_files": 4},
        "arms": {"monorepo": False, "monorepo_kind": None, "specific_modules": False, "multi_subpath_exports": False},
        "errors": [], "warnings": [],
    }


def _init_from(tmp_path: Path, extraction: dict) -> Path:
    runner_json = _write(tmp_path, extraction, "demo.extraction.json")
    path = tmp_path / "demo.inventory.json"
    _ok(_run("init", "--inventory", str(path), "--skill", "demo", "--mode", "source", "--tier", "Forge",
             "--extraction", str(runner_json)))
    return path


def _stats_of(target: Path, extraction: dict) -> dict:
    """The stats helper over the written map, with step 5 §4's payload from the runner's counts."""
    doc = _load(target)
    counts = extraction["counts"]
    derived = stats.derive_stats(doc, {"exports_public_api": counts["exports_public_api"],
                                       "exports_internal": counts["exports_internal"]})
    assert stats.coherence_compute(derived, doc)["ok"]
    return derived


def _barrel_findings(extraction: dict, entries: list[dict]) -> list[str]:
    """Test Skill's count check over the skill create writes: stats.exports_public_api (the runner's count)
    against an exports[] of the map's names; the titles of the findings it gives."""
    names = sorted({e["export_name"] for e in entries})
    result = coherence.check({"clusterA": {"exports_public_api": extraction["counts"]["exports_public_api"],
                                           "exports_length": len(names)}})
    return [f["title"] for f in result["findings"]]


def _update_marks_public(extraction: dict) -> set[tuple[str, str]]:
    """The exports update-skill's `records` keeps on a public-api skill's surface (marked true, or not marked)."""
    records, _summary = manifest.build_records(extraction, None, None, [])
    return {(r["name"], b["file_path"]) for b in records["files"] for r in b["exports"] if r.get("public") is not False}


NOT_PUBLIC_WARNING = ("Off the public surface: {n} export(s) of this public-api skill are left out of the provenance "
                      "map, SKILL.md, references/, the context snippet and metadata.json's exports[] (each is marked "
                      "`public: false` in the inventory, and `summary` lists them all): {names}")


def test_a_public_api_map_holds_only_the_public_surface(tmp_path):
    """The matrix's fixture: map and exports[] `foo` and `baz` (the member of sub, #703); exports_documented 2,
    public_api_coverage 1.0, t1 2, the names update's records keeps, and no barrel finding. Before #703 the map
    held `foo` alone (coverage 0.5, a barrel finding at 50%), and before #699 all 4 entries (2.0)."""
    extraction = _fixture_run()
    path = _init_from(tmp_path, extraction)
    data = _load(path)
    assert {e["export_name"]: e.get("public") for e in data["exports"]} == \
        {"foo": True, "bar": False, "helper": False, "baz": True}
    assert [e.get("internal", False) for e in data["exports"]] == [False, True, True, False]  # the mark stays
    assert data["public_surface"] == {
        "by_language": {"python": "barrel"},
        "public": [{"name": "foo", "language": "python", "file": "pkg/a.py", "local": None, "via": "re-export"},
                   {"name": "sub", "language": "python", "file": "pkg/sub.py", "local": None, "via": "namespace",
                    "members": [{"name": "baz", "local": None, "file": "pkg/sub.py"}]}],
        "other_definitions": [],
        "extraction_gaps": []}
    assert data["warnings"] == [NOT_PUBLIC_WARNING.format(n=2, names="bar (pkg/a.py), helper (pkg/helpers.py)")]
    summary = _ok(_run("summary", "--inventory", str(path)))
    counts = summary["counts"]
    assert (counts["exports"], counts["not_public"], counts["items"]) == (4, 2, 2)
    # the evidence report lists each one with its file, from the summary
    assert summary["not_public"] == [{"name": "bar", "file": "pkg/a.py"}, {"name": "helper", "file": "pkg/helpers.py"}]
    target = tmp_path / "provenance-map.json"
    assert _provenance(path, target)["entries"] == 2
    entries = _load(target)["entries"]
    assert [(e["export_name"], e["source_file"]) for e in entries] == [("foo", "pkg/a.py"), ("baz", "pkg/sub.py")]
    assert {(e["export_name"], e["source_file"]) for e in entries} == _update_marks_public(extraction)
    derived = _stats_of(target, extraction)
    assert (derived["stats"]["exports_documented"], derived["stats"]["public_api_coverage"]) == (2, 1.0)
    assert derived["confidence_distribution"] == {"t1": 2, "t1_low": 0, "t2": 0, "t3": 0}
    assert _barrel_findings(extraction, entries) == []


# #830: two monorepo packages that define composeStories, both in scope. Core's `./preview-api` subpath re-exports
# its own by name (the public row); react's root entry point passes react's on through `export *` (an other
# definition), beside StoryObj.
CORE_PORTABLE = "code/core/src/preview-api/portable.ts"
REACT_PORTABLE = "code/renderers/react/src/portable.ts"
STORYBOOK_TREE = {
    "code/core/package.json": '{"name": "@sb/core", "exports": {"./preview-api": "./src/preview-api/index.ts"}}\n',
    "code/core/src/preview-api/index.ts": "export { composeStories } from './portable';\n",
    CORE_PORTABLE: ("export function composeStories(csfExports: CoreExports, annotations?: CoreAnnotations) {\n"
                    "  return csfExports;\n}\n"),
    "code/renderers/react/package.json": '{"name": "@sb/react", "exports": {".": "./src/index.ts"}}\n',
    "code/renderers/react/src/index.ts": "export * from './portable';\nexport type StoryObj = { args: object };\n",
    REACT_PORTABLE: ("export function composeStories(csfExports: ReactExports, annotations?: ReactAnnotations) {\n"
                     "  return csfExports;\n}\n"),
}


@pytest.mark.skipif(not _pinned_ast_grep(), reason="no ast-grep of the version package.json pins")
def test_a_public_api_skill_keeps_every_in_scope_definition_of_a_name(tmp_path):
    """#830: on a public-api run of the two packages, react's composeStories, an other definition, is marked
    public as core's is, for create (init) and for update's records alike, as Test Skill counts it."""
    source = tmp_path / "src"
    for rel, text in STORYBOOK_TREE.items():
        (source / rel).parent.mkdir(parents=True, exist_ok=True)
        (source / rel).write_bytes(text.encode("utf-8"))
    runner_json = tmp_path / "demo.extraction.json"
    ran = subprocess.run([sys.executable, str(RUNNER), "--mode", "full", "--source-root", str(source),
                          "--include", "code/core/**", "--include", "code/renderers/react/**", "--scope-type",
                          "public-api", "--tier", "Forge", "-o", str(runner_json)],
                         capture_output=True, text=True, encoding="utf-8", timeout=600, check=False)
    assert ran.returncode == 0, ran.stderr
    extraction = _load(runner_json)
    assert [(o["name"], o["file"]) for o in extraction["entry_point_diff"]["other_definitions"]] == [
        ("composeStories", REACT_PORTABLE)]
    (tmp_path / "inventory").mkdir()
    data = _load(_init_from(tmp_path / "inventory", extraction))
    marks = {(e["export_name"], e["source_file"]): e.get("public") for e in data["exports"]}
    assert marks[("composeStories", CORE_PORTABLE)] is True
    assert marks[("composeStories", REACT_PORTABLE)] is True
    assert data["public_surface"]["other_definitions"] == [
        {"name": "composeStories", "language": "javascript", "file": REACT_PORTABLE, "local": None}]
    assert {("composeStories", CORE_PORTABLE), ("composeStories", REACT_PORTABLE)} <= _update_marks_public(extraction)


# cocoindex v1.4.0's shape: the package barrel re-exports a name its module imports from a compiled module no
# file here holds, a connector barrel a name its module imports from another package, and another connector barrel
# a name it imports across the connectors from a private module; a non-public module and an examples folder are
# in scope too.
COCO_TREE = {
    "pyproject.toml": '[project]\nname = "cocopkg"\ndynamic = ["version"]\n',
    "python/cocopkg/__init__.py": ('from ._internal.api import App, mount\n'
                                   'from ._internal.api import AlreadyDeclaredError\n\n'
                                   '__all__ = ["App", "mount", "AlreadyDeclaredError"]\n'),
    "python/cocopkg/_internal/__init__.py": "",
    "python/cocopkg/_internal/api.py": ("from ._core import AlreadyDeclaredError\n\n\n"
                                        "class App:\n    pass\n\n\n"
                                        "def mount(app):\n    return app\n\n\n"
                                        "def run_pending():\n    pass\n"),
    "python/cocopkg/connectors/valkey/__init__.py": ('from ._target import ValkeyTarget, GlideClient\n\n'
                                                     '__all__ = ["ValkeyTarget", "GlideClient"]\n'),
    "python/cocopkg/connectors/valkey/_target.py": ("from glide import GlideClient\n\n\n"
                                                    "class ValkeyTarget:\n    pass\n\n\n"
                                                    "def build_client():\n    pass\n"),
    "python/cocopkg/connectors/google_drive/__init__.py": ('from ._source import DriveSource\n\n'
                                                           '__all__ = ["DriveSource"]\n'),
    "python/cocopkg/connectors/google_drive/_source.py": "class DriveSource:\n    pass\n",
    "python/cocopkg/connectors/google_drive/_oauth.py": "class SignInError(Exception):\n    pass\n",
    # cocoindex's own form: an __all__ built from its submodules' and a literal part (1377 review M1)
    "python/cocopkg/connectors/google_docs/__init__.py": (
        'from . import _reader\n'
        'from ._reader import *\n'
        'from cocopkg.connectors.google_drive._oauth import SignInError as SignInError\n\n'
        '__all__ = (\n    _reader.__all__\n    + ["SignInError"]\n)\n'),
    "python/cocopkg/connectors/google_docs/_reader.py": ('__all__ = ["DocsReader"]\n\n\n'
                                                         "class DocsReader:\n    pass\n\n\n"
                                                         "def parse_blocks():\n    pass\n"),
    "python/cocopkg/cli.py": "def main():\n    pass\n",
    "examples/text_embedding/main.py": "class DocEmbedding:\n    pass\n\n\ndef main():\n    pass\n",
}


@pytest.mark.skipif(not _pinned_ast_grep(), reason="no ast-grep of the version package.json pins")
def test_a_cocoindex_shaped_package_marks_what_its_barrels_reach(tmp_path):
    """cocoindex v1.4.0: three names its barrels re-export do not resolve to a file here. Before, the whole surface
    was dropped: create's init marked nothing and its map took all 12 exports, examples and internals included,
    and update's records did the same. Now the 6 the barrels reach are public, the other 6 are left out, and one
    warning names the 3 untraced names. google_docs builds its __all__ from its submodule's and a literal part,
    as cocoindex does: DocsReader, which only the submodule's part names, is public too."""
    source = tmp_path / "src"
    for rel, text in COCO_TREE.items():
        (source / rel).parent.mkdir(parents=True, exist_ok=True)
        (source / rel).write_bytes(text.encode("utf-8"))
    (source / "python/cocopkg/_internal/_core.abi3.so").write_bytes(b"\x7fELF\x02\x01\x01\x00")  # compiled
    runner_json = tmp_path / "demo.extraction.json"
    ran = subprocess.run([sys.executable, str(RUNNER), "--mode", "full", "--source-root", str(source),
                          "--include", "python/cocopkg/**", "--include", "examples/**", "--scope-type",
                          "public-api", "--tier", "Forge", "-o", str(runner_json)],
                         capture_output=True, text=True, encoding="utf-8", timeout=600, check=False)
    assert ran.returncode == 0, ran.stderr
    extraction = _load(runner_json)
    entry = "python/cocopkg/__init__.py"
    docs = "python/cocopkg/connectors/google_docs/__init__.py"
    valkey = "python/cocopkg/connectors/valkey/__init__.py"
    assert extraction["entry_points"]["unresolved"] == [
        {"entry": entry, "name": "AlreadyDeclaredError", "from": "._internal.api", "file": entry},
        {"entry": docs, "name": "SignInError", "from": "cocopkg.connectors.google_drive._oauth", "file": docs},
        {"entry": valkey, "name": "GlideClient", "from": "._target", "file": valkey}]
    (tmp_path / "inventory").mkdir()
    path = _init_from(tmp_path / "inventory", extraction)
    data = _load(path)
    public = {"App": "_internal/api.py", "mount": "_internal/api.py",
              "DocsReader": "connectors/google_docs/_reader.py", "SignInError": "connectors/google_drive/_oauth.py",
              "DriveSource": "connectors/google_drive/_source.py", "ValkeyTarget": "connectors/valkey/_target.py"}
    off = {("run_pending", "python/cocopkg/_internal/api.py"), ("main", "python/cocopkg/cli.py"),
           ("build_client", "python/cocopkg/connectors/valkey/_target.py"),
           ("parse_blocks", "python/cocopkg/connectors/google_docs/_reader.py"),
           ("DocEmbedding", "examples/text_embedding/main.py"), ("main", "examples/text_embedding/main.py")}
    marks = {(e["export_name"], e["source_file"]): e.get("public") for e in data["exports"]}
    assert marks == {**{(name, f"python/cocopkg/{rel}"): True for name, rel in public.items()},
                     **dict.fromkeys(off, False)}
    assert not any(w.startswith("The public surface") for w in data["warnings"])
    [untraced] = [w for w in data["warnings"] if w.startswith("Not traced to a file here: 3 public name(s) ")]
    for name in ("AlreadyDeclaredError", "SignInError", "GlideClient"):
        assert f"{name} (" in untraced
    assert _provenance(path, tmp_path / "provenance-map.json")["entries"] == 6
    assert _update_marks_public(extraction) == {(name, f"python/cocopkg/{rel}") for name, rel in public.items()}


def test_an_aliased_other_definition_is_public_by_its_local_name(tmp_path):
    """#830 review 2: react's root entry point re-exports `composeReact as composeStories`, an other definition
    of the name core's entry point holds: init marks composeReact public at react's file by its `local` name,
    and leaves react's helper off the surface."""
    def export(name: str, path: str, line: int) -> dict:
        return {**_fixture_export(name, path, line), "language": "typescript", "ast_recipe": "js-exported-functions"}

    extraction = {**_fixture_run(), "exports": [export("composeStories", CORE_PORTABLE, 1),
                                                export("composeReact", REACT_PORTABLE, 4),
                                                export("helper", REACT_PORTABLE, 9)],
                  "entry_points": {"status": "barrel", "by_language": {"javascript": "barrel"}, "files": [],
                                   "unresolved": []},
                  "entry_point_diff": {
                      "public": [{"name": "composeStories", "entry": "code/core/src/preview-api/index.ts",
                                  "via": "re-export", "local": None, "file": CORE_PORTABLE, "language": "javascript"}],
                      "other_definitions": [{"name": "composeStories", "entry": "code/renderers/react/src/index.ts",
                                             "via": "re-export", "local": "composeReact", "file": REACT_PORTABLE,
                                             "language": "javascript"}],
                      "internal": [], "extraction_gaps": [], "outside_scope": []}}
    data = _load(_init_from(tmp_path, extraction))
    assert {(e["export_name"], e["source_file"]): e.get("public") for e in data["exports"]} == {
        ("composeStories", CORE_PORTABLE): True, ("composeReact", REACT_PORTABLE): True,
        ("helper", REACT_PORTABLE): False}


def test_another_scope_type_maps_every_export_as_before(tmp_path):
    extraction = _fixture_run("full-library")
    path = _init_from(tmp_path, extraction)
    data = _load(path)
    assert all("public" not in e for e in data["exports"])
    assert data["public_surface"] is None and data["warnings"] == []
    target = tmp_path / "provenance-map.json"
    assert _provenance(path, target)["entries"] == 4
    assert _stats_of(target, extraction)["stats"]["public_api_coverage"] == 2.0


def _break(extraction: dict, change: str) -> None:
    if change == "no-entry-point-diff":
        extraction["entry_point_diff"] = None  # a no-ast-grep run: the runner diffed nothing
    if change == "incomplete":
        extraction["status"] = "incomplete"
    if change == "errors":
        extraction["errors"] = [{"reason": "ast-grep-timeout", "files": 1, "first_file": "pkg/a.py", "detail": "x"}]
    if change == "unresolved":
        # a star import of a module no file here holds: which names it passes on is unknown
        extraction["entry_points"]["unresolved"] = [{"entry": "pkg/__init__.py", "name": "*", "from": ".gone",
                                                     "file": "pkg/__init__.py"}]


HIDDEN_WHY = ("an entry point passes on names from a module the runner could not trace, so which names it gives is "
              "unknown (entry_points.unresolved: {})")


@pytest.mark.parametrize("change, why", [
    ("no-entry-point-diff", "the recipe runner gave no entry-point diff (Quick tier, or a run that could not read "
                            "the tree)"),
    ("incomplete", "the recipe runner's run is incomplete"),
    ("errors", "the recipe runner's run is incomplete"),
    ("unresolved", HIDDEN_WHY.format("* (pkg/__init__.py, from .gone)")),
])
def test_a_surface_the_rule_cannot_read_keeps_every_export_with_one_warning(tmp_path, change, why):
    extraction = _fixture_run()
    _break(extraction, change)
    path = _init_from(tmp_path, extraction)
    data = _load(path)
    assert all("public" not in e for e in data["exports"]) and data["public_surface"] is None
    expected = (f"The public surface of this public-api skill could not be applied ({why}): no export is marked "
                "`public: false`, so every export found is documented")
    assert [w for w in data["warnings"] if w.startswith("The public surface")] == [expected]
    assert not any(w.startswith("Off the public surface") for w in data["warnings"])
    assert _provenance(path, tmp_path / "provenance-map.json")["entries"] == 4
    # an export read by eye later is not marked either
    out = _ok(_run("add", "--inventory", str(path), "--field", "exports",
                   stdin=json.dumps([{"export_name": "qux", "export_type": "function", "source_file": "pkg/q.py"}])))
    assert out["counts"]["not_public"] == 0 and "public" not in _load(path)["exports"][-1]


@pytest.mark.parametrize("item, namespace, named", [
    ({"package": "pkg", "subpath": "./extra", "targets": ["./dist/extra.js"]}, None,
     "pkg subpath ./extra"),  # a package entry point no file answers
    ({"entry": "pkg/__init__.py", "name": "*", "from": "._core", "file": "pkg/__init__.py"}, None,
     "* (pkg/__init__.py, from ._core)"),  # a star import
    ({"entry": "src/lib.rs", "name": "inner", "from": "crate::outer::inner", "file": "src/outer.rs"}, None,
     "inner (src/lib.rs, from crate::outer::inner)"),  # a Rust `pub mod` no file of its own holds
    ({"entry": "pkg/__init__.py", "name": "gen", "from": "./gen", "file": "pkg/__init__.py"}, "gen",
     "gen (pkg/__init__.py, from ./gen)"),  # a namespace whose module the trace could not read
    # 1377 review: the runner marks it on the item, which counts when another entry point holds the name, so no
    # `public` row is the namespace's
    ({"entry": "pkg/__init__.py", "name": "foo", "from": "@s/c/deep", "file": "pkg/__init__.py", "via": "namespace"},
     None, "foo (pkg/__init__.py, from @s/c/deep)"),
], ids=["package-subpath", "star", "rust-module", "unread-namespace", "namespace-on-the-item"])
def test_an_unresolved_item_that_hides_names_keeps_every_export(tmp_path, item, namespace, named):
    """Where the names an unresolved item passes on are unknown, an export reachable through it cannot be told from
    an internal one: nothing is marked, as before, and the warning names the item."""
    extraction = _fixture_run()
    extraction["entry_points"]["unresolved"] = [item]
    if namespace:
        extraction["entry_point_diff"]["public"].append(
            {"name": namespace, "entry": "pkg/__init__.py", "via": "namespace", "from": "./gen", "local": None,
             "file": None, "line": None, "language": "python", "members": None})
    data = _load(_init_from(tmp_path, extraction))
    assert all("public" not in e for e in data["exports"]) and data["public_surface"] is None
    assert [w for w in data["warnings"] if w.startswith("The public surface")] == [
        f"The public surface of this public-api skill could not be applied ({HIDDEN_WHY.format(named)}): no export "
        "is marked `public: false`, so every export found is documented"]


def test_an_unresolved_name_blocks_nothing_else(tmp_path):
    """cocoindex v1.4.0: an entry point re-exports names from a compiled module, another package and a module the
    trace does not follow. Each stays public, every other export is marked by the surface, and one warning names
    them; before, the whole surface was dropped and every export documented."""
    extraction = _fixture_run()
    extraction["exports"].append(_fixture_export("SignInError", "pkg/_oauth.py", 3))
    extraction["entry_points"]["unresolved"] = [
        {"entry": "pkg/__init__.py", "name": "GPUPool", "from": "._core", "file": "pkg/__init__.py"},
        {"entry": "pkg/__init__.py", "name": "GlideClient", "from": "glide", "file": "pkg/__init__.py"},
        {"entry": "pkg/__init__.py", "name": "SignInError", "from": "pkg.drive._oauth", "file": "pkg/__init__.py"}]
    extraction["entry_point_diff"]["public"] += [
        {"name": name, "entry": "pkg/__init__.py", "via": "re-export", "from": source, "local": None, "file": None,
         "line": None, "language": "python"}
        for name, source in (("GPUPool", "._core"), ("GlideClient", "glide"), ("SignInError", "pkg.drive._oauth"))]
    data = _load(_init_from(tmp_path, extraction))
    assert {(e["export_name"], e["source_file"]): e.get("public") for e in data["exports"]} == {
        ("foo", "pkg/a.py"): True, ("bar", "pkg/a.py"): False, ("helper", "pkg/helpers.py"): False,
        ("baz", "pkg/sub.py"): True, ("SignInError", "pkg/_oauth.py"): True}
    assert data["public_surface"] is not None
    assert not any(w.startswith("The public surface") for w in data["warnings"])
    [untraced] = [w for w in data["warnings"] if w.startswith("Not traced to a file here: ")]
    assert untraced == (
        "Not traced to a file here: 3 public name(s) an entry point re-exports from a module no file here holds (a "
        "compiled module, another package, or a module the runner does not follow from that entry point): GPUPool "
        "(pkg/__init__.py, from ._core), GlideClient (pkg/__init__.py, from glide), SignInError (pkg/__init__.py, "
        "from pkg.drive._oauth). Each stays public (an export of its name is marked public where the runner gives "
        "it no file), and every other export is marked by the public surface as usual")
    assert sum(w.startswith("Off the public surface: 2 export(s)") for w in data["warnings"]) == 1
    # update-skill's records keeps to the same surface
    assert _update_marks_public(extraction) == {("foo", "pkg/a.py"), ("baz", "pkg/sub.py"),
                                                ("SignInError", "pkg/_oauth.py")}


def test_an_untraced_alias_keeps_its_definition_public(tmp_path):
    """1377 review: `from pkg.drive._oauth import SignInError as AuthError`, untraced. The definition, recorded
    under its own name, stays public as the warning says, not only an export named AuthError."""
    extraction = _fixture_run()
    extraction["exports"].append(_fixture_export("SignInError", "pkg/_oauth.py", 3))
    extraction["entry_points"]["unresolved"] = [
        {"entry": "pkg/__init__.py", "name": "AuthError", "from": "pkg.drive._oauth", "file": "pkg/__init__.py"}]
    extraction["entry_point_diff"]["public"].append(
        {"name": "AuthError", "entry": "pkg/__init__.py", "via": "re-export", "from": "pkg.drive._oauth",
         "local": "SignInError", "file": None, "line": None, "language": "python"})
    path = _init_from(tmp_path, extraction)
    marks = {(e["export_name"], e["source_file"]): e.get("public") for e in _load(path)["exports"]}
    assert marks[("SignInError", "pkg/_oauth.py")] is True
    assert _update_marks_public(extraction) == {("foo", "pkg/a.py"), ("baz", "pkg/sub.py"),
                                                ("SignInError", "pkg/_oauth.py")}
    # an export read by eye later under either name is marked the same way, from the surface the inventory keeps
    out = _ok(_run("add", "--inventory", str(path), "--field", "exports", stdin=json.dumps([
        {"export_name": "SignInError", "export_type": "class", "source_file": "pkg/other.py"},
        {"export_name": "AuthError", "export_type": "class", "source_file": "pkg/other.py"}])))
    assert out["counts"]["not_public"] == 2  # bar and helper, as before the two were added
    assert [(e["export_name"], e["public"]) for e in _load(path)["exports"][-2:]] == [("SignInError", True),
                                                                                    ("AuthError", True)]


def test_the_untraced_warning_names_ten_then_how_many_more(tmp_path):
    extraction = _fixture_run()
    extraction["entry_points"]["unresolved"] = [
        {"entry": "pkg/__init__.py", "name": f"N{i}", "from": "._core", "file": "pkg/__init__.py"} for i in range(12)]
    data = _load(_init_from(tmp_path, extraction))
    [untraced] = [w for w in data["warnings"] if w.startswith("Not traced to a file here: ")]
    assert untraced.startswith("Not traced to a file here: 12 public name(s) ")
    assert "N9 (pkg/__init__.py, from ._core) and 2 more. Each stays public" in untraced and "N10 " not in untraced


def test_an_export_read_by_eye_is_marked_by_the_same_rule(tmp_path):
    """Update marks every record it seeds; create marks each export add sends after init the same way: a runner gap
    read by eye is public, a name the surface does not hold is not, whatever the payload says."""
    extraction = _fixture_run()
    extraction["entry_point_diff"]["extraction_gaps"] = [
        {"name": "Drop", "language": "python", "entry": "pkg/__init__.py", "file": "pkg/types.py", "line": 3}]
    path = _init_from(tmp_path, extraction)
    by_eye = [{"export_name": "Drop", "export_type": "sentinel", "source_file": "pkg/types.py", "source_line": 3},
              {"export_name": "__version__", "export_type": "const", "source_file": "pkg/__init__.py",
               "source_line": 2, "public": True},
              {"export_name": "notes", "export_type": "const", "source_file": "README.md", "public": False}]
    out = _ok(_run("add", "--inventory", str(path), "--field", "exports", stdin=json.dumps(by_eye)))
    assert (out["added"], out["counts"]["exports"], out["counts"]["not_public"]) == (3, 7, 3)
    data = _load(path)
    # a file of no barrel family gets no mark, and the payload's own `public` is never kept
    assert {e["export_name"]: e.get("public") for e in data["exports"][4:]} == \
        {"Drop": True, "__version__": False, "notes": None}
    # the one warning is written again, in its place, after the warnings that came before it
    _ok(_run("add", "--inventory", str(path), "--field", "warnings", stdin='["a file could not be read"]'))
    _ok(_run("add", "--inventory", str(path), "--field", "exports",
             stdin=json.dumps([{"export_name": "late", "export_type": "function", "source_file": "pkg/a.py"}])))
    assert _load(path)["warnings"] == [
        NOT_PUBLIC_WARNING.format(n=4, names="bar (pkg/a.py), helper (pkg/helpers.py), __version__ (pkg/__init__.py), "
                                             "late (pkg/a.py)"),
        "a file could not be read"]
    target = tmp_path / "provenance-map.json"
    _provenance(path, target)
    assert [e["export_name"] for e in _load(target)["entries"]] == ["foo", "baz", "Drop", "notes"]
    # update's records marks the same two by-eye records, from step 2's export details
    details = {"exports": [dict(e, source_line=1) for e in by_eye[:2]]}
    records, _ = manifest.build_records(extraction, details, None, [])
    assert {r["name"]: r.get("public") for b in records["files"] for r in b["exports"]
            if r["name"] in ("Drop", "__version__")} == {"Drop": True, "__version__": False}


def test_an_export_read_by_eye_keeps_no_mark_outside_a_public_api_run(tmp_path):
    path = _write(tmp_path)  # an inventory with no public_surface: every scope type but public-api
    out = _ok(_run("add", "--inventory", str(path), "--field", "exports",
                   stdin=json.dumps([{"export_name": "gap", "export_type": "function", "source_file": "src/c.py",
                                      "public": False}])))
    assert out["counts"]["not_public"] == 0 and "public" not in _load(path)["exports"][-1]
    assert "warnings" not in _load(path)
    target = tmp_path / "provenance-map.json"
    assert _provenance(path, target)["entries"] == 3


def test_a_function_off_the_surface_is_not_listed_unsigned(tmp_path):
    extraction = _fixture_run()
    for record in extraction["exports"]:
        record["params"] = None  # nobody read a signature
    path = _init_from(tmp_path, extraction)
    out = _provenance(path, tmp_path / "provenance-map.json")
    assert (out["entries"], out["unsigned"]) == (2, ["foo (pkg/a.py)", "baz (pkg/sub.py)"])


def test_a_t2_annotation_of_an_export_off_the_surface_is_not_counted(tmp_path):
    """The evidence report's t2_future_count and the migration section read these counts: an annotation of a name
    every export of which is off the surface counts in none of them; one of a name also on the surface counts."""
    extraction = _fixture_run()
    extraction["exports"].append(_fixture_export("foo", "pkg/helpers.py", 9))  # a second foo, off the surface
    path = _init_from(tmp_path, extraction)
    notes = [{"export_name": "bar", "temporal": "T2-future", "citation": "[QMD:demo-temporal:CHANGELOG.md]"},
             {"export_name": "foo", "temporal": "T2-past", "citation": "[QMD:demo-temporal:issue-4.md]"},
             {"export_name": "foo", "temporal": "T2-future", "citation": "[QMD:demo-temporal:issue-9.md]"},
             {"temporal": "T2-past", "citation": "[QMD:demo-temporal:issue-12.md]"}]
    out = _ok(_run("add", "--inventory", str(path), "--field", "t2_annotations", stdin=json.dumps(notes)))
    assert out["added"] == 4 and len(_load(path)["t2_annotations"]) == 4
    assert {k: out["counts"][k] for k in ("t2_annotations", "t2_past", "t2_future", "functions_enriched")} == \
        {"t2_annotations": 3, "t2_past": 2, "t2_future": 1, "functions_enriched": 1}


def test_top_exports_keep_no_name_off_the_surface(tmp_path):
    """Step 3b's temporal fetch and the Key API Summary read top_exports: a name every export of which is off the
    surface is dropped, as add drops a T3 item named after a held export."""
    path = _init_from(tmp_path, _fixture_run())
    out = _ok(_run("set", "--inventory", str(path), stdin=json.dumps({"top_exports": ["foo", "bar", "helper", "other"]})))
    assert (out["set"], out["dropped"]) == (["top_exports"], ["bar", "helper"])
    assert _load(path)["top_exports"] == ["foo", "other"]
    plain = _ok(_run("set", "--inventory", str(_write(tmp_path)), stdin='{"top_exports": ["parse", "Client"]}'))
    assert plain["dropped"] == [] and plain["counts"]["top_exports"] == 2


def test_the_not_public_warning_names_ten_and_counts_the_rest(tmp_path):
    extraction = _fixture_run()
    names = [f"internal_{i:02d}" for i in range(12)]
    extraction["exports"] = [_fixture_export("foo", "pkg/a.py", 1)] + [
        _fixture_export(name, "pkg/helpers.py", i + 1) for i, name in enumerate(names)]
    data = _load(_init_from(tmp_path, extraction))
    shown = ", ".join(f"{name} (pkg/helpers.py)" for name in names[:10])
    assert data["warnings"] == [NOT_PUBLIC_WARNING.format(n=12, names=shown) + " and 2 more"]


def test_gate_2_sees_an_empty_map_when_every_export_is_off_the_surface(tmp_path):
    """extract.md §6's zero-export check reads `not_public` beside `exports`."""
    extraction = _fixture_run()
    extraction["exports"] = extraction["exports"][1:3]  # foo and baz are not found: only the internals
    counts = _ok(_run("summary", "--inventory", str(_init_from(tmp_path, extraction))))["counts"]
    assert (counts["exports"], counts["not_public"], counts["items"]) == (2, 2, 0)
    six = EXTRACT.read_text(encoding="utf-8")
    six = six[six.index("### 6. Present Extraction Summary"):six.index("### 7. ")]
    assert "the §5 summary counts no export the provenance map will hold (its `exports` is 0, or equals its " \
           "`not_public`)" in six
    zero = next(line for line in (REPO / "skills" / "skf-create-skill" / "references" / "fetch-docs.md")
                .read_text(encoding="utf-8").splitlines() if line.startswith('- **`source_type: "source"`, `counts.exports`'))
    assert "`counts.exports` is 0 (or equals `counts.not_public`)" in zero


@pytest.mark.skipif(not _pinned_ast_grep(), reason="no ast-grep of the version package.json pins")
@pytest.mark.parametrize("scope_type, sub, mapped, coverage", [
    ("public-api", "def baz():\n    return 4\n", [("foo", "pkg/a.py"), ("baz", "pkg/sub.py")], 1.0),
    ("public-api", "def baz():\n    return 4\n\n\ndef qux():\n    return 5\n",
     [("foo", "pkg/a.py"), ("baz", "pkg/sub.py"), ("qux", "pkg/sub.py")], 1.0),
    ("full-library", "def baz():\n    return 4\n",
     [("foo", "pkg/a.py"), ("bar", "pkg/a.py"), ("helper", "pkg/helpers.py"), ("baz", "pkg/sub.py")], 2.0),
], ids=["public-api", "public-api-qux", "full-library"])
def test_the_fixture_through_the_runner(tmp_path, scope_type, sub, mapped, coverage):
    """The issue's fixture from the runner's real JSON: init, provenance and the stats helper, and for public-api
    the names update's records keeps from the same records, through the same public_surface (#703: create and
    update both mark sub's baz, and qux, public, and the runner counts them in place of sub)."""
    pkg = tmp_path / "src" / "pkg"
    pkg.mkdir(parents=True)
    for name, text in (("__init__.py", "from .a import foo\nfrom . import sub\n"),
                       ("a.py", "def foo():\n    return 1\n\n\ndef bar():\n    return 2\n"),
                       ("helpers.py", "def helper():\n    return 3\n"), ("sub.py", sub)):
        (pkg / name).write_bytes(text.encode("utf-8"))
    runner_json = tmp_path / "demo.extraction.json"
    ran = subprocess.run([sys.executable, str(RUNNER), "--mode", "full", "--source-root", str(tmp_path / "src"),
                          "--scope-type", scope_type, "--tier", "Forge", "-o", str(runner_json)],
                         capture_output=True, text=True, encoding="utf-8", timeout=300, check=False)
    assert ran.returncode == 0, ran.stderr
    extraction = _load(runner_json)
    members = len(mapped) - 1 if scope_type == "public-api" else 1
    assert extraction["counts"]["exports_public_api"] == 1 + members  # foo and sub's members
    path = tmp_path / "demo.inventory.json"
    _ok(_run("init", "--inventory", str(path), "--skill", "demo", "--mode", "source", "--tier", "Forge",
             "--extraction", str(runner_json)))
    target = tmp_path / "provenance-map.json"
    _provenance(path, target)
    entries = sorted((e["export_name"], e["source_file"]) for e in _load(target)["entries"])
    assert entries == sorted(mapped)
    if scope_type == "public-api":
        assert set(entries) == _update_marks_public(extraction)
    derived = _stats_of(target, extraction)
    assert (derived["stats"]["exports_documented"], derived["stats"]["public_api_coverage"]) == (len(mapped), coverage)
    assert derived["confidence_distribution"]["t1"] == len(mapped)
    if scope_type == "public-api":
        assert _barrel_findings(extraction, _load(target)["entries"]) == []


def _namespace_run(namespace: dict, exports: list[tuple[str, str]], language: str = "python") -> dict:
    """The fixture run with `sub` replaced by `namespace` and the given (name, file) exports."""
    extraction = _fixture_run()
    extraction["exports"] = [dict(_fixture_export(name, path, 1), language=language) for name, path in exports]
    extraction["entry_point_diff"]["public"] = [extraction["entry_point_diff"]["public"][0],
                                                {"entry": "pkg/__init__.py", "from": ".", "local": None, "line": None,
                                                 "language": language, "via": "namespace", **namespace}]
    extraction["entry_points"]["by_language"] = {language: "barrel"}
    return extraction


@pytest.mark.parametrize("namespace, marked", [
    # members: each one's name (or local) at its file, never the module itself nor its folder; a member with no
    # file (a name of another package) its name, as a public name with no file is
    ({"name": "sub", "file": "pkg/sub.py", "members": [
        {"name": "baz", "local": None, "file": "pkg/sub.py", "line": 1},
        {"name": "alias", "local": "real", "file": "pkg/deep/impl.py", "line": 4},
        {"name": "ext", "local": None, "file": None}]},
     {("sub", "pkg/sub.py"): False, ("sub", "pkg/other.py"): False, ("baz", "pkg/sub.py"): True,
      ("real", "pkg/deep/impl.py"): True, ("baz", "pkg/other.py"): False, ("ext", "pkg/x.py"): True}),
    # an empty module: nothing of its own
    ({"name": "sub", "file": "pkg/sub.py", "members": []},
     {("sub", "pkg/sub.py"): False, ("baz", "pkg/sub.py"): False}),
    # members the runner could not read, and a runner from before members: the item's own pair, no folder
    ({"name": "sub", "file": "pkg/sub.py", "members": None},
     {("sub", "pkg/sub.py"): True, ("sub", "pkg/other.py"): False, ("baz", "pkg/sub.py"): False}),
    ({"name": "sub", "file": "pkg/sub.py"},
     {("sub", "pkg/sub.py"): True, ("sub", "pkg/other.py"): False, ("baz", "pkg/sub.py"): False}),
], ids=["members", "empty", "null-members", "stale-json"])
def test_a_namespace_marks_its_members_in_its_place(tmp_path, namespace, marked):
    """#703: create's init and update's records mark a namespace item's members by the one rule, and the rule
    keeps no folder clause: a name of the item's in its folder is not public for that."""
    extraction = _namespace_run(namespace, [("foo", "pkg/a.py"), *marked])
    data = _load(_init_from(tmp_path, extraction))
    assert {(e["export_name"], e["source_file"]): e["public"] for e in data["exports"]} == \
        {("foo", "pkg/a.py"): True, **marked}
    records, _ = manifest.build_records(extraction, None, None, [])
    assert {(r["name"], b["file_path"]): r["public"] for b in records["files"] for r in b["exports"]} == \
        {("foo", "pkg/a.py"): True, **marked}


def test_an_export_namespace_record_gives_way_to_its_members(tmp_path):
    """A JavaScript `export * as utils from './utils'`: the recipe's record of `utils` at the entry point, which
    the folder clause marked public when the module sat in the entry's folder, is not; the module's members are."""
    extraction = _namespace_run({"name": "utils", "file": "src/utils.ts", "members": [
        {"name": "fmt", "local": None, "file": "src/utils.ts", "line": 1}]},
        [("foo", "pkg/a.py"), ("utils", "src/index.ts"), ("fmt", "src/utils.ts"), ("hidden", "src/utils2.ts")],
        language="javascript")
    extraction["exports"][0]["language"] = "python"
    extraction["entry_points"]["by_language"]["python"] = "barrel"
    data = _load(_init_from(tmp_path, extraction))
    assert {e["export_name"]: e["public"] for e in data["exports"]} == \
        {"foo": True, "utils": False, "fmt": True, "hidden": False}


def test_an_export_read_by_eye_is_marked_by_a_stored_member(tmp_path):
    """`add` reads the members init kept in public_surface: a member read by eye, under the name its file gives
    it, is public."""
    extraction = _namespace_run({"name": "sub", "file": "pkg/sub.py", "members": [
        {"name": "alias", "local": "real", "file": "pkg/sub.py", "line": 7}]}, [("foo", "pkg/a.py")])
    path = _init_from(tmp_path, extraction)
    assert _load(path)["public_surface"]["public"][1]["members"] == [
        {"name": "alias", "local": "real", "file": "pkg/sub.py"}]
    _ok(_run("add", "--inventory", str(path), "--field", "exports", stdin=json.dumps([
        {"export_name": "real", "export_type": "variable", "source_file": "pkg/sub.py", "source_line": 7},
        {"export_name": "sub", "export_type": "module", "source_file": "pkg/sub.py", "source_line": 1}])))
    assert {e["export_name"]: e["public"] for e in _load(path)["exports"]} == {"foo": True, "real": True, "sub": False}


# --------------------------------------------------------------------------
# patch and set: only what the model produced
# --------------------------------------------------------------------------


def test_patch_sets_the_signatures_the_model_read(tmp_path):
    data = {**INVENTORY, "exports": [*INVENTORY["exports"],
                                     {"export_name": "parse", "source_file": "src/other.py", "confidence": "T1"}]}
    path = _write(tmp_path, data)
    patches = [{"export_name": "Client", "signature": "class Client(url: str)", "params": ["url: str"],
                "return_type": "Client"},
               {"export_name": "parse", "source_file": "src/a.py", "signature": "def parse(text: str) -> Node"},
               {"export_name": "parse", "signature": "def parse()"},
               {"export_name": "nothing", "signature": "def nothing()"}]
    out = _ok(_run("patch", "--inventory", str(path), stdin=json.dumps(patches)))
    assert (out["patched"], out["unmatched"], out["ambiguous"]) == (2, ["nothing"], ["parse"])
    exports = _load(path)["exports"]
    assert exports[1]["signature"] == "class Client(url: str)" and exports[1]["params"] == ["url: str"]
    assert exports[0]["signature"] == "def parse(text: str) -> Node"
    assert exports[0]["ast_recipe"] == "py-function-defs" and "signature" not in exports[2]


def test_set_replaces_lists_and_merges_counts(tmp_path):
    path = _write(tmp_path, {**INVENTORY, "counts": {"exports_public_api": 5, "exports_internal": 1}})
    values = {"top_exports": ["Client"], "co_imports": [{"library": "httpx"}], "files_scanned": 7,
              "counts": {"exports_public_api": 6},
              "authoritative_files_scan": {"not_scanned": "remote source not cloned"},
              "promoted_docs": [{"path": "AGENTS.md", "content_hash": "sha256:dd"}]}
    out = _ok(_run("set", "--inventory", str(path), stdin=json.dumps(values)))
    assert sorted(out["set"]) == sorted(values)
    data = _load(path)
    assert data["top_exports"] == ["Client"] and data["files_scanned"] == 7
    assert data["counts"] == {"exports_public_api": 6, "exports_internal": 1}
    assert data["authoritative_files_scan"] == {"not_scanned": "remote source not cloned"}
    assert out["counts"]["co_imports"] == 1


def test_a_free_text_intent_keeps_only_its_files(tmp_path):
    """Extract §4c's free-text intent: the inventory keeps the kept files and records the others."""
    path = tmp_path / "demo.inventory.json"
    detected = _write(tmp_path, DETECTED_JSON, "demo.detected.json")
    _ok(_run("init", "--inventory", str(path), "--skill", "demo", "--mode", "source", "--tier", "Forge",
             "--detected", str(detected)))
    mapping = {"intent_mapping": {"scripts": {"intent": "the release script", "kept": ["scripts/release.sh"]}}}
    for _ in range(2):  # a second run of the same call changes nothing
        out = _ok(_run("set", "--inventory", str(path), stdin=json.dumps(mapping)))
        assert (out["counts"]["scripts"], out["counts"]["assets"]) == (1, 1)
        data = _load(path)
        assert [e["source_file"] for e in data["scripts_inventory"]] == ["scripts/release.sh"]
        assert data["intent_mapping"] == {"scripts": {"intent": "the release script", "kept": ["scripts/release.sh"],
                                                      "left_out": ["bin/run.sh"]}}


# --------------------------------------------------------------------------
# rules: extraction-rules.yaml from the inventory
# --------------------------------------------------------------------------


def test_rules_writes_extraction_rules_from_the_inventory(tmp_path):
    runner = _write(tmp_path, RUNNER_JSON, "demo.extraction.json")
    path = tmp_path / "demo.inventory.json"
    _ok(_run("init", "--inventory", str(path), "--skill", "demo", "--mode", "source", "--tier", "Deep",
             "--extraction", str(runner)))
    before = path.read_bytes()
    target = tmp_path / "stage" / "extraction-rules.yaml"
    target.parent.mkdir()
    out = _ok(_run("rules", "--inventory", str(path), "--language", "python", "--target", str(target)))
    assert out == {"status": "ok", "target": target.as_posix(), "bytes": len(target.read_bytes())}
    assert yaml.safe_load(target.read_text(encoding="utf-8")) == {
        "skill_name": "demo", "language": "python", "tier": "Deep", "extraction_mode": "source",
        "recipe_set": "standard", "recipes": ["py-function-defs", "py-class-defs"],
        "scope": RUNNER_JSON["scope"], "ast_grep_version": "0.45.3", "supplementary_patterns": []}
    assert path.read_bytes() == before


def test_rules_records_the_find_code_patterns_added_exports_carry(tmp_path):
    """An export `add`ed at T1 from a find_code match records its pattern as its ast_recipe (extract.md §5):
    extraction-rules.yaml lists each such pattern, with its node kind, under supplementary_patterns, so the file
    holds every rule the extraction used. The runner's recipes and the exports read by eye stay out of it."""
    runner = _write(tmp_path, RUNNER_JSON, "demo.extraction.json")
    path = tmp_path / "demo.inventory.json"
    _ok(_run("init", "--inventory", str(path), "--skill", "demo", "--mode", "source", "--tier", "Deep",
             "--extraction", str(runner)))
    pattern = "@mcp.tool()\ndef $NAME($$$ARGS): $$$BODY"
    found = {"export_type": "function", "signature": "def search(q)", "params": None, "return_type": None,
             "source_file": "pkg/server.py", "confidence": "T1", "extraction_method": "ast-grep",
             "ast_node_type": "function_definition", "ast_recipe": pattern}
    added = [
        {**found, "export_name": "search", "source_line": 12, "citation": "[AST:pkg/server.py:L12]"},
        {**found, "export_name": "fetch", "source_line": 20, "citation": "[AST:pkg/server.py:L20]"},
        {"export_name": "by_eye", "export_type": "function", "signature": "def by_eye()", "params": None,
         "return_type": None, "source_file": "pkg/other.py", "source_line": 3, "citation": "[SRC:pkg/other.py:L3]"},
    ]
    _ok(_run("add", "--inventory", str(path), "--field", "exports", stdin=json.dumps(added)))
    target = tmp_path / "extraction-rules.yaml"
    _ok(_run("rules", "--inventory", str(path), "--language", "python", "--target", str(target)))
    rules = yaml.safe_load(target.read_text(encoding="utf-8"))
    assert rules["recipes"] == ["py-function-defs", "py-class-defs"]
    assert rules["supplementary_patterns"] == [{"ast_recipe": pattern, "ast_node_type": "function_definition"}]


def _stub_ast_grep(tmp_path, refused):
    """An ast-grep stand-in for supplementary_patterns: it exits 8, as ast-grep does on a pattern it cannot parse,
    for the patterns in `refused`, and 1 (no match) for any other."""
    stub = tmp_path / "ast-grep-stub.py"
    stub.write_text(textwrap.dedent(f"""\
        import sys
        sys.exit(8 if sys.argv[sys.argv.index("-p") + 1] in {sorted(refused)!r} else 1)
    """), encoding="utf-8")
    return stub


# A stand-in for ast-grep's sgconfig.yml lookup: the first one in its folder or any folder above is read, and a
# broken one makes it exit 8 for every pattern, as ast-grep 0.51.3 does; a valid one, or none, lets it run (exit 1:
# no match on empty stdin).
SGCONFIG_STUB = """import os, sys
folder = os.getcwd()
while True:
    path = os.path.join(folder, "sgconfig.yml")
    if os.path.exists(path):
        sys.exit(1 if open(path, encoding="utf-8").read() == "ruleDirs: []\\n" else 8)
    parent = os.path.dirname(folder)
    if parent == folder:
        sys.exit(1)
    folder = parent
"""


@pytest.mark.parametrize("broken_at", ["project", "temp-root-parent"])
def test_supplementary_patterns_check_a_pattern_beside_a_config_of_their_own(tmp_path, monkeypatch, broken_at):
    """item1-rest F4 and review round 2 of PR #1332, rest F3: ast-grep reads the first sgconfig.yml in the folder
    it runs in or any folder above, and exits 8 for every pattern when that file is broken. The check runs in a new
    folder holding a minimal sgconfig.yml, so neither the project's broken config nor one above the temp root (a
    project-local TMPDIR) can make a pattern look refused."""
    project = tmp_path / "project"
    temp_root = project / ".tmp"
    temp_root.mkdir(parents=True)
    broken = project if broken_at == "project" else tmp_path
    (broken / "sgconfig.yml").write_text("ruleDirs: [\n  - x\n", encoding="utf-8")
    stub = tmp_path / "ast-grep-stub.py"
    stub.write_text(SGCONFIG_STUB, encoding="utf-8")
    folders = []
    real_run = subprocess.run

    def run(argv, **kwargs):
        folder = Path(kwargs.get("cwd") or ".")
        folders.append((folder, (folder / "sgconfig.yml").read_text(encoding="utf-8")))
        return real_run([sys.executable, str(stub), *argv[1:]], **kwargs)

    monkeypatch.chdir(project)
    monkeypatch.setattr(mod.tempfile, "tempdir", str(temp_root))
    monkeypatch.setattr(mod, "_sibling", lambda name: type("Tree", (), {"_resolve_outside_cwd": lambda c: "ag"}))
    monkeypatch.setattr(mod.subprocess, "run", run)
    pattern = "def $F($$$): $$$"
    data = {"exports": [{"extraction_method": "ast-grep", "ast_node_type": "function_definition",
                         "ast_recipe": pattern}]}
    assert mod.supplementary_patterns(data, [], "python") == [
        {"ast_recipe": pattern, "ast_node_type": "function_definition"}]
    [(folder, config)] = folders
    assert folder.resolve() != project.resolve() and folder.resolve().parent == temp_root.resolve()
    assert config == mod.MINIMAL_SGCONFIG == "ruleDirs: []\n"
    assert not folder.exists()  # removed after the check


def test_the_sgconfig_stand_in_reads_a_broken_config_above_its_folder(tmp_path):
    """The stand-in above models the upward lookup: without the check's own config, the broken one above wins."""
    (tmp_path / "sgconfig.yml").write_text("ruleDirs: [\n", encoding="utf-8")
    below = tmp_path / "a" / "b"
    below.mkdir(parents=True)
    stub = tmp_path / "stub.py"
    stub.write_text(SGCONFIG_STUB, encoding="utf-8")
    assert subprocess.run([sys.executable, str(stub)], cwd=below).returncode == 8
    (below / "sgconfig.yml").write_text("ruleDirs: []\n", encoding="utf-8")
    assert subprocess.run([sys.executable, str(stub)], cwd=below).returncode == 1


def test_supplementary_patterns_keep_only_find_code_patterns(tmp_path, monkeypatch):
    """A prose sentence ast-grep refuses and an id of the shared recipe set, which a recipe run by hand records,
    are no find_code pattern: only the pattern stays."""
    label = "function_definition inside decorated_definition with decorator @mcp.tool()"
    pattern = "@mcp.tool()\ndef $NAME($$$ARGS): $$$BODY"
    stub = _stub_ast_grep(tmp_path, {label})
    calls = []
    real_run = subprocess.run

    def run(argv, **kwargs):
        calls.append(argv)
        return real_run([sys.executable, str(stub), *argv[1:]], **kwargs)

    monkeypatch.setattr(mod, "_sibling", lambda name: type("Tree", (), {"_resolve_outside_cwd": lambda c: "ag"}))
    monkeypatch.setattr(mod.subprocess, "run", run)
    exports = [{"extraction_method": "ast-grep", "ast_node_type": "function_definition", "ast_recipe": recipe}
               for recipe in (label, "python-public-functions", pattern, pattern)]
    assert "python-public-functions" in mod._recipe_ids()
    assert mod.supplementary_patterns({"exports": exports}, [], "python") == [
        {"ast_recipe": pattern, "ast_node_type": "function_definition"}]
    # Each value is checked once, with the brief's language, and a recipe id is not checked at all.
    assert [(argv[2:5], argv[5]) for argv in calls] == [(["-p", label, "-l"], "python"),
                                                       (["-p", pattern, "-l"], "python")]


def test_supplementary_patterns_list_a_value_unchecked_without_an_ast_grep(monkeypatch):
    monkeypatch.setattr(mod, "_sibling", lambda name: type("Tree", (), {"_resolve_outside_cwd": lambda c: None}))
    pattern = "pub struct $NAME { $$$ }"
    exports = [{"extraction_method": "ast-grep", "ast_node_type": "struct_item", "ast_recipe": pattern}]
    assert mod.supplementary_patterns({"exports": exports}, [], "rust") == [
        {"ast_recipe": pattern, "ast_node_type": "struct_item"}]


@pytest.mark.parametrize("value, label", [
    ("rust-pub-items (inline rule: visibility_modifier + struct_item|enum_item)", True),
    ("mcp-tool-functions: function_definition inside decorated_definition", True),
    ("py-function-defs", True),
    ("@mcp.tool()\ndef $NAME($$$ARGS): $$$BODY", False),
    ("pub struct $NAME { $$$ }", False),
    ("export function $NAME($$$) { $$$ }", False),
    ("a - b", False),
])
def test_a_value_that_starts_with_a_hyphenated_name_is_a_rule_label(value, label, monkeypatch):
    monkeypatch.setattr(mod, "_sibling", lambda name: type("Tree", (), {"_resolve_outside_cwd": lambda c: None}))
    exports = [{"extraction_method": "ast-grep", "ast_node_type": "x", "ast_recipe": value}]
    assert (mod.supplementary_patterns({"exports": exports}, [], "rust") == []) is label


def test_rules_writes_a_source_read_extraction_too(tmp_path):
    path = tmp_path / "demo.inventory.json"
    _ok(_run("init", "--inventory", str(path), "--skill", "demo", "--mode", "docs-only", "--tier", "Quick"))
    target = tmp_path / "extraction-rules.yaml"
    _ok(_run("rules", "--inventory", str(path), "--language", "typescript", "--target", str(target)))
    assert yaml.safe_load(target.read_text(encoding="utf-8")) == {
        "skill_name": "demo", "language": "typescript", "tier": "Quick", "extraction_mode": "docs-only",
        "supplementary_patterns": []}


def test_the_yaml_writer_round_trips_nested_values():
    value = {"a": [{"b": 1, "c": [None, "x: y"]}, "d"], "e": {}, "f": [], "weird key": {"g": True}}
    assert yaml.safe_load("\n".join(mod._yaml_lines(value))) == value


# --------------------------------------------------------------------------
# step 3b reads the inventory's top_exports
# --------------------------------------------------------------------------


def test_the_temporal_fetch_reads_top_exports_from_the_inventory(tmp_path):
    """fetch-temporal.md passes `--exports "{extraction_inventory}"`: the fetch helper
    reads the inventory's top_exports from it, and an empty list for a docs-only brief."""
    spec_t = importlib.util.spec_from_file_location("skf_fetch_temporal_inventory", FETCH_TEMPORAL)
    fetch = importlib.util.module_from_spec(spec_t)
    spec_t.loader.exec_module(fetch)
    assert fetch.read_exports(str(_write(tmp_path))) == ["parse", "Client"]
    empty = _write(tmp_path, {"extraction_mode": "docs-only", "exports": [], "top_exports": []})
    assert fetch.read_exports(str(empty)) == []
    prose = (REPO / "skills" / "skf-create-skill" / "references" / "fetch-temporal.md").read_text(encoding="utf-8")
    assert ('uv run {fetchTemporalHelper} fetch --repo=\'{temporal_repo}\' --feeder "{temporal_feeder}" '
            '--exports "{extraction_inventory}"') in prose
    assert "SKF_TOP_EXPORTS" not in prose and "as a JSON list" not in prose


# --------------------------------------------------------------------------
# metadata: compile §4 types only the fields it decides (v4.0.0 quality gate run 1, skf-create-skill determinism-1)
# --------------------------------------------------------------------------

BRIEF = """name: demo
version: 1.0.0
source_repo: https://github.com/o/demo
language: python
description: A demo library.
forge_tier: Forge
created: 2026-10-01
created_by: test
scope:
  type: {scope_type}
  include: []
  exclude: []
  notes: none
{extra}---
"""
STATS_JSON = {"stats": {"exports_documented": 2, "exports_public_api": 2, "exports_internal": 1, "exports_total": 3,
                        "public_api_coverage": 1.0, "total_coverage": 0.6667, "scripts_count": 2, "assets_count": 1},
              "confidence_distribution": {"t1": 1, "t1_low": 1, "t2": 0, "t3": 0},
              "coherence": {"ok": True, "violations": []}}
DECIDED = {"version": "2.3.0", "language": "python", "source_root": "https://github.com/o/demo",
           "source_commit": "0123456789abcdef", "source_ref": "v2.3.0", "qmd_version": None}
DESCRIPTION = "Parse and fetch. Use when \"demo\" code is written: {T} stays sanitized."
SKILL_MD = "---\nname: demo\ndescription: >-\n  Parse and fetch. Use when \"demo\" code is written:\n  {T} stays " \
           "sanitized.\n---\n\n# demo\n"
METADATA_INVENTORY = {
    **INVENTORY, **DETECTED_JSON,
    "exports": [
        {"export_name": "parse", "source_file": "src/a.py", "confidence": "T1"},
        {"export_name": "helper", "source_file": "src/a.py", "confidence": "T1", "internal": True},
        {"export_name": "Client", "source_file": "src/b.py", "confidence": "T1-low", "public": True},
        {"export_name": "parse", "source_file": "src/c.py", "confidence": "T1"},
        {"export_name": "hidden", "source_file": "src/d.py", "confidence": "T1", "public": False},
    ],
    "aggregates": {"exports": 4, "by_type": {"function": 4}, "t1": 4, "t1_low": 0},
    "extraction_rules": {"recipe_set": "standard", "recipes": ["py-function-defs"], "scope": {},
                         "ast_grep_version": "0.45.3"},
    "t3_items": [{"export_name": "configure", "citation": "[EXT:https://docs]"}],
}


def _metadata_files(tmp_path: Path, inventory: dict = METADATA_INVENTORY, scope_type: str = "full-library",
                    extra: str = "source_authority: official\n", version: str | None = "4.0.0") -> dict:
    """The files `metadata` reads: the inventory, the brief, the stats helper's JSON, an installed module and the
    staged SKILL.md beside the target."""
    paths = {"inventory": _write(tmp_path, inventory), "brief": tmp_path / "skill-brief.yaml",
             "stats": _write(tmp_path, STATS_JSON, "demo.stats.json"), "skf": tmp_path / "_bmad" / "skf",
             "target": tmp_path / "metadata.json"}
    paths["brief"].write_text(BRIEF.format(scope_type=scope_type, extra=extra), encoding="utf-8")
    (tmp_path / "SKILL.md").write_text(SKILL_MD, encoding="utf-8")
    paths["skf"].mkdir(parents=True)
    if version is not None:
        (paths["skf"] / "VERSION").write_text(version + "\n", encoding="utf-8")
    return paths


def _metadata(paths: dict, decided: dict = DECIDED) -> subprocess.CompletedProcess:
    # --skf-root is an install's _bmad/skf: an empty home keeps a global install's record out of the version
    return _run("metadata", "--inventory", str(paths["inventory"]), "--brief", str(paths["brief"]),
                "--stats", str(paths["stats"]), "--skf-root", str(paths["skf"]), "--target", str(paths["target"]),
                stdin=json.dumps(decided), home=paths["skf"].parents[1] / "home")


def test_metadata_writes_every_field_compile_does_not_decide(tmp_path):
    """The brief gives the name, scope type, repository and authority, the staged SKILL.md the description, the
    inventory the tier, the public exports, the node count, the ast-grep version and the script and asset rows,
    the stats helper its two objects, the installed module the SKF version and the clock the date: compile sends
    only what it decides."""
    paths = _metadata_files(tmp_path)
    before = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    # the runner recorded its version, so a version stdin gives is not read
    out = _ok(_metadata(paths, {**DECIDED, "ast_grep_version": "9.9.9"}))
    after = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    written = _load(paths["target"])
    stamp = written.pop("generation_date")
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", stamp) and before <= stamp <= after
    assert written == {
        "name": "demo", "version": "2.3.0", "skill_type": "single", "scope_type": "full-library",
        "source_authority": "official", "source_repo": "https://github.com/o/demo",
        "source_root": "https://github.com/o/demo", "source_commit": "0123456789abcdef", "source_ref": "v2.3.0",
        "confidence_tier": "Forge", "spec_version": "1.3", "description": DESCRIPTION,
        "language": "python", "ast_node_count": 4,
        # the internal export and the one off the public surface stay out, and a name in two files is listed once
        "exports": ["parse", "Client"],
        "tool_versions": {"ast_grep": "0.45.3", "qmd": None, "skf": "4.0.0"},
        "confidence_distribution": STATS_JSON["confidence_distribution"],
        "stats": STATS_JSON["stats"],
        "scripts": [{"file": "scripts/run.sh", "purpose": "runner", "source_file": "bin/run.sh",
                     "confidence": "T1-low"},
                    {"file": "scripts/release.sh", "purpose": "release", "source_file": "scripts/release.sh",
                     "confidence": "T1-low"}],
        "assets": [{"file": "assets/a.schema.json", "purpose": "schema", "source_file": "schemas/a.schema.json",
                    "confidence": "T1-low"}],
        "generated_by": "create-skill", "dependencies": [], "compatibility": ""}
    assert out == {"status": "ok", "target": paths["target"].as_posix(), "exports": 2, "commit_short": "01234567",
                   "tool_versions": written["tool_versions"], "warnings": []}
    assert _load(paths["inventory"]) == METADATA_INVENTORY  # the inventory is not changed


def test_metadata_keeps_a_runless_inventory_and_an_empty_one_lean(tmp_path):
    """No ast-grep at all (Quick tier, or every export read by eye): no node count and a null ast-grep version.
    No script or asset detected: no scripts[] or assets[]. No source authority in the brief: community. No
    commit: unknown."""
    by_eye = [{**e, "confidence": "T1-low", "extraction_method": "source-read"} for e in METADATA_INVENTORY["exports"]]
    inventory = {**METADATA_INVENTORY, "exports": by_eye, "scripts_inventory": [], "assets_inventory": [],
                 "extraction_rules": {}, "aggregates": {}}
    paths = _metadata_files(tmp_path, inventory, extra="")
    out = _ok(_metadata(paths, {**DECIDED, "source_commit": None, "qmd_version": "2.0.1"}))
    written = _load(paths["target"])
    assert "ast_node_count" not in written and "scripts" not in written and "assets" not in written
    assert written["tool_versions"] == {"ast_grep": None, "qmd": "2.0.1", "skf": "4.0.0"}
    assert (written["source_authority"], written["source_commit"], out["commit_short"]) == \
        ("community", None, "unknown")
    assert out["warnings"] == []


@pytest.mark.parametrize("given,version,warned", [
    ("0.41.1", "0.41.1", False),
    (None, "unknown", True),
], ids=["version-from-stdin", "no-version-unknown"])
def test_metadata_counts_the_recipes_run_without_the_runner(tmp_path, given, version, warned):
    """The runner left no version (no-ast-grep, a failure, no JSON) and step 3 ran the recipes through the MCP
    server or the CLI, labeling its matches ast-grep: ast-grep ran, so the node count is the number of those
    exports and the version is the one stdin gives, else unknown with a warning."""
    exports = [{"export_name": "parse", "source_file": "src/a.py", "confidence": "T1", "extraction_method": "ast-grep"},
               {"export_name": "fetch", "source_file": "src/a.py", "confidence": "T1", "extraction_method": "ast-grep",
                "internal": True},
               {"export_name": "Client", "source_file": "src/b.py", "confidence": "T1-low",
                "extraction_method": "source-read"}]
    inventory = {**METADATA_INVENTORY, "exports": exports, "extraction_rules": {"ast_grep_version": None},
                 "aggregates": {"exports": 0}}
    paths = _metadata_files(tmp_path, inventory)
    out = _ok(_metadata(paths, {**DECIDED, "ast_grep_version": given}))
    written = _load(paths["target"])
    assert written["ast_node_count"] == 2 and written["tool_versions"]["ast_grep"] == version
    assert [w.startswith("tool_versions.ast_grep is unknown") for w in out["warnings"]] == ([True] if warned else [])


@pytest.mark.parametrize("scope_type,mode,exports", [
    ("docs-only", "docs-only", ["configure"]),
    ("reference-app", "source", []),
], ids=["docs-only-t3-items", "reference-app-empty"])
def test_metadata_exports_follow_the_shape(tmp_path, scope_type, mode, exports):
    """A docs-only skill's exports are its T3 items; a reference app's exports[] is empty by design."""
    paths = _metadata_files(tmp_path, {**METADATA_INVENTORY, "extraction_mode": mode}, scope_type=scope_type)
    _ok(_metadata(paths))
    assert _load(paths["target"])["exports"] == exports


def test_metadata_warns_when_the_skf_version_is_unknown(tmp_path):
    paths = _metadata_files(tmp_path, version=None)
    out = _ok(_metadata(paths))
    assert _load(paths["target"])["tool_versions"]["skf"] == "unknown"
    assert len(out["warnings"]) == 1 and out["warnings"][0].startswith("tool_versions.skf is unknown")
    assert out["warnings"][0] == ("tool_versions.skf is unknown: no SKF record (bmod-skf/bmod.toml) gives a version, "
                                  f"and {paths['skf'].as_posix()} holds no package.json or VERSION file with one")


def test_metadata_reads_the_skf_version_from_a_skills_cli_installs_record(tmp_path):
    """SKF 13 writes its version only in the record the skills CLI installs, bmod-skf/bmod.toml in the project's
    agent skills folder; SKF 12's VERSION left in _bmad/skf/ is not the SKF that runs."""
    paths = _metadata_files(tmp_path, version="12.0.1")
    record = tmp_path / ".claude" / "skills" / "bmod-skf" / "bmod.toml"
    record.parent.mkdir(parents=True)
    record.write_text('[bmod]\nname = "bmod-skf"\nversion = "13.0.0-rc.1"\n', encoding="utf-8")
    out = _ok(_metadata(paths))
    assert _load(paths["target"])["tool_versions"]["skf"] == "13.0.0-rc.1"
    assert out["warnings"] == []


@pytest.mark.parametrize("decided,needle", [
    ({k: v for k, v in DECIDED.items() if k != "source_ref"}, "needs source_ref"),
    ({**DECIDED, "exports": ["parse"]}, "not exports"),
    ({**DECIDED, "description": "Typed again."}, "not description"),
    ({**DECIDED, "dependencies": []}, "not dependencies"),
    ({**DECIDED, "language": "  "}, "language must be a non-empty str"),
    ({**DECIDED, "version": 2}, "version must be a non-empty str"),
    ({**DECIDED, "stats_extra": {"exports_documented": 9}}, "stats_extra may not set exports_documented"),
    ({**DECIDED, "stats_extra": {"components_registered": 3}}, "a full-library skill takes no stats_extra"),
    ([DECIDED], "stdin must hold a JSON object"),
], ids=["missing-key", "unknown-key", "description-typed", "dependencies-typed", "empty-language",
        "number-version", "stats-clash", "stats-extra-off-shape", "not-an-object"])
def test_metadata_refuses_a_bad_payload(tmp_path, decided, needle):
    paths = _metadata_files(tmp_path)
    proc = _metadata(paths, decided)
    assert proc.returncode == 1 and needle in json.loads(proc.stderr)["message"]
    assert not paths["target"].exists()


@pytest.mark.parametrize("scope_type,extra,stats", [
    ("component-library", {"components_registered": 3, "design_variants": {}}, {"components_registered": 3,
                                                                                 "design_variants": {}}),
    ("reference-app", {"notes": "reference-app: export counts are pattern-surface proxies"},
     {"notes": "reference-app: export counts are pattern-surface proxies"}),
    ("reference-app", {"pattern_surfaces_documented": 4}, None),
], ids=["component-library-stats", "reference-app-notes", "reference-app-surface-count-refused"])
def test_metadata_stats_extra_follows_the_shape(tmp_path, scope_type, extra, stats):
    """A component library adds its own stats, a reference app its notes alone: the stats helper writes its
    pattern_surfaces_documented."""
    paths = _metadata_files(tmp_path, scope_type=scope_type)
    proc = _metadata(paths, {**DECIDED, "stats_extra": extra})
    if stats is None:
        assert proc.returncode == 1 and "holds only notes" in json.loads(proc.stderr)["message"]
        return
    _ok(proc)
    assert _load(paths["target"])["stats"] == {**STATS_JSON["stats"], **stats}


def test_the_reference_app_payload_compile_documents_is_accepted(tmp_path):
    """compile.md §4 and assembly-reference-app.md send a reference app's note as `stats_extra.notes`: the
    object §4 shows is one the helper takes for a reference-app brief, and it writes the note in `stats.notes`.
    A top-level `notes`, which §4 used to describe, is refused."""
    four = COMPILE.read_text(encoding="utf-8")
    four = four[four.index("### 4. Build metadata.json Content"):four.index("### 5. ")]
    (shown,) = re.findall(r"for a reference app, `stats_extra` holding only `notes`, when you write one, so the "
                          r"object you send reads `(\{.*?\}\})`", four)
    payload = json.loads(shown.replace("<language>", "python").replace("<the note>", "reference-app: proxies"))
    assert payload == {"language": "python", "qmd_version": None, "stats_extra": {"notes": "reference-app: proxies"}}
    # the fixture inventory records no run, so DECIDED gives the source fields a real run's inventory holds
    paths = _metadata_files(tmp_path, scope_type="reference-app")
    _ok(_metadata(paths, {**DECIDED, **payload}))
    assert _load(paths["target"])["stats"]["notes"] == "reference-app: proxies"
    (tmp_path / "top").mkdir()
    refused = _metadata(_metadata_files(tmp_path / "top", scope_type="reference-app"),
                        {**DECIDED, "notes": "reference-app: proxies"})
    assert refused.returncode == 1 and "not notes" in json.loads(refused.stderr)["message"]
    assembly = (COMPILE.parent / "assembly-reference-app.md").read_text(encoding="utf-8")
    assert ("compile.md §4's `metadata` call sends it as `stats_extra.notes`, `{\"stats_extra\": {\"notes\": "
            "\"...\"}}`, never as a top-level `notes`") in assembly
    assert "(the `notes` compile.md §4's `metadata` call sends)" not in assembly


@pytest.mark.parametrize("broken,needle", [
    ("brief", "not valid YAML"),
    ("stats", "stats helper's JSON"),
    ("scope", "no scope.type"),
    ("skill-md", "cannot read the description of the staged SKILL.md"),
    ("no-description", "has no `description` field"),
], ids=["brief-not-yaml", "stats-not-the-helpers", "brief-without-scope-type", "no-staged-skill-md",
        "skill-md-without-description"])
def test_metadata_refuses_an_input_it_cannot_read(tmp_path, broken, needle):
    paths = _metadata_files(tmp_path)
    if broken == "brief":
        paths["brief"].write_text("name: [demo\n", encoding="utf-8")
    elif broken == "stats":
        paths["stats"].write_text(json.dumps({"stats": {}}), encoding="utf-8")
    elif broken == "skill-md":
        (tmp_path / "SKILL.md").unlink()
    elif broken == "no-description":
        (tmp_path / "SKILL.md").write_text("---\nname: demo\n---\n\n# demo\n", encoding="utf-8")
    else:
        paths["brief"].write_text("name: demo\nscope:\n  include: []\n", encoding="utf-8")
    proc = _metadata(paths)
    assert proc.returncode == 1 and needle in json.loads(proc.stderr)["message"]
    assert not paths["target"].exists()


def _documented_call(block: str, values: dict, script: Path) -> tuple[list[str], str]:
    """A documented `uv run {helper} ...` call with its placeholders filled, as argv for this interpreter, and the
    stdin its heredoc holds."""
    head, _, rest = textwrap.dedent(block).partition("<<'SKF_JSON'\n")
    for placeholder, value in values.items():
        head = head.replace(placeholder, value)
    words = shlex.split(head.replace("\\\n", " "))
    assert words[:2] == ["uv", "run"], words
    return [sys.executable, str(script), *words[3:]], rest.split("\nSKF_JSON")[0]


def test_compile_writes_metadata_through_the_helper(tmp_path):
    """compile.md §4 runs the stats helper with -o, then `metadata` on that file: every documented call runs,
    the payload it documents is one the helper takes, and the stats helper's check finds the metadata.json it
    wrote coherent with the staged map. §4 resolves no version and sets no field by hand any more."""
    text = COMPILE.read_text(encoding="utf-8")
    four = text[text.index("### 4. Build metadata.json Content"):text.index("### 5. ")]
    for gone in ("Set `generation_date`", "resolution chain", "Resolve `{ast_grep_version}`", "Populate all fields",
                 "Store `commit_short`", "populate the `scripts[]` array"):
        assert gone not in four, gone
    stats_block, meta_block = [b for b in re.findall(r"```bash\n(.*?)```", four, re.S)
                               if "-o \"{stats_json}\"" in b or " metadata " in b]
    assert 'rm -f "{stats_json}"' in stats_block and '--stats "{stats_json}"' in meta_block
    assert "{stats_json}` ← `{project-root}/_bmad-output/.skf-stage/{skill-name}.stats.json`" in four
    # the runner-fallback version, and the stats each shape adds, are the only optional keys §4 documents
    assert ("When step 3 ran the recipes without the runner (extraction-patterns.md's **When the Runner Cannot "
            "Run**), add `ast_grep_version`") in four
    assert ("For a component library, add `stats_extra`, the inventory's `component_stats` (the fields "
            "`{assemblyComponentLibraryData}`'s Component Library stats block adds); for a reference app, "
            "`stats_extra` holding only `notes`, when you write one") in four
    # metadata.json does not exist when §1c writes the map, and the helper owns which exports metadata.json lists
    assert "the source fields §4 set in metadata.json" not in text
    # the source fields and the version come from the inventory's run, which §1c's map reads too (#1144)
    assert "the values §4's `metadata` call sends" not in text
    assert ("The helper takes `version` (the source version step 3 reconciled, not the brief's default), "
            "`source_root` (`{resolved-source-path}`), `source_commit` and `source_ref` (a tag, a branch or `HEAD`) "
            "from the inventory's `run`, which step 3 §2a recorded: send one only to correct it.") in four
    three = text[text.index("### 3. Build context-snippet.md Content"):text.index("### 4. ")]
    assert "- **version**: the inventory's `run.version`, the source version step 3 reconciled" in three
    assert "`metadata.json`'s `exports[]`" not in text
    assert "Fill its Tool Versions block from `{tool_versions}` (§4), with `not used` for a null one." in text
    paths = _metadata_files(tmp_path, {**METADATA_INVENTORY, "extraction_rules": {}, "aggregates": {}, "run": RUN})
    staging = tmp_path / "stage"
    staging.mkdir()
    (staging / "SKILL.md").write_text(SKILL_MD, encoding="utf-8")
    _provenance(paths["inventory"], staging / "provenance-map.json")
    rows = [{"file_name": f"{kind}s/{e['name']}", "file_type": kind, "source_file": e["source_file"],
             "content_hash": e["content_hash"], "confidence": "T1-low", "extraction_method": "file-copy"}
            for kind, key in (("script", "scripts_inventory"), ("asset", "assets_inventory"))
            for e in DETECTED_JSON[key]]
    _ok(_run("provenance", "--inventory", str(paths["inventory"]), "--target", str(staging / "provenance-map.json"),
             "--add-entries", stdin=json.dumps({"file_entries": rows})))
    stats_json = tmp_path / "demo.stats.json"
    values = {"{stats_json}": stats_json.as_posix(), "<staging-skill-dir>": staging.as_posix(),
              "{renderMetadataStatsHelper}": "stats", "{extractionInventoryHelper}": "inventory",
              "{extraction_inventory}": paths["inventory"].as_posix(), "{brief_path}": paths["brief"].as_posix(),
              "{project-root}/_bmad/skf": paths["skf"].as_posix()}
    stats_call = next(line for line in stats_block.splitlines() if "uv run {renderMetadataStatsHelper}" in line)
    argv, _ = _documented_call(stats_call.strip().lstrip("| "), values, STATS)
    judgment = {"exports_public_api": 2, "exports_internal": 1,
                "scripts": DETECTED_JSON["scripts_inventory"], "assets": DETECTED_JSON["assets_inventory"]}
    ran = subprocess.run(argv, input=json.dumps(judgment), capture_output=True, text=True, encoding="utf-8",
                         timeout=60, check=False)
    assert ran.returncode == 0 and stats_json.is_file(), ran.stderr
    argv, payload = _documented_call(meta_block, values, SCRIPT)
    assert set(json.loads(payload)) == {"language", "qmd_version"}
    ran = subprocess.run(argv, input=payload, capture_output=True, text=True, encoding="utf-8", timeout=60,
                         check=False)
    assert ran.returncode == 0, ran.stderr
    target = staging / "metadata.json"
    assert _load(target)["description"] == DESCRIPTION
    written = _load(target)
    assert (written["version"], written["source_root"], written["source_commit"], written["source_ref"]) == \
        (RUN["version"], RUN["resolved_source_path"], RUN["source_commit"], RUN["source_ref"])
    check = subprocess.run([sys.executable, str(STATS), (staging / "provenance-map.json").as_posix(),
                            "--check", target.as_posix()], capture_output=True, text=True, encoding="utf-8",
                           timeout=60, check=False)
    assert json.loads(check.stdout)["coherence"] == {"ok": True, "violations": []}, check.stdout


# --------------------------------------------------------------------------
# run: step 3 §2a's record of the run's source, which compile and report read back from disk (#1144)
# --------------------------------------------------------------------------

DOCS_ONLY_RUN = {"run_dir": RUN["run_dir"], "source_ref": None, "source_commit": None, "tag_resolution": None,
                 "source_tree": None, "resolved_source_path": None, "version": "1.2.0"}


def _set(path: Path, values) -> subprocess.CompletedProcess:
    return _run("set", "--inventory", str(path), stdin=json.dumps(values))


def _init(path: Path, *extra: str, skill: str = "demo", mode: str = "source") -> dict:
    return _ok(_run("init", "--inventory", str(path), "--skill", skill, "--mode", mode, "--tier", "Forge", *extra))


def test_set_records_the_run_and_merges_a_later_one(tmp_path):
    """A remote source's run holds all seven keys; a later `set` changes only the keys it sends."""
    path = _write(tmp_path)
    out = _ok(_set(path, {"run": RUN}))
    assert out["set"] == ["run"]
    assert _load(path)["run"] == RUN
    _ok(_set(path, {"run": {"version": "2.0"}}))
    assert _load(path)["run"] == {**RUN, "version": "2.0"}
    # every other field is left as it was
    assert {k: v for k, v in _load(path).items() if k != "run"} == INVENTORY


@pytest.mark.parametrize("run,needle", [
    ({"tree": "x"}, "run takes only run_dir, source_ref, source_commit, tag_resolution, source_tree, "
                    "resolved_source_path, version; not tree"),
    ({"run_dir": 5}, "run.run_dir must be str or null"),
    ({**RUN, "version": 2.3}, "run.version must be str or null"),
    ({"tag_resolution": "v2.3.0"}, "run.tag_resolution must be dict or null"),
    (["/proj/run"], "run must be dict"),
], ids=["unknown-key", "number-run-dir", "number-version", "string-tag-resolution", "not-an-object"])
def test_set_refuses_a_run_it_does_not_take(tmp_path, run, needle):
    """A misspelled key would be stored where no reader looks: the call changes nothing and names the key."""
    path = _write(tmp_path, {**INVENTORY, "run": RUN})
    before = path.read_bytes()
    proc = _set(path, {"run": run, "top_exports": ["parse"]})
    assert proc.returncode == 1 and needle in json.loads(proc.stderr)["message"]
    assert path.read_bytes() == before


def test_set_replaces_the_component_stats_whole(tmp_path):
    """Step 3d's six aggregate counts, which compile §4 sends as stats_extra: a later `set` replaces them."""
    path = _write(tmp_path)
    stats = {"components_registered": 12, "components_documented": 10, "props_interfaces_extracted": 11,
             "components_unique": 12, "demo_files_excluded": 4, "design_variants": {"radix": 12}}
    _ok(_set(path, {"component_stats": stats, "component_catalog": [{"id": "button"}]}))
    assert _load(path)["component_stats"] == stats
    _ok(_set(path, {"component_stats": {"components_registered": 13}}))
    assert _load(path)["component_stats"] == {"components_registered": 13}
    proc = _set(path, {"component_stats": [stats]})
    assert proc.returncode == 1 and "component_stats must be dict" in json.loads(proc.stderr)["message"]


def test_init_keeps_the_run_of_the_same_skill_and_nothing_else(tmp_path):
    """§3's and §5's `init` start the inventory again after §2a recorded the run: the new inventory keeps that
    run and is otherwise what `init` writes from scratch."""
    runner = _write(tmp_path, RUNNER_JSON, "demo.extraction.json")
    path = _write(tmp_path, {**INVENTORY, "run": RUN, "component_stats": {"components_registered": 1}})
    _init(path, "--extraction", str(runner))
    fresh = tmp_path / "fresh.inventory.json"
    _init(fresh, "--extraction", str(runner))
    data = _load(path)
    assert data.pop("run") == RUN
    assert data == _load(fresh)


@pytest.mark.parametrize("previous", [
    json.dumps({**INVENTORY, "skill_name": "other", "run": RUN}),
    "{not json",
    None,
], ids=["another-skill", "not-json", "no-file"])
def test_init_keeps_no_run_from_another_inventory(tmp_path, previous):
    path = tmp_path / "demo.inventory.json"
    if previous is not None:
        path.write_text(previous, encoding="utf-8")
    _init(path)
    assert "run" not in _load(path)
    assert _ok(_run("summary", "--inventory", str(path)))["run"] is None


def test_a_docs_only_run_records_its_version_and_no_source(tmp_path):
    """A docs-only brief records the run from §2a's skip line, every source field null, and §3's `init` keeps it."""
    path = tmp_path / "demo.inventory.json"
    _init(path, mode="docs-only")
    _ok(_set(path, {"run": DOCS_ONLY_RUN}))
    _init(path, mode="docs-only")
    assert _load(path)["run"] == DOCS_ONLY_RUN


def test_summary_prints_the_run(tmp_path):
    """Compile §1 and report §5 bind a lost `{run_dir}` (and compile a lost `{source_tree}`) from it."""
    out = _ok(_run("summary", "--inventory", str(_write(tmp_path, {**INVENTORY, "run": RUN}))))
    assert out["run"] == RUN
    out = _ok(_run("summary", "--inventory", str(_write(tmp_path, name="bare.inventory.json"))))
    assert "run" in out and out["run"] is None


def test_provenance_takes_the_source_from_the_run(tmp_path):
    """A compacted run keeps its commit and ref: the header reads them from the run when stdin leaves them out,
    and a key stdin gives wins."""
    path = _write(tmp_path, {**INVENTORY, "run": RUN})
    target = tmp_path / "provenance-map.json"
    _provenance(path, target, {"source_repo": "https://github.com/o/demo"})
    header = _load(target)
    assert (header["source_repo"], header["source_commit"], header["source_ref"]) == \
        ("https://github.com/o/demo", RUN["source_commit"], RUN["source_ref"])
    _provenance(path, target, {"source_repo": "r", "source_commit": "abc", "source_ref": None})
    assert (_load(target)["source_commit"], _load(target)["source_ref"]) == ("abc", None)
    # a docs-only run records a null commit, which the header takes as it is
    docs = _write(tmp_path, {**INVENTORY, "run": DOCS_ONLY_RUN}, "docs.inventory.json")
    _provenance(docs, target, {"source_repo": "https://docs.example.com"})
    assert (_load(target)["source_commit"], _load(target)["source_ref"]) == (None, None)


def test_provenance_still_needs_a_commit_neither_stdin_nor_the_run_gives(tmp_path):
    path = _write(tmp_path)
    target = tmp_path / "provenance-map.json"
    proc = _run("provenance", "--inventory", str(path), "--target", str(target),
                stdin=json.dumps({"source_repo": "r"}))
    assert proc.returncode == 1 and "needs source_commit" in json.loads(proc.stderr)["message"]
    assert not target.exists()


def test_metadata_takes_the_source_and_the_version_from_the_run(tmp_path):
    """Compile §4 sends only what it decides: the version step 3 reconciled, the source root, commit and ref come
    from the run; a key stdin gives wins."""
    paths = _metadata_files(tmp_path, {**METADATA_INVENTORY, "run": RUN})
    out = _ok(_metadata(paths, {"language": "python", "qmd_version": None}))
    written = _load(paths["target"])
    assert (written["version"], written["source_root"], written["source_commit"], written["source_ref"]) == \
        (RUN["version"], RUN["resolved_source_path"], RUN["source_commit"], RUN["source_ref"])
    assert out["commit_short"] == RUN["source_commit"][:8]
    _ok(_metadata(paths, {**DECIDED, "source_commit": "abc"}))
    written = _load(paths["target"])
    assert (written["version"], written["source_root"], written["source_commit"], written["source_ref"]) == \
        (DECIDED["version"], DECIDED["source_root"], "abc", DECIDED["source_ref"])


@pytest.mark.parametrize("run,source", [
    (DOCS_ONLY_RUN, ("1.2.0", None, None, None)),
    ({**RUN, "source_commit": None}, (RUN["version"], RUN["resolved_source_path"], None, RUN["source_ref"])),
], ids=["docs-only", "no-commit"])
def test_metadata_takes_a_null_source_field_from_the_run(tmp_path, run, source):
    """A docs-only run records every source field null, and a run whose commit Source Commit Capture could not
    read a null source_commit: compile §4 still sends only language and qmd_version, and metadata writes those
    nulls."""
    paths = _metadata_files(tmp_path, {**METADATA_INVENTORY, "run": run})
    out = _ok(_metadata(paths, {"language": "python", "qmd_version": None}))
    written = _load(paths["target"])
    assert (written["version"], written["source_root"], written["source_commit"], written["source_ref"]) == source
    assert out["commit_short"] == "unknown"


@pytest.mark.parametrize("run,decided,needle", [
    (None, {k: v for k, v in DECIDED.items() if k != "source_commit"}, "metadata needs source_commit"),
    (None, {"language": "python", "qmd_version": None},
     "metadata needs version, source_root, source_commit, source_ref"),
    ({**RUN, "version": None}, {"language": "python", "qmd_version": None}, "metadata needs version (null when"),
], ids=["no-run-no-commit", "no-run-nothing", "run-without-version"])
def test_metadata_needs_what_neither_stdin_nor_the_run_gives(tmp_path, run, decided, needle):
    inventory = METADATA_INVENTORY if run is None else {**METADATA_INVENTORY, "run": run}
    paths = _metadata_files(tmp_path, inventory)
    proc = _metadata(paths, decided)
    assert proc.returncode == 1 and needle in json.loads(proc.stderr)["message"]
    assert not paths["target"].exists()
