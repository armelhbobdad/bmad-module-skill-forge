---
created: "2026-12-11 12:21"
session: "6132af86-4b35-4aca-bcba-240cc477cf1b"
---

# Trigger queries naming Claude Code built-in skills

Query 66 of the SKF trigger matrix in `evals/` asked about a "code-review" skill, which is also the name of a Claude Code built-in skill, so runs looked for the user's own code-review skill, found none and stopped instead of routing to bmad-toolsmith. Reworded to name a "pr-reviewer" skill, it routed 3 of 3 and the matrix reached 90 of 90. When writing trigger or matrix queries, do not name a skill that Claude Code or an installed plugin already ships.
