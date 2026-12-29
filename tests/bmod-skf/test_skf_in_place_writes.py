"""A full disk never costs the file a script writes over.

campaign-report.py, skf-preapply.py and `skf-write-skill-brief.py amend` (its .bak copy) opened their target in place,
which empties it before the first byte is written. They now share _write_whole, which writes in place too, but first the
part beyond the earlier end, and only when that fits over the earlier bytes. skf-github-fetch.py takes the cut copy of a
file it lists as failed away again. So does Setup Forge with a cut preferences.yaml and a cut .gitignore of the
run root, which every later run would keep, and `campaign-state.py log` with a cut entry.
"""

from __future__ import annotations

import contextlib
import errno
import importlib.util
import inspect
import json
import os
import stat
import subprocess
import sys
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
#   late     it says only at the flush that it is full
#   moves    it never writes in place: of the bytes over the earlier ones 5 fit, or, with `late`, none are flushed. What
#            is written after that fits
#   stopped  the run is killed at the first byte over the earlier ones
#   EINVAL, ENOTSUP  the error of a disk that knows no flush
#   open=, write=    the error it has for a file opened without being emptied, or for each byte written to one
#   with=, back=     with `moves`: its error in place of the full disk, and the one it has for what is written after that
#   dup              it opens a file that descriptor 1 or 2 has open as a copy of that descriptor, as macOS does /dev/stdout
# Room a file gives up when it is emptied goes to another process at once.
DRIVER = """
import errno, os, runpy, sys
mode, room, target, script = sys.argv[1].split(), int(sys.argv[2]), sys.argv[3], sys.argv[4]
sys.argv = sys.argv[4:]
real_open, real_write, real_fsync, ends, state = os.open, os.write, os.fsync, {}, {"over": 0, "flushed": 0, "failed": False}

errors = dict(word.split("=") for word in mode if "=" in word)

def fail(name):
    state["failed"] = True
    raise OSError(getattr(errno, name), "No space left on device" if name == "ENOSPC" else name)

def no_space():
    fail(errors.get("with", "ENOSPC"))

def open_(path, flags, *args, **kwargs):
    global room
    ours = flags & (os.O_WRONLY | os.O_RDWR) and target in ("*", os.path.realpath(path))
    if ours and "open" in errors:
        fail(errors["open"])
    if ours and "dup" in mode:
        return os.dup(next(fd for fd in (1, 2) if os.path.samestat(os.fstat(fd), os.stat(path))))
    fd = real_open(path, flags, *args, **kwargs)
    ends.pop(fd, None)
    if ours:
        ends[fd] = os.fstat(fd).st_size
        if flags & os.O_TRUNC:
            room = 0
    return fd

def write(fd, data):
    if fd not in ends:
        return real_write(fd, data)
    if "write" in errors:
        fail(errors["write"])
    at, left = os.lseek(fd, 0, os.SEEK_CUR), len(data)
    if at < ends[fd] and state["failed"] and "back" in errors:
        fail(errors["back"])
    if at < ends[fd] and "stopped" in mode:
        os._exit(9)
    if at < ends[fd] and not state["failed"]:
        if "moves" in mode and "late" not in mode:
            left = 5 - state["over"]
            state["over"] = 5
    elif at >= ends[fd] and "late" not in mode:
        left = room - at
    if left <= 0:
        no_space()
    return real_write(fd, bytes(data[:min(left, 7) if "slow" in mode else left]))

def fsync(fd):
    if fd in ends:
        for name in ("EINVAL", "ENOTSUP"):
            if name in mode:
                raise OSError(getattr(errno, name), name)
        state["flushed"] += 1
        if "late" in mode and not state["failed"] and (
                state["flushed"] == 2 if "moves" in mode else os.fstat(fd).st_size > room):
            no_space()
    real_fsync(fd)

os.open, os.write, os.fsync = open_, write, fsync
runpy.run_path(script, run_name="__main__")
"""
ENOUGH = 10**9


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
    template.write_text("# {{campaign_name}}\n" + "é, one line of the report\n" * 40, encoding="utf-8")
    file, context = tmp_path / "out" / "campaign-report.md", tmp_path / "context.json"
    file.parent.mkdir()
    argv = ["--state-file", state, "--template-file", template, "--output-file", file, "--context-file", context]
    return SimpleNamespace(script=script, argv=argv, stdin="", file=file, code=2, context=context,
                           earlier="# Spring\n\nA line somebody added.\n".encode())


def _preapply(tmp_path: Path, **entry) -> SimpleNamespace:
    entry = {"fingerprint": "OLD", "fix": "new words, é, " * 40, "severity": "low", **entry}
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
                     + "# a long comment that only the .bak copy keeps\n" * 20, encoding="utf-8")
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
        text = "# autumn\n" + "é, one line of the report\n" * 40
    return text.replace("\n", os.linesep).encode()


def _first(case) -> None:
    """The script writes a file that is not there yet."""
    if hasattr(case, "entry"):
        pytest.skip("it writes over files it has read")
    case.file.unlink()


# What a disk that is full does, with the room it has: some, none at all, or enough but never in place.
FULL = pytest.mark.parametrize("mode, room", [
    ("", 200), ("", 0), ("slow", 200), ("late", 200), ("moves", ENOUGH), ("moves late", ENOUGH)])


@pytest.mark.parametrize("mode", ["", "slow", "EINVAL", "ENOTSUP"])
def test_the_file_is_written_whole_with_room_for_no_more_than_itself(case, mode):
    expected, before = _written(case), case.files()
    code, said = case.run(mode, len(expected))
    assert code == 0, said
    assert case.file.read_bytes() == expected != case.earlier
    assert case.files() == before


@FULL
def test_a_full_disk_leaves_the_earlier_file(case, mode, room):
    before = case.files()
    code, said = case.run(mode, room)
    assert code == case.code and NO_SPACE in said
    assert case.file.read_bytes() == case.earlier
    assert case.files() == before


def test_the_earlier_bytes_are_written_over_last(case):
    """A run killed before that leaves them, with the rest of the new text behind."""
    expected = _written(case)
    assert case.run("stopped", room=200)[0] == case.code, "nothing is written over them when the rest does not fit"
    assert case.file.read_bytes() == case.earlier
    assert case.run("stopped")[0] == 9
    assert case.file.read_bytes() == case.earlier + expected[len(case.earlier):]


@pytest.mark.parametrize("mode", ["", "slow"])
def test_a_shorter_text_needs_no_room_and_leaves_no_rest_of_the_longer_one(case, mode):
    if hasattr(case, "entry"):
        case.entry["fix"], case.earlier = "", b"OLD\n" + case.earlier + b"OLD\n" * 3
        case.registry.write_text(json.dumps({"version": 1, "workarounds": [case.entry]}), encoding="utf-8")
        case.file.write_bytes(case.earlier)
        expected = _written(case)
    else:
        expected = _written(case)
        case.file.write_bytes(b"x" * (len(expected) + 500))
    code, said = case.run(mode, room=0)
    assert code == 0, said
    assert case.file.read_bytes() == expected


def test_an_empty_file_stays_an_empty_file_when_the_disk_is_full(case):
    if hasattr(case, "entry"):
        pytest.skip("it writes over files that hold a word it looks for")
    case.file.write_bytes(b"")
    code, said = case.run(room=200)
    assert code == case.code and NO_SPACE in said
    assert case.file.read_bytes() == b""


@pytest.mark.parametrize("mode, room", [("", 200), ("", 0), ("late", 200)])
def test_a_first_file_that_does_not_fit_is_not_left_cut(case, mode, room):
    _first(case)
    before = case.files()
    code, said = case.run(mode, room)
    assert code == case.code and NO_SPACE in said
    assert case.files() == before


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
@pytest.mark.parametrize("mode, room", [("", ENOUGH), ("", 200), ("moves", ENOUGH)])
def test_it_stays_the_same_file_with_its_owner_and_mode(case, tmp_path, mode, room):
    """So its other hard link still names it, and a second user's run does not take it from the first."""
    other = tmp_path / "other-name.md"
    os.link(case.file, other)
    group = next((gid for gid in os.getgroups() if gid != case.file.stat().st_gid), None)
    if group is not None:
        os.chown(case.file, -1, group)
    case.file.chmod(0o600)
    before = case.file.stat()
    case.run(mode, room)
    after = case.file.stat()
    assert (after.st_ino, after.st_uid, after.st_gid, after.st_mode) == (
        before.st_ino, before.st_uid, before.st_gid, before.st_mode)
    assert case.file.samefile(other)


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
def test_a_file_this_user_may_only_write_is_written_or_stays(case, room):
    if hasattr(case, "entry"):
        pytest.skip("it writes over files it has read")
    expected = _written(case) if room == ENOUGH else case.earlier
    case.file.chmod(0o200)
    if os.access(case.file, os.R_OK):
        pytest.skip("this user may read a file of mode 0200")
    code, said = case.run(room=room)
    case.file.chmod(0o600)
    assert code == (0 if room == ENOUGH else case.code), said
    assert case.file.read_bytes() == expected


@pytest.mark.parametrize("mode", ["moves with=EIO", "moves with=EDQUOT", "moves late with=EIO", "moves late with=EDQUOT"])
def test_any_error_over_the_earlier_bytes_puts_them_back(case, mode):
    code, said = case.run(mode)
    assert code == case.code and mode.split("=")[1] in said
    assert case.file.read_bytes() == case.earlier


def test_the_error_of_the_write_is_told_when_the_earlier_bytes_cannot_be_put_back(case):
    code, said = case.run("moves back=EROFS")
    assert code == case.code and NO_SPACE in said and "EROFS" not in said
    assert len(case.file.read_bytes()) == len(case.earlier), "what was behind them is cut off all the same"


@pytest.mark.parametrize("mode", ["open=EPERM", "write=EPERM", "write=ESPIPE"])
def test_a_disk_that_takes_a_file_only_emptied_or_in_order_gets_it_so(case, mode):
    """As before: a network folder can refuse the write that keeps the earlier bytes."""
    expected = _written(case)
    code, said = case.run(mode)
    assert code == 0, said
    assert case.file.read_bytes() == expected


@pytest.mark.parametrize("mode", [f"{at}={name}" for at in ("open", "write")
                                  for name in ("ENOSPC", "EDQUOT", "EFBIG", "EIO")])
def test_a_disk_with_no_room_or_a_fault_never_gets_the_file_emptied(case, mode):
    """`open=ENOSPC` is an overlay that has no room to copy the earlier file up."""
    code, said = case.run(mode)
    assert code == case.code and (NO_SPACE if "ENOSPC" in mode else mode.split("=")[1]) in said
    assert case.file.read_bytes() == case.earlier


@POSIX
def test_a_report_can_go_to_a_device(tmp_path):
    case = _campaign(tmp_path)
    case.argv[case.argv.index(case.file)] = "/dev/stdout"
    proc = subprocess.run([sys.executable, str(case.script), *map(str, case.argv)], capture_output=True, timeout=120)
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.startswith("# autumn\n".encode()) and b'"status":"success"' in proc.stdout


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
@pytest.mark.parametrize("stream", ["stdout", "stderr"])
def test_a_report_can_go_to_the_file_a_stream_of_the_run_goes_to(tmp_path, stream):
    """`--output-file /dev/stdout >> run.log`: the report is whole and the result line lands behind it, as before."""
    case = _campaign(tmp_path)
    case.argv[case.argv.index(case.file)] = f"/dev/{stream}"
    log = tmp_path / "run.log"
    log.write_bytes(b"a line of an earlier run\n" * 5)
    with open(log, "ab") as out:
        streams = {"stdout": subprocess.PIPE, "stderr": subprocess.PIPE, stream: out}
        proc = subprocess.run([sys.executable, "-X", "utf8", "-c", DRIVER, "dup", str(ENOUGH), str(log), str(case.script),
                               *map(str, case.argv)], timeout=120, **streams)
    assert proc.returncode == 0
    report, rest = log.read_bytes()[:len(_written(case))], log.read_bytes()[len(_written(case)):]
    assert report == _written(case) and json.loads(proc.stdout or rest)["status"] == "success"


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
def writer(tmp_path, monkeypatch):
    """_write_whole on a file that holds `theirs`; `full` lets every flush say that the disk is full."""
    module, file = _load(SHARED / "skf-preapply.py"), tmp_path / "file.md"
    file.write_bytes(b"theirs\n")

    def fsync(fd):
        raise OSError(errno.ENOSPC, NO_SPACE)

    return SimpleNamespace(write=module._write_whole, file=file, full=lambda: monkeypatch.setattr(os, "fsync", fsync))


def test_a_file_another_process_makes_meanwhile_is_not_taken_away(writer, monkeypatch):
    def stat_(path, **kwargs):
        raise FileNotFoundError(errno.ENOENT, "No such file or directory")

    writer.full()
    with monkeypatch.context() as patch, pytest.raises(OSError, match=NO_SPACE):
        patch.setattr(os, "stat", stat_)
        writer.write(writer.file, b"a longer text of this run\n")
    assert writer.file.read_bytes() == b"theirs\n"


def test_a_file_that_cannot_be_looked_at_is_an_error_and_is_not_written(writer, monkeypatch):
    def stat_(path, **kwargs):
        raise PermissionError(errno.EACCES, "Permission denied")

    with monkeypatch.context() as patch, pytest.raises(PermissionError):
        patch.setattr(os, "stat", stat_)
        writer.write(writer.file, b"a longer text of this run\n")
    assert writer.file.read_bytes() == b"theirs\n"


def test_a_text_cut_to_nothing_is_put_back_when_the_flush_fails(writer):
    writer.full()
    with pytest.raises(OSError, match=NO_SPACE):
        writer.write(writer.file, b"")
    assert writer.file.read_bytes() == b"theirs\n"


def test_the_earlier_bytes_are_put_back_when_the_file_cannot_be_cut(writer, monkeypatch):
    def ftruncate(fd, size):
        raise OSError(errno.EIO, "no cut")

    monkeypatch.setattr(os, "ftruncate", ftruncate)
    with pytest.raises(OSError, match="no cut"):
        writer.write(writer.file, b"new\n")
    assert writer.file.read_bytes() == b"theirs\n"


def test_a_write_refused_after_its_first_bytes_is_no_reason_to_empty_the_file(writer, monkeypatch):
    real, calls = os.write, []

    def write(fd, data):
        calls.append(fd)
        if len(calls) > 1:
            raise PermissionError(errno.EPERM, "Operation not permitted")
        return real(fd, bytes(data[:3]))

    with monkeypatch.context() as patch, pytest.raises(PermissionError):
        patch.setattr(os, "write", write)
        writer.write(writer.file, b"a longer text of this run\n")
    assert writer.file.read_bytes() == b"theirs\n"


def test_a_first_file_is_not_left_when_the_plain_write_fails_too(writer, monkeypatch):
    def refuse(*args):
        raise PermissionError(errno.EPERM, "Operation not permitted")

    def write_bytes(path, data):
        raise OSError(errno.ENOSPC, NO_SPACE)

    writer.file.unlink()
    with monkeypatch.context() as patch, pytest.raises(OSError, match=NO_SPACE):
        patch.setattr(os, "write", refuse)
        patch.setattr(Path, "write_bytes", write_bytes)
        writer.write(writer.file, b"a text\n")
    assert not writer.file.exists()


@pytest.mark.parametrize("flush, theirs, left", [
    (1, b"th", None),  # it cut the file: the whole text is written all the same
    (1, b"theirs, and much longer than the text of this run\n", None),
    (2, b"th", b"th"),  # it wrote last: its text stays, and is not made longer
])
def test_another_run_that_writes_meanwhile_leaves_no_hole_and_no_rest(writer, monkeypatch, flush, theirs, left):
    """What another run writes over the file while this one waits for the disk."""
    calls = []

    def fsync(fd):
        calls.append(fd)
        if len(calls) == flush:
            writer.file.write_bytes(theirs)

    monkeypatch.setattr(os, "fsync", fsync)
    writer.write(writer.file, b"a longer text of this run\n")
    assert writer.file.read_bytes() == (left or b"a longer text of this run\n")


def test_a_cut_that_meets_the_text_of_another_run_leaves_no_mix_of_the_two(writer, monkeypatch):
    real, calls = os.ftruncate, []

    def ftruncate(fd, size):
        calls.append(size)
        if len(calls) == 1:
            writer.file.write_bytes(b"the text of another run\n")
        real(fd, size)

    monkeypatch.setattr(os, "ftruncate", ftruncate)
    writer.write(writer.file, b"new\n")
    assert writer.file.read_bytes() == b"new\n"


def test_a_disk_that_takes_no_cut_and_says_nothing_does_not_hold_the_run(writer, monkeypatch):
    calls = []

    def ftruncate(fd, size):
        calls.append(size)
        assert len(calls) < 50, "the write goes round for ever"

    monkeypatch.setattr(os, "ftruncate", ftruncate)
    writer.write(writer.file, b"new\n")
    assert writer.file.read_bytes() == b"new\nrs\n"


def test_the_earlier_bytes_are_put_back_when_the_rest_cannot_be_cut_off(writer, monkeypatch):
    real, over = os.write, []

    def write(fd, data):
        if os.lseek(fd, 0, os.SEEK_CUR) == 0:
            over.append(fd)
            if len(over) == 1:
                return real(fd, bytes(data[:3]))
        elif len(over) == 1:
            over.append(fd)
            raise OSError(errno.ENOSPC, NO_SPACE)
        return real(fd, data)

    def ftruncate(fd, size):
        raise OSError(errno.EIO, "no cut")

    monkeypatch.setattr(os, "write", write)
    monkeypatch.setattr(os, "ftruncate", ftruncate)
    with pytest.raises(OSError, match=NO_SPACE):
        writer.write(writer.file, b"a longer text of this run\n")
    assert writer.file.read_bytes().startswith(b"theirs\n")


def test_a_shorter_text_that_another_run_wrote_last_is_not_made_longer(writer, monkeypatch):
    real = os.write

    def write(fd, data):
        first = os.lseek(fd, 0, os.SEEK_CUR) == 0
        count = real(fd, data)
        if first:
            writer.file.write_bytes(b"th")
        return count

    monkeypatch.setattr(os, "write", write)
    writer.write(writer.file, b"a longer text of this run\n")
    assert writer.file.read_bytes() == b"th"


@pytest.mark.parametrize("full", [False, True])
def test_the_file_is_closed_and_a_closed_stream_is_no_error(writer, monkeypatch, full):
    """Windows does not let a file go that is still open."""
    fstat, close, closed = os.fstat, os.close, []

    def no_stream(fd):
        if fd in (1, 2):
            raise OSError(errno.EBADF, "Bad file descriptor")
        return fstat(fd)

    if full:
        writer.full()
    with monkeypatch.context() as patch, pytest.raises(OSError, match=NO_SPACE) if full else contextlib.nullcontext():
        patch.setattr(os, "fstat", no_stream)
        patch.setattr(os, "close", lambda fd: closed.append(fd) or close(fd))
        writer.write(writer.file, b"a text\n")
    assert len(closed) == 1
    assert writer.file.read_bytes() == (b"theirs\n" if full else b"a text\n")


def test_a_file_that_could_not_be_read_is_not_emptied_in_place_of_put_back(writer, monkeypatch):
    real, calls = os.write, []

    def write(fd, data):
        if os.lseek(fd, 0, os.SEEK_CUR) < 7:
            calls.append(fd)
            if len(calls) > 1:
                raise OSError(errno.ENOSPC, NO_SPACE)
            return real(fd, bytes(data[:3]))
        return real(fd, data)

    def read_bytes(path):
        raise PermissionError(errno.EACCES, "Permission denied")

    with monkeypatch.context() as patch, pytest.raises(OSError, match=NO_SPACE):
        patch.setattr(os, "write", write)
        patch.setattr(Path, "read_bytes", read_bytes)
        writer.write(writer.file, b"a longer text of this run\n")
    assert writer.file.read_bytes() == b"a lirs\n"


def test_a_cut_back_does_not_make_the_file_longer(writer, monkeypatch):
    def fsync(fd):
        os.truncate(writer.file, 2)
        raise OSError(errno.ENOSPC, NO_SPACE)

    monkeypatch.setattr(os, "fsync", fsync)
    with pytest.raises(OSError, match=NO_SPACE):
        writer.write(writer.file, b"a longer text of this run\n")
    assert writer.file.read_bytes() == b"th"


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
