#!/usr/bin/env python3
"""Tests for skf-extraction-snapshot.py, audit-skill's re-index snapshot.

scan-list writes the provenance map's bounded scan list for the runner's
--files-from; build turns the runner's JSON and the exports read by eye
into extraction-snapshot.json, with a status for every file, a
completeness verdict, the libraries of a stack and the public API outside
the skill's scope, and prints what step 2 acts on (the files to read, the
extraction gaps, the files read after an ast-grep failure) so it never
opens the runner's JSON; relocation-candidates lists the files outside the
scan list that hold a removed name, with one git grep or ccc search per
name (#1131), and relocate adds step 3's relocated exports. The extraction
gaps add the map's entries the runner leaves out (an underscore name)
while their file still declares them (#682), by the verifier's declaration
rule, which a build cannot go without; a module or package entry so
declared is an export of the snapshot instead, its signature read from its
path (#1131). With
--scope-type public-api the build marks each export `public` by the
public-surface rule skf-extraction-inventory.py keeps for create-skill and
update-skill (#702): every export stays, the one problem the rule gives
when it reads no surface is kept, and any other scope type marks nothing
and never loads that helper. An export the map does not record is marked
when the source read is the map's own commit, and the runner's
warnings join the snapshot's. Some tests run the real runner (with the
pinned ast-grep) over a scan list and diff the snapshot with
skf-structural-diff.py, as audit-skill's steps 2 and 3 do. No fixture
holds a namespace re-export (`via: namespace`), so a change to how the
rule reads one cannot flip them.
"""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SCRIPTS = REPO / "skills" / "bmod-skf" / "scripts"
SCRIPT = SCRIPTS / "skf-extraction-snapshot.py"
RUNNER = SCRIPTS / "skf-extract-public-api.py"
DIFF = SCRIPTS / "skf-structural-diff.py"
CLASSIFY = SCRIPTS / "skf-severity-classify.py"

spec = importlib.util.spec_from_file_location("skf_extraction_snapshot", SCRIPT)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
_diff_spec = importlib.util.spec_from_file_location("skf_structural_diff_for_snapshot", DIFF)
diff_mod = importlib.util.module_from_spec(_diff_spec)
_diff_spec.loader.exec_module(diff_mod)
_runner_spec = importlib.util.spec_from_file_location("skf_extract_public_api_for_snapshot", RUNNER)
runner_mod = importlib.util.module_from_spec(_runner_spec)
_runner_spec.loader.exec_module(runner_mod)


def _write(path: Path, data) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes((data if isinstance(data, str) else json.dumps(data)).encode("utf-8"))
    return path


def _tree(root: Path, files: dict[str, str]) -> Path:
    for rel, text in files.items():
        _write(root / rel, text)
    return root


def _run(*argv: str) -> tuple[int, dict]:
    result = subprocess.run([sys.executable, str(SCRIPT), *argv], capture_output=True, text=True,
                            encoding="utf-8", timeout=120, check=False)
    return result.returncode, json.loads(result.stdout)


def _export(name: str, file: str, line: int, **extra) -> dict:
    """A runner export, in the fields skf-extract-public-api.py writes."""
    return {"export_name": name, "source_file": file, "source_line": line, "signature_line": f"def {name}(",
            "signature": f"def {name}(a: int) -> None:", "export_type": "function", "confidence": "T1",
            "extraction_method": "ast-grep", "ast_node_type": "function_definition", **extra}


PROVENANCE = {
    "provenance_version": "2.0",
    "skill_type": "stack",
    "entries": [
        {"export_name": "a", "source_file": "lib-a/a.py", "source_library": "lib-a"},
        {"export_name": "b", "source_file": "lib-b\\b.py", "source_library": "lib-b"},
        {"export_name": "c", "source_file": "lib-b/c.py", "source_library": "lib-b"},
        {"export_name": "gone", "source_file": "lib-a/gone.py", "source_library": "lib-a"},
    ],
    "file_entries": [{"source_file": "scripts/run.sh"}],
}


def test_scan_list_writes_the_bounded_list(tmp_path):
    provenance = _write(tmp_path / "provenance-map.json", PROVENANCE)
    out = tmp_path / "scan-files.json"
    code, line = _run("scan-list", str(provenance), "-o", str(out))
    assert (code, line["status"], line["files"]) == (0, "ok", 5)
    assert json.loads(out.read_text(encoding="utf-8")) == [
        "lib-a/a.py", "lib-a/gone.py", "lib-b/b.py", "lib-b/c.py", "scripts/run.sh"]


def test_every_file_gets_one_status(tmp_path):
    root = _tree(tmp_path / "src", {"lib-a/a.py": "", "lib-b/b.py": "", "lib-b/c.py": "", "scripts/run.sh": ""})
    runner = {"status": "ok", "exports": [_export("a", "lib-a/a.py", 1), _export("b", "lib-b/b.py", 3)],
              "file_issues": [{"file": "lib-b/c.py", "issue": "syntax-errors", "count": 1, "line": 2},
                              {"file": "scripts/run.sh", "issue": "no-recipes"}],
              "recipes": [{"id": "python-public-functions", "truncated": False}], "truncated": False}
    snap = mod.build(root, "Forge", "20260101-000000", PROVENANCE, runner, [], [])
    assert [(f["file"], f["status"], f["issue"], f["exports"]) for f in snap["files"]] == [
        ("lib-a/a.py", "extracted", None, 1),
        ("lib-a/gone.py", "missing", None, 0),
        ("lib-b/b.py", "extracted", None, 1),
        ("lib-b/c.py", "parse-failed", "syntax-errors", 0),
        # only file_entries[] names it: step 3 compares its hash, nothing reads it
        ("scripts/run.sh", "hash-tracked", "no-recipes", 0)]
    assert snap["complete"] is False
    assert snap["files_by_status"] == {"extracted": 2, "read-by-eye": 0, "hash-tracked": 1, "missing": 1,
                                       "parse-failed": 1, "unread": 0}
    assert snap["ast_fallback_files"] == ["lib-b/c.py"]
    # Read by eye, the one file completes the snapshot.
    details = [{"name": "c", "file": "lib-b/c.py", "line": 2, "type": "function", "signature": "def c():"}]
    snap = mod.build(root, "Forge", "20260101-000000", PROVENANCE, runner, ["lib-b/c.py"], details)
    assert snap["complete"] is True
    assert snap["files_by_status"]["read-by-eye"] == 1 and snap["files_by_status"]["hash-tracked"] == 1
    assert snap["ast_fallback_files"] == ["lib-b/c.py"]
    by_name = {e["name"]: e for e in snap["exports"]}
    assert (by_name["c"]["confidence"], by_name["c"]["extraction_method"]) == ("T1-low", "source-read")
    assert (by_name["a"]["confidence"], by_name["a"]["signature"]) == ("T1", "def a(a: int) -> None:")
    assert snap["counts"] == {"exports": 3, "by_type": {"function": 3}, "t1": 2, "t1_low": 1}


def test_a_script_only_file_entries_names_adds_no_export(tmp_path):
    """update-skill keeps file_entries[] out of code extraction, so the map
    records no export there: one the runner finds would read as added."""
    root = _tree(tmp_path / "src", {"lib-a/a.py": "", "scripts/tool.py": "", "README.md": ""})
    provenance = {"entries": [{"export_name": "a", "source_file": "lib-a/a.py"}],
                  "file_entries": [{"source_file": "scripts/tool.py"}, {"source_file": "README.md"}]}
    runner = {"status": "ok", "exports": [_export("a", "lib-a/a.py", 1), _export("main", "scripts/tool.py", 1)],
              "file_issues": [{"file": "README.md", "issue": "no-recipes"}]}
    snap = mod.build(root, "Forge", "t", provenance, runner, [], [])
    assert {f["file"]: f["status"] for f in snap["files"]} == {
        "README.md": "hash-tracked", "lib-a/a.py": "extracted", "scripts/tool.py": "hash-tracked"}
    assert [e["name"] for e in snap["exports"]] == ["a"] and snap["complete"] is True
    assert snap["ast_fallback_files"] == []
    assert any("scripts/tool.py: only file_entries[] names the file" in w for w in snap["warnings"])
    # without a runner (Quick tier), nothing reads them by eye either
    snap = mod.build(root, "Quick", "t", provenance, None, [], [])
    assert [f["file"] for f in snap["files"] if f["status"] == "unread"] == ["lib-a/a.py"]


def test_each_export_carries_its_files_library(tmp_path):
    root = _tree(tmp_path / "src", {"lib-a/a.py": "", "lib-b/b.py": ""})
    runner = {"status": "ok", "exports": [_export("a", "lib-a/a.py", 1), _export("b", "lib-b/b.py", 3)]}
    snap = mod.build(root, "Forge", "t", PROVENANCE, runner, [], [])
    assert [(e["name"], e["source_library"]) for e in snap["exports"]] == [("a", "lib-a"), ("b", "lib-b")]
    # a single skill's map names no library, and no export gets one
    single = {"entries": [{"export_name": "a", "source_file": "lib-a/a.py"}]}
    snap = mod.build(root, "Forge", "t", single, runner, [], [])
    assert [e["name"] for e in snap["exports"]] == ["a"]
    assert "source_library" not in snap["exports"][0]
    assert any("lib-b/b.py: the file is outside the files in scope" in w for w in snap["warnings"])


def test_an_incomplete_run_leaves_files_unread(tmp_path):
    root = _tree(tmp_path / "src", {"lib-a/a.py": "", "lib-b/b.py": "", "lib-b/c.py": ""})
    runner = {"status": "incomplete", "exports": [_export("a", "lib-a/a.py", 1), _export("c", "lib-b/c.py", 1)],
              "errors": [{"reason": "time-limit", "files": 1, "first_file": "lib-b/c.py", "detail": "x",
                          "unread": ["lib-b/c.py"]}]}
    snap = mod.build(root, "Forge+", "t", PROVENANCE, runner, [], [])
    status = {f["file"]: f["status"] for f in snap["files"]}
    # c.py is named unread; b.py has no export, so it may be unread too
    assert (status["lib-a/a.py"], status["lib-b/b.py"], status["lib-b/c.py"]) == ("extracted", "unread", "unread")
    assert snap["complete"] is False and snap["runner_errors"][0]["reason"] == "time-limit"
    # read by eye, they complete it, as files read after an ast-grep failure
    snap = mod.build(root, "Forge+", "t", PROVENANCE, runner, ["lib-b/b.py", "lib-b/c.py"], [])
    assert snap["complete"] is True and snap["ast_fallback_files"] == ["lib-b/b.py", "lib-b/c.py"]


@pytest.mark.parametrize("runner", [None, {"status": "no-ast-grep", "exports": [], "file_issues": []}],
                         ids=["no-runner-result", "no-ast-grep"])
def test_without_a_runner_every_file_is_read_by_eye(runner, tmp_path):
    root = _tree(tmp_path / "src", {"lib-a/a.py": ""})
    provenance = {"entries": [{"export_name": "a", "source_file": "lib-a/a.py"}]}
    snap = mod.build(root, "Quick", "t", provenance, runner, [], [])
    assert [f["status"] for f in snap["files"]] == ["unread"] and snap["complete"] is False
    details = [{"export_name": "a", "source_file": "lib-a/a.py", "source_line": 1}]
    snap = mod.build(root, "Quick", "t", provenance, runner, ["lib-a/a.py"], details)
    assert snap["complete"] is True
    assert [(e["name"], e["confidence"]) for e in snap["exports"]] == [("a", "T1-low")]
    # no file is an ast-grep fallback at Quick tier; above it, all of them are
    assert snap["ast_fallback_files"] == [] and not snap["files"][0]["fallback"]
    snap = mod.build(root, "Forge", "t", provenance, runner, ["lib-a/a.py"], details)
    assert snap["ast_fallback_files"] == ["all files (ast-grep unavailable)"]


def test_a_file_read_for_its_gaps_is_no_ast_grep_fallback(tmp_path):
    """A file the runner extracted and the step then read in full, for an
    extraction gap or a Known Limitation #11 form, is read-by-eye but was
    not read after an ast-grep failure."""
    root = _tree(tmp_path / "src", {"lib-a/a.py": ""})
    provenance = {"entries": [{"export_name": "a", "source_file": "lib-a/a.py"}]}
    runner = {"status": "ok", "exports": [_export("a", "lib-a/a.py", 1)],
              "entry_point_diff": {"extraction_gaps": [
                  {"name": "Hidden", "language": "python", "entry": "lib-a/__init__.py", "file": "lib-a/a.py",
                   "line": 7}]}}
    snap = mod.build(root, "Forge", "t", provenance, runner, [], [])
    assert snap["extraction_gaps"] == [{"name": "Hidden", "file": "lib-a/a.py", "line": 7,
                                        "entry": "lib-a/__init__.py"}]
    details = [{"name": "Hidden", "file": "lib-a/a.py", "line": 7, "type": "const"}]
    snap = mod.build(root, "Forge", "t", provenance, runner, ["lib-a/a.py"], details)
    assert snap["files"][0]["status"] == "read-by-eye" and snap["ast_fallback_files"] == []
    # the name is held now, so no gap is left to read
    assert snap["extraction_gaps"] == []


def test_a_details_export_fills_what_the_runner_lacks(tmp_path):
    root = _tree(tmp_path / "src", {"lib-a/a.py": ""})
    runner = {"status": "ok", "exports": [_export("a", "lib-a/a.py", 1, signature=None, signature_line=None)]}
    details = [{"name": "a", "file": "./lib-a/a.py", "signature": "def a(x)", "confidence": "T1-low"},
               {"name": "", "file": "lib-a/a.py"}]
    snap = mod.build(root, "Forge", "t", PROVENANCE, runner, ["lib-a/a.py"], details)
    (record,) = [e for e in snap["exports"] if e["name"] == "a"]
    assert (record["signature"], record["confidence"]) == ("def a(x)", "T1")
    assert any("name no export or no file" in w for w in snap["warnings"])


def test_cap_hits_and_public_api_outside_scope(tmp_path):
    root = _tree(tmp_path / "src", {"lib-a/a.py": ""})
    runner = {"status": "ok", "exports": [], "truncated": True,
              "recipes": [{"id": "python-public-functions", "truncated": True}, {"id": "x", "truncated": False}],
              "entry_point_diff": {"outside_scope": [
                  {"name": "Zed", "language": "javascript", "entry": "index.ts", "file": "src/new/z.ts", "line": 1},
                  {"name": "Alpha", "language": "javascript", "entry": "index.ts", "file": "src/new/z.ts", "line": 4},
                  {"name": "Beta", "language": "javascript", "entry": "beta.ts", "file": "src/b.ts", "line": 2}]}}
    snap = mod.build(root, "Forge", "t", PROVENANCE, runner, [], [])
    assert (snap["truncated"], snap["cap_hits"]) == (True, ["python-public-functions"])
    assert snap["outside_scope"] == [{"path": "src/b.ts", "names": ["Beta"], "entries": ["beta.ts"]},
                                     {"path": "src/new/z.ts", "names": ["Alpha", "Zed"], "entries": ["index.ts"]}]


def test_degraded_mode_scopes_what_was_read(tmp_path):
    root = _tree(tmp_path / "src", {"a.py": "", "b.py": "", "c.py": ""})
    runner = {"status": "ok", "exports": [_export("a", "a.py", 1)],
              "file_issues": [{"file": "b.py", "issue": "not-utf8"}]}
    snap = mod.build(root, "Forge", "t", None, runner, [], [])
    assert (snap["bounded_scan"], snap["bounded_scan_source"]) == (False, "source-tree-fallback")
    assert [(f["file"], f["status"]) for f in snap["files"]] == [("a.py", "extracted"), ("b.py", "parse-failed")]


def test_degraded_mode_keeps_what_an_incomplete_run_left_unread(tmp_path):
    root = _tree(tmp_path / "src", {"a.py": "", "b.py": ""})
    runner = {"status": "incomplete", "exports": [_export("a", "a.py", 1)],
              "errors": [{"reason": "time-limit", "files": 1, "first_file": "b.py", "detail": "x",
                          "unread": ["b.py"]}]}
    snap = mod.build(root, "Forge", "t", None, runner, [], [])
    assert [(f["file"], f["status"]) for f in snap["files"]] == [("a.py", "extracted"), ("b.py", "unread")]
    assert snap["complete"] is False


def test_the_cli_writes_the_snapshot_and_reports_errors(tmp_path, monkeypatch):
    for name in ("HOME", "USERPROFILE"):  # the temp folder may sit under the real one, as on Windows
        monkeypatch.setenv(name, str(tmp_path / "home"))
    root = _tree(tmp_path / "src", {"lib-a/a.py": ""})
    provenance = _write(tmp_path / "provenance-map.json", {"entries": [{"export_name": "a",
                                                                        "source_file": "lib-a/a.py"}]})
    runner = _write(tmp_path / "extraction.json", {"status": "ok", "exports": [_export("a", "lib-a/a.py", 1)]})
    out = tmp_path / "extraction-snapshot.json"
    code, line = _run("build", "--source-root", str(root), "--tier", "Forge", "--date", "20260101-000000",
                      "--provenance-map", str(provenance), "--extraction", str(runner), "-o", str(out))
    assert (code, line["status"], line["complete"], line["runner_status"]) == (0, "ok", True, "ok")
    assert (line["to_read"], line["extraction_gaps"], line["ast_fallback_files"]) == ([], [], [])
    snap = json.loads(out.read_text(encoding="utf-8"))
    assert (snap["extraction_date"], snap["confidence_tier"], snap["files_scanned"]) == ("2026-01-01T00:00:00Z", "Forge", 1)
    assert snap["source_root"] == root.as_posix()
    bad = _write(tmp_path / "details.json", {"files": "lib-a/a.py"})
    code, line = _run("build", "--source-root", str(root), "--tier", "Forge", "--date", "t",
                      "--details", str(bad), "-o", str(out))
    assert (code, line["status"]) == (2, "error") and "`files` must be a list" in line["error"]
    code, line = _run("build", "--source-root", str(tmp_path / "none"), "--tier", "Forge", "--date", "t",
                      "-o", str(out))
    assert code == 2 and "source root not found" in line["error"]
    code, line = _run("scan-list", str(tmp_path / "missing.json"), "-o", str(out))
    assert code == 2 and "cannot read provenance map" in line["error"]


def test_the_build_line_lists_what_to_read_and_takes_one_details_file_per_worker(tmp_path):
    """Step 2 acts on the printed line alone: the files to read, with their
    status and issue, and the extraction gaps; each worker's file is passed
    with its own --details, and the recorded source root is kept."""
    root = _tree(tmp_path / "tree", {"pkg/a.py": "", "pkg/b.py": "", "pkg/c.py": ""})
    provenance = _write(tmp_path / "provenance-map.json", {"entries": [
        {"export_name": n, "source_file": f"pkg/{n}.py"} for n in ("a", "b", "c")]})
    runner = _write(tmp_path / "extraction.json", {
        "status": "incomplete", "exports": [_export("a", "pkg/a.py", 1)],
        "file_issues": [{"file": "pkg/b.py", "issue": "syntax-errors", "count": 1, "line": 3}],
        "errors": [{"reason": "time-limit", "files": 1, "first_file": "pkg/c.py", "detail": "x",
                    "unread": ["pkg/c.py"]}],
        "entry_point_diff": {"extraction_gaps": [{"name": "G", "language": "python", "entry": "pkg/__init__.py",
                                                  "file": "pkg/a.py", "line": 9}]}})
    out = tmp_path / "extraction-snapshot.json"
    base = ["build", "--source-root", str(root), "--source-path", "/recorded/src", "--tier", "Forge",
            "--date", "t", "--provenance-map", str(provenance), "--extraction", str(runner), "-o", str(out)]
    code, line = _run(*base)
    assert (code, line["runner_status"], line["complete"]) == (0, "incomplete", False)
    assert line["to_read"] == [{"file": "pkg/b.py", "status": "parse-failed", "issue": "syntax-errors"},
                               {"file": "pkg/c.py", "status": "unread", "issue": None}]
    assert [g["name"] for g in line["extraction_gaps"]] == ["G"]
    one = _write(tmp_path / "export-details-1.json", {"files": ["pkg/b.py"], "exports": [
        {"name": "b", "file": "pkg/b.py", "line": 1, "type": "function"}]})
    two = _write(tmp_path / "export-details-2.json", {"files": ["pkg/c.py"], "exports": [
        {"name": "c", "file": "pkg/c.py", "line": 1, "type": "function"},
        {"name": "G", "file": "pkg/a.py", "line": 9, "type": "const"}]})
    code, line = _run(*base, "--details", str(one), "--details", str(two))
    assert (code, line["complete"], line["to_read"], line["extraction_gaps"]) == (0, True, [], [])
    assert line["ast_fallback_files"] == ["pkg/b.py", "pkg/c.py"]
    snap = json.loads(out.read_text(encoding="utf-8"))
    assert snap["source_root"] == "/recorded/src"
    assert sorted(e["name"] for e in snap["exports"]) == ["G", "a", "b", "c"]


# --------------------------------------------------------------------------
# Baseline gaps: map entries the runner leaves out (#682)
# --------------------------------------------------------------------------

# oms-cognee 1.0.0's shape against cognee v1.6.2: the runner drops underscore
# names and module entries, and its own entry-point diff already lists Drop.
COGNEE = {
    "cognee/__init__.py": "from .version import get_cognee_version\n\n__version__ = get_cognee_version()\n",
    "cognee/api/v1/__init__.py": "from cognee.api.v1.visualize import visualize_graph as visualize\n",
    "cognee/api/v1/session/session.py": "def get_session():\n    pass\n",
    "cognee/modules/pipelines/__init__.py": "from .tasks import Task\n",
    "cognee/pipelines/types.py": "class _Drop:\n    pass\n\n\nDrop = _Drop()\n",
    "cognee/run_migrations.py": "def run_migrations():\n    pass\n",
}


def _entry(name: str, file: str, export_type: str, line: int = 1, **extra) -> dict:
    return {"export_name": name, "export_type": export_type, "source_file": file, "source_line": line, **extra}


COGNEE_MAP = {"entries": [
    _entry("__version__", "cognee/__init__.py", "variable", 6),
    _entry("visualize", "cognee/api/v1/__init__.py", "alias", 6),
    _entry("session", "cognee/api/v1/session/session.py", "module"),
    _entry("pipelines", "cognee/modules/pipelines/__init__.py", "module"),
    _entry("Drop", "cognee/pipelines/types.py", "sentinel", 32),
    _entry("run_startup_migrations", "cognee/run_migrations.py", "async_function", 80),
    _entry("run_migrations", "cognee/run_migrations.py", "function"),
]}
COGNEE_RUNNER = {"status": "ok", "exports": [_export("run_migrations", "cognee/run_migrations.py", 1)],
                 "entry_point_diff": {"extraction_gaps": [
                     {"name": "Drop", "language": "python", "entry": "cognee/__init__.py",
                      "file": "cognee/pipelines/types.py", "line": 5}]}}


def test_a_map_entry_the_source_still_declares_is_a_gap(tmp_path):
    """Each entry the snapshot lacks whose file still declares it is a gap
    at its declaration, with the map's export_type: a dunder and an alias
    that renames. A module and a package are exports instead (#1131). A
    name the source no longer declares is a real removal, and Drop, which
    the runner lists, is listed once."""
    root = _tree(tmp_path / "src", COGNEE)
    snap = mod.build(root, "Deep", "t", COGNEE_MAP, COGNEE_RUNNER, [], [])
    assert snap["extraction_gaps"] == [
        {"name": "Drop", "file": "cognee/pipelines/types.py", "line": 5, "entry": "cognee/__init__.py",
         "export_type": "sentinel"},
        {"name": "__version__", "file": "cognee/__init__.py", "line": 3, "entry": None, "export_type": "variable"},
        {"name": "visualize", "file": "cognee/api/v1/__init__.py", "line": 1, "entry": None,
         "export_type": "alias"},
    ]
    modules = {e["name"]: (e["signature"], e["line"]) for e in snap["exports"] if e["type"] == "module"}
    assert modules == {"session": ("module cognee.api.v1.session.session", 1),
                       "pipelines": ("module cognee.modules.pipelines", 1)}
    # read by eye with the gaps' types, they are held and no gap is left
    details = [{"name": g["name"], "file": g["file"], "line": g["line"], "type": g.get("export_type", "sentinel")}
               for g in snap["extraction_gaps"]]
    snap = mod.build(root, "Deep", "t", COGNEE_MAP, COGNEE_RUNNER, [], details)
    assert snap["extraction_gaps"] == [] and snap["complete"] is True


def test_a_gap_needs_a_read_file_that_declares_the_name(tmp_path):
    """No gap for a missing or parse-failed file, a file outside the Python
    and TS/JS families, or a name the snapshot holds at that file under its
    own name or its reexported_as target; one gap per name and file, however
    the map spells the file. A class member is a gap too, since no recipe
    reports one. A file read by eye is checked as an extracted one."""
    root = _tree(tmp_path / "src", {
        "pkg/__init__.py": "__all__ = []\n",
        "pkg/broken.py": "__version__ = '1'\n",
        "pkg/x.go": "package pkg\n\nfunc _hidden() {}\n",
        "pkg/app.py": "class App:\n    def update(self):\n        pass\n",
        "pkg/impl.py": "class _Impl:\n    pass\n\n\nclass _Other:\n    pass\n",
        "pkg/eye.py": "_SECRET = 1\n",
        "pkg/twice.py": "_TOKEN = 1\n",
    })
    provenance = {"reexport_map": {"_Other": "Other"}, "entries": [
        _entry("__version__", "pkg/gone.py", "variable"),
        _entry("__version__", "pkg/broken.py", "variable"),
        _entry("_hidden", "pkg/x.go", "function"),
        _entry("App.update", "pkg/app.py", "method"),
        _entry("App", "pkg/app.py", "class"),
        _entry("_Impl", "pkg/impl.py", "class", reexported_as="Public"),
        _entry("_Other", "pkg/impl.py", "class"),
        _entry("_SECRET", "pkg/eye.py", "constant"),
        _entry("_TOKEN", "pkg/twice.py", "constant"),
        _entry("_TOKEN", "./pkg/twice.py", "constant"),
        _entry("_TOKEN", "pkg\\twice.py", "constant"),
    ]}
    runner = {"status": "ok",
              "exports": [_export("App", "pkg/app.py", 1), _export("Public", "pkg/impl.py", 1),
                          _export("Other", "pkg/impl.py", 5)],
              "file_issues": [{"file": "pkg/broken.py", "issue": "syntax-errors", "count": 1, "line": 1}]}
    snap = mod.build(root, "Forge", "t", provenance, runner, ["pkg/eye.py"], [])
    statuses = {f["file"]: f["status"] for f in snap["files"]}
    assert (statuses["pkg/gone.py"], statuses["pkg/broken.py"], statuses["pkg/eye.py"]) == (
        "missing", "parse-failed", "read-by-eye")
    assert [(g["name"], g["file"], g["line"], g["export_type"]) for g in snap["extraction_gaps"]] == [
        ("App.update", "pkg/app.py", 2, "method"), ("_SECRET", "pkg/eye.py", 1, "constant"),
        ("_TOKEN", "pkg/twice.py", 1, "constant")]
    # no rule reads a Go file: the entry is named in one warning, never dropped in silence
    assert [w for w in snap["warnings"] if "neither Python nor TS/JS" in w] == [
        "1 map entry the snapshot lacks that no rule can check (in a file neither Python nor TS/JS, a file the "
        "declaration lookup does not read, a dotted module name its file's path does not end in, or a class member its file neither declares nor "
        "proves gone), so step 3 may report it removed: "
        "_hidden (pkg/x.go)"]


def test_an_entry_the_lookup_will_not_read_is_named_in_the_warning(tmp_path):
    """A test-named file the declaration lookup skips and a module under another path have no declaring line it can
    give: each is named in the unchecked warning, never dropped in silence (#687 review)."""
    root = _tree(tmp_path / "src", {"pkg/test_util.py": "_helper = 1\n", "pkg/api/v1/__init__.py": ""})
    provenance = {"entries": [_entry("_helper", "pkg/test_util.py", "variable"),
                              _entry("core.v1", "pkg/api/v1/__init__.py", "module")]}
    snap = mod.build(root, "Forge", "t", provenance, {"status": "ok", "exports": []}, [], [])
    assert snap["extraction_gaps"] == []
    (warning,) = [w for w in snap["warnings"] if "no rule can check" in w]
    assert warning.startswith("2 map entries the snapshot lacks that no rule can check")
    assert warning.endswith("may report them removed: _helper (pkg/test_util.py), core.v1 (pkg/api/v1/__init__.py)")


@pytest.mark.parametrize("still", [True, False], ids=["still-declared", "gone"])
def test_an_unchecked_member_is_listed_for_a_by_eye_read(tmp_path, still):
    """The build names each entry no rule can check on the line step 2 acts on, not only in the snapshot's
    warnings: recorded by eye it is held, and left out it stays listed, for step 3 to report
    removed."""
    text = "package a\n\nfunc (a *App) Stop() {}\n" if still else "package a\n\n// Stop is gone\n"
    root = _tree(tmp_path / "src", {"pkg/a.go": text})
    provenance = _write(tmp_path / "map.json", {"entries": [_entry("App.Stop", "pkg/a.go", "method", 3)]})
    extraction = _write(tmp_path / "extraction.json", {"status": "ok", "exports": []})
    build = ["build", "--source-root", str(root), "--tier", "Forge", "--date", "t", "--provenance-map",
             str(provenance), "--extraction", str(extraction), "-o", str(tmp_path / "snapshot.json")]
    listed = [{"name": "App.Stop", "file": "pkg/a.go", "export_type": "method"}]
    code, line = _run(*build)
    assert (code, line["unchecked"], line["extraction_gaps"], line["complete"]) == (0, listed, [], True)
    read = [{"name": "App.Stop", "file": "pkg/a.go", "line": 3, "type": "method"}] if still else []
    details = _write(tmp_path / "details.json", {"files": [], "exports": read})
    code, line = _run(*build, "--details", str(details))
    assert (code, line["unchecked"]) == (0, [] if still else listed)


def test_the_module_rule_is_for_a_module_or_package_entry(tmp_path):
    """A function or class removed from the file named after it is a real
    removal: only a `module` or `package` entry is declared by its file's
    name. An entry with no export_type gives a gap without the key."""
    root = _tree(tmp_path / "src", {
        "pkg/__init__.py": "",
        "pkg/widget.py": "def other():\n    pass\n",
        "pkg/gadget.py": "def other():\n    pass\n",
        "pkg/tools/__init__.py": "",
        "pkg/consts.py": "import os\n\n_LIMIT = 10\n",
    })
    provenance = {"entries": [
        _entry("widget", "pkg/widget.py", "function"),
        _entry("gadget", "pkg/gadget.py", "module"),
        _entry("tools", "pkg/tools/__init__.py", "Package"),
        {"export_name": "_LIMIT", "source_file": "pkg/consts.py", "source_line": 3},
    ]}
    runner = {"status": "ok", "exports": [_export("other", "pkg/widget.py", 1), _export("other", "pkg/gadget.py", 1)]}
    snap = mod.build(root, "Forge", "t", provenance, runner, [], [])
    assert snap["extraction_gaps"] == [{"name": "_LIMIT", "file": "pkg/consts.py", "line": 3, "entry": None}]
    # #1131: the module and the package the map records are exports, their type as the map writes it
    assert [(e["name"], e["type"], e["signature"], e["line"]) for e in snap["exports"] if e["name"] != "other"] == [
        ("gadget", "module", "module pkg.gadget", 1), ("tools", "Package", "module pkg.tools", 1)]


@pytest.mark.parametrize("files,entry,signature", [
    ({"pkg/pipelines/__init__.py": "from .tasks import Task\n"}, ("pipelines", "pkg/pipelines/__init__.py", "module"),
     "module pkg.pipelines"),
    ({"src/utils/index.ts": "export const x = 1;\n"}, ("utils", "src/utils/index.ts", "module"), "module src/utils"),
    ({"src/helpers.ts": "export const y = 1;\n"}, ("helpers", "src/helpers.ts", "MODULE "), "module src/helpers"),
    ({"pkg/io.py": "def read():\n    pass\n"}, ("io", "pkg/io.py", "package"), "module pkg.io"),
], ids=["python-package", "ts-index-module", "ts-module-any-case", "python-module"])
def test_a_module_or_package_gap_is_an_export(tmp_path, files, entry, signature):
    """#1131: the build records a module or package entry its file still
    declares as an export, the signature read from the path (dotted for
    Python, with forward slashes for TS/JS), at line 1, T1-low and read
    from source, with its file's library; the counts and the file's export
    count include it, and no gap is left for a by-eye reader."""
    root = _tree(tmp_path / "src", files)
    name, file, kind = entry
    provenance = {"entries": [_entry(name, file, kind, source_library="lib")]}
    snap = mod.build(root, "Forge", "t", provenance, {"status": "ok", "exports": []}, [], [])
    assert snap["extraction_gaps"] == []
    assert snap["exports"] == [{"name": name, "type": kind, "signature": signature, "file": file, "line": 1,
                                "confidence": "T1-low", "extraction_method": "source-read", "ast_node_type": None,
                                "source_library": "lib"}]
    assert snap["counts"] == {"exports": 1, "by_type": {kind: 1}, "t1": 0, "t1_low": 1}
    assert [(f["file"], f["status"], f["exports"]) for f in snap["files"]] == [(file, "extracted", 1)]
    # the map entry it stands for diffs unchanged
    result = diff_mod.diff_inventories(provenance["entries"], snap["exports"])
    assert (result["removed"], result["added"], result["changed"]) == ([], [], [])


@pytest.mark.parametrize("recorded,expected", [(6, 6), (7, 1), (0, 1), (None, 1), (True, 1), ("6", 1)],
                         ids=["its-line", "past-the-end", "zero", "none", "a-bool", "a-string"])
def test_a_module_keeps_the_line_the_map_records(tmp_path, recorded, expected):
    """A module is its whole file and has no line of its own, so the line the map cites for it (cognee's
    `start_visualization_server`, line 6) is kept while the file has that line: at line 1 it read as a changed
    line. A module whose file is gone is still reported removed."""
    root = _tree(tmp_path / "src", {"pkg/server.py": "import os\n\n\n\n\nx = 1\n"})
    entry = _entry("server", "pkg/server.py", "module", recorded)
    gone = _entry("client", "pkg/client.py", "module", 6)
    snap = mod.build(root, "Forge", "t", {"entries": [entry, gone]}, {"status": "ok", "exports": []}, [], [])
    assert [(e["name"], e["line"]) for e in snap["exports"]] == [("server", expected)]
    result = diff_mod.diff_inventories([entry, gone], snap["exports"])
    assert [e["name"] for e in result["removed"]] == ["client"]
    if expected == recorded:
        assert result["changed"] == []


@pytest.mark.parametrize("date,recorded", [
    ("20261218-193145", "2026-12-18T19:31:45Z"), ("2026-12-18", "2026-12-18"), ("t", "t")])
def test_the_run_stamp_is_recorded_as_utc(tmp_path, date, recorded):
    root = _tree(tmp_path / "src", {"a.py": ""})
    assert mod.build(root, "Forge", date, None, {"status": "ok", "exports": []}, [], [])["extraction_date"] == recorded


# --------------------------------------------------------------------------
# bookkeeping variants: a map entry that is a second name of an export
# --------------------------------------------------------------------------

MOCK = "export function mockChannel(): Channel {\n  return new Channel();\n}\n"


def _committed(root: Path, files: dict[str, str]) -> str:
    """A git work tree at `root` with `files` committed; the commit's hash."""
    _git_tree(root, files)
    env = {**os.environ, "HUSKY": "0"}
    for args in (["-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false", "commit", "-q",
                  "--no-verify", "-m", "x"], ["rev-parse", "HEAD"]):
        done = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=True, timeout=60,
                              env=env)
    return done.stdout.strip()


SOURCE_REPO = "https://example.com/acme/ui"
CLONE = "repos/example.com/acme/ui"  # where SKF keeps its clone of it


def _variant_build(tmp_path, pinned: str, current: str, held: str, name="mockChannel_def", file="src/mock.ts",
                   commit: str | None = None, recorded: bool = True, clone: str = CLONE, **header):
    """A build over a tree with no git of its own, the map's commit in the recorded source root."""
    clone = tmp_path / clone
    sha = _committed(clone, {file: pinned})
    tree = _tree(tmp_path / "tree", {file: current})
    entry = _entry(name, file, "function", 1, params=[], return_type="Channel")
    provenance = {"source_repo": SOURCE_REPO, "source_commit": sha if commit is None else commit, "entries": [entry],
                  **header}
    runner = {"status": "ok", "exports": [_export(held, file, 1, signature=current.splitlines()[0])]}
    snap = mod.build(tree, "Forge", "t", provenance, runner, [], [], recorded_root=clone if recorded else None)
    diff = diff_mod.diff_inventories(provenance["entries"], snap["exports"], variants=diff_mod.variants_from_data(snap))
    return snap, diff


def test_a_second_name_no_source_ever_declared_is_a_variant(tmp_path):
    """storybook 10.3.5's `mockChannel_def`: the file at the map's commit declares `mockChannel` and never names
    `mockChannel_def`, so the entry stands for `mockChannel` and step 3 compares it as that."""
    snap, diff = _variant_build(tmp_path, MOCK, "\n" + MOCK, "mockChannel")
    assert snap["variants"] == [{"name": "mockChannel_def", "base": "mockChannel", "file": "src/mock.ts"}]
    assert (snap["warnings"], snap["unchecked"], snap["extraction_gaps"]) == ([], [], [])
    assert (diff["removed"], diff["added"]) == ([], []) and diff["summary"]["folded_variants"] == 1


@pytest.mark.parametrize("line", ["return /x/.exec(a);", "return db.eval(a);", "return this.vars(a);",
                                  "return my.window.eval(a);"])
def test_a_method_of_that_name_makes_no_name(tmp_path, line):
    """`.exec(` on a regular expression is everywhere in TS/JS: only the bare call can make a name at run time."""
    text = MOCK.replace("return new Channel();", line)
    assert [v["name"] for v in _variant_build(tmp_path, text, text, "mockChannel")[0]["variants"]] == ["mockChannel_def"]


@pytest.mark.parametrize("pinned, current, held, name", [
    ("export function flow_def() {}\nexport function flow() {}\n", "export function flow() {}\n", "flow", "flow_def"),
    ("export function flow_def() {}\n", "export function flow() {}\n", "flow", "flow_def"),
    ("export const a11y_flow = 1;\nexport const flow = 1;\n", "export const flow = 1;\n", "flow", "a11y_flow"),
    ("export const flow_exact = 1, flow = 2;\n", "export const flow = 2;\n", "flow", "flow_exact"),
    ("export const other = 1;\n", "export function flow() {}\n", "flow", "flow_def"),
    ("export const workflow = 1;\n", "export function flow() {}\n", "flow", "flow_def"),
], ids=["dropped-beside-its-base", "renamed-to-its-base", "a-prefix", "a-suffix", "a-base-the-commit-never-had",
        "a-base-inside-a-longer-word"])
def test_a_real_removal_shaped_like_a_variant_is_reported(tmp_path, pinned, current, held, name):
    """cocoindex 0.3.37 exports a real `flow_def`: a name the source declared at the map's commit is no variant,
    whatever its shape, so dropping it or renaming it to its base is a removal."""
    snap, diff = _variant_build(tmp_path, pinned, current, held, name)
    assert snap["variants"] == []
    assert [e["name"] for e in diff["removed"]] == [name]


def test_a_removed_base_takes_its_variant_with_it(tmp_path):
    snap, diff = _variant_build(tmp_path, MOCK, "export function other() {}\n", "other")
    assert snap["variants"] == [] and [e["name"] for e in diff["removed"]] == ["mockChannel_def"]


def test_a_changed_base_is_reported_under_its_own_name(tmp_path):
    snap, diff = _variant_build(tmp_path, MOCK, "export function mockChannel(name: string): Channel {\n}\n",
                                "mockChannel")
    assert len(snap["variants"]) == 1
    assert [(c["name"], c["field"], c["current_value"]) for c in diff["changed"]] == [
        ("mockChannel", "params", ["name: string"])]


def _unproven(snap, diff, name="mockChannel_def", base="mockChannel", file="src/mock.ts"):
    """The entry stays removed, and one warning names it."""
    assert snap["variants"] == [] and [e["name"] for e in diff["removed"]] == [name]
    (warning,) = snap["warnings"]
    assert f"step 3 reports it removed: {name} for {base} ({file})" in warning


@pytest.mark.parametrize("case", ["no-commit", "not-a-hash", "an-option", "unknown-commit", "no-repository"])
def test_a_variant_the_commit_cannot_prove_stays_removed_and_is_named(tmp_path, case):
    commit = {"no-commit": "", "not-a-hash": "HEAD", "an-option": "--batch", "unknown-commit": "0" * 40}.get(case)
    _unproven(*_variant_build(tmp_path, MOCK, MOCK, "mockChannel", commit=commit, recorded=case != "no-repository"))


@pytest.mark.parametrize("header, clone", [
    ({"source_repo": "/home/dev/ui"}, "ui"), ({"source_repo": "./ui"}, CLONE), ({"source_repo": None}, CLONE),
    ({"source_ref": "local"}, CLONE), ({}, "work/ui"), ({}, "repos/example.com/other/ui"),
], ids=["a-folder", "a-relative-folder", "no-repository-named", "read-as-local", "a-remote-read-from-another-folder",
        "another-repositorys-clone"])
def test_a_map_of_a_local_folder_proves_nothing(tmp_path, header, clone):
    """Update Skill reads a local folder as it stands and records its HEAD: a `flow_def` that was never committed is
    in the map and not in the commit, so its absence there says nothing."""
    _unproven(*_variant_build(tmp_path, MOCK, MOCK, "mockChannel", clone=clone, **header))


@pytest.mark.parametrize("file, more", [
    ("src/mock.ts", "export * from './more';"), ("src/mock.ts", "const a = 1; export * from './more';"),
    ("src/mock.js", "module.exports = require('./more');"), ("src/mock.js", "exports[`${n}_def`] = f;"),
    ("src/mock.js", "Object.assign(module.exports, made);"), ("src/mock.js", "Object.defineProperty(exports, n, {});"),
    ("src/mock.js", "eval(made);"), ("src/mock.js", "window.eval(made);"), ("src/mock.js", "globalThis.eval(made);"),
    ("src/mock.js", "globalThis.window.eval(made);"),
], ids=["star-export", "star-export-after-a-statement", "commonjs-whole-module", "computed-key", "assigned",
        "defined", "eval", "eval-of-the-window", "eval-of-the-global-object", "eval-through-both"])
def test_a_js_file_that_gives_names_it_does_not_hold_proves_nothing(tmp_path, file, more):
    _unproven(*_variant_build(tmp_path, f"{MOCK}{more}\n", MOCK, "mockChannel", file=file), file=file)


@pytest.mark.parametrize("more", [
    "from .more import *", "globals()[f'{n}_def'] = flow", "setattr(module, n + '_def', flow)",
    "builtins.setattr(module, n + '_def', flow)",
    "def __getattr__(name):\n    return flow", "sys.modules[__name__].__dict__.update(made)",
    "builtins.globals()[f'{n}_def'] = flow", "builtins.vars()[f'{n}_def'] = flow", "builtins.exec(code)",
    "__builtins__.eval(code)",
], ids=["star-import", "globals", "setattr", "setattr-of-a-module", "module-getattr", "module-dict",
        "globals-of-builtins", "vars-of-builtins", "exec-of-builtins", "eval-of-builtins"])
def test_a_python_file_that_gives_names_it_does_not_hold_proves_nothing(tmp_path, more):
    flow = "def flow() -> Channel:\n    pass\n"
    _unproven(*_variant_build(tmp_path, f"{flow}\n\n{more}\n", flow, "flow", "flow_def", "lib/flow.py"),
              "flow_def", "flow", "lib/flow.py")


def test_a_dotted_name_is_no_variant(tmp_path):
    """The class declared `run_def` at the map's commit, where the text names `App.run` and never `App.run_def`: a
    member the source dropped is a removal."""
    pinned = "export class App {\n  run() {}\n  run_def() {}\n}\nApp.run(1);\n"
    snap, diff = _variant_build(tmp_path, pinned, pinned.replace("  run_def() {}\n", ""), "App.run", "App.run_def")
    assert snap["variants"] == [] and [e["name"] for e in diff["removed"]] == ["App.run_def"]


# --------------------------------------------------------------------------
# same declarations: a `const` or `component` entry the runner reads as a function
# --------------------------------------------------------------------------

CARD = "export const Card: FC<Props> = (props) => {\n  return null;\n};\n"
LIST = "export function Card(\n  /* 1) */ a: A,\n  b: B,\n): C {\n  return a;\n}\n"
CALLBACK = "export const Card = (\n  /* 1) */ cb = () => {},\n  b: B,\n): C => {\n  return cb;\n};\n"
# Functions whose body opens with no brace, each with the end of its last line and another one.
BARE_BODIES = {
    "a-chain": ("export const Card = (a: string) =>\n  a\n    .trim()\n    .toLowerCase();\n", ".toLowerCase()",
                '.split(",")'),
    "a-chain-from-its-own-line": ("export const Card = (a: string) => a.trim()\n  .toLowerCase();\n", ".toLowerCase()",
                                  '.split(",")'),
    "a-ternary": ('export const Card = (a: string) =>\n  a\n    ? "a"\n    : "b";\n', '"b"', "undefined"),
    "jsx": ("export const Card: FC<Props> = (props) =>\n  <Foo\n    a={1}\n    b={2}\n  />;\n", "b={2}", "b={props}"),
    "jsx-in-parentheses": ("export const Card: FC<Props> = (props) => (\n  <p>\n    <i>1</i>\n  </p>\n);\n", "<i>1</i>",
                           "<b>1</b>"),
    "jsx-longer-than-a-signature": ("export const Card: FC<Props> = (props) => (\n  <Foo\n" + "    x\n" * 45
                                    + "    a={1}\n  />\n);\n", "a={1}", "a={props}"),
}


def _same(tmp_path, then: str, now: str, name="Card", file="src/Card.tsx", kind="component", clone=CLONE, held=None,
          signature=None, runner_type="function", params=("props: Props",), return_type=None, **header):
    """(the snapshot's same_declarations, the type rows of step 3's diff) for a map entry of `kind` whose file was
    `then` at the map's commit and is `now` today, with the signature the runner writes for `name`."""
    root = tmp_path / clone
    sha = _committed(root, {file: then})
    tree = _tree(tmp_path / "tree", {file: now})
    rows = now.split("\n")
    line = next((n for n, row in enumerate(rows) if f" {name}" in row), 0)
    if signature is None:
        signature = runner_mod._declaration_signature(rows, line, "tsx")
    provenance = {"source_repo": SOURCE_REPO, "source_commit": sha, "entries": [
        _entry(held or name, file, kind, line + 1, params=list(params), return_type=return_type)], **header}
    runner = {"status": "ok", "exports": [_export(name, file, line + 1, export_type=runner_type,
                                                  signature=signature)]}
    snap = mod.build(tree, "Forge", "t", provenance, runner, [], [], recorded_root=root)
    diff = diff_mod.diff_inventories(provenance["entries"], snap["exports"], variants=diff_mod.variants_from_data(snap),
                                     same=diff_mod.same_from_data(snap))
    return snap["same_declarations"], [c["baseline_value"] for c in diff["changed"] if c["field"] == "type"]


def test_at_the_maps_own_commit_only_a_function_is_asked_for(tmp_path):
    """There read_differently[] tells of an entry of any other kind, as it always did; beside one, in any order, a
    `component` the runner reads as a function is still that function."""
    file, root = "src/Card.tsx", tmp_path / CLONE
    sha, rows = _committed(root, {file: CARD}), CARD.split("\n")
    exports = [{"name": "Card", "file": file, "type": "function", "signature": runner_mod._declaration_signature(
        rows, next(n for n, row in enumerate(rows) if " Card" in row), "tsx")}]

    def same(kinds, at_commit):
        provenance = {"source_repo": SOURCE_REPO, "source_commit": sha, "entries": [_entry("Card", file, kind, 1) for kind in kinds]}
        pinned = mod._Pinned(provenance, [root], None)
        return mod._same_declarations(provenance, pinned, mod._Alike(pinned, root), [], exports, exports, at_commit)

    card = [{"name": "Card", "file": file}]
    assert [same(["type"], True), same(["type", "component"], True), same(["component", "type"], True)] == [[], card, card]
    assert same(["type"], False) == card


@pytest.mark.parametrize("kind", ["const", "component"])
@pytest.mark.parametrize("then, now", [
    (CARD, "import x from 'y';\n\n" + CARD),
    (CARD, CARD.replace("return null", "return <p />")),
    ("export function Card({ a, b }: Props) {\n}\n", "export function Card({\n  a,\n  b,\n}:  Props) {\n}\n"),
    ("export const Card = () => {\n};\n", "export const Card = () => {\n};\n"),
    ("export const Card = async (a: string): Promise<void> => {\n};\n",
     "export const Card = async (a: string): Promise<void> => {\n};\n"),
    ("export const Card = (a: string) =>\n  a.trim();\n", "export const Card = (a: string) =>\n  a.trim();\n"),
    ("export function Card(a: string): string { return a; }\n", "export function Card(a: string): string { return a; }\n"),
    ("export const Card = a => a.trim();\n", "export const Card = a => a.trim();\n"),
    ("export const Card = (a = '**/*.ts') => {\n};\n", "export const Card = (a = '**/*.ts') => {\n};\n"),
    ("export function Card<T extends { a: 1 }>(a: T): T {\n}\n", "export function Card<T extends { a: 1 }>(a: T): T {\n}\n"),
    (LIST, "// up\n" + LIST),
], ids=["moved-down", "another-body", "a-declaration-split-over-lines", "no-parameter", "async", "body-on-the-next-line",
        "one-line-body", "no-parentheses", "a-glob", "a-type-parameter", "a-list-cut-in-a-comment"])
def test_an_unchanged_declaration_is_listed_and_drops_the_row(tmp_path, then, now, kind):
    assert _same(tmp_path, then, now, kind=kind) == ([{"name": "Card", "file": "src/Card.tsx"}], [])


@pytest.mark.parametrize("then, now", [
    (CARD, CARD.replace("FC<Props>", "FC<Other>")),
    (CARD, CARD.replace("(props)", "(props, ref)")),
    ("export class Card extends React.Component<Props> {\n}\n", CARD),
    ("export const Card = forwardRef<HTMLElement, Props>((props, ref) => {\n});\n", CARD),
    ("export const Card = 1;\n", "export const Card = () => {\n};\n"),
    ("// " + CARD + "export const Card: FC<Other> = (props) => {\n};\n", CARD),
    ("/*\n" + CARD + "*/\nexport const Card: FC<Other> = (props) => {\n};\n", CARD),
    ("function made() {\n" + CARD + "}\n", CARD),
    ("export const other = 1;\n", CARD),
    (CARD, CARD + "export namespace Card {\n  export const x = 1;\n}\n"),
    ("export function Card(a: string): string;\nexport function Card(a: number): string;\n",
     "export function Card(a: string): string;\nexport function Card(a: boolean): string;\n"),
    ("export const Card = (a: string)\n  : string => {\n};\n", "export const Card = (a: string)\n  : number => {\n};\n"),
    ("export function Card(a: string)\n  : string {\n}\n", "export function Card(a: string)\n  : number {\n}\n"),
    ("export function Card(a: string): A |\n  B {\n}\n", "export function Card(a: string): A |\n  C {\n}\n"),
    ("export function Card(): {\n  a: string;\n} {\n}\n", "export function Card(): {\n  a: number;\n} {\n}\n"),
    ("export const Card = (): () =>\n  string => {\n};\n", "export const Card = (): () =>\n  number => {\n};\n"),
    ("export const Card: FC<Props> =\n  (props) => {\n};\n", "export const Card: FC<Props> =\n  async (props) => {\n};\n"),
    ("export const Card = (a: string) =>\n  (b: string) => {\n};\n",
     "export const Card = (a: string) =>\n  (b: number) => {\n};\n"),
    ("export const Card = (a: string) => a.trim();\n", "export const Card = (a: string) => Number(a);\n"),
    ("export const Card = (a: string) =>\n  (b: string) => {\n  return a;\n};\n",
     "export const Card = (a: string) =>\n  (b: string) => {\n  return b;\n};\n"),
    ("export const Card = (a: string) => (b: string) => {\n  return a;\n};\n",
     "export const Card = (a: string) => (b: string) => {\n  return b;\n};\n"),
    ("export const Card = (a: string) =>\nfunction made() {\n  return a;\n};\n",
     "export const Card = (a: string) =>\nfunction made() {\n  return 1;\n};\n"),
    (LIST, LIST.replace("b: B", "b: string,\n  c: number").replace("): C", "): D")),
    (LIST.replace("/* 1) */ a: A", "a = /\\)/"),
     LIST.replace("/* 1) */ a: A", "a = /\\)/").replace("b: B", "b: string").replace("): C", "): D")),
    (LIST.replace("/* 1) */", "/** 1) {@link B} */"),
     LIST.replace("/* 1) */", "/** 1) {@link B} */").replace("b: B", "b: string").replace("): C", "): D")),
    (CALLBACK, CALLBACK.replace("b: B", "b: string").replace("): C", "): D")),
    (CALLBACK.replace("/* 1) */", "a = /\\)/,"),
     CALLBACK.replace("/* 1) */", "a = /\\)/,").replace("b: B", "b: string").replace("): C", "): D")),
    *((text, text.replace("b: B", "b: string").replace("): C", "): D")) for text in (
        CALLBACK.replace("/* 1) */", "a = /\\)/,").replace("= (", f"= {start}(") for start in ("async ", "<T,>"))),
    ("export const Card = (a: string) => // made\nfunction made() {\n  return a;\n};\n",
     "export const Card = (a: string) => // made\nfunction made() {\n  return 1;\n};\n"),
    ("export const Card = (a: string) => new\nclass K {\n  a = 1;\n};\n",
     "export const Card = (a: string) => new\nclass K {\n  a = 2;\n};\n"),
], ids=["props-type", "a-parameter", "was-a-class", "was-a-forwarded-ref",
        "was-a-value", "a-line-comment", "a-block-comment", "a-nested-one", "not-there", "a-namespace-added",
        "an-overload", "return-type-on-the-next-line", "a-declarations-return-type-on-the-next-line", "a-cut-union",
        "a-cut-object-type", "a-cut-function-type", "an-arrow-on-the-next-line", "a-returned-function",
        "a-body-with-no-braces", "a-returned-functions-body", "a-returned-functions-body-on-its-line",
        "a-statement-whose-end-is-not-found",
        "a-list-cut-in-a-comment", "a-list-cut-in-a-regular-expression",
        "a-list-cut-before-a-link", "an-arrows-list-cut-in-a-comment", "an-arrows-list-cut-in-a-regular-expression",
        "an-async-arrows-list", "a-generic-arrows-list",
        "a-comment-hides-the-open-arrow", "a-class-made-on-the-next-line"])
def test_what_the_commit_does_not_prove_keeps_its_row(tmp_path, then, now):
    """Each is a CRITICAL `component` against `function` row without the list: a missed change is worse than a false
    row, so only the same whole declaration drops it."""
    assert _same(tmp_path, then, now) == ([], ["component"])


@pytest.mark.parametrize("text, was, now", BARE_BODIES.values(), ids=BARE_BODIES)
def test_a_body_with_no_brace_is_compared_to_its_end(tmp_path, text, was, now):
    """uitripled's `sanitizeSlug` is a chain over six lines: a change on its last line moves what it returns, and the
    runner's signature ends long before it. Its declaration is the same only when the whole statement is, whatever
    the next one became."""
    after = "\n/** Next. */\nexport const after = 1;\n"
    assert _same(tmp_path / "changed", text + after, text.replace(was, now) + after) == ([], ["component"])
    assert _same(tmp_path / "same", text + after, "// up\n" + text + after.replace("= 1", "= 2")) == (
        [{"name": "Card", "file": "src/Card.tsx"}], [])


@pytest.mark.parametrize("comment", [
    "// Counts the rest.", "// -----", "// Helpers =====", "// One,\n\n// two:", "/** Next. */", "/* Next,\n * or so:\n */",
    "/* eslint-disable no-x */\n// Next.\n/**\n * The next one.\n */", "",
], ids=["a-sentence", "a-rule", "a-heading", "two", "a-jsdoc", "a-block", "each-kind", "none"])
@pytest.mark.parametrize("after", ["export const after = 1;\n", ""], ids=["then-a-statement", "at-the-end"])
def test_the_comments_after_a_body_with_no_brace_are_no_part_of_it(tmp_path, comment, after):
    """71 of the 721 such functions storybook 11.0.7 exports are followed by a comment that ends in a period or a
    dash, which read as a statement that goes on, so each kept its false row. Nor is a comment inside one."""
    text = "export const Card = (a: string) =>\n  // a note\n  a.trim();\n"
    listed = ([{"name": "Card", "file": "src/Card.tsx"}], [])
    assert _same(tmp_path / "same", f"{text}\n{comment}\n{after}", f"{text}\n{comment}\n{after}") == listed
    assert _same(tmp_path / "edited", f"{text}\n{comment}\n{after}", f"{text}\n// Another one.\n{after}") == listed
    for was, now, rows in (("trim()", "trimEnd()", ([], ["component"])), ("a note", "a word", listed)):
        assert _same(tmp_path / now[:6], f"{text}\n{comment}\n{after}",
                     f"{text.replace(was, now)}\n{comment}\n{after}") == rows


@pytest.mark.parametrize("last, now", [
    ("  /* 1 */ a.trim() /* 2 */", "  /* 1 */ a.trimEnd() /* 2 */"), ("  a.trim() /* 2 */", "  a.trimEnd() /* 2 */"),
    ("  a\n  /* 1 */ .trim() /* 2\n */", "  a\n  /* 1 */ .trimEnd() /* 2\n */"),
    ("  a\n  /* 1 */ .trim();", "  a\n  /* 1 */ .trimEnd();"),
    ("  a\n  .trim() /* 2\n */", "  a\n  .trimEnd() /* 2\n */"),
], ids=["between-two", "before-one", "before-one-of-two-rows", "after-one", "before-the-only-one"])
def test_code_beside_a_comment_is_compared(tmp_path, last, now):
    text = "export const Card = (a: string) =>\n{}\nexport const after = 1;\n"
    assert _same(tmp_path, text.format(last), text.format(now)) == ([], ["component"])


@pytest.mark.parametrize("text, was, now", [
    ("`${a}\n//# sourceMappingURL=data:,${b}`;\n", "${b}`", "${made(b)}`"),
    ("`${a}\n//# sourceMappingURL=data:,${b}`;\n", "`;", "`.split(a);"),
    ("`\n/* ${a} 200\n`;\n// Next: src/**/\n", "200", "301"),
    ("`\n/* ${a} 200\n* / 1 */`;\n", "200", "301"), ("`\n${a} 200\n`; /* two\n rows */\n", "200", "301"),
], ids=["a-line-comments-start", "what-follows-the-template", "a-block-comments-start", "a-whole-block-comment",
        "a-comment-after-it"])
def test_what_a_template_literal_holds_is_no_comment(tmp_path, text, was, now):
    """Its last row can read as a comment, so a real change there read CLEAN."""
    text = f"export const Card = (a: string, b: string) => {text}"
    after = "\nexport const after = 1;\n"
    assert _same(tmp_path / "same", text + after, text + after) == ([{"name": "Card", "file": "src/Card.tsx"}], [])
    assert _same(tmp_path / "changed", text + after, text.replace(was, now) + after) == ([], ["component"])


@pytest.mark.parametrize("close", ["</p>", " />"])
def test_jsx_text_that_reads_as_a_comment_is_compared(tmp_path, close):
    text = f"export const Card = (a: string) => <p title={{a}}>\n  // {{a}}{close};\nexport const after = 1;\n"
    assert _same(tmp_path / "same", text, text) == ([{"name": "Card", "file": "src/Card.tsx"}], [])
    assert _same(tmp_path / "changed", text, text.replace("// {a}", "// {a.length}")) == ([], ["component"])


@pytest.mark.parametrize("last", ["a.trim(); // don't.", "a.trim(); // One,", '"https://a.b/" + a;', '"a // b";'])
def test_a_comment_on_the_last_row_leaves_the_proof(tmp_path, last):
    text = f"export const Card = (a: string) => {last}\nexport const after = 1;\n"
    assert _same(tmp_path, text, text) == ([{"name": "Card", "file": "src/Card.tsx"}], [])


@pytest.mark.parametrize("last", ['"a // b" +', '"a // b" + // c', "a + // don't", "/'/ + // it's",
                                  "'a // b' +", "`a // b` +"],
                         ids=["in-a-string", "in-a-string-and-after-it", "with-a-quote", "after-a-lone-quote",
                              "in-single-quotes", "in-a-template"])
def test_a_row_that_goes_on_beside_two_slashes_proves_nothing(tmp_path, last):
    text = f"export const Card = (a: string) => {last}\nfunction made() {{\n  return 1;\n}};\n"
    assert _same(tmp_path, text, text.replace("return 1", "return 2")) == ([], ["component"])


@pytest.mark.parametrize("then, now, return_type", [
    ("export const Card = (a: number): number => {\n};\n", "export const Card = (a: number) => {\n};\n", "number"),
    ("export const Card = (a: number) => {\n};\n", "export const Card = async (a: number) => {\n};\n", None),
], ids=["a-dropped-return-type", "became-async"])
def test_a_const_the_source_changed_keeps_its_row(tmp_path, then, now, return_type):
    """The entry lists what the source declared, so no other row tells the change: only `const` against `function`."""
    assert _same(tmp_path, then, now, kind="const", params=["a: number"], return_type=return_type) == ([], ["const"])


@pytest.mark.parametrize("case", [
    {"source_commit": "0" * 40}, {"source_repo": "/home/dev/ui"}, {"source_ref": "local"}, {"clone": "work/ui"},
], ids=["no-commit", "a-folder", "read-as-local", "another-folder"])
def test_an_unchanged_declaration_with_no_proof_keeps_its_row_and_warns_of_nothing(tmp_path, case):
    assert _same(tmp_path, CARD, CARD, **case) == ([], ["component"])


@pytest.mark.parametrize("change, listed", [("", True), (" + b", False)], ids=["the-same", "changed-past-the-cut"])
def test_a_declaration_the_runner_cut_is_compared_as_it_cuts_it(tmp_path, change, listed):
    """A line longer than the runner's record holds: a cut signature is no other declaration."""
    line = "export const Card = (a: string) => a" + " + a" * 4000
    now = line + change + ";\n"
    signature = runner_mod.cut_line(now.strip(), now.index("Card"))
    assert len(signature) < 2300
    same, rows = _same(tmp_path, line + ";\n", now, signature=signature)
    assert (same, rows) == (([{"name": "Card", "file": "src/Card.tsx"}], []) if listed else ([], ["component"]))


def test_the_spacing_of_a_cut_declaration_makes_no_other_one(tmp_path):
    then = "export const Card = (a: string) => { return a" + " + a" * 4000 + " };\n"
    now = then.replace(" };", "   };")
    signature = runner_mod.cut_line(now.strip(), now.index("Card"))
    assert signature != runner_mod.cut_line(then.strip(), then.index("Card"))
    assert _same(tmp_path, then, now, signature=signature) == ([{"name": "Card", "file": "src/Card.tsx"}], [])


def test_a_long_declaration_on_ordinary_lines_is_the_same_one(tmp_path):
    """The runner keeps it whole, however long it is."""
    text = "export function Card(\n" + "".join(f"  a{i}: {{ {'x' * 300}: string }},\n" for i in range(35)) + "): void {}\n"
    signature, wide = runner_mod._joined_declaration(text.split("\n"), 0, "tsx")
    assert len(signature) > 10000 and not wide
    assert _same(tmp_path, text, text, signature=signature) == ([{"name": "Card", "file": "src/Card.tsx"}], [])


@pytest.mark.parametrize("cut", [False, True])
def test_beside_a_cut_signature_stands_what_was_read_from_the_whole_line(cut):
    runner = _export("go", "src/a.ts", 1, params=[{"name": "a"}], return_type="void", **({"signature_cut": True} if cut else {}))
    export = mod._runner_export(runner)
    assert export.get("declared") == ({"params": [{"name": "a"}], "return_type": "void"} if cut else None)
    assert not {"params", "return_type"} & export.keys()  # the export's own entry is compared as it always was


def test_a_proven_second_name_is_listed_under_its_base(tmp_path):
    assert _same(tmp_path, CARD, CARD, held="Card_def") == ([{"name": "Card", "file": "src/Card.tsx"}], [])


def test_only_an_entry_of_another_kind_than_the_runners_is_listed(tmp_path):
    flow, card = "def flow():\n    pass\n", [{"name": "Card", "file": "src/Card.tsx"}]
    assert _same(tmp_path / "py", flow, flow, "flow", "lib/flow.py", "const") == (
        [{"name": "flow", "file": "lib/flow.py"}], [])
    assert _same(tmp_path / "kind", CARD, CARD, kind="function")[0] == []
    assert _same(tmp_path / "runner", CARD, CARD, runner_type="const") == (card, [])


@pytest.mark.parametrize("gone", ["skf-extract-public-api.py", "skf-severity-classify.py", "skf-source-tree.py"])
def test_a_helper_the_proof_needs_that_is_missing_proves_nothing(tmp_path, gone):
    """A build that used to finish without the helper still does, and step 3 keeps the row."""
    alone = tmp_path / "scripts"
    alone.mkdir()
    for name in ("skf-extraction-snapshot.py", "skf-load-provenance.py", "skf-verify-provenance-completeness.py",
                 "skf-extract-public-api.py", "skf-severity-classify.py", "skf-source-tree.py", "skf-source-root.py"):
        if name != gone:
            shutil.copy2(SCRIPTS / name, alone / name)
    sha = _committed(tmp_path / CLONE, {"src/Card.tsx": CARD})
    provenance = _write(tmp_path / "map.json", {"source_repo": SOURCE_REPO, "source_commit": sha, "entries": [
        _entry("Card", "src/Card.tsx", "component")]})
    runner = _write(tmp_path / "run.json", {"status": "ok", "exports": [
        _export("Card", "src/Card.tsx", 1, signature=CARD.splitlines()[0])]})
    out = tmp_path / "snapshot.json"
    result = subprocess.run([sys.executable, str(alone / "skf-extraction-snapshot.py"), "build", "--source-root",
                             str(tmp_path / CLONE), "--tier", "Forge", "--date", "t", "--provenance-map",
                             str(provenance), "--extraction", str(runner), "-o", str(out)],
                            capture_output=True, text=True, encoding="utf-8", timeout=120, check=False)
    assert result.returncode == 0, result.stdout + result.stderr
    snap = json.loads(out.read_text(encoding="utf-8"))
    assert (snap["same_declarations"], snap["warnings"], snap["counts"]["exports"]) == ([], [], 1)


@pytest.mark.parametrize("signature", ["", "export const Card: FC<Props> = (props) => <p />"], ids=["none", "another"])
def test_the_proof_is_the_sources_whatever_signature_the_runner_gave(tmp_path, signature):
    assert _same(tmp_path / "same", CARD, CARD, signature=signature) == ([{"name": "Card", "file": "src/Card.tsx"}], [])
    assert _same(tmp_path / "changed", CARD, CARD.replace("FC<Props>", "FC<Other>"), signature=signature) == (
        [], ["component"])


def test_the_search_for_passed_on_names_is_linear():
    started = time.monotonic()
    assert mod.UNSEEN_NAMES_RE.search("\n" * 200_000 + "x") is None
    assert time.monotonic() - started < 5


def test_the_cli_finds_the_commit_in_the_recorded_source_root(tmp_path):
    """--source-root is audit-skill's private tree, which holds only the audited commit; --source-path is the clone
    the map was compiled from, relative to --project-root or not. The printed line carries the warnings."""
    sha = _committed(tmp_path / "project" / CLONE, {"src/mock.ts": MOCK})
    tree = _tree(tmp_path / "tree", {"src/mock.ts": MOCK})
    provenance = _write(tmp_path / "map.json", {"source_repo": SOURCE_REPO, "source_commit": sha, "entries": [
        _entry("mockChannel_def", "src/mock.ts", "function")]})
    extraction = _write(tmp_path / "extraction.json", {"status": "ok", "exports": [
        _export("mockChannel", "src/mock.ts", 1, signature=MOCK.splitlines()[0])]})
    build = ["build", "--source-root", str(tree), "--tier", "Forge", "--date", "t", "--provenance-map",
             str(provenance), "--extraction", str(extraction), "-o", str(tmp_path / "snapshot.json")]
    code, line = _run(*build, "--source-path", CLONE, "--project-root", str(tmp_path / "project"))
    snap = json.loads((tmp_path / "snapshot.json").read_text(encoding="utf-8"))
    assert (code, line["warnings"], [v["base"] for v in snap["variants"]]) == (0, [], ["mockChannel"])
    code, line = _run(*build)
    snap = json.loads((tmp_path / "snapshot.json").read_text(encoding="utf-8"))
    assert (code, snap["variants"]) == (0, [])
    assert line["warnings"] == snap["warnings"] and "mockChannel_def for mockChannel" in line["warnings"][0]


def test_a_module_export_sorts_among_the_runner_exports(tmp_path):
    root = _tree(tmp_path / "src", {"pkg/__init__.py": "def a():\n    pass\n", "pkg/z.py": "def b():\n    pass\n"})
    provenance = {"entries": [_entry("a", "pkg/__init__.py", "function", 1), _entry("pkg", "pkg/__init__.py", "package"),
                              _entry("b", "pkg/z.py", "function", 1)]}
    runner = {"status": "ok", "exports": [_export("a", "pkg/__init__.py", 1), _export("b", "pkg/z.py", 1)]}
    snap = mod.build(root, "Forge", "t", provenance, runner, [], [])
    assert [(e["name"], e["file"]) for e in snap["exports"]] == [
        ("a", "pkg/__init__.py"), ("pkg", "pkg/__init__.py"), ("b", "pkg/z.py")]
    assert [f["exports"] for f in snap["files"]] == [2, 1]
    assert snap["counts"]["exports"] == 3 and snap["extraction_gaps"] == []


@pytest.mark.parametrize("files,entry,line", [
    ({"pkg/__init__.py": "", "pkg/v1/__init__.py": "from .x import y\n\n\n\napi = make_api()\n"},
     ("api", "pkg/v1/__init__.py", "module"), 5),
    ({"types/foo.d.ts": "export declare function foo(): void;\n"}, ("foo", "types/foo.d.ts", "module"), 1),
], ids=["declared-at-line-5", "not-its-files-module"])
def test_a_module_gap_found_elsewhere_stays_a_gap(tmp_path, files, entry, line):
    """#1131 review 1: only a gap at line 1 of the file that is its module
    or package is recorded; one found at a declaration on another line, or
    in a file whose module has another name (`types/foo.d.ts` is `foo.d`),
    stays a gap for the by-eye reader, never the wrong module at line 1."""
    root = _tree(tmp_path / "src", files)
    name, file, kind = entry
    snap = mod.build(root, "Forge", "t", {"entries": [_entry(name, file, kind)]}, {"status": "ok", "exports": []},
                     [], [])
    assert snap["extraction_gaps"] == [{"name": name, "file": file, "line": line, "entry": None, "export_type": kind}]
    assert snap["exports"] == [] and snap["counts"]["exports"] == 0


def test_a_file_an_incomplete_run_left_unread_is_not_checked(tmp_path):
    root = _tree(tmp_path / "src", {"pkg/a.py": "def a():\n    pass\n", "pkg/slow.py": "__version__ = '1'\n"})
    provenance = {"entries": [_entry("a", "pkg/a.py", "function"), _entry("__version__", "pkg/slow.py", "variable")]}
    runner = {"status": "incomplete", "exports": [_export("a", "pkg/a.py", 1)],
              "errors": [{"reason": "time-limit", "files": 1, "first_file": "pkg/slow.py", "detail": "x",
                          "unread": ["pkg/slow.py"]}]}
    snap = mod.build(root, "Forge", "t", provenance, runner, [], [])
    assert [f["status"] for f in snap["files"]] == ["extracted", "unread"]
    assert snap["extraction_gaps"] == []


def test_without_a_runner_a_file_read_by_eye_is_checked(tmp_path):
    """At Quick tier every file is read by eye: an entry the reader left out
    while the file declares it is a gap there too."""
    root = _tree(tmp_path / "src", {"pkg/__init__.py": "__version__ = '1.0'\n\n\ndef run():\n    pass\n"})
    provenance = {"entries": [_entry("__version__", "pkg/__init__.py", "variable"),
                              _entry("run", "pkg/__init__.py", "function", 4)]}
    details = [{"name": "run", "file": "pkg/__init__.py", "line": 4, "type": "function"}]
    snap = mod.build(root, "Quick", "t", provenance, None, ["pkg/__init__.py"], details)
    assert snap["extraction_gaps"] == [{"name": "__version__", "file": "pkg/__init__.py", "line": 1, "entry": None,
                                        "export_type": "variable"}]
    # an unread file is not checked before it is read
    snap = mod.build(root, "Quick", "t", provenance, None, [], [])
    assert snap["extraction_gaps"] == []


def test_the_runners_gaps_are_one_per_name_and_file(tmp_path):
    root = _tree(tmp_path / "src", {"pkg/a.py": ""})
    runner = {"status": "ok", "exports": [], "entry_point_diff": {"extraction_gaps": [
        {"name": "G", "language": "python", "entry": "pkg/__init__.py", "file": "pkg/a.py", "line": 3},
        {"name": "G", "language": "python", "entry": "pkg/sub/__init__.py", "file": "pkg/a.py", "line": 3}]}}
    snap = mod.build(root, "Forge", "t", {"entries": []}, runner, [], [])
    assert snap["extraction_gaps"] == [{"name": "G", "file": "pkg/a.py", "line": 3, "entry": "pkg/__init__.py"}]


@pytest.mark.parametrize("verifier", [
    None, "raise RuntimeError('broken install')\n", "def other():\n    pass\n",
    "def baseline_gaps(*args):\n    return [], []\ndef declared_line(*args):\n    return None\n"],
    ids=["missing", "raises", "no-declared-line", "no-module-name"])
def test_a_verifier_that_cannot_load_is_a_build_error(tmp_path, verifier):
    """The declaration rule is the verifier's: a snapshot helper installed
    without it beside it, with one that fails to load whatever it raises,
    or with one that has no declared_line or (#1131 review 2) no
    _module_name stops with exit 2 and the error JSON instead of listing
    no baseline gap."""
    alone = tmp_path / "scripts"
    alone.mkdir()
    for name in ("skf-extraction-snapshot.py", "skf-load-provenance.py", "skf-source-root.py"):
        shutil.copy2(SCRIPTS / name, alone / name)
    if verifier is not None:
        _write(alone / "skf-verify-provenance-completeness.py", verifier)
    root = _tree(tmp_path / "src", COGNEE)
    provenance = _write(tmp_path / "provenance-map.json", COGNEE_MAP)
    runner = _write(tmp_path / "extraction.json", COGNEE_RUNNER)
    out = tmp_path / "extraction-snapshot.json"
    result = subprocess.run([sys.executable, str(alone / "skf-extraction-snapshot.py"), "build", "--source-root",
                             str(root), "--tier", "Forge", "--date", "t", "--provenance-map", str(provenance),
                             "--extraction", str(runner), "-o", str(out)],
                            capture_output=True, text=True, encoding="utf-8", timeout=120, check=False)
    line = json.loads(result.stdout)
    assert (result.returncode, line["status"]) == (2, "error"), result.stdout + result.stderr
    assert line["error"].startswith("cannot load skf-verify-provenance-completeness.py beside "
                                    "skf-extraction-snapshot.py: ")
    assert "Traceback" not in result.stderr and not out.exists()


# --------------------------------------------------------------------------
# Public surface: a public-api skill's exports marked by the shared rule (#702)
# --------------------------------------------------------------------------

INVENTORY = SCRIPTS / "skf-extraction-inventory.py"
_inv_spec = importlib.util.spec_from_file_location("skf_extraction_inventory_for_snapshot", INVENTORY)
inventory = importlib.util.module_from_spec(_inv_spec)
_inv_spec.loader.exec_module(inventory)

# A public-api package: its entry point re-exports `connect` and exports `logger`, a name no recipe finds (read by
# eye at the gap); `helper`, `legacy` and `main` are internal, and the map, written before create-skill kept a
# public-api map to the surface, holds `legacy`. The runner names `main`'s file with a backslash and gives its
# language, the only way to know an extension-less file's family.
SURFACE_TREE = {"pkg/__init__.py": "", "pkg/client.py": "", "pkg/util.py": "", "pkg/cli": ""}
SURFACE_MAP = {"entries": [
    _entry("connect", "pkg/client.py", "function"), _entry("legacy", "pkg/util.py", "function", 9),
    _entry("run", "pkg/cli", "function"), _entry("version", "pkg/__init__.py", "function")]}
SURFACE_RUNNER = {
    "status": "ok", "scope": {"type": None, "include": []},
    "exports": [_export("connect", "pkg/client.py", 1, language="python"),
                _export("helper", "pkg/util.py", 5, language="python"),
                _export("legacy", "pkg/util.py", 9, language="python"),
                _export("main", "pkg\\cli", 2, language="python")],
    "entry_points": {"status": "barrel", "by_language": {"python": "barrel"}, "unresolved": []},
    "entry_point_diff": {
        "public": [{"name": "connect", "language": "python", "entry": "pkg/__init__.py", "via": "re-export",
                    "from": ".client", "local": None, "file": "pkg/client.py", "line": 1}],
        "internal": [{"name": n, "language": "python", "source_file": f, "source_line": 1}
                     for n, f in (("helper", "pkg/util.py"), ("legacy", "pkg/util.py"), ("main", "pkg/cli"))],
        "extraction_gaps": [{"name": "logger", "language": "python", "entry": "pkg/__init__.py",
                             "file": "pkg/__init__.py", "line": 3}],
        "outside_scope": []},
}
LOGGER = {"name": "logger", "file": "pkg/__init__.py", "line": 3, "type": "variable", "signature": "logger = log()"}


def _surface_build(tmp_path, runner=SURFACE_RUNNER, scope_type="public-api", tier="Forge", details=(LOGGER,)):
    root = _tree(tmp_path / "src", SURFACE_TREE)
    return mod.build(root, tier, "t", SURFACE_MAP, runner, [], list(details), scope_type=scope_type)


def test_public_api_marks_each_export_by_the_public_surface_rule(tmp_path):
    """The marks are the rule's: a re-exported name and a gap read by eye (no language: the family of its file's
    extension) are public, the rest of a barrel family is not, an extension-less file is marked by the language
    the runner gave its export, and every export stays, a map-held one off the surface (`legacy`) too."""
    snap = _surface_build(tmp_path)
    assert {e["name"]: e["public"] for e in snap["exports"]} == {
        "connect": True, "helper": False, "legacy": False, "logger": True, "main": False}
    assert snap["public_surface"] == {"problem": None, "marked_not_public": 3}
    # the marks change nothing else: the same exports, counts and statuses as a build with no scope type
    plain = _surface_build(tmp_path, scope_type=None)
    assert plain["public_surface"] is None
    for export in snap["exports"]:
        export.pop("public")
    snap["public_surface"] = None
    assert snap == plain
    assert plain["counts"] == {"exports": 5, "by_type": {"function": 4, "variable": 1}, "t1": 4, "t1_low": 1}


def test_a_family_with_no_barrel_is_left_unmarked_and_reads_as_added(tmp_path):
    """The rule marks only a family whose entry points are a barrel: a Go export beside the Python barrel carries
    no `public` key, so the not-public count is the barrel family's and the diff still reports it added."""
    tree = {**SURFACE_TREE, "pkg/ext.go": ""}
    provenance = {"entries": [*SURFACE_MAP["entries"], _entry("Old", "pkg/ext.go", "function")]}
    runner = {**SURFACE_RUNNER, "exports": [*SURFACE_RUNNER["exports"], _export("Old", "pkg/ext.go", 1, language="go"),
                                            _export("Fresh", "pkg/ext.go", 5, language="go")]}
    snap = mod.build(_tree(tmp_path / "src", tree), "Forge", "t", provenance, runner, [], [LOGGER],
                     scope_type="public-api")
    by_name = {e["name"]: e for e in snap["exports"]}
    assert "public" not in by_name["Fresh"] and "public" not in by_name["Old"]
    assert snap["public_surface"] == {"problem": None, "marked_not_public": 3}
    result = diff_mod.diff_inventories(provenance["entries"], snap["exports"])
    assert [a["name"] for a in result["added"]] == ["Fresh", "logger"]
    assert [n["name"] for n in result["not_public"]] == ["helper", "main"]


def test_a_module_record_is_marked_like_any_export(tmp_path):
    """#1131: the build marks the module records it adds by the same rule:
    `client` is no name the barrel exports, so it is marked not public, and
    counted, yet it pairs with its map entry and the diff reports nothing."""
    provenance = {"entries": [*SURFACE_MAP["entries"], _entry("client", "pkg/client.py", "module")]}
    snap = mod.build(_tree(tmp_path / "src", SURFACE_TREE), "Forge", "t", provenance, SURFACE_RUNNER, [], [LOGGER],
                     scope_type="public-api")
    (client,) = [e for e in snap["exports"] if e["name"] == "client"]
    assert (client["signature"], client["public"]) == ("module pkg.client", False)
    assert snap["public_surface"] == {"problem": None, "marked_not_public": 4}
    result = diff_mod.diff_inventories(provenance["entries"], snap["exports"])
    assert "client" not in {r["name"] for bucket in ("added", "removed", "changed", "not_public")
                            for r in result[bucket]}


@pytest.mark.parametrize("scope_type", [None, "full-library", "component-library", "specific-modules"])
def test_any_other_scope_type_marks_nothing(tmp_path, scope_type):
    snap = _surface_build(tmp_path, scope_type=scope_type)
    assert snap["public_surface"] is None
    assert not any("public" in e for e in snap["exports"])


def _no_surface(case: str) -> dict | None:
    if case == "quick":
        return None
    if case == "no-ast-grep":
        return {"status": "no-ast-grep", "exports": [], "scope": {"type": None},
                "entry_points": {"status": None, "by_language": {}, "unresolved": []}, "entry_point_diff": None}
    runner = json.loads(json.dumps(SURFACE_RUNNER))
    error = {"reason": "time-limit", "files": 1, "first_file": "pkg/util.py", "detail": "x", "unread": []}
    if case == "incomplete":
        runner.update(status="incomplete", errors=[error])
    elif case == "errors":
        runner["errors"] = [error]
    else:
        # a star import of a module no file here holds: which names it passes on is unknown
        runner["entry_points"]["unresolved"] = [{"entry": "pkg/__init__.py", "name": "*", "from": ".gone",
                                                 "file": "pkg/__init__.py"}]
    return runner


@pytest.mark.parametrize("case", ["quick", "no-ast-grep", "incomplete", "errors", "unresolved"])
def test_with_no_surface_nothing_is_marked_and_the_rule_says_why(tmp_path, case):
    """No runner JSON (Quick tier), a runner that could not run, an incomplete run, one with errors, or an entry
    point the runner could not trace: the rule reads no surface, so every export is kept unmarked (step 3 then
    reports each one the map lacks as added), and `public_surface.problem` is the rule's own reason."""
    runner = _no_surface(case)
    snap = _surface_build(tmp_path, runner=runner, tier="Quick" if case == "quick" else "Forge")
    assert not any("public" in e for e in snap["exports"])
    _surface, problem = inventory.public_surface({**(runner or {}), "scope": {"type": "public-api"}})
    assert problem and snap["public_surface"] == {"problem": problem, "marked_not_public": 0}
    if case in ("quick", "no-ast-grep"):
        assert problem.startswith("the recipe runner gave no entry-point diff")


def test_one_untraced_name_leaves_the_rest_of_the_surface_marked(tmp_path):
    """A name an entry point re-exports from a module no file here holds (a compiled module, another package)
    blocks nothing: the snapshot marks the rest as it would with no unresolved item."""
    plain = _surface_build(tmp_path / "plain", runner=SURFACE_RUNNER, tier="Forge")
    runner = json.loads(json.dumps(SURFACE_RUNNER))
    runner["entry_points"]["unresolved"] = [{"entry": "pkg/__init__.py", "name": "GPUPool", "from": "._core",
                                             "file": "pkg/__init__.py"}]
    snap = _surface_build(tmp_path / "untraced", runner=runner, tier="Forge")
    assert snap["public_surface"] == plain["public_surface"] == {"problem": None, "marked_not_public": 3}
    assert [e.get("public") for e in snap["exports"]] == [e.get("public") for e in plain["exports"]]


def test_the_build_line_carries_the_public_surface(tmp_path):
    """Step 2 reads the surface state from the line it prints; the scope type compares in any case."""
    root = _tree(tmp_path / "src", SURFACE_TREE)
    provenance = _write(tmp_path / "provenance-map.json", SURFACE_MAP)
    runner = _write(tmp_path / "extraction.json", SURFACE_RUNNER)
    details = _write(tmp_path / "export-details-1.json", {"files": [], "exports": [LOGGER]})
    out = tmp_path / "extraction-snapshot.json"
    base = ["build", "--source-root", str(root), "--tier", "Forge", "--date", "t", "--provenance-map", str(provenance),
            "--details", str(details), "-o", str(out)]
    code, line = _run(*base, "--extraction", str(runner), "--scope-type", "Public-API")
    assert (code, line["public_surface"]) == (0, {"problem": None, "marked_not_public": 3})
    assert json.loads(out.read_text(encoding="utf-8"))["public_surface"] == line["public_surface"]
    # Quick tier: no runner JSON, so the rule's own problem, and no mark
    code, line = _run(*base, "--scope-type", "public-api")
    assert code == 0 and line["public_surface"]["problem"].startswith("the recipe runner gave no entry-point diff")
    assert not any("public" in e for e in json.loads(out.read_text(encoding="utf-8"))["exports"])
    code, line = _run(*base, "--extraction", str(runner))
    assert (code, line["public_surface"]) == (0, None)


def test_only_public_api_loads_the_inventory_helper(tmp_path):
    """A snapshot helper installed without skf-extraction-inventory.py beside it builds any other scope type as
    before; a public-api build cannot mark without the rule, so it stops with exit 2 and the error JSON."""
    alone = tmp_path / "scripts"
    alone.mkdir()
    for name in ("skf-extraction-snapshot.py", "skf-load-provenance.py", "skf-source-root.py",
                 "skf-verify-provenance-completeness.py"):
        shutil.copy2(SCRIPTS / name, alone / name)
    root = _tree(tmp_path / "src", SURFACE_TREE)
    provenance = _write(tmp_path / "provenance-map.json", SURFACE_MAP)
    runner = _write(tmp_path / "extraction.json", SURFACE_RUNNER)
    out = tmp_path / "extraction-snapshot.json"
    for scope_type, code in (("component-library", 0), ("public-api", 2)):
        result = subprocess.run([sys.executable, str(alone / "skf-extraction-snapshot.py"), "build", "--source-root",
                                 str(root), "--tier", "Forge", "--date", "t", "--provenance-map", str(provenance),
                                 "--extraction", str(runner), "--scope-type", scope_type, "-o", str(out)],
                                capture_output=True, text=True, encoding="utf-8", timeout=120, check=False)
        line = json.loads(result.stdout)
        assert result.returncode == code, result.stdout + result.stderr
        if code:
            assert line["error"].startswith("cannot load skf-extraction-inventory.py beside skf-extraction-snapshot.py")
        else:
            assert line["public_surface"] is None


def test_relocate_adds_a_removed_name_found_outside_the_scope(tmp_path):
    """Step 3's relocation check: the runner's exports over the candidate
    files join the snapshot only under a removed name, from a file outside
    the scope, with the removed entry's library, and the counts follow."""
    root = _tree(tmp_path / "src", {"lib-a/a.py": "", "lib-b/b.py": "", "lib-b/c.py": ""})
    runner = {"status": "ok", "exports": [_export("a", "lib-a/a.py", 1), _export("b", "lib-b/b.py", 3),
                                          _export("c", "lib-b/c.py", 1)]}
    snapshot = _write(tmp_path / "extraction-snapshot.json", mod.build(root, "Forge+", "t", PROVENANCE, runner, [], []))
    diff = _write(tmp_path / "structural-diff.json", {"removed": [
        {"name": "gone", "file": "lib-a/gone.py", "line": 1, "source_library": "lib-a"}]})
    found = _write(tmp_path / "relocations.json", {"status": "ok", "exports": [
        _export("gone", "lib-a/util/moved.py", 4), _export("other", "lib-a/util/moved.py", 9),
        _export("gone", "lib-b/b.py", 7)]})
    code, line = _run("relocate", str(snapshot), "--diff", str(diff), "--extraction", str(found))
    assert (code, line["added"], line["names"]) == (0, 1, ["gone"])
    snap = json.loads(snapshot.read_text(encoding="utf-8"))
    (moved,) = [e for e in snap["exports"] if e["name"] == "gone"]
    assert (moved["file"], moved["line"], moved["source_library"], moved["confidence"]) == (
        "lib-a/util/moved.py", 4, "lib-a", "T1")
    assert snap["counts"]["exports"] == 4 and snap["relocations"] == [
        {"name": "gone", "file": "lib-a/util/moved.py", "line": 4}]
    # run again, it finds the export already there and writes nothing
    code, line = _run("relocate", str(snapshot), "--diff", str(diff), "--extraction", str(found))
    assert (code, line["added"]) == (0, 0)
    code, line = _run("relocate", str(snapshot), "--diff", str(diff), "--extraction", str(tmp_path / "none.json"))
    assert code == 2 and "cannot read runner result" in line["error"]


# --------------------------------------------------------------------------
# unsourced: an entry that names no source file
# --------------------------------------------------------------------------

USE = "def use():\n    pass\n"
CHUNK = "class Chunk:\n    pass\n"


def _fileless(tmp_path, then: dict[str, str], now: dict[str, str | None], name="Chunk", clone=CLONE, spoil=None,
              held=(), **header):
    """(the snapshot, step 3's diff) of a map with an entry for `use` and one for `name` that names no file, whose
    source held the files `then` at the map's commit and has the changes `now` today."""
    root = tmp_path / clone
    sha = _committed(root, {"pkg/api.py": USE, **then})
    for file, text in now.items():
        (root / file).unlink() if text is None else _write(root / file, text)
    if spoil:
        blob = subprocess.run(["git", "-C", str(root), "rev-parse", f"{sha}:{spoil}"], capture_output=True, text=True,
                              check=True, timeout=60).stdout.strip()
        stored = root / ".git/objects" / blob[:2] / blob[2:]
        stored.chmod(0o644)  # git stores an object read-only, which Windows refuses to delete
        stored.unlink()
    provenance = {"source_repo": SOURCE_REPO, "source_commit": sha, "entries": [
        _entry("use", "pkg/api.py", "function"), *held, {"export_name": name, "export_type": "class"}], **header}
    runner = {"status": "ok", "exports": [_export("use", "pkg/api.py", 1)] + [
        _export(e["export_name"], e["source_file"], 9, export_type=e["export_type"]) for e in held]}
    snap = mod.build(root, "Deep", "t", provenance, runner, [], [])
    return snap, _rediff(provenance["entries"], snap)


def _rediff(entries: list[dict], snap: dict, own_commit: bool = False) -> dict:
    """Step 3's diff; with `own_commit` as it is, else as at any other commit, where a proof alone keeps a row out."""
    return diff_mod.diff_inventories(entries, snap["exports"], variants=diff_mod.variants_from_data(snap),
                                     unsourced=diff_mod.unsourced_from_data(snap),
                                     at_commit=diff_mod.at_commit_from_data(snap) if own_commit else frozenset())


@pytest.mark.parametrize("then, now, name, held", [
    ({}, {"pkg/api.py": USE + "\n"}, "Chunk", False),
    ({"pkg/types.py": "class Chunks:\n    pass\n"}, {}, "Chunk", False),
    ({"pkg/types.py": CHUNK}, {"pkg/api.py": USE + "\n"}, "Chunk", True),
    ({"pkg/types.py": CHUNK, "pkg/other.py": CHUNK}, {}, "Chunk", True),
], ids=["never-there", "inside-a-longer-word", "what-held-it-is-unchanged", "held-twice"])
def test_an_entry_with_no_file_leaves_removed_only_on_proof(tmp_path, then, now, name, held):
    """uitripled's `RegistryItemType` stands nowhere in the source at the map's commit, so the source dropped nothing;
    nor did it when every file that held the name is the same today."""
    snap, diff = _fileless(tmp_path, then, now, name)
    assert snap["unsourced"] == [{"name": name, "held_at_commit": held}]
    assert (diff["removed"], [e["name"] for e in diff["no_source_file"]]) == ([], [name])


@pytest.mark.parametrize("today, held", [(CHUNK, [{"name": "Chunk", "held_at_commit": True}]), (USE, []), (None, [])],
                         ids=["unchanged", "changed", "gone"])
def test_the_tree_read_need_not_hold_the_maps_commit(tmp_path, today, held):
    """A newer upstream is read in a tree that holds its one commit, and the map's is in SKF's clone."""
    clone = tmp_path / CLONE
    sha = _committed(clone, {"pkg/api.py": USE, "pkg/types.py": CHUNK})
    tree = tmp_path / "tree"
    _committed(tree, {"pkg/api.py": USE + "\n", **({"pkg/types.py": today} if today else {})})
    provenance = {"source_repo": SOURCE_REPO, "source_commit": sha, "entries": [
        _entry("use", "pkg/api.py", "function"), {"export_name": "Chunk", "export_type": "class"}]}
    assert mod.build(tree, "Deep", "t", provenance, None, [], [], recorded_root=clone)["unsourced"] == held


@pytest.mark.parametrize("then, now, case", [
    ({"pkg/types.py": CHUNK}, {"pkg/types.py": None}, {}),
    ({"pkg/types.py": CHUNK}, {"pkg/types.py": "class Piece:\n    pass\n"}, {}),
    ({"pkg/types.py": CHUNK}, {"pkg/types.py": CHUNK + "\n"}, {}),
    ({"pkg/types.py": CHUNK, "pkg/other.py": CHUNK}, {"pkg/other.py": None}, {}),
    ({"pkg/types.py": CHUNK, "pkg/other.py": CHUNK}, {"pkg/types.py": USE}, {}),
    ({"pkg/types.py": "class App:\n    def run(self): pass\n"}, {"pkg/types.py": "class App: pass\n"},
     {"name": "App.run"}),
    ({"pkg/types.py": "def flow(): pass\n"}, {"pkg/types.py": "x = 1\n"}, {"name": "flow_def"}),
    ({}, {}, {"source_commit": "0" * 40}), ({}, {}, {"source_ref": "local"}), ({}, {}, {"clone": "work/ui"}),
    ({"pkg/types.py": CHUNK}, {"pkg/types.py": "x = 1\n"}, {"spoil": "pkg/types.py"}),
], ids=["its-file-is-gone", "renamed", "its-file-changed", "one-of-two-is-gone", "one-of-two-changed", "a-member",
        "a-second-names-base", "no-commit", "read-as-local", "another-folder", "a-file-git-cannot-read"])
def test_an_entry_with_no_file_and_no_proof_stays_removed(tmp_path, then, now, case):
    """A removal main reports as CRITICAL never becomes CLEAN. git exits as for no match when it cannot read a file
    of the commit, as in a clone made without its blobs."""
    snap, diff = _fileless(tmp_path, then, now, **case)
    assert (snap["unsourced"], diff["no_source_file"]) == ([], [])
    assert [e["name"] for e in diff["removed"]] == [case.get("name", "Chunk")]


INDEX = "export function use() {}\n"


@pytest.mark.parametrize("then, now, where", [
    ({"src/index.ts": "export * from 'zod';\n" + INDEX}, {"src/index.ts": INDEX}, "src/index.ts:1"),
    ({"src/index.ts": "export * from 'zod';\n"}, {}, "src/index.ts:1"),
    ({"src/all.ts": "export type * from '@scope/lib/types';\n"}, {"src/all.ts": None}, "src/all.ts:1"),
    ({"src/index.ts": "export * from 'zod';\n", "README.md": "Takes a `Chunk`.\n"}, {"src/index.ts": INDEX},
     "src/index.ts:1"),
    ({"pkg/all.py": "import os\n\nfrom pydantic.fields import *\n"}, {"pkg/all.py": "x = 1\n"}, "pkg/all.py:3"),
    ({"pkg/api.py": USE + "\nglobals()[f'{n}hunk'] = use\n"}, {"pkg/api.py": USE}, "pkg/api.py:4"),
    ({"pkg/__init__.py": "def __getattr__(name):\n    return made[name]\n"}, {"pkg/__init__.py": "x = 1\n"},
     "pkg/__init__.py:1"),
    ({"src/index.js": "module.exports = require('zod');\n"}, {"src/index.js": "x = 1;\n"}, "src/index.js:1"),
], ids=["a-star-export-dropped", "a-star-export-kept", "of-types-in-any-file", "a-readme-holds-the-name",
        "a-star-import", "made-in-a-file-the-map-names", "made-in-a-packages-index", "a-commonjs-module-whole"])
def test_a_name_the_source_need_not_hold_is_not_proven(tmp_path, then, now, where):
    """`export * from 'zod'` gives `ZodType` and no file holds the word, so dropping that line read CLEAN, and with
    the line still there the note said to remove a right entry."""
    snap, diff = _fileless(tmp_path, then, now)
    at = {"file": where.split(":")[0], "line": int(where.split(":")[1])}
    assert (snap["unsourced"], snap["unseen_names"]) == ([], [{"name": "Chunk", **at}])
    assert [(e["name"], e["unseen_in"]) for e in diff["removed"]] == [("Chunk", at)] and diff["no_source_file"] == []


@pytest.mark.parametrize("held, star, files", [
    ("pkg/numpy/more.py", "pkg/numpy/__init__.py", ["pkg/__init__.py"]),
    ("pkg/numpy/more.py", "pkg/all.py", ["pkg/__init__.py"]),
    ("pkg/numpy/more.py", "pkg/numpy/__init__.py", []),
    ("pkg/json/more.py", "pkg/all.py", []),
    ("pkg/more.py", "pkg/__init__.py", ["tests/numpy/test_a.py"]),
    ("pkg/more.py", "pkg/__init__.py", ["examples/numpy.py"]),
    ("pkg/more.py", "pkg/__init__.py", ["docs/numpy/a/conf.py"]),
    ("pkg/more.py", "pkg/__init__.py", ["scripts/json.py"]),
    ("pkg/more.py", "pkg/__init__.py", ["json.py"]),
    ("tools/src/lib/more.py", "pkg/__init__.py", ["tools/src/lib/__init__.py", "tools/numpy/a.py"]),
    ("src/pkg/more.py", "src/pkg/compat/numpy.py", ["src/pkg/__init__.py"]), ("pkg/more.py", "numpy.py", []),
    ("more.py", "__init__.py", []), ("pkg/more.py", "pkg/__init__.py", ["numpy/README.md"]),
], ids=["in-a-package-of-its-name", "beside-a-folder-of-its-name", "in-no-package", "of-the-standard-library",
        "a-test-folder", "an-example", "a-docs-folder", "a-script", "a-file-at-the-root", "above-a-source-root",
        "a-wrapper-of-its-name", "a-wrapper-at-the-root", "the-root-is-a-package", "a-folder-with-no-python"])
@pytest.mark.parametrize("kept", [False, True], ids=["dropped", "kept"])
def test_a_folder_or_a_file_of_a_packages_name_is_not_that_package(tmp_path, held, star, files, kept):
    """torch/multiprocessing takes its names from the standard library's module, not from itself, and a package never
    imports what stands in tests/numpy as `numpy`. Dropping such a line read CLEAN."""
    line = f"from {'json' if 'json' in held + ''.join(files) else 'numpy'} import *\n"
    snap, diff = _fileless(tmp_path, {held: USE, **dict.fromkeys(files, ""), star: line},
                           {star: line if kept else "x = 1\n"}, held=(_entry("more", held, "function", 9),))
    assert ([e["name"] for e in diff["removed"]], diff["no_source_file"]) == (["Chunk"], [])
    assert snap["unseen_names"] == [{"name": "Chunk", "file": star, "line": 1}]


def test_the_users_git_settings_do_not_change_what_is_read(tmp_path, monkeypatch):
    """`grep.column` puts one more field before the text of a line."""
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(_write(tmp_path / "gitconfig", "[grep]\n\tcolumn = true\n")))
    snap, _ = _fileless(tmp_path, {"src/index.ts": "export * from 'zod';\n"}, {})
    assert snap["unseen_names"] == [{"name": "Chunk", "file": "src/index.ts", "line": 1}]


@pytest.mark.parametrize("held, star, then", [
    ("src/lib/api.py", "src/lib/all.py", {"src/lib/__init__.py": ""}),
    ("python/lib/api.py", "tests/test_a.py", {"python/lib/__init__.py": ""}),
    ("src/lib/api.py", "src/lib/all.py", {}),
    ("lib.py", "tests/test_a.py", {}), ("src/lib.py", "tests/test_a.py", {}),
    ("core/src/lib/api.py", "server/pkg/lib/__init__.py", {"core/src/lib/__init__.py": ""}),
], ids=["under-src", "above-a-mapped-file", "a-namespace-package", "a-module", "a-module-under-src",
        "wrapped-by-one-of-its-name"])
def test_a_package_the_import_can_find_is_the_repositorys_own(tmp_path, held, star, then):
    snap, _ = _fileless(tmp_path, {held: USE, **then, star: "from lib import *\n"}, {},
                        held=(_entry("lib", held, "function", 9),))
    assert (snap["unsourced"], snap["unseen_names"]) == ([{"name": "Chunk", "held_at_commit": False}], [])


def test_a_package_that_passes_on_its_own_module_is_the_repositorys_own(tmp_path):
    """A package does not take its names from itself, but it may from a module below it."""
    files = {"compat/donn\u00e9e/core.py": USE}
    for at, (line, own) in enumerate((("from donn\u00e9e import *\n", False), ("from donn\u00e9e.core import *\n", True))):
        snap, _ = _fileless(tmp_path / str(at), {**files, "compat/donn\u00e9e/__init__.py": line}, {})
        assert (snap["unseen_names"] == []) is own


def test_the_list_of_files_is_read_at_the_first_python_star_import(tmp_path, monkeypatch):
    seen, real = [], mod._Pinned._own_packages
    monkeypatch.setattr(mod._Pinned, "_own_packages", lambda self, mapped: seen.append(1) or real(self, mapped))
    _fileless(tmp_path / "none", {"src/index.ts": "export * from './api';\n", "pkg/all.py": "from .api import *\n"}, {})
    assert seen == []
    star = "from pkg.api import *\n"
    snap, _ = _fileless(tmp_path / "two", {"pkg/__init__.py": "", "pkg/a.py": star, "pkg/b.py": star}, {})
    assert seen == [1] and snap["unseen_names"] == []


def test_the_maps_paths_may_start_below_the_repositorys_root(tmp_path):
    root = tmp_path / CLONE
    sha = _committed(root, {"sub/src/lib/__init__.py": "", "sub/src/lib/api.py": USE, "tests/a.py": "from lib import *\n"})
    provenance = {"source_repo": SOURCE_REPO, "source_commit": sha, "entries": []}
    newer = tmp_path / "newer"
    _committed(newer, {"a.py": ""})
    for tree, file, own in ((root / "sub", "src/lib/api.py", True), (root / "sub", "lib/api.py", False),
                            (newer, "sub/src/lib/api.py", True)):
        assert (mod._Pinned(provenance, [tree, root]).unseen_in({file}) is None) is own


@pytest.mark.parametrize("then", [
    {"src/index.ts": "export * from './more';\nexport * from '@/lib/more';\nexport * as zod from 'zod';\n"},
    {"src/index.ts": "export * from '@ui/lib/more';\n", "packages/lib/package.json": '{\n  "name": "@ui/lib"\n}\n'},
    {"pkg/__init__.py": "from .more import *\nfrom pkg.more import *\n"},
    {"tests/helpers.py": "", "tests/conftest.py": "", "tests/test_a.py": "from tests.helpers import *\nfrom conftest import *\n"},
    {"tests/test_use.py": "monkeypatch.setattr(api, 'use', made)\n", "bin/run.js": "eval(made);\n"},
    {"src/index.ts": "const m = /x/.exec(a);\n", "docs/index.md": "export * from 'zod';\n"},
], ids=["a-file-of-its-own", "a-package-of-its-own", "a-module-of-its-own", "its-own-test-modules", "made-in-another-file", "no-such-line"])
def test_a_line_that_gives_no_unseen_export_leaves_the_proof(tmp_path, then):
    """uitripled passes on its own workspace package, whose files hold each name; a test or a script gives none."""
    snap, _ = _fileless(tmp_path, then, {})
    assert (snap["unsourced"], snap["unseen_names"]) == ([{"name": "Chunk", "held_at_commit": False}], [])


def test_a_search_git_cannot_finish_proves_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(mod, "UNSEEN_LINES", "(")
    snap, diff = _fileless(tmp_path, {}, {})
    assert (snap["unsourced"], snap["unseen_names"], [e["name"] for e in diff["removed"]]) == ([], [], ["Chunk"])


def test_a_map_whose_entries_all_name_no_file_is_not_looked_up(tmp_path, monkeypatch):
    monkeypatch.setattr(mod, "_unsourced", lambda *_: pytest.fail("looked up"))
    entries = [{"export_name": "use"}, {"export_name": "Chunk"}]
    assert mod.build(tmp_path, "Forge", "t", {"entries": entries}, None, [], [])["unsourced"] == []


def _found(*files: str) -> dict:
    return {"status": "ok", "exports": [_export("Chunk", file, 1, export_type="class") for file in files]}


@pytest.mark.parametrize("held, found, places", [
    ((), ("pkg/types.py", "pkg/other.py"), ["pkg/other.py", "pkg/types.py"]),
    ((_entry("Chunk", "pkg/api.py", "class", 9),), ("pkg/types.py",), ["pkg/api.py", "pkg/types.py"]),
], ids=["twice-off-the-scan-list", "beside-an-entry-of-the-name"])
def test_a_name_found_in_several_places_adds_nothing(tmp_path, held, found, places):
    """Each export found was added, though only one could be the entry's, so an unchanged source read SIGNIFICANT."""
    snap, diff = _fileless(tmp_path, {file: CHUNK for file in found}, {}, held=held)
    assert mod.relocate(snap, diff, _found(*found)) == []
    assert snap["found_in_several"] == [{"name": "Chunk", "files": places}]
    diff = _rediff([_entry("use", "pkg/api.py", "function"), *held,
                    {"export_name": "Chunk", "export_type": "class"}], snap)
    assert (diff["added"], diff["removed"], diff["changed"], diff["ambiguous_names"]) == ([], [], [], [])
    assert [(e["name"], e["found_in"]) for e in diff["no_source_file"]] == [("Chunk", places)]


def test_one_of_several_that_is_gone_is_still_removed(tmp_path):
    """Two of three are left, which cannot say that the entry's own is not the third."""
    snap, diff = _fileless(tmp_path, {f"pkg/{n}.py": CHUNK for n in "abc"}, {"pkg/c.py": None})
    mod.relocate(snap, diff, _found("pkg/a.py", "pkg/b.py"))
    diff = _rediff([_entry("use", "pkg/api.py", "function"), {"export_name": "Chunk", "export_type": "class"}], snap)
    assert [(e["name"], e["found_in"]) for e in diff["removed"]] == [("Chunk", ["pkg/a.py", "pkg/b.py"])]
    assert (diff["added"], diff["no_source_file"]) == ([], [])


def test_a_removed_entry_that_names_its_file_takes_each_export_found(tmp_path):
    """As before: the source did drop it there, so which one it became is for a reviewer to judge."""
    snap, diff = _fileless(tmp_path, {}, {})
    diff["removed"] = [{"name": "Chunk", "file": "pkg/gone.py"}, {"name": "Chunk", "file": None}]
    assert len(mod.relocate(snap, diff, _found("pkg/a.py", "pkg/b.py"))) == 2 and snap["found_in_several"] == []


def test_a_map_whose_entries_all_name_no_file_takes_each_export_found(tmp_path):
    """Such a map is compared by name alone, as before."""
    entries = [{"export_name": "use"}, {"export_name": "Chunk"}]
    snap = mod.build(tmp_path, "Deep", "t", {"entries": entries}, None, [], [])
    assert len(mod.relocate(snap, _rediff(entries, snap), _found("pkg/a.py", "pkg/b.py"))) == 2


def test_the_relocate_line_counts_the_names_found_in_several_places(tmp_path):
    snap, diff = _fileless(tmp_path, {"pkg/a.py": CHUNK, "pkg/b.py": CHUNK}, {})
    path = _write(tmp_path / "snapshot.json", snap)
    argv = ("relocate", str(path), "--diff", str(_write(tmp_path / "diff.json", diff)), "--extraction",
            str(_write(tmp_path / "relocations.json", _found("pkg/a.py", "pkg/b.py"))))
    code, line = _run(*argv)
    assert (code, line["added"], line["in_several_places"]) == (0, 0, 1)
    assert json.loads(path.read_text(encoding="utf-8"))["found_in_several"] == [
        {"name": "Chunk", "files": ["pkg/a.py", "pkg/b.py"]}]


# --------------------------------------------------------------------------
# relocation-candidates: step 3's search for a removed name elsewhere (#1131)
# --------------------------------------------------------------------------


def _git_tree(root: Path, files: dict[str, str]) -> Path:
    """A git work tree at `root` whose files are all tracked."""
    _tree(root, files)
    for args in (["init", "-q"], ["add", "-A"]):
        subprocess.run(["git", "-C", str(root), *args], capture_output=True, check=True, timeout=60)
    return root


REMOVED = {"added": [], "changed": [], "moved": [], "removed": [
    {"name": "parse", "file": "pkg/a.py", "line": 9}, {"name": "gone", "file": "pkg/a.py", "line": 20},
    {"name": "parse", "file": "pkg/b.py", "line": 2}]}


def _candidates(tmp_path: Path, root: Path, diff: dict = REMOVED, scan: list | None = None, *flags: str):
    diff_file = _write(tmp_path / "data" / "structural-diff.json", diff)
    scan_file = _write(tmp_path / "data" / "scan-files.json", ["a.py"] if scan is None else scan)
    out = tmp_path / "data" / "relocation-candidates.json"
    code, line = _run("relocation-candidates", "--diff", str(diff_file), "--source-root", str(root),
                      "--scan-list", str(scan_file), *flags, "-o", str(out))
    return code, line, out


def test_relocation_candidates_lists_the_files_outside_the_scan_list(tmp_path):
    """One git grep over a subfolder of a repository: the files that hold a
    removed name as a word, relative to the source root, sorted, less the
    scan list's; a longer word that holds the name and a file outside the
    root are no candidates."""
    repo = _git_tree(tmp_path / "repo", {
        "lib/a.py": "def parse():\n    pass\n",
        "lib/sub/x.py": "from ..a import parse\n",
        "lib/z.py": "parser = None\n",
        "other/y.py": "parse = 1\n",
    })
    code, line, out = _candidates(tmp_path, repo / "lib")
    assert (code, line) == (0, {"status": "ok", "output": str(out), "names": 2, "candidates": 1,
                                "searched_with": "git grep"})
    assert json.loads(out.read_text(encoding="utf-8")) == ["sub/x.py"]
    # a second name's file sorts in among the first's
    _git_tree(repo, {"lib/sub/w.py": "x = 1  # gone\n"})
    code, line, out = _candidates(tmp_path, repo / "lib")
    assert (code, line["candidates"]) == (0, 2)
    assert json.loads(out.read_text(encoding="utf-8")) == ["sub/w.py", "sub/x.py"]


def test_relocation_candidates_ignore_a_full_name_setting(tmp_path):
    """#1131 review 1: with `grep.fullName` set in the repository, git grep
    would print paths from the repository root; the helper asks for paths
    relative to the source root, so the scan list's drop still holds."""
    repo = _git_tree(tmp_path / "repo", {"lib/a.py": "def parse():\n    pass\n", "lib/sub/x.py": "parse\n"})
    subprocess.run(["git", "-C", str(repo), "config", "grep.fullName", "true"], capture_output=True, check=True,
                   timeout=60)
    code, line, out = _candidates(tmp_path, repo / "lib")
    assert (code, line["candidates"]) == (0, 1), line
    assert json.loads(out.read_text(encoding="utf-8")) == ["sub/x.py"]


@pytest.mark.parametrize("returncode", [2, 128, -9])
def test_a_git_grep_that_ends_other_than_0_or_1_fails(tmp_path, monkeypatch, returncode):
    """A git grep killed by a signal (a negative code) or one that errs is
    a failed search, never a partial list."""
    seen = []

    def run(argv, **kwargs):
        seen.append(argv)
        return subprocess.CompletedProcess(argv, returncode, b"sub/x.py\0", b"fatal: stopped\n")

    monkeypatch.setattr(mod.subprocess, "run", run)
    with pytest.raises(mod.SnapshotError, match=rf"^git grep failed in .* \(exit {returncode}\): fatal: stopped$"):
        mod.relocation_candidates(REMOVED, tmp_path.resolve(), [], ccc=False)
    assert seen[0][:5] == ["git", "-C", str(tmp_path.resolve()), "grep", "--no-full-name"]


def test_relocation_candidates_without_a_removed_name_searches_nothing(tmp_path):
    """No removed name writes [] without a search, so a folder that is not
    a repository is no error then."""
    plain = _tree(tmp_path / "plain", {"a.py": "parse = 1\n"})
    code, line, out = _candidates(tmp_path, plain, {**REMOVED, "removed": []})
    assert (code, line["names"], line["candidates"]) == (0, 0, 0)
    assert json.loads(out.read_text(encoding="utf-8")) == []


@pytest.mark.parametrize("case", ["not-a-repo", "no-root", "bad-scan-list", "no-ccc-index"])
def test_a_relocation_search_that_cannot_run_writes_nothing(tmp_path, case):
    plain = _tree(tmp_path / "plain", {"a.py": "parse = 1\n"})
    # ccc's user settings folder holds no settings.yml: no index root
    _write(tmp_path / ".cocoindex_code" / "global_settings.yml", "")
    flags = ("--ccc",) if case == "no-ccc-index" else ()
    root = tmp_path / "absent" if case == "no-root" else plain
    scan = {"x": 1} if case == "bad-scan-list" else None
    code, line, out = _candidates(tmp_path, root, REMOVED, scan, *flags)
    assert (code, line["status"]) == (2, "error"), line
    assert not out.exists()
    expected = {"not-a-repo": "git grep failed in ", "no-root": "source root not found: ",
                "bad-scan-list": "scan list ", "no-ccc-index": "ccc search failed: no .cocoindex_code index at or above "}
    assert line["error"].startswith(expected[case]), line


def test_ccc_results_are_rebased_onto_the_source_root(tmp_path, monkeypatch):
    """--ccc runs one search per name in the source root; ccc names each
    file from its index folder, here above the source root, so a path is
    rebased onto the root and one outside it is dropped."""
    index = tmp_path / "project"
    _write(index / ".cocoindex_code" / "settings.yml", "")
    # a folder named like an index, without ccc's settings.yml, is none
    _write(index / "pkg" / ".cocoindex_code" / "global_settings.yml", "")
    root = _tree(index / "pkg" / "src", {"a.py": ""})
    searched = []

    def search(name, where):
        searched.append((name, where))
        return {"gone": [{"file_path": "pkg/src/util/moved.py"}, {"file_path": "docs/gone.md"}],
                "parse": [{"file_path": "pkg/src/a.py"}, {"file_path": "pkg\\src\\io\\parse.py"},
                          {"file_path": "pkg/src/util/moved.py"}, {"file_path": "../elsewhere.py"}, {}]}[name]

    monkeypatch.setattr(mod, "_ccc_search", search)
    candidates, names = mod.relocation_candidates(REMOVED, root.resolve(), ["a.py"], ccc=True)
    assert (candidates, names) == (["io/parse.py", "util/moved.py"], 2)
    assert searched == [("gone", root.resolve()), ("parse", root.resolve())]


def _fake_ccc(tmp_path: Path, response: str, code: int, stderr: str = "") -> tuple[dict, Path]:
    """A `ccc` on PATH that records each call's argv and working folder,
    prints `response` (nothing when it is empty) and `stderr` on stderr,
    and exits `code`; the environment to run it with."""
    bin_dir = tmp_path / "bin"
    log = tmp_path / "ccc-calls.txt"
    out = f"printf '%s\\n' '{response}'\n" if response else ""
    err = f"printf '%s\\n' '{stderr}' >&2\n" if stderr else ""
    _write(bin_dir / "ccc", f"#!/bin/sh\nprintf '%s|' \"$@\" >> '{log}'\npwd -P >> '{log}'\n"
                            f"{out}{err}exit {code}\n")
    (bin_dir / "ccc").chmod(0o755)
    return {**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}"}, log


def _candidates_with(env: dict, tmp_path: Path, root: Path) -> tuple[int, dict, Path]:
    diff_file = _write(tmp_path / "data" / "structural-diff.json", REMOVED)
    scan_file = _write(tmp_path / "data" / "scan-files.json", ["a.py"])
    out = tmp_path / "data" / "relocation-candidates.json"
    result = subprocess.run([sys.executable, str(SCRIPT), "relocation-candidates", "--diff", str(diff_file),
                             "--source-root", str(root), "--scan-list", str(scan_file), "--ccc", "-o", str(out)],
                            capture_output=True, text=True, encoding="utf-8", timeout=120, check=False, env=env)
    return result.returncode, json.loads(result.stdout), out


@pytest.mark.skipif(os.name == "nt", reason="POSIX shell shim")
def test_ccc_search_runs_once_per_name_and_its_json_is_read(tmp_path):
    """#1131 review 1: the real call, against a `ccc` that prints what
    `ccc search --json` prints: one `search --json --limit 5 NAME` per
    name, run in the source root, each `file_path` rebased from the index
    root above it."""
    index = _tree(tmp_path / "project", {".cocoindex_code/settings.yml": ""})
    root = _tree(index / "pkg" / "src", {"a.py": ""})
    env, log = _fake_ccc(tmp_path, '{"success": true, "results": [{"file_path": "pkg/src/util/moved.py", '
                                   '"score": 0.9}, {"file_path": "pkg/src/a.py"}, {"file_path": "docs/x.md"}], '
                                   '"message": null}', 0)
    code, line, out = _candidates_with(env, tmp_path, root)
    assert (code, line) == (0, {"status": "ok", "output": str(out), "names": 2, "candidates": 1,
                                "searched_with": "ccc"}), line
    assert json.loads(out.read_text(encoding="utf-8")) == ["util/moved.py"]
    calls = log.read_text(encoding="utf-8").splitlines()
    assert calls == [f"search|--json|--limit|5|gone|{root.resolve()}", f"search|--json|--limit|5|parse|{root.resolve()}"]


@pytest.mark.skipif(os.name == "nt", reason="POSIX shell shim")
def test_a_ccc_search_that_fails_writes_nothing(tmp_path):
    index = _tree(tmp_path / "project", {".cocoindex_code/settings.yml": ""})
    root = _tree(index / "src", {"a.py": ""})
    env, log = _fake_ccc(tmp_path, '{"success": false, "results": [], "message": "index is still building"}', 1)
    code, line, out = _candidates_with(env, tmp_path, root)
    assert (code, line["status"]) == (2, "error"), line
    assert line["error"] == "ccc search failed for gone (exit 1): index is still building"
    assert not out.exists() and len(log.read_text(encoding="utf-8").splitlines()) == 1


@pytest.mark.skipif(os.name == "nt", reason="POSIX shell shim")
def test_a_ccc_search_that_prints_no_json_fails_with_its_stderr(tmp_path):
    """#1131 review 2: ccc's CLI fails with nothing on stdout and `Error:`
    on stderr when its daemon cannot start; the helper names that line."""
    index = _tree(tmp_path / "project", {".cocoindex_code/settings.yml": ""})
    root = _tree(index / "src", {"a.py": ""})
    env, _ = _fake_ccc(tmp_path, "", 1, "Error: daemon failed to start")
    code, line, out = _candidates_with(env, tmp_path, root)
    assert (code, line) == (2, {"status": "error",
                                "error": "ccc search failed for gone (exit 1): Error: daemon failed to start"}), line
    assert not out.exists()


@pytest.mark.parametrize("raised,error", [
    (subprocess.TimeoutExpired(["git"], 600), r"^git grep failed in .*: no answer in 600s$"),
    (FileNotFoundError("git"), r"^cannot run git: git$"),
], ids=["no-answer", "no-git"])
def test_a_git_grep_that_hangs_or_cannot_start_fails(tmp_path, monkeypatch, raised, error):
    """#1131 review 2: a git grep with no answer is a failed search, and no
    git executable is `cannot run git`. #1131 review 3: the search runs
    under SEARCH_TIMEOUT."""
    def run(argv, **kwargs):
        assert kwargs.get("timeout") == mod.SEARCH_TIMEOUT
        raise raised

    monkeypatch.setattr(mod.subprocess, "run", run)
    with pytest.raises(mod.SnapshotError, match=error):
        mod.relocation_candidates(REMOVED, tmp_path.resolve(), [], ccc=False)


def test_a_ccc_search_that_hangs_fails(tmp_path, monkeypatch):
    """#1131 review 3: each ccc search runs under SEARCH_TIMEOUT, and one
    with no answer (ccc waits for its index to build) is a failed search,
    not `cannot run ccc`."""
    root = _tree(tmp_path / "src", {"a.py": "", ".cocoindex_code/settings.yml": ""})
    monkeypatch.setattr(mod.shutil, "which", lambda exe: "ccc")

    def run(argv, **kwargs):
        assert kwargs.get("timeout") == mod.SEARCH_TIMEOUT
        raise subprocess.TimeoutExpired(argv, kwargs["timeout"])

    monkeypatch.setattr(mod.subprocess, "run", run)
    with pytest.raises(mod.SnapshotError, match=r"^ccc search failed for gone: no answer in 600s$"):
        mod.relocation_candidates(REMOVED, root.resolve(), [], ccc=True)


def test_removed_names_are_each_name_once_and_never_a_line_break():
    """#1131 review 3: a name holding a line break would be two git grep
    patterns, one maybe empty, which matches every line; a blank name or one
    that is not a string is no name."""
    diff = {"removed": [{"name": "parse"}, {"name": "gone"}, {"name": "parse"}, {"name": "two\nlines"},
                        {"name": "cr\r"}, {"name": "  "}, {"name": 7}, {"name": None}, "parse", {}]}
    assert mod.removed_names(diff) == ["gone", "parse"]


def test_an_entry_that_names_no_file_is_searched_for_like_a_removed_one(tmp_path):
    """The file such an entry should name is one the scan list lacks: main's search found it, so its changed kind is
    still reported, and one found nowhere stays the map's fault."""
    root = _tree(tmp_path / "src", {"pkg/api.py": "def run():\n    pass\n"})
    entries = [_entry("run", "pkg/api.py", "function"), {"export_name": "Chunk", "export_type": "class"},
               {"export_name": "Nowhere", "export_type": "class"}]
    snap = mod.build(root, "Forge+", "t", {"entries": entries},
                     {"status": "ok", "exports": [_export("run", "pkg/api.py", 1)]}, [], [])
    snap["unsourced"] = [{"name": "Nowhere", "held_at_commit": False}]
    diff = _rediff(entries, snap)
    assert ([e["name"] for e in diff["removed"]], mod.removed_names(diff)) == (["Chunk"], ["Chunk", "Nowhere"])
    found = {"status": "ok", "exports": [_export("Chunk", "pkg/types.py", 4), _export("other", "pkg/types.py", 9)]}
    assert [e["name"] for e in mod.relocate(snap, diff, found)] == ["Chunk"]
    diff = _rediff(entries, snap)
    assert [(c["name"], c["field"], c["baseline_value"], c["current_value"]) for c in diff["changed"]] == [
        ("Chunk", "type", "class", "function")]
    assert ([e["name"] for e in diff["no_source_file"]], diff["added"], diff["removed"]) == (["Nowhere"], [], [])


def test_ccc_at_the_index_root_and_its_failures(tmp_path, monkeypatch):
    root = _tree(tmp_path / "src", {"a.py": "", ".cocoindex_code/settings.yml": ""})
    monkeypatch.setattr(mod, "_ccc_search", lambda name, where: [{"file_path": f"lib/{name}.py"}])
    assert mod.relocation_candidates(REMOVED, root.resolve(), [], ccc=True) == (["lib/gone.py", "lib/parse.py"], 2)
    monkeypatch.undo()
    monkeypatch.setattr(mod.shutil, "which", lambda exe: None)
    with pytest.raises(mod.SnapshotError, match="^cannot run ccc: "):
        mod.relocation_candidates(REMOVED, root.resolve(), [], ccc=True)


# Which ast-grep the real runs expect: package.json's test:python pin, or
# ast-grep's minimum under SKF_AST_GREP_AT_MINIMUM=1 (test/ast_grep_pin.py).
_AST_GREP_PIN_SPEC = importlib.util.spec_from_file_location("ast_grep_pin", REPO / "test" / "ast_grep_pin.py")
AST_GREP_PIN = importlib.util.module_from_spec(_AST_GREP_PIN_SPEC)
_AST_GREP_PIN_SPEC.loader.exec_module(AST_GREP_PIN)


def _pinned_ast_grep() -> bool:
    """True when the ast-grep on PATH is the version the real runs use."""
    return AST_GREP_PIN.binary() is not None


@pytest.mark.skipif(not _pinned_ast_grep(), reason="no ast-grep of the version package.json pins")
def test_the_runner_snapshot_diffs_against_the_map(tmp_path):
    """Steps 2 and 3 end to end: the scan list, the runner over it, the
    snapshot, and the diff, which finds the one changed signature and
    reports the deleted file's export removed."""
    root = _tree(tmp_path / "src", {
        "pkg/api.py": "def fetch(\n    url: str,\n    retries: int = 3,\n) -> bytes:\n    return b''\n",
        "pkg/util.py": "def helper(x: int) -> int:\n    return x\n\n\ndef added() -> None:\n    pass\n",
        "pkg/extra.py": "def outside() -> None:\n    pass\n",
    })
    provenance = _write(tmp_path / "forge" / "provenance-map.json", {"entries": [
        {"export_name": "fetch", "export_type": "function", "source_file": "pkg/api.py", "source_line": 1,
         "signature": "def fetch(url: str, retries: int = 3) -> bytes:", "confidence": "T1",
         "extraction_method": "ast-grep"},
        {"export_name": "helper", "export_type": "function", "source_file": "pkg/util.py", "source_line": 1,
         "signature": "def helper(x: str) -> int:", "confidence": "T1", "extraction_method": "ast-grep"},
        {"export_name": "old", "export_type": "function", "source_file": "pkg/old.py", "source_line": 1,
         "signature": "def old():", "confidence": "T1", "extraction_method": "ast-grep"},
    ]})
    data = tmp_path / "forge" / ".skf-audit" / "20260101-000000"
    scan = data / "scan-files.json"
    data.mkdir(parents=True)
    assert _run("scan-list", str(provenance), "-o", str(scan))[0] == 0
    extraction = data / "extraction.json"
    runner = subprocess.run([sys.executable, str(RUNNER), "--mode", "full", "--source-root", str(root),
                             "--files-from", str(scan), "--head-cap", "0", "-o", str(extraction)],
                            capture_output=True, text=True, encoding="utf-8", timeout=300, check=False)
    assert runner.returncode == 0, runner.stderr
    snapshot = tmp_path / "forge" / "extraction-snapshot.json"
    code, line = _run("build", "--source-root", str(root), "--tier", "Forge", "--date", "20260101-000000",
                      "--provenance-map", str(provenance), "--extraction", str(extraction), "-o", str(snapshot))
    assert code == 0 and line["files_by_status"]["missing"] == 1 and line["complete"] is True
    diff = subprocess.run([sys.executable, str(DIFF), str(provenance), str(snapshot)], capture_output=True,
                          text=True, encoding="utf-8", timeout=120, check=False)
    assert diff.returncode == 1, diff.stdout
    result = json.loads(diff.stdout)
    assert [(c["name"], c["field"]) for c in result["changed"]] == [("helper", "signature")]
    assert [r["name"] for r in result["removed"]] == ["old"]
    assert [a["name"] for a in result["added"]] == ["added"]


@pytest.mark.skipif(not _pinned_ast_grep(), reason="no ast-grep of the version package.json pins")
def test_the_runner_leaves_dunders_and_modules_to_the_baseline_gaps(tmp_path):
    """#680 and #682 end to end: the runner leaves out `__version__`, an
    alias, a module and an underscore name the map records, which the build
    lists as gaps with their map types; read by eye at those lines, they
    are held, and the diff reports no removal and no kind change for the
    by-eye `async_function` the runner records as a `function`, while the
    name the map records as a `variable` and the source now declares with
    a `def` is a real kind change."""
    root = _tree(tmp_path / "src", {
        "pkg/__init__.py": ("from .version import get_version\nfrom .api import session\n"
                            "from .api.visualize import visualize_graph as visualize\n\n__version__ = get_version()\n"),
        "pkg/version.py": "def get_version():\n    return '1'\n\n\ndef _registry():\n    return {}\n",
        "pkg/api/__init__.py": "",
        "pkg/api/session.py": "def get_session():\n    pass\n",
        "pkg/api/visualize.py": "async def visualize_graph(path: str | None = None):\n    pass\n",
    })
    by_eye = {"confidence": "T1-low", "extraction_method": "source-read"}
    provenance = _write(tmp_path / "forge" / "provenance-map.json", {"entries": [
        _entry("__version__", "pkg/__init__.py", "variable", 5, **by_eye),
        _entry("visualize", "pkg/__init__.py", "alias", 3, **by_eye),
        _entry("session", "pkg/api/session.py", "module", **by_eye),
        _entry("visualize_graph", "pkg/api/visualize.py", "async_function", params=["path: str | None = None"],
               **by_eye),
        _entry("get_version", "pkg/version.py", "function", confidence="T1", extraction_method="ast-grep"),
        _entry("_registry", "pkg/version.py", "variable", 5, **by_eye),
    ]})
    data = tmp_path / "forge" / ".skf-audit" / "20260101-000000"
    data.mkdir(parents=True)
    scan, extraction = data / "scan-files.json", data / "extraction.json"
    assert _run("scan-list", str(provenance), "-o", str(scan))[0] == 0
    runner = subprocess.run([sys.executable, str(RUNNER), "--mode", "full", "--source-root", str(root),
                             "--files-from", str(scan), "--head-cap", "0", "-o", str(extraction)],
                            capture_output=True, text=True, encoding="utf-8", timeout=300, check=False)
    assert runner.returncode == 0, runner.stderr
    snapshot = tmp_path / "forge" / "extraction-snapshot.json"
    build = ["build", "--source-root", str(root), "--tier", "Forge", "--date", "t", "--provenance-map",
             str(provenance), "--extraction", str(extraction), "-o", str(snapshot)]
    code, line = _run(*build)
    assert code == 0 and line["complete"] is True
    gaps = line["extraction_gaps"]
    assert [(g["name"], g["file"], g["line"], g["export_type"]) for g in gaps] == [
        ("__version__", "pkg/__init__.py", 5, "variable"), ("visualize", "pkg/__init__.py", 3, "alias"),
        ("_registry", "pkg/version.py", 5, "variable")]
    # #1131: the build records the module itself, as a by-eye reader would have
    (session,) = [e for e in json.loads(snapshot.read_text(encoding="utf-8"))["exports"] if e["name"] == "session"]
    assert session == {"name": "session", "type": "module", "signature": "module pkg.api.session",
                       "file": "pkg/api/session.py", "line": 1, "confidence": "T1-low",
                       "extraction_method": "source-read", "ast_node_type": None}
    # read by eye as re-index.md item 3 says: the map's kind while the declaration keeps it, else the kind it
    # has now; the import line for a renaming alias
    read = {
        "__version__": ("variable", "__version__ = get_version()"),
        "visualize": ("alias", "from .api.visualize import visualize_graph as visualize"),
        "_registry": ("function", "def _registry():"),
    }
    details = _write(data / "export-details-1.json", {"files": [], "exports": [
        {"name": g["name"], "file": g["file"], "line": g["line"], "type": read[g["name"]][0],
         "signature": read[g["name"]][1], "confidence": "T1-low", "extraction_method": "source-read",
         "ast_node_type": None} for g in gaps]})
    code, line = _run(*build, "--details", str(details))
    assert (code, line["extraction_gaps"]) == (0, [])
    diff = subprocess.run([sys.executable, str(DIFF), str(provenance), str(snapshot)], capture_output=True,
                          text=True, encoding="utf-8", timeout=120, check=False)
    result = json.loads(diff.stdout)
    # nothing reads as removed, the by-eye async kind is the runner's function, and the real kind change shows
    assert result["removed"] == []
    assert [(c["name"], c["field"], c["baseline_value"], c["current_value"]) for c in result["changed"]] == [
        ("_registry", "type", "variable", "function")]
    assert [a["name"] for a in result["added"]] == ["get_session"]
    assert {"transform": "export-type", "count": 1} in result["applied_transforms"]


@pytest.mark.skipif(not _pinned_ast_grep(), reason="no ast-grep of the version package.json pins")
def test_an_audit_reports_only_the_members_the_source_dropped(tmp_path):
    """The scan list, the real runner, the build and the diff over a Python and a TS class: the runner reports no
    member, so the audit called each one removed (CRITICAL). `App.stop` and `Client.drain` are gone, though another
    class of their file has a member of that name; TS/JS proves that only to a reader, who does not record it."""
    root = _tree(tmp_path / "src", {
        "pkg/app.py": ("class Other:\n    def stop(self) -> None:\n        pass\n\n\n"
                       "class App:\n    async def update(self, *, live: bool = False) -> None:\n        pass\n"),
        "src/client.ts": ("export class Pool {\n  drain(): void {}\n}\n\n"
                          "export class Client {\n  async send(body: string): Promise<void> {}\n}\n"),
    })
    by_eye = {"confidence": "T1-low", "extraction_method": "source-read"}
    provenance = _write(tmp_path / "forge" / "provenance-map.json", {"entries": [
        _entry("App", "pkg/app.py", "class", 6), _entry("Client", "src/client.ts", "class", 5),
        _entry("App.update", "pkg/app.py", "method", 7, **by_eye), _entry("App.stop", "pkg/app.py", "method", 9, **by_eye),
        _entry("Client.send", "src/client.ts", "method", 6, **by_eye),
        _entry("Client.drain", "src/client.ts", "method", 8, **by_eye)]})
    data = tmp_path / "forge" / ".skf-audit" / "20260101-000000"
    data.mkdir(parents=True)
    scan, extraction = data / "scan-files.json", data / "extraction.json"
    assert _run("scan-list", str(provenance), "-o", str(scan))[0] == 0
    runner = subprocess.run([sys.executable, str(RUNNER), "--mode", "full", "--source-root", str(root),
                             "--files-from", str(scan), "--head-cap", "0", "-o", str(extraction)],
                            capture_output=True, text=True, encoding="utf-8", timeout=300, check=False)
    assert runner.returncode == 0, runner.stderr
    snapshot = tmp_path / "forge" / "extraction-snapshot.json"
    build = ["build", "--source-root", str(root), "--tier", "Forge", "--date", "t", "--provenance-map",
             str(provenance), "--extraction", str(extraction), "-o", str(snapshot)]
    code, line = _run(*build)
    assert [(g["name"], g["line"]) for g in line["extraction_gaps"]] == [("App.update", 7), ("Client.send", 6)]
    assert (code, [u["name"] for u in line["unchecked"]]) == (0, ["Client.drain"])
    details = _write(data / "export-details-1.json", {"files": [], "exports": [
        {"name": g["name"], "file": g["file"], "line": g["line"], "type": g["export_type"], "signature": None,
         "ast_node_type": None, **by_eye} for g in line["extraction_gaps"]]})
    assert _run(*build, "--details", str(details))[0] == 0
    diff = subprocess.run([sys.executable, str(DIFF), str(provenance), str(snapshot)], capture_output=True,
                          text=True, encoding="utf-8", timeout=120, check=False)
    assert sorted(r["name"] for r in json.loads(diff.stdout)["removed"]) == ["App.stop", "Client.drain"]


_CORE_JS = "export default function make() {}\nexport function internalHelper() {}\nexport function table() {}\n"
_PASSES_CORE = "export { default } from './src/core.js';\n"
_LIB_JS = {"package.json": '{"name": "lib", "main": "./index.js"}'}
_IN_CORE = [("make", 1), ("internalHelper", 2), ("table", 3)]


def _audit_js(tmp_path: Path, files: dict[str, str], held: list[tuple[str, str, int]], scope: str | None,
              brief: str | None) -> tuple[dict, dict]:
    """(the snapshot, the diff) of audit steps 2 and 3 over the source `files` of a skill whose map holds `held`."""
    root = _tree(tmp_path / "src", files)
    provenance = _write(tmp_path / "map.json", {"entries": [
        {"export_name": name, "export_type": "function", "source_file": file, "source_line": line, "signature": None,
         "confidence": "T1", "extraction_method": "ast-grep"} for name, file, line in held]})
    flag = ["--scope-type", scope] if scope else []
    given = ["--default-brief", str(tmp_path / "brief.yaml")] if brief is not None else []
    (tmp_path / "brief.yaml").write_text(brief or "", encoding="utf-8")
    assert _run("scan-list", str(provenance), "-o", str(tmp_path / "scan.json"))[0] == 0
    runner = subprocess.run([sys.executable, str(RUNNER), "--mode", "full", "--source-root", str(root), "--files-from",
                             str(tmp_path / "scan.json"), *given, "--head-cap", "0", *flag, "-o", str(tmp_path / "x.json")],
                            capture_output=True, text=True, encoding="utf-8", timeout=300, check=False)
    assert runner.returncode == 0, runner.stderr
    snapshot = tmp_path / "snapshot.json"
    assert _run("build", "--source-root", str(root), "--tier", "Forge", "--date", "t", "--provenance-map", str(provenance),
                "--extraction", str(tmp_path / "x.json"), *flag, "-o", str(snapshot))[0] == 0
    diff = subprocess.run([sys.executable, str(DIFF), str(provenance), str(snapshot)], capture_output=True, text=True,
                          encoding="utf-8", timeout=120, check=False)
    return json.loads(snapshot.read_bytes()), json.loads(diff.stdout)


@pytest.mark.skipif(not _pinned_ast_grep(), reason="no ast-grep of the version package.json pins")
@pytest.mark.parametrize("files, held, scope, brief, told", [
    ({"index.js": _PASSES_CORE, "src/core.js": _CORE_JS}, _IN_CORE, "public-api", "name: lib\n", []),
    ({"index.js": _PASSES_CORE, "src/core.js": _CORE_JS}, _IN_CORE, "public-api", "scope:\n  include: ['src/**']\n", []),
    ({"index.js": "export { default, internalHelper, table } from './src/core.js';\n", "src/core.js": _CORE_JS}, _IN_CORE[1:],
     "public-api", None, ["make"]),
    ({"index.js": "import slug from './src/core.js';\nexport { slug as default };\n", "src/core.js": _CORE_JS}, _IN_CORE,
     "public-api", "scope:\n  include: ['**']\n  exclude: ['index.js']\n", []),
    ({"index.js": "export { default as entries } from './b.js';\n", "b.js": _PASSES_CORE, "src/core.js": _CORE_JS}, _IN_CORE,
     None, None, []),
    ({"index.js": _PASSES_CORE, "src/core.js": "const make = 1;\nexport { make as default };\nexport function internalHelper() {}\n"},
     [("internalHelper", 3)], None, None, ["default"]),
    ({"index.js": _PASSES_CORE, "src/core.js": "const make = 1;\nexport { make as default };\nexport function internalHelper() {}\n"},
     [("internalHelper", 3)], None, "scope:\n  exclude: ['index.js']\n", []),
    ({"index.js": _PASSES_CORE, "src/core.js": "const make = 1;\nexport { make as default };\nexport function internalHelper() {}\n"},
     [("internalHelper", 3)], None, "scope: [\n", ["default"]),
    ({"index.js": _PASSES_CORE + "export { table } from './src/core.js';\n", "src/core.js": _CORE_JS}, _IN_CORE[2:], "public-api", None,
     ["make"]),
    ({"index.js": "export { default } from './src/other.js';\nexport { internalHelper } from './src/core.js';\n", "src/core.js": _CORE_JS,
      "src/other.js": "export default function other() {}\n"}, _IN_CORE, None, None, []),
    ({"index.js": _PASSES_CORE, "src/core.js": _CORE_JS, "pkg/__init__.py": "from .client import connect\n",
      "pkg/client.py": "def connect():\n    pass\n"}, [*_IN_CORE, ("connect", 1, "pkg/client.py")], "public-api", None, []),
    # two entry points each list one: what is public through the second alone is told too
    ({"package.json": '{"name": "lib", "exports": {".": "./index.js", "./c": "./c.js"}}', "index.js": _PASSES_CORE +
      "export { table, used } from './src/all.js';\n", "c.js": "export { default } from './src/other.js';\n", "src/core.js": _CORE_JS,
      "src/all.js": "export { table } from './core.js';\nexport { used } from './other.js';\n",
      "src/other.js": "export default function other() {}\nexport function used() {}\n"},
     [("table", 3), ("used", 2, "src/other.js")], "public-api", None, ["make", "other"]),
], ids=["alone", "its-list-left-out", "beside-names", "imported-left-out", "by-another-name", "its-own-record", "its-record-left-out",
        "an-unreadable-brief", "beside-an-internal-export", "in-a-file-the-map-lacks", "beside-another-language", "two-entry-points"])
def test_an_audit_never_grades_a_default_earlier_releases_did_not_read(tmp_path, files, held, scope, brief, told):
    """A skill made by 14.6.6 and a source that did not change: the default a .js file names in an export list is no
    added export and no out-of-scope API. The diff names it, and what is public through it alone. (A name that passes a
    default on, `entries`, is at the file the .js reading stops at, so b.js is out of scope, as it was.)"""
    held = [(name, *(at or ["src/core.js"]), line) for name, line, *at in held]
    snapshot, diff = _audit_js(tmp_path, {**_LIB_JS, **files}, held, scope, brief)
    assert (diff["added"], diff["removed"], diff["moved"], diff["changed"]) == ([], [], [], [])
    assert [(row["path"], row["names"]) for row in snapshot["outside_scope"]] == ([("b.js", ["entries"])] if "b.js" in files else [])
    assert [(e["name"], e["listed_default"]) for e in diff.get("not_recorded", [])] == [(name, True) for name in told]
    assert [e["name"] for e in snapshot["exports"] if e.get("listed_default")] == told
    assert snapshot["public_surface"] == ({"problem": None, "marked_not_public": len([
        e for e in snapshot["exports"] if e.get("public") is False])} if scope else None)


def _audit_js_relocated(tmp_path: Path, files: dict[str, str], held: list[tuple[str, str | None, int | None]]) -> tuple[dict, dict]:
    """`_audit_js` with step 1b: the files that hold a removed name are read too, and the diff runs again."""
    _audit_js(tmp_path, files, held, None, None)
    _git_tree(tmp_path / "src", {})
    at = {name: str(tmp_path / f"{name}.json") for name in ("map", "snapshot", "scan", "diff", "candidates", "found")}
    root = str(tmp_path / "src")

    def diff() -> dict:
        assert subprocess.run([sys.executable, str(DIFF), at["map"], at["snapshot"], "-o", at["diff"]], capture_output=True,
                              text=True, encoding="utf-8", timeout=120, check=False).returncode in (0, 1)
        return json.loads(Path(at["diff"]).read_bytes())
    assert [r["name"] for r in diff()["removed"]] == ["default"]
    assert _run("relocation-candidates", "--diff", at["diff"], "--source-root", root, "--scan-list", at["scan"], "-o",
                at["candidates"])[0] == 0
    assert subprocess.run([sys.executable, str(RUNNER), "--mode", "full", "--source-root", root, "--files-from", at["candidates"],
                           "--head-cap", "0", "-o", at["found"]], capture_output=True, timeout=300, check=False).returncode == 0
    assert _run("relocate", at["snapshot"], "--diff", at["diff"], "--extraction", at["found"])[0] == 0
    return json.loads(Path(at["snapshot"]).read_bytes()), diff()


_LISTS_ITS_OWN = {**_LIB_JS, "index.js": "const make = 1;\nexport { make as default };\n", "src/x.ts": "export function one() {}\n"}
_IN_ANOTHER = {**_LISTS_ITS_OWN, "src/y.ts": "function y() {}\nexport { y as default };\n"}


@pytest.mark.skipif(not _pinned_ast_grep(), reason="no ast-grep of the version package.json pins")
@pytest.mark.parametrize("files, at, removed, moved, told", [
    (_LISTS_ITS_OWN, ("src/x.ts", 2), ["default"], [], ["index.js"]),
    (_IN_ANOTHER, ("src/x.ts", 2), [], ["src/y.ts"], ["index.js"]),
    (_LISTS_ITS_OWN, (None, None), ["default"], [], []),
    (_IN_ANOTHER, (None, None), [], [], []),
], ids=["nowhere-else", "in-another-file", "nowhere-else-and-no-file-in-the-map", "in-another-file-and-no-file-in-the-map"])
def test_a_default_gone_from_its_file_never_moves_to_a_list_no_release_read(tmp_path, files, at, removed, moved, told):
    """src/x.ts gave a default and no longer does; index.js, which the map does not name, has listed its own all along.
    Step 1b reads index.js too, and the removal keeps its grade. An entry that names no file is never that default."""
    snapshot, diff = _audit_js_relocated(tmp_path, files, [("default", *at), ("one", "src/x.ts", 1)])
    assert ([r["name"] for r in diff["removed"]], [m["current_file"] for m in diff["moved"]]) == (removed, moved)
    assert [(e["name"], e["file"], e["listed_default"]) for e in diff.get("not_recorded", [])] == [("default", f, True) for f in told]
    assert (diff["added"], diff["changed"], snapshot["found_in_several"]) == ([], [], [])


def test_a_listed_default_read_by_eye_is_marked_as_one():
    """Its `extraction_gaps` row has the mark; another gap's has none."""
    at = [{"name": "default", "file": "src/core.js"}, {"name": "x", "file": "src/a.js"}]
    exports = [dict(row) for row in at]
    mod._mark_listed_default(exports, {"exports": [], "entry_point_diff": {
        "public": [{**row, "language": "javascript", **more} for row, more in zip(at, ({"listed_default": True}, {}))],
        "extraction_gaps": [{**at[0], "listed_default": True}, at[1]]}}, None)
    assert exports == [{**at[0], "listed_default": True}, at[1]]


@pytest.mark.skipif(not _pinned_ast_grep(), reason="no ast-grep of the version package.json pins")
@pytest.mark.parametrize("held, rows", [
    ([("default", "src/core.js", 2), ("one", "one.js", 1)], [("new.js", ["default"])]), ([("one", "one.js", 1)], []),
    ([("default", None, None), ("one", "one.js", 1)], [("new.js", ["default"])])],
    ids=["the-map-holds-one", "the-map-holds-none", "the-map-holds-one-with-no-file"])
def test_the_new_file_of_a_default_the_skill_holds_is_out_of_scope_api(tmp_path, held, rows):
    """As that of any public name that moved, which Update Skill then takes into the skill."""
    files = {**_LIB_JS, "index.js": "export { default } from './new.js';\nexport { one } from './one.js';\n", "one.js": "export function one() {}\n",
             "src/core.js": "export function helper() {}\n", "new.js": "function make() {}\nexport { make as default };\n"}
    snapshot, diff = _audit_js(tmp_path, files, held, "public-api", None)
    assert [(row["path"], row["names"]) for row in snapshot["outside_scope"]] == rows
    assert [r["name"] for r in diff["removed"]] == (["default"] if rows else []) and diff["added"] == diff["moved"] == []


def test_a_map_that_lists_no_entries_holds_no_default():
    row = {"name": "default", "file": "new.js", "line": 2, "entry": "index.js", "listed_default": True}
    for provenance in (None, {}, {"entries": 5}, {"entries": [7]}):
        assert mod._outside_scope({"entry_point_diff": {"outside_scope": [row]}}, provenance, {"new.js"}) == []


@pytest.mark.skipif(not _pinned_ast_grep(), reason="no ast-grep of the version package.json pins")
def test_an_export_public_through_it_alone_moves_as_it_did(tmp_path):
    """Earlier releases read `make`, off the public surface, and paired it with the entry of its old file."""
    files = {**_LIB_JS, "index.js": "export { default, table } from './src/core.js';\n", "src/core.js": _CORE_JS, "old.js": "export const z = 1;\n"}
    snapshot, diff = _audit_js(tmp_path, files, [("make", "old.js", 1), ("table", "src/core.js", 3)], "public-api", None)
    assert [(m["name"], m["current_file"]) for m in diff["moved"]] == [("make", "src/core.js")] and diff["removed"] == []
    assert [(e["public"], e["listed_default"]) for e in snapshot["exports"] if e["name"] == "make"] == [(False, True)]


@pytest.mark.skipif(not _pinned_ast_grep(), reason="no ast-grep of the version package.json pins")
@pytest.mark.parametrize("brief, gaps", [(None, []), ("scope:\n  exclude: ['src/core.js']\n", ["default"])],
                         ids=["the-same-brief", "left-out-since"])
def test_an_audit_compares_a_default_the_skill_holds(tmp_path, brief, gaps):
    """Once the map holds it: one the brief leaves out since is read by eye, as any export the map alone names, and one
    the source dropped is removed."""
    files = {**_LIB_JS, "index.js": _PASSES_CORE, "src/core.js": "const make = 1;\nexport { make as default };\nexport const a = 1;\n"}
    held = [("default", "src/core.js", 2), ("a", "src/core.js", 3)]
    snapshot, diff = _audit_js(tmp_path, files, held, None, brief)
    assert [g["name"] for g in snapshot["extraction_gaps"]] == gaps
    assert [r["name"] for r in diff["removed"]] == gaps and diff["added"] == []  # until the one read by eye is given
    files["src/core.js"] = "export const a = 1;\n"
    assert [r["name"] for r in _audit_js(tmp_path, files, held, None, brief)[1]["removed"]] == ["default"]


@pytest.mark.skipif(not _pinned_ast_grep(), reason="no ast-grep of the version package.json pins")
def test_a_public_api_audit_reports_no_internal_export_as_added(tmp_path):
    """#702 end to end: the runner and the build with --scope-type public-api, then the diff. An internal export
    the map lacks is listed off the surface, not added; one the map holds stays unchanged; a mapped export moved
    into an internal file is a move. Without the flag the same internal export reads as added, as before."""
    root = _tree(tmp_path / "src", {
        "pkg/__init__.py": "from .client import connect\n",
        "pkg/client.py": "def connect(url: str) -> None:\n    pass\n",
        "pkg/util.py": ("def helper(x: int) -> int:\n    return x\n\n\ndef legacy() -> None:\n    pass\n\n\n"
                        "def relocated() -> None:\n    pass\n"),
    })
    provenance = _write(tmp_path / "forge" / "provenance-map.json", {"entries": [
        {"export_name": name, "export_type": "function", "source_file": file, "source_line": line,
         "signature": signature, "confidence": "T1", "extraction_method": "ast-grep"}
        for name, file, line, signature in (
            ("connect", "pkg/client.py", 1, "def connect(url: str) -> None:"),
            ("legacy", "pkg/util.py", 5, "def legacy() -> None:"),
            ("relocated", "pkg/old.py", 1, "def relocated() -> None:"))]})
    data = tmp_path / "forge" / ".skf-audit" / "20260101-000000"
    data.mkdir(parents=True)
    scan = data / "scan-files.json"
    assert _run("scan-list", str(provenance), "-o", str(scan))[0] == 0
    results = {}
    for flag in (["--scope-type", "public-api"], []):
        extraction, snapshot = data / f"extraction{len(flag)}.json", tmp_path / "forge" / f"snapshot{len(flag)}.json"
        runner = subprocess.run([sys.executable, str(RUNNER), "--mode", "full", "--source-root", str(root),
                                 "--files-from", str(scan), "--head-cap", "0", *flag, "-o", str(extraction)],
                                capture_output=True, text=True, encoding="utf-8", timeout=300, check=False)
        assert runner.returncode == 0, runner.stderr
        code, line = _run("build", "--source-root", str(root), "--tier", "Forge", "--date", "t", "--provenance-map",
                          str(provenance), "--extraction", str(extraction), *flag, "-o", str(snapshot))
        assert code == 0 and line["complete"] is True
        diff = subprocess.run([sys.executable, str(DIFF), str(provenance), str(snapshot)], capture_output=True,
                              text=True, encoding="utf-8", timeout=120, check=False)
        results[bool(flag)] = (line, json.loads(diff.stdout))
    line, result = results[True]
    assert line["public_surface"] == {"problem": None, "marked_not_public": 3}
    assert (result["added"], [e["name"] for e in result["not_public"]], result["removed"]) == ([], ["helper"], [])
    assert [(m["name"], m["previous_file"], m["current_file"]) for m in result["moved"]] == [
        ("relocated", "pkg/old.py", "pkg/util.py")]
    assert result["summary"]["unchanged"] == 3 and result["changed"] == []
    line, result = results[False]
    assert line["public_surface"] is None
    assert ([e["name"] for e in result["added"]], result["not_public"]) == (["helper"], [])


# --------------------------------------------------------------------------
# the source read is the map's own commit, or any other
# --------------------------------------------------------------------------

ONE = {"a.ts": "export const kept = 1;\nexport const old = 1;\n"}


def _names_build(clone: Path, commit: str, files: tuple[str, ...] = ("a.ts",), scope: str | None = None, **runner):
    """A build over `clone` whose runner finds `kept`, which the map holds, and `old` in each of `files`."""
    provenance = {"source_repo": SOURCE_REPO, "source_commit": commit,
                  "entries": [{"export_name": "kept", "source_file": file} for file in files]}
    exports = [_export(name, file, line) for file in files for line, name in enumerate(("kept", "old"), 1)]
    snap = mod.build(clone, "Forge", "t", provenance, {"status": "ok", "exports": exports, **runner}, [], [],
                     scope_type=scope)
    return snap, [(e["name"], e["file"]) for e in snap["exports"] if e.get("exported_at_commit")]


def _says_nothing_of_the_commit(snap: dict) -> bool:
    """Neither the field nor a mark: step 3 then compares it as it always did."""
    return "files_at_map_commit" not in snap and all("exported_at_commit" not in e for e in snap["exports"])


@pytest.mark.parametrize("scope", [None, "full-library", "specific-modules", "component-library", "public-api"])
@pytest.mark.parametrize("short", [False, True], ids=["whole commit", "short commit"])
def test_every_export_is_marked_when_the_source_read_is_the_maps_commit(tmp_path, scope, short):
    """An audit of a skill at its own commit cannot see an addition: the map left the name out. A name the map holds
    takes no mark."""
    sha = _committed(tmp_path / CLONE, ONE)
    snap, marked = _names_build(tmp_path / CLONE, sha[:8].upper() if short else sha, scope=scope)
    assert marked == [("old", "a.ts")] and snap["files_at_map_commit"] == ["a.ts"]
    assert [e["exported_at_commit"] for e in snap["exports"] if "exported_at_commit" in e] == [True]


def test_public_api_outside_the_scope_is_marked_file_by_file(tmp_path):
    """Nothing in a file the map's own commit holds is new. A generated file, which git does not hold, takes no mark,
    and neither does any file of a newer commit or of a clone with an edit."""
    clone = tmp_path / CLONE
    sha = _committed(clone, {**ONE, "src/b.ts": "export const b = 1;\n"})
    (clone / "src" / "gen.ts").write_text("export const g = 1;\n", encoding="utf-8")
    outside = [{"name": name, "entry": "a.ts", "file": file} for name, file in (("b", "src/b.ts"), ("g", "src/gen.ts"))]

    def marks() -> list[tuple]:
        snap, _ = _names_build(clone, sha, entry_point_diff={"outside_scope": outside})
        return [(row["path"], json.dumps(row.get("at_map_commit"))) for row in snap["outside_scope"]]

    assert marks() == [("src/b.ts", "true"), ("src/gen.ts", "null")]
    (clone / "a.ts").write_text("export const kept = 2;\n", encoding="utf-8")
    assert marks() == [("src/b.ts", "null"), ("src/gen.ts", "null")]
    _committed(clone, {"a.ts": "export const kept = 3;\n"})
    assert marks() == [("src/b.ts", "null"), ("src/gen.ts", "null")]


def test_a_name_the_map_holds_in_another_file_alone_is_marked(tmp_path):
    """storybook declares `Props` in many files, and a map can hold one of them."""
    clone = tmp_path / CLONE
    sha = _committed(clone, {**ONE, "b.ts": ONE["a.ts"]})
    provenance = {"source_repo": SOURCE_REPO, "source_commit": sha, "entries": [
        {"export_name": name, "source_file": file} for name, file in (("old", "a.ts"), ("kept", "b.ts"))]}
    runner = {"status": "ok", "exports": [_export("old", "a.ts", 2), _export("old", "b.ts", 2)]}
    snap = mod.build(clone, "Forge", "t", provenance, runner, [], [])
    assert [(e["file"], e.get("exported_at_commit")) for e in snap["exports"]] == [("a.ts", None), ("b.ts", True)]


@pytest.mark.parametrize("read, marked", [("own", [("old", "a.ts")]), ("newer", [])])
def test_the_commit_of_the_tree_read_counts_not_the_clones(tmp_path, read, marked):
    """The clone SKF keeps can stand at another commit than the tree an audit reads."""
    clone, tree = tmp_path / CLONE, tmp_path / "tree"
    sha = _committed(clone, ONE)
    subprocess.run(["git", "clone", "-q", str(clone), str(tree)], check=True, capture_output=True, timeout=60)
    _committed(clone if read == "own" else tree, {"b.ts": "export const b = 1;\n"})
    provenance = {"source_repo": SOURCE_REPO, "source_commit": sha,
                  "entries": [{"export_name": "kept", "source_file": "a.ts"}]}
    snap = mod.build(tree, "Forge", "t", provenance, {"status": "ok", "exports": [_export("old", "a.ts", 2)]}, [], [],
                     recorded_root=clone)
    assert [(e["name"], e["file"]) for e in snap["exports"] if e.get("exported_at_commit")] == marked
    assert snap.get("files_at_map_commit", []) == [file for _, file in marked]


def test_an_untracked_file_beside_the_source_is_no_change_of_it(tmp_path):
    clone = tmp_path / CLONE
    sha = _committed(clone, ONE)
    _write(clone / "notes.txt", "mine")
    assert _names_build(clone, sha)[1] == [("old", "a.ts")]


def _git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True, timeout=60)


@pytest.mark.parametrize("flag", ["--assume-unchanged", "--skip-worktree"])
def test_a_file_git_was_told_not_to_look_at_proves_nothing(tmp_path, flag):
    """`git status` is silent on an edit of such a file, which may have dropped an export."""
    clone = tmp_path / CLONE
    sha = _committed(clone, {**ONE, "b.ts": ONE["a.ts"]})
    _git(clone, "update-index", flag, "a.ts")
    _write(clone / "a.ts", "export const other = 1;\n")
    assert subprocess.run(["git", "-C", str(clone), "status", "--porcelain"], capture_output=True, check=True,
                          timeout=60).stdout == b""
    snap, marked = _names_build(clone, sha, ("a.ts", "b.ts"))
    assert snap["files_at_map_commit"] == ["b.ts"] and marked == [("old", "b.ts")]


def test_a_status_git_cannot_give_proves_nothing(tmp_path):
    """It prints no change then either: here an edit, and a setting only `git status` refuses."""
    clone = tmp_path / CLONE
    sha = _committed(clone, ONE)
    _write(clone / "a.ts", "export const other = 1;\n")
    _git(clone, "config", "status.relativePaths", "no-boolean")
    said = subprocess.run(["git", "-C", str(clone), "status", "--porcelain"], capture_output=True, timeout=60)
    assert said.returncode != 0 and said.stdout == b""
    assert _says_nothing_of_the_commit(_names_build(clone, sha)[0])


def test_a_link_proves_nothing(tmp_path):
    """The commit holds where a tracked link points, not what is there: here a file outside the repository changed."""
    clone, target = tmp_path / CLONE, _write(tmp_path / "outside.ts", ONE["a.ts"])
    _write(clone / "a.ts", ONE["a.ts"])
    try:
        (clone / "link.ts").symlink_to(target)
    except OSError:
        pytest.skip("this system makes no symbolic link")
    sha = _committed(clone, {"run.ts": ONE["a.ts"]})
    os.chmod(clone / "run.ts", 0o755)
    sha = _committed(clone, {"b.ts": "export const b = 1;\n"})
    _write(target, "export const other = 1;\n")
    files = ("a.ts", "link.ts", "run.ts")  # an executable file is a file
    snap, marked = _names_build(clone, sha, files)
    assert snap["files_at_map_commit"] == ["a.ts", "run.ts"] and marked == [("old", "a.ts"), ("old", "run.ts")]


def test_a_file_of_a_submodule_proves_nothing(tmp_path):
    """The commit holds the submodule's commit, not its files, and a repository can hide what changed in it."""
    clone = tmp_path / CLONE
    _committed(clone / "sub", {"s.ts": ONE["a.ts"]})
    sha = _committed(clone, {**ONE, ".gitmodules": '[submodule "sub"]\n\tpath = sub\n\turl = ./sub\n\tignore = all\n'})
    _write(clone / "sub" / "s.ts", "export const other = 1;\n")
    snap, marked = _names_build(clone, sha, ("a.ts", "sub/s.ts"))
    assert snap["files_at_map_commit"] == ["a.ts"] and marked == [("old", "a.ts")]


def test_only_the_files_in_scope_are_listed_from_the_folder_read(tmp_path):
    """The source read can be a folder of its repository, and the map names files from there."""
    top = tmp_path / CLONE
    sha = _committed(top, {"pkg/a.ts": ONE["a.ts"], "pkg/other.ts": "export const o = 1;\n", "a.ts": "export const x = 1;\n"})
    provenance = {"source_repo": SOURCE_REPO, "source_commit": sha, "entries": [
        {"export_name": "kept", "source_file": file} for file in ("a.ts", "gone.ts")]}
    snap = mod.build(top / "pkg", "Forge", "t", provenance, {"status": "ok", "exports": [_export("kept", "a.ts", 1)]},
                     [], [], recorded_root=top)
    assert snap["files_at_map_commit"] == ["a.ts"]


def test_the_check_of_the_maps_commit_starts_no_file_monitor(tmp_path):
    """`core.fsmonitor` of the user's git config: git's own would stay behind for a clone that is Skill Forge's."""
    clone, monitor, started = tmp_path / CLONE, tmp_path / "monitor", tmp_path / "started"
    sha = _committed(clone, ONE)
    _write(monitor, f"#!/bin/sh\necho ran >> '{started.as_posix()}'\nexit 1\n")
    os.chmod(monitor, 0o755)
    subprocess.run(["git", "-C", str(clone), "config", "core.fsmonitor", monitor.as_posix()], check=True, timeout=60)
    subprocess.run(["git", "-C", str(clone), "status"], check=True, capture_output=True, timeout=60)
    assert started.exists()  # git starts it, when it is asked as a user asks
    started.unlink()
    assert _names_build(clone, sha)[1] == [("old", "a.ts")]
    assert not started.exists()


def test_a_name_read_by_eye_is_marked_at_the_maps_commit(tmp_path):
    """At that commit the mark needs no runner: the source is the one the skill was built from."""
    clone = tmp_path / CLONE
    sha = _committed(clone, ONE)
    provenance = {"source_repo": SOURCE_REPO, "source_commit": sha, "entries": [{"export_name": "kept", "source_file": "a.ts"}]}
    seen = {"name": "old", "type": "const", "file": "a.ts", "line": 2, "signature": "old"}
    snap = mod.build(clone, "Quick", "t", provenance, None, ["a.ts"], [seen])
    assert [e.get("exported_at_commit") for e in snap["exports"]] == [True]


def test_a_file_the_maps_commit_does_not_hold_takes_no_mark(tmp_path):
    """One git ignores, and the only one in scope: the list says so, and a relocation can still add to it."""
    clone = tmp_path / CLONE
    sha = _committed(clone, {**ONE, ".gitignore": "gen.ts\n"})
    _write(clone / "gen.ts", ONE["a.ts"])
    snap, marked = _names_build(clone, sha, ("gen.ts",))
    assert snap["files_at_map_commit"] == [] and marked == []


ADDRESS = "https://example.com/acme/ui"


def _at_an_address(tree: Path, commit: str, address: str = ADDRESS, **source) -> dict:
    """A build of the private `tree` an audit opened for a skill whose map records a web address as its source."""
    provenance = {"source_repo": SOURCE_REPO, "source_commit": commit, **source,
                  "entries": [{"export_name": "kept", "source_file": "a.ts"}]}
    return mod.build(tree, "Quick", "t", provenance, {"status": "ok", "exports": [_export("old", "a.ts", 2)]}, [], [],
                     root_text=address, recorded_root=Path(address))


@pytest.mark.parametrize("address, source", [
    (ADDRESS, {}), ("https://Example.com/Acme/UI.git", {}), (ADDRESS, {"source_repo": "git@example.com:acme/ui.git"}),
    ("https://github.com/acme/ui", {"source_repo": "acme/ui"}), (ADDRESS, {"source_ref": "v1.0.0"}),
], ids=["as written", "another case", "another form", "the short form", "with a ref"])
def test_a_skill_read_from_a_web_address_is_told_apart_at_its_own_commit(tmp_path, address, source):
    """Quick tier reads github.com without a clone: the tree step 1 opens at that commit is what it read."""
    sha = _committed(tmp_path / "tree", ONE)
    snap = _at_an_address(tmp_path / "tree", sha, address, **source)
    assert snap["files_at_map_commit"] == ["a.ts"] and [e["exported_at_commit"] for e in snap["exports"]] == [True]


def test_the_recorded_address_reaches_the_build_from_the_command_line(tmp_path):
    """As step 2 calls it: `--source-path` is what the map records, `--source-root` the private tree."""
    sha = _committed(tmp_path / "tree", ONE)
    provenance = _write(tmp_path / "map.json", {"source_repo": SOURCE_REPO, "source_commit": sha, "entries": [
        _entry("kept", "a.ts", "const")]})
    out = tmp_path / "snapshot.json"
    code, line = _run("build", "--source-root", str(tmp_path / "tree"), "--source-path", ADDRESS, "--project-root",
                      str(tmp_path), "--tier", "Quick", "--date", "t", "--provenance-map", str(provenance), "-o", str(out))
    assert code == 0, line
    snap = json.loads(out.read_text(encoding="utf-8"))
    assert (snap["source_root"], snap["files_at_map_commit"]) == (ADDRESS, ["a.ts"])


@pytest.mark.parametrize("change", ["newer commit", "edited", "another repository", "short commit", "a local ref",
                                    "a Local ref", "a folder", "no repository"])
def test_a_web_address_proves_nothing_of_any_other_tree(tmp_path, change):
    tree = tmp_path / "tree"
    sha = commit = _committed(tree, ONE)
    address, source = ADDRESS, {}
    if change == "newer commit":
        _committed(tree, {"b.ts": "export const b = 1;\n"})
    elif change == "edited":
        _write(tree / "a.ts", ONE["a.ts"] + "export const more = 1;\n")
    elif change == "another repository":
        source = {"source_repo": "https://example.com/acme/other"}
    elif change == "short commit":
        commit = sha[:12]
    elif change in ("a local ref", "a Local ref"):
        source = {"source_ref": change.split()[1]}
    elif change == "a folder":
        address = "acme/ui"  # a source beside the project, though `owner/repo` can name a repository too
        source = {"source_repo": "https://github.com/acme/ui"}
    else:
        source = {"source_repo": None}
    assert _says_nothing_of_the_commit(_at_an_address(tree, commit, address, **source))


@pytest.mark.parametrize("change", ["edited", "staged", "newer commit", "local folder", "no commit in the map",
                                    "commit not in the clone", "a branch of that name", "a stack's commits", "no map"])
def test_any_other_source_says_nothing_of_the_commit(tmp_path, change):
    clone = tmp_path / ("mine" if change == "local folder" else CLONE)
    sha = commit = _committed(clone, ONE)
    file = "a.ts"
    if change in ("edited", "staged"):
        _write(clone / "a.ts", ONE["a.ts"] + "export const more = 1;\n")
        if change == "staged":
            _git(clone, "add", "-A")
    elif change == "newer commit":
        _committed(clone, {"b.ts": "export const b = 1;\n"})
    elif change == "no commit in the map":
        commit = ""
    elif change == "commit not in the clone":
        commit = ("0" if sha[0] != "0" else "1") + sha[1:]
    elif change == "a branch of that name":  # git reads `deadbeef` as the branch, whatever it stands at
        commit = "deadbeef" if not sha.startswith("deadbeef") else "beefdead"
        _git(clone, "branch", commit)
    elif change == "a stack's commits":
        commit = {SOURCE_REPO: sha}
    source = {"source_root": str(clone)} if change == "local folder" else {"source_repo": SOURCE_REPO}
    provenance = {**source, "source_commit": commit, "entries": [{"export_name": "kept", "source_file": file}]}
    snap = mod.build(clone, "Forge", "t", None if change == "no map" else provenance,
                     {"status": "ok", "exports": [_export("old", file, 2)]}, [], [])
    assert [e["name"] for e in snap["exports"]] == ["old"] and _says_nothing_of_the_commit(snap)


def test_the_check_of_the_maps_commit_writes_nothing_into_the_clone(tmp_path):
    """Other runs read the same clone: a file touched but not changed is no change, and its index stays as it is."""
    clone = tmp_path / CLONE
    sha = _committed(clone, ONE)
    os.utime(clone / "a.ts", (1, 1))
    index = clone / ".git" / "index"
    before = index.read_bytes()
    assert _names_build(clone, sha)[1] == [("old", "a.ts")]
    assert index.read_bytes() == before


@pytest.mark.parametrize("read", ["own", "newer"])
def test_the_build_says_what_step_3_does_with_an_entry_it_lacks(tmp_path, read):
    """At the map's own commit nothing can have been removed: such an entry is listed as read differently, but for one
    of a file that commit does not hold. At any other commit each is reported removed, word for word as before."""
    clone = tmp_path / CLONE
    files, passed_on = ("src/mock.ts", "src/two.ts", "gen.ts"), MOCK + "export * from 'zod';\n"  # may give any name
    sha = _committed(clone, {"src/mock.ts": passed_on, "src/two.ts": passed_on, "x.go": "package x\n",
                             ".gitignore": "gen.*\n"})
    for file, held in (("gen.ts", MOCK), ("gen.go", "package gen\n")):
        _write(clone / file, held)
    if read == "newer":
        _committed(clone, {"b.ts": "export const b = 1;\n"})
    entries = [_entry("mockChannel_def", file, "function") for file in files]
    entries += [_entry("_hidden", file, "function") for file in ("x.go", "gen.go")]
    snap = mod.build(clone, "Forge", "t", {"source_repo": SOURCE_REPO, "source_commit": sha, "entries": entries},
                     {"status": "ok", "exports": [_export("mockChannel", file, 1) for file in files]}, [], [])
    second = [w.partition(", so ")[2] for w in snap["warnings"] if "another name of an export" in w]
    no_rule = [w.partition("), so ")[2] for w in snap["warnings"] if "no rule can check" in w]
    counted = [" ".join(w.split()[:3]) for w in snap["warnings"]]  # of the entries it names, not of all
    assert counted == (["1 map entry", "2 map entries", "1 map entry", "1 map entry"] if read == "own" else
                       ["3 map entries", "2 map entries"])
    mock, two, gen = (f"mockChannel_def for mockChannel ({file})" for file in files)
    if read == "own":
        assert second == [f"step 3 reports it removed: {gen}",
                          f"step 3 lists them as read differently from the map: {mock}, {two}"]
        assert no_rule == ["step 3 may report it removed: _hidden (gen.go)",
                           "step 3 may list it as read differently from the map: _hidden (x.go)"]
    else:
        assert second == [f"step 3 reports them removed: {mock}, {two}, {gen}"]
        assert no_rule == ["step 3 may report them removed: _hidden (x.go), _hidden (gen.go)"]
    assert [(u["file"], u.get("at_map_commit")) for u in snap["unchecked"]] == [
        ("x.go", True if read == "own" else None), ("gen.go", None)]
    gone = {(e["name"], e["file"]) for e in _rediff(entries, snap, own_commit=True)["removed"]}
    assert gone == {("_hidden", "gen.go"), ("mockChannel_def", "gen.ts")} | (
        set() if read == "own" else {("_hidden", "x.go"), ("mockChannel_def", files[0]), ("mockChannel_def", files[1])})


@pytest.mark.parametrize("read", ["own", "newer"])
def test_a_gap_to_read_by_eye_says_when_nothing_can_have_been_removed(tmp_path, read):
    clone = tmp_path / CLONE
    sha = _committed(clone, {"a.py": "_SECRET = 1\n", ".gitignore": "gen.py\n"})
    _write(clone / "gen.py", "_SECRET = 1\n")
    if read == "newer":
        _committed(clone, {"b.py": "b = 1\n"})
    runner = {"status": "ok", "exports": [], "entry_point_diff": {"extraction_gaps": [
        {"name": "Drop", "language": "python", "entry": "a.py", "file": None, "line": None}]}}
    snap = mod.build(clone, "Forge", "t", {"source_repo": SOURCE_REPO, "source_commit": sha, "entries": [
        _entry("_SECRET", file, "constant") for file in ("a.py", "gen.py")]}, runner, [], [])
    own = True if read == "own" else None
    assert {(g["name"], g["file"]): g.get("at_map_commit") for g in snap["extraction_gaps"]} == {
        ("Drop", None): own, ("_SECRET", "a.py"): own, ("_SECRET", "gen.py"): None}


@pytest.mark.parametrize("case", ["own", "newer", "ignored file", "no file in scope", "moved on since", "no arguments",
                                  "local folder"])
def test_an_export_relocated_at_the_maps_own_commit_is_no_drift(tmp_path, case):
    """An entry that names no file is searched for outside the scan list, where the source declares it as another kind.
    The commit holds that file too, so the kind did not change: the two readings differ."""
    clone, file = tmp_path / ("mine" if case == "local folder" else CLONE), "lib/z.ts"
    sha = _committed(clone, {**ONE, ".gitignore": "gen/\n", file: "export class Nowhere {}\nexport class Other {}\n"})
    if case == "ignored file":
        file = _write(clone / "gen" / "z.ts", "export class Nowhere {}\n").relative_to(clone).as_posix()
    if case == "newer":
        _committed(clone, {"b.ts": "export const b = 1;\n"})
    entries = [{"export_name": "Nowhere", "export_type": "interface"}]
    entries += [] if case == "no file in scope" else [_entry("kept", "a.ts", "const", source_line=1)]
    provenance = _write(tmp_path / "map.json", {"source_repo": SOURCE_REPO, "source_commit": sha, "entries": entries})
    snapshot, diff = tmp_path / "snapshot.json", tmp_path / "diff.json"
    kept = {**_export("kept", "a.ts", 1), "export_type": "const"}
    line = _run("build", "--source-root", str(clone), "--tier", "Forge+", "--date", "t", "--provenance-map",
                str(provenance), "--extraction", str(_write(tmp_path / "x.json", {"status": "ok", "exports": [kept]})),
                "-o", str(snapshot))
    assert line[0] == 0, line
    snap = json.loads(snapshot.read_text(encoding="utf-8"))
    _write(diff, {"removed": [], "no_source_file": [{"name": "Nowhere", "file": None}]})
    found = _write(tmp_path / "found.json", {"status": "ok", "exports": [
        {**_export("Nowhere", file, 1), "export_type": "class"}]})
    if case == "moved on since":  # another run moved the clone between the two commands
        _committed(clone, {file: "export class Nowhere { x = 1 }\n"})
    root = [] if case == "no arguments" else ["--source-root", str(clone), "--provenance-map", str(provenance)]
    code, line = _run("relocate", str(snapshot), "--diff", str(diff), "--extraction", str(found), *root)
    assert (code, line["added"]) == (0, 1), line
    after = json.loads(snapshot.read_text(encoding="utf-8"))
    result = _rediff(entries, after, own_commit=True)
    rows = [(row["name"], row["field"], row["baseline_value"], row["current_value"])
            for row in result["changed"] + result.get("read_differently", [])]
    assert rows == [("Nowhere", "type", "interface", "class")]
    if case in ("own", "no file in scope"):
        assert result["changed"] == [] and after["files_at_map_commit"] == sorted({*snap["files_at_map_commit"], file})
        assert [e.get("exported_at_commit") for e in after["exports"] if e["file"] == file] == [True]
    else:
        assert len(result["changed"]) == 1 and after.get("files_at_map_commit") == snap.get("files_at_map_commit")
        assert ("files_at_map_commit" in after) is (case not in ("newer", "local folder"))
        assert all("exported_at_commit" not in e for e in after["exports"])



PY = "def kept() -> None:\n    pass\n\n\ndef old() -> None:\n    pass\n"
PY_FRESH = "\n\ndef fresh() -> None:\n    pass\n"
# An internal class, and the file that makes it public only at the newer commit: cocoindex's `GPURunner`, which
# `_internal/runner.py` declares in 1.0.0 and `_internal/api.py` lists in its `__all__` from 1.4.0 on. Each: the files
# that stay, what a map built then holds of `Runner`, and that file with its text at the two commits.
MADE_PUBLIC = {
    "python": ({"pkg/_internal/runner.py": "class Runner:\n    pass\n\n\nclass GPURunner:\n    pass\n"},
               {"pkg/_internal/runner.py": "class"},
               ("pkg/__init__.py", "from ._internal.runner import Runner\n\n__all__ = ['Runner']\n",
                "from ._internal.runner import GPURunner, Runner\n\n__all__ = ['GPURunner', 'Runner']\n")),
    "typescript": ({"internal/runner.ts": "export class Runner {}\nexport class GPURunner {}\n",
                    "package.json": '{"name": "p", "exports": "./index.ts"}'},
                   {"internal/runner.ts": "class", "index.ts": "re-export"},
                   ("index.ts", "export { Runner } from './internal/runner';\n",
                    "export { GPURunner, Runner } from './internal/runner';\n")),
}


@pytest.mark.skipif(not _pinned_ast_grep(), reason="no ast-grep of the version package.json pins")
@pytest.mark.parametrize("scope", [None, "full-library", "public-api"])
@pytest.mark.parametrize("language", MADE_PUBLIC)
def test_a_class_another_file_makes_public_later_is_added_and_graded(tmp_path, language, scope):
    """That its own file declared it at the map's commit does not say it was public then. At a newer commit it is
    reported and graded, so a `maintain` run does not skip the update that brings it in."""
    stay, held, (gate, then, now) = MADE_PUBLIC[language]
    clone, files = tmp_path / CLONE, sorted(file for file in [*stay, gate] if not file.endswith(".json"))
    sha = _committed(clone, {**stay, gate: then})
    _committed(clone, {gate: now})
    paths = {name: tmp_path / f"{name}.json" for name in ("scan", "runner", "snapshot", "diff", "findings")}
    provenance = _write(tmp_path / "forge" / "provenance-map.json", {
        "source_repo": SOURCE_REPO, "source_commit": sha,
        "entries": [{"export_name": "Runner", "export_type": kind, "source_file": file} for file, kind in held.items()]})
    typed = ["--scope-type", scope] if scope else []

    def run(script: Path, *args: object) -> str:
        done = subprocess.run([sys.executable, str(script), *map(str, args)], capture_output=True, text=True,
                              encoding="utf-8", timeout=300, check=False)
        assert done.returncode == (1 if script == DIFF else 0), done.stdout + done.stderr
        return done.stdout
    run(RUNNER, "--mode", "full", "--source-root", clone, "--files-from", _write(paths["scan"], files), "--head-cap", "0",
        "-o", paths["runner"], *typed)
    run(SCRIPT, "build", "--source-root", clone, "--tier", "Forge", "--date", "t", "--provenance-map", provenance,
        "--extraction", paths["runner"], "-o", paths["snapshot"], *typed)
    diff = json.loads(run(DIFF, provenance, paths["snapshot"]))
    assert {row["name"] for row in diff["added"]} == {"GPURunner"} and "not_recorded" not in diff
    _write(paths["diff"], diff)
    run(CLASSIFY, "--from-diff", paths["diff"], "-o", paths["findings"])
    graded = json.loads(run(CLASSIFY, paths["findings"]))
    assert graded["drift_score"] == "SIGNIFICANT" and graded["by_severity"]["MEDIUM"] == len(diff["added"])


# --------------------------------------------------------------------------
# the runner's warnings
# --------------------------------------------------------------------------


def _outside(file: str) -> str:
    return (f"public entry point {file} (subpath '.' of package p) is outside the files in scope: widen scope.include "
            "to document the names it exports (entry_point_diff.outside_scope), which effective_denominator leaves out")


@pytest.mark.parametrize("files, said", [
    (["a.ts"], "1 public entry point of the source is not in the provenance map, so this audit does not read what it "
               "declares: a.ts"),
    (["a.ts", "b.ts", "c.ts"], "3 public entry points of the source are not in the provenance map, so this audit does "
                               "not read what they declare: a.ts, b.ts, c.ts"),
    (["a.ts", "b.ts", "c.ts", "d.ts", "e.ts"], "5 public entry points of the source are not in the provenance map, so "
                                               "this audit does not read what they declare: a.ts, b.ts, c.ts and 2 "
                                               "more")])
def test_the_runners_warnings_reach_the_snapshot(tmp_path, files, said):
    """Each once, as the runner wrote it, and the entry points outside the scan list as one line that does not tell a
    user to widen a scope an audit does not have."""
    runner = {"status": "ok", "exports": [], "warnings": [_outside(files[0]), "no reader for x.zig", 7,
                                                          *map(_outside, files[1:])]}
    snap = mod.build(_tree(tmp_path, {}), "Forge", "t", None, runner, [], [])
    assert snap["warnings"] == ["no reader for x.zig", said]


def test_a_runner_without_warnings_adds_none(tmp_path):
    for runner in ({"status": "ok"}, {"status": "ok", "warnings": None}, None):
        assert mod.build(_tree(tmp_path, {}), "Forge", "t", None, runner, [], [])["warnings"] == []


@pytest.mark.skipif(not _pinned_ast_grep(), reason="no ast-grep of the version package.json pins")
def test_the_runners_own_words_for_an_entry_point_are_read(tmp_path):
    """The runner writes the sentence, this script reads it: a change of its words must fail here. It writes one for
    each subpath, and a file behind two of them is one file."""
    root = _tree(tmp_path / "src", {"package.json": '{"name": "p", "exports": {".": "./index.ts", "./b": "./index.ts"}}',
                                    "index.ts": "export * from './a';\n", "a.ts": "export const a = 1;\n"})
    out = tmp_path / "x.json"
    subprocess.run([sys.executable, str(RUNNER), "--mode", "full", "--source-root", str(root), "--files-from",
                    str(_write(tmp_path / "scan.json", ["a.ts"])), "--head-cap", "0", "-o", str(out)],
                   capture_output=True, timeout=300, check=True)
    runner = json.loads(out.read_text(encoding="utf-8"))
    assert len([w for w in runner["warnings"] if "entry point" in w]) == 2
    snap = mod.build(root, "Forge", "t", None, runner, [], [])
    assert [w for w in snap["warnings"] if "entry point" in w] == [
        "1 public entry point of the source is not in the provenance map, so this audit does not read what it "
        "declares: index.ts"]


@pytest.mark.skipif(not _pinned_ast_grep(), reason="no ast-grep of the version package.json pins")
def test_a_typescript_barrel_off_the_scan_list_still_marks_the_surface(tmp_path):
    """#702: the map cites only the file that defines the exports; the package's barrel (package.json `main` ->
    src/index.ts) is not on the scan list, yet the runner's entry-point trace marks the re-exported `connect`
    public and `helper` not, so the diff lists `helper` off the surface."""
    root = _tree(tmp_path / "src", {
        "pkg/package.json": '{"name": "pkg", "version": "1.0.0", "main": "src/index.ts"}\n',
        "pkg/src/index.ts": 'export { connect } from "./client";\n',
        "pkg/src/client.ts": ("export function connect(url: string): void {}\n\n"
                              "export function helper(x: number): number {\n  return x;\n}\n"),
    })
    provenance = _write(tmp_path / "forge" / "provenance-map.json", {"entries": [
        {"export_name": "connect", "export_type": "function", "source_file": "pkg/src/client.ts", "source_line": 1,
         "confidence": "T1", "extraction_method": "ast-grep"}]})
    data = tmp_path / "forge" / ".skf-audit" / "20260101-000000"
    data.mkdir(parents=True)
    scan, extraction = data / "scan-files.json", data / "extraction.json"
    assert _run("scan-list", str(provenance), "-o", str(scan))[0] == 0
    assert json.loads(scan.read_text(encoding="utf-8")) == ["pkg/src/client.ts"]
    runner = subprocess.run([sys.executable, str(RUNNER), "--mode", "full", "--source-root", str(root),
                             "--files-from", str(scan), "--head-cap", "0", "--scope-type", "public-api",
                             "-o", str(extraction)],
                            capture_output=True, text=True, encoding="utf-8", timeout=300, check=False)
    assert runner.returncode == 0, runner.stderr
    snapshot = tmp_path / "forge" / "extraction-snapshot.json"
    code, line = _run("build", "--source-root", str(root), "--tier", "Forge", "--date", "t", "--provenance-map",
                      str(provenance), "--extraction", str(extraction), "--scope-type", "public-api",
                      "-o", str(snapshot))
    assert (code, line["complete"], line["public_surface"]) == (0, True, {"problem": None, "marked_not_public": 1})
    snap = json.loads(snapshot.read_text(encoding="utf-8"))
    assert {e["name"]: e["public"] for e in snap["exports"]} == {"connect": True, "helper": False}
    diff = subprocess.run([sys.executable, str(DIFF), str(provenance), str(snapshot)], capture_output=True,
                          text=True, encoding="utf-8", timeout=120, check=False)
    result = json.loads(diff.stdout)
    assert (diff.returncode, result["added"], [n["name"] for n in result["not_public"]]) == (0, [], ["helper"])


def test_an_audit_reads_a_signature_a_repair_read_by_eye_as_any_other(tmp_path):
    """Update Skill keeps the runner's own reading of such an entry as `extracted_signature`. A snapshot gives a
    signature as one string, so the audit lists the entry as not compared, with the key and without it, before the
    repair and after it."""
    file, line = "src/spy.ts", "export function onMockCall(callback: Listener): () => void {"
    root = _tree(tmp_path / "src", {file: f"type Listener = (mock: Mock) => void;\n{line}\n  return () => {{}};\n}}\n"})
    runner = {"status": "ok", "exports": [_export("onMockCall", file, 2, signature=line, signature_line=line,
                                                  ast_node_type="export_statement")]}
    read = {"params": ["callback: Listener"], "return_type": "() => void"}
    entry = {"export_name": "onMockCall", "export_type": "function", "source_file": file, "source_line": 2,
             "confidence": "T1", "extraction_method": "ast-grep", **read}
    by_eye = {**entry, "params": ["callback: (mock: Mock) => void"], "signature_source": "T1-low"}
    diffs = []
    for held in (entry, by_eye, {**by_eye, "extracted_signature": read}):
        snap = mod.build(root, "Forge", "t", {"skill_type": "single", "signature_format": 2, "entries": [held]}, runner,
                         [], [])
        diffs.append(diff_mod.diff_inventories([held], snap["exports"], signature_format=2))
    assert diffs[0] == diffs[1] == diffs[2]
    assert (diffs[0]["changed"], diffs[0]["summary"]["signature_unverified"]) == ([], 1)


@pytest.mark.skipif(not _pinned_ast_grep(), reason="no ast-grep of the version package.json pins")
@pytest.mark.parametrize("now, changed", [("Promise<R3>", []), ("Promise<Q3>", [("fn3", "return_type")])],
                         ids=["the-same-source", "another-return-type"])
def test_a_second_name_on_a_line_too_long_to_hold_is_compared_with_the_whole_line(tmp_path, now, changed):
    """A types file on one line of more than 10,000 characters, where a return type runs on into what follows it: the
    map has the one read from the whole line, and the runner's record holds a part of the line."""
    line = ";".join(f"export declare function fn{i}(first: string, second?: number): Promise<R{i}>" for i in range(200)) + ";\n"
    clone = tmp_path / CLONE
    sha = _committed(clone, {"index.d.ts": line})
    tree = _tree(tmp_path / "tree", {"index.d.ts": line.replace("Promise<R3>", now)})
    read = {}
    for root in (clone, tree):
        out = tmp_path / f"{root.name}.json"
        done = subprocess.run([sys.executable, str(RUNNER), "--mode", "full", "--source-root", str(root), "--head-cap", "0",
                               "-o", str(out)], capture_output=True, text=True, encoding="utf-8", timeout=300, check=False)
        assert done.returncode == 0, done.stderr
        read[root] = json.loads(out.read_text(encoding="utf-8"))
    entries = [_entry(e["export_name"], "index.d.ts", "function", 1, params=["first: string", "second?: number"],
                      return_type=e["return_type"]) for e in read[clone]["exports"]]
    entries.append({**next(e for e in entries if e["export_name"] == "fn3"), "export_name": "fn3_def"})
    provenance = {"source_repo": SOURCE_REPO, "source_commit": sha, "signature_format": 2, "entries": entries}
    snap = mod.build(tree, "Forge", "t", provenance, read[tree], [], [], recorded_root=clone)
    diff = diff_mod.diff_inventories(entries, snap["exports"], variants=diff_mod.variants_from_data(snap), signature_format=2)
    assert [(row["name"], row["field"]) for row in diff["changed"]] == changed
    assert (diff["added"], diff["removed"], diff["summary"]["folded_variants"]) == ([], [], 1)
    assert diff["summary"]["signature_unverified"] == 199  # each export's own entry, as beside any snapshot


# --------------------------------------------------------------------------
# a source read at the map's own commit shows no drift
# --------------------------------------------------------------------------

# What made an audit of unchanged source report drift. Each: the files, the map's entry (name, type, file, line) and
# the rows its reading gives.
CAUSES = {
    "a constant left to a reader": ({"a.py": "LIMIT = 5\n"}, ("LIMIT", "constant", "a.py", 1), [("removed", None)]),
    "a name of a compiled module": ({"pkg/__init__.py": "from .core import Pool\n"},
                                    ("Pool", "class", "pkg/__init__.py", 1), [("removed", None)]),
    "a package": ({"pkg/kafka/__init__.py": PY}, ("lib.kafka", "package", "pkg/kafka/__init__.py", 1),
                  [("removed", None)]),
    "a name with its module path": ({"ops/text.py": "class Splitter:\n    pass\n"},
                                    ("ops.text.Splitter", "class", "ops/text.py", 1), [("removed", None)]),
    "an entry that is no name": ({"pkg/__init__.py": PY}, ("acme (package)", "module", "pkg/__init__.py", 1),
                                 [("removed", None)]),
    "a wrong kind": ({"r.ts": "export interface Renderer {}\n"}, ("Renderer", "type", "r.ts", 1), [("changed", "type")]),
    "a kind the runner has no word for": (
        {"d.py": "from dataclasses import dataclass\n\n\n@dataclass\nclass Row:\n    x: int\n"},
        ("Row", "dataclass", "d.py", 5), [("changed", "type")]),
    "a name below the top level": (
        {"t.py": "from typing import TYPE_CHECKING\n\nif TYPE_CHECKING:\n    from .x import Late\nelse:\n    Late = 1\n"},
        ("Late", "constant", "t.py", 6), [("removed", None)]),
    "the line of the declaration": ({"b.ts": "const Button = 1;\n\nexport { Button };\n"}, ("Button", "const", "b.ts", 1),
                                    [("changed", "line")]),
    "a line past the end": ({"l.py": "def run() -> None:\n    pass\n"}, ("run", "function", "l.py", 90),
                            [("changed", "line")]),
    "another file": ({"old.ts": "export const x = 1;\n", "new.ts": "export const Card = 1;\nexport const y = 1;\n"},
                     ("Card", "const", "old.ts", 1), [("moved", None)]),
}


# Those the source at the map's commit settles at any later one too.
SETTLED = {"a name with its module path", "a wrong kind", "a kind the runner has no word for"}


@pytest.fixture(scope="module")
def causes(tmp_path_factory):
    """The diff of the map of all CAUSES against the source at its own commit, then with one change elsewhere."""
    base = tmp_path_factory.mktemp("causes")
    clone = base / CLONE
    at = {cause: f"c{i}" for i, cause in enumerate(CAUSES)}
    sha = _committed(clone, {**{f"{at[cause]}/{file}": text for cause, (files, *_) in CAUSES.items()
                                for file, text in files.items()}, ".gitignore": "gen.py\n", "z.py": PY})
    _write(clone / "gen.py", "def other() -> None:\n    pass\n")  # generated, and the skill was built from another one
    entries = [{"export_name": name, "export_type": kind, "source_file": f"{at[cause]}/{file}", "source_line": line}
               for cause, (_, (name, kind, file, line), _) in CAUSES.items()]
    entries += [{"export_name": name, "export_type": kind, "source_file": file, "source_line": line}
                for name, kind, file, line in (("made", "function", "gen.py", 1),
                                               ("y", "const", f"{at['another file']}/new.ts", 2))]
    files = sorted({f"{at[cause]}/{file}" for cause, (held, *_) in CAUSES.items() for file in held} | {"gen.py"})
    scan, extraction, seen = _write(base / "scan.json", files), base / "extraction.json", {}
    for change in (None, "newer commit", "uncommitted change"):  # each on top of the one before
        if change == "newer commit":
            _committed(clone, {"z.py": PY + PY_FRESH})
        elif change == "uncommitted change":
            sha = _committed(clone, {"w.py": PY})
            _write(clone / "w.py", PY + PY_FRESH)
        provenance = _write(base / "forge" / "provenance-map.json", {
            "source_repo": SOURCE_REPO, "source_commit": sha, "entries": entries})
        done = subprocess.run([sys.executable, str(RUNNER), "--mode", "full", "--source-root", str(clone),
                               "--files-from", str(scan), "--head-cap", "0", "-o", str(extraction)],
                              capture_output=True, text=True, encoding="utf-8", timeout=300, check=False)
        assert done.returncode == 0, done.stderr
        snapshot = base / f"snapshot-{len(seen)}.json"
        code, line = _run("build", "--source-root", str(clone), "--tier", "Forge", "--date", "t", "--provenance-map",
                          str(provenance), "--extraction", str(extraction), "-o", str(snapshot))
        assert code == 0, line
        diff = subprocess.run([sys.executable, str(DIFF), str(provenance), str(snapshot)], capture_output=True,
                              text=True, encoding="utf-8", timeout=120, check=False)
        seen[change] = diff.returncode, json.loads(diff.stdout), json.loads(snapshot.read_text(encoding="utf-8"))
    return seen, at, entries


def _rows_of(rows: list[dict], folder: str) -> list[tuple]:
    return [(row["read_as"], row.get("field")) for row in rows
            if (row.get("file") or row.get("previous_file")).startswith(f"{folder}/")]


@pytest.mark.skipif(not _pinned_ast_grep(), reason="no ast-grep of the version package.json pins")
@pytest.mark.parametrize("cause", CAUSES)
def test_unchanged_source_shows_no_drift_but_what_was_read_differently(causes, cause):
    """At the map's own commit each cause gives its rows in read_differently[] alone; one commit later, elsewhere, those
    the two sources do not prove unchanged are drift again, as before: this commit could have made them."""
    (seen, at, _), (_, (name, *_), rows) = causes, CAUSES[cause]
    _, own, _ = seen[None]
    assert _rows_of(own["read_differently"], at[cause]) == rows
    assert name in [row["name"] for row in own["read_differently"]]
    _, newer, _ = seen["newer commit"]
    assert _rows_of([{"read_as": kind, **row} for kind in ("removed", "changed", "moved") for row in newer[kind]],
                    at[cause]) == ([] if cause in SETTLED else rows)


@pytest.mark.skipif(not _pinned_ast_grep(), reason="no ast-grep of the version package.json pins")
def test_a_file_the_commit_does_not_hold_can_still_drop_an_export(causes):
    """A generated file git ignores can change with the commit unread by anyone: its rows stay drift."""
    code, own, snap = causes[0][None]
    assert "gen.py" not in snap["files_at_map_commit"] and len(snap["files_at_map_commit"]) == len(snap["files"]) - 1
    assert (code, own["changed"], own["moved"]) == (1, [], [])
    assert [(row["name"], row["file"]) for row in own["removed"]] == [("made", "gen.py")]


@pytest.mark.skipif(not _pinned_ast_grep(), reason="no ast-grep of the version package.json pins")
@pytest.mark.parametrize("change", ["newer commit", "uncommitted change"])
def test_any_other_source_is_diffed_as_it_always_was(causes, change):
    """Word for word, and with neither of the two lists. The list of signatures, empty here, is every audit's."""
    seen, _, entries = causes
    code, result, snap = seen[change]
    assert code == 1 and _says_nothing_of_the_commit(snap)
    before = diff_mod.diff_inventories(
        entries, snap["exports"], variants=diff_mod.variants_from_data(snap), same=diff_mod.same_from_data(snap),
        unsourced=diff_mod.unsourced_from_data(snap))
    assert (result["signature_differs"], result["summary"]["signature_differs"]) == ([], 0)
    rest = {**result, "summary": {key: n for key, n in result["summary"].items() if key != "signature_differs"}}
    assert json.dumps({key: value for key, value in rest.items() if key != "signature_differs"}) == json.dumps(before)
