---
nextStepFile: 'step-doc-sources.md'
skillSectionsData: 'shared/references/skill-sections.md'
assemblyRulesData: 'shared/references/compile-assembly-rules.md'
assemblyComponentLibraryData: 'references/assembly-component-library.md'
assemblyReferenceAppData: 'references/assembly-reference-app.md'
assemblyWholeLanguageData: 'references/assembly-whole-language.md'
relabelRuleData: 'shared/references/relabel-rule.md'
renderMetadataStatsHelper: '{project-root}/_bmad/skf/scripts/skf-render-metadata-stats.py'
descriptionGuardHelper: '{project-root}/_bmad/skf/scripts/skf-description-guard.py'
verifyProvenanceCompletenessHelper: '{project-root}/_bmad/skf/scripts/skf-verify-provenance-completeness.py'
extractionInventoryHelper: '{project-root}/_bmad/skf/scripts/skf-extraction-inventory.py'
# Bind `{extractionPatternsData}` to this path: the Relabel Rule's `kind-at` reads the recipes there.
extractionPatternsDataHelper: '{project-root}/_bmad/skf/scripts/shared/references/extraction-patterns.md'
sourceTreeHelper: '{project-root}/_bmad/skf/scripts/skf-source-tree.py'
emitEnvelopeHelper: '{project-root}/_bmad/skf/scripts/skf-emit-result-envelope.py'
clearStagedHelper: '{project-root}/_bmad/skf/scripts/skf-clear-staged.py'
---

# Step 5: Compile

## STEP GOAL:

To assemble the complete skill content from the extraction inventory and enrichment annotations, building SKILL.md sections, context-snippet.md, metadata.json, and references/ content according to the agentskills.io format.

## Rules

- Focus only on assembling content from extraction inventory + enrichment
- Do not include any content without a provenance citation
- Write all compiled artifacts to the staging directory `_bmad-output/.skf-stage/{skill-name}/`. Do not write to skills/ or `forge-data/`: step 7 promotes staged artifacts to their final versioned locations.
- Do not fabricate examples not found in source tests or docs
- Seed `<!-- [MANUAL] -->` markers for future update-skill compatibility
- A HARD HALT, once step 3 §2a has bound `{source_tree}`, first runs `uv run {sourceTreeHelper} close --tree "{source_tree}"` from `{project-root}` and goes on whatever it prints, and emits through `{emitEnvelopeHelper}`, read again from the frontmatter when it is not bound: it stages `{"phase": "<phase>", "halt_reason": "<halt_reason>", "reason": "<the halt message, one line>", "summary": {"halt_reason": "<halt_reason>", "evidence_report": null}}`, plus `"path"` when the HALT names a file or folder, as `{run_dir}/halt.json`, runs `uv run {emitEnvelopeHelper} emit-halt --workflow skf-create-skill --run-dir "{run_dir}" --target stderr < "{run_dir}/halt.json"`, displays the line it prints (the halt message alone when the emitter is missing) and stops with the HALT's exit code. After its envelope, under `--batch` it ends only this brief: return to `references/batch-mode.md` §3, even when the halt reads as the end of the run.

## MANDATORY SEQUENCE

### 1. Load Data Files

Load `{skillSectionsData}` and `{assemblyRulesData}` completely. These define the agentskills.io-compliant format and detailed assembly rules for all output artifacts.

Then load `{extraction_inventory}` (`{project-root}/_bmad-output/.skf-stage/{skill-name}.inventory.json`) completely: the extraction inventory step 3 §5 wrote, with the T3 items step 3c and the T2 annotations step 4 added. Compile from this file, not from what context still holds of steps 3 and 4: its `exports[]` (one marked `public: false`, off a `public-api` skill's public surface, stays out of SKILL.md, `references/` and the provenance map, and out of every section, snippet line and count below; when the runner gave no surface the rule could read, nothing is marked and an inventory warning says why), `top_exports`, `t2_annotations`, `t3_items`, `scripts_inventory`, `assets_inventory`, `intent_mapping`, `promoted_docs`, `authoritative_files_scan`, `counts`, `arms`, `aggregates`, `co_imports`, `warnings` and `run` (a component library's `component_catalog` and `component_stats` too) are every input below. Use `{extractionInventoryHelper}` (SKF's `skf-extraction-inventory.py` helper under the module root) and, from `{project-root}`, run `uv run {extractionInventoryHelper} summary --inventory "{extraction_inventory}"`: bind `{inventory_counts}` ← its `counts`, which §7 reads. Bind `{run_dir}` ← its `run.run_dir` when `{run_dir}` is not bound, and `{source_tree}` ← its `run.source_tree` when `{source_tree}` is not bound: step 3 §2a recorded both, so a compaction since then loses neither.

When `{run_dir}` is still not bound, **HARD HALT** (exit code 4, `staging-unreadable`, phase `compile`; emit with nothing to stage in, as load-brief.md §0 does, with no `--run-dir`): "Cannot compile: the run folder is lost (`{run_dir}` is not bound and the extraction inventory records none), so this run's decisions cannot be read. Re-run create-skill."

```bash
uv run {emitEnvelopeHelper} emit-halt --workflow skf-create-skill --target stderr <<'SKF_JSON'
{"phase": "compile", "halt_reason": "staging-unreadable", "reason": "<that message, one line>", "summary": {"halt_reason": "staging-unreadable", "evidence_report": null}}
SKF_JSON
```

For a whole-language reference, also load `{project-root}/_bmad-output/.skf-stage/{skill-name}.language-guide.json`, the index step 3c §4a wrote, and build `language_guide[]` from it: for each of its `language_guide` entries, in order, `{url, label, prose}`, where `prose` is the substantive body (narrative, idioms, usage examples, conceptual reference) of the pages its `pages` lists in its `docs_folder`, lightly trimmed of navigation and boilerplate, each block cited `[EXT:{url}]`, and `null` when `pages` is empty (the fetch failed). When the file is missing, or a page it lists is gone, display "The Language Guide from step 3c is missing ({the file or page}): assembling without it." and leave `language_guide[]` empty: `{assemblyWholeLanguageData}`'s empty-guide guard then assembles a standard library skill.

### 1a. Create Staging Directory

Create `_bmad-output/.skf-stage/{skill-name}/` (and `_bmad-output/.skf-stage/{skill-name}/references/`) under `{project-root}`, empty, under `.skf-stage` so it never collides with a `skills_output_folder` or `forge_data_folder` set to `_bmad-output`: SKF never reads a `.skf-` name as a skill. Remove what an earlier run of this skill left there first, since step 7 promotes the whole folder; the inventory and the runner JSON beside it stay. From `{project-root}`, `{clearStagedHelper}` (SKF's `skf-clear-staged.py` helper under the module root) removes the folder, a link there as a link, and creates it again; it refuses an empty path or one outside `_bmad-output`:

```bash
uv run {clearStagedHelper} clear --project-root "{project-root}" --tree "{project-root}/_bmad-output/.skf-stage/{skill-name}" --mkdir "{project-root}/_bmad-output/.skf-stage/{skill-name}/references"
```

If the command exits non-zero, **HARD HALT** (exit code 4, `write-failed`, phase `compile`), with `"path"` the staging folder: "Cannot create the staging folder `_bmad-output/.skf-stage/{skill-name}/`: {the helper's `message`, or its first stderr line when it printed no JSON}."

All artifacts produced in sections 1c to 7 below are written here:

- `SKILL.md`
- `context-snippet.md`
- `metadata.json`
- `references/*.md`
- `provenance-map.json`
- `evidence-report.md`

This is the `<staging-skill-dir>` referenced by step 6 (SKF Skill Check, the description angle-bracket check, and Tessl Review when the user opted in, which uploads a copy holding only `SKILL.md`, `references/`, `scripts/` and `assets/`). Steps 5a to 6 edit the files here, and step 7 promotes this folder byte for byte: what it holds when step 6 ends is what ships.

### 1b. Signature Fidelity Rule

Assemble every signature by rule 7 (Signature fidelity) of `{assemblyRulesData}`'s Assembly Rules; §1c's labels say which tier each entry's `signature_source` names.

### 1c. Stage the Provenance Map

The map holds one entry per export of the inventory's `exports[]` (export_name, export_type, params[] as typed strings, return_type, `async: true` on an async function, `internal: true` on an export §1's inventory marks internal, source_file, source_line, confidence, extraction_method, ast_node_type, and signature_source, the tier that contributed the structural signature: "T1", "T1-low", "T2" or "T3"), then the entries and file entries the inventory does not hold. `{extractionInventoryHelper}` writes it: never type an entry the inventory holds. It is staged before §2 assembles SKILL.md, so a signature its `unsigned` list below sends back through `patch` reaches SKILL.md and `references/`. From `{project-root}`, run it with the brief's `source_repo`: it takes `source_commit` and `source_ref` from the inventory's `run`, which step 3 §2a recorded (send one only to correct it):

```bash
uv run {extractionInventoryHelper} provenance --inventory "{extraction_inventory}" --target "{project-root}/_bmad-output/.skf-stage/{skill-name}/provenance-map.json" --project-root "{project-root}" <<'SKF_JSON'
{"source_repo": "<source_repo>"}
SKF_JSON
```

It writes the map's header (`provenance_version` `"2.0"`, `signature_format` `2`, the skill's name, `skill_type` `"single"` and `generated_at`) and every export's entry, labeled by the tool that produced it, at every forge tier:

- `extraction_method: "ast-grep"` (an ast-grep rule matched the export): `confidence: "T1"`, `signature_source: "T1"`, an `[AST:...]` citation, and `ast_node_type` the `kind` the matching recipe declares in extraction-patterns.md, copied from the recipe, never inferred from the source (validate.md §7a asks ast-grep whether it is a real kind).
- `extraction_method: "source-read"` (the export was read by eye): `confidence: "T1-low"`, `signature_source: "T1-low"`, a `[SRC:...]` citation and `ast_node_type: null`.

Its `unsigned` lists the functions whose signature nobody read, which extract.md §5's `patch` left: read each one's parameters and return type from the source at its `source_line`, send them through that `patch` call as extract.md §5 says, and run the command above again, which rewrites the map: §2 then writes each one's parameters and return type.

**Then add what the inventory does not hold**, in one call, leaving out a list that is empty and the call when both are: the T2 and T3 entries (a docs-only skill's exports, from the inventory's `t3_items`), each with the fields above, and the file entries below.

```bash
uv run {extractionInventoryHelper} provenance --inventory "{extraction_inventory}" --target "{project-root}/_bmad-output/.skf-stage/{skill-name}/provenance-map.json" --add-entries <<'SKF_JSON'
{"entries": [{"export_name": "...", "export_type": "...", "params": null, "return_type": null, "source_file": "...", "source_line": null, "confidence": "T3", "extraction_method": "...", "ast_node_type": null, "signature_source": "T3"}], "file_entries": [{"file_name": "...", "file_type": "...", "source_file": "...", "content_hash": "...", "confidence": "...", "extraction_method": "..."}]}
SKF_JSON
```

The helper appends them and skips an entry whose `export_name` and `source_file` the map already holds (its `duplicates`): T2 and T3 content never replaces an inventory export's entry. If either call exits non-zero, fix what its `message` names and run it again; when it fails twice, **HARD HALT** (exit code 4, `write-failed`, phase `compile`), with `"path"` the staged `provenance-map.json`: "Cannot write the provenance map: {the helper's message}. Check permissions and disk space."

`{renderMetadataStatsHelper}` (§4) accepts on a T1 or T1-low entry, besides `ast-grep` and `source-read`, only the stack-map `extraction_method` values `ast_bridge` (with T1), `source_reading` (with T1-low and a `signature_source` other than T1), `qmd_bridge` and `compose-from-skill`.

**File entries:** one `file_entries[]` row, sent in the `--add-entries` call above, per tracked non-code file when any of these inventories are non-empty:

- `scripts_inventory` → `file_type: "script"`, `extraction_method: "file-copy"`, stored in `{skill_package}/scripts/` by step 7
- `assets_inventory` → `file_type: "asset"`, `extraction_method: "file-copy"`, stored in `{skill_package}/assets/` by step 7
- `promoted_docs` (the inventory's, from step 3 §2b) → `file_type: "doc"`, `extraction_method: "promoted-authoritative"`, **not** copied into the skill package by step 7. The source file stays at its original path; only the provenance tracking entry is written. `content_hash` was pre-computed by step 3 §2b.

Each `file_entries[]` row has the same shape regardless of `file_type`: `{file_name, file_type, source_file, content_hash, confidence, extraction_method}`. See `{skillSectionsData}` for full schema and the canonical list of `file_type` values.

### 2. Build SKILL.md Content

Assemble each section in order using the assembly rules data file (`{assemblyRulesData}`). The data file specifies frontmatter format, Tier 1 section details (Sections 1-8, including conditional Section 7b for scripts/assets), Tier 2 section details (Sections 9-11), and assembly ordering rules. Follow it exactly. Assemble Section 7b (Scripts & Assets) only if `scripts_inventory` or `assets_inventory` is non-empty.

**Shape-specific overrides:** load at most one override file, the one whose gate matches this brief, and apply it: `{assemblyComponentLibraryData}` when `scope.type` is `component-library` and the inventory holds a `component_catalog`; `{assemblyReferenceAppData}` when `scope.type` is `reference-app`; `{assemblyWholeLanguageData}` for a whole-language reference, gated on `assembly_shape: "whole-language-reference"` (a `doc_urls` entry with `source: language-registry`, as step 3c §1 determined and as `skf-derive-assembly-shape.py` reports), which foregrounds the `language_guide[]` §1 built and demotes compiler internals. When no gate matches, load none and assemble the standard library-export layout unchanged.

### 2a. Description Sanitization Pass

Write SKILL.md to `<staging-skill-dir>/SKILL.md` with the assembled `description`, then have the guard helper replace every `<` with `{` and every `>` with `}` in that `description`, unconditionally. `{descriptionGuardHelper}` is SKF's `skf-description-guard.py` helper under the module root. If it is missing, **HARD HALT** (exit code 3, `helper-missing`, phase `compile`): "Cannot sanitize the skill description: skf-description-guard.py is missing. Ask the bmad skill to run `bmad setup skf` from the project root, then re-run create-skill." From `{project-root}`, run:

```bash
uv run {descriptionGuardHelper} sanitize "<staging-skill-dir>/SKILL.md"
```

It rewrites only the `description` field and takes no description on the command line, so backticks and `$` in it are safe. Bind `{sanitized_description}` ← `description` (the value now on disk) and `description_sanitizations` ← `substitutions`, for the evidence report.

- **Exit 1** (the frontmatter cannot be read): fix the staged SKILL.md's frontmatter as its `error:` line says and run the command once more; when it fails again, halt as for exit 2, with the message "Cannot read the frontmatter of the staged SKILL.md: {its `error:` line}. Re-run create-skill."
- **Exit 2** (the rewrite failed): **HARD HALT** (exit code 4, `write-failed`, phase `compile`), with `"path"` the staged `SKILL.md`: "Cannot write the sanitized description into the staged SKILL.md. Check permissions and disk space, then re-run create-skill."

If a later tool rewrites the description, step 6 §0's Description Guard restores this sanitized value, and step 6 §6 checks the final description and applies this substitution again before anything is promoted.

### 3. Build context-snippet.md Content

Write the snippet in the format of `{skillSectionsData}`'s context-snippet.md Format (when §2 loaded `{assemblyComponentLibraryData}`: that file's), from these values:

- **version**: the inventory's `run.version`, the source version step 3 reconciled, not the brief's default
- **api**: Top 10 exports from extraction inventory, append `()` to function names. For a `docs-only` brief (`source_type: "docs-only"`), take instead the first 10 names of the rows of the `## Key API Summary` table §2 assembled, in row order, each once, and for a reference app (`scope.type: "reference-app"`) 10 surfaces of its `## Pattern Surface` table, each once: first one name for each row, the first its cell gives, and only one for all commands of three words or more that share their first two (`qmd collection add` and `qmd collection list`), then, in a second pass over the rows, the names left. Read a row's name without backticks, `()`, a module qualifier (`cognee.add` is `add`) or generic parameters (`Meta<T = Args>` is `Meta`), a command by its words before the first argument or option (`qmd get FILE [-l N]` is `qmd get`, and options alone give no name), and split a cell that names several on `/`, one that names commands on commas too, where a part that holds only a subcommand takes the command words before it (`qmd collection list` / `show NAME` is `qmd collection list` and `qmd collection show`). Such a name takes `()` when its `export_type` in the provenance map §1c staged is a function, and is written bare for any other kind or when the map gives no kind for it. Never take a name the table does not give (a `t3_items` id such as `page#concept-0`, or an internal function of the app), and omit the line when the table gives no name.
- **key-types**: Inline summary of most important enum/type values from Key Types section
- **gotchas**: at most 3 of the most critical pitfalls, separated by `; ` (export keeps no more): breaking changes and deprecations as the bullets of the `## Migration & Deprecation Warnings` section §2 assembled from the T2-future annotations state them, in plain words and with no T2 label or citation; async requirements, the Quick Start's awaited calls as one pitfall; and version-specific behavior changes. If no gotchas available, omit the gotchas line.

### 4. Build metadata.json Content

`{extractionInventoryHelper}`'s `metadata` writes `metadata.json` in `{skillSectionsData}`'s structure, from the brief, the inventory and the stats computed first: never type a field it writes.
- **Compute the `stats` block and `confidence_distribution` deterministically** with `{renderMetadataStatsHelper}` (SKF's `skf-render-metadata-stats.py` helper under the module root; if it is missing, **HARD HALT** (exit code 3, `helper-missing`, phase `compile`): "Cannot compute the metadata stats: skf-render-metadata-stats.py is missing. Ask the bmad skill to run `bmad setup skf` from the project root, then re-run create-skill."). The helper owns all the arithmetic and returns the finished `stats` + `confidence_distribution` objects to write into `metadata.json` verbatim. Run `uv run {renderMetadataStatsHelper} --help` for the full contract. You supply only the judgment payload below.

  **Judgment payload (passed as JSON on stdin):** the counts come from the inventory's `counts`, which step 3 §4b took from the recipe runner's `counts` (or from `--mode denominator`'s, for names counted without the runner's diff); what you decide is whether the brief documents the stratification `effective_denominator` needs.
  - `exports_public_api`: `counts.exports_public_api`, the public names the package's entry points export (`outside_scope` ones included, and a namespace counted as its `members`, the names its module passes on), never the provenance-map entry count, which misses the exports extraction did not find. A `docs-only` brief, whose inventory holds no `counts`, passes neither this count nor `exports_internal` (**Shape** below)
  - `exports_internal`: `counts.exports_internal`, the exports the recipes found that no entry point exports or makes reachable
  - the scripts and assets are not in the payload: `--lists "{extraction_inventory}"` has the helper read the inventory's `scripts_inventory` and `assets_inventory`, and set `stats.scripts_count` / `stats.assets_count` from their lengths
  - `effective_denominator` (**optional**): `counts.effective_denominator`, only when `counts.effective_denominator_decision.store` is true and the brief's `scope.notes` documents the stratification strategy (e.g., a tiered A/B/C plan), the intent marker that the curated subset is by design. `skf-extract-public-api.py` decides `store` with the count (the recipe runner, or `--mode denominator` for names counted without its diff). Otherwise omit it from the payload: `skf-test-skill` then measures coverage over the surface it re-derives (`shared/references/source-access-protocol.md`, Source API Surface Definition).
- **Shape:** pass `--shape reference-app` when `{assemblyReferenceAppData}` applies (default `library`), and also `--skill-md "<staging-skill-dir>/SKILL.md"` (the SKILL.md §2a wrote), with no `pattern_surfaces_documented` in the payload: the helper counts `pattern_surfaces_documented` as the data rows of that file's `## Pattern Surface` tables, never a typed count, uses it as `exports_documented`, emits `stats.pattern_surfaces_documented`, and refuses to emit `effective_denominator`; the distribution then sums to the per-citation count, not to `exports_documented`. When it exits 2 naming the table (no `Pattern Surface` heading, a file it cannot read), fix the staged table it names and run it again; when it fails twice, **HARD HALT** (exit code 4, `write-failed`, phase `compile`), with `"path"` the staged `SKILL.md`: "Cannot count the Pattern Surface rows: {its `error:` line}." When its `error:` line says skf-scan-skill-md-structure.py is not beside it, **HARD HALT** (exit code 3, `helper-missing`, phase `compile`) at once: "Cannot count the Pattern Surface rows: skf-scan-skill-md-structure.py is missing. Ask the bmad skill to run `bmad setup skf` from the project root, then re-run create-skill." For a `docs-only` brief (`source_type: "docs-only"`), pass `--shape docs-only` with neither count in the payload: the helper counts each provenance entry, one per doc item, as public API (`exports_public_api` the entry count, `exports_internal` 0).
- **Invoke**: the helper reads the `entries[]` of the `provenance-map.json` §1c staged. Bind `{stats_json}` ← `{project-root}/_bmad-output/.skf-stage/{skill-name}.stats.json`, beside the staging folder:

  ```bash
  rm -f "{stats_json}"
  echo '{"exports_public_api": {N}, "exports_internal": {M}}' \
    | uv run {renderMetadataStatsHelper} "<staging-skill-dir>/provenance-map.json" --lists "{extraction_inventory}" -o "{stats_json}"
  ```

  It writes its JSON to `{stats_json}`: read its `coherence` there, and the `metadata` call below copies its `stats` and `confidence_distribution` verbatim. If the helper reports `coherence.ok: false`, fix the provenance map and re-run the helper; never hand-edit the stats. A `confidence_distribution` violation means some provenance entries carry a missing or unrecognized `signature_source`, and a `stats.scripts_count` / `stats.assets_count` violation means a file-entry count disagrees.

  **Label violations.** A violation whose `field` is `provenance.entries[<i>].<field>` means entry `<i>` (its `export_name` is in the violation) carries a label its `extraction_method` does not allow: relabel it by the Relabel Rule in `{relabelRuleData}` (labels follow the method, a node kind comes from the recipe that matched, never invented, and a violation the rule cannot settle stays as a WARN), resolving `{verifyProvenanceCompletenessHelper}` (SKF's `skf-verify-provenance-completeness.py` helper under the module root) for its `kind-at` lookup. Write the relabeled map back to `<staging-skill-dir>/provenance-map.json`, the copy step 7 promotes, and re-run the helper, whose `{stats_json}` the `metadata` call reads: a relabeled `signature_source` moves the distribution, and a violation left as a WARN does not block the write. Note the relabeled export names, and each WARN left, in the evidence report's Remaining Warnings (§7).
- **Write metadata.json** once the stats helper's last run wrote `{stats_json}`. From `{project-root}`, send the fields you decide on stdin:

  ```bash
  uv run {extractionInventoryHelper} metadata --inventory "{extraction_inventory}" --brief "{brief_path}" --stats "{stats_json}" --skf-root "{project-root}/_bmad/skf" --project-root "{project-root}" --target "<staging-skill-dir>/metadata.json" <<'SKF_JSON'
  {"language": "<language>", "qmd_version": null}
  SKF_JSON
  ```

  The helper takes `version` (the source version step 3 reconciled, not the brief's default), `source_root` (`{resolved-source-path}`), `source_commit` and `source_ref` (a tag, a branch or `HEAD`) from the inventory's `run`, which step 3 §2a recorded: send one only to correct it. It writes a local `source_root` and `source_repo` relative to the project root or as `~/...`, as `shared/references/source-resolution-protocols.md` says, and so does §1c's map. `language` is the entry-point file's primary language; `qmd_version` is what `qmd --version` prints (`qmd 2.0.1` gives `"2.0.1"`) when step 4 queried QMD, `null` when unavailable. When step 3 ran the recipes without the runner (extraction-patterns.md's **When the Runner Cannot Run**), add `ast_grep_version`, what `ast-grep --version` prints, `null` when only the MCP server ran them. For a component library, add `stats_extra`, the inventory's `component_stats` (the fields `{assemblyComponentLibraryData}`'s Component Library stats block adds); for a reference app, `stats_extra` holding only `notes`, when you write one, so the object you send reads `{"language": "<language>", "qmd_version": null, "stats_extra": {"notes": "<the note>"}}` (a top-level `notes` is refused, and the stats helper writes `pattern_surfaces_documented`). The helper writes every other field from the brief, the inventory, `{stats_json}`, the staged SKILL.md (its `description`), the clock and the installed SKF (`--help` lists each). Bind `{commit_short}` ← its `commit_short` (step 8) and `{tool_versions}` ← its `tool_versions` (§7), and list its `warnings` in the evidence report. If it exits non-zero, fix what its `message` names and run it again; when it fails twice, **HARD HALT** (exit code 4, `write-failed`, phase `compile`), with `"path"` the staged `metadata.json`: "Cannot write metadata.json: {the helper's message}."

### 5. Build references/ Content

Create one reference file per major function group or type of the exports the provenance map holds, with the contents `{skillSectionsData}`'s references/ Directory Structure lists.

### 6. Build provenance-map.json Content

§1c staged the provenance map before §2 assembled SKILL.md.

### 7. Build evidence-report.md Content

Compilation audit trail: generation date, forge tier, source info, tool versions, extraction summary (files/exports/confidence), warnings. For validation-specific fields (Schema, Frontmatter, Body, Security, Description angle brackets, Tessl Review, Metadata, Provenance labels, Provenance lines), insert the placeholder text `[PENDING: populated by step 6]`. Step 6 replaces each with its result, except Security, which it writes as `[PENDING: populated by step 7]`: step 7 (`generate-artifacts.md` §4b) scans the promoted package and writes that row. See `{skillSectionsData}` for full template. Fill its Tool Versions block from `{tool_versions}` (§4), with `not used` for a null one.

**Frontmatter, pinned fields:** emit YAML frontmatter at the top of `evidence-report.md` with at minimum `skill_name`, `generated`, `forge_tier`, and `t2_future_count`. Take `t2_future_count` from `{inventory_counts}.t2_future` (§1): the T2 annotations step 4 classified `T2-future`, counted by the helper. **Emit `t2_future_count: 0` when no T2-future annotations exist**: `{skillSectionsData}`'s pinned detection contract says why.

**Auto-Decisions section (render from the run sink):** render the `## Auto-Decisions` section into `evidence-report.md` from `{run_dir}/headless-decisions.jsonl`, the run's one decision trail: one row per line of the sink, in file order, in the table format below. Every decision the run took without asking is there, written the moment it was taken, however much of the run context compacted since. No gate records a decision after this step. `{run_dir}` is bound here (§1 halted otherwise), so a file that is missing or empty means no gate recorded a decision: emit the section with the single line `No auto-decisions: the workflow ran interactively, or no gate had to resolve on its own.`

```
## Auto-Decisions

| Step | Gate | Decision | Rationale | Timestamp |
|------|------|----------|-----------|-----------|
| {step} | {gate} | {decision}{value?} | {rationale} | {timestamp} |
```

Also write the inventory's `authoritative_files_scan` record into the evidence report. When the inventory's `intent_mapping` is not empty (a free-text `scripts_intent` or `assets_intent`, step 3 §4c), write one line per kind into the evidence report, so a reader sees which detected files the intent left out: `{kind} intent "{intent}": kept {each kept source file, or none}; left out {each left_out source file, or none}`. When the inventory marks exports `public: false`, list each one the inventory `summary` call (§1's, or the same call run again) gives in its `not_public` in the evidence report, one line each as `{name} ({file})`, under the line `Off the public surface (left out of the provenance map, SKILL.md, references/, the context snippet and metadata.json's exports[]):`. This step is the first point `evidence-report.md` is written to disk (staging dir, §8 below).

### 8. Auto-Proceed

No user interaction. Once all content is written to the staging directory `_bmad-output/.skf-stage/{skill-name}/` (no final files in skills/ or `forge-data/` yet), load `{nextStepFile}`, read it fully, then execute it. `extraction-rules.yaml` is generated by step 7 from the inventory's `extraction_rules`: do not create it here.

