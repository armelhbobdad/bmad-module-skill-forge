#!/usr/bin/env python3
"""Pins and fixtures: audit-skill classifies drift from the helper JSON it
saves in the audited version's folder.

#589 (audit part): step 3 saves skf-structural-diff.py's result with `-o` in
this run's stage data folder `{forge_version}/.skf-audit/{timestamp}/`,
looks for relocated exports with ccc over the saved diff's removed[] and
diffs again, and saves the Script/Asset hash comparison beside it; step 4
saves its rows as semantic findings. A compose-mode stack has no source
tree, so step 1 sends it to step 1c, which saves its constituents' freshness
in place of steps 2 to 4. Step 5 projects the saved files with
skf-severity-classify.py and classifies the findings file through a file
path. These tests keep the prose on that contract and run the prose's own
commands against the real helpers:
- 40 line-only changes score MINOR, and 15 added exports grade HIGH and
  route to update-skill however step 3 rolls them up;
- a relocation the snapshot helper adds turns a CRITICAL removal into a
  MEDIUM move on the second diff;
- a signature's quotes reach the classification intact through the findings
  file;
- a stack diff groups by library, and a snapshot without the library is the
  helper error §1 sends back to step 2's file;
- a compose stack whose only change is a drifted constituent takes the
  compose route, grades HIGH and routes to update-skill, where a source diff
  would have read every entry as removed;
- every type and category the prose maps a source to is one the helper
  grades;
- the stage data folder keeps the version folder SKF's own for drop-skill
  and rename-skill, where a bare new name would not.

#589 (audit part, BMad Builder determinism-5): step 3 §5 and step 5 §3
print their tables with the skill's render-drift-tables.py from the saved
JSON, so 15 added exports in one file read as one rollup row of each and
still grade HIGH (test-skf-render-drift-tables.py tests the renderer).

#597 (audit part): init §1 binds one audited version from
skf-skill-inventory.py resolve in every branch, and `{forge_version}` and the
provenance map come from it, so the manifest-lag default [N] reads and writes
the `active` link's version folder, and the gate says when that version has
no provenance map.

#587 (audit part): the drift report's frontmatter holds the run context each
step writes, report.md builds its Provenance table from it, and every run
creates a fresh report.

#599 (audit part, BMad Builder enhancement-8): step 1 §7 shows the
baseline and goes on, stopping for confirmation only when the tier dropped
below the compile tier or the provenance map is more than 90 days old, and
there [X] stops the run (user-cancelled) with the baseline-only report.

#594 and #599 (audit part): the baseline a skill records decides its route.
A skill with no provenance map stops at step 1 (`no-baseline`) and names
Test Skill, since degraded mode had no baseline downstream; a docs-only
skill goes from step 1 to step 5a, whose saved comparison step 5 grades, so
a changed document makes it SIGNIFICANT and routes to update-skill, and a
comparison that reached no document halts instead of scoring CLEAN; a
code-mode stack is re-indexed from the project root and diffed by library
(#589). No stage keeps a by-hand fallback for a helper: On Activation checks
them, and the supplementary checks skip with a note.

#702: step 1 binds the skill's scope type as update-skill does (metadata.json,
else its brief), and a public-api skill's snapshot marks its exports by the
public surface, so the exports off it that the map lacks leave added[] for
not_public[]: they grade nothing, count in no Total Drift Items and read as
one note in step 3's tables.

#1110 (audit part): On Activation step 3 binds the drift report template as
the file it names, and step 4 halts (`template-missing`, exit 3) before the
run folder and the first question when it names no readable file, so a bad
override no longer has an undefined outcome in step 1.

#1131: step 5 §1 records each judgment the projection leaves open as a flag
on its command (`--set-category`, `--pair-move`), never as an edit of the
findings file, and the projection settles a changed signature's category
from the diff's fields; step 3 §1b lists the relocation candidates with one
helper call, run here on a git tree before the relocate line.

#1130: step 4 runs its claim checks in the main thread and saves one row set,
optional fields included, that render-drift-tables.py prints and step 5
classifies, with no New Patterns table; steps 1c and 5a and report §3 print
their sections from the saved files; and build-result-context.py states the
route rule once, so every route check here runs its next_workflow().

#1133: the stage files keep the instructions they act on. Step 3 has no
section restating the saved diff's sets (the helpers' docstrings and step 5
hold them), report.md's version note states its guarantee with no other
skill's section, §5 closes with the recommendation §2 chose, no halt logs
a line of its own, and only health-check.md keeps a frontmatter
comment.

Every slicer asserts its markers, so a renamed heading fails instead of
passing vacuously.
"""

from __future__ import annotations

import ast
import hashlib
import importlib.util
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC = REPO_ROOT / "skills"
AUDIT = SRC / "skf-audit-skill"
REFS = AUDIT / "references"
SKILL = AUDIT / "SKILL.md"
HEADLESS = REFS / "headless-contract.md"
INIT = REFS / "init.md"
COMPOSE = REFS / "constituent-freshness.md"
DOC_DRIFT = REFS / "doc-drift.md"
CITATIONS = REFS / "stack-citations.md"
RE_INDEX = REFS / "re-index.md"
STRUCTURAL = REFS / "structural-diff.md"
SEMANTIC = REFS / "semantic-diff.md"
SEVERITY = REFS / "severity-classify.md"
REPORT = REFS / "report.md"
TEMPLATE = AUDIT / "assets" / "drift-report-template.md"
SCRIPTS = SRC / "bmod-skf" / "scripts"
INVENTORY = SCRIPTS / "skf-skill-inventory.py"
DIFF = SCRIPTS / "skf-structural-diff.py"
CLASSIFY = SCRIPTS / "skf-severity-classify.py"
HASH_CONTENT = SCRIPTS / "skf-hash-content.py"
LOAD_PROVENANCE = SCRIPTS / "skf-load-provenance.py"
SNAPSHOT = SCRIPTS / "skf-extraction-snapshot.py"
DETECT_DOCS = SCRIPTS / "skf-detect-docs.py"
EMITTER = SCRIPTS / "skf-emit-result-envelope.py"
RENDER = AUDIT / "scripts" / "render-drift-tables.py"
RESULT_CONTEXT = AUDIT / "scripts" / "build-result-context.py"
COMPARE_FILE_HASHES = SCRIPTS / "skf-compare-file-hashes.py"
AUDIT_SCHEMA = SCRIPTS / "schemas" / "skf-audit-result-envelope.v1.json"
# The script each prose placeholder names, for running a prose command.
PROSE_SCRIPTS = {
    "{extractionSnapshotHelper}": SNAPSHOT,
    "{structuralDiffHelper}": DIFF,
    "{severityClassifyHelper}": CLASSIFY,
    "{compareConstituentHashesHelper}": HASH_CONTENT,
    "{skillInventoryHelper}": INVENTORY,
    "{loadProvenanceHelper}": LOAD_PROVENANCE,
    "{compareDocHashesHelper}": DETECT_DOCS,
    "{emitEnvelopeHelper}": EMITTER,
    "{renderDriftTablesScript}": RENDER,
    "{compareFileHashesHelper}": COMPARE_FILE_HASHES,
    "{forgeTierRwHelper}": SCRIPTS / "skf-forge-tier-rw.py",
}

STAGE_DATA = "{forge_version}/.skf-audit/{timestamp}"
TIMESTAMP = "20260101-000000"
DIFF_CMD = ('uv run {structuralDiffHelper} "{provenanceMap}" "{extractionSnapshot}" '
            '-o "{auditDataFolder}/structural-diff.json"')
RULES_CMD = "uv run {severityClassifyHelper} --rules --format markdown"
PROJECT_CMD = ('uv run {severityClassifyHelper} --from-diff "{auditDataFolder}/structural-diff.json" '
               '--file-drift "{auditDataFolder}/file-drift.json" '
               '--semantic "{auditDataFolder}/semantic-findings.json" -o "{auditDataFolder}/findings.json"')
COMPOSE_PROJECT_CMD = ('uv run {severityClassifyHelper} --constituents "{auditDataFolder}/constituent-freshness.json" '
                       '-o "{auditDataFolder}/findings.json"')
CLASSIFY_CMD = ('uv run {severityClassifyHelper} "{auditDataFolder}/findings.json" '
                '-o "{auditDataFolder}/severity.json"')
CONSTITUENT_CMD = ('uv run {compareConstituentHashesHelper} compare-constituent-hashes "{provenanceMap}" '
                   '--skills-root "{project-root}" > "{auditDataFolder}/constituent-freshness.json"')
NORMALIZE_CMD = 'uv run {loadProvenanceHelper} normalize "{provenanceMap}" --age-from-last-update'
RESOLVE_CMD = ("uv run {skillInventoryHelper} resolve \"{skills_output_folder}\" --skill '{skill_name}' "
               '--forge-data-folder "{forge_data_folder}"')
BINDING_RE = re.compile(r"`(\{[A-Za-z_]+\})` ← `([a-z_.]+)`")
# A table and its category in semantic-diff.md §4's mapping.
SEMANTIC_RE = re.compile(r"([A-Z][a-z]+ [A-Z][a-z]+) `([a-z_]+)`")
# The run context the drift report's frontmatter carries, by the step that writes it.
RUN_CONTEXT = {
    INIT: ("audited_version", "audited_version_reason", "manifest_version", "docs_only_skill", "scope_type",
           "is_stack_skill", "legacy_stack_provenance", "compose_mode_stack", "code_mode_stack",
           "provenance_map", "provenance_generated_at", "provenance_age_days", "provenance_age_source",
           "provenance_age_from", "baseline_ref",
           "baseline_commit", "audit_ref", "audit_ref_source", "audit_commit", "latest_tag",
           "remote_head", "upstream_fetch", "upstream_moved", "upstream_ref", "source_tree"),
    RE_INDEX: ("ast_fallback_files",),
    STRUCTURAL: ("applied_transforms",),
}
RUN_CONTEXT_IDS = ["init", "re-index", "structural-diff"]
# #1129: each flag that picks a route, with the stages that read it back from
# the drift report's frontmatter instead of from session memory.
ROUTE_FLAGS = {
    "docs_only_skill": (DOC_DRIFT, SEVERITY, REPORT),
    "scope_type": (RE_INDEX,),
    "is_stack_skill": (STRUCTURAL,),
    "legacy_stack_provenance": (STRUCTURAL,),
    "compose_mode_stack": (COMPOSE, SEVERITY, REPORT),
    "code_mode_stack": (CITATIONS,),
}
# Each Provenance row of report.md, with the frontmatter keys it shows.
PROVENANCE_ROWS = {
    "Audit Date": ("date",),
    "Forge Tier": ("forge_tier",),
    "Source Path": ("source_path", "source_tree"),
    "Skill Path": ("skill_path",),
    "Audited Version": ("audited_version", "audited_version_reason", "manifest_version"),
    "Provenance Map": ("provenance_map",),
    "Provenance Age": ("provenance_age_days", "provenance_age_from"),
    "AST fallback files": ("ast_fallback_files",),
    "Applied Transforms": ("applied_transforms",),
    "Baseline Ref / Commit": ("baseline_ref", "baseline_commit"),
    "Audit Ref / Commit": ("audit_ref", "audit_commit", "audit_ref_source"),
    "Upstream Latest": ("latest_tag", "remote_head", "upstream_fetch"),
    "Upstream Moved": ("upstream_moved", "upstream_ref"),
}

def _module(name: str, path: Path):
    module_spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(module_spec)
    module_spec.loader.exec_module(module)
    return module


classify_mod = _module("skf_severity_for_audit", CLASSIFY)
render_mod = _module("skf_render_drift_tables_for_audit", RENDER)
result_context_mod = _module("skf_audit_result_context_for_audit", RESULT_CONTEXT)


def _read(path: Path) -> str:
    assert path.is_file(), f"missing file: {path}"
    return path.read_text(encoding="utf-8")


def _slice(text: str, start: str, end: str) -> str:
    assert text.count(start) == 1, f"start marker not found exactly once: {start!r}"
    i = text.index(start)
    j = text.find(end, i + len(start))
    assert j != -1, f"end marker {end!r} not found after {start!r}"
    section = text[i:j]
    assert section.strip(), f"empty slice between {start!r} and {end!r}"
    return section


def _flow(text: str) -> str:
    """The text with each run of whitespace folded to one space."""
    return re.sub(r"\s+", " ", text)


def _frontmatter(path: Path) -> dict:
    match = re.match(r"^---\n(.*?)\n---\n", _read(path), re.S)
    assert match, f"{path.name} has no frontmatter"
    return yaml.safe_load(match.group(1))


def _fenced_line(text: str, needle: str) -> str:
    """The one line of a fenced block that holds `needle`."""
    lines = [line.strip() for block in re.findall(r"^```[a-z]*\n(.*?)^```", text, re.M | re.S)
             for line in block.splitlines() if needle in line]
    assert len(lines) == 1, f"expected one fenced line holding {needle!r}, found {lines}"
    return lines[0]


def _run_prose(command: str, values: dict[str, str]) -> subprocess.CompletedProcess:
    """Run a prose command as the step would, with `uv run {xHelper}` as the
    Python running the script and each `{placeholder}` filled in after the
    split, so a Windows path is never read as shell escapes."""
    words = shlex.split(command)
    assert words[:2] == ["uv", "run"] and words[2] in PROSE_SCRIPTS, command
    redirect = None
    if ">" in words:
        at = words.index(">")
        redirect, words = words[at + 1], words[:at]

    def fill(word: str) -> str:
        for name, value in values.items():
            word = word.replace(name, value)
        assert "{" not in word, f"unfilled placeholder in {word!r}"
        return word

    args = [sys.executable, str(PROSE_SCRIPTS[words[2]]), *(fill(w) for w in words[3:])]
    result = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", timeout=120, check=False)
    if redirect is not None:
        Path(fill(redirect)).write_bytes(result.stdout.encode("utf-8"))
    return result


def _write_json(path: Path, data) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(json.dumps(data, indent=2).encode("utf-8"))
    return path


def _load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _next_workflow(result: dict) -> str | None:
    """The route step 6 §1b's build-result-context.py works out, for a run
    whose upstream check found nothing (these fixtures have no upstream)."""
    return result_context_mod.next_workflow(result["by_severity"], None)


def _entry(name: str, file: str, line: int, **extra) -> dict:
    """A provenance-map entry, in the fields create-skill writes."""
    return {"export_name": name, "export_type": "function", "source_file": file, "source_line": line,
            "confidence": "T1", "extraction_method": "ast-grep", **extra}


def _export(name: str, file: str, line: int, **extra) -> dict:
    """A snapshot export, in the fields step 2 writes."""
    return {"name": name, "type": "function", "signature": f"def {name}()", "file": file, "line": line,
            "confidence": "T1", "extraction_method": "ast-grep", "ast_node_type": "function_definition",
            **extra}


class Audit:
    """One audit's version folder: the provenance map, the snapshot (none for
    a compose-mode stack) and this run's stage data folder, driven through
    the prose's own commands."""

    def __init__(self, tmp_path: Path, entries: list, exports: list | None, at_commit: tuple = (), **provenance):
        self.forge_version = tmp_path / "forge" / "demo" / "1.0.0"
        self.data = self.forge_version / ".skf-audit" / TIMESTAMP
        self.provenance = _write_json(self.forge_version / "provenance-map.json",
                                      {"entries": entries, **provenance})
        self.snapshot = self.forge_version / "extraction-snapshot.json"
        if exports is not None:
            _write_json(self.snapshot, {"exports": exports, **({"files_at_map_commit": at_commit} if at_commit else {})})
        self.data.mkdir(parents=True)
        self.values = {
            "{provenanceMap}": str(self.provenance),
            "{extractionSnapshot}": str(self.snapshot),
            "{auditDataFolder}": str(self.data),
            "{project-root}": str(tmp_path),
        }

    def run(self, path: Path, needle: str, extra: str = "") -> subprocess.CompletedProcess:
        return _run_prose(_fenced_line(_read(path), needle) + extra, self.values)

    def diff(self, extra: str = "") -> dict:
        result = self.run(STRUCTURAL, "-o \"{auditDataFolder}/structural-diff.json\"", extra)
        assert result.returncode in (0, 1), result.stdout + result.stderr
        assert json.loads(result.stdout)["status"] == "ok"
        return _load(self.data / "structural-diff.json")

    def project(self, needle: str = "--from-diff") -> list:
        result = self.run(SEVERITY, needle)
        assert result.returncode == 0, result.stdout + result.stderr
        self.sources = json.loads(result.stdout)["sources"]
        return _load(self.data / "findings.json")

    def classify(self, findings: list | None = None) -> dict:
        if findings is not None:
            _write_json(self.data / "findings.json", findings)
        result = self.run(SEVERITY, '"{auditDataFolder}/findings.json" -o')
        assert result.returncode == 0, result.stdout + result.stderr
        return _load(self.data / "severity.json")

    def render(self, path: Path) -> str:
        """The tables the stage's render command prints."""
        result = self.run(path, "{renderDriftTablesScript} ")
        assert result.returncode == 0, result.stdout + result.stderr
        return result.stdout


# --------------------------------------------------------------------------
# #589: the stages pass the helpers' JSON through files
# --------------------------------------------------------------------------


@pytest.mark.parametrize("path", [COMPOSE, STRUCTURAL, SEMANTIC, SEVERITY, REPORT],
                         ids=["constituent-freshness", "structural-diff", "semantic-diff", "severity", "report"])
def test_each_stage_names_this_runs_stage_data_folder(path):
    assert _frontmatter(path)["auditDataFolder"] == STAGE_DATA


def test_structural_diff_saves_the_diff():
    text = _read(STRUCTURAL)
    section = _slice(text, "### 1. Run the Deterministic Export Diff", "### 1b.")
    assert _fenced_line(section, "-o ") == DIFF_CMD
    flow = _flow(section)
    assert 'mkdir -p "{auditDataFolder}"' in flow
    assert "add `--group-by source_library`" in flow
    # No by-hand diff is left to fall back on (BMad Builder architecture-4).
    assert "Never diff them by hand" in flow
    for gone in ("Match by canonicalized export name", "Identify each export by its name and its file together",
                 "Quote style on string defaults", "Hash-prefix normalization"):
        assert gone not in text, gone


def test_a_diff_that_saved_nothing_halts_inside_the_contract():
    """Each exit-2 cause has its handling: the snapshot is fixed and the diff
    run again, a failed write is exit 4, and a map step 1 could read but the
    diff cannot halts as provenance-invalid (exit 3), as step 1 §4 does."""
    flow = _flow(_slice(_read(STRUCTURAL), "### 1. Run the Deterministic Export Diff", "### 1b."))
    assert "Exit `2` saved nothing; act on its `error`:" in flow
    assert ("It names `{extractionSnapshot}` (unreadable, not JSON, or, with `--group-by`, no export with a "
            "`source_library`): step 2 wrote that file, so fix it as re-index §3 describes and run the command "
            "again.") in flow
    assert 'It starts `Cannot write output`: HALT with **exit 4**, `halt_reason: "write-failed"`' in flow
    assert ('Otherwise it names `{provenanceMap}`, which step 1 §4 read: HALT with **exit 3**, '
            '`halt_reason: "provenance-invalid"`') in flow
    assert "Exit `2` is an error that saved nothing" not in flow
    rerun = _flow(_slice(_read(STRUCTURAL), "### 1b.", "### 4b."))
    assert "acting on its exit code as §1 does" in rerun
    severity = _flow(_slice(_read(SEVERITY), "### 2. Classify, Score, and Count", "The saved result"))
    assert ('An `error` that starts `Cannot write output` (here or in §1) is a failed write: HALT with '
            '**exit 4**, `halt_reason: "write-failed"`') in severity
    rows = [line for line in _read(HEADLESS).splitlines() if re.match(r"\| 4 +\| write-failure ", line)]
    assert len(rows) == 1 and "step 1c, step 1d, step 2 §2 and §3, step 3 §1 and step 5 §2" in rows[0], rows


def test_the_helpers_report_what_the_branches_read(tmp_path):
    """The error texts the halts branch on are the ones the helpers print: a
    folder in place of the output file makes the write fail on any system."""
    audit = Audit(tmp_path, [_entry("a", "a.py", 1)], [_export("a", "a.py", 1)])
    (audit.data / "structural-diff.json").mkdir()
    result = audit.run(STRUCTURAL, "-o \"{auditDataFolder}/structural-diff.json\"")
    assert result.returncode == 2
    assert json.loads(result.stdout)["error"].startswith("Cannot write output")
    _write_json(audit.data / "findings.json", [])
    (audit.data / "severity.json").mkdir()
    result = audit.run(SEVERITY, '"{auditDataFolder}/findings.json" -o')
    assert result.returncode == 1
    out = json.loads(result.stdout)
    assert "problems" not in out and out["error"].startswith("Cannot write output")


def test_step_3_names_only_the_diff_fields_it_reads_itself(tmp_path):
    """§5's renderer prints every set, so the step names only the sets that
    are no drift and the fields §1b, §5 and §6 read, and each is one the
    helper saves (BMad Builder leanness)."""
    section = _flow(_slice(_read(STRUCTURAL), "The saved diff holds every set §5 renders.", "### 1b."))
    assert ("§1b the names in `removed[]` (an export in the provenance map but not in the snapshot) and in "
            "`no_source_file[]`, with both counts in `summary`; §5 those names and the count of `read_differently`; and "
            "§6 records `applied_transforms`") in section
    audit = Audit(tmp_path, [_entry("a", "a.py", 1)], [_export("b", "b.py", 2)], ("held.py",))
    _write_json(audit.snapshot, {**_load(audit.snapshot), "declared_then": [], "declared_now": []})
    saved = audit.diff()
    assert saved["summary"]["removed"] == 1 and saved["removed"][0]["name"] == "a"
    assert isinstance(saved["applied_transforms"], list)
    quiet = re.findall(r"`(\w+)\[\]`", section.split(" are no drift")[0])
    assert quiet == ["label_changes", "signature_unverified", "signature_differs", "not_public", "not_recorded",
                     "read_differently", "no_source_file", "folded_variants"]
    assert all(saved[field] == [] and saved["summary"][field] == 0 for field in quiet)
    structural = _read(STRUCTURAL)
    for gone in ("Read the saved diff from the file:", "An `<entry>` in `added[]` or `removed[]` holds",
                 "### 3. Read Changed Exports from the Diff", "### 3b. Read Provenance Label Differences"):
        assert gone not in structural, gone


def _docstring(path: Path) -> str:
    """A script's module docstring, each run of whitespace folded to one space."""
    return _flow(ast.get_docstring(ast.parse(_read(path))))


def test_what_the_diff_decides_lives_where_it_acts():
    """#1133 (leanness-1): step 3 keeps no section restating the saved diff's
    sets. skf-structural-diff.py's docstring says what each set holds, step
    5 judges the ambiguous names and grades only the sets --from-diff
    projects, and the renderer leaves the rest out of Total Drift Items, so
    a move is no removal, an ambiguous name is judged and four sets are not
    drift, each stated once where it acts."""
    structural = _read(STRUCTURAL)
    assert "### 2. What the Diff Decides" not in structural
    assert re.findall(r"^### (\w+)\.", structural, re.M) == ["1", "1b", "4b", "5", "6"]
    diff_doc = _docstring(DIFF)
    # a move: an entry left on one side paired with one on the other side, never a removal
    assert ("An entry left on one side only is paired with one left on the other side as a move when its name "
            "occurs exactly once in each inventory.") in diff_doc
    # an ambiguous name stays removed and added, for a reviewer: step 5 §1 item 2
    assert ("they stay in removed[] and added[], and the name is listed in ambiguous_names[] with the files on each "
            "side, for a reviewer to judge") in diff_doc
    judged = _flow(_slice(_read(SEVERITY), "2. **Ambiguous names.**", "Keep one finding per item"))
    assert ("A finding with `ambiguous_name: true` (step 3's Ambiguous Names table) stays `removed` or `added`, unless "
            "you judge a removed and an added finding of one name to be one export that moved.") in judged
    # #1131: a flag records the move the way skf-severity-classify.py --pair-move describes it.
    assert "Then add `--pair-move {removed index} {added index}`, which records the move as the helper records one" \
        in judged
    assert '`{type: "moved", category: "export", detail: "moved from {removed file:line} to {file:line}"}`' in judged
    assert "without `ambiguous_name`, and the removed finding is deleted" in judged
    assert "ambiguous_name" in classify_mod.__doc__ and "moved from" in classify_mod.__doc__
    assert "--pair-move REMOVED_INDEX ADDED_INDEX" in classify_mod.__doc__
    # #702: an unpaired export off a public-api skill's surface is listed apart and is no drift
    for token in ("a current entry marked false that pairs with none (no baseline entry of its name and file, and no "
                  "move) goes to not_public[], not added[]: create-skill and update-skill never document an export "
                  "off the surface, so it is no drift",
                  "One whose name is in ambiguous_names[] stays in added[], where a reviewer pairs it.",
                  "A matched or moved entry is compared whatever its mark, so a baseline entry off the surface is "
                  "never reported removed.",
                  "not_public[] never counts toward the exit code"):
        assert token in diff_doc, token
    # two fields that name the tool or the field layout, not the source
    assert "Label changes never enter changed[], never make an export count as changed" in diff_doc
    assert "Informational: never a change, never in the exit code" in diff_doc
    # step 5 grades only the sets --from-diff projects, never one of these
    projected = _slice(classify_mod.__doc__, "--from-diff DIFF:", "Changed exports.")
    buckets = re.findall(r"^ +([a-z_]+)\[\] {2,}\S", projected, re.M)
    assert sorted(buckets) == ["added", "changed", "moved", "removed"], buckets
    assert "not_public" not in projected
    assert "label_changes[], signature_unverified[] and signature_differs[] are never findings." in _flow(projected)
    rules = _flow(_slice(_read(SEVERITY), "## Rules", "## MANDATORY SEQUENCE"))
    assert ("A provenance label difference (step 3's **Provenance label differences (not drift)** table) is never a "
            "finding: do not classify it, count it or let it move the drift score") in rules
    render_doc = _docstring(RENDER)
    assert "### Summary Added, Removed, Moved, Changed and **Total Drift Items**, their sum" in render_doc
    assert "the exports of a public-api skill the diff left out of Added Exports, which are not drift" in render_doc


def test_no_step_echoes_findings():
    for path in sorted(REFS.glob("*.md")):
        text = _read(path)
        assert "echo '" not in text and "{findings_json}" not in text, path.name


def test_severity_classify_projects_the_saved_files():
    text = _read(SEVERITY)
    build = _slice(text, "### 1. Build the Findings File", "### 2.")
    assert _fenced_line(build, "--rules") == RULES_CMD
    assert _fenced_line(build, "--from-diff") == PROJECT_CMD
    assert _fenced_line(build, "--constituents") == COMPOSE_PROJECT_CMD
    flow = _flow(build)
    assert "A compose-mode stack has no structural diff" in flow
    assert "the helper skips that file, and its summary line's `sources` says which files it read" in flow
    # The helper builds every source's findings: no hand-built source is left.
    assert "3. **The other sources.**" not in text and "Append one finding per item" not in text
    classify = _slice(text, "### 2. Classify, Score, and Count", "### 3.")
    assert _fenced_line(classify, "findings.json") == CLASSIFY_CMD
    flow = _flow(classify)
    assert "**Exit 1 with `problems[]`:**" in flow and "then run the command again" in flow
    assert "`by_severity` sums to `total_items`" in flow
    # The rule table replaces the hand-kept category list.
    for gone in ("`optional_parameter`, `function` (for a move)", "Gather every drift item already recorded",
                 "however step 3 rendered them", "so a `detail` that quotes a signature arrives intact"):
        assert gone not in text, gone
    # §3's renderer prints the Total from total_items; no hand template is left.
    assert "| **Total** |" not in text
    assert "It prints the section's tables (`--help` lists them)." in _flow(text)


def test_every_pair_the_prose_maps_is_graded():
    """Each fixed type/category pair the helper's projections emit is one it
    grades, and each table of step 4 has a semantic category the helper
    grades. No stage maps a pair by hand any more."""
    fixed = {(f["type"], f["category"]) for f in
             classify_mod.project_diff({"added": [{"name": "a"}], "removed": [{"name": "r"}],
                                        "moved": [{"name": "m"}],
                                        "changed": [{"name": "l", "field": "line"}]})
             + classify_mod.project_file_drift({"added": ["x"], "removed": ["y"],
                                                "changed": [{"path": "z"}]})
             + classify_mod.project_constituents({"drifted": [{}], "missing": [{}]})
             + classify_mod.project_doc_drift({"changed": [{"url": "u"}], "unchanged": [], "fetch_failed": []})
             if "category_choices" not in f}
    for pair in fixed:
        assert pair in classify_mod.PAIRS, pair
    # #1130 leanness-3: §4's mapping is the one home of the category list,
    # and the renderer prints its tables in that order.
    mapping = _flow(_slice(_read(SEMANTIC), "`category` is its table's:", "`name` is"))
    semantic = SEMANTIC_RE.findall(mapping)
    assert semantic == [(heading, category) for category, heading, _ in render_mod.SEMANTIC_CATEGORIES], semantic
    for _, category in semantic:
        assert ("semantic", category) in classify_mod.PAIRS, category


def test_the_semantic_rows_are_saved_as_findings():
    section = _flow(_slice(_read(SEMANTIC), "### 4. Compile Semantic Drift Section", "### 5."))
    assert ("First save the rows to `{auditDataFolder}/semantic-findings.json`, `[]` when there is none: step 5 "
            "classifies this file, and the command below renders the tables from it.") in section
    assert ('`{"type": "semantic", "category", "name", "detail", "file", "line", "confidence"}`, plus `before` and '
            '`after` (strings), `exports` (an array of export names) and `skill_reference` (a string) when the row '
            'has them') in section
    # The rows are saved before the command renders them from the file.
    assert section.index("First save the rows") < section.index("{renderDriftTablesScript} semantic")


def test_semantic_diff_runs_in_the_main_thread_and_types_no_table():
    """#1130 architecture-2: Pattern 3 is main-thread work (tool-resolution.md),
    and §3 compares what items 2 and 3 read, so no worker runs them. New
    Patterns is cut: the step checks the skill's claims, one row per claim the
    source no longer supports. §3 is one paragraph, and no table is typed."""
    text = _read(SEMANTIC)
    for gone in ("subprocess", "New Patterns", "New patterns", "| {", "{count}", "Save the same rows to",
                 "**Detect:**"):
        assert gone not in text, gone
    assert "Pattern" not in _slice(text, "## Rules", "## MANDATORY SEQUENCE")
    lead = _flow(_slice(text, "### 2. Query Original Knowledge Context", "1. Read the `qmd_collections`"))
    assert ("Run items 1 to 4 in the main thread (Pattern 3, data operations): only the main thread can end this "
            "step or choose its route, and §3 compares what items 2 and 3 read.") in lead
    compare = _slice(text, "### 3. Compare Knowledge Context", "### 4.")
    body = compare.split("\n", 1)[1].strip()
    assert "\n" not in body, body
    for token in ("Each claim of item 2, checked against the current source under `{source_root}` (item 3), that the "
                  "source no longer supports is one row: in the category §4's mapping names", "with the current "
                  "source file:line (a claim with no source line is not recorded) and `{confidence}`",
                  "Only categories with rows are shown."):
        assert token in body, token


def test_constituent_findings_map_as_the_rules_say():
    findings = classify_mod.project_constituents({
        "drifted": [{"skill_name": "a", "skill_path": "skills/a", "stored_hash": "sha256:1",
                     "current_hash": "sha256:2"}],
        "missing": [{"skill_name": "b", "skill_path": "skills/b", "reason": "metadata-not-found"}],
        "skipped_null_hash": [{"skill_name": "c"}], "fresh": [{"skill_name": "d"}]})
    assert [(f["type"], f["category"], f["name"], f["detail"]) for f in findings] == [
        ("changed", "constituent", "a", "metadata.json sha256:1 -> sha256:2"),
        ("removed", "constituent", "b", "metadata-not-found")]
    assert [classify_mod.classify_finding(f) for f in findings] == ["HIGH", "MEDIUM"]
    compose = _flow(_read(COMPOSE))
    assert "Step 5 grades each one HIGH" in compose and "Step 5 grades each one MEDIUM" in compose


def test_rollups_are_rendering_only():
    assert "Keep one finding per item: a rollup belongs to the tables §3 renders" in _read(SEVERITY)
    for path in (STRUCTURAL, SEVERITY):
        text = _read(path)
        assert "A rollup changes no count: the headings and the summary come from the JSON." in text, path.name
        # The renderer's docstring is the one statement of the rollup rule.
        assert "**Rollup.**" not in text, path.name
    assert "Record which groupings were collapsed" not in _read(STRUCTURAL)


def test_report_counts_come_from_the_saved_classification():
    text = _flow(_read(REPORT))
    assert "`{auditDataFolder}/severity.json`, the classification step 5 saved" in text
    assert "`total_items` for **Total**" in text
    # #1130: §1b's script reads the saved classification and works out the
    # route, and §4 writes the route §1b bound.
    assert '--classification "{auditDataFolder}/severity.json"' in text
    assert "Set `nextWorkflow` to `{next_workflow}`, the route §1b bound (empty when it is null)" in text


@pytest.mark.parametrize("path", sorted(REFS.glob("*.md")), ids=lambda p: p.name)
def test_no_stage_keeps_a_by_hand_fallback(path):
    """BMad Builder architecture-4 and enhancement-4: On Activation checks
    uv and the shared helpers, so a fallback for a helper that cannot run is
    unreachable, and a hand-made diff, grade or hash is the drift the
    zero-hallucination contract forbids. Each stage halts in the contract or,
    for a supplementary check, skips with a note."""
    text = _read(path)
    for gone in ("cannot execute", "claude.ai web", "hash by hand instead", "classify in the main thread",
                 "fall back to comparing the two lists by hand", "{severityRulesFile}"):
        assert gone not in text, (path.name, gone)


def test_the_supplementary_checks_skip_and_the_rest_halt():
    file_drift = _flow(_slice(_read(STRUCTURAL), "### 4b. Detect Script/Asset Drift", "### Stack-Specific"))
    assert ("**When the helper is missing, or the command exits non-zero** (delete the file then), skip the check "
            "with a `### Script/Asset Drift: skipped ({the reason})` note") in file_drift
    assert "HALT" not in file_drift
    compose = _flow(_slice(_read(COMPOSE), "### 1. Compare the Constituents' Hashes", "### 2."))
    assert ('If it is missing, HALT with **exit 3**, `halt_reason: "helper-missing"`, phase '
            '`constituent-freshness:compare`') in compose
    assert ('If the command exits non-zero, the map\'s constituents cannot be compared: HALT with **exit 3**, '
            '`halt_reason: "provenance-invalid"`') in compose
    assert "severityRulesFile" not in _frontmatter(SEVERITY)


FILE_DRIFT_CMD = ('uv run {compareFileHashesHelper} compare "{provenanceMap}" "{source_root}" '
                  '[--brief "{forge_data_folder}/{skill_name}/skill-brief.yaml"] > "{auditDataFolder}/file-drift.json"')
BRIEF_GROUP = '[--brief "{forge_data_folder}/{skill_name}/skill-brief.yaml"]'


def test_script_asset_drift_keeps_to_the_brief(tmp_path):
    """#696: §4b passes the skill brief, so the walk reports only the new files its scope takes, never a
    package's modules or a folder the brief leaves out; a skill without a brief it can read keeps the
    comparison of its tracked files, a note in the report and a warning in the envelope. #711: the walk is
    the detector create-skill and update-skill use, so a shebang file outside the script folders is new and a
    [MANUAL] file never is."""
    section = _slice(_read(STRUCTURAL), "### 4b. Detect Script/Asset Drift", "### Stack-Specific")
    block = re.search(r"^```bash\n(.*?)^```", section, re.M | re.S).group(1)
    assert re.sub(r"\s+", " ", block.replace("\\\n", " ")).strip() == FILE_DRIFT_CMD
    flow = _flow(section)
    assert ("Run one comparison of the tracked `file_entries[]` and the untracked scripts, assets and "
            "`docs/authoritative/` files the brief's scope takes; pass `--brief` only when "
            "`{forge_data_folder}/{skill_name}/skill-brief.yaml` exists:") in flow
    # #1133: the walk's rules are the helper's, stated once in its docstring
    walk = _docstring(COMPARE_FILE_HASHES)
    for token in ("The walk finds scripts and assets with the detector create-skill and update-skill use",
                  "leaving out a module of a Python package named like a script folder, which is code unless it "
                  "runs on its own",
                  "It also takes each docs/authoritative/ file, a document.",
                  "A file under `scripts/[MANUAL]/` or `assets/[MANUAL]/` is user-authored, never added",
                  "--brief <skill-brief.yaml> keeps a walked file as added only when the brief's scope takes it",
                  "A file the map's `entries[]` cite is code, never an added file",
                  "a script or an asset whose `scripts_intent` or `assets_intent` is `none` is no added file"):
        assert token in walk, token
    for gone in ("standard script, asset and doc folders", "with the script and asset detector",
                 "a quick skill, has none"):
        assert gone not in flow, gone
    assert ('"added":   ["<rel-path>", ...],   // a script or an asset to the detector, or a docs/authoritative/ '
            "file, on disk, in the brief's scope, NOT in file_entries") in section
    assert '"added_not_checked": null,' in section
    assert ("**When `added_not_checked` is not null** (`no skill brief` without `--brief`, the error of a brief the "
            "helper could not read, or `cannot load ... ask the bmad skill to run bmad setup skf from the project "
            "root` when a helper beside it could not be loaded), no new file was looked for") in flow
    assert ("write `new_files_not_checked: {added_not_checked}` to `{run_dir}/warning.txt` with a file write "
            "(the reason can hold quotes), then, from `{project-root}`, run `uv run {emitEnvelopeHelper} record "
            '--run-dir "{run_dir}" --warning "$(cat "{run_dir}/warning.txt")"`') in flow
    assert "new_files_not_checked (with the reason)" in _load(AUDIT_SCHEMA)["properties"]["warnings"]["description"]
    # run the documented command: the oms-cognee shape, a brief scoped to the package's API
    source = tmp_path / "src"
    for rel, text in {"pkg/__init__.py": "", "pkg/api/__init__.py": "", "pkg/api/tools/__init__.py": "",
                      "pkg/api/tools/tools.py": "TOOLS = []\n", "pkg/api/scripts/run.sh": "#!/bin/bash\n",
                      "pkg/api/scripts/tracked.sh": "same\n", "pkg/cli/main.sh": "#!/bin/sh\n",
                      "pkg/install.sh": "#!/bin/bash\n", "pkg/api/scripts/[MANUAL]/mine.sh": "#!/bin/bash\n",
                      "tools/release.sh": "#!/bin/bash\n", "examples/demo.json": "{}\n"}.items():
        (source / rel).parent.mkdir(parents=True, exist_ok=True)
        (source / rel).write_bytes(text.encode("utf-8"))
    audit = Audit(tmp_path, [_entry("a", "pkg/__init__.py", 1)], None, file_entries=[
        {"source_file": "pkg/api/scripts/tracked.sh",
         "content_hash": "sha256:" + hashlib.sha256(b"same\n").hexdigest()},
        {"source_file": "pkg/api/scripts/gone.sh", "content_hash": "sha256:x"}])
    forge = tmp_path / "forge"
    brief = forge / "demo" / "skill-brief.yaml"
    brief.write_bytes(b"name: demo\nlanguage: Python\nscope:\n  include:\n  - 'pkg/**'\n  exclude:\n"
                      b"  - 'pkg/cli/**'\n")
    audit.values.update({"{source_root}": str(source), "{forge_data_folder}": str(forge), "{skill_name}": "demo"})
    result = _run_prose(FILE_DRIFT_CMD.replace(BRIEF_GROUP, BRIEF_GROUP[1:-1]), audit.values)
    assert result.returncode == 0, result.stderr
    saved = _load(audit.data / "file-drift.json")
    assert (saved["added"], saved["added_not_checked"]) == (["pkg/api/scripts/run.sh", "pkg/install.sh"], None)
    assert saved["removed"] == ["pkg/api/scripts/gone.sh"] and saved["changed"] == []
    # no brief, so no --brief: the tracked files are still compared, no new file is looked for
    brief.unlink()
    result = _run_prose(FILE_DRIFT_CMD.replace(" " + BRIEF_GROUP, ""), audit.values)
    assert result.returncode == 0, result.stderr
    saved = _load(audit.data / "file-drift.json")
    assert saved["added"] == [] and saved["added_not_checked"] == "no skill brief"
    assert saved["removed"] == ["pkg/api/scripts/gone.sh"]
    rendered = subprocess.run([sys.executable, str(RENDER), "structural", str(_write_json(
        audit.data / "structural-diff.json", {"added": [], "removed": [], "changed": [], "moved": [],
                                               "summary": {}})), "--file-drift", str(audit.data / "file-drift.json")],
                              capture_output=True, text=True, encoding="utf-8", check=True).stdout
    assert "### Script/Asset Drift (added 0, removed 1, changed 0)" in rendered
    assert "**New files not checked:** no skill brief." in rendered


# --------------------------------------------------------------------------
# #589 fixtures: the prose commands, run on real helpers
# --------------------------------------------------------------------------


def test_forty_line_only_changes_score_minor(tmp_path):
    entries = [_entry(f"f{i}", "mod.py", i * 10 + 1) for i in range(40)]
    exports = [_export(f"f{i}", "mod.py", i * 10 + 4) for i in range(40)]
    audit = Audit(tmp_path, entries, exports)
    assert audit.diff()["summary"]["changed"] == 40
    findings = audit.project()
    assert audit.sources == {"diff": 40, "file_drift": None, "semantic": None}
    assert {(f["type"], f["category"]) for f in findings} == {("changed", "location")}
    result = audit.classify()
    assert result["drift_score"] == "MINOR"
    assert result["by_severity"]["LOW"] == 40
    assert _next_workflow(result) is None


def test_fifteen_added_exports_grade_high_however_they_render(tmp_path):
    """Step 3 renders these as one rollup row; step 5 classifies the saved
    diff, one finding per export, and renders them as one row again."""
    audit = Audit(tmp_path, [], [_export(f"g{i}", "api/routes.py", i + 1) for i in range(15)])
    audit.diff()
    tables = audit.render(STRUCTURAL)
    # The diff lists exports by name, and a rollup row shows the first three.
    assert "### Added Exports (15)" in tables
    assert "| 15 exports (rep: `g0`, `g1`, `g10`, …) | function | n/a | `api/routes.py` | T1 |" in tables
    assert "| **Total Drift Items** | 15 |" in tables
    result = audit.classify(audit.project())
    assert result["by_severity"]["HIGH"] == 15
    assert result["total_findings"] == result["total_items"] == 15
    assert result["drift_score"] == "SIGNIFICANT"
    assert _next_workflow(result) == "update-skill"
    tables = audit.render(SEVERITY)
    assert "**Overall Drift Score: SIGNIFICANT**" in tables and "### HIGH (15)" in tables
    assert "| 1 | added in `api/routes.py` (×15; rep: `g0`, `g1`, `g10`, …) | structural |" in tables
    assert "| **Total** | 15 |" in tables


def test_an_audit_of_the_skills_own_commit_is_clean_and_says_what_it_could_not_confirm(tmp_path):
    """The same two readings grade CRITICAL one commit later. At the map's own commit nothing is graded, the score is
    CLEAN and no update follows; the note and the step's warning keep the count in sight."""
    entries = [_entry("gone", "a.py", 1), _entry("kept", "a.py", 5), _entry("went", "a.py", 9)]
    exports = [_export("kept", "a.py", 6), _export("went", "b.py", 2)]
    scores = {}
    for name, files in (("own", ("a.py", "b.py")), ("newer", ())):
        audit = Audit(tmp_path / name, entries, exports, files)
        saved = audit.diff()
        findings, tables = audit.project(), audit.render(STRUCTURAL)
        result = audit.classify()
        scores[name] = (saved["summary"].get("read_differently"), len(findings), result["drift_score"],
                        _next_workflow(result))
        assert ("**Read differently from the map:** 3 exports" in tables) is (name == "own")
    assert scores == {"own": (3, 0, "CLEAN", None), "newer": (None, 3, "CRITICAL", "update-skill")}


def test_exports_the_source_had_at_the_maps_commit_grade_nothing(tmp_path):
    """An export the map left out is no addition when the source read is the map's own commit: the skill is clean. One
    of a file that commit does not hold, as a generated one, is graded by its own number: four are HIGH each, as
    before, and three are MEDIUM, also among twenty the map only left out."""
    entries = [_entry("keep", "pkg/a.py", 1)]
    old = [_export(f"old{i}", "pkg/a.py", i + 9, exported_at_commit=True) for i in range(20)]
    new = [_export(f"new{i}", "pkg/gen.py", i + 90) for i in range(4)]
    kept = [_export("keep", "pkg/a.py", 1)]
    none = {"CRITICAL": 0, "HIGH": 0, "MEDIUM": 0, "LOW": 0}
    for name, exports, grades, score in (
            ("clean", old, none, "CLEAN"), ("four", old + new, {**none, "HIGH": 4}, "SIGNIFICANT"),
            ("three", old + new[:3], {**none, "MEDIUM": 3}, "SIGNIFICANT")):
        audit = Audit(tmp_path / name, entries, kept + exports, ("pkg/a.py",))
        saved = audit.diff()
        assert (saved["summary"]["added"], saved["summary"]["not_recorded"]) == (len(exports) - 20, 20)
        assert "**Not recorded by the skill:** 20 exports" in audit.render(STRUCTURAL)
        assert [f["name"] for f in audit.project()] == [e["name"] for e in exports[20:]]
        result = audit.classify()
        assert (result["by_severity"], result["drift_score"]) == (grades, score), name
    unmarked = [{k: v for k, v in e.items() if k != "exported_at_commit"} for e in old]
    audit = Audit(tmp_path / "unmarked", entries, kept + unmarked)
    audit.diff()
    audit.project()
    assert audit.classify()["by_severity"] == {**none, "HIGH": 20}


def test_exports_off_the_public_surface_grade_nothing(tmp_path):
    """#702: a public-api snapshot marks its internal exports `public: false`. The fifteen the map lacks leave
    added[] for not_public[], so step 5 has no finding for them and step 3's tables note them; the one new public
    name is still a finding, and a map-held internal is still compared. Unmarked, all sixteen grade HIGH."""
    exports = [_export("keep", "pkg/a.py", 1, public=False), _export("fresh", "pkg/__init__.py", 3, public=True)]
    exports += [_export(f"g{i}", "api/routes.py", i + 1, public=False) for i in range(15)]
    audit = Audit(tmp_path, [_entry("keep", "pkg/a.py", 1)], exports)
    saved = audit.diff()
    assert (saved["summary"]["added"], saved["summary"]["not_public"], saved["summary"]["unchanged"]) == (1, 15, 1)
    tables = audit.render(STRUCTURAL)
    assert "### Added Exports (1)" in tables and "| **Total Drift Items** | 1 |" in tables
    assert "**Off the public surface:** 15 exports the provenance map does not hold" in tables
    # named in the note only: the first ten, then how many more
    assert tables.count("`api/routes.py`") == 10 and "and 5 more." in tables
    findings = audit.project()
    assert [(f["type"], f["name"]) for f in findings] == [("added", "fresh")]
    result = audit.classify()
    assert result["by_severity"] == {"CRITICAL": 0, "HIGH": 0, "MEDIUM": 1, "LOW": 0}
    assert result["total_items"] == 1
    unmarked = Audit(tmp_path / "unmarked", [_entry("keep", "pkg/a.py", 1)],
                     [{k: v for k, v in e.items() if k != "public"} for e in exports])
    unmarked.diff()
    assert unmarked.classify(unmarked.project())["by_severity"]["HIGH"] == 16


def test_init_binds_the_scope_type_as_update_skill_does():
    """#702: a skill whose metadata.json records no scope type (oms-cognee) is audited under its brief's, the
    brief at the path §4b passes, so a public-api skill's re-index takes `--scope-type public-api`."""
    section = _slice(_read(INIT), "### 3. Load Skill Artifacts", "### 4.")
    artifacts = _flow(section)
    # #1132: skf-load-provenance.py baseline reads the fallback; §3 binds its `scope_type`.
    assert ("- `{scope_type}` ← `scope_type`: the `scope_type` metadata.json records, else the `scope.type` of "
            "`{forge_data_folder}/{skill_name}/skill-brief.yaml` when that file exists and names one (a skill whose "
            "metadata.json records no scope type is audited under its brief's), else null. When it is "
            "`public-api`, step 2 passes `--scope-type public-api` to the recipe runner and the snapshot build "
            "(`re-index.md` §3)") in artifacts
    assert '--brief "{forge_data_folder}/{skill_name}/skill-brief.yaml"' in _fenced_line(section, " baseline ")
    assert '"{forge_data_folder}/{skill_name}/skill-brief.yaml"' in BRIEF_GROUP
    update = _flow(_read(SRC / "skf-update-skill" / "references" / "detect-changes.md"))
    assert ("Bind `{scope_type}` ← the `scope_type` metadata.json records (init.md §2), else the `scope.type` of "
            "`{brief_path}` when that file exists and names one") in update
    assert "`{scope_type}` (step 1 §3) is `public-api`" in _flow(_read(RE_INDEX))


def _git_tree(root: Path, files: dict[str, str]) -> Path:
    """A git work tree at `root` whose files are all tracked."""
    for rel, text in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_bytes(text.encode("utf-8"))
    for args in (["init", "-q"], ["add", "-A"]):
        subprocess.run(["git", "-C", str(root), *args], capture_output=True, check=True, timeout=60)
    return root


def test_a_relocated_export_becomes_a_move(tmp_path):
    """§1b: the candidates line over a git tree (#1131: one helper call, the
    scan list's files left out), the runner's find over the candidates,
    added to the snapshot by the prose's relocate command, then the same
    diff again."""
    audit = Audit(tmp_path, [_entry("keep", "pkg/a.py", 1), _entry("parse", "pkg/a.py", 9)],
                  [_export("keep", "pkg/a.py", 1), _export("inner", "pkg/a.py", 20, public=False)])
    first = audit.diff()
    assert [r["name"] for r in first["removed"]] == ["parse"]
    assert [n["name"] for n in first["not_public"]] == ["inner"]
    assert audit.classify(audit.project())["drift_score"] == "CRITICAL"
    root = _git_tree(tmp_path / "source", {"pkg/a.py": "def keep():\n    parse = None\n",
                                           "pkg/util/parsing.py": "def parse(text):\n    pass\n",
                                           "pkg/util/parser.py": "def parser():\n    pass\n"})
    audit.values["{source_root}"] = str(root)
    # step 2's scan list, by re-index §2's own command
    (scan,) = [line.strip() for line in _read(RE_INDEX).splitlines()
               if line.strip().startswith("uv run {extractionSnapshotHelper} scan-list ")]
    assert _run_prose(scan, audit.values).returncode == 0
    section = _slice(_read(STRUCTURAL), "### 1b.", "### 4b.")
    found = audit.run(STRUCTURAL, "relocation-candidates --diff")
    assert found.returncode == 0, found.stdout + found.stderr
    assert json.loads(found.stdout)["candidates"] == 1
    assert _load(audit.data / "relocation-candidates.json") == ["pkg/util/parsing.py"]
    # the candidates line runs before the runner and relocate lines
    assert section.index("relocation-candidates --diff") < section.index("{extractPublicApiHelper} --mode full")
    _write_json(audit.data / "relocations.json", {"status": "ok", "exports": [
        {"export_name": "parse", "source_file": "pkg/util/parsing.py", "source_line": 3, "export_type": "function",
         "signature": "def parse(text)", "confidence": "T1", "extraction_method": "ast-grep"},
        {"export_name": "unrelated", "source_file": "pkg/util/parsing.py", "source_line": 9}]})
    (relocate,) = [line.strip() for line in section.splitlines() if line.strip().startswith(
        "uv run {extractionSnapshotHelper} relocate ")]
    # what tells it, at the skill's own commit, whether that commit holds the file too
    assert relocate.endswith('--source-root "{source_root}" --provenance-map "{provenanceMap}"')
    result = _run_prose(relocate, audit.values)
    assert (result.returncode, json.loads(result.stdout)["added"]) == (0, 1), result.stdout + result.stderr
    second = audit.diff()
    assert second["removed"] == [] and [m["name"] for m in second["moved"]] == ["parse"]
    # #702: relocate rewrites the snapshot and keeps its marks, so an export off the surface stays off added[]
    assert [n["name"] for n in second["not_public"]] == ["inner"] and second["added"] == []
    result = audit.classify(audit.project())
    (finding,) = result["findings"]
    assert (finding["type"], finding["category"], finding["severity"]) == ("moved", "export", "MEDIUM")
    assert finding["detail"] == "moved from pkg/a.py:9 to pkg/util/parsing.py:3"
    assert _next_workflow(result) is None


def test_step_5_records_each_judgment_as_a_flag(tmp_path):
    """#1131: §1's command, run twice, writes the same file; its summary line
    lists by index each finding left to judgment, and §1's command with
    `--set-category` and `--pair-move` appended records the judgments, which
    §2 classifies with exit 0. No step edits the findings file."""
    build = _flow(_slice(_read(SEVERITY), "### 1. Build the Findings File", "### 2."))
    for token in ("The summary line's `judge` lists, by `index`, each finding left to judgment",
                  "Never edit `{auditDataFolder}/findings.json`: when a judgment changes a finding, run the same "
                  "command again with every judgment's flag added, each naming its finding by that `index`",
                  "`--set-category {index}={category}` sets a choice from the finding's `category_choices`",
                  "(`internal_helper`)", "`interface_contract` or `inheritance`", "`implementation`", "`style`",
                  # #1131 review 2: a rename no caller sees is style; a shift or swap stays a signature change
                  "`style` for a reformatting, a parameter renamed where no caller passes it by name (a Python "
                  "`*args`, `**kwargs` or positional-only one, or a TS/JS, Go or Rust one at its place), a type "
                  # #1131 review 3: an annotation added, dropped or spelled another way is style too
                  "annotation added or dropped, or one that names the same type another way (its quotes dropped, "
                  "`Optional[int]` as `int | None`, `List[int]` as `list[int]`); a parameter inserted or swapped "
                  "at a place callers pass by position stays `signature`",
                  "When the helper could not read its parameters (a language it does not parse, a declaration it "
                  "cannot read), the choices also hold the categories those fields would have settled: "
                  "`parameter_count` for a removed parameter, `parameter_type` or `return_type` for a changed type, "
                  "`required_parameter` for a new required parameter, `default_value` for a changed default and "
                  "`optional_parameter` for a new optional one",
                  # the recipe runner it loads beside it is missing or broken: no fix here, so it halts
                  "one that starts `cannot load` means the recipe runner the helper loads beside it, "
                  '`skf-extract-public-api.py`, is missing or broken: HALT with **exit 3**, `halt_reason: '
                  '"helper-missing"`, phase `severity-classify:findings`',
                  "any other names the file or flag to fix"):
        assert token in build, token
    assert "Then edit `{auditDataFolder}/findings.json`" not in _read(SEVERITY)
    problems = _flow(_slice(_read(SEVERITY), "**Exit 1 with `problems[]`:**", "**Exit 1 without"))
    assert ("Fix what made each one, never the findings file: the saved row (a Semantic Drift row's `category`, a "
            "pair from the rule table) or §1's flags, run §1's command again, then run the command again") in problems
    entries = [_entry("GET", "a/route.ts", 1), _entry("GET", "b/route.ts", 4), _entry("helper", "pkg/u.py", 2),
               _entry("grows", "pkg/g.py", 3, export_type="class", signature="class grows(Base)"),
               _entry("open", "pkg/io.py", 5, signature="def open(path, mode='r'):")]
    exports = [_export("GET", "a/route.ts", 1), _export("GET", "c/route.ts", 6),
               _export("grows", "pkg/g.py", 3, type="class", signature="class grows(Other)"),
               _export("open", "pkg/io.py", 5, signature="def open(path, mode='w'):")]
    audit = Audit(tmp_path, entries, exports)
    audit.diff()
    first = audit.run(SEVERITY, "--from-diff")
    assert first.returncode == 0, first.stdout + first.stderr
    written = (audit.data / "findings.json").read_bytes()
    assert audit.run(SEVERITY, "--from-diff").returncode == 0
    assert (audit.data / "findings.json").read_bytes() == written
    findings = json.loads(written)
    # a changed default is settled by its fields; nothing it settles carries choices
    (default,) = [f for f in findings if f["name"] == "open"]
    assert default["category"] == "default_value" and "category_choices" not in default
    listed = json.loads(first.stdout)["judge"]
    judge = {(j["type"], j["name"]): j["index"] for j in listed}
    assert set(judge) == {("added", "GET"), ("removed", "GET"), ("removed", "helper"), ("changed", "grows")}
    # a class declaration has no parameters the helper reads, so every category its fields could settle is offered
    (grows,) = [j for j in listed if j["name"] == "grows"]
    assert grows["category_choices"] == list(classify_mod.UNREAD_CHOICES)
    assert {"inheritance", "required_parameter", "optional_parameter"} <= set(grows["category_choices"])
    flags = (f" --set-category {judge[('removed', 'helper')]}=internal_helper"
             f" --set-category {judge[('changed', 'grows')]}=inheritance"
             f" --pair-move {judge[('removed', 'GET')]} {judge[('added', 'GET')]}")
    judged = audit.run(SEVERITY, "--from-diff", flags)
    assert judged.returncode == 0, judged.stdout + judged.stderr
    result = audit.classify()
    graded = {(f["type"], f["name"]): (f["category"], f["severity"]) for f in result["findings"]}
    assert graded == {("moved", "GET"): ("export", "MEDIUM"), ("removed", "helper"): ("internal_helper", "HIGH"),
                      ("changed", "grows"): ("inheritance", "CRITICAL"),
                      ("changed", "open"): ("default_value", "HIGH")}
    (move,) = [f for f in result["findings"] if f["type"] == "moved"]
    assert move["detail"] == "moved from b/route.ts:4 to c/route.ts:6" and "ambiguous_name" not in move


def test_a_quoted_signature_reaches_the_classification_intact(tmp_path):
    """The findings travel by file path, so the single quotes the diff writes
    into a signature's string default survive, where `echo '<JSON>'` broke."""
    audit = Audit(tmp_path, [_entry("parse", "pkg/a.py", 3, signature='def parse(mode: str = "fast")')],
                  [_export("parse", "pkg/a.py", 3, signature="def parse(mode: str = 'fast', label: str = 'x')")])
    audit.diff()
    (projected,) = audit.project()
    assert projected["detail"] == ("signature: def parse(mode: str = 'fast') -> "
                                   "def parse(mode: str = 'fast', label: str = 'x')")
    # #1131: the new parameter has a default, so the fields settle the category
    assert projected["category"] == "optional_parameter" and "category_choices" not in projected
    (classified,) = audit.classify()["findings"]
    assert (classified["detail"], classified["severity"]) == (projected["detail"], "MEDIUM")


def test_saved_script_asset_and_semantic_files_are_findings(tmp_path):
    """file-drift.json (step 3 §4b) and semantic-findings.json (step 4) reach
    the findings file through the same command as the diff."""
    audit = Audit(tmp_path, [_entry("a", "a.py", 1)], [_export("a", "a.py", 1)])
    audit.diff()
    _write_json(audit.data / "file-drift.json", {
        "added": ["scripts/new.sh"], "removed": [], "changed": [],
        "stats": {"added": 1, "removed": 0, "changed": 0, "unchanged": 2}})
    _write_json(audit.data / "semantic-findings.json", [
        {"type": "semantic", "category": "convention", "name": "error handling", "detail": "now raises",
         "before": "returns None", "after": "raises KeyError", "exports": ["get"], "file": "a.py", "line": 4,
         "confidence": "T2"},
        {"type": "semantic", "category": "dependency", "name": "get", "detail": "requests replaced by httpx",
         "before": "requests", "after": "httpx", "file": "a.py", "line": 1, "confidence": "T2"}])
    findings = audit.project()
    assert audit.sources == {"diff": 0, "file_drift": 1, "semantic": 2}
    assert [(f["type"], f["category"]) for f in findings] == [("added", "file"), ("semantic", "convention"),
                                                             ("semantic", "dependency")]
    # #1130: the optional fields reach the classification as written, and
    # each row grades by its category's rule.
    result = audit.classify()
    graded = {f["category"]: f for f in result["findings"]}
    assert (graded["convention"]["before"], graded["convention"]["exports"]) == ("returns None", ["get"])
    assert graded["dependency"]["after"] == "httpx"
    assert graded["convention"]["rule"] == "Changed internal implementation patterns documented in skill conventions"
    assert graded["dependency"]["rule"] == "Implementation changes behind a stable public API"
    assert (result["drift_score"], result["by_severity"]["MEDIUM"]) == ("SIGNIFICANT", 3)
    # Step 4's command renders the same saved rows.
    tables = audit.render(SEMANTIC)
    assert "### Changed Conventions (1)" in tables and "### Dependency Shifts (1)" in tables
    assert "| error handling | returns None | raises KeyError | `get` | `a.py:4` | T2 |" in tables
    assert "| `get` | requests | httpx | requests replaced by httpx | `a.py:1` | T2 |" in tables
    assert "| **Total Semantic Items** | 2 |" in tables


def test_a_stack_diff_groups_by_library(tmp_path):
    """§1 with --group-by source_library over the snapshot step 2 tags."""
    section = _flow(_slice(_read(STRUCTURAL), "### 1. Run the Deterministic Export Diff", "### 1b."))
    assert "For a stack skill with v2 provenance, add `--group-by source_library`" in section
    entries = [_entry("parse", "a/index.ts", 3, source_library="lib-a"),
               _entry("parse", "b/index.ts", 3, source_library="lib-b"),
               _entry("gone", "b/util.ts", 9, source_library="lib-b")]
    exports = [_export("parse", "a/index.ts", 3, source_library="lib-a"),
               _export("parse", "b/index.ts", 5, source_library="lib-b")]
    audit = Audit(tmp_path, entries, exports, provenance_version="2.0", skill_type="stack",
                  libraries=["lib-a", "lib-b"])
    diff = audit.diff(" --group-by source_library")
    assert diff["group_by"] == "source_library"
    assert {g["source_library"]: (g["summary"]["removed"], g["summary"]["changed"]) for g in diff["groups"]} == {
        "lib-a": (0, 0), "lib-b": (1, 1)}
    assert [(r["source_library"], r["name"]) for r in diff["removed"]] == [("lib-b", "gone")]
    findings = audit.project()
    assert sorted((f["source_library"], f["type"], f["category"]) for f in findings) == [
        ("lib-b", "changed", "location"), ("lib-b", "removed", "export")]


def test_a_stack_snapshot_without_its_library_is_sent_back_to_step_2(tmp_path):
    """The helper error names the snapshot, the file §1 has step 2's fix applied to."""
    entries = [_entry("parse", "a/index.ts", 3, source_library="lib-a")]
    audit = Audit(tmp_path, entries, [_export("parse", "a/index.ts", 3)], provenance_version="2.0",
                  skill_type="stack", libraries=["lib-a"])
    result = audit.run(STRUCTURAL, "-o \"{auditDataFolder}/structural-diff.json\"", " --group-by source_library")
    assert result.returncode == 2
    error = json.loads(result.stdout)["error"]
    assert str(audit.snapshot) in error and "source_library" in error
    assert not (audit.data / "structural-diff.json").exists()
    worker = _flow(_slice(_read(RE_INDEX), "### 3. Extract Current Exports", "### 4."))
    assert ("the snapshot helper gives each one its file's `source_library` from the provenance map (the map "
            "`normalize` returns as `source_library_by_file`)") in worker
    assert "looked up once per file in the provenance map's `entries[]`" not in worker


# --------------------------------------------------------------------------
# #589: a compose-mode stack takes the compose route (step 1c)
# --------------------------------------------------------------------------


def _link_active(active_link: Path, version: str) -> None:
    """active -> version, with the junction fallback of skf-atomic-write.py on
    a Windows host that does not grant the symlink privilege."""
    try:
        active_link.symlink_to(version)
        return
    except OSError as e:
        if os.name != "nt" or getattr(e, "winerror", None) not in (1314, 5):
            raise
        target = (active_link.parent / version).resolve()
        result = subprocess.run(["cmd", "/c", "mklink", "/J", str(active_link), str(target)],
                                capture_output=True, text=True, timeout=30, check=False)
        if result.returncode != 0:
            raise OSError(f"junction fallback failed: {result.stderr or result.stdout}") from e


def _constituent(skills: Path, name: str, metadata: bytes) -> dict:
    """A constituent skill on disk, and its provenance record hashed from `metadata`."""
    package = skills / name / "1.0.0" / name
    package.mkdir(parents=True)
    (package / "metadata.json").write_bytes(metadata)
    _link_active(skills / name / "active", "1.0.0")
    return {"skill_name": name, "skill_path": f"skills/{name}/", "version": "1.0.0",
            "composed_at": "2026-01-01T00:00:00Z",
            "metadata_hash": "sha256:" + hashlib.sha256(metadata).hexdigest()}


def _compose_entries() -> list:
    """Entries in create-stack-skill's compose-mode variant: records of the
    constituent skills, with no source tree behind them."""
    return [
        {"export_name": "connect", "export_type": "function", "source_library": "lib-fresh", "params": [],
         "return_type": "Connection", "source_file": "src/db.ts", "source_line": 12, "confidence": "T1",
         "extraction_method": "compose-from-skill", "signature_source": "T1"},
        {"export_name": "retry", "export_type": "function", "source_library": "lib-moved-on", "params": ["fn"],
         "return_type": "Promise", "source_file": "src/retry.ts", "source_line": 3, "confidence": "T1-low",
         "extraction_method": "compose-from-skill", "signature_source": "T1-low"},
    ]


def _compose_map(constituents: list) -> dict:
    """The rest of a compose-mode map: null source anchors and constituents[]."""
    return {"provenance_version": "2.0", "skill_name": "app-stack", "skill_type": "stack",
            "source_repo": None, "source_commit": None, "source_ref": None,
            "generated_at": "2026-01-01T00:00:00Z",
            "integrations": [{"libraries": ["lib-fresh", "lib-moved-on"], "pattern_type": "provider-consumer",
                              "detection_method": "architecture_co_mention", "co_import_files": [],
                              "confidence": "T1-low"}],
            "constituents": constituents}


def test_init_sends_a_compose_stack_around_the_source_tree():
    init = _read(INIT)
    assert _frontmatter(INIT)["composeStepFile"] == COMPOSE.name
    assert _frontmatter(COMPOSE)["nextStepFile"] == "severity-classify.md"
    assert NORMALIZE_CMD in _slice(init, "### 4. Load Provenance Map", "### Stack Skill Detection")
    assert "`{compose_mode_stack}` and `{code_mode_stack}`: stack-skill flags" in init
    detection = _flow(_slice(init, "### Stack Skill Detection", "### 5."))
    assert "If `{compose_mode_stack}` is true" in detection
    assert "so §5 and §5b skip, and §7 then loads `{composeStepFile}` (step 1c)" in detection
    source = _flow(_slice(init, "### 5. Resolve Source Path", "### 5b."))
    assert ("**A compose-mode stack** (`{compose_mode_stack}`) has no source tree to resolve: skip this "
            "section, and §5b skips too.") in source
    upstream = _flow(_slice(init, "### 5b. Detect Upstream Drift", "**Otherwise**"))
    assert ('**A compose-mode stack** (`{compose_mode_stack}`) has no source tree: skip this section with '
            '`upstream_fetch = "skipped: compose-mode stack"`') in upstream
    confirm = _flow(_slice(init, "### 7. Present Baseline Summary", "**GATE"))
    assert "execute `{nextStepFile}`, or `{composeStepFile}` when `{compose_mode_stack}` is true" in confirm
    stages = _slice(_read(SKILL), "## Stages", "## Invocation Contract")
    assert "| 1c | Constituent Freshness (compose-mode stacks only) | references/constituent-freshness.md | Yes |" in (
        stages)
    assert "it replaces stages 2 to 4 for a compose-mode stack" in stages


def test_the_constituent_check_lives_in_the_compose_stage():
    init = _read(INIT)
    assert "compare-constituent-hashes" not in init and "compareConstituentHashesHelper" not in init
    structural = _read(STRUCTURAL)
    assert "compare-constituent-hashes" not in structural and "### 4c." not in structural
    assert "compareConstituentHashesHelper" not in _frontmatter(STRUCTURAL)
    assert "A compose-mode stack never reaches this step" in structural
    # Integration drift had no saved JSON and no classifier category: it is gone (#589).
    assert "**Integration drift:**" not in structural
    compose = _read(COMPOSE)
    assert _fenced_line(compose, "compare-constituent-hashes") == CONSTITUENT_CMD
    assert 'mkdir -p "{auditDataFolder}"' in compose
    assert "compareConstituentHashesHelper" in _frontmatter(COMPOSE)
    # #1130: the renderer prints the table, its counts from stats.
    assert _fenced_line(compose, "{renderDriftTablesScript}") == (
        'uv run {renderDriftTablesScript} constituents "{auditDataFolder}/constituent-freshness.json"')
    assert "**Status:** Skipped: a compose-mode stack has no source tree to compare" in compose
    # #1129: the stage that writes the table says what grades each row, not the template.
    compare = _flow(_slice(compose, "### 1. Compare the Constituents' Hashes", "### 2."))
    for graded in ("`drifted[]`: a constituent whose live `metadata.json` differs from the one the stack was "
                   "composed from. Step 5 grades each one HIGH.", "Step 5 grades each one MEDIUM.",
                   "so there is nothing to compare. Never drift."):
        assert graded in compare, graded
    assert "Constituent Freshness" not in _read(TEMPLATE)


def test_a_drifted_constituent_alone_grades_high(tmp_path):
    """A compose stack whose only change is one constituent's metadata.json,
    run through the route the prose takes: normalize, step 1c, step 5."""
    skills = tmp_path / "skills"
    fresh = _constituent(skills, "lib-fresh", b'{"name": "lib-fresh", "version": "1.0.0"}\n')
    drifted = _constituent(skills, "lib-moved-on", b'{"name": "lib-moved-on", "version": "1.0.0"}\n')
    (skills / "lib-moved-on" / "1.0.0" / "lib-moved-on" / "metadata.json").write_bytes(
        b'{"name": "lib-moved-on", "version": "1.1.0"}\n')
    unhashed = {"skill_name": "lib-cascade", "skill_path": "skills/lib-cascade/", "metadata_hash": None}
    audit = Audit(tmp_path, _compose_entries(), None, **_compose_map([fresh, drifted, unhashed]))
    normalized = _run_prose(NORMALIZE_CMD, audit.values)
    assert normalized.returncode == 0, normalized.stderr
    flags = json.loads(normalized.stdout)
    assert (flags["is_stack_skill"], flags["compose_mode_stack"], flags["source_root"]) == (True, True, None)
    result = audit.run(COMPOSE, "compare-constituent-hashes")
    assert result.returncode == 0, result.stderr
    freshness = _load(audit.data / "constituent-freshness.json")
    assert [d["skill_name"] for d in freshness["drifted"]] == ["lib-moved-on"]
    assert freshness["skipped_null_hash"] == [{"skill_name": "lib-cascade"}]
    tables = audit.render(COMPOSE)
    assert tables.splitlines()[0] == "### Constituent Freshness (drifted 1, missing 0, fresh 1)"
    assert "| `lib-moved-on` | " in tables and "**Not compared (no compose-time hash):** `lib-cascade`." in tables
    findings = audit.project("--constituents")
    assert audit.sources == {"constituents": 1}
    assert [(f["type"], f["category"], f["name"]) for f in findings] == [
        ("changed", "constituent", "lib-moved-on")]
    classified = audit.classify()
    assert classified["by_severity"]["HIGH"] == 1 and classified["total_findings"] == 1
    assert classified["drift_score"] == "SIGNIFICANT"
    assert _next_workflow(classified) == "update-skill"
    # The route never diffs: steps 2 to 4 do not run for a compose-mode stack.
    assert not (audit.data / "structural-diff.json").exists() and not audit.snapshot.exists()


def test_a_source_diff_would_read_a_compose_stack_as_removed(tmp_path):
    """Why the route exists: with no source tree, a re-index finds nothing,
    and the diff reads every compose-time entry as removed (CRITICAL)."""
    audit = Audit(tmp_path, _compose_entries(), [], **_compose_map([]))
    assert audit.diff()["summary"]["removed"] == 2
    assert audit.classify(audit.project())["drift_score"] == "CRITICAL"


def test_a_missing_constituent_grades_below_a_drifted_one(tmp_path):
    missing = {"skill_name": "lib-gone", "skill_path": "skills/lib-gone/", "metadata_hash": "sha256:" + "0" * 64}
    audit = Audit(tmp_path, _compose_entries(), None, **_compose_map([missing]))
    assert audit.run(COMPOSE, "compare-constituent-hashes").returncode == 0
    freshness = _load(audit.data / "constituent-freshness.json")
    assert [m["reason"] for m in freshness["missing"]] == ["metadata-not-found"]
    assert "**Missing constituents:** `lib-gone` (metadata-not-found)." in audit.render(COMPOSE)
    classified = audit.classify(audit.project("--constituents"))
    assert classified["by_severity"] == {"CRITICAL": 0, "HIGH": 0, "MEDIUM": 1, "LOW": 0}
    assert _next_workflow(classified) is None


# --------------------------------------------------------------------------
# #589: the stage data folder keeps the version folder SKF's own
# --------------------------------------------------------------------------


def _stage_files() -> set[str]:
    names = set()
    for path in (COMPOSE, STRUCTURAL, SEMANTIC, SEVERITY, REPORT):
        names |= set(re.findall(r"\{auditDataFolder\}/([\w.-]+\.json)", _read(path)))
    assert {"structural-diff.json", "findings.json", "severity.json", "file-drift.json",
            "constituent-freshness.json", "semantic-findings.json"} <= names, names
    return names


def _audited_skill(tmp_path: Path, stage_files: list[str], bare: list[str]) -> tuple[Path, Path]:
    """A skill `demo` 1.0.0 after two audits wrote their outputs."""
    skills, forge = tmp_path / "skills", tmp_path / "forge"
    package = skills / "demo" / "1.0.0" / "demo"
    package.mkdir(parents=True)
    (package / "SKILL.md").write_bytes(b"---\nname: demo\ndescription: Demo. Use when testing.\n---\n")
    (package / "metadata.json").write_bytes(b'{"name": "demo", "version": "1.0.0", "generated_by": "create-skill"}\n')
    version = forge / "demo" / "1.0.0"
    runs = ("20260101-000000", "20260102-000000")
    names = ["provenance-map.json", "extraction-snapshot.json", "audit-skill-result-latest.json", *bare]
    for run in runs:
        names += [f"drift-report-{run}.md", *(f".skf-audit/{run}/{n}" for n in stage_files)]
    for name in names:
        (version / name).parent.mkdir(parents=True, exist_ok=True)
        (version / name).write_bytes(b"{}\n")
    return skills, forge


@pytest.mark.parametrize("check,key", [("--purge-check", "purge_check"), ("--rename-check", "rename_check")],
                         ids=["purge", "rename"])
def test_the_stage_data_keeps_the_version_skf_owned(tmp_path, check, key):
    skills, forge = _audited_skill(tmp_path, sorted(_stage_files()), bare=[])
    result = subprocess.run([sys.executable, str(INVENTORY), str(skills), "--skill", "demo", check,
                             "--forge-data-folder", str(forge)],
                            capture_output=True, text=True, encoding="utf-8", check=False)
    assert result.returncode == 0, result.stderr
    verdict = json.loads(result.stdout)[key]
    assert (verdict["verdict"], verdict["forge_ownership"]) == ("ok", "skf"), verdict


def test_a_bare_stage_file_would_block_a_purge(tmp_path):
    """Why the folder's name holds `.skf-`: a bare new name reads as a file SKF did not write."""
    skills, forge = _audited_skill(tmp_path, [], bare=["structural-diff.json"])
    result = subprocess.run([sys.executable, str(INVENTORY), str(skills), "--skill", "demo", "--purge-check",
                             "--forge-data-folder", str(forge)],
                            capture_output=True, text=True, encoding="utf-8", check=False)
    verdict = json.loads(result.stdout)["purge_check"]
    assert verdict["verdict"] == "not-skf-output"
    assert verdict["forge_foreign_entries"] == ["1.0.0/structural-diff.json"]


# --------------------------------------------------------------------------
# #597: one audited version, bound from the helper
# --------------------------------------------------------------------------


def _init_1() -> str:
    return _slice(_read(INIT), "### 1. Get Skill Path", "### 2. Load Forge Tier")


def _bind_list() -> str:
    """§1's list of the values every branch binds from the helper."""
    return _slice(_init_1(), "**Bind** the audited version from the `resolve` object", "§6 writes the audited")


def test_init_binds_the_audited_version_from_the_helper():
    section = _init_1()
    assert _fenced_line(section, " resolve ") == RESOLVE_CMD
    bindings = dict(BINDING_RE.findall(_bind_list()))
    for name, field in {
        "{audited_version}": "chosen_version",
        "{audited_version_reason}": "reason",
        "{manifest_version}": "active_version",
        "{resolved_skill_package}": "skill_package",
        "{forge_version}": "forge_version",
        "{provenanceMap}": "paths.provenance_map.path",
    }.items():
        assert bindings.get(name) == field, name
    flow = _flow(section)
    # [M] and a full path bind a named version through the same helper.
    assert "**[M]** runs the command above again with `--version '{active_version}'`" in flow
    # The helper reads a full path's version from the file, and checks it.
    assert 'run the command above with `--version-of "{skill_path}/metadata.json"`' in flow
    assert "--version {version}" not in flow
    assert "run the `resolve` command above again and bind its values anew" in flow
    assert "Run `uv run {skillInventoryHelper} \"{skills_output_folder}\" --skill '{skill_name}'`" in flow
    for reason in ("`manifest-and-link`", "`manifest`", "`link`", "`manifest-lags-link`", "`flat-layout`",
                   "`missing`", "`newest-on-disk`", "`SKILL_NOT_FOUND`", "`DIR_NOT_FOUND`"):
        assert reason in section, reason
    for hand_walk in (".export-manifest.json", "read the `active` symlink", "`generated_at` timestamps",
                      "audit_target_version", "manifest_symlink_drift", "{active_version}/{skill_name}/"):
        assert hand_walk not in section, hand_walk


def test_init_offers_the_skills_when_none_was_named():
    """#594 (audit part): a name or path the invocation gave is used in both
    modes; an interactive run without one offers the SKF skills, a headless
    one halts input-missing."""
    section = _flow(_init_1())
    assert ("A `skill_name` or `skill_path` the invocation supplied answers the question above, and it is not "
            "asked.") in section
    assert ('run `uv run {skillInventoryHelper} "{skills_output_folder}"` and, above the question, list, numbered, '
            'the `name` and `active_version` of each `skills[]` entry whose `skf_skill` is true') in section
    # #1133 (leanness-5): the headless rules add only what the halts above do not say.
    assert ('**Headless default** (when `{headless_mode}`): nothing is asked again, and every §1 halt uses phase '
            '`init:skill-path`. With neither `skill_name` nor `skill_path`, HALT with **exit 2**, '
            '`halt_reason: "input-missing"`, with no `skill_name` in the payload. The "Skill not found" case halts '
            'with **exit 3**, `halt_reason: "skill-not-found"`, in place of asking again.') in section
    # the "Skill not found" case: no version on disk (items 4 and 5), a package path with no version, no SKILL.md
    for route in ('no version of the skill is on disk. Take the "Skill not found" halt below',
                  'Take the "Skill not found" halt below with the helper\'s `detail`',
                  'A `metadata.json` that is missing or names no `version` leaves no version to audit: take the '
                  '"Skill not found" halt below.',
                  '"Skill not found at `{resolved_skill_package}`. Check the path and try again."'):
        assert route in section, route
    # A crashed or missing inventory helper is helper-missing, not a missing skill.
    assert ('A command that prints no JSON crashed (On Activation already checked `uv`): HALT with **exit 3**, '
            '`halt_reason: "helper-missing"`') in section
    assert ('else HALT with **exit 3**, `halt_reason: "helper-missing"`, and the message "Cannot locate '
            '`skf-skill-inventory.py`') in section


def test_init_loads_the_bound_provenance_map():
    section = _slice(_read(INIT), "### 4. Load Provenance Map", "### Stack Skill Detection")
    assert "Load the provenance map at `{provenanceMap}`, the path §1 bound" in section
    assert "**If `{provenanceMap}` is null**" in section
    assert "{active_version}" not in section and "from file mtime" not in section
    # The baseline facts come from the normalize call.
    for name, field in {"{export_count}": "export_count", "{provenance_generated_at}": "generated_at",
                        "{provenance_age_days}": "age_days", "{provenance_age_source}": "age_source",
                        "{provenance_age_from}": "age_from"}.items():
        assert f"`{name}` ← `{field}`" in section, name
    baseline = _slice(_read(INIT), "### 7. Present Baseline Summary", "**Analysis plan")
    assert "{provenance_age_days} days" in baseline and "{export_count} exports" in baseline


def test_the_baseline_stops_only_on_doubt():
    """BMad Builder enhancement-8 (#599): every real choice has its own gate
    before §7, so §7 shows the baseline and goes on; it stops only when the
    baseline looks wrong, and there [X] stops the run with the baseline-only
    report. The headless default is unchanged, and the GATE line names the
    gate the Gates row lists, with its options and its [C] default."""
    init = _read(INIT)
    confirm = _flow(_slice(init, "### 7. Present Baseline Summary (Confirm Only on Doubt)", "**GATE"))
    assert "Ready to begin drift analysis?" not in init
    assert ("Display the summary and the plan. When neither doubt below holds, go straight on: load, read the "
            "entire file, and execute") in confirm
    assert "Either of these doubts stops the run here:" in confirm
    # #1132: skf-load-provenance.py baseline works each doubt out; §7 keeps what it means.
    assert ("**The tier dropped:** `{tier_dropped}` (§3) is true: the run takes steps 2 to 4 (no "
            "compose-mode stack, no code-mode stack and no docs-only skill), and `{current_tier}` (§2) comes before `{original_tier}` "
            "in the order Quick, Forge, Forge+, Deep.") in confirm
    assert ("**The baseline is old:** `{baseline_old}` (§3) is true: the provenance map is more than 90 days "
            "old.") in confirm
    # The number is stated once; each reason once, in the prompt line, by the tool the run lacks.
    assert init.count("90") == 1
    assert ("so it lacks {Quick: ast-grep, so exports are read by eye / Forge: ccc, so an export moved out of the "
            "scan list reads as removed / Forge+: QMD, so no semantic diff runs}, and its drift can reflect the "
            "tools rather than the source.") in confirm
    assert "`[US] Update Skill` (for a stack, `[SS] Create Stack Skill`) refreshes it." in confirm
    assert "- **[C] Continue the audit** (default) - **[X] Stop**, to refresh the baseline first" in confirm
    assert ('**[X]** HALTs with **exit 6**, `halt_reason: "user-cancelled"`, phase `init:baseline-confirm`: '
            '"Audit stopped: `{outputFile}` holds the baseline only.') in confirm
    # §6 wrote the report, so the halt envelope adds its path.
    assert '`"report_path": "{outputFile}"` once §6 wrote the report' in _read(INIT)
    row = _slice(_read(HEADLESS), "| 6    | user-cancelled", "\n")
    assert "step 1 §7 baseline confirm gate `[X]`" in row
    # Both tiers are bound by name from a helper: the run's in §2, the compile tier and the doubts in §3.
    found = _flow(_slice(init, "**If found** (exit 0 with `exists` true)", "\n"))
    assert "bind `{current_tier}` ← `tier`" in found and "log the tier with its `tier_source`" in found
    artifacts = _flow(_slice(init, "### 3. Load Skill Artifacts", "### 4."))
    assert "- `{original_tier}` ← `original_tier`: the tier the skill was compiled at" in artifacts
    assert "- `{tier_dropped}` ← `tier_dropped` and `{baseline_old}` ← `baseline_old`: §7's two doubts" in artifacts
    for by_hand in ("forge_tier", "confidence_tier", "doc_sources` is missing"):
        assert by_hand not in artifacts, by_hand
    gate = _slice(init, "**GATE [default: C]**", "\n")
    assert gate.startswith("**GATE [default: C]**: Baseline Confirm Gate [C/X], reached only on a doubt above.")
    assert 'log: "headless: auto-continue past baseline confirmation ({each doubt that holds})"' in gate
    # The other GATE line is §1's Manifest-vs-Symlink Gate, the Gates row's [N/M/X].
    assert init.count("**GATE") == 2 and "**GATE [default: N]**: headless mode auto-selects **[N]**" in init


BASELINE_RECORD = ('uv run {emitEnvelopeHelper} record --workflow skf-audit-skill --run-dir "{run_dir}" --decision '
                   '< "{run_dir}/decision.json"')


@pytest.mark.parametrize("original_tier", ["Forge+", None], ids=["tier-dropped", "no-compile-tier"])
def test_the_headless_baseline_confirm_records_its_decision(tmp_path, original_tier):
    """headless-gate-convention.md: a headless run that continues past a
    baseline doubt records the decision in the run sink, as step 1's other
    gates do, so the envelope's headless_decisions carries the doubt. The
    schema lists the gate, so the emitter's --workflow check takes the record,
    and the evidence holds a null compile tier as JSON null."""
    gate = _slice(_read(INIT), "**GATE [default: C]**", "\n")
    assert BASELINE_RECORD in gate
    # Only the headless auto-decision is recorded: an interactive [C] adds no `headless:` entry.
    assert ('({each doubt that holds})". In headless mode, after that log line, record the decision in the run '
            "sink: stage `{run_dir}/decision.json`") in gate
    staged = re.search(r"stage `\{run_dir\}/decision\.json` as `(\{\"gate\": \"init\.baseline-confirm\".*?\}\})`", gate)
    assert staged, "the decision the gate stages"
    assert "with JSON `null` for an `{original_tier}` that is null" in gate
    reason = "headless: auto-continue past baseline confirmation (the baseline is old)"
    tier = json.dumps(original_tier)
    decision = (staged.group(1).replace('"{original_tier}"', tier).replace("{current_tier}", "Forge")
                .replace("{provenance_age_days}", "120").replace("<the log line>", reason))
    run_dir = tmp_path / "skf-audit-skill-20260101-000000"
    run_dir.mkdir()
    (run_dir / "decision.json").write_bytes(decision.encode("utf-8"))
    # The prose command, its stdin redirect fed by hand.
    words = shlex.split(BASELINE_RECORD.partition(" < ")[0])
    assert words[:3] == ["uv", "run", "{emitEnvelopeHelper}"]
    args = [word.replace("{run_dir}", str(run_dir)) for word in words[3:]]
    done = subprocess.run([sys.executable, str(EMITTER), *args], input=decision.encode("utf-8"),
                          capture_output=True, timeout=60, check=False)
    assert done.returncode == 0, done.stderr
    halt = {"phase": "init:baseline-confirm", "reason": "stopped", "halt_reason": "user-cancelled"}
    envelope = subprocess.run([sys.executable, str(EMITTER), "emit-halt", "--workflow", "skf-audit-skill",
                               "--run-dir", str(run_dir), "--target", "stdout"],
                              input=json.dumps(halt).encode("utf-8"), capture_output=True, timeout=60, check=False)
    assert envelope.returncode == 0, envelope.stderr
    line = envelope.stdout.decode("utf-8").strip()
    [recorded] = json.loads(line[line.index("{"):])["headless_decisions"]
    assert recorded == {"gate": "init.baseline-confirm", "default_action": "C", "taken_action": "C",
                        "reason": reason, "evidence": {"original_tier": original_tier, "current_tier": "Forge",
                                                       "provenance_age_days": 120}}


def _two_versions(tmp_path: Path) -> tuple[Path, Path]:
    """demo 1.0.0 in the export manifest, 1.1.0 behind the `active` link (update-skill ran since)."""
    skills, forge = tmp_path / "skills", tmp_path / "forge"
    for version in ("1.0.0", "1.1.0"):
        package = skills / "demo" / version / "demo"
        package.mkdir(parents=True)
        (package / "SKILL.md").write_bytes(b"---\nname: demo\ndescription: Demo. Use when testing.\n---\n")
        (package / "metadata.json").write_bytes(
            f'{{"name": "demo", "version": "{version}", "generated_by": "create-skill"}}\n'.encode("utf-8"))
        _write_json(forge / "demo" / version / "provenance-map.json", {"entries": [], "version": version})
    _link_active(skills / "demo" / "active", "1.1.0")
    manifest = {"schema_version": "2", "exports": {"demo": {"active_version": "1.0.0", "versions": {
        "1.0.0": {"status": "active", "last_exported": "2026-01-01T00:00:00Z"}}}}}
    _write_json(skills / ".export-manifest.json", manifest)
    return skills, forge


def _resolve(values: dict[str, str], extra: list[str] | None = None) -> dict:
    result = _run_prose(RESOLVE_CMD + " " + " ".join(extra or []), values)
    assert result.returncode == 0, result.stdout + result.stderr
    return json.loads(result.stdout)["resolve"]


def _bound(resolved: dict) -> dict[str, object]:
    values = {}
    for name, field in BINDING_RE.findall(_bind_list()):
        value = resolved
        for part in field.split("."):
            assert isinstance(value, dict) and part in value, f"the helper prints no `{field}`"
            value = value[part]
        values[name] = value
    return values


def _values(skills: Path, forge: Path) -> dict[str, str]:
    return {"{skills_output_folder}": str(skills), "{skill_name}": "demo", "{forge_data_folder}": str(forge)}


def test_the_default_audits_the_active_links_version_folder(tmp_path):
    """A manifest that lags the link (#1132: an Info note, no gate), and the gate's [N]: provenance and outputs
    in the link's version folder."""
    skills, forge = _two_versions(tmp_path)
    bound = _bound(_resolve(_values(skills, forge)))
    assert bound["{audited_version}"] == "1.1.0"
    assert bound["{audited_version_reason}"] == "manifest-lags-link"
    assert Path(bound["{forge_version}"]).as_posix() == (forge / "demo" / "1.1.0").as_posix()
    assert Path(bound["{provenanceMap}"]).as_posix() == (forge / "demo" / "1.1.0" / "provenance-map.json").as_posix()
    assert Path(bound["{resolved_skill_package}"]).as_posix() == (skills / "demo" / "1.1.0" / "demo").as_posix()
    # Every step writes under the bound folder.
    for path in (INIT, COMPOSE, RE_INDEX, STRUCTURAL, SEMANTIC, SEVERITY, REPORT):
        assert _frontmatter(path)["outputFile"] == "{forge_version}/drift-report-{timestamp}.md", path.name


def test_m_audits_the_manifests_version_folder(tmp_path):
    skills, forge = _two_versions(tmp_path)
    bound = _bound(_resolve(_values(skills, forge), ["--version", "1.0.0"]))
    assert (bound["{audited_version}"], bound["{audited_version_reason}"]) == ("1.0.0", "requested")
    assert Path(bound["{provenanceMap}"]).as_posix() == (forge / "demo" / "1.0.0" / "provenance-map.json").as_posix()


def test_a_manifest_that_lags_the_link_gets_an_info_note(tmp_path):
    """#1132 (BMad Builder enhancement-1): after an update the manifest lags
    the link until the next export, so the audit goes on with the link's
    version and one Info note, as the Manifest-lag guard prescribes and Test
    Skill and Export Skill do; no gate decides, so nothing is recorded. The
    note's skill_path names the manifest's package, from the resolve object."""
    skills, forge = _two_versions(tmp_path)
    resolved = _resolve(_values(skills, forge))
    assert resolved["reason"] == "manifest-lags-link"
    assert resolved["paths"]["provenance_map"]["path"] is not None
    item = _slice(_init_1(), "2. `manifest-lags-link`", "3. `flat-layout`")
    note, gate = item.split("\n\n   Only when ", 1)
    note = _flow(note)
    assert ("the helper chose the link's version, as the Manifest-lag guard prescribes. Bind it (below) and print "
            "one Info note, filled from the `resolve` object: \"Auditing `{symlink_target}`, the version the "
            "`active` link names; the export manifest still names `{active_version}`. Run `[EX] Export Skill` to "
            "reconcile the manifest, or set `skill_path` to `{skill_group}/{active_version}/{skill_name}` to audit "
            "`{active_version}` instead.\" No gate decides anything here, so nothing is recorded.") in note
    for gated in ("**GATE", "[N]", "decision.json", "init.manifest-lags-link", "headless:"):
        assert gated not in note, gated
    # The note's path is the manifest's package, from the fields the helper prints.
    package = Path(resolved["skill_group"]) / resolved["active_version"] / "demo"
    assert (package / "SKILL.md").is_file()
    # Every gate word sits in the sub-case, after "Only when".
    assert gate.startswith("`paths.provenance_map.path` is null and `candidates.manifest.provenance_map` is set")
    for gated in ("**GATE [default: N]**", '{"gate": "init.manifest-lags-link"', "**[N] Audit the link's version",
                  "**[M] Audit the manifest's version ({active_version})**", "**[X] Abort**"):
        assert item.count(gated) == 1 and gated in gate, gated


def test_the_gate_says_when_the_links_version_has_no_map(tmp_path):
    """A quick-skill version has no provenance map: only then does §1 stop
    on the gate, and [N] stops at §4 with no baseline, which the gate and
    the headless log say."""
    skills, forge = _two_versions(tmp_path)
    (forge / "demo" / "1.1.0" / "provenance-map.json").unlink()
    resolved = _resolve(_values(skills, forge))
    assert resolved["reason"] == "manifest-lags-link"
    assert resolved["paths"]["provenance_map"]["path"] is None
    assert resolved["candidates"]["manifest"]["provenance_map"] is not None
    gate = _flow(_slice(_init_1(), "2. `manifest-lags-link`", "3. `flat-layout`"))
    assert ("Only when `paths.provenance_map.path` is null and `candidates.manifest.provenance_map` is set (the "
            "link's version has no provenance map and the manifest's has one), present the manifest-vs-symlink "
            "gate instead of the note") in gate
    assert "so **[N]** stops at §4 with no baseline to audit against" in gate
    assert "**[M]** audits `{active_version}` against its map" in gate
    assert ("so this run stops at step 1 (no-baseline): set skill_path to the {active_version} package to audit "
            "that version against its map.") in gate
    assert "degraded" not in gate and "recommended" not in gate
    # Exporting would move the manifest to the link's map-less version, so [X] names skill_path instead.
    assert ("phase `init:manifest-gate`). To audit `{active_version}`, set `skill_path` to "
            "`{skill_group}/{active_version}/{skill_name}` and re-run.") in gate
    assert "before re-running audit-skill" not in gate


# --------------------------------------------------------------------------
# #587: the run context lives in the drift report's frontmatter
# --------------------------------------------------------------------------


def test_the_template_has_a_slot_for_the_run_context():
    keys = set(_frontmatter(TEMPLATE))
    for slots in RUN_CONTEXT.values():
        assert set(slots) <= keys, set(slots) - keys


@pytest.mark.parametrize("path,slots", list(RUN_CONTEXT.items()), ids=RUN_CONTEXT_IDS)
def test_each_slot_is_written_by_its_step(path, slots):
    text = _read(path)
    if path == INIT:
        writer = _flow(_slice(text, "Create `{outputFile}` from `{templateFile}`:", "If the write fails"))
    else:
        writer = _flow(_slice(text, "Update {outputFile} frontmatter:", "\n"))
    for slot in slots:
        assert f"`{slot}`" in writer, slot


def _provenance(tmp_path: Path, front: dict) -> dict:
    """Report §3's command, run as written on a report with this frontmatter: its rows."""
    report = tmp_path / "drift-report-20260101-000000.md"
    report.write_bytes(("---\n" + yaml.safe_dump(front, sort_keys=False) + "---\n\n# Drift Report\n").encode("utf-8"))
    section = _slice(_read(REPORT), "### 3. Add Provenance Section", "### 4.")
    values = {"{outputFile}": str(report), "{auditDataFolder}": str(tmp_path / "stage"),
              "{project-root}": str(tmp_path)}
    result = _run_prose(_fenced_line(section, "{renderDriftTablesScript}"), values)
    assert result.returncode == 0, result.stdout + result.stderr
    return dict(re.findall(r"^\| \*\*(.+?)\*\* \| (.+) \|$", result.stdout, re.M))


def test_the_provenance_table_reads_the_frontmatter(tmp_path):
    """#1130: report §3 renders the table from the frontmatter with one call,
    and a distinct value of each key a row shows lands in that row."""
    section = _flow(_slice(_read(REPORT), "### 3. Add Provenance Section", "**Confidence Legend:**"))
    assert "Render the section's table from the frontmatter of {outputFile}" in section
    keys = set(_frontmatter(TEMPLATE))
    shown = sorted({field for fields in PROVENANCE_ROWS.values() for field in fields})
    assert set(shown) <= keys, set(shown) - keys
    front = {**_frontmatter(TEMPLATE), **{key: f"value{n:02d}" for n, key in enumerate(shown)},
             "provenance_generated_at": "value-created"}
    front.update(baseline_commit="a1b2c3d" + "0" * 33, audit_commit="d4e5f6a" + "1" * 33,
                 remote_head="c0ffee1" + "2" * 33, upstream_moved=True, provenance_age_days=41,
                 provenance_age_source="last_update",
                 ast_fallback_files=["value-ast.py"], applied_transforms=[{"transform": "value-transform", "count": 2}])
    expected = {key: str(value) for key, value in front.items()}
    expected.update(baseline_commit="a1b2c3d", audit_commit="d4e5f6a", remote_head="c0ffee1", upstream_moved="true",
                    ast_fallback_files="value-ast.py", applied_transforms="`value-transform` ×2")
    rows = _provenance(tmp_path, front)
    # latest_tag wins over remote_head, so remote_head shows in a run that found no tag.
    no_tag = _provenance(tmp_path, {**front, "latest_tag": None})
    for row, fields in PROVENANCE_ROWS.items():
        assert row in rows, row
        for field in fields:
            cell = no_tag[row] if field == "remote_head" else rows[row]
            assert expected[field] in cell, (row, field, cell)
    assert "a1b2c3d0" not in rows["Baseline Ref / Commit"]
    # the days count from the last update, so the creation date is not the date beside them
    assert "(last updated value" in rows["Provenance Age"] and "value-created" not in rows["Provenance Age"]
    # the stage folder sits inside the project root, so the table names it relative to it
    assert rows["Stage Data"].startswith(render_mod.code("stage/") + ": the JSON this run saved")


def test_no_step_keeps_a_value_no_stage_reads():
    for path in sorted(REFS.glob("*.md")):
        text = _read(path)
        for gone in ("audit_target_version", "manifest_symlink_drift", "split_body",
                     "mapping consumed by `structural-diff.md` §1 to collapse public-API renames",
                     "doc_drift_summary"):
            assert gone not in text, (path.name, gone)
    # #1129: no step writes lastStep, and none reads previousWorkflow.
    keys = set(_frontmatter(TEMPLATE))
    assert not keys & {"lastStep", "previousWorkflow"}, keys & {"lastStep", "previousWorkflow"}


@pytest.mark.parametrize("flag,readers", list(ROUTE_FLAGS.items()), ids=list(ROUTE_FLAGS))
def test_each_route_flag_is_read_back_from_the_report(flag, readers):
    """#1129: a flag that picks a route has a template slot, init §6 writes
    it, and each stage that reads it takes it from the report's frontmatter,
    so a compacted session keeps the route."""
    assert flag in _frontmatter(TEMPLATE), flag
    writer = _flow(_slice(_read(INIT), "Create `{outputFile}` from `{templateFile}`:", "If the write fails"))
    assert f"`{flag}`" in writer, flag
    clause = (f"`{{{flag}}}` is the `{flag}` value step 1 §6 wrote into {{outputFile}}'s frontmatter: read it "
              "there, not from memory")
    for path in readers:
        rules = _flow(_slice(_read(path), "## Rules", "## MANDATORY SEQUENCE"))
        assert clause in rules, (path.name, flag)


def test_every_run_creates_a_fresh_report():
    """With audit_ref in the frontmatter, the old re-audit gate would start
    firing; its [D] and [R] branches read state no stage keeps."""
    init = _read(INIT)
    for gone in ("Re-audit detection", "[F] Fresh audit", "[R] Resume", "Diff Against Prior Report",
                 "prior_findings", "Recent audit found"):
        assert gone not in init, gone
    create = _slice(init, "### 6. Create Drift Report", "### 7.")
    # Only the choice of the source the later steps read comes before it: no gate, no stop, no earlier report.
    before, made, _rest = create.partition("Create `{outputFile}` from `{templateFile}`:")
    assert made and before.split("\n", 2)[2].startswith("**What the later steps read.** When `{source_tree}` is set")
    for gate in ("HALT", "GATE", "[F]", "[C]", "{outputFile}", "drift-report-"):
        assert gate not in before, gate


def test_the_version_note_names_only_bound_values():
    report = _read(REPORT)
    for unbound in ("{skill_group}", "{new_version}", "{baseline_version}", "{audit_version}"):
        assert unbound not in report, unbound
    note = _slice(report, "**Version preservation (non-destructive).**", "\n")
    assert "keeps the audited version (`{audited_version}`) unchanged" in note
    assert "{IF the frontmatter's `audit_ref_source` is `checkout-latest`" in report
    # #1133 (architecture-4): the note states the guarantee and cites no other skill's section.
    assert "§" not in note
    assert not re.findall(r"skf-[a-z-]+/(?:references|assets|scripts)/", note), note
    for words in ("writes the new version in a folder of its own beside it, leaving the previous version on disk",
                  "repoints the skill's `active` link at it",
                  "the prior version's export-manifest entry becomes `status: archived`, its files kept for rollback",
                  "Do **not** recommend `skf-drop-skill` + `skf-create-skill` for a version bump"):
        assert words in note, words
    # the drift report's text names no section of another skill, so it depends on no other skill's numbering
    report_text = "".join(re.findall(r"^```markdown\n(.*?)^```", report, re.M | re.S))
    assert "## Remediation Suggestions" in report_text and "§" not in report_text


def test_the_report_states_each_rule_once():
    """#1133 (leanness-7): the Result Contract no longer repeats the halt
    envelope each stage's paragraph gives, §5 closes with the recommendation
    §2 chose instead of choosing one again (each block it wrote, read back
    from the report, so an Upstream moved line beside an Optional one keeps
    its `--target-ref`), and the CLEAN line itself says the skill is ready
    for Export Skill."""
    report = _read(REPORT)
    assert "Hard-halt envelope" not in report
    summary = _flow(_slice(report, "### 5. Present Final Report Summary", "### Result Contract"))
    assert ("and the saved report path (`{outputFile}`). Close with the recommendation §2's Workflow Recommendation "
            "chose: each block it wrote, read from `{outputFile}`.") in summary
    for gone in ("→", "CRITICAL or HIGH findings", "MEDIUM or LOW only", "--target-ref", "Export Skill"):
        assert gone not in summary, gone
    clean = _slice(report, "{IF CLEAN, with no `stack-citations.json`:}", "```")
    assert "applies}.{ Check what the skill says of the exports the **Signatures that differ, not graded** note" in clean
    assert clean.rstrip().endswith(
        "{ The skill is ready for `[EX] Export Skill`, when `upstream_moved` is not true.}"), clean
    # when upstream moved, the recommendation §5 closes with is §2's Upstream moved line, whatever the score
    recommendation = _slice(report, "### Workflow Recommendation", "### 3.")
    assert ("{IF the frontmatter's `upstream_moved` is true:}\n**Upstream moved.** The skill is built from "
            "`{baseline_ref}`") in recommendation
    assert "Run `[US] Update Skill` with `--target-ref {upstream_ref}`" in recommendation


def test_no_halt_logs_a_line_of_its_own():
    """#1133 (leanness-5): a halt's envelope is its headless record, so no
    halt in a stage file adds a `headless:` log line, on its own line or
    beside it; only the gates that go on log one."""
    init = _read(INIT)
    assert len([line for line in init.splitlines() if "HALT" in line]) > 10
    gates = []
    for path in sorted(REFS.glob("*.md")):
        for line in _read(path).splitlines():
            if "headless:" in line:
                assert "**GATE [default:" in line, (path.name, line)
                gates.append(path.name)
    # the manifest-lag and baseline-confirm gates of step 1, and the upstream-drift gate
    assert {"init.md", "upstream-checkout.md"} <= set(gates), gates
    assert "(the headless envelope is in the block below)" not in init
    assert init.count("**Headless default**") == 1


def test_only_health_check_keeps_a_frontmatter_comment():
    """#1133 (leanness-8): each frontmatter comment of the stage files said
    what the body says where it acts (a probe order's Resolve line, a
    loading route, a save to the stage data folder). health-check.md keeps
    its one, since its body never says where `shared/health-check.md`
    resolves."""
    stages = [path for path in sorted(REFS.glob("*.md")) if _read(path).startswith("---\n")]
    assert {path.name for path in stages} >= {"init.md", "re-index.md", "report.md", "health-check.md"}
    for path in stages:
        text = _read(path)
        # a line that starts with `#`, or a value followed by an inline `# comment`
        comments = [line for line in text[4:text.index("\n---\n", 4)].splitlines() if re.search(r"(?:^|\s)#", line)]
        if path.name == "health-check.md":
            assert "resolves relative to the SKF module root" in " ".join(comments), comments
        else:
            assert comments == [], (path.name, comments)


def test_init_records_the_fetch_outcome():
    """Every outcome of the one upstream call (#588) records its fetch value,
    and whether upstream moved, for the report and the envelope."""
    upstream = _flow(_slice(_read(INIT), "### 5b. Detect Upstream Drift", "### 6. Create Drift Report"))
    for outcome in ('`upstream_fetch = "skipped: compose-mode stack"`', '`upstream_fetch = "ok"`',
                    '`upstream_fetch = "skipped: {skip_reason}"`', '`upstream_fetch = "failed:{fetch_error}"`',
                    '`upstream_fetch = "failed:helper-unavailable"`'):
        assert outcome in upstream, outcome
    for moved in ("`upstream_moved = true`", "`upstream_moved = false`", "`upstream_moved = null`"):
        assert moved in upstream, moved


# --------------------------------------------------------------------------
# #589: semantic-diff ends its step itself, and every table has a category
# --------------------------------------------------------------------------


def test_a_missing_registry_takes_the_direct_content_fallback():
    """#681: a Deep-tier audit of a skill with no extraction collection
    registered (one compiled below Deep tier, or whose collection is gone)
    reads the skill's own files, as for an empty collection, whatever tier
    the skill was compiled at. The Semantic Drift header says where the
    claims came from and names the collection or why there is none, and
    every row carries the run's label. The plain skip is gone: §4 writes
    the section and §5 moves on."""
    text = _read(SEMANTIC)
    section = _flow(_slice(text, "### 2. Query Original Knowledge Context", "### 3."))
    assert ("Run items 1 to 4 in the main thread (Pattern 3, data operations): only the main thread can end this "
            "step") in section
    # #1271: the find sentence binds the `{collection_name}` the cases below use.
    assert "and bind `{collection_name}` ← its `name` when there is one" in section
    missing = _slice(section, "**Registry entry missing.**", "**Registry entry present but")
    assert "Whatever tier the skill was compiled at, a Deep-tier audit still checks its claims" in missing
    assert ("bind `{collection_label}` ← `none (no QMD extraction collection is registered for {skill_name})` "
            "and take the **direct-content fallback** below. Never skip the step for it.") in missing
    for gone in ("Skipped", "stepsCompleted", "auto-proceed"):
        assert gone not in missing, gone
    empty = _slice(section, "**Registry entry present but", "**Registry entry present and populated.**")
    assert "Bind `{collection_label}` ← `{collection_name} (registered but empty)`" in empty
    # #1271: qmd indexes on `qmd collection add`, so an empty collection's
    # folder is almost always gone or holds no matching file. The log gives
    # setup's route (show, remove, or update then embed) instead of a bare
    # `qmd update`, and a collection QMD no longer holds is a stale entry
    # that takes the same fallback.
    for kept in (
            "`No files found in collection: {collection_name}`",
            "or `Files: 0` in `qmd status` whatever its `(updated ...)` text",
            "Do **not** proceed to querying",
            "and fall through to the **direct-content fallback** below instead of skipping outright",
            "`qmd collection show '{collection_name}'` gives its folder",
            "run `qmd collection remove '{collection_name}'`",
            "a Create Skill run of `{skill_name}` then registers a fresh collection",
            "When the folder does hold such files, run `qmd update` (it re-indexes every collection on this "
            "machine and empties any whose folder is gone), then `qmd embed -c '{collection_name}'`",
            "(the CLI prints `Collection not found: {collection_name}` and exits 1)",
            "QMD holds no collection `{collection_name}`: its registry entry is stale, and the next Deep-tier "
            "setup cleans it. A Create Skill run of `{skill_name}` registers a fresh collection.\"",
            "bind `{collection_label}` ← `{collection_name} (registered but not in QMD)` and take the same "
            "**direct-content fallback**",
            "Until a Create Skill run of `{skill_name}` registers a fresh collection, later audits keep that "
            "fallback, which reads the skill's own files."):
        assert kept in empty, kept
    assert text.count("qmd update") == 1
    assert text.index("When the folder does hold such files") < text.index("qmd update")
    for gone in ("never been indexed", "never indexed", "{collection.path}", "(updated never)"):
        assert gone not in text, gone
    # The audit repeats setup's advice for an empty collection: whichever of
    # the two changes first, the other follows (the emitter splits the
    # caveat across string literals, so only this part is pinned).
    caveat = "collection on this machine and empties any whose folder is gone"
    assert caveat in text
    assert caveat in _read(EMITTER)
    populated = _slice(section, "**Registry entry present and populated.**", "**Direct-content fallback**")
    assert ("bind `{collection_label}` ← `{collection_name}`, `{claims_source}` ← `from QMD` and "
            "`{confidence}` ← `T2`") in populated
    fallback = _slice(section, "**Direct-content fallback**", "2. Query the collection")
    assert ("(used when no extraction collection is registered for the skill, or the one registered is empty or "
            "not in QMD)") in fallback
    assert ("Bind `{claims_source}` ← `read from its SKILL.md and references/*.md in direct-content fallback "
            "mode` and `{confidence}` ← `T1-low-fallback`") in fallback
    compiled = _slice(text, "### 4. Compile Semantic Drift Section", "### 5.")
    header = _flow(_slice(compiled, "## Semantic Drift", "{what the command printed, unchanged}"))
    assert ("**Method:** the skill's claims ({claims_source}) checked against the current source (Deep tier) "
            "**QMD Collection:** {collection_label}") in header
    # #1130: every saved row carries the run's label, which the renderer prints.
    assert "and `confidence` `{confidence}`." in _flow(compiled)
    assert "| T2 |" not in text
    # The one skip left is §1's, below Deep tier.
    assert text.count("**Status:** Skipped") == 1


# --------------------------------------------------------------------------
# #589 (BMad Builder architecture-2): a code-mode stack is audited from the
# project root it was scanned from
# --------------------------------------------------------------------------


CODE_MODE_FILES = {"node_modules/lib-a/index.js": "lib-a", "node_modules/lib-b/retry.js": "lib-b"}


def _code_mode_provenance() -> dict:
    """create-stack-skill's code-mode variant: no top-level source_root, one
    commit per repository, each source_file relative to the project root."""
    return {"provenance_version": "2.0", "skill_name": "app-stack", "skill_type": "stack",
            "source_repo": ["https://github.com/acme/lib-a", "https://github.com/acme/lib-b"],
            "source_commit": {"acme/lib-a": "1" * 40, "acme/lib-b": "2" * 40},
            "generated_at": "2026-01-01T00:00:00Z", "integrations": []}


def test_a_single_skill_takes_its_source_root_from_metadata_when_the_map_records_none():
    """create-skill's map holds no source_root, only metadata.json does, so step 1 §5 falls back to it, as it does for
    the commit, before it checks that the folder exists."""
    init = _read(INIT)
    facts = _flow(_slice(init, "**Baseline facts.**", "### 4."))
    assert "`{recorded_source_root}` ← `source_root`: the absolute path of the source root metadata.json records" in facts
    source = _flow(_slice(init, "### 5. Resolve Source Path", "### 5b."))
    fallback = "If `{source_root}` is null in the projection (a map create-skill wrote records none), fall back to `{recorded_source_root}` (§3)."
    assert fallback in source
    assert source.index("**Every other skill**") < source.index(fallback) < source.index("**Validate:**")


def test_a_code_mode_stack_reaches_step_2_with_its_source_root(tmp_path):
    """normalize finds no single source root in a code-mode map, so step 1 §5
    binds the project root, where every file of the map resolves; step 2 then
    reads them there, and step 3 diffs them library by library."""
    project = tmp_path / "project"
    for rel in CODE_MODE_FILES:
        (project / rel).parent.mkdir(parents=True, exist_ok=True)
        (project / rel).write_bytes(b"export function f() {}\n")
    entries = [_entry(f"f_{lib.replace('-', '_')}", rel, 1, source_library=lib) for rel, lib in CODE_MODE_FILES.items()]
    audit = Audit(tmp_path, entries, None, **_code_mode_provenance())
    normalized = _run_prose(NORMALIZE_CMD, audit.values)
    assert normalized.returncode == 0, normalized.stderr
    flags = json.loads(normalized.stdout)
    assert (flags["is_stack_skill"], flags["compose_mode_stack"]) == (True, False)
    assert (flags["source_root"], flags["baseline_commit"], flags["baseline_ref"]) == (None, None, None)
    # Step 1 §5 binds the project root; §5b's helper then skips on the null baseline.
    source = _flow(_slice(_read(INIT), "### 5. Resolve Source Path", "### 5b."))
    assert ("**A code-mode stack** (`{is_stack_skill}` true, `{compose_mode_stack}` false) has no single "
            "`source_root` in its map") in source
    assert "Bind `{source_root}` ← `{project-root}`." in source
    source_root = project
    for rel in flags["bounded_scan_files"]:
        assert (source_root / rel).is_file(), rel
    # Step 2: the scan list and a snapshot read there, each export tagged with its library.
    values = {**audit.values, "{project-root}": str(project)}
    (scan_list,) = [line.strip() for line in _read(RE_INDEX).splitlines()
                    if line.strip().startswith("uv run {extractionSnapshotHelper} scan-list ")]
    scan = _run_prose(scan_list, values)
    assert scan.returncode == 0, scan.stdout + scan.stderr
    details = _write_json(audit.data / "export-details-1.json", {
        "files": list(CODE_MODE_FILES),
        "exports": [{"name": e["export_name"], "file": e["source_file"], "line": 1, "type": "function",
                     "signature": "export function f() {}"} for e in entries]})
    build = subprocess.run([sys.executable, str(SNAPSHOT), "build", "--source-root", str(source_root), "--tier",
                            "Quick", "--date", TIMESTAMP, "--provenance-map", str(audit.provenance), "--details",
                            str(details), "-o", str(audit.snapshot)],
                           capture_output=True, text=True, encoding="utf-8", timeout=120, check=False)
    line = json.loads(build.stdout)
    assert (build.returncode, line["complete"]) == (0, True), build.stdout + build.stderr
    snapshot = _load(audit.snapshot)
    assert {f["file"]: f["status"] for f in snapshot["files"]} == {rel: "read-by-eye" for rel in CODE_MODE_FILES}
    assert sorted(e["source_library"] for e in snapshot["exports"]) == ["lib-a", "lib-b"]
    # Step 3: one diff per library, no drift.
    diff = audit.diff(" --group-by source_library")
    assert {g["source_library"] for g in diff["groups"]} == {"lib-a", "lib-b"}
    assert diff["removed"] == [] and diff["added"] == []


# --------------------------------------------------------------------------
# #594 and BMad Builder enhancement-4/enhancement-5: the baseline each skill
# records decides its route
# --------------------------------------------------------------------------


def test_a_skill_without_a_provenance_map_stops_and_names_test_skill():
    """Degraded mode had no baseline downstream, so it is gone: the
    `degraded` input, its gate, its decision and confidence_mode."""
    section = _flow(_slice(_read(INIT), "### 4. Load Provenance Map", "### Stack Skill Detection"))
    assert ('**If `{provenanceMap}` is null** (no map in the version folder, nor a flat copy): the skill records '
            'no baseline') in section
    assert ('HALT with **exit 3**, `halt_reason: "no-baseline"`, phase `init:provenance`, in either mode') in section
    assert "`[TS] Test Skill`" in section and "`[CS] Create Skill`" in section
    for path in [SKILL, *sorted(REFS.glob("*.md")), TEMPLATE]:
        text = _read(path)
        for gone in ("degraded", "Degraded", "confidence_mode", "[D]egraded", "init.degraded-mode"):
            assert gone not in text, (path.name, gone)
    inputs = _slice(_read(SKILL), "| **Inputs** |", "\n")
    assert "`degraded`" not in inputs and "`tier_override`" in inputs


def test_init_routes_a_docs_only_skill_to_its_document_hashes():
    init = _read(INIT)
    assert _frontmatter(INIT)["docsOnlyStepFile"] == DOC_DRIFT.name
    assert _frontmatter(DOC_DRIFT)["classifyStepFile"] == SEVERITY.name
    assert _frontmatter(SEVERITY)["reportStepFile"] == REPORT.name
    artifacts = _flow(_slice(init, "### 3. Load Skill Artifacts", "### 4."))
    # #1132: skf-load-provenance.py baseline decides docs-only and the missing hashes; §3 routes on its JSON.
    assert ("- `{docs_only_skill}` ← `docs_only_skill`: true when the `scope_type` metadata.json records, or the "
            "`source_type` an older one records, is `docs-only`, never from the brief") in artifacts
    assert ("Then route on `no_baseline`. **`no-doc-hashes`**: a docs-only skill has no source tree") in artifacts
    assert ('here no entry of it has a `content_hash` (create-skill records null for a document it could not '
            'fetch), so nothing records the documents\' state: HALT with **exit 3**, `halt_reason: "no-baseline"`, '
            'phase `init:baseline`') in artifacts
    assert ("**A docs-only skill** (`{docs_only_skill}` true) otherwise skips §4, Stack Skill Detection and §5, "
            "takes §5b's docs-only skip, and continues at §6. Every other skill continues at §4.") in artifacts
    upstream = _flow(_slice(init, "### 5b. Detect Upstream Drift", "**Otherwise**"))
    assert 'A docs-only skill (§3) skips it the same way, with `upstream_fetch = "skipped: docs-only skill"`' in (
        upstream)
    confirm = _flow(_slice(init, "### 7. Present Baseline Summary", "**GATE"))
    assert "or `{docsOnlyStepFile}` when `{docs_only_skill}` is true" in confirm
    # Steps 5a and 5 pick their next step from the flag, so they read it from
    # the report, where a compacted session cannot lose it.
    for path in (DOC_DRIFT, SEVERITY):
        assert ("`{docs_only_skill}` is the `docs_only_skill` value step 1 §6 wrote into {outputFile}'s "
                "frontmatter: read it there, not from memory") in _flow(_read(path)), path.name
    stages = _flow(_slice(_read(SKILL), "## Stages", "## Invocation Contract"))
    assert ("A docs-only skill skips stages 2 to 4 too (step 1 §3): init.md → doc-drift.md → "
            "severity-classify.md → report.md.") in stages
    severity = _slice(_read(SEVERITY), "### 1. Build the Findings File", "### 2.")
    assert _fenced_line(severity, "--doc-drift") == (
        'uv run {severityClassifyHelper} --doc-drift "{auditDataFolder}/doc-drift.json" '
        '-o "{auditDataFolder}/findings.json"')


def _docs_only_skill(tmp_path: Path, names: tuple[str, ...], unhashed: tuple[str, ...] = ()) -> tuple[Path, Path]:
    """A docs-only skill whose doc_sources hash local documents (file:// URLs,
    which skf-detect-docs.py reads as it reads a fetched page); an `unhashed`
    one records the null hash create-skill writes when a fetch failed."""
    docs = tmp_path / "docs"
    docs.mkdir()
    sources = []
    for name in names:
        (docs / name).write_bytes(f"# {name} v1\n".encode("utf-8"))
        digest = "sha256:" + hashlib.sha256((docs / name).read_bytes()).hexdigest()
        sources.append({"url": "file://" + (docs / name).as_posix(), "detected_via": "brief_doc_urls",
                        "content_hash": None if name in unhashed else digest})
    package = tmp_path / "skills" / "demo" / "1.0.0" / "demo"
    _write_json(package / "metadata.json", {"name": "demo", "version": "1.0.0", "scope_type": "docs-only",
                                            "source_root": None, "doc_sources": sources})
    return docs, package


# Step 5a §2's warning commands, with the stats count each one records.
DOC_WARNING_RE = re.compile(r'`(uv run \{emitEnvelopeHelper\} record --run-dir "\{run_dir\}" '
                            r'--warning "doc_[a-z_]+: \{([a-z_]+)\}")`')


@pytest.mark.parametrize("changed,unreachable,unhashed,score,warnings", [
    (("api.md",), (), (), "SIGNIFICANT", []),
    ((), (), (), "CLEAN", []),
    ((), ("guide.md",), (), "CLEAN", ["doc_fetch_failed: 1"]),
    ((), (), ("guide.md",), "CLEAN", ["doc_not_hashed: 1"]),
    ((), ("api.md",), ("guide.md",), None, []),
], ids=["a-document-changed", "no-document-changed", "a-document-unreachable", "a-document-not-hashed",
        "no-document-compared"])
def test_a_docs_only_skill_is_graded_by_its_documents(tmp_path, changed, unreachable, unhashed, score, warnings):
    """Step 5a's command saves the comparison, step 5 grades each changed
    document HIGH, so a docs-only skill whose source changed is no longer
    CLEAN and a maintain pipeline reaches update-skill. A comparison that
    reached no document halts instead of vouching for documents nobody
    read, and one that left some out records how many in the envelope."""
    docs, package = _docs_only_skill(tmp_path, ("api.md", "guide.md"), unhashed)
    for name in changed:
        (docs / name).write_bytes(f"# {name} v2\n".encode("utf-8"))
    for name in unreachable:
        (docs / name).unlink()
    audit = Audit(tmp_path, [], None)
    audit.values["{resolved_skill_package}"] = str(package)
    result = audit.run(DOC_DRIFT, "compare-hashes")
    assert result.returncode == 0, result.stderr
    stats = _load(audit.data / "doc-drift.json")["stats"]
    assert (stats["total_tracked"], stats["changed"], stats["fetch_failed"], stats["skipped_null_hash"]) == (
        2, len(changed), len(unreachable), len(unhashed))
    # #1130: step 5a §3's command prints the section from the saved comparison.
    audit.values["{timestamp}"] = TIMESTAMP
    section = audit.render(DOC_DRIFT)
    if changed:
        assert section.splitlines()[-1] == "**1 of 2 tracked documentation source(s) have changed since compile.**"
        assert "| 2026-01-01T00:00:00Z |" in section  # the run's UTC stamp, with its zone
    else:
        assert section.startswith(f"No documentation drift detected. {stats['unchanged']} of 2 tracked")
    rules = _flow(_slice(_read(DOC_DRIFT), "**Once the comparison is saved, a docs-only skill**", "### 3."))
    if score is None:
        assert stats["changed"] + stats["unchanged"] == 0
        assert "**`stats.changed` + `stats.unchanged` is 0:** no document was compared" in rules
        assert ('HALT with **exit 3**, `halt_reason: "source-unreadable"`, phase `doc-drift:compare`, '
                '`"path": "{resolved_skill_package}/metadata.json"`') in rules
        return
    run_dir = tmp_path / "run"
    audit.values.update({"{run_dir}": str(run_dir), **{f"{{{key}}}": str(n) for key, n in stats.items()}})
    commands = DOC_WARNING_RE.findall(rules)
    assert [count for _, count in commands] == ["fetch_failed", "skipped_null_hash"]
    for command, count in commands:
        if stats[count]:
            recorded = _run_prose(command, audit.values)
            assert recorded.returncode == 0, recorded.stderr
    sink = run_dir / "warnings.jsonl"
    lines = sink.read_text(encoding="utf-8").splitlines() if sink.exists() else []
    assert [json.loads(line) for line in lines] == warnings
    findings = audit.project("--doc-drift")
    assert audit.sources == {"doc_drift": len(changed)}
    assert [(f["type"], f["category"]) for f in findings] == [("changed", "doc_source")] * len(changed)
    classified = audit.classify()
    assert classified["drift_score"] == score
    assert _next_workflow(classified) == ("update-skill" if changed else None)


# --------------------------------------------------------------------------
# #1110: a drift report template that names no readable file halts first
# --------------------------------------------------------------------------

TEMPLATE_CHECK = 'test -f "{driftReportTemplatePath}" && test -r "{driftReportTemplatePath}"'
TEMPLATE_HALT = 'HALT (exit code 3, `halt_reason: "template-missing"`) at phase `on-activation:template`'


def _bind_template(value: str, project_root: Path) -> str:
    """Step 3's binding: `{project-root}` replaced, a bare path from the skill root."""
    value = value.replace("{project-root}", project_root.as_posix())
    return value if os.path.isabs(value) else (AUDIT / value).as_posix()


def test_step_4_halts_on_a_template_that_names_no_readable_file():
    """The step 3 bullet binds the path as the file it names, and step 4
    checks it after the helpers and before the run folder, naming the key,
    the path and where the override lives."""
    skill = _read(SKILL)
    bullet = _flow(_slice(skill, "- `{driftReportTemplatePath}` ←", "\n"))
    assert bullet.startswith("- `{driftReportTemplatePath}` ← `workflow.drift_report_template_path`, else "
                             "`assets/drift-report-template.md`")
    assert ("bound as the file it names (`{project-root}` replaced by the project root, a bare path taken from "
            "`{skill-root}`); step 4 checks that it is a readable file") in bullet
    step_4 = _flow(_slice(skill, "4. **Pre-flight", "5. Load, read the full file"))
    assert step_4.count(TEMPLATE_HALT) == 1
    helpers = step_4.index('`halt_reason: "helper-missing"`) at phase `on-activation:helpers`')
    check = step_4.index(TEMPLATE_CHECK)
    halt = step_4.index(TEMPLATE_HALT)
    mkdir = step_4.index('claim-run --run-root "{project-root}/_bmad-output/.skf-run" --prefix skf-audit-skill-')
    assert helpers < check < halt < mkdir
    message = step_4[halt:mkdir]
    assert 'with `"path"` that path' in message
    assert "`drift_report_template_path` names `{driftReportTemplatePath}`, which is not a readable file." in message
    assert ("Point it at your copy in `{project-root}/_bmad/custom/skf-audit-skill.toml` or `.user.toml`, or, "
            "when it is the bundled `assets/drift-report-template.md`, "
            "add Skill Forge again with the skills CLI at the installed version (`npx skills@~1.13.1 add "
            "\"armelhbobdad/bmad-module-skill-forge#v<version>\" --skill \"*\"`, with -g for a global install; "
            "a person runs it and reads the security findings before answering, in their own terminal, not one a coding "
            "agent opened, where the skills CLI asks nothing, and an agent "
            "never runs it with a flag that skips them; `<version>` is the `version` under `[bmod]` in `bmod-skf/bmod.toml` in your skills folder), then ask "
            "the bmad skill to run `bmad setup skf` from the project root.") in message
    assert 'passes its payload to the emitter directly, with `"path"` added when the halt names one' in step_4


def test_the_template_halt_is_in_the_contract_and_the_schema():
    contract = _read(HEADLESS)
    [row_3] = [line for line in _slice(contract, "## Exit Codes", "## Result Contract").splitlines()
               if line.startswith("| 3 ")]
    assert "the drift report template names no readable file → `template-missing`" in row_3
    listed = _slice(contract, "`halt_reason` is one of:", "\n")
    assert '`"template-missing"`' in listed
    schema = _load(AUDIT_SCHEMA)
    assert schema["$defs"]["skf-envelope"]["const"]["exit_codes"]["template-missing"] == 3
    assert "template-missing" in schema["properties"]["halt_reason"]["enum"]
    comment = _flow(re.sub(r"(?m)^# ?", "", _read(AUDIT / "customize.toml")))
    assert ("On Activation step 4 halts the run (`template-missing`, exit 3) before the first question when the "
            "path names no readable file.") in comment
    # Before the run folder, the payload goes to the emitter directly, with the path.
    payload = {"phase": "on-activation:template", "reason": "`drift_report_template_path` names /p/house/drift.md, "
               "which is not a readable file.", "halt_reason": "template-missing", "path": "/p/house/drift.md"}
    proc = subprocess.run([sys.executable, str(EMITTER), "emit-halt", "--workflow", "skf-audit-skill", "--target",
                           "stderr"], input=json.dumps(payload), capture_output=True, text=True, encoding="utf-8",
                          check=False)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    envelope = json.loads((proc.stdout + proc.stderr).strip().partition(": ")[2])
    assert (envelope["exit_code"], envelope["halt_reason"], envelope["run_id"]) == (3, "template-missing", None)
    assert envelope["error"] == {"phase": "on-activation:template", "reason": payload["reason"],
                                 "path": "/p/house/drift.md"}


@pytest.mark.skipif(sys.platform == "win32" or shutil.which("bash") is None, reason="runs the check through bash")
@pytest.mark.parametrize("value,readable", [
    ("assets/drift-report-template.md", True),
    ("{project-root}/house/drift.md", False),
    ("house/drift.md", False),
], ids=["bundled-default", "missing-copy", "bare-override"])
def test_the_check_passes_the_default_and_fails_a_missing_copy(tmp_path, value, readable):
    """The bundled default passes the step 4 check; a copy that is not there,
    named from the project root or as a bare path from the skill root, fails."""
    path = _bind_template(value, tmp_path)
    assert path.startswith((tmp_path.as_posix(), AUDIT.as_posix()))
    # The check as step 4 writes it.
    written = re.search(r"if `([^`]*\{driftReportTemplatePath\}[^`]*)` fails, HALT", _read(SKILL))
    assert written, "step 4 shows no template check"
    assert written.group(1) == TEMPLATE_CHECK
    command = written.group(1).replace('"{driftReportTemplatePath}"', shlex.quote(path))
    proc = subprocess.run(["bash", "-c", command], capture_output=True, text=True, check=False)
    assert (proc.returncode == 0) is readable, (value, path)


# --------------------------------------------------------------------------
# #1132: init routes on skf-load-provenance.py baseline, run as §3 writes it
# --------------------------------------------------------------------------


def _baseline_fixture(tmp_path: Path, metadata: dict, provenance: dict | None, brief: str | None) -> dict[str, str]:
    """A package's metadata.json, its version folder's map and the skill's brief, as §3's placeholders."""
    package = tmp_path / "skills" / "demo" / "1.0.0" / "demo"
    forge = tmp_path / "forge"
    _write_json(package / "metadata.json", {"name": "demo", "version": "1.0.0", **metadata})
    provenance_map = ""
    if provenance is not None:
        provenance_map = str(_write_json(forge / "demo" / "1.0.0" / "provenance-map.json", provenance))
    if brief is not None:
        (forge / "demo").mkdir(parents=True, exist_ok=True)
        (forge / "demo" / "skill-brief.yaml").write_bytes(brief.encode("utf-8"))
    return {"{resolved_skill_package}": str(package), "{forge_data_folder}": str(forge), "{skill_name}": "demo",
            "{provenanceMap}": provenance_map, "{project-root}": str(tmp_path)}


@pytest.mark.parametrize("metadata,provenance,brief,tier,expected", [
    ({"confidence_tier": "Forge+"}, {"generated_at": "2020-01-01T00:00:00Z", "entries": []},
     "scope:\n  type: public-api\n---\n", "Forge",
     {"original_tier": "Forge+", "scope_type": "public-api", "scope_type_source": "brief", "docs_only_skill": False,
      "no_baseline": None, "tier_dropped": True, "baseline_old": True}),
    ({"scope_type": "docs-only", "confidence_tier": "Deep",
      "doc_sources": [{"url": "https://example.com/a.md", "content_hash": None}]}, None, None, "Quick",
     {"original_tier": "Deep", "scope_type": "docs-only", "scope_type_source": "metadata", "docs_only_skill": True,
      "no_baseline": "no-doc-hashes", "tier_dropped": False, "baseline_old": False}),
    ({"forge_tier": "Deep"}, None, None, "Quick",
     {"original_tier": "Deep", "scope_type": None, "scope_type_source": None, "docs_only_skill": False,
      "no_baseline": "no-provenance-map", "tier_dropped": False, "baseline_old": False}),
], ids=["public-api-brief-tier-dropped-old", "docs-only-no-hashes", "no-map"])
def test_section_3_runs_the_baseline_command_it_routes_on(tmp_path, metadata, provenance, brief, tier, expected):
    """§3's command, run as written, gives each value §3 binds and the
    `no_baseline` reason it routes on; a null map passes as an empty string."""
    section = _slice(_read(INIT), "### 3. Load Skill Artifacts", "### 4.")
    command = _fenced_line(section, " baseline ")
    assert command == ('uv run {loadProvenanceHelper} baseline --metadata "{resolved_skill_package}/metadata.json" '
                       '--brief "{forge_data_folder}/{skill_name}/skill-brief.yaml" --provenance-map '
                       '"{provenanceMap}" --current-tier "{current_tier}" --project-root "{project-root}"')
    values = {**_baseline_fixture(tmp_path, metadata, provenance, brief), "{current_tier}": tier}
    result = _run_prose(command, values)
    assert result.returncode == 0, result.stderr
    facts = json.loads(result.stdout)
    assert {key: facts[key] for key in expected} == expected
    # Each value §3 binds is one the helper prints.
    for name, field in BINDING_RE.findall(_flow(section)):
        assert field in facts, (name, field)
    assert set(dict(BINDING_RE.findall(_flow(section))).values()) == {
        "original_tier", "source_root", "scope_type", "docs_only_skill", "tier_dropped", "baseline_old"}
    assert "a null `{provenanceMap}` passed as an empty string" in _flow(section)


def test_section_3_halts_provenance_invalid_on_a_baseline_it_cannot_read(tmp_path):
    section = _slice(_read(INIT), "### 3. Load Skill Artifacts", "### 4.")
    values = {**_baseline_fixture(tmp_path, {}, {"entries": []}, None), "{current_tier}": "Forge"}
    Path(values["{provenanceMap}"]).write_bytes(b"[")
    result = _run_prose(_fenced_line(section, " baseline "), values)
    assert result.returncode == 1 and result.stdout == "" and "malformed JSON" in result.stderr
    assert ('If it exits 1, HALT with **exit 3**, `halt_reason: "provenance-invalid"`, phase '
            '`init:baseline`, showing its stderr, with `"path"` the file it names '
            '(`{resolved_skill_package}/metadata.json` or `{provenanceMap}`)') in _flow(section)
    assert values["{provenanceMap}"] in result.stderr


def test_section_3_halts_helper_missing_on_a_helper_without_baseline(tmp_path):
    """A skf-load-provenance.py older than `baseline` exits 2 through argparse,
    with usage on stderr: §3 sends that to helper-missing, never to an
    unreadable metadata.json or map."""
    section = _slice(_read(INIT), "### 3. Load Skill Artifacts", "### 4.")
    values = {**_baseline_fixture(tmp_path, {}, {"entries": []}, None), "{current_tier}": "Forge"}
    older = _fenced_line(section, " baseline ").replace(" baseline ", " baseline-unknown ", 1)
    result = _run_prose(older, values)
    assert result.returncode == 2 and result.stdout == "" and result.stderr.startswith("usage:")
    assert ('Any other non-zero exit HALTs with **exit 3**, `halt_reason: "helper-missing"`, phase `init:baseline`, '
            "showing its first stderr line: an older `skf-load-provenance.py`, with no `baseline` command, exits 2 "
            "that way, so ask the bmad skill to run `bmad setup skf` from the project root.") in _flow(section)


def test_section_2_takes_the_tier_from_the_helper_and_records_an_ignored_override():
    """§2 runs skf-forge-tier-rw.py effective with the input's override, so
    no step reads forge-tier.yaml or preferences.yaml by hand, and each
    ignored value reaches the envelope as a tier_override_ignored warning,
    which the schema names."""
    section = _slice(_read(INIT), "### 2. Load Forge Tier", "### 3.")
    flow = _flow(section)
    assert _fenced_line(section, " effective ") == (
        'uv run {forgeTierRwHelper} effective --target "{sidecar_path}/forge-tier.yaml" --preferences '
        "\"{sidecar_path}/preferences.yaml\" --tier-override='{tier_override}'")
    assert "with an unset `tier_override` input passed as an empty string" in flow
    assert ("display `warn: tier_override {value} ({where}) is not one of Quick, Forge, Forge+, Deep and was "
            "ignored`") in flow
    assert "write `tier_override_ignored: {value} ({where})` to `{run_dir}/warning.txt` with a file write" in flow
    assert ('run `uv run {emitEnvelopeHelper} record --run-dir "{run_dir}" --warning "$(cat '
            '"{run_dir}/warning.txt")"`') in flow
    for rejected in ("`invocation_override_rejected` for the input", "`override_rejected` for preferences.yaml"):
        assert rejected in flow, rejected
    for halt in ('**If it cannot be read** (exit 2', '"`{sidecar_path}/forge-tier.yaml` cannot be read: {its '
                 '`message`}.', '**Any other exit, or no JSON:** HALT with **exit 3**, '
                 '`halt_reason: "helper-missing"`, phase `init:forge-tier`'):
        assert halt in flow, halt
    assert "Load `{sidecar_path}/forge-tier.yaml`" not in flow and "Extract tier level" not in flow
    warnings = json.loads(_read(AUDIT_SCHEMA))["properties"]["warnings"]["description"]
    assert "tier_override_ignored (with the value and where it came from, input or preferences.yaml)" in warnings


def _effective_as_written(sidecar: Path, tier_override: str) -> subprocess.CompletedProcess:
    section = _slice(_read(INIT), "### 2. Load Forge Tier", "### 3.")
    return _run_prose(_fenced_line(section, " effective "),
                      {"{sidecar_path}": str(sidecar), "{tier_override}": tier_override})


def test_section_2_ignores_a_bad_input_override_and_the_envelope_names_it(tmp_path):
    """The I/O row: input `deep`, preferences Forge+, detected Forge runs at
    Forge+, and the warning §2 records reaches the envelope as
    `tier_override_ignored: deep (input)`."""
    sidecar = tmp_path / "sidecar"
    sidecar.mkdir()
    (sidecar / "forge-tier.yaml").write_bytes(b"tools:\n  ast_grep: true\n  ccc: false\ntier: Forge\n")
    (sidecar / "preferences.yaml").write_bytes(b"tier_override: Forge+\n")
    done = _effective_as_written(sidecar, "deep")
    assert done.returncode == 0, done.stderr
    payload = json.loads(done.stdout)
    assert (payload["exists"], payload["tier"], payload["tier_source"]) == (True, "Forge+", "override")
    assert (payload["invocation_override"], payload["invocation_override_rejected"]) == ("deep", True)
    assert payload["override_rejected"] is False
    # The line §2 writes, filled as it says, recorded and emitted as it says.
    template = re.search(r"write `(tier_override_ignored: \{value\} \(\{where\}\))`", _flow(_read(INIT))).group(1)
    line = template.replace("{value}", payload["invocation_override"]).replace("{where}", "input")
    assert line == "tier_override_ignored: deep (input)"
    run_dir = tmp_path / "skf-audit-skill-20260101-000000"
    run_dir.mkdir()
    record = subprocess.run([sys.executable, str(EMITTER), "record", "--run-dir", str(run_dir), "--warning", line],
                            capture_output=True, text=True, encoding="utf-8", check=False)
    assert record.returncode == 0, record.stderr
    halt = {"phase": "init:forge-tier", "reason": "stopped", "halt_reason": "forge-tier-missing"}
    envelope = subprocess.run([sys.executable, str(EMITTER), "emit-halt", "--workflow", "skf-audit-skill",
                               "--run-dir", str(run_dir), "--target", "stdout"], input=json.dumps(halt),
                              capture_output=True, text=True, encoding="utf-8", check=False)
    assert envelope.returncode == 0, envelope.stderr
    assert json.loads(envelope.stdout.strip().partition(": ")[2])["warnings"] == [line]


def test_section_2_passes_an_override_that_starts_with_a_dash_as_its_value(tmp_path):
    """`--tier-override='{tier_override}'` keeps a value such as `-Deep` the
    flag's own, so it is ignored with the warning instead of failing the
    call as a missing argument, which §2 would read as an unreadable file."""
    sidecar = tmp_path / "sidecar"
    sidecar.mkdir()
    (sidecar / "forge-tier.yaml").write_bytes(b"tools:\n  ast_grep: true\ntier: Forge\n")
    done = _effective_as_written(sidecar, "-Deep")
    assert done.returncode == 0, done.stderr
    payload = json.loads(done.stdout)
    assert (payload["tier"], payload["tier_source"]) == ("Forge", "detected")
    assert (payload["invocation_override"], payload["invocation_override_rejected"]) == ("-Deep", True)


def test_section_2_halts_forge_tier_missing_without_the_file_whatever_the_override(tmp_path):
    """The I/O row: no forge-tier.yaml and a valid input override still halts forge-tier-missing."""
    sidecar = tmp_path / "sidecar"
    sidecar.mkdir()
    done = _effective_as_written(sidecar, "Deep")
    assert done.returncode == 0, done.stderr
    payload = json.loads(done.stdout)
    assert payload["exists"] is False and payload["tier"] is None and payload["invocation_override"] == "Deep"
    missing = _flow(_slice(_read(INIT), "**If file missing** (exit 0 with `exists` false):", "**If it cannot"))
    assert ('HALT with **exit 3**, `halt_reason: "forge-tier-missing"`, phase `init:forge-tier`, '
            '`"path": "{sidecar_path}/forge-tier.yaml"`') in missing
    assert "Setup-forge has not been run. Cannot determine tool availability." in missing


def test_section_2_tells_an_unreadable_file_from_an_older_helper(tmp_path):
    """A forge-tier.yaml cut short exits 2 with the helper's JSON error on
    stderr (forge-tier-missing); an argparse failure, as an older helper
    without `--tier-override` gives, exits 2 with usage and no JSON, which
    §2 sends to helper-missing instead of to Setup Forge."""
    sidecar = tmp_path / "sidecar"
    sidecar.mkdir()
    (sidecar / "forge-tier.yaml").write_bytes(b"tools:\n  ast_grep: true\ntier: For")
    cut = _effective_as_written(sidecar, "")
    assert cut.returncode == 2 and cut.stdout == ""
    assert json.loads(cut.stderr)["status"] == "error"
    section = _slice(_read(INIT), "### 2. Load Forge Tier", "### 3.")
    older = _fenced_line(section, " effective ") + " --no-such-flag"
    usage = _run_prose(older, {"{sidecar_path}": str(sidecar), "{tier_override}": ""})
    assert usage.returncode == 2 and usage.stdout == "" and usage.stderr.startswith("usage:")
    flow = _flow(section)
    assert ("**If it cannot be read** (exit 2 with the helper's JSON error on stderr: it does not parse, is cut "
            "short, or names no valid tier)") in flow
    assert ("An exit 2 with no JSON on stderr counts here: an older `skf-forge-tier-rw.py`, with no `effective` "
            "command or no `--tier-override`, exits 2 that way, so ask the bmad skill to run `bmad setup skf` "
            "from the project root.") in flow
