# Description Guard Protocol

## Overview

Tools that may rewrite SKILL.md (SKF Skill Check's `check --fix`, the `skf-shard-body.py` body split, and any future tool that may rewrite SKILL.md frontmatter) can replace, truncate, or otherwise mutate the `description` field. The upstream skill-check's `--fix` did: it sometimes substituted a generic version, and sometimes re-introduced angle-bracket tokens that earlier sanitization removed. SKF Skill Check changes `description` only with `--fix-description`, which no SKF workflow passes, so around its calls the guard is a safety net.

The on-disk description is **authoritative**: it has been compiled (in `skf-create-skill`) or merged (in `skf-update-skill`) with deliberate trigger-optimization. Losing it to a tool's well-meaning rewrite breaks agent discovery quality and can re-introduce angle brackets that create-skill removed, which the Claude platform does not accept in a skill description (it cannot contain XML tags).

Any tool invocation that may touch SKILL.md must run inside the four-phase guard below. Workflows invoke the deterministic phases (1, 3, 4) via `skf-description-guard.py`, which each calling step binds as `{descriptionGuardHelper}` from its `descriptionGuardHelper` frontmatter key (SKF's helper under the module root); the LLM only performs phase 2 (the tool call itself).

In the commands below, `<skill-md-path>` is the path of the SKILL.md the tool may rewrite, and `<run-folder>` is the calling workflow's run folder.

## The Four-Phase Guard

### 1. Capture

Before invoking the tool, snapshot the on-disk `description` value into the run folder:

```bash
uv run {descriptionGuardHelper} \
    capture "<skill-md-path>" > "<run-folder>/description-guard.json"
```

The file holds `capture`'s output:

```json
{
  "description": "the snapshotted value",
  "schema_hash": "sha256:..."
}
```

A caller may read the `description` value from the file into workflow context as `guarded_description`, never into a shell string. Also keep the in-context copy synced with the on-disk pre-call state.

### 2. Execute

Run the tool as specified in its section. The LLM performs this step normally: SKF Skill Check's `check --fix`, the `skf-shard-body.py` body split, or whatever is documented in the calling stage.

### 3 + 4. Verify and Restore

After the tool completes, run:

```bash
uv run {descriptionGuardHelper} \
    verify-restore "<skill-md-path>" \
    --captured-file "<run-folder>/description-guard.json"
```

`--captured-file "<path>"` reads the snapshot from a JSON file's `description`: `capture`'s output saved in the run folder, or another JSON file whose `description` holds the value (quick-skill re-runs with its `metadata.json`). Every calling step passes the file, so the description never passes through a shell string. An empty or whitespace-only `description` in the file is refused like an empty `--captured-description` (below), and so is a file the helper cannot read or that holds no string `description`.

The alternative, `--captured-description <value>`, is for a caller that holds no file and runs the helper with an argument list, without a shell. A shell string must never carry a description: inside double quotes the shell runs backticks and `$(...)`, expands `$name`, and a `"` ends the argument or drops out of it, so the call breaks, or the guard writes a changed description over one the tool never touched.

The script:

1. Re-reads on-disk `description`
2. Compares it against the snapshot (the `description` in the `--captured-file` file, or `--captured-description`) using **token-stream equality**: split each string on whitespace, compare resulting token lists element-by-element
3. If diverged: atomically rewrites the frontmatter `description` field with the snapshot

Output JSON:

```json
{
  "diverged": true|false,
  "restored": true|false,
  "diff_kind": "none|whitespace-only|replaced|truncated|deleted",
  "current_description": "what was on disk before any restore"
}
```

If `restored == true`, also set the in-context copy of `description` to the snapshot's `description`, read from the file as `guarded_description`, so subsequent stages do not work from a stale tool-mutated version. Record `description_guard_restored: true` (with the tool name and the `diff_kind`) in workflow context for the evidence report.

**Empty snapshot refusal.** The helper exits 1 and leaves the file untouched when the snapshot is empty or whitespace-only: the `description` in `<run-folder>/description-guard.json`, or an empty `--captured-description`. It does the same when it cannot read that file, or the file holds no JSON with a string `description`. There is nothing to restore from: either the snapshot was lost between capture and verify, or the field was already empty before the tool ran. Never retry with the empty value: writing it back would blank the field the guard exists to protect. If the compiled description is still available in context (the in-context SKILL.md copy), write it as `{"description": <that value as a JSON string>}` to the same file with a file write, never `echo`, and re-run `verify-restore` on it once. Otherwise, or when that re-run exits 1 too, record `description_guard_restored: false` and `description_guard_refused: empty-capture` (with the tool name) in workflow context; the calling stage's evidence-report populator renders that as a fired guard (`Restored: false`, the triggering tool, `Original description preserved: false`, and a `Notes` line that names the `empty-capture` refusal) rather than as the clean-run state, whose follow-up fields all hold the template's no-fire `none`, and the frontmatter validator surfaces the empty field through the normal artifact path.

## Why Token-Stream Comparison

Token-stream comparison is the documented sweet spot between two failure modes:

- **Looser fuzzy matching** would let a tool swap one word past the guard (e.g., replace "compile" with "build").
- **Naive whitespace-normalized equality** would trip on a tool that collapses `"foo  bar"` → `"foo bar"` (cosmetic whitespace fix), forcing unnecessary restore writes.

Splitting on whitespace and comparing token lists catches replaced words, truncation, deletion, and angle-bracket re-introduction while ignoring trailing newlines, re-wrapped quoted strings, and collapsed inner runs.

## What Counts as Divergence

- **`replaced`**: different content (any word changed)
- **`truncated`**: current tokens are a strict prefix of captured
- **`deleted`**: the field is empty or whitespace-only on disk
- **`whitespace-only`**: token streams match but raw strings differ (**not** divergence; do not restore)
- **`none`**: byte-identical (**not** divergence)

## Rebuild a Frontmatter That Does Not Parse

`capture` cannot read a frontmatter that does not parse, and SKF Skill Check keeps one as it is (its `--fix` refuses to replace it) and scores the skill 70. Where the step that wrote SKILL.md also wrote a `metadata.json` whose `name` and `description` are all its frontmatter holds, it runs, before the capture:

```bash
uv run {descriptionGuardHelper} \
    rebuild "<skill-md-path>" --metadata "<metadata.json>"
```

A frontmatter that parses is left alone (`{"rebuilt": false, ...}`, exit 0). One that does not is written again from those two fields, in the file's line ending, and the helper prints `{"rebuilt": true, "cause": "...", "note": "..."}`, the note one line that says what was wrong. That covers a SKILL.md that starts with a byte order mark, has no frontmatter, has one after blank lines, opens it with `--- ` or `----` or closes it with `--- `, `----` or `...`, has no closing line before the body's first Markdown heading, or holds one that is not valid YAML to PyYAML or to SKF Skill Check, which also refuses a repeated key, or one with no keys at all.

The helper reads the frontmatter line by line and keeps the body as written, though a line indented under the frontmatter's keys is read as YAML, even after a blank line. The frontmatter ends at a closing line, with a `#` comment just above it read as YAML, or at a Markdown heading at column 0, where the body of a frontmatter with no closing line starts (SKF Skill Check would close it at the body's first `---` thematic break). It exits 1 and leaves the file as it was when a line it would replace could be body text (a code fence, a line that is neither YAML nor a heading, as in a frontmatter that is a YAML list or a single value, a `key:` line after a blank line, a `#` line that could be a comment or a heading), when text other than blank lines, and no heading, comes before the frontmatter, when nothing tells where the body starts, or when `metadata.json` cannot be read or holds no non-empty `name` and `description`. It exits 2 with `rebuild_error` in its JSON when the rewrite does not read back or cannot be written. Quick Skill is the one caller: Create Skill reads the frontmatter when it sanitizes the description, before its `metadata.json` exists, and has one that does not parse fixed or stops there, and Update Skill keeps the frontmatter of the version it updates.

## Post-Restore Re-Validation (Optional)

Skills that run frontmatter compliance checks (e.g. `skf-create-skill validate.md`) should additionally re-validate the restored description against the frontmatter contract after restore: a restored value must still satisfy the length limit and required-field shape. (create-skill also checks the final description for angle brackets, in its validate §6, after every tool has run.) Run the frontmatter validator the calling step resolves (create-skill resolves `{frontmatterValidator}` from its `frontmatterValidatorHelper`):

```bash
uv run {frontmatterValidator} "<skill-md-path>"
```

If the validator reports failure for the `description` field, flip the Schema row in the evidence report back to `FAIL` and record `description_guard_revalidation: FAIL` with the validator diagnostic. Do not halt; let the failure surface through the normal artifact path so step health-check and the result contract record it.

## Why This Protocol Is Centralized

Previously, each tool invocation in each calling stage carried its own copy of the capture/verify/restore prose. Duplicated defensive logic drifts: a fix in one section did not propagate to the other, and adding a new tool invocation required remembering to copy the pattern. This file is the maintainers' reference for the guard, and no stage loads this file at run time. The rules each calling stage acts on, the restore handling and the empty-snapshot refusal, are also stated in the stage's §0 (quick-skill states them beside its one guarded call): change them there, and keep this file in step.

## Calling Workflows

- skills/skf-create-skill/references/validate.md: wraps SKF Skill Check's `check --fix` (§2) and the `skf-shard-body.py` body split (§4). Runs the optional post-restore re-validation.
- skills/skf-update-skill/references/verify-publish.md: wraps SKF Skill Check's `check --fix` in §7 and the `skf-shard-body.py` body split in the `body-split.md` §7 loads, then re-checks the [MANUAL] blocks. Does not run post-restore re-validation.
- skills/skf-quick-skill/references/write-and-validate.md: wraps SKF Skill Check's `check --fix` in §3, which also states the restore and empty-snapshot rules, and first rebuilds a frontmatter that does not parse from the package's `metadata.json`. With no guard helper it runs SKF Skill Check without `--fix`. Does not run post-restore re-validation.
