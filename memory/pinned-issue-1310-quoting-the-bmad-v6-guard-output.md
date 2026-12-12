---
created: "2026-12-12 16:23"
session: "6132af86-4b35-4aca-bcba-240cc477cf1b"
---

# Pinned issue #1310 quoting the BMAD v6 guard output

For BMAD v6 users who added SKF to BMAD v6's installer as an unpinned custom module, the maintainer chose a docs change plus a pinned GitHub issue as the warning ("Docs PR + pinned issue"). Issue #1310 is pinned, linked from the 13.0.0 lead fragment, and quotes BMAD v6's exact output, "Installation failed: Map keys must be unique at line 13, column 1:", with the two lines `skills/module.yaml` prints, so a search for that error finds the pin command. `docs/troubleshooting.md` quotes the same output and tests pin it there, but no test reads the issue: any change to those printed lines, or to the file's line count (which moves "line 13"), needs #1310 edited to match.
