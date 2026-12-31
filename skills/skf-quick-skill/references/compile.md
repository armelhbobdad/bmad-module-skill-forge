---
nextStepFile: 'write-and-validate.md'
skillTemplateData: '{skillTemplatePath}'
quickMetadataRendererHelper: '{project-root}/_bmad/skf/scripts/skf-render-quick-metadata.py'
composeDescriptionHelper: '{project-root}/_bmad/skf/scripts/skf-compose-description.py'
---

# Step 4: Compile

## STEP GOAL:

To assemble the best-effort SKILL.md document, context-snippet.md in Vercel-aligned indexed format, and metadata.json with `source_authority: community` from the extraction inventory. Present compiled output for review before validation.

## Rules

- Focus only on assembling the three output documents: write them only into `{run_dir}` (step 5 installs them)
- Follow template structure exactly from {skillTemplateData}
- Mark any sections with insufficient data as best-effort
- A HARD HALT stages the payload its site gives as `{run_dir}/halt.json` and runs `uv run {emitEnvelopeHelper} emit-halt --workflow skf-quick-skill --run-dir "{run_dir}" --target stderr < "{run_dir}/halt.json"`, unless its site names its own command, and a headless gate stages the decision its site gives as `{run_dir}/decision.json` and runs `uv run {emitEnvelopeHelper} record --workflow skf-quick-skill --run-dir "{run_dir}" --decision < "{run_dir}/decision.json"`. A HARD HALT prints, after its envelope, this step's `halt` event when `{headless_mode}` is true. Under `--batch` it ends only this target: then return to `references/batch-mode.md` §3, even when the halt reads as the end of the run (`references/halt-contract.md`).
- Bind each `{<stem>}` or `{<stem>Helper}` this step runs ← `helpers.<stem>` in the `helpers.json` SKILL.md On Activation step 1 wrote: in `{run_dir}`, or under `--batch` in the batch folder that holds it, the parent folder of `{run_dir}`. Take the `<stem>Helper` path above only when that file holds no `<stem>`. Each step below that resolves a helper from its frontmatter key binds it by this rule; its halt or fallback for a missing helper still applies, and fires only when neither the file nor the frontmatter key names a path that exists, as when the helper was removed after activation.

## Steps

### 1. Load Skill Template

Load {skillTemplateData} to understand:
- SKILL.md required and optional sections
- context-snippet.md Vercel-aligned indexed format

### 2. Assemble SKILL.md

Populate the SKILL.md section structure from `{skillTemplateData}` § "SKILL.md Section Structure" (the frontmatter skeleton and the Required/Optional section list live there) using extraction_inventory. The rules below are the deltas the template does not encode:

**Frontmatter rules (agentskills.io compliance):**
- `name` is `{repo_name}`: step 5 writes that folder and validates the name against it.
- `description`: non-empty, max 1024 chars, optimized for agent discovery. Use third-person voice ("Processes..." not "I can..." / "You can...") so it reads correctly in the agent's skill index. **It must contain a literal `Use when` clause and run to at least 50 characters:** step 5's SKF Skill Check tests for both (`description.use_when_phrase`, `description.min_recommended_length`) and takes 15 points off the quality score for each one missed, the score a campaign checks a Tier B skill against. `Use this when ...` or `Triggers on ...` on its own does not count. Lead with what the package is or does, in plain words from the README or the manifest (when neither says, as its name, language and exports show), without marketing claims, superlatives or second-person imperatives ("Build X" becomes "Builds X" only when the package itself builds X). Then add `Use when` and the tasks it serves (`Use when parsing JSON ...`), never a bare verb after it (`Use when parses ...`). Name only tasks the lead or an extracted export names, never one you infer; when neither names one, write `Use when working with {package_name} in a {language} project`, the language written as its users write it (TypeScript, Python, Go). Name the package as the manifest names it (what users install or depend on): `{package_name}` is the inventory's `package_name`, or `{repo_name}` when there is none or it names a multi-module parent (it ends in `-parent`, or the build has no exports of its own). The README tagline "A fast JSON parser for Node.js" with the export `parse` gives "Fast JSON parser for Node.js. Use when parsing JSON with {package_name} in a Node.js project." Over 1024 characters, shorten the lead, never the clause. It holds no angle bracket: the Claude platform refuses a description with an XML tag, so write `{name}` for `<name>` and `` `Array{T}` `` for `` `Array<T>` ``, as Create Skill does.
- No other frontmatter fields: only `name` and `description` for community skills

**Per-section override wiring:**
- **Description:** From `{overrides.description}` if set, used as written, except that each angle bracket becomes a curly brace (`Result<T>` becomes `Result{T}`: no skill can carry one, and §2's check below makes the change): the user chose its words and step 5's description guard keeps them, so never reword it, add a `Use when` clause to it or lengthen it, even when it has no such clause or runs under 50 characters (§5 says what that costs). An empty, blank (whitespace only) or over-1024-character override cannot be a skill's description: do not use it, word the description by the `description` rule above, record `uv run {emitEnvelopeHelper} record --run-dir "{run_dir}" --warning "description-override-dropped: --description was <empty, blank, or N characters long>, so it was not used"` naming which, and §5 says so. Otherwise from extraction_inventory.description (README-derived), worded by the `description` rule above.

**Check the description** before SKILL.md is written. `{composeDescriptionHelper}` is SKF's `skf-compose-description.py` helper under the module root; it counts characters in UTF-16 units, as step 5's SKF Skill Check does, so no length is counted by eye. Stage the description in a file, so no quote, backtick or `$` in it passes through the shell:

```bash
cat > "{run_dir}/description.json" <<'SKF_JSON'
{"description": "<the description>"}
SKF_JSON
uv run {composeDescriptionHelper} check --json-file "{run_dir}/description.json"
```

For `{overrides.description}`, a problem `empty` or `over-limit` is what drops it by the rule above (its `length` is the N of the warning), `angle-brackets` takes `sanitized` (the one change made to an override's words: no skill can carry an angle bracket), and `under-floor` and `no-use-when` leave it as written. For a description you worded, correct it once as each `problems[]` message says and check it again; a problem still left goes on to step 5, which scores it. A description with no problem is used as it is.
- **Key Exports:** From `{overrides.exports}` if set (comma-separated names parsed and trimmed; empty items skipped); otherwise from extraction_inventory.exports. List each with name, type, brief description

**Skills module** (`repo_shape: skills-module`): Unless `{overrides.exports}` is set, Key Exports lists the skills first, each with its description, then the menu codes, each with its description, display name and the skill it runs, in the inventory's order. Usage Patterns gives one entry per usage pattern a BMAD v6 `module-help.csv` gave the inventory; without one, it comes from the README as for a library. <!-- legacy migration input -->

**Stars from other packages** (`extraction_inventory.external_stars`): after the Key Exports list, one prose sentence per record, not a list item or table row: "`<source statement>` (`{file}` line {line}) also exports every name of `{specifier}`: see that package's documentation." `<source statement>` is the statement as the source writes it at `{file}` line {line}, read from `{run_dir}/src/{file}` without its closing `;`, not the record's `statement`, which writes `export type *` as `export *`. When that line is an `export type *`, which passes on only the package's types, write "every type" for "every name". List none of that package's names.

**Scripts & Assets Note** (add as an optional section when step 3's `{run_dir}/sniff.json` lists a `scripts/`, `bin/`, `assets/`, `templates/` or `schemas/` folder: its `asset_dir_count` is above 0): "This package may include scripts and assets. Run create-skill for full extraction with provenance tracking."

**If confidence is low**, include a note: "This skill was generated with limited source data. Consider running create-skill for a more thorough compilation."

Write the assembled SKILL.md to `{run_dir}/SKILL.md` with a file write, never `echo` or a heredoc: its examples come from the repository, and no text of them may reach the shell.

### 3. Generate Metadata JSON

Run the shared renderer. It applies the constants, takes the export list, the dependencies and the manifest's version from step 3's extraction files, probes the installed SKF's version for `tool_versions.skf`, computes export counts and the ISO 8601 UTC timestamp, and writes the canonical envelope (it does not read the template).

`{quickMetadataRenderer}` is `{quickMetadataRendererHelper}`, SKF's `skf-render-quick-metadata.py` helper under the module root. If it is missing, HARD HALT with **exit code 3 (resolution-failure)**, in interactive mode too: "**Cannot render `metadata.json` for `{repo_name}`.** SKF's quick metadata renderer (`skf-render-quick-metadata.py`) is missing from {project-root}/_bmad/skf/scripts/, so ask the bmad skill to run `bmad setup skf` from the project root." Stage `{"phase": "compile", "halt_reason": "resolution-failure", "reason": "Cannot render metadata.json for {repo_name}.", "skill_package": null, "details": {"cause": "quick-metadata-renderer-missing"}}` as `{run_dir}/halt.json`.

Stage the fields this step and step 1 decide through a quoted heredoc, so a description holding an apostrophe, a quote or a `$` reaches the file as written, then run the renderer:

```bash
cat > "{run_dir}/metadata-input.json" <<'SKF_JSON'
{"name": "{repo_name}", "description": "<the SKILL.md frontmatter description>", "version": <"{target_version}" or null>, "language": "{language}", "source_repo": "{resolved_url}", "source_root": "<path or empty>", "source_commit": "<source_ref or empty>", "source_package": "<package name or empty>", "compatibility": "<semver-range or empty>", "language_hint": <"{language_hint}" or null>, "scope_hint": <"{scope_hint}" or null>, "exports": <the --exports names as a JSON list, or null>}
SKF_JSON
uv run {quickMetadataRenderer} --input "{run_dir}/metadata-input.json" --extraction "{run_dir}/extract.json" --skf-root "{project-root}/_bmad/skf" --project-root "{project-root}" --output "{run_dir}/metadata.json"
```

Write each value as JSON: a string in double quotes with any `"` or `\` escaped, and `null` where the line says so. `version` is the version step 1 parsed from the target, else `null`, which takes the manifest's version (else `1.0.0`, also when that version is no single word, such as `${revision}`), and the renderer drops a leading `v`, so the tag pin `v2.0.3` gives version `2.0.3` while `source_commit` keeps the tag; it writes a local `source_root` relative to the project root or as `~/...`; `exports` is `{overrides.exports}` when set, else `null`, which takes the extraction's exports; an empty `source_package` takes the manifest's package name. Pass one `--extraction` per file step 3 wrote, the parent first: `{run_dir}/extract.json`, then each `{run_dir}/extract-module-<n>.json` of a multi-module build in `<n>` order and `{run_dir}/extract-added.json` when step 3 §3 staged it. Do not type the export list or the dependencies: the renderer reads them from those files.

The renderer writes `{run_dir}/metadata.json` and prints it on stdout. Read it as `metadata` for the §5 preview; §4 reads its `version`, and step 5 §2 installs that file.

If the renderer exits non-zero, its error line names the file or the field at fault: fix that file once (stage `metadata-input.json` again with the missing field, or write the extraction file it names again with quick-extract §3's `--empty-envelope` call, redirected to that file, with the reason `the renderer could not read <that file's name>`) and run the command again. If it fails a second time, HARD HALT with **exit code 3 (resolution-failure)**, in interactive mode too: "**Cannot render `metadata.json` for `{repo_name}`.** SKF's quick metadata renderer (`skf-render-quick-metadata.py`) failed twice: {its error line}." Stage `{"phase": "compile", "halt_reason": "resolution-failure", "reason": "Cannot render metadata.json for {repo_name}.", "skill_package": null, "details": {"cause": "quick-metadata-renderer-error"}}` as `{run_dir}/halt.json`; the error line, which can name an absolute path, is shown on screen only.

### 4. Generate Context Snippet

**If `{overrides.skip_snippet}` is true**, skip generation, write no `{run_dir}/context-snippet.md`, and note in the §5 preview: "context-snippet.md skipped per `--skip-snippet` override."

Otherwise, produce context-snippet.md in the Vercel-aligned indexed format from `{skillTemplateData}` § "context-snippet.md Format" (a target of 600 bytes per skill, about 150 tokens, the figure Export Skill's token report measures each snippet against; nothing in this step trims for it).

Its `{version}` is the `version` of `{run_dir}/metadata.json`, which §3 rendered.

If the assembled SKILL.md lacks a heading a snippet line anchors to, omit that line.

**If no exports:** Omit the api line.
**If no gotchas known:** Omit the gotchas line.
**If `repo_shape` is `skills-module`:** the api line names up to five skills, without `()`, and the key-types summary lists the menu codes when there are any.

Write it to `{run_dir}/context-snippet.md` with a file write too.

### 5. Present Compiled Output for Review

**If `{headless_mode}` is true**, skip the inline preview (no human reviewer reads it) and emit a one-line summary instead:

"Compiled: SKILL.md ({section_count} sections, {metadata.stats.exports_documented} exports), context-snippet.md (~{snippet_token_count} tokens), metadata.json (version {metadata.version}, confidence {confidence}). Auto-approving [C]."

Then proceed directly to §6: the GATE default action takes over.

**Otherwise (interactive mode):**

"**Compilation complete. Review before validation:**

---

**SKILL.md Preview:**

{Display `{run_dir}/SKILL.md` as it is on disk}

---

**context-snippet.md:**

{Display `{run_dir}/context-snippet.md`}

---

**metadata.json:** version {metadata.version}, confidence tier {metadata.confidence_tier}, {metadata.stats.exports_documented} exports documented (step 5 writes the full file)

---

{only in the first preview after §2 dropped `--description`: **Description:** your `--description` was {empty, blank, or N characters long, over the 1024 limit}, so it was not used and Quick Skill wrote this one from the extraction; [E] replaces it.}

{only in the first preview of a description that came from `--description` or [E] and holds no `Use when` clause (in any letter case) or runs under 50 characters: **Description:** kept as you wrote it (any angle bracket now a curly brace), but it {has no `Use when` clause, is under 50 characters, or both}, so SKF Skill Check will take 15 points off this skill's quality score for each (85 at most, 70 with both). [C] keeps it; [E] replaces it.}

**Extraction confidence:** {confidence}"

### 6. Present MENU OPTIONS

Display: **Select:** [C] Continue to Validation · [E] Edit description · [S] Adjust scope and re-extract · [Q] Quit without writing

#### Menu Handling Logic:

- **IF C**: Record the extractor warnings (below), then load, read entire file, then execute {nextStepFile}.
- **IF E**: Ask the user for a replacement description ("New description (1–1024 chars; SKF Skill Check scores it in full only with a `Use when` clause and at least 50 chars):"). When the reply is empty, blank (whitespace only) or over 1024 characters, say that a description holds 1 to 1024 characters and ask again; otherwise use it as written, as §2 uses an override. Run §2's check on the reply to tell those cases (`empty`, `over-limit`) and to take `sanitized` when it reports `angle-brackets`. Write `{run_dir}/SKILL.md` again with a file write, as §2 does, with the new frontmatter `description`, stage `{run_dir}/metadata-input.json` again with the new description and run §3's renderer command again, so `{run_dir}/metadata.json` carries it, then re-render the §5 preview from the files and redisplay this menu. Do not edit `metadata.json` by hand, and do not re-run extraction.
- **IF S**: Ask the user for an adjusted `scope_hint` ("New scope (e.g. `src/server/`, `packages/core/`):") and optionally a `language_hint`. A non-empty new language hint sets `language` to it, `language_resolution` to `hint` and `detected_languages` to `[]`, as step 1 §4 does for a hint. Update the extraction context with the new hints and delete the drafts (`rm -f "{run_dir}/SKILL.md" "{run_dir}/context-snippet.md"`), then load `references/quick-extract.md` to re-extract. The new extraction returns to §1 of this step on completion. Discards the prior compiled output.
- **IF Q**: HARD HALT with **exit code 6 (user-cancelled)**: "Compilation cancelled. No files written." Stage `{"phase": "compile", "halt_reason": "user-cancelled", "reason": "Compilation cancelled. No files written.", "skill_package": null}` as `{run_dir}/halt.json` (`references/halt-contract.md`). Do not proceed to validation; do not write any artifacts.
- **IF Any other**: Help the user adjust the compiled output (a free-form revision request): write the changed draft, `{run_dir}/SKILL.md` or `{run_dir}/context-snippet.md`, again with a file write, then re-render the §5 preview from the files and redisplay the menu. When the request changes the frontmatter `description`, do with the new one what **[E]** does: run §2's check on it first, and once SKILL.md is written stage `{run_dir}/metadata-input.json` again with it and run §3's renderer command again. Else `{run_dir}/metadata.json` keeps the old description, which step 5 §3 can write back into SKILL.md.

**Record the extractor warnings** on [C], headless included, and only then: the extraction is final, so a scope [S] or §4.5's [R] discarded leaves no warning behind. Write the warnings step 3 §5 lists under **Extractor warnings** (each copied as written, the `external_stars` ones left out) to `{run_dir}/extract-warnings.json` with a file write, never `echo` or a heredoc, as `{"warnings": [...]}` (`[]` when it lists none), then, from `{project-root}`, run `uv run {emitEnvelopeHelper} record --run-dir "{run_dir}" --warnings-file "{run_dir}/extract-warnings.json"`. If the call fails, go on: the warnings are advisory.

#### Gate:

- Halt and wait for user input after presenting the compiled output; only [C] (or a headless auto-approve) chains to `{nextStepFile}` for validation.
- **GATE [default: C]**: if `{headless_mode}`, auto-proceed with [C] Continue, log "headless: auto-approve compiled output", record the decision (stage `{"gate": "compile.review", "default_action": "C", "taken_action": "C", "reason": "headless: auto-approved the compiled output"}` as `{run_dir}/decision.json`), and print this step's `done` event and step 5's `start` event (`references/halt-contract.md`) before loading `{nextStepFile}`.

