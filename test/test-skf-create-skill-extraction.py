#!/usr/bin/env python3
"""Prose pins: create-skill extracts through the recipe runner and repairs
provenance through the verifier (#584, and the #556 pre-release fix for the
AST extraction protocol, create-skill part).

extract.md §4 held its own copy of the AST decision tree, and the copy had
drifted from the protocol in extraction-patterns.md: it sent a small scope
to `find_code` with text output, prescribed `ast-grep run -p`, keyed the
tree on step 1's file count and had no `.vue` branch. §4b read the entry
points and diffed the sets by eye, and compile §4 counted the public API by
hand. validate §7a had the model rewrite citation prefixes and move source
lines itself, and compile §4 and validate §7 each carried the relabel rule.
These tests keep the steps on the scripts:

- extract §4 runs the tier Strategy and the AST Extraction Protocol, whose
  recipe runner is `skf-extract-public-api.py --mode full`, with a call the
  runner's parser accepts, after a `mkdir -p` of the folder its JSON goes
  to (the runner creates none, and the staging folder comes at step 5) and
  an `rm -f` of the JSON an earlier run left there; it holds no copy of the
  decision tree and keeps only the AST-unavailable warning, the per-file
  fallback, the co-import count and the re-export tracing pointer;
- §4 counts co-imports with skf-scan-manifests.py piped into
  skf-count-imports.py, never an ast-grep rule or a hand count, and §5's
  `co_imports` takes the counts file's dependencies above the threshold;
  step 3d's Step 4 sorts, links and counts with skf-detect-registry.py
  `components`, and §5 sends its by-eye exports and its payload from the
  files step 3d wrote (#1146);
- a call that leaves no JSON, and a brief whose language no recipe reads,
  go where the protocol's When the Runner Cannot Run sends them: the
  recipes by hand, or source reading;
- §2 has the runner build the filtered file list where a step reads it, and
  §4b and §5 read the runner's entry-point diff, aggregates and truncation
  flag, and compile §4 its counts and arms, never a hand count, and its
  condition 2 passes a tier A count over a curated `scope.include`;
- step 3d's component-library runner writes to the same {extraction_json},
  which §2a binds and removes for every brief, outside the scratch folder
  step 3d removes, so §5's `init` seeds a component library's inventory and
  extraction rules from it too, and step 3d acts on its `status`, never its
  exit code (step 5b determinism-1);
- the protocol runs the runner where a step gives its command, so a step
  that gives none (audit-skill's re-index) still runs the recipes; a CCC
  ranking orders only the files read one at a time, which every file that
  describes it says;
- validate §7a removes the JSON an earlier run left, runs `verify -o` and
  then `fix` on that JSON, and triages every `why` the fix can leave;
- the relabel rule is written once, in relabel-rule.md, which only a label
  violation loads (extraction-patterns.md keeps a one-line Relabel Rule
  section naming it, so every pointer at the rule still resolves), and its
  node kind lookup is a `kind-at` call that fits the verifier, given a
  patterns path that resolves from {project-root} in every step that binds it.

The documented verify and fix calls repair a staged skill. The documented
runner call that fails on its input leaves no JSON, so a stale one is never
read. With the pinned ast-grep on PATH, the documented runner call extracts
a small tree (a top-level `test_x.py` falls to `**/test_*`), reads no file
of a `language: java` brief, every runner field the prose reads is in its
JSON, a public name past the head cap comes back as an extraction gap, the
documented step 3d call's JSON seeds a component library's inventory and
extraction rules, a tier A list over the whole package or tree counts what
`scope.include` counts, under the basis `tier_a_include`, with no warning,
and the relabel rule's `kind-at` call finds the recipe's kind. The
documented co-import call counts a small npm tree on module boundaries,
and the documented step 3d sort links each Props contract of the runner's
JSON and its payload reaches the inventory through §5's `set`.

Every slicer asserts its markers, so a renamed heading fails instead of
passing vacuously.
"""

from __future__ import annotations

import fnmatch
import importlib.util
import json
import re
import shlex
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC = REPO_ROOT / "skills"
REFS = SRC / "skf-create-skill" / "references"
SHARED_REFS = SRC / "bmod-skf" / "scripts" / "shared" / "references"  # the files several skills read
EXTRACT = REFS / "extract.md"
COMPONENT = REFS / "component-extraction.md"
COMPILE = REFS / "compile.md"
VALIDATE = REFS / "validate.md"
PATTERNS = SHARED_REFS / "extraction-patterns.md"
RELABEL = SHARED_REFS / "relabel-rule.md"
KNOWLEDGE = SRC / "bmod-skf" / "scripts" / "knowledge"
SCRIPTS = SRC / "bmod-skf" / "scripts"
RUNNER = SCRIPTS / "skf-extract-public-api.py"
VERIFIER = SCRIPTS / "skf-verify-provenance-completeness.py"
INVENTORY = SCRIPTS / "skf-extraction-inventory.py"

# every step that binds the patterns file binds it to a path that resolves
# from {project-root}, where `kind-at` reads it, as update-skill's write.md does
MODULE_ROOT = "{project-root}/_bmad/skf/scripts/"  # where SCRIPTS installs
PATTERNS_PATH = MODULE_ROOT + "shared/references/extraction-patterns.md"
RUNNER_PATH = MODULE_ROOT + "skf-extract-public-api.py"
VERIFIER_PATH = MODULE_ROOT + "skf-verify-provenance-completeness.py"


def _in_checkout(installed: str) -> Path:
    """The file of this checkout that a module-root path installs from."""
    assert installed.startswith(MODULE_ROOT), installed
    return SCRIPTS / installed.removeprefix(MODULE_ROOT)
STAGE = "{project-root}/_bmad-output/.skf-stage/"
RUNNER_CALL = "uv run {extractPublicApiHelper} --mode full"
# the runner writes -o into a folder it does not create, and at step 3 the
# staging folder (step 5) does not exist yet
MKDIR_CALL = 'mkdir -p "{project-root}/_bmad-output/.skf-stage"'
# each JSON sits at one path per skill name, so a run first removes the one an
# earlier run left: a JSON there after the call is then this call's
RM_EXTRACTION = 'rm -f "{extraction_json}"'
RM_VERIFY = 'rm -f "{verify_json}"'
VERIFY_CALL = "uv run {verifyProvenanceCompletenessHelper} verify"
FIX_CALL = "uv run {verifyProvenanceCompletenessHelper} fix"
KIND_AT_CALL = "uv run {verifyProvenanceCompletenessHelper} kind-at"
CO_IMPORT_CALL = ('uv run {scanManifestsHelper} scan "{source_root}" | uv run {countImportsHelper} count '
                  '"{source_root}" --deps - --threshold 2 --brief "{brief_path}" > "{co_imports_json}"')
COMPONENTS_CALL = "uv run {detectRegistryHelper} components"
SCAN_MANIFESTS = SCRIPTS / "skf-scan-manifests.py"
COUNT_IMPORTS = SCRIPTS / "skf-count-imports.py"
DETECT_REGISTRY = SCRIPTS / "skf-detect-registry.py"
FENCE_RE = re.compile(r"^[ \t]*```bash\n(.*?)^[ \t]*```", re.M | re.S)
PLACEHOLDER_RE = re.compile(r"\{[A-Za-z][\w-]*\}|<[a-z][\w-]*>")
TOKEN_RE = re.compile(r"`([a-z_]+(?:\[\])?(?:\.[a-z_0-9]+(?:\[\])?)*)`")
# The relabel rule's own sentences: each is written once, in relabel-rule.md.
RELABEL_RULE = (
    "follow its `extraction_method`, never the reverse",
    "so `direct-read` becomes `source-read`",
    "T1 needs evidence that an ast-grep rule matched",
)
# What a CCC ranking was said to do before the runner: none of it holds now.
CCC_CLAIMS = (
    "pre-rank the file extraction queue",
    "pre-ranks the file extraction queue",
    "extraction will prioritize these first",
    "most relevant files first",
    "pre-ranks files before AST extraction",
    "improved extraction coverage",
    "pre-ranked extraction",
    "narrows the file set before ast-grep runs",
    "changes nothing it extracts",
)
RESOLVE_VERIFIER = ("resolving `{verifyProvenanceCompletenessHelper}` (SKF's `skf-verify-provenance-completeness.py` "
                    "helper under the module root) for its `kind-at` lookup")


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


def _frontmatter(text: str) -> dict:
    assert text.startswith("---\n"), "no frontmatter"
    return yaml.safe_load(text[4:text.index("\n---\n", 4)])


def _section(path: Path, number: str) -> str:
    """A `### <number>. ` section of a step file, up to the next `### ` heading."""
    text = _read(path)
    start = f"\n### {number}. "
    assert text.count(start) == 1, f"{path.name}: no single section {number}"
    i = text.index(start) + 1
    j = text.find("\n### ", i)
    return text[i:j if j != -1 else len(text)]


def _commands(text: str) -> list[list[str]]:
    """The commands of each fenced bash block in `text`, each with its
    backslash continuations joined."""
    blocks = []
    for block in FENCE_RE.findall(text):
        commands, current = [], []
        for line in (line.strip() for line in block.strip().splitlines()):
            current.append(line[:-1].strip() if line.endswith("\\") else line)
            if not line.endswith("\\"):
                commands.append(" ".join(current))
                current = []
        assert not current, f"a fenced command ends in a backslash: {current}"
        blocks.append(commands)
    return blocks


def _call(text: str, prefix: str) -> str:
    """The one fenced bash command in `text` that starts with `prefix`."""
    calls = [command for block in _commands(text) for command in block if command.startswith(prefix)]
    assert len(calls) == 1, f"expected one fenced call starting {prefix!r}, found {len(calls)}"
    return calls[0]


def _block(text: str, prefix: str) -> list[str]:
    """The one fenced bash block in `text` holding a command that starts with `prefix`."""
    blocks = [block for block in _commands(text) if any(c.startswith(prefix) for c in block)]
    assert len(blocks) == 1, f"expected one fenced block with {prefix!r}, found {len(blocks)}"
    return blocks[0]


def _binding(text: str, name: str) -> str:
    """What the prose binds `{name}` to: `{name}` ← `<value>`."""
    found = re.findall(r"`\{" + re.escape(name) + r"\}` ← `([^`]+)`", text)
    assert len(found) == 1, f"expected one binding of {{{name}}}, found {found}"
    return found[0]


def _extraction_json() -> str:
    """The runner JSON's path, which §2a's start clean binds for §4 and step 3d."""
    return _binding(_section(EXTRACT, "2a"), "extraction_json")


def _fill(command: str, values: dict[str, str]) -> list[str]:
    """The shell words of `command` with each placeholder replaced."""
    names = {m.group(0) for m in PLACEHOLDER_RE.finditer(command)}
    missing = sorted(n for n in names if n[1:-1] not in values)
    assert not missing, f"no value for {missing} in {command!r}"
    for name in names:
        command = command.replace(name, values[name[1:-1]])
    return shlex.split(command)


def _rm(command: str, values: dict[str, str]) -> None:
    """Carry out a documented `rm -f <file>` the way the shell would."""
    words = _fill(command, values)
    assert words[:2] == ["rm", "-f"] and len(words) == 3, words
    Path(words[2]).unlink(missing_ok=True)


def _module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


RUNNER_MOD = _module("skf_create_extraction_runner", RUNNER)
VERIFIER_MOD = _module("skf_create_extraction_verifier", VERIFIER)


def _parses(parser, words: list[str]) -> None:
    """The words after `uv run <script>` parse with the script's own parser."""
    assert words[:2] == ["uv", "run"], words
    parser.parse_args(words[3:])


def _run(words: list[str], script: Path, cwd: Path) -> subprocess.CompletedProcess:
    """Run a documented `uv run <script> ...` call with this interpreter."""
    return subprocess.run([sys.executable, str(script), *words[3:]], capture_output=True, text=True,
                          encoding="utf-8", cwd=cwd, check=False)


def _cannot_run() -> str:
    """The protocol's When the Runner Cannot Run section."""
    return _slice(_read(PATTERNS), "### When the Runner Cannot Run", "### Known ast-grep Limitations")


# --------------------------------------------------------------------------
# extract §4: the tier Strategy, the protocol and the runner, no tree copy
# --------------------------------------------------------------------------


def test_extract_binds_the_runner() -> None:
    text = _read(EXTRACT)
    frontmatter = _frontmatter(text)
    assert frontmatter["extractPublicApiHelper"] == RUNNER_PATH
    assert _in_checkout(RUNNER_PATH).is_file()
    # one module-root path, and no checkout fallback anywhere
    assert "{project-root}/skills/bmod-skf/scripts/" not in text and "{project-root}/src/" not in text
    # step 3 binds the patterns file as steps 5 and 6 do, so no step-relative path carries over
    assert "extractionPatternsData" not in frontmatter
    assert frontmatter["extractionPatternsDataHelper"] == PATTERNS_PATH
    assert ("Resolve `{extractionPatternsData}` ← `{extractionPatternsDataHelper}` (the module root's "
            f"`shared/references/extraction-patterns.md`) and load it up to its `{CUT}` heading") in (
        _section(EXTRACT, "1"))


def test_section_4_runs_the_protocol_through_the_runner() -> None:
    four = _section(EXTRACT, "4")
    opening = four.split("\n\n")[1]
    for phrase in ("Run the Strategy for the current tier from `{extractionPatternsData}`",
                   "the **AST Extraction Protocol** there, whose recipe runner reads `{source_root}` itself",
                   "A branch that extracts without the runner (source reading, or the protocol's fallback) "
                   "reads the §2 filtered file list: build it first, from `{source_root}`, when §2 did not",
                   "Label each export by the tool that produced it"):
        assert phrase in opening, phrase
    call = _call(four, RUNNER_CALL)
    for flag in ('--source-root "{source_root}"', '--brief "{brief_path}"', '--tier "{tier}"',
                 '-o "{extraction_json}"'):
        assert flag in call, flag
    words = _fill(call, {"extractPublicApiHelper": "runner.py", "source_root": "src", "brief_path": "brief.yaml",
                         "tier": "Forge", "extraction_json": "out.json"})
    _parses(RUNNER_MOD._build_parser(), words)
    # every tier create-skill records is one the runner takes for its head cap
    tiers = re.findall(r"`(Quick|Forge\+?|Deep)`", _read(REFS / "load-brief.md"))
    assert set(tiers) == set(RUNNER_MOD.TIERS), tiers
    assert "use `{extractPublicApiHelper}` (SKF's `skf-extract-public-api.py` helper under the module root)" in four
    # the runner's JSON sits beside the staging folder, never in the skill; §2a binds it
    assert _extraction_json() == STAGE + "{skill-name}.extraction.json"
    assert "`{extraction_json}` ←" not in four
    assert ("it writes `{extraction_json}` (bound in §2a, beside the staging folder step 5 creates, never inside "
            "the skill)") in four
    # the step acts on the JSON, never on the exit code, and points at the one list of fallback cases
    assert ("A JSON at `{extraction_json}` after the call is this call's: read it, in parts when it is large, "
            "and act on its `status` and fields") in four
    assert "never on the exit code" in four and "exits 2 or 3" not in four
    assert ("When the runner is missing, or a case the protocol's **When the Runner Cannot Run** lists applies, such "
            "as no JSON at `{extraction_json}` after the call or an empty `scope.languages` (no recipe reads the "
            "brief's language), follow that section.") in four


def test_section_4_makes_the_folder_and_removes_a_stale_json() -> None:
    """At step 3 the staging folder does not exist yet, and the runner's -o
    creates no folder: the documented mkdir, in the runner's block and before
    it, makes the folder {extraction_json} sits in. The path is the same on
    every run of a skill, so the block removes the JSON an earlier run left
    before the call."""
    four = _section(EXTRACT, "4")
    block = _block(four, RUNNER_CALL)
    assert block[:2] == [MKDIR_CALL, RM_EXTRACTION] and block[2].startswith(RUNNER_CALL), block
    folder = shlex.split(MKDIR_CALL)[2]
    assert _extraction_json().rpartition("/")[0] == folder
    assert ("create that folder (the runner creates no folder) and remove the JSON an earlier run left there, "
            "then call the runner") in four


def test_section_4_holds_no_copy_of_the_decision_tree() -> None:
    four = _section(EXTRACT, "4")
    for gone in ("find_code()", 'output_format="text"', "ast-grep run -p", "step 1's file tree", "≤100", "≤500",
                 ">500", "EXCLUDES", "head -N", "max_results", "1. Detect language", "**Quick Tier (No AST tools):**",
                 "gh_bridge.list_tree", "Build extraction rules YAML", "decision tree"):
        assert gone not in four, gone


def test_section_4_keeps_what_the_protocol_does_not_say() -> None:
    four = _section(EXTRACT, "4")
    unavailable = _slice(four, "**If AST tools are unavailable at Forge, Forge+ or Deep tier**",
                         "Degrade to Quick tier extraction.")
    assert "`{tierDegradationRulesData}`" in unavailable and "Run [SF] Setup Forge" in unavailable
    failures = _slice(four, "**For each file, handle failures gracefully:**", "**Re-export tracing")
    assert "(the runner lists each one in `file_issues`): fall back to source reading for that file" in failures
    tracing = _slice(four, "**Re-export tracing (Forge tier and above):**", "\n")
    for token in ("**Re-Export Tracing** protocol in `{extractionPatternsTracingData}`", "`entry_points.unresolved`",
                  "`entry_point_diff.extraction_gaps` name with no `file`"):
        assert token in tracing, token
    truncated = _slice(four, "**When `truncated` is true,**", "\n")
    assert "keep the warning for §6 and the evidence report" in truncated
    assert "{each `recipes[]` id whose `truncated` is true} matched more than {head_cap} exports" in truncated
    # what a capped run loses, as test_a_capped_public_name_comes_back_as_a_gap shows
    assert "a public name among them comes back as an extraction gap (§4b), read by eye" in truncated
    assert "Narrow `scope.include` in the brief until no recipe reaches the cap." in truncated


def _co_import_paragraph() -> str:
    return _slice(_section(EXTRACT, "4"), "**Co-import counts (Forge tier and above, AST tools or not):**",
                  "**If AST tools are unavailable")


def test_section_4_counts_co_imports_through_the_helpers() -> None:
    """#1146 determinism-3: §4 had the model write a co-import ast-grep rule
    over a `libraries[]` list no step defined and judge which libraries are
    "commonly" imported, a count with no module boundary. It now pipes the
    manifest scan into skf-count-imports.py, writes the counts beside the
    staging folder (§2a binds and removes the file), and on a missing helper
    or a failed call removes the file and warns, never counting by hand; the
    pair call its suggestions may run fits skf-pair-intersect.py."""
    frontmatter = _frontmatter(_read(EXTRACT))
    for stem, script in (("scanManifests", SCAN_MANIFESTS), ("countImports", COUNT_IMPORTS),
                         ("pairIntersect", SCRIPTS / "skf-pair-intersect.py")):
        assert frontmatter[f"{stem}Helper"] == f"{MODULE_ROOT}{script.name}", stem
        assert f"{stem}ProbeOrder" not in frontmatter, stem
        assert script.is_file(), script
    four = _section(EXTRACT, "4")
    assert _call(four, "uv run {scanManifestsHelper}") == CO_IMPORT_CALL
    assert _block(four, "uv run {scanManifestsHelper}") == [CO_IMPORT_CALL]
    assert _binding(_section(EXTRACT, "2a"), "co_imports_json") == STAGE + "{skill-name}.co-imports.json"
    stale = ('--file "{extraction_json}" --file "{co_imports_json}" --file "{components_json}" '
             '--file "{read_by_eye_json}" ')
    assert stale in _section(EXTRACT, "2a")
    paragraph = " ".join(_co_import_paragraph().split())
    for phrase in ("`{scanManifestsHelper}`, `{countImportsHelper}` and `{pairIntersectHelper}` are SKF's "
                   "`skf-scan-manifests.py`, `skf-count-imports.py` and `skf-pair-intersect.py` helpers under the "
                   "module root.",
                   "matched on module boundaries (`react-dom` is not `react`), less the files the brief's "
                   "`scope.exclude` globs match (`--brief`), so the files the brief leaves out, such as an "
                   "`examples/` app, are not counted:",
                   "When `{scanManifestsHelper}` or `{countImportsHelper}` is missing, or the call exits "
                   "non-zero (a `{source_root}` that is no local folder included), run `rm -f \"{co_imports_json}\"`, "
                   "warn \"Co-imports were not counted: {the first stderr line, or '`{the missing script}` is "
                   "missing; ask the bmad skill to run `bmad setup skf` from the project root'}.\" and send the "
                   "warning with §5's `add --field warnings`: never count imports by hand."):
        assert phrase in paragraph, phrase
    [pairs] = re.findall(r"`(uv run \{pairIntersectHelper\} [^`]+)`", paragraph)
    pair_intersect = _module("skf_create_extraction_pair_intersect", SCRIPTS / "skf-pair-intersect.py")
    _parses(pair_intersect._build_parser(), _fill(pairs, {"pairIntersectHelper": "p.py", "co_imports_json": "c.json",
                                                          "a": "react", "b": "clsx"}))
    text = _read(EXTRACT) + _read(PATTERNS)
    for gone in ("ast_bridge.detect_co_imports", "libraries[]", "co-import YAML rule", "commonly imported",
                 "Co-import patterns ast-grep detected"):
        assert gone not in text, gone


def test_section_5_takes_co_imports_from_the_counts() -> None:
    """§5's `set` sends `co_imports` from the counts file, the dependencies
    above the threshold as written there, with only the integration point
    suggestion the model's, and `[]` with no file."""
    five = " ".join(_section(EXTRACT, "5").split())
    assert ("`co_imports` (Forge tier and above), from `{co_imports_json}` when §4 left it, else `[]`: one "
            '`{"name", "file_count", "integration"}` per `dependencies[]` entry whose `above_threshold` is true, '
            "in the file's order, with `name` and `file_count` as written there and `integration` your one-line "
            "integration point suggestion, null when its files show none") in five
    resolution = _read(KNOWLEDGE / "tool-resolution.md")
    rows = [line for line in resolution.splitlines() if line.startswith("|") and "`detect_co_imports()`" in line]
    assert len(rows) == 1 and "never a hand count" in rows[0] and "skf-count-imports.py" in rows[0]
    # the row keeps its `ast_bridge` name, and the note under the table says no ast-grep runs
    assert ("`detect_co_imports()` keeps its `ast_bridge` name but runs no ast-grep: at Forge tier and above, "
            "skf-count-imports.py counts the import statements") in resolution


def test_ccc_ranking_orders_the_files_read_one_at_a_time() -> None:
    """The runner reads every file in scope in one call and keeps a capped
    recipe's matches in file and line order, so a CCC ranking orders only the
    files read one at a time. The patterns file says so once, and no file
    that describes the ranking claims more."""
    integration = _slice(_read(EXTRACT), "**CCC Discovery Integration (Forge+ and Deep with ccc only):**", "### 2b.")
    assert ("§4 and §4b read the files they read one at a time in its order, as the CCC Pre-Ranking Strategy in "
            "`{extractionPatternsData}` says") in integration
    assert ("Display: \"**CCC discovery: {N} files ranked by semantic relevance.** Files read one at a time "
            "follow this order.\"") in integration
    ranking = _slice(_read(PATTERNS), "### CCC Pre-Ranking Strategy", "### Recipes and Confidence")
    assert ("rank the files extraction reads one at a time: those the recipe runner leaves to source reading (its "
            "`file_issues`, its extraction gaps and the files of a language no recipe reads), or the filtered file "
            "list when extraction runs without the runner") in ranking
    describers = [EXTRACT, PATTERNS, REFS / "ccc-discover.md", REFS / "load-brief.md",
                  KNOWLEDGE / "ccc-bridge.md", KNOWLEDGE / "progressive-capability.md"]
    for path in describers:
        text = _read(path)
        for claim in CCC_CLAIMS:
            assert claim not in text, (path.name, claim)
    assert "the recipe runner reads every file in scope, so its result does not depend on it" in _read(
        KNOWLEDGE / "ccc-bridge.md")
    assert "step 3 reads the files it reads one at a time in their order" in _read(REFS / "ccc-discover.md")


def test_tool_resolution_names_the_runner_where_a_step_gives_it() -> None:
    note = _slice(_read(KNOWLEDGE / "tool-resolution.md"),
                  "`scan_definitions()` follows the AST Extraction Protocol", "\n")
    assert ("where the step gives the recipe runner's command (`skf-extract-public-api.py --mode full`), it runs "
            "them all in one call; otherwise, and when the runner cannot run, the protocol's decision tree") in note


def test_tool_resolution_names_the_qmd_tool_qmd_registers() -> None:
    """qmd 2.9.0's MCP server registers `query`, `get`, `multi_get`, `status` and `metadata`: no `search` or
    `vector_search` tool, and the Claude Code prefix of a tool depends on how the server was added, so SKF names
    the tool `query` and never a prefixed name."""
    resolution = _read(KNOWLEDGE / "tool-resolution.md")
    rows = [line for line in resolution.splitlines() if line.startswith("| `qmd_bridge` |")]
    ops = [row.split("|")[2].strip() for row in rows]
    assert ops == ["`query(searches, collections)`", "`search(query)`", "`vsearch(query)`", "`version()`"]
    # A search takes `type` and `query` only: qmd's schema drops any other key with no error, so `intent` is
    # top-level. `query` reranks unless `rerank` is false; `qmd search` and `qmd vsearch` never rerank.
    assert ("`searches` (each `{type, query}`, `type` one of `lex`, `vec` and `hyde`), `collections` and an optional "
            "top-level `intent`") in rows[0]
    assert "| `query` with one `lex` search and `rerank: false` " in rows[1] \
        and '`qmd search "$(cat "{query_file}")"`' in rows[1]
    assert "| `query` with one `vec` search and `rerank: false` " in rows[2] \
        and '`qmd vsearch "$(cat "{query_file}")"`' in rows[2]
    assert "so `intent` goes beside `searches`" in resolution
    enrich_calls = [line for line in _read(REFS / "enrich.md").splitlines() if "qmd_bridge.query(searches=" in line]
    assert len(enrich_calls) == 4 and not [line for line in enrich_calls if "intent" in line], enrich_calls
    assert ("qmd 2.9.0 registers `query`, `get`, `multi_get`, `status` and `metadata`, and no `search`, "
            "`vector_search` or `deep_search` tool") in resolution
    assert ("`npx skills add cocoindex-io/cocoindex-code` installs it as `/ccc`, and the Claude Code plugin as "
            "`/cocoindex-code:ccc`") in resolution
    # No file SKF ships or documents names a prefixed qmd tool, or a qmd tool or subcommand qmd lacks; enrich.md's
    # tool probe names `vector_search` only to say it is gone.
    for path in sorted([*SRC.rglob("*.md"), *(REPO_ROOT / "docs").rglob("*.md")]):
        text = _read(path)
        assert "mcp__plugin_qmd" not in text, path
        assert "qmd vector_search" not in text and "qmd vector-search" not in text, path
        if path not in (KNOWLEDGE / "tool-resolution.md", REFS / "enrich.md"):
            assert "vector_search" not in text and "deep_search" not in text, path
    assert "Claude Code: the `query` tool of the qmd MCP server, under the prefix its install gives it." in _read(
        REFS / "enrich.md")
    assert ("`qmd_bridge` → the `query` tool of the qmd MCP server, or the `qmd` CLI (`qmd search`, `qmd vsearch`)."
            in _read(SRC / "skf-update-skill" / "references" / "re-extract.md"))


def test_filtered_list_is_built_by_the_runner_where_a_step_reads_it() -> None:
    """v4.0.0 quality gate run 1 (create-skill determinism-2): the list Quick tier and the runner's fallback read
    was built by matching the globs by eye; the runner builds it by its own rule, with no recipe run."""
    two = _section(EXTRACT, "2")
    assert ("At Forge tier and above the recipe runner (§4) applies these globs to the source tree itself: its "
            "`files_in_scope_list` and `files_without_recipes_list` are the filtered file list, and `files_in_scope` "
            "its count") in two
    assert ("Where a step reads the list without the runner (at Quick tier, for a `component-library` brief (§2c), "
            "and in a §4 branch that extracts without the runner), resolve `{extractPublicApiHelper}` as §4 does and "
            "build it from the source tree resolved in step 1 by step 1 of `{entryPointsByHandData}`") in two
    assert "by hand" not in two and "matching the globs by the" not in two
    assert "`**/test_*` matches a top-level `test_x.py`" not in two
    assert "decision tree" not in two
    # the call and its remote form are the hand-count file's, which update-skill loads too
    assert "```bash" not in two
    by_hand = " ".join(_read(SHARED_REFS / "entry-points-by-hand.md").split())
    assert ("with `--tree-file -` in place of `--source-root`. The filtered file list is its `files_in_scope_list` "
            "(the files a recipe reads) and `files_without_recipes_list` (those in a language no recipe reads)") \
        in by_hand
    # the labels follow the run order, so no order note is left (#1144)
    assert "Sections 2b and 2a" not in two
    # #1147: §2a's remote block, with its dispatch, lives in the file §2a loads for a remote source
    ready = _slice(_read(REFS / "remote-source-access.md"), "- **`ready`**", "\n")
    assert ("Build the §2 filtered file list from `{source_root}` when §2 builds one (a `component-library` brief, or a "
            "Quick-tier run), again when §2 listed the remote's default branch") in ready


def test_entry_point_check_reads_the_runner_diff() -> None:
    four_b = _section(EXTRACT, "4b")
    runner = _slice(four_b, "**When the recipe runner extracted (§4: its JSON's `status` is `ok` or `incomplete`, "
                            "and `scope.languages` is not empty),**", "**Otherwise**")
    assert "do not read the entry points or diff the sets yourself" in runner
    for name in ("public", "internal", "extraction_gaps", "outside_scope"):
        assert f"\n- `{name}`:" in runner, name
    assert ("§5's `init` records its `counts` (`exports_public_api`, `exports_internal`, `effective_denominator` "
            "and `effective_denominator_basis`) and `arms` for step 5 §4") in runner
    # the runner's reading of entry points is its own business: --help, not a copy here
    assert "`skf-extract-public-api.py --help` lists the entry points it reads" in runner
    assert "`__all__`" not in runner and "`pub use`" not in runner
    # an out-of-scope surface still counts in the public API, so leaving it out costs coverage
    outside = _slice(runner, "- `outside_scope`:", "\n")
    assert ("this surface stays undocumented while `exports_public_api` still counts it, so `public_api_coverage` "
            "drops (only `effective_denominator`, for the curated-subset shapes, leaves it out)") in outside
    assert ("Files you read by eye because no recipe reads their language (`files_without_recipes_list`) are "
            "outside this diff and these counts") in runner
    # the by-eye read stays for Quick tier and source reading, after the runner branch
    by_eye = four_b[four_b.index("**Otherwise**"):]
    assert ("Quick tier, extraction by source reading, a brief whose language no recipe reads included, or the "
            "protocol's fallback") in by_eye
    assert ("find the entry points' public names and count them by steps 2 to 4 of `{entryPointsByHandData}`, and "
            "send the `counts` and `arms` its call writes with §5's `set`.") in by_eye
    assert _frontmatter(_read(EXTRACT))["entryPointsByHandData"] == "shared/references/entry-points-by-hand.md"
    by_hand = _read(SHARED_REFS / "entry-points-by-hand.md")
    assert "**Python:** `__init__.py`, its imports." in by_hand
    assert ("1. **The files in scope and the entry points**, unless a runner JSON gives them (its `no-ast-grep` "
            "result too):") in by_hand
    # #1148: one paragraph for a remote source with no local tree; `--mode denominator` resolves a local tree's
    # `exports` subpaths, and the inventory helper writes `metadata.json`'s `exports[]`
    assert ("**A remote source with no local tree** (step 1 gives no `entry_points.files`): when the in-scope "
            "`package.json` declares an `exports` map, read each subpath target") in by_hand
    assert ("Step 3's diff lists a name defined outside `scope.include` in `outside_scope`: widen `scope.include` to "
            "document it.") in by_hand
    assert "Multi-entry packages" not in by_hand and "authoritative source for `metadata.json`" not in by_hand
    assert "- **Python:** Read" not in four_b and "**Multi-entry packages" not in four_b
    assert "outside the coverage denominator" not in four_b and "excluded from the coverage denominator" not in four_b


def test_inventory_counts_come_from_the_runner() -> None:
    """§5's `init` (skf-extraction-inventory.py) copies the runner's records and counts into the inventory."""
    five = _section(EXTRACT, "5")
    for token in ("`files_scanned` (the runner's `files_in_scope`)", "its `aggregates`, `counts` and `arms`",
                  "the head-cap warning (§4)", "each `errors[]` item", "each `file_issues[]` file",
                  "each extension `files_without_recipes` counts", "its `recipe_set`", "`ast_grep.version`"):
        assert token in five, token
    assert ("`init` writes each export as the runner recorded it (T1, `ast-grep`, with its `source_file`, "
            "`source_line`, `citation`, `ast_recipe`, `ast_node_type` and `export_type`)") in five
    assert "The summary's `counts` give §6 its numbers" in five
    assert "{warnings: the inventory's `warnings`}" in _section(EXTRACT, "6")


def _phase_4() -> str:
    """component-extraction.md's Phase 4, where step 3d runs the component-library recipes."""
    return _slice(_read(COMPONENT), "### Phase 4: Props-First Extraction", "### Phase 5:")


def test_step_3d_writes_the_runner_json_step_3_seeds_from() -> None:
    """Step 5b determinism-1: step 3d's runner writes to the {extraction_json}
    §5 passes to `init --extraction`, beside the staging folder and outside
    the scratch folder Phase 6 removes, so `init` seeds a component library's
    inventory with the runner's exports, counts and extraction rules, and the
    model sends only what it read by eye, the Props fields and the catalog.
    §2a binds the path and removes it for every brief, so a JSON there is
    this run's even when no runner candidate resolves."""
    phase_4 = _phase_4()
    assert "`{extraction_json}` ←" not in phase_4
    assert "it writes `{extraction_json}`, which step 3 §2a bound beside the staging folder" in phase_4
    assert _extraction_json() == STAGE + "{skill-name}.extraction.json"
    assert ('uv run {clearStagedHelper} clear --project-root "{project-root}" --file "{extraction_inventory}" '
            '--file "{detected_json}" --file "{extraction_json}" ') in _section(EXTRACT, "2a")
    block = _block(phase_4, RUNNER_CALL)
    assert block[:2] == [MKDIR_CALL, RM_EXTRACTION] and block[2].startswith(RUNNER_CALL), block
    call = block[2]
    assert call.endswith('-o "{extraction_json}"') and "--recipe-set component-library" in call, call
    _parses(RUNNER_MOD._build_parser(), _fill(call, {
        "extractPublicApiHelper": "runner.py", "source_root": "src", "scan_list": "files.txt", "tier": "Forge",
        "brief_file": "brief.yaml", "extraction_json": "out.json"}))
    assert '--files-from "{scan_list}" --default-brief "{brief_file}"' in call
    text = _read(COMPONENT)
    assert "{component_scan}/extraction.json" not in text
    assert "Phase 4's runner JSON at `{extraction_json}`" in _slice(text, "## Rules", "## MANDATORY SEQUENCE")
    five = _section(EXTRACT, "5")
    assert ("Pass `--extraction` when §4's runner, or step 3d's Phase 4 for a component library, left a JSON at "
            "`{extraction_json}`") in five
    assert "with the labels step 3d gave them" not in five
    assert ("A component library (§2c) sends here only the exports step 3d read by eye (Quick tier, a `file_issues` "
            "file, a file an `errors[]` item lists in `unread`, or the runner's fallback), with the "
            "`< \"{read_by_eye_json}\"` call below when step 3d wrote that file; it sends each Props interface's "
            "fields with `patch` as `params`, and its `component_catalog` and `component_stats` with the "
            "`< \"{components_json}\"` call below when step 3d wrote that file.") in five
    assert ("for each function export whose `params` the runner left null (and each Props interface of a component "
            "library)") in five
    six = _slice(text, "### Phase 6:", "## RETURN PROTOCOL")
    # the aggregate counts reach the inventory as component_stats, never context alone (#1144), and the helper
    # counts them (#1146): no definition is left for the model to apply
    assert "keep the aggregate counts below in context" not in six and "in context" not in six
    assert ("`component_stats` is Step 4's `stats_extra`, which the call wrote with `component_catalog` to "
            "`{components_json}`: step 3 §5's `set` reads that file into the inventory") in six
    for gone in ("**Component library aggregate counts**", "count from registry", "count of components with linked",
                 "deduplicated count", "map of variant name", "Linked component name", "Linked Props interface"):
        assert gone not in text, gone
    assert "Count unique components" not in text and "Naming convention (primary)" not in text
    # the two file-fed calls, beside the heredoc set that no longer carries the component fields
    assert _binding(_section(EXTRACT, "2a"), "components_json") == STAGE + "{skill-name}.components.json"
    assert _binding(_section(EXTRACT, "2a"), "read_by_eye_json") == STAGE + "{skill-name}.read-by-eye.json"
    assert (_call(five, 'uv run {extractionInventoryHelper} add --inventory "{extraction_inventory}" --field exports < ')
            == 'uv run {extractionInventoryHelper} add --inventory "{extraction_inventory}" --field exports '
               '< "{read_by_eye_json}"')
    assert (_call(five, 'uv run {extractionInventoryHelper} set --inventory "{extraction_inventory}" < ')
            == 'uv run {extractionInventoryHelper} set --inventory "{extraction_inventory}" < "{components_json}"')
    assert "`component_stats` (step 3d's Phase 6)" not in five
    assert "- `params`: each field as `{name, type, default, optional, description}`, sent with `patch`" in six


def test_step_3d_returns_to_section_5_even_after_a_compaction() -> None:
    """#1144 architecture-1: the return protocol forbade loading `{returnToStep}`, so a compaction that dropped
    extract.md left no resume point, and running extract.md from the top deletes the `{extraction_json}` Phase 4
    wrote at §2a's start clean. Step 3d now resumes at §5, loading extract.md for it when §5 is out of context."""
    text = _read(COMPONENT)
    protocol = text[text.index("## RETURN PROTOCOL"):]
    assert ("Resume step 3 at its §5. If §5 is no longer in context, load `{returnToStep}` and execute from its §5 "
            "(Build Extraction Inventory) onward; never re-run its §1 to §4c, whose §2a start clean deletes the "
            "`{extraction_json}` Phase 4 wrote.") in protocol
    assert "Do not load `{returnToStep}`" not in text
    assert _frontmatter(text)["returnToStep"] == "extract.md"
    # §2a's start clean is what deletes the runner JSON, and §5 is the section the protocol names
    assert '"{extraction_json}"' in _slice(_section(EXTRACT, "2a"), "**Start clean:**", "\n")
    assert _read(EXTRACT).count("\n### 5. Build Extraction Inventory\n") == 1


def test_step_3d_acts_on_the_runner_status() -> None:
    """Step 3d reads the runner's JSON as extract §4 does: by its `status`,
    never its exit code, so an `incomplete` run keeps its exports (which §5
    seeds) and no recipe runs again by hand; and the runner's warnings reach
    Gate 2 once, through `init`, so Phase 6 composes no head-cap message."""
    phase_4 = _phase_4()
    assert "Act on the JSON's `status`, never on the exit code. **On `incomplete`**" in phase_4
    assert "**On `ok` or `incomplete`**, each of the `exports[]`" in phase_4
    assert "On exit" not in phase_4
    assert ("**On `no-ast-grep`, or with no JSON at `{extraction_json}`** (an input error, or the helper is "
            "missing): load `{extractionPatternsData}`") in phase_4
    assert ("Step 3 §5's `init` records the runner's warnings, and Gate 2 shows them: the head-cap warning when "
            "`truncated` is true") in phase_4
    text = _read(COMPONENT)
    assert "Phase 6 says so" not in text
    assert "head cap" not in _slice(text, "### Phase 6:", "## RETURN PROTOCOL")
    # the protocol's own status rule, which step 3d follows
    assert "Act on its `status`, not its exit code" in _read(PATTERNS)


def test_an_incomplete_run_runs_again_and_reads_its_unread_files_by_eye() -> None:
    """#731: an ast-grep call killed while it prints can keep some of a
    file's exports and lose the rest, so the runner lists every file of a
    failed call in `unread`. Create Skill runs the runner once more on
    `incomplete`, as Update Skill and Audit Skill do, and when the run is
    still incomplete reads those files by eye (T1-low): the protocol's
    status rule and by-eye list, §4's failure list, step 3d's Phase 4 in
    its own words (the second run first, so what follows acts on the JSON
    it keeps), and both by-eye lists of §5 and Phase 6, so §5's `add` sends
    what the read found."""
    patterns = _read(PATTERNS)
    assert ("`incomplete`, an ast-grep run failed or timed out: run the step's command once more, and when it is "
            "still incomplete keep its exports and read by eye each file an `errors[]` item lists in `unread`; "
            "`no-ast-grep`") in patterns
    assert "(how many, and the first) may be unread" not in patterns
    assert ("the forms Known Limitation #11 below lists, the `unread` files of a rerun, and the `extraction_gaps` "
            "names.") in patterns
    failures = _slice(_section(EXTRACT, "4"), "**For each file, handle failures gracefully:**", "**Re-export tracing")
    assert ("- If an ast-grep call fails or times out: when the protocol's second run is still incomplete, read by "
            "eye each file an `errors[]` item lists in `unread`, continue") in failures
    phase_4 = _phase_4()
    assert ("Act on the JSON's `status`, never on the exit code. **On `incomplete`**, remove the JSON and run the "
            "command once more, then act on the second run's JSON. **On `ok` or `incomplete`**, each of the "
            "`exports[]`") in phase_4
    assert ("where a recipe can miss an export, and, when the run is still incomplete, each file an `errors[]` item "
            "lists in `unread` (a failed call can keep some of a file's exports and lose the rest). A `no-recipes` "
            "issue") in phase_4
    assert ("each `errors[]` item of an `incomplete` run (an ast-grep run failed or timed out, so its files were "
            "read by eye)") in phase_4
    assert "so its files may be unread" not in phase_4
    unread = "a file an `errors[]` item lists in `unread`"
    assert _section(EXTRACT, "5").count(unread) == 2
    assert ("(an extraction gap, a `file_issues` file, a file an `errors[]` item lists in `unread`, a language no "
            "recipe reads, or every export when the runner did not run)") in _section(EXTRACT, "5")
    six = _slice(_read(COMPONENT), "### Phase 6:", "## RETURN PROTOCOL")
    # Phase 6 names no case of its own: Phase 4 says which exports are read by eye
    assert "an entry below for each export read by eye (as Phase 4 says)" in six and "`file_issues`" not in six


def test_phase_4_sorts_an_export_read_by_eye_by_its_shape() -> None:
    """#748: an export Phase 4 reads by eye (a `file_issues` file, or a
    file an `errors[]` item lists in `unread`) has no `ast_recipe`, so read
    by recipe no step took it: a Props interface read so got no `params`, and
    its component was recorded as having no Props interface. Phase 4 says,
    ahead of Step 1 and naming no recipe, that Step 4's call sorts such an
    export by its `export_type` and name (#1146: the call, not the model,
    sorts), and the call does sort a `*Props` interface read by eye as a
    Props contract and links it to its component."""
    phase_4 = _phase_4()
    head = phase_4[:phase_4.index("**Step 1 (extract Props interfaces):**")]
    clause = ("and Step 4's call sorts the exports by `ast_recipe`, and an export read by eye, which has none, by its "
              "`export_type` and name (a `*Props` interface read by eye is a Props contract).")
    assert clause + " Read by eye, as T1-low, each file its `file_issues` lists" in head
    assert re.findall(r"`([^`]+)`", clause) == ["ast_recipe", "export_type", "*Props"], "the clause names no recipe id"
    assert ("At Quick tier, and at any tier with no local tree, no recipe runs: read the shapes the steps below name "
            "from source, as T1-low.") in head
    assert "is a Props contract for Steps 1 and 3" not in phase_4
    detect = _module("skf_create_extraction_detect_registry", DETECT_REGISTRY)
    result = detect.detect_components([
        {"export_name": "InputProps", "export_type": "interface", "source_file": "ui/input.tsx", "source_line": 1,
         "citation": "[SRC:ui/input.tsx:L1]"},
        {"export_name": "Input", "export_type": "function", "source_file": "ui/input.tsx", "source_line": 5,
         "citation": "[SRC:ui/input.tsx:L5]"}], [])
    assert [c["name"] for c in result["props_contracts"]] == ["InputProps"]
    assert result["links"] == [{"props": "InputProps", "props_file": "ui/input.tsx", "component": "Input",
                                "component_file": "ui/input.tsx", "link_method": "naming-convention"}]
    line = next(row for row in head.splitlines() if clause in row)
    assert not re.search("[\u2013\u2014]", line), "no em or en dash on the line"
    # what the sort feeds: Step 1 cites a by-eye read, Phase 6 sends its fields as `params` and labels it T1-low
    assert "- Provenance: `[AST:{file}:L{line}]` or `[SRC:{file}:L{line}]`" in phase_4
    six = _slice(_read(COMPONENT), "### Phase 6:", "## RETURN PROTOCOL")
    assert "each Props interface's fields as its `params`" in six
    assert "- `ast_recipe`: the `id` of the recipe that matched it, or `null` when read by eye" in six


# --------------------------------------------------------------------------
# The protocol: the runner first, the recipe runs by hand only as its fallback
# --------------------------------------------------------------------------


def test_protocol_runs_the_recipes_through_the_runner() -> None:
    patterns = _read(PATTERNS)
    protocol = _slice(patterns, "## AST Extraction Protocol", "### Known ast-grep Limitations")
    assert ("`skf-extract-public-api.py --mode full` runs the recipes below over the files in scope in one "
            "call") in protocol
    assert "never run the recipes one at a time, batch them, or merge and dedupe their matches by hand" in protocol
    # a step that gives no runner command runs the recipes
    assert "and the step that runs this protocol gives the recipe runner's command, the runner extracts" in protocol
    assert ("`-o` for the JSON, a file the step removes before the call, so that a JSON there after the call is "
            "this call's") in protocol
    runner = _slice(protocol, "### Recipe Runner", "### When the Runner Cannot Run")
    assert "`**/test_*` matches a top-level `test_x.py`" in runner
    # the recipe file by name, not by a project path an installed module does not have
    assert f"SKF's shared recipe file, `{RUNNER_MOD.RECIPES_FILE.name}`" in runner and RUNNER_MOD.RECIPES_FILE.is_file()
    assert "skills/bmod-skf/scripts/shared/" not in runner
    # only what the model acts on: the merge order is the recipe file's, never a copy of it here
    assert "**Merging:**" not in runner and "Pattern Merging" not in runner
    assert "- **Each export** is one name in one file" in runner
    assert "`skf-extract-public-api.py --help` gives the rest of its rules" in runner
    assert ("the files `files_without_recipes` counts that hold public API (by the Quick tier Strategy)") in runner
    assert "Act on its `status`, not its exit code" in runner and "Exit codes:" not in runner
    fallback = _cannot_run()
    assert ("There is no runner result when the step gives no runner command, no runner path resolves, or no JSON "
            "is at the `-o` path after the call (`uv` missing or failing, an input error, which prints one line on "
            "stderr, a crash, or a shell timeout that stopped it). Then, and when its `status` is `no-ast-grep`, "
            f"run the recipes as **{CUT.removeprefix('## ')}** below says, on the filtered file list: read this "
            "file on from that heading (a run the runner serves stops there)") in fallback
    assert "`tier-degradation-rules.md` \"AST Tool Unavailable\"" in fallback
    assert "## AST Tool Unavailable" in _read(SHARED_REFS / "tier-degradation-rules.md")
    strategy = _slice(patterns, "## Forge Tier (AST Available)", "### Confidence")
    assert "1. Run the AST Extraction Protocol below: the recipe runner finds every export" in strategy


RUNNER_FAILED = ("When no JSON is there and a stderr line holds `error:` (the runner's input error or crash, or `uv` "
                 "failing; a shell timeout prints none), warn \"**Recipe runner failed:** {that line}. Extraction ran "
                 "without it.\" and keep the warning with the step's other warnings.")
RUNNER_FAILED_KEPT = "When {} warns that the runner failed (no JSON, and a stderr line that holds `error:`), send the "


def test_a_runner_error_line_is_warned_and_kept() -> None:
    """#694: no JSON after the call and an `error:` line on stderr (an input error or a crash, which the runner
    names in one line, or uv's own failure) still sends the run to the by-hand recipes, now with a warning that
    quotes the line; a shell timeout prints no such line and warns nothing. The protocol keys on the JSON and that
    line, never on an exit code. Create Skill keeps the warning for Gate 2 and the evidence report, from §4 and
    from step 3d's Phase 4."""
    fallback = _cannot_run()
    first = fallback.index("There is no runner result when")
    assert RUNNER_FAILED in fallback and fallback.index(RUNNER_FAILED) > first
    assert "exit 2" not in fallback and "exits 2" not in fallback
    four = _section(EXTRACT, "4")
    assert (RUNNER_FAILED_KEPT.format("that section") + "warning with §5's `add --field warnings` for §6 and the evidence "
            "report.") in four
    assert "exits 2" not in four and "exit 2" not in four
    assert "the runner's failure (§4), the detector's failure (§4c)" in _section(EXTRACT, "5")
    phase_4 = _phase_4()
    assert (RUNNER_FAILED_KEPT.format("that section") + "warning with step 3 §5's `add --field warnings`, so Gate 2 "
            "and the evidence report show it.") in phase_4
    assert "On exit" not in phase_4
    # Gate 2 and the evidence report show the inventory's warnings, where `add --field warnings` puts them
    assert "{warnings: the inventory's `warnings`}" in _section(EXTRACT, "6")


def test_a_brief_language_no_recipe_reads_goes_to_source_reading() -> None:
    """A brief whose language no recipe reads (java, kotlin, csharp, ruby,
    swift and php are languages skf-detect-language.py emits) leaves the
    runner's `scope.languages` empty with `status: ok`: the protocol sends it
    to source reading, and §4b counts its entry points by hand."""
    fallback = _cannot_run()
    assert ("When the runner's `scope.languages` is empty, whatever its `status`, no recipe reads the brief's "
            "language (the runner warns `no recipe reads {language} files` and reads no file): extract by the "
            "Quick tier Strategy (source reading, T1-low).") in fallback
    assert "## Quick Tier (No AST)" in _read(PATTERNS)
    wanted, unknown = RUNNER_MOD._wanted_languages(["java"])
    assert (wanted, unknown) == (set(), ["java"])
    for language in ("kotlin", "csharp", "ruby", "swift", "php"):
        assert RUNNER_MOD._wanted_languages([language])[0] == set(), language
    four_b = _section(EXTRACT, "4b")
    assert "and `scope.languages` is not empty),**" in four_b
    assert "a brief whose language no recipe reads included" in four_b[four_b.index("**Otherwise**"):]


def test_a_runner_call_that_writes_no_json_leaves_no_stale_result(tmp_path: Path) -> None:
    """The runner writes -o only when it has a result: an input error (exit
    2) writes none. The documented block removes the JSON an earlier run
    left first, so the step finds no JSON and follows When the Runner Cannot
    Run, never reading the earlier run's exports as this run's."""
    four = _section(EXTRACT, "4")
    out = tmp_path / "_bmad-output" / ".skf-stage" / "demo.extraction.json"
    out.parent.mkdir(parents=True)
    out.write_bytes(b'{"status": "ok", "exports": [{"export_name": "stale"}]}\n')
    values = {"extractPublicApiHelper": "runner.py", "source_root": (tmp_path / "missing").as_posix(),
              "brief_path": (tmp_path / "brief.yaml").as_posix(), "tier": "Forge", "extraction_json": out.as_posix()}
    _rm(_call(four, "rm -f "), values)
    result = _run(_fill(_call(four, RUNNER_CALL), values), RUNNER, tmp_path)
    assert result.returncode == 2 and result.stdout == "", result
    assert not out.exists()
    assert "no JSON is at the `-o` path after the call" in _cannot_run()


# --------------------------------------------------------------------------
# compile §4: the counts and arms come from the runner
# --------------------------------------------------------------------------


def test_compile_counts_come_from_the_runner() -> None:
    four = _section(COMPILE, "4")
    payload = _slice(four, "**Judgment payload (passed as JSON on stdin):**", "- **Shape:**")
    for token in ("`counts.exports_public_api`", "`counts.exports_internal`", "`counts.effective_denominator`",
                  "`counts.effective_denominator_decision.store`"):
        assert token in payload, token
    for gone in ("count the union of **named exports**", "derive this from step 3's entry-point validation",
                 "count of all other non-underscore-prefixed exports", "detected via `packages/` layout",
                 "a `packages/` layout"):
        assert gone not in four, gone
    # v4.0.0 quality gate run 1 (create-skill determinism-2): no arm is judged from the source by hand
    assert "judge each from the source" not in payload
    assert ("(or from `--mode denominator`'s, for names counted without the runner's diff); what you decide is "
            "whether the brief documents the stratification `effective_denominator` needs.") in payload
    # the inventory keeps the runner's aggregates and ast-grep version, from which `metadata` writes
    # ast_node_count and tool_versions.ast_grep: §4 neither counts nor runs `ast-grep --version` (v4.0.0 quality
    # gate run 1, skf-create-skill determinism-1)
    assert "uv run {extractionInventoryHelper} metadata --inventory \"{extraction_inventory}\"" in four
    assert "The helper writes every other field from the brief, the inventory," in four
    assert "Resolve `{ast_grep_version}`" not in four and "`aggregates.exports`" not in four
    # it runs `ast-grep --version` only when step 3 ran the recipes without the runner, which records none
    assert "add `ast_grep_version`, what `ast-grep --version` prints" in four
    helper = " ".join(_read(INVENTORY).split())
    assert ("ast_node_count and tool_versions.ast_grep, only when ast-grep ran: when the runner ran it "
            "(extraction_rules.ast_grep_version is set), the runner's aggregates.exports and that version") in helper
    assert "tool_versions.ast_grep is null when ast-grep did not run, and ast_node_count left out" in helper


def test_a_hand_count_counts_each_name_once_in_effective_denominator() -> None:
    """#746: since #734 the runner counts `exports_public_api` by (name, file)
    and `effective_denominator` by name, as Test Skill's sets of names count
    it, so a name the entry points pass on from two files (a namespace member
    named like another public name) or in two languages is 2 in the first and
    1 in the second. compile.md §4 said "each member by its own file" and
    entry-points-by-hand.md gave only the per-file rule, so a hand count could
    store one more per extra file than Test Skill re-derives (66.67 for a
    fully documented skill, 21 for cognee's 20 baml_client names).
    extract.md §4b's by-eye names took no unit either, and the runner help's
    limit on "from two files" holds on both lines."""
    # the unit is skf-extract-public-api.py's (test-skf-extract-public-api.py pins it for a runner count and a
    # hand count), so compile §4 no longer restates it
    bullet = _slice(_section(COMPILE, "4"), "  - `effective_denominator` (**optional**", "\n")
    assert "each member by its own file" not in bullet and "count it by the same unit" not in bullet
    # v4.0.0 quality gate run 1 (create-skill determinism-2): a hand count is the runner's too. The hand-count
    # file finds the names and sends them to `--mode denominator`, and §4b's by-eye names join the runner's there
    by_hand = " ".join(_read(SHARED_REFS / "entry-points-by-hand.md").split())
    assert ("`{extractPublicApiHelper}`'s `--mode denominator` lists the files in scope, counts the public names "
            "you find, diffs them with the exports extraction found and decides whether to store "
            "`effective_denominator`, by the runner's own rules: no list, count or diff is made by hand.") in by_hand
    assert ("stands for the names its module passes on: give it its `members`, each at its own file.") in by_hand
    # v4.0.0 quality gate run 1 review: the entry points are diffed with the exports by the script too
    for gone in ("then count `exports_public_api`", "counts once in compile.md §4's `effective_denominator`",
                 "Compare against AST results", "An extracted export no entry point exports is internal"):
        assert gone not in by_hand, gone
    assert ("Its `entry_point_diff` replaces a compare by eye: trace each `extraction_gaps` name (re-export "
            "protocol), and send each `internal` export with `\"internal\": true`") in by_hand
    by_eye = _slice(_section(EXTRACT, "4b"), "Files you read by eye because no recipe reads their language", "\n")
    assert ("count their entry points' names by steps 2 to 4 of `{entryPointsByHandData}`, with `--extraction "
            "\"{extraction_json}\"` (its names join them, each once), and send the `counts` its call writes with "
            "§5's `set`.") in by_eye
    assert "add their names to the counts" not in by_eye
    for text in (bullet, by_hand, by_eye):
        assert "\u2014" not in text and "\u2013" not in text


def test_compile_stores_the_count_the_script_decides_to_store() -> None:
    """v4.0.0 quality gate run 1 (update-skill determinism-2): compile §4 restated nine fixes of one decision
    (#724's basis globs, #730's tier A over a curated include, #743's arm (b) excludes, #744's incomplete run,
    the arms and the reference-app carve-out). skf-extract-public-api.py makes it with the count, and
    test-skf-extract-public-api.py pins each fix; compile §4 reads `store` and keeps the one judgment, the
    brief's `scope.notes`."""
    four = _section(COMPILE, "4")
    bullet = _slice(four, "  - `effective_denominator` (**optional**", "\n")
    for token in ("`counts.effective_denominator`, only when `counts.effective_denominator_decision.store` is true "
                  "and the brief's `scope.notes` documents the stratification strategy",
                  "`skf-extract-public-api.py` decides `store` with the count (the recipe runner, or "
                  "`--mode denominator` for names counted without its diff). Otherwise omit it from the payload"):
        assert token in bullet, token
    # v4.0.0 quality gate run 1 review (leanness-4): the brief-author advice and the narrated `reason` no step
    # reads are cut too
    for gone in ("Include it when ALL of the following hold:", "    2. `scope.type` is not",
                 "the globs `counts.effective_denominator_basis` names", "Under arm (b)",
                 "**Reference-app carve-out:**", "**Incomplete-run carve-out:**", "(the resolved include list",
                 "judge the list its count used", "gets `no-arm`", "its `reason` names the condition that fails"):
        assert gone not in four, gone
    assert "\u2014" not in bullet and "\u2013" not in bullet
    # the files that cited the conditions by number cite the decision
    # #1147: the reference-app carve-out moved into the override file compile §2 loads for that shape
    for path in (REFS / "assembly-reference-app.md", SHARED_REFS / "skill-sections.md"):
        text = _read(path)
        assert "condition 1" not in text and "emit-conditions" not in text, path.name
        assert "effective_denominator_decision" in text, path.name


def test_an_exclude_narrowed_include_counts_what_a_curated_include_counts(tmp_path: Path) -> None:
    """#743: the premise of the arm (b) rule, on the documented runner call,
    with the decision the runner makes on it. `src/**` less `src/core/**` counts the 2 names of
    `src/utils/a.ts` over 2 files under `scope.include`, as the curated
    `src/utils/**` and `src/index.ts` do, and both list the names the
    exclude leaves out under `outside_scope`; `src/**` alone, or less a test
    file that defines no public name, counts the whole package, 5 over 3
    files, and lists none. A tier A `src/**` over the narrowed include counts
    the same 2, and an exclude with no `scope.include` counts every file's. A
    curated tier A `src/utils/**` over `src/**` less a test file counts 2
    under `tier_a_include` and lists none: it passes on its own globs, which
    the arm (b) rule leaves as they were."""
    if not _pinned_ast_grep():
        pytest.skip("no ast-grep of the version package.json pins")
    head = "name: demo\nlanguage: typescript\nscope:\n  type: specific-modules\n"
    test_file = {"src/utils/a.test.ts": 'import { ua } from "./a";\nua();\n'}
    briefs = {"exclude": ("  include: ['src/**']\n  exclude: ['src/core/**']\n", {}),
              "curated": ("  include: ['src/utils/**', 'src/index.ts']\n", {}),
              "whole": ("  include: ['src/**']\n", {}),
              "tests": ("  include: ['src/**']\n  exclude: ['src/**/*.test.ts']\n", test_file),
              "tier_a": ("  include: ['src/**']\n  exclude: ['src/core/**']\n  tier_a_include: ['src/**']\n", {}),
              "no_include": ("  exclude: ['src/core/**']\n", {}),
              "tier_a_curated": ("  include: ['src/**']\n  exclude: ['src/**/*.test.ts']\n"
                                 "  tier_a_include: ['src/utils/**']\n", test_file)}
    counts, outside = {}, {}
    for label, (scope, extra) in briefs.items():
        tree = {**WIDE_TIER_A_TREE, **extra, "brief/skill-brief.yaml": head + scope}
        out = _runner_output(tmp_path / label, tree)
        assert (out["status"], out["warnings"], out["arms"]["specific_modules"]) == ("ok", [], True), label
        counts[label] = out["counts"]
        outside[label] = [(item["name"], item["file"]) for item in out["entry_point_diff"]["outside_scope"]]
    stored = {"store": True, "reason": "curated-subset"}
    assert counts["exclude"] == counts["curated"] == {
        "exports_public_api": 5, "exports_internal": 0, "effective_denominator": 2,
        "effective_denominator_basis": "scope.include", "denominator_files": 2, "curated_subset": True,
        "effective_denominator_decision": stored}
    assert outside["exclude"] == outside["curated"] == [("ca", "src/core/b.ts"), ("cb", "src/core/b.ts"),
                                                         ("cc", "src/core/b.ts")]
    assert counts["whole"] == counts["tests"] == {
        **counts["curated"], "effective_denominator": 5, "denominator_files": 3, "curated_subset": False,
        "effective_denominator_decision": {"store": False, "reason": "not-curated"}}
    assert outside["whole"] == outside["tests"] == []
    assert (counts["tier_a"]["effective_denominator"], counts["tier_a"]["effective_denominator_basis"]) == (
        2, "tier_a_include")
    assert counts["tier_a"]["effective_denominator_decision"] == stored
    assert counts["no_include"]["effective_denominator_basis"] == "all-files"
    assert counts["no_include"]["effective_denominator_decision"] == {"store": False, "reason": "all-files"}
    assert counts["tier_a_curated"] == {**counts["curated"], "effective_denominator_basis": "tier_a_include",
                                        "denominator_files": 1}
    assert outside["tier_a_curated"] == []


def test_an_incomplete_run_count_is_left_out() -> None:
    """#744: since #712 a tier A list that counts no public name falls back
    to `scope.include`, but only on a run that read every file. A run still
    `incomplete` after the protocol's second run keeps the `tier_a_include`
    basis and its count (0 for such a list; cognee v1.6.2 gives 0 where the
    complete run counts 68), and a failed barrel scan reads as empty, so any
    count such a run gives can be wrong: Test Skill reported a stored 0 as a
    Medium `metadata-drift` gap. The runner's decision leaves it out for that
    run (`incomplete-run`, test-skf-extract-public-api.py pins the run), and
    compile §4 reads the decision."""
    decision = RUNNER_MOD.effective_denominator_decision(
        {"monorepo": True, "specific_modules": False, "multi_subpath_exports": False}, "specific-modules",
        "tier_a_include", True, 68, True)
    assert decision == {"store": False, "reason": "incomplete-run"}
    assert "`counts.effective_denominator_decision.store` is true" in _section(COMPILE, "4")
    # the protocol's second run, the one whose result the decision reads
    assert "run the step's command once more, and when it is still incomplete" in _read(PATTERNS)
    # the inventory still warns once for each errors[] item, whatever its reason
    inventory = _module("skf_create_extraction_inventory", INVENTORY)
    item = {"files": 4, "first_file": "pkg/__init__.py", "detail": "exit 1: killed", "unread": ["pkg/__init__.py"]}
    for reason in ("ast-grep-error", "ast-grep-timeout", "time-limit"):
        (line,) = inventory.runner_warnings({"errors": [dict(item, reason=reason)]})
        assert line.startswith("ast-grep did not finish on "), line


# --------------------------------------------------------------------------
# The relabel rule: one home, looked up through kind-at
# --------------------------------------------------------------------------


def test_relabel_rule_is_written_once() -> None:
    for sentence in RELABEL_RULE:
        homes = [path.name for path in sorted([*REFS.rglob("*.md"), *SHARED_REFS.glob("*.md")])
                 if sentence in _read(path)]
        assert homes == ["relabel-rule.md"], (sentence, homes)
    # extraction-patterns.md keeps the section every pointer names, and it names the rule's file
    pointer_section = _slice(_read(PATTERNS), "\n## Relabel Rule\n", "\n---\n")
    assert _read(PATTERNS).count("\n## Relabel Rule\n") == 1
    assert "is in `relabel-rule.md`, beside this file" in pointer_section
    assert "kind-at" not in pointer_section and RELABEL.is_file()
    # the readers load the rule's file itself, never the patterns file for a pointer to it
    pointer = "relabel it by the Relabel Rule in `{relabelRuleData}`"
    assert pointer in _section(COMPILE, "4") and pointer in _section(VALIDATE, "7")
    assert "the Relabel Rule in `{relabelRuleData}` gives" in _section(VALIDATE, "7a")
    for path in (COMPILE, VALIDATE):
        assert _frontmatter(_read(path))["relabelRuleData"] == "shared/references/relabel-rule.md", path.name
        assert "Relabel Rule in `{extractionPatternsData}`" not in _read(path), path.name
    for path in (EXTRACT, COMPILE, VALIDATE):
        text = _read(path)
        frontmatter = _frontmatter(text)
        # one binding, a path `kind-at` can read from {project-root}
        assert "extractionPatternsData" not in frontmatter, path.name
        assert frontmatter["extractionPatternsDataHelper"] == PATTERNS_PATH, path.name
        assert "{project-root}/skills/bmod-skf/scripts/" not in text, path.name
        assert _in_checkout(PATTERNS_PATH).resolve() == PATTERNS.resolve()
        assert "run the ast-grep recipes for its language" not in text, path.name


BY_HAND = SHARED_REFS / "extraction-patterns-by-hand.md"
# #600: extract §1 reads extraction-patterns.md on every source run, up to this
# heading; what follows serves only a run without the recipe runner.
CUT = "## Running the Recipes Without the Runner"
# The whole file stays under the 9,000-token budget of a single-purpose
# reference (tiktoken cl100k_base) and what every run reads under the 4,500 of
# a multi-branch one: about 4 characters a token, so 36,000 characters stand in
# for the first here. For the second, the measured ratio sets the stand-in:
# at #1332, after the Forge+ and Deep tiers were folded into Forge's, the part
# every run reads was 18,030 characters and 4,479 tokens, 4.025 characters a
# token, so 4,500 tokens are about 18,115 characters, rounded down to 18,100.
# (The 18,650 it replaced, 4 characters a token plus allowances for #1146 and
# the shared/references/ move, let the part reach 4,613 tokens.) A part that
# grows past it is measured again.
PATTERNS_CHAR_BUDGET = 36_000
EVERY_RUN_CHAR_BUDGET = 18_100


def test_the_patterns_file_keeps_only_what_every_run_reads() -> None:
    """#600 carve: the recipes (which the runner's data file mirrors and
    `kind-at` reads) and Known Limitations #4 and #11 stay; each recipe's
    notes, the shape table and the other limitations load only when the
    runner cannot run, and the relabel rule only on a label violation.
    Every run reads the file only up to the cut: the decision tree, the
    CLI streaming template, the line-number rule and the recipe fences come
    after it, and only a run without the runner reads on."""
    patterns = _read(PATTERNS)
    assert len(patterns) < PATTERNS_CHAR_BUDGET, len(patterns)
    assert patterns.count(f"\n{CUT}\n") == 1
    every_run, by_hand_run = patterns.split(f"\n{CUT}\n")
    assert len(every_run) < EVERY_RUN_CHAR_BUDGET, len(every_run)
    for part in ("### Decision Tree", "### CLI Streaming Fallback", "**Line numbers are 0-based in ast-grep JSON**",
                 "### YAML Rule Recipes by Language", "### Component Library YAML Rule Recipes", "```yaml"):
        assert part in by_hand_run and part not in every_run, part
    for part in ("### Recipe Runner", "### When the Runner Cannot Run", "### Known ast-grep Limitations",
                 "\n## Relabel Rule\n"):
        assert part in every_run, part
    # the head cap the runner applies is in the Recipe Runner, read on every run
    assert "keeps at most 200 matches, or at Forge+ and Deep 500 for" in _slice(every_run, "### Recipe Runner", "### When")
    cannot_run = _cannot_run()
    assert ("first load `extraction-patterns-by-hand.md`, beside this file, completely: it holds each recipe's "
            "notes and the limitations of patterns run by hand") in cannot_run
    loads = [line for line in patterns.splitlines() if "load `extraction-patterns-by-hand.md`" in line]
    assert loads and all(line in cannot_run for line in loads), "the by-hand file loads on that branch only"
    hand = _read(BY_HAND)
    assert "```yaml" not in hand, "every recipe stays in extraction-patterns.md"
    for note in ("**Language selection:**", "**JS/TS Pattern Merging:**", "**Vue note:**", "| Export shape |",
                 "\n7. **Python class patterns", "\n10. **Generic class declarations"):
        assert note in hand and note not in patterns, note
    limitations = _slice(patterns, "### Known ast-grep Limitations", "### Re-Export Tracing")
    assert "\n4. **Fallback protocol:**" in limitations and "\n11. **Forms the recipes deliberately" in limitations
    # #4 is the by-hand run's fallback, #11 every run's, and neither file says otherwise
    assert "Limitation #11 applies to every run" in limitations and "#4 is the fallback of a recipe run by hand" in limitations
    assert "#4, the `find_code` fallback of a recipe run by hand" in hand
    for text in (patterns, hand):
        assert "#4 and #11 apply to every run" not in text
    # the by-hand notes point at the recipes where they are, and say each thing once
    assert "forms below" not in hand and "form below" not in hand and "Limitation #4 is in" not in hand
    assert hand.count("never reports the kind") == 1
    relabel = _slice(patterns, "\n## Relabel Rule\n", "\n---\n")
    assert "which create-skill's compile.md §4 and validate.md §7 and §7a load themselves" in relabel
    assert "load it when another reader, such as update-skill's write.md, meets a" in relabel
    # the qmd CLI forms enrich.md runs, never a subcommand qmd lacks
    assert "`qmd search` / `qmd vsearch`" in patterns and "vector-search" not in patterns + hand


def test_relabel_rule_looks_the_kind_up_with_kind_at() -> None:
    rule = _read(RELABEL)
    call = _call(rule, KIND_AT_CALL)
    assert call == ('uv run {verifyProvenanceCompletenessHelper} kind-at --source-root "{source_root}" '
                    '--provenance "<staging-skill-dir>/provenance-map.json" --entry <i> '
                    '--recipes "{extractionPatternsData}"')
    words = _fill(call.replace("<staging-skill-dir>", "staged").replace("<i>", "3"),
                  {"verifyProvenanceCompletenessHelper": "v.py", "source_root": "src",
                   "extractionPatternsData": "p.md"})
    _parses(VERIFIER_MOD._build_parser(), words)
    assert "record the `kind` it prints when `status` is `found`" in rule and "never invent a kind" in rule
    # both steps that follow the rule resolve the verifier it calls, where they relabel
    for path, number in ((COMPILE, "4"), (VALIDATE, "7")):
        assert _frontmatter(_read(path))["verifyProvenanceCompletenessHelper"] == VERIFIER_PATH, path.name
        assert RESOLVE_VERIFIER in _section(path, number), path.name
    # §7a resolves the verifier for its `verify` and `fix` where it runs them (#1147: no frontmatter comment)
    assert ("Use `{verifyProvenanceCompletenessHelper}` (SKF's `skf-verify-provenance-completeness.py` helper "
            "under the module root). If it is missing, record `Provenance lines: not run: verifier missing`") in (
        _section(VALIDATE, "7a"))


# --------------------------------------------------------------------------
# validate §7a: verify writes its JSON, fix repairs, the prose triages
# --------------------------------------------------------------------------


def _section_7a() -> str:
    return _section(VALIDATE, "7a")


def test_validate_7a_fixes_through_the_verifier() -> None:
    seven_a = _section_7a()
    verify = _call(seven_a, VERIFY_CALL)
    fix = _call(seven_a, FIX_CALL)
    assert verify.endswith('--check-node-kinds -o "{verify_json}"'), verify
    assert fix == ('uv run {verifyProvenanceCompletenessHelper} fix --verify "{verify_json}" '
                   '--provenance "<staging-skill-dir>/provenance-map.json" --skill-dir "<staging-skill-dir>"')
    parser = VERIFIER_MOD._build_parser()
    values = {"verifyProvenanceCompletenessHelper": "v.py", "source_root": "src", "verify_json": "v.json",
              "staging-skill-dir": "stage"}
    for call in (verify, fix):
        _parses(parser, _fill(call, values))
    assert _binding(seven_a, "verify_json") == STAGE + "{skill-name}.verify.json"
    # the block that both runs use first removes the JSON an earlier run (or the first run) left
    block = _block(seven_a, VERIFY_CALL)
    assert block[0] == RM_VERIFY and block[1] == verify, block
    assert ("A JSON at `{verify_json}` after the call is this run's: read it, not the exit code (exit 1 means "
            "findings). When no JSON is there after the call") in seven_a
    assert "If that second run leaves no JSON at `{verify_json}`" in seven_a
    assert "Exit 2 writes no JSON" not in seven_a and "If that second run exits 2" not in seven_a
    # step 7 promotes the staged files byte for byte: no in-context copy to keep in step
    assert "in-context copy" not in seven_a and "step 7 writes from" not in seven_a
    for by_hand in ("Plan every move before making any", "A range citation shifts both ends",
                    "change its prefix to `expected_prefix`", "run the recipes `{extractionPatternsData}` gives",
                    "or a clone that is already deleted", "--no-line-moves"):
        assert by_hand not in seven_a, by_hand
    kinds = _slice(seven_a, "2. **Node kinds.**", "\n")
    assert "the node kind the Relabel Rule in `{relabelRuleData}` gives" in kinds
    assert "never change `extraction_method` to clear the finding" in kinds
    # item 1's fix may have moved the line, so the entry is confirmed without it and looked up where it is now
    assert ("(its `export_name` and `source_file` confirm it; item 1's `fix` may have moved its `source_line`)"
            in kinds)
    assert "its `kind-at` lookup at the entry's current `source_line`" in kinds


def test_validate_7a_triages_every_warn_fix_leaves() -> None:
    whys = set(re.findall(r'why\s*=\s*"([a-z-]+)"', _read(VERIFIER)))
    # create-skill never passes --no-line-moves, so no line move is skipped
    assert "line-moves-skipped" in whys and "no-definition-line" in whys
    triage = _slice(_section_7a(), "Fix nothing else, and triage what is left:", "Record the result")
    named = set(re.findall(r"`([a-z-]+)`", triage))
    assert whys - {"line-moves-skipped"} <= named, sorted(whys - named)
    assert "A `left_as_warn[]` item whose `why` is `no-definition-line` is unverified, not gone" in triage


def _staged_skill(root: Path) -> Path:
    """A staged skill whose map cites a decorator line and whose SKILL.md
    gives an ast-grep entry an [SRC:] prefix."""
    files = {
        "src/api.py": "@decorator\ndef search(q):\n    return q\n\n\ndef fetch(url):\n    return url\n",
        "_bmad-output/.skf-stage/mylib/SKILL.md": (
            "---\nname: mylib\ndescription: Search things. Use when searching.\n---\n\n# mylib\n\n"
            "- `search(q)` [SRC:src/api.py:L1]\n- `fetch(url)` [AST:src/api.py:L6]\n"),
        "_bmad-output/.skf-stage/mylib/references/api.md": "# API\n\n`search(q)` returns q [AST:src/api.py:L1-3].\n",
        "_bmad-output/.skf-stage/mylib/metadata.json": json.dumps(
            {"name": "mylib", "scope_type": "full-library", "exports": ["search", "fetch"],
             "generated_by": "create-skill"}),
        "_bmad-output/.skf-stage/mylib/provenance-map.json": json.dumps({"skill_name": "mylib", "entries": [
            {"export_name": name, "export_type": "function", "source_file": "src/api.py", "source_line": line,
             "confidence": "T1", "extraction_method": "ast-grep", "ast_node_type": "function_definition",
             "signature_source": "T1"} for name, line in (("search", 1), ("fetch", 6))]}, indent=2),
    }
    for rel, text in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        # bytes, so the files keep their LF line ends on Windows too
        (root / rel).write_bytes(text.encode("utf-8"))
    return root / "_bmad-output" / ".skf-stage" / "mylib"


def test_documented_verify_and_fix_repair_a_staged_skill(tmp_path: Path) -> None:
    stage = _staged_skill(tmp_path)
    seven_a = _section_7a()
    verify_json = _binding(seven_a, "verify_json").replace("{project-root}", tmp_path.as_posix())
    values = {"verifyProvenanceCompletenessHelper": "v.py", "source_root": tmp_path.as_posix(),
              "staging-skill-dir": stage.as_posix(), "verify_json": verify_json.replace("{skill-name}", "mylib")}
    # an earlier run's JSON, which the documented block removes before the call
    Path(values["verify_json"]).write_bytes(b'{"status": "pass", "stale": [], "citations": []}\n')
    rm = _call(seven_a, "rm -f ")
    verify = _fill(_call(seven_a, VERIFY_CALL), values)
    _rm(rm, values)
    first = _run(verify, VERIFIER, tmp_path)
    assert first.returncode == 1 and first.stdout == "", first.stderr
    found = json.loads(Path(values["verify_json"]).read_text(encoding="utf-8"))
    assert [(s["export_name"], s["definition_lines"]) for s in found["stale"]] == [("search", [2])]
    assert [c["expected_prefix"] for c in found["citations"]] == ["AST"]
    fixed = _run(_fill(_call(seven_a, FIX_CALL), values), VERIFIER, tmp_path)
    assert fixed.returncode == 0, fixed.stderr
    result = json.loads(fixed.stdout)
    assert result["summary"] == {"citation_prefixes_fixed": 1, "source_lines_moved": 1, "citations_moved": 2,
                                 "left_as_warn_count": 0}
    assert {Path(p).name for p in result["files_written"]} == {"SKILL.md", "api.md", "provenance-map.json"}
    assert "- `search(q)` [AST:src/api.py:L2]\n" in (stage / "SKILL.md").read_text(encoding="utf-8")
    assert "[AST:src/api.py:L2-4]" in (stage / "references" / "api.md").read_text(encoding="utf-8")
    _rm(rm, values)
    second = _run(verify, VERIFIER, tmp_path)
    assert second.returncode == 0, second.stderr
    again = json.loads(Path(values["verify_json"]).read_text(encoding="utf-8"))
    assert (again["status"], again["stale"], again["citations"]) == ("pass", [], [])


# --------------------------------------------------------------------------
# The CLI streaming template's fnmatch, beside the Files in scope rule
# --------------------------------------------------------------------------


def test_cli_template_says_where_fnmatch_differs() -> None:
    """The fallback template filters with fnmatch, whose `**/x` needs a
    folder: the template's note says to list x as well, and that holds."""
    note = ("# fnmatch is not the Files in scope rule above: its `*` also crosses `/`, and `**/x`\n"
            "# needs a folder before x, so add x too for a top-level file ('test_*' beside '**/test_*').")
    assert note in _read(PATTERNS)
    assert not fnmatch.fnmatch("test_x.py", "**/test_*") and fnmatch.fnmatch("test_x.py", "test_*")
    assert fnmatch.fnmatch("pkg/deep/test_x.py", "**/test_*") and fnmatch.fnmatch("pkg/deep/x.py", "*.py")


# --------------------------------------------------------------------------
# Real ast-grep runs: the documented runner and kind-at calls
# --------------------------------------------------------------------------


# Which ast-grep the real runs expect: package.json's test:python pin, or
# ast-grep's minimum under SKF_AST_GREP_AT_MINIMUM=1 (test/ast_grep_pin.py).
_AST_GREP_PIN_SPEC = importlib.util.spec_from_file_location("ast_grep_pin", REPO_ROOT / "test" / "ast_grep_pin.py")
AST_GREP_PIN = importlib.util.module_from_spec(_AST_GREP_PIN_SPEC)
_AST_GREP_PIN_SPEC.loader.exec_module(AST_GREP_PIN)


def _pinned_ast_grep() -> bool:
    """True when the ast-grep on PATH is the version the real runs use."""
    return AST_GREP_PIN.binary() is not None


needs_ast_grep = pytest.mark.skipif(not _pinned_ast_grep(), reason="no ast-grep of the version package.json pins")

SOURCE_TREE = {
    "src/pkg/__init__.py": 'from .core import alpha, Beta\n\n__all__ = ["alpha", "Beta"]\n',
    "src/pkg/core.py": ("def alpha(x):\n    return x\n\n\nclass Beta:\n    def method(self):\n        pass\n\n\n"
                        "def _hidden():\n    pass\n\n\ndef helper():\n    pass\n"),
    "src/pkg/tests/test_core.py": "def test_alpha():\n    pass\n",
    "test_x.py": "def test_top():\n    pass\n",
    "brief/skill-brief.yaml": ("name: demo\nlanguage: python\nscope:\n  type: full-library\n"
                               "  include: ['**/*.py']\n  exclude: ['**/test_*']\n"),
}


CAPPED_TREE = {
    "src/pkg/__init__.py": 'from .core import first, second\n\n__all__ = ["first", "second"]\n',
    "src/pkg/core.py": "def first():\n    pass\n\n\ndef second():\n    pass\n",
    "brief/skill-brief.yaml": "name: demo\nlanguage: python\nscope:\n  type: full-library\n  include: ['**/*.py']\n",
}


JAVA_TREE = {
    "src/main/java/com/acme/Widget.java": ("package com.acme;\n\npublic class Widget {\n"
                                           "    public void run() {}\n}\n"),
    "brief/skill-brief.yaml": ("name: demo\nlanguage: java\nscope:\n  type: full-library\n"
                               "  include: ['src/**/*.java']\n"),
}


WIDE_TIER_A_TREE = {
    "package.json": '{"name": "demo", "version": "1.0.0", "main": "src/index.ts"}\n',
    "src/index.ts": 'export * from "./utils/a";\nexport * from "./core/b";\n',
    "src/utils/a.ts": "export function ua() {}\nexport function ub() {}\n",
    "src/core/b.ts": "export function ca() {}\nexport function cb() {}\nexport function cc() {}\n",
}


def _runner_output(tmp_path: Path, tree: dict[str, str] = SOURCE_TREE, extra: tuple[str, ...] = ()) -> dict:
    """The documented runner block over `tree`, run as extract §4 gives it
    (with `extra` arguments after the runner call)."""
    root = tmp_path / "source"
    for rel, text in tree.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_bytes(text.encode("utf-8"))
    four = _section(EXTRACT, "4")
    out = _extraction_json().replace("{project-root}", tmp_path.as_posix())
    out = out.replace("{skill-name}", "demo")
    # the folder the documented `mkdir -p` makes, and nothing more
    mkdir = _fill(_call(four, "mkdir -p "), {"project-root": tmp_path.as_posix()})
    assert not Path(mkdir[2]).exists()
    Path(mkdir[2]).mkdir(parents=True)
    _rm(_call(four, "rm -f "), {"extraction_json": out})
    words = _fill(_call(four, RUNNER_CALL), {
        "extractPublicApiHelper": "runner.py", "source_root": root.as_posix(),
        "brief_path": (root / "brief" / "skill-brief.yaml").as_posix(), "tier": "Forge", "extraction_json": out})
    result = _run([*words, *extra], RUNNER, tmp_path)
    assert result.returncode == 0, result.stderr
    return json.loads(Path(out).read_text(encoding="utf-8"))


def _tree_at(root: Path, tree: dict[str, str]) -> Path:
    for rel, text in tree.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_bytes(text.encode("utf-8"))
    return root


def _scope_facts(tmp_path: Path, root: Path, brief: str | None = "brief/skill-brief.yaml",
                 flags: tuple[str, ...] = ()) -> subprocess.CompletedProcess:
    """Run step 1 of entry-points-by-hand.md as written, with create-skill's bindings, into a stage folder that
    does not exist yet (the call creates it): `brief` None runs it with no --brief, `flags` in its place."""
    by_hand = _read(SHARED_REFS / "entry-points-by-hand.md")
    assert ("`<the brief>` and `<the JSON>` are create-skill's `{brief_path}` and `{scope_json}` "
            "(`{project-root}/_bmad-output/.skf-stage/{skill-name}.scope.json`)") in " ".join(by_hand.split())
    out = tmp_path / "_bmad-output" / ".skf-stage" / "demo.scope.json"
    rm, call = _block(by_hand, "echo ")
    _rm(rm.replace('"<the JSON>"', '"{scope_json}"'), {"scope_json": out.as_posix()})
    echo, _, command = call.partition(" | ")
    assert shlex.split(echo) == ["echo", "{}"]
    assert '[--brief "<the brief>"]' in command and '-o "<the JSON>"' in command
    brief_flag = f'--brief "{(root / brief).as_posix()}"' if brief else " ".join(shlex.quote(f) for f in flags)
    command = command.replace('[--brief "<the brief>"]', brief_flag).replace('"<the JSON>"', '"{scope_json}"')
    words = _fill(command, {"extractPublicApiHelper": "runner.py", "source_root": root.as_posix(),
                            "scope_json": out.as_posix()})
    assert not out.parent.exists()
    return subprocess.run([sys.executable, str(RUNNER), *words[3:]], input="{}", capture_output=True,
                          text=True, encoding="utf-8", cwd=tmp_path, check=False)


def test_the_documented_scope_call_lists_the_files_in_scope(tmp_path: Path) -> None:
    """v4.0.0 quality gate run 1 (create-skill determinism-2): §2's call, step 1 of entry-points-by-hand.md, run
    as written over a local source, gives the filtered file list, the entry points and the arms, with no recipe
    run and no glob matched by eye. SOURCE_TREE's `**/*.py` less `**/test_*` keeps the package's two files."""
    root = _tree_at(tmp_path / "source", SOURCE_TREE)
    result = _scope_facts(tmp_path, root)
    assert result.returncode == 0, result.stderr
    facts = json.loads((tmp_path / "_bmad-output" / ".skf-stage" / "demo.scope.json").read_text(encoding="utf-8"))
    assert (facts["files_in_scope"], facts["files_in_scope_list"]) == (2, ["src/pkg/__init__.py", "src/pkg/core.py"])
    assert facts["files_without_recipes_list"] == []
    assert [entry["file"] for entry in facts["entry_points"]["files"]] == ["src/pkg/__init__.py"]
    assert facts["arms"]["monorepo"] is False


QUICK_JAVA_TREE = {
    "src/main/A.java": "public class A {}\n",
    "src/main/B.java": "public class B {}\n",
    "src/web/index.ts": "export function t(): void {}\n",
    "README.md": "# demo\n",
    "brief/skill-brief.yaml": "name: demo\nlanguage: java\nscope:\n  type: full-library\n  include: ['src/**']\n",
    "brief/mixed.yaml": "name: demo\nscope:\n  type: full-library\n  include: ['src/**']\n",
}


@pytest.mark.parametrize(("brief", "in_scope"), [
    ("brief/skill-brief.yaml", []), ("brief/mixed.yaml", ["src/web/index.ts"])], ids=["java", "ts-and-java"])
def test_the_scope_call_lists_the_files_no_recipe_reads(tmp_path: Path, brief: str, in_scope: list[str]) -> None:
    """v4.0.0 quality gate run 1 review (blocker): the Quick-tier Strategy reads a brief whose language no recipe
    reads, so §2's list holds those files too. A `language: java` brief gave an empty list; a brief with no
    language over TypeScript and Java listed the TypeScript file alone."""
    root = _tree_at(tmp_path / "source", QUICK_JAVA_TREE)
    result = _scope_facts(tmp_path, root, brief)
    assert result.returncode == 0, result.stderr
    facts = json.loads((tmp_path / "_bmad-output" / ".skf-stage" / "demo.scope.json").read_text(encoding="utf-8"))
    assert facts["files_in_scope_list"] == in_scope
    assert facts["files_without_recipes_list"] == ["src/main/A.java", "src/main/B.java"]
    assert facts["files_without_recipes"] == {".java": 2}
    strategy = _slice(_read(PATTERNS), "## Quick Tier (No AST)", "### Confidence")
    assert ("1. Files, entry points: step 3 §2's `files_in_scope_list`, `files_without_recipes_list`, "
            "`entry_points.files`") in strategy


def test_a_failed_scope_or_count_call_runs_once_more_then_halts(tmp_path: Path) -> None:
    """v4.0.0 quality gate run 1 review: the calls that replaced the by-hand list and counts had no failure
    branch, and a runner exit 2 on a brief it cannot read sent the run to a call that read the same brief. On
    exit 2 the call names its input in one `error:` line; run once more with the brief's scope as flags, and when
    it fails again or the helper is missing, the step halts: no count is made by hand."""
    tree = dict(SOURCE_TREE, **{"brief/skill-brief.yaml": "name: demo\nscope: [unclosed\n"})
    root = _tree_at(tmp_path / "source", tree)
    failed = _scope_facts(tmp_path, root)
    assert failed.returncode == 2 and failed.stdout == ""
    assert len(failed.stderr.splitlines()) == 1 and failed.stderr.startswith("error: brief ")
    again = _scope_facts(tmp_path, root, None, ("--include", "**/*.py", "--exclude", "**/test_*", "--scope-type",
                                                 "full-library", "--language", "python"))
    assert again.returncode == 0, again.stderr
    facts = json.loads((tmp_path / "_bmad-output" / ".skf-stage" / "demo.scope.json").read_text(encoding="utf-8"))
    assert facts["files_in_scope_list"] == ["src/pkg/__init__.py", "src/pkg/core.py"]
    step = _slice(" ".join(_read(SHARED_REFS / "entry-points-by-hand.md").split()), "4. **When a call fails:**",
                  "**A remote source with no local tree**")
    for token in ("on exit 2, show the stderr line that holds `error:` and run the call once more",
                  "with the brief's scope as `--include`, `--exclude`, `--tier-a-include`, `--scope-type` and "
                  "`--language` in place of `--brief` when it names the brief",
                  "When it fails again or writes no JSON, or `{extractPublicApiHelper}` is missing, no count "
                  "is made by hand: the step that loaded this file halts."):
        assert token in step, token
    two = _section(EXTRACT, "2")
    assert ("When a call of that file fails as its step 4 says, **HARD HALT** (exit code 4, `write-failed`, phase "
            "`extract`, or exit code 3, `helper-missing`, when the helper is missing)") in two


HAND_COUNT_TREE = {
    "pkg/__init__.py": 'from .a import x\nfrom . import sub\n\n__all__ = ["x", "sub"]\n',
    "pkg/a.py": "def x():\n    pass\n\n\ndef hidden():\n    pass\n",
    "pkg/sub.py": "def s():\n    pass\n",
    "brief/skill-brief.yaml": ("name: demo\nlanguage: python\nscope:\n  type: specific-modules\n"
                               "  include: ['pkg/**']\n  exclude: ['pkg/sub.py']\n  notes: tiered\n"),
}


def test_the_documented_hand_count_calls_run(tmp_path: Path) -> None:
    """v4.0.0 quality gate run 1 (create-skill determinism-2): entry-points-by-hand.md's two calls, run as
    written: quick mode gives each public name at the file that defines it, and denominator mode counts them
    with the names read by eye (the submodule `sub` as its member `s`) and decides, as the runner would: `s`
    is public but its file is excluded, so the count is 1 and the excluded file makes it a curated subset."""
    root = _tree_at(tmp_path / "source", HAND_COUNT_TREE)
    by_hand = " ".join(_read(SHARED_REFS / "entry-points-by-hand.md").split())
    quick = re.search(r"`(uv run \{extractPublicApiHelper\} --mode quick [^`]*)`", by_hand).group(1)
    assert 'write `{"manifest": null, "entry_files": [<each entry file of the package>]}` beside' in by_hand
    entries = tmp_path / "entries.json"
    entries.write_text(json.dumps({"manifest": None, "entry_files": ["pkg/__init__.py"]}), encoding="utf-8")
    words = _fill(quick.replace("<that file>", entries.as_posix()),
                  {"extractPublicApiHelper": "runner.py", "language": "python", "source_root": root.as_posix()})
    result = _run(words, RUNNER, tmp_path)
    assert result.returncode == 0, result.stderr
    quick_json = tmp_path / "quick-1.json"
    quick_json.write_text(result.stdout, encoding="utf-8")
    call = _call(_read(SHARED_REFS / "entry-points-by-hand.md"), "uv run {extractPublicApiHelper} --mode denominator")
    call = call.partition(" <<")[0]
    out = tmp_path / "denominator.json"
    for synopsis, value in (('[--brief "<the brief>"]', f'--brief "{(root / "brief" / "skill-brief.yaml").as_posix()}"'),
                            ('[--quick "<a quick JSON>"]...', f'--quick "{quick_json.as_posix()}"'),
                            ('[--extraction "<the runner\'s JSON>"] ', ""),
                            ('-o "<the JSON>"', f'-o "{out.as_posix()}"')):
        assert synopsis in call, synopsis
        call = call.replace(synopsis, value)
    words = _fill(call, {"extractPublicApiHelper": "runner.py", "source_root": root.as_posix()})
    payload = {"public": [{"name": "sub", "file": "pkg/sub.py", "language": "python",
                           "members": [{"name": "s", "file": "pkg/sub.py"}]}],
               "exports": [{"name": name, "file": file, "language": "python"}
                           for name, file in (("x", "pkg/a.py"), ("hidden", "pkg/a.py"), ("s", "pkg/sub.py"))]}
    result = subprocess.run([sys.executable, str(RUNNER), *words[3:]], input=json.dumps(payload),
                            capture_output=True, text=True, encoding="utf-8", cwd=tmp_path, check=False)
    assert result.returncode == 0, result.stderr
    written = json.loads(out.read_text(encoding="utf-8"))
    assert written["counts"] == {
        "exports_public_api": 2, "exports_internal": 1, "effective_denominator": 1,
        "effective_denominator_basis": "scope.include", "denominator_files": 2, "curated_subset": True,
        "effective_denominator_decision": {"store": True, "reason": "curated-subset"}}
    # v4.0.0 quality gate run 1 review: the diff the hand-count file compared by eye
    assert written["entry_point_diff"] == {
        "public": [{"name": "s", "language": "python", "file": "pkg/sub.py"},
                   {"name": "x", "language": "python", "file": "pkg/a.py"}],
        "other_definitions": [],
        "internal": [{"name": "hidden", "language": "python", "file": "pkg/a.py"}],
        "extraction_gaps": []}


def _resolve(data: dict, path: str) -> None:
    """Assert that the dotted `path` (a `[]` part is a list) names a field of `data`."""
    node: object = data
    for part in path.split("."):
        key = part.removesuffix("[]")
        assert isinstance(node, dict) and key in node, f"{path}: no {key!r}"
        node = node[key]
        if part.endswith("[]"):
            assert isinstance(node, list), f"{path}: {key!r} is not a list"
            if not node:
                return
            node = node[0]


@needs_ast_grep
def test_documented_runner_call_extracts_the_scope(tmp_path: Path) -> None:
    out = _runner_output(tmp_path)
    # `**/test_*` drops the top-level test_x.py and the nested test file
    assert (out["status"], out["files_in_scope"], out["truncated"]) == ("ok", 2, False)
    found = [(e["export_name"], e["source_file"], e["source_line"], e["citation"], e["ast_recipe"], e["ast_node_type"])
             for e in out["exports"]]
    assert found == [
        ("alpha", "src/pkg/core.py", 1, "[AST:src/pkg/core.py:L1]", "python-public-functions", "function_definition"),
        ("Beta", "src/pkg/core.py", 5, "[AST:src/pkg/core.py:L5]", "python-public-classes", "class_definition"),
        ("helper", "src/pkg/core.py", 14, "[AST:src/pkg/core.py:L14]", "python-public-functions",
         "function_definition")]
    diff = out["entry_point_diff"]
    assert sorted(item["name"] for item in diff["public"]) == ["Beta", "alpha"]
    assert [item["name"] for item in diff["internal"]] == ["helper"]
    assert (out["counts"]["exports_public_api"], out["counts"]["exports_internal"]) == (2, 1)


@needs_ast_grep
def test_documented_runner_call_reads_no_file_of_a_java_brief(tmp_path: Path) -> None:
    """The case When the Runner Cannot Run sends to source reading: the run
    says `status: ok` and exits 0, yet its empty `scope.languages` shows no
    recipe read the brief's language, and it found nothing."""
    out = _runner_output(tmp_path, JAVA_TREE)
    assert (out["status"], out["scope"]["languages"], out["files_in_scope"]) == ("ok", [], 0)
    assert out["files_without_recipes"] == {".java": 1}
    assert "no recipe reads java files" in out["warnings"]
    assert (out["exports"], out["counts"]["exports_public_api"]) == ([], 0)


@needs_ast_grep
def test_a_capped_public_name_comes_back_as_a_gap(tmp_path: Path) -> None:
    """extract §4's head-cap note: a public name past the cap is an
    extraction gap with its file and line, which §4b reads by eye."""
    out = _runner_output(tmp_path, CAPPED_TREE, ("--head-cap", "1"))
    assert out["truncated"] is True
    assert [r["id"] for r in out["recipes"] if r["truncated"]] == ["python-public-functions"]
    assert [e["export_name"] for e in out["exports"]] == ["first"]
    gaps = [(g["name"], g["file"], g["line"]) for g in out["entry_point_diff"]["extraction_gaps"]]
    assert gaps == [("second", "src/pkg/core.py", 5)]
    # the public API count does not shrink with the cap
    assert out["counts"]["exports_public_api"] == 2


@needs_ast_grep
def test_every_runner_field_the_prose_reads_is_in_its_json(tmp_path: Path) -> None:
    out = _runner_output(tmp_path)
    passages = [_section(EXTRACT, number) for number in ("2", "4", "4b", "5", "6")]
    passages.append(_section(COMPILE, "4"))
    patterns = _read(PATTERNS)
    passages.append(_slice(patterns, "### Recipe Runner", "### Known ast-grep Limitations"))
    # §2's list and the entry points of a run without the runner (its `no-ast-grep` JSON's too)
    passages.append(_read(SHARED_REFS / "entry-points-by-hand.md"))
    # `scope.*` names brief fields too (`scope.notes`), so the runner's `scope` is checked on its own
    named = {token for text in passages for token in TOKEN_RE.findall(text)
             if token.split(".")[0].removesuffix("[]") in out and not token.startswith("scope")}
    assert {"files_in_scope", "files_without_recipes", "truncated", "status",
            "counts.effective_denominator", "counts.effective_denominator_decision.store", "entry_points.unresolved",
            "entry_points.files", "ast_grep.version", "files_in_scope_list", "files_without_recipes_list"} <= named, \
        sorted(named)
    for token in sorted(named):
        _resolve(out, token)
    assert set(out["scope"]) >= {"include", "exclude", "tier_a_include", "type", "languages"}
    for name in ("public", "internal", "extraction_gaps", "outside_scope"):
        assert name in out["entry_point_diff"], name
    for name in ("exports_public_api", "exports_internal", "effective_denominator", "effective_denominator_basis"):
        assert name in out["counts"], name
    each_export = _slice(patterns, "- **Each export** is one name in one file, and gives", "\n")
    fields = set(re.findall(r"`([a-z_]+)`", each_export)) - {"kind"}
    assert fields and fields <= set(out["exports"][0]), sorted(fields - set(out["exports"][0]))
    assert {(e["confidence"], e["extraction_method"]) for e in out["exports"]} == {("T1", "ast-grep")}
    # the protocol dispatches on every status the runner documents, and on no other
    documented = re.search(r'"status": ([^,\n]+),', RUNNER_MOD.__doc__)
    assert documented, "the runner documents no status"
    statuses = _slice(patterns, "Act on its `status`, not its exit code:", "\n").split(":", 1)[1]
    assert set(re.findall(r"`([a-z-]+)`, ", statuses)) == set(re.findall(r'"([a-z-]+)"', documented.group(1)))


COMPONENT_TREE = {
    "components/ui/button.tsx": ("export interface ButtonProps {\n  variant?: string\n}\n\n"
                                 "export function Button(props: ButtonProps) {\n  return null\n}\n"),
    "components/ui/card.tsx": ("interface CardProps {\n  title: string\n}\n\n"
                               "const Card = (props: CardProps) => null\n\nexport { Card }\nexport type { CardProps }\n"),
}


@needs_ast_grep
def test_the_component_runner_json_seeds_the_inventory(tmp_path: Path) -> None:
    """The documented step 3d block, then §5's `init --mode component-library
    --extraction`: the inventory holds the runner's exports, counts and
    warnings as it wrote them, a Props interface takes its fields through
    `patch` (its JSDoc description included, which the Tier 2 Props table
    reads), and step 7's `rules` writes the component-library recipe set
    and the recipes the runner ran into extraction-rules.yaml. Then Phase
    4's documented Step 4 call sorts the runner's JSON, linking ButtonProps
    and CardProps by naming convention, and §5's documented `set` takes the
    payload it wrote (#1146)."""
    root = tmp_path / "source"
    for rel, text in COMPONENT_TREE.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_bytes(text.encode("utf-8"))
    scan_list = tmp_path / "kept.txt"
    scan_list.write_bytes("".join(f"{rel}\n" for rel in COMPONENT_TREE).encode("utf-8"))
    phase_4 = _phase_4()
    out = _extraction_json().replace("{project-root}", tmp_path.as_posix())
    out = out.replace("{skill-name}", "demo")
    Path(_fill(_call(phase_4, "mkdir -p "), {"project-root": tmp_path.as_posix()})[2]).mkdir(parents=True)
    _rm(_call(phase_4, "rm -f "), {"extraction_json": out})
    words = _fill(_call(phase_4, RUNNER_CALL), {
        "extractPublicApiHelper": "runner.py", "source_root": root.as_posix(), "scan_list": scan_list.as_posix(),
        "brief_file": (tmp_path / "brief.yaml").as_posix(), "tier": "Forge", "extraction_json": out})
    result = _run(words, RUNNER, tmp_path)
    assert result.returncode == 0, result.stderr
    runner = json.loads(Path(out).read_text(encoding="utf-8"))
    assert runner["recipe_set"] == "component-library" and runner["exports"], runner["status"]

    inventory = tmp_path / "_bmad-output" / ".skf-stage" / "demo.inventory.json"

    def _helper(*args: str, stdin: str | None = None) -> dict:
        proc = subprocess.run([sys.executable, str(INVENTORY), *args, "--inventory", str(inventory)], input=stdin,
                              capture_output=True, text=True, encoding="utf-8", cwd=tmp_path, check=False)
        assert proc.returncode == 0, proc.stderr
        return json.loads(proc.stdout)

    _helper("init", "--skill", "demo", "--mode", "component-library", "--tier", "Forge", "--extraction", out)
    data = json.loads(inventory.read_text(encoding="utf-8"))
    assert data["exports"] == runner["exports"]
    assert (data["counts"], data["arms"], data["files_scanned"]) == (runner["counts"], runner["arms"],
                                                                     runner["files_in_scope"])
    assert data["extraction_rules"]["recipe_set"] == "component-library"
    assert data["extraction_rules"]["recipes"] == [r["id"] for r in runner["recipes"]]
    props = next(e for e in data["exports"] if e["export_name"] == "ButtonProps")
    fields = [{"name": "variant", "type": "string", "default": None, "optional": True,
               "description": "The look of the button."}]
    patched = _helper("patch", stdin=json.dumps([{"export_name": "ButtonProps", "source_file": props["source_file"],
                                                  "params": fields}]))
    assert (patched["patched"], patched["unmatched"], patched["ambiguous"]) == (1, [], [])
    data = json.loads(inventory.read_text(encoding="utf-8"))
    assert next(e for e in data["exports"] if e["export_name"] == "ButtonProps")["params"] == fields
    rules_target = tmp_path / "extraction-rules.yaml"
    proc = subprocess.run([sys.executable, str(INVENTORY), "rules", "--inventory", str(inventory), "--language",
                           "typescript", "--target", str(rules_target)], capture_output=True, text=True,
                          encoding="utf-8", cwd=tmp_path, check=False)
    assert proc.returncode == 0, proc.stderr
    rules = yaml.safe_load(rules_target.read_text(encoding="utf-8"))
    assert (rules["extraction_mode"], rules["recipe_set"]) == ("component-library", "component-library")
    assert "react-props-interfaces" in rules["recipes"] and rules["ast_grep_version"]

    # #1146: Phase 4's Step 4 call sorts and links the runner's JSON, and §5's `set` takes its payload as written
    components_json = _binding(_section(EXTRACT, "2a"), "components_json").replace(
        "{project-root}", tmp_path.as_posix()).replace("{skill-name}", "demo")
    brief = tmp_path / "skill-brief.yaml"
    brief.write_bytes(b"name: demo\nscope:\n  type: component-library\n")
    scan = tmp_path / "scan"
    scan.mkdir()
    call = _call(phase_4, COMPONENTS_CALL)
    words, stdin, stdout = _redirects(_fill(_synopsis(call, {"--extraction"}), {
        "detectRegistryHelper": "detect.py", "extraction_json": out, "brief_file": brief.as_posix(),
        "demo_files_excluded": "0", "components_json": components_json, "component_scan": scan.as_posix()}))
    assert stdin is None and stdout == (scan / "components.json").as_posix()
    result = _run(words, DETECT_REGISTRY, tmp_path)
    assert result.returncode == 0, result.stderr
    sorted_out = json.loads(result.stdout)
    links = {link["props"]: (link["component"], link["link_method"]) for link in sorted_out["links"]}
    assert links == {"ButtonProps": ("Button", "naming-convention"), "CardProps": ("Card", "naming-convention")}
    assert sorted_out["stats_extra"] == {"components_registered": 0, "components_documented": 2,
                                         "props_interfaces_extracted": 2, "components_unique": 2,
                                         "demo_files_excluded": 0, "design_variants": {}}
    set_call = _call(_section(EXTRACT, "5"),
                     'uv run {extractionInventoryHelper} set --inventory "{extraction_inventory}" < ')
    words, stdin, stdout = _redirects(_fill(set_call, {"extractionInventoryHelper": "inventory.py",
                                                       "extraction_inventory": inventory.as_posix(),
                                                       "components_json": components_json}))
    assert stdin == components_json and stdout is None
    proc = subprocess.run([sys.executable, str(INVENTORY), *words[3:]], input=Path(stdin).read_text(encoding="utf-8"),
                          capture_output=True, text=True, encoding="utf-8", cwd=tmp_path, check=False)
    assert proc.returncode == 0, proc.stderr
    data = json.loads(inventory.read_text(encoding="utf-8"))
    assert (data["component_catalog"], data["component_stats"]) == ([], sorted_out["stats_extra"])


def _synopsis(command: str, keep: set[str]) -> str:
    """`command` with each `[--flag ...]` group kept, brackets dropped, when its flag is in `keep`, else removed."""
    return re.sub(r" ?\[(--[\w-]+)([^\]]*)\]", lambda m: f" {m.group(1)}{m.group(2)}" if m.group(1) in keep else "",
                  command)


def _redirects(words: list[str]) -> tuple[list[str], str | None, str | None]:
    """(the words before any redirect, the `<` file, the `>` file)."""
    files = {"<": None, ">": None}
    while len(words) >= 2 and words[-2] in files:
        files[words[-2]] = words[-1]
        words = words[:-2]
    return words, files["<"], files[">"]


def _co_import_tree(root: Path) -> None:
    """An npm tree: react imported by 2 files, react-dom by 1, clsx by 2, lodash by none."""
    files = {
        "package.json": '{"name": "demo", "version": "1.0.0", "dependencies": {"react": "^18", "react-dom": "^18", '
                        '"clsx": "^2", "lodash": "^4"}}\n',
        "src/a.tsx": 'import React from "react"\nimport clsx from "clsx"\n',
        "src/b.tsx": 'import { useState } from "react"\nimport { clsx } from "clsx"\n',
        "src/c.tsx": 'import { createRoot } from "react-dom/client"\n',
    }
    for rel, text in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_bytes(text.encode("utf-8"))


def _run_co_import_call(source_root: str, out: Path, excludes: tuple[str, ...] = ()) -> int:
    """Run §4's documented co-import pipe as the shell would: scan, its stdout into count, count's into the file,
    with a brief whose `scope.exclude` lists `excludes`."""
    call = _call(_section(EXTRACT, "4"), "uv run {scanManifestsHelper}")
    brief = out.with_name("skill-brief.yaml")
    brief.write_text("name: demo\nscope:\n  include: ['src/**']\n  exclude: " + json.dumps(list(excludes)) + "\n",
                     encoding="utf-8")
    scan_part, count_part = call.split(" | ")
    values = {"scanManifestsHelper": "scan.py", "countImportsHelper": "count.py", "source_root": source_root,
              "co_imports_json": out.as_posix(), "brief_path": brief.as_posix()}
    scan_words, _, _ = _redirects(_fill(scan_part, values))
    count_words, _, target = _redirects(_fill(count_part, values))
    assert target == out.as_posix()
    scan = subprocess.run([sys.executable, str(SCAN_MANIFESTS), *scan_words[3:]], capture_output=True, timeout=60,
                          check=False)
    out.write_bytes(b"")  # the shell's `>` creates the file before the command runs
    count = subprocess.run([sys.executable, str(COUNT_IMPORTS), *count_words[3:]], input=scan.stdout,
                           capture_output=True, timeout=60, check=False)
    out.write_bytes(count.stdout)
    return count.returncode


def test_the_documented_co_import_call_counts_on_module_boundaries(tmp_path: Path) -> None:
    """#1146 determinism-3, the I/O matrix's Co-imports row: §4's documented
    call over an npm tree counts react and clsx in 2 files each, react-dom in
    1 (never as react), lodash in none, and §5's rule keeps the two above
    the threshold, whose `set` the inventory takes."""
    root = tmp_path / "source"
    _co_import_tree(root)
    out = tmp_path / "demo.co-imports.json"
    assert _run_co_import_call(root.as_posix(), out) == 0
    counts = json.loads(out.read_text(encoding="utf-8"))
    by_name = {d["name"]: (d["file_count"], d["above_threshold"]) for d in counts["dependencies"]}
    assert by_name == {"clsx": (2, True), "react": (2, True), "react-dom": (1, False), "lodash": (0, False)}
    # §5: one {name, file_count, integration} per dependency above the threshold, in the file's order
    co_imports = [{"name": d["name"], "file_count": d["file_count"], "integration": None}
                  for d in counts["dependencies"] if d["above_threshold"]]
    assert co_imports == [{"name": "clsx", "file_count": 2, "integration": None},
                          {"name": "react", "file_count": 2, "integration": None}]
    inventory = tmp_path / "demo.inventory.json"
    for args, stdin in ((["init", "--skill", "demo", "--mode", "source", "--tier", "Forge"], None),
                        (["set"], json.dumps({"co_imports": co_imports})), (["summary"], None)):
        proc = subprocess.run([sys.executable, str(INVENTORY), *args, "--inventory", str(inventory)], input=stdin,
                              capture_output=True, text=True, encoding="utf-8", cwd=tmp_path, check=False)
        assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout)["counts"]["co_imports"] == 2


def test_the_co_import_call_leaves_out_what_the_brief_excludes(tmp_path: Path) -> None:
    """The I/O matrix's Co-import scope row: an `examples/` app declares
    `next` and two of its pages import it. Counted over the whole tree,
    `next` is a co-import of the library; with a glob in the brief's
    `scope.exclude`, its file count is 0."""
    root = tmp_path / "source"
    _co_import_tree(root)
    files = {"examples/app/package.json": '{"name": "app", "dependencies": {"next": "^14"}}\n',
             "examples/app/pages/a.tsx": 'import Link from "next/link"\n',
             "examples/app/pages/b.tsx": 'import Head from "next/head"\n'}
    for rel, text in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_bytes(text.encode("utf-8"))

    def counts(excludes: tuple[str, ...]) -> dict:
        out = tmp_path / "demo.co-imports.json"
        assert _run_co_import_call(root.as_posix(), out, excludes) == 0
        return {d["name"]: (d["file_count"], d["above_threshold"])
                for d in json.loads(out.read_text(encoding="utf-8"))["dependencies"]}

    assert counts(())["next"] == (2, True)
    scoped = counts(("examples/**",))
    assert scoped["next"] == (0, False)
    assert (scoped["react"], scoped["clsx"]) == ((2, True), (2, True))


def test_a_failed_co_import_call_leaves_no_counts(tmp_path: Path) -> None:
    """The I/O matrix's No count row: a `{source_root}` that is no local
    folder makes the documented call exit non-zero, and the paragraph's
    `rm -f` removes the file its `>` left, so §5 sends `co_imports: []`."""
    out = tmp_path / "demo.co-imports.json"
    assert _run_co_import_call("https://github.com/acme/ui", out) != 0
    assert out.exists()
    [rm] = re.findall(r'`(rm -f "\{co_imports_json\}")`', _co_import_paragraph())
    _rm(rm, {"co_imports_json": out.as_posix()})
    assert not out.exists()
    assert "from `{co_imports_json}` when §4 left it, else `[]`" in _section(EXTRACT, "5")


@needs_ast_grep
def test_a_wide_tier_a_list_counts_what_scope_include_counts(tmp_path: Path) -> None:
    """#730: the premise of the tier A rule, on the documented runner call. A tier A list over the whole package (`src/**`) or the whole
    tree (`**`) counts the names `scope.include` counts, over its files, under
    the basis `tier_a_include`, and warns nothing; a narrow one
    (`src/utils/**`) counts the same names over its one file."""
    brief = ("name: demo\nlanguage: typescript\nscope:\n  type: specific-modules\n"
             "  include: ['src/utils/**', 'src/index.ts']\n")
    counts = {}
    for label, tier_a in (("none", ""), ("package", "  tier_a_include: ['src/**']\n"),
                          ("tree", "  tier_a_include: ['**']\n"),
                          ("narrow", "  tier_a_include: ['src/utils/**']\n")):
        out = _runner_output(tmp_path / label, {**WIDE_TIER_A_TREE, "brief/skill-brief.yaml": brief + tier_a})
        assert (out["status"], out["warnings"], out["arms"]["specific_modules"]) == ("ok", [], True), label
        counts[label] = out["counts"]
    assert counts["none"] == {"exports_public_api": 5, "exports_internal": 0, "effective_denominator": 2,
                              "effective_denominator_basis": "scope.include", "denominator_files": 2,
                              "curated_subset": True,
                              "effective_denominator_decision": {"store": True, "reason": "curated-subset"}}
    for label in ("package", "tree"):
        assert counts[label] == {**counts["none"], "effective_denominator_basis": "tier_a_include"}, label
    assert counts["narrow"] == {**counts["none"], "effective_denominator_basis": "tier_a_include",
                                "denominator_files": 1}


@needs_ast_grep
def test_relabel_rule_kind_at_call_finds_the_recipe_kind(tmp_path: Path) -> None:
    _staged_skill(tmp_path)
    rule = _read(RELABEL)
    # {extractionPatternsData} as validate.md binds it, read from the module root this checkout installs
    patterns = _in_checkout(_frontmatter(_read(VALIDATE))["extractionPatternsDataHelper"])
    staged = tmp_path / "staged"
    staged.mkdir()
    (staged / "provenance-map.json").write_text(json.dumps({"entries": [
        {"export_name": "other", "source_file": "src/none.py", "source_line": 9},
        {"export_name": "search", "source_file": "src/api.py", "source_line": 2}]}), encoding="utf-8")
    call = _call(rule, KIND_AT_CALL).replace("<staging-skill-dir>", staged.as_posix()).replace("<i>", "1")
    words = _fill(call, {"verifyProvenanceCompletenessHelper": "v.py", "source_root": tmp_path.as_posix(),
                         "extractionPatternsData": patterns.as_posix()})
    result = _run(words, VERIFIER, REPO_ROOT)
    assert result.returncode == 0, result.stderr
    found = json.loads(result.stdout)
    assert (found["status"], found["kind"]) == ("found", "function_definition")
    assert [m["recipe"] for m in found["matches"]] == ["python-public-functions"]
