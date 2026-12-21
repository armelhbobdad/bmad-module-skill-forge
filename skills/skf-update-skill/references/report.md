---
nextStepFile: 'health-check.md'
# `{skillInventoryHelper}`: used when §1b names
# the version folder a dry run would create. If the helper is missing, §1b says
# "the next patch version" instead of a folder name.
skillInventoryHelper: '{project-root}/_bmad/skf/scripts/skf-skill-inventory.py'
# SKILL.md binds `{emitEnvelopeHelper}` for every stage; read it again
# from the frontmatter when the binding was lost. §5b writes the result
# files and prints the line through it, and the warnings go to the run log
# through it.
emitEnvelopeHelper: '{project-root}/_bmad/skf/scripts/skf-emit-result-envelope.py'
# `{buildChangeManifestHelper}`: §1's `shorten-paths`.
buildChangeManifestHelper: '{project-root}/_bmad/skf/scripts/skf-build-change-manifest.py'
# The customization helper §5b's post-finalization hook runs.
resolveCustomizationHelper: '{project-root}/_bmad/skf/scripts/skf-resolve-customization.py'
---

# Step 6: Report

## STEP GOAL:

Present a comprehensive change summary showing what was updated, [MANUAL] sections preserved, confidence tier breakdown, and recommend next workflow actions in the SKF chain.

## Rules

- Focus only on reporting: the skill's files are written. This step writes only the run's result files and prints its line, through the shared emitter (§5b, and §1's no-change exit), and changes no file of the skill but through §1's `shorten-paths` call
- Present clear, actionable summary with next step recommendations
- Chains to the local health-check step via `{nextStepFile}` after completion: the user-facing summary is NOT the terminal step
- **Warnings go to the run log.** Record each warning this step adds to `warnings[]` the moment it is raised: write its text to `{run_dir}/warning.txt` with a file write (a warning can hold quotes, `$` or backticks), then, from `{project-root}`, run `uv run {emitEnvelopeHelper} record --run-dir "{run_dir}" --warning "$(cat "{run_dir}/warning.txt")"`. The halt line and the result line read warnings only from `{run_dir}/warnings.jsonl`.
- When `{emitEnvelopeHelper}` is not bound, read it again from this file's frontmatter.
- §5b's post-finalization hook runs `{resolveCustomizationHelper}`, read again from this file's frontmatter when it is not bound.

## Steps

### 1. Handle No-Change Shortcut

**If routed here from step 2 (or gap-driven.md §2) with no changes detected:**

First, from `{project-root}`, shorten the absolute source paths an older SKF recorded:

```bash
uv run {buildChangeManifestHelper} shorten-paths \
    --metadata "{skill_package}/metadata.json" \
    [--provenance-map "{provenance_map_path}"] \
    --forge-data-folder "{forge_data_folder}" \
    [--read-only] \
    > "{run_dir}/source-paths.json" \
    && uv run {emitEnvelopeHelper} record --run-dir "{run_dir}" --warnings-file "{run_dir}/source-paths.json"
```

Pass `--provenance-map` when load-baseline.md §4 bound one, and `--read-only` in a `--detect-only` or `--dry-run` run. It never halts this run: when the call fails, add `source-path-unchecked: {its first stderr line}` to `warnings[]` and go on. Then say:

"**Update Skill Report: {skill_name}**

**Status:** No changes detected

Source code matches provenance map exactly. The skill `{skill_name}` is current: no update was needed.

**Provenance age:** {provenance_age_days} days since last extraction
**Forge tier:** {tier}
**Source commit:** {source_commit_line}

**Recommendation:** No action required. Run audit-skill periodically to monitor for drift."

When `{unconsumed_test_report}` is bound (load-baseline.md §4b found a test report newer than the skill that this normal run did not apply), replace that recommendation by its `{unconsumed_test_result}`:

- `fail`: "**Recommendation:** The source has not changed, but test report `{its file name}` (fail) has not been applied to this skill. Run `@Ferris US {skill_name} --from-test-report` to repair the gaps it lists, then re-run test-skill." When `{test_report_cap}` is set (load-baseline.md §4b), say instead: "**Recommendation:** The source has not changed, and test report `{its file name}` failed on a cap: {test_report_cap}. No skill edit lifts a cap, so restore the tooling it names and re-run test-skill; when that test fails too, run `@Ferris US {skill_name} --from-test-report` to repair the gaps it lists."
- `pass-with-drift`: "**Recommendation:** The source has not changed, but test report `{its file name}` passed only under `--allow-workspace-drift`: test-skill read a workspace HEAD other than the commit this skill is pinned to. Once the workspace holds the pinned commit, re-run test-skill without `--allow-workspace-drift` before exporting."

In gap-driven mode (gap-driven.md §1 translated none of the report's gaps), replace the sentence that starts "Source code matches provenance map exactly" with "Test report `{its file name}` lists no gap update-skill repairs." (when `{run_dir}/translate.json` gives a `left_out` above 0: "Update-skill repairs none of the gaps of test report `{its file name}` this run was given. Gaps left out of this run: {left_out}."), followed by each gap it did not route (`{id}: {title} ({category}): {reason}`, with the `reason` gap-driven.md §1's `not_routed[]` gives it), and the recommendation with "Repair the listed gaps by hand, or re-run test-skill once the skill changes." (when that `left_out` is above 0, add "Run `@Ferris US {skill_name} --from-test-report` to repair the gaps left out."), followed, when `{test_report_cap}` is set, by "A cap also forced this report's FAIL ({test_report_cap}), and no skill edit lifts it: restore the tooling it names before you re-run test-skill."

For a docs-only skill (`mode` is `docs-only` in `{run_dir}/change-manifest.json`), replace the sentence that starts "Source code matches provenance map exactly" with "{docs_unchanged} of {docs_tracked} tracked documents match their recorded hashes.", or, when `docs_not_checked` is above 0, with "{docs_unchanged} of {docs_tracked} tracked documents match their recorded hashes; {docs_not_checked} could not be checked (see Warnings).", each count from that file's `counts`.

When `{source_moved}` is true, add before the recommendation: "Upstream moved to `{target_commit}`, but no file this skill tracks changed, so nothing was written and the skill stays pinned at `{source_commit}`." When `{local_drift_status}` is `overridden` (load-baseline.md §6b: a commit changed the folder's committed files, but none this skill tracks), add instead: "The folder moved to `{local_head_commit}`, but no file this skill tracks changed, so nothing was written and the skill stays pinned at `{source_commit}`. If test-skill stops with `workspace-drift`, re-run it with `--allow-workspace-drift` (a pass is then `pass-with-drift`), or check out `{source_commit}` in the folder first: that moves the whole repository the folder is in, so a skill committed to it after `{source_commit}` leaves the disk, and test-skill cannot find it, until `git -C "{source_root}" checkout -` returns the repository to where it was. If git does not have `{source_commit}`, as after a squash merge, test-skill's message says what works instead." With that sentence, leave out the recommendation "No action required. Run audit-skill periodically to monitor for drift.": the sentence says what to do. When `{local_drift_status}` is `ok` (the folder's committed files are the pinned commit's, so test-skill does not stop), keep that recommendation, and when `{local_head_commit}` does not start with `{source_commit}` (the `Source commit:` line shows an arrow to it), add before it, with no advice about a halt: "The skill stays pinned at `{source_commit}`: the folder's files are the same at `{local_head_commit}`." When `{target_ref_override}` is set and `{target_ref}` differs from `{source_ref}`, also add "**The re-pin to `{target_ref}` was not recorded**: an update records a new ref only when it writes, and `{target_ref}` changes no file this skill tracks." and add `target-ref-not-recorded: {target_ref} changes no file {skill_name} tracks; the skill still records {source_ref}` to `warnings[]`.

For a docs-only skill, when `{source_version_detected}` is set (load-baseline.md §6c bound it to the version `--target-version` or the skill brief named, above the skill's), add before the recommendation "**The move to `{source_version_detected}` was not recorded**: an update writes a new version only when a document it tracks changed, and none that it could check did." and add `target-version-not-recorded: no document {skill_name} tracks changed, so {source_version_detected} was not written; the skill stays at {version}` to `warnings[]`, with `{version}` the metadata.json `version`.

When `files_written` in `{run_dir}/source-paths.json` names a file, the two sentences above that say "so nothing was written" say "so no new version was written" instead, and "No action required. Run audit-skill periodically to monitor for drift.", also where `overridden` leaves it out, becomes "**Recommendation:** Commit or publish the rewritten {each file it names}: it needs no new test and no new export." An unconsumed test report's recommendation and the gap-driven one stay as they are.

List under **Warnings:** each warning the run recorded (`{run_dir}/warnings.jsonl`, one per line), so an interactive run, which prints no line, shows them too.

**Result files, line and hook.** A normal or gap-driven run that found no change is a finished run: write its result contract and fire the hook as §5b does, with `status: "no-changes"` in the payload and `--result-dir "{forge_version}"`, the current version's forge folder (no version was written): `version` and `previous_version` both the metadata.json `version`, `files_written` from `{run_dir}/source-paths.json` (`files_written: []` when that call failed), `error: null`, and in `result_contract` an empty `outputs` and `summary` `{"update_status": "no-changes", "exports_affected": 0, "files_modified": 0, "validation_status": "not-run"}`, with `files_modified` the number of files `files_written` names. The line carries `warnings[]` (`target-ref-not-recorded` and `target-version-not-recorded` among them). Then run `{onCompleteCommand}` as §5b says.

**A read-only run stays read-only here.** When `detect_only_mode` or `dry_run_mode` is true (detect-changes.md §4 and gap-driven.md §2 send a read-only run that finds no change here too), stage no `result_contract` and write no result file: in `{headless_mode}`, print the line as §1a does, with `status: "no-changes"` and no `--result-dir`, and never run `{onCompleteCommand}`. Those modes take no run lock, and the result files of the current version stay as the last finished run left them.

→ Load, read the full file, and execute `{nextStepFile}`: the health-check step is the true terminal step of this workflow.

### 1a. Handle Detect-Only Mode

**If `detect_only_mode` is true (routed here from detect-changes.md §5 or gap-driven.md §2):**

When gap-driven.md translated no gap, run §1's `shorten-paths` call first, with `--read-only`.

"**Update Skill Report: {skill_name} (Detect-Only Mode)**

**Status:** Detect-only (no writes)
**Source commit:** {source_commit_line}

The change manifest below describes what would be updated. No artifact was modified; re-run without `--detect-only` to apply.

{render the change manifest, read from `{run_dir}/change-manifest.json`: §2's Changes Applied table, plus the per-file detail section}

In gap-driven mode, the last row of that table is `| **Exports planned to change** | {the number of distinct `name` values in the manifest's `entries[]`, null left out} |` instead: this run wrote no map, and the provenance map still holds the number of an earlier update.

{the warnings the run recorded, read from `{run_dir}/warnings.jsonl`: **Proposed skill brief amendments (not written):** each `proposed-amendment:` one, as the decision that would amend `skill-brief.yaml`; **Warnings:** each other one}

**Recommendation:** Review the manifest; if it matches expectations, re-run `skf-update-skill` without `--detect-only` to perform the actual update."

In `{headless_mode}`, print the line as §5b says, with `status: "detect-only"` and no `--result-dir`, and with no `result_contract`: a detect-only run writes no result file and does not run `{onCompleteCommand}`. `version` and `previous_version` are both the on-disk version (detect-only does not bump), `files_written: []`, `error: null`, and `update_mode` reflects the run's mode (`normal` or `gap-driven` or `degraded`) so consumers know which detection path produced the manifest. The emitter adds the `headless_decisions[]` reconcile-scope.md's §1b / §1c and detect-changes.md's §2.2 gates recorded and the `proposed-amendment:` warnings.

→ Load, read the full file, and execute `{nextStepFile}` (health-check): even detect-only runs through the terminal health-check step.

### 1b. Handle Dry-Run Mode

**If `dry_run_mode` is true (routed here from re-extract.md §6 or gap-spot-check.md §5):**

"**Update Skill Report: {skill_name} (Dry-Run Mode)**

**Status:** Dry-run (no writes)
**Source commit:** {source_commit_line}

The change manifest below shows what was detected; re-extraction ran to compute the planned merge but neither merge nor write executed. No artifact was modified.

{render the change manifest summary AND the re-extraction summary (what merge and write WOULD have done), read from `{run_dir}/change-manifest.json` and `{run_dir}/reextract-records.json`}

{the warnings the run recorded, read from `{run_dir}/warnings.jsonl`: **Proposed skill brief amendments (not written):** each `proposed-amendment:` one, as the decision that would amend `skill-brief.yaml` (a rescope's, rule R1, among them); **Warnings:** each other one}

**Planned writes (skipped):**
- SKILL.md re-merge with re-extracted exports
- metadata.json version bump (or hold for gap-driven)
- a new version folder beside the current one, `{dry_run_version}`, holding a copy of the current package, and its forge folder with copies of the provenance map, evidence report and extraction rules (not in gap-driven mode, which writes into the current version)
- provenance-map.json update with re-extraction results
- evidence-report.md
- context-snippet.md (only if a staleness trigger fired)
- active-symlink flip (only if version changed)
- metadata.json and provenance-map.json `source_commit` → `{target_commit}` for a remote source (and `source_ref` → `{target_ref}` when `--target-ref` re-pins the skill); for a local git folder, `source_commit` → `{local_head_commit}`, the commit the folder is on, when load-baseline.md §6b bound it
- the workspace clone moved to `{target_commit}` (only when it still holds `{source_commit}`)

**Recommendation:** Review the manifest and re-extraction summary; if both match expectations, re-run `skf-update-skill` without `--dry-run` to perform the actual update."

`{dry_run_version}` names the folder the run would create, never "the next patch version" by eye: `{source_version_detected}` when load-baseline.md §6c recorded one; otherwise use `{skillInventoryHelper}` (SKF's `skf-skill-inventory.py` helper under the module root) and, from `{project-root}`, run `uv run {skillInventoryHelper} version next-patch "{version}"` with the metadata.json `version`, as merge-write.md §6b does, and take its `next_patch`. When the helper is missing or the command exits 1 or prints no JSON, say "the next patch version (it could not be computed: {the helper's `error`, or skf-skill-inventory.py is missing})". In gap-driven mode leave this line out.

In `{headless_mode}`, print the line as §5b says, with `status: "dry-run"` and no `--result-dir`, and with no `result_contract`: a dry run writes no result file and does not run `{onCompleteCommand}`. `files_written: []`, `error: null`, `update_mode` from the run; the emitter adds the decisions recorded so far (everything before merge) and the `proposed-amendment:` warnings.

→ Load, read the full file, and execute `{nextStepFile}` (health-check).

### 2. Present Change Summary

"**Update Skill Report: {skill_name}**

---

### Operation Summary

| Metric | Value |
|--------|-------|
| **Skill** | {skill_name} |
| **Forge Tier** | {tier} |
| **Mode** | {update_mode}{mode_fallback_note} |
| **Source commit** | {source_commit_line} |
| **Duration** | {step count} steps |

**`{update_mode}`** is one of `normal`, `gap-driven`, or `degraded` (mirrors the `update_mode` field of `SKF_UPDATE_RESULT_JSON`).

**`{mode_fallback_note}`** surfaces weak-signal fallbacks the workflow took silently and would otherwise be buried in the evidence report. Render it inline after the mode value when any of these conditions fire; render the empty string when none did:

- `--from-test-report` was passed but no test report was found, or the one a result file named is gone, so step 1 fell back to `normal` mode (an interactive run's fallback: a headless run halts `blocked` at `init:test-report` instead) → ` (gap-driven requested; test report missing, fell back to normal)`
- `gap-driven.md §3` skipped the workspace-drift guard because `source_root` is not a git working tree (or HEAD was unreadable) → ` (workspace-drift check skipped: {skip_reason})` where `{skip_reason}` is the helper's `skip_reason` field (`not-a-git-tree` or `HEAD unreadable`). A docs-only skill's skip adds no note: §3 runs no helper for it, so there is no `skip_reason`, and a skill with no source tree has no drift to report
- `gap-driven.md §3` accepted a drifted workspace under `--allow-workspace-drift` (`{workspace_drift_status}` is `overridden`; this row is where the report shows §3's override warning) → ` (workspace drift accepted: spot-checks read HEAD {head_short_sha}, not pinned {pinned_short_sha}; no provenance line moved or pinned)`
- load-baseline.md §6b could not reach upstream and compared the pinned commit (`{source_tree_status}` is `offline`) → ` (upstream not reached: compared the pinned commit only)`
- load-baseline.md §6b could not read `{source_commit}`, so every tracked file was re-checked (`{source_diff_status}` is `unavailable` in a source tree) → ` (file list unavailable: every tracked file re-checked)`
- verify-publish.md §9 left the workspace clone where it was (`{advance_status}` is `skipped`) → ` (source clone not moved: {advance_skip_reason})`
- Several fired: concatenate the parenthetical notes with `; ` between them

### Changes Applied

| Category | Count |
|----------|-------|
| Files modified | {count} |
| Files added | {count} |
| Files deleted | {count} |
| Files moved/renamed | {count} |
| **Total exports affected** | {count; when this run wrote the map, in gap-driven mode and for a docs-only skill the `exports_affected` it holds} |

{when the change manifest's `category_d` lists a document: **Tracked documents changed upstream:** each `docs_modified` path (modified) and `docs_deleted` path (deleted)}

{when step 2 wrote `{run_dir}/new-files.json`: **New scripts and assets:** {the length of its `new_files[]`} new; set aside: {the length of `tracked_code[]`} code files the map cites, {the length of `out_of_scope[]`} outside the brief's scope, {the length of `intent_none[]`} of a kind whose intent is `none` (counted from the lists, never from `stats`)}

{in gap-driven mode, when gap-driven.md §1 left gaps unrouted: **Not repaired by this run:** each `{id}: {title} ({category}): {reason}`, with the `reason` gap-driven.md §1's `not_routed[]` gives it}

{in gap-driven mode, when `{run_dir}/translate.json` gives a `left_out` above 0: **Left out of this run:** {left_out}. The test report now counts as applied, so a plain update no longer offers it: repair the gaps left out with `--from-test-report`, or run Test Skill again}

{when `{run_dir}/evidence-records.jsonl` holds a `structural_fix`, `metadata_patch`, `metadata_patch_outcome` or `reclassified` line: **Repairs applied:** each `structural_fix` as `{summary} at {file}:{line}`, each `metadata_patch` as `{summary}` with each field of its `set` and that field's `metadata_patch_outcome` lines (`applied`, `left-out` or `dropped`, with the `why`), and each `reclassified` export as `{export} (internal-unreachable)`}

### Export Changes

| Change Type | Count |
|-------------|-------|
| Updated (signature/type change) | {count} |
| Added (new exports) | {count} |
| Removed (deleted exports) | {count} |
| Moved (file relocated) | {count} |
| Renamed (identifier changed) | {count} |

{if `{provenance_spot_check_warnings}` is non-empty: **WARN, provenance entry left for a person to decide (write.md §3):** {each `export_name: outcome`}}

### Confidence Tier Breakdown

| Tier | Count | Description |
|------|-------|-------------|
| T1 | {count} | AST-verified structural extraction |
| T1-low | {count} | Read by eye, at any tier (`extraction_method: source-read`) |
| T2 | {count} | QMD-enriched semantic context |

{if `{provenance_relabels}` is non-empty: **Relabeled to match extraction_method (write.md §3b):** {export names}{; **WARN, no node kind found:** {export names}}}

### [MANUAL] Section Preservation

| Metric | Count |
|--------|-------|
| Sections preserved | {count} |
| Conflicts resolved | {count} |
| Orphans kept | {count} |
| Orphans removed | {count} |
| **Integrity** | {VERIFIED / count issues} |"

### 3. Present Validation Findings

Read the Validation Summary write.md recorded for this update in `{forge_version}/evidence-report.md`: `[MANUAL] integrity` from write.md §1's `manual-verify` verdict, `Confidence tiers` from §3b's relabels, `Provenance` from verify-publish.md §6, and `Spec compliance`, `Diff` and `Security` from verify-publish.md §7.

**If any row is WARN or FAIL:**

"### Validation Findings

| Check | Status | Issues |
|-------|--------|--------|
| Spec compliance | {PASS/WARN/FAIL/SKIP} | {count} (quality score {score}/100) |
| [MANUAL] integrity | {PASS/FAIL} | {count} |
| Confidence tiers | {PASS/WARN} | {count} |
| Provenance | {PASS/WARN/SKIP} | {count} |
| Diff | {SKIP, or new and fixed counts} | {new} |
| Security | {PASS/WARN/SKIP} | {count} |

{List specific findings if WARN or FAIL}"

**Otherwise:** "### Validation: All checks passed{, with each SKIP row and its reason}."

### 4. Show Files Updated

"### Files Written

| File | Status |
|------|--------|
| `{skill_package}/SKILL.md` | Updated |
| `{skill_package}/metadata.json` | Updated |
| `{forge_version}/provenance-map.json` | Updated |
| `{forge_version}/evidence-report.md` | Appended |

Where `{skill_package}` = `{skills_output_folder}/{skill_name}/{version}/{skill_name}/` and `{forge_version}` = `{forge_data_folder}/{skill_name}/{version}/`: the new version's folders merge-write.md §6b created (the current version's in gap-driven mode), beside the unchanged previous version (see `knowledge/version-paths.md`)."

### 5. Workflow Chaining Recommendations

"### Next Steps

Based on the update results:"

**If all validations passed:**
"- **audit-skill**: Run to verify the update resolved known drift
- **export-skill**: Package the updated skill for distribution
- **test-skill**: Run test suite against the updated skill"

When `{run_dir}/warnings.jsonl` holds a `workspace-clone-not-updated:` line, add: "- test-skill stops with `workspace-drift` until `{workspace_clone}` holds `{target_commit}` (the clone was not moved: {the reason that warning names}). Another skill built from this repository may need the clone where it is; when none does, move it yourself with `git -C "{workspace_clone}" fetch --depth 1 origin {target_commit}` and then `git -C "{workspace_clone}" checkout --detach {target_commit}`, which stops rather than overwrite a local change, and re-run test-skill." Leave out the sentence that names the two commands when that reason is `not-a-clone` or `clone-failed`: there is no SKF clone to move. When that reason is `checkout-interrupted`, keep the fetch and name `git -C "{workspace_clone}" checkout --force --detach {target_commit}` in place of the plain checkout: the time limit stopped the update's own checkout part way, so the clone may hold files of both commits, which stop a plain checkout, and it had no local changes when that checkout began. The fetch stays because no ref keeps that commit in the clone, so git may have pruned it by the time the commands run. Name these commands even though test-skill's own message names some: that message does not say that another skill may need the clone where it is, and where the clone already holds `{target_commit}` it names a checkout of a branch `{source_ref}`, which does not reach that commit.

**If validation warnings/failures exist:**
"- **audit-skill**: Run to identify remaining issues
- Review validation findings above before exporting"

When `{test_report_cap}` is set, add to either list: "- test-skill fails again until the tooling the last test report's cap names is restored ({test_report_cap}): no skill edit lifts a cap."

**If triggered by audit-skill chain:**
"- **audit-skill**: Re-run to verify CRITICAL/HIGH drift resolved
- **export-skill**: Package once audit confirms clean state"

### 5b. Result Contract

The shared emitter writes the result contract and prints the line; never type either. Stage the payload in the run folder, from the files this run wrote rather than from memory (`{run_dir}/change-manifest.json` for the counts, but in gap-driven mode and for a docs-only skill the `exports_affected` that `{forge_version}/provenance-map.json` holds, which write.md §3 wrote: the exports this repair changed, each once however many gaps name it, or the records the docs-only update applied, a number its change manifest does not give; the artifacts write.md wrote for `files_written`, the Validation Summary §3 read for `validation_status` and for `security_result`, the first word of its `Security` row with `PASS` as `pass`, `WARN` as `warn` and `SKIP` as `skipped`, left out of the payload and its `summary` when that row is missing or starts with another word; §1, §1a and §1b run no scan and leave `security_result` out):

```bash
cat > "{run_dir}/result-context.json" <<'SKF_JSON'
{"status": "success", "skill_name": "{skill_name}", "version": "{new_version}", "previous_version": "{baseline_version}", "update_mode": "{update_mode}", "security_result": "<pass, warn or skipped>", "files_written": [<each artifact write.md wrote and verified: SKILL.md, references (when this run wrote, added or removed a references/*.md file, as the files on disk show), metadata.json, provenance-map.json, evidence-report.md, context-snippet.md, active-symlink>], "error": null,
 "result_contract": {"skill": "skf-update-skill", "status": "success", "outputs": [{"type": "skill", "path": "<each modified file's path>"}], "summary": {"update_status": "success", "exports_affected": <total_export_changes, or in gap-driven mode and for a docs-only skill the map's exports_affected>, "files_modified": <the files written>, "validation_status": "<passed, warnings or failures>", "security_result": "<pass, warn or skipped>"}}}
SKF_JSON
```

**On-complete disclosure.** When `{onCompleteCommand}` is not bound, bind it first as this step's hook does. When it is non-empty, and `detect_only_mode` and `dry_run_mode` are both false (a read-only run never runs the hook), name it among the run's warnings before the emitter runs, as {project-root}/_bmad/skf/scripts/shared/references/on-complete-disclosure.md section 1 says, so the line and the result file say a hook is set.

Then, from `{project-root}`, create the version's forge folder and run the emitter with the run folder and that folder. The emitter writes result files only into a folder that exists, and §1's no-change exit may find none when the skill's provenance map is still flat; a folder that cannot be created leaves a `result_file_write_failed` warning, so the hook does not run:

```bash
mkdir -p "{forge_version}" || uv run {emitEnvelopeHelper} record --run-dir "{run_dir}" --warning 'result_file_write_failed: cannot create the version forge folder'
uv run {emitEnvelopeHelper} emit --workflow skf-update-skill --run-dir "{run_dir}" --result-dir "{forge_version}" < "{run_dir}/result-context.json"
```

It writes the per-run record `{forge_version}/update-skill-result-{YYYYMMDD-HHmmss}.json` (UTC, the time from the clock; `-2`, `-3` appended when a run already took that second's name) and its copy `{forge_version}/update-skill-result-latest.json` (the record of the last run whose emitter wrote this copy, at a stable path: a copy, not a symlink; a caller reads its own run's `SKF_UPDATE_RESULT_JSON` line), each the `result_contract` with the run's `timestamp`, `run_id`, `headless_decisions` and `warnings` stamped in (see `shared/references/output-contract-schema.md`). It folds the run's decision log and warnings in `{run_dir}` into the line, checks it against the module root's `schemas/skf-update-result-envelope.v1.json` and prints it:

```
SKF_UPDATE_RESULT_JSON: {"skf_update": {"status": "success", "skill_name": ..., "version": ..., "previous_version": ..., "update_mode": ..., "files_written": [...], "headless_decisions": [...], "warnings": [...], "error": null}}
```

In `{headless_mode}`, bind `{result_envelope_line}` to that line and do not display it here: the shared health check displays it verbatim as the run's last line. An interactive run runs the command for its result files and need not show the line. When the emitter exits non-zero and its `message` names the payload, fix the payload once and run it again; a write it could not make adds `result_file_write_failed` to the line's `warnings[]`. When the emitter exits non-zero and no retry applies, or fails again, or `{emitEnvelopeHelper}` is missing, this run has no result contract: display its `message` (or that the emitter is missing), bind no `{result_envelope_line}` when the run is interactive, when the emitter is missing or when the failure line below fails too, and skip the hook as below.

A headless run whose emitter exists then prints a failure line in place of the result line, so a pipeline learns why the run has none. From `{project-root}`, run `emit-halt` with the values staged in `{run_dir}/result-context.json` and with no `--result-dir` (with one, `emit-halt` would overwrite `update-skill-result-latest.json`):

```bash
uv run {emitEnvelopeHelper} emit-halt --workflow skf-update-skill --run-dir "{run_dir}" <<'SKF_JSON'
{"status": "halted-for-write-failure", "phase": "report:result-contract", "path": "{forge_version}", "reason": "result-contract-not-written: <the emitter's message>", "skill_name": "{skill_name}", "version": "<the staged version>", "previous_version": "<the staged previous_version>", "update_mode": "<the staged update_mode>", "files_written": [<the staged files_written>]}
SKF_JSON
```

Leave `files_written` out when the emitter's message names it (the line then holds `[]`), and write each value as a JSON string, as init.md's halt procedure does: escape `"` and `\`, and write every path with `/`. Bind `{result_envelope_line}` to the line it prints and do not display it here: the shared health check displays it as the run's last line. When it exits non-zero or prints no line, bind nothing. Either way the run has no result contract (`emit-halt` writes none, even when it exits 0): skip the hook with the no-result-contract line below, then go on to §6. The failure line undoes nothing: what this run wrote stays in place.

- `status`: `"success"` here; §1 stages `"no-changes"`, §1a `"detect-only"` and §1b `"dry-run"`; the failure line above prints `"halted-for-write-failure"` at `error.phase` `report:result-contract`; a halt prints its own `halted-for-*` or `blocked` line through its step's halt procedure and never reaches this step. The full enum lives in the schema.
- `files_written[]`: `references` stands for every `references/*.md` file of the package this run wrote, added or removed, one value however many: merge-write.md §6b's merge, at any priority, verify-publish.md §6's provenance fixes and verify-publish.md §7's body split. Read it from the files on disk, never from memory: a `references/` path in the `files_written[]` verify-publish.md §6's provenance `fix` printed; a file the `Body split` row lists in this run's `## Update Operation` section of `{forge_version}/evidence-report.md`, the one write.md §4 appended, never an earlier update's; outside gap-driven mode, a `references/*.md` file that `{skill_package}` and the previous version's package (`{skill_group}/{baseline_version}/{skill_name}/references/`) do not hold alike, one lacking it or the two differing; in gap-driven mode, which repairs the version in place, a file in `{run_dir}/references/`, where merge-write.md §6b staged each one it wrote, a path `{run_dir}/references-removed.txt` lists, or a `references/` path in the `files_written[]` of `{run_dir}/citation-moves.json`, where merge-write.md §6b moved citations in place.
- `headless_decisions[]`: the gate decisions this run recorded in its decision log, which the emitter folds into the line, each `{gate, default_action, taken_action, reason, evidence?}` with a `gate` from the schema's gate enum (`headless_decisions[].gate` in the module root's `schemas/skf-update-result-envelope.v1.json`). Empty when no gate auto-resolved.
- `error`: null on every exit this step prints except the failure line above, which carries `{phase: "report:result-contract", path, reason}`. A halt's line carries `{phase, path?, reason}`, and pipelines branch on `error !== null` for non-zero exit semantics.
- `warnings[]`: every entry of `{run_dir}/warnings.jsonl`, which the emitter folds into the line; the schema's `warnings` description names each kind. One decides the hook below: `result_file_write_failed` (a result file the emitter could not write; the hook then does not run).

**Post-finalization hook.** When `{onCompleteCommand}` is not bound, bind it to the `workflow.on_complete` value this prints, or to the one in `{skill-root}/customize.toml` when the resolver cannot run:

```bash
uv run {resolveCustomizationHelper} --skill "{skill-root}" --project-root "{project-root}" --key workflow.on_complete
```

A finished run, this one or §1's no-change exit, fires the hook; `--detect-only`, `--dry-run` and a halt never do (customize.toml says so). If `{onCompleteCommand}` is non-empty, the emitter exited 0 and the line's `warnings[]` hold no entry that starts with `result_file_write_failed` (the emitter wrote both result files), invoke it:

```bash
{onCompleteCommand} --result-path="{forge_version}/update-skill-result-latest.json"
```

The line has no `result_path`: any `result_file_write_failed` entry means this run's `update-skill-result-latest.json` was not written, since the emitter stops at the first write that fails. An interactive run reads the line for this check without displaying it. When `{onCompleteCommand}` is non-empty but the hook does not run, skip it and say why:

- The run has no result contract (above): "on_complete skipped: no result contract was written ({the reason})".
- The line holds such an entry: "on_complete skipped: `update-skill-result-latest.json` was not written."

The hook never gets a `-latest` copy this run failed to write.

Run it from `{project-root}` with a bounded timeout (default 60s). On success, log an Info note and continue; on non-zero exit, timeout, or any failure, tell the user in one line with the reason (the line and the result files are written before the hook runs, so they cannot carry its failure) and continue. The hook must never fail the workflow: it is integration glue (notify a CI router, chain audit/export/test) orthogonal to the update outcome. Empty `{onCompleteCommand}` = no-op, no log entry.

**Say that it ran.** Once the hook has run, display the line {project-root}/_bmad/skf/scripts/shared/references/on-complete-disclosure.md section 2 gives.

### 6. Chain to Health Check

Once the change summary has been presented, the files-written list displayed, and the result contract saved, load, read the full file, and execute `{nextStepFile}`. The health-check step is the true terminal step; do not stop at the report even though it reads as final.

