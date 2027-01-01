# Pipeline Contracts

## Overview

Pipelines chain multiple SKF workflows in sequence. The forger orchestrates the chain, passing data between workflows via filesystem artifacts and validating output contracts at each transition.

## Syntax

The forger recognizes pipeline invocations when the user provides multiple workflow codes:

```
QS[cocoindex] TS EX                          # space-separated codes, the first code's input in brackets
QS[cocoindex] -> TS -> EX                    # arrow-separated (equivalent)
AN[https://github.com/honojs/hono] CS TS EX  # a project path in AN's bracket
QS[cocoindex] TS[min:80] EX                  # with circuit breaker threshold
```

The forger also accepts common pipeline aliases:

| Alias | Expands To | Description |
|-------|-----------|-------------|
| `forge-auto` | `AN[auto] BS[auto] CS TS[min:90] EX` | Zero-ceremony auto-compile pipeline (bare repo/doc URL → verified skill) |
| `forge` | `BS CS TS EX` | Full skill creation pipeline (brief through export) |
| `forge-quick` | `QS TS EX` | Quick skill pipeline |
| `maintain` | `AS US TS EX` | Maintenance cycle (audit → update → test → export) |

**Deprecated alias:** `deepwiki` resolves to `forge-auto` (renamed to avoid collision with the DeepWiki MCP; the pipeline auto-forges a verified skill and does not call that MCP). It still works but emits a one-time deprecation notice.

**Setup first:** `SF` before an alias, as in `SF forge-auto <repo-or-doc-url>`, runs Setup Forge, then the alias's chain. The alias keeps its threshold (forge-auto's `TS[min:90]`), and its arguments go to the workflow after SF. `SF deepwiki <url>` works too, and `SF onboard` stops as `onboard` does.

**Note:** `campaign` is a standalone workflow invoked via `@Ferris campaign`, not a pipeline alias. It orchestrates its own multi-stage pipeline internally with dependency tracking and resume.

## Pipeline Rules

1. **Left to right execution**: each workflow completes before the next begins
2. **Headless implied**: pipelines activate `{headless_mode}` automatically for all workflows in the chain (the user already committed to the sequence)
3. **Data forwarding**: the forger resolves output-to-input mapping between adjacent workflows (see Data Flow table)
4. **Circuit breakers**: if a workflow's output fails its quality check, the pipeline halts with a summary of what completed and what remains
5. **Error halts propagate**: if any workflow hard-halts, the pipeline stops immediately
6. **Progress reporting**: the forger reports completion of each workflow before starting the next
7. **A missing result line halts**: a workflow that printed no envelope line has no result to read, whatever the process exit code: it was cut off, or could not write its result, so the pipeline halts with `no-result` (SF: with the line it did display, or `no-result` when it displayed none), and the forger never reads a `-latest.json` file in its place

## Pipeline Arguments

An alias takes its arguments after it, and they go, in order, to the inputs of the alias's first workflow: `forge-auto <repo-or-doc-url>` gives AN its `project_path`, `forge <repo-url-or-path> <skill-name>` gives BS its `target_repo` and `skill_name`, `forge-quick <package-or-url>` gives QS its `target`, and `maintain <skill>` gives AS its `skill_name`. The forger's `parse-pipeline.py` script binds them and returns them as `args`. A missing or left-over argument, a flag the pipeline does not take, or a `--pin` with no value stops the pipeline before any workflow runs.

Pipeline-level arguments (e.g., `--pin <version>`) are passed to the first workflow's data context. The workflow decides how to consume them. For the `forge-auto` pipeline, `--pin` flows to AN, where `step-auto-scope.md §0b` uses it for pin resolution.

`--split-sessions` and `--one-session` are switches, not inputs: no workflow takes them. `--split-sessions` runs one workflow per session (Sessions, below). `--one-session` runs the whole chain in the session that starts it, which every chain already does unless it carries `--split-sessions`, and skips the fresh-session advice or question of an interactive chain; it wins when both are given. `parse-pipeline.py` returns them as `split` and `one_session`, never in `args`.

`--repair=gaps` is a switch too, and returns as `repair`: the chain repairs the blocking gaps its test finds and tests again (Repair Loop, below). The value says what is repaired, so `--repair` alone and any other value stop the pipeline before any workflow runs, with a line that names the one value (`repair_refused`, which like `repair` is in the parse's output only when a `--repair` was given). So does the switch on a chain with no TS step or with several, and on one where QS or SS comes before TS, since Update Skill repairs neither a quick skill nor a stack skill from a test report.

## Sessions

A context window holds one large workflow, not a chain of them: a Create Skill session alone reaches auto-compaction, and Create Skill plus Test Skill in one session ends a few percent short of it. So the forger runs a chain under one of four session policies, which `pipeline-journal.py start` and `reopen` take with `--sessions` and the journal keeps as `sessions`:

| Policy | When | How the chain runs |
| --- | --- | --- |
| `split` | an invocation that carries `--split-sessions` | one workflow per session: after each step that leaves a next one, the `step` call parks the journal (`status` `handoff`) and the session ends on the handoff line; a new session resumes the chain from the journal, with no context carried over |
| `advice` | an interactive start (the default) | every workflow in this session; after a Create Skill whose next step is Test Skill, the forger says in two sentences why a fresh session helps and how to get one next time (set `offer_fresh_session: true` to be offered one there, or, for a script, start the chain with `--split-sessions`), then goes on without waiting, so the chain never stops there |
| `offer` | an interactive start with `offer_fresh_session: true` in `preferences.yaml` (opt-in) | every workflow in this session, but after a Create Skill whose next step is Test Skill, the forger offers to go on in a fresh session: the user's yes parks the chain (`pipeline-journal.py handoff`) and gives the line to paste, `/skf-forger resume <run_id>`; a no, the default, goes on here |
| `single` | a headless start (`--headless`, `-H`, or `headless_mode: true`), or an invocation that carries `--one-session` | every workflow in this session, as SKF 14.0 ran every chain |

A headless chain runs `single` through 14.x, so a caller that runs a whole chain in one `claude -p` call gets the whole chain and its pipeline result; Skill Forge 15.0 plans to make `split` the headless default. The split is static: it never depends on how full the context is, which a workflow cannot read. A parked session's last line is the handoff line `pipeline-journal.py` builds, which names the prompt that resumes the chain:

```text
SKF_PIPELINE_HANDOFF_JSON: {"status": "handoff", "run_id": "20261001T120000Z-3f9a1c2e", "resume_at": "TS", "remaining": ["TS", "EX"], "prompt": "/skf-forger resume 20261001T120000Z-3f9a1c2e --headless"}
```

The forger never starts a session itself: the caller runs `prompt` in a new session (for example `claude -p "/skf-forger resume 20261001T120000Z-3f9a1c2e --headless"`), and does so again after each handoff line until a session ends without one. The prompt names the chain's run, so any number of chains can be parked at once and each prompt resumes its own. The chain's last session writes the pipeline result as a chain in one session does, with the same keys and statuses.

## Data Flow

How outputs from one workflow become inputs to the next:

| From | To | Data Passed | How |
|------|-----|------------|-----|
| AN | BS | `brief_path` from generated brief | Forger passes the `brief_path` from AN's output to BS[auto], which loads and enriches the brief |
| AN | CS | `skill-brief.yaml` paths from generated briefs | Forger passes each `brief_path` written by AN to CS; in batch mode, CS processes all sequentially |
| BS | CS | `skill-brief.yaml` path | Forger passes the brief path written by BS as `brief_path` to CS |
| CS | TS | skill name (derived from brief) | Forger passes the `skill_name` from the completed CS to TS. After a CS that compiled several briefs, a TS that comes next and whose bracket names no skill (`TS`, `TS[min:90]`) becomes one TS step for each skill, in the order of the briefs, so each has its own test, verdict and repair |
| CS | EX | skill name | Same: forger resolves the created skill's name, or the names of several, which EX exports in one run |
| TS | EX | skill name + settled verdict | EX runs only when TS settled PASS (`next_workflow` is `export-skill`); FAIL, INCONCLUSIVE and pass-with-drift halt the pipeline before EX, with the verdict as the halt reason |
| QS | TS | skill name (from `repo_name`) | Forger passes the quick-skill's output name to TS. TS tests the version `active` names: QS runs headless here, so when `active` names another workflow's build QS keeps it there (`summary.active_pointer` `kept-prior-active`) and TS tests that build, not the quick skill |
| QS | EX | skill name | Same, so EX then exports the build `active` names |
| AS | US | skill name + drift severity + route + upstream ref | The forger's gate reads the drift severity (`drift_score`) and the route (`next_workflow`) from the envelope AS printed. CLEAN skips US unless `next_workflow` is `update-skill` (`create-stack-skill` for a stack), which AS sets when upstream moved past the ref the skill was built from (`upstream_moved`). For a stack skill the journal stops the chain before a US that follows another step, when it knows the stack by its name or by the path that step was given (Repair Routes, `rebuild-stack`). AS then hands on its `upstream_ref`: the gate prints it as `handoff.target_ref`, `pipeline-journal.py step --envelope` records it, and US takes it as `--target-ref`, so the update reads the ref the audit found. Given the forge data folder, the skills folder, the sidecar and the skill, a CLEAN audit with no upstream move also passes over TS and EX when the skill is current (its active version passed its test and is exported, with no drift on record) and `forge-tier.yaml` has not changed since that test, nor `preferences.yaml`, whose `tier_override` sets the tier TS runs at: the gate's `skip` is then `US TS EX`, with the reason `current`, and the journal passes over TS and EX only where they come right after US, and no step whose bracket names another skill |
| US | TS | skill name | Forger passes the `skill_name` US updated to TS: the skill `maintain` names, or the one a repair updates |
| VS | RA | architecture doc path | Already known from VS invocation |
| RA | SS | refined architecture doc path | Forger passes the `refined_path` from `SKF_REFINE_ARCHITECTURE_RESULT_JSON` as SS's `architecture_doc_path`, which runs SS in compose mode |
| SS | TS | skill name | Forger passes the `skill_name` from `SKF_STACK_RESULT_JSON` to TS |
| SS | EX | skill name | Same: the `skill_name` from `SKF_STACK_RESULT_JSON` |

## Circuit Breakers

Circuit breakers halt the pipeline when a workflow's output doesn't meet a quality threshold. The forger records each step with `pipeline-journal.py step --envelope`, from the result envelope line the workflow printed. For AN, TS, AS and VS it runs the gate's rules (its `pipeline-gate.py`) on that line, which apply these rows (a field name after a slash is its spelling in the workflow's result record) and answer continue, skip or halt with a reason. For every other workflow it reads the line's `status` (`skf_setup.status` for SF, `skf_update.status` for US): `success` goes on, and for US so do `no-changes`, `detect-only` and `dry-run`; the CS and EX rows name the statuses that halt with a reason of their own; and any other status halts with the envelope's `halt_reason`, else the status followed by `: <error.reason>` when the envelope names one.

| Workflow | Check | Default Threshold | Halt Condition |
|----------|-------|-------------------|----------------|
| AN | recommended units count (`unit_counts.confirmed`) | min: 1 | Fewer units than the minimum (by default, zero skillable units found) |
| CS | compilation success (`status`) | `success` | Hard error during compilation (`failed`), or a skill compiled with no exports: `partial` halts with `zero-exports` |
| EX | export (`status`) | `success` | Hard error during export (`error`), or a `--dry-run` that wrote nothing: `dry-run` halts with `dry-run` |
| TS | settled verdict (`verdict` / `summary.result`, with `next_workflow`) | TS's own: `TS[min:N]` reaches TS as `--threshold=N`, else a `default_threshold` override, else the per-pipeline defaults (see init.md §1b) | Any verdict but PASS, reported as the halt reason: FAIL (including a FAIL that a post-score cap forced although the score clears the threshold), INCONCLUSIVE or pass-with-drift. TS owns its score, caps and 80% floor: a score between 80% and a higher threshold that TS settles as a fallback PASS continues |
| AS | drift severity (`drift_score` / `summary.severity`) with the route (`next_workflow` / `summary.next_workflow`) | not CRITICAL | CRITICAL drift found (CLEAN skips a US that comes next, unless `next_workflow` is `update-skill`, or `create-stack-skill` for a stack: upstream moved, so the chain still goes on to US, before which it stops for a stack; with no upstream move it skips TS and EX too, where they come right after US, when the skill is current and `forge-tier.yaml` has not changed since its test, nor `preferences.yaml`) |
| VS | coverage (`coverage_percentage` / `summary.coveragePercentage`) with the overall verdict (`overall_verdict` / `summary.overallVerdict`) | coverage above 0% | Zero coverage (`zero-coverage`): VS verified none of the architecture's technologies. Every verdict with coverage continues, NOT_FEASIBLE included, since RA takes each Blocked integration as a critical issue |

Override syntax: `TS[min:80]` sets the test-skill threshold to 80 for this pipeline run (the forger passes it to TS as `--threshold=80`), and `AN[min:2]` asks AN for at least two units.

### Bracket Syntax

Brackets after a workflow code (`CODE[value]`) are parsed as follows:

- **Circuit breaker override**: `min:N` where N is a number, on AN or TS (the override syntax above), e.g. `TS[min:80]`
- **Mode flag**: `auto`, e.g., `AN[auto]` activates auto mode for that workflow. The workflow's first step reads the flag from pipeline data context and routes to the appropriate auto-mode step file.
- **Target argument**: any other value, e.g., `CS[cocoindex]` passes "cocoindex" as the target to CS

The keywords `min` and `auto` match in any case (`TS[MIN:80]`). A bracket that starts like `min` but is not `min:<number>` (`TS[min:80%]`, `TS[min=80]`) is malformed: the pipeline stops before any workflow runs rather than pass it on as a target.

Only AN (a unit count) and TS (a test threshold) take `min:N`. CS, AS and VS have circuit breakers with no number to set, so a `min:N` on them, as on any other code, is ignored, and the forger warns about it. Target arguments are valid for any workflow that accepts a named input (CS, QS, US, etc.). A bracket holds one value, so a chain led by BS gets its target and skill name only as `forge <repo-url-or-path> <skill-name>`, and RS and DS, which need more than one input, run on their own, outside a chain: `parse-pipeline.py` reports each as the chain's `first_input`.

## Pipeline State

The forger keeps a chain's state on disk, never only in the conversation, so a closed session, a killed terminal or a compacted context loses nothing. Its `pipeline-journal.py` script writes the state, and nothing else does: a journal, `pipeline-journal.json`, in the run's own folder `{project-root}/_bmad-output/.skf-run/skf-forger-<run_id>/`, written when the chain starts, after every workflow, and when a resume picks the chain up again.

| Field | What it holds |
| --- | --- |
| `journal_version` | `1` |
| `run_id` | the UTC time the chain started and a random suffix (`20261001T120000Z-3f9a1c2e`), also the run folder's suffix |
| `status` | `running` from the start, `halted` once a step halted, `handoff` while the chain waits at a session boundary for a new session; a chain cut off mid-step stays `running` |
| `started_at`, `updated_at` | the UTC times of the journal's first and last write |
| `invocation` | the whole invocation the chain started from |
| `alias` | the pipeline alias name (`forge-auto`, `forge`, `forge-quick`, `maintain`), or null for an ad-hoc sequence |
| `args` | the first workflow's inputs, the parse's `args` (`project_path`, `pin` ...) |
| `steps` | one entry per workflow, in plan order |
| `data` | each value a workflow handed the next, by its Data Flow name (`skill_name`, `brief_path` ...); a name one call gave twice holds a list |
| `outputs` | each result or report path a workflow's envelope named, with its code |
| `history` | each stop a resume or repair picked up again, but a chain cut off mid-step: a halt with its code, reason, repair and time, and a session boundary with the code of the step the chain parked at (TS for a repair dropped at the boundary, the step the chain goes on at), a null reason and repair, and the time; a FAIL the repair loop repaired has the row a repair by `resume` leaves, a repair that halted and was then dropped (Repair Loop, below) has one too, and a stop that ended a loop holds its `repair` object as `loop` once a person's go-ahead started a new one |
| `sessions` | the session policy (Sessions) the current session runs the chain under: `split`, `advice`, `offer` or `single` |
| `one_session` | true when the invocation carried `--one-session`, which keeps `single` at every resume |
| `split` | true when the invocation carried `--split-sessions`, which keeps `split` at every resume unless `one_session` is true |
| `handoffs` | each session boundary the chain crossed: the step it parked at (`index`, `code`) and when (`at`) |
| `warnings` | what the last headless `resume` with no run id left parked when it took this chain, and the `repair:` line of a chain that made several skills (Repair Loop, below), for the pipeline result's `warnings`; and, for the same place, each warning a workflow's envelope line carried, once, led by its code and the skill it worked on (`AS[hono]: ...`): the one the line names, else what the step's bracket holds, which for a code that works on no named skill (`AN`, `BS`, `QS`, `RA`, `VS`) is the source or document it was given, else, for `TS`, `EX`, `US` and `AS`, the chain's skill; the code alone when there is none of these |
| `repair` | only in a chain that carries `--repair=gaps`: the state of its repair loop (Repair Loop, below), with one entry of `rounds` per repair, `stop`, the reason the loop ended or null while it is open, once it is over the `line` that says why, and `replaced_by` once a resume dropped a repair: the run id of the test that replaced its own, or `none of <version>` when that active version had none. In such a chain `step` refuses the TS line of a test whose report `outputs` lists: the chain has recorded that test already, in this loop or in one before it |
| `rebuild` | only while the chain is stopped for a stack skill (Repair Routes, `rebuild-stack`): the `skill`, the code that builds it again as `run` (`SS acme-stack mode=compose`), `at`, the index of the step the chain picks up at, `built`, the hash of the `metadata.json` of the build it stopped on, `date`, the `generation_date` in it (each null when it could not be read), and `stopped`, when the chain stopped |

Each entry of `steps` has one shape, in the journal and in the pipeline result alike:

```json
{"code": "TS", "min": 90, "mode": null, "target": null, "flags": [], "status": "halted", "reason": "FAIL"}
```

`min`, `mode` and `target` are the plan's bracket values (Bracket Syntax), a resumed chain's first step also taking the journal's skill as its `target`, and `flags` the flags a repair adds (`--from-test-report`, and in a repair loop `--only=<run_id>:<ids>` on US and `--no-health-check` on the TS after it), never a path. `status` is `pending` (not run yet), `completed`, `skipped` (a gate passed over it, or Create Stack Skill ran in its place) or `halted`, and `reason` is the gate's or the workflow's halt reason, a gate's reason for a skip, `rebuild-stack` for a step Create Stack Skill stood in for, or null. A US step that follows another one is `halted` before it runs when the chain knows its skill for a stack, with the reason `user-action-required: <user_action>`.

Every chained workflow's data context carries `pipeline_mode: true`, which marks pipeline context even for an ad-hoc sequence, and `pipeline_alias`, the journal's `alias`, which TS reads in init.md §1b for the per-pipeline threshold lookup.

## Pipeline Result

`pipeline-journal.py finish` writes each chain's result from its journal, per `output-contract-schema.md`: the per-run record `{sidecar_path}/pipeline-result-<YYYYMMDD-HHmmss>.json` (UTC; `-2`, `-3` ... when a run already took that second's name) and its copy `{sidecar_path}/pipeline-result-latest.json`, which holds the last chain, or attempt, that reached `finish`. A chain cut off before `finish` writes none, so the file may describe an earlier chain or an earlier attempt of this one: a caller reads the envelope lines the chain's workflows print, never this file in their place.

```json
{
  "skill": "skf-forger",
  "status": "partial",
  "timestamp": "2026-10-01T12:31:07Z",
  "run_id": "20261001T120000Z-3f9a1c2e",
  "outputs": [{"type": "report", "path": "forge-data/hono/1.2.0/create-skill-result-latest.json"}],
  "summary": {
    "status": "partial",
    "halt_reason": "FAIL",
    "alias": "forge-auto",
    "steps": [
      {"code": "CS", "min": null, "mode": null, "target": null, "flags": [], "status": "completed", "reason": null},
      {"code": "TS", "min": 90, "mode": null, "target": null, "flags": [], "status": "halted", "reason": "FAIL"}
    ]
  },
  "headless_decisions": [],
  "warnings": []
}
```

`status` and `summary.status` are `success` when no step halted, `partial` when a step halted after another completed, and `failed` when one halted before any completed, or when the chain stopped before its journal started (its input folder could not be made, `run-folder-failed`; at its parse; or a `start` that failed) or lost it: such a record lists no step. `summary.halt_reason` is the halted step's `reason`, null on success, and `summary.steps` lists every step of the plan in the Pipeline State shape, one that never ran as `pending` (the example shows two of five). `headless_decisions` stays empty. `warnings` holds each warning the envelope lines of the chain's workflows carried, whether the step went on or halted, once each and led by the step's code and skill (`AS[hono]: ...`); none of them changes a `status` or a `halt_reason`. It also names what `finish` could not do (save or read the journal, or delete the run folder) and, after a headless `resume` with no run id that left other chains parked, the chain it took and the prompt of each one parked at that time (`resume_took_newest: ...`). A chain whose repair loop ended adds the loop's one line, which starts with `repair:`.

## Repair Loop

A chain that carries `--repair=gaps` does not stop at the first TS `FAIL` that blocking gaps caused (Critical or High, counted by Test Skill's hard gate). In the write that records the test, `pipeline-journal.py step` adds a US step before TS, with `--from-test-report` and `--only=<run_id>:<ids>`, the run id of the test and the ids of the gaps it may edit, and sets TS back to `pending`, with `--no-health-check`, since the first test ran it. After that US, TS runs on the repaired package, unless nothing changed or an open gap needs a person. The forger's `repair-loop.py` makes each decision from the files Test Skill and Update Skill wrote, so a chain in one session, a split one and a resumed one decide alike. It repairs at most twice, edits each gap once, and judges no claim. A chain that made several skills (AN with several briefs) repairs none, since a repair loop works on one skill: its `FAIL` has the halt and the offer of a chain with no repair loop, and one `repair:` entry in `warnings` says why.

The loop ends with one line, the `repair:` entry in the pipeline result's `warnings`:

| Why it ended | What follows |
| --- | --- |
| `converged`: the test passed. The line never says that the skill is right | the chain goes on |
| `score` (it failed with no blocking gap), `nothing-left`, `max-rounds`, `no-change`, `needs-person`, `update-unreadable` | the chain halts with the last test's `FAIL`, and the offer is `fix-by-hand` (Repair Routes), whose `user_action` quotes the line |
| `halted` (a verdict that is neither PASS nor FAIL, with no line), `unreadable`, `not-repairable` | the halt and the offer of a chain with no repair loop, but a `FAIL` after the second repair has `fix-by-hand` |

`status`, `halt_reason` and the offer's shape are those of any other chain. An Update Skill run that halts keeps its own reason and leaves the loop open, so a resume runs it again with the same ids.

Those ids number the gaps of one test. When the skill's newest finished test is another by the time the chain is resumed (a test outside the chain, or a version nobody has tested yet), `resume` and `reopen` drop that repair, say so in `repair_line` and go on at TS. A dropped repair that changed nothing does not count. When the package is no longer the one the repair's test read, or cannot be compared with it, the repair counts, since it may have run in a session that ended before `step` recorded it. Nobody recorded which gaps it edited, so the next repair may take them again. Update Skill refuses the ids too, for a report of another test, before it edits anything. One newest test drops one repair only. When it stays the newest after the chain's own test, its report is dated in the future, and Update Skill would refuse each repair: the offer `resume` makes keeps the US step, and its `user_action` names that report, to be moved out of the skill's forge folder first.

The limit of two holds for one loop. When a loop is over and the chain tests again, a new one starts only after an offer with a `user_action`, since a person then went on, and its line counts its own repairs alone. After any other offer the same loop goes on, and its repairs still count, so a script that resumes a chain again and again gets no third repair.

## Resume and Repair

At activation the forger runs `pipeline-journal.py resume`, which reads the newest journal a stopped chain left (newest here means the chain that started last, whichever stopped last), and the journal of every parked chain. An older chain that halted or was cut off is in no list: only its run id resumes it. `resume --run-id <run_id>`, which the pick `resume <run_id>` runs, offers the chain of that run alone, whatever ran since. Without a run id it offers nothing when no journal is left, when a later chain recorded a result with a step in it (any pipeline result in the sidecar, the per-run records included: a record with no step, such as a parse halt's, supersedes nothing), or when the journal's skill, or each of them when the chain made several, was tested or exported after the journal's last write: a test result record or an export manifest entry, which WS reads too, dated after it. The manifest dates an export by its day only, so an export that same day counts when the manifest was written after the journal, whichever skill that write was for. A parked chain stands when another chain finishes: no other chain's result drops its offer, nor does an export the day it parked; once a new session reopened it, only a result recorded after its journal's last write does. When the newest journal gets no offer, the newest parked chain that stands gets it. An offer's `parked` lists each other parked chain. Of a chain that made several skills, its `skill_name` is the one the step it picks up at works on, and the first where that step takes no skill, as VS does. When two or more parked chains stand, `resume` offers none: its `status` is `choose`, `chains` lists each chain with its run id and its `kind`, newest first, and the forger asks which one to resume, and once more before it resumes an `interrupted` one, which may still run in another session. A headless `resume` with no run id asks nothing: it takes the newest and goes on, the others stay parked for the next `resume`, and one warning names the chain it took and each chain parked at that time with the prompt that resumes it (`pipeline-journal.py reopen --newest`, which keeps it for the pipeline result). Otherwise it offers one of two things:

- **Resume** after an interruption (the journal is still `running`), at a session boundary (the journal is `handoff`: kind `handoff`, the step it parked at) or after a halt the table below does not list, such as a workflow that hard-halted or a result the gate could not read: the chain re-runs the step it stopped on, then the rest of the plan, with the recorded alias, bracket values and arguments.
- **Repair** after a halt the table lists (a quality verdict, a skill compiled with no exports, a step that named no value to hand on, which running the step again does not change, or a stack skill where Update Skill would come next, which refuses every stack): the repair the table gives, then the chain picks up where the table says, still with the recorded alias and threshold.

`finish` prints the same next action when the chain stops, and both print it with its `route`, the next action in one line (`US hono --from-test-report, then TS EX at the recorded threshold of 90`), and its `user_action`, what the user does before the chain picks up again (null when the chain does it all). `pipeline-journal.py reopen` applies the offer the user accepts (the Resume procedure in the forger's pipeline-mode.md), and `discard` deletes a stopped chain's run folder, so its offer is made no more.

`resume` also prints the journal's `started_at` and `updated_at`, its last write, since an `interrupted` chain may still run in another session; an entry of `chains` or `parked` has its `updated_at` only. A headless `resume` pick that takes no offer writes a failed pipeline result with no step, its `summary.halt_reason` `nothing-to-resume: <message>` when there is no offer or `user-action-required: <user_action>` when the offer needs the user first, which supersedes no journal.

### Repair Routes

| Halted on | Reason | `repair` | `user_action` | The chain picks up at |
| --- | --- | --- | --- | --- |
| TS | `FAIL` | `update-from-test-report` | none: `US <skill> --from-test-report` joins the plan as the next step, repairs the gaps it routes and lists each other gap with the reason, such as a `missing-command` gap, which you document by hand outside the chain | TS, at the recorded threshold |
| TS | `FAIL`, once a repair loop ended for `score`, `nothing-left`, `max-rounds`, `no-change`, `needs-person` or `update-unreadable`, or after its second repair | `fix-by-hand` | fix by hand what the last test report still lists | TS, at the recorded threshold |
| TS | `INCONCLUSIVE` | `add-evidence` | add evidence: fix what kept SKF Skill Check from scoring the skill, or move up a tier (the tier's tools, then `SF`) | TS |
| TS | `pass-with-drift`, `workspace-drift` | `retest-at-pinned-commit` | put the source back at the commit the skill pins, fetched first if git does not have it (for a skill built from a folder of your project, that checkout moves the whole repository and takes a skill committed after the pin off the disk) or, for such a folder, run `US <skill>`, which records the folder's commit (its report says why when the pin has to stay); for a stack skill, which US refuses, run `SS` with the inputs the stack was built with | TS, without `--allow-workspace-drift` |
| AS | `CRITICAL` | `review-drift-report` | review the drift report | the step after AS |
| AS, US, TS | for a stack skill: AS `CRITICAL` when a US for the same skill comes next, AS `no-baseline`, any halt of US, one before it runs included, and TS `FAIL` unless the offer is `fix-by-hand` | `rebuild-stack` | run `SS <skill>`, with the inputs the stack was built with | after AS or US, the step after them and after each US on the stack that follows, each `skipped` but a `CRITICAL` AS; after TS, TS at the recorded threshold |
| VS | `zero-coverage` | `create-missing-skills` | create skills for the architecture's technologies (for example `forge-quick <package>`) | VS |
| CS | `zero-exports` | `fix-brief-scope` | fix the brief's `scope.include` or `target_version` so it reaches the package's public exports | CS |
| AN | `no-skillable-units`, `units-below-min`, `skipped` | `new-target` | start a new chain with another target, or with a scope hint | no resume |
| AN | `redirect` | `update-existing-skill` | run `US` on the skill the target already has, or `SS` when it is a stack skill | no resume |
| CS, QS, SS, US, AN, BS, RA | `handoff-missing` | `start-rest-by-hand` | start the steps left as a new chain, with the value the step made in the first one's bracket (for example `TS[<skill>] EX`) | no resume |

The `user_action` of `rebuild-stack` names the stack, with `mode=compose` after it for one that its provenance map, or without a map its metadata.json, says was composed from other skills, and after a `CRITICAL` audit it asks for the review of the drift report first. `step` and `reopen` look the skill up in the two folders they are given (by the name in the workflow's envelope line when the chain was given a path); a skill they cannot read there counts as no stack, and Update Skill then refuses it. The chain goes on only with another build of the stack: a `metadata.json` whose `generation_date` is later than `date`, or another one than `date` in a file written after `stopped`, since an agent writes that date and may write an hour that lies too early. Until then `reopen` refuses with `not-built-again` and changes nothing, so an edit of that file, a file that is no JSON, or an older version made active again does not count. Where one of the two has no date, any other `metadata.json` counts as a build. A date in the new one with no time, or at midnight, stands for its whole day, so such a file also counts when `date` is of that day, even one that was only edited. Once there is another build, of the same version or another, `resume` prints the offer with a null `user_action`, so a headless `resume` takes it too. When either one cannot be read, `reopen` goes on and Test Skill judges the stack. To go on with the stack as it is, or with a new build that kept its old `generation_date`, start a new chain, such as `TS[<skill>] EX`.

A repair never changes what a later step works on: a step without a bracket works on the skill it would have had if the halted step had gone through the first time. `SS TS[hono] EX` exports the stack, also after `hono` failed and was repaired, and `US[lib] TS[<stack>] EX` exports `lib`, also after the stack was built again. A chain whose one CS compiled several briefs (as AN can write) goes on with all of their skills, unless a US comes between CS and TS, which hands on one: after `US a --from-test-report` it tests `a` again, then each skill it has not tested yet, and EX without a bracket exports them all. It stops at the first one that fails, and its route names the tests left (`US a --from-test-report, then TS[a] TS[b] EX`).

A halt with no resume leaves no journal behind: `finish` deletes its run folder, as it does after a chain that succeeded, and its `route` is `no resume:` and the `user_action`.

## Anti-Patterns

The forger validates the pipeline sequence and warns about:

| Pattern | Issue | Suggestion |
|---------|-------|------------|
| EX before TS | Exporting untested skill | Add TS before EX |
| US without AS | Updating without audit, unless the skill's active version has an audit on disk | Run AS first to detect what changed |
| CS without BS or AN | Compiling without brief, unless the skill's `skill-brief.yaml` is on disk | Need a brief: use QS for quick path, or AN for brownfield |
| TS after EX | Testing after export | Move TS before EX |
| Duplicate codes | Same workflow twice | Remove duplicate |
| `min:N` on a code other than AN or TS | Threshold ignored | Remove it, or put it on TS |
