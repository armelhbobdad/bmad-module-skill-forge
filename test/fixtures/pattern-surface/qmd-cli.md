| # | File | Surface | Purpose |
|---|------|---------|---------|
| 1 | package.json | `qmd` bin of `@tobilu/qmd` | entry point; Node `>=22.0.0` [SRC:package.json:L15] |
| 2 | src/cli/qmd.ts | `qmd collection add PATH [--name N] [--mask GLOB]` | register and index a folder; `.` is the working folder [SRC:src/cli/qmd.ts:L4877] |
| 3 | src/cli/qmd.ts | `qmd collection list` / `show NAME` / `remove NAME` / `rename OLD NEW` | inspect and manage; `rm` and `mv` are aliases [SRC:src/cli/qmd.ts:L4872] [SRC:src/cli/qmd.ts:L4909] [SRC:src/cli/qmd.ts:L4920] [SRC:src/cli/qmd.ts:L4980] |
| 4 | src/cli/qmd.ts | `qmd collection include NAME` / `exclude NAME` | in or out of default (unscoped) searches [SRC:src/cli/qmd.ts:L4960] |
| 5 | src/cli/qmd.ts | `qmd collection update-cmd NAME [CMD]` | set or clear the pre-update hook; `set-update` alias [SRC:src/cli/qmd.ts:L4931] |
| 6 | src/cli/qmd.ts | `qmd collection metadata [NAME...] [--match J] [--filter J]` | metadata keys, types and value counts to filter on [SRC:src/cli/qmd.ts:L5008] |
| 7 | src/cli/qmd.ts | `qmd context add [PATH] TEXT` / `list` / `rm PATH` | path-prefix context returned with hits [SRC:src/cli/qmd.ts:L4760] |
| 8 | src/cli/qmd.ts | `qmd ls [COLLECTION[/PATH]]` | list indexed files [SRC:src/cli/qmd.ts:L4864] |
| 9 | src/cli/qmd.ts | `qmd update [--pull]` | run update hooks, then re-index every collection [SRC:src/cli/qmd.ts:L5074] |
| 10 | src/cli/qmd.ts | `qmd embed [-f] [-c N] [--timeout MIN] [--chunk-strategy auto\|regex]` | build or refresh vectors [SRC:src/cli/qmd.ts:L5082] |
| 11 | src/cli/qmd.ts | `qmd search QUERY` | BM25 keywords, no LLM [SRC:src/cli/qmd.ts:L5132] |
| 12 | src/cli/qmd.ts | `qmd vsearch QUERY` | vector only, `--min-score` default 0.3; alias `vector-search` [SRC:src/cli/qmd.ts:L5141] [SRC:src/cli/qmd.ts:L5149] |
| 13 | src/cli/qmd.ts | `qmd query QUERY` | expansion + BM25 + vector + rerank; alias `deep-search` [SRC:src/cli/qmd.ts:L5156] |
| 14 | src/cli/qmd.ts | `-n`, `--all`, `--min-score`, `--full`, `-c` (repeatable), `--filter JSON` | result window and scope [SRC:src/cli/qmd.ts:L3546] [SRC:src/cli/qmd.ts:L3452] |
| 15 | src/cli/qmd.ts | `-C N`, `--no-rerank`, `--intent TEXT`, `--explain`, `--no-gpu` | query cost and tracing [SRC:src/cli/qmd.ts:L3486] [SRC:src/cli/qmd.ts:L3489] |
| 16 | src/cli/qmd.ts | `--format cli\|json\|csv\|md\|xml\|files` | output; default `-n` 5, or 20 for json and files [SRC:src/cli/qmd.ts:L3529] [SRC:src/cli/qmd.ts:L3546] |
| 17 | src/cli/qmd.ts | `--line-numbers`, `--full-path` | numbered snippets; on-disk paths instead of `qmd://` [SRC:src/cli/qmd.ts:L3484] |
| 18 | src/cli/qmd.ts | `qmd get FILE[:FROM[:COUNT]] [--from N] [-l N] [--no-line-numbers]` | one document by path, `qmd://` URI or `#docid` [SRC:src/cli/qmd.ts:L4837] |
| 19 | src/cli/qmd.ts | `qmd multi-get PATTERN [-l N] [--max-bytes N]` | glob or comma list; skips files over 65536 bytes [SRC:src/cli/qmd.ts:L4850] [AST:src/store.ts:L151] |
| 20 | src/cli/qmd.ts | `qmd status` / `qmd doctor` | index path, size, collections, MCP daemon; diagnostics [SRC:src/cli/qmd.ts:L5066] [SRC:src/cli/qmd.ts:L5070] |
| 21 | src/cli/qmd.ts | `qmd init` | project-local `.qmd/index.yml` + `.qmd/index.sqlite`; refused in `$HOME` [SRC:src/cli/qmd.ts:L492] |
| 22 | src/cli/qmd.ts | `qmd trust [list\|revoke]` | approve a checked-in `.qmd` config's gated fields [SRC:src/cli/qmd.ts:L911] |
| 23 | src/cli/qmd.ts | `qmd pull [--refresh]` / `qmd cleanup [--dry-run]` | download models; drop orphans and vacuum [SRC:src/cli/qmd.ts:L5107] [SRC:src/cli/qmd.ts:L5462] |
| 24 | src/cli/qmd.ts | `qmd skill show\|install [--global] [--yes] [-f]` | bundled agent skill into `./.agents/skills/qmd` [SRC:src/cli/qmd.ts:L5421] |
| 25 | src/cli/qmd.ts | `--index NAME` | named index: its own config and database [SRC:src/cli/qmd.ts:L3508] |
| 26 | src/collections.ts | `~/.config/qmd/{index}.yml`, `QMD_CONFIG_DIR`, `XDG_CONFIG_HOME` | collection config file [AST:src/collections.ts:L121] |
| 27 | src/store.ts | `~/.cache/qmd/{index}.sqlite`, `XDG_CACHE_HOME`, `INDEX_PATH` | index database [AST:src/store.ts:L710] |
| 28 | src/collections.ts | `.qmd/index.yaml` or `.qmd/index.yml`, found walking upward | project-local config; `index.sqlite` beside it [AST:src/collections.ts:L143] [AST:src/collections.ts:L161] |
| 29 | src/trust.ts | `{config dir}/trusted.json`, `QMD_TRUST_LOCAL_CONFIG` | trust records; unattended opt-in [SRC:src/trust.ts:L102] [SRC:src/trust.ts:L411] |
| 30 | src/cli/embed-lock.ts | `.qmd-embed.lock` + `.qmd-embed.lock.sqlite` | embed lock beside the index [AST:src/cli/embed-lock.ts:L111] [AST:src/cli/embed-lock.ts:L116] |
| 31 | src/cli/qmd.ts | `QMD_FORCE_CPU`, `QMD_LLAMA_GPU`, `QMD_EMBED_MODEL`, `QMD_EDITOR_URI` and the rest | runtime env overrides `qmd doctor` lists [SRC:src/cli/qmd.ts:L4214] |
| 32 | src/cli/qmd.ts | `qmd mcp` | stdio MCP server [SRC:src/cli/qmd.ts:L5398] |
| 33 | src/cli/qmd.ts | `qmd mcp --http [--port 8181] [--host H] [--daemon]`, `qmd mcp stop` | shared HTTP server, daemon, stop [SRC:src/cli/qmd.ts:L5235] [SRC:src/cli/qmd.ts:L5199] |
| 34 | src/mcp/server.ts | tools `query`, `get`, `multi_get`, `status`, `metadata`; HTTP `/mcp`, `/query`, `/metadata`, `/health` | agent surface [SRC:src/mcp/server.ts:L335] [SRC:src/mcp/server.ts:L2085] |
| 35 | src/cli/mcp-pid.ts | `mcp.pid` / `mcp.log` (`mcp-{index}.pid`) in `~/.cache/qmd` | daemon state files [AST:src/cli/mcp-pid.ts:L169] |
