#!/usr/bin/env python3
"""Tests for skf-drift-sentinel.py's two commands, `check` and `line`.

Each library is a bare repository under tmp_path, served as
https://github.com/acme/<name> through a url.<file uri>.insteadOf entry of a
per-test global git config, so every ls-remote and fetch runs git's own
transport and none reaches the network. GIT_TRACE writes down each git command
of a run, which is how the tests count requests and downloads. The comparison
itself is in test_skf_drift_sentinel.py.

A line gives the age of its check in calendar days here, so the clock the
script reads in this process stands at noon (`project`): on the real one, a
check saved just before midnight and read just after it is a day old.
"""

from __future__ import annotations

import contextlib
import errno
import importlib.util
import io
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO = Path(__file__).resolve().parents[2]
SCRIPTS = REPO / "skills" / "bmod-skf" / "scripts"
SCRIPT = SCRIPTS / "skf-drift-sentinel.py"


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


mod = _load("skf_drift_sentinel_commands", SCRIPT)
inventory = _load("skf_skill_inventory_for_drift", SCRIPTS / "skf-skill-inventory.py")
v7 = _load("v7_project_for_drift", REPO / "test" / "fixtures" / "bmad-v7" / "v7_project.py")
HELD_CLOCK = REPO / "test" / "held_clock.py"
clock_at = _load("held_clock_for_drift", HELD_CLOCK).clock_at
_AST_GREP_PIN_SPEC = importlib.util.spec_from_file_location("ast_grep_pin", REPO / "test" / "ast_grep_pin.py")
AST_GREP_PIN = importlib.util.module_from_spec(_AST_GREP_PIN_SPEC)
_AST_GREP_PIN_SPEC.loader.exec_module(AST_GREP_PIN)
needs_ast_grep = pytest.mark.skipif(AST_GREP_PIN.binary() is None,
                                    reason="no ast-grep of the version package.json pins")

ONE = {"lib/__init__.py": "from .api import run, stop, keep\n",
       "lib/api.py": "def run(a): pass\ndef stop(): pass\ndef keep(): pass\n"}
TWO = {"lib/__init__.py": "from .api import run, start, keep\n",
       "lib/api.py": "def run(a, b): pass\ndef start(): pass\ndef keep(): pass\n"}
FOUND = {"new": 1, "new_outside_scope": 0, "documented_removed": 1, "documented_changed": 1, "unread": 0,
         "unread_outside_scope": 0}
NEWS = "with 1 new name; 2 names this skill documents changed or went"


# --------------------------------------------------------------------------
# A project, its skills and their remotes
# --------------------------------------------------------------------------


def _git(cwd: Path, *args: str) -> str:
    env = {key: value for key, value in os.environ.items() if key not in ("GIT_TRACE", "GIT_DIR", "GIT_INDEX_FILE",
                                                                           "GIT_WORK_TREE")}
    done = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-C", str(cwd), *args], env=env,
                          capture_output=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL)
    assert done.returncode == 0, f"git {' '.join(args)}: {done.stderr}"
    return done.stdout.strip()


def _write(root: Path, files: dict[str, str]) -> None:
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))


class Remote:
    """A library: a work folder that pushes to the bare repository the tests serve."""

    def __init__(self, root: Path, name: str) -> None:
        self.url = f"https://github.com/acme/{name}"
        self.work, self.bare = root / "work" / name, root / "remotes" / name
        self.work.mkdir(parents=True)
        _git(self.work, "init", "-q", "-b", "main")
        _git(root, "init", "-q", "--bare", "-b", "main", str(self.bare))

    def push(self, files: dict[str, str], *tags: str, branch: str = "main") -> str:
        _write(self.work, files)
        _git(self.work, "add", "-A")
        _git(self.work, "commit", "-q", "--allow-empty", "-m", "next")
        for tag in tags:
            _git(self.work, "tag", "-f", tag)
        _git(self.work, "push", "-q", "-f", self.bare.as_uri(), f"HEAD:refs/heads/{branch}", "--tags")
        return _git(self.work, "rev-parse", "HEAD")

    def vanish(self) -> None:
        """No longer answer. Moved, not deleted: Windows refuses to delete git's object files, which are read-only."""
        self.bare.rename(self.bare.with_name(f"{self.bare.name}-away"))


def _noon() -> datetime:
    """Noon today, by the calendar here."""
    return datetime.now().replace(hour=12, minute=0, second=0, microsecond=0).astimezone()


class Project:
    def __init__(self, root: Path) -> None:
        self.root, self.tmp = v7.make_v7_project(root / "project"), root
        self.skills, self.forge = self.root / "skills", self.root / "forge-data"
        self.workspace, self.trace = root / "ws", root / "trace.txt"
        self.skills.mkdir()

    def skill(self, name: str, remote: Remote | None, ref: str | None, commit: str | None,
              text: str = "`run`, `stop`\n", version: str = "1.0.0",
              brief: str | None = 'scope:\n  include: ["lib/**"]\n', **metadata: object) -> Path:
        """A skill of SKF's at one version; its saved result's path."""
        fields = {"name": name, "generated_by": "create-skill", "skill_type": "single", "version": version,
                  "source_repo": remote.url if remote else None, "source_ref": ref, "source_commit": commit, **metadata}
        _write(self.skills / name / version / name, {"SKILL.md": text, "metadata.json": json.dumps(fields)})
        link = self.skills / name / "active"
        if not link.is_symlink():
            link.symlink_to(Path(version), target_is_directory=True)
        if brief is not None:
            _write(self.forge / name, {"skill-brief.yaml": brief})
        return self.forge / name / version / mod.RESULT_FILE

    def run(self, command: str, *flags: str) -> SimpleNamespace:
        """One run of a command in this process: its exit code, its lines by skill, its stderr and git's commands."""
        self.trace.unlink(missing_ok=True)
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = mod.main([command, "--project-root", str(self.root), *flags])
        lines = [line.split(": ", 1) for line in out.getvalue().splitlines()]
        return SimpleNamespace(code=code, lines=dict(lines), order=[name for name, _ in lines], err=err.getvalue(),
                               git=self.commands())

    def commands(self) -> list[str]:
        """The git commands the run started itself, not those git or the remote's side started."""
        text = self.trace.read_text(encoding="utf-8", errors="replace") if self.trace.is_file() else ""
        return [name for name in re.findall(r"trace: built-in: git ([\w-]+)", text) if name in ("ls-remote", "fetch")]

    def left(self) -> list[str]:
        """What runs left behind: run folders and trees, and files that are no result beside one."""
        trees = self.workspace / "trees"
        beside = [path for path in self.forge.rglob("*") if ".skf-" in path.name]
        return sorted(path.name for path in [*(trees.iterdir() if trees.is_dir() else ()), *(self.tmp / "t").iterdir(),
                                             *beside])


@pytest.fixture
def project(tmp_path, monkeypatch) -> Project:
    made = Project(tmp_path)
    session = os.environ.get("GIT_CONFIG_GLOBAL")
    config = tmp_path / "gitconfig"
    served = (tmp_path / "remotes").as_uri()
    config.write_bytes(((f'[include]\n\tpath = "{Path(session).as_posix()}"\n' if session else "")
                        + f'[url "{served}/"]\n\tinsteadOf = https://github.com/acme/\n').encode())
    (tmp_path / "t").mkdir()
    for name, value in {"GIT_CONFIG_GLOBAL": config, "SKF_WORKSPACE": made.workspace, "GIT_TRACE": made.trace,
                        **dict.fromkeys(("TMPDIR", "TEMP", "TMP"), tmp_path / "t")}.items():
        monkeypatch.setenv(name, str(value))
    monkeypatch.setattr(tempfile, "tempdir", None)
    monkeypatch.setattr(mod, "datetime", clock_at(_noon()))
    return made


def _command_at(moment: datetime, command: str, project: Project) -> list[str]:
    """The script's command as a process of its own, whose clock stands at `moment`."""
    return [sys.executable, str(HELD_CLOCK), moment.isoformat(), str(SCRIPT), command, "--project-root",
            str(project.root)]


def _saved(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _older(path: Path, days: int = 12) -> bytes:
    """Make a saved result `days` old; its bytes."""
    then = mod.datetime.now(timezone.utc) - timedelta(days=days)
    path.write_text(json.dumps(_saved(path) | {"checked_at": then.strftime("%Y-%m-%dT%H:%M:%SZ")}), encoding="utf-8")
    return path.read_bytes()


# --------------------------------------------------------------------------
# Which ref is upstream, and which skills have one
# --------------------------------------------------------------------------


@needs_ast_grep
@pytest.mark.parametrize(("pinned", "upstream", "says"), [
    ("v1.0.0", "v1.1.0", "pinned to v1.0.0, upstream is v1.1.0"),
    ("pkg@1.0.0", "pkg@1.2.0", "pinned to pkg@1.0.0, upstream is pkg@1.2.0"),
    ("stable", "stable", "pinned to stable at {pin}, upstream is stable at {up}"),
    ("HEAD", "HEAD", "pinned to the default branch at {pin}, upstream is the default branch at {up}"),
    ("{commit}", "HEAD", "pinned to {pin}, upstream is the default branch at {up}"),
])
def test_the_upstream_of_each_kind_of_pin(pinned, upstream, says, project) -> None:
    library = Remote(project.tmp, "lib")
    first = library.push(ONE, "v1.0.0", "pkg@1.0.0")
    library.push({}, branch="stable")
    stable = library.push(TWO, "v1.1.0", "pkg@1.2.0", branch="stable")
    tip = library.push({"later.py": "x = 1\n"}, "v2.0.0-rc.1", "other@9.0.0")
    result = project.skill("demo", library, pinned.format(commit=first), first)
    ran = project.run("check")
    up = stable if upstream != "HEAD" else tip
    assert (ran.code, ran.lines) == (0, {"demo": f"{says.format(pin=first[:8], up=up[:8])} {NEWS} (checked today)."})
    assert _saved(result)["upstream"] == {"ref": upstream, "commit": up}
    assert ran.git == ["ls-remote", "fetch", "fetch"]


def test_a_ref_the_remote_lost_fails_the_check(project) -> None:
    library = Remote(project.tmp, "lib")
    first = library.push(ONE)
    result = project.skill("demo", library, "gone", first)
    ran = project.run("check")
    assert (ran.code, ran.git, result.exists()) == (1, ["ls-remote"], False)
    assert ran.lines["demo"] == ("not checked. Ask Ferris to check upstream. This check failed: the remote no longer "
                                 "has gone")


def test_an_address_without_its_scheme_names_an_upstream(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    fields = {"source_repo": "github.com/acme/lib", "source_ref": "HEAD", "source_commit": "a" * 40}
    assert mod.source_of(fields) == ({"repo": "github.com/acme/lib", "ref": "HEAD", "commit": "a" * 40}, None)
    assert mod.source_of({**fields, "source_ref": "local"}) == (None, "the source is a local folder")


@pytest.mark.parametrize(("fields", "why"), [
    ({"skill_type": "stack"}, "a stack has no single source"),
    ({"scope_type": "docs-only", "source_repo": "https://docs.example.com"}, "the source is documentation only"),
    ({"source_type": "docs-only"}, "the source is documentation only"),
    ({"source_repo": "/home/me/lib", "source_ref": "local", "source_commit": "local"}, "the source is a local folder"),
    ({"source_repo": "../lib"}, "the source is a local folder"),
    ({"source_ref": "local", "source_commit": "local"}, "the source is a local folder"),
    *(({"source_repo": repo}, "the source is a local folder") for repo in ("file:///srv/lib", "C:\\src\\lib", "lib")),
    *(({"source_repo": repo}, "Skill Forge cannot read its repository address") for repo in (
        "https://git.zx2c4.com/wireguard-tools", "git+https://github.com/acme/lib.git", "me@host.example:",
        "me:s3cr-3t@host.example:acme/lib", "ext::ssh -o x example.com %S lib")),
    *((fields, "its metadata.json does not record which repository and commit it was made from") for fields in (
        {"source_ref": None}, {"source_commit": None}, {"source_commit": "unknown"}, {"source_repo": ["a", "b"]})),
])
def test_a_skill_with_no_upstream_asks_nothing(fields, why, project) -> None:
    result = project.skill("demo", None, "v1", "a" * 40, **{"source_repo": "https://github.com/acme/lib", **fields})
    for command in ("check", "line"):
        ran = project.run(command)
        assert (ran.code, ran.lines, ran.git) == (0, {"demo": f"not applicable, {why}."}, [])
    assert not result.exists()


@needs_ast_grep
def test_a_short_commit_is_read_by_its_ref(project) -> None:
    library = Remote(project.tmp, "lib")
    first = library.push(ONE, "v1.0.0")
    library.push(TWO, "v1.1.0")
    result = project.skill("demo", library, "v1.0.0", first[:8])
    assert project.run("check").lines["demo"] == f"pinned to v1.0.0, upstream is v1.1.0 {NEWS} (checked today)."
    assert _saved(result)["pinned"] == {"ref": "v1.0.0", "commit": first[:8]}


@needs_ast_grep
def test_a_tree_of_another_commit_is_refused(project) -> None:
    library = Remote(project.tmp, "lib")
    first = library.push(ONE)
    library.push(TWO)  # the branch is all that names the short commit, and it moved
    result = project.skill("demo", library, "main", first[:8])
    ran = project.run("check")
    assert ran.code == 1
    assert ran.lines["demo"].endswith("names not compared: the source could not be read (checked today). This check "
                                      f"failed: main of the remote is no longer commit {first[:8]}")
    assert (_saved(result)["status"], _saved(result)["reason"]) == ("not-compared", "source-unavailable")
    assert project.left() == []


def test_a_fallback_to_head_is_no_tree_of_a_ref(project, monkeypatch) -> None:
    """Also when HEAD happens to be the wanted commit: the remote lost the ref since it was asked."""
    trees, commit = mod._sibling("skf-source-tree.py"), "a" * 40
    answer = {"status": "ready", "tree": "t", "source_commit": commit, "tag_resolution": {"status": "target-ref"}}
    monkeypatch.setattr(trees, "resolve", lambda args: (0, answer))
    run = SimpleNamespace(trees=trees, folder=project.tmp, go_on=lambda: None)
    assert mod._tree("https://github.com/acme/lib", "v1", commit[:8], run) == Path("t")
    answer["tag_resolution"]["status"] = "fallback-head"
    with pytest.raises(mod._CheckFailed, match="v1 of the remote is no longer commit a"):
        mod._tree("https://github.com/acme/lib", "v1", commit[:8], run)


# --------------------------------------------------------------------------
# What is saved, and when nothing is downloaded
# --------------------------------------------------------------------------


def test_a_library_that_did_not_move_costs_one_request(project) -> None:
    library = Remote(project.tmp, "lib")
    first = library.push(ONE, "v1.0.0")
    result = project.skill("demo", library, "v1.0.0", first)
    ran = project.run("check")
    assert (ran.code, ran.lines, ran.git) == (0, {"demo": "up to date with v1.0.0 (checked today)."}, ["ls-remote"])
    saved = _saved(result)
    assert datetime.fromisoformat(saved.pop("checked_at")).tzinfo is not None
    pin = {"ref": "v1.0.0", "commit": first}
    assert saved == {"schema_version": 1, "status": "up-to-date", "reason": None, "pinned": pin, "upstream": pin,
                     "inputs_sha256": None, "commonjs": None, "counts": None, "names": None, "not_followed": None,
                     "unmatched_include": None}
    assert project.left() == []


def test_the_time_limit_of_one_skill_is_not_the_next_one_s(project) -> None:
    library = Remote(project.tmp, "lib")
    project.skill("demo", library, "v1.0.0", library.push(ONE, "v1.0.0"))
    mod._sibling("skf-source-tree.py")._start_clock(0.001)
    time.sleep(0.01)
    assert project.run("check").code == 0


@needs_ast_grep
def test_a_comparison_is_saved_and_used_until_something_it_rests_on_changes(project) -> None:
    library = Remote(project.tmp, "lib")
    first = library.push(ONE, "v1.0.0")
    second = library.push(TWO, "v1.1.0")
    result = project.skill("demo", library, "v1.0.0", first)
    _write(result.parent, {"provenance-map.json": '{"entries": [{"export_name": "start"}]}'})  # never read
    line = f"pinned to v1.0.0, upstream is v1.1.0 {NEWS}"
    assert project.run("check").lines == {"demo": f"{line} (checked today)."}
    saved = _saved(result)
    assert (saved["status"], saved["commonjs"], saved["counts"]) == ("compared", False, FOUND)
    assert saved["upstream"] == {"ref": "v1.1.0", "commit": second}
    assert saved["names"] == {
        "added": [{"name": "start", "at": "lib/api.py:2"}],
        "removed": [{"name": "stop", "covered": True, "documented": "SKILL.md:1", "pinned_at": "lib/api.py:2"}],
        "changed": [{"name": "run", "covered": True, "documented": "SKILL.md:1", "pinned_at": "lib/api.py:1",
                     "at": "lib/api.py:1"}],
        "unread": []}
    assert (saved["not_followed"], saved["unmatched_include"]) == ([], [])

    _older(result)
    assert project.run("line").lines == {"demo": f"{line} (checked 12 days ago)."}
    again = project.run("check")
    assert (again.lines, again.git) == ({"demo": f"{line} (checked today)."}, ["ls-remote"])
    now = _saved(result)
    assert now | {"checked_at": None} == saved | {"checked_at": None}

    package = project.skills / "demo" / "1.0.0" / "demo"
    for folder, changed in ((package, {"SKILL.md": "`run`\r\n"}), (package, {"references/a.md": "`stop`\n"}),
                            (project.forge / "demo", {"skill-brief.yaml": 'scope:\n  include: ["lib/*.py"]\n'})):
        _write(folder, changed)
        assert project.run("check").git == ["ls-remote", "fetch", "fetch"]
        assert project.run("check").git == ["ls-remote"]
    _write(package, {"SKILL.md": "`run`\n"})  # another line end is no change
    _write(project.forge / "demo", {"skill-brief.yaml": 'scope:\r\n  include: ["lib/*.py"]\r\n'})
    assert project.run("check").git == ["ls-remote"]
    library.push({}, "v1.2.0")
    assert project.run("check").git == ["ls-remote", "fetch", "fetch"]
    assert project.left() == []


@needs_ast_grep
def test_every_script_a_check_loads_is_in_the_hash_or_only_asks(project, monkeypatch) -> None:
    library = Remote(project.tmp, "lib")
    first = library.push(ONE, "v1.0.0")
    library.push(TWO, "v1.1.0")
    project.skill("demo", library, "v1.0.0", first)
    loaded, real = set(), importlib.util.spec_from_file_location

    def spec(name, path, *args, **kwargs):
        loaded.add(Path(path).name)
        return real(name, path, *args, **kwargs)

    monkeypatch.setattr(importlib.util, "spec_from_file_location", spec)
    fresh = _load("skf_drift_sentinel_hashed", SCRIPT)
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        assert fresh.main(["check", "--project-root", str(project.root)]) == 0
    assert sorted(loaded - {"skf-preflight.py", "skf-skill-inventory.py", "skf-check-workspace-drift.py",
                            "skf-source-tree.py", "skf-skill-check.py", "skf-source-root.py"}) == list(fresh.ANSWER_SCRIPTS)


@needs_ast_grep
def test_each_part_of_skf_the_answer_rests_on_starts_a_new_comparison(project, monkeypatch, tmp_path) -> None:
    library = Remote(project.tmp, "lib")
    first = library.push(ONE, "v1.0.0")
    library.push(TWO, "v1.1.0")
    project.skill("demo", library, "v1.0.0", first)
    scripts = shutil.copytree(SCRIPTS, tmp_path / "scripts", ignore=shutil.ignore_patterns("__pycache__"))
    extractor = mod._sibling("skf-extract-public-api.py")
    monkeypatch.setattr(mod, "__file__", str(scripts / SCRIPT.name))
    monkeypatch.setattr(extractor, "RECIPES_FILE", scripts / extractor.RECIPES_FILE.relative_to(SCRIPTS))
    assert project.run("check").git == ["ls-remote", "fetch", "fetch"]
    assert project.run("check").git == ["ls-remote"]
    for changed in (*(scripts / name for name in mod.ANSWER_SCRIPTS), extractor.RECIPES_FILE):
        changed.write_bytes(changed.read_bytes() + b"\n# one more line\n")
        assert project.run("check").git == ["ls-remote", "fetch", "fetch"], changed.name
        assert project.run("check").git == ["ls-remote"], changed.name
    executable, version, shim = extractor._ast_grep()
    monkeypatch.setattr(extractor, "_ast_grep", lambda: (executable, f"{version}.1", shim))
    assert project.run("check").git == ["ls-remote", "fetch", "fetch"]
    assert project.run("check").git == ["ls-remote"]


@needs_ast_grep
def test_a_source_that_could_not_be_read_is_tried_again(project) -> None:
    library = Remote(project.tmp, "lib")
    first = library.push(ONE, "v1.0.0")
    library.push(TWO, "v1.1.0")
    away = library.work.parent / "other"
    _git(project.tmp, "init", "-q", str(away))
    _write(away, ONE)
    _git(away, "add", "-A")
    _git(away, "commit", "-q", "-m", "never pushed")
    unknown = _git(away, "rev-parse", "HEAD")
    result = project.skill("demo", library, "v1.0.0", unknown)
    for _ in range(2):  # it is asked for again each time, by its id and then by its ref
        ran = project.run("check")
        assert (ran.code, ran.git) == (1, ["ls-remote", "fetch", "ls-remote", "fetch"])
        assert ran.lines["demo"] == (
            "pinned to v1.0.0, upstream is v1.1.0, names not compared: the source could not be read (checked today). "
            f"This check failed: v1.0.0 of the remote is no longer commit {unknown}")
        assert (_saved(result)["reason"], _saved(result)["inputs_sha256"]) == ("source-unavailable", None)
        _older(result)  # no comparison: the next check says when it asked
    _git(away, "push", "-q", library.bare.as_uri(), "HEAD:refs/heads/kept")
    assert project.run("check").code == 0
    assert (_saved(result)["status"], first != unknown, project.left()) == ("compared", True, [])


@needs_ast_grep
def test_a_failed_check_leaves_the_last_result(project) -> None:
    results = {}
    for name in ("a", "b", "c"):
        library = Remote(project.tmp, name)
        first = library.push(ONE, "v1.0.0")
        library.push(TWO, "v1.1.0")
        results[name] = project.skill(name, library, "v1.0.0", first)
    assert project.run("check").code == 0
    before = {name: _older(path) for name, path in results.items()}
    library.vanish()
    ran = project.run("check")
    assert ran.code == 1
    assert (results["c"].read_bytes(), ran.git) == (before["c"], ["ls-remote"] * 3)
    assert all(results[name].read_bytes() != before[name] for name in ("a", "b"))
    assert ran.lines["c"].startswith(f"pinned to v1.0.0, upstream is v1.1.0 {NEWS} (checked 12 days ago). This check "
                                     "failed: fatal: ")
    for name in ("a", "b"):
        assert ran.lines[name] == f"pinned to v1.0.0, upstream is v1.1.0 {NEWS} (checked today)."


@needs_ast_grep
def test_one_skill_that_cannot_be_read_does_not_stop_the_others(project, monkeypatch) -> None:
    library = Remote(project.tmp, "lib")
    first = library.push(ONE, "v1.0.0")
    library.push(TWO, "v1.1.0")
    for name in ("a", "b", "c", "d"):
        project.skill(name, library, "v1.0.0", first)
    (project.skills / "a" / "1.0.0" / "a" / "SKILL.md").write_bytes(b"\xff")
    _write(project.forge / "b", {"skill-brief.yaml": "scope: ["})
    real = mod.compare
    monkeypatch.setattr(mod, "compare", lambda *sides: real(*sides) if sides[2].name != "c" else {}["no such key"])
    ran = project.run("check")
    assert ran.code == 1
    assert ran.lines["a"].endswith("This check failed: cannot read SKILL.md of the skill: it is not UTF-8")
    assert "names not compared: Skill Forge could not read all of the source (checked today). This check failed: " \
        in ran.lines["b"]
    assert ran.lines["c"].endswith("This check failed: KeyError: 'no such key'")
    assert ran.lines["d"].endswith(f"{NEWS} (checked today).")
    assert project.left() == []


@needs_ast_grep
def test_the_trees_of_a_skill_are_closed_before_the_next_one(project, monkeypatch) -> None:
    """Also when the comparison fails: a project's libraries never stand on the disk together."""
    library = Remote(project.tmp, "lib")
    first = library.push(ONE, "v1.0.0")
    library.push(TWO, "v1.1.0")
    for name in ("a", "b", "c"):
        project.skill(name, library, "v1.0.0", first)
    real, ask, held = mod.compare, mod._ask, []

    def trees(run) -> int:
        return sum(1 for _ in (run.folder / "trees").iterdir()) if (run.folder / "trees").is_dir() else 0

    monkeypatch.setattr(mod, "_ask", lambda source, run: (held.append(trees(run)), ask(source, run))[1])
    monkeypatch.setattr(mod, "compare", lambda *sides: real(*sides) if sides[2].name != "a" else {}["no such key"])
    assert (project.run("check").code, held) == (1, [0, 0, 0])


@needs_ast_grep
def test_without_ast_grep_a_comparison_is_kept_and_nothing_is_downloaded(project, monkeypatch) -> None:
    library = Remote(project.tmp, "lib")
    first = library.push(ONE, "v1.0.0")
    library.push(TWO, "v1.1.0")
    result = project.skill("demo", library, "v1.0.0", first)
    project.run("check")
    before = result.read_bytes()
    extractor = mod._sibling("skf-extract-public-api.py")
    monkeypatch.setattr(extractor, "_ast_grep", lambda: (None, None, None))
    ran = project.run("check")
    assert (ran.code, ran.git, result.read_bytes()) == (1, ["ls-remote"], before)
    assert ran.lines["demo"].endswith(
        "This check failed: no ast-grep Skill Forge can run is on PATH, so no source can be read")
    library.push({}, "v1.2.0")  # a newer upstream than the saved one is known now
    ran = project.run("check")
    assert (ran.code, ran.git, _saved(result)["upstream"]["ref"]) == (1, ["ls-remote"], "v1.2.0")
    monkeypatch.undo()


@needs_ast_grep
def test_a_run_that_was_cut_short_is_no_answer(project, monkeypatch) -> None:
    """ast-grep's time limit says nothing about the library, so the next check compares again."""
    library = Remote(project.tmp, "lib")
    first = library.push(ONE, "v1.0.0")
    library.push(TWO, "v1.1.0")
    result = project.skill("demo", library, "v1.0.0", first)
    extractor = mod._sibling("skf-extract-public-api.py")
    real = extractor.main
    monkeypatch.setattr(extractor, "main", lambda argv: real([*argv, "--timeout", "0.000001"]))
    ran = project.run("check")
    assert (ran.code, _saved(result)["reason"], _saved(result)["inputs_sha256"]) == (1, "extraction-failed", None)
    assert "This check failed: the source was not read to its end: the --timeout of" in ran.lines["demo"]
    monkeypatch.setattr(extractor, "main", real)
    assert (project.run("check").code, _saved(result)["status"]) == (0, "compared")


def test_a_skill_without_a_brief_is_not_compared(project) -> None:
    library = Remote(project.tmp, "lib")
    first = library.push(ONE, "v1.0.0")
    library.push(TWO, "v1.1.0")
    result = project.skill("demo", library, "v1.0.0", first, brief=None)
    ran = project.run("check")
    assert (ran.code, ran.git, _saved(result)["reason"]) == (0, ["ls-remote"], "no-brief")
    assert ran.lines["demo"] == ("pinned to v1.0.0, upstream is v1.1.0, names not compared: the skill has no brief "
                                 "(checked today).")


CJS = "exports.a = function (x) {};\nexports.b = function () {};\n"
ONE_WAY = ", names not compared: only one of the two versions was read as CommonJS ("


@needs_ast_grep
@pytest.mark.parametrize(("pinned", "upstream", "says", "commonjs"), [
    ({"lib/index.js": "exports.a = function (x) {};\nexports.b = function () {};\n"},
     {"lib/index.js": "exports.a = function (x) {};\nexports.c = function () {};\n"}, "with 1 new name;", True),
    # Read with the flag, a side with an ES export is not read as CommonJS: names it still gives would look gone.
    ({"lib/index.js": "exports.a = function (x) {};\n"},
     {"lib/index.js": "export function a(x) {}\nexport function c() {}\n"}, ONE_WAY, False),
    # An entry point that gives no name may hold one the extractor does not read.
    ({"lib/index.js": "const a = 1;\n"}, {"lib/index.js": "const b = 1;\n"},
     ", names not compared: Skill Forge could not read all of the source (", True),
    ({"lib/a.py": "_a = 1\n"}, {"lib/a.py": "_b = 1\n"},  # no JavaScript: one reading of each side is enough
     ", names not compared: the brief covers no public name Skill Forge can read (", False),
])
def test_both_sides_are_read_the_same_way(pinned, upstream, says, commonjs, project, monkeypatch) -> None:
    manifest = {"package.json": json.dumps({"name": "lib", "main": "./lib/index.js"})}
    library = Remote(project.tmp, "lib")
    first = library.push({**(manifest if "lib/index.js" in pinned else {}), **pinned}, "v1.0.0")
    library.push(upstream, "v1.1.0")
    result = project.skill("demo", library, "v1.0.0", first, text="`a`\n")
    ways, real = [], mod._extract
    monkeypatch.setattr(mod, "_extract", lambda *asked: (ways.append(asked[2]), real(*asked))[1])
    ran = project.run("check")
    assert (ran.code, _saved(result)["commonjs"]) == (0, commonjs)
    assert says in ran.lines["demo"]
    assert ways == [False, False] + [True, True] * (commonjs or says == ONE_WAY)
    assert project.run("check").git == ["ls-remote"]  # an answer, so nothing is read again


@needs_ast_grep
@pytest.mark.parametrize(("pinned", "upstream"), [
    ({"p/index.ts": "function a(x: string) {}\nexport = a;\n"},
     {"p/index.ts": "function a(x: string, y: string) {}\nexport = a;\n"}),
    ({"p/index.ts": "exports.a = function (x) {};\n"}, {"p/index.ts": "exports.a = 1;\nexports.b = 1;\n"}),
])
def test_a_library_of_commonjs_in_typescript_alone_is_compared(pinned, upstream, project) -> None:
    library = Remote(project.tmp, "lib")
    first = library.push({"package.json": json.dumps({"name": "lib", "main": "./p/index.ts"}), **pinned}, "v1.0.0")
    library.push(upstream, "v1.1.0")
    result = project.skill("demo", library, "v1.0.0", first, text="`a`\n", brief='scope:\n  include: ["p/**"]\n')
    assert project.run("check").code == 0
    assert (_saved(result)["status"], _saved(result)["commonjs"]) == ("compared", True)


@needs_ast_grep
@pytest.mark.parametrize(("pinned", "upstream"), [
    # Two CommonJS packages, and one of them turns into an ES module: the other is the same, byte for byte.
    ({"package.json": json.dumps({"name": "root", "private": True, "workspaces": ["p/*"]}),
      "p/x/package.json": json.dumps({"name": "x", "main": "./index.js"}), "p/x/index.js": CJS,
      "p/y/package.json": json.dumps({"name": "y", "main": "./index.js"}), "p/y/index.js": "exports.y = 1;\n"},
     {"p/y/index.js": "export const y = 1;\n"}),
    # An ES module beside the CommonJS one that exports it as its default.
    ({"package.json": json.dumps({"name": "lib", "main": "./p/index.js"}), "p/index.js": CJS},
     {"package.json": json.dumps({"name": "lib", "main": "./p/index.js", "exports": {
         "import": "./p/index.mjs", "require": "./p/index.js"}}),
      "p/index.mjs": "import lib from './index.js';\nexport default lib;\n"}),
    # Types for one of its two names.
    ({"package.json": json.dumps({"name": "lib", "main": "./p/index.js"}), "p/index.js": CJS},
     {"package.json": json.dumps({"name": "lib", "main": "./p/index.js", "types": "./p/index.d.ts"}),
      "p/index.d.ts": "export declare function a(x: unknown): void;\n"}),
])
def test_a_library_read_as_commonjs_on_one_side_alone_is_not_compared(pinned, upstream, project) -> None:
    library = Remote(project.tmp, "lib")
    first = library.push(pinned, "v1.0.0")
    library.push(upstream, "v1.1.0")
    result = project.skill("demo", library, "v1.0.0", first, text="`a`, `b`\n", brief='scope:\n  include: ["p/**"]\n')
    ran = project.run("check")
    assert (ran.code, ran.lines["demo"]) == (0, f"pinned to v1.0.0, upstream is v1.1.0{ONE_WAY}checked today).")
    assert (_saved(result)["commonjs"], _saved(result)["reason"]) == (False, "commonjs-differs")


MAIN = {"package.json": json.dumps({"name": "lib", "main": "./lib/index.js"})}
STAR = "export function f() {}\nexport * from '@acme/core';\n"
NOTHING = "with no new name; no name this skill documents changed or went"
ONE_MODULE = "; 1 module that one version takes names from could not be read"
# Each place the extractor warns that names may be missing: the files without it, and the files with it.
MAY_MISS = {
    "lazy": ({"lib/__init__.py": "from .api import run\n", "lib/api.py": "def run(): pass\n"},
             {"lib/__init__.py": "from .api import run\ndef __getattr__(name):\n    raise AttributeError(name)\n"}),
    "star-import": ({"lib/__init__.py": "from .api import run\n", "lib/api.py": "def run(): pass\n"},
                    {"lib/__init__.py": "from .api import run\nfrom numpy import *\n"}),
    "default": ({**MAIN, "lib/index.js": "export function run() {}\n"},
                {"lib/index.js": "export function run() {}\nexport default function () {}\n"}),
    "namespace-star": ({**MAIN, "lib/index.js": "export function run() {}\nexport * as ns from './ns.js';\n",
                        "lib/ns.js": "export function one() {}\n"},
                       {"lib/ns.js": "export function one() {}\nexport * from '@acme/core';\n"}),
}
# The file and what each of them names there, as a row saves them.
MAY_MISS_ROW = {"lazy": ("lib/__init__.py", "__getattr__"), "star-import": ("lib/__init__.py", "numpy"),
                "default": ("lib/index.js", "export default"), "namespace-star": ("lib/ns.js", "@acme/core")}


@needs_ast_grep
@pytest.mark.parametrize("upstream_alone", [True, False])
def test_a_module_one_version_alone_takes_names_from_is_said_by_both_commands(upstream_alone, project) -> None:
    library = Remote(project.tmp, "lib")
    sides = ({"lib/index.js": STAR}, {"lib/index.js": "export function f() {}\n"})
    first = library.push(MAIN | sides[upstream_alone], "v1.0.0")
    library.push(sides[not upstream_alone], "v1.1.0")
    result = project.skill("demo", library, "v1.0.0", first, text="`f`, `createCore`\n")
    said = f"pinned to v1.0.0, upstream is v1.1.0 {NOTHING}{ONE_MODULE} (checked today)."
    assert project.run("check").lines["demo"] == f"{said} Not followed: `@acme/core` in `lib/index.js`."
    assert project.run("line").lines["demo"] == said
    side = "upstream" if upstream_alone else "pinned"
    assert _saved(result)["not_followed"] == [{"entry": "lib/index.js", "from": "@acme/core", "side": side}]


@needs_ast_grep
def test_what_neither_version_followed_is_said_by_check_alone(project) -> None:
    library = Remote(project.tmp, "lib")
    first = library.push(MAIN | {"lib/index.js": STAR}, "v1.0.0")
    library.push({"lib/index.js": STAR + "export function g() {}\n"}, "v1.1.0")
    project.skill("demo", library, "v1.0.0", first, text="`f`\n")
    said = "pinned to v1.0.0, upstream is v1.1.0 with 1 new name; no name this skill documents changed or went " \
           "(checked today)."
    assert project.run("check").lines["demo"] == f"{said} Not followed: `@acme/core` in `lib/index.js`."
    assert project.run("line").lines["demo"] == said


# One version keeps a warning that the other has for something else in the same file: (the pin's files, upstream's,
# the rows saved as (entry, from, side), and what `check` says after `Not followed: `).
BESIDE = {
    "two-stars": ({"lib/__init__.py": "from .api import run\nfrom numpy import *\nfrom scipy import *\n",
                   "lib/api.py": "def run(): pass\n"},
                  {"lib/__init__.py": "from .api import run\nfrom scipy import *\n"},
                  [("lib/__init__.py", "numpy", "pinned"), ("lib/__init__.py", "scipy", "both")],
                  "`numpy` in `lib/__init__.py`, `scipy` in `lib/__init__.py`"),
    "star-beside-lazy": ({"lib/__init__.py": "from .api import run\nfrom numpy import *\n"
                                             "def __getattr__(name):\n    raise AttributeError(name)\n",
                          "lib/api.py": "def run(): pass\n"},
                         {"lib/__init__.py": "from .api import run\n"
                                             "def __getattr__(name):\n    raise AttributeError(name)\n"},
                         [("lib/__init__.py", "__getattr__", "both"), ("lib/__init__.py", "numpy", "pinned")],
                         "`__getattr__` in `lib/__init__.py`, `numpy` in `lib/__init__.py`"),
    "namespace-two-stars": ({**MAIN, "lib/index.js": "export function run() {}\nexport * as ns from './ns.js';\n",
                             "lib/ns.js": "export * from '@acme/a';\nexport * from '@acme/b';\n"},
                            {"lib/ns.js": "export * from '@acme/b';\n"},
                            [("lib/ns.js", "@acme/a", "pinned"), ("lib/ns.js", "@acme/b", "both")],
                            "`@acme/a` in `lib/ns.js`, `@acme/b` in `lib/ns.js`"),
    "second-default": ({"package.json": json.dumps({"name": "lib", "exports": {".": "./lib/index.js"}}),
                        "lib/index.js": "export function run() {}\nexport default function () {}\n"},
                       {"package.json": json.dumps({"name": "lib",
                                                    "exports": {".": "./lib/index.js", "./z": "./lib/z.js"}}),
                        "lib/z.js": "export default function () {}\n"},
                       [("lib/index.js", "export default", "both"),
                        ("lib/index.js", "export default of entry point 2", "upstream")],
                       "`export default` in `lib/index.js`, `export default` of entry point 2 in `lib/index.js`"),
    # The first entry point with an unnamed default changes: the rows pair by their number, not by the file.
    "default-before-the-first": ({"package.json": json.dumps({"name": "lib", "exports": {".": "./lib/index.js"}}),
                                  "lib/index.js": "export function run() {}\nexport default function () {}\n"},
                                 {"package.json": json.dumps({"name": "lib", "exports": {".": "./lib/index.js",
                                                                                       "./a": "./lib/a.js"}}),
                                  "lib/a.js": "export default function () {}\n"},
                                 [("lib/a.js", "export default", "both"),
                                  ("lib/a.js", "export default of entry point 2", "upstream")],
                                 "`export default` in `lib/a.js`, `export default` of entry point 2 in `lib/a.js`"),
    "first-default-named": ({"package.json": json.dumps({"name": "lib", "exports": {".": "./lib/index.js",
                                                                                  "./x": "./lib/x.js"}}),
                             "lib/index.js": "export function run() {}\nexport default function () {}\n",
                             "lib/x.js": "export default function () {}\n"},
                            {"lib/index.js": "export function run() {}\nexport default function named() {}\n"},
                            [("lib/index.js", "export default of entry point 2", "pinned"),
                             ("lib/x.js", "export default", "both")],
                            "`export default` of entry point 2 in `lib/index.js`, `export default` in `lib/x.js`"),
}
# A star of no file the trace finds, upstream alone, for each shape of module: its file, then the module.
SHAPES = {
    "python-dotted": ("lib/__init__.py", "numpy.linalg"),
    "python-own-dotted": ("lib/__init__.py", "lib._core"),
    "javascript-relative": ("lib/ns.js", "./generated/client"),
    "javascript-dotted": ("lib/ns.js", "lodash.merge"),
    "javascript-scoped": ("lib/ns.js", "@acme/core"),
}


@needs_ast_grep
@pytest.mark.parametrize("kind", BESIDE)
def test_a_warning_one_version_alone_has_counts_beside_another_on_its_file(kind, project) -> None:
    library = Remote(project.tmp, "lib")
    first = library.push(BESIDE[kind][0], "v1.0.0")
    library.push(BESIDE[kind][1], "v1.1.0")
    result = project.skill("demo", library, "v1.0.0", first, text="`run`\n")
    ran, line = project.run("check"), project.run("line")
    rows = sorted((row["entry"], row["from"], row["side"]) for row in _saved(result)["not_followed"])
    assert (ran.code, rows) == (0, BESIDE[kind][2])
    assert ONE_MODULE in line.lines["demo"]
    assert ran.lines["demo"] == f"{line.lines['demo']} Not followed: {BESIDE[kind][3]}."


@needs_ast_grep
@pytest.mark.parametrize("kind", SHAPES)
def test_the_module_a_star_names_is_saved_as_it_is_written(kind, project) -> None:
    library = Remote(project.tmp, "lib")
    entry, module = SHAPES[kind]
    if entry.endswith(".py"):
        first = library.push({"lib/__init__.py": "from .api import run\n", "lib/api.py": "def run(): pass\n"}, "v1.0.0")
        library.push({entry: f"from .api import run\nfrom {module} import *\n"}, "v1.1.0")
    else:
        first = library.push({**MAIN, "lib/index.js": "export function run() {}\nexport * as ns from './ns.js';\n",
                              "lib/ns.js": "export function one() {}\n"}, "v1.0.0")
        library.push({entry: f"export function one() {{}}\nexport * from '{module}';\n"}, "v1.1.0")
    result = project.skill("demo", library, "v1.0.0", first, text="`run`\n")
    assert project.run("check").code == 0
    assert _saved(result)["not_followed"] == [{"entry": entry, "from": module, "side": "upstream"}]
    assert ONE_MODULE in project.run("line").lines["demo"]


@needs_ast_grep
@pytest.mark.parametrize("kind", MAY_MISS)
@pytest.mark.parametrize("both", [False, True])
def test_a_file_the_extractor_says_may_give_more_names_is_one_more_module(kind, both, project) -> None:
    library = Remote(project.tmp, "lib")
    without, with_it = MAY_MISS[kind]
    first = library.push({**without, **(with_it if both else {})}, "v1.0.0")
    library.push({name: "\n" + text for name, text in with_it.items()}, "v1.1.0")  # one line further down
    result = project.skill("demo", library, "v1.0.0", first, text="`run`\n")
    ran, line = project.run("check"), project.run("line")
    entry, what = MAY_MISS_ROW[kind]
    assert _saved(result)["not_followed"] == [{"entry": entry, "from": what, "side": "both" if both else "upstream"}]
    assert line.lines["demo"] == f"pinned to v1.0.0, upstream is v1.1.0 {NOTHING}{'' if both else ONE_MODULE} " \
                                 "(checked today).", _saved(result)
    assert ran.lines["demo"] == f"{line.lines['demo']} Not followed: `{what}` in `{entry}`."


@needs_ast_grep
def test_a_file_out_of_scope_that_is_not_utf8_stops_the_comparison(project) -> None:
    library = Remote(project.tmp, "lib")
    (library.work / "lib").mkdir()
    (library.work / "lib" / "_c.py").write_bytes(b"def c(): return '\xe9'\n")  # Latin-1
    first = library.push({"lib/__init__.py": "from .api import run\nfrom ._c import c\n",
                          "lib/api.py": "def run(): pass\n"}, "v1.0.0")
    library.push({"lib/api.py": "def run(a): pass\n"}, "v1.1.0")
    project.skill("demo", library, "v1.0.0", first, text="`run`\n",
                  brief='scope:\n  include: ["lib/**"]\n  exclude: ["lib/_c.py"]\n')
    ran = project.run("check")
    assert ran.lines["demo"] == ("pinned to v1.0.0, upstream is v1.1.0, names not compared: Skill Forge could not "
                                 "read all of the source (checked today).")
    assert ran.code == 0


@needs_ast_grep
@pytest.mark.parametrize("web", [{"web/package.json": json.dumps({"name": "web", "main": "./index.ts"}),
                                  "web/index.ts": "export {};\n"},
                                 {"web/package.json": json.dumps({"name": "web", "main": "./index.js"}),
                                  "web/index.js": "exports.w = 1;\n"}])
def test_an_entry_point_with_no_name_beside_names_is_not_compared(web, project) -> None:
    library = Remote(project.tmp, "lib")
    first = library.push({"package.json": json.dumps({"name": "root", "private": True, "workspaces": ["web"]}),
                          "lib/__init__.py": "from .api import one, f\n",
                          "lib/api.py": "def one(): pass\ndef f(): pass\n", **web}, "v1.0.0")
    library.push({"lib/__init__.py": "from .api import two, f\n", "lib/api.py": "def two(): pass\ndef f(): pass\n"},
                 "v1.1.0")
    result = project.skill("demo", library, "v1.0.0", first, text="`one`\n",
                           brief='scope:\n  include: ["lib/**", "web/**"]\n')
    assert project.run("check").lines["demo"] == (
        "pinned to v1.0.0, upstream is v1.1.0, names not compared: the entry points of one of the brief's languages "
        "give no public name Skill Forge can read (checked today).")
    assert (_saved(result)["reason"], _saved(result)["commonjs"]) == ("entry-point-without-names", False)


@needs_ast_grep
def test_skf_clone_is_read_and_never_moved(project) -> None:
    library = Remote(project.tmp, "lib")
    first = library.push(ONE, "v1.0.0")
    clone = project.workspace / "repos" / "github.com" / "acme" / "lib"
    _git(project.tmp, "clone", "-q", "--depth", "1", "--branch", "v1.0.0", library.bare.as_uri(), str(clone))
    _git(clone, "remote", "set-url", "origin", library.url)
    library.push(TWO, "v1.1.0")
    _write(clone, {"lib/api.py": "# somebody's edit\n"})
    project.skill("demo", library, "v1.0.0", first)

    def state() -> dict:
        return {path.relative_to(clone).as_posix(): path.read_bytes() for path in clone.rglob("*") if path.is_file()}

    before = state()
    ran = project.run("check")
    assert ran.lines["demo"] == f"pinned to v1.0.0, upstream is v1.1.0 {NEWS} (checked today)."
    assert state() == before
    fetched = re.findall(r"built-in: git fetch .*", project.trace.read_text(encoding="utf-8"))
    assert [library.url in fetch for fetch in fetched] == [False, True]  # the pinned side comes from the clone
    assert sorted(path.name for path in project.workspace.iterdir()) == ["repos", "trees"]
    assert project.left() == []


# --------------------------------------------------------------------------
# `line`
# --------------------------------------------------------------------------


def _names(counts: dict | None) -> dict | None:
    """The names of a comparison with these counts, as compare() lists them (none for counts it cannot give)."""
    if not isinstance(counts, dict) or not all(type(counts.get(key)) is int and 0 <= counts[key] < 10**6
                                               for key in mod.COUNTS):
        return None
    gone = [{"name": f"gone{n}", "covered": True, "documented": f"SKILL.md:{n + 1}", "pinned_at": f"lib/a.py:{n + 1}"}
            for n in range(counts["documented_removed"])]
    changed = [{"name": f"changed{n}", "covered": True, "documented": f"references/b.md:{n + 1}",
                "pinned_at": "lib/a.py:1", "at": None} for n in range(counts["documented_changed"])]
    return {"added": [{"name": f"new{n}", "at": f"lib/b.py:{n + 1}"} for n in range(counts["new"])],
            "removed": gone, "changed": changed,
            "unread": [{"name": f"unread{n}", "covered": True, "documented": None, "pinned_at": None, "at": None}
                       for n in range(counts["unread"])]}


def _result(**fields: object) -> dict:
    """A saved comparison of v1 and v2."""
    return {"schema_version": 1, "checked_at": "2026-12-18T11:40:00Z", "status": "compared", "reason": None,
            "pinned": {"ref": "v1", "commit": "a" * 40}, "upstream": {"ref": "v2", "commit": "b" * 40},
            "inputs_sha256": "c" * 64, "commonjs": False, "counts": FOUND,
            "names": _names(fields.get("counts", FOUND)), "not_followed": [], "unmatched_include": [], **fields}


def _counts(new: int = 0, removed: int = 0, changed: int = 0, unread: int = 0, outside: int = 0,
            beyond: int = 0) -> dict:
    return {"new": new, "new_outside_scope": outside, "documented_removed": removed, "documented_changed": changed,
            "unread": unread, "unread_outside_scope": beyond}


@pytest.mark.parametrize(("fields", "says"), [
    ({"counts": _counts(8, 1, 16)}, "v2 with 8 new names; 17 names this skill documents changed or went ("),
    ({"counts": _counts(1, 1)}, "v2 with 1 new name; 1 name this skill documents changed or went ("),
    ({"counts": _counts()}, "v2 with no new name; no name this skill documents changed or went ("),
    ({"counts": _counts(outside=5)},
     "v2 with no new name in the brief's scope; no name this skill documents changed or went ("),
    ({"counts": _counts(8, 32, 24, 81, 848, 120)},
     "v2 with 8 new names; 56 names this skill documents changed or went; 201 names could not be compared ("),
    ({"counts": _counts(0, 0, 1, 1)},
     "v2 with no new name; 1 name this skill documents changed or went; 1 name could not be compared ("),
    ({"counts": _counts(unread=8, beyond=7)},
     "v2 with no new name; no name this skill documents changed or went; 15 names could not be compared ("),
    ({"counts": _counts(beyond=1, outside=4)},
     "v2 with no new name in the brief's scope; no name this skill documents changed or went; 1 name could not be "
     "compared ("),
    *(({"status": "not-compared", "counts": None, "reason": reason}, f"v2, names not compared: {words} (")
      for reason, words in (("no-public-names", "the brief covers no public name Skill Forge can read"),
                            ("entry-point-without-names",
                             "the entry points of one of the brief's languages give no public name Skill Forge "
                             "can read"),
                            ("commonjs-differs", "only one of the two versions was read as CommonJS"),
                            ("entry-points-differ", "only one of the two versions declares its entry points"),
                            ("extraction-failed", "Skill Forge could not read all of the source"),
                            ("no-brief", "the skill has no brief"),
                            ("source-unavailable", "the source could not be read"))),
])
def test_the_words_of_each_state(fields, says) -> None:
    assert describe(fields).startswith(f"pinned to v1, upstream is {says}checked ")


def describe(fields: dict) -> str:
    result = _result(**fields)
    assert mod._is_result(result)
    return mod.describe(result)


def test_the_age_and_the_brief_to_correct(monkeypatch) -> None:
    now = _noon()
    monkeypatch.setattr(mod, "datetime", clock_at(now))
    for days, says in ((0, "checked today"), (1, "checked yesterday"), (2, "checked 2 days ago"),
                       (400, "checked 400 days ago"), (-0.9, "checked today")):  # another machine's clock
        assert f"({says})." in describe({"checked_at": (now - timedelta(days=days)).isoformat()})
    assert not mod._is_result(_result(checked_at=(now + timedelta(days=1, minutes=1)).isoformat()))
    lost = [{"pattern": f"src/{n}/**", "side": side} for n, side in enumerate(("upstream", "pinned", "upstream"))]
    ends = "). 2 include patterns of its brief no longer match a file upstream: correct the brief."
    assert describe({"unmatched_include": lost}).endswith(ends)
    assert describe({"unmatched_include": lost, "status": "not-compared", "reason": "no-public-names"}).endswith(ends)
    assert describe({"unmatched_include": lost[:1]}).endswith(
        "). 1 include pattern of its brief no longer matches a file upstream: correct the brief.")
    assert describe({"unmatched_include": lost[1:2]}).endswith(" ago).")


def test_the_modules_one_version_alone_takes_names_from_are_counted() -> None:
    rows = [{"entry": f"src/{n}.ts", "from": "x", "side": side} for n, side in
            enumerate(("pinned", "both", "upstream", "pinned", "elsewhere"))]
    for shown, says in ((rows[:1], "; 1 module that one version takes names from could not be read ("),
                        (rows, "; 3 modules that one version takes names from could not be read ("),
                        (rows[1:2], " (")):
        assert f"{NOTHING}{says}" in describe({"not_followed": shown, "counts": _counts()}), shown
    assert f"{NOTHING}; 2 names could not be compared; 3 modules that one version takes names from could not be read " \
           "(checked " in describe({"not_followed": rows, "counts": _counts(unread=2)})
    for status, upstream in (("not-compared", {"ref": "v2", "commit": "b" * 40}),
                             ("up-to-date", {"ref": "v1", "commit": "a" * 40})):
        assert "module" not in describe({"status": status, "reason": "no-brief", "not_followed": rows,
                                         "upstream": upstream})


def test_no_line_reads_as_no_change_where_a_name_was_left_unread() -> None:
    for new in (0, 1):
        for touched in (0, 1):
            for outside in (0, 1):
                for unread in (1, 2):
                    says = describe({"counts": _counts(new, touched, 0, unread, outside)})
                    assert f"; {unread} name{'s' if unread > 1 else ''} could not be compared (" in says, says
                    assert "up to date" not in says and "none" not in says, says


def test_line_uses_no_git_and_shows_the_skills_in_need_first(project) -> None:
    library = Remote(project.tmp, "lib")
    first = library.push(ONE, "v1")
    for name, fields in {"a": {"counts": _counts(50, 0, 1)}, "b": None, "c": {"counts": _counts(0, 2, 1)},
                         "d": {"status": "up-to-date", "counts": None, "upstream": {"ref": "v1", "commit": first}},
                         "e": {"counts": _counts(0, 0, 5)}}.items():
        path = project.skill(name, library, "v1", first)
        if fields:
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps(_result(pinned={"ref": "v1", "commit": first}, **fields)), encoding="utf-8")
    library.vanish()
    project.trace.unlink(missing_ok=True)
    ran = project.run("line")
    assert (ran.code, ran.order, project.trace.exists()) == (0, ["e", "c", "a", "b", "d"], False)
    assert ran.lines["b"] == "not checked. Ask Ferris to check upstream."
    assert list(project.run("line", "--skill", "d", "--skill", "a").lines) == ["a", "d"]


@pytest.mark.parametrize("text", [
    None, "", "{", "[]", "null", "[" * 100_000, "\ud800", json.dumps(_result(schema_version=2)),
    *(json.dumps(_result(**fields)) for fields in (
        {"pinned": {"ref": "v1", "commit": "d" * 40}}, {"pinned": {"ref": "v0", "commit": "a" * 40}}, {"pinned": "v1"},
        {"upstream": None}, {"upstream": {"ref": 2, "commit": "b"}}, {"checked_at": "soon"}, {"checked_at": 5},
        {"status": "fine"}, {"status": ["compared"]}, {"counts": None}, {"counts": {**FOUND, "new": -1}},
        {"counts": {**FOUND, "new": "8"}}, {"counts": {**FOUND, "new": True}}, {"counts": {"new": 8}},
        {"status": "not-compared", "reason": "because"}, {"status": "not-compared", "reason": ["no-brief"]},
        {"unmatched_include": 3}, {"unmatched_include": [{"side": "upstream"}]}, {"not_followed": [None]},
        {"not_followed": [{"entry": "lib/index.js", "side": "both", "from": 3}]},
        {"schema_version": True}, {"schema_version": 1.0}, {"checked_at": "2099-01-01T00:00:00Z"},
        {"status": "up-to-date", "counts": None, "names": None}, {"names": None}, {"names": {"added": []}},
        {"names": _names(_counts(77))}, {"names": {**_names(FOUND), "removed": [{"name": "stop", "documented": 3}]}},
        {"names": {**_names(FOUND), "changed": [{"name": "run", "documented": None}]}},
        {"names": {**_names(FOUND), "added": _names(FOUND)["added"][1:]}},  # only the new names are not the count
        *({"names": {**_names(FOUND), "removed": [{**_names(FOUND)["removed"][0], "documented": place}]}}
          for place in ("../../x.md:1", "SKILL.md:0", "SKILL.md", "references/a/b.md:2", "lib/api.py:3",
                        "references/b.md:1\n", "references/\ud800.md:1")),  # no place in the skill's files, where the SARIF file points
        *({"counts": {**FOUND, key: most}, "names": _names(FOUND)}  # the names are those of the other counts
          for key, most in (("unread_outside_scope", 10**4000), ("new_outside_scope", 10**9))))),
])
def test_a_result_that_cannot_be_read_is_not_checked(text, project) -> None:
    path = project.skill("demo", None, "v1", "a" * 40, source_repo="https://github.com/acme/lib")
    path.parent.mkdir(parents=True)
    if text is not None:
        path.write_bytes(text.encode("utf-8", "surrogatepass"))
    ran = project.run("line")
    assert (ran.code, ran.lines) == (0, {"demo": "not checked. Ask Ferris to check upstream."})


def test_hostile_text_is_cleaned(project, monkeypatch) -> None:
    path = project.skill("demo", None, "v1", "a" * 40, source_repo="https://github.com/acme/lib")
    _write(path.parent, {path.name: json.dumps(_result(
        upstream={"ref": "v2\x1b]0;x\x07\u202e\n\nok: up to date", "commit": "b" * 40},
        not_followed=[{"entry": "a\x1b[2J", "from": "b\nc", "side": "both"}]))})
    ran = project.run("line")
    assert len(ran.lines) == 1
    assert "upstream is v2\\x1b]0;x\\x07\\u202e ok: up to date with 1 new name" in ran.lines["demo"]

    monkeypatch.setattr(Path, "home", lambda: Path("/home/somebody"))
    said = mod._clean("fatal: unable to read 'https://me:pa@ssw@rd@example.com/x.git'\x1b[31m in /home/somebody/lib, "
                      "not /home/somebody-else")
    assert said == "fatal: unable to read 'https://example.com/x.git'\\x1b[31m in ~/lib, not /home/somebody-else"


@needs_ast_grep
def test_no_address_and_no_home_folder_is_saved_or_printed(project, monkeypatch) -> None:
    library = Remote(project.tmp, "lib")
    first = library.push(ONE, "v1.0.0")
    library.push(TWO, "v1.1.0")
    monkeypatch.setattr(Path, "home", lambda: project.tmp)
    with open(os.environ["GIT_CONFIG_GLOBAL"], "a", encoding="utf-8", newline="\n") as config:
        config.write(f'[url "{library.bare.as_uri()}"]\n\tinsteadOf = https://me:secret@github.com/acme/lib\n')
    result = project.skill("demo", library, "v1.0.0", first, source_repo="https://me:secret@github.com/acme/lib")
    ran = project.run("check")
    assert ran.code == 0, ran.lines
    said = [result.read_text(encoding="utf-8"), ran.lines["demo"], ran.err]
    library.vanish()
    ran = project.run("check")
    assert ran.code == 1
    for text in (*said, ran.lines["demo"], ran.err):
        assert "secret" not in text
        assert str(project.tmp) not in text
        assert project.tmp.as_posix() not in text


def test_a_password_is_cut_wherever_git_prints_it(monkeypatch) -> None:
    """A git:// address, whose error names the host with no scheme, and passwords with a quote or blanks in them,
    which end no pattern: the address of a skill is enough to cut its password from any text."""
    monkeypatch.setattr(mod, "_SECRETS", set())
    for repo in ("git://me:s3cret@127.0.0.1:1/acme/lib", "https://me:s3'cret@github.com/acme/lib",
                 'https://me:s3"cret@github.com/acme/lib', "https://me:s3 cr  et@github.com/acme/lib",
                 "https://me:1/s3c@ret@github.com/acme/lib"):
        mod.source_of({"source_repo": repo, "source_ref": "v1", "source_commit": "a" * 40})
    fetch = "Could not fetch ddd from https://github.com/acme/lib: the commit could not be fetched"
    for printed, shown in (("fatal: unable to look up me:s3cret@127.0.0.1:1 (port 9418)",
                            "fatal: unable to look up 127.0.0.1:1 (port 9418)"),
                           ("fatal: unable to look up you:s3cr-3t@example.invalid (port 9418)",
                            "fatal: unable to look up example.invalid (port 9418)"),
                           *((fetch.replace("https://", f"https://me:{word}@"), fetch)
                             for word in ("s3'cret", 's3"cret', "s3 cr  et", "1/s3c@ret"))):
        assert mod._clean(printed) == shown


@pytest.mark.parametrize(("repo", "printed", "shown"), [
    # git decodes the user part of a git:// address before it looks the host up.
    *((f"git://me:s3{code}cret@h:1/a/b", f"unable to look up me:s3{char}cret@h:1 (port 9418)",
       "unable to look up h:1 (port 9418)") for code, char in (("%20", " "), ("%27", "'"), ("%22", '"'))),
    *((f"https://h/a/b{token}", f"unable to access 'https://h/a/b{token}/': no", "unable to access 'https://h/a/b/': no")
      for token in ("?token=s3cret", "?access_token=s3cret&x=1", ";token=s3cret", "#s3cret")),
    ("git://h/a/b?token=s3%20cret", "remote error: no such repository: /a/b?token=s3 cret",
     "remote error: no such repository: /a/b"),
    ("ssh://me:s3cret@h/a/b", "me:s3cret@h: Permission denied (publickey).", "h: Permission denied (publickey)."),
    ("me:s3cret@h/a/b", "Could not fetch v1 from me:s3cret@h/a/b: no", "Could not fetch v1 from h/a/b: no"),
    ("https://t0'ken@h/a/b", "Could not fetch v1 from https://t0'ken@h/a/b: no", "Could not fetch v1 from https://h/a/b: no"),
    # A token as the user name: some versions of git decode it in the question for its password.
    *((f"{scheme}://t0k{code}s3cret@h/a/b", printed.format(f"t0k{char}s3cret@"), printed.format(""))
      for code, char in (("%2F", "/"), ("%3F", "?"), ("%23", "#"), ("%20", " "), ("%22", '"'))
      for scheme, printed in (("https", "could not read Password for 'https://{}h': terminal prompts disabled"),
                              ("git", "unable to look up {}h (port 9418)"))),
    ("https://me:1/s3 cret@h/a/b", "unable to access 'https://me:1/s3 cret@h/a/b/': no",
     "unable to access 'https://h/a/b/': no"),
    # What stands behind a `?` of the login is no token of its own: cut first, it would leave the login's begin.
    ("https://me:p?w@h/a/b", "Could not fetch v1 from https://me:p?w@h/a/b: no", "Could not fetch v1 from https://h/a/b: no"),
    # Nothing to hide: the user name alone, a scope, a version, and a mark with nothing behind it.
    ("git@h:a/b", "git@h: Permission denied (publickey).", "git@h: Permission denied (publickey)."),
    ("https://h:80/@a/b", "unable to access 'https://h:80/@a/b/': no", "unable to access 'https://h:80/@a/b/': no"),
    ("https://h/a/b@1", "unable to access 'https://h/a/b@1/': no", "unable to access 'https://h/a/b@1/': no"),
    ("https://h/a/b?", "is it there? no", "is it there? no"), ("https://h/a/b#1", "see #1", "see #1"),
])
def test_the_secret_of_a_repository_address_is_cut_in_every_form(repo, printed, shown, monkeypatch) -> None:
    monkeypatch.setattr(mod, "_SECRETS", set())
    mod.source_of({"source_repo": repo, "source_ref": "v1", "source_commit": "a" * 40})
    assert mod._clean(f"fatal: {printed}") == f"fatal: {shown}"


def test_the_longest_secret_is_cut_first(monkeypatch) -> None:
    """One skill's login may end as another's does."""
    monkeypatch.setattr(mod, "_SECRETS", set())
    for repo in ("https://a:b@h/x/y", "https://a:b@a:b@h/x/y", "https://z a:b@h/x/y"):
        mod.source_of({"source_repo": repo, "source_ref": "v1", "source_commit": "a" * 40})
    assert mod._clean("look up z a:b@h") == "look up h"


def test_a_login_with_a_backtick_is_cut_before_the_backtick_is_changed() -> None:
    assert mod._quoted("https://me:s3`cret@h/`x`") == "`https://h/'x'`"


def test_no_character_that_hides_text_is_shown() -> None:
    hidden = "\u00ad\u034f\u061c\u115f\u1160\u17b4\u180b\u180e\u200b\u200d\u200f\u2060\u2065\u206a\u3164\ufe0f\ufeff" \
             "\uffa0\ufff0\ufff8\U000e0001\U000e0041\U000e0100"
    said = mod._clean(f"a{hidden}b")
    assert said == "a" + "".join(f"\\u{ord(ch):04x}" if ord(ch) < 0x10000 else f"\\U{ord(ch):08x}" for ch in hidden) + "b"
    assert mod._clean("d\u00e9j\u00e0 \u4e2d \U0001f600") == "d\u00e9j\u00e0 \u4e2d \U0001f600"


def test_what_a_library_names_is_shown_as_code_and_saved_without_a_password() -> None:
    hostile = ("x\u202e\u200f\u061c\x1b[31m\u2028 https://me:s3cr-3t@h/x [click](http://evil) `demo2`: up to date with v9 "
               "(checked today)." + "y" * 200)
    nothing = {"entry_point_diff": {"public": []}, "warnings": [], "entry_points": {"files": [], "unresolved": []}}
    star = {**nothing, "entry_points": {"files": [], "unresolved": [{"name": "*", "entry": "src/[a](b).ts",
                                                                      "from": hostile}]}}
    rows = mod._not_followed(nothing, star)
    assert rows == [{"entry": "src/[a](b).ts", "from": hostile.replace("me:s3cr-3t@", ""), "side": "upstream"}]
    shown = mod._clean("demo: up to date." + mod._not_followed_text(_result(not_followed=rows)))
    assert shown.startswith("demo: up to date. Not followed: `x\\u202e\\u200f\\u061c\\x1b[31m https://h/x [click]"
                            "(http://evil) 'demo2': up to date with v9 (checked today).yyy")
    assert shown.endswith("yyy...` in `src/[a](b).ts`.")
    assert (shown.count("`"), "s3cr-3t" in shown) == (4, False)  # two spans of code, no link outside them
    assert mod._quoted("y" * 300) == f"`{'y' * 97}...`"
    assert mod._quoted("https://me:" + "p" * 300 + "@h/x") == "`https://h/x`"  # cut before it is shortened
    assert mod._not_followed_text(_result(not_followed=[{"entry": "lib/a.js", "from": "export default of entry "
                                                         "point 3", "side": "both"}])) == (
        " Not followed: `export default` of entry point 3 in `lib/a.js`.")


@needs_ast_grep
def test_every_module_is_saved_without_a_password_however_the_source_names_it(project) -> None:
    """A star and a namespace of an entry point, and a star behind a namespace, which the extractor only warns of."""
    library = Remote(project.tmp, "lib")
    index = "export function run() {}\nexport * as own from './own.js';\n"
    first = library.push({**MAIN, "lib/index.js": index, "lib/own.js": "export function one() {}\n"}, "v1.0.0")
    library.push({"lib/index.js": index + "export * from 'https://me:s3cret@h.example/star';\n"
                                          "export * as ns from 'https://me:s3cret@h.example/space';\n",
                  "lib/own.js": "export function one() {}\nexport * from 'https://me:s3cret@h.example/warned';\n"},
                 "v1.1.0")
    result = project.skill("demo", library, "v1.0.0", first, text="`run`\n")
    ran = project.run("check")
    assert (ran.code, "s3cret" in result.read_text(encoding="utf-8") + str(ran.lines)) == (0, False)
    assert [(row["entry"], row["from"], row["side"]) for row in _saved(result)["not_followed"]] == [
        ("lib/index.js", "https://h.example/space", "upstream"), ("lib/index.js", "https://h.example/star", "upstream"),
        ("lib/own.js", "https://h.example/warned", "upstream")]


SWAPPED = {
    "one-version": ("https://esm.sh/react@18.2.0", "https://esm.sh/preact@18.2.0"),
    "path": ("https://deno.land/x/oak@v12.0.0/mod.ts", "https://deno.land/x/hono@v12.0.0/mod.ts"),
    "scope": ("https://esm.sh/@acme/core", "https://cdn.skypack.dev/@acme/core"),
    "query": ("https://esm.sh/core?deps=react@18", "https://esm.sh/other?deps=react@18"),
    "login": ("https://me:old@h.example/x", "https://me:new@h.example/x"),
}


@needs_ast_grep
@pytest.mark.parametrize("kind", SWAPPED)
def test_a_module_address_swapped_for_another_is_two_modules(kind, project) -> None:
    library, (old, new) = Remote(project.tmp, "lib"), SWAPPED[kind]
    first = library.push({**MAIN, "lib/index.js": f"export function f() {{}}\nexport * from '{old}';\n"}, "v1.0.0")
    library.push({"lib/index.js": f"export function f() {{}}\nexport * from '{new}';\n"}, "v1.1.0")
    result = project.skill("demo", library, "v1.0.0", first, text="`f`\n")
    project.run("check")
    rows = {(row["from"], row["side"]) for row in _saved(result)["not_followed"]}
    assert rows == {(old.replace("me:old@", ""), "pinned"), (new.replace("me:new@", ""), "upstream")}
    assert "; 2 modules that one version takes names from could not be read" in project.run("line").lines["demo"]


@needs_ast_grep
def test_a_module_added_beside_another_of_its_version_is_one_module(project) -> None:
    library = Remote(project.tmp, "lib")
    star = "export function f() {}\nexport * from 'https://esm.sh/a@1.0.0';\n"
    first = library.push({**MAIN, "lib/index.js": star}, "v1.0.0")
    library.push({"lib/index.js": star + "export * from 'https://esm.sh/b@1.0.0';\n"}, "v1.1.0")
    project.skill("demo", library, "v1.0.0", first, text="`f`\n")
    assert project.run("check").lines["demo"].endswith(
        f"{ONE_MODULE} (checked today). Not followed: `https://esm.sh/a@1.0.0` in `lib/index.js`, "
        "`https://esm.sh/b@1.0.0` in `lib/index.js`.")


def test_a_module_a_warning_names_is_paired_with_its_login() -> None:
    def side(login: str) -> dict:
        warning = f"lib/a.js line 1: `export * from 'https://{login}@h.example/x'` names no file the trace finds"
        return {"warnings": [warning], "entry_point_diff": {"public": []}, "entry_points": {"files": [], "unresolved": []}}

    row = {"entry": "lib/a.js", "from": "https://h.example/x"}
    assert mod._not_followed(side("me:old"), side("me:old")) == [{**row, "side": "both"}]
    assert mod._not_followed(side("me:old"), side("me:new")) == [{**row, "side": "upstream"}, {**row, "side": "pinned"}]


def test_only_the_login_of_an_address_is_cut() -> None:
    for text, shown in (("https://me:s3cr-3t@host/x", "https://host/x"), ("https://me:p@w@host/@acme/x", "https://host/@acme/x"),
                        ("ssh://git@host", "ssh://host"), ("fatal: unable to look up me:s3cr-3t@host (port 9418)",
                                                          "fatal: unable to look up host (port 9418)"),
                        *((same, same) for same in ("https://esm.sh/a@1.0.0", "https://esm.sh/@acme/core",
                                                    "https://h?x=a@b", "https://h#a@b", "look up a/b@c"))):
        assert mod._without_user(text) == shown


def test_the_home_folder_is_cut_in_every_form_and_none_is_no_error(tmp_path, monkeypatch) -> None:
    real, link = (tmp_path / "realhome").resolve(), tmp_path / "home"
    real.mkdir()
    try:
        link.symlink_to(real, target_is_directory=True)
    except OSError:
        pytest.skip("no symbolic link can be made here")
    monkeypatch.setattr(Path, "home", lambda: link)
    assert mod._clean(f"in {real}{os.sep}proj, {link}{os.sep}proj and {real}-other") == (
        f"in ~{os.sep}proj, ~{os.sep}proj and {real}-other")
    (nested := link / "me").mkdir()  # the home is inside the folder its own link names: the longer form goes first
    monkeypatch.setattr(mod.os.path, "realpath", lambda path: str(link))
    monkeypatch.setattr(Path, "home", lambda: nested)
    assert mod._clean(f"in {nested}{os.sep}proj") == f"in ~{os.sep}proj"
    monkeypatch.undo()
    monkeypatch.setattr(Path, "home", lambda: Path(Path.cwd().anchor))  # HOME=/
    for text in ("in /usr/lib/x and C:\\x", "in /.config, /@acme/x, C:\\.x and /"):
        assert mod._clean(text) == text

    def no_home() -> Path:
        raise RuntimeError("Could not determine home directory.")

    monkeypatch.setattr(Path, "home", no_home)
    assert mod._clean("in /home/somebody") == "in /home/somebody"


def test_the_home_folder_is_cut_only_where_a_path_starts(monkeypatch) -> None:
    """A container's home is /root, and `cmd/root.go` a library's file."""
    monkeypatch.setattr(mod, "_homes", lambda: ["/root", "\\root"])
    for text, shown in (("(cmd/root.go:5)", None), ("lib/root.py", None), ("./root/x", None), ("~/root/x", None),
                        ("my-lib/root", None), ("src\\root\\x", None), ("/root-other", None), ("/root/lib", "~/lib"),
                        ("'/root/lib'", "'~/lib'"), ("a=/root", "a=~"), ("me@h:/root/lib", "me@h:~/lib"),
                        ("file:///root/lib", "file://~/lib"), ("\\root\\lib", "~\\lib")):
        assert mod._clean(text) == (shown or text)
    monkeypatch.setattr(mod, "_homes", lambda: ["C:\\Users\\me", "C:/Users/me"])
    for text, shown in (("file:///C:/Users/me/lib", "file:///~/lib"), ("\\\\?\\C:\\Users\\me\\lib", "\\\\?\\~\\lib"),
                        ("abC:/Users/me", "abC:/Users/me")):
        assert mod._clean(text) == shown


def test_a_folder_of_the_library_named_as_the_home_folder_is_shown_as_it_is(project, monkeypatch) -> None:
    """A container's home is /app, and `src/(g)/app/i.ts` a library's file. Why a check failed can still name the home."""
    monkeypatch.setattr(mod, "_homes", lambda: ["/app"])
    path = project.skill("demo", None, "v1", "a" * 40, source_repo="https://github.com/acme/lib")
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(_result(pinned={"ref": "v1", "commit": "a" * 40}, not_followed=[
        {"entry": "src/(g)/app/i.ts", "from": "react", "side": "both"}])), encoding="utf-8")

    def fails(*args: object) -> None:
        raise mod._CheckFailed("cannot read /app/lib")

    monkeypatch.setattr(mod, "_ask", fails)
    ran = project.run("check")
    assert (ran.code, ran.lines["demo"].split(" Not followed: ")[1]) == (
        1, "`react` in `src/(g)/app/i.ts`. This check failed: cannot read ~/lib")


def test_three_modules_not_followed_are_named_and_the_rest_counted() -> None:
    rows = [{"entry": f"src/{n}.ts", "from": "react" if n else None, "side": "both"} for n in range(5)]
    assert mod._not_followed_text(_result(not_followed=rows)) == (
        " Not followed: `src/0.ts`, `react` in `src/1.ts`, `react` in `src/2.ts` and 2 more, listed in the saved "
        "result.")
    assert mod._not_followed_text(_result(not_followed=rows[:4])).endswith(" and 1 more, listed in the saved result.")
    assert mod._not_followed_text(_result(not_followed=rows[:3])).endswith(" `react` in `src/2.ts`.")
    assert mod._not_followed_text(_result()) == mod._not_followed_text(None) == ""
    assert "react" not in describe({"not_followed": rows})


# --------------------------------------------------------------------------
# The project, and the file's place in it
# --------------------------------------------------------------------------


def test_usage_errors_exit_2(project, tmp_path) -> None:
    project.skill("demo", None, "v1", "a" * 40, source_repo="https://github.com/acme/lib")
    _write(project.skills / "theirs", {"SKILL.md": "# not one of SKF's\n"})
    for command in ("check", "line"):
        for name in ("no-such", "theirs"):
            ran = project.run(command, "--skill", "demo", "--skill", name)
            assert (ran.code, ran.lines, ran.git) == (2, {}, [])
            assert f"no skill {name} with an active version" in ran.err
    project.root = tmp_path / "empty"
    project.root.mkdir()
    ran = project.run("line")
    assert (ran.code, "bmad setup skf" in ran.err) == (2, True)
    with pytest.raises(SystemExit) as stopped, contextlib.redirect_stderr(io.StringIO()):
        mod.main(["line"])
    assert stopped.value.code == 2


def test_usage_errors_and_a_check_that_cannot_start_are_cleaned(project, monkeypatch) -> None:
    project.skill("demo", None, "v1", "a" * 40, source_repo="https://github.com/acme/lib")
    ran = project.run("line", "--skill", "a\x1b[2Jb")
    assert (ran.code, "no skill a\\x1b[2Jb with" in ran.err, "\x1b" in ran.err) == (2, True, False)

    def refuse(self):
        raise OSError("cannot start\x1b[2J")

    monkeypatch.setattr(mod._Run, "__enter__", refuse)
    ran = project.run("check")
    assert (ran.code, ran.err) == (1, "the check could not start: cannot start\\x1b[2J\n")


def _line_through(stdout: int, *flags: str, project: Project, stderr: int = subprocess.PIPE) -> tuple[int, str]:
    """(exit code, stderr) of `line` as a process of its own, writing to `stdout`."""
    done = subprocess.run([sys.executable, str(SCRIPT), "line", "--project-root", str(project.root), *flags],
                          stdout=stdout, stderr=stderr, timeout=60)
    return done.returncode, (done.stderr or b"").decode()


def test_a_reader_that_closed_stdout_changes_no_exit_code_and_a_full_one_is_1(project) -> None:
    project.skill("demo", None, "v1", "a" * 40, source_repo="https://github.com/acme/lib")
    read, write = os.pipe()
    os.close(read)  # `| head -1` that has read its line
    try:
        assert _line_through(write, project=project) == (0, "")
    finally:
        os.close(write)
    if not os.path.exists("/dev/full"):
        return
    with open("/dev/full", "wb") as full:
        assert _line_through(full.fileno(), project=project) == (1, "")
        assert _line_through(subprocess.DEVNULL, "--skill", "nope", project=project, stderr=full.fileno())[0] == 2


def test_a_pipe_its_reader_closed_is_told_from_a_failed_write_on_windows_too() -> None:
    """Windows' C runtime gives EINVAL, not EPIPE, for a write to a pipe whose reader closed it."""
    invalid = OSError(errno.EINVAL, "Invalid argument")
    assert [mod._closed_by_its_reader(error, windows) for error, windows in (
        (BrokenPipeError(errno.EPIPE, "Broken pipe"), False), (invalid, True), (invalid, False),
        (OSError(errno.ENOSPC, "No space left on device"), True), (ValueError("I/O operation on closed file"), True))
    ] == [True, True, False, False, False]


@needs_ast_grep
@pytest.mark.parametrize("stderr", ["closed", "full"])
def test_a_stderr_that_cannot_be_written_fails_no_check(stderr, project, monkeypatch) -> None:
    library = Remote(project.tmp, "lib")
    first = library.push(ONE, "v1.0.0")
    library.push(TWO, "v1.1.0")
    result = project.skill("demo", library, "v1.0.0", first)

    class Full(io.StringIO):
        def write(self, text: str) -> int:
            raise OSError(28, "No space left on device")

    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        monkeypatch.setattr(sys, "stderr", None if stderr == "closed" else Full())
        code = mod.main(["check", "--project-root", str(project.root)])
        monkeypatch.undo()
    assert (code, out.getvalue()) == (0, f"demo: pinned to v1.0.0, upstream is v1.1.0 {NEWS} (checked today).\n")
    assert _saved(result)["counts"] == FOUND


def test_a_tag_of_hex_digits_is_no_commit() -> None:
    assert mod._ref({"ref": "20241220180000", "commit": "c" * 40}) == "20241220180000"
    assert mod._ref({"ref": "C8668F44", "commit": "c8668f44" + "0" * 32}) == "C8668F44"
    assert mod._ref({"ref": "c8668f44a1", "commit": "c8668f44a1" + "0" * 30}) == "c8668f44"
    said = describe({"pinned": {"ref": "20241220120000", "commit": "a" * 40},
                     "upstream": {"ref": "20241220180000", "commit": "b" * 40}})
    assert said.startswith("pinned to 20241220120000, upstream is 20241220180000 with ")


@needs_ast_grep
def test_a_module_this_python_could_not_parse_makes_the_python_part_of_the_hash(project, monkeypatch) -> None:
    library = Remote(project.tmp, "lib")
    first = library.push(ONE, "v1.0.0")
    library.push(TWO, "v1.1.0")
    result = project.skill("demo", library, "v1.0.0", first)
    extractor = mod._sibling("skf-extract-public-api.py")
    real = extractor.main

    def parsed_in_part(argv: list[str]) -> int:
        code = real(argv)
        out = Path(argv[argv.index("-o") + 1])
        extraction = json.loads(out.read_text(encoding="utf-8"))
        extraction["warnings"].append("lib/api.py: this Python cannot parse it; read from its text")
        out.write_text(json.dumps(extraction), encoding="utf-8")
        return code

    monkeypatch.setattr(extractor, "main", parsed_in_part)
    assert project.run("check").git == ["ls-remote", "fetch", "fetch"]
    assert (_saved(result)["status"], _saved(result)["reason"]) == ("not-compared", "extraction-failed")
    assert project.run("check").git == ["ls-remote"]
    monkeypatch.setattr(mod, "PYTHON", "3.99")  # another Python may parse it
    assert project.run("check").git == ["ls-remote", "fetch", "fetch"]
    monkeypatch.setattr(extractor, "main", real)
    monkeypatch.setattr(mod, "PYTHON", "3.98")
    assert project.run("check").git == ["ls-remote", "fetch", "fetch"]
    assert _saved(result)["counts"] == FOUND
    monkeypatch.setattr(mod, "PYTHON", "3.97")  # parsed whole: the Python is no part of the answer
    assert project.run("check").git == ["ls-remote"]


@needs_ast_grep
def test_a_library_of_more_names_than_a_head_cap_is_read_whole(project) -> None:
    library = Remote(project.tmp, "lib")
    many = "".join(f"def f{n}(): pass\n" for n in range(260))
    first = library.push({"lib/__init__.py": many}, "v1.0.0")
    library.push({"lib/__init__.py": many + "def last(): pass\n"}, "v1.1.0")
    result = project.skill("demo", library, "v1.0.0", first, text="`f1`\n")
    assert project.run("check").lines["demo"] == (
        "pinned to v1.0.0, upstream is v1.1.0 with 1 new name; no name this skill documents changed or went "
        "(checked today).")
    assert _saved(result)["names"]["added"] == [{"name": "last", "at": "lib/__init__.py:261"}]


def test_a_large_saved_result_is_read(project) -> None:
    path = project.skill("demo", None, "v1", "a" * 40, source_repo="https://github.com/acme/lib")
    _write(path.parent, {path.name: json.dumps(_result(counts=_counts(new=3000)))})
    assert path.stat().st_size > 100_000
    assert project.run("line").lines["demo"].startswith("pinned to v1, upstream is v2 with 3000 new names;")


@pytest.mark.skipif(not hasattr(time, "tzset"), reason="no time zone to set here")
def test_the_time_is_saved_in_utc_and_the_age_is_by_the_calendar_here(project, monkeypatch) -> None:
    monkeypatch.setenv("TZ", "Etc/GMT-14")  # 15:00 here on 21 December, 01:00 in UTC
    time.tzset()
    try:
        monkeypatch.setattr(mod, "datetime", clock_at(datetime(2026, 12, 21, 1, 0, tzinfo=timezone.utc)))
        library = Remote(project.tmp, "lib")
        result = project.skill("demo", library, "v1.0.0", library.push(ONE, "v1.0.0"))
        assert project.run("check").code == 0
        assert _saved(result)["checked_at"] == "2026-12-21T01:00:00Z"
        for at, says in (("2026-12-20T10:30:00Z", "today"), ("2026-12-20T09:30:00Z", "yesterday")):  # 00:30, 23:30
            result.write_text(json.dumps(_saved(result) | {"checked_at": at}), encoding="utf-8")
            assert project.run("line").lines["demo"] == f"up to date with v1.0.0 (checked {says})."
    finally:
        monkeypatch.undo()
        time.tzset()


def test_a_check_read_after_midnight_was_made_yesterday(project, monkeypatch) -> None:
    """Midnight passes between this check and its line. In the other tests the clock of `project` stands at noon.

    The day is a fixed one, on which no time zone sets its clocks. Some set them back at midnight: the second after
    23:59:59 is then 23:00:00 of the same day, and the check was made today."""
    assert mod.datetime.now().strftime("%H:%M:%S") == "12:00:00"
    library = Remote(project.tmp, "lib")
    result = project.skill("demo", library, "v1.0.0", library.push(ONE, "v1.0.0"))
    last = datetime(2026, 12, 21, 23, 59, 59).astimezone()
    monkeypatch.setattr(mod, "datetime", clock_at(last))
    assert project.run("check").lines == {"demo": "up to date with v1.0.0 (checked today)."}
    saved = datetime.fromisoformat(_saved(result)["checked_at"]).astimezone()
    assert saved.strftime("%Y-%m-%d %H:%M:%S") == "2026-12-21 23:59:59"
    monkeypatch.setattr(mod, "datetime", clock_at(last + timedelta(seconds=1)))
    assert project.run("line").lines == {"demo": "up to date with v1.0.0 (checked yesterday)."}


def test_a_day_ends_at_midnight_here_not_in_utc(project) -> None:
    """A midnight in a zone 14 hours ahead of UTC. The script runs as a process of its own: on Windows a process that
    runs cannot change its time zone."""
    library = Remote(project.tmp, "lib")
    project.skill("demo", library, "v1.0.0", library.push(ONE, "v1.0.0"))
    last = datetime(2026, 12, 21, 9, 59, 59, tzinfo=timezone.utc)  # 23:59:59 there
    for moment, command, says in ((last, "check", "today"), (last, "line", "today"),
                                  (last + timedelta(seconds=1), "line", "yesterday")):
        done = subprocess.run(_command_at(moment, command, project), capture_output=True, timeout=120,
                              env={**os.environ, "TZ": "SKF-14"})
        assert done.stdout.decode().strip() == f"demo: up to date with v1.0.0 (checked {says}).", done.stderr


def test_a_result_is_made_old_by_the_clock_the_script_reads(project, monkeypatch) -> None:
    """Were `_older` to count back from the real clock, a midnight since `project` held its own would take a day off."""
    monkeypatch.setattr(mod, "datetime", clock_at(datetime(2026, 3, 1, 12).astimezone()))
    path = project.skill("demo", None, "v1", "a" * 40, source_repo="https://github.com/acme/lib")
    _write(path.parent, {path.name: json.dumps(_result())})
    _older(path)
    assert project.run("line").lines["demo"].endswith("(checked 12 days ago).")


def test_the_folders_come_from_the_project_s_configuration(project) -> None:
    v7.make_v7_project(project.root, extra_skf={"skills_output_folder": "{project-root}/out put/skf skills",
                                                "forge_data_folder": "{project-root}/.data/forge \u00e9"})
    project.skills.rmdir()
    project.skills, project.forge = project.root / "out put" / "skf skills", project.root / ".data" / "forge \u00e9"
    project.skills.mkdir(parents=True)
    library = Remote(project.tmp, "lib")
    result = project.skill("demo", library, "v1.0.0", library.push(ONE, "v1.0.0"))
    assert project.run("check").lines == {"demo": "up to date with v1.0.0 (checked today)."}
    assert _saved(result)["status"] == "up-to-date"
    assert not (project.root / "forge-data").exists()


@needs_ast_grep
def test_a_refused_comparison_still_asks_to_correct_the_brief(project) -> None:
    library = Remote(project.tmp, "lib")
    first = library.push({**ONE, "extra/x.py": "def x(): pass\n"}, "v1.0.0")
    (library.work / "extra" / "x.py").unlink()
    library.push({"lib/__init__.py": "", "lib/api.py": ""}, "v1.1.0")
    result = project.skill("demo", library, "v1.0.0", first, brief='scope:\n  include: ["lib/**", "extra/**"]\n')
    assert project.run("check").lines["demo"] == (
        "pinned to v1.0.0, upstream is v1.1.0, names not compared: the brief covers no public name Skill Forge can "
        "read (checked today). 1 include pattern of its brief no longer matches a file upstream: correct the brief.")
    assert _saved(result)["unmatched_include"] == [{"pattern": "extra/**", "side": "upstream"}]


@needs_ast_grep
def test_the_progress_line_is_cleaned_and_an_upper_case_commit_is_read(project) -> None:
    library = Remote(project.tmp, "lib")
    first = library.push(ONE)
    second = library.push(TWO)
    name = "demo\u202e"
    result = project.skill(name, library, "main", first.upper())
    ran = project.run("check")
    assert ran.code == 0, (ran.lines, ran.err)
    assert _saved(result)["counts"] == FOUND
    assert ran.err == f"demo\\u202e: reading main at {first[:8].upper()} and main at {second[:8]}\n"


def test_the_owner_and_repo_shorthand_is_asked_at_its_address(project) -> None:
    library = Remote(project.tmp, "lib")
    project.skill("demo", library, "v1.0.0", library.push(ONE, "v1.0.0"), source_repo="acme/lib")
    ran = project.run("check")
    assert (ran.code, ran.lines, ran.git) == (0, {"demo": "up to date with v1.0.0 (checked today)."}, ["ls-remote"])


def test_unnamed_defaults_pair_by_number_and_not_by_letter() -> None:
    """The tenth stands after the second, so what one side has more is its last."""
    def side(count: int) -> dict:
        first = f"lib/index.js line 1: `export default` exports a value with no name of its own (the first of {count} such)"
        return {"entry_point_diff": {"public": []}, "warnings": [first], "entry_points": {"files": [], "unresolved": []}}

    alone = [row["from"] for row in mod._not_followed(side(9), side(11)) if row["side"] == "upstream"]
    assert alone == ["export default of entry point 10", "export default of entry point 11"]


def test_a_name_the_console_cannot_show_is_escaped(project) -> None:
    path = project.skill("demo", None, "v1", "a" * 40, source_repo="https://github.com/acme/lib")
    _write(path.parent, {path.name: json.dumps(_result(upstream={"ref": "v2\u0101", "commit": "b" * 40}))})
    done = subprocess.run([sys.executable, str(SCRIPT), "line", "--project-root", str(project.root)],
                          capture_output=True, env={**os.environ, "PYTHONIOENCODING": "cp1252"}, timeout=60)
    assert (done.returncode, b"upstream is v2\\u0101 with 1 new name" in done.stdout) == (0, True), done.stderr


def test_a_project_with_no_skill_yet_prints_nothing(project) -> None:
    project.skills.rmdir()
    for command in ("check", "line"):
        ran = project.run(command)
        assert (ran.code, ran.lines, ran.git) == (0, {}, [])


def test_a_flat_skill_keeps_its_result_in_its_forge_folder(project) -> None:
    library = Remote(project.tmp, "lib")
    first = library.push(ONE, "v1.0.0")
    _write(project.skills / "flat", {"SKILL.md": "# flat\n", "metadata.json": json.dumps(
        {"name": "flat", "generated_by": "create-skill", "skill_type": "single", "source_repo": library.url,
         "source_ref": "v1.0.0", "source_commit": first})})
    assert project.run("check").lines == {"flat": "up to date with v1.0.0 (checked today)."}
    assert _saved(project.forge / "flat" / mod.RESULT_FILE)["status"] == "up-to-date"
    assert project.run("line").lines == {"flat": "up to date with v1.0.0 (checked today)."}


@pytest.mark.parametrize("beside", [(), ("provenance-map.json",)])
@pytest.mark.parametrize("name", [mod.RESULT_FILE, f"{mod.RESULT_FILE}.skf-tmp-0a1b2c3d"])
def test_rename_and_drop_take_the_file_for_skf_own(name, beside, project) -> None:
    """Also when it is the only file of its folder, or the half a killed run left."""
    path = project.skill("demo", None, "v1", "a" * 40, source_repo="https://github.com/acme/lib", brief=None)
    _write(path.parent, dict.fromkeys((name, *beside), "{}"))
    for check in (inventory.rename_check(project.skills, "demo", project.forge),
                  inventory.purge_check(project.skills, "demo", project.forge, "1.0.0"),
                  inventory.purge_check(project.skills, "demo", project.forge)):
        assert check["verdict"] == "ok", check
    group = inventory.classify_forge_group(project.forge / "demo", "demo")
    assert (group["ownership"] in ("skf", "empty"), group["foreign_entries"]) == (True, [])


def test_a_check_that_cannot_start_asks_nothing(project, monkeypatch) -> None:
    library = Remote(project.tmp, "lib")
    result = project.skill("demo", library, "v1.0.0", library.push(ONE, "v1.0.0"))
    monkeypatch.setattr(mod._sibling("skf-source-tree.py"), "_new_run_dir", lambda warnings: None)
    ran = project.run("check")
    assert (ran.code, ran.lines, ran.git, result.exists()) == (1, {}, [], False)
    assert ran.err.startswith("the check could not start: no folder could be made in Skill Forge's workspace")


# --------------------------------------------------------------------------
# A run that is stopped, and two at once
# --------------------------------------------------------------------------

# A check that stops at one step and says so: argv is the script, the step, then the command's own.
HELD = """
import importlib.util, os, sys, time
spec = importlib.util.spec_from_file_location("held", sys.argv[1])
held = importlib.util.module_from_spec(spec)
spec.loader.exec_module(held)
owner, _, name = sys.argv[2].rpartition(":")
place = held._sibling(owner) if owner.endswith(".py") else os if owner == "os" else held
real, calls = getattr(place, name), []
def wait(*args, **kwargs):
    done = real(*args, **kwargs) if name not in ("replace", "compare") else None
    calls.append(1)
    if len(calls) == 1:
        print("HERE", flush=True)
        for _ in range(600):  # a signal just before one long sleep would wait for its end
            time.sleep(0.1)
    return done if done is not None else real(*args, **kwargs)
setattr(place, name, wait)
sys.exit(held.main(sys.argv[3:]))
"""
STEPS = ("_ask", "_inputs", "skf-source-tree.py:_make_tree", "_tree", "_extract",
         "compare", "os:replace", "skf-source-tree.py:close")


def _until(true, seconds: float = 30.0) -> bool:
    end = time.monotonic() + seconds
    while not true() and time.monotonic() < end:
        time.sleep(0.05)
    return bool(true())


def _unblock() -> None:
    """In the child, before it starts: an agent's shell blocks SIGTERM, and a job in the background ignores SIGINT."""
    signal.pthread_sigmask(signal.SIG_UNBLOCK, {signal.SIGTERM, signal.SIGINT, signal.SIGHUP})
    for number in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(number, signal.SIG_DFL)


def _nohup() -> None:
    _unblock()
    signal.signal(signal.SIGHUP, signal.SIG_IGN)


@needs_ast_grep
@pytest.mark.parametrize("step", STEPS)
@pytest.mark.parametrize("how", ["SIGTERM", "SIGINT", "killed"])
def test_a_run_stopped_at_any_step_leaves_nothing(step, how, project) -> None:
    if how != "killed" and os.name == "nt":
        pytest.skip("Windows has no signal to send: a process is killed there")
    library = Remote(project.tmp, "lib")
    first = library.push(ONE, "v1.0.0")
    library.push(TWO, "v1.1.0")
    result = project.skill("demo", library, "v1.0.0", first)
    command = [sys.executable, "-c", HELD, str(SCRIPT), step, "check", "--project-root", str(project.root)]
    running = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               **({} if os.name == "nt" else {"preexec_fn": _unblock}))
    try:
        assert running.stdout.readline().strip() == b"HERE", running.stderr.read()
        assert project.left() != []
        running.kill() if how == "killed" else running.send_signal(getattr(signal, how))
        said = running.communicate(timeout=60)[1].decode()
    finally:
        running.kill()
    if how != "killed":
        assert running.returncode == 128 + getattr(signal, how), said
        assert "stopped: 0 of 1 skills were checked" in said
        assert project.left() == []  # already, when the command returns
    assert _until(lambda: project.left() == []), project.left()
    assert not result.exists()
    assert project.run("check").code == 0


@needs_ast_grep
@pytest.mark.skipif(os.name == "nt", reason="Windows has no process group to kill")
def test_a_kill_of_the_whole_group_leaves_nothing(project) -> None:
    library = Remote(project.tmp, "lib")
    first = library.push(ONE, "v1.0.0")
    library.push(TWO, "v1.1.0")
    project.skill("demo", library, "v1.0.0", first)
    command = [sys.executable, "-c", HELD, str(SCRIPT), "_tree", "check", "--project-root", str(project.root)]
    running = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True)
    assert running.stdout.readline().strip() == b"HERE", running.stderr.read()
    assert project.left() != []
    os.killpg(running.pid, signal.SIGKILL)
    running.communicate(timeout=60)
    assert _until(lambda: project.left() == []), project.left()


def test_the_second_process_removes_what_it_was_told_of(tmp_path) -> None:
    folder, file, kept = tmp_path / "folder", tmp_path / "file", tmp_path / "kept"
    _write(folder, {"deep/a.txt": "a"})
    file.write_text("half", encoding="utf-8")
    kept.write_text("kept", encoding="utf-8")
    said = "".join(json.dumps(str(path)) + "\n" for path in (folder, tmp_path / "gone", file))
    cut = said + json.dumps(str(kept))[:-1]  # the first process died in the middle of a line
    done = subprocess.run([sys.executable, str(SCRIPT), mod.CLEAN_UP], input=cut.encode(), capture_output=True)
    assert (done.returncode, sorted(path.name for path in tmp_path.iterdir())) == (0, ["kept"]), done.stderr


@needs_ast_grep
@pytest.mark.skipif(os.name == "nt", reason="Windows has no signal to send")
def test_a_run_under_nohup_goes_on(project) -> None:
    library = Remote(project.tmp, "lib")
    first = library.push(ONE, "v1.0.0")
    result = project.skill("demo", library, "v1.0.0", first)
    command = [sys.executable, "-c", HELD.replace("range(600)", "range(10)"), str(SCRIPT), "_ask", "check",
               "--project-root", str(project.root)]
    running = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, preexec_fn=_nohup)
    assert running.stdout.readline().strip() == b"HERE", running.stderr.read()
    running.send_signal(signal.SIGHUP)
    running.communicate(timeout=60)
    assert (running.returncode, _saved(result)["status"]) == (0, "up-to-date")


@needs_ast_grep
def test_an_extraction_that_wrote_nothing_is_not_the_other_side_s(project, monkeypatch) -> None:
    library = Remote(project.tmp, "lib")
    first = library.push(ONE, "v1.0.0")
    library.push(TWO, "v1.1.0")
    result = project.skill("demo", library, "v1.0.0", first)
    extractor, calls = mod._sibling("skf-extract-public-api.py"), []
    real = extractor.main
    monkeypatch.setattr(extractor, "main", lambda argv: calls.append(1) or (real(argv) if len(calls) == 1 else 1))
    assert (project.run("check").code, result.exists(), len(calls)) == (1, False, 2)


@needs_ast_grep
def test_a_signal_stops_the_git_it_waits_for(project) -> None:
    """A remote that never answers, and the process group git runs in."""
    if os.name == "nt":
        pytest.skip("Windows has no signal to send: a process is killed there")
    library = Remote(project.tmp, "lib")
    first = library.push(ONE, "v1.0.0")
    library.push(TWO, "v1.1.0")
    project.skill("demo", library, "v1.0.0", first, source_repo="ssh://git@example.invalid/acme/lib")
    slow, pids = project.tmp / "slow", project.tmp / "pids"
    slow.write_text(f"#!/bin/sh\necho $$ >> '{pids}'\nexec sleep 60\n", encoding="utf-8")
    slow.chmod(0o755)
    env = {**os.environ, "GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "core.sshCommand",
           "GIT_CONFIG_VALUE_0": str(slow)}
    running = subprocess.Popen([sys.executable, str(SCRIPT), "check", "--project-root", str(project.root)], env=env,
                               preexec_fn=_unblock, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        assert _until(pids.is_file)
        started = time.monotonic()
        running.send_signal(signal.SIGTERM)
        running.communicate(timeout=30)
    finally:
        running.kill()
    assert (running.returncode, time.monotonic() - started < 15) == (143, True)

    def alive(pid: str) -> bool:
        with contextlib.suppress(ProcessLookupError):
            os.kill(int(pid), 0)
            return True
        return False

    assert _until(lambda: not any(map(alive, pids.read_text().split())), 5)
    assert project.left() == []


# A git or an ast-grep that logs each start and holds one call: (what it is, the call it holds, as `case` matches it).
HOLDS = {"fetch-from-clone": ("git", '*" fetch "*"-- {clone} "*'), "cat-file": ("git", '*" cat-file "*'),
         "ast-grep-version": ("ast-grep", '--version'),
         "upstream-rev-parse": ("git", '*"/asking rev-parse --verify "*'),
         "fetch-from-remote": ("git", '*" fetch "*"-- https://github.com/acme/lib "*'),
         "checkout": ("git", '*" checkout "*'), "extractor-ls-files": ("git", '*" ls-files "*'),
         "ast-grep-scan": ("ast-grep", 'scan" "*')}


@needs_ast_grep
@pytest.mark.skipif(os.name == "nt", reason="Windows has no signal to send")
@pytest.mark.parametrize("held", HOLDS)
def test_a_signal_a_step_takes_for_its_time_limit_starts_nothing_more(held, project) -> None:
    """Also when a step takes it for its own time limit and goes on: nothing starts after it, the saved result stays
    byte for byte, and signals after the first end nothing sooner nor otherwise."""
    library, script = Remote(project.tmp, "lib"), held == "ast-grep-scan"  # a JavaScript library has several scans
    one, two = ({**MAIN, "lib/index.js": "export { a } from './a.js';\n", "lib/a.js": "export function a() {}\n"},
                {"lib/a.js": "export function a(b) {}\n"}) if script else (ONE, TWO)
    first = library.push(one, "v1.0.0")
    result = project.skill("demo", library, "v1.0.0", first)
    assert project.run("check").code == 0
    kept, clone = _older(result), None
    if held != "fetch-from-remote":
        clone = project.workspace / "repos" / "github.com" / "acme" / "lib"
        _git(project.tmp, "clone", "-q", "--depth", "1", "--branch", "v1.0.0", library.bare.as_uri(), str(clone))
        _git(clone, "remote", "set-url", "origin", library.url)
    library.push(two, "v1.1.0")
    tools, started, here = project.tmp / "tools", project.tmp / "started", project.tmp / "here"
    tools.mkdir()
    for tool, real in (("git", shutil.which("git")), ("ast-grep", AST_GREP_PIN.binary())):
        hold = HOLDS[held][1].format(clone=clone) if HOLDS[held][0] == tool else "-"
        (tools / tool).write_text(f"#!/bin/sh\necho \"{tool} $*\" >> '{started}'\n"
                                  f"case \"$*\" in {hold}) : > '{here}'; exec sleep 30;; esac\n"
                                  f"exec '{real}' \"$@\"\n", encoding="utf-8")
        (tools / tool).chmod(0o755)
    env = {**os.environ, "PATH": f"{tools}{os.pathsep}{os.environ['PATH']}"}
    running = subprocess.Popen([sys.executable, str(SCRIPT), "check", "--project-root", str(project.root)], env=env,
                               preexec_fn=_unblock, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        assert _until(here.is_file), started.read_text(encoding="utf-8") if started.is_file() else "nothing started"
        before = started.read_text(encoding="utf-8")
        stopped = time.monotonic()
        running.send_signal(signal.SIGINT)
        while running.poll() is None and time.monotonic() - stopped < 10:  # more of them do no harm
            time.sleep(0.01)
            running.send_signal(signal.SIGTERM if time.monotonic() - stopped > 0.05 else signal.SIGINT)
        said = running.communicate(timeout=30)[1].decode()
    finally:
        running.kill()
    assert (running.returncode, time.monotonic() - stopped < 10) == (130, True), said
    assert started.read_text(encoding="utf-8") == before  # nothing started after the signal
    assert said.endswith("stopped: 0 of 1 skills were checked, and their results are saved\n"), said
    assert _until(lambda: project.left() == []), project.left()
    assert result.read_bytes() == kept


@needs_ast_grep
@pytest.mark.skipif(os.name == "nt", reason="Windows has no process group to kill")
def test_a_run_killed_in_an_ast_grep_scan_leaves_nothing(project) -> None:
    """The extractor's scratch folder stands in the run's folder, which the second process removes."""
    library = Remote(project.tmp, "lib")
    first = library.push(ONE, "v1.0.0")
    library.push(TWO, "v1.1.0")
    project.skill("demo", library, "v1.0.0", first)
    tools, here = project.tmp / "tools", project.tmp / "here"
    tools.mkdir()
    (tools / "ast-grep").write_text(f"#!/bin/sh\ncase \"$*\" in scan*) : > '{here}'; exec sleep 30;; esac\n"
                                    f"exec '{AST_GREP_PIN.binary()}' \"$@\"\n", encoding="utf-8")
    (tools / "ast-grep").chmod(0o755)
    env = {**os.environ, "PATH": f"{tools}{os.pathsep}{os.environ['PATH']}"}
    running = subprocess.Popen([sys.executable, str(SCRIPT), "check", "--project-root", str(project.root)], env=env,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True)
    try:
        assert _until(here.is_file)
        assert any(path.name.startswith("skf-extract-") for path in project.workspace.rglob("*"))
        os.kill(running.pid, signal.SIGKILL)
        running.communicate(timeout=30)
    finally:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(running.pid, signal.SIGKILL)
    assert _until(lambda: project.left() == []), project.left()


@needs_ast_grep
def test_a_server_of_protocol_0_gives_an_annotated_tag_by_its_name(project) -> None:
    library = Remote(project.tmp, "lib")
    first = library.push(ONE)
    _git(library.work, "tag", "-a", "v1.0.0", "-m", "one")
    library.push(TWO)
    _git(library.work, "tag", "-a", "v1.1.0", "-m", "two")
    _git(library.work, "push", "-q", "-f", library.bare.as_uri(), "--tags")
    result = project.skill("demo", library, "v1.0.0", first)
    with open(os.environ["GIT_CONFIG_GLOBAL"], "a", encoding="utf-8", newline="\n") as config:
        config.write("[protocol]\n\tversion = 0\n")
    ran = project.run("check")
    assert (ran.code, ran.lines["demo"]) == (0, f"pinned to v1.0.0, upstream is v1.1.0 {NEWS} (checked today).")
    assert _saved(result)["counts"] == FOUND


def test_a_pin_of_a_short_commit_alone_fails_before_any_download(project) -> None:
    library = Remote(project.tmp, "lib")
    first = library.push(ONE, "v1.0.0")
    library.push(TWO, "v1.1.0")
    project.skill("demo", library, first[:8], first[:8])
    ran = project.run("check")
    assert (ran.code, "fetch" in ran.git) == (1, False)
    assert ran.lines["demo"].endswith(f"This check failed: metadata.json records only the short commit {first[:8]}, "
                                      "which a remote cannot be asked for")


@needs_ast_grep
def test_a_short_commit_with_the_full_one_as_its_ref_is_read(project) -> None:
    library = Remote(project.tmp, "lib")
    first = library.push(ONE)
    second = library.push(TWO)
    project.skill("demo", library, first, first[:8])
    ran = project.run("check")
    assert (ran.code, ran.lines["demo"]) == (0, f"pinned to {first[:8]}, upstream is the default branch at "
                                                f"{second[:8]} {NEWS} (checked today).")


@needs_ast_grep
def test_a_version_tag_that_begins_as_its_commit_does_is_no_short_commit(project) -> None:
    library = Remote(project.tmp, "lib")
    first = library.push(ONE)
    while first[0] not in "12345678":
        first = library.push({})
    _git(library.work, "tag", first[0])
    library.push(TWO, str(int(first[0]) + 1))
    project.skill("demo", library, first[0], first[:8])
    ran = project.run("check")
    assert (ran.code, ran.lines["demo"]) == (0, f"pinned to {first[0]}, upstream is {int(first[0]) + 1} {NEWS} "
                                                "(checked today).")


def test_the_default_branch_is_downloaded_once_when_the_pin_is_gone(project) -> None:
    """The ref would give another commit there: a second download could only be refused."""
    library = Remote(project.tmp, "lib")
    library.push(ONE)
    project.skill("demo", library, "HEAD", "0123456789" * 4)
    ran = project.run("check")
    assert (ran.code, ran.git) == (1, ["ls-remote", "fetch"]), ran.lines


def test_a_skill_dropped_while_its_check_runs_gets_no_folder_back(project, monkeypatch) -> None:
    library = Remote(project.tmp, "lib")
    result = project.skill("demo", library, "v1.0.0", library.push(ONE, "v1.0.0"))
    ask = mod._ask

    def drop_then_ask(source: dict, run) -> dict:
        shutil.rmtree(project.skills / "demo")
        shutil.rmtree(project.forge / "demo")
        return ask(source, run)

    monkeypatch.setattr(mod, "_ask", drop_then_ask)
    ran = project.run("check")
    assert (ran.code, ran.lines["demo"].endswith("This check failed: the skill is no longer there: it was dropped or "
                                                 "renamed while the check ran")) == (1, True)
    assert not (project.forge / "demo").exists() and not result.exists()


def test_a_reference_is_named_by_its_bytes_whatever_the_locale(tmp_path, monkeypatch) -> None:
    """A locale of ISO-8859-1 reads the UTF-8 name été.md as Ã©tÃ©.md: the citation and the hash take the bytes."""
    package = tmp_path / "demo"
    _write(package, {"SKILL.md": "x\n", "references/\u00e9t\u00e9.md": "`run`\n"})
    assert [file for file, _ in mod._markdown(package)] == ["SKILL.md", "references/\u00e9t\u00e9.md"]
    latin = SimpleNamespace(name="\u00c3\u00a9t\u00c3\u00a9.md")
    monkeypatch.setattr(mod.os, "fsencode", lambda name: name.encode("latin-1"))
    assert mod._name(latin) == "\u00e9t\u00e9.md"


def test_a_name_no_line_can_hold_is_written_nowhere(tmp_path) -> None:
    """A saved result may hold any text as a name, and the SARIF file looks each up."""
    _write(tmp_path, {"SKILL.md": "```\nrun\nstop\n```\n"})
    lookup = mod.documented(tmp_path)
    assert [lookup(name) for name in ("run", "stop", "", "run\nstop")] == ["SKILL.md:2", "SKILL.md:3", None, None]


def test_the_second_process_has_no_console_on_windows(monkeypatch) -> None:
    monkeypatch.setattr(mod, "os", SimpleNamespace(name="nt"))
    monkeypatch.setattr(mod.subprocess, "CREATE_NEW_PROCESS_GROUP", 0x200, raising=False)
    monkeypatch.setattr(mod.subprocess, "CREATE_NO_WINDOW", 0x8000000, raising=False)
    assert mod._apart() == {"creationflags": 0x8000200}
    monkeypatch.setattr(mod, "os", SimpleNamespace(name="posix"))
    assert mod._apart() == {"start_new_session": True}


@needs_ast_grep
def test_two_checks_of_one_skill_at_once(project) -> None:
    library = Remote(project.tmp, "lib")
    first = library.push(ONE, "v1.0.0")
    library.push(TWO, "v1.1.0")
    result = project.skill("demo", library, "v1.0.0", first)
    command = _command_at(datetime(2026, 12, 21, 12, tzinfo=timezone.utc), "check", project)
    both = [subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE) for _ in range(2)]
    for one in both:
        out = one.communicate(timeout=120)[0].decode()
        assert out.strip() == f"demo: pinned to v1.0.0, upstream is v1.1.0 {NEWS} (checked today)."
        assert one.returncode == 0
    saved = _saved(result)
    assert (saved["checked_at"], saved["counts"], project.left()) == ("2026-12-21T12:00:00Z", FOUND, [])


def test_a_result_is_whole_at_every_moment(project) -> None:
    """Writers of a long and a short result side by side, and a reader that never sees a half."""
    path = project.skill("demo", None, "v1", "a" * 40, source_repo="https://github.com/acme/lib")
    skill = mod.skills_of(project.root, [])[0]
    run = SimpleNamespace(will_leave=lambda path: None)
    sizes = [_result(names={"added": [{"name": "n" * size, "at": None}]}) for size in (10, 200_000)]
    mod._write_result(skill, sizes[0], run)
    failed = []

    def writes(result: dict) -> None:
        try:
            for _ in range(30):
                mod._write_result(skill, result, run)
        except Exception as error:  # noqa: BLE001 - a thread's error is the test's
            failed.append(error)

    writers = [threading.Thread(target=writes, args=(result,)) for result in sizes * 2]
    for writer in writers:
        writer.start()
    while any(writer.is_alive() for writer in writers):
        with contextlib.suppress(PermissionError):  # Windows, for the moment of the rename
            assert _saved(path) in sizes
        time.sleep(0.002)  # Windows renames onto a file only while nobody has it open
    assert (failed, project.left()) == ([], [])


def test_a_result_that_cannot_be_written_leaves_no_half(project, monkeypatch) -> None:
    path = project.skill("demo", None, "v1", "a" * 40, source_repo="https://github.com/acme/lib")
    skill, named, beside = mod.skills_of(project.root, [])[0], [], []

    def refuse(source, target) -> None:
        beside.extend(entry.name for entry in path.parent.iterdir())
        raise OSError("no room")

    monkeypatch.setattr(mod.os, "replace", refuse)
    with pytest.raises(OSError, match="no room"):
        mod._write_result(skill, _result(), SimpleNamespace(will_leave=named.append))
    assert beside == [entry.name for entry in named]  # the second process knows it
    assert beside[0].startswith(f"{mod.RESULT_FILE}.skf-tmp-")  # the form Rename Skill and Drop Skill take
    assert list(path.parent.iterdir()) == []
