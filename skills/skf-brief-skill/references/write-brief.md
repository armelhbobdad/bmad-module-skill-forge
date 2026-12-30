---
qmdRegistrationFile: 'references/qmd-collection-registration.md'
nextStepFile: 'health-check.md'
writeSkillBriefHelper: '{project-root}/_bmad/skf/scripts/skf-write-skill-brief.py'
validateBriefSchemaHelper: '{project-root}/_bmad/skf/scripts/skf-validate-brief-schema.py'
sourceTreeHelper: '{project-root}/_bmad/skf/scripts/skf-source-tree.py'
---

# Step 5: Write Brief

## Rules

- Focus only on writing the file: all decisions have been made
- Do not change any field values without user request: the brief was already approved. The writer drops one leading `v` of the version (a tag pin's `v2.0.3` is written `2.0.3`, since the version folders hold the release) and says so in its warnings

## Sequence

### 1. Reference the Schema (LLM context only)

`{writeSkillBriefHelper}` is SKF's `skf-write-skill-brief.py` helper under the module root. HALT if it is missing.

The writer enforces the brief schema, so load `shared/references/skill-brief-schema.md` only to explain a field to the user.

### 2. Resolve Output Path

Resolve the target write path, `{resolved-target-path}`:
- Primary: `{forge_data_folder}/{skill-name}/skill-brief.yaml`
- Fallback (when `{forge_data_folder}` is not set or doesn't exist): `{output_folder}/forge-data/{skill-name}/skill-brief.yaml` and inform user "**Note:** forge_data_folder not configured. Writing to {output_folder}/forge-data/{skill-name}/ instead."

The script's atomic-write helper creates parent directories as needed (`mkdir -p`): no separate mkdir call required.

### 2b. Existing Brief: Overwrite Policy

Before writing, check whether the resolved target path already exists.

**Ratify path (`ratify_mode: true` in workflow context):** step 1 (`references/gather-intent-ratify.md`) authorized overwriting only the brief it read, `ratify_source_path`: interactively by `[R] Ratify` or step 1's `[U] Revise`, then reviewed and approved at step 4, or headlessly by a `from_brief` argument. Check whether the target is that file (the same file through any path or link): write the two paths as they are, `{resolved-target-path}` on the first line and `{ratify_source_path}` on the second, to `{run_dir}/paths.txt` with a file write, never `echo` or a heredoc, then run:

```bash
uv run python -c 'import os, sys; a, b = sys.stdin.read().splitlines()[:2]; print("same" if os.path.exists(a) and os.path.exists(b) and os.path.samefile(a, b) else "different")' < "{run_dir}/paths.txt"
```

- **`same`:** skip both gates below, with no `force` needed: log a single-line `brief-skill: ratify-mode auto-overwriting existing brief at {path}` and proceed to §3.
- **`different`** (the brief lives outside `{forge_data_folder}/<name>/`, or step 4 renamed it): an existing file at the target is another brief, so the gates below apply as on the derive route.

**Derive run** (any run but a ratify run), when the file exists: read the scope amendments it holds, create-skill's log of scope changes, so the new brief keeps them. `{validateBriefSchemaHelper}` is SKF's `skf-validate-brief-schema.py` helper under the module root; HALT if it is missing. Run:

```bash
uv run {validateBriefSchemaHelper} "{resolved-target-path}" > "{run_dir}/existing-brief.json"
```

Bind `existing_amendments` to the `brief.scope.amendments` it writes when that is a non-empty list, whatever `valid` says; a `brief` that is null leaves it unset. §3 passes it as `scope_amendments` whenever the run overwrites the file, on `[Y]` below or on a headless `force`, and the writer's `--held-amendments-only` keeps only the entries whose change the new scope still holds: a `promoted` path the new `scope.include` does not list, for one, is dropped with a warning, so update-skill offers that path again instead of reading it as in scope.

**Interactive (`{headless_mode}` is false), unless the ratify check printed `same`:**

If the file exists, present:

"**An existing brief was found at `{path}`.**
{If existing_amendments is set:}
It holds {count} scope amendments (create-skill's log of scope changes); the new brief keeps each one whose change its scope still holds.
Overwrite it with the brief you just approved? [Y/N]"

- **[Y]** Overwrite: proceed to §3.
- **[N]** Cancel: emit a single-line stderr log `brief-skill: overwrite-cancelled at {path}` and HALT with exit code 5 (do not chain to step 6; the run produced no new artifact).

**GATE [default: HALT unless `force` was supplied]**: headless (`{headless_mode}` is true), unless the ratify check printed `same`:

If the file exists:

- If `force` was supplied as a headless argument: log `"headless: force-overwriting existing brief at {path}"` and proceed to §3.
- Otherwise: emit the halt envelope first, `uv run {emitEnvelopeHelper} emit-halt --workflow skf-brief-skill --run-dir "{run_dir}" --target stderr --halt-reason overwrite-cancelled`, then HALT (exit code 5).

If the file does not exist, proceed normally.

### 3. Write the Brief

**Derive run** (any run but a ratify run): assemble the brief context as a **flat** JSON object: every approved value is a top-level key, scope is split across the `scope_*` keys instead of nested, and every optional field is passed as `null` when not set rather than conditionally omitted:

```json
{
  "name":             "{approved skill name}",
  "target_version":   "{target_version from step 01, or null}",
  "detected_version": "{auto-detected version from step 02, or null}",
  "source_type":      "{source or docs-only}",
  "source_repo":      "{approved source repo or doc site URL}",
  "language":         "{approved language}",
  "description":      "{approved description}",
  "forge_tier":       "{Quick|Forge|Forge+|Deep}",
  "created":          "{current ISO date YYYY-MM-DD}",
  "created_by":       "{author_name}",
  "scope_type":       "{approved scope type}",
  "scope_include":    ["{approved include patterns}"],
  "scope_exclude":    ["{approved exclude patterns}"],
  "scope_notes":      "{approved scope notes or empty string}",
  "scope_rationale":  null | {"recommended":"...","chosen":"...","accepted_recommendation":true|false,"heuristic":"...","reason":"...","recorded":"YYYY-MM-DD"},
  "scope_tier_a_include": null | ["{tier-A authoring-surface patterns, from step 3's references/tier-a-surface.md}"],
  "scope_registry_path":  null | "{a component library's registry file; this key and the next two from step 3's component-library flow or its headless default}",
  "scope_ui_variants":    null | [{"name": "...", "package": "..."}],
  "scope_demo_patterns":  null | ["{demo globs}"],
  "scope_amendments":     null | [{"...": "each entry of the existing_amendments §2b bound, verbatim"}],
  "doc_urls":         null | [{"url": "...", "label": "...", "source": "{optional: language-registry|readme-detection|homepage|pages-api|docs-folder}"}],
  "scripts_intent":   null | "{detect|none|free-text}",
  "assets_intent":    null | "{detect|none|free-text}",
  "source_authority": null | "{official|community|internal}",
  "target_ref":       null | "{the explicit git ref of step 1's /tree/<ref>/ URL}"
}
```

Stage it in the run folder, then run the writer on the file with the `--from-flat` flag:

```bash
cat > "{run_dir}/brief-context.json" <<'SKF_JSON'
<the brief context above, as one JSON object>
SKF_JSON
uv run {writeSkillBriefHelper} write --target "{resolved-target-path}" --held-amendments-only --from-flat < "{run_dir}/brief-context.json" > "{run_dir}/brief-write.json"
```

Pass every key, `null` when unset: the writer decides what reaches the YAML.

**An address with a login.** The brief is a file of the project, so the writer takes the login out of `source_repo`. When that address names a remote repository and holds a login before its host, first let Skill Forge's own clone of it on this machine keep that login, since Create Skill reads the repository later. Once the context is staged and before the writer runs, use `{sourceTreeHelper}` (SKF's `skf-source-tree.py` helper under the module root), then remove the tree it read, whose path is the `tree` it prints:

```bash
uv run {sourceTreeHelper} resolve --brief "{run_dir}/brief-context.json" --update-clone --timeout 100
uv run {sourceTreeHelper} close --tree "{tree}"
```

On a ratify run (below) the address stands in `{ratify_source_path}`: name that file after `--brief`. Tell the user each entry of `warnings`, and go on whatever they print: without that clone, git's own credential helper has to know the login by then.

**Ratify run (`ratify_mode: true`):** write from the brief step 1 ratified, `{ratify_source_path}`, so nothing it holds is retyped. The writer keeps every field of that brief that it renders and the patch below does not name, such as its version, which step 2 never re-derives on a ratify run (an [R] pass analyzes the brief's ref but keeps the hydrated version), its git refs and its `scope.amendments` log, except a leading `v` of the version (`v2.0.3`, a tag pin's in a brief written before SKF 14.0), which it drops from `version` and `target_version` with a warning. Step 4 or a step 3 `[R]` pass can change `name`, `description`, `language`, `scripts_intent`, `assets_intent`, `doc_urls` and the `scope` fields `type`, `include`, `exclude`, `notes`, `rationale`, `tier_a_include`, `registry_path`, `ui_variants` and `demo_patterns`. The patch names only the ones that changed: compare each with the value step 1 hydrated, and leave out every field that still holds it, free text such as `description` and `scope.notes` included, so the writer keeps the brief's own text. Write a changed field as its new value in JSON, a scope field inside one `scope` object, and a field the pass unset as `null`, which removes the key (an `[R]` pass that moved `scope.type` off `component-library` unsets the three component-library fields: `{"scope": {"type": "public-api", "registry_path": null, "ui_variants": null, "demo_patterns": null}}`). Add any other field the user changed at step 4 under its brief key; a changed `version` sets `target_version` too when the brief holds one, because the writer keeps the two equal:

```bash
cat > "{run_dir}/ratify-patch.json" <<'SKF_JSON'
<one JSON object: each changed field under its brief key, the scope fields inside "scope">
SKF_JSON
uv run {writeSkillBriefHelper} write --target "{resolved-target-path}" --held-amendments-only --base-brief "{ratify_source_path}" --patch-file "{run_dir}/ratify-patch.json" > "{run_dir}/brief-write.json"
```

When no field changed, as on a headless ratify run, whose step 4 takes `[C]`, write no patch and leave `--patch-file` out, so the brief is written from its own file alone:

```bash
uv run {writeSkillBriefHelper} write --target "{resolved-target-path}" --held-amendments-only --base-brief "{ratify_source_path}" > "{run_dir}/brief-write.json"
```

`--held-amendments-only` drops a `scope.amendments` entry whose change the patched scope no longer holds, as on the derive route.

Either way, on success the writer prints `{status, brief_path, version, bytes, warnings}`, which the call saves in `{run_dir}/brief-write.json`.

**On script failure (non-zero exit):**
- Exit 1 (validation/invariant): The error JSON on stderr names the offending field. This indicates a context-assembly bug, not a user error: surface the message to the user, log it, then HALT.
  - Interactive: **HALT** (display the error JSON's `message` field).
  - Headless: emit the halt envelope first, `uv run {emitEnvelopeHelper} emit-halt --workflow skf-brief-skill --run-dir "{run_dir}" --target stderr --halt-reason input-invalid`, then HALT (exit code 2).
- Exit 2 (I/O failure): The atomic write failed (target unwritable, disk full, etc.). On a ratify run it can also mean the brief at `{ratify_source_path}` could not be read: show the error JSON's `message` field.
  - Interactive: **HALT** ("**Error:** Failed to write skill-brief.yaml. Check that the directory is writable and try again.")
  - Headless: emit the halt envelope first, `uv run {emitEnvelopeHelper} emit-halt --workflow skf-brief-skill --run-dir "{run_dir}" --target stderr --halt-reason write-failed`, then HALT (exit code 4).

**On success:** capture `brief_path` and `version` from the response envelope in `{run_dir}/brief-write.json` (§4b, §6 and §6b need them), and record its `warnings[]` with `uv run {emitEnvelopeHelper} record --run-dir "{run_dir}" --warnings-file "{run_dir}/brief-write.json"`.

**Draft cleanup.** After a successful write, remove `{forge_data_folder}/{skill-name}/.brief-draft.json` if it exists (`rm -f`, silent on absent), and `{forge_data_folder}/{draft_name}/.brief-draft.json` too when `{draft_name}` is set and differs from `{skill-name}`: a rename whose draft write failed left it there. The draft was the checkpoint step 1 §8, step 3 §5c and step 4 §4 wrote for the in-flight workflow window; once the brief is written it is no longer meaningful. In headless mode this rm is a no-op (drafts are only written interactively).

### 3b. QMD Collection Registration (Deep Tier Only)

**IF forge tier is Deep AND QMD tool is available:** load `{qmdRegistrationFile}` and follow the procedure there to index the brief into a QMD collection and update the forge-tier registry. A QMD problem never fails the run, and the procedure records each warning it raises, which is why this runs before §4b builds the envelope.

**IF forge tier is NOT Deep OR QMD is not available:** skip this section silently: do not load `{qmdRegistrationFile}`. No messaging.

### 4b. Result Envelope (Headless)

**On-complete disclosure.** When `{onCompleteCommand}` is non-empty, name it among the run's warnings before the emitter runs, as {project-root}/_bmad/skf/scripts/shared/references/on-complete-disclosure.md section 1 says, so the line and the result file say a hook is set.

When `{headless_mode}` is true, build the run's `SKF_BRIEF_RESULT_JSON` line now, after the write (§3) and the QMD registration (§3b), so the run sink holds every warning the run raised, which the emitter folds in. `{emitEnvelopeHelper}` was resolved at SKILL.md On Activation step 4, and `references/invocation-contract.md` defines each field. Bind `{result_envelope_line}` to the line it prints, and do not display it here: the shared health check displays it verbatim as the run's last line, the final message a `claude -p` caller reads:

```bash
uv run {emitEnvelopeHelper} emit --workflow skf-brief-skill --run-dir "{run_dir}" <<'SKF_BRIEF_RESULT'
{"status":"success","brief_path":"<brief_path from §3>","skill_name":"<name>","version":"<version from §3>","language":"<language>","scope_type":"<scope.type>","halt_reason":null,"mode":null}
SKF_BRIEF_RESULT
```

The helper derives `exit_code`, checks the line against the envelope schema and prints it on stdout. If `{emitEnvelopeHelper}` is missing, or the helper exits non-zero or prints no line, leave `{result_envelope_line}` empty and display its error: the brief is already written, so the run goes on.

A HALT in this step, or in steps 1 to 3, does not use this section: it runs the `emit-halt` command written where it stops, which reads the run's halt state for the mode and the skill name.

When `{headless_mode}` is false, skip this section silently: no envelope is emitted.

### 6. Display Success Summary

When `{headless_mode}` is true, skip this section: the envelope §4b bound is the run's result.

"**Skill brief written successfully.**

---

**File:** `{brief_path from §3 response}`
**Skill:** {name}
**Language:** {language}
**Scope:** {scope type}
**Forge Tier:** {forge tier}

---

## Next Steps

Your skill brief is ready. To compile the actual skill from this brief, run:

**create-skill**: Reads your skill-brief.yaml and compiles a complete SKILL.md with AST-backed analysis.

After compilation, you can:
- **test-skill**: Validate the compiled skill
- **export-skill**: Package the skill for distribution"

### 6b. On-Complete Hook (pipeline integration)

If `{onCompleteCommand}` is non-empty (resolved at SKILL.md On Activation §3 from `workflow.on_complete`), invoke it now from `{project-root}`, after the brief has been written (§3) and, in a headless run, the result envelope built and bound to `{result_envelope_line}` (§4b):

```bash
{onCompleteCommand} --result-path="{brief_path}"
```

where `{brief_path}` is the absolute path captured from the §3 response envelope (the freshly written `skill-brief.yaml`, the stable artifact a downstream consumer chains from). If §3 could not write the brief, the run halted there, so the hook never names a missing file.

- **Never fail the workflow on hook errors:** the hook is for pipeline integration (chaining into create-skill, Slack, dashboards, CI), not for gating brief production. On a non-zero exit or a process error, display one line, `on_complete hook failed (exit {code})`, with nothing the hook printed, and continue. A headless run bound its envelope at §4b, so the envelope does not carry this line.
- On success, add nothing: the hook's own output is its report.

**Say that it ran.** Once the hook has run, display the line {project-root}/_bmad/skf/scripts/shared/references/on-complete-disclosure.md section 2 gives.

When `{onCompleteCommand}` is empty (bundled default), skip this section entirely: no hook is invoked.

### 7. Chain to Health Check

Once the brief file has been written (and, outside headless mode, the success summary displayed), remove the run folder step 0 §1 created, with what the run staged in it (the guard keeps the command to that folder):

```bash
case "{run_dir}" in "{project-root}/_bmad-output/.skf-run/skf-brief-skill-"*) rm -rf "{run_dir}" ;; esac
```

Then load, read the full file, and execute `{nextStepFile}`.
