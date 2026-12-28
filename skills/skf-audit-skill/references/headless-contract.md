# Headless Contract

The outputs, exit codes and result envelope of skf-audit-skill. Each stage's **Halt envelope** paragraph names the exit code, `halt_reason` and phase of every HALT in it and shows the emitter command that prints it.

## Outputs

A run writes in `{forge_version}/`, the audited version's folder: `drift-report-{timestamp}.md`, with the run context, `drift_score` and `nextWorkflow` in its frontmatter; the JSON it was built from, in `.skf-audit/{timestamp}/`; and, from step 6, the result contract `audit-skill-result-{YYYYMMDD-HHmmss}.json` and its `audit-skill-result-latest.json` copy, written by the shared emitter. For a code-mode stack, its `summary` also holds `citations`: how many cited lines read the same, read differently, are named no longer or could not be compared, and how many cited files changed. The shared clone at the recorded source path never changes: an audit of a newer upstream ref reads it from a private tree.

## Exit Codes

Every hard halt in this workflow exits with a stable code so headless automators can branch on the failure class without grepping message text:

| Code | Meaning              | Raised by                                                                                                          |
| ---- | -------------------- | ------------------------------------------------------------------------------------------------------------------ |
| 0    | success              | step 7 (terminal health-check)                                                                                     |
| 2    | input-missing        | step 1 §1: neither `skill_name` nor `skill_path` supplied in headless mode                                         |
| 3    | resolution-failure   | On Activation (`uv`, or a helper the stages share, is missing → `helper-missing`; `skf-preflight.py` cannot load the config: no or a malformed `config.yaml`, or the helper is missing or crashed → `helper-missing`, or no forger sidecar → `forge-tier-missing`; the drift report template names no readable file → `template-missing`); step 1 §1 (skill not found at resolved path: missing `SKILL.md`, or `skf-skill-inventory.py migrate` refuses to move a flat SKF skill into the versioned layout → `skill-not-found`; or a flat `SKILL.md` with no SKF marker in its `metadata.json` → `not-skf-output`); step 1 §2 (`forge-tier.yaml` missing: setup-forge not run, or it cannot be read → `forge-tier-missing`; `skf-forge-tier-rw.py` crashed → `helper-missing`); step 1 §3 and §4 (the skill records nothing to audit against: a docs-only skill whose `doc_sources` records no hash, a code-mode stack that cites no line or was built before SKF recorded the lines it cites, any other skill without a provenance map → `no-baseline`); step 1 §3 (`skf-load-provenance.py baseline` cannot read `metadata.json` or the provenance map), step 1 §4, step 1c, step 1d, step 3 §1 and, for a docs-only skill, step 5a (the provenance map or `doc_sources` cannot be read → `provenance-invalid`); step 1 §5 (source directory no longer exists / inaccessible → `source-dir-missing`); step 1d §1 (no cited line of a code-mode stack could be compared), step 2 §3 (files the snapshot still lists to read after they were read by eye) and, for a docs-only skill, step 5a (no document could be compared: each failed to fetch or has no recorded hash) → `source-unreadable`; any step whose required helper resolves to no path or crashes → `helper-missing` |
| 4    | write-failure        | step 1 §6 / step 6 §4 (drift report write failed: read-only mount, disk full, permissions denied); step 1c, step 1d, step 2 §2 and §3, step 3 §1 and step 5 §2 (a file in the stage data folder cannot be written); step 6's result contract (the result payload cannot be built, or the emitter refuses it, twice) → `write-failed` |
| 6    | user-cancelled       | step 1 §1 manifest-vs-symlink gate `[X]` (only when the `active` link's version has no provenance map and the manifest's has one) · step 1's upstream-drift gate `[X]` (`upstream-checkout.md`) · step 1 §7 baseline confirm gate `[X]` |

## Result Contract (Headless)

When `{headless_mode}` is true, step 6 prints one `SKF_AUDIT_RESULT_JSON: {...}` line on **stdout**, which the health check (step 7) displays as the run's last line, and every hard halt one on **stderr** with `status: "error"`. The shared emitter builds each line from the payload the stage stages in `{run_dir}`, folds in the decisions and warnings the run recorded there, stamps `run_id` and `result_path`, and checks it against {project-root}/_bmad/skf/scripts/schemas/skf-audit-result-envelope.v1.json, whose descriptions say what each field holds. Never type the line yourself:

```
SKF_AUDIT_RESULT_JSON: {"status":"success|error","skill_name":"…","drift_score":"CLEAN|MINOR|SIGNIFICANT|CRITICAL|null","report_path":"…|null","next_workflow":"update-skill|null","audit_ref":"…|null","upstream_moved":true|false|null,"upstream_ref":"…|null","exit_code":0,"halt_reason":null,"run_id":"…","result_path":"…|null"}
```

`next_workflow` is the route step 6's `scripts/build-result-context.py` works out, as the schema describes the field; pass `upstream_ref` to update-skill as `--target-ref`. The emitter adds `report_relative_path` right after `report_path`: the same report, relative to the project root and written with `/`. `headless_decisions`, `warnings` and `error` appear when they apply. `halt_reason` is one of: `null` (success), `"input-missing"`, `"skill-not-found"`, `"not-skf-output"`, `"forge-tier-missing"`, `"no-baseline"`, `"source-dir-missing"`, `"provenance-invalid"`, `"source-unreadable"`, `"helper-missing"`, `"template-missing"`, `"write-failed"`, `"user-cancelled"`. `exit_code` matches the table above.
