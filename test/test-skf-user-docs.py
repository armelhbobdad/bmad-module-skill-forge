#!/usr/bin/env python3
"""Prose pins: the user docs describe what the skills they document do.

Each test reads a page under docs/ and the skill file or script the page
describes, so a change on one side that the other does not follow fails:

- docs/workflows.md's Quick Skill section describes the skills-module shape
  quick-extract records, says `--description` and `--exports` are
  single-target overrides that a `--batch` run refuses with the exit code and
  halt reason batch-mode.md raises, and its headless exit-code map is
  halt-contract.md's;
- its Refine Architecture section describes the gate gap analysis shows for
  a derived scope, the Refinement Summary rows and next step compile
  writes, and the offer init makes to resume a stopped review;
- docs/skill-model.md gives `confidence_tier` the scale the export gate
  accepts for each `skill_type`, says a stack's `confidence_distribution`
  sums to `library_count` as the stack validator checks, and says where an
  update records `last_update` now that update-skill writes none into
  metadata.json;
- docs/troubleshooting.md names Ferris's install halts beside setup's and
  the `bmad setup skf` (and, for an SKF 12 project, `bmad migrate skf`) they
  all give, never SKF 12's installer;
- docs/agents.md lists the first-run starting points Ferris highlights, what
  WS ends with, and the offer Ferris makes before a second workflow;
- docs/verifying-a-skill.md rates each gap it names as Test Skill's Gap
  Severity table does, names every blocking category, and says what the hard
  gate reads and what a blocked run still writes; workflows.md, forge-auto.md,
  campaign.md and architecture.md say the same about a blocked run, a missing
  export and the gap ledger;
- the setup lines of workflows.md and getting-started.md hold a tier tool to
  the minimum tool-requirements.yaml sets and name the statuses the CLI tool
  report prints; workflows.md's setup flags name the halts setup raises;
- the Verify Stack, Refine Architecture, Update, Export, Drop, Audit, Quick
  Skill and Campaign lines of the docs follow the verdict rollup, the
  feasibility-report lookup, the unconsumed-report offer, the snippet timing,
  the drop version rule and envelope, the audit data folder, the quick-skill
  success envelope and batch rule, and the campaign kickoff's facts loader;
- workflows.md, forge-auto.md, agents.md and architecture.md link only to
  source files and sections that exist, and say what each workflow's
  contract does: the pipeline gate, journal and resume, the registry lookup
  and hints, the brief lookup and batch, the stack inputs, the audit's
  upstream and baseline rules, the test exit code, the rename lock, the
  export snippet root, and only settings a customize.toml holds.
- the same pages say that every workflow and Ferris run the customization
  resolver through uv and warn when it cannot run, that a `!` entry drops
  the persistent_facts default, which arrays Ferris's own override file
  adds, how each workflow calls on_complete, and that a chain asks for its
  first workflow's input or halts headless as parse-pipeline.py's
  first_input reports it, and that every pipeline example parses as
  runnable; and workflows.md says what a required-tier miss skips, when an
  audit stops at its baseline, and which warnings a drop can carry.
- docs/_internal/STABILITY.md, the contract the npm package ships, covers
  every `migrate --json` status the helper CLI prints and every key
  migration-1.toml reads, and gives the helper's update steps, exit codes and
  uninstall refusals; Getting Started and the upgrade guide update a
  tag-pinned install by adding it again at the newer tag, and they and the
  README send BMAD v6's custom-module users to the helper command BMAD v6
  names when it stops on skills/module.yaml, then give the pin to write by
  hand, with both lists and `-y`, never the short form that removes any
  other custom module, as the pending release notes in changes/ do; the
  troubleshooting entry quotes what BMAD v6 prints;
- the 13.0.1 follow-ups of #1315: the docs give one command form for
  running migrate by hand, say how `ides` lists add up across config
  files (read through the vendored BMAD v7 resolver), which workflows
  record a commit SHA (a tagline speaks of one in one sentence only), why the skills CLI install shows no install
  message, and, on every pin page, that a later BMAD v6 run must keep
  Skill Forge selected; no page names a release candidate.
- every override form the docs, the skills' Markdown and the customize.toml
  comments show has the type of its bundled value, and BMAD's own check
  takes it; Troubleshooting names the forms that check refuses, which SKF
  reads as before, and says to correct a setting rather than delete it.
- every skills CLI command the docs and skills give, run by npx or by
  another package runner, names the version tools/cli/lib/skills-cli.js
  holds, or is listed in UNPINNED with the reason it names none; it quotes
  a source with a `#` and skips no security review (_skills_commands says
  which commands it does not see); and no paragraph that names the review,
  its table or its question says to answer Yes, in the forms
  _tells_to_say_yes sees.
- Updating BMAD in Getting Started adds each BMAD module at the release the
  install step names, and leaves the override forms to Troubleshooting;
  BMAD Synergy says which BMAD release each difference is about, and puts a
  content skill under `[agent]` in Amelia's own file.

Every slicer asserts its markers, so a renamed heading fails instead of
passing vacuously.
"""

from __future__ import annotations

import ast
import importlib.util
import json
import os
import re
import subprocess
import tomllib
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC = REPO_ROOT / "skills"
DOCS = REPO_ROOT / "docs"
WORKFLOWS = DOCS / "workflows.md"
SKILL_MODEL = DOCS / "skill-model.md"
TROUBLESHOOTING = DOCS / "troubleshooting.md"
AGENTS = DOCS / "agents.md"
VERIFYING = DOCS / "verifying-a-skill.md"
CAMPAIGN_DOC = DOCS / "campaign.md"
FORGE_AUTO = DOCS / "forge-auto.md"
SYNERGY = DOCS / "bmad-synergy.md"
GETTING_STARTED = DOCS / "getting-started.md"
ARCHITECTURE = DOCS / "architecture.md"
TEST_SKILL = SRC / "skf-test-skill"
SCORING_RULES = TEST_SKILL / "references" / "scoring-rules.md"
HARD_GATE = TEST_SKILL / "references" / "step-hard-gate.md"
SCHEMAS = SRC / "bmod-skf" / "scripts" / "schemas"
QUICK = SRC / "skf-quick-skill"
QUICK_EXTRACT = QUICK / "references" / "quick-extract.md"
BATCH_MODE = QUICK / "references" / "batch-mode.md"
HALT_CONTRACT = QUICK / "references" / "halt-contract.md"
RA_REFS = SRC / "skf-refine-architecture" / "references"
FORGER_SKILL = SRC / "skf-forger" / "SKILL.md"
UPDATE_WRITE = SRC / "skf-update-skill" / "references" / "write.md"
VALIDATE_OUTPUT = SRC / "bmod-skf" / "scripts" / "skf-validate-output.py"
STABILITY = DOCS / "_internal" / "STABILITY.md"
MIGRATION_1 = SRC / "bmod-skf" / "migration-1.toml"
MIGRATE_COMMAND = REPO_ROOT / "tools" / "cli" / "commands" / "migrate.js"
STEPS = REPO_ROOT / "tools" / "cli" / "lib" / "steps.js"
SKILLS_CLI_JS = REPO_ROOT / "tools" / "cli" / "lib" / "skills-cli.js"
V13_DEFAULTS_JS = REPO_ROOT / "tools" / "cli" / "lib" / "v13-defaults.js"
UPGRADING = DOCS / "upgrading-to-13.md"
CHANGES = REPO_ROOT / "changes"
# The pin that keeps a BMAD v6 custom module on Skill Forge 12, as run against bmad-method 6.12.4, in the form the docs
# give for writing it by hand: -y, or BMAD v6 defaults to Quick Update, which skips --custom-source, and both lists,
# since with -y and neither list BMAD v6 keeps only its own modules (built in or in its module list): it adds bmm to a
# project without it and removes any other custom module whose source it still has (ui.js getDefaultModules,
# _retainUnavailableInstalledModules). The placeholders keep a shell from running it as it is.
V6_PIN = ("npx bmad-method@6 install --custom-source https://github.com/armelhbobdad/bmad-module-skill-forge@v12.0.1 "
          "--modules <modules> --tools <tools> -y")
# That pin with neither list: no page and no release note gives it.
V6_SHORT_PIN = "npx bmad-method@6 install --custom-source https://github.com/armelhbobdad/bmad-module-skill-forge@v12.0.1 -y"
# The helper command BMAD v6's stop names, which prints the pin with the project's lists filled in (steps.js).
V6_HELPER = "npx bmad-module-skill-forge@13 update"
# The one form the docs give for running migrate by hand, the sidecar_path repair included: `@14`, which npx resolves
# to the newest 14.x, from the project folder, which migrate takes as its project root (#1315). It names the major the
# docs ship with, which test/test-cli-integration.js checks against the helper's own pin.
MIGRATE_DRY_RUN = "npx bmad-module-skill-forge@14 migrate --dry-run"
# BMAD v6's stop: the last two lines of skills/module.yaml, which BMAD v6 prints when it cannot parse the file.
V6_STOP = SRC / "module.yaml"

# SKF 12's installers: SKF 13 is set up by `bmad setup skf`, so no SKF 13 remedy names them.
INSTALLERS = ("npx bmad-module-skill-forge install", "npx bmad-method@6 install")
EXIT_ROW_RE = re.compile(r"^\s*\| (\d+)\s+\| ([a-z-]+)\s+\|", re.M)
BOLD_PATH_RE = re.compile(r"\*\*([^*]+)\*\* \(")
NUMBER_WORDS = {3: "three", 4: "four", 5: "five", 6: "six", 7: "seven"}


def _read(path: Path) -> str:
    assert path.is_file(), f"missing file: {path}"
    return path.read_text(encoding="utf-8")


def _skills_spec() -> str:
    """The skills CLI version SKF's install was tested with and its later fixes, never the next minor: the one constant
    every command of the helper CLI is built from (test/test-cli-pin.js), so an edit there moves this test too."""
    found = re.findall(r"^const SKILLS_CLI = '(skills@~\d+\.\d+\.\d+)';$", _read(SKILLS_CLI_JS), re.M)
    assert len(found) == 1, found
    return found[0]


SKILLS_SPEC = _skills_spec()
SKILLS_CLI = f"npx {SKILLS_SPEC}"


def _core_tools_release() -> str:
    """The BMAD core-tools release the helper CLI's install steps add (CORE_TOOLS_RELEASE in v13-defaults.js). Each skills
    CLI command of the docs that adds the core tools names it too, and no page names another one to add
    (_module_refs). It is not the minimum SKF accepts (REQUIRED_BMAD there)."""
    found = re.findall(r"^const CORE_TOOLS_RELEASE = '(\d+\.\d+\.\d+)';$", _read(V13_DEFAULTS_JS), re.M)
    assert len(found) == 1, found
    return found[0]


CORE_TOOLS_RELEASE = _core_tools_release()


def _required_bmad() -> str:
    """The oldest `bmad` release Skill Forge accepts (REQUIRED_BMAD in v13-defaults.js)."""
    [found] = re.findall(r"^const REQUIRED_BMAD = Object\.freeze\(\{[^}]*?version: '(\d+\.\d+\.\d+)'", _read(V13_DEFAULTS_JS), re.M)
    return found


REQUIRED_BMAD = _required_bmad()


def _slice(text: str, start: str, end: str) -> str:
    assert text.count(start) == 1, f"start marker not found exactly once: {start!r}"
    i = text.index(start)
    j = text.find(end, i + len(start))
    assert j != -1, f"end marker {end!r} not found after {start!r}"
    section = text[i:j]
    assert section.strip(), f"empty slice between {start!r} and {end!r}"
    return section


def _tail(text: str, start: str) -> str:
    """`text` from `start`, which occurs once, to its end."""
    assert text.count(start) == 1, f"start marker not found exactly once: {start!r}"
    return text[text.index(start):]


def _paragraph(text: str, start: str) -> str:
    """The one paragraph of `text` that starts with `start`."""
    paragraphs = [p for p in re.split(r"\n\s*\n", text) if p.lstrip().startswith(start)]
    assert len(paragraphs) == 1, f"one paragraph starting with {start!r} expected, found {len(paragraphs)}"
    return paragraphs[0]


def _quick_section() -> str:
    return _slice(_read(WORKFLOWS), "### Quick Skill (QS)", "**Agent:**")


def _ra_section() -> str:
    return _slice(_read(WORKFLOWS), "### Refine Architecture (RA)", "**Agent:**")


def _exit_codes(table: str) -> dict[str, str]:
    """{code: meaning} from the rows of a markdown table led by Code and Meaning columns."""
    return dict(EXIT_ROW_RE.findall(table))


# --------------------------------------------------------------------------
# Quick Skill: skills modules, the batch refusal and the exit-code map
# --------------------------------------------------------------------------


def test_quick_skill_documents_the_skills_module_shape():
    """#527: the section names the shape quick-extract records and what such a skill documents."""
    sniff = _slice(_read(QUICK_EXTRACT), "### 1.5. Repo-Shape Sniff", "### 2.")
    assert "record `repo_shape: skills-module`" in sniff
    shape = _paragraph(_quick_section(), "**Skills modules:**")
    for token in ("`repo_shape: skills-module`", "`SKILL.md` frontmatter", "`module-help.csv`", "`module.yaml`",
                  "Key Exports", "`exports` of its `metadata.json`", "Usage Patterns", "scope hint",
                  "`scope=<path>` on a batch line", "stays a library"):
        assert token in shape, token
    # #1173: the sniff reads the skills-module helper's answer, so the signals are the helper's rules.
    assert "Read its answer; do not re-derive it from the listing." in sniff
    rules = " ".join(_read(SRC / "bmod-skf" / "scripts" / "skf-skills-module.py").split())
    for signal in ("module.yaml or module-help.csv, which makes it a BMAD v6 module",
                   "a BMAD v7 record folder and a member skill folder", "With --scope-hint, that folder is the only"):
        assert signal in rules, signal


def test_quick_skill_batch_refuses_the_single_target_overrides():
    """#609: `--description` and `--exports` never reach every target of a batch.

    The doc gives the exit code and halt reason batch-mode.md raises before the batch starts
    (SKILL.md On Activation step 5 loads it first under `--batch`).
    """
    before = _slice(_read(BATCH_MODE), "## Before the Batch Starts", "## Input format")
    halt = re.search(r"HARD HALT with \*\*exit code (\d+) \(([a-z-]+)\)\*\*", before)
    assert halt, "the --batch refusal halt not found in batch-mode.md"
    code, reason = halt.groups()
    section = _quick_section()
    assert "globally to every target" not in section
    overrides = _slice(section, "**Per-target overrides**", "**Safety:**")
    heading = overrides.splitlines()[0]
    assert "`--skip-snippet` and `--no-active-pointer` also apply to every target in `--batch`" in heading
    for flag in ("--description", "--exports"):
        [row] = [line for line in overrides.splitlines() if line.startswith(f"- `{flag} ")]
        assert row.endswith("Single-target runs only."), row
    refusal = _paragraph(overrides, "`--description` and `--exports` do not combine with `--batch`")
    assert f"exit `{code}` (`{reason}`)" in refusal
    for token in ("before its first target", "writes no batch summary", "run it on its own"):
        assert token in refusal, token
    assert "no batch summary is written" in before


def test_quick_skill_exit_code_map_matches_the_halt_contract():
    """The headless exit-code map in the docs is halt-contract.md's, code for code (exit 2 included)."""
    contract = _slice(_read(HALT_CONTRACT), "## Exit Codes", "## Result Contract on HARD HALT")
    doc = _slice(_read(WORKFLOWS), "**Exception: `/skf-quick-skill` headless", "3. **Error-variant result contract")
    expected = _exit_codes(contract)
    assert expected.get("2") == "input-invalid"
    assert _exit_codes(doc) == expected


# --------------------------------------------------------------------------
# Refine Architecture: the derived-scope gate and the Refinement Summary
# --------------------------------------------------------------------------


def test_refine_architecture_documents_the_scope_confirmation():
    """#610: the section describes the gate gap analysis shows for a derived scope, and its headless default; #1177:
    both say no gap, issue or improvement is looked for with an out-of-scope skill; #1179: the gate shows too when
    the document names none of the skills."""
    gate = _slice(_read(RA_REFS / "gap-analysis.md"), "**Confirm a derived scope.**", "**Technologies with no skill.**")
    for token in ("Type **C** to keep this scope", "Type skill names to bring them **into** scope",
                  "Type **-skill_name** to take a skill **out** of scope",
                  "keep the derived sets and auto-proceed with [C]",
                  "No gap, issue or improvement is looked for with an out-of-scope skill: the VS verdicts and the "
                  "document's claims that involve one are listed for awareness only and stay out of the refined "
                  "document."):
        assert token in gate, token
    section = _ra_section()
    assert "Gap analysis (confirms a derived scope)" in section
    scope = _paragraph(section, "**Scope:**")
    for token in ("`--scope-skills`", "type `C` to keep the scope", "a skill's name to bring it in",
                  "`-<name>` to take it out", "A headless run keeps the derived scope and logs that decision",
                  "RA looks for no gap, issue or improvement with an out-of-scope skill: it names those skills once",
                  "the VS verdicts and the document's claims that involve one are listed for awareness only and stay "
                  "out of the refined document"):
        assert token in scope, token
    # #1179: a document that names none of the skills shows the confirmation too, to check it is the right one.
    for token in ("When the document names none of the skills, RA keeps every skill in scope and shows them the same "
                  "way, asking you to check that you gave the document you meant",
                  "a headless run keeps every skill, logs that decision and records a `scope_fallback_all_skills` warning"):
        assert token in scope, token
    gap = _read(RA_REFS / "gap-analysis.md")
    assert "Check that `{architecture_doc}` is the document you meant: it names none of these skills." in gap
    assert "record the warning `scope_fallback_all_skills: the document names no inventory skill" in gap


def test_refine_architecture_documents_the_summary_rows_and_next_step():
    """#610, #1176: the rows the section names are rows compile's {changes_rows} writes, and the [CS] or [QS] next step
    is compile's."""
    summary = _slice(_read(RA_REFS / "compile.md"), "### 5. Add Refinement Summary Section", "### 6.")
    rows = _slice(summary, "The script writes the rows in this order", "\n\n")
    output = _paragraph(_ra_section(), "**Output:**")
    for row in ("Not verified (no skill)", "VS Coverage"):
        assert row in rows, row
        assert f"`{row}`" in output, row
    assert "**[CS] Create Skill** or **[QS] Quick Skill** and re-run **[RA]** first" in summary
    for token in ("`@Ferris CS` or `@Ferris QS`", "run RA again before Stack Skill",
                  "when RA used one", "the document mentions but no skill covers"):
        assert token in output, token


# --------------------------------------------------------------------------
# Skill model: confidence_tier scales, a stack's distribution and where an update records itself
# --------------------------------------------------------------------------


def _validate_output():
    spec = importlib.util.spec_from_file_location("skf_validate_output_user_docs", VALIDATE_OUTPUT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _tier_verdict(gate, skill_type: str, tier: str) -> str:
    """How the export gate takes `tier` in a `skill_type` skill: accepted, warned or rejected."""
    required, enums, _ = gate({"name": "demo", "version": "1.0.0", "skill_type": skill_type,
                               "source_authority": "community", "exports": ["demo"],
                               "generation_date": "2026-09-30", "confidence_tier": tier})
    if any(issue["field"] == "confidence_tier" for issue in enums):
        return "rejected"
    if any(issue["field"] == "confidence_tier" for issue in required):
        return "warned"
    return "accepted"


def _tiers(words: str) -> list[str]:
    """The names in a list such as "Quick, Forge, Forge+ or Deep"."""
    return re.split(r", | or ", words)


def test_skill_model_gives_confidence_tier_the_export_gate_scales():
    """#552: a single skill holds its forge tier, a stack the dominant confidence tier of its libraries.

    The export gate accepts exactly those scales, and takes a stack's forge tier with a warning.
    """
    paragraph = _paragraph(_read(SKILL_MODEL), "Two fields are easy to mix up.")
    single = re.search(r"holds the forge tier a single skill like this one was compiled at \(([^)]+)\)", paragraph)
    stack = re.search(r"A stack skill records there the dominant confidence tier of its libraries \(([^)]+)\)",
                      paragraph)
    assert single and stack, paragraph
    forge_tiers, stack_tiers = _tiers(single.group(1)), _tiers(stack.group(1))
    gate = _validate_output().validate_metadata_export_gate
    for tier in forge_tiers:
        assert _tier_verdict(gate, "single", tier) == "accepted", tier
        assert _tier_verdict(gate, "stack", tier) == "warned", tier
    for tier in stack_tiers:
        assert _tier_verdict(gate, "stack", tier) == "accepted", tier
        assert _tier_verdict(gate, "single", tier) == "rejected", tier
    assert "keeps its forge tier in `forge_tier`" in paragraph
    assert ("Export Skill still accepts a forge tier from a stack made by an earlier SKF version, with a warning "
            "that running Stack Skill again records the dominant tier") in paragraph
    template = _read(SRC / "skf-create-stack-skill" / "assets" / "metadata-contract.md")
    assert f'"forge_tier": "{{{"|".join(forge_tiers)}}}"' in template
    assert f'"confidence_tier": "{{{"|".join(stack_tiers)}}}"' in template


def test_skill_model_says_what_a_stack_distribution_counts(tmp_path):
    """#528: a stack's `confidence_distribution` counts each library once, so its bins sum to `library_count`.

    The stack validator checks that sum, so bins that count provenance entries instead are an issue.
    """
    paragraph = _paragraph(_read(SKILL_MODEL), "Two fields are easy to mix up.")
    assert ("In a stack it counts each library once, by the library's tier, so its bins sum to `library_count`."
            in paragraph)
    validate_stack_counts = _validate_output().validate_stack_counts
    meta = {"library_count": 3, "integration_count": 0}
    for bins, fits in (({"t1": 2, "t1_low": 1, "t2": 0, "t3": 0}, True),
                       ({"t1": 15, "t1_low": 7, "t2": 0, "t3": 0}, False)):  # 22 provenance entries, 3 libraries
        issues, _ = validate_stack_counts(tmp_path, {**meta, "confidence_distribution": bins})
        assert any(issue["field"] == "confidence_distribution" for issue in issues) != fits, bins


def test_skill_model_says_where_an_update_records_itself():
    """#548: an update writes `last_update` and `update_type` into provenance-map.json, never into metadata.json."""
    write = _read(UPDATE_WRITE)
    metadata = _slice(write, "### 2. Prepare the Write Inputs", "### 3.")
    assert "the `metadata` call removes either key an older SKF version left in metadata.json" in metadata
    provenance = _slice(write, "### 3. Write Updated provenance-map.json", "### 3b.")
    for key in ('"last_update"', '"update_type"'):
        assert key in provenance, key
    doc = _read(SKILL_MODEL)
    excerpt = _slice(doc, "```json\n{\n  \"name\": \"oms-cognee\"", "\n```\n")
    assert "last_update" not in excerpt and "update_type" not in excerpt
    omitted = _paragraph(doc, "Fields omitted from this excerpt for brevity:")
    for token in ("records `last_update` and `update_type` at the top level of `provenance-map.json`",
                  "an update removes both from `metadata.json`", "`generation_date`"):
        assert token in omitted, token


# --------------------------------------------------------------------------
# Troubleshooting and the Ferris page
# --------------------------------------------------------------------------


def test_troubleshooting_names_ferris_install_halts_and_the_installer():
    """#608: Ferris stops on missing scripts, as setup does. SKF 13 reads its config only through the preflight,
    so Ferris's first step checks the helpers without a halt of its own, and the missing-scripts halt and KI name
    `bmad setup skf`, never an installer. The troubleshooting entries for a project SKF 13 is not set up in, and
    one that holds only SKF 12's config, give the same remedies."""
    forger = _read(FORGER_SKILL)
    guard = _slice(forger, "1. **Helper check.**", "\n").replace("**", "")
    scripts = _slice(forger, "2. **Preflight.**", "Otherwise run it once").replace("**", "")
    ki = _slice(forger, "- **KI**:", "\n")
    assert "HALT" not in guard and "config.yaml" not in guard
    assert "Cannot initialize. SKF is not set up in this project" in scripts
    for name, text in (("missing scripts", scripts), ("KI", ki)):
        assert "bmad setup skf" in text, name
        for command in INSTALLERS:
            assert command not in text, (name, command)
    troubleshooting = _read(TROUBLESHOOTING)
    # With SKF's scripts missing, setup stops on its flag parser before the preflight, and Ferris on the preflight.
    scripts_entry = _slice(troubleshooting,
                           '### "Setup cannot proceed: skf-setup-args.py could not read the flags"', "\n### ")
    assert '"Cannot initialize. SKF is not set up in this project (`skf-preflight.py` not found)"' in scripts_entry
    for token in ("Setup cannot proceed: skf-preflight.py was not found, so SKF is not set up in this project",
                  "ask your agent to run `bmad setup skf`", "start Ferris again and give him SF",
                  "KI says so when the knowledge index is missing", "since Skill Forge 12 had no `_bmad/skf/scripts/`"):
        assert token in scripts_entry, token
    entry = _slice(troubleshooting, '### "Setup cannot proceed: SKF is not set up in this project"', "\n### ")
    assert '"Cannot initialize. SKF is not set up in this project"' in entry
    for text in (scripts_entry, entry):
        for command in INSTALLERS:
            assert command not in text, ("troubleshooting", command)
    for token in ("`bmad setup skf` writes SKF's config", "ask your agent to run `bmad setup skf`",
                  "start Ferris again and give him SF",
                  "(Test Skill and Audit Skill also show its code, `CONFIG_MISSING`)",
                  "\"SKF cannot load its config:\"", "`CONFIG_MALFORMED`", "`SIDECAR_UNDEFINED`"):
        assert token in entry, token
    assert "SKF never writes its own config" not in entry
    # bmad setup skf keeps an existing value, so SIDECAR_UNDEFINED has an entry of its own with the fix that works.
    sidecar = _slice(troubleshooting, '### "Cannot initialize. sidecar_path holds the placeholder {value}"', "\n### ")
    for token in ("`SIDECAR_UNDEFINED`", "`bmad setup skf` keeps a value that is already there",
                  'sidecar_path = "{project-root}/_bmad/_memory/forger-sidecar"', "`_bmad/custom/config.toml`",
                  f"from the project folder, run `{MIGRATE_DRY_RUN}`, then the same with `--yes`"):
        assert token in sidecar, token
    assert "which `bmad setup skf` does not fix: see the next entry" in entry
    # Halt messages carried over from 12.0.1 say "Re-install SKF": on SKF 13 that is setup, after a re-add with
    # the skills CLI when a skill's own files are missing, never the old installer. From 14.0 the messages name
    # that step themselves (#1315 item 15), and the entry still explains the older wording.
    reinstall = _slice(troubleshooting, '### A message says "Re-install SKF"', "\n### ")
    for token in (
        "Since Skill Forge 14.0, a halt message names the step that brings back a missing file",
        'A Skill Forge 13.0 message ends with "Re-install SKF" or "Re-install SKF, then re-run ..." instead',
        "`bmad setup skf`",
        "reinstalls the module scripts in `_bmad/skf/scripts/`",
        "add Skill Forge again with the skills CLI at the version you have installed",
        f'{SKILLS_CLI} add "armelhbobdad/bmad-module-skill-forge#v<version>" --skill "*"',
        "Run the command in your own terminal, not through your agent, and read the security findings",
        "`version` under `[bmod]` in `bmod-skf/bmod.toml`",
    ):
        assert token in reinstall, token
    for command in INSTALLERS:
        assert command not in reinstall, ("troubleshooting", command)
    legacy = _slice(troubleshooting, '### "Setup cannot proceed: this project holds the SKF 12 config"', "\n### ")
    for token in ("`_bmad/skf/config.yaml`", "`CONFIG_LEGACY`", "SKF 12 files remain in this project",
                  "when SKF 13's scripts are installed but BMAD's config has no `[modules.skf]` table",
                  "stops earlier, on the missing scripts",
                  "then `bmad migrate skf`, which moves the Skill Forge 12 files into a backup",
                  "[Upgrading to SKF 13](/docs/upgrading-to-13.md)", "stay on Skill Forge 12"):
        assert token in legacy, token
    for command in INSTALLERS:
        assert command not in legacy, ("troubleshooting", command)


def test_agents_doc_lists_the_first_run_paths_ferris_highlights():
    """Ferris's first-run greeting and the Ferris page name the same starting points, in the same order."""
    greeting = _slice(_read(FORGER_SKILL), "6. **Greet, then dispatch or wait.**", "\n")
    paths = BOLD_PATH_RE.findall(_slice(greeting, "On a first run", "Otherwise"))
    assert "forge-auto `<repo-or-doc-url>`" in paths
    doc = _paragraph(_read(AGENTS), "On your first run")
    assert BOLD_PATH_RE.findall(doc) == paths
    assert f"points you to {NUMBER_WORDS[len(paths)]} places to start" in doc


def test_agents_doc_says_what_ws_ends_with():
    """WS lists each skill's stage, then the next code for each skill in flight; the menu row says the same."""
    ws = _slice(_read(FORGER_SKILL), "- **WS**:", "## Pipeline Mode")
    stages = re.search(r"List each skill with its stage (\([^)]+\))", ws)
    assert stages, "WS stage list not found"
    assert "then end with the recommended codes" in ws
    [row] = [line for line in _read(AGENTS).splitlines() if line.startswith("| 17 | WS |")]
    assert f"Show where each skill stands {stages.group(1)}" in row
    assert "the next code to run for each skill in flight" in row


def test_agents_doc_describes_the_second_workflow_offer():
    """A single code picked after another workflow ran first recommends a fresh session carrying the rest of the
    chain, says what each option trades and comes once per session (#1171)."""
    dispatch = _slice(_read(FORGER_SKILL), "- **Any other single code**", "\n")
    for token in ("When another workflow already ran in this session", "the command to paste into a fresh session",
                  "(for example `@Ferris TS[cocoindex] EX`): it starts from a clean context",
                  "keeps its own questions and a chain takes its workflows' default answers",
                  "When the rest of the chain holds more than this pick (CA, RS and DS always run alone)",
                  "the rest of the chain run now as a pipeline", "keeps this session's context and takes the default "
                  "answers", "only when the user asks for that", "Give this advice once per session"):
        assert token in dispatch, token
    menu = _paragraph(_read(AGENTS), "Ferris shows his menu as a numbered table")
    for token in ("the first time you pick one after another workflow already ran in the same session",
                  "recommends the command to paste into a new session", "`@Ferris TS[cocoindex] EX`",
                  "starts from a clean context, where one workflow pasted alone keeps its own questions and a chain "
                  "takes its workflows' default answers", "When more steps follow your pick, he also offers the "
                  "remaining steps chained now as a pipeline, which keeps this session's context and takes the "
                  "default answers.", "He runs your pick in place, with its own questions, only if you ask.",
                  "He gives this advice once per session."):
        assert token in menu, token


def test_agents_doc_describes_a_goal_ki_and_no_short_greeting():
    """#1171: a described goal gets a recommendation (a headless start stops naming it), KI explains the fragment
    you name, the QS highlight says what QS enables, and no compact greeting is left to set."""
    forger = _read(FORGER_SKILL)
    agents = _read(AGENTS)
    goal = _slice(forger, "- **A described goal**", "\n")
    assert "**No workflow named.**" in goal
    menu = _paragraph(agents, "Ferris shows his menu as a numbered table")
    assert ("Describe what you want done instead, such as \"I want skills for my whole monorepo\", and Ferris "
            "answers with the code, alias or chain the skill lifecycle recommends for it, then waits for your pick "
            "(a headless start stops with \"No workflow named\" and names the recommendation).") in menu
    assert "then offer in one line to explain any fragment by name" in _slice(forger, "- **KI**:", "\n")
    [row] = [line for line in agents.splitlines() if line.startswith("| 16 | KI |")]
    assert "and explain the one you name" in row
    qs = "a skill from a GitHub URL or package name in under a minute, its public API read from the source"
    assert f"**QS** (fastest trial: {qs})" in forger
    assert f"**QS** (the fastest trial: {qs})" in _paragraph(agents, "On your first run")
    memory = _slice(agents, "**Memory:**", "[Getting Started")
    assert "set `headless_mode: true` to make headless the default." in memory
    assert "short greeting" not in memory
    assert "greet you briefly" not in _read(GETTING_STARTED)


# --------------------------------------------------------------------------
# Test Skill: gap severities, the hard gate and what a blocked run writes
# --------------------------------------------------------------------------

SEVERITY_ROW_RE = re.compile(r"^\| (Critical|High|Medium|Low|Info)\s+\| `([a-z-]+)`\s+\| (.+?) \|$", re.M)
DOC_SEVERITY_ROW_RE = re.compile(r"^\| \*\*(Critical|High|Medium|Low|Info)\*\* \| (.+) \|$", re.M)
# (phrase in the docs table, category in scoring-rules.md, a word of that category's criteria)
DOC_GAP_EXAMPLES = (
    ("A wrong signature", "signature-mismatch", "Wrong signature"),
    ("or a fabricated one", "fabricated-signature", "Fabricated signature"),
    ("a broken reference in a stack skill", "broken-reference", "Broken reference"),
    ("An inaccurate reference in a stack skill", "inaccurate-reference", "Inaccurate reference"),
    ("a reference whose real path leads outside the skill", "reference-escape", "real path leaves the skill"),
    ("a split-body mismatch", "split-body-mismatch", "document one export differently"),
    ("stats that count every export as documented", "numerator-inflation", "`stats.exports_documented`"),
    ("a missing required section, an unbalanced code fence", "structural", "a missing required section"),
    ("A missing export", "missing-export", "Missing export"),
    ("stale documentation", "stale-documentation", "not a fabricated signature"),
    ("an incomplete integration pattern in a stack skill", "integration-pattern", "Incomplete integration pattern"),
    ("a code fence with no language tag", "structural", "without a language tag"),
    ("a provenance line that is not the definition line", "provenance-line", "not the definition of an export"),
    ("discovery testing not performed", "discovery", "Discovery testing not performed"),
    # #678: a documented name the source still declares outside the surface is an Info observation
    ("a documented extra", "observation", "a documented extra"),
)


def _severity_rows() -> list[tuple[str, str, str]]:
    """(severity, category, criteria) for each row of scoring-rules.md's Gap Severity table."""
    table = _tail(_read(SCORING_RULES), "## Gap Severity")
    rows = SEVERITY_ROW_RE.findall(table)
    assert len(rows) > 20, "Gap Severity rows not found"
    return rows


def _doc_severities() -> dict[str, str]:
    table = _slice(_read(VERIFYING), "### Gap severities", "### Score report output")
    rows = dict(DOC_SEVERITY_ROW_RE.findall(table))
    assert list(rows) == ["Critical", "High", "Medium", "Low", "Info"], list(rows)
    return rows


def _severity_of(category: str, criteria: str) -> str:
    [severity] = [s for s, c, text in _severity_rows() if c == category and criteria in text]
    return severity


def test_docs_gap_table_rates_each_example_as_scoring_rules_does():
    """#583, #545: each gap the docs table names sits in the row of the severity the Gap Severity table gives it."""
    doc = _doc_severities()
    for phrase, category, criteria in DOC_GAP_EXAMPLES:
        severity = _severity_of(category, criteria)
        assert phrase in doc[severity], (phrase, severity)
        others = [name for name, row in doc.items() if name != severity and phrase in row]
        assert not others, (phrase, others)


def test_docs_gap_table_names_every_blocking_category():
    """Every Critical and High category the hard gate blocks on has an example in the docs table.

    Discovery runs after the gate, so its High row blocks nothing, and the note under the table says so.
    """
    documented = {(category, _severity_of(category, criteria)) for _, category, criteria in DOC_GAP_EXAMPLES}
    blocking = {(category, severity) for severity, category, _ in _severity_rows()
                if severity in ("Critical", "High") and category != "discovery"}
    assert blocking <= documented, sorted(blocking - documented)
    discovery = {severity for severity, category, _ in _severity_rows() if category == "discovery"}
    assert discovery == {"High", "Medium", "Info"}
    assert "Discovery testing runs after the gate" in _read(SCORING_RULES)
    severities = _slice(_read(VERIFYING), "### Gap severities", "### Score report output")
    assert "blocks a run on any Critical or High gap, before scoring" in _read(SCORING_RULES)
    assert "Critical and High gaps found before scoring block the run at the [hard gate](#hard-gate)" in severities
    note = _paragraph(severities, "Discovery testing")
    assert "a discovery gap (Info, Medium or High) is counted in the Gap Report and blocks nothing" in note


def test_docs_say_a_signature_mismatch_and_a_missing_export_as_test_skill_rates_them():
    """A signature mismatch is Critical and blocks; a missing export is Medium and only lowers the score."""
    assert _severity_of("signature-mismatch", "Wrong signature") == "Critical"
    assert _severity_of("missing-export", "Missing export") == "Medium"
    verifying = _read(VERIFYING)
    assert "rates a signature mismatch as a Critical gap, which stops the test at its [hard gate](#hard-gate)" \
        in verifying
    assert "High-severity gap" not in verifying
    gate = _paragraph(_slice(verifying, "### Hard gate", "### Pass/fail"), "Before scoring")
    assert "a missing export, for example, is Medium, so it lowers Export Coverage" in gate
    forge_auto = _read(FORGE_AUTO)
    assert "A missing export is a Medium gap, so it lowers the score and blocks nothing on its own." in forge_auto
    assert "Any Critical or High gap, such as a wrong or fabricated signature, also stops the pipeline at TS" \
        in forge_auto
    hard = [line for line in _read(CAMPAIGN_DOC).splitlines()
            if line.startswith("- **Hard gate** (`zero-critical-high`)")]
    assert len(hard) == 1
    for token in ("such as a wrong or fabricated signature or a broken reference",
                  "A missing export does not trip this gate: Test Skill rates it Medium",
                  "(/docs/verifying-a-skill.md#gap-severities)"):
        assert token in hard[0], token


def test_docs_say_what_the_hard_gate_reads_and_a_blocked_run_writes():
    """The gate reads the gap ledger; a blocked run writes its Gap Report and FAIL record, then exits 2."""
    front = yaml.safe_load(_read(HARD_GATE).split("---")[1])
    ledger = front["ledgerFile"].rsplit("/", 1)[1]
    assert ledger == "test-findings-{run_id}.json"
    gate = _paragraph(_slice(_read(VERIFYING), "### Hard gate", "### Pass/fail"), "Before scoring")
    for token in (f"`{ledger}`", "reads the run's gap ledger", "It writes the Gap Report, with the blocking gaps first",
                  "a FAIL result record whose `halt_reason` is `hard-gate-blocked`",
                  "runs the `on_complete` hook and the health check, then exits with code 2",
                  "`@Ferris US <name> --from-test-report`"):
        assert token in gate, token
    # The headless contract lives in references/invocation-contract.md (#600).
    skill = _read(TEST_SKILL / "references" / "invocation-contract.md")
    [row] = [line for line in skill.splitlines() if re.match(r"\| 2 +\| fail / FAIL ", line)]
    assert '`halt_reason: "hard-gate-blocked"`' in row
    assert "which still writes the Gap Report and its FAIL result contract" in skill
    exits = _paragraph(_slice(_read(WORKFLOWS), "### Test Skill (TS)", "**Agent:**"), "**Verdicts and exit codes")
    for token in ("`2` FAIL", "A run the hard gate blocks on a Critical or High gap is a FAIL as well",
                  "writes the Gap Report and a FAIL result record", "runs `on_complete` and the health check",
                  "has `exit_code` `2`", "its result line, printed on stderr instead of stdout",
                  '`status: "error"`', '`halt_reason: "hard-gate-blocked"`'):
        assert token in exits, token
    contract = _slice(skill, "## Result Envelope (Headless)", "| `halt_reason` | Raised by |")
    assert "on stdout and a halt's or a blocked run's on stderr" in contract and "hard gate blocked" in contract
    tree = _slice(_read(ARCHITECTURE), "## Workspace Artifacts", "### Pipeline Result Contracts")
    assert f"├── {ledger}" in tree


# --------------------------------------------------------------------------
# Tool minimums: setup's tier, the CLI tool report and the setup flags
# --------------------------------------------------------------------------


def _ast_grep_minimum() -> str:
    tools = yaml.safe_load(_read(SRC / "bmod-skf" / "scripts" / "shared" / "tool-requirements.yaml"))["tools"]
    assert tools["ast_grep"]["kind"] == "tier"
    return tools["ast_grep"]["minimum"]


def test_docs_hold_a_tier_tool_to_its_minimum():
    """#577: a tier tool below its minimum counts toward no tier, so an old ast-grep leaves you at Quick."""
    older = f"an ast-grep older than {_ast_grep_minimum()} leaves you at Quick"
    detect = _read(SRC / "skf-init-forge" / "references" / "detect-and-tier.md")
    assert "A tier tool below its minimum version binds `false` here, like a missing one" in detect
    assert "tool_below_minimum: " in _read(SRC / "bmod-skf" / "scripts" / "skf-emit-result-envelope.py")
    purpose = _paragraph(_slice(_read(WORKFLOWS), "### Setup Forge (SF)", "**Agent:**"), "**Purpose:**")
    for token in ("counts only at its minimum version or newer", older, "an upgrade line in FORGE STATUS",
                  "a `tool_below_minimum` warning in `SKF_SETUP_RESULT_JSON`", "skills/bmod-skf/scripts/shared/tool-requirements.yaml"):
        assert token in purpose, token
    started = _read(GETTING_STARTED)
    assert started.count(older) == 2  # step 1 of "Your first skill" and the prerequisites
    report = _slice(started, "### The tool report", "\n---\n")
    for token in (f"With an ast-grep older than {_ast_grep_minimum()}, `@Ferris SF` leaves you at Quick",
                  "a `tool_below_minimum` warning", "never lowers your tier"):
        assert token in report, token
    assert "detects which ones you have and their versions" in started


def test_getting_started_names_the_statuses_the_tool_report_prints():
    """Every status the docs list is a label tool-check.js prints, and the report follows install, update and status."""
    check = _read(REPO_ROOT / "tools" / "cli" / "lib" / "tool-check.js")
    for label in ("'ok'", "`upgrade to >= ${row.minimum}`", "'missing'", "'installed, version unknown'",
                  "`optional, ${tiers[0]} tier`", "'optional, runs through npx'"):
        assert label in check, label
    report = _slice(_read(GETTING_STARTED), "### The tool report", "\n---\n")
    for token in ("`ok`", "`upgrade to >= <minimum>`", "`missing`", "`optional`", "`installed, version unknown`",
                  "never changes the command's exit code", "never runs `npx`",
                  "upgrade to >= " + _ast_grep_minimum(), "`optional, runs through npx`",
                  # #1339 F1: the 3.0 and 4.0 lists gave skill_check a version_command, so only 5.0 to 13.0 lose it
                  "The report has no line for skill-check or for a security scanner, even in a project whose Skill "
                  "Forge 5.0 to 13.0 still lists them"):
        assert token in report, token
    commands = _slice(_read(GETTING_STARTED), "### The helper CLI", "### The tool report")
    install = next(line for line in commands.splitlines() if "skill-forge@latest update" in line)
    assert ("print the install steps or the Skill Forge update steps above, with Skill Forge pinned to the helper's version, and change "
            "nothing") in install
    assert "they add the migration step after setup" in install
    status = next(line for line in commands.splitlines() if "skill-forge status" in line)
    for token in ("your `[modules.skf]` settings and your forge tier. Below them it prints the "
                  "[tool report](#the-tool-report)",
                  "each tool installed now against its minimum version, with the command that upgrades it",
                  "and then any Skill Forge 12 files a migration would move"):
        assert token in status, token


def test_setup_flag_lines_name_the_halts_setup_raises():
    """#594: a mistyped tier or orphan action halts, and `--quiet` is an alias of `--headless`."""
    # The flag rows moved to the lifted Invocation Contract (#600); the halt stays in SKILL.md.
    contract = _read(SRC / "skf-init-forge" / "references" / "invocation-contract.md")
    for token in ("`--quiet` (an alias of `--headless`", "`--require-tier <tier>`", "`step 1:detect-tools`"):
        assert token in contract, token
    assert "on-activation:orphan-action-invalid" in _read(SRC / "skf-init-forge" / "SKILL.md")
    lines = _slice(_read(WORKFLOWS), "### Setup Forge (SF)", "**Agent:**").splitlines()
    require = next(line for line in lines if line.startswith("- `--require-tier="))
    for token in ("(or `--require-tier <tier>`)", "one of the four tier names exactly", "is no miss",
                  "`blocked` with `error.phase` `step 1:detect-tools`"):
        assert token in require, token
    orphan = next(line for line in lines if line.startswith("- `--orphan-action="))
    assert "Any other value halts the run before setup does anything (`error.phase` " \
           "`on-activation:orphan-action-invalid`)" in orphan
    quiet = next(line for line in lines if line.startswith("- `--quiet`"))
    assert "an alias of `--headless`" in quiet and "`quiet-default`" in quiet


# --------------------------------------------------------------------------
# Verify Stack and Refine Architecture: the verdicts and the report lookup
# --------------------------------------------------------------------------


def _rollup():
    path = SRC / "skf-verify-stack" / "scripts" / "skf-verdict-rollup.py"
    spec = importlib.util.spec_from_file_location("skf_verdict_rollup_user_docs", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.rollup


def _counts(**overrides) -> dict:
    counts = {"coveragePercentage": 100, "missingCount": 0, "coveredCount": 2, "replacedCount": 0,
              "pairsBlocked": 0, "pairsRisky": 0, "pairsPlausible": 0, "pairsVerified": 0}
    return {**counts, **overrides}


def test_docs_give_the_verdicts_the_rollup_returns():
    """#590, #599: no pair between covered technologies is CONDITIONALLY_FEASIBLE, and a vacuous run finishes."""
    rollup = _rollup()
    zero_pairs = rollup(_counts())
    assert zero_pairs["overallVerdict"] == "CONDITIONALLY_FEASIBLE"
    assert "zero-integration-pairs" in zero_pairs["matchedConditions"]
    assert rollup(_counts(pairsVerified=1))["overallVerdict"] == "FEASIBLE"
    for counts in (_counts(coveragePercentage=0, coveredCount=0, missingCount=2), _counts(pairsBlocked=1)):
        assert rollup(counts)["overallVerdict"] == "NOT_FEASIBLE", counts
    exits = _read(SRC / "skf-verify-stack" / "references" / "exit-codes.md")
    assert "analysis-halted" not in exits and not re.search(r"^\| 8 ", exits, re.M)
    # No SKF producer writes a stack manifest's `integration_patterns` (a stack's metadata.json carries
    # `integration_pairs`, and the inventory no integration field), so the pairs come from prose alone.
    integrations = _read(SRC / "skf-verify-stack" / "references" / "integrations.md")
    for token in ("**Prose co-mention:** step 2's mentions run already found the candidate pairs.",
                  "draws them only in fenced code, such as a Mermaid diagram, which the mentions helper never reads"):
        assert token in integrations, token
    for gone in ("**Source preference:**", "(fallback only)", "stack manifest", "`source: prose co-mention`"):
        assert gone not in integrations, gone
    verdicts = _paragraph(_slice(_read(WORKFLOWS), "### Verify Stack (VS)", "**Agent:**"), "**Verdicts:**")
    for token in ("every integration pair is `Verified`",
                  "VS takes integration pairs from the architecture document's prose, never from a Mermaid diagram.",
                  "finds no pair between two or more covered technologies",
                  "ends `CONDITIONALLY_FEASIBLE`", "A weak result never stops VS early", "finishes `NOT_FEASIBLE`"):
        assert token in verdicts, token
    synergy = _paragraph(_read(SYNERGY), "**What flows back:** A feasibility report")
    for token in ("A pair is Verified only when one of its two skills cites the other",
                  "VS takes the pairs from your document's prose, never from a Mermaid diagram",
                  "the verdict is CONDITIONALLY_FEASIBLE", "VS finishes its report, with NOT_FEASIBLE"):
        assert token in synergy, token
    for text in (integrations, verdicts, synergy):
        assert "integration_patterns" not in text


def test_refine_architecture_documents_the_report_lookup_and_its_halt():
    """RA offers the newest [VS] report it finds, and stops with exit 2 on a report that breaks the contract; since
    #1179 it also offers the document that report verified, outside headless."""
    init = _read(RA_REFS / "init.md")
    for token in ("--locate", "the `-latest` report", "press Enter to use it",
                  "`--vs-report-path none` answers the report question", 'halt_reason: "input-invalid"',
                  "a `schemaVersion` other than `1.0`", "a second verdict table", "`unknownTokens`"):
        assert token in init, token
    lookup = _paragraph(_ra_section(), "**Feasibility report:**")
    for token in ("`feasibility-report-<slug>-latest.md`", "press Enter to use it",
                  "A headless run uses it and logs that it did", "`--vs-report-path none` to refine without one",
                  "exit `2` (`input-invalid`)"):
        assert token in lookup, token
    # #1179: the report's architectureDoc becomes the architecture question's default, never in headless.
    for token in ("When that report names the architecture document it verified and the file exists, RA offers it as "
                  "the architecture document too (press Enter to use it)",
                  "says which document the report verified when you refine another",
                  "a headless run still needs `--architecture-doc`"):
        assert token in lookup, token
    for token in ("The [VS] report verified `{vs_architecture_doc}`: press Enter to use it, or give another path.",
                  "since headless never takes `{vs_architecture_doc}` as its default",
                  "verified `{architectureDoc}`, not `{architecture_doc}`: its verdicts are about that document."):
        assert token in init, token
    [line] = [line for line in _read(WORKFLOWS).splitlines()
              if line.startswith("- **`/skf-refine-architecture` (RA)**")]
    assert ("(`input-invalid` also covers a Verify Stack report with a `schemaVersion` other than `1.0`, a missing or "
            "doubled verdict table, or an unknown verdict token)") in line


# --------------------------------------------------------------------------
# Update, Export, Drop and Audit lines
# --------------------------------------------------------------------------


def test_docs_describe_the_unconsumed_test_report_offer():
    """A plain update offers an unconsumed failing report; a headless one warns `unconsumed-test-report`."""
    init = _read(SRC / "skf-update-skill" / "references" / "load-baseline.md")
    for token in ("### 4b. Offer an Unconsumed Test Report", "`testResult` is `fail` or `pass-with-drift`",
                  "- **[G]:**", "- **[S]:**", "add `unconsumed-test-report: {unconsumed_test_report}`"):
        assert token in init, token
    modes = _paragraph(_slice(_read(WORKFLOWS), "### Update Skill (US)", "**Agent:**"), "**Modes:**")
    for text in (modes, _read(FORGE_AUTO)):
        for token in ("a failed or pass-with-drift", "newer than the skill", "no repair has applied", "(`[G]`)",
                      "(`[S]`)", "a headless run checks the source and adds an `unconsumed-test-report` warning"):
            assert token in text, token
    assert "routes each gap by its category, so a missing export" in modes
    # #1185's cap rule: a FAIL a cap forced is not offered a repair first
    assert "For a FAIL a cap forced, it names the cap and offers `[S]` first, since no skill edit lifts a cap" in modes
    assert "does not read the test report" not in _read(FORGE_AUTO)


def test_export_line_names_the_test_warnings_and_the_snippet_timing():
    """Export warns on an inconclusive or drift-only pass and writes each snippet last."""
    load = _read(SRC / "skf-export-skill" / "references" / "load-skill.md")
    assert "- `pass-with-drift`: warn" in load and "- `inconclusive`: warn" in load
    timing = _slice(_read(SRC / "skf-export-skill" / "SKILL.md"), "- **Snippet timing:**", "\n")
    assert "as step 3's last write" in timing and "as it was" in timing
    update_context = _read(SRC / "skf-export-skill" / "references" / "update-context.md")
    assert "a run with passive context off has none" in update_context
    good = _paragraph(_slice(_read(WORKFLOWS), "### Export Skill (EX)", "**Agent:**"), "**Good to know:**")
    for token in ("its last test was inconclusive or passed only under `--allow-workspace-drift`",
                  "With passive context on (the default), it writes each skill's `context-snippet.md` last",
                  "a cancelled or halted export leaves the snippet as it was",
                  "`passive_context: false`", "such a run writes no snippet and asks no snippet-root question"):
        assert token in good, token


def test_drop_lines_give_the_version_rule_and_the_envelope_fields():
    """A headless manifest drop needs `version`; a draft takes no single version; the envelope fields exist."""
    select = _read(SRC / "skf-drop-skill" / "references" / "select.md")
    assert "With no `version` argument, headless mode HALTs (exit code 2, `halt_reason: \"input-missing\"`" in select
    assert "HALT (exit code 2, `halt_reason: \"input-invalid\"`, phase `select:scope`) in either mode" in select
    safety = _paragraph(_slice(_read(WORKFLOWS), "### Drop Skill (DS)", "**Agent:**"), "**Safety:**")
    for token in ("needs `version=all` or the one version to drop",
                  "exit `2` (`input-missing`) before it changes anything",
                  "A specific version for a draft skill", "exit `2` (`input-invalid`) in every mode"):
        assert token in safety, token
    schema = json.loads(_read(SCHEMAS / "skf-drop-skill-result-envelope.v1.json"))
    [line] = [line for line in _read(WORKFLOWS).splitlines() if line.startswith("- **`/skf-drop-skill` (DS)**")]
    for field in ("would_delete", "result_path", "error"):
        assert field in schema["properties"], field
        assert f"`{field}` (" in line, field


def test_audit_section_names_the_version_it_reads_and_its_data_folder():
    """The audit reads the `active` link's version with an Info note (#1132), stops to offer [M] only when that
    version has no provenance map and the manifest's has one, and keeps its JSON per run."""
    init = _read(SRC / "skf-audit-skill" / "references" / "init.md")
    assert "**[M] Audit the manifest's version ({active_version})**" in init
    assert ("Only when `paths.provenance_map.path` is null and `candidates.manifest.provenance_map` is set (the "
            "link's version has no provenance map and the manifest's has one), present the manifest-vs-symlink "
            "gate instead of the note") in init
    front = yaml.safe_load(_read(SRC / "skf-audit-skill" / "references" / "report.md").split("---")[1])
    assert front["auditDataFolder"] == "{forge_version}/.skf-audit/{timestamp}"
    section = _slice(_read(WORKFLOWS), "### Audit Skill (AS)", "**Agent:**")
    version = _paragraph(section, "**Version read:**")
    assert "the version the skill's `active` link names" in version
    assert ("In that case it goes on with an Info note that names both versions, `@Ferris EX` to reconcile the "
            "manifest, and the `skill_path` that audits the manifest's version instead.") in version
    assert ("Only when the link's version has no provenance map and the manifest's has one does an interactive "
            "run stop and offer `[M]` to audit the manifest's version") in version
    output = _paragraph(section, "**Output:**")
    assert "`forge-data/<name>/<version>/.skf-audit/<timestamp>/`" in output
    drift = _paragraph(section, "**Doc drift:**")
    assert "`blob/main` page" in drift and "records the raw README at the ref the skill was built from" in drift
    assert "├── .skf-audit/{timestamp}/" in _slice(_read(ARCHITECTURE), "## Workspace Artifacts",
                                                   "### Pipeline Result Contracts")


def test_verifying_lists_create_skill_private_source_tree():
    """Create Skill reads a remote source at the resolved commit and moves SKF's clone there, or says why not."""
    # #1147: extract §2a loads the remote block from references/remote-source-access.md
    extract = _read(SRC / "skf-create-skill" / "references" / "remote-source-access.md")
    assert "--update-clone" in extract and "this run skips ccc discovery and the ccc index registration" in extract
    enforcement = _slice(_read(VERIFYING), "### Workflow-time enforcement", "\n---\n")
    [bullet] = [line for line in enforcement.splitlines() if line.startswith("- **Create Skill (`@Ferris CS`)**")]
    for token in ("at Forge tier and above", "private checkout", "`source_commit`",
                  "moves SKF's shared clone of the repository to the same commit",
                  "skips ccc discovery and the ccc index registration"):
        assert token in bullet, token
    assert enforcement.index("- **Create Skill") < enforcement.index("- **Update Skill (`@Ferris US`)**")


# --------------------------------------------------------------------------
# Quick Skill: the success envelope and the batch exit rule
# --------------------------------------------------------------------------


def test_quick_skill_headless_block_names_the_success_envelope():
    """Four contracts; the success line's summary fields are the schema's, and the batch rule lives here (#1173)."""
    block = _slice(_read(WORKFLOWS), "**Exception: `/skf-quick-skill` headless", "**Exception: `/skf-brief-skill`")
    items = re.findall(r"^(\d)\. \*\*", block, re.M)
    assert items == ["1", "2", "3", "4"]
    assert f"{NUMBER_WORDS[len(items)].capitalize()} operational contracts" in block
    schema_path = "skills/bmod-skf/scripts/schemas/skf-quick-skill-result-envelope.v1.json"
    schema = json.loads(_read(REPO_ROOT / schema_path))
    third = _slice(block, "3. **Error-variant result contract", "4. **Success result contract.**")
    assert f"[`{schema_path}`]" in third and "§ \"Result Contract on HARD HALT\"" in third
    fourth = _slice(block, "4. **Success result contract.**", "**Batch mode")
    for field in ("quality_score", "validation_issues", "repo_shape", "language_resolution", "active_pointer",
                  "security_result"):
        assert field in schema["properties"]["summary"]["properties"], field
        assert f"`{field}`" in fourth, field
    # #902: the outcome of SKF's built-in security checks, which need no account or token, and what each value shows
    assert ("`security_result` (the outcome of SKF's built-in security checks, which need no account or token: `pass` "
            "when they read every file of the package, less the image, font, audio and video files they count "
            "without reading, and found nothing (a text file whose bytes do not decode counts as read, though only "
            "in part, and the scan's note names it), `warn` when they reported findings, each `high` or `review` (a "
            "file they could not read is one), `skipped` when the scan did not run or did not finish)") in fourth
    # each value means what the schema says it means
    described = schema["properties"]["summary"]["properties"]["security_result"]["description"]
    for meaning in ("read every file of the package, less the image, font, audio and video files they count "
                    "without reading, and found nothing", "a file they could not read is one",
                    "did not run or did not finish"):
        assert meaning in described and meaning in fourth, meaning
    assert "TOKEN" not in fourth
    for field in ("headless_decisions", "warnings"):
        assert field in schema["properties"], field
        assert f"`{field}`" in fourth, field
    assert "`also_found_in`" in fourth and "not a Test Skill score" in fourth
    assert "`quick-skill-result-latest.json`" in fourth
    # #1173: the batch exit rule batch-mode.md's Exit code section held is this paragraph's.
    assert "## Exit code" not in _read(BATCH_MODE)
    batch = _paragraph(block, "**Batch mode (`--batch <file>`).**")
    for token in ("each target runs steps 1 to 6", "the health check runs once, after the batch summary",
                  "Without `--fail-fast` the batch runs every target, whatever an earlier target's outcome, and "
                  "exits with the highest exit code among its failed targets (`0` when none failed)",
                  "`--fail-fast` stops it at the first failed target",
                  "writes no summary and exits `2`, `4` when its run folder cannot be written, or `3` when it "
                  "stops as it starts",
                  "stops with exit `4` and a `batch-mode` halt line",
                  "The batch's result is the file that event's `summary_path` names",
                  "the `-latest` copy holds the last batch summary written, which may be another batch's"):
        assert token in batch, token


# --------------------------------------------------------------------------
# Campaign: Setup's one question, the brief and the persistent facts
# --------------------------------------------------------------------------


def _kickoff():
    path = SRC / "skf-campaign" / "scripts" / "campaign-render-kickoff.py"
    spec = importlib.util.spec_from_file_location("campaign_render_kickoff_user_docs", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_campaign_setup_asks_one_question_and_drafts_the_table():
    """Setup opens with one question for the targets, shows one draft table and asks only what is missing."""
    setup = _read(SRC / "skf-campaign" / "references" / "step-01-setup.md")
    doc = _read(CAMPAIGN_DOC)
    asks = _slice(doc, "### What Setup Asks For", "To skip these questions")
    for token in ("in whatever form you have them", "a manifest or `campaign-brief.yaml` path", "a pasted list",
                  "repository URLs"):
        assert token in setup and token in asks, token
    for token in ("open with this one question", "Show the drafted campaign once for correction",
                  "ask only about what is still missing or ambiguous"):
        assert token in setup, token
    for token in ("opens with one question", "shows it once for you to correct",
                  "asks only about what is still missing or ambiguous"):
        assert token in asks, token
    for gone in ("improvement queue", "health findings"):
        assert gone not in doc, gone
    brief = _paragraph(doc, "A machine-readable summary of the campaign")
    assert "any language or scope hint its source gave" in brief


def test_campaign_persistent_facts_line_follows_the_kickoff_loader(tmp_path):
    """A `file:` path that names no file stops the kickoff; a glob that matches nothing adds nothing.

    The line also says that the list ships empty and how a team override adds the project-context.md entry
    (#1107, the maintainer's 2026-11-12 decision), and how a personal override's `!` entry, naming that entry
    exactly as the team override holds it, drops it again (#596).
    """
    kickoff = _kickoff()
    with pytest.raises(FileNotFoundError):
        kickoff.load_facts(["file:{project-root}/no-such-facts.md"], str(tmp_path))
    assert kickoff.load_facts(["file:{project-root}/**/no-such-*.md"], str(tmp_path)) == []
    loop = _read(SRC / "skf-campaign" / "references" / "step-05-skill-loop.md")
    assert "on any other code, HALT (exit code 2, `invalid-input`)" in loop
    [line] = [line for line in _read(CAMPAIGN_DOC).splitlines() if line.startswith("- **`persistent_facts`**")]
    for token in ("A `file:` path with no glob character that names no file stops the campaign at its first Tier A "
                  "kickoff with exit code 2", "a glob that matches nothing adds nothing"):
        assert token in line, token
    entry = "file:{project-root}/**/project-context.md"
    assert tomllib.loads(_read(SRC / "skf-campaign" / "customize.toml"))["workflow"]["persistent_facts"] == []
    for token in ("It ships empty: Brief, Create and Test Skill already load your project's `project-context.md` "
                  "files in their own runs, so listing those files here would put them in each skill's context "
                  "twice.",
                  # Into the list already there: a second persistent_facts line is a TOML duplicate key.
                  f'add `"{entry}"` to the `persistent_facts` list under `[workflow]` in `_bmad/custom/skf-campaign.toml` '
                  f'(`persistent_facts = ["{entry}"]` when the file has no such list)',
                  "its `**` never enters the folders [Customizing a Workflow]"
                  "(/docs/workflows.md#customizing-a-workflow) lists, such as hidden folders, any folder named "
                  "`node_modules` or `vendor`, and other git repositories inside your project",
                  "An entry that starts with `!` adds nothing and removes every earlier entry it names",
                  f'`persistent_facts = ["!{entry}"]` under `[workflow]` in `_bmad/custom/skf-campaign.user.toml` '
                  "keeps those files out of your Tier A kickoffs when the team override adds that same entry"):
        assert token in line, token
    assert "By default it loads" not in line and "To drop the default" not in line
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "project-context.md").write_bytes(b"rule\n")
    assert len(kickoff.load_facts([entry], str(tmp_path))) == 1
    assert kickoff.load_facts([entry, f"!{entry}"], str(tmp_path)) == []


def test_campaign_path_settings_name_their_defaults_and_the_start_check():
    """#1110: the workspace and template lines say what each ships, how a path resolves, and that a template
    that names no file stops the campaign as it starts; workflows.md says which workflows check a template."""
    lines = _read(CAMPAIGN_DOC).splitlines()
    [workspace] = [line for line in lines if line.startswith("- **`campaign_workspace_path`**")]
    workflow = _settings("skf-campaign")
    assert workflow["campaign_workspace_path"] == "{forge_data_folder}/_campaign"
    assert ("It ships `{forge_data_folder}/_campaign`, and an empty value means the same; name another folder as "
            "`{project-root}/<folder>` or an absolute path, since a bare path resolves from the installed skill's "
            "folder.") in workspace
    [templates] = [line for line in lines if line.startswith("- **Template overrides**")]
    for key in ("report_template_path", "kickoff_template_path"):
        assert f"`{key}`" in templates and workflow[key].startswith("assets/"), key
    assert "brief_template_path" not in templates and "brief_template_path" not in workflow
    for token in ("Each ships its bundled file under `assets/`, in the installed skill's folder, which every "
                  "update overwrites: keep your copy outside it and name it as `{project-root}/<path to the copy>`.",
                  "A bare path under `templates/`, where Skill Forge kept these templates before 14.0, is read from "
                  "`assets/`.",
                  "When one names no readable file, the campaign stops as it starts, before Setup or a resume, with "
                  "exit code 2 (`invalid-input`), naming the setting and the path; `campaign status` does not check "
                  "them."):
        assert token in templates, token
    assert ("Audit Skill and Campaign stop at the start of a run when the path names no readable file, naming the "
            "setting and the path. Test Skill and Verify Stack do the same in their first step, before they create "
            "the report: Test Skill once it has found the skill, Verify Stack once it has its input documents and the "
            "skills. Test Skill and Verify Stack also stop when the copy lacks a section heading their steps fill "
            "in.") in _read(WORKFLOWS)


# --------------------------------------------------------------------------
# Provenance labels follow the tool (the #556 pre-release docs drift fix):
# the label rule, the tier text, the receipts and the oms-cognee example
# --------------------------------------------------------------------------

CONCEPTS = DOCS / "concepts.md"
EXAMPLES = DOCS / "examples.md"
HOW_IT_WORKS = DOCS / "how-it-works.md"
INDEX = DOCS / "index.md"
README = REPO_ROOT / "README.md"
METADATA_STATS = SRC / "bmod-skf" / "scripts" / "skf-render-metadata-stats.py"
COMPUTE_SCORE = TEST_SKILL / "scripts" / "compute-score.py"
CAMPAIGN = SRC / "skf-campaign"
LABEL_TABLE = "Provenance label differences (not drift)"
AST_RECEIPT = "[AST:cognee/api/v1/search/search.py:L45]"
SCORE_CATEGORIES = ("exportCoverage", "signatureAccuracy", "typeCoverage", "coherence", "externalValidation")


def _script(path: Path):
    """The module of a script whose file name has hyphens."""
    spec = importlib.util.spec_from_file_location(path.stem.replace("-", "_") + "_user_docs", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _score(threshold: int, score: int, tooling: str = "ok") -> dict:
    """compute-score.py's verdict for a Deep contextual run scoring `score` in every category."""
    return _script(COMPUTE_SCORE).compute_score({
        "mode": "contextual", "tier": "Deep", "threshold": threshold, "toolingStatus": tooling,
        "scores": dict.fromkeys(SCORE_CATEGORIES, score)})


def test_verifying_example_entry_carries_the_labels_its_tool_implies():
    """The step 2 entry (oms-cognee 1.6.14) passes the label check; the 1.0.0 entry the page contrasts is flagged by it.

    The checks bullet the step links to describes that label check and the relabel Create Skill applies.
    """
    step = _slice(_read(VERIFYING), "### 2. Open the skill's `provenance-map.json`", "### 3. ")
    entry = json.loads(_slice(step, "```json\n", "```\n")[len("```json\n"):])
    check = _script(METADATA_STATS).check_label_agreement
    assert (entry["extraction_method"], entry["confidence"], entry["source_line"]) == ("ast-grep", "T1", 45)
    assert check({"entries": [entry]}) == []
    assert [v["expected"] for v in check({"entries": [{**entry, "ast_node_type": None}]})] == ["non-null"]
    published = {**entry, "extraction_method": "source-read", "source_line": 26}
    expected = {v["field"].rsplit(".", 1)[1]: v["expected"] for v in check({"entries": [published]})}
    assert expected == {"confidence": "T1-low", "signature_source": "T1-low", "ast_node_type": None}, expected
    for token in ("`[AST:file:Lnn]` for an export ast-grep matched or `[SRC:file:Lnn]` for one read by eye",
                  "gets `T1-low`, `source-read`, no node kind and an `[SRC:]` citation, at every forge tier",
                  "It records `search` as `source-read` but labels it `T1`",
                  "points at line 26, the blank line above the definition", f"cites `{AST_RECEIPT}`",
                  "cites `[AST:cognee/api/v1/search/search.py:L27]`", "forge-data/oms-cognee/1.6.14/provenance-map.json",
                  "A source read is `T1-low` with an `[SRC:]` citation, and its line is 27, the `def` line",
                  "[line, label and citation checks](#workflow-time-enforcement)"):
        assert token in step, token
    relabel = _read(SRC / "bmod-skf" / "scripts" / "shared" / "references" / "relabel-rule.md")
    assert ("Set the entry's `confidence`, `signature_source` and `ast_node_type` to the violation's `expected`"
            in relabel)
    bullet = "- **Line, label and citation checks.**"
    [checks] = [line for line in _read(VERIFYING).splitlines() if line.startswith(bullet)]
    for token in ("an ast-grep entry is `T1` with a node kind",
                  "an entry read by eye is `T1-low` with no node kind and a `signature_source` other than `T1`",
                  "They relabel an entry that disagrees, so a source read labeled `T1` becomes `T1-low`"):
        assert token in checks, token


def test_docs_say_labels_follow_the_tool_and_t1_counts_drop():
    """A label names the tool that read the export, at every tier, and Audit Skill lists label changes apart."""
    assert "The label follows the tool that produced the claim, not the forge tier" in _read(
        SRC / "bmod-skf" / "scripts" / "knowledge" / "confidence-tiers.md")
    audit = SRC / "skf-audit-skill" / "references"
    # Step 3 writes the table, by hand or through its renderer script once one ships.
    renderer = SRC / "skf-audit-skill" / "scripts" / "render-drift-tables.py"
    assert LABEL_TABLE in _read(audit / "structural-diff.md") + (_read(renderer) if renderer.exists() else "")
    assert f"**{LABEL_TABLE}** table) is never a finding" in _read(audit / "severity-classify.md")
    concepts = _paragraph(_read(CONCEPTS), "**The label follows the tool, not the tier.**")
    model = _paragraph(_read(SKILL_MODEL), "**Labels follow the tool that read each export, not the forge tier.**")
    for text in (concepts, model):
        for token in (f'"{LABEL_TABLE}"', "with nothing less extracted",
                      "Before SKF 3.0.0 the label followed the forge tier"):
            assert token in text, token
    for token in ("an ast-grep match is T1 at any tier", "an export read by eye is T1-low, even in a Deep-tier skill",
                  "fewer T1 claims", "does not count them as drift"):
        assert token in concepts, token
    methods = re.findall(r"`([a-z-]+)`", model.split("`extraction_method` (", 1)[1].split(")", 1)[0])
    assert methods == ["ast-grep", "source-read"]
    assert set(methods) <= set(_script(METADATA_STATS)._KNOWN_METHODS)
    for token in ("Expect lower T1 counts", "`confidence_distribution`", "never counts it as drift"):
        assert token in model, token
    drift = _paragraph(_read(CONCEPTS), "Audit Skill also checks the documentation pages")
    assert f'(T1 to T1-low, or back): Audit Skill lists it under "{LABEL_TABLE}"' in drift
    excerpt = _paragraph(_read(SKILL_MODEL), "Its counts follow the tool that read each export")
    assert '"t1": 36' in _read(SKILL_MODEL) and "read by eye (`source-read`)" in excerpt and "count as `t1_low`" in excerpt
    # compile.md §4's `metadata` writes it: the inventory helper's rule (v4.0.0 quality gate run 1)
    assert "ast_node_count and tool_versions.ast_grep, only when ast-grep ran:" in " ".join(_read(
        SRC / "bmod-skf" / "scripts" / "skf-extraction-inventory.py").split())
    assert '"ast_node_count": 42' in _read(SKILL_MODEL) and "`ast_node_count` (42) counts every export an ast-grep rule matched" in excerpt


def test_tier_text_promises_t1_only_for_an_ast_grep_match():
    """No tier makes every signature T1 and `[AST:]`: an export ast-grep cannot match stays T1-low at any tier."""
    rule = _read(SRC / "bmod-skf" / "scripts" / "shared" / "references" / "tier-degradation-rules.md")
    assert "Label the export by the tool that produced it, not by the tier" in rule
    model, examples, trouble, concepts = (_read(p) for p in (SKILL_MODEL, EXAMPLES, TROUBLESHOOTING, CONCEPTS))
    [forge] = [line for line in model.splitlines() if line.startswith("| **Forge** |")]
    assert "T1 confidence" not in forge
    assert ("Each export an ast-grep rule matches is AST-verified and labeled T1; one it cannot match is read by eye "
            "and labeled T1-low") in forge
    assert "an export it could not match is labeled T1-low and cited `[SRC:...]`, even in a Deep-tier skill" in model
    for stale, text in (("Every signature must be AST-verified", examples),
                        ("Every signature carries `[AST:file:Lnn]` at T1", examples),
                        ("for AST-verified signatures (T1 confidence)", trouble),
                        ("Every parameter and location is AST-verified", concepts),
                        ("| Structural (AST-verified) |", model)):
        assert stale not in text, stale
    scenario = _slice(examples, "### Scenario G:", "### Scenario H:")
    assert "An export it could not match is read by eye and carries `[SRC:file:Lnn]` at T1-low" in scenario
    quick = _slice(trouble, "### Quick-tier skills have lower confidence scores", "\n### ")
    assert "The label follows the tool that read the export, not the tier" in quick
    assert "one it cannot match is read by eye and stays T1-low" in _slice(concepts, "- **Forge:**", "\n")


def test_docs_say_what_a_code_mode_stack_cites_and_what_t1_means_there():
    """Step 4 of Stack Skill reads the project files that import a library, so a match there can be an import or a
    call. SKF 14.4.0 and earlier labeled each match T1, whatever it matched."""
    extract = _read(SRC / "skf-create-stack-skill" / "references" / "parallel-extract.md")
    assert "Each subprocess reads the files that import its library" in extract
    model, concepts = _read(SKILL_MODEL), _read(CONCEPTS)
    tiers = _slice(model, "## Confidence Tiers\n", "\n## ")
    note = _paragraph(tiers, "**A stack built from your project's code cites how your project uses a library.**")
    for token in ("reads the files of your project that import each library",
                  "names a line that imports or calls an export, not the line that defines it in the library",
                  "check it in the library before you rely on it", "`T1` stands for a match on the definition here too",
                  "a stack built by SKF 14.4.0 or earlier can also carry it on an import or a call"):
        assert token in note, token
    # Each sentence that ties T1 to any match, or names the cited lines, leads to that paragraph.
    [forge] = [line for line in model.splitlines() if line.startswith("| **Forge** |")]
    assert "[A stack built from your project's code](#confidence-tiers) is an exception" in forge
    code_mode = _paragraph(model, "In code-mode, the source is your project repo")
    assert "Most of those lines import or call an export; they do not define it" in code_mode
    assert "[Confidence Tiers](#confidence-tiers)" in code_mode
    label = _paragraph(concepts, "**The label follows the tool, not the tier.**")
    assert ("A stack built from your project's code is an exception: most of its citations name a line where your "
            "project imports or calls an export, not its definition") in label
    assert "(/docs/skill-model.md#confidence-tiers) says what T1 means there" in label
    # The other sentences that say which matches are T1 name the definition.
    for page, rule in [
        (concepts, "T1 for an ast-grep match on the export's definition, T1-low for any other read of the source."),
        (concepts, "each export whose definition an ast-grep rule matches is T1"),
        (_read(DOCS / "troubleshooting.md"), "each export whose definition an ast-grep rule matches is AST-verified"),
        (model, "the structural guarantee covers the exports whose definition an ast-grep rule matched"),
    ]:
        assert rule in page, rule


def test_receipt_pages_say_ast_means_an_ast_grep_match():
    """Each page that shows the `search` receipt says `[AST:]` is an ast-grep match and `[SRC:]` a read by eye."""
    pages = {
        README: "Its provenance map records `search` as an ast-grep match at that line",
        GETTING_STARTED: "an export SKF read by eye instead carries an `[SRC:...]` receipt",
        HOW_IT_WORKS: "An export ast-grep cannot match is read by eye and carries an `[SRC:...]` receipt instead",
        INDEX: "the receipt says so: `[SRC:...]`",
        EXAMPLES: "that record lists the five functions as ast-grep matches (`T1`)",
    }
    for page, token in pages.items():
        text = _read(page)
        assert AST_RECEIPT in text and token in text, page.name
    for stale, page in (("Here's a real snippet from a cognee skill SKF compiled", GETTING_STARTED),
                        ("The tag means *this came from AST extraction", HOW_IT_WORKS),
                        ("extracted from code via AST parsing", EXAMPLES),
                        ("extracted from source code by AST parsing", CONCEPTS)):
        assert stale not in _read(page), (page.name, stale)


def test_ccc_ranks_the_files_a_step_reads_one_at_a_time():
    """CCC orders the files a step reads by hand; the recipe runner reads every file in scope."""
    bridge = _read(SRC / "bmod-skf" / "scripts" / "knowledge" / "ccc-bridge.md")
    assert "The ranking orders the files a step reads by hand; the recipe runner reads every file in scope" in bridge
    [forge_plus] = [line for line in _read(SKILL_MODEL).splitlines() if line.startswith("| **Forge+** |")]
    entry = _slice(_read(TROUBLESHOOTING), "### Want semantic discovery for large codebases?", "\n### ")
    bullet = _slice(_read(CONCEPTS), "- **Forge+:**", "\n")
    for text in (forge_plus, entry, bullet):
        assert "a step that reads files one at a time reads the most relevant" in text, text
        assert "recipe runner reads every file in scope" in text and "before AST extraction" not in text, text


# --------------------------------------------------------------------------
# Troubleshooting: the brief lookup, the ecosystem check, forge-auto's Test
# stage and the run locks
# --------------------------------------------------------------------------


def test_troubleshooting_brief_entry_follows_the_brief_lookup():
    """#594: with nothing named, Create Skill loads the only brief, asks among several, or halts headless."""
    load = _slice(_read(SRC / "skf-create-skill" / "references" / "load-brief.md"),
                  "### 2. Discover Skill Brief", "### 3.")
    for token in ("**One brief:** load it", "§5's banner names it", '"Which brief should I compile?"',
                  "exit code 2, `brief-missing`", "or `--batch` to compile them all",
                  "No skill brief found. Run [BS] Brief Skill to create one, or use [QS] Quick Skill"):
        assert token in load, token
    entry = _slice(_read(TROUBLESHOOTING), '### "No skill brief found"', "\n### ")
    for token in ("loads the only brief in `forge_data_folder` and names it in its banner", "asks which one to compile",
                  "stops with exit code 2 (`brief-missing`) and names them", "or `--batch` to compile them all",
                  "with nothing named, that `forge_data_folder` holds no brief", "`@Ferris BS`", "`@Ferris QS`"):
        assert token in entry, token


def test_docs_describe_the_skipped_ecosystem_check():
    """#599: Quick Skill skips its official-skill check until a registry API exists, and Create Skill has none."""
    check = _read(QUICK / "references" / "ecosystem-check.md")
    assert "agentskills.io has no registry API" in check and "Once a registry API lists an official skill" not in check
    create = SRC / "skf-create-skill"
    assert not (create / "references" / "ecosystem-check.md").exists()
    check_words = ("ecosystem check", "ecosystem-check", "ecosystem match", "ecosystem-match")
    assert not [p.name for p in create.rglob("*.md") if any(w in _read(p).lower() for w in check_words)]
    entry = _slice(_read(TROUBLESHOOTING), '### "Ecosystem match found"', "\n### ")
    for token in ("No run stops here today", "agentskills.io offers no registry API",
                  "Create Skill has no such check since 3.0.0"):
        assert token in entry, token
    assert "it skips that check until agentskills.io offers a registry API" in _read(HOW_IT_WORKS)
    for stale, page in (("Checks ecosystem first", EXAMPLES), ("the ecosystem check in `@Ferris QS`", EXAMPLES),
                        ("ecosystem check messages", EXAMPLES), ("ecosystem checks", README),
                        ("he checks agentskills.io for an official cognee skill", HOW_IT_WORKS)):
        assert stale not in _read(page), (page.name, stale)


# The release notes on a Go module path's folder and tag. tools/changes.js refuses an edit to a fragment once it is
# released, so each is read while it is there.
QUICK_MODULE_FRAGMENTS = {
    "quick-skill-module-path-host.yaml": (
        "When the repository has no folder of the whole path, the run leaves out a major version in it (such as `v5`); when it has none "
        "of these folders, the run reads the whole repository and records a warning.",),
    "quick-skill-module-path-tags.yaml": (
        "Quick Skill now finds the tag of a Go package whose version stands at the end of its path, as in",
        "For a version 0 or 1, it looks for that version's tag in each folder of the path, the nearest first "
        "(`service/s3/types/v1.50.0`, then `service/s3/v1.50.0`), and for the repository's own tag last. Until now it tried the first "
        "and the last alone.",
        "A repository can also tag a folder that is no Go module. So where it has another of these tags too, the tag of a folder in "
        "between counts only when the repository holds that folder's `go.mod` and the package at that tag, and no other module's `go.mod` "
        "lies between the two; else the run logs it and reads the next one. When the files at such a tag cannot be listed, the run reads "
        "the repository's own tag, if it has one. The folder a host names for its module, such as `sdk`, counts as a folder in between at "
        "any version.",
        "where only a tag in between exists and the package is there, a headless run that stopped with `resolution-failure` (exit code "
        "3) now goes on, and where the repository's own tag exists too, the run now reads the tag of the module in between in its place.",
        "For a path that names the version's major number twice, such as",
        "When the repository has no folder of the whole path and the run reads one without a major version in its place, it logs both "
        "folders.",
        "now finds the tag `v24.0.7` and gives a skill of version `24.0.7`; a headless run stopped there until now.",
        "the skill now covers the folder the tag belongs to when the repository holds both folders.",
        "With no version given, it then also records the warning `other_major_version` when the `go.mod` at the root of the default "
        "branch, or in the folder it reads, names another major version than the path, as for "
        "`pkg.go.dev/github.com/jackc/pgx/v4/pgxpool` once that branch holds `v5`."),
    "quick-skill-shown-address.yaml": (
        "the address Quick Skill shows no longer holds a user and password that stand in its path before a host, behind a scheme or "
        "within one part of the path, also when a login stands before its own host.",
        "A query whose `root` holds a `:` is left out too."),
}


def test_quick_skill_walkthrough_names_the_registry_lookup():
    """#582: every registry is asked, a language hint asks one, and a headless run records `also_found_in`."""
    resolve = _read(QUICK / "references" / "resolve-target.md")
    for token in ("which asks every deterministic registry (npm, PyPI, crates.io)",
                  "a JavaScript, TypeScript, Python or Rust hint makes the resolver ask that language's registry alone",
                  "(the first registry, in the order npm, PyPI, crates.io, that gives a GitHub repository)",
                  "Record the resolver's `warning` (`also_found_in: ...`)"):
        assert token in resolve, token
    step = _paragraph(_read(HOW_IT_WORKS), "Ferris turns your input into a GitHub repository.")
    for token in ("looked up on every registry of npm, PyPI and crates.io",
                  "(a language hint asks only that language's registry)", "When more than one registry answers and at least one gives a GitHub repository, an "
                  "interactive run lists every candidate",
                  "keeps the first registry's pick (npm, then PyPI, then crates.io)", "an `also_found_in` warning",
                  "A registry that cannot be read may hold the name for another project, so an interactive run tells you which one it "
                  "was, and when none gave a pick it asks before it searches the web. A headless run stops when that registry comes "
                  "before the pick or when none gave one.",
                  "For a Go module path such as `go.uber.org/zap`, he asks the path's own host and takes a GitHub repository only "
                  "when that host names it."):
        assert token in step, token
    assert ("GitHub URLs, or a Go module path (`go.uber.org/zap`, or its `pkg.go.dev` page) whose own host names a GitHub "
            "repository. A path or page of one package, such as `cloud.google.com/go/storage`, gives a skill of that package's "
            "folder. When the repository has no folder of the whole path, QS leaves out a major version in it (such as `v5`); when it "
            "has none of these folders, QS reads the whole repository and records a warning. With no version given, QS reads the "
            "default branch. When it left a major version out of the path as above, it then records a warning if the `go.mod` at the "
            "repository's root, or in the folder it reads, names another one. A path on github.com gives the whole repository: for one folder of it, give its `pkg.go.dev` page or a "
            "`/tree/<ref>/<folder>` URL.") in _read(DOCS / "workflows.md")
    assert ("For a Go module path, QS looks for the tag of the package's own module first, such as `service/s3/v1.50.0`. When the "
            "repository has no tag for that version,") in _read(DOCS / "workflows.md")
    for name, sentences in QUICK_MODULE_FRAGMENTS.items():
        fragment = REPO_ROOT / "changes" / name
        for sentence in sentences if fragment.exists() else ():
            assert _read(fragment).count(sentence) == 1, sentence
    assert ("A `pkg.go.dev` page can show the version of a commit, `v0.0.0-<time>-<commit>`, which has no tag: when a package, a `?` or a "
            "`#` follows it, QS records a warning and reads the default branch. With nothing after it, QS looks for its tag as for any "
            "version, finds none, and a headless run stops.") in _read(DOCS / "workflows.md")
    assert ("When no registry gives a GitHub repository and the package's own entry names one on another host, such as gitlab.com, he "
            "stops and shows you that address in place of a search.") in step
    assert ("When none gives a GitHub repository and the package's own entry names one on another host, QS stops, shows that address "
            "and makes no web search (a headless run exits with `3`).") in _read(DOCS / "workflows.md")


def test_forge_auto_entry_names_every_verdict_that_stops_ts():
    """#586: TS stops a pipeline on any verdict but PASS, a capped FAIL included; a plain update offers the report."""
    pipeline = _read(FORGER_SKILL.parent / "references" / "pipeline-mode.md")
    assert "(for TS, the verdict: `FAIL`, `INCONCLUSIVE` or `pass-with-drift`)" in pipeline
    capped = _score(90, 95, "frontmatter-validator-timeout")
    assert (capped["result"], capped["effectiveResult"]) == ("PASS", "FAIL")
    entry = _slice(_read(TROUBLESHOOTING), "### forge-auto halted at the Test stage", "\n### ")
    for token in ("TS stops the pipeline on any verdict but PASS", "unless a cap fired",
                  "a cap that turned a pass into a fail whatever the score", "INCONCLUSIVE, and pass-with-drift",
                  "`@Ferris US <name> --from-test-report`", "no repair has applied",
                  "finds a failed or pass-with-drift test report", "adds an `unconsumed-test-report` warning"):
        assert token in entry, token
    assert "does not read the test report" not in entry


def test_update_skills_helper_failed_fix_follows_its_message():
    """#1315 item 15: `helper-failed` is skf-source-tree.py missing, stopped before it printed a result, or out of disk
    space. Setup brings back only the first, so the Fix gives each case its own step, as load-baseline.md's message does."""
    blocked = _slice(_read(TROUBLESHOOTING), "### Update Skill stops with `blocked` before detecting changes", "\n### ")
    assert ("`helper-failed`: `skf-source-tree.py` is missing, it was stopped before it printed a result, or the disk was full "
            "when it wrote its files.") in blocked
    fix = _slice(blocked, "**Fix:**", "\n")
    assert ("For `helper-failed`, the message says which: when `skf-source-tree.py` is missing, ask your agent to run "
            "`bmad setup skf`; when the shell stopped it, re-run with a longer timeout for your shell tool, since a "
            "first fetch of a large repository is slow; when it says `No space left on device`, free disk space.") in fix
    assert "for `helper-failed`" not in fix
    message = _read(SRC / "skf-update-skill" / "references" / "load-baseline.md")
    for case in ("'the shell stopped it before it printed a result' when your shell tool's timeout ended it",
                 "'it is missing; ask the bmad skill to run `bmad setup skf` from the project root'"):
        assert case in message, case


def test_troubleshooting_names_the_run_lock_halts():
    """#588: update and rename each stop on a run lock another run holds, and say how to clear a stale one."""
    refs = SRC / "skf-update-skill" / "references"
    guard = _slice(_read(refs / "init.md"), "### 1b. Concurrency Guard", "### 2.")
    for token in ('--lock "{forge_data_folder}/{skill_name}/.skf-update.lock"', "--stale-after 60",
                  '`status: "halted-for-concurrent-run"`, `phase: "init:concurrency-guard"`',
                  "Skip this section entirely if `detect_only_mode` OR `dry_run_mode` is true"):
        assert token in guard, token
    # #1194: merge-write.md §6b renews the lock; nothing waits after it, so step 5 renews nothing
    merge = _read(refs / "merge-write.md")
    assert '`phase: "merge:run-lock"`' in merge and '"run-lock-lost: ' in merge
    for name in ("write.md", "verify-publish.md"):
        assert "run-lock" not in _read(refs / name).replace("run-lock-not-released", ""), name
    doc = _read(TROUBLESHOOTING)
    update = _slice(doc, "### Update Skill stops with `halted-for-concurrent-run`", "\n### ")
    for token in ("`.skf-update.lock` in `<forge_data_folder>/<name>/`", "`init:concurrency-guard`",
                  "60 minutes after it was taken or renewed", "`--detect-only` and `--dry-run` take no lock",
                  "delete the lock file the message names", "**`run-lock-lost`:**",
                  "(`error.phase` is `merge:run-lock`). It stops before it writes anything to the skill package."):
        assert token in update, token
    assert "write:run-lock" not in update
    # #723: another run's flip of `active` held the flip lock for the update's whole wait
    busy = _slice(update, "**`busy`:**", "\n")
    for token in ("another run's flip of the skill's `active` link (Create Skill, Quick Skill or Drop Skill) held "
                  "the link's lock for 5 seconds", "(`error.phase` is `write:active-symlink`)",
                  "The update did not change the link, and the halt undid what the update wrote.",
                  "Re-run the update once that run ends."):
        assert token in busy, token
    contract = _read(SRC / "skf-rename-skill" / "references" / "invocation-contract.md")
    assert "`{forge_data_folder}/.skf-rename-{old_name}.lock`" in contract
    assert "(60 minutes after it was taken or renewed)" in contract and "`--dry-run` takes none" in contract
    assert "guarded-delete" in _read(SRC / "skf-rename-skill" / "references" / "select.md")
    verify = doc.index("### Rename Skill stops with `verify-failed`")
    lock = doc.index("### Rename Skill stops with `halted-for-concurrent-run`")
    assert doc.index("\n### ", verify) == lock - 1
    rename = _slice(doc, "### Rename Skill stops with `halted-for-concurrent-run`", "\n### ")
    for token in ("(exit `5`)", "`.skf-rename-<name>.lock` in `forge_data_folder`",
                  "60 minutes after it was taken or renewed", "delete the lock file the message names",
                  "`--dry-run` takes no lock"):
        assert token in rename, token
    leftover = _slice(doc, "### Rename Skill stops with `name-collision` and lists old folders", "\n### ")
    assert doc.index("\n### ", lock) == doc.index("### Rename Skill stops with `name-collision`") - 1
    for token in ("(exit `5`)", "`skf-skill-inventory.py guarded-delete`", "`@Ferris EX`"):
        assert token in leftover, token


# --------------------------------------------------------------------------
# Verifying a Skill: where the scores come from, the caps and the report
# --------------------------------------------------------------------------


def test_verifying_scoring_lines_follow_test_skill():
    """#613: the source access and tooling health the report records, and the caps no fallback re-flips."""
    score = _script(COMPUTE_SCORE)
    doc = _read(VERIFYING)
    confidence = _paragraph(doc, "The report also records `analysisConfidence`")
    listed = re.findall(r"`([a-z-]+)`", confidence.split("how Test Skill read the source (", 1)[1].split(")", 1)[0])
    assert tuple(listed) == score.ANALYSIS_CONFIDENCE and "degraded" not in confidence
    assert "toolingStatus: '{ok|frontmatter-validator-timeout}'" in _read(TEST_SKILL / "references" / "init.md")
    assert "`toolingStatus`: `ok`, or `frontmatter-validator-timeout`" in confidence
    [row] = [line for line in doc.splitlines() if line.startswith("| **Source not on disk**")]
    for state in ("provenance-map", *score.NO_LOCAL_SOURCE):
        assert f"`{state}`" in row, state
    for state in score.NO_LOCAL_SOURCE:
        out = score.compute_score({"mode": "naive", "tier": "Deep", "analysisConfidence": state,
                                   "scores": {**dict.fromkeys(SCORE_CATEGORIES, 90), "coherence": None}})
        assert {"signatureAccuracy", "typeCoverage"} <= set(out["skippedCategories"]), state
    caps = _paragraph(doc, "Test Skill does not run without its tools")
    for token in ("a missing `uv` halts the run", "(`runtime-missing`)",
                  "whenever the report's `toolingStatus` is not `ok`", "A capped run stays FAIL at any threshold",
                  # #1185: the cap is on record, and the run says which tooling to restore
                  "the result file's `summary.capReason`", "recommends restoring the tooling it names"):
        assert token in caps, token
    assert '"capReason"' in _read(TEST_SKILL / "scripts" / "build-result-context.py")
    assert "| `runtime-missing` |" in _read(TEST_SKILL / "references" / "invocation-contract.md")
    for stale in ("the run is marked `degraded`", "still accepts a capped run"):
        assert stale not in doc, stale
    assert _paragraph(doc, "When no cap fired and a skill scores between 80% and its target threshold")
    floor, capped = _score(90, 85), _score(90, 85, "frontmatter-validator-timeout")
    assert (floor["effectiveResult"], floor["thresholdFallback"]) == ("PASS", True)
    assert (capped["effectiveResult"], capped["thresholdFallback"]) == ("FAIL", False)


def test_verifying_names_where_scores_and_reports_come_from():
    """#613, #593: the score is read from the scripts' files by path, and a report is published only once whole."""
    score = _script(COMPUTE_SCORE)
    doc = _read(VERIFYING)
    deterministic = _paragraph(doc, "The weight redistribution and score aggregation")
    for script in ("score-signatures.py", "load-coverage-inputs.py"):
        assert script in score.__doc__ and f"`{script}`" in deterministic, script
    assert "halts without a score rather than scoring by hand" in deterministic
    assert "falls back to manual calculation" not in deterministic
    assert "A quality gate does not score by hand" in _read(TEST_SKILL / "references" / "score.md")
    init = _read(TEST_SKILL / "references" / "init.md")
    assert "under the in-progress name `{forge_version}/.skf-test-report-{skill_name}-{run_id}.md`" in init
    assert 'mv "{report_file}" "{publishedReportFile}"' in _read(TEST_SKILL / "references" / "report.md")
    [row] = [line for line in doc.splitlines() if line.startswith("| How was the skill scored?")]
    for token in ("gives a report this name only once its checks pass", "`.skf-test-report-{name}-{run_id}.md`",
                  "the last finished report still counts"):
        assert token in row, token


# --------------------------------------------------------------------------
# Campaign: the export gate, Setup's checks, the exit codes, the state helper
# and the result line
# --------------------------------------------------------------------------


def _campaign_state(scores: dict) -> dict:
    """A campaign state whose skills completed with the given {name: (tier, score)}."""
    return {"campaign": {"name": "demo", "started_at": "2026-01-01T00:00:00Z",
                         "last_updated": "2026-01-01T00:00:00Z", "current_stage": 8,
                         "quality_gate": {"hard": "zero-critical-high", "soft_target": 90, "soft_fallback": 80}},
            "skills": [{"name": name, "status": "completed", "tier": tier, "quality_score": value, "skill_path": None}
                       for name, (tier, value) in scores.items()],
            "dependency_graph": {"execution_order": [], "circular_deps_detected": False}}


def test_campaign_doc_follows_the_export_gate():
    """#586: a Tier A skill runs BS, CS and TS; Export exports pass and fallback skills and names the rest."""
    loop = _read(CAMPAIGN / "references" / "step-05-skill-loop.md")
    assert "- **BS → CS → TS**" in loop and "Campaign runs no analyze-source pass" in loop
    gate = _script(CAMPAIGN / "scripts" / "campaign-quality-gate.py")
    out = gate.classify(_campaign_state({"top": ("A", 95), "near": ("A", 85), "low": ("A", 70),
                                         "batch": ("B", None)}), gate.parse_directive(""))
    assert {s["name"]: s["verdict"] for s in out["skills"]} == {"top": "pass", "near": "fallback", "low": "fail",
                                                                 "batch": "fail"}
    assert out["export"] == ["top", "near"]
    capstone = _read(CAMPAIGN / "references" / "step-07-capstone.md")
    assert "The capstone composes the skills in its `export[]`" in capstone
    doc = _read(CAMPAIGN_DOC)
    for stale in ("analyze (AN)", "analyze, brief, compile and test", "fallback floor is fixed at 80%",
                  "composed from all completed skills"):
        assert stale not in doc, stale
    assert doc.count("brief (BS), compile (CS) and test (TS)") == 2
    assert "analyze, brief, compile and test" not in _read(EXAMPLES)
    gates = _paragraph(doc, "You can change the soft target and the soft fallback through")
    for token in ("completes only on a Test Skill PASS, with `--threshold` set to its effective soft target",
                  "at or above the soft target is `pass`", "at or above the soft fallback is `fallback`",
                  "anything else is not exported",
                  "classified by its SKF Skill Check score, and one without a score is not exported"):
        assert token in gates, token
    rows = {line.split("|")[2].strip(): line for line in doc.splitlines() if re.match(r"\| \d+ \| ", line)}
    for token in ("names the ones the gate leaves out", "each `pass` and `fallback` skill"):
        assert token in rows["Export"], token
    assert "the completed skills that clear the quality gate" in rows["Capstone"]
    assert "`[E]xport all` exports only the `pass` and `fallback` skills" in doc
    assert "## Export Gate" in _read(CAMPAIGN / "assets" / "campaign-report-template.md")
    assert "an Export Gate section" in doc


def test_campaign_doc_follows_setup_strategy_and_the_exit_codes():
    """#594, #586: Setup rejects what the manifest parser rejects, Strategy a tier inversion, and 13 is listed."""
    manifest = _script(CAMPAIGN / "scripts" / "campaign-parse-manifest.py")
    parsed = manifest.parse_manifest_text(
        "core,git@github.com:acme/core.git,A,v1.2.0\ncli,acme/cli,B,main\nlab,https://gitlab.com/acme/lab,A,\n"
        "Bad_Name,https://github.com/acme/bad,A,\nweb,https://github.com/acme/web,A,main\n"
        "core,https://github.com/acme/core2,B,\nsub,https://github.com/acme/sub/tree/main,A,\n")
    assert [(t["name"], t["repo_url"]) for t in parsed["targets"]] == [
        ("core", "https://github.com/acme/core"), ("cli", "https://github.com/acme/cli")]
    assert [e["line"] for e in parsed["errors"]] == [3, 4, 5, 6, 7]
    doc = _read(CAMPAIGN_DOC)
    columns = _slice(doc, "- `repo_url`:", "- `depends_on`:")
    for token in ("as a URL, an SSH URL or `owner/repo`", "`https://github.com/<owner>/<repo>`",
                  "rejects another host or a path inside a repository",
                  "A Tier A pin must be a full `X.Y.Z` version (a `v` prefix is allowed)",
                  "a Tier B pin may also be a branch"):
        assert token in columns, token
    checks = _paragraph(doc, "Setup checks every target the same way")
    for token in ("a `repo_url` that is not a GitHub repository", f"at most {manifest.MAX_NAME} characters",
                  "a Tier A pin that is not an `X.Y.Z` version", "a duplicate name", "stops with exit code 2"):
        assert token in checks, token
    contracts = _read(CAMPAIGN / "references" / "campaign-contracts.md")
    assert re.search(r"^\| 13 +\| dependency-blocked", contracts, re.M)
    schema = json.loads(_read(SCHEMAS / "skf-campaign-result-envelope.v1.json"))
    [exits] = [line for line in doc.splitlines() if line.startswith("- **Exit codes**:")]
    for reason, code in schema["$defs"]["skf-envelope"]["const"]["exit_codes"].items():
        assert f"`{code}` {reason}" in exits, reason
    loop = _read(CAMPAIGN / "references" / "step-05-skill-loop.md")
    assert "`skip` (every unmet dependency failed or was skipped" in loop
    assert "`halt` (a dependency is still pending or active" in loop
    dependency = _paragraph(doc, "Campaign orders skills by their `depends_on` lists")
    for token in ("exit code 13 (`dependency-blocked`)",
                  "skips the waiting skill when every unmet dependency failed or was skipped",
                  "halts with exit code 13 only while a dependency is still pending or active"):
        assert token in dependency, token
    strategy = _read(CAMPAIGN / "references" / "step-02-strategy.md")
    assert "**Tier A on Tier B**" in strategy and "HALT (exit code 4, `circular-deps`)" in strategy
    tiers = _paragraph(doc, "Do not make a Tier A library depend on a Tier B library")
    assert "Strategy rejects such a plan with exit code 4" in tiers and "(`tier_inversions`)" in tiers


def test_campaign_doc_names_the_capstone_apart_from_the_projects_own_stack():
    """The capstone is `<campaign name>-campaign-stack`, or `-capstone-stack` when that is the project's own stack:
    the campaign name defaults to the project name, and `<project>-stack` is the stack create-stack-skill builds for
    the project, which the capstone leaves alone. The names the page gives are the helper's."""
    manifest = _script(CAMPAIGN / "scripts" / "campaign-parse-manifest.py")
    assert manifest.stack_name("acme-web") + "-stack" == "acme-web-campaign-stack"
    doc = _read(CAMPAIGN_DOC)
    [row] = [line for line in doc.splitlines() if line.startswith("| 6 | Capstone |")]
    assert "`<campaign name>-campaign-stack`" in row
    assert manifest.stack_name("!!!") + "-stack" == "campaign-stack"
    assert manifest.stack_name("marketing", "marketing-campaign") + "-stack" == "marketing-capstone-stack"
    [capstone] = [line for line in doc.splitlines() if line.startswith("- **One capstone stack skill**:")]
    for token in ("`<campaign name>-campaign-stack`",
                  "the campaign name as a skill name, less a trailing `-stack`, cut to fit in 64 characters",
                  "`acme-web` gives `acme-web-campaign-stack`",
                  "a name with no ASCII letter or digit gives `campaign-stack`",
                  "The campaign name is your project name unless you gave one",
                  "leaves `<project>-stack`, the stack `skf-create-stack-skill` builds for your project when run alone, "
                  "untouched",
                  "as a campaign named `marketing` in a project named `marketing-campaign` would, the capstone takes "
                  "`-capstone` instead",
                  "From 14.0 on, a later campaign with the same name composes the same capstone again",
                  "A capstone composed before 14.0 stays where it was, at `<campaign name>-stack` (`<project>-stack` "
                  "for a campaign named after your project)"):
        assert token in capstone, token


def test_campaign_doc_follows_the_state_helper_and_the_result_line():
    """#587, #593: one helper writes, archives and recovers the state; the log is typed; the line has a schema."""
    contracts = _read(CAMPAIGN / "references" / "campaign-contracts.md")
    for token in ("copies the valid primary it read to `_campaign-state.yaml.bak`", "renamed over the old one",
                  "from the clock in UTC", "one typed and timestamped line per entry"):
        assert token in contracts, token
    assert "archive/<campaign name>-<UTC stamp>/" in _read(CAMPAIGN / "scripts" / "campaign-state.py")
    resume = _read(CAMPAIGN / "references" / "step-resume.md")
    assert "**`stage` 1 with no `{briefFile}`:**" in resume and "HALT (exit code 8, `missing-brief`)" in resume
    doc = _read(CAMPAIGN_DOC)
    for stale in ("[R]ecover", "[K]eep"):
        assert stale not in doc and stale not in resume, stale
    state = _paragraph(doc, "The single source of truth for campaign progress.")
    for token in ("`campaign-state.py`", "validates the state before and after the change", "(never an invalid one)",
                  "writes the new state atomically", "in UTC"):
        assert token in state, token
    recovery = _slice(doc, "### Re-invocation and recovery", "\n---\n")
    for token in ("`campaign-state.py archive`", "`archive/<name>-<UTC timestamp>/`",
                  "Setup itself refuses to overwrite a state file or a backup", "`campaign-state.py recover`"):
        assert token in recovery, token
    log = _paragraph(doc, "This log only grows.")
    assert "timestamped" in log and all(f"`{kind}`" in log for kind in ("decision", "auto", "event"))
    assert "halts the resume with exit code 8 (`missing-brief`)" in doc
    assert ("a headless resume prints the line the campaign finished with again: its success line, or its "
            "report-failure (exit code 10) or completed-with-failures (exit code 14) finish") in doc
    maintenance = _read(CAMPAIGN / "references" / "step-11-maintenance.md")
    assert "run it now, after the final state write" in maintenance
    assert "run `{onComplete}` without `--report-path`" in maintenance
    [hook] = [line for line in doc.splitlines() if line.startswith("- **`on_complete`**")]
    assert "after its final state write" in hook and "only when the report was written" in hook
    # #1109: the Campaign page says what step-11 and customize.toml say: a shell command, from the project root.
    assert "a shell command, run from your project root" in hook and "run it from `{project-root}`." in maintenance
    assert ("Unlike BMad core, where `on_complete` is an instruction, Campaign hands the value to the shell, so an "
            'instruction such as "run Test Skill" fails.') in hook
    assert "the campaign logs the exit code, without what the command printed, and still succeeds." in hook
    assert DOCS_HOOK_SECRET in hook
    schema = json.loads(_read(SCHEMAS / "skf-campaign-result-envelope.v1.json"))
    assert {"exit_code", "halt_reason", "export_verdicts", "skills_excluded"} <= set(schema["required"])
    for token in ("`skf-campaign-result-envelope.v1.json`", "`export_verdicts`", "`skills_excluded`", "`stage_outcomes`",
                  "the health check displays the `SKF_CAMPAIGN_RESULT_JSON` line as the run's last line",
                  "every field the schema requires"):
        assert token in doc, token
    seeded = "a seeded run is an unattended run (CI)"
    assert seeded in _read(CAMPAIGN / "SKILL.md")
    [brief] = [line for line in doc.splitlines() if line.startswith("| `--brief <file>` |")]
    for token in ("a seeded run is an unattended (CI) run that takes every default",
                  "give the same file at the Setup question instead, which stays interactive"):
        assert token in brief, token


# --------------------------------------------------------------------------
# The workflows reference, forge-auto, the Ferris page and the architecture
# page: the v3.0.0 behaviour of each workflow
# --------------------------------------------------------------------------

GITHUB_BLOB = "https://github.com/armelhbobdad/bmad-module-skill-forge/blob/main/"
REFERENCE_PAGES = (WORKFLOWS, FORGE_AUTO, AGENTS, ARCHITECTURE)
LINK_OR_SECTION_RE = re.compile(r"\]\(" + re.escape(GITHUB_BLOB) + r"([^)#\s]+)\)|§ \"([^\"]+)\"(?: / \"([^\"]+)\")?")
# Each setting the docs name, by the workflow whose customize.toml holds it, and the ones the docs call gone.
SETTINGS_TAKING_EFFECT = {
    "skf-test-skill": ("default_threshold", "test_report_template_path"),
    "skf-drop-skill": ("forbid_purge_in_headless",),
    "skf-rename-skill": ("force_source_authority_in_headless",),
    "skf-refine-architecture": ("output_folder_path", "refinement_rules_path"),
    "skf-verify-stack": ("persistent_facts", "report_template_path"),
    "skf-campaign": ("report_template_path",),
    "skf-audit-skill": ("drift_report_template_path",),
    "skf-analyze-source": ("analysis_report_template_path",),
}
SETTINGS_REMOVED = {
    "skf-test-skill": ("scoring_rules_path", "output_formats_path"),
    "skf-drop-skill": ("default_mode",),
    "skf-audit-skill": ("severity_rules_path",),
    "skf-verify-stack": ("output_folder_path",),
}
RA_RULES_TABLES = ("Gap Classification", "Issue Classification", "Issue Severity", "VS Report Integration",
                   "Improvement Classification", "Improvement Value")


def _section(name: str) -> str:
    """docs/workflows.md's `### <name>` section, up to its **Agent:** line."""
    return _slice(_read(WORKFLOWS), f"### {name}", "**Agent:**")


def _schema(name: str) -> dict:
    return json.loads(_read(SCHEMAS / name))


def _settings(skill: str) -> dict:
    """The [workflow] table of a skill's bundled customize.toml."""
    return tomllib.loads(_read(SRC / skill / "customize.toml"))["workflow"]


def _headings(path: Path) -> set[str]:
    return {heading.strip() for heading in re.findall(r"^#{1,6} (.+)$", _read(path), re.M)}


def test_reference_pages_link_to_files_and_sections_that_exist():
    """#600: each source link on the four pages names a file on main, and each § after it a heading of that file.

    The lifted headless contracts moved sections out of SKILL.md (drop, rename, refine-architecture), so a link
    that still names a SKILL.md section points at nothing. A § without a link before it on its line is refused.
    """
    links = 0
    for page in REFERENCE_PAGES:
        for line in _read(page).splitlines():
            target = None
            for match in LINK_OR_SECTION_RE.finditer(line):
                if match.group(1):
                    target = REPO_ROOT / match.group(1)
                    assert target.is_file(), (page.name, match.group(1))
                    links += 1
                    continue
                assert target is not None, (page.name, line[:80])
                for heading in filter(None, match.groups()[1:]):
                    assert heading in _headings(target), (page.name, match.group(0), heading)
    assert links > 10


def test_pipeline_docs_name_the_circuit_breakers_the_gate_applies():
    """#586: TS stops a pipeline on any verdict but PASS, and VS only on zero coverage.

    pipeline-contracts.md's Circuit Breakers rows are what pipeline-gate.py applies, and an alias given without its
    argument asks for it, or halts a headless run; workflows.md and forge-auto.md say the same.
    """
    breakers = _slice(_read(SRC / "bmod-skf" / "scripts" / "shared" / "references" / "pipeline-contracts.md"), "## Circuit Breakers",
                      "### Bracket Syntax")
    [ts] = [row for row in breakers.splitlines() if row.startswith("| TS |")]
    [vs] = [row for row in breakers.splitlines() if row.startswith("| VS |")]
    for token in ("Any verdict but PASS", "a post-score cap forced", "INCONCLUSIVE or pass-with-drift"):
        assert token in ts, token
    assert "Zero coverage" in vs and "NOT_FEASIBLE included" in vs
    [audit] = [row for row in breakers.splitlines() if row.startswith("| AS |")]
    assert "unless `next_workflow` is `update-skill`" in audit
    mode = _read(SRC / "skf-forger" / "references" / "pipeline-mode.md")
    assert "each input in `missing_args`" in mode and "In `{headless_mode}`, ask nothing: HALT" in mode
    doc = _read(WORKFLOWS)
    [bullet] = [line for line in doc.splitlines() if line.startswith("- **Circuit breakers**")]
    for token in ("TS settles any verdict but PASS", "VS covers none of the technologies the architecture keeps",
                  "a FAIL that a cap forced although the score clears the threshold",
                  "on INCONCLUSIVE and on pass-with-drift", "VS stops the pipeline only on zero coverage",
                  "a `NOT_FEASIBLE` verdict with coverage goes on to RA", "each `Blocked` pair"):
        assert token in bullet, token
    assert "VS finds every integration blocked" not in doc
    [maintain] = [line for line in doc.splitlines() if line.startswith("- **`maintain` skips")]
    assert "unless the source moved past the ref the skill was built from" in maintain
    assert "`--target-ref <upstream_ref>`" in maintain
    alias = _paragraph(_slice(doc, "### Pipeline Aliases", "### How It Works"), "An alias given without its argument")
    assert "asks for it" in alias and "halts instead, before any workflow runs" in alias
    forge_auto = _read(FORGE_AUTO)
    for token in ("The pipeline goes on to export only when Test Skill settles a PASS",
                  "Every other verdict but PASS stops it there too",
                  "a FAIL that a cap forced although the score clears 90%", "INCONCLUSIVE (", "and pass-with-drift"):
        assert token in forge_auto, token


def test_forge_auto_says_the_manual_repair_chain_tests_at_the_default_bar():
    """#586: a chain with no alias re-tests at Test Skill's default bar, so keeping 90% takes the offer or a flag."""
    thresholds = _slice(_read(TEST_SKILL / "references" / "init.md"), "### 1b.", "### 2.")
    assert re.search(r"\|\s*`forge-auto`\s*\|\s*90\s*\|", thresholds)
    # #1189: with no flag and no team override, a chain with no alias falls to the bundled 80.
    assert ("the table's value for `{pipeline_alias}` when the table lists it (`\"pipeline default ({pipeline_alias} "
            "→ {N}%)\"`) and `80` (`\"bundled default (80%)\"`)") in thresholds
    assert re.search(r'^default_threshold = ""$', _read(TEST_SKILL / "customize.toml"), re.M)
    routes = _slice(_read(SRC / "bmod-skf" / "scripts" / "shared" / "references" / "pipeline-contracts.md"), "### Repair Routes",
                    "## Anti-Patterns")
    assert "TS, at the recorded threshold" in routes
    [repair] = [line for line in _read(FORGE_AUTO).splitlines() if "To fix the gaps, run" in line]
    for token in ("That chain has no alias, so Test Skill re-tests it at the default 80% bar",
                  "he offers that repair route himself, at the recorded 90% threshold",
                  "accept his offer to keep forge-auto's 90%",
                  "`@Ferris TS <name> --threshold=90`, then `@Ferris EX <name>`"):
        assert token in repair, token


def test_pipeline_docs_say_a_resume_comes_from_the_journal():
    """#587: a pipeline keeps its state in a journal in its run folder, which the next activation offers to resume.

    The pipeline result in the sidecar stays the chain's outcome, a quality halt offers its repair route, the offer
    can be dropped, and a headless start that names nothing to run stops.
    """
    contracts = _read(SRC / "bmod-skf" / "scripts" / "shared" / "references" / "pipeline-contracts.md")
    state = _slice(contracts, "## Pipeline State", "## Pipeline Result")
    assert "`pipeline-journal.json`" in state and "`{project-root}/_bmad-output/.skf-run/skf-forger-<run_id>/`" in state
    assert "`{sidecar_path}/pipeline-result-latest.json`" in _slice(contracts, "## Pipeline Result",
                                                                  "## Resume and Repair")
    routes = _slice(contracts, "### Repair Routes", "## Anti-Patterns")
    assert "`US <skill> --from-test-report` joins the plan" in routes
    forger = _read(FORGER_SKILL)
    for token in ("runs at once", "**Nothing to run.**", 'pipeline-journal.py" discard'):
        assert token in forger, token
    [resume] = [line for line in _read(WORKFLOWS).splitlines() if line.startswith("- **Resume:**")]
    for token in ("`pipeline-journal.json`", "`_bmad-output/.skf-run/`", "rerun the step it stopped on with the "
                  "recorded plan", "A quality halt gets its repair route instead",
                  "`US <name> --from-test-report`, then TS and EX at the recorded threshold", "drop the offer",
                  "`pipeline-result-latest.json` in his sidecar folder"):
        assert token in resume, token
    architecture = _read(ARCHITECTURE)
    for text in (_paragraph(architecture, "**Chained runs**"), _paragraph(architecture, "Pipeline-facing workflows")):
        for token in ("`pipeline-journal.json`", "`_bmad-output/.skf-run/`", "`pipeline-result-latest.json`"):
            assert token in text, token
    assert "Audit Skill does the same" not in architecture
    agents = _read(AGENTS)
    menu = _paragraph(agents, "Ferris shows his menu as a numbered table")
    assert "A code, alias or chain you give with the invocation" in menu and "runs at once" in menu
    memory = _slice(agents, "**Memory:**", "[Getting Started")
    for token in ("a journal in its own run folder under `_bmad-output/.skf-run/`", "drop the offer",
                  "`--headless` (or `-H`)", '"Nothing to run"'):
        assert token in memory, token


def test_the_resume_pick_takes_a_stopped_chains_offer_headless_too():
    """#1169: `resume` is a pick of its own (`campaign resume` stays CA's) that runs the Resume procedure, a
    headless start with no pick names it, a chain cut off mid-step is a question with its last write, and a
    drop of one asks first."""
    forger = _read(FORGER_SKILL)
    greeting = _slice(forger, "6. **Greet, then dispatch or wait.**", "\n")
    picks = _slice(greeting, "When the invocation carries a pick", "greet in one line")
    for token in ("`resume` as the whole pick, which takes step 5's offer", "`@Ferris resume`",
                  "`/skf-forger resume --headless`",
                  "`campaign resume` stays CA's"):
        assert token in picks, token
    halt = _slice(greeting, "and no pick, HARD HALT", "Otherwise")
    assert ("start me without `--headless`, or run `/skf-forger resume --headless` to take the offer a stopped "
            "chain left: <route>.\"") in halt
    offer = _slice(greeting, "Put step 5's offer", "End the greeting")
    for token in ("by its `kind`", "`halted_on.code` and `halted_on.reason` beside an `error` route",
                  "an `interrupted` offer as a question, not a recommendation",
                  "or is still running in another session (last write `updated_at`)", "ask whether to resume it",
                  "When `derived.is_first_run` is true, SF comes ahead of the offer"):
        assert token in offer, token
    accepted = _slice(forger, "- **An accepted resume or repair offer**", "\n")
    assert "or the pick `resume` (`campaign resume` is CA's)" in accepted and "Resume procedure" in accepted
    dropped = _slice(forger, "- **An offer the user wants dropped**", "\n")
    confirm = ("when the chain to drop is `interrupted` (the offer, or the one the user names among `chains`), first "
               "confirm once that the user wants it dropped, naming its `updated_at`")
    assert confirm in dropped and dropped.index(confirm) < dropped.index('pipeline-journal.py" discard')
    resume = _read(SRC / "skf-forger" / "references" / "pipeline-mode.md").split("## Resume", 1)[1]
    resume = resume.split("\n## ", 1)[0]
    for token in ("or picks `resume`", 'HALT with "**Nothing to resume.**"', "`nothing-to-resume: <message>`",
                  "`user-action-required: <user_action>`", "write the failed pipeline result as step 1 does",
                  "supersedes no journal", "A headless offer whose `user_action` is null goes on"):
        assert token in resume, token
    reopen = _slice(resume, "`<journal>` is the path the offer named", "Otherwise go on with step 3")
    assert ("HALT with what it printed; in `{headless_mode}`, first write the failed pipeline result as step 1 does, "
            "with its `message` (or what it printed, when that is no JSON object) as the halt reason") in reopen
    # The three headless halts each write it with step 1's call: no third finish call.
    assert resume.count("the failed pipeline result as step 1 does") == 3
    contracts = _slice(_read(SRC / "bmod-skf" / "scripts" / "shared" / "references" / "pipeline-contracts.md"), "## Resume and Repair",
                       "### Repair Routes")
    for token in ("`resume` also prints the journal's `started_at` and `updated_at`, its last write",
                  "A headless `resume` pick that takes no offer writes a failed pipeline result with no step",
                  "`nothing-to-resume: <message>`", "`user-action-required: <user_action>`",
                  "which supersedes no journal"):
        assert token in contracts, token
    [bullet] = [line for line in _read(WORKFLOWS).splitlines() if line.startswith("- **Resume:**")]
    for token in ("`@Ferris resume`", "`/skf-forger resume --headless`", "`user-action-required`",
                  "`nothing-to-resume`"):
        assert token in bullet, token
    memory = _slice(_read(AGENTS), "**Memory:**", "[Getting Started")
    for token in ("`@Ferris resume`", "`/skf-forger resume --headless`", "may still be running in another session",
                  "asks before resuming or dropping it", "When a campaign is unfinished, he names it",
                  "with `CA` to go on with it", "in its default folder, `forge-data/_campaign/`",
                  "moved with `campaign_workspace_path`"):
        assert token in memory, token


def test_agents_doc_says_ws_shows_drift_and_an_unfinished_campaign():
    """#1169: WS reads the latest audits and an unfinished campaign, and the menu row says so."""
    ws = _slice(_read(FORGER_SKILL), "- **WS**:", "## Pipeline Mode")
    for token in ("their test verdicts and latest audits", "an unfinished campaign", "`drift`", "`campaign`"):
        assert token in ws, token
    [row] = [line for line in _read(AGENTS).splitlines() if line.startswith("| 17 | WS |")]
    assert "any drift an audit found after its test, an unfinished campaign in its default folder" in row


def test_headless_docs_name_every_workflow_whose_line_is_the_last():
    """#593: Test Skill, Campaign, Export Skill, Audit Skill and Drop Skill (v4.0.0 quality gate run 1,
    skf-audit-skill and skf-drop-skill enhancement-1) bind the line the shared health check displays last, as
    setup's envelope is; a Drop Skill dry run displays its own line last. #1113: so do Analyze Source, Create
    Skill, Stack Skill, Refine Architecture, Rename Skill and Verify Stack, and a Rename Skill dry run ends on its
    own line."""
    assert "it displays that line verbatim as its very last line" in _read(SRC / "bmod-skf" / "scripts" / "shared" / "health-check.md")
    assert "bind `{result_envelope_line}`" in _read(TEST_SKILL / "references" / "report.md")
    assert "bound `{result_envelope_line}`" in _read(SRC / "skf-campaign" / "references" / "health-check.md")
    export = SRC / "skf-export-skill" / "references"
    assert "When `{headless_mode}` is true, bind `{result_envelope_line}` ← the line and do not display it here" in (
        _read(export / "summary.md"))
    assert "summary.md §6 bound `{result_envelope_line}` to the `SKF_EXPORT_RESULT_JSON` line" in (
        _read(export / "health-check.md"))
    audit = SRC / "skf-audit-skill" / "references"
    assert "When `{headless_mode}` is true, bind `{result_envelope_line}` ← the line and do not display it here" in (
        _read(audit / "report.md"))
    assert "Result Contract bound `{result_envelope_line}` to the `SKF_AUDIT_RESULT_JSON` line" in (
        _read(audit / "health-check.md"))
    drop = SRC / "skf-drop-skill" / "references"
    assert "When `{headless_mode}` is true, bind `{result_envelope_line}` ← the line and do not display it here" in (
        _read(drop / "report.md"))
    assert "report.md bound `{result_envelope_line}` to the `SKF_DROP_SKILL_RESULT_JSON` line" in (
        _read(drop / "health-check.md"))
    assert "after the delete and before the HALT, with nothing after it" in _read(drop / "select.md")
    assert "after the delete and with nothing after it" in _read(SRC / "skf-rename-skill" / "references" / "select.md")
    # #1113: each of these six binds the line at its ending and its relay says so.
    bind = "bind `{result_envelope_line}` ← "
    for skill, endings, line in (
            ("skf-analyze-source", ("generate-briefs.md", "step-auto-scope.md", "auto-docs-only.md"),
             "SKF_ANALYZE_RESULT_JSON"),
            ("skf-create-skill", ("report.md",), "SKF_CREATE_SKILL_RESULT_JSON"),
            ("skf-create-stack-skill", ("report.md",), "SKF_STACK_RESULT_JSON"),
            ("skf-refine-architecture", ("report.md",), "SKF_REFINE_ARCHITECTURE_RESULT_JSON"),
            ("skf-rename-skill", ("report.md",), "SKF_RENAME_SKILL_RESULT_JSON"),
            ("skf-verify-stack", ("report.md",), "SKF_VERIFY_STACK_RESULT_JSON")):
        refs = SRC / skill / "references"
        for ending in endings:
            text = _read(refs / ending)
            assert bind in text and "do not display it here" in text, (skill, ending)
        relay = _read(refs / "health-check.md")
        assert "bound `{result_envelope_line}` to the " in relay, skill
        assert f"`{line}` line without displaying it" in relay, skill
    setup = _slice(_read(WORKFLOWS), "**Exception: `/skf-init-forge` headless", "**Exception: `/skf-quick-skill` headless")
    final = _paragraph(setup, "Setup is not the only workflow whose result line is the run's final message")
    for token in ("`SKF_TEST_RESULT_JSON`", "`SKF_CAMPAIGN_RESULT_JSON`", "displays it last",
                  "Export Skill (a `--dry-run` too)", "`SKF_EXPORT_RESULT_JSON`",
                  "Audit Skill", "`SKF_AUDIT_RESULT_JSON`", "Drop Skill", "`SKF_DROP_SKILL_RESULT_JSON`",
                  "A Drop Skill `--dry-run` stops at its confirmation gate and displays its line itself, last.",
                  "(under `--no-health-check`, Test Skill displays it itself as its last line)",
                  "So does a Rename Skill `--dry-run`."):
        assert token in final, token
    # #1113: each list is pinned whole, so a name dropped from it or moved fails here, and "Rename Skill" is read
    # in the list, not in the dry-run sentence after it.
    workflows = ("a headless Analyze Source, Create Skill (one brief, not `--batch`), Stack Skill, Test Skill, Quick "
                 "Skill (one target, not `--batch`), Brief Skill (also under `[auto]`), Update Skill, Audit Skill, "
                 "Drop Skill, Export Skill (a `--dry-run` too), Refine Architecture, Rename Skill, Verify Stack or "
                 "campaign run hands its")
    lines = ("its `SKF_ANALYZE_RESULT_JSON`, `SKF_CREATE_SKILL_RESULT_JSON`, `SKF_STACK_RESULT_JSON`, "
             "`SKF_TEST_RESULT_JSON`, `SKF_QUICK_SKILL_RESULT_JSON`, `SKF_BRIEF_RESULT_JSON`, "
             "`SKF_UPDATE_RESULT_JSON`, `SKF_AUDIT_RESULT_JSON`, `SKF_DROP_SKILL_RESULT_JSON`, "
             "`SKF_EXPORT_RESULT_JSON`, `SKF_REFINE_ARCHITECTURE_RESULT_JSON`, `SKF_RENAME_SKILL_RESULT_JSON`, "
             "`SKF_VERIFY_STACK_RESULT_JSON` or `SKF_CAMPAIGN_RESULT_JSON` line to the shared health check")
    assert workflows in final and lines in final
    assert final.index(workflows) < final.index(lines) < final.index("So does a Rename Skill `--dry-run`.")
    bypass = _paragraph(_read(TEST_SKILL / "references" / "report.md"), "**`--no-health-check` flag bypass.**")
    assert "display `{result_envelope_line}` verbatim as the run's last line" in bypass


def test_quick_skill_documents_the_registry_lookup_and_the_hints():
    """#582, #594: a package name asks every registry, a headless run keeps the first pick, and the hint flags.

    resolve-target.md runs the ambiguous-name and multi-language gates the section describes, and batch-mode.md
    refuses the hint flags with the halt the docs name.
    """
    resolve = _read(QUICK / "references" / "resolve-target.md")
    for token in ("asks every deterministic registry (npm, PyPI, crates.io)",
                  "a JavaScript, TypeScript, Python or Rust hint makes the resolver ask that language's registry alone",
                  "the first registry, in the order npm, PyPI, crates.io, that gives a GitHub repository",
                  "keep the chain's pick and never halt", "`also_found_in`",
                  "Select: [C] Continue with 1 · [2] to [n] Use that language · [A] Abort",
                  "headless mode auto-proceeds with the helper's pick", "set `language` to `markdown`"):
        assert token in resolve, token
    assert "exit code 3" in _slice(resolve, "- **IF A**: HARD HALT with **exit code", ")")
    assert "has no registry API" in _read(QUICK / "references" / "ecosystem-check.md")
    before = _slice(_read(BATCH_MODE), "## Before the Batch Starts", "## Input format")
    halt = re.search(r"HARD HALT with \*\*exit code (\d+) \(([a-z-]+)\)\*\*", before)
    assert halt and "`--language-hint` and `--scope-hint` are single-target flags too" in before
    section = _quick_section()
    lookup = _paragraph(section, "**Package names:**")
    for token in ("every registry of npm, PyPI and crates.io",
                  "a JavaScript, TypeScript, Python or Rust language hint asks only that language's registry",
                  "When more than one registry answers and at least one gives a GitHub repository, an interactive run "
                  "lists every candidate and asks which project to build",
                  "keeps the first registry's pick (npm, then PyPI, then crates.io)", "`also_found_in` warning",
                  "a project on another host; a skill of that one takes Brief Skill on a local clone",
                  "A registry that refuses or drops the connection, or answers with an error, is asked once more, unless the error "
                  "itself took longer than the time limit.",
                  "An interactive run says so and asks, except about one that only did not answer in time and comes after the pick. "
                  "When none gave a pick and one of them could not be read or did not answer in time, it searches the web only if "
                  "you tell it to.",
                  "A headless run stops with exit code `3` and builds nothing when that registry comes before the pick, or when none "
                  "gave a pick: run it again later, or name the project yourself.",
                  "When the registry comes after the pick, the run goes on and names it in its `also_found_in` or "
                  "`registry_not_read` warning.",
                  "its GitHub URL, its registry page URL or a language hint (`language=` on a batch line)"):
        assert token in lookup, token
    assert "Ecosystem check (skipped until agentskills.io offers a registry API)" in section
    overrides = _slice(section, "**Per-target overrides**", "**Safety:**")
    for flag in ("--language-hint", "--scope-hint"):
        [row] = [line for line in overrides.splitlines() if line.startswith(f"- `{flag} ")]
        assert row.endswith("Single-target runs only."), row
    refusal = _paragraph(overrides, "`--description` and `--exports` do not combine with `--batch`")
    assert (f"`--language-hint` and `--scope-hint` are refused with `--batch` too (exit `{halt.group(1)}`, "
            f"`{halt.group(2)}`)") in refusal
    languages = _paragraph(section, "**Languages:**")
    for token in ("`[C]` to keep the first", "`[2]` to `[n]` to use that one", "`[A]` to abort (exit `3`)",
                  "A headless run keeps the first and records the choice"):
        assert token in languages, token
    shape = _paragraph(section, "**Skills modules:**")
    assert "`--scope-hint <path>`" in shape and "the language `markdown`" in shape


def test_brief_skill_documents_package_targets_and_headless_scope_defaults():
    """#582, #594: the target prompt takes a package or its registry page; a headless scope type takes a default."""
    gather = _read(SRC / "skf-brief-skill" / "references" / "gather-intent.md")
    for token in ("A **package name or registry page**", "its `target_version`, when not null, pre-fills "
                  "`target_version`", "Offer every candidate, numbered"):
        assert token in gather, token
    # The user reads which registry was not read before the brief takes another one's repository, or none.
    lookup = _slice(gather, "#### 3.1b Branch", "#### 3.2 Branch")
    shown = ("When its `warning` is not null, show that line with the repository or the candidates, before you go on: it names each "
             "registry that could not be read or did not answer in time, and the name may belong to another project there.")
    assert shown in lookup[:lookup.index("- **`ok`**")]
    [none] = [line for line in lookup.splitlines() if line.startswith("- **`fallthrough`**")]
    assert ('When `registry_outcomes` holds a `timeout` or an `error`, add: "{each such registry} could not be read, and may hold '
            'it: you can also try again later." Then re-display the §3.1 prompt.') in none
    [several] = [line for line in lookup.splitlines() if line.startswith("- **`ambiguous`**")]
    assert "the name may belong to more than one project, also when `also_found_in` is empty. Offer every candidate" in several
    args = _read(SRC / "skf-brief-skill" / "references" / "headless-args.md")
    assert "takes the scope type's headless default and names it in the envelope's `warnings`" in args
    target = _paragraph(_section("Brief Skill (BS)"), "**Target:**")
    for token in ("a package name or its registry page", "`requests==2.31.0`", "npmjs.com, pypi.org or crates.io",
                  "lists every candidate", "pre-fills `target_version`", "still needs a URL or a path"):
        assert token in target, token
    item = _slice(_read(WORKFLOWS), "1. **Pre-supplied inputs replace prompts.**", "2. **Structured exit-code map.**")
    for scope_type in ("full-library", "public-api", "component-library", "specific-modules"):
        assert f"`{scope_type}` " in item, scope_type
    for token in ("`warn: headless boundary default <type>: ...`", "falls back to full-library",
                  "`scope.rationale`", "`scope_type=reference-app` without `include`",
                  "halt with `input-missing` (exit `2`)"):
        assert token in item, token


def test_create_skill_documents_the_brief_lookup_the_batch_and_its_result_line():
    """#594, #593: CS's brief lookup, its validated batch, and its result line on every brief and every halt."""
    load = _read(SRC / "skf-create-skill" / "references" / "load-brief.md")
    for token in ("**One brief:** load it", "**Several briefs:** interactive, list each one",
                  "exit code 2, `brief-missing`"):
        assert token in load, token
    batch = _read(SRC / "skf-create-skill" / "references" / "batch-mode.md")
    assert "`create-skill-batch-latest.json`" in batch and "the highest exit code among the briefs that failed" in batch
    schema = _schema("skf-create-skill-result-envelope.v1.json")
    codes = schema["properties"]["exit_code"]["enum"]
    assert codes == [0, 2, 3, 4, 5, 6]
    section = _section("Create Skill (CS)")
    which = _paragraph(section, "**Which brief:**")
    for token in ("loads the only brief in `forge_data_folder`", "an interactive run asks which one to compile",
                  "a headless run stops with exit `2` (`brief-missing`)"):
        assert token in which, token
    batch_doc = _paragraph(section, "**Batch mode:**")
    for token in ("folders of briefs", "Every brief is validated before the first one compiles",
                  "with the validator's first message", "an earlier brief of the batch already has",
                  "A HARD HALT ends only its own brief", "`create-skill-batch-latest.json`",
                  "the highest exit code among its briefs, `0` when every brief finished", "goes on where it stopped",
                  "Its result is the file its `batch_summary` event's `summary_path` names",
                  "the `-latest.json` copy holds the last batch summary written, which may be another batch's"):
        assert token in batch_doc, token
    # #1149: the runtime check On Activation runs; with no `uv` the result emitter cannot run, so no line
    halts = _paragraph(section, "**Halts:**")
    for token in ("checks that `uv` is on your PATH as it starts", "exit `3` (`helper-missing`",
                  "under `--batch` too", "phase `on-activation:runtime`",
                  "so that halt shows its message alone, with no result line"):
        assert token in halts, token
    assert "python3" not in halts
    assert "Ecosystem check" not in section and "Load brief → Extract" in section
    doc = _read(WORKFLOWS)
    envelopes = _paragraph(doc, "**Other workflows emit result envelopes too.**")
    assert "adding `--result-dir \"{forge_version}\"` once step 7 has created `{forge_version}`" in _read(
        SRC / "skf-create-skill" / "SKILL.md")
    for token in ("one `SKF_CREATE_SKILL_RESULT_JSON` line per finished brief on stdout",
                  "one on stderr at every HARD HALT, in every mode (except when `uv` is missing as it starts)",
                  "`create-skill-result-<timestamp>.json`",
                  "once the skill's version folder under `forge_data_folder` exists (every finished brief, and a halt "
                  "after step 7 creates it)"):
        assert token in envelopes, token
    assert "only when it halts" not in envelopes
    reading = _paragraph(doc, "**Reading the result lines.**")
    assert "AN, CS, SS" in reading and f"a CS halt has `{codes[1]}` to `{codes[-1]}`" in reading
    [row] = [line for line in doc.splitlines() if line.startswith("| CS | `SKF_CREATE_SKILL_RESULT_JSON`")]
    for field in ("status", "exit_code", "phase"):
        assert field in schema["properties"] and f"`{field}`" in row, field
    assert "halt_reason" in schema["properties"]["summary"]["properties"] and "`summary.halt_reason`" in row
    assert "security_result" in schema["properties"]["summary"]["properties"] and "`summary.security_result`" in row
    assert "only when it stops early" not in row
    # #902: Update Skill's line carries the scan's outcome in its wrapper
    [row] = [line for line in doc.splitlines() if line.startswith("| US | `SKF_UPDATE_RESULT_JSON`")]
    update = _schema("skf-update-result-envelope.v1.json")["properties"]["skf_update"]["properties"]
    assert "security_result" in update and "`skf_update.security_result`" in row


def test_stack_skill_documents_its_inputs_run_state_and_result_fields():
    """#594, #587, #593: SS's inputs, run folder, review, halts and result line are its invocation contract's."""
    refs = SRC / "skf-create-stack-skill" / "references"
    contract = _read(refs / "invocation-contract.md")
    rows = {line.split("|")[1].strip(): line for line in contract.splitlines() if line.startswith("| ")}
    names = re.findall(r"`([a-z_]+)`:", rows["**Inputs**"])
    assert names == ["project_path", "skills", "stack_name", "scope_overrides", "architecture_doc_path", "mode"]
    assert "deleted when the run finishes or the user cancels" in rows["**Outputs**"]
    assert "`unknown-verdict-token`" in rows["2"] and "`input-invalid`" in rows["2"]
    assert "`helper-missing`" in rows["3"]
    assert "with `-stack` appended when it does not already end in it" in _read(refs / "init.md")
    assert "display the full draft only when the user asks, never in a headless run" in _read(refs / "compile-stack.md")
    section = _section("Stack Skill (SS)")
    inputs = _paragraph(section, "**Inputs:**")
    for name in names:
        assert f"`{name}`" in inputs, name
    for token in ("`-stack` is appended when the name lacks it", "exit `2` (`input-invalid`)", "import-count helper"):
        assert token in inputs, token
    state = _paragraph(section, "**Run state:**")
    for token in ("`_bmad-output/.skf-run/`", "deleted when the run finishes or you cancel it",
                  "the full draft only when you ask, and never in a headless run",
                  "offers to resume at that review"):
        assert token in state, token
    halts = _paragraph(section, "**Halts:**")
    assert "exit `3` (`helper-missing`)" in halts and "exit `2` (`unknown-verdict-token`)" in halts
    assert "exit `2` (`empty-scope`)" in halts and "`scope_overrides` with `<name>: include`" in halts
    # The rerun rule has a paragraph of its own: Run state covers the run folder and the resume offer.
    reruns = _paragraph(section, "**Reruns:**")
    for token in ("names a stack SKF already published", "`kept` or `new`",
                  "keeps by default every published library code mode still finds in at least one file",
                  "`prior_kept`"):
        assert token in reruns, token
    assert "`prior_kept`" not in state and "already published" not in state
    safety = _paragraph(section, "**Safety:**")
    assert "the folder `stack_name` names (by default `<project>-stack`, or a skill name made of it) when SKF generated " \
           "it" in safety
    assert "(`<project_name>-stack`, or a skill name made of it)" in _read(GETTING_STARTED)
    workflows = _read(WORKFLOWS)
    assert "or a skill name made of it when that is none, which SS tells you: `my_app` gives `my-app-stack`" in workflows
    assert "So does a headless run with no `stack_name` when SS can make no skill name of the project's name" in workflows
    assert "at its first step, before counting or writing anything" in safety
    doc = _read(WORKFLOWS)
    assert "[`skills/bmod-skf/scripts/schemas/skf-stack-result-envelope.v1.json`]" in _paragraph(
        doc, "**Other workflows emit result envelopes too.**")
    schema = _schema("skf-stack-result-envelope.v1.json")
    [row] = [line for line in doc.splitlines() if line.startswith("| SS | `SKF_STACK_RESULT_JSON`")]
    for field in ("mode", "stack_libraries", "skill_package", "quality_score", "security_result", "run_id",
                  "result_path", "headless_decisions", "warnings", "exit_code", "halt_reason", "error"):
        assert field in schema["properties"] and f"`{field}`" in row, field
    assert "not a test-skill score" in schema["properties"]["quality_score"]["description"]
    assert "not a Test Skill score" in row


def test_analyze_source_documents_the_opening_question_the_archive_and_the_ref_flags():
    """#602, #594: one opening question, [D] in two menus, the archived report and the ref flags."""
    refs = SRC / "skf-analyze-source" / "references"
    init = _read(refs / "init.md")
    for token in ("ask at most one opening question",
                  "analyze-source-report-{project_name}-$(date -u +%Y%m%d-%H%M%S).md",
                  "`--target-ref <ref>` names one git tag or branch for every project path",
                  "`--target-refs` and `--target-ref` are mutually exclusive"):
        assert token in init, token
    assert "Interactive only" in _read(refs / "discover-additional-source.md")
    for menu in ("map-and-detect.md", "recommend.md"):
        assert "[D] Discover Additional Source" in _read(refs / menu), menu
    assert "A headless run defers nothing" in _read(refs / "identify-units.md")
    section = _section("Analyze Source (AN)")
    questions = _paragraph(section, "**Questions:**")
    for token in ("asks at most one opening question", "map-and-detect and recommend menus",
                  "`[D]` Discover Additional Source"):
        assert token in questions, token
    note = _paragraph(section, "**Note:**")
    for token in ("an unfinished analysis of the same target resumes", "`AN[auto]`", "of a different target",
                  "`analyze-source-report-<project>-<YYYYMMDD-HHmmss>.md`", "a fresh analysis starts"):
        assert token in note, token
    flags = _paragraph(_read(WORKFLOWS), "To run these without questions, pass their inputs as flags.")
    for token in ("Both hints apply to an `AN[auto]` run too", "defers the units outside `--intent-hint` before step 4",
                  "a headless run only ranks by it", "`--target-ref <ref>`", "`--target-refs <path:ref,...>`",
                  "which pins with `--pin`", "not with `--target-ref` or `[auto]`"):
        assert token in flags, token


def test_audit_section_documents_upstream_the_baseline_and_label_differences():
    """#588, #594 and the #556 pre-release docs drift fix: upstream, the baseline halts, the label table, the AS row."""
    schema = _schema("skf-audit-result-envelope.v1.json")
    for reason in ("no-baseline", "source-unreadable", "helper-missing"):
        assert reason in schema["properties"]["halt_reason"]["enum"], reason
    assert "upstream_moved is true" in schema["properties"]["next_workflow"]["description"]
    diff = " ".join(_read(SRC / "bmod-skf" / "scripts" / "skf-structural-diff.py").split())
    assert "label_changes" in diff and "so a difference in them is not drift" in diff
    section = _section("Audit Skill (AS)")
    upstream = _paragraph(section, "**Upstream:**")
    for token in ("`[C]` audit the newer ref", "a private tree of the run's own", "`[S]` stay on the baseline",
                  "`@Ferris US <name> --target-ref <ref>`", "`[X]` stop", "`upstream_drift_choice=S` or `X`",
                  "The `dirty_worktree_choice` and `force` inputs are gone"):
        assert token in upstream, token
    baseline = _paragraph(section, "**Baseline:**")
    for token in ("stops with `no-baseline` (exit `3`) in every mode", "`@Ferris TS`", "`@Ferris CS`",
                  "a changed document is graded HIGH", "`source-unreadable` (exit `3`)", "`doc_fetch_failed`",
                  "`doc_not_hashed`", "`helper-missing` (exit `3`)",
                  "a compose-mode stack, a stack built from your project's code or a docs-only skill re-reads no source and never "
                  "stops for this, except a stack with a version 1 provenance map, which is still audited as before",
                  "follows the same rule, unless its provenance map is version 1: with no recorded hash of the lines it cites it "
                  "stops with `no-baseline`", "with no line that could be compared it stops with `source-unreadable`",
                  "`citations_not_compared`",
                  "The `degraded` input and the `severity_rules_path` setting are gone"):
        assert token in baseline, token
    labels = _paragraph(section, "**Provenance labels:**")
    for token in ("follow the tool that read it", "T1 to T1-low", "**Provenance label differences (not drift)**",
                  "not counted in Total Drift Items"):
        assert token in labels, token
    stack = _paragraph(section, "**Stack skill support:**")
    for token in ("records a hash of each cited line, and of each cited file inside the project (never their text)",
                  "is MEDIUM drift", "is listed but not graded",
                  "(`CLEAN, 1 of 10 citations reads differently, 1 of 4 cited files has changed since the build`)",
                  "such as `default`, a label, or a name with an operator in it, is compared by its line alone and is never MEDIUM "
                  "while its file exists",
                  "A record whose file is gone is listed as not compared when that file lay in a folder that package managers fill, "
                  "such as `.venv` or `node_modules`",
                  "A stack built before SKF recorded these hashes stops with `no-baseline` (exit `3`)",
                  "A stack with a version 1 provenance map is still audited as before, its exports as one list, since that map names no "
                  "library: build it again with `@Ferris SS` to have its cited lines compared",
                  "signatures, new exports or the files that show how two libraries work together (`co_import_files`)"):
        assert token in stack, token
    report = _read(SRC / "skf-audit-skill" / "references" / "report.md")
    assert "The skill matches the source at `{audit_ref}`" in report
    context = " ".join(_read(SRC / "skf-audit-skill" / "scripts" / "build-result-context.py").split())
    assert "`audit_ref` is `baseline_ref` when the audit stayed on the baseline, `upstream_ref` when the operator " \
           "chose `[C]`" in context
    output = _paragraph(section, "**Output:**")
    assert "`@Ferris US <name> --target-ref <upstream_ref>`" in output and "whatever the drift score" in output
    assert "CLEAN means the skill matches the source at the ref the audit read: the ref it was built from, or the " \
           "newer ref `[C]` audits" in output
    assert "For a code-mode stack it means only that no cited export went missing and no library moved to another major version, among those that could be compared" in output
    assert "the source it was built from;" not in output
    assert "ready to export" not in output
    [row] = [line for line in _read(WORKFLOWS).splitlines() if line.startswith("| AS | `SKF_AUDIT_RESULT_JSON`")]
    for field in ("drift_score", "next_workflow", "upstream_moved", "upstream_ref"):
        assert field in schema["properties"] and f"`{field}`" in row, field
    assert "`update-skill` whenever upstream moved" in row and "`--target-ref`" in row


def test_test_skill_documents_its_flags_and_where_automators_read_the_exit_code():
    """#593, #594: the flags and the skill-name halt are the contract's, and the exit code is read from the line."""
    contract = _read(TEST_SKILL / "references" / "invocation-contract.md")
    for token in ("`--no-health-check` (skip the health check that ends the run)",
                  "`--discovery-catalog=all` (widen the discovery catalog to the skills in "
                  "`{project-root}/.claude/skills/` and `{project-root}/_bmad/agents/`)",
                  "a headless run without it halts `input-missing`",
                  "A skill run cannot set the process exit status of the agent that runs it",
                  "the result envelope is the run's last line",
                  "`.skf-test-report-{skill_name}-{run_id}.md` until report.md §4c's checks pass",
                  "`skf-test-skill-result-{YYYYMMDD-HHmmss}.json` (UTC; it picks the name, `-2`, `-3` appended"):
        assert token in contract, token
    section = _section("Test Skill (TS)")
    flags = _slice(section, "**Flags:**", "**Skill name:**")
    for flag in ("--no-health-check", "--discovery-catalog=all"):
        assert f"- `{flag}` " in flags, flag
    assert "halts `input-missing`" in _paragraph(section, "**Skill name:**")
    exits = _paragraph(section, "**Verdicts and exit codes")
    for token in ("A skill run cannot set the exit status of the agent that runs it",
                  "read `exit_code` from the run's own `SKF_TEST_RESULT_JSON` line",
                  "is the run's last line",
                  "A run that printed no such line has no result to read, whatever `claude -p` exits with: it was "
                  "cut off, or could not write its result, and `skf-test-skill-result-latest.json` may then hold an "
                  "earlier run's verdict"):
        assert token in exits, token
    assert "then exits `2`" not in exits and "or from `skf-test-skill-result-latest.json`" not in exits
    architecture = _read(ARCHITECTURE)
    tree = _slice(architecture, "## Workspace Artifacts", "### Pipeline Result Contracts")
    [report] = [line for line in tree.splitlines() if "├── test-report-{skill-name}-{run_id}.md" in line]
    assert "as .skf-test-report-{skill-name}-{run_id}.md, renamed once its checks pass" in report
    contracts = _paragraph(architecture, "Pipeline-facing workflows")
    assert "`skf-test-skill-result-{YYYYMMDD-HHmmss}.json` (UTC, with `-2` appended" in contracts
    assert "skf-test-skill-result-{run_id}.json" not in architecture


def test_verify_stack_output_says_when_the_latest_copy_is_written():
    """#587: the -latest copy is published only once the finished report passes its check, the delta baseline too."""
    helper = " ".join(_read(SRC / "skf-verify-stack" / "scripts" / "skf-previous-report.py").split())
    assert "which passes the feasibility-report check report.md §1 runs before it publishes a report" in helper
    section = _section("Verify Stack (VS)")
    for token in ("writes the `-latest.md` copy only once the finished report passes its check",
                  "a halted run leaves the previous `-latest` in place",
                  "the newest earlier report that finished and passed that check"):
        assert token in section, token


def test_refine_architecture_documents_the_promotion_and_its_exit_codes():
    """#599, #600: the draft promoted on [C], the RA markers, the dismissed record, and the exit-3 and -4 causes."""
    reasons = _schema("skf-refine-architecture-result-envelope.v1.json")["properties"]["halt_reason"]["enum"]
    for reason in ("resolution-failure", "preservation-failed", "recovery-failed"):
        assert reason in reasons, reason
    preservation = _read(RA_REFS.parent / "scripts" / "skf-check-preservation.py")
    assert "<!-- RA:BEGIN" in preservation and "<!-- RA:END -->" in preservation
    section = _ra_section()
    assert "`[R]` walks through each refinement with its evidence, before you approve with `[C]`" in section
    output = _paragraph(section, "**Output:**")
    for token in ("only when you approve the review with `[C]`",
                  "`refined-architecture-<project>-<YYYYMMDD-HHmmss>.md`", "`<!-- RA:BEGIN ... -->`",
                  "`<!-- RA:END -->`", "text you moved outside the markers stays", "`.ra-dismissed-<project>.json`",
                  "`out_of_scope_skills`", "does not repeat the summary's count table",
                  "a headless run reports the counts in its result line"):
        assert token in output, token
    [line] = [line for line in _read(WORKFLOWS).splitlines()
              if line.startswith("- **`/skf-refine-architecture` (RA)**")]
    for token in ("`scripts/skf-check-preservation.py` cannot start",
                  "lack one of their six tables or break a tier rule (phase `init:rules`)", "phase `init:inventory`",
                  "phase `init:feasibility-validator`", "phase `gap-analysis:comention`", "`preservation-failed`",
                  "a record of the draft's build or promotion is missing",
                  "skills/skf-refine-architecture/references/exit-codes.md"):
        assert token in line, token
    for gone in ("`## Refinement Summary`", "SKILL.md) §"):
        assert gone not in line, gone


def test_refine_architecture_documents_the_resume_of_a_stopped_review():
    """#1178: an interactive run offers to resume a review that stopped before [C] or [X], on the same unchanged
    document, with that run's settings; headless never does, and another run in between ends the review."""
    init = _read(RA_REFS / "init.md")
    resume = _slice(init, "### 1a. Resume a Stopped Review", "### 1b.")
    for token in ("a headless run skips this section and always starts a new run",
                  "[R] Resume the review of the draft from {stopped_timestamp} | [N] Start a new run",
                  "its `architecture_doc` names the same file as `{architecture_doc}`",
                  "equals the block's `architecture_doc_hash`",
                  "its scope, its [VS] report, its output folder and its refinement rules, so the report you chose",
                  "Once §3c replaces the state file, that review can no longer be resumed."):
        assert token in resume, token
    assert "run §6's `apply` on the kept `{planFile}`" in _read(RA_REFS / "compile.md")
    section = _ra_section()
    stopped = _paragraph(section, "**A stopped review:**")
    for token in ("before you approve with `[C]` or cancel with `[X]`", "RA keeps the draft and its plan",
                  "as it does when `[C]` cannot write the refined document.",
                  "The next interactive RA run on the same architecture document, unchanged since that run read it, "
                  "offers `[R]` to resume that review",
                  "rebuilds the draft from the kept plan", "without reading the skills again",
                  "`[N]` to start a new run",
                  "`[R]` keeps that run's scope, Verify Stack report, output folder and refinement rules.",
                  "If you edited the document since, RA says so and starts a new run.",
                  "A headless run always starts a new run.",
                  "Any other RA run in between, on another document or headless, starts over too, and once it has "
                  "checked its inputs and found the skills, the stopped review can no longer be resumed."):
        assert token in stopped, token
    assert section.index("**Output:**") < section.index("**A stopped review:**")


def test_rename_docs_name_the_run_lock_and_the_interrupted_rename():
    """#588: the RS line names the run lock and its remedy; Safety names the recovery and the official flag."""
    contract = _read(SRC / "skf-rename-skill" / "references" / "invocation-contract.md")
    for token in ("`{forge_data_folder}/.skf-rename-{old_name}.lock`", "60 minutes after it was taken or renewed",
                  "`--acknowledge-official`", "A supplied name answers its question in either mode"):
        assert token in contract, token
    select = _read(SRC / "skf-rename-skill" / "references" / "select.md")
    assert "interrupted_after_rekey" in select and "guarded-delete" in select
    lock = _read(SRC / "bmod-skf" / "scripts" / "skf-run-lock.py")
    assert "if no run is active, delete {path}" in lock and "or wait until {stale_at}" in lock
    assert "step 2 §1 (this run's lock went stale while it waited at a step 1 gate) → `halted-for-concurrent-run`" \
        in _read(SRC / "skf-rename-skill" / "references" / "exit-codes.md")
    [line] = [line for line in _read(WORKFLOWS).splitlines() if line.startswith("- **`/skf-rename-skill` (RS)**")]
    for token in ("`halted-for-concurrent-run` while another rename of the same skill holds its run lock",
                  "or when this run's own lock went stale while it waited at a prompt",
                  "When this run's own lock went stale at a prompt, nothing was changed: run the rename again.",
                  "`.skf-rename-<name>.lock` in `forge_data_folder`", "60 minutes after it was taken or renewed",
                  "delete the lock file the message names, or wait until the time it gives",
                  "skills/skf-rename-skill/references/invocation-contract.md) § \"Result Contract (Headless)\""):
        assert token in line, token
    assert "skills/skf-rename-skill/SKILL.md" not in line
    safety = _paragraph(_section("Rename Skill (RS)"), "**Safety:**")
    for token in ("stops with `source-authority-blocked` unless you pass `--acknowledge-official`",
                  "Names given with the invocation", "ask only for a name that is missing or invalid",
                  "`name-collision` (exit `5`)", "lists the old folders left on disk",
                  "`skf-skill-inventory.py guarded-delete`", "`@Ferris EX` rebuilds the context files",
                  "Rename does not rename a copy `npx skills add` installed in the skill folder of one of your "
                  "configured IDEs, such as",
                  "the report names each one it finds with its reinstall step, and the run's warnings, in the "
                  "envelope and the result file, carry `installed-copy-not-renamed` for each.",
                  "No check runs when `snippet_skill_root_override` is set."):
        assert token in safety, token
    # The warning the docs name is the one step 2 records.
    assert '--warning "installed-copy-not-renamed: {path}"' in _read(
        SRC / "skf-rename-skill" / "references" / "execute.md")


def test_export_docs_name_the_context_file_flag_and_the_snippet_root():
    """#594, #600: --context-file and the snippet-root rules are the invocation contract's."""
    contract = _read(SRC / "skf-export-skill" / "references" / "invocation-contract.md")
    for token in ("`--context-file <file>`", "any other value halts with exit code 3, `resolution-failure`",
                  "headless: [I], the IDE skill folder", "when only that folder holds the skills"):
        assert token in contract, token
    section = _section("Export Skill (EX)")
    [flag] = [line for line in section.splitlines() if line.startswith("- `--context-file <file>`")]
    assert "`CLAUDE.md`, `AGENTS.md` or `.cursorrules`" in flag and "exit `3` (`resolution-failure`)" in flag
    good = _paragraph(section, "**Good to know:**")
    for token in ("`load-skill.snippet-root-layout`",
                  "keeps the earlier root for that run when only that folder holds the skills",
                  "`snippet_skill_root_override = \"skills/\"` under `[modules.skf]`", "before its first prompt"):
        assert token in good, token


def test_settings_list_names_only_settings_that_take_effect():
    """#596: each setting the list names is a key of that workflow's customize.toml, and a removed one says so."""
    settings = _slice(_read(WORKFLOWS), "Useful settings in specific workflows:", "\n---\n")
    for skill, keys in SETTINGS_TAKING_EFFECT.items():
        bundled = _settings(skill)
        for key in keys:
            assert key in bundled and re.search(rf"`{key}[` ]", settings), (skill, key)
    for skill, keys in SETTINGS_REMOVED.items():
        bundled = _settings(skill)
        for key in keys:
            assert key not in bundled, (skill, key)
    assert "`default_mode`" not in _read(WORKFLOWS)
    for token in ("`scoring_rules_path` and `output_formats_path` are gone",
                  "Verify Stack's report always lands in `forge_data_folder`",
                  "any non-empty value blocks a headless purge (exit `6`, `headless-purge-forbidden`)",
                  'An override file that fails to parse, the team one or your personal one, stops the '
                  'customization script: the run warns as above and ignores both override files, which leaves '
                  'the guard off, so write the value quoted, such as `"true"`.',
                  "Write it under the file's `[workflow]` line (add one if the file has none): "
                  '`forbid_purge_in_headless = "true"`.',
                  "`--acknowledge-official`", "the TOML boolean `true`", "the six house-style tables"):
        assert token in settings, token
    rules = _headings(RA_REFS / "refinement-rules.md")
    for table in RA_RULES_TABLES:
        assert table in rules and table in settings, table


# --------------------------------------------------------------------------
# Customizing a workflow and chaining codes: the resolver warning, the `!`
# facts drop, the on_complete call forms and the chain's first input
# --------------------------------------------------------------------------

DEFAULT_FACT = "file:{project-root}/**/project-context.md"
RESOLVER_WARNING = "`[activation/warn] customization_resolver_unavailable: <reason>`"
# The workflows whose on_complete is not called with --result-path, and what their customize.toml says instead.
HOOK_FORMS = {
    "skf-campaign": "<on_complete> --report-path=",
    "skf-init-forge": "An instruction the agent carries out",
    "skf-verify-stack": "Instruction executed at the end of step 6, before the health check",
}
# #1109: the sentence the docs add, that the shell meaning departs from BMad core's.
# As in every customize.toml comment on the setting (test-skf-customize-surface.py).
DOCS_HOOK_SECRET = ("Never write a secret in this value: the agent reads it and may show its start. Keep the secret in "
                    "an environment variable or in a script the hook calls.")
DOCS_HOOK_CONTRAST = ("Unlike BMad core, where `on_complete` is an instruction, these workflows hand the value to the "
                      'shell, so an instruction such as "run Test Skill" fails.')
CHAIN_HALT = "`<CODE> needs <input> before the pipeline can start: give it as <CODE>[<input>]`"
CHAIN_HALT_EXAMPLE = "`QS needs a target before the pipeline can start: give it as QS[<target>]`"


def _workflow_skills() -> list[str]:
    """Every workflow skill folder under src/, Ferris (an agent) left out."""
    return sorted(p.parent.name for p in SRC.glob("skf-*/SKILL.md") if p.parent.name != "skf-forger")


def _comment_above(text: str, key: str) -> str:
    """The `#` comment block above `key = ` in a TOML file, as one line of words."""
    lines = text.splitlines()
    [i] = [n for n, line in enumerate(lines) if line.startswith(f"{key} = ")]
    j = i - 1
    while j >= 0 and not lines[j].strip():
        j -= 1
    words = []
    while j >= 0 and lines[j].startswith("#"):
        words.append(lines[j].lstrip("#").strip())
        j -= 1
    return " ".join(word for word in reversed(words) if word)


def test_customizing_section_and_chain_docs_follow_the_activation():
    """#595, #596, #594: the resolver warning, the `!` facts drop, the hook call and a chain's first input.

    The resolver blocks and the customize.toml facts are pinned where they live; this checks the docs, the two
    exceptions they name (Campaign's decision log, interactive Export) and that each on_complete comment names
    the call the docs give. Ferris's chain ask is documented with the example and halt reason its stage-6c
    package fixes.
    """
    assert "in the decision log" in _read(SRC / "skf-campaign" / "SKILL.md")
    assert "an interactive run only prints it" in _read(SRC / "skf-export-skill" / "SKILL.md")
    doc = _read(WORKFLOWS)
    customizing = _slice(doc, "## Customizing a Workflow", "Settings every workflow has:")
    # The resolver reads the `[workflow]` table only, the first table of every bundled file.
    opening = _paragraph(customizing, "Every workflow ships a `customize.toml`")
    assert ("Start the file with a `[workflow]` line, as the bundled file does: the workflow ignores a setting above "
            "it without a warning of its own, while from BMAD 7.3.0 `bmad setup` lists it under "
            "`custom_incompatible`.") in opening
    for skill in _workflow_skills():
        tables = re.findall(r"^\[[^\]]+\]", _read(SRC / skill / "customize.toml"), flags=re.M)
        assert tables[:1] == ["[workflow]"], skill
    resolver = _paragraph(customizing, "These overrides are read by BMAD's customization script")
    for token in ("Every workflow, and Ferris, runs that script through `uv` when it starts", RESOLVER_WARNING,
                  "uses the bundled defaults, ignoring `_bmad/custom/`",
                  "adds a warning naming `customization_resolver_unavailable` and its reason to the run's warnings",
                  "Campaign logs it in its decision log", "an interactive Export Skill run only prints it",
                  # Without `bmad setup skf` a workflow stops at its config check; the warning needs SKF's scripts.
                  "Where `bmad setup skf` has not run, a workflow stops at its config check before it reads any "
                  "override",
                  "If BMAD's `_bmad/scripts/resolve_customization.py` alone is missing, SKF's helper stops with "
                  "`not found` and names `bmad setup skf`",
                  "Either way the run uses the bundled defaults",
                  "`customization_resolver_unavailable: not found`",
                  # #965: a missing SKF helper names itself, so it never reads as a missing core resolver.
                  "`customization_resolver_unavailable: SKF helper skf-resolve-customization.py not found`",
                  "ask the bmad skill to run `bmad setup skf`",
                  # #1117: these two resolve every helper at activation and stop there instead of warning.
                  "Setup Forge and Quick Skill never reach that warning: they look for that helper, with every "
                  "other helper their stage files declare, when they start, and stop there when one is missing, "
                  "naming each",
                  "Setup Forge at phase `on-activation:helper-missing`",
                  "Quick Skill with exit `3` and `details.cause` `helpers-missing`"):
        assert token in resolver, token
    forger = _paragraph(customizing, "Ferris reads `_bmad/custom/skf-forger.toml`")
    # Ferris resolves `--key agent`: his override opens with `[agent]`, not the `[workflow]` the opening names.
    assert ("under an `[agent]` line, as his bundled file does (he ignores a `[workflow]` table there, and from BMAD "
            "7.3.0 `bmad setup` lists it under `custom_incompatible`)") in forger
    tables = re.findall(r"^\[[^\]]+\]", _read(SRC / "skf-forger" / "customize.toml"), flags=re.M)
    assert tables[:1] == ["[agent]"], tables
    assert "--key agent" in _read(SRC / "skf-forger" / "SKILL.md")
    agent = tomllib.loads(_read(SRC / "skf-forger" / "customize.toml"))["agent"]
    arrays = sorted(key for key, value in agent.items() if isinstance(value, list))
    assert arrays == ["activation_steps_append", "activation_steps_prepend", "persistent_facts"], arrays
    for token in [f"`{key}`" for key in arrays] + ["`_bmad/custom/skf-forger.user.toml`",
                                                   "His own run keeps his name, title and the other agent roster values as "
                                                   "shipped, while BMAD's roster shows an `[agent]` name, title or "
                                                   "icon override.", "He has no `on_complete`.",
                                                   "the warning line opens his greeting"]:
        assert token in forger, token
    assert "on_complete" not in agent
    architecture = _read(ARCHITECTURE)
    [row] = [line for line in architecture.splitlines() if line.startswith("| `customize.toml`")]
    [loads] = [line for line in architecture.splitlines() if line.startswith("3. **Workflow loads**")]
    for text in (row, loads):
        for token in ("through `uv`", "`customization_resolver_unavailable`", "bundled settings",
                      "an interactive Export Skill run only prints it", "BMAD's customization script"):
            assert token in text, token
        assert "installed alone" not in text and "_bmad/skf/config.yaml" not in text
    assert "as Ferris does for his own settings when he starts" in loads

    settings = _slice(doc, "Settings every workflow has:", "Useful settings in specific workflows:")
    [facts] = [line for line in settings.splitlines() if line.startswith("- `persistent_facts`:")]
    for skill in ("skf-init-forge", "skf-drop-skill", "skf-campaign"):
        assert _settings(skill)["persistent_facts"] == [], skill
    helper = _kickoff()._resolve_customization()
    folders = [f"`{name}`" for name in helper.INSTALL_FOLDERS]
    repos = [f"`{name}`" for name in helper.REPO_ENTRIES]
    for token in ("Every workflow except Setup Forge, Drop Skill and Campaign loads every `project-context.md` in your "
                  "project by default, at any depth, except in the folders this entry lists below. In a team or "
                  "personal override, an entry that starts with `!` drops each "
                  "earlier entry it names and loads nothing itself. To turn that default off for one workflow, add "
                  f'`persistent_facts = ["!{DEFAULT_FACT}"]` under `[workflow]` in `_bmad/custom/<skill-name>.toml`. '
                  "Drop Skill and Campaign ship no default: Drop Skill never reads the project context, and each "
                  "Brief, Create and Test Skill run a campaign starts loads it on its own.",
                  # Into the list already there: a second persistent_facts line is a TOML duplicate key.
                  f'To load it in Drop Skill or Campaign anyway, add `"{DEFAULT_FACT}"` to the `persistent_facts` '
                  "list under `[workflow]` in `_bmad/custom/skf-drop-skill.toml` or `_bmad/custom/skf-campaign.toml` "
                  f'(`persistent_facts = ["{DEFAULT_FACT}"]` when the file has no such list).',
                  "SKF's customization helper applies each such entry and expands each glob before a workflow "
                  "reads the list", "a `**` never enters a hidden folder, a folder reached through a link, any "
                  f"folder named {', '.join(folders[:-1])} or {folders[-1]} (package managers write these, and "
                  "one you wrote yourself, such as `apps/vendor/`, is skipped too), another repository (a folder "
                  f"below the one the walk starts from that holds a {', '.join(repos[:-1])} or {repos[-1]}: a clone "
                  "or a submodule) or a Python environment (a folder below the one the walk starts from that holds a "
                  f"`{helper.VENV_FILE}` or a `{helper.CONDA_FOLDER}` folder)",
                  # The helper's own rule: an entry can name a folder outside the project.
                  "The walk starts from the folder before the entry's first wildcard, your project root for the "
                  "default entry, and that folder is read whatever it holds.",
                  "never loads a file under `_bmad-output/.skf-run/`",
                  "To load a file from one of the other folders, spell the folder's name out in an entry of your own",
                  "Any other folder is read, a git work tree with no `.git` in it (its git folder lies elsewhere) "
                  "included, so a `project-context.md` from a dependency kept in one is loaded like "
                  "your own files. To load only files you name, turn the default off with the `!` entry and add a "
                  f'`file:` entry for each after it, such as `persistent_facts = ["!{DEFAULT_FACT}", '
                  '"file:{project-root}/project-context.md"]`.',
                  # The helper exits before its facts pass whenever BMAD core's resolver cannot run.
                  "When the customization script cannot run, the workflow reads the bundled list as written and "
                  "loads each file its glob matches itself, skipping the same folders.",
                  "Campaign's kickoff loader runs the same code"):
        assert token in facts, token
    assert "Brief, Create, Update and Rename Skill" not in facts

    skills = _workflow_skills()
    assert len(skills) == 15, skills
    for skill in skills:
        hook = _comment_above(_read(SRC / skill / "customize.toml"), "on_complete")
        assert hook, skill
        if skill in HOOK_FORMS:
            assert HOOK_FORMS[skill] in hook and "--result-path=" not in hook, skill
        else:
            assert "--result-path=" in hook, skill
    quick = _comment_above(_read(QUICK / "customize.toml"), "on_complete")
    assert '<on_complete> --result-path="<skill package>/quick-skill-result-latest.json"' in quick
    assert "skipped when the emitter wrote no result file, or not that -latest copy" in quick
    assert "skipped when the emitter wrote no result file" in _comment_above(
        _read(SRC / "skf-rename-skill" / "customize.toml"), "on_complete")
    [on_complete] = [line for line in settings.splitlines() if line.startswith("- `on_complete`:")]
    for token in ("`on_complete`: a shell command to run after", DOCS_HOOK_CONTRAST,
                  "Write it as one string: BMad core's list form is not read as a command here.",
                  "Every workflow except Campaign, Verify Stack and Setup Forge (Quick Skill and Stack Skill "
                  "included) calls it from your project root with",
                  "`--result-path=<result file>`", "the hook is skipped when the emitter wrote no result file",
                  "`--result-path=<skill package>/quick-skill-result-latest.json`",
                  "the skill package is that file's folder", "or did not write that `-latest` copy",
                  "Analyze Source, Create Skill, Stack Skill and Update Skill pass their `-latest` copy too "
                  "(`<forge_data_folder>/analyze-source-result-latest.json`, "
                  "`<version folder>/create-skill-result-latest.json`, "
                  "`<version folder>/create-stack-skill-result-latest.json` and "
                  "`<version folder>/update-skill-result-latest.json`), and skip the hook, with a line that says so, "
                  "when the run did not write it.",
                  "Campaign runs it from your project root too, with `--report-path=<report>` when it wrote its report",
                  "Setup Forge and Verify Stack carry it out as an instruction once they finish (Verify Stack at the "
                  "end of step 6, once its run folder is deleted, before the health check).",
                  "A failing command never fails the workflow, and the line that reports it gives the exit code and "
                  "nothing the command printed, since an error can repeat the command: run it by hand to see why it "
                  "failed.", DOCS_HOOK_SECRET):
        assert token in on_complete, token
    assert "no argument" not in on_complete
    # It read as leave to keep a token there.
    assert "a URL or token you keep" not in on_complete

    aliases = _paragraph(_read(AGENTS), "Ferris can run several workflows in one command.")
    for token in ("such as `QS[cocoindex] TS EX`", "every step runs in headless mode",
                  "When the first code has no target and its input is not among the arguments",
                  "runs the chain as `QS[<input>] TS EX`", "stops before any workflow runs", CHAIN_HALT,
                  CHAIN_HALT_EXAMPLE, "SF and SS need no input"):
        assert token in aliases, token
    assert "such as `QS TS EX`" not in aliases
    chain = _paragraph(_slice(doc, "### Pipeline Aliases", "### How It Works"), "An alias given without its argument")
    for token in ("A chain of codes does the same", "runs the chain as `QS[<input>] TS EX`", CHAIN_HALT,
                  CHAIN_HALT_EXAMPLE, "SF and SS need no input"):
        assert token in chain, token
    syntax = _slice(doc, "### Syntax", "### Pipeline Aliases")
    codes = re.findall(r"^\| `@Ferris ([A-Z]{2})(\[[^\]]+\])?", syntax, re.M)
    assert codes and all(bracket for _, bracket in codes), codes
    [arrows] = [line for line in _slice(doc, "### How It Works", "### Examples").splitlines()
                if line.startswith("- Codes can be separated by spaces or by arrows")]
    assert "`AN[https://github.com/honojs/hono] -> CS -> TS -> EX`" in arrows
    chained = _paragraph(architecture, "**Chained runs**")
    for token in ("(for example `QS[cocoindex] TS EX`)", "Ferris asks for it before the chain starts",
                  "a headless run halts before any workflow runs"):
        assert token in chained, token
    assert "`BS CS TS EX`" not in chained and "Only the first workflow's input" not in chained


PARSE_PIPELINE = SRC / "skf-forger" / "scripts" / "parse-pipeline.py"
CONTRACTS = SRC / "bmod-skf" / "scripts" / "shared" / "references" / "pipeline-contracts.md"
CHAIN_TOKEN_RE = re.compile(r"^[A-Z]{2}(?:\[[^\]]*\])?$")


def _doc_chains(text: str) -> list[str]:
    """The chains of codes `text` shows in code spans, without `@Ferris ` and arrows."""
    chains = []
    for span in re.findall(r"`([^`]+)`", text):
        tokens = span.removeprefix("@Ferris ").replace("->", " ").split()
        if len(tokens) > 1 and all(CHAIN_TOKEN_RE.match(token) for token in tokens):
            chains.append(" ".join(tokens))
    return chains


def test_chain_docs_agree_with_the_parser():
    """#594: each chain the pipeline docs show runs as parse-pipeline.py parses it, and each first-input rule they
    state is the parser's: the ask and its halt reason, input only in brackets, SF passed over, BS through forge, RS
    and DS on their own, a taken bracket named, and a CS that never halts before it starts.
    """
    parser = _script(PARSE_PIPELINE)
    parse = parser.parse_pipeline
    doc = _read(WORKFLOWS)

    # Every example in a command table, or among the How It Works bullets, runs as given.
    for start, end in (("### Syntax", "### Pipeline Aliases"), ("### Examples", "## Headless Mode")):
        rows = re.findall(r"^\| `@Ferris ([^`]+)`", _slice(doc, start, end), re.M)
        assert rows, start
        for raw in rows:
            out = parse(raw)
            assert out["valid"] and out["first_input"] is None, (raw, out["unexpected_args"], out["first_input"])
    how = _slice(doc, "### How It Works", "### Examples")
    assert _doc_chains(how), how
    syntax = re.search(r"## Syntax\n.*?```\n(.*?)```", _read(CONTRACTS), re.S).group(1)
    examples = [line.split("  #")[0].strip() for line in syntax.splitlines() if line.strip()]
    assert len(examples) == 4 and all("  #" in line for line in syntax.splitlines() if line.strip()), syntax
    for raw in _doc_chains(how) + examples:
        out = parse(raw)
        assert out["valid"] and out["first_input"] is None, (raw, out["first_input"])

    # The chains the three paragraphs show: asked for an input, stopped on a taken bracket, or runnable as given.
    chain = _paragraph(_slice(doc, "### Pipeline Aliases", "### How It Works"), "An alias given without its argument")
    aliases = _paragraph(_read(AGENTS), "Ferris can run several workflows in one command.")
    chained = _paragraph(_read(ARCHITECTURE), "**Chained runs**")
    asked = {"QS TS EX": "QS[<target>] TS EX", "SF QS TS EX": "SF QS[<target>] TS EX",
             "BS CS TS EX": parser.FORGE_FORM}
    shown = set()
    for text in (chain, aliases, chained):
        for raw in _doc_chains(text):
            shown.add(raw)
            out = parse(raw)
            first = out["first_input"]
            assert out["valid"], raw
            if raw in asked:
                assert first["form"] == asked[raw] and first["halt_reason"], (raw, first)
            elif raw == "TS[min:80] EX":
                assert first["form"] is None and "its bracket already holds min:80" in first["halt_reason"], first
            else:
                assert first is None, (raw, first)
    assert {"QS TS EX", "SF QS TS EX", "BS CS TS EX", "TS[min:80] EX", "QS[cocoindex] TS EX"} <= shown, shown
    assert "`QS TS EX cognee`" in chain and parse("QS TS EX cognee")["unknown_codes"] == ["cognee"]

    # The rules they state, each decided by the parser.
    qs = parse("QS TS EX")["first_input"]
    assert f"`{qs['halt_reason']}`" == CHAIN_HALT_EXAMPLE
    assert parse("SS TS EX")["first_input"] is None
    targeted = parse("BS[https://github.com/x/y] CS TS EX")["first_input"]
    assert targeted["form"] == "forge https://github.com/x/y <skill-name>", targeted
    for raw in ("BS CS TS", "BS CS[cocoindex] TS EX", "BS[auto] CS TS EX", "RS[cocoindex] EX", "DS[cocoindex]",
                "QS[auto] TS EX", "AN[auto] CS TS EX", "AN[min:3] CS TS EX"):
        first = parse(raw)["first_input"]
        assert first["form"] is None and first["halt_reason"], (raw, first)
    assert parse("QS[min:80] TS EX")["first_input"]["form"] == "QS[<target>] TS EX"  # min:N ignored off AN and TS
    for raw in ("CS TS EX", "CS[min:80] TS EX"):
        cs = parse(raw)["first_input"]
        assert cs["form"] == "CS[<skill-name>] TS EX" and cs["halt_reason"] is None, (raw, cs)
    assert parse("CS[auto] TS EX")["first_input"] is None
    for raw in ("BS CS[min:5] TS EX", "BS CS TS EX[min:3]"):  # a min:N ignored off AN and TS keeps the forge ask
        assert parse(raw)["first_input"]["form"] == parser.FORGE_FORM, raw
    for text in (chain, aliases, chained):
        for token in ("SF", "asks for its skill name", "unless its bracket holds `auto`", "led by `CS` never halts",
                      "Create Skill", f"only as `{parser.FORGE_FORM}`", "the `forge` alias's codes", "`RS`", "`DS`",
                      "led by any other code but `CS` whose bracket already holds `auto`, or by AN or TS with a `min:N` in "
                      "its bracket"):
            assert token in text, token
    for text in (chain, aliases):
        for token in ("A chain of codes takes that input only in brackets", "Ferris looks past a leading SF",
                      "a chain that starts with SS runs as given", "with a halt reason that, for an input a bracket "
                      "gives, reads", "with at most a target in BS's bracket and no other bracket",
                      "A `min:N` on another code is ignored, so Ferris asks for that code's input"):
            assert token in text, token
    assert "so a chain that starts with either runs as given" not in chain
    assert "past a leading `SF`" in chained

    # An alias's missing argument halts; a target's form does not.
    assert parse("forge cognee")["missing_args"] == ["skill_name"] and parse("forge cognee cognee")["valid"]
    [halt] = [line for line in how.splitlines() if line.startswith("- **Safe halt on a missing input**")]
    for token in ("`forge cognee`, which gives a target but no skill name", "except a chain led by `CS`",
                  "`forge cognee cognee` starts Brief Skill"):
        assert token in halt, token
    assert "neither a URL nor a path), the pipeline halts" not in doc

    # The contract Ferris loads states the same limits.
    bracket = _slice(_read(CONTRACTS), "Only AN (a unit count) and TS (a test threshold) take `min:N`.", "\n")
    assert f"a chain led by BS gets its target and skill name only as `{parser.FORGE_FORM}`" in bracket
    assert "(CS, QS, US, etc.)" in bracket and set(parser.ON_THEIR_OWN) == {"RS", "DS"}


def test_docs_follow_the_tier_miss_the_audit_baseline_stop_and_the_drop_warnings():
    """#594, #599: a required-tier miss fails fast, an audit stops at its baseline only on doubt, a drop warns.

    Each docs line is checked against the contract it describes: setup's invocation contract, audit's init.md
    section 7 and exit-code table, and drop's `warnings` field rule.
    """
    contract = _read(SRC / "skf-init-forge" / "references" / "invocation-contract.md")
    for token in ("builds no ccc index that is due", "runs no registry hygiene, so it removes no QMD collection, "
                  "even under `--orphan-action=remove`"):
        assert token in contract, token
    doc = _read(WORKFLOWS)
    require = next(line for line in _section("Setup Forge (SF)").splitlines() if line.startswith("- `--require-tier="))
    for token in ("On a miss the workflow halts without running the health check. A miss also skips a due ccc index "
                  "build", "and the registry cleanup", "removes no QMD collection, even under `--orphan-action=remove`",
                  "Pipelines branch on the envelope's `status` field"):
        assert token in require, token

    init = _read(SRC / "skf-audit-skill" / "references" / "init.md")
    for token in ("When neither doubt below holds, go straight on",
                  "`{baseline_old}` (§3) is true: the provenance map is more than 90 days old",
                  "**[X]** HALTs with **exit 6**, `halt_reason: \"user-cancelled\"`", "holds the baseline only",
                  "If `{headless_mode}`, continue with [C]"):
        assert token in init, token
    [six] = [row for row in _read(SRC / "skf-audit-skill" / "references" / "headless-contract.md").splitlines()
             if row.startswith("| 6 ")]
    assert "baseline confirm gate `[X]`" in six
    baseline = _paragraph(_section("Audit Skill (AS)"), "**Baseline:**")
    for token in ("An interactive audit shows its baseline summary and analysis plan and goes straight on",
                  "below the tier the skill was compiled at", "the provenance map is more than 90 days old",
                  "`[C]` continues", "`[X]` stops the run with exit `6` (`user-cancelled`)",
                  "which then holds the baseline only", "A headless run continues"):
        assert token in baseline, token

    rule = _read(SRC / "skf-drop-skill" / "references" / "invocation-contract.md")
    [warnings] = [line for line in rule.splitlines() if line.startswith("- `warnings`:")]
    [line] = [line for line in doc.splitlines() if line.startswith("- **`/skf-drop-skill` (DS)**")]
    for name in ("context_rebuild_failed", "active_link_dangling", "delete_failed", "verification_failed",
                 "customization_resolver_unavailable"):
        assert f"`{name}: " in warnings and f"`{name}`" in line, name
    assert "A `success` drop can still carry `warnings` that name what needs a manual fix" in line
    assert line.index("`warnings`") < line.index("Exit codes in")


def test_drop_skill_says_a_failed_per_run_record_leaves_result_path_null():
    """The emitter nulls result_path when the per-run record could not be written and adds a
    result_file_write_failed warning: the guide's DS bullet and Drop Skill's contract both say so."""
    rule = ("a per-run record that could not be written leaves `result_path` null with a `result_file_write_failed` "
            "warning")
    [line] = [line for line in _read(WORKFLOWS).splitlines() if line.startswith("- **`/skf-drop-skill` (DS)**")]
    assert f"`result_path` (the per-run result file, `null` for a dry run or a halt; {rule})" in line
    contract = _read(SRC / "skf-drop-skill" / "references" / "invocation-contract.md")
    [field] = [entry for entry in contract.splitlines() if entry.startswith("- `result_path`:")]
    assert field.endswith(f"`null` for a dry run and a HALT, which write no result file. A{rule[1:]}.")


@pytest.mark.parametrize("code, prefix, field", [
    ("CS", "SKF_CREATE_SKILL_RESULT_JSON", "`summary.security_result`"),
    ("SS", "SKF_STACK_RESULT_JSON", "`security_result`"),
    ("US", "SKF_UPDATE_RESULT_JSON", "`skf_update.security_result`"),
])
def test_the_result_table_says_what_a_security_pass_shows(code, prefix, field):
    """As the QS paragraph does, each row says a `pass` is SKF's built-in checks finding nothing (#892)."""
    [row] = [line for line in _read(WORKFLOWS).splitlines() if line.startswith(f"| {code} | `{prefix}`")]
    meaning = ("`pass` when SKF's built-in security checks read every file of the package, less the image, "
               "font, audio and video files they count without reading, and found nothing")
    assert row.count(meaning) == 1, code
    # #1375: a pass can include a text file read only in part, which the scan's note names
    assert row.count(meaning + " (a text file whose bytes do not decode counts as read, though only in part, and "
                     "the scan's note names it)") == 1, code
    assert row.index(field) < row.index(meaning), code


def _first_run_sentences() -> tuple[str, str]:
    """Step 6 of the forger's activation, and its first-run sentences (#1170), which end at the two-code question."""
    greeting = _slice(_read(FORGER_SKILL), "6. **Greet, then dispatch or wait.**", "\n")
    return greeting, _slice(greeting, "When `derived.tier` is null (no forge tier yet: SF has set none and "
                                      "`preferences.yaml` has no `tier_override`) and the pick holds",
                            "When a request fits two codes")


def test_a_first_run_pick_asks_to_set_the_tier_first_and_a_headless_one_halts():
    """#1170: a first-run pick that needs the tier asks once whether to set it first; for an alias or a chain that is
    `SF <pick>`, and for one workflow SF on its own, then the pick as given; headless, it halts naming that."""
    greeting, first = _first_run_sentences()
    for token in ("AN, BS, CS, SS, TS, US or AS (every alias does, `deepwiki` too)", "does not start with SF",
                  "say in that greeting line that no forge tier is set yet",
                  "ask once whether to set it first or to run the pick as given, and dispatch the answer",
                  "For an alias or a chain, setting it first is `SF <pick>`, dispatched to Pipeline Mode: the pick "
                  "written as a chain parse-pipeline.py takes, with SF ahead of it",
                  "an alias keeps its arguments (`SF forge-auto <url>`) and each code its bracket "
                  "(`SF AS[cocoindex] US TS`)",
                  "When the invocation carries `--headless` or `-H`, ask nothing and HARD HALT, for an alias or a "
                  "chain: \"**No forge tier yet.** Run SF first, or start the chain as `SF <pick>`.\", with `SF <pick>` "
                  "in that chain form",
                  "both leave out `--headless` and `-H`",
                  "`/skf-forger forge-auto <url> --headless` halts naming `SF forge-auto <url>`"):
        assert token in first, token
    for absent in ("On a first run", "present the menu", "When `{headless_mode}` is true", "and no pick, HARD HALT",
                   "derived.is_first_run"):
        assert absent not in first, absent  # a `tier_override` with no SF run is a tier (lane review finding 9)
    assert greeting.index("dispatch the pick at once with its arguments.") < greeting.index(first)
    # A pick that needs no tier (QS, SF, KI, WS, ...) or one led by SF is dispatched at once, as before.
    condition = _slice(first, "the pick holds", "say in that greeting line")
    assert "QS" not in condition and "does not start with SF" in condition, condition
    # Each `SF <pick>` the sentences show is a chain the parser runs as given.
    parser = _script(PARSE_PIPELINE)
    shown = sorted(set(re.findall(r"`(SF [^`<]*(?:<url>)?)`", first)))
    assert shown == ["SF AS[cocoindex] US TS", "SF forge-auto <url>"], shown
    for chain in shown:
        out = parser.parse_pipeline(chain.replace("<url>", "https://github.com/cocoindex-io/cocoindex"))
        assert out["valid"] and out["first_input"] is None and out["codes"][0] == "SF", (chain, out)


def test_a_first_run_pick_of_one_workflow_runs_sf_then_the_pick_as_given():
    """#1170 review 2: a pick that names one workflow is not made a chain, which would run it headless, lose its
    flags and, for BS, not start: it runs SF on its own, then the pick as given; its headless halt names the pick."""
    _, first = _first_run_sentences()
    for token in ("For a pick that names one workflow (a menu code or number with its arguments and flags, such as "
                  "`TS cocoindex`, `BS` or `US cocoindex --from-test-report`, or a plain request, such as "
                  "`audit cocoindex`), it is SF on its own, then, once SF reports success, the pick as given, "
                  "dispatched as one workflow (Dispatch's single code), so it keeps its arguments, its flags and its "
                  "own questions",
                  "for one workflow: \"**No forge tier yet.** Run SF first, then `<pick>`.\", with the pick as given",
                  "`/skf-forger TS cocoindex --headless` naming `TS cocoindex`"):
        assert token in first, token
    for chain_form in ("SF TS", "SF BS", "SF US", "SF audit"):
        assert chain_form not in first, chain_form
    # Why: as a chain, BS cannot start, a flag other than --pin does not parse, and an argument needs a bracket.
    parse = _script(PARSE_PIPELINE).parse_pipeline
    bs = parse("SF BS")
    assert bs["valid"] and bs["first_input"] and bs["first_input"]["form"] is None, bs
    for typed in ("SF US[cocoindex] --from-test-report", "SF TS cocoindex", "SF audit cocoindex"):
        assert not parse(typed)["valid"], typed


def test_a_first_run_ts_with_its_own_tier_and_a_two_code_request_come_before_the_tier_question():
    """#1170 review 2: a TS pick with `--tier=` reads no forge-tier.yaml, so it gets no question; a request that fits
    two codes is settled first, and only the pick it settles (`forge-auto`, not `QS`) gets the tier question."""
    greeting, first = _first_run_sentences()
    condition = _slice(first, "the pick holds", "say in that greeting line")
    assert "is not a TS pick carrying `--tier=` (Test Skill then reads no forge-tier.yaml)" in condition, condition
    settled = ("A request that fits two codes is settled first, by the question or the halt the next sentence gives, "
               "and this rule then applies to the pick that question settles: `forge-auto` gets the tier question, "
               "`QS` none.")
    assert first.endswith(settled + " "), first[-300:]
    assert greeting.index(first) + len(first) == greeting.index("When a request fits two codes (a bare repository "
                                                                "URL fits `QS` and `forge-auto`)")


def test_a_first_run_pick_and_maintain_read_the_forge_state_the_docs_say():
    """#1170: `SF` goes before an alias, the brief and audit warnings read disk, `maintain` passes over TS and EX of
    a current skill, and the user docs give the first-run question as step 6 does."""
    mode = _read(SRC / "skf-forger" / "references" / "pipeline-mode.md")
    special = mode.split("## Special behaviors", 1)[1]
    [bullet] = [line for line in special.splitlines() if line.startswith("- **`SF` before an alias:**")]
    for token in ("`SF forge-auto <repo-or-doc-url>`", "`SF maintain <skill>`", "`SF deepwiki <url>`",
                  "keeps the alias and its threshold", "the arguments after the alias go to the workflow after SF"):
        assert token in bullet, token
    validate = _slice(mode, "2. **Validate the sequence**", "3. **")
    assert "The brief and audit checks read the skill's brief and the audit of its active version on disk" in validate
    record = _slice(mode, "   - d. **Record the step**", "   - e. **")
    for token in ('--forge-data-folder "{forge_data_folder}" --skills-output-folder "{skills_output_folder}" '
                  '--sidecar "{sidecar_path}" --envelope',
                  "after AS, also with the forge data folder, the skills folder, the sidecar and the skill AS "
                  "audited: its bracket, else the journal's skill",
                  "`skip` passes over the workflows the gate names and records each `skipped`",
                  "over TS and EX too where they come right after it when the skill is current",
                  "neither `forge-tier.yaml` nor `preferences.yaml` has changed since that test",
                  "a step whose bracket names another skill is never passed over",
                  "the steps a gate `skipped`",
                  "report the gate's `message` and the codes of the steps `skipped`; when `skipped` is empty, "
                  "the next step works on another skill, so report instead that the gate passed over no step"):
        assert token in record, token

    contracts = _read(CONTRACTS)
    setup = _paragraph(_slice(contracts, "## Syntax", "## Pipeline Rules"), "**Setup first:**")
    for token in ("`SF forge-auto <repo-or-doc-url>`", "keeps its threshold", "the workflow after SF",
                  "`SF deepwiki <url>`", "`SF onboard` stops as `onboard` does"):
        assert token in setup, token
    [flow] = [row for row in contracts.splitlines() if row.startswith("| AS | US |")]
    [breaker] = [row for row in _slice(contracts, "## Circuit Breakers", "### Bracket Syntax").splitlines()
                 if row.startswith("| AS |")]
    for row in (flow, breaker):
        for token in ("the skill is current", "`forge-tier.yaml` has not changed since", "nor `preferences.yaml`",
                      "where they come right after US"):
            assert token in row, (token, row)
    assert "`US TS EX`, with the reason `current`" in flow
    assert "and no step whose bracket names another skill" in flow
    anti = _slice(contracts, "## Anti-Patterns", "| TS after EX |")
    assert "unless the skill's active version has an audit on disk" in anti
    assert "unless the skill's `skill-brief.yaml` is on disk" in anti

    doc = _read(WORKFLOWS)
    how = _slice(doc, "### How It Works", "### Examples")
    [maintain] = [line for line in how.splitlines() if line.startswith("- **`maintain` skips")]
    for token in ("the skill is already current", "your forge tier has not changed since that test",
                  "Test Skill and Export Skill are skipped too", "`@Ferris TS <name>`"):
        assert token in maintain, token
    [warnings] = [line for line in how.splitlines() if line.startswith("- **Anti-pattern warnings**")]
    assert "The brief and audit warnings read disk" in warnings
    for chain in ("CS[cocoindex] TS EX", "US[cocoindex] TS EX"):
        assert f"`{chain}`" in warnings
    [first_run] = [line for line in how.splitlines() if line.startswith("- **First run**")]
    for token in ("AN, BS, CS, SS, TS, US or AS", "gets one question first: set the tier first, or run the pick as given",
                  "For an alias or a chain, setting the tier first runs `SF <pick>`, the pick as one chain with SF "
                  "ahead of it", "`SF forge-auto <repo-url>`", "`SF AS[cocoindex] US TS`",
                  "For a pick that names one workflow, such as `TS cocoindex`, `BS`, `US cocoindex --from-test-report` "
                  "or `audit cocoindex`, it runs SF, then the pick as given, with its arguments, its flags and its own "
                  "questions", "A `TS` pick with `--tier=` sets its own tier and runs at once",
                  "A bare repository URL first asks whether you mean QS or forge-auto, and only forge-auto then gets "
                  "the tier question",
                  "A headless start asks nothing and stops with \"No forge tier yet. Run SF first, or start the "
                  "chain as `SF <pick>`.\" for an alias or a chain, or with \"No forge tier yet. Run SF first, then "
                  "`<pick>`.\" for one workflow"):
        assert token in first_run, token
    agents = _paragraph(_read(AGENTS), "On your first run")
    assert ("gets one question first: set the tier with SF before it runs (an alias or a chain becomes one chain, "
            "such as `SF forge-auto <repo-url>`, while a pick that names one workflow, such as `TS cocoindex`, runs as "
            "given once SF is done), or run it as given now, and a headless start stops with \"No forge tier yet\" "
            "instead, naming what to run first.") in agents
    assert "`@Ferris TS cocoindex`" in agents and "**" not in agents.split("A pick you start him with", 1)[1].split(
        "If your project", 1)[0]
    # No doc writes a pick that names one workflow as a chain led by SF.
    for text in (first_run, agents):
        for chain_form in ("`SF TS[cocoindex]`", "`SF AS[cocoindex]`", "`SF TS cocoindex`"):
            assert chain_form not in text, chain_form


# --------------------------------------------------------------------------
# The 13.0.0 contract follows the helper CLI
# --------------------------------------------------------------------------


def test_stability_covers_every_migrate_status_and_key_bmad_migrate_reads():
    """STABILITY.md covers each status `migrate --json` can print and each key migration-1.toml reads, and says why
    their names hold across 13.x now that `bmad migrate skf` runs the helper at the installed record's version."""
    contract = _read(STABILITY)
    [bullet] = [line for line in contract.splitlines() if line.startswith("- **`migrate --json` output**")]
    # A run the user declines prints no JSON (--json never asks), so `cancelled` is never a --json status.
    statuses = set(re.findall(r"finish\('([a-z-]+)'", _read(MIGRATE_COMMAND))) - {"cancelled"}
    assert {"leftovers", "config-error", "migrated", "refused"} <= statuses, statuses
    for status in sorted(statuses):
        assert f"`{status}`" in bullet, status
    guide = tomllib.loads(_read(MIGRATION_1))["migration"]["guide"]
    plan_keys = re.search(r"to read the same plan as one object \(([^)]*)\)", guide)
    assert plan_keys, "migration-1.toml's guide lists the plan keys it reads"
    keys = set(re.findall(r"`([a-z_]+)`", plan_keys.group(1))) - {"status"}
    assert "leftovers" in keys, keys
    for key in sorted(keys | {"preflight", "moved", "effective", "checks", "reason", "message", "failed"}):
        assert f"`{key}`" in guide, ("migration-1.toml", key)
        assert f"`{key}`" in bullet, key
    assert "npx bmad-module-skill-forge@<version> migrate" in guide
    assert "`npx bmad-module-skill-forge@<version> migrate`" in bullet
    assert "newest `@13` helper" not in bullet


def test_stability_gives_the_update_steps_exit_codes_and_refusals_the_cli_has():
    """The install and update steps lead with the re-add at the tag the skills CLI keeps, or, at or past the
    helper's version, with `bmad setup`; every `--skill` is "*", and the exit codes and uninstall refusals are the
    helper's."""
    contract = _read(STABILITY)
    assert "--skill '*'" not in contract
    assert contract.count('--skill "*"') == 3
    surface = _slice(contract, "### CLI Command Surface", "### Programmatic API")
    [install] = [line for line in surface.splitlines() if line.startswith("  - `install` (and `update`")]
    assert install.index("a re-add at `#v<version>`") < install.index("`npx skills update`")
    for token in ("the skills CLI keeps an install pinned to a tag on that tag",
                  "`npx skills update` updates only an install from the default branch",
                  "they print no re-add: `bmad setup` comes first",
                  "a newer helper's `update` for a later release",
                  "the BMAD v6 install command that pins that source to `v12.0.1`",
                  "every other module the manifest records in `--modules` (`core` alone when it records none)",
                  "the folder of each other custom module it records from a local folder that is still there",
                  "the git source of each other custom module it records from a repository BMAD v6's cache on this "
                  "machine (`~/.bmad/cache/custom-modules/`) has no clone of",
                  "each custom module whose recorded folder is not there, with that folder"):
        assert token in install, token
    [migrate] = [line for line in surface.splitlines() if line.startswith("  - `migrate` converts")]
    assert "(`leftovers`)" in migrate and "(`config-error`)" in migrate
    [uninstall] = [line for line in surface.splitlines() if line.startswith("  - `uninstall` removes")]
    for token in ("the home folder", "a `[modules.skf]` table", "`_bmad/skf/scripts/`", "in a BMAD v6 project",
                  "when the only sign is a record in the home folder, which the removal leaves"):
        assert token in uninstall, token
    assert "since the removal would delete Skill Forge 13's skill folders, its module root and the sidecar" not in uninstall
    [exits] = [line for line in surface.splitlines() if line.startswith("- **Exit codes**")]
    for token in ("a BMAD v6 project", "finds only `leftovers` or a `config-error`",
                  "applies its plan and one of its checks fails", "when `uninstall` refuses"):
        assert token in exits, token
    assert "a Skill Forge 13 record beside a Skill Forge 12 manifest" not in contract


def test_getting_started_says_when_uninstall_refuses_and_what_to_run():
    """Over a Skill Forge 12 install with Skill Forge 13 there too, uninstall exits 1 and changes nothing: Getting
    Started says so, and names migrate and the Skill Forge 12 package's uninstall, as the refusal does."""
    [bullet] = [line for line in _read(GETTING_STARTED).splitlines()
                if line.startswith("- `npx bmad-module-skill-forge uninstall`")]
    for token in ("with Skill Forge 13 or later there too, it exits 1 and changes nothing",
                  "`migrate`, or `npx bmad-module-skill-forge@12 uninstall` in a BMAD v6 project",
                  "when Skill Forge 13 or later is installed only in the home folder"):
        assert token in bullet, token


def test_update_steps_add_skill_forge_again_at_the_newer_tag_first():
    """The install the docs give is pinned to a tag, which `npx skills update` keeps, so the update steps lead with
    the re-add, as the helper's do, and name `npx skills update` only for an install from the default branch."""
    readd = f'{SKILLS_CLI} add "armelhbobdad/bmad-module-skill-forge#v14.x.y" --skill "*"'
    for name, section in (
        ("getting-started", _slice(_read(GETTING_STARTED), "### Updating Skill Forge", "### Updating BMAD")),
        ("upgrading-to-13", _slice(_read(UPGRADING), "## Updating Skill Forge 13 later", "## Rolling back")),
    ):
        default_branch = f"Installed from the default branch, not a tag? `{SKILLS_CLI} update`"
        assert readd in section and default_branch in section, name
        assert section.index(readd) < section.index(default_branch), name
        assert not re.search(r"Run `npx skills(@\S+)? update`", section), name
    steps = _slice(_read(STEPS), "function updateSteps(", "\n}\n")
    assert steps.index("Add Skill Forge again at this version") < steps.index("c.skillsUpdate} updates it")
    synergy = _paragraph(_read(SYNERGY).split("Since Skill Forge 13, SKF is a BMAD v7 module", 1)[1],
                         "- **`bmad` lists SKF.**")
    assert "once SKF is added again at a newer tag" in synergy


# Any subcommand of the skills CLI, whichever package runner runs it and however (`npx -y skills`, `npx "skills@1.11.0"`,
# `npx --package skills@1.11.0 skills`, `pnpm dlx skills`), up to the end of its code span, line or shell command. An option
# of the runner can have a value after a space (`--cache <folder>`), but for those that never take one.
SKILLS_COMMAND = re.compile(
    r"""\b(?:npx|pnpx|bunx|bun\s+x|(?:pnpm|yarn)\s+dlx|p?npm\s+(?:exec|x))\s+"""
    r"""(?P<options>(?:(?:(?:-y|--yes|-q|--quiet|--)\s+|(?!(?:-y|--yes|-q|--quiet|--)\s)-\S+\s+(?:[^-\s`;|&][^\s`;|&]*\s+)?))*)"""
    r"""(["']?)(?P<spec>skills(?:@[^\s"'`]*)?)\2\s+"""
    r"""(?P<sub>[a-z][a-z/_-]*)(?P<args>(?:[ \t](?!&&|\|)[^`\n;|&]*)?)""")
# What an argument looks like outside a code span, where the words after a command can be the sentence's.
ARGUMENT = re.compile(r"""["'<{.~/-]|\S*[/#]""")
# The subcommands that show security findings, each with its other names in 1.13.1, and the flags that skip the question
# about them: `-y` in a group of short flags too, and `--all`, which answers every question.
REVIEWED = ("add", "a", "install", "i", "update", "upgrade", "check", "use", "sync", "experimental_sync")
SKIPS_REVIEW = re.compile(r"(?:^|\s)(?:-[A-Za-z]*y[A-Za-z]*|--yes|--all|--bypass-audit)(?=[\s=]|$)")
# A folder on disk, which the skills CLI fetches no findings for: a path, or a placeholder a workflow fills with one.
LOCAL_SOURCE = re.compile(r"""["']?(?:\.{1,2}(?:/|["']?$)|~?/|\{(?:resolved_skill_package|new_skill_group)\})""")
# The options of the skills CLI's add that take a value.
TAKES_A_VALUE = ("-a", "--agent", "-s", "--skill")
# The commands that name no version, each by file and the words it stands in, under the reason it names none. `npx
# skills add` with nothing after it is no command to run, only the name of one, and needs no entry.
UNPINNED = {
    # What an update does to an install, whatever version runs it: no step to run.
    ("docs/_internal/STABILITY.md", "(`npx skills update` updates only an install from the default branch)"),
    ("docs/_internal/RELEASING.md", "an install that is not pinned follows `main` on `npx skills update`"),
    ("docs/getting-started.md", "the install above is pinned to a tag, and `npx skills update` keeps it on that tag"),
    ("docs/upgrading-to-13.md", "Step 2 pinned Skill Forge to a tag, which `npx skills update` keeps"),
    ("docs/upgrading-to-13.md", "since `npx skills update` keeps an install on the tag it was added at"),
    # Another way to start a skill, in the table that compares them with SKF.
    ("docs/index.md", "| Skill scaffolding (`npx skills init`) |"),
    ("docs/why-skf.md", "| Skill scaffolding (`npx skills init`) |"),
    # The two names ccc's own skill can have, whatever version installed it.
    ("skills/bmod-skf/scripts/knowledge/tool-resolution.md",
     "`npx skills add cocoindex-io/cocoindex-code` installs it as `/ccc`"),
    # The Workflows page names the command Export Skill gives; Export Skill's own text pins it.
    ("docs/workflows.md", "Also provides a local install command (`npx skills add <path>`)"),
}


def _printed_texts():
    """(name, text) of each file whose text a reader or an agent sees: the README, CONTRIBUTING, the docs, the site's
    own pages, the skills' Markdown and TOML, and the strings of their scripts (their docstrings aside), an f-string with
    the script's own constants filled in and any other value as `{...}`."""
    for path in (README, REPO_ROOT / "CONTRIBUTING.md", *sorted(DOCS.rglob("*.md"))):
        yield path.relative_to(REPO_ROOT).as_posix(), _read(path)
    site = REPO_ROOT / "website" / "src"
    for path in sorted(site.rglob("*")):
        # website/src/content/docs is a link to docs/, a file that holds the path on Windows.
        if path.suffix in {".astro", ".js", ".mjs", ".ts", ".tsx", ".md", ".mdx"} and "content" not in path.relative_to(site).parts:
            yield path.relative_to(REPO_ROOT).as_posix(), _read(path)
    for path in sorted(SRC.rglob("*")):
        if path.suffix in {".md", ".toml"} and path.is_file():
            yield path.relative_to(REPO_ROOT).as_posix(), _read(path)
        elif path.suffix == ".py" and re.search(r"npx|Yes|--bypass-audit", source := _read(path)):
            # A line between two strings, so no command starts in one and ends in the next.
            yield path.relative_to(REPO_ROOT).as_posix(), "\n---\n".join(_strings(ast.parse(source)))


def _strings(tree: ast.Module) -> list[str]:
    """The strings of a script but its docstrings, each f-string as one."""
    constants = {node.targets[0].id: node.value.value for node in tree.body
                 if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)
                 and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str)}
    formatted = [node for node in ast.walk(tree) if isinstance(node, ast.JoinedStr)]
    skipped = {id(node.value) for node in ast.walk(tree) if isinstance(node, ast.Expr)}
    skipped |= {id(part) for node in formatted for part in node.values}

    def filled(part: ast.expr) -> str:
        if isinstance(part, ast.Constant):
            return part.value
        name = part.value.id if isinstance(part.value, ast.Name) else ""
        return constants.get(name, "{...}")

    return ["".join(filled(part) for part in node.values) for node in formatted] + [
        node.value for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in skipped]


def _skills_commands(text: str):
    """(start, command, subcommand, arguments, pinned) of each skills CLI command in the text, whose lines continued with a
    backslash are joined (_joined). Outside code, the words after a subcommand are its arguments only when they look like
    some. It does not see a command continued with a backtick or a caret (PowerShell, cmd.exe), one with an option
    between `skills` and the subcommand, one an installed `skills` runs with no package runner, or one a script builds
    from parts other than an f-string and the script's own constants."""
    for match in SKILLS_COMMAND.finditer(text):
        before = text[text.rfind("\n", 0, match.start()) + 1:match.start()]
        in_code = before.count("`") % 2 == 1 or not before.strip(" \t>$") or before.rstrip().endswith(("&&", ";", "|"))
        args = match["args"].rstrip()
        if not in_code and not ARGUMENT.match(args.lstrip()):
            args = ""
        # npx's own options come before the version: `npx -y` answers npm's question, not the review. Only `-p` and `--package`
        # name the version there (`-p skills@... skills`, `--package=skills@... skills`), not the value of another option.
        packages = re.findall(r"""(?<!\S)(?:--package|-p)[\s=]+["']?([^\s"']+)""", match["options"])
        pinned = match["spec"] == SKILLS_SPEC or (match["spec"] == "skills" and SKILLS_SPEC in packages)
        yield match.start(), text[match.start():match.end("sub")] + args, match["sub"], args, pinned


def _joined(text: str) -> str:
    """The text with each line that ends in a backslash joined to the next, as a shell reads it."""
    return re.sub(r"[ \t]*\\\r?\n[ \t]*", " ", text)


def _from_a_folder(args: str) -> bool:
    """Whether the first source among a command's arguments is a folder on disk."""
    words = re.findall(r""""[^"]*"|'[^']*'|\S+""", args)
    sources = [word for before, word in zip(["", *words], words) if not word.startswith("-") and before not in TAKES_A_VALUE]
    return bool(sources) and bool(LOCAL_SOURCE.match(sources[0]))


def _command_faults(name: str, text: str) -> tuple[list, set, int]:
    """The faults of the skills CLI commands in one file, the UNPINNED entries it uses, and how many are pinned."""
    faults, used, pinned = [], set(), 0
    text = _joined(text)
    listed = [(entry, at.start(), at.end()) for entry in UNPINNED if entry[0] == name
              for at in re.finditer(re.escape(entry[1]), text)]
    for start, command, sub, args, names_the_version in _skills_commands(text):
        if names_the_version:
            pinned += 1
        elif sub != "add" or args:
            exempt = {entry for entry, first, last in listed if first <= start < last}
            if exempt:
                used |= exempt
                continue
            faults.append((name, "names no version, or another one", command))
        if re.search(r"""[^\s"']#""", re.sub(r""""[^"]*"|'[^']*'""", "", args)):
            faults.append((name, "source not quoted", command))
        if re.search(r"'[^']*#[^']*'", args):
            faults.append((name, "source in single quotes, which cmd.exe passes on", command))
        if sub in REVIEWED and SKIPS_REVIEW.search(args) and not _from_a_folder(args):
            faults.append((name, "skips the security review", command))
    return faults, used, pinned


def test_every_skills_cli_command_is_pinned_quoted_and_reviewed():
    """Each skills CLI command the docs and skills give names the version the helper CLI prints, or is listed in UNPINNED
    with its reason. A source with a `#` is in double quotes, since zsh with EXTENDED_GLOB reads the `#` as a pattern and stops
    with "no matches found", and cmd.exe passes single quotes on. A command that installs from a repository carries no
    flag that skips the security review; a folder on disk has none, so the unattended build's `-y` stays."""
    faults, used, pinned = [], set(), 0
    for name, text in _printed_texts():
        assert "--bypass-audit" not in text, name
        found = _command_faults(name, text)
        faults, used, pinned = faults + found[0], used | found[1], pinned + found[2]
    assert faults == []
    # The five scripts that say to add Skill Forge again build the command in an f-string.
    assert pinned >= 45 and used == UNPINNED, (pinned, UNPINNED - used)


def test_the_skills_cli_command_check_sees_each_form_and_no_other():
    """The check above finds a command whatever runs it and whatever its subcommand, on one line or continued with a
    backslash, reads each command of a line by itself, and leaves alone a folder on disk, a bare name and the words of a
    sentence."""
    pinned = f"{SKILLS_CLI} add"
    for command in ('npx skills add o/r', 'npx skills@latest add o/r', 'npx "skills@1.11.0" add "o/r#v1"', 'npx -y skills add o/r',
                    'npx --package skills@1.11.0 skills add o/r', 'npx -p skills@1.11.0 skills add o/r', "npx skills update",
                    'npx --package=skills@1.11.0 skills add o/r', f'npx --package={SKILLS_SPEC} skills add "o/r#v1" -y',
                    # The version named by another option than -p or --package, and an option with a value.
                    f'npx --cache={SKILLS_SPEC} skills add "o/r#v1"', f'npx --cache {SKILLS_SPEC} skills add "o/r#v1"',
                    f'npx --my-package={SKILLS_SPEC} skills add "o/r#v1"', "npx --cache /tmp/c skills add o/r",
                    "npx --cache /tmp/c -y skills@1.11.0 add o/r",
                    "npx skills remove bmod-skf skf-forger", "npx skills publish x", f"{pinned} o/r#v1", f"{pinned} 'o/r#v1'",
                    f'{pinned} "o/r#v1" --skill "*" -gy', f'{pinned} "o/r#v1" --all', f'{pinned} "o/r#v1" --yes',
                    f'{pinned} "o/r#v1" -y && {pinned} ./x', f"{SKILLS_CLI} update -y",
                    # Other runners, more spaces, and add's other names.
                    "bunx skills add o/r", "bun x skills add o/r", "pnpm dlx skills add o/r", "yarn dlx skills add o/r",
                    "npm exec skills add o/r", "npm exec -- skills add o/r", "npx  skills add o/r",
                    f'bunx {SKILLS_SPEC} add "o/r#v1" -y', f'{SKILLS_CLI} install "o/r#v1" -y', f'{SKILLS_CLI} i "o/r#v1" -y',
                    f'{SKILLS_CLI} a "o/r#v1" -y', f"{SKILLS_CLI} check -y", f"{SKILLS_CLI} experimental_sync -y",
                    # A folder after the repository, or as an option's value, does not make it a folder's install.
                    f'{pinned} "o/r#v1" ./x -y', f'{pinned} -a ./x "o/r#v1" -y'):
        for text in (f"Run `{command}`.", f"```bash\n{command}\n```\n", f"Run {command}"):
            assert len(_command_faults("page.md", text)[0]) == 1, text
    for command in (f'{pinned} "o/r#v1" --skill "*" -g --copy', f"{pinned} ./x -a claude-code --copy -y", f"{pinned} /abs/x -y",
                    f"{pinned} ~/x -y", f"{SKILLS_CLI} update", f"{SKILLS_CLI} remove", "npx skills add",
                    f"{pinned} -y ./x -a claude-code", f"{pinned} . -a claude-code -y", f'{pinned} -a claude-code "../x" -y',
                    f'npx -y {SKILLS_SPEC} add "o/r#v1"', f'npx -p {SKILLS_SPEC} skills add "o/r#v1"', f'npx --package {SKILLS_SPEC} skills add "o/r#v1"',
                    f'npx --package={SKILLS_SPEC} skills add "o/r#v1" --skill "*"', f'npx --package="{SKILLS_SPEC}" skills add "o/r#v1"',
                    f'{pinned} "o/r#v1" --skill "*" -p', f'pnpm dlx {SKILLS_SPEC} add "o/r#v1"',
                    f'npx --cache /tmp/c {SKILLS_SPEC} add "o/r#v1"', f'npx --cache /tmp/c -p {SKILLS_SPEC} skills add "o/r#v1"'):
        for text in (f"Run `{command}`.", f"```bash\n{command}\n```\n"):
            assert _command_faults("page.md", text)[0] == [], text
    for tail, fault in (("o/r#v1", "source not quoted"), ('"o/r#v1" \\\n  -y', "skips the security review")):
        for text in (f"```bash\n{pinned} \\\n  {tail}\n```\n", f"```bash\n{pinned} \\\r\n  {tail}\n```\n"):
            assert [found[1] for found in _command_faults("page.md", text)[0]] == [fault], text
    # A script's f-string is read as one string, with the script's own constants in it.
    script = f'CLI = "{SKILLS_CLI}"\ndef remedy(tag):\n    return f"Run {{CLI}} add o/r#{{tag}}; npx skills add {{tag}}"\n'
    faults = _command_faults("x.py", "\n".join(_strings(ast.parse(script))))[0]
    assert [found[1] for found in faults] == ["source not quoted", "names no version, or another one"], faults
    assert _command_faults("page.md", "A copy npx skills add installed.")[0] == []


# An instruction to say yes, in any case or quotes: "answer Yes", "choose **yes**", "press y", "go with Yes". Words that leave
# only Yes may stand before it, up to eight words after the verb, with up to two more between them and the yes, but no other
# denial and no comma: "anything but Yes", "no option other than a plain Yes". A "but" can also join two sentences, "read them
# first, but a Yes or a No is yours", so words may follow it only after "any", "anything" or "nothing" and up to two words
# more: "anything but a Yes", "anything at all but a Yes". Any other "but" counts only right before the yes and within six
# words of the verb: "do not answer No, but Yes", not "do not answer until you have read all the findings, but Yes is ...". A
# word that starts like a verb counts as one, so "do not answer until you have read what each finding says, but Yes is ..." is
# caught too: say it another way.
SAY = r"\b(?:answer|choose|pick|select|say|press|hit|type|enter|reply|respond|accept|confirm|go\s+with)\w*"
ANY_BUT = r"[^\w.!?]+(?:any|anything|nothing)(?:\s+\w+){0,2}?[\s*\"'`]+but"
EXCEPT = r"[^\w.!?]+(?:except(?:\s+for)?|other\s+than|apart\s+from|besides|save(?:\s+for)?)"
WORDS_BEFORE_YES = r"(?:[^\w.!?,:;]+(?!(?:no|nor|not|never|without)\b)\w+(?=[^\w.!?,:;]+\w)){0,2}?"
ONLY_YES = (r"(?:(?:[^\w.!?]+\w+){0,6}?[^\w.!?]+but"
            r"|(?:[^\w.!?]+\w+){0,8}?(?:" + ANY_BUT + "|" + EXCEPT + ")" + WORDS_BEFORE_YES + ")")
SAY_YES = re.compile(SAY + r"(?:(?P<only>" + ONLY_YES + r")|(?:[^\w.!?]+\w+){0,3}?)[^\w.!?]+(?:yes|y)\b", re.I)
# The words right before a verb that turn it round: "do not answer Yes", "never just say yes", "you do not have to answer Yes",
# "do not say or type yes". No other word may stand between them, since it can turn the sentence back: "do not forget to
# answer Yes", "don't hesitate to choose Yes" and "if you are not sure, answer Yes" are instructions to say yes.
SAY_NOT = re.compile(r"(?:\b(?:not|never|cannot|without)|n['\u2019]t)\s+(?:(?:just|simply|ever|have\s+to|need\s+to)\s+)?"
                     r"(?:" + SAY + r"\s+(?:or|nor)\s+)?$", re.I)
# What a paragraph about the review names: its table, its questions, its findings or its stop.
REVIEW_WORDS = ("Security Risk Assessments", "Proceed with installation", "Install the update for", "ecurity findings",
                "SKILLS_AUDIT_BLOCKED")


def _says_yes(paragraph: str) -> bool:
    """Whether a verb of the paragraph tells the reader to say yes. Each verb is read by itself, so one that is denied hides
    no later one: "do not answer No: answer Yes". A denied verb still says yes when only Yes is left: "do not answer
    anything but Yes"."""
    # To the patterns a `_` is a letter, so "_Yes_" would be another word. Without it a name such as answer_yes stays one word.
    paragraph = paragraph.replace("_", "")
    for verb in re.finditer(SAY, paragraph, re.I):
        said = SAY_YES.match(paragraph, verb.start())
        if said and (said["only"] or not SAY_NOT.search(paragraph[:verb.start()])):
            return True
    return False


def _tells_to_say_yes(text: str) -> list[str]:
    """The paragraphs that name the security review and tell the reader to say yes."""
    return [paragraph for paragraph in re.split(r"\n\s*\n", text)
            if any(words in paragraph for words in REVIEW_WORDS) and _says_yes(paragraph)]


def test_no_page_tells_the_reader_to_say_yes_to_the_security_review():
    """The whole paragraph counts: the docs once wrote "with No as the default: answer Yes to install", and the
    question itself ends in a `?`, so a check by sentence misses the answer that follows it. A paragraph that names
    neither the review, its table, its question nor its stop is not read, so an "answer Yes" in the paragraph or the
    spaced list after one that does is not caught: it can be about another question."""
    for name, text in _printed_texts():
        assert _tells_to_say_yes(text) == [], name
    asked = 'It asks "Security findings flagged above. Proceed with installation anyway?", with No as the default'
    for tail in (": answer Yes to install.", ". Then answer yes.", ", so choose Yes.", '. Read them.\nThen press "y".',
                 ". Answering **Yes** installs it.", ": hit y.", ": respond with Yes.", "; go with Yes.",
                 ". If you are not sure, answer Yes.", ". Do not wait: answer Yes.", ". Never answer Yes unread. Then answer Yes.",
                 ". Do not forget to answer Yes.", ". Don't hesitate to choose Yes.", ". Never fail to answer Yes.",
                 # A denied verb before the one that says yes, and a denied verb that leaves only Yes.
                 ". Do not answer No: answer Yes.", ". Do not say no, say yes.", ". Don't answer anything but Yes.",
                 ". Never answer anything other than Yes.", ". You need not ever choose anything but Yes.",
                 ". Do not choose any option except Yes.", ". Never pick any of the options other than Yes.",
                 # Up to two words between them and the yes, and up to eight after the verb.
                 ". Do not answer anything but a Yes.", ". Do not answer anything other than a plain **Yes**.",
                 ". Do not answer it except with a Yes.", ". Do not answer anything besides Yes.",
                 ". Never answer with anything save Yes.", ". Do not choose any one of the options it shows except Yes.",
                 ". Do not choose any single one of the options it shows except Yes.", ". Do not answer anything apart from Yes.",
                 ". Do not answer anything except for a plain Yes.", ". Do not answer anything save for a plain Yes.",
                 ". Do not answer anything at all but a Yes.", ". Do not choose any option but a Yes.",
                 ". Answer nothing but a plain Yes.", ". Do not answer No, but Yes.",
                 # A sixth word before a "but" with the yes right after it.
                 ". Do not answer with the No it proposes first, but Yes.",
                 # No word before that "but", no comma, a colon, and a comma among the words before it.
                 ". Do not answer but Yes.", ". Do not answer No but Yes.", ". Do not answer No: but Yes.",
                 ". Do not answer No, the default, but Yes.",
                 # A colon before "anything", and stars around the "but" alone.
                 ". Do not answer: anything but a Yes.", ". Do not answer anything **but** a Yes.",
                 # Emphasis in underscores.
                 ". Answer _Yes_.", ". Answer __Yes__ to install.", ". Answer _**Yes**_.", ". _Answer_ Yes.",
                 ". Do not answer _anything_ but a Yes.", ". Do not answer _anything but_ a Yes.",
                 ". Do not answer anything _but_ a _Yes_.",
                 # Stars, quotes or backticks around "anything", and a word that only starts like a denial.
                 *(f". Do not answer {mark}anything{mark} but a Yes." for mark in ("**", '"', "'", "`")),
                 ". Do not answer anything but a normal Yes."):
        assert len(_tells_to_say_yes(asked + tail)) == 1, tail
    assert len(_tells_to_say_yes('When it shows the "Security Risk Assessments" table, answer Yes.')) == 1
    for tail in (": read the findings before you answer. Yes is never the default.", ".\n\nTo BMAD's question, answer Yes.",
                 ". Do not answer Yes before you read them.", ". Never choose Yes unread.", ". Don't just say yes.",
                 ". You need not answer Yes.", ". You do not have to answer Yes.", ". Do not ever choose Yes unread.",
                 ". Do not say or type yes unread.", ". Never answer Yes, or choose No, by habit.",
                 ". Do not choose No by habit, but never answer Yes unread.", ". Do not answer in haste, but read them: Yes installs.",
                 ". Never answer anything but No to Yes or No unread.",
                 # A "but" that joins two sentences, with a comma, a colon or neither.
                 ". Do not answer before you read them, but either Yes or No is yours.",
                 ". Do not answer before you read them, but a Yes or a No is yours to give.",
                 ". Do not answer by habit, but the Yes is yours to give.", ". Do not answer by habit: but a Yes or a No is yours.",
                 ". Do not answer before you read them but either Yes or No is yours.", ". Never answer at once, but not Yes unread.",
                 ". Do not answer for any of them, but a Yes or a No is yours.",
                 # Another denial, a comma, a colon or a semicolon, or a third word between them and the yes.
                 *(f". Press any key but {word} Yes unread." for word in ("no", "nor", "not", "never", "without")),
                 *(f". Press no key yet, besides{stop} weigh Yes and No first." for stop in ",:;"),
                 *(f". Press any key but Tab{stop} weigh Yes and No first." for stop in ",:;"),
                 *(f". Press any key but Tab{stop} Yes and No come later." for stop in ",:;"),
                 ". Press any key but the one for Yes or for No.",
                 # A seventh word before a "but" with the yes right after it.
                 ". Do not answer until you have read all the findings, but Yes is not the default.",
                 ". Do not answer before you have read each of them, but Yes or No is yours.",
                 # A comma, a colon or a semicolon between "any", its words and the "but", and a word that only holds "any".
                 *(f". Do not answer any of them{stop} but a Yes or a No is yours." for stop in ",:;"),
                 *(f". Do not press any key{stop} Tab but a Yes or a No is yours." for stop in ",:;"),
                 *(f". Do not answer for {word} but a Yes or a No is yours." for word in ("many of them", "anyone")),
                 *(f". Do not answer for any{stop} read them but a Yes or a No is yours." for stop in ",:;"),
                 # A denial in underscores, and a name that holds some.
                 ". Do _not_ answer Yes unread.", ". A script reads answer_yes and press_y from its settings.",
                 # A ninth word before "besides", and a third one after "any".
                 ". Press no key before you have read all the findings: besides, Yes is not the default.",
                 ". Do not answer for any of the others but a Yes or a No is yours."):
        assert _tells_to_say_yes(asked + tail) == [], tail


def test_the_install_pages_quote_the_skills_cli_question_and_leave_the_answer_to_the_reader():
    """With a flagged skill, the skills CLI asks another question than "Proceed with installation?", with No as the
    default, and an agent is stopped at a skill rated critical: each page that installs Skill Forge quotes it, says that
    the findings show only when they could be fetched, and has the reader run the command."""
    question = '"Security findings flagged above. Proceed with installation anyway?"'
    for path in (README, DOCS / "index.md", GETTING_STARTED, UPGRADING):
        text = _read(path)
        assert question in text and "in your own terminal" in text, path.name
        assert "Node.js 22.20 or later" in text, path.name
        assert "#what-the-skills-cli-asks)" in text, path.name
        for paragraph in text.split("\n\n"):
            assert question not in paragraph or "hen it could fetch findings" in paragraph, (path.name, paragraph)
        # The skills CLI prints a flag that gets an agent past its stop, so no page says the agent cannot go on.
        assert "agent cannot finish" not in text, path.name
    # The findings of both commands, Skill Forge's and that of BMAD's core tools, each on its own page.
    both = ("[Skill Forge's](https://skills.sh/armelhbobdad/bmad-module-skill-forge) and "
            "[BMAD's core tools'](https://skills.sh/bmad-code-org/BMAD-METHOD)")
    for path in (README, DOCS / "index.md", UPGRADING):
        assert f"with no table, read the skills' pages on skills.sh yourself, {both}" in _read(path), path.name
    asks = _slice(_read(GETTING_STARTED), "### What the skills CLI asks\n", "\n### Updating Skill Forge")
    # npm's question comes before the skills CLI's own; their order is that of two or more agents detected.
    order = ['"Need to install the following packages"', "When it detects two or more agents, the skills CLI then asks, in this order:",
             '"Installation scope"', '"Which agents do you want to install to?"', '"Installation method"',
             '"Security Risk Assessments"', question]
    assert [asks.index(prompt) for prompt in order] == sorted(asks.index(prompt) for prompt in order)
    # npm names the version it is about to fetch, and the pin takes any patch of its minor.
    minor = re.search(r"~(\d+\.\d+)\.", SKILLS_SPEC)[1]
    assert f'"Need to install the following packages", with `skills` at a {minor} version, then "Ok to proceed?"' in asks
    for token in ("When it detects no agent, it asks which agents first, then the scope.",
                  "When it detects only one, it does not ask which agents.",
                  # 1.13.1 (isEnvOptOut in audit.mjs, isOptOutEnv in telemetry.mjs) takes an empty value as unset, then trims the
                  # value, puts it in lower case, and takes `0` and `false` as no: a value of spaces alone counts as set.
                  "The environment variables `DO_NOT_TRACK` and `DISABLE_TELEMETRY` can turn the ratings off. The skills CLI trims "
                  "their value and compares it in any letter case: an empty value, `0` and `false` keep the ratings on, and any "
                  "other value, spaces alone included, turns them off.",
                  f"Read the skills' pages on skills.sh yourself before you answer: {both}.",
                  "When it could fetch a critical rating, it stops and installs nothing. The agent must then hand the command to you",
                  # The variables are listed in the helper's skills-cli.js: a shell carries them whoever types in it.
                  "when it carries the environment variables a coding agent sets, even when you type the command yourself. A hosted "
                  "shell, such as Replit's, counts as an agent's too", 'If it prints "Agent detected"'):
        assert token in asks, token
    # An agent's install stops only on a rating that could be fetched. No page quotes the message of that stop, whose own
    # advice gets an agent past it.
    assert "An agent's install stops when the skills CLI could fetch a critical rating: run the command in your own terminal" in _read(README)
    assert "Run by an agent, it asks nothing, and stops only when it could fetch a critical rating" in _read(UPGRADING)
    for name, text in _printed_texts():
        if not name.startswith("skills/"):
            assert "SKILLS_AUDIT_BLOCKED" not in text and "while a scanner rates" not in text, name
            # A shell a coding agent opened carries its variables, so a terminal of one's own is not enough.
            if "skills CLI" in text and "your own terminal" in text:
                assert "Use a terminal that no coding agent opened, or the skills CLI asks nothing." in text, name
    # BMAD's installer is not a way round that review, and no page says its questions hold one.
    assert "It shows no security findings, so it does not replace that review" in _read(GETTING_STARTED)
    assert "Do not count on it for a security review: it shows none." in _read(UPGRADING)
    assert "`npx bmad-method`. That installer shows no security findings." in _read(SYNERGY)


def _updating_bmad() -> str:
    return _slice(_read(GETTING_STARTED), "### Updating BMAD", "### The helper CLI")


def test_updating_bmad_adds_each_module_at_the_release_of_the_install_step():
    """The section's three commands add the core tools, the Method and Toolsmith at the release step 1 installs. What it
    says `bmad setup` asks and removes was seen on the move from the oldest release Skill Forge accepts to that one, so
    a move of either fails here until the section is followed again. The commands work over what BMAD's own installer
    added too, which that installer's update moves with no findings shown."""
    section, install = _updating_bmad(), _slice(_read(GETTING_STARTED), "## Install", "### Updating BMAD")
    [block] = re.findall(r"```bash\n(.*?)```", section, re.S)
    commands = [f'{SKILLS_CLI} add "bmad-code-org/BMAD-METHOD/skills/{module}#v{CORE_TOOLS_RELEASE}" --skill "*"'
                for module in ("core-tools", "method", "toolsmith")]
    assert block.splitlines() == commands
    assert commands[0] in install
    for token in (f"such as from {REQUIRED_BMAD} to {CORE_TOOLS_RELEASE}, add each BMAD module you have again at the new tag. "
                  "Every project has the core tools; `/bmad status` lists the others. From your project folder, in your own terminal, run "
                  "the line of each one you have:",
                  "[read the security findings](#what-the-skills-cli-asks) before you answer, and choose the same scope as then",
                  f"From {REQUIRED_BMAD} to {CORE_TOOLS_RELEASE}, these three modules ask nothing new.",
                  f"in {CORE_TOOLS_RELEASE}, `bmad-ingest`, which `bmad-distill` replaces, and `bmad-qa-generate-e2e-tests`",
                  # The words of 7.3.0's `bmad setup`, which lists a retired skill until it is removed.
                  "Until you agree, it lists each as a problem, such as \"does not list the skill 'bmad-ingest'\", and does not "
                  "call the install current.",
                  "`npx bmad-method install` pins a module only when you name a tag. The lines above work for such an install too: they "
                  "pin each module at the release Skill Forge is tested with, and show the security findings.",
                  "The installer's own `npx bmad-method@7 update` moves every module installed without a tag to the newest commit of its "
                  "default branch, Skill Forge included, and shows no security findings."):
        assert token in section, token


def test_updating_bmad_leaves_the_override_forms_to_troubleshooting():
    """An override `bmad setup` lists is corrected as the troubleshooting entry shows: the section links to that entry,
    by the anchor of its heading, and gives no form of its own, so the two cannot come apart. It may name a setting. Both
    keep a setting that is in effect: one that is not, such as a key Skill Forge removed, is there to delete."""
    section = _updating_bmad()
    [heading] = [line for line in _read(TROUBLESHOOTING).splitlines()
                 if line.startswith("### `bmad setup` lists an SKF override")]
    anchor = re.sub(r"[^a-z0-9 -]", "", heading.removeprefix("### ").lower()).replace(" ", "-")
    assert f"[Troubleshooting](/docs/troubleshooting.md#{anchor})" in section
    assert "and do not delete a setting that is in effect just to clear the report" in section
    assert "do not delete one that is in effect just to clear the report" in _read(TROUBLESHOOTING)
    assert _forms_in(section, section) == []
    for form in TYPED_FORMS:
        key = form.split(" = ")[0]
        assert not re.search(rf"\b{key}\s*=", section), key


def test_synergy_puts_the_content_skill_in_amelias_own_file():
    """From BMAD 7.3.0 Amelia builds, and reads `persistent_facts` under `[agent]` in her own file only: under
    `[workflow]` there she does not start, and an entry in a Build skill's file does not reach her."""
    build = _slice(_read(SYNERGY), "### Implement and Validate", "### Unattended Builds")
    [block] = re.findall(r"```toml\n(.*?)```", build, re.S)
    assert tomllib.loads(block) == {"agent": {"persistent_facts": ["file:.claude/skills/hono/SKILL.md"]}}
    lead = _paragraph(build, "To keep one skill in front of Amelia in every session")
    assert "to `persistent_facts` under `[agent]` in `_bmad/custom/bmad-agent-dev.toml`" in lead
    after = _paragraph(build, "Write it under `[agent]`, not `[workflow]`")
    for token in ("stops Amelia before she starts, with a `HALT` that names the key",
                  "but on BMAD 7.3.0 Amelia does not read it: move it to her file"):
        assert token in after, token
    # On the older release, the sessions she starts for unattended work read another file.
    many = _paragraph(build, f"On BMAD {CORE_TOOLS_RELEASE}, when Amelia orchestrates several stories, a fresh `bmad-agent-dev` builds each one")
    assert many.endswith(f"and loads the same entry. On {REQUIRED_BMAD}, her unattended runs start `bmad-build-auto` instead, which does not read "
                         "her file: add the entry to `persistent_facts` under `[workflow]` in `_bmad/custom/bmad-build-auto.toml` too.")
    assert "(/docs/bmad-synergy.md#implement-and-validate)" in _updating_bmad()


def test_synergy_says_which_bmad_release_it_describes():
    """The page describes the release the install steps add. Skill Forge accepts an older one too, so each thing that
    differs there is said of that release by name."""
    synergy = _read(SYNERGY)
    assert (f"it describes BMAD {CORE_TOOLS_RELEASE}, and says where {REQUIRED_BMAD}, the oldest release Skill Forge accepts, "
            "differs.") in synergy
    old, new = REQUIRED_BMAD, CORE_TOOLS_RELEASE
    for token in (f"On BMAD {old}, Amelia hands each build to `bmad-build` or `bmad-build-auto`. BMAD {new} deprecates both: they still "
                  "run, but only when you call them by name.",
                  f"on BMAD {new}, its report holds a cited comparison that names no winner, and any advice stays in the chat; on {old} the "
                  "report itself helps you choose.",
                  f"On BMAD {old}, the default review of `bmad-build` reads both `AGENTS.md` and `CLAUDE.md`.",
                  f"The entry works on BMAD {old} too, in a session you start with Amelia.",
                  f"On BMAD {old}, `bmad-build` copies those paths into its plan,",
                  f"On BMAD {old} the unattended skill is `bmad-build-auto`:",
                  f"BMAD {new} still runs it, as a deprecated skill you call by name.",
                  f"When it finds none, BMAD {new}'s `bmad-eval` writes them with you:",
                  f"On BMAD {old} it always stops and says so, and you write the cases,",
                  f"On BMAD {new} it edits the whole file, with no markers of its own,",
                  f"A {new} retrospective (`bmad-retrospective`) can also propose cutting lines from `AGENTS.md`:",
                  f"On BMAD {old}, `bmad-project-context` keeps its rules in a block between",
                  f"BMAD {new} offers to remove those two markers."):
        assert token in synergy, token
    # The skills that 7.3.0 deprecates stand in no diagram and no trigger, where a reader would start one.
    diagrams = re.findall(r"```mermaid\n(.*?)```", synergy, re.S)
    triggers = [line for line in synergy.splitlines() if line.startswith("**Trigger")]
    assert diagrams and triggers
    for line in [*"".join(diagrams).splitlines(), *triggers]:
        assert "bmad-build" not in line, line


# The BMAD modules the docs give a command for.
BMAD_MODULES = "core-tools|method|toolsmith"


def _module_refs(text: str) -> set[str]:
    """Each ref the text gives one of BMAD_MODULES to add, led by its `#`, in the three forms that can name one: after
    the module's name, as in the skills CLI's source and in the `-m` or `--modules` value of BMAD's own installer, and in the
    address on GitHub of the module's own folder, not of a skill or a file in it: that one shows a source. A skills CLI `add` with the source right after it and no ref gives an empty one. A
    command of BMAD's installer that names no release (`npx bmad-method@7 install`) gives none: it takes the default
    branch, and the pages for a project on BMAD v6 give it on purpose."""
    source = rf"bmad-code-org/BMAD-METHOD/skills/(?:{BMAD_MODULES})"
    return {*re.findall(rf"add [\"']?{source}([^\s\"'`]*)", text, re.I),
            *re.findall(rf"(?<![\w-])(?:{BMAD_MODULES})(#[^\s\"'`,)]*)", text, re.I),
            *(f"#{ref}" for ref in re.findall(rf"BMAD-METHOD/tree/([^\s\"'`)]+?)/skills/(?:{BMAD_MODULES})(?!/?[\w-])", text, re.I))}


@pytest.mark.parametrize("text,refs", [
    ('npx skills@~1.13.1 add "bmad-code-org/BMAD-METHOD/skills/core-tools#v1.2.3" --skill "*"', {"#v1.2.3"}),
    ("npx skills@~1.13.1 add bmad-code-org/BMAD-METHOD/skills/core-tools --skill bmad", {""}),
    ('npx skills add "bmad-code-org/BMAD-METHOD/skills/core-tools#main"', {"#main"}),
    ("npx bmad-method@7.2.1 install -m 'core-tools#v1.2.3' -t claude-code", {"#v1.2.3"}),
    ("npx bmad-method install --modules=method#v7.3.0,core-tools#v1.2.3,toolsmith#dev -y", {"#v7.3.0", "#v1.2.3", "#dev"}),
    ("npx bmad-method install \\\n  -m core-tools#main", {"#main"}),
    ("Name a tag for each, as in `-m core-tools#v1.2.3`.", {"#v1.2.3"}),
    ('npx skills add "https://github.com/bmad-code-org/BMAD-METHOD/tree/v1.2.3/skills/core-tools" --skill "*"', {"#v1.2.3"}),
    ("[the core tools](https://github.com/bmad-code-org/bmad-method/tree/main/skills/core-tools)", {"#main"}),
    ("https://github.com/bmad-code-org/BMAD-METHOD/tree/v1.2.3/skills/method", {"#v1.2.3"}),
    ("(https://github.com/bmad-code-org/BMAD-METHOD/tree/main/skills/toolsmith/)", {"#main"}),
    # No release named, and no release of these modules.
    ("npx bmad-method@7 install", set()),
    ("npx bmad-method@7 install -m core-tools,method", set()),
    ("npx bmad-method@7 install -m creative#v1.2.3", set()),
    ("`github:bmad-code-org/BMAD-METHOD/skills/core-tools`", set()),
    ("https://github.com/bmad-code-org/BMAD-METHOD/tree/v1.2.3/skills/creative", set()),
    ("[her skill](https://github.com/bmad-code-org/BMAD-METHOD/tree/main/skills/method/bmad-agent-dev)", set()),
], ids=["source", "no-ref", "branch", "installer", "installer-list", "installer-continued", "option-alone", "github-folder",
        "github-link", "github-method", "github-slash", "installer-plain", "installer-no-ref", "installer-other-module", "record-source", "github-other-folder", "github-skill"])
def test_the_refs_of_bmads_modules_are_read_in_each_form(text, refs):
    assert _module_refs(text) == refs


def test_the_docs_give_the_commands_the_helper_cli_prints():
    """The docs say the helper prints their install steps, and quote what it prints: both have one form of each command, and
    neither a step that installs through BMAD's own installer, which shows no security findings."""
    steps = _read(STEPS)
    for built in ('bmad: skillsCli(`add "${core}#v${CORE_TOOLS_RELEASE}" --skill "*"`),',
                  'skf: skillsCli(`add "${REPOSITORY}#v${version}" --skill "*"`),',
                  "skillsUpdate: skillsCli('update'),", "skillsRemove: skillsCli('remove'),"):
        assert built in steps, built
    assert "bmad-method install" not in steps
    core = f'{SKILLS_CLI} add "bmad-code-org/BMAD-METHOD/skills/core-tools#v{CORE_TOOLS_RELEASE}" --skill "*"'
    assert core in _read(REPO_ROOT / "CONTRIBUTING.md")
    # Where a page or a skill names a release of one of these BMAD modules to add, it is this one: not the minimum, another
    # release or a branch. _module_refs says which forms it reads, and that BMAD's own installer with no release passes.
    for name, text in _printed_texts():
        assert _module_refs(text) <= {f"#v{CORE_TOOLS_RELEASE}"}, name
    skf = re.compile(re.escape(f'{SKILLS_CLI} add "armelhbobdad/bmad-module-skill-forge#v') + r'\d+\.\d+\.\d+" --skill "\*"\n')
    for path in (README, DOCS / "index.md", GETTING_STARTED, UPGRADING):
        assert core in _read(path) and skf.search(_read(path)), path.name
    guide = _read(UPGRADING)
    assert "prints these two installs, Skill Forge's at its own version, and the steps below" in guide
    left = _paragraph(guide, "When Skill Forge 12 was installed for several IDEs")
    # As migrate prints it: for the project's folders, so with -p.
    assert (f'To add Skill Forge for it at the version you installed in step 2, run `{SKILLS_CLI} add '
            '"armelhbobdad/bmad-module-skill-forge#v14.x.y" --skill "*" -p` from the project folder, in your own terminal, as in '
            "step 2, choosing that agent if the skills CLI lists it to pick (Claude Code, CodeBuddy or Trae).") in left
    # And as its lines below the command say: which IDEs need no pick, which it cannot add, and why Kiro stays in the warning.
    for told in ("The skills CLI includes the others without asking, unless it lists them to pick too, and it cannot add Skill Forge "
                 "for iFlow.",
                 "For Kiro, it adds Skill Forge to `.agents/skills/` alone, which Kiro's docs name for Kiro CLI 3.7.1 or later only, "
                 "so the plan still warns about Kiro."):
        assert told in left, told
    assert "addAgainCommand(at, 'project')" in _read(REPO_ROOT / "tools" / "cli" / "commands" / "migrate.js")
    # The commands the pages give to update have no scope, and the skills CLI proposes the last one chosen, for any skill.
    scope = "When it asks for the scope, choose the same one as in your first install."
    updating = _slice(_read(GETTING_STARTED), "### Updating Skill Forge", "### Updating BMAD")
    for paragraph in (_paragraph(updating, "From your project folder, in your own terminal, add SKF again"),
                      _paragraph(guide, "Step 2 pinned Skill Forge to a tag"),
                      _paragraph(guide, "1. **Add Skill Forge again at a 14 tag**")):
        assert f'{SKILLS_CLI} add "armelhbobdad/bmad-module-skill-forge#v14.x.y" --skill "*"`' in paragraph and scope in paragraph, paragraph
    surface = _slice(_read(STABILITY), "### CLI Command Surface", "### Programmatic API")
    assert f'`{SKILLS_CLI} add "armelhbobdad/bmad-module-skill-forge#v<version>" --skill "*"` (after BMAD v7\'s core tools' in surface
    assert f"prints the removal steps (the `bmad` skill, then `{SKILLS_CLI} remove`)" in surface
    helper = _slice(_read(GETTING_STARTED), "### The helper CLI", "### The tool report")
    assert f"ask your agent to run `bmad remove module skf`, then remove what is left with `{SKILLS_CLI} remove`" in helper
    # The command that adds Skill Forge again names the scope, and pin's lines on an install from a commit or a branch the version.
    assert "{ project: ' -p', global: ' -g' }" in steps
    # In the home folder itself, where both scopes use the same .agents/skills/, they name none (installScope is null there).
    assert ("In the home folder itself, where both scopes use the same `.agents/skills/`, the command names none and the skills "
            "CLI asks: choose the same scope as in your first install.") in updating
    for token in ("names the scope of your install, `-p` for the project or `-g` for the home folder, so the skills CLI does not "
                  "ask for it. Run in the home folder itself, they name none, and it asks.",
                  "The command has `-p` for an install in the project and `-g` for one in the home folder, and neither when you run "
                  "`pin` in the home folder itself.",
                  f"An install on a commit is told that `{SKILLS_CLI} update` keeps it on that commit.",
                  f"has nothing to move: `{SKILLS_CLI} update` updates one from a branch.",
                  "or `pin` for a project install pinned to a tag and for one only in the home folder, unless you run the command "
                  "there. In a BMAD v6 project it always names `update`."):
        assert token in helper, token
    for token in ("with `-p` for an install in the project and `-g` for one found only in the home folder, and neither when it "
                  "runs in the home folder itself, where both scopes use the same `.agents/skills/`.",
                  "a re-add at `#v<version>`, with `-p` or `-g` as `pin` has it,"):
        assert token in surface, token
    # What the guide says of BMAD's installer, the helper says under the step that runs it.
    assert "Do not count on it for a security review" in guide and "Do not count on it for a security review" in steps


def test_the_docs_say_what_pin_tells_after_a_no():
    """skills 1.13.1 exits 0 in a terminal when the person answers No, so pin reads the lock and the records again and says
    whether the install moved, and exits 0 as it did."""
    started = _read(GETTING_STARTED)
    assert "When you answer No, `pin` says that nothing moved." in started
    assert "then says whether the install moved: a No moves nothing, and is no failure." in started
    # Worded for the shell: a person may have typed the command in one that carries an agent's variables.
    assert ("In a shell it takes for an agent's, the skills CLI asks no security question, so `pin` then says so and links the "
            "skills.sh pages") in started
    # A BMAD v6 project stays on Skill Forge 12, so pin gives update's advice there and no command. The advice is another when
    # _bmad/skf/, or the scripts folder in it, cannot be read.
    advice = "to stay on Skill Forge 12, or first to fix a `_bmad/skf/`, or the scripts folder in it, that it cannot read"
    assert f"In a BMAD v6 project `pin` prints what `update` prints there: {advice}. `--yes` runs nothing there." in started
    contract = _slice(_read(STABILITY), "### User-Facing Command Output Formats", "\n### ")
    assert (f"in a BMAD v6 project it conveys what `update` prints there instead: {advice}, and `--yes` runs nothing there. It "
            "changes nothing without `--yes`, and when `--yes` runs the command it says whether the install moved") in contract
    # So there it needs neither the version, npm nor the skills CLI, whose failures exit 1 in any other project.
    assert ("It exits 1 when it finds no Skill Forge 13 or later, or, outside a BMAD v6 project, cannot tell which version is "
            "installed, cannot read the registry, or, with `--yes`, runs a command that fails.") in started
    surface = _slice(_read(STABILITY), "### CLI Command Surface", "### Programmatic API")
    for token in ("with no flag that answers the skills CLI's security review, then says whether the install moved",
                  "runs a command that succeeds (the skills CLI exits `0` in a terminal on a No to its security review too, "
                  "which moves nothing)",
                  "In a BMAD v6 project, which stays on Skill Forge 12, it prints what `update` prints there, with `pin` as the "
                  "command to run again when it cannot read `_bmad/skf/`, or the scripts folder in it, and no command that moves "
                  "the install, and `--yes` runs nothing.",
                  "prints in a BMAD v6 project what `update` prints there, or runs a command that succeeds",
                  "and when `pin` finds no Skill Forge 13 or later, or, outside a BMAD v6 project, cannot tell its version, cannot "
                  "read the npm registry, or runs a command that fails."):
        assert token in surface, token
    pin = _read(REPO_ROOT / "tools" / "cli" / "commands" / "pin.js")
    assert ("`The skills CLI took this shell for an agent's, so it asked no security question. Read the findings on these skills "
            "yourself: ${FINDINGS_PAGES}.`") in pin
    # The advice for a hosted shell, as Getting Started gives it with an example.
    assert "before you run the command there, read the skills' pages on skills.sh." in pin
    assert "before you run the command there, read the skills' pages on skills.sh." in started
    assert "`Nothing moved: ${stays}`" in pin and "moveResult(plan.move, await readProjectState(root), await readLockPin(root), agent)" in pin


def test_bmad_v6_custom_module_advice_leads_with_the_helper_bmad_v6_names():
    """A BMAD v6 custom-module user stays on Skill Forge 12 by pinning the source at v12.0.1: skills/module.yaml's
    stop names the helper's update, which prints the pin with the lists steps.js fills in, and the docs lead with that
    command, then give the pin to write by hand with both lists and -y, never the short form that removes any other
    custom module."""
    steps = _read(STEPS)
    assert "const LAST_V12_TAG = 'v12.0.1';" in steps
    # Skill Forge's source at the tag first, then another custom module's git source with no clone on this machine,
    # then another's local folder.
    assert ("...new Set([`https://github.com/${REPOSITORY}@${LAST_V12_TAG}`, ...gitSources.map(({ source }) => source), "
            "...folders]),") in steps
    assert "`npx bmad-method@6 install --custom-source ${sources} --modules ${modules} --tools ${tools} -y`" in steps
    # Another custom module's git source goes in only when this machine has no clone of it, so one pinned here stays
    # pinned; a local folder that is gone gets a note, since BMAD v6 would drop that module's settings.
    assert ".filter(({ name, cloned }) => !NOT_LISTED.has(name) && !cloned)" in steps
    assert "which is not on this machine." in steps and "settings and its source record." in steps
    # --modules core where the manifest records no module but core and Skill Forge: -y alone would add bmm.
    assert "modules: others.length > 0 ? others.join(',') : 'core'," in steps
    # The stop's last two lines: the comment before the repeated key, and the key, which yaml prints after its error.
    # They name the helper, which prints the pin with the project's lists, not the pin with neither.
    first, second = _read(V6_STOP).splitlines()[-2:]
    assert first == "# SKF 13 needs BMAD v7. For the BMAD v6 command that keeps SKF 12, run:"
    assert second == f"code: {V6_HELPER} (in the project folder)"
    for path in (GETTING_STARTED, UPGRADING, README, TROUBLESHOOTING):
        text = _read(path)
        # The helper first, then the pin to write by hand, with both lists and -y.
        assert f"`{V6_HELPER}`" in text and V6_PIN in text, path.name
        assert text.index(V6_HELPER) < text.index(V6_PIN), path.name
        # Every BMAD v6 custom-source command the page gives is that pin: never the short one, which drops any other
        # custom module.
        for command in re.findall(r"npx bmad-method@6 install --custom-source [^`\n]*", text):
            assert command == V6_PIN, (path.name, command)
        assert V6_SHORT_PIN not in text, path.name
        for token in ("removes any other custom module, one ", "`core` alone when there is none"):
            assert token in text, (path.name, token)
        for claim in ("keeps the project's modules and IDEs", "keeps every module and IDE"):
            assert claim not in text, (path.name, claim)
    who = _slice(_read(UPGRADING), "## Who upgrades", "## Before you start")
    for token in (f"From the project folder, run:\n\n    ```bash\n    {V6_HELPER}\n    ```",
                  "prints the BMAD v6 command that pins the source, with the project's modules and IDEs filled in",
                  "once on each machine", "`~/.bmad/cache/custom-modules/`",
                  "Run the helper, then that command, from the project folder, once on each machine: the command "
                  "depends on what the machine has",
                  "Notes under the command say why, and what to do first when a custom module's local folder is not "
                  "on this machine",
                  "A CI job that installs with BMAD v6 starts with an empty cache, so its own install command pins",
                  f"To write the command yourself:\n\n    ```bash\n    {V6_PIN}\n    ```",
                  "every module the project has but `core` and Skill Forge, comma-separated",
                  "BMAD v6 removes an installed module that `--modules` leaves out",
                  "adds the BMad Method module (`bmm`) to a project that does not have it",
                  "every IDE the project uses", "(its `localPath` in the manifest)",
                  "When that folder is not on this machine, put it back first, or add the folder where the module is "
                  "now: otherwise BMAD v6 keeps the module's files but drops its settings and its source record",
                  "(its `repoUrl` in the manifest) when this machine has no clone of it in BMAD v6's cache "
                  "(`~/.bmad/cache/custom-modules/<host>/<owner>/<repo>`), with `@<tag>` if you pinned that module",
                  "Leave it out when the clone is there, so a module pinned on this machine stays pinned",
                  "without it, BMAD v6 offers Quick Update first, which ignores `--custom-source`",
                  "BMAD v6 takes the tag as an `@` suffix",
                  "the run stops before it changes the project, a Quick Update included",
                  f"\"Installation failed: Map keys must be unique\" and two lines that name `{V6_HELPER}`",
                  "(/docs/troubleshooting.md#installation-failed-map-keys-must-be-unique)"):
        assert token in who, token
    # Troubleshooting: the heading is the error users search for, and the entry quotes what BMAD v6 prints, the two
    # lines skills/module.yaml ends with included, at the line of its repeated key.
    stop = _slice(_read(TROUBLESHOOTING), '### "Installation failed: Map keys must be unique"\n', "\n### ")
    lines = _read(V6_STOP).splitlines()
    printed = "\n".join([
        "```text",
        f"■  Installation failed: Map keys must be unique at line {len(lines)}, column 1:",
        "│",
        f"│  {first}",
        f"│  {second}",
        "│  ^",
        "```",
    ])
    assert printed in stop
    for token in ("on Modify and on Quick Update", "BMAD v6 stopping on purpose, before it changes anything",
                  "`skills/module.yaml`",
                  "The `YAMLParseError` and stack trace BMAD v6 prints after them are expected, not a crash",
                  f"**Fix:** from the project folder, run `{V6_HELPER}`", "once on each machine", "keep `-y`",
                  "A CI job that installs with BMAD v6 pins the source in its own command",
                  "(/docs/upgrading-to-13.md#who-upgrades)"):
        assert token in stop, token


def test_release_notes_give_the_commands_the_docs_give():
    """The 13.0.0 notes print `--skill "*"`, give BMAD v6's custom-module users the pin with -y, name a helper
    command that does something, and say `bmad migrate skf` runs the helper at the installed record's version."""
    def fragment(name: str) -> dict:
        return yaml.safe_load(_read(CHANGES / f"{name}.yaml"))

    for path in sorted(CHANGES.glob("*.yaml")):
        assert "--skill '*'" not in _read(path), path.name
    docs = fragment("docs-skf-13-install-and-upgrade")["summary"]
    assert '`npx skills add armelhbobdad/bmad-module-skill-forge#v13.0.0 --skill "*"`' in docs
    assert f"pins that source to `v12.0.1` with the command `{V6_HELPER}` prints for the project" in docs
    assert "\"Installation failed: Map keys must be unique\"" in docs
    record = fragment("bmad-v7-module-record")
    # BMAD v6's installer reads marketplace.json, whose plugin is skf, and stops on skills/module.yaml.
    assert "no longer see Skill Forge" not in record["summary"]
    assert "installs Skill Forge 13 as a module named `skill-forge`" not in record["summary"]
    assert "BMAD v6's installer now reads Skill Forge 13, which cannot run on BMAD v6, and stops before it changes " \
           "the project" in record["summary"]
    stop = fragment("bmad-v6-stops-on-skill-forge-13")["summary"]
    for token in ("\"Installation failed: Map keys must be unique\"", "`skills/module.yaml`",
                  "now named `skf`, the module code, in place of `skill-forge`", "on Modify or on Quick Update",
                  f"two lines that say Skill Forge 13 needs BMAD v7 and name the command that prints the BMAD v6 "
                  f"command keeping Skill Forge 12: `{V6_HELPER}`, run from the project folder",
                  "with every other module the project has in `--modules` (`core` alone when it has none)",
                  "remove any other custom module, one added with `--custom-source`",
                  "the folder of each other custom module it added from a local folder after Skill Forge's source",
                  "with the git source of each one it added from a repository this machine's BMAD v6 cache has no "
                  "clone of",
                  "A note under it names any custom module whose local folder is not on this machine"):
        assert token in stop, token
    # The stop names the helper, not the pin with no lists.
    assert "@v12.0.1 -y`" not in stop
    helper = fragment("helper-cli-prints-install-steps")
    for name, entry in (("bmad-v7-module-record", record), ("helper-cli-prints-install-steps", helper)):
        # The helper first, then the pin to write by hand.
        migration = entry["migration"]
        assert f"`{V6_HELPER}`" in migration and f"`{V6_PIN}`" in migration, name
        assert migration.index(V6_HELPER) < migration.index(V6_PIN), name
        for token in ("every other module the project has in `--modules` (`core` alone when there is none)",
                      "removes any other custom module, one added with `--custom-source`", "once on each machine"):
            assert token in migration, (name, token)
    for path in sorted(CHANGES.glob("*.yaml")):
        text = _read(path)
        assert V6_SHORT_PIN not in text, path.name
        for claim in ("keeps the project's modules and IDEs", "keeps every module and IDE"):
            assert claim not in text, (path.name, claim)
    assert "Keep `-y`: without it, BMAD v6 defaults to Quick Update" in record["migration"]
    # v12.0.1's helper only prints its help without a subcommand.
    assert "`npx bmad-module-skill-forge@12`" not in helper["migration"]
    assert "`npx bmad-module-skill-forge@12 install`" in helper["migration"]
    assert "with the BMAD v6 command that pins its source to `v12.0.1`" in helper["summary"]
    assert ("the git source of each other custom module it added from a repository this machine's BMAD v6 cache has "
            "no clone of") in helper["summary"]
    # uninstall's refusal over Skill Forge 12: migrate outside BMAD v6, the Skill Forge 12 package's uninstall in it.
    assert "since the removal would delete Skill Forge 13's skill folders" not in helper["summary"]
    for token in ("Outside a BMAD v6 project, that is a `bmod-skf` record",
                  "for a record only in the home folder, which the removal leaves",
                  "In a BMAD v6 project only a record in the project or `_bmad/skf/scripts/` stops it, and it names "
                  "`npx bmad-module-skill-forge@12 uninstall`"):
        assert token in helper["summary"], token
    layout = fragment("skills-cli-module-layout")["migration"]
    assert "it runs `npx bmad-module-skill-forge@<version> migrate` at the installed record's version" in layout
    assert "it runs `npx bmad-module-skill-forge@13 migrate`" not in layout


# --------------------------------------------------------------------------
# 13.0.1: the docs follow-ups of #1315
# --------------------------------------------------------------------------


def test_the_docs_give_one_command_form_for_migrate():
    """Troubleshooting's sidecar_path repair and the upgrade guide's manual migration are one command, run from the
    project folder, with no `--project-root` (migrate defaults to the current folder) and no version to look up."""
    sidecar = _slice(_read(TROUBLESHOOTING), '### "Cannot initialize. sidecar_path holds the placeholder {value}"',
                     "\n### ")
    assert f"**Fix:** from the project folder, run `{MIGRATE_DRY_RUN}`, then the same with `--yes`:" in sidecar
    assert "@<version> migrate" not in sidecar
    upgrading = _read(UPGRADING)
    manual = _slice(upgrading, "To run it yourself instead, read the plan, then apply it:", "Without `--yes`")
    assert f"```bash\n   {MIGRATE_DRY_RUN}\n   npx bmad-module-skill-forge@14 migrate --yes\n   ```" in manual
    assert f"`{MIGRATE_DRY_RUN} --json` prints `\"status\": \"nothing-to-do\"`" in upgrading
    assert "Run each command from the project root, in this order." in upgrading
    for path in (README, *sorted(DOCS.glob("*.md"))):
        assert "migrate --project-root ." not in _read(path), path.name
    assert "path.resolve(options.projectRoot || process.cwd())" in _read(MIGRATE_COMMAND)


def test_the_docs_give_the_pin_command_at_the_latest_helper():
    """`pin` came with 14.1.0, and npm 10 answers `@14` with any 14.x helper its cache holds, such as a 14.0 one that has
    no `pin`. `@latest` is looked up each time, and pin stays in the installed major whichever helper runs it."""
    given = {path.name: re.findall(r"npx bmad-module-skill-forge(\S*) pin\b", _read(path))
             for path in (README, REPO_ROOT / "ROADMAP.md", *sorted(DOCS.glob("*.md")))}
    assert {name: forms for name, forms in given.items() if forms} == {
        "ROADMAP.md": ["@latest"], "getting-started.md": ["@latest"] * 2, "upgrading-to-13.md": ["@latest"]}
    pin = _read(REPO_ROOT / "tools" / "cli" / "commands" / "pin.js")
    assert "const major = majorOf(installed);" in pin and "const newest = newestInMajor(result.versions, major);" in pin


def test_the_docs_say_how_ides_lists_add_up_across_config_files(tmp_path):
    """BMAD's resolver adds a list to the list a lower config file sets and lets any other value replace it, so a
    list of IDEs can never drop one: Getting Started and the upgrade guide say so and give the comma-separated
    string that replaces the lists, and SKF's preflight, through the vendored resolver, reads what they say."""
    configuration = _slice(_read(GETTING_STARTED), "## Configuration", "**If you use ccc**")
    lists = _paragraph(configuration, "**`ides` in more than one file.**")
    for token in ("`_bmad/config.toml`, then `_bmad/custom/config.toml`, then `_bmad/custom/config.user.toml`",
                  "When two of them set a list, the higher file's items are added to the lower file's",
                  "otherwise the higher file's value replaces the lower one",
                  "reads as `claude-code` and `cursor`: a list can add IDEs to a list below it, never drop one",
                  "write them as one comma-separated string, such as `ides = \"cursor\"`"):
        assert token in lists, token
    keys = _slice(_read(UPGRADING), "## Config keys", "## Updating Skill Forge 13 later")
    for token in ("When two of these files set a list, the higher file's items are added to the lower file's",
                  "adds Cursor to them and drops none",
                  "write them as one comma-separated string, such as `ides = \"cursor\"`, which replaces the lists"):
        assert token in keys, token

    spec = importlib.util.spec_from_file_location(
        "v7_project_user_docs", REPO_ROOT / "test" / "fixtures" / "bmad-v7" / "v7_project.py")
    v7 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(v7)
    preflight = _script(SRC / "bmod-skf" / "scripts" / "skf-preflight.py")
    # `bmad setup skf` writes the record's default, a string; the migration writes a list over it.
    project = v7.make_v7_project(tmp_path, extra_skf={"ides": "claude-code"})
    custom = project / "_bmad" / "custom"
    custom.mkdir(parents=True)
    (custom / "config.toml").write_text(v7.toml_table("modules.skf", {"ides": ["claude-code"]}), encoding="utf-8")

    def ides(user_value) -> list[str]:
        (custom / "config.user.toml").write_text(v7.toml_table("modules.skf", {"ides": user_value}), encoding="utf-8")
        result = preflight.load_config(project)
        assert result["status"] == "ok", result
        return result["config"]["ides"]

    assert ides(["cursor"]) == ["claude-code", "cursor"]
    assert ides("cursor") == ["cursor"]
    assert ides("claude-code,cursor") == ["claude-code", "cursor"]


# The words of a step that reads or names a commit, and of one that looks for uncommitted changes. Both are word lists: a step
# that says it in other words passes. Each part has a sample in test_the_step_patterns_see_each_way_to_say_it.
_READS_A_COMMIT = re.compile(r"source_commit|(?<!pre-)\bcommits?\b(?!-dir)|rev-parse|rev-list|ls-remote|for-each-ref|cat-file|merge-base|name-rev"
                             r"|commit_sha|branches/|git/refs?/|\b(?-i:HEAD)\b|\bgit\b[^\n`]*\b(?:log|show|describe)\b", re.I)
_CHECKS_THE_TREE = re.compile(r"uncommitted|not (?:yet )?committed|local(?:ly)? modif|--porcelain|update-index|\bdirty\b|\bworking[- ]tree\b"
                              r"|\bgit\b[^\n`]*\b(?:status|diff|stash|ls-files)\b", re.I)
# What Stack Skill and its render script say of a commit today, each once: the map's field, what goes there and how the script
# writes its keys, the folder swap, and the commit that a project's manifest pins a library to, which is none of the project's own.
_STACK_COMMIT_WORDS = dict.fromkeys((
    '"source_commit": {"{repo_1}": "{hash_1}", "{repo_2}": "{hash_2}"}', '"source_commit": null', "(`source_repo` / `source_commit` / `source_ref`)",
    "`source_repo` and `source_commit` capture the upstream anchor(s)", "and the commit that is checked out",
    "each key of source_commit and", "the keys of its source_commit and source_ref", '("source_commit", "source_ref")',
    "source_repo and source_commit in the form a map records", "(`source_repo`, `source_commit`, `source_ref`) are `null`",
    "`source_repo`, `source_commit` and `generated_at`", "source_commit, source_ref and generated_at)", "which §9 commits whole",
    "### 9. Commit Staging Directory", "a second sha256 of its commit, its branch or what stands beside the version in its tag"), 1)
# What Create Skill's extract step says of one, and how often: where the capture is described, the field of the run's record,
# and the default branch.
_EXTRACT_COMMIT_WORDS = {"source-commit capture, version reconciliation": 1, "Source Commit Capture and Version Reconciliation": 2,
                         "`source_ref`, `source_commit`, `tag_resolution` (the object": 1, '"source_commit": "<source_commit>"': 1,
                         "its `source_ref` is `HEAD`": 1,
                         "A Quick-tier source on github.com is listed at `HEAD`, whatever `source_ref` the brief holds.": 1}
_DOCS_FOLLOW = ("a step now speaks of a commit or of uncommitted changes. When it makes a row of the table in Verifying a Skill false, change the docs "
                "first. When it does not, add its words, and how often they stand, to a list of known words for that scan.")


def _beyond(texts: dict[str, str], pattern: re.Pattern, known: dict[str, int] | None = None) -> list[str]:
    """Where the pattern matches the texts, once the known words are taken out, and the known words that do not stand in them
    as often as `known` says: a new step can use the same words."""
    known = known or {}
    counts = {words: sum(text.count(words) for text in texts.values()) for words in known}
    found = [f"{words!r} stands {count} times, not {known[words]}" for words, count in counts.items() if count != known[words]]
    for name, text in texts.items():
        for words in known:
            text = text.replace(words, "")
        found += [f"{name}: {match.group(0)}" for match in pattern.finditer(text)]
    return found


def test_the_step_patterns_see_each_way_to_say_it():
    for text in ("git rev-parse main", "git rev-list -1 main", "git ls-remote origin", "the commit_sha field", "gh api repos/o/r/commits/main",
                 "the project's HEAD", "`git -C {project-root} log -1 --format=%H`", "git show -s", "git describe --always", "git for-each-ref",
                 "git cat-file -t main", "git merge-base a b", "git name-rev main", "gh api repos/o/r/branches/main --jq .sha",
                 "gh api repos/o/r/git/ref/heads/main", "gh api repos/o/r/git/refs/heads/main", "Fill `source_commit`.",
                 "the commit its lock file pins", "Record the commits.", "COMMIT ID"):
        assert _READS_A_COMMIT.search(text), text
    for text in ("Halt on uncommitted changes", "Uncommitted changes halt the run", "edits that are not committed", "status --porcelain", "a dirty folder", "the working tree",
                 "the working-tree", "`git -C {source_root} status --short`", "`git diff --quiet main`", "git stash list", "git ls-files -m",
                 "changes not yet committed", "local modifications", "a locally modified file", "git update-index --refresh"):
        assert _CHECKS_THE_TREE.search(text), text
    for text in ("the committed package", "`commit-dir` puts it in place", "the pre-commit gate", "git clone the repository", "`git fetch`, then log the result",
                 "gh api repos/o/r/git/trees/main", "the head of the list", "the status of the run", "a git work tree with no .git in it", "Do not modify the inventory."):
        assert not _READS_A_COMMIT.search(text) and not _CHECKS_THE_TREE.search(text), text
    # Known words are taken out, and what stands next to them is still seen.
    assert _beyond({"step": "It writes `source_commit`."}, _READS_A_COMMIT, {"It writes `source_commit`.": 1}) == []
    assert _beyond({"step": "It writes `source_commit` from HEAD."}, _READS_A_COMMIT, {"It writes `source_commit`": 1}) == ["step: HEAD"]
    # They are known as often as they stand: a new step can say the same, and one that goes takes its entry with it.
    known, step = {"Set `source_commit`": 1}, "Set `source_commit` from the clone."
    assert _beyond({"a": step, "b": step}, _READS_A_COMMIT, known) == ["'Set `source_commit`' stands 2 times, not 1"]
    assert _beyond({"a": "Set nothing."}, _READS_A_COMMIT, known) == ["'Set `source_commit`' stands 0 times, not 1"]


def test_the_docs_say_which_workflows_record_a_commit_sha():
    """Create Skill records the commit it read when it clones a remote repository. At Quick tier it records what GitHub
    gives for the default branch, after a failed clone null beside the ref it read, and for a local folder the HEAD of the
    folder's repository, read as it stands. No step of Stack Skill says which commit its provenance map holds, and its
    metadata.json has no field for one. Quick Skill records the ref it read. The README and the docs say so.

    What it reads of the skills: the sentences below, and two word lists. _CHECKS_THE_TREE runs on every text file of
    skf-create-skill and skf-create-stack-skill, on source-resolution-protocols.md and on skf-render-stack-metadata.py.
    _READS_A_COMMIT runs on skf-create-stack-skill and skf-render-stack-metadata.py, and on Create Skill's extract.md alone,
    since its other steps read commits on purpose. It fails on a new hit, until the docs follow or the words are known. It does
    not see a step that uses other words, or a change in another script of bmod-skf that the steps come to call."""
    texts = _skill_texts()
    shared, scripts = "skills/bmod-skf/scripts/shared/references/", "skills/bmod-skf/scripts/"
    protocols, render = texts[f"{shared}source-resolution-protocols.md"], texts[f"{scripts}skf-render-stack-metadata.py"]
    create = {name: text for name, text in texts.items() if name.startswith("skills/skf-create-skill/")}
    stack = {name: text for name, text in texts.items() if name.startswith("skills/skf-create-stack-skill/")}
    quick = {name: text for name, text in texts.items() if name.startswith("skills/skf-quick-skill/")}
    assert create and stack and quick
    # Create Skill: a clone, no clone, a local folder, the tags.
    access = create["skills/skf-create-skill/references/remote-source-access.md"]
    extract = create["skills/skf-create-skill/references/extract.md"]
    tree_helper = texts[f"{scripts}skf-source-tree.py"]
    unavailable = _slice(tree_helper, "def _unavailable(", "\ndef ")
    resolve = _slice(tree_helper, "\ndef resolve(args", "_unavailable_or_late(\"fetch-failed\"")
    capture = _slice(protocols, "## Source Commit Capture", "\n## ")
    for text, token in ((access, "`source_commit` ← `source_commit`"), (access, "- **`unavailable`** (exit 3): no commit could be read"),
                        (unavailable, '"source_commit"'),
                        # A failed clone keeps the ref resolve picked, and the steps read the files at it.
                        (access, "bind `source_ref` ← `source_ref` when it is not null and as **The Ref Without Git** below says otherwise, and extract with the Quick tier strategy"),
                        (access, "uv run {sourceTreeHelper} ref --brief \"{brief_path}\""),
                        (access, "Keep `{source_root}` the remote URL and `source_commit` null"),
                        (resolve, "out.update(source_ref=ref, ref_kind=kind)"),
                        *((text, "'repos/{github_repo}/git/trees/{source_ref}?recursive=1'") for text in (
                            texts[f"{shared}entry-points-by-hand.md"], create["skills/skf-create-skill/references/component-extraction.md"], protocols)),
                        (protocols, "--ref='{source_ref}'"),
                        (create["skills/skf-create-skill/references/compile.md"], "and `source_ref` (a tag, a branch or `HEAD`) from the inventory's `run`"),
                        (extract, "The Quick-tier source is read through `gh_bridge`"),
                        (extract, "its `source_ref` is `HEAD`"), (texts[f"{shared}extraction-patterns.md"], "`gh_bridge.read_file(github_repo, path, source_ref)`"),
                        (capture, '- **Local path:** `git -C "{source_root}" rev-parse HEAD`, if the path is a git repo'),
                        # Step 6 says when a file the skill used is not in that commit as it was read.
                        (create["skills/skf-create-skill/references/validate.md"], "    --check-commit \\\n"),
                        (create["skills/skf-create-skill/references/validate.md"], "one line that starts with `source-not-committed:`"),
                        (texts[f"{scripts}skf-verify-provenance-completeness.py"], 'return [f"source-not-committed: {len(changed)}'),
                        (capture, "- **Quick tier, source on github.com:** `gh api"),
                        (capture, "(not a git repo, API unavailable), set `source_commit: null`"),
                        *((texts[f"{shared}skill-sections.md"], f"[{tag}:") for tag in ("AST", "SRC", "EXT"))):
        assert token in text, token
    assert '"source_ref"' not in unavailable, "a failed clone keeps no ref: the docs say source_ref names it"
    assert _beyond({**create, **stack, "protocols": protocols, "render": render}, _CHECKS_THE_TREE) == [], _DOCS_FOLLOW
    assert _beyond({"extract": extract}, _READS_A_COMMIT, _EXTRACT_COMMIT_WORDS) == [], _DOCS_FOLLOW
    # Stack Skill: the map's field and what goes there, no field in metadata.json, the two citation forms.
    schema = stack["skills/skf-create-stack-skill/assets/provenance-map-schema.md"]
    assert '"source_commit": {"{repo_1}": "{hash_1}"' in schema and '"source_commit": null' in schema
    contract = _slice(stack["skills/skf-create-stack-skill/assets/metadata-contract.md"], "```json", "\n```\n")
    assert '"skill_type": "stack"' in contract and "source_commit" not in contract and "source_repo" not in contract
    assert _beyond({**stack, "render": render}, _READS_A_COMMIT, _STACK_COMMIT_WORDS) == [], _DOCS_FOLLOW
    assert "[from skill: {library}]" in render and '({_flat(source)}:{number})' in render
    # Quick Skill: the ref it read, no provenance map and no citation.
    assert '"source_commit": "<source_ref or empty>"' in quick["skills/skf-quick-skill/references/compile.md"]
    assert [name for name, text in quick.items() if re.search(r"provenance-map|\[(?:AST|SRC|EXT):", text)] == []

    ref_only = "holds only the tag or ref it read (empty for the default branch)"
    receipt = _slice(_read(GETTING_STARTED), "## What a skill looks like", "## Install")
    for token in ("When Create Skill clones the source repository, the skill's `metadata.json` also records the commit SHA it read.",
                  "Quick Skill writes no receipts for its exports: it records only the tag or ref it read, and nothing when it read the default branch.",
                  "A stack skill cites your project's code and installed libraries, or the skills it was composed from, and its `metadata.json` "
                  "names no commit."):
        assert token in receipt, token
    readme = _slice(_read(README), "## Verifying a Skill", "## Help SKF Improve")
    for token in ("In a skill that Create Skill compiled from a remote repository it cloned, or from a folder that git tracks, with no uncommitted "
                  "changes, you can check for yourself", "\nOther kinds of skill record less:\n",
                  f"it has no provenance map and no citations for its exports, and its `source_commit` {ref_only}",
                  "- **A stack skill:** its `metadata.json` names no repository and no commit.",
                  "- **A skill built from any other local folder:**",
                  "`source_commit` is the commit its git repository was on, or `null` outside git. Changes you had not committed are read too; "
                  "when a file the skill cites holds some, Create Skill's evidence report says so, and Update Skill's does not. A folder that git ignores, unless it is a git repository of its own, gets the "
                  "commit of the project around it, which holds none of its files.",
                  "- **A skill built from a repository that Create Skill did not clone:** its files were read from GitHub one by one. At Quick tier, they "
                  "come from the default branch, and `source_commit` is the commit GitHub gave for that branch, if it gave one. After a failed clone, they "
                  "come from the ref Create Skill resolved (the `source_ref` in `metadata.json`), or from the default branch when it resolved none, and "
                  "`source_commit` is `null`.",
                  "/verifying-a-skill/#what-each-workflow-records)"):
        assert token in readme, token
    records = _slice(_read(VERIFYING), "## What each workflow records", "\n## ")
    assert ("The audit below fits a skill that Create Skill compiled from a remote repository it cloned, or from a folder that git tracks, with no "
            "uncommitted changes.") in records
    rows = dict(re.findall(r"^\| ((?:Create|Stack|Quick) Skill[^|]*) \| (.*) \|$", records, re.M))
    for row, tokens in {
        "Create Skill, from a remote repository it cloned (Forge tier and above, and at Quick tier when the repository is on another host than "
        "GitHub)": (
            "A file and a line in the repository | The commit the files were read at",),
        "Create Skill at Quick tier, from a repository on GitHub (it clones none)": (
            "read from GitHub one by one, from the default branch, whatever version you target | The commit GitHub gave for that branch when the run asked, "
            "or `null` when it gave none",),
        "Create Skill, from a repository on GitHub it failed to clone (Forge tier and above)": (
            "read from GitHub one by one, at the ref Create Skill resolved (the `source_ref` in `metadata.json`), or from the default branch when it "
            "resolved none | `null`",),
        "Create Skill, from a local folder": (
            "which `source_repo` names | The commit the folder's git repository was on, or `null` outside git.",
            "so a cited line can come from an edit or a file that no commit holds. When that is so, the evidence report has a "
            "`source-not-committed` line under Remaining Warnings that names up to three such files. A file in a git submodule "
            "or behind a symbolic link is not checked, nor is one that git rewrites at checkout, as Git LFS does.", "A folder that git ignores inside your project, unless it is a git repository of its own, gets your project's commit, which holds "
            "none of its files"),
        "Create Skill, docs only": ("(`[EXT:...]`) | `null`",),
        "Stack Skill, from your project's code": (
            "in your own code or in a library's installed copy | Not in `metadata.json`.",
            "names the commit that was checked out when the stack was built, or `null` outside git", "In a stack that an older release built, do not rely on "
            "this field"),
        "Stack Skill, composed from other skills": ("(`[from skill: ...]`) | None",),
        "Quick Skill": ("Nothing for its exports, and it keeps no provenance map.", "Only the tag or ref Quick Skill read (empty for the default branch)"),
    }.items():
        cells = rows.pop(row, "")
        for token in tokens:
            assert token in cells, (row, token)
    assert rows == {}, "a row this test does not read"
    why = _slice(_read(DOCS / "why-skf.md"), "## How you check a citation", "\n## ")
    for token in (f"no provenance map and no citations for its exports, and its `source_commit` {ref_only}",
                  "A stack skill (SS) records no repository and no commit in its `metadata.json`",
                  "`source_commit` is `null` outside git, and only Create Skill's evidence report says when a cited file held changes you had not committed.",
                  "the commit Create Skill recorded for it (`source_commit`)",
                  "When Create Skill did not clone the repository, it read the files from GitHub one by one. At Quick tier, they come from the default "
                  "branch, and `source_commit` is the commit GitHub gave for that branch, if it gave one. After a failed clone, they come from the ref Create "
                  "Skill resolved (`source_ref`), or from the default branch when it resolved none, and `source_commit` is `null`."):
        assert token in why, token


def test_an_ignored_folder_has_the_commit_the_docs_say(tmp_path):
    """The capture is `git -C <folder> rev-parse HEAD`: in a folder the project ignores, the project's commit, which holds none
    of its files, unless the folder is a git repository of its own, whose commit holds them."""
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")

    def git(folder, *args):
        options = ["-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false"]
        return subprocess.run(["git", "-C", str(folder), *options, *args], env=env, capture_output=True, text=True, encoding="utf-8",
                              check=True).stdout.strip()

    project, plain, clone = tmp_path / "project", tmp_path / "project" / "vendor" / "plain", tmp_path / "project" / "vendor" / "clone"
    for folder in (plain, clone):
        folder.mkdir(parents=True)
        (folder / "index.js").write_text("", encoding="utf-8")
    (project / ".gitignore").write_text("vendor/\n", encoding="utf-8")
    for folder in (project, clone):
        git(folder, "init", "-q")
        git(folder, "add", ".")
        git(folder, "commit", "-q", "-m", "first")
    heads = {folder: git(folder, "rev-parse", "HEAD") for folder in (project, plain, clone)}
    assert heads[plain] == heads[project] != heads[clone]
    assert git(project, "ls-tree", "-r", "--name-only", "HEAD") == ".gitignore"
    assert git(clone, "ls-tree", "-r", "--name-only", "HEAD") == "index.js"


def test_the_docs_say_that_a_version_is_a_label_at_quick_tier():
    """At Quick tier Create Skill reads the default branch of a remote repository. A version the brief targets, which forge-auto
    sets from its pin or from the latest release, still becomes the skill's version, and nothing warns. The docs say so where
    they speak of versions and pins."""
    texts = _skill_texts()
    protocols = texts["skills/bmod-skf/scripts/shared/references/source-resolution-protocols.md"]
    auto_scope = texts["skills/skf-analyze-source/references/step-auto-scope.md"]
    for text, token in ((protocols, "A Quick-tier source on github.com reads `HEAD`."),
                        (protocols, "If `brief.target_version` is present, use it as the authoritative version for the skill. Do not warn about a "
                                    "brief-vs-source version mismatch"),
                        # A local folder is read as it stands.
                        (protocols, "When `brief.target_version` is set AND `source_repo` is a local path:"),
                        (protocols, 'Proceed with local files as-is. Set `source_ref` to `"local"`.'),
                        (auto_scope, "**For a local path (`{kind}` is `local`) when `--pin` is provided:** Emit a warning:"),
                        (auto_scope, "**For repo URLs when `--pin` is not provided (default):**"),
                        (auto_scope, '| `"tag"` | `{pinned_version}` | `{pinned_ref}` |')):
        assert token in text, token
    for page, tokens in {
        "concepts.md": ("With Create Skill at Quick tier, a version you target on GitHub is a label only, as described below.",
                        "At Quick tier, Create Skill does read the default branch of a GitHub repository, whatever version you target: the skill still carries that version, and no "
                        "warning says that its code came from the default branch."),
        "forge-auto.md": ("Without `--pin`, SKF targets a GitHub repo's latest release tag, and otherwise uses the latest commit. For a repository on "
                          "GitHub, both need Forge tier or above: at Quick tier, Create Skill reads its default branch, whatever you pin, while the skill "
                          "still carries the version of the tag you pinned, or of the latest release SKF found, and no warning says that its code came from "
                          "the default branch. A repository on another host is read through git at every tier, at the version its brief names.",),
        "workflows.md": ("- `target_version` pins a version of a remote repository, at Forge tier and above, and at Quick tier when it is on another "
                         "host than GitHub; for a GitHub repository at Quick tier, and for a local folder, it only labels the skill (see [Version Pinning](/docs/concepts.md#version-pinning)).",
                         "(add `--pin <version>` to pin a version of a GitHub repository, at Forge tier and above: see [Version "
                         "Pinning](/docs/concepts.md#version-pinning))"),
    }.items():
        for token in tokens:
            assert token in _read(DOCS / page), (page, token)


def test_each_page_keeps_the_scope_of_its_claims():
    """The parts of the scope that no wording in DISPROVED_CLAIMS can hold, since a page would lack them: a mismatch is no bug
    when a folder held uncommitted changes, forge-auto runs Create Skill, what the two metadata.json fields hold, which skills
    the README's audit describes, which mismatch CONTRIBUTING asks to report, what a draft and a composed stack name, the
    site's hero, and that Create Skill clones a remote repository when it can, and when it cannot, stops for one on another host
    than GitHub and records no commit for one on GitHub."""
    not_a_bug = "unless the skill was built from a local folder with changes you had not committed."
    for page, tokens in {
        README: (not_a_bug, "compiles it with Create Skill, then tests and exports it",
                 "describes a skill that Create Skill compiled from a repository it cloned, or from documentation pages it could fetch."),
        REPO_ROOT / "CONTRIBUTING.md": (
            "in a skill that Create Skill compiled from a remote repository doesn't resolve to the claimed line at the claimed commit",
            "first check that the folder held no uncommitted changes, since nothing in the skill says that it did."),
        DOCS / "bmad-synergy.md": ("(a Quick Skill draft names the repository, and a stack composed from skills names those skills)",),
        DOCS / "how-it-works.md": ("That path also reads a remote repository at one commit when it can clone it, and records that commit; at Quick "
                                   "tier it does so only for a repository on another host than GitHub.",),
        SKILL_MODEL: ("when Create Skill cannot clone a repository on GitHub (it stops for one on another host)",),
        DOCS / "why-skf.md": (not_a_bug,),
        DOCS / "index.md": ("It scopes the skill, compiles it with Create Skill, tests it and exports it",
                            "Instructions for your AI, built from real source code and docs you can check them against.",
                            f"{TAGLINE_COMMIT} At Forge tier and above, and at Quick tier from another host than GitHub, Create Skill clones a "
                            "remote repository when it can.\n"),
        DOCS / "examples.md": ("its draft has no citations for its exports.",),
        VERIFYING: (not_a_bug, "- `source_commit`: the commit SHA Create Skill recorded for the source ([what it says about each kind of source]"
                    "(#what-each-workflow-records))", "- `source_repo`: the source repository, or the local folder",
                    "records the commit the folder's git repository is on, or `null` outside git, without checking for uncommitted changes.",
                    "When it cannot read a GitHub repository into a checkout, it reads the files from GitHub one by one and records `null`: see "
                    "[What each workflow records](#what-each-workflow-records). When it cannot read a repository on another host, it stops.",
                    "| What commit was the source at? | `skills/{name}/{version}/{name}/metadata.json` → `source_commit` (see [What each workflow "
                    "records](#what-each-workflow-records)) |"),
    }.items():
        for token in tokens:
            assert token in _read(page), (page.name, token)


def _plain(text: str, marks: str = "*") -> str:
    """The text on one line, without the marks and the underscores of emphasis. One inside a name, as in `source_commit`,
    stays."""
    return " ".join(re.sub(rf"[{marks}]|(?<!\w)_|_(?!\w)", "", text).split())


# The one sentence with which a tagline may speak of a commit: it is true for each row of the table in Verifying a Skill.
# TAGLINE_CITES is the model of one that says exports cite their source. A new true sentence is added here on purpose.
TAGLINE_COMMIT = "When Create Skill clones the source repository, the skill also records the commit it read."
TAGLINE_CITES = "In a skill compiled with Create Skill, almost every documented export cites its source."
TAGLINE_ADVICE = (f"A tagline speaks of a commit in these words only: {TAGLINE_COMMIT!r} To say that exports cite their source, follow this one: "
                  f"{TAGLINE_CITES!r} It names Create Skill and no other workflow, and says 'almost every'. What a Quick Skill draft or a stack "
                  "skill lacks is true too, but belongs further down the page.")
_A_COMMIT = re.compile(r"(?<![^\W_])(?:commit(?:s|ted)?|shas?|revisions?|pin(?:s|ned)?|hash(?:es)?|tags?|snapshots?|(?-i:HEAD))(?![^\W_])", re.I)
_CITES_ITS_SOURCE = re.compile(r"\b(?:cit(?:e|es|ed|ing)|(?<!check a )citations?|receipts?|file:line|files? and lines?"
                               # A line to copy into a terminal is no line of a source.
                               r"|(?<!copy )(?<!paste )(?<!run )(?<!add )(?<!type )(?<!enter )(?:an?|the|its|exact) lines?|(?:link(?:s|ed)?|point(?:s|ed)?|trac(?:e|es|ed|eable)|tied|anchored) (?:back|to))\b", re.I)
_CITES_ELSEWHERE = re.compile(r"\b(?:(?:quick|stack) skills?|QS|SS|forge-quick|capstones?|other workflows?)\b", re.I)


def _tagline_faults(text: str) -> list[str]:
    """Each sentence of a tagline that promises more than every skill keeps: one that speaks of a commit and is not
    TAGLINE_COMMIT, or one that says exports cite their source and does not name Create Skill alone or say "almost
    every". "Check a citation" invites, and promises nothing. The three patterns are word lists: a promise in other words
    passes."""
    return [sentence for sentence in re.split(r"(?<=[.!?])\s+", _plain(text, "*`"))
            if (_A_COMMIT.search(sentence) and sentence != TAGLINE_COMMIT)
            or (_CITES_ITS_SOURCE.search(sentence) and not (
                "Create Skill" in sentence and "almost every" in sentence.lower() and not _CITES_ELSEWHERE.search(sentence)))]


def test_no_tagline_promises_a_commit_or_a_citation_for_every_skill():
    """A Quick Skill draft has no citations for its exports, a stack skill cites other places, and what a skill records of a
    commit depends on its workflow and its source (test_the_docs_say_which_workflows_record_a_commit_sha). So the taglines of the README and the site, the site's description and
    the first lines of CONTRIBUTING speak of a commit in one sentence only, and say whose exports cite their source."""
    for wrong in (
            # Taglines before this check, and a commit under other names.
            "The exports a skill documents link back to their upstream: a specific `file:line` at a pinned commit.",
            "Instructions for your AI that cite their source: a file and line at a pinned commit, or a documentation URL.",
            "When the source is in git, the skill records its commit too.",
            *(f"Every skill is built {what}." for what in ("at a commit", "from commits", "from committed code", "at a SHA", "from SHAs", "at one revision",
                                                           "from known revisions", "from a pinned source", "from source it pins", "on a pin",
                                                           "at a git hash", "from hashes", "at its source's HEAD", "at a tag", "from tags",
                                                           "from an upstream snapshot", "from snapshots")),
            TAGLINE_COMMIT.upper(), "Every skill records the tag it was built from.", "Every skill is anchored to the exact upstream snapshot.",
            "Every skill records its `source_commit`.", f"{TAGLINE_CITES} Every skill records its `source_commit`.",
            f"{TAGLINE_CITES} Every skill records its commit too.", f"{TAGLINE_COMMIT} So every skill has a commit.",
            # Exports that cite, with no scope or half of one.
            *(f"Its exports {do} their source." for do in ("cite", "cited", "are citing")), "Each export cites its source.",
            *(f"Its exports {verb} {where} their source." for where in ("to", "back to") for verb in (
                "link", "links", "are linked", "point", "points", "are pointed", "trace", "traces", "are traced", "are traceable")),
            *(f"Each export has {what}." for what in ("a citation", "citations", "a receipt", "receipts", "a file:line", "a file and line",
                                                      "a file and a line", "a file and the line", "files and lines", "a `file` and a `line`")),
            "In a skill compiled with Create Skill, every documented export cites its source.",
            "In a skill, almost every documented export cites its source.", "Create Skill almost always cites every export.",
            "Each export is tied to its source.", "Each export is anchored to its source.", "Instructions for your AI, each tied to a line of real source code.",
            *(f"Each export names {line} it came from." for line in ("the line", "a line", "an exact line", "its line", "the exact lines")),
            # Another workflow beside Create Skill, before it or after it.
            *(TAGLINE_CITES.replace("Create Skill", names) for names in (
                "Create Skill or Quick Skill", "Stack Skill or Create Skill", "Create Skill, Quick Skill or Stack Skill", "Create Skill (or QS)",
                "Create Skill or SS", "Create Skill or forge-quick", "Create Skill or a campaign's capstone", "Create Skill (or one of the capstones)")),
            f"{TAGLINE_CITES[:-1]}, and so does every other workflow's skill.", f"{TAGLINE_CITES[:-1]}, as in other workflows.",
            "In stack skills and what Create Skill writes, almost every export cites its source.",
            "In quick skills and what Create Skill writes, almost every export cites its source."):
        assert _tagline_faults(wrong), wrong
    for true in (TAGLINE_CITES, TAGLINE_COMMIT, f"{TAGLINE_CITES} {TAGLINE_COMMIT}", f"_{TAGLINE_CITES}_ **{TAGLINE_COMMIT}**",
                 "Instructions for your AI, built from source code and docs.", "Head to the docs to see how.",
                 "Create Skill cites the file and line, or the documentation URL, for almost every export it documents.",
                 "Almost every documented export cites its source in a skill compiled with Create Skill.", "Install it with one line in a terminal.",
                 "Copy a line into your terminal to install it.", "Paste the line below into your terminal.", "Run the line below to install it.",
                 "Type the line below into your terminal to install it.", "Enter the line below in a terminal.",
                 "Check a citation yourself, in three steps."):
        assert _tagline_faults(true) == [], true
    front = yaml.safe_load(_read(DOCS / "index.md").split("---\n")[1])
    readme, contributing = _paragraph(_read(README), "_Skill Forge analyzes"), _paragraph(_read(REPO_ROOT / "CONTRIBUTING.md"), "SKF turns code and docs")
    for name, text in {"README": readme, "site": front["hero"]["tagline"], "site description": front["description"],
                       "CONTRIBUTING": contributing}.items():
        assert _tagline_faults(text) == [], f"{name}: {TAGLINE_ADVICE}"
    assert len(front["hero"]["tagline"]) <= 100, "the hero is one short line: keep it to 100 characters"
    assert len(front["description"]) <= 160, "a search result cuts a longer description: keep it to 160 characters"
    for text in (readme, contributing):
        assert "In a skill compiled with Create Skill, almost every documented export cites" in text, TAGLINE_ADVICE
    assert readme.endswith(f"{TAGLINE_COMMIT}_"), TAGLINE_ADVICE


# Claims the public pages made and a reader could disprove, in lower case with single spaces and no emphasis marks. A
# page that needs one of these strings for another purpose rewords it: the wording is what is kept out.
DISPROVED_CLAIMS = (
    # Nothing is made up, and everything is proven.
    "nothing is made up", "we don't make it up", "provably true", "zero hallucination",
    # Each instruction or claim has a source.
    "every instruction cites", "every instruction carries", "every instruction links", "every instruction traces",
    "every instruction tied to", "every instruction in a skill", "every instruction in the body",
    "every instruction your ai reads", "every claim in a generated skill", "confidence level of every claim",
    "each claim your agent reads", "every function signature, parameter type, and usage pattern",
    "only includes what it can cite", "only content without a citation", "it leaves the instruction out",
    "it doesn't include the instruction", "everything else traces back to this commit",
    # Each export or map entry has one: almost every one does (EVERY_EXPORT_CITES holds the other wordings).
    "the documented exports do", "pick any export a skill documents", "each export that a skill", "symbol. every entry carries", "any export's citation",
    # An installed skill has all the files the audit reads: the skills CLI leaves metadata.json out.
    "start from the skill's own files", "every skill ships a `metadata.json`",
    # The check, or a verified skill, takes a minute.
    "in 60 seconds", "in under 60 seconds", "three steps, 60 seconds", "60-second audit", "falsify any citation",
    "any symbol in any skf-compiled skill",
    "prove it in under a minute", "exists in under a minute", "verified skill in under a minute",
    "one command. one verified skill",
    # What the project does with a bug report is not automatic.
    "skf will republish the skill",
    # Each skill has a commit, and a stack skill one for each repository, or its exports cite one.
    "line at a pinned commit", "`file:line` at a pinned commit", "ast + pinned commit", "a line at one commit", "structure at the pinned commit",
    "back to an upstream commit", "to upstream repo commits", "when the source is in git", "the skill records its commit", "records the exact commit it read",
    "the exact commit each skill is built from", "every skill records the exact version", "a skill and its citations describe one commit",
    "citations always describe one commit", "below are read at this commit", "lists them per repository", "stack skill one per repository",
    "one commit per repository", "look up a stack skill's commits", "trace to library repos",
    "`metadata.json` records the commit sha", "the exact commit sha the skill was compiled from",
    # Each skill's exports cite their source, whichever workflow wrote it.
    "with create skill or stack skill, almost", "documented exports cite", "documented exports in the body cite", "exports it documents come",
    "what it extracts cites", "each instruction to its source", "each instruction cites", "with citations to real source code",
    "instructions with citations", "frozen with citations", "line of a compiled skill has a citation", "any export a skill cites", "tracing any export",
    "where each documented symbol came from", "machine-readable provenance for every skill", "always bugs",
    # Some instructions of a Quick Skill draft have a citation, or it is the one kind of skill that lacks them.
    "no receipt on each instruction", "no citation on each instruction", "per-line receipts", "quick skill (qs) is the exception",
    "quick skill (`@ferris qs`) is the exception", "skills compiled at the quick tier",
    # Create Skill reads the tag of the version at each tier, and each skill has both files, with or without Export Skill.
    "git tag and clones from it", "locked to that exact api surface", "every skill ships two files", "every skill skf compiles ships", "every skill generates both", "every skill is shipped",
    # An editor's built-in context knows the project's own code.
    "uses generic training data, not your project",
)
DISPROVED_ADVICE = ("These words are kept out of the public pages wherever they stand, in a denial, a quotation or a code block too. Say a true sentence "
                    "in other words: 'almost every documented export' and 'in a skill compiled with Create Skill' for a citation, "
                    f"{TAGLINE_COMMIT!r} word for word for a commit, 'names no commit' or 'no citations for its exports' for what a skill lacks.")
# Each documented export cites its source, in other words. "Not all exports cite one", "almost every export does", "if
# each export cites one" and "checks that each export has one" say something else.
EVERY_EXPORT_CITES = re.compile(
    r"(?<!almost )(?<!nearly )(?<!not )(?<!if )(?<!whether )(?<!check that )(?<!checks that )"
    r"\b(?:each|every|any|all)(?: of)?(?: the)? (?:documented )?(?:exports?|symbols?)"
    r"(?: (?:that )?(?:a|the|your) skill documents| (?:that )?it documents)?(?: in the body)?"
    r" (?:cites?\b|comes? from\b|(?:is |are )?(?:tied|traceable) to\b|(?:links?|points?|traces?)(?: back)? to\b"
    r"|(?:carr(?:y|ies)|has|have|comes? with)\b[^.]{0,30}\b(?:citations?|receipts?|sources?|provenance|file and)\b)")
# A reader checks a citation in a minute, in other words, with the time first or last. Quick Skill's draft is that fast,
# and the health check is no check of a citation.
_CHECK = r"\b(?:trac|check|audit|verif|falsif|prov|confirm)"
_A_CHECK = r"(?<!health )" + _CHECK + r"(?:e|es|ing|s|y|ies|ying)?\b"
_IN_A_MINUTE = r"\b(?:in|within|takes?|under)(?: less than)? (?:(?:a|one) minute|(?:60|sixty) seconds)\b"
_SAME_CLAUSE = r"(?:(?!quick skill)[^.;]|\.(?=\S))"
CHECKED_IN_A_MINUTE = re.compile(f"{_A_CHECK}{_SAME_CLAUSE}{{0,80}}?{_IN_A_MINUTE}"
                                 f"|(?<!health check ){_IN_A_MINUTE},? (?:to|(?:you|anyone|a reader) can) {_A_CHECK}")
# The same in seconds or in about a minute. An install or a step can be that fast, and "checks the interval in seconds"
# names a unit, so the check is one of a citation: the words stand next to each other. "Trace
# it" and "tracing" speak of one too.
_CHECKED = _CHECK + r"(?:e|es|ed|en|ing|s|y|ies|ied|ying)?\b"
_SOON = (r"\b(?:in|within|takes?|under)(?: (?:just|only|about|roughly|under|less than|a few))*"
         r" (?:seconds|(?:a|one|1) minute|(?:60|sixty) seconds)\b")
_A_CITATION = (r"(?:(?:a|an|any|one|each|every|the|its|your|all) )?(?:[\w-]+ )?"
               r"(?:citations?|receipts?|(?:back )?to its source(?: line)?)")
_A_TRACE = r"\btrac(?:e it|ing(?: it)?)"
CHECKED_SOON = re.compile(f"(?:{_CHECKED} {_A_CITATION}(?: yourself| in `[^`]+`)?|{_A_TRACE}) {_SOON}"
                          f"|\\b(?:citations?|receipts?) (?:can be|is|are) {_CHECKED} {_SOON}"
                          f"|\\b(?:citations?|receipts?) {_SOON} to {_CHECKED}"
                          f"|{_SOON},? (?:to|(?:you|anyone|a reader) can) (?:{_CHECKED} {_A_CITATION}|{_A_TRACE})")


def _disproved_claims(text: str) -> list[str]:
    """The disproved claims the text makes, whatever its line breaks, letter case and emphasis marks."""
    flat = _plain(text).lower()
    return [stale for stale in DISPROVED_CLAIMS if stale in flat] + [
        match.group(0) for pattern in (EVERY_EXPORT_CITES, CHECKED_IN_A_MINUTE, CHECKED_SOON)
        for match in pattern.finditer(flat)]


def _public_pages() -> dict[str, str]:
    return {path.relative_to(REPO_ROOT).as_posix(): _read(path)
            for path in (README, REPO_ROOT / "CONTRIBUTING.md", *sorted(DOCS.glob("*.md")))}


# Products an approach could be named after, and a rules file, which names one. A page may list a platform SKF supports anywhere
# else, a table that compares nothing included.
_PRODUCT = re.compile(r"\b(?:copilot|cursor|windsurf|cline|codeium|tabnine|context7)\b|\.\w+rules\b", re.I)


def _compared(text: str) -> list[list[str]]:
    """For each table that sets approaches beside Skill Forge, its header and the first cell of each row: the approaches stand in
    the one or in the other."""
    tables = []
    for table in re.findall(r"(?:^\|.*\n?)+", text, re.M):
        rows = [[_plain(cell) for cell in re.split(r"(?<!\\)\|", line.strip()[1:-1])] for line in table.splitlines()]
        cells = [*rows[0], *(row[0] for row in rows[1:])]
        if "Skill Forge" in cells:
            tables.append(cells)
    return tables


def test_a_comparison_names_an_approach_and_no_product():
    by_row = "| Approach | Good at |\n|---|---|\n| {} | Zero setup |\n| **Skill Forge** | Citations |\n"
    by_column = "| | **Skill Forge** | {} |\n|---|---|---|\n| Cost | zero | zero |\n"
    for table in (by_row, by_column):
        for named in ("IDE built-in context (Copilot, Cursor)", "IDE built-in context (Cursor, Copilot)", "IDE built-in context (GitHub Copilot)",
                      "Hand-edited `.cursorrules`", "Hand-edited `.windsurfrules`", "Cursor", "Windsurf", "Cline", "Codeium", "Tabnine", "Context7", "Hand-edited `.airules`"):
            assert any(_PRODUCT.search(cell) for cells in _compared(f"Text.\n\n{table.format(named)}\nMore.") for cell in cells), (table, named)
        for approach in ("IDE built-in context", "Hand-edited rules files", "MCP doc servers", "Skill scaffolding (`npx skills init`)", "Cursory reading of the docs"):
            assert [_PRODUCT.findall(" ".join(cells)) for cells in _compared(table.format(approach))] == [[]], (table, approach)
    # A platform outside a comparison, and in another cell of one, may be named.
    assert _compared("It works in Cursor.\n\n| Platform | File |\n|---|---|\n| Cursor | `.cursorrules` |\n") == []
    assert not any("Cursor" in cell for cells in _compared(by_row.format("RAG").replace("Citations", "Works in Cursor")) for cell in cells)
    tables = {name: _compared(text) for name, text in _public_pages().items()}
    assert {name for name, found in tables.items() if found} >= {"README.md", "docs/index.md", "docs/why-skf.md"}, "a comparison table this test no longer finds"
    for name, found in tables.items():
        assert [cell for cells in found for cell in cells if _PRODUCT.search(cell)] == [], f"{name}: name the approach, not the product"


SKILL_TEXTS = {".md", ".toml", ".py", ".json", ".yaml", ".txt", ".csv"}


def _skill_texts() -> dict[str, str]:
    """Each text file of the skills: instructions, settings, scripts and data."""
    return {path.relative_to(REPO_ROOT).as_posix(): _read(path) for path in sorted(SRC.rglob("*"))
            if path.is_file() and path.suffix in SKILL_TEXTS}


def test_the_skill_texts_are_every_file_a_skill_ships():
    """The tests below read the skills' scripts and data too, so a file type the skills gain is added to SKILL_TEXTS."""
    shipped = {path.suffix for path in SRC.rglob("*")
               if path.is_file() and "__pycache__" not in path.parts and path.name not in {".gitkeep", ".DS_Store"}}
    assert shipped == SKILL_TEXTS
    assert {"skills/bmod-skf/scripts/skf-preflight.py", "skills/skf-export-skill/SKILL.md"} <= set(_skill_texts())


def _command_lines(pattern: re.Pattern, words: tuple[str, ...], text: str):
    """(match, text) of what the pattern finds around each line that holds one of the words, read with the line before
    and the line after it. A command split over lines that end in a backslash is one line. The patterns look behind each
    character, which is slow on the megabytes of the skills' scripts."""
    lines = ["", *re.sub(r"\\\n\s*", " ", text).split("\n"), ""]
    for before, line, after in zip(lines, lines[1:], lines[2:]):
        if any(word in line.lower() for word in words):
            around = f"{before}\n{line}\n{after}"
            yield from ((match, around) for match in pattern.finditer(around))


def test_the_docs_claim_only_what_a_reader_can_check():
    """Almost every documented export cites its source, but overviews and notes may cite none, and a skill can pass its
    test with a wrong sentence in it: README, CONTRIBUTING and the docs hold none of the wordings in DISPROVED_CLAIMS,
    EVERY_EXPORT_CITES, CHECKED_IN_A_MINUTE and CHECKED_SOON, and the README's oh-my-skills paragraph links the scores
    and copies none, since they age."""
    times = [f"{start} {amount}" for start in ("in", "within", "in just", "in only", "in about", "in roughly", "in under", "in less than")
             for amount in ("a minute", "one minute", "1 minute", "60 seconds", "sixty seconds")]
    checks = ("trace", "traces", "tracing", "check", "checks", "checking", "audit", "verify", "verifies", "verifying", "falsify", "prove", "confirm")
    checked = ("traced", "checked", "audited", "verified", "falsified", "proven", "confirmed")
    for claim in (*(f"You can trace a citation {time}." for time in times), *(f"{check} it under one minute" for check in checks),
                  *(f"{check} a citation in seconds" for check in checks), *(f"A citation can be {done} in seconds." for done in checked),
                  *(f"Trace {each} hand-picked citation in seconds." for each in ("a", "any", "one", "each", "every", "the", "its", "your", "all")),
                  *(f"Tracing {what} takes seconds." for what in ("a receipt", "receipts", "each export citation", "an export back to its source",
                                                                  "any export to its source line")),
                  *(f"{all_of} exports cite a source" for all_of in ("Each of the", "Every one: any", "All of the", "All the", "All")),
                  *(f"Every export {has} a file and a line" for has in ("carries", "has", "comes with")),
                  *(f"All exports {have} {what}" for have in ("carry", "have", "come with")
                    for what in ("a citation", "citations", "a receipt", "receipts", "a source", "sources", "provenance")),
                  *(f"Every symbol {does} its source" for does in ("cites", "comes from", "is tied to", "tied to", "is traceable to", "links to",
                                                                   "links back to", "points to", "traces back to")),
                  "All symbols are tied to a line", "All exports link to it", "All exports point to it", "All exports trace to it",
                  "All exports come from a file", "Every export the skill documents cites it", "Every export that it documents cites it",
                  "Every export it documents cites it", "Every export that your skill documents cites it",
                  "Tracing takes about a minute.", "Tracing it takes seconds.", "Anyone can trace it in seconds.",
                  "In about a minute, you can trace it.", "Traces take a minute.", "It takes a minute to check a citation.",
                  "In a minute, you can check it.", "Check it within a minute.", "It takes 60 seconds to check it.", "It takes sixty seconds to check it.",
                  "In a minute, a reader can check it.", "In a minute anyone can check it.", "It takes less than a minute to check it.",
                  "You can check a citation in seconds.", "You can check `SKILL.md` in a minute.", "Check a citation in seconds.",
                  "A reader checks a citation in seconds.", "Citations can be verified within seconds.", "It takes seconds to check a citation.",
                  "Audits of all citations take seconds: checking your citations takes only seconds.", "Audit any citation in just a few seconds.",
                  "In seconds, you can check a citation.", "In seconds anyone can trace a citation.", "In seconds, a reader can verify its citations.",
                  "A citation takes roughly a minute to check.", "Citations take seconds to check.", "A receipt takes seconds to check.",
                  "Receipts take a few seconds to check.", "Each citation is checked in seconds.", "Citations are verified under a minute.",
                  "A receipt can be checked in seconds.", "Receipts are checked in seconds.", "Check a citation yourself in seconds.",
                  "Check a citation in `SKILL.md` in seconds.", "Each export can be traced to its source in seconds.",
                  # What the pages said before they told the workflows apart.
                  "A file and line at a pinned commit, or a documentation URL.", "A `file:line` at a pinned commit when source is available.",
                  "AST + pinned commit (or pinned doc URL)", "The citation names a file and a line at one commit, or a documentation page.",
                  "Extracted from the code's structure at the pinned commit.", "How to trace an export back to an upstream commit.",
                  "It points to upstream repo commits, files, and line ranges.", "When the source is in git, its commit is on record.",
                  "And the skill records its commit too.", "That path records the exact commit it read.", "It records the exact commit each skill is built from.",
                  "Every skill records the exact version (or commit) of its source.", "SKF checks that a skill and its citations describe one commit.",
                  "Its citations always describe one commit.", "The files and lines below are read at this commit.",
                  "A stack skill lists them per repository in its provenance map.", "Create Skill records the commit, and Stack Skill one per repository.",
                  "`source_commit` lists one commit per repository.", "When it does not, you cannot look up a stack skill's commits.",
                  "Component references trace to library repos.",
                  "In a skill compiled with Create Skill or Stack Skill, almost every documented export carries a citation.",
                  "Documented exports cite upstream.", "Documented exports in the body cite their source.", "The exports it documents come with a receipt.",
                  "What it extracts cites where it came from.", "The tags trace each instruction to its source.",
                  "`SKILL.md`: the compiled skill, where each instruction cites the source it came from.", "The instructions, with citations to real source code.",
                  "It compiles it into instructions with citations.", "SKF skills are a workflow's output, *frozen with citations*.",
                  "Not every line of a compiled skill has a citation.", "Pick any export a skill cites.", "Audit a skill by tracing any export it cites.",
                  "`provenance-map.json` (where each documented symbol came from)", "Machine-readable provenance for every skill:",
                  "**Provenance failures are always bugs.**", "A draft with no receipt on each instruction.", "A draft with no citation on each instruction.",
                  "Quick Skill output carries no per-line receipts.", "Quick Skill (QS) is the exception.", "Quick Skill (`@Ferris QS`) is the exception:",
                  "Skills compiled at the Quick tier still cite their sources.", "SKF finds the matching git tag and clones from it.",
                  "With `--pin`, the skill is locked to that exact API surface.",
                  "**Every skill ships two files:**", "Every skill SKF compiles ships as two files.", "Every skill generates both:",
                  "This is why every skill is shipped as both.", "Uses generic training data, not your project's specific integration patterns",
                  "The skill's `metadata.json` records the commit SHA those lines were read at.", "Every `metadata.json` records the commit SHA.",
                  "`source_commit`: the exact commit SHA the skill was compiled from", "Its `source_commit` is the exact commit SHA the skill was compiled from.",
                  "Nothing is made up.", "Nothing is *made up*.", "_Nothing_ is _made_ up.", "**Nothing** is\nmade up.", "Checked in 60 seconds.",
                  "Every export a skill documents cites a file and a line.", "Each documented export in the body cites its source",
                  "every documented export carries a citation", "All the exports have a receipt.",
                  "Each export a skill documents links back to its upstream", "where each documented export comes from",
                  "You can trace it to the exact line of upstream source in under a minute.",
                  "In under a minute, you can check a citation in `SKILL.md`.", "An audit takes a minute: checking is easy."):
        assert _disproved_claims(claim), claim
    for true in ("Not all exports cite a source: overviews may cite none.", "Nearly every export cites its source.",
                 "If each export cites its source, Test Skill passes.", "Ask whether every export cites a source; most do.",
                 "Test Skill checks that each export has a citation and reports the ones that do not.",
                 "Check that each export has a citation.", "Each export has a name. Its source is the file.",
                 "Quick Skill generates a skill in under a minute; check it before you use it.",
                 "Quick Skill is cheap insurance: it takes under a minute and you can check its draft later.",
                 "Check the draft that Quick Skill writes in under a minute.", "The health check takes a minute.",
                 "The health check takes a minute to verify the install.", "The health check takes about a minute to verify the install.",
                 "The health check verifies the install within seconds.", "The health check waits 60 seconds before it gives up.",
                 *(f"The script checks the {what} in seconds." for what in ("interval", "delay", "duration", "timeout", "time", "limit",
                                                                            "citation timeout", "timeout per citation", "age of a citation")),
                 "Check the delay in seconds.", "It can check the time limit, in seconds.", "It checks how long a run took, in seconds.",
                 "Timeouts are checked and given in seconds.", "The verify step finishes in seconds.",
                 "Confirm the prompt, and the install finishes in seconds.", "Verify a citation, and the export finishes in seconds.",
                 "The CI checks run in about a minute.", "An audit of the whole skill takes about a minute.", "The brief is checked in a minute.",
                 "In seconds, you can check the install.", "It takes roughly a minute to verify the install.",
                 "Check the brief; a draft takes a minute.", "Check the brief; in seconds a draft is there.",
                 "You can check the time each step takes. It is written in seconds.", "Check the brief. A draft takes a minute.",
                 "Almost every documented export carries a citation.", "Each export has its own confidence label.", TAGLINE_CITES, TAGLINE_COMMIT,
                 "A stack skill's `metadata.json` names no commit.", "A Quick Skill draft has no citations for its exports.",
                 "Test Skill compares the signature of each documented export with the source.",
                 "Add a provenance map entry for each documented export the map lacks.",
                 "Quick Skill generates a skill in under a minute. Check it before you use it."):
        assert _disproved_claims(true) == [], true
    pages = _public_pages()
    for name, text in pages.items():
        assert _disproved_claims(text) == [], f"{name}: {DISPROVED_ADVICE}"
    intro = _slice(pages["docs/verifying-a-skill.md"], "**Don't take a skill's word for it.**", "## The three-step audit")
    for token in ("In a skill compiled with Create Skill, almost every documented export carries a citation: a file and a line for a skill "
                  "built from source", "When Create Skill clones the source repository, the skill's `metadata.json` also records the commit it read.",
                  "or a documentation URL (`[EXT:...]`) for a docs-only one",
                  "It does not show that each sentence about that export is right, and not every sentence has one.",
                  "A skill can pass that test and still hold a wrong sentence"):
        assert token in intro, token
    reference = _paragraph(pages["README.md"], "**Reference output: [oh-my-skills]")
    assert "https://github.com/armelhbobdad/oh-my-skills#the-four-skills-pinned" in reference
    assert "A strict test can score under 100%" in reference
    assert re.findall(r"\d+(?:\.\d+)?\s*(?:%|percent)", reference.replace("score under 100%", "")) == []


def test_the_audit_starts_where_the_files_are():
    """The skills CLI copies a skill without its metadata.json (1.10.1 and 1.13.1 leave that name out), and the provenance
    map never leaves the forge folder. So the README, "Why Skill Forge?" and Verifying a Skill send a reader who
    installed a skill to the place it came from. The CLI records that place in a lock file: the project's
    skills-lock.json, or for a global install `~/.agents/.skill-lock.json`, which XDG_STATE_HOME moves (1.13.1). A skill
    installed from a folder on disk has that folder as its `source` and no `skillPath`."""
    readme = _slice(_read(README), "## Verifying a Skill", "For docs-only skills")
    steps = re.findall(r"^\d\. (.*)$", readme, re.M)
    assert len(steps) == 3, steps
    assert steps[0].startswith("**Open the skill's `metadata.json`** (next to the `SKILL.md` in that folder)"), steps
    assert steps[1].startswith("**Find the export's citation** in `SKILL.md` or a file in `references/`"), steps
    assert steps[2].endswith("The signature in the skill should match the one you're reading."), steps
    for token in ("Start in the skill's original folder, not in an installed copy: `npx skills add` does not copy `metadata.json`",
                  "For a skill you installed, it is in the repository, or the folder on your disk, that you installed it from.",
                  "in your project's `skills-lock.json`, or for a global install in `~/.agents/.skill-lock.json` (by default).",
                  "It is not in the skill's folder", "for a skill you installed only when its repository shares it",
                  "Almost every export has a file and a line there, not all"):
        assert token in readme, token
    why = _slice(_read(DOCS / "why-skf.md"), "## How you check a citation", "\n## ")
    for token in ("`npx skills add` does not copy it into your project, so for a skill you installed, open it in the "
                  "repository you installed the skill from.",
                  "2. Find the export's citation in `SKILL.md` or a file in `references/`: it names the file and line.",
                  "for a skill you installed only when its repository shares that folder",
                  "the citations are `[EXT:{url}]` instead of a file and line"):
        assert token in why, token
    first = _slice(_read(VERIFYING), "### 1. Open the skill's `metadata.json`", "### 2.")
    for token in ("in `skills/{name}/{version}/{name}/` by default.",
                  "`npx skills add` does not copy that file, so an installed skill has none: open it where you installed the skill from.",
                  "- **Installed in a project:** `skills-lock.json` in the project.",
                  "- **Installed globally:** `~/.agents/.skill-lock.json`, or `$XDG_STATE_HOME/skills/.skill-lock.json` when that "
                  "variable is set.",
                  "`source` is the repository and `skillPath` is the path of the `SKILL.md` in it.",
                  "from a folder on your disk, `source` is that folder and there is no `skillPath`.",
                  "Note two fields of `metadata.json`:\n\n- `source_commit`:"):
        assert token in first, token


# A command that a sentence tells a person to run: the skills CLI's `remove`, or its short forms `rm` and `r`.
TOLD_TO_REMOVE = re.compile(r"""(?:(?<!not )(?<!n't )(?<!never )\b(?:run|use|try|with)\s+|:\s*)`?(?:[\w-]+\s+){0,3}["']?skills(?:@\S+)?["']?"""
                            r"""\s+(?:remove|rm|r)\b""", re.I)
# What says that the command is for a global install, and not only that there is such a thing.
FOR_A_GLOBAL_INSTALL = re.compile(r"(?<!not )\b(?:for|on|remove) (?:(?:a|the|your|each|any) )?global\b"
                                  r"|\binstalled (?:\w+ ){0,3}globally\b|\bglobally installed\b|\bglobal installs?:", re.I)


def _is_a_skill_lock_file(path: str) -> bool:
    """Whether the skills CLI writes a lock file there (1.13.1). A project's is skills-lock.json, in any folder but the
    home folder and a hidden one. The global one is .skill-lock.json, in `~/.agents` or, when XDG_STATE_HOME is set, in
    `skills` there: `~/.local/state` is that variable's usual value. `$HOME` is `~`, `${...}` is `$...`, and a file name
    alone is fine, as in a Windows path."""
    folder, _, name = re.sub(r"\$\{(\w+)\}", r"$\1", path).rpartition("/")
    folder = re.sub(r"^\$HOME\b", "~", folder)
    if name == "skills-lock.json":
        return folder != "~" and not re.search(r"(?:^|/)\.\w|\$XDG_STATE_HOME", folder)
    return name == ".skill-lock.json" and folder in {"", "~/.agents", "$XDG_STATE_HOME/skills", "~/.local/state/skills"}


def _install_faults(text: str) -> list[str]:
    """Each path of a skill lock file that is not one, whatever quotes, emphasis or link marks stand around it, and each
    sentence that tells a person to run `remove` for a global install and names no `-g`."""
    return [path for path in re.findall(r"[\w.~${}/-]*skills?-lock\.json", text) if not _is_a_skill_lock_file(path)] + [
        sentence for sentence in re.split(r"[.!?](?=\s)|\n\s*\n", text) if TOLD_TO_REMOVE.search(sentence)
        and FOR_A_GLOBAL_INSTALL.search(sentence) and not re.search(r"(?<![\w-])(?:-g|--global)\b", sentence)]


def test_every_page_and_step_names_a_real_skill_lock_file_and_removes_a_global_copy_with_its_flag():
    """The tests of the audit and of an official rename pin exact sentences. This one reads every other sentence for two
    things: a skill lock file is one the skills CLI writes, in a spelling _is_a_skill_lock_file takes, and a sentence
    that tells a person to run its `remove`, `rm` or `r` for a global install names `-g`, without which it finds nothing
    (1.13.1). No test reads other sentences for what `update` does."""
    for wrong in ("It is in `~/.skills-lock.json`.", "It is in `~/.agents/skill-lock.json`.", "See $XDG_STATE_HOME/.skill-lock.json",
                  "It is in `~/.agents/skills-lock.json`.", "It is in `~/skills-lock.json`.", "It is in `$HOME/skills-lock.json`.",
                  "It is in `.claude/skills-lock.json`.", "It is in `~/.my-cli/skills-lock.json`.", "It is in `$XDG_STATE_HOME/skills/skills-lock.json`.",
                  "It is in `${XDG_STATE_HOME}/skills-lock.json`.", "It is in `~/.agent/.skill-lock.json`.",
                  "People who installed it globally run `npx skills@~1.13.1 remove x`.", "Global installs: `skills remove x-g`.",
                  "Run `skills remove x` (`-p` for a global install).", 'For a global install, run `npx "skills@~1.13.1" remove x`.',
                  *(f"For {a} global install, {run} `npx skills remove x`." for a, run in (
                      ("a", "try"), ("the", "use"), ("your", "Run"), ("each", "run"), ("any", "run"))),
                  *(f"People who installed it globally run `{command} {{old_name}}`." for command in (
                      "npx skills rm", "npx skills r", "skills rm", "pnpm dlx skills rm", "npm exec -- skills rm", "npx 'skills' rm", 'npx "skills" rm')),
                  "Remove it with npx skills rm x on a global install.", "To remove a global copy, run `npx skills remove x`.",
                  "If a skill is globally installed, run `skills rm x`.", "Global install: `skills rm x`.", "For global installs, run `skills rm x`.",
                  "If you installed the skill x globally, run `skills rm x`."):
        assert _install_faults(wrong), wrong
    for right in ("Your project's `skills-lock.json`, `~/.agents/.skill-lock.json` or `$XDG_STATE_HOME/skills/.skill-lock.json`.",
                  "The project's `./skills-lock.json` records it.", "See `../skills-lock.json`.", "See `~/my-app/skills-lock.json`.",
                  "A global install records it in `$HOME/.agents/.skill-lock.json`.", "See `${HOME}/.agents/.skill-lock.json`.",
                  "It is `${XDG_STATE_HOME}/skills/.skill-lock.json`.", "It is `~/.local/state/skills/.skill-lock.json`.",
                  "Open **skills-lock.json** in the project.", "See [skills-lock.json](https://example.com) in your project.",
                  'path = f"{root}/skills-lock.json"', "The global `.skill-lock.json` has it.",
                  "On Windows it is `%USERPROFILE%\\.agents\\.skill-lock.json`.",
                  "`npx skills remove x` removes the project copy, not the global one.",
                  "Run `npx skills remove x` in the project; global installs are unaffected.",
                  "Run `npx skills remove x`, but not for a global install.", "`skills remove x` does nothing for a global install.",
                  *(f"If you installed it globally, {do_not} run `skills remove x` alone." for do_not in ("do not", "don't", "never")),
                  "For a global install, run `npx skills@~1.13.1 remove x -g`.", "Run `skills remove x` (with `-g` for a global install).",
                  "For a global install: `skills remove --global x`.", "Run `skills remove x`. For a global install, ask first.",
                  "Run `skills remove x`\n\nFor a global install, ask first."):
        assert _install_faults(right) == [], right
    for name, text in {**_public_pages(), **_skill_texts()}.items():
        assert _install_faults(text) == [], name


# A publish command of the skills CLI, with or without a version, quotes or options: after a package runner; by its bare
# name in code, at the start of a line, a heading, a list item, a table cell or a second command, or after a verb such as
# "run"; or in words, as the publish command of the skills CLI. In a list item, a table cell or a second command,
# "skills publish their notes" is no command.
PUBLISH_COMMAND = re.compile(
    r"""\b(?:npx|pnpx|bunx|dlx|(?:p?npm|yarn)\s+exec|p?npm\s+x|bun\s+x)\b[^`\n]*?[\s"']skills(?:@\S+)?["']?"""
    r"""(?:\s+-[\w-]+)*\s+publish\b"""
    r"""|(?:`|^[ \t>$#]*|(?P<item>(?:^[ \t>]*(?:[-*+]|\d+[.)])|\||&&)[ \t$]+(?=(?-i:s)))"""
    r"""|\b(?:run|use|call|type|try|with|via|through|p?npm|yarn)\s+)skills(?:@\S+)?(?: +-[\w-]+)* +publish\b"""
    r"""(?(item)(?! (?:a|an|the|its|their)\b))"""
    r"""|\bskills\s+add/publish\b"""
    r"""|\bskills`?\s+CLI(?:'s)?(?:\s+(?!\S*[,;:.!?]\s)\S+){0,4}?\s+`?publish`?\s+(?:sub)?command\b"""
    r"""|\bpublish`?\s+(?:sub)?command\s+(?:in|of|for|from)\s+the\s+`?skills`?\s+CLI\b""", re.M | re.I)
# The true sentences that name the command to say there is none, each with the one file it stands in. A new one is added
# here on purpose.
PUBLISH_DENIALS = (
    ("docs/examples.md", "To share it, push it to a public repository: people add it with `npx skills@~1.13.1 add <owner>/<repo>`, "
                         "the skills CLI has no publish command, and [skills.sh](https://skills.sh) lists a skill once people "
                         "install it that way."),
)


def _publish_commands(text: str, file: str) -> list[str]:
    """Each publish command of the skills CLI that the text of the file names, whatever words surround it, a denial too.
    Only the sentences PUBLISH_DENIALS lists for that file pass, word for word, with any line breaks."""
    for listed_in, sentence in PUBLISH_DENIALS:
        if listed_in == file:
            text = re.sub(r"\s+".join(map(re.escape, sentence.split())), "", text)
    return [match.group(0) for match, _ in _command_lines(PUBLISH_COMMAND, ("publish",), text)]


def test_the_publish_check_refuses_each_mention_but_a_listed_sentence_in_its_file():
    """The check finds the command after each package runner, by its bare name and in words, and no denial, condition,
    fence, table cell, blockquote or list item around it lets it pass. The sentences PUBLISH_DENIALS lists pass, each in
    its own file and nowhere else, and each stands there today."""
    runners = ("npx", "npx -y", "pnpx", "bunx", "bun x", "pnpm dlx", "yarn dlx", "npm exec", "npm exec --", "pnpm exec",
               "yarn exec", "npm x", "pnpm x", "yarn", "pnpm", "npm")
    verbs = ("Run", "use", "call", "type", "try", "with", "via", "through")
    for command in (*(f"{runner} skills publish x" for runner in runners), *(f"{verb} skills publish to share it." for verb in verbs),
                    "npx skills@~1.13.1 publish x", 'npx "skills@~1.13.1" publish', "npx skills -y publish", 'npx "skills" publish',
                    "npx 'skills' publish", "npx skills@1.12.2 --yes publish", "run skills --yes publish", "`skills publish`",
                    "`skills@1.12.2 publish`", "```bash\nskills publish my-skill\n```", "  $ skills publish", "\tskills publish",
                    "> skills publish", "## skills publish", "- skills publish my-skill", "* skills publish x", "+ skills publish x",
                    "1. skills publish x", "2) skills publish x", "> - skills publish x", "  - $ skills@1.12.2 publish x", "-\tskills publish x", "\t- skills publish x",
                    "| Share | skills publish x |", "cd x && skills publish", "- skills --yes publish x", "`npx skills add/publish`",
                    "Then run npx skills@~1.13.1\npublish my-skill.", "npx skills@~1.13.1 \\\n  publish my-skill",
                    *(f"The skills CLI {has} publish command." for has in ("has a", "has no", "never had a", "(1.12.2) never had a")),
                    "Use the skills CLI's publish command.", "The `skills` CLI has no `publish` subcommand.",
                    "The skills CLI has no\npublish command.", *(f"There is no publish command {of} the skills CLI." for of in ("in", "of", "for", "from")),
                    "There is no `publish` subcommand in the `skills` CLI.",
                    # What the reviews of this check found: an instruction next to a denial of something else.
                    *(f"{text.format(command)}" for command in ("npx skills publish", "npx skills@~1.13.1 publish") for text in (
                        "Run `{} my-skill` to create the page if it does not exist.",
                        "- `{} my-skill`\n- Create the folder first if it does not exist.",
                        "```bash\n{} my-skill   # creates the entry if it does not exist\n```",
                        "| Share | `{} my-skill` | creates the listing if it does not exist |",
                        "If the listing does not exist yet, run `{} my-skill`.",
                        "Skill Forge has no publish command: `{} my-skill` lists the skill once you push it.",
                        "`{} my-skill` lists the skill on skills.sh, though versions before 1.13 print no such command.",
                        "```bash\n{} my-skill   # no such command before 1.13\n```",
                        "> npm has no such command\n> `{} my-skill` shares the skill.",
                        "There is no such command in npm, so it is not hard to run `{}`.",
                        "npm has no such command, so `{} my-skill` lists the skill.",
                        "Skill Forge has no publish command.\nInstead, `{} my-skill` lists it.",
                        "There is no such command in npm, so never mind and run `{}`.",
                        "`{}` does not exist yet: run it after 1.13 ships.",
                        # True, and still not listed.
                        "`{}` does not exist: share the repository instead.", "There is no `{}`.", "There is no {}.",
                        "Do not run `{}`: there is no such command.")),
                    "(there is no `skills publish`)"):
        for file in ("docs/examples.md", "docs/troubleshooting.md", "skills/skf-export-skill/references/summary.md"):
            assert _publish_commands(command, file), (command, file)
    for other in ("npx skills add x", "oh-my-skills publishes its reports", "These skills publish their evidence.",
                  "With `npx skills add`, these skills publish their notes.", "Add it with npx\nand the skills publish their notes.",
                  "npx skills add x, then publish the notes", "- Skills publish notes", "| skills publish the notes |",
                  *(f"- skills publish {what} note" for what in ("a", "an", "the", "its", "their")),
                  *(f"The skills CLI adds it{mark} npm's publish command is another matter." for mark in ",;:.!?"),
                  "Skill Forge has no publish command.", "npm's publish command needs a login."):
        assert _publish_commands(other, "docs/examples.md") == [], other
    pages = {**_public_pages(), **_skill_texts()}
    for file, sentence in PUBLISH_DENIALS:
        assert re.search(rf"[.!?] {re.escape(sentence)}(?: |$)", " ".join(pages[file].split())), sentence
        for listed in (sentence, sentence.replace(" publish command", "\n  publish\ncommand"), f"Before it. {sentence} After it."):
            assert _publish_commands(listed, file) == [], listed
            for other_file in sorted(set(pages) - {file}):
                assert _publish_commands(listed, other_file), (listed, other_file)
        for changed in (sentence[:-1], sentence.replace(" no ", " a "), f"{sentence} Run `skills publish`.", sentence.lower()):
            assert _publish_commands(changed, file), changed


# A registry at agentskills.io that holds skills: what the pages and the skills said of publishing there.
REGISTRY_CLAIMS = ("access to the agentskills.io registry", "publish to your skill library or agentskills.io",
                   "publishing to agentskills.io", "published to agentskills.io", "published skill at agentskills.io",
                   "to agentskills ecosystem", "be published to the ecosystem", "published registry skill",
                   "Official Ecosystem", "ready for the agentskills.io ecosystem", "Renaming locally will diverge",
                   "Consumers fetching from the registry", "registry will still get the original name",
                   "registry-published", "rename anything at the registry", "the registry version",
                   "publish `official` skills to the [agentskills.io]")


def test_no_page_or_skill_names_a_publish_command_the_skills_cli_lacks():
    """The skills CLI has no `publish` command (1.10.1, 1.11.0 and 1.13.1 print `Unknown command: publish`) and agentskills.io has no
    registry: people add a skill from the repository that holds it. Of several versions, the short `<owner>/<repo>`
    address and `--skill <name>` install the one whose folder name sorts first, so Export Skill prints the address of
    the version's folder, Examples and Skill Model give that address too, and Troubleshooting says to keep it."""
    for command in ("npx skills publish x", "npx skills@~1.13.1 publish x", 'npx "skills@~1.13.1" publish', "npx -y skills@1.12.2 publish",
                    "bunx skills publish", "bun x skills publish x", "pnpm dlx skills publish", "pnpx skills publish x",
                    "npm exec skills publish x", "npm exec -- skills@1.12.2 publish x", "npm x skills publish", "`skills publish`",
                    "```bash\nskills publish my-skill\n```", "  $ skills publish", "Run skills publish to share it.",
                    "`npx skills add/publish`", "Then run npx skills@~1.13.1\npublish my-skill."):
        assert _publish_commands(command, "README.md"), command
    for other in ("npx skills add x", "oh-my-skills publishes its reports", "These skills publish their evidence.",
                  "npx skills add x, then publish the notes"):
        assert _publish_commands(other, "README.md") == [], other
    for name, text in {**_public_pages(), **_skill_texts()}.items():
        assert _publish_commands(text, name) == [], name
        flat = " ".join(re.sub(r"(?m)^#", "", text).split())
        for stale in REGISTRY_CLAIMS:
            assert stale not in flat, (name, stale)
    official = _slice(_read(SRC / "skf-export-skill" / "references" / "summary.md"), "**If `official`:**",
                      "**If `internal`:**")
    assert re.search(r"^npx skills\S* add 'https://github\.com/<owner>/<repo>/tree/<ref>/\{package_path\}'$", official, re.M)
    first = "that short form installs only one of them: the one whose folder name sorts first, which may not be the newest"
    assert f"With several versions, {first}." in official
    assert "`<ref>` the branch or tag you pushed):" in official
    assert "**Share it:** commit `{package_path}` and push it to your repository." in official
    assert not re.search(r"^\W*Publish\b", official, re.M)
    assert "`{package_path}` is `{resolved_skill_package}` relative to the root of the git repository" in official
    scenario = _slice(_read(EXAMPLES), "### Scenario H: OSS Maintainer Publishing Official Skills", "\n---\n")
    for token in (f"people add it with `{SKILLS_CLI} add <owner>/<repo>`", "the skills CLI has no publish command",
                  "lists a skill once people install it that way", f"{first} (of `1.9.0`, `1.10.0` and `2.0.0`, it installs `1.10.0`)",
                  f"`{SKILLS_CLI} add https://github.com/<owner>/<repo>/tree/<ref>/skills/<name>/<version>/<name>`"):
        assert token in scenario, token
    entry = _slice(_read(TROUBLESHOOTING), "### `npx skills add` finds no skill in a repository you published", "\n### ")
    for token in ("Do not replace the address with `--skill <name>`: when a repository holds several versions of a skill, the "
                  "skills CLI installs the one whose folder name sorts first, which may not be the newest.",
                  "The commands Export Skill prints are not affected: the one for your own project installs from a folder on "
                  "your disk, and the one an official skill's readers run names a version that holds the fix."):
        assert token in entry, token
    for text in (official, scenario, entry):
        assert "install the oldest" not in text
    row = next(line for line in _read(SKILL_MODEL).splitlines() if line.startswith("| OSS library (maintainer generates) |"))
    assert f"people add it with `{SKILLS_CLI} add` and the web address of the version's folder" in row


# The flags and settings that run an agent with no permission prompts, in Claude Code, Codex and Gemini CLI, short forms
# included.
NO_PROMPTS = re.compile(r"dangerously[-_ ]?(?:skip|bypass)|(?:skip|bypass)[-_ ]?permissions|--yolo\b"
                        r"|approval[-_ ]?mode\W+yolo\b|ask-for-approval\W+never\b|approval_policy\W+never\b"
                        r"|(?<!-)\bcodex\s(?:[^`\n;|&]*\s)?-a\W*never\b"
                        r"|(?<!-)\bgemini(?:-cli)?(?:@\S+)?(?P<gemini>\s(?:(?!gemini\S*\s)[^`\n;|&])*?)(?<=\s)-y\b", re.I)
NO_PROMPTS_WORDS = ("dangerously", "permissions", "yolo", "never", "gemini")  # a match ends on a line with one of them
# A `-y` after the name Gemini is not Gemini CLI's when another command starts between them, outside quotes: a package
# runner or the skills CLI, after a verb such as "run" or a mark such as a comma.
_A_SKILLS_COMMAND = r"skills(?:@\S+)?\s+(?:add|install|remove|rm|update|upgrade|use|sync|experimental_\w+)\b"
ANOTHER_COMMAND = re.compile(r"(?:[:,(]|\b(?:runs?|use|call|type|try|with|via|then|and|or)\b)\s*(?:npx|pnpx|bunx"
                             r"|(?:p?npm|yarn|bun)\s+(?:exec|x|dlx|init|install|add|create)|" + _A_SKILLS_COMMAND + r")\b"
                             r"|\bnpx\s+(?:-\S+\s+)*" + _A_SKILLS_COMMAND, re.I)
# Nor when the name is an argument of another command: one of the agents of an `-a`, `--agent` or `--tools`, up to the
# next option, or what the skills CLI adds or removes.
AN_ARGUMENT = re.compile(r"\s(?:-a|--agent|--tools)[\s=]+(?:(?!(?:and|or|then|to|before|after)\b)(?:\*|\w[\w-]*)(?:,|\s+))*$"
                         r"|\bskills(?:@\S+)?[\"']?\s+(?:add|install|remove|rm|update|use)\s+\S*$", re.I)


def _unquoted(text: str) -> str:
    """The text without its quoted sentences, such as the prompt of an agent. A quoted word stays, without its quotes."""
    return re.sub(r"""(?<!\w)(["'])(.*?)\1(?!\w)""", lambda quoted: "" if " " in quoted[2] else quoted[2], text)


def _no_prompt_flags(text: str) -> list[str]:
    """Each flag or setting in the text that runs an agent with no permission prompts."""
    return [match.group(0) for match, around in _command_lines(NO_PROMPTS, NO_PROMPTS_WORDS, text)
            if match["gemini"] is None or not (ANOTHER_COMMAND.search(_unquoted(match["gemini"]))
                                               or AN_ARGUMENT.search(around[:match.start()]))]


def test_no_page_suggests_turning_off_the_permission_prompts():
    """No public page and no file of a skill names one of the NO_PROMPTS flags and settings, and Examples says where an
    agent with no permission prompts belongs: in a container or on a throwaway machine."""
    for flag in ("claude --dangerously-skip-permissions", "claude --permission-mode bypassPermissions", "gemini --yolo",
                 "Turn on bypass permissions.",
                 '"defaultMode": "bypassPermissions"', "codex --dangerously-bypass-approvals-and-sandbox",
                 "codex --ask-for-approval never", "codex -a never", "codex exec 'fix it' -a=never", 'approval_policy = "never"',
                 "gemini --approval-mode=yolo", '"approvalMode": "yolo"', "gemini -y", "gemini -p 'fix it' -y",
                 "Run `npx @google/gemini-cli -y`.", "npx @google/gemini-cli@latest -y", "npx skills add ./x && gemini -y",
                 "Skip Permissions for Faster Forging", "Codex users can dangerously bypass approvals.", "Use the dangerously skip option.",
                 *(name.replace("-", joint) for joint in ("-", "_", " ", "")
                   for name in ("dangerously-bypass", "skip-permissions", "bypass-permissions", "approval-mode: yolo")),
                 "Install with npx skills@~1.13.1 add ./x, then start gemini -y.", "npx skills add ./x -a codex then gemini -y",
                 "npx skills add ./x -a codex and start gemini -y", "gemini -p 'run npx skills add ./x' -y", "gemini \\\n  -y",
                 "With Gemini CLI: npx -y skills add ./x, then gemini -y", "Ask gemini to run npx skills add ./x, then gemini-cli@1.2 -y",
                 "gemini 'run npx skills add ./x' -y", 'gemini "run npm install x" -y', "gemini 'they don't run npx skills add x' -y",
                 'Run `gemini "fix the npm build" -y` in a container.', 'gemini "use npm to build it" -y',
                 'gemini "npx" -y', "Open gemini in your bun project with -y", "Run gemini in a yarn workspace -y", "Run gemini with npm scripts -y",
                 "Run gemini in an npx sandbox -y", "Start gemini with skills installed -y",
                 *(f"Install with npx skills add ./x -a codex {word} start gemini -y." for word in ("and", "or", "then", "to", "before", "after")),
                 "npx skills add ./x -a codex -g gemini -y", "npx skills add ./x -a codex, start gemini -y", "npx skills list ./gemini -y",
                 "npx -y @google/gemini-cli -y", "npx skills add ./x gemini -y"):
        assert _no_prompt_flags(flag), flag
    verbs = ("add", "install", "remove", "update", "upgrade", "use", "sync")
    calls = ("npx skills add", "bunx skills@1.12.2 install", 'npx "skills@~1.13.1" remove', "skills update", "skills upgrade",
             "npx skills use", "skills sync", "skills@1.12.2 add", "skills rm", "skills experimental_install")
    for other in (*(f"{call} ./x -a claude-code gemini-cli -y" for call in calls), *(f"Gemini CLI users run {call} -y" for call in calls),
                  *(f"Gemini CLI users run skills {verb} ./x -y" for verb in verbs),
                  *(f"{agent} exec x {end} other {flag}" for agent, flag in (("codex", "-a never"), ("gemini", "-y")) for end in "`\n;|&"),
                  "Ask gemini for an x-y chart.",
                  *(f"With Gemini CLI: {runner} -y skills add ./x" for runner in ("npx", "pnpx", "bunx", "bun x", "npm exec", "pnpm dlx",
                                                                                  "yarn dlx")),
                  "npx skills@~1.13.1 add ./x \\\n  -a gemini-cli -y", "npx skills add ./x -a claude-code \\\n  gemini-cli -y",
                  "npx skills add ./x --agent gemini-cli -y", "npx skills add ./x --agent=gemini-cli -y",
                  "npx skills add ./x -a * gemini-cli -y", "oh-my-codex -a never", "oh-my-gemini -y",
                  *(f"Gemini CLI users {start} npx some-tool -y" for start in ("run", "use", "call", "type", "try", "with", "via", "then", "and", "or",
                                                                               ":", ",", "(")),
                  *(f"Gemini CLI runs npm {verb} x -y" for verb in ("exec", "x", "dlx", "init", "install", "add", "create")),
                  *(f"Gemini CLI users run {runner} init -y" for runner in ("npm", "pnpm", "yarn", "bun")),
                  "Gemini CLI needs npx skills add ./x -y", "Gemini CLI needs npx --yes skills add ./x -y", "Gemini CLI: npx skills add 'a b' -y",
                  "Gemini CLI's users run npx skills add 'a b' -y",
                  'Gemini CLI needs npx "skills@~1.13.1" add ./x -y', "Start gemini --version, then run npx skills add ./x -y",
                  "npx bmad-method install --tools gemini -y", "npx bmad-method install --tools claude-code,gemini-cli -y",
                  *(f"npx skills {verb} gemini-cli -y" for verb in ("add", "install", "remove", "rm", "update", "use")),
                  'npx "skills" add google-gemini/gemini-cli -y', "npx 'skills' add google-gemini/gemini-cli -y", "npx skills@1.12.2 add ./gemini-cli -y",
                  "npx skills add ./x -a gemini-cli -g -y", "npx skills add ./x -a claude-code -a gemini-cli -y",
                  "npx skills add ./x -a gemini -y", "npx skills add ./x -a codex -y", "With Gemini CLI: pnpm dlx skills add ./x -y",
                  "codex -a on-request", "gemini -yes-to-nothing", "Keep the Permission Prompts"):
        assert _no_prompt_flags(other) == [], other
    for name, text in {**_public_pages(), **_skill_texts()}.items():
        assert _no_prompt_flags(text) == [], name
    tip = _slice(_read(EXAMPLES), "### Keep the Permission Prompts", "### Progressive Capability")
    assert "so keep them on in your projects" in tip
    assert "Run an agent with no permission prompts only in a container or on a throwaway machine." in tip


def test_the_upgrade_guide_gives_the_advice_of_the_install_message_it_never_shows():
    """BMAD v7's `bmad` skill shows a module's pre_install_message only when it installs or updates the module
    itself, so the skills CLI install of step 2 shows none of it: the guide says so, and steps 3 and 4 carry its
    advice (accept setup's defaults, then `bmad migrate skf` restores the SKF 12 settings)."""
    message = tomllib.loads(_read(SRC / "bmod-skf" / "bmod.toml"))["bmod"]["pre_install_message"]
    assert "`bmad migrate skf`" in message and "restores each SKF 12 setting" in message
    steps = _slice(_read(UPGRADING), "## The steps", "## What the migration does")
    install = _slice(steps, "2. **Install Skill Forge**", "3. **Set it up:**")
    assert ("The `bmad` skill shows Skill Forge's install message only when it installs or updates Skill Forge "
            "itself, so an install with the skills CLI, as here, shows none: steps 3 and 4 give its advice.") in install
    setup = _slice(steps, "3. **Set it up:**", "4. **Migrate:**")
    assert "Accept the defaults it proposes: step 4 puts back each Skill Forge 12 answer you had changed." in setup
    assert "accept the migration setup offers, or ask your agent to run `bmad migrate skf` later" in steps


# BMAD v6 deletes _bmad/skf/ on any later run that leaves `skf` unselected, pin or no pin (#1315, #1310): every page
# that explains the pin's `--modules` says it in these words, so a search finds them all.
V6_KEEP_SKF = ("Keep Skill Forge selected in every later BMAD v6 run in that project: pass its `@v12.0.1` source "
               "again, or put `skf` in `--modules`. A run that leaves it out, such as `-y` with another module's "
               "`--custom-source` and no `--modules`, deletes `_bmad/skf/`, pinned to Skill Forge 12 or not.")


def test_each_pin_page_warns_that_a_later_bmad_v6_run_must_keep_skill_forge_selected():
    """The README, Getting Started, the upgrade guide's Who upgrades and the troubleshooting entry for BMAD v6's stop
    each say, in the paragraph that explains the pin's `--modules`, that a later BMAD v6 run leaving Skill Forge
    unselected deletes `_bmad/skf/`; the README and Getting Started say it in the same place, after the same
    sentence, since #1310 says they give the same command."""
    explanation = ("removes any other custom module, one added with `--custom-source`, and adds `bmm` to a project "
                   "without it.")
    pages = {
        "README": _paragraph(_read(README), "Coming from Skill Forge 12?"),
        "getting-started": _paragraph(_read(GETTING_STARTED), "**Coming from Skill Forge 12?**"),
        "troubleshooting": _paragraph(
            _slice(_read(TROUBLESHOOTING), '### "Installation failed: Map keys must be unique"\n', "\n### "),
            "**Fix:** from the project folder"),
        "upgrading-to-13": [line for line in _slice(_read(UPGRADING), "## Who upgrades", "## Before you start")
                            .splitlines() if line.lstrip().startswith("- `--modules`:")][0],
    }
    for name, text in pages.items():
        assert text.count(V6_KEEP_SKF) == 1, name
        assert text.count("deletes `_bmad/skf/`") == 1, name
    for name in ("README", "getting-started", "troubleshooting"):
        assert f"{explanation} {V6_KEEP_SKF}" in pages[name], name
    assert pages["upgrading-to-13"].endswith(
        f"adds the BMad Method module (`bmm`) to a project that does not have it. {V6_KEEP_SKF}")


def test_the_user_docs_name_no_release_candidate():
    """13.0.0 is published, so `@13` resolves and no page tells a user to pin a release candidate instead."""
    for path in (README, *sorted(DOCS.glob("*.md"))):
        text = _read(path)
        assert not re.search(r"\d+\.\d+\.\d+-rc\.\d", text), path.name
        assert "Release candidates." not in text, path.name


def test_the_score_paragraph_says_what_a_pass_checks_and_what_it_does_not():
    """#1375: External Validation is the SKF Skill Check score (with Tessl Review when you opt in), not structure
    checks, and the one prose claim a step compares with the examples is naive mode's async or sync check."""
    [paragraph] = [line for line in _read(VERIFYING).splitlines()
                   if line.startswith("The Test Skill workflow (`@Ferris TS`) calculates the completeness score")]
    assert "structure checks" not in paragraph
    assert ("and External Validation, the SKF Skill Check quality score, averaged with the Tessl Review score when you "
            "opt in to Tessl Review.") in paragraph
    assert ("apart from naive mode's check that a description calling an export async or sync agrees with the "
            "examples, no step checks what the prose says a call does, and no step runs an example.") in paragraph


def _module(name: str):
    path = SRC / "bmod-skf" / "scripts" / name
    spec = importlib.util.spec_from_file_location(name[:-3].replace("-", "_"), path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_skill_model_says_what_export_writes_and_what_the_snippet_budget_checks():
    """N14: docs/skill-model.md no longer promises 80 to 120 token snippets (exported ones run 650 to 1,400
    bytes); it names the byte budget the token report checks, from skf-count-tokens.py, and says the warning
    trims nothing."""
    text = SKILL_MODEL.read_text(encoding="utf-8")
    counter = _module("skf-count-tokens.py")
    assert f"against a target of {counter.SNIPPET_BUDGET_BYTES} bytes per skill" in text
    warn = f"{counter.SNIPPET_WARN_BYTES:,}"
    assert f"Export warns (`snippet_oversized`) only about a snippet over {warn} bytes" in text
    assert "The warning trims nothing: what Export writes is the same with or without it." in text
    assert "Export trims a snippet only past 300 tokens" in text


# The snippet size SKF gave before 14.1, in any spelling: `~80-120`, `80 to 120`, `80\u2013120`.
OLD_SNIPPET_FIGURE = re.compile(r"(?<!\d)80 ?(?:-|\u2013|to) ?120(?!\d)")


def test_every_page_gives_the_snippet_the_same_size():
    """#1386 round 1: README.md, how-it-works.md and skill-model.md no longer promise 80 to 120 tokens, and each
    gives the size skill-model.md measures. No file under skills/ or docs/ gives that figure either, in any
    spelling: the snippet format references kept `~80-120 tokens` after the pages dropped it."""
    size = "650 to 1,400 bytes"
    for path in (REPO_ROOT / "README.md", DOCS / "how-it-works.md", SKILL_MODEL):
        text = path.read_text(encoding="utf-8")
        assert not OLD_SNIPPET_FIGURE.search(text), path.name
        assert size in text and "160 to 350 tokens" in text, path.name
    found = []
    for path in sorted(p for root in (REPO_ROOT / "skills", DOCS) for p in root.rglob("*") if p.is_file()):
        data = path.read_bytes()
        if b"\0" in data:  # a binary file, such as a bytecode cache
            continue
        found += [f"{path.relative_to(REPO_ROOT).as_posix()}:{number}"
                  for number, line in enumerate(data.decode("utf-8", errors="replace").splitlines(), 1)
                  if OLD_SNIPPET_FIGURE.search(line)]
    assert found == []


def test_the_docs_name_the_description_seeds_of_brief_and_analyze_source():
    """N14: the brief's `description` field says what a headless run seeds it from and what the helper checks;
    Analyze Source says its briefs carry a `Use when` clause and are checked."""
    text = WORKFLOWS.read_text(encoding="utf-8")
    [brief] = [line for line in text.splitlines() if line.startswith("- `description`: one to three sentences")]
    for phrase in ("from `intent`, else from the GitHub repository's description",
                   "seeds it from a local target's own manifest description",
                   "never one marked private or unpublished nor a template's placeholder",
                   "the run records a warning that names where the description came from",
                   "the first sentence of its README after the title",
                   "`The <name> skill, from <target>. Use when working with code or content from <target>.`",
                   "50 to 1,024 characters counted as SKF Skill Check counts them (in UTF-16 units"):
        assert phrase in brief, phrase
    [analyze] = [line for line in text.splitlines() if line.startswith("**Descriptions:** every brief's")]
    assert "`skf-compose-description.py` checks it before the brief is written" in analyze
    fallback = _module("skf-compose-description.py").FALLBACK
    assert fallback.format(name="<name>", target="<url>") in analyze
    assert fallback.format(name="<name>", target="<target>") in brief


# --------------------------------------------------------------------------
# Override forms: each in the type of its bundled value. From BMAD 7.3.0, `bmad setup` compares the two and lists what
# does not fit under custom_incompatible.
# --------------------------------------------------------------------------

BMAD_CONFIG_UTILS = REPO_ROOT / "test" / "fixtures" / "bmad-v7" / "config_utils.py"
# A `key = value` in backticks, and one alone on its line: an example to copy, in a TOML block or a comment. Either may
# name its table (`workflow.key`), leave out the spaces around `=` or, on its own line, be indented.
FORM = r"(?:(?:workflow|agent)\.)?([a-z_]+)[ \t]*=[ \t]*(?!=)"
INLINE_FORM_RE = re.compile(rf"`{FORM}([^`\n]+)`")
LONE_FORM_RE = re.compile(rf"^[ \t]*(?:#[ \t]*)?{FORM}(\S.*)$", re.M)
# A step's own record of a value it has bound, `key={binding}`: no override to copy.
BOUND_VALUE_RE = re.compile(r"\{\w+\}")
# The form of each setting whose type is easy to get wrong, and the files that show it. The last two stand alone on
# their line, in a comment and in a TOML block.
TYPED_FORMS = {
    'forbid_purge_in_headless = "true"': ("docs/workflows.md", "docs/troubleshooting.md",
                                          "skills/skf-drop-skill/customize.toml"),
    'force_source_authority_in_headless = "true"': ("docs/workflows.md", "docs/troubleshooting.md",
                                                    "skills/skf-rename-skill/customize.toml",
                                                    "skills/skf-rename-skill/references/select.md"),
    'default_threshold = "85"': ("docs/workflows.md", "docs/verifying-a-skill.md", "docs/troubleshooting.md",
                                 "skills/skf-test-skill/customize.toml"),
    "quality_gate_soft_target = 85": ("docs/workflows.md", "docs/campaign.md", "docs/troubleshooting.md"),
    "quality_gate_soft_fallback = 75": ("docs/troubleshooting.md",),
    'on_complete = "{project-root}/scripts/publish-skill.sh"': ("skills/skf-export-skill/customize.toml",),
    'persistent_facts = ["file:.claude/skills/hono/SKILL.md"]': ("docs/bmad-synergy.md",),
}
# The overrides the docs and comments say `bmad setup` lists, and what BMAD's own check says of each. BMAD's setup.py
# is not vendored: the check run here is the one behind `resolve_customization.py --check`, in config_utils.py, the same
# file in 7.2.1 and 7.3.0. It refuses each of these, as 7.3.0's setup does, but the two differ in two places:
# - It is stricter on `workflow.on_complete`: it refuses a list of strings, which setup accepts for a skill with no
#   workflow.md, so for every SKF skill.
# - It is looser on a bundled decimal number: it accepts a whole number there, which setup lists. SKF bundles no
#   decimal, and test_each_override_form_shown_has_the_type_of_its_bundled_value is as strict as setup.
REFUSED_OVERRIDES = {
    "rename-boolean": ("skf-rename-skill", "[workflow]\nforce_source_authority_in_headless = true\n",
                       ("type-mismatch", "workflow.force_source_authority_in_headless")),
    "rename-false": ("skf-rename-skill", "[workflow]\nforce_source_authority_in_headless = false\n",
                     ("type-mismatch", "workflow.force_source_authority_in_headless")),
    "drop-true": ("skf-drop-skill", "[workflow]\nforbid_purge_in_headless = true\n",
                  ("type-mismatch", "workflow.forbid_purge_in_headless")),
    "drop-false": ("skf-drop-skill", "[workflow]\nforbid_purge_in_headless = false\n",
                   ("type-mismatch", "workflow.forbid_purge_in_headless")),
    "threshold-number": ("skf-test-skill", "[workflow]\ndefault_threshold = 85\n",
                         ("type-mismatch", "workflow.default_threshold")),
    "gate-quoted": ("skf-campaign", '[workflow]\nquality_gate_soft_target = "85"\n',
                    ("type-mismatch", "workflow.quality_gate_soft_target")),
    "gate-decimal": ("skf-campaign", "[workflow]\nquality_gate_soft_fallback = 77.5\n",
                     ("type-mismatch", "workflow.quality_gate_soft_fallback")),
    "above-the-table": ("skf-drop-skill", 'forbid_purge_in_headless = "true"\n',
                        ("unknown-key", "forbid_purge_in_headless")),
    "ferris-workflow-table": ("skf-forger", '[workflow]\npersistent_facts = ["Ship on Fridays."]\n',
                              ("unknown-key", "workflow")),
    "ferris-on-complete": ("skf-forger", '[agent]\non_complete = "./notify.sh"\n',
                           ("unknown-key", "agent.on_complete")),
    "removed-setting": ("skf-test-skill", '[workflow]\nscoring_rules_path = "rules.md"\n',
                        ("unknown-key", "workflow.scoring_rules_path")),
    "not-toml": ("skf-drop-skill", "[workflow]\nforbid_purge_in_headless = yes\n", ("invalid-toml", "")),
}


# Advice to take a setting out, in any of its usual words.
DELETING = (r"\b(?:delet|remov|eras|unset|omit|discard)|\bget rid of\b|\bdrop (?:it|the|that|your)\b"
            r"|\b(?:take|leave|comment|cut) (?:\S+ ){0,3}out\b")


def _bundled_overrides() -> dict[str, dict[str, tuple[str, object]]]:
    """{setting: {skill: (table, bundled value)}} of every customize.toml, Ferris's roster values left out."""
    found: dict[str, dict[str, tuple[str, object]]] = {}
    for path in sorted(SRC.glob("*/customize.toml")):
        for table, values in tomllib.loads(_read(path)).items():
            for key, value in values.items():
                if table == "workflow" or isinstance(value, list):
                    found.setdefault(key, {})[path.parent.name] = (table, value)
    return found


def _forms_in(inline: str, lone: str) -> list[tuple[str, str]]:
    """(key, value) of each form in backticks in `inline`, and of each alone on its line in `lone`."""
    return [(key, value.strip()) for key, value in INLINE_FORM_RE.findall(inline) + LONE_FORM_RE.findall(lone)
            if not BOUND_VALUE_RE.fullmatch(value.strip())]


def _shown_forms() -> set[tuple[str, str, str]]:
    """(file, setting, value) for each override form the docs, the skills' Markdown and the customize.toml comments
    show, for a setting some customize.toml holds."""
    settings, shown = _bundled_overrides(), set()
    for path in [README, *DOCS.rglob("*.md"), *SRC.rglob("*.md"), *SRC.glob("*/customize.toml")]:
        inline = lone = _read(path)
        if path.suffix == ".toml":
            comments = [line for line in inline.splitlines() if line.startswith("#")]
            inline, lone = " ".join(line.lstrip("#").strip() for line in comments), "\n".join(comments)
        for key, value in _forms_in(inline, lone):
            if key in settings:
                shown.add((path.relative_to(REPO_ROOT).as_posix(), key, value))
    return shown


def _sentences(text: str) -> list[str]:
    return [sentence for sentence in re.split(r"(?<=[.!?])\s+|\n+", text) if sentence]


def _bmad_check(bmad, root: Path, skill: str, override: str) -> list[tuple[str, str]]:
    """What BMAD's check says of `override` as the skill's team file: a (kind, key) pair for each error."""
    team = root / "_bmad" / "custom" / f"{skill}.toml"
    team.parent.mkdir(parents=True, exist_ok=True)
    team.write_text(override, encoding="utf-8")
    result = bmad.check_customization([root], SRC / skill)
    assert result["checked_files"] == [str(team)], result
    team.unlink()
    return [(error["kind"], error["key"]) for error in result["errors"]]


@pytest.mark.parametrize("line,forms", [
    ("Set `workflow.forbid_purge_in_headless = true`.", [("forbid_purge_in_headless", "true")]),
    ("Set `agent.persistent_facts = []`.", [("persistent_facts", "[]")]),
    ("Set `forbid_purge_in_headless=true`.", [("forbid_purge_in_headless", "true")]),
    ("  forbid_purge_in_headless = true", [("forbid_purge_in_headless", "true")]),
    ("#   workflow.forbid_purge_in_headless=true", [("forbid_purge_in_headless", "true")]),
    ("output_folder_path={outputFolderPath}", []),
    ("When `default_threshold == 80`, stop.", []),
], ids=["table-named", "agent-named", "no-spaces", "indented", "comment", "bound-value", "comparison"])
def test_a_form_is_read_however_it_is_spaced(line, forms):
    assert _forms_in(line, line) == forms


def test_each_override_form_shown_has_the_type_of_its_bundled_value():
    """From BMAD 7.3.0, `bmad setup` asks for `type(value) is type(bundled value)`, and for strings in these lists. It
    also accepts a list of strings for `on_complete`, which SKF does not run: that one must be a string here."""
    settings, shown = _bundled_overrides(), _shown_forms()
    for form, files in TYPED_FORMS.items():
        key, value = form.split(" = ", 1)
        for file in files:
            assert (file, key, value) in shown, f"{file} does not show `{form}`"
    for file, key, value in sorted(shown):
        written = tomllib.loads(f"value = {value}")["value"]
        for skill, (_, bundled) in settings[key].items():
            assert type(written) is type(bundled), f"{file}: `{key} = {value}`, but {skill} bundles {bundled!r}"
        if isinstance(written, list):
            assert all(isinstance(item, str) for item in written), f"{file}: `{key} = {value}`"


def test_bmads_check_takes_each_override_form_shown(tmp_path):
    """Written under the bundled file's own table, as the docs say, no form is a type mismatch or an unknown key."""
    bmad, settings, checked = _script(BMAD_CONFIG_UTILS), _bundled_overrides(), set()
    for key, value in sorted({(key, value) for _, key, value in _shown_forms()}):
        for skill, (table, _) in settings[key].items():
            found = _bmad_check(bmad, tmp_path, skill, f"[{table}]\n{key} = {value}\n")
            # The project is empty, so a `file:` path a form names is missing there: no matter of its type.
            assert [error for error in found if error[0] != "missing-file-ref"] == [], (skill, key, value)
            checked.add(skill)
    assert checked == {path.parent.name for path in SRC.glob("*/customize.toml")}, "a skill no form was checked for"


@pytest.mark.parametrize("skill,override,finding", REFUSED_OVERRIDES.values(), ids=REFUSED_OVERRIDES)
def test_bmads_check_refuses_what_the_docs_say_is_listed(tmp_path, skill, override, finding):
    assert _bmad_check(_script(BMAD_CONFIG_UTILS), tmp_path, skill, override) == [finding]


def test_the_docs_say_which_type_to_write_and_what_bmad_setup_lists():
    customizing = _slice(_read(WORKFLOWS), "## Customizing a Workflow", "Settings every workflow has:")
    types = _paragraph(customizing, "Write each value in the type it has in the bundled `customize.toml`")
    for token in ('in quotes where that is a string, even an empty one (`default_threshold = "85"`)',
                  "without quotes where it is a whole number (`quality_gate_soft_target = 85`)",
                  "as a list of strings where it is a list",
                  "From BMAD 7.3.0, `bmad setup` lists a value of another type, or a key the bundled file does not have "
                  "there, under `custom_incompatible`. The one exception is `on_complete`, where `bmad setup` also "
                  "accepts a list of strings, while SKF needs one string. That report does not change how a workflow "
                  "reads your file.",
                  "(/docs/troubleshooting.md#bmad-setup-lists-an-skf-override-as-incompatible)"):
        assert token in types, token
    assert not list(SRC.glob("*/workflow.md")), "for a skill with a workflow.md, setup accepts no list as on_complete"
    settings = _slice(_read(WORKFLOWS), "Useful settings in specific workflows:", "\n---\n")
    for token in ("The bundled value is a string, so write the number in quotes, under the file's `[workflow]` line (add "
                  'one if the file has none): `default_threshold = "85"`.',
                  "From BMAD 7.3.0, `bmad setup` also lists a TOML `true` or `false` here under `custom_incompatible`.",
                  "Write the value quoted: SKF reads the TOML boolean `true` the same way, but from BMAD 7.3.0 `bmad "
                  "setup` lists it under `custom_incompatible`."):
        assert token in settings, token
    assert ('write `default_threshold = "85"`, with the number in quotes, under the `[workflow]` line of '
            "`_bmad/custom/skf-test-skill.toml` (add one if the file has none)") in _read(VERIFYING)
    assert ("Write each under `[workflow]` as a whole number without quotes, such as `quality_gate_soft_target = 85`: "
            "from BMAD 7.3.0, `bmad setup` lists a quoted or decimal number here under `custom_incompatible`."
            ) in _read(CAMPAIGN_DOC)


@pytest.mark.parametrize("skill,setting,bullet,effect", [
    ("skf-rename-skill", "force_source_authority_in_headless", "- Rename Skill: pass", None),
    # What the guard makes of a value already written, a TOML boolean included.
    ("skf-drop-skill", "forbid_purge_in_headless", "- Drop Skill `forbid_purge_in_headless`:",
     'Any value other than the empty string turns the guard on ("true", a TOML true, and even "false" or false), so a '
     "mistyped value that still parses blocks the purge rather than allowing it."),
], ids=["rename", "drop"])
def test_no_text_offers_a_toml_boolean_to_write(skill, setting, bullet, effect):
    """A sentence that names a TOML boolean beside one of these settings says that `bmad setup` lists it."""
    [docs] = [line for line in _read(WORKFLOWS).splitlines() if line.startswith(bullet)]
    for text in (docs, _comment_above(_read(SRC / skill / "customize.toml"), setting)):
        named = [sentence for sentence in _sentences(text)
                 if re.search(r'boolean|(?<!["\w])(?:true|false)(?!["\w])', sentence) and sentence != effect]
        assert named, f"{skill}: no sentence says what a TOML boolean does"
        for sentence in named:
            assert re.search(r"\bbmad setup`? (?:also )?lists ", sentence), sentence
            assert "custom_incompatible" in sentence, sentence


@pytest.mark.parametrize("skill,setting,sentence", [
    ("skf-rename-skill", "force_source_authority_in_headless",
     "From BMAD 7.3.0, bmad setup lists such a key under custom_incompatible, and the TOML boolean true too, which "
     'this workflow reads as "true" all the same.'),
    ("skf-drop-skill", "forbid_purge_in_headless",
     "From BMAD 7.3.0, bmad setup lists such a key under custom_incompatible, and a TOML true or false too, which "
     "still turns the guard on."),
    ("skf-test-skill", "default_threshold",
     "In {project-root}/_bmad/custom/skf-test-skill.toml (or .user.toml) write it with the number in quotes, under "
     "the file's `[workflow]` line (add one if the file has none): "
     '`default_threshold = "85"`. This workflow reads a number without quotes the same way, '
     "but from BMAD 7.3.0 bmad setup lists it under custom_incompatible."),
    ("skf-campaign", "quality_gate_soft_target",
     "Write both as whole numbers without quotes, as below. Campaign reads a quoted or decimal number the same way, "
     "but from BMAD 7.3.0 bmad setup lists it under custom_incompatible."),
], ids=["rename", "drop", "test", "campaign"])
def test_the_comment_beside_the_setting_says_which_form_bmad_setup_lists(skill, setting, sentence):
    assert sentence in _comment_above(_read(SRC / skill / "customize.toml"), setting)


def test_troubleshooting_corrects_a_listed_override_and_keeps_the_setting():
    """BMAD's own text says a listed override halts its skill, and to update or remove it. SKF reads the four settings
    in either form, and deleting the guard or the approval changes what a headless run does."""
    entry = _slice(_read(TROUBLESHOOTING), "### `bmad setup` lists an SKF override as incompatible\n", "\n### ")
    for token in ("From BMAD 7.3.0, `bmad setup` compares each override file",
                  "lists under `custom_incompatible`, and calls the install not current until you fix it",
                  "the TOML boolean `true` for `force_source_authority_in_headless` or `forbid_purge_in_headless`, a "
                  "number without quotes for `default_threshold`, or a number in quotes for `quality_gate_soft_target` "
                  "(for `on_complete`, `bmad setup` also accepts a list of strings, while SKF needs one string);",
                  "- a file that does not parse.",
                  "No SKF workflow halts because of this report: each one reads the file as it did before BMAD 7.3.0.",
                  "The four settings above work in either form",
                  "under the file's `[workflow]` line (`[agent]` for Ferris; add the line if the file has none), in "
                  "the type of its bundled value",
                  "Keep the value you meant: the table turns the purge guard and the rename approval on. "
                  '`force_source_authority_in_headless = ""` (or `"false"`) keeps the approval off. '
                  '`forbid_purge_in_headless = ""` turns the guard off, while `"false"` leaves it on.',
                  "A setting you move under the right table (`[workflow]`, or `[agent]` for Ferris) takes effect from "
                  "then on.",
                  "ask your agent to run `bmad setup skf` again"):
        assert token in entry, token
    # Every sentence that speaks of deleting something: BMAD's advice, the one that says not to, and what may go.
    assert [sentence for sentence in _sentences(entry) if re.search(DELETING, sentence, re.I)] == [
        "- a key the bundled file does not have there, such as one written above the `[workflow]` line, one under "
        "`[workflow]` in Ferris's file, or Test Skill's `scoring_rules_path`, which SKF removed;",
        "BMAD may add that the skill will halt on its next run, and that you should update or remove the override.",
        "**Fix:** correct how the setting is written, and do not delete one that is in effect just to clear the report: "
        "without `forbid_purge_in_headless`, the headless purge guard is off, and without "
        "`force_source_authority_in_headless`, a headless rename of an official skill halts unless you pass "
        "`--acknowledge-official`.",
        "A key above the `[workflow]` line has never applied, so deleting it changes nothing, while moving it below the "
        "line turns it on.",
        "Ferris has no `on_complete`, so delete it from his file.",
        "Delete a key that SKF removed too, such as `scoring_rules_path`: it does nothing."]
    rows = re.findall(r"^\| (\w+)(?: Skill)? `([a-z_]+)` \| `([^`]+)` \|$", entry, re.M)
    assert [form for _, _, form in rows] == [
        form for form, files in TYPED_FORMS.items() if "docs/troubleshooting.md" in files], rows
    skills = {"Drop": "skf-drop-skill", "Rename": "skf-rename-skill", "Test": "skf-test-skill", "Campaign": "skf-campaign"}
    for name, key, form in rows:
        assert form.startswith(f"{key} = ") and key in _settings(skills[name]), (name, key, form)

    # "work in either form": the two readers that are scripts, then the bindings of the two an agent reads.
    activation = _script(SRC / "skf-drop-skill" / "scripts" / "drop-roster.py").activation
    for table, on in (({"forbid_purge_in_headless": "true"}, True), ({"forbid_purge_in_headless": True}, True),
                      ({"forbid_purge_in_headless": False}, True), ({"forbid_purge_in_headless": "false"}, True),
                      ({"forbid_purge_in_headless": ""}, False), ({}, False)):
        assert activation(json.dumps({"workflow": table}).encode("utf-8"))[0]["purge_forbidden"] is on, table
    number = _script(SRC / "skf-campaign" / "scripts" / "campaign-quality-gate.py")._number
    assert (number("85"), number("77.5")) == (85, 77.5)
    assert ('`{forceSourceAuthorityInHeadless}` ← true when `workflow.force_source_authority_in_headless` is `"true"` '
            "or the TOML boolean `true`, else false") in _read(SRC / "skf-rename-skill" / "SKILL.md")
    assert "`{defaultThreshold}` ← `workflow.default_threshold` when it is non-empty" in _read(TEST_SKILL / "SKILL.md")
