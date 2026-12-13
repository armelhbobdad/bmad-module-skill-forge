---
nextStepFile: 'auto-index.md'
# `{forgeTierRwHelper}`: the forge-tier writer.
# HALT if it is missing. The script owns the canonical forge-tier.yaml
# format and keeps the registries a rewrite must not lose.
forgeTierRwHelper: '{project-root}/_bmad/skf/scripts/skf-forge-tier-rw.py'
# `{seedSidecarHelper}`: the sidecar seeder. HALT if it is missing. It copies
# the defaults Skill Forge ships into a sidecar with no preferences.yaml, and
# adds the sidecar's .gitignore line.
seedSidecarHelper: '{project-root}/_bmad/skf/scripts/skf-seed-sidecar.py'
# `{emitEnvelopeHelper}`: the emitter, for the blocked envelope a halt in
# this step emits under headless or quiet.
emitEnvelopeHelper: '{project-root}/_bmad/skf/scripts/skf-emit-result-envelope.py'
---

# Step 2: Write Configuration

## STEP GOAL:

Write the detected tools, the tier and the ccc index state to `{sidecar_path}/forge-tier.yaml` through `{forgeTierRwHelper}`, which reads them from the run folder and keeps the registries and the SKF exclusion record of an existing file; create `{sidecar_path}/preferences.yaml` through `{seedSidecarHelper}` when it is missing; and make sure `{forge_data_folder}/` exists.

## Rules

- Never inline a YAML template for forge-tier.yaml: the script owns the canonical format
- Never write `{sidecar_path}/preferences.yaml` yourself: `{seedSidecarHelper}` creates it from the defaults Skill Forge ships when it is missing and never edits one that exists, and activation only reads it
- Display messages only when `{quiet_mode}` is false; the one exception is the envelope line a halt displays
- When `{quiet_mode}` is true, write no assistant text at all between tool calls: no status, progress or step-transition notes, however brief
- If `{forgeTierRwHelper}` is missing, halt with phase `step 2:helper-missing`, `path` set to its frontmatter path, and reason `Setup cannot proceed: skf-forge-tier-rw.py was not found. Ask the bmad skill to run bmad setup skf from the project root, then re-run /skf-init-forge.`
- If `{seedSidecarHelper}` is missing, halt with phase `step 2:helper-missing`, `path` set to its frontmatter path, and reason `Setup cannot proceed: skf-seed-sidecar.py was not found. Ask the bmad skill to run bmad setup skf from the project root, then re-run /skf-init-forge.`
- Every halt follows `references/halt-contract.md`: when `{quiet_mode}` is true, run `uv run {emitEnvelopeHelper} emit-blocked --phase '<phase>' --reason '<reason>' --path "<path>"`, which builds the payload itself (no `--path` for a halt without one, `--stderr-from` where the halt names it, and `--customization-resolver-unavailable-from "{run_dir}/resolver.err"` once SKILL.md On Activation item 6 bound `{customization_resolver_unavailable}` to a reason), and display its stdout line verbatim and nothing else (the reason alone if `{emitEnvelopeHelper}` resolves to no path, or the helper exits non-zero or prints no line); otherwise display the reason

## MANDATORY SEQUENCE

### 1. Write forge-tier.yaml

```bash
uv run {forgeTierRwHelper} write-tools \
    --target "{sidecar_path}/forge-tier.yaml" \
    --detect-from "{run_dir}/detect-tools.json" \
    --ccc-from "{run_dir}/ccc-exclusions.json" 2> "{run_dir}/write-tools.err"
```

The script takes the tools and the tier from step 1's `detect-tools.json`, and the index state and the SKF exclusion record from step 1b's `ccc-exclusions.json`.

**If the script exits non-zero**: halt the workflow before chaining to step 3, with phase `step 2:write-tools`, path `{sidecar_path}/forge-tier.yaml` and as the reason the diagnostic in `{run_dir}/write-tools.err`. When `{quiet_mode}` is true, run the emitter, which reads that diagnostic itself, display its stdout line verbatim, and display nothing else: the envelope's `error` carries the path and reason. If the helper exits non-zero or prints no line, display the reason alone. Otherwise read that file and display the failure with its path and, as the reason, the `message` of its JSON error, else its first line.

```bash
uv run {emitEnvelopeHelper} emit-blocked --phase "step 2:write-tools" --path "{sidecar_path}/forge-tier.yaml" \
    --reason "<message>" --stderr-from "{run_dir}/write-tools.err" \
    [--customization-resolver-unavailable-from "{run_dir}/resolver.err"]
```

In each `emit-blocked` call of this step, keep the bracketed `--customization-resolver-unavailable-from` only when On Activation item 6 bound `{customization_resolver_unavailable}` to a reason; otherwise leave it out.

### 2. Seed the Sidecar

```bash
uv run {seedSidecarHelper} --sidecar "{sidecar_path}" --project-root "{project-root}" \
    > "{run_dir}/seed-sidecar.json" 2> "{run_dir}/seed-sidecar.err" && cat "{run_dir}/seed-sidecar.json"
```

The script creates `{sidecar_path}/preferences.yaml` from the defaults Skill Forge ships when the file is missing, and never edits one that exists. When the sidecar is the project's `_bmad/_memory/` folder or lies under it, and no line of the project's `.gitignore` keeps that folder out of git, it adds the line `_bmad/_memory/`. It prints one JSON object: `preferences` is `created` or `kept`, and `gitignore` is `added`, `covered` or `not-applicable`. A second run changes nothing.

Display nothing about it: step 4 reads `{run_dir}/seed-sidecar.json`, so FORGE STATUS lists `preferences.yaml` and the `.gitignore` line under "Files written this run" when this run wrote them, and the envelope's `files_written` names them.

**If the script exits non-zero**: halt as section 1 does, with phase `step 2:seed-sidecar`, path `{sidecar_path}` and as the reason the diagnostic in `{run_dir}/seed-sidecar.err`, which names the file it could not write (an interactive run reads that file); under `{quiet_mode}`:

```bash
uv run {emitEnvelopeHelper} emit-blocked --phase "step 2:seed-sidecar" --path "{sidecar_path}" \
    --reason "<message>" --stderr-from "{run_dir}/seed-sidecar.err" \
    [--customization-resolver-unavailable-from "{run_dir}/resolver.err"]
```

### 3. Ensure the Forge Data Folder

```bash
mkdir -p "{forge_data_folder}" 2> "{run_dir}/forge-data-dir.err"
```

On non-zero exit, halt as section 1 does, with phase `step 2:forge-data-dir`, path `{forge_data_folder}` and the diagnostic in `{run_dir}/forge-data-dir.err` as the reason (an interactive run reads that file); under `{quiet_mode}`:

```bash
uv run {emitEnvelopeHelper} emit-blocked --phase "step 2:forge-data-dir" --path "{forge_data_folder}" \
    --reason "<message>" --stderr-from "{run_dir}/forge-data-dir.err" \
    [--customization-resolver-unavailable-from "{run_dir}/resolver.err"]
```

### 4. Auto-Proceed

Once forge-tier.yaml is written and the sidecar seeded, load `{nextStepFile}`, read it fully, and execute it.
