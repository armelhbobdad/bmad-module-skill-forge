---
nextStepFile: 'update-context.md'
snippetFormatData: '{snippetFormatPath}'
snippetContentRulesData: 'shared/references/snippet-content-rules.md'
---

# Step 2: Generate Snippet

## STEP GOAL:

To generate or update context-snippet.md for the skill in the Vercel-aligned indexed format, with no T2 annotation in it.

## Rules

- Focus only on generating the context-snippet.md content: it carries no T2 annotation, confidence label or citation, and T2-future content reaches its gotchas line only as SKILL.md's `## Migration & Deprecation Warnings` section states it (`{snippetContentRulesData}` §3a)
- If `passive_context: false` was detected in step 1, skip this step entirely
- **Multi-skill mode:** when step 1 loaded more than one skill (`len(skill_batch) > 1`), iterate sections 2 to 5 per skill. Each skill has its own prior snippet state (§2.5: its `prior_gotchas` carry-forward and its `prior_api`): do not share state across skills. §2.7 resolves `{skill_root}`, the snippet's root only, and §2.8 creates the stage folder once for the run (neither depends on the skill).
- Every HALT names its exit code, `halt_reason` and phase; in headless mode it first emits its envelope as `references/result-envelope.md` states

## MANDATORY SEQUENCE

### 1. Check Passive Context Setting

**If `passive_context: false` was detected in step 1:**

"**Passive context disabled in preferences.yaml. Skipping snippet generation.**"

Auto-proceed immediately to {nextStepFile}.

**If `passive_context: true` (default):** Continue to §2.

### 2. Load Snippet Format

Load {snippetFormatData} and read the format template for the skill type.

### 2.5. Check Existing Snippet

Read the prior snippet's `|gotchas:` and `|api:` lines, and whether an export wrote it, as §2.5 of `{snippetContentRulesData}` says, binding `prior_gotchas`, `prior_api` and `is_first_export`.

### 2.7. Resolve Skill Root Path

**If `{snippet_skill_root_override}` is set** (by SKF's config, or for this run by step 1's snippet-root option (d)): use its value directly as `{skill_root}` and skip the IDE-mapping lookup below. This is the authoring-repo escape hatch, for repos where skills live under a single shared directory (e.g. skills/) that does not match any per-IDE skill root. Log: "Using snippet_skill_root_override: `{override}`, bypassing the IDE mapping for the snippet root path."

**Otherwise (default):** Using the first entry in `target_context_files` (resolved in step 1), take its `skill_root` value. This is the IDE's actual skill directory (e.g., `.claude/skills/`, `.windsurf/skills/`, `.github/skills/`).

Store `{skill_root}` for use in snippet generation: it is the snippet's root only, the `root:` path of the context-snippet.md this step stages. It is not a context file's root: step 3 builds each context file's managed section with that target's own skill root, so with `ides` [claude-code, codex] the AGENTS.md rows take `.agents/skills/` while the snippet keeps `.claude/skills/`.

### 2.8. Stage Folder

Once per run (skip this when `{export_stage_dir}` is already bound, as for the second skill of a batch), create the run's stage folder outside the project and bind `{export_stage_dir}` to the path this prints:

```bash
uv run python -c "import tempfile; print(tempfile.mkdtemp(prefix='skf-export-'))"
```

§3a writes each skill's gotchas judgments there, under `gotchas/`, §4 stages each skill's snippet draft there, under `drafts/{skill-name}/`, and step 3 stages each context file's new section there, under `previews/`, so a dry run leaves nothing beside a skill package or a context file. Step 3 deletes the folder on every exit, cancels and halts included, except its §8 dry run, which keeps it: step 4 measures the drafts and previews, then deletes it.

### 3. Generate Snippet Content

Generate the snippet's content by §3 of `{snippetContentRulesData}`: §3a for the gotchas of both skill types, then §3b for a single skill (`skill_type: "single"`) or §3c for a stack skill (`skill_type: "stack"`).

### 4. Verify Token Count

Write the generated snippet to `{export_stage_dir}/drafts/{skill-name}/context-snippet.md` with your file-write tool, and measure the draft with `{countTokensHelper}`, the count step 4's token report uses:

```bash
uv run {countTokensHelper} "{export_stage_dir}/drafts/{skill-name}"
```

Bind `{count}` ← the `tokens` value of its `context-snippet.md` row (`len(text)//4`, the SKF-wide convention).

- Target: 600 bytes per skill (about 150 tokens), the figure step 4's token report measures each snippet against; most snippets run over it, and nothing in this step trims for it
- Hard ceiling: 300 tokens (a Deep-tier snippet whose gotchas carry load-bearing breaking-change notices may come close to it)
- If `{count}` is above 300, drop api names from the end of the §3b ranking, one at a time, writing the draft again and measuring it again after each, until `{count}` is 300 or below; only when the api line is gone and `{count}` is still above 300, shorten the key-types summary the same way. **Do NOT drop gotchas to fit**: gotchas exist precisely to deliver the "do not rely on training data" signal and are the last thing to cut

When the helper exits non-zero, delete the `{export_stage_dir}` folder and HALT (exit code 4, `halt_reason: "context-rebuild-failed"`, phase `generate-snippet §4`): "SKF cannot measure the snippet: {the helper's error}. Ask the bmad skill to run `bmad setup skf` from the project root, then re-run the export."

When the trim dropped an api name or shortened the key-types summary, emit warning (code `snippet_trimmed`): "**{skill-name}: snippet trimmed to 300 tokens:** {each api name dropped, and the key-types summary as it was before it was shortened}."

Then check the draft against its package:

```bash
uv run {validateOutputHelper} "{export_stage_dir}/drafts/{skill-name}" --snippet-check --package "{resolved_skill_package}"
```

It checks that line 1 names this skill at its metadata.json version, line 2's `|IMPORTANT:` start, that no blank or bare `|` line or SKF marker sits inside the snippet, and that each `SKILL.md#slug` or `references/{file}.md#slug` anchor names a heading of the package. When it exits non-zero, correct the draft as each high or medium issue says, write, measure and trim it again as above, and run the check once more. When it fails again, delete the `{export_stage_dir}` folder and HALT (exit code 4, `halt_reason: "context-rebuild-failed"`, phase `generate-snippet §4`): "The snippet draft of {skill-name} fails its check: {each high or medium issue's `field` and `message`, or the helper's `error:` line}. Re-run the export."

### 5. Preview the Snippet

Nothing is written to a skill package in this step: step 3 copies each measured draft into its package after its [C] gate (§9c), and a dry run never does.

**If dry-run mode:**

"**[DRY RUN] context-snippet.md would be written to:**
`{resolved_skill_package}/context-snippet.md`

**Content:**
```
{generated snippet content}
```

**Estimated tokens:** {count}"

**If NOT dry-run:**

"**context-snippet.md staged.** Step 3 writes it to `{resolved_skill_package}/context-snippet.md` once its context-update gate passes.
**Estimated tokens:** {count}"

### 6. Proceed to Context Update

Display: "**Proceeding to context update...**"

Auto-proceed (no user choices): once each snippet is staged (or generation is skipped via the `passive_context` opt-out), load, read entirely, and execute `{nextStepFile}`.

