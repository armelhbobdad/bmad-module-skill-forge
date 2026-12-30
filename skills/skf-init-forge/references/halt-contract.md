# Halt Contract

Every halt in this workflow that names a phase, in SKILL.md On Activation and in the step files, follows this contract; the step 4 tier-miss halt names none and displays its `tier_failure` envelope instead. Item numbers name SKILL.md On Activation items. When `{quiet_mode}` is true, run `uv run "<helper>" emit-blocked --phase '<phase>' --reason '<reason>' --path "<path>"` (`<path>` written with `/`; no `--path` for a halt without one): `<helper>` is `{emitEnvelopeHelper}` once item 4 bound it, and for the halts of items 1 to 4 {project-root}/_bmad/skf/scripts/skf-emit-result-envelope.py, SKF's emitter under the module root. The halts of items 1 to 4 can fire before `uv` is proven present, so they run the command below as written, dropping `--path` or the `--stderr-from -` heredoc as the halt needs: it prints the line the helper prints when that line starts `SKF_SETUP_RESULT_JSON:`. Display that line verbatim, nothing else. If the helper is missing, `uv` is missing, or the command does not exit 0 and print that line, display the reason alone as that one line. Interactive runs display the reason as their diagnostic and emit no envelope. An interactive halt after step 2 seeded the sidecar (phase `step 2:forge-data-dir` or `step 3:helper-missing`; `step 4:helper-missing` comes only from a quiet run, and an interactive run whose FORGE STATUS cannot render shows the same line from `references/report.md`) then displays one more line when `{run_dir}/seed-sidecar.json` holds `"preferences": "created"` or `"gitignore": "added"`, keeping only the parts that happened: `Created {sidecar_path}/preferences.yaml from Skill Forge's defaults. Added _bmad/_memory/ to .gitignore.` FORGE STATUS, which lists those writes otherwise, never shows after a halt. Text from the user or a helper never goes into the single-quoted `--reason`: write `<message>` there and pass the text on stdin with `--stderr-from -` and a quoted `<<'SKF_TEXT'` heredoc, on one line, each line break in it a space, so none of it can end the heredoc: the emitter escapes it. Once item 6 binds `{customization_resolver_unavailable}` to a reason, every later halt also passes `--customization-resolver-unavailable-from "{run_dir}/resolver.err"`, which the emitter folds to one line and escapes.

```bash
skf_halt() { uv run "<helper>" emit-blocked --phase '<phase>' --reason '<reason>' --path "<path>" --stderr-from - <<'SKF_TEXT'
<the text, on one line>
SKF_TEXT
}
line=$(skf_halt) && case "$line" in "SKF_SETUP_RESULT_JSON: "*) printf '%s\n' "$line" ;; esac
```

The heredoc stays in the function, outside `$( )`: macOS's `/bin/bash` (3.2) cannot parse a heredoc inside `$( )` whose text holds an unbalanced quote or parenthesis, such as "it's".

## On Activation Halts

Each halt of On Activation takes the `path` and reason its phase lists here, passed as the contract above says (item 1's `on-activation:orphan-action-invalid` names its own, with no `path`).

- `on-activation:uv-missing` (item 2): no `path`, reason `Setup cannot proceed: uv is not installed. Install it from https://docs.astral.sh/uv/getting-started/installation/ and re-run /skf-init-forge.`
- `on-activation:helper-missing` for the parser (item 3): `path` {project-root}/_bmad/skf/scripts/skf-setup-args.py, reason `Setup cannot proceed: skf-setup-args.py could not read the flags. Ask the bmad skill to run bmad setup skf from the project root, then re-run /skf-init-forge.`
- `on-activation:helper-missing` for preflight (item 4): `path` {project-root}/_bmad/skf/scripts/skf-preflight.py, reason `Setup cannot proceed: skf-preflight.py was not found, so SKF is not set up in this project. Ask the bmad skill to run bmad setup skf from the project root, then re-run /skf-init-forge.`
- `on-activation:config-missing` (item 4, code `CONFIG_MISSING`): `path` `{project-root}/_bmad`, reason `Setup cannot proceed: SKF is not set up in this project. Ask the bmad skill to run bmad setup skf from the project root, then re-run /skf-init-forge.`
- `on-activation:config-legacy` (item 4, code `CONFIG_LEGACY`): `path` `{project-root}/_bmad`, reason `Setup cannot proceed: this project holds the SKF 12 config, which SKF 13 does not read. Ask the bmad skill to run bmad setup skf, then bmad migrate skf, then re-run /skf-init-forge.`
- `on-activation:helper-missing` for the helpers (item 4, a `HELPERS_` code): `path` {project-root}/_bmad/skf/scripts, reason `Setup cannot proceed: <message>`: its `error` without the leading `Cannot initialize. `, which names every missing helper or the file whose `*Helper` paths cannot be read.
- `on-activation:config-malformed` (item 4): `path` `{project-root}/_bmad`, reason `Setup cannot proceed: <message>`: its `error` without the leading `Cannot initialize. ` (else the first line the call printed), never preflight's whole JSON.
- `on-activation:run-folder` (item 5b): `path` `{project-root}/_bmad-output/.skf-run`, reason `Setup cannot proceed: the run folder could not be created: <message>`, where `<message>` is the command's first stderr line. Item 3 proved `uv` and item 4 bound the helper, so this halt runs its own pipe, not the loop: with no run folder to hold that stderr, a quiet run repeats the command with its stderr piped to the emitter, which fills `<message>`; a repeat that succeeds removes the folder it made, and its reason then ends `(no error message)`:

  ```bash
  { run_root="{project-root}/_bmad-output/.skf-run"; mkdir -p "$run_root" && rmdir "$(mktemp -d "$run_root/skf-setup-XXXXXXXX")"; } 2>&1 >/dev/null | uv run {emitEnvelopeHelper} emit-blocked --phase "on-activation:run-folder" --path "{project-root}/_bmad-output/.skf-run" --reason "Setup cannot proceed: the run folder could not be created: <message>" --stderr-from -
  ```
