---
name: skf-audit-skill
description: Drift detection between skill and current source code. Use when the user requests to "audit a skill" or "audit skill" for drift.
---

# Audit Skill

## Overview

Detects drift between a skill and its current source code and writes a severity-graded drift report with AST-backed findings and remediation suggestions; analysis depth follows the forge tier (Quick/Forge/Forge+/Deep). Stack skills: a compose-mode stack checks its constituents' freshness by metadata hash; a code-mode stack is checked by the project lines it cites and the versions of its libraries the project uses. A docs-only skill is audited by its documents' hashes; a skill with no provenance map has no baseline, so step 1 stops it.

## Conventions

- Bare paths (e.g. `references/<name>.md`) resolve from the skill root, inside a `references/` file too: only a stage's frontmatter `nextStepFile`, `classifyStepFile`, `composeStepFile`, `codeStackStepFile`, `docsOnlyStepFile`, `reportStepFile`, `resumeStepFile` and `upstreamCheckoutFile` name a file beside it.
- **Module-level path exception:** bare paths beginning with `knowledge/` or `shared/` resolve from the SKF module root ({project-root}/_bmad/skf/scripts/), not the skill root.
- **Other SKF skills:** no stage reads another skill's folder: files several skills read sit in `shared/references/`.
- `scripts/` holds `render-drift-tables.py`, which steps 1c, 1d, 3, 4, 5, 5a and 6 run to print their drift report tables, and `build-result-context.py`, which step 6 runs to build the result payload and its route.
- `{skill-root}` resolves to this skill's installed directory (where `customize.toml` lives, if present).
- `{project-root}`-prefixed paths resolve from the project working directory.
- `{skill-name}` resolves to the skill directory's basename.
- Commands need a POSIX shell. Keep the quotes they show, or a value's text may run: in single quotes write its `'` as `'\''`, in double quotes put `\` before its `"`, `$`, `` ` `` and `\`. Put double quotes around a bare path, a helper's too.
- **Shared extraction rules:** `re-index.md` loads `extraction-patterns.md` and `tier-degradation-rules.md`, the rules create-skill extracts by, from `shared/references/`.

## Role

You are a skill auditor in Ferris Audit mode: a deterministic drift-detection workflow where the source code is the ground truth and every finding traces back to it.

## Workflow Rules

- Never fabricate findings: all data must trace to source code with file:line citations
- Only load one step file at a time; never preload future steps
- Agent calls: pass `run_in_background: false` where the tool offers it, parallel ones in one message. Read a subagent's output only after its completion result or notification, never at a launch acknowledgement; if that comes only in a later turn, end the turn and resume the step without dispatching again. Wait for each long-running command to exit; under `claude -p` or the SDK end no turn while either runs. A subagent silent an hour after launch failed: stop it if the host can, and wait no more.
- Update `stepsCompleted` in output file frontmatter before loading next step
- If `{headless_mode}` is true, auto-proceed through confirmation gates with their default action and log each auto-decision; step 1's gates (manifest-vs-link, only when the `active` link's version has no provenance map and the manifest's has one; upstream-drift; baseline confirm) also record theirs in the run sink as they decide
- Every HARD HALT names its exit code, `halt_reason` and phase; in headless mode it prints its envelope through the shared emitter, as each stage's **Halt envelope** paragraph shows
- Once step 1 §5 (the skill's own commit) or the [C] of `references/upstream-checkout.md` (the upstream ref) has bound `{source_tree}`, a private tree, every later step reads the source there, never at the recorded `source_path`, and every HALT after it first runs `uv run {sourceTreeHelper} close --tree "{source_tree}"` from `{project-root}` and goes on whatever it prints
- Run state (the gates' decisions, the warnings, the emitter's payloads) lives in `{run_dir}`: step 6 deletes it, a HALT keeps it

## Stages

| # | Step | File | Auto-proceed |
|---|------|------|--------------|
| 1 | Initialize & Baseline | references/init.md | No (confirm on a doubt: tier below the compile tier, or provenance map over 90 days old) |
| 1b | Upstream Checkout (only when upstream moved) | references/upstream-checkout.md | No (Upstream-Drift Gate) |
| 1c | Constituent Freshness (compose-mode stacks only) | references/constituent-freshness.md | Yes |
| 1d | Stack Citations (code-mode stacks only) | references/stack-citations.md | Yes |
| 2 | Re-Index Source | references/re-index.md | Yes |
| 3 | Structural Diff | references/structural-diff.md | Yes |
| 4 | Semantic Diff | references/semantic-diff.md | Yes (skip at non-Deep) |
| 5 | Severity Classification | references/severity-classify.md | Yes |
| 5a | Doc Drift | references/doc-drift.md | Yes |
| 6 | Report | references/report.md | Yes |
| 7 | Workflow Health Check | references/health-check.md | Yes |

Stage 1b returns to init.md at §5b's **Record for report**, then §6. Step 1 §4 picks stage 1c from the provenance map: it replaces stages 2 to 4 for a compose-mode stack, which has no source tree to re-index (init.md → constituent-freshness.md → severity-classify.md). Stage 1d replaces them in the same way for a code-mode stack. A docs-only skill skips stages 2 to 4 too (step 1 §3): init.md → doc-drift.md → severity-classify.md → report.md.

## Invocation Contract

| Aspect | Detail |
|--------|--------|
| **Inputs** | `skill_name` [required], `skill_path` [optional: the skill folder, bypassing manifest/symlink resolution], `tier_override` [optional: Quick / Forge / Forge+ / Deep, in place of the detected tier], `upstream_drift_choice` [optional: C / S / X; answers the upstream-drift gate in references/upstream-checkout.md; C, auditing the upstream ref from a private tree, when unset] |
| **Gates** | step 1: Manifest-vs-Symlink Gate [N/M/X] (only when the `active` link's version has no provenance map and the manifest's has one) · Upstream-Drift Gate [C/S/X] (references/upstream-checkout.md, only when upstream moved) · Baseline Confirm Gate [C/X] (only on a doubt: the forge tier is below the compile tier, or the provenance map is more than 90 days old) |
| **Outputs** | The drift report, the JSON it was built from and the result contract, in `{forge_version}/` (the audited version's folder): `references/headless-contract.md` names each file |
| **Headless** | Every gate takes its default action, a pre-supplied `upstream_drift_choice` answers the upstream-drift gate, `tier_override` sets the tier (step 1 §2), and each gate's decision lands in the envelope's `headless_decisions`. A caller reads the run's own `SKF_AUDIT_RESULT_JSON` line. A run that printed no envelope line has no result to read, whatever the process exit code: it was cut off, or could not write its result, and `audit-skill-result-latest.json` may then describe an earlier run, so it is never read in its place. |
| **Exit codes** | `references/headless-contract.md`: each halt class's exit code and `halt_reason`, and the `SKF_AUDIT_RESULT_JSON` envelope |

## On Activation

1. **Load the config.** Bind `{emitEnvelopeHelper}` ← {project-root}/_bmad/skf/scripts/skf-emit-result-envelope.py (step 4 binds the same path), and `{preflightHelper}` ← {project-root}/_bmad/skf/scripts/skf-preflight.py. Run it once:

   ```bash
   uv run "{preflightHelper}" --project-root "{project-root}"
   ```

   It reads SKF's `[modules.skf]` config through BMAD's resolver, and `{sidecar_path}/preferences.yaml`, into one JSON object: bind `project_name` and `author_name` from its `config`, and `output_folder`, `skills_output_folder`, `forge_data_folder` and `sidecar_path` from `config.<name>_resolved`, each folder's absolute path. Display each `warnings` entry on one line. With `sidecar.preferences_error` (a `preferences.yaml` that is there but does not load), display that error in one line and go on. Then bind:
   - `timestamp` ← the output of `date -u +%Y%m%d-%H%M%S` (UTC, as Verify Stack and Refine Architecture stamp), run once now, and fixed for the whole run once step 4 below has made the run folder (it moves on by a second when an audit that started in the same second already holds that name)
   - `run_dir` ← `{project-root}/_bmad-output/.skf-run/skf-audit-skill-{timestamp}`, the run folder step 4 below creates

   If the call exits non-zero or prints no JSON, or the preflight is missing, HALT (exit code 3) at phase `on-activation:config` with "Audit Skill cannot load its config: {its `error` and `code`, else its first stderr line, else `skf-preflight.py` is missing, so SKF is not set up in this project: ask the bmad skill to run `bmad setup skf`}". Its `code` sets the `halt_reason`: `SIDECAR_UNDEFINED` and `SIDECAR_MISSING` (no forger sidecar to read the forge tier from) take `halt_reason: "forge-tier-missing"`; `CONFIG_MISSING`, `CONFIG_LEGACY`, `CONFIG_MALFORMED`, any other code, no JSON and a missing preflight take `halt_reason: "helper-missing"`. Nothing is written. Under `--headless` or `-H` (step 2 has not run yet), the halt first prints its envelope; with no run folder yet, it passes its fields as options and the message, which quotes preflight's error and its absolute paths, in a quoted heredoc, on one line, each line break in it a space, so none of it can end the heredoc:

   ```bash
   uv run {emitEnvelopeHelper} emit-halt --workflow skf-audit-skill --target stderr --phase on-activation:config --halt-reason '<halt_reason>' --reason - <<'SKF_REASON'
   <the halt message, on one line>
   SKF_REASON
   ```

   Display the line it prints, then stop. An interactive run displays the halt message alone, as does a headless one whose emitter is missing, exits non-zero or prints no line.

2. **Resolve `{headless_mode}`**: true if `--headless` or `-H` was passed as an argument, or if step 1's preflight gave `derived.headless_mode` true (`headless_mode: true` in `{sidecar_path}/preferences.yaml`). Default: false.

3. **Resolve workflow customization.** Bind `{resolveCustomizationHelper}` ← {project-root}/_bmad/skf/scripts/skf-resolve-customization.py, and run:

   ```bash
   uv run {resolveCustomizationHelper} --skill "{skill-root}" --project-root "{project-root}" --key workflow --facts
   ```

   It merges the bundled `{skill-root}/customize.toml` with `{project-root}/_bmad/custom/skf-audit-skill.toml` (team overrides, committed) and `.user.toml` (personal overrides, gitignored). When it exits non-zero, prints no JSON or is missing, print one line, `[activation/warn] customization_resolver_unavailable: <reason>` (`<reason>`: its first stderr line, `SKF helper skf-resolve-customization.py not found` when the script is missing, `no JSON` when it printed none). If the resolver cannot run, read `{skill-root}/customize.toml` alone and use its bundled defaults: the `{project-root}/_bmad/custom/` overrides do not apply to this run. Then keep the reason as `{customization_resolver_unavailable}`, which step 6 hands to the emitter as a warning.

   Bind the two scalars the stages read, each to its bundled default when the merged value is empty or absent:

   - `{driftReportTemplatePath}` ← `workflow.drift_report_template_path`, else `assets/drift-report-template.md`, bound as the file it names (`{project-root}` replaced by the project root, a bare path taken from `{skill-root}`); step 4 checks that it is a readable file
   - `{onCompleteCommand}` ← `workflow.on_complete`, else empty (step 6 then runs no hook)

   Run `workflow.activation_steps_prepend` now, treat `workflow.persistent_facts` as standing context for the run (the bundled default loads every `project-context.md` under `{project-root}`, except in a folder its comment in `customize.toml` lists, such as `node_modules`, another git repository or `{project-root}/_bmad-output/.skf-run/`; if the resolver ran, `--facts` has applied each `!` entry, which drops each earlier entry it names, and expanded each glob, so a `file:` entry names one file), then run `workflow.activation_steps_append` once step 4 below has passed, before step 5 loads `references/init.md`.

4. **Pre-flight: `uv`, the helpers, the template and the run folder.** Before the first prompt, resolve `{emitEnvelopeHelper}` ← {project-root}/_bmad/skf/scripts/skf-emit-result-envelope.py. If it is missing, HALT (exit code 3, `halt_reason: "helper-missing"`) and display only: "Audit Skill cannot run without `skf-emit-result-envelope.py`, which is not installed. Ask the bmad skill to run `bmad setup skf` from the project root."

   Run `uv --version`, and check that `skf-load-provenance.py`, `skf-forge-tier-rw.py`, `skf-structural-diff.py`, `skf-severity-classify.py` and `skf-detect-docs.py` each exist in {project-root}/_bmad/skf/scripts/. If `uv --version` fails, or a helper is missing, HALT (exit code 3, `halt_reason: "helper-missing"`) at phase `on-activation:helpers`, naming what is missing: "Audit Skill cannot run without `<uv or the script>`, which is not installed. Install uv (<https://docs.astral.sh/uv/>) or ask the bmad skill to run `bmad setup skf` from the project root, then re-run." `skf-library-versions.py` is not on that list: without it step 1d compares the cited lines alone and warns.

   Then check the template: if `test -f "{driftReportTemplatePath}" && test -r "{driftReportTemplatePath}"` fails, HALT (exit code 3, `halt_reason: "template-missing"`) at phase `on-activation:template`, with `"path"` that path: "`drift_report_template_path` names `{driftReportTemplatePath}`, which is not a readable file. Point it at your copy in `{project-root}/_bmad/custom/skf-audit-skill.toml` or `.user.toml`, or, when it is the bundled `assets/drift-report-template.md`, add Skill Forge again with the skills CLI at the installed version (`npx skills@~1.13.1 add "armelhbobdad/bmad-module-skill-forge#v<version>" --skill "*"`, with -g for a global install; a person runs it and reads the security findings before answering, in their own terminal, not one a coding agent opened, where the skills CLI asks nothing, and an agent never runs it with a flag that skips them; `<version>` is the `version` under `[bmod]` in `bmod-skf/bmod.toml` in your skills folder), then ask the bmad skill to run `bmad setup skf` from the project root." Then create the run folder:

   ```bash
   uv run {emitEnvelopeHelper} claim-run --run-root "{project-root}/_bmad-output/.skf-run" --prefix skf-audit-skill- --stamp "{timestamp}"
   ```

   It makes the folder with one `mkdir`, so two audits that start in the same second never share it: when another run already holds `skf-audit-skill-{timestamp}`, it takes the next second's free name. Bind `{timestamp}` ← its `timestamp` and `{run_dir}` ← its `run_dir`, so the drift report and its `.skf-audit/{timestamp}/` folder are this run's alone too. If the command fails, HALT (exit code 4, `halt_reason: "write-failed"`) at phase `on-activation:run-folder`: "Cannot create the run folder `{run_dir}`: {the `message` of its JSON error, else its first stderr line}." With no folder to stage in, a headless HALT of this step passes its payload to the emitter directly, with `"path"` added when the halt names one:

   ```bash
   uv run {emitEnvelopeHelper} emit-halt --workflow skf-audit-skill --target stderr <<'SKF_AS_HALT'
   {"phase": "<the phase>", "reason": "<the halt message>", "halt_reason": "<the halt_reason>"}
   SKF_AS_HALT
   ```

5. Load, read the full file, and then execute `references/init.md` to begin the workflow.
