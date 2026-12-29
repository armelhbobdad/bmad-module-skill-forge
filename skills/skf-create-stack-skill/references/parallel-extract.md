---
nextStepFile: 'detect-integrations.md'
renderStackMetadataHelper: '{project-root}/_bmad/skf/scripts/skf-render-stack-metadata.py'
emitEnvelopeHelper: '{project-root}/_bmad/skf/scripts/skf-emit-result-envelope.py'
bundleFile: '{run_dir}/extraction-bundle.json'
exportRecordsFile: '{run_dir}/export-records.json'
importCountsFile: '{run_dir}/import-counts.json'
stackCitationsHelper: '{project-root}/_bmad/skf/scripts/skf-stack-citations.py'
libraryVersionsFile: '{run_dir}/library-versions.json'
---

# Step 4: Parallel Library Extraction

## STEP GOAL:

For each confirmed dependency, extract key exports, usage patterns, and API surface documentation using tier-dependent tools in parallel.

## Rules

- Extract per-library using subprocess Pattern 4 (parallel) when available; if unavailable, extract sequentially
- Each subprocess returns structured extraction, not raw file contents
- Label each export by how its definition was read (§1), never by the forge tier: an export whose definition no tool read is `source_reading`
- Do not analyze cross-library integrations (Step 05)

## MANDATORY SEQUENCE

**Halt envelope.** Every HALT in this step names its exit code, `halt_reason` and phase. Stage `{run_dir}/halt.json` as `{"phase": "<phase>", "halt_reason": "<halt_reason>", "reason": "<the halt message, one line>", "skill_name": "{stack_name}", "mode": "code", "stack_libraries": ["<confirmed library>", ...]}`, then run:

```bash
uv run {emitEnvelopeHelper} emit-halt --workflow skf-create-stack-skill --run-dir "{run_dir}" --target stderr < "{run_dir}/halt.json"
```

Display the line it prints, then stop with the halt's exit code (`references/invocation-contract.md` lists every halt). If `{emitEnvelopeHelper}` is not bound, read it from the frontmatter; if it is missing, or the emitter exits non-zero or prints no line, display the halt message alone.

**Warnings.** Each `workflow_warnings[]` entry this step appends is recorded at once: write its `[{step}/{severity}] {code}: {message}` line to `{run_dir}/warning.txt` with a file write, never an `echo` (a message can quote backticks or `$( )`, which a shell runs), then run `uv run {emitEnvelopeHelper} record --run-dir "{run_dir}" --warning "$(cat "{run_dir}/warning.txt")"`, reading `{emitEnvelopeHelper}` from the frontmatter if it is not bound.

**Extraction bundle.** What this step extracts goes to `{bundleFile}`, so no later step works from memory: step 5 reads each library's tier there and adds the pairs it keeps, step 6 compiles from it, and step 7 writes the reference files, `metadata.json` and the provenance map from it. It is one JSON object, written with the run's other files in `{run_dir}`:

```json
{
  "mode": "code",
  "scope": ["<confirmed library>"],
  "per_library_extractions": [
    {"library": "<name>", "status": "success|partial", "version": "<version>",
     "confidence": "T1|T1-low|T2|T3", "file_count": 0, "files_analyzed": 0,
     "usage_patterns": ["<pattern with file:line>"], "warnings": [], "temporal": {}}
  ],
  "failed": [{"library": "<name>", "reason": "<why>"}],
  "integrations": [],
  "cross_cutting": []
}
```

`scope` is step 3's `confirmed_dependencies`; step 5 fills `integrations` and `cross_cutting`. An entry's `version` is its manifest's text, without the login and the `?...` query of an address (the helpers of steps 6 and 7 cut them too, and write any other text that can hold a login, a key or an absolute path as the version it names, else as none). Each entry also holds `file_count`, the library's step 3 import count, and keeps its record's `temporal` (§2), `{}` below Deep tier, which step 7 writes into the library's reference file; its export records sit beside the bundle in `{exportRecordsFile}` (§3a).

### 1. Prepare Extraction Plan

**Export labels, at every tier:**

- An export an ast-grep rule matched at its definition: `extraction_method: "ast_bridge"`, `confidence: "T1"`, `signature_source: "T1"`.
- An export read by eye, for any reason (Quick tier, ast-grep unavailable, a file ast-grep could not parse, a rule that matched nothing, or a file read instead of running a rule), or known only from the project's imports and calls, even when a rule matched that import or call: `extraction_method: "source_reading"`, `confidence: "T1-low"`, `signature_source: "T1-low"`.

Deep-tier temporal findings are T2 annotations, never export labels.

**If AST tool is unavailable at Forge/Deep tier:**

⚠️ **Warn the user explicitly:** "AST tools are unavailable; extraction will use source reading (T1-low). Run [SF] Setup Forge to detect and configure AST tools, which give T1 to an export matched at its definition."

Degrade to Quick tier extraction, and append a `workflow_warnings[]` entry (`step: "step-04"`, `severity: "warn"`, `code: "ast-degraded"`, `message`: the tier and the reason), which the evidence report lists.

**Per-file AST failure handling:**

If ast-grep fails on an individual file (parse error, unsupported syntax), fall back to source reading for that file only, and log a warning noting which file degraded and why.

**Extraction by tier:** read each library's exports with ast-grep rules at Forge tier and above (`ast_bridge` only for a match at the definition), and with file reads at Quick tier or where a rule fails.

**Deep Tier (adds to Forge):**
- Query existing QMD temporal collections for each library
- Read the `qmd_collections` registry from `{sidecar_path}/forge-tier.yaml`
- For each library in `confirmed_dependencies`, search for a registry entry where `skill_name` matches the library name AND `type` is `"temporal"`
- **If a matching temporal collection exists:**
  - Query `qmd_bridge.search("{library_name} deprecated OR removed OR breaking change")` for deprecation context
  - Query `qmd_bridge.search("{library_name} migration OR upgrade")` for migration patterns
  - Query `qmd_bridge.search("{library_name} version issue OR bug OR workaround")` for version-specific warnings
  - Classify each result as T2-past (historical) or T2-future (planned changes) per `knowledge/confidence-tiers.md`
  - Add each finding to the library record's `temporal` (§2) as a T2 annotation, its label and `[QMD:{collection}:{doc}]` citation in its text
- **If no matching temporal collection found:**
  - Log: "No temporal collection for {library_name}. T2 enrichment skipped."
  - Continue with T1/T1-low extraction only

### 2. Launch Parallel Extraction

**Launch subprocesses in parallel** (max_parallel_generation: 3 to 5 concurrent Agent tool calls in Claude Code, IDE-dependent in Cursor, CPU core count in CLI), one per confirmed library:

Each subprocess reads the files that import its library (its `files[]` in `{importCountsFile}`, step 3's import counts, whose paths are relative to `{project_root}`, as `source_file` is) and returns the library's usage patterns and one record per export the project uses, labeled by how its definition was read (§1); at Deep tier it also runs §1's QMD queries for its library and returns their findings in `temporal`. Such a file holds the library's imports and calls, not its definitions, so a record that cites one is `source_reading`, unless the file is the library's own (in a package of this project, or in a Python copy installed inside it) and the cited line defines the export there. Each returns:

```
{
  library: "name",
  version: "from_manifest",
  exports: [
    {
      export_name: "fn1",
      export_type: "function|class|type|constant",
      params: ["typed param strings"],
      return_type: "type",
      source_file: "path relative to {project_root}",
      source_line: 0,
      extraction_method: "ast_bridge|source_reading",
      confidence: "T1|T1-low",
      signature_source: "T1|T1-low"
    }
  ],
  usage_patterns: ["pattern description with file:line"],
  files_analyzed: count,
  warnings: [],
  temporal: {
    deprecated_exports: ["export_name: reason (T2-past|T2-future) [QMD:collection:doc]"],
    migration_notes: ["note (T2-past|T2-future) [QMD:collection:doc]"],
    version_warnings: ["warning (T2-past|T2-future) [QMD:collection:doc]"],
    t2_annotation_count: count
  }
}
```

`{project_root}` is the project root, `project_root` from step 1, whatever folder `{scan_root}` narrowed steps 2, 3 and 5 to: `source_file` is relative to it, with forward slashes (a library installed outside it, in a global site-packages say, is relative to its install folder, and step 7 warns on it). `source_line` is the export's `def`, `class` or declaration line, not a decorator above it, or, for an export known only from the project, the line that imports or first calls it. The subprocess returns no library tier: §3a sets it.

**If parallel subprocess unavailable:** Process libraries sequentially in main thread. Report progress after each library.

**Per-subprocess budget:** Tell each library's extraction subprocess to stop and return what it has after about 20 tool calls, adding `"extraction budget reached"` to its `warnings` when it stops there, and wait for its completion result or notification (a launch acknowledgement is no response) before §3 stores or fails it; one with none within an hour returned no usable data. A library whose subprocess returned partial data is a `partial-failure`: store that data and continue with the remaining libraries. One whose subprocess returned no usable data is a complete failure (§3): it goes in `failed[]` with an `extraction-failed` warning and counts toward the `all-extractions-failed` halt. Do NOT abort the batch on a single library that reached its budget or failed.

### 3. Handle Extraction Failures

Store each returned extraction as its library's `per_library_extractions[]` entry, and for a partial one append a `workflow_warnings[]` entry (`step: "step-04"`, `severity: "warn"`, `code: "extraction-partial"`, `message`: the library and its warnings, `extraction budget reached` among them when it stopped on its budget). A library with no usable data stays out of the stack: record it in the bundle's `failed[]` and append a `workflow_warnings[]` entry (`step: "step-04"`, `severity: "warn"`, `code: "extraction-failed"`, `message`: the library and the reason).

**If ALL extractions fail:** HALT (exit 2, `halt_reason: "all-extractions-failed"`, phase `parallel-extract:all-failed`, `stack_libraries` the confirmed library names that failed): nothing remains to build a stack from. The run folder stays, as after every halt but a cancel: its `warnings.jsonl` holds the `extraction-failed` entry that says why each library failed.

**Otherwise** write `{bundleFile}`: `mode`, `scope`, one `per_library_extractions[]` entry per library that returned (each export record moves to `{exportRecordsFile}` in §3a, so the entry keeps none) and `failed[]`.

### 3a. Check the Export Labels

Steps 5 to 7 read the labels checked here, from the file this section writes and keeps for the rest of the run.

Write every export record, each with `source_library` set to its library, as `{"entries": [...]}` to `{exportRecordsFile}`. `{renderStackMetadataHelper}` is SKF's `skf-render-stack-metadata.py` helper under the module root. If it is missing, HALT (exit 3, `halt_reason: "helper-missing"`, phase `parallel-extract:library-tiers`) with "**Cannot proceed.** `skf-render-stack-metadata.py` is missing, so no export label can be checked and no library tier set. Ask the bmad skill to run `bmad setup skf` from the project root, then re-run." Otherwise relabel the records:

```bash
uv run {renderStackMetadataHelper} relabel --records "{exportRecordsFile}" --imports "{importCountsFile}" --source-root "{project_root}"
```

Keep its `confidence_distribution` (one count per record, never `metadata.json`'s) as §4's export label counts. When its `relabeled[]` is not empty, append one `workflow_warnings[]` entry (`step: "step-04"`, `severity: "info"`, `code: "export-labels-relabeled"`) naming each relabeled export and its library. When it exits `1` (a violation it could not fix, in its `coherence.violations[]`) or `2` (no JSON: its stderr says why), or prints an `importer_check` (the check of the files that import each library did not run), append a `workflow_warnings[]` entry (`step: "step-04"`, `severity: "warn"`, `code: "label-check-skipped"`, `message`: those violations, its stderr or that value) and go on. With the import counts, it also sets to `source_reading` an ast-grep match in a project file that imports the library, unless the match is the library's definition, in a package of this project or in a Python copy installed inside it.

**Library tiers.** Run the same helper on the checked records, with every library of the bundle's `per_library_extractions[]`, comma-separated:

```bash
uv run {renderStackMetadataHelper} library-tiers --records "{exportRecordsFile}" --libraries='<names>'
```

Set each library's `per_library_extractions[].confidence` in `{bundleFile}` to its `tier`, the helper's one rule for a code-mode library. On exit `2` its stderr names the input it refused, such as a record whose `source_library` is not a stack library: fix the record or the list and run it again. Step 5 takes each integration's tier from these tiers, and step 7 bins each library once by them.

### 4. Display Extraction Summary

Count the libraries at each tier with the `{renderStackMetadataHelper}` §3a resolved, never by hand (on exit `2`, fix the bundle field its stderr names and run it again):

```bash
uv run {renderStackMetadataHelper} metadata --bundle "{bundleFile}"
```

**Library versions.** Once that call has read the bundle, record which version of each library the project uses today. Step 7 copies it into the provenance map, and Audit Skill compares it with the project later. `{stackCitationsHelper}` is SKF's `skf-stack-citations.py` helper under the module root:

```bash
uv run {stackCitationsHelper} versions "{bundleFile}" --scan-root "{scan_root}" --project-root "{project_root}" -o "{libraryVersionsFile}"
```

It reads the project's manifests and lock files, never the versions the subprocesses returned. This never stops the run: on any exit but `0`, append a `workflow_warnings[]` entry (`step: "step-04"`, `severity: "warn"`, `code: "library-versions-not-recorded"`, `message`: its `error`, else its first stderr line, and that an audit of this stack will not compare its library versions) and go on. When `unread_manifests` in the line it prints is not empty, append the same entry with those files as the ones an audit cannot compare. Never write the file by hand.

Report the extraction results from `{bundleFile}`: per library the export count, pattern count, confidence tier, and success/partial status; the overall `{success_count}/{total_count}` extracted; the number of libraries at each tier, the call's `confidence_distribution` (the unit of `metadata.json`'s); and the export label counts §3a kept. At Deep tier, add the T2-enrichment count (`{enriched_count}/{total_count}` libraries with temporal collections available); and if any library lacked a temporal collection, add the tip: run **[CS] Create Skill** at Deep tier for those libraries to generate temporal collections, then re-run **[SS]** for full T2 enrichment. Note any warning count.

### 5. Auto-Proceed to Next Step

Load, read the full file and then execute `{nextStepFile}`.

