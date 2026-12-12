---
created: "2026-12-10 19:25"
session: "6132af86-4b35-4aca-bcba-240cc477cf1b"
---

# Standing instruction to merge PRs once their required checks are green

During the BMAD v7 migration run on 2026-12-10, the assistant opened PR #1285 and said it was ready "for your review and merge whenever you like"; the maintainer corrected this with "always merge PRs once green and continue". From then on every PR of the run (#1285 to #1312) was merged without asking once all its required checks passed on its exact head SHA: push the fragment link commit first, `gh pr ready <n>`, then `gh pr merge <n> --merge --admin --match-head-commit <full sha>` (the admin flag passes `main`'s review requirement), and carry on with the next step. A red check is still reported and fixed, never merged past. This narrows [Push, PR and merge each need the user's explicit go-ahead](push-pr-merge-need-explicit-go-ahead.md) for merges, as [Standing authorization for autonomous end-to-end releases](autonomous-release-authorization.md) does for release cuts; it was given inside that run, so confirm with the maintainer before relying on it in an unrelated task.
