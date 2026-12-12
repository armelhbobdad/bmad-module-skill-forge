---
created: "2026-12-12 22:14"
session: "b09eb153-81d7-4d19-9a89-d1278a841d8f"
---

# In-repo skill-check port superseding the external skill-check decision

On 2026-12-12, while scoping the work after 13.0.0, the maintainer decided to port skill-check (github.com/thedaviddias/skill-check, run today as `npx skill-check check <dir> --format json --no-security-scan`) into the SKF repository, most likely as a Python rewrite, and to remove Snyk Agent Scan (`skf-security-scan.py`, `uvx snyk-agent-scan@0.6.11`, `SNYK_TOKEN`) along with it. The maintainer's reason: "skill-check is not really maintained. Port it will open the door to innovation on our side." This reverses [External skill-check chosen over an in-repo validator port](external-skill-check-over-inrepo-port.md), so a port is no longer something to argue against. That note's lesson still shapes the port: the March 2026 attempt had 5 rules against skill-check's 22 and no 0-100 quality score, `--fix`, `split-body` or JSON/SARIF output, so a port that falls short of the upstream rule set is not a replacement.
