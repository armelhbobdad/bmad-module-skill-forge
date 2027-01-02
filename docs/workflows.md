---
title: Workflows
description: All 15 SKF workflows with commands, steps, and connection diagram
---

Trigger workflows by typing commands to [Ferris](/docs/agents.md). See [Concepts](/docs/concepts.md) for definitions.

Each workflow is also a skill you can run directly, without Ferris: `/skf-init-forge` (SF), `/skf-brief-skill` (BS), `/skf-create-skill` (CS), `/skf-update-skill` (US), `/skf-quick-skill` (QS), `/skf-create-stack-skill` (SS), `/skf-analyze-source` (AN), `/skf-audit-skill` (AS), `/skf-test-skill` (TS), `/skf-verify-stack` (VS), `/skf-refine-architecture` (RA), `/skf-export-skill` (EX), `/skf-rename-skill` (RS), `/skf-drop-skill` (DS) and `/skf-campaign` (campaign).

> Already using BMAD? See [BMAD Synergy](/docs/bmad-synergy.md) for when to invoke each SKF workflow alongside the BMAD Method's agents and modules such as TEA and Toolsmith.

---

## Core Workflows

### Setup Forge (SF)

**Command:** `@Ferris SF`

**Purpose:** Initialize the forge environment: detect tools (ast-grep, ccc, gh, qmd), set the capability tier, index the project in CCC when ccc is installed and the tier is Forge+ or Deep (at Quick and Forge, which use no ccc index, it runs no `ccc init` and builds no index), and check QMD collection health (Deep). The tier follows the tools you have: Quick needs none, Forge needs ast-grep, Forge+ needs ast-grep and ccc, and Deep needs ast-grep, gh and qmd. Each of these tools counts only at its minimum version or newer (the minimums are in [`skills/bmod-skf/scripts/shared/tool-requirements.yaml`](https://github.com/armelhbobdad/bmad-module-skill-forge/blob/main/skills/bmod-skf/scripts/shared/tool-requirements.yaml)), so an ast-grep older than 0.45.3 leaves you at Quick. A tool below its minimum gets an upgrade line in FORGE STATUS and a `tool_below_minimum` warning in `SKF_SETUP_RESULT_JSON`. On Deep tier, FORGE STATUS also names each registered QMD collection that holds no indexed files, so Deep-tier searches find nothing in it, and says how to clear it unless its folder is in another project or another checkout, such as a git worktree inside yours. It also names each collection Brief Skill or Create Skill marked `pending` whose listing in QMD gives no file count. For a marked collection QMD lists files for, Setup runs `qmd embed -c <name>`, which loads the embedding model (up to 5 minutes for each collection, 8 minutes in all, and Setup says so before it starts), and clears the mark only when that embed finishes; otherwise the collection stays pending. FORGE STATUS names the marks it cleared and the ones that stay. Setup removes none of these collections. A `--headless` or `--quiet` run lists each empty collection in the envelope's `warnings` as `qmd_collection_empty: <name> (<cause>)`, with the cause `folder missing`, `folder present`, `folder in another project` or `folder unknown`, and each such pending one as `qmd_collection_pending: <name>`.

**When to Use:** First time using SKF in a project. Run it again after you install, upgrade or remove one of these tools, so SKF picks up the new tier.

**Key Steps:** Detect tools + Determine tier → CCC index check (when ccc is installed; Quick and Forge build no index) → Write forge-tier.yaml → QMD + CCC registry hygiene (QMD at Deep, CCC whenever ccc is installed) → Status report

**Flags:**

- `--require-tier=<Quick|Forge|Forge+|Deep>` (or `--require-tier <tier>`): stop early in CI when the detected tier is not enough. The value must be one of the four tier names exactly, capitals included. Any other value, such as `deep`, is no miss: setup halts before it probes a tool, with a reason that names the valid tiers (and suggests `Deep` for `deep`), and a `--headless` or `--quiet` run ends `blocked` with `error.phase` `step 1:detect-tools`. SKF checks the tools the requested tier needs, not the tier names, so Deep does not count as Forge+ (Deep does not need ccc). On a miss the workflow halts without running the health check. A miss also skips a due ccc index build (the envelope's `ccc_index.status` is `"skipped"`) and the registry cleanup, so it removes no QMD collection, even under `--orphan-action=remove`. Interactive runs show a "REQUIRED TIER NOT MET" block; `--headless` and `--quiet` runs show only the envelope, with `status: "tier_failure"`. Pipelines branch on the envelope's `status` field, which is `tier_failure` for a miss.
- `--orphan-action=<keep|remove>`: answer the question about removing orphaned QMD collections without a prompt, even outside `--headless`. Without it, `--headless`, `--quiet` and `headless_mode: true` in your forge preferences keep the orphaned collections. Any other value halts the run before setup does anything (`error.phase` `on-activation:orphan-action-invalid`).
- `--ccc-skip-index`: skip building the CCC index (at Forge+ or Deep tier the envelope's `ccc_index.status` becomes `"skipped"`; at Quick or Forge, which build no index anyway, it is `"none"` when there is no `.cocoindex_code/settings.yml`; an index an earlier Forge+ or Deep run built keeps its record while it is still current and the run left settings.yml as it was, and otherwise the status is `"skipped"`, the run only keeping the exclusions of the existing settings.yml current). At Forge+ or Deep, SKF still prepares the ccc settings and keeps its exclusions current, which runs `ccc init` when `.cocoindex_code/settings.yml` is missing. `ccc init` creates `.cocoindex_code/`, and a ccc plugin or hook in your agent that runs `ccc index` whenever that folder exists (the cocoindex-code agent plugin does, at session start and after each edit) takes it as the go-ahead to index the project anyway: the envelope's `warnings` then hold `ccc_project_initialized` (when `ccc init` created the folder), and deleting `.cocoindex_code/`, with the settings.yml in it, keeps the project unindexed until the next setup run. Use it to refresh the detected tier quickly without paying for a full re-index, or to see a first index's size before anything is built.
- `--quiet`: an alias of `--headless`, for pipelines and expert re-runs, and a forger pipeline runs setup the same way. The `SKF_SETUP_RESULT_JSON` envelope replaces the FORGE STATUS banner, the run skips the health check, and the orphan question keeps orphaned collections instead of asking (recorded as `quiet-default` in the envelope's `warnings`).
- `--headless` / `-H`: see [Headless Mode](#headless-mode) below. For `/skf-init-forge`, `--headless` prints a single-line `SKF_SETUP_RESULT_JSON: {…}` envelope to stdout in place of the status banner, and the run skips the health check. The envelope follows a fixed schema: `status` is the field to branch on, and it also carries `tier`, `previous_tier`, `tier_changed`, `tools`, `tools_added`/`removed`, `files_written`, `warnings` and `error`. `files_written` lists `forge-tier.yaml`, then each of `preferences.yaml` (created from Skill Forge's defaults when the sidecar had none), `settings.yml`, `.gitignore` (a `_bmad/_memory/` or `/.cocoindex_code/` line added) and `ccc_index` that the run wrote. `tool_versions` gives the version setup found for each of `ast_grep`, `gh_cli`, `qmd`, `ccc`, `git` and `uv`, such as `"0.51.3"`, or `null` for a tool it did not find or whose version it could not read. On a first run `previous_tier` is `null` and `tier_changed` is `false`: there is no earlier tier to change from, so read `tools_added`, which then lists every tool found. Among the `warnings`, `ccc_embedder_remote: <provider> <model>` means ccc's `global_settings.yml` names an embedder other than a local `sentence-transformers` model, so the code ccc indexes can go to a hosted API, and `ccc_index_large: about <n> files in the first index, built this run` means the project's first ccc index covers 1000 files or more (setup counts it only at Forge+ or Deep, the tiers where it builds one). It ends `..., the build failed this run` when that `ccc index` failed (part of the project may already be embedded) and `..., not built yet` on a `--ccc-skip-index` run or one that missed `--require-tier`; it reads `at least <n>` when setup's count stopped early, at 100,000 files or after 10 seconds. A headless run never stops to ask before it builds a first index, so run it once with `--ccc-skip-index` to get that count before anything is built (unless a ccc plugin or hook builds it first, as `--ccc-skip-index` above says). Everything a pipeline needs is on that one line, and it is the run's final message, so it is all `claude -p` prints.

**Agent:** Ferris (Architect mode)

---

### Brief Skill (BS)

**Command:** `@Ferris BS`

**Purpose:** Scope and design a skill through guided discovery.

**When to Use:** Before `Create Skill` when you want maximum control over what gets compiled.

**Key Steps:** Gather intent → Analyze target → Define scope → Confirm brief → Write skill-brief.yaml

**Target:** The interactive target prompt takes a GitHub URL or a local path, and also a package name or its registry page (`zod`, `requests==2.31.0`, or an npmjs.com, pypi.org or crates.io URL). Brief Skill resolves a package to the GitHub repository it is published from, lists every candidate when the name may belong to more than one project, and pre-fills `target_version` from a pinned version such as `==2.31.0`. A partial pin such as `react@18` is not kept: Brief Skill names it and asks for the full version, or a blank answer to auto-detect it. Name the target when you start the skill, as in `@Ferris BS https://github.com/colinhacks/zod`, and Brief Skill skips the target prompt. A headless run, such as the one the `forge` pipeline starts, still needs a URL or a path.

**The brief file.** Brief Skill writes `forge-data/<name>/skill-brief.yaml`. You can edit it before Create Skill runs. The fields you are most likely to change:

- `name`: the skill's folder name, in kebab-case.
- `source_repo`: a GitHub URL or local path. Set `source_type: docs-only` and list `doc_urls` to build from documentation instead.
- `target_version` pins a version of a remote repository, at Forge tier and above, and at Quick tier when it is on another host than GitHub; for a GitHub repository at Quick tier, and for a local folder, it only labels the skill (see [Version Pinning](/docs/concepts.md#version-pinning)). `target_ref` names the exact tag or branch when the tags do not match the version.
- `scope.type` (`full-library`, `specific-modules`, `public-api`, `component-library`, `reference-app` or `docs-only`), with `scope.include` and `scope.exclude` globs.
- `scope.coverage_surface: command` has Test Skill score a CLI skill on the commands its source declares instead of its exports (`export` keeps the exports even where they count no name). Leave it out to keep the export score, with the command score shown beside it.
- `description`: one to three sentences that must contain the words `Use when`. A headless run composes it from `intent`, else from the GitHub repository's description; without either, `skf-compose-description.py` seeds it from a local target's own manifest description (`package.json`, `pyproject.toml`, `Cargo.toml` and the other manifests SKF reads a version from: the manifest of `language_hint`, else the only one with a description, never one marked private or unpublished nor a template's placeholder), else the first sentence of its README after the title, else another manifest's description, and adds `Use when working with <name>.`, else writes `The <name> skill, from <target>. Use when working with code or content from <target>.`. Since none of these is your words, the run records a warning that names where the description came from. The same helper then checks the description: the `Use when` clause, 50 to 1,024 characters counted as SKF Skill Check counts them (in UTF-16 units, so an emoji counts two), and no angle brackets.
- `source_authority`: when you do not name it, Brief Skill picks `official` if your GitHub login matches the repo owner, and `community` otherwise. Set `official` only if you maintain the library, or `internal` for your team's own code.
- `scripts_intent` and `assets_intent`: `detect` (the default), `none`, or a short description of what you expect.

**Agent:** Ferris (Architect mode)

---

### Create Skill (CS)

**Command:** `@Ferris CS`

**Purpose:** Compile a skill from a brief. Supports `--batch` for multiple briefs.

**When to Use:** After Brief Skill, or with an existing skill-brief.yaml.

**Key Steps:** Load brief → Extract (AST + scripts/assets) → QMD enrich (Deep) → Compile → Doc sources → Auto-shard → Doc-rot → Validate (SKF Skill Check; Tessl Review when you opt in) → Generate

**Which brief:** Name the brief by its path or by the skill's name. With no brief path, skill name or `--batch`, CS loads the only brief in `forge_data_folder` and names it in its opening banner. When the folder holds several, an interactive run asks which one to compile, and a headless run stops with exit `2` (`brief-missing`), naming them.

**Batch mode:** The paths after `--batch` name `skill-brief.yaml` files or folders of briefs; with no path, CS takes the briefs in `forge_data_folder`. Every brief is validated before the first one compiles, and the plan lists the briefs to compile and each refused brief: one that fails the brief schema, with the validator's first message, or one whose `name` an earlier brief of the batch already has. A HARD HALT ends only its own brief. In an interactive batch, the extraction review stops a brief only when it shows the zero-export warning (no export found, or every one off the public surface, and no `doc_urls` in the brief) or the head-cap warning; any other extraction goes on by itself, recorded in the evidence report's Auto-Decisions table (a docs-only brief has no extraction review). The batch writes `create-skill-batch-<timestamp>.json` and `create-skill-batch-latest.json` under `<skills_output_folder>/_batch/` and exits with the highest exit code among its briefs, `0` when every brief finished. Its result is the file its `batch_summary` event's `summary_path` names: the `-latest.json` copy holds the last batch summary written, which may be another batch's. Run again with the same briefs, a batch that an ended session left goes on where it stopped.

**Documentation pages:** CS fetches each `doc_urls` page with the web tool your environment has. When a page is a documentation root with little API content of its own, as on many Mintlify, Docusaurus, ReadTheDocs and GitBook sites, CS also fetches its subpages, looking in the cheapest place first: it reads the site's `robots.txt` once, tries `llms-full.txt` and then `llms.txt` in the docs folder, then at the host root, and reads the sitemap only when no llms file is used (the docs folder's `sitemap.xml` and up to five that `robots.txt` names, or a map your fetch tool makes, such as Firecrawl's). The docs folder is the root URL's path read as a folder, unless its last segment is a page such as `index.html`, whose folder it then is: `https://docs.example.com/introduction` gives the folder `/introduction/`, and `https://docs.example.com/docs/index.html` gives `/docs/`. A host-root llms file is used only when the pages it links to on the site all sit under the docs folder, so another corpus there, such as a blog's, is not taken for the docs. So when the site's `llms.txt` covers the whole docs, give the site's root, such as `https://docs.example.com/`, as the doc URL, not an introduction page under it. A used `llms-full.txt`, at most 512 KiB, holds the whole docs and is kept as the root's one subpage. Otherwise CS fetches up to 10 of the subpages most relevant to the skill's API, 4 at a time, and takes as a subpage no page on the docs host that its `robots.txt` disallows for your fetch tool's user agent (else for `*`). A crawl, which CS uses only when no llms file is used and no map or sitemap is found, still reads every page it reaches before those are dropped. Each page is cited `[EXT:<url>]`.

**Halts:** CS checks that `uv` is on your PATH as it starts, and stops with exit `3` (`helper-missing`, phase `on-activation:runtime`) when it is missing, before it writes anything, under `--batch` too. Its result emitter runs through `uv` as well, so that halt shows its message alone, with no result line.

**Safety:** Writes a version only into a skill folder SKF generated, or a new one. When `skills_output_folder` already holds a folder with the skill's name that SKF did not generate, or a version folder SKF did not generate, it stops before writing anything (`not-skf-output`); an SKF skill still in the old flat layout stops with `flat-layout` until `@Ferris TS` moves it. Set a different `name` in the brief to create the skill beside a folder SKF did not generate.

**Agent:** Ferris (Architect mode)

---

### Update Skill (US)

**Command:** `@Ferris US`

**Purpose:** Regenerates the skill while preserving `[MANUAL]` sections.

**When to Use:** After source code changes when an existing skill needs updating.

**Key Steps:** Load existing → Fetch the source at the skill's ref → Detect changes (incl. scripts/assets) → Re-extract → Merge (preserve MANUAL) → Write and validate (records the commit it read) → Report

**Source:** For a skill built from a remote repository, Update Skill reads the commit the skill's `source_ref` (a tag, a branch or the default branch) points to now, in a checkout of its own, and records that commit as the skill's `source_commit` when it writes. Pass `--target-ref <tag|branch|HEAD|commit>` to move the skill to another ref, such as a newer release, or to one exact commit (give the full 40-character hash). `--detect-only` and `--dry-run` read the same way and write nothing. A skill built from a local folder is read as that folder stands. When that folder is in a git repository, the update records the commit the folder was on as the skill's `source_commit`, so the next Test Skill run compares against that commit. In a local folder, in git or not, a changed file that holds no code, such as a README, a licence or a lock file, does not count as a change by itself, unless the skill cites it or was made from a file of that kind. A gap-driven run (`--from-test-report`) reads the commit the skill is pinned to and keeps it. When that folder has moved, pass `--source-root <path>`: Update Skill reads the source there, warns `source-root-overridden`, and records the new folder in `metadata.json` when it writes, so later runs read it too.

**Versions:** An update that writes produces a new version of the skill, in a folder of its own beside the previous version, which stays unchanged. For a skill built from a remote repository, the new version is the source's version when that is higher; otherwise it is the next patch version. The source's version is the one its version file states, where a release-time placeholder such as `0.0.0` or `999.0.0`, or a version with a space or a character a shell acts on, such as `$`, states none; when no file states one and the update reads a tag, such as `--target-ref v1.4.0`, it is the version the tag's name gives (`1.4.0`). A docs-only skill has no source to read a version from: its new version is the release you pass with `--target-version <version>`, a full version such as `2.4.0`, else the version its skill brief names (`target_version`, else `version`), when that is higher; otherwise it too takes the next patch version. A value that is not a full version stops the run `blocked` (`error.phase` `init:target-version`), the flag stops a skill built from source code with `target-version-needs-docs-only`, and a gap-driven run ignores it with a warning. `active` then points at the new version, and the next update starts from it, exported or not. Update Skill stops rather than overwrite a version that already exists. A version folder that holds no skill, such as one emptied by hand that `active` still names, is skipped instead: the update writes the next patch version and warns `version-folder-skipped`. A gap-driven run updates the current version in place.

**Modes:** By default, Update Skill compares the skill with its source and rebuilds what changed. To repair the gaps a failed test found, run `@Ferris US <name> --from-test-report`: it reads the newest test report, repairs the gaps it routes at the skill's pinned commit, and lists each other gap with the reason, such as a `Missing command` gap, which you document by hand. It routes each gap by its category, so a missing export, which Test Skill rates Medium, is still re-extracted from the files its remediation names, never from one the skill brief's scope leaves out. A default run first looks for an unconsumed test report: a failed or pass-with-drift report newer than the skill that no repair has applied. It then offers to repair that report's gaps (`[G]`) or to check the source for changes (`[S]`), and a headless run checks the source and adds an `unconsumed-test-report` warning. For a FAIL a cap forced, it names the cap and offers `[S]` first, since no skill edit lifts a cap: restore the tooling the cap names and test again. Stack skills are not updated here. Update Skill sends you to `@Ferris SS` to rebuild the stack.

**No change:** A run that ends with the status `no-changes` writes no new version. For a skill built from a local folder, it still records the folder's commit in the version you have, so Test Skill can run there, and its report says why when the recorded commit has to stay. It also shortens a source path that an older SKF recorded with your home folder's name (see [The Skill Model](/docs/skill-model.md#metadatajson-the-birth-certificate)).

**Preview:** `--detect-only` lists the changes and stops. `--dry-run` also re-extracts and shows what would change. Neither writes anything.

**Headless:** A headless run needs the skill's name or folder path as its argument: without one it stops `blocked` before it reads anything (`error.phase` `init:skill-name`, with an `error.reason` that starts `input-missing`). A skill with no `provenance-map.json`, such as one made by Quick Skill, needs a full rebuild. A headless run stops with `blocked` there unless you pass `--allow-degraded`. `--from-test-report` needs the map, interactive or headless: without one it stops `blocked` before any gate, so run a normal update first, which offers the rebuild and writes the map, then re-run Test Skill. It also needs a finished test report: without one a headless run stops `blocked` before it takes the run lock (`error.phase` `init:test-report`, with an `error.reason` that starts `input-missing`), so run Test Skill first or re-run without the flag, while an interactive run warns `test-report-missing` and checks the source for changes. Files outside the skill's scope that a headless run finds, such as a new AI documentation file, are left for a person: the run records each one as `deferred-headless` in the skill brief, and the next interactive run asks about it. A normal or gap-driven run that finds no change still writes its result files and runs `on_complete`, with the status `no-changes`. A docs-only update that could compare none of the skill's documents, because each one failed to fetch or `metadata.json` tracks none, stops `blocked` instead (`error.phase` `detect-changes:doc-hashes`), interactive or headless, `--detect-only` and `--dry-run` included, and one that compared some and found no change says in its report how many of the tracked documents match their recorded hashes and how many could not be checked. A normal run whose source is unchanged but whose `context-snippet.md` holds a `|gotchas:` value that joins several pitfalls, which a later export would drop, goes on instead when SKILL.md still states, with a citation, one of those pitfalls that is not yet a gotcha of its own: it restates each such pitfall in SKILL.md as a gotchas bullet and writes a new version with the status `success`, while `--detect-only` and `--dry-run` write nothing and warn `gotchas-not-restated`. In the `SKF_UPDATE_RESULT_JSON` line, `skf_update.status` values `success`, `no-changes`, `detect-only` and `dry-run` all mean the run went fine. A headless run whose emitter refused its result line for good ends on a `halted-for-write-failure` line instead, with `error.phase` `report:result-contract` and an `error.reason` that starts `result-contract-not-written`, and nothing it wrote is undone.

**Agent:** Ferris (Surgeon mode)

---

## Feature Workflows

### Quick Skill (QS)

**Command:** `@Ferris QS <package-or-url>` or `@Ferris QS <package-or-url>@<version>`

**Purpose:** Brief-less fast skill with package-to-repo resolution.

**Note:** QS ignores your forge tier. Every Quick Skill is built the Quick-tier way (its `metadata.json` records `confidence_tier: "Quick"` and `source_authority: "community"`) and uses none of ast-grep, CCC or QMD, even when your forge is set to Forge+ or Deep. For a skill built at your forge tier, use `BS → CS`, `forge`, or `forge-auto`. See [Skill Model](/docs/skill-model.md).

**When to Use:** When you need a skill quickly, with no brief. Accepts package names, a package's npm, PyPI or crates.io page, GitHub URLs, or a Go module path (`go.uber.org/zap`, or its `pkg.go.dev` page) whose own host names a GitHub repository. A path or page of one package, such as `cloud.google.com/go/storage`, gives a skill of that package's folder. When the repository has no folder of the whole path, QS leaves out a major version in it (such as `v5`); when it has none of these folders, QS reads the whole repository and records a warning. With no version given, QS reads the default branch. When it left a major version out of the path as above, it then records a warning if the `go.mod` at the repository's root, or in the folder it reads, names another one. A path on github.com gives the whole repository: for one folder of it, give its `pkg.go.dev` page or a `/tree/<ref>/<folder>` URL. Append `@version` to target a specific version (for example `@Ferris QS cognee@1.6.14`). For a Go module path, QS looks for the tag of the package's own module first, such as `service/s3/v1.50.0`. When the repository has no tag for that version, an interactive run lists the nearest tags and offers to build from one of them, to drop the version and build from the default branch (or from the branch a `/tree/` URL names), or to cancel; a headless run stops with exit `3` (`resolution-failure`). A `pkg.go.dev` page can show the version of a commit, `v0.0.0-<time>-<commit>`, which has no tag: when a package, a `?` or a `#` follows it, QS records a warning and reads the default branch. With nothing after it, QS looks for its tag as for any version, finds none, and a headless run stops. Quick Skill compiles one target per run, so an input that names several packages or URLs, such as `lodash axios zod`, is pointed at `--batch <file>`.

**Package names:** QS looks a package name up on every registry of npm, PyPI and crates.io; a JavaScript, TypeScript, Python or Rust language hint asks only that language's registry. When none gives a GitHub repository and the package's own entry names one on another host, QS stops, shows that address and makes no web search (a headless run exits with `3`). When more than one registry answers and at least one gives a GitHub repository, an interactive run lists every candidate and asks which project to build, or takes another GitHub URL. A headless run keeps the first registry's pick (npm, then PyPI, then crates.io) and records an `also_found_in` warning in its result envelope. Both name the address of a project on another host; a skill of that one takes Brief Skill on a local clone. When a registry does not answer in time and only one other holds the name and gives a GitHub repository, QS builds that one and records a `registry_not_read` warning that names the silent registry. To build another candidate, pass its GitHub URL, its registry page URL or a language hint (`language=` on a batch line).

**Key Steps:** Resolve target → Ecosystem check (skipped until agentskills.io offers a registry API) → Quick extract → Compile → Write and validate → Finalize

**Skills modules:** Quick Skill also recognizes a repository that ships agent skills rather than code, such as a BMAD module or a plain Agent Skills package (`repo_shape: skills-module`). It reads each skill's `SKILL.md` frontmatter and the module's `module-help.csv` when there is one, lists the skill names and menu codes as the skill's Key Exports and in the `exports` of its `metadata.json`, and takes Usage Patterns from the `module-help.csv` rows. The skills come from the folder your scope hint names (`--scope-hint <path>`, or `scope=<path>` on a batch line). Without one, they come from the repository root or a top-level folder that holds `module.yaml` or `module-help.csv`, or from a folder of skill folders when the repository root has no package manifest, or one that publishes no code, so a library that ships an agent skill beside its code stays a library. When a run that stays a library finds no exports but the repository holds skill folders, its extraction note names the folder to re-run with as the scope hint. A repository of skills written in Markdown alone, with no code, is built as a skills module with the language `markdown`.

**Languages:** When SKF's language detector finds more than one language in the repository, an interactive run lists them, numbered, and offers `[C]` to keep the first, `[2]` to `[n]` to use that one, or `[A]` to abort (exit `3`). A headless run keeps the first and records the choice. A language hint (`--language-hint`, or `language=` on a batch line) sets the language and skips the question.

**Headless / batch flags:**

- `--headless` / `-H`: auto-proceed through every confirmation gate with its documented default, print structured progress events to stderr, and exit with stable codes (see [Headless Mode](#headless-mode))
- `--batch <file>`: process several targets from a text file in sequence (one target per line; `#` comments and the per-line modifiers `language=<lang>` and `scope=<path>` are supported). Implies `--headless`.
- `--fail-fast`: only with `--batch`. Stop the whole batch at the first failed target instead of recording the failure and moving on.

**Per-target overrides** (`--skip-snippet` and `--no-active-pointer` also apply to every target in `--batch`):

- `--language-hint <lang>`: set the language, with no detection and no multi-language gate (a batch line's `language=` does the same). Single-target runs only.
- `--scope-hint <path>`: the folder to read the entry points or skill folders from (a batch line's `scope=` does the same). Single-target runs only.
- `--description "<string>"`: replace the LLM-derived description used in the `SKILL.md` frontmatter and `metadata.json`. Quick Skill uses it as written (each angle bracket written as a curly brace, since no skill can carry one), so give it a `Use when` clause and at least 50 characters, or SKF Skill Check takes 15 points off the skill's score for each one missing (an interactive run says so at the compile review). An empty, blank or over-1024-character one is not used: Quick Skill writes the description itself and records a warning that says why. Single-target runs only.
- `--exports "name1,name2,..."`: replace the extracted export list (comma-separated). Single-target runs only.
- `--skip-snippet`: skip writing `context-snippet.md`
- `--no-active-pointer`: leave the `active` pointer where it is at the end of the run (the files still land in `{skill_package}`)

`--description` and `--exports` do not combine with `--batch`, because one description or export list cannot fit every target: such a run stops before its first target with exit `2` (`input-invalid`) and writes no batch summary. To give a target its own description or export list, run it on its own. `--language-hint` and `--scope-hint` are refused with `--batch` too (exit `2`, `input-invalid`): put `language=` or `scope=` on the batch line instead.

**Safety:** Writes a version only into a skill folder SKF generated, or a new one; otherwise it stops with exit `9` (`not-skf-output`, or `flat-layout` for an SKF skill in the old flat layout) before writing anything. Quick Skill names a skill after its target, so use `BS` → `CS` to create it under another name. When the version it writes already holds a build another workflow made (a Create Skill build, for example), the overwrite question names that build, and a yes replaces the whole package with the quick skill (the build's forge data folder stays, and the summary names it); a headless run stops there instead, with exit `5` (`overwrite-cancelled`) and `error.details.existing_generator` naming the generator. When the skill's `active` pointer names a build another workflow made, an interactive run asks whether to point it at the new quick skill (`[F]`) or keep it (`[K]`); a headless run keeps it, records the `finalize.active-pointer` decision and reports `active_pointer` as `kept-prior-active`. Test Skill and Export Skill act on the version `active` names, so a `forge-quick` chain then tests and exports that other build, not the quick skill: run `@Ferris QS <target>` on its own and answer `[F]` first.

**Agent:** Ferris (Architect mode)

---

### Stack Skill (SS)

**Command:** `@Ferris SS`

**Purpose:** Consolidated project stack skill with integration patterns. Supports two modes: **code-mode** (analyzes a codebase) and **compose-mode** (builds the stack from skills you already generated, plus an architecture document if you have one; no codebase needed).

**When to Use:** When you want your agent to understand your entire project stack, not just individual libraries. Use code-mode for existing projects. SS uses compose-mode when you give it an architecture document or ask for compose mode. It also offers compose-mode when the project has no dependency manifests but SKF-generated skills exist, and headless runs accept that offer. Compose-mode is the usual next step after the VS → RA verification path.

**Key Steps (code-mode):** Detect manifests → Rank dependencies → Scope confirmation → Parallel extract → Detect integrations → Compile stack → Generate references

**Key Steps (compose-mode):** Load existing skills → Confirm scope → Detect integrations from architecture doc → Compile stack → Generate references

**Inputs:** `project_path` (the folder code mode scans, by default the project root; an interactive run asks once when the manifests sit in several folders), `skills` (the libraries to rank, or in compose mode the constituent skills, as skill names or package paths, comma-separated or one per line in a file), `stack_name` (by default `<project>-stack`, or a skill name made of it when that is none, which SS tells you: `my_app` gives `my-app-stack`; `-stack` is appended when the name lacks it, and a name that ends in `-stack` typed alone, as in `@Ferris SS acme-web-stack`, is this input; so is, typed alone, the name of a stack SKF made that lacks the ending, and only then is nothing appended), `scope_overrides`, `architecture_doc_path` and `mode` (`code` or `compose`). A value SS cannot use, such as a `stack_name` that is not a skill name, stops the run with exit `2` (`input-invalid`). So does a headless run with no `stack_name` when SS can make no skill name of the project's name, such as `!!!`; an interactive run asks for one. Code mode counts each dependency's importing files with SKF's import-count helper.

**Run state:** A run keeps its state in a run folder under `_bmad-output/.skf-run/`: its warnings, auto-decisions, import counts, extraction bundle and draft. The folder is deleted when the run finishes or you cancel it. The review before SS writes the stack (step 6) shows the stats and the draft's path; it shows the full draft only when you ask, and never in a headless run. When an interactive run stops after its draft is written and before the stack is written, the next interactive run with the same `stack_name` offers to resume at that review (`[Y]`) or start fresh (`[N]`, which leaves that run's folder in place), until a later run finishes the stack; a headless run always starts fresh.

**Reruns:** To build a stack again, run `@Ferris SS <name>`, and add `mode=compose` for a stack that was composed from other skills, since a project with dependency manifests otherwise gets a code-mode stack. Pass the `project_path`, `skills` and `architecture_doc_path` the stack was built with again: the run does not read them from the published stack. For a composed stack, the skills are listed under `constituents` in its `provenance-map.json`, in the stack's version folder under `forge-data/`. A chain that names the stack in SS's bracket takes neither `mode` nor these inputs, so run SS on its own, then `TS[<name>] EX`. When `stack_name` names a stack SKF already published, the scope review marks each library `kept` or `new` against that version, lists each published library the new scope leaves out with its reason, and keeps by default every published library code mode still finds in at least one file; a headless run lists the libraries it kept that way as `prior_kept` in its scope decision.

**Halts:** SS stops with exit `3` (`helper-missing`) when a shared helper it needs is missing, with exit `2` (`empty-scope`) when a headless run finds no library in scope (pass `scope_overrides` with `<name>: include` for each library the stack should cover), and with exit `2` (`unknown-verdict-token`) when a Verify Stack report holds a verdict token outside the schema's set.

**Safety:** Writes the stack only into the folder `stack_name` names (by default `<project>-stack`, or a skill name made of it) when SKF generated it, or a new one; otherwise it stops with exit `5` (`not-skf-output` or `flat-layout`) at its first step, before counting or writing anything, and checks the version folder it writes again before writing. Compose-mode loads only the skills SKF generated.

**Agent:** Ferris (Architect mode)

---

### Analyze Source (AN)

**Command:** `@Ferris AN`

**Purpose:** Decomposes a repo to discover what's worth skilling, and recommends a stack skill.

**When to Use:** Brownfield onboarding of large repos or multi-service projects.

**Key Steps:** Init → Scan project → Identify units → Map exports & detect integrations → Recommend → Generate briefs

**Questions:** Init uses what the invocation already gives (the target path, the goal and the scope) and asks at most one opening question for what is missing. In an interactive run, the map-and-detect and recommend menus also offer `[D]` Discover Additional Source, which adds one more project path to the analysis.

**Descriptions:** every brief's description holds a `Use when` clause. An `AN[auto]` run composes it from the shape, the language and the manifest's name and own description, and `skf-compose-description.py` checks it before the brief is written (the clause, 50 to 1,024 characters counted as SKF Skill Check counts them, and no angle brackets): one still failing after a correction is written with a `description_check` warning. A documentation URL's brief reads `The <name> skill, from <url>. Use when working with code or content from <url>.`

**Note:** Run `@Ferris AN` again after an interruption and an unfinished analysis of the same target resumes where it left off. A finished analysis, an unfinished `AN[auto]` one (interrupted, or ended by a merge or skip choice) unless it switched to the step-by-step analysis, an unfinished one when the new run is `AN[auto]`, one of a different target, and one the new run gives a different `--target-ref`, `--target-refs`, `--scope-hint` or `--intent-hint` are archived in `forge_data_folder` as `analyze-source-report-<project>-<YYYYMMDD-HHmmss>.md`, and a fresh analysis starts.

**Agent:** Ferris (Architect mode)

---

## Quality Workflows

### Audit Skill (AS)

**Command:** `@Ferris AS`

**Purpose:** Drift detection between skill and current source.

**When to Use:** To check if a skill has fallen out of date with its source code. Works for both individual skills and stack skills.

**Key Steps:** Load skill → Re-index source → Structural diff (incl. script/asset drift) → Semantic diff (Deep) → Classify severity → Doc drift → Report

**Version read:** An audit reads the version the skill's `active` link names, also when the export manifest still names an older one (after an update, before the next export). In that case it goes on with an Info note that names both versions, `@Ferris EX` to reconcile the manifest, and the `skill_path` that audits the manifest's version instead. Only when the link's version has no provenance map and the manifest's has one does an interactive run stop and offer `[M]` to audit the manifest's version; a headless run takes `[N]` and stops with `no-baseline`.

**Upstream:** When the source repository has a newer ref than the one the skill was built from, an interactive audit asks: `[C]` audit the newer ref, read into a private tree of the run's own while SKF's clone stays as it is, `[S]` stay on the baseline and recommend `@Ferris US <name> --target-ref <ref>`, or `[X]` stop. A headless run takes `[C]` unless `upstream_drift_choice=S` or `X` is passed. The `dirty_worktree_choice` and `force` inputs are gone.

**Baseline:** An audit compares the skill with the baseline it recorded when it was built. Skill Forge keeps one clone per repository, and building another skill can move it: when it is not at this skill's commit, the audit reads that commit into a private tree of its own. It does the same for a skill with no source folder on this machine, such as one Create Skill built from GitHub at Quick tier, and for a skill that records a commit but no ref. To ask whether upstream moved, the audit needs the recorded ref and Skill Forge's clone of the repository; without either, the report says that upstream was not checked. When the skill's commit cannot be read, the audit compares the skill with the clone as it is and warns `baseline_tree_unavailable`. The report then recommends no update for that drift, but `next_workflow` still names one, so a `maintain` run goes on as before. With no source folder to read in its place, the audit stops with `source-dir-missing` (exit `3`). A skill whose source is a folder of your own is compared with that folder as it is. An interactive audit shows its baseline summary and analysis plan and goes straight on. It stops to ask only when this run's forge tier is below the tier the skill was compiled at (so the diff can report as drift what only the tools changed; a compose-mode stack, a stack built from your project's code or a docs-only skill re-reads no source and never stops for this, except a stack with a version 1 provenance map, which is still audited as before), or when the provenance map is more than 90 days old, counted from the last Update Skill run, else from when Create Skill wrote it. At that stop, `[C]` continues, and `[X]` stops the run with exit `6` (`user-cancelled`) and keeps the drift report, which then holds the baseline only. A headless run continues. A skill with no provenance map, such as a Quick Skill, stops with `no-baseline` (exit `3`) in every mode, and the message points to `@Ferris TS` (test it against its source) or `@Ferris CS` (create it again so it can be audited). A docs-only skill is audited by its documents: each tracked document's hash is compared with the one recorded at compile time, and a changed document is graded HIGH, so the score is SIGNIFICANT, with `next_workflow` `update-skill`, or CLEAN when nothing changed. A docs-only skill that records no hash stops with `no-baseline`, one with no document that could be compared stops with `source-unreadable` (exit `3`), and a partial comparison adds a `doc_fetch_failed` or `doc_not_hashed` warning. A stack built from your project's code follows the same rule, unless its provenance map is version 1: with no recorded hash of the lines it cites it stops with `no-baseline` (`@Ferris SS` builds it again), with no line that could be compared it stops with `source-unreadable`, and a partial comparison adds a `citations_not_compared` or `library_versions_not_compared` warning. The audit checks `uv` and its helpers before its first question and stops with `helper-missing` (exit `3`) when one is missing. The `degraded` input and the `severity_rules_path` setting are gone.

**Provenance labels:** An export's labels, its confidence tier and its extraction method, follow the tool that read it, so a later read can change them, such as T1 to T1-low when ast-grep could not parse the file this time, or back. The drift report lists such changes in a **Provenance label differences (not drift)** table: they are not drift, are not counted in Total Drift Items and move no score. For a `public-api` skill, the new exports off the public surface Create Skill and Update Skill keep the provenance map to are listed apart, named in an **Off the public surface** note, and not counted in Total Drift Items; when the audit cannot read the surface (at Quick tier, for example), every new export is reported as added and the run warns `public_surface_not_applied`. When the source read is the very commit the skill was built from, nothing in it can have been added, removed, moved or changed. An export the provenance map does not hold is then listed in a **Not recorded by the skill** note. An export of the map that the audit does not find there, or reads differently, is listed in a **Read differently from the map** note, and the run warns `map_entries_not_confirmed` with the count: either the map's entry is wrong or the audit read the source in another way, and `@Ferris TS <name>` checks the file and line of such an entry in Python, TypeScript and JavaScript, but not those of a package entry, nor any entry's kind. Neither is graded or counted in Total Drift Items. A file the commit does not hold as it is, such as a generated one or a symbolic link, is compared as at any other commit, and so is every file of a local folder or of a source with uncommitted changes. A provenance map entry that names no source file is the map's fault, not drift, when the source at the map's own commit never held its name or every file that held it is unchanged: a **Provenance map entries to fix** note names it, it is not reported as removed, and the run warns `map_entries_without_source_file`. Without that proof an audit of any commit but the skill's own reports it as removed, also when a line of Python, TypeScript or JavaScript may have given the name without holding it, as `export * from 'zod'` does: the note then names that line. An entry an older map keeps under a second name of an export (`X_def` for `X`), which the source at the map's own commit never declared, is compared as that export, and a **Second names in the map** note lists it. So is an entry of a Python file that carries its module's path (`ops.text.Splitter` for `Splitter`), when the file declared the plain name at that commit. The first kind is still reported as removed when the source cannot show that: the local clone cannot read that commit, or the skill was built from a local folder. An entry recorded under another kind than the audit reads counts as the same export only when the file declares it as it did at that commit; otherwise, and when the audit cannot read that commit, the changed type is reported.

**Changed signatures:** For a Python, TypeScript, JavaScript, Rust or Go function whose parameters the provenance map holds, the audit reads the declaration at the map's commit and today, and grades what a caller must notice:

- CRITICAL: a parameter is gone, or a Python or Rust function became `async` or stopped being so, with the same stated return type.
- HIGH: a new parameter that every call must give, a parameter that lost its default, a default that is another literal value, or an optional Python parameter that is gone while `**kwargs` still takes it.
- MEDIUM: a new parameter a call may leave out, or one that gained a default.

A Python parameter that was renamed counts as gone, since a caller may pass it by name. Of these changes, the audit does not grade the ones a caller may not notice:

- in JavaScript, a new parameter with no default or a default that is gone, and outside Python a new required parameter that is not the last or is destructured;
- `*args`, `**kwargs` or a rest parameter that is gone, and a parameter that is gone when a rest parameter, `*args` (for a positional-only one), or `*args` and `**kwargs` together take it;
- a default that changed from or to `None`, or from one empty value to another, and a Python parameter that is gone when its name starts with `_`;
- the first parameter of a component (a function in a `.tsx` or `.jsx` file whose name starts with a capital) that had none;
- an `async` where the return type does not say what a caller gets (`Any` or `object`, an awaitable type, or in Rust one with `impl` or `dyn`) or the function yields;
- any change of a function that something else may have changed for its callers: a Python one with a decorator or whose name its file binds again after it, or a Rust one with an attribute such as `#[tokio::main]` or `#[pyfunction]`, or whose parameters hold a `{`.

It lists them in a **Signatures that differ, not graded** note, with every other difference: a type or a return type that changed, an order that moved, a function declared more than once, a TypeScript constant that states its type, a function of which the map does not say what its own commit declares, and, in a source whose older commit the audit cannot read, every function that is not what the map says. An export it cannot compare there, such as a class or a function declared more than once, is counted in a **Signatures not compared** note. The run warns `signatures_not_graded` with the count. Compare those with what the skill says: if the skill is wrong, run `@Ferris US <name>`. The audit cannot tell a function that a framework calls by position, such as a callback or a hook: a parameter added there is graded as in any other.

**Doc drift:** A skill compiled before SKF 3.0.0 recorded its README as a `blob/main` page, or as a URL with no scheme, so doc drift keeps flagging its README until Create Skill compiles it again and records the raw README at the ref the skill was built from.

**Stack skill support:** A code-mode stack cites lines of your project, so Create Stack Skill records a hash of each cited line, and of each cited file inside the project (never their text), and the audit compares those lines with what your project holds now. An export that its file no longer names, or whose file is gone, is MEDIUM drift. A line that reads differently, and one that cannot be compared, is listed but not graded. Their counts stand beside the score, with the number of cited files that changed (`CLEAN, 1 of 10 citations reads differently, 1 of 4 cited files has changed since the build`). A record whose name cannot be looked for, such as `default`, a label, or a name with an operator in it, is compared by its line alone and is never MEDIUM while its file exists. A record whose file is gone is listed as not compared when that file lay in a folder that package managers fill, such as `.venv` or `node_modules`. A stack built before SKF recorded these hashes stops with `no-baseline` (exit `3`): build it again with `@Ferris SS`. A stack with a version 1 provenance map is still audited as before, its exports as one list, since that map names no library: build it again with `@Ferris SS` to have its cited lines compared. The audit compares text only: it does not say whether a line still defines or calls an export, and it does not check signatures, new exports or the files that show how two libraries work together (`co_import_files`). Compose-mode stacks check that each constituent skill is still current by comparing metadata hashes: if a constituent skill was updated after the stack was composed, the audit flags it as constituent drift. Update Skill cannot patch a stack. When a stack needs updating, Update Skill sends you to `@Ferris SS` to compose it again.

**Library versions of a stack:** Create Stack Skill also records which version of each library your project uses, and the audit compares it with your project now. The report lists each library with the versions it compared. A library that moved to another major version (in npm and Cargo also another minor version of a 0.x) is MEDIUM drift, so the score is SIGNIFICANT. A change inside one major version is listed but not graded. A library that cannot be compared is listed with the reason, and adds a `library_versions_not_compared` warning. The report names each manifest that cannot be read, outside the example and vendored folders below; it adds that warning too, and `1 manifest not read` beside the score, unless it could not be read when the stack was built either and has not changed since. One that could not be read then, and can be now or is gone, stands there as `1 manifest not read when the stack was built` until you build the stack again. The versions never stop an audit, not even when its `skf-library-versions.py` helper is missing, and Audit Skill installs and runs nothing to read them.

- **Read:** `package.json`, `pyproject.toml`, `requirements.txt`, `Cargo.toml` and `go.mod`, in the folder the stack was built from and below it, test, benchmark and end-to-end folders included. The version comes from the lock file: `package-lock.json` version 2 or 3, `pnpm-lock.yaml`, `yarn.lock` version 1, `bun.lock`, `uv.lock` for a `pyproject.toml`, or `Cargo.lock`. Without one it comes from a declaration that lets in one major version only, such as `^4.1.0`, `==4.1.5` or `>=4.1,<5`, or from the version tag of a git source or the file name of a wheel, an sdist or a tarball (`lib-4.1.0.tgz`), unless its address states a second number (`/2.0/lib-4.1.0.tgz`) or is one of the addresses under Not compared. A version range you edited so that it shuts out the major version in the lock file counts as moved before you install again.
- **Listed, never graded:** a version that moved in a folder of examples, demos, samples, playgrounds, sandboxes, starters, templates, boilerplates, scaffolds, skeletons, stubs, fixtures, test data, quickstarts, tutorials or `getting-started` (any folder with such a word in its name, `FabricExample` too, or with `{{` in it; `cookbook`, `recipes` and `test/data` are graded), in a folder of other people's code (`third_party`, `3rdparty`, `_vendor`, `vendored`, `external`), in a Git submodule, in `optionalDependencies` of a `package.json`, in an extra of a `pyproject.toml` (one named `dev`, `test`, `lint` or `docs`, or `develop`, `development`, `tests`, `testing` or `doc`, is graded), a build or `[target]` crate, a module marked `// indirect` (beside a direct requirement of the same library it is not mentioned at all), or a requirements file with another name than `requirements.txt`. The library is then not compared. As long as that version stays as it was, the audit does not mention it, nor a new entry of these kinds, unless no other place declares the library and its version cannot be told: then the library is listed as not compared. A crate or a Poetry package marked `optional = true` is graded like any other.
- **Not compared:** a range such as `>=4` with no lock file, a declaration that is gone, several major versions in one manifest, a new package on another major version or on one that cannot be told, a dependency that another package fills (`npm:` in `package.json`, `package =` in `Cargo.toml`), a text that can hold a login and does not read as one address (an address with an `@` inside a name of its path, a `:` or a backslash in its path, an escaped `% / : @ ? #` or nothing behind its host, such as GitHub's `.../releases/download/lib%404.1.0/lib-4.1.0.tgz`, but not a scope such as `/@me/lib`; Yarn 4's patch of an address; `git+file://` with an `@<ref>`; `#lib@next`; `git@<host>:/srv/lib.git`; a path with a `?`, such an escape or an `@` in it, but for a relative one with a scope or with `@<version>` at its end), a git, URL or path source that changed along with its version, a commit or a branch that changed while the lock file did not, a git tag that names the library on one side only (`v4.1.0`, then `lib-v5.0.0`) with no lock file, a range or a lock file that changed when the two did not fit each other at the build, a `requirements.txt` that only caught up with the lock file of a `pyproject.toml` beside or above it, a name that your project declares in two languages when it moved in one only, a version whose major version is a number of four or more digits, which is a date (`certifi 2024.8.30`), and a version that a setting can decide where the lock file does not tell: `overrides`, `resolutions`, a pnpm or Bun catalog, uv's `override-dependencies`, `constraint-dependencies` and `sources`, PDM's overrides, a `replace` or a `go.work`.
- **Not read:** `yarn.lock` of Yarn 2 and later, `bun.lockb`, `npm-shrinkwrap.json`, `package-lock.json` version 1, `poetry.lock` and `pdm.lock` (where one of these lies beside a manifest or above it, no lock file counts for that manifest); `uv.toml`, `Pipfile.lock`, `pylock.toml`, `setup.py`, `setup.cfg` and `Pipfile`; `package.yaml`, `package.json5`, `deno.json` and a conda `environment.yml`; a file with an unfinished merge in it; every other language (Java, Ruby, PHP, .NET, Swift, Dart, Elixir).
- **Not seen:** peer dependencies, a line of a requirements file with no name in front (`git+https://...#egg=lib`, `-e`, a path) and a file it includes with `-r` or `-c` under another kind of name (`base.txt`), a second copy of a library under another name (`lib5` as `npm:lib@^5`), a changed field in the query of an address that does not name what is installed (`?build=17`, which cannot be told from a key; `ref`, `tag`, `path` and, behind a `=`, a version or a file name is seen, unless its value holds one of `; & , =`, an address, an absolute path or an `@` that no version follows), a `.pnpmfile.cjs`, Cargo's `[patch]`, `[build-system] requires` and Hatch environments.
- **Skipped:** installed, built and vendored code (`node_modules`, Python environments, `vendor`, `deps` and the like, and any folder named `build`, `dist`, `out` or `target`, also when it is a package of your own), a clone or a linked worktree inside your project, hidden folders, links to folders, and a folder that cannot be opened (what it declares is not compared).

A library that numbers its releases by a short year (`attrs 23`, `pip 24`) or counts them up (`pywin32 308`) counts as moved with each new number, since nothing tells such a number from a major version. So does one taken from the git tag of a repository of many packages, when that tag moves to another major version and the library in it does not.

**Output:** A drift report at `forge-data/<name>/<version>/drift-report-<timestamp>.md`. Its overall drift score is CLEAN, MINOR, SIGNIFICANT or CRITICAL. CLEAN means the skill matches the source at the ref the audit read: the ref it was built from, or the newer ref `[C]` audits. With the warning `baseline_tree_unavailable`, that is the commit Skill Forge's clone was at. With `signatures_not_graded`, it is for you to compare the exports the **Signatures that differ, not graded** note names with what the skill says. With `map_entries_not_confirmed`, the source did not change, but the audit could not confirm that many exports of the map. For a code-mode stack it means only that no cited export went missing and no library moved to another major version, among those that could be compared; the text beside it says what was not. When the upstream has moved past the built ref, the report still ends with `@Ferris US <name> --target-ref <upstream_ref>` (`next_workflow` is `update-skill` whatever the drift score). Otherwise the report ends with the next step, usually `@Ferris US <name>`. Each run also keeps the JSON its score came from (the structural diff, the findings built from it and their classification) beside the drift report, in `forge-data/<name>/<version>/.skf-audit/<timestamp>/`.

**Agent:** Ferris (Audit mode)

---

### Drift Sentinel

**Command:** a script you run in a terminal or a scheduled job, with no model:

```bash
uv run _bmad/skf/scripts/skf-drift-sentinel.py check --project-root .
uv run _bmad/skf/scripts/skf-drift-sentinel.py line --project-root .
```

**Purpose:** Says whether each skill's library has moved on since the skill was made, and which public names came, went or changed.

**When to Use:** On all your skills, weekly or before a release. The sentinel tells you which skills to look at; Audit Skill tells you what is wrong in one.

`check` asks each library's repository over the network, compares, saves the result and prints one line for each skill with an active version and a `metadata.json` of Skill Forge's. It needs git and ast-grep, at any tier. It never asks for a password, so git must find the login of a private library without asking: a credential helper, an ssh agent, `~/.netrc` or a token in your git config. A `GIT_ASKPASS`, `SSH_ASKPASS` or `core.askPass` program is not asked, even one that answers by itself. Without ast-grep, the check of a skill whose library moved fails: its line keeps a comparison of the same upstream that is already saved, or else says `names not compared: Skill Forge could not read all of the source`. `line` prints the same lines from the saved results, with no network and no git, without what only a check can say: why it failed, and the names of the modules a version could not follow, which `check` gives after `Not followed:`, the first three with the file of each, as code cut to 100 characters. `line` keeps the count of those that only one version has. A skill whose `active` link is missing or broken gets no line from either command. Both take `--skill <name>`, as often as you like, to leave the other skills out. No workflow starts a check by itself. The lines look like this:

```text
payments-sdk: pinned to v1.6.2, upstream is v1.8.0 with 8 new names; 17 names this skill documents changed or went (checked today).
our-stack: not applicable, a stack has no single source.
search-cli: up to date with v2.9.0 (checked 3 days ago).
```

| | Drift Sentinel | Audit Skill |
| --- | --- | --- |
| Question | Has the library moved, and which names? | Is this skill still right, and what must I fix? |
| Compares | The source at the pin with the source upstream | The skill's records with the source |
| Also finds | Nothing more | Behavior, defaults, members, documents, scripts and errors in the provenance map |
| Costs | Up to two downloads and four extractions, no model | A model session |
| Gives | Counts and citations | Severity, a drift report and a route to Update Skill |
| Use it | On all skills, weekly or before a release | On one skill, when the sentinel names it or the source is local |

**With Ferris:** Ask "has any library moved on?" or "check upstream", and Ferris runs `check`. WS shows each skill's line beside its stage, which the script reads from the saved results with no network and no git. When a skill's line reads `not checked` (never checked for its present pin) or its check is more than 30 days old, WS ends with one offer to check upstream, and only your yes runs `check`. A headless WS shows the lines and never offers or checks. Test Skill's final summary and Export Skill's summary show a skill's line, also from the saved result, when the version they worked on is the one its `active` link names, and never put it in the test report, the score or a result file. When the line counts names the skill documents that changed or went, Export Skill names the skill to audit in its next steps. A missing script or a failure shows no line and stops nothing; a skill never checked for its present pin shows `not checked`, and one with nothing to ask upstream, such as a stack skill or one made from a local folder, shows `not applicable`.

**What it compares:** Upstream is the ref Audit Skill would take: the newest stable tag of the same family for a skill pinned to a version tag, else the tip of its branch. New names are the public names that the skill's brief covers. A name counts as documented when `SKILL.md` or a file in `references/` writes it as code. Both sides are read with the skill's current brief, so an example folder the brief includes counts as the library's: add it to the brief's `scope.exclude` to leave it out. When the line says that include patterns no longer match a file, correct `scope.include`.

**What it does not see:** Class members, and the members of an enum, interface or object type written over several lines, the later lines of a type, overloads after the first, Rust `where` clauses, constant values, defaults set inside a body, deprecations and behavior are not compared, and neither is a name whose declaration Skill Forge could not read: the line counts those apart, and the modules that one version takes names from and Skill Forge could not read. It can still read as "nothing changed": when both versions left the same names unread, which `check` names after the line; in a CommonJS library whose types file declares only part of its names, where a name only the JavaScript gives is not seen; and when an entry point whose `export default` has no name is swapped for another, so that the number of them stays the same, since Skill Forge names the first such entry point alone and counts the others. A name that only moved to another file is not listed, since its users import it from the same entry point. A name that changes its entry point and stays public through another is not seen, because an extraction holds one entry point for each name. `Optional[X]` rewritten as `X | None` is a change, as in Audit Skill. When one side has no public name Skill Forge can read, when the entry points of one of the brief's languages give none between them, when a source was read only in part, or when only one side declares its entry points or was read as CommonJS, the line gives the reason and no counts. A file outside the brief's scope that an entry point leads to and that cannot be read as UTF-8 is enough for a source read only in part.

**SARIF:** `check --sarif <file>` also writes one SARIF 2.1.0 file for a code scanner, with the results of every skill of the run whose library moved, taken from its saved result. A documented name that went is an `api-removed` result and one that changed an `api-changed` result, both warnings, at the line of `SKILL.md` or of the file in `references/` that first writes the name; the library's files are named in the text. Each skill whose library moved has an `upstream-moved` note at line 1 of its `SKILL.md`, whose text is the skill's line without its age, then up to 20 new names and up to 20 names it could not compare, with their place, the modules not followed and the include patterns to correct. No result is an error, so the file never fails a pipeline over another project's release. The paths are relative to `--project-root`: for a project in a subfolder of its repository, give the scanner that folder as the root of the source. A skill outside the project has results with no path, and a scanner may show no alert without one, or refuse the file. Each result has a fingerprint made from the skill, the rule and the name, under `skfDriftName/v1` and `primaryLocationLineHash`, so an alert is the same one each time the two versions are compared, whatever the upstream. A `--sarif` path that cannot be written (a folder, a missing folder, no right to write there, no regular file) or that is a file of the active version of one of the project's skills, its brief or its saved result stops the check with exit `2` before it asks any remote; a file that cannot be written at the end leaves the saved results in place and exits `1`. A run that a signal stops before every skill is checked writes no file. `line` takes no `--sarif`.

**Uploading the SARIF file:** A scanner closes the alerts that a new file does not hold, so upload only the file of a full run, and only when the command exits `0`. A skill left out with `--skill`, or whose `active` link is missing or broken, loses its alerts. A skill whose newer upstream could not be compared (its line says `names not compared`) has only its `upstream-moved` note, also when the command exits `0`, so its other alerts close. A skill whose check failed can lose its alerts until the next good check: its saved comparison gives way to a newer upstream that could not be read, or a fresh checkout has none. The file of such a run says so itself, with `executionSuccessful` false and one notification for each skill whose check failed, and the results it still has for that skill say how old they are.

**Good to know:** A library that did not move costs one request. One that moved is read at both refs and compared once, then not again until a new ref, the brief, the skill's text, Skill Forge's own scripts or the ast-grep version change. The result is saved as `drift-sentinel-result-latest.json` in the skill's version folder in `forge-data/`, with the place in the source of each name the line counts, but for the documented names outside the brief's scope that could not be compared: the file only counts those (`unread_outside_scope`), as it counts the new names outside the scope (`new_outside_scope`). A failed check says why after the line and leaves the saved result in place, so its age grows, unless a newer upstream is known that could not be read. Exit codes: `0` every skill has an answer, whatever it says; `1` at least one check failed, or the lines could not be written (a reader that closes them early, as `| head -1` does, changes nothing); `2` a usage error, such as an unknown `--skill`. The sentinel changes no score, verdict or exit code; Export Skill names the skills to audit in its next steps. The command, the saved file and the rule ids can still change in 14.x.

---

### Test Skill (TS)

**Command:** `@Ferris TS`

**Purpose:** Verifies whether a skill covers its target completely and accurately. An individual skill is tested in naive mode (coverage of its public API). A stack skill is tested in contextual mode, which also checks that its references and integration patterns hold together. Quality gate before export.

**When to Use:** After creating or updating a skill, before exporting.

**Key Steps:** Load skill → Detect mode → External validation (SKF Skill Check) → Coverage check → Coherence check → Tessl Review (when you opt in) → Hard gate → Score → Gap report

**Scored Categories:** Export Coverage, Signature Accuracy, Type Coverage, Coherence and External Validation, weighted by the kind of skill. An individual skill (naive mode) does not score Coherence, and its weights are 45%, 25%, 20% and 10%. A stack skill (contextual mode) starts from 36%, 22%, 14%, 18% and 10%, but Signature Accuracy and Type Coverage are not scored for a stack, because they would grade other libraries' APIs, so their weight moves to the other three categories. At Quick tier, Signature Accuracy and Type Coverage are skipped for every skill in the same way.

Default pass threshold: **80%**. Inside a pipeline the default follows the alias: `forge-auto` uses 90%, `forge` and `forge-quick` use 80%, and a campaign uses 90%. A `default_threshold` your team or you set (see [Customizing a Workflow](#customizing-a-workflow)) comes ahead of a pipeline's default, so `forge` and `forge-quick` use it, while `forge-auto` and a campaign pass their own. Pass `--threshold=<N>` to set your own bar. When the bar is above 80% and a skill scores at least 80% but under the bar, it still passes at the 80% floor, and the test report's Threshold Fallback subsection (in its Completeness Score section) records the gap. A run that a cap failed stays a FAIL at any threshold. Pass routes to Export Skill; fail routes to Update Skill (Create Stack Skill for a stack) with a gap report. See [Completeness Scoring](/docs/verifying-a-skill.md#how-the-score-is-computed) for the full formula and tier adjustments.

**Flags:**

- `--threshold=<N>` sets the pass score for this run. It wins over pipeline defaults.
- `--tier=<Quick|Forge|Forge+|Deep>` tests at that tier without reading `forge-tier.yaml`, which helps in CI before setup has run.
- `--no-discovery` leaves the discovery-testing block out of the report. Without it, the run asks three subagents with no file or shell tools which skill each of three realistic prompts should reach. On Claude Code, that takes an agent type with none of those tools: `web-fetch` where Claude Code lists it, or one you define in `.claude/agents/` with `name`, `description` and `tools: WebFetch`. On other hosts, the spawn call or an agent definition you set up must leave those tools out. Where no such subagent can be started, the run skips the test and records an Info gap.
- `--no-health-check` skips the health check that ends the run.
- `--discovery-catalog=all` widens the discovery catalog to the skills in `.claude/skills/` and `_bmad/agents/`.
- `--surface=<export|command>` picks the surface a CLI skill is scored on. `command` scores it on the commands its source declares, read statically, and shows the export score beside it; `export` keeps the export surface even where it counts no name. It wins over the brief's `scope.coverage_surface`. Without either, the export surface decides wherever it counts a name, and the report shows the command score beside it as information only; a run whose export surface counts no name scores on its commands where it used to halt. See [CLI skills: the command surface](/docs/verifying-a-skill.md#cli-skills-the-command-surface).
- `--judge-claims=<on|off|changed>` asks for a judge: with `on`, a subagent reads up to 40 of the skill's cited claims against the source, as advice that moves no score, gap, verdict or exit code. It is off by default, and `changed` is for the later rounds of a repair loop. See [Judged checks](/docs/verifying-a-skill.md#judged-checks-opt-in).
- `--allow-workspace-drift` reads the source at its current commit instead of the pinned one (see [Verifying a Skill](/docs/verifying-a-skill.md#workflow-time-enforcement)). Update Skill with `--from-test-report` takes the same flag, but takes nothing from that commit: it never moves or records a provenance line from it and reads no signature, parameter list, return type or node kind there, so a test report with a new or changed export, whatever its severity, stops it with `halted-for-workspace-drift` before it changes the skill. A rescope (a removed export) stops it the same way, because its public API recount needs the pinned tree: the run has not written the brief amendment yet, so the brief stays as it was and a re-run asks again. When no gap needs the source, the stats keep the public API counts `metadata.json` records.

**Skill name:** A headless run with no skill name halts `input-missing`; an interactive run lists the skills there are to test and asks which one.

**Verdicts and exit codes (headless):** Each outcome has its exit code: `0` PASS, `2` FAIL, `3` INCONCLUSIVE, `4` pass-with-drift, and `1` for a halt before any verdict. A skill run cannot set the exit status of the agent that runs it (`claude -p` exits `0` whatever the run decided), so automators read `exit_code` from the run's own `SKF_TEST_RESULT_JSON` line, which in headless mode is the run's last line. A run that printed no such line has no result to read, whatever `claude -p` exits with: it was cut off, or could not write its result, and `skf-test-skill-result-latest.json` may then hold an earlier run's verdict, so never read it in the line's place. A run the hard gate blocks on a Critical or High gap is a FAIL as well: it still writes the Gap Report and a FAIL result record, runs `on_complete` and the health check, and its result line, printed on stderr instead of stdout, has `exit_code` `2`, `status: "error"`, `halt_reason: "hard-gate-blocked"` and no score.

**Agent:** Ferris (Audit mode)

---

## Architecture Verification Workflows

### Verify Stack (VS)

**Command:** `@Ferris VS`

**Purpose:** Pre-code stack feasibility verification. Cross-references generated skills against architecture and PRD documents with three passes: coverage, integration compatibility, and requirements.

**When to Use:** After generating individual skills with CS or QS, and before building a stack skill, to check that the tech stack can support the architecture.

**Key Steps:** Load skills + docs → Coverage analysis → Integration verification → Requirements check → Synthesize verdict → Present report

**Skills read:** Only the skills SKF generated. Other skills in `skills_output_folder`, such as a module's own, are listed once as "Skipped (not SKF output)" and count toward no inventory check or pair. A `metadata.json` SKF cannot read still counts as one warning, because SKF then cannot tell whether it generated that skill.

**Inputs:** Your architecture document (required), a PRD (optional), and at least two SKF skills in `skills_output_folder`. **Output:** `feasibility-report-<project>-<timestamp>.md` plus a `-latest.md` copy in `forge-data/`, with an overall verdict of FEASIBLE, CONDITIONALLY_FEASIBLE or NOT_FEASIBLE. When an earlier report exists, VS offers to compare against it so you see what changed. VS writes the `-latest.md` copy only once the finished report passes its check, so a halted run leaves the previous `-latest` in place, and it compares against the newest earlier report that finished and passed that check.

**Verdicts:** `FEASIBLE` means every technology the architecture keeps has a skill, every integration pair is `Verified` (one of its two skills cites the other literally) and, when you gave a PRD, every requirement is met. VS takes integration pairs from the architecture document's prose, never from a Mermaid diagram. A run that finds no pair between two or more covered technologies, as when the integrations are drawn only in a diagram, ends `CONDITIONALLY_FEASIBLE`, because no integration was verified, and recommends describing them in prose. A weak result never stops VS early: a run that covers none of the technologies, finds every one marked for removal, or finds every pair `Blocked` prints a warning and finishes `NOT_FEASIBLE`, with a recommendation for each gap, such as a replacement library or a bridge for each Blocked pair.

**Agent:** Ferris (Audit mode)

---

### Refine Architecture (RA)

**Command:** `@Ferris RA`

**Purpose:** Improves an architecture document using verified skill data as evidence. Takes the original architecture doc, the generated skills and an optional VS report, then fills gaps, flags contradictions and suggests improvements, each citing specific APIs.

**When to Use:** After VS confirms feasibility, before running SS in compose-mode. Produces a refined architecture ready for stack skill composition.

**Key Steps:** Load inputs → Gap analysis (confirms a derived scope) → Issue detection → Improvement detection → Compile a draft and review it (`[R]` walks through each refinement with its evidence, before you approve with `[C]`) → Present report

**Scope:** RA refines the document with the skills in its scope: the ones you name with `--scope-skills`, or else the ones the document mentions (a skill whose relevance is unclear stays in scope). When it works out the scope itself and leaves skills out, it shows which skills are in and out of scope before it reads their APIs: type `C` to keep the scope, a skill's name to bring it in, or `-<name>` to take it out. A headless run keeps the derived scope and logs that decision. When the document names none of the skills, RA keeps every skill in scope and shows them the same way, asking you to check that you gave the document you meant; a headless run keeps every skill, logs that decision and records a `scope_fallback_all_skills` warning. RA looks for no gap, issue or improvement with an out-of-scope skill: it names those skills once, and the VS verdicts and the document's claims that involve one are listed for awareness only and stay out of the refined document.

**Skills read:** Only the skills SKF generated. Other skills in `skills_output_folder`, such as a module's own, are listed once as "Skipped (not SKF output)" and count toward no inventory check or pair. A `metadata.json` SKF cannot read still counts as one warning, because SKF then cannot tell whether it generated that skill.

**Feasibility report:** RA finds the newest Verify Stack report itself, `feasibility-report-<slug>-latest.md` in `forge_data_folder`, and offers it as the default: press Enter to use it, or give another path. A headless run uses it and logs that it did. When that report names the architecture document it verified and the file exists, RA offers it as the architecture document too (press Enter to use it), and says which document the report verified when you refine another; a headless run still needs `--architecture-doc`. Pass `--vs-report-path <path>` to use another report, or `--vs-report-path none` to refine without one. RA checks the report against the feasibility-report contract before it reads it, and stops with exit `2` (`input-invalid`) on one that breaks it (see [Headless Mode](#headless-mode) for every RA exit code).

**Output:** RA builds a draft and writes `refined-architecture-<project>.md` in `output_folder` (`_bmad-output/` in a standalone install) only when you approve the review with `[C]`, and leaves your architecture document as it is. An earlier file of that name is first renamed `refined-architecture-<project>-<YYYYMMDD-HHmmss>.md`. Every refinement sits between `<!-- RA:BEGIN ... -->` and `<!-- RA:END -->` markers, so when you give RA a document it already refined, the new run replaces its earlier blocks, and text you moved outside the markers stays. Findings a review dismissed are kept in `.ra-dismissed-<project>.json` in the output folder, written only when the review is approved with `[C]`, so a later run does not raise them again. A run that leaves skills out of scope records an `out_of_scope_skills` warning that names them. The Refinement Summary counts the gaps, issues and improvements, and its `Not verified (no skill)` row names the libraries, databases and services the document mentions but no skill covers: nothing checked what the document says about them. A `VS Coverage` row shows the Verify Stack report's coverage when RA used one. The final report of an interactive run does not repeat the summary's count table, which the review already showed; a headless run reports the counts in its result line. When technologies are not verified, the next steps say to create their skills with `@Ferris CS` or `@Ferris QS` and run RA again before Stack Skill.

**A stopped review:** when a session ends while you review the draft, before you approve with `[C]` or cancel with `[X]`, RA keeps the draft and its plan, as it does when `[C]` cannot write the refined document. The next interactive RA run on the same architecture document, unchanged since that run read it, offers `[R]` to resume that review, which rebuilds the draft from the kept plan and shows the review again without reading the skills again, or `[N]` to start a new run. `[R]` keeps that run's scope, Verify Stack report, output folder and refinement rules. If you edited the document since, RA says so and starts a new run. A headless run always starts a new run. Any other RA run in between, on another document or headless, starts over too, and once it has checked its inputs and found the skills, the stopped review can no longer be resumed.

**Agent:** Ferris (Architect mode)

---

## Utility Workflows

### Export Skill (EX)

**Command:** `@Ferris EX`

**Purpose:** Validate package structure, generate context snippets, and inject managed sections into CLAUDE.md/AGENTS.md/.cursorrules.

**When to Use:** When a skill is ready for CLAUDE.md/AGENTS.md integration. Also provides a local install command (`npx skills add <path>`) and, for an official skill, the command that others add it with from your repository. See [Installation → Source Formats](https://www.npmjs.com/package/skills#installation) for other install methods.

**Key Steps:** Load and validate skill (confirm) → Generate snippet → Update context file (CLAUDE.md/AGENTS.md/.cursorrules) → Token report → Summary

**Flags:**

- Name several skills (`@Ferris EX skill-a skill-b`) to export them in one run. Each confirmation covers the whole batch, not one skill at a time.
- `--all` exports every skill listed in `.export-manifest.json`, except deprecated ones. On a first export, with no manifest yet, it exports every SKF skill in `skills_output_folder`.
- `--dry-run` shows the snippet, context-file and manifest changes and writes nothing.
- `--context-file <file>` writes only that context file (`CLAUDE.md`, `AGENTS.md` or `.cursorrules`) instead of every file the configured IDEs map to. Any other value stops the run with exit `3` (`resolution-failure`).
- `--version <v>` makes an earlier version of one skill active again, as a rollback: `@Ferris EX cocoindex --version 0.5.0` points the skill's `active` link at 0.5.0, exports it and archives the version the export manifest had active. It takes one skill, never `--all`, and only a version folder still on disk that is not deprecated; anything else stops the run with exit `3` (`resolution-failure`) before it writes.

**Linked context files:** A `CLAUDE.md` that is a link to `AGENTS.md` stays a link: Export, Drop and Rename write the SKF section into the file it leads to. When your IDEs read both names, that one file gets one section, which points at the skill folder of the IDE that comes first in `ides`, so install the skills there. A link that leads out of the project folder, for example to `~/.claude/CLAUDE.md`, or from a package of a monorepo to the `AGENTS.md` above it, stops an export before it writes any context file (exit `4`, `context-rebuild-failed`), because other projects may read that file: put a file of the project's own in its place. So does a link into a folder that SKF cannot write in.

**Good to know:** Export warns when a skill has no test report, failed its last test, or its last test was inconclusive or passed only under `--allow-workspace-drift`, but it still exports if you confirm. Once it has written everything, it runs SKF's built-in security checks again on each package it exported, since a package can change after the workflow that built it scanned it. The re-scan is advice only: the summary shows its result and any findings, a headless run lists them in the envelope's `warnings` under the code `security_rescan`, and the export, its status and its exit code stay as they were. With passive context on (the default), it writes each skill's `context-snippet.md` last, after you confirm the context-file change, so a cancelled or halted export leaves the snippet as it was. Set `passive_context: false` in your preferences to package skills without touching `CLAUDE.md`, `AGENTS.md` or `.cursorrules`: such a run writes no snippet and asks no snippet-root question. When no earlier export chose a snippet root, an interactive run asks one layout question, and a headless run takes the IDE skill folder, recorded as the `load-skill.snippet-root-layout` decision. When an earlier export's root differs from the IDE mapping, a headless run keeps the earlier root for that run when only that folder holds the skills, and uses the IDE mapping otherwise. A repo whose skills live in `skills/` sets `snippet_skill_root_override = "skills/"` under `[modules.skf]` in `_bmad/custom/config.toml`. Export finds every helper it needs before its first prompt, so a missing one stops the run with exit `4` (`context-rebuild-failed`) before you answer anything.

**Agent:** Ferris (Delivery mode)

---

## Orchestration Workflows

### Campaign Orchestration

**Command:** `@Ferris CA` or `@Ferris campaign`

`@Ferris campaign` starts a campaign, or offers to resume one that exists. `@Ferris campaign resume [--from=<skill>] [--unattended]` resumes from the last active skill or the one you name (with `--unattended`, a skill whose dependencies have not completed takes the headless default instead of asking), and `@Ferris campaign status` shows progress without changing anything. Pass `--brief <file>` or `--manifest <file>` to seed the target list from a file; either one runs the campaign headless. Add `--fail-on-skill-failure` to `campaign` or `campaign resume` so that a campaign in which a skill failed ends with `status` `completed-with-failures` and exit code 14 (`skills-failed`) instead of `success` and 0. See [Campaign Orchestration](/docs/campaign.md).

**Purpose:** Orchestrate multi-library skill production across sessions with dependency tracking and resume.

**When to Use:** When you need to produce 15 or more coordinated skills in dependency order, too many to run one pipeline at a time by hand.

**Key Steps:** Setup → Strategy → Pin Validation → Provenance → Skill Loop (the full pipeline for each Tier A skill) → Tier B Batch (secondary dependencies, built in one Quick Skill batch) → Capstone (one stack skill that ties all the skills together) → Verify → Refine → Export (waits for your approval, except in headless runs) → Maintenance

**Agent:** Ferris (Management mode)

---

## Management Workflows

### Rename Skill (RS)

**Command:** `@Ferris RS`

**Purpose:** Rename a skill across all its versions. Because the agentskills.io spec requires `name` to match parent directory name, this is a coordinated move across outer/inner directories, SKILL.md frontmatter, metadata.json, context snippets, provenance maps, the export manifest, and platform context files.

**When to Use:** You need to change a skill's name. For example, give a `QS`-generated skill (named after its repo) a formal name, or add a suffix like `-community` to tell it apart from an official skill.

**Key Steps:** Select skill + new name → Transactional copy → Update all references → Rebuild context files → Delete old name (point of no return)

**Safety:** Transactional: if any step fails before the final delete, the old skill stays intact. Warns if `source_authority: "official"` (rename is local-only: a repository you shared the skill from keeps the old name until you push the rename, that push removes the folder an address you shared names, and installed copies keep the old name until people remove them and add the skill from its new address; for a copy installed from the branch you pushed, `npx skills@~1.13.1 update` in a terminal offers to remove it), and a headless rename of an `official` skill stops with `source-authority-blocked` unless you pass `--acknowledge-official`. Names given with the invocation (`rename cognee to cognee-ai`) are used in interactive runs too, which then ask only for a name that is missing or invalid. Renames only skills SKF generated in the versioned layout: a folder whose `metadata.json` carries no SKF marker, or one that also holds files SKF did not generate, is refused, and a skill still in the old flat layout must first be moved into the versioned layout by running `@Ferris TS` (or `US`, `AS`, `EX`) on it. It moves the skill's folder in `forge_data_folder` only when SKF generated it: it refuses one that also holds other files or that is a link, is not a folder, or cannot be listed, and leaves another tool's folder of the same name where it is. A rename interrupted after it re-keyed the export manifest is caught when you run the same rename again: the run stops with `name-collision` (exit `5`), lists the old folders left on disk and gives the checked delete (`skf-skill-inventory.py guarded-delete`) that finishes the rename; then `@Ferris EX` rebuilds the context files. Rename does not rename a copy `npx skills add` installed in the skill folder of one of your configured IDEs, such as `.claude/skills/<old-name>/`: the report names each one it finds with its reinstall step, and the run's warnings, in the envelope and the result file, carry `installed-copy-not-renamed` for each. No check runs when `snippet_skill_root_override` is set.

**Preview first:** Add `--dry-run` to `@Ferris RS` or `@Ferris DS` to see which folders, manifest entries and context files would change. Nothing is written or deleted. A rename's dry run also runs the check for leftovers of the old name, so it stops with `verify-failed` (exit `5`) on a skill whose rename would leave its old name behind.

**Agent:** Ferris (Management mode)

---

### Drop Skill (DS)

**Command:** `@Ferris DS`

**Purpose:** Drop a specific skill version or an entire skill. Soft drop (default) marks the version as deprecated in the manifest and keeps files on disk. Hard drop (`--mode purge`) also deletes the files.

**When to Use:** Retire a deprecated version (e.g., drop an older cognee skill version because it's obsolete), free disk space, or remove a skill you no longer need.

**Key Steps:** Select skill → Select version(s) + mode → Update manifest → Rebuild context files → Delete files (if purge)

**Safety:** Active version guard: dropping the currently active version while other non-deprecated versions exist never leaves the skill without one. Drop offers Keep, which makes another version on disk active (the one the `active` link names when that is not the version you drop, else the one the export manifest would pick next) and drops the old one in the same run, and All versions, which drops the whole skill. A headless drop of the active version then needs `keep=<version>`, the version to make active: without it, the run stops with exit `5` (`active-version-guard-refused`) before it changes anything. A `keep` makes that version active whichever version the drop removes, so pass it only to change the active version. When Drop offers no version to keep, make the version you keep active first with `@Ferris EX <name> --version <version to keep>`, which points the skill's `active` link at it, exports it and archives the old one, then drop the old one. To retire every version but the active one in one run, choose Older versions (`version=older`). Soft drop is reversible by editing the manifest. Drop offers a skill folder SKF did not generate only when the manifest lists it, and then only for deprecate. A purge deletes only SKF output: a whole-skill purge of a folder that also holds other files is refused, and so is a purge through a link. The same goes for the skill's folder in `forge_data_folder`, except that a folder there SKF did not generate (another tool's folder of the same name, or a link) is left in place and named in the report. A headless drop of a skill with no manifest entry needs `--mode purge`. A headless drop of a skill in the export manifest needs `version=all` or the one version to drop (or `version=older` for the older versions): without one, the run stops with exit `2` (`input-missing`) before it changes anything. A specific version for a draft skill (one with no manifest entry) stops with exit `2` (`input-invalid`) in every mode, since a draft is dropped whole.

**Preview first:** Add `--dry-run` to `@Ferris RS` or `@Ferris DS` to see which folders, manifest entries and context files would change. Nothing is written or deleted. A rename's dry run also runs the check for leftovers of the old name, so it stops with `verify-failed` (exit `5`) on a skill whose rename would leave its old name behind.

**Agent:** Ferris (Management mode)

---

## Workflow Connections

**Standard path (code-mode):**

```mermaid
flowchart TD
    SF["Setup Forge (run once)"] --> AN[Analyze Source]
    SF --> QS[Quick Skill]
    SF --> SS_code["Stack Skill (code-mode)"]

    AN --> BS[Brief Skill]
    BS --> CS[Create Skill]
    AN -->|direct| CS

    CS --> TS["Test Skill (quality gate)"]
    QS --> TS
    SS_code --> TS

    TS --> EX[Export Skill]
    TS --> AS[Audit Skill]
    AS --> US[Update Skill]
    US --> TS
```

**Pre-code verification path (compose-mode):**

```mermaid
flowchart TD
    GEN["Create Skill or Quick Skill ×N<br/>(per library)"] --> VS["Verify Stack (feasibility report)"]
    VS --> RA["Refine Architecture (refined doc)"]
    RA --> SS_compose["Stack Skill (compose-mode)"]
    SS_compose --> TS[Test Skill]
    TS --> EX[Export Skill]
```

**Campaign orchestration path:**

```mermaid
flowchart TD
    CAMPAIGN[Campaign Orchestration] --> SETUP[Setup + Strategy]
    SETUP --> PINS[Pin Validation + Provenance]
    PINS --> LOOP["Skill Loop<br/>(AN → BS → CS → TS per skill)"]
    LOOP --> BATCH[Tier B Batch]
    BATCH --> CAP["Capstone: Stack Skill"]
    CAP --> VER[Verify + Refine]
    VER --> EXPORT["Export (write-gate HALT)"]
    EXPORT --> MAINT[Maintenance + Campaign Report]
```

> **One workflow per session** (unless you use pipeline mode or a campaign). Each arrow in the standard and compose-mode diagrams stands for a new conversation session. A campaign runs its own sessions; see [Campaign Orchestration](/docs/campaign.md). Clear your context between workflows for best results, or use pipeline mode to chain them automatically. See [Pipeline Mode](#pipeline-mode) below.

---

## Workflow Categories

| Category                  | Workflows         | Description                                                                                                                      |
| ------------------------- | ----------------- | -------------------------------------------------------------------------------------------------------------------------------- |
| Core                      | SF, BS, CS, US    | Setup, brief, create, and update skills                                                                                          |
| Feature                   | QS, SS, AN        | Quick skill, stack skill, and analyze source                                                                                     |
| Quality                   | AS, TS            | Detect skill drift (AS) and verify skill completeness (TS)                                                                       |
| Architecture Verification | VS, RA            | Pre-code architecture feasibility and refinement                                                                                 |
| Orchestration             | Campaign          | Multi-library skill production with dependency tracking and resume                                                               |
| Management                | RS, DS            | Rename a skill across all its versions, or drop one version or a whole skill                                                     |
| Utility                   | EX                | Package and export for consumption                                                                                               |
| In-Agent                  | WS, KI            | WS: show lifecycle position, active briefs, audit drift, each skill's upstream line, an unfinished campaign, and forge tier; KI: list knowledge fragments and explain one (both in-agent, no file-based workflow) |

---

## Pipeline Mode

Instead of running one workflow per session, you can chain multiple workflows in a single command. Ferris executes them left to right, passing data (brief path, skill name) between each workflow automatically.

### Syntax

| Command | What it does |
| --- | --- |
| `@Ferris QS[cocoindex] TS EX` | Runs the codes left to right, separated by spaces, and passes QS its target in brackets |
| `@Ferris QS[cocoindex] -> TS -> EX` | The same run, with arrows between the codes |
| `@Ferris QS[cocoindex] TS[min:80] EX` | The same run, with TS's circuit breaker threshold set to 80 |
| `@Ferris forge-quick cognee` | Runs a named alias with its target |

### Pipeline Aliases

The `forge-auto` alias is the recommended way to create skills: one command, no configuration. It chains five workflows with auto-mode flags, so you get a verified skill without writing a brief or a scope file.

| Alias         | Expands To                           | First Workflow | Required Target                                                |
| ------------- | ------------------------------------ | -------------- | -------------------------------------------------------------- |
| `forge-auto`  | `AN[auto] BS[auto] CS TS[min:90] EX` | AN             | Repo URL, local path or doc URL (add `--pin <version>` to pin a version of a GitHub repository, at Forge tier and above: see [Version Pinning](/docs/concepts.md#version-pinning)) |
| `forge`       | `BS CS TS EX`                        | BS             | GitHub URL or local path **+** skill name                      |
| `forge-quick` | `QS TS EX`                           | QS             | GitHub URL **or** package name                                 |
| `maintain`    | `AS US TS EX`                        | AS             | Existing skill name                                            |

**The first workflow's input contract defines what arguments the pipeline needs.** A bare package name works for `forge-quick` (QS resolves packages through the registry) but **not** for `forge`, because BS needs both an unambiguous target (URL or path) and a skill name.

An alias given without its argument asks for it, and a headless run, such as one started with `--headless`, halts instead, before any workflow runs. A chain of codes does the same: when its first code has no target in brackets and its input is not among the arguments, as in `@Ferris QS TS EX`, Ferris asks for that input and runs the chain as `QS[<input>] TS EX`. A chain of codes takes that input only in brackets: a word after the codes, as in `QS TS EX cognee`, is an unknown code, so Ferris names it and asks for a corrected invocation, and a headless run halts on it. A headless run stops before any workflow runs, with a halt reason that, for an input a bracket gives, reads `<CODE> needs <input> before the pipeline can start: give it as <CODE>[<input>]`, such as `QS needs a target before the pipeline can start: give it as QS[<target>]`. SF and SS need no input: a chain that starts with SS runs as given, and Ferris looks past a leading SF, so `SF QS TS EX` asks for the target of QS. A chain led by `CS` never halts before it starts: in an interactive run Ferris asks for its skill name unless its bracket holds `auto`, and a `CS` left without one has Create Skill compile the only brief, or halt (`brief-missing`) when it finds none, or several, which it names. A bracket holds one value, so a chain led by `BS` gets its target and skill name only as `forge <repo-url-or-path> <skill-name>`: a chain of the `forge` alias's codes, such as a bare `BS CS TS EX`, with at most a target in BS's bracket and no other bracket but an ignored `min:N`, asks for what BS lacks and runs as that alias. Any other chain led by `BS`, one led by `RS` or `DS` (run those on their own), and one led by any other code but `CS` whose bracket already holds `auto`, or by AN or TS with a `min:N` in its bracket (such as `TS[min:80] EX`), have no bracket for that input: Ferris says why and asks for another invocation, and a headless run halts with that reason. A `min:N` on another code is ignored, so Ferris asks for that code's input as if its bracket were empty.

### How It Works

- Pipelines **automatically turn on headless mode**: every confirmation gate auto-proceeds with its default action
- **Data flows automatically**: once the first workflow completes, its brief path or skill name becomes the input for the next workflows. A skill name names no version: TS and EX act on the version the skill's `active` link names, and Quick Skill keeps that link on a build another workflow made, so `forge-quick` on such a skill tests and exports that build, not the quick skill ([Quick Skill](#quick-skill-qs), Safety)
- **Circuit breakers** stop the pipeline when a step's result is not good enough: AN finds nothing worth making into a skill, CS hits a hard error or compiles a skill with no exports, AS finds CRITICAL drift, TS settles any verdict but PASS, or VS covers none of the technologies the architecture keeps. TS stops the pipeline on every FAIL (a Critical or High gap, a score below its threshold, or a FAIL that a cap forced although the score clears the threshold), on INCONCLUSIVE and on pass-with-drift; a chain that carries `--repair=gaps` first repairs the gaps behind a FAIL (below). A TS score between 80% and a higher pipeline target (90% for `forge-auto`) passes, and the test report records the fallback. VS stops the pipeline only on zero coverage, so a `NOT_FEASIBLE` verdict with coverage goes on to RA, which takes each `Blocked` pair as a critical issue. A workflow that printed no result line stops the pipeline with halt reason `no-result` (SF: with the line it displayed, if any): it was cut off, or could not write its result, so there is nothing to check.
- **`maintain` skips what it does not need.** When AS finds no drift (CLEAN), Update Skill is skipped, unless the source moved past the ref the skill was built from: then US runs with `--target-ref <upstream_ref>`, the ref the audit found. When the audit could not check whether the source moved, as without a network, without a Skill Forge clone to ask through, or for a skill of a local folder, it skips too, and its message says that upstream was not checked. When no move was found and the skill is already current (its active version passed its test and is exported, with no drift on record) and your forge tier has not changed since that test, Test Skill and Export Skill are skipped too: run `@Ferris TS <name>` to test it again. When AS finds CRITICAL drift, `maintain` stops so you can review the drift report; then run `@Ferris US <name>` yourself (for a stack skill, `@Ferris SS <name>`, with `mode=compose` for a composed one). Update Skill refuses every stack skill, so for a stack `maintain` stops before US, whatever drift AS found, and asks you to run SS.
- **Resume:** each pipeline keeps its state in a journal, `pipeline-journal.json`, in its own run folder under `_bmad-output/.skf-run/`, written after every workflow. If one stopped partway, the next time you start Ferris he offers to rerun the step it stopped on with the recorded plan, then the rest. A quality halt gets its repair route instead: after a TS FAIL, `US <name> --from-test-report`, then TS and EX at the recorded threshold. You can also drop the offer, which deletes that run folder. Where a stack skill would get US, which refuses it, the offer asks you to run `@Ferris SS <name>` first, as [Reruns](#stack-skill-ss) says. Once you have, take the offer, with `--headless` too, and the pipeline goes on at TS; it refuses while the stack is still the one it stopped on. To go on without building it again, run `@Ferris TS[<name>] EX`. To take the offer without the menu, start him with `@Ferris resume`, or with `/skf-forger resume --headless` from a script: a headless resume stops with `user-action-required` when the offer needs you to act first, and with `nothing-to-resume` when there is no offer. A pipeline that cannot make its own folder under `_bmad-output/.skf-run/` runs nothing, and its result has the `halt_reason` `run-folder-failed`. Several chains can wait parked at once (the next points say when a chain parks), and each stays parked when another one finishes: `@Ferris resume <run-id>` resumes the one you name, and the prompt a parked chain ends on already carries its run id. `resume` alone takes the chain that started last when it has an offer, else the parked one that started last; any other stopped chain needs its run id. With two or more parked, Ferris lists the chains on offer and asks which one, and asks once more before he resumes one that was cut off mid-step, since it may still be running in another session. A headless `resume` with no run id asks nothing: it takes one by the same rule and goes on, the others stay parked for the next `resume`, and one entry in the pipeline result's `warnings` names the chain it took and the prompt that resumes each chain parked at that time. If the chain it takes needs you to act first, each later headless `resume` with no run id stops on that chain again, so run the other chains by their own prompts. A test of a parked chain's own skill after it parked, such as the one another chain of that skill runs, takes the chain off offer, and so does an export of that skill on a later day: then only its run id resumes it. An export of its skill on the day it parked does not, so Ferris still offers the chain: drop the offer if that export was all it had left to do. A chain that parked before a step named its skill (after AN or BS in forge-auto) stays on offer even when you run the same pipeline again from the start: tell Ferris to drop it. When the chain ends, Ferris writes its result to `pipeline-result-latest.json` in his sidecar folder. Its `warnings` also hold what each workflow of the chain warned of, once each and led by the workflow's code and skill (`AS[hono]: ...`), so a script that reads only this file sees them.
- **Anti-pattern warnings**: Ferris warns if you chain workflows in a problematic order (for example, exporting before testing). The brief and audit warnings read disk: `CS[cocoindex] TS EX` gets no missing-brief warning when cocoindex's brief is in the forge data folder, and `US[cocoindex] TS EX` no missing-audit warning when its active version has an audit
- **Progress reporting**: Ferris reports each workflow's completion before starting the next
- **One workflow per session, when you ask for it.** A context window holds one large workflow, not a chain of them: a Create Skill session alone can reach auto-compaction. A chain still runs in the session that starts it by default, headless or not. Add `--split-sessions` to the invocation, for example `/skf-forger forge-auto <repo-url> --headless --split-sessions`, and it runs one workflow per session instead. After each workflow that leaves another to run, Ferris records it in the journal, parks the chain and ends the session on a handoff line, `SKF_PIPELINE_HANDOFF_JSON: {...}`, whose `prompt`, `/skf-forger resume <run-id> --headless`, resumes that chain in a new session from the journal, with no context carried over. Ferris never starts a session himself: run that prompt in a new session, and again after each handoff line, until a session ends without one ([Headless Mode](#headless-mode) has a script for that). The chain's last session writes the pipeline result, with the same fields and statuses as a chain run in one session. The split is fixed, never based on how full the context is, which a workflow cannot read. Skill Forge 15.0 plans to make it the default for a chain started headless; `--one-session`, accepted now, will keep a whole chain in one session then
- **Repairs after a failed test, when you ask for them.** With `--repair=gaps`, as in `/skf-forger maintain cocoindex --repair=gaps --headless --split-sessions`, a TS FAIL that Critical or High gaps caused does not stop the chain. Ferris runs Update Skill on the gaps it can repair from the test report, then Test Skill again. He does that at most twice, so the switch can cost two more Update Skill runs and two more Test Skill runs. He stops sooner when the test passes, when a repair changed nothing, or when an open gap needs a person, such as one that is still open after its one edit. A repaired chain in one session will compact its context, which is why the example runs one workflow per session
  - **What it does not do.** It repairs gaps and judges no claim. `converged`, the word for a loop that ended on a PASS, means that the last test found no blocking gap, not that the skill is right
  - **How it ends.** When the repairs stop the chain, the pipeline result has the `status` and `halt_reason` of its failed last test, and one line in `warnings` that says why, such as `repair: stopped nothing-left after 1 repair: still open after its one edit: search`. After most stops Ferris offers to test again once you have fixed the rest by hand, and a headless resume answers `user-action-required` with that line. Accept that offer, and a new count starts: the chain can make up to two more repairs, and its line counts those alone
  - **When a step halts by itself.** It keeps its own reason. Update Skill in a repair and a test without a verdict leave no line; Export Skill leaves the line of the test that passed. A resume goes on where the chain stopped, and the repairs made so far still count, so a script that keeps resuming gets no third one. If the skill was tested outside the chain, or got a version nobody has tested, before its repair ran, the resume drops that repair and tests again first
  - **Where it runs.** On an alias or a chain with exactly one TS step. Write a single test as `TS[<name>] EX --repair=gaps`: one workflow alone, such as `TS <name>`, takes no such switch. A chain that made several skills, as `AN[<path>] CS TS EX` can, halts at its failed test with no repair, and the line says so. Ferris refuses the switch when QS or SS comes before TS (so on `forge-quick`), since Update Skill cannot repair those skills from a test report, and he refuses `--repair` without its value
  - **How far it was tried.** Before 14.2 we ran `TS[<name>] EX --repair=gaps` twice on a copy of a small skill, with three wrong signatures planted in its text but not in its provenance map: once with a session per workflow, once in one session. Both runs found the three, repaired them in one repair, passed the next test and exported, with the skill's text as it was before the planting. Each cost about $11 to $12 (Claude Code's own estimate, with claude-opus-5-5 at effort high). The one session was compacted in the middle of the repair and still finished the chain. Not tried: a large skill, a second repair, a gap that needs a person
- **A fresh session after Create Skill, as advice.** A chain you start neither with `--headless` nor with `headless_mode: true` in your preferences runs in your session, as before, and asks you nothing between workflows: once Create Skill finishes and Test Skill is next, Ferris says in two sentences why Test Skill runs better in a fresh session (Create Skill alone fills most of a context window) and how to get one next time, then goes on in your session without waiting, so Test Skill is already running as you read it. Next time, set `offer_fresh_session: true` in your preferences (`_bmad/_memory/forger-sidecar/preferences.yaml`) to be asked at that point: Ferris then asks whether to go on in a fresh session. Say yes and he parks the chain and gives you the line to paste into a new session, `/skf-forger resume <run-id>` (`@Ferris resume <run-id>` works too), which picks the chain up at Test Skill from the journal. Say no, the default, and the chain goes on in your session. A script can instead start the chain with `--split-sessions`, which runs every workflow in a session of its own (see the point above). `--one-session` skips both the advice and the question
- **Safe halt on a missing input**: headless mode won't guess. When an alias lacks one of its arguments (for example `forge cognee`, which gives a target but no skill name) or a chain's first workflow lacks its input, the pipeline halts at step 1 before any work happens and names what is missing, except a chain led by `CS`. The parse does not judge a target's form: `forge cognee cognee` starts Brief Skill, whose input check only warns that `cognee` does not look like a URL or a path.
- **First run**: before Setup Forge has set a forge tier, a pick you start Ferris with that runs AN, BS, CS, SS, TS, US or AS (every alias does), such as `@Ferris forge-auto <repo-url>` or `@Ferris TS cocoindex`, gets one question first: set the tier first, or run the pick as given. For an alias or a chain, setting the tier first runs `SF <pick>`, the pick as one chain with SF ahead of it: an alias keeps its arguments (`SF forge-auto <repo-url>`) and each code its bracket (`SF AS[cocoindex] US TS`). For a pick that names one workflow, such as `TS cocoindex`, `BS`, `US cocoindex --from-test-report` or `audit cocoindex`, it runs SF, then the pick as given, with its arguments, its flags and its own questions. A `TS` pick with `--tier=` sets its own tier and runs at once. A bare repository URL first asks whether you mean QS or forge-auto, and only forge-auto then gets the tier question. A headless start asks nothing and stops with "No forge tier yet. Run SF first, or start the chain as `SF <pick>`." for an alias or a chain, or with "No forge tier yet. Run SF first, then `<pick>`." for one workflow. `SF` goes before any alias the same way, and the alias keeps its arguments and its threshold.
- Codes can be separated by spaces or by arrows: `AN[https://github.com/honojs/hono] -> CS -> TS -> EX`.

### Examples

| Command | What it does |
| --- | --- |
| `@Ferris forge-auto https://github.com/honojs/hono` | Zero-ceremony skill |
| `@Ferris forge-auto https://docs.example.com` | Docs-only skill |
| `@Ferris forge-auto https://github.com/honojs/hono --pin v4.6.0` | Pinned version |
| `@Ferris forge-quick @tanstack/query` | QS + TS + EX for TanStack Query |
| `@Ferris forge https://github.com/topoteretes/cognee cognee` | BS + CS + TS + EX with an explicit URL and name |
| `@Ferris maintain cocoindex` | AS + US + TS + EX for an existing cocoindex skill |
| `/skf-forger TS[cocoindex] EX --repair=gaps --headless --split-sessions` | TS + EX, with at most two repairs when the test fails, each workflow in a session of its own |

---

## Headless Mode

Add `--headless` or `-H` to any workflow command to skip all confirmation gates. Ferris auto-proceeds with the default actions (typically "Continue") and logs each auto-decision. Progress output is still shown: headless skips interaction, not reporting.

| Command | What it does |
| --- | --- |
| `@Ferris QS cocoindex --headless` | Quick skill with no interaction gates |
| `@Ferris TS cocoindex --headless` | Tests the cocoindex skill and ends with its `SKF_TEST_RESULT_JSON` line |
| `@Ferris EX cocoindex -H` | Exports the cocoindex skill with an auto-approved context update. A headless export needs a skill name or `--all` |

**A headless chain can run one workflow per session.** By default a chain such as `forge-auto` runs every workflow in the one `claude -p` call that starts it, as before. Add `--split-sessions` and it ends each session on a `SKF_PIPELINE_HANDOFF_JSON: {...}` line until its last workflow has run ([Pipeline Mode](#how-it-works)), so no workflow shares a context window with another. Skill Forge 15.0 plans to make this the headless default. This script runs every session of a split chain under `claude -p`, one after another, and prints what each session cost, which Claude Code reports to the caller (`total_cost_usd` in its JSON output), not to the workflow:

```bash
prompt='/skf-forger forge-auto https://github.com/honojs/hono --headless --split-sessions'
command -v jq >/dev/null || { echo 'this script needs jq' >&2; exit 1; }
sidecar=$( { uv run _bmad/scripts/resolve_config.py --project-root . --key modules.skf.sidecar_path || :; } |
  jq -r '."modules.skf.sidecar_path" | values | scalars | tostring | sub("^[{]project-root[}]([/\\\\]+|$)"; "./")')
[ -n "$sidecar" ] || { echo 'cannot read modules.skf.sidecar_path' >&2; exit 1; }
outcome="$sidecar/pipeline-result-latest.json"
before=$(cat "$outcome" 2>/dev/null || :)
while [ -n "$prompt" ]; do
  json=$(claude -p "$prompt" --output-format json) || { echo 'claude -p failed' >&2; exit 1; }
  text=$(printf '%s\n' "$json" | jq -r '.result')
  printf '%s\n' "$text"
  printf 'session cost (USD): %s\n' "$(printf '%s\n' "$json" | jq -r '.total_cost_usd')" >&2
  prompt=$(printf '%s\n' "$text" | sed -n 's/^SKF_PIPELINE_HANDOFF_JSON: //p' | tail -n 1 | jq -r '.prompt // empty')
done
[ -f "$outcome" ] && [ "$(cat "$outcome")" != "$before" ] ||
  { echo 'the last session wrote no pipeline result' >&2; exit 1; }
jq -e '.status == "success"' "$outcome"
```

A script can rely on two things in that line: the prefix `SKF_PIPELINE_HANDOFF_JSON: `, with one JSON object after it on the same line, and that object's `prompt`, the whole prompt to run in the next session. Run `prompt` as it is rather than building it: it names the chain's run, so two chains started side by side each resume their own. Run one copy of this script at a time in a project, though: every chain writes its result to the same `pipeline-result-latest.json`, so one copy can read the other chain's result as its own. The other keys (`status`, `run_id`, `resume_at` and `remaining`) are there for a person who reads the log, and a script should not depend on them: they may change in a later release.

A session that ends without a handoff line ends the chain. `.result` holds only a session's final message, not the result lines its workflows printed: the chain's outcome is the pipeline result file, `pipeline-result-latest.json` in Ferris's sidecar folder, which its last session writes, with a `status` of `success`, `partial` or `failed`, the steps that ran and where the chain stopped. Run from the project root, the script finds that folder as Ferris does: from `sidecar_path` in BMAD's config, through BMAD's resolver. It exits non-zero when `jq` is missing or `sidecar_path` does not read, when `claude -p` fails, when the last session wrote no pipeline result (it was cut off, so the file is as it was before the chain), and when the chain did not succeed. Without `--split-sessions` the same script runs the whole chain in its first `claude -p` call and stops there. A script that runs a chain with `claude -p` must pass `--headless`. By default a chain started without it asks nothing between workflows, but it can still ask before it starts (a missing first input, a sequence warning to confirm, the first-run tier question), and with `offer_fresh_session: true` in your preferences it also asks, once Create Skill finishes with Test Skill next, whether to go on in a fresh session. A `claude -p` session stops at any of these questions, with no one to answer.

You can also set `headless_mode: true` in your forge preferences (`_bmad/_memory/forger-sidecar/preferences.yaml`) to make headless the default for all workflows. For `/skf-init-forge` the preference only answers the orphan question: setup keeps its banner and health check, so a script that reads its envelope line passes `--headless` or `--quiet`. Headless never turns Tessl Review on: create-skill and test-skill send a skill to Tessl only when `tessl_review_workspace` is set in the same file, and then they do so in headless runs too.

**Exception: `/skf-init-forge` headless emits a single-line JSON envelope.** Unlike other workflows, `/skf-init-forge` with `--headless`, `-H` or `--quiet` skips its status banner and progress lines and ends on one prefixed envelope line. What setup guarantees is that this line is the run's final message, so it is exactly what `claude -p` prints; an interactive session or a `stream-json` reader may still see brief agent notes between tool calls. Such a run runs no health check: the `status: "success"` or `status: "tier_failure"` envelope, or a `status: "blocked"` envelope whose `error.reason` carries the diagnostic, is the final message. Two cases have no envelope: when SKF's scripts are not installed in the project (a directory that is not an SKF project, or a helper-missing halt because `bmad setup skf` has not installed them), there is no helper to build one, and when `uv` is missing, nothing can run the helper. Either way the run's one line is the bare halt reason. Pipelines should treat a missing envelope as a failure. When the forger runs `SF` as one step of a pipeline, setup displays the same line and hands control back to the forger, which keeps chaining. The success envelope looks like this:

```
SKF_SETUP_RESULT_JSON: {"skf_setup":{"status":"success","tier":"Deep","previous_tier":"Forge","tier_changed":true,"tools":{...},"tools_added":[...],"tools_removed":[],"config_path":"...","ccc_index":{...},"files_written":[...],"tier_override_active":false,"tier_override_invalid":false,"require_tier_satisfied":null,"warnings":[],"error":null}}
```

Parent skills and CI pipelines `grep` one line out of the workflow log to learn the outcome, with no ASCII-art parsing and no race against the [`forge-tier.yaml`](https://github.com/armelhbobdad/bmad-module-skill-forge/blob/main/skills/skf-init-forge/references/write-config.md) writer. Branch on the top-level `status` field (`success`, `tier_failure`, or `blocked`) rather than composing the outcome from `require_tier_satisfied` + `error`. A write failure arrives as `blocked`, with an `error.phase` of `step 2:write-tools`, `step 2:seed-sidecar` or `step 2:forge-data-dir`. The envelope schema is versioned at [`skills/bmod-skf/scripts/schemas/skf-setup-result-envelope.v1.json`](https://github.com/armelhbobdad/bmad-module-skill-forge/blob/main/skills/bmod-skf/scripts/schemas/skf-setup-result-envelope.v1.json) and asserted against on every emit.

Setup is not the only workflow whose result line is the run's final message: a headless Analyze Source, Create Skill (one brief, not `--batch`), Stack Skill, Test Skill, Quick Skill (one target, not `--batch`), Brief Skill (also under `[auto]`), Update Skill, Audit Skill, Drop Skill, Export Skill (a `--dry-run` too), Refine Architecture, Rename Skill, Verify Stack or campaign run hands its `SKF_ANALYZE_RESULT_JSON`, `SKF_CREATE_SKILL_RESULT_JSON`, `SKF_STACK_RESULT_JSON`, `SKF_TEST_RESULT_JSON`, `SKF_QUICK_SKILL_RESULT_JSON`, `SKF_BRIEF_RESULT_JSON`, `SKF_UPDATE_RESULT_JSON`, `SKF_AUDIT_RESULT_JSON`, `SKF_DROP_SKILL_RESULT_JSON`, `SKF_EXPORT_RESULT_JSON`, `SKF_REFINE_ARCHITECTURE_RESULT_JSON`, `SKF_RENAME_SKILL_RESULT_JSON`, `SKF_VERIFY_STACK_RESULT_JSON` or `SKF_CAMPAIGN_RESULT_JSON` line to the shared health check, which displays it last, after everything else it shows (under `--no-health-check`, Test Skill displays it itself as its last line). A Drop Skill `--dry-run` stops at its confirmation gate and displays its line itself, last. So does a Rename Skill `--dry-run`.

**Exception: `/skf-quick-skill` headless emits structured progress and result envelopes.** Headless `/skf-quick-skill` runs are first-class building blocks for batch automators. Four operational contracts go beyond per-gate auto-proceed:

1. **Per-step JSON progress events to `stderr`** at each step's entry, exit and HARD HALT, one line per event, with no pretty-printing:

   ```
   {"step":3,"name":"quick-extract","status":"start"}
   {"step":3,"name":"quick-extract","status":"done"}
   {"step":1,"name":"resolve-target","status":"halt","exit":3}
   ```

   `<name>` is the kebab portion of the step filename: `resolve-target`, `ecosystem-check`, `quick-extract`, `compile`, `write-and-validate`, `finalize`, `health-check`.

2. **Structured exit-code map.** Every HARD HALT exits with a stable code so pipelines branch on the failure class without grepping message text:

   | Code | Meaning             |
   | ---- | ------------------- |
   | 0    | success             |
   | 2    | input-invalid       |
   | 3    | resolution-failure  |
   | 4    | write-failure       |
   | 5    | overwrite-cancelled |
   | 6    | user-cancelled      |
   | 7    | finalize-blocked    |
   | 8    | ecosystem-redirect  |
   | 9    | state-conflict      |

3. **Error-variant result contract on every HARD HALT.** A `SKF_QUICK_SKILL_RESULT_JSON: {…}` envelope is emitted on `stderr` (always) and copied to `{skill_package}/quick-skill-result-latest.json` once the skill package holds `metadata.json` (any HALT from the write step onward, except the exit `9` ownership halt, which writes nothing on disk). The printed line holds absolute paths; in the file a path is relative to the project root, or starts with `~/` elsewhere under your home folder. The full population rules live in [`skills/skf-quick-skill/references/halt-contract.md`](https://github.com/armelhbobdad/bmad-module-skill-forge/blob/main/skills/skf-quick-skill/references/halt-contract.md) § "Result Contract on HARD HALT", and the envelope's schema is [`skills/bmod-skf/scripts/schemas/skf-quick-skill-result-envelope.v1.json`](https://github.com/armelhbobdad/bmad-module-skill-forge/blob/main/skills/bmod-skf/scripts/schemas/skf-quick-skill-result-envelope.v1.json).

4. **Success result contract.** A finished run prints one `SKF_QUICK_SKILL_RESULT_JSON: {…}` line on `stdout`. Its `summary` carries `quality_score` (the SKF Skill Check score of the written package, not a Test Skill score), `validation_issues`, `security_result` (the outcome of SKF's built-in security checks, which need no account or token: `pass` when they read every file of the package, less the image, font, audio and video files they count without reading, and found nothing (a text file whose bytes do not decode counts as read, though only in part, and the scan's note names it), `warn` when they reported findings, each `high` or `review` (a file they could not read is one), `skipped` when the scan did not run or did not finish), `repo_shape`, `language_resolution` and `active_pointer`, beside the top-level `headless_decisions` and `warnings`, such as `also_found_in` when a headless run kept the first registry's pick of a package name another registry also holds, or `security-scan-skipped` with the reason when `security_result` is `skipped` (the scan did not run or did not finish). The run also writes `quick-skill-result-latest.json` in the skill package.

**Batch mode (`--batch <file>`).** Drives N targets in sequence: each target runs steps 1 to 6, and the health check runs once, after the batch summary. Input format: one target per line, `#` comments (a whole line, or the rest of a line after its target) and blank lines ignored, optional per-line modifiers `language=<lang>` and `scope=<path>`. Each target's output lands in its own `{skill_package}/`; an aggregated summary writes to `quick-skill-batch-{ts}.json` and its `quick-skill-batch-latest.json` copy (**Batch summary file** below). Per-target boundary events (`{"batch":N,"target":"…","status":"start|done|fail",…}`) and a final `{"batch_summary":true,…}` event extend the per-step event stream above. The batch's result is the file that event's `summary_path` names: the `-latest` copy holds the last batch summary written, which may be another batch's. Without `--fail-fast` the batch runs every target, whatever an earlier target's outcome, and exits with the highest exit code among its failed targets (`0` when none failed); `--fail-fast` stops it at the first failed target and exits with that target's code. A batch refused before its first target, such as one whose file has a word that is no modifier after a line's target, writes no summary and exits `2`, `4` when its run folder cannot be written, or `3` when it stops as it starts, on a missing `uv`, a config it cannot load or a missing helper, `skf-quick-batch.py` included. A batch whose helper cannot hand out or record a target, or cannot summarize the batch, stops with exit `4` and a `batch-mode` halt line and skips the health check; a `batch_summary` event it already printed stays its result. Full input grammar in [`skills/skf-quick-skill/references/batch-mode.md`](https://github.com/armelhbobdad/bmad-module-skill-forge/blob/main/skills/skf-quick-skill/references/batch-mode.md).

**Batch summary file.** When the batch ends, the batch helper (`skf-quick-batch.py summarize`) writes the batch summary to `quick-skill-batch-{YYYYMMDD-HHmmss}.json` in `batch_output_path` (default `{skills_output_folder}/_batch/`; a Quick Skill setting, see [Customizing a Workflow](#customizing-a-workflow)), with `-2`, `-3` and so on when another batch ended in the same second, and copies it to `quick-skill-batch-latest.json` there (a copy, not a symlink):

```json
{
  "skill": "skf-quick-skill",
  "mode": "batch",
  "status": "success | partial | failed",
  "timestamp": "<ISO 8601 UTC>",
  "input_file": "<absolute path of the file passed to --batch>",
  "targets_total": 0,
  "succeeded": 0,
  "failed": 0,
  "fail_fast_triggered": false,
  "exit_code": 0,
  "results": [
    {
      "batch": 1,
      "target": "<line from batch file>",
      "status": "success | error",
      "exit_code": 0,
      "skill_package": "<absolute path or null>",
      "error_code": null,
      "quality_score": null
    }
  ]
}
```

`status` resolves as: `"success"` when `failed == 0`, a batch file with no target included (it ends at once, `targets_total` 0 and exit code `0`); `"partial"` when `failed > 0 && succeeded > 0`; `"failed"` when `failed > 0 && succeeded == 0`. `fail_fast_triggered` is `true` only when `--fail-fast` aborted the loop early; `targets_total` then reflects the count actually attempted, not the file's line count. Each `results[]` entry is one target in file order: its `batch` number, its `exit_code` and `error_code` (the `halt_reason` of its halt envelope, null on success), and its `quality_score`, the SKF Skill Check score of its success envelope (null when it failed or SKF Skill Check gave no score). Automators that branch on the single-target exit-code map read each target's own code in `results[]`.

**Batch events.** Beside the per-step events above, the batch helper prints a target's `start` event when it hands the target out (`next`), its `done` or `fail` event when it records the outcome (`record`) and one final `batch_summary` event (`summarize`), on stderr (`<n>` is the target's 1-based place in the parsed list, and `{batch_dir}` the batch's run folder, `_bmad-output/.skf-run/skf-quick-skill-*`):

```
{"batch":<n>,"target":"<target>","status":"start"}
{"batch":<n>,"target":"<target>","status":"done","exit":0}
{"batch":<n>,"target":"<target>","status":"fail","exit":<code>,"error_code":"<class>"}
```

```
{"batch_summary":true,"targets_total":N,"succeeded":K,"failed":M,"status":"<...>","fail_fast_triggered":<bool>,"exit_code":<code>,"summary_path":"<path>"}
{"batch_summary":true,"targets_total":N,"succeeded":K,"failed":M,"status":"<...>","fail_fast_triggered":<bool>,"exit_code":<code>,"summary_path":null,"warnings":["summary_write_failed: <dir>: <reason>"],"batch_file":"<path>"}
{"batch_summary":true,"targets_total":N,"succeeded":K,"failed":M,"status":"<...>","fail_fast_triggered":<bool>,"exit_code":<code>,"summary_path":"<path>","warnings":["<summary_write_failed or batch_file_write_failed>: <dir>: <reason>"]}
```

When the per-batch summary file cannot be written, `summary_path` is null and `batch_file` names `{batch_dir}/batch.jsonl`, which then holds the batch's result. When `summary_path` is set and the event still carries `warnings`, a later write failed: `summary_write_failed` means only the `-latest` copy failed, and `batch_file_write_failed` that only the summary line could not be added to `{batch_dir}/batch.jsonl`. The file `summary_path` names stays the batch's result.

**Exception: `/skf-brief-skill` headless emits a final result envelope and supports presets.** Headless `/skf-brief-skill` is a first-class building block for scripted brief generation (for example, seeding briefs for N SaaS SDKs that share scope and authority defaults). Three operational contracts go beyond per-gate auto-proceed:

1. **Pre-supplied inputs replace prompts.** Headless arguments are read at step 1's gate in place of the interactive menus: `target_repo`, `skill_name`, `from_brief`, `target_version`, `language_hint`, `scope_hint`, `source_type`, `source_authority`, `doc_urls`, `scope_type`, `include`, `exclude`, `scripts_intent`, `assets_intent`, `intent`, `force`, `preset`. Which arguments are required depends on what you ask for: `target_repo` and `skill_name` for a new brief, plus `doc_urls` when `source_type` is `docs-only`, or only `from_brief` to review an existing brief and write it to `forge-data/<name>/skill-brief.yaml`, in place when it already lives there (another brief already at that path needs `force`). SKF never guesses a missing `source_authority` or `scope_type`. It detects them from signals instead: `gh api user` against the repo owner for authority, and a five-rule heuristic ladder for scope. Without `include`, each `scope_type` takes a default, which the envelope's `warnings` names (`warn: headless boundary default <type>: ...`): `full-library` takes the modules the analysis found; `public-api` the files that define the names the entry points export, or the full-library boundaries when those cannot be traced; `component-library` the full-library boundaries plus the registry and demo patterns and every design-system variant; `specific-modules` the modules `intent` or `scope_hint` names. A `specific-modules` type that came only from the module-count rule falls back to full-library and records that in `scope.rationale`. `scope_type=reference-app` without `include`, and `scope_type=specific-modules` naming no module, halt with `input-missing` (exit `2`). Full grammar in [`skills/skf-brief-skill/references/headless-args.md`](https://github.com/armelhbobdad/bmad-module-skill-forge/blob/main/skills/skf-brief-skill/references/headless-args.md).

2. **Structured exit-code map.** Every HARD HALT exits with a stable code so pipelines branch on the failure class without grepping message text:

   | Code | Meaning                       |
   | ---- | ----------------------------- |
   | 0    | success                       |
   | 2    | input-missing / input-invalid |
   | 3    | resolution-failure            |
   | 4    | write-failure                 |
   | 5    | overwrite-cancelled           |
   | 6    | user-cancelled                |

3. **Final result envelope on every terminal exit.** Step 5 emits a single-line `SKF_BRIEF_RESULT_JSON: {…}` envelope on **stdout** on success, held until the health check, which displays it as the run's last line; every HARD HALT emits the same envelope shape on **stderr** with `status: "error"` and a typed `halt_reason` (`input-missing`, `input-invalid`, `forge-tier-missing`, `target-inaccessible`, `gh-auth-failed`, `write-failed`, `overwrite-cancelled`, `user-cancelled`). Full envelope schema and population rules in [`skills/skf-brief-skill/references/invocation-contract.md`](https://github.com/armelhbobdad/bmad-module-skill-forge/blob/main/skills/skf-brief-skill/references/invocation-contract.md) § "Result Contract (Headless)".

**Presets (`--preset <name>`).** Loads `{sidecar_path}/brief-presets/{name}.yaml` and merges its keys as defaults when Brief Skill reads the headless arguments, before it checks them. Headless arguments you pass explicitly override preset values. The preset file is YAML holding any subset of the headless arguments above; unknown fields are ignored with a warning. Presets help with repeated patterns, for example briefing 5 SaaS SDKs that all share `source_authority=community`, `scope_type=full-library` and `scripts_intent=none`.

**Other workflows emit result envelopes too.** In headless mode, AN, US, SS, AS, TS, VS, EX and campaign each print a single-line result envelope when they finish or halt: `SKF_ANALYZE_RESULT_JSON`, `SKF_UPDATE_RESULT_JSON`, `SKF_STACK_RESULT_JSON`, `SKF_AUDIT_RESULT_JSON`, `SKF_TEST_RESULT_JSON`, `SKF_VERIFY_STACK_RESULT_JSON`, `SKF_EXPORT_RESULT_JSON` and `SKF_CAMPAIGN_RESULT_JSON`. CS prints one `SKF_CREATE_SKILL_RESULT_JSON` line per finished brief on stdout (each `--batch` brief included) and one on stderr at every HARD HALT, in every mode (except when `uv` is missing as it starts), and once the skill's version folder under `forge_data_folder` exists (every finished brief, and a halt after step 7 creates it) writes `create-skill-result-<timestamp>.json` and its `-latest.json` copy there. SS checks its line against [`skills/bmod-skf/scripts/schemas/skf-stack-result-envelope.v1.json`](https://github.com/armelhbobdad/bmad-module-skill-forge/blob/main/skills/bmod-skf/scripts/schemas/skf-stack-result-envelope.v1.json). Drop Skill, Rename Skill and Refine Architecture, described below, each emit a single-line `SKF_*_RESULT_JSON: {…}` envelope on every terminal exit (`status: "success"` on the happy path, `status: "error"` with a typed `halt_reason` on any HARD HALT) and exit with a stable code, so automators branch on the failure class without grepping message text. All three honour the universal `cancel`/`exit`/`:q` affordance at any prompt (exit `6`, `halt_reason: "user-cancelled"`).

- **`/skf-drop-skill` (DS)**: exit `2` `input-missing`/`input-invalid` (including `--mode deprecate` on a skill with no manifest entry, a `keep` that names no version the drop can keep, and `version=older` with no older version left), `3` resolution-failure (`manifest-corrupt`, `nothing-to-drop`), `4` write-failure (`manifest-write-failed`, `context-rebuild-failed`, `delete-failed` for a failed full purge, `write-failed`), `5` state-conflict (`active-version-guard-refused`; `not-skf-output` for a folder SKF did not generate, a purge it cannot confirm, or a skill whose folder in `forge_data_folder` also holds other files), `6` `user-cancelled` or `headless-purge-forbidden`. Besides `status`, `exit_code` and `halt_reason`, the envelope carries `would_delete` (in a dry run of a purge, the folders the purge would delete), `result_path` (the per-run result file, `null` for a dry run or a halt; a per-run record that could not be written leaves `result_path` null with a `result_file_write_failed` warning) and `error` (the `phase` and `reason` of a halt). A `success` drop can still carry `warnings` that name what needs a manual fix (`context_rebuild_failed`, `active_link_dangling`, `delete_failed`, `verification_failed`), and any run can carry `customization_resolver_unavailable` when the customization resolver could not run. Exit codes in [`skills/skf-drop-skill/references/invocation-contract.md`](https://github.com/armelhbobdad/bmad-module-skill-forge/blob/main/skills/skf-drop-skill/references/invocation-contract.md) § "Exit Codes"; the envelope and full `halt_reason` list in the same file's § "Result Contract (Headless)".
- **`/skf-rename-skill` (RS)**: exit `2` `input-missing`/`input-invalid`, `3` resolution-failure (`manifest-corrupt`, `nothing-to-rename`), `4` write-failure (`copy-failed`, `write-failed`, `manifest-write-failed`; the context-file rebuild is best-effort and never halts), `5` state-conflict (`name-collision`, `source-authority-blocked`, `halted-for-concurrent-run` while another rename of the same skill holds its run lock or when this run's own lock went stale while it waited at a prompt, `not-skf-output` for a folder SKF did not generate, or a forge folder that also holds other files or that is a link, is not a folder, or cannot be listed; `flat-layout` for a skill not yet migrated; `verify-failed` when the old name would stay in the renamed files, found before anything is copied, a `--dry-run` included, or after the copy, which then rolls the rename back, so the old skill stays intact either way, see [Troubleshooting](/docs/troubleshooting.md)). The run lock is `.skf-rename-<name>.lock` in `forge_data_folder`, and it goes stale 60 minutes after it was taken or renewed: when no other rename of that skill is running, delete the lock file the message names, or wait until the time it gives, then run the rename again. When this run's own lock went stale at a prompt, nothing was changed: run the rename again. Exit codes in [`skills/skf-rename-skill/references/exit-codes.md`](https://github.com/armelhbobdad/bmad-module-skill-forge/blob/main/skills/skf-rename-skill/references/exit-codes.md); the envelope in [`skills/skf-rename-skill/references/invocation-contract.md`](https://github.com/armelhbobdad/bmad-module-skill-forge/blob/main/skills/skf-rename-skill/references/invocation-contract.md) § "Result Contract (Headless)".
- **`/skf-refine-architecture` (RA)**: exit `2` `input-missing`/`input-invalid` (`input-invalid` also covers a Verify Stack report with a `schemaVersion` other than `1.0`, a missing or doubled verdict table, or an unknown verdict token), `3` resolution-failure (`output-folder-unconfigured`, `forge-folder-unconfigured`, and `resolution-failure` when the result emitter or `scripts/skf-check-preservation.py` cannot start, when the refinement rules cannot be read, lack one of their six tables or break a tier rule (phase `init:rules`), or when the skill inventory helper (phase `init:inventory`, `gap-analysis:split` when it splits the pairs by scope, or `issue-detection:vs-report` when it writes the skill terms again) or the co-mention helper (phase `gap-analysis:comention`) is missing or its call fails, or the Verify Stack report validator (phase `init:feasibility-validator`) is missing), `4` write-failure (`write-failed`, and `preservation-failed` when the draft would lose or change a line of the original: at once in a headless run, or when the promotion still finds it after one rebuild), `5` state-conflict (`insufficient-skills`: no skill SKF generated was found), `7` `inventory-unreliable`, `8` `recovery-failed` (at step 3, the skill inventory step 1 saved can no longer be read (phase `issue-detection:exports`), the Verify Stack report cannot be read again, Verify Stack rewrote it during the run, or the refinement rules no longer pass step 1's check; the saved state is not enough to rebuild the findings; or a record of the draft's build or promotion is missing at step 6). Exit codes and the envelope in [`skills/skf-refine-architecture/references/exit-codes.md`](https://github.com/armelhbobdad/bmad-module-skill-forge/blob/main/skills/skf-refine-architecture/references/exit-codes.md).

**Reading the result lines.** Read the run's own line: a run that printed none has no result to read, whatever the process exit code (`claude -p` exits `0` when the agent ends its turn early): it was cut off, or could not write its result. Treat it as a failure, and never read a `-latest.json` result file in its place, since that file may then describe an earlier run. A Quick Skill or Create Skill `--batch` run is read from its `batch_summary` event and the summary file that event's `summary_path` names (the event plus the batch run folder's `batch.jsonl` when `summary_path` is null), never from `quick-skill-batch-latest.json` or `create-skill-batch-latest.json`: each holds the last batch summary written, which may be another batch's. The event comes before the health check, so a caller reads it from the session's output stream (`claude -p --output-format stream-json`) or transcript, not from the final message. A printed `batch_summary` event stays the batch's result even if a halt line follows it. A batch that printed no `batch_summary` event has no batch result, whatever the process exit code: a halt line of its own (phase `batch-mode`, or `on-activation` for Quick Skill and `on-activation:runtime` for Create Skill) says why it stopped, and with no halt line it was cut off or could not print its halt line. Each target it printed a `done` or `fail` event for ended as that event says, and a target with only a `start` event has no result. After a cut-off batch, run it again: a Quick Skill batch starts over from the first target, and a Create Skill batch run with the same briefs goes on with the brief it was working on. A cut-off run can also leave its run lock until the lock goes stale, 60 minutes after it was taken or renewed: Test Skill's `.test-skill.lock`, Update Skill's `.skf-update.lock` or Rename Skill's `.skf-rename-<name>.lock` ([Troubleshooting](/docs/troubleshooting.md#test-skill-stops-with-another-run-active)). Check each line's `status` field first (for US, `skf_update.status`). For most workflows it only says whether the run finished or stopped on an error, so read the outcome from the fields below: a TS run whose skill scores below its threshold still reports `status: "success"`, with `verdict: "FAIL"`. AN, CS, SS, AS, TS, EX and VS also give each outcome a stable exit code, which the line carries as `exit_code` (a CS halt has `2` to `6`).

| Workflow | Result line | Fields worth reading |
| --- | --- | --- |
| AN | `SKF_ANALYZE_RESULT_JSON` | `brief_paths`, `unit_counts` |
| CS | `SKF_CREATE_SKILL_RESULT_JSON` | `status`, `exit_code`, `phase`, `summary.halt_reason`, `summary.security_result` (`pass`, `warn` or `skipped`, the outcome of SKF's built-in security checks, on a success line; `pass` when SKF's built-in security checks read every file of the package, less the image, font, audio and video files they count without reading, and found nothing (a text file whose bytes do not decode counts as read, though only in part, and the scan's note names it)) |
| SS | `SKF_STACK_RESULT_JSON` | `mode` (`code` or `compose`), `stack_libraries`, `skill_package`, `quality_score` (the SKF Skill Check score SS records for the committed stack, `null` when SKF Skill Check gave no score; not a Test Skill score), `security_result` (`pass`, `warn` or `skipped`, the outcome of SKF's built-in security checks, on a success line; `pass` when SKF's built-in security checks read every file of the package, less the image, font, audio and video files they count without reading, and found nothing (a text file whose bytes do not decode counts as read, though only in part, and the scan's note names it)), `run_id`, `result_path`, `headless_decisions` and `warnings`, plus `exit_code`, `halt_reason` and `error` on a halt |
| US | `SKF_UPDATE_RESULT_JSON` | `skf_update.status`: `success`, `no-changes`, `detect-only` and `dry-run` are all good outcomes; `skf_update.security_result` (`pass`, `warn` or `skipped`, the outcome of SKF's built-in security checks; `pass` when SKF's built-in security checks read every file of the package, less the image, font, audio and video files they count without reading, and found nothing (a text file whose bytes do not decode counts as read, though only in part, and the scan's note names it)) on a `success` line |
| AS | `SKF_AUDIT_RESULT_JSON` | `drift_score`, `next_workflow` (`update-skill` whenever upstream moved; `create-stack-skill` in its place for a stack skill), `upstream_moved`, `upstream_ref` (a `maintain` pipeline passes it to US as `--target-ref`) |
| TS | `SKF_TEST_RESULT_JSON` | `verdict`, `score`, `threshold` |
| EX | `SKF_EXPORT_RESULT_JSON` | `context_files_updated` |
| VS | `SKF_VERIFY_STACK_RESULT_JSON` | `overall_verdict`, `coverage_percentage` |

**What a run cost.** Every result line can now carry a `cost` object, which holds only what the workflow can read for itself, never an estimate, and leaves out what it cannot:

| Field | Where it comes from | When it is there |
| --- | --- | --- |
| `started_at` | the clock stamp the run's id starts with (the run folder's name), which every workflow stamps in UTC; a stamp moved a few seconds forward because another run had taken the folder's name gives a start a few seconds late | Test Skill, Rename Skill, Audit Skill, Verify Stack and Refine Architecture, whose run ids start with the time the run started; a workflow whose run folder has a random name records no start |
| `wall_time_s` | the seconds from `started_at` to the moment the line was built | with `started_at` |
| `effort` | the `CLAUDE_EFFORT` variable Claude Code sets for the commands a session runs | under Claude Code |

A line with none of them has no `cost`. The model, tokens and dollars are not in it: Claude Code reports them to whoever started the session, not to the workflow, so read them from `claude -p --output-format json` (`total_cost_usd` and the per-model usage), as the script under the headless chain paragraph above does.

To run these without questions, pass their inputs as flags. Analyze Source takes `--project-path` (one path for an `AN[auto]` run, which exits 2 when given several), `--scope-hint` and `--intent-hint`. Both hints apply to an `AN[auto]` run too, and an interactive run defers the units outside `--intent-hint` before step 4 (you can restore them), where a headless run only ranks by it. Analyze Source also takes `--target-ref <ref>`, one tag or branch for every project path, written into every brief (not with `[auto]`, which pins with `--pin`), or `--target-refs <path:ref,...>`, one ref per path, written into each unit's brief (not with `--target-ref` or `[auto]`). Verify Stack takes `--architecture-doc`, `--prd` and `--previous-report` (`--previous-report none` skips the comparison with an earlier report). Refine Architecture takes `--architecture-doc`, `--vs-report-path` and `--scope-skills`.

---

## Customizing a Workflow

Every workflow ships a `customize.toml` with settings you can change. Do not edit that file: updates overwrite it. Put your changes in `_bmad/custom/<skill-name>.toml` (shared with your team) or `_bmad/custom/<skill-name>.user.toml` (just for you), for example `_bmad/custom/skf-test-skill.toml`. Start the file with a `[workflow]` line, as the bundled file does: the workflow ignores a setting above it without a warning of its own, while from BMAD 7.3.0 `bmad setup` lists it under `custom_incompatible`. A single value replaces the default; a list adds to it.

Write each value in the type it has in the bundled `customize.toml`: in quotes where that is a string, even an empty one (`default_threshold = "85"`), without quotes where it is a whole number (`quality_gate_soft_target = 85`), and as a list of strings where it is a list. From BMAD 7.3.0, `bmad setup` lists a value of another type, or a key the bundled file does not have there, under `custom_incompatible`. The one exception is `on_complete`, where `bmad setup` also accepts a list of strings, while SKF needs one string. That report does not change how a workflow reads your file. To clear it, see [Troubleshooting](/docs/troubleshooting.md#bmad-setup-lists-an-skf-override-as-incompatible).

These overrides are read by BMAD's customization script, `_bmad/scripts/resolve_customization.py`, which `bmad setup` installs with BMAD v7's core tools. Every workflow, and Ferris, runs that script through `uv` when it starts. When the script cannot run, the run prints one warning, `[activation/warn] customization_resolver_unavailable: <reason>`, and uses the bundled defaults, ignoring `_bmad/custom/`. A workflow also adds a warning naming `customization_resolver_unavailable` and its reason to the run's warnings, in the result envelope and result file of a run that writes them (Campaign logs it in its decision log, a `--headless` or `--quiet` Setup Forge run shows it only in its envelope, and an interactive Export Skill run only prints it). Where `bmad setup skf` has not run, a workflow stops at its config check before it reads any override (see [Troubleshooting](/docs/troubleshooting.md)). If BMAD's `_bmad/scripts/resolve_customization.py` alone is missing, SKF's helper stops with `not found` and names `bmad setup skf`, and the run warns `customization_resolver_unavailable: not found`. If SKF's own `skf-resolve-customization.py` alone is missing, the run warns `customization_resolver_unavailable: SKF helper skf-resolve-customization.py not found`. Either way the run uses the bundled defaults; ask the bmad skill to run `bmad setup skf`. Setup Forge and Quick Skill never reach that warning: they look for that helper, with every other helper their stage files declare, when they start, and stop there when one is missing, naming each: Setup Forge at phase `on-activation:helper-missing`, Quick Skill with exit `3` and `details.cause` `helpers-missing`.

Ferris reads `_bmad/custom/skf-forger.toml` and `_bmad/custom/skf-forger.user.toml` the same way when he starts, under an `[agent]` line, as his bundled file does (he ignores a `[workflow]` table there, and from BMAD 7.3.0 `bmad setup` lists it under `custom_incompatible`). An override there can add `activation_steps_prepend`, which runs once his config is loaded, `persistent_facts` (a `!` entry drops each earlier entry it names) and `activation_steps_append`, which runs after his greeting. His own run keeps his name, title and the other agent roster values as shipped, while BMAD's roster shows an `[agent]` name, title or icon override. He has no `on_complete`. When the script cannot run, the warning line opens his greeting.

Settings every workflow has:

- `persistent_facts`: rules the workflow keeps in mind for the whole run. Every workflow except Setup Forge, Drop Skill and Campaign loads every `project-context.md` in your project by default, at any depth, except in the folders this entry lists below. In a team or personal override, an entry that starts with `!` drops each earlier entry it names and loads nothing itself. To turn that default off for one workflow, add `persistent_facts = ["!file:{project-root}/**/project-context.md"]` under `[workflow]` in `_bmad/custom/<skill-name>.toml`. Drop Skill and Campaign ship no default: Drop Skill never reads the project context, and each Brief, Create and Test Skill run a campaign starts loads it on its own. To load it in Drop Skill or Campaign anyway, add `"file:{project-root}/**/project-context.md"` to the `persistent_facts` list under `[workflow]` in `_bmad/custom/skf-drop-skill.toml` or `_bmad/custom/skf-campaign.toml` (`persistent_facts = ["file:{project-root}/**/project-context.md"]` when the file has no such list). SKF's customization helper applies each such entry and expands each glob before a workflow reads the list: a `**` never enters a hidden folder, a folder reached through a link, any folder named `node_modules`, `bower_components`, `jspm_packages`, `elm-stuff`, `__pypackages__`, `site-packages`, `renv`, `vendor`, `deps`, `_build`, `lua_modules`, `vcpkg_installed`, `_opam`, `Pods` or `Carthage` (package managers write these, and one you wrote yourself, such as `apps/vendor/`, is skipped too), another repository (a folder below the one the walk starts from that holds a `.git`, `.hg`, `.jj` or `.sl`: a clone or a submodule) or a Python environment (a folder below the one the walk starts from that holds a `pyvenv.cfg` or a `conda-meta` folder), and the helper never loads a file under `_bmad-output/.skf-run/`, where a halted run keeps its source clones. The walk starts from the folder before the entry's first wildcard, your project root for the default entry, and that folder is read whatever it holds. To load a file from one of the other folders, spell the folder's name out in an entry of your own, such as `"file:{project-root}/vendor/house-rules/project-context.md"`. Any other folder is read, a git work tree with no `.git` in it (its git folder lies elsewhere) included, so a `project-context.md` from a dependency kept in one is loaded like your own files. To load only files you name, turn the default off with the `!` entry and add a `file:` entry for each after it, such as `persistent_facts = ["!file:{project-root}/**/project-context.md", "file:{project-root}/project-context.md"]`. When the customization script cannot run, the workflow reads the bundled list as written and loads each file its glob matches itself, skipping the same folders. Campaign's kickoff loader runs the same code for each skill's kickoff.
- `activation_steps_prepend` and `activation_steps_append`: extra steps to run before or after start-up.
- `on_complete`: a shell command to run after the workflow writes its result file, such as a notifier (Setup Forge and Verify Stack take an instruction instead, as below). Unlike BMad core, where `on_complete` is an instruction, these workflows hand the value to the shell, so an instruction such as "run Test Skill" fails. Write it as one string: BMad core's list form is not read as a command here. Every workflow except Campaign, Verify Stack and Setup Forge (Quick Skill and Stack Skill included) calls it from your project root with `--result-path=<result file>` (for Brief Skill, the `skill-brief.yaml` it wrote), and the hook is skipped when the emitter wrote no result file. A path in the result file is relative to that root when it lies inside the project (Test Skill's `report_path` stays absolute), and one in `summary` can start with `~/`, which the hook has to expand. Quick Skill's hook gets `--result-path=<skill package>/quick-skill-result-latest.json`, where the skill package is that file's folder, and is skipped when the emitter wrote no result file, or did not write that `-latest` copy. Analyze Source, Create Skill, Stack Skill and Update Skill pass their `-latest` copy too (`<forge_data_folder>/analyze-source-result-latest.json`, `<version folder>/create-skill-result-latest.json`, `<version folder>/create-stack-skill-result-latest.json` and `<version folder>/update-skill-result-latest.json`), and skip the hook, with a line that says so, when the run did not write it. Campaign runs it from your project root too, with `--report-path=<report>` when it wrote its report, and Setup Forge and Verify Stack carry it out as an instruction once they finish (Verify Stack at the end of step 6, once its run folder is deleted, before the health check). A failing command never fails the workflow, and the line that reports it gives the exit code and nothing the command printed, since an error can repeat the command: run it by hand to see why it failed. A workflow never runs it without saying so. Once the hook has run, an interactive run displays `Ran the on_complete hook from your customization:` and the value's first 80 characters, and a headless run displays the same sentence without the value. The run's result line and result file carry a fixed `on_complete:` entry in `warnings` that says a hook is set and never holds the value, since result files sit in folders you commit and headless output lands in CI logs. Never write a secret in this value: the agent reads it and may show its start. Keep the secret in an environment variable or in a script the hook calls. A quiet Setup Forge run displays only its line, which carries that entry. The entry never changes the run's `status` or exit code.

Useful settings in specific workflows:

- Test Skill `default_threshold`: the pass score of every run given no `--threshold` flag, ahead of a pipeline's default (empty by default: the pipeline's default, else 80). The bundled value is a string, so write the number in quotes, under the file's `[workflow]` line (add one if the file has none): `default_threshold = "85"`.
- Drop Skill `forbid_purge_in_headless`: any non-empty value blocks a headless purge (exit `6`, `headless-purge-forbidden`). The drop mode always comes from `--mode` or the prompt. An override file that fails to parse, the team one or your personal one, stops the customization script: the run warns as above and ignores both override files, which leaves the guard off, so write the value quoted, such as `"true"`. From BMAD 7.3.0, `bmad setup` also lists a TOML `true` or `false` here under `custom_incompatible`. Write it under the file's `[workflow]` line (add one if the file has none): `forbid_purge_in_headless = "true"`.
- Rename Skill: pass `--acknowledge-official` to let one headless run rename an `official` skill, and the decision is recorded in `headless_decisions`. `force_source_authority_in_headless = "true"` in a team or personal override is the standing approval for every headless run. Write the value quoted: SKF reads the TOML boolean `true` the same way, but from BMAD 7.3.0 `bmad setup` lists it under `custom_incompatible`. Write it under the file's `[workflow]` line (add one if the file has none): `force_source_authority_in_headless = "true"`.
- Refine Architecture `output_folder_path`: where it writes the refined document and the files beside it. Name it as `{project-root}/<folder>`, such as `{project-root}/docs/architecture`: a bare path resolves from the installed skill's folder, which every update deletes. Verify Stack's report always lands in `forge_data_folder`.
- Refine Architecture `refinement_rules_path`: your own copy of its refinement rules, started from the bundled `references/refinement-rules.md`. Keep it outside the skill folder, which every update overwrites, and name it as `{project-root}/<path to the copy>`, such as `{project-root}/_bmad/custom/refinement-rules.md`. It swaps only the six house-style tables (Gap Classification, Issue Classification, Issue Severity, VS Report Integration, Improvement Classification and Improvement Value), and a copy must keep the tier rules, or RA stops at its first step (exit `3`, `resolution-failure`).
- Verify Stack `persistent_facts`: a fact that gives the other names a document uses for a skill, such as "Our documents call the postgresql skill Postgres or PG.", lets coverage count those names too.
- `report_template_path` (Verify Stack and Campaign) and the other `*_template_path` settings, such as Test Skill's `test_report_template_path`, Audit Skill's `drift_report_template_path` and Analyze Source's `analysis_report_template_path`, point a workflow at your own copy of a template. Keep the copy outside the skill folder, which every update overwrites, and name it as `{project-root}/<path to the copy>`. Audit Skill and Campaign stop at the start of a run when the path names no readable file, naming the setting and the path. Test Skill and Verify Stack do the same in their first step, before they create the report: Test Skill once it has found the skill, Verify Stack once it has its input documents and the skills. Test Skill and Verify Stack also stop when the copy lacks a section heading their steps fill in. Verify Stack stops too when the copy has no table under `## Evidence Sources`, which its synthesis step fills in. `scoring_rules_path` and `output_formats_path` are gone: Test Skill's scripts own its scoring rules.

---

## Terminal Step: Health Check

All 15 workflows above share the same final step, a **health check** defined in [`skills/bmod-skf/scripts/shared/health-check.md`](https://github.com/armelhbobdad/bmad-module-skill-forge/blob/main/skills/bmod-skf/scripts/shared/health-check.md). This isn't a workflow you invoke directly; there's no command code and no menu entry. Each workflow ends with a local relay step, `references/health-check.md`, which points at the shared file, so the health check fires automatically once the main work is done. Ferris then reflects internally on the run:

- Did any step instruction lead the agent astray or cause unnecessary back-and-forth?
- Was any step ambiguous, forcing the agent to guess?
- Did a scenario arise that the workflow didn't account for?
- Were any instructions wrong or contradictory?

If the answer to all of these is "no", the health check ends with one line (`Health Check: Clean run. No workflow issues to report.`). If real friction was observed, Ferris drafts each finding as an issue, shows you the drafts, waits for your review and, on your approval, files them on this repo.

In headless mode the review gate takes its listed default, **[Q] Queue locally**: every finding is saved to `{forge_data_folder}/improvement-queue/` and nothing is submitted, unless you turn on `health_check_autosubmit` ([Submitting from headless runs](#submitting-from-headless-runs)). A `/skf-init-forge --headless` or `--quiet` run runs no health check: it ends on its envelope line.

**Zero overhead for clean runs. High leverage when something breaks.** The health check is honest-by-default: zero findings is the expected outcome. Fabricated issues would hurt the signal, so Ferris only reports what the agent actually experienced.

### Turning it off

The health check files its findings on the repository that `health_check_repo` names under `[modules.skf]` in BMAD's config. `bmad setup skf` writes the default, `armelhbobdad/bmad-module-skill-forge`, into `_bmad/config.toml`, and a config with no `health_check_repo` value uses that default too. To turn the health check off, set it to the empty string under `[modules.skf]` in `_bmad/custom/config.toml` (or `_bmad/custom/config.user.toml`, for you alone):

```toml
[modules.skf]
health_check_repo = ""
```

Only the empty string turns it off, and `bmad setup` and SKF updates keep it: setup asks only for the two folders, and neither changes a `health_check_repo` or `health_check_autosubmit` you set under `[modules.skf]` in `_bmad/custom/config.toml` or `_bmad/custom/config.user.toml`. With the value empty, every workflow ends with `Health Check: off.` and `Workflow complete.`: Ferris reviews nothing and sends nothing. SKF's helper reads both settings through SKF's preflight, which reads them through BMAD's resolver (`skf-health-check-seen.py settings`). A value that is not `OWNER/REPO` or `HOST/OWNER/REPO` (a URL, say) turns no check off: Ferris says so in one line and saves every finding to the local queue, submitting nothing. To file on another repository instead, set the key to `OWNER/REPO`, or to `HOST/OWNER/REPO` for one on a GitHub Enterprise Server host (log in to that host first, with `gh auth login --hostname HOST`, writing HOST as `gh` reads the host of a repository: one leading lower-case `www.` dropped, then in lower case), and give that repository the labels `health-check`, `workflow-improvement`, `bug`, `friction`, `gap`, `duplicate` and `possible-duplicate`, this repo's issue template ([`.github/ISSUE_TEMPLATE/workflow-health-check.md`](https://github.com/armelhbobdad/bmad-module-skill-forge/blob/main/.github/ISSUE_TEMPLATE/workflow-health-check.md)) and its dedup Action ([`.github/workflows/health-check-dedup.yaml`](https://github.com/armelhbobdad/bmad-module-skill-forge/blob/main/.github/workflows/health-check-dedup.yaml)). On a GitHub Enterprise Server host, the Action runs only once GitHub Actions is on there, its `runs-on` names one of the host's runners, the host can reach `actions/github-script` at the commit the Action pins, and those runners can run the Node version that commit's `action.yml` names in `runs.using`.

### What gets sent

Each finding Ferris files is one GitHub issue on `health_check_repo`, filed with your own GitHub account; on the default repository it is public. It is written in English, whatever language Ferris speaks with you. Its body holds the finding's Workflow, Step File, Section, Severity, Fingerprint, `Section fingerprint:` line and Defect Key, which SKF's helper writes; one sentence each for the Finding, Expected, Actual and Impact; two to five Evidence bullets; a Suggested Fix; and an Environment table with these rows:

| Field       | What it holds                                                                     |
|-------------|-----------------------------------------------------------------------------------|
| Date        | The date of the run                                                               |
| OS          | Your operating system, such as macOS 15.2 or Ubuntu 24.04                         |
| AI Editor   | The editor that ran the workflow, such as Claude Code or Cursor                   |
| Model       | The model that ran it                                                             |
| Forge Tier  | Quick, Forge, Forge+ or Deep                                                      |
| Run Mode    | `interactive`, or `headless` for a run with `--headless`, `-H` or `headless_mode` |
| SKF Version | The version of the SKF install that ran, as SKF's helper reads it                 |

The health check's writing rules keep your work out of the issue: its title, every section of its body and any comment Ferris posts on a matching issue describe SKF's instructions, and name no project, library, skill, file or path of yours and no secret, and the Evidence quotes only SKF's own files (its step files, SKILL.md files, shared files and scripts), never your project's code or the source a skill was built from. SKF's helper checks each draft as soon as it is written (`skf-health-check-seen.py check-draft`) and refuses one that names your project's folder or your home folder: Ferris rewrites those lines once, and a draft refused again is saved to the local queue, never filed. The gate shows you each draft in full, so you can check the rest before anything is sent. Before anything is filed, the seen-cache check sends the URL of an issue this machine already recorded, to read its state, and the dedup search sends the finding's fingerprints.

### The review gate

Before the gate, Ferris writes each finding's issue body to `{forge_data_folder}/improvement-queue/bodies/`. The gate shows each finding's title, the path of its draft and the draft's full text, then asks "Submit these findings as issues on `<health_check_repo>`, filed with your GitHub account?", saying public issues on the default repository and, for any other one, that they are public if that repository is:

- **[Y]** files the `bug` findings, and saves the `friction` and `gap` findings to the local queue.
- **[A]** files every finding.
- **[N]** discards every finding.
- **[E]** lets you revise the drafts first, then asks again.
- **[Q]** saves every finding to the local queue and files nothing.

What you approve is what is sent, but for these changes after the gate: when the defect was fixed before, a `## Regression` section linking that fix is added above the Finding, and a confirmed regression's title gains `REGRESSION: ` before its description; when you choose to file anyway at an open issue with the same fingerprint, the finding takes a more specific defect key, which rewrites its Fingerprint and Defect Key; and when you choose to comment on a matching issue, Ferris shows you the comment before it posts it.

**A defect in the health check itself.** When the health check's own instructions, [`skills/bmod-skf/scripts/shared/health-check.md`](https://github.com/armelhbobdad/bmad-module-skill-forge/blob/main/skills/bmod-skf/scripts/shared/health-check.md) and the `health-check-findings.md` beside it, which Ferris loads only when a run has a finding, or the helper or a `gh` command they run go wrong while it runs, Ferris drafts that as a finding of the workflow `health-check`, at most one per run, and shows any further one as a one-line note. It is never filed: whatever you choose but **[N]**, it is saved to the local queue for you to review and submit by hand, since a report the health check filed about itself could call for another.

### How findings are routed

- **Severity gate.** **[Y]** submits only `bug` findings live as GitHub issues. `friction` and `gap` findings, the most subjective categories, go to a **local queue** at `{forge_data_folder}/improvement-queue/` unless you choose **[A]** at the review gate. This keeps the high-signal reports (real defects) flowing to maintainers while the softer observations stay on your disk for you to batch or revisit.
- **Fingerprint dedup.** Every finding gets a 7-character fingerprint, a `sha1` hash of `severity|workflow|step_file|section|defect-key`. The defect key is one to four words naming the thing the fix would change (a function, a flag, a field or a rule), taken from the step file's or the code's own words; for a missing rule, it names the case the rule should cover. Two reports of the same defect that name the same thing get the same fingerprint, and two different defects in one section get different ones. The key is a name read from the source, not an LLM similarity judgment. SKF's health-check helper computes the fingerprint: it takes the section's slug from its heading and the key from the name, and writes the workflow and the step file in one form, so a report from a checkout, an install or a plugin gets the same fingerprint. That form is the one Skill Forge 12 hashed: the step file as `src/<workflow>/references/<file>.md`, and Setup Forge under its Skill Forge 12 name, `skf-setup`, though Skill Forge 13 renamed it `skf-init-forge` and moved the files under `skills/`. So a defect reported before SKF 13 keeps its fingerprint, and the next report of it finds the issue already filed. Before Ferris opens a new issue, it searches the repo for an open issue whose title carries the same fingerprint. If one exists, you choose: add a 👍 reaction (silent upvote), react and post a one-sentence note on how your environment differs, open a new issue anyway (only if you're certain it's distinct; Ferris then names the defect more specifically, since an issue under the same fingerprint would be closed as a duplicate), or skip. Re-reporting the same fingerprint is safe: it just adds to the signal count on the canonical issue. When no open issue carries the same fingerprint, Ferris searches for the section fingerprint, the same hash without the defect key, which each issue Ferris files also records in its body. It finds issues filed by an SKF version whose fingerprints carry no defect key, and other open reports from the same section, including one that named the same defect differently. Since every defect of one severity in one section shares that fingerprint, each is a possible match only: Ferris shows it to you with the same choices and never skips your finding or upvotes an issue on its own. Two reports of one defect often name it differently, so a report you open anyway can arrive as a new issue even when it duplicates an open one. The repository's dedup Action flags it: when another open issue records the same section fingerprint under a different defect key, it links each one in a comment and adds the `possible-duplicate` label, and leaves the issue open for a maintainer to decide.
- **Global seen-cache.** Once you've submitted or reacted for a given fingerprint, it's recorded at `~/.skf/health-check-seen.json` so the same user doesn't re-report the same defect across sessions or across different projects on the same machine, for as long as the issue it points at stays open. Once that issue is closed as completed, the suppression lifts on purpose: a fresh sighting of a fixed defect is a regression, and it gets reported and linked back to the original. A record written by an SKF version whose fingerprints carry no defect key never suppresses on its own, since it may be another defect's: Ferris shows you its issue as a possible match while it is open, links a fixed one as a possible regression without the REGRESSION title marker, and records your choice under the new fingerprint. A record of an issue on another repository than the one findings are filed on is ignored, since the cache serves every project on the machine.
- **Server-side safety net.** If two users race past the client-side search and both open issues with the same fingerprint, a GitHub Action on this repo catches it: the later issue is auto-closed as a duplicate, linked to the earliest open issue with that fingerprint (the canonical one), and a 👍 is added there to preserve the signal-count. An issue is never closed in favour of a later one, so two reports filed together never close each other. Without push access to this repo you can neither create a fingerprint label nor set one, so Ferris files your issue again without labels when its first try fails, and the Action labels it from its title, or from its Fingerprint and Severity sections, before it dedups it. Manual filers using the [issue template](https://github.com/armelhbobdad/bmad-module-skill-forge/issues/new/choose) feed the same pipeline.

**Net effect:** 1,000 users hitting the same bug produce **one canonical issue** with a reaction count of roughly 1,000, not 1,000 duplicate issues or a 1,000-comment thread. The maintainer sees population impact at a glance, and your report is never lost.

### Submitting from headless runs

A headless run has nobody at the review gate, so it saves every finding to the local queue. To let it file its `bug` findings, set this under `[modules.skf]` in `_bmad/custom/config.toml` (or `_bmad/custom/config.user.toml`):

```toml
[modules.skf]
health_check_autosubmit = true
```

Only the TOML boolean `true` turns it on: the default, `false`, or any other value, such as the string `"true"`, leaves it off. A headless run then files each bug finding as a new issue, after the same seen-cache check and dedup search. At an open issue that may report the same defect, it files nothing and saves the finding to the queue, since only you can choose to upvote, comment or file anyway. `friction` and `gap` findings always stay in the queue, as does a finding about the health check itself.

Filing runs `gh` and SKF's helper and writes files, and in a headless run nobody answers a permission prompt, so allow what the health check runs: its four `gh` commands, the helper `skf-health-check-seen.py` it runs with `uv run`, and its writes to `{forge_data_folder}/improvement-queue/` (`forge-data` by default), where it drafts each finding. In Claude Code, add these rules to `permissions.allow` in `.claude/settings.local.json` (or `.claude/settings.json`, to share them with your team; an Edit rule covers the Write tool too); other editors have their own allowlists for the same commands and folder:

```json
{
  "permissions": {
    "allow": [
      "Bash(gh auth status)",
      "Bash(gh issue list *)",
      "Bash(gh label create *)",
      "Bash(gh issue create *)",
      "Bash(uv run *skf-health-check-seen.py *)",
      "Edit(./forge-data/improvement-queue/**)"
    ]
  }
}
```

A headless run never upvotes or comments on a matching issue, so it needs no rule for `gh api` or `gh issue comment`; an interactive run asks you for those as usual. A rule outlasts the run: it applies to every later session in the project, so any agent working there can then search, label and file issues on any repository without asking. To keep the rules to the health-check repository, scope them with it: the health check puts `--repo` right after the subcommand of every `gh issue list`, `gh label create` and `gh issue create` it runs, so `Bash(gh issue list --repo armelhbobdad/bmad-module-skill-forge *)`, `Bash(gh label create --repo armelhbobdad/bmad-module-skill-forge *)` and `Bash(gh issue create --repo armelhbobdad/bmad-module-skill-forge *)` still match. For a `HOST/OWNER/REPO` value, write it in these rules, and allow `Bash(gh auth status --hostname HOST)` in place of the bare `gh auth status`, with HOST as `gh` reads the host of a repository: one leading lower-case `www.` dropped, then in lower case, `github.com` for any `*.github.com` name and `TENANT.ghe.com` for `api.TENANT.ghe.com`. Rules written for SKF 11.1.0 allow `gh search issues`, which the health check no longer runs: replace that rule with `Bash(gh issue list *)` or its scoped form. When a session refuses one of these `gh` calls, the health check makes no further `gh` call and saves the findings it has not filed to the queue, with a reason that says a call was refused. After a refused helper call or write it makes no further call of any kind, so it writes no queue file: it lists each finding it has not filed by the draft it already wrote under `{forge_data_folder}/improvement-queue/bodies/`, or by its text when it has none, with a reason that says one of its calls was refused.

### Submitting a queued finding

A queued finding is a file in `{forge_data_folder}/improvement-queue/` named `hc-<workflow>-<YYYYMMDD-HHmmss>.md` (UTC; `-2`, `-3` and so on when two share a second), holding its issue body exactly as it was drafted, with no frontmatter. A finding whose fingerprint is already queued, by an earlier run or the same one, adds no file: the health check rewrites that finding's file with the newest draft, so the queue holds one file per fingerprint, with the latest run's evidence and, for a regression, its regression section. The health check lists each one with the three commands that submit it, every argument quoted for a POSIX shell (bash, zsh, Git Bash or WSL): run the first two, the label create and the create (the first fails, harmlessly, when the label exists), or, without push access to the repository, the third alone, the create without labels, and the dedup Action labels the issue from its title. Written by hand, they read:

```bash
gh label create --repo armelhbobdad/bmad-module-skill-forge "<fingerprint>" --color "ededed" \
  --description "Health-check fingerprint dedup key"
gh issue create --repo armelhbobdad/bmad-module-skill-forge \
  --title "[health-check][<severity>][<fingerprint>] <workflow>: <short description>" \
  --label "health-check,workflow-improvement,<severity>,<fingerprint>" \
  --body-file <path-to-queued-finding>
```

Keep the full title: the dedup Action reads the severity and fingerprint from it, and the next reporter's search looks for the fingerprint there. A queue file written by an earlier SKF version opens with YAML frontmatter between two `---` lines: delete it before you pass the file to `--body-file`. A finding listed by its draft in `bodies/`, with the fingerprint `N/A` (SKF's helper was missing or could not fingerprint it), needs its fingerprint first: run the helper's `fingerprint` call, as the [issue template](https://github.com/armelhbobdad/bmad-module-skill-forge/blob/main/.github/ISSUE_TEMPLATE/workflow-health-check.md) says, with a `"short_description"` added to its names file, replace the draft's whole header, from `## Workflow` to the `## Defect Key` section, with the `body_header` it prints (the draft holds the section's heading and the defect's name where the slug and the key belong), and file it under the `title` it prints. Afterwards, delete the queue file.

### Please let workflows run to completion

If you cancel a workflow early, or interrupt the agent before the terminal step, the health check doesn't run, and any friction from that session is lost. When you have time, let each workflow reach its natural end. The health check is how SKF learns to do better.

### If the health check didn't run

You have two recovery options:

1. **Ask Ferris to run it now**, while the session context is still fresh:

   ```
   @Ferris please run the workflow health check for this session
   ```

   Ferris will load `shared/health-check.md` and reflect on what just happened, exactly as if the workflow had reached its natural end.

2. **Open an issue directly** with the [Workflow Health Check issue template](https://github.com/armelhbobdad/bmad-module-skill-forge/issues/new/choose) on this repo. Any concrete, evidence-based report helps: cite the specific step file and section where the friction occurred, and describe what you actually observed (not what you think the problem is).

Option 1 routes findings the same way a normal health check does (a GitHub issue, or your local queue). With option 2, you file the issue on GitHub yourself.

> **Note:** Some gates cannot be skipped even in headless mode. For example, Update Skill stops for a person when its merge leaves a `[MANUAL]` block orphaned or naming a renamed export. A headless run keeps a block that new content only moved, and records that decision.
