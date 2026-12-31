---
nextStepFile: 'generate-snippet.md'
findTestReportHelper: '{project-root}/_bmad/skf/scripts/skf-find-test-report.py'
atomicWriteHelper: '{project-root}/_bmad/skf/scripts/skf-atomic-write.py'
---

# Step 1: Load Skill

## STEP GOAL:

To load the target skill's artifacts, validate they meet agentskills.io spec compliance, parse export flags, and confirm with the user before snippet generation starts.

## Rules

- Focus only on loading, validating, and confirming the skill; this is read-only, except the flat-to-versioned migration in §2
- Do not write any output files yet: step 3 writes them, after its own gate, or, with passive context off, which skips that gate, after §6's [C]
- Every HALT names its exit code, `halt_reason` and phase; in headless mode it first emits its envelope as `references/result-envelope.md` states

## MANDATORY SEQUENCE

### 1. Parse Export Arguments

"**Starting skill export...**"

Determine the skill(s) to export and any flags.

**Read the export manifest** on every run, through the helper, which returns it in the v2 shape whatever is on disk (an absent file reads as an empty `exports`), so a manifest that does not parse stops the run here, before any later step reads it:

```bash
uv run {manifestOpsHelper} "{skills_output_folder}" read
```

On `status: "error"` (the file does not parse), HALT (exit code 3, `halt_reason: "resolution-failure"`, phase `load-skill §1`): "**Export manifest is corrupt** at `{skills_output_folder}/.export-manifest.json`: {error}. Fix or remove the file, then re-run."

**With `--version`**, use `{atomicWriteHelper}` (SKF's `skf-atomic-write.py` helper under the module root) now, before the skill-selection prompt below, as On Activation resolves the helpers every run needs before any prompt: step 3 §9b runs it, and only a `--version` run needs it. When it is missing, HALT (exit code 4, `halt_reason: "context-rebuild-failed"`, phase `load-skill §1`): "`skf-atomic-write.py` is missing. Nothing was changed. Ask the bmad skill to run `bmad setup skf` from the project root."

**Skill Path Discovery (version-aware; see `knowledge/version-paths.md`):**
- If user provided one or more skill names or paths as arguments, use that list directly
- **Headless guard:** if no explicit skill and no `--all` were passed and `{headless_mode}` is true, HALT (exit code 2, `halt_reason: "input-missing"`, phase `load-skill §1`): a non-interactive run cannot answer the skill-selection menu; the operator must pass an explicit `skill_name` or `--all`.
- Otherwise (no explicit skill), list the skills SKF can export through the inventory helper, passing `--all` only when the run's `--all` flag was passed:

  ```bash
  uv run {skillInventoryHelper} exportable "{skills_output_folder}" [--all]
  ```

  The helper leaves out every skill whose active version the export manifest marks deprecated (deprecated skills are excluded from all exports, and a v1 manifest's `deprecated: true` reads the same) and every folder SKF did not generate that the manifest does not list, so this step filters nothing by hand.
  - **`--all`:** `skill_batch` ← every `skills[].name`: the manifest's skills once it lists any, else, on a first export (no manifest, or an empty `exports`), every SKF skill on disk.
  - **Interactive (no `--all`):** offer every `skills[]` entry by name: the manifest's skills, and each SKF skill on disk it does not list yet (a flat SKF skill that §2 migrates, or a versioned skill with an SKF marker and an `active` link).
  - Bind `{not_skf_output}` ← `not_skf_output` and `{deprecated}` ← `deprecated`. Display each line below once, and only when its list is not empty: "Skipped (not SKF output): {not_skf_output}" and "Skipped (deprecated in the export manifest): {deprecated}".
  - A non-zero exit (an export manifest the helper cannot read, or a `{skills_output_folder}` that is not a folder) is a HALT (exit code 3, `halt_reason: "resolution-failure"`, phase `load-skill §1`) with the helper's `error`.
- If multiple skills are found, present the list and accept either a single selection or a comma-/space-separated multi-selection (e.g. `1, 2, 3` or `all`)
- If no skills found (`skills` is empty), HALT (exit code 3, `halt_reason: "resolution-failure"`, phase `load-skill §1`): "No skills found in {skills_output_folder}/. Run create-skill first."

Store the resolved selection as `skill_batch`: a list of one or more skill names. `len(skill_batch) > 1` activates multi-skill mode (see §1c below).

**Flag Parsing:**
- `--all` flag: Check if provided. When true and no explicit skill list was given, `skill_batch` is every `skills[].name` of the `exportable --all` call above.
- `--context-file` flag: Check if explicitly provided (CLAUDE.md, .cursorrules, or AGENTS.md); `references/invocation-contract.md` lists it.
- `--dry-run` flag: Check if provided. Default: `false`
- `--version` flag: Check if provided, and bind `{requested_version}` ← its value, else null. It names an earlier version of the one skill to make active again: §2 resolves that version, and step 3 §9b points the `active` link at it before the manifest records it. When `{requested_version}` is set:
  - With `--all`, or when `len(skill_batch) > 1`, HALT (exit code 3, `halt_reason: "resolution-failure"`, phase `load-skill §1`): "**`--version` restores one skill at a time.** Name one skill with `--version <v>`, without `--all`, then re-run."

**Context File Resolution:**

Map the `ides` list of SKF's config (On Activation's `ides`) to the context files through the helper, which holds the IDE mapping of `shared/data/ide-context-files.json` and its rules: one target per context file with the first configured IDE's skill root, one for two names of one file (a `CLAUDE.md` that is a link to `AGENTS.md`), AGENTS.md with `.agents/skills/` for an IDE the mapping does not list (with a warning) and for an empty list (with a note):

```bash
uv run {rebuildManagedSectionsHelper} resolve-targets --ides='{ides}' --project-root "{project-root}"
```

`{ides}` is the comma-joined `ides` list. Store `targets` as `target_context_files` (each entry `{context_file, skill_root, skill_roots, ides}`), bind `{other_context_files}` ← `other_context_files` (the known context files no configured IDE maps to, which step 3 §3b checks for a stale section), and display each `warnings[]` and `notes[]` line (a `warnings[]` line under code `unknown_ide`, but the one about two names of one file under code `shared_context_file`; with `--context-file`, leave that one out here, since the call below gives it for the file it names).

If `--context-file` was passed (CLAUDE.md, .cursorrules or AGENTS.md), run the call again with `--context-file='{context-file}'` added and store its `targets` as `target_context_files` instead: that file alone, with the skill root of the first configured IDE that maps to it or to another name of it, else the one the mapping gives that file. Keep in `{other_context_files}` only the files this call's `other_context_files` lists too, so no name of that file stays in it, and display the call's `notes[]` (it names the configured IDEs this run leaves out) and its warning about two names of one file, if it gives one, under the code above.

A non-zero exit (an unknown `--context-file` value, or an IDE mapping the helper cannot read) is a HALT (exit code 3, `halt_reason: "resolution-failure"`, phase `load-skill §1`) with the helper's `error`.

"**Skill(s):** {skill-batch-list} ({N} total)
**Context file(s):** {context-file-list} (skill root: {skill-root-list})
**Dry Run:** {yes/no}"

### 1b. Snippet Root

**Skip this if `snippet_skill_root_override` is set in SKF's config**: the authoring-repo override already decides every `root:` path (see the override rules in `shared/references/managed-section-format.md`). Skip it too when `{passive_context}` is false: this run writes no snippet and no managed-section row, so no `root:` path is chosen.

**Otherwise:** load `references/preflight-snippet-root-probe.md` and follow it. It asks the layout question when no earlier export chose a snippet root, takes the mismatch gate when an earlier export's root differs from the IDE mapping, and states each one's headless default. It returns here on its fast path, after the layout question's [I], or after the mismatch gate's (b) or (d), where (d) binds `{snippet_skill_root_override}` for this run; continue at §1c.

### 1c. Multi-skill Mode (when `len(skill_batch) > 1`)

**If `len(skill_batch) == 1`:** single-skill mode: every section below runs once, on the one skill. Skip this subsection.

**If `len(skill_batch) > 1`:** step 1 follows these rules, and each later stage's Rules state its own:

- §2 to §5 run for each skill in `skill_batch`, in order, and §5 shows every skill in one table, a row per skill, so §6 asks once for the whole batch.
- The batch is one unit of work, never a per-skill sweep: when any skill fails §2 (an export-gate FAIL, no version to export, or a flat folder §2 refuses as `not-skf-output`), HALT as §2 states for that skill, so no skill of the batch is exported. A partial export would leave the manifest and the managed sections half updated.

### 2. Load and Validate Skill Artifacts

The inventory helper chooses the version to export and binds its paths by the Reading Workflows rules of `knowledge/version-paths.md` (the Manifest-lag guard included), so this step never reads the export manifest or the `active` link by hand. Run:

```bash
uv run {skillInventoryHelper} resolve "{skills_output_folder}" --skill '{skill-name}' --forge-data-folder "{forge_data_folder}" [--version '{requested_version}']
```

Pass `--version` only when §1 bound `{requested_version}`. Bind from its `resolve` object `{resolved_version}` ← `chosen_version`, `{resolved_skill_package}` ← `skill_package`, `{forge_version}` ← `forge_version` (the version's forge folder) and `{forge_provenance_map}` ← `paths.provenance_map.path` (that folder's `provenance-map.json`, else the flat copy, else null), whose entries let step 2's api ranking keep a name metadata.json `exports` does not list, and whose `export_type` gives step 2 the `()` of an api name new to the line. Log each `resolve.errors` entry, and `resolve.manifest_error` when it is set, as an Info note, then act on `reason`:

**`requested`** (a `--version` run): `resolve` takes the version as given, so check it here. Bind `{replaced_version}` ← `symlink_target`, else `active_version`: the version this run makes `{requested_version}` active in place of. When `skill_package_exists` is false, or no `versions` entry of `{requested_version}` has `on_disk` true (`active` and a `.skf-` folder are not version folders), or the `versions` entry of `{requested_version}` has `status` `"deprecated"` (deprecated versions are never exported), HALT (exit code 3, `halt_reason: "resolution-failure"`, phase `load-skill §2`): "**v{requested_version} of `{skill-name}` cannot be made active:** {it has no package at `{resolved_skill_package}` / it is not a version folder of `{skill-name}` / the export manifest marks it deprecated}. Versions it can restore: {restorable}. Re-run with one of them, or without `--version`." `{restorable}` lists the `version` of each `versions` entry whose `on_disk` is true and whose `status` is not `"deprecated"`, comma-joined, else `none`. Otherwise continue, and emit the Info note "Restoring v{requested_version}: step 3 points the `active` link at it and records it as the manifest's active_version, in place of v{replaced_version}.", without its last clause when `{replaced_version}` is null or equals `{requested_version}`.

1. `manifest-and-link`, `manifest` or `link`: the export manifest or the `active` link names the version, and its package is on disk. Continue.
2. `manifest-lags-link` (the Manifest-lag guard): the `active` link names a version the manifest has not caught up with, as when a create or update run flipped `active` after the last export (the SS→TS→EX order). Continue with the link's version, and emit the helper's `detail` as an Info note, followed by "Exporting v{resolved_version}: the manifest's active_version advances to it on this export." Step 3 publishes the version in `{resolved_skill_package}/metadata.json`, so the manifest catches up here.
3. `flat-layout`: fall back to the flat path `{skills_output_folder}/{skill-name}/`, where `SKILL.md` sits at the skill folder root with no version folder yet. Check that SKF generated it before anything moves:
   - Run `uv run {skillInventoryHelper} "{skills_output_folder}" --skill '{skill-name}'`, and bind `{group_flat_skf}` ← `skills[0].flat_skf` and `{group_errors}` ← `skills[0].errors`.
   - **`{group_flat_skf}` is true:** if `--dry-run` is set, do not migrate: use the flat folder as the resolved path (the `skill_package` bound above; `{resolved_version}` and `{forge_version}` stay null) and note "would migrate {skill-name} to the versioned layout". Otherwise run `uv run {skillInventoryHelper} migrate "{skills_output_folder}" --skill '{skill-name}' --forge-data-folder "{forge_data_folder}"` and show its `message` as an Info note, then run the `resolve` command above again and bind its values anew: they now name the version folder. When `migrate` exits 1, HALT as item 5 says, with its `error`.
   - **Otherwise** (`{group_flat_skf}` is false, the status is not `ok`, or `skills[]` has no entry): do not migrate. HALT before anything moves, with `halt_reason: "not-skf-output"` and this message: "**`{skill-name}` is not SKF output: nothing was moved.** `{skills_output_folder}/{skill-name}/SKILL.md` has no SKF marker in the `metadata.json` beside it, so SKF will not move or export it. A shared `{skills_output_folder}` is supported: SKF leaves the skills it did not generate alone, so manage `{skill-name}` yourself. Only if `{skills_output_folder}` holds a module's own source rather than skills, set `skills_output_folder` under `[modules.skf]` in `{project-root}/_bmad/custom/config.toml` to a folder of its own, move your SKF skills there and re-run `/skf-init-forge`." When there is another reason, show it in place of the marker sentence: `{group_errors}` when it is non-empty (for example, the folder is a link, which SKF never moves), or the helper's `error` when the status is not `ok`. HALT with exit code 3 and phase `load-skill §2`.
4. `missing`, `newest-on-disk`, or the helper stops with `SKILL_NOT_FOUND` or `DIR_NOT_FOUND`: no version named for export is on disk. `newest-on-disk` means version folders exist but neither the export manifest nor a working `active` link names one, and export publishes only a version one of them names. HALT (exit code 3, `halt_reason: "resolution-failure"`, phase `load-skill §2`): "**`{skill-name}` has no version to export.** {the helper's `detail`, or its `error`}. Run create-skill first, or, to export a version folder already on disk, re-run with `--version <version>`, which points `active` at it."
5. Any other error, or no JSON: HALT (exit code 3, `halt_reason: "resolution-failure"`, phase `load-skill §2`) with the helper's message.

Every later step reads the skill from `{resolved_skill_package}`.

The export gate below reads what §3 and §5 show: `metadata.json` and `SKILL.md`, each a high issue when it is missing, and the files under `references/`. Step 2 reads the prior `context-snippet.md` itself.

**Validation (the export gate):**

Run the export gate against the resolved package:

```bash
uv run {validateOutputHelper} "{resolved_skill_package}" --export-gate
```

The script emits one JSON verdict. Read `result` (PASS/FAIL), `export_status` (READY/WARNINGS/NOT_READY), the issue arrays under `validation.metadata.{issues,enum_issues,recommended_missing}` and `validation.crossref_7b.{missing,orphans}`, and `validation.crossref_7b.{heading,heading_line}`, the Section 7b heading the gate matched and its line in SKILL.md, and `package`, the metadata fields and the reference count §3 binds. **Retain this JSON as the export verdict**: §5 renders each skill's package status from it without re-deriving the checks.

**If `result` is `FAIL` / `export_status` is `NOT_READY`** (any high-severity issue in `validation.*`):
"**Export cannot proceed for `{skill-name}`.** Missing or invalid: {list the high-severity issue messages from the script's `validation.metadata.{issues,enum_issues}` and `validation.crossref_7b.missing`}
{when `validation.crossref_7b.missing` is not empty:} Section 7b is the `{validation.crossref_7b.heading}` heading at line {validation.crossref_7b.heading_line} of `{resolved_skill_package}/SKILL.md`.
Fix each one in the package: add the file Section 7b names or correct its path there, and give `metadata.json` the field or value the message names, or run update-skill (create-stack-skill for a stack skill) or create-skill to rebuild the skill. Then re-run the export."
Then HALT (exit code 3, `halt_reason: "resolution-failure"`, phase `load-skill §2`).

### 3. Read Skill Metadata

Bind from the verdict's `package` object, which the gate read from `metadata.json` and `references/` (a field `metadata.json` lacks is null):

- `{name}` ← `package.name`, `{version}` ← `package.version` and `{generation_date}` ← `package.generation_date`, when the skill was last generated
- `{skill_type}` ← `package.skill_type` (`single` or `stack`) and `{source_authority}` ← `package.source_authority` (`official`, `internal` or `community`)
- `{confidence_tier}` ← `package.confidence_tier`: for a single skill, the forge tier it was compiled at (Quick/Forge/Forge+/Deep); for a stack, the dominant confidence tier of its libraries (T1/T1-low/T2/T3), with the forge tier in `{forge_tier}` ← `package.forge_tier` (an older stack may hold its forge tier in `confidence_tier` instead, which the export gate reports as a low warning)
- `{exports_count}` ← `package.exports_count` and `{top_exports}` ← `package.top_exports`, the first 5 export names
- `{references_count}` ← `package.references_count`, the files under `references/` at any depth
- For a stack, `{components_count}` ← `package.components_count`, its libraries, and `{integrations_count}` ← `package.integrations_count`, its integration pairs

### 4. Check Forge Configuration

Read `{passive_context}`, which SKILL.md's On Activation bound from the preferences file (true when the file or its `passive_context` key is absent), so this step loads no file:
- If `passive_context: false` (`{passive_context}` is false), note that steps 2 and 3 skip the snippet and the context files; step 3 still records the export in the manifest

### 4b. Check Test Report (Quality Gate)

The shared helper finds the newest finished test report of the version §2 chose. Use `{findTestReportHelper}` (SKF's `skf-find-test-report.py` helper under the module root) and run:

```bash
uv run {findTestReportHelper} find --forge-data-folder "{forge_data_folder}" --skill-name='{skill-name}' [--version='{resolved_version}']
```

Pass `--version` with the `{resolved_version}` §2 chose, never the manifest's `active_version`, which lags a version created or updated since the last export; leave it out when `{resolved_version}` is null (a flat skill in a dry run). Build the message from its JSON, leaving out each `({score}%)` and `(score: {score}%)` clause below when its `score` is null (a report that records no score, as §5's Test column leaves it out), and display each `warnings[]` line as it is (code `test_report_warning`):

- `status: "found"`: name the report the helper picked, the file name of its `path` (for example `test-report-my-base-ui-20260507T050917Z-487606-9b2f.md`), so an operator can open it from the log, with its verdict by `testResult`:
  - `pass`: note "Last test: **PASS** ({score}%)"
  - `fail`: warn (code `test_report_fail`) "**Warning:** This skill failed its last test (score: {score}%). Consider running `@Ferris TS` and addressing gaps before export."
  - `pass-with-drift`: warn (code `test_report_pass_with_drift`) "**Warning:** This skill passed its last test only with `--allow-workspace-drift` (score: {score}%), against source that differs from its pinned commit. Re-test it against the pinned commit before export."
  - `inconclusive`: warn (code `test_report_inconclusive`) "**Warning:** This skill's last test was inconclusive (score: {score}%). Review the report before export."
  - no `testResult` (a result file that records no verdict): warn (code `test_report_no_verdict`) "**Note:** This skill's last test report records no verdict. Review the report, or run `@Ferris TS` again, before export."
- `status: "not-found"`: warn (code `test_report_not_found`) "**Note:** No test report found for this skill. Consider running `@Ferris TS` before export to verify completeness." When its `skipped[]` is not empty, add to that note "Skipped as unfinished: {the file name of each `skipped[]` entry's `path`}. Open one to check it when you expected a finished report."

If the helper is missing, or it exits non-zero, warn (code `test_report_unchecked`) "**Note:** SKF could not check this skill's test report: {reason}." instead.

Bind `{test_report_path}` ← its `path` when `status` is `"found"`, else null (a helper that is missing or fails included): generate-snippet §3a drops each gotcha a finding of that report shows wrong.

When its `last_halt` is set, the skill's last Test Skill run halted before a verdict (an `indeterminate-surface` halt records itself, and the helper reads it), so a test did run: warn (code `test_report_halted`) "**Note:** This skill's last test halted before a verdict: {last_halt.halt_reason} (at {last_halt.phase}). It said: {last_halt.reason} Fix what it names and run `@Ferris TS` again before export." Put a period after `{last_halt.reason}` when it does not end with one (the library halt's message ends on a list item), so the next sentence does not run on, and leave out its `It said:` sentence when `last_halt.reason` is null. With `status: "not-found"` this note replaces the not-found note's own two sentences and keeps its `skipped[]` addendum after it; with `status: "found"` the halt came after that report, and the note follows its verdict.

Continue to §5 regardless: this is advisory, not blocking.

### 5. Present Skill Summary

Use the export-gate JSON §2 retained for each skill. Only when it is not in context, run `uv run {validateOutputHelper} "{resolved_skill_package}" --export-gate` again: the same package gives the same verdict. §2 halts on `NOT_READY`, so `export_status` is `READY` or `WARNINGS` here.

Display one table, a row per skill in `skill_batch`, then the configuration once and one question:

"**{N} skill(s) loaded and validated.**

| # | Name | Version | Type | Authority | Confidence | Exports | References | Generated | Test | Package |
|---|---|---|---|---|---|---|---|---|---|---|
| {i} | {name} | {Version} | {Type} | {source_authority} | {Confidence} | {Exports} | {References} | {generation_date} | {Test} | {export_status} |

{For each skill whose `export_status` is `WARNINGS`:}
**Warnings for {name}** (none of them stops the export): {its Warnings, joined with `; `}

**Export Configuration:**
| Setting | Value |
|---------|-------|
| **Context File(s)** | {context-file-list} (skill root: {skill-root-list}) |
| **Explicit --context-file** | {yes (user-specified) / no (from SKF's config)} |
| **Dry Run** | {yes/no} |
| **Passive Context** | {enabled/disabled} |

**Export {this skill / these N skills}?**"

Fill the capitalized cells of each skill's row from its §2 to §4b results:

- **Version:** `v{resolved_version}`, with ` (migrated from the flat layout)` when §2 migrated the skill on this run; `flat layout, would migrate` when `{resolved_version}` is null (a flat skill in a dry run). With `--version`, append ` (made active in place of v{replaced_version})` when `{replaced_version}` is set and differs from `{requested_version}`.
- **Type:** `{skill_type}`; for a stack, `stack ({components_count} libraries, {integrations_count} integrations)`, with `n/a` for a null count.
- **Confidence:** `{confidence_tier}`, with ` (forge {forge_tier})` when `{forge_tier}` is set.
- **Exports:** `{exports_count}`, then `{top_exports}`, comma-joined, in parentheses when it names one, as in `42 (z, ZodType, parse, safeParse, infer)`.
- **References:** `{references_count}`, or `none` when it is 0.
- **Test:** §4b's verdict: `{testResult} ({score}%)` for a report with a verdict, `{testResult}` alone when its score is null, `no verdict` for one that records none, `halted ({last_halt.halt_reason})` when no report was found but a test halted, `none` when no report was found, or `not checked` when §4b could not check.
- **Warnings:** the `field` of each `validation.metadata.recommended_missing` entry, each path in `validation.crossref_7b.orphans`, and the message of each low issue in `validation.metadata.issues`, such as an empty `exports` array or a forge tier in an older stack's `confidence_tier`. Each **Warnings for {name}** line is a warning (code `export_gate_warnings`).

### 6. Confirmation Gate

Display: "**Select:** [C] Continue to snippet generation | [X] Cancel and exit (or type `cancel` / `exit` / `:q`)", then wait for the reply.

- **[C]**: proceed with the loaded skill data: load, read entirely, and execute `{nextStepFile}`.
- **[X]** / `cancel` / `exit` / `:q`: display "Cancelled: no snippet or context file writes were performed." and HALT (exit code 6, `halt_reason: "user-cancelled"`, phase `load-skill §6`).
- **Any other input**: help the user respond, then redisplay this gate.
- **GATE [default: C]**: headless, record the decision in the run sink with the command below, log "headless: auto-continue past skill confirmation", then auto-proceed with [C]. If `record` exits non-zero, display its error line and go on: a failed `record` never stops the run.

```bash
uv run {emitEnvelopeHelper} record --workflow skf-export-skill --run-dir "{run_dir}" --decision <<'SKF_JSON'
{"gate":"load-skill.confirmation","default_action":"C","taken_action":"C","reason":"headless: auto-continue past skill confirmation","evidence":{"test_results":{test_results}}}
SKF_JSON
```

`{test_results}` is a JSON array with one `{"skill", "verdict", "score", "report"}` object per skill of the batch, from §4b: `verdict` is its `testResult` (`pass`, `fail`, `pass-with-drift` or `inconclusive`), `no-verdict` for a report that records none, `not-found` or `not-checked`, but `halted` in place of `not-found` when `last_halt` is set; `score` its score as a number, else null; `report` the file name of its `path`, else null.

