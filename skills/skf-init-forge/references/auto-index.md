---
nextStepFile: 'report.md'
# `{qmdClassifyHelper}` and `{forgeTierRwHelper}`: the QMD collection
# classifier and the forge-tier writer. HALT if one a section actually
# invokes is missing.
qmdClassifyHelper: '{project-root}/_bmad/skf/scripts/skf-qmd-classify-collections.py'
forgeTierRwHelper: '{project-root}/_bmad/skf/scripts/skf-forge-tier-rw.py'
# `{emitEnvelopeHelper}`: the emitter, for the blocked envelope a halt in
# this step emits under headless or quiet.
emitEnvelopeHelper: '{project-root}/_bmad/skf/scripts/skf-emit-result-envelope.py'
---

# Step 3: QMD + CCC Registry Hygiene

## STEP GOAL:

Reconcile the `qmd_collections` registry with the live QMD collections, and prune `ccc_index_registry` entries whose source paths no longer exist. Classification, removal and every registry edit go through `{qmdClassifyHelper}` and `{forgeTierRwHelper}`, which stage their results in the run folder for step 4; this step runs them and makes the orphan-removal decision.

## Rules

- Never reimplement the forge-namespace suffix filter, the path check, the file-count check, the folder check or the pending-mark check in prose: the classifier owns them
- Run `qmd collection remove`, through the classifier's `remove-orphans`, only on the interactive **[R]** or an explicit `--orphan-action=remove`: that flag is the consent, and the emitter records the decision from the flags step 4 passes, so the envelope's `warnings` name each collection the removal deleted
- Display messages only when `{quiet_mode}` is false; the one exception is the envelope line a halt displays
- When `{quiet_mode}` is true, write no assistant text at all between tool calls: no status, progress or step-transition notes, however brief
- If a section needs a helper that is missing, halt (an install fault, not a hygiene error) with phase `step 3:helper-missing`, `path` set to its frontmatter path, and reason `Setup cannot proceed: <script file name> was not found. Ask the bmad skill to run bmad setup skf from the project root, then re-run /skf-init-forge.`
- Every halt follows `references/halt-contract.md`: when `{quiet_mode}` is true, run `uv run {emitEnvelopeHelper} emit-blocked --phase '<phase>' --reason '<reason>' --path "<path>"`, which builds the payload itself (no `--path` for a halt without one, `--stderr-from` where the halt names it, and `--customization-resolver-unavailable-from "{run_dir}/resolver.err"` once SKILL.md On Activation item 6 bound `{customization_resolver_unavailable}` to a reason), and display its stdout line verbatim and nothing else (the reason alone if `{emitEnvelopeHelper}` resolves to no path, or the helper exits non-zero or prints no line); otherwise display the reason
- Do not fail the workflow if hygiene encounters errors; a missing helper is not a hygiene error

## MANDATORY SEQUENCE

### 1. Check Tier

When `{require_tier_satisfied}` (from step 1) is `false`, go to section 5 with no output: a run that ends `tier_failure` runs no hygiene, so it removes no collection and prunes no registry entry, and step 4 reports none. Otherwise the QMD sections (2 and 3) run only when `{calculated_tier}` is Deep, and section 4 runs when `{calculated_tier}` is Deep or `{ccc}` is true. Go to section 2 at Deep tier, else to section 4 when `{ccc}` is true, else to section 5 with no output.

### 2. Classify Live QMD Collections vs Registry

The classifier runs `qmd embed -c <name>` for each collection Brief Skill or Create Skill marked `status: "pending"` that QMD lists files for, which loads the embedding model: up to 5 minutes for each one, and it stops re-embedding after 8 minutes in all. So before the call, unless `{quiet_mode}` is true, when the `qmd_collections` entries of `{sidecar_path}/forge-tier.yaml` include any whose `status` is `"pending"`, display `"Checking the QMD collections Brief Skill or Create Skill left pending: {names}. Setup runs qmd embed -c <name> for each one QMD lists files for, up to 5 minutes each and 8 minutes in all."`, with `{names}` their names joined by `, `. Run the call in the foreground with the shell's longest timeout: those 8 minutes fit inside it.

```bash
uv run {qmdClassifyHelper} classify \
    --registry-from-yaml "{sidecar_path}/forge-tier.yaml" \
    --project-root "{project-root}" \
    > "{run_dir}/qmd-classify.json" && cat "{run_dir}/qmd-classify.json"
```

**If the script exits non-zero** (qmd is not running), go to section 4: step 4 reports QMD hygiene as skipped.

Otherwise bind `{orphaned_collections}` ← `orphaned` and `{orphan_paths}` ← `orphaned_paths`. Its `empty` list names the registered collections QMD lists with no indexed files, and the classifier reads each one's folder (`empty_paths`, `empty_folder_missing` and `empty_outside_project`). Step 4's report names each one's cause and how to clear it: `qmd collection remove` alone for a folder that is gone, re-indexing or removal for a folder still there, and no advice for a folder in another project or checkout (QMD's index is shared by every project on the machine). This step removes none of them and offers no removal. Its `pending` list names the registered collections Brief Skill or Create Skill marked `status: "pending"` that are still unconfirmed: QMD lists them with no file count or a count of 0, or the `qmd embed -c <name>` the classifier runs for one QMD lists files for skipped, failed or did not finish (a file count shows the files, not the vectors). Step 4's report names each one with how to re-embed it, and a marked one with no indexed files only as empty. Its `pending_cleared` list names the marked collections QMD lists files for whose embed finished, whose marks section 4 removes. Bind neither: section 4's helper reads `pending_cleared` from the file, and step 4's emitter reads `pending`. Its `pending_unembedded` list names the pending ones the 8 minutes ran out before: when it is not empty and `{quiet_mode}` is false, display `"Setup's 8 minutes for re-embedding ran out: {names} stay pending with no embed this run. Run qmd embed -c <name> for each one, or run setup again."`, with `{names}` its names joined by `, `.

### 3. Handle Orphaned Collections

**If `{orphaned_collections}` is empty:** go to section 4.

**Non-interactive resolution.** Resolve the gate without prompting in the first case that applies:

- `{orphan_action}` is non-null (activation lets through only `keep` or `remove`) → act on that value, with `source: "orphan-action-flag"`
- `{headless_mode}` or `{quiet_mode}` is true → the default **Keep**, with `source: "headless-default"` when `{headless_mode}` is true and `source: "quiet-default"` otherwise (a `--quiet` run)

Record nothing yourself: step 4 passes the flags that decided it, and the emitter records the decision with its `source` (`orphan-action-flag`, `headless-default` or `quiet-default`), the count and, after a removal, the collections removed and not removed, so the envelope's `warnings` audit a decision nobody confirmed. On keep, unless `{quiet_mode}` is true, display `"Auto-decision (<cause>): kept {count} orphaned forge collection(s)"`, where `<cause>` is `--orphan-action=keep` for the flag and `headless_mode: true` for the default, and `{count}` is the number of names in `{orphaned_collections}`, then go to section 4. On remove, run the removal below, still with no prompt.

**GATE [default: K]**: reached only when none of the cases above applies, so `{orphan_action}` is null and `{headless_mode}` and `{quiet_mode}` are false. Display to the user:

"**QMD Hygiene: Found {count} orphaned collection(s) in this project that its forge registry does not list:**

{each name in `{orphaned_collections}`, with its path from `{orphan_paths}`}

QMD indexes them from folders inside this project, but no skill workflow recorded them: a run may have stopped before it registered one, or one was added by hand.

**[R]emove** orphaned collections: clean up QMD
**[K]eep** orphaned collections: leave them as-is (default)"

On the user's **[K]**, go to section 4.

**On remove** (the user's **[R]**, or the non-interactive remove):

```bash
uv run {qmdClassifyHelper} remove-orphans \
    --classification-from "{run_dir}/qmd-classify.json" \
    --project-root "{project-root}" \
    > "{run_dir}/qmd-remove.json" && cat "{run_dir}/qmd-remove.json"
```

It reads each orphan's path again just before removing it, removes only a collection that still lies inside this project and in no git worktree nested in it, and lists the names under `removed` and `failed` (each failure's reason under `errors`). After a non-interactive remove, unless `{quiet_mode}` is true, display `"Auto-decision (--orphan-action=remove): removed {removed, comma-separated}"`, followed by `"; could not remove: {failed, comma-separated}"` when `failed` is non-empty.

### 4. Stale Registry Cleanup

Pass `--prune-missing-ccc-paths` when `{ccc}` is true, and leave it out otherwise:

```bash
uv run {forgeTierRwHelper} clean-stale \
    --target "{sidecar_path}/forge-tier.yaml" \
    --qmd-live-from "{run_dir}/qmd-classify.json" \
    --clear-pending-from "{run_dir}/qmd-classify.json" \
    [--prune-missing-ccc-paths] \
    > "{run_dir}/clean-stale.json" && cat "{run_dir}/clean-stale.json"
```

The script removes the `qmd_collections` entries no live collection matches, reading the live names from section 2's output, then drops `status: "pending"` from each kept entry that output lists under `pending_cleared`, keeping its other fields; with no such output (below Deep tier, or a classifier that failed) it leaves `qmd_collections` alone.

**If the script exits non-zero:** the registry stays as it was. Unless `{quiet_mode}` is true, display one line: "Registry cleanup skipped: {message}.", where `{message}` is the `message` of the stderr JSON `{"status":"error","message":...}`. Then continue to section 5: hygiene errors never fail the workflow.

**Otherwise**, when `qmd_removed` is non-empty and `{quiet_mode}` is false, display: "**Cleaned {n} stale QMD registry entry/entries** (collection no longer exists in QMD).", where `{n}` is the number of names in `qmd_removed`.

Removed ccc registry paths are not displayed here: the step 4 report's CCC Registry line counts them, and the envelope's `warnings` lists each one.

Cleared pending marks (`qmd_pending_cleared`) are not displayed here either: the step 4 report's QMD Registry block names them.

### 5. Auto-Proceed

Load `{nextStepFile}`, read it fully, and execute it.
