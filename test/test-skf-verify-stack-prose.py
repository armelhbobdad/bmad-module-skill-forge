#!/usr/bin/env python3
"""Prose contract of skf-verify-stack's feasibility report (#590, #599).

No test runs a stage file, so these pin what the stages promise:

- the Plausible cap is stated once, in integration-verification-rules.md, and
  a pair with a literal Check 4 citation can reach Verified;
- no stage recomputes a helper's result by hand when the helper is missing;
- no stage halts a vacuous analysis (exit 8 `analysis-halted` is gone), and the
  report ends without a menu, so the Stages table's Auto-proceed column
  matches the GATE annotations of the stage files;
- the project slug comes from the shared helper that holds the slug rule;
- the report fills the template's one canonical verdict table, with the
  display table a separate table below it;
- the integrations stage takes each skill's language, exports and evidence
  tier from the inventory, never from metadata.json, and its pairs from the
  document's prose alone (no stack-manifest source, tag or column);
- the Plausible recommendation says what Check 4 reads, and the rules file
  keeps Checks 1 to 3 short around its two nudges (#1199);
- each fact has one home (the single-technology note, where each run
  variable is fixed);
- module-help.csv and skill-lifecycle.md name the file the skill writes.
"""

from __future__ import annotations

import csv
import importlib.util
import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
SKILL = REPO / "skills" / "skf-verify-stack"
REFERENCES = SKILL / "references"
RULES = REFERENCES / "integration-verification-rules.md"
VALIDATOR = REPO / "skills" / "bmod-skf" / "scripts" / "skf-validate-feasibility-report.py"


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _stage_files():
    return sorted(REFERENCES.glob("*.md"))


def _skill_markdown():
    return [SKILL / "SKILL.md", *_stage_files(), *sorted((SKILL / "assets").glob("*.md"))]


def _rel(path: Path) -> str:
    return path.relative_to(REPO).as_posix()


def _section(text: str, start: str, end: str) -> str:
    assert start in text, f"marker {start!r} missing"
    body = text[text.index(start):]
    assert end in body, f"marker {end!r} missing after {start!r}"
    return body[:body.index(end)]


# --- The Plausible cap, stated once ---------------------------------------------

# A sentence that caps a pair at Plausible: "cap the pair at `Plausible`",
# "caps at `Plausible`", "capped at Plausible".
CAP_RE = re.compile(r"\bcap(?:s|ped)?\b[^.\n]*?\bat `?Plausible", re.IGNORECASE)


def test_the_plausible_cap_lives_only_in_the_rules_file():
    for path in _skill_markdown():
        if path == RULES:
            continue
        match = CAP_RE.search(_read(path))
        assert match is None, f"{_rel(path)} restates the Plausible cap: {match.group(0)!r}"
    rules = _read(RULES)
    assert rules.count("**Plausible cap:**") == 1
    cap = rules[rules.index("**Plausible cap:**"):].split("\n\n", 1)[0]
    assert "This is the only cap." in cap


def test_a_literal_citation_can_reach_verified():
    rules = _read(RULES)
    cap = rules[rules.index("**Plausible cap:**"):].split("\n\n", 1)[0]
    # Inferred protocol tokens flag risks only; they never cap the pair.
    assert "never promotes a pair to `Verified` and never caps one at `Plausible`" in cap
    assert "A pair whose Checks 1 to 3 pass and whose Check 4 finds a literal citation is `Verified`." in cap
    check2 = _section(rules, "### 2. Protocol Compatibility Check", "### 3.")
    assert "or no token on either side, flags none" in check2
    integrations = _read(REFERENCES / "integrations.md")
    assert "no token on either side, or conflicting tokens with no adapter, flags a risk" not in integrations


# --- No hand-made fallback for a helper ------------------------------------------

FALLBACK_PHRASES = (
    "If `uv` is unavailable",
    "uv` unavailable",
    "Graceful degradation",
    "graceful degradation",
    "**Fallback path",
    "inline per the `--help`",
    "apply the ladder below inline",
    "equivalent structural check inline",
    "run the equivalent DFS",
    "claude.ai web",
)


@pytest.mark.parametrize("path", _skill_markdown(), ids=_rel)
def test_no_stage_recomputes_a_helper_by_hand(path):
    text = _read(path)
    for phrase in FALLBACK_PHRASES:
        assert phrase not in text, f"{_rel(path)} still holds a prose fallback: {phrase!r}"


def test_a_missing_helper_halts():
    skill = _read(SKILL / "SKILL.md")
    assert "Never recompute a helper's result by hand" in skill
    integrations = _read(REFERENCES / "integrations.md")
    cycles = _section(integrations, "`{cycleFinderHelper}` is SKF's `skf-find-cycles.py` helper under the module root.",
                      "uv run {cycleFinderHelper}")
    assert 'If it is missing: HALT (exit code 3, `halt_reason: "resolution-failure"`)' in cycles
    report = _read(REFERENCES / "report.md")
    gate = _section(report, "**Validate the report (deterministic gate).**", "uv run {validateFeasibilityReportHelper}")
    assert '(exit code 3, `halt_reason: "resolution-failure"`)' in gate


# --- No vacuous-analysis halt, no closing menu ------------------------------------


@pytest.mark.parametrize("path", _skill_markdown(), ids=_rel)
def test_no_stage_halts_a_vacuous_analysis(path):
    text = _read(path)
    for phrase in ("analysis-halted", "exit code 8", "Continue anyway", "Halt workflow", "Review full report"):
        assert phrase not in text, f"{_rel(path)}: {phrase!r}"


def test_exit_codes_table_has_no_exit_8():
    rows = [line for line in _read(REFERENCES / "exit-codes.md").splitlines() if re.match(r"\|\s*\d+\s*\|", line)]
    codes = [int(line.split("|")[1]) for line in rows]
    assert codes == [0, 2, 3, 4, 5, 6, 7]
    assert "menu" not in rows[codes.index(6)]


def _stages_table():
    skill = _read(SKILL / "SKILL.md")
    table = _section(skill, "## Stages", "## Invocation Contract")
    rows = {}
    for line in table.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) == 4 and cells[0].isdigit():
            rows[cells[2]] = cells[3]
    return rows


def test_stages_table_matches_the_gate_annotations():
    rows = _stages_table()
    assert len(rows) == 7
    for file, auto_proceed in rows.items():
        gated = "**GATE [default:" in _read(SKILL / file)
        # Step 1 waits only for the inputs no flag gave, so it never reads "No (confirm)" (#1200), and for a
        # path a flag gave that an interactive run does not find.
        expected = "Conditional (asks only for inputs no flag gave, or whose path was not found)" if gated else "Yes"
        assert auto_proceed == expected, f"{file}: {auto_proceed}"
    contract = _read(REFERENCES / "invocation-contract.md")
    flags = next(line for line in contract.splitlines() if line.startswith("| **Flags** |"))
    assert flags.endswith("; an interactive run still asks for another path when the one a flag gives is not "
                          "found |"), flags
    assert ("unless an interactive run finds no file there (the validation below then asks once)"
            in _read(REFERENCES / "init.md"))
    gates = next(line for line in contract.splitlines() if line.startswith("| **Gates** |"))
    assert "step 1 Input Gate" in gates and "step 6" not in gates
    assert "whose previous-report line offers the newest earlier report as its Enter default" in gates
    assert "| **Gates** |" not in _read(SKILL / "SKILL.md")
    # The envelope schema names the gate as its sibling copies do: no separate offer is left (#1200).
    schema = _read(REPO / "skills" / "bmod-skf" / "scripts" / "schemas" / "skf-verify-stack-result-envelope.v1.json")
    assert "step 1's offer" not in schema
    assert ("step 1's default of comparing against the newest earlier report (the previous-report line's Enter "
            "default)") in schema


# --- The slug comes from the shared helper ----------------------------------------


def test_the_slug_rule_lives_in_the_shared_helper():
    skill = _read(SKILL / "SKILL.md")
    assert "slugify `project_name` (lowercase" not in skill, "SKILL.md still slugifies in prose"
    assert "never slugify `project_name` by hand" in skill
    init = _read(REFERENCES / "init.md")
    assert "validateFeasibilityReportHelper:" in init.split("\n---\n", 1)[0]
    bind = _section(init, "**Bind `{project_slug}`.**", "**Pre-flight: skills folder existence.**")
    call = next(line for line in bind.splitlines() if line.startswith("uv run {validateFeasibilityReportHelper}"))
    assert call == 'uv run {validateFeasibilityReportHelper} --locate "{outputFolderPath}" --project-name "{project_name}"'
    assert "Bind `{project_slug}` ← `projectSlug`" in bind
    assert '(exit code 3, `halt_reason: "resolution-failure"`)' in bind
    # The call fits the helper's own parser.
    spec = importlib.util.spec_from_file_location("skf_validate_feasibility_report_prose", VALIDATOR)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    args = mod._build_parser().parse_args(["--locate", "forge", "--project-name", "My App"])
    assert args.locate == "forge" and args.project_name == "My App"


# --- One canonical verdict table ---------------------------------------------------

CANONICAL_HEADER = "| lib_a | lib_b | verdict | rationale |"


def test_the_report_fills_the_templates_one_verdict_table():
    template = _read(SKILL / "assets" / "feasibility-report-template.md")
    assert [line.strip() for line in template.splitlines()].count(CANONICAL_HEADER) == 1
    # The template's own comment no longer invites a second, appended table.
    verdicts = _section(template, "## Integration Verdicts", CANONICAL_HEADER)
    assert "Filled in place by integrations" in verdicts
    assert "Appended by" not in verdicts and "MUST be emitted" not in verdicts
    integrations = _read(REFERENCES / "integrations.md")
    write = _section(integrations, "### 6. Append to Report", "### 7.")
    assert "fill it in place instead of appending another one" in write
    assert "With zero integration pairs, leave the table with its header and delimiter rows only." in write
    assert "Emit the canonical" not in write
    # The display table goes in its own subsection below the canonical one,
    # after the fill, so the reader never takes it for the canonical table.
    assert "the §5 display table with the extra Context and Evidence columns" in write
    details = ("uv run {reportUpdateScript} replace-section --report \"{outputFile}\" --heading 'Integration Verdicts' "
               "--subsection 'Integration Details' < \"{run_dir}/integration-details.md\"")
    fill = "uv run {reportUpdateScript} fill-table --report \"{outputFile}\" --heading 'Integration Verdicts'"
    assert write.index(fill) < write.index(details)
    assert "After one blank line, add the display table" not in write


# --- One tier scale for the evidence strength -------------------------------------


def test_integrations_reads_the_inventory_not_metadata():
    integrations = _read(REFERENCES / "integrations.md")
    surfaces = _section(integrations, "### 3. Load Skill API Surfaces", "### 4.")
    # #1197: the merge helper joins the inventory's fields to each summary.
    assert 'merge --dir "{run_dir}/summaries" --inventory "{inventoryFile}"' in surfaces
    assert "**From `skill_inventory` (step 1 §2), also take**" not in surfaces
    for field in ("`language`", "`exports_documented`", "`inventory_exports`"):
        assert field in surfaces, field
    assert "so the parent never opens it" in surfaces
    assert "From metadata.json (read in parent" not in surfaces
    assert "`confidence_tier`" not in surfaces
    pairs = _section(integrations, "### 4. Cross-Reference Each Integration Pair", "**Cycle detection")
    assert "`(evidence from a {evidence_tier} skill)`" in pairs
    assert "Tier {n}" not in pairs and "confidence_tier" not in pairs
    # init.md names the inventory fields the stage takes.
    init = _read(REFERENCES / "init.md")
    for field in ("`language`", "`exports_documented`", "`evidence_tier`"):
        assert field in _section(init, "**Enumerate the skills with the shared helper:**", "**Failure-budget guard:**"), field
    assert "verdict-cap references" not in integrations


def test_the_pairs_come_from_the_documents_prose_alone():
    """No SKF producer writes a stack manifest's `integration_patterns` (a stack's
    metadata.json carries `integration_pairs`), so no stage reads one, tags a pair
    with its source, or shows a Source column."""
    integrations = _read(REFERENCES / "integrations.md")
    claims = _section(integrations, "### 2. Extract Integration Claims", "### 3.")
    assert claims.count("**Prose co-mention:**") == 1 and "**Source preference:**" not in claims
    display = _section(integrations, "### 5. Display Integration Results", "### 6.")
    assert "| Library A | Library B | Context | Verdict | Evidence |" in display
    write = _section(integrations, "### 6. Append to Report", "### 7.")
    assert "the extra Context and Evidence columns" in write
    for path in _skill_markdown():
        text = _read(path)
        for gone in ("integration_patterns", "stack manifest", "bmad-skill-manifest", "`source: ", "| Source |"):
            assert gone not in text, (_rel(path), gone)


# --- The Plausible recommendation matches Check 4 ---------------------------------


def test_the_plausible_recommendation_names_what_check_4_reads():
    synthesize = _read(REFERENCES / "synthesize.md")
    plausible = _section(synthesize, "**Plausible integration (from Step 03", "**Blocked integration")
    # Check 4 searches only the two skills' SKILL.md, so no other file
    # (a stack skill's metadata.json included) promotes the pair.
    assert "SKILL.md names the other" in plausible
    assert "[SS]" not in plausible and "integration_patterns" not in plausible
    assert "promote" not in plausible
    rules = _read(RULES)
    check4 = rules[rules.index("### 4. Documentation Cross-Reference"):]
    assert "Skill A's SKILL.md" in check4 and "Skill B's SKILL.md" in check4


def test_the_rules_file_keeps_the_two_nudges_around_short_checks():
    """#1199 leanness-8: Checks 1 to 3 are short definitions around the bridge-library and
    lock-file nudges, with no general interop advice and no Purpose block."""
    rules = _read(RULES)
    assert "## Purpose" not in rules
    check1 = _section(rules, "### 1. Language Boundary Check", "### 2.")
    check2 = _section(rules, "### 2. Protocol Compatibility Check", "### 3.")
    check3 = _section(rules, "### 3. Type Compatibility Check", "### 4.")
    assert "**check whether a bridge library already exists in the stack**" in check1
    assert "**two embedded databases may conflict on lock files" in check2
    for check in (check1, check2, check3):
        assert len([line for line in check.splitlines() if line.startswith("- ")]) <= 2, check
    for gone in ("Common patterns: JSON serialization", "both WebSocket", "C/C++ exposes FFI"):
        assert gone not in rules, gone


# --- One home for each fact -----------------------------------------------------------


REPORT_STAGES = ("coverage.md", "integrations.md", "requirements.md", "synthesize.md")


def test_the_stages_restate_no_helper_and_state_the_replaced_rule_once():
    """#1198: SKILL.md's Workflow Rules say why a stage runs a helper, and the
    stages hand their counts to the report-update helper instead of mapping them."""
    texts = {name: _read(REFERENCES / name) for name in REPORT_STAGES}
    for name, text in texts.items():
        for gone in ("one correct answer", "so delegate", "is judgment", "in-prose DFS", "Store the verdict",
                     "Technologies marked **Replaced**", "Write the `overallVerdict`", "Update frontmatter",
                     "Pipe the updated", "\u2190"):
            assert gone not in text, (name, gone)
    rule = "Do not emit a [CS]/[QS] recommendation for a Replaced technology"
    assert sum(text.count(rule) for text in texts.values()) == 1
    assert rule in _section(texts["synthesize.md"], "### 2. Generate Prescriptive Recommendations", "### 3.")


def test_the_single_technology_fact_lives_in_synthesize_only():
    fact = "single live technology"
    assert fact in _section(_read(REFERENCES / "synthesize.md"), "### 1.", "### 2.")
    report = _read(REFERENCES / "report.md")
    assert fact not in report
    framing = next(line for line in report.splitlines() if line.startswith("- **`FEASIBLE`:**"))
    assert "`## Executive Summary`" in framing


def test_the_run_variables_name_where_each_is_fixed():
    init = _read(REFERENCES / "init.md")
    variables = next(line for line in init.splitlines() if line.startswith("**Filename variables:**"))
    assert "`project_slug` by the Bind block at the top of this step" in variables
    assert "`project_slug` and `timestamp` were fixed at activation" not in variables
    comment = _read(REFERENCES / "report.md").split("\n---\n", 1)[0]
    assert "{project_slug} (bound at the top of init.md)" in comment
    assert "§2 + §4" not in comment


# --- The file the skill writes, named where users look ---------------------------


def _latest_name():
    init = _read(REFERENCES / "init.md")
    template = re.search(r"^outputFileLatest: '\{outputFolderPath\}/([^']+)'$", init, re.MULTILINE)
    assert template, "init.md frontmatter names outputFileLatest"
    return template.group(1)


def test_module_help_names_the_written_report():
    with (REPO / "skills" / "module-help.csv").open(encoding="utf-8", newline="") as handle:
        rows = [row for row in csv.DictReader(handle) if row["skill"] == "skf-verify-stack"]
    assert len(rows) == 1
    assert rows[0]["outputs"] == _latest_name() == "feasibility-report-{project_slug}-latest.md"


def test_skill_lifecycle_names_the_written_report():
    lifecycle = _read(REPO / "skills" / "bmod-skf" / "scripts" / "knowledge" / "skill-lifecycle.md")
    [line] = [line for line in lifecycle.splitlines() if line.startswith("VS → ")]
    assert "feasibility-report-{project_slug}-{timestamp}.md" in line
    assert _latest_name() in line
    assert "feasibility-report-{project_name}" not in lifecycle
