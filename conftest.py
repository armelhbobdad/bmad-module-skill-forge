"""Suite-wide pytest setup: keep a hook's git environment away from the tests.

git exports GIT_INDEX_FILE to its hooks (an absolute path for
`git commit -a` and `git commit <path>`), plus GIT_DIR when the hook runs
in a linked worktree; `git rebase --exec` and `!` aliases export them too.
`.husky/pre-commit` runs `npm test`, so a fixture running
`git -C <tmp repo>` would read and write the commit's index, or the
repository itself. `git commit` also exports the author's name, email and
date, which would become every fixture commit's author.

The repository, config and identity variables are dropped here, before any
test module is imported. Every git child also gets no system config and a
global config that only points git's global ignore and attributes files at
an empty file, so a developer's signing, hooks path, `git -c` settings,
~/.config/git/ignore or ~/.config/git/attributes never reach a fixture.
A hook also receives GIT_EDITOR (a no-op editor) and GIT_EXEC_PATH (the
running git's helper folder); both are harmless and stay.

git discovery also stops at pytest's base temp folder, so a plain folder a
test creates is never taken for part of a repository that happens to hold
the temp root (a home folder under git, a TMPDIR or --basetemp inside a
checkout).

pytest loads this file for every test file under test/, whether
package.json test:python collects the folder or one file is named on the
command line; only --noconftest skips it.

It also holds `cpu_growth`, for a test that some work grows no faster than
its input: a limit on the clock fails on a busy machine. `limit_from`,
`grandchild` and `stepped_clock` keep a test of a wait or a time limit from
failing because the machine was slow for a few seconds.
"""

from __future__ import annotations

import itertools
import math
import os
import subprocess
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

# `git rev-parse --local-env-vars` (git 2.47) plus GIT_NAMESPACE. Must
# cover GIT_LOCATION_VARS in skf-check-workspace-drift.py,
# skf-merge-ccc-exclusions.py, skf-ccc-git-hygiene.py and
# skf-source-tree.py; test/test-skf-conftest.py checks them all.
SCRUBBED_GIT_VARS = (
    "GIT_DIR",
    "GIT_WORK_TREE",
    "GIT_INDEX_FILE",
    "GIT_PREFIX",
    "GIT_COMMON_DIR",
    "GIT_OBJECT_DIRECTORY",
    "GIT_ALTERNATE_OBJECT_DIRECTORIES",
    "GIT_NAMESPACE",
    "GIT_CONFIG",
    "GIT_CONFIG_PARAMETERS",
    "GIT_CONFIG_COUNT",
    "GIT_IMPLICIT_WORK_TREE",
    "GIT_GRAFT_FILE",
    "GIT_NO_REPLACE_OBJECTS",
    "GIT_REPLACE_REF_BASE",
    "GIT_SHALLOW_FILE",
)

# The author variables `git commit` exports to its hooks, and their
# committer counterparts: a fixture commit takes its identity from the
# fixture repository's own config and its date from the clock.
SCRUBBED_IDENTITY_VARS = (
    "GIT_AUTHOR_NAME",
    "GIT_AUTHOR_EMAIL",
    "GIT_AUTHOR_DATE",
    "GIT_COMMITTER_NAME",
    "GIT_COMMITTER_EMAIL",
    "GIT_COMMITTER_DATE",
)

# The effort level Claude Code exports to its Bash tool, which the result
# emitter stamps into an envelope's `cost`: a suite started from a Claude
# Code session would otherwise find the session's level in every envelope a
# test compares whole. A test of that stamp sets the variable itself.
SCRUBBED_SESSION_VARS = ("CLAUDE_EFFORT",)

for _var in (*SCRUBBED_GIT_VARS, *SCRUBBED_IDENTITY_VARS, *SCRUBBED_SESSION_VARS):
    os.environ.pop(_var, None)


def _config_path(path) -> str:
    """A path as a quoted git config value (forward slashes, escaped)."""
    text = path.as_posix().replace("\\", "\\\\").replace('"', '\\"')
    return f'"{text}"'


@pytest.fixture(autouse=True, scope="session")
def _hermetic_git_config(tmp_path_factory):
    """Give every git child a near-empty global config and no system config,
    and stop its repository discovery at the base temp folder.

    git reads $XDG_CONFIG_HOME/git/ignore and git/attributes (else the same
    files under ~/.config) whatever GIT_CONFIG_GLOBAL names, so the global
    config sets core.excludesFile and core.attributesFile to an empty file.
    XDG_CONFIG_HOME itself is left alone because git is not its only reader:
    the real tool probes some tests run (ccc, qmd) would see it too.

    GIT_CEILING_DIRECTORIES names the base temp folder: git never moves up
    into it, so a repository a test creates at or below its own tmp_path is
    still found, and a folder that is not one never resolves to a repository
    above the base temp folder. A test may set its own, lower ceiling.
    """
    folder = tmp_path_factory.mktemp("git-config")
    empty = folder / "empty"
    empty.write_bytes(b"")
    global_config = folder / "gitconfig"
    global_config.write_bytes(
        (
            "[core]\n"
            f"\texcludesFile = {_config_path(empty)}\n"
            f"\tattributesFile = {_config_path(empty)}\n"
        ).encode("utf-8")
    )
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("GIT_CONFIG_GLOBAL", str(global_config))
        mp.setenv("GIT_CONFIG_NOSYSTEM", "1")
        mp.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path_factory.getbasetemp()))
        yield


def _written(path: Path) -> bool:
    try:
        return path.stat().st_size > 0
    except OSError:
        return False


@pytest.fixture
def limit_from(monkeypatch):
    """limit_from(path): a time limit on a child starts once `path` holds something, or once the child has ended.

    A test of a time limit gives a short one to a child that never ends by itself. A slow machine can use that limit up
    before the child has done what the test looks at, so the child writes `path` when it has.
    """
    def start(path: Path) -> None:
        class Popen(subprocess.Popen):
            def wait(self, timeout=None):
                while timeout is not None and not _written(path) and self.poll() is None:
                    time.sleep(0.01)
                return super().wait(timeout)

        monkeypatch.setattr(subprocess, "Popen", Popen)

    return start


# Says it runs, then writes the last path once the test lets it go. It ends by itself after about a minute.
GRANDCHILD = """
import pathlib, sys, time
started, go, survived = map(pathlib.Path, sys.argv[1:])
started.write_text("x")
for _ in range(6000):
    if go.exists():
        survived.write_text("x")
        break
    time.sleep(0.01)
"""


@pytest.fixture
def grandchild(tmp_path_factory):
    """A process a stopped child must take with it. The child runs `argv` (sys.executable comes first); `started` holds
    something once it runs. After the stop, survived() lets it go and says whether it was still there: it writes nothing
    before that, however late the stop comes. The paths are arguments, not code, so a Windows path cannot break it."""
    folder = tmp_path_factory.mktemp("grandchild")
    started, go, marker = (folder / name for name in ("started", "go", "survived"))

    def survived() -> bool:
        go.write_text("x")
        end = time.monotonic() + 2
        while not marker.exists() and time.monotonic() < end:
            time.sleep(0.02)
        return marker.exists()

    return SimpleNamespace(argv=["-c", GRANDCHILD, str(started), str(go), str(marker)], started=started,
                           survived=survived)


@pytest.fixture
def stepped_clock(monkeypatch):
    """stepped_clock(mod): mod gets a clock that only its own sleeps move, returned as [seconds].

    A short wait then ends after the same tries on every machine, where a pause could use it up before the second."""
    def give(mod) -> list[float]:
        now = [0.0]

        def sleep(seconds: float) -> None:
            now[0] += seconds

        monkeypatch.setattr(mod, "time", SimpleNamespace(monotonic=lambda: now[0], sleep=sleep))
        return now

    return give


@pytest.fixture
def cpu_growth():
    """growth(call, small, large, limit=24): the CPU time call(large) takes, over that of call(small).

    Give two inputs of one shape, the large one 8 times as long as the small one. Work that reads its input once then
    grows about 8 times and work that reads it again for each of its parts about 64 times, so a test asserts a growth
    under 24. A fault that reads a bounded stretch again is slow without growing faster than its input: compare that
    one with a harmless input of the same length, given as `small`. A test that asserts another limit gives it here too.

    Both are CPU time of this process, which other load moves far less than a time on the clock. It still moves it: on a
    slower core, on a core another program shares or while Python collects its garbage, the same work can take several
    times as much. So the two are measured in turn, in three rounds or more, and the least of each is compared, the one
    nearest to the work itself. The least ratio would not do: a slow window for `small` would hide a real fault.

    A growth at or over the limit is measured again until 30 s of CPU time are used, so a slow window has to last that
    long to fail a test. Nine rounds were too few: they took 5 s on a Windows runner, and one pass read as 25 in each. A
    fault that takes minutes fails after its first round.

    In a round, each call is repeated until 0.1 s has been used, so one short run, or a coarse clock (15 ms on Windows),
    does not decide the result.
    """
    def cost(call, given) -> float:
        runs, spent, began = 0, 0.0, time.process_time()
        while spent < 0.1:
            call(given)
            runs, spent = runs + 1, time.process_time() - began
        return spent / runs

    def growth(call, small, large, limit=24) -> float:
        began, least_small, least_large = time.process_time(), math.inf, math.inf
        for done in itertools.count(1):
            least_small = min(least_small, cost(call, small))
            least_large = min(least_large, cost(call, large))
            grown = least_large / least_small
            if done >= 3 if grown < limit else time.process_time() - began > 30:
                return grown

    return growth
