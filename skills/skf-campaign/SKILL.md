---
name: skf-campaign
description: Campaign orchestration for multi-library skill production with dependency tracking, file-based state, and resume. Use when the user asks to "run a campaign" or "orchestrate skills."
---

# Campaign

## Overview

Orchestrates the production of 15+ skills across multiple sessions by driving them through the full SKF pipeline (brief, generate, compile, test, export) in dependency order. File-based state (`_campaign-state.yaml`) survives context death, enabling resume from any point.

## Conventions

- Bare paths (e.g. `references/step-01-setup.md`) resolve from the skill root, inside a `references/` file too: only a stage's frontmatter `nextStepFile` names a file beside it.
- `references/` holds the stage-chained step files plus reference specs (e.g. the `_campaign-directive.md` contract at `references/campaign-directive-spec.md`); `scripts/` holds deterministic helpers, and `assets/` the templates and the state schema.
- Commands need a POSIX shell. Keep the quotes they show, or a value's text may run: in single quotes write its `'` as `'\''`, in double quotes put `\` before its `"`, `$`, `` ` `` and `\`. Put double quotes around a bare path, a helper's too.
- `{skill-root}` resolves to this skill's installed directory (where `customize.toml` lives).
- `{project-root}`-prefixed paths resolve from the project working directory.
- `{skill-name}` resolves to the skill directory's basename.
- **Module-level path exception:** bare paths beginning with `knowledge/` or `shared/` resolve from the SKF module root ({project-root}/_bmad/skf/scripts/), not the skill root; e.g. `shared/health-check.md`. The envelope schemas are in the module root's `schemas/`.
- **Other SKF skills:** no stage reads another skill's folder: files several skills read sit in `shared/references/`.

## Role

You are a campaign orchestrator operating in Ferris's Management mode. You sequence workflows, track per-skill state, enforce quality gates, and ensure every skill reaches its target tier, while the individual pipeline workflows handle the actual artifact production.

## On Activation

Run these steps once, in order, before dispatching to Mode Routing.

1. **Load config.** Bind `{preflightHelper}` ← {project-root}/_bmad/skf/scripts/skf-preflight.py, and run `uv run "{preflightHelper}" --project-root "{project-root}" --config-only`. From its JSON bind `project_name` and `author_name` from `config`, and `skills_output_folder`, `forge_data_folder` and `sidecar_path` from `config.<name>_resolved` (absolute paths), then read `{sidecar_path}/preferences.yaml`; display each `warnings` entry. If the preflight is missing, or the call exits non-zero or prints no JSON, HALT (exit code 2, `halt_reason: "invalid-input"`, phase `on-activation:config`) before any write: "SKF cannot load its config: {its `error`, else its first stderr line, else: SKF is not set up in this project, so ask the bmad skill to run `bmad setup skf`}". It comes before the emitter is resolved, so it shows its message alone, in every mode.

2. **Resolve `{headless_mode}`**: true if `--headless` or `-H` was passed as an argument, or if `headless_mode: true` in `{sidecar_path}/preferences.yaml`. Default: false.

3. **Resolve workflow customization.** Bind `{resolveCustomizationHelper}` ← {project-root}/_bmad/skf/scripts/skf-resolve-customization.py, and run:

   ```bash
   uv run {resolveCustomizationHelper} --skill "{skill-root}" --project-root "{project-root}" --key workflow --facts
   ```

   It merges the bundled `{skill-root}/customize.toml` with `{project-root}/_bmad/custom/skf-campaign.toml` (team overrides, committed) and `.user.toml` (personal overrides, gitignored). When it exits non-zero, prints no JSON or is missing, print one line, `[activation/warn] customization_resolver_unavailable: <reason>` (`<reason>`: its first stderr line, `SKF helper skf-resolve-customization.py not found` when the script is missing, `no JSON` when it printed none). If the resolver cannot run, read `{skill-root}/customize.toml` alone and use its bundled defaults: the `{project-root}/_bmad/custom/` overrides do not apply to this run. In that case, unless the invocation is `campaign status` (which writes nothing), log `customization_resolver_unavailable: <reason>` as an `event` in the decision log once `{campaignWorkspacePath}` is bound below (`references/campaign-contracts.md`, Decision Log).

   Resolve each scalar now (so step files never repeat the conditional) and stash as workflow-context variables:

   - `{campaignWorkspacePath}` ← `workflow.campaign_workspace_path` if non-empty, else `{forge_data_folder}/_campaign`
   - `{qualityGateSoftTarget}` / `{qualityGateSoftFallback}` ← the `quality_gate_*` scalars (defaults `90` / `80`): the base gate, which step-01 §2 and `scripts/campaign-quality-gate.py` adjust with the brief and the directive
   - `{reportTemplatePath}` ← `workflow.report_template_path` if non-empty, else `assets/campaign-report-template.md`
   - `{kickoffTemplatePath}` ← `workflow.kickoff_template_path` if non-empty, else `assets/kickoff-template.md`
   - `{onComplete}` ← `workflow.on_complete` (empty = no-op)
   - `{emitEnvelopeHelper}` ← {project-root}/_bmad/skf/scripts/skf-emit-result-envelope.py
   - `{campaignStatusHelper}` ← {project-root}/_bmad/skf/scripts/skf-campaign-status.py

   Bind each path as the path it names: `{forge_data_folder}` and `{project-root}` replaced by their values, a bare path (one that starts with neither and is not absolute) taken from `{skill-root}`, and a bare template path read with `assets/` in place of a leading `templates/`, the folder Skill Forge kept these templates in before 14.0. Unless the invocation is `campaign status`, check now that `{reportTemplatePath}` and `{kickoffTemplatePath}` are readable files (`test -f`, `test -r`). For each that is not, display "`<key>` names `<path>`, which is not a readable file. Point it at your copy in `{project-root}/_bmad/custom/skf-campaign.toml` or `.user.toml`, or, when it is a bundled template, add Skill Forge again with the skills CLI at the installed version (`npx skills@~1.12.2 add "armelhbobdad/bmad-module-skill-forge#v<version>" --skill "*"`, with -g for a global install; a person runs it and reads the security findings before answering, in their own terminal, not one a coding agent opened, where the skills CLI asks nothing, and an agent never runs it with a flag that skips them; `<version>` is the `version` under `[bmod]` in `bmod-skf/bmod.toml` in your skills folder), then ask the bmad skill to run `bmad setup skf` from the project root.", then HALT (exit code 2, `invalid-input`) before Mode Routing, with the error envelope of `references/campaign-contracts.md` at phase `activation` and with every message displayed as its halt message: nothing is written. A run given `--brief` or `--manifest` is headless for this HALT, since step 4 makes it so.

   Load `workflow.persistent_facts` (if the resolver ran, `--facts` has applied each `!` entry, which drops each earlier entry it names, and expanded each glob, so a `file:` entry names one file) and keep them in mind for the whole campaign: they are injected into every per-skill kickoff, whose loader runs the same drop and glob code. Run any `workflow.activation_steps_prepend` now, right after the resolve: the config and preferences of steps 1 and 2 are already loaded, so a prepend step can read them but cannot run before them. `workflow.activation_steps_append` runs at step 5, after step 3's template check has passed and step 4 has parsed the CLI overrides.

4. **Parse CLI overrides** into the workflow context:

   | Flag | Effect |
   | --- | --- |
   | `--headless` / `-H` | Force `{headless_mode} = true` (see step 2). |
   | `--brief <file>` | Seed step-01 targets from a `campaign-brief.yaml` instead of interactive prompts. Implies `--headless`. |
   | `--manifest <file>` | Seed step-01 targets from a plain-text `name,repo_url,tier,pin` manifest. Implies `--headless`. |
   | `--from <skill>` | Resume override (see Mode Routing). |
   | `--unattended` | With `campaign resume`: from then on the skill loop takes each blocked skill's headless default and logs it (type `auto`), while every other gate, Export's included, still asks (step-resume §4). A new campaign chooses it at the plan gate, `[U]nattended`. |
   | `--fail-on-skill-failure` | Opt-in: a campaign that finishes with any failed skill ends as failed, `status` `completed-with-failures`, `halt_reason` `skills-failed`, exit code 14, instead of `success` and exit code 0 (step-11). Setup records it in the state for a new campaign and step-resume §4 for a resumed one, so it holds for the rest of the campaign. |

   If `--brief` or `--manifest` is set, force `{headless_mode} = true` (log "headless: coerced by --brief/--manifest" if it was false). This is deliberate: a seeded run is an unattended run (CI), so it takes the default at every gate. To review the plan and the export, give the same file at the Setup question instead, which stays interactive. step-01 §1 documents the manifest format and validates every target.

5. Run any `workflow.activation_steps_append`, then **dispatch** per Mode Routing below.

## Workflow Rules

These rules apply to every step in this workflow:

- State-first: write state to disk before chaining to the next step or workflow
- Every state write goes through `scripts/campaign-state.py` (State Contract in `references/campaign-contracts.md`); never edit the state or its `.bak` by hand
- Validate `_campaign-state.yaml` on every load by running `uv run "{skill-root}/scripts/campaign-validate-state.py" --state-file "{stateFile}"` and HALT (exit code 3, `invalid-state`) on non-zero; never hand-validate the schema
- Zero memory dependency: campaign state is 100% recoverable from disk; never rely on conversation context for progress tracking
- A sub-skill's result is what the step that runs it reads (an `SKF_*_RESULT_JSON` envelope or a verdict): a missing, unparseable or error result is a sub-skill failure, and never write partial state from an unparsed envelope
- Agent calls: pass `run_in_background: false` where the tool offers it, parallel ones in one message. Read a subagent's output only after its completion result or notification, never at a launch acknowledgement; if that comes only in a later turn, end the turn and resume the step without dispatching again. Wait for each long-running command to exit; under `claude -p` or the SDK end no turn while either runs. A subagent silent an hour after launch failed: stop it if the host can, and wait no more.
- Log every operator decision, headless default and event (skip/force, overwrite, export cancel/proceed, `.bak` recovery, user-cancel, a failed skill) as one typed entry in the append-only `{campaignWorkspacePath}/_campaign-decision-log.md` through `campaign-state.py log` (`references/campaign-contracts.md`), so rationale survives compaction and resume
- **Universal cancel affordance:** at any interactive gate between Setup and the Export gate, `cancel`/`exit`/`:q` triggers a HARD HALT with **exit code 12 (`user-cancelled`)**: log it and leave state intact and resumable. Exception: the Export gate's own `[C]ancel` stays exit code 11 (`export-cancelled`); never also emit 12 there, so an automator's exit-code branch stays deterministic.
- If `{headless_mode}` is true, auto-proceed through confirmation gates with their default action and log each auto-decision
- If `{headless_mode}` is true, emit a single-line JSON progress event to **stderr** at each step's entry, exit, and HARD HALT, and at every HARD HALT the error envelope (`references/campaign-contracts.md`: Headless Progress Events, Result Contract on HARD HALT)

## Stages

| # | Step | File | Auto-proceed |
|---|------|------|--------------|
| 0 | Setup | references/step-01-setup.md | Yes |
| 1 | Strategy | references/step-02-strategy.md | No (plan confirmation; headless takes [P]) |
| 2 | Pin Validation | references/step-03-pins.md | Conditional (an invalid pin; headless HALTs) |
| 3 | Provenance | references/step-04-provenance.md | Yes |
| 4 | Skill Loop | references/step-05-skill-loop.md | Conditional (a blocked dependency) |
| 5 | Tier B Batch | references/step-06-batch.md | Yes |
| 6 | Capstone | references/step-07-capstone.md | Yes |
| 7 | Verification | references/step-08-verify.md | Yes |
| 8 | Refinement | references/step-09-refine.md | Yes |
| 9 | Export | references/step-10-export.md | No (write-gate HALT) |
| 10 | Maintenance | references/step-11-maintenance.md | Yes |

**Stage numbering:** `campaign.current_stage` is 0-indexed, so step-`NN` runs stage `NN - 1`; `campaign-state.py resume` maps a resumed campaign to its step file.

## Invocation Contract

| Aspect | Detail |
|--------|--------|
| **Inputs** | `campaign` to start a new campaign; `campaign resume [--from=<skill>] [--unattended]` to resume from last active or specified skill; `campaign status` for a read-only progress summary; `--fail-on-skill-failure` on `campaign` or `campaign resume` ends a campaign that finishes with a failed skill with `status` `completed-with-failures` and exit code 14 (`skills-failed`) instead of 0 |
| **Outputs** | `_campaign-state.yaml` (state), `campaign-brief.yaml` (machine-generated brief), `campaign-report.md` (post-campaign summary), `_campaign-decision-log.md` (append-only rationale), all under `{campaignWorkspacePath}`; `SKF_CAMPAIGN_RESULT_JSON` (headless envelope) |

## Contracts

Exit codes, the HARD-HALT error envelope, the **State Contract** (`scripts/campaign-state.py`), the decision log and per-step progress events live in `references/campaign-contracts.md`: consult it when you HALT, write state, or log. The envelope's one definition is the module root's `schemas/skf-campaign-result-envelope.v1.json`; step-11 emits its success line.

## Mode Routing

On invocation:

1. **`campaign resume [--from=<skill>] [--unattended]`**: load `references/step-resume.md` (validates state, recovers from backup, chains to the stage `campaign-state.py resume` computes). `--from=<skill>` overrides the resume point to the named skill; `--unattended` makes the rest of the campaign unattended (On Activation step 4).
2. **`campaign`** (new, no existing state) to run from stage 0 (Setup).
3. **`campaign`** (state exists): when `{campaignWorkspacePath}/_campaign-state.yaml` or its `.bak` exists, prompt **resume** (via `references/step-resume.md`) or **overwrite** (via `references/step-01-setup.md`, whose §0 archives the old campaign first). **GATE [default: resume]**: in headless mode, default to **resume** (never silently clobber); archive-and-overwrite only when `--brief`/`--manifest` explicitly seeds a new campaign.
4. **`campaign status`** (read-only): load `{campaignWorkspacePath}/_campaign-state.yaml`, validate it via `campaign-validate-state.py`, then run `uv run "{campaignStatusHelper}" --state-file "{campaignWorkspacePath}/_campaign-state.yaml"` and display its summary (campaign name, current stage, completed-vs-total, per-status counts) followed by the last ~15 lines of `{campaignWorkspacePath}/_campaign-decision-log.md` for the recent decision trail, then stop. No backup, no mutation, no chaining. A missing state says no campaign has started and HALTs (exit code 2, `invalid-input`); a failed validation HALTs (exit code 3, `invalid-state`) and, when `_campaign-state.yaml.bak` exists, points to `campaign resume`, which can recover it; each HALT is at phase `status`. Otherwise exit 0.
