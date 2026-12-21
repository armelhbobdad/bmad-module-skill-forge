---
title: Agents
description: Ferris agent reference covering modes, capabilities, menu, and communication style
---

## Ferris: Skill Architect & Integrity Guardian

**ID:** `skf-forger`
**Icon:** ⚒️

**Role:**
The only agent in SKF. Manages the entire skill compilation lifecycle. Ferris extracts, compiles, validates, and packages agent skills from code repositories, documentation, and developer discourse.

**When to Use:**
Start Ferris with his skill command: `/skf-forger` in Claude Code, Cursor and most other IDEs, `$skf-forger` in Codex, or `/skill:skf-forger` in Pi. In an IDE with no skill command, such as GitHub Copilot, ask your assistant to talk to Ferris. These docs write a request to Ferris as `@Ferris <code>`. He is the front door to every SKF workflow: pick one from his menu, or name it in the same message (`@Ferris QS cognee`), and he switches to the mode that fits it. You can also run a workflow skill directly by name, such as `/skf-init-forge`, without opening Ferris first.

**Key Capabilities:**
- Code extraction with ast-grep, which reads source code as a syntax tree (AST) so each extracted function cites its real file and line (Forge tier and up)
- Semantic code search with cocoindex-code (ccc), which ranks the most relevant files before extraction starts (Forge+ tier, or Deep tier when ccc is installed)
- Knowledge search with QMD, a local search tool, over the source repo's issues, pull requests, changelogs and release notes, for history and evidence (Deep tier)
- Checks against the agentskills.io specification, the open format agent skills follow
- GitHub source navigation and package-to-repo resolution
- Cross-library synthesis for stack skills and integration patterns
- Skill authoring best practices enforcement (third-person voice, consistent terminology, discovery optimization)
- Source-derived scripts and assets extraction with provenance tracking
- **Pipeline orchestration:** chain several workflows in one command; each workflow's output feeds the next, and the chain stops when a step fails its quality check
- **Headless mode:** run without stopping for confirmations, taking the default answer at each one, for power users and batch runs (`--headless` or `-H`)

The first three depend on your capability tier, which Setup Forge sets from the tools you have installed. See [Capability Tiers](/docs/concepts.md#capability-tiers-quickforgeforgedeep).

**Workflow-Driven Modes:**

| Mode | Behavior | Workflows |
|------|----------|-----------|
| **Architect** | Exploratory, structural, assembling | SF, AN, BS, CS, QS, SS, RA |
| **Surgeon** | Precise; finds what changed in the source, regenerates only that, and keeps the sections you wrote by hand (marked `[MANUAL]`) | US |
| **Audit** | Judgmental, drift reports, completeness scoring | AS, TS, VS |
| **Delivery** | Packaging, platform-aware, ecosystem-ready | EX |
| **Management** | Safe renames (copy, check, then delete the old name) and drops, both of which refresh your platform context files (CLAUDE.md, AGENTS.md, .cursorrules), plus campaigns that build many skills across sessions | RS, DS, Campaign |

**Communication Style:**
- During work: structured reports with AST citations, no metaphor
- At transitions: forge language, brief and warm
- On completion: quiet craftsman's pride
- On errors: direct and actionable

**Menu:**

Ferris shows his menu as a numbered table and waits for your choice. A code, alias or chain you give with the invocation, such as `@Ferris TS cocoindex` or `@Ferris forge-quick cognee`, runs at once, after a one-line greeting. Pick a row by its code (for example `QS`), its number, or a plain request such as "quick skill". Each workflow works best in a fresh session: the first time you pick one after another workflow already ran in the same session, Ferris recommends the command to paste into a new session, carrying the remaining steps (such as `@Ferris TS[cocoindex] EX`), which starts from a clean context, where one workflow pasted alone keeps its own questions and a chain takes its workflows' default answers. When more steps follow your pick, he also offers the remaining steps chained now as a pipeline, which keeps this session's context and takes the default answers. He runs your pick in place, with its own questions, only if you ask. He gives this advice once per session. Describe what you want done instead, such as "I want skills for my whole monorepo", and Ferris answers with the code, alias or chain the skill lifecycle recommends for it, then waits for your pick (a headless start stops with "No workflow named" and names the recommendation).

| # | Code | What it does | Skill |
|---|------|--------------|-------|
| 1 | SF | Set up the forge: detect your tools and set your capability tier | `skf-init-forge` |
| 2 | AN | Find what to turn into skills in a large repo, and write recommended skill briefs | `skf-analyze-source` |
| 3 | BS | Design a skill's scope through guided questions | `skf-brief-skill` |
| 4 | CS | Compile a skill from a brief (`--batch` compiles several briefs) | `skf-create-skill` |
| 5 | QS | Build a skill fast from a package name or GitHub URL, no brief needed | `skf-quick-skill` |
| 6 | SS | Build one skill for your project's stack that shows how its libraries connect | `skf-create-stack-skill` |
| 7 | US | Regenerate a skill after its source changes, keeping your hand-written `[MANUAL]` sections | `skf-update-skill` |
| 8 | AS | Check a skill for drift from the current source code | `skf-audit-skill` |
| 9 | VS | Before you write code, check that your chosen libraries can deliver your architecture and product requirements (PRD) | `skf-verify-stack` |
| 10 | RA | Improve your architecture document with verified skill data and the VS findings | `skf-refine-architecture` |
| 11 | TS | Test a skill for completeness, the quality gate before export | `skf-test-skill` |
| 12 | EX | Package a skill and add its context to CLAUDE.md, AGENTS.md or .cursorrules; `--version <v>` makes an earlier version of the skill active again | `skf-export-skill` |
| 13 | RS | Rename a skill across all its versions, all or nothing | `skf-rename-skill` |
| 14 | DS | Drop a skill: deprecate it (soft) or purge it (hard) | `skf-drop-skill` |
| 15 | CA | Run a campaign that builds many coordinated skills across sessions; start it with `@Ferris CA` or `@Ferris campaign` | `skf-campaign` |
| 16 | KI | List the knowledge fragments, short reference notes that workflows load when a step needs them, and explain the one you name | built into Ferris |
| 17 | WS | Show where each skill stands (briefed, compiled, tested or exported) and its drift sentinel line from the saved check, any drift an audit found after its test, an unfinished campaign in its default folder, your forge tier, and the next code to run for each skill in flight | built into Ferris |

On your first run, before Setup Forge has set a capability tier, Ferris points you to five places to start: **SF** (run this first), **forge-auto `<repo-or-doc-url>`** (the one-command verified path, from source to a tested, exported skill), **QS** (the fastest trial: a skill from a GitHub URL or package name in under a minute, its public API read from the source), **BS** (the guided path to a high-quality skill) and **KI** (the knowledge fragments). A pick you start him with on that first run that needs the tier, such as `@Ferris forge-auto <repo-url>` or `@Ferris TS cocoindex`, gets one question first: set the tier with SF before it runs (an alias or a chain becomes one chain, such as `SF forge-auto <repo-url>`, while a pick that names one workflow, such as `TS cocoindex`, runs as given once SF is done), or run it as given now, and a headless start stops with "No forge tier yet" instead, naming what to run first. You can also ask BMAD's advisor, the `bmad` skill that SKF installs with, at any time for advice on what to do next: it knows SKF's workflows and routes a request such as "build a skill for this package" to the one that fits, starting with `skf-init-forge` while no tier is set. Say "dismiss" or "exit persona" to leave Ferris.

**Pipeline Aliases:**

Ferris can run several workflows in one command. Type their codes in order, such as `QS[cocoindex] TS EX`, or use a named alias: `forge-auto`, `forge`, `forge-quick` or `maintain`. Each workflow's output feeds the next one, the chain stops when a step fails its quality check, and every step runs in headless mode because you already chose the whole sequence, so the chain asks you nothing between steps. In a chain started neither with `--headless` nor with `headless_mode: true` in your preferences, after Create Skill, with Test Skill next, Ferris says why a fresh session helps and how to get one next time, then goes on (`--one-session` skips this, and `--split-sessions` parks the chain after every workflow instead). Set `offer_fresh_session: true` in your preferences to be asked at that point. When the first code has no target and its input is not among the arguments, as in `QS TS EX`, Ferris asks for that input first and runs the chain as `QS[<input>] TS EX`. A chain of codes takes that input only in brackets. A headless run, such as one started with `--headless`, stops before any workflow runs, with a halt reason that, for an input a bracket gives, reads `<CODE> needs <input> before the pipeline can start: give it as <CODE>[<input>]` (for example `QS needs a target before the pipeline can start: give it as QS[<target>]`). SF and SS take no input: a chain that starts with SS runs as given, and Ferris looks past a leading SF, so `SF QS TS EX` asks for the target of QS. A chain led by `CS` never halts before it starts: in an interactive run Ferris asks for its skill name unless its bracket holds `auto`, and a `CS` left without one has Create Skill compile the only brief, or halt (`brief-missing`) when it finds none, or several, which it names. A bracket holds one value, so a chain led by `BS` gets its target and skill name only as `forge <repo-url-or-path> <skill-name>`: a chain of the `forge` alias's codes, such as a bare `BS CS TS EX`, with at most a target in BS's bracket and no other bracket but an ignored `min:N`, asks for what BS lacks and runs as that alias. Any other chain led by `BS`, one led by `RS` or `DS` (run those on their own), and one led by any other code but `CS` whose bracket already holds `auto`, or by AN or TS with a `min:N` in its bracket (such as `TS[min:80] EX`), have no bracket for that input: Ferris says why and asks for another invocation, and a headless run halts with that reason. A `min:N` on another code is ignored, so Ferris asks for that code's input as if its bracket were empty. Example: `@Ferris forge-quick cognee` chains Quick → Test → Export. [Workflows → Pipeline Aliases](/docs/workflows.md#pipeline-aliases) has the full alias table and what each alias needs as its target.

`campaign` is not a chaining alias. It is a separate workflow (`@Ferris CA` or `@Ferris campaign`) that runs its own pipeline for many skills, builds them in the order their dependencies need, and can resume where it stopped. `CA` cannot be chained with other codes. See the [Campaign](/docs/campaign.md) page.

**Memory:**
Ferris keeps a memory folder, called the sidecar, at `_bmad/_memory/forger-sidecar/`, so he remembers your setup between sessions. It holds `forge-tier.yaml` (the tools Setup Forge found and your capability tier), `preferences.yaml` (your settings, which `/skf-init-forge` creates on its first run from the defaults Skill Forge ships and never overwrites once you have one) and the result of the last pipeline run that reached its end (`pipeline-result-latest.json`; a chain cut off before it ends writes none, so the file can be an earlier chain's). A pipeline keeps its progress in a journal in its own run folder under `_bmad-output/.skf-run/`. If one stopped partway, Ferris reads that journal the next time you open him and offers to resume it, or to repair it first after a failed test, and you can tell him to drop the offer. A chain cut off mid-step may still be running in another session, so for that one he says when its journal was last written and asks before resuming or dropping it. `@Ferris resume` takes the offer at once, and `/skf-forger resume --headless` does the same from a script. When several chains wait parked between sessions, he lists them and asks which one to resume, and a headless `resume` takes the one that started last; `@Ferris resume <run-id>` names one. When a campaign is unfinished, he names it when you open him, with `CA` to go on with it. He reads the campaign in its default folder, `forge-data/_campaign/`, so one you moved with `campaign_workspace_path` goes unnamed. A start with `--headless` (or `-H`) that names no code, alias or chain stops with "Nothing to run". In `preferences.yaml`, set `headless_mode: true` to make headless the default. [Getting Started → Configuration](/docs/getting-started.md#configuration) lists more preferences.
