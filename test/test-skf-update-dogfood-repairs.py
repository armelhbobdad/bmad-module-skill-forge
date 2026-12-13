#!/usr/bin/env python3
"""Update Skill repairs the 13.0.0 dogfood run found in its step prose (13.1.0).

Step prose is not executed by any test, so these checks pin the clauses and run the helpers they name:

- Priority 8 places a zero-usage export's call where Test Skill's usage count reads it: a single-body skill's
  first usage-synonym section, never a later one such as `## Common Workflows`, which `usage-scope` does not
  count.
- gap-spot-check.md §5 prints the reclassified and forwarded counts, so its numbers add up to `{gap_count}`.
- write.md §4's Mode line names all three `update_mode` values and its Trigger line has a test-report form.
- write.md §5's Gotchas changed trigger waits in gap-driven mode as Headline exports changed does.
- Priority 4 keeps the documentation of an export that cites another declaration of its name.
- A docs-only gap-driven repair runs no workspace drift guard and no path check.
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

ZERO_USAGE_BULLET = "- **A zero-usage finding** (naive coherence:"
SINGLE_BODY_SCOPE = ("In a single-body skill (no `*.md` file under `references/`), that is the section of SKILL.md's "
                     "first heading whose full text, in any case, is a usage synonym")
LATER_SECTION = ("a later usage section, such as a `## Common Workflows` after a `## Quick Start`, and the Key API "
                 "Summary or Key Exports list are outside it, so a call there leaves the export unused")
SPLIT_BODY_SCOPE = ("In a split-body skill, it is any usage section of SKILL.md, its `## Key API Summary`, "
                    "`## Pattern Surface` or `## Key Exports` section, or any `references/*.md` file.")
CALL_SOURCE = ("Take the call's form (its arguments and what it returns) from the export's provenance-map entry and "
               "the source line that entry cites, never from the remediation's words")


def test_priority_8_places_a_zero_usage_call_where_the_usage_count_reads_it():
    """The bullet names the scope `usage-scope` counts, lists its usage synonyms, and cites the source line."""
    p8 = _slice(_read(MERGE), "**Priority 8: Process STRUCTURAL_FIX entries", "**If no STRUCTURAL_FIX entries:**")
    bullet = _slice(p8, ZERO_USAGE_BULLET, "\n")
    for clause in (SINGLE_BODY_SCOPE, LATER_SECTION, SPLIT_BODY_SCOPE, CALL_SOURCE):
        assert clause in bullet, clause
    scan = _load(SCAN, "skf_scan_usage_scope_dogfood")
    for synonym in scan.REQUIRED_SYNONYMS["usage"]:
        assert f"`{synonym}`" in bullet, synonym
    assert EM_DASH not in bullet
    assert p8.index(ZERO_USAGE_BULLET) < p8.index("- **A split-body consistency finding**")


SINGLE_BODY = """---
name: demo
description: Demo skill.
---

# demo

## Overview

The demo library.

## Quick Start

```python
import demo
{quick_start}
```

## Common Workflows

```python
{workflows}
```

## Key API Summary

| Function | Purpose | Key parameters |
| --- | --- | --- |
| `parse` | Parse a value | `value` |
"""


@pytest.mark.parametrize("quick_start, workflows, zero_usage", [
    pytest.param("demo.load()", "demo.parse(text)", ["parse"], id="call-in-a-later-usage-section"),
    pytest.param("demo.parse(text)", "demo.load()", [], id="call-in-the-first-usage-section"),
])
def test_usage_scope_counts_only_the_first_usage_section_of_a_single_body(tmp_path, quick_start, workflows,
                                                                            zero_usage):
    """The run behind the bullet: a call in `## Common Workflows`, the second usage-synonym section, leaves the
    export in `zero_usage[]`; the same call in `## Quick Start`, the first, clears it."""
    skill_md = tmp_path / "SKILL.md"
    skill_md.write_text(SINGLE_BODY.format(quick_start=quick_start, workflows=workflows), encoding="utf-8")
    proc = subprocess.run([sys.executable, str(SCAN), "usage-scope", str(skill_md), "--exports", "-"],
                          input=json.dumps(["parse"]), capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    result = json.loads(proc.stdout)
    assert [section["heading"] for section in result["scope"]["sections"]] == ["Quick Start"]
    assert [export["name"] for export in result["zero_usage"]] == zero_usage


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
                   "This bullet comes before the one above for such an export."):
        assert clause in bullet, clause
    assert p4.index("- **Gap-driven `MODIFIED_EXPORT`:**") < p4.index(ANOTHER_DECLARATION) < \
        p4.index("- **Gap-driven `MODIFIED_EXPORT` recorded `unknown` or `missing`**")
    assert "signature next to" not in bullet and EM_DASH not in bullet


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
        three.index("uv run {checkWorkspaceDriftHelper} <source-root>")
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
