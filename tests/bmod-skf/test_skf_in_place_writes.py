"""A full disk never costs the file a script writes over.

campaign-report.py, skf-preapply.py and `skf-write-skill-brief.py amend` (its .bak copy) opened their target in place,
which empties it before the first byte is written. They now share _write_whole: a file beside the target, renamed over
it, and, where that cannot be done, the target written over in place and put back when the new data does not fit.
skf-github-fetch.py takes the cut copy of a file it lists as failed away again.
"""

from __future__ import annotations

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

# Runs a script on a disk that has room for ROOM bytes of any one file. MODE is what stands in the way of the file
# beside NAME: `one`, no room for both; `no-new`, the folder takes no new file; `mounted`, NAME cannot be replaced.
# With `stopped`, the run is killed at the first byte it writes over NAME itself. When NAME is emptied, another
# process takes its room at once.
DRIVER = """
import errno, os, runpy, stat, sys
mode, room, name, script = sys.argv[1], int(sys.argv[2]), sys.argv[3], sys.argv[4]
sys.argv = sys.argv[4:]
real_open, real_write, real_replace, opened, taken = os.open, os.write, os.replace, {}, []

def beside(path):
    return os.path.basename(os.fsdecode(path)) == name + ".skf-tmp"

def open_(path, flags, *args, **kwargs):
    if mode == "no-new" and beside(path):
        raise PermissionError(errno.EACCES, "Permission denied")
    fd = real_open(path, flags, *args, **kwargs)
    opened[fd] = os.fsdecode(path)
    if flags & os.O_TRUNC and os.path.basename(opened[fd]) == name:
        taken.append(name)
    return fd

def write(fd, data):
    if not stat.S_ISREG(os.fstat(fd).st_mode):
        return real_write(fd, data)
    itself = os.path.basename(opened.get(fd, "")) == name
    if mode == "stopped" and itself:
        os._exit(9)
    left = 0 if itself and taken else room - os.lseek(fd, 0, os.SEEK_CUR)
    if left <= 0 or (mode == "one" and beside(opened.get(fd, ""))):
        raise OSError(errno.ENOSPC, "No space left on device")
    return real_write(fd, bytes(data[:left]))

def replace(source, target):
    if mode == "mounted" and beside(source):
        raise OSError(errno.EBUSY, "Device or resource busy")
    real_replace(source, target)

os.open, os.write, os.replace = open_, write, replace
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


def _preapply(tmp_path: Path) -> SimpleNamespace:
    registry = tmp_path / "registry.yaml"
    registry.write_text(json.dumps({"version": 1, "workarounds": [
        {"fingerprint": "OLD", "fix": "new words, é, " * 40, "severity": "low"}]}), encoding="utf-8")
    file = tmp_path / "skill" / "SKILL.md"
    file.parent.mkdir()
    argv = ["--target-dir", file.parent, "--registry", registry]
    return SimpleNamespace(script=SHARED / "skf-preapply.py", argv=argv, stdin="", file=file, code=1,
                           earlier="# Skill\r\n\r\nOLD, and a hand-written line.\r\n".encode())


def _amend(tmp_path: Path) -> SimpleNamespace:
    brief = tmp_path / "forge" / "skill-brief.yaml"
    brief.parent.mkdir()
    brief.write_text("# why this brief is as it is\nname: demo\nscope:\n  type: public-api\n  include: [src/**]\n"
                     + "# a long comment that only the .bak copy keeps\n" * 20, encoding="utf-8")
    argv = ["amend", "--target", brief]
    return SimpleNamespace(script=SHARED / "skf-write-skill-brief.py", argv=argv, stdin=json.dumps({"include": ["lib/**"]}),
                           file=brief.with_name("skill-brief.yaml.bak"), code=2, brief=brief, earlier=b"# an earlier brief\n")


@pytest.fixture(params=[_campaign, _preapply, _amend], ids=["campaign-report", "preapply", "amend"])
def case(request, tmp_path):
    """One script, the file it writes over with its earlier bytes, and `run`, which gives (exit code, stderr)."""
    made = request.param(tmp_path)
    made.file.write_bytes(made.earlier)
    made.name = request.param.__name__[1:]

    def run(mode: str = "", room: int = ENOUGH) -> tuple[int, str]:
        name = Path(os.path.realpath(made.file)).name
        argv = [sys.executable, "-X", "utf8", "-c", DRIVER, mode, str(room), name, str(made.script), *map(str, made.argv)]
        proc = subprocess.run(argv, input=made.stdin.encode(), capture_output=True, timeout=120)
        return proc.returncode, proc.stderr.decode("utf-8")

    made.run = run
    made.files = lambda: sorted(p.name for p in made.file.parent.iterdir())
    return made


def _written(case) -> bytes:
    """What the script writes when nothing is in its way, by the rules of the write it replaced."""
    if case.name == "amend":
        return case.brief.read_bytes()
    if case.name == "preapply":
        text = case.earlier.decode().replace("\r\n", "\n").replace("OLD", "new words, é, " * 40)
    else:
        text = "# autumn\n" + "é, one line of the report\n" * 40
    return text.replace("\n", os.linesep).encode()


# Each way to write: a file beside it; no room for both; a folder that takes no new file; a file nothing can replace.
WAYS = pytest.mark.parametrize("mode", ["", "one", "no-new", "mounted"])


@WAYS
def test_the_file_is_written_whole(case, mode):
    expected, before = _written(case), case.files()
    code, said = case.run(mode)
    assert code == 0, said
    assert case.file.read_bytes() == expected != case.earlier
    assert case.files() == before


def test_the_file_itself_is_not_written_when_one_beside_it_can_replace_it(case):
    """A run killed while it writes leaves the earlier file. The longer file beside it is what such a run left."""
    case.file.with_name(case.file.name + ".skf-tmp").write_bytes(b"x" * 9000)
    expected = _written(case)
    code, said = case.run("stopped")
    assert code == 0, said
    assert case.file.read_bytes() == expected
    assert case.file.name + ".skf-tmp" not in case.files()


@WAYS
def test_a_full_disk_leaves_the_earlier_file(case, mode):
    before = case.files()
    code, said = case.run(mode, room=200)
    assert code == case.code and NO_SPACE in said
    assert case.file.read_bytes() == case.earlier
    assert case.files() == before


@WAYS
def test_a_shorter_text_leaves_no_rest_of_the_longer_one(case, mode):
    if case.name == "preapply":
        case.earlier = b"OLD\n" + case.earlier + b"OLD\n" * 3
        registry = Path(case.argv[-1])
        registry.write_text(json.dumps({"version": 1, "workarounds": [{"fingerprint": "OLD", "fix": ""}]}), encoding="utf-8")
        case.file.write_bytes(case.earlier)
        expected = case.earlier.decode().replace("\r\n", "\n").replace("OLD", "").replace("\n", os.linesep).encode()
    else:
        expected = _written(case)
        case.file.write_bytes(b"x" * (len(expected) + 500))
    code, said = case.run(mode)
    assert code == 0, said
    assert case.file.read_bytes() == expected


@pytest.mark.parametrize("mode", ["", "one"])
def test_a_first_file_that_does_not_fit_is_not_left_cut(case, mode):
    if case.name == "preapply":
        pytest.skip("it writes over files it has read")
    case.file.unlink()
    before = case.files()
    code, said = case.run(mode, room=200)
    assert code == case.code and NO_SPACE in said
    assert case.files() == before


@POSIX
@WAYS
@pytest.mark.parametrize("room", [ENOUGH, 200])
def test_the_file_keeps_its_mode(case, mode, room):
    case.file.chmod(0o640)
    case.run(mode, room)
    assert stat.S_IMODE(case.file.stat().st_mode) == 0o640


@POSIX
def test_a_first_file_gets_the_mode_of_the_umask(case):
    if case.name == "preapply":
        pytest.skip("it writes over files it has read")
    case.file.unlink()
    umask = os.umask(0o002)
    try:
        code, said = case.run()
    finally:
        os.umask(umask)
    assert code == 0, said
    assert stat.S_IMODE(case.file.stat().st_mode) == 0o664


@POSIX
@WAYS
@pytest.mark.parametrize("room", [ENOUGH, 200])
def test_a_link_stays_a_link_and_its_file_is_written(case, tmp_path, mode, room):
    real = tmp_path / "elsewhere" / "real.md"
    real.parent.mkdir()
    case.file.rename(real)
    case.file.symlink_to(real)
    expected = _written(case) if room == ENOUGH else case.earlier
    code, said = case.run(mode, room)
    assert code == (0 if room == ENOUGH else case.code), said
    assert case.file.is_symlink() and os.readlink(case.file) == str(real)
    assert real.read_bytes() == expected
    assert [p.name for p in real.parent.iterdir()] == ["real.md"]


@POSIX
@pytest.mark.parametrize("room", [ENOUGH, 200])
def test_a_second_hard_link_still_names_the_same_file(case, tmp_path, room):
    other = tmp_path / "other-name.md"
    os.link(case.file, other)
    expected = _written(case) if room == ENOUGH else case.earlier
    case.run(room=room)
    assert case.file.samefile(other) and other.read_bytes() == expected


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
def test_a_report_can_go_to_a_device(tmp_path):
    case = _campaign(tmp_path)
    case.argv[case.argv.index(case.file)] = "/dev/stdout"
    proc = subprocess.run([sys.executable, str(case.script), *map(str, case.argv)], capture_output=True, timeout=120)
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.startswith("# autumn\n".encode()) and b'"status":"success"' in proc.stdout


def test_a_payload_that_does_not_fit_leaves_no_file_for_step_11(tmp_path):
    """Step 11 takes its fallback only when the payload is missing; a cut one would break the emitter."""
    case = _campaign(tmp_path)
    case.context.write_text('{"status": "success"}', encoding="utf-8")
    argv = [sys.executable, "-X", "utf8", "-c", DRIVER, "", "100", "-", str(case.script), *map(str, case.argv)]
    proc = subprocess.run(argv, capture_output=True, timeout=120)
    assert proc.returncode == 2
    assert [json.loads(line)["code"] for line in proc.stderr.splitlines()] == ["WRITE_ERROR", "CONTEXT_WRITE_ERROR"]
    assert not case.context.exists()


def test_the_three_copies_are_one_function():
    scripts = [CAMPAIGN / "scripts" / "campaign-report.py", SHARED / "skf-preapply.py", SHARED / "skf-write-skill-brief.py"]
    assert len({inspect.getsource(_load(script)._write_whole) for script in scripts}) == 1


# --------------------------------------------------------------------------
# skf-github-fetch.py
# --------------------------------------------------------------------------


class _Cut:
    """A file on a disk with room for 4 bytes. `late`: the error comes at the close, as for a small buffered write."""

    def __init__(self, path, late):
        self.file, self.late = open(path, "wb"), late

    def __enter__(self):
        return self

    def write(self, data):
        self.file.write(data[:4])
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
    monkeypatch.setattr(fetch, "open", lambda path, mode: _Cut(path, late) if path.name == "b.py" else open(path, mode),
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
