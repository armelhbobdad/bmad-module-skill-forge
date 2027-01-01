#!/usr/bin/env python3
"""Tests for skills/skf-forger/scripts/pipeline-journal.py.

The forger keeps each chain's state in a journal on disk (#587), so a
killed session or a compacted context loses nothing:
  - start parses the invocation with parse-pipeline.py and records the plan
    with its bracket values, the alias and the first workflow's args
  - step records each step in plan order: a gated step takes the decision
    the gate printed (a skip also records the step it passes over), any
    other step its status; a halt needs its reason, and a completed step
    the value it hands the next; an AS that found upstream moved hands US the
    new ref through the gate's `handoff`, with no --set
  - a skip of several codes (#1170) is matched to the steps from the one
    right after the gated step, in its order, each code once, so the first
    step that is not its next code, or works on another skill than the
    gated step's, ends the pass, and `skipped` lists the steps it passed
    over; AS's
    gate gets the folders `step` is given and the journal's skill, so
    `maintain` on a current skill, run through the documented calls, passes
    over US, TS and EX and finishes `success`; `SF <alias>` hands the
    alias's arguments to the workflow after SF
  - step --envelope records a step from the envelope line its workflow
    printed (#1168): the gate's rules for AN, TS, AS and VS, run in process,
    and the envelope's `status` for every other code (CS `partial` and EX
    `dry-run` halt), with the value the step hands on and its output paths;
    SS and RA hand theirs on too, and a reason goes on stdin
  - every envelope's `warnings` reach the pipeline result, once each and led
    by the code and the skill, whether the step went on, halted, was resumed
    or ran again, and change nothing else in the journal or the result
  - finish writes pipeline-result-<UTC>.json and its -latest copy in
    output-contract-schema.md's shape, with one fixed per-step shape
    (#593), prints the next action the stop leaves, deletes only the
    journal's own run folder when nothing is left to resume, and records
    the stop even when the journal cannot be saved or read
  - resume: a chain killed after its second workflow offers to resume at the
    third with the original alias, brackets and args; a quality halt offers
    its repair route, keyed on the gate's reason; no offer once a later
    chain recorded a result (behind a parse halt's record too), or the skill
    was tested or exported since; an offer names the journal's `started_at`
    and `updated_at` (#1169), and a headless `resume` that halts (no offer,
    an offer the user acts on first, or a `reopen` that fails) writes a
    record with no step, which leaves the offer
  - any number of chains can wait parked at once (L414): each one's prompt
    names its run, which `resume --run-id` offers alone; no other chain's
    result drops a parked chain's offer; with several parked and no run id,
    `resume` lists them for the user, and a headless pick takes the newest
    and goes on, with one warning, in the pipeline result too, that names
    the others; a journal 14.1.0 parked, and its prompt with no id, still
    resume
  - reopen applies the offer: US --from-test-report joins the plan before a
    failed TS, an AS CRITICAL review picks the chain up after AS with the
    skill as US's target; discard drops a stopped chain
  - the calls SKILL.md and pipeline-mode.md document run as written, a
    reason with shell characters in a heredoc included, and the contract
    tables in pipeline-contracts.md match the script
"""

from __future__ import annotations

import importlib.util
import io
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

REPO = Path(__file__).resolve().parents[2]
SRC = REPO / "skills"
SCRIPT = SRC / "skf-forger" / "scripts" / "pipeline-journal.py"
GATE = SRC / "skf-forger" / "scripts" / "pipeline-gate.py"
FORGER_SKILL = SRC / "skf-forger" / "SKILL.md"
PIPELINE_MODE = SRC / "skf-forger" / "references" / "pipeline-mode.md"
CONTRACTS = SRC / "bmod-skf" / "scripts" / "shared" / "references" / "pipeline-contracts.md"
OUTPUT_CONTRACT = SRC / "bmod-skf" / "scripts" / "shared" / "references" / "output-contract-schema.md"
SCHEMAS = SRC / "bmod-skf" / "scripts" / "schemas"
# test-skill's halt reasons live in its envelope schema (#593, #600).
TEST_SKILL_SCHEMA = SCHEMAS / "skf-test-result-envelope.v1.json"
# Each code's envelope schema, by its file stem's middle (skf-<stem>-result-envelope.v1.json).
SCHEMA_STEMS = {"SF": "setup", "AN": "analyze", "BS": "brief", "CS": "create-skill", "QS": "quick-skill",
                "SS": "stack", "US": "update", "AS": "audit", "VS": "verify-stack", "RA": "refine-architecture",
                "TS": "test", "EX": "export", "RS": "rename-skill", "DS": "drop-skill"}


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


mod = _load("skf_pipeline_journal", SCRIPT)

HONO = "https://github.com/honojs/hono"
FORGE_AUTO = f"forge-auto {HONO} --pin v4.6.0"
T0 = datetime(2026, 10, 1, 12, 0, 0, tzinfo=timezone.utc)
RUN_ID_RE = re.compile(r"^\d{8}T\d{6}Z-[0-9a-f]{8}$")
STEP_KEYS = ["code", "min", "mode", "target", "flags", "status", "reason"]
GATED = ("AN", "TS", "AS", "VS")
# The value each code hands the next workflow, as a completed step records it.
HANDOFF = {"AN": "brief_path=/fd/hono/skill-brief.yaml", "BS": "brief_path=/fd/hono/skill-brief.yaml",
           "CS": "skill_name=hono", "QS": "skill_name=cognee", "US": "skill_name=hono",
           "SS": "skill_name=acme-stack", "RA": "architecture_doc_path=/out/refined-architecture-acme.md"}


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def gate_json(code: str, decision: str = "continue", reason: str | None = None, skip: str | None = None) -> str:
    """What pipeline-gate.py prints for a decision."""
    return json.dumps({"code": code, "decision": decision, "reason": reason, "skip": skip,
                       "message": f"{code}: {decision}"}, indent=2)


# --------------------------------------------------------------------------
# Fixtures: an in-process CLI on a controlled clock, and a chain's folders
# --------------------------------------------------------------------------


class Clock:
    def __init__(self):
        self.now = T0

    def tick(self, seconds: int = 60) -> datetime:
        self.now += timedelta(seconds=seconds)
        return self.now


@pytest.fixture
def clock(monkeypatch):
    c = Clock()
    monkeypatch.setattr(mod, "_now", lambda: c.now)
    return c


@pytest.fixture
def cli(capsys, monkeypatch, clock):
    """Run the script's main() in-process; returns the JSON it printed."""

    def invoke(*argv, stdin: str = "", code: int = 0) -> dict:
        monkeypatch.setattr(sys, "stdin", io.StringIO(stdin))
        rc = mod.main([str(a) for a in argv])
        out = capsys.readouterr().out
        assert rc == code, out
        return json.loads(out)

    return invoke


class Chain:
    """The folders a chain reads and writes, and shortcuts for its calls."""

    def __init__(self, root: Path, cli, clock):
        self.root = root
        self.run_root = root / "_bmad-output" / ".skf-run"
        self.sidecar = root / "_bmad" / "_memory" / "forger-sidecar"
        self.forge = root / "forge-data"
        self.skills = root / "skills"
        self.cli = cli
        self.clock = clock
        self.journal: Path | None = None

    def start(self, invocation: str) -> dict:
        out = self.cli("start", "--run-root", self.run_root, stdin=invocation + "\n")
        self.journal = Path(out["journal"])
        return out

    def step(self, code: str, status: str = "completed", *extra, reason: str | None = None, rc: int = 0) -> dict:
        """A step with no gate decision: --status."""
        self.clock.tick()
        argv = ["step", "--journal", self.journal, "--code", code, "--status", status, *extra]
        if reason is not None:
            argv += ["--reason", reason]
        return self.cli(*argv, code=rc)

    def gate(self, code: str, decision: str = "continue", *extra, reason: str | None = None,
             skip: str | None = None, rc: int = 0) -> dict:
        """A gated step: the decision the gate printed, on stdin."""
        self.clock.tick()
        return self.cli("step", "--journal", self.journal, "--code", code, "--gate", *extra,
                        stdin=gate_json(code, decision, reason, skip), code=rc)

    def ran(self, code: str, *extra) -> dict:
        """A step that went on: its gate continued, or it completed, handing its value on."""
        handoff = HANDOFF.get(code)
        if handoff and not any(str(a).startswith(handoff.split("=")[0] + "=") for a in extra):
            extra = (*extra, "--set", handoff)
        return self.gate(code, "continue", *extra) if code in GATED else self.step(code, "completed", *extra)

    def halt(self, code: str, reason: str) -> dict:
        """A step that halted: the gate's halt, or the workflow's own."""
        return self.gate(code, "halt", reason=reason) if code in GATED else self.step(code, "halted", reason=reason)

    def envelope(self, code: str, line: str, *extra, rc: int = 0) -> dict:
        """A step recorded from the envelope line its workflow printed, on stdin: --envelope."""
        self.clock.tick()
        return self.cli("step", "--journal", self.journal, "--code", code, "--envelope", *extra, stdin=line, code=rc)

    def finish(self, *extra, code: int = 0) -> dict:
        self.clock.tick()
        return self.cli("finish", "--journal", self.journal, "--result-dir", self.sidecar, *extra, code=code)

    def resume(self, *extra) -> dict:
        return self.cli("resume", "--run-root", self.run_root, "--result-dir", self.sidecar,
                        "--forge-data-folder", self.forge, "--skills-output-folder", self.skills, *extra)

    def reopen(self, code: int = 0) -> dict:
        self.clock.tick()
        return self.cli("reopen", "--journal", self.journal, code=code)

    def data(self) -> dict:
        return json.loads(_read(self.journal))


@pytest.fixture
def chain(tmp_path, cli, clock):
    return Chain(tmp_path, cli, clock)


def _halt_forge_auto_at_ts(chain: Chain, reason: str) -> None:
    chain.start(FORGE_AUTO)
    chain.ran("AN")
    chain.ran("BS")
    chain.ran("CS")
    chain.halt("TS", reason)  # recorded at 12:04:00


def _succeed_forge_quick(chain: Chain) -> None:
    chain.start("forge-quick cognee")
    chain.ran("QS")
    chain.ran("TS")
    chain.step("EX")


# --------------------------------------------------------------------------
# start
# --------------------------------------------------------------------------


def test_start_records_the_plan_alias_and_args(chain):
    out = chain.start(FORGE_AUTO)
    assert out["status"] == "ok"
    assert RUN_ID_RE.match(out["run_id"]), out["run_id"]
    assert Path(out["run_dir"]).name == f"skf-forger-{out['run_id']}"
    assert Path(out["run_dir"]).parent == chain.run_root
    journal = chain.data()
    assert journal["journal_version"] == 1
    assert journal["status"] == "running"
    assert journal["invocation"] == FORGE_AUTO
    assert journal["alias"] == "forge-auto"
    assert journal["args"] == {"project_path": HONO, "pin": "v4.6.0"}
    assert [s["code"] for s in journal["steps"]] == ["AN", "BS", "CS", "TS", "EX"]
    assert [s["mode"] for s in journal["steps"]] == ["auto", "auto", None, None, None]
    assert [s["min"] for s in journal["steps"]] == [None, None, None, 90, None]
    assert all(list(s) == STEP_KEYS and s["status"] == "pending" for s in journal["steps"])
    assert journal["started_at"] == journal["updated_at"] == "2026-10-01T12:00:00Z"
    assert journal["run_id"].startswith("20261001T120000Z-")
    assert (journal["data"], journal["outputs"], journal["history"]) == ({}, [], [])


def test_start_keeps_a_target_bracket_and_an_ad_hoc_chain_has_no_alias(chain):
    chain.start("QS[cognee] TS[min:85] EX")
    journal = chain.data()
    assert journal["alias"] is None
    assert journal["args"] == {}
    assert [(s["code"], s["target"], s["min"]) for s in journal["steps"]] == [
        ("QS", "cognee", None), ("TS", None, 85), ("EX", None, None)]


@pytest.mark.parametrize("invocation", ["BS CS TX EX", f"onboard {HONO}", "forge-quick", "TS[min:80%] EX"],
                         ids=["unknown-code", "removed-alias", "missing-arg", "malformed-bracket"])
def test_start_refuses_an_invocation_step_1_halts_on(chain, invocation):
    out = chain.cli("start", "--run-root", chain.run_root, stdin=invocation, code=1)
    assert (out["status"], out["error"], out["retry"]) == ("error", "not-runnable", False)
    assert not chain.run_root.exists()


def test_start_needs_an_invocation(chain):
    out = chain.cli("start", "--run-root", chain.run_root, stdin="  \n", code=1)
    assert out["error"] == "no-invocation"


# --------------------------------------------------------------------------
# step
# --------------------------------------------------------------------------


def test_steps_record_in_order_and_hand_their_values_on(chain):
    chain.start(FORGE_AUTO)
    out = chain.gate("AN", "continue", "--set", "brief_path=/fd/hono/skill-brief.yaml",
                     "--output", "/fd/hono/analyze-source-result-latest.json")
    assert out["recorded"]["index"] == 0 and out["recorded"]["status"] == "completed"
    assert out["skipped"] == []
    assert out["next"]["code"] == "BS" and out["next"]["mode"] == "auto"
    assert out["data"] == {"brief_path": "/fd/hono/skill-brief.yaml"}
    journal = chain.data()
    assert journal["outputs"] == [{"code": "AN", "path": "/fd/hono/analyze-source-result-latest.json"}]
    assert journal["updated_at"] == "2026-10-01T12:01:00Z"
    wrong = chain.step("CS", "completed", "--set", "skill_name=hono", rc=1)
    assert (wrong["error"], wrong["retry"]) == ("out-of-order", False)
    assert "BS" in wrong["message"]


def test_the_code_matches_in_any_case(chain):
    chain.start("QS TS EX")
    assert chain.step("qs", "completed", "--set", "skill_name=cognee")["recorded"]["code"] == "QS"


def test_a_gate_skip_records_the_step_it_passes_over(chain):
    """maintain with a CLEAN audit: one call records AS and the skipped US,
    so the next step, TS, goes in without an out-of-order error."""
    chain.start("maintain cocoindex")
    out = chain.gate("AS", "skip", reason="CLEAN", skip="US")
    assert (out["recorded"]["code"], out["recorded"]["status"], out["recorded"]["reason"]) == ("AS", "completed", None)
    assert [(s["index"], s["code"], s["status"], s["reason"]) for s in out["skipped"]] == [
        (1, "US", "skipped", "CLEAN")]
    assert out["next"]["code"] == "TS"
    assert chain.ran("TS")["next"]["code"] == "EX"


def test_a_gate_halt_records_its_reason_and_stops_the_journal(chain):
    chain.start("forge-quick cognee")
    chain.ran("QS")
    out = chain.gate("TS", "halt", reason="FAIL")
    assert (out["recorded"]["status"], out["recorded"]["reason"], out["next"]) == ("halted", "FAIL", None)
    assert chain.data()["status"] == "halted"


def test_a_skip_passes_over_only_the_step_after_the_gated_one(chain):
    chain.start("AS[cocoindex] TS EX")
    out = chain.gate("AS", "skip", reason="CLEAN", skip="US", rc=1)
    assert (out["error"], out["retry"]) == ("skip-mismatch", False)
    assert [s["status"] for s in chain.data()["steps"]] == ["pending"] * 3


@pytest.mark.parametrize(("invocation", "skipped", "following"), [
    ("AS[cocoindex] US TS EX", ["US", "TS", "EX"], None),
    ("AS[cocoindex] US TS", ["US", "TS"], None),
    ("AS[cocoindex] US SS", ["US"], ("SS", None)),
    ("AS[cocoindex] US TS EX TS[other] EX[other]", ["US", "TS", "EX"], ("TS", "other")),
    ("AS[cocoindex] US TS[other] EX[other]", ["US"], ("TS", "other")),
    ("AS[cocoindex] US TS[cocoindex] EX", ["US", "TS", "EX"], None),
    ("AS[cocoindex] US[other] TS EX", [], ("US", "other")),
    ("AS[cocoindex] US EX TS", ["US"], ("EX", None)),
    ("AS[cocoindex] US US TS EX", ["US"], ("US", None)),
    ("maintain cocoindex", ["US", "TS", "EX"], None),
])
def test_a_skip_of_several_codes_passes_over_each_step_it_names_in_its_order(chain, invocation, skipped, following):
    """#1170: a current skill's CLEAN audit skips `US TS EX`: from the step after the audit, each step is matched to
    the skip's next code, each code once, while it works on the audited skill (an empty bracket, or that skill's
    name), and the first that is not ends the pass, so another skill's US, TS and EX, or steps out of that order,
    run."""
    chain.start(invocation)
    out = chain.gate("AS", "skip", reason="current", skip="US TS EX")
    assert [(s["index"], s["code"], s["status"], s["reason"]) for s in out["skipped"]] == [
        (i + 1, code, "skipped", "current") for i, code in enumerate(skipped)]
    assert (None if out["next"] is None else (out["next"]["code"], out["next"]["target"])) == following
    steps = chain.data()["steps"]
    assert [s["status"] for s in steps] == ["completed", *["skipped"] * len(skipped),
                                            *["pending"] * (len(steps) - 1 - len(skipped))]
    if following is None:
        assert chain.finish()["pipeline_status"] == "success"


@pytest.mark.parametrize("skip", ["US", "US TS EX"])
def test_a_skip_passes_over_no_step_of_another_skill(chain, skip):
    """#1170: after `AS[x]`, a CLEAN skip (`US`) or a current one (`US TS EX`) records nothing skipped when the step
    after the audit works on another skill, whose update then runs."""
    reason = "CLEAN" if skip == "US" else "current"
    chain.start("AS[cocoindex] US[other] TS EX")
    out = chain.gate("AS", "skip", reason=reason, skip=skip)
    assert (out["recorded"]["status"], out["skipped"]) == ("completed", [])
    assert (out["next"]["code"], out["next"]["target"]) == ("US", "other")
    assert [s["status"] for s in chain.data()["steps"]] == ["completed", "pending", "pending", "pending"]


def test_a_skip_of_several_codes_must_start_at_the_step_after_the_gated_one(chain):
    """`US TS EX` after `AS[x] TS EX` records nothing; after `AS[x] US TS EX` it records the three."""
    chain.start("AS[cocoindex] TS EX")
    out = chain.gate("AS", "skip", reason="current", skip="US TS EX", rc=1)
    assert (out["error"], out["retry"]) == ("skip-mismatch", False)
    assert out["message"] == "The gate passes over US TS EX, but the step after AS is TS."
    assert [s["status"] for s in chain.data()["steps"]] == ["pending"] * 3
    assert chain.data()["updated_at"] == chain.data()["started_at"]
    chain.start("AS[cocoindex] US TS EX")
    out = chain.gate("AS", "skip", reason="current", skip="US TS EX")
    assert [s["code"] for s in out["skipped"]] == ["US", "TS", "EX"]


def test_sf_before_an_alias_gives_the_alias_arguments_to_the_workflow_after_sf(chain):
    """#1170: a first run's `SF forge-auto <url>` runs SF, then AN with the URL and its auto mode."""
    out = chain.start(f"SF forge-auto {HONO}")
    assert (out["alias"], out["args"]) == ("forge-auto", {"project_path": HONO})
    assert [s["code"] for s in out["steps"]] == ["SF", "AN", "BS", "CS", "TS", "EX"]
    assert (out["next"]["code"], out["next"]["inputs"]) == ("SF", {})
    out = chain.step("SF")
    assert (out["next"]["code"], out["next"]["inputs"]) == ("AN", {"project_path": HONO, "auto": True})
    assert [s["min"] for s in chain.data()["steps"]] == [None, None, None, None, 90, None]


def test_a_gated_step_records_the_gates_decision_not_a_status(chain):
    chain.start("forge-quick cognee")
    chain.ran("QS")
    out = chain.step("TS", "completed", rc=1)
    assert (out["error"], out["retry"]) == ("gate-required", True)
    # A gate that printed no JSON: the halt goes in with what it printed.
    out = chain.step("TS", "halted", reason="Traceback: the gate crashed")
    assert (out["recorded"]["status"], out["recorded"]["reason"]) == ("halted", "Traceback: the gate crashed")


@pytest.mark.parametrize(("stdin", "error"), [
    pytest.param("", "gate-unreadable", id="empty"),
    pytest.param("not json", "gate-unreadable", id="not-json"),
    pytest.param(json.dumps({"code": "TS", "decision": "maybe"}), "gate-unreadable", id="unknown-decision"),
    pytest.param(json.dumps({"code": "TS", "decision": "halt", "reason": None}), "gate-unreadable",
                 id="halt-without-reason"),
    pytest.param(json.dumps({"code": "AS", "decision": "continue"}), "gate-mismatch", id="another-codes-decision"),
])
def test_a_decision_that_does_not_fit_is_refused(chain, stdin, error):
    chain.start("forge-quick cognee")
    chain.ran("QS")
    out = chain.cli("step", "--journal", chain.journal, "--code", "TS", "--gate", stdin=stdin, code=1)
    assert (out["error"], out["retry"]) == (error, True)
    assert chain.data()["steps"][1]["status"] == "pending"


def test_a_decision_with_text_around_it_still_reads(chain):
    chain.start("forge-quick cognee")
    chain.ran("QS")
    out = chain.cli("step", "--journal", chain.journal, "--code", "TS", "--gate",
                    stdin="```json\n" + gate_json("TS") + "\n```\n")
    assert out["recorded"]["status"] == "completed"


@pytest.mark.parametrize(("invocation", "code", "name"), [
    pytest.param("CS TS EX", "CS", "skill_name", id="cs"),
    pytest.param("forge-quick cognee", "QS", "skill_name", id="qs"),
    pytest.param("US[hono] TS EX", "US", "skill_name", id="us"),
    pytest.param(FORGE_AUTO, "AN", "brief_path", id="an"),
    pytest.param(f"forge {HONO} hono", "BS", "brief_path", id="bs"),
    pytest.param("SS TS EX", "SS", "skill_name", id="ss"),
    pytest.param("RA[docs/arch.md] SS", "RA", "architecture_doc_path", id="ra"),
])
def test_a_completed_step_hands_its_value_on(chain, invocation, code, name):
    """The resumed chain, a repair's target and the later-test and
    later-export checks all need it."""
    chain.start(invocation)
    out = chain.gate(code, "continue", rc=1) if code in GATED else chain.step(code, "completed", rc=1)
    assert (out["error"], out["retry"]) == ("handoff-missing", True)
    assert f'--set "{name}=<value>"' in out["message"]
    assert chain.data()["steps"][0]["status"] == "pending"
    # A step that halted hands nothing on.
    assert chain.halt(code, "helper-missing")["recorded"]["status"] == "halted"


def test_a_halt_needs_its_reason(chain):
    chain.start("QS TS EX")
    out = chain.step("QS", "halted", rc=1)
    assert (out["error"], out["retry"]) == ("reason-missing", True)
    assert chain.data()["steps"][0]["status"] == "pending"


def test_a_halted_journal_takes_no_step_until_it_is_reopened(chain):
    _halt_forge_auto_at_ts(chain, "FAIL")
    journal = chain.data()
    assert journal["status"] == "halted"
    assert journal["steps"][3]["reason"] == "FAIL"
    out = chain.step("EX", rc=1)
    assert out["error"] == "not-running"


def test_a_name_set_twice_holds_a_list(chain):
    chain.start(FORGE_AUTO)
    out = chain.gate("AN", "continue", "--set", "brief_path=/a.yaml", "--set", "brief_path=/b.yaml",
                     "--set", "skill_name=hono")
    assert out["data"] == {"brief_path": ["/a.yaml", "/b.yaml"], "skill_name": "hono"}


def _as_gate_json(severity: str, **fields) -> str:
    """What pipeline-gate.py itself prints for an AS envelope before a US."""
    gate_mod = _load("skf_pipeline_gate", GATE)
    envelope = {"status": "success", "skill_name": "cocoindex", "drift_score": severity,
                "report_path": "/fd/cocoindex/drift-report.md", "next_workflow": "update-skill", "exit_code": 0,
                "halt_reason": None, **fields}
    text = f"{gate_mod.ENVELOPES['AS']}: {json.dumps(envelope)}"
    return json.dumps(gate_mod.gate("AS", text, next_code="US"), indent=2)


def _gate_as(chain: Chain, stdin: str, *extra) -> dict:
    chain.clock.tick()
    return chain.cli("step", "--journal", chain.journal, "--code", "AS", "--gate", *extra, stdin=stdin)


def test_the_gate_hands_an_audits_new_ref_to_the_update(chain):
    """determinism-1: `maintain` after an upstream release. The gate's handoff,
    not a --set typed by hand, puts `target_ref` in the journal's data, which
    step 4b passes to US as --target-ref."""
    chain.start("maintain cocoindex")
    out = _gate_as(chain, _as_gate_json("CLEAN", upstream_moved=True, upstream_ref="v1.3.0"))
    assert (out["recorded"]["status"], out["next"]["code"]) == ("completed", "US")
    assert out["data"] == {"target_ref": "v1.3.0"}
    assert chain.data()["data"] == {"target_ref": "v1.3.0"}


def test_a_critical_audit_keeps_the_new_ref_for_the_repaired_update(chain):
    """The review-drift-report repair picks the chain up at US, which still needs the ref."""
    chain.start("maintain cocoindex")
    out = _gate_as(chain, _as_gate_json("CRITICAL", upstream_moved=True, upstream_ref="v1.3.0"))
    assert (out["recorded"]["status"], out["recorded"]["reason"]) == ("halted", "CRITICAL")
    assert out["data"] == {"target_ref": "v1.3.0"}
    reopened = chain.reopen()
    assert reopened["run"][0]["code"] == "US" and reopened["data"] == {"target_ref": "v1.3.0"}
    assert reopened["next"]["inputs"] == {"target": "cocoindex", "target_ref": "v1.3.0"}


def test_an_audit_that_found_no_move_hands_on_no_ref(chain):
    chain.start("maintain cocoindex")
    out = _gate_as(chain, _as_gate_json("MINOR", upstream_moved=False, upstream_ref=None))
    assert (out["recorded"]["status"], out["data"]) == ("completed", {})


def test_the_gates_ref_wins_over_one_typed_with_set(chain):
    chain.start("maintain cocoindex")
    out = _gate_as(chain, _as_gate_json("CLEAN", upstream_moved=True, upstream_ref="v1.3.0"),
                   "--set", "target_ref=v1.2.0")
    assert out["data"] == {"target_ref": "v1.3.0"}


@pytest.mark.parametrize("handoff", [
    pytest.param("v1.3.0", id="not-an-object"),
    pytest.param(["target_ref"], id="a-list"),
    pytest.param({"Target_Ref": "v1.3.0"}, id="upper-case-name"),
    pytest.param({"target_ref": "  "}, id="blank-value"),
    pytest.param({"target_ref": 3}, id="not-a-string"),
])
def test_a_handoff_that_is_not_names_and_values_records_nothing(chain, handoff):
    chain.start("maintain cocoindex")
    gate = {"code": "AS", "decision": "continue", "reason": None, "skip": None, "message": "AS: continue",
            "handoff": handoff}
    out = _gate_as(chain, json.dumps(gate))
    assert (out["recorded"]["status"], out["data"]) == ("completed", {})


@pytest.mark.parametrize("pair", ["Skill=x", "skill_name=", "novalue", "=x"])
def test_set_takes_a_lower_case_name_and_a_value(chain, pair):
    chain.start("QS TS EX")
    out = chain.step("QS", "completed", "--set", pair, rc=1)
    assert (out["error"], out["retry"]) == ("bad-value", True)


def test_a_journal_that_is_not_one_is_refused(chain, tmp_path):
    bad = tmp_path / "pipeline-journal.json"
    bad.write_bytes(b'{"steps": "no"}')
    out = chain.cli("step", "--journal", bad, "--code", "QS", "--status", "completed", code=1)
    assert out["error"] == "journal-unreadable"


# --------------------------------------------------------------------------
# The entry to run next: its skill, description and inputs (#1167)
# --------------------------------------------------------------------------

PARSER = _load("skf_parse_pipeline_for_journal", SCRIPT.parent / "parse-pipeline.py")


def _named(code: str) -> dict:
    skill, description = PARSER.SKILLS[code]
    return {"skill": skill, "description": description}


def _kept_the_step_shape(chain: Chain) -> None:
    """Only the printed entries carry `skill`, `description` and `inputs`: the journal keeps its shape."""
    journal = chain.data()
    assert journal["journal_version"] == 1
    assert all(list(s) == STEP_KEYS for s in journal["steps"]), journal["steps"]


def test_start_prints_the_first_entry_with_its_inputs(chain):
    out = chain.start(FORGE_AUTO)
    assert out["next"] == {"index": 0, **mod._step_entry("AN", mode="auto"), **_named("AN"),
                           "inputs": {"project_path": HONO, "pin": "v4.6.0", "auto": True}}
    assert out["next"]["skill"] == "skf-analyze-source"
    assert [list(s) for s in out["steps"]] == [[*STEP_KEYS, "skill", "description"]] * 5
    assert [(s["code"], s["skill"], s["description"]) for s in out["steps"]] == [
        (code, *PARSER.SKILLS[code]) for code in ("AN", "BS", "CS", "TS", "EX")]
    _kept_the_step_shape(chain)


def test_each_step_hands_the_next_entry_its_inputs(chain):
    """forge-auto: BS takes AN's brief as `data` holds it, CS takes BS's one brief as its `brief_path`,
    and TS takes CS's skill with the recorded threshold."""
    chain.start(FORGE_AUTO)
    out = chain.gate("AN", "continue", "--set", "brief_path=/fd/hono/skill-brief.yaml")
    assert (out["next"]["code"], out["next"]["inputs"]) == (
        "BS", {"brief_path": "/fd/hono/skill-brief.yaml", "auto": True})
    out = chain.step("BS", "completed", "--set", "brief_path=/fd/hono/skill-brief.yaml")
    assert out["next"] == {"index": 2, **mod._step_entry("CS"), **_named("CS"),
                           "inputs": {"brief_path": "/fd/hono/skill-brief.yaml"}}
    out = chain.step("CS", "completed", "--set", "skill_name=hono")
    assert out["next"] == {
        "index": 3, "code": "TS", "min": 90, "mode": None, "target": None, "flags": [], "status": "pending",
        "reason": None, "skill": "skf-test-skill",
        "description": "Cognitive completeness verification: quality gate before export",
        "inputs": {"skill_name": "hono", "threshold": 90}}
    assert chain.ran("TS")["next"]["inputs"] == {"skill_name": "hono"}
    assert chain.step("EX")["next"] is None
    _kept_the_step_shape(chain)


def test_the_briefs_an_hands_straight_to_cs_go_as_one_batch(chain):
    """AN[<repo>] CS TS EX: the several briefs AN wrote reach CS as one `batch`."""
    chain.start(f"AN[{HONO}] CS TS EX")
    out = chain.gate("AN", "continue", "--set", "brief_path=/fd/core/skill-brief.yaml",
                     "--set", "brief_path=/fd/cli/skill-brief.yaml")
    assert out["next"] == {"index": 1, **mod._step_entry("CS"), **_named("CS"),
                           "inputs": {"batch": ["/fd/core/skill-brief.yaml", "/fd/cli/skill-brief.yaml"]}}
    _kept_the_step_shape(chain)


def test_a_brief_list_reaching_bs_passes_as_data_holds_it(chain):
    chain.start(FORGE_AUTO)
    out = chain.gate("AN", "continue", "--set", "brief_path=/fd/a.yaml", "--set", "brief_path=/fd/b.yaml")
    assert out["next"]["inputs"] == {"brief_path": ["/fd/a.yaml", "/fd/b.yaml"], "auto": True}


def test_us_after_an_audit_takes_the_skill_and_the_new_ref(chain):
    """maintain: no step of the run named the skill, so US takes the alias argument, and the gate's
    `target_ref` beside it."""
    chain.start("maintain cocoindex")
    assert chain.data()["args"] == {"skill_name": "cocoindex"}
    out = _gate_as(chain, _as_gate_json("CLEAN", upstream_moved=True, upstream_ref="v2.0.0"))
    assert (out["next"]["code"], out["next"]["skill"]) == ("US", "skf-update-skill")
    assert out["next"]["inputs"] == {"skill_name": "cocoindex", "target_ref": "v2.0.0"}
    _kept_the_step_shape(chain)


def test_a_repaired_fail_runs_the_update_with_its_flag(chain):
    _halt_forge_auto_at_ts(chain, "FAIL")
    out = chain.reopen()
    assert out["next"] == {"index": 3, **mod._step_entry("US", target="hono", flags=("--from-test-report",)),
                           **_named("US"), "inputs": {"target": "hono", "flags": ["--from-test-report"]}}
    assert [list(r) for r in out["run"]] == [["index", *STEP_KEYS, "skill", "description"]] * 3
    assert [(r["code"], r["skill"]) for r in out["run"]] == [
        ("US", "skf-update-skill"), ("TS", "skf-test-skill"), ("EX", "skf-export-skill")]
    _kept_the_step_shape(chain)


def test_a_repair_from_a_test_report_takes_no_target_ref(chain):
    """It repairs the skill at the commit it is pinned to, so Update Skill only warned about the audit's ref."""
    chain.start("maintain cocoindex")
    _gate_as(chain, _as_gate_json("CRITICAL", upstream_moved=True, upstream_ref="v1.4.0"))
    assert chain.reopen()["next"]["inputs"]["target_ref"] == "v1.4.0"  # the plan's own update still takes it
    chain.ran("US", "--set", "skill_name=cocoindex")
    chain.halt("TS", "FAIL")
    assert chain.reopen()["next"]["inputs"] == {"target": "cocoindex", "flags": ["--from-test-report"]}
    assert chain.data()["data"]["target_ref"] == "v1.4.0"


def test_a_bracket_target_is_the_first_entrys_input(chain):
    out = chain.start("QS[cocoindex] TS EX")
    assert (out["next"]["code"], out["next"]["inputs"]) == ("QS", {"target": "cocoindex"})
    assert chain.step("QS", "completed", "--set", "skill_name=cocoindex")["next"]["inputs"] == {
        "skill_name": "cocoindex"}


def test_ra_takes_the_document_vs_was_given(chain):
    out = chain.start("VS[docs/arch.md] RA")
    assert out["next"]["inputs"] == {"target": "docs/arch.md"}
    out = chain.gate("VS", "continue")
    assert (out["next"]["code"], out["next"]["skill"]) == ("RA", "skf-refine-architecture")
    assert out["next"]["inputs"] == {"architecture_doc_path": "docs/arch.md"}


def test_a_leading_sf_leaves_the_args_to_the_first_workflow(chain):
    out = chain.start("SF QS[x] TS EX --pin 1.2")
    assert (out["next"]["code"], out["next"]["skill"], out["next"]["inputs"]) == ("SF", "skf-init-forge", {})
    out = chain.step("SF")
    assert (out["next"]["code"], out["next"]["inputs"]) == ("QS", {"target": "x", "pin": "1.2"})


def test_a_halt_prints_no_next_entry(chain):
    chain.start("forge-quick cognee")
    out = chain.halt("QS", "target-inaccessible")
    assert out["next"] is None
    reopened = chain.reopen()
    assert reopened["next"]["inputs"] == {"target": "cognee"}  # the first workflow takes the alias argument


def test_a_step_saved_before_the_parser_went_missing_is_kept(chain, monkeypatch, tmp_path):
    chain.start("QS TS EX")
    monkeypatch.setattr(mod, "PARSER", tmp_path / "parse-pipeline.py")
    out = chain.step("QS", "completed", "--set", "skill_name=cognee", rc=1)
    assert (out["status"], out["error"], out["retry"]) == ("error", "parser-missing", False)
    journal = chain.data()
    assert journal["steps"][0]["status"] == "completed" and journal["data"] == {"skill_name": "cognee"}
    _kept_the_step_shape(chain)


def test_a_reopen_with_no_parser_changes_nothing(chain, monkeypatch, tmp_path):
    _halt_forge_auto_at_ts(chain, "FAIL")
    before = chain.journal.read_bytes()
    monkeypatch.setattr(mod, "PARSER", tmp_path / "parse-pipeline.py")
    out = chain.reopen(code=1)
    assert (out["status"], out["error"]) == ("error", "parser-missing")
    assert chain.journal.read_bytes() == before


# --------------------------------------------------------------------------
# finish: the pipeline result and the next action
# --------------------------------------------------------------------------


def _records(sidecar: Path) -> list[Path]:
    return sorted(p for p in sidecar.glob("pipeline-result-*.json") if p.name != "pipeline-result-latest.json")


def _latest(chain: Chain) -> dict:
    return json.loads(_read(chain.sidecar / "pipeline-result-latest.json"))


def _schema_keys() -> list[str]:
    """The top-level keys output-contract-schema.md's Schema block lists, in order."""
    block = re.search(r"## Schema\s*```json\n(.*?)\n```", _read(OUTPUT_CONTRACT), re.S)
    assert block, "output-contract-schema.md has no Schema block"
    return re.findall(r'^  "(\w+)":', block.group(1), re.M)


def test_a_chain_that_succeeds_leaves_two_records_and_no_run_folder(chain):
    chain.start("forge-quick cognee")
    chain.ran("QS", "--output", "/skills/cognee/0.3.0/cognee/quick-skill-result-latest.json")
    chain.ran("TS")
    chain.step("EX")
    out = chain.finish()
    assert (out["pipeline_status"], out["halt_reason"], out["run_dir_kept"]) == ("success", None, False)
    assert all(out[key] is None for key in mod.NEXT_ACTION_KEYS)
    assert not chain.journal.parent.exists()
    [per_run] = _records(chain.sidecar)
    assert per_run.name == "pipeline-result-20261001-120400.json"
    assert Path(out["result_path"]) == per_run
    latest = chain.sidecar / "pipeline-result-latest.json"
    assert Path(out["latest_path"]) == latest
    assert per_run.read_bytes() == latest.read_bytes()
    assert b"\r\n" not in latest.read_bytes()
    record = _latest(chain)
    assert list(record) == _schema_keys()
    assert record["skill"] == "skf-forger"
    assert record["status"] == record["summary"]["status"] == "success"
    assert record["timestamp"] == "2026-10-01T12:04:00Z"
    assert RUN_ID_RE.match(record["run_id"])
    assert record["outputs"] == [{"type": "report", "path": "/skills/cognee/0.3.0/cognee/quick-skill-result-latest.json"}]
    assert list(record["summary"]) == ["status", "halt_reason", "alias", "steps"]
    assert record["summary"]["alias"] == "forge-quick"
    assert [(s["code"], s["status"]) for s in record["summary"]["steps"]] == [
        ("QS", "completed"), ("TS", "completed"), ("EX", "completed")]
    assert all(list(s) == STEP_KEYS for s in record["summary"]["steps"])
    assert (record["headless_decisions"], record["warnings"]) == ([], [])


def test_a_quality_halt_leaves_a_partial_result_and_names_its_repair(chain):
    _halt_forge_auto_at_ts(chain, "FAIL")
    out = chain.finish()
    assert (out["pipeline_status"], out["halt_reason"], out["run_dir_kept"]) == ("partial", "FAIL", True)
    assert (out["offer"], out["kind"], out["repair"], out["user_action"]) == (
        "repair", "quality", "update-from-test-report", None)
    assert out["route"] == "US hono --from-test-report, then TS EX at the recorded threshold of 90"
    assert (out["halted_on"], out["resume_at"], out["threshold"]) == (
        {"index": 3, "code": "TS", "reason": "FAIL"}, {"index": 3, "code": "TS"}, 90)
    assert chain.journal.is_file()
    record = _latest(chain)
    assert record["run_id"] == chain.data()["run_id"]
    assert [(s["code"], s["status"], s["reason"]) for s in record["summary"]["steps"]] == [
        ("AN", "completed", None), ("BS", "completed", None), ("CS", "completed", None),
        ("TS", "halted", "FAIL"), ("EX", "pending", None)]


def test_a_halt_before_any_step_completed_is_failed(chain):
    chain.start("forge-quick cognee")
    chain.halt("QS", "target-inaccessible")
    out = chain.finish()
    assert (out["pipeline_status"], out["run_dir_kept"]) == ("failed", True)
    assert (out["offer"], out["kind"], out["route"]) == ("resume", "error", "resume at QS: QS TS EX")


def test_a_halt_no_resume_fixes_leaves_no_run_folder(chain):
    chain.start(FORGE_AUTO)
    chain.halt("AN", "no-skillable-units")
    out = chain.finish()
    assert (out["pipeline_status"], out["run_dir_kept"], out["offer"]) == ("failed", False, None)
    assert (out["repair"], out["route"]) == ("new-target", f"no resume: {mod.USER_ACTIONS['new-target']}")
    assert not chain.journal.parent.exists()


def test_a_parse_halt_records_no_step(chain):
    out = chain.cli("finish", "--result-dir", chain.sidecar, "--halt-reason", "unknown code TX")
    assert (out["pipeline_status"], out["halt_reason"], out["run_dir_kept"]) == ("failed", "unknown code TX", False)
    assert all(out[key] is None for key in mod.NEXT_ACTION_KEYS)
    record = _latest(chain)
    assert record["summary"] == {"status": "failed", "halt_reason": "unknown code TX", "alias": None, "steps": []}
    assert (record["headless_decisions"], record["warnings"]) == ([], [])
    assert RUN_ID_RE.match(record["run_id"])
    out = chain.cli("finish", "--result-dir", chain.sidecar, code=1)
    assert (out["error"], out["retry"]) == ("reason-missing", True)


def test_finish_halts_the_pending_step_only_with_a_reason(chain):
    chain.start("QS TS EX")
    chain.ran("QS")
    out = chain.finish(code=1)
    assert (out["error"], out["retry"]) == ("unfinished", True)
    out = chain.finish("--halt-reason", "stopped: the workflow printed no envelope")
    assert (out["pipeline_status"], out["halt_reason"]) == ("partial", "stopped: the workflow printed no envelope")
    assert (out["offer"], out["kind"], out["route"]) == ("resume", "error", "resume at TS: TS EX")
    assert chain.data()["steps"][1]["status"] == "halted"


def test_finish_writes_the_result_when_the_journal_cannot_be_saved(chain, monkeypatch):
    chain.start("QS TS EX")
    chain.ran("QS")

    def refuse(path, journal):
        raise mod.JournalError("write-failed", f"The journal {path} cannot be written: disk full")

    monkeypatch.setattr(mod, "_save", refuse)
    out = chain.finish("--halt-reason", "context exhausted")
    assert (out["status"], out["pipeline_status"]) == ("ok", "partial")
    assert out["warnings"] == [f"journal_not_saved: The journal {chain.journal} cannot be written: disk full"]
    record = _latest(chain)
    assert record["run_id"] == chain.data()["run_id"]
    assert record["warnings"] == out["warnings"]


def test_finish_still_records_a_run_whose_journal_is_lost(chain):
    chain.start("QS TS EX")
    chain.ran("QS")
    run_id = chain.data()["run_id"]
    chain.journal.write_bytes(b"{not json")
    out = chain.finish("--halt-reason", "context exhausted")
    assert (out["pipeline_status"], out["halt_reason"], out["run_dir_kept"]) == ("failed", "context exhausted", True)
    assert out["warnings"] == [f"journal_unreadable: {chain.journal.as_posix()}"]
    record = _latest(chain)
    assert (record["run_id"], record["summary"]["steps"], record["warnings"]) == (run_id, [], out["warnings"])


def test_a_finished_run_is_not_recorded_twice(chain):
    _succeed_forge_quick(chain)
    chain.finish()
    out = chain.finish(code=1)
    assert (out["error"], out["retry"]) == ("already-finished", False)
    assert len(_records(chain.sidecar)) == 1
    assert _latest(chain)["status"] == "success"


def test_finish_deletes_only_the_journals_own_run_folder(chain, tmp_path, monkeypatch):
    _succeed_forge_quick(chain)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / "keep.txt").write_bytes(b"kept")
    moved = elsewhere / "pipeline-journal.json"
    moved.write_bytes(chain.journal.read_bytes())
    chain.journal = moved
    out = chain.finish()
    warning = f"run_dir_not_deleted: {elsewhere.as_posix()}: not the journal's run folder"
    assert (out["pipeline_status"], out["run_dir_kept"], out["warnings"]) == ("success", True, [warning])
    assert (elsewhere / "keep.txt").is_file()
    assert _latest(chain)["warnings"] == [warning]
    # A relative journal path names no run folder either.
    monkeypatch.chdir(elsewhere)
    out = chain.cli("finish", "--journal", "pipeline-journal.json", "--result-dir", chain.sidecar)
    assert out["run_dir_kept"] is True
    assert (elsewhere / "keep.txt").is_file()


def test_two_records_in_one_second_do_not_collide(tmp_path):
    record = {"skill": "skf-forger"}
    first, _ = mod._write_result(tmp_path, record, T0)
    second, latest = mod._write_result(tmp_path, record, T0)
    assert (first.name, second.name) == ("pipeline-result-20261001-120000.json", "pipeline-result-20261001-120000-2.json")
    assert json.loads(_read(latest)) == record


# --------------------------------------------------------------------------
# resume: the offer a new activation makes
# --------------------------------------------------------------------------


def test_no_journal_no_offer(chain):
    out = chain.resume()
    assert (out["status"], out["why"]) == ("none", "no-journal")


def test_a_chain_killed_after_its_second_workflow_resumes_at_the_third(chain):
    """#587's acceptance: the original alias, bracket values and args come back."""
    chain.start(FORGE_AUTO)
    chain.ran("AN")
    chain.ran("BS")
    out = chain.resume()
    assert (out["status"], out["offer"], out["kind"], out["repair"]) == ("offer", "resume", "interrupted", None)
    assert out["halted_on"] == {"index": 2, "code": "CS", "reason": None}
    assert out["resume_at"] == {"index": 2, "code": "CS"}
    assert out["alias"] == "forge-auto"
    assert out["args"] == {"project_path": HONO, "pin": "v4.6.0"}
    assert out["data"] == {"brief_path": "/fd/hono/skill-brief.yaml"}
    assert [(s["code"], s["min"]) for s in out["remaining"]] == [("CS", None), ("TS", 90), ("EX", None)]
    assert out["threshold"] == 90
    assert (out["route"], out["user_action"]) == ("resume at CS: CS TS EX at the recorded threshold of 90", None)
    assert Path(out["journal"]) == chain.journal


def _repair_route(repair: str, run: str) -> str:
    return f"{mod.USER_ACTIONS[repair]}, then {run}"


@pytest.mark.parametrize(
    ("invocation", "steps", "halted", "reason", "repair", "resume_at", "route"),
    [
        pytest.param(FORGE_AUTO, ["AN", "BS", "CS"], "TS", "FAIL", "update-from-test-report", ("TS", 3),
                     "US hono --from-test-report, then TS EX at the recorded threshold of 90", id="ts-fail"),
        pytest.param(FORGE_AUTO, ["AN", "BS", "CS"], "TS", "INCONCLUSIVE", "add-evidence", ("TS", 3),
                     _repair_route("add-evidence", "TS EX at the recorded threshold of 90"), id="ts-inconclusive"),
        pytest.param(FORGE_AUTO, ["AN", "BS", "CS"], "TS", "pass-with-drift", "retest-at-pinned-commit", ("TS", 3),
                     _repair_route("retest-at-pinned-commit", "TS EX at the recorded threshold of 90"),
                     id="ts-pass-with-drift"),
        pytest.param(FORGE_AUTO, ["AN", "BS", "CS"], "TS", "workspace-drift", "retest-at-pinned-commit", ("TS", 3),
                     _repair_route("retest-at-pinned-commit", "TS EX at the recorded threshold of 90"),
                     id="ts-workspace-drift"),
        pytest.param("maintain cocoindex", [], "AS", "CRITICAL", "review-drift-report", ("US", 1),
                     _repair_route("review-drift-report", "US TS EX"), id="as-critical"),
        pytest.param("VS RA", [], "VS", "zero-coverage", "create-missing-skills", ("VS", 0),
                     _repair_route("create-missing-skills", "VS RA"), id="vs-zero-coverage"),
    ],
)
def test_a_quality_halt_offers_its_repair_route(chain, invocation, steps, halted, reason, repair, resume_at, route):
    chain.start(invocation)
    for code in steps:
        chain.ran(code)
    chain.halt(halted, reason)
    finished = chain.finish()
    assert finished["run_dir_kept"] is True
    out = chain.resume()
    assert (out["status"], out["offer"], out["kind"], out["repair"]) == ("offer", "repair", "quality", repair)
    assert out["halted_on"]["code"] == halted and out["halted_on"]["reason"] == reason
    assert (out["resume_at"]["code"], out["resume_at"]["index"]) == resume_at
    assert (out["route"], out["user_action"]) == (route, mod.USER_ACTIONS[repair])
    # The summary at the halt names the same next action the activation offers.
    assert {key: finished[key] for key in mod.NEXT_ACTION_KEYS} == {key: out[key] for key in mod.NEXT_ACTION_KEYS}


def test_a_pass_with_drift_verdict_spelled_as_the_record_does_is_the_same_halt(chain):
    _halt_forge_auto_at_ts(chain, "PASS_WITH_DRIFT")
    assert chain.resume()["repair"] == "retest-at-pinned-commit"


def test_an_error_halt_offers_a_resume_at_the_halted_step(chain):
    chain.start(FORGE_AUTO)
    chain.ran("AN")
    chain.ran("BS")
    chain.halt("CS", "helper-missing")
    out = chain.resume()
    assert (out["offer"], out["kind"], out["repair"]) == ("resume", "error", None)
    assert out["resume_at"] == {"index": 2, "code": "CS"}
    assert out["route"] == "resume at CS: CS TS EX at the recorded threshold of 90"


def test_resume_prints_when_the_journal_started_and_was_last_written(chain):
    """#1169: an `interrupted` chain may still run in another session, so the offer carries the journal file's own
    `started_at` and `updated_at`, which each `step` moves; `finish` prints the same next action without them."""
    chain.start(FORGE_AUTO)
    chain.ran("AN")
    first = chain.resume()
    written = chain.data()
    assert first["kind"] == "interrupted"
    assert (first["started_at"], first["updated_at"]) == (written["started_at"], written["updated_at"])
    chain.ran("BS")
    later = chain.resume()  # forge-auto stopped after AN and BS
    assert (later["kind"], later["started_at"]) == ("interrupted", first["started_at"])
    assert later["updated_at"] == chain.data()["updated_at"] and later["updated_at"] > first["updated_at"]
    chain.halt("CS", "helper-missing")
    finished = chain.finish()
    error = chain.resume()
    written = chain.data()
    assert error["kind"] == "error"
    assert (error["started_at"], error["updated_at"]) == (written["started_at"], written["updated_at"])
    assert {key: finished[key] for key in mod.NEXT_ACTION_KEYS} == {key: error[key] for key in mod.NEXT_ACTION_KEYS}
    assert "started_at" not in finished and "updated_at" not in finished


def test_resume_prints_null_for_a_time_the_journal_lacks(chain):
    chain.start("QS[cognee] TS EX")
    journal = chain.data()
    del journal["started_at"], journal["updated_at"]
    chain.journal.write_bytes(json.dumps(journal).encode("utf-8"))
    out = chain.resume()
    assert (out["status"], out["started_at"], out["updated_at"]) == ("offer", None, None)


def _resume_section() -> str:
    return _read(PIPELINE_MODE).split("## Resume", 1)[1].split("\n## ", 1)[0]


def _resume_binding(headless: bool, offer_fresh_session: bool = False) -> str:
    """The `{pipeline_sessions}` the Resume paragraph binds before its `reopen` call: headless, else interactive
    with the `offer_fresh_session` preference, else interactive (the default)."""
    m = re.search(r"bind `\{pipeline_sessions\}` as step 3 does \(`(\w+)` for a headless start, else `(\w+)` when "
                  r"`derived\.offer_fresh_session` is true, else `(\w+)`;", _resume_section())
    assert m, "the Resume paragraph binds no session policy"
    return m.group(1 if headless else 2 if offer_fresh_session else 3)


def _start_binding(headless: bool, offer_fresh_session: bool = False) -> str:
    """The `{pipeline_sessions}` step 3 binds before step 4's `start` call, read from pipeline-mode.md."""
    step3 = _read(PIPELINE_MODE).split("3. **Force `{headless_mode}` = true**", 1)[1].split("\n4. ", 1)[0]
    m = re.search(r"First bind `\{pipeline_sessions\}`, how the chain spreads over sessions: `(\w+)` when the "
                  r"`\{headless_mode\}` On Activation step 4 resolved is true \([^)]*\); else `(\w+)` when On "
                  r"Activation step 2's `derived\.offer_fresh_session` is true \([^)]*\); else `(\w+)` \(", step3)
    assert m, "step 3 binds no session policy"
    return m.group(1 if headless else 2 if offer_fresh_session else 3)


def test_a_headless_resume_the_user_must_act_on_first_leaves_the_offer(chain):
    """#1169: `/skf-forger resume --headless` on an offer with a `user_action` writes the failed pipeline result
    as step 1 does, with no journal and no step, so the offer stands for the next start."""
    assert "the halt reason `user-action-required: <user_action>`" in _resume_section()
    _halt_forge_auto_at_ts(chain, "INCONCLUSIVE")
    chain.finish()
    offer = chain.resume()
    assert offer["user_action"] == mod.USER_ACTIONS["add-evidence"]
    chain.clock.tick(3600)
    reason = f"user-action-required: {offer['user_action']}"
    out = chain.cli(*_from_file(_pipeline_mode_calls()["parse-halt"], {"{sidecar_path}": str(chain.sidecar)},
                                reason + "\n", chain.root / "input"))
    assert (out["pipeline_status"], out["halt_reason"]) == ("failed", reason)
    assert json.loads(_read(chain.sidecar / "pipeline-result-latest.json"))["summary"]["steps"] == []
    again = chain.resume()
    assert (again["status"], again["journal"], again["route"]) == ("offer", offer["journal"], offer["route"])


def test_a_headless_resume_with_no_offer_writes_its_failed_result(chain):
    """#1169: `resume` with no offer halts **Nothing to resume.**; headless, it first writes the failed result."""
    assert "the halt reason `nothing-to-resume: <message>`" in _resume_section()
    none = chain.resume()
    assert none["status"] == "none"
    reason = f"nothing-to-resume: {none['message']}"
    out = chain.cli(*_from_file(_pipeline_mode_calls()["parse-halt"], {"{sidecar_path}": str(chain.sidecar)},
                                reason + "\n", chain.root / "input"))
    assert (out["pipeline_status"], out["halt_reason"]) == ("failed", reason)


def _reopen_values(chain, offer: dict) -> dict[str, str]:
    """What fills the documented `reopen` call after a headless `offer`."""
    return {"<journal>": offer["journal"], "{pipeline_sessions}": _resume_binding(headless=True),
            "{forge_data_folder}": str(chain.forge), "{skills_output_folder}": str(chain.skills)}


def test_a_headless_resume_whose_reopen_fails_writes_its_failed_result(chain):
    """#1169: a `reopen` that fails (here the run folder went between the offer and the pick) halts; headless, it
    first writes the failed pipeline result as step 1 does, with its `message`, so a `claude -p` caller does not
    read an earlier chain's result."""
    reopen = _resume_section().split("`<journal>` is the path the offer named", 1)[1]
    assert ("in `{headless_mode}`, first write the failed pipeline result as step 1 does, with its `message` (or what "
            "it printed, when that is no JSON object) as the halt reason") in reopen
    chain.start(FORGE_AUTO)
    chain.ran("AN")
    offer = chain.resume()
    chain.cli("discard", "--journal", offer["journal"])
    failed = chain.cli(*_argv(_pipeline_mode_calls()["reopen"], _reopen_values(chain, offer)), code=1)
    assert failed["status"] == "error" and failed["message"]
    out = chain.cli(*_from_file(_pipeline_mode_calls()["parse-halt"], {"{sidecar_path}": str(chain.sidecar)},
                                failed["message"] + "\n", chain.root / "input"))
    assert (out["pipeline_status"], out["halt_reason"]) == ("failed", failed["message"])
    written = json.loads(_read(chain.sidecar / "pipeline-result-latest.json"))
    assert (written["summary"]["halt_reason"], written["summary"]["steps"]) == (failed["message"], [])


def test_a_headless_resume_with_no_user_action_reopens_the_chain(chain):
    """#1169: an offer whose `user_action` is null goes on to the documented `reopen` call."""
    assert "A headless offer whose `user_action` is null goes on" in _resume_section()
    chain.start(FORGE_AUTO)
    chain.ran("AN")
    chain.ran("BS")
    offer = chain.resume()
    assert (offer["kind"], offer["user_action"]) == ("interrupted", None)
    out = chain.cli(*_argv(_pipeline_mode_calls()["reopen"], _reopen_values(chain, offer)))
    assert [entry["code"] for entry in out["run"]] == ["CS", "TS", "EX"]


@pytest.mark.parametrize(("invocation", "halted", "reason"), [
    pytest.param(FORGE_AUTO, "AN", "no-skillable-units", id="an-no-units"),
    pytest.param(FORGE_AUTO, "AN", "redirect", id="an-redirect"),
    pytest.param("AS[cocoindex]", "AS", "CRITICAL", id="as-critical-last-step"),
])
def test_a_halt_with_nothing_to_resume_offers_nothing(chain, invocation, halted, reason):
    chain.start(invocation)
    chain.halt(halted, reason)
    out = chain.resume()
    assert (out["status"], out["why"]) == ("none", "nothing-to-resume")
    assert chain.reopen(code=1)["error"] == "nothing-to-resume"


def _later_run_id(run_id: str, seconds: int) -> str:
    stamp = datetime.strptime(run_id[:16], "%Y%m%dT%H%M%SZ") + timedelta(seconds=seconds)
    return f"{stamp.strftime('%Y%m%dT%H%M%SZ')}-0000beef"


def test_a_later_chain_with_a_step_in_its_result_drops_the_offer(chain):
    _halt_forge_auto_at_ts(chain, "FAIL")
    chain.finish()
    latest = chain.sidecar / "pipeline-result-latest.json"
    record = json.loads(_read(latest))
    record["run_id"] = _later_run_id(record["run_id"], 3600)
    latest.write_bytes(json.dumps(record).encode("utf-8"))
    out = chain.resume()
    assert (out["status"], out["why"]) == ("none", "later-pipeline")


def test_a_parse_halt_after_the_chain_keeps_the_offer(chain):
    _halt_forge_auto_at_ts(chain, "FAIL")
    chain.finish()
    chain.clock.tick(3600)
    chain.cli("finish", "--result-dir", chain.sidecar, "--halt-reason", "unknown code TX")
    assert chain.resume()["offer"] == "repair"


def test_a_parse_halt_does_not_bring_back_an_offer_a_later_chain_dropped(chain):
    """A forge-auto halted at TS, a forge-quick then succeeded, and a parse
    halt replaced the latest record: the forge-quick per-run record still
    supersedes the forge-auto journal."""
    _halt_forge_auto_at_ts(chain, "FAIL")
    chain.finish()
    chain.clock.tick(3600)
    _succeed_forge_quick(chain)
    chain.finish()
    assert chain.resume()["why"] == "later-pipeline"
    chain.clock.tick(3600)
    chain.cli("finish", "--result-dir", chain.sidecar, "--halt-reason", "unknown code TX")
    out = chain.resume()
    assert (out["status"], out["why"]) == ("none", "later-pipeline")


def test_the_newest_journal_is_the_one_offered(chain):
    _halt_forge_auto_at_ts(chain, "FAIL")
    older = chain.journal
    chain.clock.tick(3600)
    chain.start("forge-quick cognee")
    out = chain.resume()
    assert Path(out["journal"]) == chain.journal != older
    assert (out["offer"], out["resume_at"]["code"]) == ("resume", "QS")


def test_an_unreadable_newer_journal_is_named_in_warnings(chain):
    _halt_forge_auto_at_ts(chain, "FAIL")
    broken = chain.run_root / "skf-forger-29991231T235959Z-00000000"
    broken.mkdir()
    (broken / "pipeline-journal.json").write_bytes(b"{not json")
    out = chain.resume()
    assert out["offer"] == "repair"
    assert out["warnings"] == [f"journal_unreadable: {(broken / 'pipeline-journal.json').as_posix()}"]


def _test_record(forge: Path, skill: str, version: str | None, **fields) -> None:
    folder = forge / skill / version if version else forge / skill
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "skf-test-skill-result-latest.json").write_bytes(json.dumps(fields).encode("utf-8"))


@pytest.mark.parametrize(("version", "fields", "offered"), [
    pytest.param("1.0.0", {"runId": "20261001T121000Z-1a2b3c4d"}, False, id="run-id-after"),
    pytest.param(None, {"runId": "20261001T121000Z-1a2b3c4d"}, False, id="flat-layout-after"),
    pytest.param("1.0.0", {"timestamp": "2026-10-01T12:10:00Z"}, False, id="timestamp-without-run-id"),
    # The run id comes from the clock; a typed timestamp can be wrong.
    pytest.param("1.0.0", {"timestamp": "2026-10-01T12:10:00Z", "runId": "20261001T120330Z-1a2b3c4d"}, True,
                 id="run-id-wins"),
    pytest.param("1.0.0", {"runId": "20261001T120330Z-1a2b3c4d"}, True, id="the-chains-own-test"),
    pytest.param("1.0.0", {"summary": {"result": "PASS"}}, True, id="no-time"),
    pytest.param("1.0.0", {"timestamp": "0001-01-01T00:00:00+05:00"}, True, id="a-time-before-the-first-in-utc"),
    pytest.param("1.0.0", {"timestamp": "9999-12-31T23:59:59-05:00"}, True, id="a-time-after-the-last-in-utc"),
])
def test_a_test_after_the_journal_drops_the_offer(chain, version, fields, offered):
    _halt_forge_auto_at_ts(chain, "FAIL")  # the halt is recorded at 12:04:00
    _test_record(chain.forge, "hono", version, **fields)
    out = chain.resume()
    assert (out["status"] == "offer") is offered, out
    if not offered:
        assert out["why"] == "tested-after"


def _export_manifest(skills: Path, *, day: str, updated_at: str, v1: bool = False, others=()) -> None:
    skills.mkdir(parents=True, exist_ok=True)

    def entry(last_exported: str) -> dict:
        if v1:
            return {"active_version": "1.0.0", "versions": ["1.0.0"]}
        return {"active_version": "1.0.0",
                "versions": {"1.0.0": {"ides": [], "last_exported": last_exported, "status": "active"}}}

    exports = {"hono": entry(day), **{name: entry(when) for name, when in others}}
    manifest = {"schema_version": "1" if v1 else "2", "exports": exports, "updated_at": updated_at}
    (skills / ".export-manifest.json").write_bytes(json.dumps(manifest).encode("utf-8"))


@pytest.mark.parametrize(("day", "updated_at", "v1", "others", "offered"), [
    pytest.param("2026-10-02", "2026-10-02T08:00:00+00:00", False, (), False, id="next-day"),
    pytest.param("2026-10-01", "2026-10-01T12:30:00+00:00", False, (), False, id="same-day-later-write"),
    pytest.param("2026-10-01", "2026-10-01T09:00:00+00:00", False, (), True, id="same-day-earlier-write"),
    pytest.param("2026-09-15", "2026-10-01T12:30:00+00:00", False, (), True, id="an-earlier-export"),
    pytest.param("", "2026-10-01T12:30:00+00:00", True, (), False, id="v1-manifest-later"),
    # The manifest dates an export by its day only, and any skill's export
    # moves its updated_at: the contracts document this limit.
    pytest.param("2026-10-01", "2026-10-01T12:30:00+00:00", False, (("cognee", "2026-10-01"),), False,
                 id="same-day-another-skills-export-counts-too"),
])
def test_an_export_after_the_journal_drops_the_offer(chain, day, updated_at, v1, others, offered):
    _halt_forge_auto_at_ts(chain, "FAIL")
    _export_manifest(chain.skills, day=day, updated_at=updated_at, v1=v1, others=others)
    out = chain.resume()
    assert (out["status"] == "offer") is offered, out
    if not offered:
        assert out["why"] == "exported-after"


def test_a_skill_no_step_handed_on_comes_from_the_alias_argument(chain):
    """maintain names its skill as an argument: a halt at AS, before any
    step handed a skill_name on, still knows which skill was tested since."""
    chain.start("maintain cocoindex")
    chain.halt("AS", "helper-missing")
    out = chain.resume()
    assert (out["offer"], out["skill_name"]) == ("resume", "cocoindex")
    _test_record(chain.forge, "cocoindex", "0.4.0", runId="20261001T121000Z-1a2b3c4d")
    assert chain.resume()["why"] == "tested-after"


def test_a_repair_takes_a_bracket_skill_name_when_no_step_handed_one_on(chain):
    chain.start("TS[cocoindex] EX")
    chain.halt("TS", "FAIL")
    out = chain.reopen()
    assert [(r["code"], r["target"], r["flags"]) for r in out["run"]] == [
        ("US", "cocoindex", ["--from-test-report"]), ("TS", "cocoindex", []), ("EX", None, [])]


def test_a_quick_skill_names_its_skill_by_the_value_it_hands_on(chain):
    """QS takes a package or a URL: the skill is the name it hands on."""
    chain.start("forge-quick cognee")
    chain.ran("QS", "--set", "skill_name=cognee-sdk")
    chain.halt("TS", "FAIL")
    out = chain.resume()
    assert out["skill_name"] == "cognee-sdk"
    assert out["route"] == "US cognee-sdk --from-test-report, then TS EX"


def test_resume_reads_no_later_activity_without_the_folders(chain):
    _halt_forge_auto_at_ts(chain, "FAIL")
    _test_record(chain.forge, "hono", "1.0.0", runId="20261001T121000Z-1a2b3c4d")
    out = chain.cli("resume", "--run-root", chain.run_root, "--result-dir", chain.sidecar)
    assert out["status"] == "offer"


# --------------------------------------------------------------------------
# reopen and discard: the accepted or the dropped offer
# --------------------------------------------------------------------------


def test_a_repaired_fail_updates_then_tests_at_the_recorded_threshold(chain):
    _halt_forge_auto_at_ts(chain, "FAIL")
    chain.finish()
    out = chain.reopen()
    assert (out["status"], out["offer"], out["repair"], out["alias"], out["skill_name"]) == (
        "ok", "repair", "update-from-test-report", "forge-auto", "hono")
    assert [(r["index"], r["code"], r["target"], r["flags"], r["min"]) for r in out["run"]] == [
        (3, "US", "hono", ["--from-test-report"], None), (4, "TS", None, [], 90), (5, "EX", None, [], None)]
    journal = chain.data()
    assert journal["status"] == "running"
    assert journal["history"] == [{"code": "TS", "reason": "FAIL", "repair": "update-from-test-report",
                                   "at": "2026-10-01T12:06:00Z"}]
    chain.ran("US")
    chain.ran("TS")
    chain.step("EX")
    assert chain.finish()["pipeline_status"] == "success"
    assert not chain.journal.parent.exists()
    assert chain.resume()["status"] == "none"


def test_a_reviewed_critical_audit_picks_the_chain_up_after_it(chain):
    """US runs first and no step of this run hands it the skill: it takes
    the journal's skill as its target."""
    chain.start("maintain cocoindex")
    chain.halt("AS", "CRITICAL")
    out = chain.reopen()
    assert [(r["code"], r["target"]) for r in out["run"]] == [("US", "cocoindex"), ("TS", None), ("EX", None)]
    assert (out["args"], out["skill_name"]) == ({"skill_name": "cocoindex"}, "cocoindex")
    assert chain.data()["steps"][0] == {**mod._step_entry("AS"), "status": "completed", "reason": "CRITICAL"}


def test_the_first_step_to_run_takes_the_skill(chain):
    chain.start("forge-quick cognee")
    chain.ran("QS")
    chain.halt("TS", "no-result")
    out = chain.reopen()
    assert [(r["code"], r["target"]) for r in out["run"]] == [("TS", "cognee"), ("EX", None)]


def test_an_interrupted_chain_runs_from_its_first_pending_step(chain):
    chain.start(FORGE_AUTO)
    chain.ran("AN")
    chain.ran("BS")
    out = chain.reopen()
    assert [(r["code"], r["target"]) for r in out["run"]] == [("CS", None), ("TS", None), ("EX", None)]
    assert chain.data()["history"] == []


def test_an_error_halt_reruns_the_step(chain):
    chain.start("forge-quick cognee")
    chain.halt("QS", "target-inaccessible")
    out = chain.reopen()
    assert out["run"][0] == {"index": 0, **mod._step_entry("QS"), **_named("QS")}
    assert out["args"] == {"target": "cognee"}
    assert chain.data()["history"][0]["repair"] is None


def test_discard_drops_a_stopped_chain(chain):
    _halt_forge_auto_at_ts(chain, "FAIL")
    out = chain.cli("discard", "--journal", chain.journal)
    assert (out["status"], out["deleted"], Path(out["run_dir"])) == ("ok", True, chain.journal.parent)
    assert not chain.journal.parent.exists()
    assert chain.resume()["why"] == "no-journal"


def test_discard_removes_a_journal_that_no_longer_loads(chain):
    chain.start("QS TS EX")
    chain.journal.write_bytes(b"{not json")
    assert chain.cli("discard", "--journal", chain.journal)["deleted"] is True
    assert not chain.journal.parent.exists()


def test_discard_leaves_any_other_folder_alone(chain, tmp_path):
    chain.start("QS TS EX")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    moved = elsewhere / "pipeline-journal.json"
    moved.write_bytes(chain.journal.read_bytes())
    out = chain.cli("discard", "--journal", moved, code=1)
    assert out["error"] == "not-deleted"
    assert moved.is_file()


# --------------------------------------------------------------------------
# step --envelope: the step from the envelope line its workflow printed (#1168)
# --------------------------------------------------------------------------

GATE_MOD = _load("skf_pipeline_gate_for_journal", GATE)

# What each code's run prints on success, over a value for every field its schema requires.
SUCCESS = {
    "SF": {"skf_setup": {"status": "success"}},
    "AN": {"status": "success", "mode": "auto", "brief_paths": ["/fd/hono/skill-brief.yaml"],
           "unit_counts": {"confirmed": 1, "skipped": 0, "maybe": 0}, "report_path": "/fd/hono/analysis-report.md",
           "result_path": "/fd/analyze-source-result-20261001-120100.json"},
    "BS": {"status": "success", "brief_path": "/fd/hono/skill-brief.yaml", "skill_name": "hono"},
    "CS": {"status": "success", "summary": {"skill_name": "hono"},
           "result_path": "/fd/hono/1.0.0/create-skill-result-20261001-120300.json"},
    "QS": {"status": "success", "summary": {"skill_name": "cognee"},
           "result_path": "/skills/cognee/0.3.0/cognee/quick-skill-result-20261001-120100.json"},
    "SS": {"status": "success", "skill_name": "acme-stack", "mode": "compose"},
    "US": {"skf_update": {"status": "success", "skill_name": "hono"}},
    "AS": {"status": "success", "skill_name": "cocoindex", "drift_score": "MINOR", "next_workflow": None,
           "upstream_moved": False, "report_path": "/fd/cocoindex/0.4.0/drift-report-20261001-120100.md"},
    "VS": {"status": "success", "overall_verdict": "FEASIBLE", "coverage_percentage": 80,
           "report_path": "/fd/feasibility-report-acme-20261001-120100.md"},
    "RA": {"status": "success", "refined_path": "/out/refined-architecture-acme.md"},
    "TS": {"status": "success", "skill_name": "hono", "verdict": "PASS", "score": 92, "threshold": 90,
           "next_workflow": "export-skill", "report_path": "/fd/hono/1.0.0/test-report-hono-x.md"},
    "EX": {"status": "success"},
    "RS": {"status": "success"},
    "DS": {"status": "success"},
}
# The value each success above hands on.
HANDED = {"AN": {"brief_path": "/fd/hono/skill-brief.yaml"}, "BS": {"brief_path": "/fd/hono/skill-brief.yaml"},
          "CS": {"skill_name": "hono"}, "QS": {"skill_name": "cognee"}, "US": {"skill_name": "hono"},
          "SS": {"skill_name": "acme-stack"}, "RA": {"architecture_doc_path": "/out/refined-architecture-acme.md"}}
# A reason with what a shell would run or unquote: a quote, backticks, `$( )`, double quotes and a backslash.
SHELL_REASON = "the run folder could not be created: can't write `$HOME/x` $(touch pwned) \"quoted\" \\n"


def _schema(code: str) -> dict:
    return json.loads(_read(SCHEMAS / f"skf-{SCHEMA_STEMS[code]}-result-envelope.v1.json"))


def _settings(code: str) -> dict:
    """The emitter's settings in the schema: its envelope `prefix` and `wrapper`."""
    return _schema(code)["$defs"]["skf-envelope"]["const"]


def _status_enum(code: str) -> list:
    schema, wrapper = _schema(code), _settings(code)["wrapper"]
    fields = schema["properties"][wrapper] if wrapper else schema
    return fields["properties"]["status"]["enum"]


def _synthetic(node: dict):
    """A value the schema node accepts: each required key of an object, null wherever null is allowed."""
    if "const" in node:
        return node["const"]
    for key in ("oneOf", "anyOf"):
        if key in node:
            branches = node[key]
            return None if any(b.get("type") == "null" for b in branches) else _synthetic(branches[0])
    if "enum" in node:
        return None if None in node["enum"] else node["enum"][0]
    kind = node.get("type")
    if isinstance(kind, list):
        if "null" in kind:
            return None
        kind = kind[0]
    if kind == "object":
        return {key: _synthetic(node["properties"][key]) for key in node.get("required", [])}
    return {"string": "x", "integer": node.get("minimum", 0), "number": 0, "boolean": False, "array": []}[kind]


def _merged(base, extra):
    if isinstance(base, dict) and isinstance(extra, dict):
        return {**base, **{key: _merged(base.get(key), value) for key, value in extra.items()}}
    return extra


def _line(code: str, payload: dict) -> str:
    """The envelope line a workflow prints for `payload`, which its schema must accept."""
    errors = sorted(Draft202012Validator(_schema(code)).iter_errors(payload), key=str)
    assert not errors, (code, [e.message for e in errors])
    return f"{mod.ENVELOPES[code]}: {json.dumps(payload)}"


def envelope_payload(code: str, **fields) -> dict:
    """A run's envelope for `code`: SUCCESS, with `fields` over it (an object's keys merged one by one)."""
    return _merged(_merged(_synthetic(_schema(code)), SUCCESS[code]), fields)


def envelope(code: str, **fields) -> str:
    return _line(code, envelope_payload(code, **fields))


def test_the_envelopes_are_each_schemas_and_the_gates():
    assert set(mod.ENVELOPES) == set(PARSER.KNOWN_CODES) == set(SCHEMA_STEMS)
    for code, name in mod.ENVELOPES.items():
        assert _schema(code)["title"].split()[0] == _settings(code)["prefix"] == name, code
    assert {code: mod.ENVELOPES[code] for code in GATE_MOD.GATED_CODES} == GATE_MOD.ENVELOPES
    assert mod._ENVELOPE_RE.pattern == GATE_MOD._ENVELOPE_RE.pattern
    # Campaign is a workflow of its own, not a chain code.
    assert "campaign" not in SCHEMA_STEMS.values() and (SCHEMAS / "skf-campaign-result-envelope.v1.json").is_file()


def test_the_status_table_is_each_schemas():
    assert set(mod.COMPLETED_STATUSES) == set(PARSER.KNOWN_CODES) - set(GATED)
    for code, statuses in mod.COMPLETED_STATUSES.items():
        assert "success" in statuses and set(statuses) <= set(_status_enum(code)), code
    assert mod.COMPLETED_STATUSES["US"] == ("success", "no-changes", "detect-only", "dry-run")
    assert all(statuses == ("success",) for code, statuses in mod.COMPLETED_STATUSES.items() if code != "US")
    assert mod.HALT_REASONS == {("CS", "partial"): "zero-exports", ("EX", "dry-run"): "dry-run"}
    for code, status in mod.HALT_REASONS:
        assert status in _status_enum(code) and status not in mod.COMPLETED_STATUSES[code]
    assert mod.PAYLOADS == {code: _settings(code)["wrapper"] for code in SCHEMA_STEMS if _settings(code)["wrapper"]}


def test_the_handoff_fields_are_the_handoffs_and_each_schemas():
    assert set(mod.HANDED_ON_FIELDS) == set(mod.HANDED_ON)
    for code, keys in mod.HANDED_ON_FIELDS.items():
        node = _schema(code)
        for key in keys:
            node = node["properties"][key]
        assert node, (code, keys)
    assert mod.OUTPUT_FIELDS == ("result_path", "report_path")
    for name in mod.OUTPUT_FIELDS:
        assert [code for code in SCHEMA_STEMS if name in _schema(code)["properties"]], name


@pytest.mark.parametrize("code", sorted(PARSER.KNOWN_CODES))
def test_each_codes_envelope_completes_its_step(chain, code):
    """One success per code, from a line its schema accepts: the step completes, hands its value on and
    records the line's result and report paths."""
    chain.start(f"{code}[cognee]")
    payload = envelope_payload(code)
    out = chain.envelope(code, _line(code, payload) + "\n")
    assert (out["recorded"]["code"], out["recorded"]["status"], out["recorded"]["reason"]) == (code, "completed", None)
    assert (out["skipped"], out["next"]) == ([], None)
    assert out["data"] == HANDED.get(code, {})
    if code in GATED:
        assert out["gate"] == GATE_MOD.gate(code, _line(code, payload))
    else:
        assert out["gate"] is None
    paths = [payload[name] for name in mod.OUTPUT_FIELDS if payload.get(name)]
    assert chain.data()["outputs"] == [{"code": code, "path": p} for p in paths]
    _kept_the_step_shape(chain)


# Who a step's warning is about: what its own line names, else the step's bracket.
WARNED = {"AN": "AN[cognee]", "BS": "BS[hono]", "CS": "CS[hono]", "QS": "QS[cognee]", "SS": "SS[acme-stack]",
          "US": "US[hono]", "AS": "AS[cocoindex]", "TS": "TS[hono]", "SF": "SF[cognee]", "VS": "VS[cognee]",
          "RA": "RA[cognee]", "EX": "EX[cognee]", "RS": "RS[cognee]", "DS": "DS[cognee]"}


def _warned(code: str, *texts: str, **fields) -> str:
    """`code`'s success line with `texts` as its `warnings`, in the object that holds the envelope's fields."""
    held = {"warnings": list(texts)}
    return envelope(code, **_merged(fields, {mod.PAYLOADS[code]: held} if code in mod.PAYLOADS else held))


def _without_warnings(value: dict) -> dict:
    return {key: item for key, item in value.items() if key not in ("warnings", "updated_at")}


@pytest.mark.parametrize("code", sorted(PARSER.KNOWN_CODES))
def test_each_codes_warnings_reach_the_pipeline_result_and_decide_nothing(tmp_path, cli, clock, code):
    """One rule for every workflow: its warnings lead with its code and the skill, and nothing else moves."""
    outs, journals, results = [], [], []
    for folder, texts in (("without", ()), ("with", ("part of it was not compared", "the tier is Quick"))):
        clock.now = T0
        chain = Chain(tmp_path / folder, cli, clock)
        chain.start(f"{code}[cognee]")
        outs.append(chain.envelope(code, _warned(code, *texts)))
        journals.append(chain.data())
        chain.finish()
        results.append(json.loads(_read(chain.sidecar / "pipeline-result-latest.json")))
    lead = WARNED[code]
    expected = [f"{lead}: part of it was not compared", f"{lead}: the tier is Quick"]
    assert [j["warnings"] for j in journals] == [[], expected] == [r["warnings"] for r in results]
    assert outs[0]["recorded"] == outs[1]["recorded"] and outs[0]["gate"] == outs[1]["gate"]
    assert outs[0]["next"] == outs[1]["next"] and outs[0]["data"] == outs[1]["data"]
    same = [{key: value for key, value in _without_warnings(j).items() if key != "run_id"} for j in journals]
    assert same[0] == same[1]
    assert [(r["status"], r["summary"]["steps"]) for r in results][0] == (
        results[1]["status"], results[1]["summary"]["steps"])


def test_a_warning_is_kept_once_and_a_blank_one_not_at_all(chain):
    chain.start("maintain cocoindex")
    payload = envelope_payload("AS", drift_score="MINOR", next_workflow="update-skill")
    payload["warnings"] = ["w one", " w one ", "", "  ", 7, None, {"text": "w two"}, "w three"]
    line = f"{mod.ENVELOPES['AS']}: {json.dumps(payload)}"
    out = chain.envelope("AS", line)
    assert (out["recorded"]["status"], out["next"]["code"]) == ("completed", "US")
    assert chain.data()["warnings"] == ["AS[cocoindex]: w one", "AS[cocoindex]: w three"]


def test_the_pipeline_result_keeps_the_paths_its_lines_print(chain, tmp_path, monkeypatch):
    """The one result file with full paths: it lies in the sidecar folder, which git ignores."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    held = (tmp_path / "forge-data" / "cocoindex").as_posix()
    chain.start("maintain cocoindex")
    payload = {**envelope_payload("AS", drift_score="CLEAN", next_workflow=None), "report_path": f"{held}/drift.md",
               "warnings": [f"unconsumed-test-report: {held}/test-report.md"]}
    chain.envelope("AS", f"{mod.ENVELOPES['AS']}: {json.dumps(payload)}")
    chain.finish("--halt-reason", "stopped by the user")
    [latest] = chain.sidecar.glob("pipeline-result-latest.json")
    saved = json.loads(latest.read_text(encoding="utf-8"))
    assert {"type": "report", "path": f"{held}/drift.md"} in saved["outputs"]
    assert saved["warnings"] == [f"AS[cocoindex]: unconsumed-test-report: {held}/test-report.md"]


def test_many_warnings_are_all_kept_in_their_order(chain):
    texts = [f"file {n} was not read" for n in range(3000)]
    chain.start("maintain cocoindex")
    chain.envelope("AS", _warned("AS", *texts, *texts[:5], drift_score="CRITICAL", next_workflow="update-skill"))
    assert chain.data()["warnings"] == [f"AS[cocoindex]: {text}" for text in texts] == chain.finish()["warnings"]


def test_a_warning_that_utf_8_cannot_hold_stops_nothing(chain):
    """The shared emitter prints a file name that is not UTF-8 as an unpaired surrogate: the step completes, and the
    journal and the result hold its escape."""
    emitter = SRC / "bmod-skf" / "scripts" / "skf-emit-result-envelope.py"
    payload = {"status": "success", "brief_path": "/fd/hono/skill-brief.yaml", "skill_name": "hono",
               "warnings": ["docs/caf\udce9.md could not be read"]}
    line = subprocess.run([sys.executable, str(emitter), "emit", "--workflow", "skf-brief-skill"], check=True,
                          input=json.dumps(payload), capture_output=True, encoding="utf-8").stdout
    assert "caf\\udce9.md" in line
    chain.start(f"forge {HONO} hono")
    out = chain.envelope("BS", line)
    assert (out["recorded"]["status"], out["next"]["code"]) == ("completed", "CS")
    kept = ["BS[hono]: docs/caf\\udce9.md could not be read"]
    assert chain.data()["warnings"] == kept
    for code in ("CS", "TS", "EX"):
        chain.envelope(code, envelope(code))
    assert chain.finish()["warnings"] == kept
    assert json.loads(_read(chain.sidecar / "pipeline-result-latest.json"))["warnings"] == kept


def test_a_write_that_fails_on_its_text_leaves_no_temporary_file(tmp_path):
    path = tmp_path / "pipeline-journal.json"
    path.write_text("{}\n", encoding="utf-8")
    with pytest.raises(UnicodeEncodeError):
        mod._write_json(path, {"text": "\udce9"})
    assert [p.name for p in tmp_path.iterdir()] == [path.name] and _read(path) == "{}\n"


@pytest.mark.parametrize("code,fields,lead", [
    pytest.param("RS", {"old_name": "a", "new_name": "b"}, "RS[a]", id="rename"),
    pytest.param("RS", {"old_name": None, "new_name": "b"}, "RS[b]", id="rename-with-no-old-name"),
    pytest.param("DS", {"skill": "a"}, "DS[a]", id="drop"),
    pytest.param("BS", {"skill_name": "unknown"}, "BS", id="brief-with-no-name-yet"),
    pytest.param("AN", {"skill_name": None}, "AN", id="no-name"),
])
@pytest.mark.parametrize("given", [HONO, "docs/arch.md"])
def test_the_label_is_the_skill_the_line_names(code, fields, lead, given):
    journal = {"data": {"skill_name": "other"}, "args": {}, "steps": []}
    line = {**fields, "warnings": ["w"]}
    assert mod.step_warnings(journal, {"code": code, "target": None}, [line]) == [f"{lead}: w"]
    for other in ("AN", "BS", "QS", "RA", "VS"):  # a bracket that names a source or a document
        assert mod.step_warnings(journal, {"code": other, "target": given},
                                 [{"skill_name": "unknown", "warnings": ["w"]}]) == [f"{other}[{given}]: w"]


@pytest.mark.parametrize("held", ["one text", {"a": "b"}, None, 3])
def test_warnings_of_another_shape_stop_nothing(chain, held):
    chain.start("maintain cocoindex")
    payload = {**envelope_payload("AS", drift_score="MINOR"), "warnings": held}
    out = chain.envelope("AS", f"{mod.ENVELOPES['AS']}: {json.dumps(payload)}")
    assert out["recorded"]["status"] == "completed" and chain.data()["warnings"] == []


def test_a_journal_edited_by_hand_still_takes_the_warnings(chain):
    chain.start("maintain cocoindex")
    journal = {**chain.data(), "warnings": [{"text": "mine"}, "mine too"]}
    chain.journal.write_text(json.dumps(journal), encoding="utf-8")
    assert chain.envelope("AS", _warned("AS", "w", drift_score="MINOR"))["recorded"]["status"] == "completed"
    assert chain.data()["warnings"] == [{"text": "mine"}, "mine too", "AS[cocoindex]: w"]


def test_a_steps_warnings_outlive_a_halt_a_skip_and_a_resume(chain):
    """The audit that stops the chain, the one that passes over US, and the steps after a resume all count, in the
    order the steps ran; a step that ran twice says the same thing once."""
    chain.start("maintain cocoindex")
    halted = chain.envelope("AS", _warned("AS", "not compared", drift_score="CRITICAL", next_workflow="update-skill"))
    assert halted["recorded"]["reason"] == "CRITICAL"
    done = chain.finish()
    assert done["warnings"] == ["AS[cocoindex]: not compared"]
    assert (done["pipeline_status"], done["repair"]) == ("failed", "review-drift-report")
    assert chain.reopen()["next"]["code"] == "US"
    chain.envelope("US", _warned("US", "merged by hand", skf_update={"skill_name": "cocoindex"}))
    failed = _warned("TS", "judge missing", skill_name="cocoindex", verdict="FAIL", next_workflow="update-skill",
                     exit_code=2)
    assert chain.envelope("TS", failed)["recorded"]["reason"] == "FAIL"
    chain.finish()
    assert [s["code"] for s in chain.reopen()["run"]] == ["US", "TS", "EX"]
    chain.envelope("US", _warned("US", "merged by hand", skf_update={"skill_name": "cocoindex"}))
    chain.envelope("TS", _warned("TS", "judge missing", "slow", skill_name="cocoindex"))
    chain.envelope("EX", _warned("EX", "no snippet", skills=["cocoindex"]))
    done = chain.finish()
    assert (done["pipeline_status"], done["warnings"]) == ("success", [
        "AS[cocoindex]: not compared", "US[cocoindex]: merged by hand", "TS[cocoindex]: judge missing",
        "TS[cocoindex]: slow", "EX[cocoindex]: no snippet"])

    skipping = Chain(chain.root / "skip", chain.cli, chain.clock)
    skipping.start("maintain cocoindex")
    out = skipping.envelope("AS", _warned("AS", "not compared", drift_score="CLEAN"))
    assert ([s["code"] for s in out["skipped"]], skipping.data()["warnings"]) == (
        ["US"], ["AS[cocoindex]: not compared"])


def test_a_headless_pick_keeps_a_parked_chains_warnings(chain):
    """`resume_took_newest` is set anew on each --newest call: the warnings of the steps stay beside it."""
    _parked(chain, "alpha")
    chain.clock.tick(3600)
    _start_split(chain, "forge-quick beta --split-sessions", sessions="single")
    parked = chain.envelope("QS", _warned("QS", "no docs", summary={"skill_name": "beta"}))
    assert parked["boundary"] == "handoff" and chain.data()["warnings"] == ["QS[beta]: no docs"]
    for _ in range(2):
        chain.cli("reopen", "--journal", chain.journal, "--newest")
        took, kept = chain.data()["warnings"]
        assert took.startswith("resume_took_newest: ") and kept == "QS[beta]: no docs"
    if chain.envelope("TS", _warned("TS", "slow", skill_name="beta"))["boundary"] == "handoff":
        chain.cli("reopen", "--journal", chain.journal, "--newest")
    chain.envelope("EX", _warned("EX", skills=["beta"]))
    took, *kept = chain.finish()["warnings"]
    assert took.startswith("resume_took_newest: ") and kept == ["QS[beta]: no docs", "TS[beta]: slow"]


def test_a_batch_names_each_skill_and_never_the_first_for_all(chain):
    chain.start("AN[/repo] CS TS EX")
    chain.gate("AN", "continue", "--set", "brief_path=/fd/a/skill-brief.yaml",
               "--set", "brief_path=/fd/b/skill-brief.yaml")
    text = "\n".join([_warned("CS", "no docs", summary={"skill_name": "a"}),
                      _warned("CS", "no docs", summary={"skill_name": "b"})])
    chain.envelope("CS", text)
    assert chain.data()["warnings"] == ["CS[a]: no docs", "CS[b]: no docs"]
    journal = {**chain.data(), "warnings": []}
    for fields, lead in (({"skills": ["a", "b"]}, "EX[a, b]"), ({"skills": []}, "EX")):
        payload = json.loads(_warned("EX", "w", **fields).split(": ", 1)[1])
        assert mod.step_warnings(journal, {"code": "EX", "target": None}, [payload]) == [f"{lead}: w"]


def test_a_line_that_names_no_skill_takes_the_journals(chain):
    """A Test Skill run that halted before it read the skill: the chain knows which one it was given."""
    chain.start("forge-quick cognee")
    chain.envelope("QS", _warned("QS"))
    halted = _warned("TS", "tools missing", status="error", skill_name=None, verdict=None, next_workflow=None,
                     halt_reason="helper-missing", exit_code=1)
    assert chain.envelope("TS", halted)["recorded"]["status"] == "halted"
    assert chain.data()["warnings"] == ["TS[cognee]: tools missing"]
    # A code that works on no skill of the chain gets the code alone, also when the chain has one.
    for invocation, before in (("VS RA", ()), ("QS[cognee] VS", ("QS",))):
        chain = Chain(chain.root / "vs", chain.cli, chain.clock)
        chain.start(invocation)
        for code in before:
            chain.envelope(code, envelope(code))
        chain.envelope("VS", _warned("VS", "no PRD"))
        assert chain.data()["warnings"] == ["VS: no PRD"]
    for skills in ("cognee", 3, {"a": 1}, [None, " "]):  # no list of names: the journal's skill
        journal = {"data": {"skill_name": "hono"}, "args": {}, "steps": []}
        assert mod.step_warnings(journal, {"code": "EX", "target": None}, [{"skills": skills, "warnings": ["w"]}]) == [
            "EX[hono]: w"]


def test_the_texts_say_that_the_result_holds_the_steps_warnings():
    [row] = [row for row in _table(_section(_read(CONTRACTS), "## Pipeline State")) if row[0] == "`warnings`"]
    assert "each warning a workflow's envelope line carried, once, led by its code and the skill" in row[1]
    assert ("the one the line names, else what the step's bracket holds, which for a code that works on no named skill "
            "(`AN`, `BS`, `QS`, `RA`, `VS`) is the source or document it was given, else, for `TS`, `EX`, `US` and `AS`, "
            "the chain's skill; the code alone when there is none of these") in row[1]
    assert ("the one the line names, else what the step's bracket holds (for AN, BS, QS, RA and VS the source or document "
            "it was given), else, for TS, EX, US and AS, the journal's skill; the code alone when there is none of these. "
            "A character UTF-8 cannot hold is kept as its escape (`\\udce9`). They decide nothing.") in " ".join(
                mod.__doc__.split())
    assert mod.SKILL_TARGET_CODES == {"TS", "EX", "US", "AS"}
    assert "none of them changes a `status` or a `halt_reason`" in _read(CONTRACTS)
    assert "each other entry of them in one line (one led by a code, such as `AS[hono]: ...`" in _read(PIPELINE_MODE)
    assert "Its `warnings` also hold what each workflow of the chain warned of" in _read(REPO / "docs" / "workflows.md")
    fragment = REPO / "changes" / "pipeline-step-warnings.yaml"  # refused an edit once it is released
    assert not fragment.exists() or ("led by the workflow's code and the skill it worked on (`AS[hono]: ...`), or the source "
                                     "or document it was given (`VS[docs/arch.md]: ...`)") in _read(fragment)


@pytest.mark.parametrize("provenance,code", [({"entries": []}, "SS acme-stack"),
                                             ({"constituents": []}, "SS acme-stack mode=compose")])
def test_the_step_call_names_create_stack_skill_for_a_stack(chain, provenance, code):
    """The folders Pipeline Mode passes reach the gate after AS and after an AN redirect: the message names SS and the
    decision stays. The chain stops before the US step (test_stack_chain.py)."""
    package = chain.skills / "acme-stack" / "1.0.0" / "acme-stack"
    for path, value in ((package / "metadata.json", {"name": "acme-stack", "version": "1.0.0", "skill_type": "stack",
                                                     "generated_by": "create-stack-skill"}),
                        (chain.forge / "acme-stack" / "1.0.0" / "provenance-map.json", provenance)):
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps(value), encoding="utf-8")
    (package / "SKILL.md").write_text("---\nname: acme-stack\n---\n# acme-stack\n", encoding="utf-8")
    _link_active(chain.skills / "acme-stack" / "active", "1.0.0")
    folders = ("--forge-data-folder", chain.forge, "--skills-output-folder", chain.skills, "--sidecar", chain.sidecar)
    chain.start("maintain acme-stack")
    out = chain.envelope("AS", envelope("AS", skill_name="acme-stack", drift_score="MINOR"), *folders)
    assert (out["gate"]["decision"], out["next"]) == ("continue", None)
    assert out["gate"]["message"].endswith(f": run {code} in place of US, with the inputs the stack was built with.")
    chain.start(FORGE_AUTO)
    line = _merged(envelope_payload("AN"), {"status": "redirect", "redirect_to": "US", "skill_name": "acme-stack",
                                            "skill_path": str(package), "brief_paths": []})
    out = chain.envelope("AN", f"{mod.ENVELOPES['AN']}: {json.dumps(line)}", *folders)
    assert (out["recorded"]["reason"], out["next"]) == ("redirect", None)
    assert out["gate"]["message"].endswith(f": run {code}, with the inputs the stack was built with.")
    assert chain.finish()["user_action"].endswith("or SS when it is a stack skill")


def test_a_chain_recorded_from_its_envelopes_keeps_the_journal_shape(chain):
    """#1168's acceptance: every step through --envelope, and the journal is still version 1 with the
    seven step keys."""
    chain.start(FORGE_AUTO)
    for code in ("AN", "BS", "CS", "TS"):
        assert chain.envelope(code, envelope(code))["recorded"]["status"] == "completed", code
    assert chain.envelope("EX", envelope("EX"))["next"] is None
    _kept_the_step_shape(chain)
    assert [s["status"] for s in chain.data()["steps"]] == ["completed"] * 5
    assert chain.finish()["pipeline_status"] == "success"


def test_create_skill_hands_its_skill_to_test_skill(chain):
    chain.start("CS[cognee] TS EX")
    payload = envelope_payload("CS", summary={"skill_name": "cognee"})
    out = chain.envelope("CS", _line("CS", payload))
    assert (out["recorded"]["status"], out["data"]) == ("completed", {"skill_name": "cognee"})
    assert chain.data()["outputs"] == [{"code": "CS", "path": payload["result_path"]}]
    assert (out["next"]["code"], out["next"]["inputs"]) == ("TS", {"skill_name": "cognee"})


def test_a_skill_compiled_with_no_exports_halts_zero_exports(chain):
    """CS reports a zero-export run as `partial`: the chain stops before TS, with the skill recorded, and
    offers to run CS again once the brief is fixed, never at once: the same brief compiles no exports again
    (lane review finding 4), so a headless resume stops with `user-action-required`."""
    chain.start("CS[cognee] TS EX")
    out = chain.envelope("CS", envelope("CS", status="partial", summary={"skill_name": "cognee",
                                                                         "warning": "zero-exports"}))
    assert (out["recorded"]["status"], out["recorded"]["reason"], out["next"]) == ("halted", "zero-exports", None)
    assert out["data"] == {"skill_name": "cognee"}
    done = chain.finish()
    assert (done["offer"], done["kind"], done["repair"], done["resume_at"]) == (
        "repair", "quality", "fix-brief-scope", {"index": 0, "code": "CS"})
    assert done["user_action"] == mod.USER_ACTIONS["fix-brief-scope"]
    assert done["route"] == f"{mod.USER_ACTIONS['fix-brief-scope']}, then CS TS EX"


def _batch_line(skill: str, status: str = "success", **fields) -> str:
    """One brief's line of a CS `--batch` run."""
    return envelope("CS", status=status, summary={"skill_name": skill}, **fields)


def test_a_batch_records_every_brief_and_hands_on_each_skill(chain):
    """Lane review finding 1: a CS `--batch` prints one line per brief, and the step reads each one."""
    chain.start("AN[/repo] CS TS EX")
    chain.gate("AN", "continue", "--set", "brief_path=/fd/a/skill-brief.yaml",
               "--set", "brief_path=/fd/b/skill-brief.yaml")
    text = "\n".join([_batch_line("a"), '{"batch_summary": true, "succeeded": 2}', _batch_line("b")]) + "\n"
    out = chain.envelope("CS", text)
    assert (out["recorded"]["status"], out["data"]["skill_name"]) == ("completed", ["a", "b"])
    assert [o["code"] for o in chain.data()["outputs"]] == ["CS"], "both lines name the same fixture path"
    assert ("After a CS `--batch` run (a `batch` in its `inputs`), hand it every `SKF_CREATE_SKILL_RESULT_JSON` line "
            "the batch printed, one per brief") in _step_d()


def test_a_batch_with_a_failed_brief_halts_with_its_reason(chain):
    """A failed brief before a compiled one is not hidden: the step halts with the failed brief's reason."""
    chain.start("AN[/repo] CS TS EX")
    chain.gate("AN", "continue", "--set", "brief_path=/fd/a/skill-brief.yaml",
               "--set", "brief_path=/fd/b/skill-brief.yaml")
    text = "\n".join([_batch_line("a", "failed", halt_reason="brief-invalid", exit_code=2), _batch_line("b")])
    out = chain.envelope("CS", text)
    assert (out["recorded"]["status"], out["recorded"]["reason"], out["next"]) == ("halted", "brief-invalid", None)
    assert out["data"]["skill_name"] == ["a", "b"]
    assert chain.finish()["pipeline_status"] == "partial"


def test_only_a_batched_code_reads_each_line(chain):
    """Any other code keeps reading its last own line, as the gate does."""
    chain.start("QS[cognee] TS EX")
    text = "\n".join([envelope("QS", status="error", halt_reason="resolution-failure", exit_code=3),
                      envelope("QS", summary={"skill_name": "cognee"})])
    out = chain.envelope("QS", text)
    assert (out["recorded"]["status"], out["data"]) == ("completed", {"skill_name": "cognee"})
    assert mod.BATCHED == {"CS"}


@pytest.mark.parametrize("code", ["EX", "DS", "RS"])
def test_a_dry_run_halts_dry_run(chain, code):
    """A chain takes no --dry-run, so a dry-run line means nothing was written."""
    chain.start(f"{code}[cognee]")
    out = chain.envelope(code, envelope(code, status="dry-run"))
    assert (out["recorded"]["status"], out["recorded"]["reason"]) == ("halted", "dry-run")
    done = chain.finish()
    assert (done["offer"], done["resume_at"]) == ("resume", {"index": 0, "code": code})


@pytest.mark.parametrize("status", ["success", "no-changes", "detect-only", "dry-run"])
def test_an_update_completes_on_each_successful_exit(chain, status):
    chain.start("US[hono] TS EX")
    out = chain.envelope("US", envelope("US", skf_update={"status": status}))
    assert (out["recorded"]["status"], out["data"]) == ("completed", {"skill_name": "hono"})
    assert (out["next"]["code"], out["next"]["inputs"]) == ("TS", {"skill_name": "hono"})


@pytest.mark.parametrize(("code", "fields", "reason"), [
    pytest.param("US", {"skf_update": {"status": "halted-for-workspace-drift",
                                       "error": {"phase": "gap-driven:3", "reason": "the tree moved"}}},
                 "halted-for-workspace-drift: the tree moved", id="us-halted-for"),
    pytest.param("US", {"skf_update": {"status": "blocked"}}, "blocked", id="us-blocked-no-reason"),
    pytest.param("SF", {"skf_setup": {"status": "tier_failure",
                                      "error": {"phase": "step 3:require-tier", "path": "<n/a>",
                                                "reason": "Deep required, Forge detected"}}},
                 "tier_failure: Deep required, Forge detected", id="sf-tier-failure"),
    pytest.param("BS", {"status": "error", "halt_reason": "target-inaccessible", "exit_code": 3,
                        "brief_path": None}, "target-inaccessible", id="bs-halt-reason"),
    pytest.param("CS", {"status": "failed", "halt_reason": "brief-missing", "exit_code": 2},
                 "brief-missing", id="cs-failed"),
    pytest.param("RA", {"status": "error", "halt_reason": "preservation-failed", "exit_code": 5,
                        "refined_path": None, "error": {"phase": "compile:promote", "reason": "a section was lost"}},
                 "preservation-failed", id="ra-halt-reason-wins"),
])
def test_any_other_status_halts_with_the_envelopes_reason(chain, code, fields, reason):
    chain.start("SF QS[x]" if code == "SF" else f"{code}[cognee]")
    out = chain.envelope(code, envelope(code, **fields))
    assert (out["recorded"]["status"], out["recorded"]["reason"], out["next"]) == ("halted", reason, None)
    assert chain.data()["status"] == "halted"


def test_a_line_with_no_status_halts_no_status(chain):
    chain.start("CS[cognee] TS EX")
    out = chain.envelope("CS", f"{mod.ENVELOPES['CS']}: " + json.dumps({"summary": {"skill_name": "cognee"}}))
    assert (out["recorded"]["status"], out["recorded"]["reason"]) == ("halted", "no-status")


def test_analyze_hands_on_every_brief_it_wrote(chain):
    chain.start(FORGE_AUTO)
    briefs = ["/fd/core/skill-brief.yaml", "/fd/cli/skill-brief.yaml"]
    payload = envelope_payload("AN", brief_paths=briefs, unit_counts={"confirmed": 2})
    out = chain.envelope("AN", _line("AN", payload))
    assert (out["recorded"]["status"], out["data"]) == ("completed", {"brief_path": briefs})
    assert chain.data()["outputs"] == [{"code": "AN", "path": payload["result_path"]},
                                       {"code": "AN", "path": payload["report_path"]}]
    assert (out["gate"]["decision"], out["next"]["inputs"]) == ("continue", {"brief_path": briefs, "auto": True})


def test_analyze_below_its_plan_min_halts(chain):
    """The journal hands the gate AN's plan `min`."""
    chain.start("AN[min:2] CS TS EX")
    out = chain.envelope("AN", envelope("AN"))
    assert (out["recorded"]["status"], out["recorded"]["reason"]) == ("halted", "units-below-min")
    assert "at least 2" in out["gate"]["message"]
    assert out["data"] == {"brief_path": "/fd/hono/skill-brief.yaml"}


def test_a_clean_audit_skips_the_update_and_prints_the_gate(chain):
    """The journal hands the gate the next plan code, so a CLEAN audit passes over US."""
    chain.start("maintain cocoindex")
    line = envelope("AS", drift_score="CLEAN")
    out = chain.envelope("AS", line)
    assert (out["recorded"]["status"], out["recorded"]["reason"]) == ("completed", None)
    assert [(s["code"], s["status"], s["reason"]) for s in out["skipped"]] == [("US", "skipped", "CLEAN")]
    assert out["gate"] == GATE_MOD.gate("AS", line, next_code="US") and out["gate"]["message"]
    assert out["next"]["code"] == "TS"


def test_an_audit_that_found_upstream_moved_hands_the_update_its_ref(chain):
    chain.start("maintain cocoindex")
    out = chain.envelope("AS", envelope("AS", upstream_moved=True, upstream_ref="v2", next_workflow="update-skill"))
    assert (out["recorded"]["status"], out["data"]) == ("completed", {"target_ref": "v2"})
    assert out["next"]["inputs"] == {"skill_name": "cocoindex", "target_ref": "v2"}


def test_a_stack_chain_hands_the_refined_document_to_ss_and_its_skill_to_ts(chain):
    """SS composes from the document RA refined, TS tests the stack skill SS wrote, and a FAIL routes the
    repair to that skill."""
    chain.start("VS[docs/arch.md] RA SS TS EX")
    out = chain.envelope("VS", envelope("VS"))
    assert (out["next"]["code"], out["next"]["inputs"]) == ("RA", {"architecture_doc_path": "docs/arch.md"})
    refined = "/out/refined-architecture-acme.md"
    out = chain.envelope("RA", envelope("RA", refined_path=refined))
    assert out["data"] == {"architecture_doc_path": refined}
    assert (out["next"]["code"], out["next"]["inputs"]) == ("SS", {"architecture_doc_path": refined})
    out = chain.envelope("SS", envelope("SS", skill_name="acme-stack"))
    assert (out["next"]["code"], out["next"]["inputs"]) == ("TS", {"skill_name": "acme-stack"})
    out = chain.envelope("TS", envelope("TS", skill_name="acme-stack", verdict="FAIL",
                                        next_workflow="update-skill", exit_code=2))
    assert (out["recorded"]["status"], out["recorded"]["reason"]) == ("halted", "FAIL")
    assert chain.finish()["route"] == "US acme-stack --from-test-report, then TS EX"
    _kept_the_step_shape(chain)


def test_ra_still_takes_the_document_vs_was_given_when_ss_follows(chain):
    chain.start("VS[docs/arch.md] RA SS")
    chain.envelope("VS", envelope("VS"))
    assert chain.data()["data"] == {}
    assert mod.resolve_inputs(chain.data(), 1) == {"architecture_doc_path": "docs/arch.md"}
    assert mod.resolve_inputs(chain.data(), 2) == {}  # SS has nothing until RA hands it the refined document


@pytest.mark.parametrize(("code", "line"), [
    pytest.param("CS", lambda: envelope("TS"), id="ungated"),
    pytest.param("TS", lambda: envelope("CS"), id="gated"),
])
def test_another_workflows_line_halts_wrong_result(chain, code, line):
    chain.start(f"{code}[cognee]")
    out = chain.envelope(code, line())
    assert (out["recorded"]["status"], out["recorded"]["reason"]) == ("halted", "wrong-result")
    assert out["data"] == {} and chain.data()["outputs"] == []


def test_the_last_line_of_the_codes_own_envelope_wins(chain):
    chain.start("QS[cognee] TS EX")
    text = "\n".join(["Pipeline log", envelope("TS"), envelope("QS", status="error", halt_reason="input-invalid",
                                                           exit_code=2, summary={}),
                      envelope("QS", summary={"skill_name": "cognee-sdk"}), "done"])
    out = chain.envelope("QS", text)
    assert (out["recorded"]["status"], out["data"]) == ("completed", {"skill_name": "cognee-sdk"})


@pytest.mark.parametrize("text", ["not an envelope", "SKF_QUICK_SKILL_RESULT_JSON: {not json}", "[1, 2]"],
                         ids=["prose", "broken-json", "not-an-object"])
def test_text_that_is_no_envelope_halts_result_unreadable(chain, text):
    chain.start("QS[cognee] TS EX")
    out = chain.envelope("QS", text)
    assert (out["recorded"]["status"], out["recorded"]["reason"]) == ("halted", "result-unreadable")


def test_a_byte_order_mark_is_dropped(chain):
    chain.start("QS[cognee] TS EX")
    assert chain.envelope("QS", "\ufeff" + envelope("QS"))["recorded"]["status"] == "completed"


@pytest.mark.parametrize("code", ["QS", "AN"])
def test_a_completed_step_whose_line_names_no_handoff_halts_handoff_missing(chain, code):
    """The next workflow would start without its input, and a retry would send the model back to reading
    the envelope by hand. A gated AN halts so too when its gate continues: the AN schema allows a line that
    counts units but lists no brief."""
    if code == "QS":
        chain.start("QS[cognee] TS EX")
        payload = envelope_payload("QS")
        del payload["summary"]["skill_name"]
    else:
        chain.start("AN[min:1] CS TS EX")
        payload = envelope_payload("AN", brief_paths=[])
    out = chain.envelope(code, _line(code, payload))
    assert (out["recorded"]["status"], out["recorded"]["reason"], out["next"]) == ("halted", "handoff-missing", None)
    assert (out["gate"] or {}).get("decision") == (None if code == "QS" else "continue")
    assert chain.data()["status"] == "halted"
    # Running the step again names no value either, so the stop leaves no resume (lane review finding 4).
    done = chain.finish()
    assert (done["offer"], done["repair"], done["route"]) == (
        None, "start-rest-by-hand", f"no resume: {mod.USER_ACTIONS['start-rest-by-hand']}")
    assert done["run_dir_kept"] is False and chain.resume()["status"] == "none"


def test_the_envelopes_value_wins_over_a_typed_one(chain):
    chain.start("QS[cognee] TS EX")
    out = chain.envelope("QS", envelope("QS", summary={"skill_name": "cognee-sdk"}), "--set", "skill_name=typed")
    assert out["data"] == {"skill_name": "cognee-sdk"}
    # A value the line does not name still comes from --set.
    chain.start("QS[cognee] TS EX")
    payload = envelope_payload("QS")
    del payload["summary"]["skill_name"]
    out = chain.envelope("QS", _line("QS", payload), "--set", "skill_name=typed", "--output", "/r/report.md")
    assert (out["recorded"]["status"], out["data"]) == ("completed", {"skill_name": "typed"})
    assert chain.data()["outputs"] == [{"code": "QS", "path": payload["result_path"]},
                                       {"code": "QS", "path": "/r/report.md"}]


def test_a_gate_that_cannot_load_records_nothing(chain, monkeypatch, tmp_path):
    chain.start("forge-quick cognee")
    chain.envelope("QS", envelope("QS"))
    before = chain.journal.read_bytes()
    monkeypatch.setattr(mod, "GATE", tmp_path / "pipeline-gate.py")
    out = chain.envelope("TS", envelope("TS", skill_name="cognee"), rc=1)
    assert (out["status"], out["error"], out["retry"]) == ("error", "gate-missing", False)
    assert "pipeline-gate.py" in out["message"]
    assert chain.journal.read_bytes() == before
    # The chain stops, and step 5 records the stop with the error's message.
    done = chain.cli("finish", "--journal", chain.journal, "--result-dir", chain.sidecar, "--halt-reason", "-",
                     stdin=out["message"] + "\n")
    assert (done["pipeline_status"], done["halt_reason"], done["halted_on"]["code"]) == (
        "partial", out["message"], "TS")
    # A code with no gate does not need it.
    chain.start("forge-quick cognee")
    assert chain.envelope("QS", envelope("QS"))["recorded"]["status"] == "completed"


BROKEN = {"empty": "", "cut-off": "def (", "raises": "raise RuntimeError('half an install')"}


@pytest.mark.parametrize("severity", ["CLEAN", "MINOR"])
@pytest.mark.parametrize("how", BROKEN)
@pytest.mark.parametrize("name", ["pipeline-gate.py", "forge-status.py"])
def test_a_broken_gate_stops_the_chain_in_one_line(chain, monkeypatch, tmp_path, name, how, severity):
    """After AS, `maintain` ended in a traceback. A forge-status.py Python cannot parse still costs its look-ups alone."""
    scripts = tmp_path / "scripts"
    shutil.copytree(SCRIPT.parent, scripts, ignore=shutil.ignore_patterns("__pycache__"))
    (scripts / name).write_text(BROKEN[how], encoding="utf-8")
    monkeypatch.setattr(mod, "GATE", scripts / "pipeline-gate.py")
    chain.start("maintain hono")
    before = chain.journal.read_bytes()
    goes_on = (name, how) == ("forge-status.py", "cut-off")
    out = chain.envelope("AS", envelope("AS", skill_name="hono", drift_score=severity, next_workflow=None),
                         "--forge-data-folder", chain.forge, "--skills-output-folder", chain.skills,
                         "--sidecar", chain.sidecar, rc=0 if goes_on else 1)
    if goes_on:
        assert out["recorded"]["status"] == "completed"
        return
    assert (out["status"], out["error"], out["retry"]) == ("error", "gate-missing", False)
    assert name in out["message"] and str(scripts) in out["message"] and "\n" not in out["message"]
    assert chain.journal.read_bytes() == before


def test_the_journal_loads_the_gate_only_when_a_step_needs_it():
    """forge-status.py imports the journal: the gate loads in `step --envelope` for a gated code, and before a US to
    say whether its skill is a stack, never at import (a gate gone missing breaks no import and no other step, above)."""
    source = _read(SCRIPT)
    calls = [m.start() for m in re.finditer(r"(?<!def )_load_gate\(\)", source)]
    places = [source.index(f"def {name}(") for name in ("_stop_for_a_stack", "cmd_step", "_claim_result_path")]
    assert len(calls) == 2 and places[0] < calls[0] < places[1] < calls[1] < places[2]


def test_step_prints_the_decision_it_recorded(chain):
    chain.start("forge-quick cognee")
    assert chain.step("QS", "completed", "--set", "skill_name=cognee")["gate"] is None
    out = chain.gate("TS", "halt", reason="FAIL")
    assert (out["gate"]["code"], out["gate"]["decision"], out["gate"]["reason"]) == ("TS", "halt", "FAIL")


def test_a_reason_on_stdin_is_recorded_as_given(chain):
    chain.start("SF QS[cognee] TS EX")
    out = chain.cli("step", "--journal", chain.journal, "--code", "SF", "--status", "halted", "--reason", "-",
                    stdin=SHELL_REASON + "\n")
    assert (out["recorded"]["status"], out["recorded"]["reason"]) == ("halted", SHELL_REASON)
    chain.start("SF QS[cognee] TS EX")
    out = chain.cli("step", "--journal", chain.journal, "--code", "SF", "--status", "halted", "--reason", "-",
                    stdin="\n", code=1)
    assert (out["error"], out["retry"]) == ("reason-missing", True)


@pytest.mark.parametrize("how", ["--gate", "--envelope"])
def test_a_reason_on_stdin_goes_only_with_status(chain, capsys, monkeypatch, how):
    """--gate and --envelope read stdin themselves: `--reason -` with them is a usage error, and nothing
    is recorded."""
    chain.start("forge-quick cognee")
    chain.envelope("QS", envelope("QS"))
    before = chain.journal.read_bytes()
    monkeypatch.setattr(sys, "stdin", io.StringIO(envelope("TS", skill_name="cognee")))
    with pytest.raises(SystemExit) as stopped:
        mod.main(["step", "--journal", str(chain.journal), "--code", "TS", how, "--reason", "-"])
    assert stopped.value.code == 2
    printed = capsys.readouterr()
    assert printed.out == "" and "--reason" in printed.err
    assert chain.journal.read_bytes() == before


def test_finish_reads_the_halt_reason_on_stdin(chain):
    chain.start("QS TS EX")
    chain.ran("QS")
    finish = ("finish", "--journal", chain.journal, "--result-dir", chain.sidecar, "--halt-reason", "-")
    out = chain.cli(*finish, stdin="\n", code=1)  # an empty heredoc is no reason
    assert (out["error"], out["retry"]) == ("unfinished", True)
    out = chain.cli(*finish, stdin=SHELL_REASON + "\n")
    assert (out["pipeline_status"], out["halt_reason"]) == ("partial", SHELL_REASON)
    assert chain.data()["steps"][1] == {**mod._step_entry("TS"), "status": "halted", "reason": SHELL_REASON}


def test_finish_with_an_empty_reason_heredoc_records_the_stop_a_step_recorded(chain):
    chain.start("forge-quick cognee")
    chain.envelope("QS", envelope("QS"))
    chain.envelope("TS", envelope("TS", skill_name="cognee", verdict="FAIL", next_workflow="update-skill",
                                  exit_code=2))
    out = chain.cli("finish", "--journal", chain.journal, "--result-dir", chain.sidecar, "--halt-reason", "-",
                    stdin="")
    assert (out["pipeline_status"], out["halt_reason"]) == ("partial", "FAIL")
    out = chain.cli("finish", "--result-dir", chain.sidecar, "--halt-reason", "-", stdin="unknown code TX\n")
    assert (out["pipeline_status"], out["halt_reason"]) == ("failed", "unknown code TX")
    out = chain.cli("finish", "--result-dir", chain.sidecar, "--halt-reason", "-", stdin="", code=1)
    assert (out["error"], out["retry"]) == ("reason-missing", True)


def _run_bytes(*argv: str, stdin: bytes) -> dict:
    p = subprocess.run([sys.executable, str(SCRIPT), *argv], input=stdin, capture_output=True, timeout=60)
    assert p.returncode == 0, p.stdout + p.stderr
    return json.loads(p.stdout.decode("utf-8"))


@pytest.mark.parametrize("code", ["QS", "TS"])
def test_a_line_read_from_a_real_stdin_drops_a_bom_and_refuses_bytes_that_are_not_utf8(tmp_path, code):
    started = _run("start", "--run-root", str(tmp_path / "runs"), stdin=f"{code}[cognee]\n")
    step = ("step", "--journal", started["journal"], "--code", code, "--envelope")
    line = envelope(code, **({"skill_name": "cognee"} if code == "TS" else {}))
    out = _run_bytes(*step, stdin=b"\xef\xbb\xbf" + line.encode("utf-8") + b"\n")
    assert out["recorded"]["status"] == "completed"
    started = _run("start", "--run-root", str(tmp_path / "runs"), stdin=f"{code}[cognee]\n")
    step = ("step", "--journal", started["journal"], "--code", code, "--envelope")
    out = _run_bytes(*step, stdin=line.encode("utf-8").replace(b"cognee", b"cogn\xe9e"))
    assert (out["recorded"]["status"], out["recorded"]["reason"]) == ("halted", "result-unreadable")


# --------------------------------------------------------------------------
# The script matches the contracts it keeps
# --------------------------------------------------------------------------


def _section(text: str, heading: str) -> str:
    m = re.search(rf"^{re.escape(heading)}\s*$(.*?)(?=^#{{2,3}} |\Z)", text, re.M | re.S)
    assert m, f"section {heading!r} not found"
    return m.group(1)


def _table(section: str) -> list[list[str]]:
    rows = [[c.strip() for c in line.strip().strip("|").split("|")]
            for line in section.splitlines() if line.startswith("| ")]
    return [r for r in rows[1:] if not set("".join(r)) <= set("-: ")]


def test_every_quality_reason_is_one_a_halt_gives():
    gate = _read(GATE)
    gate_mod = _load("skf_pipeline_gate", GATE)
    ts = {v.lower() for v in gate_mod.TS_VERDICTS.values()} | {"workspace-drift"}
    for code, reason in mod.REPAIRS:
        if code == "TS":
            assert reason in ts, reason
        elif code == "AS":
            assert reason.upper() in gate_mod.AS_SEVERITIES
        elif reason == "handoff-missing":
            assert code in mod.HANDED_ON, code  # `step --envelope`'s own halt
        elif (code, reason) == ("CS", "zero-exports"):
            assert mod.HALT_REASONS[("CS", "partial")] == reason
        else:
            assert f'"{reason}"' in gate, (code, reason)
    assert "workspace-drift" in json.loads(_read(TEST_SKILL_SCHEMA))["properties"]["halt_reason"]["enum"]


def test_the_gated_codes_and_decisions_are_the_gates():
    gate_mod = _load("skf_pipeline_gate", GATE)
    assert mod.GATED == set(gate_mod.GATED_CODES)
    for decision in mod.DECISIONS:
        assert f'"{decision}"' in _read(GATE), decision


def test_the_repair_routes_table_is_the_scripts():
    rows = _table(_section(_read(CONTRACTS), "### Repair Routes"))
    table, actions, by_hand = {}, {}, {}
    [stack] = [row for row in rows if row[2] == f"`{mod.REBUILD}`"]  # by the skill, not by a reason of REPAIRS
    assert stack[0] == "AS, US, TS" and stack[3].replace("`", "") == mod.USER_ACTIONS[mod.REBUILD]
    for codes, reasons, repair, user_action, pickup in (row for row in rows if row is not stack):
        where = None if pickup == "no resume" else "next" if pickup.startswith("the step after") else "same"
        if where == "same":
            assert pickup.startswith(codes), pickup
        repair = repair.strip("`")
        for code in codes.split(", "):
            for reason in re.findall(r"`([^`]+)`", reasons):
                routes = by_hand if repair == mod.BY_HAND[0] else table
                routes[(code, reason.lower().replace("_", "-"))] = (repair, where)
        actions[repair] = None if user_action.startswith("none:") else user_action.replace("`", "")
    assert table == mod.REPAIRS
    stops = {reason for reason, route in mod._load_loop().ROUTES.items() if route == "stop"}
    assert by_hand == {("TS", reason): mod.BY_HAND for reason in {"fail"} | stops}  # a FAIL a repair loop ended on
    assert {**actions, mod.REBUILD: mod.USER_ACTIONS[mod.REBUILD]} == mod.USER_ACTIONS
    fail = next(r for r in rows if r[1] == "`FAIL`")
    assert "`US <skill> --from-test-report`" in fail[3]
    assert mod.REPAIR_STEPS == {"update-from-test-report": ("US", ("--from-test-report",))}


def _step_d() -> str:
    """pipeline-mode.md step 4d, which records each step (#1168: the circuit breaker and the record in one)."""
    return _read(PIPELINE_MODE).split("   - d. **Record the step**", 1)[1].split("   - e. **", 1)[0]


def test_the_handoffs_are_data_flow_values_step_d_names():
    rows = _table(_section(_read(CONTRACTS), "## Data Flow"))
    rule = next(sentence for sentence in _step_d().split(". ") if "hands on" in sentence)
    for code, name in mod.HANDED_ON.items():
        assert any(row[0] == code for row in rows), code
        assert re.search(rf"\b{code}\b", rule) and f"`{name}=<" in rule, (code, name)


def test_the_data_flow_map_is_the_data_flow_table():
    """#1167: DATA_FLOW has one key per Data Flow row, each value an input the row names, and every
    handoff a code records reaches each code its rows hand it to. #1168: RA hands SS the refined
    document, and SS hands TS and EX its skill."""
    rows = _table(_section(_read(CONTRACTS), "## Data Flow"))
    pairs = [(row[0], row[1]) for row in rows]
    assert list(mod.DATA_FLOW) == pairs and len(pairs) == 14
    assert pairs[-4:] == [("VS", "RA"), ("RA", "SS"), ("SS", "TS"), ("SS", "EX")]
    assert {"SS", "RA"} <= set(mod.HANDED_ON) and {"SS", "RA"} <= {source for source, _ in pairs}
    for row in rows:
        text = " ".join(row[2:])
        for name in mod.DATA_FLOW[(row[0], row[1])]:
            assert name in text or name.replace("_", " ") in text, (row[:2], name)
    for code, name in mod.HANDED_ON.items():
        taken = [names for (source, _), names in mod.DATA_FLOW.items() if source == code]
        assert taken and all(name in names for names in taken), (code, name)


def test_the_contracts_name_the_status_rules_and_the_stack_handoffs():
    """#1168: the Circuit Breakers intro and the CS and EX rows state the statuses the journal reads, and
    the Data Flow rows the values RA and SS hand on, as the script keeps them."""
    contracts = _read(CONTRACTS)
    section = _section(contracts, "## Circuit Breakers")
    rows = {row[0]: " ".join(row[1:]) for row in _table(section)}
    for (code, status), reason in mod.HALT_REASONS.items():
        assert f"`{status}` halts with `{reason}`" in rows[code], code
    intro = section.split("| Workflow |", 1)[0]
    for token in ("`pipeline-journal.py step --envelope`", "`pipeline-gate.py`", "`skf_setup.status` for SF",
                  "`skf_update.status` for US", "followed by `: <error.reason>`",
                  *(f"`{status}`" for status in mod.COMPLETED_STATUSES["US"])):
        assert token in intro, token
    flow = {(row[0], row[1]): " ".join(row[2:]) for row in _table(_section(contracts, "## Data Flow"))}
    assert ("`refined_path` from `SKF_REFINE_ARCHITECTURE_RESULT_JSON` as SS's `architecture_doc_path`, which runs "
            "SS in compose mode") in flow[("RA", "SS")]
    for to in ("TS", "EX"):
        assert "the `skill_name` from `SKF_STACK_RESULT_JSON`" in flow[("SS", to)], to
    assert "`pipeline-journal.py step --envelope` records it" in flow[("AS", "US")]
    [bullet] = [line for line in _read(REPO / "docs" / "workflows.md").splitlines()
                if line.startswith("- **Circuit breakers**")]
    assert "CS hits a hard error or compiles a skill with no exports" in bullet


def test_step_d_leaves_the_audits_ref_to_the_gate():
    """No --set copies AS's upstream_ref by hand: `step --envelope` records the gate's handoff."""
    text = _read(PIPELINE_MODE)
    record = _step_d()
    assert "target_ref=<upstream_ref>" not in record and "upstream_ref" not in record
    assert ("AS's `target_ref` is the gate's: when upstream moved, the gate names it in its `handoff`, and "
            "`step --envelope` records it.") in record
    resolve = text.split("   - b. **Resolve inputs**", 1)[1].split("   - c. **", 1)[0]
    assert "a `target_ref` (AS hands it on when upstream moved) goes to US as `--target-ref <target_ref>`" in resolve


def test_the_pipeline_state_table_names_every_journal_field(chain):
    rows = _table(_section(_read(CONTRACTS), "## Pipeline State"))
    fields = [name for row in rows for name in re.findall(r"`([a-z_]+)`", row[0])]
    chain.start("TS[cognee] EX --repair=gaps")
    assert fields == [*chain.data(), "rebuild"]  # which only a chain stopped for a stack skill has (test_stack_chain.py)
    chain.start("QS TS EX")  # the repair loop's field is in no other chain
    assert fields == [*chain.data(), "repair", "rebuild"]


def test_the_step_shape_is_the_one_the_contracts_show():
    state = _section(_read(CONTRACTS), "## Pipeline State")
    example = json.loads(re.search(r"```json\n(.+?)\n```", state, re.S).group(1))
    assert list(example) == list(mod._step_entry("TS")) == STEP_KEYS
    for status in mod.STEP_STATUSES:
        assert f"`{status}`" in state, status


def test_the_pipeline_result_example_has_the_shape_finish_writes(chain):
    chain.start("QS TS EX")
    chain.halt("QS", "target-inaccessible")
    chain.finish()
    written = _latest(chain)
    section = _section(_read(CONTRACTS), "## Pipeline Result")
    example = json.loads(re.search(r"```json\n(.+?)\n```", section, re.S).group(1))
    assert list(example) == list(written) == _schema_keys()
    assert list(example["summary"]) == list(written["summary"])
    assert all(list(s) == STEP_KEYS for s in example["summary"]["steps"])
    for status in ("success", "partial", "failed"):
        assert f"`{status}`" in section, status


def test_a_chain_cut_off_before_finish_leaves_the_earlier_result(chain):
    """Only `finish` writes the pipeline result, so a chain cut off mid-step (an agent that ended its turn
    under `claude -p`) leaves the previous chain's copy in place, as pipeline-contracts.md says: a caller reads
    the envelope lines the chain's workflows print, never this file in their place."""
    chain.start("QS[cognee] TS")
    chain.ran("QS")
    chain.ran("TS")
    chain.finish()
    earlier = _latest(chain)
    chain.clock.tick(3600)
    chain.start("QS[cognee] TS")
    chain.ran("QS")
    assert _latest(chain) == earlier
    section = _section(_read(CONTRACTS), "## Pipeline Result")
    for token in ("which holds the last chain, or attempt, that reached `finish`",
                  "A chain cut off before `finish` writes none, so the file may describe an earlier chain or an "
                  "earlier attempt of this one: a caller reads the envelope lines the chain's workflows print, never "
                  "this file in their place."):
        assert token in section, token
    assert "the file consumers read" not in section and "`run_id` is its own chain's" not in section


@pytest.mark.parametrize("code", sorted(PARSER.KNOWN_CODES))
def test_a_workflow_with_no_result_line_halts_no_result(chain, code):
    """pipeline-mode.md step d leaves the heredoc empty for a workflow that printed no envelope line: the
    journal records it `halted` with `no-result`, gated or not, and offers to run that step again."""
    chain.start(f"{code}[cognee]")
    out = chain.envelope(code, "")
    assert (out["recorded"]["status"], out["recorded"]["reason"], out["next"]) == ("halted", "no-result", None)
    if code in GATED:
        assert (out["gate"]["decision"], out["gate"]["reason"]) == ("halt", "no-result")
    else:
        assert out["gate"] is None
    done = chain.finish()
    assert (done["pipeline_status"], done["halt_reason"], done["offer"], done["kind"]) == (
        "failed", "no-result", "resume", "error")
    flow = " ".join(_step_d().split())
    assert ("A workflow that printed no envelope line has no result to read, whatever the process exit code: it "
            "was cut off, or could not write its result, so leave the heredoc empty: the step is recorded "
            "`halted` with `no-result`.") in flow


def test_the_run_id_and_the_record_names_are_the_shared_helpers(tmp_path):
    """pipeline-journal.py loads no shared script and keeps its own copy of
    skf-run-lock.py's run id and the emitter's per-run record name."""
    lock = _load("skf_run_lock", SRC / "bmod-skf" / "scripts" / "skf-run-lock.py")
    emitter = _load("skf_emit_result_envelope", SRC / "bmod-skf" / "scripts" / "skf-emit-result-envelope.py")
    assert mod._RUN_ID_RE.pattern == lock.RUN_ID_RE.pattern
    assert mod.new_run_id(T0)[:17] == lock.new_run_id(T0)[:17] == "20261001T120000Z-"
    _, stamp = emitter._stamps(int(T0.timestamp()))
    assert stamp == T0.strftime(mod.FILE_STAMP_FORMAT) == mod._file_stamp(mod.new_run_id(T0))
    ours, theirs = tmp_path / "ours", tmp_path / "theirs"
    ours.mkdir()
    theirs.mkdir()
    names = [(mod._claim_result_path(ours, stamp).name,
              emitter._claim_result_path(theirs, mod.RESULT_STEM, stamp).name) for _ in range(3)]
    assert [a for a, _ in names] == [b for _, b in names] == [
        "pipeline-result-20261001-120000.json", "pipeline-result-20261001-120000-2.json",
        "pipeline-result-20261001-120000-3.json"]


# --------------------------------------------------------------------------
# The prose calls run as written
# --------------------------------------------------------------------------


def _run(*argv: str, stdin: str = "", rc: int | None = 0) -> dict:
    p = subprocess.run([sys.executable, str(SCRIPT), *argv], input=stdin, capture_output=True,
                       text=True, encoding="utf-8", timeout=60)
    assert rc is None or p.returncode == rc, p.stdout + p.stderr
    return json.loads(p.stdout)


def _argv(call: str, values: dict[str, str]) -> list[str]:
    """A documented call's words after the script, placeholders filled in."""
    words = shlex.split(call)
    assert words[:3] == ["uv", "run", "{skill-root}/scripts/pipeline-journal.py"], words
    out = []
    for word in words[3:]:
        for placeholder, value in values.items():
            word = word.replace(placeholder, value)
        assert not re.search(r"[{<][a-z_ |-]+[}>]", word), word
        out.append(word)
    return out


def _from_file(call: str, values: dict[str, str], text: str, folder: Path) -> list[str]:
    """_argv of a call that reads --input-file, once `text` is in the file it names under `{input_dir}`, `folder`."""
    folder.mkdir(parents=True, exist_ok=True)
    argv = _argv(call, {**values, "{input_dir}": str(folder)})
    Path(argv[argv.index("--input-file") + 1]).write_bytes(text.encode("utf-8"))
    return argv


def _heredoc_call(text: str, pattern: str) -> tuple[str, str, str]:
    """A documented journal call over a quoted heredoc: (the call, its delimiter, its one placeholder line)."""
    m = re.search(rf"```bash\n\s*(uv run \"\{{skill-root\}}/scripts/pipeline-journal\.py\" {pattern}) <<'(\w+)'\n\s*(<[^>\n]+>)\n\s*\2\n",
                  text)
    assert m, f"pipeline-mode.md shows no {pattern!r} call over a quoted heredoc"
    return m.group(1), m.group(2), m.group(3)


def _journal_step_of_activation() -> str:
    text = _read(FORGER_SKILL)
    return text[text.index("5. **Read the pipeline journal**"):text.index("6. **Greet, then dispatch or wait.**")]


def _pipeline_mode_calls() -> dict[str, str]:
    """pipeline-mode.md's documented journal calls, by name, and the envelope heredoc's placeholder as
    `envelope-stdin`. `finish` is step 5's call without its optional reason, `finish-reason` with it."""
    text = _read(PIPELINE_MODE)
    calls = {}
    calls["envelope"], _, calls["envelope-stdin"] = _heredoc_call(text, r"step .+?--envelope")
    for name, pattern in (("start", r"start .+"), ("status", r"step .+?--status halted .+"),
                          ("finish", r"finish --journal .+"), ("parse-halt", r"finish --result-dir .+")):
        [calls[name]] = re.findall(rf"^\s*(uv run \"\{{skill-root\}}/scripts/pipeline-journal\.py\" {pattern})$", text,
                                   re.M)
    base, optional = re.fullmatch(r"(.+) \[(--halt-reason - .+)\]", calls["finish"]).groups()
    calls["finish"], calls["finish-reason"] = base, f"{base} {optional}"
    [calls["reopen"]] = re.findall(r"^\s*(uv run \"\{skill-root\}/scripts/pipeline-journal\.py\" reopen .+)$", text, re.M)
    assert len(re.findall(r"uv run \"\{skill-root\}/scripts/pipeline-journal\.py\" step ", text)) == 2
    assert len(re.findall(r"uv run \"\{skill-root\}/scripts/pipeline-journal\.py\" finish ", text)) == 2
    return calls


def _documented_values(root: Path) -> dict[str, str]:
    """The placeholders pipeline-mode.md's calls take, filled with the folders a project under `root` keeps."""
    return {"{project-root}": str(root), "{sidecar_path}": str(root / "sidecar"),
            "{forge_data_folder}": str(root / "forge-data"), "{skills_output_folder}": str(root / "skills"),
            "{pipeline_sessions}": "single"}


def test_the_activation_call_runs_as_written(tmp_path):
    [call] = re.findall(r"^\s*(uv run \"\{skill-root\}/scripts/pipeline-journal\.py\" resume .+)$", _journal_step_of_activation(), re.M)
    values = {"{project-root}": str(tmp_path), "{sidecar_path}": str(tmp_path / "sidecar"),
              "{forge_data_folder}": str(tmp_path / "forge-data"), "{skills_output_folder}": str(tmp_path / "skills")}
    run_root = tmp_path / "_bmad-output" / ".skf-run"
    assert _run(*_argv(call, values))["status"] == "none"
    _run("start", "--run-root", str(run_root), stdin="QS TS EX\n")
    out = _run(*_argv(call, values))
    assert (out["status"], out["offer"], out["resume_at"]["code"]) == ("offer", "resume", "QS")


def test_the_pipeline_mode_calls_run_as_written(tmp_path):
    """#1168: `maintain` from start to finish, every step recorded by the one call step d documents, each
    reason given in a file of the folder step 4 binds."""
    calls = _pipeline_mode_calls()
    assert calls["envelope-stdin"] == "<the envelope line the workflow printed>"
    values = _documented_values(tmp_path)
    started = _run(*_from_file(calls["start"], values, "maintain cocoindex\n", tmp_path / "input"))
    values["<journal>"] = started["journal"]
    assert Path(started["run_dir"]).parent == tmp_path / "_bmad-output" / ".skf-run"

    def record(code: str, line: str) -> dict:
        return _run(*_argv(calls["envelope"], {**values, "<code>": code}), stdin=line + "\n")

    # AS: a CLEAN audit with no move skips US (the skill is not in the skills folder, so it is not current).
    out = record("AS", envelope("AS", drift_score="CLEAN", next_workflow=None))
    assert ([s["code"] for s in out["skipped"]], out["gate"]["decision"], out["next"]["code"]) == (
        ["US"], "skip", "TS")
    # TS: FAIL halts.
    out = record("TS", envelope("TS", verdict="FAIL", next_workflow="update-skill", exit_code=2))
    assert (out["recorded"]["reason"], out["next"]) == ("FAIL", None)
    finished = _run(*_argv(calls["finish"], values), stdin="")  # a step call recorded the stop: no reason to pass
    assert (finished["run_dir_kept"], finished["route"]) == (True, "US cocoindex --from-test-report, then TS EX")
    assert [r["code"] for r in _run(*_argv(calls["reopen"], values))["run"]] == ["US", "TS", "EX"]
    # US, TS and EX run the repaired chain to its end.
    assert record("US", envelope("US", skf_update={"skill_name": "cocoindex"}))["next"]["code"] == "TS"
    assert record("TS", envelope("TS", skill_name="cocoindex"))["next"]["code"] == "EX"
    assert record("EX", envelope("EX"))["next"] is None
    assert _run(*_argv(calls["finish"], values), stdin="")["pipeline_status"] == "success"
    out = _run(*_from_file(calls["parse-halt"], values, "unknown code TX\n", tmp_path / "input"))
    assert (out["pipeline_status"], out["halt_reason"]) == ("failed", "unknown code TX")
    # SF displayed a line that is no envelope line: that line is the halt reason.
    started = _run(*_from_file(calls["start"], values, "SF QS[cognee] TS EX\n", tmp_path / "input"))
    out = _run(*_from_file(calls["status"], {**values, "<journal>": started["journal"]}, "uv: command not found\n",
                           Path(started["run_dir"])))
    assert (out["recorded"]["code"], out["recorded"]["status"], out["recorded"]["reason"]) == (
        "SF", "halted", "uv: command not found")


def _link_active(active_link: Path, version: str) -> None:
    """active -> version, with the Windows junction fallback test-skf-skill-inventory.py uses."""
    try:
        active_link.symlink_to(version)
        return
    except OSError as e:
        if os.name != "nt" or getattr(e, "winerror", None) not in (1314, 5):
            raise
    abs_target = (active_link.parent / version).resolve()
    done = subprocess.run(["cmd", "/c", "mklink", "/J", str(active_link), str(abs_target)],
                          capture_output=True, text=True, timeout=30)
    assert done.returncode == 0, done.stderr or done.stdout


def current_skill(forge: Path, skills: Path, sidecar: Path, name: str) -> None:
    """A skill forge-status.py calls current: version 1.0.0 is active, PASSed its test and is the exported one,
    with no drift on record, and forge-tier.yaml was last written an hour before that test."""
    package = skills / name / "1.0.0" / name
    package.mkdir(parents=True)
    package.joinpath("SKILL.md").write_bytes(f"---\nname: {name}\n---\n# {name}\n".encode("utf-8"))
    (package / "metadata.json").write_bytes(json.dumps({"name": name, "generated_by": "create-skill"}).encode())
    _link_active(skills / name / "active", "1.0.0")
    manifest = {"schema_version": "2", "updated_at": "2026-03-01T13:00:00Z", "exports": {name: {
        "active_version": "1.0.0", "versions": {"1.0.0": {"last_exported": "2026-03-01", "status": "active"}}}}}
    (skills / mod.EXPORT_MANIFEST).write_bytes(json.dumps(manifest).encode("utf-8"))
    (forge / name / "1.0.0").mkdir(parents=True)
    record = {"runId": "20260301T120000Z-0000beef", "timestamp": "2026-03-01T12:00:00Z",
              "summary": {"result": "PASS"}}
    (forge / name / "1.0.0" / mod.TEST_RESULT).write_bytes(json.dumps(record).encode("utf-8"))
    sidecar.mkdir(parents=True, exist_ok=True)
    (sidecar / "forge-tier.yaml").write_bytes(b"tier: Forge\n")
    hour_before = datetime(2026, 3, 1, 11, 0, 0, tzinfo=timezone.utc).timestamp()
    os.utime(sidecar / "forge-tier.yaml", (hour_before, hour_before))


def _step_1_parse_call(values: dict[str, str]) -> list[str]:
    """pipeline-mode.md step 1's parse call: its words after the script, placeholders filled."""
    m = re.search(r"```bash\n\s*uv run \"\{skill-root\}/scripts/parse-pipeline\.py\" (--input-file .+)\n",
                  _read(PIPELINE_MODE))
    assert m, "step 1 shows no parse call that reads a file"
    words = []
    for word in shlex.split(m.group(1)):
        for placeholder, value in values.items():
            word = word.replace(placeholder, value)
        assert not re.search(r"[{<][a-z_ |-]+[}>]", word), word
        words.append(word)
    return words


def test_maintain_on_a_current_skill_passes_over_us_ts_and_ex_as_documented(tmp_path):
    """#1170's acceptance: step 1 and step 4d run as written, every placeholder filled, on `maintain` of a skill
    that is current: the parse warns about nothing, AS's step records US, TS and EX skipped, and the chain
    finishes `success` with nothing left to resume."""
    calls = _pipeline_mode_calls()
    values = _documented_values(tmp_path)
    current_skill(Path(values["{forge_data_folder}"]), Path(values["{skills_output_folder}"]),
                  Path(values["{sidecar_path}"]), "cocoindex")
    (tmp_path / "input").mkdir()
    (tmp_path / "input" / "invocation.txt").write_bytes(b"maintain cocoindex\n")
    parse = subprocess.run([sys.executable, str(SRC / "skf-forger" / "scripts" / "parse-pipeline.py"),
                            *_step_1_parse_call({**values, "{input_dir}": str(tmp_path / "input")})],
                           stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert parse.returncode == 0, parse.stdout + parse.stderr
    assert json.loads(parse.stdout)["anti_patterns"] == []
    started = _run(*_from_file(calls["start"], values, "maintain cocoindex\n", tmp_path / "input"))
    values["<journal>"] = started["journal"]
    out = _run(*_argv(calls["envelope"], {**values, "<code>": "AS"}),
               stdin=envelope("AS", drift_score="CLEAN", next_workflow=None) + "\n")
    assert (out["gate"]["decision"], out["gate"]["skip"], out["gate"]["reason"]) == ("skip", "US TS EX", "current")
    assert "cocoindex is current" in out["gate"]["message"] and "Run TS cocoindex" in out["gate"]["message"]
    assert [(s["code"], s["status"], s["reason"]) for s in out["skipped"]] == [
        ("US", "skipped", "current"), ("TS", "skipped", "current"), ("EX", "skipped", "current")]
    assert out["next"] is None
    finished = _run(*_argv(calls["finish"], values), stdin="")
    assert (finished["pipeline_status"], finished["halt_reason"], finished["run_dir_kept"]) == ("success", None,
                                                                                                False)
    # A tier set after that test (SF ran since) keeps TS and EX.
    os.utime(Path(values["{sidecar_path}"]) / "forge-tier.yaml", None)
    started = _run(*_from_file(calls["start"], values, "maintain cocoindex\n", tmp_path / "input"))
    out = _run(*_argv(calls["envelope"], {**values, "<journal>": started["journal"], "<code>": "AS"}),
               stdin=envelope("AS", drift_score="CLEAN", next_workflow=None) + "\n")
    assert ([s["code"] for s in out["skipped"]], out["gate"]["reason"], out["next"]["code"]) == (["US"], "CLEAN", "TS")


def test_the_as_gate_reads_the_journals_skill_and_the_folders_step_is_given(chain):
    """A shorter plan passes over what it holds; without the folders the skip stays at US."""
    current_skill(chain.forge, chain.skills, chain.sidecar, "cocoindex")
    folders = ("--forge-data-folder", chain.forge, "--skills-output-folder", chain.skills, "--sidecar", chain.sidecar)
    line = envelope("AS", drift_score="CLEAN", next_workflow=None)
    chain.start("AS[cocoindex] US TS")
    out = chain.envelope("AS", line, *folders)
    assert ([s["code"] for s in out["skipped"]], out["next"]) == (["US", "TS"], None)
    chain.start("AS[cocoindex] US SS")
    out = chain.envelope("AS", line, *folders)
    assert ([s["code"] for s in out["skipped"]], out["next"]["code"]) == (["US"], "SS")
    chain.start("maintain cocoindex")
    out = chain.envelope("AS", line)
    assert ([s["code"] for s in out["skipped"]], out["next"]["code"]) == (["US"], "TS")
    chain.start("maintain other")
    out = chain.envelope("AS", line, *folders)
    assert ([s["code"] for s in out["skipped"]], out["gate"]["reason"]) == (["US"], "CLEAN")
    # Another skill's TS and EX after them run, and so do they right after US.
    chain.start("AS[cocoindex] US TS EX TS[other] EX[other]")
    out = chain.envelope("AS", line, *folders)
    assert ([s["code"] for s in out["skipped"]], out["next"]["code"], out["next"]["target"]) == (
        ["US", "TS", "EX"], "TS", "other")
    chain.start("AS[cocoindex] US TS[other] EX[other]")
    out = chain.envelope("AS", line, *folders)
    assert (out["gate"]["skip"], out["gate"]["reason"]) == ("US TS EX", "current")
    assert ([s["code"] for s in out["skipped"]], out["next"]["code"], out["next"]["target"]) == (
        ["US"], "TS", "other")
    chain.start("AS[cocoindex] US[other] TS EX")
    out = chain.envelope("AS", line, *folders)
    assert (out["skipped"], out["next"]["code"], out["next"]["target"]) == ([], "US", "other")


def test_the_as_gate_reads_the_skill_as_audited_not_an_earlier_steps(chain):
    """In `TS[x] AS[y] US TS EX` AS audited y: x being current skips nothing of y's, and y being current does."""
    current_skill(chain.forge, chain.skills, chain.sidecar, "cocoindex")
    folders = ("--forge-data-folder", chain.forge, "--skills-output-folder", chain.skills, "--sidecar", chain.sidecar)
    line = envelope("AS", drift_score="CLEAN", next_workflow=None)
    chain.start("TS[cocoindex] AS[other] US TS EX")
    chain.ran("TS")
    out = chain.envelope("AS", line, *folders)
    assert ([s["code"] for s in out["skipped"]], out["gate"]["reason"]) == (["US"], "CLEAN")
    chain.start("TS[other] AS[cocoindex] US TS EX")
    chain.ran("TS")
    out = chain.envelope("AS", line, *folders)
    assert ([s["code"] for s in out["skipped"]], out["gate"]["reason"], out["next"]) == (
        ["US", "TS", "EX"], "current", None)


def test_pipeline_mode_documents_no_hand_copied_value_and_no_quoting_rule():
    """#1168's acceptance: step d hands the journal the envelope line, so no documented call runs the gate,
    copies a value with --set or --output, or quotes a reason by hand."""
    text = _read(PIPELINE_MODE)
    calls = re.findall(r"^\s*(uv run \"\{skill-root\}/scripts/\S+ .+)$", text, re.M)
    assert calls and not [c for c in calls if "pipeline-gate.py" in c]
    assert not [c for c in calls if "--set" in c or "--output" in c or "'<" in c]
    assert "--reason '" not in text and "--halt-reason '" not in text
    assert "replaced by a backtick" not in text and "single quotes" not in text
    assert "pipeline-gate.py" not in text


def test_a_failed_step_call_still_leaves_this_runs_result(tmp_path):
    """A step call that fails stops the chain, and step 5's call, given the failure as the halt reason in
    its file, writes this run's result: the latest record is never the previous run's."""
    calls = _pipeline_mode_calls()
    values = _documented_values(tmp_path)
    (tmp_path / "sidecar").mkdir()
    earlier = {"skill": "skf-forger", "status": "success", "run_id": "20260930T080000Z-0000beef",
               "summary": {"status": "success", "steps": [{"code": "QS"}]}}
    (tmp_path / "sidecar" / "pipeline-result-latest.json").write_bytes(json.dumps(earlier).encode("utf-8"))
    started = _run(*_from_file(calls["start"], values, "maintain cocoindex\n", tmp_path / "input"))
    values["<journal>"] = started["journal"]
    _run(*_argv(calls["envelope"], {**values, "<code>": "AS"}), stdin=envelope("AS"))
    failed = _run(*_argv(calls["envelope"], {**values, "<code>": "TS"}), stdin=envelope("TS"), rc=1)
    assert (failed["error"], failed["retry"]) == ("out-of-order", False)
    out = _run(*_from_file(calls["finish-reason"], values, failed["message"] + "\n", Path(started["run_dir"])))
    assert (out["pipeline_status"], out["halt_reason"]) == ("partial", failed["message"])
    latest = json.loads(_read(tmp_path / "sidecar" / "pipeline-result-latest.json"))
    assert latest["run_id"] == started["run_id"]
    assert [(s["code"], s["status"]) for s in latest["summary"]["steps"]] == [
        ("AS", "completed"), ("US", "halted"), ("TS", "pending"), ("EX", "pending")]


def _in_shell(shell: str, call: str, values: dict[str, str], cwd: Path) -> subprocess.CompletedProcess:
    """A documented call, its placeholders filled as text, typed into `shell`."""
    script = Path(re.match(r'uv run "\{skill-root\}/scripts/([a-z-]+\.py)"', call).group(1))
    call = call.replace(f'uv run "{{skill-root}}/scripts/{script}"',
                        f"{shlex.quote(sys.executable)} {shlex.quote(str(SCRIPT.with_name(str(script))))}", 1)
    for placeholder, value in values.items():
        call = call.replace(placeholder, value)
    return subprocess.run([shell, "-c", call], cwd=cwd, capture_output=True, text=True, encoding="utf-8", timeout=60,
                          stdin=subprocess.DEVNULL)


SHELLS = [pytest.param(shell, marks=pytest.mark.skipif(os.name == "nt" or shutil.which(shell) is None,
                                                       reason="runs the documented call through a POSIX shell"))
          for shell in ("bash", "sh")]


@pytest.mark.parametrize("shell", SHELLS)
def test_a_reason_with_shell_characters_survives_the_documented_calls(tmp_path, shell):
    """#1168: the reason goes in a file, as given: a quote, backticks, `$( )`, a backslash and each of
    its lines reach the journal unchanged, and the shell runs nothing in them."""
    calls = _pipeline_mode_calls()
    reason = f"{SHELL_REASON}\non a second line"
    started = _run("start", "--run-root", str(tmp_path / "runs"), stdin="SF QS[cognee] TS EX\n")
    folder = Path(started["run_dir"])
    (folder / "reason.txt").write_bytes(reason.encode("utf-8"))
    values = {"<journal>": started["journal"], "{input_dir}": str(folder), "{sidecar_path}": str(tmp_path / "sidecar")}
    p = _in_shell(shell, calls["status"], values, tmp_path)
    assert p.returncode == 0, p.stdout + p.stderr
    assert json.loads(p.stdout)["recorded"]["reason"] == reason
    # Step 5 passes no reason after a step call recorded the stop, and the reason itself when none did.
    p = _in_shell(shell, calls["finish"], values, tmp_path)
    assert p.returncode == 0, p.stdout + p.stderr
    assert json.loads(p.stdout)["halt_reason"] == reason
    started = _run("start", "--run-root", str(tmp_path / "runs"), stdin="QS[cognee] TS EX\n")
    values |= {"<journal>": started["journal"], "{input_dir}": started["run_dir"]}
    (Path(started["run_dir"]) / "reason.txt").write_bytes(reason.encode("utf-8"))
    p = _in_shell(shell, calls["finish-reason"], values, tmp_path)
    assert p.returncode == 0, p.stdout + p.stderr
    assert json.loads(p.stdout)["halt_reason"] == reason
    assert not (tmp_path / "pwned").exists()


INVOCATIONS = ["forge-quick lodash\nTS EX\nend", "forge-quick $HOME", "forge-quick `x", 'forge-quick "x"; \'y\'',
               "QS[it's $HOME `x \" \\ #] TS"]


@pytest.mark.parametrize("shell", SHELLS)
def test_no_text_of_an_invocation_reaches_the_shell(tmp_path, shell):
    """Steps 1 and 4 as typed: the parser and the journal read the invocation in the file the forger wrote it to,
    whatever a line of it holds."""
    text = _read(PIPELINE_MODE)
    assert "<<'SKF_PIPELINE'" not in text and "<<'SKF_REASON'" not in text
    [make] = re.findall(r"^\s*(mkdir -p .+ && mktemp -d .+)$", text, re.M)
    [parse] = re.findall(r"^\s*(uv run \"\{skill-root\}/scripts/parse-pipeline\.py\" .+)$", text, re.M)
    values = _documented_values(tmp_path)
    made = subprocess.run([shell, "-c", make.replace("{project-root}", str(tmp_path))], capture_output=True, text=True,
                          timeout=60, check=True).stdout.strip()
    assert Path(made).is_dir() and not Path(made).name.startswith(mod.RUN_PREFIX)  # `resume` never reads it
    values["{input_dir}"] = made
    for invocation in INVOCATIONS:
        (Path(made) / "invocation.txt").write_bytes(invocation.encode("utf-8"))
        p = _in_shell(shell, parse, values, tmp_path)
        assert json.loads(p.stdout)["raw"] == invocation, p.stdout + p.stderr
        started = _in_shell(shell, _pipeline_mode_calls()["start"], values, tmp_path)
        assert json.loads(started.stdout)["status"] in ("ok", "error"), started.stderr
    [remove] = set(re.findall(r"^\s*(case \"\{input_dir\}\" in .+ esac)$", text, re.M))
    journal_folder = tmp_path / "_bmad-output" / ".skf-run" / f"{mod.RUN_PREFIX}20261224T101500Z-ab12"
    for folder, stays in ((made, False), (str(tmp_path / "sidecar"), True), (str(journal_folder), True)):
        Path(folder).mkdir(exist_ok=True)
        subprocess.run([shell, "-c", remove.replace("{project-root}", str(tmp_path)).replace("{input_dir}", folder)],
                       timeout=60, check=True)
        assert Path(folder).is_dir() is stays, folder


@pytest.mark.parametrize("shell", SHELLS)
def test_a_new_run_first_removes_the_folders_cut_off_runs_left(tmp_path, shell):
    """Step 1's sweep, as typed, before it makes its own folder: a skf-pipeline-* folder nothing changed in for a week
    goes, and a newer one, a journal's folder and another workflow's stay."""
    text = _read(PIPELINE_MODE)
    [sweep] = re.findall(r"`(uv run [^`]* sweep-runs [^`]*)`", text)
    assert text.index(sweep) < text.index("mktemp -d") and "display nothing about it, and go on however it ends" in text
    runs = tmp_path / "_bmad-output" / ".skf-run"
    names = {"skf-pipeline-old00000": 8, "skf-pipeline-new00000": 1, "skf-forger-20261201T101500Z-ab12": 30,
             "skf-setup-old00000": 30}
    for name, days in names.items():
        (runs / name).mkdir(parents=True)
        (runs / name / "invocation.txt").write_bytes(b"QS TS EX\n")
        for path in (runs / name / "invocation.txt", runs / name):
            os.utime(path, (time.time() - days * 86400,) * 2)
    helper = SCRIPT.parents[2] / "bmod-skf" / "scripts" / "skf-emit-result-envelope.py"
    command = (sweep.replace('uv run "{project-root}/_bmad/skf/scripts/skf-emit-result-envelope.py"',
                             f"{shlex.quote(sys.executable)} {shlex.quote(str(helper))}")
               .replace("{project-root}", str(tmp_path)))
    done = subprocess.run([shell, "-c", command], capture_output=True, text=True, timeout=60, check=False)
    assert done.returncode == 0, done.stderr
    assert sorted(p.name for p in runs.iterdir() if p.is_dir()) == sorted(set(names) - {"skf-pipeline-old00000"})


def test_a_halt_with_no_folder_to_write_its_reason_to_still_gives_a_result(tmp_path):
    """When step 1's folder cannot be made there is no reason.txt, so the finish call as the step types it leaves
    --input-file out and names the halt itself."""
    text = _read(PIPELINE_MODE)
    assert ("when it cannot be made, run the call with `--halt-reason run-folder-failed` and no `--input-file`") in text
    block = text[:text.index("when it cannot be made, run the call with")].rsplit("```bash\n", 1)[1].split("```", 1)[0]
    [call] = [line.strip() for line in re.sub(r"\s*\\\n\s*", " ", block).splitlines() if " finish " in line]
    call = re.sub(r" --input-file \"[^\"]*\"", "", call)
    call = re.sub(r"--halt-reason (?:\"[^\"]*\"|\S+)", "--halt-reason run-folder-failed", call)
    assert "--halt-reason run-folder-failed" in call and "--input-file" not in call, call
    done = _run(*_argv(call, {"{sidecar_path}": str(tmp_path / "sidecar")}))
    results = [json.loads(p.read_text(encoding="utf-8")) for p in (tmp_path / "sidecar").glob("*.json")]
    assert results and all(r["summary"]["halt_reason"] == "run-folder-failed" and r["summary"]["status"] == "failed"
                           for r in results), (done, results)


def test_input_file_stands_in_for_stdin(tmp_path):
    """start, step and finish read --input-file in place of stdin, a byte-order mark dropped; without it, stdin as
    before. A file the call cannot read stops it, with `retry` true: nothing is recorded."""
    given = tmp_path / "given.txt"
    given.write_bytes(b"\xef\xbb\xbfQS[cognee] TS EX\n")
    started = _run("start", "--run-root", str(tmp_path / "runs"), "--input-file", str(given), stdin="maintain x\n")
    assert [s["code"] for s in started["steps"]] == ["QS", "TS", "EX"]
    journal = ("--journal", started["journal"])
    before = Path(started["journal"]).read_bytes()
    for bad, content in (("missing.txt", None), ("utf16.txt", "QS".encode("utf-16"))):
        path = tmp_path / bad
        if content is not None:
            path.write_bytes(content)
        for call in (("start", "--run-root", str(tmp_path / "runs")), ("step", *journal, "--code", "QS", "--envelope"),
                     ("step", *journal, "--code", "QS", "--status", "halted", "--reason", "-"),
                     ("finish", *journal, "--result-dir", str(tmp_path / "sidecar"), "--halt-reason", "-")):
            out = _run(*call, "--input-file", str(path), stdin="QS TS EX\n", rc=1)
            assert (out["error"], out["retry"]) == ("input-unreadable", True) and bad in out["message"], call
    assert Path(started["journal"]).read_bytes() == before and not (tmp_path / "sidecar").exists()
    given.write_bytes(b"  \n")
    out = _run("start", "--run-root", str(tmp_path / "runs"), "--input-file", str(given), rc=1)
    assert (out["error"], out["message"]) == ("no-invocation",
                                              "No invocation in --input-file: pass the whole pipeline invocation.")
    given.write_bytes(envelope("QS").encode("utf-8"))
    out = _run("step", *journal, "--code", "QS", "--envelope", "--input-file", str(given))
    assert (out["recorded"]["status"], out["next"]["code"]) == ("completed", "TS")
    given.write_bytes(json.dumps({"decision": "halt", "code": "TS", "reason": "FAIL"}).encode("utf-8"))
    out = _run("step", *journal, "--code", "TS", "--gate", "--input-file", str(given), stdin="", rc=None)
    assert out.get("error") != "input-unreadable"


def test_the_discard_call_runs_as_written(tmp_path):
    [call] = re.findall(r"`(uv run \"\{skill-root\}/scripts/pipeline-journal\.py\" discard [^`]+)`", _read(FORGER_SKILL))
    started = _run("start", "--run-root", str(tmp_path / "runs"), stdin="QS TS EX\n")
    out = _run(*_argv(call, {"<journal>": started["journal"]}))
    assert out["deleted"] is True and not Path(started["run_dir"]).exists()


# --------------------------------------------------------------------------
# What the prose says about the journal, the offers and the dispatch
# --------------------------------------------------------------------------


def test_activation_presents_the_route_the_script_prints():
    step = _journal_step_of_activation()
    assert "re-enters Pipeline Mode with the pending codes" not in _read(FORGER_SKILL)
    for token in ("`status` `offer`", "`halted_on`", "`route`", "Resume procedure", "`warnings`"):
        assert token in step, token
    # The script prints the route: the greeting reads no second file for it.
    assert "pipeline-contracts.md" not in step


def test_ws_gives_one_next_action_per_skill():
    """WS reads the offer through forge-status.py, which puts its route in place of the named skill's code."""
    ws = _read(FORGER_SKILL).split("- **WS**:", 1)[1].split("## Pipeline Mode", 1)[0]
    assert "a stopped pipeline's offer (the On Activation step 5 call)" in ws
    assert "one next action per skill" in ws
    assert "the resume offer first" not in ws
    assert "where a stopped pipeline's offer stands as its `route`" in ws
    status = _read(SRC / "skf-forger" / "scripts" / "forge-status.py")
    assert 'JOURNAL_SCRIPT = Path(__file__).resolve().parent / "pipeline-journal.py"' in status
    assert "journal.cmd_resume(" in status


def test_a_pick_at_invocation_runs_and_only_the_headless_flag_halts_without_one():
    """A start headless only through preferences.yaml greets and ends at the
    menu as before: the menu is a choice point, not a gate."""
    greeting = _read(FORGER_SKILL).split("6. **Greet, then dispatch or wait.**", 1)[1].split("\n", 1)[0]
    assert "dispatch the pick at once" in greeting
    halt = greeting.split("When the invocation carries `--headless` or `-H` and no pick, HARD HALT", 1)[1]
    halt = halt.split("Otherwise", 1)[0]
    assert "`/skf-forger forge-auto <repo-url> --headless`" in halt
    assert "preferences.yaml" not in halt
    assert "HARD HALT naming both forms when the invocation carries `--headless` or `-H`" in greeting
    assert "When `{headless_mode}` is true" not in greeting
    assert "`@Ferris TS cocoindex`" in _section(_read(FORGER_SKILL), "## Overview")


def test_step_6_and_the_overview_say_a_pick_dispatches():
    text = _read(FORGER_SKILL)
    assert "6. **Greet, then dispatch or wait.**" in text
    assert "otherwise Ferris greets and waits for a pick" in _section(text, "## Overview")


def test_the_persona_rule_is_stated_once():
    text = _read(FORGER_SKILL)
    assert text.count("Maintain this persona across all skill invocations") == 1
    assert "applying your persona" not in text and "holding one persona" not in text


def test_a_chain_loads_the_run_procedure_alone():
    """#1167: the journal prints each entry's skill and inputs, so neither SKILL.md nor the run
    procedure sends a chain into pipeline-contracts.md."""
    text = _read(PIPELINE_MODE)
    assert "pipeline-contracts" not in text and "Data Flow" not in text
    skill = _read(FORGER_SKILL)
    section = _section(skill, "## Pipeline Mode")
    assert "load `references/pipeline-mode.md` (the run procedure), then follow it" in section
    assert "pipeline-contracts.md" not in section
    conventions = _section(skill, "## Conventions")
    assert skill.count("pipeline-contracts.md") == conventions.count("pipeline-contracts.md") == 1


def test_pipeline_mode_leaves_the_contracts_to_the_contracts_file():
    text = _read(PIPELINE_MODE)
    for gone in ("This file covers the run procedure", "It tokenizes", "**`AN` with `CS`:**",
                 "**`TS` followed by `EX`:**", "{YYYYMMDD-HHmmss}", "UTC timestamp", "in a second call",
                 "the Repair Routes entry", "For a repair only the user can make"):
        assert gone not in text, gone
    assert "tracks pipeline state in memory" not in _read(CONTRACTS)
    assert "Only the alias names need recognizing here" not in _read(FORGER_SKILL)


# --------------------------------------------------------------------------
# Sessions: a headless chain runs one workflow per session (#N12, D8)
# --------------------------------------------------------------------------


def _start_split(chain: Chain, invocation: str = FORGE_AUTO, sessions: str = "split") -> dict:
    out = chain.cli("start", "--run-root", chain.run_root, "--sessions", sessions, stdin=invocation + "\n")
    chain.journal = Path(out["journal"])
    return out


def _reopen(chain: Chain, sessions: str = "split") -> dict:
    chain.clock.tick()
    return chain.cli("reopen", "--journal", chain.journal, "--sessions", sessions)


def _handoff_line(handoff: dict) -> dict:
    prefix, _, body = handoff["line"].partition(": ")
    assert prefix == "SKF_PIPELINE_HANDOFF_JSON"
    return json.loads(body)


def test_a_chain_started_with_no_policy_runs_in_one_session_as_before(chain):
    """`start` without --sessions keeps SKF 14.0's chaining: no step reaches a session boundary."""
    out = chain.start(FORGE_AUTO)
    assert out["sessions"] == "single"
    assert (chain.data()["sessions"], chain.data()["one_session"], chain.data()["handoffs"]) == ("single", False, [])
    for code in ("AN", "BS", "CS", "TS"):
        step = chain.ran(code)
        assert (step["boundary"], step["handoff"]) == (None, None), code
        assert step["next"] is not None
    assert chain.data()["status"] == "running"


def test_a_split_chain_parks_after_each_workflow_and_resumes_in_a_new_session(chain):
    """D8: under `split` the step call parks the journal in the write that records the step, and prints the
    handoff line whose prompt a new session runs; that session reopens the journal and runs the next workflow
    with the value the last one handed on, never with context carried over."""
    started = _start_split(chain)
    assert started["sessions"] == "split"
    cs = None
    for code in ("AN", "BS", "CS"):
        cs = chain.ran(code)
        assert cs["boundary"] == "handoff", code
        assert chain.data()["status"] == "handoff"
        chain.cli("step", "--journal", chain.journal, "--code", "BS", "--status", "completed", code=1)
        offer = chain.resume()
        assert (offer["status"], offer["offer"], offer["kind"], offer["user_action"]) == ("offer", "resume", "handoff",
                                                                                         None)
        reopened = _reopen(chain)
        assert (reopened["status"], reopened["sessions"]) == ("ok", "split")
        assert chain.data()["status"] == "running"
    handoff = cs["handoff"]
    prompt = f"/skf-forger resume {started['run_id']} --headless"
    assert handoff["prompt"] == prompt
    assert handoff["resume_at"] == {"index": 3, "code": "TS"}
    assert handoff["remaining"] == ["TS", "EX"]
    assert _handoff_line(handoff) == {"status": "handoff", "run_id": started["run_id"], "resume_at": "TS",
                                      "remaining": ["TS", "EX"], "prompt": prompt}
    assert reopened["next"]["code"] == "TS"
    assert reopened["next"]["inputs"] == {"skill_name": "hono", "threshold": 90}
    assert [(h["index"], h["code"]) for h in chain.data()["handoffs"]] == [(1, "BS"), (2, "CS"), (3, "TS")]


def test_a_split_chain_ends_with_the_pipeline_result_a_single_session_writes(chain, tmp_path, cli, clock):
    """D1: the last session writes the pipeline result with the same keys and statuses as a chain run in one
    session; only the journal knows the chain crossed session boundaries."""
    _start_split(chain, "forge-quick cognee")
    for code in ("QS", "TS"):
        assert chain.ran(code)["boundary"] == "handoff"
        _reopen(chain)
    last = chain.step("EX")
    assert (last["boundary"], last["handoff"], last["next"]) == (None, None, None)
    out = chain.finish()
    assert (out["pipeline_status"], out["offer"]) == ("success", None)
    split_result = _latest(chain)

    other = Chain(tmp_path / "one", cli, clock)
    other.start("forge-quick cognee")
    for code in ("QS", "TS"):
        other.ran(code)
    other.step("EX")
    other.finish()
    single_result = _latest(other)
    assert list(split_result) == list(single_result)
    assert list(split_result["summary"]) == list(single_result["summary"])
    assert split_result["status"] == single_result["status"] == "success"
    assert [s["status"] for s in split_result["summary"]["steps"]] == ["completed"] * 3


# The keys a journal written by Skill Forge 14.0.2's pipeline-journal.py holds: none of `sessions`, `one_session`,
# `split` or `handoffs`, which a 14.1 journal adds, nor `warnings`, which 14.1.4 adds.
JOURNAL_14_0_KEYS = {"journal_version", "run_id", "status", "started_at", "updated_at", "invocation", "alias", "args",
                     "steps", "data", "outputs", "history"}


@pytest.mark.parametrize("written_by", ["14.1", "14.0.2"])
def test_a_headless_resume_of_a_chain_started_without_split_runs_to_its_end_in_one_session(chain, written_by):
    """1381-split-journal-1: a headless resume binds what step 3 binds for a headless start, `single`, so a chain
    started without `--split-sessions` and cut off, then resumed with `claude -p "/skf-forger resume --headless"`, reaches no
    boundary and writes its pipeline result, as on 14.0.2. That holds for a journal 14.0.2's script wrote too."""
    assert (_resume_binding(headless=True), _resume_binding(headless=False)) == ("single", "advice")
    assert _resume_binding(headless=False, offer_fresh_session=True) == "offer"
    _start_split(chain, FORGE_AUTO, sessions="single")
    chain.ran("AN")
    if written_by == "14.0.2":
        data = chain.data()
        for key in ("sessions", "one_session", "split", "handoffs", "warnings"):
            del data[key]
        assert set(data) == JOURNAL_14_0_KEYS
        chain.journal.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    offer = chain.resume()
    assert (offer["kind"], offer["user_action"], offer["resume_at"]["code"]) == ("interrupted", None, "BS")
    chain.clock.tick()
    out = chain.cli(*_argv(_pipeline_mode_calls()["reopen"],
                           _reopen_values(chain, offer)))
    assert (out["sessions"], [entry["code"] for entry in out["run"]]) == ("single", ["BS", "CS", "TS", "EX"])
    for code in ("BS", "CS", "TS", "EX"):
        assert chain.ran(code)["boundary"] is None
    assert chain.data()["status"] == "running"
    assert chain.finish()["pipeline_status"] == "success"
    written = json.loads(_read(chain.sidecar / "pipeline-result-latest.json"))
    assert [(s["code"], s["status"]) for s in written["summary"]["steps"]] == [
        (code, "completed") for code in ("AN", "BS", "CS", "TS", "EX")]


def test_a_halt_in_a_split_chain_reaches_no_boundary(chain):
    _start_split(chain)
    chain.ran("AN")
    _reopen(chain)
    out = chain.halt("BS", "brief-invalid")
    assert (out["boundary"], out["handoff"]) == (None, None)
    assert chain.data()["status"] == "halted"
    assert chain.resume()["kind"] == "error"


def test_one_session_keeps_the_whole_chain_in_one_session_at_start_and_at_every_resume(chain):
    """`--one-session` keeps a whole chain in one session whatever the session asks for (here `split`): the
    journal keeps `single`, at `start` and at a `reopen` after an interruption."""
    out = _start_split(chain, FORGE_AUTO + " --one-session")
    assert out["sessions"] == "single"
    assert out["args"] == {"project_path": HONO, "pin": "v4.6.0"}
    assert (chain.data()["sessions"], chain.data()["one_session"]) == ("single", True)
    assert chain.ran("AN")["boundary"] is None
    offer = chain.resume()
    assert offer["kind"] == "interrupted"
    assert _reopen(chain)["sessions"] == "single"
    assert chain.ran("BS")["boundary"] is None


def test_split_runs_one_workflow_per_session_whatever_the_session_asks_and_one_session_wins(chain, tmp_path, cli,
                                                                                              clock):
    """`--split-sessions` is the opt-in: the journal keeps it, so a headless session that binds `single` still splits, at
    `start` and at every `reopen`; with `--one-session` too, the chain stays in one session."""
    out = _start_split(chain, FORGE_AUTO + " --split-sessions", sessions="single")
    assert out["sessions"] == "split"
    assert out["args"] == {"project_path": HONO, "pin": "v4.6.0"}
    assert (chain.data()["sessions"], chain.data()["split"], chain.data()["one_session"]) == ("split", True, False)
    assert chain.ran("AN")["handoff"]["resume_at"] == {"index": 1, "code": "BS"}
    assert chain.resume()["kind"] == "handoff"
    assert _reopen(chain, sessions="single")["sessions"] == "split"
    both = Chain(tmp_path / "both", cli, clock)
    assert _start_split(both, FORGE_AUTO + " --split-sessions --one-session", sessions="offer")["sessions"] == "single"
    assert both.data()["split"] is True and both.ran("AN")["boundary"] is None
    plain = Chain(tmp_path / "plain", cli, clock)
    assert _start_split(plain, FORGE_AUTO, sessions="single")["sessions"] == "single"
    assert plain.data()["split"] is False and plain.ran("AN")["boundary"] is None


HANDOFF_PROMPT = "/skf-forger resume 20261001T120000Z-3f9a1c2e --headless"
HANDOFF_TEXT = ('Pipeline [1/5]: AN complete.\nSKF_PIPELINE_HANDOFF_JSON: {"status": "handoff", '
                '"run_id": "20261001T120000Z-3f9a1c2e", "resume_at": "BS", "remaining": ["BS", "CS", "TS", "EX"], '
                f'"prompt": "{HANDOFF_PROMPT}"}}')
STUB_CLAUDE = r"""
import json, os, pathlib, sys
plan = json.loads(os.environ["STUB_PLAN"])
log = pathlib.Path(os.environ["STUB_LOG"])
calls = log.read_text(encoding="utf-8").splitlines() if log.exists() else []
log.write_text("".join(f"{c}\n" for c in [*calls, sys.argv[2]]), encoding="utf-8")
session = plan[len(calls)]
if session.get("write"):
    outcome = pathlib.Path(os.environ["STUB_OUTCOME"])
    outcome.parent.mkdir(parents=True, exist_ok=True)
    outcome.write_text(json.dumps({"status": session["write"], "run_id": "r1"}), encoding="utf-8")
    if session.get("old_mtime"):
        os.utime(outcome, (1, 1))  # older than any marker the loop could make: an mtime test reads no result
print(json.dumps({"result": session.get("text", "Pipeline summary."), "total_cost_usd": 0.25}))
sys.exit(session.get("exit", 0))
"""
# The project's sidecar_path is not the default, so a loop that assumes the default finds no result.
SIDECAR = "state/forger"
V7 = _load("v7_project", REPO / "test" / "fixtures" / "bmad-v7" / "v7_project.py")
# bash runs the documented loop, also under -e and -o pipefail as a CI step does (GitHub Actions runs `run:` under
# `bash -e`, or `bash -eo pipefail` with `shell: bash`); busybox sh compares file times in whole seconds, as macOS
# /bin/bash 3.2 does.
LOOP_SHELLS = [
    pytest.param(("bash", "-c"), id="bash"),
    pytest.param(("bash", "-e", "-c"), id="bash-e"),
    pytest.param(("bash", "-eo", "pipefail", "-c"), id="bash-eo-pipefail"),
    pytest.param(("busybox", "sh", "-c"), id="busybox-sh",
                 marks=pytest.mark.skipif(not shutil.which("busybox"), reason="busybox is not installed")),
]


def _documented_loop() -> str:
    text = _read(REPO / "docs" / "workflows.md")
    [script] = re.findall(r"```bash\n(prompt='/skf-forger forge-auto [^\n]+--split-sessions'\n.*?)```", text, re.S)
    return script


def _run_loop(tmp_path: Path, shell: tuple, plan: list, *, earlier: dict | None = None, config: bool = True,
              path: str | None = None, sidecar: tuple = (f"{{project-root}}/{SIDECAR}", SIDECAR)
              ) -> subprocess.CompletedProcess:
    """The documented loop run by `shell` in a BMAD v7 project whose sidecar_path is `sidecar` (its config value,
    and the folder it names in the project), with a stub `claude` that plays `plan` (one dict per session) and a
    stub `uv` that runs BMAD's resolver; `earlier` is the result an earlier chain left, `path` the PATH (the stubs'
    folder and the system's by default)."""
    stub = tmp_path / "bin"
    stub.mkdir()
    (stub / "stub.py").write_text(STUB_CLAUDE, encoding="utf-8")
    (stub / "claude").write_text(f'#!/bin/sh\nexec "{sys.executable}" "{stub / "stub.py"}" "$@"\n', encoding="utf-8")
    (stub / "uv").write_text(f'#!/bin/sh\n[ "$1" = run ] && shift\nexec "{sys.executable}" "$@"\n', encoding="utf-8")
    for name in ("claude", "uv"):
        (stub / name).chmod(0o755)
    project = tmp_path / "project"
    V7.make_v7_project(project, extra_skf={"sidecar_path": sidecar[0]}, config_toml=config)
    outcome = project / sidecar[1] / "pipeline-result-latest.json"
    if earlier is not None:
        outcome.parent.mkdir(parents=True, exist_ok=True)
        outcome.write_text(json.dumps(earlier["result"]), encoding="utf-8")
        os.utime(outcome, (earlier["mtime"], earlier["mtime"]))
    (tmp_path / "tmp").mkdir()
    env = {**os.environ, "PATH": path or f"{stub}{os.pathsep}{os.environ['PATH']}", "STUB_PLAN": json.dumps(plan),
           "STUB_LOG": str(tmp_path / "prompts.log"), "STUB_OUTCOME": str(outcome), "TMPDIR": str(tmp_path / "tmp")}
    return subprocess.run([shutil.which(shell[0]), *shell[1:], _documented_loop()], cwd=project, env=env,
                          capture_output=True, text=True, timeout=60)


# An earlier chain's success, which the loop must not read as this chain's: older than this chain, and, as a clock
# set back or a copied file leaves it, newer.
EARLIER = {"result": {"status": "success", "run_id": "r0"}, "mtime": 1}
EARLIER_NEWER = {**EARLIER, "mtime": 4102444800}  # 2100-01-01


@pytest.mark.skipif(sys.platform == "win32" or not shutil.which("bash") or not shutil.which("jq"),
                    reason="the documented loop is a bash script that reads JSON with jq")
@pytest.mark.parametrize("shell", LOOP_SHELLS)
@pytest.mark.parametrize(("plan", "earlier", "code", "message"), [
    pytest.param([{"text": HANDOFF_TEXT}, {"write": "success"}], EARLIER, 0, "", id="handoff-then-success"),
    pytest.param([{"write": "success"}], None, 0, "", id="one-session-success"),
    pytest.param([{"text": HANDOFF_TEXT}, {"write": "success", "old_mtime": True}], EARLIER, 0, "",
                 id="success-in-the-same-second"),
    pytest.param([{"text": HANDOFF_TEXT}, {"exit": 1}], EARLIER, 1, "claude -p failed", id="claude-fails"),
    pytest.param([{"text": HANDOFF_TEXT}, {"text": "Pipeline [2/5]: Starting BS..."}], None, 1,
                 "the last session wrote no pipeline result", id="cut-off"),
    pytest.param([{"text": HANDOFF_TEXT}, {"write": "partial"}], EARLIER, 1, "", id="chain-halted"),
    pytest.param([{"text": "cut off before any step"}], EARLIER, 1, "the last session wrote no pipeline result",
                 id="stale-result-from-an-earlier-chain"),
    pytest.param([{"text": "cut off before any step"}], EARLIER_NEWER, 1, "the last session wrote no pipeline result",
                 id="stale-result-with-a-newer-mtime"),
])
def test_the_documented_split_loop_fails_unless_the_chain_succeeded(tmp_path, shell, plan, earlier, code, message):
    """1381-split-journal-5: the docs' `claude -p` loop runs a session per handoff line, and exits non-zero when
    `claude -p` fails, when the last session wrote no pipeline result, or when the chain did not succeed; `.result`
    is only the final message, so the outcome comes from the pipeline result file, in the folder `sidecar_path` names
    (not always the default). Whether the last session wrote it is read from its content, never from file times,
    which busybox sh and macOS /bin/bash 3.2 compare in whole seconds."""
    done = _run_loop(tmp_path, shell, plan, earlier=earlier)
    assert done.returncode == code, done.stdout + done.stderr
    assert message in done.stderr
    prompts = _read(tmp_path / "prompts.log").splitlines()
    assert prompts == ["/skf-forger forge-auto https://github.com/honojs/hono --headless --split-sessions",
                       HANDOFF_PROMPT][:len(plan)]
    assert done.stderr.count("session cost (USD): 0.25") == len(plan) - (plan[-1].get("exit", 0) != 0)
    # it makes no temporary file of its own (the stub uv makes none either; the real uv keeps its lock file there)
    assert list((tmp_path / "tmp").iterdir()) == []


@pytest.mark.skipif(sys.platform == "win32" or not shutil.which("bash") or not shutil.which("jq"),
                    reason="the documented loop is a bash script that reads JSON with jq")
@pytest.mark.parametrize("shell", LOOP_SHELLS)
@pytest.mark.parametrize("sidecar", [("{project-root}", "."), ("{project-root}//state/forger", "state/forger"),
                                     ("{project-root}\\state", "state"), (5, "5"), (False, "false")],
                         ids=["the-project-root", "a-doubled-slash", "a-back-slash", "a-toml-integer", "a-toml-false"])
def test_the_documented_split_loop_reads_sidecar_path_as_ferris_does(tmp_path, shell, sidecar):
    """skf-preflight.py's PROJECT_ROOT_RE: a bare `{project-root}`, or one followed by any run of slashes or back
    slashes, is the project root; and its _text reads a TOML number or boolean as its text (`false` too), so the
    loop looks where Ferris writes."""
    done = _run_loop(tmp_path, shell, [{"write": "success"}], sidecar=sidecar)
    assert done.returncode == 0, done.stdout + done.stderr


@pytest.mark.skipif(sys.platform == "win32" or not shutil.which("bash") or not shutil.which("jq"),
                    reason="the documented loop is a bash script that reads JSON with jq")
@pytest.mark.parametrize("shell", LOOP_SHELLS)
def test_the_documented_split_loop_stops_before_any_session_without_jq_or_the_sidecar_path(tmp_path, shell):
    """The loop checks jq first, then reads sidecar_path, and starts no session when either is missing."""
    plan = [{"write": "success"}]
    no_jq = tmp_path / "no-jq"
    no_jq.mkdir()
    done = _run_loop(no_jq, shell, plan, earlier=EARLIER, path=str(no_jq / "bin"))
    assert (done.returncode, done.stderr.strip()) == (1, "this script needs jq")
    assert not (no_jq / "prompts.log").exists()
    no_config = tmp_path / "no-config"
    no_config.mkdir()
    done = _run_loop(no_config, shell, plan, config=False)
    assert done.returncode == 1
    assert done.stderr.splitlines()[-1] == "cannot read modules.skf.sidecar_path"
    assert not (no_config / "prompts.log").exists()


def test_a_parse_reads_split_as_a_switch_and_keeps_it_in_the_form_to_parse_again():
    parsed = PARSER.parse_pipeline("QS TS EX --split-sessions --pin 1.2.0")
    assert (parsed["valid"], parsed["split"], parsed["one_session"]) == (True, True, False)
    assert parsed["args"] == {"pin": "1.2.0"}
    assert parsed["first_input"]["form"] == "QS[<target>] TS EX --pin 1.2.0 --split-sessions"
    assert PARSER.parse_pipeline("forge-quick cognee")["split"] is False
    both = PARSER.parse_pipeline("QS TS --one-session --split-sessions")
    assert (both["one_session"], both["split"]) == (True, True)
    assert both["first_input"]["form"] == "QS[<target>] TS --one-session --split-sessions"
    # The switch was spelled `--split` before 14.1.0 shipped; that spelling was never released, so
    # no alias keeps it: it is an unexpected flag, as any other the pipeline does not take.
    bare = PARSER.parse_pipeline("QS TS EX --split")
    assert (bare["valid"], bare["split"], bare["unexpected_args"]) == (False, False, ["--split"])


def test_a_parse_reads_one_session_as_a_switch_and_keeps_it_in_the_form_to_parse_again():
    parsed = PARSER.parse_pipeline("QS TS EX --one-session --pin 1.2.0")
    assert (parsed["valid"], parsed["one_session"]) == (True, True)
    assert parsed["args"] == {"pin": "1.2.0"}
    assert parsed["first_input"]["form"] == "QS[<target>] TS EX --pin 1.2.0 --one-session"
    assert PARSER.parse_pipeline("forge-quick cognee")["one_session"] is False
    assert PARSER.parse_pipeline("forge-quick cognee --one-session --one-session")["valid"] is True


def test_the_handoff_line_is_no_workflow_result_line(chain):
    """The parked session's last line never reads as a workflow's envelope line (SKF_<NAME>_RESULT_JSON), so no
    `step --envelope` takes it for a workflow's outcome."""
    _start_split(chain, "forge-quick cognee")
    line = chain.ran("QS")["handoff"]["line"]
    assert mod._ENVELOPE_RE.search(line) is None
    assert "\n" not in line and line.isascii()


def test_the_contracts_and_the_run_procedure_document_the_session_policies():
    contracts = _read(CONTRACTS)
    rows = _table(_section(contracts, "## Sessions"))
    assert [re.findall(r"`([a-z]+)`", row[0])[0] for row in rows] == ["split", "advice", "offer", "single"]
    assert sorted(mod.SESSION_POLICIES) == sorted(["split", "advice", "offer", "single"])
    assert "SKF_PIPELINE_HANDOFF_JSON: " in _section(contracts, "## Sessions")
    assert "The forger never starts a session itself" in contracts
    text = _read(PIPELINE_MODE)
    assert '--sessions {pipeline_sessions} --input-file "{input_dir}/invocation.txt"' in text
    assert 'reopen --journal "<journal>" --sessions {pipeline_sessions}' in text
    hand_off = text.split("7. **End a parked session.**", 1)[1].split("\n## ", 1)[0]
    for token in ("writes no pipeline result", "`prompt`", "`--split-sessions`",
                  "display the `handoff`'s `line` verbatim as the very last line"):
        assert token in hand_off, token
    assert "When the call's `boundary` is `handoff`" in _step_d()


def test_the_split_is_opt_in_and_a_headless_chain_runs_in_one_session_by_default():
    """D1: through 14.x a headless chain is one session, so one `claude -p` call still runs a whole chain; only
    `--split-sessions` runs one workflow per session, and every page that says so names 15.0's planned flip."""
    step3 = _read(PIPELINE_MODE).split("3. **Force `{headless_mode}` = true**", 1)[1].split("\n4. ", 1)[0]
    assert "`single` when the `{headless_mode}` On Activation step 4 resolved is true" in step3
    assert (_start_binding(headless=True), _start_binding(headless=False)) == ("single", "advice")
    assert _start_binding(headless=False, offer_fresh_session=True) == "offer"
    assert "`split` when" not in step3
    assert "An invocation that carries `--split-sessions` (the parse's `split`) runs one workflow per session" in step3
    rows = {re.findall(r"`([a-z]+)`", row[0])[0]: row[1] for row in _table(_section(_read(CONTRACTS), "## Sessions"))}
    assert rows["split"] == "an invocation that carries `--split-sessions`"
    assert rows["single"].startswith("a headless start")
    for page in (CONTRACTS, REPO / "docs" / "workflows.md", REPO / "docs" / "forge-auto.md"):
        assert "15.0 plans to make" in _read(page), page
    assert "--headless --split-sessions'" in _read(REPO / "docs" / "workflows.md")


# --------------------------------------------------------------------------
# Sessions: an interactive chain offers a fresh session at the CS-to-TS boundary (#N12, D8)
# --------------------------------------------------------------------------

FORGE = f"forge {HONO} hono"


def test_an_interactive_chain_is_offered_a_fresh_session_after_create_skill_only(chain):
    """Under `offer` the chain runs on in this session; only a CS whose next step is TS reports `offer`, and the
    step call parks nothing: the user decides."""
    assert _start_split(chain, FORGE, sessions="offer")["sessions"] == "offer"
    assert chain.ran("BS")["boundary"] is None
    cs = chain.ran("CS")
    assert (cs["boundary"], cs["handoff"], cs["next"]["code"]) == ("offer", None, "TS")
    assert chain.data()["status"] == "running"
    # Declining is going on here: the next step records as in any chain.
    assert chain.ran("TS")["boundary"] is None
    assert chain.step("EX")["boundary"] is None
    assert chain.finish()["pipeline_status"] == "success"


def test_accepting_the_offer_parks_the_chain_for_the_line_the_user_pastes(chain):
    prompt = f"/skf-forger resume {_start_split(chain, FORGE, sessions='offer')['run_id']}"
    chain.ran("BS")
    chain.ran("CS")
    chain.clock.tick()
    parked = chain.cli("handoff", "--journal", chain.journal)
    handoff = parked["handoff"]
    assert (handoff["prompt"], handoff["resume_at"]["code"], handoff["remaining"]) == (prompt, "TS", ["TS", "EX"])
    assert _handoff_line(handoff)["prompt"] == prompt
    assert chain.data()["status"] == "handoff"
    assert [h["code"] for h in chain.data()["handoffs"]] == ["TS"]
    offer = chain.resume()
    assert (offer["kind"], offer["route"]) == ("handoff", "resume at TS: TS EX")
    reopened = _reopen(chain, sessions="offer")
    assert reopened["next"]["inputs"] == {"skill_name": "hono"}
    assert chain.ran("TS")["boundary"] is None


def test_quick_skill_and_one_session_chains_are_offered_nothing(chain, tmp_path, cli, clock):
    _start_split(chain, "forge-quick cognee", sessions="offer")
    assert chain.ran("QS")["boundary"] is None
    other = Chain(tmp_path / "one", cli, clock)
    _start_split(other, FORGE + " --one-session", sessions="offer")
    other.ran("BS")
    assert other.ran("CS")["boundary"] is None


def _step_f() -> str:
    """pipeline-mode.md step 4f: what a session does at an `advice` or `offer` boundary."""
    return _read(PIPELINE_MODE).split("   - f. **A fresh session after Create Skill**", 1)[1].split("\n5. ", 1)[0]


def test_a_chain_started_without_headless_reaches_no_blocking_boundary_by_default(chain, tmp_path, cli, clock):
    """Release policy (audit-runs-exits-1): a 14.0.2 chain started without `--headless` ran to its end, so in 14.x
    the fresh-session question is opt-in. By default step 3 binds `advice`: after CS, with TS next, the step call
    reports `advice`, parks nothing and the chain runs on to its pipeline result, as a `claude -p` session without
    `--headless` needs. A resume binds the same, and so does a chain cut off before the boundary."""
    sessions = _start_binding(headless=False)
    assert sessions == "advice"
    assert _start_split(chain, FORGE_AUTO, sessions=sessions)["sessions"] == "advice"
    for code in ("AN", "BS"):
        assert chain.ran(code)["boundary"] is None
    cs = chain.ran("CS")
    assert (cs["boundary"], cs["handoff"], cs["next"]["code"]) == ("advice", None, "TS")
    assert chain.data()["status"] == "running" and chain.data()["handoffs"] == []
    for code in ("TS", "EX"):
        assert chain.ran(code)["boundary"] is None
    assert chain.finish()["pipeline_status"] == "success"
    written = json.loads(_read(chain.sidecar / "pipeline-result-latest.json"))
    assert [(s["code"], s["status"]) for s in written["summary"]["steps"]] == [
        (code, "completed") for code in ("AN", "BS", "CS", "TS", "EX")]
    # An interactive resume of a chain cut off before CS binds `advice` too, and reaches the same boundary.
    cut = Chain(tmp_path / "cut", cli, clock)
    _start_split(cut, FORGE, sessions=sessions)
    cut.ran("BS")
    assert cut.resume()["kind"] == "interrupted"
    assert _reopen(cut, sessions=_resume_binding(headless=False))["sessions"] == "advice"
    assert cut.ran("CS")["boundary"] == "advice" and cut.data()["status"] == "running"
    # A headless start binds `single`, as on 14.0.2: no boundary at all.
    headless = Chain(tmp_path / "headless", cli, clock)
    _start_split(headless, FORGE, sessions=_start_binding(headless=True))
    headless.ran("BS")
    assert headless.ran("CS")["boundary"] is None


def test_the_offer_appears_only_with_the_preference_as_built(chain, tmp_path, cli, clock):
    """With `offer_fresh_session: true` (preflight's `derived.offer_fresh_session`) step 3 binds `offer`, and the
    chain reaches the question #1381 built: boundary `offer` after CS, with TS next, and nothing parked until F."""
    sessions = _start_binding(headless=False, offer_fresh_session=True)
    assert sessions == "offer"
    _start_split(chain, FORGE, sessions=sessions)
    chain.ran("BS")
    cs = chain.ran("CS")
    assert (cs["boundary"], cs["handoff"], cs["next"]["code"]) == ("offer", None, "TS")
    assert chain.data()["status"] == "running"
    parked = chain.cli("handoff", "--journal", chain.journal)
    assert parked["handoff"]["prompt"] == f"/skf-forger resume {chain.data()['run_id']}"
    # `--one-session` skips the advice and the question alike, and a Quick Skill chain reaches neither.
    for name, invocation, codes in (("one", FORGE + " --one-session", ("BS", "CS")),
                                    ("quick", "forge-quick cognee", ("QS",))):
        for policy in ("advice", "offer"):
            other = Chain(tmp_path / f"{name}-{policy}", cli, clock)
            _start_split(other, invocation, sessions=policy)
            assert [other.ran(code)["boundary"] for code in codes] == [None] * len(codes), (name, policy)


def test_the_advice_asks_nothing_and_names_how_to_get_a_fresh_session():
    """Step f's default branch says why and how to get a fresh session next time in two sentences, and goes on:
    no [F]/[C], no wait, and nothing to do now, since Test Skill is already running when the user reads it."""
    advice = _step_f().split("\n     - **`advice`**, the default:", 1)[1].split("\n     - **`offer`**", 1)[0]
    for token in ("say in two sentences why a fresh session helps and how to get one next time",
                  "Create Skill alone fills most of a context window",
                  "next time, set `offer_fresh_session: true` in `preferences.yaml`, which has Ferris offer one fresh "
                  "session at this point, or, for a script, start the chain with `--split-sessions`",
                  "Name nothing to do now", "Ask nothing and do not wait",
                  "go on with the `next` entry in this session, so the chain never stops here"):
        assert token in advice, token
    for token in ("**[F]**", "**[C]**", "ask once", "handoff --journal", "`/skf-forger resume`", "stop this",
                  "stop here"):
        assert token not in advice, token
    assert "\n     - **`offer`**, which the user opted in to:" in _step_f()


def test_the_docs_say_a_chain_asks_nothing_by_default_and_name_the_preference():
    """forge-auto.md and index.md say again what 14.0.2 promised; the preference is in the shipped template, the
    preferences table, the workflows guide and the contracts, each with its default."""
    forge_auto = _read(REPO / "docs" / "forge-auto.md")
    assert "so no stage stops to ask you anything" in forge_auto
    assert "asks one question between stages" not in forge_auto
    assert "takes one command and asks you nothing along the way." in _read(REPO / "docs" / "index.md")
    template = _read(SRC / "bmod-skf" / "scripts" / "forger" / "preferences.yaml")
    assert re.search(r"^offer_fresh_session: false$", template, re.M)
    rows = [line for line in _read(REPO / "docs" / "getting-started.md").splitlines()
            if line.startswith("| `offer_fresh_session`")]
    assert len(rows) == 1 and rows[0].rstrip(" |").endswith("`false`")
    for page in (REPO / "docs" / "workflows.md", REPO / "docs" / "agents.md", REPO / "docs" / "architecture.md",
                 CONTRACTS):
        assert "`offer_fresh_session: true`" in _read(page), page
    assert "as it should already" not in _read(REPO / "docs" / "workflows.md")
    # The advice names only what works next time: by the time the user reads it, Test Skill is already running.
    fragment = REPO / "changes" / "forger-offer-fresh-session-after-create-skill.yaml"
    for page in (REPO / "docs" / "workflows.md", REPO / "docs" / "forge-auto.md", REPO / "docs" / "agents.md",
                 CONTRACTS, fragment):
        text = _read(page)
        assert "how to get one next time" in text, page
        for phrase in ("stop the session there", "stop there and run", "stop and run", "stop this session"):
            assert phrase not in text, (page, phrase)
    # 1389 round 1: the preference leads the advice and `--split-sessions` is named for scripts; the pages that state the
    # advice give its condition; a `claude -p` chain must still pass `--headless`, since a chain started without it
    # can ask before it starts.
    for page in (REPO / "docs" / "workflows.md", CONTRACTS, fragment):
        text = _read(page)
        tail = text.split("how to get one next time", 1)[1]
        split_at = tail.index("`--split-sessions`")
        preference_at = min(tail.index(name) for name in ("offer_fresh_session", "the new preference") if name in tail)
        assert preference_at < split_at, page
        assert "for a script" in tail[:split_at] or "A script can instead" in tail[:split_at], page
    # 1389 round 2: the condition also names the preference that makes a chain headless, and `--split-sessions` as the
    # other case with no advice; the advice bullet points up to the `--split-sessions` bullet. 1390 round 1: worded so
    # it cannot read as a second case that gets the advice.
    for page in (REPO / "docs" / "agents.md", REPO / "docs" / "architecture.md"):
        text = _read(page)
        assert ("In a chain started neither with `--headless` nor with `headless_mode: true` in your preferences, "
                "after Create Skill, with Test Skill next, Ferris says why a fresh session helps") in text, page
        assert ("(`--one-session` skips this, and `--split-sessions` parks the chain after every workflow instead)"
                in text), page
    assert "then goes on (`--one-session` skips this, and `--split-sessions` parks the chain after every workflow " \
           "instead). Set `offer_fresh_session: true` in your preferences" in _read(REPO / "docs" / "agents.md")
    workflows = _read(REPO / "docs" / "workflows.md")
    assert "A script that runs a chain with `claude -p` must pass `--headless`." in workflows
    assert "it can still ask before it starts" in workflows
    assert "in a session of its own (see the point above)." in workflows
    assert "offer the same split" not in _read(REPO / "ROADMAP.md")
    # The other pages state the same rule without the preference as its condition.
    assert "A script that runs forge-auto with `claude -p` must pass `--headless`: without it," in forge_auto
    assert "A `claude -p` chain must pass `--headless` either way" in rows[0]
    assert "A script that runs a chain with `claude -p` must still pass `--headless`: without it," in _read(fragment)
    for text in (forge_auto, rows[0], _read(fragment)):
        assert "With that preference set, a script" not in text
        assert "with it set must pass" not in text
        assert "With `offer_fresh_session: true`, a script" not in text
    # 1390 round 1: the user docs and the fragment that state the advice, and the preferences template that
    # sets it, give that whole condition too; forge-auto's headless branch names the preference beside `--headless`.
    neither = "neither with `--headless` nor with `headless_mode: true`"
    assert f"A chain you start {neither} in your preferences runs in your session" in workflows
    assert f"Started {neither} in your preferences, it runs in your session" in forge_auto
    assert ("Started headless itself (`--headless`, or `headless_mode: true` in your preferences), forge-auto "
            "runs all five stages in one session") in forge_auto
    assert f"| In a chain started {neither}, ask once Create Skill finishes" in rows[0]
    assert f"A chain started {neither} in your preferences, such as `@Ferris forge-auto" in _read(fragment)
    comments = " ".join(line.lstrip("#").strip() for line in template.splitlines() if line.startswith("#"))
    assert ("in a chain started neither with --headless nor with headless_mode: true above, whether to go on in a "
            "fresh session") in comments
    pages = (REPO / "docs" / "agents.md", REPO / "docs" / "architecture.md", REPO / "docs" / "workflows.md",
             REPO / "docs" / "forge-auto.md", REPO / "docs" / "getting-started.md", fragment)
    for page, text in [(page, _read(page)) for page in pages] + [("preferences.yaml", comments)]:
        text = text.lower().replace("`", "")
        for phrase in ("started without --headless", "start without --headless", "started interactively",
                       "(or headless_mode: true in your preferences)"):
            assert phrase not in text, (page, phrase)


def test_handoff_parks_only_a_running_chain_with_a_step_done_and_one_left(chain):
    _start_split(chain, FORGE, sessions="offer")
    early = chain.cli("handoff", "--journal", chain.journal, code=1)
    assert early["error"] == "nothing-to-park"
    chain.ran("BS")
    chain.ran("CS")
    chain.cli("handoff", "--journal", chain.journal)
    again = chain.cli("handoff", "--journal", chain.journal, code=1)
    assert again["error"] == "not-running"
    _reopen(chain, sessions="offer")
    chain.halt("TS", "FAIL")
    assert chain.cli("handoff", "--journal", chain.journal, code=1)["error"] == "not-running"


def test_the_run_procedure_offers_the_split_and_never_forces_it(chain):
    """Step f gives the reason, asks once with C (go on here) as the default, and parks the chain only on F,
    with the documented call, which runs as written."""
    text = _read(PIPELINE_MODE)
    offer = _step_f().split("\n     - **`offer`**", 1)[1]
    for token in ("Create Skill alone fills most of a context window", "**[F]** go on in a fresh session",
                  "**[C]** go on here", "The default is C, so this never forces a split",
                  "On C, or any other answer, go on with the `next` entry in this session"):
        assert token in offer, token
    assert "When it is `offer` or `advice`, go on with e, then with f." in _step_d()
    [call] = re.findall(r"^\s*(uv run \"\{skill-root\}/scripts/pipeline-journal\.py\" handoff .+)$", text, re.M)
    _start_split(chain, FORGE, sessions="offer")
    chain.ran("BS")
    chain.ran("CS")
    out = chain.cli(*_argv(call, {"<journal>": str(chain.journal)}))
    assert out["handoff"]["prompt"] == f"/skf-forger resume {chain.data()['run_id']}"
    hand_off = text.split("7. **End a parked session.**", 1)[1].split("\n## ", 1)[0]
    assert "or the F answer to f" in hand_off
    assert "end instead on the `prompt` in a code block of its own" in hand_off


def test_the_hand_off_ends_by_what_parked_the_chain_not_by_the_session_binding(tmp_path, cli, clock):
    """1381-split-journal-2: a session binds `{pipeline_sessions}` only to `single`, `advice` or `offer`, so step 7 ends by
    what parked the chain: a `handoff` boundary (a `--split-sessions` chain) ends on the `handoff`'s line, which the script
    reads, and the F answer to f ends on the `prompt` in a code block, a prompt that never carries `--headless`."""
    hand_off = _read(PIPELINE_MODE).split("7. **End a parked session.**", 1)[1].split("\n## ", 1)[0]
    assert "{pipeline_sessions}" not in hand_off
    boundary, answer = hand_off.split("\n   - **A `handoff` boundary**", 1)[1].split("\n   - **The F answer to f**", 1)
    assert "display the `handoff`'s `line` verbatim as the very last line, and print nothing after it" in boundary
    assert "Its `prompt` carries `--headless` because `--split-sessions`" in boundary and "code block" not in boundary
    assert "end instead on the `prompt` in a code block of its own" in answer
    assert "This `prompt` never carries `--headless`" in answer and "`line`" not in answer
    # A `--split-sessions` chain started at the keyboard (bound `offer`) still parks at a `handoff` boundary, with the
    # `--headless` prompt the first branch explains, in the line it prints.
    split = Chain(tmp_path / "split", cli, clock)
    _start_split(split, FORGE + " --split-sessions", sessions="offer")
    parked = split.ran("BS")
    prompt = f"/skf-forger resume {split.data()['run_id']} --headless"
    assert (parked["boundary"], parked["handoff"]["prompt"]) == ("handoff", prompt)
    assert _handoff_line(parked["handoff"])["prompt"] == prompt
    # Every chain that reaches the offer parks on F with the prompt to paste, never with `--headless`.
    for name, invocation, before in (("forge", FORGE, ["BS"]), ("forge-auto", FORGE_AUTO, ["AN", "BS"])):
        chain = Chain(tmp_path / name, cli, clock)
        _start_split(chain, invocation, sessions="offer")
        for code in before:
            assert chain.ran(code)["boundary"] is None
        assert chain.ran("CS")["boundary"] == "offer"
        out = chain.cli("handoff", "--journal", chain.journal)
        assert out["handoff"]["prompt"] == f"/skf-forger resume {chain.data()['run_id']}", name


# --------------------------------------------------------------------------
# Sessions: several chains parked at once (L414)
# --------------------------------------------------------------------------


def _parked(chain: Chain, skill: str, *, split: bool = True) -> dict:
    """A forge-quick chain for `skill`, parked after QS in the folders `chain` keeps: its run id, journal and prompt.
    A script starts it headless with --split-sessions, or else a user parks it by hand (`handoff`). Each chain starts
    an hour after the last."""
    chain.clock.tick(3600)
    started = _start_split(chain, f"forge-quick {skill}{' --split-sessions' if split else ''}",
                           sessions="single" if split else "offer")
    step = chain.ran("QS", "--set", f"skill_name={skill}")
    handoff = step["handoff"] or chain.cli("handoff", "--journal", chain.journal)["handoff"]
    return {"run_id": started["run_id"], "journal": Path(started["journal"]), "prompt": handoff["prompt"]}


def _pick(chain: Chain, prompt: str) -> dict:
    """What On Activation step 5 prints for a `resume` prompt: its documented call, with the --run-id argument the
    step adds when the pick names a run."""
    step = _journal_step_of_activation()
    [call] = re.findall(r"^\s*(uv run \"\{skill-root\}/scripts/pipeline-journal\.py\" resume .+)$", step, re.M)
    words = prompt.split()
    assert words[:2] == ["/skf-forger", "resume"], prompt
    named = [word for word in words[2:] if word != "--headless"]
    if named:
        assert "When the invocation's pick is `resume <run_id>`" in step
        [extra] = re.findall(r"add `(--run-id [^`]+)` to that call", step)
        call = f"{call} {extra}"
    values = {"{project-root}": str(chain.root), "{sidecar_path}": str(chain.sidecar),
              "{forge_data_folder}": str(chain.forge), "{skills_output_folder}": str(chain.skills),
              "<run_id>": " ".join(named)}
    return chain.cli(*_argv(call, values))


def _headless_offer(out: dict) -> dict:
    """The offer a headless `resume` pick takes, as the Resume paragraph says: with several parked, the first chain."""
    assert ("In `{headless_mode}`, ask nothing: the first of its `chains`, the one that started last, is the offer, and "
            "the others stay parked for the next `resume`") in _resume_section()
    return out["chains"][0] if out["status"] == "choose" else out


def _headless_reopen(chain: Chain, offer: dict, prompt: str) -> dict:
    """The documented `reopen` call of a headless session, with the flag it adds when the pick named no run id."""
    call = _pipeline_mode_calls()["reopen"]
    [extra] = re.findall(r"In `\{headless_mode\}`, when the pick named no run id, add `([^`]+)` to the call", _resume_section())
    chain.clock.tick()
    chain.journal = Path(offer["journal"])
    argv = _argv(call, _reopen_values(chain, offer))
    return chain.cli(*argv, *([extra] if prompt.split()[2:] == ["--headless"] else []))


def _ran_for_real(chain: Chain, code: str) -> dict:
    """`chain.ran`, and what a real TS or EX leaves on disk: the skill's test record, its export manifest entry."""
    skill, started = chain.data()["data"].get("skill_name"), chain.clock.now  # none before a step names it
    step = chain.ran(code)
    if code == "TS":
        _test_record(chain.forge, skill, "1.0.0", runId=mod.new_run_id(started))
    if code == "EX":
        path = chain.skills / mod.EXPORT_MANIFEST
        exports = json.loads(_read(path))["exports"] if path.is_file() else {}
        exports[skill] = {"versions": {"1.0.0": {"last_exported": f"{started:%Y-%m-%d}"}}}
        chain.skills.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"schema_version": "2", "updated_at": f"{started:%Y-%m-%dT%H:%M:%SZ}",
                                    "exports": exports}), encoding="utf-8")
    return step


def _run_headless(chain: Chain, prompt: str) -> tuple[dict, dict]:
    """The `claude -p` sessions a script runs from `prompt`, each next one from the line the last one ended on, until
    one ends without a line: the first session's `reopen` output and the pipeline result file."""
    first = None
    while True:
        offer = _headless_offer(_pick(chain, prompt))
        assert offer["user_action"] is None
        reopened = _headless_reopen(chain, offer, prompt)
        first = first or reopened
        following = reopened["next"]
        while following is not None:
            step = _ran_for_real(chain, following["code"])
            if step["boundary"] == "handoff":
                break
            following = step["next"]
        if following is None:
            assert chain.finish()["pipeline_status"] == "success"
            return first, _latest(chain)
        prompt = _handoff_line(step["handoff"])["prompt"]


def _run_to_the_end(chain: Chain, offer: dict) -> dict:
    """The sessions a script runs for a parked chain, each from the prompt the last one printed."""
    while True:
        chain.journal = Path(offer["journal"])
        reopened = _reopen(chain, sessions="single")
        step = _ran_for_real(chain, reopened["next"]["code"])
        if step["boundary"] is None:
            return chain.finish()
        offer = _pick(chain, step["handoff"]["prompt"])


def _as_14_1_0(journal: Path, skill: str = "cognee") -> dict:
    """The journal 14.1.0's script parks for `forge-quick <skill> --split-sessions`, under the run id of `journal`."""
    now = json.loads(_read(journal))
    run_id = now["run_id"]
    step = {"min": None, "mode": None, "target": None, "flags": [], "reason": None}
    parked = {
        "journal_version": 1, "run_id": run_id, "status": "handoff", "started_at": now["started_at"],
        "updated_at": now["updated_at"], "invocation": f"forge-quick {skill} --split-sessions",
        "alias": "forge-quick", "args": {"target": skill},
        "steps": [{"code": code, **step, "status": status}
                  for code, status in (("QS", "completed"), ("TS", "pending"), ("EX", "pending"))],
        "data": {"skill_name": skill}, "outputs": [], "history": [], "sessions": "split", "one_session": False,
        "split": True, "handoffs": [{"index": 1, "code": "TS", "at": now["updated_at"]}]}
    journal.write_text(json.dumps(parked, indent=2) + "\n", encoding="utf-8")
    return parked


def test_two_parked_chains_each_resume_by_the_prompt_they_printed(chain):
    """L414: each prompt names its run, so it resumes its own chain, whichever was parked last, and a chain still
    resumes once the other one finished."""
    a, b = _parked(chain, "alpha"), _parked(chain, "beta")
    assert a["prompt"] != b["prompt"]
    for parked, skill in ((a, "alpha"), (b, "beta"), (a, "alpha")):
        offer = _pick(chain, parked["prompt"])
        assert (offer["status"], offer["run_id"], offer["skill_name"]) == ("offer", parked["run_id"], skill)
        assert (Path(offer["journal"]), offer["kind"], offer["resume_at"]["code"]) == (parked["journal"], "handoff",
                                                                                       "TS")
    assert _run_to_the_end(chain, _pick(chain, b["prompt"]))["pipeline_status"] == "success"
    offer = _pick(chain, a["prompt"])
    assert (offer["status"], offer["run_id"], offer["data"]) == ("offer", a["run_id"], {"skill_name": "alpha"})
    assert _run_to_the_end(chain, offer)["pipeline_status"] == "success"
    assert _latest(chain)["run_id"] == a["run_id"]


@pytest.mark.parametrize("prompt", ["/skf-forger resume --headless", "/skf-forger resume"])
def test_the_one_parked_chain_resumes_with_no_run_id_after_another_finished(chain, prompt):
    a, b = _parked(chain, "alpha"), _parked(chain, "beta")
    _run_to_the_end(chain, _pick(chain, b["prompt"]))
    offer = _pick(chain, prompt)
    assert (offer["status"], offer["run_id"], offer["kind"], offer["parked"]) == ("offer", a["run_id"], "handoff", [])


def test_a_journal_14_1_0_parked_resumes_from_the_prompt_14_1_0_printed(chain):
    """The journal 14.1.0's script wrote, and its prompt, which names no run: the chain resumes at the step it parked
    at, with the skill handed on, and runs to its pipeline result."""
    parked = _parked(chain, "cognee")
    journal = _as_14_1_0(parked["journal"])
    offer = _pick(chain, "/skf-forger resume --headless")
    assert (offer["status"], offer["offer"], offer["kind"], offer["user_action"]) == ("offer", "resume", "handoff", None)
    assert (offer["run_id"], offer["resume_at"]) == (journal["run_id"], {"index": 1, "code": "TS"})
    assert (offer["route"], offer["data"]) == ("resume at TS: TS EX", {"skill_name": "cognee"})
    assert _run_to_the_end(chain, offer)["pipeline_status"] == "success"
    # Another chain that finished since does not hide it either.
    again, other = _parked(chain, "cognee"), _parked(chain, "beta")
    _as_14_1_0(again["journal"])
    _run_to_the_end(chain, _pick(chain, other["prompt"]))
    assert _pick(chain, "/skf-forger resume --headless")["run_id"] == again["run_id"]


def test_several_parked_chains_and_no_run_id_are_listed_not_picked(chain):
    """`choose` names every chain, newest first, and the prompt that resumes each: Ferris lists them and asks."""
    a, b = _parked(chain, "alpha"), _parked(chain, "beta", split=False)
    out = _pick(chain, "/skf-forger resume")
    assert (out["status"], out["message"]) == ("choose", "2 parked chains wait to be resumed.")
    assert "run_id" not in out and "journal" not in out
    assert [(c["run_id"], c["skill_name"], c["prompt"]) for c in out["chains"]] == [
        (b["run_id"], "beta", f"/skf-forger resume {b['run_id']}"),
        (a["run_id"], "alpha", f"/skf-forger resume {a['run_id']} --headless")]
    for listed in out["chains"]:
        assert (listed["offer"], listed["kind"], listed["route"]) == ("resume", "handoff", "resume at TS: TS EX")
        picked = _pick(chain, listed["prompt"])
        assert {key: picked[key] for key in listed if key != "prompt"} == {key: listed[key] for key in listed
                                                                           if key != "prompt"}
    assert all(run_id in out["user_action"] for run_id in (a["run_id"], b["run_id"]))
    section = _resume_section()
    assert "When On Activation step 5 printed `choose` and the user has not named a chain" in section
    assert "and ask which to resume; the one they name is the offer, with its own `journal` and `user_action`" in section


@pytest.mark.parametrize("split", [True, False], ids=["split-sessions", "parked-by-hand"])
def test_a_headless_resume_with_no_run_id_takes_the_newest_then_the_other(chain, split):
    """Release policy D1: a headless `resume` that went on in 14.1.2 goes on. With A and B parked it takes B, says in
    one warning which chain it took and how to resume the other, there and in the pipeline result's `warnings`, and
    the next one finds A; both finish."""
    a, b = _parked(chain, "alpha", split=split), _parked(chain, "beta", split=split)
    at = mod._stamp(chain.clock.now + timedelta(seconds=60))  # _headless_reopen's tick
    for taken, warnings in ((b, ["resume_took_newest: no run id was given, so `resume` took the chain on offer that "
                                 f"started last, {b['run_id']} (beta); parked at that time, {at}: "
                                 f"alpha: `{a['prompt']}`"]),
                            (a, [])):
        first, result = _run_headless(chain, "/skf-forger resume --headless")
        assert Path(first["journal"]) == taken["journal"]
        assert first.get("warnings", []) == warnings
        assert (result["run_id"], result["status"], result["warnings"]) == (taken["run_id"], "success", warnings)
        assert list(result) == _schema_keys()
    assert chain.resume()["why"] == "no-journal"


def test_a_prompt_14_1_0_printed_goes_on_with_two_chains_it_parked(chain):
    """Both prompts 14.1.0 printed are `/skf-forger resume --headless`: run one after the other, as its callers run
    them, each takes a chain, the newest first, and both finish."""
    a, b = _parked(chain, "cognee"), _parked(chain, "beta")
    for parked, skill in ((a, "cognee"), (b, "beta")):
        assert "warnings" not in _as_14_1_0(parked["journal"], skill)
    results = [_run_headless(chain, "/skf-forger resume --headless")[1] for _ in range(2)]
    assert [(r["run_id"], r["status"], len(r["warnings"])) for r in results] == [
        (b["run_id"], "success", 1), (a["run_id"], "success", 0)]


def test_of_two_parked_chains_of_one_skill_the_second_needs_its_run_id(chain):
    """The first chain's TS tests the skill after the second one parked, so `resume` with no id offers nothing, as
    before; the second chain's own prompt still resumes it, and the warning of the first names that prompt."""
    a, b = _parked(chain, "cognee"), _parked(chain, "cognee")
    _, result = _run_headless(chain, "/skf-forger resume --headless")
    assert (result["run_id"], result["status"]) == (b["run_id"], "success")
    assert f"`{a['prompt']}`" in result["warnings"][0]
    out = _pick(chain, "/skf-forger resume --headless")
    assert (out["status"], out["why"]) == ("none", "tested-after")
    assert f"`{a['prompt']}` still resumes its parked chain" in out["message"]
    _, result = _run_headless(chain, a["prompt"])
    assert (result["run_id"], result["status"]) == (a["run_id"], "success")
    assert ("A test of a parked chain's own skill after it parked, such as the one another chain of that skill runs, "
            "takes the chain off offer, and so does an export of that skill on a later day: then only its run id "
            "resumes it.") in _resume_bullet()


def test_only_a_headless_pick_with_no_run_id_warns_of_the_chains_it_leaves(chain):
    """A caller that named its chain, and a user who picked one, left the others on purpose. A chain parked behind a
    newer one that was cut off is named too, and a warning that is there when the chain halts again reaches the result
    beside what `finish` could not do."""
    a, b = _parked(chain, "alpha"), _parked(chain, "beta")
    named = _headless_reopen(chain, _pick(chain, b["prompt"]), b["prompt"])
    assert "warnings" not in named and chain.data()["warnings"] == []
    # B was cut off in this session: it is the newest, and A alone is parked.
    offer = _pick(chain, "/skf-forger resume --headless")
    assert (offer["status"], offer["run_id"], offer["kind"]) == ("offer", b["run_id"], "interrupted")
    [warning] = _headless_reopen(chain, offer, "/skf-forger resume --headless")["warnings"]
    assert b["run_id"] in warning and warning.endswith(f": alpha: `{a['prompt']}`")
    chain.halt("TS", "FAIL")
    finished = chain.finish()
    assert finished["warnings"] == [warning] == _latest(chain)["warnings"]
    assert _pick(chain, a["prompt"])["run_id"] == a["run_id"]


def test_the_newest_chain_is_offered_as_before_and_names_the_one_parked_behind_it(chain):
    """One parked chain and a newer one stopped mid-step: `resume` offers the newest journal, as 14.1.0 did, and lists
    the parked one; once the newer chain is superseded, the parked one is offered."""
    a = _parked(chain, "alpha")
    chain.clock.tick(3600)
    newer = chain.start("forge-quick beta")
    offer = chain.resume()
    assert (offer["status"], offer["run_id"], offer["kind"]) == ("offer", newer["run_id"], "interrupted")
    assert [(c["run_id"], c["prompt"]) for c in offer["parked"]] == [(a["run_id"], a["prompt"])]
    # A third chain finishes: it supersedes the one that stopped mid-step, never the parked one.
    chain.clock.tick(3600)
    _succeed_forge_quick(chain)
    chain.finish()
    offer = chain.resume()
    assert (offer["status"], offer["run_id"], offer["parked"]) == ("offer", a["run_id"], [])
    # The superseded chain still resumes by its run id.
    assert _pick(chain, f"/skf-forger resume {newer['run_id']}")["kind"] == "interrupted"


def test_a_newer_stopped_chain_joins_the_list_of_several_parked_ones(chain):
    a, b = _parked(chain, "alpha"), _parked(chain, "beta")
    chain.clock.tick(3600)
    halted = chain.start("forge-quick gamma")
    chain.ran("QS", "--set", "skill_name=gamma")
    chain.halt("TS", "INCONCLUSIVE")
    out = chain.resume()
    assert (out["status"], out["message"]) == ("choose", "2 parked chains wait to be resumed.")
    assert [(c["run_id"], c["kind"]) for c in out["chains"]] == [
        (halted["run_id"], "quality"), (b["run_id"], "handoff"), (a["run_id"], "handoff")]
    assert out["chains"][0]["user_action"] == mod.USER_ACTIONS["add-evidence"]


def test_a_reopened_chain_is_superseded_only_by_a_result_recorded_after_its_last_write(chain):
    """Once a session reopened a parked chain it can stop again: a chain that finished while it waited says nothing
    about it, one that finished since supersedes it, as for any stopped chain."""
    a, b = _parked(chain, "alpha"), _parked(chain, "beta")
    _run_to_the_end(chain, _pick(chain, b["prompt"]))
    chain.clock.tick(3600)
    chain.journal = a["journal"]
    _reopen(chain, sessions="single")
    offer = chain.resume()  # killed in TS
    assert (offer["status"], offer["run_id"], offer["kind"]) == ("offer", a["run_id"], "interrupted")
    chain.halt("TS", "FAIL")
    chain.finish()
    offer = chain.resume()
    assert (offer["status"], offer["route"]) == ("offer", "US alpha --from-test-report, then TS EX")
    chain.clock.tick(3600)
    _succeed_forge_quick(chain)
    chain.finish()
    assert chain.resume()["why"] == "later-pipeline"


def test_another_chains_export_the_same_day_keeps_a_parked_chain(chain):
    """Any skill's export moves the manifest's time, and an entry holds a day only, so for a parked chain only an
    export of its skill on a later day counts; a chain that is not parked keeps the same-day rule."""
    a = _parked(chain, "alpha")  # parked on 2026-10-01 at 13:01
    skills = chain.skills
    manifest = {"schema_version": "2", "updated_at": "2026-10-01T15:00:00Z", "exports": {
        "alpha": {"versions": {"1.0.0": {"last_exported": "2026-10-01"}}},
        "beta": {"versions": {"1.0.0": {"last_exported": "2026-10-01"}}}}}
    skills.mkdir(parents=True)
    (skills / mod.EXPORT_MANIFEST).write_text(json.dumps(manifest), encoding="utf-8")
    assert (chain.resume()["status"], chain.resume()["run_id"]) == ("offer", a["run_id"])
    # Its own export that day reads the same, so the guide says the chain stays on offer, and what to do.
    assert ("An export of its skill on the day it parked does not, so Ferris still offers the chain: drop the offer if "
            "that export was all it had left to do.") in _resume_bullet()
    manifest["exports"]["alpha"]["versions"]["1.0.0"]["last_exported"] = "2026-10-02"
    (skills / mod.EXPORT_MANIFEST).write_text(json.dumps(manifest), encoding="utf-8")
    out = chain.resume()
    assert (out["status"], out["why"]) == ("none", "exported-after")
    assert a["prompt"] in out["message"]


def test_a_test_of_its_skill_drops_the_offer_and_the_run_id_still_resumes_the_chain(chain):
    a = _parked(chain, "alpha")
    _test_record(chain.forge, "alpha", "1.0.0", runId="20261001T140000Z-0000cafe")
    out = chain.resume()
    assert (out["status"], out["why"]) == ("none", "tested-after")
    assert f"`{a['prompt']}` still resumes its parked chain" in out["message"]
    assert _pick(chain, a["prompt"])["run_id"] == a["run_id"]


def test_a_run_id_offers_its_chain_whatever_it_stopped_on(chain):
    """A chain that halted or was cut off resumes by its run id too, with a newer journal and a later result there."""
    chain.start("forge-quick alpha")
    chain.ran("QS", "--set", "skill_name=alpha")
    chain.halt("TS", "FAIL")
    chain.finish()
    halted = chain.data()["run_id"]
    chain.clock.tick(3600)
    _succeed_forge_quick(chain)
    chain.finish()
    chain.clock.tick(3600)
    chain.start("forge-quick beta")
    offer = _pick(chain, f"/skf-forger resume {halted}")
    assert (offer["status"], offer["offer"], offer["run_id"]) == ("offer", "repair", halted)
    assert (offer["route"], offer["parked"]) == ("US alpha --from-test-report, then TS EX", [])


@pytest.mark.parametrize("run_id", ["..", "hono", "20261001T120000Z", "20261001T120000Z-3f9a1c2e/../x", "",
                                    "20261001T120000Z-3f9a1c2e\n", "$(id)", "\uff12\uff10261001T120000Z-3f9a1c2e"])
def test_a_run_id_of_another_shape_reads_nothing(chain, run_id):
    _parked(chain, "alpha")
    out = chain.cli("resume", "--run-root", chain.run_root, "--result-dir", chain.sidecar, "--run-id", run_id)
    assert (out["status"], out["why"], out["journal"]) == ("none", "no-journal", None)
    assert "is not a run id" in out["message"]


def test_a_run_id_with_no_chain_to_resume_says_why(chain):
    """A prompt run again after its chain ended, a run that never was, a journal that does not read, and a halt no
    resume fixes: each makes no offer, and no other chain is offered in its place."""
    parked, ended = _parked(chain, "alpha"), _parked(chain, "beta")
    _run_to_the_end(chain, _pick(chain, ended["prompt"]))
    out = _pick(chain, ended["prompt"])
    assert (out["status"], out["why"]) == ("none", "no-journal")
    assert out["message"] == f"Run {ended['run_id']} ended with the pipeline result success and left no journal."
    out = _pick(chain, "/skf-forger resume 20200101T000000Z-00000000")
    assert (out["why"], out["message"]) == ("no-journal", "Run 20200101T000000Z-00000000 left no journal.")
    parked["journal"].write_bytes(b"{not json")
    out = _pick(chain, parked["prompt"])
    assert (out["status"], out["message"]) == ("none", f"The journal of run {parked['run_id']} cannot be read.")
    assert out["warnings"] == [f"journal_unreadable: {parked['journal'].as_posix()}"]
    chain.start(FORGE_AUTO)
    chain.halt("AN", "no-skillable-units")
    out = _pick(chain, f"/skf-forger resume {chain.data()['run_id']}")
    assert (out["status"], out["why"]) == ("none", "nothing-to-resume")


def test_the_skill_takes_a_run_id_wherever_it_takes_resume():
    """SKILL.md: the pick, the greeting, a headless start with no pick, Dispatch and a dropped offer read `choose`."""
    text = _read(FORGER_SKILL)
    step = _journal_step_of_activation()
    for token in ("`status` `choose`", "`chains`", "`parked`", "`prompt`",
                  "with the `message` \"That is not a run id, such as 20261001T120000Z-3f9a1c2e.\"",
                  "(a headless `resume` pick takes the first instead, the one that started last)"):
        assert token in step, token
    greeting = text.split("6. **Greet, then dispatch or wait.**", 1)[1].split("\n", 1)[0]
    assert "does, with or without the `<run_id>` of one chain after it, while" in greeting
    assert ("On `choose`, list each of its `chains` by its `kind`, as a single offer is (its `run_id`, `skill_name` and "
            "`route`; for an `interrupted` one, say too that it may still be running in another session, with its last "
            "write `updated_at`), and ask which one to resume.") in greeting
    assert "each of its `chains` by `run_id`, `kind` and `route`" in greeting
    assert 'on `choose`, it reads "For the menu, start me without `--headless`, or <user_action>."' in greeting
    dispatch = text.split("**Dispatch**", 1)[1].split("## Inline Actions", 1)[0]
    assert ("or the pick `resume` (`campaign resume` is CA's), with or without a run id → run the Resume procedure of "
            "**Pipeline Mode** below, which runs step 5's call again for a run id that call was not given.") in dispatch
    assert "with the `journal` of the offer, or of the chain the user names among `chains` or `parked`" in dispatch


def _resume_bullet() -> str:
    """The workflows guide's Resume point."""
    [bullet] = [line for line in _read(REPO / "docs" / "workflows.md").splitlines() if line.startswith("- **Resume:**")]
    return bullet


def test_resume_alone_takes_the_chain_that_started_last_not_the_one_that_stopped_last(chain):
    """A starts, B starts and parks, then A halts: `resume` takes B, as 14.1.2 did, and names A nowhere; A resumes by
    its run id. The texts say started last, and that any other stopped chain needs its run id."""
    a, b = _parked(chain, "alpha", split=False), _parked(chain, "beta", split=False)
    chain.journal = a["journal"]
    _reopen(chain, sessions="single")
    chain.halt("TS", "FAIL")
    chain.finish()
    offer = chain.resume()
    assert (offer["status"], offer["run_id"], offer["kind"], offer["parked"]) == ("offer", b["run_id"], "handoff", [])
    assert _pick(chain, f"/skf-forger resume {a['run_id']}")["route"] == "US alpha --from-test-report, then TS EX"
    # The same with two chains that halted, the older one last.
    chain.journal = b["journal"]
    _reopen(chain, sessions="single")
    chain.halt("TS", "INCONCLUSIVE")
    chain.journal = a["journal"]
    chain.reopen()
    chain.ran("US", "--set", "skill_name=alpha")
    chain.halt("TS", "FAIL")
    offer = chain.resume()
    assert (offer["run_id"], offer["kind"], offer["parked"]) == (b["run_id"], "quality", [])
    assert ("`resume` alone takes the chain that started last when it has an offer, else the parked one that started "
            "last; any other stopped chain needs its run id.") in _resume_bullet()
    contracts = _section(_read(CONTRACTS), "## Resume and Repair")
    assert "newest here means the chain that started last, whichever stopped last" in contracts
    assert "An older chain that halted or was cut off is in no list: only its run id resumes it." in contracts


def test_an_interrupted_chain_in_the_list_says_it_may_still_run(chain):
    """With two chains parked and a third one running, the third is first in the list: `choose` says how each stopped,
    with the last write of the one that may run in another session, and its example names a parked chain. The texts ask
    once before resuming that one, as docs/agents.md promises."""
    a, b = _parked(chain, "alpha"), _parked(chain, "beta", split=False)
    chain.clock.tick(3600)
    running = chain.start("forge-quick gamma")
    written = chain.data()["updated_at"]
    out = chain.resume()
    assert [(c["run_id"], c["kind"], c["updated_at"]) for c in out["chains"]][0] == (running["run_id"], "interrupted",
                                                                                   written)
    assert out["user_action"] == (
        f"name the chain to resume by its run id, as in `/skf-forger resume {b['run_id']}` (a script adds --headless): "
        f"{running['run_id']} (forge-quick gamma, cut off mid-step or still running in another session, last write "
        f"{written}: resume at QS: QS TS EX); {b['run_id']} (beta, parked: resume at TS: TS EX); "
        f"{a['run_id']} (alpha, parked: resume at TS: TS EX)")
    chain.halt("QS", "no-result")
    assert f"{running['run_id']} (forge-quick gamma, halted: resume at QS: QS TS EX)" in chain.resume()["user_action"]
    section = _resume_section()
    assert "show its `chains` (each one's `kind`, `run_id`, `skill_name`, `route` and `updated_at`)" in section
    assert ("When the chain the user names, in that list or by a run id typed at the menu, is `interrupted`, it may "
            "still be running in another session: name its `updated_at` and confirm once before resuming it.") in section
    assert ("asks once more before he resumes one that was cut off mid-step, since it may still be running in another "
            "session") in _resume_bullet()
    assert ("and once more before it resumes an `interrupted` one, which may still run in another session"
            in _section(_read(CONTRACTS), "## Resume and Repair"))


def test_a_run_id_typed_at_the_menu_runs_the_resume_call_again():
    """Step 5's call had no run id, so its answer can hold another chain or none: the procedure asks for that one."""
    section = _resume_section()
    assert ("When the pick names a run id that On Activation step 5's call was not given, as one typed at the menu does, "
            "run that call again with `--run-id \"<run_id>\"`, under that step's rule for the id's shape: what it prints "
            "replaces step 5's answer.") in section
    assert 'With no offer from that call, HALT with "**Nothing to resume.**"' in section


def test_only_text_of_a_run_ids_shape_reaches_a_command_line(chain):
    """SKILL.md makes no call for another shape, and a journal that holds one does not read, so no prompt prints it."""
    step = _journal_step_of_activation()
    example, shape = re.search(r"such as `([^`]+)`\).+?Only an id of that shape \(([^)]+)\) goes on a command line\. When "
                               r"`resume` is followed by a word of any other shape that is not a flag \(`--headless` and "
                               r"`-H` are flags: `resume --headless` names no run id and runs the call as it stands\), make "
                               r"no call, and read the answer as `status` `none`", step, re.S).groups()
    assert mod._RUN_ID_RE.fullmatch(example) and shape == "8 digits, `T`, 6 digits, `Z`, a dash, 8 lowercase hex digits"
    parked = _parked(chain, "alpha")
    for run_id in ('x"; touch pwn; "', f"{parked['run_id']}\n", ""):
        parked["journal"].write_text(json.dumps({**chain.data(), "run_id": run_id}), encoding="utf-8")
        out = chain.resume()
        assert (out["status"], out["warnings"]) == ("none", [f"journal_unreadable: {parked['journal'].as_posix()}"])
        assert "touch" not in json.dumps(out)


def test_each_headless_pick_with_no_run_id_names_the_chains_parked_then(chain):
    """The warning is read when the chain ends, so it says when it was true, and a later pick of the same chain with no
    run id replaces it, with nothing when no other chain waits any more."""
    a, b, c = (_parked(chain, skill) for skill in ("alpha", "beta", "gamma"))

    def take_c() -> tuple[str, list]:
        """A headless session with no run id takes C: when, and the warnings it printed, which the journal keeps."""
        out = _headless_reopen(chain, _headless_offer(_pick(chain, "/skf-forger resume --headless")),
                               "/skf-forger resume --headless")
        assert chain.journal == c["journal"] and chain.data()["warnings"] == out.get("warnings", [])
        return mod._stamp(chain.clock.now), chain.data()["warnings"]

    at, [warning] = take_c()
    assert warning.endswith(f"; parked at that time, {at}: beta: `{b['prompt']}`, alpha: `{a['prompt']}`")
    _ran_for_real(chain, "TS")  # C parks again, at EX
    _run_headless(chain, a["prompt"])
    at, [warning] = take_c()  # and is cut off there
    assert warning.endswith(f"; parked at that time, {at}: beta: `{b['prompt']}`")
    _run_headless(chain, b["prompt"])
    assert take_c()[1] == []
    _ran_for_real(chain, "EX")
    chain.finish()
    assert (_latest(chain)["run_id"], _latest(chain)["warnings"]) == (c["run_id"], [])
    assert "Say it in one line, and again in step 6's summary." in _resume_section()


def test_the_headless_warning_names_parked_chains_alone(chain):
    """A chain cut off behind the one taken resumes by its run id, but no list has it, nor does the warning."""
    a, b = _parked(chain, "alpha"), _parked(chain, "beta")
    c = _parked(chain, "gamma")
    chain.journal = b["journal"]
    _reopen(chain)  # cut off in TS
    out = _headless_reopen(chain, _headless_offer(_pick(chain, "/skf-forger resume --headless")),
                           "/skf-forger resume --headless")
    assert Path(out["journal"]) == c["journal"]
    assert a["run_id"] in out["warnings"][0] and b["run_id"] not in out["warnings"][0]


def test_an_old_run_folder_with_no_journal_adds_no_warning(chain):
    """As before, an unreadable journal is named only when it is newer than every one that reads; `choose` names it
    too."""
    old = chain.run_root / "skf-forger-20200101T000000Z-00000000"
    old.mkdir(parents=True)
    _parked(chain, "alpha")
    assert "warnings" not in chain.resume()
    newer = chain.run_root / "skf-forger-20991231T000000Z-00000000"
    newer.mkdir()
    named = [f"journal_unreadable: {(newer / mod.JOURNAL).as_posix()}"]
    assert (chain.resume()["status"], chain.resume()["warnings"]) == ("offer", named)
    _parked(chain, "beta")
    assert (chain.resume()["status"], chain.resume()["warnings"]) == ("choose", named)


def test_the_newest_chain_that_needs_the_user_stays_first(chain):
    """A headless `resume` with no run id stops on it each time; the chain parked behind it runs by its prompt."""
    a, b = _parked(chain, "alpha"), _parked(chain, "beta")
    _headless_reopen(chain, _headless_offer(_pick(chain, "/skf-forger resume --headless")), "/skf-forger resume --headless")
    chain.halt("TS", "INCONCLUSIVE")
    assert a["prompt"] in chain.finish()["warnings"][0]
    for _ in range(2):
        offer = _headless_offer(_pick(chain, "/skf-forger resume --headless"))
        assert (offer["run_id"], offer["user_action"]) == (b["run_id"], mod.USER_ACTIONS["add-evidence"])
        assert [c["prompt"] for c in offer["parked"]] == [a["prompt"]]
    assert _run_headless(chain, a["prompt"])[1]["status"] == "success"
    assert ("If the chain it takes needs you to act first, each later headless `resume` with no run id stops on that "
            "chain again, so run the other chains by their own prompts.") in _resume_bullet()


@pytest.mark.parametrize(("invocation", "before", "stays"), [
    pytest.param(f"{FORGE_AUTO} --split-sessions", ("AN",), True, id="forge-auto-after-AN"),
    pytest.param(f"{FORGE_AUTO} --split-sessions", ("AN", "BS"), True, id="forge-auto-after-BS"),
    pytest.param(f"{FORGE_AUTO} --split-sessions", ("AN", "BS", "CS"), False, id="forge-auto-after-CS"),
    pytest.param("forge-quick cognee --split-sessions", ("QS",), False, id="forge-quick-after-QS"),
])
def test_a_parked_chain_whose_pipeline_ran_again_stays_on_offer_only_before_its_skill_has_a_name(
        chain, invocation, before, stays):
    """The same invocation runs again to its end, with the test record a real TS leaves: that test takes the parked
    chain off offer once its journal names the skill, and cannot before, so the guide says how that one goes."""
    _start_split(chain, invocation)
    chain.ran(before[0])
    for code in before[1:]:
        _reopen(chain)
        chain.ran(code)
    parked = chain.journal
    chain.clock.tick(3600)
    _start_split(chain, invocation)
    _, result = _run_headless(chain, chain.ran(before[0])["handoff"]["prompt"])
    assert (result["status"], chain.journal == parked) == ("success", False)
    out = chain.resume()
    assert (out["status"], out.get("why"), Path(out["journal"])) == (*(("offer", None) if stays else
                                                                       ("none", "tested-after")), parked)
    assert ("A chain that parked before a step named its skill (after AN or BS in forge-auto) stays on offer even when "
            "you run the same pipeline again from the start: tell Ferris to drop it.") in _resume_bullet()
    chain.cli("discard", "--journal", parked)
    assert chain.resume()["why"] == "no-journal"


def test_two_parked_journals_that_hold_a_halted_step_are_still_listed(chain):
    """Only a hand edit leaves one: both tests of a parked chain read its status, so the list has its example."""
    runs = [_parked(chain, skill) for skill in ("alpha", "beta")]
    for parked in runs:
        data = json.loads(_read(parked["journal"]))
        data["steps"][1].update(status="halted", reason="boom")
        parked["journal"].write_text(json.dumps(data), encoding="utf-8")
    out = chain.resume()
    assert (out["status"], out["message"]) == ("choose", "2 parked chains wait to be resumed.")
    assert [c["kind"] for c in out["chains"]] == ["error", "error"]
    assert f"as in `/skf-forger resume {runs[1]['run_id']}`" in out["user_action"]


def test_a_listed_chain_holds_its_last_write_alone(chain):
    """The contracts: only an offer prints `started_at`."""
    _parked(chain, "alpha")
    _parked(chain, "beta")
    listed = chain.resume()["chains"]
    chain.clock.tick(3600)
    chain.start("forge-quick gamma")
    _run_headless(chain, listed[0]["prompt"])
    offer = chain.resume()
    assert {"started_at", "updated_at"} <= set(offer)
    for entry in (*listed, *offer["parked"]):
        assert entry["updated_at"] and "started_at" not in entry
    assert "an entry of `chains` or `parked` has its `updated_at` only" in _section(_read(CONTRACTS),
                                                                                    "## Resume and Repair")


def test_a_chain_that_never_parked_is_superseded_by_any_later_result(chain):
    """Only a chain a session boundary parked is judged by its last write, as a result of the same second shows."""
    chain.start("forge-quick alpha")
    older = chain.journal
    chain.ran("QS", "--set", "skill_name=alpha")
    chain.clock.tick(3600)
    _succeed_forge_quick(chain)
    chain.finish()
    chain.clock.tick(3600)
    chain.journal = older
    chain.halt("TS", "FAIL")  # its last write is after the other chain's result
    assert chain.resume()["why"] == "later-pipeline"


def test_a_result_of_the_second_a_chain_was_reopened_in_does_not_supersede_it(chain):
    """Recorded after its last write, the texts say: one of the same second is not."""
    a, b = _parked(chain, "alpha"), _parked(chain, "beta")
    _run_to_the_end(chain, _pick(chain, b["prompt"]))
    chain.cli("reopen", "--journal", a["journal"], "--sessions", "single")
    assert json.loads(_read(a["journal"]))["updated_at"] == _latest(chain)["timestamp"]
    assert chain.resume()["run_id"] == a["run_id"]


def test_with_no_chain_on_offer_the_newest_says_why(chain):
    """The reason is the newest chain's, and only a parked chain is said to resume by its prompt."""
    _parked(chain, "alpha")
    chain.clock.tick(3600)
    chain.start("forge-quick beta")
    chain.ran("QS", "--set", "skill_name=beta")
    chain.halt("TS", "FAIL")
    newest = chain.journal
    for skill in ("alpha", "beta"):
        _test_record(chain.forge, skill, "1.0.0", runId="20261002T000000Z-0000cafe")
    out = chain.resume()
    assert (out["status"], out["why"], Path(out["journal"])) == ("none", "tested-after", newest)
    assert out["message"] == "beta was tested after the journal's last write."


def test_the_texts_spell_the_prompt_the_script_prints():
    """The prompt a parked chain ends on, wherever a text quotes it, for both ways of parking."""
    def prompt(run_id: str, sessions: str) -> str:
        return mod.resume_prompt({"run_id": run_id, "sessions": sessions})

    guide, auto = _read(REPO / "docs" / "workflows.md"), _read(REPO / "docs" / "forge-auto.md")
    assert f"whose `prompt`, `{prompt('<run-id>', 'split')}`, resumes that chain" in guide
    assert (f"gives you the line to paste into a new session, `{prompt('<run-id>', 'offer')}` "
            "(`@Ferris resume <run-id>` works too)") in guide
    assert f"names the prompt for the next one, `{prompt('<run-id>', 'split')}`" in auto
    assert f"(`{prompt('<run_id>', 'offer')}`; `@Ferris resume <run_id>` works too)" in _read(PIPELINE_MODE)
    [line] = re.findall(rf"^{mod.HANDOFF_PREFIX}: (.+)$", _read(CONTRACTS), re.M)
    line = json.loads(line)
    assert line["prompt"] == prompt(line["run_id"], "split")
    assert f'for example `claude -p "{line["prompt"]}"' in _read(CONTRACTS)


def test_the_guides_say_what_happens_with_several_chains_parked():
    """docs/workflows.md, docs/agents.md and the contracts: listed and asked, the one that started last when headless,
    and one copy of the documented script at a time, since every chain writes the same latest result."""
    for token in ("With two or more parked, Ferris lists the chains on offer and asks which one",
                  "A headless `resume` with no run id asks nothing: it takes one by the same rule and goes on, the others "
                  "stay parked for the next `resume`, and one entry in the pipeline result's `warnings` names the chain "
                  "it took and the prompt that resumes each chain parked at that time."):
        assert token in _resume_bullet(), token
    assert ("When several chains wait parked between sessions, he lists them and asks which one to resume, and a "
            "headless `resume` takes the one that started last; `@Ferris resume <run-id>` names one."
            ) in _read(REPO / "docs" / "agents.md")
    contracts = _section(_read(CONTRACTS), "## Resume and Repair")
    for token in ("When two or more parked chains stand, `resume` offers none: its `status` is `choose`, `chains` lists "
                  "each chain with its run id and its `kind`, newest first",
                  "A headless `resume` with no run id asks nothing: it takes the newest and goes on"):
        assert token in contracts, token
    assert ("Run one copy of this script at a time in a project, though: every chain writes its result to the same "
            "`pipeline-result-latest.json`") in _read(REPO / "docs" / "workflows.md")


def test_the_docs_name_the_keys_a_script_can_rely_on(chain):
    """L501: the workflows guide promises the line's prefix and its `prompt`, all the documented loop reads, and says
    the other keys are for a person to read; between them they are every key of the line."""
    text = _read(REPO / "docs" / "workflows.md")
    m = re.search(r"A script can rely on two things in that line: the prefix `(\w+): `, .+? and that object's `(\w+)`.+?"
                  r"The other keys \(([^)]+)\) are there for a person", text)
    assert m and m.group(1) == mod.HANDOFF_PREFIX
    line = _handoff_line({"line": chain.cli("step", "--journal", _start_split(chain, "forge-quick cognee")["journal"],
                                            "--code", "QS", "--status", "completed", "--set",
                                            "skill_name=cognee")["handoff"]["line"]})
    assert {m.group(2), *re.findall(r"`(\w+)`", m.group(3))} == set(line)
    assert re.findall(r"jq -r '\.(\w+) // empty'", _documented_loop()) == [m.group(2)]


def test_the_contracts_say_the_history_holds_a_session_boundary_too(chain):
    """L415: a resume from a session boundary adds an entry with no reason and no repair, and the Pipeline State table
    says so; a chain cut off mid-step adds none."""
    _parked(chain, "cognee")
    _reopen(chain)
    assert [{key: entry[key] for key in ("code", "reason", "repair")} for entry in chain.data()["history"]] == [
        {"code": "TS", "reason": None, "repair": None}]
    _reopen(chain)  # cut off in TS
    assert len(chain.data()["history"]) == 1
    [row] = [row for row in _table(_section(_read(CONTRACTS), "## Pipeline State")) if row[0] == "`history`"]
    for token in ("but a chain cut off mid-step", "a session boundary with the code of the step the chain parked at",
                  "a null reason and repair"):
        assert token in row[1], token


def test_the_preference_names_the_flags_that_skip_the_question():
    """L497c: the template's comment on `offer_fresh_session`."""
    text = _read(SRC / "bmod-skf" / "scripts" / "forger" / "preferences.yaml")
    comment = text.split("# Fresh-session question in a chain", 1)[1].split("\noffer_fresh_session:", 1)[0]
    assert "a chain started with --one-session or --split-sessions skips both" in comment.replace("\n# ", " ")
