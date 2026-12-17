# Command surface fixtures

Two CLI skills from the 14.0.2 re-baseline, used by
`tests/skf-test-skill/test_read_command_surface.py`.

- `qmd-cli`: qmd 2.9.0, a hand-rolled `switch (cli.command)` dispatch.
- `skill-check-rules`: skill-check 1.2.0, a commander program.

Each folder holds:

- `src/cli/*.ts`: an excerpt of the tool's own CLI source (both MIT), cut to the
  lines that declare its commands. Lines differ from the original's.
- `commands.json`: `read-command-surface.py read` over the whole pinned source
  tree, so its lines are the original's.
- `inventory.json`: the documented names the re-baseline test report lists,
  with the kinds the inventory contract gives them now: each CLI command a
  `command`, each MCP tool a `tool`.
