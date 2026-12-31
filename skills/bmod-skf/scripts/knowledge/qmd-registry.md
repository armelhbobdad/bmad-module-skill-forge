# QMD Collection Registry

## Principle

QMD collections in the Skill Forge follow a **progressive registry architecture**: workflow steps that produce artifacts index them into QMD collections and register them in `forge-tier.yaml`. Downstream workflow steps discover and query collections through the registry, never by convention or assumption. Collections are created by producers, consumed by searchers, and maintained by a janitor.

## Rationale

Early SKF versions used a blind auto-index strategy: setup would scan all project directories and index them into QMD collections. This created three problems:

- On fresh workspaces, auto-indexing found nothing: wasted work
- Raw source code indexing produced low signal-to-noise search results
- No connection between what was indexed and what workflows actually queried

The progressive registry solves all three by indexing **curated workflow artifacts** (extraction snapshots, skill briefs) instead of raw source files, and only when a workflow produces them.

## Architecture

### Roles

| Role | Workflow | Responsibility |
| --- | --- | --- |
| **Producer** | brief-skill, create-skill | Creates QMD collections from workflow artifacts and registers them in forge-tier.yaml |
| **Consumer** | audit-skill, update-skill, create-stack-skill | Reads the registry, discovers collections by skill name and type, queries via qmd_bridge (see [tool-resolution.md](tool-resolution.md) for concrete resolution) |
| **Janitor** | setup | Cross-references live QMD collections against the registry, cleans orphans and stale entries, reports registered collections QMD holds no files for, and clears or reports each collection Brief Skill or Create Skill marked pending |

### Registry Schema

The `qmd_collections` array lives in `forge-tier.yaml` alongside tool availability and tier:

```yaml
qmd_collections:
  - name: "my-lib-extraction"
    type: "extraction"
    source_workflow: "create-skill"
    skill_name: "my-lib"
    created_at: "2026-03-14T10:00:00+00:00"
  - name: "my-lib-brief"
    type: "brief"
    source_workflow: "brief-skill"
    skill_name: "my-lib"
    created_at: "2026-03-14"
    # status: "pending"    # Optional (see below)
```

`created_at` holds an ISO 8601 date or UTC time. `skf-forge-tier-rw.py register-qmd-collection` stamps the current UTC time, to the second, on an entry that gives none, which is how create-skill registers its collections, and `read --fresh-within-hours` reads either form, a date as midnight UTC.

**Optional field: `status`**

The `status` field is present only when the embed check of the workflow that registered the collection failed, Brief Skill's for a `-brief` collection or Create Skill's for a `-temporal`, `-docs` or `-extraction` one: `verify-collection` found no file QMD lists for the collection, or (for Brief Skill only) got no count, or could not run, or the brief's `qmd embed -c <name>` skipped because another embed was running or did not confirm it finished (Create Skill reads the embed of each of its collections the same way), which leaves the collection with no vectors. Such a collection, marked `status: "pending"`, may answer no search until it is embedded. Collections without a `status` field are fully operational. On each Deep-tier run, setup checks every marked collection against its `Files:` count in `qmd collection list`: it reports one with no file as empty and one with no count as pending, advising `qmd embed -c <name>` or a new run of the workflow that marked it. A count above 0 comes from `qmd collection add`, before any vector is built, so for a marked collection QMD lists files for, setup runs `qmd embed -c <name>` itself: it clears the mark when that embed finishes, and reports the collection as pending, with the same advice, when the embed skips or fails. A mark on a collection with no count stays until QMD's listing gives one, which a qmd that lists bare names never does. A later run of that workflow whose check passes also replaces the entry without the mark.

### Collection Types

| Type | Producer | Content | Primary Consumers |
| --- | --- | --- | --- |
| `extraction` | create-skill step 7 | Compiled SKILL.md, references, context-snippet: structured, confidence-rated exports | audit-skill (drift detection), update-skill (T2 enrichment) |
| `brief` | brief-skill step 5 | skill-brief.yaml: intent, scope, target repository metadata | Portfolio-level search (cross-skill deduplication) |
| `temporal` | create-skill step 3b | GitHub issues, PRs, releases, changelogs: historical and planned context at T2 confidence | step 4 enrichment (temporal annotations per exported function) |
| `docs` | create-skill step 3c | Fetched external documentation: API references, guides, usage examples (T3 confidence) | step 4 enrichment (cross-reference doc context with source-extracted functions) |

### Lifecycle

```
brief-skill writes brief → indexes {name}-brief → registers in forge-tier.yaml
    ↓
create-skill fetches temporal context → indexes {name}-temporal → registers in forge-tier.yaml (Deep only)
    ↓
create-skill fetches docs → indexes {name}-docs → registers in forge-tier.yaml (Deep only)
    ↓
create-skill compiles skill → indexes {name}-extraction → registers in forge-tier.yaml
    ↓
audit-skill reads registry → queries {name}-extraction for drift baseline
update-skill reads registry → queries {name}-extraction for T2 enrichment
    ↓
setup reads registry + QMD state → cleans orphans, removes stale entries, clears pending marks
```

## Collection Gate

A new QMD collection type is justified ONLY when:

1. A specific **workflow step** performs a **programmatic search** against it
2. The data is not already accessible through existing artifacts (provenance map, file I/O)
3. QMD search adds value beyond what direct file reading provides

Human readability alone is not sufficient justification: the file is already on disk.

## Rejected Candidates

### Source Clone Indexing

**Proposal:** Clone the target repository and index all source files into QMD.

**Rejection reason:** Freshness problem. A cloned repo is a snapshot pretending to be current. No clear owner for refresh lifecycle. The provenance map already records `file:line` for every export, and ast-grep provides structural queries against local source. QMD indexing of raw source adds noise, not signal.

### Source-Map Indexing

**Proposal:** Index the GitHub API tree response (directory structure + file metadata) as a lightweight `{name}-source-map` collection.

**Rejection reason:** No workflow consumer. Audit-skill already has file paths from provenance-map.json. The source-map would only serve ad-hoc developer queries, which don't justify the collection overhead.

### Analysis Report Indexing

**Proposal:** Index the analyze-source decomposition report as a `{name}-analysis` collection.

**Rejection reason:** Decision artifact, not a compilation input. The analyze-source report tells users which skills to create, but create-stack-skill works from individual skill artifacts, not the analysis report. The only consumer would be a human reading the file, which they can do directly.

## Relationship to CCC Index Registry

The `ccc_index_registry` array in forge-tier.yaml is a **parallel but separate** registry from `qmd_collections`. They track different things:

| Aspect | QMD Collections | CCC Index Registry |
|--------|----------------|-------------------|
| **What is indexed** | Curated workflow artifacts (SKILL.md, briefs, temporal data) | Source code (the actual codebase) |
| **Index engine** | QMD (BM25 + optional vector search) | cocoindex-code (AST + vector embeddings) |
| **Lifecycle** | Per-skill: created by create-skill, consumed by audit/update-skill | Per-project: created by setup, verified by create-skill |
| **Janitor** | setup step 3 (orphan/stale QMD collection cleanup, pending-mark clearing) | setup step 3 section 5b (stale path cleanup) |
| **Availability** | Deep tier only | Forge+ and Deep tiers |

These registries are orthogonal: they never reference each other, and their janitor sections operate independently.

## Pattern Examples

### Example 1: Producer Registration (create-skill)

**Context:** After writing all skill artifacts to disk, create-skill registers them with QMD.

**Implementation:** Deep tier only. QMD's index is shared by every project and every checkout on the machine, so `skf-qmd-portfolio-similarity.py owner` first says whose folder a collection of that name indexes: one in another checkout (a git checkout outside this project's root and configured skills and forge data folders, or a git worktree nested in them) is left as it is, this project's registry entry of that name is dropped and the run records a warning, indexing nothing. Brief Skill asks the same of its `{name}-brief`. Otherwise, atomic replace if collection exists:

```
qmd collection remove '{name}-extraction'   # if it exists
qmd collection add "{project-root}/skills/{name}" --name '{name}-extraction' --mask "**/*"
qmd embed
```

Then append/replace the registry entry in forge-tier.yaml. Failures never block the workflow. The `qmd embed` call generates the vector embeddings that `vec` and `hyde` searches need (`qmd vsearch` and `qmd query` on the command line).

### Example 2: Consumer Discovery (audit-skill)

**Context:** Audit-skill's Deep-tier semantic diff retrieves what the skill documents about each export, then checks each claim against the current source.

**Implementation:** Read `qmd_collections` from forge-tier.yaml. Find entry where `skill_name` matches AND `type` is `"extraction"`. If found, query via qmd_bridge. If not found, log it and read the skill's own files instead (the direct-content fallback, labeled T1-low-fallback): not an error.

### Example 3: Janitor Hygiene (setup)

**Context:** Setup-forge verifies QMD health on every run.

**Implementation:** Cross-reference live QMD collections against registry. Classify as healthy (in both, not listed with `Files: 0`, and no pending mark left standing), empty (in both, but QMD lists no file for it, most often because its folder is gone; setup reads each one's folder with `qmd collection show` and reports it by cause, advising `qmd collection remove` alone for a folder that is gone, re-indexing or removal for a folder still there and nothing for a folder in another project or checkout; once the user removes one, the next Deep-tier setup cleans its registry entry, but setup never removes it), pending (in both, marked `status: "pending"` by Brief Skill or Create Skill, and listed with no file count, or listed with files while the `qmd embed -c <name>` setup runs for it did not finish; setup reports it with `qmd embed -c <name>` or a new run of the workflow that marked it, and clears the mark of a marked collection QMD lists files for once that embed finishes, which then counts as healthy), orphaned (in QMD only, and indexed from a folder inside this project: QMD's index is shared by every project on the machine, so another project's collections never count), or stale (in registry only). Prompt user before removing orphans, and check each one's folder again just before removing it. Silently clean stale registry entries.

## Related Fragments

- [progressive-capability.md](progressive-capability.md): tier model that gates QMD availability to Deep tier
- [skill-lifecycle.md](skill-lifecycle.md): end-to-end pipeline showing where producers and consumers sit
- [provenance-tracking.md](provenance-tracking.md): provenance map that provides file:line context without QMD

_Source: progressive QMD registry architecture implemented across setup, brief-skill, create-skill, audit-skill, and update-skill workflows_
