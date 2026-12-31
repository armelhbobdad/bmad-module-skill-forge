---
nextStepFile: 'report.md'
forgeTierConfig: '{sidecar_path}/forge-tier.yaml'
cccIndexCheckData: 'references/ccc-index-check.md'
skillInventoryHelper: '{project-root}/_bmad/skf/scripts/skf-skill-inventory.py'
atomicWriteHelper: '{project-root}/_bmad/skf/scripts/skf-atomic-write.py'
cccGitHygieneHelper: '{project-root}/_bmad/skf/scripts/skf-ccc-git-hygiene.py'
forgeTierRwHelper: '{project-root}/_bmad/skf/scripts/skf-forge-tier-rw.py'
qmdPortfolioSimilarityHelper: '{project-root}/_bmad/skf/scripts/skf-qmd-portfolio-similarity.py'
mergeCccExclusionsHelper: '{project-root}/_bmad/skf/scripts/skf-merge-ccc-exclusions.py'
extractionInventoryHelper: '{project-root}/_bmad/skf/scripts/skf-extraction-inventory.py'
promoteStagedHelper: '{project-root}/_bmad/skf/scripts/skf-promote-staged.py'
upstreamLicenseHelper: '{project-root}/_bmad/skf/scripts/skf-upstream-license.py'
# Advisory: if `{securityScanHelper}` is missing, §4b records the scan as skipped and continues.
securityScanHelper: '{project-root}/_bmad/skf/scripts/skf-security-scan.py'
sourceTreeHelper: '{project-root}/_bmad/skf/scripts/skf-source-tree.py'
emitEnvelopeHelper: '{project-root}/_bmad/skf/scripts/skf-emit-result-envelope.py'
---

# Step 7: Generate Artifacts

## STEP GOAL:

To publish the staged skill byte for byte: the deliverables to `{skill_package}` and the workspace artifacts to `{forge_version}`, through one helper that creates the folders it needs. Then create or update the `active` symlink and scan the promoted package with SKF's built-in security checks.

## Rules

- Generate only `extraction-rules.yaml` (§2): every other file is promoted as steps 5 to 6 left it in the staging folder, never written again from what context holds, except the Security row and the security findings §4b writes into the promoted `{forge_version}/evidence-report.md` (with the warnings §3a kept), and the upstream license files and the `upstream_files` record of `metadata.json` that §3a writes into the promoted package
- All base artifact types must be written (3 deliverables + N reference files + 3 workspace files)
- A HARD HALT, once step 3 §2a has bound `{source_tree}`, first runs `uv run {sourceTreeHelper} close --tree "{source_tree}"` from `{project-root}` and goes on whatever it prints, and emits through `{emitEnvelopeHelper}`, read again from the frontmatter when it is not bound: it stages `{"phase": "<phase>", "halt_reason": "<halt_reason>", "reason": "<the halt message, one line>", "summary": {"halt_reason": "<halt_reason>", "evidence_report": null}}`, plus `"path"` when the HALT names a file or folder, as `{run_dir}/halt.json`, runs `uv run {emitEnvelopeHelper} emit-halt --workflow skf-create-skill --run-dir "{run_dir}" --target stderr < "{run_dir}/halt.json"` (for every HARD HALT after §3's `promote` call has run, its exit 1 and exit 2, §4's `active-link-blocked` and §5's `references-missing`: `uv run {emitEnvelopeHelper} emit-halt --workflow skf-create-skill --run-dir "{run_dir}" --result-dir "{forge_version}" --target stderr < "{run_dir}/halt.json"`, so the emitter also writes the halt's result file in `{forge_version}`), displays the line it prints (the halt message alone when the emitter is missing) and stops with the HALT's exit code. A HARD HALT that stages `"skill_package"` and `"outputs"` (the package was promoted) also sets `summary.evidence_report` to `{forge_version}/evidence-report.md`. After its envelope, under `--batch` it ends only this brief: return to `references/batch-mode.md` §3, even when the halt reads as the end of the run.

## MANDATORY SEQUENCE

### 1. Check Ownership

`{name}` is the skill name from the brief (kebab-case). `{version}` is the working version: the brief's `version`, unless step 3's source resolution replaced it with `target_version` or the detected source version (`source-resolution-protocols.md` "Version Reconciliation"), less a tag pin's leading `v` unless step 3 §2a kept it (**The run's version**): the inventory's `run.version`, which metadata.json and the snippet header hold, with build metadata stripped per `knowledge/version-paths.md`.

**Ownership check.** Run it before creating any directory, `{forge_version}` included. Use `{skillInventoryHelper}` (SKF's `skf-skill-inventory.py` helper under the module root) and run:

```bash
uv run {skillInventoryHelper} "{skills_output_folder}" --skill '{name}' --write-check --write-version '{version}' --forge-data-folder "{forge_data_folder}"
```

`--forge-data-folder` only tells the helper whether both settings name one folder, so the brief and forge files there count as SKF output.

Bind `{write_verdict}` ← `write_check.verdict`, `{write_folder}` ← `write_check.folder`, `{write_detail}` ← `write_check.detail` and `{existing_generator}` ← `write_check.version_generated_by` (the build §3 replaces, for step 8; null when none). Continue only when the status is `ok` and `{write_verdict}` is `"ok"`: nothing is at the skill folder yet, it holds only what an interrupted run leaves, or SKF generated it and the version is new or SKF's own. Otherwise create nothing and refuse with the first case that applies:

- `{write_verdict}` is `"flat-layout"` → `halt_reason: "flat-layout"`: "**`{name}` still uses the flat layout; nothing was written.** A version written beside its root `SKILL.md` would leave a skill SKF can no longer migrate or rename. Run `@Ferris TS {name}` (or US, AS or EX) once to move it into the versioned layout, then re-run."
- `{write_verdict}` is `"not-skf-output"` → `halt_reason: "not-skf-output"`: "**`{name}` is not SKF output: nothing was written.** `{write_folder}` {write_detail}, so SKF will not write a version there. A shared `{skills_output_folder}` is supported: SKF leaves the skills it did not generate alone, so manage `{name}` yourself, and set a different `name` in the brief to create this skill beside it. Only if `{skills_output_folder}` holds a module's own source rather than skills, set `skills_output_folder` under `[modules.skf]` in `{project-root}/_bmad/custom/config.toml` to a folder of its own, move your SKF skills there and re-run `/skf-init-forge`. A version folder with no `metadata.json` can also be one that an interrupted create-skill run left behind; delete it yourself in that case."
- The status is not `ok`, or the output has no `write_check` (an older helper: it has no `--write-check` and reports a new skill as `SKILL_NOT_FOUND`) → `halt_reason: "not-skf-output"`: the same message with "SKF could not check it ({the helper's `error`, if any}; ask the bmad skill to run `bmad setup skf` from the project root if the installed `skf-skill-inventory.py` is out of date)" in place of "`{write_folder}` {write_detail}".
- When the helper is missing, continue only when nothing exists at `{skill_group}` (no folder, no file, not even a broken link). Otherwise refuse with `halt_reason: "not-skf-output"` and the same message, giving "SKF cannot check who generated `{skill_group}`: `skf-skill-inventory.py` is missing; ask the bmad skill to run `bmad setup skf` from the project root" in place of "`{write_folder}` {write_detail}".

Each refusal is a **HARD HALT** (exit code 5, `{halt_reason}`, phase `generate-artifacts`), with the `halt_reason` shown and `{write_folder}` as `"path"`. Nothing was written, and the command leaves out `--result-dir`: a result file would land in a folder SKF refuses to write.

The folders this step writes:

```
{skill_group}                          # {skills_output_folder}/{name}/
{skill_package}                        # {skills_output_folder}/{name}/{version}/{name}/
{forge_version}                        # {forge_data_folder}/{name}/{version}/
```

The promotion (§3) creates them. An existing `{skill_package}` is replaced whole: the ownership check accepted it, and a package left half from an earlier compile of this version would mix two runs. Only its hand-written `[MANUAL]` content carries forward: its blocks are in the staged SKILL.md (step 5), and §3 carries its files.

### 2. Generate extraction-rules.yaml

`extraction-rules.yaml` records the language and the ast-grep rules this extraction used, for reproducibility, and it is the one file this step generates. `{extractionInventoryHelper}` writes it from the extraction inventory step 3 §5 wrote, `{extraction_inventory}` (`{project-root}/_bmad-output/.skf-stage/{skill-name}.inventory.json`): its `extraction_rules` (`recipe_set`, the `recipes` ids the runner ran, its `scope` and `ast_grep_version`), its `tier` and extraction mode, the brief's `language`, and `supplementary_patterns`: each `find_code` pattern, with its node kind, that an export step 3 added at T1 records as its `ast_recipe`, so the file names the patterns the extraction used beside its recipes (a recipe id, a rule label such as `rust-pub-items (inline rule: ...)` and a value ast-grep refuses as a pattern are left out). Use `{extractionInventoryHelper}` (SKF's `skf-extraction-inventory.py` helper under the module root) and `{atomicWriteHelper}` (SKF's `skf-atomic-write.py` helper under the module root, which §4's flip goes through); if either is missing, **HARD HALT** (exit code 3, `helper-missing`, phase `generate-artifacts`): "Cannot generate the artifacts: {the missing script} is missing. Ask the bmad skill to run `bmad setup skf` from the project root, then re-run create-skill." From `{project-root}`, write it into the staging folder, so the promotion carries it with the rest:

```bash
uv run {extractionInventoryHelper} rules --inventory "{extraction_inventory}" --language='{brief.language}' --target "<staging-skill-dir>/extraction-rules.yaml"
```

When it exits non-zero, **HARD HALT** (exit code 4, `write-failed`, phase `generate-artifacts`), with `"path"` the staged `extraction-rules.yaml`: "Cannot write extraction-rules.yaml: {the helper's message}. Check permissions and disk space." Nothing has been promoted yet.

### 3. Promote the Staged Skill

Use `{promoteStagedHelper}` (SKF's `skf-promote-staged.py` helper under the module root); if it is missing, **HARD HALT** (exit code 3, `helper-missing`, phase `generate-artifacts`): "Cannot promote the staged skill: skf-promote-staged.py is missing. Ask the bmad skill to run `bmad setup skf` from the project root, then re-run create-skill." From `{project-root}`, run:

```bash
uv run {promoteStagedHelper} promote --stage "<staging-skill-dir>" --package "{skill_package}" --forge-version "{forge_version}" [--inventory "{extraction_inventory}" --source-root "{source_root}"] [--carry-manual "{skill_package}"]
```

Pass `--inventory` and `--source-root` when the inventory's `scripts_inventory` or `assets_inventory` is not empty, and `--carry-manual "{skill_package}"` when `{skill_package}` already exists. The helper copies the staged bytes, never a copy from context:

- **To `{skill_package}`:** `SKILL.md`, `context-snippet.md`, `metadata.json` (with the `doc_sources` step 5a wrote into it) and every file under the staged `references/` (the `references/full-*.md` files step 5b extracted included), plus `scripts/{name}` and `assets/{name}` for each inventory script and asset, copied from `{source_root}`, and, with `--carry-manual`, the earlier build's `scripts/[MANUAL]/` and `assets/[MANUAL]/` files. The package is built beside its target and swapped in, so a reader never sees half of it.
- **To `{forge_version}`:** `{forge_version}/provenance-map.json`, `{forge_version}/evidence-report.md` and `{forge_version}/extraction-rules.yaml`, one atomic write each, and, with a warning, `{forge_version}/manual-backup/SKILL-<UTC time>.md` (the earlier SKILL.md, a new file each run) when the staged one lacks a hand-written `[MANUAL]` block of it.
- **Not copied:** a promoted authoritative doc (`file_entries[]` with `file_type: "doc"`, from step 3 §2b) stays at its source path; the provenance map tracks it for drift detection.

Bind `{promotion}` ← its JSON: `files[]` (each promoted file's `path`, `kind`, `bytes` and `sha256`, read back and checked against the staged bytes), `counts`, `ignored` (staged files it did not promote), `manual` (what `--carry-manual` kept: `blocks`, `missing_blocks`, `files`, `backup`) and `warnings`; display each warning. Act on its exit code:

- **0:** continue to §4.
- **1** (a staged file it needs is missing, the inventory names a script or asset it cannot copy, or the earlier package cannot be read; nothing was written): **HARD HALT** (exit code 4, `staging-unreadable`, phase `generate-artifacts`), with the message the helper printed on stderr.
- **2** (a write failed; the earlier package stays in place when the swap itself failed): **HARD HALT** (exit code 4, `write-failed`, phase `generate-artifacts`): "Artifact generation failed: {the message the helper printed on stderr}. Check permissions and disk space." Once the swap succeeded, stage `"skill_package"` and `"outputs"` as the Workflow Rules say.

### 3a. Ship the Upstream License

When `{promotion}`'s `counts.scripts` or `counts.assets` is above 0, the package now holds files §3 copied verbatim from the source, and a license such as MIT asks that its notice go with every copy. Otherwise skip to §4. Use `{upstreamLicenseHelper}` (SKF's `skf-upstream-license.py` helper under the module root); if it is missing, **HARD HALT** (exit code 3, `helper-missing`, phase `generate-artifacts`), with `"skill_package"` and `"outputs"`: "Cannot ship the upstream license with the copied scripts and assets: skf-upstream-license.py is missing. Ask the bmad skill to run `bmad setup skf` from the project root, then re-run create-skill." From `{project-root}`, run:

```bash
uv run {upstreamLicenseHelper} ship --package "{skill_package}" --source-root "{source_root}" > "{run_dir}/upstream-license.json"
```

For each script and asset `metadata.json` lists, it finds the nearest upstream license or notice file (in the copied file's folder, else the first folder above it, up to `{source_root}`, that holds one), copies it to the package root as `LICENSE-upstream` (`LICENSE-MIT-upstream`, `NOTICE-upstream` and so on), and records in `metadata.json`, as `upstream_files`, each copied file's upstream path and commit and the license files that go with it. Display each of its `warnings` and keep them for §4b, which writes them into the evidence report: a copied file with no upstream license ships without one, and the warning names it so the user can check the upstream's terms before publishing. Act on its exit code:

- **0:** record its `warnings` in the run log, so a headless caller reads them too, with `uv run {emitEnvelopeHelper} record --run-dir "{run_dir}" --warnings-file "{run_dir}/upstream-license.json"` from `{project-root}`, and continue to §4.
- **1** (the package's `metadata.json` cannot be read, or `{source_root}` is not a folder; nothing was written): keep the warning "upstream-license-not-shipped: {the message the helper printed on stderr}" for §4b, display it, record it as §4b records a skipped scan, from `{run_dir}/license-warning.txt`, and continue to §4.
- **2** (a write failed): **HARD HALT** (exit code 4, `write-failed`, phase `generate-artifacts`), with `"skill_package"` and `"outputs"`: "Cannot ship the upstream license: {the message the helper printed on stderr}. Check permissions and disk space."

### 4. Create Active Symlink (atomic flip)

Create or update the `active` symlink at `{skill_group}/active` pointing to `{version}` with the shared atomic-flip helper:

```bash
uv run {atomicWriteHelper} flip-link \
  --link "{skill_group}/active" \
  --target='{version}'
```

The helper exits 2, with a `{"status": "error", "message": …}` line on stderr, when `{skill_group}/active` already exists as a real directory or file rather than a symlink, or when it cannot take the flip lock on `{skill_group}/active.skf-lock`. In that case **HARD HALT** (exit code 5, `active-link-blocked`, phase `generate-artifacts`), with `"skill_package"`, `"outputs"` and `{skill_group}/active` as `"path"`: "Refusing to flip `{skill_group}/active`: {the `message` of the helper's stderr line, else its stderr}. Investigate manually; expected a symlink pointing at a version directory, with no other flip running."

Never `rm` and `ln -s` the link by hand: the helper's lock and its refusal to replace a non-symlink are the only guard.

### 4b. Scan the Promoted Package

Scan the package §3 promoted, which is what a user gets: every file of `{skill_package}`, the scripts and assets §3 copied from the source and the `scripts/[MANUAL]/` and `assets/[MANUAL]/` files it carried included, and none of the workspace files §3 wrote to `{forge_version}`. Under `--batch`, each brief's step 7 scans that brief's own package.

**Once per compile.** When the `- Security:` row under `## Validation Results` in `{forge_version}/evidence-report.md` already starts with `pass`, `warn` or `skipped`, this compile scanned already (the step was resumed after this section): bind `{security_result}` ← that word and go on to §5. Each compile's §3 promotes the staged report, whose row step 6 left as `[PENDING: populated by step 7]`, so a compile that runs again scans again.

Otherwise use `{securityScanHelper}` (SKF's `skf-security-scan.py` helper under the module root) and, from `{project-root}`, run it with the longest timeout your shell tool takes (it stops scanning at 110 seconds, and one very long line can hold it past that):

```bash
uv run {securityScanHelper} run --package "{skill_package}"
```

It runs SKF's built-in security checks, which need no account or token, so every run scans the package; rely on the JSON it prints, never on an exit code. Bind `{security_result}` ← its `security_result` (`pass`, `warn` or `skipped`) and `{security_note}` ← its `note`. When `{securityScanHelper}` is missing, bind `{security_result}` ← `skipped` and `{security_note}` ← `skf-security-scan.py missing`; when the call prints no JSON object, bind `skipped` and `skf-security-scan.py printed no result`.

**Security row.** Read `{forge_version}/evidence-report.md` and write it back with `uv run {atomicWriteHelper} write --target "{forge_version}/evidence-report.md"`, changing two things only. It writes the `- Security:` row in place of `[PENDING: populated by step 7]`: `{security_result}`, then `{security_note}` in parentheses, such as `skipped (skf-security-scan.py missing)`, with each finding after the note for `warn`. At the end of `## Remaining Warnings`, in place of its `none` line when that is its only line, it adds each `findings[]` entry's `text` as an advisory warning: security findings never halt the run; for `skipped`, "security scan skipped: {security_note}". After them it adds each warning §3a kept. Step 8 takes the row's first word as `security_result`. When the write fails, display "The security result was not written to `{forge_version}/evidence-report.md`: {the helper's message}." and go on: step 8 then leaves `security_result` out of the result.

**A skipped scan goes to the run log too**, so a headless caller reads why `security_result` is `skipped`, as Quick Skill's does: write `security-scan-skipped: {security_note}` to `{run_dir}/security-warning.txt` with a file write, never `echo` (the note can hold quotes or a path), then, from `{project-root}`, run `uv run {emitEnvelopeHelper} record --run-dir "{run_dir}" --warning "$(cat "{run_dir}/security-warning.txt")"`.

### 5. Verify Write Completion

The promotion's exit 0 is the write check: it refused a missing staged file, script or asset before writing (§3, exit 1) and read back every file it wrote against the staged bytes (exit 2 on a mismatch), and the flip's exit 0 (§4) means `{skill_group}/active` points at `{version}`. From `{promotion}`, bind `ref_count` ← `counts.references` for the step 8 report, and list each file of its `files[]` with its `path` and `bytes`.

`ref_count` 0 is a valid state when step 6 kept Tier-2 content inline (its evidence report says so on the Body line). When step 5b or step 6 split the body (`sections_extracted` is not empty) and `ref_count` is 0 anyway, **HARD HALT** (exit code 5, `references-missing`, phase `generate-artifacts`), with `"skill_package"` and `"outputs"`: "Split-body produced zero reference files. Investigate step 6 output before retrying: empty `references/` after a split is never a valid state."

**If all writes succeeded:**
Display brief confirmation:

"**Artifacts generated.**

**Deliverables ({skill_package}):**
- SKILL.md
- context-snippet.md
- metadata.json
{if scripts: - scripts/ ({scripts_count} files)}
{if assets: - assets/ ({assets_count} files)}
{if §3a shipped a license: - {each `licenses[].file` §3a printed} (the upstream license of the copied files)}
- references/ ({reference_count} files)

**Workspace ({forge_version}):**
- provenance-map.json
- evidence-report.md
- extraction-rules.yaml

**Symlink:** {skill_group}/active -> {version}

Proceeding to compilation report..."

### 6. QMD Collection Registration (Deep Tier Only)

**IF forge tier is Deep AND QMD tool is available:**

Index the generated skill artifacts into a QMD collection so that audit-skill and update-skill can perform high-signal searches against curated extraction data instead of raw source files.

`{forgeTierRwHelper}` is SKF's `skf-forge-tier-rw.py` helper under the module root. Every registry change below goes through it: it holds `{sidecar_path}/forge-tier.yaml.lock` for its one read-modify-write of `{forgeTierConfig}`, so no step takes a lock of its own. If the helper is missing, warn "forge-tier.yaml registry not updated: skf-forge-tier-rw.py is missing; ask the bmad skill to run bmad setup skf from the project root" and leave out every registry command below.

**Whose collection it is.** QMD's index is shared by every project and every checkout on the machine, and each one names a skill's collections alike, so first check whose folder `{name}-extraction` indexes, from `{project-root}`:

```bash
uv run {qmdPortfolioSimilarityHelper} owner '{name}-extraction' --project-root "{project-root}" --own-folder "{skills_output_folder}" --own-folder "{forge_data_folder}"
```

When it prints `"state": "other"`, the collection indexes a folder in another checkout: one that exists in a git checkout outside this project's folders (`{project-root}`, `{skills_output_folder}` and `{forge_data_folder}`), or one in a git worktree nested in them. Replacing it would point that checkout's collection at this one. Leave it as it is: run nothing else in this section (no `remove`, `add`, embed or registration), and go on to §6b. Drop this project's registry entry of that name, so no later step reads the other checkout's files as this skill's, then record the warning: step 8 lists it with the run's other warnings:

```bash
uv run {forgeTierRwHelper} remove-qmd-collection --target "{forgeTierConfig}" --name '{name}-extraction'
uv run {emitEnvelopeHelper} record --run-dir "{run_dir}" --warning "QMD collection {name}-extraction indexes another checkout's folder, so this run left it as it is and indexed nothing for this skill. qmd collection show {name}-extraction names that folder: remove the collection once that checkout no longer needs it, then re-run Create Skill."
```

Any other answer (`absent`, `ours`, or `unknown`, a non-zero exit, no JSON or no helper path, none of which shows another checkout's folder) indexes the collection as below.

**Collection creation:** Create (or replace) a QMD collection from the skill artifacts. When `qmd collection add` fails after the `remove`, the collection is gone from QMD, so its registry entry goes too:

```bash
qmd collection remove '{name}-extraction' 2>/dev/null  # no-op if new
if qmd collection add "{skill_package}" --name '{name}-extraction' --mask "**/*"; then
  qmd embed --collection '{name}-extraction' > "{run_dir}/qmd-embed-extraction.log"
else
  uv run {forgeTierRwHelper} remove-qmd-collection --target "{forgeTierConfig}" --name '{name}-extraction'
fi
```

Scope the embed to this collection: an unscoped `qmd embed` re-embeds every collection. If the installed qmd CLI lacks `--collection`, before the block above run `uv run {forgeTierRwHelper} read --target "{forgeTierConfig}" --fresh-within-hours 24 --name '{name}-extraction'`, skip the embed when its `fresh` is true, and warn in evidence-report.

**Check that the embed ran.** When the freshness check skipped the embed, bind `{extraction_embed_pending}` ← false and skip this check. Otherwise use `{qmdPortfolioSimilarityHelper}` (SKF's `skf-qmd-portfolio-similarity.py` helper under the module root) and run `uv run {qmdPortfolioSimilarityHelper} verify-collection '{name}-extraction' --embed-log "{run_dir}/qmd-embed-extraction.log"`. It prints `{name, documents, embedded}`: `documents` is the file count QMD lists for the collection (null from a QMD that lists bare names), which `qmd collection add` sets before any vector is built, and `embedded` is false when the embed printed `Another embed process is already running. Skipping.`: another embed held QMD's index, so this one exited 0 and built no vector. Bind `{extraction_embed_pending}`:

- `embedded` true and `documents` above 0 or null: false. Register the collection below with no `status`.
- `embedded` false: true. Record the warning `QMD embed skipped for {name}-extraction: another qmd embed was running, so the collection has no vectors yet. Run qmd embed -c {name}-extraction once it ends`.
- Anything else (`documents` 0, `embedded` null, a non-zero exit, no JSON, or no helper path): true. Record the warning `QMD embed verification failed for {name}-extraction: the collection may not be searchable yet. Run qmd embed -c {name}-extraction`.

Record a warning with `uv run {emitEnvelopeHelper} record --run-dir "{run_dir}" --warning '<the warning>'`: step 8 lists it with the run's other warnings.

**Registry update:** only when `qmd collection add` succeeded, register the collection. The helper replaces the entry with the same `name`, or appends one, and stamps its `created_at` from the clock. Add `"status": "pending"` to the object when `{extraction_embed_pending}` is true, as Brief Skill marks a brief whose embed check failed:

```bash
uv run {forgeTierRwHelper} register-qmd-collection --target "{forgeTierConfig}" <<'SKF_REGISTRY_ENTRY'
{"name": "{name}-extraction", "type": "extraction", "source_workflow": "create-skill", "skill_name": "{name}"}
SKF_REGISTRY_ENTRY
```

**Error handling:**
- If QMD collection creation fails: log the error, note that indexing can be retried via [SF] setup. Do not fail the workflow.
- If a registry command fails: log the error, continue. The collection exists in QMD even if the registry entry failed.

**IF forge tier is not Deep:** Skip this section silently. No messaging.

### 6b. CCC Index Registry Registration (Forge+ and Deep with ccc)

**IF the tier (tier_override applied) is Forge+ or Deep and `tools.ccc` is true in forge-tier.yaml:**

Ensure the source of this skill is indexed by ccc and registered in the `ccc_index_registry` array.

**Pick the folder:** bind `{ccc_root}`, the folder the index belongs to, and `{ccc_settings_owner}`:

- **Docs-only skill** (`source_type: "docs-only"`): there is no source to index. Skip the rest of this section.
- **Remote source** (`source_repo` is a GitHub URL, an `owner/repo` shorthand, an address without `https://` such as `github.com/owner/repo`, or another git URL): the index belongs in SKF's workspace clone, which persists, and not in the tree step 3 read the source from, which §7 removes. When step 3 bound `{remote_clone_path}`, the clone holds `source_commit`: bind `{ccc_root}` ← `{remote_clone_path}` and `{ccc_settings_owner}` ← `skf`. When it left `{remote_clone_path}` null (Quick tier, a run step 3 degraded to source reading, or a clone it did not move to this skill's commit), skip the rest of this section, including the registry update.
- **Local source:** bind `{ccc_root}` ← `{source_root}` and `{ccc_settings_owner}` ← `user`.

**Index verification:**

**Working-directory contract:** `ccc init`, `ccc index`, and `ccc status` take **no positional path argument**: each operates on the current working directory, and passing a path makes them exit non-zero with `Got unexpected extra argument`. Run them from `{ccc_root}` (`cd "{ccc_root}" && ccc …`, the same form `extract.md` §2a and `knowledge/ccc-bridge.md` use), then return to `{project-root}` before the registry update below, which resolves `{forgeTierConfig}` relative to the project.

**Project root without settings:** check this before running any ccc command. When `{ccc_root}` is `{project-root}` and `{project-root}/.cocoindex_code/settings.yml` does not exist, do not run `ccc init` or `ccc index`: `/skf-init-forge` initializes the project index with the SKF exclusions, and in a project nested inside another git checkout `ccc index` would index the enclosing repository instead. Skip the rest of this section, including the registry update, note that re-running `/skf-init-forge` enables the index, and continue to §7.

Otherwise, `ccc index` requires the directory to be initialized first:

- `{ccc_settings_owner}` `skf`: use `{mergeCccExclusionsHelper}` (SKF's `skf-merge-ccc-exclusions.py` helper under the module root) and, from `{project-root}`, run `uv run {mergeCccExclusionsHelper} --clone-root "{ccc_root}"`. It runs `ccc init -f` in the clone when its `settings.yml` is missing and adds the standard build and dependency exclusions the file lacks, as step 3 §2a does, so it changes nothing once step 3 prepared the clone. When the helper is missing, the command fails or `settings_ready` is false, log it and skip the rest of this section, including the registry update.
- `{ccc_settings_owner}` `user`: run `cd "{ccc_root}" && ccc init` (idempotent: a no-op once initialized).

Then run `cd "{ccc_root}" && ccc index` in the foreground with the shell's longest timeout (in an interactive run, an index that can outlast that timeout may run in the background instead, the step waiting for it to exit before it goes on; a headless run keeps it in the foreground), or use the ccc MCP tool; a call the shell stops at that timeout is ccc indexing that failed, which **Error handling** at the end of this section covers. Indexing is a no-op if the source was already indexed during setup, step 2b or step 3.

**Nested project marker:** when `{ccc_root}` is a local source inside a git checkout whose `.git` is a folder, or inside a folder that holds `.cocoindex_code/settings.yml` (a local source such as `./packages/lib`, or a linked worktree or submodule inside such a checkout, whose `.git` file ccc does not count as a marker), `ccc init` exits non-zero with `A parent directory has a project marker`. This is expected: re-run as `cd "{ccc_root}" && ccc init -f` to initialize at the subtree anyway, then `ccc index`. Do not treat the parent-marker warning as fatal. ccc writes no `.gitignore` entry for such a project; **Keep the index out of git** below covers it.

**Verify the index is not degraded:** after `ccc index`, load `{cccIndexCheckData}` and run it with `{ccc_root}` and `{ccc_settings_owner}`. An index that misses the source language silently cripples later `skf-audit-skill` / `skf-update-skill` searches with no error surfaced. On **index unverified**, log "index unverified" and continue with **Keep the index out of git**. On **degraded**, log it and continue per the error handling below: a degraded index is not workflow-fatal, but it must be recorded so the gap is visible.

**Keep the index out of git:** once the ccc commands above are done (after the check, after "index unverified", or after a ccc command failed), return to `{project-root}` and use `{cccGitHygieneHelper}` (SKF's `skf-ccc-git-hygiene.py` helper under the module root). If it is missing, or the helper exits non-zero or prints no JSON, log "ccc git hygiene skipped" and continue to the registry update: this check never fails the workflow.

- **Workspace clone** (`{ccc_settings_owner}` is `skf`): run `uv run {cccGitHygieneHelper} workspace --repo "{ccc_root}"`. It undoes the edit a `ccc init` or `ccc index` made to the clone's tracked `.gitignore` and keeps the index folder out of git through the clone's `.git/info/exclude`, so a later move of the clone to another ref is not blocked. Read nothing from its output.
- **Local source** (`{ccc_settings_owner}` is `user`): run `uv run {cccGitHygieneHelper} nested --dir "{ccc_root}" --project-root "{project-root}"`. Bind `{ccc_ignore_notice}` ← `notice` and display `{ccc_ignore_notice}` verbatim when it is not null: its remedy command is quoted for paths with spaces.

**Registry update:**

`{forgeTierRwHelper}` is SKF's `skf-forge-tier-rw.py` helper under the module root. If it is missing, log it and skip the registry update.

Register the indexed folder with `register-ccc-index`, a comment-preserving round-trip on `forge-tier.yaml` that keeps the `ccc_index_registry` deduplication in the script and stamps the entry's `indexed_at` from the clock. Like every registry change of §6, the helper holds `{sidecar_path}/forge-tier.yaml.lock` for its one read-modify-write. Write `{ccc_root}` with `/` separators, so the JSON stays valid on Windows:

```bash
uv run {forgeTierRwHelper} register-ccc-index --target "{forgeTierConfig}" <<'SKF_REGISTRY_ENTRY'
{"source_repo": "{brief.source_repo}", "path": "{ccc_root}", "skill_name": "{name}", "source_workflow": "create-skill"}
SKF_REGISTRY_ENTRY
```

Deduplicates by `source_repo` + `skill_name`, not by the local `path`.

**Error handling:** If ccc indexing or registry update fails, log and continue: do not fail the workflow.

**Otherwise** (Quick or Forge, whatever `tools.ccc` says, or `tools.ccc` false): skip this section silently, as step 2b does. A Quick or Forge run writes no `.cocoindex_code/` into the source.

### 7. Auto-Proceed

**Remove the private source tree.** When step 3 bound `{source_tree}`, no later step reads the source: use `{sourceTreeHelper}` (SKF's `skf-source-tree.py` helper under the module root) and, from `{project-root}`, run `uv run {sourceTreeHelper} close --tree "{source_tree}"`. Go on whatever it prints. On `left` or `refused`, a command that fails or prints no JSON, or a missing helper, display "This run's source tree `{source_tree}` was not removed; a later SKF run removes it once it is seven days old." Then set `{source_tree}` to null.

No user interaction. Once the skill is promoted and verified (and optionally indexed into QMD), load `{nextStepFile}`, read it fully, then execute it. A QMD-indexing failure does not block; a promotion failure halts (§3) rather than proceeding with partial output.
