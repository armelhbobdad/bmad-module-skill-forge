---
title: Verifying a Skill
description: How to audit a skill compiled with Create Skill by tracing an export it cites back to its file and line, in three steps, and what the other workflows record.
---

**Don't take a skill's word for it.** In a skill compiled with Create Skill, almost every documented export carries a citation: a file and a line for a skill built from source, or a documentation URL (`[EXT:...]`) for a docs-only one. The skill's provenance map lists them. When Create Skill clones the source repository, the skill's `metadata.json` also records the commit it read. If a skill says a function exists, you can open the source and see it with your own eyes. If the skill and the source it was read from disagree, that's a bug, and SKF treats it as one. Skills from the other workflows cite less, or cite something else: see [What each workflow records](#what-each-workflow-records).

A citation shows where an export is defined. It does not show that each sentence about that export is right, and not every sentence has one. Test Skill scores how much of the source's exports a skill documents and how closely the signatures match, and its report lists the gaps. A skill can pass that test and still hold a wrong sentence: [oh-my-skills publishes the ones it found and corrected](https://github.com/armelhbobdad/oh-my-skills#corrected-versions).

---

## What each workflow records

The audit below fits a skill that Create Skill compiled from a remote repository it cloned, or from a folder that git tracks, with no uncommitted changes. This is what each kind of skill cites and records:

| Skill | What a citation names | `source_commit` |
|---|---|---|
| Create Skill, from a remote repository it cloned (Forge tier and above, and at Quick tier when the repository is on another host than GitHub) | A file and a line in the repository | The commit the files were read at |
| Create Skill at Quick tier, from a repository on GitHub (it clones none) | A file and a line in the repository. The files are read from GitHub one by one, from the default branch, whatever version you target | The commit GitHub gave for that branch when the run asked, or `null` when it gave none |
| Create Skill, from a repository on GitHub it failed to clone (Forge tier and above) | A file and a line in the repository. The files are read from GitHub one by one, at the ref Create Skill resolved (the `source_ref` in `metadata.json`), or from the default branch when it resolved none | `null` |
| Create Skill, from a local folder | A file and a line in that folder, which `source_repo` names | The commit the folder's git repository was on, or `null` outside git. Create Skill reads the folder as it stands, so a cited line can come from an edit or a file that no commit holds. When that is so, the evidence report has a `source-not-committed` line under Remaining Warnings that names up to three such files. A file in a git submodule or behind a symbolic link is not checked, nor is one that git rewrites at checkout, as Git LFS does. A folder that git ignores inside your project, unless it is a git repository of its own, gets your project's commit, which holds none of its files |
| Create Skill, docs only | A documentation URL (`[EXT:...]`) | `null`: open the page instead |
| Stack Skill, from your project's code | A file and a line, such as `(src/app.js:12)`, in your own code or in a library's installed copy | Not in `metadata.json`. The provenance map's `source_commit` names the commit that was checked out when the stack was built, or `null` outside git. Changes you had not committed are read too, and nothing marks them as uncommitted. In a stack that an older release built, do not rely on this field |
| Stack Skill, composed from other skills | The skill the export came from (`[from skill: ...]`) | None: follow the citation to that skill, and check it there |
| Quick Skill | Nothing for its exports, and it keeps no provenance map. It names the repository | Only the tag or ref Quick Skill read (empty for the default branch) |

---

## The three-step audit

Pick any export that a skill compiled with Create Skill from source cites. Three steps take you to its line in the source.

### 1. Open the skill's `metadata.json`

Every skill SKF compiles has a `metadata.json` next to its `SKILL.md`, in `skills/{name}/{version}/{name}/` by default. `npx skills add` does not copy that file, so an installed skill has none: open it where you installed the skill from. The skills CLI records that place in a lock file:

- **Installed in a project:** `skills-lock.json` in the project.
- **Installed globally:** `~/.agents/.skill-lock.json`, or `$XDG_STATE_HOME/skills/.skill-lock.json` when that variable is set.

In the skill's entry, `source` is the repository and `skillPath` is the path of the `SKILL.md` in it. For a skill you installed from a folder on your disk, `source` is that folder and there is no `skillPath`.

Note two fields of `metadata.json`:

- `source_commit`: the commit SHA Create Skill recorded for the source ([what it says about each kind of source](#what-each-workflow-records))
- `source_repo`: the source repository, or the local folder

This is the anchor: open the files and lines below at this commit.

### 2. Open the skill's `provenance-map.json`

Provenance maps live in `forge-data/{skill}/{version}/provenance-map.json` in the project that compiled the skill. They are part of the audit trail and do not ship inside the skill package. For a skill you installed, look in the repository that publishes it (oh-my-skills keeps its `forge-data/` folder public). When it holds no map, use the citation in the skill's own files instead. In the map, find your symbol. Almost every entry carries its own `source_file` and `source_line` ([oh-my-skills names the ones that have none](https://github.com/armelhbobdad/oh-my-skills#dont-trust-us-audit-us)), and its `confidence` and `extraction_method` name the tool that read it. The skill's `SKILL.md` and its `references/` files also cite signatures inline, as `[AST:file:Lnn]` for an export ast-grep matched or `[SRC:file:Lnn]` for one read by eye, so you can often go straight to step 3. The entry for an export ast-grep matched looks like this:

```json
{
  "export_name": "search",
  "export_type": "function",
  "source_library": "cognee",
  "params": ["query_text: str", "query_type: SearchType = SearchType.HYBRID_COMPLETION"],
  "return_type": "list[SearchResult]",
  "source_file": "cognee/api/v1/search/search.py",
  "source_line": 45,
  "confidence": "T1",
  "extraction_method": "ast-grep",
  "ast_node_type": "function_definition",
  "signature_source": "T1"
}
```

This is the published entry for cognee's `search` in oh-my-skills' [`forge-data/oms-cognee/1.6.14/provenance-map.json`](https://github.com/armelhbobdad/oh-my-skills/blob/main/forge-data/oms-cognee/1.6.14/provenance-map.json), shortened to its first two parameters (`search` takes 28). It points at line 45, where `async def search(` is defined at cognee v1.6.14's commit (`4fb106d3`), and the skill's `SKILL.md` cites `[AST:cognee/api/v1/search/search.py:L45]`. Its labels follow the tool that read it: an ast-grep match gives `T1`, `ast-grep`, the node kind its rule matched and an `[AST:]` citation. An export read by eye instead, because ast-grep could not parse its file, an ast-grep call that failed or timed out left its file unread, or no rule matched it, gets `T1-low`, `source-read`, no node kind and an `[SRC:]` citation, at every forge tier.

The 1.6.14 map passes the [line, label and citation checks](#workflow-time-enforcement) that SKF 3.0.0 added. Each Update Skill run that wrote it ran them: the move to v1.6.14 changed 15 citations from `[SRC:]` to `[AST:]`, for entries ast-grep now matched, and the two repairs after it found nothing to fix ([evidence report](https://github.com/armelhbobdad/oh-my-skills/blob/main/forge-data/oms-cognee/1.6.14/evidence-report.md)). A strict SKF 14.0.2 test passes the skill at 99% (see [the scores](#the-scores-including-the-ones-we-lose)). The version before it, 1.6.2, pinned to v1.6.2 (`ba3631f2`), has its own map next to it, which passes the same checks. Under SKF 4.0.0 a strict test passed the skill at 99%. SKF 7.0.0's Test Skill found real errors in it, all since fixed by hand against the pinned source. SKF 7.0.0 and 8.0.0 then blocked it on two false positives, comparing the skill's forms of the lightweight `cognee.pipelines.run_pipeline` with the dataset orchestrator of the same name ([#918](https://github.com/armelhbobdad/bmad-module-skill-forge/issues/918)). SKF 9.0.0 compares each form with the declaration its own citation names, oh-my-skills added the citation one of those forms lacked, and a strict test passed the skill at 99%, as the strict SKF 10.0.0 and 14.0.2 tests of 1.6.2 did later. An older map, [`forge-data/oms-cognee/1.0.0/provenance-map.json`](https://github.com/armelhbobdad/oh-my-skills/blob/main/forge-data/oms-cognee/1.0.0/provenance-map.json), was compiled before labels followed the tool and still shows what those checks catch. It records `search` as `source-read` but labels it `T1`, and it points at line 26, the blank line above the definition, while that version's `SKILL.md` cites `[AST:cognee/api/v1/search/search.py:L27]`. A source read is `T1-low` with an `[SRC:]` citation, and its line is 27, the `def` line at v1.0.0.

### 3. Visit the upstream repo at the pinned commit

Open `{source_repo}` at `{source_commit}`, jump to `{source_file}` line `{source_line}`. The signature in `SKILL.md` should match what you see in the source.

If it doesn't, **that's a bug**, unless the skill was built from a local folder with changes you had not committed. For a skill you built, Test Skill (`@Ferris TS`) rates a signature mismatch as a Critical gap, which stops the test at its [hard gate](#hard-gate). It compares only what a signature writes: a component by its props alone, so `FC<P>` and `(props: P) => JSX.Element` are one signature, and a type or a return type the skill does not write, or type arguments it leaves out (`dict` against `dict[str, Any]`), are not compared. When the skill documents a name in several places, such as a brief usage in `SKILL.md` and a full props list in a reference file, each form that lists parameters, gives a usage or states a return type is compared, and a `const` holding a component, such as a `forwardRef(...)` result, is compared by the usage or declaration the skill writes for it. When the source declares two functions of one name, a form is compared only with the one its own `[AST:]` or `[SRC:]` citation names, at a line or in a range that holds its line or a later one before the next declaration the extraction records in that file. Test Skill reads that citation on the form's line, or on the next non-blank line unless that line writes the name itself, and, for a form in a code block, in a comment just above it in the block or, when the block documents no other form of the name, in a comment on the block's first non-blank line or on the first non-blank line after the block, unless that line writes the name. A line that writes two forms of the name that differ, such as a table row that quotes the other function's form as a contrast, gives none of those forms a citation. A form whose citations name neither function, or both, is compared as before, with the declarations the package exports. A form in a code block is also compared with each function of its name that the block's caption cites, and matches when it matches any of them. A caption is the last non-blank line before the block, with a blank line or a heading above it, when it opens with the name, or for a method its class, in code and directly followed by its citation, such as `` `connect` [AST:net.py:L12] ``; for a method, the citation of its class that stands before its name on the line after the block counts too. A caption only adds to what a form is compared with, so it never causes a mismatch. One case stays as before: a function's form whose own citation is inside another declaration's body, in a file that does not declare the name, when the package exports the name from several places or from none that Test Skill can locate. A form that is wrong where it stands but right for the function its caption cites gives no gap, such as one written word for word at two places that cite different classes. A JavaScript function the package also declares in a TypeScript declaration file is compared with both declarations and matches when it matches either, so `uid(length?: number): string` matches the declaration file though the JavaScript declares `uid(len)`. A `.d.ts` beside the `.js`, such as `src/index.d.ts` for `src/index.js`, is read with it: a form citing the `.js` is compared with both, and one citing only the `.d.ts` with the `.d.ts` alone. One elsewhere that types no other function of the name is offered only to a form that cites neither file. One elsewhere in a folder such as `dist/` or `esm/` is left out unless the package exports it or, for a function's or a class's signature but not a method's, its own citation or its entry in the provenance map names it (for a class whose line in the extraction holds ` extends `, or a const or variable whose line there holds no `(` and no `=>`, only a citation that binds the form to that file, as before), and a signature whose citation binds it to the JavaScript declaration alone (at its line, in its range, or the file with no line) is not compared with it. The overloads of a name in one file, such as Python `@overload` stubs and the implementation after them, or Kotlin functions of one name with different parameters, count as one function: a form that cites any of them is compared with all of them, and matches when it matches any one. Two differences a caller never meets are rated lower and still count as matching: a renamed parameter in a TypeScript, JavaScript, Go, Rust, Java, C or C++ file, whose callers pass arguments by position, is a Low gap, and an optional parameter left out of a signature the skill labels partial (such as `Props (simplified)`) is an Info observation. A renamed Python parameter stays Critical, because Test Skill cannot see which parameters a caller must pass by position, and so does a renamed Vue component prop, which callers set by name. Update Skill (`@Ferris US`) with `--from-test-report` repairs the gaps a test report lists. If you think SKF extracted it wrong, [open an issue](https://github.com/armelhbobdad/bmad-module-skill-forge/issues/new/choose). Falsifiability isn't a feature. It's the whole deal.

### Workflow-time enforcement

SKF checks the same anchor while it works. For a remote repository it clones, that keeps a skill and its citations on one commit.

- **Create Skill (`@Ferris CS`)**, at Forge tier and above, and at Quick tier from another host than GitHub, reads a remote source in a private checkout at the commit it resolves from the brief: the ref its `target_ref` names, or the tag that matches its version. It records that commit as the skill's `source_commit`, and it moves SKF's shared clone of the repository to the same commit. If it could not move the clone, it says why, and the run skips ccc discovery and the ccc index registration. When it cannot read a GitHub repository into a checkout, it reads the files from GitHub one by one and records `null`: see [What each workflow records](#what-each-workflow-records). When it cannot read a repository on another host, it stops. It reads a local folder as it stands, at every tier, and records the commit the folder's git repository is on, or `null` outside git, without checking for uncommitted changes.
- **Update Skill (`@Ferris US`)**, for a skill built from a remote repository, reads the source in a private checkout at the commit that the skill's `source_ref` (or the `--target-ref` you pass) points to now. When it writes, it records that commit as the new `source_commit`. If it could not move SKF's shared clone to that commit, its report says why and how to move it. For a skill built from a local folder in a git repository, it reads the folder as it stands and records the commit the folder was on (`git rev-parse HEAD`) as the new `source_commit`. When it finds no change, it does so only if git shows that every file the skill is made from is the same at both commits; otherwise its report says why the old one stays.
- **Test Skill (`@Ferris TS`)**, and **Update Skill with `--from-test-report`** (a repair driven by a test report's gaps), first compare the commit your local source is on (`git rev-parse HEAD`) with `metadata.source_commit`. For a source folder below its repository's top level, such as a folder of your own project, a commit that changes no file under that folder is not drift: they compare that folder's files at the two commits. If they differ, they stop before reading any source: Test Skill with `workspace-drift`, Update Skill with `halted-for-workspace-drift`. The message names the commit to check out or, when the repository does not hold that commit, what works instead, so a spot-check never quietly reads the wrong tree.
- To read the current commit anyway, pass `--allow-workspace-drift`. The final report records the override. In Test Skill, a pass under this override is recorded as `pass-with-drift`, and SKF recommends Update Skill instead of export. Update Skill with `--from-test-report` takes nothing from the current commit: it never moves a provenance line to it or records one from it, and it reads no signature, parameter list, return type or node kind there. Every new or changed export in the test report, whatever its severity, needs one of those from the source, so it stops the run with `halted-for-workspace-drift` before it changes the skill, and the message lists what each gap needs. A rescope (a gap that takes an export out of the skill's scope) stops the run the same way, because recounting the public API needs the pinned tree: the run has not written the scope amendment to the skill brief yet, so the brief stays as it was and a re-run asks again. A report whose gaps are only provenance line fixes, structural fixes or metadata patches still runs: a line it would have moved is recorded as `unknown` instead, and a node kind it would have looked up in the source stays as it is, each with a warning, while the stats keep the public API counts `metadata.json` records.
- **Line, label and citation checks.** When the source is on disk, Create Skill and Update Skill check that each provenance `source_line` in a Python, TypeScript or JavaScript file is the line that defines its export (the `def` or declaration line, not a decorator or blank line above it). With or without the source, they check that each `[AST:]` / `[SRC:]` citation matches how its entry was extracted: ast-grep gives `[AST:]`, reading the source by eye gives `[SRC:]`. Each entry's labels must also match its `extraction_method`: an ast-grep entry is `T1` with a node kind, and an entry read by eye is `T1-low` with no node kind and a `signature_source` other than `T1`. They relabel an entry that disagrees, so a source read labeled `T1` becomes `T1-low`. They also ask the ast-grep CLI whether each ast-grep entry's `ast_node_type` is a node kind of its file's language, and replace a kind it does not know with the kind the matching recipe declares. They fix each finding that has one answer and list the rest as warnings in the evidence report. With the local source at hand, Test Skill reports each wrong line as a Low gap, and Update Skill with `--from-test-report` moves the entry to its definition line. When the checks find no line that defines an export, which can mean a shape they do not cover, the entry is left as it is and Test Skill asks you to check it by hand.

---

## Where to look for what

Every file in the per-skill output carries a specific job. Here's the lookup table for the really skeptical:

| Question | File |
|---|---|
| What commit was the source at? | `skills/{name}/{version}/{name}/metadata.json` → `source_commit` (see [What each workflow records](#what-each-workflow-records)) |
| Which symbols are documented and where did each come from? | `forge-data/{name}/{version}/provenance-map.json` |
| What AST patterns were used for extraction? | `forge-data/{name}/{version}/extraction-rules.yaml` |
| What signatures, types, and examples did the extractor actually capture? | `forge-data/{name}/{version}/evidence-report.md` |
| How was the skill scored? Show me the math. | `forge-data/{name}/{version}/test-report-{name}-{run_id}.md` (one report per run, named with the run ID; the newest one counts. Test Skill gives a report this name only once its checks pass, so a run that halts leaves just its hidden in-progress file, `.skf-test-report-{name}-{run_id}.md`, and the last finished report still counts. Reports from SKF 2.x and earlier are named `test-report-{name}.md`) |
| How was the skill scoped, and what was deliberately left out? | `forge-data/{name}/skill-brief.yaml` |
| Does the package contradict itself, cite unpinned docs or state old changelog behavior as current? | the test report's Claim Checks (advisory) section (see [Claim checks](#claim-checks-advisory)) |
| Does the source say what the skill's cited sentences say? | `forge-data/{name}/{version}/claims-ledger-{run_id}.json`, for the claims that a run with `--judge-claims=on` read (see [Judged checks](#judged-checks-opt-in)) |
| Does a script read the signatures as the judges did? | the test report's Signature Comparator (shadow) section (see [Signatures compared by script](#signatures-compared-by-script-shadow)) |

Everything a reader needs to reconstruct the compilation is in the two sibling directories: `skills/` ships to consumers, `forge-data/` is the audit trail.

---

## The scores, including the ones we lose

The [scoring formula](#how-the-score-is-computed) is deterministic and the pass threshold is **80%**. Every test report also logs the specific edges where a skill falls short, so the numbers aren't marketing.

Take oh-my-skills' four reference skills as an example. Under SKF 4.0.0, strict tests that applied the signature rule as then written passed oms-cocoindex at 100% and oms-cognee at 99%, and blocked the other two. Earlier passes are kept in each skill's history; the oms-cocoindex, oms-cognee and oms-storybook-react-vite ones read the rule leniently.

SKF 5.0.0 to 7.0.0 put every signature rule in one file that every judge reads, compare each form a skill documents, and pin the names and signatures it writes in a fixed form. On the same skills, the first 7.0.0 tests passed oms-cocoindex and oms-uitripled at 100% (uitripled's `cn` false positive was gone) and blocked oms-cognee, on 8 Critical and 1 High gaps, and oms-storybook-react-vite, on 1 Critical gap with Export Coverage at 63.78% of the names its brief's `scope.tier_a_include` lists. Two rounds of fixes per skill (three for oms-storybook-react-vite), each followed by a strict re-test, then found real errors in all four skills, the two that passed included:
- `@coco.fn(batching=True)` documented as a working decorator, although at the pinned commit it raises `ValueError` for any function.
- Defaults written on props that a component's props type requires.
- Prose calls that leave out a required argument.
- 134 tier A names the storybook skill did not document.

Every fix was made by hand against the pinned source. Each round's fixes were reviewed before its test, except the last one-row storybook correction.

Under SKF 10.0.0, strict tests of the versions then shipping, run as Test Skill is designed, with its subagents, passed all four: three at 100% and oms-cognee at 99%. 9.0.0 compares each documented form with the declaration its own citation names ([#918](https://github.com/armelhbobdad/bmad-module-skill-forge/issues/918)), which, once oh-my-skills cited the lightweight runner's declaration after its fenced form, cleared the two false positives that blocked oms-cognee under 7.0.0 and 8.0.0. Under 9.0.0, oh-my-skills' first runs took Test Skill's no-subagent fallback; re-run as designed, two passes became blocked runs on readings of correct text ([#1034](https://github.com/armelhbobdad/bmad-module-skill-forge/issues/1034), [#1043](https://github.com/armelhbobdad/bmad-module-skill-forge/issues/1043)) until oh-my-skills rewrote those lines. 10.0.0 settles four of the calls the 9.0.0 passes turned on ([#999](https://github.com/armelhbobdad/bmad-module-skill-forge/issues/999), [#1045](https://github.com/armelhbobdad/bmad-module-skill-forge/issues/1045), [#1050](https://github.com/armelhbobdad/bmad-module-skill-forge/issues/1050), [#1003](https://github.com/armelhbobdad/bmad-module-skill-forge/issues/1003)); the fifth, oms-uitripled's grouping of the grid helpers, was an error, which oh-my-skills fixed ([oh-my-skills#21](https://github.com/armelhbobdad/oh-my-skills/issues/21)). 10.0.0 also confines the inventory reader to the skill under test ([#1036](https://github.com/armelhbobdad/bmad-module-skill-forge/issues/1036)), and has the reader and each per-file signature judge record each reading they find the rules leave open, which the report lists under Borderline Calls ([#1021](https://github.com/armelhbobdad/bmad-module-skill-forge/issues/1021)). The first 10.0.0 tests listed lines whose other reading would block in all four skills. One was a real error, which oh-my-skills fixed: a Storybook theme row named `create()` as the producer of `StorybookTheme`. In oms-cocoindex, oms-cognee and oms-storybook-react-vite, oh-my-skills rewrote the other lines, which were correct, in forms the rules read one way, except three that it checked no reading turns into a gap on these skills; it left oms-uitripled's four as they were. That skill's first 10.0.0 test came after oh-my-skills fixed [oh-my-skills#21](https://github.com/armelhbobdad/oh-my-skills/issues/21) and nine more errors of its kind, and after it oh-my-skills fixed one more sentence, a `"use client"` claim, and added a gotchas section, which Skill Forge 10.0.0's export needed to keep the snippet's pitfalls. oh-my-skills then re-tested each skill once, with no change in score. Three of those four reports still listed a few readings that would block if a reader took them the other way, on text that matches the source and on lines the 10.0.0 fixes did not change. The judges and readers also still read some cases differently from run to run: three oms-uitripled lines were matches in one 7.0.0 run and Critical gaps in the next, with no change to the lines, and on oms-uitripled text that differed in two passages, three 10.0.0 readers listed 35, 10 and 70 open readings.

Today, on a strict SKF 14.0.2 test of the version each one ships, run with Test Skill's subagents, all four pass: three at 100% and oms-cognee at 99%. Since 11.0.0 the test also compares each method form with its owner's member and the forms of documented extras, and it counts a name a skill writes only in an import line or as a bare mention in running text or a bullet list as undocumented. oh-my-skills moved to 14.0.2 without changing a skill. oms-cocoindex, oms-storybook-react-vite and oms-cognee, then at 1.6.2, kept their scores. oms-uitripled, then at 0.1.0, passed its first test at 98.9%: the skill named seven UI primitives only in import lines and `THEME_STORAGE_KEY` only in a bullet, which the 10.0.0 test had counted as documented. Update Skill's gap-driven mode (`--from-test-report`), run on that report, documented the eight from the pinned source, and the re-test passed at 100%. Update Skill then moved two skills to newer upstream commits, each as a new version next to the old one. oms-uitripled 0.1.1, pinned to `05d18376`, passed its first strict test at 100%. oms-cognee 1.6.14, pinned to v1.6.14 (`4fb106d3`), came from an update session that reported three departures from the workflow, which oh-my-skills' [TRUST.md](https://github.com/armelhbobdad/oh-my-skills/blob/main/TRUST.md#per-skill-denominator-disclosures) lists: its read workers ran on 40 of the 150 changed files, it re-pointed 475 citations with a script of its own, and it wrote the merged files into the package by byte-exact copy. It passed its third strict test at 99%, after two gap-driven repairs: the first test was blocked by one High split-body gap, two reference files the update left giving `run_tasks_parallel` different return types, and the second by two Critical and two High gaps from one table cell, whose `search(node_name=...)` and `recall(node_name=...)` calls the judges and the split-body check read as leaving out the required `query_text`. The first test had read the same cell and flagged nothing: the judges and readers still read some cases differently from run to run. Each report lists a few readings that would block if a reader took them the other way, on text that matches the source, and another run could list others; the table names them. Where a report prints only a percentage, the count below comes from oh-my-skills' [TRUST.md](https://github.com/armelhbobdad/oh-my-skills/blob/main/TRUST.md#per-skill-denominator-disclosures): each Type Coverage count and oms-cognee's 186 signatures from the run's own scorer output, and oms-uitripled's 282 signatures from the rows its report's Export Coverage table marks with a signature. Every report, the failing ones included, is kept: in the skill's `forge-data/` folder, or, for the reverted oms-storybook-react-vite repair, in oh-my-skills' git history. Even a passing report names the drift it found:

| Skill | Score | What the report discloses |
|---|---|---|
| [oms-cocoindex](https://github.com/armelhbobdad/oh-my-skills/blob/main/forge-data/oms-cocoindex/1.0.0/test-report-oms-cocoindex-20261216T105704Z-e81931b0.md) | **100%** | 72/72 exports of the root barrel, 136/136 signatures and 42/42 types; the 10.0.0 test, before method forms and documented extras were compared, checked 42 signatures. Two listed readings would block read the other way: `TargetActionSink.from_fn` and `from_async_fn` (`references/target-state.md:36` and `:38`) return `TargetActionSink[...]`, which the judge read as standing for type arguments the form does not show; read as a written type argument, each is a Critical gap. Left open: five false Medium stale-documentation gaps on the CLI commands `cocoindex ls`, `show`, `update`, `drop` and `init`, which exist at the pinned commit (14.0.2's stale-name check has no rule for a documented command), and a metadata count. |
| [oms-cognee](https://github.com/armelhbobdad/oh-my-skills/blob/main/forge-data/oms-cognee/1.6.14/test-report-oms-cognee-20261216T194918Z-2b471138.md) | **99%** | Version 1.6.14: 99/99 exports of the `cognee/__init__.py` barrel at pinned commit `4fb106d3` (v1.6.14), 186/186 signatures and 43/43 types. External Validation is 90%: SKF Skill Check rates the `SKILL.md` body at about 7,400 tokens, over its 5,000-token budget. Two listed readings would block read the other way: the COGX 0.2 header members of six record types (`SKILL.md:203`), which the reader kept optional, as the row states them, and the typed attribute bullets of `ConflictDetail` and eleven other models (`references/full-api-reference.md:473`), which it read as fields, not parameters. Left open: a Medium stale-documentation gap on `run_migrations`, a root export whose file the brief scopes out, and the token budget. Its discovery test did not run: the session found no agent type without file and shell tools to route the prompts. |
| [oms-storybook-react-vite](https://github.com/armelhbobdad/oh-my-skills/blob/main/forge-data/oms-storybook-react-vite/10.3.5/test-report-oms-storybook-react-vite-20261216T105709Z-987df3c0.md) | **100%** | Counted on the brief's `scope.tier_a_include` set: 370/370 exports, 190/190 signatures and 128/128 types; the 10.0.0 test, whose signature plan compared no method form ([#1088](https://github.com/armelhbobdad/bmad-module-skill-forge/issues/1088)), checked 170 signatures. Three listed readings would block read the other way. Two are on the `Meta` doc block (`SKILL.md:120` and `references/doc-blocks.md:75`): compared with the React `Meta` type alias instead of the doc block, each is a Critical gap. The third keeps core's `composeStory` and `composeStories`, which the skill describes in words, apart from React's; paired as one export, they would give a High split-body gap. Left open: a High gap from the discovery test, which runs after the gate (of three prompts that name no library, one reached the skill), and a metadata count. |
| [oms-uitripled](https://github.com/armelhbobdad/oh-my-skills/blob/main/forge-data/oms-uitripled/0.1.1/test-report-oms-uitripled-20261216T152720Z-768db353.md) | **100%** | Version 0.1.1, pinned to upstream `05d18376`: 333/333 exports against the stored count for the brief's `scope.include` union, 282/282 signatures and 44/44 types. Three listed readings would block read the other way: the skill's two `GridCell` exports, a component and an interface it says are different, compared as one; `UILibraryProvider (default shadcnui)` (`SKILL.md:105`), a note on the provider's default, read as a call; and `npx uitripled add <component-id>` (`SKILL.md:179`), read as a required argument against the optional `[component]` of `references/catalog.md`. Left open, all Medium: three false stale-documentation gaps on CLI commands (the same defect as oms-cocoindex's), two brief globs that match no file, a metadata count and the `scripts/` folder, which `SKILL.md` gives no section. Its discovery test did not run, for the same reason as oms-cognee's. |

Perfection is suspicious. Visible fallibility is trustworthy. SKF writes down the edges it can't score cleanly, so you can read them and decide for yourself whether the remaining coverage is enough for your use case.

### oms-storybook-react-vite: a worked example of a score that was too high

A first round of SKF 4.0.0 repairs of oms-storybook-react-vite, three Update Skill runs, passed at 99.93% by documenting about 800 internal names that its brief's wide `code/core/**` glob pulled in. Those repairs were reverted, and the brief now names the story-authoring entry points in `scope.tier_a_include` (280 names).

After the tiered brief, two re-tests were blocked and repaired by Update Skill before a third scored the skill at 95.17%. That number was still too high, for two reasons:
- Export Coverage read 100% because the stored count then credited every documented name ([#792](https://github.com/armelhbobdad/bmad-module-skill-forge/issues/792)).
- Its signature judges read the doc-block prop lists leniently, a call no rule settled then. Test Skill's signature rules now say how a props list compares.

Removing the stored count made the next run name every undocumented export. It measured 206 of the 280 authored names documented, and it found real errors, such as `definePreview` listed under `storybook/preview-api`. Update Skill repaired 22 signatures from a later report. Two fixes were made by hand because its repair halted: the test had cited Angular's `definePreview`, and Update Skill would have copied that signature into a React skill ([#824](https://github.com/armelhbobdad/bmad-module-skill-forge/issues/824), [#830](https://github.com/armelhbobdad/bmad-module-skill-forge/issues/830)). The other hand fixes, also checked against the pinned source, corrected errors no test gap covered and a later re-test's `DocsContainer` and Canvas gaps.

A strict SKF 4.0.0 test of the version that shipped then ([report](https://github.com/armelhbobdad/oh-my-skills/blob/main/forge-data/oms-storybook-react-vite/10.3.5/test-report-oms-storybook-react-vite-20261103T131516Z-6e2b972a.md)) covered all of those fixes. It was blocked on 4 Critical gaps: two compared the React portable-stories wrappers with core's functions, and two were older real errors no earlier run had flagged. So oh-my-skills published no score instead of quoting the earlier number.

SKF 7.0.0 measures the skill against the names its brief lists. Its first test found 63.78% of them documented. The next rounds documented the 134 missing names and fixed the errors the tests and reviews found, by hand against the pinned source. A strict SKF 7.0.0 test of the version that ships passed at 98.23%, and the same text passed strict SKF 8.0.0 and 9.0.0 tests at 100%. Run with Test Skill's subagents, the 9.0.0 test then blocked on one Critical gap: a cell that wrote two `actions` overloads, which its reader recorded as one entry, so the test compared them as one parameter list ([#1043](https://github.com/armelhbobdad/bmad-module-skill-forge/issues/1043)). With each overload in its own row, the skill passed at 100% ([report](https://github.com/armelhbobdad/oh-my-skills/blob/main/forge-data/oms-storybook-react-vite/10.3.5/test-report-oms-storybook-react-vite-20261108T143553Z-31d5d0c1.md)). Nothing was hidden: every report on the way is kept.

That's the pattern SKF asks you to trust: when scoring can't reach 100%, the report says so, cites the line, and leaves a fingerprint for the next audit.

---

## How the Score Is Computed

The Test Skill workflow (`@Ferris TS`) calculates the completeness score: a weighted measure of how much of its source's export surface a skill documents and how closely the signatures it writes match the source. This score is the quality gate. A pass means the score reached the threshold, and the skill is ready for export. The score weighs the share of the surface on the report's **Denominator:** line that the skill documents, how closely its signatures and types match, its coherence in contextual mode, and External Validation, the SKF Skill Check quality score, averaged with the Tessl Review score when you opt in to Tessl Review. It does not mean every claim in the prose is true: apart from naive mode's check that a description calling an export async or sync agrees with the examples, no step checks what the prose says a call does, and no step runs an example. The report's Completeness Score section says so on its **Checked:** and **Not checked:** lines. A run you give `--judge-claims=on` has a judge read some of the cited claims, but as advice beside the score: see [Judged checks](#judged-checks-opt-in). A fail routes it to Update Skill for repair. When there is too little evidence to grade the skill, the result is INCONCLUSIVE, and SKF asks you to review it by hand.

### Categories and weights

The score is a weighted sum of up to five categories. The weights below are the starting point. No single run scores all five: naive mode drops Coherence, and contextual mode drops Signature Accuracy and Type Coverage.

| Category | Weight | What it measures |
|---|---|---|
| **Export Coverage** | 36% | Percentage of source exports documented in `SKILL.md` |
| **Signature Accuracy** | 22% | Documented function signatures match actual source signatures (parameter names, types, order, return types). A renamed parameter in a TypeScript, JavaScript, Go, Rust, Java, C or C++ file, whose callers pass every argument by position, still matches, and so does a signature the skill labels partial that leaves out only optional parameters. A component is compared by its props alone, a type or return type a signature does not write is not compared, and each form a name is documented in is compared on its own, with the declaration its own citation names when the source has two of that name (overloads in one file count as one). A method the skill documents on a class or object is compared with the member of that name its owner declares (for an object, its class), under the name `Owner.method`, when the source surface records its owner (for a documented extra, its declaration) and the ast-grep recipe runner built it (the per-file scan Test Skill falls back to when the runner cannot run compares no method form) |
| **Type Coverage** | 14% | Types and interfaces referenced in exports are fully documented |
| **Coherence** | 18% | Cross-references resolve, integration patterns are complete (contextual mode only) |
| **External Validation** | 10% | SKF Skill Check quality score (0–100), averaged with the Tessl Review score (0–100) when you opt in to Tessl Review |

### Formula

```
total_score = sum(category_weight × category_score)
```

Each category score is a percentage: `(items_passing / items_total) × 100`.

**Coherence** (contextual mode) combines two sub-scores:

```
coherence = (reference_validity × 0.6) + (integration_completeness × 0.4)
```

If no integration patterns exist, coherence equals reference validity alone.

**External validation** averages SKF Skill Check and Tessl Review when both produce a score. When only one does, that score is used. When neither does, the 10% weight is redistributed proportionally to the other active categories.

**Tessl Review is optional.** It runs only after you set `tessl_review_workspace` in `_bmad/_memory/forger-sidecar/preferences.yaml` to the name of one of your Tessl workspaces (after `tessl login`, or with `TESSL_TOKEN` set). Create Skill and Test Skill then send the skill's `SKILL.md`, `references/`, `scripts/` and `assets/` to Tessl, where each review stays in that workspace's history, and each fresh review spends Tessl credits; each workflow run can spend one. In our test on tessl 0.130.0 (December 2026), one review counted 10 credits, on a Free plan of 1,000 credits a month, and checking on it with `tessl review view` counted none. Tessl's changelog for tessl 0.117.0 calls Skill Review free: since then `tessl review run` no longer stops an organization that is out of credits; in our test a review still counted them. A review takes Tessl about two minutes: the workflow checks on it in calls of under two minutes each, for up to about ten minutes, and records `timeout` if it has not finished by then. SKF never applies Tessl's suggestions: it lists them in the evidence and test reports, and you act on a description suggestion by editing the brief.

### Deterministic scoring

The weight redistribution and score aggregation are computed by a deterministic Python script ([`compute-score.py`](https://github.com/armelhbobdad/bmad-module-skill-forge/blob/main/skills/skf-test-skill/scripts/compute-score.py)). It reads, by path, the score files the earlier steps' scripts wrote in the run folder, such as the Signature Accuracy and Type Coverage that `score-signatures.py` scored and the export surface `load-coverage-inputs.py` built, so no score is copied out of the test report by hand. Same inputs always produce the same score. When a scoring script cannot run, Test Skill halts without a score rather than scoring by hand.

### Naive vs contextual mode

Test Skill runs in one of two modes, detected automatically:

- **Contextual mode** (stack skills): Coherence is scored, but Signature Accuracy and Type Coverage are not, because a stack skill's signatures and types belong to the libraries it combines. Their 36% is shared out in proportion, so Export Coverage weighs about 56%, Coherence about 28% and External Validation about 16%.
- **Naive mode** (individual skills): Coherence is not scored. Its 18% weight is redistributed:

| Category | Naive Weight |
|---|---|
| Export Coverage | 45% |
| Signature Accuracy | 25% |
| Type Coverage | 20% |
| External Validation | 10% |

### Tier adjustments

Some categories cannot be scored for every skill. These conditions skip Signature Accuracy and Type Coverage:

| Condition | Skipped Categories | Reason |
|---|---|---|
| **Quick** tier | Signature Accuracy, Type Coverage | No AST parsing available |
| **Docs-only** skill (every citation is a documentation link, `[EXT:...]`) | Signature Accuracy, Type Coverage | No source code to compare against |
| **Source not on disk**: Test Skill works from the saved provenance map (`analysisConfidence` `provenance-map`), from the export list in the skill's `metadata.json` (`metadata-only`) or from a remote read of the source (`remote-only`) | Signature Accuracy, Type Coverage | Names can be matched, but signatures cannot be re-checked without the source |
| **Stack skill**, any tier | Signature Accuracy, Type Coverage | The signatures and types belong to the libraries the stack combines |
| **Reference-app skill**, any tier | Signature Accuracy, Type Coverage | It documents how parts are wired together, not a library's exports |
| **Command surface** decides because the export surface counts no name | Signature Accuracy, Type Coverage | No export signature or type was compared |
| **Forge / Forge+ / Deep** individual skill with its source on disk | None | Full AST-backed scoring |

When categories are skipped, their combined weight is redistributed proportionally to the remaining active categories. A Quick-tier skill and a Deep-tier skill both pass at the same 80% threshold. The score reflects what your tier can actually measure.

### A library's default export

Whoever imports a default export gives it a name. At the Forge tier and above, with the source on disk, Export Coverage therefore counts it as documented under any of three: `default`, the name its file gives it (`createFoo` for `export default function createFoo`), or the package's own name in camel case (`fooBar` for `foo-bar`). In an ES module library, a documented command of such a name does not count as the default export. At the Quick tier, or without the source, only the name the surface lists counts.

### Names that are not the library's

Export Coverage counts the names of every package the brief's scope takes in, so those of an example project, a test fixture or a bundled dependency count too. When the missing names come from such a folder, add it to the brief's `scope.exclude`, for example `examples/demo/**`, and test again. The score can move either way, because the exclusion can also change which of the library's exports are counted. If the test still counts the names you excluded, its count comes from the skill's `metadata.json`: run Create Skill again.

### CLI skills: the command surface

Export Coverage counts the names a library exports. A CLI documents commands, which no export barrel holds, so for a CLI the export surface can measure what the skill leaves out on purpose: a skill for the qmd CLI documents its commands and is measured against the 38 names its SDK exports. Test Skill therefore also reads the **command surface**: the commands the source declares, read from the scoped source files alone. SKF never runs the tool or its `--help`. The reader knows click, Typer and argparse in Python, commander and yargs in JavaScript and TypeScript, a hand-rolled `switch` on the command name (with a nested `switch` on the subcommand), and cobra in Go. Any other form, such as Rust's clap or an `if` chain, gives no command. It reads each command's full path from what adds it to what: cobra's `AddCommand` calls across packages (`pr merge`), click groups and Typer apps across modules, and commander's `program.addCommand(db)`. A command the program's help hides (`hidden=True`, cobra's `Hidden: true`, commander's `{hidden: true}`, argparse's `help=argparse.SUPPRESS`) and the program's own root command are listed in the report as declared but not counted.

A documented command documents a declared one in either of two ways:

- **By name.** `qmd collection add <path>` names the declared `collection add`, and its parent `collection`. The first word, the program's name, may be left out, and an alias counts. When the reader cannot see what a command is added to (a group from a module it cannot resolve), a documented name that ends with the command's words names it: `tool db migrate` names such a `migrate`.
- **By citation.** The command's own `[AST:]` or `[SRC:]` citation, with a line, lands in the command's declaration or in the constructor or decorated function that declares it (`[AST:src/cli/commands/deploy.ts:L12]` for a `deploy` command registered on that line). Two commands that read alike because neither's parent is known are told apart only this way.

The command surface is shown, not imposed:

| Run | Verdict surface | What the report shows |
|---|---|---|
| The export surface counts names (the default) | Export | The export score decides. A **Command Surface** subsection at the end of the Completeness Score section shows the command coverage and score beside it, as information only |
| `--surface=command`, or `scope.coverage_surface: command` in the brief | Command | The command score decides; the export score is shown beside it. The flag wins over the brief |
| The export surface counts no name, and a CLI framework in the source declares commands | Command | The run scores on its commands where it used to halt `indeterminate-surface`, without Signature Accuracy and Type Coverage, since no export was compared. The halt's advice to check `scope.include` stays as a note. Commands found only in a `switch` on a command name keep the halt unless you ask for the command surface |
| `--surface=export`, or `scope.coverage_surface: export` | Export | As before, a run whose export surface counts no name halts `indeterminate-surface` |

So a run that gets a score from its exports keeps its verdict, its score and its gaps unless you opt in. When the command surface decides, each declared command no documented command names is a Medium `Missing command` gap at the line that declares it, and no documented name is judged stale. `@Ferris US <name> --from-test-report` does not repair a `Missing command` gap: it lists the gap and writes nothing for it, so you fix it by hand, documenting the command from the declaration the gap cites, then test again. It lists a stale-documentation or metadata-drift gap the same way, and you fix one as its reason says. A documented command the reader did not find may be declared in a form it does not read.

On the two CLI skills of the 14.0.2 re-baseline, the qmd skill scores 22.48% (FAIL) on its SDK exports and 97.66% on its 35 commands (only `skill help` is undocumented). The skill-check skill scores 100% on both.

### Hard gate

Before scoring, a hard gate reads the run's gap ledger, `test-findings-{run_id}.json` in the skill's version folder under `forge-data/`, where the coverage, coherence and external validation steps record every gap they find with its severity. If any gap is **Critical** or **High**, Test Skill stops there: no score is computed, and the result is FAIL whatever the coverage. A blocked run still completes its record. It writes the Gap Report, with the blocking gaps first, and a FAIL result record whose `halt_reason` is `hard-gate-blocked`, runs the `on_complete` hook and the health check, then exits with code 2. SKF recommends `@Ferris US <name> --from-test-report` to repair the blocking gaps, or `@Ferris SS <name>` for a stack skill, which Update Skill does not take (with `mode=compose` for a stack composed from other skills). Medium, Low and Info gaps pass through to scoring: a missing export, for example, is Medium, so it lowers Export Coverage and the threshold decides the verdict.

### Pass/fail

```
threshold = --threshold=<N> if you passed it, else default_threshold if your team set it, else the pipeline default, else 80

score >= threshold  →  PASS  →  Recommend export-skill
score <  threshold  →  FAIL  →  Recommend update-skill (create-stack-skill for a stack)
too little evidence  →  INCONCLUSIVE  →  Review by hand
```

INCONCLUSIVE means fewer than two categories were left to score, or a Quick-tier skill had only Export Coverage to go on. It is neither a pass nor a fail: SKF does not export the skill or retry, and it leaves the decision to you. To get a verdict, add evidence and test again: fix what kept SKF Skill Check from scoring the skill (the Gap Report's `SKF Skill Check not run` gap names it), or install ast-grep and re-run `@Ferris SF` to move up a tier.

The default threshold is **80%**. Pipeline aliases declare their own defaults: `forge-auto` targets **90%**, `forge` and `forge-quick` target **80%**. To set the threshold for one run, pass `--threshold=85` to Test Skill, or write `TS[min:85]` inside a pipeline sequence. To change the threshold for your whole team, write `default_threshold = "85"`, with the number in quotes, under the `[workflow]` line of `_bmad/custom/skf-test-skill.toml` (add one if the file has none): it applies to every run given no `--threshold`, ahead of a pipeline's default, while forge-auto (`TS[min:90]`) and Campaign pass their own. A value above 80 never turns a PASS into a FAIL, since the threshold fallback accepts a run scoring 80% or more that no cap failed. That file is read through BMAD's customization script, which `bmad setup` installs; when that script cannot run, Test Skill warns and uses the bundled value, so pass `--threshold` on each run instead (see [Customizing a Workflow](/docs/workflows.md#customizing-a-workflow)).

Test Skill does not run without its tools: a missing `uv` halts the run before it tests anything (`runtime-missing`). Two caps turn a pass into a fail. The first fires whenever the report's `toolingStatus` is not `ok`, for example when the frontmatter validator timed out (`frontmatter-validator-timeout`). A docs-only stack skill that neither SKF Skill Check nor Tessl Review scored is capped the same way, because too little is left to grade it. A docs-only individual skill in that state has only Export Coverage left, so it ends INCONCLUSIVE instead. A capped run stays FAIL at any threshold: the fallback below never accepts it. The cap shows on the report's **Cap:** line and in the result file's `summary.capReason`, and since no skill edit lifts a cap, Test Skill recommends restoring the tooling it names and testing again, and Update Skill as well only when the skill also scored below its threshold.

When no cap fired and a skill scores between 80% and its target threshold (for example, 82% against a 90% target), it still passes at the 80% floor, and the test report's Threshold Fallback subsection (in its Completeness Score section) records the shortfall.

A run that found drift and went on under `--allow-workspace-drift` ends **pass-with-drift**, not PASS, when it reaches the threshold. It read a different commit than the skill cites, so test again on the pinned commit before you export.

### Gap severities

Each step rates every gap it records against the Gap Severity table in Test Skill's [`scoring-rules.md`](https://github.com/armelhbobdad/bmad-module-skill-forge/blob/main/skills/skf-test-skill/references/scoring-rules.md), so a gap gets the same severity on every run. Critical and High gaps found before scoring block the run at the [hard gate](#hard-gate). The others lower the score or guide remediation:

| Severity | Examples |
|---|---|
| **Critical** | A wrong signature (any difference but the renamed parameter and the partial signature of the Low and Info rows), or a fabricated one (a documented export that the source does not define at the line the skill cites; for a class member, no class that its class extends declares it either); a broken reference in a stack skill (a file, skill, type, or `scripts/` or `assets/` file that does not exist) |
| **High** | An inaccurate reference in a stack skill (the target exists but does not match), or a reference whose real path leads outside the skill and its sources; a split-body mismatch (two files of the skill, `SKILL.md` or a `references/` file, document one export differently); `metadata.json` stats that count every export as documented while some are missing from the skill; in an individual skill, a missing required section, an unbalanced code fence, or an example that awaits a sync function or method or skips the `await` of an async one (a method call the check cannot tie to its class is listed but not checked; in a Python, JavaScript or TypeScript example so is a function's call on an object that is neither the package nor a name the skill imports, such as `client.connect()` for a function `connect`) |
| **Medium** | A missing export or type (a missing export lowers Export Coverage); stale documentation (a documented export outside the coverage surface that the run did not match to one declaration in the source, or that a brief scopes out; for a class member, one that a base class of another file or of Python itself declares, or that a Python method only sets on `self`; or one that a class SKF could not read may declare, such as an installed package's: that gap names each class not read, and the `SKF_TEST_RESULT_JSON` line counts such gaps in a `class-members-unchecked` warning); an incomplete integration pattern in a stack skill; in an individual skill, a code fence with no language tag, a function no example names, or a table row whose column count differs from its header |
| **Low** | Gaps in metadata, the description or provenance lines, such as missing optional metadata or a provenance line that is not the definition line; a renamed parameter in a TypeScript, JavaScript, Go, Rust, Java, C or C++ file, whose callers pass arguments by position |
| **Info** | Observations such as style suggestions or a documented extra (a documented name outside the coverage surface that the source still declares); a partial signature (an optional parameter left out of a signature the skill labels partial); an async function whose awaited call in the examples may be on another object, or whose promise an example gives to a framework option that the skill or the source shows to take one, such as `plugins: [storybookTest()]`; discovery testing not performed |

Only some runs can find a documented extra: the source must be Python or TypeScript/JavaScript, and the run needs the Forge, Forge+ or Deep tier, `analysis_confidence` `full`, `workspaceDrift` not `overridden`, a provenance map and a coverage surface that a complete extraction built. On any other run, every documented export outside the coverage surface is stale documentation. The exception is a run that read the names from a package's CommonJS modules: that reading runs no code, so a documented export it lacks is an Info observation, `Not checked by script`. When no JavaScript or TypeScript file of the source tree holds the name at all, the gap is `Not found in the source`. It is Medium stale documentation, or Info with the reason when SKF saw a sign that the package may export the name all the same, such as a use of the exports it did not read or a file only a build writes. Neither blocks the run, because a module SKF did not read may still build the name or pass it on. Check that the package exports the name; if it does not, correct it, or remove it from the skill.

A declaration the run finds only in an `example`, `examples`, `demo`, `demos`, `sample`, `samples`, `scripts`, `playground`, `bench`, `benchmark`, `benchmarks`, `migrations` or `docs` folder right below a package's root, or in an `e2e` or `__fixtures__` folder anywhere, does not count, so a name declared only in `scripts/foo.py` stays stale documentation unless the provenance map cites a file in that folder. A declaration in a file the skill brief scopes out (a `scope.exclude` glob matches it, or no `scope.include` glob covers it) does not count either when a file in the brief's scope also declares the name, so a docs app's copy of a source file is no second declaration. Nor does a module named after the name count (such as `client.py` for a documented `client()`) when the skill documents the name as a function, hook, class, interface, enum or type, unless the provenance map records the name as a module or package, or the module is a TypeScript or JavaScript file that is itself the export (`export default`, `module.exports =`).

Discovery testing runs after the hard gate, so a discovery gap (Info, Medium or High) is counted in the Gap Report and blocks nothing.

### Score report output

The test report includes a score breakdown table showing each category's raw score, weight, and weighted contribution. This example is an individual skill (naive mode) at Deep tier:

| Category | Score | Weight | Weighted |
|---|---|---|---|
| Export Coverage | 92% | 45% | 41.4% |
| Signature Accuracy | 85% | 25% | 21.25% |
| Type Coverage | 100% | 20% | 20% |
| Coherence | N/A | 0% | 0% |
| External Validation | 78% | 10% | 7.8% |
| **Total** | | **100%** | **90.45%** |

A run with a command surface adds a **Command Surface** subsection under the Result: the surface that decided the verdict and why, and, when the other surface is shown beside it, a table of each surface's coverage, score and result, the shadow row marked as information only.

The report also records `analysisConfidence`, how Test Skill read the source (`full`, `provenance-map`, `metadata-only`, `remote-only` or `docs-only`), and includes a degradation notice when source access was limited. It records the health of the tools the run used apart from that, as `toolingStatus`: `ok`, or `frontmatter-validator-timeout`.

---

## Claim checks (advisory)

After its other checks, Test Skill runs three claim checks on the package itself. They are scripts: no model runs and nothing is fetched, and the step reads only their counts, so they cost a run almost no tokens. Each looks for one shape of wrong claim that the package can settle on its own:

- **Package disagrees with itself.** A count the package states in prose that its own files contradict:
  - a `SKILL.md` tier line whose `N T1`, `T1 (N entries)`, `N T1-low`, `N T3` or `N items, all T1` disagrees with `metadata.json`'s `confidence_distribution`, or whose first total no count in `metadata.json` records;
  - `N T2 annotations` when the package carries fewer `[QMD:...]` citations than N (each T2 annotation carries one);
  - `N <things>:` above a list or table that holds another number of items;
  - a count the package corrects elsewhere ("58 globs, not 60") that it still states the old way, on a line that shares a code span with the correction.

  A number after a word such as step, section, rule, HTTP, port, Node or version is not read as a count.
- **Doc provenance not pinned.** A cited documentation URL that cannot be read again at the version the skill pins:
  - a `doc_sources` entry or an `[EXT:...]` citation that reads a repository at `main`, `master`, `trunk`, `develop`, `HEAD` or any `refs/heads/` branch on GitHub;
  - an `[EXT:...]` citation of a docs page whose URL names no version and that no `doc_sources` entry records with a content hash and a fetch date.

  A URL at a tag or a commit is pinned. So is a URL with a version in its path (`/1.4.2/`, `/v1/`, `/3/`, `/1.x/`), a package CDN URL at an exact version (`pkg@1.4.2`) and a web archive snapshot. A docs-only skill pins each page it fetched by recording the page's hash and fetch date in `doc_sources`, so such a page is pinned at any URL, a repository branch included. A skill built from source does not get that exemption for a branch: its docs can be read at the tag or commit it pins.
- **History stated as present.** A sentence that cites a changelog or release notes, names a version older than the pin and states that version's behavior as current, while the package's own note for a later version, up to the pin, says the behavior changed. For example, a tessl-cli skill pinned to 0.129.0 that says "Since 0.99.0 every `--json` command routes errors to stderr" while its own 0.129.0 note says failures now print a JSON document on stdout.

Precision comes first, so each rule is narrow:
- A count about the upstream tool is never checked, since the package cannot settle it.
- A dated history entry, a `T2-past` note, a past-tense sentence and a sentence that itself states a change ("instead of", "no longer") are history already.
- An old note that no later note of the package contradicts is left alone: whether it still holds is a judgment.
- The provenance and history checks do not run on a stack skill, whose composed skills pin their own versions.
- The history check needs a version it can compare, such as 1.4.2, 1.10 or 2.0.0-beta.1. The report says when a check did not run, and why.

The checks are advice. Each finding is a row of the report's **Claim Checks (advisory)** section, after the Gap Report, with its file and line, its shape and the reason. Each of the first 20 findings is also a `claim-check` warning in the `SKF_TEST_RESULT_JSON` line and the result files, then one warning counts the rest. No finding changes the score, the verdict, the hard gate or the exit code. None is a gap, so Update Skill's `--from-test-report` does not act on them. If the checks cannot run, the section says why and the run goes on.

### Judged checks (opt-in)

No script can tell whether a sentence says what the source does. For that you can ask for a judge: `@Ferris TS <name> --judge-claims=on`. It is off by default, and a run without the flag starts no judge.

**What the run then does.** It comes after the other checks, also in a run the hard gate blocked:

1. A script lists the claims that cite the source and picks up to 40. Claims that are new or changed since the last judged run of the same version come first, such as after a repair with `--from-test-report` or an edit by hand. The rest is a sample that leans to sentences with a word such as "always", "never" or "only".
2. One subagent, the judge, reads each picked claim next to excerpts of the source at the pinned commit, and may search the source tree for more. It is told to change no file but its answers.
3. A script looks up each line the judge quotes, at the pinned commit. When the line is not there, the answer is dropped and the claim counts as not read.

A claim that was read is `confirmed` (the judge found that the source says all of it), `refuted` (it found a line that says otherwise about some part), `unsupported` (it found the cited place to be about something else, and no better place) or `cannot-tell`.

**Where to read the result.** The report's **Claims Ledger (advisory)** section counts the readings, says what was not read and why, and lists each `refuted` and `unsupported` claim with its place, the source line behind the reading and the judge's reason. When there is one, a `claims-ledger` warning in the `SKF_TEST_RESULT_JSON` line gives the count. The ledger itself is `forge-data/{name}/{version}/claims-ledger-{run_id}.json`. It lists every cited claim: for one that was read, its text, its citations, the reading and the quoted line; for the others, why they were not read. The next run of the same version keeps a reading while the claim, its citations and the pinned commit stay the same, and spends its 40 on other claims. A normal Update Skill run makes a new version in a folder of its own, and there the judge starts afresh: no reading is kept, and no claim counts as changed. The file is internal, so its format can change in any release.

**What to do with it.** The judge can be wrong, so first look at the claim, at the page around it and at the quoted source line. When a `refuted` claim is wrong, correct the sentence by hand. When an `unsupported` claim cites the wrong place, correct the citation by hand. Then test the skill again. A `cannot-tell` claim asks for nothing.

**What it never does.** It changes no score, gap, verdict, hard gate or exit code. It does not edit the skill, and Update Skill's `--from-test-report` does not act on it. Text that no citation follows in its paragraph or list item is counted, never read, and so is a table row with no citation. A row with one is read whole. A stack skill, a docs-only skill, a skill with no pinned commit, a source tree that is missing, or at another commit in a run with `--allow-workspace-drift`, and a host without subagents get no judge. The section and a `claims-ledger` warning then say why, no ledger is written, and the run goes on.

**How far to trust it.** Before 14.2 we tried the judge on skills whose mistakes we had already listed. It ran by itself, not yet inside a full Test Skill run:

- **On two whole skills** it read all of the 436 claims it can read, in 12 runs that cost $9.31 together. The two skills held 36 mistakes we knew of, and it found 13 of them. Only 18 of the 36 stood in claims it can read. The other 18 stood where it never looks: 14 in text that no citation follows (in a paragraph or list item, the judge reads the text before a citation, not what comes after the last one), 2 in claims that cite only search notes (`[QMD:...]`) and 2 in `metadata.json`. So a run that finds nothing does not clear a skill: half of the known mistakes were out of its reach. It called 1 of 389 right claims wrong as we settled them, or 5 of 389 if four borderline rulings go the other way.
- **On batches loaded with known mistakes** it found 31 of 69. For 26 of the 69, we know of no line in a cited file that shows the mistake. Nearly all the mistakes it missed, it read as `confirmed`. So a `confirmed` claim is not a proven one.
- **It sees one claim at a time**, not the page. It can object to an exception that the page states elsewhere, so look at the page yourself before you change a claim.
- **It costs money.** A run's judge cost $0.78 on average on those two skills, and $2.00 in the dearest run of the trial, a loaded batch of another skill. These are Claude Code's own estimates, with claude-opus-5-5 at effort high. The text the judge is given is capped at twice the characters of the skill, within 25,000 and 100,000. What it looks up by itself comes on top.

The rulings are our own review, on skills whose mistakes were already listed, and with one model. A skill that nobody has checked, or another model, may give other numbers.

---

## Signatures compared by script (shadow)

Subagents judge whether the signatures a skill documents match its source, and their answers go into the score. Since 14.2 a script compares the same signatures after them. It is on trial: the judges still decide.

**What you see.** When a run's signature judges compared the batches of its plan (not in the fallback per-file scan), the test report has a **Signature Comparator (shadow)** section. It counts the documented forms the script decided: those on which the judge and the script agree, match or mismatch, and those on which only one of them says mismatch. It lists up to 10 of the second kind, each with its place in the source. The script decides plain functions in Python, TypeScript and JavaScript. It leaves the rest undecided, such as a class, a method, a component with props, a form it cannot read whole or one it did not reach in 30 seconds, and the section counts those by reason. When the script cannot run, the section says `Not run` and why, and the run goes on.

**What it does not mean.** Nothing in the section is a gap, and it changes no score, verdict, warning, hard gate or exit code. Agreement is no proof that a signature is right: the script starts from the declaration that Test Skill picked for the judge, so a wrong pick misleads both. And most signatures are right, so a script that always said match would agree nearly every time. When only one of the two says mismatch, read the declaration before you change the skill: either can be wrong.

**Where it is kept.** `forge-data/{name}/{version}/signature-shadow-{run_id}.json` holds the counts, one row for each form, and the forms where either says mismatch or the judge was unsure. The file is internal, so its format can change in any release. Nothing is sent anywhere: the file stays on your machine, and no workflow reads it.

---

## Build-time drift detection (for docs themselves)

The library version numbers in the SKF docs you're reading right now are checked against oh-my-skills. A `docs/_data/pinned.yaml` anchor file records the exact version, commit SHA, and confidence tier of every reference skill. A Node validator (`tools/validate-docs-drift.js`) runs as part of `npm run quality` and:

1. **Confirms canonical truth.** Every anchor in `pinned.yaml` is cross-checked against the actual `metadata.json` in oh-my-skills: version, commit, tier, and authority must match. SKF's own version must also be the same in its five version places: `package.json`, `package-lock.json`, `.claude-plugin/marketplace.json`, the `skf_version` in `pinned.yaml` and the `version` of the module record, `skills/bmod-skf/bmod.toml`.
2. **Scans docs for stale prose.** Every published `.md` page under `docs/` is searched for `<library> v?<x.y.z>` patterns, and any version that disagrees with `pinned.yaml` is flagged with its file and line number.

CI checks the version files and the versions the docs cite, but not the comparison with oh-my-skills, which needs a local clone. So run the whole check yourself before you merge any change to the docs or to `pinned.yaml`. It's the rule SKF applies to skills, cite the source and check it, applied to the docs that describe SKF. When the anchor file is updated to reflect a new oh-my-skills release, the prose must update too, or `npm run docs:validate-drift` fails.

Run it from the SKF repo root. By default it uses `../oh-my-skills`, a clone next to your SKF checkout, and it fails if no clone is there. It reads the `origin/main` that clone last fetched, whatever branch is checked out, so run `git fetch` in the clone first:

```bash
npm run docs:validate-drift
```

Or point it at a different local copy of oh-my-skills:

```bash
OMS=/path/to/your/oh-my-skills npm run docs:validate-drift
```

Clean output looks like this:

```
OK: the 5 version files hold x.y.z, as package.json does; 4 skills checked against /home/you/oh-my-skills at origin/main (1a2b3c4d5e6f), no drift.
```

Dirty output lists each finding. A stale version in the docs is cited by file and line, and an anchor mismatch names the skill and the value its `metadata.json` holds, so the fix is mechanical.

---

## Reference output: oh-my-skills

Every example in this page points at [**oh-my-skills**](https://github.com/armelhbobdad/oh-my-skills), the SKF reference portfolio. Four Deep-tier skills (cocoindex, cognee, Storybook v10, uitripled), each shipping its full audit trail alongside the compiled skill. Both the worked example for this page and a public record of what the pipeline gets right and where its test still falls short. If you want to see what SKF produces when you run it on real libraries, that's the answer.
