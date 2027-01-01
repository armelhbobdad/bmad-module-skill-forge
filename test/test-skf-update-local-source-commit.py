#!/usr/bin/env python3
"""An update of a skill built from a local git folder records the commit it read.

Create Skill records, for a local folder, the commit the folder is on
(`source_commit`) and `source_ref` `local`. Update Skill used to read the
folder at HEAD but keep the creation commit, so the next Test Skill compared
HEAD with a stale pin and stopped with `workspace-drift` (create, test,
update, test). These tests pin the prose that fixes it:

- load-baseline.md §6b, for a source the source-tree helper skips (a local
  folder), reads the folder's commit with skf-check-workspace-drift.py
  (`--allow-drift`, so it never halts) and binds `{local_head_commit}` from its
  `head_sha` when the status is `ok` or `overridden`; §7 shows the move, and
  §8 keeps the binding in run-context.json;
- write.md §2 binds `{record_commit}` (the remote commit, else the local
  folder's, else unset) and uses it for `--source-commit` and for
  `{map_source_commit}`; write-metadata.md's call passes it, and a local
  folder keeps `source_ref` `local`;
- report.md names the change, and the user docs say an update of a local git
  folder records the commit the folder was on;
- an update that finds no change records the folder's commit too, when git
  shows that the skill's files are the same at both commits; else the pin
  stays, and the drift halt's hint, the no-change report and the docs name
  the way past the halt that still works then, `--allow-workspace-drift`
  (#1344 review K1); only a skill built from a local folder binds the
  folder's commit (review L1).

The run tests execute the documented calls (split first, then filled) against
the real helpers, on a scratch project repository.
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import shlex
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
REFS = REPO_ROOT / "skills" / "skf-update-skill" / "references"
LOAD_BASELINE = REFS / "load-baseline.md"
WRITE = REFS / "write.md"
WRITE_META = REFS / "write-metadata.md"
REPORT = REFS / "report.md"
DETECT = REFS / "detect-changes.md"
GAP_DRIVEN = REFS / "gap-driven.md"
GAP_SPOT_CHECK = REFS / "gap-spot-check.md"
TS_INIT = REPO_ROOT / "skills" / "skf-test-skill" / "references" / "init.md"
TS_REPORT = REPO_ROOT / "skills" / "skf-test-skill" / "references" / "report.md"
CONTRACTS = REPO_ROOT / "skills" / "bmod-skf" / "scripts" / "shared" / "references" / "pipeline-contracts.md"
SCRIPTS = REPO_ROOT / "skills" / "bmod-skf" / "scripts"
DRIFT = SCRIPTS / "skf-check-workspace-drift.py"
BUILD_MANIFEST = SCRIPTS / "skf-build-change-manifest.py"
SOURCE_TREE = SCRIPTS / "skf-source-tree.py"
CLASSIFY = SCRIPTS / "skf-classify-changed-files.py"
DOCS = REPO_ROOT / "docs"
DRIFT_PATH = "{project-root}/_bmad/skf/scripts/skf-check-workspace-drift.py"
DRIFT_CALL = ('uv run {checkWorkspaceDriftHelper} "{source_root}" --metadata "{skill_package}/metadata.json" '
              "--allow-drift --workflow update-skill")
GIT_LOCATION_VARS = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_PREFIX", "GIT_COMMON_DIR",
                     "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_NAMESPACE")


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _slice(text: str, start: str, end: str) -> str:
    assert text.count(start) == 1, f"start marker not found exactly once: {start!r}"
    i = text.index(start)
    j = text.find(end, i + len(start))
    assert j != -1, f"end marker {end!r} not found after {start!r}"
    return text[i:j]


def _frontmatter(text: str) -> str:
    assert text.startswith("---\n"), "no frontmatter"
    return text[4:text.index("\n---\n", 4) + 1]


def _fence(text: str, start: str) -> str:
    i = text.index(start)
    open_ = text.rindex("```", 0, i)
    body = text.index("\n", open_) + 1
    return text[body:text.index("```", body)]


def _argv(call: str, helper: str, values: dict, keep: tuple = ()) -> list[str]:
    """A documented call's arguments, split as a shell splits them, then filled in. A `[--flag ...]` group is
    kept, without its brackets, when `keep` names its flag; a `> file` redirect is left out."""
    rest = call.split("uv run {" + helper + "}", 1)[1].split("\n    > ", 1)[0].rstrip(" \\").replace("\\\n", " ")
    rest = re.sub(r"\[(--[^\]]*)\]", lambda m: m.group(1) if m.group(1).split()[0] in keep else "", rest)
    argv = []
    for arg in shlex.split(rest):
        for key, value in values.items():
            arg = arg.replace("{" + key + "}", value)
        assert "{" not in arg, arg
        argv.append(arg)
    return argv


def _drift_argv(package: Path, folder: Path, commit: str | None, ref: str = "local") -> list[str]:
    """§6b's call for a skill whose metadata.json, written to `package`, records `commit` and `ref`."""
    package.mkdir(exist_ok=True)
    (package / "metadata.json").write_bytes(json.dumps({"source_commit": commit, "source_ref": ref}).encode("utf-8"))
    return _argv(DRIFT_CALL, "checkWorkspaceDriftHelper", {"source_root": str(folder), "skill_package": str(package)})


def _run(script: Path, argv: list[str]) -> tuple[int, dict]:
    proc = subprocess.run([sys.executable, str(script), *argv], capture_output=True, encoding="utf-8")
    assert proc.stdout.strip(), proc.stderr
    return proc.returncode, json.loads(proc.stdout)


def _git(cwd: Path, *args: str) -> str:
    env = {k: v for k, v in os.environ.items() if k not in GIT_LOCATION_VARS}
    return subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, check=True,
                          env=env).stdout.strip()


def _commit(repo: Path, rel: str, content: str) -> str:
    (repo / rel).parent.mkdir(parents=True, exist_ok=True)
    (repo / rel).write_text(content, encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", f"change {rel}")
    return _git(repo, "rev-parse", "HEAD")


def _project(tmp_path: Path) -> tuple[Path, str]:
    """The acceptance run's shape: a skill built from libs/tinylib inside the project's own repository."""
    repo = tmp_path / "proj"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.email", "test@example.com")
    _git(repo, "config", "user.name", "Test")
    (repo / "libs" / "other").mkdir(parents=True)
    (repo / "libs" / "other" / "notes.txt").write_text("one\n", encoding="utf-8")
    return repo, _commit(repo, "libs/tinylib/text.py", "def title_case(s):\n    return s.title()\n")


def _skipped_bullet() -> str:
    six_b = _slice(_read(LOAD_BASELINE), "### 6b. Prepare the Source Tree", "### 6c.")
    return _slice(six_b, "- **`skipped`** (exit 0):", "\n")


def _record_bullet() -> str:
    two = _slice(_read(WRITE), "### 2. Prepare the Write Inputs", "### 3.")
    return _slice(two, "- **Record the source commit**", "\n")


# --------------------------------------------------------------------------
# load-baseline.md: read the local folder's commit
# --------------------------------------------------------------------------


def test_load_baseline_declares_the_drift_helper_and_never_halts_on_it():
    front = _frontmatter(_read(LOAD_BASELINE))
    assert yaml.safe_load(front)["checkWorkspaceDriftHelper"] == DRIFT_PATH
    lines = front.splitlines()
    index = next(i for i, line in enumerate(lines) if line.startswith("checkWorkspaceDriftHelper:"))
    comment = "\n".join(line for line in lines[index - 2:index] if line.startswith("#"))
    assert "If it is missing, the update keeps the recorded commit." in comment and "HALT" not in comment


def test_a_skipped_source_binds_the_commit_the_folder_is_on():
    bullet = _skipped_bullet()
    assert f"run `{DRIFT_CALL}`" in bullet
    # the HALT for --target-ref comes first: only a run that goes on reads the commit
    assert bullet.index("HALT as below") < bullet.index("Otherwise, when `{source_tree_skip_reason}` is `not-remote`")
    assert ("When it reports `ok` or `overridden`, bind `{local_head_commit}` ← its `head_sha` and "
            "`{local_drift_status}` ← its `status`.") in bullet
    assert "Leave both unset for any other source and any other result" in bullet
    assert "and add no warning" in bullet
    # the call never halts the update: --allow-drift turns a mismatch into `overridden`
    assert "--allow-drift" in DRIFT_CALL


def test_the_documented_drift_call_gives_the_commit_the_folder_is_on(tmp_path):
    repo, pin = _project(tmp_path)
    folder = repo / "libs" / "tinylib"
    package = tmp_path / "pkg"
    argv = _drift_argv(package, folder, pin)

    # nothing moved: HEAD is the pin
    code, out = _run(DRIFT, argv)
    assert (code, out["status"], out["head_sha"]) == (0, "ok", pin)

    # a commit under the folder: overridden, never a halt, with the new HEAD
    head = _commit(repo, "libs/tinylib/text.py", "\n\ndef title_case(s):\n    return s.title()\n")
    code, out = _run(DRIFT, argv)
    assert (code, out["status"], out["head_sha"]) == (0, "overridden", head)

    # a commit elsewhere in the project: the folder's files are the pin's, and HEAD is still the commit read
    elsewhere = _commit(repo, "libs/other/notes.txt", "two\n")
    code, out = _run(DRIFT, _drift_argv(package, folder, head))
    assert (code, out["status"], out["match_kind"], out["head_sha"]) == (0, "ok", "tree-unchanged", elsewhere)


def _open_call() -> str:
    six_b = _slice(_read(LOAD_BASELINE), "### 6b. Prepare the Source Tree", "### 6c.")
    return _fence(six_b, "uv run {sourceTreeHelper} open")


def test_only_a_local_source_binds_the_folder_commit():
    """skf-source-tree.py `open` also skips a remote skill whose source_root is not SKF's clone (`not-workspace-clone`,
    pinned in tests/bmod-skf/test_skf_source_tree.py), and the drift call would read that folder's HEAD: such a skill
    keeps its recorded commit next to its remote source_ref (#1344 review L1). The gate is the helper's own
    `skip_reason`, so a local skill that records no `source_ref` is a local skill too (#1344 round 1 review RR2)."""
    bullet = _skipped_bullet()
    gate = ("Otherwise, when `{source_tree_skip_reason}` is `not-remote` (a skill built from a local folder, including "
            "one made before SKF recorded `source_ref`; a remote skill read from a folder that is not SKF's clone "
            "gives `not-workspace-clone` and keeps its recorded commit), read the commit the local folder is on")
    assert gate in bullet
    assert bullet.index(gate) < bullet.index(f"run `{DRIFT_CALL}`")
    assert "`{source_ref}` is `local`" not in bullet
    six_b = _slice(_read(LOAD_BASELINE), "### 6b. Prepare the Source Tree", "### 6c.")
    assert "Bind `{source_tree_status}` ← `status`, `{source_tree_skip_reason}` ← `skip_reason`, " in six_b


@pytest.mark.parametrize("source_ref", ["local", ""])
@pytest.mark.parametrize("source_repo", ["libs/tinylib", "{folder}"])
def test_a_local_folder_with_or_without_a_source_ref_is_not_remote(tmp_path, source_ref, source_repo):
    """#1344 round 1 review RR2: a skill made from a local folder before SKF recorded `source_ref` (v0.9.0) has
    none. §6b's `open` call, run from the project root as documented, still reports `not-remote` for its folder,
    relative or absolute, so the gate binds the folder's commit for it as for one that records `local`."""
    repo, pin = _project(tmp_path)
    folder = repo / "libs" / "tinylib"
    package = tmp_path / "pkg"
    package.mkdir()
    recorded = {"source_commit": pin, **({"source_ref": source_ref} if source_ref else {})}
    (package / "metadata.json").write_bytes(json.dumps(recorded).encode("utf-8"))
    values = {"source_repo": source_repo.replace("{folder}", str(folder)), "source_root": str(folder),
              "skill_package": str(package), "tree_timeout": "30"}
    argv = _argv(_open_call(), "sourceTreeHelper", values)
    proc = subprocess.run([sys.executable, str(SOURCE_TREE), *argv], capture_output=True, encoding="utf-8",
                          cwd=repo, timeout=60)
    out = json.loads(proc.stdout)
    assert (proc.returncode, out["status"], out["skip_reason"]) == (0, "skipped", "not-remote"), out


def test_a_remote_skill_outside_the_clone_keeps_its_commit(tmp_path):
    """The other `skipped` case: a remote source_repo read from a folder that is not SKF's clone. `open` reports
    `not-workspace-clone`, which the gate does not take, so the skill keeps its recorded commit."""
    repo, pin = _project(tmp_path)
    folder = repo / "libs" / "tinylib"
    package = tmp_path / "pkg"
    package.mkdir()
    (package / "metadata.json").write_bytes(json.dumps(
        {"source_repo": "https://github.com/acme/tinylib", "source_commit": pin, "source_ref": "main"}).encode("utf-8"))
    values = {"source_root": str(folder), "skill_package": str(package), "tree_timeout": "30"}
    argv = _argv(_open_call(), "sourceTreeHelper", values)
    proc = subprocess.run([sys.executable, str(SOURCE_TREE), *argv], capture_output=True, encoding="utf-8",
                          cwd=repo, timeout=60)
    out = json.loads(proc.stdout)
    assert (proc.returncode, out["status"], out["skip_reason"]) == (0, "skipped", "not-workspace-clone"), out
    assert "`{source_tree_skip_reason}` is `not-remote`" in _skipped_bullet()


def test_no_recorded_commit_or_no_git_binds_nothing(tmp_path):
    repo, _ = _project(tmp_path)
    folder = repo / "libs" / "tinylib"
    for where, commit in ((folder, "local"), (folder, ""), (folder, None), (tmp_path, "a" * 40)):
        code, out = _run(DRIFT, _drift_argv(tmp_path / "pkg", where, commit))
        assert (code, out["status"], out["head_sha"]) == (0, "skipped", None), (where, commit)


def test_the_baseline_shows_the_move_and_the_run_context_keeps_it():
    baseline = _read(LOAD_BASELINE)
    seven = _slice(baseline, "### 7. Present Baseline Summary", "### 8.")
    local = ("- a local folder, `{local_head_commit}` bound and not starting with `{source_commit}`: "
             "`{source_commit} → {local_head_commit} (local folder read as it stands)`;")
    assert local in seven
    assert seven.index(local) < seven.index("- any other source: `{source_commit} (read as it stands)`.")
    eight = baseline[baseline.index("### 8. Confirmation Gate"):]
    payload = _fence(eight, "cat > \"{run_dir}/run-context.json\" <<'SKF_JSON'").splitlines()[1]
    assert '"local_head_commit": "{local_head_commit}", "local_drift_status": "{local_drift_status}"' in payload
    doc = json.loads(re.sub(r"\{[a-z_]+\}", "null", re.sub(r'"\{[a-z_]+\}"', '"x"', payload)))
    assert "local_head_commit" in doc and "local_drift_status" in doc


# --------------------------------------------------------------------------
# write.md and write-metadata.md: record it
# --------------------------------------------------------------------------


def test_write_binds_one_commit_to_record():
    bullet = _record_bullet()
    assert bullet.startswith("- **Record the source commit** (`{record_commit}`, the commit every step of this "
                             "run read; for a local folder with uncommitted edits, the steps read those edits and "
                             "the folder's HEAD is recorded): bind it ← `{target_commit}` when "
                             "`{source_tree_status}` is `ready` or `offline`; else ← `{local_head_commit}` when "
                             "load-baseline.md §6b bound it (a local git folder outside gap-driven mode: the commit "
                             "the folder was on); else leave it unset (gap-driven mode, docs-only, a folder outside "
                             "git).")
    for token in ('When `{record_commit}` is set, pass `--source-commit "{record_commit}"` to §3\'s `apply` and §3b\'s '
                  "`metadata` call",
                  # #1353 review R1353-FU-b: a skill made before SKF recorded source_ref records none
                  "A local folder's `source_ref` stays as recorded (`local`, or none): pass it no `--source-ref`.",
                  "With `{record_commit}` unset pass neither: `metadata` keeps both as metadata.json records them, and "
                  "`apply` writes the same two to the map."):
        assert token in bullet, token
    assert '--source-commit "{target_commit}"' not in bullet
    three = _slice(_read(WRITE), "### 3. Write Updated provenance-map.json", "### 3b.")
    assert '[--source-commit "{record_commit}"]' in _fence(three, "uv run {buildChangeManifestHelper} apply")


def test_the_metadata_call_records_the_folder_commit_and_keeps_source_ref_local(tmp_path):
    call = _fence(_read(WRITE_META), "uv run {buildChangeManifestHelper} metadata")
    assert "[--source-commit \"{record_commit}\"] [--source-ref='{target_ref}']" in call
    assert "{target_commit}" not in call
    package, run_dir = tmp_path / "pkg", tmp_path / "run"
    package.mkdir()
    run_dir.mkdir()
    old, new = "fda19c3d" + "0" * 32, "63997e14" + "1" * 32
    (package / "metadata.json").write_bytes(json.dumps({
        "name": "tinylib", "version": "0.1.0", "source_root": "libs/tinylib", "source_ref": "local",
        "source_commit": old}).encode("utf-8"))
    (run_dir / "metadata-lists.json").write_bytes(b'{"exports": [], "scripts": [], "assets": []}')
    (run_dir / "stats.json").write_bytes(json.dumps({"stats": {"scripts_count": 0, "assets_count": 0},
                                                     "confidence_distribution": {}}).encode("utf-8"))
    (package / "SKILL.md").write_bytes(b"---\nname: tinylib\ndescription: Tinylib.\n---\n")
    values = {"skill_package": str(package), "run_dir": str(run_dir), "new_version": "0.1.1",
              "generation_date": "2026-12-14T10:00:00Z", "project-root": str(tmp_path), "record_commit": new}
    # a local folder: --source-commit only, as write.md §2 says
    code, out = _run(BUILD_MANIFEST, _argv(call, "buildChangeManifestHelper", values, keep=("--source-commit",)))
    assert code == 0, out
    written = json.loads((package / "metadata.json").read_bytes())
    assert (written["source_commit"], written["source_ref"], written["source_root"]) == (new, "local",
                                                                                        "libs/tinylib")


# --------------------------------------------------------------------------
# report.md and the user docs
# --------------------------------------------------------------------------


LOCAL_NO_CHANGE = (
    "When `source_commit` in `{run_dir}/source-paths.json` is not null, add instead: \"No file this skill is made from "
    "changed between `{from}` and `{to}`, so the skill now records `{to}`, and no new version was written.\" When one of "
    "its `warnings` starts with `source-commit-kept:`, add instead that warning's text and \"If test-skill stops with "
    "`workspace-drift`, re-run it with `--allow-workspace-drift` (a pass is then `pass-with-drift`); its message names "
    "the other ways.\", and leave out the recommendation \"No action required. Run audit-skill periodically to monitor "
    "for drift.\" When `{local_drift_status}` is `ok` (the folder's committed files are the pinned commit's, so "
    "test-skill does not stop), keep that recommendation, and when `{local_head_commit}` does not start with "
    "`{source_commit}` (the `Source commit:` line shows an arrow to it), add before it, with no advice about a halt: "
    "\"The skill stays pinned at `{source_commit}`: the folder's files are the same at `{local_head_commit}`.\"")


# pipeline-contracts.md and the forger send a `pass-with-drift` test to Update Skill, whose run then records the
# workspace's HEAD: the report that is still unconsumed speaks of the old pin.
AFTER_A_DRIFT_TEST = (
    "An unconsumed test report's recommendation and the gap-driven one stay as they are, except `pass-with-drift` when "
    "`source_commit` is not null: \"**Recommendation:** Run test-skill without `--allow-workspace-drift`, then commit or "
    "publish the rewritten {each file it names}.\"")


def _after_a_drift_pass(status: str | None) -> str:
    """What report.md §1 says of an unconsumed `pass-with-drift` when it writes nothing, for a `{local_drift_status}`."""
    said, rule = _slice(_read(REPORT), "- `pass-with-drift`: \"**Recommendation:** ", "\n").split("** ", 1)[1].split('"', 1)
    until = "Once the workspace holds the pinned commit, "
    assert rule == ' If `{local_drift_status}` is `ok`, it does, so leave out the "Once" clause.'
    assert said.count(until) == 1
    return said.replace(f"{until}re-run", "Re-run") if status == "ok" else said


def test_the_report_names_the_local_commit():
    report = _read(REPORT)
    planned = _slice(report, "**Planned writes (skipped):**", "**Recommendation:**")
    # the remote clause names a remote source, so a local dry run lists no write to an unbound commit
    assert "`source_commit` → `{target_commit}` for a remote source (and `source_ref`" in planned
    assert ("for a local git folder, `source_commit` → `{local_head_commit}`, the commit the folder is on, when "
            "load-baseline.md §6b bound it") in planned
    one = _slice(report, "### 1. Handle No-Change Shortcut", "### 1a.")
    assert LOCAL_NO_CHANGE in one
    assert one.index("- `pass-with-drift`: ") < one.index(LOCAL_NO_CHANGE) < one.index(AFTER_A_DRIFT_TEST)
    # #1344 round 1 review RR1: the sentence keys on what the helper did, never on a bound HEAD alone
    assert "When `{local_head_commit}` is bound and does not start with `{source_commit}`" not in one
    assert "When `{local_drift_status}` is `overridden`" not in one


def _no_change_run(tmp_path: Path, repo: Path, pin: str, made: float) -> tuple[Path, dict]:
    """The calls of an update that finds no change, as detect-changes.md and report.md write them. Returns the skill's
    package and what the report's call printed."""
    folder = repo / "libs" / "tinylib"
    package, run_dir = repo / "skills" / "tinylib" / "0.1.0" / "tinylib", tmp_path / "run"
    pmap = repo / "forge-data" / "tinylib" / "0.1.0" / "provenance-map.json"
    for path in (package, run_dir, pmap.parent):
        path.mkdir(parents=True, exist_ok=True)
    (package / "SKILL.md").write_bytes(b"---\nname: tinylib\n---\n")
    (package / "metadata.json").write_bytes(json.dumps({
        "name": "tinylib", "version": "0.1.0", "source_repo": "libs/tinylib", "source_root": "libs/tinylib",
        "source_ref": "local", "source_commit": pin}).encode("utf-8"))
    pmap.write_bytes(json.dumps({
        "skill_name": "tinylib", "source_commit": pin,
        "generated_at": datetime.fromtimestamp(made, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "entries": [{"export_name": "title_case", "source_file": "text.py", "source_line": 1,
                     "export_type": "function"}]}).encode("utf-8"))
    values = {"source_root": str(folder), "provenance_map_path": str(pmap), "language": "python",
              "source_tree_status": "skipped", "source_diff_status": "", "source_changed_files": "",
              "skill_package": str(package), "forge_data_folder": str(repo / "forge-data"), "run_dir": str(run_dir)}
    detect = _read(DETECT)

    def run(script: Path, call: str, helper: str, keep: tuple[str, ...]) -> dict:
        proc = subprocess.run([sys.executable, str(script), *_argv(call, helper, values, keep=keep)], cwd=repo,
                              capture_output=True, encoding="utf-8", timeout=60)
        assert proc.returncode == 0, proc.stderr
        return json.loads(proc.stdout)

    out = run(CLASSIFY, _fence(_slice(detect, "**Category A: file-level changes.**", "**Category B"),
                               "uv run {classifyChangedFilesHelper} classify"), "classifyChangedFilesHelper",
              ("--provenance-map", "--language"))
    assert out["mode"] == "local" and out["category_a"] == {"modified": [], "added": [], "deleted": []}, out
    (run_dir / "category-a.json").write_bytes(json.dumps(out).encode("utf-8"))
    (run_dir / "categories.json").write_bytes(b"{}")
    out = run(BUILD_MANIFEST, _fence(_slice(detect, "### 3. Build Change Manifest", "### 4."),
                                     "uv run {buildChangeManifestHelper} build"), "buildChangeManifestHelper",
              ("--category-a",))
    assert out["no_changes"] is True, out
    (run_dir / "change-manifest.json").write_bytes(json.dumps(out).encode("utf-8"))
    # so report.md §1 runs, with its one call
    one = _slice(_read(REPORT), "### 1. Handle No-Change Shortcut", "### 1a.")
    call = _fence(one, "uv run {buildChangeManifestHelper} shorten-paths").split("&&")[0]
    return package, run(BUILD_MANIFEST, call, "buildChangeManifestHelper", ("--provenance-map",))


def test_an_update_that_finds_no_change_gets_test_skill_past_the_halt(tmp_path):
    """#1344 review K1: a commit under the folder that changes no file the skill tracks (a README). Test Skill stops,
    the update finds no change and records the folder's commit, and Test Skill goes on. The halt says so."""
    repo, pin = _project(tmp_path)
    folder = repo / "libs" / "tinylib"
    # the skill was made an hour ago, from text.py; the README is committed now
    made = time.time() - 3600
    os.utime(folder / "text.py", (made - 60, made - 60))
    head = _commit(repo, "libs/tinylib/README.md", "tinylib, documented\n")

    test_skill = [str(folder), "--pinned-commit", pin, "--source-ref", "local", "--workflow", "test-skill"]
    code, out = _run(DRIFT, test_skill)
    assert (code, out["status"]) == (2, "mismatch")
    flat = " ".join(out["halt_message"].split())
    assert ("Or run update-skill, then re-run test-skill. The update records the folder's current commit, also when it "
            "finds no change; when this pin has to stay, its report says why, and then only `--allow-workspace-drift` "
            "below or checking out the pin gets past this halt.") in flat
    # #1344 round 1 review RC2: the checkout moves the whole project repository, skill and all; #1351 review F3:
    # test-skill cannot find that skill then; #1353 review R1353-SWITCH-DETACHED: the folder's own `checkout -`
    # returns its repository to a branch or a detached commit alike
    assert ("That checkout moves the whole repository the folder is in: a skill committed to it after the pin leaves "
            "the disk, and test-skill cannot find it, until you return the repository to where it was: "
            f'git -C "{folder}" checkout - Or run update-skill') in flat

    package, out = _no_change_run(tmp_path, repo, pin, made)
    assert out["source_commit"] == {"from": pin, "to": head} and out["warnings"] == []
    assert out["files_written"] == ["provenance-map.json", "metadata.json"]
    code, out = _run(DRIFT, [str(folder), "--metadata", str(package / "metadata.json"), "--workflow", "test-skill"])
    assert (code, out["status"], out["match_kind"]) == (0, "ok", "full")


def test_after_a_drift_test_the_update_records_what_that_test_read(tmp_path):
    """Test Skill under `--allow-workspace-drift`, then the update its report names, then Test Skill again."""
    repo, pin = _project(tmp_path)
    folder = repo / "libs" / "tinylib"
    made = time.time() - 3600
    os.utime(folder / "text.py", (made - 60, made - 60))
    head = _commit(repo, "libs/tinylib/README.md", "tinylib, documented\n")
    version = repo / "forge-data" / "tinylib" / "0.1.0"
    version.mkdir(parents=True)
    (version / "test-report-tinylib-20300101T000000Z-1-abcd.md").write_bytes(
        b"---\ntestResult: pass-with-drift\nscore: 95\n---\n# Test Report\n")

    def unconsumed() -> tuple:
        code, out = _run(SCRIPTS / "skf-find-test-report.py", [
            "find", "--forge-data-folder", str(repo / "forge-data"), "--skill-name", "tinylib", "--version=0.1.0",
            "--newer-than=2026-01-01T00:00:00Z", "--provenance-map", str(version / "provenance-map.json")])
        return code, out["status"], out["testResult"], out["newer"], out["applied"]

    package, out = _no_change_run(tmp_path, repo, pin, made)
    assert out["source_commit"] == {"from": pin, "to": head}
    # the report still counts as unconsumed, though the folder is now at the commit the skill records
    assert unconsumed() == (0, "found", "pass-with-drift", True, False)
    code, out = _run(DRIFT, [str(folder), "--metadata", str(package / "metadata.json"), "--workflow", "test-skill"])
    assert (code, out["status"]) == (0, "ok")

    # a second update before that test writes nothing, and §6b's call now gives `ok`
    _, out = _no_change_run(tmp_path, repo, json.loads((package / "metadata.json").read_bytes())["source_commit"], made)
    assert (out["files_written"], out["source_commit"], out["warnings"]) == ([], None, [])
    assert unconsumed() == (0, "found", "pass-with-drift", True, False)
    status = _run(DRIFT, _argv(DRIFT_CALL, "checkWorkspaceDriftHelper", {
        "source_root": str(folder), "skill_package": str(package)}))[1]["status"]
    start = ("The source has not changed, but test report `{its file name}` passed only under "
             "`--allow-workspace-drift`: test-skill read a workspace HEAD other than the commit this skill recorded "
             "then. ")
    retest = "re-run test-skill without `--allow-workspace-drift` before exporting."
    assert (status, _after_a_drift_pass(status)) == ("ok", f"{start}R{retest[1:]}")
    # with the pin still to come, and for a remote skill, the workspace has to get there first
    for other in ("overridden", None):
        assert _after_a_drift_pass(other) == f"{start}Once the workspace holds the pinned commit, {retest}"


def test_the_steps_that_name_a_normal_update_say_what_it_records():
    spot = " ".join(_read(GAP_SPOT_CHECK).split())
    assert ("which records the commit it reads as the new pin when it writes the skill, and for a local folder also "
            "when nothing changed, unless its report says why the pin stays, then re-run test-skill.") in spot
    assert ("a normal update reads a fresh tree and records its commit when it writes, and for a local folder also "
            "when nothing changed, unless its report says why the pin stays;") in _read(LOAD_BASELINE)
    # Category A leaves a file with no code out of its lists
    assert "lists every changed in-scope file" not in _read(DETECT)


def test_an_update_that_keeps_the_pin_names_the_way_past_the_halt(tmp_path):
    """The pinned commit is gone, as after a squash merge: git cannot show that the skill's files are the same. The
    report names the reason and `--allow-workspace-drift`, which gets past the halt."""
    repo, _ = _project(tmp_path)
    folder = repo / "libs" / "tinylib"
    made = time.time() - 3600
    os.utime(folder / "text.py", (made - 60, made - 60))
    _commit(repo, "libs/other/notes.txt", "two\n")
    head, pin = _git(repo, "rev-parse", "HEAD"), "1" * 40
    package, out = _no_change_run(tmp_path, repo, pin, made)
    assert (out["source_commit"], out["files_written"]) == (None, [])
    assert out["warnings"] == [f"source-commit-kept: the skill stays pinned at 11111111: git cannot compare it with "
                               f"{head[:8]} in the source folder"]
    kept = _slice(_slice(_read(REPORT), "### 1. Handle No-Change Shortcut", "### 1a."),
                  "When one of its `warnings` starts with `source-commit-kept:`", "When `{local_drift_status}`")
    assert "re-run it with `--allow-workspace-drift`" in kept
    assert "leave out the recommendation \"No action required." in kept

    # that way out works: test-skill passes --allow-drift for --allow-workspace-drift, and the check then goes on
    assert "passing `--allow-drift` only when the user passed `--allow-workspace-drift`" in _read(TS_INIT)
    test_skill = [str(folder), "--metadata", str(package / "metadata.json"), "--workflow", "test-skill"]
    code, out = _run(DRIFT, test_skill)
    assert (code, out["status"]) == (2, "mismatch")
    code, out = _run(DRIFT, [*test_skill, "--allow-drift"])
    assert (code, out["status"], out["head_sha"]) == (0, "overridden", head)


def test_an_older_local_skill_is_told_how_to_record_its_commit(tmp_path):
    """#1351 review RC2-unset-ref / F1 (repro verify-prose/run.sh): a skill made from a folder of the project before
    SKF recorded `source_ref` records none, and Test Skill's init.md call reads that from metadata.json. Update Skill treats
    it as local and records the folder's commit, so the halt says so, with the whole-repository sentence, as for
    `local`."""
    repo, pin = _project(tmp_path)
    folder = repo / "libs" / "tinylib"
    _commit(repo, "skills/tinylib/0.1.0/tinylib/SKILL.md", "---\nname: tinylib\n---\n")
    _commit(repo, "libs/tinylib/b.py", "x = 1\n")
    (tmp_path / "metadata.json").write_bytes(json.dumps({"source_commit": pin}).encode("utf-8"))
    call = _fence(_read(TS_INIT), 'uv run {checkWorkspaceDriftHelper} "{tree}"')
    code, out = _run(DRIFT, _argv(call, "checkWorkspaceDriftHelper",
                                  {"tree": str(folder), "resolved_skill_package": str(tmp_path)}))
    assert (code, out["status"]) == (2, "mismatch")
    message = out["halt_message"]
    assert "pinned ref (metadata.source_ref): unset\n" in message
    flat = " ".join(message.split())
    assert "That checkout moves the whole repository the folder is in" in flat
    assert "The update records the folder's current commit" in flat


def test_committing_the_skill_keeps_no_action_required(tmp_path):
    """#1344 round 1 review RR1 (repros recheck-r1/repoA and adv-r1r2/proj): create the skill from a folder of the
    project, commit the skill, run Update Skill. §6b's call reads a new HEAD, but the folder's committed files are
    the pin's (`ok`, `tree-unchanged`), so Test Skill does not stop: the no-change report gives no advice about a
    halt that never comes and keeps "No action required", and nothing is recorded. #1351 review RR1-arrow: the `Source commit:` line shows `<pin> → <head>`, so the report says the pin stayed."""
    repo, pin = _project(tmp_path)
    folder = repo / "libs" / "tinylib"
    head = _commit(repo, "skills/tinylib/0.1.0/tinylib/SKILL.md", "---\nname: tinylib\n---\n")
    code, out = _run(DRIFT, _drift_argv(tmp_path / "pkg", folder, pin))
    assert (code, out["status"], out["match_kind"], out["head_sha"]) == (0, "ok", "tree-unchanged", head)
    # §6b binds both from that result, and the report's sentence fires on the status
    bullet = _skipped_bullet()
    assert ("When it reports `ok` or `overridden`, bind `{local_head_commit}` ← its `head_sha` and "
            "`{local_drift_status}` ← its `status`.") in bullet
    one = _slice(_read(REPORT), "### 1. Handle No-Change Shortcut", "### 1a.")
    ok = _slice(one, "When `{local_drift_status}` is `ok`", " When `{target_ref_override}`")
    assert "keep that recommendation" in ok and "workspace-drift" not in ok and "check out" not in ok
    assert ("when `{local_head_commit}` does not start with `{source_commit}` (the `Source commit:` line shows an "
            "arrow to it), add before it, with no advice about a halt: \"The skill stays pinned at `{source_commit}`: "
            "the folder's files are the same at `{local_head_commit}`.\"") in ok
    # the same condition as the arrow of load-baseline.md §7's `Source commit:` line
    assert ("a local folder, `{local_head_commit}` bound and not starting with `{source_commit}`: "
            "`{source_commit} → {local_head_commit} (local folder read as it stands)`") in _read(LOAD_BASELINE)
    assert not head.startswith(pin)
    # and Test Skill, run as its init.md runs the check, does not stop
    code, out = _run(DRIFT, [str(folder), "--pinned-commit", pin, "--source-ref", "local", "--workflow", "test-skill"])
    assert (code, out["status"]) == (0, "ok")


def test_gap_driven_says_what_an_ok_check_means_for_a_folder():
    """After the folder tree compare, `ok` can mean the folder's committed files are the pinned commit's while HEAD
    is another commit (#1344 review)."""
    gap = _read(GAP_DRIVEN)
    assert ("checks that `{source_root}` holds the pinned commit (for a folder below its repository's top level, "
            "that its committed files are the pinned commit's)") in gap
    assert "the tree gap-driven.md §3 confirmed holds the pinned commit's files" in _read(GAP_SPOT_CHECK)


def test_the_repair_route_for_workspace_drift_names_the_update():
    row = next(line for line in _read(CONTRACTS).splitlines() if line.startswith("| TS | `pass-with-drift`"))
    # #1351 review F2: the checkout of a folder of the project moves the whole repository, as the halt says;
    # #1353 review R1353-ROUTE-READ: the caveat sits with the checkout, so the forge route's ", then TS ..." follows
    # the update's clause, as it did before the caveat
    action = ("put the source back at the commit the skill pins, fetched first if git does not have it (for a skill "
              "built from a folder of your project, that checkout moves the whole repository and takes a skill committed after the pin off the disk) or, "
              "for such a folder, run US <skill>, which records the folder's commit (its report says why when the "
              "pin has to stay); for a stack skill, which US refuses, run SS with the inputs the stack was built with")
    assert f"| {action.replace('US <skill>', '`US <skill>`').replace('run SS', 'run `SS`')} |" in row
    spec = importlib.util.spec_from_file_location("pipeline_journal",
                                                  REPO_ROOT / "skills" / "skf-forger" / "scripts" / "pipeline-journal.py")
    journal = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(journal)
    assert journal.USER_ACTIONS["retest-at-pinned-commit"] == action


def test_a_pass_with_drift_report_says_the_checkout_moves_a_project_repository():
    """#1353 review R1353-FU-a: Test Skill's own pass-with-drift advice re-syncs the source to the pinned commit,
    which for a folder of the user's project moves the whole repository, as the halt and the repair route say."""
    branch = _slice(_read(TS_REPORT), "{IF PASS_WITH_DRIFT:}", "{IF FAIL")
    assert ("Re-sync the source tree to the pinned commit (or re-extract against current HEAD) and re-run test-skill "
            "without the drift override before exporting. For a skill built from a folder of your project, prefer "
            "re-extracting: checking out the pinned commit moves the whole repository the folder is in.") in branch


def test_the_docs_say_a_local_update_records_its_commit():
    workflows = _read(DOCS / "workflows.md")
    assert ("When that folder is in a git repository, the update records the commit the folder was on as the skill's "
            "`source_commit`, so the next Test Skill run compares against that commit. In a local folder, in git or "
            "not, a changed file that holds no code, such as a README, a licence or a lock file, does not count as a "
            "change by itself, unless the skill cites it or was made from a file of that kind.") in workflows
    assert ("For a skill built from a local folder, it still records the folder's commit in the version you have, so "
            "Test Skill can run there, and its report says why when the recorded commit has to stay.") in workflows
    verifying = _read(DOCS / "verifying-a-skill.md")
    assert ("For a skill built from a local folder in a git repository, it reads the folder as it stands and "
            "records the commit the folder was on (`git rev-parse HEAD`) as the new `source_commit`. When it finds no "
            "change, it does so only if git shows that every file the skill is made from is the same at both commits; "
            "otherwise its report says why the old one stays.") in verifying
    assert ("For a source folder below its repository's top level, such as a folder of your own project, a commit "
            "that changes no file under that folder is not drift") in verifying


def test_troubleshooting_names_a_checkout_that_works():
    """The halt's checkout line names the pinned commit, whatever source_ref the skill records."""
    trouble = _slice(_read(DOCS / "troubleshooting.md"), "### Test Skill stops with `workspace-drift`", "\n### ")
    for token in ("names that commit, not the skill's `source_ref`: checking out a branch leaves the folder on the branch's newer "
                  "commit, and Skill Forge's clone may not hold the tag",
                  "records `source_ref` `local`, which names no ref",
                  # #1351 review RC2-unset-ref / F1: the hint reaches an older skill from a folder of the project too
                  "for it, and for a skill made from a folder of your project before SKF recorded `source_ref`, the "
                  "message also offers to run Update Skill",
                  "A commit elsewhere in your project does not stop a skill built from one of its folders"):
        assert token in trouble, token
    # both texts said that the message names a branch, which reaches no commit
    after = _slice(_read(DOCS / "troubleshooting.md"), "right after an update, the update's report says why", "\n")
    assert after.endswith("Test Skill's own message does not remind you of that.")
    note = _slice(_read(REPORT),
                  "Name these commands even though test-skill's own message names some:", "\n")
    assert note.endswith(": that message does not say that another skill may need the clone where it is.")
    # an update that finds no change can have to keep the pin (#1344 review K1), and the check reads commits
    for token in ("offers to run Update Skill, which records the commit the folder is on. An update that finds no "
                  "change records it too, in the version you have, when git shows that every file the skill is made "
                  "from is the same at both commits. Otherwise its report says why the pin stays, for example because "
                  "git no longer has the pinned commit or a source file has uncommitted edits, and then only "
                  "`--allow-workspace-drift` or the checkout gets past the stop. For such a folder the "
                  "checkout moves the whole repository the folder is in, so a skill committed to that repository "
                  "after the pin leaves the disk, and Test Skill cannot find it, until `git -C <source> checkout -` "
                  "returns the repository to where it was: the message says so.",
                  "only a commit that changes a file under that folder does. So for a skill of a whole repository "
                  "that is committed in that same repository, test first and commit after: that commit moves HEAD "
                  "again. Uncommitted edits are not checked: the "
                  "check compares the folder's committed files. When the repository does not hold the pinned commit, as "
                  "after a squash merge or in a shallow clone, no checkout can work"):
        assert token in trouble, token
