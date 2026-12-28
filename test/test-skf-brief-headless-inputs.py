#!/usr/bin/env python3
"""skf-brief-skill's headless inputs, scope defaults, gates and override surface.

#594 (brief part): step 0 §1b sends a headless run to the input gate in
references/headless-args.md before any section reads an argument, so a
preset is merged and the validator has run before a name is checked or the
description is composed from `intent`. Step 3 names one headless boundary
default per scope type and logs it as a `warn:` line, which the result
envelope's `warnings` carries; a specific-modules recommendation the module
count alone made falls back to full-library boundaries, recorded in
scope.rationale, and a reference-app scope with no `include` halts
`input-missing` (a `scope_type=reference-app` argument at the input gate).
The public-api default is the files the recipe runner traces the entry
points' names to, and the component-library default takes the registry and
demo patterns skf-detect-registry.py finds.

#596 (brief part): customize.toml drops `brief_schema_path`, names each
path scalar's real default, uses the DO-NOT-EDIT header form, says when the
prepend steps run and how to drop the bundled persistent fact.

#599 (brief part): the pause step 2 could not time, step 3's menu, the
re-probe cache rule and confirm-brief's repeated menu bullets are gone, and
step 1 ends on one message and one wait.

#600 (brief part): gather-intent.md is carved: the headless input gate and
the ratify branch are files that load only on their route.

Step 5b round 1 (determinism-1, leanness-1): step 1 checks every version, a
pre-filled pin included, with the validator's field-only mode before it
keeps one, so a partial pin such as `react@18` is named at step 1 instead of
halting the step 5 writer; and step 2 shows its analysis once, in the §5
summary, which step 3 does not recap in the same turn.

#1136 (enhancement-2): step 3's §5 summary waits in no mode, so it carries
no gate, and its §5b scripts and assets question is gone: step 4 shows both
intents as editable `detect` defaults and is the one scope confirmation.

#1138 (architecture-7): the boundary defaults, their bullets and the halt
moved to references/headless-boundary-defaults.md, which step 3 §3's GATE
loads for a headless run with no `include`; the GATE and the component
library detection stay in §3. The public-api default has the runner print
its files (`--print public-files`).

No test runs the step prose, so these checks pin it, and they run the
recommender and the validator the prose relies on.
"""

from __future__ import annotations

import importlib.util
import json
import re
import shlex
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
SKILL_DIR = REPO / "skills" / "skf-brief-skill"
REFERENCES = SKILL_DIR / "references"
SKILL_MD = SKILL_DIR / "SKILL.md"
CUSTOMIZE = SKILL_DIR / "customize.toml"
PREFLIGHT = REFERENCES / "preflight.md"
GATHER_INTENT = REFERENCES / "gather-intent.md"
HEADLESS_ARGS = REFERENCES / "headless-args.md"
RATIFY = REFERENCES / "gather-intent-ratify.md"
ANALYZE_TARGET = REFERENCES / "analyze-target.md"
SCOPE_DEFINITION = REFERENCES / "scope-definition.md"
HEADLESS_DEFAULTS = REFERENCES / "headless-boundary-defaults.md"
TIER_A_SURFACE = REFERENCES / "tier-a-surface.md"
CONFIRM_BRIEF = REFERENCES / "confirm-brief.md"
SCRIPTS = REPO / "skills" / "bmod-skf" / "scripts"
RECOMMENDER = SCRIPTS / "skf-recommend-scope-type.py"
INPUTS_VALIDATOR = SCRIPTS / "skf-validate-brief-inputs.py"
RESOLVE_PACKAGE = SCRIPTS / "skf-resolve-package.py"
DETECT_REGISTRY = SCRIPTS / "skf-detect-registry.py"
EXTRACT_PUBLIC_API = SCRIPTS / "skf-extract-public-api.py"
CONTRACT = REFERENCES / "invocation-contract.md"
TEMPLATES = SKILL_DIR / "assets" / "scope-templates.md"
ENVELOPE_SCHEMA = SCRIPTS / "schemas" / "skf-brief-result-envelope.v1.json"

# #1134: a halt runs the shared emitter's halt-reason form; a warning is recorded in the run sink where it is raised.
HALT_CALL = '`uv run {emitEnvelopeHelper} emit-halt --workflow skf-brief-skill --run-dir "{run_dir}" --target stderr '
RECORD = 'uv run {emitEnvelopeHelper} record --run-dir "{run_dir}" '
RECORD_FILE = f'`{RECORD}--warning "$(cat "{{run_dir}}/warning.txt")"`'
BASH = shutil.which("bash")
# The documented blocks are POSIX shell; on Windows `bash` may be WSL's launcher.
POSIX_BASH = BASH is not None and sys.platform != "win32"
# A fenced bash block, at any indent (a block inside a list item is indented).
BASH_BLOCK_RE = re.compile(r"^(?P<indent>[ \t]*)```bash\n(?P<body>.*?)^(?P=indent)```", re.DOTALL | re.M)
BOUNDARY_WARNING = "warn: headless boundary default <type>: <what was chosen>"
SOURCE_SCOPE_TYPES = ("full-library", "public-api", "component-library", "specific-modules", "reference-app")
# Every file of the skill that a run reads: SKILL.md and the stage and asset files.
SKILL_FILES = sorted(SKILL_DIR.rglob("*.md"))
# The issue's budget is 9,000 cl100k tokens; at 3.5 characters a token, a conservative ratio for this prose,
# 31,500 characters stays under it without a tokenizer in the test run.
GATHER_INTENT_MAX_CHARS = 31_500


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _section(text: str, heading: str) -> str:
    """The text under the heading line that starts with `heading`, up to the next heading of the same or a
    higher level."""
    match = re.compile(rf"^{re.escape(heading)}[^\n]*\n", re.M).search(text)
    assert match, heading
    level = len(heading) - len(heading.lstrip("#"))
    end = re.compile(rf"^#{{1,{level}}} ", re.M).search(text, match.end())
    return text[match.start():end.start() if end else len(text)]


def _frontmatter(path: Path) -> str:
    text = _read(path)
    assert text.startswith("---\n"), path.name
    return text[4:text.index("\n---\n", 4)]


def _load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _blocks(text: str, needle: str) -> list[str]:
    """The ```bash blocks of `text` that hold `needle`, without the indent of their list item."""
    blocks = []
    for match in BASH_BLOCK_RE.finditer(text):
        indent = len(match.group("indent"))
        body = "".join(line[indent:] for line in match.group("body").splitlines(keepends=True))
        if needle in body:
            blocks.append(body)
    return blocks


def _write_tree(root: Path, files: dict[str, str]) -> Path:
    """Write `files` (repo path -> text) under `root` as bytes, so they keep LF line ends on Windows."""
    for rel, content in files.items():
        path = root.joinpath(*rel.split("/"))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content.encode("utf-8"))
    return root


# Which ast-grep the real runs expect: package.json's test:python pin, or
# ast-grep's minimum under SKF_AST_GREP_AT_MINIMUM=1 (test/ast_grep_pin.py).
_AST_GREP_PIN_SPEC = importlib.util.spec_from_file_location("ast_grep_pin", REPO / "test" / "ast_grep_pin.py")
AST_GREP_PIN = importlib.util.module_from_spec(_AST_GREP_PIN_SPEC)
_AST_GREP_PIN_SPEC.loader.exec_module(AST_GREP_PIN)


def _pinned_ast_grep() -> bool:
    """True when the ast-grep on PATH is the version the real runs use."""
    return AST_GREP_PIN.binary() is not None


def _recommend(payload: dict) -> dict:
    proc = subprocess.run([sys.executable, str(RECOMMENDER), "--json", json.dumps(payload)], capture_output=True,
                          text=True, encoding="utf-8", timeout=60, check=False)
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)


# --------------------------------------------------------------------------
# Step 1: the headless gate runs before any section reads an argument (#594)
# --------------------------------------------------------------------------


def test_step_zero_routes_every_mode_before_the_interactive_flow():
    """#1135 (architecture-3): the routing is stage 0's §1b, so a headless or [auto] run never loads the
    interactive stage, which starts at §2."""
    routes = _section(_read(PREFLIGHT), "### 1b. Route by Mode")
    bullets = [line for line in routes.splitlines() if line.startswith("- **")]
    assert [b.split("**")[1] for b in bullets] == ["`{auto_mode}` is true", "`{headless_mode}` is true:",
                                                   "Otherwise"], bullets
    auto = routes[routes.index(bullets[0]):routes.index(bullets[1])]
    assert "`{autoBriefFile}`" in auto and "`{headlessArgsFile}`" in bullets[1] and "§2" in bullets[2]
    assert "`{nextStepFile}` (gather-intent.md)" in bullets[2]
    front = _frontmatter(PREFLIGHT)
    assert "headlessArgsFile: 'references/headless-args.md'" in front
    assert "autoBriefFile: 'references/step-auto-brief.md'" in front
    assert re.search(r"^nextStepFile: 'gather-intent\.md'$", front, re.M)
    text = _read(GATHER_INTENT)
    assert "headlessArgsFile" not in _frontmatter(GATHER_INTENT) and "autoBriefFile" not in _frontmatter(GATHER_INTENT)
    # Past the routing, the file is the interactive flow, so nothing there says "interactive only" or
    # names the headless route.
    interactive = text[text.index("### 2. Welcome and Explain"):]
    for needle in ("headless", "interactive only", "when the flow is interactive"):
        assert needle not in interactive.lower(), needle
    assert "#### Execution rules:" not in interactive


def test_the_input_gate_merges_and_validates_before_it_derives():
    text = _read(HEADLESS_ARGS)
    order = ["### 1. Preset Merge", "### 2. Validate the Arguments", "### 3. Ratify Route (`from_brief`)",
             "### 4. Target and Source Authority", "### 5. Derive the Brief Fields", "### 6. Continue"]
    positions = [text.index(f"\n{heading}\n") for heading in order]
    assert positions == sorted(positions)
    assert "**GATE [default: use args]**" in text[:positions[0]]
    assert re.search(r"^nextStepFile: 'analyze-target\.md'$", _frontmatter(HEADLESS_ARGS), re.M)
    assert re.search(r"^ratifyFile: 'references/gather-intent-ratify\.md'$", _frontmatter(HEADLESS_ARGS), re.M)
    assert "validateBriefInputsHelper:" in _frontmatter(HEADLESS_ARGS)
    # The derive section reads the validated arguments: the description comes from `intent` after the merge.
    derive = _section(text, "### 5. Derive the Brief Fields")
    assert derive.startswith("### 5. Derive the Brief Fields\n\nFrom `normalized`")
    assert "`{descriptionVoiceExamplesPath}`" in derive and "literal `Use when` clause" in derive
    # the fallback with no seed keeps that rule too: "Use the ... skill to work with ..." had no `Use when`
    [fallback] = re.findall(r'with neither, or for a URL, its `description` is `"([^`]*)"`', derive)
    assert "Use when" in fallback and fallback.count(". ") == 1, fallback
    # GitHub owners match case-insensitively while the API keeps the case.
    assert "both lower-cased" in _section(text, "### 4. Target and Source Authority")


def _derive_command(needle: str) -> str:
    derive = _section(_read(HEADLESS_ARGS), "### 5. Derive the Brief Fields")
    lines = [line.strip() for line in derive.splitlines() if needle in line and "```" not in line]
    assert len(lines) == 1, (needle, lines)
    return lines[0]


def _run_documented(command: str, values: dict) -> subprocess.CompletedProcess:
    words = [re.sub(r"@@([\w-]+)@@", lambda m: values[m.group(1)], word)
             for word in shlex.split(re.sub(r"\{([\w-]+)\}", r"@@\1@@", command))]
    assert words[:2] == ["uv", "run"], words
    return subprocess.run([sys.executable, *words[2:]], capture_output=True, timeout=60)


def test_a_local_target_without_intent_is_seeded_from_its_manifest_then_checked(tmp_path):
    """N14 (hc-queue seed-local-path, w3-accept item 7): seed 3 runs the compose helper, which reads the local
    target's manifest description, then its README tagline, before the old fallback, and every description is
    checked by the helper, which counts UTF-16 units; seeds 1 and 2 are composed as before."""
    text = _read(HEADLESS_ARGS)
    assert "composeDescriptionHelper: '{project-root}/_bmad/skf/scripts/skf-compose-description.py'" in \
        _frontmatter(HEADLESS_ARGS)
    derive = _section(text, "### 5. Derive the Brief Fields")
    assert "  1. `intent`.\n  2. The repository's own description, when `{github_repo}` is set and `target_repo` starts" in derive
    compose = _derive_command("uv run {composeDescriptionHelper} compose")
    helper = str(SCRIPTS / "skf-compose-description.py")
    target = tmp_path / "libs" / "tinylib"
    target.mkdir(parents=True)
    (target / "pyproject.toml").write_text(
        '[project]\nname = "tinylib"\ndescription = "Parses durations like 1h30m into seconds"\n', encoding="utf-8")
    # a tooling package.json beside it: `language_hint` names the target's own manifest
    (target / "package.json").write_text(json.dumps({"name": "hooks", "description": "Commit hooks for the repo"}),
                                         encoding="utf-8")
    values = {"composeDescriptionHelper": helper, "skill_name": "tinylib", "target_repo": str(target),
              "language_hint": "python"}
    out = json.loads(_run_documented(compose, values).stdout)
    assert (out["seed"], out["seed_source"], out["description"]) == (
        "manifest", "pyproject.toml", "Parses durations like 1h30m into seconds. Use when working with tinylib.")
    (target / "pyproject.toml").unlink()
    (target / "package.json").unlink()
    out = json.loads(_run_documented(compose, values).stdout)
    assert out["seed"] == "fallback"
    # #1386 round 1: a seeded description is not the user's words either, so it is recorded as before, naming
    # the file it came from
    for seed in ("seeded from {seed_source}.", "narrow registry text."):
        warning = f'"warn: description synthesized without intent or repo description: {seed}"'
        assert warning in derive, seed
    assert 'info: description seeded from {seed_source}' not in derive
    [fallback] = re.findall(r'with neither, or for a URL, its `description` is `"([^`]*)"`', derive)
    assert out["description"] == fallback.replace("{skill_name}", "tinylib").replace("{target_repo}", str(target))
    # the check reads the staged file the prose writes, so a quote or `$` never passes through the shell
    check = _derive_command("uv run {composeDescriptionHelper} check")
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    good = 'Parses "1h30m" durations. Use when converting $DURATION strings to seconds in Python.'
    (run_dir / "description.json").write_text(json.dumps({"description": good}), encoding="utf-8")
    verdict = json.loads(_run_documented(check, {"composeDescriptionHelper": helper, "run_dir": str(run_dir)}).stdout)
    assert (verdict["ok"], verdict["sanitized"]) == (True, good)
    assert "A description that passes the first check is kept as it is." in derive


def test_every_warning_the_input_gate_logs_reaches_the_envelope():
    for line in _read(HEADLESS_ARGS).splitlines():
        if '"warn: ' in line:
            assert RECORD in line, line[:100]


def test_the_argument_table_lists_what_the_validator_knows():
    """The validator enforces the table: every argument it knows is a row, and the only extra row is
    `preset`, which the gate merges and drops before validation."""
    validator = _load(INPUTS_VALIDATOR, "skf_validate_brief_inputs")
    table = _section(_read(HEADLESS_ARGS), "## Arguments")
    rows = set(re.findall(r"^\| `([a-z_]+)` \|", table, re.M))
    assert rows == set(validator.KNOWN_FIELDS) | {"preset"}, rows ^ (set(validator.KNOWN_FIELDS) | {"preset"})
    [scope_row] = [line for line in table.splitlines() if line.startswith("| `scope_type` |")]
    assert set(re.findall(r"`([a-z-]+)`", scope_row)) >= validator.VALID_SCOPE_TYPES


def test_the_headless_gate_and_the_ratify_branch_load_only_on_their_route():
    """#600: the carved files load from the one place that routes to them, and gather-intent.md stays under the
    single-file budget. #1135 (architecture-3): SKILL.md loads preflight.md alone, whose §1b routes each mode."""
    activation = _section(_read(SKILL_MD), "## On Activation")
    assert re.findall(r"`references/[a-z-]+\.md`", activation) == ["`references/invocation-contract.md`",
                                                                    "`references/preflight.md`"]
    preflight = _read(PREFLIGHT)
    routes = preflight.index("### 1b. Route by Mode")
    uses = [m.start() for m in re.finditer(re.escape("`{headlessArgsFile}`"), preflight)]
    assert uses and all(routes < at for at in uses)
    text = _read(GATHER_INTENT)
    assert len(text) < GATHER_INTENT_MAX_CHARS, len(text)
    assert "`{headlessArgsFile}`" not in text
    uses = [m.start() for m in re.finditer(re.escape("`{ratifyFile}`"), text)]
    ratify_branch = text.index("#### 3.1a Branch: Ratify an Existing Brief")
    # #1137 (enhancement-4): the draft-resume check's `[U] Revise` of a finished brief loads it too.
    revise = text.index("**A finished brief.**")
    assert len(uses) == 2 and ratify_branch < uses[0] < text.index("#### 3.1b") < revise < uses[1], uses
    assert uses[1] < text.index("### 3b. Gather Target Version")
    # The source-authority detection is part of the gate now, not a third hop.
    assert not (REFERENCES / "headless-source-authority-detection.md").exists()
    assert "headless-source-authority-detection" not in "".join(_read(path) for path in SKILL_FILES)


# --------------------------------------------------------------------------
# Step 3: one headless boundary default per scope type (#594)
# --------------------------------------------------------------------------


def _boundary_gate() -> str:
    return _section(_read(SCOPE_DEFINITION), "### 3. Define Boundaries Based on Selection")


def _defaults() -> str:
    """The headless boundary defaults step 3 §3's GATE loads (#1138): the table, the bullets and the halt."""
    return _read(HEADLESS_DEFAULTS)


def test_every_source_scope_type_has_a_headless_boundary_default_or_a_halt():
    gate = _boundary_gate()
    rows = dict(re.findall(r"^\| `([a-z-]+)` \| (.+) \|$", _defaults(), re.M))
    assert tuple(rows) == SOURCE_SCOPE_TYPES, rows
    validator = _load(INPUTS_VALIDATOR, "skf_validate_brief_inputs")
    assert set(rows) | {"docs-only"} == validator.VALID_SCOPE_TYPES
    assert "Halt as below" in rows["reference-app"]
    assert "`include` and `exclude` as given" in gate
    # docs-only takes every collected URL in §2, with the recommender's short-circuit.
    docs_only = _section(_read(SCOPE_DEFINITION), "### 2. Handle Docs-Only Mode (if applicable)")
    [headless] = [line for line in docs_only.splitlines() if line.startswith("**GATE [default: every collected doc URL]**")]
    assert "every collected doc URL" in headless and '"docs-only"' in headless


def test_a_boundary_default_is_a_warning_the_envelope_carries():
    gate = _boundary_gate()
    [rule] = [line for line in gate.splitlines() if line.startswith("**GATE [default: the scope type's boundary")]
    assert f"`{BOUNDARY_WARNING}`" in rule and "and record that line" in rule and RECORD_FILE in rule
    # SKILL.md's rule records every `warn:` line a step logs in the run sink.
    rules = _section(_read(SKILL_MD), "## Workflow Rules")
    assert "each `warn:` line a step logs" in rules


def test_a_reference_app_scope_without_include_halts_input_missing():
    [halt] = [line for line in _defaults().splitlines() if line.startswith("A scope with no default")]
    assert re.search(re.escape(HALT_CALL) + r'--halt-reason input-missing`.*then HALT \(exit code 2\)', halt)
    schema = json.loads(_read(ENVELOPE_SCHEMA))
    assert schema["$defs"]["skf-envelope"]["const"]["exit_codes"]["input-missing"] == 2
    assert "`include`" in halt


def test_the_count_heuristic_falls_back_to_full_library_and_says_so():
    rows = dict(re.findall(r"^\| `([a-z-]+)` \| (.+) \|$", _defaults(), re.M))
    modules = rows["specific-modules"]
    for needle in ("`named_module_subset`", "`specific-modules-count`", "switch to `full-library`",
                   "`scope.rationale`", "`chosen` `full-library`", "`accepted_recommendation` false",
                   "from a `scope_type` argument, halt as below"):
        assert needle in modules, needle
    # The heuristic the row names is the one the recommender returns for a module count alone,
    # and a named module takes the other one, whose modules the row includes.
    by_count = _recommend({"signals": {"wants_wiring_pattern": False, "named_module_subset": [],
                                       "wants_narrow_api": False}, "module_count": 6, "mode": "headless"})
    assert (by_count["scope_type"], by_count["matched_heuristic"]) == ("specific-modules", "specific-modules-count")
    by_name = _recommend({"signals": {"wants_wiring_pattern": False, "named_module_subset": ["auth"],
                                      "wants_narrow_api": False}, "module_count": 6, "mode": "headless"})
    assert by_name["matched_heuristic"] == "specific-modules-naming"


def test_scope_type_and_boundaries_are_decided_where_they_are_asked():
    """The old step 3 GATE ran after the sections that used its arguments; each section now carries its own
    headless line, and no menu closes the step. #1136: the §5 summary waits in no mode, so it holds no gate."""
    text = _read(SCOPE_DEFINITION)
    for heading, gate in (("### 2c. Offer Scope Templates", "**GATE [default: the recommendation]**"),
                          ("### 3. Define Boundaries Based on Selection",
                           "**GATE [default: the scope type's boundary default]**")):
        assert gate in _section(text, heading), heading
    summary = _section(text, "### 5. Summarize Scope Decisions")
    assert "GATE [" not in summary and "Wait for" not in summary
    scope_type = _section(text, "### 2c. Offer Scope Templates")
    assert '`heuristic` = `"user-supplied-arg"`' in scope_type and '"mode": "headless"' in scope_type
    rules = _section(text, "## Rules")
    assert "- **Headless (`{headless_mode}` is true):** no section prompts." in rules
    assert "### 6. Continue to Brief Confirmation" in text and "MENU OPTIONS" not in text
    # #1137 (enhancement-5): step 4's menu drops [A] and [P] too, whose results never reached the brief.
    for path in (SCOPE_DEFINITION, CONFIRM_BRIEF):
        other = _read(path)
        for gone in ("advancedElicitationSkill", "partyModeSkill", "[A] Advanced Elicitation", "[P] Party Mode"):
            assert gone not in other, (path.name, gone)


def test_the_scope_signals_are_classified_whichever_way_the_type_is_set():
    """A `scope_type=specific-modules` argument skips the recommender, not the classification: §3 builds the
    boundary from the `named_module_subset` the `intent` and `scope_hint` arguments name."""
    section = _section(_read(SCOPE_DEFINITION), "### 2c. Offer Scope Templates")
    [gate] = [line for line in section.splitlines() if line.startswith("**GATE [default: the recommendation]**")]
    classify = gate.index("classify the `intent` and `scope_hint` arguments")
    argument = gate.index("A `scope_type` argument is the type")
    assert classify < argument < gate.index("Otherwise run the call")
    assert "whichever way the type is set" in gate[classify:argument]
    assert "`named_module_subset`" in gate[classify:argument] and "skip the menu and the call" in gate


def test_an_exclude_without_include_joins_the_default_exclusions():
    [rule] = [line for line in _boundary_gate().splitlines()
              if line.startswith("**GATE [default: the scope type's boundary")]
    assert "the globs of an `exclude` argument, when one was supplied, added to its exclusions" in rule
    assert "naming any `exclude` globs added" in rule
    [row] = [line for line in _section(_read(HEADLESS_ARGS), "## Arguments").splitlines()
             if line.startswith("| `exclude` |")]
    assert "With an `include`, step 3 §3 uses them as given; without one, it adds them to the exclusions" in row


def test_a_module_include_is_the_snapshot_path_of_the_module():
    """A module's `path` in the snapshot is repo-relative and already carries the module root and any
    workspace (`--root`), so the include adds no prefix of its own: `auth/**` would match nothing under a
    src/ layout, and a second workspace prefix would double it."""
    gate = _defaults()
    [module] = [line for line in gate.splitlines() if line.startswith("- **A module include**")]
    for needle in ("`<path>/**`", "`path` in `{run_dir}/snapshot.json`", "`{run_dir}/package-snapshot.json`",
                   "with any workspace prefix already in it", "A `named_module_subset` name maps to the §4.3 module",
                   "`{monorepo_workspace}/**` when step 2 picked a workspace (scope-definition.md §3b), else `**`"):
        assert needle in module, needle
    assert "Globs carry the `monorepo_workspace` prefix" not in gate
    workspaces = _load(SCRIPTS / "skf-detect-workspaces.py", "skf_detect_workspaces")
    tree = ["package.json", "packages/sdk/package.json", "packages/sdk/src/auth/a.ts", "packages/sdk/src/http/b.ts"]
    snapshot = workspaces.snapshot(tree, {}, root="packages/sdk")
    assert [c["path"] for c in snapshot["module_candidates"]] == ["packages/sdk/src/auth", "packages/sdk/src/http"]


def test_the_headless_exclusions_are_the_full_library_templates_globs():
    [bullet] = [line for line in _defaults().splitlines() if line.startswith("- **The default exclusions**")]
    globs = re.findall(r"`(\*\*/[^`]+)`", bullet)
    assert len(globs) == 7, globs
    full_library = _section(_read(TEMPLATES), "### Full Library Boundaries")
    for glob in globs:
        assert f"`{glob}`" in full_library, glob


def test_the_public_api_default_is_the_files_that_define_the_public_names():
    """Step 2's quick mode names the entry file that lists an export as its `source_file`, so a barrel
    gave an include of the barrel alone. The default takes the runner's trace to the defining files, which
    `--print public-files` prints (#1138; test-skf-extract-public-api.py pins the set's rule)."""
    defaults = _defaults()
    rows = dict(re.findall(r"^\| `([a-z-]+)` \| (.+) \|$", defaults, re.M))
    assert "public API file" in rows["public-api"] and "`source_file`" not in defaults
    [bullet] = [line for line in defaults.splitlines() if line.startswith("- **The public API files**")]
    for needle in ("At Forge tier and above, load `{tierASurfaceFile}` for its recipe runner",
                   "the `full-library` default as its globs", '`-o "{run_dir}/public-api.json"` in place of its `-o`',
                   "`--print public-files` in place of its `--print`",
                   "At Quick tier, or when the runner exits 1 to 3, the clone fails or it prints no file",
                   "`warn: headless boundary default public-api: full-library boundaries ({the reason})`"):
        assert needle in bullet, needle
    assert "python -c" not in defaults and "```" not in defaults
    assert "tierASurfaceFile: 'references/tier-a-surface.md'" in _frontmatter(HEADLESS_DEFAULTS)


@pytest.mark.skipif(not _pinned_ast_grep(), reason="no ast-grep of the version package.json pins")
def test_the_documented_runner_call_traces_a_barrel_to_its_definitions(tmp_path):
    """The barrel the review verified: `export { foo } from './foo'; export { Bar } from './bar'`. The include
    is the two definition files, plus the barrel only for a name it defines itself. The call is the tier-A
    file's, with the swaps the public API bullet names."""
    [block] = _blocks(_read(TIER_A_SURFACE), "{extractPublicApiHelper}")
    assert '-o "{run_dir}/tier-a.json" --print tier-a-candidates' in block
    repo = _write_tree(tmp_path / "repo", {
        "package.json": '{"name": "acme", "main": "src/index.ts"}\n',
        "src/index.ts": "export { foo } from './foo';\nexport { Bar } from './bar';\nexport const own = 1;\n",
        "src/foo.ts": "export function foo() {}\n",
        "src/bar.ts": "export class Bar {}\n",
        "src/internal.ts": "export const hidden = 3;\n",
    })
    scope = tmp_path / "tier-a-scope.json"
    scope.write_text(json.dumps({"scope": {"include": ["src/**"], "exclude": ["**/*.test.*"]}}), encoding="utf-8")
    assert '--brief "{run_dir}/tier-a-scope.json"' in block
    line = (block.strip().replace("<source folder>", repo.as_posix()).replace("{language}", "typescript")
            .replace("{run_dir}/tier-a-scope.json", scope.as_posix())
            .replace('-o "{run_dir}/tier-a.json"', f'-o "{(tmp_path / "public-api.json").as_posix()}"')
            .replace("--print tier-a-candidates", "--print public-files"))
    argv = shlex.split(line)
    assert argv[:3] == ["uv", "run", "{extractPublicApiHelper}"]
    proc = subprocess.run([sys.executable, str(EXTRACT_PUBLIC_API), *argv[3:]], capture_output=True, text=True,
                          encoding="utf-8", timeout=300, check=False, cwd=REPO)
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.splitlines() == ["src/bar.ts", "src/foo.ts", "src/index.ts"]
    assert json.loads((tmp_path / "public-api.json").read_text(encoding="utf-8"))["status"] == "ok"


def _detection_block() -> str:
    [block] = _blocks(_boundary_gate(), "{detectRegistryHelper}")
    return block


def test_component_library_detection_runs_the_registry_helper():
    """The demo patterns and the registry candidate come from skf-detect-registry.py, create-skill's own
    helper, not from a scan by hand: the [C] flow presents them, and a headless run takes them."""
    assert "detectRegistryHelper:" in _frontmatter(SCOPE_DEFINITION)
    block = _detection_block()
    assert block.count('--files-from "{run_dir}/tree.json"') == 3
    assert "registry --files-from \"{run_dir}/tree.json\" --candidates-only" in block
    gate = _boundary_gate()
    # #1138: the detection stays in §3 (the interactive [C] flow runs it too) and ends it
    bullet = gate[gate.index("- **Component library detection**"):]
    assert "`selected` when `headless_accept` is true" in bullet and "every `patterns[]` glob" in bullet
    assert "warn: component library detection skipped" in gate and RECORD_FILE in gate
    rows = dict(re.findall(r"^\| `([a-z-]+)` \| (.+) \|$", _defaults(), re.M))
    assert "scope-definition.md §3's component library detection" in rows["component-library"]
    templates = _read(TEMPLATES)
    # #1135 (leanness-7): the file ends with the component library section.
    component = templates[templates.index("### Component Library Boundaries"):]
    assert component.count("component library detection found") == 2
    for scan in ("Scan source tree", "Directories: `demo/`", "Files named `registry.ts`"):
        assert scan not in component, scan


@pytest.mark.skipif(not POSIX_BASH, reason="runs the documented block in a POSIX bash")
def test_the_documented_detection_reads_step_twos_github_listing(tmp_path):
    """Step 2 stages a GitHub source's file list as skf-github-probe.py's listing object; the block reads it,
    fetches the registry candidate into the run folder and scores it there."""
    entries = ",\n".join(f'  {{ id: "c{i}", name: "C{i}", category: "forms" }}' for i in range(20))
    registry = _write_tree(tmp_path / "served", {"registry.ts": f"export const registry = [\n{entries}\n];\n"})
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    listing = {"status": "ok", "repo": "o/r", "ref": "main", "count": 4, "truncated": False,
               "tree": ["src/registry/registry.ts", "src/button.tsx", "src/stories/button.stories.tsx",
                        "examples/basic.tsx"]}
    (run_dir / "tree.json").write_bytes((json.dumps(listing) + "\n").encode("utf-8"))
    # skf-github-fetch.py itself, its raw read served from the fixture and no gh, as on a machine without it
    shim = tmp_path / "fetch-shim.py"
    shim.write_bytes((
        "import importlib.util, sys\nfrom pathlib import Path\n"
        f"spec = importlib.util.spec_from_file_location('fetch', {str(SCRIPTS / 'skf-github-fetch.py')!r})\n"
        "mod = importlib.util.module_from_spec(spec)\nspec.loader.exec_module(mod)\n"
        f"mod._raw = lambda o, r, ref, path: (Path({str(registry / 'registry.ts')!r}).read_bytes(), '')\n"
        "mod._gh_raw = lambda *a: (None, 'gh is not installed')\n"
        "raise SystemExit(mod.main(sys.argv[1:]))\n").encode("utf-8"))
    block = (_detection_block().replace("uv run {detectRegistryHelper}", f'"{sys.executable}" "{DETECT_REGISTRY}"')
             .replace("uv run {githubFetchHelper}", f'"{sys.executable}" "{shim.as_posix()}"')
             .replace("<source folder>", "{run_dir}/files").replace("{run_dir}", run_dir.as_posix())
             .replace("{github_repo}", "o/r").replace("{analysis_ref}", "main"))
    assert not re.findall(r"\{[A-Za-z_]+\}", block), "every placeholder of the block is filled"
    proc = subprocess.run([BASH, "-c", block], capture_output=True, text=True, encoding="utf-8",
                          timeout=60, check=False)
    assert proc.returncode == 0, proc.stderr
    decoder = json.JSONDecoder()
    demo, end = decoder.raw_decode(proc.stdout)
    fetched, end = decoder.raw_decode(proc.stdout, end + len(proc.stdout[end:]) - len(proc.stdout[end:].lstrip()))
    found, _ = decoder.raw_decode(proc.stdout[end:].lstrip())
    assert (fetched["status"], fetched["fetched"]) == ("ok", ["src/registry/registry.ts"])
    assert {p["pattern"] for p in demo["patterns"]} == {"**/stories/**", "**/examples/**", "**/*.stories.*"}
    assert found["selected"] == "src/registry/registry.ts" and found["headless_accept"] is True
    assert (run_dir / "files" / "src" / "registry" / "registry.ts").is_file()


def test_the_halt_says_how_a_specific_modules_caller_clears_it():
    [halt] = [line for line in _defaults().splitlines() if line.startswith("A scope with no default")]
    assert "or, for `specific-modules`, name the modules in `intent` or `scope_hint`" in halt
    [gates] = [line for line in _read(CONTRACT).splitlines() if line.startswith("| **Gates** |")]
    assert "a `reference-app` scope, or a `specific-modules` `scope_type` argument naming no module, halts" in gates


def test_a_reference_app_argument_without_include_halts_at_the_input_gate():
    """A pure input check: the validator refuses it before step 2 lists or clones the repository, and step 3
    keeps its halt for a reference-app the recommender picked."""
    validator = _load(INPUTS_VALIDATOR, "skf_validate_brief_inputs")
    out = validator.validate({"target_repo": "/x", "skill_name": "foo", "scope_type": "reference-app"})
    assert (out["valid"], out["halt_reason"]) == (False, "input-missing")
    text = _read(HEADLESS_ARGS)
    [row] = [line for line in _section(text, "## Arguments").splitlines() if line.startswith("| `include` |")]
    assert "a `scope_type=reference-app` argument halts here instead (§2)" in row
    [invalid] = [line for line in text.splitlines() if line.startswith("- **`valid: false`**")]
    assert "a `reference-app` `scope_type` without `include`" in invalid
    rows = dict(re.findall(r"^\| `([a-z-]+)` \| (.+) \|$", _defaults(), re.M))
    assert "a type the recommender picked" in rows["reference-app"]
    [codes] = [line for line in _read(CONTRACT).splitlines() if line.startswith("| 2    |")]
    assert "a `scope_type=reference-app` argument with no `include` → `input-missing`" in codes


def test_the_contract_points_at_the_argument_table_instead_of_restating_it():
    [inputs] = [line for line in _read(CONTRACT).splitlines() if line.startswith("| **Inputs** |")]
    assert "the Arguments table of `references/headless-args.md`" in inputs
    assert "`from_brief` [optional:" in inputs and "`[auto]` [optional:" in inputs
    for restated in ("default community", "`include` [optional", "`scope_hint` [optional"):
        assert restated not in inputs, restated


def test_a_halt_that_names_no_halt_reason_emits_nothing():
    """A missing helper HALTs with no halt_reason in every stage file, the headless-only input gate and
    ratify route included: the Halt Contract says it is an install fault and emits nothing."""
    contract = _section(_read(SKILL_MD), "## Halt Contract")
    assert ("A HALT that names no `halt_reason`, such as a missing helper or the config halt (install faults)"
            in contract)
    assert "emits nothing in any mode" in contract


def test_a_derive_run_carries_the_scope_fields_step_three_set():
    """The headless component-library default sets the registry, demo and variant keys on a derive run, so
    the writer payload must not null them. Step 5b gate run 3: the flat payload is the derive run's only (a
    ratify run writes from the brief file), so it names no source_ref, which only a ratified brief holds.
    #1137 (enhancement-4): it names `scope_amendments` now, because a derive run that overwrites a brief
    create-skill amended keeps that brief's log, read at §2b, on `[Y]` and on a headless `force` alike."""
    section = _section(_read(REFERENCES / "write-brief.md"), "### 3. Write the Brief")
    start = section.index("```json\n")
    payload = section[start:section.index("```\n", start + len("```json\n"))]
    for needle in ('"scope_tier_a_include": null | ["{tier-A authoring-surface patterns, from step 3\'s '
                   'references/tier-a-surface.md}"]',
                   "this key and the next two from step 3's component-library flow or its headless default",
                   '"scope_amendments":     null | [{"...": "each entry of the existing_amendments §2b bound, '
                   'verbatim"}]'):
        assert needle in payload, needle
    for gone in ('"source_ref"', "on a derive run all null", "hydrated on a ratify run"):
        assert gone not in section, gone
    overwrite = _section(_read(REFERENCES / "write-brief.md"), "### 2b. Existing Brief")
    assert "§3 passes it as `scope_amendments` whenever the run overwrites the file, on `[Y]` below or on a " \
           "headless `force`, and the writer's `--held-amendments-only` keeps only the entries whose change the " \
           "new scope still holds" in overwrite


# --------------------------------------------------------------------------
# Step 1 §3b: one coded check for every version (step 5b determinism-1)
# --------------------------------------------------------------------------


def _documented_call(section: str, helper: str, tag: str) -> tuple[list[str], str]:
    """(the arguments after the helper, the heredoc payload) of the one documented call to `helper`."""
    [block] = _blocks(section, f"{{{helper}}}")
    command, rest = block.split("\n", 1)
    payload, end = rest.rstrip("\n").rsplit("\n", 1)
    assert end == tag and command.endswith(f" <<'{tag}'"), block
    argv = shlex.split(command[:-len(f" <<'{tag}'")])
    assert argv[:3] == ["uv", "run", f"{{{helper}}}"], argv
    return argv[3:], payload


def _parse_target(target: str, cwd: Path) -> dict:
    """What step 1 §3.1's documented parse-target call returns for `target`, written to the file it names."""
    [block] = _blocks(_section(_read(GATHER_INTENT), "#### 3.1 Collect target"), "{resolvePackageHelper}")
    argv = shlex.split(block.replace("{run_dir}", cwd.as_posix()))
    assert argv[:3] == ["uv", "run", "{resolvePackageHelper}"], argv
    (cwd / "target.txt").write_bytes((target + "\n").encode("utf-8"))
    proc = subprocess.run([sys.executable, str(RESOLVE_PACKAGE), *argv[3:]], stdin=subprocess.DEVNULL,
                          capture_output=True, text=True, encoding="utf-8", timeout=60, check=False, cwd=cwd)
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)


def _check_version(version: str) -> tuple[int, dict]:
    """Step 1 §3b's documented field-only check, run on `version`."""
    args, payload = _documented_call(_section(_read(GATHER_INTENT), "### 3b. Gather Target Version"),
                                     "validateBriefInputsHelper", "SKF_JSON")
    assert args == ["--only", "target_version"], args
    proc = subprocess.run([sys.executable, str(INPUTS_VALIDATOR), *args],
                          input=payload.replace('"<the version>"', json.dumps(version)),
                          capture_output=True, text=True, encoding="utf-8", timeout=60, check=False)
    return proc.returncode, json.loads(proc.stdout)


@pytest.mark.parametrize("target,pin,kind", [
    ("react@18", "18", "a major version"),
    ("django==4.2", "4.2", "a major and minor version"),
    ("owner/repo@1.2", "1.2", "a major and minor version"),
    ("https://github.com/org/repo@v2", "v2", "a major version"),
    ("https://www.npmjs.com/package/react/v/18", "18", "a major version"),
])
def test_a_partial_pin_parse_target_hands_back_is_named_at_step_one(target, pin, kind, tmp_path):
    """parse-target keeps a partial pin as written; §3b's check names it, so it never reaches the writer."""
    assert _parse_target(target, tmp_path)["target_version"] == pin
    code, out = _check_version(pin)
    assert code == 1 and out["valid"] is False
    [error] = out["errors"]
    assert error["message"].startswith(f"target_version {pin!r} is {kind} only: write the full X.Y.Z")


@pytest.mark.parametrize("target,pin", [("requests==2.31.0", "2.31.0"), ("owner/repo@1.2.0", "1.2.0"),
                                        ("@scope/name@2.1.0", "2.1.0")])
def test_a_full_pin_parse_target_hands_back_passes_the_check(target, pin, tmp_path):
    assert _parse_target(target, tmp_path)["target_version"] == pin
    code, out = _check_version(pin)
    assert code == 0 and out["normalized"] == {"target_version": pin}


def test_a_typed_quote_reaches_the_check_as_data():
    """The quoted heredoc passes the JSON as written: a quote in the answer is a value to refuse, not shell."""
    code, out = _check_version("it's \"18\"")
    assert code == 1 and "does not look like semver" in out["errors"][0]["message"]


def test_every_version_passes_the_check_before_it_is_kept():
    text = _read(GATHER_INTENT)
    section = _section(text, "### 3b. Gather Target Version")
    assert ("For a version typed here, or one §3.1 pre-filled (from parse-target or from the free-form answer)"
            in section)
    # The prose regex is gone: the script holds the one shape rule.
    for gone in ("If user provides a version", "Validate the shape against", r"^v?\d+", "inline regex"):
        assert gone not in text, gone
        assert gone not in _read(REFERENCES / "version-resolution.md"), gone
    [valid] = [line for line in section.splitlines() if line.startswith("- **Exit 0** (`valid: true`)")]
    assert "store it as `target_version`" in valid and "Acknowledge a pre-filled one" in valid
    [invalid] = [line for line in section.splitlines() if line.startswith("- **Exit 1** (`valid: false`)")]
    assert "keep nothing" in invalid and '`"{message}, or leave blank to auto-detect."`' in invalid
    # Both parse-target routes hand their pin to the check instead of keeping it.
    routes = _section(text, "#### 3.1 Collect target")
    [github] = [line for line in routes.splitlines() if line.startswith("  - `github` →")]
    [package] = [line for line in routes.splitlines() if line.startswith("  - `package` or `registry-page`")]
    assert "which §3b checks before it keeps it" in github
    assert "a partial pin (`owner/repo@1.2`) is only a hint" in github
    assert "pre-fills `target_version` the same way (`react@18` is a partial pin)" in package


# --------------------------------------------------------------------------
# Step 2 shows its analysis once (step 5b leanness-1)
# --------------------------------------------------------------------------


def test_step_two_shows_its_analysis_once_in_the_summary():
    text = _read(ANALYZE_TARGET)
    rules = _section(text, "## Rules")
    assert "- **One display.** The §5 summary is this step's one display of the analysis." in rules
    progress = {"### 2. Read Repository Structure": "Display `Reading the repository structure...`",
                "### 3. Detect Primary Language": "Display `Detecting the language...`",
                "### 4. List Top-Level Modules and Exports": "Display `Listing the exports...`",
                "#### 4.3 Output format (both paths)": "Display `Picking the top-level modules...`"}
    for heading, line in progress.items():
        assert line in _section(text, heading), heading
    # No result block before §5: §4.4's semantic signals are the one display that stays where it is.
    before = text[text.index("\n### 2. Read Repository Structure\n"):text.index("\n#### 4.4 Semantic Signals")]
    before += text[text.index("\n### 4b. Detect Source Version\n"):text.index("\n### 5. Report Analysis Summary\n")]
    for gone in ('"**Repository Structure:**', '"**Detected language:**', '"**Top-Level Modules',
                 '"**Target version:**', "Display: \"**Detected version:**", "to the user"):
        assert gone not in before, gone
    summary = _section(text, "### 5. Report Analysis Summary")
    # #1138: both counts as the extractor wrote them in {run_dir}/extract.json
    for needle in ("**Package:** {package_name} ({dependency_count} dependencies)",
                   "**Public Exports/Entry Points ({export_count}):**",
                   "and `dependency_count` and `export_count` as `{run_dir}/extract.json` holds them",
                   "**Detected language:** {the detector's language} ({confidence}, {detection_source})",
                   "**Extraction warnings:**", "- Target version: {target_version} (user-specified)",
                   "- Detected version: {the §4b version", "differs from your target version ({target_version})",
                   ("{bulleted list of the §4.3 exports, each name once (for Java, Kotlin and Swift, once per "
                    "file that declares it, as `export_count` counts them)}"), "each with its one-line description"):
        assert needle in summary, needle
    # The detected version shows on every run; only the target version line hangs on a pin.
    assert (summary.index("- Detected version:") < summary.index("{If `target_version` was provided in step 01:}")
            < summary.index("- Target version:"))


def test_step_three_recaps_the_analysis_only_when_step_two_did_not_just_show_it():
    context = _section(_read(SCOPE_DEFINITION), "### 1. Present Scope Context")
    assert "In the same turn as step 2's §5 summary (or its §0 note on a docs-only target)" in context
    assert ("Show the recap when step 4's `[R]` came here without step 2 running in this turn: a plain revise, "
            "a later `[R]` on a ratify run (`ratify_analyzed`), or a docs-only ratify run or resumed draft."
            in context)
    recap = context[context.index("{Recap:}"):context.index("{End of recap.}")]
    for line in ("- **Target:**", "- **Language:**", "- **Modules found:**"):
        assert line in recap, line
    after = context[context.index("{End of recap.}"):]
    assert "- **Your intent:**" in after and "- **Your initial scope hints:**" in after
    assert "Anything wrong in the analysis?" in after


# --------------------------------------------------------------------------
# One wait at each stage boundary, no dead branches (#599)
# --------------------------------------------------------------------------


def test_step_two_hands_off_in_the_same_turn():
    handoff = _section(_read(ANALYZE_TARGET), "### 6. Proceed to Scope Definition")
    assert "In the same turn as the §5 summary" in handoff and "{nextStepFile}" in handoff
    for gone in ("Pause briefly", "brief pause", "Menu Handling Logic", "soft auto-proceed"):
        assert gone not in handoff, gone
    # The corrections the pause invited land at step 3's first answer.
    context = _section(_read(SCOPE_DEFINITION), "### 1. Present Scope Context")
    assert "Anything wrong in the analysis?" in context


def test_step_one_ends_on_one_message_and_one_wait():
    text = _read(GATHER_INTENT)
    summary = _section(text, "### 7. Summarize Gathered Intent")
    assert "Ready to analyze" not in summary and "in one message, and wait once" in summary
    description = _section(text, "### 7b. Synthesize Skill Description")
    assert "Wait for" not in description and "Soft sentence-count check" not in description
    menu = _section(text, "### 8. Present MENU OPTIONS")
    [accept] = [line for line in menu.splitlines() if line.startswith("- IF C:")]
    assert "runs past three sentences" in accept


def test_step_three_ends_on_one_message_and_no_menu():
    """#1136 (enhancement-2): the §5 summary does not wait, and step 4 holds the scripts and assets intent."""
    text = _read(SCOPE_DEFINITION)
    summary = _section(text, "### 5. Summarize Scope Decisions")
    assert ("Show this summary with no wait: step 4 shows the whole brief next and is the one scope confirmation"
            in summary)
    assert "### 5b." not in text and "Scripts & Assets Intent" not in text
    review = _section(_read(CONFIRM_BRIEF), "### 2. Present Brief for Review")
    [scripts] = [line for line in review.splitlines() if line.startswith("Scripts:    ")]
    [assets] = [line for line in review.splitlines() if line.startswith("Assets:     ")]
    assert "{scripts_intent, with (default) when unset}" in scripts
    assert "{assets_intent, with (default) when unset}" in assets
    # The [R] re-probe cache saved one round of five-second HEAD requests.
    assert "byte-identical" not in text and "cache" not in text.lower()


def test_confirm_brief_states_each_menu_rule_once():
    rules = _section(_read(CONFIRM_BRIEF), "#### Execution rules:")
    bullets = [line for line in rules.splitlines() if line.startswith("- ")]
    assert len(bullets) == 1 and bullets[0].startswith("- **GATE [default: C]**"), bullets


# --------------------------------------------------------------------------
# The customization surface (#596)
# --------------------------------------------------------------------------


def _workflow() -> dict:
    return tomllib.loads(_read(CUSTOMIZE))["workflow"]


def test_customize_toml_offers_only_settings_that_take_effect():
    workflow = _workflow()
    assert set(workflow) == {"activation_steps_prepend", "activation_steps_append", "persistent_facts",
                             "description_voice_examples_path", "scope_templates_path", "on_complete"}
    for path in SKILL_FILES + [CUSTOMIZE]:
        text = _read(path)
        assert "brief_schema_path" not in text and "briefSchemaPath" not in text, path.name
    # The brief contract's prose copy is loaded directly, never through an override.
    for path in (CONFIRM_BRIEF, REFERENCES / "write-brief.md"):
        assert "`shared/references/skill-brief-schema.md`" in _read(path), path.name


def test_every_path_scalar_names_its_real_default_and_reaches_a_stage():
    workflow = _workflow()
    skill = _read(SKILL_MD)
    stages = "".join(_read(path) for path in SKILL_FILES if path != SKILL_MD)
    for key, value in workflow.items():
        if not key.endswith("_path"):
            continue
        assert value and (SKILL_DIR / value).is_file(), (key, value)
        # An override that sets the scalar to "" wins the merge: SKILL.md falls back to the same default.
        [(binding, default)] = re.findall(rf"`\{{([A-Za-z]+)\}}` ← `workflow\.{key}`, else `([^`]+)`", skill)
        assert default == value, (key, default, value)
        assert f"`{{{binding}}}`" in stages, binding
    assert "taking the bundled default when the merged value is empty or absent" in _section(skill, "## On Activation")
    flat = " ".join(line.lstrip("#").strip() for line in _read(CUSTOMIZE).splitlines())
    assert "An empty string means the default named below." in flat


def test_customize_toml_header_and_hook_comments_match_activation():
    text = _read(CUSTOMIZE)
    assert "# Team overrides:     {project-root}/_bmad/custom/skf-brief-skill.toml\n" in text
    assert "# Personal overrides: {project-root}/_bmad/custom/skf-brief-skill.user.toml\n" in text
    assert "(under {project-root})" not in text
    prepend = text[:text.index("activation_steps_prepend = []")].rstrip().rsplit("\n\n", 1)[-1]
    flat = " ".join(line.lstrip("#").strip() for line in prepend.splitlines())
    assert "uv probe" not in flat and "On Activation step 3" in flat
    assert "after config.yaml is loaded" in flat
    # The bundled persistent fact can be dropped, and the customization helper applies the drop (#1106).
    facts = text[:text.index("\npersistent_facts = [")].rstrip().rsplit("\n#\n", 1)[-1]
    assert '"!file:{project-root}/**/project-context.md"' in facts
    assert "`--facts` has applied each `!` entry, which drops each earlier entry it names" in _read(SKILL_MD)


@pytest.mark.parametrize("path", [pytest.param(path, id=path.name)
                                  for path in (PREFLIGHT, GATHER_INTENT, HEADLESS_ARGS, RATIFY)])
def test_step_one_files_resolve_each_helper_they_call(path):
    """Moving a section between files moves the helper path its helper call needs."""
    text = _read(path)
    front = _frontmatter(path)
    body = text[text.index("\n---\n", 4):]
    assert "ProbeOrder" not in front, path.name
    for stem in set(re.findall(r"\{([a-z][A-Za-z]+)Helper\}", body)) - {"emitEnvelope"}:
        assert re.search(rf"^{stem}Helper: '\{{project-root\}}/_bmad/skf/scripts/skf-[a-z-]+\.py'$", front, re.M), \
            (path.name, stem)


def test_include_globs_that_span_workspaces_select_none():
    """Dogfood finding include-glob-several-workspaces: step 2 §1b's headless GATE auto-selected the workspace an
    `include` glob begins with, and said nothing when the globs begin with the paths of several. Then it selects
    none: `monorepo_workspace` stays unset, the analysis runs at the repo root, and a warn line names the
    workspaces. The ratify rule, which selects from the hydrated `scope.include`, takes the same case."""
    workspaces = _section(_read(ANALYZE_TARGET), "### 1b. Detect Monorepo / Workspace Layout")
    [gate] = [line for line in workspaces.splitlines() if line.startswith("**GATE [default: the workspace an")]
    warning = "warn: include globs span workspaces {names}; analyzing at repo root"
    # Review round 3 of PR #1329: one rule for every nesting. The deepest workspace that begins every glob aimed at a
    # workspace is selected, so a glob aimed at crates/core/macros selects it, the pair core + core/macros selects
    # core, and the siblings core/macros + core/derive select core too; only globs no workspace begins all span.
    for needle in ("take those that begin with a workspace's path and a `/` (`packages/sdk/src/**` begins with "
                   "`packages/sdk`), and auto-select the deepest workspace whose path and a `/` begin every one of them",
                   "`crates/core/macros/src/**` alone selects `crates/core/macros`, even though `crates/core` is a "
                   "workspace too",
                   "with `crates/core/src/**` beside it, `crates/core`",
                   "`crates/core/macros/src/**` with `crates/core/derive/src/**`, two workspaces inside `crates/core`, "
                   "selects `crates/core`, which begins both",
                   "When no workspace begins them all, select none: leave `monorepo_workspace` unset and analyze at "
                   "the repo root, which every glob is relative to;",
                   f'log `"{warning}"`, with `{{names}}` the names of those workspaces joined by `, `',
                   f"write it to `{{run_dir}}/warning.txt` with a file write, never `echo`, and run {RECORD_FILE}",
                   "Otherwise (no `include` glob begins with a workspace's path) default to repo root"):
        assert needle in gate, needle
    assert gate.index("auto-select the deepest workspace") < gate.index("When no workspace begins them all")
    assert gate.index("When no workspace begins them all") < gate.index("Otherwise")
    rules = _section(_read(ANALYZE_TARGET), "## Rules")
    [ratify] = [line for line in rules.splitlines() if line.startswith("- **Ratify run (`ratify_mode: true`):**")]
    assert ("§1b selects, without asking, the workspace its GATE's rule picks from the hydrated `scope.include` "
            "globs: the deepest workspace whose path and a `/` begin every glob that begins with a workspace's path "
            "(the repo root when no glob does, and the repo root when no workspace begins them all, with "
            "`monorepo_workspace` unset and the warning §1b's GATE records for that case).") in ratify
