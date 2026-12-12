---
created: "2026-12-11 12:30"
session: "6132af86-4b35-4aca-bcba-240cc477cf1b"
---

# bmad-eval canary false positives from Read

bmad-eval's trigger runner (`run_triggers.py`) counts a skill as loaded when its `TRIGGER-LOADED-` canary token appears in the output, so a query that makes the model Read the staged skill files scores as a fire even though no Skill tool call happened. In SKF's near-miss suite, "run a security audit on this repo" against skf-audit-skill scored 1 of 18 fired by canary and 0 of 18 when re-scored by actual Skill calls. Before narrowing a `SKILL.md` description on a near-miss result, check the run's Skill tool calls, not the canary count.
