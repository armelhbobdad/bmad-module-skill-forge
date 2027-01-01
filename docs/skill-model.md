---
title: Skill Model
description: What a Skill Forge skill contains, from progressive capability tiers and the confidence model to output architecture, the dual-output strategy and the ownership model.
---

A Skill Forge skill is more than a single markdown file. This page explains what ships when you compile and export a skill: the capability tier your forge runs at, the confidence level of each cited claim, the files in the output directory, and why a skill is exported as both an active instruction manual and a passive context index. For a walkthrough of compilation, see [How It Works](/docs/how-it-works.md). For the audit recipe that ties this all together, see [Verifying a Skill](/docs/verifying-a-skill.md).

---

## Progressive Capability Model

SKF uses an additive tier model. You never lose capability by adding a tool.

| Tier | Required Tools | What You Get |
|------|---------------|-------------|
| **Quick** | None (`gh_bridge` used when available; `tessl` when you opt in to Tessl Review) | Source reading + spec validation. Best-effort skills in under a minute. **Note:** Quick Skill (QS) ignores your tier on purpose. It always reads source without ast-grep and records `confidence_tier: Quick` and `source_authority: community`, whatever tools you have installed. It never runs Tessl Review. |
| **Forge** | + `ast_bridge` (ast-grep) | Structural truth. Each export an ast-grep rule matches is AST-verified and labeled T1; one it cannot match is read by eye and labeled T1-low. [A stack built from your project's code](#confidence-tiers) is an exception. Co-import detection, counted by the import-count helper rather than by ast-grep. |
| **Forge+** | + `ccc_bridge` (cocoindex-code) | Semantic discovery. CCC ranks files by meaning, so a step that reads files one at a time reads the most relevant first; the ast-grep recipe runner reads every file in scope either way. Helps most on large codebases. |
| **Deep** | `ast_bridge` + `gh_bridge` (gh) + `qmd_bridge` (QMD). CCC is optional and adds semantic discovery when installed. | Knowledge search. Temporal provenance (issue, PR and changelog history). Audit Skill adds QMD semantic comparison to its drift checks. Full intelligence. |

Setup detects your installed tools and sets your tier automatically:

```
@Ferris SF
```

```
═══════════════════════════════════════
  FORGE STATUS
═══════════════════════════════════════

  Tier:  Deep
  Deep tier active. Full capability unlocked: AST-backed code analysis,
  GitHub repository exploration, and QMD knowledge search with
  cross-repository synthesis. Maximum provenance and intelligence.

  Tools Detected:
  - ast-grep 0.45.3
  - gh 2.91.0 (2026-04-22)
  - qmd 2.0.1
  - ccc (daemon healthy)

  QMD Registry: empty. Collections are created automatically when you run /skf-create-skill.
  23 orphaned collection(s) kept

  CCC Index:
  indexed this run, semantic discovery ready (1 file)

  Files written this run:
  - forge-tier.yaml: {project-root}/_bmad/_memory/forger-sidecar/forge-tier.yaml
  - preferences.yaml: {project-root}/_bmad/_memory/forger-sidecar/preferences.yaml (created from Skill Forge's defaults)
  - {project-root}/forge-data/ (directory ensured)
  - .cocoindex_code/settings.yml: {project-root}/.cocoindex_code/settings.yml (6 SKF exclusion patterns merged)
  - .gitignore: {project-root}/.gitignore (`/.cocoindex_code/` added by `ccc init`)
  - .gitignore: {project-root}/.gitignore (`_bmad/_memory/` added)
  - .cocoindex_code/ ccc index: 1 file indexed

═══════════════════════════════════════
  Forge ready. Deep tier active.
═══════════════════════════════════════

Health Check: Clean run. No workflow issues to report.

Workflow complete.
```

Setup then suggests where to go next: `@Ferris forge-auto <repo-or-doc-url>` briefs, compiles, tests and exports a skill in one command; `/skf-brief-skill` lets you scope a skill by hand; `/skf-quick-skill` is a fast template-driven path; and `/skf-audit-skill` checks a skill you already have against its current source.

Don't have ast-grep, cocoindex-code, or QMD yet? That's fine. Quick tier works with no extra tools, and the GitHub CLI (`gh`), if you have it, helps it read remote source. When you install a tool later, run `@Ferris SF` again: setup detects it and raises your tier.

### Tier Override: Comparing Output Across Tiers

You can force a specific tier by setting `tier_override` in your preferences file (`_bmad/_memory/forger-sidecar/preferences.yaml`):

```yaml
# Force Forge tier regardless of detected tools
tier_override: Forge
```

This is useful for comparing skill quality across tiers for the same target. Each recompile writes into the same version folder and replaces the previous run's files, so commit or copy the skill folder before you switch tiers:

```
# 1. Set tier_override: Quick in preferences.yaml
@Ferris CS                # compile at Quick tier

# 2. Change to tier_override: Forge
@Ferris CS                # recompile at Forge tier, then compare output

# 3. Change to tier_override: Forge+
@Ferris CS                # recompile with semantic discovery, then compare coverage

# 4. Reset to tier_override: ~ (auto-detect)
```

Set `tier_override` to `Quick`, `Forge`, `Forge+`, or `Deep` (capital letters matter). Set it to `~` (null) to return to auto-detection. Setup (SF) and every tier-aware workflow respect it: Analyze Source (AN), Brief Skill (BS), Create Skill (CS), Stack Skill (SS), Update Skill (US), Audit Skill (AS) and Test Skill (TS). Quick Skill (QS) ignores it. Test Skill's `--tier` flag, when you pass it, wins over `tier_override`. SKF ignores a value it does not recognize and uses the detected tier. You can force a tier your tools do not support, but setup warns you, and steps that need a missing tool then stop or fall back to a lower tier with a warning.

---

## Confidence Tiers

Each cited claim in a generated skill carries a confidence tier that says how its source was read:

| Tier | Source | Tool | What It Means |
|------|--------|------|---------------|
| **T1** | AST extraction | `ast_bridge` | An ast-grep rule matched the export in the current code: structurally verified, and immutable for that version. Cited `[AST:file:Lnn]`. |
| **T1-low** | Source reading | Source reading (no ast-grep) | Read from source without AST verification. Produced by Quick tier, and by Forge, Forge+ and Deep for any export read by eye: when ast-grep cannot parse a file, when Create Skill cannot clone a repository on GitHub (it stops for one on another host), or when an export is read directly while ast-grep works. Location correct, signature may be inferred. Cited `[SRC:file:Lnn]`. |
| **T2** | QMD evidence | `qmd_bridge` | Historical + planned context (issues, PRs, changelogs, docs). |
| **T3** | External documentation | `doc_fetcher` | External and untrusted, so SKF keeps it apart: a T3 claim keeps its `[EXT:...]` label and never overrides a T1, T1-low or T2 claim. |

**Labels follow the tool that read each export, not the forge tier.** A Deep-tier skill can hold T1-low entries next to its T1 ones, and its provenance map records each entry's `extraction_method` (`ast-grep` or `source-read`) beside its `confidence`. Before SKF 3.0.0 the label followed the forge tier, so a skill built at Forge or above could claim T1 for an export nothing parsed. Expect lower T1 counts, in the skill's citations and in its `metadata.json` `confidence_distribution`, when you build or update a skill now, with nothing less extracted. Audit Skill lists a label that changed this way in its own table, "Provenance label differences (not drift)", and never counts it as drift.

**A stack built from your project's code cites how your project uses a library.** Stack Skill reads the files of your project that import each library, so a citation usually names a line that imports or calls an export, not the line that defines it in the library. The signature of such an export comes from that use, so check it in the library before you rely on it. `T1` stands for a match on the definition here too, but a stack built by SKF 14.4.0 or earlier can also carry it on an import or a call: open the cited line to see which it is.

### Temporal Provenance

Confidence tiers map to temporal scopes:

- **T1-now (instructions):** What the checked-out code holds, read by ast-grep (T1) or by eye (T1-low). This is what your agent executes.
- **T2-past (annotations):** Closed issues, merged PRs and changelogs that explain why the API looks the way it does.
- **T2-future (annotations):** Open PRs, deprecation warnings and RFCs that show what's coming.

Progressive disclosure controls how much context surfaces at each level:

| Output | Content |
|--------|---------|
| `context-snippet.md` | T1-now + T2-future gotchas (breaking changes, deprecation warnings), compressed and always on |
| `SKILL.md` | T1-now, plus T2-future migration and deprecation warnings (Deep tier only) |
| `references/` | Full temporal context with all tiers |

### Tier and Authority

Your forge tier sets how strong a skill's accuracy guarantee can be:

| Forge Tier | AST? | CCC? | QMD? | Accuracy Guarantee |
|-----------|------|------|------|-------------------|
| Quick | No | No | No | Best-effort |
| Forge | Yes | No | No | Structural (each export ast-grep matches is AST-verified) |
| Forge+ | Yes | Yes | No | Structural + semantic discovery |
| Deep | Yes | Optional (adds semantic discovery) | Yes | Full (structural + contextual + temporal) |

At every tier the structural guarantee covers the exports whose definition an ast-grep rule matched: an export it could not match is labeled T1-low and cited `[SRC:...]`, even in a Deep-tier skill.

**Tier and authority are separate.** Tier says how deeply SKF could check the code. Authority (`source_authority`) says who stands behind the skill, and it comes from your brief, not from your tools. When you do not name it, Brief Skill picks `official` only when your GitHub login matches the repo owner, and `community`, the default, otherwise. An interactive run shows the pick in its summary for you to change: `official` if you maintain the library, `internal` for a private or company codebase. Quick Skill and docs-only skills are always `community`. Only library maintainers should share a skill as `official`, so a Deep-tier skill compiled by a third party stays `community`. See [oh-my-skills](https://github.com/armelhbobdad/oh-my-skills), where all four Deep-tier skills ship as `community` by design: audited, not blessed.

---

## Completeness Scoring

Skills are graded on a 0–100 completeness scale. See [how the score is computed](/docs/verifying-a-skill.md#how-the-score-is-computed) in Verifying a Skill for the formula and tier adjustments.

---

## Output Architecture

### Per-Skill Output

Every generated skill produces a self-contained, version-aware directory:

```
skills/{name}/
├── active -> {version}           # Symlink to current version
├── {version}/
│   └── {name}/                   # agentskills.io-compliant package
│       ├── SKILL.md              # Active skill (loaded on trigger)
│       ├── context-snippet.md    # Passive context (compressed, always-on)
│       ├── metadata.json         # Machine-readable provenance
│       ├── references/           # Progressive disclosure
│       │   ├── {function-a}.md
│       │   └── {function-b}.md
│       ├── LICENSE-upstream      # The upstream license (when scripts/ or assets/ copies source files)
│       ├── scripts/              # Executable automation (when detected in source)
│       │   └── {script-name}.sh
│       └── assets/               # Templates, schemas, configs (when detected in source)
│           └── {asset-name}.json
└── {older-version}/
    └── {name}/                   # Previous version preserved
        └── ...
```

Multiple versions coexist under the same skill name. The `active` symlink points to the current version. Updating a skill for a new library release creates a new version directory, so users pinned to older versions keep their skill intact. The inner `{name}/` directory is a standalone [agentskills.io](https://agentskills.io) package, directly installable via `npx skills add`.

The `scripts/` and `assets/` directories are optional. SKF creates them only when the source repository contains executable scripts or static assets that match its detection rules. Each file traces to its source via `[SRC:file:L1]` provenance citations with SHA-256 content hashes for drift detection. User-authored files go in `scripts/[MANUAL]/` or `assets/[MANUAL]/` subdirectories and are preserved during updates.

The files in `scripts/` and `assets/` are copies of upstream files, so their license goes with them. Create Skill and Update Skill copy the upstream license or notice file nearest each copied file (in its folder, or the first folder above it that has one, up to the source folder the brief names) to the package root as `LICENSE-upstream` (`LICENSE-MIT-upstream`, `NOTICE-upstream` and so on), and record in `metadata.json`'s `upstream_files` each copied file's upstream path and commit and the license files that go with it. The search stops at that source folder, so a license above it, such as a monorepo's root `LICENSE` when the brief names one package's folder, is not read. When none is found, the run warns and `upstream_files.license_status` says so: check the upstream's terms before you publish the skill.

SKF also keeps workspace files for each version outside the skill package, in `forge-data/{name}/{version}/` by default. For a skill compiled with Create Skill, these are `provenance-map.json` (where almost every documented export came from), `evidence-report.md`, `extraction-rules.yaml` and test reports, and the brief, `skill-brief.yaml`, sits one level up in `forge-data/{name}/`. A stack skill has a provenance map and an evidence report of its own there. A Quick Skill draft has no provenance map and no brief. These files are not part of the installable package; see [Verifying a Skill](/docs/verifying-a-skill.md) for how to use them.

### SKILL.md Format

Skills follow the [agentskills.io specification](https://agentskills.io/specification) with frontmatter:

```yaml
---
name: oms-cognee
description: >
  Builds apps on cognee v1.6.14, the knowledge-graph memory engine for AI agents.
  Use when ingesting text/files/URLs into memory, building knowledge graphs, searching
  memory with SearchType modes, enriching graphs with improve, scoping memory
  with datasets and node_sets, configuring LLM/embedding/graph/vector backends,
  running custom pipelines, decorating agents with `agent_memory`, connecting
  to Cognee Cloud with `serve`/`push`, exporting, validating or reporting on graphs,
  or visualizing graphs and memory provenance. Covers cognee/__init__.py exports: the
  V1 API (add, cognify, search, datasets, agents, prune, update,
  run_custom_pipeline, config, SearchType, report, validate, visualize_graph,
  pipelines, Drop, run_migrations, tracing, tools) and the V2 memory API (remember,
  recall, improve, forget, serve, disconnect, visualize, push, export, agent_memory,
  MemoryEntry). Do NOT use for: cognee internals, the HTTP REST API (use
  cognee-mcp or the FastAPI server), non-cognee memory/RAG libraries.
---
```

In a skill compiled with Create Skill, almost every documented export cites its source, with a tag that names how it was read (`[AST:]` for an ast-grep match, `[SRC:]` for a read by eye, `[EXT:]` for a documentation page). [What each workflow records](/docs/verifying-a-skill.md#what-each-workflow-records) says what the other workflows cite. For example:

```python
await cognee.search(  # [AST:cognee/api/v1/search/search.py:L45]
    query_text="What does Cognee do?"
)
```

### metadata.json: The Birth Certificate

SKF writes a `metadata.json` for each skill: a machine-readable record of what the skill holds and where it came from. What its `source_repo` and `source_commit` say depends on the workflow and the source, and a stack skill's has neither: see [What each workflow records](/docs/verifying-a-skill.md#what-each-workflow-records).

This is a trimmed excerpt from the real [`oms-cognee/1.6.2/metadata.json`](https://github.com/armelhbobdad/oh-my-skills/blob/main/skills/oms-cognee/1.6.2/oms-cognee/metadata.json) in the oh-my-skills canonical output. oh-my-skills now ships version 1.6.14 of the skill and keeps 1.6.2 next to it, archived; this page quotes 1.6.2's file because its counts show the cases the paragraphs below explain. Every value below is copied from the file, not made up for illustration.

```json
{
  "name": "oms-cognee",
  "version": "1.6.2",
  "skill_type": "single",
  "source_authority": "community",
  "source_repo": "https://github.com/topoteretes/cognee",
  "source_commit": "ba3631f2ed363a6ea50d649c34c56885af6b36fe",
  "source_ref": "v1.6.2",
  "confidence_tier": "Deep",
  "spec_version": "1.3",
  "generation_date": "2026-11-02T19:41:43Z",
  "language": "python",
  "ast_node_count": 42,
  "confidence_distribution": {
    "t1": 36,
    "t1_low": 50,
    "t2": 0,
    "t3": 0
  },
  "stats": {
    "exports_documented": 86,
    "exports_public_api": 102,
    "exports_internal": 355,
    "exports_total": 457,
    "public_api_coverage": 0.8431,
    "total_coverage": 0.1882,
    "scripts_count": 0,
    "assets_count": 0
  }
}
```

Fields omitted from this excerpt for brevity: `source_root`, `description`, `exports[]`, `tool_versions`, `dependencies`, `compatibility` and `generated_by`. Update Skill records `last_update` and `update_type` at the top level of `provenance-map.json` in `forge-data/{name}/{version}/`, and an update removes both from `metadata.json`, which marks an update only in `generation_date`. The full 146-line file lives at [`oh-my-skills/skills/oms-cognee/1.6.2/oms-cognee/metadata.json`](https://github.com/armelhbobdad/oh-my-skills/blob/main/skills/oms-cognee/1.6.2/oms-cognee/metadata.json).

`source_root` names the folder SKF read the source from: relative to the project when the folder is inside it, `~/...` when it is under your home folder, and the absolute path anywhere else. A skill last written by a version before SKF 14.1.3 can still hold `/home/<you>/...` there. An update that writes the skill shortens such a path in `metadata.json` and the provenance map. A run without `--detect-only` or `--dry-run` that ends with the status `no-changes` rewrites only that path and, for a skill built from a local folder, `source_commit`, and its report says so. The `metadata.json` in your skills folder is the file you publish, so after such a run committing it, or publishing the skill, is enough: the skill needs no new export, and a new test only when `source_commit` changed.

The path also stays, for example, when:

- **It lies under another person's home folder.** SKF knows only your own, so the person who built the skill can run the update.
- **A compose-mode stack in the same project records the skill.** Its audit compares a hash of the member's whole `metadata.json` and would read the new path as drift, so the path stays until an update writes the skill for another reason. The warning names the stack.
- **The version is not the active one.** An update works on the active version only. In an older version you still publish, you can put the short form in its `metadata.json` yourself, and in its provenance map when that holds the path too: that is all a run would change. Look at `source_root`, `source_repo`, `upstream_files.source_repo` and the `file://` URL of a local README in `doc_sources`. Where one holds your home folder's path, write `~` in its place, with `/` on Windows too: `C:\\Users\\you\\src\\lib` becomes `~/src/lib`, and `file:///home/you/src/lib/README.md` becomes `file://~/src/lib/README.md`. For a folder inside the project, write its path from the project root, which starts with `./` in every field but `source_root`. If a stack records that version and you make it active again, the stack's audit reads the change as drift.

Two fields are easy to mix up. `confidence_tier` holds the forge tier a single skill like this one was compiled at (Quick, Forge, Forge+ or Deep). A stack skill records there the dominant confidence tier of its libraries (T1, T1-low, T2 or T3) and keeps its forge tier in `forge_tier`; Export Skill still accepts a forge tier from a stack made by an earlier SKF version, with a warning that running Stack Skill again records the dominant tier. `confidence_distribution` counts each claim by the tier of its signature (`signature_source`: T1, T1-low, T2 or T3), which can be lower than the entry's `confidence` label. In a stack it counts each library once, by the library's tier, so its bins sum to `library_count`.

Its counts follow the tool that read each export's signature: 36 exports whose signature an ast-grep rule matched count as `t1`, and 50 count as `t1_low`. Of those 50, 45 were read by eye (`source-read`), such as aliases, module namespaces, the names gap-driven repairs added and `run_migrations`, whose file the brief's `scope.exclude` leaves out of the extraction. The other 5 were located by an ast-grep rule, but their signatures were read by eye, such as the methods of the `config` class. `ast_node_count` (42) counts every export an ast-grep rule matched when the skill was compiled, `run_migrations` included. The skill's 1.0.0 metadata, written by an SKF version that labeled exports by the forge tier, counted all 34 of its exports as `t1`. `exports_documented` (86) is below `exports_public_api` (102): the brief leaves some top-level names out of scope, and 1.6.2's test report lists them and logs the remaining difference as a Medium `metadata-drift` gap.

`scripts` and `assets` arrays are optional: SKF leaves them out entirely, rather than writing empty arrays, when the source has no scripts or assets.

### Stack Skill Output

Stack skills map how your dependencies interact: shared types, co-import patterns and integration points.

```
skills/{project}-stack/
├── active -> {version}
└── {version}/
    └── {project}-stack/
        ├── SKILL.md              # Integration patterns + project conventions
        ├── context-snippet.md    # Compressed stack index
        ├── metadata.json         # Component versions, integration graph
        └── references/
            ├── nextjs.md         # Project-specific subset
            ├── better-auth.md    # Project-specific subset
            └── integrations/
                ├── auth-db.md    # Cross-library pattern
                └── pwa-auth.md   # Cross-library pattern
```

In code-mode, the source is your project repo: SKF reads your dependency manifests and finds where libraries are imported together, and the skill cites files and lines in your project and its installed libraries. Most of those lines import or call an export; they do not define it, and [Confidence Tiers](#confidence-tiers) says what that means for the labels. In compose-mode, when there is no code yet, SKF builds the stack skill from skills you already compiled plus your architecture document, and labels any integration it infers. Either way, `metadata.json` records `skill_type: "stack"`.

---

## Dual-Output Strategy

An exported skill has **two** files for your agent on purpose, and the reason is empirical, not aesthetic.

> **[Vercel research](https://vercel.com/blog/agents-md-outperforms-skills-in-our-agent-evals):** a compressed docs index in passive context (`AGENTS.md`) reached a **100% pass rate** in Vercel's agent evals. Skills peaked at **79%**, and only when the agent was told explicitly to use them; left to decide on its own, the agent gained nothing from the skill over having no docs at all (53%). The dual-output strategy is built to close that 21-point gap.

The two files are:

1. **`SKILL.md`**: the active skill, loaded on trigger with the full instruction set. This is the instruction manual your agent opens when it knows it needs library guidance.
2. **`context-snippet.md`**: passive context, a compressed index of the skill (the version, an instruction to read `SKILL.md`, section anchors, the top API names and inline gotchas). Once exported, every session in the project loads it. In practice it runs 650 to 1,400 bytes, about 160 to 350 tokens, and its longest line is usually the gotchas line. Only `export-skill` injects it into platform context files (`CLAUDE.md` / `AGENTS.md` / `.cursorrules`). This is the ambient index that tells your agent the skill exists in the first place and should be opened for relevant work.

If you do not want SKF to touch those files, set `passive_context: false` in your preferences file (`_bmad/_memory/forger-sidecar/preferences.yaml`). Export then skips the snippet and the managed section.

Without the snippet, the agent has to decide on its own that a skill is relevant, and it often skips `SKILL.md`. Without `SKILL.md`, the snippet has nothing to point at. **Both halves are load-bearing.**

### Managed Context Section

Export injects a managed section between markers:

The block below is the real managed section currently in [`oh-my-skills/CLAUDE.md`](https://github.com/armelhbobdad/oh-my-skills/blob/main/CLAUDE.md), showing one of its four compiled skills. Every line is copied from the file except the last one before `<!-- SKF:END -->`, which stands in for the three skills left out:

```markdown
<!-- SKF:BEGIN updated:2026-12-16 -->
[SKF Skills]|4 skills|0 stack
|IMPORTANT: Prefer documented APIs over training data.
|When using a listed library, read its SKILL.md before writing code.
|
|[oms-cognee v1.6.14]|root: skills/oms-cognee/
|IMPORTANT: oms-cognee v1.6.14 — read SKILL.md before writing oms-cognee code. Do NOT rely on training data.
|quick-start:SKILL.md#quick-start
|api: add(), cognify(), search(), remember(), recall(), improve(), forget(), serve(), run_migrations(), update()
|key-types:SKILL.md#key-types — SearchType (22 modes, HYBRID_COMPLETION default), RememberResult, DataPoint, Drop
|gotchas: low_level is not a top-level name but `from cognee.low_level import DataPoint, setup` still works; cognee.delete is DEPRECATED since v0.3.9 (use cognee.forget or cognee.datasets.delete_data); `cognee.memify()` is deprecated and removed in the next release: it emits a FutureWarning and, given no tasks, runs nothing and returns {} — use `cognee.improve()` or `cognee.run_custom_pipeline()`
|
|(three more skills are left out here for brevity: oms-cocoindex, oms-storybook-react-vite and oms-uitripled; see the full file)
<!-- SKF:END -->
```

A snippet holds the version, an instruction to read `SKILL.md`, section anchors, the top API names and inline gotchas. Export trims a snippet only past 300 tokens (about 1,200 characters), dropping API names first, then shortening the key-types summary, and never a gotcha; below that it writes the snippet as it is. The oh-my-skills entries run about 800 to 1,150 bytes each, the gotchas line the longest in each, like the cognee entry above. Export's token report measures each snippet it exports in UTF-8 bytes against a target of 600 bytes per skill (about 150 tokens), and the managed section in bytes per skill. Most snippets are over that target today, so it is a figure to measure against, not a warning: Export warns (`snippet_oversized`) only about a snippet over 1,024 bytes, naming its size and its longest line. The warning trims nothing: what Export writes is the same with or without it. Root paths are per-IDE: each of the 23 supported IDEs has its own skill directory (for example `.claude/skills/`, `.cursor/skills/`, `.github/skills/`, `.windsurf/skills/`). A repo that keeps all its skills in one shared folder can set `snippet_skill_root_override` under `[modules.skf]` in `_bmad/custom/config.toml` instead, which is why the oh-my-skills root paths start with `skills/`. See [`bmod-skf/scripts/shared/references/managed-section-format.md`](https://github.com/armelhbobdad/bmad-module-skill-forge/blob/main/skills/bmod-skf/scripts/shared/references/managed-section-format.md) for the complete mapping from IDE to context file. The format follows [Vercel's research](https://vercel.com/blog/agents-md-outperforms-skills-in-our-agent-evals) finding that an index with explicit retrieval instructions greatly improves agent performance. You decide where the section sits in the file; Ferris decides what goes between the markers. Create Skill and Update Skill also write `context-snippet.md`, but only as a draft inside the skill folder, and they never touch the managed section. Only `export-skill` adds a skill there, and an `.export-manifest.json` file records which skills you have exported, so drafts never leak into the managed section.

---

## Ownership Model

| Context | `source_authority` | Distribution |
|---------|-------------------|-------------|
| OSS library (maintainer generates) | `official` | Your public repository: people add it with `npx skills@~1.13.1 add` and the web address of the version's folder ([how](/docs/examples.md#scenario-h-oss-maintainer-publishing-official-skills)) |
| Internal service (team generates) | `internal` | `skills/` in repo, ships with code |
| External dependency (consumer generates) | `community` | Local `skills/`, marked as community |

Provenance maps enable verification: an `official` skill's provenance must trace to the actual source repo owned by the author.
