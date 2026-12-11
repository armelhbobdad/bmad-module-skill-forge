"""skf-seed-sidecar.py: Setup Forge gives the sidecar its preferences.yaml and .gitignore line.

Skill Forge 13 has no installer that writes into the project: `bmad setup skf`
installs the module root, whose forger/preferences.yaml holds the defaults.
Setup Forge's step 2 runs this helper to copy them into the sidecar when it
has no preferences.yaml (never over one), and to add `_bmad/_memory/` to the
project's .gitignore with migrate's rules. These tests run the helper as the
step does, one fresh project each, and check what it writes and prints.
"""

from __future__ import annotations

import ast
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = REPO_ROOT / "skills" / "bmod-skf" / "scripts"
HELPER = SCRIPTS / "skf-seed-sidecar.py"
SEED = SCRIPTS / "forger" / "preferences.yaml"
MIGRATE_JS = REPO_ROOT / "tools" / "cli" / "lib" / "migrate.js"
SIDECAR = Path("_bmad") / "_memory" / "forger-sidecar"
ENTRY = b"_bmad/_memory/\n"
# The lines migrate reads as keeping the sidecar out of git.
COVERING_LINES = ["_bmad/_memory/", "_bmad/_memory", "/_bmad/_memory/", "/_bmad/_memory",
                  "_bmad/", "_bmad", "/_bmad/", "/_bmad"]


def _run(*args: str, cwd: Path | None = None) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(HELPER), *args], capture_output=True, timeout=20, cwd=cwd)


def _seed(project: Path, sidecar: Path | None = None, *extra: str) -> dict:
    """Run the helper on `project` and its sidecar; the JSON object it prints."""
    sidecar = project / SIDECAR if sidecar is None else sidecar
    done = _run("--sidecar", str(sidecar), "--project-root", str(project), *extra)
    assert done.returncode == 0, done.stderr.decode("utf-8", "replace")
    assert done.stderr == b""
    [line] = done.stdout.decode("utf-8").splitlines()
    return json.loads(line)


def _error(done: subprocess.CompletedProcess, code: int = 1) -> str:
    """The message of the JSON error a failed run prints on stderr."""
    assert done.returncode == code, (done.returncode, done.stdout, done.stderr)
    assert done.stdout == b""
    error = json.loads(done.stderr.decode("utf-8"))
    assert error["status"] == "error" and error["message"].strip()
    return error["message"]


def _tree(root: Path) -> dict:
    """Every entry under `root`, with each file's bytes and modification time."""
    return {p.relative_to(root).as_posix(): (p.read_bytes(), p.stat().st_mtime_ns) if p.is_file() else None
            for p in sorted(root.rglob("*"))}


@pytest.fixture
def project(tmp_path: Path) -> Path:
    root = tmp_path / "project"
    root.mkdir()
    return root


# ---------------------------------------------------------------- preferences.yaml


def test_a_fresh_project_gets_the_shipped_preferences_and_the_gitignore_line(project):
    result = _seed(project)
    assert result == {
        "status": "ok",
        "preferences": "created",
        "preferences_path": str(project / SIDECAR / "preferences.yaml"),
        "gitignore": "added",
        "gitignore_path": str(project / ".gitignore"),
    }
    assert (project / SIDECAR / "preferences.yaml").read_bytes() == SEED.read_bytes()
    assert (project / ".gitignore").read_bytes() == ENTRY


def test_an_existing_preferences_yaml_is_kept_byte_for_byte(project):
    sidecar = project / SIDECAR
    sidecar.mkdir(parents=True)
    mine = b"# my own\r\nheadless_mode: true\r\n"  # fewer keys than the seed, CRLF: never merged or rewritten
    (sidecar / "preferences.yaml").write_bytes(mine)
    before = (sidecar / "preferences.yaml").stat().st_mtime_ns
    assert _seed(project)["preferences"] == "kept"
    assert (sidecar / "preferences.yaml").read_bytes() == mine
    assert (sidecar / "preferences.yaml").stat().st_mtime_ns == before


def test_an_empty_preferences_yaml_is_kept(project):
    (project / SIDECAR).mkdir(parents=True)
    (project / SIDECAR / "preferences.yaml").write_bytes(b"")
    assert _seed(project)["preferences"] == "kept"
    assert (project / SIDECAR / "preferences.yaml").read_bytes() == b""


def test_the_other_sidecar_files_are_left_alone(project):
    sidecar = project / SIDECAR
    sidecar.mkdir(parents=True)
    (sidecar / "forge-tier.yaml").write_bytes(b"tier: Deep\n")
    _seed(project)
    assert sorted(p.name for p in sidecar.iterdir()) == ["forge-tier.yaml", "preferences.yaml"]
    assert (sidecar / "forge-tier.yaml").read_bytes() == b"tier: Deep\n"


def test_a_given_seed_is_copied(project, tmp_path):
    seed = tmp_path / "seed.yaml"
    seed.write_bytes(b"tier_override: Quick\n")
    assert _seed(project, None, "--seed", str(seed))["preferences"] == "created"
    assert (project / SIDECAR / "preferences.yaml").read_bytes() == b"tier_override: Quick\n"


def test_the_default_seed_is_the_module_roots_forger_preferences():
    """The seed sits in the module root `bmad setup skf` installs, beside the helper."""
    tree = ast.parse(HELPER.read_text(encoding="utf-8"))
    [default] = [node for node in ast.walk(tree)
                 if isinstance(node, ast.Assign) and any(getattr(t, "id", None) == "DEFAULT_SEED" for t in node.targets)]
    assert ast.unparse(default.value) == "HERE / 'forger' / 'preferences.yaml'"
    assert SEED.is_file()


# ---------------------------------------------------------------- .gitignore


@pytest.mark.parametrize("line", COVERING_LINES)
@pytest.mark.parametrize("eol", ["\n", "\r\n"], ids=["lf", "crlf"])
def test_each_line_migrate_reads_as_covering_counts(project, line, eol):
    text = f"node_modules/{eol}  {line}\t{eol}dist/{eol}".encode()
    (project / ".gitignore").write_bytes(text)
    assert _seed(project)["gitignore"] == "covered"
    assert (project / ".gitignore").read_bytes() == text


@pytest.mark.parametrize("line", ["_bmad/_memory/forger-sidecar/", "_bmad/_memory/*", "# _bmad/_memory/",
                                  "!_bmad/_memory/", "_bmad/_memory/ # sidecar", "_bmad/*", "/_bmad/_memory//"])
def test_a_line_outside_that_list_does_not_count(project, line):
    (project / ".gitignore").write_bytes(f"{line}\n".encode())
    assert _seed(project)["gitignore"] == "added"
    assert (project / ".gitignore").read_bytes() == f"{line}\n".encode() + ENTRY


def test_a_byte_order_mark_before_the_covering_line_is_trimmed_as_migrate_trims_it(project):
    text = "﻿_bmad/_memory/\n".encode()
    (project / ".gitignore").write_bytes(text)
    assert _seed(project)["gitignore"] == "covered"
    assert (project / ".gitignore").read_bytes() == text


@pytest.mark.parametrize("before,after", [
    (b"node_modules/\n", b"node_modules/\n" + ENTRY),
    (b"node_modules/", b"node_modules/\n" + ENTRY),
    (b"node_modules/\r\n", b"node_modules/\r\n" + ENTRY),
    (b"node_modules/\r\ndist/", b"node_modules/\r\ndist/\n" + ENTRY),
    (b"node_modules/\n\n\n", b"node_modules/\n\n\n" + ENTRY),
    (b"", ENTRY),
    (b"caf\xe9/\n", b"caf\xe9/\n" + ENTRY),
], ids=["lf", "no-final-newline", "crlf", "crlf-no-final-newline", "blank-lines", "empty", "not-utf-8"])
def test_the_line_is_appended_as_migrate_appends_it(project, before, after):
    """migrate writes text + ("" when the file is empty or ends in a newline, else "\\n") + entry + "\\n";
    the helper appends the same bytes and leaves the ones there as they were."""
    (project / ".gitignore").write_bytes(before)
    assert _seed(project)["gitignore"] == "added"
    assert (project / ".gitignore").read_bytes() == after


def test_a_missing_gitignore_is_created_holding_the_line(project):
    assert not (project / ".gitignore").exists()
    assert _seed(project)["gitignore"] == "added"
    assert (project / ".gitignore").read_bytes() == ENTRY


@pytest.mark.parametrize("sidecar", [
    Path("custom-sidecar"),
    Path("_bmad") / "forger-sidecar",
    Path("_bmad") / "_memory-old" / "forger-sidecar",
    Path("_bmad") / "_memoryx",
], ids=["project-folder", "beside-memory", "prefix-of-memory", "memory-as-prefix"])
def test_a_sidecar_outside_the_memory_folder_leaves_gitignore_alone(project, sidecar):
    result = _seed(project, project / sidecar)
    assert result["preferences"] == "created" and (project / sidecar / "preferences.yaml").is_file()
    assert result["gitignore"] == "not-applicable" and result["gitignore_path"] is None
    assert not (project / ".gitignore").exists()


def test_a_sidecar_outside_the_project_leaves_gitignore_alone(project, tmp_path):
    (project / ".gitignore").write_bytes(b"dist/\n")
    elsewhere = tmp_path / "elsewhere" / "_bmad" / "_memory" / "forger-sidecar"
    result = _seed(project, elsewhere)
    assert result["gitignore"] == "not-applicable"
    assert (elsewhere / "preferences.yaml").is_file()
    assert (project / ".gitignore").read_bytes() == b"dist/\n"


@pytest.mark.parametrize("sidecar", [Path("_bmad") / "_memory", Path("_bmad") / "_memory" / "a" / "b"],
                         ids=["the-memory-folder", "deeper"])
def test_a_sidecar_in_the_memory_folder_gets_the_line(project, sidecar):
    assert _seed(project, project / sidecar)["gitignore"] == "added"
    assert (project / ".gitignore").read_bytes() == ENTRY


def test_relative_paths_resolve_from_the_working_folder(project):
    done = _run("--sidecar", SIDECAR.as_posix(), "--project-root", ".", cwd=project)
    assert done.returncode == 0, done.stderr
    result = json.loads(done.stdout)
    assert (result["preferences"], result["gitignore"]) == ("created", "added")
    assert (project / SIDECAR / "preferences.yaml").is_file()
    assert (project / ".gitignore").read_bytes() == ENTRY


def test_a_symlinked_bmad_folder_still_counts_as_the_projects(project, tmp_path):
    """The paths are compared as written: a `_bmad` that links elsewhere is still the project's."""
    target = tmp_path / "shared-bmad"
    target.mkdir()
    try:
        os.symlink(target, project / "_bmad", target_is_directory=True)
    except OSError:
        pytest.skip("symlinks are not available")
    assert _seed(project)["gitignore"] == "added"
    assert (target / "_memory" / "forger-sidecar" / "preferences.yaml").is_file()


# ---------------------------------------------------------------- a second run


def test_a_second_run_changes_nothing(project):
    first = _seed(project)
    assert (first["preferences"], first["gitignore"]) == ("created", "added")
    before = _tree(project)
    second = _seed(project)
    assert (second["preferences"], second["gitignore"]) == ("kept", "covered")
    assert _tree(project) == before


def test_a_second_run_with_the_sidecar_elsewhere_changes_nothing(project):
    sidecar = project / "custom-sidecar"
    _seed(project, sidecar)
    before = _tree(project)
    second = _seed(project, sidecar)
    assert (second["preferences"], second["gitignore"]) == ("kept", "not-applicable")
    assert _tree(project) == before


# ---------------------------------------------------------------- failures


def test_a_missing_project_root_fails(tmp_path):
    missing = tmp_path / "nope"
    message = _error(_run("--sidecar", str(missing / SIDECAR), "--project-root", str(missing)))
    assert str(missing) in message and "not a folder" in message
    assert not missing.exists()


def test_a_project_root_that_is_a_file_fails(tmp_path):
    file = tmp_path / "file"
    file.write_bytes(b"x")
    assert str(file) in _error(_run("--sidecar", str(tmp_path / "s"), "--project-root", str(file)))
    assert not (tmp_path / "s").exists()


def test_a_sidecar_that_is_a_file_fails(project):
    (project / "_bmad" / "_memory").mkdir(parents=True)
    (project / SIDECAR).write_bytes(b"x")
    message = _error(_run("--sidecar", str(project / SIDECAR), "--project-root", str(project)))
    assert "is not a folder" in message
    assert not (project / ".gitignore").exists()


def test_a_preferences_yaml_that_is_a_folder_fails(project):
    (project / SIDECAR / "preferences.yaml").mkdir(parents=True)
    message = _error(_run("--sidecar", str(project / SIDECAR), "--project-root", str(project)))
    assert "is not a file" in message
    assert not (project / ".gitignore").exists()


def test_a_missing_seed_fails_and_creates_nothing(project, tmp_path):
    seed = tmp_path / "missing.yaml"
    message = _error(_run("--sidecar", str(project / SIDECAR), "--project-root", str(project), "--seed", str(seed)))
    assert str(seed) in message and "bmad setup skf" in message
    assert list(project.iterdir()) == []


def test_a_missing_seed_does_not_matter_when_preferences_exist(project, tmp_path):
    (project / SIDECAR).mkdir(parents=True)
    (project / SIDECAR / "preferences.yaml").write_bytes(b"headless_mode: true\n")
    result = _seed(project, None, "--seed", str(tmp_path / "missing.yaml"))
    assert (result["preferences"], result["gitignore"]) == ("kept", "added")


def test_a_gitignore_that_cannot_be_read_fails_after_the_preferences(project):
    (project / ".gitignore").mkdir()
    message = _error(_run("--sidecar", str(project / SIDECAR), "--project-root", str(project)))
    assert ".gitignore" in message
    # Kept for the re-run, which reports it kept and retries the line.
    assert (project / SIDECAR / "preferences.yaml").read_bytes() == SEED.read_bytes()


@pytest.mark.parametrize("args", [
    [],
    ["--sidecar", "s"],
    ["--project-root", "."],
    ["--sidecar", "", "--project-root", "."],
    ["--sidecar", "s", "--project-root", " "],
    ["--sidecar", "s", "--project-root", ".", "--seed", ""],
    ["--sidecar", "s", "--project-root", ".", "--bogus"],
], ids=["none", "no-project-root", "no-sidecar", "empty-sidecar", "blank-project-root", "empty-seed", "unknown"])
def test_a_usage_error_is_a_json_error(project, args):
    _error(_run(*args, cwd=project), code=2)
    assert list(project.iterdir()) == []


def test_help_prints_the_flags():
    done = _run("--help")
    assert done.returncode == 0
    for flag in ("--sidecar", "--project-root", "--seed"):
        assert flag in done.stdout.decode()


# ---------------------------------------------------------------- one rule with migrate


def _load_helper():
    import importlib.util
    spec = importlib.util.spec_from_file_location("skf_seed_sidecar", HELPER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_covering_lines_and_the_entry_are_migrates():
    """Setup Forge and migrate add the same line and read the same lines as covering it."""
    text = MIGRATE_JS.read_text(encoding="utf-8")
    covers = re.search(r"const GITIGNORE_COVERS = new Set\(\[(.*?)\]\);", text, re.S)
    entry = re.search(r"const GITIGNORE_ENTRY = '([^']+)';", text)
    assert covers and entry
    helper = _load_helper()
    assert set(re.findall(r"'([^']+)'", covers.group(1))) == set(helper.GITIGNORE_COVERS) == set(COVERING_LINES)
    assert entry.group(1) == helper.GITIGNORE_ENTRY == ENTRY.decode().strip()
    # migrate reads its lines with split(/\r?\n/) and JavaScript's trim().
    assert "text.split(/\\r?\\n/).some((line) => GITIGNORE_COVERS.has(line.trim()))" in text
