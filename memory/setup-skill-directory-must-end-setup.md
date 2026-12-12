---
created: "2026-04-08 10:18"
session: "02f8c828-1c77-4b73-a8f1-4a12a461890e"
source: claude-mem
source_table: observations
source_ids: [4701, 4702, 4704]
---

# Setup Forge skill renamed from skf-setup to skf-init-forge for BMAD v7

The old rule here, that the setup skill's folder must end in `-setup`, came from BMAD v6's BMad Builder `validate-module.py` (`d.name.endswith("-setup")`), which once forced `src/skf-setup-forge/` to be renamed `src/skf-setup/` (commit f670a117); it applies only to the SKF 12 `src/` layout. Under BMAD v7 the reverse holds: Toolsmith's `scan_legacy_module.py` treats any skill folder whose name ends in `-setup` as an old v6 installer and deletes it, so for the v7 migration the maintainer chose to rename the skill to `skf-init-forge`, shipped in SKF 13.0.0 (PR #1294, breaking fragment `changes/setup-forge-renamed-init-forge.yaml`). `skills/bmod-skf/retired.toml` records it as `renamed = [{ from = "skf-setup", to = "skf-init-forge" }]`, so `bmad setup` moves old `_bmad/custom/skf-setup*.toml` overrides and only offers to remove the old folder, and `KNOWN_RENAMES` in `tools/covered-surfaces.js` carries it too. Some names deliberately stay: the envelope schema `skf-setup-result-envelope.v1.json`, the wrapper key `skf_setup`, the menu code SF, and the health-check fingerprint (`HASHED_NAMES` in `skills/bmod-skf/scripts/skf-health-check-seen.py` still hashes `skf-setup`, so issue dedup stays stable). Name no SKF skill `*-setup`, and do not rename `skf-init-forge` back.
