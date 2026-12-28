---
nextStepFile: 'structural-diff.md'
extractionPatternsData: 'shared/references/extraction-patterns.md'
tierDegradationRulesData: 'shared/references/tier-degradation-rules.md'
outputFile: '{forge_version}/drift-report-{timestamp}.md'
auditDataFolder: '{forge_version}/.skf-audit/{timestamp}'
extractPublicApiHelper: '{project-root}/_bmad/skf/scripts/skf-extract-public-api.py'
extractionSnapshotHelper: '{project-root}/_bmad/skf/scripts/skf-extraction-snapshot.py'
sourceTreeHelper: '{project-root}/_bmad/skf/scripts/skf-source-tree.py'
---

# Step 2: Re-Index Source

## STEP GOAL:

Re-scan the source code using the current forge tier tools to build a fresh extraction snapshot. This snapshot will be compared against the original provenance map in Step 03 to detect structural drift.

## Rules

- Focus only on extracting current source state; do not compare yet (that's Step 03)
- Extract every file in the bounded scan list: a file skipped here makes step 3 flag its exports as false "removed" drift. The snapshot helper gives each file a status and says whether the snapshot is complete (§3), so never judge completeness by eye
- At Forge, Forge+ and Deep the recipe runner extracts; read by eye only what it leaves (§3), using subprocess Pattern 2 (per-file deep analysis) when available to read those files; if unavailable, read them in the main thread file by file
- `{scope_type}` is the `scope_type` value step 1 §6 wrote into {outputFile}'s frontmatter: read it there, not from memory, so a compacted session still passes a public-api skill's `--scope-type public-api`

## MANDATORY SEQUENCE

**Halt envelope.** Every HALT in this step names its exit code, `halt_reason` and phase. When `{source_tree}` is set (the [C] of `upstream-checkout.md`), first run `uv run {sourceTreeHelper} close --tree "{source_tree}"` from `{project-root}`, with `{sourceTreeHelper}` read from the frontmatter when it is not bound, and go on whatever it prints. In headless mode, stage `{run_dir}/halt.json` as `{"phase": "<phase>", "reason": "<the halt message>", "halt_reason": "<halt_reason>", "skill_name": "{skill_name}", "report_path": "{outputFile}"}`, adding `"path"` when the halt names one, then run:

```bash
uv run {emitEnvelopeHelper} emit-halt --workflow skf-audit-skill --run-dir "{run_dir}" --target stderr < "{run_dir}/halt.json"
```

Display the line it prints, then stop with the halt's exit code. If the emitter exits non-zero or prints no line, display the halt message alone. An interactive HALT displays its message and emits nothing.

### 1. Determine Extraction Strategy

Label every export by the tool that produced it, never by the tier: T1 with `extraction_method: ast-grep` for an ast-grep match; T1-low with `extraction_method: source-read` and `ast_node_type: null` for one read by eye.

- **Quick:** no runner runs: §3 reads every file by text pattern, from `{source_root}`.
- **Forge:** one recipe-runner call (§3) over the bounded scan list (§2) extracts, as the **AST Extraction Protocol** in `{extractionPatternsData}` says: read that file from its `## AST Extraction Protocol` heading up to its `## Running the Recipes Without the Runner` heading. While it can run, never run the recipes one at a time, batch them, or merge and dedupe their matches by hand.
- **Forge+:** as Forge; ccc rename detection runs in step 3 (`structural-diff.md` §1b).
- **Deep:** as Forge; step 4 (semantic diff) queries QMD, not this step.

**Tier degradation:** a file ast-grep cannot parse is read by eye alone, and the runner's exports in other files stay T1; with no ast-grep, every export is T1-low. Silent degradation is forbidden: the snapshot names each file's status, and the run names each file read after an ast-grep failure, and why (§3, §4).

**Tool resolution:** `gh_bridge` → direct file I/O under `{source_root}`, never the GitHub API: the audit compares the skill with that folder, and GitHub would answer with its default branch. `ast_bridge`, only when the runner cannot run (the protocol's **When the Runner Cannot Run**): the ast-grep MCP tool `find_code_by_rule` with a recipe and `output_format="json"`, or the protocol's CLI streaming template (`ast-grep scan -r {recipe_file} --json=stream`); `find_code` only as the fallback of Known Limitation #4. See `knowledge/tool-resolution.md`.

### 2. Build Bounded Scan List

Scan only the files the provenance map lists, never new ones: a file the brief excluded (fixtures, vendored or generated code) would read as added drift, and new files are update-skill's to find.

1. The **bounded scan list** is `{bounded_scan_files}`, the union of `entries[].source_file` and `file_entries[].source_file` that step 1 §4's `skf-load-provenance.py normalize` call returned. Do **not** re-walk the provenance map to rebuild it. Use `{extractionSnapshotHelper}` (SKF's `skf-extraction-snapshot.py` helper under the module root) (if it is missing, HALT with **exit 3**, `halt_reason: "helper-missing"`, phase `re-index:scan-list`) and write the list where the runner reads it, from `{project-root}`:

   ```bash
   mkdir -p "{auditDataFolder}"
   uv run {extractionSnapshotHelper} scan-list "{provenanceMap}" -o "{auditDataFolder}/scan-files.json"
   ```

   It writes the same list as a JSON list of paths, the form the runner's `--files-from` reads: never retype it. If the folder or the file cannot be written (`status: "error"`), HALT with **exit 4**, `halt_reason: "write-failed"`, phase `re-index:scan-list`, `"path": "{auditDataFolder}"`.
2. Report:

   "**Bounded scan:** {count} files from provenance map ({provenance_age_from})."

### 3. Extract Current Exports

**1. The recipe runner** (Forge, Forge+ and Deep). Use `{extractPublicApiHelper}` (SKF's `skf-extract-public-api.py` helper under the module root) and, from `{project-root}`, remove the JSON an earlier run left and run the runner over the scan list, so that a JSON at `-o` after the call is this call's:

```bash
rm -f "{auditDataFolder}/extraction.json"
uv run {extractPublicApiHelper} --mode full \
    --source-root "{source_root}" \
    --files-from "{auditDataFolder}/scan-files.json" \
    --head-cap 0 \
    [--scope-type public-api] \
    [--timeout "{runner_timeout}"] \
    -o "{auditDataFolder}/extraction.json"
```

The runner stops its ast-grep runs after 540 seconds and still writes its JSON (status `incomplete`), so give the command your shell tool's longest timeout; when that is under 10 minutes, pass `--timeout` as `{runner_timeout}`, a little under it (`100` under a two-minute limit). Pass `--scope-type public-api` only when `{scope_type}` (step 1 §3) is `public-api`, and never pass the brief (`--brief`): its globs would leave out files on the scan list, which step 3 would then report removed. Never open the JSON: item 2's helper reads it and prints what this step acts on, its `status` included (never the exit code). At Quick tier no runner runs.

**2. Build the snapshot.** Use `{extractionSnapshotHelper}` (SKF's `skf-extraction-snapshot.py` helper under the module root) (if it is missing, HALT with **exit 3**, `halt_reason: "helper-missing"`, phase `re-index:snapshot`) and, from `{project-root}`, run:

```bash
uv run {extractionSnapshotHelper} build \
    --source-root "{source_root}" \
    --source-path "{source_path}" \
    --project-root "{project-root}" \
    --tier "{tier}" \
    --date "{timestamp}" \
    --provenance-map "{provenanceMap}" \
    [--extraction "{auditDataFolder}/extraction.json"] \
    [--details "{auditDataFolder}/export-details-{n}.json"]... \
    [--scope-type public-api] \
    -o "{forge_version}/extraction-snapshot.json"
```

Pass `--extraction` when the runner wrote its JSON, `--scope-type public-api` when `{scope_type}` is `public-api` (at Quick tier too, where no runner runs), and one `--details` for each file item 3 wrote (none on the first build). The helper merges the runner's exports with the ones read by eye, gives every file on the list one status (`extracted`, `read-by-eye`, `hash-tracked` for a script, asset or doc only `file_entries[]` names, which step 3 compares by content hash, `use-checked` for a file of a code-mode stack's project that only uses of its libraries cite, `missing`, `parse-failed` or `unread`) and prints one line. Act on its fields:

- **`runner_status` is `incomplete`** on the first build (an ast-grep run failed, or the time limit ran out): run item 1 once more, then this command again.
- **`runner_status` is `no-ast-grep`, or null at Forge tier and above** (no JSON at `-o` after the call, or the runner is missing): the runner cannot run. Read the rest of `{extractionPatternsData}`, from its `## Running the Recipes Without the Runner` heading. Follow **When the Runner Cannot Run** in `{extractionPatternsData}` over the files in `to_read`, with this audit's parameters in place of create-skill's: the files in scope are those `to_read` lists, and their count is the Decision Tree's input (not create-skill's step 3 count). Keep every match, in every directory batch and every retry: pass `find_code_by_rule` a `max_results` that no recipe can reach (100000), and a Known Limitation #4 `find_code` retry the same, and drop the `| head -{HEAD_CAP}` from the CLI streaming template, in each batch, since a match past a cap reads as a removed export in step 3. When no ast-grep can run the recipes either, follow `{tierDegradationRulesData}` (AST Tool Unavailable, Per-File AST Failure) for the fallback and the user notification. Record each export as item 3 does, T1 with `ast-grep` for one the recipes match and, as its `ast_node_type`, the `kind` its recipe declares in `{extractionPatternsData}` (ast-grep's output does not report it). When item 1's call left no JSON and a stderr line that holds `error:` (an input error, such as a source root it cannot find, or a failure it did not foresee), show that section's **Recipe runner failed** warning with item 3's **AST fallback** warnings, and record `recipe_runner_failed: {that line}` for the envelope: write the text to `{run_dir}/warning.txt` with a file write (the line can hold quotes), then, from `{project-root}`, run `uv run {emitEnvelopeHelper} record --run-dir "{run_dir}" --warning "$(cat "{run_dir}/warning.txt")"`.
- **`to_read`, `extraction_gaps` or `unchecked` is not empty**, or a file uses the forms the recipes leave out: item 3 reads them, then run this command again with its details. When `complete` is still false, the files `to_read` lists could not be read: HALT with **exit 3**, `halt_reason: "source-unreadable"`, phase `re-index:snapshot`, naming them. Step 3 never reads an incomplete snapshot. Item 3 reads the gaps once: when `complete` is true and `extraction_gaps` still lists a name after that read (one the reader could not place), go on to §4 without reading again, with one warning for each. For a gap whose `entry` is null, a provenance map entry: "**Extraction gap:** {name} ({file}:{line}) was not found by eye; step 3 reports it as removed." For a gap with an `entry`: "**Extraction gap:** {entry} exports {name}, which neither a recipe nor the read by eye found{ in {file}, when the gap names one}; step 3 reports it as removed only when the provenance map holds it, and otherwise this audit does not cover it." An `unchecked` entry that read did not find is gone: step 3 reports it as removed, and the `warnings` of the last build name it. In a code-mode stack, one that nothing shows to be a definition is not checked instead: step 3 lists it under Records Not Checked.
- **`warnings` is not empty** on the build that goes on to §4: display each as "**Snapshot warning:** {warning}" and record it for the envelope: write `snapshot_warning: {warning}` to `{run_dir}/warning.txt` with a file write (the text can hold quotes), then, from `{project-root}`, run `uv run {emitEnvelopeHelper} record --run-dir "{run_dir}" --warning "$(cat "{run_dir}/warning.txt")"`. They name what this snapshot leaves out, what step 3 may report removed though no rule could check it and, for a code-mode stack, each record that could not be checked.
- **`public_surface.problem` is not null** on the build that goes on to §4 (with `--scope-type public-api`, the public-surface rule could read no surface: no runner JSON, as at Quick tier, a runner that could not run, an incomplete run, one with errors, or an entry point item the runner could not trace that hides which names a module passes on, such as a star import; one that names one name blocks nothing): warn "**Public surface not applied:** {problem}; step 3 reports every export the provenance map does not hold as added." and record `public_surface_not_applied: {problem}` for the envelope, once: write the text to `{run_dir}/warning.txt` with a file write (the problem can hold quotes), then, from `{project-root}`, run `uv run {emitEnvelopeHelper} record --run-dir "{run_dir}" --warning "$(cat "{run_dir}/warning.txt")"`.
- **`complete` is true** and nothing is left to read: go on to §4.
- **`status: "error"`:** an `error` that starts `cannot write` is a failed write: HALT with **exit 4**, `halt_reason: "write-failed"`, phase `re-index:snapshot`, `"path": "{forge_version}/extraction-snapshot.json"`. An `error` that starts `cannot load` (a helper this build loads beside it is missing) HALTs with **exit 3**, `halt_reason: "helper-missing"`, phase `re-index:snapshot`, showing the `error`. Any other names a file this step wrote: fix it and run the command again.
- **The command fails otherwise, or prints no JSON:** HALT with **exit 3**, `halt_reason: "helper-missing"`, phase `re-index:snapshot`, showing the first stderr line.

**3. What the runner leaves.** Read by eye (T1-low, `extraction_method: source-read`, `ast_node_type: null`) only:

- each file in `to_read`: a `parse-failed` one (its `issue`: a syntax error, where a recipe can miss an export; not UTF-8; unreadable), with the warning "**AST fallback:** ast-grep could not parse {file} ({issue}); its exports were read from source: one a recipe had already matched keeps its T1 label, and every other is labeled T1-low.", and an `unread` one (an incomplete run, or no runner: then every file, by text pattern matching at Quick tier);
- each name in `extraction_gaps`, in its `file` at its `line`: a gap with an `entry` is a name that entry point exports and no recipe found; a gap whose `entry` is null is a provenance map entry the runner leaves out (a Python or Rust underscore name such as `__version__`) that its file still declares, a class member such as `App.update` included;
- each name in `unchecked`, in its `file`: a provenance map entry no rule could check, so it has no line. Record it as a gap whose `entry` is null, at the line that declares it, only when the file still declares it. A class member counts when its own class or one it extends declares it, here or in the file that class is imported from (open it; start from the file the map cites for the class when this one does not name it), never when only an unrelated class does: record it at the entry's own recorded file, at the line that declares it or, when another file does, names its class, with the `type` and `signature` of the member's own declaration, wherever it is: only `file` and `line` stay with the entry;
- the forms the recipes leave out (Known Limitation #11 in `{extractionPatternsData}`) in a file that uses them.

For each file to read, launch a subprocess (Pattern 2) that loads it and returns ONLY `{"files": [...], "exports": [...]}`, with no prose and no fences: `files` lists the file when the worker read the whole of it (also when it holds no export), and each export gives `name`, `type`, `signature` (the declaration on one line), `file` (relative to `{source_root}`, with forward slashes), `line` (`$NAME`'s line), `confidence: "T1-low"`, `extraction_method: "source-read"` and `ast_node_type: null`. For a gap whose `entry` is null, record its `name`, `file` and `line`; as `type`, its `export_type` when the declaration at that line still has that kind, else the kind it has now (a `variable` now declared by a `def` is a `function`, which step 3 reports as a changed kind), and when the gap gives no `export_type`, the kind the declaration has; as `signature`, the declaration on one line, and the import line for an alias that renames (`from cognee.api.v1.visualize import visualize_graph as visualize`). Save each worker's JSON as it returned it, as `{auditDataFolder}/export-details-{n}.json` (`{n}` counting from 1), never merged by hand; without subprocesses, read the files in the main thread, one by one, and save one such file. A stack's export needs no library: the snapshot helper gives each one its file's `source_library` from the provenance map (the map `normalize` returns as `source_library_by_file`).

**A code-mode stack's uses.** The map of a code-mode stack cites definitions, in a library's own source, and uses, in files of the project that only import or call the library. The helper tells them apart and checks each use by its name in the cited file: the line's `uses` counts them by state (`still-named`, `gone`, `unchecked`). Never read a `use-checked` file for exports and never add a use to a details file: an export recorded there would read as a definition.

**The public surface.** Every export stays in the snapshot, whatever its `public` mark: dropping one would read as removed.

**The snapshot.** The command writes `{forge_version}/extraction-snapshot.json`, which step 3 (`structural-diff.md`) reads directly: `exports[]` (for a stack, each with its file's `source_library`; for a public-api skill, each with its `public` mark when the surface marks it), `files[]` with each file's status, `files_by_status`, `counts` and `cap_hits` (§4), `variants` (each map entry that is a second name, such as `X_def`, of an export the snapshot holds, which step 3 compares as that export), `same_declarations` (each export that is declared today as it was at the map's commit, for which step 3 takes the map's `const` or `component` and a `function` as one kind), `unsourced` (each map entry that names no source file and that the source at the map's commit proves it did not drop, which step 3 names as the map's to fix), `unseen_names` (each one a line of the source may have given without holding its name, as `export * from 'zod'` does, which step 3 reports as removed), `uses` (for a code-mode stack, each use of a library with its state, the line it is named on now and the reason, which step 3 reports apart from the exports) and `outside_scope` (step 6's Out-of-Scope New Public API table); `skf-extraction-snapshot.py --help` gives the full shape. Record the written path as `{extractionSnapshot}` in workflow context: step 3 passes it to the structural-diff helper.

### 4. Validate Extraction Completeness

Take every value from the snapshot (`files_by_status`, `counts`, `cap_hits`) and the build's line (`ast_fallback_files`), never a recount:

"**Extraction complete.**

| Metric | Value |
|--------|-------|
| Files scanned | {files_scanned}: {extracted} extracted, {read-by-eye} read by eye, {hash-tracked} tracked by hash, {missing} missing{, {use-checked} checked for uses, when the count is there} |
| Exports found | {counts.exports} |
| By type | {each counts.by_type entry as `{type}` ×{count}} |
| Labels | {t1_count} T1 (`ast-grep`), {t1_low_count} T1-low (`source-read`) |
| AST fallback files | {count and names from `ast_fallback_files`, or none; n/a at Quick} |
| Cap hits | {cap_hits, or none} |

**Proceeding to structural comparison...**"

`ast_fallback_files` names the files read by eye after the runner could not parse or read them, not one read again for a gap or a Known Limitation #11 form (`all files (ast-grep unavailable)` when the runner could not run, none at Quick tier).

### 5. Update Report and Auto-Proceed

Update {outputFile} frontmatter: append `'re-index'` to `stepsCompleted` and set `ast_fallback_files` to the last build's `ast_fallback_files`. Once the snapshot helper reports `complete: true`, load, read fully, and execute `{nextStepFile}` (structural diff).
