---
nextStepFile: 'step-08-verify.md'
stateFile: '{campaignWorkspacePath}/_campaign-state.yaml'
decisionLogFile: '{campaignWorkspacePath}/_campaign-decision-log.md'
gateScript: 'scripts/campaign-quality-gate.py'
manifestScript: 'scripts/campaign-parse-manifest.py'
stateScript: 'scripts/campaign-state.py'
validateScript: 'scripts/campaign-validate-state.py'
---

# Capstone

## STEP GOAL:

Compose a capstone stack skill from the completed individual skills that clear the quality gate, using SS compose-mode. The capstone represents the final integrated view of the campaign's exported skills: a single stack skill that documents how the constituent libraries connect.

## RULES

- Write `campaign.current_stage` = 6 only in this stage's final state write (§4), after the capstone is recorded: step-resume resumes at `current_stage + 1`, so an early write skips unfinished work.
- Write state and decision-log entries only through `{stateScript}`, and on a non-zero exit HALT with the same code (State Contract in `references/campaign-contracts.md`). A log entry is `uv run {stateScript} log --log-file "{decisionLogFile}" --type <decision|auto|event> --text '<entry>'`.
- If `{headless_mode}` is true, emit this stage's progress events, and at any HARD HALT the error envelope, per `references/campaign-contracts.md`. SS compose-mode runs headless.

## TASKS

### §1: Read + Validate State

Load `{stateFile}`. Run `uv run {validateScript} --state-file "{stateFile}"`; on non-zero, HALT (exit 3) with the script's `errors[]`.

### §2: Collect Completed Skills

Classify the completed skills (Tier A from step-05, Tier B from step-06) against the quality gate as Export will, passing `--directive-file` when state sets `campaign.directive_path`; never compare scores by hand:

```
uv run {gateScript} classify --state-file "{stateFile}" [--directive-file "<campaign.directive_path>"]
```

The capstone composes the skills in its `export[]` (the `pass` and `fallback` verdicts), so it never describes a skill the gate keeps from export: log each `excluded[]` skill as "capstone: {name} left out, below the quality gate ({reason})". Name each composed skill by the `export_name` of its row in `skills[]` (the skill folder its build wrote), as Export does. On exit 2 (an override that breaks the gate, or a directive that cannot be read), HALT (exit code 2, `invalid-input`) with its `error`.

If `export[]` is empty (no completed skill, or none clears the gate), do NOT HALT: a campaign where everything failed is exactly when the operator most needs the downstream diagnostic report. Warn ("No skill clears the quality gate: skipping capstone composition; verification and the campaign report will still run so failures are explained"), log the skip (type `event`), and go to §4 with no capstone, so the chain continues to verify, refine, export and the report. step-10 (export) and step-11 (report) already handle the zero-completed case.

### §3: Invoke SS Compose-Mode

Invoke `skf-create-stack-skill` with `--headless` and these inputs, so it asks nothing and prints its result envelope:

- `mode`: `compose`
- `skills`: the §2 `export_name` values, comma-separated (compose mode takes them as its constituent skill folders)
- `stack_name`: always the `stack_name` that `uv run {manifestScript} --stack-name "{stateFile}" --project-name='{project_name}'` prints: the campaign name as a skill name, less a trailing `-stack`, plus `-campaign`, cut so the `-stack` SS appends still fits in 64 characters (`acme-web` gives `acme-web-campaign-stack`), or `campaign` when nothing usable is left. When `-campaign` would land on the project's own stack (`{project_name}-stack`, or the skill name SS makes of it), it takes `-capstone` instead (`capstone` for the fallback). Never leave it out: SS's own default is the project's own stack, which the capstone must not re-compose
- `architecture_doc_path`: `campaign.architecture_doc_path`, the document Setup was given or found, only when state sets it and that file exists (SS halts on a path that names no readable file)

Keep the `SKF_STACK_RESULT_JSON` line it prints for §4, which records it: on stdout, or on stderr when SS halts. On `status` `error`, log its `halt_reason` (type `event`); a run with that line on neither stream is recorded in §4. Verification and the campaign report still run either way.

### §4: Record the Capstone and Complete the Stage

Record the capstone outcome and the stage in one write, passing the §3 envelope line to the helper, which reads it (never copy its fields by hand):

```
uv run {stateScript} set-campaign --state-file "{stateFile}" --capstone - --stage 6 <<'SKF_RESULT'
<the SKF_STACK_RESULT_JSON line SS printed>
SKF_RESULT
```

An `error` envelope sets `campaign.capstone` to `null` (the helper names it in `not_recorded`). When §2 found no skill to compose, record no capstone instead: `uv run {stateScript} set-campaign --state-file "{stateFile}" --no-capstone --stage 6`. When SS printed no `SKF_STACK_RESULT_JSON` line on stdout or stderr, there is no result to read, whatever its exit code: record it with `uv run {stateScript} set-campaign --state-file "{stateFile}" --no-result capstone --stage 6`, log "no SKF_STACK_RESULT_JSON line (exit <code>)" with SS's exit code (type `event`), and go on. When the helper's `not_recorded` row gives the halt reason `result-unreadable` (SS printed a line that does not parse, or one with no `status` or `exit_code`), log "unparseable SKF_STACK_RESULT_JSON line" (type `event`) and go on.

## OUTPUT

Display capstone summary: stack skill name, path, quality score, and the list of constituent skills, or "skipped" when §2 found no skill to compose, or "failed (<halt_reason>)" from the helper's `not_recorded` row. That row's `halt_reason` fills it (`failed (no-result)` when SS printed no line); when that is null, show `failed (exit <exit_code>)`, or `failed (no exit code)` when the exit code is null too. Chain to `{nextStepFile}`.
