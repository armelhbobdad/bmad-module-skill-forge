#!/usr/bin/env python3
"""skf-resolve-customization.py: BMAD core's customization resolver, with SKF's persistent_facts rules.

SKF 13 runs on BMAD v7, whose core resolver takes `--project-root`, so the
helper runs core once with the arguments it was given. A stand-in for core,
written into a scratch project as `_bmad/scripts/resolve_customization.py`,
plays core (the three-layer merge and the dotted `--key`). It appends its
arguments to a `calls.jsonl` beside it, so a test sees each call.

With `--facts` (#1106) the helper also resolves persistent_facts in core's
JSON, which core's merge only appends: each `!` entry drops the earlier
entries it names, each `file:` glob becomes one entry per file, matched by a
walk that enters no hidden folder, no folder reached through a directory
link, none with a package manager's folder name, no other checkout (git,
Mercurial, Jujutsu or Sapling) and no Python environment unless the pattern
spells its name out, no file under
`_bmad-output/.skf-run/`, where a halted run keeps its source clones, is
named, and each file is named once. Campaign's kickoff script runs the same functions.

With core's resolver missing, SKF is not set up in the project: the helper
stops with `not found` and names `bmad setup skf`, whatever override files
are there; it never falls back to the bundled customize.toml alone.

The helper runs under `sys.executable` and runs core the same way, so no
test needs uv, and every test runs on POSIX and Windows.
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import signal
import subprocess
import sys
import venv
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
HELPER = REPO / "skills" / "bmod-skf" / "scripts" / "skf-resolve-customization.py"
KICKOFF = REPO / "skills" / "skf-campaign" / "scripts" / "campaign-render-kickoff.py"
SKILL = "skf-demo"
ANSI = re.compile(r"\x1b\[[0-9;]*m")


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


helper = _load("skf_resolve_customization", HELPER)

# What both stand-ins share: the call log, a core that hangs (SKF_TEST_CORE_SLEEP, in seconds) or kills itself
# (SKF_TEST_CORE_KILL), core's Python check (exit 3 when SKF_TEST_CORE_NO_TOMLLIB is set, as on a Python
# without tomllib), a failure after part of the JSON is out (SKF_TEST_CORE_PARTIAL), an exit 0 whose stdout is
# not a JSON object (SKF_TEST_CORE_STDOUT, a JSON string whose text it prints, so an empty output survives any
# platform's environment), the three-layer merge, the dotted --key and core's JSON on stdout.
_PRELUDE = r'''
import argparse
import json
import os
import sys
from pathlib import Path

with Path(__file__).with_name("calls.jsonl").open("a", encoding="utf-8") as log:
    log.write(json.dumps({"argv": sys.argv[1:], "cwd": os.getcwd(), "executable": sys.executable,
                          "safepath": os.environ.get("PYTHONSAFEPATH"),
                          "ioencoding": os.environ.get("PYTHONIOENCODING")}) + "\n")
if os.environ.get("SKF_TEST_CORE_SLEEP"):
    import time
    time.sleep(float(os.environ["SKF_TEST_CORE_SLEEP"]))
if os.environ.get("SKF_TEST_CORE_KILL"):
    import signal
    os.kill(os.getpid(), signal.SIGKILL)
if os.environ.get("SKF_TEST_CORE_NO_TOMLLIB"):
    sys.stderr.write("error: Python 3.11+ is required (stdlib `tomllib` not found).\n"
                     "Install a newer Python or run the resolution manually per the\n"
                     "fallback instructions in the skill's SKILL.md.\n")
    sys.exit(3)
if os.environ.get("SKF_TEST_CORE_PARTIAL"):
    sys.stdout.write('{"workflow": {')
    sys.stdout.flush()
    sys.stderr.write("error: interrupted\n")
    sys.exit(1)
if "SKF_TEST_CORE_STDOUT" in os.environ:
    sys.stdout.write(json.loads(os.environ["SKF_TEST_CORE_STDOUT"]))
    sys.stderr.write("core's own note\n")
    sys.exit(0)
import tomllib


def merge(base, over):
    for key, value in over.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            merge(base[key], value)
        elif isinstance(value, list) and isinstance(base.get(key), list):
            base[key] = base[key] + value
        else:
            base[key] = value
    return base


def resolve(skill, root, keys):
    defaults = skill / "customize.toml"
    if not defaults.is_file():
        sys.stderr.write(f"error: required customization file not found: {defaults}\n")
        sys.exit(1)
    merged = merge({}, tomllib.loads(defaults.read_text(encoding="utf-8")))
    if root is not None:
        for layer in (f"{skill.name}.toml", f"{skill.name}.user.toml"):
            path = root / "_bmad" / "custom" / layer
            if path.is_file():
                merge(merged, tomllib.loads(path.read_text(encoding="utf-8")))
    output = merged
    if keys:
        missing = object()
        output = {}
        for key in keys:
            value = merged
            for part in key.split("."):
                value = value.get(part, missing) if isinstance(value, dict) else missing
            if value is not missing:
                output[key] = value
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stdout.write(json.dumps(output, indent=2, ensure_ascii=False) + "\n")
'''

# BMAD core: --project-root picks the root; without it, the nearest `_bmad/` folder above the cwd.
CORE_6_12 = '''#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# ///
''' + _PRELUDE + r'''

def nearest_bmad(start):
    for folder in (start, *start.parents):
        if (folder / "_bmad").is_dir():
            return folder
    return None


parser = argparse.ArgumentParser()
parser.add_argument("--skill", "-s", required=True)
parser.add_argument("--project-root", "-p")
parser.add_argument("--key", "-k", action="append", default=[])
args = parser.parse_args()
root = Path(args.project_root).resolve() if args.project_root else nearest_bmad(Path.cwd().resolve())
resolve(Path(args.skill).resolve(), root, args.key)
'''

CORES = {"6.12": CORE_6_12}

DEFAULTS = '[workflow]\nname = "default"\npersistent_facts = ["file:{project-root}/**/project-context.md"]\n'
# A team override with a fact outside ASCII, so stdout is checked byte for byte.
TEAM = '[workflow]\nname = "team"\npersistent_facts = ["Déployer sur AWS uniquement ✓"]\n'
MERGED = {"name": "team",
          "persistent_facts": ["file:{project-root}/**/project-context.md", "Déployer sur AWS uniquement ✓"]}
def _project(tmp_path: Path, core: str | None) -> Path:
    """A project with core's resolver (unless None) and a team override for skf-demo."""
    root = tmp_path / "project"
    (root / "_bmad" / "custom").mkdir(parents=True)
    (root / "_bmad" / "custom" / f"{SKILL}.toml").write_bytes(TEAM.encode("utf-8"))
    if core is not None:
        (root / "_bmad" / "scripts").mkdir()
        (root / "_bmad" / "scripts" / "resolve_customization.py").write_bytes(CORES[core].encode("utf-8"))
    return root


def _skill(folder: Path) -> Path:
    """A skill folder holding the bundled customize.toml."""
    folder.mkdir(parents=True)
    (folder / "customize.toml").write_bytes(DEFAULTS.encode("utf-8"))
    return folder


def _installed_skill(root: Path) -> Path:
    return _skill(root / ".claude" / "skills" / SKILL)


def _env(**extra: str) -> dict:
    env = {key: value for key, value in os.environ.items() if not key.startswith("SKF_TEST_")}
    # A narrow terminal's COLUMNS would wrap argparse's usage line.
    env["COLUMNS"] = "200"
    env.update(extra)
    return env


def _run(skill: Path, root: Path, *keys: str, cwd: Path | None = None, env: dict | None = None,
         facts: bool = False, timeout: int = 120):
    argv = [sys.executable, str(HELPER), "--skill", str(skill), "--project-root", str(root)]
    for key in keys:
        argv += ["--key", key]
    if facts:
        argv.append("--facts")
    return subprocess.run(argv, capture_output=True, cwd=cwd or root.parent, env=env or _env(), timeout=timeout)


def _core(root: Path, *args: str, env: dict | None = None):
    """Core's resolver run directly, as the helper runs it, for the bytes it prints."""
    return subprocess.run([sys.executable, str(root / "_bmad" / "scripts" / "resolve_customization.py"), *args],
                          capture_output=True, cwd=root, env={**(env or _env()), "PYTHONIOENCODING": "utf-8"},
                          timeout=120)


def _calls(root: Path) -> list[dict]:
    log = root / "_bmad" / "scripts" / "calls.jsonl"
    if not log.is_file():
        return []
    return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]


def _flagged(call: dict) -> bool:
    return "--project-root" in call["argv"]


def _stderr(proc) -> str:
    return ANSI.sub("", proc.stderr.decode("utf-8"))


# --------------------------------------------------------------------------
# The stand-ins behave as the real resolvers do
# --------------------------------------------------------------------------


def test_the_6_12_stand_in_takes_the_flag(tmp_path):
    root = _project(tmp_path, "6.12")
    skill = _installed_skill(root)
    proc = _core(root, "--skill", str(skill), "--project-root", str(root), "--key", "workflow")
    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout.decode("utf-8")) == {"workflow": MERGED}


# --------------------------------------------------------------------------
# Core runs once with the flag, and a missing core is not found
# --------------------------------------------------------------------------


def test_core_runs_once_with_the_flag(tmp_path):
    root = _project(tmp_path, "6.12")
    skill = _installed_skill(root)
    proc = _run(skill, root, "workflow")
    assert proc.returncode == 0, proc.stderr
    assert [_flagged(call) for call in _calls(root)] == [True]
    assert json.loads(proc.stdout.decode("utf-8")) == {"workflow": MERGED}
    assert proc.stderr == b""
    # Byte for byte what core prints, the non-ASCII fact included.
    assert proc.stdout == _core(root, "--skill", str(skill), "--project-root", str(root), "--key", "workflow").stdout


@pytest.mark.parametrize("override", [True, False], ids=["with-override", "bundled-only"])
@pytest.mark.parametrize("facts", [False, True], ids=["plain", "facts"])
def test_a_missing_core_resolver_is_not_found(tmp_path, override, facts):
    """No core: SKF is not set up, so the run warns `not found` and names `bmad setup skf`, with or without an
    override file; nothing falls back to the bundled customize.toml."""
    root = _project(tmp_path, None)
    if not override:
        (root / "_bmad" / "custom" / f"{SKILL}.toml").unlink()
    skill = _installed_skill(root)
    proc = _run(skill, root, "workflow", facts=facts)
    assert (proc.returncode, proc.stdout) == (1, b"")
    lines = _stderr(proc).splitlines()
    assert lines[0] == "not found"
    assert str(root / "_bmad" / "scripts" / "resolve_customization.py") in lines[1]
    assert "bmad setup skf" in lines[1]


def test_the_helper_holds_no_fallback_and_no_version_sniffing():
    """Core's resolver is required: no bundled-defaults path, no `_bmad/custom` literal, no core version rules."""
    source = HELPER.read_text(encoding="utf-8")
    for gone in ("_bmad/custom", '"custom"', "6.11", "6.10", "legacy_project_root", "rejects_project_root",
                 "has_override", "import tomllib"):
        assert gone not in source, gone


# --------------------------------------------------------------------------
# Core's own failures pass through, with nothing on stdout
# --------------------------------------------------------------------------


# With --facts too: the facts pass runs on core's exit 0 only, so each of core's failures keeps its own code.
@pytest.mark.parametrize("facts", [False, True], ids=["plain", "facts"])
@pytest.mark.parametrize("core", sorted(CORES))
def test_python_too_old_passes_through_exit_3(tmp_path, core, facts):
    """Core checks its Python first: exit 3, and core is not run again."""
    root = _project(tmp_path, core)
    skill = _installed_skill(root)
    proc = _run(skill, root, "workflow", env=_env(SKF_TEST_CORE_NO_TOMLLIB="1"), facts=facts)
    assert proc.returncode == 3
    assert proc.stdout == b""
    assert _stderr(proc).splitlines()[0] == "error: Python 3.11+ is required (stdlib `tomllib` not found)."
    assert [_flagged(call) for call in _calls(root)] == [True]


@pytest.mark.parametrize("facts", [False, True], ids=["plain", "facts"])
@pytest.mark.parametrize("core", sorted(CORES))
def test_a_config_error_passes_through_exit_1(tmp_path, core, facts):
    """No customize.toml: core exits 1, after one call."""
    root = _project(tmp_path, core)
    skill = root / ".claude" / "skills" / SKILL
    skill.mkdir(parents=True)
    proc = _run(skill, root, "workflow", facts=facts)
    assert proc.returncode == 1
    assert proc.stdout == b""
    stderr = _stderr(proc)
    assert stderr.splitlines()[0].startswith("error: required customization file not found: ")
    assert "unrecognized arguments" not in stderr
    assert [_flagged(call) for call in _calls(root)] == [True]


@pytest.mark.parametrize("facts", [False, True], ids=["plain", "facts"])
@pytest.mark.parametrize("core", sorted(CORES))
def test_a_failure_after_partial_output_prints_nothing(tmp_path, core, facts):
    """Campaign pipes the helper into the kickoff script, which would read a partial JSON: none reaches stdout."""
    root = _project(tmp_path, core)
    skill = _installed_skill(root)
    assert _core(root, "--skill", str(skill), env=_env(SKF_TEST_CORE_PARTIAL="1")).stdout  # core did print
    proc = _run(skill, root, "workflow", env=_env(SKF_TEST_CORE_PARTIAL="1"), facts=facts)
    assert proc.returncode == 1
    assert proc.stdout == b""
    assert _stderr(proc).splitlines() == ["error: interrupted"]


# --------------------------------------------------------------------------
# The helper's own failures: a core that hangs, cannot start or is killed
# --------------------------------------------------------------------------


def _main(capsysbinary, skill: Path, root: Path) -> tuple[int, bytes, list[str]]:
    """The helper run in this process, so a test can shorten its time limit or break its start."""
    code = helper.main(["--skill", str(skill), "--project-root", str(root), "--key", "workflow"])
    out, err = capsysbinary.readouterr()
    return code, out, ANSI.sub("", err.decode("utf-8")).splitlines()


def test_a_core_that_does_not_finish_is_stopped(tmp_path, monkeypatch, capsysbinary):
    root = _project(tmp_path, "6.12")
    skill = _installed_skill(root)
    monkeypatch.setattr(helper, "CORE_TIMEOUT_SEC", 1)
    monkeypatch.setenv("SKF_TEST_CORE_SLEEP", "30")
    code, out, err = _main(capsysbinary, skill, root)
    assert code == 1
    assert out == b""
    assert err[0] == "BMAD core's customization resolver did not finish within 1 seconds"


def test_a_core_that_cannot_start_names_why(tmp_path, monkeypatch, capsysbinary):
    root = _project(tmp_path, "6.12")
    skill = _installed_skill(root)

    def refuse(*args, **kwargs):
        raise PermissionError(13, "Permission denied", args[0][0])

    monkeypatch.setattr(helper.subprocess, "run", refuse)
    code, out, err = _main(capsysbinary, skill, root)
    assert code == 1
    assert out == b""
    assert err[0].startswith("BMAD core's customization resolver could not start: ")
    assert "Permission denied" in err[0]


@pytest.mark.skipif(os.name == "nt", reason="a POSIX signal")
def test_a_core_stopped_by_a_signal_names_it(tmp_path):
    root = _project(tmp_path, "6.12")
    skill = _installed_skill(root)
    proc = _run(skill, root, "workflow", env=_env(SKF_TEST_CORE_KILL="1"))
    assert proc.returncode == 1
    assert proc.stdout == b""
    assert _stderr(proc).splitlines()[0] == (
        f"BMAD core's customization resolver was stopped by signal {int(signal.SIGKILL)}")


# --------------------------------------------------------------------------
# How core is run, and what Campaign's kickoff pipe reads
# --------------------------------------------------------------------------


@pytest.mark.parametrize("core", sorted(CORES))
def test_core_runs_under_this_interpreter_from_the_project_root(tmp_path, core):
    """sys.executable, the project root as cwd, PYTHONSAFEPATH dropped (6.11+ imports a sibling module) and a
    UTF-8 stdout; relative arguments resolve from the caller's cwd."""
    root = _project(tmp_path, core)
    skill = _installed_skill(root)
    env = _env(PYTHONSAFEPATH="1", PYTHONIOENCODING="cp1252")
    rel_skill = Path(os.path.relpath(skill, tmp_path))
    proc = _run(rel_skill, Path("project"), "workflow", cwd=tmp_path, env=env)
    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout.decode("utf-8")) == {"workflow": MERGED}
    calls = _calls(root)
    assert calls
    for call in calls:
        assert os.path.samefile(call["cwd"], root)
        assert os.path.samefile(call["executable"], sys.executable)
        assert call["safepath"] is None and call["ioencoding"] == "utf-8"
        assert os.path.isabs(call["argv"][call["argv"].index("--skill") + 1])


@pytest.mark.parametrize("core", sorted(CORES))
def test_stdout_is_what_the_kickoff_facts_parser_accepts(tmp_path, core):
    """step-05 pipes the helper into `campaign-render-kickoff.py --facts-json -`."""
    kickoff = _load("campaign_render_kickoff_for_resolver", KICKOFF)
    root = _project(tmp_path, core)
    skill = _installed_skill(root)
    proc = _run(skill, root, kickoff.RESOLVER_KEY)
    assert proc.returncode == 0, proc.stderr
    assert kickoff._facts_entries(proc.stdout.decode("utf-8-sig")) == MERGED["persistent_facts"]


# --------------------------------------------------------------------------
# --facts: the `!` drop and the glob, applied after core's merge (#1106)
# --------------------------------------------------------------------------

DEFAULT_FACT = "file:{project-root}/**/project-context.md"


def _team(root: Path, facts: list[str]) -> None:
    """The team override for skf-demo, holding these persistent_facts after the bundled default."""
    (root / "_bmad" / "custom" / f"{SKILL}.toml").write_bytes(
        f'[workflow]\nname = "team"\npersistent_facts = {json.dumps(facts, ensure_ascii=False)}\n'.encode("utf-8"))


def _context(folder: Path, text: str = "rule\n") -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "project-context.md").write_bytes(text.encode("utf-8"))
    return folder / "project-context.md"


def _facts(proc) -> list:
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout.decode("utf-8"))["workflow"]["persistent_facts"]


def _file(path: Path) -> str:
    return "file:" + Path(os.path.abspath(path)).as_posix()


@pytest.mark.parametrize("core", sorted(CORES))
def test_facts_a_drop_entry_drops_the_bundled_default(tmp_path, core):
    root = _project(tmp_path, core)
    skill = _installed_skill(root)
    _context(root / "docs")
    _team(root, [f"!{DEFAULT_FACT}"])
    proc = _run(skill, root, "workflow", facts=True)
    assert _facts(proc) == []
    assert proc.stderr == b""


@pytest.mark.parametrize("core", sorted(CORES))
def test_facts_never_name_a_kept_clone_s_context(tmp_path, core):
    """A halted Analyze Source run keeps its clones under _bmad-output/.skf-run/: the default glob skips them, an
    entry that names that folder outright yields nothing, and `**` enters no hidden folder."""
    root = _project(tmp_path, core)
    skill = _installed_skill(root)
    docs = _context(root / "docs")
    _context(root / "_bmad-output" / ".skf-run" / "x" / "source-1", "the clone's rule\n")
    _context(root / ".hidden", "a hidden folder's rule\n")
    _team(root, ["file:{project-root}/_bmad-output/.skf-run/**/project-context.md",
                 "file:{project-root}/_bmad-output/.skf-run/x/source-1/project-context.md"])
    proc = _run(skill, root, "workflow", facts=True)
    assert _facts(proc) == [_file(docs)]
    assert proc.stderr == b""


@pytest.mark.parametrize("core", sorted(CORES))
def test_facts_a_leading_double_star_matches_no_folder_too(tmp_path, core):
    """`**` may match no folder at all, so the default glob names a `project-context.md` at the project root, as
    glob.glob did, beside one in a subfolder, sorted as strings."""
    root = _project(tmp_path, core)
    skill = _installed_skill(root)
    files = [_context(root / "docs"), _context(root)]
    assert helper.resolve_facts([DEFAULT_FACT], root.as_posix()) == [_file(path) for path in files]
    proc = _run(skill, root, "workflow", facts=True)
    assert _facts(proc) == [*map(_file, files), "Déployer sur AWS uniquement ✓"]


@pytest.mark.parametrize("core", sorted(CORES))
def test_facts_keep_an_entry_that_names_no_file_and_say_why(tmp_path, core):
    """A typo never fails the resolve, which would drop every override: the entry stays, with the root put in."""
    root = _project(tmp_path, core)
    skill = _installed_skill(root)
    _team(root, ["file:{project-root}/missing.md", "file:{skill-root}/facts.md", "Cite sources."])
    proc = _run(skill, root, "workflow", facts=True)
    assert _facts(proc) == [f"file:{Path(os.path.abspath(root)).as_posix()}/missing.md", "file:{skill-root}/facts.md",
                            "Cite sources."]
    assert _stderr(proc).splitlines() == [
        f"persistent_facts: `file:{{project-root}}/missing.md` names no file "
        f"({Path(os.path.abspath(root)).as_posix()}/missing.md)",
        "persistent_facts: `file:{skill-root}/facts.md` holds the unresolved placeholder `{skill-root}`",
    ]


def _link_or_skip(link: Path, target: str | Path, *, directory: bool = True) -> None:
    """A link at link to target, as written (a relative target from link's folder), or a skip where none can be made."""
    try:
        link.symlink_to(target, target_is_directory=directory)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"symlinks unavailable: {exc}")


def _link_loops(root: Path) -> None:
    """Two links back up to the root and npm's node_modules/node_modules -> node_modules, as the main checkout has."""
    for folder in ("a", "b", "node_modules"):
        (root / folder).mkdir()
    _link_or_skip(root / "a" / "up", "..")
    _link_or_skip(root / "b" / "up", "..")
    _link_or_skip(root / "node_modules" / "node_modules", root / "node_modules")


@pytest.mark.parametrize("core", sorted(CORES))
def test_facts_a_link_loop_names_each_file_once_and_ends(tmp_path, core):
    """A glob that follows directory links listed one file once per path through `a/up -> ..`, and two such
    links never finished: the walk enters no linked folder, so the default glob names the file once, at once."""
    root = _project(tmp_path, core)
    skill = _installed_skill(root)
    docs = _context(root / "docs")
    _link_loops(root)
    proc = _run(skill, root, "workflow", facts=True, timeout=30)
    assert _facts(proc) == [_file(docs), "Déployer sur AWS uniquement ✓"]
    assert proc.stderr == b""


def test_the_walk_enters_no_linked_folder(tmp_path, monkeypatch):
    """No folder the walk lists lies under a directory link, and a link the pattern spells out is still read.

    One loop only: a glob that follows links ends on it, at the system's link limit, so this test fails rather
    than hangs on one."""
    root = tmp_path / "project"
    docs = _context(root / "docs")
    (root / "a").mkdir()
    _link_or_skip(root / "a" / "up", "..")
    walked: list[str] = []
    real_walk = os.walk

    def spy(top, *args, **kwargs):
        for folder, folders, files in real_walk(top, *args, **kwargs):
            walked.append(folder)
            yield folder, folders, files

    monkeypatch.setattr(helper.os, "walk", spy)
    assert helper.resolve_facts([DEFAULT_FACT], root.as_posix()) == [_file(docs)]
    assert walked and not [folder for folder in walked
                           if any(os.path.islink(parent) for parent in [folder, *map(str, Path(folder).parents)])]
    # A folder the pattern names may be a link: `a/up` is spelled out, and leads back to docs.
    assert helper.resolve_facts(["file:{project-root}/a/up/docs/*.md"], root.as_posix()) == [
        "file:" + (root / "a" / "up" / "docs" / "project-context.md").as_posix()]


def test_the_walk_reads_a_link_a_part_spells_out_after_a_wildcard(tmp_path):
    """A part after a wildcard that spells a linked folder out still enters it, as glob.glob did: `pkg/a/docs`
    links to another folder, `pkg/*/docs/...` names its file, and `**` never enters it."""
    root = tmp_path / "project"
    elsewhere = _context(tmp_path / "elsewhere")
    (root / "pkg" / "a").mkdir(parents=True)
    _link_or_skip(root / "pkg" / "a" / "docs", elsewhere.parent)
    assert helper.resolve_facts(["file:{project-root}/pkg/*/docs/project-context.md"], root.as_posix()) == [
        "file:" + (root / "pkg" / "a" / "docs" / "project-context.md").as_posix()]
    assert helper.resolve_facts([DEFAULT_FACT], root.as_posix()) == []


def test_a_single_star_enters_no_hidden_and_no_linked_folder(tmp_path):
    """The hidden-name and link rules hold for `*` as for `**`: `*/project-context.md` names the docs folder's
    file, not a hidden folder's, and not one in a folder linked to another project."""
    root = tmp_path / "project"
    docs = _context(root / "docs")
    _context(root / ".hidden", "a hidden folder's rule\n")
    elsewhere = _context(tmp_path / "elsewhere", "another project's rule\n")
    entry = "file:{project-root}/*/project-context.md"
    assert helper.resolve_facts([entry], root.as_posix()) == [_file(docs)]
    _link_or_skip(root / "vendored", elsewhere.parent)
    assert helper.resolve_facts([entry], root.as_posix()) == [_file(docs)]


@pytest.mark.parametrize("core", sorted(CORES))
def test_facts_skip_a_context_reached_only_through_a_linked_folder(tmp_path, core):
    """A linked folder is not entered, so a `project-context.md` under it is not listed; a linked file still is."""
    root = _project(tmp_path, core)
    skill = _installed_skill(root)
    elsewhere = _context(tmp_path / "elsewhere", "another project's rule\n")
    _link_or_skip(root / "vendored", elsewhere.parent)
    (root / "docs").mkdir()
    _link_or_skip(root / "docs" / "project-context.md", elsewhere, directory=False)
    proc = _run(skill, root, "workflow", facts=True)
    assert _facts(proc) == [_file(root / "docs" / "project-context.md"), "Déployer sur AWS uniquement ✓"]


# What git writes at the root of a checkout: a folder in a clone, a pointer file in a submodule or a linked worktree.
SUBMODULE = b"gitdir: ../../.git/modules/libs/shared\n"
WORKTREE = b"gitdir: /somewhere/else/.git/worktrees/feature\n"


# What each version control system the walk knows writes at the root of a checkout, spelled here so that one the script
# drops fails a test: git, Mercurial, Jujutsu and Sapling.
REPO_ENTRIES = (".git", ".hg", ".jj", ".sl")


def _checkout(folder: Path, pointer: bytes | None = None, entry: str = ".git") -> Path:
    """folder as the root of a checkout: an entry file that holds pointer, or an entry folder without one."""
    folder.mkdir(parents=True, exist_ok=True)
    if pointer is None:
        (folder / entry).mkdir()
        (folder / entry / "HEAD").write_bytes(b"ref: refs/heads/main\n")
    else:
        (folder / entry).write_bytes(pointer)
    return folder


def _environment(folder: Path, marker: str) -> Path:
    """folder as the root of a Python environment: a `pyvenv.cfg` file (venv, virtualenv, uv) or a `conda-meta` folder
    (conda), with a package's file inside site-packages and its data and script files outside it."""
    _context(folder / "lib" / "python3.11" / "site-packages" / "dep")
    _context(folder / "share" / "dep")
    _context(folder / "bin")
    _context(folder)
    if marker == "conda-meta":
        (folder / marker).mkdir()
        (folder / marker / "history").write_bytes(b"")
    else:
        (folder / marker).write_bytes(b"home = /usr/bin\n")
    return folder


def _names(root: Path, *entries: str) -> list:
    """What the entries, each written from the project root, resolve to."""
    return helper.resolve_facts([f"file:{{project-root}}/{entry}" for entry in entries], root.as_posix())


@pytest.mark.parametrize("core", sorted(CORES))
def test_facts_name_only_the_project_s_own_context(tmp_path, core):
    """The default names the project's root and package files, sorted, and none in `node_modules`, a virtual
    environment, a clone, a submodule or a linked worktree, at any depth; stderr says nothing about the folders it
    skipped."""
    root = _checkout(_project(tmp_path, core))
    skill = _installed_skill(root)
    own = [_context(root / "docs"), _context(root / "packages" / "app"), _context(root)]
    _context(root / "node_modules" / "pkg", "a dependency's rule\n")
    _context(root / "packages" / "app" / "node_modules" / "@scope" / "pkg", "a dependency's rule\n")
    _environment(root / "venv", "pyvenv.cfg")
    _context(_checkout(root / "tools" / "clone"), "the clone's rule\n")
    _context(root / "tools" / "clone" / "docs", "the clone's rule\n")
    _context(_checkout(root / "libs" / "shared", SUBMODULE), "the submodule's rule\n")
    _context(_checkout(root / "worktrees" / "feature", WORKTREE), "the worktree's rule\n")
    proc = _run(skill, root, "workflow", facts=True)
    assert _facts(proc) == [*map(_file, own), "Déployer sur AWS uniquement ✓"]
    assert proc.stderr == b""


@pytest.mark.parametrize("name", helper.INSTALL_FOLDERS)
def test_a_wildcard_enters_no_install_folder(tmp_path, name):
    """Each name of the script's own list, at the root and below a package, for `**` and for `*`; a part that
    spells the name out reads it."""
    root = tmp_path / "project"
    docs = _context(root / "docs")
    top, pkg = _context(root / name), _context(root / name / "pkg")
    nested = _context(root / "packages" / "app" / name / "pkg" / "docs")
    assert _names(root, "**/project-context.md") == [_file(docs)]
    assert _names(root, "*/project-context.md") == [_file(docs)]
    assert _names(root, f"{name}/pkg/project-context.md") == [_file(pkg)]
    assert _names(root, f"{name}/*/project-context.md") == [_file(pkg)]
    assert _names(root, f"{name}/**/project-context.md") == [_file(pkg), _file(top)]
    assert _names(root, f"packages/*/{name}/**/project-context.md") == [_file(nested)]
    assert sorted(_names(root, f"**/{name}/**/project-context.md")) == sorted(map(_file, (top, pkg, nested)))


def test_an_install_folder_is_told_by_its_whole_name_as_written(tmp_path):
    """A folder whose name only looks like one is walked: `pods` is not CocoaPods' `Pods`. So is a folder with a name
    many projects use for their own files, whatever a tool may keep there."""
    root = tmp_path / "project"
    files = [_context(root / name) for name in ("build", "external", "lib", "local", "node_modules_notes",
                                                "old_node_modules", "packages", "pods", "third_party", "vendors")]
    assert _names(root, "**/project-context.md") == [_file(path) for path in files]


def test_a_wildcard_that_matches_an_install_folder_s_name_does_not_spell_it_out(tmp_path):
    root = tmp_path / "project"
    pkg = _context(root / "node_modules" / "pkg")
    for entry in ("node_*/pkg/project-context.md", "[n]ode_modules/pkg/project-context.md", "*/pkg/*.md"):
        assert _names(root, entry) == [], entry
    # An entry that spells the folder out adds its file to what the default names; after a `!` entry that drops the
    # default, only the files the entries spell out are named.
    docs = _context(root / "docs")
    assert helper.resolve_facts([DEFAULT_FACT, f"!{DEFAULT_FACT}", "file:{project-root}/docs/project-context.md"],
                                root.as_posix()) == [_file(docs)]
    assert _names(root, "**/project-context.md", "node_modules/pkg/project-context.md") == [_file(docs), _file(pkg)]


@pytest.mark.parametrize("entry,pointer",
                         [(".git", None), (".git", SUBMODULE), (".git", WORKTREE), (".hg", None), (".jj", None),
                          (".sl", None)],
                         ids=["git clone", "git submodule", "git worktree", "hg", "jj", "sl"])
def test_a_wildcard_enters_no_other_checkout(tmp_path, entry, pointer):
    """A part that spells the checkout's folder out reads it, as the folder the walk starts from or after a
    wildcard; the install folder inside it stays out."""
    root = tmp_path / "project"
    top = _context(_checkout(root / "libs" / "shared", pointer, entry))
    docs = _context(root / "libs" / "shared" / "docs")
    _context(root / "libs" / "shared" / "node_modules" / "pkg")
    for entry in ("**/project-context.md", "libs/*/project-context.md", "libs/sh*/docs/project-context.md",
                  "libs/**/project-context.md"):
        assert _names(root, entry) == [], entry
    assert _names(root, "libs/shared/project-context.md") == [_file(top)]
    assert _names(root, "libs/shared/**/project-context.md") == [_file(docs), _file(top)]
    assert _names(root, "*/shared/project-context.md") == [_file(top)]
    assert _names(root, "**/shared/docs/*.md") == [_file(docs)]


@pytest.mark.parametrize("marker", [helper.VENV_FILE, helper.CONDA_FOLDER])
def test_a_wildcard_enters_no_python_environment(tmp_path, marker):
    """A package's data and script files lie outside `site-packages`, so the environment's own folder stays out,
    whatever its name; a part that spells the name out reads it, and `site-packages` inside it still stays out."""
    root = tmp_path / "project"
    env = _environment(root / "tools" / "my-env", marker)
    docs = _context(root / "tools" / "docs")
    for entry in ("**/project-context.md", "tools/*/project-context.md", "tools/**/project-context.md"):
        assert _names(root, entry) == [_file(docs)], entry
    for entry in ("tools/my-*/project-context.md", "tools/*/share/dep/project-context.md", "**/share/**/*.md",
                  "**/bin/project-context.md"):
        assert _names(root, entry) == [], entry
    inside = [_file(env / sub / "project-context.md") for sub in ("bin", "", "share/dep")]
    assert _names(root, "tools/my-env/**/project-context.md") == inside
    assert _names(root, "**/my-env/**/project-context.md") == inside
    assert _names(root, "*/my-env/share/*/project-context.md") == inside[2:]
    # The folder the walk starts from is walked whatever it holds, as the project root is.
    assert helper.resolve_facts([DEFAULT_FACT], env.as_posix()) == inside


def test_an_environment_venv_makes_is_not_entered(tmp_path):
    root = tmp_path / "project"
    docs = _context(root / "docs")
    venv.create(root / "tutorial-env", with_pip=False)
    _context(root / "tutorial-env" / "share" / "dep")
    assert _names(root, "**/project-context.md") == [_file(docs)]


def test_only_the_marker_s_own_name_and_kind_marks_an_environment(tmp_path):
    """A `conda-meta` file, a `pyvenv.cfg` folder (or a link to one) and names that only look like a marker mark
    nothing, nor does a marker further down."""
    root = tmp_path / "project"
    files = [_context(root / name) for name in ("a", "b", "c", "d")]
    (root / "a" / "conda-meta").write_bytes(b"")
    (root / "b" / "pyvenv.cfg.bak").write_bytes(b"")
    (root / "c" / "PyVenv.cfg").write_bytes(b"")
    (root / "b" / "conda-metadata").mkdir()
    _environment(root / "c" / "env", "pyvenv.cfg")
    (root / "d" / "pyvenv.cfg").mkdir()
    assert _names(root, "**/project-context.md") == [_file(path) for path in files]
    files.append(_context(root / "e"))
    _link_or_skip(root / "e" / "pyvenv.cfg", tmp_path)
    assert _names(root, "**/project-context.md") == [_file(path) for path in files]


@pytest.mark.parametrize("kind", ["empty", "link", "dangling link"])
def test_a_pyvenv_cfg_file_marks_an_environment_whatever_it_holds(tmp_path, kind):
    """The walk reads no `pyvenv.cfg`: an empty one, a link to a file and a link that leads nowhere each mark."""
    root = tmp_path / "project"
    marker = _context(root / "env").parent / "pyvenv.cfg"
    _context(root / "env" / "share" / "dep")
    docs = _context(root / "docs")
    if kind == "empty":
        marker.write_bytes(b"")
    else:
        target = tmp_path / "base.cfg"
        if kind == "link":
            target.write_bytes(b"home = /usr/bin\n")
        _link_or_skip(marker, target, directory=False)
    assert _names(root, "**/project-context.md") == [_file(docs)]


def test_a_double_star_after_another_part_enters_no_skipped_folder(tmp_path):
    """The rule holds for each `**` of a pattern, not only a leading one: npm nests `node_modules` in a dependency,
    and a package can hold a clone, an environment or a link."""
    root = tmp_path / "project"
    app = _context(root / "packages" / "app")
    dep = _context(root / "packages" / "app" / "node_modules" / "dep")
    _context(root / "node_modules" / "a" / "node_modules" / "b")
    _context(_checkout(root / "packages" / "app" / "clone"))
    _environment(root / "packages" / "app" / "env", "pyvenv.cfg")
    assert _names(root, "*/**/project-context.md") == [_file(app)]
    assert _names(root, "packages/*/**/project-context.md") == [_file(app)]
    assert _names(root, "**/node_modules/**/project-context.md") == [_file(dep)]
    assert _names(root, "node_modules/*/**/project-context.md") == []
    _link_or_skip(root / "packages" / "app" / "linked", _context(tmp_path / "elsewhere").parent)
    assert _names(root, "*/**/project-context.md") == [_file(app)]


@pytest.mark.parametrize("entry", REPO_ENTRIES)
@pytest.mark.parametrize("content", [b"", b"not a pointer\n", b"gitdir: ../gone\r\n"], ids=["empty", "text", "dangling"])
def test_a_file_marks_a_checkout_whatever_it_holds(tmp_path, content, entry):
    """The walk reads no `.git`: a file that points nowhere still marks a folder as another checkout, and so does a
    file with another system's name. A `.gitignore`, a `.github` folder and the other systems' own files mark none."""
    root = tmp_path / "project"
    _context(_checkout(root / "libs" / "shared", content, entry))
    own = _context(root / "packages" / "app")
    for name in (".gitignore", ".hgignore", ".hgtags", ".slconfig", ".jjconfig.toml"):
        (own.parent / name).write_bytes(b"dist/\n")
    for name in (".github", ".hglf", ".jj-notes", ".sling", ".HG"):
        (own.parent / name).mkdir()
    assert _names(root, "**/project-context.md") == [_file(own)]


@pytest.mark.parametrize("entry", REPO_ENTRIES)
def test_an_empty_folder_marks_a_checkout(tmp_path, entry):
    """The folder counts, not what is in it: a clone cut short can leave a `.git` with no HEAD."""
    root = tmp_path / "project"
    _context(root / "libs" / "shared")
    (root / "libs" / "shared" / entry).mkdir()
    own = _context(root / "docs")
    assert _names(root, "**/project-context.md") == [_file(own)]


@pytest.mark.parametrize("entry", REPO_ENTRIES)
def test_a_link_that_leads_nowhere_marks_a_checkout(tmp_path, entry):
    root = tmp_path / "project"
    _context(root / "libs" / "shared")
    own = _context(root / "docs")
    _link_or_skip(root / "libs" / "shared" / entry, tmp_path / "gone")
    assert _names(root, "**/project-context.md") == [_file(own)]


@pytest.mark.parametrize("entry,pointer",
                         [(".git", None), (".git", WORKTREE), (".hg", None), (".jj", None), (".sl", None)],
                         ids=["git clone", "git worktree", "hg", "jj", "sl"])
def test_the_project_root_is_walked_whatever_holds_it(tmp_path, entry, pointer):
    """The project root is a checkout itself, a linked git worktree at times, and may lie in an install folder or in
    another checkout: only a folder below it can be another project's."""
    outer = _checkout(tmp_path / "node_modules" / "outer")
    root = _checkout(outer / "vendor", pointer, entry)
    files = [_context(root / "docs"), _context(root)]
    assert _names(root, "**/project-context.md") == [_file(path) for path in files]


def test_the_walk_stops_at_a_folder_it_skips(tmp_path, monkeypatch):
    """An install folder can hold a hundred thousand files: the walk never lists it. It lists the root of a checkout
    or of an environment, which is where it reads the marker, and nothing below."""
    root = tmp_path / "project"
    docs = _context(root / "docs")
    _context(root / "node_modules" / "pkg")
    _context(_checkout(root / "libs" / "shared", SUBMODULE).joinpath("docs"))
    _environment(root / "env", "conda-meta")
    walked: list[Path] = []
    real_walk = os.walk

    def spy(top, *args, **kwargs):
        for folder, folders, files in real_walk(top, *args, **kwargs):
            walked.append(Path(folder))
            yield folder, folders, files

    monkeypatch.setattr(helper.os, "walk", spy)
    assert _names(root, "**/project-context.md") == [_file(docs)]
    assert sorted(walked) == sorted([root, root / "docs", root / "env", root / "libs", root / "libs" / "shared"])


def test_the_markers_cost_no_stat(tmp_path, monkeypatch):
    """The walk reads each marker from the listing it makes anyway. It lists each folder once and asks the file system
    about no marker by name, and a folder and all it holds cost the link checks os.walk and _linked make on the folder,
    nothing more: one more `lstat` per folder is what once made a wide tree a fifth slower."""
    root = tmp_path / "project"
    docs = _context(root / "docs")
    plain = [root / "wide" / f"{i:02d}" for i in range(20)]
    for folder in plain:
        folder.mkdir(parents=True)
    for i, entry in enumerate(REPO_ENTRIES):
        _context(_checkout(root / "libs" / str(i), entry=entry))
    _environment(root / "envs" / "a", "pyvenv.cfg")
    _environment(root / "envs" / "b", "conda-meta")
    asked: list[tuple[str, Path]] = []

    def spy(owner, name):
        real = getattr(owner, name)

        def call(path, *args, **kwargs):
            if not isinstance(path, int):
                asked.append((name, Path(os.fsdecode(path))))
            return real(path, *args, **kwargs)

        monkeypatch.setattr(owner, name, call)

    # The os.path names too: on Windows, newer Pythons make them C functions, which call neither os.stat nor os.lstat.
    # islink is then the one call the spy sees; elsewhere its lstat is a second. Python 3.11 has no isjunction.
    for name in ("stat", "lstat", "access", "readlink", "scandir", "listdir"):
        spy(os, name)
    for name in ("exists", "lexists", "isfile", "isdir", "islink", "isjunction"):
        if hasattr(os.path, name):
            spy(os.path, name)
    found = _names(root, "**/project-context.md")
    walked = list(asked)
    # What the two link checks ask of one folder on this system and Python.
    asked.clear()
    os.path.islink(str(plain[0]))
    helper._linked(str(plain[0]))
    checks = len(asked)
    monkeypatch.undo()
    assert found == [_file(docs)]
    assert checks >= 2, "the spy saw no link check"
    markers = {*REPO_ENTRIES, "pyvenv.cfg", "conda-meta"}
    assert [call for call in walked if call[1].name in markers] == []
    listed = [path for name, path in walked if name in ("scandir", "listdir")]
    assert len(listed) == len(set(listed)) and set(plain) <= set(listed), "a folder is listed twice, or not at all"
    for folder in plain:
        assert [call for call in walked if folder in call[1].parents] == []
        asked_of_it = [name for name, path in walked if path == folder and name not in ("scandir", "listdir")]
        assert len(asked_of_it) <= checks, (folder, asked_of_it)


@pytest.mark.parametrize("core", sorted(CORES))
def test_facts_name_a_file_two_entries_name_once(tmp_path, core):
    """The default glob and an explicit path to the same file, or a file link to it, give one entry, where the
    first entry that names it put it."""
    root = _project(tmp_path, core)
    skill = _installed_skill(root)
    docs = _context(root / "docs")
    _team(root, ["file:{project-root}/docs/project-context.md", "Cite sources."])
    proc = _run(skill, root, "workflow", facts=True)
    assert _facts(proc) == [_file(docs), "Cite sources."]
    _link_or_skip(root / "alias.md", docs, directory=False)
    _team(root, ["file:{project-root}/alias.md", "file:{project-root}/docs/*.md"])
    proc = _run(skill, root, "workflow", facts=True)
    assert _facts(proc) == [_file(docs)]
    # The first entry that names the file sets the path it is named by.
    assert helper.resolve_facts(["file:{project-root}/alias.md", DEFAULT_FACT], root.as_posix()) == [
        _file(root / "alias.md")]


@pytest.mark.skipif(os.name == "nt", reason="a POSIX file name that is not UTF-8")
@pytest.mark.parametrize("core", sorted(CORES))
def test_facts_survive_a_folder_name_that_is_not_utf_8(tmp_path, core):
    """A path that is not UTF-8 goes out as its own bytes, instead of an encoding error that drops every override."""
    root = _project(tmp_path, core)
    skill = _installed_skill(root)
    docs = _context(root / "docs")
    try:
        odd = Path(os.fsdecode(os.fsencode(root) + b"/\xff"))
        odd.mkdir()
    except OSError as exc:
        pytest.skip(f"this file system takes no such name: {exc}")
    clashed = _context(odd)
    proc = _run(skill, root, "workflow", facts=True)
    assert proc.returncode == 0, proc.stderr
    facts = json.loads(proc.stdout.decode("utf-8", "surrogateescape"))["workflow"]["persistent_facts"]
    assert facts == [_file(docs), _file(clashed), "Déployer sur AWS uniquement ✓"]
    assert b"/\xff/project-context.md" in proc.stdout


@pytest.mark.parametrize("core", sorted(CORES))
def test_without_facts_core_s_bytes_pass_unchanged(tmp_path, core):
    root = _project(tmp_path, core)
    skill = _installed_skill(root)
    _context(root / "docs")
    _team(root, [f"!{DEFAULT_FACT}"])
    proc = _run(skill, root, "workflow")
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout == _core(root, "--skill", str(skill), "--key", "workflow").stdout
    assert _facts(proc) == [DEFAULT_FACT, f"!{DEFAULT_FACT}"]
    env = _env(SKF_TEST_CORE_STDOUT=json.dumps("not json\n"))
    not_json = _run(skill, root, "workflow", env=env)
    # Core's own bytes, whatever line ending its platform writes (CRLF on Windows).
    assert (not_json.returncode, not_json.stdout) == (0, _core(root, "--skill", str(skill), "--key", "workflow",
                                                                env=env).stdout)


@pytest.mark.parametrize("core", sorted(CORES))
def test_facts_with_nothing_to_resolve_print_core_s_own_bytes(tmp_path, core):
    """With no `file:` or `!` entry, `--facts` prints exactly the bytes core printed, so its layout is core's."""
    root = _project(tmp_path, core)
    skill = root / ".claude" / "skills" / SKILL
    skill.mkdir(parents=True)
    (skill / "customize.toml").write_bytes(b'[workflow]\nname = "default"\npersistent_facts = ["Cite sources."]\n')
    for keys in (("workflow",), ("workflow.persistent_facts",), ()):
        proc = _run(skill, root, *keys, facts=True)
        assert proc.returncode == 0, proc.stderr
        assert proc.stdout == _core(root, "--skill", str(skill), *(w for key in keys for w in ("--key", key))).stdout


@pytest.mark.parametrize("core", sorted(CORES))
def test_facts_with_nothing_to_resolve_keep_core_s_crlf_line_endings(tmp_path, core):
    """Core on Windows prints CRLF: with nothing to resolve, `--facts` hands those bytes on, not a re-serialization."""
    root = _project(tmp_path, core)
    skill = _installed_skill(root)
    crlf = '{\r\n  "workflow": {\r\n    "persistent_facts": [\r\n      "Cite sources."\r\n    ]\r\n  }\r\n}\r\n'
    env = _env(SKF_TEST_CORE_STDOUT=json.dumps(crlf))
    proc = _run(skill, root, "workflow", env=env, facts=True)
    assert proc.returncode == 0, proc.stderr
    # The fake core's own bytes (on Windows its text-mode stdout turns each `\r\n` into `\r\r\n`), unchanged.
    printed = _core(root, "--skill", str(skill), "--key", "workflow", env=env).stdout
    assert b"\r\n" in printed
    assert proc.stdout == printed


@pytest.mark.parametrize("core", sorted(CORES))
@pytest.mark.parametrize("stdout", ["not json\n", "", "[1, 2]\n", '"text"\n'], ids=["text", "empty", "list", "string"])
def test_facts_on_output_that_is_no_json_object_print_nothing(tmp_path, core, stdout):
    root = _project(tmp_path, core)
    skill = _installed_skill(root)
    proc = _run(skill, root, "workflow", env=_env(SKF_TEST_CORE_STDOUT=json.dumps(stdout)), facts=True)
    assert proc.returncode == 1
    assert proc.stdout == b""
    assert _stderr(proc).splitlines() == ["BMAD core's customization resolver printed no JSON object",
                                          "core's own note"]


@pytest.mark.parametrize("keys", [("workflow",), ("workflow.persistent_facts",), ()], ids=["table", "key", "whole"])
def test_facts_resolve_every_shape_core_prints(tmp_path, keys):
    root = _project(tmp_path, "6.12")
    skill = _installed_skill(root)
    docs = _context(root / "docs")
    proc = _run(skill, root, *keys, facts=True)
    assert proc.returncode == 0, proc.stderr
    data = json.loads(proc.stdout.decode("utf-8"))
    expected = [_file(docs), "Déployer sur AWS uniquement ✓"]
    if keys == ("workflow.persistent_facts",):
        assert data == {"workflow.persistent_facts": expected}
    else:
        assert data == {"workflow": {**MERGED, "persistent_facts": expected}}
    # In core's layout: two-space indent, the fact outside ASCII as UTF-8, a closing newline.
    assert proc.stdout == (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def test_facts_resolve_ferris_s_agent_table(tmp_path):
    root = _project(tmp_path, "6.12")
    skill = root / ".claude" / "skills" / SKILL
    skill.mkdir(parents=True)
    (skill / "customize.toml").write_bytes(b'[agent]\npersistent_facts = ["file:{project-root}/**/project-context.md"]\n')
    (root / "_bmad" / "custom" / f"{SKILL}.toml").write_bytes(
        b'[agent]\npersistent_facts = ["file:{project-root}/docs/style.md", "!file:{project-root}/docs/style.md"]\n')
    docs = _context(root / "docs")
    for keys, pick in ((("agent",), lambda d: d["agent"]["persistent_facts"]),
                       (("agent.persistent_facts",), lambda d: d["agent.persistent_facts"])):
        proc = _run(skill, root, *keys, facts=True)
        assert proc.returncode == 0, proc.stderr
        assert pick(json.loads(proc.stdout.decode("utf-8"))) == [_file(docs)]


def test_the_kickoff_loads_the_files_the_helper_names(tmp_path):
    """Campaign's load_facts runs the helper's own resolution: the same drop, the same files, in the same order."""
    kickoff = _load("campaign_render_kickoff_for_facts", KICKOFF)
    root = tmp_path / "project"
    files = [_context(root / sub, f"{sub} rule\n") for sub in ("b", "a/deep", "docs")]
    _context(root / "_bmad-output" / ".skf-run" / "x" / "source-1")
    _context(root / ".hidden")
    _context(root / "node_modules" / "pkg")
    _context(_checkout(root / "tools" / "clone"))
    _context(_checkout(root / "libs" / "shared", SUBMODULE))
    _environment(root / "venv", "pyvenv.cfg")
    vendored = _context(root / "vendor" / "house-rules")
    (root / "style.md").write_bytes(b"house style\n")
    entries = [DEFAULT_FACT, "Cite sources.", "file:{project-root}/style.md", "!file:{project-root}/style.md",
               "file:{project-root}/_bmad-output/.skf-run/**/project-context.md",
               "file:{project-root}/vendor/house-rules/project-context.md"]
    resolved = helper.resolve_facts(entries, root.as_posix())
    assert resolved == [_file(path) for path in sorted(files, key=lambda p: p.as_posix())] + [
        "Cite sources.", _file(vendored)]
    facts = kickoff.load_facts(entries, str(root))
    assert [fact.split("`")[1] if fact.startswith("From `") else fact for fact in facts] == [
        entry.removeprefix("file:") for entry in resolved]


def test_the_shared_resolution_unit_by_unit(tmp_path):
    assert helper.drop_entries(["One.", "Two.", "One.", "!One.", "One.", "!Gone."]) == ["Two.", "One."]
    # Anything but a `file:` string stays where it is, a value that is not a list included.
    assert helper.resolve_facts(["Cite.", 3, None, {"a": 1}], tmp_path.as_posix()) == ["Cite.", 3, None, {"a": 1}]
    data = {"workflow": {"persistent_facts": "file:{project-root}/x.md", "name": "w"}, "other": [1]}
    assert helper.resolve_output(json.loads(json.dumps(data)), tmp_path.as_posix(), print) == data
    # A strict caller (no on_problem) gets the reason as an exception.
    with pytest.raises(FileNotFoundError, match="names no file"):
        helper.resolve_facts(["file:{project-root}/missing.md"], tmp_path.as_posix())
    with pytest.raises(ValueError, match=r"\{project-root\}.*pass --project-root"):
        helper.resolve_facts([DEFAULT_FACT], None)
    notes = []
    assert helper.resolve_facts([DEFAULT_FACT], None, notes.append) == [DEFAULT_FACT] and len(notes) == 1
    # A root with glob characters is taken literally.
    odd = tmp_path / "proj [old]"
    ctx = _context(odd / "sub")
    assert helper.resolve_facts([DEFAULT_FACT], odd.as_posix()) == [_file(ctx)]


def test_help_is_ascii_and_the_parser_is_importable():
    """The helper-call contract test parses every SKF call with _build_parser(); --help survives any console."""
    parser = helper._build_parser()
    args = parser.parse_args(["--skill", "s", "--project-root", "p", "--key", "a", "--key", "b"])
    assert (args.skill, args.project_root, args.key, args.facts) == ("s", "p", ["a", "b"], False)
    assert parser.parse_args(["--skill", "s", "--project-root", "p", "--key", "a", "--facts"]).facts is True
    proc = subprocess.run([sys.executable, str(HELPER), "--help"], capture_output=True, timeout=60,
                          env=_env(PYTHONIOENCODING="ascii"))
    assert proc.returncode == 0, proc.stderr
    proc.stdout.decode("ascii")
    assert HELPER.read_bytes().decode("ascii")
