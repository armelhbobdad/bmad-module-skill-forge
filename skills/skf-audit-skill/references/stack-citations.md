---
nextStepFile: 'severity-classify.md'
outputFile: '{forge_version}/drift-report-{timestamp}.md'
auditDataFolder: '{forge_version}/.skf-audit/{timestamp}'
stackCitationsHelper: '{project-root}/_bmad/skf/scripts/skf-stack-citations.py'
renderDriftTablesScript: 'scripts/render-drift-tables.py'
---

# Step 1d: Stack Citations

## STEP GOAL:

Audit a stack built from this project in place of steps 2 to 4: check whether the project still holds the lines the stack cites and still uses the major versions of its libraries, save the comparison for step 5, and write the Structural Drift section. Such a stack mostly cites the lines where the project uses a library, so a diff of definitions would read nearly every record as removed.

## Rules

- Run only for a stack built from this project (`{code_mode_stack}`, step 1 §4): every other skill runs steps 2 to 4, step 1c or step 5a
- `{code_mode_stack}` is the `code_mode_stack` value step 1 §6 wrote into {outputFile}'s frontmatter: read it there, not from memory, so a compacted session still takes this route
- Never say that a library's export was added, removed or changed: this step compares the text of the project's own lines and the versions its manifests and lock files give, nothing else
- Do not classify severity (step 5) or suggest remediation (step 6)

## MANDATORY SEQUENCE

**Halt envelope.** Every HALT in this step names its exit code, `halt_reason` and phase. In headless mode, stage `{run_dir}/halt.json` as `{"phase": "<phase>", "reason": "<the halt message>", "halt_reason": "<halt_reason>", "skill_name": "{skill_name}", "report_path": "{outputFile}"}`, adding `"path"` when the halt names one, then run:

```bash
uv run {emitEnvelopeHelper} emit-halt --workflow skf-audit-skill --run-dir "{run_dir}" --target stderr < "{run_dir}/halt.json"
```

Display the line it prints, then stop with the halt's exit code. If the emitter exits non-zero or prints no line, display the halt message alone. An interactive HALT displays its message and emits nothing.

### 1. Compare the Cited Lines and the Library Versions

`{stackCitationsHelper}` is SKF's `skf-stack-citations.py` helper under the module root (step 1 §4 checked that one exists). From `{project-root}`, run:

```bash
mkdir -p "{auditDataFolder}"
uv run {stackCitationsHelper} compare "{provenanceMap}" --project-root "{project-root}" -o "{auditDataFolder}/stack-citations.json"
```

It compares each cited line with the hash Create Stack Skill recorded of it (`--help` states the rules) and gives each record one `status`: `missing` (its file named the export when the stack was built, and today does not or is gone: step 5 grades it MEDIUM), or `changed`, `not_compared` or `same` (no finding). It gives each library a status the same way: `moved` (the project uses another major version of it than when the stack was built: step 5 grades it MEDIUM), or `not_compared`, `changed` or `same` (no finding). A library that cannot be compared never stops the run. A stack built before those hashes were recorded never reaches this step: step 1 §3 stops it (`no-baseline`).

When it does not exit 0, act on the JSON it printed:

- **Exit 1 with an `error` that starts `the project root`:** the command was run without the project root. Fill `{project-root}` in and run it again.
- **Exit 1 with an `error` that starts `Cannot write output`:** HALT with **exit 4**, `halt_reason: "write-failed"`, phase `stack-citations:save`, `"path": "{auditDataFolder}/stack-citations.json"`.
- **Exit 1 with any other `error`:** HALT with **exit 3**, `halt_reason: "provenance-invalid"`, phase `stack-citations:compare`, `"path": "{provenanceMap}"`, showing the `error`.
- **Any other exit, or no JSON:** the helper crashed or could not run. HALT with **exit 3**, `halt_reason: "helper-missing"`, phase `stack-citations:compare`, showing its first stderr line.

**Once the comparison is saved,** read `compared` and `warnings` from the line the command printed:

- **`compared` is 0:** no cited line could be compared, and a CLEAN score would vouch for lines nobody read. HALT with **exit 3**, `halt_reason: "source-unreadable"`, phase `stack-citations:compare`, `"path": "{provenanceMap}"`: "**No line `{skill_name}` cites could be compared.** {each item of `not_compared`: a file with the reason}. {advice}" `{advice}` is "Build the stack again with `[SS] Create Stack Skill`.", since for most reasons no later audit reads more. Only when an item says `there is no text to compare with today` or names a folder that package managers fill, it is "Run the audit again once those files can be read{; when an item names a folder that package managers fill, install the project's dependencies first}, or build the stack again with `[SS] Create Stack Skill`." When `stats.libraries` counts a `moved` library, add: "Another major version than when the stack was built: {the `why` of each library with `status` `moved` in the saved file}."
- **Otherwise,** record each item of `warnings`, so the envelope shows the lines and the library versions the score leaves out: write it to `{run_dir}/warning.txt` with a file write, never `echo` (it can name a folder of the project), then run `uv run {emitEnvelopeHelper} record --run-dir "{run_dir}" --warning "$(cat "{run_dir}/warning.txt")"`, one item after the other. An empty list needs no call.

### 2. Compile the Structural Drift Section

Render the tables from the saved file, never by hand. `{renderDriftTablesScript}` resolves relative to the skill root; from `{project-root}`, run:

```bash
uv run {renderDriftTablesScript} citations "{auditDataFolder}/stack-citations.json"
```

Append to {outputFile}:

```markdown
## Structural Drift

**Comparison:** the lines of this project the stack cites and the versions of its libraries, now vs when the stack was built
**Method:** text comparison by hash, and the versions the project's manifests and lock files give, the same at any tier

{what the command printed, unchanged}

## Semantic Drift

**Status:** Skipped: a code-mode stack is audited by the lines it cites and the versions of its libraries
```

When the command exits non-zero, its JSON `error`, else its first stderr line, says what it could not read: write `Stack citations not rendered: {error}` in place of its output and go on, since step 5 classifies the saved comparison, not these tables.

### 3. Update Report and Auto-Proceed

Update {outputFile} frontmatter: append `'stack-citations'` to `stepsCompleted`. Once both sections have been appended, load, read fully, and execute `{nextStepFile}` (severity classification).
