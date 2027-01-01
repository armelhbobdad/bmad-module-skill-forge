---
nextStepFile: 'validate.md'
atomicWriteHelper: '{project-root}/_bmad/skf/scripts/skf-atomic-write.py'
frontmatterValidatorHelper: '{project-root}/_bmad/skf/scripts/skf-validate-frontmatter.py'
skillInventoryHelper: '{project-root}/_bmad/skf/scripts/skf-skill-inventory.py'
verifyProvenanceCompletenessHelper: '{project-root}/_bmad/skf/scripts/skf-verify-provenance-completeness.py'
namesPresentHelper: '{project-root}/_bmad/skf/scripts/skf-names-present.py'
renderStackMetadataHelper: '{project-root}/_bmad/skf/scripts/skf-render-stack-metadata.py'
stackCitationsHelper: '{project-root}/_bmad/skf/scripts/skf-stack-citations.py'
emitEnvelopeHelper: '{project-root}/_bmad/skf/scripts/skf-emit-result-envelope.py'
bundleFile: '{run_dir}/extraction-bundle.json'
exportRecordsFile: '{run_dir}/export-records.json'
importCountsFile: '{run_dir}/import-counts.json'
pairsFile: '{run_dir}/pair-intersect.json'
stackInventoryFile: '{run_dir}/stack-inventory.json'
composeEntriesFile: '{run_dir}/compose-entries.json'
draftFolder: '{run_dir}/draft'
runFile: '{run_dir}/run.json'
---

# Step 7: Generate Output Files

## STEP GOAL:

Write all deliverable and workspace artifact files to their target directories.

## Rules

- Stage the draft step 6 approved verbatim, except for the fixes the §8 pre-commit gate makes in staging, and take every other value from `{bundleFile}` and `{exportRecordsFile}`, never from memory

## MANDATORY SEQUENCE

**Halt envelope.** Every HALT here prints its envelope, as SKILL.md's Workflow Rules require: stage `{run_dir}/halt.json` as `{"phase": "<phase>", "halt_reason": "<halt_reason>", "reason": "<the halt message, one line>", "skill_name": "{stack_name}", "mode": "<code|compose>", "stack_libraries": ["<confirmed library>", ...]}`, adding `"path"` when the halt names one, then run:

```bash
uv run {emitEnvelopeHelper} emit-halt --workflow skf-create-stack-skill --run-dir "{run_dir}" --target stderr < "{run_dir}/halt.json"
```

Display the line it prints and stop with the halt's exit code (`references/invocation-contract.md` lists every halt); when `{emitEnvelopeHelper}` resolves to no path or prints no line, display the halt message alone.

**Warnings.** Every `workflow_warnings[]` entry here has `step: "step-07"` and `severity: "warn"` unless its section names another severity. Record each at once: write its `[step-07/{severity}] {code}: {message}` line to `{run_dir}/warning.txt` with a file write, never an `echo` (a message can quote backticks or `$( )`, which a shell runs), then run `uv run {emitEnvelopeHelper} record --run-dir "{run_dir}" --warning "$(cat "{run_dir}/warning.txt")"`, reading `{emitEnvelopeHelper}` from the frontmatter if it is not bound.

**Advisory checks.** §7's source-line check and §8's validator and export-name check never halt the run: when a check's helper resolves to no path, cannot run or prints no JSON (exit `2`), append a `workflow_warnings[]` entry (`code`: the one the section names, `message`: the reason) and go on.

### 1. Resolve Paths and Stage Target Directory

`{skill_group}` is `{skills_output_folder}/{stack_name}/`, `{skill_package}` is `{skills_output_folder}/{stack_name}/{version}/{stack_name}/` and `{forge_version}` is `{forge_data_folder}/{stack_name}/{version}/`, with the `{version}` the stack version below resolves.

**The atomic writer.** `{atomicWriteHelper}` is SKF's `skf-atomic-write.py` helper under the module root. If it is missing, HALT (exit 3, `halt_reason: "helper-missing"`, phase `generate-output:atomic-writer`) with "**Cannot proceed.** `skf-atomic-write.py` is missing, so the stack cannot be written safely. Ask the bmad skill to run `bmad setup skf` from the project root, then re-run." Nothing is written before this check: §2 to §6 stage the package, which §9 commits whole before §10 flips the `active` link, and §7 and §8b write each workspace file atomically.

**Prior stack.** Step 1 §0 checked `{skill_group}` and bound `{prior_active_version}`, `{prior_stack_version}` and `{prior_libraries}` (read them from `{runFile}` if lost): a set `{prior_stack_version}` makes this run a **re-composition**, a `null` one a new stack. `{skillInventoryHelper}` is SKF's `skf-skill-inventory.py` helper under the module root.

**Stack version.** `{skillInventoryHelper}` computes `{version}`; never reduce, compare or bump a version by hand:

- **Code mode:** bind `{version}` ← `version`; the helper takes each library of `{bundleFile}` with its `file_count` as its import count and its manifest `version`:

  ```bash
  uv run {skillInventoryHelper} version primary --bundle "{bundleFile}"
  ```

- **Compose mode, new stack** (`{prior_stack_version}` unset): `1.0.0`; the constituent versions stay in `dependencies[]`, which §6 writes from the helper.
- **Compose mode, re-composition:** bind `{version}` ← `version` (the helper reads this run's libraries from `{bundleFile}`, and the prior version and libraries from the published stack's metadata.json):

  ```bash
  uv run {skillInventoryHelper} version bump --prior-metadata "{skill_group}"/'{prior_active_version}'/"{stack_name}/metadata.json" --bundle "{bundleFile}"
  ```

Narrate the version and the helper's `reason` or `bump`. On `BAD_INPUT` or `USAGE` the call, or the bundle field its `error` names, is malformed: fix it and run it again. Start a new release line at `1.0.0` only when the helper is missing, the call prints no JSON, or the prior `version` names none (`NOT_A_VERSION`), and append a `workflow_warnings[]` entry (`code: "stack-version-default"`, `message`: the helper's `error`, or why it did not run).

**Pre-flight: ownership, phase 2.** Before the first write below, check the version folder this run writes: run the call below, bind `{write_verdict}` ← `write_check.verdict`, `{write_folder}` ← `write_check.folder` and `{write_detail}` ← `write_check.detail`, and apply the ownership refusals below:

```bash
uv run {skillInventoryHelper} "{skills_output_folder}" --skill '{stack_name}' --write-check --write-version '{version}' --forge-data-folder "{forge_data_folder}"
```

**Ownership refusals.** Continue only when the status is `ok` and `{write_verdict}` is `"ok"`, or, when the helper is missing, only when nothing exists at `{skill_group}` (no folder, no file, not even a broken link). Otherwise create nothing and refuse with "**`{stack_name}`: nothing was written.** {clause}", taking the clause of the first case that applies:

- `{write_verdict}` is `"flat-layout"`: "It still uses the flat layout: a version written beside its root `SKILL.md` would leave a skill SKF can no longer migrate or rename. Run `@Ferris TS {stack_name}` (or AS or EX) once to move it into the versioned layout, then re-run."
- `{write_verdict}` is `"not-skf-output"`: "It is not SKF output: `{write_folder}` {write_detail}, so SKF writes no version there. {remedy}"
- The status is not `ok`, or the output has no `write_check` (an older helper with no `--write-check` reports a new skill as `SKILL_NOT_FOUND`): "SKF could not check who generated it ({the helper's `error`, if any}; ask the bmad skill to run `bmad setup skf` from the project root if the installed `skf-skill-inventory.py` is out of date). {remedy}"
- The helper is missing: "SKF cannot check who generated it: `skf-skill-inventory.py` is missing; ask the bmad skill to run `bmad setup skf` from the project root. {remedy}"

`{remedy}` is "A shared `{skills_output_folder}` is supported: SKF leaves the skills it did not generate alone, so manage `{stack_name}` yourself and pass another `stack_name` for this stack. Only if `{skills_output_folder}` holds a module's own source rather than skills, set `skills_output_folder` under `[modules.skf]` in `{project-root}/_bmad/custom/config.toml` to a folder of its own, move your SKF skills there and re-run `/skf-init-forge`. A version folder without `metadata.json` may be an interrupted run's: delete it yourself."

Each refusal is a HARD HALT (exit 5, `halt_reason: "not-skf-output"`, or `halt_reason: "flat-layout"` for the flat-layout refusal, phase `generate-output:ownership`, `path` `{write_folder}`, or `{skill_group}` when the helper is missing): do NOT proceed to staging.

**Stage**, in write order: the staging folder `{skill_package}.skf-tmp/` (`{skill_staging}` below), its subfolders, then the workspace folder:

```bash
uv run {atomicWriteHelper} stage-dir --target "{skill_package}"
mkdir -p "{skill_staging}/references/integrations"
mkdir -p "{forge_version}"
```

The provenance map of the stack this run replaces stays in place: §7 and §8 write the new one beside it, `{forge_version}/provenance-map.skf-tmp`, and §9 publishes it together with the package. So a run that fails or is killed before that leaves the earlier map beside the package it describes.

**Rollback contract.** If a write of §2 to §9 fails, run `uv run {atomicWriteHelper} commit-dir --rollback --target "{skill_package}"`, purge any `{forge_version}/*-tmp` staging artifacts, `provenance-map.skf-tmp` only once §7 of this run has written it (one found at the start may be the only map of the published package), and HALT (exit 4, `halt_reason: "write-failure"`, phase `generate-output:write`, unless the section names another halt), keeping the run folder.

### 2. Stage SKILL.md

Copy the approved draft as it stands on disk:

```bash
cp "{draftFolder}/SKILL.md" "{skill_staging}/SKILL.md"
```

### 3. Stage Per-Library Reference Files

`{renderStackMetadataHelper}` is SKF's `skf-render-stack-metadata.py` helper under the module root. If it is missing, invoke the rollback contract from §1, with exit 3, `halt_reason: "helper-missing"` and phase `generate-output:references` for its HALT. Otherwise run the call of the run's mode:

```bash
uv run {renderStackMetadataHelper} references --mode code --bundle "{bundleFile}" --records "{exportRecordsFile}" --pairs "{pairsFile}" --out "{skill_staging}/references"
uv run {renderStackMetadataHelper} references --mode compose --bundle "{bundleFile}" --out "{skill_staging}/references"
```

It writes `references/{library_name}.md` for each library of `{bundleFile}`'s `per_library_extractions[]` in the references structure of the bundled `assets/stack-skill-template.md`: its title, `**Version:**`, Import count (its `file_count`; compose mode: its export count), `**Confidence:**` and Key Exports (its records in `{exportRecordsFile}`; compose mode: its `exports`). When the entry's `temporal` holds an item, its `## Migration & Deprecation` section lists each `deprecated_exports`, `migration_notes` and `version_warnings` item as written, label and citation included; with none, the file has no such section. It writes §4's pair files too. On exit `2` its stderr names the input it refused (fix that bundle, record or pair field and run it again) or the write that failed (invoke the rollback contract from §1).

In each library file its `written[]` lists, replace the `<!-- skf:fill usage-patterns -->` line with the entry's `usage_patterns`, each cited as compile-stack §4 cites, and the `<!-- skf:fill common-imports -->` line with the most frequent import statements. When `{stackSkillTemplatePath}` is a house-style copy that adds a section to the references structure, write that section into each library file where the copy places it.

If step 6 extracted the catalog, copy `{draftFolder}/stack-catalog.md` to `{skill_staging}/references/stack-catalog.md` too; its per-library links stay file-relative, `[ref]({name}.md)`.

### 4. Stage Integration Pair Reference Files

§3's call wrote `references/integrations/{a}-{b}.md` for each entry of `{bundleFile}`'s `integrations[]` in the integrations structure of the bundled `assets/stack-skill-template.md`: its title, `**Type:**`, `**Co-import files:**` (its pair's `intersection_count` in `{pairsFile}`, 0 in compose mode), its `**Confidence:**` label and Key Files (its `key_files`; in compose mode the entry's `evidence` and `reference` lines and, when its `vs` is set, its VS lines). In each pair file its `written[]` lists, replace the `<!-- skf:fill integration-pattern -->` line with the entry's `description` and its `key_files` citations (in compose mode its `description`, citing the Key Files lines without repeating them), and the `<!-- skf:fill usage-convention -->` line with how the project structures the integration. A section a house-style `{stackSkillTemplatePath}` adds to the integrations structure goes into each pair file where the copy places it.

### 5. Stage context-snippet.md

Write the snippet's gotchas, the one or two most critical integration pitfalls on one line separated by `; ` (an empty file when there is none), to `{run_dir}/snippet-gotchas.txt` with a file write, never an `echo` (a pitfall can quote backticks or `$( )`, which a shell runs), then run the call of the run's mode with the helper §3 resolved:

```bash
uv run {renderStackMetadataHelper} snippet --bundle "{bundleFile}" --pairs "{pairsFile}" --stack-name '{stack_name}' --version='{version}' --gotchas - --budget 120 --target "{skill_staging}/context-snippet.md" < "{run_dir}/snippet-gotchas.txt"
uv run {renderStackMetadataHelper} snippet --bundle "{bundleFile}" --stack-name '{stack_name}' --version='{version}' --gotchas - --budget 120 --target "{skill_staging}/context-snippet.md" < "{run_dir}/snippet-gotchas.txt"
```

It writes the snippet lines of the bundled `assets/stack-skill-template.md` from `{bundleFile}`, with the `{version}` §1 resolved, and trims them while the snippet's tokens, as step 8's validator counts them, exceed the budget, never the `IMPORTANT:` line. Bind `{token_estimate}` ← its `tokens`; when its `over_budget` is true, append a `workflow_warnings[]` entry (`code: "snippet-over-budget"`, `message`: the `{token_estimate}` and its `trims_applied`). On exit `2` its stderr `error:` line names the input it refused (fix it and run the call again) or the write that failed (invoke the rollback contract from §1), unless it reads `invalid choice: 'snippet'`: the installed helper has no `snippet`. Only then, or when the call cannot run or prints no JSON otherwise, write the snippet yourself in the context-snippet format of `{stackSkillTemplatePath}`, untrimmed, and append a `workflow_warnings[]` entry (`code: "snippet-unmeasured"`, `message`: why the call did not run).

### 6. Stage metadata.json

Write `{skill_staging}/metadata.json` to `assets/metadata-contract.md`, with `version` ← `{version}` and `forge_tier` ← the `forge_tier` of `{runFile}`, the run tier step 1 saved. Run the helper §3 resolved:

```bash
uv run {renderStackMetadataHelper} metadata --bundle "{bundleFile}" --skf-root "{project-root}/_bmad/skf"
```

It reads every library of `{bundleFile}`, with its `per_library_extractions[].confidence` and, in compose mode, the constituent's authority step 4 wrote, and every pair of its `integrations[]`, each named as its `references/integrations/{a}-{b}.md` file is, and the installed Skill Forge's version from `--skf-root`: write the fields the contract takes from it verbatim. On exit `2`, fix the bundle field its stderr names and run it again; any other failure invokes the rollback contract from §1.

### 7. Write Forge Data Artifacts (Workspace)

Write the stack's `provenance-map.json`, the variant of the run's mode in `assets/provenance-map-schema.md`, under its staging name `{forge_version}/provenance-map.skf-tmp`; if the write fails, invoke the rollback contract from §1.

- **In code-mode:** `entries[]` is the `entries` of `{exportRecordsFile}`, the records step 4 checked, and `integrations[]` holds the pairs of `{bundleFile}`, each with its co-import files from `{pairsFile}`: the call below writes both from those files as they stand. Pipe it only the map's `provenance_version`, `skill_name`, `skill_type`, `source_repo`, `source_commit` and `generated_at`, a repository with no remote by its path: the call writes the form the schema gives. On exit `0`, append a `workflow_warnings[]` entry (`severity: "warn"`, `code: "provenance-map-repository"`, `message`: the line) for each `warning:` line on its stderr. On exit `2` its stderr names the input it refused (fix it and run it again) or the write that failed.

  ```bash
  <the other map fields as JSON> | uv run {renderStackMetadataHelper} provenance --records "{exportRecordsFile}" --bundle "{bundleFile}" --pairs "{pairsFile}" --project-root "{project_root}" --input - --target "{forge_version}/provenance-map.skf-tmp"
  ```

- **In compose-mode:** write only the entries, as `{"entries": [...]}`, to `{composeEntriesFile}`, each with its `source_library` and cited fields, its `export_name` the literal identifier of the cited contract as the staged `SKILL.md` or a file directly in `references/` writes it, never a descriptive label (§8 checks it). The call below sets each entry's `confidence`, `signature_source` and `extraction_method` from its constituent's `per_library_extractions[].confidence` and adds `integrations[]` and `constituents[]`, each `metadata_hash` copied from `{stackInventoryFile}`, never a fresh hash. Pipe it the code-mode fields and `source_ref`, the `source_*` fields null; exit `2` as in code mode.

  ```bash
  <the other map fields as JSON> | uv run {renderStackMetadataHelper} provenance --records "{composeEntriesFile}" --bundle "{bundleFile}" --inventory "{stackInventoryFile}" --skills-root "{skills_output_folder}" --project-root "{project-root}" --input - --target "{forge_version}/provenance-map.skf-tmp"
  ```

**Source lines (code mode only).** Check that each entry's `source_line` defines its export or, in a file that the import counts list for the library, imports the library or names the export (of a dotted name, its last part): use `{verifyProvenanceCompletenessHelper}` (SKF's `skf-verify-provenance-completeness.py` helper under the module root) and run `verify`, `fix`, then `verify` again, with `{project_root}` the project root, `project_root` from step 1, that each `source_file` is relative to (never `{scan_root}`):

```bash
uv run {verifyProvenanceCompletenessHelper} verify \
    --metadata "{skill_staging}/metadata.json" \
    --provenance "{forge_version}/provenance-map.skf-tmp" \
    --source-root "{project_root}" \
    --imports "{importCountsFile}" \
    -o "{forge_version}/provenance-verify.skf-tmp"
uv run {verifyProvenanceCompletenessHelper} fix \
    --verify "{forge_version}/provenance-verify.skf-tmp" \
    --provenance "{forge_version}/provenance-map.skf-tmp" \
    --skill-dir "{skill_staging}"
```

Read the JSON, not the exit code, ignoring `missing` and `orphaned` (a stack's `exports` is `[]`). Record a `workflow_warnings[]` entry (`severity: "info"`, `code: "provenance-lines-fixed"`) naming the lines `fix` moved, and one (`code: "provenance-line-unverified"`, `message`: the item's `export_name`, `source_file`, `source_line`, `reason` and `definition_lines`, and, when it carries `folded_to`, that its line was checked against that base name, and a `summary.use_check` that starts with `skipped`, since a line that only uses its export is then listed too) per `stale[]` item of the last `verify`. When its `summary.line_check_skipped` ({N}) is above 0, record one more (`severity: "info"`, `code: "provenance-lines-skipped"`, `message`: `source lines not checked for {N} entries: no definition-line rule for their file or export type, a base class out of reach, or an attribute only set on self`). The check is advisory (`provenance-lines-unchecked`) and ends at a `summary.stale_check` of `skipped-no-source-root`. Delete `{forge_version}/provenance-verify.skf-tmp` at the end.

**Cited text (code mode only).** Once the map's lines are final (after the last `verify`, or after the write above when that check did not run), record in the map a hash of each cited line and of each cited file inside the project, which Audit Skill compares with the project later. They are the hashes of the project at this moment, not when step 4 read it. The call also copies the library versions step 4 §4 recorded into the map, as `library_versions`. `{stackCitationsHelper}` is SKF's `skf-stack-citations.py` helper under the module root. If it is missing, invoke the rollback contract from §1, with exit 3, `halt_reason: "helper-missing"` and phase `generate-output:cited-text` for its HALT. Otherwise run:

```bash
uv run {stackCitationsHelper} stamp "{forge_version}/provenance-map.skf-tmp" --project-root "{project_root}" --versions-file "{run_dir}/library-versions.json"
```

Read the line it prints:

- **`recorded` is 0 and `entries` is not:** check `{project_root}` and that each entry's `source_file` is relative to it, correct what is wrong and run the call again.
- **`recorded` is lower than `entries`, also when it is still 0:** record a `workflow_warnings[]` entry (`code: "cited-text-not-recorded"`, `message`: "{recorded} of {entries} citations have their text recorded; an audit lists the others as not compared.", and at 0 also "No audit can compare this stack until it is built again with files that can be read.") and go on.
- **`library_versions` is false:** the map holds no library versions (step 4 could not record them, or ran under an SKF release that did not record them). Run the `versions` command that `references/parallel-extract.md` §4 gives under **Library versions**, then this call again. When it is still false, record a `workflow_warnings[]` entry (`code: "library-versions-not-recorded"`, `message`: "an audit of this stack will not compare its library versions"), unless step 4 did, and go on.
- **Exit `1`:** its `error` says that the project root is not a folder (fill in `{project_root}` and run it again), names the map it could not read (write the map again with the call above, then run this one again) or the write that failed (invoke the rollback contract from §1).
- **Any other exit, or no JSON:** the helper crashed or could not run. Invoke the rollback contract from §1, with exit 3, `halt_reason: "helper-missing"` and phase `generate-output:cited-text` for its HALT, showing its first stderr line.

Never write a hash by hand, and run it again after any later change to the map: §8b refuses a code-mode map it never ran on.

### 8. Pre-Commit Gate

Catch in staging what step 8's SKF Skill Check `--fix` cannot correct, a `description` over 1024 characters or a body over 500 lines: resolve `{frontmatterValidator}` from `{frontmatterValidatorHelper}` and run it on the staged `SKILL.md` under the real skill name:

```bash
uv run {frontmatterValidator} "{skill_staging}/SKILL.md" --skill-dir-name '{stack_name}' --max-body-lines 500 --max-body-tokens 5000
```

Act on its `issues[]` severities, not its exit code (an over-long `description` is `medium` and exits `0`):

- **`status` is `fail`, or an issue is `high` or `medium`:** fix it in staging and run the validator again until it clears: shorten the `description`, or split the largest Tier-2 sections of the `body` into `{skill_staging}/references/` (Tier-1 content stays inline, as in `validate.md` §3) or trim it. A split that moves the catalog into `{skill_staging}/references/stack-catalog.md` rewrites each `[ref](references/{name}.md)` in it to `[ref]({name}.md)`.
- **Only `low` issues:** append each to `workflow_warnings[]` (`code: "pre-commit-gate-issue"`, `message`: its `field` and `message`) and proceed.

If the validator does not resolve or cannot run, the gate is advisory (`pre-commit-gate-skipped`).

**Compose-mode export names (compose mode only).** `skf-test-skill` counts an entry toward Export Coverage only when the package writes its `export_name`: use `{namesPresentHelper}` (SKF's `skf-names-present.py` helper under the module root) and run:

```bash
uv run {namesPresentHelper} --provenance "{forge_version}/provenance-map.skf-tmp" --skill-dir "{skill_staging}"
```

When its `absent[]` is empty, go on to §8b. Otherwise rename each absent entry whose contract a staged file names by a literal identifier to that identifier in `{composeEntriesFile}` and run the §7 compose-mode `provenance` call again; then run the call above with `--drop-absent` to drop every entry still absent. Record a `workflow_warnings[]` entry (`message`: its `source_library` and `export_name`, old and new for a rename) per renamed entry (`code: "compose-export-name-renamed"`) and per `dropped[]` entry (`code: "compose-export-name-dropped"`). The check is advisory (`compose-export-names-unchecked`).

### 8b. Write the Evidence Report (Workspace)

With the §8 gate's warnings recorded, write `evidence-report.md` with the helper §3 resolved, running the call of the run's mode:

```bash
uv run {renderStackMetadataHelper} evidence-report --bundle "{bundleFile}" --run-dir "{run_dir}" --provenance "{forge_version}/provenance-map.skf-tmp" --pairs "{pairsFile}" --project-root "{project_root}" --target "{forge_version}/evidence-report.md"
uv run {renderStackMetadataHelper} evidence-report --bundle "{bundleFile}" --run-dir "{run_dir}" --provenance "{forge_version}/provenance-map.skf-tmp" --project-root "{project-root}" --target "{forge_version}/evidence-report.md"
```

**evidence-report.md** lists each library's extraction summary and tier from `{bundleFile}` (its `failed[]` included); each pair's integration result; every `workflow_warnings[]` entry, each line of `{run_dir}/warnings.jsonl` decoded as the JSON string it holds, a path in it with `.` for the project's folder and `~` for the home folder; each auto-decision of `{run_dir}/headless-decisions.jsonl` as its `gate`, `taken_action` and `reason` (the scope gate's dropped libraries and `prior_kept` included), or "none"; and the final map's entries binned by `signature_source` with `skf-render-metadata-stats.py`, one count per entry (`metadata.json` counts libraries), or "not computed" with its reason when that helper is missing or the map cannot be read. When the JSON's `warning` is not null, record it as a `workflow_warnings[]` entry (`code: "evidence-report-paths-in-full"`, `message`: the `warning`) and go on. On exit `2` its stderr names the input it refused (fix it and run the call again; for a code-mode map that §7's `stamp` never ran on, run it first and act on what it prints) or the write that failed; when the write fails or the call cannot run, invoke the rollback contract from §1.

### 9. Commit Staging Directory

With §2 to §8b staged, swap the staging dir into place and, in the same command, publish the map that describes it:

```bash
uv run {atomicWriteHelper} commit-dir --target "{skill_package}" && mv -f "{forge_version}/provenance-map.skf-tmp" "{forge_version}/provenance-map.json"
```

When `commit-dir` fails, invoke the rollback contract from §1. When it printed `committed` and only the `mv` failed, the new package stands, so never invoke that contract, which would purge its map: run the `mv` alone again and, when it still fails, HALT (exit 4, `halt_reason: "write-failure"`, phase `generate-output:write`, `path` `{forge_version}/provenance-map.skf-tmp`), saying that the stack is published and that this file has to be renamed to `provenance-map.json`. Then delete the working files no later step reads: `rm -rf "{draftFolder}" "{bundleFile}" "{exportRecordsFile}" "{importCountsFile}" "{pairsFile}" "{stackInventoryFile}" "{composeEntriesFile}"`; the run folder keeps its warnings and decisions for step 9's envelope.

### 10. Flip Active Symlink

Only after `commit-dir` succeeds, point `{skill_group}/active` at the committed `{version}`:

```bash
uv run {atomicWriteHelper} flip-link --link "{skill_group}/active" --target='{version}'
```

If it fails, append a `workflow_warnings[]` entry (`code: "flip-link-failed"`, `message`: the helper's error) and continue: the committed package is valid.

### 11. Display Write Summary

Report each file written, with its path and size (SKILL.md's line count, the snippet's `{token_estimate}`), the `{skill_group}/active -> {version}` link and the file count.

### 12. Auto-Proceed to Next Step

Load, read the full file and then execute `{nextStepFile}`.
