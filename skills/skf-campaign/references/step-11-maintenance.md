---
nextStepFile: 'health-check.md'
stateFile: '{campaignWorkspacePath}/_campaign-state.yaml'
reportFile: '{campaignWorkspacePath}/campaign-report.md'
resultContextFile: '{campaignWorkspacePath}/_result-context.json'
decisionLogFile: '{campaignWorkspacePath}/_campaign-decision-log.md'
reportScript: 'scripts/campaign-report.py'
reportTemplate: '{reportTemplatePath}'
stateScript: 'scripts/campaign-state.py'
validateScript: 'scripts/campaign-validate-state.py'
---

# Maintenance

## STEP GOAL:

Generate the campaign report from the accumulated state, record the campaign as finished, run the `on_complete` hook, build the headless result envelope, and chain to the health check, the campaign's terminal step.

## RULES

- Write `campaign.current_stage` = 10 only in this stage's final state write (§3), after the report: step-resume resumes at `current_stage + 1`, capped at 10, so a report step cut short before §3 runs again. After §3 a resume reports the campaign complete and, in headless mode, prints its envelope again from `{resultContextFile}`; it does not run the §4 hook.
- Write state and decision-log entries only through `{stateScript}`, and on a non-zero exit HALT with the same code (State Contract in `references/campaign-contracts.md`). A log entry is `uv run {stateScript} log --log-file "{decisionLogFile}" --type <decision|auto|event> --text '<entry>'`.
- If `{headless_mode}` is true, emit this stage's progress events, and at any HARD HALT the error envelope, per `references/campaign-contracts.md`. The success envelope is built in §5 and displayed by the health check as the run's last line, never here.

## TASKS

### §1: Read + Validate State

Load `{stateFile}`. Run `uv run {validateScript} --state-file "{stateFile}"`; on non-zero, HALT (exit 3) with the script's `errors[]`.

### §2: Generate Campaign Report

Invoke the campaign report script:

```
uv run {reportScript} \
    --state-file "{stateFile}" \
    --template-file "{reportTemplate}" \
    --output-file "{reportFile}" \
    --context-file "{resultContextFile}" \
    --decision-log "{decisionLogFile}"
```

Its JSON result on stdout carries `skills_completed`, `skills_failed`, `duration` and `failed_run`, which §6 displays; §5 builds the envelope from `{resultContextFile}`, the payload the script also writes, on success and on failure alike. `failed_run` is true when the state records `--fail-on-skill-failure` (`campaign.fail_on_skill_failure`) and a skill failed: the script then writes the payload as the campaign's failed finish (`status` `completed-with-failures`, `halt_reason` `skills-failed`, exit code 14), the report written and every other field as on success. Without the flag a failed skill never fails the campaign.

**On success** (exit code 0): log the report path and the summary stats from the result JSON (type `event`).

**On failure** (exit code 2): the campaign itself has already completed, so do NOT discard it over a missing summary artifact. Display the error from stderr and log "report generation failed (degraded): {error}" (type `event`), then CONTINUE to §3. The payload the script wrote in its place is the degraded finish (`status` `error`, `halt_reason` `report-failure`, exit code 10, no report path), a signal in the envelope and never a hard halt that throws away a finished campaign.

### §3: Record the Finished Campaign

```
uv run {stateScript} set-stage --state-file "{stateFile}" --stage 10
```

On exit 3, HALT (exit code 3, `invalid-state`) with its `errors[]`.

### §4: Post-Completion Hook

Skip this section when `{onComplete}` (resolved in On Activation) is empty. Otherwise run it now, after the final state write, so a hook that archives or commits the workspace captures the finished campaign. When §2 wrote the report, run `{onComplete} --report-path="{reportFile}"`; when §2 degraded, run `{onComplete}` without `--report-path`, since there is no report to read. Either way, run it from `{project-root}`. Log the outcome (type `event`) as "on_complete ran", "on_complete failed (exit {code})" or "on_complete failed (timed out)", with nothing the hook printed: the workspace keeps the decision log. A hook failure is recorded but never fails the campaign.

**Say that it ran.** Then display the line {project-root}/_bmad/skf/scripts/shared/references/on-complete-disclosure.md section 2 gives. When `{headless_mode}` is true, also name the hook among the envelope's warnings as its section 1 says, in a run folder of its own, outside the campaign workspace: create it with `mkdir -p "{project-root}/_bmad-output/.skf-run" && mktemp -d "{project-root}/_bmad-output/.skf-run/skf-campaign-XXXXXXXX"` and bind `{run_dir}` ← the path it prints. §5 hands it to the emitter and removes it.

### §5: Result Envelope

When `{headless_mode}` is true, build the campaign's result envelope from the payload §2 wrote:

```
uv run {emitEnvelopeHelper} emit --workflow skf-campaign < "{resultContextFile}"
```

`{emitEnvelopeHelper}` is the shared emitter (its path is in the Result Contract of `references/campaign-contracts.md`). It checks the line against `schemas/skf-campaign-result-envelope.v1.json` (in the SKF module root: {project-root}/_bmad/skf/scripts/), the one definition of the envelope: the success line, the completed-with-failures line when §2's `failed_run` is true, or the degraded one when §2 failed. Bind `{result_envelope_line}` to the `SKF_CAMPAIGN_RESULT_JSON:` line it prints, and do not display it here: the health check displays it verbatim as the run's last line, the final message a `claude -p` caller reads. If `{resultContextFile}` is missing (the report script could not write it), give the same command `{"status": "error", "halt_reason": "report-failure", "decision_log": "{decisionLogFile}"}` on stdin instead. If the emitter exits non-zero, log its error (type `event`) and leave `{result_envelope_line}` empty.

When §4 named the on_complete hook in `{run_dir}`, add `--run-dir "{run_dir}"` to the emit command, whichever payload it reads, so the line's `warnings` name the hook, then remove that folder whether or not the emitter printed a line: `rm -rf "{run_dir}"`.

When not in headless mode, skip this section.

### §6: Chain to Health Check

When `{headless_mode}` is false, display, from the §2 result: "**Campaign summary:** {skills_completed} completed, {skills_failed} failed in {duration}. Report at `{reportFile}`." When its `failed_run` is true, add: "**The campaign ends as failed** (`completed-with-failures`, exit code 14, `skills-failed`): it ran with `--fail-on-skill-failure` and {skills_failed} skill(s) failed." When §2 degraded, display "**The campaign report could not be generated** (see the decision log); state is intact." instead. In headless mode display nothing: the envelope is the run's last line.

Chain to `{nextStepFile}`: the health-check step is the true terminal step, so do not stop here even though the summary reads as final.
