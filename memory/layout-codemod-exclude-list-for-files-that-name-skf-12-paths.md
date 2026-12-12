---
created: "2026-12-11 10:55"
session: "6132af86-4b35-4aca-bcba-240cc477cf1b"
---

# Layout codemod exclude list for files that name SKF 12 paths

`test/test-v13-layout.py::test_a_run_on_head_in_the_new_layout_changes_nothing` dry-runs `tools/v13-layout/codemod.py` on the committed tree and fails with a bare count assertion (`assert 2 == 0`, `files_changed` above 0) whenever a file in the codemod's scope names SKF 12 skills or paths on purpose: `skf-setup`, `_bmad/skf/shared/`, `src/<workflow>/references/` or another retired name. It broke PR #1296 in CI and a docs lane's full suite. The fix is to add that file, with a comment saying why, to `[scope] exclude` in `tools/v13-layout/map.toml`, as was done for `skills/bmod-skf/bmod.toml`, `migration-*.toml`, `docs/upgrading-to-13.md` and `docs/workflows.md`, or to build the old names at runtime from `skills/bmod-skf/retired.toml`, then confirm a dry run reports `files_changed 0`. Any new upgrade doc, migration step or test fixture that quotes SKF 12 paths needs the same entry.
