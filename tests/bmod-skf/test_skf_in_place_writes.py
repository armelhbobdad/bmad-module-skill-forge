"""A full disk never costs the file a script writes over.

campaign-report.py, skf-preapply.py and `skf-write-skill-brief.py amend` (its .bak copy) opened their target in place,
which empties it before the first byte is written. They now share _write_whole: a file beside the target, renamed over
it, and, where that cannot be done, the target written over in place and put back when the new data does not fit.
skf-github-fetch.py takes the cut copy of a file it lists as failed away again. So does Setup Forge with a cut
preferences.yaml and a cut .gitignore of the run root, which every later run would keep, and `campaign-state.py log`
with a cut entry.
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
    (None, b""), (b"", b""), (b"a line\n", b"a line\n"), (b"a line\r\n", b"a line\r\n"),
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
