---
created: "2026-12-12 20:07"
session: "6132af86-4b35-4aca-bcba-240cc477cf1b"
---

# npm dist-tag rm EOTP from the agent shell

After 13.0.0 was published, `npm dist-tag rm bmad-module-skill-forge rc` run from Claude Code's Bash tool stopped with `npm error code EOTP` and "This operation requires a one-time password". The maintainer's npm writes need a browser two-factor confirmation, and in the tool's non-terminal shell the auth URL is masked, so the agent cannot finish them; npm was also not logged in on the machine at first (`npm whoami` failed). Run in the maintainer's own terminal (`! npm dist-tag rm bmad-module-skill-forge rc`), npm printed "Authenticate your account at:" and then `-rc: bmad-module-skill-forge@13.0.0-rc.2`. Hand the dist-tag step of RELEASING.md's "After the publish", and other npm writes such as `npm deprecate`, to the maintainer from the start.
