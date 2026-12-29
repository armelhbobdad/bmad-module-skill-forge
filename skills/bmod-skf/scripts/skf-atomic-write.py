# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""SKF Atomic Write: Crash-safe artifact writing for skill workflows.

Provides four CLI subcommands skills can invoke via bash to avoid
partial-write corruption and active-symlink races.

Subcommands:
  write      Stage content into <target>.skf-tmp, fsync, then rename to <target>.
             Content comes from stdin. Creates parent dirs as needed.

  stage-dir  Create <target>.skf-tmp/ as a staging directory (mkdir -p).
             Caller writes files into it, then calls commit-dir to atomically
             swap it into place as <target>/ (with prior target moved aside
             to <target>.skf-rollback-<pid> and removed on success).

  commit-dir Atomically swap <target>.skf-tmp/ into <target>/. If <target>/
             exists, move it to <target>.skf-rollback-<pid> first; on failure,
             restore. Supports rollback via --rollback to undo the most recent
             commit by restoring the rollback dir if still present.

  flip-link  Point the link <link> at <target>: create the new link as
             <link>.skf-tmp-link, then os.replace it over <link>, holding an
             exclusive lock on <link>.skf-lock, which only the flip holding
             it removes. skf-update-active-symlink.py update takes the same
             lock (take_flip_lock), so one flip of a link runs at a time.
             Refuses to replace a <link> that is a real directory or file.

Cross-platform: locking branches between fcntl (POSIX) and msvcrt
(Windows). On Windows os.symlink needs Developer Mode or admin; when it
fails for lack of privilege, flip-link creates a directory junction
(mklink /J) instead, which needs neither but requires <target> to be an
existing directory. Windows renames nothing over an existing directory
link, so on the junction path, and on Windows whenever the rename over the
old link is refused, replace_link removes the old link first (a junction
whose folder is gone included) and the flip is not atomic. The Windows
tests in test-skf-atomic-write.py and test-skf-update-active-symlink.py
make os.symlink fail as it does without the privilege, so CI's Windows
runner, which holds it, runs the junction path too.

Exit codes:
  0 on success (JSON on stdout)
  1 when commit-dir has no staging or rollback directory to use (JSON
    error on stderr), and on any unexpected error (a Python traceback on
    stderr); for flip-link that includes Windows refusing both a symlink
    and a junction
  2 on a refused or failed operation, with {"status": "error", "message":
    ...} on stderr: write failed, stage-dir could not clear a stale entry,
    commit-dir found a non-directory target or could not swap, flip-link
    found a non-link at <link>, another process holding its lock, a
    lock file Windows kept refusing to open for its short wait while the
    file was being removed, or (on POSIX) a locked lock file that kept
    leaving the path for that same wait; and on bad arguments (argparse
    usage on stderr, no JSON)

CLI examples:
  cat metadata.json | python3 skf-atomic-write.py write --target /path/to/metadata.json
  python3 skf-atomic-write.py stage-dir --target /path/to/1.0.0
  python3 skf-atomic-write.py commit-dir --target /path/to/1.0.0
  python3 skf-atomic-write.py flip-link --link /path/to/active --target 1.0.0
"""

from __future__ import annotations

import argparse
import errno
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

if os.name == "nt":
    import msvcrt
else:
    import fcntl

# While the flip that held <link>.skf-lock is removing it, Windows refuses a
# new open of the file with PermissionError. flip-link takes that for a held
# lock and tries again for up to this long (a flip fails fast on contention
# by design, so the wait is short), then exits 2 as it does for a held lock.
# The same wait bounds a POSIX flip that keeps finding the file it locked
# gone from the path: it opens the path again until then, then exits 2.
# A caller that gives take_flip_lock a longer `wait` (skf-update-active-symlink.py
# update) keeps both retries going until that wait ends.
_IS_WINDOWS = os.name == "nt"
_LOCK_OPEN_WAIT_SECONDS = 1.0
_LOCK_OPEN_POLL_SECONDS = 0.02


def _create_symlink_or_junction(target: str, link_path: Path) -> str:
    """Create a directory link from link_path to target.

    On POSIX: standard symlink. On Windows: try symlink first (works under
    Developer Mode or admin), fall back to a directory junction via `mklink /J`
    on PRIVILEGE_NOT_HELD / ACCESS_DENIED. Junctions don't need elevation and
    behave like directory symlinks for the resolve() / is_dir() consumers in
    skf-skill-inventory.py.

    Returns "symlink" or "junction" so callers can report which kind was made.
    """
    try:
        os.symlink(target, link_path)
        return "symlink"
    except OSError as e:
        if os.name != "nt" or getattr(e, "winerror", None) not in (1314, 5):
            raise
        # Junctions are absolute-path-only and target must be a real directory
        # at creation time. Resolve relative `target` against link_path's parent.
        abs_target = (link_path.parent / target).resolve()
        if not abs_target.is_dir():
            raise OSError(
                errno.ENOTDIR,
                f"junction fallback requires existing directory target: {abs_target}",
            ) from e
        result = subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(link_path), str(abs_target)],
            capture_output=True,
            text=True,
            timeout=30,
        )
        if result.returncode != 0:
            raise OSError(
                e.errno,
                f"junction fallback failed: {result.stderr.strip() or result.stdout.strip()}",
            ) from e
        return "junction"


def _acquire_lock(fd: int) -> None:
    """Acquire an exclusive non-blocking lock on fd (auto-released on close/exit)."""
    if os.name == "nt":
        try:
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        except OSError as e:
            if e.errno in (errno.EAGAIN, errno.EACCES, errno.EDEADLK):
                raise OSError(errno.EAGAIN, "lock held") from e
            raise
    else:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as e:
            if e.errno in (errno.EAGAIN, errno.EACCES):
                raise OSError(errno.EAGAIN, "lock held") from e
            raise


def _release_lock(fd: int) -> None:
    if os.name == "nt":
        try:
            msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
        except OSError:
            pass
    else:
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        except OSError:
            pass


# Keep identical to _names_open_file in gap-ledger.py
# (tests/bmod-skf/test_skf_atomic_write.py pins the copy).
def _names_open_file(fd: int, path: Path) -> bool:
    """True when `path` still names the file open as `fd`."""
    try:
        return os.path.samestat(os.fstat(fd), os.stat(path))
    except OSError:
        return False


def _die(code: int, message: str) -> None:
    print(json.dumps({"status": "error", "message": message}), file=sys.stderr)
    sys.exit(code)


def _ok(payload: dict) -> None:
    payload.setdefault("status", "ok")
    print(json.dumps(payload))


def cmd_write(target: Path) -> None:
    """Write stdin to target atomically via temp + rename."""
    data = sys.stdin.buffer.read()
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".skf-tmp")
    # O_BINARY (Windows only; 0 elsewhere) suppresses the text-mode \n -> \r\n
    # translation that would otherwise corrupt verbatim writes on Windows.
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_BINARY", 0)
    try:
        fd = os.open(tmp, flags, 0o644)
        try:
            rest = memoryview(data)
            while rest:
                rest = rest[os.write(fd, rest):]  # os.write may write fewer bytes than asked
            os.fsync(fd)
        finally:
            os.close(fd)
        os.replace(tmp, target)
    except OSError as e:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass
        _die(2, f"atomic write failed: {e}")
    _ok({"wrote": str(target), "bytes": len(data)})


def cmd_stage_dir(target: Path) -> None:
    """Create <target>.skf-tmp/ staging directory (clean if present)."""
    staging = target.with_name(target.name + ".skf-tmp")
    # A prior interrupted run can leave staging as a regular file or a dangling
    # symlink; shutil.rmtree only handles real directories, so dispatch by type.
    if staging.is_symlink() or (staging.exists() and not staging.is_dir()):
        try:
            staging.unlink()
        except OSError as e:
            _die(2, f"failed to clear stale staging entry {staging}: {e}")
    elif staging.is_dir():
        shutil.rmtree(staging)
    staging.mkdir(parents=True)
    _ok({"staging": str(staging)})


def cmd_commit_dir(target: Path, rollback: bool = False) -> None:
    """Swap <target>.skf-tmp/ into <target>/.

    The swap is two os.replace calls (move prior aside, then move staging
    into place); a crash between them leaves the prior snapshot at
    <target>.skf-rollback-<pid>/ recoverable via --rollback. Concurrent
    commits against the same target are NOT supported; callers must
    serialize via the per-target flock provided by flip-link or external
    coordination.
    """
    staging = target.with_name(target.name + ".skf-tmp")
    rollback_dir = target.with_name(target.name + f".skf-rollback-{os.getpid()}")

    if rollback:
        # Pick the newest rollback dir by mtime, not by lexical PID sort.
        # Concurrent commits leave one rollback per PID; sorting by PID-as-string
        # could restore an older snapshot (PID "9999" sorts after "10001"). mtime
        # of the rollback dir = moment os.replace moved the prior target aside,
        # which is the correct "most recent" anchor.
        candidates = list(target.parent.glob(target.name + ".skf-rollback-*"))
        if not candidates:
            _die(1, f"no rollback dir for {target}")
        chosen = max(candidates, key=lambda p: p.stat().st_mtime)
        if target.exists():
            shutil.rmtree(target)
        os.replace(chosen, target)
        _ok({"restored": str(target), "from": str(chosen)})
        return

    if not staging.is_dir():
        _die(1, f"staging dir missing: {staging}")

    # First-install case: target's parent may not exist yet (e.g. fresh
    # {skill_group}/{version}/ install). os.replace requires the destination
    # parent to exist, so create it before either replace fires.
    target.parent.mkdir(parents=True, exist_ok=True)

    prior_moved = False
    if target.exists():
        if target.is_symlink() or target.is_file():
            _die(2, f"target is not a directory: {target}")
        try:
            os.replace(target, rollback_dir)
            prior_moved = True
        except OSError as e:
            _die(2, f"failed to move prior target aside: {e}")

    try:
        os.replace(staging, target)
    except OSError as e:
        if prior_moved:
            try:
                os.replace(rollback_dir, target)
            except OSError:
                pass
        _die(2, f"commit swap failed: {e}")

    if prior_moved:
        try:
            shutil.rmtree(rollback_dir)
        except OSError:
            pass

    _ok({"committed": str(target)})


# Keep identical to _is_link_or_junction in skf-skill-inventory.py
# (tests/bmod-skf/test_skf_skill_inventory.py pins the copies).
def _is_link_or_junction(p: Path) -> bool:
    """True for POSIX symlinks AND Windows junctions/symlinks.

    `Path.is_symlink()` is False for Windows junctions; os.readlink succeeds
    for both symlinks and junctions (since CPython 3.8 on Windows). A regular
    directory raises OSError on readlink, which is the signal we want to
    refuse replacement. On Windows, any other reparse point (a cloud-sync
    placeholder, a deduplicated file, an app execution alias) raises
    ValueError: it does not redirect to another path, so it is not a link.
    """
    if p.is_symlink():
        return True
    if not p.exists() and not p.is_symlink():
        return False
    try:
        os.readlink(p)
        return True
    except (OSError, ValueError):
        return False


def _remove_link(p: Path) -> None:
    """Remove the symlink or junction at p, whether or not the folder it names exists.

    os.readlink raises for a real folder or file (OSError) and for another
    Windows reparse point (ValueError), so neither is ever removed. os.unlink
    removes a symlink, and on Windows a directory symlink or a junction too;
    os.rmdir is the fallback for a directory link unlink refuses.
    """
    if not p.is_symlink():
        os.readlink(p)
    try:
        os.unlink(p)
    except OSError:
        os.rmdir(p)


def replace_link(link: Path, target: str, tmp_link: Path | None = None) -> str:
    """Point the link <link> at <target> through <tmp_link>; return "symlink" or "junction".

    The caller holds take_flip_lock(link) and has refused a real folder or
    file at <link>. A stale <tmp_link> from a crashed flip is removed first.
    The new link is made at <tmp_link> and renamed over <link>, which is
    atomic for a symlink on POSIX. Windows renames nothing over an existing
    directory link, so the old link is removed first on the junction path,
    and on Windows when the rename is refused: a reader can then find no
    <link> for a moment. A failure removes <tmp_link> and raises.
    """
    if tmp_link is None:
        tmp_link = link.with_name(link.name + ".skf-tmp-link")
    if os.path.lexists(tmp_link):
        _remove_link(tmp_link)
    link_kind = _create_symlink_or_junction(target, tmp_link)
    try:
        if link_kind == "junction" and os.path.lexists(link):
            _remove_link(link)
        try:
            os.replace(tmp_link, link)
        except OSError:
            if not _IS_WINDOWS or not os.path.lexists(link):
                raise
            _remove_link(link)
            os.replace(tmp_link, link)
    except BaseException:
        try:
            if os.path.lexists(tmp_link):
                _remove_link(tmp_link)
        except (OSError, ValueError):
            pass
        raise
    return link_kind


class FlipLockHeld(Exception):
    """Another flip holds <link>.skf-lock; the message names <link>."""


def take_flip_lock(link: Path, wait: float = 0.0) -> int:
    """Take <link>.skf-lock, the lock every flip of <link> holds, and return its fd.

    flip-link and skf-update-active-symlink.py update both take it, so one
    flip of a link runs at a time. `wait` is how long to keep trying a lock
    another flip holds: the call closes the file, sleeps
    _LOCK_OPEN_POLL_SECONDS and opens the path again. flip-link passes 0
    and is refused at once. Raises FlipLockHeld when the lock stays held
    past `wait`, and when the retries cmd_flip_link's docstring describes
    (Windows refusing the open, a locked file that left the path) run out:
    they run until max(_LOCK_OPEN_WAIT_SECONDS, wait). release_flip_lock
    gives the lock back.
    """
    lock_path = link.with_name(link.name + ".skf-lock")
    held_deadline = time.monotonic() + wait
    deadline = time.monotonic() + max(_LOCK_OPEN_WAIT_SECONDS, wait)
    vanished = False
    while True:
        try:
            lock_fd = os.open(lock_path, os.O_WRONLY | os.O_CREAT, 0o644)
        except PermissionError as exc:
            # Windows refuses to open a file whose removal is pending. A folder
            # at the path, or nothing there twice running (once can be the
            # removal ending just now), is a lasting denial: raise it.
            if not _IS_WINDOWS or os.path.isdir(lock_path):
                raise
            if not os.path.lexists(lock_path):
                if vanished:
                    raise
                vanished = True
                continue
            vanished = False
            if time.monotonic() >= deadline:
                raise FlipLockHeld(f"another process holds flip lock on {link} (last open refused: {exc})")
            time.sleep(_LOCK_OPEN_POLL_SECONDS)
            continue
        held = False
        try:
            try:
                _acquire_lock(lock_fd)
            except OSError as e:
                if e.errno != errno.EAGAIN:
                    raise
                if time.monotonic() >= held_deadline:
                    raise FlipLockHeld(f"another process holds flip lock on {link}")
                held = True
            else:
                # os.name here and in release_flip_lock follows the real OS; _IS_WINDOWS is the test seam of the
                # open retry and of replace_link's remove-first retry.
                if os.name == "nt" or _names_open_file(lock_fd, lock_path):
                    return lock_fd
                _release_lock(lock_fd)
        except BaseException:
            os.close(lock_fd)
            raise
        os.close(lock_fd)
        if held:
            time.sleep(_LOCK_OPEN_POLL_SECONDS)
            continue
        if time.monotonic() >= deadline:
            raise FlipLockHeld(f"another process holds flip lock on {link}")


def release_flip_lock(link: Path, lock_fd: int) -> None:
    """Give back the lock take_flip_lock returned, removing <link>.skf-lock."""
    lock_path = link.with_name(link.name + ".skf-lock")
    # Only the flip holding the lock gets here, so it alone removes the
    # lock file: on POSIX while the lock is still held, so that a flip on
    # the old file sees the path no longer names it; on Windows, which
    # removes no open file, after the release and the close. Best effort:
    # a leftover file is locked and removed by the next flip.
    if os.name != "nt":
        try:
            lock_path.unlink()
        except OSError:
            pass
    _release_lock(lock_fd)
    os.close(lock_fd)
    if os.name == "nt":
        try:
            lock_path.unlink()
        except OSError:
            pass


def cmd_flip_link(link: Path, target: str) -> None:
    """Atomically point <link> at <target> using rename-over-symlink pattern.

    target is the value of the symlink (may be relative, as is convention
    for `active -> 1.0.0`). A lock on <link>.skf-lock, which
    skf-update-active-symlink.py update takes too, prevents concurrent flips.

    On Windows, os.symlink requires Developer Mode or admin. When that fails
    with PRIVILEGE_NOT_HELD/ACCESS_DENIED the helper falls back to a directory
    junction (no elevation needed); junctions resolve identically for
    skf-skill-inventory's resolve_active_version(). replace_link makes the
    new link and renames it over <link>; skf-update-active-symlink.py update
    flips through it too.

    The lock follows ledger_lock in gap-ledger.py (the same identity check
    and removal order): a fix to one belongs in both. The lock file is
    removed on release, by the flip that held the lock: a flip refused by a
    held lock exits 2 and leaves the file to its holder. On POSIX the
    removal happens while the lock is still held, and a flip checks that
    the file it locked is still the one at the path: otherwise a flip on
    the removed file and a newcomer on a new one would both get a lock. A
    flip whose file is no longer at the path lets it go and opens the path
    again: it goes on as soon as it locks the file that is at the path, and
    exits 2 at once when another flip holds that file. Only when the files
    it locks keep leaving the path until _LOCK_OPEN_WAIT_SECONDS runs out
    does it exit 2 with the "another process holds flip lock" message a
    held lock gives. Windows removes no file that is open, so there the file goes after the
    release, unless another flip has it open. While the removal is under
    way (the remover's own delete handle is open, or a virus scanner's or
    the search indexer's), Windows refuses a new open of the file with
    PermissionError: the flip retries for up to _LOCK_OPEN_WAIT_SECONDS,
    then exits 2 with the held-lock message, naming the last refusal. A
    refusal with a folder at the path, or with nothing there on an
    immediate second try, is a lasting denial and is raised as before.
    """
    link.parent.mkdir(parents=True, exist_ok=True)

    # Refuse only if <link> is a real directory/file (not a symlink or junction).
    # Replacing a real dir would lose user data; replacing a link is the point.
    if link.exists() and not _is_link_or_junction(link):
        _die(2, f"refusing to replace non-link: {link}")

    try:
        lock_fd = take_flip_lock(link)
    except FlipLockHeld as exc:
        _die(2, str(exc))
    try:
        link_kind = replace_link(link, target)
    finally:
        release_flip_lock(link, lock_fd)

    _ok({"link": str(link), "points_to": target, "kind": link_kind})


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_write = sub.add_parser("write", help="Atomic file write from stdin")
    p_write.add_argument("--target", type=Path, required=True)

    p_stage = sub.add_parser("stage-dir", help="Create staging directory")
    p_stage.add_argument("--target", type=Path, required=True)

    p_commit = sub.add_parser("commit-dir", help="Commit staging directory to target")
    p_commit.add_argument("--target", type=Path, required=True)
    p_commit.add_argument("--rollback", action="store_true", help="Restore from rollback dir instead of committing")

    p_flip = sub.add_parser("flip-link", help="Atomic symlink flip")
    p_flip.add_argument("--link", type=Path, required=True)
    p_flip.add_argument("--target", type=str, required=True)

    args = parser.parse_args()

    if args.cmd == "write":
        cmd_write(args.target)
    elif args.cmd == "stage-dir":
        cmd_stage_dir(args.target)
    elif args.cmd == "commit-dir":
        cmd_commit_dir(args.target, rollback=args.rollback)
    elif args.cmd == "flip-link":
        cmd_flip_link(args.link, args.target)


if __name__ == "__main__":
    main()
