---
nextStepFile: 'detect-mode.md'
# §6c creates the report under this hidden name and binds `{report_file}` to
# it; report.md §4c gives it its public name test-report-{skill_name}-{run_id}.md
# once its checks pass, a blocked run's included.
outputFile: '{forge_version}/.skf-test-report-{skill_name}-{run_id}.md'
templateFile: '{testReportTemplatePath}'
# The six section headings, one per line, that §6c checks the template for
# and report.md §4c checks the report for.
reportHeadingsFile: 'assets/report-headings.txt'
sidecarFile: '{sidecar_path}/forge-tier.yaml'
skillsOutputFolder: '{skills_output_folder}'
# `{emitEnvelopeHelper}` is bound at §0, before
# anything else: every HALT prints its headless envelope through it, and
# report.md §4c writes the result contract with it.
emitEnvelopeHelper: '{project-root}/_bmad/skf/scripts/skf-emit-result-envelope.py'
# `{frontmatterScript}` is SKF's `skf-validate-frontmatter.py`; §3a HALTs if
# it is missing.
frontmatterScriptHelper: '{project-root}/_bmad/skf/scripts/skf-validate-frontmatter.py'
# `{skillInventoryHelper}` is SKF's `skf-skill-inventory.py`. §2 runs its
# `resolve` command to choose the version under test and bind its paths,
# and runs it with `--skill` before a flat skill moves: only a flat skill
# whose metadata.json carries an SKF marker (`flat_skf`) is migrated. §1
# and §2 run it with `--near` to list the testable skills.
skillInventoryHelper: '{project-root}/_bmad/skf/scripts/skf-skill-inventory.py'
# `{forgeTierRwHelper}` is SKF's `skf-forge-tier-rw.py`; §4 HALTs if
# it is missing, unless `--tier` was passed. §4 runs its `effective`
# command once: it reads the tier and the tool flags from forge-tier.yaml
# and applies a valid `tier_override` from preferences.yaml.
forgeTierRwHelper: '{project-root}/_bmad/skf/scripts/skf-forge-tier-rw.py'
# `{checkWorkspaceDriftHelper}` is SKF's `skf-check-workspace-drift.py`; §5b HALTs
# if it is missing. It runs the workspace drift guard, once per repository
# of a stack skill.
checkWorkspaceDriftHelper: '{project-root}/_bmad/skf/scripts/skf-check-workspace-drift.py'
# `{sourceRootHelper}` is SKF's `skf-source-root.py`; §5 HALTs if it is
# missing. It gives the absolute path of the source root metadata.json records.
sourceRootHelper: '{project-root}/_bmad/skf/scripts/skf-source-root.py'
# `{runLockHelper}` is SKF's `skf-run-lock.py`; §6a HALTs if it is
# missing. §6a takes the run lock and the run id through it, and it stays
# bound for the rest of the run: SKILL.md Workflow Rules renew the lock
# through it as each stage from detect-mode.md to report.md starts, as each
# subagent finishes (its completion result or notification, never its
# launch; or, without subagents, as the main thread finishes a subagent's
# work), right before each subagent dispatch for 180
# minutes (or, without subagents, before the main thread starts a
# subagent's work) and after each by-eye read of source files, report.md
# §4c renews it before the result files, and every later HALT and
# report.md §7 release it.
runLockHelper: '{project-root}/_bmad/skf/scripts/skf-run-lock.py'
# §7 writes the documented inventory's floor with its `floor` command.
coverageInputsScript: 'scripts/load-coverage-inputs.py'
---

# Step 1: Initialize Test

## STEP GOAL:

Discover and validate the target skill, load forge tier state to determine analysis depth, create the test report document from template, and start the inventory reader.

**Halt envelope.** Every HALT in this step names its `halt_reason` and phase and carries exit code 1. Once §6a took the run lock, it releases the lock first, whatever the release prints: from `{project-root}`, run `uv run {runLockHelper} release --lock "{forge_version}/.test-skill.lock" --owner '{run_owner}'`. In headless mode it prints its envelope through `{emitEnvelopeHelper}` (§0). Until §6b has created the run folder, pass the payload on stdin, adding `"skill_name": "{skill_name}"` once §1 named the skill and `"path"` when the halt names one:

```bash
uv run {emitEnvelopeHelper} emit-halt --workflow skf-test-skill --target stderr <<'SKF_TS_HALT'
{"phase": "<phase>", "reason": "<the halt message>", "halt_reason": "<halt_reason>"}
SKF_TS_HALT
```

A halt whose message quotes a helper's text (its `error`, its `message` or its stderr, which can hold the backslashes of a Windows path) passes its fields as options instead, so no step types that text into JSON: add `--skill-name '{skill_name}'` once §1 named the skill and `--path "<path>"` when the halt names one, and pass the message on stdin in a quoted heredoc, on one line, each line break in it a space, so none of it can end the heredoc:

```bash
uv run {emitEnvelopeHelper} emit-halt --workflow skf-test-skill --target stderr --phase '<phase>' --halt-reason '<halt_reason>' --skill-name '{skill_name}' --reason - <<'SKF_REASON'
<the halt message, on one line>
SKF_REASON
```

Once §6b has created the run folder, write the stdin form's object, with `"report_path": "{report_file}"` once §6c created the report, to `{run_dir}/halt.json` and run `uv run {emitEnvelopeHelper} emit-halt --workflow skf-test-skill --run-dir "{run_dir}" --target stderr < "{run_dir}/halt.json"`. The emitter sets `status: "error"`, derives `exit_code` from `halt_reason` and stamps `run_id`. Display the line it prints, as the run's last line, then stop. If the emitter exits non-zero or prints no line, display the halt message alone. An interactive HALT displays its message and emits nothing. `references/invocation-contract.md` lists every `halt_reason`.

### 0. Resolve the Envelope Emitter

Use `{emitEnvelopeHelper}` (SKF's `skf-emit-result-envelope.py` helper under the module root), before any prompt or check; it stays bound for the run. If it is missing, HALT (`halt_reason: "helper-missing"`, phase `init:emitter`) and display only: "**test-skill cannot run without `skf-emit-result-envelope.py`, which is not installed.** Ask the bmad skill to run `bmad setup skf` from the project root." With no emitter, this HALT prints no envelope.

### 0b. Check the Runtime

Every step runs SKF's helpers through `uv run`, which also installs the dependencies each script declares (PEP 723), so a helper such as the frontmatter validator finds its PyYAML import. Confirm that `uv` is on `$PATH` (`command -v uv`). If it is missing, HALT (`halt_reason: "runtime-missing"`, phase `init:runtime`): "**test-skill needs `uv`, which is not on your PATH.** Install it (<https://docs.astral.sh/uv/getting-started/installation/>; it is a documented runtime prerequisite, see <https://armelhbobdad.github.io/bmad-module-skill-forge/getting-started/#prerequisites-full-reference>), then re-run." Nothing is written. The emitter runs through `uv` too, so display the halt message alone.

### 1. Receive the Skill Name

Bind `{skill_name}` from the workflow argument: a skill name, or a path inside `{skillsOutputFolder}`, which names the skill folder it lies in (its first folder under `{skillsOutputFolder}`).

**Recognized flags on the invocation:**
- `--allow-workspace-drift`: bypass the section 5b pre-flight guard that halts when local workspace HEAD does not match `metadata.source_commit`. Store `allow_workspace_drift: true` in workflow context when present; §5b decides whether drift was overridden and records it in the report frontmatter (`workspaceDrift`), which the later steps read. No effect when `source_commit` is unpinned or the source is not a git working tree.
- `--no-discovery`: skip the §4b Discovery Testing block in step 6 (report). Store `no_discovery: true` in workflow context when present.
- `--no-health-check`: skip the §7 health-check dispatch in step 6 (report). Store `no_health_check: true` in workflow context when present.
- `--tier=<Quick|Forge|Forge+|Deep>`: test at this tier, bypassing the §4 forge-tier.yaml sidecar HALT. Store `tier_flag: '<value>'` in workflow context when present; §4 will set `detected_tier` directly from this value and read neither forge-tier.yaml nor `tier_override`, so the flag wins over `tier_override`. A value that is not one of the four (case-sensitive) HALTs here, before anything runs (`halt_reason: "input-invalid"`, phase `init:flags`): "Error: --tier=<value> is not one of Quick, Forge, Forge+, Deep".
- `--threshold=<N>`: override the pass threshold for this run. §1b resolves it: CLI wins over per-pipeline defaults and the `workflow.default_threshold` scalar.
- `--discovery-catalog=all`: widen the discovery catalog of step 6 §4b.0. Store `discovery_catalog_all: true` in workflow context when present.
- `--surface=<export|command>`: the surface coverage-check §2b scores a CLI skill on; it wins over the brief's `scope.coverage_surface`. `command` makes the commands the source declares, read statically, decide the verdict, with the export score shown beside it; `export` keeps the export surface even where it counts no name. Store `coverage_surface: '<value>'` in workflow context when present. Any other value HALTs here, before anything runs (`halt_reason: "input-invalid"`, phase `init:flags`): "Error: --surface=<value> is not one of export, command".
- `--judge-claims=<on|off|changed>`: whether step 6 (report) §4c has a subagent read some of the skill's cited claims against the source, as advice. `on` reads the changed claims, then a sample of the others; `changed` reads only the changed ones, for the later rounds of a repair loop, and reads as `on` does unless the newest earlier ledger is of the same source and rules; `off` is the same as no flag. Store `judge_claims: '<value>'` in workflow context when present. A value that is not one of the three (case-sensitive), and the flag with no value, HALTs here, before anything runs (`halt_reason: "input-invalid"`, phase `init:flags`): "Error: --judge-claims=<value> is not one of on, off, changed". The flag given twice with two values HALTs the same way: "Error: --judge-claims is given twice, as <first> and <second>". Given twice with one value, it counts once.

**No skill name given.** In `{headless_mode}` there is no one to ask: HALT (`halt_reason: "input-missing"`, phase `init:skill-name`, no `skill_name` in the payload): "**test-skill needs a skill name.** Re-run with the name of the skill to test." Interactively, list the skills there are to test, then ask. Use `{skillInventoryHelper}` (SKF's `skf-skill-inventory.py` helper under the module root) (§2 uses it too; if it is missing, HALT (`halt_reason: "helper-missing"`, phase `init:skill-name`) with §2's not-found message) and run:

```bash
uv run {skillInventoryHelper} "{skillsOutputFolder}" --near ""
```

Show each `near[]` entry's `name` and `active_version` (`no active version` when it is null); when the helper exits non-zero, or `near[]` is absent or empty, show the create-skill line below instead. Then ask:

"**Which skill would you like to test?**

{the list above, or: No skill SKF generated is in `{skillsOutputFolder}` yet: run the **create-skill** workflow first.}

**Skill name:**"

### 1b. Resolve Per-Pipeline Quality Threshold

If `{pipeline_alias}` is set in the workflow data context (forwarded by the forger when TS runs inside a pipeline; see `shared/references/pipeline-contracts.md` Pipeline State), look up the alias in the per-pipeline threshold defaults table:

| Pipeline Alias | Default Threshold |
|----------------|-------------------|
| `forge-auto`   | 90                |
| `forge`        | 80                |
| `forge-quick`  | 80                |
| `campaign`     | 90                |

`effective_threshold` is the first of `--threshold=<N>` (`threshold_source`: `"CLI override ({N}%)"`), a bound `{defaultThreshold}` (`"workflow override ({N}%)"`), the table's value for `{pipeline_alias}` when the table lists it (`"pipeline default ({pipeline_alias} → {N}%)"`) and `80` (`"bundled default (80%)"`). §6c writes both into the report frontmatter (`threshold`, `thresholdSource`), and `references/score.md` §1 reads them from there: a long run's context may lose them, the report keeps them.

### 2. Validate Skill Exists (version-aware)

The inventory helper chooses the version to test and binds its paths by the Reading Workflows rules of the version-paths knowledge (the Manifest-lag guard included), so this step never walks the export manifest or the `active` link by hand. Use `{skillInventoryHelper}` (SKF's `skf-skill-inventory.py` helper under the module root) (unless §1 already did) and run:

```bash
uv run {skillInventoryHelper} resolve "{skillsOutputFolder}" --skill '{skill_name}' --forge-data-folder "{forge_data_folder}"
```

Bind from its `resolve` object:

- `{resolved_version}` ← `chosen_version`
- `{resolved_skill_package}` ← `skill_package`
- `{forge_version}` ← `forge_version`: the version's folder in the forge data, where this run writes its report, its result files and its lock
- `{forge_provenance_map}` ← `paths.provenance_map.path` and `{forge_evidence_report}` ← `paths.evidence_report.path`: the version folder's file when it exists, else the flat copy an older skill may still keep in `{forge_data_folder}/{skill_name}/`, else null. Every later step reads the provenance map and the evidence report through these two bindings, except coverage-check §4c: it checks the version folder's own map, whose lines update-skill moves.

Log each entry of `resolve.errors` (a broken `active` link, for example), and `resolve.manifest_error` when it is set (an export manifest that cannot be read), as an Info note, then act on `reason`:

- `manifest-and-link`, `manifest` or `link`: the export manifest or the `active` link names the version, and its package is on disk. Continue.
- `manifest-lags-link`: the `active` link names a version the manifest has not caught up with (the Manifest-lag guard). Continue, and emit the helper's `detail` as an Info note.
- `flat-layout`: fall back to the flat path `{skillsOutputFolder}/{skill_name}/` (`SKILL.md` sits at the skill folder root, with no version folder yet). Check that SKF generated it before anything moves:
  - Run `uv run {skillInventoryHelper} "{skillsOutputFolder}" --skill '{skill_name}'`, and bind `{group_flat_skf}` ← `skills[0].flat_skf` and `{group_errors}` ← `skills[0].errors`.
  - **`{group_flat_skf}` is true:** run `uv run {skillInventoryHelper} migrate "{skillsOutputFolder}" --skill '{skill_name}' --forge-data-folder "{forge_data_folder}"` and show its `message` as an Info note, keeping `flat-skill-migrated: {its message}` as a warning §6b records, then run the `resolve` command above again and bind its values anew: they now name the version folder. When `migrate` exits 1, HALT as the any-other-error case says, with its `error`.
  - **Otherwise** (`{group_flat_skf}` is false, the status is not `ok`, `skills[]` has no entry, or the helper is missing): do not migrate. HALT before anything moves (`halt_reason: "not-skf-output"`, phase `init:ownership`) with this message: "**`{skill_name}` is not SKF output: nothing was moved.** `{skillsOutputFolder}/{skill_name}/SKILL.md` has no SKF marker in the `metadata.json` beside it, so SKF will not move or test it. A shared `{skillsOutputFolder}` is supported: SKF leaves the skills it did not generate alone, so manage `{skill_name}` yourself. Only if `{skillsOutputFolder}` holds a module's own source rather than skills, set `skills_output_folder` under `[modules.skf]` in `{project-root}/_bmad/custom/config.toml` to a folder of its own, move your SKF skills there and re-run `/skf-init-forge`." When there is another reason, show it in place of the marker sentence: `{group_errors}` when it is non-empty (for example, the folder is a link, which SKF never moves), the helper's `error` when the status is not `ok`, and, when the helper is missing, that SKF could not check the marker because `skf-skill-inventory.py` is missing, so ask the bmad skill to run `bmad setup skf` from the project root.
- `missing`, or the helper stops with `SKILL_NOT_FOUND` or `DIR_NOT_FOUND`: no version of the skill is on disk, or the name names none. Take the not-found branch below.
- `newest-on-disk`: version folders exist, but neither the export manifest nor a working `active` link names one. The Reading Workflows rules test only a version one of them names, so take the SKILL.md error below.
- Any other error, or no JSON: HALT (`halt_reason: "helper-failed"`, phase `init:resolve`) with the helper's `error`, or its first stderr line when it printed no JSON. Nothing is written.

If the helper is missing, SKF can neither choose the version nor check a flat skill's marker. Nothing moves: when `{skillsOutputFolder}/{skill_name}/SKILL.md` exists, take the `flat-layout` case's Otherwise branch; else HALT (`halt_reason: "helper-missing"`, phase `init:resolve`) with "Error: cannot locate skf-skill-inventory.py at {project-root}/_bmad/skf/scripts/skf-skill-inventory.py. Ask the bmad skill to run `bmad setup skf` from the project root."

Check that the skill package contains required files:

**Required files:**
- `{resolved_skill_package}/SKILL.md`: the skill documentation
- `{resolved_skill_package}/metadata.json`: skill metadata

**Not found** (the `missing` case): the name may be mistyped or partial, so list the skills there are to test, closest to it first, rather than sending the user to create a skill that already exists:

```bash
uv run {skillInventoryHelper} "{skillsOutputFolder}" --near '{skill_name}'
```

Its `near[]` lists every skill SKF generated that has a SKILL.md, the `close` names first (one name holds the other, or they are similar). Say "**No version of `{skill_name}` is on disk.** {the helper's `detail` or `error`}", then show each `close` entry's `name` and `active_version`, or, when none is close, every entry, adding "If `{skill_name}` is a new skill, run the **create-skill** workflow first." When the helper exits non-zero, or `near[]` is absent or empty (a `{skillsOutputFolder}` that does not exist, say), show no list, only that create-skill line. Interactively, ask for the skill name again and run this section anew with it. In `{headless_mode}`, HALT (`halt_reason: "target-inaccessible"`, phase `init:resolve`) with that message, the close names written as "Did you mean: {names}?".

**If SKILL.md missing** (or the `newest-on-disk` case found no version to test): HALT (`halt_reason: "target-inaccessible"`, phase `init:resolve`) with "**Error: SKILL.md not found at `{resolved_skill_package}/SKILL.md`**

This skill has not been created yet. Run the **create-skill** workflow first." In the `newest-on-disk` case, say instead: "**Error: no version of `{skill_name}` is named for testing.** {the helper's `detail`}. Point `{skillsOutputFolder}/{skill_name}/active` at the version to test, then re-run."

**If metadata.json missing:**
"**Warning:** metadata.json not found. Proceeding with limited metadata. Some checks may be skipped." Keep `metadata-missing: no metadata.json in {resolved_skill_package}` as a warning §6b records.

### 3. Validate Frontmatter Compliance

**3a. Bind `{frontmatterScript}`** ← `{frontmatterScriptHelper}`, SKF's `skf-validate-frontmatter.py` helper under the module root. If it is missing, HALT (`halt_reason: "helper-missing"`, phase `init:frontmatter`) with: "Error: cannot locate skf-validate-frontmatter.py at {project-root}/_bmad/skf/scripts/skf-validate-frontmatter.py. Ask the bmad skill to run `bmad setup skf` from the project root." No test report is written.

**3b. Run the validator (30s timeout: the deterministic validator should finish in under 1s, and the cap only guards against runaway python).**

```bash
timeout 30s uv run {frontmatterScript} "{resolved_skill_package}/SKILL.md" --skill-dir-name '{skill_name}'
```

If the command trips the 30s wall-clock (exit code `124`), set
`tooling_status: frontmatter-validator-timeout` in workflow context; otherwise
set `tooling_status: ok`. Tooling health lives only there: `analysis_confidence`
names the source access coverage-check resolves, so neither overwrites the
other. Step 5 passes `tooling_status` to its scoring script, whose Cap 1 fails
any run whose tooling status is not `ok`, at every threshold.

Parse the JSON output. Treat each `status` value explicitly:

- `status: "pass"`: continue silently.
- `status: "warn"`: display the warning below, log each issue as a pre-check finding, and continue with testing. Frontmatter issues surface in the gap report alongside coverage/coherence findings.
- `status: "fail"`: **HALT** (`halt_reason: "frontmatter-invalid"`, phase `init:frontmatter`) with the message below. Frontmatter failure means the skill will be rejected by `npx skills add` and SKF Skill Check; shipping it would produce a false PASS downstream. The report does not exist yet (§6c creates it), so the envelope carries no `report_path`, like every HALT before §6c. A frontmatter-invalid target is the most common failure this gate exists to catch, so a headless orchestrator branches on its `halt_reason` (route to update-skill, or to create-stack-skill for a stack skill) rather than on an unlabelled failure.

```
**Warning/Error: SKILL.md frontmatter is non-compliant with agentskills.io specification.**

{list issues from the JSON output}

This skill will fail `npx skills add` and SKF Skill Check. {If warn:} Consider fixing frontmatter before proceeding (update-skill, or create-stack-skill for a stack skill, runs SKF Skill Check's `--fix`, which corrects the deterministic issues). {If fail:} test-skill cannot proceed: halt and repair frontmatter, then re-run.
```

### 4. Load Forge Tier State

**`--tier=<...>` flag bypass (precedes the forge-tier call).** If `tier_flag` is set in workflow context (from §1's `--tier=<Quick|Forge|Forge+|Deep>` flag, which §1 checked): set `detected_tier` directly to the flag's value, leave `ast_grep`/`gh_cli`/`qmd` availability flags unset (downstream steps treat unset as "unknown": analysis proceeds without tool-specific enrichment), log Info note "tier: supplied via --tier flag, sidecar bypassed", and skip the call below, its HALTs and §4b: the flag's tier is the run's tier, and `tier_override` does not change it. Continue at §5.

**Otherwise (no `--tier` flag):** use `{forgeTierRwHelper}` (SKF's `skf-forge-tier-rw.py` helper under the module root). If it is missing, HALT (`halt_reason: "helper-missing"`, phase `init:forge-tier`) with "Error: cannot locate skf-forge-tier-rw.py at {project-root}/_bmad/skf/scripts/skf-forge-tier-rw.py. Ask the bmad skill to run `bmad setup skf` from the project root." From `{project-root}`, run it once. It reads the tier and the tool flags from `{sidecarFile}` and applies the `tier_override` of `{sidecar_path}/preferences.yaml` only when it names Quick, Forge, Forge+ or Deep, capital letters included:

```bash
uv run {forgeTierRwHelper} effective --target "{sidecarFile}" --preferences "{sidecar_path}/preferences.yaml"
```

- **Exit 0 with `exists` true:** bind `{detected_tier}` ← its `tier`, the tier after a valid override (the JSON's own `detected_tier` is the file's tier), and the tool availability flags (`ast_grep`, `gh_cli`, `qmd`) ← its `tools`. This step reads neither file itself.
- **Exit 0 with `exists` false** (forge-tier.yaml missing): HALT (`halt_reason: "forge-tier-missing"`, phase `init:forge-tier`, `"path": "{sidecarFile}"`) with "**Cannot proceed.** forge-tier.yaml not found at `{sidecarFile}`. Please run the **setup** workflow first to configure your forge tier (Quick/Forge/Forge+/Deep), or re-run with `--tier=<Quick|Forge|Forge+|Deep>` to bypass the sidecar."
- **Exit 2 with the helper's JSON error on stderr** (a forge-tier.yaml that cannot be read or parsed, or holds no `tier` it can use, a truncated one included): HALT (`halt_reason: "forge-tier-missing"`, phase `init:forge-tier`, `"path": "{sidecarFile}"`) with "**Cannot proceed.** forge-tier.yaml at `{sidecarFile}` cannot be read: {its `message`}. Re-run the **setup** workflow to rewrite it, or re-run with `--tier=<Quick|Forge|Forge+|Deep>` to bypass the sidecar."
- **Any other exit, or no JSON:** HALT (`halt_reason: "helper-failed"`, phase `init:forge-tier`) with its stderr message. An exit 2 with no JSON on stderr counts here: an older `skf-forge-tier-rw.py`, which has no `effective` command, exits 2 that way.

### 4b. Apply Tier Override (if set)

This section reads no file: §4's call applied a valid `tier_override` already (its `tier_source` is then `override`), so `{detected_tier}` is the tier the later steps and output documents use. When its `override_rejected` is true, log an Info note: "tier_override: `{tier_override}` is not one of Quick, Forge, Forge+, Deep and was ignored; testing at the detected tier {detected_tier}."

### 5. Load Skill Metadata

Read `metadata.json` to extract:
- `name`: display name
- `skill_type`: single or stack (needed for mode detection)
- `source_commit`: pinned commit the skill was extracted against (may be null for docs-only skills, `"local"` for non-git sources, or a per-repo map for stack skills)
- `source_ref`: pinned ref (tag/branch/`HEAD`) used at extraction time
- `generation_date`: when skill was generated
- `confidence_tier`: tier used during creation
- `generated_by`: the SKF workflow that built the skill (coverage-check §2 reads it at Quick tier)

**The source tree the skill was extracted from.** metadata.json records its `source_root` relative to the project root or as `~/...` (an absolute path in an older skill), and a shell never expands a quoted `~`, so do not bind it by hand. Use `{sourceRootHelper}` (SKF's `skf-source-root.py` helper under the module root) and, from `{project-root}`, run:

```bash
uv run {sourceRootHelper} resolve --metadata "{resolved_skill_package}/metadata.json" --project-root "{project-root}"
```

Bind `{source_path}` ← its `source_root`, the absolute path, and `{source_path_record}` ← its `short`, the form the test report names it in, which does not name your home folder (both null for a docs-only skill and a stack skill, and without a call when §2 found no metadata.json). If the helper is missing, HALT (`halt_reason: "helper-missing"`, phase `init:workspace-drift`) with: "Error: cannot locate skf-source-root.py at {project-root}/_bmad/skf/scripts/skf-source-root.py. Ask the bmad skill to run `bmad setup skf` from the project root." If it exits non-zero or prints no JSON, HALT (`halt_reason: "helper-failed"`, phase `init:workspace-drift`) with its stderr message.

### 5b. Verify Workspace HEAD Matches Pinned Commit

Test-skill reads `{source_path}` during coverage and coherence analysis. If the local workspace has drifted from `metadata.source_commit`, gap and signature-mismatch findings silently reflect the drifted tree, not the skill's pinned source: false positives that downstream update-skill runs may then "repair" by corrupting correct documentation.

The guard runs through `{checkWorkspaceDriftHelper}`, never through `git` commands run by hand. `{checkWorkspaceDriftHelper}` is SKF's `skf-check-workspace-drift.py` helper under the module root. If it is missing, HALT (`halt_reason: "helper-missing"`, phase `init:workspace-drift`) with: "Error: cannot locate skf-check-workspace-drift.py at {project-root}/_bmad/skf/scripts/skf-check-workspace-drift.py. Ask the bmad skill to run `bmad setup skf` from the project root." No test report is written.

Run it once per source tree, from `{project-root}`, passing `--allow-drift` only when the user passed `--allow-workspace-drift`:

```bash
uv run {checkWorkspaceDriftHelper} "{tree}" --metadata "{resolved_skill_package}/metadata.json" [--allow-drift] --workflow test-skill
```

- **One tree:** `{tree}` is `{source_path}`. The helper reads the pinned commit and ref, `source_commit` and `source_ref`, from metadata.json. When metadata.json records no `source_root` (null, empty or absent), make no call and log `workspace_drift_check: skipped (metadata.json records no source_root)`.
- **A stack skill** (`metadata.source_commit` is a `{repo_path: commit}` map): one call per entry, with that repo path as `{tree}`, written as the map writes it: the helper takes the commit and the ref of that key. Check every repo: do not skip stack skills.
- Make no call for a tree that is not on disk (coverage then reads the provenance map, State 2 of the source access protocol), and log `workspace_drift_check: skipped (no local source at {tree})`. The helper itself skips a tree with no pinned commit (null, empty or `local`) and one that is not a git working tree.

Log each call's `log_message`, then act on the statuses together:

- **Any `mismatch`** (exit 2): HALT (`halt_reason: "workspace-drift"`, phase `init:workspace-drift`), displaying the `halt_message` of every tree that drifted, verbatim: it names the pinned commit and ref, the workspace HEAD, the `git checkout` that re-syncs the tree (or, when the repository does not hold the pinned commit, what works instead), and `--allow-workspace-drift`. The test report has not been created; no partial writes.
- **Any `overridden`, and no `mismatch`:** carry `workspaceDrift: overridden` into the report frontmatter. The later steps read it there, never the flag: score.md §6's `settle` demotes a PASS under drift to `pass-with-drift` and writes `update-skill` as its `nextWorkflow`, never `export-skill`, and coverage-check §4c skips its line check. A flag passed on a clean tree changes nothing. Continue.
- **Otherwise** every call is `ok` or `skipped`: set `workspaceDrift: ok` when at least one tree was checked, else `not-checked`, and continue.
- A call that exits 1 or prints no JSON could not read its tree (for example, `git` is not installed): log `workspace_drift_check: skipped (helper error: {its stderr})`, keep `workspace-drift-not-checked: {tree}: {its first stderr line, or no output}` as a warning §6b records, count it as `skipped`, and continue. A tree skipped above (no `source_root`, no tree on disk, no pinned commit) is expected and keeps no warning.

### 6. Create Output Document

**6a. Take the run lock and the run id.** A run spans many tool calls and turns, so no process can hold a lock for it: the lock is a file, `{forge_version}/.test-skill.lock`, that names its owner and the time, and it keeps two test-skill runs against this version from writing the same result files. Use `{runLockHelper}` (SKF's `skf-run-lock.py` helper under the module root); it stays bound for the rest of the run. If it is missing, HALT (`halt_reason: "helper-missing"`, phase `init:run-lock`) with: "Error: cannot locate skf-run-lock.py at {project-root}/_bmad/skf/scripts/skf-run-lock.py. Ask the bmad skill to run `bmad setup skf` from the project root." From `{project-root}`, run:

```bash
uv run {runLockHelper} acquire --lock "{forge_version}/.test-skill.lock" --owner 'test-skill:{skill_name}'
```

The owner names no run id, so the helper adds one. Bind `{run_id}` ← `run_id` (the UTC time and a random suffix, safe in file names) and `{run_owner}` ← `owner`. Every per-run artifact of this and the later steps carries `{run_id}`, and every release names `{run_owner}` (SKILL.md Workflow Rules).

**6b. Act on the result:**

- `acquired` is true: the lock is this run's. When `stale_replaced` is not null, a run that ended without releasing its lock left it: log `run lock: replaced the stale lock of {stale_replaced.held_by} (held since {stale_replaced.held_since})`, keep `run-lock-replaced: {stale_replaced.held_by} since {stale_replaced.held_since}` (`an unnamed owner` for a null `held_by`) as a warning, and continue. Then create the run folder, where the later steps keep the files their scripts hand each other, and bind `{run_dir}` ← `{project-root}/_bmad-output/.skf-run/skf-test-skill-{run_id}`:

  ```bash
  mkdir -p "{project-root}/_bmad-output/.skf-run/skf-test-skill-{run_id}"
  ```

  If it cannot be created, HALT (`halt_reason: "write-failed"`, phase `init:run-folder`, `"path"` the folder) with the first stderr line, releasing the run lock first as the **Halt envelope** paragraph says and passing the halt's fields as options and that line on stdin, as it says for a helper's text: there is no folder to stage a payload in. report.md §7 removes the folder when the run ends; a HALT leaves it for inspection.

  Then record the warnings this step kept, in the order raised (§2's `flat-skill-migrated` and `metadata-missing`, §5b's `workspace-drift-not-checked`, then `run-lock-replaced`), so the result keeps them after a compaction: for each, write its text to `{run_dir}/warning.txt` with a file write, never `echo` (a helper's message can hold quotes or `$( )`), then, from `{project-root}`, run:

  ```bash
  uv run {emitEnvelopeHelper} record --run-dir "{run_dir}" --warning "$(cat "{run_dir}/warning.txt")"
  ```
- `acquired` is false (exit 3): another run holds a lock that has not gone stale. HALT (`halt_reason: "another-run-active"`, phase `init:run-lock`) with "**Another test-skill run is active for {skill_name}.** {message}": the helper's `message` names that run, the lock file to delete when no run is active, and the time the lock goes stale. This run holds no lock, so nothing is released.
- The helper exits 1 or 2, or prints no JSON: HALT (`halt_reason: "helper-failed"`, phase `init:run-lock`) with its stderr message (exit 2: the lock file could not be written, so check that `{forge_version}` is writable). This run holds no lock, so nothing is released.

**6c. Create `{outputFile}` from `{templateFile}`**, once the template holds what the stages write in. Check it first: `{templateFile}` must be a readable file (`test -f`, `test -r`); then, from `{project-root}` (`{reportHeadingsFile}` resolves from the skill root):

```bash
while IFS= read -r heading; do printf '%s: ' "$heading"; grep -cxF "$heading" "{templateFile}"; done < "{reportHeadingsFile}"
printf 'placeholders: '; grep -c '^<!-- Populated by' "{templateFile}"
printf 'title: '; grep -cxF '# Test Report: {{skillName}}' "{templateFile}"
```

Each of the six headings and `title` must print 1 and `placeholders` 6. Otherwise HALT (`halt_reason: "input-invalid"`, phase `init:report`, `"path": "{templateFile}"`) with "`test_report_template_path` names `{templateFile}`, which is not a readable file" or "`test_report_template_path` names `{templateFile}`, which lacks: {each heading or `title` whose count is not 1, and a `placeholders` count other than 6, with its count}; a copy keeps the title line, each heading `assets/report-headings.txt` lists, once, and the `<!-- Populated by` comment under it, with LF line endings (a copy saved with CRLF endings counts 0 for every heading and the title)", each followed by "Point it at your copy in `{project-root}/_bmad/custom/skf-test-skill.toml` or `.user.toml`, or, when it is the bundled `assets/test-report-template.md`, add Skill Forge again with the skills CLI at the installed version (`npx skills@~1.13.1 add "armelhbobdad/bmad-module-skill-forge#v<version>" --skill "*"`, with -g for a global install; a person runs it and reads the security findings before answering, in their own terminal, not one a coding agent opened, where the skills CLI asks nothing, and an agent never runs it with a flag that skips them; `<version>` is the `version` under `[bmod]` in `bmod-skf/bmod.toml` in your skills folder), then ask the bmad skill to run `bmad setup skf` from the project root." The run lock is held and the run folder exists, so the HALT releases the lock and stages `{run_dir}/halt.json` as the **Halt envelope** paragraph says; no stage has run.

Then create it under the in-progress name `{forge_version}/.skf-test-report-{skill_name}-{run_id}.md` beside the run lock, and bind `{report_file}` ← that path: every later step writes the report there, and report.md §4c gives it its public name `test-report-{skill_name}-{run_id}.md` once its checks pass, a blocked run's included. Until then no consumer can mistake it for a finished report: export-skill and update-skill read only the public name, and `skf-skill-inventory.py` counts a `.skf-` name as SKF's, so a halted run's leftover never turns the version folder foreign. If the file cannot be written, HALT (`halt_reason: "write-failed"`, phase `init:report`, `"path": "{report_file}"`). Initial frontmatter:

```yaml
---
workflowType: 'test-skill'
skillName: '{skill_name}'
skillDir: '{skill_dir_record}'
runId: '{run_id}'
testMode: ''
forgeTier: '{detected_tier}'
hardGate: ''
testResult: ''
score: ''
threshold: '{effective_threshold}%'
thresholdSource: '{threshold_source}'
analysisConfidence: ''
docsOnly: ''
toolingStatus: '{ok|frontmatter-validator-timeout}'
workspaceDrift: '{not-checked|ok|overridden}'
health_check_dispatched: false
testDate: '{run_id timestamp ISO-8601 UTC}'
stepsCompleted: ['init']
nextWorkflow: ''
---
```

Replace the template's frontmatter with this block (the two hold the same keys). `{skill_dir_record}` is `{resolved_skill_package}` relative to `{project-root}`, written with `/`, when it sits inside `{project-root}`, and `{resolved_skill_package}` as it is when it does not: the report is committed with the forge data, so it names no folder of this machine it can avoid. Then replace `{{skillName}}` in the template's H1 with `{skill_name}`, so the report's title is `# Test Report: {skill_name}`: report.md §4c halts on a report without that line. `toolingStatus` is the `tooling_status` §3b set: score.md §3a reads it back for Cap 1. `threshold` and `thresholdSource` are the pass threshold §1b resolved and its source: score.md §1 reads them back, and score.md §6's `settle` rewrites `threshold` with the threshold the verdict was settled against. Coverage-check writes `analysisConfidence` once source-access-protocol.md resolves the source access (its Docs-Only Run writes `docs-only`), and score.md §7, or step-hard-gate.md §3 on a run the hard gate blocks, writes it again: `full`, `provenance-map`, `metadata-only`, `remote-only` or `docs-only`. report.md §4c halts on a report that holds none of them. `docsOnly` stays empty until coverage-check §0 writes it, and score.md §3a reads both back.

### 7. Start the Inventory Reader

Reading the skill under test is the run's longest wait, and the subagent that does it, the inventory reader, needs only the package, the run folder and the lock. So it starts here and works while the next stages run. First, in one shell call from `{project-root}`, write the inventory's floor, the names the skill documents in a fixed form, which the inventory must keep, and renew the lock for the dispatch (`{coverageInputsScript}` resolves relative to the skill root):

```bash
uv run {coverageInputsScript} floor --skill-dir "{resolved_skill_package}" --output "{run_dir}/inventory-floor.json" &&
uv run {runLockHelper} acquire --lock "{forge_version}/.test-skill.lock" --owner '{run_owner}' --stale-after 180
```

When `floor` exits 1, it printed its error on stderr: HALT with it (`halt_reason: "helper-failed"`, phase `init:inventory`). A renewal that fails HALTs as SKILL.md Workflow Rules say. Then start the reader with one Agent call, whose whole prompt is this line, each path absolute:

```
Read {skill-root}/references/inventory-contract.md and follow it. Skill package: {resolved_skill_package}. Run folder: {run_dir}. Skill root: {skill-root}. Read each file whole, with the file-reading tool or, without one, from the shell in parts. Write {run_dir}/inventory-response.txt, then return that path.
```

Note the time, and go on at the launch acknowledgement: coverage-check.md §1 waits for the reader. A completion that arrives in an earlier stage counts: when it returned the JSON in place of the path, save it then, as it came back, to `{run_dir}/inventory-response.txt` with the Write tool. Without subagents, start nothing: coverage-check.md §1 builds the inventory in the main thread.

### 8. Report Initialization Status

Report initialization to the user: the resolved skill name, path, type, forge tier, and source path. Then proceed to mode detection.

`stepsCompleted` already holds `'init'` (§6c created the report with it), so load and execute {nextStepFile}.

