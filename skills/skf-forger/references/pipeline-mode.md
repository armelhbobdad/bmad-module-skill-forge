# Pipeline Mode Execution

Paths here resolve as the skf-forger SKILL.md **Conventions** say: each script call names its script from the skf-forger skill root, as `uv run "{skill-root}/scripts/..."`.

## Activation

1. **Parse the invocation**: hand the parser the user's whole pipeline invocation, everything typed after `@Ferris` or `/skf-forger`: the codes, or the alias with the arguments after it (for example `forge-auto https://github.com/honojs/hono --pin v4.6.0` or `forge-quick cognee`), from the skf-forger skill root:

   ```bash
   uv run "{skill-root}/scripts/parse-pipeline.py" --stdin --forge-data-folder "{forge_data_folder}" --skills-output-folder "{skills_output_folder}" <<'SKF_PIPELINE'
   <the whole invocation>
   SKF_PIPELINE
   ```

   It prints `plan`/`codes`, the first workflow's `args`, `alias`, any `anti_patterns`, `first_input` and `valid` as JSON. Consume that output rather than re-deriving the expansion or checks by hand, and branch on it before any workflow runs:

   - **No JSON object on stdout**: HALT with what the call printed as the reason. An exit 2 or 3 that prints its JSON is an answer, handled below.
   - **Exit 2** (`removed_alias` is `onboard`): HALT with "**onboard has been removed.** Use `forge-auto <repo-url>` instead. forge-auto auto-scopes, auto-briefs, and tests at 90% quality. Run `forge-auto` with any GitHub URL, doc URL, or `--pin <version>`."
   - **Exit 3** (`valid` is false): name each token in `unknown_codes`, `unexpected_args` and `malformed_brackets` (a bracket holds `min:<number>`, `auto` or a target) and each input in `missing_args` (an alias takes its argument after it, as in `forge-quick <package-or-url>`), ask the user for the corrected invocation, and parse that one. In `{headless_mode}`, ask nothing: HALT with those tokens as the reason.
   - **`deprecated_alias`** is `deepwiki`: say once "**`deepwiki` is now `forge-auto`.** The alias was renamed to avoid confusion with the DeepWiki MCP: this pipeline auto-forges a verified skill from source and does **not** call that MCP. `deepwiki` still works as a deprecated alias; prefer `forge-auto <repo-url>` going forward.", then go on with the plan, whose `alias` is `forge-auto`.
   - **`first_input`** is set (`valid` is true, and the first workflow, past a leading `SF`, lacks the input it starts from, as for `QS TS EX` or `QS TS EX --pin 1.2.0`): the chain runs headless from step 3 on, so it cannot ask later. Ask the user for its `input`, then parse again its `form`, the invocation with the answer in place of each `<...>` placeholder, as `QS[cocoindex] TS EX`: step 4 starts the journal from that invocation. A null `form` means no chain can carry that input: say its `halt_reason`, ask the user for the corrected invocation, and parse that one. In `{headless_mode}`, ask nothing: HALT with its `halt_reason`, which for an input a bracket gives reads `<CODE> needs <input> before the pipeline can start: give it as <CODE>[<input>]`, such as `QS needs a target before the pipeline can start: give it as QS[<target>]`. A null `halt_reason` (a leading `CS`) halts nothing: go on with the chain, since create-skill compiles the only brief in `{forge_data_folder}`, and halts `brief-missing` naming the briefs when there are several.

   A HALT in this step runs no workflow. In `{headless_mode}` it still writes the pipeline result, with `summary.status` `failed`, the halt reason in `summary.halt_reason` and no workflow in it, from the skf-forger skill root:

   ```bash
   uv run "{skill-root}/scripts/pipeline-journal.py" finish --result-dir "{sidecar_path}" --halt-reason - <<'SKF_REASON'
   <the halt reason>
   SKF_REASON
   ```

   A journal call reads each reason from a quoted heredoc, as here, so the shell runs nothing in it. Nothing ran, and a halt here starts no journal, so it leaves nothing to resume.

2. **Validate the sequence**: the parse output's `anti_patterns` array already lists any matches (EX before TS, CS without a brief, duplicate codes, US without AS, a `min:N` on a code other than AN and TS), each with a message and suggestion. The brief and audit checks read the skill's brief and the audit of its active version on disk, so a CS whose bracket names a skill with a brief, or a US whose bracket names a skill whose active version has an audit, raises none. If it is non-empty, warn the user and ask to confirm or adjust. In `{headless_mode}`, warn but proceed.

3. **Force `{headless_mode}` = true**, after binding the session policy. First bind `{pipeline_sessions}`, how the chain spreads over sessions: `single` when the `{headless_mode}` On Activation step 4 resolved is true (a headless start: every workflow in this session); else `offer` when On Activation step 2's `derived.offer_fresh_session` is true (the user opted in with `offer_fresh_session: true` in `preferences.yaml`: every workflow in this session, with step f's question after a Create Skill whose next step is Test Skill); else `advice` (every workflow in this session, with step f's advice, which asks nothing, after a Create Skill whose next step is Test Skill). An invocation that carries `--split-sessions` (the parse's `split`) runs one workflow per session whatever you bind, and one that carries `--one-session` runs `single`: `pipeline-journal.py` reads both from the invocation itself. A context window holds one large workflow, not a chain of them, and the split is static because no workflow can read how full its context is. A resume has no parse: bind `single`, `offer` or `advice` the same way, since the journal keeps `--split-sessions` and `--one-session` and `reopen` applies them. Then force `{headless_mode}` = true: pipelines auto-activate headless mode for every workflow in the chain; the user committed to the sequence by providing it.

4. **Execute left to right.** First start the run's journal, which keeps the chain's state on disk, with the invocation step 1 parsed, from the skf-forger skill root:

   ```bash
   uv run "{skill-root}/scripts/pipeline-journal.py" start --run-root "{project-root}/_bmad-output/.skf-run" --sessions {pipeline_sessions} <<'SKF_PIPELINE'
   <the whole invocation>
   SKF_PIPELINE
   ```

   It prints the `journal` path, which every later journal call of this run names, the `steps`, and the `next` entry: the first workflow to run, with its `code`, bracket values and `flags`, its `skill` and `description`, and the `inputs` it runs with. If it prints no JSON object, or its `status` is not `ok`, no workflow has run: write the failed pipeline result as step 1 does, with its `message` (or what it printed, when that is no JSON object) as the halt reason, then HALT with that reason. Then run that `next` entry, and after it each `next` entry a `step` call prints:
   - a. **Report start:** "Pipeline [{current}/{total}]: Starting {code} ({description})...", with the entry's `code` and `description`.
   - b. **Resolve inputs** from the entry's `inputs`, which the journal already resolved: the entry's bracket `target` (`QS[cocoindex]` hands QS `cocoindex`), else the values earlier steps handed on, else, for the plan's first workflow, the parse's `args`. Work out no input by hand. Each key names the input it fills (`target`, `project_path`, `target_repo`, `skill_name`, `brief_path` or `architecture_doc_path`), and some go their own way: a `batch` list names several briefs, which go to CS as one `--batch` run; a `target_ref` (AS hands it on when upstream moved) goes to US as `--target-ref <target_ref>`; RA's `architecture_doc_path` is the document VS was given, and SS's `architecture_doc_path` is the refined document RA handed on, which runs SS in compose mode; and `pin` goes to the workflow's data context. Step c passes `auto`, `threshold` and `flags`.
   - c. **Invoke the workflow**: invoke the entry's `skill`, by that exact name, with `{headless_mode}` = true, `{pipeline_mode}` = true, `{pipeline_alias}` set to the parse's `alias` (`forge-auto`, `forge`, `forge-quick`, `maintain`, or `null` for ad-hoc sequences), its `inputs` as step b passes them, and any `flags` in them as given (`--from-test-report`). An `auto` in `inputs` invokes the workflow as `<code>[auto]` (`AN[auto]`, `BS[auto]`), which routes it to its auto-mode steps. A `threshold` in `inputs` is TS's plan `min`, so invoke TS with `--threshold=<min>`: TS applies it, with its caps and its 80% floor fallback, and settles the verdict step d reads. `{pipeline_mode}` is how a workflow knows it runs inside a pipeline, since `{pipeline_alias}` is null for an ad-hoc sequence. When the workflow's last step finishes, control returns here: continue with d, even when that step reads as the end of the run.
   - d. **Record the step** in the journal before anything else, so a chain stopped from here on loses nothing. Hand it the result envelope line the workflow just printed (`SKF_TEST_RESULT_JSON: {...}` and the like), from the skf-forger skill root:

     ```bash
     uv run "{skill-root}/scripts/pipeline-journal.py" step --journal "<journal>" --code <code> --forge-data-folder "{forge_data_folder}" --skills-output-folder "{skills_output_folder}" --sidecar "{sidecar_path}" --envelope <<'SKF_RESULT'
     <the envelope line the workflow printed>
     SKF_RESULT
     ```

     Hand it that line only, never a `-latest.json` result file: a workflow can halt after writing its file, or abort before writing one, so the file may not describe this run. After a CS `--batch` run (a `batch` in its `inputs`), hand it every `SKF_CREATE_SKILL_RESULT_JSON` line the batch printed, one per brief: the step completes only when every brief compiled, else it halts with the first failed brief's reason, and it records each brief's `skill_name` for the next step. A workflow that printed no envelope line has no result to read, whatever the process exit code: it was cut off, or could not write its result, so leave the heredoc empty: the step is recorded `halted` with `no-result`. The call is the circuit breaker. After AN, TS, AS or VS it runs the gate on the line, with the next code in the plan and AN's plan `min` (after AS, also with the forge data folder, the skills folder, the sidecar and the skill AS audited: its bracket, else the journal's skill), and records the gate's `decision`: `continue` goes on, `skip` passes over the workflows the gate names and records each `skipped` (a CLEAN AS passes over US, and over TS and EX too where they come right after it when the skill is current: its active version passed its test and is exported, with no drift on record, and neither `forge-tier.yaml` nor `preferences.yaml` has changed since that test; a step whose bracket names another skill is never passed over), and `halt` stops the pipeline with the gate's `reason` as the halt reason (for TS, the verdict: `FAIL`, `INCONCLUSIVE` or `pass-with-drift`). Compare no score with a threshold here: TS took `[min:N]` as `--threshold` in c and settled its own verdict. After any other workflow it reads the line's `status` and records the step `completed`, or `halted` with the workflow's halt reason. Whatever the step's status, it records the value each workflow hands on: CS, QS, SS and US hand on `skill_name=<name>`, AN and BS `brief_path=<path>`, and RA `architecture_doc_path=<path>`, and a completed step whose line names none halts with `handoff-missing`. AS's `target_ref` is the gate's: when upstream moved, the gate names it in its `handoff`, and `step --envelope` records it. The result and report paths the line names are recorded too. SF follows its entry under Special behaviors, and when SF displayed a line that is no envelope line, record that line as its halt reason instead:

     ```bash
     uv run "{skill-root}/scripts/pipeline-journal.py" step --journal "<journal>" --code SF --status halted --reason - <<'SKF_REASON'
     <the line SF displayed>
     SKF_REASON
     ```

     The call prints the step it `recorded`, with its `status` and `reason`, the steps a gate `skipped`, the `gate` decision (null after a workflow with no gate), the `next` plan entry, with its `skill`, `description` and `inputs` (null after a halt or the last step), and the run's `data`. After a `skip`, report the gate's `message` and the codes of the steps `skipped`; when `skipped` is empty, the next step works on another skill and runs, so report instead that the gate passed over no step. An error with `retry` true means the call lacked what its `message` names: run it again with that. On any other error, or no JSON object, the chain stops, with the `message` (or what it printed) as the halt reason. After a halt (the `recorded` step's `status` is `halted`, whatever the `gate` decided), or when the chain stops, go to step 5. When the call's `boundary` is `handoff`, the call parked the chain for a new session: go on with e, then with step 7. When it is `offer` or `advice`, go on with e, then with f. Otherwise go on with e, then with the `next` entry, or with step 5 when there is none.
   - e. **Report completion:** "Pipeline [{current}/{total}]: {code} complete ({brief summary of output})."
   - f. **A fresh session after Create Skill** (boundary `advice` or `offer`: Create Skill ran, Test Skill is next, and the chain started interactively). By the boundary:
     - **`advice`**, the default: say in two sentences why a fresh session helps and how to get one next time: Create Skill alone fills most of a context window, so Test Skill, which loads the whole skill again, runs better in a fresh session; next time, set `offer_fresh_session: true` in `preferences.yaml`, which has Ferris offer one fresh session at this point, or, for a script, start the chain with `--split-sessions`, which runs every workflow in a session of its own. Name nothing to do now: the chain goes on at once, so Test Skill is already running when the user reads this. Ask nothing and do not wait: go on with the `next` entry in this session, so the chain never stops here.
     - **`offer`**, which the user opted in to: say in two sentences why: Create Skill alone fills most of a context window, so Test Skill, which loads the whole skill again, runs better in a fresh session; a fresh session resumes the chain from its journal, with nothing lost. Then ask once, and wait: **[F]** go on in a fresh session, or **[C]** go on here. The default is C, so this never forces a split. On F, park the chain, from the skf-forger skill root:

       ```bash
       uv run "{skill-root}/scripts/pipeline-journal.py" handoff --journal "<journal>"
       ```

       and go to step 7 with the `handoff` it prints. If it prints no JSON object, or its `status` is not `ok`, say so in one line and go on here. On C, or any other answer, go on with the `next` entry in this session.

5. **Result contract**: write the pipeline result from the journal, from the skf-forger skill root:

   ```bash
   uv run "{skill-root}/scripts/pipeline-journal.py" finish --journal "<journal>" --result-dir "{sidecar_path}" --halt-reason - <<'SKF_REASON'
   <the reason the chain stopped with>
   SKF_REASON
   ```

   The heredoc holds the reason the chain stopped with when no `step` call recorded it, such as a `step` call that failed. When a `step` call recorded the stop, or the chain ran to its end, leave the heredoc empty. The call prints the pipeline's `pipeline_status`, its `halt_reason` and, after a halt, its `route`: the next action. If it prints no JSON object, or its `status` is not `ok`, say so in step 6: the chain's own outcome stands.

6. **Pipeline summary.** After all workflows complete (or on halt), present: completed workflows with key outputs; the failed/halted workflow (if any) with its halt reason; remaining unexecuted workflows; and a next-steps recommendation, which after a halt is step 5's `route`.

7. **End a parked session.** A `handoff` boundary in step d, or the F answer to f, parked the chain at its `handoff`'s `resume_at`, so this session runs no further workflow and writes no pipeline result: the chain is not over, and the session that runs its last workflow writes it. Present the step 6 summary for the workflows this session ran, with the `handoff`'s `remaining` codes as the workflows left, and as the next step its `prompt`, run in a new session, which names this chain's run and resumes it from the journal, with no context carried over, whatever other chain parks or finishes meanwhile. Then end by what parked the chain:
   - **A `handoff` boundary** (the chain's invocation carried `--split-sessions`): add that the chain runs one workflow per session because its invocation carried `--split-sessions`, and that an invocation without it keeps a whole chain in one session. Its `prompt` carries `--headless` because `--split-sessions` is meant for a script that runs each session with `claude -p "<prompt>"`. Then display the `handoff`'s `line` verbatim as the very last line, and print nothing after it: the script reads it.
   - **The F answer to f**: end instead on the `prompt` in a code block of its own, the exact line to paste into the new session (`/skf-forger resume <run_id>`; `@Ferris resume <run_id>` works too), and ask nothing more. This `prompt` never carries `--headless`: the user is at the keyboard and resumes the chain by hand.

## Resume

When the user accepts the offer On Activation step 5 made, or picks `resume`, run the chain from its journal instead of a new invocation: steps 1 and 2 are skipped, since the journal holds the plan the first parse produced. When On Activation step 5 printed `choose` and the user has not named a chain, show its `chains` (each one's `run_id`, `skill_name`, `route` and `updated_at`) and ask which to resume; the one they name is the offer, with its own `journal` and `user_action`. In `{headless_mode}`, ask nothing: the first of its `chains`, the newest, is the offer, and the others stay parked for the next `resume`. With no offer from On Activation step 5, HALT with "**Nothing to resume.**" and that call's `message` (or what it printed, when that is no JSON object); in `{headless_mode}`, first write the failed pipeline result as step 1 does, with the halt reason `nothing-to-resume: <message>`. When the offer has a `user_action`, first confirm the user did it; in `{headless_mode}`, ask nothing: write the failed pipeline result as step 1 does, with the halt reason `user-action-required: <user_action>`, then HALT with that reason. That record holds no step, so it supersedes no journal and the next start offers the chain again. A headless offer whose `user_action` is null goes on. Then bind `{pipeline_sessions}` as step 3 does (`single` for a headless start, else `offer` when `derived.offer_fresh_session` is true, else `advice`; the journal keeps `--split-sessions` and `--one-session`, and `reopen` applies them), and from the skf-forger skill root:

```bash
uv run "{skill-root}/scripts/pipeline-journal.py" reopen --journal "<journal>" --sessions {pipeline_sessions}
```

`<journal>` is the path the offer named. In `{headless_mode}`, when the pick named no run id, add `--newest` to the call: when other chains wait parked, it prints one entry in `warnings` that names the chain it took and each other one with the prompt that resumes it, and `finish` copies that entry into the pipeline result. Say it in one line, and again in step 6's summary. The call prints the plan entries still to `run`, the `next` entry, the first of them, with its `inputs`, the `alias`, the first workflow's `args` and the `data` earlier steps handed on. If it prints no JSON object, or its `status` is not `ok`, HALT with what it printed; in `{headless_mode}`, first write the failed pipeline result as step 1 does, with its `message` (or what it printed, when that is no JSON object) as the halt reason, as step 4 does for a `start` that failed. Otherwise go on with step 3, then step 4 from that `next` entry, without step 4's `start` call (every `step` call names this `journal`): `{pipeline_alias}` is `alias`, and each entry runs with its `inputs`, as the `next` entry prints them.

## Special behaviors

- **`SF` before an alias:** `SF forge-auto <repo-or-doc-url>`, or SF before any alias (`SF maintain <skill>`, the legacy `SF deepwiki <url>`), runs SF first, then the alias's chain: the parse keeps the alias and its threshold (forge-auto's `TS[min:90]`), and the arguments after the alias go to the workflow after SF.
- **`SF` in a sequence:** SF writes no result file; the one `SKF_SETUP_RESULT_JSON` envelope line it displays is its output, which step d records. Continue on `status` `success`. Any other status halts the pipeline, with that status and any `error.reason` as the halt reason; so does a run that displays no envelope line, with the line it did display as the reason (step d's `--status halted` call), or `no-result` when it displayed none (step d's empty heredoc).
