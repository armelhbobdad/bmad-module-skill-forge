#!/usr/bin/env python3
"""Tests for `--repair=gaps` on a chain: pipeline-journal.py with repair-loop.py behind it.

The stop rule has its own tests (test_repair_loop.py). Here a chain runs through the journal's own commands, on a skill
on disk, with a Test Skill and an Update Skill that are played:
  - the 21 recorded chains give the stops the design lists
  - a chain killed after any step, or in the middle of one, resumes to the end it had without the kill, and a split, a
    headless and an interactive chain decide alike
  - a repair is one write: the failed test in the history, the round, the US step and the TS step after it
  - the ids an update gets are those of the test the loop read; a resume drops the repair once another test is the
    newest, and still counts it when the package changed: it may have run, in a session that died before `step`
  - each reason the loop ends for gives its route in ROUTES: fix by hand, or exactly what a chain without the loop does
  - an offer that asks for a person starts a new loop; any other resume goes on with the same one, so a script never
    gets a third repair; a chain that does not test again keeps the old one, and its line
  - a chain that made several skills repairs none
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
        journal._link_active(self.world.skills / "demo" / "active", "1.0.0")

    def test(self, keys) -> dict:
        """What a Test Skill run leaves on disk, and its envelope: `keys` open, or the fields of a test that settles
        another way."""
        fields = self.world.tested(**keys) if isinstance(keys, dict) else self.world.tested(
            [rule.gap(key) for key in keys.split("|") if key])
        Path(fields["report_path"]).write_text(
            f"---\ntestResult: '{fields['verdict'].lower()}'\nrunId: '{fields['run_id']}'\n---\n", encoding="utf-8")
        journal._test_record(self.chain.forge, "demo", self.world.version,
                             runId=self.chain.clock.now.strftime("%Y%m%dT%H%M%SZ-0a1b2c3d"))
        return fields

    def version(self, version: str, tested: str | None = None):
        """Another version of the skill becomes the active one, with a finished test of the run id `tested`."""
        world = self.world
        for name in ("package", "forge"):
            old = getattr(world, name)
            new = Path(*(version if part == world.version else part for part in old.parts))
            new.mkdir(parents=True)
            for file in old.iterdir():
                if file.is_file() and not file.name.startswith(("test-", "skf-test-")):
                    (new / file.name).write_bytes(file.read_bytes())
            setattr(world, name, new)
        world.version = version
        active = world.skills / "demo" / "active"
        active.unlink() if active.is_symlink() else active.rmdir()  # a junction on Windows
        journal._link_active(active, version)
        if tested:
            (world.forge / f"test-report-demo-{tested}.md").write_text("---\ntestResult: fail\n---\n", encoding="utf-8")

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
            return "" if test is None else journal.envelope("TS", **self.test(test))  # None: it printed nothing
        if code == "US":
            edit = self.edits.pop(0) if self.edits else f"edit {len(self.seen)}"
            if edit == "halt":
                return journal.envelope("US", skf_update={"status": "halted-for-write-failure", "skill_name": "demo"})
            if edit is not None:
                self.world.write("SKILL.md", f"# demo\n{edit}\n")
            return journal.envelope("US", skf_update={"skill_name": "demo", "version": self.world.version})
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
        assert (offer["status"], offer["offer"], "repair_line" in offer) == ("offer", "resume", False), offer
        return self.reopen(*extra)

    def reopen(self, *extra) -> dict:
        return self.chain.cli("reopen", "--journal", self.chain.journal, "--sessions", self.sessions,
                              "--forge-data-folder", self.chain.forge, "--skills-output-folder", self.chain.skills, *extra)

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
    split = run().start("maintain demo --repair=gaps --split-sessions")["repair_line"]
    assert split == started["repair_line"].partition(" A repaired chain")[0]  # it has a session for each workflow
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


STOPPED = pytest.mark.parametrize("stopped", ["halted", "parked", "killed"])


def stopped_before_the_update(run, stopped: str) -> Run:
    """A chain whose first test found `a` and `b`, stopped before its Update Skill step repaired them."""
    switch = " --split-sessions" if stopped == "parked" else ""
    chain = run("a|b", edits=["halt"], sessions="split" if switch else "single")
    out = chain.start("TS[demo] EX --repair=gaps" + switch)
    out = chain.record(out["next"], chain.play(out["next"]))
    if stopped == "halted":
        chain.record(out["next"], chain.play(out["next"]))
    chain.chain.clock.tick()
    return chain


def test_the_ids_of_a_repair_never_fit_another_report(run):
    """The report of a test by hand is the newest then, and its GAP-001 is another gap."""
    def ids_of(only: str, envelope: dict) -> set:
        records = json.loads(chain.world.findings(envelope).read_text(encoding="utf-8"))["records"]
        return gaps.only_ids(only, records, envelope["report_path"])

    chain = stopped_before_the_update(run, "killed")
    held = chain.chain.data()
    by_hand = chain.test("z|y")
    value = held["steps"][0]["flags"][-1].removeprefix("--only=")
    first = {"run_id": held["repair"]["rounds"][0]["test"]}
    first["report_path"] = by_hand["report_path"].replace(by_hand["run_id"], first["run_id"])
    assert ids_of(value, first) == {"GAP-001", "GAP-002"}
    with pytest.raises(gaps.ParseError, match="resume the chain that wrote the ids"):
        ids_of(value, by_hand)
    assert ids_of(value.partition(":")[2], by_hand) == {"GAP-001", "GAP-002"}  # the ids alone would have passed


NEWER = {
    "the-ids-moved": (lambda chain: chain.test("z|y"), "a newer test replaced the one it came from"),
    "an-id-is-gone": (lambda chain: chain.test("b"), "a newer test replaced the one it came from"),
    "it-passed": (lambda chain: chain.test(""), "a newer test replaced the one it came from"),
    "a-new-version": (lambda chain: chain.version("1.1.0"), "the active version has no finished test yet"),
    "an-older-version": (lambda chain: chain.version("0.9.0", tested="20261101T100000Z-0a1b2c3d"),
                         "the active version's newest test is not the one it came from"),
}


@STOPPED
@pytest.mark.parametrize("newer", NEWER)
def test_a_repair_is_dropped_when_the_newest_test_is_another(run, stopped, newer):
    chain = stopped_before_the_update(run, stopped)
    make, why = NEWER[newer]
    make(chain)
    before = chain.chain.journal.read_bytes()
    named = chain.chain.resume("--run-id", chain.chain.data()["run_id"])
    line = f"repair: dropped, since {why}; the skill is tested again first"
    assert (named["offer"], named["resume_at"]["code"], named["repair_line"]) == ("resume", "TS", line)
    assert (named["kind"], named["route"]) == (
        {"halted": "error", "parked": "handoff", "killed": "interrupted"}[stopped], "resume at TS: TS EX")
    assert chain.chain.journal.read_bytes() == before  # `resume` writes nothing
    out = chain.reopen()
    held = chain.chain.data()
    assert (out["repair_line"], [step["code"] for step in held["steps"]], held["repair"]["rounds"]) == (
        line, ["TS", "EX"], [])
    assert out["next"]["inputs"]["flags"] == ["--no-health-check"]  # the first test ran it
    # after the row of the repaired FAIL: the halt that was dropped, or the boundary, and no boundary beside the halt
    rows = [(row["code"], row["reason"], row["repair"]) for row in held["history"]]
    assert rows == [("TS", "FAIL", "update-from-test-report")] + {
        "halted": [("US", "halted-for-write-failure", None)], "parked": [("TS", None, None)], "killed": []}[stopped]
    # two repairs still follow: the dropped one changed nothing
    chain.tests, chain.edits = ["c", "d", ""], []
    result = chain.go(out)
    assert (result["status"], len(result["journal"]["repair"]["rounds"])) == ("success", 2)
    assert [code for code, _ in chain.seen].count("US") == 2 + (stopped == "halted")


def test_only_the_round_of_the_dropped_repair_goes(run):
    chain = run("a", "b", "c", "d")
    out = chain.start("TS[demo] EX --repair=gaps")
    for _ in range(3):
        out = chain.record(out["next"], chain.play(out["next"]))
    first, second = chain.chain.data()["repair"]["rounds"]
    chain.chain.clock.tick()
    chain.test("z")
    out = chain.reopen()
    assert (out["next"]["code"], chain.chain.data()["repair"]["rounds"]) == ("TS", [first])
    result = chain.go(out)  # the first repair was made and counts: one more, then a person
    assert [step["code"] for step in result["journal"]["steps"]] == ["US", "US", "TS", "EX"]


def cut_off_after_its_edit(run, stopped: str) -> Run:
    """A chain whose Update Skill edited the package and whose session died before `step` recorded it."""
    chain = stopped_before_the_update(run, stopped)
    chain.world.write("SKILL.md", "# demo\nrepaired, and not recorded\n")
    return chain


@STOPPED
@pytest.mark.parametrize("newer", ["the-ids-moved", "a-new-version", "an-older-version"])
def test_a_dropped_repair_that_ran_counts(run, stopped, newer):
    """The package is not the one its test read, so the repair may have run: only its step goes, and its round counts.
    Nobody recorded what it edited, so the round holds no `todo`."""
    chain = cut_off_after_its_edit(run, stopped)
    [kept] = chain.chain.data()["repair"]["rounds"]
    make, why = NEWER[newer]
    make(chain)
    line = (f"repair: dropped, since {why}; the package changed since that test, so it counts as a repair; the skill "
            "is tested again first")
    assert chain.chain.resume("--run-id", chain.chain.data()["run_id"])["repair_line"] == line
    out = chain.reopen()
    held = chain.chain.data()
    assert (out["repair_line"], [step["code"] for step in held["steps"]], held["repair"]["rounds"]) == (
        line, ["TS", "EX"], [{**kept, "todo": []}])
    chain.tests, chain.edits = ["c", "d"], []
    out = chain.record(out["next"], chain.play(out["next"]))
    assert out["repair_line"].startswith("Repair 2 of at most 2: ")
    result = chain.go(out)
    assert (result["journal"]["repair"]["stop"], result["printed"]["repair"]) == ("max-rounds", "fix-by-hand")


def test_a_chain_cut_off_after_each_edit_gets_no_third_repair(run):
    """Each time Update Skill edits, the session dies before `step`, and another chain tests (#1441's review)."""
    chain = run(*(f"k{n}" for n in range(9)))
    out = chain.start("TS[demo] EX --repair=gaps --headless")
    edits = 0
    for n in range(4):
        out = chain.record(out["next"], chain.play(out["next"]))
        if out["next"] is None:
            break
        assert out["next"]["code"] == "US"
        chain.play(out["next"])
        edits += 1
        chain.chain.clock.tick()
        chain.test(f"z{n}")
        assert chain.chain.resume("--run-id", chain.chain.data()["run_id"])["user_action"] is None
        out = chain.reopen()
        assert out["next"]["code"] == "TS"
    assert edits == 2
    assert chain.finish()["printed"]["repair"] == "fix-by-hand"


@pytest.mark.parametrize("gone", ["package", "report", "forge-folder"])
def test_a_dropped_repair_whose_package_cannot_be_read_counts(run, gone):
    """Nothing shows that it did not run, and the limit of two must hold."""
    chain = stopped_before_the_update(run, "killed")
    [kept] = chain.chain.data()["repair"]["rounds"]
    if gone == "package":
        (chain.world.package / "SKILL.md").unlink()
    elif gone == "forge-folder":  # no folder of the skill is left to look for the report in
        chain.world.forge.parent.rename(chain.world.forge.parent.with_name("moved-away"))
        assert "the active version has no finished test yet; the package cannot be compared" in chain.reopen()["repair_line"]
        assert chain.chain.data()["repair"]["rounds"] == [{**kept, "todo": []}]
        return
    else:
        (chain.world.forge / f"test-report-demo-{kept['test']}.md").unlink()
    chain.test("z|y")
    assert chain.reopen()["repair_line"] == (
        "repair: dropped, since a newer test replaced the one it came from; the package cannot be compared with the one "
        "of that test, so it counts as a repair; the skill is tested again first")
    assert chain.chain.data()["repair"]["rounds"] == [{**kept, "todo": []}]


@pytest.mark.parametrize("case", ["a-hand-edit", "cut-off-between-two-gaps", "the-first-report-is-gone"])
@pytest.mark.parametrize("last", ["", "b"], ids=["passes", "fails-again"])
def test_a_repair_nobody_recorded_leaves_its_gaps_to_the_next_one(run, case, last):
    """#1456's review: the counted round barred each of its gaps as edited, so the next test that found them again
    stopped the chain, with a line that said the loop had edited what no Update Skill run touched."""
    chain = stopped_before_the_update(run, "killed")
    [kept] = chain.chain.data()["repair"]["rounds"]
    still = "a|b"
    if case == "a-hand-edit":
        chain.world.write("SKILL.md", "# demo\na typo fixed by hand\n")
    elif case == "cut-off-between-two-gaps":
        chain.world.write("SKILL.md", "# demo\nthe text of a\n")
        still = "b"
    else:
        (chain.world.forge / f"test-report-demo-{kept['test']}.md").unlink()
    chain.test(still)
    out = chain.reopen()
    assert (out["next"]["code"], "so it counts as a repair" in out["repair_line"]) == ("TS", True)
    chain.tests, chain.edits = [still, last], []
    out = chain.record(out["next"], chain.play(out["next"]))
    number = len(still.split("|"))
    assert out["repair_line"] == (f"Repair 2 of at most 2: {number} blocking gap{'s' if number > 1 else ''}. Update "
                                  f"Skill takes {number}.")
    result = chain.go(out)
    assert [code for code, _ in chain.seen].count("US") == 1
    assert (result["status"], len(result["journal"]["repair"]["rounds"]), result["warnings"]) == (
        ("success", 2, ["repair: converged after 2 repairs; claims were not judged, so only gaps were repaired"])
        if not last else
        # the repair that was recorded edited it, so its line may say so
        ("partial", 2, ["repair: stopped nothing-left after 2 repairs: still open after its one edit: b"]))


def test_after_two_repairs_nobody_recorded_the_line_claims_no_edit(run):
    """Nobody can say that a gap was `never edited` then, nor that it was."""
    chain = stopped_before_the_update(run, "killed")
    for n in range(2):
        chain.world.write("SKILL.md", f"# demo\nedit {n}, not recorded\n")
        chain.chain.clock.tick()
        chain.test("a|b")
        out = chain.reopen()
        chain.tests = ["a|b"]
        out = chain.record(out["next"], chain.play(out["next"]))
        chain.chain.clock.tick()
    assert (out["next"], out["repair_line"]) == (
        None, "repair: stopped max-rounds after 2 repairs: open, with no edit recorded: a, b")
    assert chain.finish()["printed"]["repair"] == "fix-by-hand"


def test_one_repair_nobody_recorded_is_enough_for_the_line_to_claim_no_edit(run):
    chain = stopped_before_the_update(run, "killed")
    chain.world.write("SKILL.md", "# demo\nan edit, not recorded\n")
    chain.chain.clock.tick()
    chain.test("a|b")
    out = chain.reopen()
    chain.tests, chain.edits = ["a|b", "c"], []  # the second repair is recorded, and leaves a gap no round names
    for code in ("US", "TS", None):
        out = chain.record(out["next"], chain.play(out["next"]))
        assert (out["next"] and out["next"]["code"]) == code
    assert [bool(kept["todo"]) for kept in chain.chain.data()["repair"]["rounds"]] == [False, True]
    assert out["repair_line"] == "repair: stopped max-rounds after 2 repairs: open, with no edit recorded: c"


def test_each_version_nobody_tested_drops_the_repair_of_the_one_before(run):
    chain = stopped_before_the_update(run, "killed")
    for version in ("1.1.0", "1.2.0", "1.3.0"):
        chain.version(version)
        out = chain.reopen()
        assert (out["next"]["code"], "has no finished test yet" in out["repair_line"]) == ("TS", True), version
        assert chain.chain.data()["repair"]["replaced_by"] == f"none of {version}"
        chain.tests = ["a"]
        assert chain.record(out["next"], chain.play(out["next"]))["next"]["code"] == "US"
    assert chain.reopen()["next"]["code"] == "US"  # its own test is the newest of the active version


@STOPPED
def test_the_plain_resume_drops_a_repair_for_a_new_version_too(run, stopped):
    """A test by hand ends the plain offer as before; a version nobody tested does not."""
    chain = stopped_before_the_update(run, stopped)
    chain.version("1.1.0")
    offer = chain.chain.resume()
    assert (offer["resume_at"]["code"], "has no finished test yet" in offer["repair_line"]) == ("TS", True)
    chain.chain.clock.tick()
    chain.test("z")
    assert chain.chain.resume()["why"] == "tested-after"


@STOPPED
def test_a_repair_stays_when_nothing_replaced_its_test(run, stopped, monkeypatch, tmp_path):
    def stays():
        offer = chain.chain.resume("--run-id", chain.chain.data()["run_id"])
        assert (offer["resume_at"]["code"], "repair_line" in offer) == ("US", False)
        out = chain.reopen()
        assert (out["next"]["code"], "repair_line" in out) == ("US", False)
        assert len(chain.chain.data()["repair"]["rounds"]) == 1
        chain.chain.journal.write_bytes(before)

    chain = stopped_before_the_update(run, stopped)
    before = chain.chain.journal.read_bytes()
    stays()
    unfinished = chain.world.forge / "test-report-demo-20261220T115900Z-0a1b2c3d.md"
    unfinished.write_text("---\ntestResult: ''\n---\n", encoding="utf-8")
    stays()
    chain.test("z")
    with monkeypatch.context() as patch:
        patch.setattr(mod, "FINDER", tmp_path / "none.py")
        stays()  # Update Skill's own helper still refuses the ids
    for folder in ((), ("--forge-data-folder", chain.chain.forge), ("--skills-output-folder", chain.chain.skills)):
        out = chain.chain.cli("reopen", "--journal", chain.chain.journal, *folder)  # an earlier SKF's call names none
        assert (out["next"]["code"], "repair_line" in out) == ("US", False)
        chain.chain.journal.write_bytes(before)
    active = chain.world.skills / "demo" / "active"
    active.rename(active.with_name("no-longer-active"))
    stays()


@pytest.mark.parametrize("between", [[], [None], [None, None]], ids=["at-once", "one-no-result", "two-no-results"])
def test_one_newest_test_drops_one_repair_only(run, between):
    """A report dated in the future stays the newest, so the chain would else test for ever and never repair. A test
    without a verdict ends the loop, and the resume after it goes on with the same one."""
    chain = stopped_before_the_update(run, "killed")
    (chain.world.forge / "test-report-demo-20991231T000000Z-0a1b2c3d.md").write_text(
        "---\ntestResult: fail\n---\n", encoding="utf-8")
    out = chain.reopen()
    assert (out["next"]["code"], "repair_line" in out) == ("TS", True)
    chain.tests = [*between, "a"]
    for _ in between:
        assert chain.record(out["next"], chain.play(out["next"]))["next"] is None
        out = chain.reopen()
        assert (out["next"]["code"], "repair_line" in out) == ("TS", False)
    out = chain.record(out["next"], chain.play(out["next"]))
    assert out["next"]["code"] == "US"
    for _ in range(3):
        out = chain.reopen()
        assert (out["next"]["code"], "repair_line" in out) == ("US", False)
        chain.chain.step("US", "halted", reason="the ids are of another test")  # what Update Skill answers


# --- the route of each stop -------------------------------------------------


def test_a_report_dated_in_the_future_is_named_to_the_user(run):
    """#1456's review: Update Skill refused the ids at every resume, for that report, and no offer said so: a script
    that keeps resuming the chain never ended."""
    chain = stopped_before_the_update(run, "killed")
    ahead = chain.world.forge / "test-report-demo-20991231T000000Z-0a1b2c3d.md"
    ahead.write_text("---\ntestResult: fail\n---\n", encoding="utf-8")
    named = ("--run-id", chain.chain.data()["run_id"])
    assert chain.chain.resume(*named)["user_action"] is None  # the first resume tests again
    out = chain.reopen()
    chain.tests, chain.edits = ["a", ""], []
    out = chain.record(out["next"], chain.play(out["next"]))
    assert out["next"]["code"] == "US"
    chain.chain.step("US", "halted", reason="blocked")  # what Update Skill answers
    asks = (f"move {ahead.name} out of the skill's forge folder: it is dated after the chain's last test, so Update Skill "
            "reads that report and refuses this repair")
    before = chain.chain.journal.read_bytes()
    for offer in (chain.chain.resume(*named), chain.chain.resume()):
        assert (offer["kind"], offer["user_action"], offer["route"], offer["resume_at"]["code"]) == (
            "error", asks, f"{asks}, then US TS EX", "US")
    assert chain.chain.journal.read_bytes() == before
    chain.reopen()  # a person who goes on without moving it gets the same answer
    assert "20991231" not in json.dumps({**chain.chain.data(), "repair": None})  # and nothing of it stays in the journal
    assert chain.chain.resume(*named)["user_action"] == asks
    ahead.rename(ahead.with_name("moved-away.md"))
    offer = chain.chain.resume(*named)
    assert (offer["user_action"], offer["route"]) == (None, "resume at US: US TS EX")
    assert chain.go(chain.reopen())["status"] == "success"


def test_a_version_that_lost_its_only_report_names_none_to_move(run):
    chain = stopped_before_the_update(run, "killed")
    chain.version("1.1.0")
    out = chain.reopen()
    chain.tests = ["a"]
    out = chain.record(out["next"], chain.play(out["next"]))
    assert out["next"]["code"] == "US"
    [test] = [kept["test"] for kept in chain.chain.data()["repair"]["rounds"]]
    (chain.world.forge / f"test-report-demo-{test}.md").unlink()  # `none of 1.1.0` is the newest once more
    offer = chain.chain.resume("--run-id", chain.chain.data()["run_id"])
    assert (offer["resume_at"]["code"], offer["user_action"], "repair_line" in offer) == ("US", None, False)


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
        by_hand = f"fix by hand what the last test report still lists ({line})"
        assert shown == {"offer": "repair", "kind": "quality", "repair": "fix-by-hand", "user_action": by_hand,
                         "route": f"{by_hand}, then TS EX", "halted_on": {"index": at, "code": "TS", "reason": "FAIL"},
                         "resume_at": {"index": at, "code": "TS"}, "threshold": None}
        return
    # exactly the halt and the offer of a chain without a loop
    plain, without = route(run, reason, switch="")
    assert {key: without["printed"][key] for key in mod.NEXT_ACTION_KEYS} == shown
    assert without["summary"] == result["summary"]
    assert [entry["inputs"] for entry in (plain.reopen()["next"], chain.reopen()["next"])][0] == (
        {"target": "demo", "flags": ["--from-test-report"]} if reason != "halted" else {"target": "demo"})
    assert plain.chain.data()["steps"] == chain.chain.data()["steps"]


@pytest.mark.parametrize("reason", ["halted", *(reason for reason, step in loop.ROUTES.items() if step == "stop")])
def test_an_offer_that_asks_for_a_person_starts_a_new_loop(run, reason):
    chain, result = route(run, reason)
    assert result["printed"]["user_action"]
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


@pytest.mark.parametrize(("test", "update"), [(None, False), ({"verdict": None, "status": "error"}, False),
                                              ("unreadable", True)], ids=["no-line", "error", "unreadable"])
def test_any_other_resume_goes_on_with_the_same_loop(run, test, update):
    """Nobody went on, so what was repaired still counts, with the repair the resume itself adds."""
    chain = run("a", test, "b", "c")
    if test == "unreadable":
        chain.tests[1] = "a"
    out = chain.start("TS[demo] EX --repair=gaps")
    for _ in range(2):
        out = chain.record(out["next"], chain.play(out["next"]))
    line = chain.play(out["next"])
    if update:
        chain.world.findings(json.loads(line.partition(": ")[2])).unlink()
    assert chain.record(out["next"], line)["next"] is None
    result = chain.finish()
    first = result["journal"]["repair"]["rounds"]
    assert (result["printed"]["user_action"], len(first), result["journal"]["repair"]["stop"]) == (
        None, 1, "unreadable" if update else "halted")
    out = chain.reopen()
    held = chain.chain.data()
    assert (held["repair"]["rounds"][:1], len(held["repair"]["rounds"]), held["repair"]["stop"]) == (first, 1 + update, None)
    assert "loop" not in held["history"][-1]
    assert "line" not in held["repair"]  # it said why the loop stopped, and the loop goes on
    result = chain.go(out)
    assert [code for code, _ in chain.seen].count("US") == 2
    assert (result["journal"]["repair"]["stop"], result["printed"]["repair"]) == ("max-rounds", "fix-by-hand")


def test_a_repair_a_resume_added_stops_like_any_other(run):
    """The resume after `not-repairable` adds an Update Skill run the loop did not choose; its package cannot be read."""
    chain, _ = route(run, "not-repairable")
    out = chain.reopen()
    assert out["next"]["inputs"]["flags"] == ["--from-test-report"]
    result = chain.go(out)
    assert (result["journal"]["repair"]["stop"], result["summary"]["halt_reason"], result["printed"]["repair"]) == (
        "update-unreadable", "FAIL", "fix-by-hand")


@pytest.mark.parametrize("last", ["EX", "TS"])
def test_a_halt_that_is_no_failed_test_keeps_its_own_offer_after_two_repairs(run, last):
    chain = run("a", "b", "" if last == "EX" else None, "")
    out = chain.start("TS[demo] EX --repair=gaps")
    for _ in range(5):
        out = chain.record(out["next"], chain.play(out["next"]))
    if last == "EX":
        chain.chain.step("EX", "halted", reason="locked")
    result = chain.finish()
    assert len(result["journal"]["repair"]["rounds"]) == 2
    assert (result["printed"]["kind"], result["printed"]["user_action"], result["printed"]["route"]) == (
        "error", None, "resume at EX: EX" if last == "EX" else "resume at TS: TS EX")
    assert chain.go(chain.reopen())["status"] == "success"


@pytest.mark.parametrize("how", ["no-line", "error", "unreadable", "not-repairable"])
def test_a_script_that_resumes_for_ever_gets_no_third_repair(run, how):
    """Ten headless resumes, each after a test without a verdict, or after one the loop could not read."""
    between = {"no-line": None, "error": {"verdict": None, "status": "error"}}
    chain = run(*(test for n in range(12) for test in (f"k{n}", *([between[how]] if how in between else []))))
    if how == "not-repairable":
        chain.world.write("metadata.json", json.dumps({"skill_type": "stack", "version": "1.0.0"}))
    out = chain.start("TS[demo] EX --repair=gaps")
    for _ in range(10):
        while out["next"]:
            line = chain.play(out["next"])
            if how == "unreadable" and out["next"]["code"] == "TS":
                chain.world.findings(json.loads(line.partition(": ")[2])).unlink()
            out = chain.record(out["next"], line)
        chain.finish()
        if chain.chain.resume()["user_action"]:
            break  # a headless resume ends here: `user-action-required`
        out = chain.reopen()
    else:
        pytest.fail("the script never reached an offer that asks for a person")
    assert [code for code, _ in chain.seen].count("US") <= 2
    assert chain.chain.resume()["repair"] == "fix-by-hand"


def refuses(chain: Run, line: str):
    """`step` refuses `line`, a TS line of a test the chain has recorded, and writes nothing."""
    before = chain.chain.journal.read_bytes()
    refused = chain.chain.envelope("TS", line, "--forge-data-folder", chain.chain.forge, "--skills-output-folder",
                                   chain.chain.skills, rc=1)
    assert (refused["error"], refused["retry"]) == ("line-of-an-earlier-test", True)
    assert "leave the heredoc empty when it printed none" in refused["message"]
    assert chain.chain.journal.read_bytes() == before


def test_the_line_of_an_earlier_test_is_refused(run):
    """After a repair the Test Skill run printed no line, and the session hands an earlier test's over again: after the
    second repair the first test's too, not only the last one's."""
    chain = run("a", "b", "")
    out, lines = chain.start("TS[demo] EX --repair=gaps"), []
    for _ in range(2):
        lines.append(chain.play(out["next"]))
        out = chain.record(out["next"], lines[-1])
        out = chain.record(out["next"], chain.play(out["next"]))
        assert out["next"]["code"] == "TS"
        for line in lines:
            refuses(chain, line)
    assert len(chain.chain.data()["repair"]["rounds"]) == 2
    assert chain.go(out)["status"] == "success"


def test_only_a_test_of_the_chain_records_its_line():
    """An update may name the report it repaired, which a test outside the chain wrote."""
    report = {"path": "forge-data/demo/1.0.0/test-report-demo-20261220T100001Z-0a1b2c3d.md"}
    for code, recorded in (("TS", True), ("US", False)):
        chain = {"outputs": [{"code": code, **report}]}
        assert mod._has_recorded(chain, "20261220T100001Z-0a1b2c3d") is recorded, code
        assert not mod._has_recorded(chain, "20261220T100002Z-0a1b2c3d")


def test_the_line_of_a_dropped_test_is_refused(run):
    """With the dropped round went the run id, so its line was a new test's, and Update Skill refused its ids on
    every resume after it (#1441's review)."""
    chain = run("a|b")
    out = chain.start("TS[demo] EX --repair=gaps")
    dropped = []
    for keys in ("c|d", "e|f"):
        dropped.append(chain.play(out["next"]))
        assert chain.record(out["next"], dropped[-1])["next"]["code"] == "US"
        chain.chain.clock.tick()
        chain.test("z")
        out = chain.reopen()
        assert (out["next"]["code"], chain.chain.data()["repair"]["rounds"]) == ("TS", [])
        for line in dropped:
            refuses(chain, line)
        chain.tests = [keys]
    # a test without a verdict ends the loop, and the resume after it goes on with the same one
    assert chain.record(out["next"], "")["next"] is None
    out = chain.reopen()
    for line in dropped:
        refuses(chain, line)
    out = chain.record(out["next"], chain.play(out["next"]))
    assert out["next"]["inputs"]["flags"][-1].startswith(f"--only={chain.chain.data()['repair']['rounds'][-1]['test']}:")


@pytest.mark.parametrize("first", ["dropped", "repaired"])
@pytest.mark.parametrize("last", ["INCONCLUSIVE", "FAIL"])
def test_no_earlier_line_is_taken_once_a_person_went_on(run, first, last):
    """#1456's review: the offer that asks for a person starts a new loop, which knew none of the old one's tests. The
    next Test Skill run prints no line, and the session hands over one it sees: also that of the test the loop ended
    with, which no round holds."""
    chain = run("a")
    out = chain.start("TS[demo] EX --repair=gaps")
    lines = [chain.play(out["next"])]
    out = chain.record(out["next"], lines[0])
    if first == "dropped":
        chain.chain.clock.tick()
        chain.test("z")
        out = chain.reopen()
    else:
        out = chain.record(out["next"], chain.play(out["next"]))
    chain.tests = [{"verdict": last, "next_workflow": "update-skill"}]  # a FAIL by the score alone
    lines.append(chain.play(out["next"]))
    assert chain.record(out["next"], lines[1])["next"] is None
    assert chain.finish()["printed"]["user_action"]
    out = chain.reopen()
    assert (out["next"]["code"], chain.chain.data()["repair"]) == ("TS", loop.new_loop())
    for line in lines:
        refuses(chain, line)
    chain.tests, chain.edits = ["b", ""], []
    assert chain.go(out)["status"] == "success"


def test_a_chain_that_made_several_skills_repairs_none(run):
    """A loop works on one skill: the repair is offered, for the skill that failed."""
    def tested(switch: str, keys="a"):
        chain = run(*keys)
        out = chain.start("AN[proj] CS TS EX" + switch)
        for code, line in (("AN", journal.envelope("AN", brief_paths=["aa/skill-brief.yaml", "demo/skill-brief.yaml"])),
                           ("CS", "\n".join(journal.envelope("CS", summary={"skill_name": name})
                                            for name in ("aa", "demo"))),
                           ("TS", None)):
            assert out["next"]["code"] == code
            out = chain.record(out["next"], line or chain.play(out["next"]))
        return chain, out, chain.go(out)

    chain, out, result = tested(" --repair=gaps")
    _, _, without = tested("")
    line = "repair: none, since a repair loop works on one skill and this chain made 2: aa, demo"
    assert (out["repair_line"], result["warnings"], without["warnings"]) == (line, [line], [])
    assert (result["summary"], {key: result["printed"][key] for key in mod.NEXT_ACTION_KEYS}) == (
        without["summary"], {key: without["printed"][key] for key in mod.NEXT_ACTION_KEYS})
    assert result["journal"]["steps"] == without["journal"]["steps"] and "repair" not in result["journal"]
    chain.tests = ["", ""]  # one for each skill
    halted = chain.chain.journal.read_bytes()
    assert chain.go(chain.reopen())["warnings"] == [line]
    # a headless `resume` with no run id sets anew what it left parked, and nothing else
    for parked in (False, True):
        chain.tests = ["", ""]
        chain.chain.journal.parent.mkdir(exist_ok=True)
        chain.chain.journal.write_bytes(halted)
        if parked:
            other = journal.Chain(chain.chain.root, chain.chain.cli, chain.chain.clock)
            other.cli("start", "--run-root", other.run_root, stdin="QS[cognee] TS --split-sessions\n")
            other.journal = max(other.run_root.glob("*/pipeline-journal.json"),
                                key=lambda path: path != chain.chain.journal)
            other.ran("QS")
            chain.reopen("--newest")
        result = chain.go(chain.reopen("--newest"))
        assert (result["status"], result["warnings"][-1]) == ("success", line)
        assert [text.split(":")[0] for text in result["warnings"]] == ["resume_took_newest"] * parked + ["repair"]
    _, out, result = tested(" --repair=gaps", ["", ""])  # tests that passed need no repair, and the loop says so
    assert (result["status"], result["warnings"]) == ("success", [out["repair_line"]])
    assert out["repair_line"].startswith("repair: converged after 0 repairs")
    _, _, result = tested(" --repair=gaps", ["", "a"])  # the first one's line goes when the second fails
    assert (result["status"], result["warnings"]) == ("partial", [line])
    assert result["printed"]["route"] == "US demo --from-test-report, then TS[demo] EX"


@pytest.mark.parametrize("second,reason", [
    ({"verdict": "INCONCLUSIVE", "next_workflow": "update-skill"}, "INCONCLUSIVE"),
    ({"verdict": "pass-with-drift"}, "pass-with-drift"),
    (None, "no-result"), ("aborted", "the session ended"), ("", "locked")],
    ids=["inconclusive", "drift", "no-line", "no-step", "passed"])
def test_a_test_with_no_pass_takes_the_line_of_an_earlier_skill_away(run, second, reason):
    """`converged` says that the last test found no blocking gap, and a test without a verdict leaves no line. The export
    of a chain whose tests all passed keeps it, whatever it ends with."""
    chain = run("", second)
    out = chain.start("AN[proj] CS TS EX --repair=gaps")
    out = chain.record(out["next"], journal.envelope("AN", brief_paths=["aa/skill-brief.yaml", "demo/skill-brief.yaml"]))
    out = chain.record(out["next"], "\n".join(journal.envelope("CS", summary={"skill_name": name})
                                              for name in ("aa", "demo")))
    out = chain.record(out["next"], chain.play(out["next"]))
    assert out["repair_line"].startswith("repair: converged") and out["next"]["target"] == "demo"
    given = ["--halt-reason", reason] if second == "aborted" else []
    if not given:
        out = chain.record(out["next"], chain.play(out["next"]))
    if second == "":
        chain.chain.step("EX", "halted", reason=reason)
    printed = chain.chain.finish(*given)
    record = json.loads((chain.chain.sidecar / "pipeline-result-latest.json").read_text(encoding="utf-8"))
    assert (record["status"], record["summary"]["halt_reason"]) == ("partial", reason)
    assert [text.split(" after")[0] for text in record["warnings"]] == ["repair: converged"] * (second == "")
    assert printed["warnings"] == record["warnings"] if "warnings" in printed else record["warnings"] == []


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
    out = chain.start("maintain demo")
    for code in ("AS", "US"):
        assert out["next"]["code"] == code
        out = chain.record(out["next"], chain.play(out["next"]))
    held = chain.chain.data()
    assert "repair" not in held and [step["status"] for step in held["steps"]] == ["completed"] * 2 + ["pending"] * 2
    old = {key: value for key, value in held.items() if key != "warnings"}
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
    chain = stopped_before_the_update(run, "killed")
    chain.chain.journal.write_text(json.dumps({**chain.chain.data(), "repair": value}), encoding="utf-8")
    chain.test("z")
    out = chain.reopen()
    assert (out["next"]["code"], "repair_line" in out) == ("US", False)  # no round to drop: Update Skill refuses the ids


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
    out = journal._run(*journal._from_file(calls["start"], values, "TS[demo] EX --repair=gaps\n", tmp_path / "input"))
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


COMPACTION = (
    "**After a context compaction,** in a chain with a repair loop or one that made several skills, take the next step",
    "run On Activation step 5's `resume` call with `--run-id \"<run_id>\"`, the run id in the `journal` path "
    "(`skf-forger-<run_id>`); it only reads", "On an offer whose `kind` is `interrupted`, the chain is still running: "
    "run Resume's `reopen` call below on this `journal`", "On a `handoff` offer, it is parked for a new session: go to "
    "step 7 with the `handoff` the offer holds", "On any other offer it stopped: go to step 5, whose result holds the offer's `route` and `user_action`",
    "So does `status` `none`, unless its `message` says that the run ended with a pipeline result: then go to step 6")


def after_compaction(chain: Run) -> tuple[str, dict | None, dict | None]:
    """What a session does after a compaction, by pipeline-mode.md's calls: where it goes, the offer it read and the
    answer of the call it made, if any."""
    text = journal._read(journal.PIPELINE_MODE)
    sentence = text[text.index("**After a context compaction,**"):].split("\n", 1)[0]
    for clause in COMPACTION:
        assert clause in sentence, clause
    [call] = re.findall(r"^\s*(uv run \"\{skill-root\}/scripts/pipeline-journal\.py\" resume .+)$",
                        journal._journal_step_of_activation(), re.M)
    values = {"{project-root}": str(chain.chain.root), "{sidecar_path}": str(chain.chain.sidecar),
              "{forge_data_folder}": str(chain.chain.forge), "{skills_output_folder}": str(chain.chain.skills),
              "<journal>": str(chain.chain.journal), "{pipeline_sessions}": chain.sessions}
    run_id = chain.chain.journal.parent.name.removeprefix("skf-forger-")
    held = chain.chain.journal.read_bytes() if chain.chain.journal.is_file() else None
    offer = chain.chain.cli(*journal._argv(call, values), "--run-id", run_id)
    assert (chain.chain.journal.read_bytes() if chain.chain.journal.is_file() else None) == held  # it only reads
    calls = journal._pipeline_mode_calls()
    chain.chain.clock.tick()
    if offer["status"] == "offer" and offer["kind"] == "interrupted":
        return "reopen", offer, chain.chain.cli(*journal._argv(calls["reopen"], values))
    if offer["status"] == "offer" and offer["kind"] == "handoff":
        return "step 7", offer, None
    if offer["status"] == "none" and "ended with the pipeline result" in offer["message"]:
        return "step 6", offer, None
    return "step 5", offer, chain.chain.cli(*journal._argv(calls["finish"], values), stdin="")


def stopped(run, tests, invocation="TS[demo] EX --repair=gaps", first=None) -> tuple[Run, bytes]:
    """A chain whose last recorded step stopped it: the result is not written yet."""
    chain = run(*tests)
    out = chain.start(invocation)
    if first:
        out = chain.record(out["next"], first)
    while out["next"]:
        out = chain.record(out["next"], chain.play(out["next"]))
    return chain, chain.chain.journal.read_bytes()


@pytest.mark.parametrize(("case", "tests", "repairs"), [("nothing-left", ["?a"], 0), ("two-repairs", ["a", "b", "c"], 2)])
def test_after_a_compaction_a_chain_the_loop_stopped_writes_its_result(run, case, tests, repairs):
    """The reviewer's s11 and s1 A: a reopen here would start a new loop and repair again, with nobody asked."""
    chain, before = stopped(run, tests)
    where, offer, result = after_compaction(chain)
    assert where == "step 5"
    assert (result["pipeline_status"], result["halt_reason"], result["repair"]) == (
        "partial" if repairs else "failed", "FAIL", "fix-by-hand")
    assert (result["route"], result["user_action"]) == (offer["route"], offer["user_action"])
    assert result["user_action"].startswith("fix by hand what the last test report still lists (repair: stopped")
    assert chain.chain.journal.read_bytes() == before  # nothing reopened, no repair added
    assert [code for code, _ in chain.seen].count("US") == repairs


def test_after_a_compaction_a_critical_audit_waits_for_its_review(run):
    """The reviewer's s4 I: a reopen would pass the drift review and run Update Skill at once."""
    critical = journal.envelope("AS", skill_name="demo", drift_score="CRITICAL", upstream_moved=True,
                                upstream_ref="v2", next_workflow="update-skill")
    chain, before = stopped(run, [], "maintain demo --repair=gaps", first=critical)
    where, offer, result = after_compaction(chain)
    assert where == "step 5"
    assert (result["halt_reason"], result["repair"], result["user_action"]) == (
        "CRITICAL", "review-drift-report", "review the drift report")
    assert (result["route"], result["user_action"]) == (offer["route"], offer["user_action"])
    assert chain.chain.journal.read_bytes() == before and [code for code, _ in chain.seen] == ["AS"]


def test_after_a_compaction_a_chain_at_its_end_writes_its_result(run):
    """Every step is done and step 5 has not run: the journal offers nothing, and step 5 writes the success."""
    chain, before = stopped(run, ["a", ""])
    where, offer, result = after_compaction(chain)
    assert where == "step 5"
    assert (offer["why"], result["pipeline_status"]) == ("nothing-to-resume", "success")
    assert [code for code, _ in chain.seen] == ["TS", "US", "TS", "EX"]


def test_after_a_compaction_a_finished_chain_keeps_its_result(run):
    """The reviewer's s10 K2: the reopen of a chain that ended fails, and that failure was written over a success."""
    chain = run("")
    assert chain.go(chain.start("TS[demo] EX --repair=gaps"))["status"] == "success"
    latest = chain.chain.sidecar / "pipeline-result-latest.json"
    before = latest.read_bytes()
    assert not chain.chain.journal.exists()
    assert after_compaction(chain)[0] == "step 6"
    assert latest.read_bytes() == before


def test_after_a_compaction_a_chain_that_made_several_skills_goes_on_with_each(run):
    """The reviewer's s1 B: reopen wrote the first name into TS, and only that skill was tested."""
    chain = run("a")
    out = chain.start("AN[proj] CS TS EX --repair=gaps")
    out = chain.record(out["next"], journal.envelope("AN", brief_paths=["aa/skill-brief.yaml", "demo/skill-brief.yaml"]))
    out = chain.record(out["next"], "\n".join(journal.envelope("CS", summary={"skill_name": name}) for name in ("aa", "demo")))
    for name, left in (("aa", ["TS", "TS", "EX"]), ("demo", ["TS", "EX"])):
        where, _, reopened = after_compaction(chain)
        assert (where, reopened["next"]) == ("reopen", out["next"])  # the next entry the last step printed
        assert (out["next"]["inputs"]["target"], [step["code"] for step in reopened["run"]]) == (name, left)
        out = chain.record(out["next"], journal.envelope("TS", skill_name=name, verdict="PASS", next_workflow="export-skill"))
    assert after_compaction(chain)[2]["next"]["inputs"] == {"skill_name": ["aa", "demo"]}


def test_the_handoff_an_offer_gives_is_of_the_step_a_new_session_starts_on(run):
    """A chain parked before a repair that a newer test replaced goes on at TS, and the line says so."""
    chain = stopped_before_the_update(run, "parked")
    run_id = chain.chain.data()["run_id"]
    assert chain.chain.resume("--run-id", run_id)["handoff"]["remaining"] == ["US", "TS", "EX"]
    chain.test("z")
    given = chain.chain.resume("--run-id", run_id)["handoff"]
    assert (given["resume_at"], given["remaining"]) == ({"index": 0, "code": "TS"}, ["TS", "EX"])
    assert json.loads(given["line"].partition(": ")[2]) == {
        "status": "handoff", "run_id": run_id, "resume_at": "TS", "remaining": ["TS", "EX"], "prompt": given["prompt"]}
    assert given["prompt"] == f"/skf-forger resume {run_id} --headless"


@pytest.mark.parametrize("switch", ["", " --repair=gaps"], ids=["no-loop", "loop"])
def test_only_a_parked_chain_with_a_loop_gives_its_handoff_again(run, switch):
    chain = run("", sessions="split")
    out = chain.start("TS[demo] EX --split-sessions" + switch)
    named = ("--run-id", chain.chain.data()["run_id"])
    assert "handoff" not in chain.chain.resume(*named)  # cut off, not parked
    chain.record(out["next"], chain.play(out["next"]))
    assert ("handoff" in chain.chain.resume(*named), "handoff" in chain.chain.resume()) == (bool(switch),) * 2


@pytest.mark.parametrize("sessions", ["single", "split"])
def test_after_a_compaction_a_running_chain_goes_on_from_the_journal(run, sessions):
    """The chain is running: `reopen` gives the step the journal is at, repair included, and changes no step. Parked
    for a new session, it ends this one at step 7 and touches nothing."""
    def step(entry: dict) -> dict:  # `reopen` writes the skill into the step it starts on
        return {**entry, "target": None, "inputs": entry["inputs"].get("flags")}

    def plan(data: dict) -> tuple:
        return data["repair"], data["status"], [(s["code"], s["status"], s["flags"]) for s in data["steps"]]

    switch = " --split-sessions" if sessions == "split" else ""
    chain = run("a", "b", "", sessions=sessions)
    out, codes, places = chain.start("TS[demo] EX --repair=gaps" + switch), [], []
    while out["next"]:
        before = chain.chain.data()
        where, offer, again = after_compaction(chain)
        places.append(where)
        if where == "step 7":
            assert out["boundary"] == "handoff" and chain.chain.data() == before
            assert offer["handoff"] == out["handoff"]  # step d's own: `line`, `prompt`, `remaining` and `resume_at`
            assert offer["handoff"]["line"].startswith("SKF_PIPELINE_HANDOFF_JSON: {")
            out = chain.resume()  # the new session
            continue
        assert (where, step(again["next"]), "repair_line" in again) == ("reopen", step(out["next"]), False)
        assert plan(chain.chain.data()) == plan(before)
        codes.append(out["next"]["code"])
        out = chain.record(out["next"], chain.play(out["next"]))
    assert codes == ["TS", "US", "TS", "US", "TS", "EX"]
    assert places == (["reopen"] * 6 if sessions == "single" else ["reopen", "step 7"] * 5 + ["reopen"])


def test_the_loops_line_stands_beside_the_warnings_of_its_steps(tmp_path, cli, clock):
    """Both tests of the loop and its update warn: each once, before the line that says why the loop is over."""
    warned = []
    for texts in ((), ("the judge did not run",)):
        chain = Run(tmp_path / str(len(texts)), cli, clock, tests=["search", ""])
        out = chain.start()
        while out["next"]:
            entry = out["next"]
            code, line = chain.play(entry).split(": ", 1)
            fields = json.loads(line)
            held = fields["skf_update"] if entry["code"] == "US" else fields
            held["warnings"] = list(texts)
            out = chain.record(entry, f"{code}: {json.dumps(fields)}")
        result = chain.chain.finish()
        warned.append((result["pipeline_status"], [code for code, _ in chain.seen], result["warnings"]))
    (plain_status, plain_steps, [line]), (status, steps, warnings) = warned
    assert (status, steps) == (plain_status, plain_steps) and steps.count("TS") == 2 and "US" in steps
    assert line.startswith("repair: converged") and warnings.count(line) == 1
    assert [w for w in warnings if w != line] == [
        f"{code}[demo]: the judge did not run" for code in dict.fromkeys(steps)]


def test_the_documents_say_what_the_loop_does():
    contracts = journal._read(journal.CONTRACTS)
    section = journal._section(contracts, "## Repair Loop")
    rows = [re.findall(r"`([a-z-]+)`", row[0]) for row in journal._table(section)]
    for route_of, reasons in zip(("go-on", "stop", "halt-as-today"), rows, strict=True):
        assert set(reasons) == {reason for reason, step in loop.ROUTES.items() if step == route_of}
    for token in ("never says that the skill is right", "judges no claim", "repairs none", "`user_action` quotes the line",
                  "A dropped repair that changed nothing does not count", "the repair counts, since it may have run",
                  "Nobody recorded which gaps it edited, so the next repair may take them again",
                  "its `user_action` names that report",
                  "gets no third repair", "but a `FAIL` after the second repair has `fix-by-hand` |"):
        assert token in section, token
    for token in ("refuses the TS line of a test whose report `outputs` lists",
                  "the `repair:` line of a chain that made several skills (Repair Loop, below), for the pipeline result",
                  "once a resume dropped a repair: the run id of the test that replaced its own, or `none of <version>`",
                  "TS for a repair dropped at the boundary, the step the chain goes on at"):
        assert token in contracts, token
    mode = journal._read(journal.PIPELINE_MODE)
    for token in ("`repair_line`", "say `repair_refused` when it is set", "that leaves no `next` entry",
                  "`--no-health-check`", "a US that completed with a `repair_line` and no `next` entry",
                  "A US that halted keeps its own reason", "null when the chain stops or ends"):
        assert token in mode, token
    [bullet] = [part for part in journal._read(journal.REPO / "docs" / "workflows.md").split("\n- ")
                if part.startswith("**Repairs after a failed test")]
    for token in ("--repair=gaps --headless --split-sessions", "at most twice", "judges no claim",
                  "two more Update Skill runs and two more Test Skill runs", "not that the skill is right",
                  "`user-action-required` with that line", "QS or SS comes before TS", "a new count starts",
                  "Write a single test as `TS[<name>] EX --repair=gaps`", "gets no third one", "It keeps its own reason",
                  "as `AN[<path>] CS TS EX` can", "Export Skill leaves the line of the test that passed",
                  "Not tried: a large skill, a second repair, a gap that needs a person"):
        assert token in bullet, token
    assert "recommend" not in bullet
