# Roadmap

Where Skill Forge is going after 14.0, and why. Last updated on 2026-12-19.

Everything here is a plan, not a promise. Targets can move, and the order of the work can change once the new baseline's measurements are in. A "target" is the date we aim for. "No sooner than" is the earliest date something can happen, not the date it will.

**Where 14.0 leaves Skill Forge.** 14.0 brought validation and security inside Skill Forge: SKF Skill Check scores every skill, and built-in security checks that need no account or token replaced the external scanner. Most of the work since 13.0 made the existing workflows more robust. Our own test runs on real libraries and tools point to three problems that matter most now:

- **A PASS can still hide a wrong claim.** Test Skill checks that a skill's documented names and signatures match the source. No step checks what a sentence says a function does. Some skills, such as skills for command-line tools, are still scored against the wrong surface.
- **Building and testing a skill costs too much.** Create Skill followed by Test Skill can fill most of a session's context, and Test Skill is slow even on a small library.
- **Some outputs claim more than they checked.** Reports, result envelopes and exit codes do not always say what was left out.

So 14.1 is about trust and cost, 14.2 about checked truth, and every change that moves a verdict waits for one 15.0.

---

## Release policy

Skill Forge shipped ten major versions between 4 November and 15 December 2026. Each one had breaking changes, so every project had to read its migration notes before moving. From 14.0 on, releases work like this:

- **14.x is additive.** A 14.x release adds features and fixes bugs. It does not remove or rename anything the [stability contract](docs/_internal/STABILITY.md) covers.
- **A change that would move a verdict ships opt-in first.** If a change could turn a PASS into a FAIL, or halt a run that used to finish, it ships in 14.x behind a flag or a preference, runs in shadow beside the current behavior, or shows as advice. Bug fixes still ship in 14.x, including fixes to extraction, and a fix can move a score. The release notes say when one does.
- **There is one 15.0.** It collects those default changes into one major release. It ships no sooner than about March 2027, and only once 14.2's shadow runs have shown in advance what each verdict change will do.
- **Each breaking change gets a migration.** The 15.0 release notes will say, for each change, what to do.

The [stability contract](docs/_internal/STABILITY.md#release-policy) states this policy as the rule releases follow, with what enforces each part today and what only review checks.

A project that pins a release tag still moves to a new tag for each 14.x release, because the skills CLI installs from a tag. A helper that moves a tag-pinned install to the newest 14.x, `npx bmad-module-skill-forge@latest pin`, comes with this policy.

---

## 14.1: trust and cost

Released on 18 December 2026 as 14.1.0, ahead of its mid-January target. Nothing in 14.1 is breaking. This section is the plan for 14.1, and the [changelog](CHANGELOG.md) lists what changed for users. The cost and time numbers of the new baseline have not shipped yet (see [the dates below](#dates-and-events-we-will-revisit)).

14.1 makes verdicts measure the right thing, says exactly what each verdict covers, and starts to bring the cost of a run down.

- **A new baseline, with published cost and time numbers.** We will run Skill Forge on real libraries and tools again, with the model and the effort level pinned, and record the minutes, cost, peak context and verdict of each workflow. The numbers are still to be published. They replace the time estimates in the docs, such as forge-auto's "3 to 5 minutes", which predate 14.0. Before each later 14.x minor, a smaller run on three skills (a library, a command-line tool and a docs-only skill) checks that nothing got worse.
- **Command-surface scoring for CLI skills (opt-in).** A skill for a command-line tool documents commands, not a library's exports, so Test Skill can fail a correct CLI skill today. In 14.1 a command counts as documented when the skill cites the function that defines it. The command score is opt-in and shows beside the current score. Skill Forge reads commands from the source only: it never runs the tool's `--help`.
- **Extraction fidelity.** The extractor will keep Python's positional-only (`/`) and keyword-only (`*`) markers and the `async` flag, stop reading a one-line function body as a return type, and read TypeScript `declare module` blocks. Quick Skill will warn when it finds no exports. Audit Skill will know the new markers, so it does not report them as upstream drift.
- **Saying exactly what a verdict checked.** A PASS will say what it covers. The security result will list the files it counted but did not read. Export Skill will scan the exact package it writes again, as advice. Create Skill will warn when the ccc index uses a remote embedder, as Setup already does. Warnings that some workflows drop today will reach their result envelopes. Campaign gets an opt-in `--fail-on-skill-failure` flag, so CI can tell a campaign where a skill failed from one where every skill passed.
- **A lint that keeps Skill Forge's own instructions consistent.** The largest class of problems in our test runs was Skill Forge's own files contradicting each other. The file-reference check in CI will also catch placeholders that are never defined, references to sections that do not exist, headings whose tier names disagree with the condition below them, and flags a helper script does not accept. Repeated health-check findings will be merged in the local queue.
- **Claim Check: the first deterministic checks (advisory).** Claim Check is a new check of what a skill's sentences claim, beyond its names and signatures. 14.1 starts with the checks that need no model: a package that disagrees with itself (such as a count in the text that differs from `metadata.json`), documentation cited from a moving branch such as `main` instead of a pinned commit, and changelog history written as if it were current behavior. The results are advice only and change no verdict.
- **Session-sized headless pipelines, with a cost line.** In 14.1 the split is opt-in: a headless Ferris pipeline started with `--split-sessions` will run each workflow in its own session, linked by the pipeline journal, instead of chaining them all in one context, and without `--split-sessions` a pipeline runs as before. Making the split the headless default is planned for [15.0](#150-candidates). Interactive Ferris will say why a fresh session helps between Create Skill and Test Skill, and offer one with the opt-in `offer_fresh_session` preference. Each result envelope gains an optional cost line: the run's start time and wall time where its run id carries a clock stamp, and the session's effort level.
- **Release policy and CI.** 14.1 writes the [release policy](#release-policy) into the stability contract and adds the helper that moves a tag-pinned install. CI will also run the Python tests on macOS.

Stretch goal: a description helper that seeds a skill's description from a local manifest, and a warning when a context snippet grows past its budget.

---

## 14.2: checked truth

No target date yet: 14.2 follows 14.1. Nothing in 14.2 is breaking either: every new check runs as advice or in shadow.

14.2 starts to move Skill Forge from "every claim is cited" to "cited claims are checked". It also gathers the shadow data 15.0 needs.

**Must ship:**

- **Claim Check, with an advisory judge and a claims ledger (opt-in).** A Test Skill run with `--judge-claims=on` has a judge read a sample of the skill's cited claims next to the source, at the pinned commit. Riskier kinds of claims are sampled more. The run writes a claims ledger, which lists every cited claim and, for each one that was read, its citations and the judge's reading. The trial is over: on two whole skills whose facts we had labeled, the judge found, in 12 runs, 13 of the 36 known mistakes, 18 of which stood where it never looks, mostly in text that no citation follows, and called 1 of 389 right claims wrong, or 5 if four borderline rulings go the other way, so it ships as advice and stays off by default. We first planned to cap its cost at a quarter of Test Skill's tokens, but no script can count those. What is capped is the text the judge is given: at most 40 claims a run, and at most twice the characters of the skill, within 25,000 and 100,000. Its own look-ups come on top. On qmd-cli, one run took 151,322 new tokens for the judge alone, where a quarter of that skill's Test Skill run is 152,843, and the main thread's share is not in that number. Claim Check stays advisory through 14.x; whether it may ever gate a verdict is a [15.0 question](#150-candidates).
- **A repair loop that converges (opt-in).** A switch on a Ferris pipeline will have Update Skill repair what Test Skill found, then test again. It stops when nothing is left that it can repair, when a round changes nothing, or after a few rounds, and says what a person has to settle. It ships in two steps. The first repairs the gaps that fail a skill whatever its score, such as a wrong signature. It documents no missing export, so a skill that fails on its score alone still needs you. The second step also corrects the claims that Claim Check's judge calls wrong, and it waits: in the trial above, the judge met our bar, 80% of those readings right, only as we settled them and not on the strict count.
- **A script-based signature comparator, in shadow.** Judges compare signatures by following written rules, and each fix adds more rules. A script now compares the same signatures after them, with the declarations Skill Forge extracted, and decides optional parameters, order, `*args` and call forms in code. It decides plain functions in Python, TypeScript and JavaScript, and leaves classes, methods and whatever it cannot read whole undecided. In 14.2 it runs beside the judges and the report says how often they agree. The judges still decide the score.
- **A faster Test Skill.** Test Skill will start reading a skill sooner. Two more changes follow only if trials show that they find the same names: writing its list of documented names once, and, as an opt-in, reading a large skill in parallel. We dropped two earlier ideas after measuring. A script that lists what a skill documents gave a different list from today's reader on all six skills we tried, and a lower export coverage on every skill we scored. And our saved runs show no time to gain from giving each judge more to check. The health check that ends each headless workflow gets measured, and trimmed if it costs too much.
- **A model-free drift sentinel.** Skill Forge will tell you when a library has moved on: "pinned to X, upstream is Y with N new names". It lists the added, removed and changed names, cited at both versions, as JSON or SARIF. The line shows in Export Skill, Test Skill and the forge status. No model is involved.

**Could ship in 14.2, or move to a later 14.x:** a light Layer 1 for the [persistent workspace](#persistent-workspace-skfworkspace), stack composition that understands the bridges between libraries, and a refresh of the public proof (the oh-my-skills reference skills rebuilt on 14, a published cost table, and a benchmark across three to five libraries).

---

## 14.3: evals, discovery and metadata

No target date yet: 14.3 follows 14.2. Nothing in 14.3 is breaking either.

These three were first planned for 14.2. They are not designed yet, so they move here and 14.2 does not wait for them.

- **Provenance eval packs, emitted only.** Skill Forge knows each skill's real signatures and cited facts, so it can write eval cases that need no judge to grade. 14.3 writes them to `forge-data/` with Skill Forge's own schema version, and copies them into the package's `evals/` folder only if you opt in at Export. Until the Agent Skills spec settles the field name, each pack carries `assertions` and an `expectations` alias. Running the evals comes later, as an opt-in run at your own model cost.
- **A discovery pre-flight.** A skill that never loads delivers nothing. An advisory check will test whether an agent picks the skill for the requests it serves, and passes it over for near misses that belong to sibling skills. The probe will not read the section Skill Forge manages in `CLAUDE.md`, which names the skill under test and could skew the result.
- **Portable metadata.** Published metadata will record the upstream license. (Skills made or updated since 14.1.3 no longer record your home folder's path as their source.) A skill card and a provenance digest come as opt-in extras. The frontmatter `license` and `metadata` keys, which the validator already accepts, become an option.

---

## 15.0 candidates

15.0 ships no sooner than about March 2027, and only once 14.2's shadow data shows in advance what each change below does to real skills. Each change comes with a migration. The list can still change.

1. **Migration skills, the headline new capability.** A migration skill tells an agent how to move code from one version of a library to the next, with each claim cited at both versions. It is the first new compilation capability since campaign, and it breaks nothing.
2. **Command and pattern surfaces chosen automatically** for skills of command-line tools, scripts and reference apps. Reason: these skills are scored against the wrong surface today. The export-based score stays available for one release.
3. **Script signature decisions become authoritative.** Reason: tested code decides the same way on every run, while judges can disagree.
4. **A `claim_gate` preference.** It defaults to advisory, and becomes a gate only if, in 14.2, at least 80% of the claims Claim Check flags are confirmed wrong on a freshly labeled set. Reason: a noisy gate would cost more trust than no gate.
5. **Campaign exits non-zero when a skill fails,** with exit code 14 and the `completed-with-failures` status. `--fail-on-skill-failure` already gives that line from 14.1, so the flag's users see no change. Reason: a CI job cannot tell a campaign where a skill failed from one where every skill passed.
6. **Quick Skill fails, or caps its score, when it documents no exports.** Reason: a skill that documents nothing should not score well.
7. **SKF Skill Check's own rules run in every workflow.** Workflows run only the rules ported from skill-check today. Reason: Skill Forge's rules catch a description the Claude platform would reject, and report a folder they cannot read instead of stopping. The score change will be measured first.
8. **Tool minimums set from the versions Skill Forge is tested on.** Reason: several tools, such as gh, ccc and qmd, have no minimum yet, so Setup cannot warn about a version Skill Forge never ran on. Setting or raising a minimum is a breaking change.
9. **The context snippet's IMPORTANT line loses its em dash.** Reason: the rule against em dashes covers what users read, and rewriting every managed section once fits a major release.
10. **A headless Ferris pipeline runs one workflow per session,** as `--split-sessions` does from 14.1, with `--one-session` to keep a whole chain in one session. Reason: Create Skill alone can fill a context window, and a CI job that runs a chain in one `claude -p` call has to change how it calls Ferris.
11. **Test Skill's result files hold `report_path` relative to the project root.** From 14.1 they keep its absolute value and write the relative one beside it, as `report_relative_path`; 15.0 writes the relative value into `report_path` itself in those files, and the envelope line keeps the absolute path. They are the one result files that hold `report_path`: the others name their report in `outputs[].path`, written relative from 14.1. The summary files of a `--batch` run (`_batch/create-skill-batch-*.json` and `_batch/quick-skill-batch-*.json` in the skills folder by default) also hold absolute paths, and 15.0 writes those relative too. Reason: a committed record should not name a folder of the machine that wrote it, and a reader that takes `report_path` from a saved file as an absolute path needs a release to change.
12. **The scripts that read YAML need PyYAML 6.0.4 or newer.** PyYAML is the library they use for it, and uv installs it for them. Reason: a crafted YAML file can keep an older version busy for a very long time. It waits for 15.0 because a machine that has only an older version, and cannot download a newer one, would stop at the start of most workflows.
13. **CommonJS exports read by default in the full extraction.** Reason: Quick Skill already reads them, but above the Quick tier Create, Update, Audit and Test Skill read a JavaScript package's public names from its ES module exports only. In a package that has both styles, they miss the names that only the CommonJS entry point exports, and do not say so. 14.2 will have Test Skill read them in one more case: where it would otherwise stop because it found no export. Reading them everywhere changes the names a skill is scored on, so a skill that passes could fail. The score change will be measured first.

The frontmatter `license` and `metadata` keys become a default only if users want them on; until then they stay an option from 14.3.

---

## Persistent Workspace (`~/.skf/workspace/`)

**North-star principle:** _the workspace is an optimization, never a gate._ Every failure path falls back to the ephemeral behavior.

The workspace is a shared, system-level cache of git clones and their tool indexes, used in place of a fresh clone for each forge. It is designed as four layers that each ship on their own, when real use shows the need.

### Layer 0: core workspace (shipped)

Persistent clones and ccc indexes, kept across forges, projects and sessions, with no new dependency. The workspace is created on the first remote forge, under `~/.skf/workspace/` or the folder the `SKF_WORKSPACE` variable names. Some workflows read the commit they need into a private tree of their own, so another run cannot move their checkout: Update Skill, Create Skill on a remote source, and Audit Skill when it audits a newer upstream ref. A lock guards updates to the shared clone. Test Skill, and Audit Skill on its default path, still read the shared clone. Test Skill checks at the start that the clone holds the skill's pinned commit, but a parallel run on another version of the same repository can still move the clone while it reads. Any failure falls back to an ephemeral clone.

### Layer 1: registry intelligence (a light version could ship in 14.2)

Our own parallel test runs showed one forge waiting behind another run's indexing with no message, and qmd collections left behind after runs. So a light Layer 1 could ship in 14.2, or move to a later 14.x. It would give Test Skill, and Audit Skill on its default path, a private tree of their own, so no run reads a clone another run can move. It would also make lock waits say what they are waiting for, and add `workspace list` and `workspace clean` commands, which also list and remove the qmd collections Skill Forge registered. Indexing only the part of a clone that a brief needs comes after a design pass.

The rest of Layer 1 ships when its triggers fire: a workspace with 5 or more repositories, disk complaints, forge failures from concurrent runs, or users asking what their workspace holds. **Registry:** `registry.json` with a `schema_version`, staleness thresholds, a disk budget with LRU eviction, and PID-based locking. **Commands:** `workspace remove` and `workspace migrate`. **Cross-platform hardening:** Windows long paths, case-sensitivity detection, file-lock retry. **Recovery paths:** a self-healing registry, a git health check, and graceful handling of authentication failures.

### Layer 2: tool tenants (not triggered)

Ships when Layer 1 is stable and a tool meets the **Tool Maturity Gate**: a versioned schema, 6 or more months of releases, no critical security fix in the last 3 months, deletion handling in incremental updates, and support for Linux, macOS and Windows. Tenant tools keep their output inside the repository checkout (`.cocoindex_code/`, `graphify-out/` and so on), and the registry's extensible `tools` section tracks each tool's state with no tool-specific code.

**Re-evaluation of December 2026: not triggered.** It found that no candidate clears the gate, and Layer 1, which Layer 2 builds on, has not shipped yet. The [candidates](#layer-2-tenant-candidates) below show where each one stands.

### Layer 3: cross-repo intelligence (not triggered)

Ships when a Layer 2 graph tool is proven and a graph-merging API exists. Scope: merge per-repository graphs into one stack graph, run Leiden community detection across repositories to find architectural layers, offer forge prompts ("you have forged N skills from this repo, here are the parts you have not covered"), detect stack-skill drift at the level of relationships, and keep workspace-level qmd collections.

### Architectural decision: two tiers or one

Layers 2 and 3 as written assume that tenants produce per-repository outputs that Layer 3 merges later, which fits tools shaped like graphify. A credible alternative, shaped like CodeGraphContext, indexes every repository into one embedded graph database (KùzuDB) with queries scoped by `repo_path`, which collapses Layers 2 and 3 into one tier.

**Both shapes remain open.** Two tiers keep tenants modular and match the layers above. One tier reaches Layer 3 sooner, at the cost of letting one tool own more of the surface. The choice will be made when a candidate first clears the Tool Maturity Gate, and it is recorded here so integration work stays coherent with whichever path is chosen.

---

## Layer 2 tenant candidates

Skill Forge contributes upstream rather than forking. Three open-source candidates are tracked side by side. The first to clear the Tool Maturity Gate becomes the Layer 2 anchor, and the others stay referenced. Layer 3 needs two primitives, a cross-repository graph merge and community detection. In the April review, no candidate shipped both.

**Status on 2026-12-16.** This check covered each candidate's license, releases, CI platforms and published security advisories. Items marked "from April" come from the April 2026 review and were not checked again.

- **[graphify](https://github.com/Graphify-Labs/graphify)**, now at `Graphify-Labs/graphify` (it was `safishamsi/graphify`) and Apache-2.0 (it was MIT). It now meets two criteria: its `graph.json` carries a `schema_version`, and it has more than six months of releases. It fails one: its CI runs on Linux only. It published two high-severity security advisories, in September and November 2026. The gate counts only critical fixes, so these do not fail it. This check did not cover deletion handling. Leiden clustering, the algorithm Layer 3 names, is an optional extra. It now also installs into AI coding assistants as a skill of its own, so Skill Forge would read its `graph.json` output as a tenant rather than wrap its commands.
  - From April: a cross-repository graph-merge API, a stable documented Python API, shallow-clone validation.
- **[CodeGraphContext](https://github.com/CodeGraphContext/CodeGraphContext)**, MIT. A native multi-repository graph in embedded KùzuDB, scoped by `repo_path`, with CI on Linux, macOS and Windows. Its last release is v0.5.7, from August 2026. It still has no community detection, which Skill Forge would have to add upstream or delegate. Choosing it means the one-tier path above.
  - From April: a security review (a hardened fork claims path-traversal and Cypher-injection fixes), a stable programmatic API, shallow-clone validation.
- **[repowise](https://github.com/repowise-dev/repowise)**, AGPL-3.0. A codebase-intelligence platform whose `--index-only` mode needs no LLM. It has released since March 2026, so it now meets the six-month criterion, and it now ships Leiden clustering. Its CI runs on Linux and Windows, not macOS. License note: AGPL-3.0 lets Skill Forge (MIT) run the `repowise` binary as a subprocess, but not import repowise as a library, and its network clause would constrain any hosted Skill Forge.
  - From April: cross-repository support in the open-source edition (it was hosted-only).

**Not candidates** (listed so they are not researched again):

- **[GitNexus](https://github.com/abhigyanpatwari/GitNexus)**: PolyForm Noncommercial 1.0.0, source-available but not OSI open source. Ruled out whatever its technical fit, which is strong (multi-repository groups, CLI, MCP and browser).
- **github/stack-graphs**: archived on 2025-09-09. Kept only as a caution against per-language graph-construction DSLs.
- **CodeGraph-Rust**: no canonical repository found. Dropped until a verified URL turns up.

---

## Spec Sync Mechanism

Skill Forge checks skills against the [Agent Skills spec](https://github.com/agentskills/agentskills) as it stood when each release was cut. The spec's governance, adopted in November 2026, says its releases will be tagged and carry a changelog. No tag exists yet. When the first one appears, Skill Forge will add a sync path, most likely a maintainer-side release script rather than a runtime flag, and say which spec release each Skill Forge release targets.

---

## Dates and events we will revisit

| When | Event | What we will decide |
| --- | --- | --- |
| About mid-January 2027 | The new baseline | Publish its cost and time numbers, and run the three-skill check before each later 14.x minor |
| 2027-01-27 | [NVIDIA SkillSpector](https://github.com/NVIDIA/SkillSpector) reaches six months of GitHub releases | Whether Skill Forge offers it as an opt-in scanner. Sooner if its open macOS and Windows issues close and its JSON report gains a top-level schema version |
| 2027-02-05 | [NVIDIA SkillEvaluator](https://github.com/NVIDIA/SkillEvaluator) checkpoint | Check again the agent-harness facts the discovery pre-flight would rely on |
| About March 2027, or later | Earliest 15.0 | Set the 15.0 date when 14.2 ships |
| 2027-05-24 | SkillSpector reaches six months of releases on PyPI | Final call on SkillSpector |
| When [agentskills#506](https://github.com/agentskills/agentskills/pull/506) is decided | The spec's name for eval checks (`assertions` or `expectations`) | Settle the eval packs' field and drop the alias |
| When the Agent Skills spec tags its first release | Versioned spec releases | Start the [spec sync](#spec-sync-mechanism) |

---

## Not planned, and why

- **An opt-in NVIDIA SkillSpector scan.** In our tests it caught no problem the built-in security checks missed, and it warned on some of the good skills we built. We will look again on the dates above.
- **Signing skills (OpenSSF Model Signing or Sigstore).** Skill Forge's provenance works claim by claim, through citations. A signature proves who published a skill, not that it is accurate, and it needs a decision on signing identity.
- **Distribution of generated skills through `gh skill` or as BMAD modules.** `gh skill` is still in preview. At most, Export may print a one-line hint.
- **Agent definition files shipped as a Claude Code plugin.** They work only in Claude Code. The skills CLI is the supported way to install Skill Forge 13 or later, and installing it as a Claude Code plugin is not supported, so Skill Forge would behave differently between hosts.
- **Per-host frontmatter overlays.** To be decided with 15.0.
- **New input types (PDF, OpenAPI, .NET) and RAG exports.** Skill Forge goes deep on checked claims about source code rather than wide on input formats.
- **Tessl Review's automatic fixes.** It has suggested removing provenance, which is what a Skill Forge skill is for.
- **A model tier for each step.** Nothing shows yet that it would help.

---

Most priorities here come from running Skill Forge on real libraries ourselves. If something on this page matters to you, or something is missing, [open an issue](https://github.com/armelhbobdad/bmad-module-skill-forge/issues).
