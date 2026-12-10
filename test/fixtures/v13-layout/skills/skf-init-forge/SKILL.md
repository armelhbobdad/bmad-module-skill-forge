---
name: skf-init-forge
description: Initialize the forge, detect tools and set the capability tier. Use when the user requests to "set up the forge" or "initialize the forge".
---

# Init Forge

## Overview

Detects the available tools and sets the capability tier.

## Invocation

| Aspect | Detail |
|---|---|
| **Flags** | `--headless` / `-H` (skip prompts); `--tier=<Quick\|Forge>` (pick a tier) |

## On Activation

1. Run `uv run "{project-root}/_bmad/skf/scripts/skf-demo-helper.py" --project-root "{project-root}"`.
2. Read the config through BMAD's resolver, `{project-root}/_bmad/scripts/resolve_config.py`, which reads `{project-root}/_bmad/config.toml`.
3. Merge `{skill-root}/customize.toml` with `{project-root}/_bmad/custom/skf-init-forge.toml`.
4. Run `uv run "{skill-root}/scripts/build-report.py"`, then load `{skill-root}/references/{stage}.md` for each stage.
5. The halts are in `{skill-root}/references/halts.md`.
