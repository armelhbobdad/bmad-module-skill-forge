---
title: SKF Stability & Public API Contract
description: Which SKF surfaces SemVer covers, so that downstream consumers can pin against them, and which surfaces it excludes.
---

> **Status:** Stable. This contract took effect at v1.0.0 and was last amended at v3.0.0. Amendments follow [§ Changes to This Contract](#changes-to-this-contract), which also records what each one changed.

This document is the public API contract for `bmad-module-skill-forge`. It enumerates exactly which SKF surfaces [Semantic Versioning 2.0.0](https://semver.org/) covers and which are explicitly `@internal`. The goal is that a downstream consumer pinning `"bmad-module-skill-forge": "^3.0.0"` can identify, unambiguously, whether a given SKF change is breaking, additive, or internal. Breaking changes to covered surfaces require a major-version bump; additive changes to covered surfaces are minor bumps; changes to `@internal` surfaces are free to land in any release, apart from the parts the release check reviews (see [§ @internal: Not Covered by SemVer](#internal--not-covered-by-semver)).

The key words "MUST", "MUST NOT", "REQUIRED", "SHALL", "SHALL NOT", "SHOULD", "SHOULD NOT", "RECOMMENDED", "NOT RECOMMENDED", "MAY", and "OPTIONAL" in this document are to be interpreted as described in BCP 14 ([RFC 2119](https://www.rfc-editor.org/rfc/rfc2119), [RFC 8174](https://www.rfc-editor.org/rfc/rfc8174)) when, and only when, they appear in all capitals, as shown here.

## Covered Surfaces

The buckets below are the entirety of the public surface. Anything not explicitly listed here is `@internal` (see [§ @internal: Not Covered by SemVer](#internal--not-covered-by-semver)).

### CLI Command Surface

The CLI is invoked via `npx bmad-module-skill-forge <subcommand>` (one-shot) or `npm run skf:<subcommand>` (post-install). Covered:

- **Subcommands**: `install`, `update`, `status`, `uninstall`. Renaming, removing, or changing the semantics of any subcommand is breaking.
- **Options**: `-V, --version` (top-level; prints the installed package version), `-h, --help` (top-level and per-subcommand; prints help output — commander-provided). Both are covered.
- **Per-subcommand flags (other than `-h/--help`)**: none are currently part of this contract. Adding a new flag is additive (minor); removing or renaming a flag once added would be breaking.
- **Exit codes**: `0` on success — including user-cancel of `install` (Ctrl-C at a prompt or explicit decline at a confirm step) and "nothing to do" paths on `uninstall`; `1` on unhandled failure. Only `0` and `1` are reserved today; introducing additional exit-code values in the future is additive (minor) and will be called out in `CHANGELOG.md`.
- **`npm run skf:*` script aliases**: `skf:install`, `skf:update`, `skf:status`, `skf:uninstall` in `package.json` are the post-install convenience entry points. Renaming or removing any `skf:*` script is breaking.

### Programmatic API of `tools/cli/skf-cli.js`

`tools/cli/skf-cli.js` is the CLI logic for `npx bmad-module-skill-forge` (invoked through a thin `bin` wrapper at `tools/skf-npx-wrapper.js` that runs `skf-cli.js`) and for `npm run skf:<subcommand>`. It has **no programmatic export surface**: the file runs commander setup and calls `program.parse(process.argv)` as top-level side effects, and it has no `module.exports` block. `package.json` declares no `main` field, so a `require('bmad-module-skill-forge')` from Node finds no entry point and throws `MODULE_NOT_FOUND`; requiring the package is not a supported usage.

Programmatic embedding of SKF is explicitly `@internal`. If a programmatic API is ever added, it will be introduced through an explicit entry point in `package.json` and a `module.exports` block, with a minor version bump (additive).

### Skill Manifest & Frontmatter Contract

**`SKILL.md` frontmatter.** SKF-shipped `SKILL.md` files conform to the [agentskills.io minimal frontmatter spec](https://github.com/agentskills/agentskills). Required fields are `name` (kebab-case) and `description`, a natural-language summary of at most 1024 characters that contains a `Use when` or `Use if` trigger clause, anywhere in the text and in any letter case, in which every quoted trigger names its object (`"drop a skill"`, never a bare verb such as `"drop"` or `"set up"`). Rule `SKILL-06` of [`tools/validate-skills.js`](https://github.com/armelhbobdad/bmad-module-skill-forge/blob/main/tools/validate-skills.js) checks the length, the clause and the triggers; the `src/skf-*/SKILL.md` files in this repository are live examples. SKF does not extend the agentskills.io spec; there are no SKF-specific frontmatter fields. If the agentskills.io spec evolves, SKF tracks upstream rather than forking.

**`bmad-skill-manifest.yaml` schema.** The agent-type skill manifest shape SKF uses is validated by a zod schema. A simplified transcription (see the live source on GitHub for exact error-map options and inline comments):

```js
const manifestSchema = z
  .object({
    type: z.enum(['agent', 'workflow', 'tool']),   // required
    name: createNonEmptyString('name'),            // required
    displayName: createNonEmptyString('displayName').optional(),
    title: createNonEmptyString('title').optional(),
    icon: z.string().optional(),
    capabilities: z.string().optional(),
    role: createNonEmptyString('role').optional(),
    identity: createNonEmptyString('identity').optional(),
    communicationStyle: createNonEmptyString('communicationStyle').optional(),
    principles: createNonEmptyString('principles').optional(),
    module: createNonEmptyString('module'),        // required
  })
  .strict();
```

The schema is strict — unknown keys are rejected. Renaming or removing a required field, changing an enum value, or tightening an optional field into required is breaking. Adding a new optional field is additive. The `module` field identifies the owning module — consumers writing agent-type manifests that ship with SKF set it to `skf`; the field is required and its expected value for SKF-owned manifests is part of the contract.

### Installation Layout

When a consumer runs `skf install` in a project, SKF creates or modifies the following on-disk paths (some names are configurable at install time; defaults are shown). Renaming any path, changing a path's semantics, or removing a path from this list is breaking.

- `_bmad/skf/`: SKF module files.
- `_bmad/_config/skf-manifest.yaml`: install manifest. Format per `tools/cli/lib/manifest.js`; covered top-level keys: `version` (equals the SKF package version at install time; downstream tooling MAY read it to detect the installed SKF version), `installed_at`, `action`, `module`, `skf_folder`, `ides`, `skills_output_folder`, `forge_data_folder`, `directories[]`, `files.{skf,sidecar,ide_skills,learning,output}`. Downstream tooling that introspects an SKF install (e.g. to detect installed IDEs or list installed skills) reads this file; its top-level shape is part of this contract.
- `_bmad/_memory/forger-sidecar/`: Ferris agent runtime state directory. The directory's existence and location are covered. File formats inside are `@internal` (not a downstream-consumable schema); `skf update` round-trips sidecar state between SKF versions (see `skf update` in [§ User-Facing Command Output Formats](#user-facing-command-output-formats) for the state-preservation commitment).
- `_skf-learn/`: optional learning material; created only when the user opts into learning at install time.
- `{skills_output_folder}/`: default `skills/`, configurable via install prompt and persisted to `skf-manifest.yaml`.
- `{forge_data_folder}/`: default `forge-data/`, configurable via install prompt and persisted to `skf-manifest.yaml`.
- `.gitignore` at project root: SKF appends `_bmad/_memory/` as an ignore entry (or creates the file if absent). Existing content is preserved; if the entry is already present, the file is left untouched. The appended entry name is part of the contract.
- **Per-IDE skill directories.** SKF installs skills to each configured IDE's conventional skills directory. The IDE → directory mapping is enumerated in `tools/cli/lib/platform-codes.yaml` under `platforms.<ide>.installer.target_dir`; the `platforms.<ide>.installer.target_dir` mapping is part of this contract (other keys in that file are `@internal`). Renaming `platforms.*` or `installer.target_dir` is breaking; removing a platform's `target_dir` is breaking for consumers of that IDE; adding a new platform entry is additive (minor).

### User-Facing Command Output Formats

This contract commits to the **information each command outputs** and to **exit-code semantics**, not to exact human-readable wording, ANSI color choices, or console layout. Downstream tooling that needs structured introspection of an install SHOULD read `_bmad/_config/skf-manifest.yaml` directly (see [§ Installation Layout](#installation-layout)), which is committed verbatim.

- **`skf status`** SHALL convey: installation-present boolean, installed version string, forge-tier name (or a "not detected" equivalent), configured IDE list, workflow-skill count, sidecar state, and output-folder paths. Exit `0` on success; `1` on unhandled failure.
- **`skf install`** SHALL exit `0` on successful install and on user-cancel (Ctrl-C at a prompt or explicit decline at a confirm step); `1` on unhandled failure. The success path SHALL emit a success confirmation.
- **`skf update`** SHALL exit `0` on successful update and on "nothing to do" (no prior install detected); `1` on unhandled failure. `skf update` aims to preserve existing config and sidecar state across SKF versions; breaking migrations, when needed, will be called out in `CHANGELOG.md`.
- **`skf uninstall`** SHALL exit `0` on successful removal, on "nothing to do" (no prior install detected), and on user-declined confirmation. Exit `1` on unhandled failure.

Explicit non-commitments: ANSI color choices, exact prose wording, precise layout of tables or lists, and i18n prose variations are `@internal` and MAY change in minor releases.

### Engine & Platform Compatibility

SKF supports the Node.js major versions declared in `package.json` `engines.node` (currently `>=22.0.0`). Dropping a supported major is breaking; adding support for a new major is additive. Linux, macOS, and Windows are supported runtime platforms; dropping OS support is breaking. Adding support for a new platform is additive.

The external tools SKF runs have minimum versions too, in `src/shared/tool-requirements.yaml` (installed as `_bmad/skf/shared/tool-requirements.yaml`), such as ast-grep >= 0.45.3 and git >= 2.15; a tool whose `minimum` is null has none. `skf install`, `skf update` and `skf status` report each tool against its minimum, and `skf-setup` counts no tier tool below its minimum toward the capability tier. Raising a tool's minimum, or giving a tool a minimum it did not have, is breaking. Lowering or removing a minimum is additive. Changing a tool's `tested` versions is neither. The release check compares these minimums with the last stable release, as it does the items of [§ Workflow Contract Surfaces](#workflow-contract-surfaces): a raised or new minimum needs a major release and a breaking change fragment that names the tool.

### Workflow Contract Surfaces

These are the parts of SKF's workflows that pipelines, scripts and saved Ferris commands depend on by name. Removing or renaming any item below is breaking (major), and adding one is additive (minor); for a flag, removing it means what the **Workflow flags** entry says:

- **Schema enum values and properties.** Every enum value and every property in the JSON schemas directly under `src/shared/scripts/schemas/` (installed under `_bmad/skf/shared/scripts/schemas/`): the skill brief, workspace detection, and the headless result envelope of every workflow, covered from 3.0.0 with its `status`, `exit_code` and `halt_reason` values and its properties: `skf-analyze-source` (`skf-analyze-result-envelope.v1.json`), `skf-audit-skill` (`skf-audit-result-envelope.v1.json`, whose `halt_reason` values include `helper-missing`, `provenance-invalid`, `source-unreadable` and `no-baseline`, and whose properties include `upstream_moved` and `upstream_ref`), `skf-brief-skill` (`skf-brief-result-envelope.v1.json`), `skf-campaign` (`skf-campaign-result-envelope.v1.json`), `skf-create-skill` (`skf-create-skill-result-envelope.v1.json`), `skf-create-stack-skill` (`skf-stack-result-envelope.v1.json`, whose `halt_reason` values include `helper-missing`, and whose properties include `run_id`, `result_path`, `headless_decisions` and `warnings`), `skf-drop-skill` (`skf-drop-skill-result-envelope.v1.json`), `skf-export-skill` (`skf-export-result-envelope.v1.json`), `skf-quick-skill` (`skf-quick-skill-result-envelope.v1.json`), `skf-refine-architecture` (`skf-refine-architecture-result-envelope.v1.json`), `skf-rename-skill` (`skf-rename-skill-result-envelope.v1.json`), `skf-init-forge` (`skf-setup-result-envelope.v1.json`), `skf-test-skill` (`skf-test-result-envelope.v1.json`), `skf-update-skill` (`skf-update-result-envelope.v1.json`) and `skf-verify-stack` (`skf-verify-stack-result-envelope.v1.json`). For example, the `status` values of `skf-setup-result-envelope.v1.json`.
- **Ferris menu codes.** The codes in the Code column of the Capabilities table in `src/skf-forger/SKILL.md`, such as `SF`, `CS` and `CA`. The descriptions beside them stay `@internal`.
- **Pipeline aliases.** The aliases in the alias table of `src/shared/references/pipeline-contracts.md`, such as `forge-auto` and `maintain`. An alias named on a "Deprecated alias:" line there still works and stays covered, so deprecating one is not breaking; removing it is. The rest of that file stays `@internal`.
- **Workflow flags.** Every flag, such as `--headless` and `--dry-run`, written in the Flags, Inputs, Headless inputs, Headless flag or Overrides row of a workflow's `SKILL.md` (`src/skf-<name>/SKILL.md`) or of its `references/invocation-contract.md` (where a headless contract moved out of `SKILL.md` keeps its rows), per workflow. A row moved from one of these files to the other moves no flag. A flag counts when it opens a backticked span, such as `--tier=<Quick>`, or is a long flag written without backticks, such as `--batch`. A flag written only elsewhere in those files, or only inside a longer backticked command such as `campaign resume [--from=<skill>]`, is not covered. A flag that enters a flag row is added, even when the workflow's files named it before. A covered flag is removed, and so breaking, when the Markdown of its workflow (`SKILL.md`, `references/`, `templates/` and `assets/`) no longer names it; a mention in a command that runs another program, in an argument the workflow hands to a helper script, or in a note that the flag was renamed or removed does not count. A flag that leaves every flag row while that Markdown still names it is listed for review at release time instead, unless a flag the workflow never named before enters its rows in the same release: that may be a rename, so it counts as a removal.

Each release checks this bucket mechanically: [`tools/covered-surfaces.js`](https://github.com/armelhbobdad/bmad-module-skill-forge/blob/main/tools/covered-surfaces.js) compares these items with the last stable release, and the release workflow refuses a release that removes one unless it is a major release whose notes name the item. The same check also reports the workflow exit codes and the `halt_reason` and `error.phase` values written in the step files, required schema fields, preference keys and install config keys: a new exit code or preference key raises the minimum bump to minor, and the other changes are listed for review at release time. None of these is part of this contract beyond the `exit_code` and `halt_reason` values a result envelope schema lists (**Schema enum values and properties**, above), and promoting one later is an additive change.

## @internal — Not Covered by SemVer

The following surfaces are explicitly excluded from this contract. Changes to any of these MAY land in any release (patch, minor, or major) without constituting a "breaking change" from a SemVer perspective, except the parts that entries below name as reviewed by the release check. Downstream consumers SHOULD NOT pin against these surfaces.

- **`tools/cli/lib/*` internal helper modules**: implementation detail of the CLI; not a library. Any refactor that preserves the observable CLI surface and install layout above is allowed.
- **Workflow step files and reference material under `src/skf-*/references/`**: the workflow authoring format is an SKF-internal authoring surface; step numbering, file names, prose and reference material can change. The exit-code tables and the `halt_reason` and `error.phase` values these files define are the exception: the release check reviews every change to them at each release, and a new workflow exit code needs at least a minor bump, while an `exit_code` or `halt_reason` value a result envelope schema lists is covered surface (see [§ Workflow Contract Surfaces](#workflow-contract-surfaces)).
- **`_bmad/_memory/forger-sidecar/*.yaml` file schemas**: Ferris sidecar state. Stable as a runtime contract between SKF versions during one install's lifetime (so `skf update` works), but not a downstream-consumable schema. The preference keys of `preferences.yaml` are the exception: the release check reviews every change to them at each release, and a new preference key needs at least a minor bump (see [§ Workflow Contract Surfaces](#workflow-contract-surfaces)).
- **Ferris agent persona prose and menu wording**: the in-product agent persona can be rephrased or restructured at any time.
  The menu codes themselves are covered: see [§ Workflow Contract Surfaces](#workflow-contract-surfaces).
- **Exact chalk styling / ANSI color choices in command output**: stylistic; see the output-format bucket above for what is committed.
- **Internal logic of the `Installer` class in `tools/cli/lib/installer.js`**: private implementation; what's covered is the observable install layout, not how the files get there.
- **Workflow `{communication_language}` / `{document_output_language}` template substitution**: an authoring convenience for workflow prose; the mechanism is internal.
- **Knowledge-base contents under `src/knowledge/`**: evolving reference material, not a schema.
- **Test fixtures and test file layout under `test/`**: test organization is internal (except `test/schema/**`, which defines schemas covered by [§ Skill Manifest & Frontmatter Contract](#skill-manifest--frontmatter-contract)).
- **Build and docs tooling (`tools/build-docs.js`, `website/`)**: internal build pipeline for the Starlight docs site; not a consumer surface.
- **`_bmad-output/` planning-artifact layout**: gitignored and never distributed; not shipped in the npm package.

## How to Use This Contract

Pin SKF as a dependency with caret-range major-version pinning to get minor and patch updates automatically:

```json
"bmad-module-skill-forge": "^3.0.0"
```

The caret range covers additive changes and internal refactors on covered surfaces, and any change on `@internal` surfaces. If you find that an SKF release broke a covered surface listed in this document, please open an issue at <https://github.com/armelhbobdad/bmad-module-skill-forge/issues> citing the relevant section — it is either a bug in SKF that needs reverting or a missed major-version bump.

If a surface you depend on is not explicitly enumerated in [§ Covered Surfaces](#covered-surfaces), treat it as `@internal`: if in doubt, it is `@internal`. If you believe a surface should be promoted from `@internal` to covered, open an issue with a use-case description; promotion is additive and can land in a minor release.

## Changes to This Contract

Shrinking the covered surface (removing a commitment) is a breaking change and requires a major-version bump. Expanding the covered surface (promoting an `@internal` surface to covered, or adding a new commitment) is additive and ships in a minor release. This document is versioned alongside the package; historical versions are visible via `git log -- docs/STABILITY.md docs/_internal/STABILITY.md`.

What each version changed in this contract:

- **v1.0.0**: the contract took effect, with the first six buckets of [§ Covered Surfaces](#covered-surfaces).
- **v3.0.0**: added [§ Workflow Contract Surfaces](#workflow-contract-surfaces), which widens what the contract covers and removes nothing from it, so it is an additive change. It also adopted the BCP 14 keywords, stopped counting the workflow exit codes, `halt_reason` and `error.phase` values and preference keys that the release check reviews among the `@internal` surfaces free to change in any release, restated the `SKILL.md` description rule as rule `SKILL-06` checks it, trigger phrases that name their object included, named the headless result envelope schema of every workflow among the covered schemas, and recorded that `package.json` declares no `main` field, so requiring the package throws `MODULE_NOT_FOUND`. It also added the tool minimums of `tool-requirements.yaml` to [§ Engine & Platform Compatibility](#engine--platform-compatibility), so raising or adding one is breaking.

## References

- [agentskills.io spec](https://github.com/agentskills/agentskills) — external canonical source for the `SKILL.md` frontmatter grammar.
- [Semantic Versioning 2.0.0](https://semver.org/) — the SemVer semantics this contract commits to.
- [BCP 14](https://www.rfc-editor.org/info/bcp14) ([RFC 2119](https://www.rfc-editor.org/rfc/rfc2119) and [RFC 8174](https://www.rfc-editor.org/rfc/rfc8174)): the meaning of the requirement words this document writes in capitals.
- [`CHANGELOG.md`](https://github.com/armelhbobdad/bmad-module-skill-forge/blob/main/CHANGELOG.md) — release-by-release history; breaking changes are called out there.
- [`docs/_internal/RELEASING.md`](https://github.com/armelhbobdad/bmad-module-skill-forge/blob/main/docs/_internal/RELEASING.md) — maintainer reference for the release pipeline (companion document: this file is about what ships, `RELEASING.md` is about how). Linked by URL, not relatively: `RELEASING.md` is maintainer-only and excluded from the published npm tarball, while this file ships as the public API contract, so a relative link would dangle for anyone reading the installed package.
- [`tools/covered-surfaces.js`](https://github.com/armelhbobdad/bmad-module-skill-forge/blob/main/tools/covered-surfaces.js) and [`changes/README.md`](https://github.com/armelhbobdad/bmad-module-skill-forge/blob/main/changes/README.md): the release check for [§ Workflow Contract Surfaces](#workflow-contract-surfaces) and the change-fragment format the release notes are written in. Linked by URL: neither ships in the npm package.
- [`tools/cli/lib/platform-codes.yaml`](https://github.com/armelhbobdad/bmad-module-skill-forge/blob/main/tools/cli/lib/platform-codes.yaml) — source of truth for the IDE → skills-directory mapping covered under [§ Installation Layout](#installation-layout).
- [`test/schema/agent.js`](https://github.com/armelhbobdad/bmad-module-skill-forge/blob/main/test/schema/agent.js) — zod schema definitions for `bmad-skill-manifest.yaml` covered under [§ Skill Manifest & Frontmatter Contract](#skill-manifest--frontmatter-contract).
