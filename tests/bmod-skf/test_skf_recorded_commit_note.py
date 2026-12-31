#!/usr/bin/env python3
"""Tests for `skf-verify-provenance-completeness.py verify --check-commit`.

Create Skill reads a local folder as it stands and records the commit the
folder's repository is on, so a cited line can be missing at that commit. The
check notes that in `warnings`, and changes nothing else. The repositories are
real ones, in a scratch folder.
"""

from __future__ import annotations

import contextlib
import hashlib
import importlib.util
import io
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "skills" / "bmod-skf" / "scripts"
sys.dont_write_bytecode = True
_spec = importlib.util.spec_from_file_location("skf_verify_commit_note", SCRIPTS / "skf-verify-provenance-completeness.py")
verifier = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(verifier)

CORE = b"def core():\n    return 1\n"


def _git(folder: Path, *args: str) -> str:
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
    options = ["-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false", "-c", "core.autocrlf=false",
               "-c", "protocol.file.allow=always"]
    return subprocess.run(["git", "-C", str(folder), *options, *args], env=env, capture_output=True, text=True,
                          encoding="utf-8", check=True).stdout.strip()


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """A repository with four files under src/, all committed."""
    root = tmp_path / "repo"
    (root / "src").mkdir(parents=True)
    _git(root, "init", "-q")
    for name in "abcd":
        (root / "src" / f"{name}.py").write_bytes(CORE + name.encode() + b" = 1\n")
    _git(root, "add", "-A")
    _git(root, "commit", "-qm", "one")
    return root


def _run(tmp_path: Path, root: Path | None, commit: object, files: list[str], *flags: str,
         copied: tuple[str, ...] = (), names: tuple[str, ...] = ("core",), skill: dict | None = None) -> tuple[int, dict]:
    """`verify` on a map that cites line 1 of each of `files`: its exit code and its JSON. `skill` is the text of the
    skill's own files."""
    metadata, prov = tmp_path / "metadata.json", tmp_path / "provenance-map.json"
    metadata.write_text(json.dumps({"source_commit": commit, "exports": [{"name": name} for name in names]}), encoding="utf-8")
    prov.write_text(json.dumps({
        "entries": [{"export_name": "core", "export_type": "function", "source_file": path, "source_line": 1} for path in files],
        "file_entries": [{"file_name": path, "source_file": path} for path in copied]}), encoding="utf-8")
    argv = ["verify", "--metadata", str(metadata), "--provenance", str(prov), *flags]
    if root is not None:
        argv += ["--source-root", str(root)]
    if skill is not None:
        for name, text in skill.items():
            (tmp_path / "skill" / name).parent.mkdir(parents=True, exist_ok=True)
            (tmp_path / "skill" / name).write_text(text, encoding="utf-8")
        argv += ["--skill-dir", str(tmp_path / "skill")]
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = verifier.main(argv)
    return code, json.loads(out.getvalue())


def _note(tmp_path: Path, root: Path | None, commit: object, files: list[str], **more) -> tuple[list[str], str]:
    _, out = _run(tmp_path, root, commit, files, "--check-commit", **more)
    return out["warnings"], out["summary"]["commit_check"]


def test_a_clean_folder_gives_no_note(tmp_path, repo):
    head = _git(repo, "rev-parse", "HEAD")
    assert _note(tmp_path, repo, head, ["src/a.py", "src/b.py"]) == ([], "checked")
    # A part of a repository, and a file whose time alone changed.
    os.utime(repo / "src" / "a.py", (1, 1))
    assert _note(tmp_path, repo / "src", head, ["a.py", "./b.py"]) == ([], "checked")
    # The line ends of a Windows checkout.
    (repo / "src" / "a.py").write_bytes((repo / "src" / "a.py").read_bytes().replace(b"\n", b"\r\n"))
    assert _note(tmp_path, repo, head, ["src/a.py"]) == ([], "checked")


def test_a_clean_folder_with_names_that_git_quotes_gives_no_note(tmp_path, repo):
    names = ["src/caf\u00e9.py", "src/two words.py", "src/it's.py", *([] if os.name == "nt" else ['src/a"b.py'])]
    for name in names:
        (repo / name).write_bytes(CORE)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "two")
    assert _note(tmp_path, repo, _git(repo, "rev-parse", "HEAD"), names) == ([], "checked")


@pytest.mark.parametrize(("attribute", "held", "read"), [
    ("ident", b"# $Id$\n" + CORE, b"# $Id: 9593c4bf0f1e2d3c4b5a69788796a5b4c3d2e1f0 $\n" + CORE),
    ("working-tree-encoding=UTF-16LE", CORE, CORE.decode().encode("utf-16-le")),
    ("filter=up", CORE, CORE.upper()),
])
def test_a_file_git_rewrites_at_checkout_is_left_out(tmp_path, repo, attribute, held, read):
    """Its bytes are never those of the commit, in a clean folder too. The files beside it are still compared."""
    (repo / ".gitattributes").write_bytes(f"caf\u00e9.py {attribute}\n*.txt -ident -filter\n".encode())
    _git(repo, "config", "filter.up.clean", "tr A-Z a-z")
    _git(repo, "config", "filter.up.smudge", "tr a-z A-Z")
    odd = repo / "src" / "caf\u00e9.py"
    odd.write_bytes(held)
    if attribute != "ident":
        odd.write_bytes(read)
    (repo / "src" / "plain.txt").write_bytes(b"one\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "two")
    odd.unlink()
    _git(repo, "checkout", "--", "src")
    if attribute == "ident":
        assert odd.read_bytes() != held, "git fills the id in"
    else:
        assert odd.read_bytes() == read
    assert _git(repo, "status", "--porcelain") == ""
    head, files = _git(repo, "rev-parse", "HEAD"), ["src/caf\u00e9.py", "src/a.py", "src/plain.txt"]
    assert _note(tmp_path, repo, head, files) == ([], "checked")
    (repo / "src" / "plain.txt").write_bytes(b"two\n")
    [note], _ = _note(tmp_path, repo, head, files)
    assert "1 of the 2 source files" in note and "as they were read: src/plain.txt. A line" in note
    # A file that no commit holds was never rewritten, whatever attribute its name has.
    odd.replace(repo / "src" / "a.py")
    (repo / ".gitattributes").write_bytes(f"new.py {attribute}\n".encode())
    (repo / "src" / "new.py").write_bytes(CORE)
    [note], _ = _note(tmp_path, repo, head, ["src/new.py"])
    assert "as they were read: src/new.py. A line" in note


def test_the_files_the_skill_cites_are_compared_too(tmp_path, repo):
    """SKILL.md and references/ cite files that hold no export, so the map does not list them."""
    (repo / "README.md").write_bytes(b"one\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "two")
    head = _git(repo, "rev-parse", "HEAD")
    outside = tmp_path / "outside.py"
    outside.write_bytes(CORE)
    skill = {"SKILL.md": f"a [SRC:README.md:L1] b [AST:src/a.py:L1-L2] c [SRC:{outside.as_posix()}:L1] d [SRC:https://h.test/x.py:L1]\n",
             "references/more.md": "e [SRC:./notes.md:L3] f [SRC:../outside.py:L1]\n"}
    assert _note(tmp_path, repo, head, ["src/a.py"], skill=skill) == ([], "checked")
    (repo / "README.md").write_bytes(b"two\n")
    (repo / "notes.md").write_bytes(b"new\n")
    [note], _ = _note(tmp_path, repo, head, ["src/a.py"], skill=skill)
    assert "2 of the 3 source files" in note and "as they were read: README.md, notes.md. A line" in note
    assert _note(tmp_path, repo, head, ["src/a.py"]) == ([], "checked")


def test_a_change_the_skill_does_not_use_gives_no_note(tmp_path, repo):
    (repo / "src" / "d.py").write_bytes(b"other = 1\n")
    (repo / "new.py").write_bytes(CORE)
    assert _note(tmp_path, repo, _git(repo, "rev-parse", "HEAD"), ["src/a.py"]) == ([], "checked")


def test_a_changed_a_staged_and_a_new_file_are_named(tmp_path, repo):
    head = _git(repo, "rev-parse", "HEAD")
    (repo / "src" / "a.py").write_bytes(b"import os\n" + CORE)
    (repo / "src" / "b.py").write_bytes(b"import re\n" + CORE)
    _git(repo, "add", "src/b.py")
    (repo / "src" / "new.py").write_bytes(CORE)
    [note], check = _note(tmp_path, repo, head, ["src/new.py", "src/a.py", "src/c.py", "src/b.py", "src/a.py"])
    assert check == "checked"
    assert note == (f"source-not-committed: 3 of the 4 source files this skill was made from are not in commit {head[:12]}, which "
                    "metadata.json records, as they were read: src/a.py, src/b.py, src/new.py. A line cited from them can be "
                    "missing at that commit.")


def test_the_note_is_about_the_recorded_commit(tmp_path, repo):
    """Not about HEAD: a commit made since holds the edit, and the recorded one does not."""
    first = _git(repo, "rev-parse", "HEAD")
    (repo / "src" / "a.py").write_bytes(b"import os\n" + CORE)
    _git(repo, "commit", "-qam", "two")
    assert _note(tmp_path, repo, _git(repo, "rev-parse", "HEAD"), ["src/a.py"]) == ([], "checked")
    [note], _ = _note(tmp_path, repo, first, ["src/a.py"])
    assert first[:12] in note


def test_a_copied_script_counts_and_a_long_list_is_cut(tmp_path, repo):
    head = _git(repo, "rev-parse", "HEAD")
    (repo / "src" / "a.py").write_bytes(b"import os\n" + CORE)
    [note], _ = _note(tmp_path, repo, head, ["src/b.py"], copied=("src/a.py",))
    assert "1 of the 2 source files" in note and "as they were read: src/a.py. A line" in note
    for name in "bcd":
        (repo / "src" / f"{name}.py").write_bytes(b"import os\n" + CORE)
    [note], _ = _note(tmp_path, repo, head, [f"src/{name}.py" for name in "dcba"])
    assert "4 of the 4 source files" in note and "as they were read: src/a.py, src/b.py, src/c.py and 1 more. A line" in note


@pytest.mark.parametrize("ignored", [False, True])
def test_an_untracked_folder_has_the_commit_of_the_repository_around_it(tmp_path, repo, ignored):
    if ignored:
        (repo / ".gitignore").write_bytes(b"vendor/\n")
        _git(repo, "add", "-A")
        _git(repo, "commit", "-qm", "two")
    inner = repo / "vendor" / "lib"
    inner.mkdir(parents=True)
    (inner / "x.py").write_bytes(CORE)
    head = _git(inner, "rev-parse", "HEAD")
    assert _note(tmp_path, inner, head, ["x.py"]) == ([
        f"source-not-committed: metadata.json records commit {head[:12]}, the one of the repository around the source folder, which holds "
        "no file of that folder. No cited line can be found at that commit."], "checked")
    # A repository of its own has a commit of its own.
    _git(inner, "init", "-q")
    _git(inner, "add", "-A")
    _git(inner, "commit", "-qm", "lib")
    assert _note(tmp_path, inner, _git(inner, "rev-parse", "HEAD"), ["x.py"]) == ([], "checked")


def test_a_file_the_commit_does_not_list_by_its_path_gives_no_note(tmp_path, repo):
    """One in a submodule or behind a symlink, one that is gone, one outside the folder, and one that is no path."""
    lib = tmp_path / "lib"
    lib.mkdir()
    _git(lib, "init", "-q")
    (lib / "x.py").write_bytes(CORE)
    _git(lib, "add", "-A")
    _git(lib, "commit", "-qm", "lib")
    _git(repo, "submodule", "--quiet", "add", lib.as_posix(), "deps/lib")
    _git(repo, "commit", "-qm", "two")
    (tmp_path / "outside.py").write_bytes(CORE)
    (repo / "deps" / "lib" / "x.py").write_bytes(b"changed = 1\n")
    files = ["deps/lib/x.py", "src/gone.py", "../outside.py", (tmp_path / "outside.py").as_posix(), "src/a.py"]
    assert _note(tmp_path, repo, _git(repo, "rev-parse", "HEAD"), files, copied=("src/a\0b.py",)) == ([], "checked")


def test_a_symlinked_folder_gives_no_note(tmp_path, repo):
    try:
        (repo / "linked").symlink_to("src", target_is_directory=True)
        (repo / "one.py").symlink_to(Path("src") / "a.py")
    except OSError:
        pytest.skip("no symlinks here")
    _git(repo, "-c", "core.symlinks=true", "add", "-A")
    _git(repo, "commit", "-qm", "two")
    assert _note(tmp_path, repo, _git(repo, "rev-parse", "HEAD"), ["linked/a.py", "one.py"]) == ([], "checked")


def test_a_repository_with_sha256_ids(tmp_path):
    root = tmp_path / "wide"
    root.mkdir()
    try:
        _git(root, "init", "-q", "--object-format=sha256")
    except subprocess.CalledProcessError:
        pytest.skip("this git has no sha256 repositories")
    (root / "a.py").write_bytes(CORE)
    _git(root, "add", "-A")
    _git(root, "commit", "-qm", "one")
    head = _git(root, "rev-parse", "HEAD")
    assert len(head) == 64 and _note(tmp_path, root, head, ["a.py"]) == ([], "checked")
    (root / "a.py").write_bytes(b"import os\n" + CORE)
    assert len(_note(tmp_path, root, head, ["a.py"])[0]) == 1


@pytest.mark.skipif(os.name == "nt", reason="the name is not a file name on Windows")
def test_a_name_that_holds_a_line_break_stays_on_one_line(tmp_path, repo):
    (repo / "src" / "x\ny.py").write_bytes(CORE)
    [note], _ = _note(tmp_path, repo, _git(repo, "rev-parse", "HEAD"), ["src/x\ny.py"])
    assert "src/x?y.py" in note and "\n" not in note


@pytest.mark.parametrize("commit", [None, "", 7, "HEAD", "local", "--help", "abcdef", "0" * 65])
def test_no_commit_is_recorded(tmp_path, repo, commit):
    (repo / "src" / "a.py").write_bytes(b"changed = 1\n")
    assert _note(tmp_path, repo, commit, ["src/a.py"]) == ([], "skipped-no-commit")


def test_the_check_is_silent_when_git_cannot_tell(tmp_path, repo, monkeypatch):
    head = _git(repo, "rev-parse", "HEAD")
    (repo / "src" / "a.py").write_bytes(b"changed = 1\n")
    plain = tmp_path / "plain"
    plain.mkdir()
    (plain / "a.py").write_bytes(CORE)
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
    silent = ([], "skipped-git-cannot-read")
    assert _note(tmp_path, plain, head, ["a.py"]) == silent  # no repository
    assert _note(tmp_path, repo, "0" * 40, ["src/a.py"]) == silent  # a commit it does not hold
    assert _note(tmp_path, None, head, ["src/a.py"]) == ([], "skipped-no-source-root")
    with monkeypatch.context() as patch:  # no git
        patch.setenv("PATH", str(plain))
        assert _note(tmp_path, repo, head, ["src/a.py"]) == silent
    with monkeypatch.context() as patch:  # no helper beside the script
        patch.setattr(verifier, "SOURCE_TREE_HELPER", "not-there.py")
        assert _note(tmp_path, repo, head, ["src/a.py"]) == silent


def _with_git(monkeypatch, answer) -> list:
    """Replace the shared helper's git call by `answer`, and keep what it was called with."""
    calls: list = []

    class Helper:
        @staticmethod
        def _git(*args, **options):
            calls.append((args, options))
            return answer(*args, **options) if callable(answer) else answer

    monkeypatch.setattr(verifier, "_load_sibling_module", lambda *_: Helper)
    return calls


LIST = (("ls-tree", "-r", "-z", "a" * 40), {"timeout": 20, "env": {"GIT_NO_LAZY_FETCH": "1"}})


def test_the_check_is_one_call_with_a_time_limit(tmp_path, repo, monkeypatch):
    calls = _with_git(monkeypatch, (-1, b"", "timeout"))
    assert _note(tmp_path, repo, "a" * 40, ["src/a.py", "src/b.py"]) == ([], "skipped-git-cannot-read")
    assert calls == [((repo, *LIST[0]), LIST[1])]


def test_a_second_call_asks_for_the_files_that_differ(tmp_path, repo, monkeypatch):
    """And only for those the commit holds. When git cannot answer it, the check is silent: the note could be a false one."""
    same = hashlib.sha1(b"blob %d\0" % len(CORE + b"a = 1\n") + CORE + b"a = 1\n").hexdigest()
    listed = f"100644 blob {same}\tsrc/a.py\x00100644 blob {'0' * 40}\tsrc/b.py\x00".encode()
    ask = ((repo, "-c", "core.fsmonitor=", "check-attr", "-z", "--stdin", "ident", "working-tree-encoding", "filter"),
           {**LIST[1], "given": b"src/b.py\0"})
    for files, answers, expected in (
        (["src/a.py"], [(0, listed, "")], ([], "checked")),
        (["src/a.py", "src/b.py", "src/c.py"], [(0, listed, ""), (128, b"", "fatal: x")], ([], "skipped-git-cannot-read")),
        (["src/a.py", "src/b.py"], [(0, listed, ""), (0, b"src/b.py\0ident\0unspecified\0src/b.py\0filter\0lfs\0", "")], ([], "checked")),
    ):
        calls = _with_git(monkeypatch, lambda *_, left=iter(answers), **__: next(left))
        assert _note(tmp_path, repo, "a" * 40, files) == expected
        assert calls == [((repo, *LIST[0]), LIST[1]), ask][:len(answers)]


def test_the_check_starts_no_program_of_the_repository(tmp_path, repo):
    """A repository can name a program for git to start on a file it adds or looks at, and hooks."""
    marker = tmp_path / "ran.txt"
    started = f"echo ran >> '{marker.as_posix()}'"
    (repo / ".gitattributes").write_bytes(b"src/a.py filter=x\n")
    _git(repo, "config", "filter.x.clean", f"{started}; cat")
    _git(repo, "config", "filter.x.smudge", f"{started}; cat")
    _git(repo, "config", "filter.x.required", "true")
    hook = tmp_path / "hook.sh"
    hook.write_text(f"#!/bin/sh\n{started}\nexit 1\n", encoding="utf-8", newline="\n")
    hook.chmod(0o755)
    _git(repo, "config", "core.fsmonitor", hook.as_posix())
    head = _git(repo, "rev-parse", "HEAD")
    for name in "ab":
        (repo / "src" / f"{name}.py").write_bytes(b"import os\n" + CORE)
    for call in (["status", "--porcelain"], ["check-attr", "filter", "src/a.py"]):
        _git(repo, *call)
        assert marker.exists(), f"git {call[0]} starts one, so this repository would show it"
        marker.unlink()
    [note], _ = _note(tmp_path, repo, head, ["src/a.py", "src/b.py"])
    assert "1 of the 1 source files" in note and "as they were read: src/b.py. A line" in note
    assert not marker.exists()


@pytest.mark.parametrize(("names", "code"), [(("core",), 0), (("core", "gone"), 1)])
def test_the_note_moves_no_result(tmp_path, repo, names, code):
    """The same exit code and the same JSON as without the flag, but for the two things it adds."""
    (repo / "src" / "a.py").write_bytes(CORE + b"more = 1\n")
    head = _git(repo, "rev-parse", "HEAD")
    without = _run(tmp_path, repo, head, ["src/a.py"], names=names)
    found, out = _run(tmp_path, repo, head, ["src/a.py"], "--check-commit", names=names)
    assert (without[0], found) == (code, code)
    assert len(out.pop("warnings")) == 1 and out["summary"].pop("commit_check") == "checked"
    assert out == without[1] and "warnings" not in without[1]
