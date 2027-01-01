#!/usr/bin/env python3
"""Tests for a chain that made several skills, from the several briefs AN wrote: pipeline-journal.py goes on with each.

  - a TS that comes next and whose bracket names no skill becomes one TS step for each skill, in their order, with the
    plan's threshold, and EX gets every name
  - a failed test stops the chain, also when a later skill would pass; its repair works on the skill that failed, and the
    tests left and the export follow, whatever halted and however the chain was picked up again
  - a journal of an earlier version, where one TS stood for all, tests each skill anew: nothing says which one failed;
    a name that version wrote into a TS or EX when it resumed goes out again, and each skill its TS left out is tested,
    unless the export behind that TS has run
  - an offer names the skill of the step it picks up at, when that step takes one
  - an offer goes only when each skill was tested, or exported, by hand
  - a TS whose bracket names a skill, a chain on one skill, and a skill a later step made are as before
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


journal = load("skf_pipeline_journal_several_tests", HERE / "test_pipeline_journal.py")
mod, envelope = journal.mod, journal.envelope
clock, cli = journal.clock, journal.cli  # its fixtures

SKILLS = ["aa", "bb", "cc"]


class Chain(journal.Chain):
    def made(self, skills=("aa", "bb", "cc"), plan="AN[/repo] CS TS EX") -> dict:
        """The chain after its CS; a split one is picked up after each step."""
        self.start(plan)
        self.picked_up(self.ends("AN", brief_paths=[f"{name}/skill-brief.yaml" for name in skills]))
        return self.envelope("CS", "\n".join(envelope("CS", summary={"skill_name": name}) for name in skills))

    def picked_up(self, out: dict) -> dict:
        return self.reopen() if out["handoff"] else out

    def ends(self, code: str, **fields) -> dict:
        return self.envelope(code, envelope(code, **fields))

    def tested(self, skill: str, verdict: str = "PASS") -> dict:
        route = {"PASS": "export-skill", "FAIL": "update-skill"}.get(verdict)
        return self.ends("TS", skill_name=skill, verdict=verdict, next_workflow=route)

    def plan(self) -> list:
        return [(step["code"], step["target"]) for step in self.data()["steps"]]

    def older(self, **step) -> None:
        """The journal as an earlier version left it: one TS for every skill, with a name once it was resumed there."""
        data = self.data()
        at = next(i for i, each in enumerate(data["steps"]) if each["code"] == "TS")
        end = next(i for i, each in enumerate(data["steps"]) if each["code"] == "EX")
        data["steps"][at:end] = [{**data["steps"][at], "target": None, **step}]
        data["status"] = "halted" if step.get("status") == "halted" else data["status"]
        self.journal.write_text(json.dumps(data), encoding="utf-8")

    def holds(self, code: str, **step) -> None:
        """The chain's last step of `code` holds the fields `step`."""
        data = self.data()
        next(each for each in reversed(data["steps"]) if each["code"] == code).update(step)
        data["status"] = "halted" if step.get("status") == "halted" else data["status"]
        self.journal.write_text(json.dumps(data), encoding="utf-8")

    def reopen(self, code: int = 0) -> dict:
        self.reopened = super().reopen(code)
        return self.reopened

    def goes_on(self, out: dict, left: list, skills=("aa", "bb", "cc")) -> None:
        """Each test left passes, the export gets every skill, and the chain ends in success."""
        for name in left:
            assert (out["next"]["code"], out["next"]["inputs"]["target"]) == ("TS", name)
            out = self.tested(name)
        assert (out["next"]["code"], out["next"]["inputs"]) == ("EX", {"skill_name": list(skills)})
        self.step("EX")
        assert self.finish()["pipeline_status"] == "success"


@pytest.fixture
def chain(tmp_path, cli, clock):
    return Chain(tmp_path, cli, clock)


def test_each_skill_has_a_test_of_its_own(chain):
    out = chain.made()
    assert chain.plan()[2:] == [("TS", "aa"), ("TS", "bb"), ("TS", "cc"), ("EX", None)]
    assert all(list(step) == journal.STEP_KEYS for step in chain.data()["steps"])
    chain.goes_on(out, SKILLS)


def test_each_test_keeps_the_plans_threshold(chain):
    out = chain.made(plan="AN[/repo] CS TS[min:90] EX")
    assert out["next"]["inputs"] == {"target": "aa", "threshold": 90}
    assert [step["min"] for step in chain.data()["steps"]] == [None, None, 90, 90, 90, None]


@pytest.mark.parametrize("at", [0, 1, 2])
def test_a_repair_works_on_the_skill_that_failed_and_the_chain_on_all(chain, at):
    out = chain.made()
    for name in SKILLS[:at]:
        out = chain.tested(name)
    failed, left = SKILLS[at], SKILLS[at:]
    assert chain.tested(failed, "FAIL")["next"] is None
    done = chain.finish()
    assert (done["pipeline_status"], done["halt_reason"], done["repair"], done["route"]) == (
        "partial", "FAIL", "update-from-test-report",
        f"US {failed} --from-test-report, then {' '.join(f'TS[{name}]' for name in left)} EX")
    assert chain.resume()["route"] == done["route"]
    out = chain.reopen()
    assert (out["next"]["code"], out["next"]["inputs"]) == ("US", {"target": failed, "flags": ["--from-test-report"]})
    chain.goes_on(chain.ends("US", skf_update={"status": "success", "skill_name": failed}), left)


@pytest.mark.parametrize("split", ["", " --split-sessions"], ids=["one-session", "split"])
@pytest.mark.parametrize("how", ["halted", "cut-off"])
@pytest.mark.parametrize("left", [["aa", "bb", "cc"], ["bb", "cc"], []], ids=["first-test", "second-test", "export"])
def test_a_resume_goes_on_with_every_skill_left(chain, left, how, split):
    chain.picked_up(chain.made(plan="AN[/repo] CS TS EX" + split))
    for name in SKILLS[:len(SKILLS) - len(left)]:
        chain.picked_up(chain.tested(name))
    if how == "halted":
        chain.envelope("TS" if left else "EX", "")
        assert chain.finish()["kind"] == "error"
    out = chain.reopen()
    for name in left:
        assert (out["next"]["code"], out["next"]["inputs"]["target"]) == ("TS", name)
        out = chain.picked_up(chain.tested(name))
    assert (out["next"]["code"], out["next"]["inputs"]) == ("EX", {"skill_name": SKILLS})


@pytest.mark.parametrize("step", [
    {"status": "halted", "reason": "FAIL"}, {"status": "halted", "reason": "INCONCLUSIVE"},
    {"status": "halted", "reason": "no-result"}, {"status": "pending"}], ids=["failed", "inconclusive", "error", "cut-off"])
def test_an_earlier_versions_journal_tests_each_skill(chain, step):
    chain.made()
    chain.older(**step)
    offer = chain.resume()
    assert offer["repair"] == ("add-evidence" if step.get("reason") == "INCONCLUSIVE" else None)  # it never picks one
    assert offer["route"].endswith("TS EX") and "US" not in offer["route"]
    chain.goes_on(chain.reopen(), SKILLS)


def test_an_earlier_versions_journal_at_the_export_exports_each(chain):
    chain.made()
    chain.older(status="completed")
    chain.goes_on(chain.reopen(), [])


TEST, EXPORT = {"target": "aa", "status": "completed"}, {"status": "halted", "reason": "no-result"}


@pytest.mark.parametrize("plan", ["AN[/repo] CS TS EX", "AN[/repo] CS TS[min:90] EX"], ids=["plain", "threshold"])
@pytest.mark.parametrize("test,export,left", [
    pytest.param({**TEST, **EXPORT}, {}, SKILLS, id="test-halted"),
    pytest.param({**TEST, "status": "pending"}, {}, SKILLS, id="test-cut-off"),
    pytest.param(TEST, EXPORT, ["bb", "cc"], id="export-halted"),
    pytest.param(TEST, {**EXPORT, "target": "aa"}, ["bb", "cc"], id="export-halted-twice"),
    pytest.param(TEST, {"target": "aa"}, ["bb", "cc"], id="export-cut-off"),
    pytest.param({"status": "completed"}, {**EXPORT, "target": "aa"}, [], id="export-alone"),
])
def test_a_name_an_earlier_version_wrote_goes_out_again(chain, plan, test, export, left):
    """Its resume wrote the first skill's name into the step it picked up at, so the others got no test or no export."""
    chain.made(plan=plan)
    chain.older(**test)
    chain.holds("EX", **export)
    out = chain.reopen()
    assert [(step["target"], step["min"]) for step in out["run"]] == [
        *((name, 90 if "min" in plan else None) for name in left), (None, None)]
    chain.goes_on(out, left)


@pytest.mark.parametrize("behind,left", [
    ("EX VS[docs/arch.md]", []), ("EX QS[hono] TS EX", []), ("VS[docs/arch.md]", ["bb", "cc"]),
    ("VS[docs/arch.md] EX", ["bb", "cc"])],
    ids=["exported", "exported-and-another-export", "no-export", "export-to-come"])
def test_the_tests_an_earlier_version_left_out_come_before_the_export(chain, behind, left):
    """Behind an EX that ran they stopped a chain that ended well, and nothing exported what they repaired."""
    chain.made(plan="AN[/repo] CS TS " + behind)
    data = chain.data()
    at = next(i for i, step in enumerate(data["steps"]) if step["code"] == "TS")
    data["steps"][at:at + len(SKILLS)] = [{**data["steps"][at], "target": "aa", "status": "completed"}]
    if behind.startswith("EX"):
        data["steps"][at + 1]["status"] = "completed"
    chain.journal.write_text(json.dumps(data), encoding="utf-8")
    stopped = next(code for code in ("VS", "QS") if code in behind)
    out = chain.reopen()
    assert [(step["code"], step["target"]) for step in out["run"]][:len(left) + 1] == [
        *(("TS", name) for name in left), (stopped, "hono" if stopped == "QS" else "docs/arch.md")]


@pytest.mark.parametrize("repair", ["offered", "halted"])
def test_a_repair_after_an_earlier_versions_resume_goes_on_with_every_skill(chain, repair):
    chain.made()
    chain.older(target="aa", status="halted", reason="FAIL")
    assert chain.resume()["route"] == "US aa --from-test-report, then TS[aa] EX"
    if repair == "halted":  # that version made the repair's step, and its Update Skill halted
        data = chain.data()
        at = next(i for i, step in enumerate(data["steps"]) if step["code"] == "TS")
        data["steps"][at].update(status="pending", reason=None)
        data["steps"].insert(at, {**mod._step_entry("US", target="aa", flags=["--from-test-report"]),
                                  "status": "halted", "reason": "no-result"})
        chain.journal.write_text(json.dumps(data), encoding="utf-8")
    out = chain.reopen()
    assert (out["next"]["code"], out["next"]["inputs"]) == ("US", {"target": "aa", "flags": ["--from-test-report"]})
    chain.goes_on(chain.ends("US", skf_update={"status": "success", "skill_name": "aa"}), SKILLS)


@pytest.mark.parametrize("plan,skills,steps", [
    ("AN[/repo] CS TS[aa] EX", SKILLS, [("TS", "aa"), ("EX", None)]),
    ("AN[/repo] CS TS[bb] EX[cc]", SKILLS, [("TS", "bb"), ("EX", "cc")]),
    ("AN[/repo] CS TS EX", ["aa"], [("TS", "aa"), ("EX", None)])], ids=["first", "others", "one-skill"])
@pytest.mark.parametrize("halted", ["TS", "EX"])
def test_a_name_the_user_typed_stays(chain, plan, skills, steps, halted):
    """A chain on one skill keeps the name its resume writes, too."""
    chain.made(skills, plan)
    chain.envelope("TS", "")
    chain.reopen()
    if halted == "EX":
        chain.tested(steps[0][1])
        chain.envelope("EX", "")
        chain.reopen()
        steps = [steps[0], ("EX", steps[1][1] or ("aa" if len(skills) == 1 else None))]
    assert chain.plan()[2:] == steps


def test_an_update_an_earlier_version_resumed_stays_on_its_skill(chain):
    """A US between CS and TS hands one skill on, as before, and a name in an export that ran is history."""
    chain.made(plan="AN[/repo] CS US TS EX")
    chain.holds("US", target="aa", **EXPORT)
    assert chain.reopen()["next"]["inputs"] == {"target": "aa"}
    chain.made(plan="AN[/repo] CS TS EX QS[hono]")
    chain.older(status="completed")
    chain.holds("EX", target="aa", status="completed")
    chain.envelope("QS", "")
    assert [(step["code"], step["target"]) for step in chain.reopen()["run"]] == [("QS", "hono")]


def test_an_offer_of_a_chain_on_one_skill_names_that_skill(chain):
    """Also where the step it picks up at names another one."""
    chain.start("US[aa] TS[bb] EX")
    chain.ends("US", skf_update={"status": "success", "skill_name": "aa"})
    chain.tested("bb", "FAIL")
    assert (chain.resume()["skill_name"], chain.resume()["route"]) == ("aa", "US bb --from-test-report, then TS EX")


@pytest.mark.parametrize("verdict", ["FAIL", "INCONCLUSIVE", "no-result", "cut-off"])
def test_an_offer_names_the_skill_it_picks_up_at(chain, verdict):
    """WS shows the route in the row of that skill: the repair of `bb` stood in the row of `aa`."""
    chain.made()
    assert chain.resume()["skill_name"] == "aa"
    chain.tested("aa")
    if verdict != "cut-off":
        chain.envelope("TS", "") if verdict == "no-result" else chain.tested("bb", verdict)
        chain.finish()
    offer = chain.resume()
    assert offer["skill_name"] == "bb" and "TS[bb] TS[cc] EX" in offer["route"]
    chain.goes_on(chain.ends("US", skf_update={"status": "success", "skill_name": "bb"})
                  if chain.reopen()["next"]["code"] == "US" else chain.reopened, ["bb", "cc"])


@pytest.mark.parametrize("code,bracket,name", [
    ("VS", "docs/arch.md", "aa"), ("QS", "https://github.com/o/bb", "aa"), ("AN", "/other/bb", "aa"),
    ("TS", "skills/bb/1.0.0", "bb"), ("TS", "aa/skills/bb/1.0.0/bb", "bb"), ("AS", "skills/cc", "cc"),
    ("TS", "skills/other/1.0.0", "skills/other/1.0.0"), ("EX", "other", "other")],
    ids=["document", "address", "repository", "version", "two-names", "folder", "no-skill-of-it", "other-skill"])
def test_an_offer_reads_a_bracket_only_where_it_names_a_skill(chain, code, bracket, name):
    """The offer of a chain that stopped at VS named the document as its skill, so no row of WS showed it."""
    chain.made(plan=f"AN[/repo] CS {code}[{bracket}] EX")
    chain.envelope(code, "")
    assert chain.finish()["kind"] == "error"
    offer = chain.resume()
    assert (offer["skill_name"], offer["route"]) == (name, f"resume at {code}: {code}[{bracket}] EX")


def test_each_parked_chain_names_the_skill_it_picks_up_at(chain):
    for _ in range(2):
        chain.picked_up(chain.made(plan="AN[/repo] CS TS EX --split-sessions"))
        chain.picked_up(chain.tested("aa"))
        chain.tested("bb")
    offer = chain.resume()
    assert [row["skill_name"] for row in offer["chains"]] == ["cc", "cc"]
    assert offer["user_action"].count("(cc, parked: resume at TS: TS[cc] EX)") == 2


def test_a_parked_chain_with_no_skill_yet_shows_its_invocation(chain):
    plan = "AN[/repo] CS TS EX --split-sessions"
    for _ in range(2):
        chain.start(plan)
        chain.ends("AN", brief_paths=["aa/skill-brief.yaml", "bb/skill-brief.yaml"])
    offer = chain.resume()
    assert [row["skill_name"] for row in offer["chains"]] == [None, None]
    assert offer["user_action"].count(f"({plan}, parked: resume at CS: CS TS EX)") == 2


@pytest.mark.parametrize("plan,skills,names", [
    ("AN[/repo] CS TS EX", ["aa"], "aa"), ("AN[/repo] CS TS EX", ["aa", "aa"], "aa")], ids=["one-brief", "one-name"])
def test_a_chain_on_one_skill_keeps_one_test(chain, plan, skills, names):
    out = chain.made(skills, plan)
    assert (chain.plan()[2:], out["next"]["inputs"]) == ([("TS", None), ("EX", None)], {"skill_name": names})
    chain.tested("aa", "FAIL")
    assert chain.finish()["route"] == "US aa --from-test-report, then TS EX"
    chain.reopen()
    out = chain.ends("US", skf_update={"status": "success", "skill_name": "aa"})
    assert (out["next"]["inputs"], chain.tested("aa")["next"]["inputs"]) == ({"skill_name": "aa"},) * 2


@pytest.mark.parametrize("names", [["aa"], ["aa", " aa "], ["aa", ""], ["aa", 3], [], "aa", None])
def test_one_name_in_a_list_is_one_skill(names):
    assert mod._several({"data": {"skill_name": names}}) == []
    assert mod._several({"data": {"skill_name": ["bb", "aa", "bb"]}}) == ["bb", "aa"]


def test_a_bracket_names_the_one_skill_its_test_takes(chain):
    out = chain.made(plan="AN[/repo] CS TS[bb] EX")
    assert (chain.plan()[2:], out["next"]["inputs"]) == ([("TS", "bb"), ("EX", None)], {"target": "bb"})
    chain.tested("bb", "FAIL")
    chain.finish()
    chain.reopen()
    chain.goes_on(chain.ends("US", skf_update={"status": "success", "skill_name": "bb"}), ["bb"])


def test_a_skill_a_later_step_made_is_the_one_its_test_takes(chain):
    chain.made(plan="AN[/repo] CS QS[hono] TS EX")
    out = chain.ends("QS", summary={"skill_name": "hono"})
    assert (chain.plan()[3:], out["next"]["inputs"]) == ([("TS", None), ("EX", None)], {"skill_name": "hono"})


@pytest.mark.parametrize("by_hand", ["tested", "exported"])
def test_an_offer_goes_when_each_skill_was_done_by_hand(chain, by_hand):
    """It went once the first skill alone was: the others had neither a test nor an offer."""
    chain.made()
    chain.envelope("TS", "")
    chain.finish()
    later = mod._stamp(chain.clock.tick())
    for name in SKILLS:
        assert chain.resume()["status"] == "offer"
        if by_hand == "tested":
            path = chain.forge / name / mod.TEST_RESULT
            value = {"timestamp": later}
        else:
            path = chain.skills / mod.EXPORT_MANIFEST
            held = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"exports": {}}
            value = {"updated_at": later, "exports": {**held["exports"], name: {
                "active_version": "1.0.0", "versions": {"1.0.0": {"last_exported": later[:10], "status": "active"}}}}}
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value), encoding="utf-8")
    assert {key: chain.resume()[key] for key in ("status", "why", "message")} == {
        "status": "none", "why": f"{by_hand}-after", "message": f"aa, bb, cc were {by_hand} after the journal's last write."}


def test_the_documents_say_it():
    contracts, mode = journal._read(journal.CONTRACTS), journal._read(journal.PIPELINE_MODE)
    for token in ("a TS that comes next and whose bracket names no skill (`TS`, `TS[min:90]`) becomes one TS step "
                  "for each skill, in the order of the briefs",
                  "goes on with all of their skills, unless a US comes between CS and TS, which hands on one: "
                  "after `US a --from-test-report` it tests `a` again, then each skill it has not tested yet, and EX "
                  "without a bracket exports them all",
                  "(`US a --from-test-report, then TS[a] TS[b] EX`)", "the names of several, which EX exports in one run",
                  "or each of them when the chain made several",
                  "its `skill_name` is the one the step it picks up at works on, and the first where that step takes no skill"):
        assert token in contracts, token
    assert ("A TS after it whose bracket names no skill (`TS`, `TS[min:90]`) becomes one TS step for each of those skills, so "
            "run each `next` entry on the one skill it names, and count the steps it added in `{total}`") in journal._step_d()
    assert "goes on with the repaired one alone" not in contracts + mode
    docs = journal._read(journal.REPO / "docs" / "workflows.md")
    for sentence in ("A resume then repairs that skill, tests the ones left and exports them all.",
                     "`CS[a] CS[b] TS EX`, or a chain with US between CS and TS, goes on with one skill.",
                     "An export of its skill on the day it parked does not, so Ferris still offers the chain",
                     "if that export was all it had left to do. A chain that made several skills goes off offer once "
                     "each of them was tested, or exported, later."):
        assert sentence in docs, sentence
