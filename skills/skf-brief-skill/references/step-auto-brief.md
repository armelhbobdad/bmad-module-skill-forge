---
nextStepFile: 'step-auto-validate.md'
validateBriefSchemaHelper: '{project-root}/_bmad/skf/scripts/skf-validate-brief-schema.py'
writeSkillBriefHelper: '{project-root}/_bmad/skf/scripts/skf-write-skill-brief.py'
mergeDocUrlsHelper: '{project-root}/_bmad/skf/scripts/skf-merge-doc-urls.py'
detectDocsHelper: '{project-root}/_bmad/skf/scripts/skf-detect-docs.py'
sourceTreeHelper: '{project-root}/_bmad/skf/scripts/skf-source-tree.py'
---

# Step 1a: Auto-Brief Generation

## Goal

To enrich an upstream skill brief (produced by AN auto-scope) with documentation URLs discovered via `skf-detect-docs.py`, validate the enriched brief, and write it through the canonical writer. Envelope emission is deferred to step-auto-validate.md, which checks the written brief and summarizes it first. This step replaces the interactive gather-intent → analyze-target → scope-definition → confirm-brief → write-brief chain when `[auto]` mode is active.

## Rules

- Auto-proceed step: no user interaction required
- This step is conditional: only loaded when `[auto]` flag is present in the pipeline context
- Must produce the same output artifact as the interactive chain: a validated `skill-brief.yaml`
- Doc detection is best-effort: failures do not halt the pipeline
- Keep AN's scope fields as they are: AN derived them from the analysis this route skips.
- Let the scripts render the YAML and the envelope: one written by hand drifts from the schema.

## Sequence

### 1. Load Upstream Brief

Read the upstream brief path from `{brief_path}` (passed by the forger from AN's `SKF_ANALYZE_RESULT_JSON` `brief_paths[]`).

**IF `{brief_path}` is not set or the file does not exist:** emit the halt envelope first, `uv run {emitEnvelopeHelper} emit-halt --workflow skf-brief-skill --run-dir "{run_dir}" --target stderr --halt-reason input-missing`, then HARD HALT (exit code 2): "**Auto-brief requires an upstream brief: `brief_path` is missing or the file does not exist at `{brief_path}`.**"

`{validateBriefSchemaHelper}` is SKF's `skf-validate-brief-schema.py` helper under the module root. HALT if it is missing.

Validate the upstream brief against the schema:

```bash
uv run {validateBriefSchemaHelper} "{brief_path}" > "{run_dir}/upstream-validation.json"
```

The script writes JSON `{valid, errors[], warnings[], halt_reason, brief}` to `{run_dir}/upstream-validation.json`.

- **`valid: false`**: the upstream brief is malformed. Emit the halt envelope first, `uv run {emitEnvelopeHelper} emit-halt --workflow skf-brief-skill --run-dir "{run_dir}" --target stderr --halt-reason input-invalid`, then HARD HALT (exit code 2): "**Upstream brief at `{brief_path}` is invalid: {first error message}.**"
- **`valid: true`**: proceed with the parsed `brief` payload. Log any non-empty `warnings[]` and record them all with `uv run {emitEnvelopeHelper} record --run-dir "{run_dir}" --warnings-file "{run_dir}/upstream-validation.json"`.

On `valid: true` the skill name is resolved: rewrite the halt state with the brief's, so a later halt names the skill:

```bash
cat > "{run_dir}/halt-state.json" <<'SKF_JSON'
{"interactive": false, "mode": "auto", "skill_name": "<brief.name>"}
SKF_JSON
```

Nothing the upstream brief carries is rebuilt or dropped: §4's writer starts from the upstream brief file itself. Only a leading `v` of its `version` and `target_version` goes (a tag pin's: `v2.0.3` is written `2.0.3`, since the version folders hold the release), with a warning in the writer's result. That covers the top-level fields (`name`, `version`, `source_type`, `source_repo`, `language`, `description`, `forge_tier`, `created`, `created_by`, `source_authority`, `doc_urls`, `target_version`, `target_ref`, `source_ref`, `scripts_intent`, `assets_intent`) and all scope fields: `scope.type`, `scope.include`, `scope.exclude`, `scope.notes`, `scope.rationale`, `scope.amendments`, `scope.tier_a_include`, `scope.registry_path`, `scope.ui_variants`, `scope.demo_patterns`. The sections below read `skill_name` ← `brief.name` (bind `{skill-name}` to it too), `source_repo` ← `brief.source_repo`, `target_ref` ← `brief.target_ref`, `scope_type` ← `brief.scope.type` and `source_type` ← `brief.source_type`.

**Docs-only check:** If `source_type` is `docs-only` in the parsed brief, skip §2 (Run Doc Detection) and §3 (Enrich Brief with Detected Docs): the doc URL is already in the brief's `doc_urls`. Log: "Docs-only brief: skipping repo-based doc detection. Doc URLs provided by upstream." Proceed directly to §4 (Write Enriched Brief). All brief fields (`source_type`, `source_authority`, `doc_urls`, `scope_type`) must pass through unmodified.

**Local-source check:** If `source_repo` is not a GitHub repository URL of the form skf-detect-docs.py reads (`https://github.com/<owner>/<repo>`, `http://` or a `www.` host too, optionally ending in `.git` or `/`), such as the local project path Analyze Source sets or a URL on another host, skip §2 and §3: the detector reads only GitHub repositories, and fails on any other source. Log: "Local or non-GitHub source: skipping repo-based doc detection." Proceed directly to §4 (Write Enriched Brief), which leaves `--doc-urls-file` out.

### 2. Run Doc Detection

`{detectDocsHelper}` is SKF's `skf-detect-docs.py` helper under the module root. HALT if it is missing.

Invoke doc detection to discover documentation URLs for the source repo, keeping its JSON in the run folder:

```bash
uv run {detectDocsHelper} --brief "{brief_path}" [--at-target-ref] > "{run_dir}/detected.json"
```

Pass `--at-target-ref` when the brief holds a `target_ref` and the run's `tier`, which preflight.md bound with any `tier_override` applied, as Create Skill does, is not `Quick`: the helper then reads the README and the `docs/` folder at the version Create Skill reads, not at the default branch. Leave it out otherwise: at Quick tier Create Skill reads the default branch.

**Handle exit codes:**

- **Exit 0 (found docs):** Proceed to §3, which reads `{run_dir}/detected.json`.
- **Exit 1 (none found):** Log: "No external documentation found; brief generated from source analysis only." Proceed to §4 with no doc enrichment.
- **Exit 2 (error):** Log the warning "Doc detection failed: proceeding without doc enrichment." and record it: `uv run {emitEnvelopeHelper} record --run-dir "{run_dir}" --warning "Doc detection failed: proceeding without doc enrichment."`. Go on to §4 without doc enrichment: it is best-effort.
- **A `REF_FALLBACK` line on stderr** (with exit 0 or 1): GitHub could not resolve `{target_ref}`, so the helper read the README and `docs/` on the default branch. Keep the entries, and record it: `uv run {emitEnvelopeHelper} record --run-dir "{run_dir}" --warning "Doc detection read the README and docs/ on the default branch: GitHub could not resolve the target_ref of the brief."`.

### 3. Enrich Brief with Detected Docs

**Merge via the canonical helper.** `{mergeDocUrlsHelper}` is SKF's `skf-merge-doc-urls.py` helper under the module root; HALT if it is missing. It maps each detected entry to the brief's `{url, label, source}`, reads the upstream brief's `doc_urls` itself and merges the two, so no entry is typed here:

```bash
uv run {mergeDocUrlsHelper} --scope-type='{scope_type}' --detected-file "{run_dir}/detected.json" --existing-brief "{brief_path}" > "{run_dir}/doc-urls-merged.json"
```

§4 hands the writer that file: its `doc_urls` are the merged list, every upstream entry kept with its `source`. On a non-zero exit, record the warning with `uv run {emitEnvelopeHelper} record --run-dir "{run_dir}" --warning "Doc merge failed: proceeding without doc enrichment."` and proceed to §4 with no doc enrichment.

**Log suppressed entries.** When its `suppressed` is non-empty, log one line per entry, `"info: suppressed {url} ({reason})"`, so the operator sees each entry the merge dropped and why (never drop silently).

### 4. Write Enriched Brief

`{writeSkillBriefHelper}` is SKF's `skf-write-skill-brief.py` helper under the module root. HALT if it is missing.

The writer takes the login out of the brief's `source_repo`, and an older brief is the one place that holds it. So first let Skill Forge's own clone of the repository on this machine keep it, for Create Skill, with `{sourceTreeHelper}` (SKF's `skf-source-tree.py` helper under the module root; skip this when it is missing). Then bind `{tree_timeout}` to `540` when your shell tool takes a 10-minute timeout, else `100`. Give the command the longest shell timeout. It reads nothing when the address holds no login. Show the user each entry of `warnings`, and go on whatever it prints:

```bash
uv run {sourceTreeHelper} resolve --brief "{brief_path}" --keep-login --timeout "{tree_timeout}" > "{run_dir}/clean-address.json"; cat "{run_dir}/clean-address.json"
uv run {emitEnvelopeHelper} record --run-dir "{run_dir}" --warnings-file "{run_dir}/clean-address.json"
```

Write the enriched brief through the canonical writer. It starts from the upstream brief file (`--base-brief`), keeps every field and the version it holds (less one leading `v`, which it drops with a warning), replaces `doc_urls` with the merged list (`--doc-urls-file`), validates the result and writes it atomically:

```bash
uv run {writeSkillBriefHelper} write --target "{forge_data_folder}/{skill_name}/skill-brief.yaml" --base-brief "{brief_path}" --doc-urls-file "{run_dir}/doc-urls-merged.json" > "{run_dir}/brief-write.json"
```

Leave `--doc-urls-file` out when §2 and §3 were skipped or found nothing, or the merge failed.

**On script failure (non-zero exit):**
- Exit 1 of a call with `--doc-urls-file` whose stderr `field` is `doc_urls` (a merged entry the brief schema refuses): doc enrichment is best-effort, so write `Doc enrichment dropped: {its message}` to `{run_dir}/warning.txt` with a file write, never `echo`, run `uv run {emitEnvelopeHelper} record --run-dir "{run_dir}" --warning "$(cat "{run_dir}/warning.txt")"`, run the call once more without `--doc-urls-file`, and handle that result.
- Any other exit 1 (validation/invariant): emit the halt envelope first, `uv run {emitEnvelopeHelper} emit-halt --workflow skf-brief-skill --run-dir "{run_dir}" --target stderr --halt-reason input-invalid`, then HARD HALT (exit code 2).
- Exit 2 (I/O failure): emit the halt envelope first, `uv run {emitEnvelopeHelper} emit-halt --workflow skf-brief-skill --run-dir "{run_dir}" --target stderr --halt-reason write-failed`, then HARD HALT (exit code 4).

**On success:** Capture `brief_path` and `version` from the response envelope the writer saved in `{run_dir}/brief-write.json`, for step-auto-validate's envelope emission, and record its `warnings[]` with `uv run {emitEnvelopeHelper} record --run-dir "{run_dir}" --warnings-file "{run_dir}/brief-write.json"`.

### 5. Chain to Auto-Validate

Load, read fully, then execute {nextStepFile}, which checks and summarizes the written brief, builds the envelope and runs the hook. Do this only after the enriched brief has been written and validated.
