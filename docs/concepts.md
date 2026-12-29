---
title: Concepts
description: "Seven core terms for using and understanding Skill Forge: agent skills, provenance, confidence tiers, capability tiers, drift, version pinning, and the BMAD module."
---

These are the seven terms you'll meet in every other page of this site. Each one names something SKF does differently from generic docs tooling. For the full mechanism behind them, see [Architecture](/docs/architecture.md) and [Skill Model](/docs/skill-model.md).

Commands on this page look like `@Ferris AS`. Ferris is the SKF agent you talk to, and the two letters are the menu code of the workflow you want (`AS` is Audit Skill). See [Agents](/docs/agents.md) for the full menu.

---

## Agent Skills

An agent skill is an instruction file that tells an AI agent how to use your code. Instead of guessing your API from its training data, the agent reads the skill and gets the actual function names, parameter types, and usage patterns.

Skills follow the [agentskills.io](https://agentskills.io) open standard, so they work across Claude, Cursor, Copilot, and other AI tools.

**Example:** A skill for [cognee](https://github.com/topoteretes/cognee) tells your agent: "The function is `cognee.search()`, its first parameters are `query_text`, `query_type`, `user`, `datasets`, and `dataset_ids`, and it's defined at `cognee/api/v1/search/search.py:L45` (v1.6.14, commit `4fb106d3`)." With ast-grep installed, SKF reads such a signature from the structure of the actual source code (its abstract syntax tree, or AST) and labels it T1; a signature it reads by eye instead is labeled T1-low (see [Confidence Tiers](#confidence-tiers-t1t1-lowt2t3)).

---

## Provenance

Provenance means a skill says where its content came from. For code, that's a file and line number. For documentation, it's a URL. For developer discourse such as issues, pull requests, and changelogs, it's the indexed document it was read in. **SKF's rule: what it can't point to a source for, it leaves out.**

**Examples** (the citation forms, with paths from the oms-cognee skill in [oh-my-skills](https://github.com/armelhbobdad/oh-my-skills)):
- `[AST:cognee/api/v1/search/search.py:L45]`: an ast-grep rule matched the definition in the source code (T1)
- `[SRC:cognee/api/v1/__init__.py:L8]`: read from source code by eye, without an ast-grep match (T1-low)
- `[QMD:oms-cognee-temporal:releases.md]`: found in indexed release notes and other developer discourse (T2)
- `[EXT:https://docs.cognee.ai/getting-started/quickstart]`: taken from external documentation (T3)

This is the opposite of how most AI tools work. They generate plausible-sounding content from training data; SKF works from what it can cite. Skills that Create Skill compiles at the Quick tier rely on best-effort source reading rather than AST verification, but they still cite their sources, as `[SRC:file:Lnn]` (T1-low). Not every line of a skill compiled with Create Skill has a citation: almost every documented export does, while overviews and notes that tie them together may not. Two kinds of uncited content are marked: sections you write yourself between `[MANUAL]` markers, and integrations labeled `[inferred from shared domain]` in a stack skill assembled from existing skills. Quick Skill (`@Ferris QS`) is the main exception: it writes a fast, best-effort draft from the source and README, with no citations for its exports and no provenance map. Stack Skill (`@Ferris SS`) cites other places: a stack built from your project names files and lines in its code and installed libraries, and one assembled from existing skills names the skill each export came from. [What each workflow records](/docs/verifying-a-skill.md#what-each-workflow-records) says which of them record a commit.

---

## Confidence Tiers (T1/T1-low/T2/T3)

Each piece of information in a skill carries a confidence level based on where it came from:

- **T1 (AST extraction):** An ast-grep rule matched the export in the source code, so its signature comes from the code's structure. Cited as `[AST:file:Lnn]`.
- **T1-low (source reading):** Found by reading source files directly without an ast-grep match. The location is correct but the type signature may be inferred. Produced by Quick tier, and by Forge, Forge+, or Deep when ast-grep cannot parse a specific file or when an export is read directly while ast-grep works. Cited as `[SRC:file:Lnn]`.
- **T2 (evidence, Deep tier only):** Found by QMD, a local search engine that SKF uses to index the project's issues, pull requests, changelogs, and fetched documentation. Reliable context, but less definitive than source code itself. Cited as `[QMD:collection:document]`. T2 has two temporal subtypes:
  - **T2-past:** Historical context (closed issues, merged PRs, changelogs) explaining API design decisions. Surfaces in the skill's `references/` directory.
  - **T2-future:** Forward-looking context (open PRs, deprecation warnings, RFCs) about upcoming changes. Surfaces in the Migration & Deprecation Warnings section of SKILL.md, which appears only when there is such context, and in `references/`.
- **T3 (external):** Pulled from external documentation or websites. Treated with caution and clearly marked. Cited as `[EXT:url]`.

**The label follows the tool, not the tier.** SKF labels each export by the tool that actually read it: an ast-grep match is T1 at any tier, and an export read by eye is T1-low, even in a Deep-tier skill. Before SKF 3.0.0 the label followed the forge tier, so a skill built at Forge or above could claim T1 for an export nothing parsed. A skill you build or update now can therefore show fewer T1 claims and more T1-low ones than the same skill built by an earlier version, with nothing less extracted. Audit Skill lists such label changes in their own table, "Provenance label differences (not drift)", and does not count them as drift. A stack built from your project's code is an exception: most of its citations name a line where your project imports or calls an export, not its definition, and [Skill Model](/docs/skill-model.md#confidence-tiers) says what T1 means there.

Forge+ semantic discovery (via cocoindex-code) does not introduce a new confidence tier. It changes the order in which a step reads files one at a time, not *how* they're cited. The labels stay the same: T1 for an ast-grep match on the export's definition, T1-low for any other read of the source.

---

## Capability Tiers (Quick/Forge/Forge+/Deep)

Your capability tier depends on which tools are installed and working on your machine. Forge, Forge+, and Deep all need ast-grep, and Forge+ and Deep each add different tools on top of it. Deep does not need cocoindex-code, so it does not build on Forge+:

- **Quick:** No extra tools required. SKF reads source files and builds best-effort skills. Works in under a minute. GitHub CLI used when available.
- **Forge:** Adds [ast-grep](https://ast-grep.github.io). SKF uses AST parsing to verify instructions against the actual code structure: each export whose definition an ast-grep rule matches is T1, and one it cannot match is read by eye and stays T1-low.
- **Forge+:** Adds [cocoindex-code](https://github.com/cocoindex-io/cocoindex-code). SKF searches the code by meaning and ranks the files, so a step that reads files one at a time reads the most relevant first, which helps most on large codebases. The ast-grep recipe runner reads every file in scope either way.
- **Deep:** The full pipeline. Needs [ast-grep](https://ast-grep.github.io), the [GitHub CLI](https://cli.github.com), and [QMD](https://github.com/tobi/qmd), all three, with QMD running. SKF indexes the project's issues, pull requests, changelogs, and docs so it can search them, and it explores the GitHub repository. Skills gain historical context and deprecation warnings. cocoindex-code is optional here; adding it to Deep also brings its semantic code search, which gives the most capability.

You don't need all tools to start. When you run Setup Forge (`@Ferris SF`), SKF checks which tools work and sets your tier from that. If you install a tool later, run `@Ferris SF` again to update your tier. See [Skill Model → Progressive Capability Model](/docs/skill-model.md#progressive-capability-model) for the full technical treatment.

---

## Drift

Drift happens when the source code changes but the skill instructions haven't been updated to match. A skill might still reference a function that was renamed, removed, or had its signature changed upstream.

SKF detects drift by comparing the skill's recorded provenance against the current code. The Audit Skill workflow (`@Ferris AS`) scans for these mismatches in both single-library skills and stack skills (one skill that covers several libraries a project uses together). A stack built from your project's code is checked by the lines of your project it cites: does each still read as it did when the stack was built, and does the project still use the same major version of each library? A stack assembled from skills you already have is checked for member skills that changed after it was assembled.

Audit Skill also checks the documentation pages a skill tracked when it was built, and reports which of them changed upstream since then. This check is informational and does not change the drift score. Neither does a provenance label that changed only because a different tool read the export (T1 to T1-low, or back): Audit Skill lists it under "Provenance label differences (not drift)".

**Example:** Your skill says `createUser(name: string)` but the function was renamed to `registerUser(name: string, email: string)` in the last release. That's drift. For a stack assembled from existing skills, constituent drift means one of its member skills was updated after the stack was assembled, and the stack hasn't been rebuilt to pick up the change.

---

## Version Pinning

SKF keeps each skill under a version, so you can see which version of the library the instructions apply to. With Create Skill at Quick tier, a version you target on GitHub is a label only, as described below. When Create Skill clones the source repository, the skill also records the commit it read.

By default, the version is auto-detected from the source (package.json, pyproject.toml, etc.). You can also target a specific version, either by giving it during `@Ferris BS` (Brief Skill) or by adding `@version` to a Quick Skill command (`@Ferris QS cognee@1.6.14`). This is especially useful for docs-only skills, where there is no source code to detect a version from. When you target a version on a remote repository, SKF finds the matching git tag and reads the source there: Quick Skill does so at every tier, and Create Skill does so at Forge tier and above, and at Quick tier from another host than GitHub. That way the extracted API signatures come from that version's code, not from whatever is on the default branch with a label added. At Quick tier, Create Skill does read the default branch of a GitHub repository, whatever version you target: the skill still carries that version, and no warning says that its code came from the default branch. If no tag matches, Quick Skill lists the tags it found and offers to build from one of them, to drop the version or to cancel (a headless run stops), while Create Skill warns you and falls back to the default branch.

When the source updates, re-run `@Ferris US` (Update Skill) to regenerate the skill. SKF writes the result as a new version and leaves the old one in place. Anything you wrote between `<!-- [MANUAL:name] -->` and `<!-- [/MANUAL:name] -->` markers is carried over; edits made anywhere else are not protected and can be overwritten. Update Skill follows the ref the skill was built from, so a skill built from a branch picks up that branch's new commits. To move a skill built from a release tag to a newer release, run `@Ferris US <name> --target-ref <tag>`. A docs-only skill has no source to read a version from: to move it to the release its documents now describe, run `@Ferris US <name> --target-version <version>`, or raise `target_version` and `version`, which must match, in its skill brief. Either version is written only when the update writes: when it finds a changed document, or when, with no document changed, it restates in SKILL.md one or more pitfalls of a `|gotchas:` value that a later export would drop; otherwise it writes nothing and says the version was not recorded.

---

## BMAD Module

SKF is a plugin (called a "module") for [BMAD Method](https://docs.bmad-method.org/), a framework for running structured AI workflows, and since SKF 13 a BMAD v7 module. You don't need to know BMAD to use SKF: the skills CLI installs it with BMAD v7's core tools, and one request, `bmad setup skf`, sets it up (see [Getting Started → Install](/docs/getting-started.md#install)). You do not need the BMAD Method's own agents.

If you already use BMAD, see [BMAD Synergy](/docs/bmad-synergy.md) for how SKF workflows fit into the BMAD Method's workflow and optional modules such as TEA (Test Architect) and Toolsmith.
