---
title: Why Skill Forge?
description: The strategic case for SKF, covering the problem it solves, how it compares to alternatives, who it's for, and who it isn't.
---

In a skill that Skill Forge compiles with Create Skill, almost every documented export points back to a real source: a `file:line`, or a documentation URL when there is no source to read. When Create Skill clones the source repository, the skill also records the commit it read. Not "sourced from training data." Not "retrieved from context." **Cited.** You can open the source (or the doc page) and see the function for yourself. That is the core idea. This page explains why it matters, how SKF compares to alternatives, and who it's for.

---

## The problem you're hiring SKF to solve

Your AI agents read your codebase through the lens of whatever happened to be in their training data. When that training data is wrong, stale, or incomplete, your agent invents: function names that don't exist, parameter types that don't match, config options removed two versions ago. You catch some of it in review. You ship some of it by accident. Every sprint, your team spends hours untangling code that only compiles in the AI's imagination.

SKF treats this as a citation problem, not a model problem. If a skill claims `cognee.search()` takes `query_text` as its first parameter, SKF points to `cognee/api/v1/search/search.py:L45` at commit `4fb106d3` in the upstream repo. That's the whole pitch: **the skill says where the function comes from, and you can check it.**

---

## How SKF compares

<div class="comparison-table">

| Approach | What it does well | Where it falls short |
|----------|-------------------|----------------------|
| Skill scaffolding (`npx skills init`) | Creates a SKILL.md template in the standard skill format | The template holds only placeholder text, so you still write every instruction by hand |
| LLM summarization | Understands context and intent | Generates plausible-sounding content that may not match the actual API |
| RAG (retrieval) or pasting code into the prompt | Finds relevant code snippets | Hands over loose fragments, not a finished skill your agent can follow |
| Manual authoring | High initial accuracy | Drifts as the source code changes, doesn't scale across dependencies |
| IDE built-in context | Convenient, zero setup | Knows the code that is open or indexed, which may not include the library's own source at the version you use |
| **Skill Forge** | **With Create Skill, almost every documented export cites its source: a file and line, or a doc URL for docs-only skills. When Create Skill clones the source repository, the skill also records the commit it read. You can check a citation in three steps.** | **Coverage depends on which tools you've installed, which set your capability tier (Quick / Forge / Forge+ / Deep). Quick Skill (QS) makes a best-effort skill with no provenance map and no citations for its exports, and a stack skill records no commit in its `metadata.json`.** |

</div>

---

## How you check a citation

Pick any export that a skill compiled with Create Skill cites. Three steps:

1. Open the skill's `metadata.json`: it names the source repository (`source_repo`) and the commit Create Skill recorded for it (`source_commit`). `metadata.json` is next to the `SKILL.md` in the folder Skill Forge wrote (`skills/{skill}/{version}/{skill}/`). `npx skills add` does not copy it into your project, so for a skill you installed, open it in the repository you installed the skill from.
2. Find the export's citation in `SKILL.md` or a file in `references/`: it names the file and line. The skill's `provenance-map.json` lists them in one place, but it stays in the forge folder of the project that compiled the skill (`forge-data/{skill}/{version}/`, next to its test report), so you have it for a skill you installed only when its repository shares that folder.
3. Visit the upstream repo at that commit and that line. The signature in the skill should match.

For docs-only skills, the audit shape is the same, with two differences: `metadata.json` records no commit, and the citations are `[EXT:{url}]` instead of a file and line. Step 3 becomes "open the doc URL and confirm the signature matches."

If it doesn't, **that's a bug**, unless the skill was built from a local folder with changes you had not committed. For a skill from oh-my-skills, [open an issue there](https://github.com/armelhbobdad/oh-my-skills/issues) with the file and line. The fix ships publicly with a new commit SHA and a new provenance map. If a skill you compiled with SKF gets it wrong, [open a bug report](https://github.com/armelhbobdad/bmad-module-skill-forge/issues/new/choose) on SKF. SKF treats a disagreement between a claim and the source it was read from as a defect.

Quick Skill (QS) is the main exception. It makes a fast, best-effort skill with a `metadata.json` but no provenance map and no citations for its exports, and its `source_commit` holds only the tag or ref it read (empty for the default branch), so run Create Skill (CS) from a brief when you need this audit trail. A stack skill (SS) records no repository and no commit in its `metadata.json`: it cites your project's code and installed libraries, or the skills it was composed from. And for a skill built from a local folder, `source_repo` is that folder, `source_commit` is `null` outside git, and only Create Skill's evidence report says when a cited file held changes you had not committed. When Create Skill did not clone the repository, it read the files from GitHub one by one. At Quick tier, they come from the default branch, and `source_commit` is the commit GitHub gave for that branch, if it gave one. After a failed clone, they come from the ref Create Skill resolved (`source_ref`), or from the default branch when it resolved none, and `source_commit` is `null`. [What each workflow records](/docs/verifying-a-skill.md#what-each-workflow-records) has the details.

See the [Verifying a Skill](/docs/verifying-a-skill.md) page for the full three-step audit on real skills, the test reports that log *exactly* where coverage falls short, and the scoring formula behind the default 80% pass threshold.

---

## Who's this for?

### The curious developer

Your agent just hallucinated a method that doesn't exist, again. You want this to stop, and you don't want to read a long architecture reference before running your first command.
→ Start with [Getting Started](/docs/getting-started.md).

### The BMAD user

You already use the BMAD Method, with its analyst, product, architect and developer agents or its TEA (Test Architect) and Toolsmith modules, and you want to know where SKF fits.
→ Read [BMAD Synergy](/docs/bmad-synergy.md) for the phase-by-phase integration playbook.

### The skeptic

"AI docs for AI" sounds like the problem pretending to be the solution. You want receipts before you install anything.
→ Start with [Verifying a Skill](/docs/verifying-a-skill.md): the three-step audit on real skills, including the gaps their own test reports log.

### The OSS maintainer

You want to ship verified skills alongside your library releases: ready for people to add from your repository with `npx skills add`, drift-detectable, and version-pinned.
→ See [Examples → OSS Maintainer Publishing Official Skills](/docs/examples.md#scenario-h-oss-maintainer-publishing-official-skills).

### The team lead evaluating adoption

You're considering running SKF across a brownfield platform (an existing, already-running codebase). Before you adopt it, you need to know that an update writes a new version beside the previous one instead of overwriting it, that hand-written `[MANUAL]` sections survive regeneration, and how the health check reports workflow problems.
→ Start with [Architecture](/docs/architecture.md), then [Workflows → Update Skill](/docs/workflows.md#update-skill-us) and [Workflows → Terminal Step: Health Check](/docs/workflows.md#terminal-step-health-check).

---

## Not for you if…

- You want docs that hand-hold through every happy path with screenshots and emojis. SKF is a citation machine, not a tutorial series.
- You don't have Node.js ≥ 22, Python ≥ 3.11, and `uv` installed. SKF is a Node/Python toolchain at its core, and setup stops without `uv`.
- You have neither source code nor published documentation for the target. SKF compiles from one or both: source code (citations name a file and a line) or doc URLs (citations as `[EXT:{url}]`). A vague description with no upstream artifact to cite isn't enough.

Everything else is downstream of one question: *can you check where the instructions your AI reads come from?* If you already can, SKF isn't adding value. If you can't, SKF is the tool.

---

## Next

- **[Install SKF](/docs/getting-started.md#install)**: Node ≥ 22, Python ≥ 3.11, `uv`, and one `npx` command
- **[Audit a skill in three steps](/docs/verifying-a-skill.md)**: see the receipts before you install
- **[Browse real skills](https://github.com/armelhbobdad/oh-my-skills)**: four Deep-tier skills, all shipping their audit trails
