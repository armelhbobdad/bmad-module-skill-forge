# SKF Test Suite

Test coverage for the SKF module: schema validation, installation components, knowledge base integrity, and workflow state consistency.

## Overview

- **Module Record** (`test/test-bmod-record.js`): the BMAD v7 module record in `skills/bmod-skf/` (its `bmod.toml`, declared scripts, routing table and `migration-1.toml`), checked against what the helper CLI and `bmad migrate` read
- **Installation Components** (`test/test-installation-components.js`) — Module config, agent structure, path references, and step-file chain validation for all 14 skills (including VS, RA, and compose-mode)
- **Knowledge Base** (`test/test-knowledge-base.js`) — Fragment count, cross-references, and index integrity for the 15-entry knowledge base
- **Workflow State** (`test/test-workflow-state.js`) — Frontmatter field consistency, state file patterns, and confidence tier labels across VS, RA, and compose-mode workflows
- **CLI Integration** (`test/test-cli-integration.js`) — End-to-end CLI command validation

## Quick Start

```bash
# Run all tests
npm test

# Run CLI integration tests
node test/test-cli-integration.js

# Check the module record
npm run test:bmod-record
```
