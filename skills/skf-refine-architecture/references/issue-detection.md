---
nextStepFile: 'improvements.md'
refinementRulesData: '{refinementRulesPath}'
findingStorageData: 'references/finding-storage.md'
# §3 looks the claimed exports up and §4 joins the [VS] verdicts to the inventory and the scope with it.
preservationScript: 'scripts/skf-check-preservation.py'
# §4 writes the skill terms again with it when the `verdicts` join cannot read them.
enumerateStackSkillsHelper: '{project-root}/_bmad/skf/scripts/skf-enumerate-stack-skills.py'
# The shared emitter: the halts of §3 and §4 print their envelope with it.
emitEnvelopeHelper: '{project-root}/_bmad/skf/scripts/skf-emit-result-envelope.py'
---

# Step 3: Issue Detection

## STEP GOAL:

Find contradictions between what the architecture document claims and what the generated skills reveal about actual API surfaces. Each issue takes a type and a severity tier the refinement rules define. If a VS feasibility report is available, raise its in-scope verdicts as issues, as the refinement rules map their tokens.

## Rules

- Focus only on contradictions between architecture claims and skill API reality
- Do not detect gaps (Step 02) or suggest expansions (Step 04)
- Every issue must cite both the architecture claim and the contradicting skill evidence

## MANDATORY SEQUENCE

**Halt envelope.** Every HALT in this step names its exit code, `halt_reason` and phase. When `{headless_mode}` or `{run_dir}` is no longer bound, read it from the `<!-- [RA-RUN] ... -->` block of the RA state file (`{forge_data_folder}/ra-state-{project_name}.md`). In headless mode, stage `{run_dir}/halt.json` as `{"phase": "<phase>", "reason": "<the halt message>", "halt_reason": "<halt_reason>"}`, adding `"path"` when the halt names one, read `{emitEnvelopeHelper}` from the frontmatter if it is not bound, then run:

```bash
uv run {emitEnvelopeHelper} emit-halt --workflow skf-refine-architecture --run-dir "{run_dir}" --target stderr < "{run_dir}/halt.json"
```

Display the line it prints, then stop with the halt's exit code (`references/exit-codes.md` describes the envelope). If the emitter is missing, or it exits non-zero or prints no line, display the halt message alone. An interactive HALT displays its message and emits nothing.

### 2. Extract Integration Claims from Architecture

Parse the architecture document for specific claims about how technologies interact. Read it as `{analysis_doc}`, the copy Step 01 §1b wrote with any earlier Refine Architecture pass set aside, so a claim is always the user's, never an old RA annotation. If `{run_dir}` is no longer bound, read it from the `<!-- [RA-RUN] ... -->` block of the RA state file (`{forge_data_folder}/ra-state-{project_name}.md`), as Step 01 §3c maps its keys: `{analysis_doc}` is `{run_dir}/analysis-doc.md`.

**Claim types to extract:**
- **API claims:** "Library X provides/exposes/exports {function/endpoint}"
- **Protocol claims:** "Library X communicates via {protocol}"
- **Data flow claims:** "Data flows from X to Y as {format}"
- **Integration claims:** "X and Y integrate through {mechanism}"
- **Capability claims:** "Library X handles {capability}"

For each claim, record:
- The claim's exact text as one line of `{analysis_doc}` holds it, copied character for character (Step 05 anchors the issue's callout on it), then a paraphrase if one helps
- The section where it appears
- The libraries referenced

**Stage the claimed exports.** Write `{run_dir}/claimed-names.json`, a JSON array with one `{"skill": "<skill>", "claimed": "<export>"}` pair per API claim that names an export and no skill of `{out_of_scope_skills}` (§3 sets such a claim aside): `skill` the inventory `name` of the skill the claim's library maps to, never an alias `{run_dir}/skill-terms.json` (Step 01 §2) gives it (the lookup does not know `gh` for `gh-cli`), and `claimed` the export's name, call or signature alone, as the claim writes it (`Doc::new`, `cognee.add()`). Write a method the claim calls on an object of a type it names as `Type.method`; one called on a variable whose type the claim does not name (`doc.getText()`) names no export the list can hold, so stage no pair for it. A claim that names a CLI command, subcommand or flag (`gh pr create`, `--json`) is staged only when that skill's `exports[]` in `{run_dir}/skill-inventory.json` lists commands, entries written as the commands a user types (`tessl review run`); a skill whose `exports[]` lists only its library API (`NewCmdCreate`, `parse_args`) gets no pair for it, since its list never names a command, and §3 judges the claim from the surface. Write `[]` when no claim names an export: §3 then skips its call. If `{out_of_scope_skills}` is no longer in context, read it from the `[RA-SCOPE]` block of the RA state file (`{forge_data_folder}/ra-state-{project_name}.md`).

### 3. Verify Claims Against Skill API Surfaces

**Scope routing (from Step 02 §3):** a claim that names a skill of `{out_of_scope_skills}` is not checked, since Step 02 §4 read no surface of that skill: record it, with its exact text and section, in the informational Out-of-Scope bucket (§6). If the scope sets are no longer in context, read them from the `[RA-SCOPE]` block of the RA state file (`{forge_data_folder}/ra-state-{project_name}.md`), and `{run_dir}` from its `<!-- [RA-RUN] ... -->` block when it is no longer bound (`{analysis_doc}` is `{run_dir}/analysis-doc.md`).

Check each other claim against the compact API surfaces Step 02 §4 collected, the per-skill `{skill_api_surfaces}` summaries (`{exports, protocols, data_formats, capabilities}`), and against each skill's `language` in `skill_inventory`. If the summaries are no longer in context, read them from the `<!-- [RA-SURFACES] ... -->` blocks of the RA state file (`{forge_data_folder}/ra-state-{project_name}.md`), never from the SKILL.md files. Look at what the claim says about an API and its signature, a protocol or data format, a call across languages, and the types passed between libraries. Whether a named export exists is never looked up by hand: unless §2 staged `[]`, one call looks every staged pair up in its skill's `exports[]` in `{run_dir}/skill-inventory.json` (Step 01 §2):

```bash
uv run {preservationScript} exports --inventory "{run_dir}/skill-inventory.json" --claims "{run_dir}/claimed-names.json"
```

Branch on its exit code:

- **0:** each entry of `results`, in the order of the staged pairs, gives its claim's `status`:
  - `present`: the list holds the name. Judge only the signature, protocol or types the claim states, against the `matches` it names.
  - `absent`: the list holds neither the name nor the type or module before it. The claim fails on existence.
  - `member-unlisted`: the list lacks the name but holds the type or module before it (`matches`). The list names only top-level exports, so judge existence from the surface's `exports`, never taking a missing name as proof.
  - `list-empty`: the list is empty (a stack skill, or `exports_source` `unknown`). The surface's `exports` were extracted from the files read and may be partial: judge existence from them, never taking a missing name as proof.
  - `unknown-skill`: no inventory skill has the pair's `skill` as its name or as an alias no other skill shares (skills built from one repository share its name). Write the skill's inventory `name` as `skill` in `{run_dir}/claimed-names.json`, or drop the pair when no skill covers that library, and run the command again.
- **2** with a JSON whose `error` names `{run_dir}/claimed-names.json`: stage it again as §2 says and run the command again. When the `error` names a pair whose `claimed` names no identifier, write that export by its name alone (`QueryClientProvider` for `<QueryClientProvider>`), or drop the pair when the claim names none (an operator such as `+`). One whose `error` names `{run_dir}/skill-inventory.json`: the inventory Step 01 §2 saved can no longer be read, so HALT (exit code 8, `halt_reason: "recovery-failed"`) at phase `issue-detection:exports`, naming its `error`, with `"path"` set to `{run_dir}/skill-inventory.json`. **2 with no JSON:** a malformed call: fix it and run it again.
- If `uv` cannot start the script: HALT (exit code 3, `halt_reason: "resolution-failure"`) at phase `issue-detection:exports`.

A CLI-command claim §2 did not stage (its skill's `exports[]` lists no commands) is judged as a `list-empty` claim is: from the surface's `exports` and `capabilities`, never taking a missing name as proof. A CLI skill's `exports[]` can list the code behind its commands rather than the commands, so such a claim is an issue only when the surface contradicts it.

A claim the skill evidence contradicts is an issue: type it by the Issue Classification of `{refinementRulesData}`. If `{refinementRulesPath}`, which `{refinementRulesData}` names, is no longer bound, read it from the `<!-- [RA-RUN] ... -->` block of the RA state file.

### 4. Incorporate VS Report (If Available)

If `vs_report_available` is false, skip this section: issue detection proceeds with skill data only.

**Join the verdicts to the scope.** The report's verdicts span the whole skill set, which may exceed this architecture's surface. One call reads its verdict rows (`pairVerdicts`) again through the shared feasibility-report reader and joins them to the skill names and aliases in `{run_dir}/skill-terms.json` (Step 01 §2), the scope Step 02 §3 settled and the VS Report Integration table of `{refinementRulesData}`:

```bash
uv run {preservationScript} verdicts --report "{vs_report_path}" --generated-at "{vs_generated_at}" --skills "{run_dir}/skill-terms.json" --in-scope='{in_scope_names}' --rules "{refinementRulesData}"
```

`{vs_report_path}` and `{vs_generated_at}` are the `path` and `generatedAt` of `{vs_report}` (an empty string when `generatedAt` is null), and `{in_scope_names}` every name in `{in_scope_skills}`, comma-separated (keep its single quotes, each `'` in it written `'\''`). If they are no longer in context, read them from the `[RA-VS]` and `[RA-SCOPE]` blocks of the RA state file (`{forge_data_folder}/ra-state-{project_name}.md`), and `{run_dir}` and `{refinementRulesPath}` from its `<!-- [RA-RUN] ... -->` block when they are no longer bound. Branch on its exit code:

- **0:** each `in_scope` row (both libraries in-scope skills, in report order) whose `raises` names a tier is an issue of that tier; one whose `raises` is null raises none. The token alone decides, never phrases in the rationale text. Record every `out_of_scope` row, with its `reason`, under the informational Out-of-Scope bucket instead of promoting it to an issue for this architecture.
- **1** (`status: "stale"`): the report this run started from is gone ([VS] rewrote it during this run, or it cannot be read again), or the refinement rules no longer pass step 1's check: HALT (exit code 8, `halt_reason: "recovery-failed"`) at phase `issue-detection:vs-report`, naming the `detail` of each of its `problems`, with `"path"` set to `{vs_report_path}`.
- **2** with a JSON (`error` names the file it could not read): write `{run_dir}/skill-terms.json` again from the saved inventory with the enumerate helper (`{enumerateStackSkillsHelper}`, SKF's `skf-enumerate-stack-skills.py` helper under the module root), as Step 01 §2 did, then run the `verdicts` command again:

  ```bash
  uv run {enumerateStackSkillsHelper} terms --inventory "{run_dir}/skill-inventory.json" -o "{run_dir}/skill-terms.json"
  ```

  If the helper is missing, `uv` cannot start it, or this command exits non-zero, HALT (exit code 3, `halt_reason: "resolution-failure"`) at phase `issue-detection:vs-report`, naming its first stderr line, or with the helper missing: `skf-enumerate-stack-skills.py` is not installed. Ask the bmad skill to run `bmad setup skf` from the project root, then re-run Refine Architecture. **2 with no JSON:** a malformed call: fix it and run it again.
- **3**, or `uv` cannot start the script: HALT (exit code 3, `halt_reason: "resolution-failure"`) at phase `issue-detection:vs-report`, naming its `error` (the shared feasibility-report reader is not installed).

**For each VS-sourced issue, include dual citations:**
- Evidence from the skill content
- Verdict and rationale from the VS report

### 5. Document Each Issue

For each detected issue, cite it in this format:

```
**[ISSUE]**: {description}

Architecture states: "{the claim's exact text from §2}" (Section: {section_name})
Skill reality: {skill_name} exports: `{actual_api}`; {explanation of contradiction}
{IF VS report}: VS verdict: {verdict} for {pair}: {VS rationale}

Suggestion: {specific correction with API evidence}
```

**Severity:** give each issue one tier of the Issue Severity table of `{refinementRulesData}`; a VS-sourced issue takes the tier its verdict's row raises.

### 6. Report Issues & Store Findings

Report the in-scope issue count with its count per severity tier, then list each issue as a row of **# / Libraries / Issue Type / Severity / Summary** followed by its full §5 citation. One signal is not inferable from the counts and must survive regardless of format:

- **Out-of-scope claims and VS verdicts were set aside (from §3 and §4):** list them separately for awareness only (they were not checked or counted as issues) and note that re-running with `--scope-skills` pulls any that belong into scope.

Store the **in-scope** issue findings under a `<!-- [RA-ISSUES] ... -->` block (their citations carry the architecture claim, skill evidence, VS verdict, severity and suggestion) and the out-of-scope claims and VS verdicts under the shared `<!-- [RA-OUT-OF-SCOPE] ... -->` marker, as `{findingStorageData}` says (an issue that matches one a review dropped goes under `[RA-DISMISSED]` instead).

### 7. Auto-Proceed to Next Step

Load, read the full file and then execute `{nextStepFile}`.

