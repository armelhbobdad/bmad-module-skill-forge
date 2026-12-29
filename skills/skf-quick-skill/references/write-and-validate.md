---
nextStepFile: 'finalize.md'
frontmatterValidatorHelper: '{project-root}/_bmad/skf/scripts/skf-validate-frontmatter.py'
outputValidatorHelper: '{project-root}/_bmad/skf/scripts/skf-validate-output.py'
descriptionGuardHelper: '{project-root}/_bmad/skf/scripts/skf-description-guard.py'
skillInventoryHelper: '{project-root}/_bmad/skf/scripts/skf-skill-inventory.py'
quickMetadataRendererHelper: '{project-root}/_bmad/skf/scripts/skf-render-quick-metadata.py'
atomicWriteHelper: '{project-root}/_bmad/skf/scripts/skf-atomic-write.py'
hashContentHelper: '{project-root}/_bmad/skf/scripts/skf-hash-content.py'
securityScanHelper: '{project-root}/_bmad/skf/scripts/skf-security-scan.py'
skillCheckHelper: '{project-root}/_bmad/skf/scripts/skf-skill-check.py'
validationSummaryHelper: '{project-root}/_bmad/skf/scripts/skf-summarize-validation.py'
---

# Step 5: Write & Validate

## STEP GOAL:

To install the SKILL.md, context-snippet.md and metadata.json step 4 staged in `{run_dir}` into the versioned skill package, then validate them on disk against the agentskills.io specification at community tier. Validation is advisory: issues are reported but do not block the workflow.

## Rules

- Install exactly the files step 4 staged: do not modify content during writing or after validation. The one exception is §1's tag-pin rule, which renders `metadata.json` again through the renderer and changes only the version in the two header lines of `context-snippet.md`.
- Community-tier validation (lighter than official requirements)
- A HARD HALT stages the payload its site gives as `{run_dir}/halt.json` and runs `uv run {emitEnvelopeHelper} emit-halt --workflow skf-quick-skill --run-dir "{run_dir}" --target stderr < "{run_dir}/halt.json"`, unless its site names its own command, and a headless gate stages the decision its site gives as `{run_dir}/decision.json` and runs `uv run {emitEnvelopeHelper} record --workflow skf-quick-skill --run-dir "{run_dir}" --decision < "{run_dir}/decision.json"`. A HARD HALT prints, after its envelope, this step's `halt` event when `{headless_mode}` is true. Under `--batch` it ends only this target: then return to `references/batch-mode.md` §3, even when the halt reads as the end of the run (`references/halt-contract.md`).
- Bind each `{<stem>}` or `{<stem>Helper}` this step runs ← `helpers.<stem>` in the `helpers.json` SKILL.md On Activation step 1 wrote: in `{run_dir}`, or under `--batch` in the batch folder that holds it, the parent folder of `{run_dir}`. Take the `<stem>Helper` path above only when that file holds no `<stem>`. Each step below that resolves a helper from its frontmatter key binds it by this rule; its halt or fallback for a missing helper still applies, and fires only when neither the file nor the frontmatter key names a path that exists, as when the helper was removed after activation.

## Steps

### 1. Check Ownership, Then Create Output Directory

Resolve `{version}` ← the `version` of `{run_dir}/metadata.json`, which step 4 §3 rendered: the version the target pinned (less a leading `v`), else the manifest's, else `1.0.0`. The version folder and the file's `version` are then one value.

**Ownership check.** Run it before creating any directory and before the overwrite prompt below. Use `{skillInventoryHelper}` (SKF's `skf-skill-inventory.py` helper under the module root) and run:

```bash
uv run {skillInventoryHelper} "{skills_output_folder}" --skill '{repo_name}' --write-check --write-version '{version}' --forge-data-folder "{forge_data_folder}"
```

`--forge-data-folder` only tells the helper whether both settings name one folder.

Bind `{write_verdict}` ← `write_check.verdict`, `{write_folder}` ← `write_check.folder`, `{write_detail}` ← `write_check.detail`, and `{existing_generator}` ← `write_check.version_generated_by` and `{existing_tier}` ← `write_check.version_confidence_tier` (the build already at `{version}`, each null when none names it), and `{prior_active_version}` ← `write_check.marked_active_version` (the version `{skill_group}/active` points at when SKF generated it, else null: step 6 §1 asks before it moves `active` off another workflow's build). Continue only when the status is `ok` and `{write_verdict}` is `"ok"`: nothing is at the skill folder yet, it holds only what an interrupted run leaves, or SKF generated it and the version is new or SKF's own. Otherwise create nothing and refuse with the first case that applies:

- `{write_verdict}` is `"flat-layout"` → `halt_reason: "flat-layout"`: "**`{repo_name}` still uses the flat layout; nothing was written.** A version written beside its root `SKILL.md` would leave a skill SKF can no longer migrate or rename. Run `@Ferris TS {repo_name}` (or US, AS or EX) once to move it into the versioned layout, then re-run."
- `{write_verdict}` is `"not-skf-output"` → `halt_reason: "not-skf-output"`: "**`{repo_name}` is not SKF output: nothing was written.** `{write_folder}` {write_detail}, so SKF will not write a version there. A shared `{skills_output_folder}` is supported: SKF leaves the skills it did not generate alone, so manage `{repo_name}` yourself, and Quick Skill names a skill after its target, so to create it under another name, brief it with `@Ferris BS` and compile it with `@Ferris CS`. Only if `{skills_output_folder}` holds a module's own source rather than skills, set `skills_output_folder` under `[modules.skf]` in `{project-root}/_bmad/custom/config.toml` to a folder of its own, move your SKF skills there and re-run `/skf-init-forge`. A version folder with no `metadata.json` can also be one that an interrupted quick-skill run left behind; delete it yourself in that case."
- The status is not `ok`, or the output has no `write_check` (an older helper: it has no `--write-check` and reports a new skill as `SKILL_NOT_FOUND`) → `halt_reason: "not-skf-output"`: the same message with "SKF could not check it ({the helper's `error`, if any}; ask the bmad skill to run `bmad setup skf` from the project root if the installed `skf-skill-inventory.py` is out of date)" in place of "`{write_folder}` {write_detail}".
- When the helper is missing, continue only when nothing exists at `{skill_group}` (no folder, no file, not even a broken link). Otherwise refuse with `halt_reason: "not-skf-output"` and the same message, giving "SKF cannot check who generated `{skill_group}`: `skf-skill-inventory.py` is missing; ask the bmad skill to run `bmad setup skf` from the project root" in place of "`{write_folder}` {write_detail}".

Each refusal is a HARD HALT with **exit code 9 (state-conflict)**: stage `{"phase": "write-and-validate", "halt_reason": "<the halt reason>", "reason": "<the message's first sentence>", "skill_package": null, "details": {"folder": "<the folder the message names>"}}` as `{run_dir}/halt.json` and emit it with no `--result-dir` (`references/halt-contract.md`). This halt writes no result file on disk: `{skill_package}` would sit in a folder SKF did not generate. It is a HALT, not a gate, so it has no headless default.

**A tag pin beside another workflow's build.** When the check lets the run go on, `{existing_generator}` is neither `quick-skill` nor null, and the `version` of `{run_dir}/metadata-input.json` (the pin step 4 §3 staged) is `{version}` with one leading `v` or `V` (the renderer dropped it: the pin `v2.0.3` gave `2.0.3`), write the skill to the pin as written, as Quick Skill did before SKF 14.0, in every mode and without asking. Bind `{plain_version}` ← `{version}` and `{kept_generator}` ← `{existing_generator}`, then render `{run_dir}/metadata.json` again with the version as pinned: `{quickMetadataRenderer}` is `{quickMetadataRendererHelper}`, SKF's `skf-render-quick-metadata.py` helper under the module root; pass the `--extraction` files step 4 §3 passed (a failure halts as a second failure there does).

```bash
uv run {quickMetadataRenderer} --input "{run_dir}/metadata-input.json" --extraction "{run_dir}/extract.json" --skf-root "{project-root}/_bmad/skf" --project-root "{project-root}" --output "{run_dir}/metadata.json" --keep-version-prefix
```

Rebind `{version}` ← the `version` of `{run_dir}/metadata.json` and `{skill_package}` ← `{skills_output_folder}/{repo_name}/{version}/{repo_name}/`. Unless `{overrides.skip_snippet}` is set, edit `{run_dir}/context-snippet.md` in place and change only the version in its two header lines, the first line (`[{repo_name} v{plain_version}]|root: ...`) and the `|IMPORTANT:` line: write this `{version}` where each says `{plain_version}`, and leave every other line as step 4 staged it, a snippet the user revised at step 4 §6 included. Then write `tag-pin-version-kept: {repo_name}/{plain_version} holds a {kept_generator} build, so the skill was written to {repo_name}/{version} as before` to `{run_dir}/tag-pin-warning.txt` with a file write: §2 records it once no write there failed, so a refusal or the overwrite question below that halts the run leaves no such warning.

Then run the ownership check above again with this `{version}` and bind its outputs again: its refusals and the overwrite question below apply to that package as before.

Then create the skill output directories:

```
{skill_group}                          # {skills_output_folder}/{repo_name}/
{skill_package}                        # {skills_output_folder}/{repo_name}/{version}/{repo_name}/
```

If `{skill_package}/metadata.json` exists, confirm with user before overwriting:

"**Directory `{skill_package}` already exists.** It holds a `{existing_generator}` build ({existing_tier}); overwriting replaces it whole with a community quick skill, and validation results, result contracts, and any manual tweaks from the previous run will not be preserved. Overwrite existing files? [Y/N]" (say "an SKF build" in place of "a `{existing_generator}` build ({existing_tier})" when `{existing_generator}` is null, and leave out " ({existing_tier})" when only `{existing_tier}` is null).

- **If user selects Y:** when `{existing_generator}` is neither `quick-skill` nor null, remove the old package first, so none of its files (create-skill's `references/` and `extraction-rules.yaml`, for example) stays beside the quick skill, and set `{replaced_build}` ← `{existing_generator}` for step 6's summary. The `case` guard removes nothing unless the path is this skill's version package:

  ```bash
  case "{skill_package}" in *'/{repo_name}/{version}/{repo_name}') rm -rf "{skill_package}" && mkdir -p "{skill_package}" ;; esac
  ```

  Proceed to section 2.
- **If user selects N:** HARD HALT with **exit code 5 (overwrite-cancelled)**: "Overwrite cancelled. Existing skill preserved. Quick Skill names a skill after its target, so to create it under another name, brief it with `@Ferris BS` and compile it with `@Ferris CS`; or remove the existing directory yourself and re-run." Stage `{"phase": "write-and-validate", "halt_reason": "overwrite-cancelled", "reason": "Overwrite cancelled. Existing skill preserved.", "skill_package": "{skill_package}", "details": {"existing_generator": "{existing_generator}"}}` as `{run_dir}/halt.json` (`existing_generator` null when none names it) and run `uv run {emitEnvelopeHelper} emit-halt --workflow skf-quick-skill --run-dir "{run_dir}" --result-dir "{skill_package}" --target stderr < "{run_dir}/halt.json"`: `{skill_package}` holds `metadata.json`, so the emitter also writes the `-latest.json` envelope there; a caller still reads the run's own `SKF_QUICK_SKILL_RESULT_JSON` line, never that copy in its place.

**GATE [default: Y]** when `{existing_generator}` is `quick-skill` or null: if `{headless_mode}` is true, auto-proceed with Y, log "headless: overwriting existing `{skill_package}`", and record the decision: stage `{"gate": "write-and-validate.overwrite", "default_action": "Y", "taken_action": "Y", "reason": "headless: overwrote the existing package", "evidence": {"skill_package": "{skill_package}"}}` as `{run_dir}/decision.json`.

**GATE [default: N]** for any other `{existing_generator}`, so no headless run or batch replaces another workflow's build with a quick skill: if `{headless_mode}` is true, record the decision: stage `{"gate": "write-and-validate.overwrite", "default_action": "N", "taken_action": "N", "reason": "headless: kept the {existing_generator} build", "evidence": {"skill_package": "{skill_package}", "existing_generator": "{existing_generator}"}}` as `{run_dir}/decision.json`, then halt as **If user selects N** does, with the message "**Kept the `{existing_generator}` build at `{skill_package}`.** A headless run never replaces another workflow's build with a quick skill. To replace it, run Quick Skill interactively and answer Y; to keep it, give the quick skill another version (`@Ferris QS <package>@<version>`): when `active` names another workflow's build, that run moves it only if you answer F, and a headless run keeps it." and the `reason` "Kept the {existing_generator} build: a headless run never replaces another workflow's build".

A `{skill_package}` without `metadata.json` holds only what an interrupted run leaves (the ownership check refuses anything else), so it is written without asking.

### 2. Write Deliverables

Install the three files step 4 staged into the skill package in this order, `metadata.json` first, so a run interrupted mid-write leaves a package that carries the SKF marker, which the next run's ownership check accepts:

1. `{skill_package}/metadata.json`: installed from the file step 4 §3 rendered (or §1's tag-pin rule rendered again), never typed again. Use `{atomicWriteHelper}` (SKF's `skf-atomic-write.py` helper under the module root) and run:

   ```bash
   uv run {atomicWriteHelper} write --target "{skill_package}/metadata.json" < "{run_dir}/metadata.json"
   ```

   It writes the file in place atomically, so an interrupted run never leaves half a `metadata.json`. If the writer is missing, write nothing and HARD HALT with **exit code 3 (resolution-failure)**, in interactive mode too: "**Nothing was written to `{skill_package}`.** SKF's atomic writer (`skf-atomic-write.py`) is missing from {project-root}/_bmad/skf/scripts/, so ask the bmad skill to run `bmad setup skf` from the project root." Stage `{"phase": "write-and-validate", "halt_reason": "resolution-failure", "reason": "Nothing was written: the atomic writer is missing.", "skill_package": "{skill_package}", "details": {"cause": "atomic-writer-missing"}}` as `{run_dir}/halt.json` and run `uv run {emitEnvelopeHelper} emit-halt --workflow skf-quick-skill --run-dir "{run_dir}" --result-dir "{skill_package}" --target stderr < "{run_dir}/halt.json"`, without `--result-dir "{skill_package}"` when no earlier run's `metadata.json` is there (`references/halt-contract.md`).
2. `{skill_package}/SKILL.md`: installed from `{run_dir}/SKILL.md`, which step 4 §2 staged, as `metadata.json` is:

   ```bash
   uv run {atomicWriteHelper} write --target "{skill_package}/SKILL.md" < "{run_dir}/SKILL.md"
   ```

3. `{skill_package}/context-snippet.md`: installed from `{run_dir}/context-snippet.md`, which step 4 §4 staged (§1's tag-pin rule changes only the version in its two header lines), as `metadata.json` is. **Skip this write** if `{overrides.skip_snippet}` was set; the artifact is omitted from `outputs`.

   ```bash
   uv run {atomicWriteHelper} write --target "{skill_package}/context-snippet.md" < "{run_dir}/context-snippet.md"
   ```

Confirm after each write: "Written: metadata.json" / "Written: SKILL.md" / "Written: context-snippet.md". When `--skip-snippet` is active, log "Skipped: context-snippet.md (--skip-snippet)" instead of the snippet write confirmation.

**If any write fails, HARD HALT (exit code 4, write-failure):** stage `{"phase": "write-and-validate", "halt_reason": "write-failure", "reason": "Write failed: could not write <path>.", "skill_package": "{skill_package}", "outputs": {<each file that did write before the failure, as "metadata", "skill_md" or "context_snippet" with its path>}, "details": {"failed_path": "<path>", "error": "<details>"}}` as `{run_dir}/halt.json` and run `uv run {emitEnvelopeHelper} emit-halt --workflow skf-quick-skill --run-dir "{run_dir}" --result-dir "{skill_package}" --target stderr < "{run_dir}/halt.json"`. When `metadata.json` itself failed to write, run it without `--result-dir "{skill_package}"`: the contract writes no result file on disk, because a package holding only result files would read as not SKF output to the next run's ownership check.

"**Write failed:** Could not write to `{file_path}`.

Error: {error details}

Check:
- Does the output directory exist and is it writable?
- Is there sufficient disk space?
- Are there permission issues?"

**Once no write above failed (a snippet write that `--skip-snippet` skipped counts as none) and `{run_dir}/tag-pin-warning.txt` exists** (§1's tag-pin rule wrote it), record it, now that the skill is written to the version the target pinned. A write that failed halted above with exit code 4 and records nothing, so that halt never says the skill was written:

```bash
uv run {emitEnvelopeHelper} record --run-dir "{run_dir}" --warning "$(cat "{run_dir}/tag-pin-warning.txt")"
```

**Once no write above failed and the `stats.exports_documented` of `{skill_package}/metadata.json` is 0**, the skill documents no export: its SKILL.md describes the package from the README alone, whatever the package exports. Say so in the run's result, so a caller does not read the skill as covering an API. Write `zero-exports: Quick Skill documented no exports of {repo_name} {version}, so SKILL.md describes the package from its README alone; check the API it names against the package, or brief it with @Ferris BS and compile it with @Ferris CS, which read every source file` to `{run_dir}/zero-exports-warning.txt` with a file write, never `echo`, then run:

```bash
uv run {emitEnvelopeHelper} record --run-dir "{run_dir}" --warning "$(cat "{run_dir}/zero-exports-warning.txt")"
```

Record the validation note "no exports documented: SKILL.md describes the package from its README alone" too, which §6 lists. The warning and the note count nothing: validation, the quality score and the run's status are what they would be without them.

### 3. Validate SKILL.md via SKF Skill Check

SKF Skill Check validates the skill package written in section 2 on every run: `{skillCheckHelper}` is SKF's `skf-skill-check.py` helper under the module root, a Python port of skill-check 1.2.0 that ships with SKF, so no download or probe comes first. It checks SKILL.md against the agentskills.io specification, scores it and fixes what has one answer. Its `--fix` leaves the frontmatter `description` the user approved in step 4 alone (only `--fix-description` rewrites it, and SKF never passes that flag), so SKILL.md stays in step with `metadata.json`; the call still runs inside the description guard, as a safety net.

**Rebuild a frontmatter that does not parse.** SKF Skill Check keeps a frontmatter it cannot read as it is and scores the skill 70, and the guard cannot capture its description, so before SKF Skill Check scores the skill, have `{descriptionGuardHelper}` (SKF's `skf-description-guard.py` helper under the module root) write it again from `metadata.json`:

```bash
uv run {descriptionGuardHelper} rebuild "{skill_package}/SKILL.md" --metadata "{skill_package}/metadata.json" > "{run_dir}/frontmatter-rebuild.json"
```

Read `rebuilt` and `note` (or `rebuild_error`) from `{run_dir}/frontmatter-rebuild.json`. It leaves a frontmatter that parses alone (`rebuilt` false). When SKILL.md starts with a byte order mark, has no frontmatter, has one after blank lines, opens it with `--- ` or `----` or closes it with `--- `, `----` or `...`, has no closing line before the body's first heading, or holds one that is not valid YAML, such as a plain `description:` line that holds a second `: `, or one with no keys at all, it writes the frontmatter again from the `name` and `description` of `metadata.json`, the two fields a quick skill's frontmatter holds, keeps the body as written and its line endings, and gives `rebuilt` true with a one-line `note` that says what was wrong. Then write `frontmatter-rebuilt: {note}; Quick Skill wrote the frontmatter again from the name and description in metadata.json` to `{run_dir}/frontmatter-warning.txt` with a file write, never `echo` (the note can hold quotes), and run:

```bash
uv run {emitEnvelopeHelper} record --run-dir "{run_dir}" --warning "$(cat "{run_dir}/frontmatter-warning.txt")"
```

Record the validation note "frontmatter rebuilt from metadata.json ({note})" too, which §6 lists with the auto-fixed issues. A line indented under the frontmatter's keys counts as part of the frontmatter, even after a blank line. `rebuild` exits 1 when another line it would replace could be body text (a code fence, a line that is neither YAML nor a Markdown heading, as in a frontmatter that is a YAML list or a single value, a `key:` line after a blank line, or a `#` line that could be a comment or a heading), when text other than blank lines, and no heading, comes before the frontmatter, when nothing tells where the body starts, or when `metadata.json` cannot be read or has no name or description. SKILL.md is then left as it was: record the validation note "frontmatter not rebuilt: {its `error:` line}" and go on, and the guard below then records that it could not check the description. When it exits 2 (the JSON carries `rebuild_error`), the frontmatter could not be rebuilt or written: record the validation note "frontmatter not rebuilt: {rebuild_error}" and go on.

Now use `{descriptionGuardHelper}` and `{hashContentHelper}` (SKF's `skf-hash-content.py` helper under the module root), then run the five commands in order. `verify-restore` runs whatever SKF Skill Check exits; note that exit code:

```bash
uv run {hashContentHelper} hash "{skill_package}/SKILL.md" > "{run_dir}/skill-md-hash-before.json"
uv run {descriptionGuardHelper} capture "{skill_package}/SKILL.md" > "{run_dir}/description-guard.json"
uv run {skillCheckHelper} check "{skill_package}" --fix --format json --profile parity --skill-dir-name '{repo_name}' > "{run_dir}/skill-check.json" 2> "{run_dir}/skill-check.stderr"; echo "skill-check exited $?"
uv run {descriptionGuardHelper} verify-restore "{skill_package}/SKILL.md" --captured-file "{run_dir}/description-guard.json"
uv run {hashContentHelper} hash "{skill_package}/SKILL.md" > "{run_dir}/skill-md-hash-after.json"
```

**If no "skill-check exited" line came back**, the shell tool stopped the block before SKF Skill Check finished: run the `verify-restore` command on its own before reading `{run_dir}/skill-check.json`, so a description `--fix` rewrote is restored, then run the second `hash` command.

**Guard outputs.** `capture` stages the approved description in `{run_dir}/description-guard.json` and `verify-restore` reads it there, so it never passes through a shell string. Bind `{guard_restored}` ← `restored` and `{guard_diff_kind}` ← `diff_kind` from `verify-restore`. When `{guard_restored}` is true, the approved description is back in SKILL.md, matching `metadata.json`: record the validation note "description restored after SKF Skill Check `--fix` ({guard_diff_kind})", which §6 lists with the auto-fixed issues. `verify-restore` refuses an empty or whitespace-only captured description, and a file it cannot read (exit 1, SKILL.md untouched): re-run it with `--captured-file "{skill_package}/metadata.json"`, whose `description` step 4 rendered, never with an empty value, and if that exits 1 too, record a high-severity issue: the guard could not check the description. When it exits 2 with JSON on stdout (the JSON carries `restore_error`), the restore could not be written, so record a high-severity issue: SKILL.md's description no longer matches `metadata.json`.

**Rewrite note.** The two `hash` commands tell whether `--fix` changed SKILL.md. Bind `{skill_md_changed}` ← true when the `content_hash` in `{run_dir}/skill-md-hash-before.json` differs from the one in `{run_dir}/skill-md-hash-after.json`, taken after the last `verify-restore` (run the second `hash` command again after a `verify-restore` re-run). When `{hashContentHelper}` is missing (leave both `hash` commands out) or either file holds no `content_hash`, SKILL.md was not hashed: bind `{skill_md_changed}` ← true as well. When `{skill_md_changed}` is true, record the validation note "SKF Skill Check --fix rewrote SKILL.md", or "SKILL.md may have been rewritten (not hashed) by SKF Skill Check --fix" when it was not hashed, which §6 lists with the auto-fixed issues. When the block above did not run (the guard below is missing), `--fix` did not run: hash nothing and bind `{skill_md_changed}` ← false.

**If `{descriptionGuardHelper}` is missing**, nothing rebuilds a frontmatter that does not parse, and never run `--fix` unguarded. Run `uv run {skillCheckHelper} check "{skill_package}" --format json --profile parity --skill-dir-name '{repo_name}'` instead, which validates without fixing, with the same capture (`> "{run_dir}/skill-check.json" 2> "{run_dir}/skill-check.stderr"`, its exit code noted), and log the validation issue "description guard unavailable (`skf-description-guard.py` missing): SKF Skill Check ran without `--fix`".

**If `{run_dir}/skill-check.json` does not start with a JSON object**, SKF Skill Check stopped before it validated (exit 2 on a usage or internal error, which prints nothing on stdout): log "SKF Skill Check failed: {the stderr line that names the cause, or its last line}" and run the frontmatter validator below. Otherwise it validated: §6 reads the score and the remaining diagnostics from that JSON, and nothing follows the JSON on stdout.

**Read the JSON, not the exit code.** SKF Skill Check prints its JSON, then exits 1 when `summary.errorCount` is above 0, or when `--strict` or `--fail-on-warning` is passed and `summary.warningCount` is above 0 (this call passes neither), so `summary.errorCount` alone is the validation verdict. It runs no security scan: §4 does.

**If SKF Skill Check printed no JSON**, run the shared frontmatter validator. `{frontmatterValidator}` is `{frontmatterValidatorHelper}`, SKF's `skf-validate-frontmatter.py` helper under the module root. If it is missing, nothing can check the frontmatter: HARD HALT with **exit code 3 (resolution-failure)**, in interactive mode too: "**`{skill_package}` was written but not validated.** SKF Skill Check printed no result and SKF's frontmatter validator (`skf-validate-frontmatter.py`) is missing from {project-root}/_bmad/skf/scripts/, so ask the bmad skill to run `bmad setup skf` from the project root, then re-run." Stage `{"phase": "write-and-validate", "halt_reason": "resolution-failure", "reason": "The skill was written but not validated: the frontmatter validator is missing.", "skill_package": "{skill_package}", "outputs": {<each deliverable §2 wrote, as "metadata", "skill_md" or "context_snippet" with its path>}, "details": {"cause": "frontmatter-validator-missing"}}` as `{run_dir}/halt.json` and run `uv run {emitEnvelopeHelper} emit-halt --workflow skf-quick-skill --run-dir "{run_dir}" --result-dir "{skill_package}" --target stderr < "{run_dir}/halt.json"`.

```bash
uv run {frontmatterValidator} "{skill_package}/SKILL.md" --skill-dir-name '{repo_name}' > "{run_dir}/frontmatter.json"
```

The validator writes its JSON, with `status` (`pass`/`fail`), `issues[]` (each with `severity`, `field` and `message`) and `frontmatter` (the parsed name and description), to `{run_dir}/frontmatter.json`, where §6 reads the issues.

### 4. Scan for Security Issues

Run the scan whether or not SKF Skill Check printed a result. Use `{securityScanHelper}` (SKF's `skf-security-scan.py` helper under the module root) and run it on the written package, with the longest timeout your shell tool takes (it stops scanning at 110 seconds, and one very long line can hold it past that):

```bash
uv run {securityScanHelper} run --package "{skill_package}" > "{run_dir}/security.json"
```

It runs SKF's built-in security checks, which need no account or token, so every run scans the package; rely on the JSON it prints, never on an exit code. Bind `{security_result}` ← its `security_result` (`pass`, `warn` or `skipped`) and `{security_note}` ← its `note` in `{run_dir}/security.json`, whose `findings[]` §6 lists as advisory validation issues: security findings do not block output. For `skipped`, log "security scan skipped: {security_note}" in the validation results. When `{securityScanHelper}` is missing, bind `{security_result}` ← `skipped` and `{security_note}` ← `skf-security-scan.py missing`; when the file holds no JSON object, bind `skipped` and `skf-security-scan.py printed no result`. Log either one as a skipped scan.

**Every skipped scan goes to the run log too**, these two included, so a headless caller reads why `security_result` is `skipped`: write `security-scan-skipped: {security_note}` to `{run_dir}/security-warning.txt` with a file write, never `echo` (the note can hold quotes or a path), then run:

```bash
uv run {emitEnvelopeHelper} record --run-dir "{run_dir}" --warning "$(cat "{run_dir}/security-warning.txt")"
```

### 5. Validate Body, Snippet, and Metadata via skf-validate-output.py

Run the shared output validator against the on-disk skill package: it performs the body-structure, snippet-format, and metadata-shape checks. Pass `--skip-frontmatter` since §3 has already covered frontmatter.

`{outputValidator}` is `{outputValidatorHelper}`, SKF's `skf-validate-output.py` helper under the module root. If it is missing, HARD HALT with **exit code 3 (resolution-failure)**, in interactive mode too: "**`{skill_package}` was written but not validated.** SKF's output validator (`skf-validate-output.py`) is missing from {project-root}/_bmad/skf/scripts/, so ask the bmad skill to run `bmad setup skf` from the project root, then re-run." Stage `{"phase": "write-and-validate", "halt_reason": "resolution-failure", "reason": "The skill was written but not validated: the output validator is missing.", "skill_package": "{skill_package}", "outputs": {<each deliverable §2 wrote, as "metadata", "skill_md" or "context_snippet" with its path>}, "details": {"cause": "output-validator-missing"}}` as `{run_dir}/halt.json` and run `uv run {emitEnvelopeHelper} emit-halt --workflow skf-quick-skill --run-dir "{run_dir}" --result-dir "{skill_package}" --target stderr < "{run_dir}/halt.json"`. Otherwise run:

```bash
uv run {outputValidator} "{skill_package}" --generated-by quick-skill --skip-frontmatter > "{run_dir}/output.json"
```

The validator writes its JSON, with `result` (PASS/FAIL), `validation.skill_md.body[]`, `validation.context_snippet.issues[]`, `validation.metadata.issues[]` and a severity-bucketed `summary`, to `{run_dir}/output.json`, where §6 reads the issues.

### 6. Report Validation Results

Use `{validationSummaryHelper}` (SKF's `skf-summarize-validation.py` helper under the module root). If it is missing, HARD HALT with **exit code 3 (resolution-failure)**, in interactive mode too: "**`{skill_package}` was written and validated, but its validation was not summarized.** SKF's validation summarizer (`skf-summarize-validation.py`) is missing from {project-root}/_bmad/skf/scripts/, so ask the bmad skill to run `bmad setup skf` from the project root, then re-run." Stage `{"phase": "write-and-validate", "halt_reason": "resolution-failure", "reason": "The skill was written and validated, but its validation was not summarized: the validation summarizer is missing.", "skill_package": "{skill_package}", "outputs": {<each deliverable §2 wrote, as "metadata", "skill_md" or "context_snippet" with its path>}, "details": {"cause": "validation-summarizer-missing"}}` as `{run_dir}/halt.json` and run `uv run {emitEnvelopeHelper} emit-halt --workflow skf-quick-skill --run-dir "{run_dir}" --result-dir "{skill_package}" --target stderr < "{run_dir}/halt.json"`. Otherwise summarize the files §3, §4 and §5 saved, from the folder §3 ran SKF Skill Check in. Pass every flag on every path: a file no check wrote counts nothing.

```bash
uv run {validationSummaryHelper} --skill-check "{run_dir}/skill-check.json" --frontmatter "{run_dir}/frontmatter.json" --output "{run_dir}/output.json" --security "{run_dir}/security.json" --skill-dir "{skill_package}" > "{run_dir}/validation-summary.json"
```

Bind `{quality_score}` ← `quality_score` (SKF Skill Check's score for this skill, null when it printed no JSON or reported no score) and `{validation_issues}` ← `validation_issues` from `{run_dir}/validation-summary.json`. Under the SKILL.md, context-snippet.md, metadata.json and Security headings below, list the entries of that file's `issues.skill_md`, `issues.context_snippet`, `issues.metadata` and `issues.security`, each with its `check`, `severity`, `message` and `line`: the issues the counts count. List beside them the notes §3 recorded, which count nothing: the rebuild notes, the rewrite note, the guard note, "SKF Skill Check failed", "description guard unavailable" and the guard's high-severity issues. List §2's "no exports documented" note there too, when §2 recorded it.

"**Validation complete:**

**SKILL.md:** {pass/issues found}{ (quality score: {quality_score}/100), only when `{quality_score}` is not null}
{the §2 note "no exports documented: SKILL.md describes the package from its README alone", only when §2 recorded it}
{list any issues}
{list the auto-fixed issues: the §3 rebuild note when the frontmatter was rebuilt, the §3 rewrite note when `{skill_md_changed}` is true, and the §3 description-guard note when the guard restored the description}

**context-snippet.md:** {pass/issues found}
{list any issues}

**metadata.json:** {pass/issues found}
{list any issues}

**Security:** {security_result}
{`{security_note}`, then each §4 security finding}

**Overall:** {pass / N issues found}

{If issues found:}
These issues are advisory for community-tier skills: fix them in the written files, or re-run Quick Skill once the source or the hints change.

**Proceeding to finalize...**"

Step 6 §3's summary carries `{quality_score}`, `{validation_issues}` and `{security_result}`.

### 7. Auto-Proceed to Finalize

Once deliverables are written to `{skill_package}` and validation is reported (advisory), load and execute {nextStepFile} to finalize; when `{headless_mode}` is true, print this step's `done` event and step 6's `start` event first (`references/halt-contract.md`).

