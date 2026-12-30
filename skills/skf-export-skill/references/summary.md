---
nextStepFile: 'health-check.md'
# §1 shows each skill's upstream line with it: the script reads the saved results with no network and no git.
driftSentinelHelper: '{project-root}/_bmad/skf/scripts/skf-drift-sentinel.py'
---

# Step 5: Summary

## STEP GOAL:

To present a complete export summary showing all files written, token counts, and provide distribution instructions based on the skill's source authority. Then chain to the local health-check step: it, not this summary, is the terminal step.

## Rules

- Focus only on summarizing what was done and providing next steps: the only files this step writes are the result files the emitter writes in §6 (none on a dry run)
- **Multi-skill mode:** emit ONE consolidated summary and ONE result contract for the whole batch. The files-written table lists every skill in `skill_batch` (one row per skill's `context-snippet.md` and one Security re-scan row per skill, from step 3 §9d, + one row per target managed-section file, shared across the batch). The result contract's `outputs` enumerates every context-snippet file, every target context file and the manifest. Distribution instructions (§2) key off `source_authority` per skill: present one block per distinct authority value observed in the batch, listing the skills it applies to.

## MANDATORY SEQUENCE

### 1. Compile Export Summary

First, from `{project-root}`, run `uv run "{driftSentinelHelper}" line --project-root "{project-root}" --skill='<name>'...`, with one `--skill` for each skill in `skill_batch` whose `active` link names the version this run exports: the script reads their saved results with no network and no git, and prints one line per skill, `<name>: <line>`. A skill's link names that version when step 1 §2's `resolve` object names its `{resolved_version}` as its `symlink_target`, or when step 3 §9b pointed the link at it (a `--version` run that is not a dry run): `line` reads the version the link names, so no other version's line is shown. With no such skill, run nothing. A missing helper, a non-zero exit or no output keeps none, and the run goes on. Those lines are for this message alone, never for the result contract.

"**Export summary{if dry-run: ' (Dry Run)'}**

---

**Skill:** {skill-name}
**Type:** {skill_type} | **Authority:** {source_authority} | **Tier:** {confidence_tier}
**Context File(s):** {context-file-list} (skill root: {skill-root-list})

---

### Files {if dry-run: 'Previewed' else: 'Written'}

| File | Status | Tokens |
|------|--------|--------|
| context-snippet.md | {✅ written / ⚠️ skipped (passive off) / 👁️ previewed} | ~{t} |
| {target-file-1} managed section | {✅ updated ({case}) / ⚠️ skipped / 👁️ previewed} | ~{t} |
| {target-file-N} managed section | {✅ updated ({case}) / ⚠️ skipped / 👁️ previewed} | ~{t} |
| {each file in `orphans_cleared`} managed section | ✅ cleared | n/a |
| Package structure | ✅ validated | ~{t} total |
| Security re-scan | {✅ pass / ⚠️ warn ({the number of findings}, advice only) / ⚠️ skipped ({rescan_note}) / 👁️ not run (dry run)} | n/a |

**Total context cost:** ~{always-on-tokens} tokens always-on, ~{on-trigger-tokens} tokens on-trigger

{For each kept upstream line, one line each:}
**Upstream:** {the line as printed; with one skill in `skill_batch`, the text after `{skill-name}: `}"

### 2. Distribution Instructions

**Based on `source_authority` from metadata:**

**If `official`:**

"### Distribution: Official Skill

Your skill is ready to share from a public GitHub repository. There is no registry to publish to: people add the skill from your repository.

**Share it:** commit `{package_path}` and push it to your repository.

**Others can install with** (`<owner>` and `<repo>` are your GitHub repository's, `<ref>` the branch or tag you pushed):
```
npx skills@~1.13.1 add 'https://github.com/<owner>/<repo>/tree/<ref>/{package_path}'
```

When your repository holds one version of each skill, `<owner>/<repo>` is enough as the address. With several versions, that short form installs only one of them: the one whose folder name sorts first, which may not be the newest.

[skills.sh](https://skills.sh) lists a skill once people install it with the skills CLI.

**Before you share it, ensure:**
- Source repo URL is correct in metadata.json
- SKILL.md has been reviewed for accuracy"

`{package_path}` is `{resolved_skill_package}` relative to the root of the git repository that holds it, with `/` and no leading `./`: substitute it before printing. Leave `<owner>`, `<repo>` and `<ref>` as written: only the user knows where the skill will be pushed.

**If `internal`:**

"### Distribution: Internal

Your skill is committed to the project's skills/ directory and ships with your code.

**Team members** will automatically have access when they pull the latest changes.

**To update team context:** Ensure all target files ({target-file-list}) are committed with the managed section updates."

**If `community`:**

"### Distribution: Community (Local)

Your skill is generated from an external dependency for local use.

**Location:** `{skills_output_folder}/{skill-name}/{version}/{skill-name}/`
**Scope:** This project only, not for sharing as an official skill

**Note:** Community skills are generated from third-party source code. Only `official` skills (generated by the library maintainer) should be shared as the library's own."

### 3. Use It In This Project

Always show this section (regardless of `source_authority`) so the author can install the skill they just forged into the current project and try it immediately.

**Rendering rule for the command below (must be obeyed):** substitute `{resolved_skill_package}` with the actual resolved path before printing (do not leave the placeholder for the user to replace). The substituted path must be either absolute (starts with `/`) or `./`-prefixed. A bare relative path like skills/foo/1.0.0/foo is parsed by the `skills` CLI as `https://github.com/skills/foo.git` (org/repo GitHub lookup) and will fail with an authentication error. If `{resolved_skill_package}` resolves to a relative path, prefix it with `./` before emitting.

"### Use It In This Project

To install this skill into the current project right now, run:

```
npx skills@~1.13.1 add "{resolved_skill_package}"
```

For other source formats (registry name, git URL, tarball, etc.), see the **Installation → Source Formats** section at <https://www.npmjs.com/package/skills>.

If the installed skill's commands are not available in the same IDE session, reload plugins (e.g. for Claude Code users, run `/reload-plugins`) or restart your AI editor. Next time you will see the command `/{skill-name}` (e.g. `/{skill-name}`)."

### 4. Dry Run Reminder (If Applicable)

**If dry-run mode was active:**

"### Dry Run: Nothing Written

No context file, snippet, export manifest or result file was written, and no `on_complete` hook ran. To run the export for real:

**Re-run without `--dry-run`** to write all files."

### 5. Recommended Next Steps

When a kept upstream line counts names the skill documents that changed or went (a number before `this skill documents changed or went`, not `no name`), Audit Skill comes next for that skill: in place of the audit-skill line below, show first `- **audit-skill** {those skills}: upstream changed or removed names the skill documents, and Audit Skill says what to fix`.

"### Next Steps

- **audit-skill**: Run periodic integrity checks to detect drift between skill and source
- **update-skill** (create-stack-skill for a stack skill): After refactoring source code, regenerate the skill
- **test-skill**: Verify skill completeness and accuracy"

**Verification:** After export, inform the user how to verify the skill is active:
- Check that context files exist at the expected IDE paths
- Suggest testing by invoking the skill's trigger phrase in a new conversation
- If token budget was exceeded, note which skills were trimmed

### 6. Result Contract and Envelope

**On-complete disclosure.** Outside a dry run, when `{onCompleteCommand}` is non-empty and `{run_dir}` is bound (a headless run), name it among the run's warnings before the emitter runs, as {project-root}/_bmad/skf/scripts/shared/references/on-complete-disclosure.md section 1 says, so the line and the result file say a hook is set.

Build the run's `SKF_EXPORT_RESULT_JSON` envelope, and outside a dry run its result files, with the shared emitter `{emitEnvelopeHelper}` (resolved at SKILL.md On Activation §4). Pass the payload on stdin in a quoted heredoc, so no value is expanded, with each path written with `/` in place of `\` so every value stays a JSON string, and never type the envelope or a result file yourself:

```bash
uv run {emitEnvelopeHelper} emit --workflow skf-export-skill [--run-dir "{run_dir}"] [--result-dir "{skills_output_folder}"] --project-root "{project-root}" <<'SKF_JSON'
{"status":"success","skills":["{skill-name}"],"context_files_updated":["{context_file}"],"manifest_path":"{manifest_path}","result_contract":{result_contract}}
SKF_JSON
```

- Pass `--run-dir` in a headless run: the emitter folds the auto-decisions the gates recorded there into `headless_decisions`, in the line and in the result file.
- Always pass `--project-root`: the result files are committed under `{skills_output_folder}`, so the emitter writes each `outputs[].path` inside the project relative to `{project-root}`, with `/`. An interactive run has no run folder to give it the project root.
- **Without `--dry-run`:** pass `--result-dir`, and give `status` `"success"`, `skills` (every skill in `skill_batch`), `context_files_updated` (the files step 3 §9 wrote; `[]` with passive context off), `manifest_path` (the `{manifest_path}` step 3 §9b bound) and `result_contract` (below). The emitter writes the per-run record `export-skill-result-{YYYYMMDD-HHmmss}.json` in `{skills_output_folder}` (its name from the clock, with `-2`, `-3` and so on when a run already took that second), then its copy `export-skill-result-latest.json`, the record of the last run whose emitter wrote this copy, at a stable path; a caller reads its own run's `SKF_EXPORT_RESULT_JSON` line.
- **With `--dry-run`:** leave out `--result-dir` and `result_contract`, and give `status` `"dry-run"`, `skills`, `context_files_updated: []` and `manifest_path: null`. The emitter writes no file, so a dry run leaves `export-skill-result-latest.json` as the last real export wrote it.

The emitter derives `exit_code` (0) and `halt_reason` (null) and sets `result_path`: leave them out. Bind `{result_path}` ← the line's `result_path` (null on a dry run). When `{headless_mode}` is true, bind `{result_envelope_line}` ← the line and do not display it here: the shared health check displays it verbatim as the run's last line, so a `claude -p` caller reads the envelope as the final message. If the emitter exits non-zero, correct the payload field its stderr message names and run it once more; if it fails again, leave `{result_envelope_line}` empty, display "**Result contract not written:** {message}" and continue with `{result_path}` null.

`result_contract` follows `shared/references/output-contract-schema.md`; the emitter adds `timestamp`, `headless_decisions` and `warnings` to the record it writes, and `run_id` in a headless run:

```json
{
  "skill": "skf-export-skill",
  "status": "success",
  "outputs": [
    {"type": "skill", "path": "{resolved_skill_package}/context-snippet.md"},
    {"type": "config", "path": "{context_file}"},
    {"type": "manifest", "path": "{manifest_path}"}
  ],
  "summary": {
    "skills": ["{skill-name}"],
    "always_on_tokens": 0,
    "on_trigger_tokens": {"{skill-name}": 0}
  }
}
```

`outputs` holds one `skill` entry per file in `snippets_written` (step 3 §9c), one `config` entry per file in `context_files_updated` and the `manifest` entry. In `summary`, `always_on_tokens` is the managed section's `tokens` step 4 measured (`null` when step 4 found no managed section, as with passive context off), and `on_trigger_tokens` maps each skill to its `SKILL.md` `tokens` from step 4.

**`deviations[]` field (export-skill-specific extension):** the one place a run records each choice that left the canonical export path. Add to `result_contract` one entry per kind below whose variable is not empty, in this order:

- `preserve_external_skills` from `orphans_preserved`: the orphaned managed-section rows step 3 §4c.1 kept verbatim (orphan-row (b), the headless default)
- `drop_external_skills` from `orphans_dropped`: the orphaned rows step 3 §4c.1 left out (orphan-row (a))
- `clear_orphan_context` from `orphans_cleared`: the orphaned context files step 3 §9 cleared after orphan-context (a)

```json
[
  {
    "kind": "preserve_external_skills",
    "skills": [
      {"name": "skill-name", "version": "1.0.0", "source_files": ["CLAUDE.md", ".cursorrules"]}
    ],
    "rationale": "managed-section row exists but no manifest entry / no source draft"
  },
  {
    "kind": "drop_external_skills",
    "skills": [{"name": "skill-name", "version": "1.0.0", "source_files": ["CLAUDE.md"]}]
  },
  {"kind": "clear_orphan_context", "files": ["AGENTS.md"]}
]
```

Each `skills` entry is one `orphan_rows` entry: its `skill_name` as `name`, its `version`, and its `source_files`, the context files the row was found in. `orphan_rows` gives each as its full path: write it as its `{context_file}`, relative to `{project-root}` (`CLAUDE.md`). Each `files` entry is a cleared file's `{context_file}`. Leave the field out when no kind applies rather than writing an empty array, so its absence reads as "ran the canonical path."

### 6b. Post-Export Hook (Optional)

Skip this section on a dry run (a dry run fires no hook), when `{onCompleteCommand}` (resolved at SKILL.md On Activation §3 from `workflow.on_complete`) is empty, the bundled default, and when `{result_path}` is null (§6 wrote no per-run record). Otherwise invoke it now from `{project-root}`, after the emitter wrote the per-run record:

```bash
{onCompleteCommand} --result-path="{result_path}"
```

Run it with a bounded timeout. On success, continue. On a non-zero exit, a timeout or any other failure, display "**Warning:** on_complete failed: {reason}" (`exit {N}` or `timed out`, and nothing the hook printed) and continue. **The hook must never fail the workflow:** it is integration glue (downstream distribution, notifier, pipeline chain), and a failure there is orthogonal to the export outcome. The warning is in neither the envelope nor the result file: the hook reads the result file, so both are written before it runs.

**Say that it ran.** Once the hook has run, display the line {project-root}/_bmad/skf/scripts/shared/references/on-complete-disclosure.md section 2 gives.

### 7. Chain to Health Check

When `{headless_mode}` is true, delete the `{run_dir}` folder: the run's envelope is built. Then load, read the full file, and execute `{nextStepFile}`. The health-check step is the true terminal step: do not stop here even though the summary reads as final.
