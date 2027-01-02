# Source Resolution Protocols

## Shell Path Quoting

Every shell snippet in this document and in step 3 §2a uses `{...}` placeholders for paths. **Always quote what you put in** when emitting the actual command. A folder of this machine goes in double quotes, with a `\` before each `"`, `$`, `` ` `` and `\` of its name: `cd "{remote_clone_path}"`, `cd "{project-root}"`. What the source, a registry or the brief gives (a URL, a ref, a version, the path of a source file) goes in single quotes, each `'` in it written `'\''`, since a shell still runs `$(...)` and backticks inside double quotes: `uv run {sourceTreeHelper} resolve --brief "{brief_path}" --target-ref='{chosen tag}'`. Home folders on macOS often contain spaces, which break unquoted shell, and WSL2 and Windows paths do too, so the quoting convention applies on every platform.

## Tag Resolution

Tag resolution maps a declared version in the brief onto a concrete git ref, so the skill is built from code matching its declared version. Three signals can drive it, in priority order: an explicit `brief.target_ref` (a ref the user states verbatim, highest priority), an **explicit** `brief.target_version` (deliberate user intent), or an **implicit** `brief.version` (auto-populated hint from `brief-skill`). They apply only to a remote source read into a tree (at Forge tier or above, and at Quick tier from another host than github.com): step 3 §2a hands them to the `resolve` subcommand of `{sourceTreeHelper}` as flags (its command shows which), and resolve lists the remote's tags and does the matching. When git cannot read a repository on github.com, the helper's `ref` subcommand picks the ref by the same rules from what GitHub answers, and prints the same `tag_resolution`: what this section says of resolve holds for it too. It gives a name, and the files are then read by that name: when a tag and a branch share it, resolve reads the tag, while here GitHub decides which of the two it reads. A Quick-tier source on github.com reads `HEAD`.

| The brief sets | What resolve reads |
|---|---|
| `target_ref` (it takes priority) | that ref as given: a tag (a tag wins over a branch of the same name), a branch, `HEAD` or a full commit |
| `target_version` | the first of seven tag forms that exists, in the order `match_tags` of `{sourceTreeHelper}` tries them (Explicit Tag Resolution) |
| only `version` | the first of two tag forms that exists, the version as given, then with a `v` prefix (Implicit Tag Resolution) |
| none of them | `HEAD`, the default branch |

`target_ref` is the escape hatch for ref conventions the tag forms do not cover, notably monorepo crate tags whose prefix differs from the skill name (skill `livekit-rust` built from tag `livekit/v0.7.42`). When the brief sets it and a version too, resolve gets both: a `target_ref` the remote does not have adds the warning "target_ref ({target_ref}) does not resolve in {source_repo}; falling back to version matching", and resolve matches the version instead.

### Explicit Tag Resolution (when target_version is set)

Outcomes, from `tag_resolution.status`:

- **`matched`:** one form matched. resolve read that tag, and it is `source_ref`.
- **`ambiguous`:** several tags matched, and nothing was read yet: see Several Matching Tags below.
- **`fallback-head`:** no tag matched (or, with `reason` `not-read`, GitHub did not say), and resolve read `HEAD`. When no tag matched, the warning it printed names the nearest tags, or says why they are not known. ⚠️ Add: "**Extracted code may not match target version {target_version}.**"

### Implicit Tag Resolution (when only brief.version is set)

When `brief.target_version` is absent but `brief.version` is present, `brief.version` is an **implicit** target version.

Outcomes, from `tag_resolution.status`:

- **`matched`:** no warning; this is the expected path.
- **`ambiguous`:** see Several Matching Tags below, where `HEAD` is one of the choices.
- **`fallback-head`:** no tag matched (or, with `reason` `not-read`, GitHub did not say), and resolve read `HEAD`. When no tag matched, the warning it printed names the nearest tags, or says why they are not known. ⚠️ Add: "**Extracted code may not match the declared version {brief.version}.** If you intended to pin a specific version, set `target_version` explicitly in the brief." Keep the `tag_resolution` record resolve printed (`status: "fallback-head"`, `requested`, `reason`) in the in-context evidence-report payload so step 5 §7 surfaces the fallback in the evidence report: a persistent audit trail a reviewer can grep later, not just a one-shot warning.

**Do not halt on zero matches.** Implicit resolution never blocks compilation: `brief.version` is an auto-populated hint, and some repositories simply do not tag releases. The warning is sufficient notice; the evidence report in step 8 will surface the HEAD fallback for reviewers.

**Interaction with Version Reconciliation (below):** When implicit tag resolution matches a tag, the tree's version file should carry `brief.version`, unless it holds a release-time placeholder, which the extractor reports as no version, so the Version Reconciliation section's source-vs-brief mismatch warning will not fire. When implicit resolution falls back to HEAD, Version Reconciliation runs normally against the default branch's version file and may produce its own mismatch warning.

### Several Matching Tags

When resolve prints `ambiguous`, it read nothing, and `tag_resolution.candidates` lists the matching tags in the order resolve tries the tag forms. This is the one choice tag resolution leaves to you:

- Ask: "Multiple tags match version {tag_resolution.requested}: {candidates}. Which one should I use?", adding "or should I fall back to HEAD?" for an implicit version, and "Setting `target_ref` in the brief skips this question next time." Wait for the selection.
- **GATE [default: first candidate]**: under `{headless_mode}`, take the first candidate, log "headless: tag {tag} chosen from {candidates} for version {tag_resolution.requested}", and record the auto-decision per the Workflow Rules (step `extract`, gate `tag-choice`, decision `{tag}`): stage `{"step": "extract", "gate": "tag-choice", "decision": "{tag}", "rationale": "headless mode: first matching tag in priority order"}` as `{run_dir}/decision.json` and run `uv run {emitEnvelopeHelper} record --workflow skf-create-skill --run-dir "{run_dir}" --decision < "{run_dir}/decision.json"`.

Step 3 §2a then runs the same command again with the chosen tag (or `HEAD`) as `--target-ref`.

### Local Source Warning

When `brief.target_version` is set AND `source_repo` is a local path:

⚠️ "**Local source may not match target version {target_version}.** Ensure you've checked out the correct version locally, or use a remote GitHub URL so SKF can clone from the git tag automatically."

Proceed with local files as-is. Set `source_ref` to `"local"`.

Implicit resolution via `brief.version` is **not applied to local sources**: local paths reflect whatever the user has checked out, and rewriting them from a tag would be out of scope for a local-source workflow.

---

## Remote Source Resolution

**Note:** A Quick-tier source on github.com is never read into a tree. Quick tier accesses its files via the `gh_bridge.read_file` path described in step 3 section 4.

A remote source (a GitHub URL, an `owner/repo` shorthand, an address without `https://` such as `github.com/owner/repo`, or another git URL) read at Forge, Forge+ or Deep tier, or at Quick tier from another host than github.com, goes through one `resolve` call of `{sourceTreeHelper}` (step 3 §2a). It reads the commit Tag Resolution picks into a private tree of this run's own, which no other run can move, and with `--update-clone` moves SKF's workspace clone to the same commit in the same call, under the clone's `.skf-workspace.lock` and after running `{cccGitHygieneHelper}` there, never forcing a checkout (the `resolve` section of `skf-source-tree.py` has the details). The tree is removed with the helper's `close` subcommand at the end of step 7, or before any HALT after step 3 §2a.

**Compute workspace path:** SKF's workspace clone of a repository is `{workspace_root}/repos/{host}/{owner}/{repo}/`, where `{workspace_root}` is the environment variable `SKF_WORKSPACE` when set, otherwise `~/.skf/workspace/` (where `~` is the user's home directory on all platforms). resolve prints it as `workspace_path`.

**Scope filtering:** the tree is a full checkout (no sparse-checkout), so apply `include_patterns` and `exclude_patterns` from the brief as **file-level filters** when building the extraction file list. Always-included root files (`pyproject.toml`, `package.json`, `Cargo.toml`, `go.mod`, `pom.xml`, `build.gradle`, `build.gradle.kts`, `Package.swift`, `setup.py`, `setup.cfg`, `VERSION`) are exempt from pattern filtering.

**When no tree can be read** (resolve prints `unavailable`, or does not finish), step 3 §2a warns the user and degrades this run to source reading (T1-low), with the Quick tier extraction strategy, at the ref the brief names when GitHub has it, when the source is on github.com, and halts for a source on another host, which only git reads.

---

## Source Commit Capture (all tiers, source mode only)

**If `source_type: "docs-only"`:** skip; set `source_commit: null`.

After the source path is accessible, capture the current commit hash for provenance tracking:

- **Local path:** `git -C "{source_root}" rev-parse HEAD`, if the path is a git repo
- **Remote source step 3 §2a resolves** (every one but a Quick-tier source on github.com)**:** the `source_commit` resolve printed in step 3 §2a, the commit the tree holds, or null when resolve read no tree
- **Quick tier, source on github.com:** `gh api --hostname github.com 'repos/{github_repo}/commits/{source_ref}' --jq '.sha'`

Store the result as `source_commit` in context. If capture fails (not a git repo, API unavailable), set `source_commit: null`; this is not an error.

Also store `source_ref` in context (from tag resolution above, or `HEAD` if no tag was resolved, or `"local"` for local sources). This value is persisted to metadata.json and provenance-map.json so downstream workflows (update-skill, audit-skill) can re-access the same source ref.

**The `source_root` metadata.json records** is `{resolved-source-path}` (`shared/references/skill-sections.md`): the local path for a local source; the remote URL for a remote source read without a tree (from github.com, at Quick tier or in a run degraded to source reading) or one whose workspace path holds a folder that is not SKF's clone; SKF's workspace clone (resolve's `clone`) for a remote source read from a private tree; null for a docs-only skill. Never the tree itself: step 7 removes it, while update-skill, test-skill and audit-skill read the skill's source from the workspace clone (audit-skill reads the skill's own commit into a tree of its own when the clone is not at it). A local path is recorded without the home folder's name, by `skf-source-root.py`, which every writer of the field loads: relative to the project root inside the project, else `~/...` under the home folder, else absolute. A workflow that reads it back takes the absolute path from that helper or one that loads it. A local source's `source_repo` (one written as a `file://` URL too, as `file://~/...`), in metadata.json and in the provenance map, and the `file://` URL of its README in `doc_sources` take the same form, with `./` before a path inside the project: a bare `vendor/zod` reads as a GitHub repository. `skill-brief.yaml` keeps what the user wrote.

---

## Version Reconciliation (all tiers, source mode only)

**Target version override:** If `brief.target_version` is present, use it as the authoritative version for the skill. Do not warn about a brief-vs-source version mismatch: the user intentionally specified this version. Set the working version to `brief.target_version` and skip the rest of this reconciliation section. The `target_version` field indicates deliberate user intent (e.g., targeting an older version, or providing the version for a docs-only skill).

**If `source_type: "docs-only"`:** skip this section; no source files exist to reconcile.

After the source path is accessible (local path from step 1, or the private tree from above), read the source's version with `{extractPublicApiHelper}` (SKF's `skf-extract-public-api.py` helper under the module root), never from a version file by eye: it reports a release-time placeholder such as `0.0.0-development`, `0.0.0` or `999.0.0`, and a value that is not a string, as no version. The helper picks the version file itself, in this order, and reports it as `manifest_file` with the `rule` that chose it (`name`, `scope`, `bin` or `root`): in the source root, `pyproject.toml`, else `setup.py`, else `setup.cfg` for Python and `Cargo.toml` for Rust; for JavaScript or TypeScript, the `package.json` whose `name` matches `brief.name`, whole or without its `@scope/` (`@acme/foo` matches `acme-foo` and `foo`; of several, the public one that holds the brief's files first), else that of the public package that holds the brief's files (one with a `name` that is not `private`): for each JavaScript or TypeScript file the brief's scope takes, the nearest one above it that states a version the helper can use, and when none does, the nearest `package.json` above it that does, such as a private root. A file with no public package above it says nothing. Several packages that state the same version count as one, and when none of them states one, the source has no version. When they state different versions, when only some state one, or when no file has a public package, it is the first of these that states a version the helper can use: the root one when it is not private, one with a `bin` field that is not private, the root one, one with a `bin` field; when none does, one with a `bin` field (one that is not private first), else the root one; the nearest the root comes first. Any other language, or a source that holds none of them, gives a null `manifest_file` and `version`, which keeps `brief.version`. From `{project-root}`, run:

```bash
uv run {extractPublicApiHelper} --mode quick --language='{brief.language}' --source-root "{source_root}" --resolve-version --package-name='{brief.name}' --brief "{brief_path}"
```

**A remote source with no local tree** (one on github.com, at Quick tier or when §2a could not read it into a tree): first stage the version file, picked from the repository's file listing by the order above, with `{githubFetchHelper}` (bind it ← {project-root}/_bmad/skf/scripts/skf-github-fetch.py), then run the call above with `--source-root "{run_dir}/files"` and `--entries-file "{run_dir}/version-source.json"` in place of `--package-name` and `--brief`, since that folder holds the one file staged. First write the file's path to `{run_dir}/version-file.txt`, and `{"manifest": "<version file>", "entry_files": []}` to `{run_dir}/version-source.json`, each with a file write, never `echo` or a heredoc:

```bash
gh api --hostname github.com 'repos/{github_repo}/git/trees/{source_ref}?recursive=1' --jq '.tree[] | select(.type == "blob") | .path' | uv run {githubFetchHelper} --repo='{github_repo}' --ref='{source_ref}' --tree-file - --dest "{run_dir}/files" --patterns-file "{run_dir}/version-file.txt"
```

**The source version** is the JSON's `version` when its `version_source` is `manifest` or starts with `file:`. Keep `brief.version`, with no mismatch warning, when `version` is null or `version_source` starts with `tag:` (no file of the source states that version), and when a call exits non-zero or prints no JSON, or its helper is missing. Record the JSON's `warnings` in context for the evidence report (step 8).

**If the source version differs from `brief.version`:** ⚠️ Warn the user: "Brief version ({brief.version}) differs from source version ({source_version}). Using source version ({source_version})." Update the working version in context to the source version, and record the mismatch in context for the evidence report (step 8).
