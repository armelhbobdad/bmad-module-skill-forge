# On-complete Disclosure

`workflow.on_complete` is a BMAD customization: a team or a user sets it in `_bmad/custom/<skill-name>.toml` or `<skill-name>.user.toml`, and the workflow runs it as the run ends, as a shell command in most workflows and as an instruction in Setup Forge and Verify Stack. A workflow never runs it without saying so. Each workflow binds the value at activation: `{onCompleteCommand}` in most, `{onComplete}` in Campaign and `{workflow.on_complete}` in Verify Stack. When it is empty, the bundled default, nothing below applies.

The value itself stays out of everything a run keeps and everything a log collects. A user may keep a webhook URL or a token in it, in the `.user.toml` file git ignores, while result files sit in folders a project commits and a headless run's output lands in CI logs. Only an interactive run shows it (section 2).

## 1. Name It in the Result Envelope

Before the step runs the emitter that builds the run's result envelope, and when the run has its run folder `{run_dir}`, record that a hook is set, so a headless or quiet caller, which reads only the envelope, sees it. The entry is fixed text that holds nothing of the value. From `{project-root}`:

```bash
uv run {emitEnvelopeHelper} record --run-dir "{run_dir}" --warning 'on_complete: set by your customization; this workflow runs it as it ends, unless it reports skipping it'
```

Two workflows give their warnings a form of their own, and record the entry in it: Stack Skill's read `[<step>/<severity>] <code>: <message>`, so it records `[step-09/info] on_complete: set by your customization; ...`, and Export Skill's read `<code>: <skill>: <detail>`, so it records `on_complete: -: set by your customization; ...` (`-` because the hook names no skill), the rest of the entry as above.

The emitter folds the entry into the envelope's `warnings`, and into the result file's when it writes one. When `record` prints an error, display it and go on to the emitter: the disclosure never stops a run. This changes nothing else: the hook still runs, or is skipped, only where its step says, and a warning never changes a run's `status` or exit code.

## 2. Say That It Ran

Once the hook has run, whether it succeeded, failed or timed out, display one line of its own:

- In an interactive run: "Ran the on_complete hook from your customization: <its first 80 characters>", the value with each line break written as a space, cut after its 80th character, with `...` added when it was longer.
- In a headless run: "Ran the on_complete hook from your customization.", without the value. The envelope line stays the run's last, since the health check displays it after everything else.

No other line a run displays or logs holds any part of the value. When the hook fails, the step's own line gives its exit code, or says that it timed out, and nothing the hook printed: an error often repeats the command, as in `sh: 1: <command>: not found`. An instruction has no exit code, so its line says only that it failed. To see the error, the user runs the hook by hand.

A quiet Setup Forge run, which displays nothing but its envelope, displays neither line: its envelope names the hook (section 1). When the step skips the hook, because no result file was written, display the skip line the step gives instead.
