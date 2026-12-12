---
created: "2026-12-11 10:55"
session: "6132af86-4b35-4aca-bcba-240cc477cf1b"
---

# Toolsmith gate's git work tree requirement

`npm run toolsmith:gate -- --bmad-root .claude/skills` (`node tools/toolsmith-gate.js`, compared with `test/toolsmith-baseline.json`) must run inside a git work tree, because BMAD's `scan_scripts.py` finds a script's tests from the first folder above it that holds `.git` or `_bmad/`. On a plain export (such as `git archive` into a temp folder) with neither, the gate exits 1 with about 139 extra `test-missing` findings although every test exists. After `git init` in the export, the same tree reports only the baselined `network-call` findings. CONTRIBUTING.md does not mention this, so run the gate in a checkout or worktree, or `git init` the export first.
