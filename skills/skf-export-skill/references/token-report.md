---
nextStepFile: 'summary.md'
# SKILL.md's On Activation resolved {countTokensHelper}.
---

# Step 4: Token Report

## STEP GOAL:

To calculate approximate token counts for all exported artifacts and present a clear report showing the token cost of each component, helping users understand the context budget impact of their skills.

## Rules

- Focus only on token counting and reporting: this step writes nothing, and deletes only a dry run's stage folder (§3)
- Auto-proceed when complete
- **Multi-skill mode:** when step 1 loaded more than one skill (`len(skill_batch) > 1`), run the helper once per skill, then present one aggregate table with one row per skill (context-snippet.md, SKILL.md, metadata.json, references/, package total) and the Context Budget Impact per skill (its `context_budget.on_trigger`, `full_disclosure` and `snippet`). The `managed_section`, `context_budget.always_on` and `snippet_budget.managed_section` values are identical across runs (same target files): measure and report them once for the run.

## MANDATORY SEQUENCE

### 1. Measure Token Counts

Run `{countTokensHelper}` against the resolved skill package, passing every target context file so the shared managed section is measured:

```bash
uv run {countTokensHelper} "{resolved_skill_package}" --target-file "{context_file_1}" --target-file "{context_file_2}"
```

Pass one `--target-file` per entry in `target_context_files` (resolved in step 1). The helper measures the managed section from the first target file that contains a `<!-- SKF:BEGIN -->…<!-- SKF:END -->` block.

**On a dry run with passive context on**, nothing was written, so measure what this run staged: the skill's draft, and the body step 3 §4b staged for the first entry of `target_context_files` (`{context_file_1}`), which the helper wraps in markers as §9 would write it:

```bash
uv run {countTokensHelper} "{resolved_skill_package}" --snippet "{export_stage_dir}/drafts/{skill-name}/context-snippet.md" --section-file "{export_stage_dir}/previews/{context_file_1}.skf-content" --target-file "{context_file_1}" --target-file "{context_file_2}"
```

Each `tokens` value is a char-over-four estimate (`len(text)//4`, the SKF-wide convention shared with `skf-validate-output.py`); each `words` value is the whitespace-split count for the report's Words column.

**If `passive_context` was disabled:** run `uv run {countTokensHelper} "{resolved_skill_package}" --no-snippet`, with no `--target-file`, so it reports no `context-snippet.md` row and no managed section whatever is on disk, and render the context-snippet.md and Managed section rows, the always-on cost and the snippet budget as "N/A (disabled)", since `{passive_context}` is false.

### 2. Present Token Report

Render the report straight from the helper JSON, with no re-counting. In each table row, `{n}` ← the row's `words` and `{t}` ← its `tokens`:

- `context-snippet.md` row → `files[].tokens` / `.words` for `role: context-snippet`
- `Managed section` row → `managed_section.words` / `.tokens`; `{target-file-list}` ← `managed_section.target_files`, joined with commas; `{skill-count}` ← `managed_section.skills` (report the row once for the run)
- `SKILL.md` row → `files[]` for `role: skill-md`
- `metadata.json` row → `files[]` for `role: metadata`
- `references/` row → `references_total.words` / `.tokens`; `{count}` ← `references_total.count`
- `Package total` row → `package_total.words` / `.tokens`

The Context Budget Impact lines, per skill in multi-skill mode (the always-on cost once for the run):

- `{managed-section-tokens}` ← `context_budget.always_on`, the managed section's tokens (N/A when null)
- `{measured-file}` ← `managed_section.source_file`, the target file the helper measured; on a dry run, which measures the staged preview, `{context_file_1}` instead
- `{skill-tokens}` ← `context_budget.on_trigger`, SKILL.md's tokens
- `{total-tokens}` ← `context_budget.full_disclosure`, SKILL.md's tokens plus `references_total.tokens` (never `package_total`, which also counts the snippet and metadata.json)
- `{snippet-tokens}` ← `context_budget.snippet`, the context-snippet.md row's tokens
- `{skill-name}` ← `skill_package`, its last folder (multi-skill mode only)

The Snippet Budget values, in UTF-8 bytes, per skill in multi-skill mode (the managed section's once for the run):

- `{budget-bytes}` ← `snippet_budget.budget_bytes`, the target per skill: what one skill's snippet should add to every session, shown on every export
- `{warn-bytes}` ← `snippet_budget.warn_bytes`, the size above which a snippet is warned about
- `{snippet-bytes}` ← `snippet_budget.snippet.bytes`, the snippet's size, and `{over-bytes}` ← `snippet_budget.snippet.over`, the bytes above the target (0 when within it)
- `{longest-line}` ← `snippet_budget.snippet.longest_line.line`, `{longest-field}` ← `snippet_budget.snippet.longest_line.field` (the line's key, such as `gotchas` or `api`; `unnamed` when null) and `{longest-bytes}` ← `snippet_budget.snippet.longest_line.bytes`
- `{section-bytes}` ← `snippet_budget.managed_section.bytes` and `{bytes-per-skill}` ← `snippet_budget.managed_section.bytes_per_skill`, the measured block and its bytes over its skills (N/A when null)

"**Token Report**

| Artifact | Words | Est. Tokens | Notes |
|----------|-------|-------------|-------|
| context-snippet.md | {n} | ~{t} | Passive context (always-on) |
| Managed section (all skills) | {n} | ~{t} | In {target-file-list}, all {skill-count} skills |
| SKILL.md | {n} | ~{t} | Active skill (on-trigger) |
| metadata.json | {n} | ~{t} | Machine-readable |
| references/ | {n} | ~{t} | {count} files |
| **Package total** | **{n}** | **~{t}** | **This skill's own artifacts (snippet + SKILL.md + metadata + references); excludes the shared Managed section row** |

**Context Budget Impact:**
- **Always-on cost:** ~{managed-section-tokens} tokens (measured in {measured-file}; the managed section is in {target-file-list})
- **On-trigger cost:** ~{skill-tokens} tokens (when SKILL.md is loaded)
- **Full disclosure cost:** ~{total-tokens} tokens (if references/ also loaded)

**Snippet budget:** a target of {budget-bytes} bytes per skill. This snippet: {snippet-bytes} bytes (~{snippet-tokens} tokens). Managed section: {section-bytes} bytes, {bytes-per-skill} per skill."

**In multi-skill mode**, render the Context Budget Impact and the snippet budget this way instead: the always-on cost once for the run, then one line per skill, each from that skill's own run:

"**Context Budget Impact:**
- **Always-on cost:** ~{managed-section-tokens} tokens (measured in {measured-file}; the managed section is in {target-file-list})
- **{skill-name}:** on-trigger ~{skill-tokens} tokens, full disclosure ~{total-tokens} tokens, snippet ~{snippet-tokens} tokens ({snippet-bytes} bytes)

**Snippet budget:** a target of {budget-bytes} bytes per skill. Managed section: {section-bytes} bytes, {bytes-per-skill} per skill."

**A snippet over {warn-bytes} bytes.** The target is a figure to measure against, not a warning: most snippets Export writes today are over it, and no step of Export can bring one under, since the gotchas line is never trimmed. For each skill whose `snippet_budget.snippet.warn` is true (a snippet over `snippet_budget.warn_bytes`, 1,024 bytes, where the outliers start), display warning (code `snippet_oversized`): "**{skill-name}: snippet over {warn-bytes} bytes:** {snippet-bytes} bytes, {over-bytes} above the {budget-bytes}-byte target per skill; its longest line is line {longest-line} (`{longest-field}`, {longest-bytes} bytes)." It is a warning only: the snippet and the managed section are written as they are, and nothing is trimmed for it. A snippet over the target but not over {warn-bytes} bytes shows only on the Snippet budget line; it, a run with passive context off and a snippet the helper did not find (`snippet_budget.snippet` null) give no warning.

### 3. Proceed to Summary

On a dry run with passive context on, delete the `{export_stage_dir}` folder.

Display: "**Proceeding to export summary...**"

Auto-proceed (no user choices): once the token report is displayed, load, read entirely, and execute `{nextStepFile}`.
