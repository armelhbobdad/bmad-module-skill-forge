---
nextStepFile: 'fetch-docs.md'
forgeTierConfig: '{sidecar_path}/forge-tier.yaml'
forgeTierRwHelper: '{project-root}/_bmad/skf/scripts/skf-forge-tier-rw.py'
fetchTemporalHelper: '{project-root}/_bmad/skf/scripts/skf-fetch-temporal.py'
qmdPortfolioSimilarityHelper: '{project-root}/_bmad/skf/scripts/skf-qmd-portfolio-similarity.py'
emitEnvelopeHelper: '{project-root}/_bmad/skf/scripts/skf-emit-result-envelope.py'
---

# Step 3b: Fetch Temporal Context

## STEP GOAL:

To fetch temporal context (issues, PRs, changelogs, release notes) from the source repository, keep the fetched files as the skill's temporal feeder, and index them into a QMD collection for Deep tier enrichment. This ensures step 4 has historical data to search when annotating extracted functions with T2 provenance, and that step 5c's doc-rot scan can read the same files.

## Rules

- Deep tier only: Quick, Forge, and Forge+ tiers skip this step entirely and silently
- GitHub repositories only: other source types degrade gracefully
- Do not halt the workflow if fetching or indexing fails
- Do not modify the extraction inventory step 3 wrote: this step only reads its `top_exports`, and writes the temporal feeder folder, the fetch folder that replaces it, and the QMD collection indexed from it

## MANDATORY SEQUENCE

### 1. Check Eligibility

Set `{temporal_feeder}` to null first, so that in a `--batch` run one brief's feeder never carries into the next. Then evaluate the following conditions sequentially. **If ANY condition fails, leave `{temporal_feeder}` null and skip silently to section 5 (auto-proceed) with no output:**

1. **Tier is Deep:** If tier is Quick, Forge, or Forge+, skip silently.
2. **The source is a GitHub repository `gh` can read:** use `{fetchTemporalHelper}` (SKF's `skf-fetch-temporal.py` helper under the module root) and, from `{project-root}`, run:

   ```bash
   uv run {fetchTemporalHelper} repo --source-repo='{source_repo}'
   ```

   Skip silently when the command exits non-zero, when its `skip_reason` is not null, and when the helper is missing. Otherwise bind `{temporal_repo}` ← its `repo`, and when its `via` is `origin`, log: "**Local source with GitHub remote detected:** {temporal_repo}. Fetching temporal context."

Both conditions must pass to proceed to section 2. Then bind `{temporal_feeder}` ← `{forge_data_folder}/{skill-name}/.skf-temporal`: the folder where this step keeps what it fetched (sections 3 and 4). Step 5c's doc-rot scan reads the files in it, and a null `{temporal_feeder}` tells step 5c that no temporal feeder was expected.

### 2. Check Cache (Skip If Fresh)

Use `{forgeTierRwHelper}` (SKF's `skf-forge-tier-rw.py` helper under the module root) and ask the registry whether the `{skill-name}-temporal` collection is fresh, from `{project-root}`:

```bash
uv run {forgeTierRwHelper} read --target "{forgeTierConfig}" --fresh-within-hours 168 --name "{skill-name}-temporal"
```

The helper reads the entry's `created_at` against the clock, and never calls an entry marked `status: "pending"` fresh, so a run indexes it again. 168 hours is a week: temporal context (issues, PRs, changelogs) rarely changes meaningfully on shorter horizons, and a week balances freshness against re-fetch cost and GitHub rate limits. Bind `{temporal_fresh}` ← its `fresh` and `{temporal_age_hours}` ← its `age_hours`: false and null when the command fails or the helper is missing.

- If `{temporal_feeder}` holds no `.md` file, continue to section 3 even when that entry is fresh: a cache hit must leave step 5c files to read, and an earlier SKF release deleted the folder once it was indexed.
- If `{temporal_fresh}` is true: the temporal collection is fresh. Display:

"**Temporal context: cached.** Collection `{skill-name}-temporal` is fresh ({temporal_age_hours} hours old). Skipping re-fetch."

Skip to section 5 (auto-proceed).

- Otherwise: continue to section 3.

### 3. Fetch Temporal Context

Fetch through the helper, from `{project-root}`. `--exports` names the extraction inventory step 3 §5 wrote, `{extraction_inventory}`: the helper reads its `top_exports` for the targeted issue searches, and an empty list (docs-only mode, or a source extraction with no public exports) runs none:

```bash
uv run {fetchTemporalHelper} fetch --repo='{temporal_repo}' --feeder "{temporal_feeder}" --exports "{extraction_inventory}"
```

It fetches into a fresh folder beside `{temporal_feeder}` and replaces the feeder with it only when the fetch returned something (`uv run {fetchTemporalHelper} --help` describes the files it writes and the swap).

Show each of its `warnings`. Then:

- **Exit 0** (`status: "replaced"`): `{temporal_feeder}` now holds this fetch, and `files` lists it. Continue to section 4.
- **Exit 3** (`status: "kept"`: no fetch returned anything): log a warning and skip to section 5. `{temporal_feeder}` stays bound and keeps what the last good fetch left in it: step 5c scans those files, or reports the missing feeder in the evidence report when there are none.
- **Exit 1 or 2:** as for exit 3, with the helper's error (its stderr) in the warning.

### 4. Index Into QMD & Register

**Index `{temporal_feeder}`:**

**Whose collection it is.** QMD's index is shared by every project and every checkout on the machine, and each one names a skill's collections alike, so first check whose folder `{skill-name}-temporal` indexes, from `{project-root}`:

```bash
uv run {qmdPortfolioSimilarityHelper} owner '{skill-name}-temporal' --project-root "{project-root}" --own-folder "{skills_output_folder}" --own-folder "{forge_data_folder}"
```

When it prints `"state": "other"`, the collection indexes a folder in another checkout: one that exists in a git checkout outside this project's folders (`{project-root}`, `{skills_output_folder}` and `{forge_data_folder}`), or one in a git worktree nested in them. Replacing it would point that checkout's collection at this one. Leave it as it is: run nothing else in this section (no `remove`, `add`, embed or registration; `{temporal_feeder}` is kept as below), and go on to section 5. Drop this project's registry entry of that name, so no later step reads the other checkout's files as this skill's, then record the warning, and keep it for the evidence report's Remaining Warnings (step 6 adds it there):

```bash
uv run {forgeTierRwHelper} remove-qmd-collection --target "{forgeTierConfig}" --name '{skill-name}-temporal'
uv run {emitEnvelopeHelper} record --run-dir "{run_dir}" --warning "QMD collection {skill-name}-temporal indexes another checkout's folder, so this run left it as it is and indexed nothing for this skill. qmd collection show {skill-name}-temporal names that folder: remove the collection once that checkout no longer needs it, then re-run Create Skill."
```

Any other answer (`absent`, `ours`, or `unknown`, a non-zero exit, no JSON or no helper path, none of which shows another checkout's folder) indexes the collection as below.

If a `{skill-name}-temporal` collection already exists, remove and recreate for atomic replace. **Wrap the remove + add pair with rollback on `add` failure:** a `remove` that succeeds followed by an `add` that fails must not leave the registry claiming a collection that no longer exists in QMD. The registry changes below go through `{forgeTierRwHelper}` (resolved in section 2), which holds `{sidecar_path}/forge-tier.yaml.lock` for its one read-modify-write, so no step takes a lock of its own:

```bash
qmd collection remove '{skill-name}-temporal'
if ! qmd collection add "{temporal_feeder}" --name '{skill-name}-temporal' --mask "*.md"; then
  # add failed after remove succeeded: the collection is gone from QMD, so its registry entry goes too.
  uv run {forgeTierRwHelper} remove-qmd-collection --target "{forgeTierConfig}" --name '{skill-name}-temporal'
  echo "WARN: qmd add failed after remove; registry entry for {skill-name}-temporal removed to keep forge-tier.yaml consistent with QMD state."
else
  qmd embed --collection '{skill-name}-temporal' > "{run_dir}/qmd-embed-temporal.log"
fi
```

**Rollback rule:** when that `add` fails, the block above has removed the registry entry and embedded nothing: warn in the evidence report and register nothing below; enrichment runs without QMD this run.

**Scope the embed:** always pass `--collection '{skill-name}-temporal'` to `qmd embed`: an unscoped embed re-embeds every collection. If the installed `qmd` CLI does not accept `--collection`, before the block above run `uv run {forgeTierRwHelper} read --target "{forgeTierConfig}" --fresh-within-hours 24 --name "{skill-name}-temporal"`, and when its `fresh` is true skip the embed and log the skip in the evidence report.

**Check that the embed ran.** When the freshness check skipped the embed, bind `{temporal_embed_pending}` ← false and skip this check. Otherwise use `{qmdPortfolioSimilarityHelper}` (SKF's `skf-qmd-portfolio-similarity.py` helper under the module root) and run `uv run {qmdPortfolioSimilarityHelper} verify-collection "{skill-name}-temporal" --embed-log "{run_dir}/qmd-embed-temporal.log"`. It prints `{name, documents, embedded}`: `documents` is the file count QMD lists for the collection (null from a QMD that lists bare names), which `qmd collection add` sets before any vector is built, and `embedded` is false when the embed printed `Another embed process is already running. Skipping.`: another embed held QMD's index, so this one exited 0 and built no vector. Bind `{temporal_embed_pending}`:

- `embedded` true and `documents` above 0 or null: false. Register the collection below with no `status`.
- `embedded` false: true. Record the warning `QMD embed skipped for {skill-name}-temporal: another qmd embed was running, so the collection has no vectors yet. Run qmd embed -c {skill-name}-temporal once it ends`.
- Anything else (`documents` 0, `embedded` null, a non-zero exit, no JSON, or no helper path): true. Record the warning `QMD embed verification failed for {skill-name}-temporal: the collection may not be searchable yet. Run qmd embed -c {skill-name}-temporal`.

Record a warning with `uv run {emitEnvelopeHelper} record --run-dir "{run_dir}" --warning '<the warning>'` and keep it for the evidence report's Remaining Warnings (step 6 adds it there).

**Register the collection** only when `qmd collection add` succeeded, adding `"status": "pending"` to the object when `{temporal_embed_pending}` is true, as Brief Skill marks a brief whose embed check failed. The helper replaces the entry with `name: "{skill-name}-temporal"` or appends it, stamps its `created_at` from the clock, and its lock keeps concurrent batch runs from losing each other's entries:

```bash
uv run {forgeTierRwHelper} register-qmd-collection --target "{forgeTierConfig}" <<'SKF_REGISTRY_ENTRY'
{"name": "{skill-name}-temporal", "type": "temporal", "source_workflow": "create-skill", "skill_name": "{skill-name}"}
SKF_REGISTRY_ENTRY
```

**Keep `{temporal_feeder}`.** It is the source path of the `{skill-name}-temporal` collection and the temporal feeder step 5c's doc-rot scan reads, on this run and on every cache hit until a later fetch replaces it (section 3), so this step never deletes it. Its `.skf-` name, like the fetch folder's, marks it as SKF output to SKF's ownership checks, so it stays with the skill's forge folder: a purge of the whole skill deletes it and a rename moves it.

**Error handling:**

- If QMD indexing fails: log the error, note that temporal enrichment will be unavailable. Do not fail the workflow. The files stay in `{temporal_feeder}` for step 5c.
- If a registry command fails, or `{forgeTierRwHelper}` is missing: log the error, continue. The collection may exist in QMD even if the registry entry failed.

Display brief confirmation:

"**Temporal context indexed.** Collection `{skill-name}-temporal` created ({file_count} files: {list files}). Proceeding to enrichment..."

### 5. Auto-Proceed

No user interaction. After temporal context is fetched and indexed (or skipped for any reason: non-Deep tier, non-GitHub source, cache hit, or any failure), load `{nextStepFile}`, read it fully, then execute it.

