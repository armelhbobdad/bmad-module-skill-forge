---
# `{renderMetadataStatsHelper}`: the `stats` block and
# `confidence_distribution`, the helper create-skill compiles them with.
# HALT if it is missing: never bin them by hand.
renderMetadataStatsHelper: '{project-root}/_bmad/skf/scripts/skf-render-metadata-stats.py'
# `{extractPublicApiHelper}`: the public API counts, the runner's or those
# `{entryPointsByHandData}` has it make. If it is missing, the count halts.
extractPublicApiHelper: '{project-root}/_bmad/skf/scripts/skf-extract-public-api.py'
entryPointsByHandData: 'shared/references/entry-points-by-hand.md'
# `{verifyProvenanceCompletenessHelper}`: the label relabel. Advisory: if
# it is missing, each label violation is a WARN.
verifyProvenanceCompletenessHelper: '{project-root}/_bmad/skf/scripts/skf-verify-provenance-completeness.py'
# `{extractionPatternsData}`: the Relabel Rule. If it is missing, relabel
# nothing: list each label violation as a WARN.
extractionPatternsDataHelper: '{project-root}/_bmad/skf/scripts/shared/references/extraction-patterns.md'
# `{buildChangeManifestHelper}`: the `metadata` call. HALT if it is missing:
# metadata.json is never written by hand.
buildChangeManifestHelper: '{project-root}/_bmad/skf/scripts/skf-build-change-manifest.py'
# `{compareDocHashesHelper}`: a docs-only skill's `refresh-hashes`.
# HALT if it is missing, or the next update finds the same documents changed
# again.
compareDocHashesHelper: '{project-root}/_bmad/skf/scripts/skf-detect-docs.py'
# `{upstreamLicenseHelper}`: the upstream license of the scripts and assets
# the package copies from the source. HALT if it is missing.
upstreamLicenseHelper: '{project-root}/_bmad/skf/scripts/skf-upstream-license.py'
# `{syncTierCountsHelper}`: SKILL.md's tier counts, from the metadata.json
# this file wrote. HALT if it is missing.
syncTierCountsHelper: '{project-root}/_bmad/skf/scripts/skf-sync-tier-counts.py'
---

# Step 5 §3b: Write Updated metadata.json

write.md §3b loads this file, then goes on to write.md §4. Every HALT below runs write.md's **Halt procedure**, and every warning follows write.md's **Warnings go to the run log** rule.

The `metadata` call below writes `{skill_package}/metadata.json` from the map and the lists write.md §3's `apply` wrote, never by hand:
- **Compute the `stats` block and `confidence_distribution` deterministically** with `{renderMetadataStatsHelper}` (SKF's `skf-render-metadata-stats.py` helper under the module root): the same helper sibling create-skill compiles them with, so create and update emit byte-identical stats for identical inputs. The helper owns all the arithmetic: it bins each provenance `entries[]` row once by its `signature_source` tier into `confidence_distribution.{t1,t1_low,t2,t3}`, sets `exports_documented` = the entry count for the library shape (for a reference app, the Pattern Surface row count; see **Shape** below), and derives `exports_total` = `exports_public_api` + `exports_internal`, `public_api_coverage` = documented / public_api (`null` if public_api is 0), `total_coverage` = documented / total (`null` if total is 0), plus `scripts_count` / `assets_count` from the inventory arrays. Run `uv run {renderMetadataStatsHelper} --help` for the full contract. You supply only the payload:

  **Payload (passed as JSON on stdin):**
  - `exports_public_api` and `exports_internal`, unless the drift override below applies. At Quick tier, count them by `{entryPointsByHandData}`, as create-skill does, and pass the `counts` of `{run_dir}/denominator.json`. Otherwise, from `{project-root}`, run `uv run {extractPublicApiHelper} --mode full --source-root "{source_root}" [--brief "{forge_data_folder}/{skill_name}/skill-brief.yaml"] [--language='{language}'] [--scope-type='{scope_type}'] --head-cap 0 -o "{run_dir}/public-api.json"` once over the whole scope (no `--files-from`), with the longest timeout your shell tool takes (a large tree takes minutes), as create-skill's extract.md §4 does, and pass its `counts.exports_public_api` and `counts.exports_internal`, as its compile.md §4 does. Pass `--brief` when that file exists (merge-write.md §6b wrote a rescope's amendment into it), and `--language` and `--scope-type` when metadata.json records them. On exit 1 (`incomplete`) run it once more. In gap-driven mode, gap-spot-check.md §4 already ran it over the same scope when it wrote `{run_dir}/public-api.json` with `status` `ok` and `counts.rescoped` of `{run_dir}/gap-records.json` is 0 (no rescope amended that scope): then read that JSON as this bullet says instead of running it again. When its `files_without_recipes` is not empty (in-scope files no recipe reads), count those files' entry points' names by steps 2 to 4 of `{entryPointsByHandData}`, with `--extraction "{run_dir}/public-api.json"`, as create-skill's extract.md §4b does, and pass the `counts` of `{run_dir}/denominator.json` in place of the runner's: they hold its names. Still incomplete, or on exit 2 or 3, no JSON, a missing helper, or `entry_points.status` `no-entry-point`, count them by `{entryPointsByHandData}` and pass the `counts` of `{run_dir}/denominator.json`. On exit 2 (an input error, such as a skill brief it cannot read, or a failure it did not foresee), also add `public-api-counted-by-hand: {line}` to `warnings[]`, `{line}` being the stderr line that holds `error:`, recorded as **Warnings go to the run log** says, and show it to the user: the runner should have made these counts. When a call of `{entryPointsByHandData}` fails as its step 4 says, HALT with status `blocked` (halt procedure: `phase: "write:public-api"`, its `error:` line, or the helper that is missing, as `reason`). A docs-only skill has no tree to count, at any tier: leave both counts out of the payload and pass `--shape docs-only` (**Shape** below), and the helper counts each provenance entry, one per doc item, as public API (`exports_public_api` the entry count, `exports_internal` 0), as create-skill's compile.md §4 has it do, so the counts follow the doc items this update added or removed.
  - `effective_denominator`: the `counts.effective_denominator` of the JSON whose two counts you passed above, when its `counts.effective_denominator_decision.store` is true and the skill brief's `scope.notes` documents the stratification: `skf-extract-public-api.py` decides `store` as it does for create-skill, so the count follows the source and the brief this update read. Under the drift override, and for a docs-only skill, pass the value `stats.effective_denominator` records once the queued `metadata_patches[]` are applied, when it records one. Otherwise leave it out, and `metadata.json` keeps no `stats.effective_denominator`: remove one an earlier run recorded.
  - the scripts and assets are not in the payload: `--lists` has the helper read them from the file `apply` wrote, and set `scripts_count` / `assets_count` from their lengths
  - `pattern_surfaces_documented` (reference app only): none in the payload, and never typed. `--skill-md "{skill_package}/SKILL.md"` has the helper count the data rows of the merged SKILL.md's `## Pattern Surface` tables, as create-skill's compile.md §4 has it do. The helper uses the count as `exports_documented` and emits it as `stats.pattern_surfaces_documented`. test-skill names that count on its Denominator line and scores none of the pattern surfaces: its Export Coverage counts the set its denominator clause picks.

  **Public API counts under the drift override** (`{workspace_drift_status}` is `overridden`, gap-driven.md §3): count nothing at `{source_root}`, which is HEAD, not the pinned commit. Pass as `exports_public_api` and `exports_internal` the values `{skill_package}/metadata.json` records in `stats` once the queued `metadata_patches[]` above are applied (0 for one it does not record, with a WARN).

  **Shape:** for a docs-only skill (`source_type: "docs-only"` in the brief or metadata.json, as step 3 §1 checks), pass `--shape docs-only`. Otherwise read `scope_type` from `{skill_package}/metadata.json` before this section rewrites it (create-skill records the brief's `scope.type` there). When it is `reference-app`, pass `--shape reference-app` and `--skill-md "{skill_package}/SKILL.md"`, which counts `pattern_surfaces_documented`, as create-skill's compile.md §4 does; for any other `scope_type`, or none, pass no `--shape` (the helper's default, the library shape).

  **Invoke**: the helper reads the `entries[]` of the map write.md §3's `apply` wrote; the `scripts` and `assets` lists are in `{run_dir}/metadata-lists.json`, which `apply` wrote too, and `{N}` and `{M}` are the `exports_public_api` and `exports_internal` counts above:

  ```bash
  echo '{"exports_public_api": {N}, "exports_internal": {M}}' \
    | uv run {renderMetadataStatsHelper} "{forge_version}/provenance-map.json" --lists "{run_dir}/metadata-lists.json" -o "{run_dir}/stats.json"
  ```

  For a reference app, the same call with the shape and the SKILL.md whose Pattern Surface rows it counts:

  ```bash
  echo '{"exports_public_api": {N}, "exports_internal": {M}}' \
    | uv run {renderMetadataStatsHelper} "{forge_version}/provenance-map.json" --lists "{run_dir}/metadata-lists.json" --shape reference-app --skill-md "{skill_package}/SKILL.md" -o "{run_dir}/stats.json"
  ```

  On its exit 2 (SKILL.md has no `Pattern Surface` heading or cannot be read, or the scan helper beside it is missing), HALT with status `halted-for-write-failure` (halt procedure: `phase: "write:stats"`, `path: "{skill_package}/SKILL.md"`, its stderr as `reason`).

  For a docs-only skill, the same call with its shape and no count in the payload:

  ```bash
  echo '{}' \
    | uv run {renderMetadataStatsHelper} "{forge_version}/provenance-map.json" --lists "{run_dir}/metadata-lists.json" --shape docs-only -o "{run_dir}/stats.json"
  ```

  With `--shape docs-only`, an exit 2 whose stderr names `exports_public_api` or `exports_internal` means the payload gave a count the helper makes: run the call once more with both left out.

  If its `coherence.ok` (in `{run_dir}/stats.json`, which the `metadata` call reads) is false, fix the provenance map and re-run the helper; never hand-edit the stats. A `confidence_distribution` violation means some provenance entries carry a missing or unrecognized `signature_source`, which only an edit made after write.md §3's `apply` leaves: `apply` gives every entry one, so set each the way it does (its `confidence` when that is `T1-low`, `T2` or `T3`, else `T1` when its `extraction_method` is `ast-grep` or `ast_bridge`, else `T1-low`).

  **Label violations.** A violation whose `field` is `provenance.entries[<i>].<field>` means entry `<i>` (its `export_name` is in the violation) carries a label its `extraction_method` does not allow: relabel it by the `## Relabel Rule` section of `{extractionPatternsData}`, which the verifier's `relabel` below applies, with `{source_root}` as the tree its node-kind lookup reads; never relabel an entry by hand. **Under the drift override** (`{workspace_drift_status}` is `overridden`, gap-driven.md §3) run no recipe at `{source_root}`, so no `kind-at`: HEAD is not the pinned commit, so a kind read there says nothing about the entry. Pass `--no-kind-at`: it leaves each violation that needs a kind from the tree in place (`kind-at-skipped`); list it as a WARN ending ` (drift override: HEAD {head_short_sha} is not pinned {pinned_short_sha})`; a relabel that reads nothing from the tree still applies. With the status `ok` or `skipped`, run the lookup as the rule says: pass `--source-root "{source_root}"` when there is a local source tree. This relabel applies to every entry the helper flags, including a gap-driven `verified` entry (write.md §3). Use `{verifyProvenanceCompletenessHelper}` (SKF's `skf-verify-provenance-completeness.py` helper under the module root) and `{extractionPatternsData}` ← `{extractionPatternsDataHelper}` (the module root's `shared/references/extraction-patterns.md`), and, from `{project-root}`, run:

  ```bash
  uv run {verifyProvenanceCompletenessHelper} relabel \
      --provenance "{forge_version}/provenance-map.json" \
      --violations "{run_dir}/stats.json" \
      --recipes "{extractionPatternsData}" \
      [--records "{run_dir}/reextract-records.json"] \
      [--source-root "{source_root}"] [--no-kind-at] \
      -o "{run_dir}/relabel.json"
  ```

  Pass `--records` when that file exists: an entry's record there names the recipe that matched it and the tool that produced it. On exit 0 or 1 it printed `relabeled[]` (each field it set, with `from` and `to`) and `left_as_warn[]` (each label it left, with its `why`), and wrote the map through one rename when its `files_written[]` names it: re-read the map into write.md §3's in-context copy, list each left item as a WARN, then re-run the helper with the same payload, `--shape` and `-o` (and `--skill-md` for a reference app), whose file the `metadata` call reads: a relabeled `signature_source` moves the distribution, and a violation left as a WARN does not block the write. With either missing, or on exit 2 (then with its stderr line), relabel nothing and list each label violation as a WARN. Record the export names of `relabeled[]`, each item left, and each name write.md §3's `apply` listed in `relabeled`, as `{provenance_relabels}` in workflow context: the update report lists them under its Confidence Tier Breakdown (report.md), so no entry moves from T1 to T1-low unannounced.
- **Write metadata.json** once the stats helper's last run wrote `{run_dir}/stats.json`. From `{project-root}`, run:

  ```bash
  uv run {buildChangeManifestHelper} metadata \
      --metadata "{skill_package}/metadata.json" \
      --lists "{run_dir}/metadata-lists.json" \
      --stats "{run_dir}/stats.json" \
      --skill-md "{skill_package}/SKILL.md" \
      [--version='{new_version}'] \
      --generation-date='{generation_date}' \
      --skf-root "{project-root}/_bmad/skf" \
      [--extraction "{run_dir}/extraction.json"] [--qmd-version "{qmd_version}"] \
      [--source-commit "{record_commit}"] [--source-ref='{target_ref}'] \
      --project-root "{project-root}" [--source-root "{source_root_override}"]
  ```

  It sets `description` to the frontmatter `description` of the merged SKILL.md, as create-skill writes the two together, and `tool_versions` to the toolchain this run used, as create-skill stamps it: `skf` read from the installed SKF under `--skf-root`, `ast_grep` from the `ast_grep.version` of `--extraction`, `qmd` from `--qmd-version`; a tool this run did not use keeps the version metadata.json records. It writes `source_root`, a local `source_repo` and the `file://` README of a local source, kept ones included, relative to the project root, or as `~/...` under the home folder of whoever runs the update. Any other path stays absolute, such as one under the home folder of another user who built the skill, and a document the brief lists keeps its URL: one of its `warnings` names each field that still holds an absolute path. When metadata.json still records an address with a login or a key in it (`https://<user>:<password>@<host>/...`, as releases before 14.6.2 wrote it), it writes the address without it. It takes that login out of SKILL.md, context-snippet.md and `references/` too, outside `[MANUAL]` blocks, but for a skill built from documentation alone, whose Markdown and `doc_sources` stay as they are. Its `source-login` warning names each file it changed, so read those again before you use their text. `source-login-kept` names each `.md` and `.json` file of the package that still holds a login, with its lines. Tell the user both. Pass `--extraction` when step 2 wrote `{run_dir}/extraction.json`, and `--qmd-version` when re-extract.md §3 queried QMD and bound `{qmd_version}`. Pass `--source-commit`, `--source-ref` and `--source-root` as write.md §2's **Record the source commit** says. When the `effective_denominator` this run stores differs from the one metadata.json records, or only one of them has one, it drops each `effective_denominator_*` stats key, which explained the old count; `dropped_stats` lists each key it drops, a stats helper field this run's stats left out included. On exit 0, add each of its `warnings` to `warnings[]`, recorded as **Warnings go to the run log** says, so the report lists each dropped key, each `unknown` tool version and each stats key create-skill does not write that an earlier run left. Leave out only a warning that a stats key was `kept from an earlier run` when this run's `metadata_patches[]` wrote that key; a dropped key's warning always goes to `warnings[]`. Then, for each `stats.<key>` field write.md §2 applied (its `metadata_patch_outcome` line reads `applied`) whose `<key>` the call's `dropped_stats` names, append one more `metadata_patch_outcome` line to `{run_dir}/evidence-records.jsonl`, with `outcome` `dropped` and `why` `the metadata call dropped it`, under the `gap_id` and `field` of that `applied` line.

  On exit 1, fix the input its stderr names and run it again (never SKILL.md, which write.md's Rules leave as merged: on an error that names `--skill-md`, HALT at once as below); when it fails again, prints no JSON or the helper is missing, HALT with status `halted-for-write-failure` (halt procedure: `phase: "write:metadata"`, `path: "{skill_package}/metadata.json"`, `reason: "<its stderr>"`).

**A docs-only skill's document hashes.** When step 2 wrote `{run_dir}/doc-hashes.json` (its docs-only branch), record the new hash of each document it found changed, and start tracking each document this update cites that `doc_sources` does not hold yet, after the writes above, so the next update compares against the documents this one read. Use `{compareDocHashesHelper}` (SKF's `skf-detect-docs.py` helper under the module root) and, from `{project-root}`, run:

```bash
uv run {compareDocHashesHelper} refresh-hashes "{skill_package}/metadata.json" --compare "{run_dir}/doc-hashes.json" --records "{run_dir}/reextract-records.json"
```

It sets the `content_hash` and `recorded_at` of each `doc_sources[]` entry whose URL is in the comparison's `changed[]`, and appends an entry for each URL of the records' `changed_urls` and `exports[].url` that `doc_sources` does not hold, fetched and hashed as create-skill's `hash-urls` does (`detected_via` `brief_doc_urls`, `content_hash` null when it cannot fetch it), so the next update compares it too: detect-changes.md §1 passes `--fetch-null`, which fetches an entry with a null hash again and counts it changed once it can be read. It keeps every other entry and field, and rewrites `metadata.json` through one rename: never edit `doc_sources` by hand. On exit 0, add `doc-source-added: {url}` to `warnings[]` for each URL in its `added`, and `doc-not-hashed: {url} ({reason})` for each entry of its `fetch_failed`, recorded as **Warnings go to the run log** says. On exit 2, no JSON, or the helper is missing: HALT with status `halted-for-write-failure` (halt procedure: `phase: "write:doc-sources"`, `path: "{skill_package}/metadata.json"`, `reason: "<its error, or skf-detect-docs.py is missing; ask the bmad skill to run bmad setup skf from the project root>"`).

**Bring SKILL.md's tier counts up to date.** The confidence summary create-skill wrote into SKILL.md's Overview, such as "T1 (36 entries) ...; T1-low (50) ...", came through the merge as written, while the `metadata` call above recounted `confidence_distribution`. Use `{syncTierCountsHelper}` (SKF's `skf-sync-tier-counts.py` helper under the module root) and, from `{project-root}`, run:

```bash
uv run {syncTierCountsHelper} sync --skill-md "{skill_package}/SKILL.md" --metadata "{skill_package}/metadata.json" > "{run_dir}/tier-counts.json"
```

It rewrites each tier count SKILL.md states ("N T1", "T1 (N)", "T1-low (N entries)" and the like, as Test Skill's claim check reads them) that differs from metadata.json, outside the frontmatter, code fences and `[MANUAL]` blocks. On such a line it also rewrites an item total ("86 exports extracted (36 T1, 50 T1-low)") that equalled the line's old tier sum to the new sum, and changes nothing else; a stack skill is `skipped`. On exit 0, write.md §4 lists each of its `rewritten[]` in the evidence report's Merge Results; add each of its `warnings` to `warnings[]`, recorded as **Warnings go to the run log** says: each names a line it left (a stale count in the frontmatter or a `[MANUAL]` block, an "all T1" claim the counts no longer bear out, or an item total beside rewritten counts that did not equal their old sum) for the user to correct. On exit 1, 2, no JSON, or the helper is missing: HALT with status `halted-for-write-failure` (halt procedure: `phase: "write:artifact-write"`, `path: "{skill_package}/SKILL.md"`, `reason: "<its stderr, or skf-sync-tier-counts.py is missing; ask the bmad skill to run bmad setup skf from the project root>"`).

**Ship the upstream license**, last, once `metadata.json` lists this version's scripts and assets: they are verbatim copies of upstream files, and a license such as MIT asks that its notice go with every copy. Skip it under the drift override (`{workspace_drift_status}` is `overridden`): `{source_root}` is HEAD, not the pinned commit, so the version keeps the license files and the record it holds. Otherwise use `{upstreamLicenseHelper}` (SKF's `skf-upstream-license.py` helper under the module root) and, from `{project-root}`, run it, passing `--source-root "{source_root}"` when the skill has a source tree (a docs-only skill copies nothing):

```bash
uv run {upstreamLicenseHelper} ship --package "{skill_package}" [--source-root "{source_root}"] > "{run_dir}/upstream-license.json"
```

For each script and asset `metadata.json` lists, it finds the nearest upstream license or notice file (in the copied file's folder, else the first folder above it, up to `{source_root}`, that holds one), copies it to the package root as `LICENSE-upstream` (`LICENSE-MIT-upstream`, `NOTICE-upstream` and so on), replacing a copy the earlier version carried when the upstream changed it, and records in `metadata.json`, as `upstream_files`, each copied file's upstream path and commit and the license files that go with it. When the package no longer copies any file, it removes the license files and the record an earlier version left. On exit 0, add each of its `warnings` to `warnings[]`, recorded as **Warnings go to the run log** says (a copied file with no upstream license ships without one, and the warning names it). On exit 1 (the package's `metadata.json` cannot be read, or `{source_root}` is not a folder; nothing was written), add `upstream-license-not-shipped: {the message it printed on stderr}` to `warnings[]`, recorded as **Warnings go to the run log** says. On exit 2, no JSON, or the helper is missing: HALT with status `halted-for-write-failure` (halt procedure: `phase: "write:artifact-write"`, `path: "{skill_package}"`, `reason: "<its stderr, or skf-upstream-license.py is missing; ask the bmad skill to run bmad setup skf from the project root>"`).
