---
created: "2026-04-25 00:19"
session: "07e394fc-8689-4ad9-95e8-90a9f20b5dcd"
source: claude-mem
source_table: session_summaries
source_ids: [7525, 7526, 7528, 7529, 7530]
---

# Release bot PR never auto-merges: perpetually pending code_quality rule

The `main` ruleset (id 13855503) carries a `code_quality` rule (`severity: errors`) that no Code Scanning workflow ever reports against, so the bot PR that `release.yaml` opens ends up `reviewDecision: APPROVED` with all required checks green yet `mergeStateStatus: BLOCKED`: the head commit's combined status reads `pending` with an empty `statuses` array. `gh pr merge --auto --merge --delete-branch` (the `Auto-merge bot PR` step) therefore never fires; first hit on PR #241 (v1.1.0), and the v2.0.1, v2.0.2 and v2.1.0 bot PRs (#450, #452, #469) all merged with `autoMergeRequest: null`. On the 13.0.0 cut (2026-12-12) bot PR #1313 was approved with `gh pr review --approve`, had all 10 required checks green and auto-merge armed, and still never merged: `Wait for merge completion` hit its 5-minute timeout, the failed-run cleanup closed the bot PR, and nothing was tagged or published. The recovery was **Re-run failed jobs** on the same run, approving gate 1 again, then `gh pr merge <n> --merge --admin --match-head-commit <sha>` on the new bot PR (#1314) once its 10 required checks were green ([A release bot PR's checks live on its commit](release-bot-pr-checks-live-on-its-commit.md)). Never clear gate 2 by approving: admin-merge the bot PR, which `release.yaml`'s `Wait for PR approval or admin-bypass merge` step accepts.
