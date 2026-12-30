# /// script
# requires-python = ">=3.10"
# dependencies = ["pytest", "pyyaml"]
# ///
"""Test Skill starts its inventory reader at the end of init.md and runs the external validators before the coverage
check, so the reader works while those stages run. Each rule below is a function over the step texts that returns
what is wrong with them: the shipped texts give nothing, and each mutant, one sentence changed or dropped, gives a
finding. So the suite shows that a rule is there and that losing it fails.

  - one dispatch: the floor, the lock renewal, then one prompt that names the contract, the package and the run
    folder, all in init.md, and no other step writes the floor or words a prompt of its own;
  - the reader's rules moved to the contract word for word;
  - the waiting point: the work that reads no inventory, then the wait, then §1a;
  - a HALT while the reader works stops it, or waits for it, before the release and the envelope line, and never past
    an hour from its launch, so the HALT raised because the reader never finished ends too;
  - the order of the stages, with Tessl Review off and on, and from each place a run may have stopped, each stage
    recording its gaps once.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

SKILL = Path(__file__).resolve().parents[1] / "skills" / "skf-test-skill"
REFS = SKILL / "references"

STAGES = ("init", "detect-mode", "external-validators", "coverage-check", "coherence-check", "step-hard-gate")
RECORDING = ("coverage-check", "coherence-check", "external-validators")

PROMPT = ("Read {skill-root}/references/inventory-contract.md and follow it. Skill package: "
          "{resolved_skill_package}. Run folder: {run_dir}. Skill root: {skill-root}. Read each file whole, with the "
          "file-reading tool or, without one, from the shell in parts. Write {run_dir}/inventory-response.txt, then "
          "return that path.")
FLOOR = ('uv run {coverageInputsScript} floor --skill-dir "{resolved_skill_package}" '
         '--output "{run_dir}/inventory-floor.json"')
RENEW_180 = ("uv run {runLockHelper} acquire --lock \"{forge_version}/.test-skill.lock\" --owner '{run_owner}' "
             '--stale-after 180')
# The reader's paragraph as coverage-check.md §1 held it when it dispatched the reader itself.
READER_RULES = (
    "reads SKILL.md, and every `references/*.md` file too when SKILL.md's `## Full` headings are absent or stubs. It "
    "is given `{run_dir}/inventory-floor.json` too, and lists each name there with an origin in a file it reads, "
    "choosing its kind from the name's `kindLabel`, the skill's own label, when it has one. An origin's `signature` is "
    "that place's entry, at that place, its non-blank fields kept as given; a blank one is the reader's. For each "
    "export two or more of the files it reads document, it compares the SKILL.md body with each reference file, and "
    "two reference files with each other only when the body does not settle them (it does not document the export, or "
    "agrees with both), by the rules of `{signatureRulesFile}`, whose absolute path (under `{skill-root}`) it is "
    "given: parameters, the return type, and descriptions that contradict (brief against detailed is fine). That file "
    "alone says what a form may leave out. It writes only this JSON, with no prose and no commentary, to "
    "`{run_dir}/inventory-response.txt` with the Write tool, never a shell, and returns that path, or returns the "
    "JSON itself when it cannot write files.")
STOP_FIRST = "Before anything below, it stops an inventory reader still at work (SKILL.md Workflow Rules)."
RELEASE_FIRST = "It releases the run lock first, whatever the release prints"
HALT_RULE = ("From that dispatch until the reader's completion result or notification, every HALT, headless or not, "
             "first stops the reader if the host can, and sees that it stopped, else waits for its completion, at most "
             "until an hour after its launch: a reader silent by then has failed and is waited for no longer. Only then "
             "does it release the run lock and print its envelope, so the envelope stays the run's last line unless a "
             "reader that was silent for the whole hour still answers.")
# What bounds the wait of a HALT, in the rule and in the contract that repeats it.
LIMIT = "at most until an hour after its launch"
DEFERS = ("When `{preferencesFile}` gives `tessl_review_workspace` a value (not `~`, `false` or an empty one) and "
          "`stepsCompleted` lacks `'coherence-check'`, leave this step here: append nothing to `stepsCompleted`, and "
          "load and execute {nextStepFile}")
# What follows DEFERS: the stage it goes to instead once the run holds that token.
DEFERS_TO = re.compile(re.escape(DEFERS) + r"(?:, or `references/([\w-]+)\.md` when `stepsCompleted` holds `'([\w-]+)'`)?\.")


def _texts() -> dict[str, str]:
    texts = {path.stem: path.read_bytes().decode("utf-8").replace("\r\n", "\n") for path in REFS.glob("*.md")}
    texts["SKILL"] = (SKILL / "SKILL.md").read_bytes().decode("utf-8").replace("\r\n", "\n")
    return texts


def _flow(text: str) -> str:
    return " ".join(text.split())


def _between(text: str, start: str, end: str) -> str:
    """The text from `start` up to `end`, empty when either is not there."""
    _, found, rest = text.partition(start)
    body, closed, _ = rest.partition(end)
    return body if found and closed else ""


# ─── The rules ────────────────────────────────────────────────────────────


def dispatch_findings(t: dict[str, str]) -> list[str]:
    start = _between(t["init"], "### 7. Start the Inventory Reader\n", "\n### 8. ")
    found = []
    places = [start.find(part) for part in (FLOOR + " &&\n", RENEW_180, "Then start the reader with one Agent call",
                                           "```\n" + PROMPT + "\n```", "go on at the launch acknowledgement")]
    if -1 in places or places != sorted(places):
        found.append("init.md §7 does not give the floor, the renewal, the call, its prompt and the next stage in order")
    if 'HALT with it (`halt_reason: "helper-failed"`, phase `init:inventory`)' not in start:
        found.append("a failed floor has no HALT")
    if ("A completion that arrives in an earlier stage counts: when it returned the JSON in place of the path, save it "
            "then, as it came back, to `{run_dir}/inventory-response.txt` with the Write tool.") not in start:
        found.append("a completion that arrives before the waiting point is lost")
    if "Without subagents, start nothing" not in start:
        found.append("a host without subagents is told to start a reader")
    if "HALT" in t["init"].partition("### 8. ")[2]:
        found.append("init.md halts after the dispatch, where its Halt envelope names no reader")
    for name, text in t.items():
        floors = text.count("uv run {coverageInputsScript} floor")
        if floors != (name == "init"):
            found.append(f"{name}: {floors} floor commands")
    return found


def contract_findings(t: dict[str, str]) -> list[str]:
    found = []
    opening = _flow(t["inventory-contract"].partition("```json")[0])
    if READER_RULES not in opening:
        found.append("the contract does not hold the reader's rules word for word")
    for bound in ("the run folder `{run_dir}`", "the skill root `{skill-root}`",
                  "`{signatureRulesFile}` is `{skill-root}/references/signature-comparison-rules.md`"):
        if bound not in opening:
            found.append(f"the contract does not say what the prompt's values are: {bound}")
    if READER_RULES[:60] in t["coverage-check"]:
        found.append("the rules stand in two places")
    return found


def waiting_findings(t: dict[str, str]) -> list[str]:
    section = _flow(_between(t["coverage-check"], "### 1. Extract Documented Exports", "#### 1a."))
    found = []
    order = ("Before you wait for the reader, whether or not it has finished, do what needs no inventory",
             "§2's surface, up to `{run_dir}/surface.json`",
             "The **Fallback Per-File Scan** reads the inventory, so it stays for §2.",
             "For State 2's `--keep`, search SKILL.md for the variant.",
             "§2b's `metadata` call, then §4b's count check and §4c's line check.",
             "After each of them come back here, whatever its section says to do next.",
             "their sections run them no second time. A docs-only run has none of them.",
             "Then wait for the reader's completion result or notification (one that came in an earlier stage counts), "
             "at most an hour from its launch.",
             "When that hour was over before this wait began, look for the completion once, the way the host gives it "
             "(where it comes only in a later turn, end the turn once; never under `claude -p` or the SDK). With none, "
             "HALT",
             "A launch acknowledgement is no response and is never saved. Nor is a file that is there a completion",
             "save its response, as it came back, to `{run_dir}/inventory-response.txt`",
             "Without subagents, the parent loads `{inventoryContractFile}` and builds the same JSON")
    places = [section.find(part) for part in order]
    found += [f"§1 does not say: {part}" for part, place in zip(order, places) if place == -1]
    if not found and places != sorted(places):
        found.append("§1 does not work, wait and save in that order")
    if "before it does the work above" not in section:
        found.append("without subagents the source is read before the skill")
    # A run that holds no completion and can get none starts a reader, once, by the one section that does.
    for run, (started, closed, finished, seen), expected in READERS:
        if reader_at_the_wait(section, started=started, closed=closed, finished=finished, seen=seen) != expected:
            found.append(f"{run}: not {expected}")
    return found


# Where a run stands when it reaches §1: whether it started a reader, whether that session was closed since, whether
# the reader finished, and whether the session it started in saw the completion. Then what §1 has it do.
READERS = (
    ("begun by an older Skill Forge, with no reader", (False, True, False, False), "start one"),
    ("the session was closed, and its reader had not finished", (True, True, False, False), "start one"),
    ("the reader finished as its session was closed, with no completion seen", (True, True, True, False), "start one"),
    ("the closed session saw the completion, and a new one takes the run up", (True, True, True, True), "start one"),
    ("the same session saw the completion", (True, False, True, True), "go on"),
    ("the same session, and the reader never finished", (True, False, False, False), "halt"),
)


def reader_at_the_wait(section: str, *, started: bool, closed: bool, finished: bool, seen: bool) -> str:
    """What §1's sentence has a run do about its reader. Only a completion this session holds lets it go on."""
    clause = _between(section, "A run that started none (", " follows init.md §7 now, once.")
    none = "an older Skill Forge began it, so `{run_dir}/inventory-floor.json` is missing)" in clause
    lost = "or lost it (its session was closed before its completion arrived, so this session has none)" in clause
    elsewhere = "or whose completion only a closed session saw," in clause
    if (none and not started) or (closed and started and ((lost and not seen) or (elsewhere and seen))):
        return "start one"
    return "go on" if started and not closed and finished and seen else "halt"


def halt_findings(t: dict[str, str]) -> list[str]:
    rules = _between(t["SKILL"], "## Workflow Rules\n", "\n## Stages")
    found = []
    if f"- {HALT_RULE}\n" not in rules:
        found.append("SKILL.md lacks the HALT rule")
    for rule in ("is the one Agent call the run does not wait for at once: after its launch acknowledgement go on to the "
                 "next stage, and wait for it in coverage-check.md §1, which looks for its completion once even when the hour is "
                 "over.",
                 "Where the call returns only when the reader is done, go on from there.",
                 "While the reader runs, every lock renewal passes `--stale-after 180`.",
                 "- Read a step file with the file-reading tool, never a shell command, since a shell cuts a long file; a "
                 "host with no such tool reads it from the shell in parts."):
        if rule not in rules:
            found.append(f"SKILL.md does not say: {rule}")
    # The stages that run while the reader may be at work: from its dispatch to the waiting point.
    for name in STAGES[1:STAGES.index("coverage-check") + 1]:
        head = t[name].partition("\n### ")[0]
        stop, release = head.find(STOP_FIRST), head.find(RELEASE_FIRST)
        line = head.find("Display the line it prints, as the run's last line, then stop.")
        if not -1 < stop < release < line:
            found.append(f"{name}: a HALT does not stop the reader, release the lock and print the line in that order")
    return found


def halt_wait(rule: str, *, raised: int, can_stop: bool) -> int | None:
    """The minutes a HALT, raised `raised` minutes after the launch of a reader that never finishes, waits for it by
    this text; None when the wait has no end."""
    if can_stop:
        return 0
    return max(0, 60 - raised) if LIMIT in rule else None


def silent_reader_findings(t: dict[str, str]) -> list[str]:
    """The one HALT raised because the reader never finished: coverage-check.md §1 raises it an hour after the launch,
    so there is nothing left to wait for, and the lock is released and the line printed on every host. A HALT an
    earlier stage raises ends within that same hour."""
    section = _flow(_between(t["coverage-check"], "### 1. Extract Documented Exports", "#### 1a."))
    found = []
    if "at most an hour from its launch" not in section or "the inventory subagent did not finish" not in section:
        found.append("§1 does not halt an hour after the launch")
    rules = {"SKILL.md": _between(t["SKILL"], "- From that dispatch until the reader's completion", "\n"),
             "invocation-contract.md": _between(t["invocation-contract"], "While the inventory reader works (", "\n")}
    for name, rule in rules.items():
        for can_stop in (True, False):
            for raised, ends in ((5, 60), (60, 60)):
                wait = halt_wait(rule, raised=raised, can_stop=can_stop)
                if wait is None or raised + wait > ends:
                    found.append(f"{name}: a HALT {raised} minutes in never ends on a host that cannot stop the reader")
    return found


def _tail(text: str) -> str:
    """A stage's last non-blank line, which says what it loads next."""
    return [line for line in text.splitlines() if line.strip()][-1]


def _next_step(text: str) -> str:
    return Path(yaml.safe_load(text.split("\n---\n", 1)[0].removeprefix("---\n"))["nextStepFile"]).stem


def _loads(text: str, completed: list[str]) -> str:
    """The stage `text` loads next once it appended its token, by its last line and its `nextStepFile`."""
    default, tail = _next_step(text), _tail(text)
    target = r"(\{nextStepFile\}|`references/[\w-]+\.md`)"

    def stage(name: str) -> str:
        return default if name == "{nextStepFile}" else Path(name.strip("`")).stem

    first = re.search(r"load and execute the first stage it lacks: (.+), else " + target + r"\.$", tail)
    if first:
        for name, token in re.findall(target + r" when it lacks `'([\w-]+)'`", first.group(1)):
            if token not in completed:
                return stage(name)
        return stage(first.group(2))
    lacks = re.search(r"When it lacks `'([\w-]+)'`(?: \([^)]*\))?, load and execute " + target
                      + r"; otherwise load and execute \{nextStepFile\}\.$", tail)
    return stage(lacks.group(2)) if lacks and lacks.group(1) not in completed else default


def deferral(t: dict[str, str], completed: list[str]) -> str | None:
    """The stage the validators step leaves for while Tessl Review waits, by the sentence itself; None when no such
    sentence stands ahead of the command that submits a review."""
    text = _flow(t["external-validators"])
    leaves = DEFERS_TO.search(text)
    if not leaves or leaves.start() > text.find("uv run {tesslReviewHelper} submit"):
        return None
    return leaves.group(1) if leaves.group(2) in completed else _next_step(t["external-validators"])


def walk(t: dict[str, str], *, tessl: bool, completed: list[str], at: str) -> list[str]:
    """The stages a run visits from `at` until the hard gate, by the step texts alone. A deferred visit is `name*`."""
    completed, visits = list(completed), []
    while at != "step-hard-gate" and len(visits) < 12:
        if at == "external-validators" and tessl and "coherence-check" not in completed and deferral(t, completed):
            visits.append(at + "*")
            at = deferral(t, completed)
            continue
        visits.append(at)
        if at not in completed:
            completed.append(at)
        at = _loads(t[at], completed)
    return visits


DETECT, VALIDATORS, COVERAGE, COHERENCE = STAGES[1:5]
# What a run visits up to the hard gate: a fresh one, then one an older Skill Forge stopped after a stage, resumed at
# the stage its step files named next. Its order was coverage, coherence, validators.
WALKS = {
    "fresh": ([], "init", ["init", DETECT, VALIDATORS, COVERAGE, COHERENCE],
              ["init", DETECT, VALIDATORS + "*", COVERAGE, COHERENCE, VALIDATORS]),
    "14.1.5, after init": (["init"], DETECT, [DETECT, VALIDATORS, COVERAGE, COHERENCE],
                           [DETECT, VALIDATORS + "*", COVERAGE, COHERENCE, VALIDATORS]),
    "14.1.5, after detect-mode": (["init", DETECT], COVERAGE, [COVERAGE, COHERENCE, VALIDATORS],
                                  [COVERAGE, COHERENCE, VALIDATORS]),
    "14.1.5, after coverage-check": (["init", DETECT, COVERAGE], COHERENCE, [COHERENCE, VALIDATORS],
                                     [COHERENCE, VALIDATORS]),
    "14.1.5, after coverage-check, at the first stage the table shows as missing": (
        ["init", DETECT, COVERAGE], VALIDATORS, [VALIDATORS, COHERENCE], [VALIDATORS + "*", COHERENCE, VALIDATORS]),
    "14.1.5, after coherence-check": (["init", DETECT, COVERAGE, COHERENCE], VALIDATORS, [VALIDATORS], [VALIDATORS]),
}


# Every list of completed stages a run can have stopped with: the old order, the new one, and the new one with Tessl
# Review on, where the validators' token comes last.
STOPS = {tuple(order[:n]) for order in (["init", DETECT, COVERAGE, COHERENCE, VALIDATORS],
                                        ["init", DETECT, VALIDATORS, COVERAGE, COHERENCE]) for n in range(1, 6)}


def order_findings(t: dict[str, str]) -> list[str]:
    found = []
    # No step text says how to resume, so both ways are walked: after the last completed stage, and at the first one
    # the stage table shows as missing.
    for stop in sorted(STOPS):
        missing = next((stage for stage in STAGES if stage not in stop), STAGES[-1])
        for at in (_loads(t[stop[-1]], list(stop)), missing):
            for tessl in (False, True):
                done = [v for v in (*stop, *walk(t, tessl=tessl, completed=list(stop), at=at)) if v in RECORDING]
                if sorted(done) != sorted(RECORDING):
                    found.append(f"stopped with {stop}, resumed at {at}, Tessl Review {tessl}: records {done}")
    if not deferral(t, []):
        found.append("the validators step submits a review before it can leave")
    for name, (completed, at, off, on) in WALKS.items():
        for tessl, expected in ((False, off), (True, on)):
            visits = walk(t, tessl=tessl, completed=completed, at=at)
            if visits != expected:
                found.append(f"{name}, Tessl Review {'on' if tessl else 'off'}: {visits}")
            # Each stage the hard gate requires records once, so no gap of it is missing and none is read twice.
            done = [stage for stage in completed if stage in RECORDING] + [v for v in visits if v in RECORDING]
            if sorted(done) != sorted(RECORDING):
                found.append(f"{name}, Tessl Review {'on' if tessl else 'off'}: records {done}")
    table = re.findall(r"^\| \w+ \|[^|\n]+\| references/([\w-]+)\.md \|", t["SKILL"], re.M)
    if tuple(table[:len(STAGES)]) != STAGES:
        found.append(f"the stage table's order: {table}")
    second = _flow(_between(t["external-validators"], "### 2. Run SKF Skill Check\n", "\nRun SKF Skill Check fresh"))
    if "When the coherence check brought the run back here for §3, this section is done: go to §3." not in second:
        found.append("a run that comes back for Tessl Review runs SKF Skill Check twice")
    return found


RULES = (dispatch_findings, contract_findings, waiting_findings, halt_findings, silent_reader_findings, order_findings)


# ─── The shipped texts ────────────────────────────────────────────────────


@pytest.mark.parametrize("rule", RULES, ids=lambda rule: rule.__name__)
def test_the_step_texts_hold_the_rule(rule):
    assert rule(_texts()) == []


def test_the_validators_read_nothing_the_coverage_check_writes():
    """They ran after it, and now run before it: no file of `{run_dir}` the coverage check writes, nor the reader's,
    is named in their step, so their score and gaps are what they were."""
    texts = _texts()
    written = {"inventory-floor.json", "inventory-response.txt"}
    for name in ("coverage-check", "coverage-check-branches", "coverage-check-tiers"):
        written |= set(re.findall(r'(?:--(?:gaps-)?output|-o|>) "?\{run_dir\}/([\w.<>-]+)', texts[name]))
    assert {"surface.json", "inventory.json", "coverage.json", "signatures.json", "metadata-coherence.json"} <= written
    named = set(re.findall(r"\{run_dir\}/([\w.<>-]+)", texts["external-validators"]))
    assert "skill-check.json" in named and not named & written, named & written
    assert "{ledgerFile}" in texts["external-validators"], "its gaps still reach the ledger the gate reads"


def test_the_work_before_the_wait_reads_no_inventory():
    """The commands §1 names for the time the reader works take neither the inventory nor what is built from it."""
    texts = _texts()
    coverage, branches = texts["coverage-check"], texts["coverage-check-branches"]
    commands = [line.strip() for line in coverage.splitlines()
                if re.match(r"uv run \{(?:extractPublicApiHelper|coverageInputsScript)\} ", line.strip())]
    commands += [line.strip() for line in branches.splitlines()
                 if re.match(r"uv run \{(?:coverageInputsScript|coherenceScript)\} ", line.strip())]
    commands.append(_flow(_between(coverage, "uv run {verifyProvenanceCompletenessHelper} verify", "```")))
    assert any(" surface --extraction " in c for c in commands) and any(" metadata --metadata " in c for c in commands)
    assert any("{coherenceScript}" in c for c in commands) and "provenance-verify.json" in commands[-1]
    for command in commands:
        for late in ("inventory", "signature", "coverage.json", "numerator"):
            assert late not in command, command
    scan = texts["coverage-check-tiers"].partition("## Fallback Per-File Scan")[2]
    assert "{run_dir}/inventory.json" in scan, "the one part of §2's surface that waits for the reader"


def test_the_first_halt_phase_of_the_reader_is_documented():
    contract = _texts()["invocation-contract"]
    row = next(line for line in contract.splitlines() if line.startswith("| `helper-failed` |"))
    assert "init.md §2, §4, §5, §6b and §7" in row
    assert ("While the inventory reader works (from init.md §7 to its completion, which coverage-check.md §1 waits for), "
            "a HALT first stops it, or waits for it where the host cannot stop it, at most until an hour after its "
            "launch, so the line stays the run's last unless a reader that was silent for the whole hour still answers."
            ) in contract


# ─── Mutants ──────────────────────────────────────────────────────────────

# (rule, file, the text to change, what it becomes)
MUTANTS = {
    "a failed floor is hidden by the renewal": (dispatch_findings, "init", "floor.json\" &&\n", "floor.json\"\n"),
    "the dispatch is not covered for 180 minutes": (
        dispatch_findings, "init", "'{run_owner}' --stale-after 180\n", "'{run_owner}'\n"),
    "the prompt names no run folder": (dispatch_findings, "init", "Run folder: {run_dir}. ", ""),
    "the prompt names no contract": (
        dispatch_findings, "init", "Read {skill-root}/references/inventory-contract.md and follow it. ", ""),
    "init waits for the reader": (dispatch_findings, "init", "go on at the launch acknowledgement", "wait for it"),
    "a host with no subagents starts one": (
        dispatch_findings, "init", "Without subagents, start nothing: ", "Without subagents, "),
    "the coverage check writes the floor again": (
        dispatch_findings, "coverage-check", "Before you wait for the reader,",
        FLOOR + "\n\nBefore you wait for the reader,"),
    "a completion that comes early is lost": (
        dispatch_findings, "init", "A completion that arrives in an earlier stage counts: when", "When"),
    "the prompt does not say how to read a long file": (
        dispatch_findings, "init",
        "Read each file whole, with the file-reading tool or, without one, from the shell in parts. ", ""),
    "a reader's rule reworded": (contract_findings, "inventory-contract", "a blank one is the reader's. For each",
                                 "a blank one is left out. For each"),
    "a reader's rule dropped": (
        contract_findings, "inventory-contract", " That file alone says what a form may leave out.", ""),
    "the rules file has no path": (
        contract_findings, "inventory-contract",
        "`{signatureRulesFile}` is `{skill-root}/references/signature-comparison-rules.md`. ", ""),
    "the fallback scan runs before the wait": (
        waiting_findings, "coverage-check",
        " The **Fallback Per-File Scan** reads the inventory, so it stays for §2.", ""),
    "a file that is there ends the wait": (
        waiting_findings, "coverage-check",
        " Nor is a file that is there a completion: the reader may still be writing it.", ""),
    "the wait has no launch to count from": (
        waiting_findings, "coverage-check", "at most an hour from its launch", "at most an hour"),
    "a reader that finished while the run worked is taken for lost": (
        waiting_findings, "coverage-check",
        "When that hour was over before this wait began, look for the completion once, the way the host gives it (where "
        "it comes only in a later turn, end the turn once; never under `claude -p` or the SDK). ", ""),
    "a `claude -p` run ends its turn to look": (
        waiting_findings, "coverage-check", "; never under `claude -p` or the SDK)", ")"),
    "a run whose reader finished in a closed session halts": (
        waiting_findings, "coverage-check",
        "(its session was closed before its completion arrived, so this session has none), or whose completion only a "
        "closed session saw,", "(its session was closed and resumed before the reader finished)"),
    "a run whose completion a closed session saw halts": (
        waiting_findings, "coverage-check", ", or whose completion only a closed session saw,", ""),
    "a finished reader skips the work": (
        waiting_findings, "coverage-check", "Before you wait for the reader, whether or not it has finished, do",
        "While the reader works, do"),
    "a section run early leads past the wait": (
        waiting_findings, "coverage-check", "After each of them come back here, whatever its section says to do next. ", ""),
    "the main thread reads the source first": (
        waiting_findings, "coverage-check", ", before it does the work above, so nothing it sees of the source shapes a "
        "reading", ""),
    "an older run never starts a reader": (
        waiting_findings, "coverage-check", "follows init.md §7 now, once.", "goes on."),
    "the work is done twice": (
        waiting_findings, "coverage-check", "They are then done: their sections run them no second time. ", ""),
    "no HALT rule": (halt_findings, "SKILL", f"- {HALT_RULE}\n", ""),
    "the HALT rule releases before it stops": (
        halt_findings, "SKILL", "Only then does it release the run lock and print its envelope",
        "Then it prints its envelope"),
    "a renewal shortens the window": (
        halt_findings, "SKILL", " While the reader runs, every lock renewal passes `--stale-after 180`.", ""),
    "a HALT for a silent reader waits for it without end": (
        silent_reader_findings, "SKILL",
        ", at most until an hour after its launch: a reader silent by then has failed and is waited for no longer", ""),
    "the contract lets a HALT wait without end": (
        silent_reader_findings, "invocation-contract", ", at most until an hour after its launch", ""),
    "§1 never gives the reader up": (
        silent_reader_findings, "coverage-check", ", at most an hour from its launch", ""),
    "a host with no file-reading tool has no way to read a step": (
        halt_findings, "SKILL", "; a host with no such tool reads it from the shell in parts", ""),
    "detect-mode halts with the reader at work": (halt_findings, "detect-mode", STOP_FIRST + " ", ""),
    "the validators halt with the reader at work": (halt_findings, "external-validators", STOP_FIRST + " ", ""),
    "the coverage check halts with the reader at work": (halt_findings, "coverage-check", STOP_FIRST + " ", ""),
    "the stop comes after the release": (
        halt_findings, "coverage-check", STOP_FIRST + " " + RELEASE_FIRST, RELEASE_FIRST + " " + STOP_FIRST),
    "detect-mode goes to the coverage check": (
        order_findings, "detect-mode", "nextStepFile: 'external-validators.md'", "nextStepFile: 'coverage-check.md'"),
    "the validators go to the hard gate": (
        order_findings, "external-validators", "nextStepFile: 'coverage-check.md'",
        "nextStepFile: 'step-hard-gate.md'"),
    "an older run repeats the coverage check": (
        order_findings, "external-validators",
        "`references/coherence-check.md` when it lacks `'coherence-check'`, else `references/step-hard-gate.md`.",
        "else {nextStepFile}."),
    "a run resumed at the validators repeats the coverage check": (
        order_findings, "external-validators", "{nextStepFile} when it lacks `'coverage-check'`, `references",
        "{nextStepFile} when it lacks `'coherence-check'`, `references"),
    "a run that waits for Tessl Review repeats the coverage check": (
        order_findings, "external-validators",
        ", or `references/coherence-check.md` when `stepsCompleted` holds `'coverage-check'`", ""),
    "the coherence check skips the validators": (
        order_findings, "coherence-check",
        "When it lacks `'external-validators'` (Tessl Review waited for this step, or an older Skill Forge began the "
        "run), load and execute `references/external-validators.md`; otherwise load and execute {nextStepFile}.",
        "Load and execute {nextStepFile}."),
    "a halted run spends credits": (
        order_findings, "external-validators", "and `stepsCompleted` lacks `'coherence-check'`, leave", ", leave"),
    "SKF Skill Check runs twice": (
        order_findings, "external-validators",
        "When the coherence check brought the run back here for §3, this section is done: go to §3.", ""),
    "the stage table keeps the old order": (
        order_findings, "SKILL", "| 2b | External Validators | references/external-validators.md | Yes |\n", ""),
}


def test_a_review_submitted_before_the_run_can_leave_is_found():
    """The paragraph that leaves the step, moved to after the `submit` block, word for word."""
    texts = _texts()
    text = texts["external-validators"]
    [paragraph] = [p for p in text.split("\n\n") if p.startswith("**When the review is on, it waits")]
    submit = text[text.index("```bash\nuv run {tesslReviewHelper} submit"):].split("\n```\n", 1)[0] + "\n```\n"
    moved = text.replace(paragraph + "\n\n", "").replace(submit, submit + "\n" + paragraph + "\n")
    assert _flow(moved) != _flow(text) and sorted(moved.split()) == sorted(text.split())
    texts["external-validators"] = moved
    assert "the validators step submits a review before it can leave" in order_findings(texts)


@pytest.mark.parametrize("name", MUTANTS)
def test_each_mutant_is_found(name):
    rule, file, old, new = MUTANTS[name]
    texts = _texts()
    assert texts[file].count(old) == 1, (file, old)
    texts[file] = texts[file].replace(old, new)
    assert rule(texts), f"{rule.__name__} misses: {name}"
