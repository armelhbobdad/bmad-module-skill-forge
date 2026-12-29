"""A write that fails puts the file it was to replace back.

campaign-report.py, skf-preapply.py and `skf-write-skill-brief.py amend` (its .bak copy) opened their target in place,
which empties it before the first byte is written. They now share _write_whole: the same write, and when it fails the
earlier text is put back when there is room for it, or no file is left when there was none. skf-github-fetch.py takes
the cut copy of a file it lists as failed away again. So does Setup Forge with a cut preferences.yaml and a cut
.gitignore of the run root, which every later run would keep, and `campaign-state.py log` with a cut entry.
"""

from __future__ import annotations

import contextlib
import errno
import importlib.util
import inspect
import io
import json
import os
import select
import stat
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO = Path(__file__).resolve().parents[2]
SHARED = REPO / "skills" / "bmod-skf" / "scripts"
CAMPAIGN = REPO / "skills" / "skf-campaign"
NO_SPACE = "No space left on device"
POSIX = pytest.mark.skipif(os.name == "nt", reason="POSIX modes, links and devices")

# Runs a script on a disk that has room for the first ROOM bytes of the file TARGET (`*`: of each file). MODE holds what
# else there is to it:
#   slow     it takes 7 bytes at a time
#   late     it says only when the file is closed that it is full
#   with=    its error in place of the full disk
#   taken    another process takes the room the file gave up: 5 bytes of what is written after that fit, and then the
#            disk can only be read
#   open=    the error it has for the file when it is opened, the first time
#   dup      it opens a file that descriptor 1 or 2 has open as a copy of that descriptor, as macOS does /dev/stdout
DRIVER = """
import errno, io, os, pathlib, runpy, sys
disk, room, target, script = sys.argv[1].split(), int(sys.argv[2]), sys.argv[3], sys.argv[4]
sys.argv = sys.argv[4:]
errors, real_open, opened = dict(word.split("=") for word in disk if "=" in word), pathlib.Path.open, []

def error(name):
    return OSError(getattr(errno, name), "No space left on device" if name == "ENOSPC" else name)

class Disk(io.FileIO):
    def __init__(self, file):
        super().__init__(file, "wb")
        self.first, self.room = not opened, 10**9
        if self.first or target == "*":
            self.room = room
        elif "taken" in disk:
            self.room = 5
        opened.append(file)

    def write(self, data):
        left = len(data) if "late" in disk and self.first else self.room - self.tell()
        if left <= 0:
            raise error(errors.get("with", "ENOSPC") if self.first else "EROFS")
        return super().write(bytes(data[:min(left, 7) if "slow" in disk else left]))

    def close(self):
        full = not self.closed and "late" in disk and self.first and os.fstat(self.fileno()).st_size > self.room
        super().close()
        if full:
            raise error("ENOSPC")

def open_(path, mode="r", *args, **kwargs):
    if "w" not in mode or target not in ("*", os.path.realpath(path)):
        return real_open(path, mode, *args, **kwargs)
    if "open" in errors and not opened:
        opened.append(path)
        raise error(errors["open"])
    if "dup" in disk:
        return io.FileIO(os.dup(next(fd for fd in (1, 2) if os.path.samestat(os.fstat(fd), os.stat(path)))), "wb")
    return Disk(path) if kwargs.get("buffering") == 0 else io.BufferedWriter(Disk(path))

pathlib.Path.open = open_
runpy.run_path(script, run_name="__main__")
"""
ENOUGH = 10**9
# Python holds up to 8 KB back until a file is closed. With more than that the write itself fails on a full disk.
REPORT = "é, one line of the report\n" * 900


def _load(path: Path):
    spec = importlib.util.spec_from_file_location(path.stem.replace("-", "_"), path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _campaign(tmp_path: Path) -> SimpleNamespace:
    script = CAMPAIGN / "scripts" / "campaign-report.py"
    state = tmp_path / "_campaign-state.yaml"
    state.write_text("campaign:\n  name: autumn\nskills: []\n", encoding="utf-8")
    template = tmp_path / "template.md"
    template.write_text("# {{campaign_name}}\n" + REPORT, encoding="utf-8")
    file, context = tmp_path / "out" / "campaign-report.md", tmp_path / "context.json"
    file.parent.mkdir()
    argv = ["--state-file", state, "--template-file", template, "--output-file", file, "--context-file", context]
    return SimpleNamespace(script=script, argv=argv, stdin="", file=file, code=2, context=context,
                           earlier="# Spring\n\nA line somebody added.\n".encode())


def _preapply(tmp_path: Path, **entry) -> SimpleNamespace:
    entry = {"fingerprint": "OLD", "fix": "new words, é, " * 900, "severity": "low", **entry}
    registry = tmp_path / "registry.yaml"
    registry.write_text(json.dumps({"version": 1, "workarounds": [entry]}), encoding="utf-8")
    file = tmp_path / "skill" / "SKILL.md"
    file.parent.mkdir()
    argv = ["--target-dir", file.parent, "--registry", registry]
    return SimpleNamespace(script=SHARED / "skf-preapply.py", argv=argv, stdin="", file=file, code=1, entry=entry,
                           registry=registry, earlier="# Skill\r\n\r\nOLD, and a hand-written line.\r\n".encode())


def _preapply_regex(tmp_path: Path) -> SimpleNamespace:
    return _preapply(tmp_path, fingerprint="O[L]D", regex=True)


def _amend(tmp_path: Path) -> SimpleNamespace:
    brief = tmp_path / "forge" / "skill-brief.yaml"
    brief.parent.mkdir()
    brief.write_text("# why this brief is as it is\nname: demo\nscope:\n  type: public-api\n  include: [src/**]\n"
                     + "# a long comment that only the .bak copy keeps\n" * 400, encoding="utf-8")
    argv = ["amend", "--target", brief]
    return SimpleNamespace(script=SHARED / "skf-write-skill-brief.py", argv=argv, stdin=json.dumps({"include": ["lib/**"]}),
                           file=brief.with_name("skill-brief.yaml.bak"), code=2, brief=brief, earlier=b"# an earlier brief\n")


@pytest.fixture(params=[_campaign, _preapply, _preapply_regex, _amend],
                ids=["campaign-report", "preapply", "preapply-regex", "amend"])
def case(request, tmp_path):
    """One script, the file it writes over with its earlier bytes, and `run`, which gives (exit code, stderr)."""
    made = request.param(tmp_path)
    made.file.write_bytes(made.earlier)

    def run(mode: str = "", room: int = ENOUGH) -> tuple[int, str]:
        target = os.path.realpath(made.file)
        argv = [sys.executable, "-X", "utf8", "-c", DRIVER, mode, str(room), target, str(made.script), *map(str, made.argv)]
        proc = subprocess.run(argv, input=made.stdin.encode(), capture_output=True, timeout=120)
        return proc.returncode, proc.stderr.decode("utf-8")

    made.run = run
    made.files = lambda: sorted(p.name for p in made.file.parent.iterdir())
    return made


def _written(case) -> bytes:
    """What the script writes when nothing is in its way, by the rules of the write it replaced."""
    if hasattr(case, "brief"):
        return case.brief.read_bytes()
    if hasattr(case, "entry"):
        text = case.earlier.decode().replace("\r\n", "\n").replace("OLD", case.entry["fix"])
    else:
        text = "# autumn\n" + REPORT
    return text.replace("\n", os.linesep).encode()


def _first(case) -> None:
    """The script writes a file that is not there yet."""
    if hasattr(case, "entry"):
        pytest.skip("it writes over files it has read")
    case.file.unlink()


# What a disk that is full does, with the room it has.
FULL = pytest.mark.parametrize("mode, room", [
    ("", 200), ("slow", 200), ("late", 200), ("with=EIO", 200), ("with=EDQUOT", 200), ("", 0)])


def _told(mode: str) -> str:
    return mode.partition("with=")[2] or NO_SPACE


@pytest.mark.parametrize("mode", ["", "slow"])
def test_the_file_is_written_whole_with_room_for_no_more_than_itself(case, mode):
    expected, before = _written(case), case.files()
    code, said = case.run(mode, len(expected))
    assert code == 0, said
    assert case.file.read_bytes() == expected != case.earlier
    assert case.files() == before


@FULL
@pytest.mark.parametrize("earlier", ["shorter", "longer", "empty"])
def test_the_earlier_file_is_put_back_when_the_disk_is_full(case, mode, room, earlier):
    if hasattr(case, "entry") and earlier == "empty":
        pytest.skip("it writes over files that hold a word it looks for")
    if earlier != "shorter":
        case.earlier = case.earlier + b"one line more\n" * 5000 if earlier == "longer" else b""  # over 64 KB
        case.file.write_bytes(case.earlier)
    before = case.files()
    code, said = case.run(mode, room)
    assert code == case.code and _told(mode) in said
    assert case.file.read_bytes() == case.earlier
    assert case.files() == before


def test_a_shorter_text_leaves_no_rest_of_the_longer_one(case):
    if hasattr(case, "entry"):
        case.entry["fix"], case.earlier = "", b"OLD\n" + case.earlier + b"OLD\n" * 3
        case.registry.write_text(json.dumps({"version": 1, "workarounds": [case.entry]}), encoding="utf-8")
        case.file.write_bytes(case.earlier)
        expected = _written(case)
    else:
        expected = _written(case)
        case.file.write_bytes(b"x" * (len(expected) + 500))
    code, said = case.run(room=len(expected))
    assert code == 0, said
    assert case.file.read_bytes() == expected


def test_a_file_is_left_cut_when_another_process_takes_the_room_it_gave_up(case):
    """As before. The user reads the error of the write, not the one of the putting back."""
    code, said = case.run("taken", room=200)
    told = said.splitlines()[-1]  # above it, a traceback of preapply can show the driver's own lines
    assert code == case.code and NO_SPACE in told and "EROFS" not in told
    assert case.file.read_bytes() == case.earlier[:5]


@FULL
def test_a_first_file_that_does_not_fit_is_not_left_cut(case, mode, room):
    _first(case)
    before = case.files()
    code, said = case.run(mode, room)
    assert code == case.code and _told(mode) in said
    assert case.files() == before


def test_a_file_that_cannot_be_opened_is_not_touched(case):
    """An overlay that has no inode left for its copy of the file refuses it so."""
    os.utime(case.file, ns=(10**18, 10**18))
    code, said = case.run("open=ENOSPC")
    assert code == case.code and NO_SPACE in said
    assert (case.file.read_bytes(), case.file.stat().st_mtime_ns) == (case.earlier, 10**18)


@POSIX
def test_a_first_file_gets_the_mode_of_the_umask(case):
    _first(case)
    umask = os.umask(0o002)
    try:
        code, said = case.run()
    finally:
        os.umask(umask)
    assert code == 0, said
    assert stat.S_IMODE(case.file.stat().st_mode) == 0o664


@POSIX
@pytest.mark.parametrize("room", [ENOUGH, 200])
def test_it_stays_the_same_file_with_its_owner_and_mode(case, tmp_path, room):
    """So its other hard link still names it, and a second user's run does not take it from the first."""
    other = tmp_path / "other-name.md"
    os.link(case.file, other)
    group = next((gid for gid in os.getgroups() if gid != case.file.stat().st_gid), None)
    if group is not None:
        with contextlib.suppress(OSError):  # a container need not know each group
            os.chown(case.file, -1, group)
    case.file.chmod(0o600)
    before, expected = case.file.stat(), _written(case) if room == ENOUGH else case.earlier
    case.run(room=room)
    after = case.file.stat()
    assert (after.st_ino, after.st_uid, after.st_gid, after.st_mode) == (
        before.st_ino, before.st_uid, before.st_gid, before.st_mode)
    assert case.file.samefile(other) and other.read_bytes() == expected


@POSIX
@pytest.mark.parametrize("room", [ENOUGH, 200])
def test_a_link_stays_a_link_and_its_file_is_written(case, tmp_path, room):
    real = tmp_path / "elsewhere" / "real.md"
    real.parent.mkdir()
    case.file.rename(real)
    case.file.symlink_to(real)
    expected = _written(case) if room == ENOUGH else case.earlier
    code, said = case.run(room=room)
    assert code == (0 if room == ENOUGH else case.code), said
    assert case.file.is_symlink() and os.readlink(case.file) == str(real)
    assert real.read_bytes() == expected
    assert [p.name for p in real.parent.iterdir()] == ["real.md"]


@POSIX
@pytest.mark.parametrize("room", [ENOUGH, 200])
def test_a_link_to_a_file_that_is_not_there_yet(case, tmp_path, room):
    _first(case)
    real = tmp_path / "elsewhere" / "real.md"
    real.parent.mkdir()
    case.file.symlink_to(real)
    code, said = case.run(room=room)
    assert code == (0 if room == ENOUGH else case.code), said
    assert case.file.is_symlink() and [p.name for p in real.parent.iterdir()] == (["real.md"] if room == ENOUGH else [])


@POSIX
def test_nothing_is_written_beside_the_file(case, tmp_path):
    """A link of a temporary name leads nowhere, and a folder that takes no new file is enough."""
    mine, beside = tmp_path / "mine.txt", case.file.with_name(case.file.name + ".skf-tmp")
    mine.write_bytes(b"mine\n")
    beside.symlink_to(mine)
    expected = _written(case)
    code, said = case.run()
    assert code == 0, said
    assert case.file.read_bytes() == expected and not case.file.is_symlink()
    assert mine.read_bytes() == b"mine\n" and os.readlink(beside) == str(mine)


def test_a_read_only_file_is_refused_and_not_replaced(case):
    case.file.chmod(0o444)
    if os.access(case.file, os.W_OK):
        pytest.skip("this user may write a read-only file")
    try:
        code, said = case.run()
        assert code == case.code and "Permission denied" in said
        assert case.file.read_bytes() == case.earlier
    finally:
        case.file.chmod(0o644)


@POSIX
@pytest.mark.parametrize("room", [ENOUGH, 200])
def test_a_file_this_user_may_only_write_is_written_as_before(case, room):
    """It cannot be read, so a full disk leaves it cut."""
    if hasattr(case, "entry"):
        pytest.skip("it writes over files it has read")
    expected = _written(case)[:room]
    case.file.chmod(0o200)
    if os.access(case.file, os.R_OK):
        pytest.skip("this user may read a file of mode 0200")
    code, said = case.run(room=room)
    case.file.chmod(0o600)
    assert code == (0 if room == ENOUGH else case.code), said
    assert case.file.read_bytes() == expected


@POSIX
def test_a_report_can_go_to_the_output_of_the_run(tmp_path):
    case = _campaign(tmp_path)
    case.argv[case.argv.index(case.file)] = "/dev/stdout"
    proc = subprocess.run([sys.executable, str(case.script), *map(str, case.argv)], capture_output=True, timeout=120)
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.startswith("# autumn\n".encode()) and b'"status":"success"' in proc.stdout


@POSIX
def test_a_report_can_go_to_a_terminal(tmp_path):
    """It is never read: a read would wait for somebody to type."""
    import pty  # there is none on Windows

    case = _campaign(tmp_path)
    case.argv[case.argv.index(case.file)] = "/dev/stdout"
    screen, terminal = pty.openpty()
    said, until = b"", time.monotonic() + 60
    with subprocess.Popen([sys.executable, str(case.script), *map(str, case.argv)], stdin=terminal, stdout=terminal,
                          stderr=terminal) as proc:
        os.close(terminal)
        with contextlib.suppress(OSError):  # Linux: the run has ended and nobody has the terminal open
            while select.select([screen], [], [], max(0, until - time.monotonic()))[0]:
                part = os.read(screen, 65536)
                if not part:  # macOS says it so
                    break
                said += part
        if time.monotonic() >= until:
            proc.kill()
    os.close(screen)
    assert proc.returncode == 0, said[-300:]
    lines = said.replace(b"\r\n", b"\n")
    assert lines.startswith(_written(case)) and json.loads(lines.removeprefix(_written(case)))["status"] == "success"


@POSIX
def test_a_report_can_go_to_a_named_pipe(tmp_path):
    """It is written once, and never read: a read would wait for a writer."""
    case = _campaign(tmp_path)
    case.file.unlink(missing_ok=True)
    os.mkfifo(case.file)
    copy = "import sys; sys.stdout.buffer.write(open(sys.argv[1], 'rb').read())"
    with subprocess.Popen([sys.executable, "-c", copy, str(case.file)], stdout=subprocess.PIPE) as reader:
        try:
            proc = subprocess.run([sys.executable, str(case.script), *map(str, case.argv)], capture_output=True, timeout=60)
            assert proc.returncode == 0, proc.stderr
            assert reader.communicate(timeout=60)[0] == _written(case)
        finally:
            reader.kill()


@POSIX
@pytest.mark.parametrize("mode", ["", "dup"])
@pytest.mark.parametrize("stream", ["stdout", "stderr"])
def test_a_report_can_go_to_the_file_a_stream_of_the_run_goes_to(tmp_path, stream, mode):
    """`--output-file /dev/stdout >> run.log`: the report is whole and the result line lands behind it, as before. Linux
    empties the log first. macOS does not, so its earlier lines stay in front."""
    case = _campaign(tmp_path)
    case.argv[case.argv.index(case.file)] = f"/dev/{stream}"
    log = tmp_path / "run.log"
    earlier = b"a line of an earlier run\n" * 5
    log.write_bytes(earlier)
    with open(log, "ab") as out:
        streams = {"stdout": subprocess.PIPE, "stderr": subprocess.PIPE, stream: out}
        proc = subprocess.run([sys.executable, "-X", "utf8", "-c", DRIVER, mode, str(ENOUGH), str(log), str(case.script),
                               *map(str, case.argv)], timeout=120, **streams)
    assert proc.returncode == 0
    lines, report = log.read_bytes(), _written(case)
    assert lines.startswith(earlier) == (mode == "dup" or sys.platform == "darwin")
    lines = lines.removeprefix(earlier)
    assert lines.startswith(report)
    rest = lines.removeprefix(report)
    assert stream == "stdout" or not rest
    assert json.loads(proc.stdout or rest)["status"] == "success"


def test_a_payload_that_does_not_fit_leaves_no_file_for_step_11(tmp_path):
    """Step 11 takes its fallback only when the payload is missing; a cut one would break the emitter."""
    case = _campaign(tmp_path)
    case.context.write_text('{"status": "success"}', encoding="utf-8")
    argv = [sys.executable, "-X", "utf8", "-c", DRIVER, "", "100", "*", str(case.script), *map(str, case.argv)]
    proc = subprocess.run(argv, capture_output=True, timeout=120)
    assert proc.returncode == 2
    assert [json.loads(line)["code"] for line in proc.stderr.splitlines()] == ["WRITE_ERROR", "CONTEXT_WRITE_ERROR"]
    assert not case.context.exists()


def test_each_text_gets_the_line_ends_of_the_system(tmp_path, monkeypatch):
    """As the text writes they replace gave it: CRLF on Windows."""
    case, preapply = _campaign(tmp_path), _load(SHARED / "skf-preapply.py")
    monkeypatch.setattr(os, "linesep", "\r\n")
    options = dict(zip(case.argv[::2], map(str, case.argv[1::2])))
    assert _load(case.script).run(options["--state-file"], options["--template-file"], options["--output-file"],
                                  options["--context-file"], None) == 0
    preapply._write_text(tmp_path / "SKILL.md", "one\ntwo\n")
    for file in (case.file, case.context, tmp_path / "SKILL.md"):
        data = file.read_bytes()
        assert data.endswith(b"\r\n") and data.count(b"\n") == data.count(b"\r\n") > 1


@pytest.fixture
def writer(tmp_path):
    """_write_whole on a file that holds `theirs`."""
    file = tmp_path / "file.md"
    file.write_bytes(b"theirs\n")
    return SimpleNamespace(write=_load(SHARED / "skf-preapply.py")._write_whole, file=file)


# Every call of `os` that changes a file.
CHANGES = [name for name in ("open", "write", "pwrite", "fsync", "fdatasync", "ftruncate", "truncate", "unlink", "remove",
                             "rename", "replace", "link", "symlink", "chmod", "chown", "utime") if hasattr(os, name)]


@pytest.mark.parametrize("earlier", [b"theirs\n", b"", b"theirs\n" * 9000, None])
@pytest.mark.parametrize("data", [b"a text\n", b"", b"a text\n" * 9000])
def test_a_write_that_works_is_the_plain_write_and_nothing_else(writer, monkeypatch, earlier, data):
    """So a disk, a system or a second run at the same time finds nothing here that it did not find before."""
    calls, real_open = [], Path.open

    class Watched(io.FileIO):
        def write(self, data):
            calls.append(("write", self.tell(), len(data)))
            return super().write(data)

        def seek(self, *args):
            calls.append(("seek", *args))
            return super().seek(*args)

        def truncate(self, *args):
            calls.append(("truncate", *args))
            return super().truncate(*args)

        def close(self):
            calls.append(("close", self.closed))
            super().close()

    def open_(path, mode="r", *args, **kwargs):
        if mode.startswith("r") and "+" not in mode:
            return real_open(path, mode, *args, **kwargs)
        calls.append(("open", mode, args, kwargs))
        return io.BufferedWriter(Watched(path, mode))

    def watched(name, real):
        return lambda *args, **kwargs: calls.append((name, args[1:])) or real(*args, **kwargs)

    def seen(write):
        writer.file.unlink(missing_ok=True)
        if earlier is not None:
            writer.file.write_bytes(earlier)
        with monkeypatch.context() as patch:
            patch.setattr(Path, "open", open_)
            for name in CHANGES:
                patch.setattr(os, name, watched(name, getattr(os, name)))
            write(writer.file, data)
        assert writer.file.read_bytes() == data
        found = calls[:]
        calls.clear()
        return found

    plain = seen(Path.write_bytes)
    assert [call[0] for call in plain if call[0] != "close"] == ["open"] + ["write"] * bool(data)
    assert seen(writer.write) == plain


@pytest.mark.parametrize("error", [PermissionError(errno.EACCES, "Permission denied"), MemoryError()])
@pytest.mark.parametrize("name", ["stat", "read_bytes"])
def test_a_file_that_cannot_be_read_first_is_written_as_before(writer, monkeypatch, name, error):
    def refuse(*args, **kwargs):
        raise error

    with monkeypatch.context() as patch:
        patch.setattr(*((os, name) if name == "stat" else (Path, name)), refuse)
        writer.write(writer.file, b"a text\n")
    assert writer.file.read_bytes() == b"a text\n"


@pytest.mark.parametrize("error", [OSError(errno.ENOSPC, NO_SPACE), KeyboardInterrupt()])
def test_what_is_there_is_left_when_it_was_not_seen_or_the_run_is_stopped(writer, monkeypatch, error):
    """A file whose folder could not be asked is not taken for a first one, and a run that is stopped ends at once."""
    real_open, failed = Path.open, []

    class Fails(io.FileIO):
        def write(self, data):
            failed.append(data)
            raise error

    def open_(path, mode="r", *args, **kwargs):
        return Fails(path, mode) if mode == "wb" and not failed else real_open(path, mode, *args, **kwargs)

    def refuse(*args, **kwargs):
        raise PermissionError(errno.EACCES, "Permission denied")

    with monkeypatch.context() as patch, pytest.raises(type(error)):
        patch.setattr(Path, "open", open_)
        if isinstance(error, OSError):
            patch.setattr(os, "stat", refuse)
        writer.write(writer.file, b"a text\n")
    assert writer.file.read_bytes() == b""


@pytest.mark.parametrize("refused", [False, True])
@pytest.mark.parametrize("earlier", [b"theirs\n", None])
def test_a_short_text_fails_when_the_file_is_closed(writer, monkeypatch, earlier, refused):
    """The earlier text is put back, or the first file removed. When that is refused, the error told is the write's."""
    real_open, opened = Path.open, []

    class Fails(io.FileIO):
        def write(self, data):
            raise OSError(errno.ENOSPC, NO_SPACE)

    def refuse(*args, **kwargs):
        raise PermissionError(errno.EACCES, "Permission denied")

    def open_(path, mode="r", *args, **kwargs):
        if mode != "wb":
            return real_open(path, mode, *args, **kwargs)
        opened.append(path)
        if len(opened) > 1:
            return refuse() if refused else real_open(path, mode, *args, **kwargs)
        return io.BufferedWriter(Fails(path, mode))

    if earlier is None:
        writer.file.unlink()
    with monkeypatch.context() as patch, pytest.raises(OSError, match=NO_SPACE):
        patch.setattr(Path, "open", open_)
        if refused:
            patch.setattr(os, "unlink", refuse)
        writer.write(writer.file, b"a text\n")
    if refused:
        assert writer.file.read_bytes() == b""
    else:
        assert (writer.file.read_bytes() if writer.file.exists() else None) == earlier


def test_a_file_another_process_makes_meanwhile_is_not_taken_away(writer, monkeypatch):
    """It was not there when this run looked, and it cannot be opened."""
    real_open = Path.open

    def gone(*args, **kwargs):
        raise FileNotFoundError(errno.ENOENT, "No such file or directory")

    def open_(path, mode="r", *args, **kwargs):
        if mode == "wb":
            raise PermissionError(errno.EACCES, "Permission denied")
        return real_open(path, mode, *args, **kwargs)

    with monkeypatch.context() as patch, pytest.raises(PermissionError):
        patch.setattr(os, "stat", gone)
        patch.setattr(Path, "open", open_)
        writer.write(writer.file, b"a text\n")
    assert writer.file.read_bytes() == b"theirs\n"


def test_the_three_copies_are_one_function():
    scripts = [CAMPAIGN / "scripts" / "campaign-report.py", SHARED / "skf-preapply.py", SHARED / "skf-write-skill-brief.py"]
    assert len({inspect.getsource(_load(script)._write_whole) for script in scripts}) == 1


# --------------------------------------------------------------------------
# skf-github-fetch.py
# --------------------------------------------------------------------------


class _Cut:
    """A file on a disk with room for one byte. `late`: the error comes at the close, as for a small buffered write."""

    def __init__(self, path, mode, late, **kwargs):
        self.file, self.late = open(path, mode, **kwargs), late

    def __enter__(self):
        return self

    def write(self, data):
        self.file.write(data[:1])
        if not self.late:
            raise OSError(errno.ENOSPC, NO_SPACE)

    def __exit__(self, *_):
        self.file.close()
        if self.late:
            raise OSError(errno.ENOSPC, NO_SPACE)


@pytest.mark.parametrize("late", [False, True])
def test_a_fetched_file_that_does_not_fit_leaves_no_cut_copy(tmp_path, monkeypatch, late):
    fetch = _load(SHARED / "skf-github-fetch.py")
    monkeypatch.setattr(fetch, "_raw", lambda owner, repo, ref, path: (b"0123456789", ""))
    monkeypatch.setattr(fetch, "open", lambda path, mode: _Cut(path, mode, late) if path.name == "b.py" else open(path, mode),
                        raising=False)
    result = fetch.fetch("o", "r", "HEAD", ["a.py", "src/b.py", "c.py"], tmp_path)
    assert result["fetched"] == ["a.py", "c.py"]
    assert [f["path"] for f in result["failed"]] == ["src/b.py"] and NO_SPACE in result["failed"][0]["detail"]
    assert sorted(p.name for p in tmp_path.rglob("*.py")) == ["a.py", "c.py"]


def test_a_file_that_cannot_be_opened_is_left_alone(tmp_path, monkeypatch):
    fetch = _load(SHARED / "skf-github-fetch.py")
    monkeypatch.setattr(fetch, "_raw", lambda owner, repo, ref, path: (b"new", ""))
    file = tmp_path / "a.py"
    file.write_bytes(b"whole")
    file.chmod(0o444)
    if os.access(file, os.W_OK):
        pytest.skip("this user may write a read-only file")
    try:
        result = fetch.fetch("o", "r", "HEAD", ["a.py"], tmp_path)
        assert [f["path"] for f in result["failed"]] == ["a.py"]
        assert file.read_bytes() == b"whole"
    finally:
        file.chmod(0o644)


# --------------------------------------------------------------------------
# Setup Forge: the sidecar's preferences.yaml, and the .gitignore of the run root
# --------------------------------------------------------------------------


def _preferences(tmp_path: Path) -> SimpleNamespace:
    helper, file = _load(SHARED / "skf-seed-sidecar.py"), tmp_path / "forger-sidecar" / "preferences.yaml"
    seed = SHARED / "forger" / "preferences.yaml"

    def run() -> str:
        try:
            return helper.seed_preferences(file.parent, seed)
        except helper.SeedError as error:
            assert NO_SPACE in str(error) or "Permission denied" in str(error)
            return "failed"

    return SimpleNamespace(helper=helper, file=file, run=run, whole=seed.read_bytes())


def _run_root(tmp_path: Path) -> SimpleNamespace:
    helper, file = _load(SHARED / "skf-emit-result-envelope.py"), tmp_path / ".skf-run" / ".gitignore"
    return SimpleNamespace(helper=helper, file=file, whole=b"*\n",
                           run=lambda: helper.sweep_runs(file.parent, "skf-setup-")["gitignore"])


@pytest.fixture(params=[_preferences, _run_root], ids=["preferences", "run-root"])
def first(request, tmp_path):
    """A file Setup Forge creates once and then keeps: `run` gives created, kept or failed."""
    made = request.param(tmp_path)
    made.file.parent.mkdir()
    return made


@pytest.mark.parametrize("late", [False, True])
def test_a_file_setup_creates_that_does_not_fit_is_created_by_the_next_run(first, monkeypatch, late):
    with monkeypatch.context() as disk:
        disk.setattr(first.helper, "open", lambda path, mode, **kw: _Cut(path, mode, late, **kw), raising=False)
        assert first.run() == "failed"
    assert list(first.file.parent.iterdir()) == []
    assert first.run() == "created"
    assert first.file.read_bytes() == first.whole


@pytest.mark.parametrize("refused", [False, True])
def test_a_file_that_appears_before_setup_creates_it_is_never_touched(first, monkeypatch, refused):
    def open_(path, mode, **kwargs):
        first.file.write_bytes(b"mine\n")
        if refused:
            raise PermissionError(errno.EACCES, "Permission denied")
        return open(path, mode, **kwargs)

    monkeypatch.setattr(first.helper, "open", open_, raising=False)
    assert first.run() == ("failed" if refused else "kept")
    assert first.file.read_bytes() == b"mine\n"


# --------------------------------------------------------------------------
# campaign-state.py log
# --------------------------------------------------------------------------

STATE = CAMPAIGN / "scripts" / "campaign-state.py"
EARLIER = b"- 2026-01-01T00:00:00+00:00 (event) alpha failed\n- 2026-01-02T00:00:00+00:00 (auto) go on\n"


@pytest.fixture
def log(tmp_path):
    """`run(mode)` logs one entry with test_skf_whole_writes.py's driver and gives (exit code, stderr)."""
    driver = _load(Path(__file__).with_name("test_skf_whole_writes.py")).DRIVER
    file = tmp_path / "_campaign-decision-log.md"
    file.write_bytes(EARLIER)

    def run(mode: str = "", text: str = "beta: skipped, é") -> tuple[int, dict]:
        full = file.name if mode else "no file has this name"
        argv = [mode, full, "0", str(STATE), "log", "--log-file", str(file), "--type", "decision", "--text", text]
        proc = subprocess.run([sys.executable, "-X", "utf8", "-c", driver, *argv], capture_output=True, timeout=120)
        return proc.returncode, json.loads(proc.stderr or proc.stdout)

    return SimpleNamespace(file=file, run=run)


@pytest.mark.parametrize("mode", ["", "slow"])
def test_an_entry_arrives_whole(log, mode):
    code, said = log.run(mode)
    assert code == 0 and said["entry"].endswith(" (decision) beta: skipped, é")
    assert log.file.read_bytes() == EARLIER + said["entry"].encode() + b"\n"


@pytest.mark.parametrize("mode", ["full", "full none"])
def test_an_entry_that_does_not_fit_is_taken_off_the_log(log, mode):
    code, said = log.run(mode)
    assert (code, said["code"]) == (2, "write-failed") and said["error"].endswith(NO_SPACE)
    assert log.file.read_bytes() == EARLIER


@pytest.mark.parametrize("meanwhile", ["other", "kept"])
def test_a_part_that_stays_is_named_and_the_next_entry_has_a_line_of_its_own(log, meanwhile):
    """It stays when another process added a line since, and when the file cannot be cut."""
    code, said = log.run(f"full {meanwhile}")
    assert (code, said["code"]) == (2, "write-failed")
    assert NO_SPACE in said["error"] and said["error"].endswith(f"a part of the entry may be left in {log.file.as_posix()}")
    left = log.file.read_bytes()
    assert left.startswith(EARLIER + b"- 2") and (b"secrets.env\n" in left) == (meanwhile == "other")
    code, said = log.run()
    assert code == 0
    assert log.file.read_bytes() == left.rstrip(b"\n") + b"\n" + said["entry"].encode() + b"\n"


@pytest.mark.parametrize("earlier, start", [
    (None, b""), (b"", b""), (b"a line\n", b"a line\n"), (b"a line\r\n", b"a line\r\n"), (b"a line\r", b"a line\r\n"),
    (b"- 2026-01-01T00:00:00+00:00 (ev", b"- 2026-01-01T00:00:00+00:00 (ev\n"), (b"\xc3", b"\xc3\n")])
def test_an_entry_starts_on_a_line_of_its_own(log, earlier, start):
    log.file.unlink()
    if earlier is not None:
        log.file.write_bytes(earlier)
    code, said = log.run()
    assert code == 0 and said["entry"].startswith("- 2")
    assert log.file.read_bytes() == start + said["entry"].encode() + b"\n"


def test_an_entry_the_disk_refuses_at_the_flush_is_taken_off_too(log, monkeypatch, capsys):
    def fsync(fd):
        raise OSError(errno.ENOSPC, NO_SPACE)

    state = _load(STATE)
    monkeypatch.setattr(state.os, "fsync", fsync)
    assert state.main(["log", "--log-file", str(log.file), "--type", "event", "--text", "gamma"]) == 2
    assert json.loads(capsys.readouterr().err)["code"] == "write-failed"
    assert log.file.read_bytes() == EARLIER


@POSIX
def test_a_log_this_user_may_only_write_still_takes_an_entry(log):
    log.file.chmod(0o200)
    if os.access(log.file, os.R_OK):
        pytest.skip("this user may read a file of mode 0200")
    code, said = log.run()
    log.file.chmod(0o600)
    assert code == 0, said
    assert log.file.read_bytes() == EARLIER + said["entry"].encode() + b"\n"


@POSIX
def test_a_first_log_gets_the_mode_of_the_umask(log):
    log.file.unlink()
    umask = os.umask(0o002)
    try:
        assert log.run()[0] == 0
    finally:
        os.umask(umask)
    assert stat.S_IMODE(log.file.stat().st_mode) == 0o664
