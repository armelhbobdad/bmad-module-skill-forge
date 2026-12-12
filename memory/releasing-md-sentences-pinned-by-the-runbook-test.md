---
created: "2026-12-11 10:25"
session: "6132af86-4b35-4aca-bcba-240cc477cf1b"
---

# RELEASING.md sentences pinned by the runbook test

`test/test-releasing-runbook.py` asserts exact sentences of `docs/_internal/RELEASING.md`. Rewording the dist-tag policy sentence failed `test_the_dist_tag_policy_and_its_post_publish_step`, 1 failure in 23,759 tests after a 20-minute `npm test` that then skipped every later stage. The fix was to keep the pinned sentence ("`latest` is the only permanent dist-tag.") and put the new rule in the sentence after it. Run that test file right after editing the runbook, before the full suite.
