#!/usr/bin/env python3
"""Tests for skills/skf-forger/scripts/repair-loop.py, the stop rule of Ferris's repair loop.

  - each line of the two tables in its docstring, with the verdict decided by pipeline-gate.py as the journal does
  - each stop line, word for word; none holds a path
  - each reason the script can give leaves one route, so the saved reason alone says which
  - the 21 recorded chains the design replayed (keys and verdicts only) stop where it says
  - generated loops, with a random Test Skill and a random Update Skill: each ends, makes at most two repairs, edits
    no key twice, starts no test on an unchanged package and stops no PASS
  - no call changes a byte on disk, in any of these
  - the blocking gaps are the ones hard-gate.py counts, and a findings file it would refuse ends the loop
  - the package hash: one value on every platform, what it sees and what it leaves out
"""

from __future__ import annotations

import ast
import importlib.util
import json
import os
import random
import re
import shutil
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SKILLS = REPO / "skills"


def load(name: str, path: str):
    spec = importlib.util.spec_from_file_location(name, SKILLS / path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


loop = load("skf_repair_loop", "skf-forger/scripts/repair-loop.py")
gate = load("skf_pipeline_gate_for_loop", "skf-forger/scripts/pipeline-gate.py")
ledger = load("skf_gap_ledger_for_loop", "skf-test-skill/scripts/gap-ledger.py")
hard_gate = load("skf_hard_gate_for_loop", "skf-test-skill/scripts/hard-gate.py")
parser = load("skf_parse_gaps_for_loop", "bmod-skf/scripts/skf-parse-gaps.py")

UNSETTLED = "No source settled it: edit SKILL.md:12."
# The step each reason leaves, as the review of the rule settled it. A PASS goes on whatever the reason.
ROUTES = {"halted": "halt-as-today", "unreadable": "halt-as-today", "not-repairable": "halt-as-today",
          "score": "stop", "nothing-left": "stop", "max-rounds": "stop", "update-unreadable": "stop",
          "no-change": "stop", "needs-person": "stop", "converged": "go-on"}


def gap(name: str | None = "search", category="signature-mismatch", severity="High", stage="coverage-check", **more):
    """A findings record. A name that starts with `?` is a split-body gap no source settled, as CHAINS marks them."""
    record = {"severity": severity, "category": category, "title": f"Gap: {name}", "stage": stage,
              "source": "SKILL.md:3", "remediation": "Write what the source declares.", "export": name}
    if name and name.startswith("?"):
        record.update(category="split-body-mismatch", remediation=UNSETTLED, export=name[1:])
    return {**record, **more}


class World:
    """One skill on disk, its tests and its updates."""

    def __init__(self, root: Path, name="demo", version="1.0.0", folder="1.0.0"):
        self.root, self.name, self.version = root, name, version
        self.skills, self.data = root / "skills", root / "forge-data"
        self.package = self.skills / name / folder / name
        self.forge = self.data / name / folder
        (self.package / "references").mkdir(parents=True)
        self.forge.mkdir(parents=True)
        self.write("SKILL.md", "# demo\n")
        self.write("metadata.json", json.dumps({"skill_type": "single", "version": version}))
        self.map([{"export_name": "search"}])
        self.runs = 0
        self.repair = loop.new_loop()

    def write(self, file: str, text: str):
        (self.package / file).write_bytes(text.encode("utf-8"))

    def map(self, entries):
        (self.forge / "provenance-map.json").write_text(json.dumps({"entries": entries}), encoding="utf-8")

    def findings(self, envelope) -> Path:
        return self.forge / f"test-findings-{envelope['run_id']}.json"

    def tested(self, gaps=(), verdict=None, **fields) -> dict:
        """The envelope of a finished test, whose findings are on disk: blocked with a blocking gap, else a PASS."""
        self.runs += 1
        run = f"20261220T10{self.runs:04d}Z-0a1b2c3d"
        records = [{"id": f"GAP-{n:03d}", **g} for n, g in enumerate(gaps, 1)]
        blocked = any(ledger.is_blocking(r) for r in records)
        verdict = verdict or ("FAIL" if blocked else "PASS")
        report = self.forge / f"test-report-{self.name}-{run}.md"
        envelope = {"status": "error" if blocked else "success", "skill_name": self.name, "verdict": verdict,
                    "score": None, "threshold": None, "report_path": str(report),
                    "next_workflow": {"PASS": "export-skill", "FAIL": "update-skill"}.get(verdict), "run_id": run,
                    "halt_reason": "hard-gate-blocked" if blocked else None, **fields}
        self.findings(envelope).write_text(json.dumps(
            {"schema_version": 1, "run_id": run, "stages": ["coverage-check"], "records": records},
            ensure_ascii=False), encoding="utf-8")
        return envelope

    def call(self, function, *args) -> dict:
        """The step `function` returns. It leaves each file on disk as it was."""
        def files():
            return {path: path.read_bytes() if path.is_file() else None for path in self.root.rglob("*")}

        before = files()
        step, self.repair = function(self.repair, *args)
        assert files() == before
        return step

    def after_test(self, envelope) -> dict:
        line = "" if envelope is None else f"SKF_TEST_RESULT_JSON: {json.dumps(envelope)}"
        return self.call(loop.after_test, envelope, gate.gate("TS", line), self.skills)

    def after_update(self, edit: str | None = "edited", status="completed", **fields) -> dict:
        if edit is not None:
            self.write("SKILL.md", f"# demo\n{edit}\n")
        envelope = {"skf_update": {"status": "success", "skill_name": self.name, "version": self.version, **fields}}
        return self.call(loop.after_update, envelope, status, self.data, self.skills)


@pytest.fixture
def world(tmp_path):
    return World(tmp_path)


def drive(world: World, tests: list) -> dict:
    """Run a loop over `tests`, one gap list each, with an edit in between. The step it ended on."""
    for number, gaps in enumerate(tests):
        step = world.after_test(world.tested(gaps))
        if step["next"] != "repair":
            return step
        step = world.after_update(f"edit {number}")
        if step["next"] != "test":
            return step
    raise AssertionError("the tests ran out before the loop ended")


# --- after a test -----------------------------------------------------------


@pytest.mark.parametrize("envelope", [
    {"verdict": "INCONCLUSIVE"}, {"verdict": "pass-with-drift"}, {"verdict": None, "status": "error"},
    {"verdict": "PASS", "status": "error", "halt_reason": "write-failed"},
    {"verdict": "PASS", "next_workflow": None}, None])
def test_a_run_with_no_settled_verdict_halts_as_today_and_ends_the_loop(world, envelope):
    step = world.after_test(envelope and {**world.tested(), **envelope})
    assert (step["next"], step["reason"], step["line"]) == ("halt-as-today", "halted", None)
    assert world.repair == {"rounds": [], "stop": "halted"}
    # the loop is over: a later test or update of the chain goes as it does without one
    assert world.after_test(world.tested([gap()]))["next"] == "halt-as-today"
    assert world.after_test(world.tested())["next"] == world.after_update()["next"] == "go-on"
    assert world.repair == {"rounds": [], "stop": "halted"}


def test_a_loop_that_is_over_stays_over(world):
    """A later FAIL halts as in a chain without a loop, also where the saved reason has another route."""
    for reason in ROUTES:
        world.repair = over = {"rounds": [], "stop": reason}
        step = world.after_test(world.tested([gap()]))
        assert step == {"next": "halt-as-today", "reason": None, "gaps": [], "keys": [], "line": None}, reason
        assert world.after_test(world.tested())["next"] == world.after_update()["next"] == "go-on"
        assert world.repair == over


def test_a_repair_takes_the_gaps_the_loop_edits_and_records_the_round(world):
    envelope = world.tested([gap("low", severity="Medium"), gap("search"), gap("?delete_data"),
                             gap("search", "structural", "Critical"), gap("delete_data")])
    before = json.dumps(world.repair)
    old = world.repair
    step = world.after_test(envelope)
    assert step == {"next": "repair", "reason": None, "gaps": ["GAP-002", "GAP-004"], "keys": ["export:search"],
                    "line": "Repair 1 of at most 2: 4 blocking gaps. Update Skill takes 2; 2 are for a person."}
    assert json.dumps(old) == before  # the journal writes the new object: the old one is left alone
    entries = loop.map_entries(world.forge)
    assert world.repair == {"stop": None, "rounds": [{
        "test": envelope["run_id"], "verdict": "FAIL", "package": loop.package_hash(world.package, entries),
        "open": ["export:search", "export:delete_data"], "person": {"export:delete_data": "no source settled it"},
        "todo": ["export:search"]}]}
    assert json.loads(json.dumps(world.repair)) == world.repair


@pytest.mark.parametrize(("names", "line"), [
    (["é"], "Repair 1 of at most 2: 1 blocking gap. Update Skill takes 1."),
    (["a", "b", "?c"], "Repair 1 of at most 2: 3 blocking gaps. Update Skill takes 2; 1 is for a person.")])
def test_the_line_of_a_repair(world, names, line):
    step = world.after_test(world.tested([gap(name) for name in names]))
    assert (step["line"], step["keys"]) == (line, [f"export:{name}" for name in names if name[0] != "?"])


@pytest.mark.parametrize(("change", "why"), [
    (lambda w: w.write("metadata.json", '{"skill_type": "stack"}'), "repairs no stack skill"),
    (lambda w: (w.forge / "provenance-map.json").unlink(), "can read no provenance map of this version"),
    (lambda w: w.map(None), "can read no provenance map of this version")])
def test_a_skill_update_skill_cannot_repair_stops_before_any_repair(world, change, why):
    change(world)
    step = world.after_test(world.tested([gap("search"), gap("?add")]))
    assert (step["next"], step["reason"], step["gaps"]) == ("halt-as-today", "not-repairable", [])
    assert step["line"] == f"repair: stopped not-repairable after 0 repairs: Update Skill {why}; open: search, add"
    assert world.repair == {"rounds": [], "stop": "not-repairable"}


def test_the_flat_provenance_map_of_an_older_skill_counts(world):
    shutil.move(world.forge / "provenance-map.json", world.forge.parent / "provenance-map.json")
    assert world.after_test(world.tested([gap()]))["next"] == "repair"
    assert world.after_update(None)["reason"] == "no-change"


def test_what_goes_to_a_person(world):
    """Section 2 of the design: the kinds the loop edits, less what no source settled and a method's signature."""
    entries = [{"export_name": "App.update"}, {"export_name": "run", "reexported_as": "ns.run"}, "not an entry"]
    for category in ledger.CATEGORIES:
        edited = category in ("signature-mismatch", "fabricated-signature", "split-body-mismatch", "structural")
        why = None if edited else "the loop repairs no gap of its kind"
        assert loop.for_person(gap("search", category), entries) == why, category
        assert not edited or category in parser.CHANGE_CATEGORIES  # Update Skill has a repair for each
    for name in ("App.update", "ns.run", "Owner.run", "run", ".run", "Owner.", " Owner.run "):
        method = parser.method_form([e for e in entries if isinstance(e, dict)], name)
        assert (loop.for_person(gap(name), entries) == "a method's signature") == method, name
        assert loop.for_person(gap(name, "structural"), entries) is None
    branches = (SKILLS / "skf-test-skill/references/coverage-check-branches.md").read_text(encoding="utf-8")
    quoted = re.findall(r'"(No source settled it)"', branches)  # the words Test Skill is told to open with
    assert quoted and all(loop.UNSETTLED.search(words) for words in quoted)
    for words in ("no source settles", "NO SOURCE SETTLED it", "no\nsource  settled it"):
        assert loop.for_person(gap("a", remediation=f"Edit it: {words}."), entries) == "no source settled it"
    assert loop.for_person(gap("a", remediation="The source settles it."), entries) is None


def test_a_key_is_the_export_or_the_title_without_digits():
    assert loop.gap_key(gap(" App  update2 ")) == "export:App update2"
    one, two = (gap(None, title=f"Fence at SKILL.md:{at} is open") for at in ("12 ", 140))
    assert loop.gap_key(one) == loop.gap_key(two) == "Fence at SKILL.md: is open"
    assert loop.gap_key(gap("  ", title="Gap 7")) == "Gap"


# --- the stop lines ---------------------------------------------------------


@pytest.mark.parametrize(("tests", "step", "line"), [
    ([[]], "go-on", "converged after 0 repairs: the test found no blocking gap; claims were not judged"),
    ([["search"], []], "go-on", "converged after 1 repair; claims were not judged, so only gaps were repaired"),
    ([["search"], ["search"]], "stop", "stopped nothing-left after 1 repair: still open after its one edit: search"),
    ([["?tessl eval cancel"]], "stop",
     "stopped nothing-left after 0 repairs: for a person: tessl eval cancel (no source settled it)"),
    ([["a"], ["b"], ["mount", "useArgs"]], "stop",
     "stopped max-rounds after 2 repairs: open and never edited: mount, useArgs"),
    ([["a"], ["b"], ["mount", "b", "?add", "A.run"]], "stop",
     "stopped max-rounds after 2 repairs: open and never edited: mount; still open after its one edit: b; for a "
     "person: add (no source settled it), A.run (a method's signature)"),
    ([["search", "?delete_data"]], "stop", "stopped needs-person after 1 repair: for a person: delete_data (no source "
                                           "settled it); the edited text is not tested yet"),
    ([["search"], ["search", "add"]], "stop", "stopped needs-person after 2 repairs: still open after its one edit: "
                                              "search; the edited text is not tested yet")])
def test_the_line_of_each_stop(world, tests, step, line):
    last = drive(world, [[gap(name) for name in names] for names in tests])
    assert (last["next"], last["line"]) == (step, f"repair: {line}")
    assert world.repair["stop"] == last["reason"] == line.split(" after")[0].removeprefix("stopped ")


@pytest.mark.parametrize(("score", "threshold", "text"), [
    (29.46, 90, "29.46 is under 90 and no blocking gap says what to change"),
    (90, 90, "the test failed and no blocking gap says what to change"),  # a cap failed it
    (None, None, "the test failed and no blocking gap says what to change")])
def test_a_fail_by_score_has_nothing_to_repair(world, score, threshold, text):
    step = world.after_test(world.tested([gap(severity="Medium")], "FAIL", score=score, threshold=threshold))
    assert (step["next"], step["line"]) == ("stop", f"repair: stopped score after 0 repairs: {text}")


def test_a_line_shows_no_path_and_no_more_than_ten_names(world):
    paths = [gap("./button"), gap("C:\\lib"), gap(None, title="Broken: /home/me/SKILL.md:3"),
             gap(None, title="Open fence")]
    world.after_test(world.tested(paths))
    assert world.after_update(None)["line"].endswith("after 1 repair: Update Skill changed nothing; open: unnamed gaps")
    world.repair = loop.new_loop()
    world.after_test(world.tested([*paths, *(gap(f"name{n}") for n in range(12))]))
    names = ", ".join(f"name{n}" for n in range(10))
    assert world.after_update(None)["line"].endswith(f"; open: {names} and 6 more")


# --- one route per reason ---------------------------------------------------


def endings(world: World):
    """Each way a loop ends, as (whether the last test passed, the last step)."""
    def test(gaps=(), damage=None, **fields):
        envelope = {**world.tested(gaps), **fields}
        if damage:
            damage(world.findings(envelope))
        return envelope["verdict"] == "PASS", world.after_test(envelope)

    yield test(verdict="INCONCLUSIVE")
    yield test([gap()], Path.unlink)
    yield test([], Path.unlink)
    yield test()
    yield test(verdict="FAIL", next_workflow="update-skill")
    yield test([gap("?add")])
    for after, edit, fields in (([gap()], None, {}), ([gap()], "a", {"version": "9.9.9"}),
                                ([gap(), gap("?add")], "b", {})):
        assert test(after)[1]["next"] == "repair"
        yield False, world.after_update(edit, **fields)
    yield False, drive(world, [[gap(name)] for name in "abc"])
    world.repair = loop.new_loop()
    world.write("metadata.json", '{"skill_type": "stack"}')
    yield test([gap()])
    world.write("metadata.json", "{}")
    (world.package / "SKILL.md").unlink()
    yield test([gap()])


def written_reasons() -> set:
    """Each reason repair-loop.py writes down: what it gives _end, _unreadable and _step, and what it saves as `stop`.

    A reason comes into the two endings as a constant, or as a choice of constants, so none can hide from this.
    """
    tree = ast.parse(Path(loop.__file__).read_text(encoding="utf-8"))
    reasons = set()

    def read(node, strict):
        for choice in (node.body, node.orelse) if isinstance(node, ast.IfExp) else (node,):
            assert isinstance(choice, ast.Constant) or not strict, f"line {choice.lineno}: a reason that is no constant"
            if isinstance(choice, ast.Constant) and choice.value is not None:
                reasons.add(choice.value)

    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and getattr(node.func, "id", "") in ("_end", "_unreadable", "_step"):
            given = [*node.args[1:2], *(word.value for word in node.keywords if word.arg == "reason")]
            for value in given:
                read(value, strict=node.func.id != "_step")
        if isinstance(node, ast.Dict):
            for key, value in zip(node.keys, node.values):
                if isinstance(key, ast.Constant) and key.value == "stop":
                    read(value, strict=False)
    return reasons


def test_each_reason_leaves_one_route(world):
    """`finish` and `resume` see the saved reason alone, so no reason may stand for two routes."""
    seen = set()
    for passed, step in endings(world):
        assert world.repair["stop"] == step["reason"]
        assert step["next"] == ("go-on" if passed else ROUTES[step["reason"]]), step
        seen.add(step["reason"])
        world.repair = loop.new_loop()
    # each reason the code holds was reached above, and has its route in the script and in its docstring
    assert seen == written_reasons() == set(ROUTES)
    assert loop.ROUTES == ROUTES
    table = re.findall(r" (go-on|stop|halt-as-today|as the verdict) +([a-z-]+)$", loop.__doc__, re.MULTILINE)
    assert {reason for _, reason in table} == set(ROUTES)
    assert all(step in (ROUTES[reason], "as the verdict") for step, reason in table)
    prose = " ".join(loop.__doc__.split("The reason alone says the route", 1)[1].split("`line` says", 1)[0].split())
    today, by_hand = re.fullmatch(r".*? After (.*?) the chain has the halt and the route of .*?After (.*?) it has the "
                                  r"fix-by-hand offer.*", prose).groups()
    for text, route in ((today, "halt-as-today"), (by_hand, "stop")):
        assert set(re.findall(r"`([a-z-]+)`", text)) == {reason for reason in ROUTES if ROUTES[reason] == route}


# --- after an update --------------------------------------------------------


@pytest.mark.parametrize(("version", "folder"), [("1.0.0+build.5", "1.0.0"), ("1.0.0-rc.2+build.456", "1.0.0-rc.2")])
def test_a_version_with_build_metadata_is_read_in_its_folder(tmp_path, version, folder):
    """Update Skill's envelope holds the version of metadata.json, and a folder leaves its build metadata out."""
    world = World(tmp_path, version=version, folder=folder)
    assert drive(world, [[gap("a")], [gap("b")], []])["reason"] == "converged"
    assert len(world.repair["rounds"]) == 2
    world.repair = loop.new_loop()
    world.after_test(world.tested([gap()]))
    assert world.after_update(None)["reason"] == "no-change"


def test_after_an_update(world):
    assert world.after_update()["next"] == "go-on"  # a US step before the chain's test
    world.after_test(world.tested([gap()]))
    open_loop = world.repair
    assert world.after_update(status="halted")["next"] == "halt-as-today"
    assert world.repair == open_loop  # a resume runs the step again, and goes on with the round
    assert world.after_update("edited again") == {"next": "test", "reason": None, "gaps": [], "keys": [], "line": None}
    assert world.repair == open_loop
    assert world.after_test(world.tested())["reason"] == "converged"
    assert world.after_update()["next"] == "go-on"  # a US step after it


@pytest.mark.parametrize("person", [[], [gap("?add")]])
def test_an_unchanged_package_is_never_tested(world, person):
    world.after_test(world.tested([gap(), *person]))
    world.write("metadata.json", '{"skill_type": "single", "last_update": "2026-12-20"}')
    step = world.after_update(None)
    names = "search, add" if person else "search"
    assert (step["next"], step["line"]) == (
        "stop", f"repair: stopped no-change after 1 repair: Update Skill changed nothing; open: {names}")


def test_a_package_that_cannot_be_read_ends_the_loop(world):
    (world.package / "SKILL.md").unlink()
    step = world.after_test(world.tested([gap()]))
    line = "repair: stopped, the package of this test could not be read"
    assert (step["next"], step["line"]) == ("halt-as-today", line)
    assert world.repair == {"rounds": [], "stop": "unreadable"}
    world.repair = loop.new_loop()
    world.write("SKILL.md", "# demo\n")
    world.after_test(world.tested([gap()]))
    shutil.copy(world.forge / "provenance-map.json", world.forge.parent)  # the flat map any version falls back to
    for fields in ({"version": "9.9.9"}, {"version": None}, {"skill_name": 3}, {"version": "a\0b"}, {"version": "+b"}):
        kept = world.repair
        step = world.after_update(**fields)
        assert (step["next"], step["reason"], world.repair["stop"]) == ("stop", "update-unreadable", step["reason"])
        assert step["line"] == "repair: stopped, the package after the update could not be read"
        world.repair = kept
    if os.name == "posix" and os.geteuid() != 0:  # a forge folder this account cannot enter
        (world.forge.parent / "provenance-map.json").unlink()
        world.forge.chmod(0)
        step, _ = loop.after_update(kept, {"skf_update": {"skill_name": "demo", "version": "1.0.0"}}, "completed",
                                    world.data, world.skills)
        world.forge.chmod(0o755)
        assert (step["next"], step["reason"]) == ("stop", "update-unreadable")


# --- the findings file ------------------------------------------------------


def _edit(**fields):
    return lambda path: path.write_bytes(json.dumps({**json.loads(path.read_bytes()), **fields}).encode())


def _record(**fields):
    return lambda path: _edit(records=[{"id": "GAP-001", **gap(), **fields}])(path)


@pytest.mark.parametrize("run_id", ["20261220T100001Z --x", "", "a;b", "-x"])
def test_a_run_id_that_is_no_id_never_reaches_the_flags(world, run_id):
    envelope = world.tested([gap()])
    data = json.loads(world.findings(envelope).read_text(encoding="utf-8"))
    envelope.update(run_id=run_id, report_path=str(world.forge / f"test-report-demo-{run_id}.md"))
    world.findings(envelope).write_text(json.dumps({**data, "run_id": run_id}), encoding="utf-8")
    assert world.after_test(envelope)["reason"] == "unreadable"


@pytest.mark.parametrize("damage", [
    Path.unlink, lambda p: p.write_bytes(p.read_bytes()[:-40]), lambda p: p.write_bytes(b"[]"),
    lambda p: p.write_bytes(b"\xff"), lambda p: p.write_bytes(b"[" * 200_000),
    _edit(run_id="20261220T000000Z-ffffffff"), _edit(run_id=None), _edit(schema_version=2), _edit(records=None),
    _edit(records=[]), _edit(records=["x"]),
    _edit(records=[{"id": "GAP-001", **gap()}, {"id": "GAP-002", **gap(severity="Severe")}]),
    _record(severity="Severe"), _record(id="3"), _record(id="GAP-001 --x"),
    _record(title=""), _record(remediation=None), _record(category=None), _record(export=4),
    lambda p: _edit(records=[{"id": "GAP-001", **gap()}] * 2)(p)])
def test_findings_that_cannot_be_read_end_the_loop_and_never_read_as_nothing_open(world, damage):
    line = "repair: stopped, the findings of this test could not be read"
    envelope = world.tested([gap()])
    damage(world.findings(envelope))
    step = world.after_test(envelope)
    assert (step["next"], step["reason"], step["line"]) == ("halt-as-today", "unreadable", line)
    assert world.repair == {"rounds": [], "stop": "unreadable"}


def test_findings_that_contradict_the_result_or_belong_to_another_report_cannot_be_read(world):
    blocked = world.tested([gap()])
    passed = {**blocked, "verdict": "PASS", "status": "success", "halt_reason": None, "next_workflow": "export-skill"}
    unpublished = str(world.forge / f".skf-test-report-demo-{blocked['run_id']}.md")
    for envelope, step in ((passed, "go-on"), ({**blocked, "report_path": unpublished}, "halt-as-today"),
                           ({**blocked, "report_path": None}, "halt-as-today"),
                           ({**blocked, "run_id": 7}, "halt-as-today")):
        world.repair = loop.new_loop()
        assert (world.after_test(envelope)["next"], world.repair["stop"]) == (step, "unreadable")
    # --gate records a decision with no envelope to read
    step, _ = loop.after_test(loop.new_loop(), None, {"decision": "halt", "reason": "FAIL"}, world.skills)
    assert (step["next"], step["reason"]) == ("halt-as-today", "unreadable")


def test_the_blocking_gaps_are_the_ones_the_hard_gate_counted(world):
    """The gate runs before the report stage, whose one gap can be High beside a PASS (oms-storybook-react-vite)."""
    gaps = [gap(f"e{n}", category, severity) for n, (category, severity) in enumerate(
        (c, s) for c in ledger.CATEGORIES for s in ledger.SEVERITIES)]
    envelope = world.tested([*gaps, gap(None, "discovery", stage="report")])
    data = ledger.load_ledger(world.findings(envelope))
    data["records"] = [r for r in data["records"] if r["stage"] != "report"]
    counted = hard_gate.evaluate(ledger, data, skill_name="demo", report_path="r", ledger_path="l")["blocking"]
    assert {g["id"] for g in loop.blocking_gaps(envelope)} == {g["id"] for g in counted}
    assert len(counted) == 2 * len(ledger.CATEGORIES)
    step = world.after_test(world.tested([gap(None, "discovery", stage="report")]))
    assert (step["next"], step["reason"]) == ("go-on", "converged")


# --- the recorded chains ----------------------------------------------------

# Design section 10: 21 chains where a repair followed a blocked test, as (chain, repairs, stop, the keys open at each
# test). `?` marks a gap no source settled, `#` a key that is a title. The recorded repairs stand in for the loop's.
CHAINS = [
    ("oms-uitripled 0.1.0 8e5575a", 1, "converged", ["getGapSliderIndex", ""]),
    ("oms-uitripled 0.1.0 e027e96", 1, "converged", ["AutoRevealingHeading|MoodGradientButton|SpotlightSection", ""]),
    ("oms-storybook-react-vite 10.3.5 51387c7", 2, "nothing-left", ["Description|Docs|Primary|Stories|Story|start|"
     "build|hasVitePlugins|withoutVitePlugins|action|composeStory|composeStories|ComponentEntry|DocsEntry|GroupEntry|"
     "HashEntry|IndexHash|LeafEntry|RootEntry|StoryEntry|definePreview|fireEvent|screen|userEvent|waitFor|within|"
     "#naive-coherence: missing required section: api_surface", "DocsContainer|Heading|Source|Subheading|Subtitle|"
     "Title|mocked|create", "definePreview", ""]),
    ("oms-storybook-react-vite 10.3.5 299909b", 2, "converged", ["Description|Primary|Stories|Story|ColorPalette|"
     "IconGallery|start|build|hasVitePlugins|withoutVitePlugins|composeStory|composeStories|mocked|create|StoryObj|"
     "#naive-coherence: missing required section: api_surface", "Docs|action", ""]),
    ("oms-storybook-react-vite 10.3.5 2e9ee70", 2, "needs-person", ["composeStories|definePreview|mount|"
     "ComponentEntry|DocsEntry|GroupEntry|HashEntry|IndexHash|LeafEntry|RootEntry|StoryEntry|fireEvent|screen|"
     "userEvent|waitFor|within", "Anchor|Canvas|DocsContainer|DocsStory|Heading|Markdown|Meta|Source|Subheading|"
     "Subtitle|Title|Unstyled|PureArgsTable|BooleanControl|DateControl|FilesControl|NumberControl|ObjectControl|"
     "RangeControl|TextControl|OptionsControl|composeStories|filterArgTypes|spyOn|fn|withThemeByDataAttribute",
     "IconItem|Typeset|useThemeParameters|storybookTest|setProjectAnnotations|composeStory|composeStories|"
     "definePreview", "Canvas|DocsContainer|Story|setProjectAnnotations|composeStory|composeStories", "viteFinal|"
     "useParameter|setProjectAnnotations|composeStories"]),
    ("oms-storybook-react-vite 10.3.5 8c10c25", 2, "converged", ["afterEach", "ArgTypes", ""]),
    ("oms-storybook-react-vite 10.3.5 2a9b9df", 1, "converged", ["actions", ""]),
    ("oms-cocoindex 1.0.0 e66b69e", 2, "converged", ["topic_as_map|mount_collection_target|generate_uuid",
     "DropHandle", ""]),
    ("oms-cocoindex 1.0.0 a5aa24c", 2, "converged", ["EnvironmentBuilder|mount_each|use_mount|map|TargetActionSink|"
     "LiveComponentOperator|ContextProvider", "TargetReconcileOutput", ""]),
    ("oms-cognee 1.6.2 0fb7a75", 1, "converged", ["recall", ""]),
    ("oms-cognee 1.6.2 43f12cd", 1, "nothing-left", ["export|register_sql_connection|list_sql_connections|"
     "propose_sql_write|propose_corrections|list_write_proposals|apply_write_proposal|reject_write_proposal|"
     "ValidationReport|visualization_server|QAEntry|TraceEntry|FeedbackEntry|run_tasks_parallel|add|cognify|search|"
     "memify|update|run_custom_pipeline|datasets|session|agents|remove_sql_connection|run_pipeline|CogneeApiError",
     "export|visualization_server|run_tasks_parallel"]),
    ("oms-cognee 1.6.2 ffb94ab", 2, "needs-person", ["COGXDocument|COGXEpisode|COGXEntity|COGXFact|COGXMemory|"
     "COGXMemoryBlock|run_pipeline|run_tasks_parallel", "recall|search|run_pipeline", "run_pipeline"]),
    ("oms-cognee 1.6.2 5215510", 1, "converged", ["run_pipeline", ""]),
    ("oms-cognee 1.6.2 9ae2eaa", 1, "needs-person", ["register_sql_connection|remove_sql_connection|propose_sql_write|"
     "propose_corrections|apply_write_proposal|reject_write_proposal|?list_data|?has_data|?empty_dataset|?delete_data|"
     "?add_feedback|?delete_feedback|?distill_session|?create|?get|?delete|?register|?unregister|?get_connection",
     ""]),
    ("oms-cognee 1.6.14 09963fd", 2, "converged", ["run_tasks_parallel", "recall|search", ""]),
    ("agentskills-spec 0.1.0 20261212T211409Z", 1, "converged", ["to_dict", ""]),
    ("ast-grep-cli 0.51.3 20261212T233416Z", 1, "converged", ["Severity", ""]),
    ("cocoindex-code-cli 0.2.44 20261212T221631Z", 1, "nothing-left", ["search", "search"]),
    ("skill-check-rules 1.2.0 20261212T210654Z", 1, "converged", ["runRuleEngine", ""]),
    ("tessl-cli 0.129.0 20261212T233632Z", 0, "nothing-left", ["?tessl eval cancel", ""]),
    ("oms-storybook-react-vite 11.0.7 20261218T095849Z", 1, "converged", ["PureArgsTable|SectionRow|"
     "storyBlockIdFromId|storybookTest", ""]),
]


@pytest.mark.parametrize(("name", "repairs", "stop", "tests"), CHAINS, ids=[c[0] for c in CHAINS])
def test_a_recorded_chain_stops_where_the_design_says(world, name, repairs, stop, tests):
    def read(key):
        return gap(None, "structural", title=key[1:]) if key.startswith("#") else gap(key)

    step = drive(world, [[read(key) for key in keys.split("|") if key] for keys in tests])
    assert (len(world.repair["rounds"]), step["reason"]) == (repairs, stop)
    assert step["next"] == ("go-on" if stop == "converged" else "stop")


def test_the_chains_are_the_ones_the_design_counts():
    stops = [stop for _, _, stop, _ in CHAINS]
    assert len(CHAINS) == 21
    assert {s: stops.count(s) for s in set(stops)} == {"converged": 14, "nothing-left": 4, "needs-person": 3}


# --- generated loops --------------------------------------------------------


def run_loop(world: World, rng: random.Random) -> list[str]:
    """One loop with a random Test Skill and a random Update Skill, checked as it goes. The steps it took."""
    pool = [*"abcdef", "?g", "?h", "A.run", "b/c"]
    steps, edited, tested, last = [], [], set(), None
    while len(steps) < 20:
        state = (world.package / "SKILL.md").read_bytes(), (world.forge / "provenance-map.json").read_bytes()
        assert state not in tested  # no test on a package this loop tested last
        tested = {state}
        kind = rng.choices(["gaps", "pass", "score", "open", "error"], [8, 2, 1, 1, 1])[0]
        gaps = [gap(n, rng.choice(["signature-mismatch", "structural", "broken-reference"])) for n in
                rng.sample(pool, rng.randint(1, 5))] if kind == "gaps" else []
        envelope = world.tested(gaps, {"score": "FAIL", "open": "INCONCLUSIVE"}.get(kind))
        if kind == "error":
            envelope.update(status="error", verdict=None, halt_reason="helper-failed")
        if rng.random() < 0.05:
            world.findings(envelope).unlink()
        step = world.after_test(envelope)
        steps.append(step["next"])
        assert (step["next"] == "go-on") == (envelope["verdict"] == "PASS")
        assert step["next"] in ("go-on", ROUTES.get(step["reason"], "repair"))
        assert step["line"] is None or not re.search(r"[/\\]|right|correct", step["line"])
        if step["next"] != "repair":
            break
        assert step["keys"] and step["gaps"] and not set(step["keys"]) & set(edited)
        edited += step["keys"]
        while True:  # an update that halts is run again
            act = rng.choice(["text", "map", "nothing", "halt"])
            if act == "map":
                world.map([{"export_name": "a", "params": [rng.random()]}])
            edit = str(rng.random()) if act == "text" else None
            step = world.after_update(edit, "halted" if act == "halt" else "completed")
            steps.append(step["next"])
            if act != "halt":
                break
            assert step["next"] == "halt-as-today"
        assert (step["reason"] == "no-change") == (act == "nothing")
        if step["next"] != "test":
            assert step["next"] == ROUTES[step["reason"]] == "stop"
            break
    else:
        raise AssertionError(steps)
    assert world.repair["stop"] == step["reason"] is not None
    assert steps.count("repair") == len(world.repair["rounds"]) <= loop.MAX_REPAIRS
    return steps


def test_generated_loops_end_and_keep_the_rule(tmp_path):
    seen = set()
    for seed in range(300):
        world = World(tmp_path / str(seed))
        run_loop(world, random.Random(seed))
        seen.add(world.repair["stop"])
    assert seen == {"halted", "unreadable", "converged", "score", "nothing-left", "max-rounds", "no-change",
                    "needs-person"}


# --- the package hash -------------------------------------------------------


def test_the_hash_is_one_value_on_every_platform(world):
    """The same bytes, whatever the platform's separator, walk order or line ends. Its value is pinned."""
    (world.package / "references" / "b").mkdir()
    world.write("references/b/z.md", "z\n")
    world.write("references/b.md", "é\r\n")
    (world.package / "scripts").mkdir()
    world.write("scripts/run.py", "")
    entries = [{"export_name": "é", "source_line": 3, "params": ["a"]}]
    pinned = "sha256:37c4e21d1740e43d95f879725e4b97bf8e1f6db1f5f8cca0907f983f13ec602f"
    assert loop.package_hash(world.package, entries) == pinned
    assert loop.package_hash(world.package, [dict(reversed(entries[0].items()))]) == pinned


def test_what_the_hash_sees_and_what_it_leaves_out(world):
    def now():
        return loop.package_hash(world.package, loop.map_entries(world.forge))

    world.write("references/api.md", "one\ntwo\n")
    was = now()
    world.write("metadata.json", "{}")
    world.write("context-snippet.md", "new")
    (world.package / "references" / "empty").mkdir()
    with_date = b'{"last_update": "now",\n "entries": [{"export_name": "search"}]}'
    (world.forge / "provenance-map.json").write_bytes(with_date)
    os.utime(world.package / "SKILL.md", (1, 1))
    assert now() == was
    seen = {was}
    api, renamed = world.package / "references/api.md", world.package / "references/api2.md"
    for change in (lambda: world.map([{"export_name": "search", "source_line": 9}]), lambda: world.map([]),
                   lambda: world.write("SKILL.md", "# demo 2\n"),
                   lambda: world.write("references/api.md", "one\r\ntwo\r\n"), lambda: api.rename(renamed),
                   lambda: world.write("references/empty/x.md", ""), renamed.unlink,
                   lambda: (world.package / "assets").mkdir() or world.write("assets/logo.svg", "<svg/>")):
        change()
        assert now() not in seen
        seen.add(now())


def test_a_file_that_is_gone_is_never_hashed_as_an_empty_one(world, monkeypatch):
    monkeypatch.setattr(os, "walk", lambda top, onerror: [(os.fspath(top), [], ["gone.md"])])
    assert loop.package_hash(world.package, []) is None


def test_links_and_what_cannot_be_opened(world, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "a.md").write_bytes(b"a")
    references = world.package / "references"
    plain = loop.package_hash(world.package, [])
    try:
        (references / "file.md").symlink_to(outside / "a.md")
        (references / "folder").symlink_to(outside, target_is_directory=True)
        (references / "gone.md").symlink_to(outside / "none.md")
    except OSError:
        pytest.skip("this account cannot create links")
    linked = loop.package_hash(world.package, [])
    assert linked not in (None, plain)
    (outside / "b.md").write_bytes(b"b")  # behind the linked folder: not seen
    assert loop.package_hash(world.package, []) == linked
    (outside / "a.md").write_bytes(b"A")  # the linked file's own bytes
    edited = loop.package_hash(world.package, [])
    assert edited != linked
    unlink_folder = os.rmdir if os.name == "nt" else os.unlink
    unlink_folder(references / "folder")
    without = loop.package_hash(world.package, [])
    (references / "gone.md").unlink()
    assert len({edited, without, loop.package_hash(world.package, [])}) == 3
    scripts = world.package / "scripts"  # a link at the folder itself is followed
    scripts.symlink_to(outside, target_is_directory=True)
    followed = loop.package_hash(world.package, [])
    (outside / "b.md").write_bytes(b"B")
    assert loop.package_hash(world.package, []) not in (None, followed)
    unlink_folder(scripts)
    scripts.symlink_to(tmp_path / "none", target_is_directory=True)
    assert loop.package_hash(world.package, []) is None
    unlink_folder(scripts)
    if sys.platform == "linux":  # a name that is not UTF-8
        was = loop.package_hash(world.package, [])
        (references / os.fsdecode(b"\xff.md")).write_bytes(b"")
        assert loop.package_hash(world.package, []) not in (None, was)
    if os.name == "posix":
        for make in (os.mkfifo, lambda path: os.symlink(path, path)):  # no file, and a link to itself
            make(references / "odd")
            assert loop.package_hash(world.package, []) is None
            (references / "odd").unlink()
    if os.name == "posix" and os.geteuid() != 0:
        for path in (references, outside / "a.md"):
            mode = path.stat().st_mode
            path.chmod(0)
            assert loop.package_hash(world.package, []) is None, path
            path.chmod(mode)
        references.chmod(0o444)  # listed, and its files cannot be opened
        assert loop.package_hash(world.package, []) is None
        references.chmod(0o755)
