# /// script
# requires-python = ">=3.11"
# dependencies = ["pytest>=8.0", "pyyaml>=6.0", "jsonschema>=4.0"]
# ///
"""No raw write of a helper takes a part of its data for the whole.

`os.write` may write fewer bytes than it was given and raise nothing: on a disk with some room, but less than
the file needs, it returns the short count, and only the next write raises ENOSPC. Each helper that writes
through a raw descriptor runs here as its own process, with an `os.write` that does that, and with one that
writes a few bytes at a time.
"""

from __future__ import annotations

import ast
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = REPO_ROOT / "skills" / "bmod-skf" / "scripts"
NO_SPACE = "No space left on device"
URL = "https://github.com/acme/lib"

# Runs a script with another os.write for regular files. With `full`, the write to a file whose name starts with
# NAME takes half of its data (the first WHOLE files of that name are written whole), and no later write finds
# space. With `slow`, a write takes at most 7 bytes. A write is known by the name os.open got, since Python's own
# modules write files of theirs. More words after `full` in MODE: `none`, the write takes nothing; `other`, another
# process adds a line to the file before the helper hears of the full disk; `shorter`, it leaves 3 bytes of the file;
# `kept`, no file can be cut and no folder removed. With or without `full`: `early`, another process adds a line just
# before the helper opens the file to add to it; `close`, a file opened to be added to gives an error as it is closed.
# A helper that never closes such a file ends with exit code 99.
DRIVER = """
import atexit, errno, os, runpy, shutil, stat, sys
mode, name, whole, script = sys.argv[1].split(), sys.argv[2], int(sys.argv[3]), sys.argv[4]
sys.argv = sys.argv[4:]
real_open, real_write, opened, state = os.open, os.write, {}, {"whole": whole, "full": ""}
real_close, added_to = os.close, set()

def open_(path, flags, *args, **kwargs):
    adds = flags & os.O_APPEND and os.path.basename(os.fsdecode(path)).startswith(name)
    if adds and "early" in mode:
        with open(path, "ab") as file:
            file.write(b"\\nsecrets.env\\n")
    fd = real_open(path, flags, *args, **kwargs)
    opened[fd] = os.fsdecode(path)
    if adds:
        added_to.add(fd)
    return fd

def close(fd):
    real_close(fd)
    if fd in added_to:
        added_to.discard(fd)
        if "close" in mode:
            raise OSError(errno.EIO, "Input/output error")

def no_space():
    path, state["full"] = state["full"], "heard"
    if "other" in mode and path != "heard":
        with open(path, "ab") as file:
            file.write(b"\\nsecrets.env\\n")
    if "shorter" in mode and path != "heard":
        with open(path, "r+b") as file:
            file.truncate(3)
    raise OSError(errno.ENOSPC, "No space left on device")

def write(fd, data):
    if not stat.S_ISREG(os.fstat(fd).st_mode):
        return real_write(fd, data)
    if "slow" in mode:
        return real_write(fd, bytes(data[:7]))
    if state["full"]:
        no_space()
    path = opened.pop(fd, "")
    if os.path.basename(path).startswith(name):  # its first write
        if state["whole"] == 0 and "full" in mode:
            state["full"] = path
            if "none" in mode:
                no_space()
        state["whole"] -= 1
    return real_write(fd, bytes(data[: len(data) // 2]) if state["full"] else data)

def refused(*args, **kwargs):
    raise PermissionError(errno.EPERM, "Operation not permitted")

def broken(*args, **kwargs):
    raise TypeError("the removal broke")

os.open, os.write, os.close = open_, write, close
atexit.register(lambda: added_to and os._exit(99))
if "kept" in mode:
    os.ftruncate, shutil.rmtree = refused, broken
runpy.run_path(script, run_name="__main__")
"""


def _git(cwd: Path, *args: str) -> str:
    proc = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-C", str(cwd), *args],
                          capture_output=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL,
                          timeout=120)
    assert proc.returncode == 0, (args, proc.stderr)
    return proc.stdout.strip()


def _put(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))
    return path


def _case(name: str, root: Path) -> SimpleNamespace:
    """The call of helper `name` that replaces a file which is already there: argv, stdin, the file, and the exit
    code and the message of a write that fails."""
    stdin, code, message = "", 2, "atomic write failed"
    if name == "skf-atomic-write.py":
        target = _put(root / "provenance-map.json", '{"old": true}\n')
        argv, stdin = ["write", "--target", str(target)], '{"new": true}\n' * 40
    elif name == "skf-forge-tier-rw.py":
        target = _put(root / "forge-tier.yaml", json.dumps({  # YAML 1.2 reads JSON
            "tools": {"ast_grep": True, "gh_cli": True, "qmd": True, "ccc": True, "ccc_daemon": "healthy",
                      "security_scan": True},
            "tier": "Deep", "tier_detected_at": "2026-04-27T12:00:00+00:00", "ccc_index": {},
            "qmd_collections": [{"name": "a-brief"}, {"name": "b-brief"}]}))
        argv = ["remove-qmd-collection", "--target", str(target), "--name", "a-brief"]
    elif name == "skf-merge-ccc-exclusions.py":
        target = _put(root / ".cocoindex_code" / "settings.yml",
                      "exclude_patterns:\n- '**/node_modules'\ninclude_patterns:\n- '**/*.py'\n")
        argv = ["--project-root", str(root), "--skills-output-folder", "skills", "--forge-data-folder", "forge-data",
                "--index-fresh", "false", "--skip-index", "false", "--no-ccc-init"]
    elif name == "skf-rebuild-managed-sections.py":
        target = _put(root / "CLAUDE.md", "# Mine\n\n<!-- SKF:BEGIN -->\nold\n<!-- SKF:END -->\n\nMy own rules.\n")
        argv, stdin, code = [str(target), "replace"], "new body\n" * 40, 1
    elif name == "skf-rewrite-skill-name.py":
        target = _put(root / "SKILL.md", "---\nname: old-name\ndescription: Use when x.\n---\n# Title\n")
        argv = [str(target), "--kind", "skill-frontmatter", "--old-name", "old-name", "--new-name", "new-name"]
    elif name == "skf-run-lock.py":
        target = _put(root / ".skf-update.lock", json.dumps(
            {"owner": "update-skill:demo:run-a", "acquired_at": "2020-01-01T00:00:00Z",
             "stale_after_minutes": 60, "tool": "skf-run-lock"}) + "\n")
        argv, message = ["acquire", "--lock", str(target), "--owner", "update-skill:demo:run-b"], ""
    else:
        assert name == "skf-write-skill-brief.py", name
        target = _put(root / "skill-brief.yaml", "---\nname: marked\n")
        argv, stdin = ["write", "--target", str(target)], json.dumps({
            "name": "marked", "detected_version": "1.0.0", "source_repo": "https://github.com/markedjs/marked",
            "language": "javascript", "description": "Render Markdown to HTML using the marked library.",
            "forge_tier": "Quick", "created": "2026-05-02", "created_by": "t",
            "scope": {"type": "full-library", "include": ["src/**/*.ts"], "exclude": [], "notes": ""}})
    return SimpleNamespace(argv=argv, stdin=stdin, target=target, code=code, message=message)


ATOMIC = ("skf-atomic-write.py", "skf-forge-tier-rw.py", "skf-merge-ccc-exclusions.py",
          "skf-rebuild-managed-sections.py", "skf-rewrite-skill-name.py", "skf-run-lock.py", "skf-write-skill-brief.py")


def _run(script: str, argv: list[str], stdin: str = "", mode: str = "", name: str = "",
         whole: int = 0) -> subprocess.CompletedProcess:
    driver = ["-c", DRIVER, mode, name, str(whole)] if mode else []
    return subprocess.run([sys.executable, *driver, str(SCRIPTS / script), *argv], input=stdin.encode("utf-8"),
                          capture_output=True, timeout=120)


def _files(folder: Path) -> list[str]:
    return sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file())


@pytest.mark.parametrize("name", ATOMIC)
def test_a_disk_that_fills_mid_write_leaves_the_earlier_file(tmp_path, name):
    case = _case(name, tmp_path / "p")
    before = case.target.read_bytes()
    proc = _run(name, case.argv, case.stdin, "full", case.target.name + ".skf-")
    said = (proc.stdout + proc.stderr).decode("utf-8")
    assert proc.returncode == case.code, said
    assert case.message in said and NO_SPACE in said and '"ok"' not in said
    assert case.target.read_bytes() == before
    assert [f for f in _files(tmp_path / "p") if "tmp" in f] == []


@pytest.mark.parametrize("name", ATOMIC)
def test_a_write_in_small_parts_gives_the_whole_file(tmp_path, name):
    written = []
    for mode in ("", "slow"):
        case = _case(name, tmp_path / (mode or "plain"))
        before = case.target.read_bytes()
        proc = _run(name, case.argv, case.stdin, mode)
        assert proc.returncode == 0, proc.stdout + proc.stderr
        after = case.target.read_bytes()
        assert after != before
        assert [f for f in _files(tmp_path / (mode or "plain")) if "tmp" in f] == []
        written.append(re.sub(rb"\d{4}-\d\d-\d\dT[\d:]+Z", b"<time>", after))
    assert written[0] == written[1]


# ─── the two files that a helper appends to ─────────────────────────────────

USERS_LINES = b"# mine\nscratch/\n*.log"  # no newline at the end
CUT = "may be left cut in the file"


@pytest.fixture(params=["skf-ccc-git-hygiene.py", "skf-seed-sidecar.py"])
def append(request, tmp_path, monkeypatch):
    """A file that holds lines of the user's, and a helper's call that adds its own: git's exclude file in a clone of
    SKF's workspace, and the project's .gitignore. `run` gives the exit code and what the helper says went wrong."""
    script = request.param
    if script == "skf-ccc-git-hygiene.py":
        monkeypatch.setenv("SKF_WORKSPACE", str(tmp_path / "ws"))
        repo = tmp_path / "ws" / "repos" / "h" / "o" / "r"
        repo.mkdir(parents=True)
        _git(repo, "init", "-q")
        file, argv = repo / ".git" / "info" / "exclude", ["workspace", "--repo", str(repo)]
        added = b"# SKF: ccc index folders and the workspace lock stay out of git\n.cocoindex_code/\n/.skf-workspace.lock\n"
        cut = f"; `.cocoindex_code/` and `/.skf-workspace.lock` {CUT}"
        code, said = 0, lambda proc: "".join(json.loads(proc.stdout)["warnings"][:1])
    else:
        file = tmp_path / "p" / ".gitignore"
        argv = ["--sidecar", str(tmp_path / "p" / "_bmad" / "_memory" / "forger-sidecar"), "--project-root", str(tmp_path / "p")]
        added, cut = b"_bmad/_memory/\n", f"; the line `_bmad/_memory/` {CUT}"
        code, said = 1, lambda proc: json.loads(proc.stderr)["message"] if proc.stderr else ""
    file.parent.mkdir(exist_ok=True, parents=True)
    file.write_bytes(USERS_LINES)

    def run(mode: str = "") -> tuple[int, str]:
        proc = _run(script, argv, mode=mode, name=file.name)
        return proc.returncode, said(proc)

    return SimpleNamespace(run=run, file=file, added=b"\n" + added, code=code, cut=cut)


def test_a_file_that_is_added_to_keeps_its_lines_when_the_disk_fills(append):
    """Cut in its middle, the added line can be `_bmad/`, which keeps the whole install out of git."""
    code, said = append.run("full")
    assert code == append.code and str(append.file) in said and NO_SPACE in said and CUT not in said
    assert append.file.read_bytes() == USERS_LINES
    assert append.run() == (0, "")
    assert append.file.read_bytes() == USERS_LINES + append.added


@pytest.mark.parametrize("meanwhile", ["other", "shorter", "kept"])
def test_a_part_that_cannot_be_taken_off_is_named_beside_the_full_disk(append, meanwhile):
    """Another process adds a line, or cuts the file itself, before the helper does; or the file cannot be cut."""
    code, said = append.run(f"full {meanwhile}")
    assert code == append.code and NO_SPACE in said and append.cut in said and "not permitted" not in said
    cut = USERS_LINES + append.added[: len(append.added) // 2]
    left = {"other": cut + b"\nsecrets.env\n", "shorter": cut[:3], "kept": cut}[meanwhile]
    assert append.file.read_bytes() == left


def test_a_line_added_between_the_read_and_the_write_stays(append):
    """What is taken off starts where the helper's own line does, not where the file it read ended."""
    code, said = append.run("full early")
    assert code == append.code and NO_SPACE in said and CUT not in said
    assert append.file.read_bytes() == USERS_LINES + b"\nsecrets.env\n"


@pytest.mark.parametrize("kept", ["", " kept"])
def test_an_error_at_close_does_not_hide_the_full_disk(append, kept):
    code, said = append.run(f"full close{kept}")
    assert code == append.code and NO_SPACE in said and "Input/output" not in said
    assert (append.cut in said) == bool(kept)
    assert append.file.read_bytes() == USERS_LINES + (append.added[: len(append.added) // 2] if kept else b"")


def test_an_error_at_close_after_the_whole_line_is_told(append):
    code, said = append.run("close")
    assert code == append.code and "Input/output error" in said and CUT not in said
    assert append.file.read_bytes() == USERS_LINES + append.added


@pytest.mark.parametrize("append", ["skf-ccc-git-hygiene.py"], indirect=True)
def test_only_a_line_that_was_added_is_named_as_cut(append):
    append.file.write_bytes(b"node_modules/\n.cocoindex_code/\n")
    code, said = append.run("full kept")
    assert (code, NO_SPACE in said) == (append.code, True) and said.endswith(f"; `/.skf-workspace.lock` {CUT}")


def test_a_write_that_took_nothing_leaves_nothing_to_take_off(append):
    code, said = append.run("full none other")
    assert code == append.code and NO_SPACE in said and CUT not in said
    assert append.file.read_bytes() == USERS_LINES + b"\nsecrets.env\n"


def test_a_line_written_in_small_parts_arrives_whole(append):
    assert append.run("slow") == (0, "")
    assert append.file.read_bytes() == USERS_LINES + append.added


@pytest.mark.skipif(sys.platform == "win32", reason="no permission bits")
@pytest.mark.parametrize("append", ["skf-seed-sidecar.py"], indirect=True)
def test_a_gitignore_that_setup_forge_creates_has_the_mode_of_any_new_file(append):
    append.file.unlink()
    before = os.umask(0o002)
    try:
        assert append.run() == (0, "")
    finally:
        os.umask(before)
    assert append.file.read_bytes() == append.added[1:]
    assert append.file.stat().st_mode & 0o777 == 0o666 & ~0o002


# ─── a run's private source tree, whose record is written twice ─────────────


@pytest.fixture
def upstream(tmp_path, monkeypatch):
    """Two tags of a repository that git finds under URL, its clone in SKF's workspace, and the call for a tree."""
    work = tmp_path / "work"
    work.mkdir()
    _git(work, "init", "-q", "-b", "main")
    for tag in ("v1", "v2"):
        _put(work / "core.py", f"VERSION = '{tag}'\n")
        _git(work, "add", "core.py")
        _git(work, "commit", "-q", "-m", tag)
        _git(work, "tag", tag)
    config = f'[url "{work.as_uri()}"]\n\tinsteadOf = {URL}\n'
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(_put(tmp_path / "gitconfig", config)))
    monkeypatch.setenv("SKF_WORKSPACE", str(tmp_path / "ws"))
    (tmp_path / "t").mkdir()
    for var in ("TMPDIR", "TEMP", "TMP"):
        monkeypatch.setenv(var, str(tmp_path / "t"))
    clone = tmp_path / "ws" / "repos" / "github.com" / "acme" / "lib"
    clone.parent.mkdir(parents=True)
    _git(clone.parent, "clone", "-q", "--depth", "1", "--branch", "v1", URL, str(clone))
    argv = ["open", "--source-repo", URL, "--source-root", str(clone), "--source-ref", "v2",
            "--pinned-commit", _git(work, "rev-parse", "v1")]
    return SimpleNamespace(trees=tmp_path / "ws" / "trees", argv=argv)


@pytest.mark.parametrize("command, name, whole", [
    ("open", "run.json", 0), ("open", "changed-files.json", 0), ("open", "run.json", 1),
    ("resolve", "run.json", 0), ("resolve", "run.json", 1),
])
def test_a_source_tree_whose_record_does_not_fit_is_removed(upstream, command, name, whole):
    """The error names no tree, so nobody could close a folder that stayed on the full disk."""
    others = _put(upstream.trees / f"skf-tree-{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}-otherrun" / "run.json", "{}")
    argv = upstream.argv if command == "open" else ["resolve", "--source-repo", URL, "--target-ref", "v2"]
    proc = _run("skf-source-tree.py", argv, mode="full", name=name, whole=whole)
    assert (proc.returncode, proc.stdout) == (1, b""), proc.stderr
    assert NO_SPACE in json.loads(proc.stderr)["message"]
    assert list(upstream.trees.iterdir()) == [others.parent] and others.exists()


def test_a_source_tree_that_cannot_be_removed_hides_no_error(upstream):
    proc = _run("skf-source-tree.py", upstream.argv, mode="full kept", name="changed-files.json")
    assert (proc.returncode, proc.stdout) == (1, b""), proc.stderr
    assert NO_SPACE in json.loads(proc.stderr)["message"]
    assert "the removal broke" not in proc.stderr.decode()
    assert len(list(upstream.trees.iterdir())) == 1


def test_a_source_tree_written_in_small_parts_is_whole(upstream):
    proc = _run("skf-source-tree.py", upstream.argv, mode="slow")
    out = json.loads(proc.stdout)
    assert (proc.returncode, out["status"]) == (0, "ready"), proc.stderr
    run = Path(out["tree"]).parent
    assert json.loads((run / "run.json").read_bytes())["target_commit"] == out["target_commit"]
    assert [f["path"] for f in json.loads((run / "changed-files.json").read_bytes())["files"]] == ["core.py"]
    assert sorted(p.name for p in run.iterdir() if p.is_file()) == ["changed-files.json", "run.json"]


# ─── every helper ───────────────────────────────────────────────────────────

RAW = ("write", "writev", "pwrite", "pwritev")


def _raw_writes(source: str) -> tuple[int, list[int]]:
    """How many calls of os.write a file holds, and the lines of the raw writes that may lose a part of their data.

    Right: `while data: data = data[os.write(fd, data):]`, and `os.write(fd, data) != len(data)`. Refused: any other
    call of os.write and its kin, their import by name, and a file opened without a buffer by `buffering=0` or by a
    third `0` of `open` or `os.fdopen`. Other ways pass unseen, such as another name for `os`, or `path.open("wb", 0)`.
    """
    calls, right, wrong = {}, set(), []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Call) and ast.unparse(node.func) in [f"os.{name}" for name in RAW]:
            calls[ast.unparse(node), node.lineno] = node.lineno
        if isinstance(node, ast.While):
            data = ast.unparse(node.test)
            right |= {(call, line.lineno) for line in node.body for call in [_call_in(line)]
                      if call and ast.unparse(line) == f"{data} = {data}[{call}:]" and call.endswith(f", {data})")}
        if isinstance(node, ast.Compare) and isinstance(node.left, ast.Call) and node.left.args:
            if ast.unparse(node).endswith(f") != len({ast.unparse(node.left.args[-1])})"):
                right.add((ast.unparse(node.left), node.lineno))
        if isinstance(node, ast.ImportFrom) and node.module == "os" and {name.name for name in node.names} & {*RAW, "*"}:
            wrong.append(node.lineno)
        if isinstance(node, ast.keyword) and node.arg == "buffering" and ast.unparse(node.value) == "0":
            wrong.append(node.value.lineno)
        if isinstance(node, ast.Call) and ast.unparse(node.func) in ("open", "os.fdopen"):
            wrong += [node.lineno for third in node.args[2:3] if ast.unparse(third) == "0"]
    return len(calls), sorted(wrong + [line for call, line in calls.items() if call not in right])


def _call_in(line: ast.stmt) -> str:
    """The call that is the lower end of the slice in `data = data[call:]`, else ""."""
    value = getattr(line, "value", None)
    if isinstance(value, ast.Subscript) and isinstance(value.slice, ast.Slice) and isinstance(value.slice.lower, ast.Call):
        return ast.unparse(value.slice.lower)
    return ""


def test_every_raw_write_reads_how_much_it_wrote():
    found, wrong = 0, []
    for path in sorted([*(REPO_ROOT / "skills").rglob("*.py"), *(REPO_ROOT / "tools").rglob("*.py")]):
        calls, lines = _raw_writes(path.read_text(encoding="utf-8"))
        found += calls
        wrong += [f"{path.relative_to(REPO_ROOT).as_posix()}:{line}" for line in lines]
    assert wrong == []
    assert found > 3  # the walk read the helpers


@pytest.mark.parametrize("source, right", [
    ("while rest:\n    rest = rest[os.write(fd, rest):]", True),
    ("if os.write(fd, DATA) != len(DATA):\n    fail()", True),
    ("with open(path, 'wb') as out:\n    out.write(data)", True),
    ("os.write(fd, data)", False),
    ("n = os.write(fd, data)", False),
    ("_ = os.write(fd, data)", False),
    ("def put(fd, data):\n    return os.write(fd, data)", False),
    ("if rest:\n    rest = rest[os.write(fd, rest):]", False),
    ("while rest:\n    os.write(fd, rest)", False),
    ("while rest:\n    rest = rest[os.write(fd, data):]", False),
    ("if os.write(fd, data) != len(other):\n    fail()", False),
    ("from os import write\nwrite(fd, data)", False),
    ("open(path, 'wb', buffering=0).write(data)", False),
    ("open(path, 'wb', 0).write(data)", False),
    ("os.fdopen(fd, 'wb', 0).write(data)", False),
    ("os.fdopen(fd, 'wb').write(data)", True),
    ("open(path, 'wb', 4096).write(data)", True),
    ("os.fdopen(fd, 'w', 1).write(data)", True),
    ("os.open(path, flags, 0)", True),
])
def test_the_check_knows_a_write_that_can_lose_data(source, right):
    assert (_raw_writes(source)[1] == []) == right
