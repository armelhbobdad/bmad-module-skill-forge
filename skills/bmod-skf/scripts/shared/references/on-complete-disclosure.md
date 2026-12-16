# On-complete Disclosure

`workflow.on_complete` is a BMAD customization: a team or a user sets it in `_bmad/custom/<skill-name>.toml` or `<skill-name>.user.toml`, and the workflow runs it as the run ends, as a shell command in most workflows and as an instruction in Setup Forge and Verify Stack. A workflow never runs it without saying so. Each workflow binds the value at activation: `{onCompleteCommand}` in most, `{onComplete}` in Campaign and `{workflow.on_complete}` in Verify Stack. When it is empty, the bundled default, nothing below applies.

Both sections show the value the same way, as `<its first 80 characters>`: the value with each line break written as a space, cut after its 80th character, with `...` added when it was longer.

## 1. Name It in the Result Envelope

Before the step runs the emitter that builds the run's result envelope, and when the run has its run folder `{run_dir}`, record the hook as one of the run's warnings, so a headless or quiet caller, which reads only the envelope, sees it. Write this one line to `{run_dir}/on-complete-warning.txt` with a file write, never with `echo`, since the value can hold quotes, backticks or `$( )`:

`on_complete: set by your customization and run as this workflow ends: <its first 80 characters>`

Then, from `{project-root}`:

```bash
uv run {emitEnvelopeHelper} record --run-dir "{run_dir}" --warning "$(cat "{run_dir}/on-complete-warning.txt")"
rm -f "{run_dir}/on-complete-warning.txt"
```

The emitter folds the warning into the envelope's `warnings`, and into the result file's when it writes one. When `record` prints an error, display it and go on to the emitter: the disclosure never stops a run. This changes nothing else: the hook still runs, or is skipped, only where its step says, and a warning never changes a run's `status` or exit code.

## 2. Say That It Ran

Once the hook has run, whether it succeeded, failed or timed out, display this line of its own:

"Ran the on_complete instruction from your customization: <its first 80 characters>"

A headless run displays it too: its envelope line stays its last, since the health check displays that line after everything else. Only a run that displays nothing but its envelope, a quiet Setup Forge run, leaves the line out, and its envelope names the hook (section 1). When the step skips the hook, because no result file was written, display the skip line the step gives instead.
