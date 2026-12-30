---
type: static-reference
---

# provenance-map.json Schema

Canonical schema templates for the workspace `provenance-map.json` artifact written in step 7 §7. Two variants exist: choose by the run's resolved mode:

- **code-mode**: when the workflow analyzed a real codebase with manifest files and the exports it uses
- **compose-mode**: when the workflow synthesized a stack from pre-generated constituent skills + an architecture document

Both variants share the top-level `provenance_version`, `skill_name`, `skill_type`, `generated_at`, `entries[]`, and `integrations[]` shape. They differ in source-anchor fields (`source_repo` / `source_commit` / `source_ref`), in `entries[].extraction_method` values, in `integrations[].detection_method` values, and in compose-mode's additional `constituents[]` array which enables drift detection via metadata-hash comparison.

> **Note:** A per-export entry has the fields the template of its variant gives, with `source_library` naming its library and no `ast_node_type`: the stack methods `ast_bridge` and `source_reading` pair with no node kind.

## Code-mode variant

Used when the workflow ran in code-mode against an actual codebase. `source_repo` and `source_commit` capture the upstream anchor(s): for each repository its remote URL, without a password or token in it (the `git@` of an ssh address belongs to it), and the commit that is checked out. For a project with no remote they are `["."]` and `{".": "{hash}"}`, the project root itself, with `null` for the hash outside git. The map is committed with the project, so `skf-render-stack-metadata.py provenance` writes the path of a folder in the form `skf-source-root.py` gives: `.` for the project root, `./<path>` inside it, `~/<path>` under the home folder, and an absolute path for any other folder. It cuts the login and the `?...` query of an address, leaves out any other text that can hold a login or an absolute path, and warns when the absolute path of the project or the home folder is left in the map. `entries[].extraction_method` names the tool that read the export (`ast_bridge` or `source_reading`): step 4 §1 gives the labels each method pairs with, and §3a relabels them with `skf-render-stack-metadata.py relabel`. `entries[].source_file` is relative to `{project_root}`, the project root (`project_root` from step 1), whatever folder `{scan_root}` narrowed the scan to, and `source_line` is the line that defines the export, or, for an export known only from the project's imports and calls, the line that imports or first calls it. `integrations[].co_import_files[]` holds each file that imports both libraries, as `skf-render-stack-metadata.py provenance` copies it from the `skf-pair-intersect.py` result step 5 saved (`path`, relative to `{project_root}` too because step 3 counts imports with `--relative-to "{project_root}"`, and `line_a` and `line_b`, the first line that imports each library). `integrations[].detection_method` is `"co-import grep"` because integration pairs are confirmed by co-import file evidence. `entries[].source_line_hash` and `cited_files` are written last, by `skf-stack-citations.py stamp` (step 7 §7), never by hand: the sha256 of the cited line (the recorded one, or, when that holds no part of the export's name, the nearest line that names the export; each run of spaces as one), null when the file could not be read, when no line there names the export, or, for a name that cannot be looked for (`default`, a label, a name with an operator in it), when the recorded line is 0, blank or past the end of the file; and the sha256 of the text of each cited file inside the project (line endings as one), by its normalised path relative to `{project_root}`, null when it could not be read. `co_import_files` are not hashed. Audit Skill compares them with the project. They are hashes because a line can hold a key.

```json
{
  "provenance_version": "2.0",
  "skill_name": "{stack_name}",
  "skill_type": "stack",
  "source_repo": ["{repo_url_1}", "{repo_url_2}"],
  "source_commit": {"{repo_1}": "{hash_1}", "{repo_2}": "{hash_2}"},
  "generated_at": "{ISO-8601}",
  "entries": [
    {
      "export_name": "{name}",
      "export_type": "{type}",
      "source_library": "{library-name}",
      "params": [],
      "return_type": "{type}",
      "source_file": "{file}",
      "source_line": 0,
      "confidence": "T1|T1-low",
      "extraction_method": "ast_bridge|source_reading",
      "signature_source": "T1|T1-low",
      "source_line_hash": "sha256:{hash of the cited line}"
    }
  ],
  "integrations": [
    {
      "libraries": ["{libA}", "{libB}"],
      "pattern_type": "{type}",
      "detection_method": "co-import grep",
      "co_import_files": [{"path": "{path}", "line_a": 0, "line_b": 0}],
      "confidence": "T1|T1-low"
    }
  ],
  "cited_files": {"{file}": "sha256:{hash of the file's text}"},
  "library_versions": {
    "files": ["{manifest, lock file or settings file}"],
    "libraries": {"{library}": {"{manifest}": {"declared": ["{version}"], "locked": {"{lock file}": ["{version}"]}}}},
    "reader": {"go": 1, "npm": 1, "python": 1, "rust": 1},
    "scan_root": "{folder}",
    "unread": {"{manifest, lock file or settings file}": "sha256:{hash of its bytes}"}
  }
}
```

`library_versions` is what `skf-stack-citations.py versions` recorded in step 4 §4, copied by `stamp` and never written by hand; `null` when nothing was recorded. `skf-library-versions.py` says how it is read. Each text in it stands in a file of the project or is a fixed word, never a sentence, and its keys are sorted, so an unchanged project gives the same record on every machine:

- `libraries`: for each library of the stack, each manifest that declares it. `declared` holds every version text the manifest gives, and `locked` the version each lock file gives. `rules` is there when another setting of the project says something of that version. `aside`, one word (`build`, `indirect`, `optional`, `requirements`, `submodule` or `target`), is there when the place is listed but never graded, and `also` holds the entries of that kind that stand beside a graded one (`{"build": ["5"]}`). `optional` is an entry of `optionalDependencies` or an extra, not a crate marked `optional = true`. A manifest of a kind that is not compared is `null`. Of a text that can hold a URL, and of an entry that names a git, path or registry source, only the version in it (its tag or its file name included; none when its address states two) and a sha256 of its source are recorded, and behind it, for a git source only, a second sha256 of its commit, its branch or what stands beside the version in its tag; what is another for each file is left out (its checksum, its folders in a package index, the build number and the tags of a wheel). Neither sha256 covers the login of an address, nor a field of its `?...` query, unless that field names the source (such as `ref`, `tag` or `path`, or one that holds a package file or a version of the library) and its value holds no address, no absolute path, no `@` that no version follows and none of `; & , =`: a renewed token is no other source. Of a text that can hold a login but does not read as one address nothing is recorded (`declared` is empty), and the place is not compared. An alias keeps the package it stands for (`npm:lib-ng@^5`; `package:lib-ng@4` for a crate).
- `files`: each manifest, lock file and settings file that was read.
- `unread`: each such file that is there and was not read, with the sha256 of its bytes (a CRLF read as LF), or `null` when they could not be read either; and, with `null`, each folder that could not be opened.
- `reader`: the number of the reading for each language. Audit Skill compares only the places whose number is its own.

## Compose-mode variant

Used when the workflow ran in compose-mode against pre-generated constituent skills. Source-anchor fields (`source_repo`, `source_commit`, `source_ref`) are `null` because there is no codebase to anchor against: provenance traces back to the constituent skills instead, captured in the `constituents[]` array. Each entry's `extraction_method` is `"compose-from-skill"`; integrations have `detection_method` of `"architecture_co_mention"` (named together in the architecture doc, in a passage step 5 confirmed), `"constituent_documented_contract"` (a cross-library contract a constituent skill's own docs state, found when there is no architecture document, e.g. a grep-verified upstream seam cited from a source skill), or `"inferred_from_shared_domain"` (inferred from shared domain keywords, no cited contract; a shared language alone never makes a pair). `detection_method` records *how* an edge was discovered; it is orthogonal to `confidence`, which is inherited from the constituent skills per the Confidence Tier Inheritance rule in `shared/references/compose-mode-rules.md` (the pair tier `skf-render-stack-metadata.py` gives, never forced to a fixed band by detection method).

```json
{
  "provenance_version": "2.0",
  "skill_name": "{stack_name}",
  "skill_type": "stack",
  "source_repo": null,
  "source_commit": null,
  "source_ref": null,
  "generated_at": "{ISO-8601}",
  "entries": [
    {
      "export_name": "{literal identifier}",
      "export_type": "{type}",
      "source_library": "{library-name}",
      "params": [],
      "return_type": "{type}",
      "source_file": "{from constituent skill}",
      "source_line": 0,
      "confidence": "T1|T1-low|T2|T3",
      "extraction_method": "compose-from-skill",
      "signature_source": "T1|T1-low|T2|T3"
    }
  ],
  "integrations": [
    {
      "libraries": ["{libA}", "{libB}"],
      "pattern_type": "{type}",
      "detection_method": "architecture_co_mention|constituent_documented_contract|inferred_from_shared_domain",
      "co_import_files": [],
      "confidence": "T1|T1-low|T2|T3"
    }
  ],
  "constituents": [
    {
      "skill_name": "{constituent-skill-name}",
      "skill_path": "{skills_output_folder, relative to the project root}/{skill-dir}/",
      "version": "{version from constituent metadata.json}",
      "composed_at": "{ISO-8601}",
      "metadata_hash": "sha256:{hash of constituent metadata.json}"
    }
  ]
}
```

Step 7 writes `constituents[]` with `skf-render-stack-metadata.py provenance`, the only copier of each `metadata_hash`: the provenance anchor step 4 (`references/compose-extract.md` §1) read, copied from its saved inventory, never hashed again. Each `skill_path` is the constituent's folder in `skills_output_folder`, relative to the project root that Audit Skill resolves it from.
