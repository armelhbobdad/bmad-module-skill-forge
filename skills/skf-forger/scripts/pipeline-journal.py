#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""The forger's pipeline journal: a chain's state on disk, and its resume.

Pipeline Mode (references/pipeline-mode.md) keeps a chain's state in a
journal rather than only in the conversation, so a closed session, a killed
terminal or a compacted context loses nothing, and a later activation picks
the chain up at the step it stopped on, with the plan the first parse
produced: its alias, bracket values and arguments. Re-parsing only the codes
still pending dropped the alias (forge-auto's TS[min:90] fell back to the
default threshold) and warned about prerequisites the chain had already run.
Which step a chain stopped on, what a gate's decision records, what a halt
offers, and the pipeline result's name and shape each have one correct
answer, so they run here, not in the prompt.

The journal is `pipeline-journal.json` in the run's own folder,
`<run-root>/skf-forger-<run_id>/`, under the run root every SKF workflow
keeps its run state in (`{project-root}/_bmad-output/.skf-run`). `run_id` is
the UTC time the chain started and a random suffix, so the folder names sort
by start time. `skills/bmod-skf/scripts/shared/references/pipeline-contracts.md` (Pipeline State)
describes its fields. Each step entry keeps one shape, in the journal and in
the pipeline result alike:

  {"code": "TS", "min": 90, "mode": null, "target": null, "flags": [],
   "status": "pending" | "completed" | "skipped" | "halted", "reason": null}

Subcommands:

  start    Read the whole invocation on stdin, or in the UTF-8 file that
           --input-file names: the forger passes a file, so no word of the
           invocation is typed into a command. step and finish take the
           option too, for the text they read on stdin. Parse it with
           parse-pipeline.py (beside this script), and create the run folder
           and its journal: every step pending, the alias, the first
           workflow's args, and the session policy --sessions names
           (Sessions, below). Prints the `steps`, each with its `skill` and
           `description`, the `sessions` policy, and the `next` entry to run
           (below). With `--repair=gaps` it also prints the repair loop's
           opening `repair_line` (Repair loop, below).
  step     Record the step the chain just finished: the first pending step,
           whose code must be --code. --envelope reads the envelope line the
           workflow printed on stdin, as pipeline-gate.py reads a result: the
           last line of the code's own envelope (ENVELOPES) wins, but every
           line of a CS (BATCHED), which prints one per brief of a `--batch`
           run, counts: the step completes only when every brief did, else it
           halts with the first halted brief's reason, and it hands on each
           brief's skill. When a CS handed on several, a TS that comes next
           and whose bracket names no skill becomes one TS step for each, in
           their order, here and at a `reopen`. A byte-order mark is dropped;
           an empty stdin halts the step `no-result`, only other workflows' lines `wrong-result`, and text
           it cannot read `result-unreadable`. After AN, TS, AS or VS it runs
           pipeline-gate.py's rules in process, with the next plan code and
           AN's plan `min`, and records the decision as --gate does. After
           AS it also hands the gate --forge-data-folder,
           --skills-output-folder, --sidecar and the skill AS audited (its
           bracket, else the journal's skill), so a CLEAN audit of a skill
           that is current skips `US TS EX`.
           After any other workflow it reads the line's `status` (SF's
           `skf_setup.status`, US's `skf_update.status`): a status
           COMPLETED_STATUSES lists completes the step, one HALT_REASONS
           names halts with its reason (CS `partial`: `zero-exports`, EX
           `dry-run`: `dry-run`), and any other status halts with the
           envelope's `halt_reason`, else the status and `: <error.reason>`
           when the envelope names one (no status: `no-status`). Whatever
           the step's status it records the value HANDED_ON_FIELDS finds for
           the code's HANDED_ON name, which wins over a --set one, and the
           line's `result_path` and `report_path` as outputs; a completed
           step whose line names no such value halts `handoff-missing`.
           Each of the line's `warnings` joins the journal's, once, led by
           the step's code and the skill it worked on (`AS[hono]: ...`): the
           one the line names, else what the step's bracket holds (for AN,
           BS, QS, RA and VS the source or document it was given), else, for
           TS, EX, US and AS, the journal's skill; the code alone when there
           is none of these. A
           character UTF-8 cannot hold is kept as its escape (`\\udce9`).
           They decide nothing.
           --gate reads the JSON pipeline-gate.py printed on stdin:
           `continue` records the step `completed`, `skip` also records
           `skipped`, with the gate's reason, each step it passes over, and
           `halt` records the step `halted` with the gate's reason (the
           journal is then `halted`). A skip names one code or several
           (`US TS EX`): the step right after this one must be its first
           (else `skip-mismatch`, and nothing is recorded); from that step
           on, the steps are matched to the skip's codes in their order,
           each code once, so a step is passed over while its code is the
           next one the skip names and its bracket is empty or names the
           gated step's skill (its bracket, else the journal's skill), and
           the first step that is not ends the pass (`AS[x] US EX TS` passes
           over US alone, `AS[x] US TS EX TS[y]` goes on with `TS[y]`,
           `AS[x] US TS[y] EX[y]` passes over US alone, and
           `AS[x] US[y] TS EX` over nothing). The gate's
           `handoff` is recorded too, on a halt as well: AS's `target_ref`
           when upstream moved, which a value given with --set does not
           replace. --status records a step with
           no envelope line to read: `completed`, or `halted` with --reason
           (`-` reads it on stdin; --gate and --envelope read stdin, so
           `--reason -` with them is a usage error).
           --set records a value the step hands the next, by its Data Flow
           name (a name given twice in one call holds a list): a CS, QS, SS
           or US that --gate or --status records completed must hand on
           `skill_name`, an AN or BS `brief_path`, an RA
           `architecture_doc_path`. A US that repairs a failed test whose
           bracket names another skill than the chain's own hands on none,
           so each later step keeps the skill it had before the test
           failed. --output records a result or report
           path the step's envelope names. Prints the step it `recorded`,
           the steps a gate `skipped` (a list, empty when none), the `gate`
           decision it recorded (null for a code with no gate), the
           `next` entry, null after a halt or the last step, and the session
           `boundary` the step reached (Sessions, below): null, `handoff`
           with the `handoff` the journal recorded, `offer` or `advice`. In a
           chain with a repair loop it also prints the loop's `repair_line`,
           null when the loop has nothing to say.
           When the step to come is a US and its skill is a stack in the two
           folders, that US is recorded `halted` in the same write, `next` is
           null, and the offer is `rebuild-stack` (Next action, below).
  finish   Write the pipeline result from the journal to --result-dir:
           `pipeline-result-<YYYYMMDD-HHmmss>.json` (UTC; -2, -3 ... when a
           run already took that second's name), then its copy
           `pipeline-result-latest.json`, and print the next action the
           stop leaves (below). The run folder is deleted when nothing is
           left to resume (every step completed or skipped, or a halt no
           resume fixes) and kept otherwise. A --halt-reason with no halted
           step halts the first pending one; `--halt-reason -` reads the
           reason on stdin, and an empty one counts as no --halt-reason.
           A journal that cannot be saved
           or read still gets its result, with a warning, unless its run
           already has one. Without --journal it records a chain that
           stopped before its journal started (at its parse, or a `start`
           that failed): --halt-reason and no step.
  resume   The offer a new activation makes, from the newest journal under
           --run-root, and from every parked chain (Which chain, below). No
           offer when no journal is left, when a later chain recorded a
           result with a step in it (any record in --result-dir, the per-run
           ones included), when the journal's skill was tested
           (--forge-data-folder) or exported (--skills-output-folder) after
           the journal's last write, or when its halt has nothing to resume.
           --run-id offers the chain of that run alone. An offer also prints
           the journal's `started_at` and `updated_at` (its last write): a
           chain the journal still records `running` (an `interrupted`
           offer) may still run in another session. The offer of a parked
           chain with a repair loop also prints its `handoff` (Sessions,
           below), for a session whose context compacted before it ended.
  reopen   Apply the offer the user accepted: the halted step is pending
           again (after AS CRITICAL the audit counts as done), a repair that
           is a workflow of its own joins the plan right before the step it
           repairs, and the first step to run takes the journal's skill as
           its target when it takes a skill and names none (not after a
           session boundary, whose handed-on values stand, nor in a chain that
           made several skills, which goes on with all of them). The journal
           runs again, under the session policy --sessions names for this session.
           Before a US on a stack skill the chain stops again, as in `step`:
           `run` is empty and `next` null. After `rebuild-stack` it refuses
           (`not-built-again`) until the stack has another build than the one
           the chain stopped on (_built_again), and the later steps with no bracket go on with the
           stack only when a US was passed over or the chain had no other skill.
           Prints the steps still to `run`, each with its `skill` and
           `description`, the `sessions` policy, and the `next` entry, the
           first of them. --newest warns of the chains left parked (Which
           chain, below).
  handoff  Park a running chain at a session boundary the user accepted
           (an `offer` boundary): the journal is `handoff` until a new
           session reopens it. Prints the `handoff` (Sessions, below).
  discard  Delete a stopped chain's run folder, so its offer is made no more.

Sessions. A chain runs under one of four session policies, which `start`
and `reopen` take with --sessions (default `single`) and the journal keeps
as `sessions`:

  single   every step in the session that started it: the chaining of
           SKF 14.0 and before
  split    one step per session: after each step that leaves a next one,
           `step` parks the journal (`status` `handoff`) and reports the
           boundary `handoff`, so the session ends and a new one resumes
           the chain from the journal, with no context carried over
  advice   the steps run in one session, and after a CS whose next step
           is TS, `step` reports the boundary `advice`: the session says
           why a fresh session helps and how to get one next time, then
           goes on without waiting, so the chain never stops there
  offer    the steps run in one session, but after a CS whose next step
           is TS, `step` reports the boundary `offer`: the session asks
           whether to go on in a fresh session (`handoff`) or here

An invocation that carries `--split-sessions` runs `split` whatever
--sessions names, at `start` and at every `reopen` (the journal keeps
`split`); one that carries `--one-session` runs `single` the same way
(the journal keeps `one_session`), and `--one-session` wins when both are
given. So a chain runs `split` only when its invocation asked for it: the
forger passes `single` for a headless session, and for an interactive one
`advice`, or `offer` when the user opted in to the question
(`offer_fresh_session: true` in preferences.yaml).
Each boundary a chain crossed is in the journal's `handoffs`: the step it
parked at (`index`, `code`) and when (`at`). The `handoff` a parked chain
prints holds the `prompt` that resumes it in a new session, which names its
run (`/skf-forger resume <run_id> --headless` under `split`,
`/skf-forger resume <run_id>` otherwise), where it resumes (`resume_at`),
the codes still to run (`remaining`), and `line`: one
`SKF_PIPELINE_HANDOFF_JSON: {...}` line, the last line a parked session
displays, for a caller to run the `prompt` in a new session.

Two words. A step *hands on* a value to the next workflow (HANDED_ON, the
journal's `data`), and a chain *parks* at a session boundary until a new
session reopens it. Skill Forge 14.1.0 released both under the name
`handoff`, and each released name stays: for the value, the gate's `handoff`
and the halt reason `handoff-missing`; for the parked chain, the journal's
status `handoff` (PARKED) and its `handoffs`, the `handoff` boundary, kind,
subcommand and object, and the line. A new name uses one of the two words.

Which chain. Any number of chains can wait parked at once, so `resume`
reads them all, not the newest journal alone. Newest means started last, as
its run id says, whichever chain stopped last:

  --run-id <id>       the chain of that run, whatever it stopped on and
                      whatever ran since: the caller named it
  one chain offered   the newest journal's chain, else the newest parked
                      one: an `offer`, whose `parked` lists each other chain
                      that waits parked (empty when none does). An older
                      chain that halted or was cut off is in no list: only
                      its run id resumes it
  several parked      `choose`: no chain is picked. `chains` lists each one
                      a run id resumes, newest first (the newest journal's
                      own offer included, parked or not), and `user_action`
                      asks for the run id of one, saying how each stopped
                      (an `interrupted` one may still run in another
                      session: its last write). A headless pick, with no
                      one to ask, takes the first, the newest, as 14.1.0 did

Another chain's result never drops a parked chain's offer. Once a new
session reopened it, only a result recorded after its journal's last write
does. A later test or export of the parked chain's own skill still drops its
offer, but an export the day it parked counts for nothing, since the
manifest's time moves with any skill's export; --run-id resumes it all the
same. Each entry of `parked` and `chains` holds the chain's `run_id`,
`journal`, `invocation`, `skill_name`, `offer`, `kind`, `route`,
`user_action`, `halted_on`, `resume_at`, `updated_at` and the `prompt` that
resumes it. Where a chain made several skills, an offer's `skill_name` is the
one the step it picks up at works on, and the first where that step takes no
skill, as VS does. An offer to build a stack again names the stack.

A headless pick that named no run id passes --newest to `reopen`. When other
chains wait parked, the call then leaves one warning, `resume_took_newest`,
that names the chain taken and each chain parked at that time with its
`prompt`. It prints the warning in its `warnings` and keeps it in the
journal's, which `finish` copies into the pipeline result's `warnings` with
the warnings of the steps; each --newest call sets that entry anew, and leaves
any other in place.

Only text of a run id's shape is read as one: --run-id refuses any other, and
a journal whose `run_id` has another shape does not read, so no printed
`prompt` carries other text.

Repair loop. A chain whose invocation carries `--repair=gaps` keeps a
`repair` object in its journal, and no other chain has the key: the loop's
state as repair-loop.py (beside this script) returns it, and once the loop is
over the `line` that says why. That script decides and this one writes, both
in the write that records the step, so a session that ends here loses nothing:

  after TS   `repair`: the halt goes to `history`, as a repair `reopen`
             applies does, a US step joins the plan right before TS, with
             `--from-test-report --only=<run id>:<ids>` as its `flags` (no
             path: the pipeline result shows them; the run id of the test, so
             Update Skill refuses the ids once another test has run), and TS
             is pending again, with
             `--no-health-check`, since the first test ran it. `recorded`
             still shows the test that failed. Any other answer leaves what
             the gate recorded.
  after US   `stop`: TS halts with the last test's verdict and does not run.
             Any other answer leaves what the envelope recorded.

`finish` adds the `line` to the pipeline result's `warnings`, and the
fix-by-hand offer quotes it in its `user_action`. In a chain that made several
skills it leaves out the line of an earlier one when a test did not pass.

An open loop goes on where it was when `reopen` picks the chain up. One that
is over and has a test ahead starts anew only after an offer with a
`user_action`, since a person then went on: the old object goes into the
`history` row, as `loop`. After any other offer the same loop goes on and its
repairs still count, the one `reopen` adds included, so a script that resumes
the chain again and again gets no more than MAX_REPAIRS.

`resume` and `reopen` drop a repair not run yet when the skill's newest
finished test is not the one it came from (_drop_replaced), and say so in
`repair_line`. The repair still counts when the package is no longer the one
its test read, or cannot be compared with it: it may have run, in a session
that ended before `step` recorded it. Its round then holds no `todo`, since
nobody recorded what it edited, and the next repair may take those gaps. `step`
refuses, with `retry`, the TS line of a test the chain has recorded already,
whatever became of its loop: `outputs` holds the report of each. A chain that
made several skills repairs none: its first FAIL takes the `repair` object away
and leaves a warning.

The next entry. `start`, `step` and `reopen` print the plan entry to run
next as `next`: its `index`, the step's fields, its code's `skill` and
`description` (parse-pipeline.py's SKILLS), and the `inputs` its workflow
runs with (resolve_inputs, from DATA_FLOW). Only the printed entry carries
these: the journal keeps the step shape above.

  {"index": 3, "code": "TS", "min": 90, "mode": null, "target": null,
   "flags": [], "status": "pending", "reason": null, "skill": "skf-test-skill",
   "description": "Cognitive completeness verification: quality gate before export",
   "inputs": {"skill_name": "hono", "threshold": 90}}

`inputs` holds the entry's bracket `target`; else each input DATA_FLOW
gives its code, from the run's `data` (several briefs reach CS as one
`batch` list), the journal's skill for `skill_name`, or the target of the
VS before it for RA's `architecture_doc_path`; else, for the plan's first
workflow, the parse's `args`. Then `target_ref` (US), `pin` (the first
workflow), `threshold` (TS's `min`), `auto` (mode `auto`) and `flags`,
each only when it has a value. A US with `--from-test-report` gets no
`target_ref`: it repairs the skill at the commit it is pinned to.

Next action. A chain interrupted mid-step (its journal still `running`),
or halted for a reason REPAIRS does not list, gets the offer `resume` at
the step it stopped on. A halt REPAIRS lists (a quality verdict, a skill
with no exports, or a step that named no value to hand on, which running
it again does not change) gets a `repair`, which the user makes first
unless it is a workflow of its own (USER_ACTIONS). So does a halt that
leads to US on a stack skill, which Update Skill refuses; its `user_action`
is null, and nothing is left to ask, once the stack was built again. A TS
FAIL in a chain that made several skills, in a journal of an earlier version
that does not say which one failed, gets the offer `resume`: each is tested
again. Where such a version wrote the first skill's name into the TS or EX it
picked up at, `reopen` takes it out again, and a test of each skill that TS left
out comes next. Where a chain made several, the route names the skill of each
step that has a bracket:

  halted on  reason                        repair                   picks up at
  TS         FAIL                          update-from-test-report  TS, after
                                           (US <skill> --from-test-report)
  TS         FAIL, once the repair loop
             ended with `stop` (ROUTES in
             repair-loop.py)               fix-by-hand              TS
  TS         INCONCLUSIVE                  add-evidence             TS
  TS         pass-with-drift,
             workspace-drift               retest-at-pinned-commit  TS
  AS         CRITICAL                      review-drift-report      the step
                                                                    after AS
  for a stack skill (run SS <skill>):
  AS         CRITICAL with its US next,
             no-baseline                   rebuild-stack            the step after
                                                                    AS and its US
  US         any reason, or before it runs rebuild-stack            the step
                                                                    after US, and
                                                                    after each US on
                                                                    it that follows
  TS         FAIL, unless fix-by-hand      rebuild-stack            TS
  VS         zero-coverage                 create-missing-skills    VS
  CS         zero-exports                  fix-brief-scope          CS
  AN         no-skillable-units,
             units-below-min, skipped      new-target               no resume
  AN         redirect                      update-existing-skill    no resume
  CS, QS,    handoff-missing               start-rest-by-hand       no resume
  SS, US,
  AN, BS, RA

A chain parked at a session boundary (its journal `handoff`) gets the offer
`resume` of kind `handoff` at the step it parked at.

`finish` and `resume` print it in one shape: `offer` (`resume`, `repair`,
or null when nothing is left to resume), `kind` (`interrupted`, `handoff`,
`error` or `quality`), `repair`, `user_action` (what the user does first, or null),
`route` (the next action in one line, such as `US hono --from-test-report,
then TS EX at the recorded threshold of 90`), `halted_on`, `resume_at` and
`threshold` (the TS `min` the rest of the plan carries). Every value is
null for a chain that nothing stopped. `resume` adds the journal's
`started_at` and `updated_at` beside these keys; `finish` does not.

The journal's skill is the stack its `rebuild` names, else the
`skill_name` a step handed on, else the alias argument of
that name (`forge`, `maintain`), else the bracket name of a TS, EX, US or AS
step. It counts as tested after the journal when one of its
`skf-test-skill-result-latest.json` records (flat, or in a version folder)
started later than the journal's `updated_at`: the UTC time that leads its
`runId`, which the run took from the clock, or its `timestamp` when it has
no run id. It counts as exported after it when its export manifest entry
records a later `last_exported` day, or that same day with the manifest's
`updated_at` later (the chain's own EX excepted). The manifest dates an
export by its day only, and any skill's export moves its `updated_at`, so
a same-day export of another skill after the journal counts too. A chain
that made several skills counts as tested or exported when each of them does.

Shared formats. The run id is skf-run-lock.py's (`new_run_id`), and the
per-run record's name with its -2, -3 suffix is the shared emitter's
(skf-emit-result-envelope.py `_claim_result_path`). This script ships with
the forger and loads no shared script, so it keeps its own copy of both;
tests/skf-forger/test_pipeline_journal.py checks that they name the same files for
the same clock.

CLI usage (from the skf-forger skill root):
  uv run scripts/pipeline-journal.py start --run-root <dir> [--sessions single|split|offer|advice] \\
      --input-file <file>    # the invocation, as the forger writes it with a file write
  uv run scripts/pipeline-journal.py step --journal <file> --code CS --envelope <<'SKF_RESULT'
  SKF_CREATE_SKILL_RESULT_JSON: {"status": "success", "summary": {"skill_name": "hono"}, ...}
  SKF_RESULT
  uv run scripts/pipeline-journal.py step --journal <file> --code AS --forge-data-folder <dir> \\
      --skills-output-folder <dir> --sidecar <dir> --envelope <<'SKF_RESULT'
  SKF_AUDIT_RESULT_JSON: {"status": "success", "drift_score": "CLEAN", ...}
  SKF_RESULT
  uv run scripts/pipeline-journal.py step --journal <file> --code SF --status halted --reason - \\
      --input-file <file>    # the line SF displayed
  uv run scripts/pipeline-journal.py step --journal <file> --code CS \\
      --status completed --set skill_name=hono
  uv run scripts/pipeline-journal.py step --journal <file> --code TS --gate <<'SKF_GATE'
  {"code": "TS", "decision": "halt", "reason": "FAIL", "skip": null, "message": "..."}
  SKF_GATE
  uv run scripts/pipeline-journal.py finish --journal <file> --result-dir <dir> --halt-reason - \\
      --input-file <file>    # the reason the chain stopped with, or nothing
  uv run scripts/pipeline-journal.py finish --result-dir <dir> --halt-reason <reason>
  uv run scripts/pipeline-journal.py resume --run-root <dir> --result-dir <dir> \\
      [--forge-data-folder <dir>] [--skills-output-folder <dir>] [--run-id <run_id>]
  uv run scripts/pipeline-journal.py reopen --journal <file> [--sessions single|split|offer|advice] \\
      [--forge-data-folder <dir>] [--skills-output-folder <dir>] [--newest]
  uv run scripts/pipeline-journal.py handoff --journal <file>
  uv run scripts/pipeline-journal.py discard --journal <file>

Output (stdout): one JSON object. `status` is `ok` (start, step, finish,
reopen, handoff, discard), `offer`, `choose` or `none` (resume), or `error`,
with `error` naming the problem, `message` saying it in one line, and
`retry` true when the call itself lacked what the message names (a value to
hand on, a reason, the gate's decision): the same call with it goes through.

Exit codes:
  0  done: read `status`
  1  error: the journal or a folder cannot be read or written, the
     invocation does not parse to a runnable plan, a step out of order or
     without the value it hands on, a gate decision that does not fit the
     step, a gate that cannot load or run (`gate-missing`), a repair loop
     that cannot load (`repair-loop-missing`), a halt with no reason,
     nothing to resume
  2  usage error (argparse: usage on stderr, no JSON)
"""

from __future__ import annotations

import argparse
import functools
import hashlib
import importlib.util
import json
import os
import re
import secrets
import shutil
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

# Shipped scripts are consumer files, not a place for interpreter caches.
sys.dont_write_bytecode = True

PARSER = Path(__file__).resolve().parent / "parse-pipeline.py"
GATE = Path(__file__).resolve().parent / "pipeline-gate.py"
REPAIR_LOOP = Path(__file__).resolve().parent / "repair-loop.py"
# The script Update Skill finds its report with, in the record beside this skill's folder (forge-status.py's
# SHARED_INVENTORY).
FINDER = Path(__file__).resolve().parent.parent.parent / "bmod-skf" / "scripts" / "skf-find-test-report.py"

JOURNAL = "pipeline-journal.json"
RUN_PREFIX = "skf-forger-"
RESULT_STEM = "pipeline-result"
TEST_RESULT = "skf-test-skill-result-latest.json"
EXPORT_MANIFEST = ".export-manifest.json"
JOURNAL_VERSION = 1

STEP_STATUSES = ("pending", "completed", "skipped", "halted")
TOOK_NEWEST = "resume_took_newest"  # what the warning of a headless pick that named no run id starts with
PARKED = "handoff"  # the journal status, and the offer's kind, of a chain parked at a session boundary
# How a chain spreads over sessions (SESSION_POLICIES below); `start` and `reopen` take one with --sessions.
SESSION_POLICIES = ("single", "split", "offer", "advice")
STATUS_CHOICES = ("completed", "halted")  # what `step --status` records; a skip comes from a gate
DECISIONS = ("continue", "skip", "halt")  # pipeline-gate.py's `decision`

RUN_ID_FORMAT = "%Y%m%dT%H%M%SZ"
TIME_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
FILE_STAMP_FORMAT = "%Y%m%d-%H%M%S"
_RUN_ID_RE = re.compile(r"^\d{8}T\d{6}Z-[0-9a-f]{8}$", re.ASCII)
_RUN_TIME_RE = re.compile(r"^(\d{8}T\d{6}Z)")
_FILE_STAMP_RE = re.compile(r"^\d{8}-\d{6}$")
_NAME_RE = re.compile(r"^[a-z][a-z0-9_]*$")

# The codes pipeline-gate.py decides for: their step records the gate's
# decision (--envelope runs the gate, --gate reads what it printed), not a
# status given by hand.
GATED = frozenset({"AN", "TS", "AS", "VS"})
# The value a completed step hands the next workflow, by its Data Flow name
# in pipeline-contracts.md. A resumed chain passes it on, and the offer's
# later-test and later-export checks look the skill up by it.
HANDED_ON = {"AN": "brief_path", "BS": "brief_path", "CS": "skill_name", "QS": "skill_name", "US": "skill_name",
            "SS": "skill_name", "RA": "architecture_doc_path"}
# Where each code's envelope holds the value HANDED_ON names, as keys from the
# envelope's top: the code's schema in skills/bmod-skf/scripts/schemas/. AN's list
# records one brief as a string and several as a list, as --set records them.
HANDED_ON_FIELDS = {
    "AN": ("brief_paths",),
    "BS": ("brief_path",),
    "CS": ("summary", "skill_name"),
    "QS": ("summary", "skill_name"),
    "US": ("skf_update", "skill_name"),
    "SS": ("skill_name",),
    "RA": ("refined_path",),
}
# The envelope's top-level paths a step records as its outputs.
OUTPUT_FIELDS = ("result_path", "report_path")
# The envelope line each workflow prints in headless mode, by code: each
# schema's title in skills/bmod-skf/scripts/schemas/ (pipeline-gate.py's
# ENVELOPES for the gated codes).
ENVELOPES = {
    "SF": "SKF_SETUP_RESULT_JSON",
    "AN": "SKF_ANALYZE_RESULT_JSON",
    "BS": "SKF_BRIEF_RESULT_JSON",
    "CS": "SKF_CREATE_SKILL_RESULT_JSON",
    "QS": "SKF_QUICK_SKILL_RESULT_JSON",
    "SS": "SKF_STACK_RESULT_JSON",
    "US": "SKF_UPDATE_RESULT_JSON",
    "AS": "SKF_AUDIT_RESULT_JSON",
    "VS": "SKF_VERIFY_STACK_RESULT_JSON",
    "RA": "SKF_REFINE_ARCHITECTURE_RESULT_JSON",
    "TS": "SKF_TEST_RESULT_JSON",
    "EX": "SKF_EXPORT_RESULT_JSON",
    "RS": "SKF_RENAME_SKILL_RESULT_JSON",
    "DS": "SKF_DROP_SKILL_RESULT_JSON",
}
# The object an envelope holds its fields in, as SF's and US's schemas wrap
# them; every other envelope holds them at its top.
PAYLOADS = {"SF": "skf_setup", "US": "skf_update"}
# Where an envelope names the skill it worked on: a rename's old name comes
# before its new one.
SKILL_FIELDS = (("skill_name",), ("summary", "skill_name"), ("old_name",), ("new_name",), ("skill",))
# The `status` values that complete a step with no gate, by code: `success`,
# and the successful exits the US schema names. Mirrors the Circuit Breakers
# intro in pipeline-contracts.md.
COMPLETED_STATUSES = {
    "SF": ("success",),
    "BS": ("success",),
    "CS": ("success",),
    "QS": ("success",),
    "SS": ("success",),
    "US": ("success", "no-changes", "detect-only", "dry-run"),
    "RA": ("success",),
    "EX": ("success",),
    "RS": ("success",),
    "DS": ("success",),
}
# A status that halts with a reason of its own, keyed (code, status): the CS
# and EX rows of the Circuit Breakers table in pipeline-contracts.md. Any
# other status halts with the envelope's halt_reason, else the status.
HALT_REASONS = {("CS", "partial"): "zero-exports", ("EX", "dry-run"): "dry-run"}
# The codes whose step reads every envelope line of its own: CS takes several briefs as one `--batch` run
# (resolve_inputs) and prints one line per brief, so a brief that failed is never hidden behind a later one.
BATCHED = frozenset({"CS"})
# An envelope line, as pipeline-gate.py finds one.
_ENVELOPE_RE = re.compile(r"(SKF_[A-Z0-9_]+_RESULT_JSON):\s*(\{.*\})\s*$")
# What a workflow takes from the one before it, keyed (from, to): one key per
# row of the Data Flow table in pipeline-contracts.md, each value the inputs
# the receiving code takes. resolve_inputs reads it for the entry to run next.
DATA_FLOW = {
    ("AN", "BS"): ("brief_path",),
    ("AN", "CS"): ("brief_path",),
    ("BS", "CS"): ("brief_path",),
    ("CS", "TS"): ("skill_name",),
    ("CS", "EX"): ("skill_name",),
    ("TS", "EX"): ("skill_name",),
    ("QS", "TS"): ("skill_name",),
    ("QS", "EX"): ("skill_name",),
    ("AS", "US"): ("skill_name", "target_ref"),
    ("US", "TS"): ("skill_name",),
    ("VS", "RA"): ("architecture_doc_path",),
    ("RA", "SS"): ("architecture_doc_path",),
    ("SS", "TS"): ("skill_name",),
    ("SS", "EX"): ("skill_name",),
}

# A quality halt, keyed by the halted code and its reason (lower case, `-`
# for `_`): the repair the offer names, and where the chain picks up again
# ("same" re-runs the halted step, "next" the one after it, None: no resume).
# Mirrors the Repair Routes table in pipeline-contracts.md. Any other halt is
# an error the user fixes, and the chain re-runs the step that halted.
REPAIRS = {
    ("TS", "fail"): ("update-from-test-report", "same"),
    ("TS", "inconclusive"): ("add-evidence", "same"),
    ("TS", "pass-with-drift"): ("retest-at-pinned-commit", "same"),
    ("TS", "workspace-drift"): ("retest-at-pinned-commit", "same"),
    ("AS", "critical"): ("review-drift-report", "next"),
    ("VS", "zero-coverage"): ("create-missing-skills", "same"),
    ("CS", "zero-exports"): ("fix-brief-scope", "same"),
    ("AN", "no-skillable-units"): ("new-target", None),
    ("AN", "units-below-min"): ("new-target", None),
    ("AN", "skipped"): ("new-target", None),
    ("AN", "redirect"): ("update-existing-skill", None),
    # A step that completed but named no value to hand on: running it again names none either.
    **{(code, "handoff-missing"): ("start-rest-by-hand", None) for code in HANDED_ON},
}
# A repair that is a workflow of its own: it joins the plan right before the
# step it repairs, with the skill that step was given as its target.
REPAIR_STEPS = {"update-from-test-report": ("US", ("--from-test-report",))}
# The repair of a stack skill wherever the chain would run Update Skill on it, which refuses every stack: only the user
# knows the inputs Create Stack Skill needs. The journal's `rebuild` holds the code to run, where the chain picks up, and
# what tells the stack it stopped on from the next one built (_build_of).
REBUILD = "rebuild-stack"
# The halted step's rule, in REPAIRS' shape, once the repair loop ended with `stop`: the same repair again would not
# help, so a person goes on, and a headless `resume` in a script's loop ends.
BY_HAND = ("fix-by-hand", "same")
# The test of a repaired package: the first test of the chain already ran the health check.
RETEST_FLAG = "--no-health-check"
# What the user does before a repair picks the chain up again, or instead of
# a resume when there is none (None: the chain runs the repair itself). The
# Repair Routes table in pipeline-contracts.md shows the same texts.
USER_ACTIONS = {
    "update-from-test-report": None,
    "fix-by-hand": "fix by hand what the last test report still lists",
    "add-evidence": ("add evidence: fix what kept SKF Skill Check from scoring the skill, or move up a tier (the "
                     "tier's tools, then SF)"),
    "retest-at-pinned-commit": ("put the source back at the commit the skill pins, fetched first if git does not "
                                "have it (for a skill built from a folder of your project, that checkout moves the "
                                "whole repository and takes a skill committed after the pin off the disk) or, for "
                                "such a folder, run US <skill>, which records the folder's commit (its report says why "
                                "when the pin has to stay); for a stack skill, which US refuses, run SS with the "
                                "inputs the stack was built with"),
    "review-drift-report": "review the drift report",
    REBUILD: "run SS <skill>, with the inputs the stack was built with",
    "create-missing-skills": "create skills for the architecture's technologies (for example forge-quick <package>)",
    "fix-brief-scope": "fix the brief's scope.include or target_version so it reaches the package's public exports",
    "new-target": "start a new chain with another target, or with a scope hint",
    "update-existing-skill": "run US on the skill the target already has, or SS when it is a stack skill",
    "start-rest-by-hand": "start the steps left as a new chain, with the value the step made in the first one's "
                          "bracket (for example TS[<skill>] EX)",
}
# What the user does when a test report dated in the future is the newest: each resume would get the same refusal.
AHEAD = ("move {} out of the skill's forge folder: it is dated after the chain's last test, so Update Skill reads that "
         "report and refuses this repair")
# The codes whose bracket target is a skill name (CS's names a brief, QS's a
# package or URL).
SKILL_TARGET_CODES = frozenset({"TS", "EX", "US", "AS"})
# The keys of the next action `finish` and `resume` print.
NEXT_ACTION_KEYS = ("offer", "kind", "repair", "user_action", "route", "halted_on", "resume_at", "threshold")
# The errors a call causes by lacking something its message names: the same
# call with it goes through, so a chain need not stop on them.
RETRYABLE = frozenset({"bad-value", "gate-unreadable", "gate-mismatch", "gate-required", "reason-missing",
                       "input-unreadable", "handoff-missing", "unfinished", "folders-missing", "line-of-an-earlier-test"})


class JournalError(Exception):
    """A request the journal cannot serve: printed as a `status: error` object."""

    def __init__(self, error: str, message: str):
        super().__init__(message)
        self.error = error
        self.message = message


# --------------------------------------------------------------------------
# Time, run ids and files
# --------------------------------------------------------------------------


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _stamp(t: datetime) -> str:
    return t.strftime(TIME_FORMAT)


def new_run_id(now: datetime | None = None) -> str:
    """A run id: the UTC time and 8 random hex characters (skf-run-lock.py's format)."""
    return f"{(now or _now()).strftime(RUN_ID_FORMAT)}-{secrets.token_hex(4)}"


def _file_stamp(run_id: str) -> str:
    """A run id's start time as a result file stamp (YYYYMMDD-HHmmss), or "" for another shape."""
    return f"{run_id[:8]}-{run_id[9:15]}" if _RUN_ID_RE.match(run_id) else ""


def parse_time(value) -> datetime | None:
    """A UTC time from an ISO-8601 time or a run id's leading stamp, else None."""
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    m = _RUN_TIME_RE.match(text)
    try:
        if m:
            return datetime.strptime(m.group(1), RUN_ID_FORMAT).replace(tzinfo=timezone.utc)
        t = datetime.fromisoformat(text)
        return t.replace(tzinfo=timezone.utc) if t.tzinfo is None else t.astimezone(timezone.utc)
    except (ValueError, OverflowError):  # the second for a day that UTC puts outside the calendar
        return None


def _read_json(path: Path):
    """The JSON value in `path`, or None when it is missing or not JSON."""
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError, ValueError):
        return None


def _write_json(path: Path, value) -> None:
    """Write `value` as indented JSON through a temporary file and one rename.

    newline="\\n" keeps LF endings on Windows too. ValueError: a text UTF-8 cannot hold.
    """
    tmp = path.with_name(f".{path.name}.{os.getpid()}-{secrets.token_hex(2)}.tmp")
    try:
        with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(value, fh, indent=2, ensure_ascii=False)
            fh.write("\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except (OSError, ValueError):
        try:
            tmp.unlink()
        except OSError:
            pass
        raise


def _save(path: Path, journal: dict) -> None:
    try:
        _write_json(path, journal)
    except OSError as e:
        raise JournalError("write-failed", f"The journal {path} cannot be written: {e.strerror or e}") from None


def _is_journal(value) -> bool:
    return (
        isinstance(value, dict)
        and isinstance(value.get("run_id"), str)
        and _RUN_ID_RE.fullmatch(value["run_id"]) is not None  # it goes into the prompt that resumes the chain
        and isinstance(value.get("data"), dict)
        and isinstance(value.get("steps"), list)
        and all(
            isinstance(s, dict) and isinstance(s.get("code"), str) and s.get("status") in STEP_STATUSES
            for s in value["steps"]
        )
    )


def load_journal(path: Path) -> dict:
    journal = _read_json(path)
    if not _is_journal(journal):
        raise JournalError("journal-unreadable", f"{path} is missing, not JSON, or not a pipeline journal.")
    for key, empty in (("args", {}), ("outputs", []), ("history", []), ("warnings", [])):
        if not isinstance(journal.get(key), type(empty)):
            journal[key] = empty
    return journal


def _folder_run_id(path: Path) -> str | None:
    """The run id the name of the journal's folder carries, or None for any other file or folder."""
    name = path.parent.name
    run_id = name[len(RUN_PREFIX):] if name.startswith(RUN_PREFIX) else ""
    return run_id if path.name == JOURNAL and _RUN_ID_RE.match(run_id) else None


def _delete_run_folder(path: Path, run_id: str) -> str | None:
    """Delete the run folder of the journal at `path`; a warning when it is not deleted.

    Only the journal's own folder, `skf-forger-<run_id>/`, is ever deleted:
    a journal given from anywhere else leaves its folder in place.
    """
    folder = path.parent
    if path.name != JOURNAL or folder.name != f"{RUN_PREFIX}{run_id}":
        return f"run_dir_not_deleted: {folder.as_posix()}: not the journal's run folder"
    try:
        shutil.rmtree(folder)
    except FileNotFoundError:
        pass
    except OSError as e:
        return f"run_dir_not_deleted: {folder.as_posix()}: {e.strerror or e}"
    return None


# --------------------------------------------------------------------------
# Steps and offers
# --------------------------------------------------------------------------


def _step_entry(code: str, min_n=None, mode=None, target=None, flags=()) -> dict:
    return {"code": code, "min": min_n, "mode": mode, "target": target,
            "flags": list(flags), "status": "pending", "reason": None}


def _first(steps: list, status: str) -> int | None:
    return next((i for i, s in enumerate(steps) if s["status"] == status), None)


def _indexed(steps: list, index: int) -> dict:
    return {"index": index, **steps[index]}


def _named(step: dict, skills: dict) -> dict:
    """A step as printed: the persisted shape, then its code's `skill` and `description` (SKILLS)."""
    skill, description = skills.get(step["code"], (None, None))
    return {**step, "skill": skill, "description": description}


def _entry(journal: dict, index: int, *, skills: dict, inputs: bool = False) -> dict:
    """The plan entry at `index` as `start`, `step` and `reopen` print it; with `inputs`, the ones it runs with.

    Only the printed entry carries `skill`, `description` and `inputs`: the
    journal keeps each step in the persisted shape.
    """
    entry = {"index": index, **_named(journal["steps"][index], skills)}
    if inputs:
        entry["inputs"] = resolve_inputs(journal, index)
    return entry


def _reason_key(reason) -> str:
    return str(reason or "").strip().lower().replace("_", "-")


def _repair_rule(journal: dict, index: int) -> tuple[str, str | None] | None:
    """The repair of the step halted at `index`, and where the chain picks up, or None for an error halt."""
    step = journal["steps"][index]
    halt = (step["code"].upper(), _reason_key(step.get("reason")))
    loop = _loop_of(journal)
    if halt == ("TS", "fail") and not step.get("target") and _several(journal):
        return None  # an earlier version's journal, which does not say which skill failed: each is tested again
    if halt == ("TS", "fail") and loop and (
            _load_loop().ROUTES.get(loop["stop"]) == "stop" or len(loop["rounds"]) >= _load_loop().MAX_REPAIRS):
        return BY_HAND
    return (REBUILD, "rebuild") if journal.get("rebuild") else REPAIRS.get(halt)


def _user_action(journal: dict, repair: str | None) -> str | None:
    """What the user does before `repair`, with the line that says why the repairs stopped, or None."""
    if repair == REBUILD:
        if journal["rebuild"].get("done"):
            return None
        steps = journal["steps"]
        drifted = _reason_key(steps[_first(steps, "halted")]["reason"]) == "critical"
        rebuild = USER_ACTIONS[REBUILD].replace("SS <skill>", journal["rebuild"]["run"])
        return f"{USER_ACTIONS['review-drift-report']}, then {rebuild}" if drifted else rebuild
    line = _loop_of(journal).get("line") if repair == BY_HAND[0] else None
    action = USER_ACTIONS.get(repair) if repair else None
    return f"{action} ({line})" if line else action


def is_parked(journal: dict) -> bool:
    """Whether the chain waits at a session boundary for a new session to reopen it."""
    return journal.get("status") == PARKED


def offer_for(journal: dict) -> dict | None:
    """What a stopped chain offers, from its journal alone; None: nothing to resume.

    {"offer": "resume" | "repair", "kind": "interrupted" | "handoff" | "error" | "quality",
     "repair": <REPAIRS key> | None, "halted_on": <index>, "resume_at": <index>}

    A chain parked at a session boundary (`handoff`) resumes at the step it
    parked at, as one cut off mid-step does, but no session is running it.
    """
    steps = journal["steps"]
    halted = _first(steps, "halted")
    if halted is None:
        pending = _first(steps, "pending")
        if pending is None:
            return None
        # Halted with no halted step: the step that halted was a repair a newer test replaced (_drop_replaced).
        kind = PARKED if is_parked(journal) else "error" if journal.get("status") == "halted" else "interrupted"
        return {"offer": "resume", "kind": kind, "repair": None, "halted_on": pending, "resume_at": pending}
    rule = _repair_rule(journal, halted)
    if rule is None:
        return {"offer": "resume", "kind": "error", "repair": None, "halted_on": halted, "resume_at": halted}
    repair, pickup = rule
    if pickup is None:
        return None
    resume_at = journal["rebuild"]["at"] if pickup == "rebuild" else halted + 1 if pickup == "next" else halted
    if resume_at >= len(steps):
        return None
    return {"offer": "repair", "kind": "quality", "repair": repair, "halted_on": halted, "resume_at": resume_at}


def pipeline_status(steps: list) -> str:
    """success: nothing halted; partial: a halt after a completed step; failed: before any."""
    if _first(steps, "halted") is None:
        return "success"
    return "partial" if _first(steps, "completed") is not None else "failed"


def _skill_name(journal: dict) -> str | None:
    """The skill the chain works on, or None while no step has named it: the stack it stopped for, first of all."""
    candidates = [(journal.get("rebuild") or {}).get("skill"), journal["data"].get("skill_name"),
                  journal["args"].get("skill_name")]
    candidates += [s.get("target") for s in journal["steps"] if s["code"] in SKILL_TARGET_CODES]
    for value in candidates:
        if isinstance(value, list):
            value = next((v for v in value if isinstance(v, str) and v.strip()), None)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def _several(journal: dict) -> list[str]:
    """The skills the chain made from several briefs, each once; [] when it works on one."""
    held = journal["data"].get("skill_name")
    names = dict.fromkeys(v.strip() for v in held if isinstance(v, str) and v.strip()) if isinstance(held, list) else ()
    return list(names) if len(names) > 1 else []


def _test_each(journal: dict) -> None:
    """Give a TS that comes next and names no skill one step for each skill the chain made: a Test Skill run tests one,
    and each test has its own verdict, repair and resume. The caller saves the journal."""
    steps, skills = journal["steps"], _several(journal)
    at = _first(steps, "pending")
    if skills and at is not None and steps[at]["code"] == "TS" and not steps[at].get("target"):
        steps[at:at + 1] = [{**steps[at], "target": skill} for skill in skills]


def _as_typed(journal: dict, at: int, plan: list) -> None:
    """Take out the name an earlier version wrote into the TS or EX it picked up at, where `plan`, as the user typed it,
    has none. When that TS has run, each skill it left out is tested next, at `at`, unless the EX behind it has run too:
    no test holds back what is exported. The caller saves the journal."""
    made, steps = _several(journal), journal["steps"]
    typed = [s for s in steps if "--from-test-report" not in s["flags"]]  # without a repair that joined the plan
    if not made or [s["code"] for s in typed] != [p["code"] for p in plan]:
        return  # also a chain that has a test for each skill by now
    for i, (step, entry) in enumerate(zip(typed, plan)):
        if step["code"] in ("TS", "EX") and step["target"] and not entry["target"]:
            if step["status"] == "pending":
                step["target"] = None
            elif step["code"] == "TS" and [s["status"] for s in typed[i:] if s["code"] == "EX"][:1] != ["completed"]:
                steps[at:at] = [_step_entry("TS", step["min"], target=name) for name in made if name != step["target"]]


def _worked_on(journal: dict, index: int) -> str | None:
    """The skill the step at `index` works on: its own bracket, else the journal's skill."""
    target = journal["steps"][index].get("target")
    return target.strip() if isinstance(target, str) and target.strip() else _skill_name(journal)


def _to_repair(journal: dict, index: int) -> str | None:
    """The skill the step at `index` was given, which its repair is for: for a path of the journal's skill, its name."""
    given, known = _worked_on(journal, index), _skill_name(journal)
    return known if given and Path(given).name == known else given


def _offered_skill(journal: dict, action: dict) -> str | None:
    """The skill whose row in WS shows the offer's route: of several, the one the step it picks up at works on, also where
    its bracket is a path in that skill. A stack to build again goes first, and VS, QS or AN gets the chain's first."""
    made, at = _several(journal), action["resume_at"]["index"]
    if not made or journal.get("rebuild") or journal["steps"][at]["code"] not in SKILL_TARGET_CODES:
        return _skill_name(journal)
    given = _worked_on(journal, at)
    return next((part for part in reversed(Path(given).parts) if part in made), given)


def _takes(code: str) -> list[str]:
    """The inputs DATA_FLOW gives `code`, in table order, each once."""
    names: list[str] = []
    for (_, to), taken in DATA_FLOW.items():
        names += [n for n in taken if to == code and n not in names]
    return names


def _handed(journal: dict, index: int, name: str):
    """The value an earlier step left for the input `name` of the entry at `index`, or None.

    RA's `architecture_doc_path` is the document the VS before it was given;
    SS's is the refined one RA handed on, in `data`.
    """
    if name == "architecture_doc_path" and journal["steps"][index]["code"] == "RA":
        vs = next((s for s in reversed(journal["steps"][:index]) if s["code"] == "VS"), None)
        return None if vs is None else vs.get("target")
    held = journal["data"].get(name)
    if name == "skill_name" and held in (None, "", []):
        return _skill_name(journal)
    return held


def resolve_inputs(journal: dict, index: int) -> dict:
    """The inputs the workflow of the entry at `index` runs with, resolved from the journal.

    Its bracket `target`; else each input DATA_FLOW gives its code, from the
    run's `data` (a `brief_path` list goes to CS as one `batch`), the
    journal's skill, or VS's document for RA; else, for the plan's first
    workflow (the first entry other than SF), the parse's `args` but `pin`.
    Then `target_ref` (US, unless it repairs from a test report, at the
    commit the skill is pinned to), `pin` (the first workflow), `threshold`
    (TS's `min`), `auto` (mode `auto`) and `flags`. A key with no value is
    left out.
    """
    steps = journal["steps"]
    step, args = steps[index], journal["args"]
    first = next((i for i, s in enumerate(steps) if s["code"] != "SF"), None) == index
    takes = _takes(step["code"])
    inputs: dict = {}
    if step.get("target") is not None:
        inputs["target"] = step["target"]
    else:
        for name in takes:
            if name == "target_ref":
                continue
            value = _handed(journal, index, name)
            if value in (None, "", []):
                continue
            if name == "brief_path" and step["code"] == "CS" and isinstance(value, list):
                inputs["batch"] = value
            else:
                inputs[name] = value
        if not inputs and first:
            inputs.update((k, v) for k, v in args.items() if k != "pin")
    if "target_ref" in takes and journal["data"].get("target_ref") and "--from-test-report" not in (
            step.get("flags") or ()):
        inputs["target_ref"] = journal["data"]["target_ref"]
    if first and args.get("pin"):
        inputs["pin"] = args["pin"]
    if step["code"] == "TS" and step.get("min") is not None:
        inputs["threshold"] = step["min"]
    if step.get("mode") == "auto":
        inputs["auto"] = True
    if step.get("flags"):
        inputs["flags"] = list(step["flags"])
    return inputs


def _threshold(steps: list, start: int) -> int | None:
    """The TS `min` the rest of the plan carries: the recorded threshold."""
    return next((s["min"] for s in steps[start:] if s["code"] == "TS" and s["min"] is not None), None)


def _halted_on(steps: list, index: int) -> dict:
    return {"index": index, "code": steps[index]["code"], "reason": steps[index]["reason"]}


def next_action(journal: dict) -> dict:
    """The next action a stopped chain leaves, in NEXT_ACTION_KEYS; every value None when nothing stopped it."""
    steps = journal["steps"]
    action = dict.fromkeys(NEXT_ACTION_KEYS)
    offer = offer_for(journal)
    if offer is None:
        halted = _first(steps, "halted")
        rule = None if halted is None else _repair_rule(journal, halted)
        if rule is None:
            return action
        user = _user_action(journal, rule[0])
        action.update(kind="quality", repair=rule[0], user_action=user,
                      route=f"no resume: {user}" if user else "no resume", halted_on=_halted_on(steps, halted))
        return action
    at, repair = offer["resume_at"], offer["repair"]
    user = AHEAD.format(journal["ahead"]) if journal.get("ahead") else _user_action(journal, repair)
    # Of several skills, the route names the one each step left works on.
    run = " ".join(f"{s['code']}[{s['target']}]" if s.get("target") and _several(journal) else s["code"]
                   for s in steps[at:])
    if repair in REPAIR_STEPS:
        code, flags = REPAIR_STEPS[repair]
        skill = _to_repair(journal, offer["halted_on"])
        route = f"{' '.join([code, skill or '<skill>', *flags])}, then {run}"
    elif user:
        route = f"{user}, then {run}"
    else:
        route = f"resume at {steps[at]['code']}: {run}"
    threshold = _threshold(steps, at)
    if threshold is not None:
        route += f" at the recorded threshold of {threshold}"
    action.update(offer=offer["offer"], kind=offer["kind"], repair=repair, user_action=user, route=route,
                  halted_on=_halted_on(steps, offer["halted_on"]),
                  resume_at={"index": at, "code": steps[at]["code"]}, threshold=threshold)
    return action


# --------------------------------------------------------------------------
# Sessions
# --------------------------------------------------------------------------

HANDOFF_PREFIX = "SKF_PIPELINE_HANDOFF_JSON"


def _policy(journal: dict) -> str:
    """The session policy the journal runs under; `single` for a journal that names none (SKF 14.0)."""
    value = journal.get("sessions")
    return value if value in SESSION_POLICIES else "single"


def resume_prompt(journal: dict) -> str:
    """The prompt that resumes the journal's chain in a new session, and no other: it names its run.

    Under `split` a script runs it, so it carries --headless.
    """
    return f"/skf-forger resume {journal['run_id']}" + (" --headless" if _policy(journal) == "split" else "")


def _session_policy(requested: str | None, one_session: bool, split: bool = False) -> str:
    """The policy a session runs a chain under: `single` when the invocation carried --one-session, else
    `split` when it carried --split-sessions, else the one the session asked for."""
    if one_session:
        return "single"
    if split:
        return "split"
    return requested if requested in SESSION_POLICIES else "single"


def boundary_after(journal: dict, index: int, following: int | None) -> str | None:
    """The session boundary a chain reaches once the step at `index` completed: None, `handoff`, `offer`
    or `advice`.

    `split` parks the chain after every step that leaves a next one; after a
    CS whose next step is TS, since Create Skill alone fills a context
    window, `offer` asks whether to go on in a fresh session and `advice`
    only says why one helps, then runs on; `single` runs on.
    """
    steps = journal["steps"]
    if following is None or steps[index]["status"] == "halted":
        return None
    policy = _policy(journal)
    if policy == "split":
        return "handoff"
    if policy in ("offer", "advice") and steps[index]["code"] == "CS" and steps[following]["code"] == "TS":
        return policy
    return None


def _handoff(journal: dict) -> dict:
    """The `handoff` of a parked chain: the prompt that resumes it, where, what is left, and the line a script reads."""
    steps = journal["steps"]
    at = _first(steps, "pending")
    prompt = resume_prompt(journal)
    remaining = [s["code"] for s in steps[at:] if s["status"] == "pending"]
    line = {"status": "handoff", "run_id": journal["run_id"], "resume_at": steps[at]["code"],
            "remaining": remaining, "prompt": prompt}
    return {"prompt": prompt, "resume_at": {"index": at, "code": steps[at]["code"]}, "remaining": remaining,
            "line": f"{HANDOFF_PREFIX}: {json.dumps(line, ensure_ascii=True)}"}


def park(journal: dict, now: datetime) -> dict:
    """Park a running chain at its next pending step: the journal is `handoff`; returns the `handoff` it prints.

    The caller saves the journal.
    """
    steps = journal["steps"]
    at = _first(steps, "pending")
    journal["status"] = PARKED
    journal["updated_at"] = _stamp(now)
    handoffs = journal.get("handoffs")
    journal["handoffs"] = [*(handoffs if isinstance(handoffs, list) else []),
                           {"index": at, "code": steps[at]["code"], "at": _stamp(now)}]
    return _handoff(journal)


# --------------------------------------------------------------------------
# Did the user move on? (resume)
# --------------------------------------------------------------------------


def _record_time(path: Path) -> datetime | None:
    """When a test run started: its clock-stamped run id, else its `timestamp`."""
    record = _read_json(path)
    if not isinstance(record, dict):
        return None
    return parse_time(record.get("runId")) or parse_time(record.get("run_id")) or parse_time(record.get("timestamp"))


def tested_after(forge_data_folder: Path, skill: str, since: datetime) -> bool:
    """A test result record of `skill`, flat or in a version folder, later than `since`."""
    base = forge_data_folder / skill
    try:
        records = [base / TEST_RESULT, *sorted(base.glob(f"*/{TEST_RESULT}"))]
    except OSError:
        return False
    return any(path.is_file() and (when := _record_time(path)) is not None and when > since for path in records)


def exported_after(skills_output_folder: Path, skill: str, since: datetime, *, same_day: bool = True) -> bool:
    """An export of `skill` later than `since`: a later day, or that day with a later manifest write.

    `last_exported` holds a day only; the manifest's `updated_at` tells the
    time of its last write, whichever skill it was for, so a same-day export
    of another skill after `since` counts too. With `same_day` False only a
    later day counts: a parked chain stands when another chain's export
    moves the manifest's time.
    """
    manifest = _read_json(skills_output_folder / EXPORT_MANIFEST)
    if not isinstance(manifest, dict) or not isinstance(manifest.get("exports"), dict):
        return False
    entry = manifest["exports"].get(skill)
    if not isinstance(entry, dict):
        return False
    versions = entry.get("versions")
    if isinstance(versions, dict):
        days = [r.get("last_exported") for r in versions.values() if isinstance(r, dict)]
    else:  # a v1 entry lists its versions; the manifest's own time dates them
        days = [manifest.get("updated_at")] if isinstance(versions, list) else []
    written = parse_time(manifest.get("updated_at"))
    since_day = since.date().isoformat()
    for day in days:
        if not isinstance(day, str) or len(day) < 10:
            continue
        day = day[:10]
        if day > since_day or (same_day and day == since_day and written is not None and written > since):
            return True
    return False


def _records(result_dir: Path, since: str = ""):
    """Each pipeline result record in `result_dir` as (path, record), newest first.

    The -latest copy comes first. A per-run record whose file stamp is
    older than `since` (a file stamp) is passed over without being read.
    """
    try:
        paths = sorted(result_dir.glob(f"{RESULT_STEM}-*.json"), key=lambda p: p.name, reverse=True)
    except OSError:
        return
    for path in paths:
        stamp = path.name[len(RESULT_STEM) + 1:][:15]
        if since and _FILE_STAMP_RE.match(stamp) and stamp < since:
            continue
        record = _read_json(path)
        if isinstance(record, dict):
            yield path, record


def _later_result(result_dir: Path, journal: dict) -> str | None:
    """The run id of a later chain's pipeline result that supersedes the journal's chain, else None.

    A record with no step, such as a parse halt's, supersedes no journal,
    but its copy replaces `pipeline-result-latest.json`: the per-run records
    are read too. One named before the journal's chain started is older.
    No record supersedes a parked chain, which only waits for its session;
    once it was reopened, one recorded before its last write does not either.
    """
    if is_parked(journal):
        return None
    run_id = journal["run_id"]
    since = parse_time(journal.get("updated_at")) if journal.get("handoffs") else None
    for _, record in _records(result_dir, _file_stamp(run_id)):
        written = parse_time(record.get("timestamp"))
        if since and written and written <= since:
            continue
        later = record.get("run_id")
        summary = record.get("summary") if isinstance(record.get("summary"), dict) else {}
        steps = summary.get("steps")
        if isinstance(later, str) and _RUN_ID_RE.match(later) and later > run_id and isinstance(steps, list) and steps:
            return later
    return None


def _recorded(result_dir: Path, run_id: str) -> dict | None:
    """The pipeline result already written for `run_id`, else None."""
    return next((record for _, record in _records(result_dir, _file_stamp(run_id))
                 if record.get("run_id") == run_id), None)


def _journals(run_root: Path, warnings: list) -> list[tuple[Path, dict]]:
    """Each readable journal under `run_root`, newest (started last) first. `warnings` names each unreadable one newer
    than them all: an old folder with no journal hides no chain that waits."""
    try:
        folders = sorted((p for p in run_root.glob(f"{RUN_PREFIX}*") if p.is_dir()), key=lambda p: p.name, reverse=True)
    except OSError:
        return []
    found = []
    for folder in folders:
        path = folder / JOURNAL
        try:
            found.append((path, load_journal(path)))
        except JournalError:
            if not found:
                warnings.append(f"journal_unreadable: {path.as_posix()}")
    return found


# --------------------------------------------------------------------------
# Subcommands
# --------------------------------------------------------------------------


def _load_sibling(name: str, path: Path, error: str):
    """Load a script that ships in this script's folder, when a call needs it (never at import)."""
    try:
        spec = importlib.util.spec_from_file_location(name, path)
        if spec is None or spec.loader is None:
            raise ImportError("no import spec")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    except Exception as e:  # noqa: BLE001 - a script that is cut off or broken fails in any way
        raise JournalError(error, f"{path.name} cannot be loaded from {path.parent}: {e}") from None
    return module


def _load_parser():
    """Load parse-pipeline.py, which ships in this script's folder."""
    return _load_sibling("skf_parse_pipeline", PARSER, "parser-missing")


def _load_gate():
    """Load pipeline-gate.py, which ships in this script's folder: `step --envelope` runs its rules."""
    return _load_sibling("skf_pipeline_gate", GATE, "gate-missing")


@functools.lru_cache(maxsize=None)
def _load_loop():
    """Load repair-loop.py, which ships in this script's folder: only a chain with a repair loop needs it."""
    return _load_sibling("skf_repair_loop", REPAIR_LOOP, "repair-loop-missing")


def _read_input(path: str | None) -> str:
    """The text a call reads: --input-file's as UTF-8, a byte-order mark dropped, else stdin's."""
    if path is not None:
        try:
            return Path(path).read_text(encoding="utf-8-sig")
        except (OSError, UnicodeDecodeError) as e:
            why = e.reason if isinstance(e, UnicodeDecodeError) else e.strerror or e
            raise JournalError("input-unreadable", f"--input-file {path} cannot be read: {why}. Write the text to it, "
                                                   "then run this call again.") from None
    # A Windows console reads cp1252: the arrows, paths and gate messages need UTF-8.
    if hasattr(sys.stdin, "reconfigure"):
        sys.stdin.reconfigure(encoding="utf-8")
    return sys.stdin.read()


def _read_result_text(path: str | None) -> str | None:
    """The envelope text, a byte-order mark dropped, or None when stdin's is not UTF-8."""
    if path is not None:
        return _read_input(path)
    try:
        if hasattr(sys.stdin, "reconfigure"):
            sys.stdin.reconfigure(encoding="utf-8-sig", errors="strict")
        text = sys.stdin.read()
    except (OSError, UnicodeDecodeError):
        return None
    return text[1:] if text.startswith("\ufeff") else text


def cmd_start(args) -> dict:
    raw = _read_input(args.input_file).strip()
    if not raw:
        raise JournalError("no-invocation", f"No invocation {'in --input-file' if args.input_file else 'on stdin'}: "
                                            "pass the whole pipeline invocation.")
    parser = _load_parser()
    parsed = parser.parse_pipeline(raw)
    if parsed["removed_alias"] or not parsed["valid"]:
        raise JournalError("not-runnable", "The invocation does not parse to a runnable plan: "
                                           "step 1 halts on it before any journal starts.")
    one_session = bool(parsed.get("one_session"))
    split = bool(parsed.get("split"))
    sessions = _session_policy(args.sessions, one_session, split)
    loop = _load_loop() if parsed.get("repair") else None
    now = _now()
    run_id = new_run_id(now)
    run_dir = Path(args.run_root) / f"{RUN_PREFIX}{run_id}"
    try:
        run_dir.mkdir(parents=True)
    except OSError as e:
        raise JournalError("write-failed", f"The run folder {run_dir} cannot be created: {e.strerror or e}") from None
    journal = {
        "journal_version": JOURNAL_VERSION,
        "run_id": run_id,
        "status": "running",
        "started_at": _stamp(now),
        "updated_at": _stamp(now),
        "invocation": raw,
        "alias": parsed["alias"],
        "args": parsed["args"],
        "steps": [_step_entry(p["code"], p["min"], p["mode"], p["target"]) for p in parsed["plan"]],
        "data": {},
        "outputs": [],
        "history": [],
        "sessions": sessions,
        "one_session": one_session,
        "split": split,
        "handoffs": [],
        "warnings": [],
        **({"repair": loop.new_loop()} if loop else {}),
    }
    path = run_dir / JOURNAL
    _save(path, journal)
    result = {"status": "ok", "run_id": run_id, "run_dir": str(run_dir), "journal": str(path),
              "alias": journal["alias"], "args": journal["args"], "sessions": sessions,
              "steps": [_named(s, parser.SKILLS) for s in journal["steps"]],
              "next": _entry(journal, 0, skills=parser.SKILLS, inputs=True)}
    if loop:
        result["repair_line"] = (
            f"This chain repairs the blocking gaps its test finds: at most {loop.MAX_REPAIRS} more Update Skill runs "
            f"and {loop.MAX_REPAIRS} more Test Skill runs." + ("" if sessions == "split" else
            " A repaired chain in one session will compact: --split-sessions gives each workflow a session of its own."))
    return result


def _set_values(pairs: list[str]) -> dict:
    """`name=value` pairs; a name given twice holds a list, in order."""
    values: dict = {}
    for pair in pairs:
        name, eq, value = pair.partition("=")
        name, value = name.strip(), value.strip()
        if not eq or not _NAME_RE.match(name) or not value:
            raise JournalError("bad-value", f"--set takes <name>=<value> with a lower-case name: {pair!r}")
        if name in values:
            held = values[name]
            values[name] = [*held, value] if isinstance(held, list) else [held, value]
        else:
            values[name] = value
    return values


def _gate_decision(text: str, code: str) -> dict:
    """The decision pipeline-gate.py printed for `code`, read from `text`."""
    text = text.strip()
    try:
        value = json.loads(text)
    except ValueError:
        start, end = text.find("{"), text.rfind("}")
        try:
            value = json.loads(text[start:end + 1]) if 0 <= start < end else None
        except ValueError:
            value = None
    return _checked_decision(value, code)


def _checked_decision(value, code: str) -> dict:
    """`value` when it is a gate decision for `code` that names what its decision needs."""
    if not isinstance(value, dict) or value.get("decision") not in DECISIONS:
        raise JournalError("gate-unreadable", "--gate reads the JSON object pipeline-gate.py printed, with its "
                                              "`decision`, on stdin.")
    if str(value.get("code") or "").strip().upper() != code:
        raise JournalError("gate-mismatch", f"The gate decided for {value.get('code')!r}, not {code}.")
    named = {"continue": (), "skip": ("reason", "skip"), "halt": ("reason",)}[value["decision"]]
    for key in named:
        if not (isinstance(value.get(key), str) and value[key].strip()):
            raise JournalError("gate-unreadable", f"The gate's {value['decision']} decision names no `{key}`.")
    return value


def _gate_values(decision: dict) -> dict:
    """The values the gate's `handoff` names (AS's `target_ref`), each a lower-case name and a non-empty string."""
    named = decision.get("handoff")
    if not isinstance(named, dict):
        return {}
    return {name: value.strip() for name, value in named.items()
            if isinstance(name, str) and _NAME_RE.match(name) and isinstance(value, str) and value.strip()}


def _text(value) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None


def _at(value, keys: tuple):
    """The value under `keys`, one object key after another, or None."""
    for key in keys:
        value = value.get(key) if isinstance(value, dict) else None
    return value


def read_envelope(code: str, text: str | None) -> tuple[list[dict], str | None]:
    """(results, problem) for the text a step printed, as pipeline-gate.py's read_result reads it.

    The last envelope line of `code`'s own workflow wins, but a BATCHED
    code's lines each count, in the order printed (one per brief). Envelope
    lines of other workflows alone are `wrong-result`; with no envelope line
    at all, the whole text must be one JSON object. Empty text is
    `no-result`, and text that is not UTF-8 (None) or not those objects
    `result-unreadable`.
    """
    if text is None:
        return [], "result-unreadable"
    if not text.strip():
        return [], "no-result"
    found = [m for m in map(_ENVELOPE_RE.search, text.splitlines()) if m]
    own = [m.group(2) for m in found if m.group(1) == ENVELOPES.get(code)]
    if found and not own:
        return [], "wrong-result"
    try:
        values = [json.loads(raw) for raw in (own if code in BATCHED else own[-1:]) or [text]]
    except ValueError:
        return [], "result-unreadable"
    return (values, None) if all(isinstance(v, dict) for v in values) else ([], "result-unreadable")


def _payload(code: str, result: dict) -> dict:
    """The object of an envelope that holds its fields (PAYLOADS), or {} when it has none."""
    payload = result.get(PAYLOADS[code]) if code in PAYLOADS else result
    return payload if isinstance(payload, dict) else {}


def envelope_outcome(code: str, result: dict) -> tuple[str, str | None]:
    """The status a step with no gate records from its envelope, and its halt reason (None when it completed)."""
    payload = _payload(code, result)
    status = _text(payload.get("status"))
    if status is None:
        return "halted", "no-status"
    key = status.lower()
    if key in COMPLETED_STATUSES.get(code, ("success",)):
        return "completed", None
    if (code, key) in HALT_REASONS:
        return "halted", HALT_REASONS[(code, key)]
    named = _text(payload.get("halt_reason"))
    if named:
        return "halted", named
    detail = _text(_at(payload, ("error", "reason")))
    return "halted", f"{status}: {detail}" if detail else status


def envelopes_outcome(code: str, results: list[dict]) -> tuple[str, str | None]:
    """The status a step with no gate records from its envelope lines: the first that halts, else completed."""
    for result in results:
        status, reason = envelope_outcome(code, result)
        if status == "halted":
            return status, reason
    return "completed", None


def envelope_values(code: str, results: list[dict]) -> tuple[dict, list[str]]:
    """The value the envelope lines hand on, by its HANDED_ON name, and their output paths.

    One value is a string and several a list, each once: AN's briefs, or the skill of each brief of a CS batch.
    """
    items: list[str] = []
    outputs: list[str] = []
    for result in results:
        value = _at(result, HANDED_ON_FIELDS[code]) if code in HANDED_ON_FIELDS else None
        for item in value if isinstance(value, list) else [value]:
            if _text(item) and _text(item) not in items:
                items.append(_text(item))
        outputs += [p for p in (_text(result.get(name)) for name in OUTPUT_FIELDS) if p]
    values = {HANDED_ON[code]: items[0] if len(items) == 1 else items} if items else {}
    return values, outputs


def step_warnings(journal: dict, step: dict, results: list[dict]) -> list[str]:
    """What the `step`'s envelope lines warn of, each led by its code and the skill it worked on (`AS[hono]: ...`).

    The line names the skill (SKILL_FIELDS, or EX's each in `skills`), else the step's bracket, else the journal for a
    code that works on its skill; a journal that holds several (a CS batch) names none. BS prints `unknown` for a
    brief that has no name yet. The journal is UTF-8, so what that cannot hold (an unpaired surrogate) is escaped.
    """
    code, found = step["code"], []
    several = isinstance(journal["data"].get("skill_name"), list)
    for result in results:
        payload = _payload(code, result)
        skills = payload.get("skills")
        named = filter(None, (_text(_at(payload, keys)) for keys in SKILL_FIELDS))
        skill = (next((name for name in named if name != "unknown"), None)
                 or ", ".join(filter(None, map(_text, skills if isinstance(skills, list) else [])))
                 or _text(step.get("target"))
                 or (_skill_name(journal) if code in SKILL_TARGET_CODES and not several else None))
        held = payload.get("warnings")
        found += [f"{code}[{skill}]: {text}" if skill else f"{code}: {text}"
                  for text in map(_text, held if isinstance(held, list) else []) if text]
    return [text.encode("utf-8", "backslashreplace").decode("utf-8") for text in found]


def _decided(decision: dict, steps: list, index: int, code: str,
             skill: str | None) -> tuple[str, str | None, list[int], str | None]:
    """The status and reason a gate decision records, and the steps a skip passes over with its reason.

    A skip names one code or several (`US TS EX`): the step right after the
    gated one must be its first; from it on, the steps are matched to the
    skip's codes in their order, each code once. A step is passed over while
    its code is the next one the skip names and its `target` is empty or
    names `skill`, the gated step's skill, so the first step that is not
    (another code, or another skill's step) ends the pass.
    """
    status = "halted" if decision["decision"] == "halt" else "completed"
    reason = decision["reason"].strip() if status == "halted" else None
    if decision["decision"] != "skip":
        return status, reason, [], None
    codes = decision["skip"].upper().split()
    first = index + 1
    following = steps[first]["code"] if first < len(steps) else None
    if following != codes[0]:
        raise JournalError("skip-mismatch", f"The gate passes over {decision['skip'].strip()}, but the step after "
                                            f"{code} is {following or 'none'}.")
    skipped = first
    for want in codes:
        step = steps[skipped] if skipped < len(steps) else None
        if (step is not None and step["code"] == want and step["status"] == "pending"
                and step.get("target") in (None, "", skill)):
            skipped += 1
        else:
            break
    return status, reason, list(range(first, skipped)), decision["reason"].strip()


def _loop_of(journal: dict) -> dict | None:
    """The state of the chain's repair loop, or None for a chain that has none."""
    loop = journal.get("repair")
    return loop if isinstance(loop, dict) and isinstance(loop.get("rounds"), list) and "stop" in loop else None


def _has_recorded(journal: dict, test: str) -> bool:
    """Whether the chain has recorded the line of the test `test`, a run id: its report is among the `outputs`. A round
    holds only a test a repair followed, and a loop that starts anew or drops a repair forgets its tests; `outputs`
    keeps the report of each."""
    return any(Path(str(o.get("path"))).name.endswith(f"-{test}.md") for o in journal["outputs"]
               if isinstance(o, dict) and o.get("code") == "TS")


def _after_step(journal: dict, index: int, envelope: dict | None, decision: dict | None, args, now: str) -> str | None:
    """Let the repair loop answer the TS or US step just recorded at `index`, and apply its answer; returns its line.

    The caller saves the journal.
    """
    steps, loop = journal["steps"], journal["repair"]
    step = steps[index]
    made = _several(journal)
    if made and (step["code"], _reason_key(step["reason"])) == ("TS", "fail"):
        del journal["repair"]  # from here on it is a chain without a loop
        line = (f"repair: none, since a repair loop works on one skill and this chain made {len(made)}: "
                f"{', '.join(made)}")
        journal["warnings"].append(line)
        return line
    if step["code"] == "TS":
        settled = decision or {"decision": "halt", "reason": step["reason"]}
        answer, after = _load_loop().after_test(loop, envelope, settled, args.skills_output_folder)
    else:
        answer, after = _load_loop().after_update(loop, envelope, step["status"], args.forge_data_folder,
                                                  args.skills_output_folder)
    if after["stop"] != loop["stop"]:
        after = {**after, "line": answer["line"]}
    journal["repair"] = after
    if answer["next"] == "repair":
        repair = "update-from-test-report"
        code, flags = REPAIR_STEPS[repair]
        journal["history"].append({"code": step["code"], "reason": step["reason"], "repair": repair, "at": now})
        step.update(status="pending", reason=None, flags=list(dict.fromkeys([*step["flags"], RETEST_FLAG])))
        # The skill that was tested, whatever name the journal holds.
        only = f"--only={envelope['run_id']}:{','.join(answer['gaps'])}"
        steps.insert(index, _step_entry(code, target=envelope["skill_name"], flags=(*flags, only)))
        journal["status"] = "running"
    elif answer["next"] == "stop" and step["code"] != "TS":
        # The test this repair was for does not run: the verdict of the last one stands.
        steps[_first(steps, "pending")].update(status="halted", reason=after["rounds"][-1]["verdict"])
        journal["status"] = "halted"
    return answer["line"]


def _to_update(journal: dict, skills_output_folder) -> int | None:
    """The step whose skill Update Skill would work on next: a US that comes next or halted, or a halt whose offer
    leads to one. An audit with no baseline counts too, since a stack gets one only when it is built again."""
    steps = journal["steps"]
    at = _first(steps, "halted")
    if at is None:
        at = _first(steps, "pending")
        return at if at is not None and steps[at]["code"] == "US" else None
    halt = (steps[at]["code"], _reason_key(steps[at]["reason"]))
    offered = (_repair_rule(journal, at) or (None,))[0]
    leads = (halt[0] == "US" or offered in REPAIR_STEPS or halt == ("AS", "no-baseline")
             or halt == ("AS", "critical") and _update_behind(journal, at, skills_output_folder))
    return at if leads else None


def _skill_in(given: str | None, skills_output_folder) -> str | None:
    """The skill a bracket names: a name as it stands, and for a path below the skills folder the skill whose folder it
    is or lies in."""
    if not given or not {"/", os.sep} & set(given):
        return given
    try:
        return Path(os.path.abspath(given)).relative_to(os.path.abspath(skills_output_folder)).parts[0]
    except (TypeError, ValueError, IndexError):
        return given


def _repairs_another_skill(journal: dict, index: int, skills_output_folder) -> bool:
    """Whether the step at `index` repairs the test behind it and that test's bracket names another skill than the
    chain's own, or one of several, which the later steps without a bracket work on."""
    return ("--from-test-report" in journal["steps"][index]["flags"]
            and (bool(_several(journal)) or _skill_in(_worked_on(journal, index + 1), skills_output_folder)
                 != _skill_in(_skill_name(journal), skills_output_folder)))


def _update_behind(journal: dict, index: int, skills_output_folder) -> bool:
    """Whether the step after the one at `index` is a US on the same skill, by its name or by another path of it."""
    behind = journal["steps"][index + 1:index + 2]
    return (bool(behind) and behind[0]["code"] == "US"
            and _skill_in(_worked_on(journal, index + 1), skills_output_folder)
            == _skill_in(_worked_on(journal, index), skills_output_folder))


def _build_of(skills_output_folder, skill: str) -> tuple[str | None, dict | None, float]:
    """What tells one build of the skill's active version from the next, which may have the same version: the hash of
    its metadata.json, where each build writes its date, what the file holds, None when that is no JSON object, and when
    it was written. The hash is None when there is none to read."""
    group = Path(skills_output_folder) / skill
    for package in (group / "active" / skill, group):  # the second for a skill in the flat layout
        path = package / "metadata.json"
        try:
            data, written = path.read_bytes(), path.stat().st_mtime
        except OSError:
            continue
        try:
            held = json.loads(data)
        except (ValueError, RecursionError):
            held = None
        return f"sha256:{hashlib.sha256(data).hexdigest()}", held if isinstance(held, dict) else None, written
    return None, None, 0.0


def _built_again(journal: dict, args) -> bool | None:
    """Whether the stack the chain stopped for was built again since, or None when that cannot be told.

    Another metadata.json is another build when its `generation_date` is later than the one the chain saw. An agent
    writes that date, and may write an hour that lies too early, so another date counts too in a file written after the
    chain stopped. So an edit is no build, nor is an older version made active again. With no date to compare, any other
    file that reads counts.
    """
    rebuild = journal.get("rebuild") or {}
    if not (rebuild.get("built") and args.skills_output_folder):
        return None
    now, held, written = _build_of(args.skills_output_folder, rebuild["skill"])
    if now is None:
        return None
    if now == rebuild["built"] or held is None:
        return False
    seen, built = parse_time(rebuild.get("date")), parse_time(held.get("generation_date"))
    if not (seen and built):
        return True
    # A date with no time, or with midnight for one, says the day alone: a build later that day looks the same.
    day_alone = built == built.replace(hour=0, minute=0, second=0, microsecond=0)
    if seen - built < timedelta(days=day_alone):
        return True
    return built != seen and written > parse_time(rebuild["stopped"]).timestamp()


def _stop_for_a_stack(journal: dict, args, gate=None, skill: str | None = None, result: dict | None = None) -> None:
    """Stop the chain before a US step whose skill is a stack, and note under `rebuild` what its offer names instead.

    `skill` is the one the step just recorded was given, and `result` its envelope, whose name stands for a path. A step
    that made a skill was given none: its envelope names that one, never the skill of a path behind it.
    `gate` is pipeline-gate.py when the call has loaded it, so the skill it looked up is not looked up again. With no
    answer, whatever fails, the skill counts as no stack: Update Skill still refuses one. The caller saves the journal.
    """
    at = _to_update(journal, args.skills_output_folder)
    if at is None or not (args.forge_data_folder and args.skills_output_folder):
        return
    steps, given = journal["steps"], _worked_on(journal, at)
    try:
        found = (gate or _load_gate()).stack_to_rebuild(
            result if result and given == skill else {},
            {"forge_data_folder": args.forge_data_folder, "skills_output_folder": args.skills_output_folder,
             "skill": given})
    except Exception:  # noqa: BLE001 - a script that is missing, older or broken never costs a step that ran
        return
    if found is None:
        return
    # Create Stack Skill stands in for the audit and the update; a test runs again.
    resume_at = at
    if steps[at]["code"] != "TS":
        resume_at += 1
        while _update_behind(journal, resume_at - 1, args.skills_output_folder):
            resume_at += 1  # one build answers every update of the stack that comes next
    built, held, _ = _build_of(args.skills_output_folder, found[0])
    journal["rebuild"] = {"skill": found[0], "run": found[1], "at": resume_at, "built": built,
                          "date": (held or {}).get("generation_date"), "stopped": journal["updated_at"]}
    if steps[at]["status"] == "pending":
        steps[at]["status"] = journal["status"] = "halted"
        steps[at]["reason"] = f"user-action-required: {_user_action(journal, REBUILD)}"


def cmd_step(args) -> dict:
    path = Path(args.journal)
    journal = load_journal(path)
    if journal.get("status") != "running":
        raise JournalError("not-running", f"The journal is {journal.get('status')}, not running: reopen it before "
                                          "recording a step.")
    steps = journal["steps"]
    index = _first(steps, "pending")
    if index is None:
        raise JournalError("no-step-pending", "Every step of the journal is already recorded.")
    if steps[index]["code"] != args.code:
        raise JournalError("out-of-order", f"The next step in the journal is {steps[index]['code']} "
                                           f"(step {index + 1}), not {args.code}.")
    looped = _loop_of(journal) is not None and args.code in ("TS", "US")
    if looped and args.envelope and not (args.forge_data_folder and args.skills_output_folder):
        raise JournalError("folders-missing", "This chain has a repair loop, which reads the skill on disk: pass "
                                              "--forge-data-folder and --skills-output-folder.")
    skipped: list[int] = []
    results: list[dict] = []
    skip_reason = decision = None
    found: dict = {}
    outputs: list[str] = []
    # The skill the gated step works on: its own bracket, else the journal's skill. AS's gate reads it to skip
    # `US TS EX` of a skill that is current and to name SS for a stack, and a skip passes over only the steps of that
    # skill.
    skill = _worked_on(journal, index)
    gate = None
    if args.envelope:
        text = _read_result_text(args.input_file)
        results, problem = read_envelope(args.code, text)
        test = _text(results[-1].get("run_id")) if looped and results else None  # US has none
        if test and _has_recorded(journal, test):
            raise JournalError("line-of-an-earlier-test", (
                f"This line is of the test {test}, which the chain has recorded already: pass the line this Test Skill "
                "run printed, or leave the heredoc empty when it printed none."))
        if args.code in GATED:
            gate = _load_gate()  # before anything is recorded: a gate that cannot load records nothing
            plan_min = steps[index]["min"]
            minimum = plan_min if args.code == "AN" and isinstance(plan_min, int) else 1
            next_code = steps[index + 1]["code"] if index + 1 < len(steps) else None
            on_disk = {"forge_data_folder": args.forge_data_folder, "skills_output_folder": args.skills_output_folder,
                       "sidecar": args.sidecar, "skill": skill} if args.code in ("AS", "AN") else {}
            try:
                decided = gate.gate(args.code, text, next_code=next_code, minimum=minimum, **on_disk)
            except Exception as e:  # noqa: BLE001 - an empty script loads, and fails here
                raise JournalError("gate-missing", f"{GATE.name}, or the forge-status.py it reads, cannot run from "
                                                   f"{GATE.parent}: {e}") from None
            decision = _checked_decision(decided, args.code)
        else:
            status, reason = ("halted", problem) if problem else envelopes_outcome(args.code, results)
        found, outputs = envelope_values(args.code, results)
    elif args.gate:
        decision = _gate_decision(_read_input(args.input_file), args.code)
    else:
        status = args.status
        given = _read_input(args.input_file) if args.reason == "-" else args.reason
        reason = ((given or "").strip() or None) if status == "halted" else None
        if status == "completed" and args.code in GATED:
            raise JournalError("gate-required", f"{args.code} has a gate: record it with --envelope and the "
                                                "envelope line it printed on stdin.")
        if status == "halted" and reason is None:
            raise JournalError("reason-missing", "A halted step needs --reason: the workflow's halt reason.")
    gate_values: dict = {}
    if decision is not None:
        status, reason, skipped, skip_reason = _decided(decision, steps, index, args.code, skill)
        gate_values = _gate_values(decision)
    # The envelope is the step's own record, so its values win over one typed with --set.
    values = {**_set_values(args.set or []), **found, **gate_values}
    need = HANDED_ON.get(args.code)
    if status == "completed" and need and need not in values:
        if not args.envelope:
            raise JournalError("handoff-missing", f"A completed {args.code} hands `{need}` to the next workflow: "
                                                  f"pass --set \"{need}=<value>\".")
        # The next workflow would start without its input.
        status, reason, skipped, skip_reason = "halted", "handoff-missing", [], None
    if _repairs_another_skill(journal, index, args.skills_output_folder):
        values.pop("skill_name", None)  # the later steps keep the skills they had before the test failed
    steps[index].update(status=status, reason=reason)
    for passed in skipped:
        steps[passed].update(status="skipped", reason=skip_reason)
    journal["data"].update(values)
    paths = list(dict.fromkeys([*outputs, *(args.output or [])]))
    journal["outputs"].extend({"code": args.code, "path": p} for p in paths)
    kept = {text for text in journal["warnings"] if isinstance(text, str)}
    journal["warnings"] += [text for text in dict.fromkeys(step_warnings(journal, steps[index], results))
                            if text not in kept]
    if status == "halted":
        journal["status"] = "halted"
    now = _now()
    journal["updated_at"] = _stamp(now)
    recorded = _indexed(steps, index)  # before a repair joins the plan at its place
    passed_over = [_indexed(steps, passed) for passed in skipped]
    line = None
    if looped:
        line = _after_step(journal, index, results[-1] if results else None, decision, args, _stamp(now))
    _stop_for_a_stack(journal, args, gate, skill if args.code in SKILL_TARGET_CODES else None,
                      _payload(args.code, results[-1]) if results else None)
    if journal["status"] != "halted":
        _test_each(journal)
    following = None if journal["status"] == "halted" else _first(steps, "pending")
    boundary = boundary_after(journal, index, following)
    # A split chain parks in the same write that records the step, so a session that ends here loses nothing.
    handoff = park(journal, now) if boundary == "handoff" else None
    _save(path, journal)
    # The step is saved: a parser that no longer loads loses nothing the chain ran.
    nxt = None if following is None else _entry(journal, following, skills=_load_parser().SKILLS, inputs=True)
    result = {"status": "ok", "journal": str(path), "recorded": recorded, "skipped": passed_over,
              "gate": decision, "next": nxt, "data": journal["data"], "boundary": boundary, "handoff": handoff}
    if line or _loop_of(journal) is not None:
        result["repair_line"] = line
    return result


def _claim_result_path(result_dir: Path, stamp: str) -> Path:
    """Create the per-run record, empty, under a name no run holds yet (-2, -3 ... on a clash)."""
    for n in range(1, 1000):
        path = result_dir / (f"{RESULT_STEM}-{stamp}.json" if n == 1 else f"{RESULT_STEM}-{stamp}-{n}.json")
        try:
            os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
        except FileExistsError:
            continue
        return path
    raise OSError(f"no free file name for {RESULT_STEM}-{stamp}.json")


def _write_result(result_dir: Path, record: dict, now: datetime) -> tuple[Path, Path]:
    try:
        result_dir.mkdir(parents=True, exist_ok=True)
        per_run = _claim_result_path(result_dir, now.strftime(FILE_STAMP_FORMAT))
        _write_json(per_run, record)
        latest = result_dir / f"{RESULT_STEM}-latest.json"
        _write_json(latest, record)
    except OSError as e:
        raise JournalError("write-failed", f"The pipeline result cannot be written to {result_dir}: "
                                           f"{e.strerror or e}") from None
    return per_run, latest


def result_record(*, run_id: str, now: datetime, alias, steps: list, outputs: list,
                  halt: str | None = None, warnings=()) -> dict:
    """The pipeline result in output-contract-schema.md's shape, with the steps in `summary`.

    `halt` is the reason of a chain recorded with no step: one that stopped
    before its journal started, or whose journal is lost. Its status is
    `failed`. `warnings` are the journal's, then what `finish` could not do.
    """
    halted = _first(steps, "halted")
    if halt is not None:
        status, halt_reason = "failed", halt
    else:
        status, halt_reason = pipeline_status(steps), None if halted is None else steps[halted]["reason"]
    return {
        "skill": "skf-forger",
        "status": status,
        "timestamp": _stamp(now),
        "run_id": run_id,
        "outputs": [{"type": "report", "path": o["path"]} for o in outputs if isinstance(o, dict) and o.get("path")],
        "summary": {
            "status": status,
            "halt_reason": halt_reason,
            "alias": alias,
            "steps": [dict(s) for s in steps],
        },
        "headless_decisions": [],
        "warnings": list(warnings),
    }


def _finished(record: dict, per_run: Path, latest: Path, kept: bool, action: dict, warnings: list) -> dict:
    result = {"status": "ok", "pipeline_status": record["status"], "halt_reason": record["summary"]["halt_reason"],
              "result_path": str(per_run), "latest_path": str(latest), "run_dir_kept": kept, **action}
    if warnings:
        result["warnings"] = warnings
    return result


def _finish_with_no_step(result_dir: Path, run_id: str, now: datetime, reason: str, warnings: list,
                         kept: bool = False) -> dict:
    record = result_record(run_id=run_id, now=now, alias=None, steps=[], outputs=[], halt=reason, warnings=warnings)
    per_run, latest = _write_result(result_dir, record, now)
    return _finished(record, per_run, latest, kept, dict.fromkeys(NEXT_ACTION_KEYS), warnings)


def cmd_finish(args) -> dict:
    now = _now()
    result_dir = Path(args.result_dir)
    given = _read_input(args.input_file) if args.halt_reason == "-" else args.halt_reason
    halt_reason = (given or "").strip() or None  # an empty text is no --halt-reason
    if args.journal is None:
        if halt_reason is None:
            raise JournalError("reason-missing", "Without --journal, finish records a chain that stopped before its "
                                                 "journal started: pass --halt-reason.")
        return _finish_with_no_step(result_dir, new_run_id(now), now, halt_reason, [])
    path = Path(args.journal)
    try:
        journal = load_journal(path)
    except JournalError:
        # The chain's state is lost, but its stop is still recorded: the
        # latest result must never stay the previous run's.
        run_id = _folder_run_id(path)
        if run_id is not None and _recorded(result_dir, run_id) is not None:
            raise JournalError("already-finished", f"The pipeline result of run {run_id} is already written.") from None
        lost = [f"journal_unreadable: {path.as_posix()}"]
        kept = run_id is not None and path.parent.is_dir()
        return _finish_with_no_step(result_dir, run_id or new_run_id(now), now, halt_reason or "journal-unreadable",
                                    lost, kept)
    warnings: list = list(journal["warnings"])
    steps = journal["steps"]
    line = (_loop_of(journal) or {}).get("line")
    stopped = next((s["code"] for s in steps if s["status"] in ("halted", "pending")), None)
    if line and not (stopped == "TS" and _several(journal)):  # an earlier skill's line, and this test has no pass
        warnings.append(line)
    if _first(steps, "halted") is None and (pending := _first(steps, "pending")) is not None:
        if halt_reason is None:
            raise JournalError("unfinished", f"Step {pending + 1} ({steps[pending]['code']}) is still pending and no "
                                             "step halted: record the step that stopped, or pass --halt-reason.")
        steps[pending].update(status="halted", reason=halt_reason)
        journal["status"] = "halted"
        journal["updated_at"] = _stamp(now)
        try:
            _save(path, journal)
        except JournalError as e:
            warnings.append(f"journal_not_saved: {e.message}")
    action = next_action(journal)
    record = result_record(run_id=journal["run_id"], now=now, alias=journal.get("alias"),
                           steps=steps, outputs=journal["outputs"], warnings=warnings)
    per_run, latest = _write_result(result_dir, record, now)
    kept = action["offer"] is not None
    if not kept:
        problem = _delete_run_folder(path, journal["run_id"])
        if problem:
            kept = True
            warnings.append(problem)
            record["warnings"] = list(warnings)
            try:
                _write_json(per_run, record)
                _write_json(latest, record)
            except OSError:
                pass  # the record stands without it; the output below still names the warning
    return _finished(record, per_run, latest, kept, action, warnings)


def _no_offer(why: str, message: str, warnings: list, journal: Path | None = None) -> dict:
    result = {"status": "none", "why": why, "message": message, "journal": None if journal is None else str(journal)}
    if warnings:
        result["warnings"] = warnings
    return result


def _moved_on(journal: dict, args) -> tuple[str, str] | None:
    """Why the journal's chain gets no offer, as (why, message), or None when it gets one."""
    later = _later_result(Path(args.result_dir), journal)
    if later:
        return "later-pipeline", f"A later pipeline ({later}) recorded its result."
    if next_action(journal)["offer"] is None:
        return "nothing-to-resume", "The journal's chain has nothing left to resume."
    skills = _several(journal) or [name for name in (_skill_name(journal),) if name]
    since = parse_time(journal.get("updated_at"))
    if not (skills and since):
        return None
    said = f"{', '.join(skills)} {'were' if len(skills) > 1 else 'was'}"
    parked = is_parked(journal)
    still = f" `{resume_prompt(journal)}` still resumes its parked chain." if parked else ""
    ran_ex = any(s["code"] == "EX" and s["status"] == "completed" for s in journal["steps"])
    if args.forge_data_folder and all(tested_after(Path(args.forge_data_folder), name, since) for name in skills):
        return "tested-after", f"{said} tested after the journal's last write.{still}"
    if args.skills_output_folder and not ran_ex and all(
            exported_after(Path(args.skills_output_folder), name, since, same_day=not parked) for name in skills):
        return "exported-after", f"{said} exported after the journal's last write.{still}"
    return None


def _chain(path: Path, journal: dict) -> dict:
    """A chain as `parked` and `chains` list it: what it is, its next action, and the prompt that resumes it."""
    action = next_action(journal)
    return {"run_id": journal["run_id"], "journal": str(path), "invocation": journal.get("invocation"),
            "skill_name": _offered_skill(journal, action),
            **{key: action[key] for key in ("offer", "kind", "route", "user_action", "halted_on", "resume_at")},
            "updated_at": journal.get("updated_at"), "prompt": resume_prompt(journal)}


def _offer(path: Path, journal: dict, parked: list, warnings: list, line: str | None = None) -> dict:
    action = next_action(journal)
    steps = journal["steps"]
    at = action["resume_at"]["index"]
    result = {
        "status": "offer",
        **action,
        "run_id": journal["run_id"],
        "journal": str(path),
        # When the chain started and the journal's last write: an `interrupted` chain may still run elsewhere.
        "started_at": journal.get("started_at"),
        "updated_at": journal.get("updated_at"),
        "invocation": journal.get("invocation"),
        "alias": journal.get("alias"),
        "skill_name": _offered_skill(journal, action),
        "remaining": [_indexed(steps, i) for i in range(at, len(steps))],
        "args": journal["args"],
        "data": journal["data"],
        "parked": parked,
        # After a compaction the session that parked the chain ends on it. Any other chain's offer stays as 14.1's.
        **({"handoff": _handoff(journal)} if is_parked(journal) and _loop_of(journal) is not None else {}),
        **({"repair_line": line} if line else {}),
    }
    if warnings:
        result["warnings"] = warnings
    return result


def _label(journal: dict) -> str:
    """The chain in a few words: its skill, or its invocation while no step has named one."""
    return _skill_name(journal) or " ".join(str(journal.get("invocation")).split())


def _stopped(chain: dict) -> str:
    """How a listed chain stopped, in words."""
    if chain["kind"] == "interrupted":
        return f"cut off mid-step or still running in another session, last write {chain['updated_at']}"
    return "parked" if chain["kind"] == PARKED else "halted"


def _choose(found: list, warnings: list) -> dict:
    """Several parked chains and no run id: which one to resume is the user's to say."""
    chains = [_chain(*chain) for chain in found]
    parked = [journal["run_id"] for _, journal in found if is_parked(journal)]  # what made cmd_resume call this
    each = "; ".join(f"{c['run_id']} ({c['skill_name'] or _label(journal)}, {_stopped(c)}: {c['route']})"
                     for c, (_, journal) in zip(chains, found))
    result = {"status": "choose",
              "message": f"{len(parked)} parked chains wait to be resumed.",
              "user_action": f"name the chain to resume by its run id, as in `/skf-forger resume {parked[0]}` "
                             f"(a script adds --headless): {each}",
              "chains": chains}
    if warnings:
        result["warnings"] = warnings
    return result


def _look_again(journal: dict, args) -> str | None:
    """What an offer takes from the disk: whether the stack it asks for was built again, which leaves the user nothing
    to do (`done`, which no journal keeps), and _drop_replaced, whose line it returns."""
    if _built_again(journal, args):
        journal["rebuild"]["done"] = True
    return _drop_replaced(journal, args)


def _resume_run(run_id: str, args) -> dict:
    """The offer of the one chain the caller named, whatever ran since it stopped."""
    if not _RUN_ID_RE.fullmatch(run_id):
        return _no_offer("no-journal", f"{run_id!r} is not a run id, such as 20261001T120000Z-3f9a1c2e.", [])
    path = Path(args.run_root) / f"{RUN_PREFIX}{run_id}" / JOURNAL
    try:
        journal = load_journal(path)
    except JournalError:
        if path.exists():
            return _no_offer("no-journal", f"The journal of run {run_id} cannot be read.",
                             [f"journal_unreadable: {path.as_posix()}"])
        record = _recorded(Path(args.result_dir), run_id)
        return _no_offer("no-journal", f"Run {run_id} left no journal." if record is None else
                         f"Run {run_id} ended with the pipeline result {record.get('status')} and left no journal.", [])
    if next_action(journal)["offer"] is None:
        return _no_offer("nothing-to-resume", "The journal's chain has nothing left to resume.", [], path)
    return _offer(path, journal, [], [], _look_again(journal, args))


def cmd_resume(args) -> dict:
    if getattr(args, "run_id", None) is not None:  # forge-status.py passes no run id
        return _resume_run(args.run_id, args)
    warnings: list = []
    found = _journals(Path(args.run_root), warnings)
    if not found:
        return _no_offer("no-journal", "No stopped pipeline left a journal.", warnings)
    # The newest journal's chain, as one chain alone is offered, and every parked one behind it.
    why = None
    lines = {path: _look_again(journal, args) for path, journal in found}
    offered = []
    for path, journal in [found[0], *(f for f in found[1:] if is_parked(f[1]))]:
        moved_on = _moved_on(journal, args)
        if moved_on is None:
            offered.append((path, journal))
        elif why is None:
            why = (*moved_on, path)
    if not offered:
        return _no_offer(why[0], why[1], warnings, why[2])
    if sum(is_parked(journal) for _, journal in offered) > 1:
        return _choose(offered, warnings)
    return _offer(*offered[0], [_chain(*chain) for chain in offered[1:]], warnings, lines[offered[0][0]])


def _drop_replaced(journal: dict, args) -> str | None:
    """Drop the loop's Update Skill step a chain stopped at when the skill's newest finished test is not the one the
    repair came from: its gap ids are of another report. Returns the line that says so, or None.

    The newest test is the one Update Skill would find, through the same script and for the version `active` names. The
    Test Skill step after the dropped one then tests the skill as it is. The step's round goes with it, unless the
    package its test read has changed since, or cannot be read: the repair may have run then, in a session that ended
    before `step` recorded it, so it counts, or a chain cut off each time would never reach MAX_REPAIRS. Which gaps it
    edited is not known (none, when a person changed the package), so the round loses its `todo` and bars no gap from
    the next repair. One newest test drops one repair only, or a report dated in the future would have the chain test
    for ever: that report goes under `ahead`, which next_action asks the user to move and no journal keeps. The caller
    saves the journal.
    """
    steps, loop = journal["steps"], _loop_of(journal)
    at = next((i for i, s in enumerate(steps) if s["status"] in ("pending", "halted")
               and any(flag.startswith("--only=") for flag in s["flags"])), None)
    if at is None or not (loop and loop["rounds"] and args.forge_data_folder and args.skills_output_folder):
        return None
    skill, test = str(steps[at]["target"]), loop["rounds"][-1].get("test")
    active = Path(args.skills_output_folder) / skill / "active"
    if not (FINDER.is_file() and os.path.lexists(active)):
        return None  # a step that stays is still refused by Update Skill when its ids are of another test
    version = Path(os.path.realpath(active)).name
    newest = _load_sibling("skf_find_test_report", FINDER, "finder-missing").find_test_report(
        Path(args.forge_data_folder), skill, version)["run_id"] or f"none of {version}"
    if newest in (test, loop.get("replaced_by")):
        if newest > str(test) and _RUN_TIME_RE.match(newest):
            journal["ahead"] = f"test-report-{skill}-{newest}.md"
        return None
    step = steps.pop(at)
    if step["status"] == "halted":
        journal["history"].append({"code": "US", "reason": step["reason"], "repair": None, "at": _stamp(_now())})
    package = _load_loop().tested_hash(skill, test, args.forge_data_folder, args.skills_output_folder)
    *before, last = loop["rounds"]
    counts = package is None or package != last.get("package")
    journal["repair"] = {**loop, "replaced_by": newest, "rounds": [*before, *([{**last, "todo": []}] if counts else [])]}
    why = ("the active version has no finished test yet" if newest.startswith("none") else
           "a newer test replaced the one it came from" if newest > str(test) else
           "the active version's newest test is not the one it came from")
    if counts:
        why += (f"; the package {'changed since' if package else 'cannot be compared with the one of'} that test, so it "
                "counts as a repair")
    return f"repair: dropped, since {why}; the skill is tested again first"


def _left_parked(path: Path, journal: dict, now: str) -> str | None:
    """The warning of a headless pick that named no run: the chain it took, and each other one parked at `now` with the
    prompt that resumes it; None when no other chain is. It is read when the chain ends, so it says when it was true."""
    others = [other for other_path, other in _journals(path.parent.parent, [])
              if is_parked(other) and other_path.parent.name != path.parent.name]
    if not others:
        return None
    waiting = ", ".join(f"{_label(other)}: `{resume_prompt(other)}`" for other in others)
    return (f"{TOOK_NEWEST}: no run id was given, so `resume` took the chain on offer that started last, "
            f"{journal['run_id']} ({_label(journal)}); parked at that time, {now}: {waiting}")


def cmd_reopen(args) -> dict:
    path = Path(args.journal)
    journal = load_journal(path)
    line = _drop_replaced(journal, args)
    journal.pop("ahead", None)
    offer = offer_for(journal)
    if offer is None:
        raise JournalError("nothing-to-resume", "The journal's chain has nothing left to resume.")
    if _built_again(journal, args) is False:
        skill, reason = journal["rebuild"]["skill"], journal["steps"][offer["halted_on"]]["reason"]
        mapped = (f" If its provenance map is back, start `maintain {skill}` again."
                  if _reason_key(reason) == "no-baseline" else "")
        raise JournalError("not-built-again", f"{skill} was not built again since this chain stopped: "
                                              f"{_user_action(journal, REBUILD)}, then resume.{mapped} To go on with "
                                              "the stack as it is, or with a new build that kept its old "
                                              f"`generation_date`, start a new chain, such as `TS[{skill}] EX`.")
    rebuild = journal.pop("rebuild", None)
    parser = _load_parser()  # before anything changes: a reopen that fails leaves the offer as it was
    skills = parser.SKILLS
    steps = journal["steps"]
    now = _stamp(_now())
    halted, at = offer["halted_on"], offer["resume_at"]
    step = steps[halted]
    if step["status"] == "halted" or is_parked(journal):  # not one cut off, nor a halt _drop_replaced took off the plan
        row = {"code": step["code"], "reason": step["reason"], "repair": offer["repair"], "at": now}
        journal["history"].append(row)
        if at == halted:
            step.update(status="pending", reason=None)
        elif _reason_key(step["reason"]) == "critical":
            step["status"] = "completed"  # AS CRITICAL: the review stands in for the audit's go-ahead
        for passed in steps[halted:at]:
            if passed["status"] != "completed":
                passed.update(status="skipped", reason=REBUILD)  # Create Stack Skill ran in its place
        loop = _loop_of(journal)
        if loop and loop["stop"] and any(s["code"] == "TS" for s in steps[at:]):  # no test runs on a loop that is over
            if offer["repair"] and USER_ACTIONS[offer["repair"]]:
                row["loop"], journal["repair"] = loop, _load_loop().new_loop()
            else:  # no person went on: what it repaired still counts, so a script never gets a third repair
                journal["repair"] = _load_loop().resumed(loop, offer["repair"] in REPAIR_STEPS)
    if rebuild:
        given = _skill_in(_worked_on(journal, halted), args.skills_output_folder)
        for later in steps[at:]:
            if _skill_in(later["target"], args.skills_output_folder) == given:
                later["target"] = rebuild["skill"]  # a path may name the version the stack had
        # An update passed over would have handed the stack on. A test or an audit hands no skill on.
        if (any(passed["code"] == "US" for passed in steps[halted:at])
                or _skill_in(_skill_name(journal), args.skills_output_folder) == given):
            journal["data"]["skill_name"] = rebuild["skill"]
    skill = _skill_name(journal)
    if offer["repair"] in REPAIR_STEPS:
        code, flags = REPAIR_STEPS[offer["repair"]]
        steps.insert(at, _step_entry(code, target=_to_repair(journal, halted), flags=flags))
    first = steps[at]
    # A parked chain keeps the values its steps handed on, so its steps stay as one session left them.
    if (first["code"] in SKILL_TARGET_CODES and first["target"] is None and skill and offer["kind"] != "handoff"
            and not _several(journal)):
        first["target"] = skill  # no step before it hands the skill on in this run
    _as_typed(journal, at, parser.parse_pipeline(str(journal.get("invocation")))["plan"])
    _test_each(journal)
    journal["status"] = "running"
    journal["updated_at"] = now
    journal["sessions"] = _session_policy(args.sessions, journal.get("one_session") is True,
                                          journal.get("split") is True)
    warning = _left_parked(path, journal, now) if args.newest else None
    if args.newest:
        # what an earlier pick left parked may have ended since; the line of a chain that made several skills stays
        journal["warnings"] = [*([warning] if warning else []),
                               *(text for text in journal["warnings"] if not str(text).startswith(TOOK_NEWEST))]
    _stop_for_a_stack(journal, args)
    _save(path, journal)
    stopped = journal["status"] == "halted"
    run = [] if stopped else [i for i in range(at, len(steps)) if steps[i]["status"] == "pending"]
    result = {"status": "ok", "journal": str(path), "offer": offer["offer"], "repair": offer["repair"],
              "alias": journal.get("alias"), "skill_name": skill, "sessions": journal["sessions"],
              "run": [_entry(journal, i, skills=skills) for i in run],
              "next": _entry(journal, run[0], skills=skills, inputs=True) if run else None,
              "args": journal["args"], "data": journal["data"]}
    if warning:
        result["warnings"] = [warning]
    if line:
        result["repair_line"] = line
    return result


def cmd_handoff(args) -> dict:
    path = Path(args.journal)
    journal = load_journal(path)
    if journal.get("status") != "running":
        raise JournalError("not-running", f"The journal is {journal.get('status')}, not running: only a running "
                                          "chain parks at a session boundary.")
    steps = journal["steps"]
    if _first(steps, "halted") is not None or _first(steps, "pending") is None:
        raise JournalError("nothing-to-park", "The chain has no step left to run in a new session.")
    if _first(steps, "completed") is None:
        raise JournalError("nothing-to-park", "No step of the chain has run yet: start it in the new session.")
    handoff = park(journal, _now())
    _save(path, journal)
    return {"status": "ok", "journal": str(path), "handoff": handoff}


def cmd_discard(args) -> dict:
    path = Path(args.journal)
    try:
        run_id = load_journal(path)["run_id"]
    except JournalError:
        run_id = _folder_run_id(path)  # a journal that no longer loads can still be discarded
        if run_id is None:
            raise
    problem = _delete_run_folder(path, run_id)
    if problem:
        raise JournalError("not-deleted", problem)
    return {"status": "ok", "journal": str(path), "run_dir": str(path.parent), "deleted": True}


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pipeline-journal",
        description=(
            "The forger's pipeline journal (references/pipeline-mode.md): start it from the "
            "invocation, record each step, write the pipeline result, and work out the resume "
            "or repair offer a stopped chain leaves."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = parser.add_subparsers(dest="command", required=True)

    start = sub.add_parser("start", help="Parse the invocation on stdin and create the run folder and its journal.")
    start.add_argument("--run-root", required=True, help="The folder that holds the runs' folders.")
    start.add_argument("--sessions", choices=SESSION_POLICIES, default="single",
                       help="How the chain spreads over sessions (Sessions in the module docstring).")
    start.add_argument("--input-file", metavar="PATH", help="Read the invocation in this UTF-8 file, not on stdin.")
    start.set_defaults(func=cmd_start)

    step = sub.add_parser("step", help="Record the step the chain just finished.")
    step.add_argument("--journal", required=True, help="The journal `start` created.")
    step.add_argument("--code", required=True, type=str.upper, help="The code of the step that finished.")
    how = step.add_mutually_exclusive_group(required=True)
    how.add_argument("--envelope", action="store_true",
                     help="Read the envelope line the workflow printed on stdin and record the step from it: the "
                          "gate's rules for AN, TS, AS and VS, the envelope's status for the others.")
    how.add_argument("--gate", action="store_true",
                     help="Read the JSON pipeline-gate.py printed for the step on stdin and record its decision.")
    how.add_argument("--status", choices=STATUS_CHOICES, help="How a step with no envelope line to read ended.")
    step.add_argument("--reason", help="The halt reason, with --status halted; '-' reads it on stdin.")
    step.add_argument("--input-file", metavar="PATH",
                      help="Read what --envelope, --gate or `--reason -` reads in this UTF-8 file, not on stdin.")
    step.add_argument("--set", action="append", metavar="NAME=VALUE",
                      help="A value the step hands the next, by its Data Flow name (skill_name, brief_path, "
                           "architecture_doc_path); an envelope's value wins over it.")
    step.add_argument("--output", action="append", metavar="PATH",
                      help="A result or report path the step's envelope names.")
    step.add_argument("--forge-data-folder",
                      help="With the next one, after every workflow: stop before a US whose skill is a stack, and "
                           "have the offer name SS. "
                           "With --envelope after TS and US in a chain with --repair=gaps, where the repair loop reads "
                           "this folder and the next: the forge data folder. "
                           "With --envelope after AS: the forge data folder (test and audit records), which the gate "
                           "reads with the next two and the journal's skill to name SS in place of US for a stack "
                           "skill (after an AN redirect too) and to skip `US TS EX` of a skill that is "
                           "current; each of those codes passes over the step it matches, in that order, while that "
                           "step works on the same skill.")
    step.add_argument("--skills-output-folder", help="The skills output folder, read with the one before.")
    step.add_argument("--sidecar", help="With --envelope after AS: the forger's sidecar folder (forge-tier.yaml, "
                                        "preferences.yaml).")
    step.set_defaults(func=cmd_step, usage_error=step.error)

    finish = sub.add_parser("finish", help="Write the pipeline result; delete the run folder when nothing is left.")
    finish.add_argument("--result-dir", required=True, help="The folder of the pipeline result files (the sidecar).")
    finish.add_argument("--journal", help="The run's journal; omitted for a chain that stopped before it started.")
    finish.add_argument("--halt-reason", help="Why the chain stopped, when no step call recorded it; '-' reads it on "
                                              "stdin, where an empty text is no reason.")
    finish.add_argument("--input-file", metavar="PATH",
                        help="Read the reason of `--halt-reason -` in this UTF-8 file, not on stdin.")
    finish.set_defaults(func=cmd_finish)

    resume = sub.add_parser("resume", help="The resume or repair offer a stopped chain leaves: the newest journal's, "
                                           "or, with several parked chains, the list to choose from.")
    resume.add_argument("--run-root", required=True, help="The folder that holds the runs' folders.")
    resume.add_argument("--result-dir", required=True, help="The folder of the pipeline result files (the sidecar).")
    resume.add_argument("--forge-data-folder", help="Where test results live: a later test drops the offer.")
    resume.add_argument("--skills-output-folder", help="Where the export manifest lives: a later export drops the offer.")
    resume.add_argument("--run-id", help="Offer the chain of this run alone, whatever ran since it stopped.")
    resume.set_defaults(func=cmd_resume)

    reopen = sub.add_parser("reopen", help="Apply the accepted offer and print the steps still to run.")
    reopen.add_argument("--journal", required=True, help="The journal `resume` named.")
    reopen.add_argument("--sessions", choices=SESSION_POLICIES, default="single",
                        help="How this session runs the rest of the chain (Sessions in the module docstring).")
    reopen.add_argument("--forge-data-folder",
                        help="With the next one: drop a repair whose test is no longer the newest and test again "
                             "first, stop before a US whose skill is a stack, and refuse a stack that was to be "
                             "built again and was not.")
    reopen.add_argument("--skills-output-folder", help="The skills output folder, read with the one before.")
    reopen.add_argument("--newest", action="store_true",
                        help="The headless pick named no run id and took the newest chain: warn of each other chain "
                             "that waits parked, here and in the pipeline result.")
    reopen.set_defaults(func=cmd_reopen)

    handoff = sub.add_parser("handoff", help="Park a running chain at a session boundary the user accepted.")
    handoff.add_argument("--journal", required=True, help="The journal `start` created.")
    handoff.set_defaults(func=cmd_handoff)

    discard = sub.add_parser("discard", help="Delete a stopped chain's run folder, so its offer is made no more.")
    discard.add_argument("--journal", required=True, help="The journal the offer named.")
    discard.set_defaults(func=cmd_discard)
    return parser


def _force_utf8(*streams) -> None:
    """Reconfigure the output streams to UTF-8 (a Windows console uses cp1252)."""
    for stream in streams:
        if hasattr(stream, "reconfigure"):
            errors = getattr(stream, "errors", None)
            if errors is None:
                stream.reconfigure(encoding="utf-8")
            else:
                stream.reconfigure(encoding="utf-8", errors=errors)


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    if args.command == "step" and args.reason == "-" and args.status is None:
        args.usage_error("argument --reason: '-' reads the reason on stdin, which --envelope and --gate read too: "
                         "give it with --status halted")
    try:
        result = args.func(args)
    except JournalError as e:
        print(json.dumps({"status": "error", "error": e.error, "message": e.message, "retry": e.error in RETRYABLE},
                         indent=2))
        return 1
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    _force_utf8(sys.stdout, sys.stderr)
    sys.exit(main())
