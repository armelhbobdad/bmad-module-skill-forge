#!/usr/bin/env python3
"""The shared snippet rules and the files that draft a snippet agree (13.0.0 dogfood findings, 13.1.0).

- One T2 rule: the snippet carries no T2 annotation, label or citation, and T2-future content reaches its
  gotchas line only through SKILL.md's `## Migration & Deprecation Warnings` section. skill-sections.md,
  create-skill's compile.md §3 and export's generate-snippet.md say so; none still says "T1-now content only"
  while another derives gotchas from T2-future annotations.
- One gotchas format: every file that drafts a snippet writes at most 3 pitfalls, separated by `; `, as the
  snippet format and the rebuild helper's slot count say.
- The api ranking keeps a name the provenance map holds, so a `specific-modules` skill whose documented
  surface sits outside its package entry point keeps its prior `|api:` names.
- Export's test-report note leaves a null score's clause out instead of printing `n/a%`, and its not-found note
  names a report the helper skipped as unfinished.
- The Key API Summary header the assembly rules give is one Test Skill's floor reads, with the Kind column the
  floor needs to check a row's Key parameters form.
"""

from __future__ import annotations

import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
SKILLS = REPO / "skills"
SHARED = SKILLS / "bmod-skf" / "scripts" / "shared" / "references"
RULES = SHARED / "snippet-content-rules.md"
SECTIONS = SHARED / "skill-sections.md"
ASSEMBLY = SHARED / "compile-assembly-rules.md"
COMPILE = SKILLS / "skf-create-skill" / "references" / "compile.md"
GENERATE = SKILLS / "skf-export-skill" / "references" / "generate-snippet.md"
LOAD = SKILLS / "skf-export-skill" / "references" / "load-skill.md"
SNIPPET_FORMAT = SKILLS / "skf-export-skill" / "assets" / "snippet-format.md"
QUICK_TEMPLATE = SKILLS / "skf-quick-skill" / "assets" / "skill-template.md"
COMPONENT_LIBRARY = SKILLS / "skf-create-skill" / "references" / "assembly-component-library.md"
STACK_TEMPLATE = SKILLS / "skf-create-stack-skill" / "assets" / "stack-skill-template.md"
REBUILD = SKILLS / "bmod-skf" / "scripts" / "skf-rebuild-managed-sections.py"
COVERAGE = SKILLS / "skf-test-skill" / "scripts" / "load-coverage-inputs.py"
GOTCHAS_PLACEHOLDER = "|gotchas: {at most 3 pitfalls, separated by `; `}"
MIGRATION = "`## Migration & Deprecation Warnings`"


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _slice(text: str, start: str, end: str | None) -> str:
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


def _compile_gotchas() -> str:
    return _slice(_slice(_read(COMPILE), "### 3. Build context-snippet.md Content", "### 4."), "- **gotchas**:",
                  "\n")


# --------------------------------------------------------------------------
# One T2 rule
# --------------------------------------------------------------------------

def test_every_snippet_rule_states_the_same_t2_rule():
    """The four places that state what T2 content a snippet holds agree: no T2 annotation, and T2-future
    content through the Migration & Deprecation Warnings section only."""
    sections = _slice(_read(SECTIONS), "### Format rules", "## metadata.json Structure")
    generate = _read(GENERATE)
    rules = _slice(_read(RULES), "### 3a. Gotchas (Both Skill Types)", "### 3b.")
    places = {"skill-sections.md": sections, "compile.md §3": _compile_gotchas(), "generate-snippet.md": generate,
              "snippet-content-rules.md §3a": rules}
    for name, text in places.items():
        assert "T1-now" not in text, name
        assert MIGRATION in text, name
        assert re.search(r"(no|never carries a) T2 (annotation|label)", text), name
    assert "- **No T2 annotations:** the snippet carries no T2 annotation, confidence label or citation." in sections
    assert "Derived from T2-future annotations" not in _compile_gotchas()
    assert "T1-now only, no T2 annotations" not in generate


def test_no_gotcha_source_reads_the_evidence_report():
    """The evidence-report template records only `t2_future_count`, so no gotchas rule sends anyone to a
    T2-future section of it, and export binds no evidence report."""
    evidence = _slice(_read(SECTIONS), "## evidence-report.md Structure", "**Frontmatter")
    assert "t2_future_count: {N}" in evidence and "## T2" not in evidence
    update = SKILLS / "skf-update-skill" / "references"
    for path in (RULES, GENERATE, LOAD, update / "merge.md", update / "detect-changes.md", update / "write.md"):
        text = _read(path)
        for gone in ("T2-future section", "T2-future annotation of `{forge_version}/evidence-report.md`",
                     "{forge_evidence_report}", "a T2-future annotation in the evidence report"):
            assert gone not in text, (path.name, gone)


# --------------------------------------------------------------------------
# One gotchas format
# --------------------------------------------------------------------------

@pytest.mark.parametrize("path, placeholder", [
    *(pytest.param(path, GOTCHAS_PLACEHOLDER, id=path.name)
      for path in (SECTIONS, QUICK_TEMPLATE, SNIPPET_FORMAT, COMPONENT_LIBRARY)),
    # The stack template keeps its generate step's count, one or two, inside the cap (round 2 of the review).
    pytest.param(STACK_TEMPLATE, "|gotchas: {1-2 most critical integration pitfalls, separated by `; `}",
                 id=STACK_TEMPLATE.name),
])
def test_every_snippet_template_caps_the_gotchas_line(path, placeholder):
    """A creator line of more than 3 pitfalls is what a first export had to read whole and drop, and a line with
    no `; ` between its pitfalls is one `gotchas prior` reads as a single pitfall."""
    lines = [line for line in _read(path).splitlines() if line.startswith("|gotchas:")]
    assert lines and set(lines) == {placeholder}, lines
    assert "2-3 most critical pitfalls" not in _read(path)
    if path == STACK_TEMPLATE:
        step = _read(SKILLS / "skf-create-stack-skill" / "references" / "generate-output.md")
        assert "the one or two most critical integration pitfalls on one line separated by `; `" in step


def test_compile_drafts_at_most_the_slots_the_helper_keeps():
    rms = _load(REBUILD, "skf_rms_snippet_rules_dogfood")
    gotchas = _compile_gotchas()
    assert f"at most {rms.GOTCHA_SLOTS} of the most critical pitfalls, separated by `{rms.GOTCHA_SEPARATOR}`" \
        in gotchas
    assert "the Quick Start's awaited calls as one pitfall" in gotchas
    sections = _slice(_read(SECTIONS), "### Format rules", "## metadata.json Structure")
    assert "- **gotchas line:** at most 3 of the most critical pitfalls or breaking changes, separated by `; `" \
        in sections


# --------------------------------------------------------------------------
# The api ranking keeps a name the provenance map holds
# --------------------------------------------------------------------------

TAKE = ("Take each name once, only when metadata.json `exports` lists it or the provenance map at "
        "`{forge_provenance_map}` holds an entry of that name")


def _rank(prior_api: list[str], rows: list[str], exports: list[str], mapped: set[str], limit: int) -> list[str]:
    """§3b item 2 for a library skill: the prior names, the rows, then `exports`, each once, kept when `exports`
    lists it or the provenance map holds it (no name here is deprecated)."""
    kept: list[str] = []
    for name in prior_api + rows + exports:
        if name not in kept and (name in exports or name in mapped):
            kept.append(name)
    return kept[:limit]


def test_a_specific_modules_skill_keeps_its_prior_api_line():
    """The dogfood's `specific-modules` skill: 2 entry-point names in metadata.json `exports`, its 10 prior
    `|api:` names and its Key API Summary rows in the provenance map. The ranking used to keep only the 2."""
    rank = _slice(_slice(_read(RULES), "### 3b. Single Skills", "### 3c."), "2. **Rank the api names**", "\n")
    assert TAKE in rank
    prior = [f"cmd{i}" for i in range(10)]
    exports = ["main", "run"]
    mapped = set(prior) | {"helper"}
    assert _rank(prior, ["helper"], exports, mapped, 10) == prior
    assert _rank(prior, ["helper"], exports, set(), 10) == exports, "the old filter: exports alone"


# --------------------------------------------------------------------------
# Export's test-report note on a null score
# --------------------------------------------------------------------------

def test_a_null_score_leaves_its_clause_out():
    """A test report whose `score: ''` the finder reads as null printed `(score: n/a%)`; each message now drops
    its score clause, as §5's Test column does."""
    four_b = _slice(_read(LOAD), "### 4b. Check Test Report (Quality Gate)", "### 5.")
    assert "reads `n/a`" not in four_b
    assert ("leaving out each `({score}%)` and `(score: {score}%)` clause below when its `score` is null") in four_b
    messages = [line for line in four_b.splitlines() if "{score}" in line and line.lstrip().startswith("- `")]
    assert len(messages) == 4
    for line in messages:
        assert "({score}%)" in line or "(score: {score}%)" in line, line
    test_cell = _slice(_read(LOAD), "- **Test:** §4b's verdict", "\n")
    assert "`{testResult}` alone when its score is null" in test_cell


def test_a_not_found_note_names_the_reports_the_helper_skipped(tmp_path):
    """13.1.0 review: a report with no verdict in its frontmatter is skipped as unfinished, and the helper says
    `not-found`; the note now names the skipped file, so an operator who expected a finished report can open it."""
    four_b = _slice(_read(LOAD), "### 4b. Check Test Report (Quality Gate)", "### 5.")
    not_found = _slice(four_b, '- `status: "not-found"`', "\n")
    assert ("When its `skipped[]` is not empty, add to that note \"Skipped as unfinished: {the file name of each "
            "`skipped[]` entry's `path`}. Open one to check it when you expected a finished report.\"") in not_found
    version = tmp_path / "forge-data" / "demo" / "1.0.0"
    version.mkdir(parents=True)
    (version / "test-report-demo-20261213T010101Z-1-aaaa.md").write_text("# no frontmatter\n", encoding="utf-8")
    helper = SKILLS / "bmod-skf" / "scripts" / "skf-find-test-report.py"
    proc = subprocess.run([sys.executable, str(helper), "find", "--forge-data-folder", str(tmp_path / "forge-data"),
                           "--skill-name", "demo", "--version", "1.0.0"],
                          capture_output=True, text=True, encoding="utf-8", timeout=60)
    found = json.loads(proc.stdout)
    assert found["status"] == "not-found"
    assert [Path(entry["path"]).name for entry in found["skipped"]] == ["test-report-demo-20261213T010101Z-1-aaaa.md"]


# --------------------------------------------------------------------------
# The Key API Summary header the floor reads
# --------------------------------------------------------------------------

def test_the_key_api_summary_header_is_one_the_floor_reads():
    """The dogfood's skills headed the table `| Name | Purpose | ...|`, a header the floor reads as no export
    table, so their floor came out empty. The assembly rules now give the literal header, and its first cell
    (and the mixed table's `Export`) is one `_floor_table_header` accepts; `Name` stays out on purpose. The header
    has a Kind column (13.1.0 review), the one the floor needs to check a Key parameters form (#997)."""
    section_4 = _slice(_read(ASSEMBLY), "**Section 4 \u2014 Key API Summary", "**Section 4b")
    [header] = re.findall(r"`(\| [^`]+ \|)`", section_4)
    cells = [cell.strip() for cell in header.strip("|").split("|")]
    assert (cells, header) == (["Function", "Kind", "Purpose", "Key parameters"],
                               "| Function | Kind | Purpose | Key parameters |")
    assert "(`Export` in place of `Function` when the table mixes functions with other kinds)" in section_4
    assert "Each row's Kind cell names its kind in Test Skill's words, read from the provenance map's `export_type`" \
        in section_4
    coverage = _load(COVERAGE, "skf_load_coverage_inputs_dogfood")
    assert coverage._floor_table_header(cells[0]) and coverage._floor_table_header("Export")
    assert not coverage._floor_table_header("Name"), "props and config tables head their first column Name"
    row_4 = _slice(_read(SECTIONS), "| 4  | **Key API Summary**", "\n")
    assert "(Function, Kind, Purpose, Key parameters)" in row_4


FLOOR_SKILL_MD = """---
name: demo
description: Demo skill.
---

# demo

## Key API Summary

{header}
{rule}
{row}
"""


def test_the_kind_cell_uses_the_words_the_floor_reads_as_callable():
    """Round 2 of the review: a Kind cell that copied `export_type` as `async_function` or `dataclass` would name
    no callable to the floor, so the row's Key parameters form went unchecked. The rule maps each such kind to the
    floor's word, as its PROVENANCE_KINDS does, and every word it gives a callable kind is one the floor reads."""
    section_4 = _slice(_read(ASSEMBLY), "**Section 4 \u2014 Key API Summary", "**Section 4b")
    bullet = _slice(section_4, "- Each row's Kind cell", "\n")
    found = re.search(r"`function` for (.+?), `class` for (.+?), and the map's own word for any other kind", bullet)
    assert found, bullet
    listed = {word: set(re.findall(r"`([a-z_]+)`", group)) for word, group in zip(("function", "class"),
                                                                                    found.groups())}
    coverage = _load(COVERAGE, "skf_load_coverage_inputs_kind_words")
    for word, kinds in listed.items():
        assert kinds == {kind for kind, read in coverage.PROVENANCE_KINDS.items() if read == word}, word
        assert coverage.FLOOR_CALLABLE_KIND_RE.search(word), word
    for raw in ("async_function", "staticmethod", "classmethod", "decorator", "dataclass", "namedtuple", "typeddict"):
        assert not coverage.FLOOR_CALLABLE_KIND_RE.search(raw), f"{raw} copied as is names no callable"


@pytest.mark.parametrize("kind_column, kind, signature", [
    pytest.param(True, "function", {"params": "url, timeout=5", "signature_form": "partial"},
                 id="with-the-kind-column"),
    pytest.param(True, "async_function", None, id="an-export-type-copied-as-is"),
    pytest.param(False, "function", None, id="without-a-kind-column"),
])
def test_the_floor_checks_a_key_parameters_form_only_under_a_kind_column(tmp_path, kind_column, kind, signature):
    """Test Skill's floor, run on a table headed as the rules say: with the Kind column and the word `function` it
    pins the row's `connect(url, timeout=5)` as the export's partial signature; a Kind cell that copies
    `async_function` and the three-column header the rules gave before pin no form."""
    columns = ["Function", "Kind", "Purpose", "Key parameters"] if kind_column else \
        ["Function", "Purpose", "Key parameters"]
    values = {"Function": "`connect`", "Kind": kind, "Purpose": "Opens a client [AST:src/a.py:L3]",
              "Key parameters": "`connect(url, timeout=5)`"}
    (tmp_path / "SKILL.md").write_text(FLOOR_SKILL_MD.format(
        header="| " + " | ".join(columns) + " |", rule="|" + "---|" * len(columns),
        row="| " + " | ".join(values[column] for column in columns) + " |"), encoding="utf-8")
    proc = subprocess.run([sys.executable, str(COVERAGE), "floor", "--skill-dir", str(tmp_path)],
                          capture_output=True, text=True, encoding="utf-8", timeout=120)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    [entry] = json.loads(proc.stdout)["names"]
    assert entry["name"] == "connect"
    [origin] = entry["origins"]
    got = origin.get("signature")
    assert (None if got is None else {key: got[key] for key in signature or got}) == signature
