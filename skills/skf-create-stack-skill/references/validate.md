---
nextStepFile: 'report.md'
outputValidatorHelper: '{project-root}/_bmad/skf/scripts/skf-validate-output.py'
hashContentHelper: '{project-root}/_bmad/skf/scripts/skf-hash-content.py'
securityScanHelper: '{project-root}/_bmad/skf/scripts/skf-security-scan.py'
skillCheckHelper: '{project-root}/_bmad/skf/scripts/skf-skill-check.py'
emitEnvelopeHelper: '{project-root}/_bmad/skf/scripts/skf-emit-result-envelope.py'
runFile: '{run_dir}/run.json'
---

# Step 8: Validate Output

## STEP GOAL:

Validate all written output files against their expected structure and verify confidence tier label completeness.

## Rules

- Validate structure and completeness, not content quality
- Only §3 writes to the committed package (`<skill-dir>` in the commands below, `{skill_package}`): SKF Skill Check's `--fix` may rewrite `SKILL.md`, and a `body.max_lines` finding moves sections into `references/`. Every other section leaves the package as step 7 committed it
- Advisory mode: always proceed to report regardless of findings

## MANDATORY SEQUENCE

### 1. Verify File Existence

Run the shared deterministic output validator once against the committed package and the run's workspace: it checks the three core deliverable files' existence, SKILL.md frontmatter, context-snippet format/token, the workspace files and the `active` link in a single call, so this step consumes its JSON rather than re-deriving those by hand. `{outputValidator}` is `{outputValidatorHelper}`, SKF's `skf-validate-output.py` helper under the module root. If it is missing, log a WARNING (`"output validator unavailable: skf-validate-output.py missing"`) and fall back to the manual file/frontmatter/snippet checks below.

```bash
uv run {outputValidator} "{skill_package}" --generated-by create-stack-skill --skill-type stack --forge-tier {forge_tier} --forge-version "{forge_version}" --active-link "{skill_group}" --expected-version "{version}"
```

`{forge_tier}` is the `forge_tier` of `{runFile}`, the run tier step 1 saved.

Consume from its JSON:

- `files_found`: existence of `SKILL.md` / `context-snippet.md` / `metadata.json`.
- `validation.skill_md.frontmatter`: feeds the frontmatter check in §3 (manual-fallback path).
- `validation.context_snippet.issues`: feeds §8, the stack's `|stack:` and `|integrations:` line checks included.
- `validation.stack_counts`: the stack count-equalities, derived deterministically from disk + metadata by the `--skill-type stack` pass: `issues[]` (each `{severity, field, message}`, one per mismatch of `library_count` / `integration_count` / `confidence_distribution`; empty when all agree) and `observed` (`library_count_meta`, `ref_file_count`, `integration_count_meta`, `pair_file_count`, `confidence_sum`). §5 records its `library_count` and `integration_count` entries and §7 its `confidence_distribution` entry: do not re-count files or re-sum the distribution by hand.
- `validation.stack_structure`: the stack structure pass. The `check` of each `issues[]` entry (`{severity, check, field, message}`) names the section below that records it: `skill_md` (§4), `metadata` (§5), `references` (§6) or `tier_labels` (§7). Do not re-read the output files to check what it checks.
- `validation.stack_workspace`: the workspace and link pass: `issues[]` (each `{severity, field, message}`, one per file `{forge_version}` lacks, `provenance-map.json` or `evidence-report.md`, and one with `field: "active"` when `{skill_group}/active` is missing, broken or resolves to anything but `{version}`) and `observed`.

Under `--skill-type stack` the validator skips the individual-skill body and metadata passes (their `{"skipped": ...}` markers are no finding) and runs the `stack_counts` and `stack_structure` passes instead. When §3 changes the package it runs this command again, and §4 to §8 read the latest run. When the validator is unavailable, §4 to §7 each record one **WARNING** finding that their checks did not run.

Record each `files_found` file that is `false` and each `validation.stack_workspace.issues[]` entry as an **ERROR** finding.

When the validator is missing, confirm these rows by hand instead, and when its JSON has no `validation.stack_workspace` (an older installed validator), the Workspace and Symlink rows; record each miss as an **ERROR** finding:

**Deliverables** (`{skill_package}`):
- [ ] SKILL.md · context-snippet.md · metadata.json

**Workspace** (`{forge_version}`):
- [ ] provenance-map.json
- [ ] evidence-report.md

**Symlink:**
- [ ] `{skill_group}/active` exists and resolves to `{version}`

### 2. SKF Skill Check

SKF Skill Check validates the committed SKILL.md on every run: `{skillCheckHelper}` is SKF's `skf-skill-check.py` helper under the module root, a Python port of skill-check 1.2.0 that ships with SKF, so no download or probe comes first. §3 runs it.

When §3's call prints no JSON (exit 2 on a usage or internal error, which prints nothing on stdout), use the manual fallback paths of §3, append a `workflow_warnings[]` entry (`step: "step-08"`, `severity: "warn"`, `code: "skill-check-unavailable"`, `message: "SKF Skill Check printed no result: manual fallback checks used"`) so step 9 does not report the run as SKF Skill Check validated, recording it at once (write its `[step-08/warn] skill-check-unavailable: {message}` line to `{run_dir}/warning.txt` with a file write, never an `echo` (a message can quote backticks or `$( )`, which a shell runs), then run `uv run {emitEnvelopeHelper} record --run-dir "{run_dir}" --warning "$(cat "{run_dir}/warning.txt")"`, reading `{emitEnvelopeHelper}` from the frontmatter if it is not bound), and list every skipped check in the §10 validation results.

### 3. Validate SKILL.md via SKF Skill Check

Use `{hashContentHelper}` (SKF's `skf-hash-content.py` helper under the module root), then run in order: `uv run {hashContentHelper} hash "<skill-dir>/SKILL.md"`, `uv run {skillCheckHelper} check "<skill-dir>" --fix --format json --profile parity --skill-dir-name '{stack_name}' > "{run_dir}/skill-check.json" 2> "{run_dir}/skill-check.stderr"`, then `uv run {hashContentHelper} hash "<skill-dir>/SKILL.md"` again, keeping the `content_hash` each `hash` call prints.

This validates frontmatter, description, body limits, links and formatting, and auto-fixes deterministic issues; `--fix` leaves `description` alone, since this call never passes `--fix-description`. Read the JSON in `{run_dir}/skill-check.json`, not the exit code (it exits 1 when `summary.errorCount` is above 0): `scores[].score` (match the entry by `relativePath`/`skillId`) and `diagnostics[]`. SKILL.md changed across the `--fix` call when the two `content_hash` values differ, and is taken as changed, not hashed, when `{hashContentHelper}` is missing (run the SKF Skill Check call alone) or a `hash` call prints no `content_hash`.

Bind `{quality_score}` ← that score, from the latest SKF Skill Check run (§3 runs it again after a split); `{quality_score}` is null when that run printed no JSON. It is the SKF Skill Check score, not a test-skill score, and step 9 puts it in the result envelope and the result contract.

**Post-fix provenance drift guard:** When SKILL.md changed across the `--fix` call, SKF Skill Check's `--fix` modified it after step 7 wrote it, so the `metadata.json` hashes and provenance recorded against the earlier body may now be stale. Emit one **WARNING** finding, `"SKF Skill Check --fix modified SKILL.md after step 7 wrote it: metadata.json hashes and provenance may be out of date"` (`"SKILL.md may have been rewritten (not hashed) by SKF Skill Check --fix after step 7 wrote it: metadata.json hashes and provenance may be out of date"` when SKILL.md was not hashed), rather than silently accepting the fix, so the drift is surfaced. If the caller wants authoritative metadata, they should re-run the workflow.

**If `body.max_lines` reported**, prefer selective split: extract only the largest Tier 2 section(s) to `references/`, keeping Tier 1 content inline (inline passive context achieves 100% task accuracy vs 79% for on-demand retrieval). For a stack capstone the canonical split is the catalog (`Library Reference Index` + `Per-Library Summaries`) → the package's references/stack-catalog.md, leaving an inline pointer (see `{stackSkillTemplatePath}` "Sizing Guidance"). The moved catalog's links resolve from `references/`, so rewrite each `[ref](references/{name}.md)` in it to `[ref]({name}.md)`. This is the **intended** large-stack layout: §4 below accepts the pointer form, so clearing the SKF Skill Check body ERROR this way does not also trip the structure check. When no Tier 2 section can move, move nothing and record a **WARNING** finding, `"body.max_lines: no Tier 2 section left to move"`. After the split, verify that any in-SKILL.md anchor links (e.g. to the catalog/pointer or other moved sections) still resolve, and that every link inside a moved section resolves from its new file.

**Re-validate a changed package.** When SKILL.md changed across the `--fix` call (not hashed included) or a split ran, run the §1 `{outputValidator}` command again (after a split, SKF Skill Check too), so §4 to §8 record the package as it now stands.

**If SKF Skill Check printed no JSON (§2)**, do not hand-walk the frontmatter: use `validation.skill_md.frontmatter` from the §1 output-validator run, which checks delimiters, `name` format + directory match (`{stack_name}`), `description` presence/length, and unknown fields against the agentskills.io allow-set. Record each reported issue at its severity as a **WARNING** finding. (If the output validator was *also* unavailable in §1, fall back to the manual checklist: `---` delimiters; `name` lowercase-alphanumeric-plus-hyphens 1-64 chars matching `{stack_name}`; `description` present and 1-1024 chars; only `name`/`description`/`license`/`compatibility`/`metadata`/`allowed-tools` permitted.) Invalid frontmatter will fail `npx skills add` and SKF Skill Check.

### 4. Validate SKILL.md Body Structure

Record each `validation.stack_structure.issues[]` entry whose `check` is `skill_md` as a **WARNING** finding. The catalog's pointer form (a `## Library Catalog` section linking references/stack-catalog.md) is the intended large-stack layout (§3), not a violation.

### 5. Validate metadata.json Fields

Record each `validation.stack_structure.issues[]` entry whose `check` is `metadata`, and each `library_count` or `integration_count` entry of `validation.stack_counts.issues[]`, from the latest output-validator run as a **WARNING** finding.

### 6. Validate Reference File Completeness

Record each `validation.stack_structure.issues[]` entry whose `check` is `references` as a **WARNING** finding.

### 7. Validate Confidence Tier Labels

Record each `validation.stack_structure.issues[]` entry whose `check` is `tier_labels`, and the `confidence_distribution` entry of `validation.stack_counts.issues[]`, from the latest output-validator run as a **WARNING** finding.

### 8. Validate context-snippet.md

Record each `validation.context_snippet.issues` entry as a **WARNING** finding. Its `length` entries use the validator's <40 / >300 bounds: the 120-token budget is step 7 §5's, which records `snippet-over-budget` for a snippet it could not trim under it.

When the validator is missing, check these rows by hand instead, and when its JSON has no `validation.stack_workspace` (an older installed validator, which checks no stack line), the second row; record each miss as a **WARNING** finding:
- [ ] Line 1 is `[{stack_name} v{version}]|root: skills/{stack_name}/` and line 2 starts with `|IMPORTANT:`
- [ ] A `|stack:` line and an `|integrations:` line are present

### 9. Security Scan

Run the scan whether or not SKF Skill Check printed a result. Use `{securityScanHelper}` (SKF's `skf-security-scan.py` helper under the module root) and run it on the committed package, with the longest timeout your shell tool takes (it stops scanning at 110 seconds, and one very long line can hold it past that):

```bash
uv run {securityScanHelper} run --package "<skill-dir>"
```

It runs SKF's built-in security checks, which need no account or token, so every run scans the package; rely on the JSON it prints, never on an exit code. Record each `findings[]` entry's `text` as an advisory **WARNING** finding: security findings do not block the report. Record its `note` in the §10 validation results, as "security scan: {note}" for `pass` and `warn` and as "security scan skipped: {note}" for `skipped`. When `{securityScanHelper}` is missing, record no finding, only the §10 note "security scan skipped: skf-security-scan.py missing"; when the call prints no JSON object, the note "security scan skipped: skf-security-scan.py printed no result".

Bind `{security_result}` ← the helper's `security_result` (`pass`, `warn` or `skipped`), or `skipped` when the helper is missing or printed no JSON object. Step 9 puts it in the result envelope and the result contract.

**A skipped scan goes to the run log too**, so a headless caller reads why `security_result` is `skipped`: append a `workflow_warnings[]` entry (`step: "step-08"`, `severity: "warn"`, `code: "security-scan-skipped"`, `message`: the note the §10 line gives after "security scan skipped: "), recorded at once as §2's `skill-check-unavailable` entry is.

### 10. Display Validation Results

Report the validation outcome. If all checks passed, state so and name what was verified: file presence (`{count}/{count}`), SKILL.md structure, metadata.json fields, the `{lib_count}` library + `{pair_count}` integration reference files, and complete confidence-tier coverage. If there were findings, report the `{warning_count}` finding(s), each with severity, description, and file path, plus files present/expected and warning/error counts; when errors include missing files, note this may indicate a write failure in step 07. In both cases, list each §9 security scan note.

### 11. Auto-Proceed to Next Step

Load, read the full file and then execute `{nextStepFile}`.

