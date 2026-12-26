---
nextStepFile: 'coverage-check.md'
outputFile: '{report_file}'
externalScoreScript: 'scripts/combine-external-scores.py'
outputFormatsFile: 'assets/output-section-formats.md'
scoringRulesFile: 'references/scoring-rules.md'
# §5b records the validators' findings in the run's gap ledger, which the
# hard gate (step 4c) reads and the Gap Report is rendered from.
ledgerFile: '{forge_version}/test-findings-{run_id}.json'
gapLedgerScript: 'scripts/gap-ledger.py'
# `{tesslReviewHelper}` is SKF's `skf-tessl-review.py` helper under the module root.
# If it is missing, §3 records that Tessl Review did not run
# and continues: the review is optional and never gates the workflow.
tesslReviewHelper: '{project-root}/_bmad/skf/scripts/skf-tessl-review.py'
# `{tesslReviewRules}` is the module root's `shared/references/tessl-review.md`. §3 loads it after a completed
# review to mark the suggestions SKF does not follow; without it the
# suggestions are listed unmarked.
tesslReviewRulesHelper: '{project-root}/_bmad/skf/scripts/shared/references/tessl-review.md'
preferencesFile: '{sidecar_path}/preferences.yaml'
# `{skillCheckHelper}` is SKF's `skf-skill-check.py`, the Python port of
# skill-check 1.2.0 that §2 runs on every test. If it is missing, §2 keeps
# the reason and the run goes on without its score.
skillCheckHelper: '{project-root}/_bmad/skf/scripts/skf-skill-check.py'
---

# Step 2b: External Validators

## STEP GOAL:

Run the external validators (SKF Skill Check on every test, and Tessl Review when the user opted in) against the skill directory, capture their scores and findings, and write their results into the test report. These tools catch complementary issues that internal coverage and coherence checks miss: SKF Skill Check validates spec compliance, while Tessl Review's AI judges score the description and the content of the whole skill folder.

**Halt envelope.** Every HALT in this step names its `halt_reason` and phase and carries exit code 1. Before anything below, it stops an inventory reader still at work (SKILL.md Workflow Rules). It releases the run lock first, whatever the release prints: from `{project-root}`, run `uv run {runLockHelper} release --lock "{forge_version}/.test-skill.lock" --owner '{run_owner}'` (SKILL.md Workflow Rules). In headless mode it then writes `{"phase": "<phase>", "reason": "<the halt message>", "halt_reason": "<halt_reason>", "skill_name": "{skill_name}", "report_path": "{report_file}"}`, adding `"path"` when the halt names one, to `{run_dir}/halt.json` and runs:

```bash
uv run {emitEnvelopeHelper} emit-halt --workflow skf-test-skill --run-dir "{run_dir}" --target stderr < "{run_dir}/halt.json"
```

Display the line it prints, as the run's last line, then stop. If the emitter exits non-zero or prints no line, display the halt message alone. An interactive HALT displays its message and emits nothing.

### 1. Resolve Skill Directory

Read {outputFile} frontmatter to get the skill directory path (`skillDir`), and bind `{skillDir}` ← `{project-root}/` followed by that value when it is relative (init.md writes it relative to the project root), or the value as it is when it is absolute (a report written before Skill Forge 14.1, or a package outside the project). report.md's claim checks use the same `{skillDir}`.

### 2. Run SKF Skill Check

When the coherence check brought the run back here for §3, this section is done: go to §3. `{run_dir}/skill-check-not-run.txt`, or a `{run_dir}/skill-check.json` that starts with a JSON object, shows it; with neither, run it.

Run SKF Skill Check fresh on every test: a score cached in an evidence report can predate the SKILL.md under test, so no earlier result is reused. `{skillCheckHelper}` is SKF's `skf-skill-check.py` helper under the module root, a Python port of skill-check 1.2.0 that ships with SKF, so no probe or download comes first; it runs no security scan. Run it on the skill folder under the skill's name (it writes its output to the run folder, never into this context):

```bash
uv run {skillCheckHelper} check "{skillDir}" --format json --profile parity --skill-dir-name '{skill_name}' > "{run_dir}/skill-check.json" 2> "{run_dir}/skill-check.stderr"; echo "skill-check exited $?"
```

Act on the call by the first outcome below that applies:

- `{skillCheckHelper}` is missing: keep the reason `missing: skf-skill-check.py` and skip the call, so no `{run_dir}/skill-check.json` is written.
- No `skill-check exited` line came back, or `{run_dir}/skill-check.json` does not start with a JSON object (on exit 2, a usage or internal error, it prints nothing on stdout): keep the reason `no-json: {the last line of {run_dir}/skill-check.stderr, or no output}`.
- Otherwise the file holds SKF Skill Check's result, whatever the exit code (it exits 1 when it reports an error): section 4's script reads the score, the issue counts and the diagnostics from it.

A kept reason means SKF Skill Check did not validate the skill. Write the reason to `{run_dir}/skill-check-not-run.txt` with a file write, never `echo` (a stderr line can hold quotes or `$( )`): section 5b records it as a gap. Then, from `{project-root}`, record it as a warning:

```bash
uv run {emitEnvelopeHelper} record --run-dir "{run_dir}" --warning "skill-check-unavailable: $(cat "{run_dir}/skill-check-not-run.txt")"
```

### 3. Run Tessl Review (optional)

Tessl Review (`tessl review run`, which the helper below runs on a copy of `{skillDir}`) scores the skill on Tessl's servers with validation checks and two AI judges, one for the description and one for the content. It runs only when the user opted in by setting `tessl_review_workspace` in `{preferencesFile}` to a Tessl workspace name, because it needs a Tessl account, uploads the skill's files to that workspace's review history and spends Tessl credits. The helper applies that setting and every other condition, so run it whenever this section is reached and let it decide; `{tesslReviewRules}` explains what is uploaded and what each result means. It never halts the workflow.

**When the review is on, it waits for the coverage and coherence checks**, so a run one of them halts uploads nothing and spends no credits. When `{preferencesFile}` gives `tessl_review_workspace` a value (not `~`, `false` or an empty one) and `stepsCompleted` lacks `'coherence-check'`, leave this step here: append nothing to `stepsCompleted`, and load and execute {nextStepFile}, or `references/coherence-check.md` when `stepsCompleted` holds `'coverage-check'`. The coherence check loads this file again (coherence-check.md §7), once both are done, to run §1 and go on from here.

**Warnings.** Each line this section logs as a warning is recorded in the run sink as it is logged: write `tessl-review: {the line}` to `{run_dir}/warning.txt` with a file write, then, from `{project-root}`, run `uv run {emitEnvelopeHelper} record --run-dir "{run_dir}" --warning "$(cat "{run_dir}/warning.txt")"`.

Use `{tesslReviewHelper}` (SKF's `skf-tessl-review.py` helper under the module root). If it is missing, set `{tessl_summary}` to `not run: skf-tessl-review.py is missing` and `{tessl_warnings}` to the one line `Tessl Review: {tessl_summary}`, log that line as a warning, set `{tessl_review_score}` to null and go to section 4. Otherwise submit the review:

```bash
uv run {tesslReviewHelper} submit "{skillDir}" --preferences "{preferencesFile}" > "{run_dir}/tessl.json"
```

A review takes Tessl about two minutes, so no call waits for all of it. When the review is on, `submit` sends a copy of the skill to Tessl and returns `pending` with Tessl's run id as soon as Tessl accepts it; when it is off or cannot run, `submit` returns that result instead. While `{tessl_status}` is `pending`, collect the review, at most six times, and add `--final` to the sixth call, which turns a review still running into `timeout`:

```bash
uv run {tesslReviewHelper} collect '{tessl_run_id}' --workspace='{tessl_workspace}' --tessl-version='{tessl_version}' > "{run_dir}/tessl.json"
```

Each call writes its JSON to `{run_dir}/tessl.json`, in place of the one before it: read the bindings below from that file after the `submit` call and again after each `collect` call. A stopped call leaves the file empty, which section 4 reads as no Tessl Review score.

Each call ends within two minutes (a `collect` checks the review for up to 90 seconds, then returns `pending` again or the result), so run each one with your shell tool's default time limit. If the shell tool stops a call before it prints its JSON, or it prints none, make that the last call: set `{tessl_status}` to `failed`, `{tessl_summary}` to `failed: stopped before skf-tessl-review.py reported a result` and `{tessl_warnings}` to the one line `Tessl Review: {tessl_summary}`, keep `{tessl_run_id}` and the other values the calls before it bound, log that line as a warning, set `{tessl_review_score}` to null and go to section 4. Otherwise rely on the JSON, not the exit code, and bind these from the `submit` JSON and again from each `collect` JSON, whose values replace the earlier ones:

- `{tessl_status}` ← `status`
- `{tessl_summary}` ← `summary`
- `{tessl_warnings}` ← `warnings`
- `{tessl_workspace}` ← `workspace`
- `{tessl_version}` ← `tessl_version`
- `{tessl_run_id}` ← `run_id`
- `{tessl_review_score}` ← `review_score`
- `{tessl_description_score}` ← `description_score`
- `{tessl_content_score}` ← `content_score`
- `{tessl_validation}` ← `validation`
- `{tessl_description_suggestions}` ← `description_suggestions`
- `{tessl_content_suggestions}` ← `content_suggestions`

Every key is always present: the scores and `{tessl_validation}` are null and the suggestion lists are empty unless `{tessl_status}` is `reviewed`, and `{tessl_run_id}` is null until Tessl has accepted the review, so section 4 receives a null `{tessl_review_score}` whenever Tessl Review produced no score. After the last call, log each entry of `{tessl_warnings}` as a warning: a score below 60%, validation errors or, for any status other than `reviewed` and `off`, why the review produced no score. When `{tessl_status}` is `reviewed`, bind `{tesslReviewRules}` ← `{tesslReviewRulesHelper}` (the module root's `shared/references/tessl-review.md`), load it, and mark each entry of `{tessl_content_suggestions}` that one of its rules matches with `(not applicable: <rule-id>)`; if it is missing, list the suggestions unmarked.

### 4. Calculate Combined External Score

The combined external score feeds `externalValidation` into the scoring script (step 5), so its mean is computed by a script, not in-prompt. Both scores are on the same 0-100 scale (SKF Skill Check's quality score; the Tessl Review score). The script reads both from the files sections 2 and 3 saved: SKF Skill Check's score for `{skillDir}` by the rule Quick Skill's validation summary uses, and the Tessl Review score when `{run_dir}/tessl.json` holds a `reviewed` result. A file a section did not write, or one without JSON, is a tool that produced no score, so pass both files on every run. Run it from the folder section 2 ran SKF Skill Check in, since SKF Skill Check gives each path relative to that folder (`{externalScoreScript}` resolves relative to the skill root):

```bash
uv run {externalScoreScript} --skill-check "{run_dir}/skill-check.json" --tessl "{run_dir}/tessl.json" --skill-dir "{skillDir}" --output "{run_dir}/external.json"
```

`--output` also writes the result to the run folder, where step 5 hands it to the scoring script, section 5b records its findings and report.md §4b reads its description check; run the command even when neither tool produced a score. Read the summary it prints: do not re-average by hand. Bind `{external_score}` ← `externalScore` (the mean when both tools produced a score, the single score when one did, or `null` when neither did: the scoring step then redistributes the external-validation weight), `{external_tools_used}` ← `toolsUsed` (`skill-check` for SKF Skill Check, and `tessl` for Tessl Review), `{skill_check_score}` ← `skillCheckScore`, `{skill_check_errors}` ← `skillCheckErrorCount` and `{skill_check_warnings}` ← `skillCheckWarningCount` (each null when SKF Skill Check produced no JSON). Record `external_score: N/A` when `{external_score}` is null.

If the command exits non-zero, fix the call once (its `error` names the problem) and run it again. If it fails again, HALT with its `error` (`halt_reason: "helper-failed"`, phase `external-validators:score`).

### 5. Write the External Validation Section

Write this section in place of the template's `## External Validation` heading and the placeholder comment under it, in `{outputFile}`:

```markdown
## External Validation

### SKF Skill Check
- **Validated:** {yes, or no: the reason section 2 kept}
- **Quality Score:** {skill_check_score}/100
- **Errors:** {skill_check_errors}
- **Warnings:** {skill_check_warnings}
- **Diagnostics:** {each `skillCheckDiagnostics` entry of `{run_dir}/external.json` as `ruleId (severity) at file:line: message`, or "none"}

### Tessl Review
- **Result:** {tessl_summary}
- **Review Score:** {tessl_review_score}%
- **Description Score:** {tessl_description_score}%
- **Content Score:** {tessl_content_score}%
- **Validation Findings:** {each {tessl_validation} finding as `name (status): message`, or "none"}
- **Run:** {tessl_run_id} in workspace `{tessl_workspace}` (tessl {tessl_version})
- **Description Suggestions** (edit the description in the brief to act on one): {each of {tessl_description_suggestions}, or "none"}
- **Content Suggestions** (advisory): {each of {tessl_content_suggestions} with its `(not applicable: <rule-id>)` mark, or "none"}

### Combined External Score
- **External Validation Score:** {external_score}%
- **Tools used:** {each of {external_tools_used} by the name this report gives it, `skill-check` as SKF Skill Check and `tessl` as Tessl Review, joined with " and ", or "none"}
```

In the SKF Skill Check block, write `N/A` for a null `{skill_check_score}`, `{skill_check_errors}` or `{skill_check_warnings}`: SKF Skill Check gave no JSON, or no score for this skill.

When `{tessl_status}` is not `reviewed`, the Tessl Review block holds only its Result line and, when `{tessl_run_id}` is set, its Run line, so the report names the run of a review that may still finish.

### 5b. Record the External Validation Gaps

Record the validators' findings in the gap ledger `{ledgerFile}`, so the Gap Report lists them beside the coverage and coherence gaps. The script builds the records from `{run_dir}/external.json`, which section 4 wrote, each in the Ledger Record Format of `{outputFormatsFile}` with the severity and category the Gap Severity table (`{scoringRulesFile}`) gives it: each SKF Skill Check diagnostic and each `{tessl_validation}` finding a Low `external-validator` gap, each of `{tessl_description_suggestions}` a Low `description` gap and each of `{tessl_content_suggestions}` not marked `(not applicable: <rule-id>)` an Info `external-validator` gap. Pass one `--not-applicable <index>:<rule-id>` for each content suggestion section 3 marked, its index its place in `{tessl_content_suggestions}` counting from 0, and none when section 3 marked none. When section 2 wrote `{run_dir}/skill-check-not-run.txt`, pass `--skill-check-not-run` with it: the script records an Info `external-validator` gap that names the reason and says how to make SKF Skill Check run again. Run the command even when neither validator ran: the hard gate refuses to decide until every stage before it has recorded, with gaps or without (`{gapLedgerScript}` resolves relative to the skill root).

```bash
uv run {gapLedgerScript} append --ledger "{ledgerFile}" --stage external-validators --from external --input "{run_dir}/external.json" [--not-applicable <index>:<rule-id>]... [--skill-check-not-run "{run_dir}/skill-check-not-run.txt"]
```

Rely on its JSON:

- Exit 0: the records are in the ledger. `appended` names the id each new record received, and `duplicates` the ones a rerun of this step had already recorded.
- Exit 2 (`INVALID_RECORD` or `INVALID_INPUT`): nothing was written. Correct the `--not-applicable` marks its `error` names and run the command again. When the `error` names the `--skill-check-not-run` file (blank or unreadable), write the reason section 2 kept to it again.
- Exit 1: HALT with the script's `error` (`halt_reason: "helper-failed"`, phase `external-validators:ledger`).

### 6. Report Results

Report the external validation result to the user: SKF Skill Check's score out of 100, `{skill_check_score}` (or `skipped` when it is null), the line `Tessl Review: {tessl_summary}`, the combined external score, and each entry of `{tessl_warnings}` as a warning. Then proceed to the next stage.

Append `'external-validators'` to `stepsCompleted` in the `{outputFile}` frontmatter. Then load and execute the first stage it lacks: {nextStepFile} when it lacks `'coverage-check'`, `references/coherence-check.md` when it lacks `'coherence-check'`, else `references/step-hard-gate.md`.

