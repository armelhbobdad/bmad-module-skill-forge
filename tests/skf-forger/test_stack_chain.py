#!/usr/bin/env python3
"""Tests for a chain that comes to a stack skill: pipeline-journal.py stops it before Update Skill, which refuses every
stack, and asks for Create Stack Skill.

A chain runs through the journal's own commands, on a stack that is on disk, with the envelope each workflow prints:
  - before a US on a stack the chain stops, for a code-mode and a composed stack, given by its name or by a path; the
    US step is `halted` with the reason, and the offer `rebuild-stack` names the SS to run
  - once SS ran, `reopen` goes on at TS, on the stack by its name, and the chain can end `success`; it refuses the stack
    the chain stopped on, and a headless resume, which asks nothing, goes on as well once the stack is another build
  - a halt whose offer led to US (AS CRITICAL, TS FAIL, US itself) keeps its reason and gets that offer; so does an audit
    with no baseline, which a stack gets only when it is built again
  - `reopen` makes the same check, so a chain an earlier version parked or stopped gets it too
  - in a chain on several skills, a repair or a new build changes the skill of no later step
  - every other skill, and a stack nobody can read, goes on as before, and one call scans the inventory once at most
"""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

HERE = Path(__file__).resolve().parent


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


rule = load("skf_repair_loop_stack_tests", HERE / "test_repair_loop.py")
journal = load("skf_pipeline_journal_stack_tests", HERE / "test_pipeline_journal.py")
mod, envelope = journal.mod, journal.envelope
clock, cli = journal.clock, journal.cli  # its fixtures

STACK = "acme-stack"
INPUTS = "with the inputs the stack was built with"
REFUSED = "a stack skill is re-composed with skf-create-stack-skill, never updated"
BLOCKED = f"blocked: stack-skill: {REFUSED}"
FAIL_OFFER = f"US {STACK} --from-test-report, then TS EX"


class Chain(journal.Chain):
    """A chain whose calls pass the folders, as pipeline-mode.md does."""

    @property
    def folders(self) -> tuple:
        return "--forge-data-folder", self.forge, "--skills-output-folder", self.skills

    def skill(self, name: str = STACK, *, skill_type="stack", composed=False, by="create-stack-skill") -> str:
        """A skill on disk; returns the code that builds it again when it is a stack."""
        package = self.skills / name / "1.0.0" / name
        metadata = {"name": name, "version": "1.0.0", "skill_type": skill_type, "generated_by": by,
                    "generation_date": "2026-03-01T09:00:00Z", **({"mode": "compose"} if composed else {})}
        held = {"entries": [], **({"constituents": [{"skill_name": "hono"}]} if composed else {})}
        for path, value in ((package / "metadata.json", metadata),
                            (self.forge / name / "1.0.0" / "provenance-map.json", held)):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(value), encoding="utf-8")
        (package / "SKILL.md").write_text(f"---\nname: {name}\n---\n# {name}\n", encoding="utf-8")
        journal._link_active(self.skills / name / "active", "1.0.0")
        return f"SS {name} mode=compose" if composed else f"SS {name}"

    def built(self, name: str = STACK, version: str = "1.0.0", date: str = "2026-03-02T09:00:00Z") -> None:
        """What a run of Create Stack Skill changes: it writes the same version again, or another one, with its date."""
        group = self.skills / name
        if version != "1.0.0":
            shutil.copytree(group / "1.0.0", group / version)
            active = group / "active"
            active.unlink() if active.is_symlink() else active.rmdir()  # a junction on Windows
            journal._link_active(active, version)
        path = group / version / name / "metadata.json"
        path.write_text(json.dumps({**json.loads(path.read_text(encoding="utf-8")), "version": version,
                                    "generation_date": date}), encoding="utf-8")

    def given(self, by: str, name: str = STACK) -> str:
        """The skill as a bracket holds it: its name, or the path of its folder or of its package."""
        group = self.skills / name
        return {"name": name, "folder": group.as_posix(), "package": (group / "1.0.0" / name).as_posix()}[by]

    def record(self, code: str, folders: tuple | None = None, rc: int = 0, **fields) -> dict:
        """The step of a workflow that printed `fields` in its envelope."""
        line = {"AS": as_line, "TS": ts_line, "US": us_line}.get(code, lambda **f: envelope(code, **f))(**fields)
        return self.envelope(code, line, *(self.folders if folders is None else folders), rc=rc)

    def reopened(self, folders: tuple | None = None, rc: int = 0) -> dict:
        self.clock.tick()
        return self.cli("reopen", "--journal", self.journal, *(self.folders if folders is None else folders), code=rc)

    def rebuilt(self, name: str = STACK) -> dict:
        """`reopen` once Create Stack Skill ran."""
        self.built(name)
        return self.reopened()

    def ended(self) -> dict:
        """The chain's end: what `finish` prints, which `resume` offers again when something is left to resume."""
        done = self.finish()
        action = {key: done[key] for key in mod.NEXT_ACTION_KEYS}
        if done["run_dir_kept"]:
            offer = self.resume()
            assert {key: offer[key] for key in mod.NEXT_ACTION_KEYS} == action
            self.offered = offer
        else:
            assert action["offer"] is None and not self.journal.exists()
        return done

    def states(self) -> list:
        return [(step["code"], step["status"], step["reason"]) for step in self.data()["steps"]]


def as_line(severity="MINOR", skill=STACK, **fields) -> str:
    return envelope("AS", **{"skill_name": skill, "drift_score": severity, **fields})


def ts_line(verdict="PASS", skill=STACK, **fields) -> str:
    route = {"PASS": "export-skill", "FAIL": "update-skill"}.get(verdict)
    return envelope("TS", **{"skill_name": skill, "verdict": verdict, "next_workflow": route, **fields})


def us_line(skill=STACK, status="blocked", **fields) -> str:
    error = {"error": {"phase": "init:stack-skill-guard", "reason": f"stack-skill: {REFUSED}"}} if status == "blocked" else {}
    return envelope("US", skf_update={"status": status, "skill_name": skill, **error, **fields})


@pytest.fixture
def chain(tmp_path, cli, clock):
    return Chain(tmp_path, cli, clock)


KINDS = pytest.mark.parametrize("composed", [False, True], ids=["code-mode", "composed"])
FORMS = pytest.mark.parametrize("by", ["name", "folder", "package"])


def goes_on_at_ts(chain: Chain, reopened: dict) -> None:
    """After SS the chain tests and exports the stack by its name, whatever its bracket held."""
    assert (reopened["repair"], reopened["next"]["code"]) == (mod.REBUILD, "TS")
    assert reopened["skill_name"] == STACK and "rebuild" not in chain.data()
    assert reopened["next"]["inputs"].get("target", reopened["next"]["inputs"].get("skill_name")) == STACK
    out = chain.record("TS")
    assert (out["next"]["code"], out["next"]["inputs"]) == ("EX", {"skill_name": STACK})
    if out["handoff"]:  # a split chain runs its export in a session of its own
        chain.reopened()
    chain.step("EX")
    assert chain.finish()["pipeline_status"] == "success"


# --------------------------------------------------------------------------
# Before a US step
# --------------------------------------------------------------------------


@KINDS
@FORMS
@pytest.mark.parametrize("invocation", ["maintain {}", "AS[{}] US[{}] TS EX", "AS[{}] US TS EX", "AS[{}] US[{}] TS[{}] EX"])
def test_the_chain_stops_before_update_skill(chain, invocation, by, composed):
    run = chain.skill(composed=composed)
    chain.start(invocation.replace("{}", chain.given(by)))
    out = chain.record("AS", severity="SIGNIFICANT", next_workflow="create-stack-skill")
    assert (out["recorded"]["status"], out["next"], out["boundary"], out["handoff"]) == ("completed", None, None, None)
    asked = f"run {run}, {INPUTS}"
    assert out["gate"]["message"].endswith(f": run {run} in place of US, {INPUTS}.")
    kept = chain.data()["rebuild"]
    assert list(chain.data())[-1] == "rebuild" and kept == {"skill": STACK, "run": run, "at": 2, "built": kept["built"],
                                                                     "date": "2026-03-01T09:00:00Z",
                                                                     "stopped": "2026-10-01T12:01:00Z"}
    assert chain.states() == [("AS", "completed", None), ("US", "halted", f"user-action-required: {asked}"),
                              ("TS", "pending", None), ("EX", "pending", None)]
    done = chain.ended()
    assert (done["pipeline_status"], done["halt_reason"]) == ("partial", f"user-action-required: {asked}")
    assert {key: done[key] for key in mod.NEXT_ACTION_KEYS} == {
        "offer": "repair", "kind": "quality", "repair": "rebuild-stack", "user_action": asked,
        "route": f"{asked}, then TS EX", "halted_on": {"index": 1, "code": "US", "reason": done["halt_reason"]},
        "resume_at": {"index": 2, "code": "TS"}, "threshold": None}
    assert chain.offered["skill_name"] == STACK
    reopened = chain.rebuilt()
    assert chain.states()[:2] == [("AS", "completed", None), ("US", "skipped", "rebuild-stack")]
    goes_on_at_ts(chain, reopened)


@pytest.mark.parametrize("severity,fields", [
    ("MINOR", {}),
    ("CLEAN", {"next_workflow": "create-stack-skill", "upstream_moved": True, "upstream_ref": "v2"}),
    ("CLEAN", {"next_workflow": "update-skill", "upstream_moved": True, "upstream_ref": "v2"}),
], ids=["minor", "upstream-moved", "upstream-moved-by-an-earlier-audit"])
def test_every_audit_that_goes_on_to_update_skill_stops_there(chain, severity, fields):
    chain.skill()
    chain.start(f"maintain {STACK}")
    assert chain.record("AS", severity=severity, **fields)["next"] is None
    assert chain.ended()["repair"] == "rebuild-stack"


def test_a_clean_audit_still_passes_over_update_skill(chain):
    chain.skill()
    chain.start(f"maintain {STACK}")
    out = chain.record("AS", severity="CLEAN", upstream_moved=False)
    assert (out["next"]["code"], [step["code"] for step in out["skipped"]]) == ("TS", ["US"])


def test_a_split_chain_ends_there_and_hands_nothing_off(chain):
    chain.skill()
    chain.start(f"maintain {STACK} --split-sessions")
    out = chain.record("AS")
    assert (out["next"], out["boundary"], out["handoff"], chain.data()["status"]) == (None, None, None, "halted")
    assert chain.ended()["user_action"] == f"run SS {STACK}, {INPUTS}"


@pytest.mark.parametrize("by,stops", [("name", True), ("folder", False)])
def test_any_step_before_update_skill_stops_the_chain(chain, by, stops):
    """After SF nothing has named the skill of a path, so Update Skill starts and refuses it, as in a chain it leads."""
    chain.skill()
    chain.start(f"SF US[{chain.given(by)}] TS EX")
    out = chain.record("SF", skf_setup={"status": "success"})
    assert (out["next"] is None) is stops
    if not stops:
        assert chain.record("US")["next"] is None
    done = chain.ended()
    assert (done["pipeline_status"], done["repair"], done["resume_at"]["code"]) == ("partial", "rebuild-stack", "TS")
    goes_on_at_ts(chain, chain.rebuilt())


@pytest.mark.parametrize("severity", ["MINOR", "CRITICAL"])
def test_with_nothing_behind_update_skill_the_chain_is_over(chain, severity):
    chain.skill()
    chain.start(f"AS[{STACK}] US[{STACK}]")
    chain.record("AS", severity=severity)
    done = chain.ended()
    review = "review the drift report, then " if severity == "CRITICAL" else ""
    assert (done["repair"], done["route"]) == ("rebuild-stack", f"no resume: {review}run SS {STACK}, {INPUTS}")


@FORMS
def test_the_update_of_another_skill_runs(chain, by):
    """The audit's envelope names the stack, never the skill of the next step."""
    chain.skill()
    chain.skill("hono", skill_type="single", by="create-skill")
    chain.start(f"AS[{chain.given(by)}] US[{chain.given(by, 'hono')}] TS EX")
    out = chain.record("AS")
    assert (out["next"]["code"], out["next"]["inputs"]["target"]) == ("US", chain.given(by, "hono"))
    out = chain.record("US", skill="hono", status="success")
    assert (out["next"]["code"], out["next"]["inputs"]) == ("TS", {"skill_name": "hono"})


@FORMS
def test_the_stack_a_step_made_is_not_the_skill_of_a_path_behind_it(chain, by):
    """No step has named the skill of the path yet, and the envelope of SS names the stack."""
    chain.skill()
    chain.skill("lib", skill_type="single", by="create-skill")
    given = chain.given(by, "lib")
    chain.start(f"SS US[{given}] TS EX")
    out = chain.record("SS", skill_name=STACK)
    assert (out["next"]["code"], out["next"]["inputs"], "rebuild" in chain.data()) == ("US", {"target": given}, False)


# --------------------------------------------------------------------------
# A halt whose offer led to US
# --------------------------------------------------------------------------


@pytest.mark.parametrize("halt,repair,left", [
    ({"severity": "CRITICAL"}, "review-drift-report", ("AS", "completed", "CRITICAL")),
    ({"severity": None, "status": "error", "halt_reason": "no-baseline", "exit_code": 3, "next_workflow": None},
     "rebuild-stack", ("AS", "skipped", "rebuild-stack")),
], ids=["critical", "no-baseline"])
def test_the_update_of_another_skill_behind_the_audit_is_kept(chain, halt, repair, left):
    """The rebuild of the stack stands in for its own update only."""
    chain.skill()
    chain.skill("hono", skill_type="single", by="create-skill")
    chain.start(f"AS[{STACK}] US[hono] TS EX")
    chain.record("AS", **halt)
    assert chain.ended()["repair"] == repair
    chain.built()
    assert (chain.reopened()["next"]["code"], chain.states()[:2]) == ("US", [left, ("US", "pending", None)])


@KINDS
@FORMS
def test_a_critical_audit_keeps_its_halt_and_names_the_rebuild(chain, by, composed):
    run = chain.skill(composed=composed)
    chain.start(f"maintain {chain.given(by)}")
    out = chain.record("AS", severity="CRITICAL", next_workflow="create-stack-skill")
    assert (out["recorded"]["status"], out["recorded"]["reason"], out["next"]) == ("halted", "CRITICAL", None)
    done = chain.ended()
    asked = f"review the drift report, then run {run}, {INPUTS}"
    assert (done["pipeline_status"], done["halt_reason"], done["repair"], done["user_action"], done["route"]) == (
        "failed", "CRITICAL", "rebuild-stack", asked, f"{asked}, then TS EX")
    assert (done["halted_on"]["code"], done["resume_at"]) == ("AS", {"index": 2, "code": "TS"})
    reopened = chain.rebuilt()
    assert chain.states()[:2] == [("AS", "completed", "CRITICAL"), ("US", "skipped", "rebuild-stack")]
    goes_on_at_ts(chain, reopened)


def test_a_critical_audit_with_no_update_behind_it_keeps_its_offer(chain):
    chain.skill()
    chain.start(f"AS[{STACK}] TS EX")
    chain.record("AS", severity="CRITICAL")
    done = chain.ended()
    assert (done["repair"], done["route"]) == ("review-drift-report", "review the drift report, then TS EX")


@FORMS
@pytest.mark.parametrize("invocation,threshold", [("TS[{}] EX", None), ("TS[{}] EX --repair=gaps", None),
                                                  ("maintain {}", None), ("SS TS[min:90] EX", 90)])
def test_a_failed_test_keeps_its_halt_and_names_the_rebuild(chain, invocation, threshold, by):
    run = chain.skill(composed=True)
    chain.start(invocation.replace("{}", chain.given(by)))
    if invocation.startswith("maintain"):
        chain.record("AS", severity="CLEAN")
    if invocation.startswith("SS"):
        chain.record("SS", skill_name=STACK)
    out = chain.record("TS", verdict="FAIL")
    assert (out["recorded"]["reason"], out["next"]) == ("FAIL", None)
    done = chain.ended()
    at = " at the recorded threshold of 90" if threshold else ""
    assert (done["halt_reason"], done["repair"], done["route"], done["threshold"]) == (
        "FAIL", "rebuild-stack", f"run {run}, {INPUTS}, then TS EX{at}", threshold)
    assert done["resume_at"]["code"] == "TS"
    goes_on_at_ts(chain, chain.rebuilt())


@FORMS
@pytest.mark.parametrize("before,named", [("SS", False), ("AS[solo]", True)], ids=["a-stack", "the-same-skill"])
def test_a_failed_test_repairs_the_skill_that_was_tested(chain, before, named, by):
    """The stack an earlier step built has nothing wrong. A path of the skill the chain has a name for keeps the name."""
    chain.skill()
    chain.skill("solo", skill_type="single", by="create-skill")
    given = chain.given(by, "solo")
    chain.start(f"{before} TS[{given}] EX")
    chain.record("SS", skill_name=STACK) if before == "SS" else chain.record("AS", skill="solo", severity="CLEAN")
    chain.record("TS", verdict="FAIL", skill="solo")
    done, skill = chain.ended(), "solo" if named else given
    assert (done["repair"], done["route"]) == ("update-from-test-report", f"US {skill} --from-test-report, then TS EX")
    out = chain.reopened()
    assert (out["next"]["code"], out["next"]["inputs"]) == ("US", {"target": skill, "flags": ["--from-test-report"]})
    assert chain.record("US", skill="solo", status="success")["next"]["inputs"] == {"target": given}


# A chain on more than one skill: each step as (code, the skill it works on), and the one that fails when a repair runs.
MIXED = {
    "a-stack-first": ("SS TS[hono] EX", [("SS", STACK), ("TS", "hono")], STACK),
    "an-update-first": ("US[lib] TS[hono] EX", [("US", "lib"), ("TS", "hono")], "lib"),
    "two-tests": ("TS[lib] TS[hono] EX", [("TS", "lib"), ("TS", "hono")], "lib"),
    "an-update-between": ("SS US[lib] TS[hono] EX", [("SS", STACK), ("US", "lib"), ("TS", "hono")], "lib"),
    "a-maker-behind": ("SS TS[hono] US[lib] TS EX", [("SS", STACK), ("TS", "hono"), ("US", "lib"), ("TS", "lib")], "lib"),
    "the-stack-tested": (f"US[lib] TS[{STACK}] EX", [("US", "lib"), ("TS", STACK)], "lib"),
    "the-stack-audited": (f"US[lib] AS[{STACK}] EX", [("US", "lib"), ("AS", STACK)], "lib"),
    "the-stack-updated": (f"AS[{STACK}] US TS EX", [("AS", STACK), ("US", STACK), ("TS", STACK)], STACK),
    "its-update-behind": (f"US[lib] AS[{STACK}] US[{STACK}] TS EX",
                          [("US", "lib"), ("AS", STACK), ("US", STACK), ("TS", STACK)], STACK),
    "one-skill": ("TS[hono] EX", [("TS", "hono")], "hono"),
    "one-stack": (f"TS[{STACK}] EX", [("TS", STACK)], STACK),
}


@FORMS
@pytest.mark.parametrize("switch", ["", " --split-sessions"], ids=["one-session", "split"])
@pytest.mark.parametrize("name", MIXED)
def test_a_repair_leaves_each_later_step_the_skill_it_had(chain, name, switch, by):
    """The step that failed goes through once its skill is repaired or built again, and the export works on the skill it
    gets when nothing fails."""
    invocation, plan, exported = MIXED[name]
    chain.skill()
    for other in ("hono", "lib"):
        chain.skill(other, skill_type="single", by="create-skill")
    for skill in (STACK, "hono", "lib"):
        invocation = invocation.replace(f"[{skill}]", f"[{chain.given(by, skill)}]")

    def named(out: dict) -> str:
        inputs = out["next"]["inputs"]
        return mod._skill_in(inputs.get("target") or inputs["skill_name"], chain.skills)

    def went(out: dict) -> dict:
        return chain.reopened() if out["handoff"] else out

    def ran(code: str, skill: str) -> dict:
        fields = {"SS": {"skill_name": skill}, "US": {"skill": skill, "status": "success"}}.get(code, {"skill": skill})
        return went(chain.record(code, **fields))

    def export(fails: bool) -> str:
        out = chain.start(invocation + switch)
        for code, skill in plan:
            if out["next"]["code"] == "TS" and code == "TS" and fails and skill != "lib":
                chain.record("TS", skill=skill, verdict="FAIL")
            elif code == "AS" and fails:
                chain.record("AS", severity=None, status="error", halt_reason="no-baseline", exit_code=3,
                             next_workflow=None)
            elif code == "US" and skill == STACK:
                continue  # Create Stack Skill ran in its place
            else:
                out = ran(code, skill)
                continue
            fails = False
            repair = chain.ended()["repair"]
            if repair == mod.REBUILD:
                chain.built(version="1.1.0")
            out = chain.reopened()
            if repair != mod.REBUILD:
                assert (out["next"]["code"], named(out)) == ("US", skill)
                out = ran("US", skill)
            if code == "TS":
                assert (out["next"]["code"], named(out)) == ("TS", skill)
                out = ran("TS", skill)
        assert out["next"]["code"] == "EX"
        skill = named(out)
        chain.step("EX")
        assert chain.finish()["pipeline_status"] == "success"
        return skill

    if name not in ("the-stack-updated", "its-update-behind"):  # Update Skill refuses a stack, so none goes through
        assert export(False) == exported
    assert export(True) == exported


@pytest.mark.parametrize("first,then", [("folder", "package"), ("name", "folder"), ("package", "name")])
def test_a_repair_hands_on_the_one_skill_of_a_chain(chain, first, then):
    """A path stands for its skill, so a test with another path of it is the chain's own."""
    chain.skill("solo", skill_type="single", by="create-skill")
    chain.start(f"AS[{chain.given(first, 'solo')}] TS[{chain.given(then, 'solo')}] EX")
    chain.record("AS", skill="solo")
    chain.record("TS", skill="solo", verdict="FAIL")
    chain.reopened()
    assert chain.record("US", skill="solo", status="success")["data"] == {"skill_name": "solo"}
    assert chain.record("TS", skill="solo")["next"]["inputs"] == {"skill_name": "solo"}


@pytest.mark.parametrize("switch", ["", " --split-sessions"], ids=["one-session", "split"])
@pytest.mark.parametrize("gaps", [[], ["a"]], ids=["passes", "repaired"])
def test_a_repair_loop_leaves_the_export_its_skill(tmp_path, cli, clock, gaps, switch):
    world = rule.World(tmp_path)
    chain = Chain(tmp_path, cli, clock)
    chain.skill("lib", skill_type="single", by="create-skill")
    journal._link_active(chain.skills / "demo" / "active", "1.0.0")

    def went(out: dict) -> dict:
        return chain.reopened() if out["handoff"] else out

    def tested(keys: list) -> dict:
        line = world.tested([rule.gap(key) for key in keys], verdict="FAIL" if keys else "PASS")
        Path(line["report_path"]).write_text(
            f"---\ntestResult: '{line['verdict'].lower()}'\nrunId: '{line['run_id']}'\n---\n", encoding="utf-8")
        return went(chain.envelope("TS", envelope("TS", **line), *chain.folders))

    chain.start(f"US[lib] TS[demo] EX --repair=gaps{switch}")
    out = went(chain.record("US", skill="lib", status="success"))
    if gaps:
        out = tested(gaps)
        assert (out["next"]["code"], out["next"]["inputs"]["target"]) == ("US", "demo")
        world.write("SKILL.md", "# demo\nrepaired\n")
        out = went(chain.record("US", skill="demo", status="success", version="1.0.0"))
    assert (out["next"]["code"], out["next"]["target"]) == ("TS", "demo")
    out = tested([])
    inputs = out["next"]["inputs"]
    assert (out["next"]["code"], inputs.get("target") or inputs["skill_name"]) == ("EX", "lib")


def test_the_repair_of_a_test_with_no_bracket_is_of_the_chains_own_skill(tmp_path, cli, clock):
    """Whatever name the journal holds: the repaired skill is tested again by the name its test printed."""
    world = rule.World(tmp_path)
    chain = Chain(tmp_path, cli, clock)
    journal._link_active(chain.skills / "demo" / "active", "1.0.0")
    chain.start("US[demo-old] TS EX --repair=gaps")
    chain.record("US", skill="demo-old", status="success")
    line = world.tested([rule.gap("a")], verdict="FAIL")
    assert chain.envelope("TS", envelope("TS", **line), *chain.folders)["next"]["inputs"]["target"] == "demo"
    world.write("SKILL.md", "# demo\nrepaired\n")
    out = chain.record("US", skill="demo", status="success", version="1.0.0")
    assert (out["next"]["code"], out["next"]["inputs"]["skill_name"]) == ("TS", "demo")


@pytest.mark.parametrize("gaps,repair", [([], "fix-by-hand"), (["a"], "rebuild-stack")], ids=["score", "blocking-gap"])
@KINDS
def test_only_an_offer_that_led_to_update_skill_changes_after_a_repair_loop(tmp_path, cli, clock, composed, gaps, repair):
    """A loop that ended for the score alone still asks for a repair by hand, with the line that says why."""
    world = rule.World(tmp_path)
    chain = Chain(tmp_path, cli, clock)
    world.write("metadata.json", json.dumps({"name": "demo", "version": "1.0.0", "skill_type": "stack",
                                             "generated_by": "create-stack-skill"}))
    if composed:
        (world.forge / "provenance-map.json").write_text(json.dumps({"entries": [], "constituents": []}), encoding="utf-8")
    journal._link_active(chain.skills / "demo" / "active", "1.0.0")
    chain.start("TS[demo] EX --repair=gaps")
    line = world.tested([rule.gap(key) for key in gaps], verdict="FAIL")
    out = chain.envelope("TS", envelope("TS", **line), *chain.folders)
    held = chain.data()["repair"]
    assert held["stop"] == ("not-repairable" if gaps else "score") and out["repair_line"] == held["line"]
    done = chain.ended()
    run = "SS demo mode=compose" if composed else "SS demo"
    assert (done["repair"], done["user_action"]) == (repair, f"run {run}, {INPUTS}" if gaps else (
        f"fix by hand what the last test report still lists ({held['line']})"))
    # A person went on, so the next test starts a new loop.
    if gaps:
        chain.built("demo")
    assert chain.reopened()["next"]["code"] == "TS" and chain.data()["repair"]["stop"] is None


@KINDS
@FORMS
def test_a_chain_that_starts_with_update_skill_still_starts_it(chain, by, composed):
    run = chain.skill(composed=composed)
    out = chain.start(f"US[{chain.given(by)}] TS EX")
    assert out["next"]["code"] == "US"
    chain.record("US")
    done = chain.ended()
    assert (done["pipeline_status"], done["halt_reason"], done["repair"], done["route"]) == (
        "failed", BLOCKED, "rebuild-stack", f"run {run}, {INPUTS}, then TS EX")
    goes_on_at_ts(chain, chain.rebuilt())


@KINDS
@FORMS
@pytest.mark.parametrize("invocation,steps", [
    ("maintain {}", [("AS", "skipped", "rebuild-stack"), ("US", "skipped", "rebuild-stack")]),
    ("AS[{}] TS EX", [("AS", "skipped", "rebuild-stack")]),
])
def test_an_audit_with_no_baseline_asks_for_the_rebuild(chain, invocation, steps, by, composed):
    """The same audit would halt the same way again: a stack gets its baseline when it is built. For a composed one the
    only such halt is a map that is gone, and its metadata.json then says how it was built."""
    run = chain.skill(composed=composed)
    if composed:
        (chain.forge / STACK / "1.0.0" / "provenance-map.json").unlink()
    chain.start(invocation.replace("{}", chain.given(by)))
    chain.record("AS", severity=None, status="error", halt_reason="no-baseline", exit_code=3, next_workflow=None)
    done = chain.ended()
    assert (done["pipeline_status"], done["halt_reason"], done["repair"], done["route"]) == (
        "failed", "no-baseline", "rebuild-stack", f"run {run}, {INPUTS}, then TS EX")
    reopened = chain.rebuilt()
    assert chain.states()[:len(steps)] == steps
    assert chain.data()["history"][0]["reason"] == "no-baseline"
    goes_on_at_ts(chain, reopened)


@pytest.mark.parametrize("halt", [
    {"severity": "CRITICAL"},
    {"severity": None, "status": "error", "halt_reason": "no-baseline", "exit_code": 3, "next_workflow": None},
], ids=["critical", "no-baseline"])
@pytest.mark.parametrize("first,then", [("package", "name"), ("name", "package"), ("folder", "package"),
                                        ("package", "active")])
def test_one_stack_by_two_names_is_built_again_once(chain, halt, first, then):
    """A path stands for its skill, so the US and the TS behind the audit are the stack's own, whatever they hold."""
    run = chain.skill()
    given = {"active": (chain.skills / STACK / "active").as_posix()}.get(then) or chain.given(then)
    chain.start(f"AS[{chain.given(first)}] US[{given}] TS[{given}] EX")
    chain.record("AS", **halt)
    review = "review the drift report, then " if halt["severity"] else ""
    assert chain.ended()["route"] == f"{review}run {run}, {INPUTS}, then TS EX"
    goes_on_at_ts(chain, chain.rebuilt())


def test_the_skill_a_bracket_names(tmp_path, monkeypatch):
    skills = tmp_path / "skills"
    monkeypatch.chdir(tmp_path)
    for given in ("x", "skills/x", "skills/x/", "./skills/x/active/x", str(skills / "x"), str(skills / "x" / "1.0.0" / "x")):
        assert mod._skill_in(given, skills) == mod._skill_in(given, "skills") == "x", given
    for other in (None, "", "skills", str(skills), "elsewhere/x", str(tmp_path / "x")):
        assert mod._skill_in(other, skills) == other
    assert mod._skill_in("skills/x", None) == "skills/x"


def test_a_name_is_no_path_of_the_folder_a_call_runs_in(chain, monkeypatch):
    """Below the skills folder each plain name would read as a path in the same skill, and the other one's steps go."""
    chain.skill()
    chain.skill("hono", skill_type="single", by="create-skill")
    monkeypatch.chdir(chain.skills / STACK)
    assert [mod._skill_in(name, chain.skills) for name in (STACK, "hono")] == [STACK, "hono"]
    chain.start(f"AS[{STACK}] US[{STACK}] TS[{STACK}] TS[hono] EX[hono]")
    chain.record("AS")
    chain.ended()
    chain.rebuilt()
    assert [step["target"] for step in chain.data()["steps"][2:]] == [STACK, "hono", "hono"]
    assert chain.record("TS")["next"]["inputs"] == {"target": "hono"}


def test_a_later_bracket_of_another_skill_keeps_it(chain):
    """Only the brackets that hold the stack take its name once it was built again."""
    chain.skill()
    chain.skill("hono", skill_type="single", by="create-skill")
    chain.start(f"AS[{STACK}] US[{STACK}] TS[{STACK}] TS[hono] EX[{chain.given('folder', 'hono')}]")
    chain.record("AS")
    chain.ended()
    chain.rebuilt()
    assert [step["target"] for step in chain.data()["steps"][2:]] == [STACK, "hono", chain.given("folder", "hono")]


def test_an_audit_with_no_baseline_and_nothing_behind_it_is_over(chain):
    chain.skill()
    chain.start(f"AS[{STACK}]")
    chain.record("AS", severity=None, status="error", halt_reason="no-baseline", exit_code=3, next_workflow=None)
    assert chain.ended()["route"] == f"no resume: run SS {STACK}, {INPUTS}"


@pytest.mark.parametrize("reason", ["source-unreadable", "helper-missing"])
def test_any_other_halt_of_an_audit_runs_it_again(chain, reason):
    chain.skill()
    chain.start(f"maintain {STACK}")
    chain.record("AS", severity=None, status="error", halt_reason=reason, exit_code=3, next_workflow=None)
    assert chain.ended()["route"] == "resume at AS: AS US TS EX"


# --------------------------------------------------------------------------
# reopen makes the same check
# --------------------------------------------------------------------------


def test_reopen_stops_before_the_update_of_another_stack(chain):
    chain.skill()
    chain.start(f"AS[hono] US[{STACK}] TS EX")
    chain.record("AS", severity="CRITICAL", skill="hono")
    done = chain.ended()
    assert (done["repair"], done["route"]) == ("review-drift-report", "review the drift report, then US TS EX")
    out = chain.reopened()
    assert (out["next"], out["run"], chain.data()["status"]) == (None, [], "halted")
    done = chain.ended()
    assert (done["pipeline_status"], done["repair"], chain.offered["skill_name"]) == ("partial", "rebuild-stack", STACK)
    reopened = chain.rebuilt()
    assert chain.states()[:2] == [("AS", "completed", "CRITICAL"), ("US", "skipped", "rebuild-stack")]
    goes_on_at_ts(chain, reopened)  # the stack, not the skill the audit named


# How a chain an earlier version left came to a US on the stack: its invocation, and its steps as recorded without a look
# at the folders, which is what that version did.
EARLIER = {
    "parked": (f"maintain {STACK} --split-sessions", [("AS", {})]),
    "cut-off": (f"maintain {STACK}", [("AS", {})]),
    "refused": (f"maintain {STACK}", [("AS", {}), ("US", {})]),
    "critical": (f"maintain {STACK}", [("AS", {"severity": "CRITICAL"})]),
    "failed-test": (f"TS[{STACK}] EX", [("TS", {"verdict": "FAIL"})]),
}


@pytest.mark.parametrize("left", EARLIER)
def test_a_chain_an_earlier_version_left_stops_at_reopen(chain, left):
    chain.skill()
    invocation, steps = EARLIER[left]
    chain.start(invocation)
    for code, fields in steps:
        chain.record(code, folders=(), **fields)
    if left not in ("parked", "cut-off"):
        chain.finish()
    assert "rebuild" not in chain.data()
    out = chain.reopened()
    assert (out["next"], out["run"], chain.data()["status"]) == (None, [], "halted")
    reason = f"user-action-required: run SS {STACK}, {INPUTS}"
    assert ("US", "halted", reason) in chain.states()
    done = chain.ended()
    assert (done["halt_reason"], done["repair"], done["resume_at"]["code"]) == (reason, "rebuild-stack", "TS")
    goes_on_at_ts(chain, chain.rebuilt())


@pytest.mark.parametrize("left", EARLIER)
def test_reopen_with_no_folders_goes_on_as_before(chain, left):
    chain.skill()
    invocation, steps = EARLIER[left]
    chain.start(invocation)
    for code, fields in steps:
        chain.record(code, folders=(), **fields)
    out = chain.reopened(folders=())
    assert (out["next"]["code"], out["run"][0]["code"], chain.data()["status"]) == ("US", "US", "running")


# --------------------------------------------------------------------------
# Whether the stack was built again
# --------------------------------------------------------------------------


def stopped(chain: Chain, how: str) -> None:
    """A chain on the stack that ended with the offer `rebuild-stack`."""
    chain.start(f"TS[{STACK}] EX" if how == "failed-test" else f"maintain {STACK}")
    if how == "failed-test":
        chain.record("TS", verdict="FAIL")
    else:
        chain.record("AS", severity="CRITICAL" if how == "critical" else "MINOR")
    assert chain.ended()["repair"] == "rebuild-stack"


def flat(chain: Chain) -> None:
    """The stack in the flat layout of SKF's first releases."""
    group, forge = chain.skills / STACK, chain.forge / STACK
    active = group / "active"
    active.unlink() if active.is_symlink() else active.rmdir()  # a junction on Windows
    for folder, source in ((group, group / "1.0.0" / STACK), (forge, forge / "1.0.0")):
        for file in source.iterdir():
            shutil.move(file, folder / file.name)
        shutil.rmtree(folder / "1.0.0")


STOPS = pytest.mark.parametrize("how", ["before-us", "critical", "failed-test"])
AS_IT_IS = ("with the stack as it is, or with a new build that kept its old `generation_date`, start a new chain, such as "
            f"`TS[{STACK}] EX`.")


@KINDS
@STOPS
def test_a_resume_refuses_the_stack_the_chain_stopped_on(chain, how, composed):
    """An outdated stack passes the test it passed before, so the chain would export it."""
    run = chain.skill(composed=composed)
    stopped(chain, how)
    before, offer = chain.journal.read_bytes(), chain.offered
    out = chain.reopened(rc=1)
    asked = f"{'review the drift report, then ' if how == 'critical' else ''}run {run}, {INPUTS}"
    assert (out["status"], out["error"], out["message"]) == (
        "error", "not-built-again", f"{STACK} was not built again since this chain stopped: {asked}, then resume. To go "
                                    f"on {AS_IT_IS}")
    assert (chain.journal.read_bytes(), chain.resume()) == (before, offer)
    assert offer["user_action"] == asked  # so a headless resume ends with user-action-required
    goes_on_at_ts(chain, chain.rebuilt())


def test_the_refusal_after_an_audit_with_no_baseline_names_the_other_way_on(chain):
    """A map that is back is a baseline again, so the stack needs no new build."""
    chain.skill()
    chain.start(f"maintain {STACK}")
    chain.record("AS", severity=None, status="error", halt_reason="no-baseline", exit_code=3, next_workflow=None)
    chain.ended()
    out = chain.reopened(rc=1)
    assert (out["error"], out["message"]) == ("not-built-again", (
        f"{STACK} was not built again since this chain stopped: run SS {STACK}, {INPUTS}, then resume. If its provenance "
        f"map is back, start `maintain {STACK}` again. To go on {AS_IT_IS}"))


@STOPS
@pytest.mark.parametrize("version", ["1.0.0", "1.1.0"])
def test_an_offer_asks_for_nothing_once_the_stack_was_built_again(chain, how, version):
    """A headless resume takes an offer whose `user_action` is null, and an interactive one confirms nothing."""
    chain.skill()
    stopped(chain, how)
    before = chain.journal.read_bytes()
    chain.built(version=version)
    for offer in (chain.resume(), chain.resume("--run-id", chain.data()["run_id"])):
        assert {key: offer[key] for key in ("offer", "repair", "user_action", "route")} == {
            "offer": "repair", "repair": "rebuild-stack", "user_action": None, "route": "resume at TS: TS EX"}
    assert chain.journal.read_bytes() == before
    goes_on_at_ts(chain, chain.reopened())


def active_metadata(chain: Chain) -> Path:
    return chain.skills / STACK / "active" / STACK / "metadata.json"


def written(chain: Chain, path: Path, since: int) -> None:
    """Date the file by the chain's clock: `since` seconds after the chain stopped."""
    at = mod.parse_time(chain.data()["rebuild"]["stopped"]).timestamp() + since
    os.utime(path, (at, at))


def write_metadata(chain: Chain, text=None, **fields) -> None:
    """Change the active version's metadata.json: `fields` over what it holds (None takes one out), or a whole text."""
    path = active_metadata(chain)
    held = {**json.loads(path.read_text(encoding="utf-8")), **fields} if text is None else None
    path.write_text(json.dumps({k: v for k, v in held.items() if v is not None}) if text is None else text, encoding="utf-8")


BEFORE, AT, AFTER = -1, 0, 1


@pytest.mark.parametrize("seen,now,since,again", [
    pytest.param({}, {"description": "edited"}, AFTER, False, id="an-edit"),
    pytest.param({}, {"generation_date": "2026-03-01T10:00:00+01:00"}, AFTER, False, id="the-same-time-in-another-zone"),
    pytest.param({}, {"generation_date": "2026-03-01T09:00:01Z"}, BEFORE, True, id="a-later-date"),
    pytest.param({}, {"generation_date": "2026-03-01T08:00:00Z"}, AFTER, True, id="an-hour-that-lies-too-early"),
    pytest.param({}, {"generation_date": "2026-02-28"}, AFTER, True, id="a-day-that-lies-too-early"),
    pytest.param({}, {"generation_date": "2026-03-01T08:59:59Z"}, BEFORE, False, id="an-older-build"),
    pytest.param({}, {"generation_date": "2026-03-01T08:59:59Z"}, AT, False, id="an-older-build-as-it-stopped"),
    pytest.param({}, {"generation_date": "2026-03-01T10:30:00+02:00"}, BEFORE, False, id="older-in-another-zone"),
    pytest.param({}, {"generation_date": "2026-02-28"}, BEFORE, False, id="the-day-before"),
    pytest.param({}, {"generation_date": "2026-03-01"}, BEFORE, True, id="that-day-with-no-time"),
    pytest.param({}, {"generation_date": "2026-03-01T00:00:00Z"}, BEFORE, True, id="that-day-at-midnight"),
    pytest.param({}, {"generation_date": "9999-12-31"}, BEFORE, True, id="the-last-day-there-is"),
    pytest.param({}, {"generation_date": "9999-12-31T23:59:59-05:00"}, BEFORE, True, id="after-the-last-day-in-utc"),
    pytest.param({}, {"generation_date": "0001-01-01T00:00:00+05:00"}, BEFORE, True, id="before-the-first-day-in-utc"),
    pytest.param({"generation_date": "0001-01-01T00:00:00+05:00"}, {"version": "1.0.1"}, BEFORE, True,
                 id="stopped-on-a-day-before-the-first"),
    pytest.param({}, {"generation_date": 20260302}, BEFORE, True, id="a-date-that-is-no-text"),
    pytest.param({"generation_date": "2026-03-01"}, {"version": "1.0.1"}, BEFORE, True, id="no-time-in-either"),
    pytest.param({}, {"generation_date": None}, BEFORE, True, id="no-date-now"),
    pytest.param({}, {"generation_date": "today"}, BEFORE, True, id="no-date-that-reads"),
    pytest.param({"generation_date": None}, {"generation_date": "2026-03-01T09:00:00Z"}, BEFORE, True, id="no-date-then"),
    pytest.param({"generation_date": None}, {"description": "edited"}, BEFORE, True, id="no-date-in-either"),
    pytest.param({}, {"text": "{"}, AFTER, False, id="cut-off"),
    pytest.param({}, {"text": "[]"}, AFTER, False, id="no-object"),
    pytest.param({}, {"text": "[" * 200_000}, AFTER, False, id="nested-too-deep"),
    pytest.param({"generation_date": None}, {"text": ""}, AFTER, False, id="empty-and-no-date-then"),
])
@STOPS
def test_only_another_build_lets_the_chain_go_on(chain, how, seen, now, since, again):
    """Any other metadata.json was one, so a headless resume went on with the stack the chain had stopped for. An agent
    writes the date, so one that lies too early counts in a file written after the stop."""
    chain.skill()
    write_metadata(chain, **seen)
    stopped(chain, how)
    write_metadata(chain, **now)
    written(chain, active_metadata(chain), since)
    assert (chain.resume()["user_action"] is None) is again
    if again:
        goes_on_at_ts(chain, chain.reopened())
    else:
        before = chain.journal.read_bytes()
        assert chain.reopened(rc=1)["error"] == "not-built-again" and chain.journal.read_bytes() == before


@pytest.mark.parametrize("how,again", [("linked", False), ("copied with its time", False), ("copied", True)])
def test_an_older_version_made_active_again_is_no_new_build(chain, how, again):
    """Only a plain copy of it over the active one reads like a build whose date lies too early."""
    chain.skill()
    chain.built(version="1.1.0")
    stopped(chain, "before-us")
    older = chain.skills / STACK / "1.0.0" / STACK / "metadata.json"
    written(chain, older, BEFORE)
    if how == "linked":
        active = chain.skills / STACK / "active"
        active.unlink() if active.is_symlink() else active.rmdir()  # a junction on Windows
        journal._link_active(active, "1.0.0")
    else:
        shutil.copy2(older, active_metadata(chain))
        if how == "copied":
            written(chain, active_metadata(chain), AFTER)
    assert (chain.resume()["user_action"] is None) is again
    if again:
        goes_on_at_ts(chain, chain.reopened())
    else:
        assert chain.reopened(rc=1)["error"] == "not-built-again"


def test_a_stop_an_earlier_version_recorded_holds_no_date(chain):
    """Its journal has the hash alone, so any other file that reads is a build, as it was there."""
    chain.skill()
    stopped(chain, "before-us")
    data = chain.data()
    del data["rebuild"]["date"]
    chain.journal.write_text(json.dumps(data), encoding="utf-8")
    assert chain.reopened(rc=1)["error"] == "not-built-again"
    write_metadata(chain, description="built")
    goes_on_at_ts(chain, chain.reopened())


@pytest.mark.parametrize("plan,passed", [
    ("US[{}] US TS EX", 2), ("US[{}] US US[{}] TS EX", 3), ("US[{}] US[{}] US US[{}] TS EX", 4),
    ("AS[{}] US US[{}] TS EX", 3)])
def test_one_build_answers_every_update_in_a_row(chain, plan, passed):
    """The third one stopped the chain again, for the build that was just made."""
    run = chain.skill()
    chain.start(plan.replace("{}", STACK))
    chain.record("AS") if plan.startswith("AS") else chain.record("US")
    assert chain.ended()["route"] == f"run {run}, {INPUTS}, then TS EX"
    reopened = chain.rebuilt()
    assert [step["status"] for step in chain.data()["steps"]] == (
        ["completed"] * plan.startswith("AS") + ["skipped"] * (passed - plan.startswith("AS")) + ["pending"] * 2)
    goes_on_at_ts(chain, reopened)


def test_one_build_answers_no_update_of_another_skill(chain):
    chain.skill()
    chain.skill("hono", skill_type="single", by="create-skill")
    chain.start(f"US[{STACK}] US[hono] US[{STACK}] TS EX")
    chain.record("US")
    assert chain.ended()["resume_at"] == {"index": 1, "code": "US"}
    assert chain.rebuilt()["next"]["inputs"] == {"target": "hono"}


def test_a_flat_stack_goes_on_once_it_was_built_in_a_version_folder(chain):
    chain.skill()
    flat(chain)
    stopped(chain, "before-us")
    assert chain.reopened(rc=1)["error"] == "not-built-again"
    chain.skill()
    chain.built()
    assert chain.resume()["user_action"] is None
    goes_on_at_ts(chain, chain.reopened())


@pytest.mark.parametrize("gone", ["package", "metadata", "folders-not-passed"])
def test_a_stack_that_cannot_be_read_goes_on_to_the_test(chain, gone):
    """Test Skill then says what is wrong. The offer still asks for the rebuild, since nothing shows it was done."""
    chain.skill()
    stopped(chain, "before-us")
    if gone == "package":
        shutil.rmtree(chain.skills / STACK / "1.0.0")
    elif gone == "metadata":
        (chain.skills / STACK / "1.0.0" / STACK / "metadata.json").unlink()
    assert chain.resume()["user_action"] == f"run SS {STACK}, {INPUTS}"
    reopened = chain.reopened(folders=() if gone == "folders-not-passed" else None)
    assert (reopened["repair"], reopened["next"]["code"]) == ("rebuild-stack", "TS")


def test_a_chain_an_earlier_version_left_asks_for_a_build_after_its_stop(chain):
    """Its journal holds no build to compare with until `reopen` stops it."""
    chain.skill()
    chain.start(f"maintain {STACK} --split-sessions")
    chain.record("AS", folders=())
    chain.built()
    assert (chain.reopened()["next"], chain.reopened(rc=1)["error"]) == (None, "not-built-again")
    chain.built(version="1.1.0", date="2026-03-03T09:00:00Z")
    goes_on_at_ts(chain, chain.reopened())


# --------------------------------------------------------------------------
# Every other skill, and a stack nobody can read
# --------------------------------------------------------------------------


def as_before(chain: Chain, folders: tuple | None = None, **named) -> None:
    """The chain goes on to US, and a failed test offers US."""
    chain.start(f"maintain {STACK}")
    assert chain.record("AS", folders, **named)["next"]["code"] == "US"
    chain.start(f"TS[{STACK}] EX")
    chain.record("TS", folders, verdict="FAIL", **named)
    assert (chain.ended()["route"], "rebuild" in chain.data()) == (FAIL_OFFER, False)
    chain.start(f"maintain {STACK}")
    chain.record("AS", folders, severity=None, status="error", halt_reason="no-baseline", exit_code=3,
                 next_workflow=None, **named)
    assert chain.ended()["route"] == "resume at AS: AS US TS EX"


@pytest.mark.parametrize("made", [{"skill_type": "single", "by": "create-skill"}, {"skill_type": None}, {"by": "someone"},
                                  None], ids=["single", "no-type", "not-made-by-skf", "no-skill"])
def test_every_other_skill_goes_on_to_update_skill(chain, made):
    if made is not None:
        chain.skill(composed=True, **made)
    as_before(chain)


@pytest.mark.parametrize("passed", [slice(0, 0), slice(0, 2), slice(2, 4)], ids=["none", "forge-data", "skills"])
def test_without_both_folders_the_chain_goes_on(chain, passed):
    chain.skill()
    as_before(chain, chain.folders[passed])


@pytest.mark.parametrize("named", [None, "a/b"])
def test_a_path_whose_skill_the_envelope_does_not_name_goes_on(chain, named):
    chain.skill()
    chain.start(f"maintain {chain.given('folder')}")
    assert chain.record("AS", skill=named)["next"]["code"] == "US"


@pytest.mark.parametrize("text", [None, "import = 1\n", "raise ImportError('no')\n"], ids=["gone", "syntax", "import"])
def test_a_check_that_cannot_load_loses_no_step(chain, tmp_path, monkeypatch, text):
    """The skill then counts as no stack: Update Skill starts and refuses it, as before."""
    chain.skill()
    broken = tmp_path / "pipeline-gate.py"
    if text is not None:
        broken.write_text(text, encoding="utf-8")
    chain.start(f"SF US[{STACK}] TS EX")
    monkeypatch.setattr(mod, "GATE", broken)
    out = chain.record("SF", skf_setup={"status": "success"})
    assert (out["recorded"]["status"], out["next"]["code"]) == ("completed", "US")
    assert chain.record("US")["recorded"]["reason"] == BLOCKED
    assert chain.ended()["route"] == "resume at US: US TS EX"
    assert chain.reopened()["next"]["code"] == "US"


@pytest.mark.parametrize("code,name,text", [
    ("SF", "pipeline-gate.py", ""), ("SF", "forge-status.py", ""), ("SF", "forge-status.py", "nothing_here\n"),
    ("TS", "forge-status.py", ""), ("TS", "forge-status.py", "nothing_here\n")])
@pytest.mark.parametrize("skill_type", ["stack", "single"])
def test_a_script_that_loads_but_is_not_whole_loses_no_step(chain, tmp_path, monkeypatch, skill_type, code, name, text):
    """An update of Skill Forge that was cut off can leave such a file. (TS runs the gate itself, so a gate like that
    records nothing, as before.)"""
    chain.skill(skill_type=skill_type)
    scripts = tmp_path / "scripts"
    shutil.copytree(mod.GATE.parent, scripts, ignore=shutil.ignore_patterns("__pycache__"))
    (scripts / name).write_text(text, encoding="utf-8")
    chain.start(f"SF US[{STACK}] TS EX" if code == "SF" else f"TS[{STACK}] EX")
    monkeypatch.setattr(mod, "GATE", scripts / "pipeline-gate.py")
    if code == "SF":
        out = chain.record("SF", skf_setup={"status": "success"})
        assert (out["recorded"]["status"], out["next"]["code"]) == ("completed", "US")
    else:
        out = chain.record("TS", verdict="FAIL")
        assert (out["recorded"]["status"], out["recorded"]["reason"], out["next"]) == ("halted", "FAIL", None)


def test_a_look_up_that_fails_loses_no_step(chain, monkeypatch):
    chain.skill()
    chain.start(f"SF US[{STACK}] TS EX")

    def fails(*args):
        raise PermissionError("no access")

    gate = mod._load_gate()
    monkeypatch.setattr(gate, "_load_forge_status", lambda: SimpleNamespace(stack_rebuild=fails))
    monkeypatch.setattr(mod, "_load_gate", lambda: gate)
    out = chain.record("SF", skf_setup={"status": "success"})
    assert (out["recorded"]["status"], out["next"]["code"]) == ("completed", "US")


# --------------------------------------------------------------------------
# The cost, and what WS shows
# --------------------------------------------------------------------------


@pytest.fixture
def scans(monkeypatch):
    """The skill of each inventory scan a call starts."""
    seen, run = [], subprocess.run

    def counted(command, *args, **kwargs):
        if any(str(part).endswith("skf-skill-inventory.py") for part in command):
            seen.append(command[command.index("--skill") + 1])
        return run(command, *args, **kwargs)

    monkeypatch.setattr(subprocess, "run", counted)
    return seen


@pytest.mark.parametrize("skill_type", ["stack", "single"])
@pytest.mark.parametrize("invocation,code,fields,count", [
    ("maintain {}", "AS", {"severity": "MINOR"}, 1),
    ("maintain {}", "AS", {"severity": "CRITICAL"}, 1),
    ("maintain {}", "AS", {"severity": None, "status": "error", "halt_reason": "no-baseline", "exit_code": 3,
                           "next_workflow": None}, 1),
    ("maintain {}", "AS", {"severity": None, "status": "error", "halt_reason": "helper-missing", "exit_code": 3,
                           "next_workflow": None}, 0),
    ("AS[{}] TS EX", "AS", {"severity": "MINOR"}, 0),
    ("TS[{}] EX", "TS", {"verdict": "PASS"}, 0),
    ("TS[{}] EX", "TS", {"verdict": "FAIL"}, 1),
    ("TS[{}] EX", "TS", {"verdict": "INCONCLUSIVE"}, 0),
    ("US[{}] TS EX", "US", {"status": "success"}, 0),
    ("US[{}] TS EX", "US", {}, 1),
])
def test_a_call_scans_the_inventory_once_at_most(chain, scans, invocation, code, fields, count, skill_type):
    chain.skill(skill_type=skill_type)
    chain.start(invocation.replace("{}", STACK))
    chain.record(code, **fields)
    assert scans == [STACK] * count


def test_the_rebuild_in_a_chain_on_several_skills_names_the_stack(chain):
    """WS showed `run SS` for the stack in the row of `aa`, the skill of the test behind the update."""
    chain.skill()
    chain.start(f"AN[/repo] CS US[{STACK}] TS[aa] EX")
    chain.record("AN", brief_paths=["aa/skill-brief.yaml", "bb/skill-brief.yaml"])
    chain.envelope("CS", "\n".join(envelope("CS", summary={"skill_name": name}) for name in ("aa", "bb")), *chain.folders)
    chain.ended()
    assert (chain.offered["repair"], chain.offered["skill_name"]) == (mod.REBUILD, STACK)
    assert chain.offered["route"] == f"run SS {STACK}, {INPUTS}, then TS[aa] EX"


def test_the_workflow_status_shows_the_rebuild(chain):
    """WS takes a stopped chain's offer for the skill it names, also when the chain was given a path."""
    chain.skill(composed=True)
    chain.start(f"maintain {chain.given('package')}")
    chain.record("AS")
    chain.finish()
    status = load("skf_forge_status_stack_tests", mod.GATE.with_name("forge-status.py"))
    shown = status.forge_status(chain.skills, chain.forge, status.SHARED_INVENTORY, chain.run_root, chain.sidecar)
    route = f"run SS {STACK} mode=compose, {INPUTS}, then TS EX"
    assert [(skill["name"], skill["next"]) for skill in shown["skills"]] == [(STACK, route)]
    assert shown["recommended"] == [route]
    chain.built()
    shown = status.forge_status(chain.skills, chain.forge, status.SHARED_INVENTORY, chain.run_root, chain.sidecar)
    assert shown["recommended"] == ["resume at TS: TS EX"]
