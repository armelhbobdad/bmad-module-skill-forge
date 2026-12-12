---
created: "2026-03-07 10:07"
session: "b5e86916-237e-41aa-bcb1-718090d7b510"
source: claude-mem
source_table: observations
source_ids: [580, 581]
---

# Unquoted colons in a frontmatter description break YAML parsing

Installing the module once failed with `Failed to parse workflow at .../_bmad/skf/workflows/audit-skill/workflow.md: Nested mappings are not allowed in compact mappings at line 2, column 14` because the frontmatter read `description: Drift detection. Forge tier: structural. Deep tier: full.`: YAML reads a second `: ` in a plain scalar as a nested mapping. Any frontmatter scalar, above all `description`, that contains `: ` must be reworded or wrapped in double quotes. The repo's own `validate:skills` (`tools/validate-skills.js`, which splits each line at its first colon with `line.indexOf(':')`) does not catch it, while every real parser downstream does: the skill loader that reads `SKILL.md`, and `skills/bmod-skf/scripts/skf-validate-frontmatter.py`, which reports `Invalid YAML in frontmatter: ...` for generated skills. It happened again on 2026-12-12, when an em-dash cleanup replaced a spaced em dash with `: ` in the descriptions of `skills/skf-campaign`, `skf-rename-skill` and `skf-test-skill` `SKILL.md`; only the full `npm test` caught it, in `test:install`, which parses frontmatter with js-yaml. So CONTRIBUTING's "use a colon" hint for replacing an em dash does not apply in a description: use "for", a comma or a new sentence, or quote the value.
