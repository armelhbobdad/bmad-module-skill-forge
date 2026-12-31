---
nextStepFile: 'execute.md'
# {dropRosterHelper}: the §2 roster.
dropRosterHelper: 'scripts/drop-roster.py'
# {skillInventoryHelper}: the §8b purge check.
skillInventoryHelper: '{project-root}/_bmad/skf/scripts/skf-skill-inventory.py'
# {dirSizesHelper}: the §9b size of the folders in scope.
dirSizesHelper: 'scripts/dir-sizes.py'
# {emitEnvelopeHelper}: the §8 decision record, the §10 dry-run preview and every halt envelope.
emitEnvelopeHelper: '{project-root}/_bmad/skf/scripts/skf-emit-result-envelope.py'
# {rebuildManagedSectionsHelper}: the §9b context files step 2 rebuilds.
rebuildManagedSectionsHelper: '{project-root}/_bmad/skf/scripts/skf-rebuild-managed-sections.py'
---

# Step 1: Select Drop Target

## STEP GOAL:

Identify exactly what the user wants to drop: which skill, which version(s), and whether the drop is a soft deprecation (manifest-only) or a hard purge (files deleted). Enforce the active version guard, gather the list of affected directories, and obtain explicit user confirmation before any write or delete operation is scheduled.

## Rules

- Focus only on selection, validation, and confirmation: do not change the manifest, a context file or a skill folder (this step writes only its envelope payloads, in `{run_dir}`)
- Present selections clearly so the user can verify scope, mode, and blast radius
- **Interactive cancel (every gate below):** at any prompt, `cancel` / `exit` / `[X]` / `q` / `:q` → display "Cancelled: no changes were made." and HALT (exit code 6, `halt_reason: "user-cancelled"`). Stated once here; the §10 commit gate adds its own tip on top of this.
- When a helper is not bound, read it again from this file's frontmatter: `{emitEnvelopeHelper}` and `{rebuildManagedSectionsHelper}`.

## Halts

Every HALT in this step names its exit code, `halt_reason` and phase. In headless mode it also prints its envelope through the shared emitter before it stops (`{run_dir}` comes from SKILL.md On-Activation §4): stage `{run_dir}/halt.json` as `{"phase": "<phase>", "reason": "<the halt message>", "halt_reason": "<halt_reason>", "exit_code": <code>}` plus the envelope fields the site names (and `"path"` when the halt names one), then run

```bash
uv run {emitEnvelopeHelper} emit-halt --workflow skf-drop-skill --run-dir "{run_dir}" --target stderr < "{run_dir}/halt.json"
```

and display the line it prints verbatim. Write the payload as valid JSON: in the halt message and `path`, replace each backslash with /, then escape each double quote as `\"`. The emitter gives every field the site leaves out its default (`null`, `[]` or `false`) and checks `exit_code` against `halt_reason`. If it exits non-zero or prints no line, display the halt message alone. An interactive HALT displays its message, emits nothing and then deletes the run folder (`rm -rf "{run_dir}"`), which nothing reads after it.

## MANDATORY SEQUENCE

### 2. Read the Roster

Read every skill this drop can offer in one call:

```bash
uv run {dropRosterHelper} skills "{skills_output_folder}" --forge-data-folder "{forge_data_folder}" [--skill='{skill_name}']
```

Pass `--skill` when a `skill_name` argument was supplied: the roster then holds that skill only. Bind `{roster}` ← the result.

- **`code` is `manifest-corrupt`** (the file exists but does not parse): halt with "**Export manifest is corrupt** at `{skills_output_folder}/.export-manifest.json`: fix or remove the file before dropping." HALT (exit code 3, `halt_reason: "manifest-corrupt"`, phase `select:manifest-read`, path `{skills_output_folder}/.export-manifest.json`) with the halt envelope.
- **Any other non-zero exit, or no JSON on stdout:** HALT (exit code 4, `halt_reason: "write-failed"`, phase `select:roster`) with the halt envelope: "SKF cannot list the skills to drop: {the result's `error`, or the first stderr line}. Nothing was changed. Add Skill Forge again with the skills CLI at the installed version (`npx skills@~1.13.1 add "armelhbobdad/bmad-module-skill-forge#v<version>" --skill "*"`, with -g for a global install; a person runs it and reads the security findings before answering, in their own terminal, not one a coding agent opened, where the skills CLI asks nothing, and an agent never runs it with a flag that skips them; `<version>` is the `version` under `[bmod]` in `bmod-skf/bmod.toml` in your skills folder), then ask the bmad skill to run `bmad setup skf` from the project root."

### 3. List Available Skills

`{roster}.skills` holds every skill in the export manifest and every skill SKF generated that the manifest does not list (`purge_only` true: a draft, which only a purge can drop), each with its `versions` newest first. Bind `{not_offered}` ← the names in `{roster}.not_offered`: folders holding a skill SKF did not generate, which the roster never offers. When `{roster}.inventory` is false (the inventory helper could not run), the roster holds the manifest skills alone, because SKF cannot check that it generated a folder the manifest does not list, and `{not_offered}` is empty.

**If the combined roster is empty** (`{roster}.empty` is true):

- When a skill name was supplied as an argument and it is in `{not_offered}`, take the §4 refusal for that folder first, in either mode: display its message and HALT (exit code 5, `halt_reason: "not-skf-output"`, phase `select:roster`), with `skill: "{name}"` in the halt envelope.
- Otherwise halt with "**Drop Skill: nothing to drop.** No skills found in `{skills_output_folder}/` and no entries in `.export-manifest.json`. Run `[CS] Create Skill` first." When `{not_offered}` is non-empty, append: "Left untouched (not SKF output): {not_offered}." HALT (exit code 3, `halt_reason: "nothing-to-drop"`, phase `select:roster`) with the halt envelope.

When a `skill_name` argument was supplied, show no list: §4 takes the name. Otherwise display the combined list with the skills numbered from 1, each skill's versions in the roster's order, each with its `status` ("on disk only" when its `in_manifest` is false) and a trailing `*` on the one whose `active` is true; a `purge_only` skill shows "(not in manifest: purge only)" in place of its versions. When `{not_offered}` is non-empty, show one line under the list: "Not offered (not SKF output): {not_offered}".

### 4. Ask Which Skill

**GATE [default: use args]:** when a `skill_name` argument was supplied, take it as the answer below in either mode, without showing the prompt; the two checks that follow still apply, and an interactive run whose supplied name fails one runs §2's call again without `--skill` and shows §3's list before it asks. When none was supplied, headless mode HALTs (exit code 2, `halt_reason: "input-missing"`, phase `select:skill`) with the halt envelope: "headless mode requires skill name argument." Interactive mode asks:

"**Which skill would you like to drop?**
Enter the skill name or its number from the list above, or `cancel` / `exit` / `:q` to abort."

Wait for user input. Accept either the numeric index or the skill name (exact match).

- **If the input names a folder in `{not_offered}`:** display "**`{name}` is not SKF output: nothing was changed.** `{skills_output_folder}/{name}/` has no SKF marker in its `metadata.json`, so SKF will not delete it. A shared `{skills_output_folder}` is supported: SKF leaves the skills it did not generate alone, so manage `{name}` yourself (to remove it, delete that folder). Only if `{skills_output_folder}` holds a module's own source rather than skills, set `skills_output_folder` under `[modules.skf]` in `{project-root}/_bmad/custom/config.toml` to a folder of its own, move your SKF skills there and re-run `/skf-init-forge`." When that folder's `{roster}.not_offered` entry has a non-empty `errors` list (for example, the folder is a link), show those errors in place of the marker sentence.
  - **Interactive:** Re-display the list and ask again.
  - **Headless (`{headless_mode}` is true):** HALT (exit code 5, `halt_reason: "not-skf-output"`, phase `select:skill`), with `skill: "{name}"` in the halt envelope.
- **If the user's input does not match any listed skill:**
  - **Interactive:** Re-display the list and ask again.
  - **Headless (`{headless_mode}` is true):** the supplied `skill_name` argument resolves to no skill in the combined list, and there is no further input to re-prompt for. HALT (exit code 2, `halt_reason: "input-invalid"`, phase `select:skill`) with the halt envelope: "headless mode: skill argument `{supplied value}` does not match any listed skill."

Store the selection as `target_skill`, and `target_in_manifest` ← its `{roster}.skills` entry's `in_manifest`: the sections below restrict the drop options of a skill the manifest does not list.

### 5. Display Version Details

Bind `{version_rows}` ← the `versions` of `{target_skill}`'s roster entry (the manifest's and the on-disk versions, newest first, each with its manifest `status`, `in_manifest`, `on_disk`, `last_exported` and `ides`) and `{version_counts}` ← its `counts` (`non_deprecated` counts the manifest versions whose `status` is not `"deprecated"`, and `on_disk` the version folders); §6 to §9b read them.

**If `target_in_manifest = true`**, display every `{version_rows}` entry with `in_manifest` true: its version, its `status` with a trailing `*` on the row whose `active` is true, its `last_exported` and its `ides`.

**If `target_in_manifest = false`**, display each `{version_rows}` entry whose `on_disk` is true, newest first, or "(flat layout)" when the roster entry's `layout` is "flat".

For each entry of the roster entry's `unusable_versions`, in either case, display its `message`: no command can hold that version's name, so `{version_rows}` leaves it out, and only a drop of the whole skill takes it.

### 6. Ask Scope

**GATE [default: use args]:** the `version` argument answers this section in either mode, so a supplied value is never asked for again: `all`, `older` or one version.

**If `target_in_manifest = false`:** a draft skill can only be dropped as a whole. A `version` argument other than `all` asks for less, and the drop never widens it to every version: HALT (exit code 2, `halt_reason: "input-invalid"`, phase `select:scope`) in either mode, with `skill: "{target_skill}"` in the halt envelope: "`{target_skill}` has no manifest entry, so only the whole skill can be dropped. Re-run with `version=all`." Otherwise (no `version` argument, or `all`), skip the prompt: set `target_versions = "all"` and `is_skill_level = true`, then proceed to section 7.

**If `target_in_manifest = true`:** a `version` argument of `all` takes **[A]** below, `older` takes **[O]**, and any other value takes **[N]** with that value as the answer to "Which version?", without showing either prompt. With no `version` argument, headless mode HALTs (exit code 2, `halt_reason: "input-missing"`, phase `select:scope`), with `skill: "{target_skill}"` in the halt envelope, rather than guess between one version and the whole skill: "headless mode requires a `version` argument for `{target_skill}`: `all`, `older`, or one of its versions ({each `{version_rows}` entry with `in_manifest` true})." Interactive mode asks:

"**Drop which version(s)?**

- **[N]** Specific version: soft deprecate or hard purge a single version
- **[O]** Older versions: every manifest version except the active one
- **[A]** All versions: drops the entire skill (skill-level operation)
- **[X]** Cancel and exit (or type `cancel` / `exit` / `:q`)"

Wait for user selection.

**If [N] Specific version:**

"**Which version?** Enter the version string (e.g. `0.5.0`)."

Wait for user input (a supplied `version` argument is the input). Validate that the version is a `{version_rows}` entry with `in_manifest` true.

- **If it does not match (interactive):** repeat the prompt.
- **If it does not match (headless, `{headless_mode}` is true):** the supplied `version` argument is not a `{version_rows}` entry with `in_manifest` true, and there is no further input to re-prompt for. HALT (exit code 2, `halt_reason: "input-invalid"`, phase `select:scope`), with `skill: "{target_skill}"` in the halt envelope: "headless mode: version argument `{supplied value}` does not exist in `{target_skill}`'s versions." When `{supplied value}` is the `version` of an `unusable_versions` entry, the message is that entry's `message`.

Set `target_versions = [<selected version>]` and `is_skill_level = false`.

**If [O] Older versions:** set `target_versions` ← the `older_versions` of `{target_skill}`'s roster entry (its manifest versions that are neither active nor deprecated, newest first) and `is_skill_level = false`. When that list is empty:

- **Interactive:** display "`{target_skill}` has no older version to drop: every version but the active one is already deprecated." and ask again.
- **Headless (`{headless_mode}` is true):** HALT (exit code 2, `halt_reason: "input-invalid"`, phase `select:scope`), with `skill: "{target_skill}"` in the halt envelope: "headless mode: `{target_skill}` has no older version to drop: every version but the active one is already deprecated."

**If [A] All versions:**

Set `target_versions = "all"` and `is_skill_level = true`.

### 7. Active Version Guard

**GATE [default: use args]:** a `keep` argument answers this section in either mode; with none, a headless run takes the refusal below.

When a `keep` argument was supplied, check it first, in either mode: it names a `{version_rows}` entry that is not in `target_versions`, with `in_manifest` and `on_disk` true and a `status` other than `"deprecated"`, and `target_versions` is not `"all"`. When it does not, HALT (exit code 2, `halt_reason: "input-invalid"`, phase `select:active-version-guard`), with `skill: "{target_skill}"` in the halt envelope: "`keep` argument `{supplied value}` is not a version of `{target_skill}` this drop can keep: name a manifest version that is on disk, not deprecated and not dropped by this run." When it does, bind `keep_version` ← it.

When `target_in_manifest` is true, one version was selected (§6 [N]), its `{version_rows}` entry's `status` is `"active"`, `{version_counts}.non_deprecated` (§5) is above `1` and no `keep_version` is bound, the drop would leave `{target_skill}` without an active version:

- **Interactive, when `{target_skill}`'s roster entry has a `keep_candidate` other than `{version}`:** ask

  "**`{version}` is the active version of `{target_skill}`,** and other non-deprecated versions still exist.

  - **[K]** Keep `{keep_candidate}`: make it active, then drop `{version}`
  - **[A]** All versions: drop every version of `{target_skill}` at once
  - **[X]** Cancel and exit (or type `cancel` / `exit` / `:q`)"

  Wait for user selection. On [K], bind `keep_version` ← `{keep_candidate}`. On [A], set `target_versions = "all"` and `is_skill_level = true`.
- **Otherwise** (a headless run, or no such `keep_candidate`): refuse the drop with the message below and HALT (exit code 5, `halt_reason: "active-version-guard-refused"`, phase `select:active-version-guard`), with `skill: "{target_skill}"` and `versions_affected: ["{version}"]` in the halt envelope.

"**Cannot drop the active version `{version}`.**
Other non-deprecated versions of `{target_skill}` still exist. To proceed, either:

**(a)** Make the version you keep active first: run `[EX] Export Skill {target_skill} --version <version to keep>`, which points the `active` link at that version, exports it and archives `{version}`, then return here to drop `{version}`, OR

**(b)** Use the `[A] All versions` option to drop every version of `{target_skill}` at once."

In (a), `<version to keep>` is the `keep_candidate` of `{target_skill}`'s roster entry; when it is null, show `<version to keep>` as written. A headless refusal whose `keep_candidate` is neither null nor `{version}` ends with: "Or re-run with `keep={keep_candidate}` to make `{keep_candidate}` active and drop `{version}` in one run."

When `{headless_mode}` is true and `keep_version` is bound, record the keep as an auto-decision: stage `{run_dir}/decision.json` as `{"gate": "select.active-guard", "default_action": "use args", "taken_action": "keep <keep_version>", "reason": "keep argument"}` and run the §8 `record` command. If the command fails, go on: only that entry is lost.

When the guard does not apply, or [K] or [A] answered it, continue to §8.

### 8. Ask Mode

**GATE [default: use args]:** a `mode` argument answers this section in either mode, and an interactive run with none asks; the cases below say when the run HALTs instead. When `{headless_mode}` is true, record the `drop_mode` this section sets as an auto-decision before §8b runs: stage `{run_dir}/decision.json` as `{"gate": "select.mode", "default_action": "use args", "taken_action": "<drop_mode>", "reason": "<mode_source>"}` and run

```bash
uv run {emitEnvelopeHelper} record --run-dir "{run_dir}" --decision < "{run_dir}/decision.json"
```

If the command fails, go on: only that entry is lost.

**If `target_in_manifest = false`:** Skip this prompt; soft-deprecate is meaningless without a manifest entry to mark, so only a purge applies. Take the first case that matches:

1. A `mode` argument other than `purge`: HALT (exit code 2, `halt_reason: "input-invalid"`, phase `select:mode`), with `skill: "{target_skill}"` in the halt envelope: "`{target_skill}` has no manifest entry, so there is nothing to deprecate. Re-run with `--mode purge` to delete it."
2. `{headless_mode}` is true and no `mode` argument was passed: HALT (exit code 2, `halt_reason: "input-missing"`, phase `select:mode`), with `skill: "{target_skill}"` in the halt envelope: "headless mode: `{target_skill}` has no manifest entry, so only a purge applies; re-run with `--mode purge`."
3. Otherwise force `drop_mode = "purge"` (bind `mode_source = "draft-skill-forced-purge"`), inform the user: "**Mode forced to purge:** `{target_skill}` has no manifest entry, so there is nothing to deprecate. The skill's on-disk directories will be deleted.", and apply §8b. An interactive run still confirms the purge at §10.

**If `target_in_manifest = true`:**

**If a `mode` argument was supplied at invocation:** if it is `"deprecate"` or `"purge"`, set `drop_mode` from it and bind `mode_source = "--mode argument"`. If a `mode` arg was supplied but is not one of `deprecate` / `purge`, HALT (exit code 2, `halt_reason: "input-invalid"`, phase `select:mode`), with `skill: "{target_skill}"` in the halt envelope: "invalid `--mode` value `{supplied}`: expected `deprecate` or `purge`."

**Otherwise:** If `{headless_mode}` is true (no `mode` arg), there is no input to prompt for: HALT (exit code 2, `halt_reason: "input-missing"`, phase `select:mode`), with `skill: "{target_skill}"` in the halt envelope: "headless mode requires `--mode deprecate|purge` to set the drop mode." Otherwise, prompt the user. Before showing the menu, run the §8b purge check at the current scope; when `{purge_verdict}` is not `"ok"`, leave out **[P]** and add the line "Purge is not offered: {the §8b refusal message for `{purge_reason}`}."

"**How should this be dropped?**

- **[D]** Deprecate (soft): mark the version as `deprecated` in the manifest. Files remain on disk. Export-skill will exclude it from all platform context files. Reversible by editing the manifest.
- **[P]** Purge (hard): deprecate and delete {affected_directories} from disk (a forge folder SKF did not generate stays where it is). **Irreversible.**
- **[X]** Cancel and exit (or type `cancel` / `exit` / `:q`)"

Wait for user selection.

Set `drop_mode` to `"deprecate"` (on D) or `"purge"` (on P).

### 8b. Purge Guard

**The purge check.** Run it at the scope §6 or §7 chose, once for a whole skill and once per `target_versions` entry for a version-level drop, and reuse its result wherever this step reads it (§8's menu, the guard below and §9). Use `{skillInventoryHelper}` (SKF's `skf-skill-inventory.py` helper under the module root):

```bash
uv run {skillInventoryHelper} "{skills_output_folder}" --skill '{target_skill}' --purge-check [--purge-version '{version}'] --forge-data-folder "{forge_data_folder}"
```

Pass `--purge-version '{version}'` with each version of a version-level drop (`is_skill_level = false`) and leave it out for a whole skill. From its `purge_check`, bind `{purge_verdict}` ← `verdict`, `{purge_reason}` ← `reason`, `{purge_detail}` ← `detail`, `{purge_entries}` ← `offending_entries`, `{affected_directories}` ← `affected_directories`, `{forge_left_in_place}` ← `forge_left_in_place` and `{forge_errors}` ← `forge_errors`. When §6 took [O] Older versions, merge the results in `target_versions` order, even a single one: the first whose `verdict` is not `"ok"` (else the first) gives `{purge_verdict}`, `{purge_reason}`, `{purge_detail}`, `{purge_entries}` and the `{version}` the guard's message names, `{affected_directories}` and `{forge_errors}` join every result's lists in order, and `{forge_left_in_place}` is the list of their non-null values, or null when every one is null. The helper alone decides what a purge may delete: `{purge_reason}` names the rule that refused, and `{forge_left_in_place}` the forge folder a purge leaves where it is because SKF did not generate it.

When `{skillInventoryHelper}` is missing, `{roster}.inventory` is false, the call exits non-zero, or its result has no `purge_check` (an installed `skf-skill-inventory.py` older than the flag), bind `{purge_verdict}` and `{purge_reason}` to `"unknown"`: SKF cannot check what it would delete. Over several versions, one such call makes the whole check `"unknown"`.

**The guard.** Skip it when `drop_mode == "deprecate"`. When `{purge_verdict}` is not `"ok"`, HALT (exit code 5, `halt_reason: "not-skf-output"`, phase `select:purge-guard`) with the message for `{purge_reason}`, and `skill: "{target_skill}"` and `drop_mode: "purge"` in the halt envelope.

- `skill-mixed-whole`: "**Purge refused: `{skills_output_folder}/{target_skill}/` also holds entries SKF did not generate:** {purge_entries}. Nothing was deleted. Move them out of the folder and re-run. For a skill in the manifest, you can also purge a single version SKF generated, or use `--mode deprecate`. A version folder with no `metadata.json` can also be one that an interrupted update-skill run left behind; delete it yourself in that case."
- `skill-version-not-skf`: "**Purge refused: SKF did not generate `{skills_output_folder}/{target_skill}/{version}`** (it has no SKF marker in its `metadata.json`, or it is a link). Nothing was deleted. Use `--mode deprecate` to mark the version deprecated in the manifest only, or remove it yourself."
- `skill-version-mixed`: "**Purge refused: `{skills_output_folder}/{target_skill}/{version}` also holds entries SKF did not generate:** {purge_entries}. Nothing was deleted. Move them out and re-run, or use `--mode deprecate`."
- `skill-foreign`, `reserved-name` or `unknown`: "**Purge refused: SKF cannot confirm that it generated `{skills_output_folder}/{target_skill}/`:** {reason}. Nothing was deleted. Use `--mode deprecate` to mark it deprecated in the manifest only, or delete the folder yourself." `{reason}` is `{purge_detail}` (it names a link, or a `metadata.json` with no SKF marker); for `unknown` it is "the inventory helper in your skills folder could not run: {the roster's `inventory_error`}" when `{roster}.inventory` is false (that error names the fix for a missing file: the skills CLI, then `bmad setup skf`), else "the inventory helper is missing, or the installed `skf-skill-inventory.py` has no purge check; ask the bmad skill to run `bmad setup skf` from the project root".
- `forge-mixed-whole`: "**Purge refused: `{forge_data_folder}/{target_skill}/` also holds entries SKF did not generate:** {purge_entries}. Nothing was deleted. Move them out of the folder and re-run. For a skill in the manifest, you can also purge a single version SKF generated, or use `--mode deprecate`."
- `forge-version-mixed`: "**Purge refused: `{forge_data_folder}/{target_skill}/{version}/` holds entries SKF did not generate:** {purge_entries}. Nothing was deleted. Move them out and re-run, or use `--mode deprecate`."

### 9. Compute Affected Directories

`affected_directories` is the §8b purge check's list: the folders a purge at this scope deletes. In deprecate mode the list shows what the drop keeps on disk, and §10 presents it as retained. When the purge check has no verdict (`"unknown"`), build it from these paths instead: `{skills_output_folder}/{target_skill}/{version}` and `{forge_data_folder}/{target_skill}/{version}` for each `target_versions` entry of a version-level drop, `{skills_output_folder}/{target_skill}` and `{forge_data_folder}/{target_skill}` for a whole skill, each without a trailing `/`, and only once when both settings name one folder.

#### 9b. Compute Blast-Radius Metrics (for §10 summary)

Compute the three scalars §10's `Scope:` line shows:

- **`versions_count`**: the number of skill versions in scope, never counted by hand:
  - Version-level drop: the number of `target_versions` entries
  - Skill-level drop: `{version_counts}.non_deprecated` (§5) for a skill in the manifest (the deprecated versions are already absent from the active managed sections), and `{version_counts}.on_disk` for a draft

- **`bytes_total`**: the on-disk size of `affected_directories`. Delegate the recursive sum and the human label to the sizing helper rather than adding file sizes in-prompt:

  ```bash
  uv run {dirSizesHelper} sizes {each path in affected_directories, quoted, space-separated}
  ```

  Read `total_human` (e.g. `"4.2 MB"`) as `bytes_total`; a path that does not exist adds nothing. If the helper is unavailable, fall back to `du -sb` per path: the display is best-effort.

- **`context_files_count`**: the number of context files step 2 rebuilds. Map the `ides` list of SKF's config (On Activation's `ides`) through the IDE mapping export-skill writes the section with, using `{rebuildManagedSectionsHelper}`:

  ```bash
  uv run {rebuildManagedSectionsHelper} resolve-targets --ides='{ides}' --project-root "{project-root}"
  ```

  `{ides}` is the comma-joined list. Store `targets` as `target_context_files` (one `{context_file, skill_root, skill_roots, ides}` entry per file, so one for a `CLAUDE.md` that is a link to `AGENTS.md`; an IDE the mapping does not list, and an empty list, resolve to AGENTS.md with `.agents/skills/`), set `context_files_count` to its length, and show each `warnings[]` and `notes[]` line. When the helper exits non-zero, HALT (exit code 4, `halt_reason: "context-rebuild-failed"`, phase `select:context-files`), with `skill: "{target_skill}"` and `drop_mode: "{drop_mode}"` in the halt envelope: "SKF cannot resolve the context files to rebuild: {the helper's `error`, or its stderr when stdout holds no JSON}. Nothing was changed. Ask the bmad skill to run `bmad setup skf` from the project root."

### 10. Confirmation Gate

Display the full operation summary with the blast-radius summary line ahead of the path list so the user sees the scale before scanning paths:

```
**About to drop:**

  Skill:   {target_skill}
  Version: {each target_versions entry, comma-separated, or "ALL versions"}
  {if keep_version:} Keep:    {keep_version}, made the active version before the drop
  Mode:    {Deprecate (soft) | Purge (hard)}
  Scope:   {versions_count} version(s), ~{bytes_total} on disk, will rebuild {context_files_count} context file(s)
  Files:
    {for each path in affected_directories, list one per line}
    {or "(retained on disk: soft drop)" if drop_mode == "deprecate"}
    {if forge_left_in_place:} Left in place (not SKF output): {forge_left_in_place}{if forge_errors is non-empty: ": " + forge_errors}

{if drop_mode == "purge":}
  ⚠️  This operation cannot be undone. Files will be permanently deleted.
{else:}
  Files remain on disk. Reversible by manually editing the manifest.

Proceed? [Y/N]
```

**If `--dry-run` was passed**, it takes precedence over the headless auto-confirm: skip the Y/N prompt even when `{headless_mode}` is true, change nothing, and display the `[DRY RUN]` line with the resolved selection, so the user can re-run with the same values when ready to commit:

```
**[DRY RUN] No changes were made: preview above shows what would be dropped.**

Resolved selection:
  Skill:   {target_skill}
  Version: {"all" when is_skill_level == true, "older" when §6 took [O], else target_versions[0]}
  {if keep_version:} Keep:    {keep_version}
  Mode:    {Deprecate (soft) | Purge (hard)}
```

When `{headless_mode}` is true, stage the preview as `{run_dir}/result-context.json` and print its envelope. `would_delete` lists the folders a purge would delete, so an automator can check the blast radius before it runs the drop:

```json
{"status": "dry-run", "skill": "{target_skill}", "drop_mode": "{drop_mode}", "versions_affected": {target_versions}, "would_delete": {affected_directories when drop_mode is purge, else []}, "forge_left_in_place": {forge_left_in_place when drop_mode is purge, else null}}
```

```bash
uv run {emitEnvelopeHelper} emit --workflow skf-drop-skill --run-dir "{run_dir}" < "{run_dir}/result-context.json"
```

A dry run passes no `--result-dir`, so it writes no result file. Then, in either mode, delete the run folder (`rm -rf "{run_dir}"`) and HALT (exit code 0). In a headless run, display the line the emitter printed verbatim (the `message` of its stderr JSON when it exits non-zero) after the delete and before the HALT, with nothing after it, so a `claude -p` caller reads it as the final message. The manifest, filesystem, and context files are untouched.

**Otherwise (not a dry-run), GATE [default: Y]:** If `{headless_mode}`: auto-proceed with [Y], stage `{run_dir}/decision.json` as `{"gate": "select.confirm", "default_action": "Y", "taken_action": "Y", "reason": "headless auto-confirm"}` and run the §8 `record` command, and log: "headless: auto-confirmed drop of {target_skill}"

Wait for explicit user response.

- **If `Y`** → proceed to section 12
- **If `N`** (or `cancel` / `exit` / `[X]` / `:q`) → "**Cancelled.** No changes were made. (Tip: invoke with `--dry-run` next time to preview the operation without reaching the commit prompt.)" HALT (exit code 6, `halt_reason: "user-cancelled"`, phase `select:confirm`).
- **Any other input** → re-display the confirmation and ask again

### 12. Load Next Step

Step 2 reads the decisions this step bound where it made them: `target_skill`, `target_in_manifest`, `target_versions`, `drop_mode`, `is_skill_level`, `affected_directories`, `forge_left_in_place`, `keep_version` (null when §7 bound none) and `target_context_files`. `{nextStepFile}` performs the destructive mutation, so load it only after the §10 gate returned `Y`: chaining any earlier would drop without the user's explicit consent. Load, read the full file, and then execute it.

