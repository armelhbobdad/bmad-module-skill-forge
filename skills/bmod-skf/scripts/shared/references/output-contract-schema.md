# Output Contract Schema

Every pipeline-capable skill writes a result JSON file at its final step. This enables reliable CI integration and pipeline chaining.

## Schema

```json
{
  "skill": "skf-skill-name",
  "status": "success" | "failed" | "partial",
  "timestamp": "ISO-8601",
  "run_id": "<run id>",
  "outputs": [
    {"type": "report|skill|manifest|config", "path": "relative/path/to/file"}
  ],
  "summary": {
    // skill-specific summary fields
  },
  "headless_decisions": [ /* the run's auto-decisions */ ],
  "warnings": [ /* the run's non-fatal warnings */ ]
}
```

The shared emitter stamps `timestamp` (UTC, from the clock), `run_id` (when the run has a run folder), `headless_decisions` and `warnings` (from the run sink, see `headless-gate-convention.md`) into the record it writes. The workflow supplies the rest. The record is committed with the forge data, so the emitter writes each `outputs[].path` inside the project relative to the project root, with `/` (an absolute path the workflow gave included), and keeps a path outside the project absolute. It takes the project root from the run folder, `{project-root}/_bmad-output/.skf-run/<run>/` or a `--batch` target's folder one level deeper, else from `emit --project-root`, which Export Skill passes because its interactive runs make no run folder; so every result file written from a result contract is written this way.

Every text of that record outside `outputs[]`, except `report_path` and `report_relative_path` (`summary`, `warnings`, `headless_decisions` and any key a workflow adds), holds no path under the project or the home folder in full either: a path alone reads relative to the project root, or `~/...` elsewhere under the home folder, and inside a sentence the project root reads `.` (`./forge-data/...`) and the home folder `~`. A file written with no `result_contract` holds the envelope its result line prints (a Create Skill or Quick Skill HARD HALT writes one), and there this goes for the whole record, `skill_package`, `outputs`, `error` and `result_path` included. The printed line keeps the absolute paths in both cases. A path is seen only where one can start, so one that follows an option with no blank between (`-I<folder>`) stays in full, and in a project of one level, such as `/app`, a route like `/app/users` reads as a path. When `skf-source-root.py`, which writes the form, is missing or too old, the texts stay as they are and the result line warns `result_file_paths_in_full`. One kind of result file keeps the absolute paths: Ferris's `pipeline-result-*.json`, which `pipeline-journal.py finish` writes itself, its `outputs` the `result_path` and `report_path` his workflows' result lines print and its `warnings` those lines' warnings.

A `report_path` the record holds, Test Skill's alone, keeps its absolute value and gains a `report_relative_path` beside it, as the result envelope schemas that hold `report_path` describe. Skill Forge 15.0 writes the relative value into `report_path` itself in Test Skill's result files. A reader joins a relative path to the project root, expands a leading `~/` to the home folder and takes an absolute one as written, so records written before 14.1 still read.

## Filenames

Each run writes **two files** to `{output_dir}`:

1. **Per-run record** (audit trail): `{skill-name}-result-{YYYYMMDD-HHmmss}.json`
   - Timestamp is UTC, resolution to seconds, for example `update-skill-result-20260413-145230.json`
   - When a run of the same workflow already took that second's name, the emitter appends `-2`, `-3` and so on (`update-skill-result-20260413-145230-2.json`), so two runs that end in the same second never share a file
   - Never overwritten by subsequent runs, so it keeps a durable audit trail across retries, aborts, and re-runs
2. **Stable latest pointer** (a stable path, not a run's result): `{skill-name}-result-latest.json`
   - A **copy** (not a symlink) of the per-run record just written
   - At a deterministic path, so a reader finds `summary.*` without enumerating timestamps: it holds the last run whose emitter wrote this copy
   - Overwritten on every successful write

Write the per-run record first, then copy it to the `-latest.json` path. If the copy fails, the per-run record still exists: the run is not lost.

**Consumers (forger, CI, chained workflows):** a caller that started a run reads that run's own `SKF_<NAME>_RESULT_JSON` envelope line. A run that printed no envelope line has no result to read, whatever the process exit code: it was cut off, or could not write its result, and `{skill-name}-result-latest.json` may then describe an earlier run, so it is never read in its place. A tool that looks up the last run of a skill rather than one it started (skf-find-test-report.py, forge-status.py) may read the copy. Do not enumerate timestamped files unless inspecting prior-run history. Under `--batch` (skf-quick-skill, skf-create-skill), a batch's result is its `batch_summary` event and the summary file its `summary_path` names, never the `quick-skill-batch-latest.json` or `create-skill-batch-latest.json` copy: that copy holds the last batch summary written, which may be another batch's, and a batch that printed no `batch_summary` event has no batch result (`skf-quick-skill/references/batch-mode.md`, `skf-create-skill/references/batch-mode.md`).

## Writing the Files

The shared emitter, the module root's `skf-emit-result-envelope.py`, writes both files when it builds the run's `SKF_<NAME>_RESULT_JSON` envelope (see `headless-gate-convention.md`). Pass the version folder as `--result-dir`:

```bash
uv run {emitEnvelopeHelper} emit --workflow <workflow> --run-dir "{run_dir}" --result-dir "{forge_version}" < "{run_dir}/result-context.json"
```

- The file name's stem comes from the workflow's envelope schema (`result_file` in the emitter settings its `$defs` holds under `skf-envelope`), and the emitter chooses the per-run name, suffix included. A workflow whose settings name no result file writes none, and ignores `--result-dir` with a `result_dir_ignored` warning.
- The record is the payload's `result_contract` object with the stamped fields above, and with the payload's own `status` and `summary` when the contract leaves them out, so a workflow lists its summary once. A payload without one records the envelope itself, the error variant several workflows write on a HARD HALT (`emit-halt` takes `--result-dir` too).
- Each file is written atomically, the per-run record first and then its `-latest.json` copy. A write that fails adds a `result_file_write_failed` warning to the envelope, and a failed per-run record also leaves its `result_path` null; the envelope line still prints.
- When `--result-dir` names no folder that exists, nothing is written: a halt before the version folder exists reports through the envelope line alone.

Workflows that have not adopted the emitter yet still assemble the record in their terminal step. skf-create-skill writes each brief's record through the emitter from step 8 (`skf-create-skill/references/report.md`), and a halt's from step 7 on. skf-quick-skill writes both through the emitter: the success-variant contract from `finalize.md` §3's `result_contract`, and the error variant, its envelope, at a HARD HALT once the version folder holds `metadata.json` (`skf-quick-skill/references/halt-contract.md`).
