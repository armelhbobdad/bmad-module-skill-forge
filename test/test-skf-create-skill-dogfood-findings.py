#!/usr/bin/env python3
"""Create Skill findings from SKF's own 13.0.0 dogfood run, pinned in the step prose.

- ccc-discover.md §3 builds the discovery query from the brief's `scope` object
  (`scope.type` and the `scope.include` patterns), never from the object itself,
  and its worked example renders as the rule says.
- step-doc-sources.md §2 skips a local folder and a repository on another host,
  and detects the docs of every other source at the ref step 3 resolved, as §3
  records the README at it.
- validate.md §7a records the entries whose source line the verifier did not
  check (`summary.line_check_skipped`), so a skipped check is never silent.
- generate-artifacts.md §2 says extraction-rules.yaml lists the find_code
  patterns of the exports step 3 added at T1 (`supplementary_patterns`).
- enrich.md gives the supplemental `vec` search a 60-second limit, stops it
  for the rest of the run after the first timeout, and records the
  degradation in the inventory, whose documented call the helper accepts.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parent.parent
CS = REPO / "skills" / "skf-create-skill"
REFS = CS / "references"
BRIEF_SCHEMA = REPO / "skills" / "bmod-skf" / "scripts" / "schemas" / "skill-brief.v1.json"

GLOB_CHARS = set("*?[{")


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _slice(text: str, start: str, end: str) -> str:
    head = text.index(start)
    return text[head:text.index(end, head + len(start))]


def _scope_words(scope: dict) -> str:
    """ccc-discover.md §3's `{scope_words}`, as its Where list defines it."""
    terms: list[str] = []
    for pattern in scope["include"]:
        parts = [part for part in pattern.split("/") if part]
        plain = [i for i, part in enumerate(parts) if not GLOB_CHARS & set(part)]
        if not plain:
            continue
        term = parts[plain[-1]].lstrip(".")
        if plain[-1] == len(parts) - 1:  # it ends the pattern: a file name, so its extension goes
            term = term.split(".", 1)[0]
        if term and term not in terms:
            terms.append(term)
    return " ".join([scope["type"].replace("-", " "), *terms])


def test_the_discovery_query_reads_the_scope_object():
    section = _slice(_read(REFS / "ccc-discover.md"), "### 3. Construct Semantic Query", "### 4.")
    assert "{brief.scope}" not in section
    assert "trim `brief.scope`" not in section
    assert '**Primary query:** `"{brief.name} {scope_words}"`' in section
    assert "`{scope_words}` is `scope.type` with its hyphens as spaces" in section
    assert "one term for each `scope.include` pattern, in brief order, each term once" in section
    assert "drop include terms from the end until the query fits" in section
    assert ("when the name and the scope type words alone are longer than 80 characters, drop the scope type "
            "words too. Never cut the name or a word.") in section
    # The fallback reads the include terms: the scope type words alone are 10 characters or more.
    assert "If the include terms total under 10 characters (no term counts as 0), append words" in section
    enum = json.loads(_read(BRIEF_SCHEMA))["properties"]["scope"]["properties"]["type"]["enum"]
    assert min(len(t.replace("-", " ")) for t in enum if t != "docs-only") >= 10
    # The schema the rule reads: scope is an object whose type is an enum and include a list.
    scope = json.loads(_read(BRIEF_SCHEMA))["properties"]["scope"]
    assert scope["type"] == "object"
    assert {"type", "include"} <= set(scope["required"])
    assert "full-library" in scope["properties"]["type"]["enum"]


def test_the_worked_example_renders_as_the_rule_says():
    section = _slice(_read(REFS / "ccc-discover.md"), "### 3. Construct Semantic Query", "### 4.")
    match = re.search(r"a brief with `name: (\S+)`, `scope\.type: (\S+)` and `scope\.include: (\[.*?\])` "
                      r'gives the query `"(.*?)"`', section)
    assert match, section
    name, scope_type, include, query = match.groups()
    rendered = f"{name} {_scope_words({'type': scope_type, 'include': yaml.safe_load(include)})}"
    assert rendered == query == "tinylib specific modules core plugins"
    assert len(query) <= 80
    # A pattern made only of globs adds no term; a file pattern adds its folder's name.
    assert _scope_words({"type": "public-api", "include": ["**/*.py", "pkg/server/*.py"]}) == "public api server"


def test_every_example_segment_in_the_rule_renders_as_it_says():
    """The rule's own examples, dot-named folders and file names included."""
    section = _slice(_read(REFS / "ccc-discover.md"), "### 3. Construct Semantic Query", "### 4.")
    examples = re.findall(r"`([^`\s]+)` gives `([^`\s]+)`", section)
    assert len(examples) == 5, examples
    for pattern, term in examples:
        assert _scope_words({"type": "full-library", "include": [pattern]}) == f"full library {term}", pattern
    assert _scope_words({"type": "full-library", "include": ["./**", "**/*.py"]}) == "full library"


def test_doc_detection_reads_the_docs_folder_at_the_resolved_ref():
    text = _read(REFS / "step-doc-sources.md")
    detect = _slice(text, "### 2. Run Doc Detection", "### 2a.")
    record = _slice(text, "### 3. Record the Doc Sources", "### 4.")
    assert '  --ref=\'{source_ref}\' \\\n' in detect
    assert '--ref=\'{source_ref}\'' in record
    assert ("`--ref` is the ref step 3 resolved, as §3 passes it to `record-sources`: the helper reads the README "
            "and the `docs/` folder at that ref") in detect
    assert "`HEAD` and `local` read the default branch." in detect
    # A ref the API cannot resolve reads the default branch, and the step says so.
    assert ("- **A `REF_FALLBACK` line on stderr** (with exit 0 or 1): the GitHub API could not resolve "
            "`{source_ref}`") in detect
    assert ('add evidence note: `"Doc sources: README and docs/ read on the default branch, the GitHub API '
            'could not resolve ref {source_ref}"`') in detect
    helper = _read(REPO / "skills" / "bmod-skf" / "scripts" / "skf-detect-docs.py")
    assert '"code": "REF_FALLBACK"' in helper


def test_only_a_local_folder_or_another_host_skips_doc_detection():
    """The detector reads only a github.com repository URL and exits 2 (INVALID_URL) on anything else, so every run on
    a local folder used to carry a "detection partial" warning. A github.com repository in another form keeps that
    warning, since its docs were not detected: the skip would call it no github.com repository."""
    text = _read(REFS / "step-doc-sources.md")
    detect = _slice(text, "### 2. Run Doc Detection", "### 2a.")
    [skip] = [part for part in detect.split("\n\n") if part.startswith("**If `{source_repo}` is a local folder")]
    condition = skip.split("\n")[0]
    # Step 3 reads these two forms as a repository unless the project holds a folder of that name.
    assert ("(`owner/repo` and `github.com/owner/repo` name one only when `{source_ref}` is `local`: "
            "step 3 found a folder of that name) or") in condition
    assert "or a repository on another host than `github.com` or `www.github.com` (`https://gitlab.com/owner/repo`, " in condition
    assert "Run no detection" in skip and "continue at §3" in skip
    # The note is no warning: the Rules record only the notes that say detection went wrong.
    assert '`"Doc sources: detection skipped, {source_repo} is not a github.com repository"`' in skip
    rules = _slice(text, "## Rules", "## MANDATORY SEQUENCE")
    assert "Doc sources: detection skipped" not in rules and "`Doc sources: detection partial`" in rules
    # Every other source runs the detector, whose exit 2 the result envelope carries as a warning.
    other = _slice(detect, "**For every other `{source_repo}`, a github.com repository in whatever form the brief gives it:**",
                   "**Handle exit codes:**")
    assert detect.index(skip) < detect.index(other) and '{detectDocsHelper} \\\n  --brief "{brief_path}"' in other
    form = ("`https://github.com/<owner>/<repo>`", "`http://` or a `www.` host too, optionally ending in `.git` or `/`)")
    assert f"The helper reads {form[0]} ({form[1]} and exits 2" in other
    brief = _read(REPO / "skills" / "skf-brief-skill" / "references" / "step-auto-brief.md")
    assert f"of the form skf-detect-docs.py reads ({form[0]}, {form[1]}" in brief
    assert "exits 2 on another form (`owner/repo`, `github.com/owner/repo`, an SSH URL, a URL below the repository's root)" in other
    assert "Do not turn `owner/repo` into a URL here: a folder such as `packages/lib` has the same shape." in other
    # What the two branches say of the helper: it reads none of these forms.
    helper = REPO / "skills" / "bmod-skf" / "scripts" / "skf-detect-docs.py"
    for source in ("https://gitlab.com/owner/repo", "owner/repo", "github.com/owner/repo", "git@github.com:owner/repo.git"):
        run = subprocess.run([sys.executable, str(helper), "--repo-url", source], capture_output=True, text=True,
                             encoding="utf-8", timeout=60)
        assert run.returncode == 2 and json.loads(run.stderr)["code"] == "INVALID_URL", (source, run.stderr)
    # §3 records the README of a local source without any detected entry.
    record = _slice(text, "### 3. Record the Doc Sources", "### 4.")
    assert "or adds the README entry `readme-entry` builds" in record and "(a `file://` URL for a local source)" in record


LINES_NOT_CHECKED = ("source lines not checked for {N} entries: no definition-line rule for their file or export type, "
                     "a base class out of reach, or an attribute only set on self")


@pytest.mark.parametrize("step, says", [
    (("skf-update-skill", "references", "verify-publish.md"),
     f"`{LINES_NOT_CHECKED}` when `summary.line_check_skipped` ({{N}}) is above 0"),
    (("skf-create-stack-skill", "references", "generate-output.md"),
     "When its `summary.line_check_skipped` ({N}) is above 0, record one more (`severity: \"info\"`, "
     f"`code: \"provenance-lines-skipped\"`, `message`: `{LINES_NOT_CHECKED}`)."),
], ids=["update", "stack"])
def test_update_skill_and_a_stack_name_the_lines_not_checked_too(step, says):
    """A count of 0 stale lines said nothing about the entries whose line was never checked, and neither step said so."""
    assert says in _read(REPO.joinpath("skills", *step))


def test_the_provenance_record_names_the_entries_whose_line_was_not_checked():
    section = _slice(_read(REFS / "validate.md"), "### 7a.", "### 8.")
    record = _slice(section, "Record the result on the evidence report's `Provenance lines` line", "\n")
    assert (f"`{LINES_NOT_CHECKED}` when `summary.line_check_skipped` ({{N}}) is above 0") in record
    assert ("and a member recorded at the line of its class that the class does not declare, when the helper cannot read a "
            "class it inherits from, such as an installed package's, or a Python method only sets it on `self`)") in record
    # The verifier reports the count the record reads.
    verifier = _read(REPO / "skills" / "bmod-skf" / "scripts" / "skf-verify-provenance-completeness.py")
    assert '"line_check_skipped": line_check_skipped,' in verifier
    # The evidence-report template §8 fills has the slot, after the no-tree one.
    sections = _read(REPO / "skills" / "bmod-skf" / "scripts" / "shared" / "references" / "skill-sections.md")
    template = next(line for line in sections.splitlines() if line.startswith("- Provenance lines: {pass"))
    assert ("{; source lines not checked: no local source tree}{; " + LINES_NOT_CHECKED + "}") in template


def test_extraction_rules_name_the_supplementary_patterns():
    section = _slice(_read(REFS / "generate-artifacts.md"), "### 2. Generate extraction-rules.yaml", "### 3.")
    assert ("and `supplementary_patterns`: each `find_code` pattern, with its node kind, that an export step 3 "
            "added at T1 records as its `ast_recipe`") in section


def test_the_supplemental_vec_search_has_a_time_limit(tmp_path):
    section = _slice(_read(REFS / "enrich.md"), "**Supplemental search", "**Tool resolution for qmd_bridge:**")
    assert "**Time limit for search #4:** give each one 60 seconds." in section
    assert "`timeout 60 qmd vsearch ...` where the shell has `timeout`, else your shell tool's time limit" in section
    assert "exit code 124, or a call your shell tool stopped at that limit, means it timed out." in section
    assert ("An MCP `query` call cannot be stopped, so time it instead: run `date +%s` just before the call and "
            "again once it answers, and count it as timed out when the two differ by more than 60.") in section
    assert ("After the first timeout, skip search #4 for every function left in this run and keep the BM25 "
            "results") in section
    # The documented call records the degradation, and the helper takes it as written.
    block = re.search(r"```bash\n(uv run \{extractionInventoryHelper\} add .*?)\n```", section, re.S).group(1)
    head, _, rest = block.partition(" <<'SKF_WARN'\n")
    payload = rest.split("\nSKF_WARN")[0]
    assert json.loads(payload) == ["QMD semantic search timed out after 60 seconds: step 4 skipped it for the "
                                   "remaining functions and kept the BM25 results"]
    helper = REPO / "skills" / "bmod-skf" / "scripts" / "skf-extraction-inventory.py"
    inventory = tmp_path / "demo.inventory.json"
    init = subprocess.run([sys.executable, str(helper), "init", "--inventory", str(inventory), "--skill", "demo",
                           "--mode", "source", "--tier", "Deep"], capture_output=True, text=True, check=False)
    assert init.returncode == 0, init.stderr
    assert head == 'uv run {extractionInventoryHelper} add --inventory "{extraction_inventory}" --field warnings'
    added = subprocess.run([sys.executable, str(helper), "add", "--inventory", str(inventory), "--field", "warnings"],
                           input=payload, capture_output=True, text=True, check=False)
    assert added.returncode == 0, added.stderr
    assert json.loads(inventory.read_text(encoding="utf-8"))["warnings"] == json.loads(payload)
