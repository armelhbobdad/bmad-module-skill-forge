# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""SKF Emit Result Envelope: one schema-checked emitter for every workflow.

A workflow with a headless contract ends each run, and each HARD HALT, with
one prefixed line that pipelines grep out of the workflow log:
`SKF_<NAME>_RESULT_JSON: {one-line JSON}`. The model never types that line.
It stages a payload file and runs this script, which fills the derived
fields, folds in the run's auto-decisions and warnings, checks the envelope
against the workflow's JSON Schema, writes the run's result files and
prints the line:

  uv run {helper} emit --workflow <name> --run-dir <run_dir> --result-dir <dir> < <run_dir>/result-context.json
  uv run {helper} emit-halt --workflow <name> --run-dir <run_dir> < <run_dir>/halt.json
  uv run {helper} emit-halt --workflow <name> --run-dir <run_dir> --phase '<phase>' --reason - <<'SKF_REASON'
  uv run {helper} emit-halt --workflow <name> --run-dir <run_dir> --target stderr --halt-reason <halt_reason>

Subcommands:

  emit       Build the envelope that ends a run from the context payload
             on stdin. Without --workflow it builds skf-init-forge's, from
             setup's own payload (see "skf-init-forge" below), and an empty
             stdin, or a terminal, which it never reads, is the payload
             {} (setup's step 4 passes `< /dev/null`, so an open stdin
             the host left is never read); every other workflow's
             payload must be given. With
             --customization-resolver-unavailable-from FILE the payload's
             `customization_resolver_unavailable` is the reason that file
             holds (see "skf-init-forge"). Default subcommand. A `warnings`
             entry that is an object whose `field` and `message` are both
             strings (a validator's warning) is the warning
             `<field>: <message>`; any other entry must be a string.

  emit-halt  Build the envelope of a HARD HALT from the halt payload on
             stdin: {"phase", "reason", "halt_reason"?, "exit_code"?,
             "path"?, "status"?} plus any envelope field the halt already
             knows (a skill name, a version). Needs --workflow. With
             --phase the emitter builds the payload from options instead,
             so a step types no JSON: {"phase", "reason"} plus
             `halt_reason`, `path`, `skill_name`, `old_name` and
             `new_name` for each of --halt-reason, --path, --skill-name,
             --old-name and --new-name given non-empty, and `mode` for
             --mode, each where the schema has the field.
             --reason takes the text, or `-` to read it on
             stdin (UTF-8, a byte-order mark dropped, bytes that are not
             UTF-8 replaced), so a halt passes text that holds quotes,
             backticks or `$( )` through a quoted heredoc and never as a
             shell argument. --stderr-from fills `<message>` in it as
             emit-blocked's does, and the reason is folded to one line.
             `-` for both --reason and --stderr-from is refused, and so
             is any of these options without --phase, except the
             halt-reason form: --halt-reason with no --phase builds the
             payload {"halt_reason"} (plus `mode` from --mode) and reads
             no stdin, so a halt line is one command. --reason, --path,
             --stderr-from, --skill-name, --old-name and --new-name still
             need --phase, and --mode needs --phase or --halt-reason.
             --customization-resolver-unavailable-from takes the resolver's
             failure reason as on emit, in every form, and `-` reads it on
             stdin when nothing else does (with --phase or --halt-reason,
             and neither --reason - nor --stderr-from -), so a halt
             before the run folder exists still reports it.
             The payload must give a non-empty `phase` and `reason` only
             when the workflow's envelope declares an `error`, `phase` or
             `reason` property (skf-brief-skill's declares none). With
             --run-dir the run's halt-state.json fills what the payload
             leaves out, and the settings' halt_defaults what both leave
             out (see "Run sink").

  emit-blocked
             skf-init-forge's halt: `emit-halt --workflow skf-init-forge` under its
             older name. Reads {"phase", "reason", "path"?} on stdin, or
             takes them from --phase, --reason and --path, and emits a
             status 'blocked' envelope, with placeholders for the fields a
             halt does not know (tier 'Quick', no tools, config_path set to
             the path, files_written []). With the options the emitter
             writes the JSON itself, so a step types no payload. With
             --stderr-from (a file, or `-` for stdin) the failed command's
             stderr fills `<message>` in --reason: the `message` of its
             JSON error object, else its first non-blank line, folded to
             one line (`(no error message)` when it holds neither). A
             `<message>` with no --stderr-from is refused. A non-empty
             --customization-resolver-unavailable is the payload key of
             that name: the envelope warns that the `_bmad/custom/`
             overrides were not applied. Or
             --customization-resolver-unavailable-from names the file that
             holds that reason (not both); each needs --phase.

  record     Append to the run's sink: --decision reads one auto-decision
             (a JSON object) on stdin; --warning takes one warning's text,
             and a repeated --warning records each; --warnings-file reads a
             JSON file that holds the warnings, an array of strings or an
             object whose `warnings` is one (a helper's saved stdout, such
             as skf-parse-gaps.py translate's), and records each, in order;
             an entry that is a {field, message} object, as the brief
             validators return, is recorded as `<field>: <message>`.
             A blank or non-string warning, an unreadable file or an object
             with no `warnings` list exits 1 and writes nothing; an empty
             list writes nothing and exits 0. With --workflow a decision is
             checked against that workflow's headless_decisions item schema
             first; when that schema declares a `timestamp` and the decision
             gives none (absent, null or empty), the call stamps the clock's
             time in the envelope's own form (`2026-01-01T00:00:00Z`) before
             the check, and keeps a given one.

  validate   Read an envelope (without the prefix) as JSON on stdin and
             verify it against the workflow's schema (skf-init-forge's without
             --workflow). No stdout on success; non-zero exit + stderr
             error on failure. Useful for paranoid pipelines that want to
             validate a received envelope before consuming it.

  render-report
             skf-init-forge's interactive FORGE STATUS banner: reads the same
             payload as `emit` on stdin (plus the banner keys below; `{}`
             when stdin is empty or a terminal), takes the same
             --customization-resolver-unavailable-from, --orphan-action,
             --headless and --quiet, folds in the helper outputs --run-dir
             holds and the paths --project-root, --sidecar-path and
             --forge-data-folder give,
             and prints the banner's lines in English, one per line,
             ending with the REQUIRED TIER NOT MET block when
             --require-tier was not met. --tier-rules names the
             tier-rules.md that holds the tier descriptions and re-run
             messages (default: shared/references/tier-rules.md beside
             this script's folder, in the source tree and in an
             installed project alike).

  sweep-runs Keep the run root `_bmad-output/.skf-run/` out of git with a
             `.gitignore` of its own, and remove one workflow's run
             folders nothing in which changed for a week (see "Run root
             hygiene" below). Setup's On Activation runs it.

  claim-run  Make a run folder named for the time its run started,
             `<prefix><YYYYMMDD-HHmmss>`, that no other run holds, and
             print its path and stamp (see "Run folders named for a
             second" below). Audit Skill, Verify Stack and Refine
             Architecture make their run folders with it.

Workflow schemas. A workflow's envelope schema is
`schemas/skf-<name>-result-envelope.v<N>.json`, found beside this script in
both the source tree and an installed project. --workflow takes the
workflow's folder name (`skf-update-skill`) or the schema's stem
(`skf-update`); two versions of one schema resolve to the higher. The
schema tells the emitter what JSON Schema cannot in its `skf-envelope`
settings: a `$defs` entry that holds them as a `const` and that nothing
references. `$defs` and `const` are standard keywords, so a strict
validator (Ajv's default mode) still compiles the schema:

  "$defs": {"skf-envelope": {"const": {
    "workflow":          "skf-update-skill",
    "prefix":            "SKF_UPDATE_RESULT_JSON",
    "wrapper":           "skf_update" | null,
    "halt_status":       "blocked",
    "exit_codes":        {"<halt_reason>": <exit code>, ...},
    "success_exit_code": 0,
    "finish_halt_reasons": {"<status>": "<halt_reason>", ...},
    "result_file":       "update-skill-result" | null,
    "result_stamp":      "run_id",
    "halt_defaults":     {"<field>": <value>, ...}
  }}}

  wrapper names the one property that wraps the envelope (null for a flat
  envelope); halt_status is the status a halt envelope carries unless its
  payload names one; exit_codes maps each halt_reason to its exit code, and
  success_exit_code is the code a null halt_reason carries (both optional);
  finish_halt_reasons (optional) maps a finished run's status, neither
  success nor halt_status, to the one halt_reason it carries, whose exit
  code exit_codes gives (skf-campaign's: completed-with-failures,
  skills-failed, exit code 14); result_file is the stem of the run's
  result files (null: none); result_stamp "run_id" (optional) names the
  per-run result file after the run's own stamp instead of the clock (see
  "Result files"); halt_defaults (optional) gives a halt the value of each
  envelope field its payload and its halt state leave out, before the
  placeholders below, and never applies to a finished run
  (skf-brief-skill's: skill_name `unknown`).

Building an envelope (every workflow but skf-init-forge). Each payload key is an
envelope field of the same name, except `result_contract` and
`customization_resolver_unavailable` (below). Then:

  - A halt payload's phase, reason, halt_reason, exit_code, path and
    details become the fields of the same name the schema declares, and
    fill its `error` object: phase, reason, path and details by name,
    `code` from halt_reason, `message` from reason, and '<n/a>' for a
    required path the halt has none for. A key the schema has no place for
    is dropped. A payload that gives `error` itself keeps it whole.
  - exit_code, when the payload has none, is exit_codes[halt_reason], or
    for a finished run with a null halt_reason success_exit_code (else 0);
    a halt without a mapped halt_reason must give its exit_code. A status
    equal to halt_status needs a halt_reason, a status finish_halt_reasons
    maps needs the halt_reason it maps (which no other status may carry),
    and any other status a null one, and exit_code must match the mapping,
    when the schema declares them.
  - Stamped from the run, never typed: `timestamp` (ISO-8601 UTC, from the
    clock), `run_id` (the --run-dir folder name without its
    `<workflow>-` prefix) and `result_path` (the per-run result file this
    call wrote, or null), each when the schema declares it.
  - `cost`, when the schema declares it, is stamped too and never typed (a
    payload's own `cost` is dropped): what the run can know of its cost
    without estimating, each key only when its source exists, and no
    `cost` at all when none does (see "Cost" below).
  - headless_decisions and warnings: the payload's own entries, then the
    sink's, duplicates dropped. A `customization_resolver_unavailable`
    reason becomes the warning `customization_resolver_unavailable:
    <reason>`. An optional list stays out of the envelope while empty.
  - A required field the payload leaves out gets, in a halt, its
    halt_defaults value; then its schema `default`, else null when the
    schema allows it; in a halt, else [], {}, false or 0 by its type.

  The envelope's keys follow the schema's property order, and the line is
  ASCII JSON, non-ASCII text escaped, as skf-brief-skill's helper always
  printed it: no character in a value can break the line for a reader.

Run sink. Every run owns a folder, `_bmad-output/.skf-run/<workflow>-<run_id>/`,
passed as --run-dir. Each gate records its auto-decision there the moment
it decides, and each warning as it is raised, with `record` (one call can
record several warnings: each line is appended in that one write):

  {run_dir}/headless-decisions.jsonl   one decision object per line
  {run_dir}/warnings.jsonl             one warning string per line

so the decision trail survives context compaction and a halt reports the
decisions taken before it. `record` writes each line as ASCII JSON, so no
U+2028, U+2029 or U+0085 inside a value can split it for a reader that
breaks lines there, and the emitter splits the files on newlines alone. A
line that is not JSON (a write cut short) or a decision the schema rejects
is left out and named in the warnings (`sink_line_unreadable:
<file>:<line>`, `headless_decision_invalid: <file>:<line>: <error>`), so a
halt still emits.

A run may also keep its halt state there, a JSON object the step that
learns a value writes whole:

  {run_dir}/halt-state.json            {"interactive": bool, <field>: <value>, ...}

`emit-halt --run-dir` reads it when it exists (`emit` never does), so a
halt line names what the run knows without restating it. `"interactive":
true` prints nothing and exits 0: an interactive run has no envelope. Each
other key that is an envelope property fills that field when the payload
lacks it and the value passes the property's schema; a value that fails is
left out with the warning `halt_state_field_invalid: <key>`, and a file
that holds no JSON object adds `halt_state_unreadable: halt-state.json`.
Either way the halt still emits.

Result files. With --result-dir naming a folder that exists (the version
folder), the call writes `<result_file>-<YYYYMMDD-HHmmss>.json` (UTC; `-2`,
`-3`, ... appended when a run already took that second's name) and then
the copy `<result_file>-latest.json`, each atomically. The stamp is the
clock's, unless the settings give `result_stamp: "run_id"` and the run's
run_id is itself a `YYYYMMDD-HHmmss` stamp (a run folder named
`<workflow>-<YYYYMMDD-HHmmss>`): the file then carries the run's stamp, the
one its run_id and the report files the run wrote carry. The file holds the
payload's `result_contract` object (see
`shared/references/output-contract-schema.md`) with `timestamp`, `run_id`,
`headless_decisions` and `warnings` stamped in, and the payload's own
`status` and `summary` where the contract leaves them out, or the envelope
itself when the payload has none. When --result-dir names no folder, nothing is
written: a halt before the version folder exists reports on stdout only.
A write that fails adds the warning `result_file_write_failed: <path>:
<reason>`, and a failed per-run record leaves `result_path` null. A
workflow whose `result_file` is null writes none: it ignores --result-dir
with the warning `result_dir_ignored: <workflow> writes no result file`.

Paths in the result files. The files are committed with the forge data,
so they name a path inside the project relative to the project root. That
root is the folder holding the `_bmad-output/.skf-run` the run folder sits
in (a `--batch` target's folder one level deeper included), else the
--project-root given (Export Skill's interactive runs make no run folder).
With it, each `outputs[].path` that is an absolute path inside the project
is written relative to the root with `/`; a path outside the project stays
absolute, and an item with no `path` string is kept as it is. A
`report_path` the record holds keeps its absolute value and gains
`report_relative_path`, its relative form, right after it; the envelope
line gains it too when the workflow's schema declares it.
  Every text of the record outside `outputs[]`, except those two
(`warnings`, `headless_decisions`, `summary` and any key a workflow adds),
loses the two folders that name a machine: a path alone reads relative to the project root, or `~/...`
elsewhere under the home folder; inside a sentence the project root reads
`.` (`./forge-data/...`) and the home folder `~`. The record of a run
without a result contract, such as one that stopped, is the envelope, and
there every text does, `outputs` and `report_path` too. Any other path
stays, and so does the envelope line: a caller opens the paths it prints.
skf-source-root.py (`in_file`) writes the form, and names its limits;
where it cannot be used the texts stay and the envelope warns
`result_file_paths_in_full: <why>`. With no root, only the home folder is
shortened.

Cost. The `cost` object holds only values a workflow can read, never an
estimate:

  started_at   ISO-8601 UTC: the run's start, read as UTC from the clock
               stamp its run id starts with, `YYYYMMDDTHHMMSSZ`
               (skf-run-lock.py's run ids: Test Skill, Rename Skill) or
               `YYYYMMDD-HHmmss` (Audit Skill, Verify Stack, Refine
               Architecture, each stamped from the UTC clock, never in the
               machine's zone). A stamp moved a few seconds forward because
               another run had taken the folder's name gives a start a few
               seconds late. A run folder `mktemp` named
               (`<workflow>-XXXXXXXX`) records no start, so its envelope has
               neither this key nor the next.
  wall_time_s  whole seconds from started_at to the clock this call reads
               for `timestamp`. When the clock reads earlier than the
               start, both keys are left out.
  effort       the effort level the session runs at, from CLAUDE_EFFORT,
               which Claude Code sets for its Bash tool and hook commands
               (`low`, `medium`, `high`, `xhigh`, `max`); left out when the
               variable is unset or not one lower-case word.

The model, tokens and dollars are not in it: Claude Code documents no
variable that names the active model, and it reports tokens and dollars
to the caller of `claude -p --output-format json` (`total_cost_usd`,
`modelUsage`), not to the session's tools.

Clock. The timestamp is the system clock's time, read with time.time().
The helper imports only argparse, json, os, pathlib, re, shutil, stat,
sys and time, all in
the standard library of every Python the halt contract may run it under,
so reading the clock needs no folder: a halt emits before any run folder
exists, and the call creates none.

skf-init-forge. setup keeps its own payload, which the emitter turns into the
envelope below (`emit` and `emit-blocked` keep working without --workflow).
Its envelope follows `schemas/skf-setup-result-envelope.v1.json` and prints
with sorted keys and raw UTF-8, except that U+2028, U+2029 and U+0085 are
escaped so the line stays one line. --run-dir appends the sink's warnings
that setup's own list does not already hold.

A setup run also stages each helper's JSON output in its run folder, as
the step that runs the helper writes it, so no step types those values
back into a payload:

  detect-tools.json    step 1, skf-detect-tools.py
  ccc-exclusions.json  step 1b, skf-merge-ccc-exclusions.py --build-index
                       (its --result-to file: the result, or its error)
  seed-sidecar.json    step 2, skf-seed-sidecar.py
  qmd-classify.json    step 3, skf-qmd-classify-collections.py classify
  qmd-remove.json      step 3, skf-qmd-classify-collections.py remove-orphans
  clean-stale.json     step 3, skf-forge-tier-rw.py clean-stale

With --run-dir, `emit` and `render-report` fold them into the payload:
a staged output replaces the payload's own value of each field it is the
source of (fold_staged lists them). A file that holds no JSON object means
its helper failed (the classifier then reads as qmd unavailable); a file
that is absent means its step did not run the helper, except a missing
ccc-exclusions.json when ccc is available, which reads as a failed index.

The run's paths come from options, not the payload. With --project-root,
--sidecar-path and --forge-data-folder (the `{sidecar_path}` and
`{forge_data_folder}` setup's On Activation bound from skf-preflight.py's
sidecar_path_resolved and forge_data_folder_resolved), `emit` and
`render-report` derive `project_root`, `config_path` (the forge-tier.yaml
in the sidecar folder) and `forge_data_folder`, each written with `/`.
The emitter reads no config value itself, so preflight stays the one
place that resolves them. The derived values replace the payload's own.

Context payload shape (consumed by `emit` for skf-init-forge):

  {
    "tier":                          "Quick|Forge|Forge+|Deep",
    "previous_tier":                 "Quick|Forge|Forge+|Deep|null",
    "tools":                         {"ast_grep": bool, "gh_cli": bool, "qmd": bool, "ccc": bool},
    "previous_tools":                {…same shape…|null},
    "config_path":                   "/abs/path/to/forge-tier.yaml",
    "ccc_index":                     {"status": "...", "indexed_path": "...|null", "file_count": int|null},
    "files_written":                 ["forge-tier.yaml", ...],
    "tier_override_active":          bool,
    "tier_override_invalid":         bool,
    "tier_override_invalid_value":   "string|null",
    "tier_override_invalid_suggestion": "string|null",
    "tier_override_unsafe":          bool,
    "tier_override_unsafe_missing":  ["gh", "qmd", ...],
    "require_tier_satisfied":        bool|null,
    "require_tier_failure_missing":  ["ccc", ...],
    "qmd_status":                    "absent|daemon_stopped|healthy",
    "tools_below_minimum":           [{"tool": "ast_grep", "name": "ast-grep", "version": "0.42.2",
                                       "minimum": "0.45.3", "upgrade": "string|null",
                                       "tier": "Forge|Forge+|Deep|null"}, ...],
    "ccc_exclusion_warnings":        ["string", ...],
    "ccc_registry_stale_removed":    ["/path", ...],
    "ccc_indexing_failed_reason":    "string|null",
    "orphan_auto_resolution":        null|{"action": "keep|remove", "count": int, "source": "headless-default|quiet-default|orphan-action-flag", "removed": ["name", ...], "failed": ["name", ...]},
    "customization_resolver_unavailable": "string|null",
    "error":                         null|{"phase","path","reason"}
  }

  The `tools` values may also be skf-detect-tools.py's own objects
  ({"available": bool, "version": ..., ...}), as detect-tools.json holds
  them. Without `files_written`, the emitter derives it, in this order:
  forge-tier.yaml; preferences.yaml when `preferences_created` says so;
  settings.yml when `settings_yml_written` does; .gitignore when
  `sidecar_gitignore_added` or `gitignore_updated` does (a line the
  sidecar seeder or `ccc init` added); and ccc_index when the ccc_index
  status is "created" (none when `error` is set).

  When the step-3 orphan-removal gate is resolved non-interactively
  (headless or quiet default Keep, or an explicit --orphan-action), the
  audit trail lands in `warnings`: most importantly when the destructive
  `remove` ran headlessly, which a pipeline otherwise could not
  distinguish from a no-op by reading the envelope alone. `emit` and
  `render-report` take the flags that decided it, --orphan-action
  keep|remove, --headless and --quiet (skf-init-forge's alone), and with any
  of them set `orphan_auto_resolution` themselves, in place of the
  payload's, before the staged outputs fold in: when the staged
  classification lists orphans, {"action": <--orphan-action>, "source":
  "orphan-action-flag"} with --orphan-action, else {"action": "keep",
  "source": "headless-default"} with --headless, else {"action": "keep",
  "source": "quiet-default"}; null when it lists none. With none of them
  the payload's own value stands. Its `removed` and `failed` lists name
  the collections the removal deleted and the ones it could not, and each
  becomes its own warning
  (`orphan_removed: <name>`, `orphan_remove_failed: <name>`). With
  --run-dir, the staged classification supplies `count` and the staged
  removal supplies `removed` and `failed`.

  `tools_below_minimum` is skf-detect-tools.py's list of the tools below
  their minimum version, which detect-tools.json supplies. Each becomes the
  warning `tool_below_minimum: <name> <version> (minimum <minimum>)`, and
  the banner's Tool upgrades line; a tier tool among them already reads
  false under `tools`, so no envelope field changes.

  When the On Activation customization resolver was missing or failed,
  pass its one-line reason as `customization_resolver_unavailable`, or
  name the file that holds it with
  --customization-resolver-unavailable-from (emit, emit-halt, render-report
  and emit-blocked): the emitter takes that file's diagnostic as --stderr-from
  does, folded to one line (`(no error message)` for a missing or empty
  file), in place of the payload's own, so no step escapes the reason
  into JSON or a shell argument. The run then used only the skill's own
  customize.toml, and the warning tells a pipeline that the
  `_bmad/custom/` overrides were not applied. The emit-blocked payload
  takes the same key.

  The banner keys, which `render-report` reads (`emit` reads only
  "settings_yml_written", "gitignore_updated", "preferences_created" and
  "sidecar_gitignore_added", from which it derives files_written):
  "project_root" and "forge_data_folder" (resolved paths),
  "settings_yml_written" and "gitignore_updated" (bool),
  "preferences_created" and "sidecar_gitignore_added" (bool: step 2's
  seeder created preferences.yaml, and added `_bmad/_memory/` to the
  project's .gitignore),
  "settings_yml_patterns_added" and "settings_yml_patterns_removed"
  (int), "hygiene_result" ("completed|qmd_unavailable|skipped"),
  "hygiene_healthy", "hygiene_empty", "hygiene_orphaned_removed",
  "hygiene_orphaned_kept", "hygiene_stale_cleaned" and
  "ccc_registry_stale_cleaned" (int), "hygiene_empty_collections" (the
  registered QMD collections that hold no indexed files, each also the
  warning `qmd_collection_empty: <name> (<cause>)`),
  "hygiene_empty_causes" ({name: cause}, the cause one of "folder
  missing", "folder present", "folder in another project" and "folder
  unknown"; a name with no entry, or another value, reads "folder
  unknown"),
  "hygiene_pending" and "hygiene_pending_cleared" (int),
  "hygiene_pending_collections" (the classifier's `pending` names
  without its `empty` ones: registered collections Brief Skill or
  Create Skill marked `status: "pending"` still unconfirmed (no file
  count, or setup's embed
  did not finish), each also the
  warning `qmd_collection_pending: <name>`; a marked empty name is only
  on the empty lines), "hygiene_pending_cleared_collections" (the
  marks clean-stale removed, its `qmd_pending_cleared`: QMD lists files
  for them and their embed finished, so they get no warning),
  "ccc_index_deferred" (bool: --defer-index skipped a due index build),
  "ccc_index_tier_unused" (bool: at Quick or Forge, which use no ccc
  index, setup ran no ccc init and built no index),
  "ccc_index_held" (bool: an interactive run held the first index at its
  question and the user left it for later ([S]), so it stays skipped;
  --build-from clears it),
  "ccc_embedder" ({"provider", "model", "local"} or null: the embedder
  ccc indexes with; one whose provider is not sentence-transformers is
  the warning `ccc_embedder_remote: <provider> <model>` and an Embedder
  line), "ccc_index_estimate" (int or null: a first index's file count,
  on a run that builds it or leaves it for later; CCC_LARGE_INDEX_FILES
  or more is the warning `ccc_index_large: about <n> files in the first
  index, built this run` when ccc_index is "created", `..., the build
  failed this run` when it is "failed", else `..., not built yet`, and a
  First index line that says the same), "ccc_index_estimate_partial"
  (bool: the count is a lower bound, "at least <n>" instead of "about"),
  and "require_tier" (the tier --require-tier named, or null). The staged
  helper outputs supply every one of them but the two resolved paths,
  which the path options give with `config_path`: setup's
  step 4 passes no payload at all, and the orphan decision and the
  resolver reason come from the options above.

Caller does NOT need to compute warnings, tools_added/removed,
tool_versions or tier_changed: the script derives them from the inputs
above. tool_versions takes each probed tool's version, as x.y or x.y.z,
from the `tools` objects (ast_grep, gh_cli, qmd, ccc, git and uv; null
for a tool given as a bool or not given), and tier_changed is false on a
first run, whose previous_tier is null.

Setup's step 4 passes no `error`, so it is null: every halt that names a
phase emits through `emit-blocked` instead. A non-null error still
yields status 'blocked'.

skf-rename-skill. Step 2 stages skf-rewrite-skill-name.py's record as
rename-rewrite.json in the run folder. For a finished rename (`emit` with
payload `status` "success"), the emitter takes `versions_renamed` and the
summary's `versions_renamed` from the record's `renamed_versions`, and
`result_contract.outputs` from its `files_rewritten`, one {"type": "skill",
"path"} each, the path written with `/`, so no step types those values. A
payload with no `result_contract` gets none, so its result file is the
envelope (see "Result files"). No --run-dir, no record, or a record of
another shape exits 1 before any result file is written, with a message
that names the record. A dry run and a halt read no record.

CLI: the step files invoke it via `uv run`, like every sibling helper.
It imports only the standard library (dependencies = []) and must stay
that way: the setup halt contract runs `emit-blocked` for the On
Activation halts, which can fire before `uv` is proven present, under
the first of `uv run`, `python3`, `python` and `py -3` that works.

  echo '{...context payload...}' | uv run skf-emit-result-envelope.py emit
  uv run skf-emit-result-envelope.py emit --run-dir "{run_dir}" --project-root "{project-root}" --sidecar-path "{sidecar_path}" --forge-data-folder "{forge_data_folder}" --orphan-action remove --headless --customization-resolver-unavailable-from "{run_dir}/resolver.err" < /dev/null
  uv run skf-emit-result-envelope.py render-report --run-dir "{run_dir}" --project-root "{project-root}" --sidecar-path "{sidecar_path}" --forge-data-folder "{forge_data_folder}" --quiet < /dev/null
  echo '{"phase":"...","reason":"...","path":"..."}' | uv run skf-emit-result-envelope.py emit-blocked
  uv run skf-emit-result-envelope.py emit-blocked --phase "step 2:write-tools" --path "<path>" --reason "<message>" --stderr-from "{run_dir}/write-tools.err" --customization-resolver-unavailable-from "{run_dir}/resolver.err"
  uv run skf-emit-result-envelope.py emit-halt --workflow skf-rename-skill --run-dir "{run_dir}" --target stderr --phase 'execute:copy' --halt-reason 'copy-failed' --old-name "{old_name}" --stderr-from "{run_dir}/call.err" --reason - <<'SKF_REASON'
  uv run skf-emit-result-envelope.py emit-halt --workflow skf-brief-skill --run-dir "{run_dir}" --target stderr --halt-reason target-inaccessible
  echo '{"skf_setup":{...}}' | uv run skf-emit-result-envelope.py validate
  uv run skf-emit-result-envelope.py record --run-dir "{run_dir}" --warning "customization_resolver_unavailable: <reason>"
  uv run skf-emit-result-envelope.py record --run-dir "{run_dir}" --warnings-file "{run_dir}/translate.json"
  uv run skf-emit-result-envelope.py sweep-runs --run-root "{project-root}/_bmad-output/.skf-run" --prefix skf-setup-
  uv run skf-emit-result-envelope.py claim-run --run-root "{project-root}/_bmad-output/.skf-run" --prefix skf-audit-skill- --stamp "{timestamp}"

Run root hygiene (`sweep-runs`). Every workflow's run folders sit in one
run root, `_bmad-output/.skf-run/`, and BMAD keeps planning output that
belongs in git beside it in `_bmad-output/`, so the root is kept out of
git by itself, never `_bmad-output/`. Setup's On Activation runs
`sweep-runs` just before it makes its run folder, so a run's own folder
is never a candidate:

  - --run-root must name a folder called `.skf-run`; it is created when
    missing. A root that is itself a link or a junction is not followed:
    nothing is written or removed, and `gitignore` reads "kept".
  - When the root has no `.gitignore`, one holding `*` is written, which
    ignores the root's every entry, itself included (`gitignore`:
    "created"; "kept" when one exists, whatever it holds; "failed" when
    it cannot be written).
  - Each folder in the root whose name starts with --prefix (`skf-` plus
    a workflow name and a `-`) is removed when nothing in it changed for
    --days days (default 7): its own modification time and each entry's
    directly in it are all that old. A link, a junction, a file and, off
    Windows, a folder another user owns are left alone. Setup passes
    `skf-setup-`, so only Setup Forge's folders go, a halted run's
    included, which a halt keeps for diagnosis; the other workflows'
    folders are left to the workflow that made them.

  It prints one JSON object and exits 0 whatever it could not remove:
  {"status": "ok", "run_root": str, "gitignore": "created"|"kept"|"failed",
   "removed": [name, ...], "failed": [name, ...]}. A usage error (a root
  not called `.skf-run`, a prefix of another shape, --days below 1)
  exits 1 with a JSON error on stderr.

Run folders named for a second (`claim-run`). A workflow whose run folder
and report files carry the second the run started, `<YYYYMMDD-HHmmss>`,
names its run folder `<prefix><stamp>` in the run root, and two runs that
start in the same second would take one name. claim-run makes the folder
with one mkdir, which fails when the name exists, so no two runs ever hold
the same folder, and moves on to the next second's name when another run
holds it:

  - --run-root must name a folder called `.skf-run`; it is created when
    missing, as `mkdir -p` would. --prefix is `skf-` plus a workflow name
    and a `-`, as sweep-runs takes it.
  - --stamp is the `YYYYMMDD-HHmmss` the run took at activation, from
    whichever clock its workflow reads; it is tried first. When a folder
    or a file of that name exists, the stamp moves on by one second (the
    calendar's, so 20261231-235959 is followed by 20270101-000000) and
    the call tries again, up to 60 names. With no --stamp, or one that is
    not a `YYYYMMDD-HHmmss` time, the first name is the clock's, in UTC.
  - The folder name stays `<prefix><YYYYMMDD-HHmmss>`: what reads the time
    back from it (the result file stamp of a `result_stamp: "run_id"`
    workflow) reads the stamp the run kept. The run binds its timestamp
    and its run folder from the output, so every file it names from the
    timestamp is that run's alone too.

  It prints one JSON object and exits 0 when it made the folder:
  {"status": "ok", "run_dir": str, "timestamp": str, "requested": str|null}
  (`run_dir` absolute; `requested` the --stamp given, null for none). A
  usage error (a root not called `.skf-run`, a prefix of another shape)
  exits 1, and a folder it cannot make (the run root not writable, 60
  names taken) exits 2, each with a JSON error on stderr and no folder
  made.

Exit codes:
  0 success
  1 user error (bad args, malformed JSON, validation failure)
  2 internal error
"""

from __future__ import annotations

import argparse
import contextlib
import importlib.util
import json
import os
import re
import shutil
import stat
import sys
import time
from pathlib import Path

# Shipped scripts are consumer files, not a place for interpreter caches.
sys.dont_write_bytecode = True

ENVELOPE_PREFIX = "SKF_SETUP_RESULT_JSON: "
SCHEMA_FILE = Path(__file__).parent / "schemas" / "skf-setup-result-envelope.v1.json"
TOOL_KEYS = ("ast_grep", "gh_cli", "qmd", "ccc")
# The tools whose versions the envelope's tool_versions reports: the tier
# tools, then git and uv, which skf-detect-tools.py probes too.
TOOL_VERSION_KEYS = (*TOOL_KEYS, "git", "uv")
# The first x.y or x.y.z of a version line, as skf-detect-tools.py reads it.
VERSION_RE = re.compile(r"(?<![\d.])\d+\.\d+(?:\.\d+)?")
# A first ccc index of this many files or more gets the ccc_index_large warning.
CCC_LARGE_INDEX_FILES = 1000
# What applies an exclude_patterns change to an index already built: a setup
# re-run keeps an index under a day old, so only `ccc index` re-reads settings.yml.
REINDEX_ADVICE = "run `ccc index` in the project root"
# What builds an index setup left unbuilt: any ccc search refreshes the index it
# reads, so the first one builds all of it.
FIRST_SEARCH = "the first ccc search, from any SKF workflow or your own `ccc` use"
# ccc's one embedding provider that runs on this machine (skf-merge-ccc-exclusions.py).
LOCAL_EMBEDDER = "sentence-transformers"
VALID_TIERS = ("Quick", "Forge", "Forge+", "Deep")
VALID_FILES = ("forge-tier.yaml", "preferences.yaml", "settings.yml", ".gitignore", "ccc_index")
VALID_CCC_STATUS = ("fresh", "created", "failed", "none", "skipped")
# The helper outputs a skf-init-forge run stages in its run folder, each by the
# step that runs the helper; `emit` and `render-report` read them from
# --run-dir (see "skf-init-forge" in the module docstring).
STAGED_DETECT = "detect-tools.json"
STAGED_CCC = "ccc-exclusions.json"
STAGED_SEED = "seed-sidecar.json"
STAGED_CLASSIFY = "qmd-classify.json"
STAGED_REMOVE = "qmd-remove.json"
STAGED_CLEAN_STALE = "clean-stale.json"
STAGED_FILES = (STAGED_DETECT, STAGED_CCC, STAGED_SEED, STAGED_CLASSIFY, STAGED_REMOVE, STAGED_CLEAN_STALE)
# The index failure a run reports when ccc is available and step 1b staged no result.
CCC_NO_RESULT = "the ccc settings helper wrote no result"
# Why a registered QMD collection holds no indexed files, from the
# classifier's folder check, in the order the banner names them.
EMPTY_FOLDER_MISSING = "folder missing"
EMPTY_FOLDER_PRESENT = "folder present"
EMPTY_FOLDER_ELSEWHERE = "folder in another project"
EMPTY_FOLDER_UNKNOWN = "folder unknown"
EMPTY_CAUSES = (EMPTY_FOLDER_MISSING, EMPTY_FOLDER_PRESENT, EMPTY_FOLDER_ELSEWHERE, EMPTY_FOLDER_UNKNOWN)

SCHEMA_DIR = SCHEMA_FILE.parent
SETUP_WORKFLOW = "skf-init-forge"
RENAME_WORKFLOW = "skf-rename-skill"
# The `$defs` entry whose `const` holds a schema's emitter settings.
META_KEY = "skf-envelope"
META_FIELDS = ("workflow", "prefix", "wrapper", "halt_status", "exit_codes",
               "success_exit_code", "finish_halt_reasons", "result_file", "result_stamp", "halt_defaults")
SINK_DECISIONS = "headless-decisions.jsonl"
SINK_WARNINGS = "warnings.jsonl"
# The run's halt state, which emit-halt --run-dir reads (see "Run sink").
HALT_STATE = "halt-state.json"
# The envelope properties that make a halt payload give its phase and reason.
PHASED_FIELDS = ("error", "phase", "reason")
# The halt payload's own keys; each lands only where the schema has a place for it.
HALT_KEYS = ("phase", "reason", "halt_reason", "exit_code", "path", "details")
# Payload keys the emitter reads and never copies into the envelope.
PAYLOAD_ONLY_KEYS = ("result_contract", "customization_resolver_unavailable")
# The fields of a schema's `error` object a halt fills, and the halt key each reads.
ERROR_FIELDS = {"phase": "phase", "reason": "reason", "path": "path", "code": "halt_reason",
                "message": "reason", "halt_reason": "halt_reason", "exit_code": "exit_code",
                "details": "details"}
# The record fields a result_contract may leave out, taken from the payload's own.
CONTRACT_DEFAULTS = ("status", "summary")
# Every JSON Schema keyword _validate_against_schema enforces, and the ones
# it may skip: annotations, and `$defs`, which holds only the emitter's
# settings (no envelope schema has a `$ref`). An envelope schema uses no
# other keyword, so the built-in validator never passes what the schema
# forbids.
VALIDATOR_KEYWORDS = frozenset({"type", "enum", "const", "oneOf", "anyOf", "properties",
                                "additionalProperties", "required", "items", "uniqueItems",
                                "minLength", "minimum"})
ANNOTATION_KEYWORDS = frozenset({"$schema", "$id", "$defs", "title", "description", "default",
                                 "examples"})
# What str.splitlines() and some log readers break a line at, and json.dumps
# leaves raw when it keeps non-ASCII text (it escapes every control character).
RAW_LINE_BREAKS = ("\x85", "\u2028", "\u2029")
_MISSING = object()


def _die(code: int, message: str) -> None:
    print(json.dumps({"status": "error", "message": message}), file=sys.stderr)
    sys.exit(code)


def _read_stdin_json(label: str) -> dict:
    raw = sys.stdin.read()
    if not raw.strip():
        _die(1, f"{label}: empty stdin (expected JSON payload)")
    try:
        return json.loads(raw)
    except json.JSONDecodeError as e:
        _die(1, f"{label}: invalid JSON on stdin: {e}")


def _read_setup_payload(label: str):
    """skf-init-forge's `emit` and `render-report` payload: `{}` for an empty stdin or a terminal.

    The staged helper outputs and the options carry every value a setup
    run reports, so report.md passes no payload; a terminal is never read,
    so a call with nothing redirected does not wait for input.
    """
    try:
        terminal = sys.stdin is None or sys.stdin.isatty()
    except (OSError, ValueError):
        terminal = True
    if terminal:
        return {}
    raw = sys.stdin.read()
    if not raw.strip():
        return {}
    try:
        return json.loads(raw)
    except json.JSONDecodeError as e:
        _die(1, f"{label}: invalid JSON on stdin: {e}")


# ─── derive helpers ─────────────────────────────────────────────────────────


def _normalize_tools(maybe_tools) -> dict:
    """Coerce either {key: bool} or {key: {available: bool}} into {key: bool}.

    skf-detect-tools.py emits the second shape; some callers will pass the
    first. Tolerate both for robustness; missing keys default to False.
    """
    if maybe_tools is None:
        return {k: False for k in TOOL_KEYS}
    out = {}
    for k in TOOL_KEYS:
        v = maybe_tools.get(k)
        if isinstance(v, dict):
            out[k] = bool(v.get("available", False))
        else:
            out[k] = bool(v)
    return out


def _bare_version(text) -> str | None:
    """The first x.y or x.y.z in a probe's version line (`gh version 2.91.0 (2026-04-22)`: 2.91.0), or None."""
    match = VERSION_RE.search(text) if isinstance(text, str) else None
    return match.group(0) if match else None


def _tool_versions(maybe_tools) -> dict:
    """{key: bare version or None} for each TOOL_VERSION_KEYS tool, from skf-detect-tools.py's probes.

    A tool given as a bool (a hand-built payload) or not given has none.
    A tool below its minimum still has its version, though it reads false
    under `tools`.
    """
    tools = maybe_tools if isinstance(maybe_tools, dict) else {}
    return {key: _bare_version(_dict(tools.get(key)).get("version")) for key in TOOL_VERSION_KEYS}


def _embedder_text(embedder: dict) -> str:
    """A non-local ccc embedder as `<provider> <model>`, the model left out when the settings name none."""
    return " ".join(str(part) for part in (embedder.get("provider") or "litellm", embedder.get("model")) if part)


def _remote_embedder(payload: dict) -> dict | None:
    """The staged ccc embedder when it is not ccc's local sentence-transformers one, else None."""
    embedder = payload.get("ccc_embedder")
    if isinstance(embedder, dict) and embedder.get("provider") != LOCAL_EMBEDDER:
        return embedder
    return None


def _large_first_index(payload: dict) -> str | None:
    """The first index's size in words ("about <n>", or "at least <n>" for a
    lower bound) when its estimated file count is CCC_LARGE_INDEX_FILES or more, else None."""
    estimate = payload.get("ccc_index_estimate")
    if isinstance(estimate, int) and not isinstance(estimate, bool) and estimate >= CCC_LARGE_INDEX_FILES:
        return f"{'at least' if payload.get('ccc_index_estimate_partial') is True else 'about'} {estimate}"
    return None


# How the first index ended, in the ccc_index_large warning, by ccc_index status.
FIRST_INDEX_OUTCOME = {"created": "built this run", "failed": "the build failed this run"}


def _compute_tool_deltas(current: dict, previous) -> tuple[list[str], list[str]]:
    """Return (added, removed) tool-key lists, sorted for determinism.

    First-run convention (previous is None or empty): added = currently
    available tools; removed = []. Matches the documented step 4 §4 rule.
    """
    cur = _normalize_tools(current)
    if not previous:
        added = sorted(k for k, v in cur.items() if v)
        return added, []
    prev = _normalize_tools(previous)
    added = sorted(k for k in TOOL_KEYS if cur[k] and not prev[k])
    removed = sorted(k for k in TOOL_KEYS if prev[k] and not cur[k])
    return added, removed


def _resolver_warning(payload: dict) -> list[str]:
    """The customization_resolver_unavailable warning, when the payload reports one.

    Every workflow's On Activation runs skf-resolve-customization.py, which
    runs BMAD core's resolve_customization.py. When SKF's script is missing,
    core's is missing and an override file would be skipped, either script
    fails, or a core before 6.11.0 would read another folder's overrides,
    the run falls back to the skill's own customize.toml, so the team and
    user overrides under `_bmad/custom/` silently do nothing; the payload
    key carries the reason, whatever its words, so the envelope says so.
    """
    reason = payload.get("customization_resolver_unavailable")
    if not reason:
        return []
    text = reason.strip() if isinstance(reason, str) else ""
    return [f"customization_resolver_unavailable: {text or '<unknown>'}"]


def _assemble_warnings(payload: dict) -> list[str]:
    """Fold every documented warning source into the envelope's warnings array.

    Matches the field-rules block in step 4 §4; pipelines should only need
    to consult `warnings` to surface non-fatal issues.
    """
    warnings: list[str] = _resolver_warning(payload)
    if payload.get("tier_override_invalid"):
        bad = payload.get("tier_override_invalid_value")
        suggestion = payload.get("tier_override_invalid_suggestion")
        bad_text = bad if bad is not None else "<unknown>"
        if suggestion:
            warnings.append(f"tier_override_invalid: {bad_text} (did you mean {suggestion}?)")
        else:
            warnings.append(f"tier_override_invalid: {bad_text}")
    if payload.get("tier_override_unsafe"):
        missing = payload.get("tier_override_unsafe_missing", []) or []
        warnings.append(f"tier_override_unsafe: missing {', '.join(missing) if missing else '<none>'}")
    for w in payload.get("ccc_exclusion_warnings", []) or []:
        warnings.append(str(w))
    for p in payload.get("ccc_registry_stale_removed", []) or []:
        warnings.append(f"ccc_registry_stale_removed: {p}")
    if payload.get("qmd_status") == "daemon_stopped":
        warnings.append("qmd_daemon_stopped")
    # The banner's `ccc doctor` line, for a run that shows no banner: the ccc index fails until it is resolved.
    if _normalize_tools(payload.get("tools"))["ccc"] and _ccc_daemon(payload) == "error":
        warnings.append("ccc_daemon_error")
    # A registered collection QMD lists with no file answers no search; its
    # folder's cause says whether re-indexing can refill it.
    causes = _dict(payload.get("hygiene_empty_causes"))
    for name in _strings(payload.get("hygiene_empty_collections")):
        warnings.append(f"qmd_collection_empty: {name} ({_empty_cause(causes, name)})")
    # A collection Brief Skill or Create Skill marked pending that neither its listing nor
    # setup's embed confirmed may answer no search until re-embedded; a cleared mark is no anomaly.
    for name in _strings(payload.get("hygiene_pending_collections")):
        warnings.append(f"qmd_collection_pending: {name}")
    for tool in _objects(payload.get("tools_below_minimum")):
        warnings.append(f"tool_below_minimum: {_tool_name(tool)} {tool.get('version')} "
                        f"(minimum {tool.get('minimum')})")
    failure_reason = payload.get("ccc_indexing_failed_reason")
    if failure_reason:
        warnings.append(f"ccc_indexing_failed: {failure_reason}")
    # Code can leave the machine whenever ccc indexes with a LiteLLM model.
    embedder = _remote_embedder(payload)
    if embedder is not None:
        warnings.append(f"ccc_embedder_remote: {_embedder_text(embedder)}")
    large = _large_first_index(payload)
    if large is not None:
        outcome = FIRST_INDEX_OUTCOME.get(_dict(payload.get("ccc_index")).get("status"), "not built yet")
        warnings.append(f"ccc_index_large: {large} files in the first index, {outcome}")
    if payload.get("require_tier_satisfied") is False:
        missing = payload.get("require_tier_failure_missing", []) or []
        warnings.append(
            f"require_tier_failed: missing {', '.join(missing) if missing else '<none>'}"
        )
    orphan = payload.get("orphan_auto_resolution")
    if isinstance(orphan, dict) and orphan.get("action"):
        action = str(orphan.get("action"))
        count = orphan.get("count", 0)
        source = str(orphan.get("source", "headless-default"))
        warnings.append(
            f"orphan_auto_resolution: {action} {count} orphaned collection(s) "
            f"(non-interactive, {source})"
        )
        # A removal nobody confirmed names each collection it deleted, and
        # each it could not, so the audit trail says what to rebuild.
        warnings += [f"orphan_removed: {name}" for name in _strings(orphan.get("removed"))]
        warnings += [f"orphan_remove_failed: {name}" for name in _strings(orphan.get("failed"))]
    return warnings


def _ccc_daemon(payload: dict):
    """The ccc daemon's state detect-tools reported (healthy, error, ...), or None."""
    return _dict(_dict(payload.get("tools")).get("ccc")).get("daemon")


def _dict(value) -> dict:
    return value if isinstance(value, dict) else {}


def _strings(value) -> list[str]:
    return [str(item) for item in value] if isinstance(value, list) else []


def _objects(value) -> list[dict]:
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def _empty_cause(causes: dict, name: str) -> str:
    """The cause `hygiene_empty_causes` gives an empty collection: "folder unknown" for none or any other value."""
    cause = causes.get(name)
    return cause if cause in EMPTY_CAUSES else EMPTY_FOLDER_UNKNOWN


def _tool_name(tool: dict) -> str:
    """A tools_below_minimum entry's name, as the docs write it."""
    return str(tool.get("name") or tool.get("tool"))


def _normalize_files_written(maybe_files) -> list[str]:
    """Accept either a list of names or a dict {name: bool}; emit sorted-canonical list."""
    if maybe_files is None:
        return []
    if isinstance(maybe_files, dict):
        names = [k for k, v in maybe_files.items() if v]
    elif isinstance(maybe_files, list):
        names = [str(x) for x in maybe_files]
    else:
        _die(1, f"files_written must be list or dict, got {type(maybe_files).__name__}")
    # Filter to documented names only; preserve canonical order rather than
    # caller-provided order so two callers with the same files get byte-identical
    # output.
    return [name for name in VALID_FILES if name in names]


def _files_written(payload: dict, error) -> list[str]:
    """files_written as the payload gives it, else derived from the run's flags.

    A finished run always wrote forge-tier.yaml; preferences.yaml counts
    when step 2's seeder created it, settings.yml when settings_yml_written
    says so, .gitignore when the seeder or `ccc init` added a line to it,
    and the ccc index when its status is "created". An envelope with an
    error reports no file.
    """
    if "files_written" in payload:
        return _normalize_files_written(payload["files_written"])
    if error is not None:
        return []
    return _normalize_files_written({
        "forge-tier.yaml": True,
        "preferences.yaml": payload.get("preferences_created") is True,
        "settings.yml": payload.get("settings_yml_written") is True,
        ".gitignore": payload.get("sidecar_gitignore_added") is True or payload.get("gitignore_updated") is True,
        "ccc_index": _dict(payload.get("ccc_index")).get("status") == "created",
    })


def _normalize_ccc_index(maybe_idx) -> dict:
    """Coerce caller's ccc_index dict to the envelope shape (drops extras)."""
    if maybe_idx is None:
        return {"status": "none", "indexed_path": None, "file_count": None}
    return {
        "status": maybe_idx.get("status", "none"),
        "indexed_path": maybe_idx.get("indexed_path"),
        "file_count": maybe_idx.get("file_count"),
    }


def _normalize_error(maybe_error) -> dict | None:
    if maybe_error is None:
        return None
    if not isinstance(maybe_error, dict):
        _die(1, f"error must be null or object, got {type(maybe_error).__name__}")
    required = {"phase", "path", "reason"}
    missing = required - set(maybe_error.keys())
    if missing:
        _die(1, f"error object missing required keys: {sorted(missing)}")
    return {
        "phase":  str(maybe_error["phase"]),
        "path":   str(maybe_error["path"]),
        "reason": str(maybe_error["reason"]),
    }


# ─── envelope assembly ──────────────────────────────────────────────────────


def assemble_envelope(payload: dict) -> dict:
    """Build the canonical envelope from a context payload. Pure function."""
    tier = payload.get("tier")
    if tier not in VALID_TIERS:
        _die(1, f"tier must be one of {VALID_TIERS}, got {tier!r}")

    previous_tier = payload.get("previous_tier")
    if previous_tier is not None and previous_tier not in VALID_TIERS:
        _die(1, f"previous_tier must be one of {VALID_TIERS} or null, got {previous_tier!r}")
    tier_changed = previous_tier is not None and previous_tier != tier

    tools = _normalize_tools(payload.get("tools"))
    tools_added, tools_removed = _compute_tool_deltas(
        payload.get("tools"), payload.get("previous_tools")
    )

    config_path = payload.get("config_path")
    if not isinstance(config_path, str) or not config_path:
        _die(1, "config_path must be a non-empty string")

    ccc_index = _normalize_ccc_index(payload.get("ccc_index"))
    if ccc_index["status"] not in VALID_CCC_STATUS:
        _die(1, f"ccc_index.status must be one of {VALID_CCC_STATUS}, got {ccc_index['status']!r}")

    require_tier_satisfied = payload.get("require_tier_satisfied")
    if require_tier_satisfied is not None and not isinstance(require_tier_satisfied, bool):
        _die(1, f"require_tier_satisfied must be bool or null, got {type(require_tier_satisfied).__name__}")

    error = _normalize_error(payload.get("error"))
    status = _compute_status(error, require_tier_satisfied)

    return {
        "skf_setup": {
            "status": status,
            "tier": tier,
            "previous_tier": previous_tier,
            "tier_changed": tier_changed,
            "tools": tools,
            "tools_added": tools_added,
            "tools_removed": tools_removed,
            "tool_versions": _tool_versions(payload.get("tools")),
            "config_path": config_path,
            "ccc_index": ccc_index,
            "files_written": _files_written(payload, error),
            "tier_override_active": bool(payload.get("tier_override_active", False)),
            "tier_override_invalid": bool(payload.get("tier_override_invalid", False)),
            "require_tier_satisfied": require_tier_satisfied,
            "warnings": _assemble_warnings(payload),
            "error": error,
        }
    }


def _compute_status(error: dict | None, require_tier_satisfied) -> str:
    """Derive the single-field status from error + require_tier_satisfied.

    - 'blocked'      when error is non-null: a halt produced the envelope,
                     and error.phase names it (a write failure is
                     'step 2:write-tools' or 'step 2:forge-data-dir')
    - 'tier_failure' when require_tier_satisfied is False
    - 'success'      otherwise

    Both envelope builders derive status here, so every value it returns
    is one the schema's status enum lists.
    """
    if error is not None:
        return "blocked"
    if require_tier_satisfied is False:
        return "tier_failure"
    return "success"


def emit_envelope_line(envelope: dict) -> str:
    """Serialize the envelope as one prefixed line. No embedded newlines, sort_keys=True for determinism.

    The body keeps non-ASCII text raw, except the RAW_LINE_BREAKS, which only
    a string can hold and which are escaped there so the line stays one line.
    """
    body = json.dumps(envelope, separators=(",", ":"), sort_keys=True, ensure_ascii=False)
    for char in RAW_LINE_BREAKS:
        body = body.replace(char, f"\\u{ord(char):04x}")
    if "\n" in body:
        _die(2, "envelope serialization produced embedded newline (should be impossible)")
    return ENVELOPE_PREFIX + body


# ─── skf-init-forge: staged helper outputs ───────────────────────────────────────


def read_staged(run_dir: Path | None) -> dict:
    """The helper outputs a setup run staged in its run folder, by file name.

    Each value is the helper's JSON object, or None when the file holds
    none: the helper exited non-zero, so its redirected stdout stayed
    empty. A file that is absent is left out: its step never ran the
    helper (step 1b runs none without ccc, and step 3 none below Deep tier
    without ccc), or, for ccc-exclusions.json, the helper wrote nothing
    (fold_staged).
    """
    staged: dict = {}
    if run_dir is None:
        return staged
    for name in STAGED_FILES:
        try:
            # utf-8-sig: a shell that writes a byte-order mark still stages JSON.
            text = (run_dir / name).read_text(encoding="utf-8-sig")
        except FileNotFoundError:
            continue
        except (OSError, UnicodeDecodeError):
            text = ""
        try:
            value = json.loads(text) if text.strip() else None
        except json.JSONDecodeError:
            value = None
        staged[name] = value if isinstance(value, dict) else None
    return staged


def _fold_empty_causes(classified: dict, empty: list[str]) -> dict[str, str]:
    """{name: cause} for each empty collection, read from the classifier's folder check.

    A name with no Path (qmd could not show it, or an older classifier
    staged no `empty_paths`) is "folder unknown". A Path outside the
    project is another project's, whether or not it still exists, so that
    cause wins over a missing folder.
    """
    paths = _dict(classified.get("empty_paths"))
    missing = set(_strings(classified.get("empty_folder_missing")))
    elsewhere = set(_strings(classified.get("empty_outside_project")))
    causes = {}
    for name in empty:
        path = paths.get(name)
        if not isinstance(path, str) or not path:
            causes[name] = EMPTY_FOLDER_UNKNOWN
        elif name in elsewhere:
            causes[name] = EMPTY_FOLDER_ELSEWHERE
        elif name in missing:
            causes[name] = EMPTY_FOLDER_MISSING
        else:
            causes[name] = EMPTY_FOLDER_PRESENT
    return causes


def fold_staged(payload: dict, staged: dict) -> dict:
    """The setup payload with the fields each staged helper output is the source of.

    A staged output replaces the payload's own value of every field it
    holds: the step files no longer type those values, so the helper's are
    the ones that count.

      detect-tools.json   tier, previous_tier, tools, previous_tools, the
                          tier_override_* and require_tier* fields,
                          qmd_status and tools_below_minimum
      ccc-exclusions.json settings_yml_written, settings_yml_patterns_added
                          and _removed, gitignore_updated,
                          ccc_exclusion_warnings (each entry verbatim),
                          ccc_index, ccc_indexing_failed_reason and
                          ccc_index_deferred (index_action "defer"),
                          ccc_index_tier_unused (index_action "none"
                          or "tier": --tier Quick or Forge),
                          ccc_index_held (its `index_held`); a file
                          that holds the helper's error, or no JSON
                          object, reads as nothing written and the index
                          failed, with the error as its reason, and so
                          does no file at all when detect-tools.json
                          reports ccc available (step 1b ran the helper)
                          ccc_embedder (its `embedder`: the provider and
                          model ccc indexes with), ccc_index_estimate
                          (its `index_estimate`, a first index's file
                          count), both null when it failed, and
                          ccc_index_estimate_partial
      seed-sidecar.json   preferences_created (its `preferences` is
                          "created") and sidecar_gitignore_added (its
                          `gitignore` is "added"); both false when the
                          file holds no JSON object (the seeder failed)
      qmd-classify.json   hygiene_result ("completed", or "qmd_unavailable"
                          when the classifier failed), hygiene_healthy,
                          hygiene_empty and hygiene_empty_collections
                          (its `empty` names, each a `qmd_collection_empty:
                          <name> (<cause>)` warning; 0 and none when the
                          classifier failed), hygiene_empty_causes (each
                          empty name's cause, from its folder check: no
                          `empty_paths` entry is "folder unknown", else
                          a name in `empty_outside_project` is "folder in
                          another project", else one in
                          `empty_folder_missing` is "folder missing",
                          else "folder present"; {} when the classifier
                          failed), hygiene_pending and
                          hygiene_pending_collections (its `pending`
                          names not in `empty`, each a
                          `qmd_collection_pending: <name>` warning; 0 and
                          none when the classifier failed or wrote no
                          `pending` list), hygiene_orphaned_kept (every
                          orphan, while no removal ran) and
                          orphan_auto_resolution's count
      qmd-remove.json     hygiene_orphaned_removed, hygiene_orphaned_kept
                          (the orphans the removal could not delete) and
                          orphan_auto_resolution's removed and failed
      clean-stale.json    hygiene_pending_cleared and
                          hygiene_pending_cleared_collections (its
                          `qmd_pending_cleared`, the marks it removed: 0
                          and none when it failed or wrote no such list),
                          hygiene_stale_cleaned, ccc_registry_stale_cleaned
                          and ccc_registry_stale_removed (none when it failed)
    """
    out = dict(payload)
    detect = staged.get(STAGED_DETECT)
    if detect is not None:
        tier, prior = _dict(detect.get("tier")), _dict(detect.get("prior"))
        required, tools = _dict(detect.get("require_tier")), _dict(detect.get("tools"))
        out.update({
            "tier": tier.get("calculated"),
            "previous_tier": prior.get("previous_tier"),
            "tools": tools,
            "previous_tools": prior.get("previous_tools") or None,
            "tier_override_active": tier.get("override_applied") is True,
            "tier_override_invalid": tier.get("override_invalid") is True,
            "tier_override_invalid_value": tier.get("override_invalid_value"),
            "tier_override_invalid_suggestion": tier.get("override_invalid_suggestion"),
            "tier_override_unsafe": tier.get("override_unsafe") is True,
            "tier_override_unsafe_missing": _strings(tier.get("override_unsafe_missing")),
            "require_tier": required.get("requested"),
            "require_tier_satisfied": required.get("satisfied"),
            "require_tier_failure_missing": _strings(required.get("missing_tools")),
            "qmd_status": _dict(tools.get("qmd")).get("status"),
            "tools_below_minimum": _objects(detect.get("tools_below_minimum")),
        })
    if STAGED_CCC in staged:
        result = _dict(staged[STAGED_CCC])
        ok = result.get("status") == "ok"
        out.update({
            "settings_yml_written": ok and result.get("written") is True,
            "settings_yml_patterns_added": _count(result.get("patterns_added")) if ok else 0,
            "settings_yml_patterns_removed": _count(result.get("patterns_removed")) if ok else 0,
            "gitignore_updated": ok and result.get("gitignore_updated") is True,
            "ccc_exclusion_warnings": _strings(result.get("warnings")) if ok else [],
            "ccc_index_deferred": ok and result.get("index_action") == "defer",
            "ccc_index_tier_unused": ok and result.get("index_action") in ("none", "tier"),
            "ccc_index_held": ok and result.get("index_held") is True,
            "ccc_embedder": _dict(result.get("embedder")) or None if ok else None,
            "ccc_index_estimate": result.get("index_estimate") if ok else None,
            "ccc_index_estimate_partial": ok and result.get("index_estimate_partial") is True,
        })
        index = _dict(result.get("index"))
        if not ok:
            out["ccc_index"] = {"status": "failed", "indexed_path": None, "file_count": None}
            out["ccc_indexing_failed_reason"] = (result.get("message")
                                                 or "the ccc settings helper returned no result")
        elif index:
            out["ccc_index"] = {key: index.get(key) for key in ("status", "indexed_path", "file_count")}
            out["ccc_indexing_failed_reason"] = index.get("failed_reason")
    elif detect is not None and _dict(_dict(detect.get("tools")).get("ccc")).get("available") is True:
        # Step 1b ran the helper, which wrote nothing: a usage error, or a
        # call its host stopped before the first write.
        out["ccc_index"] = {"status": "failed", "indexed_path": None, "file_count": None}
        out["ccc_indexing_failed_reason"] = CCC_NO_RESULT
    if STAGED_SEED in staged:
        seeded = _dict(staged[STAGED_SEED])
        out["preferences_created"] = seeded.get("preferences") == "created"
        out["sidecar_gitignore_added"] = seeded.get("gitignore") == "added"
    orphaned = _strings(_dict(staged.get(STAGED_CLASSIFY)).get("orphaned"))
    resolution = out.get("orphan_auto_resolution")
    if STAGED_CLASSIFY in staged:
        classified = _dict(staged[STAGED_CLASSIFY])
        healthy = classified.get("healthy")
        completed = isinstance(healthy, list)
        empty = _strings(classified.get("empty")) if completed else []
        out["hygiene_result"] = "completed" if completed else "qmd_unavailable"
        out["hygiene_healthy"] = len(healthy) if completed else 0
        out["hygiene_empty"], out["hygiene_empty_collections"] = len(empty), empty
        out["hygiene_empty_causes"] = _fold_empty_causes(classified, empty)
        # A marked collection with no file is reported as empty alone: re-embedding cannot help it.
        pending = ([name for name in _strings(classified.get("pending")) if name not in empty]
                   if completed else [])
        out["hygiene_pending"], out["hygiene_pending_collections"] = len(pending), pending
        out["hygiene_orphaned_removed"], out["hygiene_orphaned_kept"] = 0, len(orphaned)
        if isinstance(resolution, dict) and "count" not in resolution:
            resolution = {**resolution, "count": len(orphaned)}
    if STAGED_REMOVE in staged:
        removal = staged[STAGED_REMOVE]
        removed = _strings(_dict(removal).get("removed"))
        # A removal that printed nothing deleted nothing anyone can name.
        failed = _strings(removal.get("failed")) if removal is not None else orphaned
        out["hygiene_orphaned_removed"], out["hygiene_orphaned_kept"] = len(removed), len(failed)
        if isinstance(resolution, dict):
            resolution = {**resolution, "removed": removed, "failed": failed}
    if isinstance(resolution, dict):
        out["orphan_auto_resolution"] = resolution
    if STAGED_CLEAN_STALE in staged:
        cleaned = _dict(staged[STAGED_CLEAN_STALE])
        pruned = _strings(cleaned.get("ccc_removed"))
        # What the registry write removed: a clean-stale that failed cleared none.
        unmarked = _strings(cleaned.get("qmd_pending_cleared"))
        out["hygiene_pending_cleared"], out["hygiene_pending_cleared_collections"] = len(unmarked), unmarked
        out["hygiene_stale_cleaned"] = len(_strings(cleaned.get("qmd_removed")))
        out["ccc_registry_stale_cleaned"] = len(pruned)
        out["ccc_registry_stale_removed"] = pruned
    return out


# ─── skf-init-forge: the run's paths ─────────────────────────────────────────────


def setup_paths(project_root: str | None, sidecar_path: str | None, forge_data_folder: str | None) -> dict:
    """project_root, config_path and forge_data_folder from the path options.

    --sidecar-path and --forge-data-folder take the folders setup's On
    Activation bound from skf-preflight.py (its sidecar_path_resolved and
    forge_data_folder_resolved), so the emitter resolves no config
    value itself and cannot drift from preflight's rules. Each path is
    written with `/`: the project root resolved, the forge-tier.yaml in the
    sidecar folder, and the forge data folder (left out when empty). A
    relative folder is joined to the project root. {} without
    --project-root.
    """
    if project_root is None:
        if sidecar_path is not None or forge_data_folder is not None:
            _die(1, "--sidecar-path and --forge-data-folder need --project-root")
        return {}
    root = Path(project_root).resolve()
    paths = {"project_root": root.as_posix()}

    def folder(value: str) -> Path:
        path = Path(value)
        return path if path.is_absolute() else root / path

    if sidecar_path is not None:
        if not sidecar_path.strip():
            _die(1, "--sidecar-path must be non-empty")
        paths["config_path"] = (folder(sidecar_path) / "forge-tier.yaml").as_posix()
    if forge_data_folder and forge_data_folder.strip():
        paths["forge_data_folder"] = folder(forge_data_folder).as_posix()
    return paths


# The orphan decision's `source` for each non-interactive case (auto-index.md §3).
ORPHAN_FLAG_SOURCE, HEADLESS_SOURCE, QUIET_SOURCE = "orphan-action-flag", "headless-default", "quiet-default"


def orphan_decision(staged: dict, orphan_action: str | None, headless: bool, quiet: bool) -> dict | None:
    """The step 3 orphan decision, from the flags that resolved it without a prompt.

    Null when the staged classification lists no orphan: no gate fired.
    Otherwise --orphan-action's value, else the default keep of a headless
    run, else that of a --quiet run. fold_staged adds the count, and after
    a removal the collections removed and not removed.
    """
    if not _strings(_dict(staged.get(STAGED_CLASSIFY)).get("orphaned")):
        return None
    if orphan_action:
        return {"action": orphan_action, "source": ORPHAN_FLAG_SOURCE}
    return {"action": "keep", "source": HEADLESS_SOURCE if headless else QUIET_SOURCE}


def setup_payload(payload: dict, staged: dict, orphan: tuple | None, project_root: str | None,
                  sidecar_path: str | None, forge_data_folder: str | None) -> dict:
    """A finished setup run's payload, as `emit` and `render-report` fold it.

    `orphan` is (--orphan-action, --headless, --quiet) when any of them was
    given: the decision they make replaces the payload's own
    orphan_auto_resolution before fold_staged adds its count and names.
    Then the staged helper outputs, then the paths the options give.
    """
    if orphan is not None:
        payload = {**payload, "orphan_auto_resolution": orphan_decision(staged, *orphan)}
    return {**fold_staged(payload, staged), **setup_paths(project_root, sidecar_path, forge_data_folder)}


# ─── skf-init-forge: FORGE STATUS banner ─────────────────────────────────────────


BANNER_RULE = "═" * 39
# The name the banner gives each tool key.
TOOL_NAMES = {"ast_grep": "ast-grep", "gh_cli": "gh", "qmd": "qmd", "ccc": "ccc"}
# tier-rules.md sits in shared/references/, beside this script's folder, in
# the source tree (skills/bmod-skf/scripts/shared/) and in an installed project (_bmad/skf/scripts/shared/).
TIER_RULES_FILE = Path(__file__).resolve().parent / "shared" / "references" / "tier-rules.md"
# Each tier-rules.md heading the banner reads, and the key its copy goes under.
TIER_RULES_HEADINGS = {"Quick Tier": "Quick", "Forge Tier": "Forge", "Forge+ Tier": "Forge+",
                       "Deep Tier": "Deep", "Upgrade": "upgrade", "Downgrade": "downgrade",
                       "Same": "same"}
NEXT_STEPS = (
    "  Next: the fastest start is `@Ferris forge-auto <repo-or-doc-url>`: one command auto-scopes, "
    "briefs, compiles, tests at a 90% quality gate, and exports a verified skill with zero "
    "configuration. Prefer to scope by hand? `/skf-brief-skill` scopes your first compilation "
    "target, or `/skf-quick-skill` is a fast template-driven path. Already have a skill? "
    "`/skf-audit-skill` drift-checks an existing skill against current sources."
)


def load_tier_rules(path: Path) -> dict:
    """The tier descriptions and re-run messages of tier-rules.md, by key.

    Each is the first non-blank line under its `### <heading>`, without its
    surrounding double quotes, so the banner's tier wording lives in that
    one file.
    """
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:
        _die(1, f"render-report: cannot read the tier copy {path.as_posix()}: {e}")
    copy: dict[str, str] = {}
    key = None
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("#"):
            key = TIER_RULES_HEADINGS.get(stripped[4:].strip()) if stripped.startswith("### ") else None
        elif key and stripped:
            if len(stripped) > 1 and stripped[0] == stripped[-1] == '"':
                stripped = stripped[1:-1]
            copy.setdefault(key, stripped)
            key = None
    missing = [heading for heading, name in TIER_RULES_HEADINGS.items() if name not in copy]
    if missing:
        _die(1, f"render-report: {path.as_posix()} has no copy under: {', '.join(missing)}")
    return copy


def _count(value) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else 0


def _names(keys) -> str:
    return ", ".join(TOOL_NAMES.get(key, key) for key in keys)


def _tool_line(key: str, probe, ccc_daemon) -> str:
    """One Tools Detected line: the tool and its version, the probe's version
    line without the tool's name or a leading "version" (gh prints
    `gh version 2.91.0 (...)`). ccc also shows its daemon; its version is the
    one `ccc version` printed, or for a ccc too old for that command the one
    `uv tool list` gave, when uv installed it."""
    name = TOOL_NAMES[key]
    version = str(_dict(probe).get("version") or "").strip()
    for word in (name, "version"):
        if version.lower().startswith(word + " "):
            version = version[len(word) + 1:].lstrip()
    line = f"  - {name} {version}" if version else f"  - {name}"
    return f"{line} (daemon {ccc_daemon})" if key == "ccc" and ccc_daemon else line


def _upgrade_line(tool: dict) -> str:
    """One Tool upgrades line: the version found, the minimum, how to upgrade
    and, for a tier tool, the tier it counts toward once upgraded."""
    line = f"- Upgrade {_tool_name(tool)} {tool.get('version')} to {tool.get('minimum')} or newer"
    if tool.get("upgrade"):
        line += f" ({tool['upgrade']})"
    return line + (f" to use the {tool['tier']} tier" if tool.get("tier") else "")


# The workflow that registers, and marks pending, each kind of forge collection.
_PENDING_WRITERS = (("-brief", "/skf-brief-skill"), (("-temporal", "-docs", "-extraction"), "/skf-create-skill"))


def _rerun_advice(names: list[str]) -> str:
    """"run /skf-brief-skill again for a-brief, or /skf-create-skill again for
    b-temporal": the workflow to run again for each pending collection, by its
    suffix, in the order they first appear. A name with no forge suffix gets
    "the workflow that registered it"."""
    groups: dict[str, list[str]] = {}
    for name in names:
        writer = next((w for suffix, w in _PENDING_WRITERS if name.endswith(suffix)),
                      "the workflow that registered it")
        groups.setdefault(writer, []).append(name)
    return "run " + ", or ".join(f"{writer} again for {', '.join(group)}" for writer, group in groups.items())


def _empty_lines(payload: dict) -> list[str]:
    """The QMD Registry lines for the registered collections that hold no indexed files.

    The count and every name, then one line per cause a name has, in the
    order of EMPTY_CAUSES. Only a folder that is still there may be
    re-indexed, and another project's collection gets no advice at all:
    QMD's index is shared, so the project that owns the folder decides.
    """
    empty = _strings(payload.get("hygiene_empty_collections"))
    causes = _dict(payload.get("hygiene_empty_causes"))
    named = {cause: ", ".join(name for name in empty if _empty_cause(causes, name) == cause)
             for cause in EMPTY_CAUSES}
    lines = [f"{_count(payload.get('hygiene_empty'))} registered collection(s) hold no indexed files, so "
             f"Deep-tier searches find nothing in them: {', '.join(empty)}"]
    if named[EMPTY_FOLDER_MISSING]:
        lines.append(f"Folder missing: {named[EMPTY_FOLDER_MISSING]}. Re-indexing cannot refill a collection "
                     "whose folder is gone: run `qmd collection remove <name>` for each, and the next "
                     "Deep-tier setup drops its registry entry")
    if named[EMPTY_FOLDER_PRESENT]:
        lines.append(f"Folder present: {named[EMPTY_FOLDER_PRESENT]}. When the folder holds files its pattern "
                     "matches (as after a reset index), run `qmd update` (it re-indexes every "
                     "collection on this machine and empties any whose folder is gone), then "
                     "`qmd embed -c <name>`; when it holds none, run `qmd collection remove <name>`")
    if named[EMPTY_FOLDER_ELSEWHERE]:
        lines.append(f"Folder in another project: {named[EMPTY_FOLDER_ELSEWHERE]}. QMD's index is shared by "
                     "every project on this machine, so setup leaves them to the project that owns the folder")
    if named[EMPTY_FOLDER_UNKNOWN]:
        lines.append(f"Folder unknown: {named[EMPTY_FOLDER_UNKNOWN]}. `qmd collection show <name>` gives each "
                     "one's folder. When that folder is gone or holds no file its pattern matches, "
                     "re-indexing cannot refill it: run `qmd collection remove <name>`, and the next "
                     "Deep-tier setup drops its registry entry")
        lines.append("When the folder does hold such files, run `qmd update` (it re-indexes every "
                     "collection on this machine and empties any whose folder is gone), then "
                     "`qmd embed -c <name>`")
    return [f"  {line}" for line in lines]


def _tier_change_message(copy: dict, previous: str, current: str, added, removed) -> str:
    """tier-rules.md's upgrade or downgrade message, filled in.

    With no tool to name (a tier_override moved the tier), the message
    stops after its first sentence.
    """
    upgrade = VALID_TIERS.index(current) > VALID_TIERS.index(previous)
    message = copy["upgrade" if upgrade else "downgrade"]
    if not (added if upgrade else removed):
        head, sep, _ = message.partition("{current}.")
        message = head + sep
    return (message.replace("{previous}", previous).replace("{current}", current)
            .replace("{newly available tool(s)}", _names(added)).replace("{tool}", _names(removed)))


def render_report(payload: dict, copy: dict) -> list[str]:
    """The FORGE STATUS banner of a finished setup run, one string per line.

    Each `{if ...}` condition of the banner template is one test below, on
    the payload (with the staged helper outputs folded in) and the envelope
    fields derived from it; the tests keep the template. The lines are
    English; the step translates them.
    """
    inner = assemble_envelope(payload)["skf_setup"]
    tier, previous, tools = inner["tier"], inner["previous_tier"], inner["tools"]
    added, removed, changed = inner["tools_added"], inner["tools_removed"], inner["tier_changed"]
    index = inner["ccc_index"]["status"]
    probes = _dict(payload.get("tools"))
    ccc_daemon = _ccc_daemon(payload)
    root = str(payload.get("project_root") or "{project-root}").rstrip("/\\")
    hygiene = payload.get("hygiene_result")
    settings_written = payload.get("settings_yml_written")
    # A run that missed --require-tier skipped a due index build: not --ccc-skip-index.
    deferred = payload.get("ccc_index_deferred") is True
    held = payload.get("ccc_index_held") is True
    # Quick and Forge use no ccc index: setup ran no ccc init and built none.
    tier_unused = payload.get("ccc_index_tier_unused") is True
    # A tool below its minimum is installed: its Tool upgrades line replaces
    # an install hint, and it is never called "no longer detected".
    below = _objects(payload.get("tools_below_minimum"))
    below_keys = {str(tool.get("tool")) for tool in below}
    removed_shown = [key for key in removed if key not in below_keys]

    blocks = [[BANNER_RULE, "  FORGE STATUS", BANNER_RULE], [f"  Tier:  {tier}", f"  {copy[tier]}"]]

    detected = ["  Tools Detected:"]
    detected += [_tool_line(key, probes.get(key), ccc_daemon) for key in TOOL_KEYS if tools[key]]
    if not any(tools.values()):
        # With no tool counted, the only climb hint is ast-grep's install line.
        section = "Tool upgrades" if "ast_grep" in below_keys else "Climb to next tier"
        detected.append(f'  (none yet, see "{section}" below)')
    blocks.append(detected)

    if below:
        blocks.append(["  Tool upgrades:"] + [f"  {_upgrade_line(tool)}" for tool in below])

    if tier != "Deep":
        ast_grep, qmd_status = tools["ast_grep"], payload.get("qmd_status")
        hints = [hint for holds, hint in (
            (not ast_grep and "ast_grep" not in below_keys,
             "- Install ast-grep (https://ast-grep.github.io): unlocks AST-backed code analysis (Forge tier)"),
            (ast_grep and not tools["ccc"] and "ccc" not in below_keys,
             "- Install cocoindex-code (https://github.com/cocoindex-io/cocoindex-code): adds "
             "semantic-guided precision compilation (Forge+ tier)"),
            (ast_grep and not tools["gh_cli"] and "gh_cli" not in below_keys,
             "- Install GitHub CLI (https://cli.github.com): required for Deep tier "
             "(cross-repository synthesis)"),
            (ast_grep and not tools["qmd"] and qmd_status == "absent",
             "- Install qmd (https://github.com/tobi/qmd): required for Deep tier (knowledge search)"),
            (ast_grep and not tools["qmd"] and qmd_status == "daemon_stopped" and "qmd" not in below_keys,
             "- Start the qmd daemon (already installed): run `qmd start` (or your distribution's "
             "qmd service command) to unlock Deep tier (knowledge search)"),
            (tools["ccc"] and ccc_daemon == "error",
             "- The ccc daemon is reporting errors: run `ccc doctor` to diagnose. CCC index will "
             "fail until resolved"),
        ) if holds]
        if hints:
            blocks.append(["  Climb to next tier:"] + [f"  {hint}" for hint in hints])

    if hygiene == "completed":
        # One heading: a registry with no healthy, empty or pending collection
        # reads empty, and what hygiene removed or kept follows under it.
        if any(_count(payload.get(key)) > 0 for key in ("hygiene_healthy", "hygiene_empty", "hygiene_pending")):
            qmd = ["  QMD Registry:", f"  {_count(payload.get('hygiene_healthy'))} collection(s) healthy"]
        else:
            qmd = ["  QMD Registry: empty. Collections are created automatically when you run /skf-create-skill."]
        if _count(payload.get("hygiene_empty")) > 0:
            qmd += _empty_lines(payload)
        if _count(payload.get("hygiene_pending")) > 0:
            pending = _strings(payload.get("hygiene_pending_collections"))
            qmd.append(f"  {_count(payload.get('hygiene_pending'))} registered collection(s) still marked "
                       "pending, since neither the workflow that marked them nor setup could confirm them (QMD's "
                       "listing gives no file count, the `qmd embed -c <name>` setup ran did not finish, or "
                       f"setup's embed budget left no time for it): {', '.join(pending)}. "
                       f"Re-embed each one with `qmd embed -c <name>`, or {_rerun_advice(pending)}. The mark "
                       "clears only once QMD's listing gives a file count and that embed finishes, so a qmd that "
                       "lists bare names keeps it until you upgrade qmd")
        for key, what in (("hygiene_orphaned_removed", "orphaned collection(s) removed"),
                          ("hygiene_orphaned_kept", "orphaned collection(s) kept"),
                          ("hygiene_stale_cleaned", "stale QMD registry entry/entries cleaned")):
            if _count(payload.get(key)) > 0:
                qmd.append(f"  {_count(payload.get(key))} {what}")
        if _count(payload.get("hygiene_pending_cleared")) > 0:
            qmd.append(f"  {_count(payload.get('hygiene_pending_cleared'))} collection(s) no longer marked "
                       "pending, since QMD now lists files for them and their embed finished: "
                       f"{', '.join(_strings(payload.get('hygiene_pending_cleared_collections')))}")
        blocks.append(qmd)
    if _count(payload.get("ccc_registry_stale_cleaned")) > 0:
        blocks.append([f"  CCC Registry: {_count(payload.get('ccc_registry_stale_cleaned'))} stale "
                       "entry/entries cleaned"])
    if hygiene == "qmd_unavailable":
        blocks.append(["  QMD Registry: skipped (qmd unavailable; if the daemon is stopped, "
                       "`qmd start` restores it)."])

    if tools["ccc"]:
        ccc = ["  CCC Index:"]
        # A failed `ccc index` can report on several lines; its line stays one line.
        reason = " ".join(str(payload.get("ccc_indexing_failed_reason") or "").split())
        if tier_unused:
            ccc.append(f"  not used at {tier} tier, so setup ran no `ccc init` and built no index; "
                       "Forge+ and Deep tiers use it")
        else:
            ccc += [f"  {line}" for status, line in (
                ("fresh", "up to date, semantic discovery ready"),
                ("created", "indexed this run, semantic discovery ready"),
                ("skipped", "skipped (--require-tier not met). The next `/skf-init-forge` run that meets the "
                            "required tier builds or refreshes the index" if deferred else
                            "skipped at your choice before the first index. The next `/skf-init-forge` run asks "
                            f"again; {FIRST_SEARCH}, builds it without asking" if held else
                            "skipped (--ccc-skip-index). Run `/skf-init-forge` without --ccc-skip-index to "
                            "build or refresh the index when you're ready"),
                ("failed", "indexing failed, semantic discovery unavailable this session"
                           + (f" ({reason})" if reason else "")),
            ) if index == status]
        embedder = _remote_embedder(payload)
        if embedder is not None:
            ccc.append(f"  Embedder: {_embedder_text(embedder)}. ccc sends the chunks of every file it indexes to this "
                       "embedder, which can be a hosted API; to keep the code on this machine, name a "
                       "sentence-transformers model in ccc's global_settings.yml")
        large = _large_first_index(payload)
        if large is not None and index == "created":
            ccc.append(f"  First index: {large} files, embedded this run. To drop folders from it, add them to "
                       f"exclude_patterns in .cocoindex_code/settings.yml, then {REINDEX_ADVICE}")
        elif large is not None and index == "failed":
            ccc.append(f"  First index: {large} files; the build failed this run, and part of it may already be "
                       "embedded. To leave folders out of the next build, add them to exclude_patterns in "
                       ".cocoindex_code/settings.yml")
        elif large is not None and index == "skipped":
            ccc.append(f"  First index: {large} files, not built yet. To leave folders out of it, add them to "
                       "exclude_patterns in .cocoindex_code/settings.yml before the index is built (the next "
                       f"`/skf-init-forge` run, or {FIRST_SEARCH})")
        notes = _strings(payload.get("ccc_exclusion_warnings"))
        if notes:
            # Shown as the merge helper wrote them, like the envelope: a note
            # names the project root in words, never as a placeholder.
            ccc.append("  CCC exclusion notes:")
            ccc += [f"  - {note}" for note in notes]
        blocks.append(ccc)

    config_path = inner["config_path"]
    forge_data = str(payload.get("forge_data_folder") or "{forge_data_folder}").rstrip("/\\")
    files = ["  Files written this run:", f"  - forge-tier.yaml: {config_path}"]
    if payload.get("preferences_created") is True:
        # preferences.yaml sits beside forge-tier.yaml, in the sidecar folder.
        prefs = (config_path[:-len("forge-tier.yaml")] + "preferences.yaml"
                 if config_path.endswith("forge-tier.yaml") else "{sidecar_path}/preferences.yaml")
        files.append(f"  - preferences.yaml: {prefs} (created from Skill Forge's defaults)")
    files.append(f"  - {forge_data}/ (directory ensured)")
    if settings_written is True:
        pruned = _count(payload.get("settings_yml_patterns_removed"))
        files.append(f"  - .cocoindex_code/settings.yml: {root}/.cocoindex_code/settings.yml "
                     f"({_count(payload.get('settings_yml_patterns_added'))} SKF exclusion pattern(s) merged"
                     + (f", {pruned} stale SKF pattern(s) removed" if pruned > 0 else "") + ")")
    if payload.get("gitignore_updated") is True:
        files.append(f"  - .gitignore: {root}/.gitignore (`/.cocoindex_code/` added by `ccc init`)")
    if payload.get("sidecar_gitignore_added") is True:
        files.append(f"  - .gitignore: {root}/.gitignore (`_bmad/_memory/` added)")
    if index == "created":
        count = inner["ccc_index"]["file_count"]
        files.append("  - .cocoindex_code/ ccc index" + (f": {count} files indexed" if count is not None else ""))
    blocks.append(files)

    if inner["tier_override_active"]:
        blocks.append(["  Note: Tier override active (set in preferences.yaml)"])
    if inner["tier_override_invalid"]:
        suggestion = payload.get("tier_override_invalid_suggestion")
        blocks.append([
            f'  Note: tier_override value "{payload.get("tier_override_invalid_value")}" in '
            "preferences.yaml is not valid.",
            *([f'        Did you mean "{suggestion}"?'] if suggestion is not None else []),
            "        Valid values are case-sensitive: Quick, Forge, Forge+, Deep. "
            f"Using detected tier {tier}.",
        ])
    if payload.get("tier_override_unsafe") is True:
        missing = ", ".join(_strings(payload.get("tier_override_unsafe_missing")))
        blocks.append([
            f"  Warning: tier_override is forcing {tier} but the underlying tool prerequisites are "
            "not satisfied.",
            f"           Missing: {missing}. The override is honored, but downstream skills that",
            "           rely on the missing tool(s) will fail at runtime. Install the missing tool(s) "
            "or remove",
            "           the override from preferences.yaml.",
        ])

    if previous is None:
        blocks.append([f"  Initial detection: {tier} tier established."])
    if changed:
        blocks.append([f"  {_tier_change_message(copy, previous, tier, added, removed_shown)}"])
    if not changed and not added and not removed and previous is not None:
        same = [f"  {copy['same'].replace('{current}', tier)}"]
        if settings_written is False and index == "fresh":
            same.append("  Your ccc settings were left untouched, and the ccc index was already current.")
        if settings_written is False and index == "skipped" and not deferred and not held and not tier_unused:
            same.append("  Your ccc settings were left untouched; the ccc index was not checked "
                        "(--ccc-skip-index).")
        blocks.append(same)
    if not changed and (added or removed) and previous is not None:
        delta = [f"  Tier unchanged: {tier}."]
        if added:
            deep_ccc = " ccc enhances Deep tier transparently." if "ccc" in added and tier == "Deep" else ""
            delta.append(f"  Newly detected: {_names(added)}.{deep_ccc}")
        if removed_shown:
            delta.append(f"  No longer detected: {_names(removed_shown)}. Re-install to restore those capabilities.")
        blocks.append(delta)

    blocks += [[BANNER_RULE, f"  Forge ready. {tier} tier active.", BANNER_RULE], [NEXT_STEPS]]
    if inner["require_tier_satisfied"] is False:
        missing = ", ".join(_strings(payload.get("require_tier_failure_missing"))) or "<none>"
        blocks += [[BANNER_RULE, "  REQUIRED TIER NOT MET", BANNER_RULE],
                   [f"  Required:  {payload.get('require_tier') or '<unknown>'}", f"  Detected:  {tier}",
                    f"  Missing:   {missing}"],
                   ["  Install or upgrade the missing tool(s) and re-run, or relax `--require-tier`.", BANNER_RULE]]
    lines: list[str] = []
    for block in blocks:
        lines += ([""] if lines else []) + block
    return lines


# ─── minimal stdlib JSON Schema validator ───────────────────────────────────


def _load_schema() -> dict:
    if not SCHEMA_FILE.exists():
        _die(2, f"schema file missing: {SCHEMA_FILE}")
    return json.loads(SCHEMA_FILE.read_text(encoding="utf-8"))


def _validate_against_schema(value, schema: dict, path: str = "$") -> list[str]:
    """Return a list of error strings (empty = valid).

    Implements only the subset of Draft 2020-12 features the envelope
    schemas use, the VALIDATOR_KEYWORDS: type, enum, const, oneOf, anyOf,
    properties, additionalProperties, required, items, uniqueItems,
    minLength, minimum. Sufficient to catch every violation those schemas
    can express; not a general-purpose validator.
    """
    errors: list[str] = []

    if "oneOf" in schema:
        matches = sum(1 for sub in schema["oneOf"] if not _validate_against_schema(value, sub, path))
        if matches != 1:
            errors.append(f"{path}: matched {matches} of {len(schema['oneOf'])} oneOf branches (expected exactly 1)")
        return errors

    if "anyOf" in schema:
        if all(_validate_against_schema(value, sub, path) for sub in schema["anyOf"]):
            errors.append(f"{path}: matched none of {len(schema['anyOf'])} anyOf branches")
        return errors

    expected_type = schema.get("type")
    if expected_type is not None:
        if not _matches_type(value, expected_type):
            errors.append(f"{path}: expected type {expected_type}, got {type(value).__name__}")
            return errors

    if "enum" in schema:
        if value not in schema["enum"]:
            errors.append(f"{path}: value {value!r} not in enum {schema['enum']}")

    if "const" in schema and value != schema["const"]:
        errors.append(f"{path}: value {value!r} is not {schema['const']!r}")

    if isinstance(value, dict):
        props = schema.get("properties", {})
        required = set(schema.get("required", []))
        present = set(value.keys())
        missing = required - present
        for k in sorted(missing):
            errors.append(f"{path}: missing required property {k!r}")
        if schema.get("additionalProperties") is False:
            extra = present - set(props.keys())
            for k in sorted(extra):
                errors.append(f"{path}: unexpected property {k!r}")
        for k, sub in props.items():
            if k in value:
                errors.extend(_validate_against_schema(value[k], sub, f"{path}.{k}"))

    if isinstance(value, list):
        if "items" in schema:
            for i, item in enumerate(value):
                errors.extend(_validate_against_schema(item, schema["items"], f"{path}[{i}]"))
        if schema.get("uniqueItems") and len(value) != len(set(map(_freeze, value))):
            errors.append(f"{path}: items not unique")

    if isinstance(value, str) and "minLength" in schema:
        if len(value) < schema["minLength"]:
            errors.append(f"{path}: string shorter than minLength {schema['minLength']}")

    if isinstance(value, (int, float)) and not isinstance(value, bool) and "minimum" in schema:
        if value < schema["minimum"]:
            errors.append(f"{path}: value {value} below minimum {schema['minimum']}")

    return errors


def _matches_type(value, expected) -> bool:
    """Implement JSON Schema 'type' for a single string OR a list of allowed types."""
    if isinstance(expected, list):
        return any(_matches_type(value, t) for t in expected)
    if expected == "object":
        return isinstance(value, dict)
    if expected == "array":
        return isinstance(value, list)
    if expected == "string":
        return isinstance(value, str)
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected == "null":
        return value is None
    return False


def _freeze(v):
    """Make a value hashable for uniqueItems checks."""
    if isinstance(v, dict):
        return tuple(sorted((k, _freeze(val)) for k, val in v.items()))
    if isinstance(v, list):
        return tuple(_freeze(x) for x in v)
    return v


# ─── workflow schemas ───────────────────────────────────────────────────────


def _schema_version(path: Path, suffix: str = "-result-envelope.v") -> tuple[str, int] | None:
    """(stem, version) of an envelope schema file name, or None for another file."""
    stem, sep, version = path.name[: -len(".json")].rpartition(suffix)
    if not sep or not version.isdigit():
        return None
    return stem, int(version)


def _read_schema(path: Path) -> dict | None:
    try:
        schema = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    return schema if isinstance(schema, dict) else None


def load_workflow_schema(workflow: str) -> tuple[dict, Path]:
    """Return (schema, path) of the newest envelope schema of `workflow`.

    A schema belongs to the workflow its settings name (`skf-update-skill`),
    and answers to its file stem too (`skf-update` for
    skf-update-result-envelope.v1.json). The stem is tried first, so an
    unreadable sibling schema never stops another workflow's halt.
    """
    candidates = sorted(SCHEMA_DIR.glob(f"{workflow}-result-envelope.v*.json"))
    found = []
    for path in candidates:
        parsed = _schema_version(path)
        if parsed is None or parsed[0] != workflow:
            continue
        schema = _read_schema(path)
        if schema is None:
            _die(2, f"schema file unreadable: {path.name}")
        found.append((parsed[1], schema, path))
    if not found:
        for path in sorted(SCHEMA_DIR.glob("*-result-envelope.v*.json")):
            parsed = _schema_version(path)
            schema = _read_schema(path) if parsed else None
            meta = _meta_of(schema)
            if meta is not None and meta.get("workflow") == workflow:
                found.append((parsed[1], schema, path))
    if not found:
        _die(1, f"no result-envelope schema for workflow {workflow!r} in {SCHEMA_DIR.as_posix()}")
    _, schema, path = max(found, key=lambda item: item[0])
    _meta(schema, path)
    return schema, path


def _meta_of(schema) -> dict | None:
    """A schema's emitter settings, the `const` of its `$defs` entry META_KEY, or None."""
    defs = schema.get("$defs") if isinstance(schema, dict) else None
    entry = defs.get(META_KEY) if isinstance(defs, dict) else None
    meta = entry.get("const") if isinstance(entry, dict) else None
    return meta if isinstance(meta, dict) else None


def _meta(schema: dict, path: Path | None = None) -> dict:
    """The schema's emitter settings, checked for the fields the emitter needs."""
    meta = _meta_of(schema)
    name = path.name if path else "schema"
    if meta is None:
        _die(2, f"{name}: no $defs.{META_KEY}.const object")
    for key in ("workflow", "prefix"):
        if not isinstance(meta.get(key), str) or not meta[key]:
            _die(2, f"{name}: {META_KEY}.{key} must be a non-empty string")
    wrapper = meta.get("wrapper")
    if wrapper is not None and not isinstance(schema.get("properties", {}).get(wrapper), dict):
        _die(2, f"{name}: {META_KEY}.wrapper {wrapper!r} is not a property of the schema")
    if not isinstance(meta.get("halt_defaults", {}), dict):
        _die(2, f"{name}: {META_KEY}.halt_defaults must be an object")
    return meta


def _inner_schema(schema: dict) -> dict:
    """The schema of the envelope's fields: under the wrapper, or the whole schema."""
    wrapper = (_meta_of(schema) or {}).get("wrapper")
    return schema["properties"][wrapper] if wrapper else schema


def _allows(prop: dict, type_name: str) -> bool:
    """True when the property schema accepts a value of JSON type `type_name`."""
    branches = prop.get("oneOf") or prop.get("anyOf")
    if branches:
        return any(_allows(branch, type_name) for branch in branches)
    declared = prop.get("type")
    if isinstance(declared, list):
        return type_name in declared
    return declared == type_name


def _object_branch(prop: dict) -> dict | None:
    """The object schema of a property that may also be null (`error`)."""
    if prop.get("type") == "object" or "properties" in prop:
        return prop
    for branch in prop.get("oneOf") or prop.get("anyOf") or []:
        if isinstance(branch, dict) and branch.get("type") == "object":
            return branch
    return None


def _placeholder(prop: dict, halt: bool):
    """The value a required field the payload left out takes, or _MISSING.

    The schema's `default` first, then null where the schema allows it. A
    halt knows little about its run, so it also takes an empty list, false
    or 0 by type; a finished run must supply those itself.
    """
    if "default" in prop:
        return json.loads(json.dumps(prop["default"]))
    if _allows(prop, "null"):
        return None
    if halt:
        if _allows(prop, "array"):
            return []
        if _allows(prop, "boolean"):
            return False
        if _allows(prop, "integer") or _allows(prop, "number"):
            return 0
        if _allows(prop, "object") and not prop.get("required"):
            return {}
    return _MISSING


def _ordered(value, schema):
    """Order an object's keys as its schema lists them (unknown keys last)."""
    if isinstance(value, dict) and isinstance(schema, dict):
        branch = _object_branch(schema) or schema
        props = branch.get("properties") or {}
        keys = [k for k in props if k in value] + [k for k in value if k not in props]
        return {k: _ordered(value[k], props.get(k, {})) for k in keys}
    if isinstance(value, list) and isinstance(schema, dict) and isinstance(schema.get("items"), dict):
        return [_ordered(item, schema["items"]) for item in value]
    return value


# ─── run sink ───────────────────────────────────────────────────────────────


def read_sink(run_dir: Path | None) -> tuple[list[tuple[str, dict]], list[str], list[str]]:
    """Return (decisions, warnings, problems) the run recorded in its sink.

    decisions pairs each object with its `<file>:<line>` location. A line
    that is not a JSON object (decisions) or a non-empty string (warnings),
    such as a write cut short, is left out and named in problems. Lines end
    at a newline only: str.splitlines() would also cut a line at a raw
    RAW_LINE_BREAKS character inside a string, which a sink line written by
    hand may hold.
    """
    decisions: list[tuple[str, dict]] = []
    warnings: list[str] = []
    problems: list[str] = []
    if run_dir is None:
        return decisions, warnings, problems
    for name, kind in ((SINK_DECISIONS, dict), (SINK_WARNINGS, str)):
        try:
            text = (run_dir / name).read_text(encoding="utf-8")
        except FileNotFoundError:
            continue
        except (OSError, UnicodeDecodeError) as e:
            problems.append(f"sink_line_unreadable: {name}: {e}")
            continue
        for number, line in enumerate(text.split("\n"), 1):
            if not line.strip():
                continue
            try:
                value = json.loads(line)
            except json.JSONDecodeError:
                value = None
            if not isinstance(value, kind) or not value:
                problems.append(f"sink_line_unreadable: {name}:{number}")
            elif kind is dict:
                decisions.append((f"{name}:{number}", value))
            else:
                warnings.append(value.strip())
    return decisions, warnings, problems


def _decision_schema(schema: dict) -> dict | None:
    """The item schema of the envelope's headless_decisions, when it has one."""
    prop = _inner_schema(schema).get("properties", {}).get("headless_decisions")
    if not isinstance(prop, dict):
        return None
    items = prop.get("items")
    return items if isinstance(items, dict) else {}


def _merged(*lists) -> list:
    """Concatenate the lists, keeping the first of any duplicate entries."""
    out, seen = [], set()
    for items in lists:
        for item in items:
            key = json.dumps(item, sort_keys=True, ensure_ascii=False)
            if key not in seen:
                seen.add(key)
                out.append(item)
    return out


def _payload_list(payload: dict, key: str, kind: type) -> list:
    value = payload.get(key)
    if value is None:
        return []
    if not isinstance(value, list) or not all(isinstance(item, kind) for item in value):
        _die(1, f"{key} must be a list of {'objects' if kind is dict else 'strings'}")
    return value


def warning_text(entry):
    """A `{field, message}` warning as its one line, `<field>: <message>`; any other entry as it is.

    skf-validate-brief-inputs.py and skf-validate-brief-schema.py return
    their warnings as such objects. An entry whose `field` or `message` is
    not a string, or that is no object, is left unchanged, so the string
    check that follows still refuses it.
    """
    if isinstance(entry, dict) and isinstance(entry.get("field"), str) and isinstance(entry.get("message"), str):
        return f"{entry['field']}: {entry['message']}"
    return entry


def payload_warnings(payload: dict) -> list:
    """The payload's `warnings`, each `{field, message}` object as its line; exits 1 on any other non-string."""
    value = payload.get("warnings")
    if isinstance(value, list):
        payload = {"warnings": [warning_text(item) for item in value]}
    return _payload_list(payload, "warnings", str)


def read_halt_state(run_dir: Path | None, props: dict) -> tuple[bool, dict, list[str]]:
    """(interactive, fields, problems) the run's halt-state.json gives a halt (see "Run sink").

    `fields` holds each envelope property the file names whose value passes
    the property's schema; `problems` names each value left out and a file
    that holds no JSON object. A missing file gives nothing.
    """
    if run_dir is None:
        return False, {}, []
    try:
        raw = (run_dir / HALT_STATE).read_bytes()
    except FileNotFoundError:
        return False, {}, []
    except OSError:
        raw = None
    try:
        state = json.loads(raw.decode("utf-8-sig")) if raw is not None else None
    except (UnicodeDecodeError, json.JSONDecodeError):
        state = None
    if not isinstance(state, dict):
        return False, {}, [f"halt_state_unreadable: {HALT_STATE}"]
    if state.get("interactive") is True:
        return True, {}, []
    fields, problems = {}, []
    for key, value in state.items():
        if key == "interactive" or key not in props:
            continue
        if _validate_against_schema(value, props[key]):
            problems.append(f"halt_state_field_invalid: {key}")
        else:
            fields[key] = value
    return False, fields, problems


# ─── clock ──────────────────────────────────────────────────────────────────


def _utc_parts(seconds: int) -> tuple[int, int, int, int, int, int]:
    """(year, month, day, hour, minute, second) of a Unix time, in UTC."""
    days, rest = divmod(seconds, 86400)
    # Civil date from a day count (Howard Hinnant's days_from_civil inverse).
    days += 719468
    era = days // 146097
    doe = days - era * 146097
    yoe = (doe - doe // 1460 + doe // 36524 - doe // 146096) // 365
    doy = doe - (365 * yoe + yoe // 4 - yoe // 100)
    mp = (5 * doy + 2) // 153
    day = doy - (153 * mp + 2) // 5 + 1
    month = mp + 3 if mp < 10 else mp - 9
    year = yoe + era * 400 + (1 if month <= 2 else 0)
    return year, month, day, rest // 3600, rest % 3600 // 60, rest % 60


def _is_file_stamp(value) -> bool:
    """True for a `YYYYMMDD-HHmmss` stamp, the form a run folder's name may end with."""
    if not isinstance(value, str) or len(value) != 15 or value[8] != "-":
        return False
    digits = value[:8] + value[9:]
    return digits.isascii() and digits.isdigit()


def _stamps(seconds: int) -> tuple[str, str]:
    """(ISO-8601 UTC timestamp, YYYYMMDD-HHmmss file stamp) of a Unix time."""
    y, mo, d, h, mi, s = _utc_parts(seconds)
    return f"{y:04d}-{mo:02d}-{d:02d}T{h:02d}:{mi:02d}:{s:02d}Z", f"{y:04d}{mo:02d}{d:02d}-{h:02d}{mi:02d}{s:02d}"


def _civil_seconds(y: int, mo: int, d: int, h: int, mi: int, s: int) -> int:
    """The Unix time of a UTC date and time (Howard Hinnant's days_from_civil), the inverse of _utc_parts."""
    y -= 1 if mo <= 2 else 0
    era = y // 400
    yoe = y - era * 400
    doy = (153 * (mo + (-3 if mo > 2 else 9)) + 2) // 5 + d - 1
    doe = yoe * 365 + yoe // 4 - yoe // 100 + doy
    return (era * 146097 + doe - 719468) * 86400 + h * 3600 + mi * 60 + s


_RUN_START_RE = re.compile(r"^(\d{4})(\d{2})(\d{2})(?:T(\d{2})(\d{2})(\d{2})Z|-(\d{2})(\d{2})(\d{2}))(?![0-9])")
_EFFORT_RE = re.compile(r"^[a-z][a-z0-9-]{0,31}$")


def run_start(run_id) -> int | None:
    """The Unix time a run started, from the clock stamp its run id starts with, or None (see "Cost")."""
    m = _RUN_START_RE.match(run_id) if isinstance(run_id, str) else None
    if m is None:
        return None
    y, mo, d = (int(g) for g in m.group(1, 2, 3))
    h, mi, s = (int(g) for g in (m.group(4, 5, 6) if m.group(4) is not None else m.group(7, 8, 9)))
    if not (1 <= mo <= 12 and 1 <= d <= 31 and h <= 23 and mi <= 59 and s <= 59):
        return None
    start = _civil_seconds(y, mo, d, h, mi, s)
    return start if _utc_parts(start)[:3] == (y, mo, d) else None  # 20260231 is no date


def run_cost(run_id, now: int, environ=None) -> dict:
    """The `cost` object of an envelope built at Unix time `now` (see "Cost"); {} when nothing is known."""
    environ = os.environ if environ is None else environ
    cost: dict = {}
    start = run_start(run_id)
    if start is not None and start <= now:
        cost["started_at"] = _stamps(start)[0]
        cost["wall_time_s"] = now - start
    effort = environ.get("CLAUDE_EFFORT")
    if isinstance(effort, str) and _EFFORT_RE.match(effort.strip()):
        cost["effort"] = effort.strip()
    return cost


# ─── generic envelope assembly ──────────────────────────────────────────────


def _derived_exit_code(meta: dict, halt_reason):
    """The exit code the settings map `halt_reason` to, or None when they map none."""
    if halt_reason is None:
        return meta.get("success_exit_code", 0)
    if not isinstance(halt_reason, str):
        # Not a key the map can hold; the schema check names the bad value.
        return None
    return (meta.get("exit_codes") or {}).get(halt_reason)


def tolerant_payload(schema: dict, payload: dict) -> tuple[dict, list[str]]:
    """The payload without what its envelope cannot take, and a warning for each drop.

    For a caller that keeps an older helper's tolerance: a key the envelope
    has no field for is dropped (`payload_key_ignored: <key>`), and so is an
    exit_code the schema's exit_codes map decides, which the emitter then
    derives from halt_reason (`exit_code_overridden: <given> (halt_reason
    <reason> maps to <code>)` when the two differ). Such a payload still
    yields an envelope instead of a refusal.
    """
    meta = _meta_of(schema) or {}
    props = _inner_schema(schema).get("properties", {})
    kept = {k: v for k, v in payload.items() if k in props or k in PAYLOAD_ONLY_KEYS}
    notes = [f"payload_key_ignored: {k}" for k in payload if k not in kept]
    if meta.get("exit_codes") and "exit_code" in kept:
        reason = kept.get("halt_reason")
        code = _derived_exit_code(meta, reason)
        if code is not None:
            given = kept.pop("exit_code")
            if json.dumps(given) != json.dumps(code):
                notes.append(f"exit_code_overridden: {json.dumps(given)} "
                             f"(halt_reason {reason if reason is not None else 'null'} maps to {code})")
    return kept, notes


def build_envelope(schema: dict, payload: dict, *, halt: bool, stamps: dict | None = None,
                   decisions: list | None = None, warnings: list | None = None) -> dict:
    """Assemble a workflow's envelope from its payload (see the module docstring).

    `stamps` holds the timestamp, run_id and result_path the run supplies,
    None where it has none, and its `cost` ({} or absent: none); `decisions`
    and `warnings` are the run's full lists, the payload's own entries
    included. Pure apart from _die.
    """
    meta = _meta_of(schema)
    stamps = stamps or {}
    decisions = decisions if decisions is not None else _payload_list(payload, "headless_decisions", dict)
    warnings = warnings if warnings is not None else _merged(
        payload_warnings(payload), _resolver_warning(payload))
    if meta["workflow"] == SETUP_WORKFLOW:
        envelope = _setup_envelope(payload, halt, warnings)
        inner = envelope["skf_setup"]
        inner.pop("cost", None)
        if stamps.get("cost") and "cost" in _inner_schema(schema).get("properties", {}):
            inner["cost"] = dict(stamps["cost"])
        return envelope

    inner_schema = _inner_schema(schema)
    props = inner_schema.get("properties", {})
    required = inner_schema.get("required", [])
    skip = PAYLOAD_ONLY_KEYS + (HALT_KEYS if halt else ())
    body = {k: v for k, v in payload.items() if k not in skip}
    if halt:
        for key in HALT_KEYS:
            if key in props and key in payload:
                body[key] = payload[key]
        if "error" in props and "error" not in body:
            branch = _object_branch(props["error"])
            if branch is not None:
                error = {name: payload[ERROR_FIELDS[name]] for name in branch.get("properties", {})
                         if name in ERROR_FIELDS and payload.get(ERROR_FIELDS[name]) is not None}
                if "path" in branch.get("required", []) and "path" not in error:
                    error["path"] = "<n/a>"
                body["error"] = error
        if "status" in props and "status" not in body and meta.get("halt_status"):
            body["status"] = meta["halt_status"]
        # The halt's own value of a field its payload and halt state left out, before any placeholder.
        for key, value in (meta.get("halt_defaults") or {}).items():
            if key in props and key not in body:
                body[key] = json.loads(json.dumps(value))

    for key in ("timestamp", "run_id", "result_path"):
        if key not in props:
            continue
        value = stamps.get(key)
        if value is not None:
            body[key] = value
        elif _allows(props[key], "null"):
            body[key] = None
        else:
            body.pop(key, None)
    for key, values in (("headless_decisions", decisions), ("warnings", warnings)):
        body.pop(key, None)
        if key in props and (values or key in required):
            body[key] = list(values)
    body.pop("cost", None)  # stamped, never typed
    if "cost" in props and stamps.get("cost"):
        body["cost"] = dict(stamps["cost"])
    if "exit_code" in props and "exit_code" not in body:
        # A halt reads its halt_reason even where the schema has no field for
        # it, and never falls back to the success code.
        reason = body["halt_reason"] if "halt_reason" in body else payload.get("halt_reason")
        code = _derived_exit_code(meta, reason) if (reason is not None or not halt) else None
        if code is not None:
            body["exit_code"] = code
    for key in required:
        # exit_code is given or derived above, never a placeholder.
        if key not in body and key != "exit_code":
            value = _placeholder(props.get(key, {}), halt)
            if value is not _MISSING:
                body[key] = value
    body = _ordered(body, inner_schema)
    return {meta["wrapper"]: body} if meta.get("wrapper") else body


def _setup_envelope(payload: dict, halt: bool, warnings: list) -> dict:
    """skf-init-forge's envelope through its own builders, with the run's warnings added.

    Setup's own warnings stay as its builders made them, repeats included;
    the run's are appended when setup's list does not already hold them.
    """
    if halt:
        _check_halt_payload(payload, "emit-halt")
        envelope = assemble_blocked_envelope(payload["phase"], payload["reason"], payload.get("path"))
    else:
        envelope = assemble_envelope(payload)
    inner = envelope["skf_setup"]
    inner["warnings"] += [w for w in warnings if w not in inner["warnings"]]
    return envelope


def _check_halt_payload(payload: dict, label: str) -> None:
    for key in ("phase", "reason"):
        value = payload.get(key)
        if not isinstance(value, str) or not value:
            _die(1, f"{label}: {key!r} must be a non-empty string")
    path = payload.get("path")
    if path is not None and not isinstance(path, str):
        _die(1, f"{label}: 'path' must be a string or omitted")


def contract_errors(schema: dict, envelope) -> list[str]:
    """Schema violations, then the rules of the emitter settings JSON Schema cannot state."""
    errors = _validate_against_schema(envelope, schema)
    if errors:
        return errors
    meta = _meta_of(schema) or {}
    wrapper = meta.get("wrapper")
    inner = envelope.get(wrapper) if wrapper else envelope
    props = _inner_schema(schema).get("properties", {}) if meta else {}
    if not isinstance(inner, dict):
        return errors
    halt_status = meta.get("halt_status")
    if halt_status and "status" in props and "halt_reason" in props:
        status, reason = inner.get("status"), inner.get("halt_reason")
        # A finish of its own (finish_halt_reasons) carries the one halt_reason it maps, which no other status may.
        finishes = meta.get("finish_halt_reasons") or {}
        owner = next((s for s, r in finishes.items() if isinstance(reason, str) and r == reason), None)
        if isinstance(status, str) and status in finishes:
            if reason != finishes[status]:
                errors.append(f"halt_reason must be {finishes[status]!r} when status is {status!r}; got {reason!r}")
        elif owner is not None:
            errors.append(f"halt_reason {reason!r} comes only with status {owner!r}; got {status!r}")
        else:
            if status == halt_status and reason is None:
                errors.append(f"halt_reason must be set when status is {halt_status!r}")
            if status != halt_status and reason is not None:
                errors.append(f"halt_reason must be null when status is {status!r}; got {reason!r}")
    if meta.get("exit_codes") and "exit_code" in inner:
        reason = inner.get("halt_reason")
        expected = _derived_exit_code(meta, reason) if (reason is not None or "success_exit_code" in meta) else None
        if expected is not None and inner["exit_code"] != expected:
            errors.append(f"exit_code {inner['exit_code']!r} does not match canonical mapping "
                          f"for halt_reason {reason!r} (expected {expected})")
    return errors


def envelope_line(schema: dict, envelope: dict) -> str:
    """The prefixed one-line form: ASCII JSON, as skf-brief-skill's helper printed it.

    skf-init-forge's keeps its sorted keys and raw UTF-8 (emit_envelope_line).
    """
    meta = _meta_of(schema)
    if meta["workflow"] == SETUP_WORKFLOW:
        return emit_envelope_line(envelope)
    return f"{meta['prefix']}: " + json.dumps(envelope, separators=(",", ":"), ensure_ascii=True)


# ─── result files ───────────────────────────────────────────────────────────


def _is_dir(path: Path | None) -> bool:
    """Path.is_dir() that reads a folder it may not stat as no folder."""
    try:
        return path is not None and path.is_dir()
    except OSError:
        return False


def _claim_result_path(result_dir: Path, stem: str, stamp: str) -> Path:
    """Create the run's per-run record, empty, under a name no run holds yet.

    `<stem>-<stamp>.json` when it is free, else `-2`, `-3`, ... before
    `.json`: two runs that end in the same second never overwrite each
    other's record. The exclusive create makes each claim atomic.
    """
    for n in range(1, 1000):
        path = result_dir / (f"{stem}-{stamp}.json" if n == 1 else f"{stem}-{stamp}-{n}.json")
        try:
            os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
        except FileExistsError:
            continue
        return path
    raise OSError(f"no free file name for {stem}-{stamp}.json")


def _write_json_atomic(path: Path, value) -> None:
    """Write `value` as indented JSON through a temporary file and one rename."""
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(value, fh, indent=2, ensure_ascii=False)
            fh.write("\n")
        os.replace(tmp, path)
    except OSError:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise


def project_root_of(run_path: Path | None) -> Path | None:
    """The project a run folder sits in: the folder that holds the nearest `_bmad-output/.skf-run` above it.

    A run folder is {project-root}/_bmad-output/.skf-run/<workflow>-<run_id>/, or one level deeper for a
    `--batch` target (<batch>/<target>/, as skf-quick-batch.py names it). None for no run folder or one
    elsewhere.
    """
    if run_path is None:
        return None
    for folder in Path(os.path.abspath(run_path)).parents:
        if folder.name == ".skf-run" and folder.parent.name == "_bmad-output":
            return folder.parent.parent
    return None


def project_relative(value, root: Path | None):
    """`value` as a project-relative path written with `/` when it is an absolute path inside `root`.

    A relative value, a value that is not a string and every value when
    `root` is None come back unchanged; an absolute path outside the project
    stays absolute (written with `/`), never a `../` chain.
    """
    if not isinstance(value, str) or not value or root is None:
        return value
    path = Path(value)
    if not path.is_absolute():
        return value
    for candidate, base in ((Path(os.path.normpath(path)), Path(os.path.normpath(root))),
                            (path.resolve(), Path(root).resolve())):
        try:
            relative = candidate.relative_to(base)
        except ValueError:
            continue
        return relative.as_posix() or "."
    return path.as_posix()


def with_relative_report_path(record: dict, root: Path | None) -> dict:
    """`record` with `report_relative_path`, project_relative's form of `report_path`, right after it (null
    for a null report_path). Unchanged without `report_path` or with no project root."""
    if root is None or "report_path" not in record:
        return record
    value = record["report_path"]
    out = {}
    for key, item in record.items():
        if key == "report_relative_path":
            continue
        out[key] = item
        if key == "report_path":
            out["report_relative_path"] = project_relative(value, root) if isinstance(value, str) else None
    return out


def _relative_outputs(record: dict, root: Path | None) -> dict:
    """`record` with each `outputs[].path` the result contract lists as project_relative writes it.

    An item that is not an object, or holds no `path` string, is kept as it is: the record is still written.
    """
    outputs = record.get("outputs")
    if root is None or not isinstance(outputs, list):
        return record
    rewritten = [{**item, "path": project_relative(item["path"], root)}
                 if isinstance(item, dict) and isinstance(item.get("path"), str) else item
                 for item in outputs]
    return {**record, "outputs": rewritten}


def _result_record(payload: dict, envelope: dict, timestamp, run_id, decisions: list, warnings: list,
                   root: Path | None = None):
    """The result file's content: the stamped result contract, or the envelope.

    With the project root, each `outputs[].path` is written project-relative
    and a `report_path` gains its `report_relative_path` sibling.
    """
    contract = payload.get("result_contract")
    if contract is None:
        return with_relative_report_path(envelope, root)
    record = dict(contract)
    for key in CONTRACT_DEFAULTS:
        if key not in record and key in payload:
            record[key] = payload[key]
    record["timestamp"] = timestamp
    if run_id is not None:
        record["run_id"] = run_id
    record["headless_decisions"] = list(decisions)
    record["warnings"] = list(warnings)
    return with_relative_report_path(_relative_outputs(record, root), root)


def fold_rename_record(payload: dict, run_dir: Path | None, label: str) -> dict:
    """A finished rename's payload, its versions and outputs taken from the rewrite record.

    The record is {run_dir}/rename-rewrite.json (see "skf-rename-skill" in the
    module docstring). Its `renamed_versions` replace `versions_renamed` and
    `result_contract.summary.versions_renamed`, and one {"type": "skill",
    "path"} per `files_rewritten` entry, written with `/`, replaces
    `result_contract.outputs`. A payload with no `result_contract` gets none,
    so its result file is the envelope ("Result files" in the module
    docstring). No --run-dir, no record, or a record of another shape exits
    1 before any result file is written.
    """
    if run_dir is None:
        _die(1, f"{label}: a finished {RENAME_WORKFLOW} run reads its rewrite record, rename-rewrite.json, "
                "from --run-dir: pass the run folder")
    path = run_dir / "rename-rewrite.json"
    try:
        record = json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        _die(1, f"{label}: no rewrite record at {path.as_posix()}: a finished {RENAME_WORKFLOW} run takes "
                "versions_renamed and its outputs from it")
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
        _die(1, f"{label}: cannot read the rewrite record {path.as_posix()}: {getattr(e, 'strerror', None) or e}")
    versions = record.get("renamed_versions") if isinstance(record, dict) else None
    files = record.get("files_rewritten") if isinstance(record, dict) else None
    if (not isinstance(versions, list) or not all(isinstance(v, str) for v in versions)
            or not isinstance(files, list)
            or not all(isinstance(f, dict) and isinstance(f.get("path"), str) for f in files)):
        _die(1, f"{label}: the rewrite record {path.as_posix()} is not an object with a list of strings "
                "`renamed_versions` and a list `files_rewritten` of objects that each have a string `path`")
    folded = {**payload, "versions_renamed": list(versions)}
    contract = payload.get("result_contract")
    if isinstance(contract, dict):
        summary = contract.get("summary")
        folded["result_contract"] = {
            **contract,
            "summary": {**(summary if isinstance(summary, dict) else {}), "versions_renamed": list(versions)},
            "outputs": [{"type": "skill", "path": f["path"].replace("\\", "/")} for f in files]}
    return folded


# ─── subcommands ────────────────────────────────────────────────────────────


def _source_rules():
    """skf-source-root.py beside this script: how a file holds an address and a path."""
    path = Path(__file__).resolve().parent / "skf-source-root.py"
    spec = importlib.util.spec_from_file_location("skf_source_root", path)
    rules = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rules)
    return rules


def _each_text(value, change):
    """`value` with every text in it as `change` gives it; the keys of an object stay."""
    if isinstance(value, str):
        return change(value)
    if isinstance(value, (list, tuple)):
        return type(value)(_each_text(item, change) for item in value)
    return {key: _each_text(item, change) for key, item in value.items()} if isinstance(value, dict) else value


def _without_logins(value, address=None):
    """`value`, a payload or its warnings, with no login in any text of it, and with `address`, the halt's `path`, as
    skf-source-root.py writes it. A halt can report a missing or broken helper, and it must be printed all the same:
    where that one cannot be used, the texts stay as they are."""
    try:
        rules = _source_rules()
        known = [(address, rules.without_login(address))] if isinstance(address, str) else []
        return _each_text(value, lambda text: rules.in_message(text, *known))
    except Exception:  # noqa: BLE001 - see above
        return value


def _without_folders(record: dict, root: Path | None, contract: bool) -> tuple[dict, str | None]:
    """`record`, a result file's content, with each path under the project or the home folder in its short form ("Paths
    in the result files" in the module docstring), and None; or as it is, and why, when skf-source-root.py cannot be
    used: the file is written all the same. With `contract`, a result contract's record, `outputs`, `report_path` and
    `report_relative_path` stay as _result_record wrote them."""
    try:
        rules = _source_rules()
        kept = ("outputs", "report_path", "report_relative_path") if contract else ()
        return {key: item if key in kept else _each_text(item, lambda text: rules.in_file(text, root))
                for key, item in record.items()}, None
    except Exception as exc:  # noqa: BLE001 - see above
        return record, " ".join(str(exc).split()) or type(exc).__name__


def run_emit(workflow: str | None, *, halt: bool, label: str, run_dir: str | None = None,
             result_dir: str | None = None, target: str = "stdout", tolerant: bool = False,
             payload: dict | None = None, project_root: str | None = None,
             sidecar_path: str | None = None, forge_data_folder: str | None = None,
             resolver_from: str | None = None, orphan_action: str | None = None,
             headless: bool = False, quiet: bool = False) -> None:
    """Read the payload on stdin, build, check and print the envelope, write the result files.

    `tolerant` passes the payload through tolerant_payload() first, for a
    caller that keeps an older helper's tolerance. A `payload` given here
    is used instead of stdin (emit-blocked's and emit-halt's options).
    `project_root`, `sidecar_path` and `forge_data_folder` give skf-init-forge's
    paths (setup_paths()); `project_root` is also, for any workflow, the root
    the result files' paths are written relative to when no run folder under
    `_bmad-output/.skf-run` gives one (project_root_of()); `orphan_action`,
    `headless` and `quiet` its orphan decision (orphan_decision()). `resolver_from` names the file
    that holds the resolver's failure reason (resolver_reason_from()). A
    halt reads the run's halt state first (read_halt_state()): an
    interactive run prints nothing, and the state fills what the payload
    leaves out.
    """
    schema, schema_path = load_workflow_schema(workflow or SETUP_WORKFLOW)
    meta = _meta_of(schema)
    workflow = meta["workflow"]
    finished_setup = workflow == SETUP_WORKFLOW and not halt
    if (sidecar_path, forge_data_folder) != (None, None) and not finished_setup:
        _die(1, f"{label}: --sidecar-path and --forge-data-folder give the paths of a finished skf-init-forge "
                "run")
    orphan_flags = orphan_action is not None or headless or quiet
    if orphan_flags and not finished_setup:
        _die(1, f"{label}: --orphan-action, --headless and --quiet give the orphan decision of a finished "
                "skf-init-forge run")
    run_path = Path(run_dir) if run_dir else None
    # The root the result files' paths are written relative to: a run folder's project wins over --project-root.
    root = project_root_of(run_path) or (Path(os.path.abspath(project_root)) if project_root else None)
    props = _inner_schema(schema).get("properties", {})
    state_fields: dict = {}
    state_problems: list[str] = []
    if halt:
        interactive, state_fields, state_problems = read_halt_state(run_path, props)
        if interactive:
            return
    if payload is None:
        payload = _read_setup_payload(label) if finished_setup else _read_stdin_json(label)
    if not isinstance(payload, dict):
        _die(1, f"{label}: the payload must be a JSON object")
    if state_fields:
        payload = {**{k: v for k, v in state_fields.items() if k not in payload}, **payload}
    if resolver_from is not None:
        payload = {**payload, "customization_resolver_unavailable": resolver_reason_from(resolver_from)}
    if halt and any(field in props for field in PHASED_FIELDS):
        _check_halt_payload(payload, label)
    contract = payload.get("result_contract")
    if contract is not None and not isinstance(contract, dict):
        _die(1, f"{label}: result_contract must be an object")
    tolerated: list[str] = []
    if tolerant:
        payload, tolerated = tolerant_payload(schema, payload)

    extra: list[str] = []
    stem = meta.get("result_file")
    if finished_setup:
        payload = setup_payload(payload, read_staged(run_path), (orphan_action, headless, quiet) if orphan_flags
                                else None, project_root, sidecar_path, forge_data_folder)
    if workflow == RENAME_WORKFLOW and not halt and payload.get("status") == "success":
        payload = fold_rename_record(payload, run_path, label)
    result_path_dir = Path(result_dir) if result_dir else None
    if result_path_dir is not None and not stem:
        # Refusing would leave a halt that passed the flag by mistake with no line.
        extra.append(f"result_dir_ignored: {workflow} writes no result file")
        result_path_dir = None
    writes = _is_dir(result_path_dir)
    run_id = None
    if run_path is not None:
        name, prefix = run_path.name, f"{workflow}-"
        run_id = name[len(prefix):] if name.startswith(prefix) and len(name) > len(prefix) else name

    timestamp = file_stamp = None
    now = int(time.time())
    if writes or "timestamp" in _inner_schema(schema).get("properties", {}):
        timestamp, file_stamp = _stamps(now)
        if meta.get("result_stamp") == "run_id" and _is_file_stamp(run_id):
            file_stamp = run_id
    cost = run_cost(run_id, now)

    payload, *sink = _without_logins([payload, *read_sink(run_path)], payload.get("path"))
    sink_decisions, sink_warnings, problems = sink
    item_schema = _decision_schema(schema)
    valid = []
    for where, decision in sink_decisions:
        errors = _validate_against_schema(decision, item_schema) if item_schema else []
        if errors:
            problems.append(f"headless_decision_invalid: {where}: {errors[0]}")
        else:
            valid.append(decision)
    problems += state_problems
    decisions = _merged(_payload_list(payload, "headless_decisions", dict), valid)

    per_run = None
    if writes:
        try:
            per_run = _claim_result_path(result_path_dir, stem, file_stamp)
        except OSError as e:
            extra.append(f"result_file_write_failed: {result_path_dir.as_posix()}: {e.strerror or e}")

    def assemble() -> tuple[dict, list]:
        warnings = _merged(payload_warnings(payload), _resolver_warning(payload),
                           sink_warnings, problems, tolerated, extra)
        stamps = {"timestamp": timestamp, "run_id": run_id,
                  "result_path": per_run.as_posix() if per_run else None, "cost": cost}
        envelope = build_envelope(schema, payload, halt=halt, stamps=stamps,
                                  decisions=decisions, warnings=warnings)
        if "report_relative_path" in _inner_schema(schema).get("properties", {}):
            envelope = with_relative_report_path(envelope, root)
        errors = contract_errors(schema, envelope)
        if errors:
            if per_run is not None:
                try:
                    per_run.unlink()
                except OSError:
                    pass
            code = 2 if workflow == SETUP_WORKFLOW else 1
            _die(code, f"{label}: the {workflow} envelope fails {schema_path.name}: {'; '.join(errors)}")
        return envelope, warnings

    envelope, warnings = assemble()
    if per_run is not None:
        record, unshortened = _without_folders(
            _result_record(payload, envelope, timestamp, run_id, decisions, warnings, root), root, contract is not None)
        if unshortened:
            extra.append(f"result_file_paths_in_full: {unshortened}")
        latest = result_path_dir / f"{stem}-latest.json"
        for path in (per_run, latest):
            try:
                _write_json_atomic(path, record)
            except OSError as e:
                extra.append(f"result_file_write_failed: {path.as_posix()}: {e.strerror or e}")
                if path == per_run:
                    try:
                        per_run.unlink()
                    except OSError:
                        pass
                    per_run = None
                break
        if extra:
            envelope, _ = assemble()
    print(envelope_line(schema, envelope), file=sys.stderr if target == "stderr" else sys.stdout)


def _warnings_to_record(args) -> list[str]:
    """The warnings one `record` call appends: each --warning, or the --warnings-file's list (a JSON array of
    strings, or an object whose `warnings` is one), a {field, message} entry as its `<field>: <message>` line
    (warning_text()). A blank or non-string entry, an unreadable file or an object with no `warnings` list exits
    1 before anything is written."""
    if args.warnings_file is None:
        entries, label = list(args.warning), "--warning"
    else:
        label = f"--warnings-file {args.warnings_file}"
        try:
            data = json.loads(Path(args.warnings_file).read_bytes().decode("utf-8-sig"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
            _die(1, f"record: cannot read {label}: {getattr(e, 'strerror', None) or e}")
        if isinstance(data, dict):
            if not isinstance(data.get("warnings"), list):
                _die(1, f"record: {label} is an object with no `warnings` list")
            entries = data["warnings"]
        elif isinstance(data, list):
            entries = data
        else:
            _die(1, f"record: {label} holds neither a JSON array nor an object with `warnings`")
    out = []
    for i, entry in enumerate(entries):
        entry = warning_text(entry)
        if not isinstance(entry, str) or not entry.strip():
            where = "" if args.warnings_file is None and len(entries) == 1 else f" (entry {i})"
            kind = "" if args.warnings_file is None else " or a {field, message} object"
            _die(1, f"record: {label} must be a non-empty string{kind}{where}")
        out.append(entry.strip())
    return out


def cmd_record(args) -> None:
    """Append one decision, or each warning given, to the run's sink, one JSON value per line."""
    run_dir = Path(args.run_dir)
    if args.warning is not None or args.warnings_file is not None:
        values = _warnings_to_record(args)
        if not values:
            return
        name = SINK_WARNINGS
    else:
        value = _read_stdin_json("record")
        if not isinstance(value, dict) or not value:
            _die(1, "record: --decision reads one non-empty JSON object on stdin")
        if args.workflow:
            schema, schema_path = load_workflow_schema(args.workflow)
            item_schema = _decision_schema(schema)
            if item_schema is None:
                _die(1, f"record: {schema_path.name} has no headless_decisions")
            stamped = value.get("timestamp")
            if "timestamp" in item_schema.get("properties", {}) and (
                    stamped is None or (isinstance(stamped, str) and not stamped.strip())):
                value = {**value, "timestamp": _stamps(int(time.time()))[0]}
            errors = _validate_against_schema(value, item_schema)
            if errors:
                _die(1, f"record: the decision fails {schema_path.name}: {'; '.join(errors)}")
        values = [value]
        name = SINK_DECISIONS
    # ASCII only: a raw RAW_LINE_BREAKS character would split the line for a
    # reader that breaks lines there. Every line goes out in one write.
    lines = "".join(json.dumps(v, separators=(",", ":"), ensure_ascii=True) + "\n" for v in values)
    try:
        run_dir.mkdir(parents=True, exist_ok=True)
        with open(run_dir / name, "a", encoding="utf-8", newline="\n") as fh:
            fh.write(lines)
    except OSError as e:
        _die(1, f"record: cannot append to {(run_dir / name).as_posix()}: {e.strerror or e}")


def cmd_validate(workflow: str | None) -> None:
    envelope = _read_stdin_json("validate")
    schema, _ = load_workflow_schema(workflow or SETUP_WORKFLOW)
    errors = contract_errors(schema, envelope)
    if errors:
        _die(1, "; ".join(errors))


def cmd_render_report(args) -> None:
    """Print skf-init-forge's FORGE STATUS banner for the payload on stdin (`{}` when it is empty)."""
    payload = _read_setup_payload("render-report")
    if not isinstance(payload, dict):
        _die(1, "render-report: the payload must be a JSON object")
    resolver_from = args.customization_resolver_unavailable_from
    if resolver_from is not None:
        payload = {**payload, "customization_resolver_unavailable": resolver_reason_from(resolver_from)}
    orphan = ((args.orphan_action, args.headless, args.quiet)
              if args.orphan_action is not None or args.headless or args.quiet else None)
    payload = setup_payload(payload, read_staged(Path(args.run_dir) if args.run_dir else None), orphan,
                            args.project_root, args.sidecar_path, args.forge_data_folder)
    copy = load_tier_rules(Path(args.tier_rules) if args.tier_rules else TIER_RULES_FILE)
    print("\n".join(render_report(payload, copy)))


def assemble_blocked_envelope(phase: str, reason: str, path: str | None = None) -> dict:
    """Assemble a minimal status='blocked' envelope for a halt.

    Used by every halt that names a phase (On Activation and steps 1, 1b,
    2 and 3), which has no complete run to report. Every other required
    field gets a placeholder, as the schema describes, so the envelope
    still passes schema validation and pipelines can branch on
    `status: "blocked"` and inspect `error` for context.
    """
    error = {
        "phase": phase,
        "path": path or "<n/a>",
        "reason": reason,
    }
    return {
        "skf_setup": {
            "status": _compute_status(error, None),
            "tier": "Quick",
            "previous_tier": None,
            "tier_changed": False,
            "tools": {"ast_grep": False, "gh_cli": False, "qmd": False, "ccc": False},
            "tools_added": [],
            "tools_removed": [],
            "config_path": path or "<unknown: halt before config_path resolved>",
            "ccc_index": {"status": "none", "indexed_path": None, "file_count": None},
            "files_written": [],
            "tier_override_active": False,
            "tier_override_invalid": False,
            "require_tier_satisfied": None,
            "warnings": [],
            "error": error,
        }
    }


# The --reason placeholder --stderr-from fills, and its text when stderr holds no diagnostic.
STDERR_MESSAGE = "<message>"
NO_STDERR_MESSAGE = "(no error message)"


def stderr_message(text: str) -> str:
    """The diagnostic a failed command's stderr holds, folded to one line.

    The `message` of a JSON error object (the whole text, else the last line
    that holds one: a helper prints its error after any line `uv` printed),
    else the first non-blank line, else NO_STDERR_MESSAGE.
    """
    lines = [line for line in text.splitlines() if line.strip()]
    for candidate in [text, *reversed(lines)]:
        try:
            value = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        message = value.get("message") if isinstance(value, dict) else None
        if isinstance(message, str) and message.strip():
            return " ".join(message.split())
    return " ".join(lines[0].split()) if lines else NO_STDERR_MESSAGE


def _read_stderr(source: str) -> str:
    """The text of --stderr-from: stdin for `-`, else the file; bytes that are not UTF-8 replaced."""
    try:
        raw = sys.stdin.buffer.read() if source == "-" else Path(source).read_bytes()
    except OSError:
        return ""
    return raw.decode("utf-8", "replace").lstrip("\ufeff")


def resolver_reason_from(source: str) -> str:
    """The resolver's failure reason a file holds, as --customization-resolver-unavailable-from reads it:
    the diagnostic stderr_message() takes from it, `(no error message)` for a missing or empty file."""
    return stderr_message(_read_stderr(source))


def filled_reason(label: str, reason: str, stderr_from: str | None) -> str:
    """A halt's --reason with `<message>` filled from --stderr-from, folded to one line.

    emit-blocked and emit-halt share the rule: a `<message>` with no
    --stderr-from, or a --stderr-from with no `<message>` to fill, is refused.
    """
    if stderr_from is None:
        if STDERR_MESSAGE in reason:
            _die(1, f"{label}: {STDERR_MESSAGE} in --reason needs --stderr-from to fill it")
    else:
        if STDERR_MESSAGE not in reason:
            _die(1, f"{label}: --stderr-from fills {STDERR_MESSAGE} in --reason, which has none")
        reason = reason.replace(STDERR_MESSAGE, stderr_message(_read_stderr(stderr_from)))
    return " ".join(reason.split())


def blocked_payload(phase: str | None, reason: str | None, path: str | None,
                    stderr_from: str | None, resolver_reason: str | None = None,
                    resolver_from: str | None = None) -> dict | None:
    """emit-blocked's halt payload from its options; None without --phase (stdin carries it)."""
    if phase is None:
        if (reason, path, stderr_from, resolver_reason, resolver_from) != (None, None, None, None, None):
            _die(1, "emit-blocked: --reason, --path, --stderr-from, --customization-resolver-unavailable and "
                    "--customization-resolver-unavailable-from need --phase")
        return None
    if resolver_reason is not None and resolver_from is not None:
        _die(1, "emit-blocked: pass --customization-resolver-unavailable or "
                "--customization-resolver-unavailable-from, not both")
    if not phase.strip() or not (reason or "").strip():
        _die(1, "emit-blocked: --phase and --reason must be non-empty")
    payload = {"phase": phase, "reason": filled_reason("emit-blocked", reason, stderr_from)}
    if path:
        payload["path"] = path
    if resolver_from is not None:
        payload["customization_resolver_unavailable"] = resolver_reason_from(resolver_from)
    elif resolver_reason and resolver_reason.strip():
        payload["customization_resolver_unavailable"] = " ".join(resolver_reason.split())
    return payload


def cmd_emit_blocked(args) -> None:
    """Emit skf-init-forge's blocked envelope: `emit-halt --workflow skf-init-forge`.

    Designed for the halts (uv missing, SKF not set up, a failed write,
    etc.) where the regular `emit` subcommand can't run because the run has
    no complete tier/tools/config_path to report. The payload comes from
    the options when --phase is given, else from stdin.
    """
    payload = blocked_payload(args.phase, args.reason, args.path, args.stderr_from,
                              args.customization_resolver_unavailable,
                              args.customization_resolver_unavailable_from)
    run_emit(SETUP_WORKFLOW, halt=True, label="emit-blocked", payload=payload)


# emit-halt's options that name a payload key, each set only when given non-empty.
HALT_OPTION_KEYS = (("--halt-reason", "halt_reason"), ("--path", "path"), ("--skill-name", "skill_name"),
                    ("--old-name", "old_name"), ("--new-name", "new_name"), ("--mode", "mode"))
# The options the halt-reason form (--halt-reason with no --phase) takes.
HALT_REASON_FORM = ("--halt-reason", "--mode")


def halt_payload(args) -> dict | None:
    """emit-halt's halt payload from its options; None with neither --phase nor --halt-reason (stdin carries it).

    `--reason -` reads the reason on stdin, as --stderr-from reads `-`, so
    text that holds quotes, backticks or `$( )` goes in through a quoted
    heredoc and is never typed into a shell argument. --halt-reason with no
    --phase is the halt-reason form: {"halt_reason"} plus `mode`, and no
    stdin read, for a workflow whose envelope needs no phase or reason.
    """
    given = {"--reason": args.reason, "--stderr-from": args.stderr_from,
             **{flag: getattr(args, key) for flag, key in HALT_OPTION_KEYS}}
    if getattr(args, "customization_resolver_unavailable_from", None) == "-":
        if args.phase is None and args.halt_reason is None:
            _die(1, "emit-halt: --customization-resolver-unavailable-from - needs --phase or --halt-reason "
                    "(without them the payload is read on stdin)")
        if "-" in (args.reason, args.stderr_from):
            _die(1, "emit-halt: --customization-resolver-unavailable-from - and --reason - or --stderr-from - "
                    "would both read stdin; pass one of them as a file")
    if args.phase is None:
        form = args.halt_reason is not None
        named = [flag for flag, value in given.items()
                 if value is not None and not (form and flag in HALT_REASON_FORM)]
        if named:
            listed = named[0] if len(named) == 1 else f"{', '.join(named[:-1])} and {named[-1]}"
            verb = "needs" if len(named) == 1 else "need"
            why = ("the --halt-reason form takes only --mode" if form
                   else "without it the payload is read on stdin")
            _die(1, f"emit-halt: {listed} {verb} --phase ({why})")
        if not form:
            return None
        if not args.halt_reason.strip():
            _die(1, "emit-halt: --halt-reason must be non-empty")
        payload = {"halt_reason": args.halt_reason}
        if args.mode:
            payload["mode"] = args.mode
        return payload
    if args.reason == "-" and args.stderr_from == "-":
        _die(1, "emit-halt: --reason - and --stderr-from - would both read stdin; pass the stderr as a file")
    reason = _read_stderr("-") if args.reason == "-" else args.reason
    if not args.phase.strip() or not (reason or "").strip():
        _die(1, "emit-halt: --phase and --reason must be non-empty")
    payload = {"phase": args.phase, "reason": filled_reason("emit-halt", reason, args.stderr_from)}
    for flag, key in HALT_OPTION_KEYS:
        value = getattr(args, key)
        if value:
            payload[key] = value
    return payload


# ─── run root hygiene (sweep-runs) ──────────────────────────────────────────


RUN_ROOT_NAME = ".skf-run"
# The run root's own .gitignore: it ignores every entry there, itself included.
RUN_ROOT_GITIGNORE = "*\n"
STALE_RUN_DAYS = 7


def _sweep_prefix_ok(prefix: str) -> bool:
    """`skf-` plus a workflow name in lower-case letters, digits and hyphens, ending in `-`."""
    name = prefix[len("skf-"):-1]
    return (prefix.startswith("skf-") and prefix.endswith("-") and bool(name)
            and all(c in "abcdefghijklmnopqrstuvwxyz0123456789-" for c in name)
            and not name.startswith("-") and not name.endswith("-"))


def _newest_change(path: str) -> float:
    """The newest modification time of a folder and each entry directly in it, links not followed."""
    newest = os.lstat(path).st_mtime
    with os.scandir(path) as entries:
        for entry in entries:
            try:
                newest = max(newest, entry.stat(follow_symlinks=False).st_mtime)
            except OSError:
                continue
    return newest


def _is_junction(path: str) -> bool:
    """True for a Windows junction on every Python SKF supports: os.path.isjunction
    is 3.12+, and os.path.islink is False for a junction."""
    try:
        tag = getattr(os.lstat(path), "st_reparse_tag", 0)
    except OSError:
        return False
    return tag == getattr(stat, "IO_REPARSE_TAG_MOUNT_POINT", -1)


def sweep_runs(run_root: Path, prefix: str, days: int = STALE_RUN_DAYS, now: float | None = None) -> dict:
    """Give the run root its self-ignoring .gitignore and remove `prefix` folders unchanged for `days` days.

    A run root that is itself a link or a junction is not followed: nothing
    is written or removed there, and `gitignore` reads "kept".
    """
    now = time.time() if now is None else now
    result = {"status": "ok", "run_root": str(run_root), "gitignore": "kept", "removed": [], "failed": []}
    if os.path.islink(run_root) or _is_junction(str(run_root)):
        return result
    run_root.mkdir(parents=True, exist_ok=True)
    gitignore = run_root / ".gitignore"
    if not os.path.lexists(gitignore):
        made = False
        try:
            with open(gitignore, "x", encoding="utf-8", newline="\n") as out:
                made = True
                out.write(RUN_ROOT_GITIGNORE)
            result["gitignore"] = "created"
        except FileExistsError:
            pass
        except OSError:
            result["gitignore"] = "failed"
            if made:
                with contextlib.suppress(OSError):
                    gitignore.unlink()  # every later run would keep an empty one
    with os.scandir(run_root) as entries:
        candidates = sorted((entry.name, entry.path) for entry in entries if entry.name.startswith(prefix))
    for name, path in candidates:
        try:
            st = os.lstat(path)
            if not stat.S_ISDIR(st.st_mode) or _is_junction(path):
                continue
            if os.name != "nt" and st.st_uid != os.getuid():
                continue
            if now - _newest_change(path) < days * 86400:
                continue
        except OSError:
            continue
        try:
            shutil.rmtree(path)
            result["removed"].append(name)
        except OSError:
            result["failed"].append(name)
    return result


CLAIM_RUN_TRIES = 60
_FILE_STAMP_RE = re.compile(r"^(\d{4})(\d{2})(\d{2})-(\d{2})(\d{2})(\d{2})$")


def _days_in_month(year: int, month: int) -> int:
    if month == 2:
        return 29 if year % 4 == 0 and (year % 100 != 0 or year % 400 == 0) else 28
    return 30 if month in (4, 6, 9, 11) else 31


def _stamp_fields(stamp) -> tuple[int, int, int, int, int, int] | None:
    """(year, month, day, hour, minute, second) of a `YYYYMMDD-HHmmss` time, or None when it names no time."""
    m = _FILE_STAMP_RE.match(stamp) if isinstance(stamp, str) else None
    if m is None:
        return None
    y, mo, d, h, mi, s = (int(g) for g in m.groups())
    if not (1 <= mo <= 12 and 1 <= d <= _days_in_month(y, mo) and h <= 23 and mi <= 59 and s <= 59):
        return None
    return y, mo, d, h, mi, s


def _next_stamp(fields: tuple[int, int, int, int, int, int]) -> tuple[int, int, int, int, int, int]:
    """The calendar second after a valid stamp's."""
    y, mo, d, h, mi, s = fields
    s += 1
    if s == 60:
        s, mi = 0, mi + 1
    if mi == 60:
        mi, h = 0, h + 1
    if h == 24:
        h, d = 0, d + 1
    if d > _days_in_month(y, mo):
        d, mo = 1, mo + 1
    if mo == 13:
        mo, y = 1, y + 1
    return y, mo, d, h, mi, s


def claim_run(run_root: Path, prefix: str, stamp: str | None = None, now: float | None = None) -> dict:
    """Make `<run_root>/<prefix><stamp>`, moving the stamp on a second at a time past names another run holds.

    Raises OSError when the folder cannot be made, FileExistsError when
    every one of CLAIM_RUN_TRIES names is taken.
    """
    fields = _stamp_fields(stamp)
    if fields is None:
        fields = _utc_parts(int(time.time() if now is None else now))
    run_root.mkdir(parents=True, exist_ok=True)
    first = None
    for _ in range(CLAIM_RUN_TRIES):
        name = "{:04d}{:02d}{:02d}-{:02d}{:02d}{:02d}".format(*fields)
        first = first or name
        folder = run_root / f"{prefix}{name}"
        try:
            os.mkdir(folder)
        except FileExistsError:
            fields = _next_stamp(fields)
            continue
        return {"status": "ok", "run_dir": str(folder.absolute()), "timestamp": name,
                "requested": stamp if isinstance(stamp, str) else None}
    raise FileExistsError(f"every run folder name from {prefix}{first} to {prefix}{name} is taken")


def cmd_claim_run(args) -> None:
    run_root = Path(args.run_root)
    if run_root.name != RUN_ROOT_NAME:
        _die(1, f"--run-root must name the {RUN_ROOT_NAME} folder, got {args.run_root!r}")
    if not _sweep_prefix_ok(args.prefix):
        _die(1, f"--prefix must be skf- plus a workflow name and a hyphen, such as skf-audit-skill-, "
                f"got {args.prefix!r}")
    try:
        result = claim_run(run_root, args.prefix, args.stamp)
    except OSError as error:
        _die(2, f"cannot create a run folder in {run_root}: {error.strerror or error}")
    print(json.dumps(result))


def cmd_sweep_runs(args) -> None:
    run_root = Path(args.run_root)
    if run_root.name != RUN_ROOT_NAME:
        _die(1, f"--run-root must name the {RUN_ROOT_NAME} folder, got {args.run_root!r}")
    if not _sweep_prefix_ok(args.prefix):
        _die(1, f"--prefix must be skf- plus a workflow name and a hyphen, such as skf-setup-, got {args.prefix!r}")
    if args.days < 1:
        _die(1, f"--days must be 1 or more, got {args.days}")
    try:
        result = sweep_runs(run_root, args.prefix, args.days)
    except OSError as error:
        _die(1, f"the run root {run_root} could not be read: {error.strerror or error}")
    print(json.dumps(result))


def _force_utf8(*streams) -> None:
    """Reconfigure JSON-carrying streams to UTF-8.

    A default Windows console decodes stdio as cp1252, which cannot carry
    non-ASCII JSON (ensure_ascii=False output, raw UTF-8 input). Preserves
    each stream's existing error handler: reconfigure(encoding=...) alone
    would reset it to 'strict', downgrading e.g. an already-UTF-8 stderr on
    Linux. For stdin this must run before the first read. Skips in-process
    test doubles without reconfigure().
    """
    for stream in streams:
        if hasattr(stream, "reconfigure"):
            errors = getattr(stream, "errors", None)
            if errors is None:
                stream.reconfigure(encoding="utf-8")
            else:
                stream.reconfigure(encoding="utf-8", errors=errors)


def main() -> None:
    _force_utf8(sys.stdin, sys.stdout, sys.stderr)
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = parser.add_subparsers(dest="cmd")
    p_emit = sub.add_parser("emit",          help="Build a run's envelope from its context payload (default).")
    p_halt = sub.add_parser("emit-halt",     help="Build a HARD HALT's envelope from its halt payload.")
    p_blocked = sub.add_parser("emit-blocked", help="Emit skf-init-forge's status='blocked' envelope for early-halt paths.")
    p_record = sub.add_parser("record",      help="Append an auto-decision or warnings to the run's sink.")
    p_validate = sub.add_parser("validate",  help="Validate an envelope payload against the schema.")
    p_render = sub.add_parser("render-report", help="Print skf-init-forge's FORGE STATUS banner for its payload.")
    p_sweep = sub.add_parser("sweep-runs", help="Keep the run root out of git and remove a workflow's stale run folders.")
    p_sweep.add_argument("--run-root", required=True, help="The run root, {project-root}/_bmad-output/.skf-run.")
    p_sweep.add_argument("--prefix", required=True, help="The run folders to sweep, such as skf-setup-.")
    p_sweep.add_argument("--days", type=int, default=STALE_RUN_DAYS,
                         help=f"Remove a folder nothing in which changed for this many days (default {STALE_RUN_DAYS}).")
    p_claim = sub.add_parser("claim-run", help="Make a run folder named for its start second that no other run holds.")
    p_claim.add_argument("--run-root", required=True, help="The run root, {project-root}/_bmad-output/.skf-run.")
    p_claim.add_argument("--prefix", required=True, help="The run folder's prefix, such as skf-audit-skill-.")
    p_claim.add_argument("--stamp", default=None,
                         help="The run's start, YYYYMMDD-HHmmss, tried first (default: the clock's, in UTC).")
    for p in (p_emit, p_halt):
        p.add_argument("--workflow", required=p is p_halt, default=None,
                       help="Workflow folder name or schema stem (emit: skf-init-forge when omitted).")
        p.add_argument("--run-dir", default=None,
                       help="The run folder that holds the sink (and skf-init-forge's staged helper outputs).")
        p.add_argument("--result-dir", default=None,
                       help="Write the per-run and -latest result files here when the folder exists.")
        p.add_argument("--target", choices=["stdout", "stderr"], default="stdout",
                       help="Stream for the envelope line (default stdout).")
    p_record.add_argument("--run-dir", required=True, help="The run folder that holds the sink.")
    p_record.add_argument("--workflow", default=None,
                          help="Check a decision against this workflow's headless_decisions schema.")
    kind = p_record.add_mutually_exclusive_group(required=True)
    kind.add_argument("--decision", action="store_true", help="Read one decision object on stdin.")
    kind.add_argument("--warning", action="append", default=None,
                      help="A warning's text (repeatable: each one is recorded).")
    kind.add_argument("--warnings-file", default=None, metavar="FILE",
                      help="A JSON file of warnings: an array of strings, or an object whose `warnings` is one "
                           "(a helper's saved stdout).")
    p_validate.add_argument("--workflow", default=None,
                            help="Workflow folder name or schema stem (skf-init-forge when omitted).")
    p_render.add_argument("--run-dir", default=None, help="The setup run folder that holds the staged helper outputs.")
    p_render.add_argument("--tier-rules", default=None,
                          help="The tier-rules.md to read (default: shared/references/tier-rules.md beside this script's folder).")
    for p in (p_emit, p_render):
        p.add_argument("--project-root", default=None,
                       help="The project root: skf-init-forge's project_root, and for any workflow the root its "
                            "result files' paths are written relative to when the run folder (--run-dir) is not "
                            "under {project-root}/_bmad-output/.skf-run, as in an interactive Export Skill run. A "
                            "run folder there wins.")
        p.add_argument("--sidecar-path", default=None,
                       help="skf-init-forge: the sidecar folder activation bound (needs --project-root); "
                            "config_path is the forge-tier.yaml in it.")
        p.add_argument("--forge-data-folder", default=None,
                       help="skf-init-forge: the forge data folder activation bound (needs --project-root).")
        p.add_argument("--orphan-action", choices=["keep", "remove"], default=None,
                       help="skf-init-forge: the --orphan-action the run was given; with --headless and --quiet it "
                            "decides the orphan_auto_resolution the emitter records.")
        p.add_argument("--headless", action="store_true",
                       help="skf-init-forge: the run was headless (its orphan default is headless-default).")
        p.add_argument("--quiet", action="store_true",
                       help="skf-init-forge: the run was quiet (its orphan default is quiet-default).")
    for p in (p_emit, p_halt, p_render, p_blocked):
        p.add_argument("--customization-resolver-unavailable-from", default=None, metavar="FILE",
                       help="The file that holds the On Activation resolver's failure reason: the emitter takes "
                            "its diagnostic, folded to one line, and the envelope warns that the _bmad/custom/ "
                            "overrides were not applied.")
    p_halt.add_argument("--phase", default=None,
                        help="The halt's phase; with it the payload comes from these options, not stdin.")
    p_halt.add_argument("--halt-reason", default=None,
                        help="The halt's halt_reason: with --phase, or alone (with --mode), the payload "
                             "{\"halt_reason\"} and no stdin read.")
    p_halt.add_argument("--reason", default=None, metavar="TEXT|-",
                        help="The halt's reason, or - to read it on stdin (with --phase).")
    p_halt.add_argument("--path", default=None, help="The path the halt names (optional, with --phase).")
    p_halt.add_argument("--stderr-from", default=None, metavar="FILE|-",
                        help="The failed command's stderr, a file or - for stdin: its diagnostic fills "
                             "<message> in --reason.")
    p_halt.add_argument("--skill-name", default=None,
                        help="The envelope's skill_name (optional, with --phase).")
    p_halt.add_argument("--old-name", default=None, help="The envelope's old_name (optional, with --phase).")
    p_halt.add_argument("--new-name", default=None, help="The envelope's new_name (optional, with --phase).")
    p_halt.add_argument("--mode", default=None,
                        help="The envelope's mode (optional, with --phase or --halt-reason).")
    p_blocked.add_argument("--phase", default=None,
                           help="The halt's phase; with it the payload comes from these options, not stdin.")
    p_blocked.add_argument("--reason", default=None, help="The halt's reason (with --phase).")
    p_blocked.add_argument("--path", default=None, help="The file or folder the halt concerns (optional).")
    p_blocked.add_argument("--stderr-from", default=None, metavar="FILE|-",
                           help="The failed command's stderr, a file or - for stdin: its diagnostic fills "
                                "<message> in --reason.")
    p_blocked.add_argument("--customization-resolver-unavailable", default=None, metavar="REASON",
                           help="The On Activation resolver's failure reason (with --phase): the envelope warns "
                                "that the _bmad/custom/ overrides were not applied.")
    args = parser.parse_args()

    cmd = args.cmd or "emit"
    if cmd in ("emit", "emit-halt"):
        halt = cmd == "emit-halt"
        run_emit(getattr(args, "workflow", None), halt=halt, label=cmd,
                 run_dir=getattr(args, "run_dir", None), result_dir=getattr(args, "result_dir", None),
                 target=getattr(args, "target", "stdout"), payload=halt_payload(args) if halt else None,
                 project_root=getattr(args, "project_root", None),
                 sidecar_path=getattr(args, "sidecar_path", None),
                 forge_data_folder=getattr(args, "forge_data_folder", None),
                 resolver_from=getattr(args, "customization_resolver_unavailable_from", None),
                 orphan_action=getattr(args, "orphan_action", None),
                 headless=getattr(args, "headless", False), quiet=getattr(args, "quiet", False))
    elif cmd == "emit-blocked":
        cmd_emit_blocked(args)
    elif cmd == "record":
        cmd_record(args)
    elif cmd == "validate":
        cmd_validate(args.workflow)
    elif cmd == "render-report":
        cmd_render_report(args)
    elif cmd == "sweep-runs":
        cmd_sweep_runs(args)
    elif cmd == "claim-run":
        cmd_claim_run(args)


if __name__ == "__main__":
    main()
