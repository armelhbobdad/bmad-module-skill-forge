#!/usr/bin/env python3
"""Tests for skf-quick-batch.py, the on-disk state of a skf-quick-skill --batch run.

The batch file grammar is tested against the Input format example of
skf-quick-skill's references/batch-mode.md, and the summary file and the
event lines against the schema block and event formats of the Quick Skill
batch section of docs/workflows.md, which a caller reads (#1173), so the
helper and the pages cannot drift apart. Each subcommand runs in-process on a
temporary run folder; the outcome of a halted target is checked against
the exit code the shared emitter gives the same staged halt.json, and a
whole batch runs once through the script as a program.

skf-create-skill drives the same helper with `start --briefs`: every brief
is checked with the brief schema validator before the first one compiles, a
refused brief (or one that repeats an earlier brief's name) is recorded at
once as failed with its create-skill exit code, each set of briefs has a
batch run folder of its own, where a batch an ended session left is found
again and which another set's batch never touches, and create-skill's
batch-mode.md, load-brief.md and report.md hand each brief out and back
through it.
"""

from __future__ import annotations

import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SCRIPTS = REPO / "skills" / "bmod-skf" / "scripts"
SCRIPT = SCRIPTS / "skf-quick-batch.py"
EMITTER = SCRIPTS / "skf-emit-result-envelope.py"
SCHEMA = SCRIPTS / "schemas" / "skf-quick-skill-result-envelope.v1.json"
BATCH_MODE = REPO / "skills" / "skf-quick-skill" / "references" / "batch-mode.md"
DOCS = REPO / "docs" / "workflows.md"
CREATE_REFS = REPO / "skills" / "skf-create-skill" / "references"
CREATE_SCHEMA = SCRIPTS / "schemas" / "skf-create-skill-result-envelope.v1.json"

spec = importlib.util.spec_from_file_location("skf_quick_batch", SCRIPT)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


def _exit_codes() -> dict:
    return json.loads(SCHEMA.read_text(encoding="utf-8"))["$defs"]["skf-envelope"]["const"]["exit_codes"]


def _run(capsys, *argv) -> tuple[int, dict | None, str]:
    """main() in-process: (exit code, stdout JSON or None, stderr)."""
    code = mod.main(list(argv))
    out, err = capsys.readouterr()
    return code, (json.loads(out) if out.strip() else None), err


def _stage(folder: Path, name: str, payload: dict) -> None:
    (folder / name).write_text(json.dumps(payload), encoding="utf-8")


def _halt(folder: Path, reason: str = "resolution-failure", package=None) -> None:
    _stage(folder, "halt.json", {"phase": "resolve-target", "halt_reason": reason, "reason": "it halted",
                                 "skill_package": package})


def _success(folder: Path, score=90, package="/skills/x/1.0.0/x") -> None:
    _stage(folder, "result-context.json", {"status": "success", "skill_package": package,
                                           "summary": {"quality_score": score}})


@pytest.fixture()
def batch(tmp_path):
    """A batch file of three targets and an empty batch run folder."""
    file = tmp_path / "targets.txt"
    file.write_text("lodash\ncognee@0.5.0 language=python\nhttps://github.com/foo/bar\n", encoding="utf-8")
    run_dir = tmp_path / ".skf-run" / "skf-quick-skill-ab12cd34"
    run_dir.mkdir(parents=True)
    return file, run_dir


# --------------------------------------------------------------------------
# The batch file grammar
# --------------------------------------------------------------------------


def _documented_example() -> str:
    """The example batch file batch-mode.md's Input format section shows."""
    section = BATCH_MODE.read_text(encoding="utf-8").split("## Input format", 1)[1].split("## Execution", 1)[0]
    [block] = re.findall(r"^```\n(.*?)^```$", section, flags=re.M | re.S)
    return block


def test_the_documented_example_parses_as_batch_mode_says():
    targets = mod.parse_text(_documented_example())
    assert [(t["batch"], t["target"], t["language_hint"], t["scope_hint"]) for t in targets] == [
        (1, "lodash", None, None),
        (2, "@vercel/og", None, None),
        (3, "cognee@0.5.0", None, None),
        (4, "https://github.com/foo/bar", None, None),
        (5, "https://github.com/foo/bar@2.1.0-beta", None, None),
        (6, "lodash", "javascript", "src/"),
        (7, "cognee@0.5.0", "python", "cognee/api/"),
    ]


def test_the_documented_modifiers_are_the_helpers():
    section = BATCH_MODE.read_text(encoding="utf-8").split("Recognised per-line modifiers:", 1)[1]
    rows = re.findall(r"^\| `([a-z]+)=<[a-z]+>` \| Sets `([a-z_]+)`", section, flags=re.M)
    assert dict(rows) == mod.MODIFIERS


@pytest.mark.parametrize("line, expected", [
    ("  lodash  ", ("lodash", None, None)),
    ("requests==2.31.0", ("requests==2.31.0", None, None)),  # the version stays: parse-target splits it
    ("next@canary scope=packages/next", ("next@canary", None, "packages/next")),
    ("lodash LANGUAGE=javascript Scope=src/", ("lodash", "javascript", "src/")),
    ("lodash scope=src/a=b", ("lodash", None, "src/a=b")),
    ("lodash # a comment", ("lodash", None, None)),
    ("lodash scope=src/ # note", ("lodash", None, "src/")),
    ("lodash #note language=python", ("lodash", None, None)),
], ids=["spaces", "pypi-pin", "dist-tag-scope", "key-case", "value-with-equals", "trailing-comment",
        "comment-after-a-modifier", "comment-hides-the-rest"])
def test_a_line_is_a_target_and_its_modifiers(line, expected):
    [entry] = mod.parse_text(line)
    assert (entry["target"], entry["language_hint"], entry["scope_hint"]) == expected
    assert "error" not in entry


@pytest.mark.parametrize("line, word, wrong", [
    ("lodash language=", "language=", "has no value"),
    ("lodash language=js language=ts", "language=ts", "sets `language=` a second time"),
    ("lodash langauge=js", "langauge=js", "is no `language=` or `scope=` modifier"),
    ("zod lang=javascript", "lang=javascript", "is no `language=` or `scope=` modifier"),
    ("I want a skill for onboarding", "want", "is no `language=` or `scope=` modifier"),
], ids=["empty-value", "repeated-modifier", "misspelled-modifier", "unknown-key", "prose"])
def test_a_word_that_is_no_modifier_marks_its_line(line, word, wrong):
    """#1175: the line is marked, not taken whole as a target that fails only when the batch reaches it."""
    [entry] = mod.parse_text("# a comment\n\n" + line + "\n")
    target = line.split()[0]
    assert entry == {"batch": 1, "target": target, "language_hint": None, "scope_hint": None,
                     "error": f"line 3: `{word}` after the target `{target}` {wrong}"}


@pytest.mark.parametrize("line", ["", "   ", "# comment", "   # indented comment", "\t#tab"],
                         ids=["empty", "blank", "comment", "indented-comment", "tab-comment"])
def test_blank_and_comment_lines_are_skipped(line):
    assert mod.parse_text(line) == []


def test_crlf_and_a_byte_order_mark_are_read(tmp_path, capsys):
    file = tmp_path / "targets.txt"
    file.write_bytes(b"\xef\xbb\xbflodash\r\n# c\r\nnumpy language=python\r\n")
    code, out, _ = _run(capsys, "parse", str(file))
    assert code == 0
    assert [(t["batch"], t["target"], t["language_hint"]) for t in out["targets"]] == [
        (1, "lodash", None), (2, "numpy", "python")]


def test_an_unreadable_batch_file_is_refused(tmp_path, capsys):
    code, out, err = _run(capsys, "parse", str(tmp_path / "missing.txt"))
    assert (code, out) == (1, None)
    assert "cannot be read" in json.loads(err)["message"]
    bad = tmp_path / "latin1.txt"
    bad.write_bytes(b"caf\xe9\n")
    code, out, err = _run(capsys, "parse", str(bad))
    assert (code, out) == (1, None)
    assert "not UTF-8" in json.loads(err)["message"]


# --------------------------------------------------------------------------
# start and next
# --------------------------------------------------------------------------


def test_start_writes_every_target_pending(batch, capsys):
    file, run_dir = batch
    code, out, _ = _run(capsys, "start", str(file), "--run-dir", str(run_dir))
    assert code == 0
    assert out == {"status": "running", "input_file": str(file), "fail_fast": False, "targets_total": 3,
                   "recorded": 0, "resumed": False}
    lines = [json.loads(line) for line in (run_dir / "batch.jsonl").read_text(encoding="utf-8").splitlines()]
    assert lines[0]["event"] == "start" and lines[0]["status"] == "running"
    assert [(e["event"], e["batch"], e["status"]) for e in lines[1:]] == [
        ("target", 1, "pending"), ("target", 2, "pending"), ("target", 3, "pending")]


def test_start_again_on_the_same_file_changes_nothing(batch, capsys, monkeypatch):
    file, run_dir = batch
    _run(capsys, "start", str(file), "--run-dir", str(run_dir))
    _run(capsys, "next", "--run-dir", str(run_dir))
    _halt(run_dir / f"{run_dir.name}-1")
    _run(capsys, "record", "--run-dir", str(run_dir), "--batch", "1")
    before = (run_dir / "batch.jsonl").read_text(encoding="utf-8")
    monkeypatch.chdir(file.parent)  # the same file, named relative to the working folder
    code, out, _ = _run(capsys, "start", file.name, "--run-dir", str(run_dir))
    assert code == 0 and (out["resumed"], out["recorded"], out["targets_total"]) == (True, 1, 3)
    assert (run_dir / "batch.jsonl").read_text(encoding="utf-8") == before


def test_start_refuses_a_run_folder_that_holds_another_batch(batch, capsys, tmp_path):
    file, run_dir = batch
    _run(capsys, "start", str(file), "--run-dir", str(run_dir))
    other = tmp_path / "other.txt"
    other.write_text("numpy\n", encoding="utf-8")
    code, out, err = _run(capsys, "start", str(other), "--run-dir", str(run_dir))
    assert (code, out) == (1, None)
    refusal = json.loads(err)
    assert "a run folder of its own" in refusal["message"] and refusal["halt_reason"] == "input-invalid"


def test_a_refused_start_names_the_halt_the_batch_stops_with(tmp_path, capsys):
    """batch-mode.md §1 halts with the halt_reason start names: 4 for a folder it cannot write, else 2."""
    code, out, err = _run(capsys, "start", str(tmp_path / "missing.txt"), "--run-dir", str(tmp_path / "run"))
    assert (code, out) == (1, None)
    unreadable = json.loads(err)
    assert unreadable["halt_reason"] == "input-invalid" and "cannot be read" in unreadable["message"]
    file = tmp_path / "targets.txt"
    file.write_text("lodash\n", encoding="utf-8")
    blocker = tmp_path / "a-file"
    blocker.write_text("", encoding="utf-8")
    code, out, err = _run(capsys, "start", str(file), "--run-dir", str(blocker / "skf-quick-skill-x"))
    assert (code, out) == (1, None)
    unwritable = json.loads(err)
    assert unwritable["halt_reason"] == "write-failure" and "cannot be written" in unwritable["message"]
    codes = _exit_codes()
    assert (codes[unreadable["halt_reason"]], codes[unwritable["halt_reason"]]) == (2, 4)


def test_start_refuses_a_batch_with_a_bad_line_before_writing_anything(tmp_path, capsys):
    """#1175: batch-mode.md §1 halts with exit 2 before any target runs; parse marks the lines and refuses nothing."""
    file = tmp_path / "targets.txt"
    file.write_text("lodash\nzod lang=javascript\n# a comment\nlodash language=\nx language=a language=b\n"
                    "cognee scope=src/ # a note\n", encoding="utf-8")
    run_dir = tmp_path / ".skf-run" / "skf-quick-skill-ab12cd34"
    code, out, err = _run(capsys, "start", str(file), "--run-dir", str(run_dir))
    assert (code, out) == (1, None)
    refusal = json.loads(err)
    assert refusal["halt_reason"] == "input-invalid" and _exit_codes()["input-invalid"] == 2
    message = refusal["message"]
    for needle in ("the batch file has 3 lines with a word that is no modifier",
                   "line 2: `lang=javascript` after the target `zod`", "line 4: `language=` after the target `lodash`",
                   "line 5: `language=b` after the target `x`",
                   "write only `language=<lang>` and `scope=<path>`, each once and with a value, or a `#` comment",
                   "fix each line named and start the batch again"):
        assert needle in message, needle
    assert "line 1:" not in message and "line 6:" not in message and "more" not in message
    assert str(file) not in message, "batch-mode.md stages the file's path in details.batch_file"
    assert not run_dir.exists(), "no run folder and no batch.jsonl: no target runs"
    code, out, _ = _run(capsys, "parse", str(file))
    assert code == 0
    assert [(t["target"], t.get("error", "")[:7]) for t in out["targets"]] == [
        ("lodash", ""), ("zod", "line 2:"), ("lodash", "line 4:"), ("x", "line 5:"), ("cognee", "")]


def test_a_refused_start_names_every_bad_line(tmp_path, capsys):
    """#1175: the first five bad lines with their fault, every other one by number, so one round of fixes
    clears the file."""
    file = tmp_path / "targets.txt"
    file.write_text("".join(f"target{n} lang=x\n" for n in range(1, 7)), encoding="utf-8")
    code, _, err = _run(capsys, "start", str(file), "--run-dir", str(tmp_path / "run"))
    message = json.loads(err)["message"]
    assert code == 1 and message.startswith("the batch file has 6 lines with a word that is no modifier (")
    assert [int(n) for n in re.findall(r"line (\d+): ", message)] == [1, 2, 3, 4, 5]
    assert "`lang=x` after the target `target5` is no `language=` or `scope=` modifier; and line 6)." in message
    file.write_text("lodash\n" + "".join(f"target{n} lang=x\n" for n in range(2, 10)), encoding="utf-8")
    code, _, err = _run(capsys, "start", str(file), "--run-dir", str(tmp_path / "run"))
    message = json.loads(err)["message"]
    assert code == 1 and message.startswith("the batch file has 8 lines with a word that is no modifier (")
    assert "`target6` is no `language=` or `scope=` modifier; and lines 7, 8 and 9)." in message
    assert "more" not in message
    file.write_text("lodash\ntarget lang=x\n", encoding="utf-8")
    code, _, err = _run(capsys, "start", str(file), "--run-dir", str(tmp_path / "run"))
    assert json.loads(err)["message"].startswith("the batch file has 1 line with a word that is no modifier (line 2: ")


def test_start_keeps_the_absolute_path_so_another_working_folder_resumes(tmp_path, capsys, monkeypatch):
    first, second = tmp_path / "a", tmp_path / "b"
    (first / "lists").mkdir(parents=True)
    second.mkdir()
    file = first / "lists" / "targets.txt"
    file.write_text("lodash\n", encoding="utf-8")
    run_dir = tmp_path / "skf-quick-skill-rel"
    monkeypatch.chdir(first)
    code, out, _ = _run(capsys, "start", "lists/targets.txt", "--run-dir", str(run_dir))
    assert code == 0 and out["input_file"] == str(file)
    monkeypatch.chdir(second)
    code, out, _ = _run(capsys, "start", "../a/lists/targets.txt", "--run-dir", str(run_dir))
    assert code == 0 and out["resumed"] is True and out["input_file"] == str(file)
    _finish(run_dir, capsys, ["success"])
    _, event, _ = _run(capsys, "summarize", "--run-dir", str(run_dir), "--output-dir", str(tmp_path / "o"))
    assert json.loads(Path(event["summary_path"]).read_text(encoding="utf-8"))["input_file"] == str(file)


def test_next_hands_out_each_pending_target_with_its_own_run_folder(batch, capsys):
    file, run_dir = batch
    _run(capsys, "start", str(file), "--run-dir", str(run_dir))
    code, out, err = _run(capsys, "next", "--run-dir", str(run_dir))
    assert code == 0
    folder = run_dir / "skf-quick-skill-ab12cd34-1"
    assert out == {"status": "next", "batch": 1, "target": "lodash", "language_hint": None, "scope_hint": None,
                   "run_dir": folder.as_posix()}
    assert err == '{"batch":1,"target":"lodash","status":"start"}\n', "next prints the target's start event"
    assert folder.is_dir() and not any(folder.iterdir())
    # Until it is recorded, the same target comes back, its folder emptied (a restart).
    (folder / "decision.json").write_text("{}", encoding="utf-8")
    code, again, _ = _run(capsys, "next", "--run-dir", str(run_dir))
    assert again == out and not any(folder.iterdir())
    _success(folder)
    _run(capsys, "record", "--run-dir", str(run_dir), "--batch", "1")
    _, second, _ = _run(capsys, "next", "--run-dir", str(run_dir))
    assert (second["batch"], second["target"], second["language_hint"]) == (2, "cognee@0.5.0", "python")


@pytest.mark.parametrize("staged", ["halt.json", "result-context.json"])
def test_next_sends_an_ended_target_to_record_instead_of_running_it_again(batch, capsys, staged):
    """A compaction between a target's envelope and record: next never empties a staged payload."""
    file, run_dir = batch
    _run(capsys, "start", str(file), "--run-dir", str(run_dir))
    _, out, _ = _run(capsys, "next", "--run-dir", str(run_dir))
    folder = Path(out["run_dir"])
    (_halt if staged == "halt.json" else _success)(folder)
    code, again, err = _run(capsys, "next", "--run-dir", str(run_dir))
    assert (code, again, err) == (0, {"status": "record", "batch": 1}, "")
    assert (folder / staged).is_file(), "the staged payload stays for record"
    _, event, _ = _run(capsys, "record", "--run-dir", str(run_dir), "--batch", "1")
    assert event["status"] == ("fail" if staged == "halt.json" else "done")
    _, second, _ = _run(capsys, "next", "--run-dir", str(run_dir))
    assert (second["status"], second["batch"]) == ("next", 2)


def test_next_is_done_when_no_target_is_pending(tmp_path, capsys):
    file = tmp_path / "empty.txt"
    file.write_text("# nothing to do\n", encoding="utf-8")
    run_dir = tmp_path / "skf-quick-skill-empty"
    _run(capsys, "start", str(file), "--run-dir", str(run_dir))
    code, out, _ = _run(capsys, "next", "--run-dir", str(run_dir))
    assert (code, out) == (0, {"status": "done", "fail_fast_triggered": False})


def test_next_without_a_started_batch_is_refused(tmp_path, capsys):
    code, out, err = _run(capsys, "next", "--run-dir", str(tmp_path))
    assert (code, out) == (1, None) and "run start first" in json.loads(err)["message"]


# --------------------------------------------------------------------------
# record
# --------------------------------------------------------------------------


def _started(batch, capsys, *extra) -> tuple[Path, Path]:
    file, run_dir = batch
    _run(capsys, "start", str(file), "--run-dir", str(run_dir), *extra)
    _run(capsys, "next", "--run-dir", str(run_dir))
    return run_dir, run_dir / f"{run_dir.name}-1"


@pytest.mark.parametrize("reason", sorted(_exit_codes()))
def test_a_halt_is_recorded_with_the_exit_code_its_reason_maps_to(batch, capsys, reason):
    run_dir, folder = _started(batch, capsys)
    _halt(folder, reason, package="/skills/lodash/1.0.0/lodash" if reason == "write-failure" else None)
    code, event, _ = _run(capsys, "record", "--run-dir", str(run_dir), "--batch", "1")
    expected = _exit_codes()[reason]
    assert code == 0
    assert event == {"batch": 1, "target": "lodash", "status": "fail", "exit": expected, "error_code": reason}
    state = mod.load(run_dir)
    assert state["results"][1]["exit_code"] == expected
    assert folder.is_dir(), "a halted target keeps its run folder"


def test_a_success_is_recorded_with_its_score_and_its_folder_removed(batch, capsys):
    run_dir, folder = _started(batch, capsys)
    _success(folder, score=87.5, package="/skills/lodash/4.17.21/lodash")
    code, event, _ = _run(capsys, "record", "--run-dir", str(run_dir), "--batch", "1")
    assert (code, event) == (0, {"batch": 1, "target": "lodash", "status": "done", "exit": 0})
    result = mod.load(run_dir)["results"][1]
    assert (result["status"], result["quality_score"], result["skill_package"]) == (
        "success", 87.5, "/skills/lodash/4.17.21/lodash")
    assert not folder.exists()


def test_recording_twice_prints_the_same_event(batch, capsys):
    run_dir, folder = _started(batch, capsys)
    _halt(folder)
    first = _run(capsys, "record", "--run-dir", str(run_dir), "--batch", "1")
    lines = (run_dir / "batch.jsonl").read_text(encoding="utf-8")
    assert _run(capsys, "record", "--run-dir", str(run_dir), "--batch", "1") == first
    assert (run_dir / "batch.jsonl").read_text(encoding="utf-8") == lines


@pytest.mark.parametrize("setup, needle", [
    (lambda folder: None, "staged neither halt.json nor result-context.json"),
    (lambda folder: (folder / "halt.json").write_text("{not json", encoding="utf-8"), "holds no JSON object"),
    (lambda folder: _halt(folder, "no-such-reason"), "maps to no exit code"),
], ids=["nothing-staged", "broken-json", "unknown-reason"])
def test_record_refuses_what_it_cannot_read(batch, capsys, setup, needle):
    run_dir, folder = _started(batch, capsys)
    setup(folder)
    code, out, err = _run(capsys, "record", "--run-dir", str(run_dir), "--batch", "1")
    assert (code, out) == (1, None) and needle in json.loads(err)["message"]


@pytest.mark.parametrize("setup, needle", [
    (lambda folder: _halt(folder, "no-such-reason"), "maps to no exit code"),
    (lambda folder: (folder / "halt.json").write_text("{not json", encoding="utf-8"), "holds no JSON object"),
], ids=["unknown-reason", "broken-json"])
def test_next_hands_back_a_target_whose_record_failed(batch, capsys, setup, needle):
    """#903: a staged halt.json record cannot read fails a second record too and keeps the target pending, so next
    hands it back to record: batch-mode.md §3 halts the batch on the second failure instead of going back to §2."""
    run_dir, folder = _started(batch, capsys)
    setup(folder)
    lines = (run_dir / "batch.jsonl").read_text(encoding="utf-8")
    for _ in range(2):
        code, out, err = _run(capsys, "record", "--run-dir", str(run_dir), "--batch", "1")
        assert (code, out) == (1, None) and needle in json.loads(err)["message"]
    assert (run_dir / "batch.jsonl").read_text(encoding="utf-8") == lines, "no result was appended"
    assert mod.load(run_dir)["results"] == {}
    code, out, err = _run(capsys, "next", "--run-dir", str(run_dir))
    assert (code, out, err) == (0, {"status": "record", "batch": 1}, "")


def test_record_refuses_a_number_the_batch_does_not_hold(batch, capsys):
    run_dir, _ = _started(batch, capsys)
    code, out, err = _run(capsys, "record", "--run-dir", str(run_dir), "--batch", "9")
    assert (code, out) == (1, None) and "has no target 9" in json.loads(err)["message"]


def test_the_recorded_exit_code_is_the_emitters(batch, capsys):
    """record and the shared emitter read one halt.json into one exit code."""
    run_dir, folder = _started(batch, capsys)
    _halt(folder, "not-skf-output")
    proc = subprocess.run([sys.executable, str(EMITTER), "emit-halt", "--workflow", "skf-quick-skill",
                           "--run-dir", str(folder)], input=(folder / "halt.json").read_bytes(),
                          capture_output=True, check=False)
    assert proc.returncode == 0, proc.stderr
    envelope = json.loads(proc.stdout.decode("utf-8").split("SKF_QUICK_SKILL_RESULT_JSON: ", 1)[1])
    _, event, _ = _run(capsys, "record", "--run-dir", str(run_dir), "--batch", "1")
    assert event["exit"] == envelope["exit_code"] == 9
    assert event["error_code"] == envelope["halt_reason"] == envelope["error"]["code"]


def test_a_torn_last_line_is_skipped_and_the_next_outcome_kept(batch, capsys):
    run_dir, folder = _started(batch, capsys)
    with open(run_dir / "batch.jsonl", "ab") as fh:
        fh.write(b'{"event":"result","batch":1,"tar')  # a write cut short, no newline
    assert 1 not in mod.load(run_dir)["results"]
    _halt(folder)
    code, event, _ = _run(capsys, "record", "--run-dir", str(run_dir), "--batch", "1")
    assert code == 0 and event["status"] == "fail"
    # The outcome starts a line of its own, so it is saved: next never hands target 1 out again.
    assert mod.load(run_dir)["results"][1]["status"] == "error"
    _, nxt, _ = _run(capsys, "next", "--run-dir", str(run_dir))
    assert (nxt["status"], nxt["batch"]) == ("next", 2)
    assert (folder / "halt.json").is_file(), "the halted target's run folder is kept"


# --------------------------------------------------------------------------
# summarize
# --------------------------------------------------------------------------


def _finish(run_dir: Path, capsys, outcomes) -> None:
    """Run each pending target to the outcome given for it, in order."""
    for outcome in outcomes:
        _, nxt, _ = _run(capsys, "next", "--run-dir", str(run_dir))
        if nxt["status"] == "done":
            return
        folder = Path(nxt["run_dir"])
        if outcome == "success":
            _success(folder)
        else:
            _halt(folder, outcome)
        _run(capsys, "record", "--run-dir", str(run_dir), "--batch", str(nxt["batch"]))


@pytest.mark.parametrize("outcomes, status, exit_code", [
    (["success", "success", "success"], "success", 0),
    (["resolution-failure", "success", "not-skf-output"], "partial", 9),
    (["write-failure", "resolution-failure", "user-cancelled"], "failed", 6),
], ids=["all-succeed", "some-fail", "all-fail"])
def test_summarize_counts_and_takes_the_highest_failed_code(batch, capsys, tmp_path, outcomes, status, exit_code):
    file, run_dir = batch
    _run(capsys, "start", str(file), "--run-dir", str(run_dir))
    _finish(run_dir, capsys, outcomes)
    out_dir = tmp_path / "skills" / "_batch"
    code, event, _ = _run(capsys, "summarize", "--run-dir", str(run_dir), "--output-dir", str(out_dir))
    failed = sum(o != "success" for o in outcomes)
    assert code == 0
    assert {k: event[k] for k in ("batch_summary", "targets_total", "succeeded", "failed", "status",
                                  "fail_fast_triggered", "exit_code")} == {
        "batch_summary": True, "targets_total": 3, "succeeded": 3 - failed, "failed": failed,
        "status": status, "fail_fast_triggered": False, "exit_code": exit_code}
    assert "batch_file" not in event, "#904: a written summary is the batch's result, so no batch_file"
    summary = json.loads(Path(event["summary_path"]).read_text(encoding="utf-8"))
    assert summary == json.loads((out_dir / "quick-skill-batch-latest.json").read_text(encoding="utf-8"))
    assert (summary["skill"], summary["mode"], summary["status"], summary["exit_code"]) == (
        "skf-quick-skill", "batch", status, exit_code)
    assert summary["input_file"] == str(file)
    assert [r["batch"] for r in summary["results"]] == [1, 2, 3]
    assert set(summary["results"][0]) == {"batch", "target", "status", "exit_code", "skill_package",
                                          "error_code", "quality_score"}
    for result, outcome in zip(summary["results"], outcomes):
        if outcome == "success":
            assert (result["status"], result["quality_score"], result["error_code"]) == ("success", 90, None)
        else:
            assert (result["status"], result["error_code"], result["exit_code"]) == (
                "error", outcome, _exit_codes()[outcome])
    assert run_dir.exists() == (failed > 0), "the batch run folder is kept only when a target halted"


def test_a_batch_with_no_target_ends_at_once_as_a_success(tmp_path, capsys):
    """docs/workflows.md: an empty batch file is a success, targets_total 0 and exit code 0."""
    file = tmp_path / "empty.txt"
    file.write_text("# nothing to do\n\n", encoding="utf-8")
    run_dir = tmp_path / "skf-quick-skill-empty"
    _run(capsys, "start", str(file), "--run-dir", str(run_dir))
    assert _run(capsys, "next", "--run-dir", str(run_dir))[1] == {"status": "done", "fail_fast_triggered": False}
    code, event, _ = _run(capsys, "summarize", "--run-dir", str(run_dir), "--output-dir", str(tmp_path / "o"))
    assert code == 0
    assert (event["status"], event["targets_total"], event["succeeded"], event["failed"], event["exit_code"]) == (
        "success", 0, 0, 0, 0)
    assert json.loads(Path(event["summary_path"]).read_text(encoding="utf-8"))["results"] == []
    summary = _docs_section("**Batch summary file.**", "**Batch events.**")
    rule = summary.split("`status` resolves as:", 1)[1].split("\n", 1)[0]
    assert "a batch file with no target included (it ends at once, `targets_total` 0 and exit code `0`)" in rule


def _docs_section(start: str, end: str) -> str:
    """The text of docs/workflows.md from `start` to `end`, which follows it."""
    return DOCS.read_text(encoding="utf-8").split(start, 1)[1].split(end, 1)[0]


def _documented_summary() -> dict:
    """The JSON block the docs' Batch summary file paragraph shows as the schema."""
    section = _docs_section("**Batch summary file.**", "**Batch events.**")
    [block] = re.findall(r"^```json\n(.*?)^```$", section, flags=re.M | re.S)
    return json.loads(block)


def _documented_status(failed: int, succeeded: int) -> list[str]:
    """The statuses the docs' rule gives these counts, read from its `"<status>"` when `<test>` clauses."""
    summary = _docs_section("**Batch summary file.**", "**Batch events.**")
    rule = summary.split("`status` resolves as:", 1)[1].split("\n", 1)[0]
    counts, ops = {"failed": failed, "succeeded": succeeded}, {"==": int.__eq__, ">": int.__gt__}
    matched = []
    for status, test in re.findall(r'`"([a-z]+)"` when `([^`]+)`', rule):
        terms = [re.fullmatch(r"(failed|succeeded) (==|>) (\d+)", term) for term in test.split(" && ")]
        assert all(terms), test
        if all(ops[op](counts[name], int(n)) for name, op, n in (t.groups() for t in terms)):
            matched.append(status)
    return matched


@pytest.mark.parametrize("outcomes", [[], ["success"], ["success", "write-failure"], ["user-cancelled"]],
                         ids=["empty", "all-succeed", "some-fail", "all-fail"])
def test_the_status_is_the_one_the_documented_rule_gives(tmp_path, capsys, outcomes):
    file = tmp_path / "targets.txt"
    file.write_text("".join(f"target-{n}\n" for n in range(len(outcomes))), encoding="utf-8")
    run_dir = tmp_path / "skf-quick-skill-rule"
    _run(capsys, "start", str(file), "--run-dir", str(run_dir))
    _finish(run_dir, capsys, outcomes)
    _, event, _ = _run(capsys, "summarize", "--run-dir", str(run_dir), "--output-dir", str(tmp_path / "o"))
    assert _documented_status(event["failed"], event["succeeded"]) == [event["status"]]


def test_the_summary_file_has_the_documented_keys(batch, capsys, tmp_path):
    """The docs' schema block and the record summarize writes keep one shape."""
    file, run_dir = batch
    _run(capsys, "start", str(file), "--run-dir", str(run_dir))
    _finish(run_dir, capsys, ["success", "resolution-failure", "success"])
    _, event, _ = _run(capsys, "summarize", "--run-dir", str(run_dir), "--output-dir", str(tmp_path / "o"))
    written = json.loads(Path(event["summary_path"]).read_text(encoding="utf-8"))
    documented = _documented_summary()
    assert list(written) == list(documented)
    assert [list(r) for r in written["results"]] == [list(documented["results"][0])] * 3
    assert {r["status"] for r in written["results"]} <= set(documented["results"][0]["status"].split(" | "))
    assert written["status"] in documented["status"].split(" | ")


def test_fail_fast_stops_at_the_first_failure(batch, capsys, tmp_path):
    file, run_dir = batch
    _run(capsys, "start", str(file), "--run-dir", str(run_dir), "--fail-fast")
    _finish(run_dir, capsys, ["success", "write-failure", "success"])
    code, nxt, _ = _run(capsys, "next", "--run-dir", str(run_dir))
    assert nxt == {"status": "done", "fail_fast_triggered": True}
    code, event, _ = _run(capsys, "summarize", "--run-dir", str(run_dir), "--output-dir", str(tmp_path / "out"))
    assert (event["targets_total"], event["succeeded"], event["failed"], event["status"],
            event["fail_fast_triggered"], event["exit_code"]) == (2, 1, 1, "partial", True, 4)


def test_fail_fast_on_the_last_target_triggers_nothing(tmp_path, capsys):
    file = tmp_path / "one.txt"
    file.write_text("lodash\n", encoding="utf-8")
    run_dir = tmp_path / "skf-quick-skill-one"
    _run(capsys, "start", str(file), "--run-dir", str(run_dir), "--fail-fast")
    _finish(run_dir, capsys, ["resolution-failure"])
    _, event, _ = _run(capsys, "summarize", "--run-dir", str(run_dir), "--output-dir", str(tmp_path / "out"))
    assert (event["status"], event["fail_fast_triggered"], event["exit_code"]) == ("failed", False, 3)


def test_summarize_refuses_while_targets_are_pending(batch, capsys, tmp_path):
    file, run_dir = batch
    _run(capsys, "start", str(file), "--run-dir", str(run_dir))
    _finish(run_dir, capsys, ["success"])
    code, out, err = _run(capsys, "summarize", "--run-dir", str(run_dir), "--output-dir", str(tmp_path / "o"))
    assert (code, out) == (1, None) and "2 target(s) of the batch are still pending" in json.loads(err)["message"]


def test_summarize_twice_prints_the_same_event(batch, capsys, tmp_path):
    file, run_dir = batch
    _run(capsys, "start", str(file), "--run-dir", str(run_dir))
    _finish(run_dir, capsys, ["resolution-failure", "success", "success"])
    first = _run(capsys, "summarize", "--run-dir", str(run_dir), "--output-dir", str(tmp_path / "o"))
    assert _run(capsys, "summarize", "--run-dir", str(run_dir), "--output-dir", str(tmp_path / "o")) == first
    assert len(list((tmp_path / "o").glob("quick-skill-batch-2*.json"))) == 1


def test_a_removed_batch_folder_points_to_its_per_batch_summary(batch, capsys, tmp_path):
    """#889: the message names the per-batch file whose input_file is this batch's, never the -latest copy alone."""
    file, run_dir = batch
    out_dir = tmp_path / "o"
    _run(capsys, "start", str(file), "--run-dir", str(run_dir))
    _finish(run_dir, capsys, ["success", "success", "success"])
    _, event, _ = _run(capsys, "summarize", "--run-dir", str(run_dir), "--output-dir", str(out_dir))
    code, out, err = _run(capsys, "summarize", "--run-dir", str(run_dir), "--output-dir", str(out_dir))
    assert (code, out) == (1, None)
    message = json.loads(err)["message"]
    assert (out_dir / "quick-skill-batch-latest.json").as_posix() in message
    assert (f"its summary is the quick-skill-batch-<YYYYMMDD-HHmmss>.json in {out_dir.as_posix()} whose input_file "
            "names its batch file") in message
    assert "holds the last batch summary written, which may be another batch's" in message
    # the file the message points to is this batch's: its input_file is the batch file
    assert json.loads(Path(event["summary_path"]).read_text(encoding="utf-8"))["input_file"] == str(file.absolute())
    # a Create Skill batch folder points to the file whose input_briefs name its briefs
    with pytest.raises(mod.BatchError) as refused:
        mod.cmd_summarize(tmp_path / "skf-create-skill-batch-0123456789ab", out_dir)
    assert (f"its summary is the create-skill-batch-<YYYYMMDD-HHmmss>.json in {out_dir.as_posix()} whose "
            "input_briefs name its briefs") in str(refused.value)


def test_a_batch_cut_off_before_summarize_leaves_the_earlier_latest_summary(tmp_path, capsys):
    """#889: batch B, cut off after `next` handed out its second target, printed no batch_summary event and wrote
    no summary, so the output folder holds batch A's files alone and the -latest copy is A's summary."""
    out = tmp_path / "o"
    file_a = tmp_path / "a.txt"
    file_a.write_text("lodash\n", encoding="utf-8")
    run_a = tmp_path / "skf-quick-skill-a"
    _run(capsys, "start", str(file_a), "--run-dir", str(run_a))
    _finish(run_a, capsys, ["success"])
    _, event_a, _ = _run(capsys, "summarize", "--run-dir", str(run_a), "--output-dir", str(out))
    file_b = tmp_path / "b.txt"
    file_b.write_text("zod\nhono\nky\n", encoding="utf-8")
    run_b = tmp_path / "skf-quick-skill-b"
    _run(capsys, "start", str(file_b), "--run-dir", str(run_b))
    printed = []
    _, nxt, err = _run(capsys, "next", "--run-dir", str(run_b))
    printed.append(err)
    _success(Path(nxt["run_dir"]))
    _, _, err = _run(capsys, "record", "--run-dir", str(run_b), "--batch", str(nxt["batch"]), "--target", "stderr")
    printed.append(err)
    _, nxt, err = _run(capsys, "next", "--run-dir", str(run_b))
    printed.append(err)  # the session ends here: hono started, never recorded, and summarize never runs
    events = [json.loads(line) for chunk in printed for line in chunk.splitlines() if line.strip()]
    assert [(e["target"], e["status"]) for e in events] == [("zod", "start"), ("zod", "done"), ("hono", "start")]
    assert not any("batch_summary" in e for e in events), "B printed no batch_summary event: no batch result"
    assert sorted(p.name for p in out.iterdir()) == sorted([Path(event_a["summary_path"]).name,
                                                            "quick-skill-batch-latest.json"])
    latest = json.loads((out / "quick-skill-batch-latest.json").read_text(encoding="utf-8"))
    assert latest["input_file"] == str(file_a.absolute()) != str(file_b.absolute())
    assert [r["target"] for r in latest["results"]] == ["lodash"], "the -latest copy is A's, not B's"
    state_b = mod.load(run_b)
    assert state_b["summary"] is None
    assert sorted(state_b["results"]) == [1], "hono has a start event and no end event: it has no result"


def test_two_batches_that_end_in_one_second_keep_both_summaries(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(mod.time, "time", lambda: 1_790_000_000.0)
    paths = []
    for name in ("a", "b"):
        file = tmp_path / f"{name}.txt"
        file.write_text("lodash\n", encoding="utf-8")
        run_dir = tmp_path / f"skf-quick-skill-{name}"
        _run(capsys, "start", str(file), "--run-dir", str(run_dir))
        _finish(run_dir, capsys, ["success"])
        _, event, _ = _run(capsys, "summarize", "--run-dir", str(run_dir), "--output-dir", str(tmp_path / "o"))
        paths.append(Path(event["summary_path"]).name)
    stamp = mod._utc(1_790_000_000.0)[1]
    assert paths == [f"quick-skill-batch-{stamp}.json", f"quick-skill-batch-{stamp}-2.json"]


def test_a_summary_that_cannot_be_written_keeps_the_batch_file(batch, capsys, tmp_path):
    file, run_dir = batch
    _run(capsys, "start", str(file), "--run-dir", str(run_dir))
    _finish(run_dir, capsys, ["success", "success", "success"])
    blocker = tmp_path / "not-a-folder"
    blocker.write_text("", encoding="utf-8")
    code, event, _ = _run(capsys, "summarize", "--run-dir", str(run_dir), "--output-dir", str(blocker))
    assert code == 0 and event["summary_path"] is None
    assert event["warnings"][0].startswith("summary_write_failed:")
    assert (run_dir / "batch.jsonl").is_file(), "with no summary file, the batch file is the only record"
    # #889: with summary_path null, the event and batch.jsonl are the batch's result (docs/workflows.md)
    kept = mod.load(run_dir)
    assert kept["summary"]["summary_path"] is None and sorted(kept["results"]) == [1, 2, 3]
    # #904: the event names that batch file, and a batch summarized again prints the same event
    assert event["batch_file"] == (run_dir / "batch.jsonl").as_posix()
    assert Path(event["batch_file"]).is_file()
    again = _run(capsys, "summarize", "--run-dir", str(run_dir), "--output-dir", str(blocker))
    assert again == (code, event, "")


# --------------------------------------------------------------------------
# The events and the CLI
# --------------------------------------------------------------------------


def _documented_events() -> list[str]:
    section = _docs_section("**Batch events.**", "**Exception: `/skf-brief-skill`")
    return [line for block in re.findall(r"^```\n(.*?)^```$", section, flags=re.M | re.S)
            for line in block.splitlines()]


def _keys(line: str) -> list[str]:
    return re.findall(r'"([a-z_]+)":', line)


def test_the_printed_events_have_the_documented_keys(batch, capsys, tmp_path):
    documented = {tuple(_keys(line)) for line in _documented_events()}
    file, run_dir = batch
    _run(capsys, "start", str(file), "--run-dir", str(run_dir))
    _, nxt, start_line = _run(capsys, "next", "--run-dir", str(run_dir))
    start = json.loads(start_line)
    _halt(Path(nxt["run_dir"]))
    _, fail, _ = _run(capsys, "record", "--run-dir", str(run_dir), "--batch", "1")
    _finish(run_dir, capsys, ["success", "success"])
    _, summary, _ = _run(capsys, "summarize", "--run-dir", str(run_dir), "--output-dir", str(tmp_path / "o"))
    code = mod.main(["record", "--run-dir", str(run_dir), "--batch", "2"])
    done = json.loads(capsys.readouterr().out)
    assert code == 0
    for event in (start, fail, done, summary):
        assert tuple(event) in documented, event


def test_the_null_summary_event_has_the_documented_keys(batch, capsys, tmp_path):
    """#904: an event whose summary_path is null prints warnings and batch_file, in a documented order."""
    documented = {tuple(_keys(line)) for line in _documented_events()}
    file, run_dir = batch
    _run(capsys, "start", str(file), "--run-dir", str(run_dir))
    _finish(run_dir, capsys, ["success", "success", "success"])
    blocker = tmp_path / "not-a-folder"
    blocker.write_text("", encoding="utf-8")
    _, event, _ = _run(capsys, "summarize", "--run-dir", str(run_dir), "--output-dir", str(blocker))
    assert event["summary_path"] is None
    assert tuple(event) in documented, event
    assert tuple(event)[-3:] == ("summary_path", "warnings", "batch_file")


@pytest.mark.parametrize("refused, warning, meaning", [
    ("latest", "summary_write_failed", "`summary_write_failed` means only the `-latest` copy failed"),
    ("summary-line", "batch_file_write_failed",
     "`batch_file_write_failed` that only the summary line could not be added to `{batch_dir}/batch.jsonl`"),
], ids=["latest-copy", "summary-line"])
def test_a_set_summary_path_beside_a_warning_is_documented(batch, capsys, tmp_path, monkeypatch, refused,
                                                           warning, meaning):
    """A -latest copy or a batch.jsonl summary line that could not be written leaves summary_path set and
    adds a warning: the docs' Batch events show that event and name both warnings."""
    documented = {tuple(_keys(line)) for line in _documented_events()}
    file, run_dir = batch
    _run(capsys, "start", str(file), "--run-dir", str(run_dir))
    _finish(run_dir, capsys, ["success", "success", "success"])
    write_json, append = mod._write_json, mod._append

    def refuse_latest(path, value):
        if path.name.endswith("-latest.json"):
            raise OSError(28, "No space left on device")
        write_json(path, value)

    def refuse_summary_line(folder, entry):
        if entry.get("event") == "summary":
            raise OSError(28, "No space left on device")
        append(folder, entry)

    if refused == "latest":
        monkeypatch.setattr(mod, "_write_json", refuse_latest)
    else:
        monkeypatch.setattr(mod, "_append", refuse_summary_line)
    code, event, _ = _run(capsys, "summarize", "--run-dir", str(run_dir), "--output-dir", str(tmp_path / "o"))
    assert code == 0 and event["summary_path"] is not None and Path(event["summary_path"]).is_file()
    assert len(event["warnings"]) == 1 and event["warnings"][0].startswith(f"{warning}:")
    assert "batch_file" not in event
    assert tuple(event) in documented, event
    section = _docs_section("**Batch events.**", "**Exception: `/skf-brief-skill`")
    assert meaning in section
    assert "The file `summary_path` names stays the batch's result." in section


@pytest.mark.parametrize("cmd", ["record", "summarize"])
def test_target_stderr_prints_the_event_on_stderr(batch, capsys, tmp_path, cmd):
    """batch-mode.md §3 and §4 pass --target stderr: the helper prints the event, the agent types none."""
    run_dir, folder = _started(batch, capsys)
    _halt(folder)
    if cmd == "summarize":
        _run(capsys, "record", "--run-dir", str(run_dir), "--batch", "1")
        _finish(run_dir, capsys, ["success", "success"])
        argv = ["summarize", "--run-dir", str(run_dir), "--output-dir", str(tmp_path / "o")]
    else:
        argv = ["record", "--run-dir", str(run_dir), "--batch", "1"]
    code = mod.main([*argv, "--target", "stderr"])
    out, err = capsys.readouterr()
    assert (code, out) == (0, "")
    assert json.loads(err) == _run(capsys, *argv)[1], "the same line the default prints on stdout"
    assert err.count("\n") == 1


def test_the_script_runs_a_batch_as_a_program(batch, tmp_path):
    """The calls batch-mode.md makes, in order: each result and event is one compact ASCII line."""
    file, run_dir = batch

    def line(raw: bytes) -> dict:
        text = raw.decode("ascii")
        value = json.loads(text)
        assert text.rstrip("\r\n") == json.dumps(value, separators=(",", ":")), "one compact ASCII line"
        return value

    def run(*argv) -> tuple[dict | None, dict | None]:
        proc = subprocess.run([sys.executable, str(SCRIPT), *argv], capture_output=True, check=False)
        assert proc.returncode == 0, proc.stderr
        return (line(proc.stdout) if proc.stdout else None), (line(proc.stderr) if proc.stderr else None)

    run("start", str(file), "--run-dir", str(run_dir))
    for n in (1, 2, 3):
        nxt, start = run("next", "--run-dir", str(run_dir))
        assert nxt["batch"] == n and start == {"batch": n, "target": nxt["target"], "status": "start"}
        _success(Path(nxt["run_dir"]))
        out, done = run("record", "--run-dir", str(run_dir), "--batch", str(n), "--target", "stderr")
        assert out is None and done["status"] == "done"
    out, summary = run("summarize", "--run-dir", str(run_dir), "--output-dir", str(tmp_path / "o"),
                       "--target", "stderr")
    assert out is None and (summary["status"], summary["exit_code"]) == ("success", 0)


def test_a_bad_argument_is_a_usage_error(capsys):
    with pytest.raises(SystemExit) as exc:
        mod.main(["record", "--run-dir", "x", "--batch", "one"])
    assert exc.value.code == 2


# --------------------------------------------------------------------------
# skf-create-skill: a batch of briefs, each validated before the first compiles
# --------------------------------------------------------------------------

VALID_BRIEF = (
    "name: {name}\nversion: 1.0.0\nsource_repo: https://github.com/foo/bar\nlanguage: python\n"
    "description: Compiles things from sources.\nforge_tier: Forge\ncreated: '2026-05-15'\n"
    "created_by: armel\nscope:\n  type: public-api\n  include: ['src/**']\n  exclude: []\n  notes: ''\n"
)


def _create_codes() -> dict:
    return json.loads(CREATE_SCHEMA.read_text(encoding="utf-8"))["$defs"]["skf-envelope"]["const"]["exit_codes"]


@pytest.fixture()
def forge(tmp_path):
    """A forge data folder: two valid briefs, one the schema refuses, one
    that is no YAML mapping, and a brief in a hidden folder that never counts."""
    root = tmp_path / "forge-data"
    for name in ("alpha", "beta"):
        (root / name).mkdir(parents=True)
        (root / name / "skill-brief.yaml").write_bytes(VALID_BRIEF.format(name=name).encode("utf-8"))
    (root / "gamma").mkdir()
    (root / "gamma" / "skill-brief.yaml").write_bytes(VALID_BRIEF.format(name="Bad Name").encode("utf-8"))
    (root / "delta").mkdir()
    (root / "delta" / "skill-brief.yaml").write_bytes(b"- just\n- a list\n")
    (root / "alpha" / ".skf-temporal").mkdir()
    (root / "alpha" / ".skf-temporal" / "skill-brief.yaml").write_bytes(b"name: hidden\n")
    return root, tmp_path / "_bmad-output" / ".skf-run"


def _start(capsys, run_root: Path, *briefs: str) -> tuple[int, dict | None, str]:
    return _run(capsys, "start", "--briefs", *briefs, "--run-root", str(run_root))


def _briefs(root: Path, *names: str) -> list[str]:
    return [(root / n / "skill-brief.yaml").as_posix() for n in names]


def test_briefs_are_validated_before_the_first_compiles(forge, capsys):
    root, run_root = forge
    code, out, _ = _start(capsys, run_root, str(root))
    assert code == 0
    assert out["workflow"] == "skf-create-skill" and out["resumed"] is False and "replaced" not in out
    run_dir = Path(out["batch_dir"])
    assert run_dir.parent == run_root and re.fullmatch(r"skf-create-skill-batch-[0-9a-f]{12}", run_dir.name)
    # the folder's briefs at any depth, in path order, hidden folders left out
    assert out["input_briefs"] == _briefs(root, "alpha", "beta", "delta", "gamma")
    assert (out["targets_total"], out["recorded"]) == (4, 2)
    rejected = {Path(r["target"]).parent.name: r for r in out["rejected"]}
    assert set(rejected) == {"delta", "gamma"}
    assert rejected["delta"]["error_code"] == "brief-malformed"
    assert rejected["gamma"]["error_code"] == "brief-invalid"
    assert rejected["gamma"]["message"].startswith("Brief validation failed")
    # only the valid briefs are handed out
    handed = []
    while True:
        _, nxt, _ = _run(capsys, "next", "--run-dir", str(run_dir))
        if nxt["status"] == "done":
            break
        handed.append(Path(nxt["target"]).parent.name)
        # named after the batch's start, so its run_id is this brief's in this batch only
        assert re.fullmatch(rf"skf-create-skill-batch-\d{{8}}-\d{{6}}-{nxt['batch']}", Path(nxt["run_dir"]).name)
        assert Path(nxt["run_dir"]).parent == run_dir
        _stage(Path(nxt["run_dir"]), "result-context.json",
               {"status": "partial", "skill_package": f"/skills/{handed[-1]}/1.0.0/{handed[-1]}",
                "summary": {"skill_name": handed[-1]}})
        _run(capsys, "record", "--run-dir", str(run_dir), "--batch", str(nxt["batch"]))
    assert handed == ["alpha", "beta"]


def test_a_brief_batch_summary_counts_the_refused_briefs(forge, capsys, tmp_path):
    root, run_root = forge
    run_dir = Path(_start(capsys, run_root, str(root))[1]["batch_dir"])
    for _ in range(2):
        _, nxt, _ = _run(capsys, "next", "--run-dir", str(run_dir))
        _success(Path(nxt["run_dir"]), score=None)
        _run(capsys, "record", "--run-dir", str(run_dir), "--batch", str(nxt["batch"]))
    output = tmp_path / "skills" / "_batch"
    code, event, _ = _run(capsys, "summarize", "--run-dir", str(run_dir), "--output-dir", str(output))
    assert code == 0
    assert (event["status"], event["succeeded"], event["failed"]) == ("partial", 2, 2)
    assert event["exit_code"] == _create_codes()["brief-invalid"] == 2
    summary = json.loads((output / "create-skill-batch-latest.json").read_text(encoding="utf-8"))
    assert summary["skill"] == "skf-create-skill" and "input_file" not in summary
    assert summary["input_briefs"] == _briefs(root, "alpha", "beta", "delta", "gamma")
    assert {(r["status"], r["error_code"]) for r in summary["results"]} == {
        ("success", None), ("error", "brief-malformed"), ("error", "brief-invalid")}
    assert Path(event["summary_path"]).name.startswith("create-skill-batch-")
    assert run_dir.exists(), "a batch with a failed brief keeps its run folder"


@pytest.mark.parametrize("reason", ["tier1-not-preserved", "source-not-found", "not-skf-output", "write-failed"])
def test_a_brief_halt_is_recorded_with_the_create_skill_code(forge, capsys, reason):
    """A HARD HALT ends its brief: the batch records the create-skill exit code
    its halt_reason maps to and hands out the next brief."""
    root, run_root = forge
    run_dir = Path(_start(capsys, run_root, *_briefs(root, "alpha", "beta"))[1]["batch_dir"])
    _, nxt, _ = _run(capsys, "next", "--run-dir", str(run_dir))
    _stage(Path(nxt["run_dir"]), "halt.json", {"phase": "validate", "halt_reason": reason, "reason": "x",
                                                "summary": {"halt_reason": reason, "evidence_report": None}})
    code, event, _ = _run(capsys, "record", "--run-dir", str(run_dir), "--batch", "1")
    assert code == 0 and event["status"] == "fail" and event["exit"] == _create_codes()[reason]
    _, following, _ = _run(capsys, "next", "--run-dir", str(run_dir))
    assert (following["status"], following["batch"]) == ("next", 2)


def test_the_same_briefs_resume_and_other_briefs_leave_them_alone(forge, capsys):
    root, run_root = forge
    briefs = _briefs(root, "alpha", "beta")
    _, first, _ = _start(capsys, run_root, *briefs)
    run_dir = Path(first["batch_dir"])
    _, nxt, _ = _run(capsys, "next", "--run-dir", str(run_dir))
    _success(Path(nxt["run_dir"]))
    _run(capsys, "record", "--run-dir", str(run_dir), "--batch", "1")
    _, nxt, _ = _run(capsys, "next", "--run-dir", str(run_dir))
    second = Path(nxt["run_dir"])
    # another set of briefs, from another terminal: a batch folder of its own
    code, other, _ = _start(capsys, run_root, *_briefs(root, "beta"))
    assert code == 0 and (other["resumed"], other["targets_total"]) == (False, 1)
    assert Path(other["batch_dir"]) != run_dir
    assert second.is_dir() and (run_dir / "batch.jsonl").is_file()
    # a session ended here: --batch with the same briefs goes on with brief 2, its first batch intact
    code, again, _ = _start(capsys, run_root, *briefs)
    assert code == 0 and (again["resumed"], again["recorded"], again["batch_dir"]) == (True, 1, run_dir.as_posix())
    _, nxt, _ = _run(capsys, "next", "--run-dir", str(run_dir))
    assert (nxt["batch"], nxt["target"]) == (2, briefs[1])
    _success(Path(nxt["run_dir"]))
    _, event, _ = _run(capsys, "record", "--run-dir", str(run_dir), "--batch", "2")
    assert event["status"] == "done"


def test_an_unfinished_batch_of_other_briefs_in_the_folder_is_refused(forge, capsys):
    """Never deleted: only a hand-made folder (or a hash collision) holds one."""
    root, run_root = forge
    run_dir = mod.brief_batch_dir(run_root, _briefs(root, "alpha"))
    run_dir.mkdir(parents=True)
    mod._append(run_dir, {"event": "start", "status": "running", "workflow": "skf-create-skill",
                          "input_briefs": _briefs(root, "beta"), "fail_fast": False})
    code, out, err = _start(capsys, run_root, *_briefs(root, "alpha"))
    assert (code, out) == (1, None) and json.loads(err)["halt_reason"] == "write-failed"
    assert "beta" in (run_dir / "batch.jsonl").read_text(encoding="utf-8")


def test_an_ended_brief_batch_gives_way_to_a_new_one(forge, capsys, tmp_path):
    root, run_root = forge
    _, first, _ = _start(capsys, run_root, *_briefs(root, "gamma"))
    _run(capsys, "summarize", "--run-dir", first["batch_dir"], "--output-dir", str(tmp_path / "o"))
    code, out, _ = _start(capsys, run_root, *_briefs(root, "gamma"))
    assert code == 0 and (out["resumed"], out["recorded"], out["batch_dir"]) == (False, 1, first["batch_dir"])


def test_an_ended_batch_that_cannot_be_emptied_is_a_write_failure(forge, capsys, tmp_path, monkeypatch):
    """A file another process holds open on Windows survives the removal:
    start never appends the new batch to the ended one's file."""
    root, run_root = forge
    _, first, _ = _start(capsys, run_root, *_briefs(root, "gamma"))
    _run(capsys, "summarize", "--run-dir", first["batch_dir"], "--output-dir", str(tmp_path / "o"))
    monkeypatch.setattr(mod, "_remove_tree", lambda path: None)
    code, out, err = _start(capsys, run_root, *_briefs(root, "gamma"))
    assert (code, out) == (1, None) and json.loads(err)["halt_reason"] == "write-failed"


def test_a_brief_that_repeats_a_name_is_refused(forge, capsys):
    """#594: two briefs of one name would compile into one skill folder, the
    second over the first, so the second is recorded as refused."""
    root, run_root = forge
    (root / "nested" / "alpha").mkdir(parents=True)
    (root / "nested" / "alpha" / "skill-brief.yaml").write_bytes(VALID_BRIEF.format(name="alpha").encode("utf-8"))
    code, out, _ = _start(capsys, run_root, *_briefs(root, "alpha", "beta", "nested/alpha"))
    assert code == 0
    [rejected] = out["rejected"]
    assert (rejected["batch"], rejected["error_code"]) == (3, "brief-invalid")
    assert "`alpha`" in rejected["message"] and _briefs(root, "alpha")[0] in rejected["message"]


def test_a_missing_brief_path_is_a_refused_brief_not_a_refused_batch(forge, capsys):
    root, run_root = forge
    missing = (root / "nope" / "skill-brief.yaml").as_posix()
    code, out, _ = _start(capsys, run_root, missing, *_briefs(root, "alpha"))
    assert code == 0 and [r["error_code"] for r in out["rejected"]] == ["brief-missing"]


def test_no_brief_found_refuses_the_batch(tmp_path, capsys):
    empty = tmp_path / "forge-data"
    empty.mkdir()
    run_root = tmp_path / ".skf-run"
    code, out, err = _start(capsys, run_root, str(empty))
    assert (code, out) == (1, None)
    assert json.loads(err)["halt_reason"] == "brief-missing"
    assert not run_root.exists()


@pytest.mark.parametrize("argv", [["start", "--run-dir", "x"], ["start", "f.txt", "--briefs", "b", "--run-root", "x"],
                                  ["start", "--briefs", "b", "--run-dir", "x"], ["start", "f.txt", "--run-root", "x"]],
                         ids=["neither", "both", "briefs-with-run-dir", "file-with-run-root"])
def test_start_takes_a_file_or_briefs(capsys, argv):
    code, out, err = _run(capsys, *argv)
    assert (code, out) == (1, None) and json.loads(err)["halt_reason"] == "input-invalid"


def _create(name: str) -> str:
    return (CREATE_REFS / name).read_text(encoding="utf-8")


def _section_of(text: str, start: str, end: str | None) -> str:
    assert start in text, start
    body = text[text.index(start):]
    return body[:body.index(end)] if end else body


def test_create_skill_batch_mode_drives_the_helper_in_order():
    """Start (every brief checked first), next, record, summarize, then the
    health check once: the loop the helper keeps on disk."""
    text = _create("batch-mode.md")
    start = _section_of(text, "### 1. Start the Batch", "### 2. ")
    assert ('uv run {quickBatchHelper} start --briefs {batch_paths} '
            '--run-root "{project-root}/_bmad-output/.skf-run"') in start
    assert "Bind `{batch_dir}` ← its `batch_dir`" in start
    assert "before any brief compiles" in start
    for reason in ("brief-missing", "helper-missing", "write-failed"):
        assert f"`{reason}`, phase `batch-mode`" in start, reason
    assert 'uv run {quickBatchHelper} next --run-dir "{batch_dir}"' in text
    assert 'uv run {quickBatchHelper} record --run-dir "{batch_dir}" --batch {batch} --target stderr' in text
    summary = _section_of(text, "### 4. Batch Summary", None)
    assert '--output-dir "{skills_output_folder}/_batch"' in summary
    assert "create-skill-batch-latest.json" in summary
    assert summary.index("summarize") < summary.index("{healthCheckStepFile}")
    assert "skf-create-skill-batch`" not in text, "each set of briefs has a folder of its own"
    assert "After a compaction, `{batch_dir}` is the parent folder of the brief's `{run_dir}`" in text
    assert mod.SUMMARY_STEMS[mod.CREATE_WORKFLOW] == "create-skill-batch"
    # every helper call but start has a way to end the batch when it fails
    for number in ("2", "3", "4"):
        section = _section_of(text, f"### {number}. ", f"### {int(number) + 1}. " if number != "4" else None)
        assert "**HARD HALT** (exit code 4, `write-failed`, phase `batch-mode`" in section, number


def test_create_skill_steps_hand_each_brief_back_to_the_batch():
    """load-brief takes the brief and run folder batch-mode.md hands out,
    report.md and every HARD HALT go back to its record, and no step keeps
    the old sidecar checkpoint."""
    skill = (REPO / "skills" / "skf-create-skill" / "SKILL.md").read_text(encoding="utf-8")
    assert "execute `references/batch-mode.md`" in _section_of(skill, "## On Activation", None)
    rules = _section_of(skill, "## Workflow Rules", "## Stages")
    assert "under `--batch` the halt ends only its brief: go to `references/batch-mode.md` §3" in rules
    load = _create("load-brief.md")
    assert "Under `--batch`, `references/batch-mode.md` §2 created it and bound `{run_dir}`" in load
    assert "**Under `--batch`:** `references/batch-mode.md` §2 handed out this brief as `{brief_path}`" in load
    report = _create("report.md")
    assert "go to `references/batch-mode.md` §3" in report
    for path in sorted(CREATE_REFS.rglob("*.md")) + [REPO / "skills" / "skf-create-skill" / "SKILL.md"]:
        body = path.read_text(encoding="utf-8")
        assert "batch-state.yaml" not in body and "current_index" not in body, path.name


def test_create_skill_offers_the_briefs_when_none_is_named():
    """#594: no brief path or name and no --batch: one brief loads, several
    are offered (headless halts with their names), none halts as before."""
    discover = _section_of(_create("load-brief.md"), "### 2. Discover Skill Brief", "### 3. ")
    selection = _section_of(discover, "**If no brief path, skill name or `--batch` was given:**", "**Bind")
    assert "`{forge_data_folder}/*/skill-brief.yaml`" in selection
    assert '"gate": "brief-selection", "decision": "only-brief"' in selection
    assert 'ask "Which brief should I compile?"' in selection
    assert "**HARD HALT** (exit code 2, `brief-missing`, phase `load-brief`" in selection
    assert "**None:** the halt below." in selection
    assert "**Brief:** `{brief_path}`" in _create("load-brief.md")


RARE_SEPARATORS = [  # what str.splitlines() also ends a line at, and no editor does
    "\x0b", "\x0c", "\x1c", "\x1d", "\x1e", "\x85", "\u2028", "\u2029"]


@pytest.mark.parametrize("sep", RARE_SEPARATORS, ids=ascii)
def test_a_rare_separator_starts_no_target(sep):
    """The rest of a comment after one was read as a target of its own."""
    assert [t["target"] for t in mod.parse_text(f"react # old{sep}vue\nlodash\n")] == ["react", "lodash"]


@pytest.mark.parametrize("sep", RARE_SEPARATORS, ids=ascii)
def test_a_rare_separator_parts_words_and_counts_as_no_line(sep):
    """A `language=` after one was read as a target, and each one before a bad line made its number too high."""
    [target] = mod.parse_text(f"hono{sep}language=typescript{sep}scope=src\n")
    assert (target["target"], target["language_hint"], target["scope_hint"]) == ("hono", "typescript", "src")
    [bad] = mod.parse_text(f"# old{sep}# older\nhono language\n")
    assert bad["error"].startswith("line 2: ")
