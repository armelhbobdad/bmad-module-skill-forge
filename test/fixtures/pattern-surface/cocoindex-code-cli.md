| # | File | Surface | Purpose |
|---|------|---------|---------|
| 1 | pyproject.toml | `ccc`, `cocoindex-code` console scripts | `ccc` runs the Typer app, `cocoindex-code` the legacy MCP entry point [SRC:pyproject.toml:L61] |
| 2 | src/cocoindex_code/cli.py | `ccc init [--litellm-model M] [-f]` | first-run global settings, project settings, `.gitignore` entry [AST:src/cocoindex_code/cli.py:L641] |
| 3 | src/cocoindex_code/cli.py | `ccc index` | build or update the index; auto-initializes the project [AST:src/cocoindex_code/cli.py:L691] |
| 4 | src/cocoindex_code/cli.py | `ccc search QUERY… [--lang] [--path] [--offset] [--limit] [--refresh] [--json]` | semantic search, default limit 10 [AST:src/cocoindex_code/cli.py:L701] |
| 5 | src/cocoindex_code/cli.py | `ccc grep PATTERN [PATH] [--lang] [--path] [--no-color]` | structural search by example, no index or daemon [AST:src/cocoindex_code/cli.py:L788] |
| 6 | src/cocoindex_code/cli.py | `ccc duplicates [--threshold 0.95] [--min-lines 5] [--lang] [--path] [--json]` | similar-chunk groups read from the stored index [AST:src/cocoindex_code/cli.py:L745] |
| 7 | src/cocoindex_code/cli.py | `ccc status` | settings path, index DB path, chunk/file/language counts [AST:src/cocoindex_code/cli.py:L862] |
| 8 | src/cocoindex_code/cli.py | `ccc doctor [-v]` | `[OK]`/`[FAIL]` checks of settings, daemon, model, file walk, index [AST:src/cocoindex_code/cli.py:L994] |
| 9 | src/cocoindex_code/cli.py | `ccc reset [--all] [-f]` | delete the index databases; `--all` also settings and the `.gitignore` entry [AST:src/cocoindex_code/cli.py:L877] |
| 10 | src/cocoindex_code/cli.py | `ccc mcp` | stdio MCP server for the project in the working folder [AST:src/cocoindex_code/cli.py:L1113] |
| 11 | src/cocoindex_code/cli.py | `ccc daemon status` / `restart` / `stop` | daemon version, uptime, idle time and loaded projects; restart; stop [AST:src/cocoindex_code/cli.py:L1154] |
| 12 | src/cocoindex_code/cli.py | `ccc version` | print the client version only [AST:src/cocoindex_code/cli.py:L1216] |
| 13 | src/cocoindex_code/cli.py | exit status 1 | every reported failure raises `typer.Exit(code=1)`, message on stderr [SRC:src/cocoindex_code/cli.py:L170] |
| 14 | src/cocoindex_code/settings.py | project root lookup | nearest folder upward holding `.cocoindex_code/settings.yml` [AST:src/cocoindex_code/settings.py:L405] |
| 15 | src/cocoindex_code/cli.py | `.gitignore` lines `# CocoIndex Code (ccc)` + `/.cocoindex_code/` | appended once by init and auto-init, removed by `reset --all` [AST:src/cocoindex_code/cli.py:L354] |
| 16 | src/cocoindex_code/settings.py | `$COCOINDEX_CODE_DIR` / `~/.cocoindex_code/global_settings.yml` | user-level settings file [AST:src/cocoindex_code/settings.py:L336] |
| 17 | src/cocoindex_code/settings.py | `embedding.provider`, `model`, `device`, `min_interval_ms` | embedder choice; `model` is required [AST:src/cocoindex_code/settings.py:L98] |
| 18 | src/cocoindex_code/embedder_defaults.py | `embedding.indexing_params` / `query_params` | per-side embed kwargs; init fills them for known models [AST:src/cocoindex_code/embedder_defaults.py:L105] |
| 19 | src/cocoindex_code/daemon.py | `envs:` | variables copied into the daemon's environment at startup [SRC:src/cocoindex_code/daemon.py:L866] |
| 20 | src/cocoindex_code/settings.py | `daemon.idle_timeout_minutes`, `daemon.keep_alive_with_mcp` | idle exit after 180 min by default, 0 never; MCP heartbeats [AST:src/cocoindex_code/settings.py:L129] |
| 21 | src/cocoindex_code/settings.py | `include_patterns` / `exclude_patterns` | project file set, defaults applied when a key is absent [AST:src/cocoindex_code/settings.py:L157] |
| 22 | src/cocoindex_code/settings.py | `max_file_size` | bytes or `500KB`-style binary sizes, inclusive cap [AST:src/cocoindex_code/settings.py:L579] |
| 23 | src/cocoindex_code/settings.py | `language_overrides` / `chunkers` | `{ext, lang}` and `{ext, module: "mod:callable"}` lists [AST:src/cocoindex_code/settings.py:L145] |
| 24 | src/cocoindex_code/settings.py | `cocoindex.db`, `target_sqlite.db`, `$COCOINDEX_CODE_DB_PATH_MAPPING` | index databases in `.cocoindex_code/` unless remapped [AST:src/cocoindex_code/settings.py:L258] |
| 25 | src/cocoindex_code/_daemon_paths.py | `$COCOINDEX_CODE_RUNTIME_DIR` | daemon runtime folder, defaults to the user settings folder [AST:src/cocoindex_code/_daemon_paths.py:L27] |
| 26 | src/cocoindex_code/_daemon_paths.py | `daemon.sock` | socket address, temp-dir fallback past the AF_UNIX limit, named pipe on Windows [AST:src/cocoindex_code/_daemon_paths.py:L60] |
| 27 | src/cocoindex_code/_daemon_paths.py | `daemon.lock`, `daemon.pid`, `daemon.log`, `last_exit` | runtime files in the runtime folder [AST:src/cocoindex_code/_daemon_paths.py:L122] |
| 28 | src/cocoindex_code/client.py | `COCOINDEX_CODE_DAEMON_SUPERVISED=1` | clients never start a daemon, only wait for one [SRC:src/cocoindex_code/client.py:L124] |
| 29 | src/cocoindex_code/cli.py | `COCOINDEX_CODE_HOST_CWD`, `COCOINDEX_CODE_HOST_PATH_MAPPING` | Docker wrapper: host working folder and host/container path rewriting [SRC:src/cocoindex_code/cli.py:L64] |
| 30 | src/cocoindex_code/server.py | MCP tool `search` | query, limit 5 (1 to 100), offset, refresh_index, languages, paths [AST:src/cocoindex_code/server.py:L69] |
| 31 | src/cocoindex_code/server.py | MCP heartbeat | keeps the daemon warm while an MCP session lives [AST:src/cocoindex_code/server.py:L187] |
| 32 | src/cocoindex_code/server.py | `cocoindex-code [serve\|index]` | legacy entry point `main() -> None`: env-var migration, then MCP or one index run [AST:src/cocoindex_code/server.py:L233] |
