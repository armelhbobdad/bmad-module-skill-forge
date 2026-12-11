#!/usr/bin/env python3
"""Tests for skf-atomic-write.py.

Highest-value test: the `write` subcommand must persist stdin bytes verbatim,
including line endings. On Windows os.open defaults to text mode and would
inject CRLF (\n -> \r\n) without the O_BINARY flag, corrupting JSON/markdown
artifacts the workflows write through this helper.

flip-link: it creates a missing link, refuses a real folder, and, when
Windows refuses to open the lock file while the flip that held it is
removing it, retries for a short wait and then exits 2 with the held-lock
message naming the refusal. A refusal off Windows, with nothing at the
lock path or with a folder there is raised as before. On POSIX, a flip
refused by a held lock leaves the lock file to its holder; a flip whose
locked file is no longer at the path opens the path again, and exits 2
when a newer flip holds the file there or the wait runs out; the holder
removes the file before it releases the lock. take_flip_lock, which
skf-update-active-symlink.py update calls too, keeps trying a held lock
for the `wait` its caller gives, raises FlipLockHeld once that wait ends
(at once with no wait), and takes the lock once the holder lets it go.
The copy of _names_open_file stays identical to the one in gap-ledger.py.

Windows links (#735): with Windows simulated on POSIX, flip-link replaces a
junction, one whose folder was deleted included, clears a stale temp
junction whose folder is gone, removes the old link first when Windows
refuses the rename over it, and never removes a real folder. On Windows,
TestFlipLinkOnNativeWindows makes os.symlink fail as it does without
symlink rights, so the real `mklink /J` path runs, and flips over a
directory symlink with the runner's own privilege.
"""

from __future__ import annotations

import ast
import importlib.util
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time
import types
from pathlib import Path

import pytest

SCRIPT_PATH = (
    Path(__file__).parents[2] / "skills" / "bmod-skf" / "scripts" / "skf-atomic-write.py"
)
GAP_LEDGER_PATH = Path(__file__).parents[2] / "skills" / "skf-test-skill" / "scripts" / "gap-ledger.py"

spec = importlib.util.spec_from_file_location("skf_atomic_write", SCRIPT_PATH)
mod = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(mod)


def _run_write(target: Path, data: bytes) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SCRIPT_PATH), "write", "--target", str(target)],
        input=data,
        capture_output=True,
    )


class TestWriteByteIdentity:
    """The write subcommand persists stdin bytes verbatim (no newline mangling)."""

    def test_write_preserves_bytes_verbatim(self):
        data = b"---\nname: x\n---\n\nline1\nline2\n"
        with tempfile.TemporaryDirectory() as td:
            target = Path(td) / "out.md"
            proc = _run_write(target, data)
            assert proc.returncode == 0, proc.stderr
            assert target.read_bytes() == data
            assert b"\r\n" not in target.read_bytes()

    def test_write_creates_parent_dirs(self):
        data = b"hello\nworld\n"
        with tempfile.TemporaryDirectory() as td:
            target = Path(td) / "nested" / "deep" / "out.txt"
            proc = _run_write(target, data)
            assert proc.returncode == 0, proc.stderr
            assert target.read_bytes() == data

    def test_write_leaves_no_temp_file(self):
        data = b"content\n"
        with tempfile.TemporaryDirectory() as td:
            target = Path(td) / "out.txt"
            proc = _run_write(target, data)
            assert proc.returncode == 0, proc.stderr
            assert not target.with_name(target.name + ".skf-tmp").exists()


def _run_flip(link: Path, target: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SCRIPT_PATH), "flip-link", "--link", str(link), "--target", target],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )


def _group(root: Path) -> Path:
    group = root / "skills" / "cognee"
    (group / "0.6.0" / "cognee").mkdir(parents=True)
    return group


def _refuse_lock_open(monkeypatch: pytest.MonkeyPatch, times: int | None = None) -> list[str]:
    """Make opening a `.skf-lock` file raise PermissionError, as Windows does
    while the flip that held it is removing it: the first `times` opens, or
    every open when `times` is None. Other opens go through. Returns the lock
    paths opened, refused or not. A retry that outlives its wait fails the
    test after a few hundred opens instead of hanging it."""
    real_open = mod.os.open
    calls: list[str] = []

    def flaky_open(path, flags, *args, **kwargs):
        if os.fspath(path).endswith(".skf-lock"):
            calls.append(os.fspath(path))
            if len(calls) > 300:
                raise AssertionError(f"{len(calls)} opens of {os.fspath(path)}: the retry ignores its wait")
            if times is None or len(calls) <= times:
                raise PermissionError(13, "Permission denied", os.fspath(path))
        return real_open(path, flags, *args, **kwargs)

    monkeypatch.setattr(mod.os, "open", flaky_open)
    return calls


def _pending_lock_file(group: Path) -> Path:
    """`active.skf-lock`, left in place as a file whose removal is pending."""
    lock = group / "active.skf-lock"
    lock.write_bytes(b"")
    return lock


class TestFlipLink:
    """flip-link leaves `active` naming the version folder beside it, or refuses without touching it.

    These tests flip over no existing link, so they run on Windows as they
    are. TestFlipLinkOnNativeWindows flips over an existing junction and an
    existing directory symlink there; TestFlipLockOnPosix, which skips
    Windows, flips over a symlink.
    """

    def test_flip_creates_a_missing_link(self, tmp_path):
        group = _group(tmp_path)
        proc = _run_flip(group / "active", "0.6.0")
        assert proc.returncode == 0, proc.stderr
        out = json.loads(proc.stdout)
        assert out["status"] == "ok" and out["points_to"] == "0.6.0"
        assert out["kind"] in ("symlink", "junction")
        assert (group / "active").resolve() == (group / "0.6.0").resolve()
        assert sorted(p.name for p in group.iterdir()) == ["0.6.0", "active"], "no lock or temp link left"

    def test_flip_refuses_a_real_folder(self, tmp_path):
        group = _group(tmp_path)
        (group / "active" / "cognee").mkdir(parents=True)
        (group / "active" / "cognee" / "SKILL.md").write_bytes(b"x\n")
        proc = _run_flip(group / "active", "0.6.0")
        assert proc.returncode == 2
        assert json.loads(proc.stderr)["message"].startswith("refusing to replace non-link")
        assert (group / "active" / "cognee" / "SKILL.md").read_bytes() == b"x\n"

    def test_a_flip_refused_by_a_held_lock_leaves_the_holders_file(self, tmp_path):
        # No link exists yet, so this runs on Windows without flipping over one.
        group = _group(tmp_path)
        link, lock = group / "active", group / "active.skf-lock"
        fd = _hold_lock(lock)
        try:
            proc = _run_flip(link, "0.6.0")
            assert proc.returncode == 2, proc.stderr
            assert json.loads(proc.stderr)["message"] == f"another process holds flip lock on {link}"
            assert _still_at_path(fd, lock), "the holder's lock file is still at the path"
            assert not os.path.lexists(link), "no link created"
        finally:
            os.close(fd)

    def test_a_lock_file_windows_refuses_for_a_moment_is_retried(self, tmp_path, monkeypatch, capsys):
        # Windows refuses to open the lock file while the flip that held it
        # is removing it; the flip retries.
        group = _group(tmp_path)
        _pending_lock_file(group)
        monkeypatch.setattr(mod, "_IS_WINDOWS", True)
        calls = _refuse_lock_open(monkeypatch, times=2)
        mod.cmd_flip_link(group / "active", "0.6.0")
        assert len(calls) == 3
        out = json.loads(capsys.readouterr().out)
        assert out["status"] == "ok" and out["points_to"] == "0.6.0"
        assert (group / "active").resolve() == (group / "0.6.0").resolve()
        assert sorted(p.name for p in group.iterdir()) == ["0.6.0", "active"], "no lock or temp link left"

    def test_a_lock_file_windows_keeps_refusing_exits_2_as_a_held_lock(self, tmp_path, monkeypatch, capsys):
        group = _group(tmp_path)
        _pending_lock_file(group)
        monkeypatch.setattr(mod, "_IS_WINDOWS", True)
        monkeypatch.setattr(mod, "_LOCK_OPEN_WAIT_SECONDS", 0.3)
        calls = _refuse_lock_open(monkeypatch)
        started = time.monotonic()
        with pytest.raises(SystemExit) as exc:
            mod.cmd_flip_link(group / "active", "0.6.0")
        assert time.monotonic() - started >= 0.3
        assert exc.value.code == 2
        assert len(calls) > 1
        captured = capsys.readouterr()
        assert captured.out == ""
        lines = captured.err.splitlines()
        assert len(lines) == 1, captured.err
        error = json.loads(lines[0])
        assert error["status"] == "error"
        assert error["message"].startswith(f"another process holds flip lock on {group / 'active'} (last open refused: ")
        assert "Permission denied" in error["message"]
        assert sorted(p.name for p in group.iterdir()) == ["0.6.0", "active.skf-lock"]

    def test_a_refused_lock_file_off_windows_is_raised(self, tmp_path, monkeypatch):
        group = _group(tmp_path)
        _pending_lock_file(group)
        monkeypatch.setattr(mod, "_IS_WINDOWS", False)
        calls = _refuse_lock_open(monkeypatch)
        with pytest.raises(PermissionError):
            mod.cmd_flip_link(group / "active", "0.6.0")
        assert len(calls) == 1
        assert sorted(p.name for p in group.iterdir()) == ["0.6.0", "active.skf-lock"]

    def test_a_refusal_with_no_lock_file_is_raised(self, tmp_path, monkeypatch):
        # Nothing at the lock path: the folder refuses the new file, which no
        # wait cures. One more open at once tells it from a removal that
        # ended just now.
        group = _group(tmp_path)
        monkeypatch.setattr(mod, "_IS_WINDOWS", True)
        calls = _refuse_lock_open(monkeypatch)
        with pytest.raises(PermissionError):
            mod.cmd_flip_link(group / "active", "0.6.0")
        assert len(calls) == 2
        assert sorted(p.name for p in group.iterdir()) == ["0.6.0"]

    def test_a_refusal_with_a_folder_at_the_lock_path_is_raised(self, tmp_path, monkeypatch):
        group = _group(tmp_path)
        (group / "active.skf-lock").mkdir()
        monkeypatch.setattr(mod, "_IS_WINDOWS", True)
        calls = _refuse_lock_open(monkeypatch)
        with pytest.raises(PermissionError):
            mod.cmd_flip_link(group / "active", "0.6.0")
        assert len(calls) == 1
        assert sorted(p.name for p in group.iterdir()) == ["0.6.0", "active.skf-lock"]


THREE_VERSIONS = ["0.5.8", "1.0.0", "1.6.2"]


def _three_versions(root: Path) -> Path:
    """skills/oms-cognee with 0.5.8, 1.0.0 and 1.6.2, and `active -> 1.6.2`."""
    group = root / "skills" / "oms-cognee"
    for version in THREE_VERSIONS:
        (group / version / "oms-cognee").mkdir(parents=True)
    os.symlink("1.6.2", group / "active")
    return group


def _hold_lock(path: Path, acquire=None) -> int:
    """Open `path` and lock it as a flip does; the caller closes the fd.

    Pass the real _acquire_lock as `acquire` once a test has patched the
    module's, or the lock would go through the patch."""
    fd = os.open(path, os.O_WRONLY | os.O_CREAT, 0o644)
    try:
        (acquire or mod._acquire_lock)(fd)
    except BaseException:
        os.close(fd)
        raise
    return fd


def _still_at_path(fd: int, path: Path) -> bool:
    return os.path.lexists(path) and os.path.samestat(os.fstat(fd), os.stat(path))


@pytest.mark.skipif(os.name == "nt", reason="POSIX removes the lock file while it is held, Windows after the release")
class TestFlipLockOnPosix:
    """One flip at a time holds the lock on `active.skf-lock` (#713).

    The holder removes the lock file before it releases the lock, so a flip
    that locked the removed file must find that the path no longer names it,
    and a flip refused by the holder must leave the file where it is.
    """

    def test_a_refused_flip_leaves_the_holders_lock_file(self, tmp_path):
        group = _three_versions(tmp_path)
        link, lock = group / "active", group / "active.skf-lock"
        fd = _hold_lock(lock)
        try:
            for target in ("1.0.0", "0.5.8"):
                proc = _run_flip(link, target)
                assert proc.returncode == 2, proc.stderr
                assert json.loads(proc.stderr)["message"] == f"another process holds flip lock on {link}"
                assert _still_at_path(fd, lock), "the holder's lock file is still at the path"
                assert os.readlink(link) == "1.6.2"
        finally:
            os.close(fd)
        # The holder is gone, its file is left: the next flip locks it and removes it.
        proc = _run_flip(link, "1.0.0")
        assert proc.returncode == 0, proc.stderr
        assert json.loads(proc.stdout)["points_to"] == "1.0.0"
        assert os.readlink(link) == "1.0.0"
        assert sorted(p.name for p in group.iterdir()) == THREE_VERSIONS + ["active"], "no lock or temp link left"

    def test_a_flip_whose_file_a_newer_flip_replaced_exits_2(self, tmp_path, monkeypatch, capsys):
        # Between this flip's open and its lock, the holder removed the file
        # and a newer flip put its own file at the path and locked it.
        group = _three_versions(tmp_path)
        link, lock = group / "active", group / "active.skf-lock"
        real_acquire = mod._acquire_lock
        newer: list[int] = []

        def newer_flip_takes_the_path(fd):
            if not newer:
                lock.unlink()
                newer.append(_hold_lock(lock, real_acquire))
            return real_acquire(fd)

        monkeypatch.setattr(mod, "_acquire_lock", newer_flip_takes_the_path)
        try:
            with pytest.raises(SystemExit) as exc:
                mod.cmd_flip_link(link, "1.0.0")
            assert exc.value.code == 2
            captured = capsys.readouterr()
            assert captured.out == ""
            assert json.loads(captured.err)["message"] == f"another process holds flip lock on {link}"
            assert os.readlink(link) == "1.6.2"
            assert _still_at_path(newer[0], lock), "the newer flip's lock file is still at the path"
        finally:
            for fd in newer:
                os.close(fd)

    def test_a_flip_whose_file_was_removed_locks_the_path_again(self, tmp_path, monkeypatch, capsys):
        # Between this flip's open and its lock, the holder removed the file
        # and nothing took its place.
        group = _three_versions(tmp_path)
        link, lock = group / "active", group / "active.skf-lock"
        real_acquire = mod._acquire_lock
        calls: list[int] = []

        def holder_removes_the_file_first(fd):
            if not calls:
                lock.unlink()
            calls.append(fd)
            return real_acquire(fd)

        monkeypatch.setattr(mod, "_acquire_lock", holder_removes_the_file_first)
        mod.cmd_flip_link(link, "1.0.0")
        assert len(calls) == 2, "the flip opened and locked the path again"
        assert json.loads(capsys.readouterr().out)["points_to"] == "1.0.0"
        assert os.readlink(link) == "1.0.0"
        assert sorted(p.name for p in group.iterdir()) == THREE_VERSIONS + ["active"], "no lock or temp link left"

    def test_a_longer_wait_also_extends_the_retry_for_a_file_that_left_the_path(self, tmp_path, monkeypatch):
        # #723: about 0.3 s into a 1 s wait, past _LOCK_OPEN_WAIT_SECONDS, the holder removes its file
        # and lets go between this call's open and its lock: the call opens the path again.
        group = _three_versions(tmp_path)
        link, lock = group / "active", group / "active.skf-lock"
        real_acquire = mod._acquire_lock
        holder = [_hold_lock(lock)]
        started = time.monotonic()

        def holder_lets_go_after_a_while(fd):
            if holder and time.monotonic() - started >= 0.3:
                lock.unlink()
                os.close(holder.pop())
            return real_acquire(fd)

        monkeypatch.setattr(mod, "_acquire_lock", holder_lets_go_after_a_while)
        monkeypatch.setattr(mod, "_LOCK_OPEN_WAIT_SECONDS", 0.1)
        try:
            got = mod.take_flip_lock(link, wait=1.0)
        finally:
            for fd in holder:
                os.close(fd)
        try:
            assert not holder, "the holder let go"
            assert _still_at_path(got, lock), "it locked the file at the path"
        finally:
            mod.release_flip_lock(link, got)
        assert sorted(p.name for p in group.iterdir()) == THREE_VERSIONS + ["active"], "no lock file left"

    def test_a_file_that_keeps_leaving_the_path_exits_2_after_the_wait(self, tmp_path, monkeypatch, capsys):
        group = _three_versions(tmp_path)
        link, lock = group / "active", group / "active.skf-lock"
        real_acquire = mod._acquire_lock
        calls: list[int] = []

        def holder_removes_the_file_each_time(fd):
            calls.append(fd)
            if len(calls) > 300:
                raise AssertionError(f"{len(calls)} locks of {lock}: the retry ignores its wait")
            lock.unlink()
            time.sleep(0.01)
            return real_acquire(fd)

        monkeypatch.setattr(mod, "_acquire_lock", holder_removes_the_file_each_time)
        monkeypatch.setattr(mod, "_LOCK_OPEN_WAIT_SECONDS", 0.2)
        started = time.monotonic()
        with pytest.raises(SystemExit) as exc:
            mod.cmd_flip_link(link, "1.0.0")
        assert time.monotonic() - started >= 0.2
        assert exc.value.code == 2
        assert len(calls) > 1
        captured = capsys.readouterr()
        assert captured.out == ""
        assert json.loads(captured.err)["message"] == f"another process holds flip lock on {link}"
        assert os.readlink(link) == "1.6.2"
        assert sorted(p.name for p in group.iterdir()) == THREE_VERSIONS + ["active"]

    def test_the_holder_removes_the_lock_file_before_it_releases_the_lock(self, tmp_path, monkeypatch, capsys):
        group = _three_versions(tmp_path)
        link, lock = group / "active", group / "active.skf-lock"
        real_release = mod._release_lock
        at_release: list[bool] = []

        def release(fd):
            at_release.append(os.path.lexists(lock))
            return real_release(fd)

        monkeypatch.setattr(mod, "_release_lock", release)
        mod.cmd_flip_link(link, "1.0.0")
        assert at_release == [False], "the lock file was still at the path when the lock was released"
        assert json.loads(capsys.readouterr().out)["points_to"] == "1.0.0"
        assert sorted(p.name for p in group.iterdir()) == THREE_VERSIONS + ["active"]

    def test_take_flip_lock_raises_after_its_wait_and_at_once_with_none(self, tmp_path):
        # skf-update-active-symlink.py update waits; flip-link passes no wait (#723).
        group = _three_versions(tmp_path)
        link, lock = group / "active", group / "active.skf-lock"
        fd = _hold_lock(lock)
        try:
            started = time.monotonic()
            with pytest.raises(mod.FlipLockHeld) as exc:
                mod.take_flip_lock(link, wait=0.3)
            assert time.monotonic() - started >= 0.3
            assert str(exc.value) == f"another process holds flip lock on {link}"
            started = time.monotonic()
            with pytest.raises(mod.FlipLockHeld) as exc:
                mod.take_flip_lock(link)
            assert time.monotonic() - started < 0.3, "with no wait the call is refused at once"
            assert str(exc.value) == f"another process holds flip lock on {link}"
            assert _still_at_path(fd, lock), "the holder's lock file is still at the path"
        finally:
            os.close(fd)

    def test_take_flip_lock_takes_the_lock_once_the_holder_lets_go(self, tmp_path):
        group = _three_versions(tmp_path)
        link, lock = group / "active", group / "active.skf-lock"
        fd = _hold_lock(lock)
        holder = threading.Timer(0.3, mod.release_flip_lock, (link, fd))
        started = time.monotonic()
        holder.start()
        try:
            got = mod.take_flip_lock(link, wait=5.0)
        finally:
            holder.join()
        try:
            assert 0.3 <= time.monotonic() - started < 5.0, "it waited for the holder, not for the whole wait"
            assert _still_at_path(got, lock), "it locked the file at the path"
        finally:
            mod.release_flip_lock(link, got)
        assert os.readlink(link) == "1.6.2"
        assert sorted(p.name for p in group.iterdir()) == THREE_VERSIONS + ["active"], "no lock file left"


# What os.readlink gives for a junction on Windows: its absolute substitution path.
JUNCTION_PREFIX = "\\\\?\\C:\\Users\\me\\skills\\oms-cognee\\"


def _simulate_windows_links(monkeypatch: pytest.MonkeyPatch, symlink_rights: bool = False) -> None:
    """Native Windows, on POSIX (#735).

    A link whose stored target is absolute stands for a junction:
    Path.is_symlink() is False for it, flip-link's os.readlink gives its
    `\\\\?\\` path, Path.resolve() follows it as Windows follows a junction, and
    rmdir removes it as Windows removes a junction. A rename over an
    existing link is refused, as Windows refuses one over a directory.
    Without symlink rights, flip-link's fallback makes such a junction.
    """
    real_is_symlink, real_readlink, real_replace, real_rmdir = Path.is_symlink, os.readlink, os.replace, Path.rmdir

    def is_junction(path) -> bool:
        return real_is_symlink(Path(path)) and os.path.isabs(real_readlink(path))

    def readlink(path, *args, **kwargs):
        stored = real_readlink(path, *args, **kwargs)
        return JUNCTION_PREFIX + os.path.basename(stored) if os.path.isabs(stored) else stored

    def replace(src, dst, *args, **kwargs):
        if os.path.lexists(dst):
            raise PermissionError(13, "Access is denied", os.fspath(dst))
        real_replace(src, dst, *args, **kwargs)

    def rmdir(path, *args, **kwargs):
        if is_junction(path):
            os.unlink(path)
        else:
            real_rmdir(Path(path))

    def make_junction(target: str, link_path: Path) -> str:
        abs_target = (link_path.parent / target).resolve()
        if not abs_target.is_dir():
            raise OSError(20, f"junction fallback requires existing directory target: {abs_target}")
        os.symlink(str(abs_target), link_path)
        return "junction"

    windows_os = types.SimpleNamespace(**{name: getattr(os, name) for name in dir(os) if not name.startswith("__")})
    windows_os.readlink, windows_os.replace, windows_os.rmdir = readlink, replace, rmdir
    monkeypatch.setattr(Path, "is_symlink", lambda self: real_is_symlink(self) and not is_junction(self))
    monkeypatch.setattr(Path, "rmdir", rmdir)
    monkeypatch.setattr(mod, "os", windows_os)
    monkeypatch.setattr(mod, "_IS_WINDOWS", True)
    if not symlink_rights:
        monkeypatch.setattr(mod, "_create_symlink_or_junction", make_junction)


def _junction(group: Path, version: str, name: str = "active") -> None:
    """The junction a flip-link without symlink rights makes."""
    os.symlink(str((group / version).resolve()), group / name)


def _flip_in_process(link: Path, target: str, capsys) -> dict:
    mod.cmd_flip_link(link, target)
    return json.loads(capsys.readouterr().out)


@pytest.mark.skipif(os.name == "nt", reason="simulates Windows links with POSIX symlinks")
class TestFlipLinkOnWindowsSimulated:
    def test_flip_replaces_a_junction(self, tmp_path, monkeypatch, capsys):
        group = _three_versions(tmp_path)
        os.unlink(group / "active")
        _junction(group, "1.6.2")
        _simulate_windows_links(monkeypatch)
        out = _flip_in_process(group / "active", "1.0.0", capsys)
        assert (out["kind"], out["points_to"]) == ("junction", "1.0.0")
        assert (group / "active").resolve() == (group / "1.0.0").resolve()
        assert sorted(p.name for p in group.iterdir()) == THREE_VERSIONS + ["active"], "no lock or temp link left"

    def test_flip_replaces_a_junction_whose_folder_was_deleted(self, tmp_path, monkeypatch, capsys):
        """Drop Skill's state after a purge, then a Create Skill or Quick Skill flip."""
        group = _three_versions(tmp_path)
        os.unlink(group / "active")
        _junction(group, "1.6.2")
        shutil.rmtree(group / "1.6.2")
        _simulate_windows_links(monkeypatch)
        out = _flip_in_process(group / "active", "1.0.0", capsys)
        assert (out["kind"], out["points_to"]) == ("junction", "1.0.0")
        assert (group / "active").resolve() == (group / "1.0.0").resolve()
        assert sorted(p.name for p in group.iterdir()) == ["0.5.8", "1.0.0", "active"], "no lock or temp link left"

    def test_a_stale_temp_junction_whose_folder_is_gone_is_cleared(self, tmp_path, monkeypatch, capsys):
        group = _three_versions(tmp_path)
        (group / "9.9.9").mkdir()
        _junction(group, "9.9.9", "active.skf-tmp-link")
        shutil.rmtree(group / "9.9.9")
        _simulate_windows_links(monkeypatch)
        out = _flip_in_process(group / "active", "1.0.0", capsys)
        assert out["points_to"] == "1.0.0"
        assert sorted(p.name for p in group.iterdir()) == THREE_VERSIONS + ["active"], "the stale temp link is gone"

    def test_a_refused_rename_over_a_symlink_removes_it_first(self, tmp_path, monkeypatch, capsys):
        """With symlink rights the new link is a symlink, and Windows refuses to rename it over the old one."""
        group = _three_versions(tmp_path)
        _simulate_windows_links(monkeypatch, symlink_rights=True)
        out = _flip_in_process(group / "active", "1.0.0", capsys)
        assert (out["kind"], out["points_to"]) == ("symlink", "1.0.0")
        assert os.readlink(group / "active") == "1.0.0"
        assert sorted(p.name for p in group.iterdir()) == THREE_VERSIONS + ["active"], "no lock or temp link left"

    def test_a_refused_rename_off_windows_is_raised_and_leaves_no_temp_link(self, tmp_path, monkeypatch):
        group = _three_versions(tmp_path)
        _simulate_windows_links(monkeypatch, symlink_rights=True)
        monkeypatch.setattr(mod, "_IS_WINDOWS", False)
        with pytest.raises(PermissionError):
            mod.cmd_flip_link(group / "active", "1.0.0")
        assert os.readlink(group / "active") == "1.6.2", "the link is unchanged"
        assert sorted(p.name for p in group.iterdir()) == THREE_VERSIONS + ["active"], "no lock or temp link left"

    def test_replace_link_never_removes_a_real_folder(self, tmp_path, monkeypatch):
        """An empty folder, which rmdir would remove without _remove_link's guard."""
        group = _three_versions(tmp_path)
        os.unlink(group / "active")
        (group / "active").mkdir()
        _simulate_windows_links(monkeypatch)
        with pytest.raises(OSError):
            mod.replace_link(group / "active", "1.0.0")
        assert (group / "active").is_dir() and not os.path.islink(group / "active"), "the folder is kept"
        assert sorted(p.name for p in group.iterdir()) == THREE_VERSIONS + ["active"], "no temp link left"

    def test_replace_link_never_removes_a_real_file_at_the_temp_link(self, tmp_path, monkeypatch):
        group = _three_versions(tmp_path)
        (group / "active.skf-tmp-link").write_bytes(b"x\n")
        _simulate_windows_links(monkeypatch)
        with pytest.raises(OSError):
            mod.replace_link(group / "active", "1.0.0")
        assert (group / "active.skf-tmp-link").read_bytes() == b"x\n", "the file is kept"
        assert os.readlink(group / "active") == "1.6.2", "the link is unchanged"


def _no_symlink_rights(monkeypatch: pytest.MonkeyPatch) -> None:
    """os.symlink fails as Windows does without Developer Mode or admin (ERROR_PRIVILEGE_NOT_HELD)."""
    def refuse(src, dst, *args, **kwargs):
        raise OSError(1, "A required privilege is not held by the client", os.fspath(dst), 1314)

    monkeypatch.setattr(os, "symlink", refuse)


def _is_junction(path: Path) -> bool:
    return not path.is_symlink() and os.lstat(path).st_reparse_tag == stat.IO_REPARSE_TAG_MOUNT_POINT


@pytest.mark.skipif(os.name != "nt", reason="the real junction path runs on Windows only")
class TestFlipLinkOnNativeWindows:
    def test_flip_makes_and_replaces_a_junction_without_symlink_rights(self, tmp_path, monkeypatch, capsys):
        group = _group(tmp_path)
        (group / "0.7.0" / "cognee").mkdir(parents=True)
        _no_symlink_rights(monkeypatch)
        assert _flip_in_process(group / "active", "0.6.0", capsys)["kind"] == "junction"
        assert _is_junction(group / "active")
        out = _flip_in_process(group / "active", "0.7.0", capsys)
        assert (out["kind"], out["points_to"]) == ("junction", "0.7.0")
        assert _is_junction(group / "active")
        assert (group / "active").resolve() == (group / "0.7.0").resolve()
        assert sorted(p.name for p in group.iterdir()) == ["0.6.0", "0.7.0", "active"], "no lock or temp link left"

    def test_flip_replaces_a_junction_whose_folder_was_deleted(self, tmp_path, monkeypatch, capsys):
        group = _group(tmp_path)
        (group / "0.7.0" / "cognee").mkdir(parents=True)
        _no_symlink_rights(monkeypatch)
        _flip_in_process(group / "active", "0.7.0", capsys)
        shutil.rmtree(group / "0.7.0")
        out = _flip_in_process(group / "active", "0.6.0", capsys)
        assert (out["kind"], out["points_to"]) == ("junction", "0.6.0")
        assert (group / "active").resolve() == (group / "0.6.0").resolve()
        assert sorted(p.name for p in group.iterdir()) == ["0.6.0", "active"], "no lock or temp link left"

    def test_flip_over_an_existing_directory_symlink(self, tmp_path):
        """With the runner's own symlink privilege: the rename over an existing directory link."""
        group = _group(tmp_path)
        (group / "0.7.0" / "cognee").mkdir(parents=True)
        try:
            os.symlink("0.6.0", group / "active", target_is_directory=True)
        except OSError as exc:
            pytest.skip(f"this runner holds no symlink privilege: {exc}")
        proc = _run_flip(group / "active", "0.7.0")
        assert proc.returncode == 0, proc.stderr
        assert json.loads(proc.stdout)["kind"] == "symlink"
        assert os.readlink(group / "active") == "0.7.0"
        assert sorted(p.name for p in group.iterdir()) == ["0.6.0", "0.7.0", "active"], "no lock or temp link left"


def _top_level_def(path: Path, name: str) -> str:
    """ast.dump of the top-level def named `name` (comments ignored)."""
    for node in ast.parse(path.read_text(encoding="utf-8"), filename=str(path)).body:
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return ast.dump(node)
    raise AssertionError(f"{name} not found at the top level of {path.name}")


class TestPinnedCopy:
    """skf-atomic-write.py carries a copy of _names_open_file from gap-ledger.py."""

    def test_names_open_file_copy_is_identical(self):
        assert _top_level_def(SCRIPT_PATH, "_names_open_file") == _top_level_def(GAP_LEDGER_PATH, "_names_open_file"), (
            "_names_open_file in skf-atomic-write.py differs from gap-ledger.py; keep the copies identical")

    def test_the_copy_carries_its_keep_identical_note(self):
        text = SCRIPT_PATH.read_text(encoding="utf-8")
        assert "Keep identical to _names_open_file in gap-ledger.py" in text
        assert "tests/bmod-skf/test_skf_atomic_write.py pins the copy" in text
