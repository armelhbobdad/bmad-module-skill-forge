---
created: "2026-12-12 16:23"
session: "6132af86-4b35-4aca-bcba-240cc477cf1b"
---

# Version-sync PR before each later RC cut from an integration branch

A prerelease cut from a branch such as `next/v13` tags a release commit that only the tag holds and never writes its version back to the branch. After 13.0.0-rc.1 was published, `next/v13` still read 13.0.0-rc.0, so another `rc` dispatch would have computed 13.0.0-rc.1 again, a version npm already had. Before each later RC, merge a PR that sets the last published RC in the five version places (`npm version 13.0.0-rc.1 --no-git-tag-version`, `node tools/stamp-bmod.js --version 13.0.0-rc.1`, `.claude-plugin/marketplace.json` and `docs/_data/pinned.yaml`), check it with `node tools/stamp-bmod.js --check`, and confirm `npm run changes:preview -- --bump rc` reports rc.1 -> rc.2, as PR #1311 did.
