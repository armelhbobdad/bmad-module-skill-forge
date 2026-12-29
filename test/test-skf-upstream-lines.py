#!/usr/bin/env python3
"""The drift sentinel's line in Ferris's WS, Test Skill and Export Skill.

Pull request 4 of the 14.2 sentinel design shows the line `skf-drift-sentinel.py
line` prints, from the saved result, in three places. These tests run no model:
  - forge-status.py and pipeline-gate.py print the same bytes with no saved
    upstream result, with one, and with a broken one and a half-written one
    beside it, so WS's `next` and `recommended` and the gate's skip stay as
    they were
  - each step file's `line` call runs as written on a project with saved
    results: Test Skill's gives the one skill's line, Export Skill's and WS's
    every skill's. Without the helper, or for a skill it does not know, the
    call prints nothing, which each step reads as no line, never a halt
  - only Ferris's Dispatch bullet runs `check`: no step file does, and no
    other script reads the saved file
  - the line stays out of the report, the score and the result files: Test
    Skill shows it in its final message after `Report saved to`, once the
    result files are written; Export Skill in its summary, not its payload
  - "old" is one number, in WS alone, and the docs and the fragment give it
"""

from __future__ import annotations

import functools
import importlib.util
import json
import os
import re
import shlex
import subprocess
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import NamedTuple

import pytest

REPO = Path(__file__).resolve().parent.parent
SRC = REPO / "skills"
SCRIPTS = SRC / "bmod-skf" / "scripts"
SENTINEL = SCRIPTS / "skf-drift-sentinel.py"
INVENTORY = SCRIPTS / "skf-skill-inventory.py"
FORGE_STATUS = SRC / "skf-forger" / "scripts" / "forge-status.py"
GATE = SRC / "skf-forger" / "scripts" / "pipeline-gate.py"
FORGER = SRC / "skf-forger" / "SKILL.md"
REPORT = SRC / "skf-test-skill" / "references" / "report.md"
SUMMARY = SRC / "skf-export-skill" / "references" / "summary.md"
WORKFLOWS_DOC = REPO / "docs" / "workflows.md"
FRAGMENT = REPO / "changes" / "drift-sentinel-lines.yaml"
RESULT = "drift-sentinel-result-latest.json"
INSTALLED = "{project-root}/_bmad/skf/scripts/skf-drift-sentinel.py"
OFFER = "Want me to check upstream? It asks each library's repository over the network."
TESTED = datetime(2026, 3, 1, 12, 0, 0, tzinfo=timezone.utc)


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


v7 = _load("v7_project_for_upstream_lines", REPO / "test" / "fixtures" / "bmad-v7" / "v7_project.py")
clock_at = _load("held_clock_for_upstream_lines", REPO / "test" / "held_clock.py").clock_at


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _slice(text: str, start: str, end: str) -> str:
    return text[text.index(start):text.index(end, text.index(start))]


def _write(path: Path, data: bytes | str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data.encode("utf-8") if isinstance(data, str) else data)


def _link_active(link: Path, version: str) -> None:
    """active -> version, with the Windows junction fallback the pipeline-gate tests use."""
    try:
        link.symlink_to(Path(version), target_is_directory=True)
        return
    except OSError as error:
        if os.name != "nt" or getattr(error, "winerror", None) not in (1314, 5):
            raise
    done = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str((link.parent / version).resolve())],
                          capture_output=True, text=True, timeout=30)
    assert done.returncode == 0, done.stderr or done.stdout


# --------------------------------------------------------------------------
# A project: a briefed skill, a current one, a failed one and a local one
# --------------------------------------------------------------------------


def make_project(tmp_path: Path) -> Path:
    """alpha is briefed only; beta passed its test and is exported, so the gate calls it current; gamma failed its
    test; local was made from a folder, so its line is `not applicable`. The root's name holds a blank, as a
    folder such as `My Projects` does."""
    root = v7.make_v7_project(tmp_path / "a project")
    skills, forge, sidecar = root / "skills", root / "forge-data", root / "sidecar"
    _write(forge / "alpha" / "skill-brief.yaml", "name: alpha\n")
    for name, verdict in (("beta", "PASS"), ("gamma", "FAIL"), ("local", "PASS")):
        package = skills / name / "1.0.0" / name
        _write(package / "SKILL.md", f"---\nname: {name}\n---\n# {name}\n\nCall `run`.\n")
        ref, commit = ("local", "local") if name == "local" else ("v1.0.0", "a" * 40)
        _write(package / "metadata.json", json.dumps({
            "name": name, "version": "1.0.0", "generated_by": "create-skill", "skill_type": "single",
            "source_repo": f"https://github.com/acme/{name}", "source_ref": ref, "source_commit": commit}))
        _link_active(skills / name / "active", "1.0.0")
        _write(forge / name / "skill-brief.yaml", f"name: {name}\n")
        _write(forge / name / "1.0.0" / "skf-test-skill-result-latest.json", json.dumps(
            {"runId": "20260301T120000Z-0000beef", "timestamp": "2026-03-01T12:00:00Z",
             "summary": {"result": verdict}}))
    _write(skills / ".export-manifest.json", json.dumps({
        "schema_version": "2", "updated_at": "2026-03-01T13:00:00Z",
        "exports": {"beta": {"active_version": "1.0.0",
                             "versions": {"1.0.0": {"last_exported": "2026-03-01", "status": "active"}}}}}))
    tier = sidecar / "forge-tier.yaml"
    _write(tier, "tier: Forge\n")
    when = (TESTED - timedelta(hours=1)).timestamp()
    os.utime(tier, (when, when))
    return root


def _noon_zone() -> str:
    """The TZ of a zone where it is past noon and before one now: the sentinel counts days by the calendar here, so on
    the machine's own zone a midnight between a saved time and the line that reads it would add a day."""
    return f"SKF{datetime.now(timezone.utc).hour - 12:+d}"  # hours to add for UTC, as POSIX and Windows both read it


def _ago(**age: int) -> str:
    return (datetime.now(timezone.utc) - timedelta(**age)).strftime("%Y-%m-%dT%H:%M:%SZ")


def _saved(status: str, days: int, **fields: object) -> bytes:
    """A saved result as `check` writes one: `line` reads no file whose counts are not those of its names."""
    counts = {"new": 1, "new_outside_scope": 0, "documented_removed": 1, "documented_changed": 1, "unread": 0,
              "unread_outside_scope": 0}
    gone = {"name": "gone", "pinned_at": "src/a.py:1", "documented": "SKILL.md:1"}
    names = {"added": [{"name": "fresh", "at": "src/a.py:2"}], "removed": [gone],
             "changed": [{**gone, "name": "other", "at": "src/a.py:3"}], "unread": []}
    compared = status == "compared"
    result = {"schema_version": 1, "checked_at": _ago(days=days), "status": status, "reason": None,
              "pinned": {"ref": "v1.0.0", "commit": "a" * 40},
              "upstream": {"ref": "v1.1.0", "commit": "b" * 40} if compared else {"ref": "v1.0.0", "commit": "a" * 40},
              "inputs_sha256": "c" * 64 if compared else None, "commonjs": False if compared else None,
              "counts": counts if compared else None, "names": names if compared else None,
              "not_followed": [] if compared else None, "unmatched_include": [] if compared else None, **fields}
    return json.dumps(result).encode("utf-8")


def set_results(root: Path, state: str) -> None:
    """`none`: no saved result. `saved`: beta compared 40 days ago, gamma up to date today. `broken`: beta's file is
    no JSON, gamma's is not UTF-8, and a half-written file is left beside beta's."""
    forge = root / "forge-data"
    for name in ("beta", "gamma", "local"):
        for path in (forge / name / "1.0.0").glob(f"{RESULT}*"):
            path.unlink()
    if state == "saved":
        _write(forge / "beta" / "1.0.0" / RESULT, _saved("compared", 40))
        _write(forge / "gamma" / "1.0.0" / RESULT, _saved("up-to-date", 0))
    elif state == "broken":
        _write(forge / "beta" / "1.0.0" / RESULT, b"{")
        _write(forge / "beta" / "1.0.0" / f"{RESULT}.skf-tmp-0a1b2c3d", _saved("compared", 1)[:40])
        _write(forge / "gamma" / "1.0.0" / RESULT, b"\xff\xfe\x00")


@pytest.fixture
def project(tmp_path: Path) -> Path:
    return make_project(tmp_path)


# --------------------------------------------------------------------------
# forge-status.py and pipeline-gate.py do not read the saved result
# --------------------------------------------------------------------------


def _forge_status(root: Path) -> tuple[int, bytes, bytes]:
    p = subprocess.run(
        [sys.executable, str(FORGE_STATUS), "--project-root", str(root), "--skills-output-folder",
         str(root / "skills"), "--forge-data-folder", str(root / "forge-data"), "--inventory", str(INVENTORY),
         "--run-root", str(root / "_bmad-output" / ".skf-run"), "--result-dir", str(root / "sidecar")],
        capture_output=True, timeout=120)
    return p.returncode, p.stdout, p.stderr


def _gate(root: Path) -> tuple[int, bytes, bytes]:
    envelope = "SKF_AUDIT_RESULT_JSON: " + json.dumps(
        {"status": "success", "skill_name": "beta", "drift_score": "CLEAN", "report_path": "/f/drift-report.md",
         "next_workflow": None, "exit_code": 0, "halt_reason": None})
    p = subprocess.run(
        [sys.executable, str(GATE), "--code", "AS", "--next", "US", "--forge-data-folder", str(root / "forge-data"),
         "--skills-output-folder", str(root / "skills"), "--sidecar", str(root / "sidecar"), "--skill", "beta"],
        input=(envelope + "\n").encode("utf-8"), capture_output=True, timeout=120)
    return p.returncode, p.stdout, p.stderr


def test_forge_status_and_the_gate_print_the_same_with_or_without_a_saved_result(project):
    set_results(project, "none")
    status, gate = _forge_status(project), _gate(project)
    assert status[0] == 0 and gate[0] == 0, (status, gate)
    result = json.loads(status[1])
    assert {entry["name"]: entry["next"] for entry in result["skills"]} == {
        "alpha": "CS alpha", "beta": None, "gamma": "US gamma --from-test-report", "local": "EX local"}
    assert result["warnings"] == []
    decision = json.loads(gate[1])
    assert (decision["decision"], decision["reason"], decision["skip"]) == ("skip", "current", "US TS EX"), decision
    for state in ("saved", "broken", "none"):
        set_results(project, state)
        assert (_forge_status(project), _gate(project)) == (status, gate), state


# --------------------------------------------------------------------------
# The calls, as each step file writes them
# --------------------------------------------------------------------------


contract = _load("helper_call_contract_for_upstream_lines", REPO / "test" / "test-skf-helper-call-contract.py")
RUNS_THE_PATH = re.compile(r"(?:uv run|python3?)\s+\"?[^\s\"`]*skf-drift-sentinel\.py\"?(?=[ \t])")


class SentinelCall(NamedTuple):
    rel: str  # the file, under skills/
    line: int
    code: str  # the fenced line or the inline code span that holds the call
    command: str  # the word after the script
    through: str  # the placeholder's name, or `path`


def sentinel_calls(files: dict[str, str] | None = None) -> list[SentinelCall]:
    """Every call of skf-drift-sentinel.py in skills/**/*.md, or in `files` (a path under skills/ -> its text).

    Found as test-skf-helper-call-contract.py finds a helper's calls, with its own functions: in the fenced code
    and the inline code spans of a file's body, a placeholder followed by an argument, bound to the script by the
    file's frontmatter, by a SKILL.md line that resolves it for every stage, or else by the one binding the other
    files agree on. A call that writes the script's path after `uv run` or `python` counts too."""
    if files is None:
        files = {md.relative_to(SRC).as_posix(): _read(md) for md in sorted(SRC.rglob("*.md"))}
    parsed, agreed = {}, {}
    for rel, text in files.items():
        frontmatter, body, first = contract._split_frontmatter(text)
        binds = contract._bindings(f"skills/{rel}", frontmatter)
        if rel.endswith("SKILL.md"):
            binds.update(contract._activation_bindings(body))
        parsed[rel] = binds, body, first
        for name, script in binds.items():
            agreed.setdefault(name, set()).add(script)
    found = []
    for rel, (binds, body, first) in parsed.items():
        for line, code in contract._code(body, first):
            for m in contract.PLACEHOLDER_RE.finditer(code):
                name, rest = m.group(1), code[m.end():]
                script = binds.get(name) or (next(iter(agreed[name])) if len(agreed.get(name, ())) == 1 else None)
                if code[:m.start()].endswith('uv run "') and rest[:1] == '"':
                    rest = rest[1:]  # a quoted helper path, as the contract reads it
                if script == SENTINEL and rest[:1] in (" ", "\t") and rest.strip():
                    found.append(SentinelCall(rel, line, code.strip(), rest.split()[0], name))
            for m in RUNS_THE_PATH.finditer(code):
                words = code[m.end():].split()
                if words:
                    found.append(SentinelCall(rel, line, code.strip(), words[0], "path"))
    return found


@functools.lru_cache(maxsize=None)
def _tree_calls() -> tuple[SentinelCall, ...]:
    return tuple(sentinel_calls())


def _calls_in(path: Path, start: str, end: str) -> list[str]:
    """The sentinel calls, as written, in the part of `path` from `start` to `end`."""
    text, rel = _read(path), path.relative_to(SRC).as_posix()
    first = text[:text.index(start)].count("\n") + 1
    last = first + _slice(text, start, end).count("\n")
    return [call.code for call in _tree_calls() if call.rel == rel and first <= call.line <= last]


def _ws() -> str:
    return _slice(_read(FORGER), "- **WS**:", "## Pipeline Mode")


def _dispatch_bullet() -> str:
    return _slice(_read(FORGER), "- **A request to check upstream**", "\n")


def _dispatch_call() -> str:
    [call] = _calls_in(FORGER, "- **A request to check upstream**", "\n")
    return call


def documented_calls() -> dict[str, str]:
    [ws] = _calls_in(FORGER, "- **WS**:", "## Pipeline Mode")
    [test] = _calls_in(REPORT, "### 6. Present Final Report", "### 6b.")
    [export] = _calls_in(SUMMARY, "### 1. Compile Export Summary", "### 2.")
    return {"ws": ws, "test": test, "export": export}


def test_each_file_binds_the_helper_and_makes_one_call_where_it_shows_the_line():
    for path in (REPORT, SUMMARY):
        frontmatter = _read(path).split("---\n", 2)[1]
        assert f"driftSentinelHelper: '{INSTALLED}'" in frontmatter.splitlines(), path
    assert f"`{{driftSentinelHelper}}` ← {INSTALLED}" in _dispatch_bullet()
    calls = documented_calls()
    assert calls == {
        "ws": 'uv run "{driftSentinelHelper}" line --project-root "{project-root}"',
        "test": "uv run \"{driftSentinelHelper}\" line --project-root \"{project-root}\" --skill '{skill_name}'",
        "export": "uv run \"{driftSentinelHelper}\" line --project-root \"{project-root}\" --skill='<name>'..."}
    # One call each in the whole file, fenced or inline, and none in any other file: none in a section that writes a
    # report or a result.
    assert Counter(call.rel for call in _tree_calls()) == {
        "skf-test-skill/references/report.md": 1, "skf-export-skill/references/summary.md": 1,
        "skf-forger/SKILL.md": 2}


def _run_call(call: str, root: Path, helper: Path, skill: str = "beta", batch: tuple[str, ...] = ("beta", "gamma", "local"),
              env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    """Run a documented call from the project root as a shell splits it. Its placeholders are filled first: the
    helper with its installed path under the project root, the root and the skill's name, each escaped for the
    double quotes the call may write around it, so a Windows path keeps its backslashes. The call is split after:
    a placeholder the call leaves bare splits at a blank in the root. Export Skill's `--skill='<name>'...` is one
    `--skill` for each skill of `batch`, its `skill_batch`. `uv run` itself is not run: `python` runs `helper`, the
    repository's sentinel or a path that does not exist, with the words after the installed path."""
    installed = INSTALLED.replace("{project-root}", str(root))
    call = call.replace(" --skill='<name>'...", "".join(f' --skill="{name}"' for name in batch))
    for placeholder, value in (("{driftSentinelHelper}", installed), ("{project-root}", str(root)),
                               ("{skill_name}", skill)):
        call = call.replace(placeholder, value.replace("\\", "\\\\").replace('"', '\\"'))
    words = shlex.split(call)
    assert words[:3] == ["uv", "run", installed], words
    argv = words[3:]
    assert not re.search(r"[{<][A-Za-z_-]+[}>]", " ".join(argv)), argv
    return subprocess.run([sys.executable, str(helper), *argv], cwd=root, capture_output=True, text=True,
                          encoding="utf-8", timeout=120, env={**os.environ, "TZ": _noon_zone(), **(env or {})})


BETA = "beta: pinned to v1.0.0, upstream is v1.1.0 with 1 new name; 2 names this skill documents changed or went " \
       "(checked 40 days ago)."
GAMMA = "gamma: up to date with v1.0.0 (checked today)."
LOCAL = "local: not applicable, the source is a local folder."
NOT_CHECKED = "not checked. Ask Ferris to check upstream."


@pytest.mark.parametrize(("state", "lines"), [
    ("saved", [BETA, GAMMA, LOCAL]),
    ("none", [f"beta: {NOT_CHECKED}", f"gamma: {NOT_CHECKED}", LOCAL]),
    ("broken", [f"beta: {NOT_CHECKED}", f"gamma: {NOT_CHECKED}", LOCAL]),
])
def test_the_calls_run_as_written(project, state, lines):
    """WS and Export Skill get every skill's line, the skills in need first; Test Skill gets its skill's alone."""
    set_results(project, state)
    calls = documented_calls()
    for name in ("ws", "export"):
        p = _run_call(calls[name], project, SENTINEL)
        assert (p.returncode, p.stdout.splitlines(), p.stderr) == (0, lines, ""), (name, p.stderr)
    p = _run_call(calls["test"], project, SENTINEL)
    assert (p.returncode, p.stdout.splitlines(), p.stderr) == (0, [lines[0]], "")
    p = _run_call(calls["test"], project, SENTINEL, skill="local")
    assert (p.returncode, p.stdout.splitlines()) == (0, [LOCAL])


def test_export_skill_asks_for_the_skills_of_its_batch_alone(project):
    """One `--skill` for each skill of `skill_batch`: the lines of the others never reach Export Skill's context."""
    set_results(project, "saved")
    export = documented_calls()["export"]
    for batch, lines in ((("gamma",), [GAMMA]), (("gamma", "beta"), [BETA, GAMMA])):
        p = _run_call(export, project, SENTINEL, batch=batch)
        assert (p.returncode, p.stdout.splitlines(), p.stderr) == (0, lines, ""), (batch, p.stderr)


TEST_WHEN = ("First, when init.md §2's `resolve` object names `{resolved_version}` as its `symlink_target` (`line` "
             "reads the version the `active` link names, so the line is this run's), from `{project-root}`, run")
EXPORT_WHEN = ("A skill's link names that version when step 1 §2's `resolve` object names its `{resolved_version}` as "
               "its `symlink_target`, or when step 3 §9b pointed the link at it (a `--version` run that is not a dry "
               "run): `line` reads the version the link names, so no other version's line is shown. With no such "
               "skill, run nothing.")


def test_a_skill_s_line_shows_only_for_the_version_the_run_works_on():
    """`line` reads the version the `active` link names; Test Skill tests, and Export Skill exports, the version
    `resolve` chose. Each shows a skill's line only when the two are one."""
    report = _slice(_read(REPORT), "### 6. Present Final Report", "### 6b.")
    assert report.index(TEST_WHEN) < report.index("`uv run \"{driftSentinelHelper}\" line")
    assert "else empty: another `symlink_target`, a missing helper, a non-zero exit or no line leaves it empty" in report
    first = _slice(_read(SUMMARY), "### 1. Compile Export Summary", "### 2.")
    assert "with one `--skill` for each skill in `skill_batch` whose `active` link names the version this run " \
           "exports:" in first
    assert EXPORT_WHEN in first


def _resolve(root: Path, skill: str, *version: str) -> dict:
    p = subprocess.run([sys.executable, str(INVENTORY), "resolve", str(root / "skills"), "--skill", skill,
                        "--forge-data-folder", str(root / "forge-data"), *version], capture_output=True, text=True,
                       encoding="utf-8", timeout=120)
    assert p.returncode == 0, p.stderr
    return json.loads(p.stdout)["resolve"]


def test_symlink_target_tells_the_version_line_reads_from_another(project):
    """beta: the manifest and the link name 1.0.0. delta: the link leads to 3.0.0, which holds no package, so
    `resolve` keeps the manifest's 1.0.0 while `line` reads 3.0.0. epsilon: an Export dry run with `--version 1.0.0`
    while the link names 2.0.0. Only beta's chosen version is its `symlink_target`."""
    skills = project / "skills"
    for name, versions, active in (("delta", ("1.0.0",), "3.0.0"), ("epsilon", ("1.0.0", "2.0.0"), "2.0.0")):
        for version in versions:
            _write(skills / name / version / name / "SKILL.md", f"---\nname: {name}\n---\n")
            _write(skills / name / version / name / "metadata.json", json.dumps(
                {"name": name, "version": version, "generated_by": "create-skill", "skill_type": "single",
                 "source_repo": f"https://github.com/acme/{name}", "source_ref": f"v{version}",
                 "source_commit": "a" * 40}))
        (skills / name / active).mkdir(exist_ok=True)
        _link_active(skills / name / "active", active)
    manifest = json.loads(_read(skills / ".export-manifest.json"))
    for name, version in (("delta", "1.0.0"), ("epsilon", "2.0.0")):
        manifest["exports"][name] = {"active_version": version,
                                     "versions": {version: {"last_exported": "2026-03-01", "status": "active"}}}
    _write(skills / ".export-manifest.json", json.dumps(manifest))
    shown = {name: (found["chosen_version"], found["symlink_target"])
             for name, found in (("beta", _resolve(project, "beta")), ("delta", _resolve(project, "delta")),
                                 ("epsilon", _resolve(project, "epsilon", "--version", "1.0.0")))}
    assert shown == {"beta": ("1.0.0", "1.0.0"), "delta": ("1.0.0", "3.0.0"), "epsilon": ("1.0.0", "2.0.0")}


@pytest.mark.parametrize("here", ["UTC0", "SKF-11", "SKF+12"])
def test_each_line_is_read_at_noon_whatever_the_time_here(project, here, monkeypatch):
    """`_run_call` gives the sentinel a zone where it is about noon: 11 hours ago is today and 13 hours ago is
    yesterday, so it is 11:00 to 12:59 there."""
    monkeypatch.setenv("TZ", here)
    set_results(project, "saved")
    for hours, says in ((11, "today"), (13, "yesterday")):
        saved = _saved("up-to-date", 0, checked_at=_ago(hours=hours))
        _write(project / "forge-data" / "gamma" / "1.0.0" / RESULT, saved)
        p = _run_call(documented_calls()["test"], project, SENTINEL, skill="gamma")
        assert p.stdout == GAMMA.replace("today", says) + "\n", p.stderr


def test_the_line_s_age_is_what_the_offer_reads(project):
    """The offer reads `not checked` and `checked <n> days ago`, as the line writes them."""
    set_results(project, "saved")
    p = _run_call(documented_calls()["ws"], project, SENTINEL)
    assert re.search(r"\(checked (\d+) days ago\)\.$", p.stdout.splitlines()[0]).group(1) == "40"


def test_no_helper_or_a_skill_it_does_not_know_prints_no_line(project):
    """A missing helper, and a skill with no active version (alpha is briefed only), print nothing on stdout and
    exit non-zero: each step reads that as no line and goes on."""
    set_results(project, "saved")
    calls = documented_calls()
    missing = Path(INSTALLED.replace("{project-root}", str(project)))
    assert not missing.exists()
    for name, call in calls.items():
        p = _run_call(call, project, missing)
        assert p.returncode != 0 and p.stdout == "", (name, p)
    p = _run_call(calls["test"], project, SENTINEL, skill="alpha")
    assert p.returncode == 2 and p.stdout == "" and "no skill alpha" in p.stderr, p


def test_a_project_that_is_not_set_up_prints_no_line(tmp_path):
    root = v7.make_v7_project(tmp_path / "bare", config_toml=False)
    for name, call in documented_calls().items():
        p = _run_call(call, root, SENTINEL)
        assert p.returncode == 2 and p.stdout == "", (name, p)


EMPTY = "When it exits 0 and prints nothing, say that no skill with an active version was found to check."


def test_check_on_a_project_with_only_a_brief_is_not_a_missing_helper(tmp_path):
    """No skill has an active version to check: the bullet's `check`, for every skill, exits 0 and prints nothing on
    stdout or stderr. The bullet names that case before its fallbacks, and calls the helper missing only when its
    path does not exist."""
    root = v7.make_v7_project(tmp_path / "briefed")
    _write(root / "forge-data" / "alpha" / "skill-brief.yaml", "name: alpha\n")
    bullet = _dispatch_bullet()
    call = _dispatch_call()
    every = call.replace(" [--skill '<name>']...", "")
    assert every != call, call
    temp = tmp_path / "t"
    temp.mkdir()
    p = _run_call(every, root, SENTINEL, env={"SKF_WORKSPACE": str(tmp_path / "ws"),
                                              **dict.fromkeys(("TMPDIR", "TEMP", "TMP"), str(temp))})
    assert (p.returncode, p.stdout, p.stderr) == (0, "", ""), p
    assert EMPTY in bullet and "or say that the helper is missing" not in bullet
    assert bullet.index(EMPTY) < bullet.index("When it exits non-zero and prints no line")
    assert "say that the helper is missing when `{driftSentinelHelper}` does not exist, else show its last stderr " \
           "line." in bullet


def test_the_upstream_bullet_has_its_neighbours_guard():
    """A request that names Audit Skill plainly, or a described goal, keeps its own route: the network bullet, which
    Dispatch reads before both, takes neither."""
    assert _dispatch_bullet().startswith(
        "- **A request to check upstream**, such as `has any library moved on?` or `check upstream` (no menu code, no "
        "request that names one workflow plainly, such as `audit cocoindex against upstream`, and no described goal) "
        "→ bind")


def test_check_runs_with_the_longest_timeout_and_a_stopped_run_keeps_what_it_finished():
    """A check of many moved skills can outlast a shell tool's default timeout. A run stopped before its end keeps
    each skill it finished (it saves each one as it goes), and on a signal its last stderr line, after the progress
    lines, says how many."""
    bullet = _dispatch_bullet()
    assert f"run `{DISPATCH_CALL}` with the longest timeout your shell tool takes, with one `--skill` for each " \
           "skill the request names, none for every skill." in bullet
    assert "A run stopped before its end keeps the results of the skills it finished; when a signal stopped it, its " \
           "last stderr line says how many." in bullet
    assert "first stderr line" not in bullet


# --------------------------------------------------------------------------
# What the step files say
# --------------------------------------------------------------------------


DISPATCH_CALL = "uv run \"{driftSentinelHelper}\" check --project-root \"{project-root}\" [--skill '<name>']..."


def test_only_a_person_s_request_runs_check():
    """No step file runs `check`, in fenced code or inline, through any name a file binds the script to or through
    its path; Ferris's Dispatch bullet does, for a request or a yes to WS's offer. (A knowledge file may name the
    command in its prose: only a call runs it.)"""
    runs_check = [(call.rel, call.code) for call in _tree_calls() if call.command == "check"]
    assert runs_check == [("skf-forger/SKILL.md", DISPATCH_CALL)]
    # The helper-call contract finds the same calls through a placeholder, and parses each with the sentinel's own
    # argparse.
    assert sorted((call.rel, call.line) for call in contract.CALLS if call.script == SENTINEL) == sorted(
        (f"skills/{call.rel}", call.line) for call in _tree_calls() if call.through != "path")
    bullet = _dispatch_bullet()
    assert runs_check[0][1] in bullet
    assert "only this request or a yes to WS's offer runs it, never a workflow" in bullet
    step6 = _slice(_read(FORGER), "6. **Greet, then dispatch or wait.**", "**Dispatch**")
    assert "a request to check upstream, such as `has any library moved on?`, which goes to Dispatch's upstream " \
           "bullet" in step6
    health = _slice(_read(FORGER), "- **A request to run the workflow health check**", "\n- **")
    assert _read(FORGER).index(health) < _read(FORGER).index(bullet)


PLANTS = {
    "fenced, in Test Skill's section 6": [(
        "skf-test-skill/references/report.md", "### 6. Present Final Report\n",
        '### 6. Present Final Report\n\n```bash\nuv run {driftSentinelHelper} check --project-root "{project-root}" '
        "--skill '{skill_name}'\n```\n")],
    "under another name, inline, in Test Skill's 4c": [
        ("skf-test-skill/references/report.md", f"driftSentinelHelper: '{INSTALLED}'\n",
         f"driftSentinelHelper: '{INSTALLED}'\nsentinelHelper: '{INSTALLED}'\n"),
        ("skf-test-skill/references/report.md", "### 4c. Result Contract\n",
         '### 4c. Result Contract\n\nRun `uv run {sentinelHelper} check --project-root "{project-root}"`.\n')],
    "its path, fenced, in Update Skill": [(
        "skf-update-skill/SKILL.md", "## On Activation\n",
        f'## On Activation\n\n```bash\nuv run "{INSTALLED}" check --project-root "{{project-root}}"\n```\n')],
}


@pytest.mark.parametrize("plant", list(PLANTS.values()), ids=list(PLANTS))
def test_a_check_planted_in_a_step_file_is_found(plant):
    """The finder the test above counts on sees a `check` call in fenced code, under a name of its own and through
    the script's path."""
    files = {md.relative_to(SRC).as_posix(): _read(md) for md in sorted(SRC.rglob("*.md"))}
    for rel, old, new in plant:
        assert files[rel].count(old) == 1, (rel, old)
        files[rel] = files[rel].replace(old, new)
    planted = [call.rel for call in sentinel_calls(files) if call.command == "check" and call.code != DISPATCH_CALL]
    assert planted == [plant[0][0]]


def test_no_other_script_reads_the_saved_result():
    readers = sorted(path.relative_to(SRC).as_posix() for path in SRC.rglob("*.py") if RESULT in _read(path))
    assert readers == ["bmod-skf/scripts/skf-drift-sentinel.py"]


def test_ws_shows_each_line_by_its_stage_and_offers_once():
    ws = _ws()
    assert "then its upstream line when that call printed one" in ws
    assert "A missing helper, a failure or no output gives no line, and WS goes on." in ws
    assert ws.count(OFFER) == 1 and ws.count("check upstream?") == 1
    offer = ws[ws.index("When a skill's upstream line reads"):]
    assert offer.startswith("When a skill's upstream line reads `not checked` or its check is more than 30 days old "
                            "(`checked <n> days ago`), end with one offer:")
    assert "A headless WS (`{headless_mode}` true) shows the lines and never offers or checks." in offer
    # WS's `next` and `recommended` stay forge-status.py's: the line changes no code WS recommends.
    assert "then end with the recommended codes, one next action per skill: its `recommended` list" in ws


def test_the_script_not_uv_is_what_reads_with_no_network():
    """`line` reads the saved results with no network and no git; `uv run` may still fetch the script's PyYAML once,
    so the words name the script, and make no claim about uv."""
    report, summary = _read(REPORT), _read(SUMMARY)
    assert "The script reads the saved results with no network and no git, and prints one line per skill" in _ws()
    assert "the script reads the skill's saved result with no network and no git." in _slice(
        report, "### 6. Present Final Report", "### 6b.")
    assert "the script reads their saved results with no network and no git, and prints one line per skill" in \
        _slice(summary, "### 1. Compile Export Summary", "### 2.")
    assert "# §1 shows each skill's upstream line with it: the script reads the saved results with no network and " \
           "no git." in summary.split("---\n", 2)[1]
    assert "which the script reads from the saved results with no network and no git" in _slice(
        _read(WORKFLOWS_DOC), "**With Ferris:**", "\n")
    assert "which the script reads from the saved result with no network and no git" in _read(FRAGMENT)
    for text in (_ws(), _slice(report, "### 6. Present Final Report", "\n\n\""),
                 _slice(summary, "### 1. Compile Export Summary", "\n\n\""), _read(FRAGMENT)):
        assert not re.search(r"(?i)\buv\b(?! run)", text), "a claim about uv"


def test_ws_without_forge_status_still_shows_the_lines_and_the_offer():
    """The two calls are apart: with no JSON from forge-status.py there is no stage to place a line beside, and WS
    shows the tier and each upstream line alone, and may still offer the check."""
    ws = _ws()
    assert "If forge-status.py prints no JSON object, say so and show the tier and each upstream line alone; the " \
           "offer below still applies." in ws
    assert "show the tier alone" not in ws
    assert ws.index("the offer below still applies") < ws.index(OFFER)


def test_old_is_one_number_in_ws_alone():
    days = re.compile(r"check is more than (\d+) days old")
    in_skills = [(path.relative_to(SRC).as_posix(), number) for path in sorted(SRC.rglob("*.md"))
                 for number in days.findall(_read(path))]
    assert in_skills == [("skf-forger/SKILL.md", "30")]
    assert days.findall(_slice(_read(WORKFLOWS_DOC), "### Drift Sentinel", "### Test Skill (TS)")) == ["30"]
    assert days.findall(_read(FRAGMENT)) == ["30"]


def test_the_docs_say_a_skill_with_no_saved_result_shows_not_checked():
    """`line` prints `not checked` for a skill with no saved result, and WS offers on that line: only a missing
    script or a failure shows no line."""
    with_ferris = _slice(_read(WORKFLOWS_DOC), "**With Ferris:**", "\n")
    assert with_ferris.endswith("A missing script or a failure shows no line and stops nothing; a skill never checked for "
                                "its present pin shows `not checked`, and one with nothing to ask upstream, such as a "
                                "stack skill or one made from a local folder, shows `not applicable`.")
    assert "no saved result shows no line" not in with_ferris


# The paragraphs that hold the rules, whole: a sentence added beside one that overrides it fails the test, as
# a headless WS that takes the offer's default yes, or a HALT on a missing helper, would.
WS_UPSTREAM_BULLET = (
    '- Upstream: in the same message, from `{project-root}`, run `uv run "{driftSentinelHelper}" line '
    '--project-root "{project-root}"`, with the helper Dispatch\'s upstream bullet binds. The script reads '
    'the saved results with no network and no git, and prints one line per skill: its name, a colon and '
    'its line. A missing helper, a failure or no output gives no line, and WS goes on.'
)
WS_UPSTREAM_GROUP = (
    'If forge-status.py prints no JSON object, say so and show the tier and each upstream line alone; the '
    "offer below still applies. When a skill's upstream line reads `not checked` or its check is more "
    'than 30 days old (`checked <n> days ago`), end with one offer: "Want me to check upstream? It asks '
    'each library\'s repository over the network." A yes runs Dispatch\'s upstream bullet. A headless WS '
    '(`{headless_mode}` true) shows the lines and never offers or checks.'
)
TEST_SKILL_OPENING = (
    "First, when init.md §2's `resolve` object names `{resolved_version}` as its `symlink_target` (`line` "
    "reads the version the `active` link names, so the line is this run's), from `{project-root}`, run "
    "`uv run \"{driftSentinelHelper}\" line --project-root \"{project-root}\" --skill '{skill_name}'`: the "
    "script reads the skill's saved result with no network and no git. Bind `{upstream_line}` ← the text "
    'after `{skill_name}: ` on the line it prints, else empty: another `symlink_target`, a missing '
    'helper, a non-zero exit or no line leaves it empty, and the run goes on. That line is for this '
    "message alone, never for the report, the score or §4c's result files."
)
EXPORT_SKILL_OPENING = (
    'First, from `{project-root}`, run `uv run "{driftSentinelHelper}" line --project-root '
    "\"{project-root}\" --skill='<name>'...`, with one `--skill` for each skill in `skill_batch` whose "
    '`active` link names the version this run exports: the script reads their saved results with no '
    "network and no git, and prints one line per skill, `<name>: <line>`. A skill's link names that "
    "version when step 1 §2's `resolve` object names its `{resolved_version}` as its `symlink_target`, or "
    'when step 3 §9b pointed the link at it (a `--version` run that is not a dry run): `line` reads the '
    "version the link names, so no other version's line is shown. With no such skill, run nothing. A "
    'missing helper, a non-zero exit or no output keeps none, and the run goes on. Those lines are for '
    'this message alone, never for the result contract.'
)


def test_the_paragraphs_that_hold_the_rules_are_pinned_whole():
    ws = _ws()
    assert WS_UPSTREAM_BULLET + "\n" in ws
    assert ws.rstrip().endswith(WS_UPSTREAM_GROUP)
    assert _slice(_read(REPORT), "### 6. Present Final Report", "\n\n\"").endswith("\n\n" + TEST_SKILL_OPENING)
    assert _slice(_read(SUMMARY), "### 1. Compile Export Summary", "\n\n\"").endswith("\n\n" + EXPORT_SKILL_OPENING)
    for paragraph in (WS_UPSTREAM_BULLET, WS_UPSTREAM_GROUP, TEST_SKILL_OPENING, EXPORT_SKILL_OPENING):
        assert "halt" not in paragraph.lower(), paragraph
    assert [p for p in (WS_UPSTREAM_BULLET, WS_UPSTREAM_GROUP) if "headless" in p.lower()] == [WS_UPSTREAM_GROUP]
    assert [sentence for sentence in re.split(r"(?<=\.) ", WS_UPSTREAM_GROUP) if "headless" in sentence.lower()] == [
        "A headless WS (`{headless_mode}` true) shows the lines and never offers or checks."]


def test_test_skill_shows_the_line_in_its_message_alone():
    report = _read(REPORT)
    final = _slice(report, "### 6. Present Final Report", "### 6b.")
    assert ("**Report saved to:** `{outputFile}`\n{If `{upstream_line}` is not empty:}\n"
            "**Upstream:** {upstream_line}\n") in final
    assert "never for the report, the score or §4c's result files" in final
    assert "a missing helper, a non-zero exit or no line leaves it empty, and the run goes on" in final
    # Section 4c, which writes the report and the result files, comes first and never names the line.
    contract = _slice(report, "### 4c. Result Contract", "### 6. Present Final Report")
    assert report.index(contract) < report.index(final)
    for word in ("upstream_line", "driftSentinelHelper", "**Upstream:**"):
        assert report.count(word) == final.count(word) + (word == "driftSentinelHelper"), word
    # Nor in other words: 4c writes the report and the result files.
    assert not re.search(r"(?i)upstream|sentinel", contract), re.search(r"(?i)[^\n]*(upstream|sentinel)[^\n]*", contract)
    # Not __pycache__: another process that loads a script there writes and renames files while this reads.
    others = [path.relative_to(SRC).as_posix() for path in (SRC / "skf-test-skill").rglob("*")
              if "__pycache__" not in path.parts and path.is_file() and path != REPORT
              and "upstream_line" in path.read_text(encoding="utf-8", errors="replace")]
    assert others == []


def test_export_skill_shows_each_line_and_names_audit_skill_when_documented_names_moved():
    summary = _read(SUMMARY)
    first = _slice(summary, "### 1. Compile Export Summary", "### 2.")
    assert "with one `--skill` for each skill in `skill_batch`" in first and "Keep the lines" not in first
    assert "A missing helper, a non-zero exit or no output keeps none, and the run goes on." in first
    assert first.rstrip().endswith("\n{For each kept upstream line, one line each:}\n**Upstream:** {the line as printed; "
                                   "with one skill in `skill_batch`, the text after `{skill-name}: `}\"")
    nxt = _slice(summary, "### 5. Recommended Next Steps", "### 6.")
    assert "(a number before `this skill documents changed or went`, not `no name`), Audit Skill comes next" in nxt
    assert nxt.index("Audit Skill comes next") < nxt.index("\"### Next Steps")
    # The payload and the result contract of section 6 never hold the line.
    contract = _slice(summary, "### 6. Result Contract and Envelope", "### 7.")
    assert not re.search(r"(?i)upstream|sentinel", contract)
    # Nor a word back to section 1's lines: the one `section 1` there is the on_complete disclosure's.
    assert not re.search(r"(?i)§ ?1\b|section 1\b", contract.replace("on-complete-disclosure.md section 1", ""))


def test_the_docs_and_the_fragment_say_what_runs():
    """`not checked` is also a skill re-pinned since its check, or with a broken file; only an interactive WS offers;
    the sentinel moves no score, verdict or exit code, and Export Skill names the skills to audit."""
    doc = _slice(_read(WORKFLOWS_DOC), "### Drift Sentinel", "### Test Skill (TS)")
    assert "When a skill's line reads `not checked` (never checked for its present pin) or its check is more than 30 " \
           "days old, WS ends with one offer" in doc
    sentence = ("The sentinel changes no score, verdict or exit code; Export Skill names the skills to audit in its "
                "next steps.")
    assert sentence in doc and "changes no score, verdict or workflow" not in doc
    fragment = _read(FRAGMENT)
    assert "and, in an interactive WS, ends with one offer to check upstream when a skill's line reads `not checked` " \
           "(never checked for its present pin) or its check is more than 30 days old." in " ".join(fragment.split())
    assert "was never checked" not in doc + fragment
    docstring = " ".join(_read(SENTINEL).split('"""', 2)[1].split())
    assert "Neither reads with a model, or changes a score, a verdict or an exit code; Export Skill names the skills to " \
           "audit in its next steps." in docstring
    active = "a skill's line{} when the version they worked on is the one its `active` link names"
    nothing_to_ask = ("one with nothing to ask upstream, such as a stack skill or one made from a local folder, {}"
                      "`not applicable`.")
    for text, saved, shows in ((doc, ", also from the saved result,", "shows "), (" ".join(fragment.split()), "", "")):
        assert active.format(saved) in text and nothing_to_ask.format(shows) in text
        assert "ever checked for its present pin shows `not checked`" in text
        assert "the line of each skill they worked on" not in text


def test_the_ferris_page_s_ws_row_names_the_line():
    [row] = [line for line in _read(REPO / "docs" / "agents.md").splitlines() if line.startswith("| 17 | WS |")]
    assert "Show where each skill stands (briefed, compiled, tested or exported) and its drift sentinel line from the " \
           "saved check, any drift" in row


def test_the_words_the_steps_read_are_the_lines_words():
    """Export Skill's rule and WS's offer read words the sentinel writes: kept in step with its `describe`."""
    sentinel, noon = _load("skf_drift_sentinel_for_lines", SENTINEL), datetime(2026, 3, 1, 12).astimezone()
    sentinel.datetime = clock_at(noon)
    counts = {"new": 0, "new_outside_scope": 0, "documented_removed": 0, "documented_changed": 0, "unread": 0,
              "unread_outside_scope": 0}
    base = json.loads(_saved("compared", 31, checked_at=(noon - timedelta(days=31)).isoformat()))
    none = sentinel.describe({**base, "counts": counts})
    some = sentinel.describe({**base, "counts": {**counts, "documented_changed": 1}})
    assert "no name this skill documents changed or went" in none and none.endswith(" (checked 31 days ago).")
    assert "1 name this skill documents changed or went" in some
    assert sentinel.describe(None) == NOT_CHECKED
