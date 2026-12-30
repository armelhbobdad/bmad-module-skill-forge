---
title: Getting Started
description: Install Skill Forge and generate your first skill.
---

## What a skill looks like

One command turns a library into a tested skill. Here's what an instruction in a cognee skill looks like:

```python
await cognee.search(  # [AST:cognee/api/v1/search/search.py:L45]
    query_text="What does Cognee do?"
)
```

In a skill compiled with Create Skill, almost every documented export carries a receipt: the file and line in the source it came from, or the documentation page. `AST` means ast-grep matched the definition there; an export SKF read by eye instead carries an `[SRC:...]` receipt and a lower confidence label. When Create Skill clones the source repository, the skill's `metadata.json` also records the commit SHA it read. Your AI reads these instead of guessing from training data, and you can open the source at that commit to confirm the function exists. If the skill and the source at that commit disagree, that's a bug. Quick Skill writes no receipts for its exports: it records only the tag or ref it read, and nothing when it read the default branch. A stack skill cites your project's code and installed libraries, or the skills it was composed from, and its `metadata.json` names no commit.

Want to see the full audit on a real shipped skill before you install anything? → [Verifying a Skill](/docs/verifying-a-skill.md).

---

## Install

Skill Forge is a BMAD v7 module: the skills CLI installs it, and BMAD's `bmad` skill sets it up. It works on any platform and requires Node.js ≥ 22, Python ≥ 3.11, and `uv` ([full tool matrix below](#prerequisites-full-reference)). The skills CLI needs Node.js 22.20 or later. Run the commands of steps 1 and 2 yourself, in your own terminal, not through your agent: each shows the security findings it could fetch, to read before you answer its last question ([What the skills CLI asks](#what-the-skills-cli-asks)). From your project folder:

1. **Add the `bmad` skill** (BMAD v7's core tools), when the project does not have it yet:

   ```bash
   npx skills@~1.12.2 add "bmad-code-org/BMAD-METHOD/skills/core-tools#v7.3.0" --skill "*"
   ```

   Skill Forge needs the `bmad` skill 7.2.1 or later. Tested with BMAD's core tools 7.2.1 and 7.3.0, each installed at its release tag with `skills@~1.12.2`.

2. **Install Skill Forge**, pinned to a release tag (take the newest `v14.x.y` from the [releases](https://github.com/armelhbobdad/bmad-module-skill-forge/releases)):

   ```bash
   npx skills@~1.12.2 add "armelhbobdad/bmad-module-skill-forge#v14.6.1" --skill "*"
   ```

   The skills CLI asks which agents to install it for, such as Claude Code, Cursor or Codex (unless it detects only one), and installs Ferris, the workflow skills and the module record, `bmod-skf/`, into `.agents/skills/`, which it always includes and which agents such as Cursor and Codex read, and into the skills folder of each other agent (for example `.claude/skills/`, as links to `.agents/skills/` with its recommended Symlink method), so your IDE loads them natively. Before it installs, when it could fetch findings from third-party scanners, it shows a "Security Risk Assessments" table, then asks "Security findings flagged above. Proceed with installation anyway?", with No as the default: read the findings before you answer. BMAD v7's installer can also do this step, with `npx bmad-method install -m "armelhbobdad/bmad-module-skill-forge/skills#v14.6.1"`. It shows no security findings, so it does not replace that review: read them on [skills.sh](https://skills.sh/armelhbobdad/bmad-module-skill-forge) first.

3. **Set it up:** ask your agent to run `bmad setup skf` (in Claude Code, `/bmad setup skf`). Setup asks where to save the skills SKF compiles (`skills/` by default) and its working files (`forge-data/`), writes your answers under `[modules.skf]` in `_bmad/config.toml`, and installs SKF's scripts into `_bmad/skf/scripts/`.

4. **Set up your forge:** run `/skf-init-forge`, or start Ferris and give him `SF`, as [Your first skill](#1-set-up-your-forge) shows.

`npx bmad-module-skill-forge@14 install` prints these steps pinned to its own version, leaving out step 1 when the project already has the `bmad` skill, and changes nothing.

**Coming from Skill Forge 12?** Follow [Upgrading to SKF 13](/docs/upgrading-to-13.md), which covers Skill Forge 12 or earlier (tested from 10.0.0): after step 3, `bmad migrate skf` moves the Skill Forge 12 files into a backup and keeps your settings. On a BMAD v6 project, stay on Skill Forge 12, which still installs with `npx bmad-module-skill-forge@12 install`. Added it as a custom module of BMAD v6's installer? Pin that source to the 12.0.1 tag instead: from the project folder, run `npx bmad-module-skill-forge@13 update`, which prints the BMAD v6 command for the project on that machine, then that command, and do both once on each machine. Until you do, BMAD v6 stops on Skill Forge 13 or later before it changes the project, and names that helper command. To write the command yourself, `npx bmad-method@6 install --custom-source https://github.com/armelhbobdad/bmad-module-skill-forge@v12.0.1 --modules <modules> --tools <tools> -y`, put every module the project has but `core` and Skill Forge in `--modules`, comma-separated (`core` alone when there is none), and every IDE in `--tools`: without `--modules`, BMAD v6 removes any other custom module, one added with `--custom-source`, and adds `bmm` to a project without it. Keep Skill Forge selected in every later BMAD v6 run in that project: pass its `@v12.0.1` source again, or put `skf` in `--modules`. A run that leaves it out, such as `-y` with another module's `--custom-source` and no `--modules`, deletes `_bmad/skf/`, pinned to Skill Forge 12 or not. The upgrade guide's [Who upgrades](/docs/upgrading-to-13.md#who-upgrades) gives the details, for another custom module, from a local folder or a git repository, and for a CI job too. To move to Skill Forge 13 or later, upgrade the project to BMAD v7 first (`npx bmad-method@7 install`, answering Yes to "Install BMad v7 into this v6 project?" and selecting the modules the project had, not the ones it preselects; then ask your agent to run `bmad setup`, which cleans up BMAD v6), then continue at step 2 of the upgrade guide. Installing Skill Forge 13 or later as a Claude Code plugin is not verified and not supported.

### What the skills CLI asks

Run `npx skills@~1.12.2 add` yourself, in your own terminal, not through your agent. Use a terminal that no coding agent opened, or the skills CLI asks nothing.

npm may ask a question of its own first: "Need to install the following packages", with `skills` at a 1.12 version, then "Ok to proceed?" npm 11.21.3 asks it on every run, because the command names a range of versions. Press Enter to accept: that downloads the skills CLI and installs no skill.

When it detects two or more agents, the skills CLI then asks, in this order:

- "Installation scope": Project installs into this folder.
- "Which agents do you want to install to?"
- "Installation method": Symlink is the recommended one.
- After a summary, when it could fetch findings, it shows a "Security Risk Assessments" table with each skill's ratings from third-party scanners (Gen, Socket and Snyk), then the findings and the skills.sh page of each skill they flagged. When a skill is flagged, it then asks "Security findings flagged above. Proceed with installation anyway?" Read the findings and those pages before you answer. No is the default, and installs nothing. When none is flagged, it asks "Proceed with installation?" instead.

When it detects no agent, it asks which agents first, then the scope. When it detects only one, it does not ask which agents.

**No table?** The skills CLI fetched no findings, which does not mean that no skill is flagged. The environment variables `DO_NOT_TRACK` and `DISABLE_TELEMETRY` can turn the ratings off. The skills CLI trims their value and compares it in any letter case: an empty value, `0` and `false` keep the ratings on, and any other value, spaces alone included, turns them off. It can also go without them when skills.sh answers too slowly, or when GitHub does not confirm that the repository is public. It then asks only "Proceed with installation?", and does not stop an agent. Read the skills' pages on skills.sh yourself before you answer: [Skill Forge's](https://skills.sh/armelhbobdad/bmad-module-skill-forge) and [BMAD's core tools'](https://skills.sh/bmad-code-org/BMAD-METHOD).

Run by an agent, the command asks none of this. When it could fetch a critical rating, it stops and installs nothing. The agent must then hand the command to you, never run it again in a way that skips the review. Otherwise it installs without asking anyone, so run it yourself then too. The ratings change from day to day, so a command that stopped yesterday can go through today, and the reverse.

The skills CLI takes a shell for an agent's when it carries the environment variables a coding agent sets, even when you type the command yourself. A hosted shell, such as Replit's, counts as an agent's too: before you run the command there, read the skills' pages on skills.sh. If it prints "Agent detected" in your editor's own terminal, run it in a terminal outside the editor; otherwise the editor's terminal works like any other.

### Updating Skill Forge

From your project folder, in your own terminal, add SKF again at the newer tag, `npx skills@~1.12.2 add "armelhbobdad/bmad-module-skill-forge#v14.x.y" --skill "*"`: the install above is pinned to a tag, and `npx skills update` keeps it on that tag. It asks what the install asked, so [read the security findings](#what-the-skills-cli-asks) before you answer. When it asks for the scope, choose the same one as in your first install. Then ask your agent to run `bmad setup` (in Claude Code, `/bmad setup`): it installs the new version's scripts and offers any migration the new version brings. Installed from the default branch, not a tag? `npx skills@~1.12.2 update`, then `bmad setup`, updates it: for each skill with findings, the skills CLI asks "Install the update for <skill> anyway?", with No as the default, and run by an agent it stops at a skill rated critical. Neither touches the skills you generated or your forge state (tier and preferences). Afterwards, run `@Ferris SF` so SKF re-detects your tools. The same steps take Skill Forge 13 to 14; [Upgrading from 13 to 14](/docs/upgrading-to-13.md#upgrading-from-13-to-14) says what can end differently after the move.

To find the newest tag, run `npx bmad-module-skill-forge@latest pin` from your project folder: it reads the releases from npm and prints the `npx skills add` command for the newest stable release of the major you have, or says there is nothing to move. Its command never moves you to another major (when a newer one is out, a note says so), and `pin --yes` runs the command it prints. That command names the scope, so the skills CLI does not ask for it. It asks its other questions, so run it in your own terminal too. In the home folder itself, where both scopes use the same `.agents/skills/`, the command names none and the skills CLI asks: choose the same scope as in your first install. When you answer No, `pin` says that nothing moved. Offline, it says it could not read the registry and points to the [releases](https://github.com/armelhbobdad/bmad-module-skill-forge/releases).

### Updating BMAD

Step 1 pins BMAD's core tools to a release tag, and `npx skills@~1.12.2 update` keeps them on it. To move to a newer BMAD release, such as from 7.2.1 to 7.3.0, add each BMAD module you have again at the new tag. Every project has the core tools; `/bmad status` lists the others. From your project folder, in your own terminal, run the line of each one you have:

```bash
npx skills@~1.12.2 add "bmad-code-org/BMAD-METHOD/skills/core-tools#v7.3.0" --skill "*"
npx skills@~1.12.2 add "bmad-code-org/BMAD-METHOD/skills/method#v7.3.0" --skill "*"
npx skills@~1.12.2 add "bmad-code-org/BMAD-METHOD/skills/toolsmith#v7.3.0" --skill "*"
```

Each line asks what the first install asked: [read the security findings](#what-the-skills-cli-asks) before you answer, and choose the same scope as then. Use these lines rather than an update command that `/bmad status` prints: that one leaves out the skills a new release adds, such as 7.3.0's `bmad-distill`.

Another module of BMAD's repository, such as Creative, takes the same line with its own folder (`skills/creative`). A module with a repository of its own, such as TEA, stays as it is until you add it again at one of its own tags.

Then ask your agent to run `bmad setup` (in Claude Code, `/bmad setup`):

- It refreshes BMAD's scripts in `_bmad/` and keeps your answers. From 7.2.1 to 7.3.0, these three modules ask nothing new.
- It asks before it removes the skills the new release retired: in 7.3.0, `bmad-ingest`, which `bmad-distill` replaces, and `bmad-qa-generate-e2e-tests`, which Amelia's `TEST` action replaces. Until you agree, it lists each as a problem, such as "does not list the skill 'bmad-ingest'", and does not call the install current.
- From 7.3.0, it checks your overrides in `_bmad/custom/`. When it lists a Skill Forge one as incompatible, correct it as [Troubleshooting](/docs/troubleshooting.md#bmad-setup-lists-an-skf-override-as-incompatible) shows, and do not delete a setting that is in effect just to clear the report.

Your Skill Forge skills, scripts and settings stay as they are.

**Did BMAD's own installer add the modules?** `npx bmad-method install` pins a module only when you name a tag. The lines above work for such an install too: they pin each module at the release Skill Forge is tested with, and show the security findings. The installer's own `npx bmad-method@7 update` moves every module installed without a tag to the newest commit of its default branch, Skill Forge included, and shows no security findings.

**BMAD from a plugin?** Update it through your tool's plugin manager, then run `bmad setup` ([BMAD Plugin Installs](/docs/bmad-synergy.md#bmad-plugin-installs)).

Two changes in BMAD 7.3.0 reach a Skill Forge project:

- **Amelia (`bmad-agent-dev`) builds.** `bmad-build` and `bmad-build-auto` run only when you call them by name, and Amelia does not read the overrides you wrote for them. If one keeps a content skill in `persistent_facts`, [move it to her file](/docs/bmad-synergy.md#implement-and-validate).
- **`bmad-project-context` edits the whole of `AGENTS.md`,** and a retrospective can propose cutting lines from it. When either proposes to move or delete SKF's section, keep it ([why](/docs/bmad-synergy.md#delivery-and-lifecycle-in-a-bmad-project)).

### The helper CLI

The npm package, `bmad-module-skill-forge`, is a helper that installs nothing. Run it from your project folder:

- `npx bmad-module-skill-forge@latest install` and `npx bmad-module-skill-forge@latest update` print the install steps or the Skill Forge update steps above, with Skill Forge pinned to the helper's version, and change nothing. Under steps that install with the skills CLI, they say how to read its security review, and, on a Node.js older than that CLI needs, to update Node.js first. The command that adds SKF again names the scope of your install, `-p` for the project or `-g` for the home folder, so the skills CLI does not ask for it. Run in the home folder itself, they name none, and it asks. Before Skill Forge 13 or later is set up, both print the setup steps left. When the installed Skill Forge is the helper's version or newer, they do not add SKF again: they start with `bmad setup`, needed after any re-add at a tag, and name a newer helper's `update` for a later release. In a project that still holds Skill Forge 12 they add the migration step after setup, and in a BMAD v6 project they say to stay on Skill Forge 12: for a custom module of BMAD v6's installer, with the pin command above, the project's modules and IDEs filled in. When a newer SKF version is published, each command then prints the update notice, which names `update`, or `pin` for a project install pinned to a tag and for one only in the home folder, unless you run the command there. In a BMAD v6 project it always names `update`. The `@latest` suffix forces npx to fetch the newest published version instead of reusing a cached copy from a previous run.
- `npx bmad-module-skill-forge@latest pin` prints the command that moves a Skill Forge install pinned to a release tag, a prerelease tag or a commit to the newest stable release of its major on npm, leaving out prereleases and deprecated versions, and changes nothing. Under the command, it says how to read the security review, as `install` and `update` do, and, in a shell the skills CLI takes for an agent's, to run the command yourself, in a terminal that no coding agent opened. `--yes` runs that command, passes it no answer to that review, and then says whether the install moved: a No moves nothing, and is no failure. In a shell it takes for an agent's, the skills CLI asks no security question, so `pin` then says so and links the skills.sh pages to read. A 13.x install moves to the newest 13.x, with a note that a newer major is out, and an install on a release candidate moves once a stable release of its major is newer. An install on a commit is told that `npx skills@~1.12.2 update` keeps it on that commit. The command has `-p` for an install in the project and `-g` for one in the home folder, and neither when you run `pin` in the home folder itself. An install that `skills-lock.json` records from the default branch, another branch or a local folder has nothing to move: `npx skills@~1.12.2 update` updates one from a branch. In a BMAD v6 project `pin` prints what `update` prints there: to stay on Skill Forge 12, or first to fix a `_bmad/skf/`, or the scripts folder in it, that it cannot read. `--yes` runs nothing there. It exits 1 when it finds no Skill Forge 13 or later, or, outside a BMAD v6 project, cannot tell which version is installed, cannot read the registry, or, with `--yes`, runs a command that fails.
- `npx bmad-module-skill-forge status` shows which Skill Forge the project holds (13 or later, 12 or earlier, both or none), its version, your `[modules.skf]` settings and your forge tier. Below them it prints the [tool report](#the-tool-report), which lists each tool installed now against its minimum version, with the command that upgrades it, and then any Skill Forge 12 files a migration would move.
- `npx bmad-module-skill-forge migrate` converts a Skill Forge 12 install once Skill Forge 13 or later is set up: see [Upgrading to SKF 13](/docs/upgrading-to-13.md).
- `npx bmad-module-skill-forge uninstall` removes a Skill Forge 12 install. Over a Skill Forge 12 install with Skill Forge 13 or later there too, it exits 1 and changes nothing, and says what to run instead: `migrate`, or `npx bmad-module-skill-forge@12 uninstall` in a BMAD v6 project or when Skill Forge 13 or later is installed only in the home folder. For Skill Forge 13 or later it prints the two removal steps and changes nothing: ask your agent to run `bmad remove module skf`, then remove what is left with `npx skills@~1.12.2 remove`. Neither removes the skills you generated, your `forge-data/` or the SKF section in `CLAUDE.md`, `AGENTS.md` or `.cursorrules`.

### The tool report

`status` checks the tools SKF uses, against the minimums of the SKF version installed in the project, and prints one line per tool: the version it found and how that version compares with the tool's minimum. For example:

```
  Tools
    Node.js   24.21.0  ok
    ast-grep  0.42.2   upgrade to >= 0.45.3   npm install -g @ast-grep/cli@latest
    ccc       -        optional, Forge+ tier  https://github.com/cocoindex-io/cocoindex-code
```

Each tool reads `ok`, `upgrade to >= <minimum>` with the command that upgrades it, `missing` or `optional` with where to get it, or `installed, version unknown` when SKF cannot read its version. The minimums are the ones in the [Prerequisites](#prerequisites-full-reference) table. With no SKF installed in the project, it checks no tool and says so. The check waits at most about 3 seconds for the tools to answer and never changes the command's exit code. It runs no tool from your project folder and never runs `npx`, so `tessl`, which SKF runs through `npx`, reads as `optional, runs through npx` when it is not installed. It never runs `tessl` either: on a tessl that has never run, any tessl command accepts tessl's Terms. It reads tessl's version from the name of the binary tessl installs, the one tessl's npm and Homebrew packages also run. An `@tessl/cli` before 0.63.0 is tessl itself, so its package gives the version. tessl reads `installed, version unknown` when it was installed with winget, pnpm or Volta, when an npm or Homebrew tessl's binary is not installed at `~/.local/bin/tessl` (`%LOCALAPPDATA%\tessl\bin\tessl.exe` on Windows), or when two files in tessl's `versions` folder have the size of the Windows copy, `tessl\bin\tessl.exe`. The report has no line for skill-check or for a security scanner, even in a project whose Skill Forge 5.0 to 13.0 still lists them: those releases run skill-check through `npx` and, from 10.0, the security scanner through `uvx`, with nothing to install, and from 14.0 SKF Skill Check and the security checks are SKF's own helpers.

A tier tool below its minimum does not count toward your tier. With an ast-grep older than 0.45.3, `@Ferris SF` leaves you at Quick, whatever else you have installed. Setup's FORGE STATUS report then shows an upgrade line for the tool, and a `--headless` or `--quiet` setup adds a `tool_below_minimum` warning to its `SKF_SETUP_RESULT_JSON` envelope. Upgrade the tool and run `@Ferris SF` again. A tool with no minimum, or one whose version SKF cannot read, never lowers your tier.

---

## Your first skill

**Talking to Ferris.** These docs write each command as `@Ferris <code>`, which means "ask Ferris to run this". First start Ferris in your IDE. In Claude Code, Cursor and most other IDEs, type `/skf-forger`. In Codex, type `$skf-forger`, and in Pi, `/skill:skf-forger`. Some IDEs have no command: ask to talk to Ferris and the IDE loads him. When Ferris shows his menu, type the code, for example `SF`. Each workflow is also a skill of its own, so `/skf-init-forge` runs Setup Forge without the menu. To leave Ferris, say `dismiss`.

### 1. Set up your forge

```
@Ferris SF
```

This detects your tools and their versions, sets your capability tier (Quick, Forge, Forge+ or Deep, depending on which tools you have; a tool counts only at its minimum version or newer, so an ast-grep older than 0.45.3 leaves you at Quick), and initializes the forge environment. Run it once per project, and again whenever you install, upgrade or remove one of the tools listed under [Prerequisites](#prerequisites-full-reference), so SKF picks up the change.

### 2. Generate your first skill

**Zero-ceremony path (forge-auto):**
```
@Ferris forge-auto https://github.com/honojs/hono
```

One command turns a repo URL (or a doc URL) into a verified skill. It scopes the skill, writes its brief, compiles, tests and exports it, with no configuration. The test aims for a 90% score: a skill scoring 80% or more still passes, and the test report records the gap; one below 80% stops the run. If you only read one thing, [start with forge-auto](/docs/forge-auto.md).

**Fastest path (Quick Skill):**
```
@Ferris QS https://github.com/bmad-code-org/BMAD-METHOD
```

Ferris reads the repository, extracts the public API, and generates a skill in under a minute. It is a best-effort draft: it lists the exports and usage examples but carries no receipts for its exports, so use `forge-auto` or `forge` when you need receipts. The skill lands in your skills folder (`skills/` by default) under `<name>/<version>/<name>/`, as `SKILL.md`, `context-snippet.md` and `metadata.json`. Quick Skill stops there. To test and export the skill in the same run, use `@Ferris forge-quick <package-or-url>` instead, or run `@Ferris TS` and then `@Ferris EX`, each in a fresh session.

**Targeting a specific version:** Append `@version` to pin the skill to a library version:
```
@Ferris QS cognee@1.6.14
```

**Full quality path (pipeline mode):**
```
@Ferris forge https://github.com/cocoindex-io/cocoindex cocoindex
```

`forge` chains Brief → Create → Test → Export. It needs an explicit repo URL **and** a skill name because it starts with Brief Skill (BS), which doesn't guess targets. If you just want a fast skill from a package name, use `@Ferris forge-quick cognee` instead: that starts with Quick Skill (QS), which looks the name up on npm, PyPI or crates.io (falling back to a web search) to find its source repo.

Or one workflow per session:
```
@Ferris BS    # Brief: scope and design the skill
# (clear session)
@Ferris CS    # Create: compile from the brief
# (clear session)
@Ferris TS    # Test: verify completeness
# (clear session)
@Ferris EX    # Export: package for distribution
```

> **One workflow per session.** Each SKF workflow loads step files, knowledge fragments, and extraction data into the LLM's context as it executes. Running a second workflow in the same session can cause leftover context to interfere: stale references, mode confusion, or degraded output. Clear your session (start a new conversation) before invoking a new workflow. Pipeline mode (for example `@Ferris forge-auto` or `@Ferris forge`) runs several workflows in one session and answers each question with its default instead of stopping to ask; for manual control, start fresh between each one. Ferris keeps your forge tier and preferences on disk in `_bmad/_memory/forger-sidecar/`, so a new session loses no configuration.

### 3. Install the skill in your project

Export adds a short index of the skill to `CLAUDE.md`, `AGENTS.md` or `.cursorrules`. That index points at your IDE's skill folder, for example `.claude/skills/<name>/`. The skill itself is written to `skills/<name>/<version>/<name>/` (your `skills_output_folder`), so install it once. Export prints the command, for example:

```
npx skills@~1.12.2 add ./skills/cognee/1.0.0/cognee
```

Keep the leading `./`. Without it, the `skills` tool reads the path as a GitHub repository and fails. If your agent does not see the skill yet, reload or restart your IDE.

### 4. Stack skill (for full projects)

```
@Ferris SS
```

Analyzes your project's dependencies and generates a consolidated stack skill with integration patterns.

> **After every workflow:** Ferris runs a **health check**, a short review of the session that captures any friction, bugs, or gaps in SKF's own instructions. Clean runs exit in one line. When something went wrong, Ferris shows the drafted issues and asks before sending anything: bugs can be filed as GitHub issues, and friction or gaps are saved to a local queue in `forge_data_folder` unless you choose to submit them too. Headless runs queue every finding unless `health_check_autosubmit` is on, and an empty `health_check_repo` turns the health check off (both in the table below). **Please let workflows run to completion** so the health check can fire. If it was skipped, ask Ferris to run it (`@Ferris please run the workflow health check for this session`) or [open an issue directly](https://github.com/armelhbobdad/bmad-module-skill-forge/issues/new/choose). See [Workflow Health Check](/docs/workflows.md#terminal-step-health-check).

---

## Common use cases

> **Looking for end-to-end examples?** See [Examples](/docs/examples.md) for thirteen real-world scenarios with full command transcripts, from Quick Skill in under a minute to onboarding an existing codebase, stack verification, release-prep drift fixes, and docs-only skills for SaaS products.

---

## Prerequisites (full reference)

Most users only need Node.js, Python, and `uv`. The other tools unlock more capabilities, and Setup detects which ones you have and their versions, and sets your tier automatically. You can install them later: run `@Ferris SF` again afterwards and your tier goes up.

<!-- tool-requirements:start -->
<!-- Generated from skills/bmod-skf/scripts/shared/tool-requirements.yaml by `node tools/tool-requirements.js --write`: edit that file, not this table. -->

| Tool                                                                  | Used for                                                                                                                                                                                    | Minimum | Tested on                 | Install                                                   |
| --------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------- | ------------------------- | --------------------------------------------------------- |
| `Node.js`                                                             | Installation, npx commands                                                                                                                                                                  | 22      | 22, 24, 26                | <https://nodejs.org>                                      |
| `Python`                                                              | Deterministic scoring, validation, and utility scripts. The minimum is what the helpers that read package manifests need (used by Quick Skill, Brief Skill, Analyze Source and Stack Skill) | 3.11    | 3.11, 3.12, 3.15          | <https://www.python.org>                                  |
| `uv` (Python package runner)                                          | Running Python scripts with automatic dependency management                                                                                                                                 | none    | 0.12.15, 0.12.23, 0.13.15 | <https://docs.astral.sh/uv/getting-started/installation/> |
| `git`                                                                 | Reading remote sources, and checking that a local source is still at the commit a skill was built from                                                                                      | 2.15    | 2.47.3, 2.55.0, 2.56.1    | <https://git-scm.com/downloads>                           |
| `gh` (GitHub CLI)                                                     | Required for the Deep tier, for Campaign, and for `forge-auto --pin`. Optional otherwise, where it makes reading GitHub sources easier                                                      | none    | 2.102.0, 2.107.0          | <https://cli.github.com>                                  |
| `ast-grep` (CLI tool for code structural search, lint, and rewriting) | Forge, Forge+ and Deep tiers                                                                                                                                                                | 0.45.3  | 0.45.3, 0.51.3            | <https://ast-grep.github.io>                              |
| `ccc` (cocoindex-code semantic code search)                           | Forge+ tier, and the Deep tier when installed                                                                                                                                               | none    | 0.2.41, 0.2.44            | <https://github.com/cocoindex-io/cocoindex-code>          |
| `qmd` (local hybrid search engine for project files)                  | Deep tier                                                                                                                                                                                   | none    | 2.8.3, 2.9.0              | <https://github.com/tobi/qmd>                             |
| `tessl` (Tessl CLI)                                                   | Opt-in Tessl Review in Create Skill and Test Skill (`tessl_review_workspace` in preferences)                                                                                                | none    | 0.111.0, 0.130.0          | <https://tessl.io>                                        |
| `ast-grep` MCP server (recommended alongside CLI)                     | Optional in Forge, Forge+ and Deep: workflows use it when present and fall back to the CLI                                                                                                  |         |                           | <https://github.com/ast-grep/ast-grep-mcp>                |

<!-- tool-requirements:end -->

**Minimum** is the oldest version SKF supports, and **Tested on** lists the versions SKF's own runs use: CI, the install smoke test or a named release run. `none` means SKF sets no minimum for the tool yet, and `not recorded` means no SKF run has recorded a version of it yet.

Setup picks your tier from the tools it finds: Quick needs none of them, Forge needs ast-grep, Forge+ needs ast-grep and ccc, and Deep needs ast-grep, gh and qmd. A tool counts toward a tier only at its **Minimum** version or newer, so an ast-grep older than 0.45.3 leaves you at Quick (see [The tool report](#the-tool-report)).

Validation and the security checks need nothing from this table beyond Python and `uv`, at every tier: SKF Skill Check (SKF's Python port of skill-check) and the security checks are helpers SKF installs with its scripts. They run on your machine and need no account or token.

### Platform support

**Linux and Windows** are tested automatically on every pull request. On **macOS**, every pull request runs SKF's Python tests, which cover the scripts the workflows run; the Node tests, which cover the helper CLI, run on Linux and Windows only, since macOS behaves like Linux for them. If you hit a macOS-specific bug, please [file an issue](https://github.com/armelhbobdad/bmad-module-skill-forge/issues).

On Windows, SKF transparently falls back to NTFS junctions when symlink privilege isn't held, so no Developer Mode or admin rights are required. The workflows' commands need a POSIX shell, so PowerShell alone is not enough: install [Git for Windows](https://git-scm.com/download/win), whose Git Bash Claude Code then uses, or work in WSL2.

---

## Configuration

`bmad setup skf` saves SKF's settings under `[modules.skf]` in `_bmad/config.toml`: the two folders it asks for, and the others with their defaults. Do not edit that file, which setup rewrites. To change a setting, add it under `[modules.skf]` in `_bmad/custom/config.toml` (shared with your team) or `_bmad/custom/config.user.toml` (just for you), for example `health_check_autosubmit = true`. A scripted setup that passes `bmad setup` an answers file (`--module-answers`) answers only those two folder questions, each as a string. Leave every other setting out of that file, `health_check_autosubmit` included: BMAD's setup refuses a value that is not a string (`must be a string`) and a key it did not ask for (`is not a pending question`), and seeds each such setting with its default. Set the ones you change afterwards in `_bmad/custom/config.toml`, as TOML values: `health_check_autosubmit = true` is a boolean, and the string `"true"` leaves it off. SKF reads these only through BMAD's resolver, and also reads two settings from BMAD's core config, `project_name` and `output_folder`. A few runtime preferences live in `_bmad/_memory/forger-sidecar/preferences.yaml`, which `/skf-init-forge` creates on its first run from the defaults Skill Forge ships, and never overwrites once you have one:

| Variable                      | Purpose                                                                                                                                                                                                                                                                  | Default                                                             |
|-------------------------------|--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|---------------------------------------------------------------------|
| `skills_output_folder`        | Where generated skills are saved                                                                                                                                                                                                                                         | `{project-root}/skills`                                             |
| `forge_data_folder`           | Where SKF keeps its working files: skill briefs, test and evidence reports, and Verify Stack reports                                                                                                                                                                     | `{project-root}/forge-data`                                         |
| `sidecar_path`                | Ferris's memory folder, where he keeps your tier and preferences                                                                                                                                                                                                         | `{project-root}/_bmad/_memory/forger-sidecar`                       |
| `health_check_repo`           | The repository the health check files its findings on (`OWNER/REPO`, or `HOST/OWNER/REPO` for GitHub Enterprise). Set it to the empty string (`health_check_repo = ""`) to turn the health check off; with no value it uses the default                                  | `armelhbobdad/bmad-module-skill-forge`                              |
| `health_check_autosubmit`     | Set `true` to let a headless run file its bug findings as GitHub issues; friction and gap findings stay queued. Allow its `gh` commands first: see [Submitting from headless runs](/docs/workflows.md#submitting-from-headless-runs)                                     | `false`                                                             |
| `ides`                        | The IDEs whose context file (`CLAUDE.md`, `AGENTS.md` or `.cursorrules`) Export Skill writes, as a list such as `["claude-code", "cursor"]`                                                                                                                                | `claude-code`                                                       |
| `project_name`                | Your project's name: the default for a stack skill's name (`<project_name>-stack`) and a campaign's name, and part of Analyze Source's report file name. *BMAD's core setting, under `[core]`.*                                                                           | Your project folder's name                                          |
| `output_folder`               | Where Refine Architecture (RA) saves refined architecture documents. *BMAD's core setting, under `[core]`.*                                                                                                                                                               | `{project-root}/_bmad-output`                                       |
| `tier_override`               | Force a specific tier for comparison or testing (in `_bmad/_memory/forger-sidecar/preferences.yaml`)                                                                                                                                                                     | `~` (auto-detect)                                                   |
| `headless_mode`               | Skip confirmation gates in all workflows (in `_bmad/_memory/forger-sidecar/preferences.yaml`)                                                                                                                                                                            | `false`                                                             |
| `offer_fresh_session`         | In a chain started neither with `--headless` nor with `headless_mode: true`, ask once Create Skill finishes with Test Skill next whether to go on in a fresh session, instead of only saying why one helps and going on (in `_bmad/_memory/forger-sidecar/preferences.yaml`). A `claude -p` chain must pass `--headless` either way | `false`                                                             |
| `passive_context`             | Let Export Skill write `context-snippet.md` and update the SKF section in `CLAUDE.md`, `AGENTS.md` or `.cursorrules`; set to `false` to skip both (in `_bmad/_memory/forger-sidecar/preferences.yaml`)                                                                   | `true`                                                              |
| `tessl_review_workspace`      | Opt in to Tessl Review: the Tessl workspace Create Skill and Test Skill review each skill in (in `_bmad/_memory/forger-sidecar/preferences.yaml`). Uploads the skill's files to Tessl and spends Tessl credits; needs the `tessl` CLI and `tessl login` or `TESSL_TOKEN` | `~` (off)                                                           |
| `snippet_skill_root_override` | For a repo that keeps its skills in one folder such as `skills/` instead of an IDE skill folder: the path the context index points at (under `[modules.skf]`). When Export finds existing snippets that point elsewhere, it asks you to set it                      | unset                                                               |

**`ides` in more than one file.** BMAD's resolver reads `_bmad/config.toml`, then `_bmad/custom/config.toml`, then `_bmad/custom/config.user.toml`. When two of them set a list, the higher file's items are added to the lower file's; otherwise the higher file's value replaces the lower one. So with `ides = ["claude-code"]` in `_bmad/custom/config.toml`, a list such as `bmad migrate skf` writes, `ides = ["cursor"]` in `_bmad/custom/config.user.toml` reads as `claude-code` and `cursor`: a list can add IDEs to a list below it, never drop one. To set the IDEs outright, write them as one comma-separated string, such as `ides = "cursor"` or `ides = "claude-code,cursor"`, which replaces the lists below it.

**If you use ccc** (the semantic code search tool behind the Forge+ tier), setup keeps everything SKF writes to `skills_output_folder` and `forge_data_folder` out of its search index, so searches find your code rather than generated skills.

- **Sharing a folder is fine.** When `skills_output_folder` also holds folders SKF did not generate, such as skills installed from elsewhere, setup excludes only the entries SKF generated and the rest stays searchable. When the folder holds only SKF output plus loose files directly in it, those files are excluded with it, so keep your own files elsewhere.
- **Run `@Ferris SF` again after you create skills** in a shared folder, so the new ones are excluded too.
- **Keep both settings away from source you work on.** A folder with none of SKF's output stays indexed, and setup warns about it.
- **To exclude a folder yourself,** add it to `exclude_patterns` in `.cocoindex_code/settings.yml`, only for a folder SKF leaves indexed. That file exists once setup has run with ccc installed at Forge+ or Deep tier, so to keep folders out of the first index, which on a large project can take many minutes and sends every file it indexes to ccc's embedder, run `/skf-init-forge --ccc-skip-index` first, add them, then run `/skf-init-forge` again. An interactive setup run shows the first index's size before anything is embedded and, at 1000 files or more or when its count stopped early, asks whether to build it now, skip it for now or stop so you can add exclusions first. A `--headless` or `--quiet` run never asks: it builds the index and then warns `ccc_index_large` with the count, so run it once with `--ccc-skip-index`, which reports the count and builds nothing, when you want it first. Once the index is built, an exclusion you add takes effect at the next `ccc index` in the project root: a setup run within a day keeps the index as it is. Setup never removes an entry it did not add, but it treats an entry identical to one of its own as its own.

Workflows also write into, move, rename or delete only the skill folders SKF generated. Before a workflow writes a new version into an existing skill folder, moves a flat skill into the versioned layout, renames a skill or deletes one, it checks that the skill's `metadata.json` carries the SKF marker, and stops before changing anything when it does not. Drop and rename also leave a folder in `forge_data_folder` that SKF did not generate where it is. Verify Stack, Refine Architecture and Stack Skill in compose mode read only the skills SKF generated and list the others once as not SKF output. See [Troubleshooting](/docs/troubleshooting.md) for the messages you may see.

**Do not add a `!` entry** to `exclude_patterns` for a path in `skills_output_folder` or `forge_data_folder`. ccc applies a `!` entry against every exclusion. While setup excludes the folder whole, even an entry that names a single file or a path that does not exist, such as `!skills/my-tool`, brings back all SKF output in the folder, each skill twice (through its version folder and its `active` link). Such an entry in a `/*` or `/**` form also brings back `node_modules` and hidden folders below it. To keep content of your own in that folder searchable, put it in a folder of its own there and re-run `/skf-init-forge` (`@Ferris SF`): setup then excludes only the entries SKF generated, and your content stays indexed with no `!` entry. A folder inside a folder that setup always excludes, such as `_bmad-output` or `.claude`, stays excluded whole, so keep content you want searchable outside it. Setup warns on every run while a `!` entry cancels one of its exclusions, including after that content is gone and setup excludes the folder whole again.

Setup (`@Ferris SF`) records the tools it detected, your tier and the state of your search indexes in `_bmad/_memory/forger-sidecar/forge-tier.yaml`.

---

## What's next?

- [Forge-Auto](/docs/forge-auto.md): the zero-ceremony path, one command from repo or doc URL to a verified skill
- [Campaign](/docs/campaign.md): orchestrate many coordinated skills across sessions with dependency tracking and resume
- [Agents](/docs/agents.md): learn about Ferris
- [Workflows](/docs/workflows.md): the full command reference
- [Examples](/docs/examples.md): real-world scenarios with transcripts

---

## Need help?

If you run into issues:
1. Ask BMAD's advisor, `/bmad`: it knows SKF's workflows and suggests what to do next
   (e.g. `/bmad my quick skill has low confidence scores, how do I improve them?`).
   *Provided by BMAD v7's core tools, which SKF installs with.*
2. Run `@Ferris SF` to check your tool availability and tier
3. Check `_bmad/_memory/forger-sidecar/forge-tier.yaml` for the tools SKF detected and your current tier
4. If a workflow gave you friction, ask Ferris to run the health check for that session, or [open an issue](https://github.com/armelhbobdad/bmad-module-skill-forge/issues/new/choose). See [Workflow Health Check](/docs/workflows.md#terminal-step-health-check).
