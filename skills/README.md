# SKF Module Source

This directory contains the **Skill Forge (SKF)** BMAD module, laid out as a BMAD v7 module: the skills the skills CLI installs into an agent's skills folder, beside the module record bmod-skf/, whose scripts/ folder is the module root that `bmad setup skf` installs at _bmad/skf/scripts/.

For user-facing documentation (what SKF does, how to install it, how to use it), see the [repository README](../README.md) and the published docs at [armelhbobdad.github.io/bmad-module-skill-forge](https://armelhbobdad.github.io/bmad-module-skill-forge/).

## Layout

```
skills/
├── bmod-skf/                 # The module record
│   ├── retired.toml          # Skills this module no longer ships, and renamed ones
│   └── scripts/              # The module root, installed at _bmad/skf/scripts/
│       ├── skf-*.py          # Shared helpers the steps run
│       ├── schemas/          # Result envelope and brief schemas
│       ├── shared/           # Cross-workflow references, data and the health check
│       ├── knowledge/        # Cross-cutting knowledge fragments (JiT loaded)
│       └── forger/           # Sidecar seed files (preferences, forge tier)
├── skf-forger/               # Agent skill: Ferris persona
│   ├── SKILL.md              # Agent identity, principles, menu of triggers
│   └── bmad-skill-manifest.yaml
├── skf-init-forge/           # Setup Forge (forge initialization)
├── skf-{name}/               # The other workflow skills (one directory each)
│   ├── SKILL.md              # Skill entry point (overview, stages, invocation contract)
│   ├── references/           # Step files, rules, patterns and protocols
│   ├── assets/               # Output formats
│   └── scripts/              # The skill's own helpers (some skills)
├── module.yaml               # Module metadata (code, name, config vars)
└── module-help.csv           # Skill menu that BMAD v6's bmad-help reads
```

**Workflow skills:** init-forge, analyze-source, brief-skill, create-skill, quick-skill, create-stack-skill, verify-stack, refine-architecture, update-skill, audit-skill, test-skill, export-skill, rename-skill, drop-skill, campaign.

A step names each shared helper by one path under the module root, a `<stem>Helper` frontmatter key such as {project-root}/_bmad/skf/scripts/skf-emit-result-envelope.py. A skill's own scripts reach the shared helpers through the record beside it, bmod-skf/scripts/.

## Components

- **Agent:** [Ferris](skf-forger/SKILL.md), a single persona operating in five modes (Architect / Surgeon / Audit / Delivery / Management)
- **Workflow skills:** 15 `skf-{name}/` directories, each containing a SKILL.md, step files, references and assets
- **Knowledge fragments:** cross-cutting principles Ferris consults through the module root's knowledge/skf-knowledge-index.csv

## Editing this module

- Agent edits: `skf-forger/SKILL.md`
- Workflow edits: each workflow skill in `skf-{name}/`
- Shared helpers and references: the module root, bmod-skf/scripts/
- Module-level edits: `module.yaml` and `module-help.csv`

Validate edits with the repository's own checks: `npm run validate:skills` (SKILL.md frontmatter and step files), `npm run validate:schemas` (the `bmad-skill-manifest.yaml` files) and the full `npm test`. BMAD v7's Toolsmith (`bmad-toolsmith`) does not validate this module: its validate mode reports a module with `module.yaml` and `module-help.csv` as old-format and stops.

See [CONTRIBUTING.md](../CONTRIBUTING.md) for the contribution workflow.
