---
nextStepFile: 'analyze-target.md'
ratifyFile: 'references/gather-intent-ratify.md'
resolvePackageHelper: '{project-root}/_bmad/skf/scripts/skf-resolve-package.py'
validateBriefInputsHelper: '{project-root}/_bmad/skf/scripts/skf-validate-brief-inputs.py'
checkUrlsHelper: '{project-root}/_bmad/skf/scripts/skf-check-urls.py'
composeDescriptionHelper: '{project-root}/_bmad/skf/scripts/skf-compose-description.py'
---

# Step 1 (Headless): Input Gate

Step 0 §1b loads this file when `{headless_mode}` is true outside `[auto]` mode, in place of step 1's interactive §2 to §8. The arguments are merged and validated here, before any section uses them, and every later value the run takes from an argument comes from the validated `normalized` object.

## Arguments

`{validateBriefInputsHelper}` enforces this table.

| Argument | Required | Default | Notes |
|----------|----------|---------|-------|
| `target_repo` | yes¹ | none | HALT (exit 2, `halt_reason: "input-missing"`) if absent. HALT (exit 3, `halt_reason: "target-inaccessible"`) if §4 reads it as a repository on another host than github.com. ¹Not required when `from_brief` is supplied: the ratify route takes the target from the brief and ignores `target_repo` (with a warning) if also passed |
| `skill_name` | yes¹ | none | HALT (exit 2, `halt_reason: "input-missing"`) if absent; HALT (exit 2, `halt_reason: "input-invalid"`) if not kebab-case. ¹Not required when `from_brief` is supplied: the ratify route takes the name from the brief and ignores `skill_name` (with a warning) if also passed |
| `from_brief` | no | none | Path to a pre-authored `skill-brief.yaml` (a file, or a folder holding one) to **ratify** instead of deriving a brief (§3): schema-validate it, skip steps 2 and 3, write through the canonical writer to `{forge_data_folder}/{name}/skill-brief.yaml` (no `force` needed when the brief already lives at that path; otherwise `force` applies as on the derive route). `target_repo` and `skill_name` become optional and are ignored if also passed. HALT (exit 2, `halt_reason: "input-missing"`) if the value is empty or the path does not exist; HALT (exit 2, `halt_reason: "input-invalid"`) if the brief fails schema validation |
| `source_type` | no | `source` | If `docs-only`, `doc_urls` becomes required |
| `doc_urls` | conditional | none | Required when `source_type=docs-only` (HALT exit 2, `halt_reason: "input-missing"` if empty). A JSON list of URLs or `{url, label}` objects, or one string of comma-separated entries, as **A `doc_urls` string** below the table says |
| `source_authority` | no | detected | `official` / `community` / `internal`. When absent and `target_repo` is a GitHub URL, §4 compares the `gh api user` login with the URL owner: a match is `official`, anything else `community`. A local path, or a failed `gh api user`, is `community`. Forced to `community` when `source_type=docs-only` |
| `target_version` | no | none | Auto-detected in step 2 if absent. Full X.Y.Z semver required (HALT exit 2, `halt_reason: "input-invalid"` on partial forms like `1`, `1.2`, `v2`) |
| `scope_hint` | no | none | Free-text scope steering, classified with `intent` into the scope-type signals at step 3 §2c |
| `language_hint` | no | none | Overrides language detection, consumed at step 2 §3: the detector still runs for the informational Detected-language line, but the hint becomes the confirmed language and the step 3 §4 low-confidence override does not fire |
| `scope_type` | no | heuristic | `full-library` / `specific-modules` / `public-api` / `component-library` / `reference-app` / `docs-only`. When absent and `source_type=source`, step 3 §2c recommends one from the `intent` and `scope_hint` arguments and step 2's analysis; `source_type=docs-only` always short-circuits to `docs-only` |
| `include` | no | the scope type's default | Comma-separated globs, used by step 3 §3 as given, which warns about each one that matches no file of the source. When absent, step 3 §3 takes the scope type's headless default and names it in the envelope's `warnings`; a `scope_type=reference-app` argument halts here instead (§2), and a `reference-app` type the recommender picked, or a `specific-modules` `scope_type` argument whose `intent` and `scope_hint` name no module, halts at step 3 §3, each with `input-missing` (exit 2) |
| `exclude` | no | see Notes | Comma-separated globs. With an `include`, step 3 §3 uses them as given; without one, it adds them to the exclusions of the scope type's headless default and names them in its `warn:` line. When absent: none beside a given `include`, else the default's exclusions |
| `scripts_intent` | no | `detect` | `detect` / `none` / free-text |
| `assets_intent` | no | `detect` | `detect` / `none` / free-text |
| `intent` | no | none | Free text the description is composed from (§5) |
| `force` | no | none | Overwrite an existing brief without prompting (consumed in step 5 §2b) |
| `preset` | no | none | Name of a preset YAML file at `{sidecar_path}/brief-presets/{preset}.yaml`, merged as defaults by §1: explicit arguments override preset values. Useful for repeated patterns (e.g. briefing 5 SaaS API SDKs with the same `source_authority`/`scope_type`/`scripts_intent`). The preset file is YAML holding any subset of the arguments above; unknown fields are ignored with a warning |

**A `doc_urls` string** is split on commas into entries, each a URL with an optional label after a vertical bar, such as `https://a.dev/docs,https://a.dev/api|API reference`. The validator turns it into the list of `{url, label}` objects in `normalized` (no `label` key for an entry without one), which every later step reads. A piece that holds no vertical bar and does not start with a URL scheme, right after an entry with no label, is that entry's label, as in `https://a.dev/docs,Docs`, the `url,label` form Skill Forge 13.0 documented, and such pieces right after it join that label as written (`https://a.dev/docs,Docs, v2` gives the label `Docs, v2`); the validator warns that it read it so, naming the form to write instead. A URL that holds a comma, given in this string form, is read the same way, as a URL and a label with that warning, so it needs the list form, such as `["https://a.dev/search?tags=a,b"]`; so does a label after a vertical bar that holds a comma, such as `[{"url": "https://a.dev/docs", "label": "Docs, v2"}]`. Any other entry that is not an http(s) URL halts with `input-invalid` (exit 2); on the ratify route (`from_brief`), which reads `doc_urls` from the brief, it is a warning instead. A URL that holds a vertical bar is written with `%7C` in its place, or passed in the list form: the first bar of an entry starts its label.

## Sequence

**GATE [default: use args]**: consume the arguments in the order below and auto-proceed; nothing here prompts.

### 1. Preset Merge

Skip this merge when a `from_brief` argument is present: a preset seeds a derived brief and means nothing on the ratify route. Otherwise, when the arguments hold a `preset`, load `{sidecar_path}/brief-presets/{preset}.yaml` and merge its keys as defaults, an explicit argument winning key by key. When the file does not exist, log `"warn: preset '{name}' not found at {path}; proceeding without preset"`, write it to `{run_dir}/warning.txt` with a file write, never `echo`, then run `uv run {emitEnvelopeHelper} record --run-dir "{run_dir}" --warning "$(cat "{run_dir}/warning.txt")"`, and continue. An unknown field the preset holds passes through: the validator warns about it in §2. Drop the `preset` key itself before validation: it is not a brief field.

### 2. Validate the Arguments

`{validateBriefInputsHelper}` is SKF's `skf-validate-brief-inputs.py` helper under the module root; HALT if it is missing. Stage the merged arguments as one JSON object in the run folder, then run the helper on the file:

```bash
cat > "{run_dir}/headless-args.json" <<'SKF_JSON'
<the merged headless arguments, as one JSON object>
SKF_JSON
uv run {validateBriefInputsHelper} < "{run_dir}/headless-args.json" > "{run_dir}/inputs-validation.json"
```

It writes `{valid, errors[], warnings[], normalized, halt_reason}` to `{run_dir}/inputs-validation.json`:

- **`valid: false`**: emit the halt envelope first, `uv run {emitEnvelopeHelper} emit-halt --workflow skf-brief-skill --run-dir "{run_dir}" --target stderr --halt-reason <halt_reason>` with the script's `halt_reason` (`input-missing` for an absent required argument, docs-only without `doc_urls`, or a `reference-app` `scope_type` without `include`; `input-invalid` for an enum violation, malformed semver, a `skill_name` that is not kebab-case or a `doc_urls` entry that is not an http(s) URL), surface `errors[]` to the operator log, then HALT (exit code 2).
- **`valid: true`**: `normalized`, the arguments with the table's defaults applied, is the source of truth for the rest of the run. Log each `warnings[]` entry and record them all: `uv run {emitEnvelopeHelper} record --run-dir "{run_dir}" --warnings-file "{run_dir}/inputs-validation.json"`.

On `valid: true` with no `normalized.from_brief`, the skill name is resolved: rewrite the halt state with it, so a later halt names the skill (a ratify run writes its own once §3 has read the brief):

```bash
cat > "{run_dir}/halt-state.json" <<'SKF_JSON'
{"interactive": false, "mode": null, "skill_name": "<normalized.skill_name>"}
SKF_JSON
```

### 3. Ratify Route (`from_brief`)

When `normalized.from_brief` is set, this run ratifies a pre-authored brief instead of deriving one: load, read entirely, and execute `{ratifyFile}` with that path. It validates the brief and hands the run to step 4, so nothing below runs.

### 4. Target and Source Authority

**The target.** When `source_type` is `source` (no `docs-only`), write `target_repo` to `{run_dir}/target.txt` with a file write, never `echo`, and read it by the rules of the interactive prompt, with `{resolvePackageHelper}` (SKF's `skf-resolve-package.py` helper under the module root):

```bash
uv run {resolvePackageHelper} parse-target --local-first --target-file "{run_dir}/target.txt"
```

- `github`: bind `{github_repo}` ← its `owner` and `repo` joined with a `/`, the one value every GitHub command of this run takes.
- `other-host`: Brief Skill cannot read the repository. Emit the halt envelope first, `uv run {emitEnvelopeHelper} emit-halt --workflow skf-brief-skill --run-dir "{run_dir}" --target stderr --halt-reason target-inaccessible`, then HALT (exit code 3): "**Error:** Brief Skill reads GitHub repositories and local folders. `{url}` is on `{host}`: clone it and pass the folder as `target_repo`, or pass its GitHub URL if it has one."
- Any other `kind`, a missing helper, or no JSON: leave `{github_repo}` null and go on. Step 2 reads the target as a local path.

When `normalized.source_authority` is absent, `source_type` is `source`, `{github_repo}` is set and `target_repo` starts with `https://github.com/`, probe the operator's login:

```bash
gh api --hostname github.com user --jq .login
```

Compare it with the owner in `{github_repo}`, both lower-cased (GitHub owners match case-insensitively, but the API keeps the case): a match sets `source_authority: "official"`, another login `community`. When the call fails (`gh` missing or not logged in, no network), set `community`, log `"warn: source-authority detection skipped: gh api user failed"` and record it: `uv run {emitEnvelopeHelper} record --run-dir "{run_dir}" --warning "warn: source-authority detection skipped: gh api user failed"`. In every other case `source_authority` is the value given, else `community`.

### 5. Derive the Brief Fields

From `normalized`, before step 2 runs:

- **Version:** a `target_version` sets `version` too; without one, step 2 detects the version.
- **Doc URLs:** check every `doc_urls` entry with the one call below. A URL that is `ok` passes silently. Keep any other, log `"warn: could not reach {url} ({status or error})"`, with `{status or error}` from its entry, and write it to `{run_dir}/warning.txt` with a file write, never `echo`, then run `uv run {emitEnvelopeHelper} record --run-dir "{run_dir}" --warning "$(cat "{run_dir}/warning.txt")"`: the failure shows now instead of in skf-create-skill. Record the failures one at a time, each record before the next write, since they share that file.
- **Name collision:** when `{forge_data_folder}/{skill_name}/skill-brief.yaml` exists, log `"warn: skill name '{skill_name}' collides with existing brief at {path}"`, write it to `{run_dir}/warning.txt` with a file write, never `echo`, then run `uv run {emitEnvelopeHelper} record --run-dir "{run_dir}" --warning "$(cat "{run_dir}/warning.txt")"`, and proceed: step 5 §2b halts with `overwrite-cancelled` unless `force` was supplied.
- **Description:** compose 1-3 sentences that say what the skill is and contain a literal `Use when` clause, in the spirit of `{descriptionVoiceExamplesPath}` (load it), from the first seed available, then check it (**Check the description** below):
  1. `intent`.
  2. The repository's own description, when `target_repo` starts with `https://github.com/`, in a `docs-only` run too. Read the target for this seed alone, with the file write and the command of §4's **The target**: when its `kind` is `github`, bind `{described_repo}` ← its `owner` and `repo` joined with a `/` and run `gh api --hostname github.com 'repos/{described_repo}' --jq .description` (5-second timeout). When it is not empty, log `"info: description seeded from GitHub repo description"`. For any other `kind`, a missing helper or no JSON, go on to 3: this seed never halts. A `docs-only` run leaves `{github_repo}` null, because step 2 goes by it.
  3. None (a local path, an empty description, a failed call): the description is the one `{composeDescriptionHelper}` (SKF's `skf-compose-description.py` helper under the module root) prints, used as written. Pass `--root` only when `target_repo` is a local path, and `--language` only when `language_hint` was given:

     ```bash
     uv run {composeDescriptionHelper} compose --skill-name "{skill_name}" --target "{target_repo}" --root "{target_repo}" --language "{language_hint}"
     ```

     It seeds from the description the target's own root manifest gives its package (package.json, pyproject.toml, Cargo.toml and the other manifests SKF reads a version from: the manifest of `language_hint`, else the one root manifest that gives a description, never one that marks itself private or unpublished, nor a template's placeholder), then from the README tagline (the first sentence after its title), then from any other root manifest, and adds `Use when working with {skill_name}.`; with neither, or for a URL, its `description` is `"The {skill_name} skill, from {target_repo}. Use when working with code or content from {target_repo}."`. None of these is the user's words, so log a warning whatever the `seed`: `"warn: description synthesized without intent or repo description: seeded from {seed_source}."` when it is `manifest` or `readme`, and `"warn: description synthesized without intent or repo description: narrow registry text."` when it is `fallback` or the helper is missing (write that sentence yourself then). Write the warning to `{run_dir}/warning.txt` with a file write, never `echo`, then run `uv run {emitEnvelopeHelper} record --run-dir "{run_dir}" --warning "$(cat "{run_dir}/warning.txt")"`.

Use `{checkUrlsHelper}` (SKF's `skf-check-urls.py` helper under the module root): write the `doc_urls` URLs, one per line and without their labels, to `{run_dir}/urls.txt` with a file write, never `echo` or a heredoc, then run:

```bash
uv run {checkUrlsHelper} --timeout 5 --urls-file "{run_dir}/urls.txt"
```

It prints `[{url, ok, status, error}]` in input order: each URL is asked with HEAD, redirects followed, and again with GET when the server answers 403, 405 or 501. When `{checkUrlsHelper}` is missing, skip the check and say so: never type a URL into a command in its place.

**Check the description**, whichever seed gave it, with `{composeDescriptionHelper}`, which counts its length in UTF-16 units as SKF Skill Check does. Stage it as JSON in a file, so no quote, backtick or `$` in it passes through the shell:

```bash
cat > "{run_dir}/description.json" <<'SKF_JSON'
{"description": "<the description>"}
SKF_JSON
uv run {composeDescriptionHelper} check --json-file "{run_dir}/description.json"
```

A description that passes the first check is kept as it is. When `ok` is false, correct the description once as each `problems[]` message says, stage it and check it again. When a problem is left, keep the description, log `"warn: description check: <the problem codes>"`, write it to `{run_dir}/warning.txt` with a file write, never `echo`, then run `uv run {emitEnvelopeHelper} record --run-dir "{run_dir}" --warning "$(cat "{run_dir}/warning.txt")"`. When the helper is missing, skip the check.

### 6. Continue

Load, read entire file, then execute `{nextStepFile}` (step 2).
