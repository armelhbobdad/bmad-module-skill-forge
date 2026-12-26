---
forgeTierFile: '{sidecar_path}/forge-tier.yaml'
forgeTierRwHelper: '{project-root}/_bmad/skf/scripts/skf-forge-tier-rw.py'
qmdPortfolioSimilarityHelper: '{project-root}/_bmad/skf/scripts/skf-qmd-portfolio-similarity.py'
---

# QMD Collection Registration (Deep Tier)

Loaded by step 5 §3b and, for an `[auto]` brief, step-auto-validate.md §3, only when forge tier is Deep AND QMD is available, before the run builds its result envelope. Skipped silently otherwise.

Index the skill brief into a QMD collection so portfolio-level searches can find existing briefs and avoid duplicate skill creation across large monorepos.

## Collection Creation

Create a QMD collection targeting only the brief file, then embed that collection alone (`-c`: a bare `qmd embed` embeds every collection on the machine), saving what the embed prints in the run folder for the check below:

```bash
qmd collection add "{forge_data_folder}/{skill-name}" --name '{skill-name}-brief' --mask "skill-brief.yaml"
qmd embed -c '{skill-name}-brief' > "{run_dir}/qmd-embed.log"
```

If the collection already exists (re-briefing): remove and recreate for atomic replace:

```bash
qmd collection remove '{skill-name}-brief'
qmd collection add "{forge_data_folder}/{skill-name}" --name '{skill-name}-brief' --mask "skill-brief.yaml"
qmd embed -c '{skill-name}-brief' > "{run_dir}/qmd-embed.log"
```

## Embed Verification

After `qmd embed` completes, check that the collection holds the brief and that its embed ran: use `{qmdPortfolioSimilarityHelper}` (SKF's `skf-qmd-portfolio-similarity.py` helper under the module root) and run

```bash
uv run {qmdPortfolioSimilarityHelper} verify-collection "{skill-name}-brief" --embed-log "{run_dir}/qmd-embed.log"
```

It prints `{name, documents, embedded}`: `documents` is the number of files QMD lists for the collection (0 when it is not listed, null when QMD gives no count), which `qmd collection add` sets before any vector is built, and `embedded` is false when the embed printed `Another embed process is already running. Skipping.`: another embed held QMD's index, so this one exited 0 without building the brief's vectors. `embedded` is true only when the log holds a line qmd ends a finished embed on, and null when it holds neither, as when the embed stopped on an error, which qmd prints on stderr, outside the log.

- `documents` above 0 and `embedded` true: proceed to registry update with no `status` field
- `embedded` false: log the warning `QMD embed skipped for {skill-name}-brief: another qmd embed was running, so the brief has no vectors yet. Run qmd embed -c {skill-name}-brief once it ends`, record it with `uv run {emitEnvelopeHelper} record --run-dir "{run_dir}" --warning "QMD embed skipped for {skill-name}-brief: another qmd embed was running, so the brief has no vectors yet. Run qmd embed -c {skill-name}-brief once it ends"`, then proceed to registry update but include `status: "pending"` in the entry
- `documents` 0 or null, `embedded` null, a non-zero exit, no JSON, or no helper path: log the warning `QMD embed verification failed for {skill-name}-brief: collection may not be searchable yet`, record it with `uv run {emitEnvelopeHelper} record --run-dir "{run_dir}" --warning "QMD embed verification failed for {skill-name}-brief: collection may not be searchable yet"`, then proceed to registry update but include `status: "pending"` in the entry

## Registry Update (Delegated to Script)

`{forgeTierRwHelper}` is SKF's `skf-forge-tier-rw.py` helper under the module root (if it is missing, see Error Handling). Stage the entry in the run folder through a quoted heredoc, then run the `register-qmd-collection` subcommand on the file. Add `"status": "pending"` to the object only when embed verification failed:

```bash
cat > "{run_dir}/qmd-entry.json" <<'SKF_JSON'
{"name": "{skill-name}-brief", "type": "brief", "source_workflow": "brief-skill", "skill_name": "{skill-name}", "created_at": "{current ISO date}"}
SKF_JSON
uv run {forgeTierRwHelper} register-qmd-collection --target "{forgeTierFile}" < "{run_dir}/qmd-entry.json"
```

The script upserts the entry by `name`.

## Error Handling

- If `qmd embed` or `qmd collection add` fails: log the error, write `QMD collection not created: <the first line of its stderr>` to `{run_dir}/warning.txt` with a file write, never `echo`, and run `uv run {emitEnvelopeHelper} record --run-dir "{run_dir}" --warning "$(cat "{run_dir}/warning.txt")"`. The brief is already written, so go on.
- If the `register-qmd-collection` script call fails: log the error JSON, write `QMD registry not updated: <its message>` to `{run_dir}/warning.txt` with a file write, never `echo`, run `uv run {emitEnvelopeHelper} record --run-dir "{run_dir}" --warning "$(cat "{run_dir}/warning.txt")"`, and continue. The brief is the user-visible artifact; the registry entry is a portfolio-search optimisation.
- If `{forgeTierRwHelper}` is missing: the brief is already written, so do not HALT. Skip the Registry Update and record the warning: `uv run {emitEnvelopeHelper} record --run-dir "{run_dir}" --warning "QMD registry not updated: skf-forge-tier-rw.py not found"`.
