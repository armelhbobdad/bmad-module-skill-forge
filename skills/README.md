# SKF Module Source

This directory contains the **Skill Forge (SKF)** BMAD module, laid out as a BMAD v7 module: the skills the skills CLI installs into an agent's skills folder, beside the module record bmod-skf/, whose scripts/ folder is the module root that `bmad setup skf` installs at _bmad/skf/scripts/.

For user-facing documentation (what SKF does, how to install it, how to use it), see the [repository README](../README.md) and the published docs at [armelhbobdad.github.io/bmad-module-skill-forge](https://armelhbobdad.github.io/bmad-module-skill-forge/).

## Layout

```
skills/
├── bmod-skf/                 # The module record
│   ├── SKILL.md              # Metadata only: names the module, never invoked
│   ├── bmod.toml             # Code skf, version, members, config questions, declared scripts
│   ├── roster.toml           # Ferris as BMAD's party mode and advisor list him
│   ├── retired.toml          # Skills this module no longer ships, and renamed ones
│   ├── migration-1.toml      # What bmad migrate skf runs to convert a Skill Forge 12 install
│   ├── help/routing.toml     # Which SKF workflow BMAD's advisor recommends for a request
│   └── scripts/              # The module root, installed at _bmad/skf/scripts/
│       ├── skf-*.py          # Shared helpers the steps run
│       ├── schemas/          # Result envelope and brief schemas
│       ├── shared/           # Cross-workflow references, data and the health check
│       ├── knowledge/        # Cross-cutting knowledge fragments (JiT loaded)
│       └── forger/           # Sidecar seed files (preferences, forge tier)
├── skf-forger/               # Agent skill: Ferris persona
│   ├── SKILL.md              # Agent identity, principles, menu of triggers
│   └── bmod.toml             # Membership: names bmod-skf, as every skill folder does
├── skf-init-forge/           # Setup Forge (forge initialization)
├── skf-{name}/               # The other workflow skills (one directory each)
│   ├── SKILL.md              # Skill entry point (overview, stages, invocation contract)
│   ├── references/           # Step files, rules, patterns and protocols
│   ├── assets/               # Output formats
│   └── scripts/              # The skill's own helpers (some skills)
├── module.yaml               # Not a module file: stops BMAD v6's installer, as Skill Forge 13 needs BMAD v7
└── README.md                 # This file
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
- Module-level edits: the record, bmod-skf/ (`bmod.toml`, `retired.toml`, `migration-1.toml`, `help/routing.toml`)

Validate edits with the repository's own checks: `npm run validate:skills` (SKILL.md frontmatter and step files), `npm run test:bmod-record` and `npm run validate:bmod-scripts` (the record and its declared scripts) and the full `npm test`, and with BMAD's own validators through the Toolsmith gate, `npm run toolsmith:gate` (see [CONTRIBUTING.md](../CONTRIBUTING.md#the-toolsmith-gate)).

See [CONTRIBUTING.md](../CONTRIBUTING.md) for the contribution workflow.
