# Tool Resolution

Bridge names (`ast_bridge`, `ccc_bridge`, `qmd_bridge`, `gh_bridge`) and subprocess patterns (Pattern 1–4) used throughout SKF workflows are **conceptual interfaces**, not callable functions. This document provides the canonical mapping from abstract names to concrete tools per IDE environment.

## Bridge Resolution Table

| Bridge       | Operation                        | Claude Code                                                      | Cursor         | CLI                                                | Fallback                         |
|--------------|----------------------------------|------------------------------------------------------------------|----------------|----------------------------------------------------|----------------------------------|
| `ast_bridge` | `scan_definitions()`             | `mcp__ast-grep__find_code_by_rule` with each recipe, `output_format="json"`; `mcp__ast-grep__find_code` only as the fallback | ast-grep MCP   | `ast-grep scan -r "{recipe_file}" --json=stream`     | Source reading (T1-low)          |
| `ast_bridge` | `detect_co_imports()`            | create-skill step 3 §4's helper call                             | create-skill step 3 §4's helper call | `uv run skf-scan-manifests.py scan "{root}"` piped to `uv run skf-count-imports.py count "{root}" --deps - --threshold 2 [--brief "{brief_path}"]` | `co_imports: []` with a warning, never a hand count |
| `ccc_bridge` | `search(query, root, top_k)`     | `/ccc` skill search                                              | ccc MCP server | `cd "{root}" && ccc search --limit {top_k} "$(cat "{query_file}")"` | Skip silently                    |
| `ccc_bridge` | `ensure_index(root)`             | `/ccc` skill indexing                                            | ccc MCP server | `cd "{root}" && ccc init` + `ccc index`               | Skip silently                    |
| `ccc_bridge` | `status()`                       | `/ccc` skill status                                              | ccc MCP server | `ccc --help` + `ccc doctor`                        | Unavailable = `tools.ccc: false` |
| `qmd_bridge` | `query(searches, collections)`   | `query`, with `searches` (each `{type, query}`, `type` one of `lex`, `vec` and `hyde`), `collections` and an optional top-level `intent` | qmd MCP server | `qmd search "$(cat "{query_file}")"` for a `lex` search or `qmd vsearch "$(cat "{query_file}")"` for a `vec` one, with `-c '{collection}'` for each collection | Skip enrichment |
| `qmd_bridge` | `search(query)`                  | `query` with one `lex` search and `rerank: false`               | qmd MCP server | `qmd search "$(cat "{query_file}")"`                             | Skip enrichment                  |
| `qmd_bridge` | `vsearch(query)`                 | `query` with one `vec` search and `rerank: false`               | qmd MCP server | `qmd vsearch "$(cat "{query_file}")"`                            | Use BM25 search only             |
| `qmd_bridge` | `version()`                      | `qmd --version` → parse `"qmd X.Y.Z"` → `"X.Y.Z"`              | qmd MCP server | `qmd --version`                                    | `"unknown"`                      |
| `gh_bridge`  | `list_tree(github_repo, ref)`    | `gh api --hostname github.com 'repos/{github_repo}/git/trees/{ref}?recursive=1'`      | gh CLI         | `gh api ...`                                       | Direct file listing if local     |
| `gh_bridge`  | `read_file(github_repo, path, ref)` | `skf-github-fetch.py --ref='{ref}'` with the paths in a `--patterns-file` | the same call  | the same call                                      | Direct file read if local        |

`{query_file}` is a file that holds the search words, written with a file write, never `echo`: an export's name or a file's path among them came from the source, and what a file holds is never read as part of the command.

`{github_repo}` is the `repo` (`owner/repo`) that `skf-github-probe.py` prints for the source's whole address, or `skf-resolve-package.py parse-target` for a Brief Skill target. It is null for a source that is not on github.com, and then no `gh_bridge` row runs: git or a local folder is the only way to that source. Never cut an owner and a name out of an address by hand: they name a repository only together with their host. `--hostname github.com` keeps `gh` there when it is set up for another host.

`read_file(github_repo, path, ref)` reads all its paths in one call, at the ref of the file list it is given: `gh api --hostname github.com 'repos/{github_repo}/git/trees/{ref}?recursive=1' --jq '.tree[] | select(.type == "blob") | .path' | uv run {githubFetchHelper} --repo='{github_repo}' --ref='{ref}' --tree-file - --dest "{folder}" --patterns-file "{paths_file}"`, with `{githubFetchHelper}` ← {project-root}/_bmad/skf/scripts/skf-github-fetch.py and the paths written to `{paths_file}`, one per line, with a file write, never `echo`. Always pass the ref the step names (`source_ref` in Create Skill): a call without one reads the default branch, which can hold another version than the skill names. `HEAD` is the default branch, also for a run that resolved no ref, and a full commit works as a tag or a branch does. `local` marks a source read from disk and names nothing on GitHub: never pass it.

`scan_definitions()` follows the AST Extraction Protocol in `shared/references/extraction-patterns.md`, which holds the recipes: where the step gives the recipe runner's command (`skf-extract-public-api.py --mode full`), it runs them all in one call; otherwise, and when the runner cannot run, the protocol's decision tree, not the priority order below, picks between the MCP call and the CLI template, and `find_code` serves only as its Known Limitation #4 fallback.

`detect_co_imports()` keeps its `ast_bridge` name but runs no ast-grep: at Forge tier and above, skf-count-imports.py counts the import statements, as `shared/references/extraction-patterns.md` says.

The qmd rows name the tool as qmd's MCP server registers it. qmd 2.9.0 registers `query`, `get`, `multi_get`, `status` and `metadata`, and no `search`, `vector_search` or `deep_search` tool. Claude Code lists a server's tools under a prefix that depends on how the server was added (a plugin or an `mcpServers` entry), so call the `query` tool of the qmd server, whatever its prefix. A search takes only `type` and `query`: qmd drops any other key in it without an error, so `intent` goes beside `searches`. `query` reranks with a model unless `rerank` is `false`, which is how `search(query)` and `vsearch(query)` match `qmd search` and `qmd vsearch`, neither of which reranks. A tool-not-found error is non-fatal, as create-skill's step 4 tool probe says. The `/ccc` rows name ccc's agent skill: `npx skills add cocoindex-io/cocoindex-code` installs it as `/ccc`, and the Claude Code plugin as `/cocoindex-code:ccc`.

## Subprocess Pattern Definitions

Workflow steps reference "subprocess" execution with numbered patterns. These map to concrete mechanisms per IDE:

| Pattern                                | Purpose                                               | Claude Code                                                                            | Cursor                            | CLI                                 |
|----------------------------------------|-------------------------------------------------------|----------------------------------------------------------------------------------------|-----------------------------------|-------------------------------------|
| **Pattern 1** (grep/search)            | Search across files for imports, co-imports           | Grep tool or Bash with `rg`                                                            | Built-in search                   | `grep` / `rg`                       |
| **Pattern 2** (per-file deep analysis) | Deep analysis of individual files or units            | Agent tool with `run_in_background: false` where offered, sequential per unit          | Sequential analysis               | Per-unit script                     |
| **Pattern 3** (data operations)        | QMD queries, severity classification, data transforms | Main thread (Read + process)                                                           | Main thread                       | Script                              |
| **Pattern 4** (parallel execution)     | Parallel per-library extraction, parallel diffing     | Several Agent calls in one message, each with `run_in_background: false` where offered | Parallel requests (IDE-dependent) | `xargs -P` (it waits for every job) |

**Waiting for a subagent.** Each workflow's SKILL.md carries the same rule under Workflow Rules, the forger's under Critical Actions, and Test Skill's init.md (§7, which starts its inventory reader) and coverage-check.md (§1, which waits for it, and §2), Verify Stack's integrations.md and Stack Skill's compose-extract.md and parallel-extract.md repeat it where they dispatch. Pass `run_in_background: false` where the Agent tool offers it. A host may still answer at once with a launch acknowledgement (an agent or task id), which is no response: read what the subagent returns or writes only after its completion result or notification has arrived. An interactive Claude Code session with fork mode on, its default, delivers that only in a later turn: end the turn to receive it, then carry on at the same step without dispatching again. Under `claude -p` or the SDK, stay in the turn until it arrives. Count the hour from the launch (note the time when you dispatch): a subagent with no completion result or notification by then failed and is no longer waited for, so stop it if the host can; the step's path for one that returned nothing usable applies, and Test Skill HALTs `helper-failed`. A run that holds a run lock renews it when a subagent finishes, never when it launches. One subagent is not waited for at once: Test Skill starts its inventory reader in init.md §7, goes on with the stages that need no inventory, and waits for it in coverage-check.md §1, which looks for its completion once even when the hour is over.

### max_parallel_generation

Referenced by Pattern 4 steps. Defines the maximum concurrent subprocess spawns:

| Environment | Recommended Value                | Notes                                                                 |
|-------------|----------------------------------|-----------------------------------------------------------------------|
| Claude Code | 3–5                              | Concurrent Agent tool calls; higher values may cause context pressure |
| Cursor      | IDE-dependent                    | Follow Cursor's agent concurrency limits                              |
| CLI         | CPU core count or user-specified | Use `xargs -P {n}` or equivalent                                      |

## Resolution Protocol

When a workflow step references a bridge name or subprocess pattern:

1. **Identify** the bridge name (`ast_bridge`, `ccc_bridge`, etc.) or pattern number (Pattern 1–4)
2. **Check tool availability** in `{sidecar_path}/forge-tier.yaml` → `tools.*` section
3. **Resolve** using the tables above; use the first available option in priority order: MCP tool → CLI command → Fallback
4. **Apply fallback** if no resolution is available: fallbacks are always defined and never block the workflow
5. **Log degradation** when falling back: note the reason in context for the evidence report

## Related Fragments

- [ccc-bridge.md](ccc-bridge.md): CCC semantic discovery interface and lifecycle
- [progressive-capability.md](progressive-capability.md): Quick/Forge/Forge+/Deep tier philosophy
- [confidence-tiers.md](confidence-tiers.md): T1/T1-low/T2/T3 trust model and citation formats
- [qmd-registry.md](qmd-registry.md): QMD collection producer/consumer/janitor architecture
