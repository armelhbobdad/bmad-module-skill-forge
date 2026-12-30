---
nextStepFile: 'health-check.md'
outputFile: '{forge_data_folder}/analyze-source-report-{project_name}.md'
writeSkillBriefHelper: '{project-root}/_bmad/skf/scripts/skf-write-skill-brief.py'
skillInventoryHelper: '{project-root}/_bmad/skf/scripts/skf-skill-inventory.py'
composeDescriptionHelper: '{project-root}/_bmad/skf/scripts/skf-compose-description.py'
---

# Step 1a §0a: Docs-Only Short-Circuit

Reached from `step-auto-scope.md` §0c when the target is a documentation URL (not a repository URL or local path). It validates the URL, writes a minimal brief and analysis report, emits the result envelope, and chains directly to health-check: the standard auto-scope body (§1 through §9 in `step-auto-scope.md`) never runs for a docs-only target. `{coexistence_suffix}`, `{forge_tier}`, `{author_name}`, `{current_date}`, and the classification set upstream in §0/§0c carry into this file.

## MANDATORY SEQUENCE: §0a

Every HARD HALT in this file names its exit code, `halt_reason` and phase. When `{headless_mode}` is true it first prints its envelope on stderr through the shared emitter (`{emitEnvelopeHelper}` and `{run_dir}` come from SKILL.md On Activation): stage `{run_dir}/halt.json` as `{"phase": "<phase>", "reason": "<the halt message>", "halt_reason": "<halt_reason>", "mode": "auto", "source_type": "docs-only"}`, plus `"path"` when the halt names one, then run

```bash
uv run {emitEnvelopeHelper} emit-halt --workflow skf-analyze-source --run-dir "{run_dir}" --target stderr < "{run_dir}/halt.json"
```

and display the line it prints verbatim. Write the payload as valid JSON: in the halt message and `path`, replace each backslash with / and each double quote with a backtick. If the emitter exits non-zero or prints no line, display the halt message alone. An interactive HALT displays its message and emits nothing.

`{url}` is the address: in a command as the user typed it, and in the report, the brief and every message the `source_repo` §0's `derive-name` printed.

### 1. Validate URL reachability

When §0's `derive-name` call gave `git_probe` `no-git` (git is missing, so nothing asked whether `{url}` is a repository), write `git_probe_unanswered: {url} was not checked for a repository: git is missing` to `{run_dir}/warning.txt` with a file write and run `uv run {emitEnvelopeHelper} record --run-dir "{run_dir}" --warning "$(cat "{run_dir}/warning.txt")"` (if it fails, go on). Then check that the URL answers:

```bash
curl -sI --max-time 5 '{url}'
```

- On **2xx/3xx** response: URL is reachable. When the address the user typed has a login before its host and the printed `source_repo` has none, record a warning in the same way: `docs_login: Create Skill reads no page behind a login, so it stops there with exit code 3 unless the page opens without one`. Continue.
- On **4xx/5xx**, DNS failure, or timeout: HARD HALT (exit code 3, `halt_reason: "resolution-failure"`, phase `auto-docs-only:1`, path `{url}`): "Documentation URL unreachable: {url}: {status or error}".

### 2. Derive skill name from URL domain

`{skillInventoryHelper}` is SKF's `skf-skill-inventory.py` helper under the module root. If it is missing, HARD HALT (exit code 3, `halt_reason: "resolution-failure"`, phase `auto-docs-only:2`): "`skf-skill-inventory.py` is missing. Ask the bmad skill to run `bmad setup skf` from the project root."

Name the skill with the helper that names every brief. It names a documentation URL after its host (`https://docs.example.com/guide/intro` gives `docs-example-com`), the name §0c's coexistence check compared:

```bash
uv run {skillInventoryHelper} derive-name --target '{url}'
```

`{skill_name}` ← `.name`. If `{coexistence_suffix}` is non-empty, append it to the skill name (e.g., `docs-example-com-wiki`).

### 3. Write analysis report

Update {outputFile} with docs-only results. If the write fails, HARD HALT (exit code 4, `halt_reason: "write-failed"`, phase `auto-docs-only:3`, path `{outputFile}`): "The analysis report could not be written: {the error}."

**Update frontmatter:**
```yaml
stepsCompleted: ['init', 'auto-scope']
lastStep: 'auto-scope'
source_type: docs-only
confirmed_units:
  - name: '{skill_name}'
    shape: 'docs-only'
    confidence: 1.0
    export_count: 0
    package_count: 0
```

**Append body section:**
```markdown
## Auto-Scope Analysis

**Mode:** auto (docs-only short-circuit)
**Source Type:** docs-only
**Documentation URL:** {url}
**Skill Name:** {skill_name}
```

### 4. Write skill brief via canonical writer

`{writeSkillBriefHelper}` is SKF's `skf-write-skill-brief.py` helper under the module root. If it is missing, HARD HALT (exit code 3, `halt_reason: "resolution-failure"`, phase `auto-docs-only:4`): "`skf-write-skill-brief.py` is missing. Ask the bmad skill to run `bmad setup skf` from the project root."

The brief's description is the one `{composeDescriptionHelper}` (SKF's `skf-compose-description.py` helper under the module root) composes for a target with no local folder:

```bash
uv run {composeDescriptionHelper} compose --skill-name '{skill_name}' --target='{url}'
```

Bind `{description}` ← the `description` it prints, used as written: `The {skill_name} skill, from {url}. Use when working with code or content from {url}.` When the helper is missing, write that sentence yourself.

Write the flat context below as `{run_dir}/brief-{skill_name}.json`, a file and never an echo'd string:

```json
{
  "name":             "{skill_name}",
  "target_version":   null,
  "detected_version": null,
  "source_type":      "docs-only",
  "source_repo":      "{url}",
  "language":         "documentation",
  "description":      "{description}",
  "forge_tier":       "{forge_tier}",
  "created":          "{current_date}",
  "created_by":       "{author_name}",
  "scope_type":       "docs-only",
  "scope_include":    [],
  "scope_exclude":    [],
  "scope_notes":      "Docs-only skill created from documentation URL",
  "doc_urls":         [{"url": "{url}", "label": "Primary Documentation"}],
  "source_authority": "community",
  "version_resolved": "1.0.0"
}
```

Leave out every other optional key: the writer reads an absent key as unset.

Then hand it to the writer, which checks it, creates the folder and writes the brief atomically:

```bash
uv run {writeSkillBriefHelper} write --target "{forge_data_folder}/{skill_name}/skill-brief.yaml" --from-flat < "{run_dir}/brief-{skill_name}.json"
```

Keep the `brief_path` it prints for §5. If it exits non-zero, the brief is rejected or unwritten: HARD HALT (exit code 4, `halt_reason: "write-failed"`, phase `auto-docs-only:4`, path `{forge_data_folder}/{skill_name}/skill-brief.yaml`): "The brief for {skill_name} was rejected or could not be written: {its `message`}."

### 5. End the run

The shared emitter writes the result files and prints the envelope; this section stages their content, in every mode. Write `{run_dir}/result-context.json`:

```json
{
  "status": "success",
  "report_path": "{outputFile as an absolute path}",
  "brief_paths": ["{the brief_path §4 printed}"],
  "unit_counts": {"confirmed": 1, "skipped": 0, "maybe": 0},
  "mode": "auto",
  "source_type": "docs-only",
  "result_contract": {
    "skill": "skf-analyze-source",
    "status": "success",
    "outputs": [{"type": "report", "path": "{outputFile as an absolute path}"}, {"type": "brief", "path": "{the brief_path §4 printed}"}],
    "summary": {"mode": "auto", "source_type": "docs-only", "brief_count": 1, "units": ["{skill_name}"]}
  }
}
```

**On-complete disclosure.** When `{onCompleteCommand}` is non-empty, name it among the run's warnings before the emitter runs, as {project-root}/_bmad/skf/scripts/shared/references/on-complete-disclosure.md section 1 says, so the line and the result file say a hook is set.

Add `"coexistence": "alongside"` when `{coexistence_suffix}` is non-empty ([A]longside was selected in §0c). The `source_type` field signals downstream consumers (BS) to skip repo-based enrichment. Then run:

```bash
uv run {emitEnvelopeHelper} emit --workflow skf-analyze-source --run-dir "{run_dir}" --result-dir "{forge_data_folder}" < "{run_dir}/result-context.json"
```

The emitter stamps the UTC time and the run id into the record, writes `{forge_data_folder}/analyze-source-result-{YYYYMMDD-HHmmss}.json` and its `analyze-source-result-latest.json` copy, and prints the `SKF_ANALYZE_RESULT_JSON:` line on stdout. When `{headless_mode}` is true, bind `{result_envelope_line}` ← the line and do not display it here: the shared health check displays it verbatim as the run's last line (the line the retry below prints when the first run printed none, and empty when neither run printed one). A per-run record that could not be written leaves `result_path` null, and a `-latest` copy that could not be written leaves it set; either adds a `result_file_write_failed` warning to the line, and the run still finishes. If the emitter exits non-zero, correct `result-context.json` from the message on its stderr and run it once more; if it fails again, HARD HALT (exit code 4, `halt_reason: "write-failed"`, phase `auto-docs-only:5`, path `{forge_data_folder}`): "The result contract could not be written: {its message}."

If `{onCompleteCommand}` is non-empty, the line's `result_path` is not null and its `warnings` hold no `result_file_write_failed` entry naming `analyze-source-result-latest.json`, invoke it now from `{project-root}`: `{onCompleteCommand} --result-path="{forge_data_folder}/analyze-source-result-latest.json"`. Display a failure as "on_complete failed: {reason}" (`exit {code}` or `timed out`, and nothing the hook printed); it never fails the run. When `{onCompleteCommand}` is non-empty but `result_path` is null or a `result_file_write_failed` warning names `analyze-source-result-latest.json` (the copy alone failed), skip the hook and say so: "on_complete skipped: `analyze-source-result-latest.json` was not written."

**Say that it ran.** Once the hook has run, display the line {project-root}/_bmad/skf/scripts/shared/references/on-complete-disclosure.md section 2 gives.

### 6. Chain to health check

Delete the run folder, whose payloads the emitter has read: `rm -rf "{run_dir}"`. Then load, read fully, and execute {nextStepFile} to run the shared workflow health check.
