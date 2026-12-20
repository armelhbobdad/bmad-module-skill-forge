#!/usr/bin/env python3
"""Tests for `--repair=gaps` on a chain: pipeline-journal.py with repair-loop.py behind it.

The stop rule has its own tests (test_repair_loop.py). Here a chain runs through the journal's own commands, on a skill
on disk, with a Test Skill and an Update Skill that are played:
  - the 21 recorded chains give the stops the design lists
  - a chain killed after any step, or in the middle of one, resumes to the end it had without the kill, and a split, a
    headless and an interactive chain decide alike
  - a repair is one write: the failed test in the history, the round, the US step and the TS step after it
  - the ids an update gets are those of the test the loop read, so a test by hand in between stops it
  - each reason the loop ends for gives its route in ROUTES: fix by hand, or exactly what a chain without the loop does
  - an accepted offer starts a new loop; a chain that does not test again keeps the old one, and its line
  - a chain without the switch, and a journal an earlier version wrote, are left as they were
"""

from __future__ import annotations

import importlib.util
import json
import re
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


rule = load("skf_repair_loop_tests", HERE / "test_repair_loop.py")
journal = load("skf_pipeline_journal_tests", HERE / "test_pipeline_journal.py")
gaps = load("skf_parse_gaps", journal.REPO / "skills" / "bmod-skf" / "scripts" / "skf-parse-gaps.py")
mod, gap, loop = journal.mod, rule.gap, rule.loop
clock, cli = journal.clock, journal.cli  # its fixtures

CHAIN = "maintain demo --repair=gaps"
BY_HAND = mod.USER_ACTIONS["fix-by-hand"]


def plain(flags: list) -> list:
    """`flags` without the run id of the test in `--only=<run id>:<ids>`: a test that runs again has another."""
    return [re.sub(r"^--only=[^:]+:", "--only=", flag) for flag in flags]


class Run:
    """A chain on the skill `demo`, with a played workflow behind each code.

    `tests` holds the keys open at each test, as CHAINS gives them. `edits` holds what each update does: the text it
    writes, None for nothing, or "halt".
    """

    def __init__(self, root: Path, cli, clock, tests=(), edits=(), sessions="single"):
        self.world = rule.World(root)
        self.chain = journal.Chain(root, cli, clock)
        self.tests, self.edits, self.sessions = list(tests), list(edits), sessions
        self.lines, self.handoffs, self.seen = [], [], []

    def start(self, invocation: str = CHAIN) -> dict:
        out = self.chain.cli("start", "--run-root", self.chain.run_root, "--sessions", self.sessions,
                             stdin=invocation + "\n")
        self.chain.journal = Path(out["journal"])
        return out["next"] and {**out, "boundary": None}

    def play(self, entry: dict) -> str:
        """What the workflow of `entry` does on disk, and the line it prints."""
        code = entry["code"]
        if code == "TS":
            test = self.tests.pop(0)
            if isinstance(test, dict):  # the fields of a test that settles another way
                fields = self.world.tested(**test)
            else:
                fields = self.world.tested([rule.gap(key) for key in test.split("|") if key])
            journal._test_record(self.chain.forge, "demo", "1.0.0",
                                 runId=self.chain.clock.now.strftime("%Y%m%dT%H%M%SZ-0a1b2c3d"))
            return journal.envelope("TS", **fields)
        if code == "US":
            edit = self.edits.pop(0) if self.edits else f"edit {len(self.seen)}"
            if edit == "halt":
                return journal.envelope("US", skf_update={"status": "halted-for-write-failure", "skill_name": "demo"})
            if edit is not None:
                self.world.write("SKILL.md", f"# demo\n{edit}\n")
            return journal.envelope("US", skf_update={"skill_name": "demo", "version": "1.0.0"})
        named = {"AS": {"skill_name": "demo"}, "CS": {"summary": {"skill_name": "demo"}}}
        return journal.envelope(code, **named.get(code, {}))

    def record(self, entry: dict, line: str) -> dict:
        self.chain.clock.tick()
        out = self.chain.cli(
            "step", "--journal", self.chain.journal, "--code", entry["code"], "--forge-data-folder", self.chain.forge,
            "--skills-output-folder", self.chain.skills, "--sidecar", self.chain.sidecar, "--envelope", stdin=line)
        flags = entry["inputs"].get("flags", [])
        if plain(flags) != flags:  # the ids are those of the test the round names
            assert flags[-1].startswith(f"--only={self.chain.data()['repair']['rounds'][-1]['test']}:GAP-"), flags
        self.seen.append((entry["code"], plain(flags)))
        if out.get("repair_line"):
            self.lines.append(out["repair_line"])
        return out

    def resume(self, *extra) -> dict:
        """A new session: the offer On Activation reads, then the documented `reopen`."""
        self.chain.clock.tick()
        offer = self.chain.resume()
        assert (offer["status"], offer["offer"]) == ("offer", "resume"), offer
        return self.reopen(*extra)

    def reopen(self, *extra) -> dict:
        return self.chain.cli("reopen", "--journal", self.chain.journal, "--sessions", self.sessions, *extra)

    def go(self, out: dict, kill: int | None = None, cut: bool = False) -> dict:
        """Run the chain from the `next` entry of `out` to its end, and write its result.

        The session is killed once `kill` steps are recorded, or, with `cut`, when the next one has run unrecorded.
        """
        done = 0
        while True:
            if done == kill and out["next"]:
                if cut:  # what it did stays on disk, and the same workflow runs again
                    kept = list(self.tests), list(self.edits)
                    self.play(out["next"])
                    self.tests, self.edits = kept
                out = self.resume()
                kill = None
            if out.get("boundary") == "handoff":
                self.handoffs.append(out["handoff"]["remaining"])
                out = self.resume()
            if not out["next"]:
                return self.finish()
            out = self.record(out["next"], self.play(out["next"]))
            done += 1

    def finish(self) -> dict:
        """The pipeline result, with what `finish` printed under `printed` and the journal it read under `journal`."""
        held = self.chain.data()
        out = self.chain.finish()
        record = json.loads((self.chain.sidecar / "pipeline-result-latest.json").read_text(encoding="utf-8"))
        return {**record, "printed": out, "journal": held}


@pytest.fixture
def run(tmp_path, cli, clock):
    made = []

    def make(*tests, **options) -> Run:
        made.append(Run(tmp_path / str(len(made)), cli, clock, tests, **options))
        return made[-1]

    return make


def ended(result: dict) -> dict:
    """What an end decides: no time, no run id, and no `target`, which a resume writes into the step it starts on."""
    held = result["journal"]
    return {"status": result["summary"]["status"], "halt_reason": result["summary"]["halt_reason"],
            "warnings": result["warnings"], "loop": {**held["repair"], "rounds": [
                {key: value for key, value in kept.items() if key != "test"} for kept in held["repair"]["rounds"]]},
            "steps": [{key: step[key] for key in ("code", "status", "reason")} | {"flags": plain(step["flags"])}
                      for step in held["steps"]],
            **{key: result["printed"][key] for key in mod.NEXT_ACTION_KEYS}}


# --- the recorded chains ----------------------------------------------------


@pytest.mark.parametrize(("name", "repairs", "stop", "tests"), rule.CHAINS, ids=[c[0] for c in rule.CHAINS])
def test_a_recorded_chain_gives_its_stop_through_the_commands(run, name, repairs, stop, tests):
    def read(key):
        return gap(None, "structural", title=key[1:]) if key.startswith("#") else gap(key)

    chain = run(*({"gaps": [read(key) for key in keys.split("|") if key]} for keys in tests))
    result = chain.go(chain.start("TS[demo] EX --repair=gaps"))
    repair = result["journal"]["repair"]
    assert (len(repair["rounds"]), repair["stop"]) == (repairs, stop)
    assert [code for code, _ in chain.seen].count("US") == repairs
    assert result["warnings"] == [repair["line"]] == chain.lines[-1:]
    passed = stop == "converged"
    assert (result["status"], result["summary"]["halt_reason"], result["printed"]["repair"]) == (
        ("success", None, None) if passed else ("partial" if repairs else "failed", "FAIL", "fix-by-hand"))
    assert chain.chain.run_root.joinpath(f"skf-forger-{result['run_id']}").is_dir() != passed


# --- one repair -------------------------------------------------------------


def test_a_repair_is_one_write_of_the_round_the_update_and_the_test_after_it(run, monkeypatch):
    chain = run("search|?delete_data", "")
    started = chain.start("maintain demo --repair=gaps")
    assert started["repair_line"] == (
        "This chain repairs the blocking gaps its test finds: at most 2 more Update Skill runs and 2 more Test Skill "
        "runs. A repaired chain in one session will compact: --split-sessions gives each workflow a session of its own.")
    assert chain.chain.data()["repair"] == loop.new_loop()
    audited = chain.record(started["next"], journal.envelope(
        "AS", skill_name="demo", drift_score="CRITICAL", upstream_moved=True, upstream_ref="v2",
        next_workflow="update-skill"))
    assert (audited["next"], audited["repair_line"]) == (None, None)
    updated = chain.record(chain.reopen()["next"], journal.envelope("US", skf_update={"skill_name": "demo"}))
    assert (updated["next"]["code"], updated["repair_line"]) == ("TS", None)  # no test ran yet
    assert "target_ref" not in updated["next"]["inputs"]
    writes = []
    write = mod._write_json
    monkeypatch.setattr(mod, "_write_json", lambda path, value: writes.append(path.name) or write(path, value))
    out = chain.record(updated["next"], chain.play(updated["next"]))
    assert writes == [mod.JOURNAL]
    assert (out["status"], out["journal"]) == ("ok", str(chain.chain.journal))
    flags = ["--from-test-report", "--only=20261220T100001Z-0a1b2c3d:GAP-001"]
    assert (out["recorded"]["index"], out["recorded"]["code"], out["recorded"]["status"], out["recorded"]["reason"]) == (
        2, "TS", "halted", "FAIL")
    assert (out["gate"]["decision"], out["boundary"]) == ("halt", None)
    # the audit's target_ref is for the plan's own update
    assert (out["next"]["index"], out["next"]["code"], out["next"]["inputs"]) == (
        2, "US", {"target": "demo", "flags": flags})
    assert out["repair_line"] == "Repair 1 of at most 2: 2 blocking gaps. Update Skill takes 1; 1 is for a person."
    held = chain.chain.data()
    assert held["status"] == "running" and held["warnings"] == []
    assert held["history"][-1] == {"code": "TS", "reason": "FAIL", "repair": "update-from-test-report",
                                   "at": held["updated_at"]}
    assert held["steps"][2:] == [mod._step_entry("US", target="demo", flags=flags),
                                 mod._step_entry("TS", flags=["--no-health-check"]), mod._step_entry("EX")]
    assert [list(step) for step in held["steps"]] == [journal.STEP_KEYS] * 5
    assert held["repair"]["stop"] is None and held["repair"]["rounds"][0]["todo"] == ["export:search"]
    # an open key needs a person, so the test after the repair does not run: the last verdict stands
    out = chain.record(out["next"], chain.play(out["next"]))
    assert (out["recorded"]["index"], out["recorded"]["status"], out["next"], out["boundary"]) == (
        2, "completed", None, None)
    assert writes == [mod.JOURNAL] * 2
    result = chain.finish()
    assert [(step["code"], step["status"], step["reason"]) for step in result["summary"]["steps"]] == [
        ("AS", "completed", "CRITICAL"), ("US", "completed", None), ("US", "completed", None),
        ("TS", "halted", "FAIL"), ("EX", "pending", None)]
    assert result["warnings"] == ["repair: stopped needs-person after 1 repair: for a person: delete_data (no source "
                                  "settled it); the edited text is not tested yet"]
    assert not re.search(r"[/\\]", json.dumps(result["summary"]).replace('\\"', ""))


def test_several_gaps_go_to_one_update_as_update_skill_reads_them(run):
    chain = run("a|?b|c|d", "")
    out = chain.start("TS[demo] EX --repair=gaps")
    out = chain.record(out["next"], chain.play(out["next"]))
    assert out["next"]["inputs"]["flags"] == [
        "--from-test-report", "--only=20261220T100001Z-0a1b2c3d:GAP-001,GAP-003,GAP-004"]


def test_the_update_takes_the_skill_that_was_tested_and_the_threshold_stays(run):
    chain = run("a", "b", "")
    result = chain.go(chain.start("AS[demo] TS[min:80] EX --repair=gaps"))
    steps = result["summary"]["steps"]
    assert [step["code"] for step in steps] == ["AS", "US", "US", "TS", "EX"]
    assert [step["target"] for step in steps] == ["demo", "demo", "demo", None, None]
    assert (steps[3]["min"], steps[3]["flags"]) == (80, ["--no-health-check"])  # once, after two repairs
    assert [flags for code, flags in chain.seen if code == "TS"] == [[], ["--no-health-check"], ["--no-health-check"]]
    assert result["warnings"] == ["repair: converged after 2 repairs; claims were not judged, so only gaps were "
                                  "repaired"]


# --- kills, sessions and modes ----------------------------------------------

ENDS = {
    "converged": (["a", "b|c", ""], []),
    "passes-at-once": ([""], []),
    "nothing-left": (["a|b", "b"], []),
    "max-rounds": (["a", "b", "c"], []),
    "needs-person": (["a|?b"], []),
    "no-change": (["a"], ["first", None]),
    "score": ([{"verdict": "FAIL", "next_workflow": "update-skill"}], []),
    "halted": ([{"verdict": "INCONCLUSIVE"}], []),
}


@pytest.mark.parametrize("end", ENDS)
@pytest.mark.parametrize("cut", [False, True], ids=["between-steps", "mid-step"])
def test_a_killed_chain_resumes_to_the_same_end(run, end, cut):
    tests, edits = ENDS[end]
    whole = run(*tests, edits=edits)
    expected = ended(whole.go(whole.start()))
    assert expected["loop"]["stop"] == {"passes-at-once": "converged"}.get(end, end)
    for kill in range(len(whole.seen)):
        killed = run(*tests, edits=edits)
        assert ended(killed.go(killed.start(), kill, cut)) == expected, kill
        assert killed.seen == whole.seen, kill


@pytest.mark.parametrize("end", ENDS)
def test_split_headless_and_interactive_chains_decide_alike(run, end):
    tests, edits = ENDS[end]
    ends, seen = {}, {}
    for name, sessions, switch in (("headless", "single", ""), ("advice", "advice", ""), ("offer", "offer", ""),
                                   ("split", "single", " --split-sessions"), ("one", "split", " --one-session")):
        chain = run(*tests, edits=edits, sessions=sessions)
        ends[name] = ended(chain.go(chain.start(CHAIN + switch)))
        seen[name] = chain.seen
        # a step the loop adds is a step: a split chain parks before it as before any other
        assert len(chain.handoffs) == (len(chain.seen) - 1 if name == "split" else 0)
        assert all(remaining[-1] == "EX" for remaining in chain.handoffs)
    assert all(end == ends["headless"] for end in ends.values())
    assert all(steps == seen["headless"] for steps in seen.values())


def test_a_split_chain_parks_before_the_repair_in_the_write_that_holds_it(run):
    chain = run("a", "")
    out = chain.start("CS[demo] TS EX --repair=gaps --split-sessions")
    for remaining in (["TS", "EX"], ["US", "TS", "EX"], ["TS", "EX"], ["EX"]):
        out = chain.record(out["next"], chain.play(out["next"]))
        assert out["handoff"]["remaining"] == remaining
        assert chain.chain.data()["status"] == "handoff"
        out = chain.resume()


# --- an update that halts ---------------------------------------------------


def test_a_halted_update_keeps_its_halt_and_runs_again_with_the_same_ids(run):
    chain = run("a", "", edits=["plan", "halt", "repaired"])
    first = chain.go(chain.start())
    assert (first["summary"]["halt_reason"], first["warnings"]) == ("halted-for-write-failure", [])
    assert {key: first["printed"][key] for key in ("offer", "kind", "repair", "user_action")} == {
        "offer": "resume", "kind": "error", "repair": None, "user_action": None}
    before = chain.chain.data()["repair"]
    out = chain.resume()
    assert chain.chain.data()["repair"] == before and "loop" not in chain.chain.data()["history"][-1]
    assert out["next"]["inputs"]["flags"] == ["--from-test-report", "--only=20261220T100001Z-0a1b2c3d:GAP-001"]
    result = chain.go(out)
    assert (result["status"], result["journal"]["repair"]["stop"]) == ("success", "converged")


@pytest.mark.parametrize("stopped", ["halted", "parked", "killed"])
def test_a_test_by_hand_in_between_never_changes_what_the_update_edits(run, stopped):
    """Its report is the newest then, and its GAP-001 is another gap: Update Skill's own helper refuses the ids."""
    def ids_of(only: str, envelope: dict) -> set:
        records = json.loads(chain.world.findings(envelope).read_text(encoding="utf-8"))["records"]
        return gaps.only_ids(only, records, envelope["report_path"])

    chain = run("a|b", edits=["halt"], sessions="split" if stopped == "parked" else "single")
    out = chain.start("TS[demo] EX --repair=gaps" + (" --split-sessions" if stopped == "parked" else ""))
    out = chain.record(out["next"], chain.play(out["next"]))
    if stopped == "halted":
        chain.record(out["next"], chain.play(out["next"]))
    chain.chain.clock.tick()
    by_hand = chain.world.tested([rule.gap("z"), rule.gap("y")])
    journal._test_record(chain.chain.forge, "demo", "1.0.0",
                         runId=chain.chain.clock.now.strftime("%Y%m%dT%H%M%SZ-0a1b2c3d"))
    assert chain.chain.resume()["why"] == "tested-after"  # the plain offer is gone, the one by run id is not
    held = chain.chain.data()
    named = chain.chain.cli("resume", "--run-root", chain.chain.run_root, "--result-dir", chain.chain.sidecar,
                            "--forge-data-folder", chain.chain.forge, "--run-id", held["run_id"])
    assert (named["offer"], named["resume_at"]["code"]) == ("resume", "US")
    [_, only] = chain.reopen()["next"]["inputs"]["flags"]
    value = only.removeprefix("--only=")
    first = {"run_id": held["repair"]["rounds"][0]["test"]}
    first["report_path"] = by_hand["report_path"].replace(by_hand["run_id"], first["run_id"])
    assert ids_of(value, first) == {"GAP-001", "GAP-002"}
    with pytest.raises(gaps.ParseError, match="resuming the same chain halts here again"):
        ids_of(value, by_hand)
    assert ids_of(value.partition(":")[2], by_hand) == {"GAP-001", "GAP-002"}  # the ids alone would have passed


# --- the route of each stop -------------------------------------------------


def _not_repairable(chain: Run):
    (chain.world.forge / "provenance-map.json").unlink()


def _unreadable(chain: Run):
    (chain.world.package / "SKILL.md").unlink()


# Each reason, as (the tests, the updates after the plan's own, what is damaged before the test).
ROUTES = {
    "converged": ([""], [], None),
    "halted": ([{"verdict": "pass-with-drift"}], [], None),
    "unreadable": (["a"], [], _unreadable),
    "not-repairable": (["a"], [], _not_repairable),
    "score": ([{"verdict": "FAIL", "next_workflow": "update-skill"}], [], None),
    "nothing-left": (["?a"], [], None),
    "max-rounds": (["a", "b", "c"], [], None),
    "update-unreadable": (["a"], [], None),
    "no-change": (["a"], [None], None),
    "needs-person": (["a|?b"], [], None),
}


def route(run, reason: str, switch: str = " --repair=gaps") -> tuple[Run, dict]:
    """A chain `TS[demo] EX` whose loop ended for `reason`, and its result."""
    tests, edits, damage = ROUTES[reason]
    chain = run(*tests, edits=edits)
    out = chain.start("TS[demo] EX" + switch)
    if damage:
        damage(chain)
    if reason == "update-unreadable":
        out = chain.record(out["next"], chain.play(out["next"]))
        line = chain.play(out["next"])
        (chain.world.package / "SKILL.md").unlink()
        out = chain.record(out["next"], line)
    return chain, chain.go(out)


@pytest.mark.parametrize("reason", ROUTES)
def test_the_saved_reason_gives_the_route(run, reason):
    assert set(ROUTES) == set(loop.ROUTES)
    chain, result = route(run, reason)
    printed, held = result["printed"], result["journal"]
    assert held["repair"]["stop"] == reason
    line = held["repair"]["line"]
    assert result["warnings"] == ([line] if line else []) and bool(line) == (reason != "halted")
    if loop.ROUTES[reason] == "go-on":
        assert (result["status"], printed["offer"]) == ("success", None)
        return
    offer = chain.chain.resume()
    shown = {key: printed[key] for key in mod.NEXT_ACTION_KEYS}
    assert {key: offer[key] for key in mod.NEXT_ACTION_KEYS} == shown  # `finish` and `resume` agree
    if loop.ROUTES[reason] == "stop":
        # a headless resume answers `user-action-required: <user_action>`, so a script's loop ends
        at = shown["resume_at"]["index"]
        assert shown == {"offer": "repair", "kind": "quality", "repair": "fix-by-hand", "user_action": BY_HAND,
                         "route": f"{BY_HAND}, then TS EX", "halted_on": {"index": at, "code": "TS", "reason": "FAIL"},
                         "resume_at": {"index": at, "code": "TS"}, "threshold": None}
        return
    # exactly the halt and the offer of a chain without a loop
    plain, without = route(run, reason, switch="")
    assert {key: without["printed"][key] for key in mod.NEXT_ACTION_KEYS} == shown
    assert without["summary"] == result["summary"]
    assert [entry["inputs"] for entry in (plain.reopen()["next"], chain.reopen()["next"])][0] == (
        {"target": "demo", "flags": ["--from-test-report"]} if reason != "halted" else {"target": "demo"})
    assert plain.chain.data()["steps"] == chain.chain.data()["steps"]


@pytest.mark.parametrize("reason", [reason for reason, step in loop.ROUTES.items() if step != "go-on"])
def test_an_accepted_offer_starts_a_new_loop(run, reason):
    chain, result = route(run, reason)
    over = result["journal"]["repair"]
    chain.world.write("SKILL.md", "# demo\nfixed by hand\n")
    chain.world.map([{"export_name": "a"}])
    chain.tests = ["a", ""]
    chain.edits = []
    out = chain.reopen()
    held = chain.chain.data()
    assert held["repair"] == loop.new_loop()
    assert (held["history"][-1]["loop"], list(held["history"][-1])) == (over, ["code", "reason", "repair", "at", "loop"])
    again = chain.go(out)  # `a` was edited in the old loop: the new one may edit it again
    assert (again["status"], again["journal"]["repair"]["stop"], len(again["journal"]["repair"]["rounds"])) == (
        "success", "converged", 1)
    assert again["warnings"] == ["repair: converged after 1 repair; claims were not judged, so only gaps were repaired"]


@pytest.mark.parametrize("how", ["halted", "cut-off"])
def test_a_loop_that_ended_keeps_its_line_when_the_chain_tests_no_more(run, how):
    chain = run("a", "")
    out = chain.start("TS[demo] EX --repair=gaps")
    while out["next"]["code"] != "EX":
        out = chain.record(out["next"], chain.play(out["next"]))
    if how == "halted":
        chain.chain.step("EX", "halted", reason="locked")
        assert chain.finish()["warnings"][0].startswith("repair: converged")
    over = chain.chain.data()["repair"]
    # another chain waits parked, so the headless pick leaves its own warning beside the loop's
    other = journal.Chain(chain.chain.root, chain.chain.cli, chain.chain.clock)
    other.cli("start", "--run-root", other.run_root, stdin="QS[cognee] TS --split-sessions\n")
    other.journal = max(other.run_root.glob("*/pipeline-journal.json"), key=lambda path: path != chain.chain.journal)
    other.ran("QS")
    out = chain.reopen("--newest")
    assert chain.chain.data()["repair"] == over
    result = chain.go(out)
    assert [text.split(":")[0] for text in result["warnings"]] == ["resume_took_newest", "repair"]
    assert result["warnings"][1] == over["line"]


# --- a chain without the switch ---------------------------------------------


def test_a_chain_without_the_switch_is_left_as_it_was(run, monkeypatch, tmp_path):
    """No key, no line and no repair of its own, and it runs with no repair-loop.py at all."""
    monkeypatch.setattr(mod, "REPAIR_LOOP", tmp_path / "gone.py")
    mod._load_loop.cache_clear()
    chain = run("a", "")
    out = chain.start("maintain demo")
    assert "repair_line" not in out and "repair" not in chain.chain.data()
    while out["next"]:
        out = chain.record(out["next"], chain.play(out["next"]))
        assert "repair_line" not in out
    result = chain.finish()
    assert (result["printed"]["repair"], result["printed"]["user_action"]) == ("update-from-test-report", None)
    assert (result["warnings"], result["journal"]["history"]) == ([], [])
    result = chain.go(chain.reopen())
    assert result["status"] == "success" and "repair" not in result["journal"]
    assert [(code, flags) for code, flags in chain.seen if code in ("US", "TS")] == [
        ("US", []), ("TS", []), ("US", ["--from-test-report"]), ("TS", [])]


def test_a_journal_14_1_wrote_mid_chain_goes_on_as_before(run):
    chain = run("a", "")
    chain.start("TS[demo] EX")
    held = chain.chain.data()
    old = {key: value for key, value in held.items() if key not in ("warnings", "repair")}
    chain.chain.journal.write_text(json.dumps(old, indent=2) + "\n", encoding="utf-8")
    result = chain.go(chain.resume())
    assert (result["summary"]["halt_reason"], result["printed"]["repair"]) == ("FAIL", "update-from-test-report")
    assert set(chain.chain.data()) == set(old) | {"warnings"}
    assert chain.go(chain.reopen())["status"] == "success"


@pytest.mark.parametrize("value", [None, [], {"stop": "score"}, {"rounds": []}, {"rounds": [], "stop": "a-new-reason"}])
def test_an_edited_loop_never_breaks_the_chain(run, value):
    chain = run("a")
    chain.start("TS[demo] EX --repair=gaps")
    held = {**chain.chain.data(), "repair": value}
    chain.chain.journal.write_text(json.dumps(held), encoding="utf-8")
    result = chain.go(chain.resume())
    assert (result["summary"]["halt_reason"], result["printed"]["repair"]) == ("FAIL", "update-from-test-report")


# --- what a call needs ------------------------------------------------------


def test_a_missing_script_stops_the_chain_before_it_starts(run, monkeypatch, tmp_path):
    chain = run()
    monkeypatch.setattr(mod, "REPAIR_LOOP", tmp_path / "gone.py")
    mod._load_loop.cache_clear()
    out = chain.chain.cli("start", "--run-root", chain.chain.run_root, stdin=CHAIN, code=1)
    assert (out["error"], out["retry"]) == ("repair-loop-missing", False)
    assert not chain.chain.run_root.exists()


def test_a_step_the_loop_reads_needs_both_folders(run):
    chain = run("a")
    entry = chain.start("TS[demo] EX --repair=gaps")["next"]
    line, before = chain.play(entry), chain.chain.journal.read_bytes()
    for folder in ((), ("--forge-data-folder", chain.chain.forge), ("--skills-output-folder", chain.chain.skills)):
        out = chain.chain.envelope("TS", line, *folder, rc=1)
        assert (out["error"], out["retry"]) == ("folders-missing", True)
        assert chain.chain.journal.read_bytes() == before
    assert chain.chain.halt("TS", "FAIL")["next"] is None  # --gate gives no envelope to read: the halt of today
    assert chain.chain.data()["repair"] == {
        "rounds": [], "stop": "unreadable", "line": "repair: stopped, the findings of this test could not be read"}


def test_another_step_of_the_chain_needs_no_folder(run):
    chain = run("")
    out = chain.start("TS[demo] EX --repair=gaps")
    out = chain.record(out["next"], chain.play(out["next"]))
    assert out["next"]["code"] == "EX"
    assert chain.chain.envelope("EX", chain.play(out["next"]))["recorded"]["status"] == "completed"


def test_a_step_recorded_by_hand_ends_or_keeps_the_loop(run):
    chain = run("a")
    out = chain.start("TS[demo] EX --repair=gaps")
    chain.record(out["next"], chain.play(out["next"]))
    chain.chain.step("US", "halted", reason="cut off")  # the loop stays open
    assert chain.chain.data()["repair"]["stop"] is None
    chain.reopen()
    out = chain.chain.step("US", "completed", "--set", "skill_name=demo")  # no envelope: which package is unknown
    assert (out["next"], chain.chain.data()["repair"]["stop"]) == (None, "update-unreadable")
    chain.reopen()
    assert chain.chain.step("TS", "halted", reason="it printed nothing")["next"] is None
    assert chain.chain.data()["repair"] == {"rounds": [], "stop": "halted", "line": None}


# --- the documents ----------------------------------------------------------


def test_the_documented_calls_run_a_repaired_chain(run, tmp_path):
    """pipeline-mode.md's own calls, in processes of their own, from `start` to `finish`."""
    calls = journal._pipeline_mode_calls()
    chain = run("a", "")
    values = journal._documented_values(chain.chain.root)
    out = journal._run(*journal._argv(calls["start"], values), stdin="TS[demo] EX --repair=gaps\n")
    values["<journal>"] = out["journal"]
    codes = []
    while out["next"]:
        codes.append(out["next"]["code"])
        out = journal._run(*journal._argv(calls["envelope"], {**values, "<code>": codes[-1]}),
                           stdin=chain.play(out["next"]) + "\n")
    assert codes == ["TS", "US", "TS", "EX"]
    out = journal._run(*journal._argv(calls["finish"], values), stdin="")
    assert (out["pipeline_status"], out["warnings"]) == ("success", [
        "repair: converged after 1 repair; claims were not judged, so only gaps were repaired"])


def test_the_documents_say_what_the_loop_does():
    contracts = journal._read(journal.CONTRACTS)
    section = journal._section(contracts, "## Repair Loop")
    rows = [re.findall(r"`([a-z-]+)`", row[0]) for row in journal._table(section)]
    for route_of, reasons in zip(("go-on", "stop", "halt-as-today"), rows, strict=True):
        assert set(reasons) == {reason for reason, step in loop.ROUTES.items() if step == route_of}
    assert "never says that the skill is right" in section and "judges no claim" in section
    mode = journal._read(journal.PIPELINE_MODE)
    for token in ("`repair_line`", "say `repair_refused` when it is set", "that leaves no `next` entry",
                  "`--no-health-check`"):
        assert token in mode, token
    [bullet] = [part for part in journal._read(journal.REPO / "docs" / "workflows.md").split("\n- ")
                if part.startswith("**Repairs after a failed test")]
    for token in ("--repair=gaps --headless --split-sessions", "at most twice", "judges no claim",
                  "two more Update Skill runs and two more Test Skill runs", "not that the skill is right",
                  "`user-action-required`", "QS or SS comes before TS"):
        assert token in bullet, token
    assert "recommend" not in bullet
