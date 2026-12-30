---
title: Skill Forge (SKF)
description: "Skill Forge turns source code and docs into skills for your AI agent, and shows you how to check where an export comes from, in three steps."
template: splash
hero:
  title: Skill Forge
  tagline: "Instructions for your AI, built from real source code and docs you can check them against."
  actions:
    - text: Why Skill Forge?
      link: ./why-skf/
      icon: right-arrow
      variant: primary
    - text: Install
      link: ./getting-started/#install
      icon: right-arrow
      variant: secondary
---

## The problem

AI agents hallucinate API calls. They invent function names, guess parameter types, and produce code that doesn't compile.

## The fix

Skill Forge reads a library's source code and docs and writes a skill: an instruction file (SKILL.md) your AI agent loads before it writes code. With Create Skill, which [forge-auto](/docs/forge-auto.md) runs for you, almost every documented export comes with a receipt. The receipt points back to where the export came from: a file and line in the source, or the documentation page it was read from. When Create Skill clones the source repository, the skill also records the commit it read. At Forge tier and above, and at Quick tier from another host than GitHub, Create Skill clones a remote repository when it can.

<div class="receipt-sample">
  <span class="receipt-sample__label">An ast-grep receipt looks like</span>
  <code class="receipt-sample__chip">[AST:cognee/api/v1/search/search.py:L45]</code>
  <span class="receipt-sample__check" aria-label="verified">✓</span>
</div>

When SKF reads a definition by eye instead, the receipt says so: `[SRC:...]`, with a lower confidence label. SKF's rule is to leave out what it can't cite. The main exception is Quick Skill (QS), a fast, best-effort draft with no receipts for its exports. A stack skill (SS) cites your project's code and installed libraries, or the skills it was composed from, and its `metadata.json` names no commit.

<!-- Raw HTML bypasses rehype-markdown-links, so this href ships verbatim and
     cannot take the `/docs/*.md` form the Markdown links use: nothing would
     rewrite it into a route and the site would 404. It stays site-relative,
     which is correct here because this page is the site root. That makes it
     the one link in docs/ that does not also resolve on GitHub. -->

<p class="cta-pill"><a href="./verifying-a-skill/">Check a citation yourself →</a></p>

## How SKF compares

<div class="comparison-table">

| Approach | What it does well | Where it falls short |
|----------|-------------------|----------------------|
| Skill scaffolding (`npx skills init`) | Creates a SKILL.md template in the standard skill format | The template holds only placeholder text, so you still write every instruction by hand |
| LLM summarization | Understands context and intent | Generates plausible-sounding content that may not match the actual API |
| RAG (retrieval) or pasting code into the prompt | Finds relevant code snippets | Hands over loose fragments, not a finished skill your agent can follow |
| Manual authoring | High initial accuracy | Drifts as the source code changes, doesn't scale across dependencies |
| IDE built-in context | Convenient, zero setup | Knows the code that is open or indexed, which may not include the library's own source at the version you use |
| **Skill Forge** | **With Create Skill, almost every documented export cites its source: a `file:line`, or a doc URL for docs-only skills. When Create Skill clones the source repository, the skill also records the commit it read. You can check a citation yourself, in three steps.** | **How deep it digs depends on which analysis tools you have installed. SKF detects them and picks a tier for you: Quick, Forge, Forge+ or Deep.** |

</div>

## Quick install

Requires [Node.js](https://nodejs.org/) >= 22, [Python](https://www.python.org/) >= 3.11, and [uv](https://docs.astral.sh/uv/), the tool SKF uses to run its Python scripts. The skills CLI that installs it needs Node.js 22.20 or later. Skill Forge is a BMAD v7 module: install it with the skills CLI at a release tag, adding BMAD v7's `bmad` skill first when your project does not have it:

```bash
npx skills@~1.13.1 add "bmad-code-org/BMAD-METHOD/skills/core-tools#v7.3.0" --skill "*"
npx skills@~1.13.1 add "armelhbobdad/bmad-module-skill-forge#v14.6.2" --skill "*"
```

Run both commands yourself, in your own terminal, not through your AI coding tool. Use a terminal that no coding agent opened, or the skills CLI asks nothing. When it could fetch findings from third-party scanners, each shows them in a table, then asks "Security findings flagged above. Proceed with installation anyway?", with No as the default. Read the findings before you answer; with no table, read the skills' pages on skills.sh yourself, [Skill Forge's](https://skills.sh/armelhbobdad/bmad-module-skill-forge) and [BMAD's core tools'](https://skills.sh/bmad-code-org/BMAD-METHOD) ([what the skills CLI asks](/docs/getting-started.md#what-the-skills-cli-asks)).

Then ask your AI coding tool (Claude Code, Cursor, GitHub Copilot and others) to run `bmad setup skf`, which asks where to save your skills. Then start Ferris, the Skill Forge agent: type `/skf-forger` (`$skf-forger` in Codex), or ask your tool to talk to Ferris. Each line below is a request to Ferris, written as `@Ferris <code>`. Generate your first skill:

```
@Ferris SF                         # Set up your forge (once per project)
@Ferris forge-auto <repo-or-url>   # One command: a repo or doc URL in, a tested skill out
@Ferris QS <package>               # Or a quick best-effort draft from a package name
```

[forge-auto](/docs/forge-auto.md) is the recommended starting point. Once SF has run, it takes one command and asks you nothing along the way. It scopes the skill, compiles it with Create Skill, tests it and exports it, then adds it to your agent's context file (such as CLAUDE.md or AGENTS.md). See [Getting Started](/docs/getting-started.md) for the newest release tag, platform support, the tools that decide your tier, and troubleshooting. Coming from Skill Forge 12? See [Upgrading to SKF 13](/docs/upgrading-to-13.md). Coming from Skill Forge 13? See [Upgrading from 13 to 14](/docs/upgrading-to-13.md#upgrading-from-13-to-14).
