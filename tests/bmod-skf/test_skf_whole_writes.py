# /// script
# requires-python = ">=3.11"
# dependencies = ["pytest>=8.0", "pyyaml>=6.0", "jsonschema>=4.0"]
# ///
"""A write that the disk cuts short never replaces a good file.

`os.write` may write fewer bytes than it was given and raise nothing: on a disk with some room, but less than
the file needs, it returns the short count, and only the next write raises ENOSPC. Each helper that writes
through a raw descriptor runs here as its own process, with an `os.write` that does that, and with one that
writes a few bytes at a time.
"""

from __future__ import annotations

import ast
import json
import re
import subprocess
import sys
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
# modules write files of theirs.
DRIVER = """
import errno, os, runpy, stat, sys
mode, name, whole, script = sys.argv[1], sys.argv[2], int(sys.argv[3]), sys.argv[4]
sys.argv = sys.argv[4:]
real_open, real_write, opened, state = os.open, os.write, {}, {"whole": whole, "full": False}

def open_(path, *args, **kwargs):
    fd = real_open(path, *args, **kwargs)
    opened[fd] = os.path.basename(os.fsdecode(path))
    return fd

def write(fd, data):
    if not stat.S_ISREG(os.fstat(fd).st_mode):
        return real_write(fd, data)
    if mode == "slow":
        return real_write(fd, bytes(data[:7]))
    if state["full"]:
        raise OSError(errno.ENOSPC, "No space left on device")
    if opened.pop(fd, "").startswith(name):  # its first write
        state["full"] = state["whole"] == 0
        state["whole"] -= 1
    return real_write(fd, bytes(data[: len(data) // 2]) if state["full"] else data)

os.open, os.write = open_, write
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


# ─── git's exclude file, which is appended to ───────────────────────────────

USERS_LINES = b"# mine\nscratch/\n*.log"  # no newline at the end


@pytest.fixture
def clone(tmp_path, monkeypatch):
    """A clone in SKF's workspace whose exclude file holds lines of the user's."""
    monkeypatch.setenv("SKF_WORKSPACE", str(tmp_path / "ws"))
    repo = tmp_path / "ws" / "repos" / "h" / "o" / "r"
    repo.mkdir(parents=True)
    _git(repo, "init", "-q")
    exclude = repo / ".git" / "info" / "exclude"
    exclude.parent.mkdir(exist_ok=True)
    exclude.write_bytes(USERS_LINES)
    return SimpleNamespace(repo=repo, exclude=exclude)


def test_an_exclude_file_keeps_its_lines_when_the_disk_fills(clone):
    proc = _run("skf-ccc-git-hygiene.py", ["workspace", "--repo", str(clone.repo)], mode="full", name="exclude")
    out = json.loads(proc.stdout)
    assert (proc.returncode, out["exclude_added"], out["gitignore_action"]) == (0, [], "kept"), proc.stderr
    assert out["warnings"][0].startswith("could not update ") and out["warnings"][0].endswith(NO_SPACE)
    assert clone.exclude.read_bytes() == USERS_LINES
    again = json.loads(_run("skf-ccc-git-hygiene.py", ["workspace", "--repo", str(clone.repo)]).stdout)
    assert again["exclude_added"] == [".cocoindex_code/", "/.skf-workspace.lock"] and again["warnings"] == []


def test_an_exclude_file_written_in_small_parts_gets_every_line(clone):
    proc = _run("skf-ccc-git-hygiene.py", ["workspace", "--repo", str(clone.repo)], mode="slow")
    assert json.loads(proc.stdout)["warnings"] == [], proc.stderr
    assert clone.exclude.read_bytes() == USERS_LINES + (
        b"\n# SKF: ccc index folders and the workspace lock stay out of git\n.cocoindex_code/\n/.skf-workspace.lock\n")


# ─── the project's .gitignore, which Setup Forge appends to ─────────────────


@pytest.fixture
def seeding(tmp_path):
    """A project whose .gitignore holds lines of the user's, and the call that adds the sidecar's line."""
    ignore = tmp_path / "p" / ".gitignore"
    ignore.parent.mkdir()
    ignore.write_bytes(USERS_LINES)
    argv = ["--sidecar", str(tmp_path / "p" / "_bmad" / "_memory" / "forger-sidecar"), "--project-root", str(tmp_path / "p")]
    return SimpleNamespace(argv=argv, ignore=ignore)


def test_a_gitignore_keeps_its_lines_when_the_disk_fills(seeding):
    """Cut in its middle, the added line is `_bmad/`, which keeps the whole install out of git."""
    proc = _run("skf-seed-sidecar.py", seeding.argv, mode="full", name=".gitignore")
    assert (proc.returncode, proc.stdout) == (1, b""), proc.stderr
    message = json.loads(proc.stderr)["message"]
    assert ".gitignore could not be written" in message and NO_SPACE in message
    assert seeding.ignore.read_bytes() == USERS_LINES
    again = json.loads(_run("skf-seed-sidecar.py", seeding.argv).stdout)
    assert (again["preferences"], again["gitignore"]) == ("kept", "added")
    assert seeding.ignore.read_bytes() == USERS_LINES + b"\n_bmad/_memory/\n"


def test_a_gitignore_written_in_small_parts_gets_the_whole_line(seeding):
    proc = _run("skf-seed-sidecar.py", seeding.argv, mode="slow")
    assert proc.returncode == 0, proc.stderr
    assert seeding.ignore.read_bytes() == USERS_LINES + b"\n_bmad/_memory/\n"


@pytest.mark.skipif(sys.platform == "win32", reason="no permission bits")
def test_a_gitignore_that_setup_forge_creates_is_a_plain_file(seeding):
    seeding.ignore.unlink()
    assert _run("skf-seed-sidecar.py", seeding.argv).returncode == 0
    assert seeding.ignore.read_bytes() == b"_bmad/_memory/\n"
    assert seeding.ignore.stat().st_mode & 0o111 == 0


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


@pytest.mark.parametrize("name, whole, left", [
    ("run.json", 0, []), ("changed-files.json", 0, ["run.json"]), ("run.json", 1, ["changed-files.json", "run.json"]),
], ids=["the first record", "the list of changed files", "the record again"])
def test_a_source_tree_keeps_its_record_whole_when_the_disk_fills(upstream, name, whole, left):
    proc = _run("skf-source-tree.py", upstream.argv, mode="full", name=name, whole=whole)
    assert (proc.returncode, proc.stdout) == (1, b""), proc.stderr
    assert NO_SPACE in json.loads(proc.stderr)["message"]
    [run] = upstream.trees.iterdir()
    assert sorted(p.name for p in run.iterdir() if p.is_file()) == left
    if left:  # the record is the earlier one, whole, so the folder can still be removed
        assert "target_commit" not in json.loads((run / "run.json").read_bytes())
        closed = _run("skf-source-tree.py", ["close", "--tree", str(run)])
        assert json.loads(closed.stdout)["status"] == "removed" and not run.exists()


def test_a_source_tree_written_in_small_parts_is_whole(upstream):
    proc = _run("skf-source-tree.py", upstream.argv, mode="slow")
    out = json.loads(proc.stdout)
    assert (proc.returncode, out["status"]) == (0, "ready"), proc.stderr
    run = Path(out["tree"]).parent
    assert json.loads((run / "run.json").read_bytes())["target_commit"] == out["target_commit"]
    assert [f["path"] for f in json.loads((run / "changed-files.json").read_bytes())["files"]] == ["core.py"]
    assert sorted(p.name for p in run.iterdir() if p.is_file()) == ["changed-files.json", "run.json"]


# ─── every helper ───────────────────────────────────────────────────────────


def test_no_helper_ignores_how_much_a_raw_write_wrote():
    """A call of os.write whose count nobody reads is the fault itself, so a new helper cannot bring it back."""
    found, ignored = 0, []
    for path in sorted([*(REPO_ROOT / "skills").rglob("*.py"), *(REPO_ROOT / "tools").rglob("*.py")]):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and ast.unparse(node.func) in ("os.write", "os.writev", "os.pwrite"):
                found += 1
            if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
                if ast.unparse(node.value.func) in ("os.write", "os.writev", "os.pwrite"):
                    ignored.append(f"{path.relative_to(REPO_ROOT).as_posix()}:{node.lineno}")
    assert ignored == []
    assert found >= 14  # the walk read the helpers
