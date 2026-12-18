#!/usr/bin/env python3
"""quality.yaml's concurrency group: which run cancels which.

GitHub is at times short of macOS runners, and python (macos-latest) is a
required check, so a new push to a pull request cancels the run of the commit
it replaces. Runs that share a group never run together. By GitHub's documented
rule, one run can wait for a group: a run that comes while another holds the
group takes that place, which cancels the run that waited there, and with
cancel-in-progress it also cancels the run that holds the group. These tests
evaluate the workflow's own two expressions for each way a run starts, then
apply that rule.

Covers:
  - The events that start the workflow: pull_request with GitHub's default
    activity types (opened, synchronize, reopened) and workflow_dispatch. A
    new event or type has to be thought through here first
  - A new push cancels the run of the commit it replaces, on its own pull
    request only, whatever the branches are called
  - A reopened pull request starts a second run on the same commit, which
    cancels the first and is left to finish
  - A re-run ends no run in progress, so one of a replaced commit waits for
    the newest commit's run. It does replace a run that still waits for the
    group, the newest commit's included. A new push cancels a re-run
  - A workflow_dispatch run has a group of its own, as any other event would
  - The release's bot pull request: its runs have groups of their own, so none
    of them, the dispatched run included, can cancel another, and no check on
    the release commit is ever cancelled by the group. The branch prefix is
    the one release.yaml pushes
  - No other workflow uses a group of this one: a group is shared by the
    whole repository
  - The block has no other key, and no job has a group of its own, which could
    cancel a job of the dispatched run
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).parent.parent
WORKFLOWS = REPO_ROOT / ".github" / "workflows"
BOT_BRANCH = "release/bot/v3.0.0-42-1"

TOKEN = re.compile(
    r"\s*(?:(?P<text>'(?:[^']|'')*')|(?P<op>&&|\|\||==|!=|!|\(|\)|,)|(?P<call>[A-Za-z]\w*)(?=\()|(?P<name>[A-Za-z_][\w.-]*))"
)
# GitHub's && and || give one of their operands, as Python's and and or do, and
# both count null, false, 0 and the empty string as false.
OPERATORS = {"&&": "and", "||": "or", "!": "not", "==": "==", "!=": "!=", "(": "(", ")": ")", ",": ","}
FUNCTIONS = {
    "startsWith": lambda text, prefix: str(text or "").lower().startswith(prefix.lower()),
    "format": lambda pattern, *values: pattern.format(*values),
}


def evaluate(expression: str, context: dict[str, object]) -> object:
    """The value of a GitHub expression made of string literals, the operators and functions above, and `context`."""
    python, pos, text = [], 0, expression.strip()
    while pos < len(text):
        token = TOKEN.match(text, pos)
        assert token, f"cannot read {text[pos:]!r} in {expression!r}"
        pos = token.end()
        kind, raw = token.lastgroup, token.group(token.lastgroup)
        if kind == "op":
            python.append(OPERATORS[raw])
        elif kind == "text":
            python.append(repr(raw[1:-1].replace("''", "'")))
        elif kind == "call":
            assert raw in FUNCTIONS, f"unknown function {raw} in {expression!r}"
            python.append(raw)
        else:
            assert raw in context, f"unknown context {raw} in {expression!r}"
            python.append(f"context[{raw!r}]")
    return eval(" ".join(python), {"__builtins__": {}, "context": context, **FUNCTIONS})


def load(name: str) -> dict:
    return yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf-8"))


class Run:
    """One run of quality.yaml: its group, and whether it ends the run it finds there."""

    def __init__(self, run_id: int, event: str, pr: int | None = None, branch: str = "", attempt: int = 1):
        concurrency = load("quality.yaml").get("concurrency")
        assert concurrency, "quality.yaml has no concurrency group, so a replaced commit's run keeps its runners"
        context = {
            "github.event_name": event,
            "github.event.pull_request.number": pr,
            # Set on a pull_request run only.
            "github.head_ref": branch if event == "pull_request" else "",
            "github.run_id": str(run_id),
            "github.run_attempt": str(attempt),
        }

        def fill(value: object) -> str:
            return re.sub(r"\$\{\{(.*?)\}\}", lambda m: str(evaluate(m.group(1), context)), str(value), flags=re.DOTALL)

        self.run_id = run_id
        self.group = fill(concurrency["group"]).lower()
        cancels = fill(concurrency["cancel-in-progress"])
        assert cancels in ("True", "False"), cancels
        self.cancels = cancels == "True"


def pull_request(run_id: int, pr: int = 7, branch: str = "fix/a", attempt: int = 1) -> Run:
    return Run(run_id, "pull_request", pr, branch, attempt)


def dispatch(run_id: int, branch: str = BOT_BRANCH) -> Run:
    return Run(run_id, "workflow_dispatch", branch=branch)


def cancelled(*runs: Run, winding_down: bool = False) -> list[int]:
    """The ids of the runs GitHub cancels when these start in order, each before the ones ahead of it have finished.

    A cancelled run takes a moment to end, and holds its group until then: with `winding_down`, the run that
    cancelled it still waits when the next one starts.
    """
    holds: dict[str, Run] = {}
    waits: dict[str, Run] = {}
    ended: list[int] = []
    for run in runs:
        if run.group not in holds:
            holds[run.group] = run
            continue
        # One place to wait in, whatever cancel-in-progress says.
        if run.group in waits:
            ended.append(waits[run.group].run_id)
        waits[run.group] = run
        if run.cancels:
            if holds[run.group].run_id not in ended:
                ended.append(holds[run.group].run_id)
            if not winding_down:
                holds[run.group] = waits.pop(run.group)
    return ended


def test_the_events_that_start_the_workflow_are_the_ones_tested_here():
    workflow = load("quality.yaml")
    # No `types`, so GitHub's default ones: opened, synchronize, reopened.
    assert workflow.get("on", workflow.get(True)) == {"pull_request": {"branches": ["**"]}, "workflow_dispatch": None}


def test_a_new_push_cancels_the_run_of_the_commit_it_replaces():
    assert cancelled(pull_request(1), pull_request(2), pull_request(3)) == [1, 2]


def test_a_push_leaves_the_runs_of_other_pull_requests_alone():
    # The second one comes from a fork whose branch has the same name.
    assert cancelled(pull_request(1, pr=7, branch="fix/a"), pull_request(2, pr=8, branch="fix/a")) == []


def test_a_reopened_pull_request_ends_with_one_full_run():
    opened, reopened = pull_request(1), pull_request(2)
    assert cancelled(opened, reopened) == [1]
    # Nothing is cancelled when the first run had finished: it left the group.
    assert cancelled(reopened) == []


def test_a_re_run_of_a_replaced_commit_waits_for_the_newest_run_in_progress():
    newest, old_again = pull_request(2), pull_request(1, attempt=2)
    assert old_again.group == newest.group
    assert cancelled(newest, old_again) == []


def test_a_re_run_replaces_a_run_that_still_waits_even_the_newest_one():
    # Run 3 waits for run 2, which it cancelled, to end. A re-run of run 1
    # takes its place, and the newest commit is left without a full run:
    # RELEASING.md, "When GitHub has no macOS runner", says how to start one.
    assert cancelled(pull_request(2), pull_request(3), pull_request(1, attempt=2), winding_down=True) == [2, 3]
    # The same between two re-runs that wait for the newest run.
    assert cancelled(pull_request(3), pull_request(1, attempt=2), pull_request(2, attempt=2)) == [1]


def test_a_new_push_cancels_a_re_run():
    assert cancelled(pull_request(1, attempt=2), pull_request(2)) == [1]
    # One that waits too.
    assert cancelled(pull_request(2), pull_request(1, attempt=2), pull_request(3)) == [1, 2]


@pytest.mark.parametrize("event", ["workflow_dispatch", "push", "merge_group", "schedule"])
def test_a_run_no_pull_request_started_shares_its_group_with_none(event):
    runs = [Run(1, event, branch="main"), Run(2, event, branch="main"), pull_request(3), pull_request(4, pr=1)]
    assert len({run.group for run in runs}) == 4
    assert cancelled(*runs) == []


def test_a_dispatched_run_and_the_pull_request_run_of_its_branch_leave_each_other_alone():
    assert cancelled(pull_request(1), dispatch(2, branch="fix/a")) == []
    assert cancelled(dispatch(2, branch="fix/a"), pull_request(1)) == []


def test_no_run_on_the_release_commit_is_ever_cancelled():
    # In either order, with the bot pull request reopened, and each run run
    # again: the wait of release.yaml reads the newest check of each name on
    # that commit, so a cancelled one there could stop the release.
    runs = [
        pull_request(1, pr=9, branch=BOT_BRANCH),
        dispatch(2),
        pull_request(3, pr=9, branch=BOT_BRANCH),
        dispatch(4),
    ]
    assert cancelled(*runs) == cancelled(*reversed(runs)) == []
    assert len({run.group for run in runs}) == len(runs)


def test_the_group_of_the_workflow_is_the_only_one_and_has_no_other_key():
    # A job's own group could cancel a job of the dispatched run, which the
    # tests above would not see, and `queue: max` is refused beside
    # cancel-in-progress.
    workflow = load("quality.yaml")
    assert set(workflow["concurrency"]) == {"group", "cancel-in-progress"}
    assert [name for name, job in workflow["jobs"].items() if "concurrency" in job] == []


def test_the_bot_branch_is_the_one_release_yaml_pushes():
    steps = load("release.yaml")["jobs"]["release"]["steps"]
    script = next(s["run"] for s in steps if s.get("name") == "Push commit to temp branch")
    pushed = re.search(r'^TEMP_BRANCH="([^"$]+)\$NEW_VERSION', script, re.MULTILINE)
    assert pushed, script
    prefix = re.search(r"startsWith\(github\.head_ref, '([^']+)'\)", load("quality.yaml").get("concurrency", {}).get("group", ""))
    assert prefix, "the group does not set the release's bot branch apart"
    assert pushed.group(1).startswith(prefix.group(1))


def test_no_other_workflow_uses_a_group_of_this_one():
    prefix = load("quality.yaml").get("concurrency", {}).get("group", "").split("${{")[0]
    assert prefix == "quality-"
    for path in sorted([*WORKFLOWS.glob("*.yaml"), *WORKFLOWS.glob("*.yml")]):
        workflow = load(path.name)
        found = [workflow.get("concurrency"), *(job.get("concurrency") for job in workflow["jobs"].values())]
        for concurrency in filter(None, found):
            group = concurrency if isinstance(concurrency, str) else concurrency["group"]
            assert path.name == "quality.yaml" or not group.lower().startswith(prefix), f"{path.name}: {group}"
