---
created: "2026-12-11 17:55"
session: "6132af86-4b35-4aca-bcba-240cc477cf1b"
---

# npm provenance publish failure during a Sigstore Rekor outage

`release.yaml`'s `Publish to npm via OIDC trusted publishing` step fails with `npm error code TLOG_CREATE_ENTRY_ERROR` (`error creating tlog entry - (500) unexpected result from transparency log`, later `(502) Bad Gateway`) when Sigstore's public Rekor transparency log, which npm provenance writes to, is down. The package is fine, but the `v<version>` tag has already been pushed. On the 13.0.0-rc.1 cut from `next/v13` (2026-12-11), runs 48794451821 and 48797033226 both failed this way, the second because it was dispatched while Rekor was still down. The recovery was RELEASING.md's Scenario D for a branch cut: confirm `npm view bmad-module-skill-forge@<version>` returns 404, delete the orphan tag, then wait until `curl -s -o /dev/null -w '%{http_code}' https://rekor.sigstore.dev/api/v1/log` returns 200 several times in a row before dispatching again (run 48801628920 published). Scenario D's list of triggers does not name a transparency-log outage, so check Rekor first when a publish fails with TLOG.
