---
nextStepFile: 'ecosystem-check.md'
packageResolverHelper: '{project-root}/_bmad/skf/scripts/skf-resolve-package.py'
githubProbeHelper: '{project-root}/_bmad/skf/scripts/skf-github-probe.py'
detectLanguageHelper: '{project-root}/_bmad/skf/scripts/skf-detect-language.py'
skillsModuleHelper: '{project-root}/_bmad/skf/scripts/skf-skills-module.py'
---

# Step 1: Resolve Target

## STEP GOAL:

To accept a GitHub URL or package name from the user, resolve it to a GitHub repository, detect the primary language, and prepare state for source extraction.

## Rules

- Focus only on resolving the target to a GitHub repository; do not begin extraction or compilation
- If resolution fails, hard halt with actionable guidance
- A HARD HALT stages the payload its site gives as `{run_dir}/halt.json` and runs `uv run {emitEnvelopeHelper} emit-halt --workflow skf-quick-skill --run-dir "{run_dir}" --target stderr < "{run_dir}/halt.json"`, unless its site names its own command, and a headless gate stages the decision its site gives as `{run_dir}/decision.json` and runs `uv run {emitEnvelopeHelper} record --workflow skf-quick-skill --run-dir "{run_dir}" --decision < "{run_dir}/decision.json"`. A HARD HALT prints, after its envelope, this step's `halt` event when `{headless_mode}` is true. Under `--batch` it ends only this target: then return to `references/batch-mode.md` §3, even when the halt reads as the end of the run (`references/halt-contract.md`).
- Bind each `{<stem>}` or `{<stem>Helper}` this step runs ← `helpers.<stem>` in the `helpers.json` SKILL.md On Activation step 1 wrote: in `{run_dir}`, or under `--batch` in the batch folder that holds it, the parent folder of `{run_dir}`. Take the `<stem>Helper` path above only when that file holds no `<stem>`. Each step below that resolves a helper from its frontmatter key binds it by this rule; its halt or fallback for a missing helper still applies, and fires only when neither the file nor the frontmatter key names a path that exists, as when the helper was removed after activation.

## Steps

### 1. Accept User Input

**Batch mode:** under `--batch`, `references/batch-mode.md` §2 set `target`, `language_hint` and `scope_hint` from the next pending batch line and printed its `start` event. Skip the prompt below and proceed directly to §1b with those values.

**Single-target mode** (default): when the invocation carried a target, take it, with `--language-hint` as `language_hint` and `--scope-hint` as `scope_hint` when they were passed (SKILL.md On Activation step 4), and go on to §1b without the prompt below, in either mode. Otherwise ask:

"**Quick Skill: fastest path to a skill.**

Provide a **GitHub URL**, a **package name** or its **npm, PyPI or crates.io page** and I'll resolve it to source and compile a best-effort SKILL.md.

**Target:** (GitHub URL, package name or registry page URL)

Examples: `cocoindex`, `@tanstack/react-query`, `requests==2.31.0`, `https://github.com/tursodatabase/limbo`, `cognee@0.5.0`

**Optional:**
- **Language hint:** (if the repo is multi-language)
- **Scope hint:** (specific directories to focus on)

Or type `cancel` / `exit` / `:q` / `[X]` to leave without writing anything."

Wait for user input. **Cancel branch**: if the user types `cancel`, `exit`, `:q`, `[X]`, or selects `[X] Cancel and exit`, display "Cancelled. No files were written." and HARD HALT with **exit code 6 (user-cancelled)**: stage `{"phase": "resolve-target", "halt_reason": "user-cancelled", "reason": "Cancelled. No files were written.", "skill_package": null}` as `{run_dir}/halt.json` (`references/halt-contract.md`). Cancellation here is non-destructive: no files have been written yet.

**GATE [default: use args]**: if `{headless_mode}` and a target (URL or package name) was provided as argument, use it as the target input, with the hint flags, and auto-proceed, log: "headless: using provided target". If no target was provided in headless mode, HARD HALT with **exit code 2 (input-invalid)**: "Headless mode requires a target argument." Stage `{"phase": "resolve-target", "halt_reason": "input-invalid", "reason": "Headless mode requires a target argument.", "skill_package": null}` as `{run_dir}/halt.json`.

### 1b. Parse the Target

`{packageResolver}` is `{packageResolverHelper}`, SKF's `skf-resolve-package.py` helper under the module root. If it is missing, or a call to it prints no JSON on stdout, HARD HALT with **exit code 3 (resolution-failure)**, in interactive mode too: "**The package resolver could not run.** {the call's first stderr line, or with the helper missing: SKF's package resolver (`skf-resolve-package.py`) is missing from {project-root}/_bmad/skf/scripts/, so ask the bmad skill to run `bmad setup skf` from the project root.}" Stage `{"phase": "resolve-target", "halt_reason": "resolution-failure", "reason": "The package resolver could not run.", "skill_package": null, "details": {"cause": "<package-resolver-missing, or package-resolver-error after a call that printed no JSON>"}}` as `{run_dir}/halt.json`.

Parse the target. Write it exactly as given, quotes, backticks, `$` and line breaks included, to `{run_dir}/target.txt` in UTF-8 with a file write, never `echo` or a heredoc, so no text of it reaches the shell. Then parse that file:

```bash
uv run {packageResolver} parse-target --target-file "{run_dir}/target.txt"
```

When the parser's `target_version` is not `null`, store it as `target_version` in the extraction context. A `target_version` overrides auto-detection. A `dist_tag` (an npm dist-tag such as `latest` or `canary`) pins no version: log "`{dist_tag}` pins no version; auto-detecting it". Without a `target_version`, the version is auto-detected.

### 2. Route by Kind

- **`github`**: set `resolved_url` ← `url`, `owner` ← `owner`, `repo` ← `repo` and `repo_name` ← `skill_name`, the name the skill is written under. A `/tree/<ref>/<folder>` URL also gives `ref` and `subdir`: set `source_ref` ← `ref`, and `scope_hint` ← `subdir` when no scope hint was given. Skip to §3a (Verify Target Version Tag), then §4 (Detect Language).
- **`package`** or **`registry-page`**: proceed to §3 (Registry Resolution) with `package_name`, and with `registry` when it is set.
- **`other-host`**, **`local-path`** or **`unparsed`**: quick-skill cannot resolve the input to a GitHub repository. Instead of a registry lookup that can only fail, show the redirect for its kind, then, in interactive mode, wait for new input and go back to §1b. Some of these inputs still lead to a repository on GitHub, so they get one try first, and the redirect is shown only when it gives none:

  - **A package page:** an `other-host` input written with no scheme whose `host` is `docs.rs`, `rubygems.org`, `packagist.org`, `hex.pm`, `nuget.org`, `jsr.io`, `mvnrepository.com`, `search.maven.org`, `central.sonatype.com`, `clojars.org`, `pub.dev`, `cocoapods.org`, `hackage.haskell.org`, `metacpan.org`, `cran.r-project.org` or `yarnpkg.com` (`www.` before it or not) names a package, and so does one below `lib.rs/crates/` or `deno.land/x/`. Take the input as `package_name` and run the web-search step of §3's `fallthrough` branch.
  - **A Maven coordinate:** an `unparsed` input `<group>:<artifact>`, with or without a version after it, such as `com.google.guava:guava`, that holds no `/`, `\` or `%`, does not end in `.git`, and whose `<group>` is neither an IP address nor a code host (`github.com`, `gitlab.com`, `bitbucket.org`, `codeberg.org`, `git.sr.ht` or `gitee.com`, `www.` before it or not). Take `<group>:<artifact>` as `package_name` and run the same search. When it finds no repository, §3's "Resolution failed" message follows in place of a redirect. When a version follows it, log "the version `{version}` of a Maven coordinate is not used; auto-detecting it".
  - **A Go module path:** any other `other-host` input, such as `go.uber.org/zap`. Quick Skill takes a GitHub repository for it only when the path's own host names it, so make no web search and ask that host:

    ```bash
    uv run {packageResolver} ask-module-host --target-file "{run_dir}/target.txt"
    ```

    On `status: "ok"` (exit 0), set, from the JSON, `resolved_url`, `owner` ← `repo_owner`, `repo` ← `repo_name` and `repo_name` ← `skill_name`; when its `target_version` is set, `target_version` ← it; and when `subdir`, the package's folder, is set and no scope hint was given, `scope_hint` ← `subdir`, which §4 looks up in the repository's files. When `version_query` is set, log "`{version_query}` names no release tag; auto-detecting the version". When `warning` is set, record it: write it to `{run_dir}/warning.txt` with a file write, then run `uv run {emitEnvelopeHelper} record --run-dir "{run_dir}" --warning "$(cat "{run_dir}/warning.txt")"`. Skip to §3a, then §4, as for `github`. On `status: "none"` (exit 1), show the `other-host` redirect. When its `reason` is `no-answer`, add to it: "The host of `{module_path}` gave no answer, so Quick Skill could not ask it for the repository. Try again later, or paste the GitHub URL."

  Any other `unparsed` input `<host>:<path>` whose `<host>` is a host name or an IP address, such as `gitlab.com:acme/widgets` or `git.example.com:widgets.git`, is an address: make no web search, and show the `other-host` redirect for it, with the input as `{url}` and the part before the `:` as `{host}`. An input with `refused_ref` set, or whose `<host>` is `github.com` or ends in `.github.com`, keeps the `unparsed` redirect.

  The redirects:

  - **`other-host`**: "**Quick Skill reads GitHub repositories only.** `{url}` is on `{host}`. Paste the project's GitHub URL if it has one, or clone it and run `/skf-brief-skill` on the local clone, then `/skf-create-skill`."
  - **`local-path`**: "**Quick Skill reads GitHub repositories, not local folders.** To make a skill from `{path}`, run `/skf-brief-skill` with that path, then `/skf-create-skill`. Or paste the GitHub URL of its repository."
  - **`unparsed`** with `refused_ref` set: a GitHub `/tree/` URL whose ref Quick Skill does not use: "**Quick Skill cannot use the ref `{refused_ref}` of this URL.** It holds a character Quick Skill does not pass to a shell: a quote, a backtick, a `$`, a `\` or a control character. Give the same URL with a tag, another branch or a commit SHA in its place, or the repository's URL alone for its default branch."
  - **`unparsed`** with `targets` set: the user typed several package names or GitHub URLs, such as `lodash axios zod` or `lodash, axios, zod`, and `targets` lists them. Point at batch mode:

    "**Quick Skill compiles one target per run.** Your input names {the number of `targets`} targets ({the `targets`, comma-separated}). To compile them all, put one per line in a file and run Quick Skill with `--batch <file>`: every target then runs headless, with no review gate. Or name the one target to start with."
  - **`unparsed`** otherwise: the user typed something like "I want a skill that helps with onboarding" or "build me a brainstorming workflow", or text that is no package name or URL. Redirect with a sibling-skill suggestion:

    "**This input looks like a description, not a package or URL.** Quick Skill needs a package name (e.g. `lodash`, `@vercel/og`, `requests==2.31.0`) or a GitHub URL (e.g. `https://github.com/lodash/lodash`).

    If you are describing a skill you want to **create from scratch** rather than compile from existing source:

    - Run `/skf-create-skill` with a skill brief: the full pipeline, with provenance tracking and AST-verified exports
    - Or, with BMAD v7's Toolsmith module, use `bmad-toolsmith` (Smithy, which replaces the retired BMad Builder skills) to design a skill or an agent interactively

    Otherwise, paste the package name or GitHub URL of the library you want to wrap, and quick-skill will resolve it."

**GATE [default: HALT]**: in headless mode, after the one try above when the input gets it (a Maven coordinate then gets §3's "Resolution failed" halt, not this one), emit the redirect for the kind (for `unparsed`, the one `refused_ref` or `targets` selects, or the `other-host` one for an address `<host>:<path>`) and HARD HALT with **exit code 3 (resolution-failure)**: stage `{"phase": "resolve-target", "halt_reason": "resolution-failure", "reason": "<the redirect's first sentence>", "skill_package": null, "details": {"kind": "<the kind whose redirect was shown>", "cause": "<cause>"}}` as `{run_dir}/halt.json`. `<cause>` is the `reason` `ask-module-host` gave, or for §3's `other_host` redirect `registry-entry`, and `registry-not-read` when a registry could not be read. `no-answer` and `registry-not-read` are worth a second run; `no-github-repository`, `not-a-module-path` and `registry-entry` are not. Leave `cause` out for any other input.

### 3. Registry Resolution

Run the shared resolver (resolved in §1b), which asks every deterministic registry (npm, PyPI, crates.io):

```bash
uv run {packageResolver} resolve '{package_name}' --timeout 10 [--registry {registry}] [--language='{language_hint}']
```

Pass `--registry` when §2 set `registry`, and `--language` when a language hint was given: a JavaScript, TypeScript, Python or Rust hint makes the resolver ask that language's registry alone. It prints JSON whose `status` is `ok`, `ambiguous` or `fallthrough` (exit 0, 3 or 1).

- **On `status: "ok"`**: set, from the JSON, `resolved_url`, `owner` ← `repo_owner`, `repo` ← `repo_name`, `repo_name` ← `skill_name` and `registry_used`; when `source_subdir` is set and no scope hint was given, set `scope_hint` ← `source_subdir`. When `warning` starts with `registry_not_read:`, a registry did not answer in time, so the name was taken from another one: show that line. In interactive mode §5 records it, once the target is final. In headless mode, where no other target can follow, record it here, so that a halt below carries it too: write it to `{run_dir}/warning.txt` with a file write, then run `uv run {emitEnvelopeHelper} record --run-dir "{run_dir}" --warning "$(cat "{run_dir}/warning.txt")"`. Proceed to §3a.
- **On `status: "ambiguous"`**: another registry answered for the name too, or one before `registry_used` in the chain did not answer in time, so it may belong to two projects. `resolved_url`, from `registry_used`, is the chain's pick (the first registry, in the order npm, PyPI, crates.io, that gives a GitHub repository), and `also_found_in` lists every other registry that answered. Run the ambiguous-name gate below.
- **On `status: "fallthrough"`**: no registry gave a GitHub URL. When `registry_outcomes` holds a `timeout` or an `error`, say first: "{each such registry} could not be read, and may hold a package of this name. Try again later, or paste the GitHub URL." When `other_host` is set, the package's own entry on `other_host.registry` names its repository, and it is on another host: make no web search, and show §2's `other-host` redirect with `other_host.url` as `{url}` and `other_host.host` as `{host}`. Then, as in §2, wait for new input and go back to §1b, or in headless mode run §2's GATE. Otherwise, when `halts_headless` names a registry, run the headless stop below in headless mode, and in interactive mode ask the unread-registry question below it and wait. Otherwise search the web for `"{package_name} github repository"`, spending at most 15 seconds, and read the top results for a `github.com/<owner>/<repo>` URL. Take a URL only when that repository is the package's source: its name, or the package or module name its page shows, matches `{package_name}` (`serde-rs/serde` for `docs.rs/serde`, `google/guava` for `com.google.guava:guava`). Prefer the project's own repository over a fork, a mirror or a list that links to it, and keep a `/tree/<ref>/<folder>` URL whole when the package is one folder of a larger repository. If found, take that URL as the target and go back to §1b. If web search also finds no such URL in those 15 seconds, a package page that §2 sent here gets §2's redirect for it, and in headless mode §2's GATE. For any other input, a Maven coordinate among them, HARD HALT below.

**Headless stop for a registry that was not read** (in headless mode, when `halts_headless` names a registry). It may hold this name for another project, so build none in its place: make no web search, and HARD HALT with **exit code 3 (resolution-failure)**: "**Could not read {the registries in `halts_headless`}, which may hold `{package_name}`.** {With a `resolved_url`: {registry_used} gives {resolved_url}, which may be another project.} Try again later, pass the project's GitHub URL or its registry page's URL, or name its language (`--language-hint`, or `language=` on a batch line)." When `registries_tried` holds one registry, end with "Try again later, or pass the project's GitHub URL." instead: the other ways ask that registry again. Stage `{"phase": "resolve-target", "halt_reason": "resolution-failure", "reason": "Could not read <the registries>, which may hold {package_name}.", "skill_package": null, "details": {"cause": "registry-not-read", "registries": [<halts_headless>], "other_project": "<resolved_url, or null>"}}` as `{run_dir}/halt.json`.

**Unread-registry question** (in interactive mode, when no registry gives a GitHub URL, `other_host` is not set and `halts_headless` names a registry). Under the line that names it, show this and wait: make no web search before the answer.

"Select: [R] Ask the registries again · [S] Search the web instead · [X] Cancel and exit, or paste the project's GitHub URL or its registry page's URL"

- **IF R**: run the resolver again with the same command, and go on by the `status` it gives now.
- **IF a URL**: take it as the target and go back to §1b.
- **IF S**: go on with the web search above.
- **IF X**: cancel as the ambiguous-name gate's **IF X** below does.

**Ambiguous-name gate** (on `status: "ambiguous"` only). Offer every candidate: the pick first, then each `also_found_in` entry that has a `resolved_url`, numbered on from 2. `{others}` names each entry without one: `no-github-link` knows the name but gives no GitHub repository, `error` could not be read. When the entry's `other_host` is set, say in place of the former that its project is at `{other_host.url}`, which is not on GitHub, and that a skill of that one takes `/skf-brief-skill` on a local clone. `{others}` also names each registry that `registry_outcomes` gives as `timeout`: it did not answer in time and may hold the name too.

"**`{package_name}` may name more than one project.**

1. {resolved_url}, from `{registry_used}` (the registry chain's pick)
2. {the next candidate's `resolved_url`}, from `{its registry}`

{others}

Select: [C] Continue with 1 · [2] to [n] Use that candidate · [U] Use another GitHub URL · [X] Cancel and exit"

- **IF C**: log "user accepted the `{registry_used}` resolution of `{package_name}`" and continue as on `status: "ok"`.
- **IF 2 to n**: continue as on `status: "ok"` with that candidate's entry: its `resolved_url`, `owner` ← its `repo_owner`, `repo` ← its `repo_name`, `registry_used` ← its `registry`, and `scope_hint` ← its `source_subdir` when set and no scope hint was given (`repo_name` stays the package's `skill_name`).
- **IF U**: ask for the GitHub URL of the project the user means, take it as the target and go back to §1b.
- **IF X**: display "Cancelled. No files were written." and HARD HALT with **exit code 6 (user-cancelled)**: stage `{"phase": "resolve-target", "halt_reason": "user-cancelled", "reason": "Cancelled. No files were written.", "skill_package": null}` as `{run_dir}/halt.json`.
- **GATE [default: C]**: in headless mode, when `halts_headless` names a registry, run the headless stop above. Otherwise keep the chain's pick and never halt. Record the resolver's `warning` (`also_found_in: ...`): write it to `{run_dir}/warning.txt` with a file write, then run `uv run {emitEnvelopeHelper} record --run-dir "{run_dir}" --warning "$(cat "{run_dir}/warning.txt")"`. Record the decision: stage `{"gate": "resolve-target.ambiguous-package", "default_action": "C", "taken_action": "C", "reason": "headless: kept the {registry_used} pick"}` as `{run_dir}/decision.json`. Then continue as on `status: "ok"`. To build another candidate headlessly, pass its GitHub URL or a language hint for its registry (`language=` on a batch line).

**If all methods fail, HARD HALT (exit code 3, resolution-failure):**

"**Resolution failed.** Could not resolve `{package_name}` to a GitHub repository.

Check:
- Is the package name spelled correctly?
- Is it a private package?
- Is the source hosted on a non-GitHub platform?

**Provide the GitHub URL directly to continue.**"

In interactive mode, wait for corrected input and loop back to §1b. In headless mode, stage `{"phase": "resolve-target", "halt_reason": "resolution-failure", "reason": "Resolution failed. Could not resolve {package_name} to a GitHub repository.", "skill_package": null}` as `{run_dir}/halt.json`.

### 3a. Verify Target Version Tag (when applicable)

Skip this section if `target_version` is null (auto-detect path: the version comes from the manifest read in step 3).

When the target carried a version (§1b), verify the tag exists in the resolved repo before extraction. Otherwise step 3 silently reads from the default branch while metadata records the requested version: a quiet provenance bug where the SKILL.md claims version 0.5.0 but the exports actually came from main.

`{githubProbe}` is `{githubProbeHelper}`, SKF's `skf-github-probe.py` helper under the module root. If it is missing, halt as when no probe could read the tags (below).

List the repository's tags once, looking for every form a tag gives the version: `0.5.0`, `v0.5.0`, or a monorepo package's `<name>@0.5.0`:

```bash
uv run {githubProbe} tags --repo='{owner}/{repo}' --version='{target_version}' --name='{package_name or repo_name}' --limit 5 [--want='{each of version_tags}' ...]
```

Pass one `--want` for each of the `version_tags` §2's `ask-module-host` gave, in their order: the tags of a Go module that lies in a folder, the nearest folder first, such as `service/s3/types/v1.50.0` and `service/s3/v1.50.0`, which come before the repository's own `v1.50.0`. The probe's `found` names those the repository has, and its `version_match` the repository's own; §4 checks a tag that `needs_go_mod` holds and can take another of them. When a `version_tag`, the first of them, was given and `match` is another tag, go by `version_tag_required`:

- `true`: the page names the module, so no other tag is its version. Go on as for `match` null below, but name `{version_tag}` in place of `{target_version}` in the message's first line and in the halt it stages, write "the repository has no tag `{version_tag}`" in place of "no tag of the resolved repository names it", and leave the tag in `match` out of the tags shown. When no other is left, show "(none but `{match}`, which is not this module's)".
- `false`: log "`{owner}/{repo}` has no tag `{version_tag}`; reading `{match}`" and go on with `match`.

- **`status: "ok"` with `match` set**: set `source_ref` ← `match`, which replaces a `/tree/` URL's ref. Step 3's ref-aware source reading uses this value to fetch from the tagged commit. Drop a `+incompatible` at the end of `target_version`: it is a mark of Go's, and no part of the version. Proceed to §4.
- **`status: "ok"` with `match` null**: the listing lacks the tag. Offer the tags it holds:

  "**Tag `{target_version}` not found in `{owner}/{repo}`.**

  The version was parsed from your target but no tag of the resolved repository names it. Quick-skill cannot extract from a version with no commit pointer: the result would be sourced from the default branch but labelled `{target_version}` in metadata.

  Tags near this version:
  {the probe's `nearest`, else its `tags`, one numbered line each, or "(none: the repo has no tags)"}

  Select: [1] to [n] Build from that tag · [D] Drop the version and build from {`source_ref` when set, else the default branch} · [X] Cancel and exit"

  With no tag listed, offer only [D] and [X].

  - **IF 1 to n**: set `source_ref` ← that tag, which replaces a `/tree/` URL's ref, and clear `target_version`: step 3 reads the version from the manifest at that tag. Proceed to §4.
  - **IF D**: clear `target_version` and keep `source_ref` (a `/tree/` URL's ref, else unset): step 3 reads the version from the manifest on that ref or the default branch. Proceed to §4.
  - **IF X**: display "Cancelled. No files were written." and HARD HALT with **exit code 6 (user-cancelled)**: stage `{"phase": "resolve-target", "halt_reason": "user-cancelled", "reason": "Cancelled. No files were written.", "skill_package": null}` as `{run_dir}/halt.json`.
  - **GATE [default: HALT]**: in headless mode, show the message without its Select line, then "Re-run with one of these tags, or omit the version to auto-detect from the default branch.", and HARD HALT with **exit code 3 (resolution-failure)**: stage `{"phase": "resolve-target", "halt_reason": "resolution-failure", "reason": "Tag {target_version} not found in {owner}/{repo}.", "skill_package": null, "details": {"requested_version": "{target_version}", "available_tags": [<the tags shown>]}}` as `{run_dir}/halt.json`.
- **`status: "unavailable"`, any other exit, or a missing `{githubProbe}`**: nothing could read the repository's tags, so the tag may exist. Do not report it missing. HARD HALT with **exit code 3 (resolution-failure)**: "**Could not check tag `{target_version}` in `{owner}/{repo}`.** {the probe's `message` (on stderr after another exit), or with the helper missing: SKF's GitHub probe (`skf-github-probe.py`) is missing from {project-root}/_bmad/skf/scripts/, so ask the bmad skill to run `bmad setup skf` from the project root.} Re-run once GitHub can be read, or omit the version to auto-detect from the default branch." Stage `{"phase": "resolve-target", "halt_reason": "resolution-failure", "reason": "Could not check tag {target_version} in {owner}/{repo}.", "skill_package": null, "details": {"requested_version": "{target_version}", "cause": "<the probe's cause, probe-error after another exit, or github-probe-missing>"}}` as `{run_dir}/halt.json`.

A listing no probe could read halts in interactive mode too: only a listing that lacks the tag offers the choice.

### 4. Detect Language

**List the repository's files once**, at the ref step 3 reads. `{githubProbe}` is `{githubProbeHelper}`, SKF's `skf-github-probe.py` helper under the module root (§3a may have resolved it already). Write the listing into the run folder, where the language helper below and step 3 read it, so no step lists the tree again and no path list passes through the model:

```bash
uv run {githubProbe} tree --repo='{owner}/{repo}' --ref='{source_ref or HEAD}' > "{run_dir}/tree.json"
```

The probe reads the tree through gh, and through GitHub's unauthenticated API when gh is missing or logged out, so a public repository needs no login. A `truncated` listing (GitHub cut a very large tree short) is still read.

- **`status: "unavailable"`, any other exit, or a missing `{githubProbe}`**: nothing could list the files at that ref. When `source_ref` is a key of §2's `needs_go_mod` and §3a's `version_match` is another tag, nothing shows that `source_ref` is the package's tag: log "`{source_ref}` could not be listed; reading `{version_match}`", set `source_ref` ← `version_match` and list the files again with the command above. Otherwise HARD HALT with **exit code 3 (resolution-failure)**: "**Could not list the files of `{owner}/{repo}`.** {the probe's `message` (on stderr after another exit), or with the helper missing: SKF's GitHub probe (`skf-github-probe.py`) is missing from {project-root}/_bmad/skf/scripts/, so ask the bmad skill to run `bmad setup skf` from the project root.}" Stage `{"phase": "resolve-target", "halt_reason": "resolution-failure", "reason": "Could not list the files of {owner}/{repo}.", "skill_package": null, "details": {"ref": "{source_ref or HEAD}", "cause": "<the probe's cause, probe-error after another exit, or github-probe-missing>"}}` as `{run_dir}/halt.json`.

**The tag of a folder above the package:** a repository can tag a folder that is no Go module, or one whose module does not hold the package, and such a tag is not the package's version. So while `target_version` is set and `source_ref` is a key of §2's `needs_go_mod` other than §3a's `version_match`, look in `{run_dir}/tree.json`, without printing the listing, for one of the files that key lists and for the package: a `.go` file right in `subdir`, or right in the `subdir` of one of `fallbacks`. When it holds both, and the package's folder and those between it and the tag's folder (the key without its last part) hold no `go.mod` but the ones that key lists, go on below: with another one the package is another module's. Else take the first of these that applies:

- Another tag of §3a's answer is left: the next key of `found` after `source_ref`, else `version_match`. A `truncated` listing proves nothing, so after one take `version_match` alone. Note whether this listing holds a file below one of those folders. Log "`{source_ref}` is not known to be the tag of the package's module; reading `{that tag}`", set `source_ref` ← that tag, list the files again with the command above, and do this check again.
- The listing holds a file below one of those folders: keep the tag.
- An earlier listing of this check held one: take the first tag whose listing did. Log "`{source_ref}` does not hold the package; reading `{that tag}`", set `source_ref` ← that tag, list the files again with the command above, and go on below without this check.
- Otherwise the repository has no tag for the package's version: clear `source_ref` and go on as for `match` null in §3a.

**The folder of a module path:** when `scope_hint` came from the `subdir` of `ask-module-host` (§2), look in `{run_dir}/tree.json` whether a file lies below that folder. Search the file for it, and do not print the listing. When none does, take the first of these that applies:

- One of `fallbacks` holds. Try them in their order, but first the one whose `version_tag` is `source_ref`, the tag §3a found, if any: one holds when a file lies below its `subdir`, or when its `subdir` is null, which is the repository's root. For the first that holds, set `scope_hint` ← its `subdir` (clear `scope_hint` when that is null), `repo_name` ← its `skill_name` and `fallback_module` ← its `module`, which step 3 reads. Log "`{owner}/{repo}` has no folder `{subdir}`; reading `{that entry's subdir, or / for the root}`", with "the part GitHub lists of `{owner}/{repo}`" in place of "`{owner}/{repo}`" when the listing is `truncated`.
- The listing is `truncated`: keep `scope_hint`.
- Otherwise clear `scope_hint`, set `repo_name` ← `{repo}` in kebab-case, so the skill covers the whole repository under the repository's name, and record it: write `folder_not_found: {owner}/{repo} has no folder {subdir}; read the whole repository` to `{run_dir}/warning.txt` with a file write, then run `uv run {emitEnvelopeHelper} record --run-dir "{run_dir}" --warning "$(cat "{run_dir}/warning.txt")"`.

Determine primary language:

1. **User-provided language hint** (overrides detection): set `language` to the hint and `language_resolution` to `hint`, and skip straight to §5. The disambiguation gate below does not run.

2. **Delegate the rule walk to `{detectLanguageHelper}`**, SKF's `skf-detect-language.py` helper under the module root. If it is missing, or its call below prints no JSON on stdout, HARD HALT with **exit code 3 (resolution-failure)**: "**Could not detect the language of `{repo_name}`.** {the call's first stderr line, or with the helper missing: SKF's language detector (`skf-detect-language.py`) is missing from {project-root}/_bmad/skf/scripts/, so ask the bmad skill to run `bmad setup skf` from the project root.} Re-run with `--language-hint <lang>` (a batch line's `language=`) to skip detection." Stage `{"phase": "resolve-target", "halt_reason": "resolution-failure", "reason": "Could not detect the language of {repo_name}.", "skill_package": null, "details": {"cause": "<detect-language-missing, or detect-language-error after a call that printed no JSON>"}}` as `{run_dir}/halt.json`. The helper reads the listing from the file:

   ```bash
   uv run {detectLanguageHelper} --tree-file "{run_dir}/tree.json"
   ```

   Read its `language` and `detected_languages`: `detected_languages[0]` is the helper's pick, `language`, and the list holds every other language a manifest or the source files name.

3. **Auto-pick**: set `language` to the returned `language`. If `detected_languages` is empty (the script recognized no manifest and no source extensions: `language` is `"unknown"`), the repository may still ship agent skills written in Markdown alone, which step 3 documents as a skills module. Use `{skillsModuleHelper}` (SKF's `skf-skills-module.py` helper under the module root) and ask it:

   ```bash
   uv run {skillsModuleHelper} sniff --tree-file "{run_dir}/tree.json" [--scope-hint="$(cat "{run_dir}/scope-hint.txt")"]
   ```

   Pass `--scope-hint` when `scope_hint` is set, written first to `{run_dir}/scope-hint.txt` with a file write, never `echo`, as step 3 does, so both steps classify the same folder.

   - **`skills_module` is true**: set `language` to `markdown` and `language_resolution` to `detected`, keep `detected_languages` empty, and go on to §5.
   - **Otherwise** (or no `{skillsModuleHelper}` candidate): treat it as a zero-match resolution: show the §3 resolution-failure guidance so the user can supply a language hint or a different target, and in headless mode HARD HALT with **exit code 3 (resolution-failure)**: stage `{"phase": "resolve-target", "halt_reason": "resolution-failure", "reason": "No language found in {repo_name}.", "skill_package": null}` as `{run_dir}/halt.json`.

4. **Multi-language gate** (`len(detected_languages) > 1`): the helper named more than one language (another manifest's, or the source files' language when no manifest sits at the root). Offer every detected language, the helper's pick first:

   "**`{repo_name}` has manifests for multiple languages.**

   1. **{language}** (`detected_languages[0]`, the helper's pick)
   2. {detected_languages[1]}

   {and so on, one numbered line per entry of `detected_languages`}

   Select: [C] Continue with 1 · [2] to [n] Use that language · [A] Abort"

   - **IF C**: log "user accepted multi-manifest pick: `{language}`", keep `language` and set `language_resolution: "user-confirmed"`.
   - **IF 2 to n**: set `language` to that entry of `detected_languages`, set `language_resolution: "user-confirmed"` and log "user picked `{language}` of {detected_languages}". `detected_languages` keeps its order.
   - **IF A**: HARD HALT with **exit code 3 (resolution-failure)**: "Aborted to disambiguate language. Re-run with `--language-hint <lang>`." Stage `{"phase": "resolve-target", "halt_reason": "resolution-failure", "reason": "Aborted to disambiguate language.", "skill_package": null, "details": {"detected_languages": [<detected_languages>], "auto_pick": "{language}"}}` as `{run_dir}/halt.json`.
   - **GATE [default: C]**: headless mode auto-proceeds with the helper's pick and sets `language_resolution: "auto-picked-first"`; record the decision: stage `{"gate": "resolve-target.multi-language", "default_action": "C", "taken_action": "C", "reason": "headless: kept the helper's pick", "evidence": {"detected_languages": [<detected_languages>]}}` as `{run_dir}/decision.json`. To build another of the languages headlessly, pass `--language-hint` (a batch line's `language=`).

Keep `language_resolution` and `detected_languages` (the helper's list, empty when a hint set the language) for step 6 §3's summary: `language_resolution` is `hint` when a language hint set the language, `detected` when the helper found no second manifest language (or the listing is a skills module with no code), and the gate's `user-confirmed` or `auto-picked-first` otherwise.

### 5. Confirm Resolution

"**Target resolved:**

- **Repository:** {resolved_url}
- **Name:** {repo_name}
- **Registry:** {registry_used} (omit this line when no registry resolved the target)
- **Ref:** {source_ref} (omit this line when `source_ref` is not set)
- **Language:** {language}
- **Scope:** {scope_hint or 'entire repo'}

**Proceeding to ecosystem check...**"

**In interactive mode**, when the last lookup of §3 showed a `registry_not_read:` line and it names this `{resolved_url}`, record it: write it to `{run_dir}/warning.txt` with a file write, then run `uv run {emitEnvelopeHelper} record --run-dir "{run_dir}" --warning "$(cat "{run_dir}/warning.txt")"`. A line about a target the user has replaced since is not recorded.

### 6. Proceed to Next Step

Once the target is resolved to a GitHub repository with confirmed URL, name, and detected language, load and execute {nextStepFile} for the ecosystem check; when `{headless_mode}` is true, print this step's `done` event and step 2's `start` event first (`references/halt-contract.md`).

