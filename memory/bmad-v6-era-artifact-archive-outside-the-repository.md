---
created: "2026-12-10 17:12"
session: "6132af86-4b35-4aca-bcba-240cc477cf1b"
---

# BMAD v6-era artifact archive outside the repository

Before the BMAD v7 install on 2026-12-10, the maintainer had all v6-era local material moved out of the checkout into one verified tarball, `~/Archives/bmad-module-skill-forge/2026-12-10-bmad-v6-era/archive.tar.zst`, beside `MANIFEST.txt`, `SHA256SUMS`, `settings.json.orig` and setup's `.v6-v7-migration-backup-20261210-1844/`. It holds `_bmad-output/` (sprint-status.yaml, the story, spec and retro files, the `deferred-work.md` ledger, deferred-issues-768, the planning artifacts and the story-automator output), the git-ignored `skills/` BMad Builder reports, and rollback copies of `_bmad/`, `.claude/skills/` (bmad-story-automator and the bmad-cis-* skills included) and `.claude/settings.local.json`. The deferred-work items were archived only, not filed as issues, by the maintainer's choice, and the archive was checked with `zstd -t --long=27`, an entry count, `diff -r` and `sha256sum -c`. The migration design, the plan, the lane briefs and reports, and the lessons are in `~/Archives/bmad-module-skill-forge/2026-12-10-v7-migration-design/`. `_bmad-output/` is now empty, so a note that cites a path under it, such as [deferred-work.md technical-debt ledger in gitignored _bmad-output](deferred-work-ledger-in-gitignored-output.md), now points into this archive.
