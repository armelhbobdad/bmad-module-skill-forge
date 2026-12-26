---
nextStepFile: 'extract.md'
cccGitHygieneHelper: '{project-root}/_bmad/skf/scripts/skf-ccc-git-hygiene.py'
mergeCccExclusionsHelper: '{project-root}/_bmad/skf/scripts/skf-merge-ccc-exclusions.py'
emitEnvelopeHelper: '{project-root}/_bmad/skf/scripts/skf-emit-result-envelope.py'
---

# Step 2b: CCC Semantic Discovery

## STEP GOAL:

If tier is Forge+ or Deep AND ccc is available, perform a semantic discovery pass over the source code to identify the most relevant files for the skill being created. Store the ranked results in context: step 3 reads the files it reads one at a time in their order.

For Quick and Forge tiers, or when ccc is unavailable, skip silently and proceed.

## Rules

- Focus only on running ccc semantic search and storing results; do not extract exports
- Do not block the workflow if ccc fails
- Quick and Forge tiers: skip this step entirely and silently

## MANDATORY SEQUENCE

### 1. Check Tier Eligibility

**If tier is Quick or Forge:**

Set `{ccc_discovery: []}` in context. Auto-proceed silently. Display no message. Immediately load, read entire file, then execute `{nextStepFile}`.

**If tier is Forge+ or Deep:**

Check `tools.ccc` from forge-tier.yaml. If `tools.ccc` is false, set `{ccc_discovery: []}` in context and auto-proceed to section 5.

If `tools.ccc` is true, first say where ccc's embedder sends the code, then check the remote source guard **before** proceeding to section 2.

**Embedder, once per run:** ccc embeds the chunks of every file it indexes with the embedder its own `global_settings.yml` names, which can be a hosted API, so say so before ccc runs, as Setup Forge does. Bind `{embedder_file}` ← `{batch_dir}/ccc-embedder.json` under `--batch`, else `{run_dir}/ccc-embedder.json`. When that file does not exist yet, use `{mergeCccExclusionsHelper}` (SKF's `skf-merge-ccc-exclusions.py` helper under the module root) and, from `{project-root}`, run `uv run {mergeCccExclusionsHelper} --embedder --result-to "{embedder_file}"`, then display its `notice` verbatim when it is not null: the Embedder line of Setup Forge's FORGE STATUS. Under `--batch` a later brief finds the file an earlier one wrote and displays nothing. Then, in every mode and for every brief, record the file's warning in this brief's sink with `uv run {emitEnvelopeHelper} record --run-dir "{run_dir}" --warnings-file "{embedder_file}"`: a remote embedder gives the `ccc_embedder_remote: <provider> <model>` warning of Setup Forge's envelope, which the result envelope carries (step 8 does not list it again), and a local one records nothing. If the helper is missing or either command fails, continue: this check never blocks.


**Remote source guard:** If `source_root` is a remote URL (a GitHub repository, which step 3 reads into a private tree), CCC cannot operate yet. Set `{ccc_discovery: []}` and display: "CCC discovery deferred: remote source will be indexed after clone in step 3." Auto-proceed to section 5 (step completion). Step-03 will detect the deferred scenario and run CCC discovery on SKF's workspace clone, once it holds the commit step 3 reads, before AST extraction begins.

If `source_root` is a local path, continue to section 2.

### 2. Check CCC Index State

Read `ccc_index` from forge-tier.yaml and branch on `ccc_index.status`:

- `"fresh"`, `"created"` or `"skipped"`: continue to section 3. Section 4 searches with `--refresh`, which brings the index up to date first, so its age never needs checking here. `"skipped"` belongs here because setup's `--ccc-skip-index` lane still writes `settings.yml` with the SKF exclusions and only defers the indexing cost: the first refresh search builds the index safely, and takes longer.
- `"none"` or `"failed"`: attempt lazy indexing via `ccc_bridge.ensure_index(source_root)`. If indexing succeeds, continue to section 3. If indexing fails, set `{ccc_discovery: []}` and auto-proceed to section 5.
- Any other status, for example a `"stale"` an older SKF recorded: treat it like `"fresh"`.

**Tool resolution for ccc_bridge.ensure_index:** Use `/ccc` skill indexing (Claude Code), ccc MCP server (Cursor), or the CLI: `cd "{source_root}" && ccc init`, and when it exits non-zero with `A parent directory has a project marker` (a local source inside a git checkout or below another ccc project), `cd "{source_root}" && ccc init -f`, the same handling as step 7 §6b. Run `cd "{source_root}" && ccc index` in the foreground with the shell's longest timeout (a call the shell stops at that timeout is indexing that failed), and only once `{source_root}/.cocoindex_code/settings.yml` exists: without it, `ccc index` initializes the enclosing git checkout with ccc's defaults and none of the SKF exclusions, so treat indexing as failed instead. Note: `ccc init` takes no positional arguments: it initializes the index for the current working directory. See `knowledge/tool-resolution.md`. Exception: when `{source_root}` is `{project-root}` and `{project-root}/.cocoindex_code/settings.yml` does not exist, do not run `ccc init` or `ccc index`: `/skf-init-forge` initializes the project index with the SKF exclusions. Set `{ccc_discovery: []}`, note that re-running `/skf-init-forge` enables semantic discovery, and auto-proceed to section 5.

**Keep a lazy index out of git:** after lazy indexing has run any ccc command, whichever tool ran it and whether it succeeded or not, return to `{project-root}`, use `{cccGitHygieneHelper}` (SKF's `skf-ccc-git-hygiene.py` helper under the module root) and run `uv run {cccGitHygieneHelper} nested --dir "{source_root}" --project-root "{project-root}"` before continuing to section 3 or section 5. It is the same check as step 7 §6b: when git does not ignore `{source_root}/.cocoindex_code/`, it writes a `.gitignore` holding `*` inside that folder, and SKF never edits a project's own `.gitignore`. Bind `{ccc_ignore_notice}` ← `notice` and display `{ccc_ignore_notice}` verbatim when it is not null: its remedy command is quoted for paths with spaces. If the helper is missing, or it exits non-zero or prints no JSON, continue: discovery never blocks.

### 3. Construct Semantic Query

Build the discovery query from the brief data. The brief's `scope` is an object (`type`, `include`, `exclude`, `notes`), so the query names two of its parts, never the object itself:

**Primary query:** `"{brief.name} {scope_words}"`

Where:
- `brief.name` is the skill name from the brief
- `{scope_words}` is `scope.type` with its hyphens as spaces (`full-library` gives `full library`), then one term for each `scope.include` pattern, in brief order, each term once: the pattern's last path segment that holds no glob character (`*`, `?`, `[`, `{`), without a leading dot, and without its extension (from its first dot on) only when that segment ends the pattern, as a file name does (`src/tinylib/core/**` gives `core`, `src/tinylib/plugins/*.py` gives `plugins`, `.github/**` gives `github`, `lib/foo.bar/**` gives `foo.bar`, `src/index.d.ts` gives `index`). A pattern with no such segment (`**/*.py`), or one that leaves no text, adds no term.

For example, a brief with `name: tinylib`, `scope.type: specific-modules` and `scope.include: ["src/tinylib/core/**", "src/tinylib/plugins/*.py"]` gives the query `"tinylib specific modules core plugins"`.

**Query length cap:** Truncate to 80 characters if longer, since ccc semantic search is sensitive to overly long queries. When truncating, keep the full skill name and drop include terms from the end until the query fits; when the name and the scope type words alone are longer than 80 characters, drop the scope type words too. Never cut the name or a word. If the include terms total under 10 characters (no term counts as 0), append words from `brief.description` while the query stays within 80 characters.

### 4. Execute CCC Semantic Search

Run `ccc_bridge.search(query, source_root, top_k=20)`:

**Tool resolution for ccc_bridge.search:** Use `/ccc` skill search (Claude Code), ccc MCP server (Cursor), or the CLI command below. Note: `ccc search` operates on the index in the current working directory: there is no flag to specify a project directory. See `knowledge/tool-resolution.md`.

**Setup's index (every section 2 status except `"none"` and `"failed"`):** write the query to `{run_dir}/ccc-query.txt` with a file write, never `echo`, and search with `cd "{source_root}" && ccc search --refresh --limit 20 "$(cat "{run_dir}/ccc-query.txt")"` (the `/ccc` skill or the CLI), with an extended timeout, because the refresh pass runs before the search. The ccc MCP search tool refreshes by default: leave its `refresh_index` set to true. No status says that the index still matches the source (after `"skipped"` there may be no index yet). If the refresh search fails or times out, run the plain `cd "{source_root}" && ccc search --limit 20 "$(cat "{run_dir}/ccc-query.txt")"` once, with the same timeout, before treating the search as failed. After lazy indexing in section 2, the plain search is enough.

**If search succeeds:**

Store results as `{ccc_discovery: [{file, score, snippet}]}` in context.

Display brief discovery summary:

"**CCC semantic discovery: {N} relevant regions identified across {M} unique files.**"

Where:
- `{N}` is the total result count
- `{M}` is the count of unique file paths in results

**If search fails (any error):**

Set `{ccc_discovery: []}` in context.

Display: "CCC discovery unavailable: proceeding with standard extraction."

Do not halt. This is not an error.

**If search returns empty results:**

Set `{ccc_discovery: []}` in context.

No message needed: empty results are normal for small or highly focused libraries.

### 5. Auto-Proceed

No user interaction. Load `{nextStepFile}`, read it fully, then execute it. CCC failures degrade and proceed; they never halt.

