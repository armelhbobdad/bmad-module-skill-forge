---
name: 'health-check'
description: 'Workflow self-improvement health check: captures real friction as GitHub issues'
# No nextStepFile: this is always the terminal step
findingsFile: 'shared/health-check-findings.md'  # §3 to §5c: §1 loads it only when the run has a finding
seenCacheHelper: '{project-root}/_bmad/skf/scripts/skf-health-check-seen.py'
---

# Health Check: Workflow Self-Improvement

> **Path convention:** This file is referenced as `shared/health-check.md` from workflow step frontmatter. All `shared/` paths resolve relative to the SKF module root (_bmad/skf/scripts/), not relative to the calling step file.

## STEP GOAL:

Reflect on this session since the last health check that ran in it, and capture the bugs, friction and gaps you hit in SKF's own instructions as findings for the user to review and optionally submit as GitHub issues.

**Zero overhead for clean runs.** If nothing went wrong, say so and exit immediately.

## MANDATORY EXECUTION RULES:

### Universal Rules:
- Read the complete step file before taking any action

### Findings Rule:
Zero findings is the expected outcome of a good run. Report only a bug, friction or gap you hit in this session since its last health check, each with the step file and section where it happened, and leave out anything you cannot tell apart from your own confusion: a finding you invent can become a real GitHub issue filed against the module. Leave out too any finding an earlier check in this session already showed, queued or filed.

---

## MANDATORY SEQUENCE

### 0. Announce Arrival

**Result envelope line.** A workflow may bind `{result_envelope_line}` before it loads this step, in a headless run, to the result envelope line its run printed. When it is bound and not empty, wherever this step stops (the off switch below, the clean-run stop in §2, the stop in §1 when `{findingsFile}` cannot be read, or a stop of that file, which names each of its own) it displays that line verbatim as its very last line, with no code fence and nothing after it. In a standalone headless run, such as `claude -p`, that line is then the final message a pipeline reads.

**Off switch.** `{seenCacheHelper}` is SKF's `skf-health-check-seen.py` helper under the module root (the path convention above), where a plugin install keeps it. Before anything else, with a helper, run once (a workflow binds only its own config keys, so this call reads `health_check_repo` and `health_check_autosubmit` under `[modules.skf]` through SKF's preflight):

```
uv run "{seenCacheHelper}" settings --project-root "{project-root}"
```

When its `repo_state` is `off` (`health_check_repo` is the empty string), the health check is off: display the two lines below, then, when `{result_envelope_line}` is bound, that line verbatim, as the last line, and STOP: announce nothing and reflect on nothing.

"**Health Check: off.** `health_check_repo` is empty under `[modules.skf]`, so nothing was reviewed or sent.

Workflow complete."

Otherwise §3 reads the rest of what it printed. Without a helper, or when the call fails or prints no JSON, `{healthCheckRepo}` is `armelhbobdad/bmad-module-skill-forge` and §3 treats the helper as missing. A call the session refuses is not run again in any other form: go on with that default, and §3's rule for a refused call holds.

**Display:**

"**Running a quick self-improvement check on this workflow.** If nothing rough came up, I'll close out immediately."

**GATE [default: skip]**: if `{headless_mode}`, skip the display entirely, log: "headless: skipped health-check arrival announcement".

**If interactive:** display the line above, then go on to §1 without waiting.

### 1. Reflect on the Run

Silently review this session, from the end of the last health check in it that was not off (its start when none did; for a check run on request, the start of the workflow it is run for), for each point where an SKF instruction you were following, this step's own included, was wrong or contradictory (`bug`), worked but left you guessing or going back and forth with the user (`friction`), or was silent on a case you hit (`gap`). A helper that crashed in §0 (it printed a traceback) is such a `bug` too, in the health check itself; one that never started (no `uv`, say) is not. If there is none, close the clean run (§2); otherwise go on to §3, in `{findingsFile}`.

**With a finding**, load `{findingsFile}`, read it to its end, then execute it from its §3 on. Draft, queue and post nothing, and run no `gh` call, before you have read all of it: its writing rules keep the user's paths, names and secrets out of a public issue. If it cannot be read, write and post nothing: display one line for each finding, `Health check note: {what bit}, in {step file} "{section heading}".`, then "Workflow complete.", then, when `{result_envelope_line}` is bound, that line verbatim, as the last line, and STOP.

### 2. Close a Clean Run

Display:

"**Health Check: Clean run.** No workflow issues to report.

Workflow complete."

When `{result_envelope_line}` is bound (§0), display it verbatim after that, as the last line. Stop: the workflow is done.
