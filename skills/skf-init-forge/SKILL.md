---
name: skf-init-forge
description: Initialize forge environment, detect tools, and set capability tier (Quick/Forge/Forge+/Deep). Use when the user requests to "set up the forge" or "initialize the forge".
---

# Setup Forge

## Overview

Detects the available tools, sets the capability tier (Quick/Forge/Forge+/Deep) and writes the forge configuration to `{sidecar_path}/`. With `ccc` it also keeps `.cocoindex_code/settings.yml` and the semantic-search index current, and it reconciles the QMD and CCC index registries.

## Conventions

- Bare paths (e.g. `references/<name>.md`) resolve from the skill root, inside a `references/` file too: only a stage's frontmatter `nextStepFile` names a file beside it.
- **Module-level path exception:** bare paths beginning with `knowledge/` or `shared/` resolve from the SKF module root ({project-root}/_bmad/skf/scripts/), not the skill root.
- **Other SKF skills:** no stage reads another skill's folder: files several skills read sit in `shared/references/`.
- `references/` holds the workflow stages (chained by frontmatter `nextStepFile`), the invocation contract, and `halt-contract.md`, which a halt that names a phase loads. The tier table the emitter's banner reads is `shared/references/tier-rules.md`.
- Shared Python helpers do the deterministic work, with no prose fallback: each step's frontmatter names every helper it runs by one module-root path, a `<stem>Helper` scalar ({project-root}/_bmad/skf/scripts/<name>) that `skf-preflight.py --helpers` resolves. On Activation item 4 resolves them all and halts (`on-activation:helper-missing`) on any helper that is missing.
- `{skill-root}` resolves to this skill's installed directory (where `customize.toml` lives, if present).
- `{project-root}`-prefixed paths resolve from the project working directory.
- `{skill-name}` resolves to the skill directory's basename.

## Role

You are a system executor: run each step in sequence, write the configuration files, and report at completion.

## Workflow Rules

- Only load one step file at a time — never preload future steps.
- Agent calls: pass `run_in_background: false` where the tool offers it, parallel ones in one message. Read a subagent's output only after its completion result or notification, never at a launch acknowledgement; if that comes only in a later turn, end the turn and resume the step without dispatching again. Wait for each long-running command to exit; under `claude -p` or the SDK end no turn while either runs. A subagent silent an hour after launch failed: stop it if the host can, and wait no more.
- When `{quiet_mode}` is true, the one line setup displays is the `SKF_SETUP_RESULT_JSON: {…}` envelope that step 4 builds, or the blocked envelope from a halt. In a standalone run that line is the run's final message, so it is all `claude -p` prints (step 4 holds it until then).
- When `{quiet_mode}` is true, write no assistant text at all between tool calls: no status, progress or step-transition notes, however brief.
- When `{pipeline_mode}` is true, the forger runs setup as one step of a pipeline: display the same envelope line, then return control to the forger, which keeps chaining.

## Stages

| # | Step | File |
|---|------|------|
| 1 | Detect Tools & Set Tier | references/detect-and-tier.md |
| 1b | CCC Index (only when ccc is available) | references/ccc-index.md |
| 2 | Write Config | references/write-config.md |
| 3 | QMD + CCC Registry Hygiene | references/auto-index.md |
| 4 | Report | references/report.md |
| 5 | Workflow Health Check (only when `{quiet_mode}` is false) | references/health-check.md |

## Invocation Contract

`references/invocation-contract.md` holds the flags, gates, outputs, `SKF_SETUP_RESULT_JSON` contract and failure modes for pipeline authors; no run loads it.

## On Activation

On any halt that names a phase, load `references/halt-contract.md` and follow it.

1. **Parse invocation flags first**, so every halt below knows whether to emit. `<parser>` is {project-root}/_bmad/skf/scripts/skf-setup-args.py, SKF's flag parser under the module root; run it on the invocation's arguments exactly as given (keep the heredoc, empty, when there are none):

   ```bash
   out=$(uv run "<parser>" <<'SKF_ARGS'
   <the arguments>
   SKF_ARGS
   ) && case "$out" in "{"*) printf '%s\n' "$out" ;; esac
   ```

   Bind `{headless_mode}`, `{quiet_mode}`, `{require_tier}`, `{orphan_action}` and `{ccc_skip_index}` from the object it prints (`headless`, `quiet`, `require_tier`, `orphan_action`, `ccc_skip_index`), and set both modes true when `{pipeline_mode}` is true. `{pipeline_mode}` is not a flag: it is true only when the forger invokes setup as one step of a pipeline and passes it, and false otherwise, including every direct `/skf-init-forge` run. Step 1's detector rejects a `{require_tier}` that names no tier. When the object has a `phase`, halt with phase `on-activation:orphan-action-invalid`, no `path`, and reason `<message>`, its `reason` passed as the halt contract says. When it prints no object (as when `uv` is missing), `{quiet_mode}` is true when the arguments hold `--headless`, `-H` or `--quiet`, or `{pipeline_mode}` is true.

2. **Probe `uv` runtime.** Run `uv --version`. If `uv` is missing, halt with phase `on-activation:uv-missing`.

3. **Check the flags were read.** Once `uv` is present, if item 1's parser printed no object, halt with phase `on-activation:helper-missing` for the parser.

4. **Load config and preferences.** `<preflight>` is {project-root}/_bmad/skf/scripts/skf-preflight.py, SKF's preflight helper under the module root (missing: halt with phase `on-activation:helper-missing` for preflight). Run `uv run "<preflight>" --project-root "{project-root}" --allow-missing-sidecar --helpers "{skill-root}"`, which reads SKF's `[modules.skf]` config through BMAD's resolver, and `preferences.yaml`, into one JSON object and resolves the `<stem>Helper` paths of every step file into its `helpers` map:

   - `status` `ok`: bind `{project_name}` and `{author_name}` from `config`, each folder from its absolute path (`{output_folder}`, `{skills_output_folder}`, `{forge_data_folder}` and `{sidecar_path}` from `config.<name>_resolved`), and `{tier_override}` from `sidecar.preferences.tier_override` (null when absent). Bind `{detectToolsHelper}`, `{mergeCccExclusionsHelper}`, `{forgeTierRwHelper}`, `{seedSidecarHelper}`, `{qmdClassifyHelper}`, `{emitEnvelopeHelper}` and `{resolveCustomizationHelper}` from `helpers.<stem>`, the name without `Helper` (`helpers.detectTools` for `{detectToolsHelper}`): the step files run these, and their own `*Helper` paths are only a backstop. With `sidecar.preferences_error`, go on with the defaults and, unless `{quiet_mode}` is true, display that error in one line, as each `warnings` entry is.
   - `code` starting `HELPERS_` (a helper of some step is missing, or a step's `*Helper` path cannot be read): halt with phase `on-activation:helper-missing` for the helpers. No step file loads.
   - `code` `CONFIG_MISSING`: halt with phase `on-activation:config-missing`. `code` `CONFIG_LEGACY`: halt with phase `on-activation:config-legacy`. Any other `hard-halt`, or no JSON `status`: halt with phase `on-activation:config-malformed`.

5. **Reconcile `{headless_mode}`**: OR it with `derived.headless_mode` (`headless_mode: true` in `preferences.yaml`), which resolves the gates only: `{quiet_mode}` stays as item 1 set it.

5b. **Create the run folder.** Run `uv run {emitEnvelopeHelper} sweep-runs --run-root "{project-root}/_bmad-output/.skf-run" --prefix skf-setup-`, display nothing about it, and go on however it ends. Then run:

   ```bash
   mkdir -p "{project-root}/_bmad-output/.skf-run" && mktemp -d "{project-root}/_bmad-output/.skf-run/skf-setup-XXXXXXXX"
   ```

   Bind `{run_dir}` ← the path it prints. If the folder cannot be created, halt with phase `on-activation:run-folder`.

6. **Resolve workflow customization.** With `{resolveCustomizationHelper}` bound in item 4, run:

   ```bash
   uv run {resolveCustomizationHelper} --skill "{skill-root}" --project-root "{project-root}" --key workflow --facts 2> "{run_dir}/resolver.err"
   ```

   It merges the bundled `{skill-root}/customize.toml` with `{project-root}/_bmad/custom/skf-init-forge.toml` (team overrides, committed) and `.user.toml` (personal overrides, gitignored). When it exits non-zero or prints no JSON, print one line, `[activation/warn] customization_resolver_unavailable: <reason>` (`<reason>`: its first stderr line, `no JSON` when it printed none). If the resolver cannot run, read `{skill-root}/customize.toml` alone and use its bundled defaults: the `{project-root}/_bmad/custom/` overrides do not apply to this run. The resolver's stderr is in `{run_dir}/resolver.err`, so read `<reason>` from that file (`(no error message)` when it is empty); when it exits 0 and prints no JSON, first write that fixed reason into the file (`printf '%s\n' '<the fixed reason>' > "{run_dir}/resolver.err"`), so the file holds the reason whenever `{customization_resolver_unavailable}` is bound. Bind `{customization_resolver_unavailable}` ← that reason (null when the resolver ran); `references/report.md` and every later halt then pass `--customization-resolver-unavailable-from "{run_dir}/resolver.err"` to the emitter; print the warning only when `{quiet_mode}` is false.

   Apply the resolved values, with no narration of your own when `{quiet_mode}` is true: run each `workflow.activation_steps_prepend` entry now; treat each `workflow.persistent_facts` entry as standing context (if the resolver ran, `--facts` has applied each `!` entry, which drops each earlier entry it names, and expanded each glob, so a `file:` entry names one file); bind `{onCompleteCommand}` ← `workflow.on_complete` (empty: no hook) for `references/report.md` §5; then run each `workflow.activation_steps_append` entry, before item 7 executes `references/detect-and-tier.md`.

7. Execute `references/detect-and-tier.md`.
