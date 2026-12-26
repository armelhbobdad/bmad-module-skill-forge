#!/usr/bin/env python3
"""Update Skill repairs the 13.0.0 dogfood run found in its step prose (14.0.0).

Step prose is not executed by any test, so these checks pin the clauses and run the helpers they name:

- Priority 8 places a zero-usage export's call where Test Skill's usage count reads it: SKILL.md's first
  usage-synonym section, which `usage-scope` counts in a single-body and a split-body read alike, or a new
  `## Usage` section when there is none.
- gap-spot-check.md §5 prints the reclassified and forwarded counts, so its numbers add up to `{gap_count}`.
- write.md §4's Mode line names all three `update_mode` values and its Trigger line has a test-report form.
- write.md §5's Gotchas changed trigger waits in gap-driven mode as Headline exports changed does.
- Priority 4 keeps the documentation of an export that cites another declaration of its name, and reads the source
  for one whose extraction record repeats the signature the test rejected (14.1.0 storybook repair).
- A docs-only gap-driven repair runs no workspace drift guard and no path check, its report adds no skip note,
  and its unresolved halt gives advice a skill with no source can follow.
- The unconsumed test report prompt and init's log line leave a null score out.
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
UPDATE_REFS = REPO / "skills" / "skf-update-skill" / "references"
SCRIPTS = REPO / "skills" / "bmod-skf" / "scripts"
MERGE = UPDATE_REFS / "merge.md"
WRITE = UPDATE_REFS / "write.md"
SPOT_CHECK = UPDATE_REFS / "gap-spot-check.md"
GAP_DRIVEN = UPDATE_REFS / "gap-driven.md"
LOAD_BASELINE = UPDATE_REFS / "load-baseline.md"
REPORT = UPDATE_REFS / "report.md"
SCAN = SCRIPTS / "skf-scan-skill-md-structure.py"
BUILD = SCRIPTS / "skf-build-change-manifest.py"
EM_DASH = "\u2014"


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _slice(text: str, start: str, end: str | None) -> str:
    """The text from `start`, found exactly once, up to the next `end` (or the end of the text)."""
    assert text.count(start) == 1, f"start marker not found exactly once: {start!r}"
    i = text.index(start)
    if end is None:
        return text[i:]
    j = text.find(end, i + len(start))
    assert j != -1, f"end marker {end!r} not found after {start!r}"
    return text[i:j]


def _load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# --------------------------------------------------------------------------
# Priority 8: a zero-usage export's call lands in the counted usage scope
# --------------------------------------------------------------------------

ZERO_USAGE_BULLET = "- **A zero-usage finding** (an entry whose `category` is `structural`"
# 14.0.0 review: the change-manifest entry merge reads has no title, so the bullet keys on the entry's own fields and
# reads the title's prefix from gaps.json, a prefix the test lane's rewording of the title keeps. The prefix is
# required: a structural entry with a name can also be another finding about that export (round 2 of the review).
RECOGNISED = ("(an entry whose `category` is `structural`, whose `name` is not null and whose title in "
              "`{run_dir}/gaps.json`, read by its `gap_id`, starts `naive-coherence: exported`, then its kind and "
              "name, then `is not referenced`)")
FIRST_SECTION = ("add one call of the export to a usage-synonym section of SKILL.md, the first one: the section of "
                 "SKILL.md's first heading whose full text, in any case, is a usage synonym")
EVERY_BODY = ("Test Skill's usage count (`skf-scan-skill-md-structure.py usage-scope`) reads that section whichever "
              "body it reads the skill as, single or split")
# Round 2 of the review: a missing usage section and a zero-usage export can be found in one run.
MISSING_USAGE_FIRST = ("Find that heading in SKILL.md as this priority's other edits leave it: when the entries also "
                       "hold a `naive-coherence: missing required section: usage` gap, fix that one first, whatever "
                       "the entries' order, and place the call in the section it adds.")
NO_HEADING = ("When SKILL.md still has no usage-synonym heading, add a `## Usage` section just before "
              "`## Key API Summary` and place the call there.")
CALL_SOURCE = ("Take the call's form (its arguments and what it returns) from the export's provenance-map entry and "
               "the source line that entry cites, never from the remediation's words; when "
               "`{workspace_drift_status}` is `overridden`, take it from the provenance-map entry alone")
DOCS_ONLY_CITATION = "the `[EXT:]` or `[QMD:]` citation of its source for a docs-only entry, which cites no source line"


def test_priority_8_places_a_zero_usage_call_where_the_usage_count_reads_it():
    """The bullet names the one section every body mode counts, lists the usage synonyms, adds a `## Usage` section
    when there is none, and takes the call's form from the map (the map entry alone under a drift override)."""
    p8 = _slice(_read(MERGE), "**Priority 8: Process STRUCTURAL_FIX entries", "**If no STRUCTURAL_FIX entries:**")
    bullet = _slice(p8, ZERO_USAGE_BULLET, "\n")
    for clause in (RECOGNISED, FIRST_SECTION, EVERY_BODY, MISSING_USAGE_FIRST, NO_HEADING, CALL_SOURCE,
                   DOCS_ONLY_CITATION):
        assert clause in bullet, clause
    assert bullet.index(MISSING_USAGE_FIRST) < bullet.index(NO_HEADING)
    scan = _load(SCAN, "skf_scan_usage_scope_dogfood")
    for synonym in scan.REQUIRED_SYNONYMS["usage"]:
        assert f"`{synonym}`" in bullet, synonym
    for gone in ("its title says", "In a single-body skill (no `*.md` file under `references/`)",
                 "the one structural gap Test Skill gives an export", "a call in another section"):
        assert gone not in bullet, gone
    assert EM_DASH not in bullet
    assert p8.index(ZERO_USAGE_BULLET) < p8.index("- **A split-body consistency finding**")
    ledger = (REPO / "skills" / "skf-test-skill" / "scripts" / "gap-ledger.py").read_text(encoding="utf-8")
    assert 'f"naive-coherence: exported {kind} `{name}` is not referenced' in ledger, "the prefix the bullet reads"
    assert 'f"naive-coherence: missing required section: {family}"' in ledger, "the gap the bullet fixes first"


SKILL_MD = """---
name: demo
description: Demo skill.
---

# demo

## Overview

The demo library.

{usage}
## Key API Summary

| Function | Kind | Purpose | Key parameters |
| --- | --- | --- | --- |
| `parse` | function | Parse a value | `parse(text)` |

## Full API Reference

### parse(text)

Parses `text` and returns a value, raising on bad input. Every option is listed here.
"""
QUICK_START = "## Quick Start\n\n```python\nimport demo\n{call}\n```\n\n"
WORKFLOWS = "## Common Workflows\n\n```python\n{call}\n```\n\n"
USAGE = "## Usage\n\n```python\n{call}\n```\n\n"


def _usage_scope(tmp_path: Path, usage: str, body: str, reference: str | None = None) -> dict:
    (tmp_path / "SKILL.md").write_text(SKILL_MD.format(usage=usage), encoding="utf-8")
    if reference is not None:
        (tmp_path / "references").mkdir(exist_ok=True)
        (tmp_path / "references" / "api.md").write_text(f"# API\n\n```python\n{reference}\n```\n",
                                                        encoding="utf-8")
    proc = subprocess.run([sys.executable, str(SCAN), "usage-scope", str(tmp_path / "SKILL.md"), "--exports", "-",
                           "--body", body],
                          input=json.dumps(["parse"]), capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    return json.loads(proc.stdout)


def _unused(result: dict) -> list[str]:
    return [export["name"] for export in result["zero_usage"]]


@pytest.mark.parametrize("body", ["single", "split"])
def test_a_call_in_the_first_usage_section_counts_in_either_body(tmp_path, body):
    """The run behind the bullet: the call in `## Quick Start`, the first usage-synonym section, clears the finding
    whether Test Skill reads the skill as single-body or split-body (a skill with a `references/` file and real
    `## Full` content can be read either way, coherence-naive.md §2.4)."""
    usage = QUICK_START.format(call="demo.load()") + WORKFLOWS.format(call="demo.load()")
    usage = usage.replace("demo.load()", "demo.parse(text)", 1)
    assert _unused(_usage_scope(tmp_path, usage, body, reference="demo.load()")) == []


@pytest.mark.parametrize("body, unused", [
    pytest.param("single", ["parse"], id="a-reference-file-single-body"),
    pytest.param("split", [], id="a-reference-file-split-body"),
])
def test_a_call_in_a_reference_file_counts_only_in_a_split_body(tmp_path, body, unused):
    """Why the bullet names a SKILL.md usage section: a call in a `references/` file counts for a split-body read
    but not a single-body one, and merge does not know which the next run makes. How many usage sections a
    single-body read counts is the scanner's to decide (the Test Skill lane widens it), so no case here rests on
    a later usage section."""
    usage = QUICK_START.format(call="demo.load()") + WORKFLOWS.format(call="demo.load()")
    assert _unused(_usage_scope(tmp_path, usage, body, reference="demo.parse(text)")) == unused


def test_a_usage_section_added_where_there_was_none_counts(tmp_path):
    """No usage-synonym heading: usage-scope counts nothing until the repair adds `## Usage` before the Key API
    Summary, as the bullet says."""
    calling = "## Calling the API\n\n```python\ndemo.parse(text)\n```\n\n"
    assert _unused(_usage_scope(tmp_path, calling, "single")) == ["parse"]
    assert _unused(_usage_scope(tmp_path, calling + USAGE.format(call="demo.parse(text)"), "single")) == []


# --------------------------------------------------------------------------
# gap-spot-check.md §5: the summary's numbers add up to {gap_count}
# --------------------------------------------------------------------------

SUMMARY_TAIL = ("Reclassified (internal, unreachable from the public surface): {reclassified_count}. Forwarded to "
                "merge without a spot-check (structural fixes, metadata updates): {forwarded_count}.\"")
SUMMARY_BINDINGS = ("Display the summary below, with the `counts` §4 bullet 2 printed, `{reclassified_count}` its "
                    "`counts.reclassified` and `{forwarded_count}` the number of its `forwarded[]` entries, so the "
                    "numbers add up to `{gap_count}`:")


def _forwarded_entry(gap_id: str, change: str) -> dict:
    return {"name": None, "gap_id": gap_id, "category": "structural", "severity": "Medium", "remediation": "Fix.",
            "remediation_paths": [], "resolved_paths": [], "rejected_paths": [], "change_category": change,
            "map_match": {"status": "not-found", "entry": None, "candidates": []}}


@pytest.mark.parametrize("changes", [
    pytest.param(["STRUCTURAL_FIX"], id="one-structural-fix"),
    pytest.param(["STRUCTURAL_FIX", "metadata update", "STRUCTURAL_FIX"], id="structural-and-metadata"),
])
def test_the_repair_summary_counts_every_gap(changes):
    """A manifest of forwarded entries only: every outcome count is 0, so without the forwarded count the summary
    would read `Verified 0/1` and account for none of the gaps."""
    five = _slice(_read(SPOT_CHECK), "### 5. Display the Repair Summary and Route", None)
    assert SUMMARY_BINDINGS in five and SUMMARY_TAIL in five
    build = _load(BUILD, "skf_build_change_manifest_dogfood")
    manifest = {"mode": "gap-driven", "entries": [_forwarded_entry(f"GAP-{i:03}", change)
                                                  for i, change in enumerate(changes, 1)]}
    _, summary = build.gap_records(manifest, {"entries": []}, source_root=None)
    assert summary["status"] == "written"
    printed = sum(summary["counts"].values()) + len(summary["forwarded"])
    assert printed == summary["gap_count"] == len(changes)
    assert summary["counts"]["reclassified"] == 0 and len(summary["forwarded"]) == len(changes)


# --------------------------------------------------------------------------
# write.md: the evidence report's Mode and Trigger, and the gap-driven Gotchas changed trigger
# --------------------------------------------------------------------------

def test_the_update_operation_names_every_mode_and_the_test_report_trigger():
    """§4's template lists the three `update_mode` values report.md names and a test-report Trigger that names
    `{test_report_run_id}`, and one sentence says which Trigger each run writes."""
    four = _slice(_read(WRITE), "### 4. Write Updated evidence-report.md", "### 5. Regenerate context-snippet.md")
    assert "**Mode:** {normal / gap-driven / degraded}\n" in four
    assert "**Trigger:** {manual / audit-skill chain / test report {test_report_run_id}}\n" in four
    assert ("**Trigger and Mode:** `Mode` is `{update_mode}`. A gap-driven run writes the test-report Trigger, with "
            "the `{test_report_run_id}` of the report it applied, whether `--from-test-report` or load-baseline.md "
            "§4b's [G] started it; any other run writes `audit-skill chain` when audit-skill started it, else "
            "`manual`.") in four
    for mode in ("`normal`", "`gap-driven`", "`degraded`"):
        assert mode in _read(REPORT), mode
    assert "[G] Repair the gaps it lists" in _read(LOAD_BASELINE)


def test_gotchas_changed_waits_in_gap_driven_mode_as_headline_exports_does():
    """A gap-driven repair regenerates the snippet for its gotchas only when a prior pitfall was dropped as
    already carried; a slot-order or no-slot difference waits for the next export, which runs the same §3a."""
    five = _slice(_read(WRITE), "### 5. Regenerate context-snippet.md", None)
    headline = _slice(five, "- **Headline exports changed**", "\n")
    gotchas = _slice(five, "- **Gotchas changed**", "\n")
    assert "In gap-driven mode it fires only when" in headline and "waits for the next export" in headline
    assert ("In gap-driven mode it fires only when `resolve` drops a pitfall of the prior line for the reason "
            "`already-carried` (no current source has backed it for a whole cycle): a line that differs by slot "
            "order, a new gotcha in a free slot or a `no-slot` drop alone waits for the next export, which runs "
            "the same §3a.") in gotchas
    assert "this run's evidence report" not in gotchas


# --------------------------------------------------------------------------
# merge.md Priority 4: documentation of another declaration of the name
# --------------------------------------------------------------------------

ANOTHER_DECLARATION = "- **Gap-driven `MODIFIED_EXPORT` documented from another declaration**"


def test_priority_4_keeps_the_documentation_of_another_declaration():
    """cocoindex-code-cli's `search`: the map holds client.py:407, SKILL.md documents the MCP tool it cites at
    server.py:90. Merge keeps that documentation, rewrites nothing from the record and names the probable false
    positive; it adds no second signature beside it."""
    p4 = _slice(_read(MERGE), "**Priority 4", "**Priority 5")
    bullet = _slice(p4, ANOTHER_DECLARATION, "\n")
    for clause in ("carries its own `[SRC:]` or `[AST:]` citation of another file than the map entry its "
                   "spot-check located, or of another declaration of the name in that file",
                   "Keep the documentation as it stands, take nothing from the record for it",
                   "`gap-on-another-declaration: {gap_id}:", "the gap is probably a Test Skill false positive",
                   "This bullet comes before the two below for such an export."):
        assert clause in bullet, clause
    assert p4.index(ANOTHER_DECLARATION) < p4.index(REPEATS) < p4.index(FROM_THE_RECORD) < \
        p4.index("- **Gap-driven `MODIFIED_EXPORT` recorded `unknown` or `missing`**")
    assert "signature next to" not in bullet and EM_DASH not in bullet


REPEATS = "- **Gap-driven `MODIFIED_EXPORT` whose record repeats the form the gap rejects**"
FROM_THE_RECORD = "- **Gap-driven `MODIFIED_EXPORT`:** its fresh extraction is its record in `files`"


def test_priority_4_reads_the_source_when_the_record_repeats_the_rejected_form():
    """storybook 11.0.7: the record of `SectionRow`, `storyBlockIdFromId` and `onMockCall` held the very signature the
    test rejected, so merge wrote it again. Only the form the gap rejects counts: in oms-cognee 1.6.2 (GAP-001, GAP-077) a
    reference file already gave the right one, which the record must still bring to SKILL.md. The bullet stands before the one that reads the record, names the types of
    the file itself (`onMockCall`'s private `Listener`, not the public one), and gives one of two warnings. What it
    writes reaches the provenance map through merge-records.json, whose form the block of section 6 gives."""
    merge = _read(MERGE)
    p4 = _slice(merge, "**Priority 4", "**Priority 5")
    bullet = _slice(p4, REPEATS, "\n")
    for clause in ("its record's signature, parameters and return type are the ones its gap's `issue` in "
                   "`{run_dir}/gaps.json` quotes as documented",
                   "A record that gives any other form, one that another file already documents included, takes the "
                   "bullet below, which writes it to every file that documents the export",
                   "or its parameters and return type are the ones its map entry holds under `extracted_signature`, which "
                   "an earlier repair put aside): the record cannot repair the gap",
                   "Read the declaration at the line the spot-check located",
                   "and the types it names in that same file, and write what they declare: a component by its props "
                   "type, a parameter by the file's own type",
                   "Write out, never name, a type whose name the skill documents or the package exports as another type",
                   "never the gap's words",
                   "When that reading, its types included, gives the form the gap rejects, change nothing and add "
                   "`gap-not-in-source: {gap_id}` "
                   "to `warnings[]`",
                   "add `signature-read-from-source: {gap_id}: {file}:{line}`",
                   "This bullet comes before the one below for such an export."):
        assert clause in bullet, clause
    assert EM_DASH not in bullet
    records = _slice(merge, "In gap-driven mode, write what step 5's `apply` reads from merge", "SKF_JSON\n```")
    assert ("An export whose signature Priority 4 read from the source (`signature-read-from-source`) is the other "
            "exception, whether or not the map holds it") in records
    shown = json.loads(records[records.index('{"exports"'):])["exports"]
    assert [set(e) for e in shown] == [{"export_name", "export_type", "params", "return_type"},
                                       {"export_name", "params", "return_type", "read_from_source"}]
    assert shown[1]["read_from_source"] == "<file>:<line>"


# --------------------------------------------------------------------------
# A docs-only gap-driven repair: no drift guard, no path check
# --------------------------------------------------------------------------

DOCS_ONLY_GUARD = ("**A docs-only skill** (`source_type: \"docs-only\"`, the skill §1 passes no `--source-root` for) "
                   "has no source tree and no pinned commit, so there is nothing to guard: run no guard, bind "
                   "`{workspace_drift_status}` ← `skipped` and `{head_short_sha}` and `{pinned_short_sha}` to empty "
                   "strings")


def test_a_docs_only_repair_runs_no_drift_guard():
    """tessl-cli's metadata records no source_root or source_commit: §3 binds `skipped`, the status the guard's
    dispatch already treats as `ok`, instead of running the helper on an improvised folder."""
    three = _slice(_read(GAP_DRIVEN), "### 3. Verify the Workspace Holds the Pinned Commit", None)
    assert DOCS_ONLY_GUARD in three
    assert three.index(DOCS_ONLY_GUARD) < three.index("Otherwise, before reading any source, run the guard") < \
        three.index('uv run {checkWorkspaceDriftHelper} "{source_root}"')
    assert "- **`ok` or `skipped`** (helper exit 0)" in three


def test_a_docs_only_repair_skips_the_path_check():
    """load-baseline.md §6: the gap-driven bullet no longer sends a docs-only repair to the path check that halts
    a headless run on its empty `{source_root}`."""
    six = _slice(_read(LOAD_BASELINE), "### 6. Resolve the Source", "### 6b. Prepare the Source Tree")
    docs_only = _slice(six, "- **Docs-only skill**", "\n")
    gap_driven = _slice(six, "- **Gap-driven mode**", "\n")
    assert "Skip §6b and the path check below" in docs_only
    assert gap_driven.endswith("Skip §6b and §6c and run the path check below, unless the skill is docs-only: the "
                               "bullet above skips the path check in every mode, gap-driven included, since there "
                               "is no source folder to check.")


def test_a_docs_only_skip_adds_no_report_note():
    """14.0.0 review: §3 now binds `skipped` for a docs-only skill without running the guard, so there is no
    `skip_reason` for report.md's skip note to print."""
    row = _slice(_read(REPORT), "- `gap-driven.md §3` skipped the workspace-drift guard", "\n")
    assert row.endswith("A docs-only skill's skip adds no note: §3 runs no helper for it, so there is no "
                        "`skip_reason`, and a skill with no source tree has no drift to report")


def test_a_docs_only_unresolved_halt_gives_docs_only_advice():
    """14.0.0 review: a docs-only skill has no file:line to add to a Source field or a Remediation, so its halt
    offers a re-run of Test Skill and the downgrade instead."""
    halt = _slice(_read(SPOT_CHECK), "   - **`unresolved`:**", "   - **`needs-judgment`:**")
    assert "a) Add a `file:line` citation to the Gap Report `Source:` field." in halt
    docs_only = _slice(halt, "For a docs-only skill (`source_type: \"docs-only\"`)", "Step 4 (merge) has not run")
    assert "a) Re-run Test Skill: a docs-only skill's exports come from its documentation" in docs_only
    assert "b) Downgrade the gap(s) to Medium/Low/Info" in docs_only
    assert "file:line" not in docs_only.split("```", 1)[1], "the docs-only fix list names no source citation"


def test_update_skill_leaves_a_null_score_out():
    """14.0.0 review: as export's §4b does, the unconsumed-report prompt and init's log line print no `score null`."""
    interactive = _slice(_read(LOAD_BASELINE), "- **Interactive:** present the choice below", "\n")
    assert ("leaving out `, score {score}` when its `score` is null (a report that records no score, as a hard-gate "
            "FAIL can), so it reads `({testResult})`") in interactive
    init = _read(UPDATE_REFS / "init.md")
    assert "with its `testResult`, `score` and `source`, its `score` left out when null," in init
