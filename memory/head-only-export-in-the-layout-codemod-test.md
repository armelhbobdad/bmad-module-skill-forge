---
created: "2026-12-11 12:35"
session: "6132af86-4b35-4aca-bcba-240cc477cf1b"
---

# HEAD-only export in the layout codemod test

`test/test-v13-layout.py` runs the layout codemod on `git archive HEAD`, not on the working tree, so a local `npm test` over staged or uncommitted edits never checks those edits. PR #1296 passed its local full suite on a staged tree, then failed `test_a_run_on_head_in_the_new_layout_changes_nothing` in CI on the committed one. Commit first and run the final full suite on that commit before pushing; [Layout codemod exclude list for files that name SKF 12 paths](layout-codemod-exclude-list-for-files-that-name-skf-12-paths.md) is the usual cause of that failure.
