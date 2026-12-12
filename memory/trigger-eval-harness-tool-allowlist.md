---
created: "2026-12-11 11:30"
session: "6132af86-4b35-4aca-bcba-240cc477cf1b"
---

# Trigger-eval harness tool allowlist

The Claude harness that bmad-eval documents (`.claude/skills/bmad-eval/references/harness.md`) runs headless `claude -p` with `--dangerously-skip-permissions`. A `--disallowedTools` deny-list of Bash, Write, Edit, NotebookEdit, WebFetch and WebSearch still let a run that loaded no skill start Agent subagents and reach tools such as RemoteTrigger, PushNotification, SendMessage, CronCreate and Workflow. SKF's trigger evals (`evals/`) were therefore run with a `harness.json` that adds `--tools "Skill,Read,Glob,Grep"` as an allowlist and keeps the deny-list as a second layer, which still detects skill loads. That harness file lived in a temp folder, not in the repository, so recreate it with the allowlist before the next eval round.
