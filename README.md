

<div align="center">

<img src="website/public/img/skf-logo-animated.svg" alt="Skill Forge Logo" width="120" />

# Skill Forge (SKF)

**Turn code and docs into instructions AI agents can actually follow.**

[![Quality & Validation](https://github.com/armelhbobdad/bmad-module-skill-forge/actions/workflows/quality.yaml/badge.svg)](https://github.com/armelhbobdad/bmad-module-skill-forge/actions/workflows/quality.yaml)
[![npm](https://img.shields.io/npm/v/bmad-module-skill-forge)](https://www.npmjs.com/package/bmad-module-skill-forge)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![BMAD Module](https://img.shields.io/badge/BMAD-module-blue)](https://github.com/bmad-code-org/BMAD-METHOD)
[![Python Version](https://img.shields.io/badge/python-%3E%3D3.11-blue?logo=python&logoColor=white)](https://www.python.org)
[![uv](https://img.shields.io/badge/uv-package%20manager-blueviolet?logo=uv)](https://docs.astral.sh/uv/)
[![Docs](https://img.shields.io/badge/docs-online-green)](https://armelhbobdad.github.io/bmad-module-skill-forge/)
[![Discord](https://img.shields.io/badge/Discord-Join%20Community-7289da?logo=discord&logoColor=white)](https://discord.gg/gk8jAdXWmj)
[![GitHub stars](https://img.shields.io/github/stars/armelhbobdad/bmad-module-skill-forge?style=social)](https://github.com/armelhbobdad/bmad-module-skill-forge/stargazers)

_Skill Forge analyzes your code repositories, documentation, and developer discourse to build verified instruction files for AI agents. In a skill compiled with Create Skill, almost every documented export cites its source: a specific `file:line`, or a documentation URL when there is no source to read. When Create Skill clones the source repository, the skill also records the commit it read._

**If SKF fixes your agent's API guesses, give it a ⭐. It helps others find this tool.**
**If it saved you an afternoon, [grab me a coffee ☕](https://buymeacoffee.com/armelhbobdad). It helps me keep forging.**

</div>

---

## The Problem

You ask an AI agent to use a library. It invents function names that don't exist. It guesses parameter types. You paste documentation into the context, and it still gets details wrong. You write instructions by hand, and they go stale the moment the code changes.

This isn't an edge case. It's the default experience.

For the full story behind SKF, read [_Hallucination has a line number_](https://medium.com/@armelhbobdad/hallucination-has-a-line-number-32209b4688de) on Medium.

## Before vs After

**Without SKF**, your agent guesses:

```python
import cognee

# Agent hallucinates: sync call, wrong parameter name, missing await
results = cognee.search("What does Cognee do?", mode="graph")
```

**With SKF**, your agent reads the verified skill:

```python
import cognee

# Agent follows the skill instruction:
# `search(query_text: str, query_type: SearchType = SearchType.HYBRID_COMPLETION, ...) -> list[SearchResult]`
# [AST:cognee/api/v1/search/search.py:L45]
results = await cognee.search(
    query_text="What does Cognee do?",
    query_type=cognee.SearchType.GRAPH_COMPLETION
)
```

The skill told the agent the real function name, the real parameters, and that the call is async, all traced to the exact source line. This example is from the real [`oms-cognee`](https://github.com/armelhbobdad/oh-my-skills/blob/main/skills/oms-cognee/1.6.14/oms-cognee/SKILL.md) skill in [**oh-my-skills**](https://github.com/armelhbobdad/oh-my-skills), SKF's reference output. Its provenance map records `search` as an ast-grep match at that line, which is what `[AST:...]` means; an export SKF reads by eye instead is cited `[SRC:...]`. The [**Verifying a Skill**](#verifying-a-skill) section below shows how to walk the citation chain yourself.

## Install

Linux, Windows, and macOS supported ([platform details](https://armelhbobdad.github.io/bmad-module-skill-forge/getting-started/#platform-support)). Requires [Node.js](https://nodejs.org/) >= 22, [Python](https://www.python.org/) >= 3.11, and [uv](https://docs.astral.sh/uv/) (Python package runner). The skills CLI that installs it needs Node.js 22.20 or later.

Skill Forge is a [BMAD](https://github.com/bmad-code-org/BMAD-METHOD) v7 module. From your project folder, install it with the skills CLI, pinned to a release tag (take the newest `v14.x.y` from the [releases](https://github.com/armelhbobdad/bmad-module-skill-forge/releases)), adding BMAD v7's `bmad` skill first when the project does not have it:

```bash
npx skills@~1.13.1 add "bmad-code-org/BMAD-METHOD/skills/core-tools#v7.3.0" --skill "*"
npx skills@~1.13.1 add "armelhbobdad/bmad-module-skill-forge#v14.6.2" --skill "*"
```

Skill Forge needs the `bmad` skill 7.2.1 or later. Tested with BMAD's core tools 7.2.1 and 7.3.0, each installed at its release tag with `skills@~1.13.1`.

Run both commands yourself, in your own terminal. Each asks where and how to install. When it could fetch findings from third-party scanners, it then shows a "Security Risk Assessments" table, with a link to the skills.sh page of each skill they flagged, and asks "Security findings flagged above. Proceed with installation anyway?", with No as the default. Read the table and those pages before you answer; with no table, read the skills' pages on skills.sh yourself, [Skill Forge's](https://skills.sh/armelhbobdad/bmad-module-skill-forge) and [BMAD's core tools'](https://skills.sh/bmad-code-org/BMAD-METHOD). Use a terminal that no coding agent opened, or the skills CLI asks nothing. An agent's install stops when the skills CLI could fetch a critical rating: run the command in your own terminal then, to see the review ([what the skills CLI asks](https://armelhbobdad.github.io/bmad-module-skill-forge/getting-started/#what-the-skills-cli-asks)).

Then ask your agent to run `bmad setup skf` (in Claude Code, `/bmad setup skf`): it asks where to save skills and workspace files. When setup completes, start Ferris, the SKF agent. Type `/skf-forger` in Claude Code, Cursor and most other IDEs, or `$skf-forger` in Codex. IDEs that load skills on their own, such as GitHub Copilot, start Ferris when you ask for him. Then give Ferris the menu code `SF`; this page writes that step as `@Ferris SF`. Ferris reports the tools it found and your capability tier, which is how much analysis those tools allow. `npx bmad-module-skill-forge@14 install` prints these steps for your project. See the [docs](https://armelhbobdad.github.io/bmad-module-skill-forge/getting-started/) for the details.

Coming from Skill Forge 13? Add Skill Forge again at the newest `v14.x.y` tag, in your own terminal as above, ask your agent to run `bmad setup`, then run `@Ferris SF`: [Upgrading from 13 to 14](https://armelhbobdad.github.io/bmad-module-skill-forge/upgrading-to-13/#upgrading-from-13-to-14) says what can end differently.

Coming from Skill Forge 12? `bmad migrate skf` moves its files into a backup and keeps your settings, from Skill Forge 10 and 11 too: see [Upgrading to SKF 13](https://armelhbobdad.github.io/bmad-module-skill-forge/upgrading-to-13/). On a BMAD v6 project, stay on Skill Forge 12 (`npx bmad-module-skill-forge@12 install`), or upgrade it to BMAD v7 first (`npx bmad-method@7 install`, answering Yes to its BMAD v6 question and selecting the modules the project had, then `bmad setup`) and continue at step 2 of the upgrade guide. Added Skill Forge as a custom module of BMAD v6's installer? From the project folder, run `npx bmad-module-skill-forge@13 update`, the command BMAD v6 names when it stops on Skill Forge 13 or later: it prints the BMAD v6 command that pins the source to Skill Forge 12, with the project's modules and IDEs filled in. To write that command yourself, `npx bmad-method@6 install --custom-source https://github.com/armelhbobdad/bmad-module-skill-forge@v12.0.1 --modules <modules> --tools <tools> -y`, put every module the project has but `core` and Skill Forge in `--modules` (`core` alone when there is none) and every IDE in `--tools`: without `--modules`, BMAD v6 removes any other custom module, one added with `--custom-source`, and adds `bmm` to a project without it. Keep Skill Forge selected in every later BMAD v6 run in that project: pass its `@v12.0.1` source again, or put `skf` in `--modules`. A run that leaves it out, such as `-y` with another module's `--custom-source` and no `--modules`, deletes `_bmad/skf/`, pinned to Skill Forge 12 or not. [Upgrading to SKF 13](https://armelhbobdad.github.io/bmad-module-skill-forge/upgrading-to-13/#who-upgrades) has the details. Installing Skill Forge 13 or later as a Claude Code plugin is not supported.

## Quick Start

1. **Set up your environment:** `@Ferris SF` _(Setup Forge)_ detects your tools and sets your capability tier
2. **Zero-ceremony path:** `@Ferris forge-auto <repo-or-doc-url>` _(Forge-Auto)_ turns a repo or doc URL into a verified skill in one command. It scopes and briefs the skill, compiles it with Create Skill, then tests and exports it, all on its own. The test aims for a 90% score but still passes a skill that scores 80% or more, and records the shortfall in the test report.
3. **Fast path:** `@Ferris QS <package-name-or-github-url>` _(Quick Skill)_ writes a best-effort skill with no brief and no provenance map. `@Ferris forge-quick <package-name>` also tests and exports it.
4. **Full quality path:** `@Ferris forge <repo-url> <skill-name>` chains Brief → Create → Test → Export automatically. For maximum control, run the same steps one at a time and start a fresh session before each: `@Ferris BS` _(Brief Skill)_, `@Ferris CS` _(Create Skill)_, `@Ferris TS` _(Test Skill)_, `@Ferris EX` _(Export Skill)_.

For producing **many coordinated skills** across sessions, `@Ferris campaign` _(Campaign)_ orchestrates the whole set with dependency tracking and resume.

> **Tip:** Start a fresh conversation before each workflow, or use pipeline mode to chain them automatically. SKF workflows load significant context; clearing between them prevents interference.

See the [workflows docs](https://armelhbobdad.github.io/bmad-module-skill-forge/workflows/) for all available workflows, pipeline aliases, and headless mode.

## Who Is This For?

- **You use AI agents to write code** and they keep guessing API calls wrong
- **You maintain a library** and want to ship official, verified instruction files so AI agents use your API correctly
- **You manage a codebase with many dependencies** and want a consolidated "stack skill" that teaches your agent how all the pieces fit together
- **You use a SaaS API or closed-source tool** with no public code: SKF can generate skills from documentation alone
- **You need different skills for different use cases** from the same target: compile multiple skills with different scopes from one repo or doc set (e.g., a core API skill and a migration guide skill)

## How SKF Compares

A skeptical reader is probably already considering one of these alternatives:

|                            | **Skill Forge**                           | MCP doc servers   | Hand-edited rules files    | awesome-\* lists |
| -------------------------- | ----------------------------------------- | ----------------- | -------------------------- | ---------------- |
| Reproducible from upstream | source commit, or doc URL and page hash   | varies; opaque    | whatever you wrote         | none             |
| Version-pinned & immutable | yes, per-version directories              | runtime-dependent | rots silently              | no               |
| Audit trail                | `provenance-map.json` + test + evidence   | depends on server | none                       | none             |
| Runtime cost               | zero (markdown + JSON)                    | a running process | zero                       | zero             |
| Lifecycle tooling          | rename, drop, update, export transactions | varies            | file surgery               | none             |
| Checkable by a reader      | yes, export by export, in three steps     | rarely            | no                         | no               |

The Skill Forge column describes a skill that Create Skill compiled from a repository it cloned, or from documentation pages it could fetch. A Quick Skill draft has no provenance map and no citations for its exports, and a stack skill records no commit in its `metadata.json`: it cites your project's code and installed libraries, or the skills it was composed from. [What each workflow records](https://armelhbobdad.github.io/bmad-module-skill-forge/verifying-a-skill/#what-each-workflow-records) has the details.

The others aren't bad. They solve different problems. **SKF solves exactly one: where a documented export comes from. The citation names a file and a line, or a documentation page, so you can check it against the source yourself.**

## How Skill Forge Fixes This

SKF extracts real function signatures, types, and patterns from code, docs, and developer discourse. In a skill compiled with Create Skill, almost every documented export cites where it came from: the file and line for code, or the page for docs. What it takes from discussions names the document it was read in. On top of that foundation:

1. **Version-pinned:** skills are stored per-version, so updating to v2.0 doesn't replace your v1.x skill. Compatible with [skills.sh](https://skills.sh) and [npx skills](https://www.npmjs.com/package/skills)
2. **Lifecycle tooling:** rename a skill, or deprecate or delete one version or the whole skill, without manual file surgery. Destructive operations are transactional.
3. **Follows an open standard:** skills comply with the [agentskills.io](https://agentskills.io) spec and work across Claude, Cursor, Copilot, and other AI agents

> **An exported skill has two files for your agent: `SKILL.md` (the full instruction set, loaded on trigger) and `context-snippet.md` (an always-on index, usually 650 to 1,400 bytes or about 160 to 350 tokens, that the export step injects into `CLAUDE.md` / `AGENTS.md` / `.cursorrules`, unless you set `passive_context: false`). Why both?** Per Vercel's agent evals, a docs index in passive context reached a **100% pass rate**, while skills reached **79%** only when the agent was told to use them, and 53% when it decided on its own (see [Skill Model → Dual-Output Strategy](https://armelhbobdad.github.io/bmad-module-skill-forge/skill-model/#dual-output-strategy)).

## Verifying a Skill

In a skill that Create Skill compiled from a remote repository it cloned, or from a folder that git tracks, with no uncommitted changes, you can check for yourself where an export comes from, in three steps. Start in the skill's original folder, not in an installed copy: `npx skills add` does not copy `metadata.json`, the file that names the source and its commit. For a skill you compiled, that folder is `skills/<name>/<version>/<name>/` in your project (by default). For a skill you installed, it is in the repository, or the folder on your disk, that you installed it from. The skills CLI records which one: in your project's `skills-lock.json`, or for a global install in `~/.agents/.skill-lock.json` (by default).

Other kinds of skill record less:

- **Quick Skill output:** it has no provenance map and no citations for its exports, and its `source_commit` holds only the tag or ref it read (empty for the default branch), so this audit does not apply to it.
- **A stack skill:** its `metadata.json` names no repository and no commit. It cites your project's code and installed libraries, or the skills it was composed from.
- **A skill built from any other local folder:** `source_repo` is that folder, and `source_commit` is the commit its git repository was on, or `null` outside git. Changes you had not committed are read too; when a file the skill cites holds some, Create Skill's evidence report says so, and Update Skill's does not. A folder that git ignores, unless it is a git repository of its own, gets the commit of the project around it, which holds none of its files.
- **A skill built from a repository that Create Skill did not clone:** its files were read from GitHub one by one. At Quick tier, they come from the default branch, and `source_commit` is the commit GitHub gave for that branch, if it gave one. After a failed clone, they come from the ref Create Skill resolved (the `source_ref` in `metadata.json`), or from the default branch when it resolved none, and `source_commit` is `null`.

[Verifying a Skill](https://armelhbobdad.github.io/bmad-module-skill-forge/verifying-a-skill/#what-each-workflow-records) lists what each workflow records. The three steps:

1. **Open the skill's `metadata.json`** (next to the `SKILL.md` in that folder) and read `source_commit` and `source_repo`.
2. **Find the export's citation** in `SKILL.md` or a file in `references/`: `[AST:<file>:L<line>]` or `[SRC:<file>:L<line>]`.
3. **Jump to the upstream repo at that commit**, open that file, find that line. The signature in the skill should match the one you're reading.

`provenance-map.json` lists the exports with their files and lines in one place. It is not in the skill's folder: it stays in the forge workspace of the project that compiled the skill (`forge-data/<skill>/<version>/` by default). So you have it for a skill you compiled, and for a skill you installed only when its repository shares it, as oh-my-skills does. Almost every export has a file and a line there, not all: [oh-my-skills names the ones that have none](https://github.com/armelhbobdad/oh-my-skills#dont-trust-us-audit-us).

For docs-only skills, the audit shape is the same, but `metadata.json` records no commit, the citations are `[EXT:{url}]` instead of a file and a line, and step 3 becomes "open the doc URL and confirm the signature matches."

If it doesn't, that's a bug, unless the skill was built from a local folder with changes you had not committed. For a skill from oh-my-skills, [open an issue there](https://github.com/armelhbobdad/oh-my-skills/issues); for one you compiled, [open one here](https://github.com/armelhbobdad/bmad-module-skill-forge/issues/new/choose). Falsifiability isn't a feature; it's the whole deal.

**Reference output: [oh-my-skills](https://github.com/armelhbobdad/oh-my-skills).** It holds four Deep-tier skills compiled by SKF (cocoindex, cognee, Storybook, uitripled), each shipping its full audit trail in-repo. Its [results table](https://github.com/armelhbobdad/oh-my-skills#the-four-skills-pinned) gives each skill's current score on a strict Skill Forge test of the version it ships, and links the report. A strict test can score under 100%, and [the points we lost](https://github.com/armelhbobdad/oh-my-skills#the-scores-including-the-points-we-lost) says where and why, the earlier failing tests included. Serves as both the worked example for this section and a public record of what the pipeline gets right and where its test still falls short.

## Help SKF Improve

Every workflow ends with a health check. If it finds a problem in SKF's own instructions, it shows you the drafted issues and, only if you approve, files them on GitHub with your account: the bug reports with **[Y]**, every finding with **[A]**. Duplicates are detected, so reporting a known problem again is safe. Friction notes and gaps go to a local queue unless you choose to submit them too. Headless runs queue every finding unless you set `health_check_autosubmit = true` under `[modules.skf]` in `_bmad/custom/config.toml`, which files their bug reports, and an empty `health_check_repo` there turns the health check off. **Please let workflows run to completion**, or [open an issue](https://github.com/armelhbobdad/bmad-module-skill-forge/issues/new/choose) directly. [Full details →](https://armelhbobdad.github.io/bmad-module-skill-forge/workflows/#terminal-step-health-check)

## Learn More

The docs are organized into three buckets: **Why** (start here), **Try** (do stuff), and **Reference** (look things up):

**Why**

- **[Why Skill Forge?](https://armelhbobdad.github.io/bmad-module-skill-forge/why-skf/)**: What SKF is for, who it suits, and when it is the wrong tool
- **[Verifying a Skill](https://armelhbobdad.github.io/bmad-module-skill-forge/verifying-a-skill/)**: The three-step audit recipe and scoring formula

**Try**

- **[Getting Started](https://armelhbobdad.github.io/bmad-module-skill-forge/getting-started/)**: Install, first skill, prereqs, and config
- **[Upgrading to SKF 13](https://armelhbobdad.github.io/bmad-module-skill-forge/upgrading-to-13/)**: Move a Skill Forge 12 install to the BMAD v7 module, keeping your settings, or a Skill Forge 13 install to 14
- **[Forge-Auto](https://armelhbobdad.github.io/bmad-module-skill-forge/forge-auto/)**: The zero-ceremony path, one command from a repo or doc URL to a verified skill
- **[Campaign](https://armelhbobdad.github.io/bmad-module-skill-forge/campaign/)**: Orchestrate many coordinated skills across sessions with dependency tracking and resume
- **[How It Works](https://armelhbobdad.github.io/bmad-module-skill-forge/how-it-works/)**: Plain-English walkthrough of one skill being built, end to end
- **[Examples](https://armelhbobdad.github.io/bmad-module-skill-forge/examples/)**: Real-world scenarios with full command transcripts
- **[Workflows](https://armelhbobdad.github.io/bmad-module-skill-forge/workflows/)**: All 15 workflows with commands and connection diagrams

**Reference**

- **[Concepts](https://armelhbobdad.github.io/bmad-module-skill-forge/concepts/)**: Seven key terms, including provenance, confidence tiers and drift
- **[Architecture](https://armelhbobdad.github.io/bmad-module-skill-forge/architecture/)**: Runtime flow, 7 tools, workspace artifacts, security, and the design decisions behind them
- **[Skill Model](https://armelhbobdad.github.io/bmad-module-skill-forge/skill-model/)**: Capability tiers, confidence tiers, output format, dual-output strategy, ownership model
- **[Agents](https://armelhbobdad.github.io/bmad-module-skill-forge/agents/)**: Ferris, the single AI agent that runs every SKF workflow
- **[BMAD Synergy](https://armelhbobdad.github.io/bmad-module-skill-forge/bmad-synergy/)**: How SKF pairs with BMAD v7: agents, Core Tools, TEA, Toolsmith, Creative, plugins and knowledge sources
- **[Troubleshooting](https://armelhbobdad.github.io/bmad-module-skill-forge/troubleshooting/)**: Common errors (forge setup, skill briefs, tier confidence, run locks, campaigns) and how to resolve them

## Acknowledgements

SKF builds on these excellent open-source tools:

<!-- tool-requirements:acknowledgements:start -->
<!-- The Tested on column is generated from skills/bmod-skf/scripts/shared/tool-requirements.yaml by `node tools/tool-requirements.js --write`: edit the Tool and Role in SKF cells here, and the tested versions in that file. -->

| Tool                                                             | Role in SKF                                                                                               | Tested on        |
| ---------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------- | ---------------- |
| [agentskills.io](https://github.com/agentskills/agentskills)     | Skill specification and ecosystem standard                                                                |                  |
| [GitHub CLI](https://cli.github.com/)                            | Source code access and repository intelligence (all tiers)                                                | 2.102.0, 2.107.0 |
| [ast-grep](https://github.com/ast-grep/ast-grep)                 | AST-based structural code extraction (Forge/Forge+/Deep tiers)                                            | 0.45.3, 0.51.3   |
| [ast-grep MCP](https://github.com/ast-grep/ast-grep-mcp)         | MCP server for memory-efficient AST queries (recommended)                                                 |                  |
| [cocoindex-code](https://github.com/cocoindex-io/cocoindex-code) | Semantic code search and file pre-ranking (Forge+; optional on Deep)                                      | 0.2.41, 0.2.44   |
| [QMD](https://github.com/tobi/qmd)                               | Local hybrid search engine for knowledge indexing (Deep tier)                                             | 2.8.3, 2.9.0     |
| [skill-check](https://github.com/thedaviddias/skill-check)       | SKF Skill Check is a Python port of its 1.2.0 rules, quality score and auto-fix (MIT License, David Dias) |                  |
| [tessl](https://tessl.io)                                        | Opt-in Tessl Review: AI-judge scoring of description and content                                          | 0.111.0, 0.130.0 |
| [BMAD Method](https://github.com/bmad-code-org/BMAD-METHOD)      | Agent-workflow framework that SKF extends as a module                                                     |                  |

<!-- tool-requirements:acknowledgements:end -->

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for guidelines.

## Changelog

Past releases are documented in [CHANGELOG.md](CHANGELOG.md).

## License

MIT License. See [LICENSE](LICENSE) for details.

---

**Skill Forge (SKF)**: a [BMAD](https://github.com/bmad-code-org/BMAD-METHOD) v7 module for agent skill compilation.

[![Contributors](https://contrib.rocks/image?repo=armelhbobdad/bmad-module-skill-forge)](https://github.com/armelhbobdad/bmad-module-skill-forge/graphs/contributors)

See [CONTRIBUTORS.md](CONTRIBUTORS.md) for contributor information.
