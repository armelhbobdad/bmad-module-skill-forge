#!/usr/bin/env python3
"""Every gate of the 15 workflows names its headless default or a coded HALT (#594).

A headless run must never wait for a reply that cannot come, make up a
value or widen what it acts on. skills/bmod-skf/scripts/shared/references/headless-gate-convention.md
gives every gate a `**GATE [default: <option>]**` annotation, so this file
scans SKILL.md and the step files (references/, code blocks included, tables
left out):

- a gate is a section (a heading of level 1 to 3 and what follows it) that
  waits for the user, shows a menu ("Wait for the user's choice",
  "Select: [C] ...", "[Y/N]", "Choose [A/M/S]") or lists two or more
  options, one per line ("- **[S]kip**", "[P] Promote"); each one holds a
  GATE annotation, or the section after it does when that section handles
  the answer (its heading names a gate, a menu or the choice), or the
  section before it does when this one handles that section's answer,
  unless headless runs never reach it (INTERACTIVE_ONLY, each with the
  route that keeps them out, which this file checks);
- every annotation names a default, says what a headless run does, and,
  when the default is a HALT, gives that HALT its exit code and its
  `halt_reason` (update-skill: its status); a gate that decides for the
  user records the decision in the run sink, except the ones a pre-supplied
  argument answers, the ones NO_RECORD lists with the field or warning that
  carries the decision instead, and the workflows WORKFLOW_RECORDS lists
  with the place they keep their decisions (the convention's Binding Inputs
  at Activation names these exceptions);
- export-skill (the W5-export-inputs-leanness handoff): each gate the Gates
  row of references/invocation-contract.md lists states the headless
  default that row gives, at its site, and records it, so the contract and
  the step files cannot drift apart; and (#1166) its Run log rule records
  each warning a step displays under the code that step names, each code
  the Run Folder section of references/result-envelope.md lists is named
  at the site it gives, and the rule's command records a detail holding
  `$( )` and a backtick as it is.

skf-forger is the agent, not a workflow.

A headless run also must not end before its work does: under `claude -p`
the run stops when the agent's turn ends, so the 6.0.0 release-gate run of
Test Skill that left a subagent in the background and ended its turn
printed no result line. So:

- all sixteen SKILL.md files, Ferris's Critical Actions included, carry one
  identical rule: an Agent call passes `run_in_background: false` where the
  tool offers it (#1037); on any host, a subagent's output is read only
  after its completion result or notification, never at a launch
  acknowledgement (14.0: the 13.0.0 dogfood host's Agent tool had no such
  flag); a host that delivers that result only in a later turn (an
  interactive Claude Code session in fork mode) ends the turn for it and
  resumes the step without dispatching again, while under `claude -p` or
  the SDK no turn ends while a subagent or long-running command runs; a
  subagent silent an hour after launch failed, is stopped if the host can,
  and is waited for no more; no file under skills/ still asks for the flag
  on every Agent call;
- the steps that read what a subagent wrote repeat the rule where they
  dispatch it or wait for it: Test Skill's init.md §7 starts the inventory
  reader, and its coverage-check.md §1 (which waits for that reader) and §2
  (the signature judges) save a response only once it has finished and
  HALT `helper-failed` after an hour, Verify Stack's integrations.md
  merges the summaries only once every subagent of the batch has reported,
  and Stack Skill's compose-extract.md writes the bundle, and its
  parallel-extract.md stores or fails a library's extraction, only once
  the subagent has finished; tool-resolution.md names those sites; Test
  Skill renews its run lock when a subagent finishes, never when it
  launches;
- Create Skill's staged-file cleanup (fetch-docs.md §3 and §5c, extract.md
  §2a, compile.md §1a) runs `skf-clear-staged.py`, never an `rm` on a
  placeholder path, which an agent that binds the placeholder to a shell
  variable turns into an `rm` Claude Code refuses (13.0.0 dogfood F-7);
  each documented call, run against a project folder, removes only what it
  names;
- no .md, .py, .yaml, .toml, .json or .csv file under src/, read one
  paragraph at a time with its wrapped lines joined, holds
  `run_in_background: true`, a "background agent", "subagent" or
  "sub-agent", `nohup`, `disown`, "in the background", "background
  process", "job", "task", "run", "shell" or "command", or "backgrounded",
  and each `run_in_background` it names is directly followed by `: false`
  in a clause with no word that negates or drops it, so a rule that only
  says to leave the flag out ("never with `run_in_background`", "never
  with `run_in_background: false`") fails too;
- when a workflow Ferris dispatched fails in a run On Activation step 4
  resolved headless, his last line is that workflow's envelope line (or
  its halt reason), or a chain's pipeline summary, never the menu (#1171);
- each skill's headless contract (the sixteen places HEADLESS_CONTRACTS
  names) says a run that printed no envelope line has no result to read,
  whatever the process exit code;
- each `--batch` contract (the two skills BATCH_CONTRACTS names: the
  Headless row of the file HEADLESS_CONTRACTS names and the "Reading a batch" paragraph of
  references/batch-mode.md, and the user docs' "Reading the result lines"
  paragraph) says a batch's result is its `batch_summary` event and the
  file its `summary_path` names, a batch that printed no such event has no
  batch result, whatever the process exit code, and its `-latest` copy is
  never read in its place (#889). Quick Skill's batch-mode.md holds no
  "Reading a batch" paragraph (#1173): its callers read the Headless row
  and the user docs.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
SRC = REPO / "skills"
WORKFLOWS = sorted(d.name for d in SRC.iterdir()
                   if d.is_dir() and d.name.startswith("skf-") and d.name != "skf-forger")
CONVENTION = SRC / "bmod-skf" / "scripts" / "shared" / "references" / "headless-gate-convention.md"

WAIT_RE = re.compile(
    r"(?i)\bwait for (?:the )?(?:user|operator)|\bwait for (?:their|a reply|input)|\bhalt and wait\b"
    r"|\bstop and wait\b|\bwait for (?:an? )?(?:answer|reply|choice|selection|confirmation|response)"
)
MENU_RE = re.compile(
    r"\bSelect:?\**:?\s*\[|\bChoose \[[A-Z](?:/[A-Z])+\]|\[Y/N\]|\[Y\]/\[N\]|\[C\] Continue|\[P\] Proceed"
)
# One option per line, bulleted or in a menu block: "- **[S]kip**", "[P] Promote".
OPTION_LINE_RE = re.compile(r"^\s*(?:[-*]\s+)?(?:\*\*)?`?\[[A-Z0-9]\]", re.MULTILINE)
GATE_RE = re.compile(r"GATE \[default: ([^\]]+)\]")
# The heading of a section that handles the answer to the one before it
# ("### 7. Gate 2: Confirm Extraction", "### 2. Act on the Choice").
ANSWER_HEADING_RE = re.compile(r"(?i)\b(?:gate|menu|choice|selection|answer)\b")
HEADING_RE = re.compile(r"^#{1,3} ", re.MULTILINE)
RECORD_RE = re.compile(r"\brecord\b", re.IGNORECASE)

# Sections a headless run never reaches, with the text that sends it
# elsewhere: brief-skill's interactive intake, which a headless run skips
# for references/headless-args.md (SKILL.md's Stages row 1h, routed to by
# stage 0, references/preflight.md), and the draft
# resume offer that intake's §3 loads, whose file says headless runs skip it.
INTERACTIVE_ONLY = {
    # refine-architecture's offer to resume a stopped review (#1178), which its section says headless runs skip.
    ("skf-refine-architecture", "references/init.md"): (
        ("### 1a. Resume a Stopped Review",),
        ("references/init.md", "a headless run skips this section"),
    ),
    ("skf-brief-skill", "references/gather-intent.md"): (
        ("### 3. Gather Target Repository", "### 3b. Gather Target Version", "### 4. Gather User Intent",
         "### 6. Derive Skill Name", "### 8. Present MENU OPTIONS"),
        ("references/preflight.md", "headless-args.md"),
    ),
    ("skf-brief-skill", "references/draft-checkpoint.md"): (
        ("## Half 1: Resume Check (loaded from §3 after the target is confirmed)",),
        ("references/draft-checkpoint.md", "**Headless mode skips this entire lifecycle**"),
    ),
    # Stack Skill's offer to resume an interrupted run at its review gate (#1150).
    ("skf-create-stack-skill", "references/init.md"): (
        ("### 0b. Offer to Resume at the Review Gate",),
        ("references/init.md", "a headless run always starts fresh"),
    ),
}

# Gates whose decision a field or warning the run writes carries instead of
# the run sink, with the sentence of the gate's section that says so.
NO_RECORD = {
    ("skf-analyze-source", "references/step-auto-scope-coexistence.md"):
        "The envelope's `coexistence` field carries the choice",
    ("skf-init-forge", "references/auto-index.md"):
        "step 4 passes the flags that decided it, and the emitter records the decision with its `source`",
    # Update's §4b test-report offer: headless keeps normal mode and warns.
    ("skf-update-skill", "references/load-baseline.md"):
        "add `unconsumed-test-report: {unconsumed_test_report}` to `warnings[]`. The warning is the notice",
}
# Workflows whose gates keep their decisions elsewhere, with the SKILL.md
# sentence that says where: campaign's decision log, and brief, whose
# envelope has no `headless_decisions` (its gates log each choice).
WORKFLOW_RECORDS = {
    "skf-campaign": "Log every operator decision, headless default and event",
    "skf-brief-skill": "auto-proceed through confirmation gates with their default action and log each auto-decision",
}
# A default an argument supplies: the caller decided, not the gate.
ARGUMENT_DEFAULTS = ("use args",)


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _step_files(workflow: str) -> list[Path]:
    return [SRC / workflow / "SKILL.md", *sorted((SRC / workflow / "references").rglob("*.md"))]


def _sections(text: str) -> list[tuple[str, str]]:
    """(heading line, text without table rows) per section of level 1 to 3."""
    starts = [0, *(m.start() for m in HEADING_RE.finditer(text)), len(text)]
    out = []
    for a, b in zip(starts, starts[1:]):
        chunk = text[a:b]
        if not chunk.strip():
            continue
        heading = chunk.splitlines()[0] if chunk.startswith("#") else ""
        body = "\n".join(line for line in chunk.splitlines() if not line.lstrip().startswith("|"))
        out.append((heading, body))
    return out


def _gate_sites(workflow: str):
    """(file, heading, section, section before, section after) for each
    section that waits, shows a menu or lists two or more options."""
    for path in _step_files(workflow):
        sections = _sections(_read(path))
        for index, (heading, body) in enumerate(sections):
            if WAIT_RE.search(body) or MENU_RE.search(body) or len(OPTION_LINE_RE.findall(body)) >= 2:
                before = sections[index - 1][1] if index else ""
                after = sections[index + 1][1] if index + 1 < len(sections) else ""
                yield path, heading, body, before, after


def _annotated(heading: str, body: str, before: str, after: str) -> bool:
    """The gate's section holds its annotation, or the section that handles
    its answer does, or this section handles the answer of the one before."""
    return bool(GATE_RE.search(body)
                or (ANSWER_HEADING_RE.search(after.split("\n", 1)[0]) and GATE_RE.search(after))
                or (ANSWER_HEADING_RE.search(heading) and GATE_RE.search(before)))


def _rel(workflow: str, path: Path) -> str:
    return path.relative_to(SRC / workflow).as_posix()


def _annotations(workflow: str):
    """(file, heading, section, default) per GATE annotation."""
    for path in _step_files(workflow):
        for heading, body in _sections(_read(path)):
            for match in GATE_RE.finditer(body):
                yield path, heading, body, match.group(1).strip()


def test_the_convention_states_the_annotation():
    text = _read(CONVENTION)
    assert "**GATE [default: <option>]**" in text
    assert "`**GATE [default: HALT]**`" in text
    assert "## Binding Inputs at Activation" in text


def test_the_convention_names_campaigns_resolver_warning_route():
    """Campaign's run spans several sessions, so a missing resolver goes to
    its decision log, which the envelope names (the W6-sweep-resolver-rest
    handoff); campaign's SKILL.md says the same."""
    resolver = next(paragraph for paragraph in _read(CONVENTION).split("\n\n")
                    if paragraph.startswith("When the On Activation customization resolver"))
    assert "Campaign" in resolver and "as an `event` in its decision log" in resolver, resolver
    assert "`decision_log` names that file" in resolver, resolver
    assert "`customization_resolver_unavailable: <reason>` as an `event` in the decision log" in _read(
        SRC / "skf-campaign" / "SKILL.md")


@pytest.mark.parametrize("workflow", WORKFLOWS)
def test_every_gate_carries_a_gate_annotation(workflow):
    bare = []
    for path, heading, body, before, after in _gate_sites(workflow):
        exempt = INTERACTIVE_ONLY.get((workflow, _rel(workflow, path)))
        if exempt and heading in exempt[0]:
            continue
        if not _annotated(heading, body, before, after):
            bare.append(f"{_rel(workflow, path)}: {heading or '(top of file)'}")
    assert not bare, (f"{workflow}: sections that wait for the user, show a menu or list options with no "
                      f"`**GATE [default: <option>]**` annotation: {bare}")


def test_the_gate_scan_finds_option_lists():
    """A gate written as a list of options, with no wait or menu wording, is
    still a gate: campaign's blocked-dependency menu is one."""
    sites = {(_rel("skf-campaign", path), heading) for path, heading, _, _, _ in _gate_sites("skf-campaign")}
    assert ("references/step-05-skill-loop.md", "### §4: Dependency Gate Check") in sites


@pytest.mark.parametrize("key", sorted(INTERACTIVE_ONLY), ids=lambda k: f"{k[0]}:{k[1]}")
def test_an_interactive_only_gate_is_one_headless_runs_skip(key):
    workflow, rel = key
    headings, (router, target) = INTERACTIVE_ONLY[key]
    text = _read(SRC / workflow / rel)
    for heading in headings:
        assert heading in text, f"{rel}: {heading} is gone; drop it from INTERACTIVE_ONLY"
    route = _read(SRC / workflow / router)
    assert target in route and "headless" in route.lower(), f"{router} no longer sends a headless run to {target}"
    if target.endswith(".md"):
        skill = _read(SRC / workflow / "SKILL.md")
        assert f"references/{target}" in skill and "(headless only)" in skill


def test_brief_envelope_has_no_headless_decisions():
    """Why brief's gates log their choices instead of recording them: its
    schema has nowhere to put them."""
    schema = json.loads(_read(SRC / "bmod-skf" / "scripts" / "schemas" / "skf-brief-result-envelope.v1.json"))
    assert "headless_decisions" not in schema["properties"]


@pytest.mark.parametrize("workflow", WORKFLOWS)
def test_every_annotation_says_what_headless_does(workflow):
    silent = []
    for path, heading, body, default in _annotations(workflow):
        if not default:
            silent.append(f"{_rel(workflow, path)}: {heading}: an empty default")
        elif not re.search(r"(?i)headless|\{quiet_mode\}", body + _headless_only_title(path)):
            silent.append(f"{_rel(workflow, path)}: {heading}: GATE [default: {default}] says nothing about headless")
    assert not silent, "\n".join(silent)


def _headless_only_title(path: Path) -> str:
    """The title of a file only headless runs load (brief's headless-args.md)."""
    title = next((line for line in _read(path).splitlines() if line.startswith("# ")), "")
    return title if "headless" in title.lower() else ""


def _halt_default(default: str) -> bool:
    return default.upper().startswith("HALT")


@pytest.mark.parametrize("workflow", WORKFLOWS)
def test_a_halt_default_names_its_exit_code_and_reason(workflow):
    bare = []
    for path, heading, body, default in _annotations(workflow):
        if not _halt_default(default):
            continue
        coded = re.search(r"\bexit(?: code)?\s*\**\s*\d", body) and re.search(
            r"halt_reason|--halt-reason [a-z]+(?:-[a-z]+)+|`[a-z]+(?:-[a-z]+)+`|\([a-z]+(?:-[a-z]+)+\)", body)
        if workflow == "skf-update-skill":
            coded = re.search(r'status[`:\s"]*`?"?(?:blocked|halted-for-[a-z-]+)\b', body)
        if not coded:
            bare.append(f"{_rel(workflow, path)}: {heading}")
    assert not bare, f"{workflow}: GATE [default: HALT] with no exit code and halt_reason: {bare}"


@pytest.mark.parametrize("workflow", WORKFLOWS)
def test_a_gate_that_decides_records_the_decision(workflow):
    """A gate that picks an option for the user records it in the run sink
    (the convention's Recording Auto-Decisions), so the envelope's
    headless_decisions shows it, unless the workflow keeps its decisions
    elsewhere (WORKFLOW_RECORDS) or an envelope field carries it (NO_RECORD)."""
    if workflow in WORKFLOW_RECORDS:
        assert WORKFLOW_RECORDS[workflow] in _read(SRC / workflow / "SKILL.md"), workflow
        return
    unrecorded = []
    for path, heading, body, default in _annotations(workflow):
        if _halt_default(default) or default in ARGUMENT_DEFAULTS:
            continue
        carried = NO_RECORD.get((workflow, _rel(workflow, path)))
        if carried and carried in body:
            continue
        if not RECORD_RE.search(body):
            unrecorded.append(f"{_rel(workflow, path)}: {heading}: GATE [default: {default}]")
    assert not unrecorded, f"{workflow}: gates that decide headless and record nothing: {unrecorded}"


@pytest.mark.parametrize("key", sorted(NO_RECORD), ids=lambda k: f"{k[0]}:{k[1]}")
def test_a_no_record_gate_still_names_what_carries_its_decision(key):
    workflow, rel = key
    held = [body for path, _, body, _ in _annotations(workflow) if _rel(workflow, path) == rel]
    assert any(NO_RECORD[key] in body for body in held), f"{rel}: no GATE section says {NO_RECORD[key]!r}"


# --------------------------------------------------------------------------
# export-skill: each gate of the contract's Gates row, at its site
# --------------------------------------------------------------------------


EXPORT = SRC / "skf-export-skill"
EXPORT_CONTRACT = EXPORT / "references" / "invocation-contract.md"


def _export_gates_row() -> str:
    [row] = [line for line in _read(EXPORT_CONTRACT).splitlines() if line.startswith("| **Gates** |")]
    return row


def _section_of(rel: str, heading: str) -> str:
    sections = dict(_sections(_read(EXPORT / rel)))
    [key] = [k for k in sections if k.startswith(heading)]
    return sections[key]


# Each gate the row lists: the row's text for it, which captures the
# headless default it gives, the file and section that hold the gate, and
# how the gate writes that default.
EXPORT_GATES = {
    "layout question": (r"the layout question [^;]*?\(headless: \[([A-Z])\]",
                        "references/preflight-snippet-root-probe.md", "## Layout Question", "[{}]"),
    "mismatch gate": (r"the mismatch gate [^;]*?\(headless: checks the disk, and takes \(([a-z])\).*?, else \(([a-z])\)",
                      "references/preflight-snippet-root-probe.md", "## Mismatch Gate", "({})"),
    "step 1 confirm": (r"step 1 §6: one Confirm Gate \[[A-Z]\][^;]*\(headless: \[([A-Z])\]\)",
                       "references/load-skill.md", "### 6. Confirmation Gate", "[{}]"),
    "orphaned context files": (r"§3b orphaned context files \(headless: (\w+)\)",
                               "references/orphan-context-detection.md", "## Gate Protocol", "{}"),
    "orphaned rows": (r"§4c\.1 orphaned managed-section rows \(headless: (\w+)\)",
                      "references/orphan-row-detection.md", "## Gate Protocol", "{}"),
    "step 3 confirm": (r"step 3 §8: one Confirm Gate \[[A-Z]\][^|]*?\(headless: \[([A-Z])\]\)",
                       "references/update-context.md", "### 8.", "[{}]"),
}
RECORD_COMMAND = 'record --workflow skf-export-skill --run-dir "{run_dir}" --decision'


def test_the_export_contract_lists_every_gate_its_steps_hold():
    row = _export_gates_row()
    for name, (pattern, _, _, _) in EXPORT_GATES.items():
        assert re.search(pattern, row), f"the export Gates row no longer names the {name} with its headless default"
    listed = {(rel, heading) for _, rel, heading, _ in EXPORT_GATES.values()}

    def site(path: Path, heading: str):
        rel = _rel("skf-export-skill", path)
        return next(((r, h) for r, h in listed if r == rel and heading.startswith(h)), (rel, heading))

    held = {site(path, heading) for path, heading, _, _ in _annotations("skf-export-skill")}
    assert listed <= held, f"export gates the Gates row lists with no GATE annotation: {sorted(listed - held)}"
    assert held <= listed, f"export GATE annotations the Gates row does not list: {sorted(held - listed)}"


@pytest.mark.parametrize("name", sorted(EXPORT_GATES))
def test_each_export_gate_states_the_row_default_and_records_it(name):
    pattern, rel, heading, form = EXPORT_GATES[name]
    defaults = re.search(pattern, _export_gates_row()).groups()
    section = _section_of(rel, heading)
    annotations = GATE_RE.findall(section)
    assert len(annotations) == 1, f"{rel} {heading}: {len(annotations)} GATE annotations"
    gate = section[section.index("GATE [default:"):]
    gate = gate[:gate.find("\n\n") if "\n\n" in gate else len(gate)]
    assert re.search(r"(?i)headless", gate), f"{rel} {heading}: the annotation says nothing about headless"
    for default in defaults:
        written = form.format(default)
        assert written.lower() in gate.lower(), f"{rel} {heading}: the row's headless default {written} is not at the gate"
    assert RECORD_COMMAND in section, f"{rel} {heading}: the headless default is not recorded as a decision"


# #1166 enhancement-1: a headless export records each warning it displays, under a code its site names.
EXPORT_RUN_LOG_RULE = (
    "- **Run log:** in a headless run, record each warning a step displays, under the code the step names: "
    "write `<code>: <skill>: <detail>` to `{run_dir}/warning.txt` with a file write, then run "
    '`uv run {emitEnvelopeHelper} record --run-dir "{run_dir}" --warning "$(cat "{run_dir}/warning.txt")"` '
    "(`references/result-envelope.md`, Run Folder). A failed `record` never stops the run.")
EXPORT_STEP_FILES = ("load-skill", "generate-snippet", "update-context", "token-report")
# "(code `x`)", "under code `x`" and "the codes `x`, `y` and `z`" at a display site.
CODE_RE = re.compile(r"\bcodes? ((?:`[a-z_]+`(?:, | and )?)+)")
EXPORT_SECTION_RE = re.compile(r"^##+ (\d+(?:\.\d+)?[a-z]?)\.", re.M)
# The snippet step runs §2.5 and §3 from the shared content rules, which keep its section numbers.
SNIPPET_RULES = SRC / "bmod-skf" / "scripts" / "shared" / "references" / "snippet-content-rules.md"


def _export_named_codes() -> dict[str, str]:
    """Each code a step file names, with its site: `<step file> §<section>`."""
    named = {}
    for stem in EXPORT_STEP_FILES:
        texts = [_read(EXPORT / "references" / f"{stem}.md")]
        if stem == "generate-snippet":
            texts.append(_read(SNIPPET_RULES))
        for text in texts:
            _name_codes(named, stem, text)
    return named


def _name_codes(named: dict[str, str], stem: str, text: str) -> None:
    """Add each code `text` names, with its site, to `named`."""
    for m in CODE_RE.finditer(text):
        section = EXPORT_SECTION_RE.findall(text[:m.start()])[-1]
        for code in re.findall(r"`([a-z_]+)`", m.group(1)):
            assert code not in named, f"{code} is named twice"
            named[code] = f"{stem} §{section}"


def _export_listed_codes() -> dict[str, str]:
    """Each code the Run Folder section of result-envelope.md lists, with the site it gives."""
    text = _read(EXPORT / "references" / "result-envelope.md")
    run_folder = text[text.index("## Run Folder"):text.index("## Emission rule")]
    listed = {}
    for line in run_folder.splitlines():
        m = re.match(r"^- ((?:`[a-z_]+`(?:, | and )?)+): ([a-z-]+ §\w+)", line)
        if m:
            for code in re.findall(r"`([a-z_]+)`", m.group(1)):
                listed[code] = m.group(2)
    return listed


def test_the_export_run_log_rule_records_each_displayed_warning():
    skill = _read(EXPORT / "SKILL.md")
    rules = skill[skill.index("## Workflow Rules"):skill.index("## Stages")]
    lines = rules.splitlines()
    assert EXPORT_RUN_LOG_RULE in lines
    assert lines[lines.index(EXPORT_RUN_LOG_RULE) - 1].startswith("- Every HALT names its exit code"), \
        "the rule follows the HALT rule"
    headless = next(line for line in _read(EXPORT_CONTRACT).splitlines() if line.startswith("| **Headless** |"))
    assert "each warning a step displays is recorded too (SKILL.md Workflow Rules)" in headless
    text = _read(EXPORT / "references" / "result-envelope.md")
    run_folder = text[text.index("## Run Folder"):text.index("## Emission rule")]
    assert ("`<skill>` is the skill the warning names, `-` when it names none, and `<detail>` is the displayed text "
            "on one line.") in run_folder
    # A test-report or gotchas warning says "this skill": it is recorded under the skill the step processes.
    assert ("A warning about the skill a step is processing, such as \"This skill failed its last test\" or a gotchas "
            "warning, names that skill.") in run_folder


def test_each_export_step_names_a_code_at_its_display_site():
    load = _read(EXPORT / "references" / "load-skill.md")
    assert '- `fail`: warn (code `test_report_fail`) "**Warning:** This skill failed its last test' in load
    # Review of #1166: a report that records no verdict is a warning too, so a headless envelope carries it.
    assert ('- no `testResult` (a result file that records no verdict): warn (code `test_report_no_verdict`) '
            '"**Note:** This skill\'s last test report records no verdict.') in load
    snippet = _read(EXPORT / "references" / "generate-snippet.md")
    assert ("In the run log, these warnings take the codes `gotchas_left_off`, `gotchas_carried`, "
            "`gotchas_dropped_stale`, `gotchas_dropped_wrong` and `gotchas_refutation_unread`, in the order of "
            "the bullets.") in _read(SNIPPET_RULES)
    assert 'emit warning (code `snippet_trimmed`): "**{skill-name}: snippet trimmed to 300 tokens:**' in snippet
    update = _read(EXPORT / "references" / "update-context.md")
    assert ('- each `skipped_integrity[]` entry (code `managed_section_skipped_integrity`): "**Manifest integrity '
            'warning:**') in update


def test_the_run_folder_lists_every_code_the_steps_name_at_its_site():
    named, listed = _export_named_codes(), _export_listed_codes()
    assert named == listed
    assert set(listed) == {
        "unknown_ide", "shared_context_file", "test_report_fail", "test_report_pass_with_drift", "test_report_inconclusive",
        "test_report_no_verdict", "test_report_halted", "test_report_not_found", "test_report_unchecked", "test_report_warning", "export_gate_warnings",
        "gotchas_left_off", "gotchas_carried", "gotchas_dropped_stale", "gotchas_dropped_wrong",
        "gotchas_refutation_unread", "snippet_trimmed", "snippet_oversized", "orphan_context_malformed",
        "managed_section_skipped_integrity", "managed_section_skipped_deprecated",
        "managed_section_skipped_missing_snippet", "managed_section_skipped_malformed_snippet",
        "managed_section_warning", "claude_md_hides_agents_md", "claude_md_imports_agents_md", "security_rescan"}


@pytest.mark.skipif(os.name == "nt" or shutil.which("bash") is None, reason="POSIX shell")
def test_the_run_log_command_records_the_detail_as_it_is(tmp_path):
    """The rule's file keeps `$( )`, `$`, a quote and a backtick as text: bash expands none of them."""
    skill = _read(EXPORT / "SKILL.md")
    [rule] = [line for line in skill.splitlines() if line.startswith("- **Run log:**")]
    [written, command] = re.findall(r"write `([^`]*)` to `\{run_dir\}/warning\.txt` with a file write, then run `([^`]*)`", rule)[0]
    detail = "SKF couldn't check this skill's \"test report\": it cost $HOME and `x"
    run_dir = tmp_path / ".skf-run" / "skf-export-skill-abcd1234"
    emitter = SRC / "bmod-skf" / "scripts" / "skf-emit-result-envelope.py"
    line = (command.replace("uv run {emitEnvelopeHelper}", f'"{sys.executable}" "{emitter.as_posix()}"')
            .replace("{run_dir}", run_dir.as_posix()))
    run_dir.mkdir(parents=True)
    (run_dir / "warning.txt").write_text(written.replace("<code>", "test_report_unchecked").replace("<skill>", "zod")
                                         .replace("<detail>", detail), encoding="utf-8")
    proc = subprocess.run(["bash", "-c", line], capture_output=True, text=True, encoding="utf-8", timeout=60,
                          cwd=tmp_path)
    assert proc.returncode == 0, proc.stderr
    [recorded] = (run_dir / "warnings.jsonl").read_text(encoding="utf-8").splitlines()
    assert json.loads(recorded) == f"test_report_unchecked: zod: {detail}"


# ─── every subagent and long-running command is waited for ─────────────────

# The one rule sentence every SKILL.md carries, word for word. It names the flag's value, not only the flag: Claude
# Code runs a subagent in the background when the flag is left out, so "never with `run_in_background`" read word for
# word started one there (#1037). It holds on a host whose Agent tool has no such flag too: the 13.0.0 dogfood host
# answered each dispatch at once with a launch acknowledgement, so the output is read only after the completion result
# or notification. An interactive Claude Code session in fork mode (its default) can only deliver that in a later
# turn, so the turn ends there; only `claude -p` and the SDK, where Claude can wait, stay in the turn.
FOREGROUND_RULE = (
    "- Agent calls: pass `run_in_background: false` where the tool offers it, parallel ones in one message. Read a "
    "subagent's output only after its completion result or notification, never at a launch acknowledgement; if "
    "that comes only in a later turn, end the turn and resume the step without dispatching again. Wait for each "
    "long-running command to exit; under `claude -p` or the SDK end no turn while either runs. A subagent silent an "
    "hour after launch failed: stop it if the host can, and wait no more.")
# Each thing the rule must say, so a reworded copy that drops one fails here as well as on the word-for-word check.
FOREGROUND_CLAUSES = (
    "Agent calls: pass `run_in_background: false` where the tool offers it",
    "Read a subagent's output only after its completion result or notification, never at a launch acknowledgement",
    "if that comes only in a later turn, end the turn and resume the step without dispatching again",
    "Wait for each long-running command to exit",
    "under `claude -p` or the SDK end no turn while either runs",
    "A subagent silent an hour after launch failed: stop it if the host can, and wait no more",
)
# The clause before 14.0's round-1 review: it kept every run in its turn, which an interactive session in fork mode,
# whose subagent result only comes in a later turn, cannot do.
UNQUALIFIED_TURN = "never end a turn while either still runs"
# The wording the rule had before 14.0: it asked for the flag on every Agent call, which a host without it cannot do.
UNCONDITIONAL_FLAG = "on every Agent call"
SKILLS = sorted(d.name for d in SRC.iterdir() if d.name.startswith("skf-") and (d / "SKILL.md").is_file())
# Ferris, the agent, states his standing rules under Critical Actions; each workflow under Workflow Rules.
RULES_HEADING = {skill: "## Critical Actions" if skill == "skf-forger" else "## Workflow Rules" for skill in SKILLS}
# What the scan refuses anywhere under src/: the background flag set, a background agent, a detached process, and any
# command or job run in the background.
BACKGROUND_RE = re.compile(
    r"(?i)run_in_background\s*[:=]\s*true|\bbackground(?:ed)?\s+(?:sub-?)?agents?\b|\bnohup\b|\bdisown\b"
    r"|\bin\s+(?:the\s+)?background\b|\bbackground\s+(?:process(?:es)?|jobs?|tasks?|runs?|shells?|commands?)\b"
    r"|\bbackgrounded\b")
SENTENCE_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z`*])")
# What ends the clause around a `run_in_background: false`, and the words that negate or drop the setting in it.
CLAUSE_END_RE = re.compile(r"[.,;:!?()|]")
NEGATION_RE = re.compile(r"(?i)\b(?:never|not|no|nor|without|omit(?:s|ted|ting)?|leave|leaves|leaving|left|out"
                         r"|drop(?:s|ped|ping)?|skip(?:s|ped|ping)?|remove[ds]?|removing)\b|n['’]t\b")
# The one background run the scan allows: an interactive run's long `ccc index`, which the step waits for, in a
# sentence that also keeps a headless run in the foreground (a headless run stops when its turn ends).
INTERACTIVE_INDEX = ("in an interactive run, an index that can outlast that timeout may run in the background "
                     "instead, the step waiting for it to exit before it goes on; a headless run keeps it in the "
                     "foreground")
# The one other "in the background" the scan allows: a reason for passing the flag, which names the tool's default
# only right after the instruction that overrides it (#1037). The shared rule no longer gives it, to fit the host split
# into Setup Forge's SKILL.md budget.
FLAG_DEFAULT = ("pass `run_in_background: false` where the tool offers it (Claude Code runs a subagent in the "
                "background when the flag is left out)")
SCANNED = {".md", ".py", ".yaml", ".toml", ".json", ".csv"}
# The sites that recommended a background run, or a timeout only a background run enforces, and what they say now.
FORMER_BACKGROUND_SITES = {
    "bmod-skf/scripts/knowledge/tool-resolution.md": (
        "Several Agent calls in one message, each with `run_in_background: false` where offered",
        "`xargs -P` (it waits for every job)",
        "Agent tool with `run_in_background: false` where offered, sequential per unit"),
    "skf-init-forge/references/ccc-index.md": (
        f"Run the call in the foreground with the shell's longest timeout ({INTERACTIVE_INDEX}); a call the shell "
        "stops at that timeout goes on as the paragraph after the command says:",
        "Go on to section 3 however the call ends: a non-zero exit, or a call the shell stopped, is no workflow error "
        "either (steps 2 and 4 report it as a failed index).",
        # Section 3 builds every interactive first index, so its call keeps the same allowance.
        f"then run this call in the foreground with the shell's longest timeout ({INTERACTIVE_INDEX}), and go to "
        "section 4 however it ends, as section 2 does."),
    "skf-create-stack-skill/references/parallel-extract.md": (
        "stop and return what it has after about 20 tool calls",
        "and wait for its completion result or notification (a launch acknowledgement is no response) before §3 "
        "stores or fails it; one with none within an hour returned no usable data.",
        "One whose subprocess returned no usable data is a complete failure (§3): it goes in `failed[]` with an "
        "`extraction-failed` warning and counts toward the `all-extractions-failed` halt.",
        "Do NOT abort the batch on a single library that reached its budget or failed.",
        "`code: \"extraction-partial\"`"),
    "skf-create-skill/references/generate-artifacts.md": (
        f"ccc index` in the foreground with the shell's longest timeout ({INTERACTIVE_INDEX}), or use the ccc MCP "
        "tool; a call the shell stops at that timeout is ccc indexing that failed, which **Error handling** at the "
        "end of this section covers.",
        "**Error handling:** If ccc indexing or registry update fails, log and continue: do not fail the workflow."),
    # #1147: extract §2a's deferred ccc discovery moved into the file it loads for a remote source
    "skf-create-skill/references/remote-source-access.md": (
        f"ccc index` in the foreground with the shell's longest timeout ({INTERACTIVE_INDEX}); a call the shell "
        "stops at that timeout is a `ccc index` that failed, below.",
        "When `ccc index` fails, or the check returns **degraded**, set `{ccc_discovery: []}` and continue"),
}
# The reading rule, word for word in every skill's headless contract.
NO_RESULT = ("printed no envelope line has no result to read, whatever the process exit code: it was cut off, or "
             "could not write its result")
# Where each skill states it: its invocation or headless contract, the Headless row of the SKILL.md that holds
# its contract table, Campaign's result contract, and Ferris's pipeline step that records a workflow's outcome.
HEADLESS_CONTRACTS = {
    "skf-analyze-source": "references/headless-contract.md",
    "skf-audit-skill": "SKILL.md",
    "skf-brief-skill": "references/invocation-contract.md",
    "skf-campaign": "references/campaign-contracts.md",
    "skf-create-skill": "references/invocation-contract.md",
    "skf-create-stack-skill": "references/invocation-contract.md",
    "skf-drop-skill": "references/invocation-contract.md",
    "skf-export-skill": "references/invocation-contract.md",
    "skf-forger": "references/pipeline-mode.md",
    "skf-quick-skill": "references/invocation-contract.md",
    "skf-refine-architecture": "SKILL.md",
    "skf-rename-skill": "references/invocation-contract.md",
    "skf-init-forge": "references/invocation-contract.md",
    "skf-test-skill": "references/invocation-contract.md",
    "skf-update-skill": "references/invocation-contract.md",
    "skf-verify-stack": "references/invocation-contract.md",
}
# The batch reading rule (#889), word for word in each --batch contract: a batch is read from its own summary event.
BATCH_NO_RESULT = "A batch that printed no `batch_summary` event has no batch result, whatever the process exit code"
# Batches share `_batch/`, and another terminal may run another batch, so the copy may be a later batch's too.
BATCH_ANOTHER = "holds the last batch summary written, which may be another batch's"
# Per skill: its -latest batch summary copy as the Headless row names it (Quick Skill's SKILL.md names no result
# file, which test-skf-quick-skill-contract.py checks) and as references/batch-mode.md names it, the phases of the
# halt line a batch prints of its own (a failed batch, not a cut-off one), the targets that printed no event, and
# the next step after a cut-off batch (Quick Skill takes a new run folder, so it starts over; Create Skill finds its
# batch folder again from the same briefs while it has no summary, and start begins a new batch once it has one).
BATCH_CONTRACTS = {
    "skf-quick-skill": ("the batch summary's `-latest` copy", "`quick-skill-batch-latest.json`",
                        "(phase `batch-mode`, or `on-activation`)",
                        ("and a target with no event did not run in this session",),
                        ("starts over from the first target",)),
    "skf-create-skill": ("`create-skill-batch-latest.json`", "`create-skill-batch-latest.json`",
                         "(phase `batch-mode`, or `on-activation:runtime`)",
                         ("a brief the plan listed as not compiled ended failed with its message",
                          "and any other target with no event did not run in this session"),
                         ("run `--batch` again with the same briefs: while the batch has no summary, it finds the "
                          "batch folder again and goes on with the brief it was working on",
                          "If `summarize` already ran but its event never reached the caller, `start` begins a new "
                          "batch from the first brief", "the per-batch file in `{skills_output_folder}/_batch/` whose "
                          "`input_briefs` match")),
}


def _paragraphs(text: str):
    """(first line number, the paragraph with its wrapped lines joined) for each blank-line-separated block."""
    block, first = [], 0
    for n, line in enumerate([*text.splitlines(), ""], 1):
        if line.strip():
            first = first or n
            block.append(line.strip())
        elif block:
            yield first, " ".join(block)
            block, first = [], 0


def _background_findings(paragraph: str) -> list[str]:
    """What in a paragraph runs something in the background, or names `run_in_background` without setting it false."""
    paragraph = " ".join(paragraph.split())
    found = [f"background run: {m.group(0)!r}" for sentence in SENTENCE_RE.split(paragraph)
             for m in BACKGROUND_RE.finditer(sentence.replace(INTERACTIVE_INDEX, "").replace(FLAG_DEFAULT, ""))]
    # Leaving the flag out runs the subagent in the background, so the only safe mention sets it false (#1037), in a
    # clause that neither negates nor drops it ("never with `run_in_background: false`", "Leave ... out").
    for match in re.finditer(r"run_in_background", paragraph):
        setting = re.match(r"`?\s*[:=]\s*`?false\b`?", paragraph[match.end():], re.IGNORECASE)
        if not setting:
            found.append("`run_in_background` that `: false` does not directly follow")
            continue
        before = CLAUSE_END_RE.split(paragraph[:match.start()])[-1]
        after = CLAUSE_END_RE.split(paragraph[match.end() + setting.end():])[0]
        if NEGATION_RE.search(before) or NEGATION_RE.search(after):
            found.append("`run_in_background: false` in a clause that negates or drops it")
    return found


def test_the_sixteen_skills_are_checked():
    assert len(SKILLS) == 16 and "skf-forger" in SKILLS, SKILLS
    assert sorted(HEADLESS_CONTRACTS) == SKILLS


@pytest.mark.parametrize("skill", SKILLS)
def test_every_skill_md_keeps_subagents_and_long_commands_waited_for(skill):
    text = _read(SRC / skill / "SKILL.md")
    heading = RULES_HEADING[skill]
    assert text.count(f"\n{heading}\n") == 1, f"{skill}: one {heading} block"
    block = text.split(f"\n{heading}\n", 1)[1].split("\n## ", 1)[0]
    assert block.splitlines().count(FOREGROUND_RULE) == 1, f"{skill}: the {heading} block lacks the foreground rule"
    assert text.count(FOREGROUND_RULE) == 1, skill


def test_the_rule_holds_on_a_host_without_the_flag():
    """14.0 (dogfood F-8): the flag is passed where the tool offers it, and a launch acknowledgement is never read
    as the subagent's response. A host that delivers the result only in a later turn ends the turn for it and
    resumes the step without dispatching again; only `claude -p` and the SDK stay in the turn. The wait is bounded,
    and a subagent past it is stopped where the host can and waited for no more."""
    for clause in FOREGROUND_CLAUSES:
        assert clause in FOREGROUND_RULE, clause
    assert FOREGROUND_RULE.index(FOREGROUND_CLAUSES[1]) < FOREGROUND_RULE.index(FOREGROUND_CLAUSES[2])
    # the old clause kept an interactive run in its turn, where the result can only come in a later one
    assert UNQUALIFIED_TURN not in FOREGROUND_RULE
    assert "end no turn" not in FOREGROUND_RULE.split("under `claude -p` or the SDK", 1)[0]


def test_no_file_still_asks_for_the_flag_on_every_agent_call():
    found = [f"{path.relative_to(REPO).as_posix()}:{n}" for path in sorted(SRC.rglob("*.md"))
             for n, paragraph in _paragraphs(_read(path))
             if "run_in_background" in paragraph and UNCONDITIONAL_FLAG in paragraph]
    assert found == []


# ─── the call sites that read a subagent's file wait for it to finish ──────

def _flat(path: Path) -> str:
    return " ".join(_read(path).split())


def test_test_skill_saves_the_inventory_only_once_its_subagent_finished():
    """coverage-check.md §1: "afterwards" is once the subagent's completion arrived, so a launch acknowledgement
    is never saved as `inventory-response.txt`, and a subagent that never finishes HALTs `helper-failed`."""
    text = _flat(SRC / "skf-test-skill" / "references" / "coverage-check.md")
    one = text.split("### 1. ", 1)[1].split("#### 1a. ", 1)[0]
    wait = ("Then wait for the reader's completion result or notification (one that came in an earlier stage counts), "
            "at most an hour from its launch. When that hour was over before this wait began, look for the completion "
            "once, the way the host gives it (where it comes only in a later turn, end the turn once; never under "
            "`claude -p` or the SDK). With none, "
            "HALT (`halt_reason: \"helper-failed\"`, phase `coverage-check:inventory`): \"coverage-check: the "
            "inventory subagent did not finish.\" A launch acknowledgement is no response and is never saved. Nor is "
            "a file that is there a completion: the reader may still be writing it.")
    save = ("When the subagent returned the JSON rather than the path, or the file is absent or empty once it "
            "finished, save its response, as it came back, to `{run_dir}/inventory-response.txt` with the Write tool.")
    assert wait in one and save in one and one.index(wait) < one.index(save)
    assert "absent or empty afterwards" not in text
    # §1a reads the file only after that save.
    assert one.index(save) < text.index("uv run {validateInventoryScript} --input \"{run_dir}/inventory-response.txt\"")


def test_test_skill_saves_a_signature_judge_only_once_it_finished():
    text = _flat(SRC / "skf-test-skill" / "references" / "coverage-check.md")
    two = text.split("### 2. Analyze Source Code", 1)[1].split("### 2b.", 1)[0]
    rule = ("Wait for each judge's completion result or notification, never a launch acknowledgement; none within "
            "an hour HALTs (`halt_reason: \"helper-failed\"`, phase `coverage-check:surface`): \"coverage-check: the "
            "signature judge of batch <n> did not finish.\" A judge writes its response to "
            "`{run_dir}/signatures-<n>.txt` and returns that path. Once it finished, save its response to "
            "`{run_dir}/signatures-<n>.txt` with the Write tool, as it came")
    assert rule in two
    # A judge that returned its path but left no file, or an empty one, has its response saved, so `score` exits 2
    # and the retry runs (exit 1 halts); one that wrote its file and replied anything else keeps that file.
    assert ("as it came, when that file is absent or empty, or when the response is the JSON itself (a judge that "
            "could not write the file returns the JSON); any other response leaves the file the judge wrote, never an "
            "old one that is still there. A saved response that is not the JSON fails `score` with exit 2, and "
            "**Exits** re-dispatches that judge.") in two
    assert "save any other response" not in two
    # `score` reads those files after §2 waited for each judge, and saved what one returned instead of its path.
    assert text.index(rule) < text.index('--results "{run_dir}/signatures-<n>.txt"')


def test_test_skill_renews_its_lock_when_a_subagent_finishes():
    rules = _read(SRC / "skf-test-skill" / "SKILL.md").split("\n## Workflow Rules\n", 1)[1].split("\n## ", 1)[0]
    assert ("renew the run lock each time a subagent finishes, when its completion result or notification arrives "
            "and never at its launch acknowledgement (once for parallel calls sent in one message, as the last "
            "finishes)") in rules
    assert "dispatch returns" not in rules


def test_verify_stack_merges_the_summaries_only_once_every_subagent_reported():
    text = _flat(SRC / "skf-verify-stack" / "references" / "integrations.md")
    batch = ("Launch the next batch, or run the merge below, only once every subagent of the batch has reported its "
             "completion result or notification (a launch acknowledgement is no report); one with none within an "
             "hour failed, and the merge rejects the summary it did not write.")
    merge = "**Merge the summaries.** Once every subagent has reported, as above, run the helper"
    assert batch in text and merge in text
    assert text.index("Launch up to **8 subagents concurrently**") < text.index(batch) < text.index(merge)
    assert text.index(merge) < text.index('uv run {skillSummariesScript} merge --dir "{run_dir}/summaries"')


def test_verify_stack_merge_rejects_a_summary_a_subagent_never_wrote(tmp_path):
    """A subagent that never reported wrote no summary: the merge lists it in `rejected[]`, which the stage
    re-reads, so a launch acknowledgement never stands in for a summary."""
    script = SRC / "skf-verify-stack" / "scripts" / "skf-skill-summaries.py"
    inventory = tmp_path / "inventory.json"
    inventory.write_text(json.dumps({"skills": [
        {"skill_dir": "zod", "name": "zod", "language": "typescript", "exports": ["z"], "exports_documented": 1},
    ]}), encoding="utf-8")
    summaries = tmp_path / "summaries"
    summaries.mkdir()
    proc = subprocess.run([sys.executable, str(script), "merge", "--dir", str(summaries), "--inventory",
                           str(inventory), "--skills", "zod", "--subagent-skills", "zod",
                           "-o", str(tmp_path / "skill-summaries.json")],
                          capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert proc.returncode == 0, proc.stderr
    out = json.loads(proc.stdout)
    assert [r["skill"] for r in out["rejected"]] == ["zod"], out


def test_stack_compose_writes_the_bundle_only_once_every_reader_finished():
    text = _flat(SRC / "skf-create-stack-skill" / "references" / "compose-extract.md")
    wait = ("each with `run_in_background: false` where the Agent tool offers it, and wait for every one's "
            "completion result or notification (a launch acknowledgement is no response) before you launch more or "
            "write the bundle; one with none within an hour returned nothing usable.")
    assert wait in text
    assert text.index(wait) < text.index("### 3. Write the Bundle")


def test_stack_code_mode_stores_an_extraction_only_once_its_subagent_finished():
    text = _flat(SRC / "skf-create-stack-skill" / "references" / "parallel-extract.md")
    wait = ("and wait for its completion result or notification (a launch acknowledgement is no response) before §3 "
            "stores or fails it; one with none within an hour returned no usable data.")
    assert wait in text and "in the foreground" not in text
    assert text.index("Launch subprocesses in parallel") < text.index(wait) < text.index("### 3. Handle Extraction")


# The call sites tool-resolution.md names as repeating the rule, each with the text that repeats it.
WAIT_SITES = {
    "Test Skill's init.md (§7, which starts its inventory reader)": (
        "skf-test-skill/references/init.md", "go on at the launch acknowledgement: coverage-check.md §1 waits for the "
                                             "reader."),
    "coverage-check.md (§1, which waits for it, and §2)": ("skf-test-skill/references/coverage-check.md",
                                                   "A launch acknowledgement is no response and is never saved."),
    "Verify Stack's integrations.md": ("skf-verify-stack/references/integrations.md",
                                       "(a launch acknowledgement is no report)"),
    "Stack Skill's compose-extract.md": ("skf-create-stack-skill/references/compose-extract.md",
                                         "(a launch acknowledgement is no response)"),
    "parallel-extract.md": ("skf-create-stack-skill/references/parallel-extract.md",
                            "(a launch acknowledgement is no response)"),
}


def test_tool_resolution_says_how_to_wait_on_any_host():
    text = _flat(SRC / "bmod-skf" / "scripts" / "knowledge" / "tool-resolution.md")
    for needle in ("Pass `run_in_background: false` where the Agent tool offers it.",
                   "answer at once with a launch acknowledgement (an agent or task id), which is no response",
                   "read what the subagent returns or writes only after its completion result or notification has "
                   "arrived",
                   "An interactive Claude Code session with fork mode on, its default, delivers that only in a later "
                   "turn: end the turn to receive it, then carry on at the same step without dispatching again.",
                   "Under `claude -p` or the SDK, stay in the turn until it arrives.",
                   "Count the hour from the launch (note the time when you dispatch)",
                   "failed and is no longer waited for, so stop it if the host can",
                   "Test Skill HALTs `helper-failed`",
                   "renews it when a subagent finishes, never when it launches",
                   "waits for it in coverage-check.md §1, which looks for its completion once even when the hour is over."):
        assert needle in text, needle
    # no reason that the dogfood contradicts, and no tool the current host has removed
    assert "work is lost" not in text and "waits for a task's output" not in text
    # each site it names as repeating the rule does repeat it
    for name, (rel, repeat) in WAIT_SITES.items():
        assert name in text, name
        assert repeat in _flat(SRC / rel), rel


# ─── Create Skill clears its staged files through a helper, never an rm on a placeholder path ──

CREATE_REFS = SRC / "skf-create-skill" / "references"
CLEAR_HELPER = "{project-root}/_bmad/skf/scripts/skf-clear-staged.py"
CLEAR_SCRIPT = SRC / "bmod-skf" / "scripts" / "skf-clear-staged.py"
# Each step that clears staged files, and the helper call it documents.
CLEAR_CALLS = {
    "fetch-docs.md": (
        'uv run {clearStagedHelper} clear --project-root "{project-root}" --matching "{docs_staging}/*.md" '
        '--mkdir "{docs_staging}"',
        'uv run {clearStagedHelper} clear --project-root "{project-root}" '
        '--tree "{project-root}/_bmad-output/{skill-name}-docs"'),
    "extract.md": (
        'uv run {clearStagedHelper} clear --project-root "{project-root}" --file "{extraction_inventory}" '
        '--file "{detected_json}" --file "{extraction_json}" --file "{co_imports_json}" --file "{components_json}" '
        '--file "{read_by_eye_json}" --file "{project-root}/_bmad-output/.skf-stage/{skill-name}.language-guide.json"',),
    "compile.md": (
        'uv run {clearStagedHelper} clear --project-root "{project-root}" '
        '--tree "{project-root}/_bmad-output/.skf-stage/{skill-name}" '
        '--mkdir "{project-root}/_bmad-output/.skf-stage/{skill-name}/references"',),
}
# An rm whose path is a placeholder followed by a glob or a recursive rm of a path built from placeholders: the
# shapes an agent turns into `rm -f "$D"/*.md` or `rm -rf "$ROOT/..."`.
PLACEHOLDER_RM_RE = re.compile(r'\brm\s+-[a-z]*\s+"?\{[^}]+\}"?/\*|\brm\s+-[a-z]*r[a-z]*\s+"\{project-root\}/')


def _clear_values(root: str) -> dict[str, str]:
    """Each placeholder as a step binds it, every path built on `{project-root}` as written."""
    stage = f"{root}/_bmad-output/.skf-stage"
    return {
        "{clearStagedHelper}": CLEAR_SCRIPT.as_posix(), "{project-root}": root,
        "{skill-name}": "demo", "{docs_staging}": f"{root}/_bmad-output/demo-docs",
        **{f"{{{name}}}": f"{stage}/demo.{suffix}.json" for name, suffix in (
            ("extraction_inventory", "inventory"), ("detected_json", "detected"), ("extraction_json", "extraction"),
            ("co_imports_json", "co-imports"), ("components_json", "components"),
            ("read_by_eye_json", "read-by-eye"))},
    }


# How an agent may write `{project-root}`, run from the project folder: the helper reads the parts below
# `_bmad-output` as written, never the root's own.
ROOT_FILLS = {
    "absolute": lambda project: project.as_posix(),
    "trailing-separator": lambda project: project.as_posix() + "/",
    "dot": lambda project: ".",
    "dot-separator": lambda project: "./",
    "dot-part-inside": lambda project: f"{project.parent.as_posix()}/./{project.name}",
}


def _clear_proc(call: str, project: Path, root: str | None = None, **values: str) -> subprocess.CompletedProcess:
    # Split the documented line as a POSIX shell would, then run it without one: Windows runners have no usable
    # bash (`bash` there is the WSL launcher), and the quoting is what an agent copies.
    argv = shlex.split(call)
    assert argv[:2] == ["uv", "run"], argv
    values = {**_clear_values(project.as_posix() if root is None else root),
              **{f"{{{name}}}": value for name, value in values.items()}}
    filled = []
    for arg in [sys.executable, *argv[2:]]:
        for name, value in values.items():
            arg = arg.replace(name, value)
        assert "{" not in arg, arg
        filled.append(arg)
    return subprocess.run(filled, capture_output=True, text=True, encoding="utf-8", timeout=60, cwd=project)


def _run_clear(call: str, project: Path, root: str | None = None) -> dict:
    proc = _clear_proc(call, project, root)
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)


@pytest.mark.parametrize("name", sorted(CLEAR_CALLS))
def test_create_skill_clears_its_staged_files_through_the_helper(name):
    text = _read(CREATE_REFS / name)
    front = text.split("\n---\n", 1)[0]
    assert f"clearStagedHelper: '{CLEAR_HELPER}'" in front.splitlines()
    for call in CLEAR_CALLS[name]:
        assert f"`{call}`" in text or f"\n{call}\n" in text, call
    assert "refuses an empty path or one outside `_bmad-output`" in " ".join(text.split())
    assert PLACEHOLDER_RM_RE.findall(text) == [], name


def test_no_create_skill_step_runs_an_rm_on_a_placeholder_path_with_a_glob_or_recursively():
    found = [f"{path.name}: {m.group(0)}" for path in sorted(CREATE_REFS.glob("*.md"))
             for m in PLACEHOLDER_RM_RE.finditer(_read(path))]
    assert found == []
    for shape in ('rm -f "{docs_staging}"/*.md', 'rm -rf "{project-root}/_bmad-output/.skf-stage/{skill-name}"',
                  'rm -rf "{project-root}/_bmad-output/{skill-name}-docs/"'):
        assert PLACEHOLDER_RM_RE.search(shape), shape


@pytest.mark.parametrize("fill", sorted(ROOT_FILLS))
def test_the_documented_calls_remove_only_what_each_step_names(tmp_path, fill):
    project = tmp_path / "project"
    root = ROOT_FILLS[fill](project)
    out = project / "_bmad-output"
    stage = out / ".skf-stage"
    docs = out / "demo-docs"
    for rel in ("demo-docs/page-1.md", "demo-docs/subpage-1-1.md", "demo-docs/notes.txt",
                ".skf-stage/demo/SKILL.md", ".skf-stage/demo/references/full-api.md",
                ".skf-stage/demo.inventory.json", ".skf-stage/demo.extraction.json",
                ".skf-stage/demo.language-guide.json", ".skf-stage/other.inventory.json", "skf-skills/demo/SKILL.md"):
        (out / rel).parent.mkdir(parents=True, exist_ok=True)
        (out / rel).write_text("x", encoding="utf-8")
    # fetch-docs §3 empties the docs folder of its pages and keeps every other file.
    _run_clear(CLEAR_CALLS["fetch-docs.md"][0], project, root)
    assert sorted(p.name for p in docs.iterdir()) == ["notes.txt"]
    # extract §2a removes this skill's staged files beside the staging folder, and nothing of another skill.
    cleared = _run_clear(CLEAR_CALLS["extract.md"][0], project, root)
    assert len(cleared["removed"]) == 3 and len(cleared["absent"]) == 4
    assert sorted(p.name for p in stage.iterdir() if p.is_file()) == ["other.inventory.json"]
    # compile §1a leaves an empty staging folder with its references/.
    _run_clear(CLEAR_CALLS["compile.md"][0], project, root)
    assert [p.relative_to(stage / "demo").as_posix() for p in (stage / "demo").rglob("*")] == ["references"]
    # fetch-docs §5c removes the docs folder alone.
    _run_clear(CLEAR_CALLS["fetch-docs.md"][1], project, root)
    assert not docs.exists() and (out / "skf-skills" / "demo" / "SKILL.md").is_file()
    assert (stage / "other.inventory.json").is_file()


@pytest.mark.parametrize("fill", sorted(ROOT_FILLS))
def test_compile_reset_with_an_empty_skill_name_removes_nothing(tmp_path, fill):
    """An empty `{skill-name}` (a shell variable set in an earlier call) leaves compile.md §1a naming `.skf-stage/`
    and `.skf-stage//references`: the helper refuses the call, and no other skill's staged files go."""
    stage = tmp_path / "project" / "_bmad-output" / ".skf-stage"
    staged = ["demo/SKILL.md", "demo.inventory.json", "other/SKILL.md", "other.inventory.json"]
    for rel in staged:
        (stage / rel).parent.mkdir(parents=True, exist_ok=True)
        (stage / rel).write_text("x", encoding="utf-8")
    proc = _clear_proc(CLEAR_CALLS["compile.md"][0], tmp_path / "project", ROOT_FILLS[fill](tmp_path / "project"),
                       **{"skill-name": ""})
    assert proc.returncode == 1 and json.loads(proc.stderr)["status"] == "refused", (proc.stdout, proc.stderr)
    assert all((stage / rel).is_file() for rel in staged) and not (stage / "references").exists()


def test_ferris_ends_a_headless_failure_on_its_result_line():
    """#1171 architecture-3 and enhancement-7: a `claude -p` caller reads the last line, so a failed headless code
    ends on the workflow's envelope line (or its halt reason), a headless chain on its pipeline summary, and only an
    interactive run, as On Activation step 4 resolved it, goes back to the menu."""
    text = _read(SRC / "skf-forger" / "SKILL.md")
    [bullet] = [line for line in text.splitlines()
                if line.startswith("- If a delegated workflow fails or is interrupted")]
    read = "read the `{headless_mode}` On Activation step 4 resolved, never the `true` Pipeline Mode step 3 forces"
    interactive = ("When it is false, acknowledge the failure, summarize what happened, and re-present the "
                   "capabilities menu.")
    headless = ("When it is true, a single code acknowledges the failure in one line, then displays the workflow's "
                "result envelope line (`SKF_<NAME>_RESULT_JSON: ...`) verbatim as the very last line, or its halt "
                "reason when it printed none; a chain ends on its pipeline summary (`references/pipeline-mode.md` "
                "step 6). Show no menu and print nothing after either.")
    for token in (read, interactive, headless):
        assert token in bullet, token
    assert bullet.index(read) < bullet.index(interactive) < bullet.index(headless)
    # The menu appears in the interactive branch alone.
    assert bullet.count("menu") == 2 and "re-present the capabilities menu" not in bullet.split(interactive, 1)[1]
    # Step 4 is the value read; the chain's forced true lives in pipeline-mode.md step 3, step 6 its summary.
    assert "4. **Resolve `{headless_mode}`**" in text
    procedure = _read(SRC / "skf-forger" / "references" / "pipeline-mode.md")
    assert "3. **Force `{headless_mode}` = true**" in procedure and "6. **Pipeline summary.**" in procedure


def test_no_src_file_recommends_a_background_run():
    found = []
    for path in sorted(SRC.rglob("*")):
        if not path.is_file() or path.suffix not in SCANNED:
            continue
        for n, paragraph in _paragraphs(_read(path)):
            found += [f"{path.relative_to(REPO).as_posix()}:{n}: {why}" for why in _background_findings(paragraph)]
    assert found == []


@pytest.mark.parametrize("text", [
    "Use the Agent tool with `run_in_background: true`.",
    "Dispatch a background subagent per file.",
    "Dispatch a background sub-agent per file.",
    "Launch the reader subagent in the background and go on.",
    "Run `ccc index` in the foreground, or in the background, polling until it exits.",
    "Run `ccc index`\nin the background.",
    "Start the indexer as a background process.",
    "Two background jobs do the work.",
    "A background task does the work.",
    "The scan is backgrounded.",
    "Run it under nohup.",
    "Agent calls, or `run_in_background`, run them.",
    "Agent calls (`run_in_background`\nis never set).",
    # #1037: leaving the flag out runs the subagent in the background, so each wording that only leaves it out fails
    "Several calls in one message, never with `run_in_background`.",
    "Agent calls, never `run_in_background`.",
    "Run every subagent in the foreground (parallel ones as several calls in one message, never\nwith "
    "`run_in_background`).",
    "Leave `run_in_background` out of each Agent call.",
    "Pass `run_in_background: true` on every Agent call.",
    # ... and so does each wording that names the false setting only to negate or drop it
    "Agent calls, never with `run_in_background: false`.",
    "In an interactive run, a subagent may run without `run_in_background: false`.",
    "Leave `run_in_background: false` out of each Agent call.",
    "Do not pass `run_in_background: false`.",
    "On every Agent call `run_in_background: false` is left out.",
    # the flag's default is allowed only as the reason right after the instruction that passes it false
    "Claude Code runs a subagent in the background.",
    "Run every subagent in the foreground, passing `run_in_background: false` on every Agent call (Claude Code runs "
    "a subagent in the background when the flag is left out).",
    "Run every subagent in the foreground (Claude Code runs a subagent in the background when the flag is left out).",
    # the interactive allowance needs its headless half: without it, a background index is a background run
    "In an interactive run, an index that can outlast that timeout may run in the background instead.",
    "In an interactive run, a subagent may run in the background instead, the step waiting for it to exit.",
])
def test_the_background_scan_catches_each_form(text):
    [(_, paragraph)] = list(_paragraphs(text))
    assert _background_findings(paragraph), text


@pytest.mark.parametrize("text", [
    FOREGROUND_RULE,
    "Agent calls: pass `run_in_background: false` where the tool offers it (Claude Code runs a\nsubagent in the "
    "background when the flag is left out), parallel ones in one message.",
    "Several Agent calls in one message, each with `run_in_background: false` where offered.",
    "Agent tool with `run_in_background: false` where offered, sequential per unit.",
    "Run the call in the foreground with the shell's longest timeout.",
    f"Run the call in the foreground with the shell's longest timeout ({INTERACTIVE_INDEX}); a call the shell stops "
    "at that timeout goes on.",
])
def test_the_background_scan_passes_the_foreground_forms(text):
    [(_, paragraph)] = list(_paragraphs(text))
    assert _background_findings(paragraph) == [], text


@pytest.mark.parametrize("rel", sorted(FORMER_BACKGROUND_SITES))
def test_the_former_background_sites_keep_the_work_in_the_foreground(rel):
    text = " ".join(_read(SRC / rel).split())
    for token in FORMER_BACKGROUND_SITES[rel]:
        assert token in text, f"{rel}: {token}"
    assert "wall-clock timeout" not in text, rel


@pytest.mark.parametrize("skill", SKILLS)
def test_every_headless_contract_says_a_run_with_no_line_has_no_result(skill):
    rel = HEADLESS_CONTRACTS[skill]
    text = " ".join(_read(SRC / skill / rel).split())
    assert NO_RESULT in text, f"{skill}/{rel}"
    if rel == "SKILL.md":
        [row] = [line for line in _read(SRC / skill / rel).splitlines() if line.startswith("| **Headless** |")]
        assert NO_RESULT in row, f"{skill}: the reading rule belongs in the Headless row"


@pytest.mark.parametrize("skill", sorted(BATCH_CONTRACTS))
def test_batch_contracts_say_a_batch_with_no_summary_has_no_result(skill):
    """#889: a batch cut off before `summarize` leaves another batch's -latest summary in place."""
    row_copy, latest, phases, no_event, next_step = BATCH_CONTRACTS[skill]
    # a printed event wins over a halt line after it (Create Skill §4 halts on a summarize a compaction repeated)
    after = "A printed `batch_summary` event stays the batch's result even if a halt line follows it"
    # a batch refused with no halt line (Quick Skill's uv check, no emitter) is not called cut off alone
    halt = (f"a halt line of its own {phases} says why it stopped, and with no halt line it was cut off or could not "
            "print its halt line")
    rule = (BATCH_NO_RESULT, "`batch_summary` event and the summary file its `summary_path` names",
            f"that copy {BATCH_ANOTHER}", after, halt, "A target it printed a `done` or `fail` event for ended as "
            "that event says", "a target with a `start` event and no end event has no result", *no_event)
    [row] = [line for line in _read(SRC / skill / HEADLESS_CONTRACTS[skill]).splitlines()
             if line.startswith("| **Headless** |")]
    assert NO_RESULT in row, f"{skill}: the run's own rule stays in the Headless row"
    for token in (*rule, f"never {row_copy} in its place"):
        assert token in row, f"{skill} Headless row: {token}"
    paragraphs = [p for _, p in _paragraphs(_read(SRC / skill / "references" / "batch-mode.md"))
                  if p.startswith("**Reading a batch.**")]
    # the event comes before the health check, so it is never a `claude -p` run's final message
    stream = ("The event comes before the health check, so a caller reads it from the session's output stream "
              "(`claude -p --output-format stream-json`) or transcript, not from the final message")
    if skill == "skf-quick-skill":
        # #1173: Quick Skill's batch-mode.md keeps only what the batch does; its caller reads the Headless row
        # and the docs paragraph below
        assert paragraphs == [], f"{skill}: the reading rules are the caller's, not batch-mode.md's"
        reading = ""
    else:
        [reading] = paragraphs
        for token in (*rule, f"never {latest} in its place", stream, *next_step):
            assert token in reading, f"{skill} batch-mode.md: {token}"
        # a null path: the per-batch file was not written, so the event and the batch file; a set path with the
        # warning: only the copy failed, and the named file still stands
        assert ("When the event's `summary_path` is null, the per-batch file was not written (its "
                "`summary_write_failed` warning says why): the event and `{batch_dir}/batch.jsonl`") in reading, skill
        assert ("A `summary_write_failed` warning beside a set `summary_path` means only the `-latest` copy failed: "
                "the file it names is still the batch's result") in reading, skill
        assert reading.count(f"never {latest}") == 2, f"{skill}: the null summary_path clause names the copy too"
    assert "an earlier one" not in row + reading, f"{skill}: the copy may be a later or concurrent batch's too"
    [docs] = [p for _, p in _paragraphs(_read(REPO / "docs" / "workflows.md"))
              if p.startswith("**Reading the result lines.**")]
    for token in (BATCH_NO_RESULT, "`quick-skill-batch-latest.json` or `create-skill-batch-latest.json`: each "
                  f"{BATCH_ANOTHER}", "(the event plus the batch run folder's `batch.jsonl` when `summary_path` is "
                  "null)", stream, after, "a halt line of its own (phase `batch-mode`, or `on-activation` for Quick "
                  "Skill and `on-activation:runtime` for Create Skill) says why it stopped, and with no halt line it "
                  "was cut off or could not print its halt line",
                  "a Quick Skill batch starts over from the first target, and a Create Skill batch run with the same "
                  "briefs goes on with the brief it was working on"):
        assert token in docs, f"docs/workflows.md: {token}"
    for text in (row, reading, docs):
        assert "\u2014" not in text and "\u2013" not in text, skill


@pytest.mark.parametrize("skill", sorted(BATCH_CONTRACTS))
def test_batch_contracts_list_the_batch_summary_among_their_outputs(skill):
    """#889: each Outputs row names the batch summary a --batch run writes (Quick Skill's names no file)."""
    [outputs] = [line for line in _read(SRC / skill / HEADLESS_CONTRACTS[skill]).splitlines()
                 if line.startswith("| **Outputs** |")]
    assert "under `--batch` the batch summary" in outputs, skill
    if skill == "skf-create-skill":
        assert ("; and under `--batch` the batch summary (`create-skill-batch-{YYYYMMDD-HHmmss}.json` and its "
                "`-latest.json` copy in `{skills_output_folder}/_batch/`) |") in outputs


def test_campaign_unattended_settles_only_the_dependency_gate():
    """#1143: [U]nattended and `campaign resume --unattended` let a run take only the
    skill loop's blocked-dependency default; the plan and Export gates still ask."""
    named = {(_rel("skf-campaign", path), heading) for path, heading, body, _ in _annotations("skf-campaign")
             if "campaign.unattended" in body}
    assert named == {("references/step-05-skill-loop.md", "### §4: Dependency Gate Check")}
    for rel, heading in (("references/step-02-strategy.md", "### §6: Plan Confirmation Gate"),
                         ("references/step-10-export.md", "### §4: Write-Gate HALT")):
        bodies = [body for path, h, body, _ in _annotations("skf-campaign") if _rel("skf-campaign", path) == rel
                  and h == heading]
        assert bodies, f"{rel}: {heading} holds no GATE annotation"
        assert not any("campaign.unattended" in body for body in bodies), rel
    flags = _read(SRC / "skf-campaign" / "SKILL.md").split("## On Activation", 1)[1].split("\n## ", 1)[0]
    assert re.search(r"^\s*\| `--unattended` \|", flags, re.MULTILINE)


# --------------------------------------------------------------------------
# #1149: Create Skill checks uv before anything runs through uv
# --------------------------------------------------------------------------

CS_RUNTIME_HALT = '**HARD HALT** (exit code 3, `halt_reason: "helper-missing"`, phase `on-activation:runtime`)'


def test_create_skill_checks_the_runtime_before_its_first_uv_run():
    """#1149 enhancement-5: On Activation binds the emitter (step 1), then checks `uv` (step 2) before the
    preflight's `uv run` (step 3) and the resolver's (step 5). A missing `uv` is a HARD HALT, exit 3
    `helper-missing` at phase `on-activation:runtime`, that ends the run under `--batch` too. Every Python call
    goes through `uv`, the emitter's included, so nothing calls `python3` and the halt displays its message
    alone, in every mode."""
    activation = _read(SRC / "skf-create-skill" / "SKILL.md").split("## On Activation", 1)[1].split("\n## ", 1)[0]
    parts = re.split(r"(?m)^(\d+)\. ", activation)
    steps = {int(parts[i]): parts[i + 1] for i in range(1, len(parts), 2)}
    assert sorted(steps) == [1, 2, 3, 4, 5, 6]
    for n, opener in ((1, "Resolve `{emitEnvelopeHelper}` \u2190"), (2, "**Check the runtime.**"),
                      (3, "**Load config.** Bind `{preflightHelper}` \u2190"), (4, "**Resolve `{headless_mode}`**"),
                      (5, "**Resolve workflow customization.**"), (6, "If `--batch` was given")):
        assert steps[n].startswith(opener), (n, steps[n][:60])
    flat = " ".join(activation.split())
    assert (flat.index("Resolve `{emitEnvelopeHelper}` \u2190") < flat.index("`command -v uv`")
            < flat.index('uv run "{preflightHelper}"') < flat.index("uv run {resolveCustomizationHelper}"))
    assert "python3" not in activation
    # no command is fenced before step 5's resolver call: the runtime check runs none, step 3 its preflight inline
    early = activation.split("\n5. ", 1)[0]
    assert "```" not in early
    config = " ".join(steps[3].split())
    assert ('**HARD HALT** (exit code 3, `halt_reason: "helper-missing"`, phase `on-activation:config`) before any '
            'write: "SKF cannot load its config: {its `error`, else its first stderr line, else: SKF is not set up in '
            'this project, so ask the bmad skill to run `bmad setup skf`}"') in config
    runtime = " ".join(steps[2].split())
    assert CS_RUNTIME_HALT in runtime
    assert runtime.startswith("**Check the runtime.** Every helper, the customization resolver, every envelope and "
                              "every Python snippet a stage runs go through `uv run`, so confirm that `uv` is on "
                              "`$PATH` (`command -v uv`).")
    codes = json.loads(_read(SRC / "bmod-skf" / "scripts" / "schemas" / "skf-create-skill-result-envelope.v1.json"))
    assert codes["$defs"]["skf-envelope"]["const"]["exit_codes"]["helper-missing"] == 3
    # the schema's phase list names the new phase for a pipeline author
    assert ("generate-artifacts, on-activation:runtime when On Activation's runtime check finds no uv, or batch-mode "
            "for a --batch run") in codes["properties"]["phase"]["description"]
    for token in ('"**Create Skill needs `uv`, which is not on your PATH.** Install it from '
                  '<https://docs.astral.sh/uv/getting-started/installation/>, then re-run."',
                  "Nothing is written, and the halt ends the run, under `--batch` too.",
                  "The emitter runs through `uv` as well, so this halt displays its message alone, in every mode."):
        assert token in runtime, token
    # the contract reads the halt and its exit code
    contract = _read(SRC / "skf-create-skill" / "references" / "invocation-contract.md")
    [exit_row] = [line for line in contract.splitlines() if line.startswith("| **Exit codes** |")]
    assert ("3 (no `uv`, forge config, source, helper or documentation; a run with no `uv` prints no halt line)"
            in exit_row)
    # no stage calls Python but through uv: the by-hand recipes, validate and generate-artifacts included
    for md in sorted((SRC / "skf-create-skill").rglob("*.md")):
        assert not re.search(r"(?<!uv run )\bpython3? ", _read(md)), md.name
