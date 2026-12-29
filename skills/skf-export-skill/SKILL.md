---
name: skf-export-skill
description: Exports an SKF skill, validating its package, writing its context snippet and updating the managed section in CLAUDE.md, AGENTS.md or .cursorrules. Use when the user requests to "export a skill" or "package a skill."
---

# Export Skill

## Overview

The sole publishing gate: create-skill and update-skill produce drafts, and only export checks a skill against the agentskills.io export gate, writes its context snippet and managed sections, and records it in `.export-manifest.json`.

## Conventions

- Bare paths (e.g. `references/<name>.md`) resolve from the skill root, inside a `references/` file too: only a stage's frontmatter `nextStepFile` names a file beside it.
- **Module-level path exception:** bare paths beginning with `knowledge/` or `shared/` resolve from the SKF module root ({project-root}/_bmad/skf/scripts/), not the skill root.
- **Other SKF skills:** no stage reads another skill's folder: files several skills read sit in `shared/references/`.
- `references/` holds the workflow stages, chained by frontmatter `nextStepFile`; the files a stage loads when it needs them (`load-skill.md` loads `preflight-snippet-root-probe.md`, `update-context.md` loads `orphan-context-detection.md` and `orphan-row-detection.md`); `manifest-rebuild.md`, the v2 manifest shape `update-context.md` §9b names, which no step loads; and the headless contract (`invocation-contract.md`, `result-envelope.md`). `assets/` holds the snippet and managed-section templates.
- `{skill-root}` resolves to this skill's installed directory (where `customize.toml` lives, if present).
- `{project-root}`-prefixed paths resolve from the project working directory.
- `{skill-name}` resolves to the skill directory's basename.
- **Cross-skill data coupling:** export-skill, drop-skill and rename-skill write the managed section only through the module root's `skf-rebuild-managed-sections.py`, in the format `shared/references/managed-section-format.md` documents, and change `.export-manifest.json` only through the module root's `skf-manifest-ops.py` (v2 schema in `references/manifest-rebuild.md`). A change to either contract changes all three skills.
- Commands need a POSIX shell. Keep the quotes they show, or a value's text may run: in single quotes write its `'` as `'\''`, in double quotes put `\` before its `"`, `$`, `` ` `` and `\`. Put double quotes around a bare path, a helper's too.

## Role

You are Ferris in Delivery mode, a packaging specialist: you check a developer's completed skill against the ecosystem rules and inject it into the context files it targets.

## Workflow Rules

- Only load one step file at a time; never preload future steps
- Agent calls: pass `run_in_background: false` where the tool offers it, parallel ones in one message. Read a subagent's output only after its completion result or notification, never at a launch acknowledgement; if that comes only in a later turn, end the turn and resume the step without dispatching again. Wait for each long-running command to exit; under `claude -p` or the SDK end no turn while either runs. A subagent silent an hour after launch failed: stop it if the host can, and wait no more.
- At any interactive prompt, the inputs `cancel`, `exit`, `[X]`, `q`, or `:q` exit cleanly with exit code 6 (`halt_reason: "user-cancelled"`)
- If `{headless_mode}` is true, auto-proceed through confirmation gates with their default action and record each auto-decision in the run sink (`references/result-envelope.md`)
- Every HALT names its exit code, `halt_reason` and phase; in headless mode it first emits its envelope as `references/result-envelope.md` states
- **Run log:** in a headless run, record each warning a step displays, under the code the step names: write `<code>: <skill>: <detail>` to `{run_dir}/warning.txt` with a file write, then run `uv run {emitEnvelopeHelper} record --run-dir "{run_dir}" --warning "$(cat "{run_dir}/warning.txt")"` (`references/result-envelope.md`, Run Folder). A failed `record` never stops the run.
- **Snippet timing:** step 2 only stages each `context-snippet.md` outside the project; step 3 §9c copies it into the skill package after its [C] gate, as step 3's last write. A cancel, a dry run or a halt before §9c leaves every snippet, and a carried gotchas line's one `[CARRIED]` cycle, as it was.

## Stages

| # | Step | File | Auto-proceed |
|---|------|------|--------------|
| 1 | Load Skill | references/load-skill.md | No (confirm) |
| 2 | Generate Snippet | references/generate-snippet.md | Yes |
| 3 | Update Context | references/update-context.md | No (confirm) |
| 4 | Token Report | references/token-report.md | Yes |
| 5 | Summary | references/summary.md | Yes |
| 6 | Workflow Health Check | references/health-check.md | Yes |

## Invocation Contract

Headless callers: `references/invocation-contract.md` holds the inputs, flags, gates, outputs and exit codes, and `references/result-envelope.md` the `SKF_EXPORT_RESULT_JSON` envelope and the run folder.

## On Activation

1. **Load config.** Bind `{preflightHelper}` ← {project-root}/_bmad/skf/scripts/skf-preflight.py, and run `uv run "{preflightHelper}" --project-root "{project-root}" --config-only`. From its JSON bind `project_name`, `author_name`, `ides` (a list, empty when unset) and `snippet_skill_root_override` (empty when unset: the `root:` prefix of every snippet and managed-section row in place of the IDE skill folder, such as skills/ in an authoring repo; step 1's snippet-root option (d) sets it for one run) from `config`, and `output_folder`, `skills_output_folder`, `forge_data_folder` and `sidecar_path` from `config.<name>_resolved` (absolute paths); display each `warnings` entry. If the preflight is missing, or the call exits non-zero or prints no JSON, HALT (exit code 2, `halt_reason: "input-missing"`, phase `on-activation:config`) before any write: "SKF cannot load its config: {its `error`, else its first stderr line, else: SKF is not set up in this project, so ask the bmad skill to run `bmad setup skf`}". It comes before the emitter is resolved, so it shows its message alone, in every mode.

2. **Resolve `{headless_mode}`**: true if `--headless` or `-H` was passed as an argument, or if `headless_mode: true` in `{sidecar_path}/preferences.yaml`. Default: false. From the same file, bind `{passive_context}` ← its `passive_context`, true when the file or the key is absent. A false value means this run writes no snippet and no managed-section row.

3. **Resolve workflow customization.** Bind `{resolveCustomizationHelper}` ← {project-root}/_bmad/skf/scripts/skf-resolve-customization.py, and run:

   ```bash
   uv run {resolveCustomizationHelper} --skill "{skill-root}" --project-root "{project-root}" --key workflow --facts
   ```

   It merges the bundled `{skill-root}/customize.toml` with `{project-root}/_bmad/custom/skf-export-skill.toml` (team overrides, committed) and `.user.toml` (personal overrides, gitignored). When it exits non-zero, prints no JSON or is missing, print one line, `[activation/warn] customization_resolver_unavailable: <reason>` (`<reason>`: its first stderr line, `SKF helper skf-resolve-customization.py not found` when the script is missing, `no JSON` when it printed none). If the resolver cannot run, read `{skill-root}/customize.toml` alone and use its bundled defaults: the `{project-root}/_bmad/custom/` overrides do not apply to this run. Keep the reason as `{customization_resolver_unavailable}` (unset when the resolver ran): a headless run records it once step 4 creates its run folder, and an interactive run only prints it.

   Bind each scalar to its bundled default when the merged value is empty or absent:

   - `{snippetFormatPath}` ← `workflow.snippet_format_path`, else `assets/snippet-format.md`
   - `{onCompleteCommand}` ← `workflow.on_complete` with `{project-root}` replaced by the project root, else empty (step 5 then runs no hook)

   Then apply the array surfaces: execute each entry in `workflow.activation_steps_prepend` in order now; treat every entry in `workflow.persistent_facts` as standing context for the whole run (the bundled default loads every `project-context.md` under `{project-root}`, except in a folder its comment in `customize.toml` lists, such as `node_modules`, another git repository or `{project-root}/_bmad-output/.skf-run/`; if the resolver ran, `--facts` has applied each `!` entry, which drops each earlier entry it names, and expanded each glob, so a `file:` entry names one file).

4. **Resolve the helpers and create the run folder.** Resolve each helper to its path under the module root, all in parallel:

   - `{emitEnvelopeHelper}` ← {project-root}/_bmad/skf/scripts/skf-emit-result-envelope.py.
   - `{manifestOpsHelper}` ← {project-root}/_bmad/skf/scripts/skf-manifest-ops.py (steps 1 and 3).
   - `{skillInventoryHelper}` ← {project-root}/_bmad/skf/scripts/skf-skill-inventory.py (step 1).
   - `{rebuildManagedSectionsHelper}` ← {project-root}/_bmad/skf/scripts/skf-rebuild-managed-sections.py (steps 1, 2 and 3).
   - `{validateOutputHelper}` ← {project-root}/_bmad/skf/scripts/skf-validate-output.py (steps 1 and 2).
   - `{countTokensHelper}` ← {project-root}/_bmad/skf/scripts/skf-count-tokens.py (steps 2 and 4).

   No step has a fallback for these, so check them all here, before any prompt or write. If one is missing, HALT (exit code 4, `halt_reason: "context-rebuild-failed"`) at phase `on-activation §4`: "`{the missing helper's file name}` is missing. Nothing was changed. Ask the bmad skill to run `bmad setup skf` from the project root."

   Bind `{securityScanHelper}` ← {project-root}/_bmad/skf/scripts/skf-security-scan.py too (step 3 §9d), but do not check it here: §9d's re-scan is advice, and when the helper is missing it records the scan as skipped and the export goes on.

   When `{headless_mode}` is true, create the run folder (`references/result-envelope.md`, Run Folder).

5. **Pre-flight write check.** Verify `{skills_output_folder}` is writable before the user confirms a batch. Without `--dry-run`, probe it with a write:

   ```bash
   mkdir -p "{skills_output_folder}" && \
     printf 'probe' > "{skills_output_folder}/.skf-write-probe" && \
     rm "{skills_output_folder}/.skf-write-probe"
   ```

   With `--dry-run`, check without writing: `test -w "{skills_output_folder}"` when the folder exists; when it does not, skip the check, since step 1 then finds no skill to export.

   On any non-zero exit: HALT (exit code 4, `halt_reason: "write-failed"`) at phase `on-activation §5`.

6. Execute each entry in `workflow.activation_steps_append` in order, then load, read the full file, and execute `references/load-skill.md` to begin the workflow.
