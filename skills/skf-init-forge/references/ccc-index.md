---
nextStepFile: 'write-config.md'
# `{mergeCccExclusionsHelper}`: merges the SKF ccc exclusion patterns.
# HALT if it is missing.
mergeCccExclusionsHelper: '{project-root}/_bmad/skf/scripts/skf-merge-ccc-exclusions.py'
# `{emitEnvelopeHelper}`: the emitter, for the blocked envelope a halt in
# this step emits under headless or quiet.
emitEnvelopeHelper: '{project-root}/_bmad/skf/scripts/skf-emit-result-envelope.py'
---

# Step 1b: CCC Index

## STEP GOAL:

When ccc is available, run `{mergeCccExclusionsHelper}` once (an interactive run calls it again to build a first index after showing its size): it prepares `.cocoindex_code/settings.yml` (running `ccc init` when needed), keeps its SKF exclusion patterns current, builds or refreshes the project index when it needs it, and writes its result to `{run_dir}/ccc-exclusions.json`, where step 2 and step 4 read it.

## Rules

- The script owns `ccc init`, every `settings.yml` edit, the index decision, `ccc index` and `ccc status`: run none of them yourself, and bind nothing from its output (steps 2 and 4 read the result file; section 3 reads only `index_held`, `index_estimate` and `index_estimate_partial`, to ask before a first index)
- Do not fail the workflow if settings preparation or ccc indexing fails: the result file records the failure, and the report shows it
- Display messages only when `{quiet_mode}` is false; the one exception is the envelope line a halt displays
- When `{quiet_mode}` is true, write no assistant text at all between tool calls: no status, progress or step-transition notes, however brief
- If `{mergeCccExclusionsHelper}` is missing when section 2 runs (an install fault, not a settings failure), halt with phase `step 1b:helper-missing`, `path` set to its frontmatter path, and reason `Setup cannot proceed: skf-merge-ccc-exclusions.py was not found. Ask the bmad skill to run bmad setup skf from the project root, then re-run /skf-init-forge.`
- Every halt follows `references/halt-contract.md`: when `{quiet_mode}` is true, run `uv run {emitEnvelopeHelper} emit-blocked --phase '<phase>' --reason '<reason>' --path "<path>"`, which builds the payload itself (no `--path` for a halt without one, `--stderr-from` where the halt names it, and `--customization-resolver-unavailable-from "{run_dir}/resolver.err"` once SKILL.md On Activation item 6 bound `{customization_resolver_unavailable}` to a reason), and display its stdout line verbatim and nothing else (the reason alone if `{emitEnvelopeHelper}` resolves to no path, or the helper exits non-zero or prints no line); otherwise display the reason

## MANDATORY SEQUENCE

### 1. Check Eligibility

If `{ccc}` (from step 1) is false, go to section 4 with no output. Otherwise continue to section 2, at any tier and with or without `--ccc-skip-index`: at Forge+ or Deep tier the skip lane still prepares settings.yml, running `ccc init` when it is missing, which creates `.cocoindex_code/`. Only the index build is skipped: a ccc plugin or hook in the user's agent that runs `ccc index` whenever that folder exists can still build it, and the script's `ccc_project_initialized` warning says so. At Quick or Forge it runs no `ccc init` (section 2).

### 2. Prepare the Settings and the Index

Unless `{quiet_mode}` is true or `{calculated_tier}` is Quick or Forge (where the script builds no index), display: "**Preparing the ccc settings, then the semantic index if it needs building: a first index can take several minutes on large codebases (1000+ files).**" Add "**Run `ccc status` in another terminal to monitor progress.**" only when the call below goes without `--hold-first-index`: `ccc status` itself starts an index build, so a run that holds a first index shows that line in section 3, once the user chose to build it.

Pass `{calculated_tier}` (from step 1) as `--tier`, as step 1 bound it: at Quick or Forge, which use no ccc index, the script runs no `ccc init` and builds no index, whatever the other flags say, and only keeps the SKF exclusions of an existing settings.yml current.

Pass `{ccc_index_fresh}` (from step 1) and `{ccc_skip_index}` as `true` or `false`, and add `--defer-index` only when `{require_tier_satisfied}` (from step 1) is `false`: a run that ends `tier_failure` then builds no index that is due, while a fresh index record still carries forward. Add `--hold-first-index` only when `{headless_mode}` and `{quiet_mode}` are both `false`: a first index then waits for section 3, which shows its size before anything is embedded. Run the call in the foreground with the shell's longest timeout (in an interactive run, an index that can outlast that timeout may run in the background instead, the step waiting for it to exit before it goes on; a headless run keeps it in the foreground); a call the shell stops at that timeout goes on as the paragraph after the command says:

```bash
uv run {mergeCccExclusionsHelper} \
    --project-root "{project-root}" \
    --from-config \
    --prior-state-from "{sidecar_path}/forge-tier.yaml" \
    --index-fresh "{ccc_index_fresh}" \
    --skip-index "{ccc_skip_index}" \
    --tier "{calculated_tier}" \
    [--defer-index] \
    [--hold-first-index] \
    --build-index \
    --result-to "{run_dir}/ccc-exclusions.json"
```

Go on to section 3 however the call ends: a non-zero exit, or a call the shell stopped, is no workflow error either (steps 2 and 4 report it as a failed index).

### 3. Ask Before a First Index

When the call printed a JSON object whose `index_held` is `true` (only a run with `{quiet_mode}` false holds one), no ccc index existed and none was built yet: go on below. Otherwise go to section 4 with no output. `<size>` is `about <n>`, or `at least <n>` when `index_estimate_partial` is `true`, where `<n>` is its `index_estimate`. Display "First index: <size> files." When `<size>` is `about <n>` under 1000 files, run the build call below without asking.

**GATE [default: B]**: at 1000 files or more, and at any `at least <n>`, a count cut short, so the size is unknown. A headless or quiet run never reaches it, so there is no decision to record: section 2 passes `--hold-first-index` only when `{headless_mode}` and `{quiet_mode}` are both `false`, and without it the index is built there, as **[B]** builds it. Display:

"**ccc's first index of this project would embed <size> files.** ccc sends the chunks of each one to the embedder its global_settings.yml names, and a first index this size can take a long time.

**[B]uild** it now (default)
**[S]kip** it for now: setup finishes without it, and the next `/skf-init-forge` run asks again, but the first ccc search, from any SKF workflow or your own `ccc` use, builds it without asking, and so can a ccc plugin or hook in your agent that runs `ccc index`
**[X]** Stop setup here, to add folders to `exclude_patterns` in `.cocoindex_code/settings.yml` first, though a ccc plugin or hook in your agent that runs `ccc index` can build it before you do"

Wait for the user's choice.

- **[B]**, or `about <n>` under 1000 files: `{quiet_mode}` is false here, so display "**Building ccc's first index of <size> files. Run `ccc status` in another terminal to monitor progress.**", then run this call in the foreground with the shell's longest timeout (in an interactive run, an index that can outlast that timeout may run in the background instead, the step waiting for it to exit before it goes on; a headless run keeps it in the foreground), and go to section 4 however it ends, as section 2 does. It builds the held index and writes the result back to `{run_dir}/ccc-exclusions.json`:

  ```bash
  uv run {mergeCccExclusionsHelper} \
      --project-root "{project-root}" \
      --build-from "{run_dir}/ccc-exclusions.json"
  ```

- **[S]**: go to section 4. The result file already holds the index as skipped, and FORGE STATUS reports it as skipped at the user's choice.
- **[X]**: halt with phase `step 1b:first-index-stopped`, no `path`, and reason `Setup stopped before ccc's first index of <size> files, as you chose. Add the folders to leave out to exclude_patterns in .cocoindex_code/settings.yml, then run /skf-init-forge again.`

### 4. Auto-Proceed

Load `{nextStepFile}`, read it fully, and execute it.
