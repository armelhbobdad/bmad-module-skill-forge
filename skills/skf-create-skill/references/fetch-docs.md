---
nextStepFile: 'enrich.md'
forgeTierConfig: '{sidecar_path}/forge-tier.yaml'
# If `{forgeTierRwHelper}` is missing, §5b skips the registry change with a warning.
forgeTierRwHelper: '{project-root}/_bmad/skf/scripts/skf-forge-tier-rw.py'
qmdPortfolioSimilarityHelper: '{project-root}/_bmad/skf/scripts/skf-qmd-portfolio-similarity.py'
deriveAssemblyShapeHelper: '{project-root}/_bmad/skf/scripts/skf-derive-assembly-shape.py'
detectDocsHelper: '{project-root}/_bmad/skf/scripts/skf-detect-docs.py'
extractionInventoryHelper: '{project-root}/_bmad/skf/scripts/skf-extraction-inventory.py'
atomicWriteHelper: '{project-root}/_bmad/skf/scripts/skf-atomic-write.py'
clearStagedHelper: '{project-root}/_bmad/skf/scripts/skf-clear-staged.py'
sourceTreeHelper: '{project-root}/_bmad/skf/scripts/skf-source-tree.py'
emitEnvelopeHelper: '{project-root}/_bmad/skf/scripts/skf-emit-result-envelope.py'
---

# Step 3c: Fetch Remote Documentation

## STEP GOAL:

Fetch remote documentation from brief-specified URLs using whatever web fetching capability is available in the agent's environment, extract API information, and add T3-confidence content to the extraction inventory. Tool-agnostic: the agent uses Firecrawl, WebFetch, web-reader, curl, or any available web tool.

## Rules

- No tier gate: runs at any tier when `doc_urls` are present in the brief
- Tool-agnostic: use whatever web fetching capability is available
- Do not halt the workflow if web fetching is unavailable or fails, with one exception: a `docs-only` brief left with nothing to compile halts at §5's zero-content check, before anything is staged. The user may still stop the run at §5's zero-export gate ([R])
- Do not override existing T1, T1-low, or T2 extraction data with T3 content
- Never delete the staging directory of a `docs-only` skill, whose only source corpus is the fetched pages, of a whole-language reference, whose Language Guide step 5 reads from them, or, at Deep tier, of any brief: it is the source path of the `{skill-name}-docs` QMD collection §5b registers
- A HARD HALT, once step 3 §2a has bound `{source_tree}`, first runs `uv run {sourceTreeHelper} close --tree "{source_tree}"` from `{project-root}` and goes on whatever it prints, and emits through `{emitEnvelopeHelper}`, read again from the frontmatter when it is not bound: it stages `{"phase": "<phase>", "halt_reason": "<halt_reason>", "reason": "<the halt message, one line>", "summary": {"halt_reason": "<halt_reason>", "evidence_report": null}}`, plus `"path"` when the HALT names a file or folder, as `{run_dir}/halt.json`, runs `uv run {emitEnvelopeHelper} emit-halt --workflow skf-create-skill --run-dir "{run_dir}" --target stderr < "{run_dir}/halt.json"`, displays the line it prints (the halt message alone when the emitter is missing) and stops with the HALT's exit code. After its envelope, under `--batch` it ends only this brief: return to `references/batch-mode.md` §3, even when the halt reads as the end of the run.

## MANDATORY SEQUENCE

### 1. Check Eligibility

Evaluate the following conditions. **If the condition fails, skip silently to section 7 (auto-proceed) with no output:**

1. **`doc_urls` is present in the brief data:** Check that `doc_urls` contains at least one URL entry from step 1 context. If `doc_urls` is absent or empty, skip silently.

No tier gate: if `doc_urls` are present, this step runs at Quick, Forge, and Deep tiers alike.

**Determine assembly shape (whole-language gate).** Use `{deriveAssemblyShapeHelper}` (SKF's `skf-derive-assembly-shape.py` helper under the module root) and run it on the brief:

```bash
uv run {deriveAssemblyShapeHelper} "{brief_path}"
```

Its `doc_urls` are the URLs the rest of this step reads, displays and cites: each entry as the brief holds it, with a character of a web URL that a shell reads inside quotes percent-encoded (`$` as `%24`), which names the same page. Take each `{url}` below from there, never from the brief, which an older release may have written without that. Each entry gives its address twice, since an older brief can hold a login in it: `{url}` is its `url`, which every fetch and every command below takes, and `{cite_url}` its `cite_url`, the same address without the login, which you show, log and cite. A `{llms-url}` or a `{subpage-url}` that a helper prints for that `{url}` can hold the same login: fetch it as printed, but show, log and cite it without what stands between its `://` and the `@` before its host. When the call exits non-zero, log its error line as a warning and continue at §5's **Zero-content check**: nothing was fetched.

If the result's `assembly_shape` is `whole-language-reference` (the brief carries at least one `doc_urls` entry with `source: language-registry`), set the in-context flag `whole_language_reference: true`. It changes only how §4a handles the registry-sourced corpora: their prose is kept as a **Language Guide** rather than shredded into per-export items.

### 2. Security Notice

Display an informational notice (not a gate: the user already approved these URLs in the brief):

"**Documentation fetch:** The following external URLs will be fetched:
{for each URL: `- {label}: {cite_url}`}

Content fetched from external URLs is classified as **T3** (external, untrusted) and cited as `[EXT:{cite_url}]`."

### 3. Fetch Documentation

**Discover available web fetching capability.** Try tools in any order, using whatever is accessible in the current environment (e.g., Firecrawl scrape, WebFetch, web-reader, MCP fetch, curl, browser tools). If no web fetching capability can be found:

- Log warning: "No web fetching capability available in this environment. Skipping documentation fetch."
- Continue at §5's **Zero-content check**: nothing was fetched.

Bind `{docs_staging}` ← `{project-root}/_bmad-output/{skill-name}-docs`, the folder that holds every page this step fetches. Just before the first page this run fetched is saved, create the folder or empty it of its pages, from `{project-root}`, through `{clearStagedHelper}` (SKF's `skf-clear-staged.py` helper under the module root), which refuses an empty path or one outside `_bmad-output` and removes only the files it names: `uv run {clearStagedHelper} clear --project-root "{project-root}" --matching "{docs_staging}/*.md" --mkdir "{docs_staging}"`. So a corpus an earlier run kept (§5c) is replaced by this run's pages, never mixed with them, and stays as it was when every fetch fails. When it exits non-zero, **HARD HALT** (exit code 4, `write-failed`, phase `fetch-docs`), with `"path"` the folder: "Cannot empty the docs folder `{docs_staging}`: {the helper's `message`, or its first stderr line when it printed no JSON}."

**For each URL in `doc_urls`** (the `{n}`th entry, counting from 1):

- Fetch the content at `{url}` as clean markdown using the discovered web tool.
- **If fetch succeeds:** Store the markdown content with `{cite_url}` as provenance source, and save it as `{docs_staging}/page-{n}.md`.
- **If fetch fails:** Log warning: "Failed to fetch {cite_url}: {reason}. Skipping." Continue with remaining URLs.

**Subpage discovery (root URL detection):**

A documentation root page often holds no API content of its own: Mintlify, Docusaurus, ReadTheDocs and GitBook sites render it on subpages. Use `{detectDocsHelper}` (SKF's `skf-detect-docs.py` helper under the module root) and measure each saved page, from `{project-root}`:

```bash
uv run {detectDocsHelper} page-metrics --url='{url}' "{docs_staging}/page-{n}.md"
```

It prints `discover_subpages`, true when the page is a documentation root with little API content of its own (`uv run {detectDocsHelper} page-metrics --help` gives the test and the counts it prints with it). When it is false, the command exits non-zero, or the helper is missing, keep the page as it is and look for no subpages.

**If `discover_subpages` is true:** look for the subpages, the cheapest source first. `{origin}` is `{url}`'s scheme and host, and `{h}` counts the hosts from 1; run each command from `{project-root}`:

1. **Read robots.txt and list the files to try:** fetch `{origin}/robots.txt` once per host (a later root on the same host keeps that host's `{h}` and reuses the saved file; its first 1 MiB is kept, more than the ladder reads), then run the ladder:

   ```bash
   curl -fsSL --max-time 30 '{origin}/robots.txt' | head -c 1048576 > "{run_dir}/robots-{h}.txt"
   uv run {detectDocsHelper} docs-ladder --root='{url}' "{run_dir}/robots-{h}.txt" > "{run_dir}/docs-ladder-{n}.json"
   ```

   When your fetch tool reports the user agent it sends, add `--user-agent='{agent}'` to this call and to every `filter-urls` call below. The ladder lists in `llms[]` the `llms-full.txt` and `llms.txt` files to try, in `{url}`'s folder first, and in `sitemaps[]` the sitemaps to read, each one robots.txt allows (`uv run {detectDocsHelper} docs-ladder --help` gives the order and the rules). The ladder and `filter-urls` print each URL with a backslash in its http(s) path read as `/`, as browsers and fetch tools read it, and any whitespace, control character, quote, backtick, `$` or other backslash percent-encoded (`$` as `%24`, a space as `%20`), so no URL a crafted robots.txt, llms file or sitemap names can run a command through the quoted lines below, and a page such as `/docs/svelte/$state` is still fetched. A missing robots.txt leaves nothing out, and its rules judge only URLs on `{origin}`. When the ladder exits non-zero, try no llms file and read `{url}/sitemap.xml` in item 3.

2. **Try the llms files:** fetch each URL of `llms[]`, `{llms-url}`, in order (`{i}` counts them from 1) until one is used; a failed fetch (a missing file, or one over 5 MiB) is not used, nor is a file `filter-urls` exits non-zero on:

   ```bash
   curl -fsSL --max-time 30 --max-filesize 5M '{llms-url}' -o "{run_dir}/llms-{n}-{i}.txt" && uv run {detectDocsHelper} filter-urls --root='{url}' --robots "{run_dir}/robots-{h}.txt" --from='{llms-url}' "{run_dir}/llms-{n}-{i}.txt"
   ```

   Its `from.used` is true for a file these docs can use, and `from.reason` says why another is not: an `llms-full.txt` over 512 KiB, for one, would not fit as one page, and the next file is tried. A used `llms-full.txt` holds the whole docs: copy it to `{docs_staging}/subpage-{n}-1.md`, cite it `[EXT:{llms-url}]` without its login (§1), and fetch no other subpage for this root. A used `llms.txt` lists the docs pages: its `kept[]` are the subpages item 4 chooses from, and item 3 is skipped.

3. **Attempt sitemap/map discovery** when no llms file was used. Use whatever discovery tool is available, and a crawl only when no map or sitemap is: a crawl fetches every page it finds, those robots.txt disallows too, before the helper can drop them:
   - Firecrawl: `firecrawl_map({url})` to discover all subpages
   - Manual: fetch each sitemap of the ladder's `sitemaps[]` (at most six: the docs folder's and up to five that robots.txt names)
   - Crawl: if a crawl tool is available, use it with depth=1 on the root URL
   - If no discovery tool is available, keep the root page content as-is and continue

   Keep the subpages of the root's own site: pass what discovery found to the helper on stdin: pipe each sitemap, `{sitemap-url}`, in as below, or write the map or crawl result (its JSON, or one URL per line) to `{run_dir}/found-{n}.txt` with a file write, never `echo` or a heredoc, and give the same command that file in place of `-`, with no `curl`:

   ```bash
   curl -fsSL --max-time 30 --max-filesize 50M '{sitemap-url}' | uv run {detectDocsHelper} filter-urls --root='{url}' --robots "{run_dir}/robots-{h}.txt" -
   ```

   It lists in `kept[]` the URLs on the root page's own site that may hold API content, each with the API words its path or title holds (`terms`), and in `sitemaps[]` the sitemaps a sitemap index names: filter each of them the same way (`uv run {detectDocsHelper} filter-urls --help` gives the rules). When it exits non-zero, leave that input out.

4. **Fetch the top subpages:** from `kept[]`, choose the subpages most relevant to the skill's API (`terms` points at them) and fetch up to 10 of the most relevant, at most 4 at a time, with the same fetch tool as the root URL. Never fetch a URL the helper did not keep. Fetch each one as `kept[]` prints it. It drops each URL on `{origin}` that robots.txt disallows, and reads no link inside a code span or a fenced block at the top level or in a list item. Save each one whose fetch succeeded as `{docs_staging}/subpage-{n}-{k}.md` (`{k}` counts this root's subpages from 1); a failed fetch leaves no file (delete any file it wrote), and the stage goes on with the rest. Cite each one `[EXT:{subpage-url}]` without its login (§1).

5. **Rate limiting:** on an HTTP 429, start no further subpage fetch for this root URL, keep what was saved, and log "Subpage discovery stopped due to rate limiting."

**If ALL URLs fail (including any subpage fetches):** Log warning: "No documentation could be fetched." `{docs_staging}` holds no page of this run: continue at §5's **Zero-content check**, which halts a `docs-only` brief and lets a source brief go on without T3 content.

### 4. Extract API Information from Fetched Content

Parse the successfully fetched markdown for:

- **Function/method signatures** and their parameters
- **Return types** and data structures
- **Configuration options** and their defaults
- **Usage examples** and code snippets

**Citation rule:** Every extracted item gets a T3 confidence citation: `[EXT:{cite_url}]`, where `{cite_url}` is the source URL the item was extracted from, without a login (§1).

**No hallucination:** If information cannot be found in the fetched content, exclude it. Do not infer or fabricate API details.

**Whole-language references (`whole_language_reference: true`): retain the prose, do not shred it.** For a whole-language reference the registry-sourced corpora (the guide/Book, the standard/library docs) ARE the product, not the compiler's internal exports. So for these briefs, extract no per-export items from the registry corpora (`source: language-registry`): §4a below keeps their pages as the Language Guide.

### 4a. Retain the Language Guide (whole-language references only)

**Skip this section entirely unless `whole_language_reference: true`.** When it is true, for each `doc_urls` entry whose `source` is `language-registry`:

- Do not reduce its fetched markdown to per-export items. Its pages stay in `{docs_staging}` as §3 saved them (`page-{n}.md` and its `subpage-{n}-{k}.md` files), and §5c keeps the folder: step 5 reads the prose from them and retains it as the skill's Language Guide, each block cited `[EXT:{cite_url}]`.
- List the entry in a `language_guide[]` index, in `doc_urls` order, as `{url, label, pages}`: `url` is its `{cite_url}`, and `pages` names the files of `{docs_staging}` that hold its fetched pages, and is empty when the fetch failed (warn: step 5 surfaces the gap rather than emitting a thin guide silently).

Write the index beside the extraction inventory, so step 5 finds the pages after a context compaction. Bind `{language_guide_json}` ← `{project-root}/_bmad-output/.skf-stage/{skill-name}.language-guide.json`, use `{atomicWriteHelper}` (SKF's `skf-atomic-write.py` helper under the module root) and, from `{project-root}`, run:

```bash
uv run {atomicWriteHelper} write --target "{language_guide_json}" <<'SKF_LANGUAGE_GUIDE'
{"docs_folder": "{docs_staging}", "language_guide": [{"url": "...", "label": "...", "pages": ["page-1.md"]}]}
SKF_LANGUAGE_GUIDE
```

When it fails, or the helper is missing, warn "The Language Guide was not saved: {its message}": step 5 then assembles without it. The guide is a **distinct** carrier: it is not merged into the extraction inventory and is not subject to the §5 conflict rule, so the canonical prose survives intact into step 5 (compile), which foregrounds it as the skill's Language Guide. Non-registry docs (README-detected, homepage, Pages, docs-folder) still flow through §4's normal per-export extraction and the §5 merge unchanged.

### 5. Build Doc-Fetch Inventory

**Mode determines merge behavior:**

- **`source_type: "docs-only"`**: the doc-fetch inventory IS the extraction inventory. Its T3 items fill the empty inventory step 3 wrote, since there was no source code to extract from.
- **`source_type: "source"` (supplemental mode)**: the T3 items join the exports step 3 extracted.

Either way, merge them into `{extraction_inventory}`, the file step 3 §5 wrote, one object per item with its `[EXT:{cite_url}]` citation and, when the item documents an export, its `export_name`. In the JSON, write each line break of an item's text as `\n`, so its lines stay inside the string and none can end the heredoc. Use `{extractionInventoryHelper}` (SKF's `skf-extraction-inventory.py` helper under the module root) and, from `{project-root}`, run:

```bash
uv run {extractionInventoryHelper} add --inventory "{extraction_inventory}" --field t3_items <<'SKF_T3'
[{"export_name": "...", "kind": "signature|type|config|example", "content": "...", "citation": "[EXT:{cite_url}]"}]
SKF_T3
```

**Conflict rule:** T3 items never override existing T1, T1-low, or T2 items for the same export. The helper applies it: an item whose `export_name` names an export the inventory already holds is left out and listed in `dropped`. When it exits non-zero, fix the JSON and run it once more.

**No T1 export (supplemental mode):** the conflict rule then drops no T3 item.

**Aggregate totals for reporting:**
- URLs fetched successfully vs. total
- URLs that failed
- T3 items extracted

**Zero-content check.** Run `uv run {extractionInventoryHelper} summary --inventory "{extraction_inventory}"` from `{project-root}` and read its `counts`:

- **`source_type: "docs-only"`, no URL or subpage fetched in this run, and `counts.items` is 0:** there is nothing to compile, and a docs-only skill has no other source. Stage and promote nothing: **HARD HALT** (exit code 3, `docs-unreachable`, phase `fetch-docs`): "**No documentation could be fetched for `{skill-name}`, so there is nothing to compile.** Failed: {each `{cite_url}` with its reason}. Check the network and that this environment has a web fetch tool, or fix `doc_urls` in the brief, then re-run create-skill."
- **`source_type: "source"`, `counts.exports` is 0 (or equals `counts.not_public`) and every `doc_urls` fetch failed:** step 3 §6's zero-export check let this brief through because it declares `doc_urls`. Apply that check here: show its warning and offer **[C] Continue anyway** or **[R] Refine the brief**: stop here. **GATE [default: C]**: under `{headless_mode}`, log and record its `zero-exports` decision as step 3 §6 says, and continue. On [R], **HARD HALT** (exit code 6, `halted-for-brief-refinement`, phase `fetch-docs`): "**Halting create-skill:** no public export was extracted (or, for a `public-api` brief, every export found is off the public surface: the `Off the public surface` warning names them) and no `doc_urls` page could be fetched. Fix `scope.include`, `target_version` or `doc_urls` in the brief (or re-run `skf-brief-skill`), then re-run `skf-create-skill`."
- **Otherwise:** continue. When no page of this run was saved (every fetch failed, or no fetch tool), skip §5b and §5c, which have nothing to index or remove, and go on to §6: `{docs_staging}` stays as it was.

### 5b. Index into QMD (Deep Tier Only)

**If tier is not Deep:** Skip this section silently.

**If tier is Deep and at least one URL was fetched successfully:**

1. The fetched pages are already in `{docs_staging}` (section 3), which this section indexes.

   **Whose collection it is.** QMD's index is shared by every project and every checkout on the machine, and each one names a skill's collections alike, so first check whose folder `{skill-name}-docs` indexes, from `{project-root}`:

   ```bash
   uv run {qmdPortfolioSimilarityHelper} owner '{skill-name}-docs' --project-root "{project-root}" --own-folder "{skills_output_folder}" --own-folder "{forge_data_folder}"
   ```

   When it prints `"state": "other"`, the collection indexes a folder in another checkout: one that exists in a git checkout outside this project's folders (`{project-root}`, `{skills_output_folder}` and `{forge_data_folder}`), or one in a git worktree nested in them. Replacing it would point that checkout's collection at this one. Leave it as it is: skip steps 2 to 4 (no `remove`, `add`, embed or registration). Drop this project's registry entry of that name, so no later step reads the other checkout's files as this skill's, then record the warning, and keep it for the evidence report's Remaining Warnings (step 6 adds it there):

   ```bash
   uv run {forgeTierRwHelper} remove-qmd-collection --target "{forgeTierConfig}" --name '{skill-name}-docs'
   uv run {emitEnvelopeHelper} record --run-dir "{run_dir}" --warning "QMD collection {skill-name}-docs indexes another checkout's folder, so this run left it as it is and indexed nothing for this skill. qmd collection show {skill-name}-docs names that folder: remove the collection once that checkout no longer needs it, then re-run Create Skill."
   ```

   Any other answer (`absent`, `ours`, or `unknown`, a non-zero exit, no JSON or no helper path, none of which shows another checkout's folder) indexes the collection as below.

2. Index into QMD with atomic replace + rollback: if a `{skill-name}-docs` collection already exists, run `qmd collection remove '{skill-name}-docs'` first, then `qmd collection add "{project-root}/_bmad-output/{skill-name}-docs/" --name '{skill-name}-docs' --mask "*.md"`. `{forgeTierRwHelper}` is SKF's `skf-forge-tier-rw.py` helper under the module root: every registry change of this section goes through it, and it holds `{sidecar_path}/forge-tier.yaml.lock` for its one read-modify-write, so no step takes a lock of its own. **If `qmd collection add` fails after a successful `remove`:** remove the registry entry too, so the registry matches QMD's actual state, warn in evidence-report, and skip steps 3 and 4, since docs enrichment degrades gracefully:

   ```bash
   uv run {forgeTierRwHelper} remove-qmd-collection --target "{forgeTierConfig}" --name '{skill-name}-docs'
   ```

3. Generate embeddings scoped to this collection (only if step 2 `add` succeeded), saving what the embed prints: `qmd embed --collection '{skill-name}-docs' > "{run_dir}/qmd-embed-docs.log"` (required for semantic `type:'vec'` and HyDE `type:'hyde'` sub-queries within the QMD `query` tool). If the installed `qmd` CLI does not accept `--collection`, gate the embed behind a freshness check: run `uv run {forgeTierRwHelper} read --target "{forgeTierConfig}" --fresh-within-hours 24 --name '{skill-name}-docs'`, skip re-embedding when its `fresh` is true, and log the skip in the evidence report to prevent unbounded batch-mode re-embedding.

   **Check that the embed ran.** When the freshness check skipped the embed, bind `{docs_embed_pending}` ← false and skip this check. Otherwise use `{qmdPortfolioSimilarityHelper}` (SKF's `skf-qmd-portfolio-similarity.py` helper under the module root) and run `uv run {qmdPortfolioSimilarityHelper} verify-collection '{skill-name}-docs' --embed-log "{run_dir}/qmd-embed-docs.log"`. It prints `{name, documents, embedded}`: `documents` is the file count QMD lists for the collection (null from a QMD that lists bare names), which `qmd collection add` sets before any vector is built, and `embedded` is false when the embed printed `Another embed process is already running. Skipping.`: another embed held QMD's index, so this one exited 0 and built no vector. Bind `{docs_embed_pending}`:

   - `embedded` true and `documents` above 0 or null: false. Register the collection below with no `status`.
   - `embedded` false: true. Record the warning `QMD embed skipped for {skill-name}-docs: another qmd embed was running, so the collection has no vectors yet. Run qmd embed -c {skill-name}-docs once it ends`.
   - Anything else (`documents` 0, `embedded` null, a non-zero exit, no JSON, or no helper path): true. Record the warning `QMD embed verification failed for {skill-name}-docs: the collection may not be searchable yet. Run qmd embed -c {skill-name}-docs`.

   Record a warning with `uv run {emitEnvelopeHelper} record --run-dir "{run_dir}" --warning '<the warning>'` and keep it for the evidence report's Remaining Warnings (step 6 adds it there).
4. Register the collection in the `qmd_collections` array (only if step 2 `add` succeeded). The helper replaces the entry with the same `name` or appends it, and stamps its `created_at` from the clock. Add `"status": "pending"` to the object when `{docs_embed_pending}` is true, as Brief Skill marks a brief whose embed check failed:

   ```bash
   uv run {forgeTierRwHelper} register-qmd-collection --target "{forgeTierConfig}" <<'SKF_REGISTRY_ENTRY'
   {"name": "{skill-name}-docs", "type": "docs", "source_workflow": "create-skill", "skill_name": "{skill-name}"}
   SKF_REGISTRY_ENTRY
   ```

**If QMD indexing fails:** Warn: "QMD indexing of fetched docs failed. T3 items are still in the extraction inventory; enrichment will proceed without QMD-indexed docs." Continue.

### 5c. Keep or Remove the Fetched Pages

Once the pages are extracted, remove `{docs_staging}` **only when `source_type` is `"source"`, the tier is not Deep and the brief is not a whole-language reference** (`whole_language_reference` false): from `{project-root}`, run `uv run {clearStagedHelper} clear --project-root "{project-root}" --tree "{project-root}/_bmad-output/{skill-name}-docs"`; when it exits non-zero, the folder stays and is recorded as kept, below, with the helper's `message`. A whole-language reference keeps the folder, since its Language Guide index (§4a) points step 5 at the pages in it. **At Deep tier, keep the folder for every brief:** §5b indexes it as the `{skill-name}-docs` collection, which step 4 searches for a source brief too and every `qmd update` re-scans, so deleting it would leave that collection empty while the registry still lists it. **When `source_type` is `"docs-only"`, keep the folder at every tier:** the fetched pages are the skill's only source corpus, since there is no code tree, so deleting them would leave nothing to verify citations against. Record the kept path in the evidence report.

### 6. Report

Display:

"**Documentation fetch complete.**
**URLs processed:** {fetched}/{total}
**T3 items extracted:** {count}
**Confidence:** All doc-fetched items are T3, with `[EXT:{cite_url}]` citations applied.
{If docs-only mode: '**Mode:** Docs-only: all skill content is T3. source_authority: community'}
{If docs-only mode, a whole-language reference or a Deep-tier run that saved a page: '**Docs corpus kept:** `{docs_staging}`{if the `{skill-name}-docs` collection was registered in §5b: ', the source path of QMD collection `{skill-name}-docs`'}'}

Proceeding to enrichment..."

### 7. Auto-Proceed

No user interaction. After the fetch completes or is skipped for any reason, load `{nextStepFile}`, read it fully, then execute it.
