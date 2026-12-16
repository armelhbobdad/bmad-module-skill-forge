---
nextStepFile: 'health-check.md'
# `{emitEnvelopeHelper}`: builds the result envelope. HALT if it is
# missing when section 4 emits the envelope.
emitEnvelopeHelper: '{project-root}/_bmad/skf/scripts/skf-emit-result-envelope.py'
---

# Step 4: Forge Status Report

## STEP GOAL:

Display the FORGE STATUS banner that `{emitEnvelopeHelper}` renders from the run folder and the run's options (tier, tools, an upgrade for each tool below its minimum version, tier changes and tool-set deltas on re-runs, and a REQUIRED TIER NOT MET block on a required-tier miss), or, when `{quiet_mode}` is true, save the schema-locked `SKF_SETUP_RESULT_JSON` envelope it builds from the same inputs and display it last, as the run's one line.

## Rules

- The FORGE STATUS lines come from `render-report`: display them (translated when needed), and never compose, add or drop a line yourself
- Never inline-render the envelope JSON: the script owns the schema; drift breaks pipelines
- Display messages only when `{quiet_mode}` is false; the one exception is the envelope line section 4 builds, which section 5 displays last
- When `{quiet_mode}` is true, write no assistant text at all between tool calls: no status, progress or step-transition notes, however brief
- If section 4 finds `{emitEnvelopeHelper}` missing, halt with phase `step 4:helper-missing`, `path` set to its frontmatter path, and reason `Setup cannot proceed: skf-emit-result-envelope.py was not found. Ask the bmad skill to run bmad setup skf from the project root, then re-run /skf-init-forge.` With no envelope helper to call, display that reason alone as the run's one line (`references/halt-contract.md`)

## MANDATORY SEQUENCE

### 1. The Report Options

Sections 2 and 4 read the helper outputs the run folder holds (`detect-tools.json`, `ccc-exclusions.json`, `seed-sidecar.json`, `qmd-classify.json`, `qmd-remove.json` and `clean-stale.json`, each when its step ran the helper) and take the run's paths from `--project-root`, `--sidecar-path` and `--forge-data-folder` (the folders On Activation bound from preflight). No step types a payload: both calls end with the same option group, `[--orphan-action {orphan_action}] [--headless] [--quiet] [--customization-resolver-unavailable-from "{run_dir}/resolver.err"]`, each bracket kept only when its value holds, and then with `< /dev/null`, which the emitter reads as the empty payload `{}`, so neither call reads or waits on a stdin the host left open (section 4 then saves its stdout in `{run_dir}/envelope.line`):

- `--orphan-action {orphan_action}` when `{orphan_action}` is non-null, `--headless` when `{headless_mode}` is true, and `--quiet` when `{quiet_mode}` is true: from these flags and the staged classification the emitter records the step 3 orphan decision, with its `source`, its count and, after a removal, the collections removed and not removed.
- `--customization-resolver-unavailable-from "{run_dir}/resolver.err"` when SKILL.md On Activation item 6 bound `{customization_resolver_unavailable}` to a reason: the emitter reads the reason from that file, folds it to one line and escapes it, and the envelope warns that the `{project-root}/_bmad/custom/` overrides were not applied.

`error` stays `null`: a halt that names a phase never reaches this step, because it displays its own blocked envelope.

### 2. Display Forge Status Report (skip when `{quiet_mode}` is true)

Render the banner from the run folder and section 1's options:

```bash
uv run {emitEnvelopeHelper} render-report --run-dir "{run_dir}" --project-root "{project-root}" \
    --sidecar-path "{sidecar_path}" --forge-data-folder "{forge_data_folder}" \
    [--orphan-action {orphan_action}] [--headless] [--quiet] [--customization-resolver-unavailable-from "{run_dir}/resolver.err"] < /dev/null
```

Display its stdout as one code block, so its alignment holds, keeping every line in its order. When the conversation is in a language other than English (BMAD's `_bmad/custom/rules.toml` can set one), translate only the prose and keep paths, commands, flags, tool names and tier names as they are. If the script exits non-zero, or `{emitEnvelopeHelper}` is missing, display one line instead, `FORGE STATUS could not be rendered: <message>`, where `<message>` is the `message` of its stderr JSON, or `skf-emit-result-envelope.py was not found`. When `{run_dir}/seed-sidecar.json` holds `"preferences": "created"` or `"gitignore": "added"`, follow it with the line that names those writes, which the banner would have listed, keeping only the parts that happened: `Created {sidecar_path}/preferences.yaml from Skill Forge's defaults. Added _bmad/_memory/ to .gitignore.` Then continue: the forge is configured either way.

### 3. Required-Tier Failure Block (skip when `{quiet_mode}` is true)

If section 2 displayed `FORGE STATUS could not be rendered` and `{require_tier_satisfied}` is `false`, display one line: `REQUIRED TIER NOT MET: --require-tier {require_tier}, detected {calculated_tier}, missing <tools>`, where `<tools>` is `{require_tier_failure_missing_tools}` joined with `, `, so the section 5 halt shows its cause. A banner that rendered already ends with the REQUIRED TIER NOT MET block: display nothing more.

### 4. Emit Headless JSON Envelope

When `{quiet_mode}` is `true`, run `{emitEnvelopeHelper}` with section 1's options; `--run-dir` makes it read the staged helper outputs, and the three path options give it the run's paths. It writes the single prefixed line `SKF_SETUP_RESULT_JSON: {…}` to `{run_dir}/envelope.line`, so the line waits on disk and this section displays nothing. It is the only line a quiet run displays, and in a standalone run it must be the run's final message, because `claude -p` prints only the final message: section 5 ends the run with the tool call that prints it, and that output is displayed verbatim as its own line (no code fence, no preface, no commentary), with nothing of setup's after it.

**On-complete disclosure.** When `{quiet_mode}` is true, `{onCompleteCommand}` is non-empty and `{require_tier_satisfied}` is not `false` (only then does section 5 carry out the hook), name it among the run's warnings before the emitter runs, as {project-root}/_bmad/skf/scripts/shared/references/on-complete-disclosure.md section 1 says: the envelope is the only line a quiet run displays. Once the emitter has run, delete the warning it read with `rm -f "{run_dir}/warnings.jsonl"`, so section 5 leaves the run folder empty.

```bash
uv run {emitEnvelopeHelper} emit --run-dir "{run_dir}" --project-root "{project-root}" \
    --sidecar-path "{sidecar_path}" --forge-data-folder "{forge_data_folder}" \
    [--orphan-action {orphan_action}] [--headless] [--quiet] [--customization-resolver-unavailable-from "{run_dir}/resolver.err"] < /dev/null > "{run_dir}/envelope.line"
```

**If the script exits non-zero:** a value in a staged helper output is malformed, and `{run_dir}/envelope.line` is empty. Display nothing and continue (a missing JSON envelope on a quiet run is a degraded but non-fatal state: the pipeline observer sees no envelope and treats the run as not completed cleanly).

### 5. Delete the Run Folder and Finish

After the forge status report and any failure block have been displayed (when `{quiet_mode}` is true, once section 4 has run), delete the helper outputs in the run folder, and the folder itself when `{quiet_mode}` is false:

```bash
rm -f "{run_dir}/detect-tools.json" "{run_dir}/detect-tools.err" "{run_dir}/ccc-exclusions.json" "{run_dir}/write-tools.err" "{run_dir}/seed-sidecar.json" "{run_dir}/seed-sidecar.err" "{run_dir}/forge-data-dir.err" "{run_dir}/qmd-classify.json" "{run_dir}/qmd-remove.json" "{run_dir}/clean-stale.json" "{run_dir}/resolver.err" [&& rmdir "{run_dir}"]
```

Keep the bracket only when `{quiet_mode}` is false: a quiet run still holds `{run_dir}/envelope.line`, which its last tool call below prints before it deletes the file and the folder.

Then:

- If `{require_tier_satisfied}` is `false`, halt the workflow here without chaining to step 5. When `{quiet_mode}` is true, end with one tool call, `cat "{run_dir}/envelope.line" && rm -f "{run_dir}/envelope.line" && rmdir "{run_dir}"`, and display its output verbatim as the run's final message in a standalone run (nothing when it printed nothing); when `{pipeline_mode}` is true, control then returns to the forger, which reads the envelope's `tier_failure` status. This halt emits no blocked envelope: the `tier_failure` envelope is its one line. The tier miss is terminal; `{onCompleteCommand}` does not fire on a failed run.
- Otherwise the forge is fully configured. If `{onCompleteCommand}` (resolved from `workflow.on_complete` at activation) is non-empty, carry out that instruction now: this is the workflow's terminal skill-specific action (for example, notify an onboarding channel). Then display the line {project-root}/_bmad/skf/scripts/shared/references/on-complete-disclosure.md section 2 gives, unless `{quiet_mode}` is true: a quiet run displays nothing about it but its envelope, which section 4 made name the hook. When `{quiet_mode}` is true, then end with one tool call, `cat "{run_dir}/envelope.line" && rm -f "{run_dir}/envelope.line" && rmdir "{run_dir}"`, and display its output verbatim as the run's final message in a standalone run (nothing when it printed nothing); when `{pipeline_mode}` is true, control then returns to the forger, which keeps chaining. A quiet run stops there, without loading `{nextStepFile}`: it runs no health check. When `{quiet_mode}` is false, load `{nextStepFile}`, read it fully, and execute it.

On a success where `{quiet_mode}` is false, the health-check step is the true terminal step: do not stop after the report on a passing run even though it reads as final.
