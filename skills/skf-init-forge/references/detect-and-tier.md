---
nextStepFile: 'ccc-index.md'
# `{detectToolsHelper}`: detects the tools and sets the tier.
# HALT if it is missing.
detectToolsHelper: '{project-root}/_bmad/skf/scripts/skf-detect-tools.py'
# `{emitEnvelopeHelper}`: the emitter, for the blocked envelope a halt in
# this step emits under headless or quiet.
emitEnvelopeHelper: '{project-root}/_bmad/skf/scripts/skf-emit-result-envelope.py'
---

# Step 1: Detect Tools and Determine Tier

## STEP GOAL:

Through `{detectToolsHelper}`, verify the four forge tools (ast-grep, gh, qmd, ccc), each at its minimum version, compare them with the previous run's configuration, and calculate the capability tier. Then, on an interactive run, tell the user what setup is about to write before step 1b or step 2 writes anything.

## Rules

- Focus only on tool detection and tier calculation: write nothing but the detector's output and stderr, in the run folder On Activation made (step 2 writes the configuration)
- Never reimplement tool probes or the tier rules in prose: the script is authoritative
- Display messages only when `{quiet_mode}` is false; the one exception is the envelope line a halt displays
- When `{quiet_mode}` is true, write no assistant text at all between tool calls: no status, progress or step-transition notes, however brief
- If `{detectToolsHelper}` is missing, halt with phase `step 1:helper-missing`, `path` set to its frontmatter path, and reason `Setup cannot proceed: skf-detect-tools.py was not found. Ask the bmad skill to run bmad setup skf from the project root, then re-run /skf-init-forge.`
- Every halt follows `references/halt-contract.md`: when `{quiet_mode}` is true, run `uv run {emitEnvelopeHelper} emit-blocked --phase '<phase>' --reason '<reason>' --path "<path>"`, which builds the payload itself (no `--path` for a halt without one, `--stderr-from` where the halt names it, and `--customization-resolver-unavailable-from "{run_dir}/resolver.err"` once SKILL.md On Activation item 6 bound `{customization_resolver_unavailable}` to a reason), and display its stdout line verbatim and nothing else (the reason alone if `{emitEnvelopeHelper}` resolves to no path, or the helper exits non-zero or prints no line); otherwise display the reason

## MANDATORY SEQUENCE

### 1. Run Detection Helper

Run the detector into `{run_dir}`, the run folder SKILL.md On Activation item 5b made:

```bash
uv run {detectToolsHelper} --project-root "{project-root}" \
    --prior-state-from "{sidecar_path}/forge-tier.yaml" \
    [--tier-override="{tier_override}"] [--require-tier="{require_tier}"] \
    > "{run_dir}/detect-tools.json" 2> "{run_dir}/detect-tools.err" && cat "{run_dir}/detect-tools.json"
```

Pass `--tier-override` only when `{tier_override}` (bound at activation from `preferences.yaml`) is non-null, and `--require-tier` only when `{require_tier}` is non-null, with the value exactly as activation bound it, even when it names no tier: the script rejects such a value, and the halt below then names the valid tiers.

Output is one JSON document on stdout; `DETECT_OUTPUT_SCHEMA` in the helper's docstring documents it.

**If the script exits non-zero or prints no JSON:** halt before section 2 with phase `step 1:detect-tools`, `path` `{project-root}`, and reason `Setup cannot proceed: tool detection failed: <message>`, where `<message>` is the diagnostic in `{run_dir}/detect-tools.err`: an interactive run reads that file and shows the `message` of its JSON error, else its first line. Under `{quiet_mode}` the blocked envelope is the only line displayed, and the emitter reads `<message>` from that file:

```bash
uv run {emitEnvelopeHelper} emit-blocked --phase "step 1:detect-tools" --path "{project-root}" \
    --reason "Setup cannot proceed: tool detection failed: <message>" --stderr-from "{run_dir}/detect-tools.err" \
    [--customization-resolver-unavailable-from "{run_dir}/resolver.err"]
```

In each `emit-blocked` call of this step, keep the bracketed `--customization-resolver-unavailable-from` only when On Activation item 6 bound `{customization_resolver_unavailable}` to a reason; otherwise leave it out.

### 2. Parse Output and Set Context Flags

Steps 2 and 4 read the staged `detect-tools.json` themselves. Bind only what the next steps branch on (field paths are relative to the script's top-level object):

- `{ccc}` ← `tools.ccc.available`
- `{calculated_tier}` ← `tier.calculated`, the tier downstream steps act on
- `{require_tier_satisfied}` ← `require_tier.satisfied` (`true | false | null`; null when `--require-tier` was not set) and `{require_tier_failure_missing_tools}` ← `require_tier.missing_tools` (a list)
- `{previous_tier}` ← `prior.previous_tier` and `{previous_detection_date}` ← `prior.previous_detection_date` (both null on a first run)
- `{ccc_index_fresh}` ← `prior.ccc_index_fresh` (boolean; step 1b forwards it as `--index-fresh`)

A tier tool below its minimum version binds `false` here, like a missing one: it counts toward no tier, and step 4 names it with its upgrade from the staged output.

### 3. Show the First-Run Preamble or the Re-run Notice (skip when `{quiet_mode}` is true)

Now that section 2 has bound `{previous_tier}` and `{previous_detection_date}`, and before step 1b or step 2 writes anything, display one of these:

**First-run preamble:** when `{previous_tier}` is null:

"**About to set up the forge.** Setup has probed the available tools (ast-grep, gh, qmd and ccc, plus git and uv), read-only, and keeps their result in the scratch folder `{run_dir}` until it finishes. It goes on now to:

- Write `{sidecar_path}/forge-tier.yaml` (capability tier + tool state)
- Create `{forge_data_folder}/` if missing
- When ccc is available: at Forge+ or Deep tier, prepare `{project-root}/.cocoindex_code/settings.yml` (run `ccc init` if it is missing, which in a git checkout also adds `/.cocoindex_code/` to `.gitignore`; merge the SKF exclusion patterns and remove ones a previous folder config left behind), then create or refresh the project ccc index, which a run with `--ccc-skip-index` skips; at Quick or Forge tier, which use no ccc index, run no `ccc init` and build no index, and only keep the SKF exclusions of an existing settings.yml current
- At Deep tier: check this project's QMD collections against its registry, and run `qmd embed -c <name>` for each one Brief Skill or Create Skill left pending that QMD lists files for (loading the embedding model: up to 5 minutes each, 8 minutes in all)

**About the ccc index:** at Forge+ or Deep tier (Quick and Forge build none), ccc builds it with the embedding provider its own `global_settings.yml` names, which may be a remote API that receives the project's files SKF does not exclude, and a first index of a large project can take many minutes. To set up at those tiers without building it, run it with `--ccc-skip-index`, though `ccc init` still creates `.cocoindex_code/`, which a ccc plugin or hook in your agent that runs `ccc index` whenever that folder exists takes as the go-ahead to build it; to leave folders out of the first index, run it with `--ccc-skip-index`, which reports the size of a first index of 1000 files or more, add them to `exclude_patterns` in `.cocoindex_code/settings.yml`, then run it again.

**About tiers:** SKF picks one of four tiers (Quick / Forge / Forge+ / Deep) based on which tools are installed, each at its minimum version or newer. **All four are fully usable**: higher tiers add power, they don't fix gaps. If you're new and only have a base Python install, Quick tier is the right starting point and the report at the end will show you exactly which tools to install or upgrade if you want to climb later."

**Re-run notice:** when `{previous_tier}` is non-null:

"**Forge already set up here:** {previous_tier} tier, detected {previous_detection_date}. The tools were just re-probed, and setup now refreshes this project's config."

When `{ccc}` is true, `{calculated_tier}` is Forge+ or Deep and `{require_tier_satisfied}` is not `false`, follow it with the one sentence below that fits this run. A run without ccc, or at Quick or Forge tier, builds no ccc index, so it gets none, and the closing sentence for a missed `--require-tier` speaks for the index:

- `{ccc_skip_index}` is true: "With `--ccc-skip-index`, setup keeps SKF's exclusions in the ccc settings current and leaves the ccc index as it is."
- `{ccc_skip_index}` is false and `{ccc_index_fresh}` is true: "The ccc index is current, so setup keeps it and rebuilds it only if this run changes SKF's exclusions in the ccc settings."
- `{ccc_skip_index}` is false and `{ccc_index_fresh}` is false: "The ccc index is not current, so setup also builds or refreshes it. Next time, to refresh only the tier without paying the ccc re-index cost, run it with `--ccc-skip-index`."

When `{require_tier_satisfied}` is `false`, end the one you display with: "`--require-tier {require_tier}` is not met: this run writes the detected tier but builds no ccc index and runs no registry hygiene."

When `{calculated_tier}` is Deep and `{require_tier_satisfied}` is not `false`, close the notice with: "At Deep tier, setup also runs `qmd embed -c <name>` for each QMD collection Brief Skill or Create Skill left pending that QMD lists files for, which loads the embedding model: up to 5 minutes each, 8 minutes in all."

### 4. Auto-Proceed

Load `{nextStepFile}`, read it fully, and execute it.
