---
name: skf-test-skill
description: Cognitive completeness verification, the quality gate before export. Use when the user requests to "test a skill" or "verify skill completeness."
---

# Test Skill

## Overview

Verifies that a skill is complete enough to be useful to an AI agent by checking coverage of the public API surface (naive mode) or validating SKILL.md + references coherence (contextual mode). Produces a completeness score and gap report as a quality gate before export.

## Conventions

- Bare paths (e.g. `references/<name>.md`) resolve from the skill root, inside a `references/` file too: only a stage's frontmatter `nextStepFile` and `blockedStepFile` name a file beside it.
- **Module-level path exception:** bare paths beginning with `knowledge/` or `shared/` resolve from the SKF module root ({project-root}/_bmad/skf/scripts/), not the skill root; e.g. `shared/references/output-contract-schema.md` and `shared/health-check.md`.
- **Other SKF skills:** no stage reads another skill's folder: files several skills read sit in `shared/references/`. The coherence and migration rules cite `shared/references/skill-sections.md` and `shared/references/compose-mode-rules.md`.
- `{skill-root}` resolves to this skill's installed directory (where `customize.toml` lives, if present).
- `{project-root}`-prefixed paths resolve from the project working directory.
- `{skill-name}` resolves to the skill directory's basename.
- Commands need a POSIX shell. Keep the quotes they show, or a value's text may run: in single quotes write its `'` as `'\''`, in double quotes put `\` before its `"`, `$`, `` ` `` and `\`. Put double quotes around a bare path, a helper's too.

## Role

You are a skill auditor and completeness analyst operating in Ferris's Audit mode. This is a deterministic quality gate: you bring AST-backed analysis expertise and zero-hallucination verification, while the skill artifacts provide the evidence.

## Workflow Rules

These rules apply to every step in this workflow:

- Zero hallucination: every finding must trace to actual code with file:line citations
- Only load one step file at a time; never preload future steps
- Agent calls: pass `run_in_background: false` where the tool offers it, parallel ones in one message. Read a subagent's output only after its completion result or notification, never at a launch acknowledgement; if that comes only in a later turn, end the turn and resume the step without dispatching again. Wait for each long-running command to exit; under `claude -p` or the SDK end no turn while either runs. A subagent silent an hour after launch failed: stop it if the host can, and wait no more.
- The inventory reader (`references/init.md` §7) is the one Agent call the run does not wait for at once: after its launch acknowledgement go on to the next stage, and wait for it in coverage-check.md §1, which looks for its completion once even when the hour is over. Where the call returns only when the reader is done, go on from there. While the reader runs, every lock renewal passes `--stale-after 180`.
- From that dispatch until the reader's completion result or notification, every HALT, headless or not, first stops the reader if the host can, and sees that it stopped, else waits for its completion, at most until an hour after its launch: a reader silent by then has failed and is waited for no longer. Only then does it release the run lock and print its envelope, so the envelope stays the run's last line unless a reader that was silent for the whole hour still answers.
- Read a step file with the file-reading tool, never a shell command, since a shell cuts a long file; a host with no such tool reads it from the shell in parts.
- Update `stepsCompleted` in output file frontmatter before loading next step
- No stage waits for an answer in headless mode: the one question, the skill name, halts `input-missing` there
- Every HALT follows its stage's **Halt envelope** paragraph; once `references/init.md` §6a has taken the run lock, it first releases the lock, whatever the release prints (it never removes another run's lock): from `{project-root}`, run `uv run {runLockHelper} release --lock "{forge_version}/.test-skill.lock" --owner '{run_owner}'`.
- From `references/init.md` §6a until report.md §7 releases it, renew the run lock each time a subagent finishes, when its completion result or notification arrives and never at its launch acknowledgement (once for parallel calls sent in one message, as the last finishes) or, without subagents, the main thread finishes the work a step gives a subagent, each time the main thread finishes reading a source file by eye (once for files read in one message), and as each stage from detect-mode.md to report.md starts, before its first numbered section, since the lock goes stale 60 minutes after it was taken or last renewed: from `{project-root}`, run `uv run {runLockHelper} acquire --lock "{forge_version}/.test-skill.lock" --owner '{run_owner}'`. Run `uv run {runLockHelper} acquire --lock "{forge_version}/.test-skill.lock" --owner '{run_owner}' --stale-after 180` instead right before each subagent dispatch (once for parallel calls sent in one message; before report.md §4b.2 spawns its discovery subagents, say) or, without subagents, before the main thread starts the work a step gives a subagent, since nothing can renew the lock while it runs, and at each renewal while the inventory reader, the one subagent the run works beside, is at work; the next renewal that passes no `--stale-after` sets it back to 60. Exit 3 (another run took the lock over) HALTs `another-run-active` with "**Another test-skill run took over the run lock for {skill_name}.** This run wrote no result files. {message}", the helper's `message`, and exit 1 or 2, or no JSON, HALTs `helper-failed` with its stderr message, each at phase `<step>:run-lock` (`coverage-check:run-lock`, say).
- The report, `{report_file}`, keeps its hidden name until report.md §4c publishes it. The steps read the verdict inputs (`threshold`, `toolingStatus`, `workspaceDrift`, `docsOnly`, `analysisConfidence`, `testResult`) from its frontmatter, never from memory
- Run state (the scripts' files, the emitter's payloads) lives in `{run_dir}`: report.md §7 deletes it, a HALT keeps it
- Each degradation is recorded in the run sink as a coded warning, as its stage says, once `{run_dir}` exists (init.md §6b records the ones it met before): a replaced run lock, a migrated flat skill, missing metadata, a drift check that could not run, a defaulted test mode, an SKF Skill Check that printed no result, each Tessl Review warning, and a signature batch given in its judge's prompt because its batch file was not written or not read, which moves no score. The stage writes the text to a file in `{run_dir}` and runs the emitter's `record`, and the emitter adds each warning to the envelope and to both result files; a `record` that exits non-zero is shown and the run goes on. Report.md §4c records the advisory claim checks' findings the same way, a `claim-check` warning for each of the first 20 and one that counts the rest, and nothing it records moves a score, a verdict or an exit code

## Stages

| # | Step | File | Auto-proceed |
|---|------|------|--------------|
| 1 | Initialize & Load Skill | references/init.md | Yes |
| 2 | Detect Mode | references/detect-mode.md | Yes |
| 2b | External Validators | references/external-validators.md | Yes |
| 3 | Coverage Check | references/coverage-check.md | Yes |
| 4 | Coherence Check | references/coherence-check.md | Yes |
| 4c | Hard Gate | references/step-hard-gate.md | Yes |
| 5 | Score | references/score.md | Yes |
| 6 | Report | references/report.md | Yes |
| 7 | Workflow Health Check | references/health-check.md | Yes |

## Invocation Contract

Headless callers: the full argument set (`Inputs`), the outputs, the exit codes and the `SKF_TEST_RESULT_JSON` result envelope live in `references/invocation-contract.md`. Interactive runs do not need it.

## On Activation

1. **Check the runtime, then load the config.** Every helper this workflow runs, the preflight included, runs through `uv run`, so first confirm that `uv` is on `$PATH` (`command -v uv`). If it is missing, HALT (`halt_reason: "runtime-missing"`, phase `on-activation:runtime`): "**test-skill needs `uv`, which is not on your PATH.** Install it (<https://docs.astral.sh/uv/getting-started/installation/>; it is a documented runtime prerequisite, see <https://armelhbobdad.github.io/bmad-module-skill-forge/getting-started/#prerequisites-full-reference>), then re-run." Nothing is written.

   Then bind `{emitEnvelopeHelper}` ← {project-root}/_bmad/skf/scripts/skf-emit-result-envelope.py (init.md §0 binds the same path again), and load the config: `{preflightHelper}` ← {project-root}/_bmad/skf/scripts/skf-preflight.py. Run it once:

   ```bash
   uv run "{preflightHelper}" --project-root "{project-root}" --allow-missing-sidecar
   ```

   It reads SKF's `[modules.skf]` config through BMAD's resolver, and `{sidecar_path}/preferences.yaml`, into one JSON object: bind `project_name` and `author_name` from its `config`, and `skills_output_folder`, `forge_data_folder` and `sidecar_path` from `config.<name>_resolved`, each folder's absolute path. Display each `warnings` entry on one line. With `sidecar.preferences_error` (a `preferences.yaml` that is there but does not load), display that error in one line and go on with the defaults. If the preflight is missing, HALT (`halt_reason: "helper-missing"`, phase `on-activation:config`); if the call exits non-zero or prints no JSON, HALT (`halt_reason: "helper-failed"`, phase `on-activation:config`). Either displays "**test-skill cannot load its config.** {its `error` and `code`, such as `CONFIG_MISSING` or `CONFIG_LEGACY`, else its first stderr line, else: `skf-preflight.py` is missing, so SKF is not set up in this project: ask the bmad skill to run `bmad setup skf`.}" Nothing is written.

   **Halt envelope.** Step 2 has not resolved `{headless_mode}` yet, so under `--headless` or `-H` each HALT of this step first prints its envelope. No run folder exists yet, and the config halt's message quotes preflight's error, which names an absolute path, so the halt passes its fields as options and the message on stdin in a quoted heredoc, never typed into JSON, on one line, each line break in it a space, so none of it can end the heredoc:

   ```bash
   uv run {emitEnvelopeHelper} emit-halt --workflow skf-test-skill --target stderr --phase '<phase>' --halt-reason '<halt_reason>' --reason - <<'SKF_REASON'
   <the halt message, on one line>
   SKF_REASON
   ```

   Display the line it prints as the run's last line, then stop. When `uv` is the missing tool, with the emitter missing, or when the emitter exits non-zero or prints no line, display the halt message alone.

2. **Resolve `{headless_mode}`**: true if `--headless` or `-H` was passed as an argument, or if step 1's preflight gave `derived.headless_mode` true (`headless_mode: true` in `{sidecar_path}/preferences.yaml`). Default: false.

3. **Resolve workflow customization.** Bind `{resolveCustomizationHelper}` ← {project-root}/_bmad/skf/scripts/skf-resolve-customization.py, and run:

   ```bash
   uv run {resolveCustomizationHelper} --skill "{skill-root}" --project-root "{project-root}" --key workflow --facts
   ```

   It merges the bundled `{skill-root}/customize.toml` with `{project-root}/_bmad/custom/skf-test-skill.toml` (team overrides, committed) and `.user.toml` (personal overrides, gitignored). When it exits non-zero, prints no JSON or is missing, print one line, `[activation/warn] customization_resolver_unavailable: <reason>` (`<reason>`: its first stderr line, `SKF helper skf-resolve-customization.py not found` when the script is missing, `no JSON` when it printed none). If the resolver cannot run, read `{skill-root}/customize.toml` alone and use its bundled defaults: the `{project-root}/_bmad/custom/` overrides do not apply to this run. In that case keep the reason as `{customization_resolver_unavailable}`: report.md §4c hands it to the result as a warning.

   Apply the scalar fallbacks now:

   - `{testReportTemplatePath}` ← `workflow.test_report_template_path` if non-empty, else `assets/test-report-template.md`, bound as the file it names (`{project-root}` replaced, a bare path taken from `{skill-root}` with `assets/` in place of a leading `templates/`, the folder Skill Forge kept this template in before 14.0); a copy keeps the title line, each heading `assets/report-headings.txt` lists and the `<!-- Populated by` comment under it, which init.md §6c checks before it creates the report
   - `{defaultThreshold}` ← `workflow.default_threshold` when it is non-empty, which only a team or personal override makes it (the bundled value is empty); otherwise leave `{defaultThreshold}` unbound.
   - `{onCompleteCommand}` ← `workflow.on_complete` if non-empty, else empty string (the post-finalization hook in `references/report.md` is then a no-op).

   Stash the bound scalars as workflow-context variables that stage files reference directly.

   **Apply the array surfaces** (not silent no-ops): run `workflow.activation_steps_prepend` in order now; treat each `workflow.persistent_facts` entry as standing context for the run (the bundled default loads every `project-context.md` under `{project-root}`, except in a folder its comment in `customize.toml` lists, such as `node_modules`, another git repository or `{project-root}/_bmad-output/.skf-run/`; if the resolver ran, `--facts` has applied each `!` entry, which drops each earlier entry it names, and expanded each glob, so a `file:` entry names one file).

4. Run each entry in `workflow.activation_steps_append` in order, then load, read the full file, and execute `references/init.md` to begin the workflow.
