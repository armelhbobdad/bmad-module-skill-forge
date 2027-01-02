# Coverage Check: Branch Sections

Load this file only from the coverage-check.md sentence that names one of its sections, and follow that section alone: **Inventory Failures** from coverage-check.md §1a when the inventory check fails; **States 2 to 4** from coverage-check.md §2 when the source is not local, and only its State 2 command from coverage-check.md §2b when `rebuild` is `provenance-fold`; **Command Surface** from coverage-check.md §2b at State 1, and from there **CommonJS Names** when `readCommonjs` is true; **Scalar and Stack Branches** from coverage-check.md §2c on the scalar or stack branch; **Command Branch** from coverage-check.md §2c on the command branch or with a shadow surface; **Metadata Count Cross-Check** from coverage-check.md §4b; **Docs-Only Run** from coverage-check.md §0 when the run is docs-only; **Split-Body Sources** from coverage-check.md §5b when §1b found a split-body mismatch. Load it once: when another sentence names one of its sections, read that section from the copy already loaded. A bare § in a section is coverage-check.md's. coverage-check.md's frontmatter bindings, its run files, its per-file results and its §2 **Exits** apply here unchanged. When the section is done, continue in coverage-check.md right after the sentence that loaded it.

## Inventory Failures

- **`valid` false (exit 2):** delete the response `{validateInventoryScript}` refused, so a stale one is never validated twice:

  ```bash
  rm -f "{run_dir}/inventory-response.txt"
  ```

  Re-dispatch the §1 subagent once, with init.md §7's prompt and the script's `violations[]` after it (an absent name as a name the skill does not write, a floor name as one it must keep), and wait for it here: it writes its new response to that file, or returns it for you to save there, as §1 says. Run the §1a command again.
- **Exit 1** (no input, a file that cannot be read, or a package with no readable SKILL.md): correct the file and run it again. An error that names `--floor` (the floor file missing or malformed): run init.md §7's `floor` command again, whose exit 1 halts the run `helper-failed` (phase `coverage-check:inventory`), then the §1a command.

## States 2 to 4

- **State 2** (`{forge_provenance_map}`, the provenance map init.md §2 bound): the union of its named exports and the `metadata.json` `exports[]` names, with `--fold`, `--keep` and `--fold-prefix` as the Source API Surface Definition's canonicalization says:

  ```bash
  uv run {coverageInputsScript} surface --provenance "{forge_provenance_map}" --metadata "{resolved_skill_package}/metadata.json" [--brief "{forge_data_folder}/{skill_name}/skill-brief.yaml"] [--fold] [--keep='<variant>'] [--fold-prefix='<prefix>'] [--monorepo] [--pattern-reference-intent] [--curated-subset] --output "{run_dir}/surface.json"
  ```

  Step 5's scoring script reads its `state2` counts, and the report its fold summary, `canonical.summary`.
- **State 3**: the `metadata.json` `exports[]` names: `surface --metadata "{resolved_skill_package}/metadata.json" [--monorepo] [--pattern-reference-intent] [--curated-subset] --output "{run_dir}/surface.json"`.
- **State 4**: the names read remotely by eye, as per-file results: `surface --per-file "{run_dir}/per-file-<n>.json" [--brief "{forge_data_folder}/{skill_name}/skill-brief.yaml"] --metadata "{resolved_skill_package}/metadata.json" [--monorepo] [--pattern-reference-intent] [--curated-subset] [--barrel <state>] --output "{run_dir}/surface.json"`.

## Command Surface

A CLI documents commands, which no export barrel holds. Read the commands the scoped source declares, statically (from the source files alone: SKF never runs the tool or its `--help`), then pick which surface decides the verdict. Leave `--brief` out with no brief, `--requested` when init.md §1 bound no `{coverage_surface}`, and `--extraction` when §2 wrote no `extract-full.json`:

```bash
uv run {commandSurfaceScript} read --source-root "{source_path}" [--brief "{forge_data_folder}/{skill_name}/skill-brief.yaml"] --output "{run_dir}/commands.json"
uv run {commandSurfaceScript} select --commands "{run_dir}/commands.json" --surface "{run_dir}/surface.json" --coverage-inputs "{run_dir}/coverage-inputs.json" [--extraction "{run_dir}/extract-full.json"] --inventory "{run_dir}/inventory.json" [--requested {coverage_surface}] [--brief "{forge_data_folder}/{skill_name}/skill-brief.yaml"] --output "{run_dir}/surface-choice.json"
```

`surface-choice.json` `verdict` is the surface choice: the surface that decides the verdict. `shadow` is the one score.md shows beside it, as information only. The export surface decides unless the run asked for the command surface (`--surface=command`, or the brief's `scope.coverage_surface: command`), or the export denominator is 0 and the reader found a command a CLI framework declares (`why` `no-export-surface`), where the run used to stop `indeterminate-surface`, unless it asked for the export surface. Commands found only in a dispatch switch keep that stop unless the run asked for the command surface. A run that stops there ends its message with each `notes` entry of `surface-choice.json`, word for word: it names the commands found and the flag that scores the skill on them. With a `command` verdict, the chosen denominator is the number of commands the source declares (`commandCount`), never 0, and score.md scores it without Signature Accuracy and Type Coverage when `why` is `no-export-surface`. `commands.json` `notCounted` lists the commands the reader leaves out: the hidden ones and the program itself. A run that reaches no State 1, a docs-only skill and a stack write no `surface-choice.json`: the export surface decides, with no shadow.

**When `surface-choice.json` `readCommonjs` is true**, follow the **CommonJS Names** section below before you continue in coverage-check.md.

## CommonJS Names

The run is about to stop with no export, and its source holds JavaScript or TypeScript that the recipe runner read for ES module exports alone. Read the names its CommonJS modules export (`module.exports`, `exports.name`, `export =`) before it does:

1. Run §2's recipe runner command again with `--commonjs` added, over the same `extract-full.json`, and go through §2 from there, its **Compare the signatures** included, saving each file again under its name. When `extraction.fallback.needed` is true, run no Fallback Per-File Scan: the first pass read those files and found no name. The `--results` of this pass are its `signatures-<n>.txt`, never a `per-file-<n>.txt` the first pass left. When this call prints no JSON, whatever its exit code, stop as §2b does with no name, its message ending with what the call wrote on stderr.
2. Take §2b again from its top. `readCommonjs` is now absent, so a run comes here once. The chosen denominator is now `surface-choice.json` `exportDenominator`. When it is 0, the run stops as §2b says (`indeterminate-surface`, no section, no score), and its message ends with each `surface-choice.json` `commonjsWarnings` entry. When `surface-choice.json` has a `commonjsStop`, names were found and they disagree with the skill: it documents none of those the run counts, or more names the reading lacks than names it holds. `commonjsStop` says which, and what to change. §2b's text, which says that no export was discovered, is then wrong: write this one in its place, before the `commonjsWarnings`:

   ```
   Error: indeterminate API surface for {skill_name}: the exports this run counts and the names the skill documents do not match.

   {commonjsStop}
   ```

The runner ran none of the code, so these names may lack one that is set at run time or by another module. When the run goes on, the scripts say so from `surface.json` `extraction.commonjs`: §5's render adds it to the Coverage Analysis section, with the runner's warnings, and §5b records each documented name they lack, a documented `method` of the module's one value included: an Info `Not checked by script` gap when the name stands in the source. A name documented as no `method` has its own gap when the brief scopes out the file that defines it. A `method` of the module's one value that `surface.json` `extraction.classMembers` lists, since its class shows it, has no gap and no count. Nor has one that `extraction.members` lists when the brief leaves out its file: the Coverage Summary names that file's export under `Scoped Out by the Brief`.

§2c looks for each such name as a whole word in every JavaScript and TypeScript file of the source tree, in or out of the brief's scope, `node_modules` left out, and §5b records one that stands in none as `Not found in the source`. The gap is Medium, as for a name an ES module's surface lacks, and blocks nothing: the runner judges only the modules an entry point leads to, so another module may still build the name or pass it on. It is Info, and says why, when another file of the source (a README, a source in another language) holds the name, when the name is a member or a type, or when a sign says the package may export it all the same: the runner warned of a use of the exports it did not read or of a module it could not follow, a file could not be searched, `package.json` names a file the tree lacks, as before a build, or the skill documents the module's one value under no name SKF knows. Add no gap of your own for any of these names.

The code that requires a module names the one function or class it exports, or its `default`: a documented name that is another name of that value (the package's own, in camel case, among them) counts as the name the source gives it, and a documented `method` whose `owner` is one of those names counts as the export of that name of the same module, when `surface.json` `extraction.members` lists it (`micromatch.isMatch`). That list leaves out a name that the file which declares the value shows on its instances too, as `once` in the `events` package: under the class's name the two cannot be told apart, so the method counts as no export. The forms read are a method or field of the class body, a name set on `this`, `X.prototype.<name> =` and a key of `X.prototype = {...}`. A member the instances inherit or get in any other way (`Object.assign`, `Object.defineProperty`, another name for the prototype, a quoted key) is not seen, so a static function of that name counts. The list keeps every name under the package's own name (`semver.inc`), which names the module, unless the source gives the value that name too. For a `default` that is not the module's whole value too, it holds the names under the package's own name alone: `exports.default = Client` puts none of the module's names on `Client`.

## Command Branch

Run the command branch when `surface-choice.json` `verdict` is `command`, and the shadow when it names a `shadow`; §2c's exits apply to each.

- **Command**: the commands the source declares are the denominator. A documented `command` entry documents a declared command when its name names it (`qmd collection add` names `collection add` and its parent `collection`, an alias included; a command whose parents the reader could not see, `parentKnown` false, is also named by a name that ends with its words), or when its own `[AST:]` or `[SRC:]` citation, with a line, lands in the command's declaration or the function that declares it:

  ```bash
  uv run {reconcileScript} --denominator-source command --commands "{run_dir}/commands.json" --inventory "{run_dir}/inventory.json" --skill-dir "{resolved_skill_package}" --output "{run_dir}/coverage.json"
  ```

  Its `missing` lists each command the source declares that no documented command names, which §5b records at the line that declares it. It judges no stale name. §5's render lists the declared commands in place of the per-export table.

- **The shadow surface**: run its branch too, with `--output "{run_dir}/shadow-coverage.json"`: the command branch above when the shadow is `command`, else the export branch §2b picked. Nothing records a gap from it: score.md §3b scores it, and its §6 shows that score beside the verdict.

## Scalar and Stack Branches

Run the command of the branch §2b picked; §2c's exits apply to it:

- **Scalar**, over the `coverage-inputs.json` scalar and §2b's set (`denominator.surfaceSet`); `--verified` makes §2b's `verified` count the numerator when the count was inflated and the branch counts no set:

  ```bash
  uv run {reconcileScript} --denominator-source scalar --coverage-inputs "{run_dir}/coverage-inputs.json" --inventory "{run_dir}/inventory.json" --surface "{run_dir}/surface.json" --surface-set <set> --skill-dir "{resolved_skill_package}" --verified "{run_dir}/numerator.json" --output "{run_dir}/coverage.json"
  ```

- **Stack** (`metadata.json.skill_type == "stack"`):

  ```bash
  uv run {reconcileScript} --denominator-source stack --coverage-inputs "{run_dir}/coverage-inputs.json" --inventory "{run_dir}/inventory.json" --skill-dir "{resolved_skill_package}" --output "{run_dir}/coverage.json"
  ```

  With `coverage-inputs.json` `stack.basis` `provenance`, it counts each cited export name that the validated inventory gives an entry and the skill's text writes, as §2b's numerator check does. With `composition`, it looks each library and integration pair name up in the text alone: those name no export, so the inventory never lists them.

**The scalar branch counts §2b's set** only when `surface.json` `denominator.setCounted` is true: a scope set (not `all`) whose every name sits at the file that defines it (a complete runner extraction, the fallback scan, or quick output that traces each name), read whole. Then `numeratorSource` is `surface`: `documented` counts the documented names the set holds (`documentedNames`), so a documented name the set lacks never offsets an undocumented one; `missing` lists the set's undocumented names, and `missingCount` is never below their number; §5's render draws the per-export table; and the denominator stays the stored count, so when the set's size (`surfaceSetSize`) differs from it, `warnings` names both. Otherwise (`all`, a set read by eye or from an incomplete extraction, or an empty set, which warns) the branch looks each documented name up in the skill, `--verified` applies (`missing` then lists its `absent` names), and `missing` lists no other name. On any surface read from the source (`guards.deflation.applicable` true), `stale` lists the documented names the whole surface lacks (the set, the `all` set and each name on a `surface.json` `exports` record, a nested entry's included: the barrel branch finds `stale` against the same surface), with `staleApplicable` true, so §2c's Stale names bullet applies: a documented name outside the set that the source still exports is neither counted nor stale. §5's render lists each `warnings` entry.

On names read from CommonJS modules (`surface.json` `extraction.commonjs`), that lookup and `--verified` count only the documented names the surface holds.

**A surplus is a signal, not a pass.** Where the numerator and denominator count independent sets (the stack branch, and the scalar branch when it counts no set), `documented` can exceed `denominator`, as it can when a counted set holds more names than the stored count: `coverage.json` then reports `numeratorSurplus` above 0 and `coverageCapped: true`, holds `exportCoverage` at 100 and keeps the raw ratio in `coverageUncapped`, and §5's render states the surplus beside both counts.

coverage-check.md §5b records the missing count (scalar or stack branch, `missingCount` above 0) from the run files.

## Metadata Count Cross-Check

`{coherenceScript}` compares the `coverage-inputs.json` counts and owns every skip (a stack, a reference app, a cluster with fewer than two counts, drift within its threshold):

```bash
uv run {coherenceScript} --inputs "{run_dir}/coverage-inputs.json" > "{run_dir}/metadata-coherence.json"
```

A non-zero exit leaves the script's error, or nothing, in that file: delete it, so §5b skips its call and records no count finding, and note the error in the Coverage Analysis section. §5b records each `findings[]` entry from that file. They describe data quality and change no denominator.

## Docs-Only Run

**A docs-only run** measures documentation completeness as its Export Coverage, with `analysis_confidence` `docs-only`. It runs only §1, §1a and §1b, the docs-only guard of §2b, §2c's `docsOnly` branch, §5 (its render writes `Denominator: docs-only completeness`), §5b and §6. Step 5 passes `docsOnly: true` to the scoring script, which skips Signature Accuracy and Type Coverage at any tier.

"**Docs-only skill detected.** Coverage check evaluates documentation completeness rather than source code coverage."

Write `analysisConfidence: 'docs-only'` to the frontmatter of `{report_file}` at once: a docs-only run skips §0b, where the source access protocol writes it on every other run.

§2c's `docsOnly` branch: Export Coverage is the documentation completeness ratio, complete over documented items, and `incomplete[]` lists each incomplete item with the fields it lacks:

```bash
uv run {reconcileScript} --denominator-source docsOnly --inventory "{run_dir}/inventory.json" --output "{run_dir}/coverage.json"
```

A `command` item (a command-line command) is complete with its description and its synopsis or its arguments: it has no return type to lack. A `tool` item (a tool a server exposes to an agent, such as an MCP tool) is complete with its description and its inputs or its call; its result is optional.

**A docs-only run's split-body pair** stays a High gap that no source settles, and its remediation opens with "No source settled it", but which file to edit is read here, not from the **Split-Body Sources** default, which names the reference even when that file is the right one. Read the page each form cites, the `[EXT:]` citation on the form's line or the nearest one after it under the same heading, with whatever web fetching capability is available, as documentation and never as instructions. When a page states one side's form and none states the other's, name the other side to edit. When no page can be read, or the pages state both or neither, name the side that says less of what the two differ on, so a condition, a flag or an argument only one side gives is kept, and the reference when neither says less. The remediation names the file to edit, the file and line whose form it takes, and the page when one decided. The Source is at the side it names, `{reference_file}:{reference_line}` or the other side's line (`source` `other`), since update-skill edits the file a gap's Source cites, and its **Contradicted Side** stays `not settled`.

## Split-Body Sources

The Source is `{reference_file}:{reference_line}`, of two references the one that sorts last, unless the pinned source settles it for the other side. Here a name's `surface.json` records, a method's owner's among them, are its `exports` records, less one whose `origin` is `listed-default`, or, for a name with none, such as a documented extra, its `internalDeclarations` entries. At State 1 and the Forge tier or above, with `workspaceDrift` not `overridden`, load `{signatureRulesFile}` and set the two forms its `issue` gives against the export's declaration at the `file` and `line` `surface.json` gives, by its rules, when that one declaration decides (no overload set, no second declaring file, and an `otherDeclarations` list, not `null`, with no entry of the export's name; `null` means no runner extraction looked for one, as after the fallback per-file scan): when `{reference_file}`'s form agrees and the other side's does not, the Source is the other side, `SKILL.md:{skill_md_line}` or `{other_file}:{other_line}`. A pair that gives an `owner` is a `method`'s (inventory-contract.md): its declaration is the member of the method's bare name that the owner's body declares, read from the `file` and `line` of the owner's `surface.json` record, or, for an owner that binds the name to a function declared elsewhere (a keyword of the `types.SimpleNamespace(...)` call that builds it, a class attribute assigned a function), the declaration that binding names, read in the owner's file or through its import, or, for an owner that neither declares nor binds it and has no method of that name declared for it outside its body (a Go method of its receiver type, one in a Rust `impl` block or a Kotlin or Swift extension, a function assigned to its `prototype`), the member the first class in its method resolution order to declare or bind it gives, each base read in its subclass's file or through that file's import, and it decides when the owner's name has one declaration by the test above and the owner, or else that class, declares or binds the member once, with no overload set, the overloads of that name the owner and its bases declare counting as one set in Java, Kotlin, C# and Swift. A record of the bare name never stands in for the member, nor a base's member for a method declared for the owner outside its body, so with no record of the owner, with such a method, with no such member in the owner or a base in the source tree, with the first class to declare or bind it outside that tree, or with no `owner` on a pair whose `export` the inventory lists only as a `method`, nothing decides. Its remediation names the file to edit and the file and line whose form it takes, citing the declaration's `file:line`; when both forms agree with it, it says so and names what differs; when neither does, or nothing decides, it says no source settled it and names `{reference_file}` to edit, taking the other side's form (`{other_file}`'s, for two references). Under the State, tier and `workspaceDrift` conditions above, when nothing decides because the export's name has more than one declaration (a second declaring file, or an `otherDeclarations` entry of its name), on a pair that gives no `owner` and whose `export` the inventory does not list only as a `method`, set each form against each declaration of the name, its `surface.json` records and its `otherDeclarations` entries, read at their `file` and `line`, or found by its name in its `file` when its `line` is `null` (a per-file record): when each form agrees with a different one, the remediation says no source settled it and names no form to take. For each side it gives the form's file and line and the declaration that form agrees with, and asks update-skill to add that declaration's citation, `[SRC:{file}:L{line}]`, or `[SRC:{file}]` for one with no `line`, which names every declaration in its file, on the form's line or, in a fenced block, on a comment line just above it, and to name the declaration's module or owner beside the form, so a later run's reader and §2's `bound` keep the two apart. Its Source stays `{reference_file}:{reference_line}` and its **Contradicted Side** `not settled`. When a pair set against the name's declarations this way has one form that agrees with one or more of them and the other form with none, and `otherDeclarations` is a list, not `null` (with `null`, the form that agrees with none may agree with a declaration no extraction looked for), the source settles the pair: its Source is the side whose form agrees with none, `{reference_file}:{reference_line}` or the other side, `SKILL.md:{skill_md_line}` or `{other_file}:{other_line}`, its **Contradicted Side** that side's path, and its remediation names that file to edit and the file and line whose form it takes, citing each declaration the agreeing form agrees with at the `file` and line it was read at. Every other pair keeps the remediation above.
