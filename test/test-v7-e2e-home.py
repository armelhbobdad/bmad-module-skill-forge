#!/usr/bin/env python3
"""test/e2e/v7_e2e.py: its `migrate` calls get an empty home folder, and no other command does.

migrate looks for Skill Forge in the home folder too, so one that whoever runs
the e2e has installed there would change the result it checks. npx and uv need
the real home folder, for their caches. A GitHub runner's home folder holds no
Skill Forge, so the e2e jobs pass with either: only these tests see it.

They run no command. The e2e's `subprocess.run` is a stub that records what each
command would have got, below the e2e's own Runner.

Covers:
  - migrate, as text and as JSON, gets HOME and USERPROFILE set to an empty
    folder in the work folder
  - every other kind of command keeps the HOME and USERPROFILE of the run
  - no other code of the e2e passes a home folder or runs the helper CLI, so a
    scenario cannot run migrate with the real one
"""

from __future__ import annotations

import ast
import importlib.util
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

E2E = Path(__file__).resolve().parent / "e2e" / "v7_e2e.py"
HOME_VARIABLES = ("HOME", "USERPROFILE")


@pytest.fixture
def e2e(monkeypatch, tmp_path):
    """The e2e's Context on a work folder, the environment of each command it runs, and the real home folder."""
    spec = importlib.util.spec_from_file_location("v7_e2e", E2E)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    ran = []

    def run(argv, *, env, **_):
        ran.append(env)
        return subprocess.CompletedProcess(argv, 0, stdout="{}", stderr="")

    monkeypatch.setattr(module, "subprocess", SimpleNamespace(run=run, TimeoutExpired=subprocess.TimeoutExpired))
    monkeypatch.setattr(module, "tool", lambda name: name)
    real = tmp_path / "real-home"
    for name in HOME_VARIABLES:
        monkeypatch.setenv(name, str(real))
    context = module.Context(tmp_path / "work", module.CORE_TOOLS_RELEASE, "skills-cli")
    return SimpleNamespace(context=context, ran=ran, real=real)


def homes(ran):
    return [tuple(env[name] for name in HOME_VARIABLES) for env in ran]


@pytest.mark.parametrize("method", ["migrate", "migrate_json"])
def test_migrate_gets_an_empty_home_folder(e2e, tmp_path, method):
    getattr(e2e.context, method)(tmp_path, "--dry-run", label="migrate")
    [(home, profile)] = homes(e2e.ran)
    assert home == profile != str(e2e.real)
    assert Path(home).is_relative_to(e2e.context.work)
    assert list(Path(home).iterdir()) == []


@pytest.mark.parametrize(
    "command",
    [
        pytest.param(lambda context, project: context.skills_add(project, "source", "add"), id="skills add"),
        pytest.param(lambda context, project: context.setup_py(project, label="setup"), id="setup.py"),
        pytest.param(lambda context, project: context.preflight(project, label="preflight"), id="preflight"),
        pytest.param(lambda context, project: context.run(["git", "init"], cwd=project, label="git"), id="run"),
    ],
)
def test_every_other_command_keeps_the_real_home_folder(e2e, tmp_path, command):
    # After a migrate, so an empty home folder that lasts would show.
    e2e.context.migrate(tmp_path, "--dry-run", label="migrate")
    command(e2e.context, tmp_path)
    assert homes(e2e.ran)[1:] == [(str(e2e.real), str(e2e.real))]


def test_only_migrate_runs_the_helper_or_passes_a_home_folder():
    tree = ast.parse(E2E.read_text(encoding="utf-8"))
    passes_home, runs_helper = set(), set()
    for function in (node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)):
        for node in ast.walk(function):
            if isinstance(node, ast.Call) and any(keyword.arg == "home" for keyword in node.keywords):
                passes_home.add(function.name)
            if isinstance(node, ast.Name) and node.id == "CLI":
                runs_helper.add(function.name)
    assert (passes_home, runs_helper) == ({"migrate"}, {"migrate"})
