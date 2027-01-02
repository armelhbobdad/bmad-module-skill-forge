#!/usr/bin/env python3
"""Prose pins: update-skill reads a remote skill at the commit it tracks.

A skill forged from a remote repository records, as its `source_root`, the
clone SKF keeps for that repository, which every SKF run moves. These tests
keep update-skill's step files on the contract of skf-source-tree.py:

- init.md reads the source fields from metadata.json, runs the helper's
  `open` before change detection in every mode but gap-driven, binds every
  field it consumes, halts `blocked` (`init:source-tree`) when no commit
  can be read, releases the run lock only when the run took it, and shows
  the commit change in the baseline;
- detection takes modified files from git's file list, re-extraction reads
  only the tree (never the gh contents API, zread or deepwiki) and skips ccc
  ranking there, merge and write copy files from the tree;
- write records the commit it read, never writes the tree's path, and moves
  the workspace clone with the helper's `advance` (never a halt);
- the report, the health check, SKILL.md, the envelope schema, the docs and
  the knowledge files say the same, and remote-source-resolution.md, the
  update-skill copy of create-skill's clone steps, is gone;
- a gap-driven spot-check under `--allow-workspace-drift` with HEAD off the
  pinned commit moves or pins no line, every new or modified export halts in
  gap-driven.md before merge (its line, signature, parameters and return type could
  only come from HEAD), write.md §3b runs no ast-grep recipe there, and a
  cited new export whose spot-check pins a line gets its provenance entry.

They also pin how a gap-driven run routes a test report's gaps and records
what it did:

- a split-body consistency finding (a `Source:` inside the skill package) is
  a structural fix that edits the file its `package_citation` names, never a
  modified export;
- a blocking gap with no citation that pins a line and no path to scan halts
  in gap-driven.md with `halted-for-remediation-path`, `--dry-run` included,
  one severity rule holds in gap-driven.md and write, and write's defensive
  halt has a documented status;
- the update bookkeeping has one home in provenance-map.json, with an
  `update_type` for each mode, and an update removes the copy an older SKF
  version left in metadata.json;
- a reference app's stats are recomputed with `--shape reference-app`, and
  both documented stats calls run through the helper as written.

And they pin the helpers update-skill hands its deterministic work to:

- skf-run-lock.py takes the run lock in init.md, renews it before merge.md
  writes the skill (halting when this run no longer holds it,
  even when the renewal took the lock again), and releases it at every exit
  after it (init.md §1b's release contract, SKILL.md's Workflow Rules and the
  health check), by the owner acquire printed; no step keeps a PID, `kill -0`
  or `rm -f` lock, and the documented calls run against the helper;
- skf-skill-inventory.py `version` compares the source's version in init.md
  and gives merge.md the next patch version;
- the verifier's definition-line rules find the spot-check's definition
  lines inside gap-records, its `kind-at` looks up node kinds in write.md
  §3b and §6, its `fix`
  applies §6's citation and line fixes, and §6 skips the export set diff
  for a reference app, both through the helper and in the by-hand fallback;
- every path a documented helper call passes sits in double quotes;
- re-extract's Forge tier runs the recipe runner (skf-extract-public-api.py
  --mode full) over the changed files, and gap-spot-check.md §4a over its file set
  without the brief's scope; the per-file workers take their exports from its
  output;
- under the drift override, write.md §3b keeps the public API counts
  metadata.json records, and a rescope halts at the drift gate, naming the
  amendment step 2 left in the skill brief.

And how a run reads a test report and detects drift through scripts:

- init.md finds the test report with skf-find-test-report.py (a result file
  naming a deleted report is no input), and a normal run offers a FAIL or
  PASS_WITH_DRIFT report newer than the skill and not yet applied ([G]/[S],
  the default by verdict, an `unconsumed-test-report` warning headless),
  which the no-change report then points to; write.md stamps
  generation_date to the second and records the report a repair applied;
- gap-driven.md §1 reads the gaps through skf-parse-gaps.py, a hard-gate
  blocked report through its ledger, and routes each by its ledger category,
  every category exactly once, warning for each gap it does not route;
  gap-spot-check.md §4a scans the paths the helper resolved, and a Medium missing
  export gets targeted re-extraction without halting the run;
- Category A comes from skf-classify-changed-files.py (no brief and no
  provenance map included), Category B from one recipe runner run, which
  step 3 reuses, and skf-structural-diff.py, in order A, B, C, and §3's
  build maps them; §1b comes from skf-resolve-authoritative-files.py resolve
  --provenance-map; the helpers pass their JSON through one run folder,
  which step 7 removes, and every documented call runs as written.

And the leaner stage chain (#599, #600, #596 update parts):

- there is no validate stage: merge chains to write, skill-check runs once,
  in verify-publish.md §7, which re-checks the [MANUAL] blocks after its
  edits; the active link moves to the new version only after §6 and §7, the
  last checks that can halt, and §10 then closes the rollback window; the
  report reads the Validation Summary write.md recorded;
- the headless contract lives in references/invocation-contract.md, its
  Gates row lists the gates the stages raise, and every step and section
  the stage files cite exists under the Stages table's numbering;
- persistent_facts keeps its project-context.md default with a documented
  way to drop it, and the one static rule file holds no copy of merge.md.

And the step 5b round 1 fixes: a repair with no provenance map halts before
any gate and a headless degraded run goes through all of init.md; write.md
§3 states no copy of what `apply` writes, §3b counts the public API with the
recipe runner; `build` types Category D's rows itself (a tracked document
included), `records` builds step 3's records, parse-gaps' `map_match` does
the spot-check's map lookup, and a headless run's result line is its last.

And the step 5b round 2 fixes: parse-gaps' `translate` writes gap-driven.md
§1's change manifest and asks only what it cannot decide; build-change-
manifest's `gap-records` runs §4's spot-checks, the drift gate and the
routing to §4a, matches §4a's records and writes the verification records;
and detect-changes §1c skips a skill built without a brief.

And the step 5b round 3 fix: a headless gap-driven run records rule R1's
document or rescope answer for each gap under the schema's
`gap-driven.rescope` gate, which the Gates row and the report name.

And the #685 and #686 fixes: detect-changes §1 binds the scope type, the
brief's when metadata.json records none, for Category B's runner; under
public-api, merge, write.md's `exports[]` and `apply` keep only the names
`records` marks public; the manifest names the file a moved export left.

And the #934 fix: verify-publish.md §7 captures skill-check's stdout,
stderr and exit code in the run folder and records the `Security` row from
them by Quick Skill's rule, the first that applies: SKIP, WARN, then PASS.

And the #901 fix: verify-publish.md §7 hashes SKILL.md before and after the
guarded `--fix` call and re-reads it when the two hashes differ, since
skill-check 1.2.0's JSON lists no fix.

And the #1116 fix: every step file declares `emitEnvelopeHelper` and
`runStateHelper` (merge.md, which renews the run lock, also
`runLockHelper`) and resolves a helper a compaction unbound from them,
each halt procedure runs the `{runStateHelper}` `halt` call itself, and
report.md §5b binds a lost `{onCompleteCommand}` through the customization
helper before the hook.

And the #1195 fix: each halt procedure leaves the `halt` call's work to the
helper, no call site reprints a helper's output or steps (the drift gate's
reasons are gap-records'), the no-skill prompt asks one question, merge.md
loads no rules file and keeps one Priority for Category D, and SKILL.md's
provenance rule is the one the stages keep.

Every slicer asserts its markers, so a renamed heading fails instead of
passing vacuously.
"""

from __future__ import annotations

import argparse
import importlib.util
import inspect
import io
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

# Which ast-grep the real runs expect: package.json's test:python pin, or
# ast-grep's minimum under SKF_AST_GREP_AT_MINIMUM=1 (test/ast_grep_pin.py).
_AST_GREP_PIN_SPEC = importlib.util.spec_from_file_location("ast_grep_pin", REPO_ROOT / "test" / "ast_grep_pin.py")
AST_GREP_PIN = importlib.util.module_from_spec(_AST_GREP_PIN_SPEC)
_AST_GREP_PIN_SPEC.loader.exec_module(AST_GREP_PIN)

SRC = REPO_ROOT / "skills"
UPDATE = SRC / "skf-update-skill"
REFS = UPDATE / "references"
INIT = REFS / "init.md"
DETECT = REFS / "detect-changes.md"
RE_EXTRACT = REFS / "re-extract.md"
# Gap-driven mode's stage file: it stands in for steps 2 and 3 when init.md §8 routes a repair to it (#600).
GAP = REFS / "gap-driven.md"
MERGE = REFS / "merge.md"
WRITE = REFS / "write.md"
# #1196: the stages and sub-references the five largest stage files split into, at the seams the spec names
LOAD_BASELINE = REFS / "load-baseline.md"
RECONCILE = REFS / "reconcile-scope.md"
GAP_CHECK = REFS / "gap-spot-check.md"
MERGE_WRITE = REFS / "merge-write.md"
VERIFY = REFS / "verify-publish.md"
WRITE_META = REFS / "write-metadata.md"
BODY_SPLIT = REFS / "body-split.md"
# where write.md §2 starts: on the write inputs, with no run-lock renewal before them (#1194)
WRITE_TWO_LEAD = "Prepare what §3's `apply` and §3b's `metadata` call read"
REPORT = REFS / "report.md"
HEALTH = REFS / "health-check.md"
SKILL = UPDATE / "SKILL.md"
CONTRACT = REFS / "invocation-contract.md"
HELPER = SRC / "bmod-skf" / "scripts" / "skf-source-tree.py"
STATS_HELPER = SRC / "bmod-skf" / "scripts" / "skf-render-metadata-stats.py"
# write-metadata.md §3b's stats call of a library skill: the one with no --shape
STATS_LIBRARY = ('| uv run {renderMetadataStatsHelper} "{forge_version}/provenance-map.json" '
                 '--lists "{run_dir}/metadata-lists.json" -o "{run_dir}/stats.json"')
SCHEMA = SRC / "bmod-skf" / "scripts" / "schemas" / "skf-update-result-envelope.v1.json"
INSTALL_TEST = REPO_ROOT / "test" / "test-installation-components.js"

# Where SKF installs the module root `skills/bmod-skf/scripts/` holds: every `*Helper` key names one path under it.
MODULE_ROOT = "{project-root}/_bmad/skf/scripts/"
# The dev-checkout path a helper key once listed second: no stage names it any more.
CHECKOUT_SCRIPTS = "{project-root}/skills/bmod-skf/scripts/"


def _module_path(name: str) -> str:
    """The one path a stage's `*Helper` key gives an SKF script or shared file: under the installed module root."""
    return MODULE_ROOT + name


def _in_checkout(installed: str) -> Path:
    """The file of this checkout that a module-root path installs from."""
    assert installed.startswith(MODULE_ROOT), installed
    return SRC / "bmod-skf" / "scripts" / installed.removeprefix(MODULE_ROOT)


TREE_PATH = _module_path("skf-source-tree.py")
DRIFT_PATH = _module_path("skf-check-workspace-drift.py")
HALT_PROCEDURE = "**Halt procedure.**"
HALT_CALL = 'uv run {runStateHelper} halt --run-dir "{run_dir}"'
HALT_FLAGS = ('[--tree "{source_tree}"]',
              "[--lock \"{forge_data_folder}/{skill_name}/.skf-update.lock\" --owner '{lock_owner}']",
              "[--emit] <<'SKF_JSON'")
STEP_FILES = (INIT, LOAD_BASELINE, RECONCILE, DETECT, GAP, GAP_CHECK, RE_EXTRACT, MERGE, MERGE_WRITE, WRITE, VERIFY)
# #1196: a stage split out of a step keeps that step's error.phase prefix
HALT_PHASE = {INIT: "init", LOAD_BASELINE: "init", RECONCILE: "detect-changes", DETECT: "detect-changes",
              GAP: "re-extract", GAP_CHECK: "re-extract", RE_EXTRACT: "re-extract", MERGE: "merge",
              MERGE_WRITE: "merge", WRITE: "write", VERIFY: "write"}
# nothing before load-baseline.md §6b binds `{source_tree}`, and a repair never does: these halts pass no --tree
NO_TREE_STEPS = (INIT, GAP, GAP_CHECK)
# a halt here can follow merge-write.md §6b's `begin`, so the helper first rolls back what the run wrote
ROLLBACK_STEPS = (MERGE_WRITE, WRITE, VERIFY)
OPEN_BINDINGS = {
    "{source_tree_status}": "status",
    "{source_tree_reason}": "reason",
    "{source_tree_message}": "message",
    "{source_tree}": "tree",
    "{workspace_clone}": "clone",
    "{target_ref}": "target_ref",
    "{target_commit}": "target_commit",
    "{source_moved}": "moved",
    "{source_diff_status}": "diff_status",
    "{source_changed_files}": "changed_files",
    "{source_changed_counts}": "changed_counts",
    "{source_tree_warnings}": "warnings",
}
ADVANCE_BINDINGS = {
    "{advance_status}": "status",
    "{advance_skip_reason}": "skip_reason",
    "{advance_head}": "head_sha",
    "{advance_log}": "log_message",
    "{advance_warnings}": "warnings",
}
NEW_WARNINGS = ("source-tree:", "source-not-fetched", "source-version-lower", "file-diff-unavailable",
                "workspace-clone-not-updated", "target-ref-not-recorded")
# The envelope enums: no new status; init.degraded-rebuild, which init.md §4 records under --allow-degraded,
# joined the gates when the emitter began to check every decision against the schema, and gap-driven.rescope,
# which gap-driven.md's rule R1 records headless, in step 5b fix round 3. #1194 dropped merge.clean-merge-gate with
# merge.md §8's [C], and added merge.manual-conflict, the [K] merge.md §4 records for a headless POSITION conflict.
STATUS_ENUM = ["success", "no-changes", "detect-only", "dry-run", "halted-for-workspace-drift",
               "halted-for-brief-refinement", "halted-for-audit", "halted-for-remediation-path",
               "halted-for-manual-mismatch", "halted-for-write-failure", "halted-for-concurrent-run", "blocked"]
GATE_ENUM = ["init.update-confirmation", "init.degraded-rebuild", "detect-changes.promoted-doc-prompt",
             "detect-changes.scope-expansion", "detect-changes.deletion-ratio", "gap-driven.rescope",
             "merge.manual-conflict"]
FLAG_RE = re.compile(r"--[a-z][a-z-]*")
GIT_MOVE_RE = re.compile(r"^\s*git\b.*\b(fetch|checkout|clone|worktree)\b")


def _read(path: Path) -> str:
    assert path.is_file(), f"missing file: {path}"
    return path.read_text(encoding="utf-8")


def _from(text: str, start: str) -> str:
    """From `start`, found exactly once, to the end of the file: a split stage's last section (#1196)."""
    assert text.count(start) == 1, f"start marker not found exactly once: {start!r}"
    return text[text.index(start):]


def _slice(text: str, start: str, end: str) -> str:
    assert text.count(start) == 1, f"start marker not found exactly once: {start!r}"
    i = text.index(start)
    j = text.find(end, i + len(start))
    assert j != -1, f"end marker {end!r} not found after {start!r}"
    section = text[i:j]
    assert section.strip(), f"empty slice between {start!r} and {end!r}"
    return section


def _frontmatter(text: str) -> str:
    assert text.startswith("---\n"), "no frontmatter"
    return text[4:text.index("\n---\n", 4) + 1]


def _comment_before(frontmatter: str, key: str) -> str:
    lines = frontmatter.splitlines()
    [index] = [i for i, line in enumerate(lines) if line.startswith(f"{key}:")]
    comment = []
    for line in reversed(lines[:index]):
        if not line.startswith("#"):
            break
        comment.insert(0, line)
    assert comment, f"no comment above {key}"
    return "\n".join(comment)


def _fence(text: str, start: str) -> str:
    """The fenced block that holds `start`."""
    i = text.index(start)
    open_ = text.rindex("```", 0, i)
    body = text.index("\n", open_) + 1
    block = text[body:text.index("```", body)]
    assert start in block, f"{start!r} is not inside a fenced block"
    return block


_MODULE = None


def _helper():
    global _MODULE
    if _MODULE is None:
        assert HELPER.is_file(), f"missing helper: {HELPER}"
        spec = importlib.util.spec_from_file_location("skf_source_tree_prose", HELPER)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _MODULE = module
    return _MODULE


def _subparser_flags(name: str) -> set[str]:
    parser = _helper()._build_parser()
    sub = next(a for a in parser._actions if isinstance(a, argparse._SubParsersAction))
    return {s for a in sub.choices[name]._actions for s in a.option_strings if s not in ("-h", "--help")}


def _init_6b() -> str:
    return _slice(_read(LOAD_BASELINE), "### 6b. Prepare the Source Tree", "### 6c.")


def _halt_procedure(path: Path) -> str:
    """The **Halt procedure.** block a step file states once, above its sections."""
    return _slice(_read(path), HALT_PROCEDURE, "\n### ")


def _skill_binding(name: str) -> str:
    """The module-root script SKILL.md On Activation binds `{name}` to, for every stage."""
    line = next(line for line in _read(SKILL).splitlines() if f"`{{{name}}}` ←" in line)
    return re.search(r"← (\{project-root\}/_bmad/skf/scripts/[^\s`]+\.py)", line).group(1)


def _write_9() -> str:
    return _slice(_read(VERIFY), "### 9. Move the Workspace Clone", "### 10.")


# --------------------------------------------------------------------------
# init.md
# --------------------------------------------------------------------------


@pytest.mark.parametrize("path, halts", [(LOAD_BASELINE, True), (VERIFY, False), (HEALTH, False)],
                         ids=["load-baseline", "verify-publish", "health"])
def test_helper_paths_declared(path, halts):
    frontmatter = _frontmatter(_read(path))
    assert yaml.safe_load(frontmatter)["sourceTreeHelper"] == TREE_PATH
    # one module-root path, and no checkout fallback anywhere
    assert CHECKOUT_SCRIPTS not in _read(path) and "{project-root}/src/" not in _read(path)
    comment = _comment_before(frontmatter, "sourceTreeHelper")
    if halts:
        assert "HALT if it is missing" in comment
    else:
        assert "skip the call" in comment and "HALT" not in comment
    if path == VERIFY:
        assert yaml.safe_load(frontmatter)["checkWorkspaceDriftHelper"] == DRIFT_PATH
        drift = _comment_before(frontmatter, "checkWorkspaceDriftHelper")
        assert "HALT" not in drift
        # §6b passes --drift-helper only when it resolved; the advance still runs.
        assert "run the advance without `--drift-helper`" in drift and "skip the advance" not in drift


def test_init_section_order():
    text = _read(LOAD_BASELINE)
    marks = ["### 6. Resolve the Source", "### 6b. Prepare the Source Tree", "### 6c. Detect the Source Version",
             "### 7. Present Baseline Summary"]
    for mark in marks:
        assert text.count(mark) == 1, mark
    assert [text.index(m) for m in marks] == sorted(text.index(m) for m in marks)


def test_init_6_reads_metadata():
    text = _read(LOAD_BASELINE)
    six = _slice(text, "### 6. Resolve the Source", "### 6b.")
    assert "from the `metadata.json` loaded in init.md §2" in six
    for field in ("source_repo", "source_ref", "source_commit"):
        assert f"`{{{field}}}` ← `{field}`" in six, field
    assert ('run `uv run {sourceRootHelper} resolve --metadata "{resolved_skill_package}/metadata.json" '
            '--project-root "{project-root}"`. Bind `{source_root}` ← its `source_root`, the absolute path') in six
    assert "**Docs-only skill**" in six and "**Gap-driven mode**" in six and "run §6b" in six
    assert "From provenance map" not in text + _read(INIT)
    assert "Source path from provenance map" not in text + _read(INIT)


def test_init_6b_flags_match_parser():
    open_flags = set(FLAG_RE.findall(_fence(_init_6b(), "uv run {sourceTreeHelper} open")))
    # the three by hand are for a caller with no metadata.json: the step's helper reads the fields from the file
    assert _subparser_flags("open") - open_flags == {"--source-repo", "--source-ref", "--pinned-commit"}
    assert open_flags <= _subparser_flags("open") and "--metadata" in open_flags
    advance_flags = set(FLAG_RE.findall(_fence(_write_9(), "uv run {sourceTreeHelper} advance")))
    assert advance_flags <= _subparser_flags("advance")
    assert "--metadata" in advance_flags
    assert _subparser_flags("advance") - advance_flags == {"--lock-timeout", "--source-repo", "--expect-commit"}
    health = _read(HEALTH)
    call = re.search(r"`uv run \{sourceTreeHelper\} close ([^`]*)`", health)
    assert call, "health-check runs no close"
    assert set(FLAG_RE.findall(call.group(1))) == _subparser_flags("close")


def test_init_6b_binds_every_consumed_field(tmp_path):
    six_b = _init_6b()
    helper = _helper()
    code, out = helper.open_tree(helper._build_parser().parse_args(["open", "--source-repo", "./x"]))
    assert code == 0 and out["status"] == "skipped"
    for flag, field in OPEN_BINDINGS.items():
        assert f"`{flag}` ← `{field}`" in six_b, flag
        assert field in out, field
    consumers = {
        DETECT: ["{source_changed_files}", "{source_diff_status}"],
        VERIFY: ["{workspace_clone}", "{target_commit}", "{source_tree}"],
        REPORT: ["{source_moved}"],
        HEALTH: ["{source_tree}"],
        RE_EXTRACT: ["{source_tree_status}"],
    }
    for path, flags in consumers.items():
        text = _read(path)
        for flag in flags:
            assert flag in text, (path.name, flag)
    write_9 = _write_9()
    result = helper.advance(helper._build_parser().parse_args(
        ["advance", "--clone", str(tmp_path / "c"), "--source-repo", "acme/lib", "--target", "xyz"]))
    assert result["skip_reason"] == "invalid-target"
    for flag, field in ADVANCE_BINDINGS.items():
        assert f"`{flag}` ← `{field}`" in write_9, flag
        assert field in result, field


def test_init_6b_dispatch_and_halt_contract():
    six_b = _init_6b()
    for token in ("**`ready`**", "**`offline`**", "**`skipped`**", "**`unavailable`**",
                  'phase: "init:source-tree"', "source-not-fetched: {source_tree_message}",
                  "target-ref-needs-remote-source", "helper-failed",
                  '**Every §6b HALT** runs the halt procedure with `status: "blocked"`',
                  "No `headless_decisions[]` entry", "never writes to the shared clone",
                  "bind `{source_root}` ← `{source_tree}`"):
        assert token in six_b, token


def test_init_6b_reasons_and_time_limit():
    """The reasons init.md lists are the helper's, and both calls pass one time limit."""
    six_b = _init_6b()
    unavailable = _slice(six_b, "- **`unavailable`** (exit 3):", "\n")
    start = unavailable.index("(`{source_tree_reason}` is ")
    listed = re.findall(r"`([a-z]+(?:-[a-z]+)+)`", unavailable[start:unavailable.index(")", start)])
    assert listed == list(_helper().OPEN_REASONS)
    assert "When it is `timed-out`" in unavailable and "run the command once more" in unavailable
    assert "Bind `{tree_timeout}`" in six_b and "`100`" in six_b
    assert "longest timeout your shell tool allows" not in _read(INIT)
    assert '--timeout "{tree_timeout}"' in _fence(six_b, "uv run {sourceTreeHelper} open")
    assert '--timeout "{tree_timeout}"' in _fence(_write_9(), "uv run {sourceTreeHelper} advance")
    assert "skf-source-tree.py did not finish" in six_b and "did not run" not in six_b
    assert "letter case does not matter" not in six_b
    trouble = _slice(_read(REPO_ROOT / "docs" / "troubleshooting.md"),
                     "### Update Skill stops with `blocked` before detecting changes", "\n### ")
    for reason in (*_helper().OPEN_REASONS, "helper-failed", "target-ref-needs-remote-source"):
        assert f"`{reason}`" in trouble, reason
    assert "`--target-ref` was passed (it always needs the network)" in trouble


def test_init_rules_release_contract_and_read_only_promise():
    text = _read(INIT)
    rules = _slice(text, "## Rules", "## Steps")
    assert "except the flat-to-versioned migration" in rules
    # #1196: the private source tree is load-baseline.md's write, so its Rules carry that exception
    assert "except the private source tree §6b prepares" in _slice(_read(LOAD_BASELINE), "## Rules", "## Steps")
    guard = _slice(text, "### 1b. Concurrency Guard", "### 2.")
    assert "never writes to the shared workspace clone" in guard
    assert "source-resolution-protocols.md:" not in text
    assert guard.count("**Release contract:**") == 1
    release = guard[guard.index("**Release contract:**"):]
    assert "§6b source tree" in release
    assert "The private source tree load-baseline.md §6b prepares has its own contract" in release
    baseline = _read(LOAD_BASELINE)
    four = _slice(baseline, "### 4. Load Provenance Map", "### 5.")
    six = _slice(baseline, "### 6. Resolve the Source", "### 6b.")
    for section in (four, six):
        assert "HALT (halt procedure:" in section or "HALT instead (halt procedure:" in section
        assert "rm -f" not in section and "emit `SKF_UPDATE_RESULT_JSON`" not in section
    # the halt procedure releases only a lock §1b took (the read-only modes take none), and a tree §6b made: init.md
    # halts before load-baseline.md §6b binds one, so it passes no --tree (#1196)
    procedure = _halt_procedure(INIT)
    assert "`--lock` and `--owner` once §1b has bound `{lock_owner}`" in procedure
    assert "--tree" not in procedure
    procedure = _halt_procedure(LOAD_BASELINE)
    assert "`--lock` and `--owner` when init.md §1b bound `{lock_owner}`" in procedure
    assert "Pass `--tree` once §6b has bound `{source_tree}`" in procedure


def test_no_provenance_map_stops_a_repair_and_a_degraded_run_goes_through_init():
    """Step 5b architecture-1 and -2: a gap-driven run with no map halts `blocked` before the [D]/[X] prompt (in
    both modes, `--allow-degraded` included), and a headless `--allow-degraded` run goes on through §4b to §8 as
    an interactive [D] does, never straight to change detection."""
    four = _slice(_read(LOAD_BASELINE), "### 4. Load Provenance Map", "### 4b.")
    missing = four[four.index("**If `{provenance_map_path}` is null:**"):]
    repair = _slice(missing, "**When `update_mode` is `gap-driven`, offer no [D]**", "\n")
    for token in ("interactive or headless, `--allow-degraded` included",
                  "a repair spot-checks the report's gaps against this map",
                  '`status: "blocked"`, `phase: "init:load-provenance-map"`, '
                  '`path: "{forge_version}/provenance-map.json"`',
                  '`reason: "gap-driven-needs-provenance-map: run a normal update first, which offers the degraded '
                  'rebuild and writes a map, then re-run test-skill"`',
                  "Run a normal update first, which offers the degraded rebuild and writes a map, then re-run "
                  "test-skill."):
        assert token in repair, token
    # the repair's halt comes first, ahead of the prompt and of the --allow-degraded branch
    assert missing.index(repair) < missing.index("**[D]egraded mode**") < missing.index("**In `{headless_mode}` with "
                                                                                         "`--allow-degraded`")
    allowed = missing[missing.index("**In `{headless_mode}` with `--allow-degraded`"):]
    assert "Continue to step 2" not in allowed
    assert allowed.rstrip().endswith("Continue to §4b, which skips itself in degraded mode.")
    assert "**Run this section only when `--from-test-report` was not given and `degraded_mode` is false**" in \
        _slice(_read(LOAD_BASELINE), "### 4b.", "### 5.")
    gates = _slice(_read(CONTRACT), "| **Gates** |", "\n")
    assert "a gap-driven run halts `blocked` there instead" in gates


def test_init_target_ref_flag():
    text = _read(INIT)
    assert "set `{target_ref_override}` to its value" in text
    assert "`--target-ref` has no effect with `--from-test-report`" in text
    # The mode decides, not the flag: a missing test report leaves a normal run, which honours the ref.
    flag = _slice(text, "**If `--target-ref` was provided:**", "\n")
    assert "when `update_mode` is `gap-driven` it has no effect" in flag
    assert "When `--from-test-report` found no report, the run continues in normal mode and keeps " \
           "`{target_ref_override}`" in flag
    assert "With `--from-test-report` it has no effect" not in flag
    report = text.index("**If `--from-test-report` was provided")
    assert report < text.index("warn that no test report was found") < text.index("continue in normal source drift mode") \
        < text.index("**If `--target-ref` was provided:**")
    # init §4b can still switch a normal run to gap-driven mode, and unsets the ref then
    assert "when load-baseline.md §4b switches a run to gap-driven mode, it unsets it with the same warning" in flag
    assert "give init.md §1's `--target-ref` warning and unset it" in _slice(_read(LOAD_BASELINE), "### 4b.", "### 5.")


def test_version_detection_moved_to_init():
    six_c = _slice(_read(LOAD_BASELINE), "### 6c. Detect the Source Version", "### 7.")
    assert "bind `{source_version_detected}`" in six_c and "higher semantic version" in six_c
    # SKF's own patch bumps put the skill ahead of a source that did not raise its version: no warning then.
    lower = six_c[six_c.index("- **Otherwise** leave `{source_version_detected}` unset"):]
    assert "When `major_minor` is `lower`, add `source-version-lower:" in lower
    assert "when the source's version is lower," not in lower
    assert "A source version lower only in its patch number is expected" in lower
    merge = _read(MERGE_WRITE)
    assert "load-baseline.md §6c recorded" in merge and "detected during step 3" not in merge + _read(MERGE)
    two = _slice(_read(WRITE), "### 2. Prepare the Write Inputs", "### 3.")
    assert "during re-extraction" not in two and "detected during step 3" not in two


def test_baseline_shows_source_commit():
    seven = _slice(_read(LOAD_BASELINE), "### 7. Present Baseline Summary", "### 8.")
    assert "| **Source commit** | {source_commit_line} |" in seven
    assert "| **Source** | {source_display} |" in seven
    for case in ("- `ready` and `{source_moved}` true:", "- `ready` and `{source_moved}` false:",
                 "- `ready` and `{source_moved}` null:", "- `offline`:", "- any other source:"):
        assert case in seven, case


# --------------------------------------------------------------------------
# detect-changes, re-extract, merge
# --------------------------------------------------------------------------


def test_detect_changes_uses_git_file_list():
    text = _read(DETECT)
    one = _slice(text, "### 1. Scan Current Source State", "### 2.")
    assert "detect-changes:source-tree-missing" in one
    # the hand-built inventory is gone: the helpers walk the source themselves (#589)
    assert "§2.1's helpers walk `{source_root}` themselves: build no file inventory here." in one
    assert "record path, file size, last modified timestamp" not in text
    category_a = _slice(text, "**Category A: file-level changes.**", "**Category B")
    assert ("In a tree it takes the changed files from git's list at `{source_changed_files}`. In a local folder it asks "
            "git too, and leaves out a changed file that holds no code when nothing depends on it.") in category_a
    assert "Add each of its `warnings[]` to `warnings[]`" in category_a  # file-diff-unavailable among them
    assert "Files in both but with different timestamps/sizes → MODIFIED" not in text
    call = _fence(category_a, "uv run {classifyChangedFilesHelper} classify")
    for token in ('--tree-status "{source_tree_status}"', '--diff-status "{source_diff_status}"',
                  '--changed-files "{source_changed_files}"', '[--provenance-map "{provenance_map_path}"]',
                  '[--brief "{brief_path}"]', '--lists-dir "{run_dir}"', '    --skill-package "{skill_package}"',
                  '    --forge-data-folder "{forge_data_folder}"',
                  '> "{run_dir}/category-a.json"'):
        assert token in call, token
    # it reads the brief §1c may just have amended, and a skill without one has none to pass
    assert "`--brief` (as reconcile-scope.md §1c left it) when that file exists" in category_a
    rename = _slice(text, "**Category C: rename detection.**", "**Category D")
    ccc = rename[rename.index("**CCC check (Forge+ and Deep, a local source only).**"):]
    assert "`{source_tree_status}` is neither `ready` nor `offline`" in ccc
    assert "never undo a pair the rules made" in ccc
    bridge = _read(SRC / "bmod-skf" / "scripts" / "knowledge" / "ccc-bridge.md")
    assert "so it runs no ccc search there" in bridge and "rename detection keeps its ast-grep comparison" in bridge


CLASSIFY_HELPER = SRC / "bmod-skf" / "scripts" / "skf-classify-changed-files.py"


def _run_script(script: Path, argv: list[str]) -> tuple[int, dict]:
    """Run a helper as the step files do, in a process of its own, and parse its JSON."""
    proc = subprocess.run([sys.executable, str(script), *argv], capture_output=True, encoding="utf-8")
    assert proc.stdout.strip(), proc.stderr
    return proc.returncode, json.loads(proc.stdout)


def _call_args(call: str, helper: str, values: dict, placeholders: dict | None = None,
               optional: bool = True) -> list[str]:
    """A documented call's arguments, cut at its first redirection and filled in, `<...>` values included."""
    call = re.split(r"\s>\s", call.replace("\\\n", " "), maxsplit=1)[0]
    for text, value in (placeholders or {}).items():
        call = call.replace(text, value)
    return _argv(call, helper, values, optional)


def _without(argv: list[str], flag: str) -> list[str]:
    """argv less one `flag value` pair: the call as made when the step passes no such flag."""
    i = argv.index(flag)
    return argv[:i] + argv[i + 2:]


def test_category_a_takes_every_file_change_from_git_in_a_tree(tmp_path):
    """A live run read an unchanged in-scope `__init__.py` as ADDED: it exports nothing, so the map never named it.

    Category A is the classify helper's (#589): run the documented call on git's file list, with the brief and
    without one (a quick skill after its degraded update), and with no provenance map (degraded mode).
    """
    category_a = _slice(_read(DETECT), "**Category A: file-level changes.**", "**Category B")
    one_c = _from(_read(RECONCILE), "### 1c. Major-Version Scope Reconciliation")
    assert "detect-changes.md §2 Category A will pick up matching files as ADDED" in one_c and "`category: \"scope-expansion\"`" in one_c
    assert "so no line of `--exclude-file`" in one_c
    excludes = _slice(_read(DETECT), "#### 2.0 Change-Detection Excludes", "#### 2.1")
    assert "Category A leaves each out with `--exclude-file`" in excludes
    assert "change_detection_excludes" not in _read(DETECT)  # one input the helper reads, no set built by hand
    for rule in ("The categories by hand", "A tracked file with an `M` or `A` row is MODIFIED"):
        assert rule not in category_a, rule  # the helper's rules, never restated

    src = tmp_path / "source tree"
    for rel, body in (("pkg/api.py", b"def search(q):\n    return q\n"), ("pkg/__init__.py", b""),
                      ("pkg/new.py", b"def fresh():\n    pass\n"), ("plugins/extra.py", b"def x():\n    pass\n"),
                      ("pkg/hidden.py", b"def rescoped():\n    pass\n"),
                      ("docs/AGENTS.md", b"# agents\n"), ("tests/test_api.py", b"def test():\n    pass\n")):
        (src / rel).parent.mkdir(parents=True, exist_ok=True)
        (src / rel).write_bytes(body)
    forge = tmp_path / "forge"
    (forge / "lib").mkdir(parents=True)
    provenance = forge / "lib" / "provenance-map.json"
    provenance.write_bytes(json.dumps({"generated_at": "2026-01-01T00:00:00Z", "entries": [
        {"export_name": "search", "source_file": "pkg/api.py", "source_line": 1},
        {"export_name": "kept", "source_file": "pkg/hidden.py", "source_line": 1},
        {"export_name": "gone", "source_file": "pkg/gone.py", "source_line": 1}]}).encode("utf-8"))
    # rule R1 excluded a rescoped export's file, while the file's other exports stay tracked
    (forge / "lib" / "skill-brief.yaml").write_bytes(yaml.safe_dump({"scope": {
        "include": ["pkg/**", "docs/**", "plugins/**"], "exclude": ["tests/**", "pkg/hidden.py"],
        "amendments": [{"action": "promoted", "category": "scope-expansion", "path": "plugins/**"}]}}).encode("utf-8"))
    changed = tmp_path / "changed-files.json"
    changed.write_bytes(json.dumps({"base": "", "target": "", "files": [
        {"status": "M", "path": "pkg/api.py"}, {"status": "D", "path": "pkg/gone.py"},
        {"status": "A", "path": "pkg/new.py"}, {"status": "A", "path": "docs/AGENTS.md"},
        {"status": "M", "path": "pkg/hidden.py"}, {"status": "A", "path": "tests/test_api.py"}]}).encode("utf-8"))
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    call = _fence(category_a, "uv run {classifyChangedFilesHelper} classify")
    argv = _call_args(call, "classifyChangedFilesHelper", {
        "source_root": str(src), "provenance_map_path": str(provenance), "forge_data_folder": str(forge),
        "skill_name": "lib", "language": "python", "source_tree_status": "ready", "source_diff_status": "ok",
        "source_changed_files": str(changed), "run_dir": str(run_dir), "skill_package": str(tmp_path / "package"),
        "brief_path": str(forge / "lib" / "skill-brief.yaml")})
    (run_dir / "promoted-docs.txt").write_bytes(b"docs/AGENTS.md\n")  # the step writes it, one path per line
    code, out = _run_script(CLASSIFY_HELPER, argv)
    assert code == 0 and out["mode"] == "diff", out
    # the unchanged `__init__.py` is not ADDED; the promoted glob's file is, changed or not; the excluded
    # document and the out-of-scope test file are not; a tracked file the scope now excludes is still MODIFIED
    assert out["category_a"] == {"modified": ["pkg/api.py", "pkg/hidden.py"],
                                 "added": ["pkg/new.py", "plugins/extra.py"], "deleted": ["pkg/gone.py"]}, out
    assert json.loads((run_dir / "modified-files.json").read_bytes()) == ["pkg/api.py", "pkg/hidden.py"]
    assert json.loads((run_dir / "extract-files.json").read_bytes()) == [
        "pkg/api.py", "pkg/hidden.py", "pkg/new.py", "plugins/extra.py"]
    # no brief (a quick skill after its degraded update): the tracked files' extensions scope the walk
    code, out = _run_script(CLASSIFY_HELPER, _without(argv, "--brief"))
    assert code == 0 and out["category_a"]["added"] == ["pkg/new.py", "tests/test_api.py"], out
    # degraded mode, no provenance map: every in-scope file is modified, for step 3 to re-extract
    code, out = _run_script(CLASSIFY_HELPER, _without(argv, "--provenance-map"))
    assert code == 0 and out["mode"] == "full", out
    assert out["category_a"] == {"modified": ["pkg/__init__.py", "pkg/api.py", "pkg/new.py", "plugins/extra.py"],
                                 "added": [], "deleted": []}, out
    degraded = _slice(_read(DETECT), "**In degraded mode (no provenance map),**", "\n")
    for token in ("run Category A without `--provenance-map`", "lists every in-scope file as MODIFIED",
                  "Run Category B's steps 1 and 2 only (re-extract.md §4's records come from them)",
                  "Category D and §2.2"):
        assert token in degraded, token
    assert "All source files are treated as MODIFIED" not in _read(DETECT)


def test_re_extract_reads_only_the_tree():
    text = _read(RE_EXTRACT)
    frontmatter = _frontmatter(text)
    assert "remoteSourceResolutionData" not in frontmatter
    assert "cccGitHygieneHelper" not in frontmatter
    one_b = _slice(text, "### 1b.", "### 2.")
    for gone in ("gh api", "get_repo_structure", "ask_question", "MCP source access"):
        assert gone not in one_b, gone
    assert "Do not fetch changed files through the gh contents API, zread or deepwiki" in one_b
    assert "read every changed file from `{source_root}`" in one_b
    assert "re-extract:source-tree-missing" in one_b
    zero_a = _slice(_read(GAP_CHECK), "### 4a.", "### 5.")
    assert "MCP-fallback" not in zero_a
    assert "never through the gh contents API, zread or deepwiki" in _slice(zero_a, "1. **Source access:**", "\n")
    # the CCC ranking no stage read is gone (#599, leanness): ccc pairs renames in step 2's Category C only
    for gone in ("### 2b.", "ccc_bridge.search", "ccc_significant_changes", "ccc search --refresh"):
        assert gone not in text, gone
    assert "CCC semantic ranking" not in _read(INIT)
    assert "against the same HEAD" not in text


def test_retired_file_gone():
    """72398eb3 retired the `target_version` re-pin of a skill built from source; #1248 reads the brief's
    `target_version` again for a docs-only skill only, in the three places that say so. For a skill built from source,
    load-baseline.md §6c asks only whether there is one, after a warning that the version picked is another package's."""
    assert not (REFS / "remote-source-resolution.md").exists()
    allowed = {
        "references/init.md": [("**If `--target-version` was provided:**", "**If `--source-root` was provided:**")],
        "references/load-baseline.md": [("**A docs-only skill** has no version file", "\n"),
                                        ("as `version-and-brief: <the warning>`. When", "the rest of this section.")],
        "references/invocation-contract.md": [("| **Flags** |", "\n")],
    }
    for path in sorted(UPDATE.rglob("*")):
        if path.is_file() and path.suffix in (".md", ".toml", ".py"):
            text = _read(path)
            rel = path.relative_to(UPDATE).as_posix()
            for gone in ("remote-source-resolution", "remoteSourceResolution", "a new `target_version`",
                         "implicit `target_version`"):
                assert gone not in text, (path.relative_to(REPO_ROOT), gone)
            # `{target_version_override}` holds the token and also sits outside the slices (load-baseline.md §4b, §6)
            counted = text.replace("{target_version_override}", "").count("target_version")
            expected = sum(_slice(text, *place).replace("{target_version_override}", "").count("target_version")
                           for place in allowed.get(rel, []))
            assert counted == expected, (path.relative_to(REPO_ROOT), counted, expected)
    assert "remote-source-resolution" not in _read(INSTALL_TEST)


def test_update_fences_run_no_git_fetch_or_checkout():
    """Only the helper moves or fetches a clone; no step prose runs git for it."""
    scanned = 0
    for path in sorted(UPDATE.rglob("*.md")):
        in_fence = False
        for number, line in enumerate(_read(path).splitlines(), 1):
            if line.lstrip().startswith("```"):
                in_fence = not in_fence
                continue
            if in_fence:
                scanned += 1
                assert not GIT_MOVE_RE.match(line), f"{path.relative_to(REPO_ROOT)}:{number}: {line.strip()}"
    assert scanned > 50


def test_copies_come_from_the_tree():
    three = _slice(_read(WRITE), "### 3. Write Updated provenance-map.json", "### 3b.")
    # the paths come from the change manifest's typed Category D lists, never from a hand sort (step 5b
    # determinism-2)
    assert "each path the change manifest's `category_d` lists" in three
    assert "MODIFIED_FILE (`*_modified`): copy the file from `{source_root}`" in three
    assert "NEW_FILE (`*_added`): copy the file from `{source_root}`" in three
    assert "A `docs_*` path is source-tracked, never bundled" in three


# --------------------------------------------------------------------------
# write, report, health check
# --------------------------------------------------------------------------


def test_write_records_commit_and_never_writes_tree():
    text = _read(WRITE)
    two = _slice(text, "### 2. Prepare the Write Inputs", "### 3.")
    # the `metadata` call writes them (v4.0.0 quality gate run 1, skf-update-skill determinism-1)
    for token in ('pass `--source-commit "{record_commit}"`', "`--source-ref='{target_ref}'`",
                  "The `metadata` call leaves `source_root`", "never write `{source_tree}`"):
        assert token in two, token
    three = _slice(text, "### 3. Write Updated provenance-map.json", "### 3b.")
    assert "`--source-commit` and `--source-ref` go here as §2 says: audit-skill reads its baseline from the map's" in three
    four = _slice(text, "### 4. Write Updated evidence-report.md", "### 5.")
    assert "**Source commit:** {source_commit_line}" in four


def test_write_9_advance_contract():
    text = _read(VERIFY)
    marks = [text.index("### 8a."), text.index("### 9. Move the Workspace Clone"), text.index("### 10.")]
    assert marks == sorted(marks)
    six_b = _write_9()
    command = _fence(six_b, "uv run {sourceTreeHelper} advance")
    for token in ('--metadata "{skill_group}/{baseline_version}/{skill_name}/metadata.json"', '--target "{target_commit}"',
                  '--hygiene-helper "{cccGitHygieneHelper}"', '--drift-helper "{checkWorkspaceDriftHelper}"',
                  '--clone "{workspace_clone}"', '--tree "{source_tree}"'):
        assert token in command, token
    assert "workspace-clone-not-updated" in six_b and "never halts" in six_b
    assert "`{source_tree_status}` is `ready` and `{workspace_clone}` is not null" in six_b


def test_report_surfaces_source_commit():
    text = _read(REPORT)
    for start, end in (("### 1. Handle No-Change Shortcut", "### 1a."), ("### 1a.", "### 1b."),
                       ("### 1b.", "### 2."), ("### 2. Present Change Summary", "### Changes Applied")):
        assert "{source_commit_line}" in _slice(text, start, end), start
    one = _slice(text, "### 1. Handle No-Change Shortcut", "### 1a.")
    assert "target-ref-not-recorded" in one
    for token in ('with `status: "no-changes"` in the payload and `--result-dir "{forge_version}"`',
                  "`files_written: []`", "The line carries `warnings[]`", "Then run `{onCompleteCommand}`"):
        assert token in one, token
    two = _slice(text, "### 2. Present Change Summary", "### Changes Applied")
    for token in ("(upstream not reached: compared the pinned commit only)",
                  "(file list unavailable: every tracked file re-checked)",
                  "(source clone not moved: {advance_skip_reason})", "Several fired"):
        assert token in two, token
    # #1194: report.md §5b points at the schema's warnings description, which names each kind
    warnings = json.loads(_read(SCHEMA))["properties"]["skf_update"]["properties"]["warnings"]["description"]
    for token in NEW_WARNINGS:
        assert token in warnings, token


def test_clone_not_updated_names_commands_that_work():
    """test-skill's own message does not say that another skill may need the clone where it is."""
    five = _slice(_read(REPORT), "### 5. Workflow Chaining Recommendations", "### 5b.")
    note = _slice(five, "When `{run_dir}/warnings.jsonl` holds a `workspace-clone-not-updated:` line", "\n")
    assert "`git -C \"{workspace_clone}\" fetch --depth 1 origin '{target_commit}'`" in note
    assert "`git -C \"{workspace_clone}\" checkout --detach '{target_commit}'`" in note
    assert "`not-a-clone` or `clone-failed`" in note
    assert "shows how to re-sync" not in note
    # The limit stopped the helper's own checkout part way: a plain checkout stops on its files.
    interrupted = note[note.index("When that reason is `checkout-interrupted`"):]
    assert "`git -C \"{workspace_clone}\" checkout --force --detach '{target_commit}'`" in interrupted
    # advance deleted the ref that kept the target, so git may prune it: the fetch must stay.
    assert "keep the fetch and name" in interrupted and "in place of the plain checkout" in interrupted
    assert "in place of the two commands" not in interrupted
    assert "the fetch and the forced checkout that finish it" in _read(HELPER)
    assert "checkout-interrupted" in _helper().ADVANCE_SKIP_REASONS
    trouble = _slice(_read(REPO_ROOT / "docs" / "troubleshooting.md"),
                     "### Update Skill stops with `blocked` before detecting changes", "\n### ")
    assert "gives the `git` commands that move it there" in trouble and "the two commands" not in trouble
    assert "shows how to re-sync" not in trouble
    verifying = _read(REPO_ROOT / "docs" / "verifying-a-skill.md")
    assert "command that re-syncs the source" not in verifying
    assert "its report says why and how to move it" in verifying


def test_health_check_removes_tree_every_mode(tmp_path):
    text = _read(HEALTH)
    step1b = _slice(text, "1b. **Remove the private source tree**", "2. Load")
    assert 'uv run {sourceTreeHelper} close --tree "{source_tree}"' in step1b
    assert "in every mode" in step1b
    # A live run passed the run folder, close refused it, and the step read nothing from its output.
    result = _helper().close(_helper()._build_parser().parse_args(["close", "--tree", str(tmp_path / "x")]))
    assert result["status"] == "refused"
    for flag, field in (("{source_tree_close}", "status"), ("{source_tree_close_warnings}", "warnings")):
        assert f"`{flag}` ← `{field}`" in step1b and field in result, flag
    assert "Read nothing from its output" not in step1b and "never stop on the result" in step1b
    for case in ("- `removed` or `missing`: continue.", "- `refused`: run the command once more",
                 "the exact `tree` value `open` printed", "- `left`, `refused` again"):
        assert case in step1b, case
    assert "close also takes the run folder that holds it" in step1b
    marks = [text.index("1. **Release the concurrency lock**"), text.index("1b. **Remove the private source tree**"),
             text.index("2. Load `{nextStepFile}`")]
    assert marks == sorted(marks)
    assert "and the private source tree" in _slice(text, "## STEP GOAL:", "## Steps")


def test_skill_md_contract():
    text = _read(SKILL)
    contract = _read(CONTRACT)
    flags = _slice(contract, "| **Flags** |", "\n")
    assert "`--target-ref <ref>`" in flags
    # One sentence for the caller: init.md §1b holds the lock's owner, stale time, renewals and releases.
    concurrency = _slice(contract, "| **Concurrency** |", "\n")
    for token in ("A second real update of the same skill halts `halted-for-concurrent-run` while the first holds "
                  "its run lock (init.md §1b)", "`--detect-only` and `--dry-run` take no lock"):
        assert token in concurrency, token
    for gone in ("PID", "self-heal", "minutes", "renews", "\u2014"):
        assert gone not in concurrency, gone
    assert "no mode writes to the shared workspace clone before verify-publish.md §9" in concurrency
    rules = _slice(text, "## Workflow Rules", "## Stages")
    assert "source-tree-missing" in rules and "reads nothing from its output" not in rules
    # The halt-time cleanup sits where halts fire (#593): each step file's halt procedure, which SKILL.md names
    rule = _slice(rules, "- Every HALT, ABORT or other exit before step 7", "\n")
    assert "runs the **Halt procedure** of the step file it fires in" in rule
    assert "`{runStateHelper}` `halt` call" in rule
    assert 'close --tree "{source_tree}"' not in rules and "{runLockHelper}" not in rules
    for path in STEP_FILES:
        procedure = _halt_procedure(path)
        # the procedure carries every case itself: a halt must not read SKILL.md's rules or a later step file
        for gone in ("health-check.md` step 1b", "SKILL.md's Workflow Rules", "SKILL.md §Headless",
                     "halt.json", "emit-halt", "{sourceTreeHelper}", "{runLockHelper}"):
            assert gone not in procedure, (path.name, gone)
        # one helper call does the cleanup the halts used to restate (#593): the tree, the lock, the line
        block = _fence(procedure, HALT_CALL)
        # a repair reads no private source tree (load-baseline.md §6 skips §6b), and init.md halts before §6b
        # binds one, so they pass no --tree (#1196)
        for flag in HALT_FLAGS[1:] if path in NO_TREE_STEPS else HALT_FLAGS:
            assert flag in block, (path.name, flag)
        if path in NO_TREE_STEPS:
            assert "--tree" not in procedure and "source tree" not in procedure, path.name
            cases = ("It releases the run lock", "(`run-lock-not-released`)",
                     f'`phase: "{HALT_PHASE[path]}:<the helper\'s file name>"`')
        else:
            cases = ("removes the private source tree, releases the run lock",
                     "(`rollback-incomplete`, `source-tree-not-removed`, `run-lock-not-released`)"
                     if path in ROLLBACK_STEPS else "(`source-tree-not-removed`, `run-lock-not-released`)",
                     f'`phase: "{HALT_PHASE[path]}:<the helper\'s file name>"`')
        for case in ("`--emit` in `{headless_mode}`", *cases, "do none of it yourself",
                     "which redoes nothing already done"):
            assert case in procedure, (path.name, case)
        assert "An interactive HALT displays its message and emits nothing." in procedure, path.name
    statuses = re.search(r'\{"status": ((?:"[a-z]+"(?: \| )?)+),', _read(HELPER))
    assert statuses and set(re.findall(r'"([a-z]+)"', statuses.group(1))) == {"removed", "missing", "left", "refused"}
    coupling = _slice(text, "- **Shared extraction rules:**", "\n")
    assert "remote-source-resolution" not in coupling
    assert "four shared assets" not in coupling


# #1116: the Rules line each step file carries, and the two report.md carries, for a binding a compaction dropped.
LOST_BINDING_RULE = ("- When a helper is not bound, read it again from this file's frontmatter: "
                     "`{emitEnvelopeHelper}` and `{runStateHelper}`.")
# merge-write.md §6b renews the run lock init.md §1b took, so its line names `{runLockHelper}` too; write.md renews
# nothing since #1194, as nothing waits between §6b's renewal and it.
RENEWING_STEPS = (MERGE_WRITE,)
RENEWING_LOST_BINDING_RULE = ("- When a helper is not bound, read it again from this file's frontmatter: "
                              "`{emitEnvelopeHelper}`, `{runStateHelper}` and `{runLockHelper}`.")
REPORT_LOST_BINDING_RULES = (
    "- When `{emitEnvelopeHelper}` is not bound, read it again from this file's frontmatter.",
    "- §5b's post-finalization hook runs `{resolveCustomizationHelper}`, read again from this file's frontmatter "
    "when it is not bound.")
HOOK_BINDING = ("When `{onCompleteCommand}` is not bound, bind it to the `workflow.on_complete` value this prints, "
                "or to the one in `{skill-root}/customize.toml` when the resolver cannot run:")
HOOK_RESOLVE = ('uv run {resolveCustomizationHelper} --skill "{skill-root}" --project-root "{project-root}" '
                "--key workflow.on_complete")
# What a halt runs: the run-state helper and the scripts it calls beside it.
HALT_SCRIPTS = ("skf-update-run-state.py", "skf-emit-result-envelope.py", "skf-run-lock.py", "skf-source-tree.py")


def _resolved(helper: str, root: Path) -> Path | None:
    """A helper as a stage that lost its binding reads it again: its one frontmatter path, when that file exists."""
    path = Path(helper.replace("{project-root}", root.as_posix()))
    return path if path.is_file() else None


def test_every_stage_resolves_its_helpers_and_the_hook_after_a_lost_binding():
    """#1116: SKILL.md On Activation binds `{emitEnvelopeHelper}` and `{runStateHelper}` once, and a context
    compaction can drop either before a later stage runs. Each step file declares both module-root paths and its
    Rules read a helper that is not bound again from them; each halt procedure, init.md §1b's cleanup and merge.md
    §6b's record run `{runStateHelper}` with no pointer back at SKILL.md. merge.md, whose renewal runs the
    `{runLockHelper}` init.md §1b bound, declares its path too. report.md, which runs no `{runStateHelper}`,
    declares the emitter's and the customization helper's, and §5b binds a lost `{onCompleteCommand}` from the
    resolver before it decides whether the hook runs, so a team's hook is never skipped as if it were empty."""
    for path in STEP_FILES:
        text = _read(path)
        front = yaml.safe_load(_frontmatter(text))
        assert front["emitEnvelopeHelper"] == _module_path("skf-emit-result-envelope.py"), path.name
        assert front["runStateHelper"] == _module_path("skf-update-run-state.py"), path.name
        rule = RENEWING_LOST_BINDING_RULE if path in RENEWING_STEPS else LOST_BINDING_RULE
        assert _slice(text, "## Rules", "## Steps").splitlines().count(rule) == 1, path.name
        if path in RENEWING_STEPS:
            assert front["runLockHelper"] == RUN_LOCK_PATH, path.name
            assert "{runLockHelper}` §1b resolved" not in text, path.name
        procedure = _halt_procedure(path)
        assert "and then runs, from `{project-root}`, the `{runStateHelper}` `halt` call below." in procedure, path.name
        for gone in ("SKILL.md On Activation", "the halt helper", "On Activation resolved"):
            assert gone not in procedure, (path.name, gone)
        assert "SKILL.md On Activation resolved" not in text, path.name
    cleanup = _slice(_read(INIT), "**Clean up an interrupted update.**",
                     "\n```bash\nuv run {runStateHelper} rollback \\\n")
    assert cleanup.rstrip().endswith("From `{project-root}`, run the `{runStateHelper}` `rollback` call below, with "
                                     "that owner exactly as the acquire printed it:"), cleanup[-200:]
    record = _slice(_read(MERGE_WRITE), "**Record what this run writes**", "- **Gap-driven mode:**")
    assert record.rstrip().endswith("From `{project-root}`, with `{runStateHelper}`:"), record
    report = _read(REPORT)
    front = yaml.safe_load(_frontmatter(report))
    assert front["emitEnvelopeHelper"] == _module_path("skf-emit-result-envelope.py")
    assert front["resolveCustomizationHelper"] == _module_path("skf-resolve-customization.py")
    assert "runStateHelper" not in front and "{runStateHelper}" not in report
    rules = _slice(report, "## Rules", "## Steps").splitlines()
    for rule in REPORT_LOST_BINDING_RULES:
        assert rules.count(rule) == 1, rule
    assert "SKILL.md On Activation" not in report
    hook = _slice(_slice(report, "### 5b. Result Contract", "### 6."), "**Post-finalization hook.**",
                  "{onCompleteCommand} --result-path=")
    assert hook.startswith(f"**Post-finalization hook.** {HOOK_BINDING}\n\n```bash\n{HOOK_RESOLVE}\n```\n\n"), \
        hook[:400]
    assert hook.index(HOOK_RESOLVE) < hook.index("If `{onCompleteCommand}` is non-empty, the emitter exited 0")


def test_a_halt_that_lost_its_helper_runs_it_from_the_module_root(tmp_path):
    """#1116: with `{runStateHelper}` unbound, each step file's frontmatter gives the installed copy under the SKF
    module root, and nothing else: a development tree with no install has none to fall back to. The copy merge.md's
    frontmatter names runs that step's documented halt call, which does the cleanup and prints the halt's line
    through the emitter beside it."""
    installed, dev = tmp_path / "installed", tmp_path / "dev"
    for root, folders in ((installed, ("_bmad/skf/scripts", "skills/bmod-skf/scripts")),
                          (dev, ("skills/bmod-skf/scripts",))):
        for folder in folders:
            target = root / folder
            shutil.copytree(EMITTER.parent / "schemas", target / "schemas")
            for name in HALT_SCRIPTS:
                shutil.copyfile(EMITTER.parent / name, target / name)
    for path in STEP_FILES:
        helper = yaml.safe_load(_frontmatter(_read(path)))["runStateHelper"]
        assert helper == _module_path("skf-update-run-state.py"), path.name
        assert _resolved(helper, installed) == installed / "_bmad/skf/scripts/skf-update-run-state.py"
        assert _resolved(helper, dev) is None, path.name
        assert CHECKOUT_SCRIPTS not in _read(path) and "{project-root}/src/" not in _read(path), path.name
    script = _resolved(yaml.safe_load(_frontmatter(_read(MERGE)))["runStateHelper"], installed)
    block = _fence(_halt_procedure(MERGE), HALT_CALL)
    run_dir = tmp_path / "skf-update-skill-a1B2c3D4"
    run_dir.mkdir()
    payload = {**_sample(_heredoc(block)), "status": "blocked", "phase": "merge:x", "reason": "r", "path": "a/b",
               "skill_name": "lib", "version": "1.0.0", "previous_version": "1.0.0", "update_mode": "normal"}
    argv = _cmd_args(block, "runStateHelper", {"run_dir": str(run_dir)}, keep=("--emit",))
    proc = subprocess.run([sys.executable, str(script), *argv], input=json.dumps(payload), capture_output=True,
                          encoding="utf-8", cwd=installed)
    assert proc.returncode == 0, proc.stderr
    summary, line = proc.stdout.splitlines()
    # the rollback ran (this run recorded no writes) and nothing failed, then the line went out
    assert {key: json.loads(summary)[key] for key in ("status", "rollback", "failed", "warnings", "emitted")} == \
        {"status": "halted", "rollback": "nothing-to-roll-back", "failed": [], "warnings": [], "emitted": True}
    assert json.loads(line.split("SKF_UPDATE_RESULT_JSON: ", 1)[1])["skf_update"]["error"]["phase"] == "merge:x"


def test_schema_descriptions():
    schema = json.loads(_read(SCHEMA))
    props = schema["properties"]["skf_update"]["properties"]
    status = props["status"]["description"]
    assert "init:source-tree" in status and "source-tree-missing" in status
    warnings = props["warnings"]["description"]
    for token in ("source-tree:", "source-not-fetched", "source-version-lower", "file-diff-unavailable",
                  "workspace-clone-not-updated", "target-ref-not-recorded", "source-tree-not-removed",
                  "interrupted-run-cleaned", "proposed-amendment:", "rollback-incomplete", "doc-fetch-failed"):
        assert token in warnings, token
    for token in ("'init:skill-name'", "'input-missing'", "'merge:verify-manual-integrity'",
                  "'merge:conflict-resolution'"):
        assert token in status, token
    taken = props["headless_decisions"]["items"]["properties"]["taken_action"]["description"]
    assert "'deferred-headless' at detect-changes.promoted-doc-prompt and detect-changes.scope-expansion" in taken
    assert props["status"]["enum"] == STATUS_ENUM
    assert props["headless_decisions"]["items"]["properties"]["gate"]["enum"] == GATE_ENUM


# --------------------------------------------------------------------------
# The run lock: skf-run-lock.py takes, renews and releases it (#588)
# --------------------------------------------------------------------------

RUN_LOCK_HELPER = SRC / "bmod-skf" / "scripts" / "skf-run-lock.py"
INVENTORY_HELPER = SRC / "bmod-skf" / "scripts" / "skf-skill-inventory.py"
VERIFIER = SRC / "bmod-skf" / "scripts" / "skf-verify-provenance-completeness.py"
HASH_CONTENT = SRC / "bmod-skf" / "scripts" / "skf-hash-content.py"
RUN_LOCK_PATH = _module_path("skf-run-lock.py")
INVENTORY_PATH = _module_path("skf-skill-inventory.py")
VERIFIER_PATH = _module_path("skf-verify-provenance-completeness.py")
LOCK_FILE = "{forge_data_folder}/{skill_name}/.skf-update.lock"
VERIFY_JSON = "{forge_data_folder}/{skill_name}/.skf-update-verify.json"


def _module(path: Path, name: str):
    assert path.is_file(), f"missing helper: {path}"
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _recorded(folder: Path, values: dict) -> dict:
    """`values` for a call that reads the skill's `version` from its metadata.json, which this writes under `folder`."""
    if "version" not in values:
        return values
    (folder / "metadata.json").write_bytes(json.dumps({"version": values["version"]}).encode("utf-8"))
    return {**{k: v for k, v in values.items() if k != "version"}, "skill_package": str(folder)}


def _argv(call: str, helper: str, values: dict, optional: bool = False) -> list[str]:
    """The arguments of one documented helper call, split as a shell splits them and then filled in.

    Split first, fill after: POSIX shlex.split would drop the backslashes of a Windows path. A line ending in
    a backslash goes on in the next, as in a shell. A `[--flag ...]` synopsis group is kept, without its
    brackets, when `optional`, and dropped otherwise.
    """
    rest = call.split("uv run {" + helper + "}", 1)[1].replace("\\\n", " ")
    rest = re.sub(r"\[(--[^\]]*)\]", lambda m: m.group(1) if optional else "", rest)
    argv = []
    for arg in shlex.split(rest):
        for key, value in values.items():
            arg = arg.replace("{" + key + "}", value)
        assert "{" not in arg, arg
        argv.append(arg)
    return argv


def _lock_calls() -> dict[str, str]:
    """Each documented run-lock call: init's acquire, the renewal in merge, the release the halt helper runs for
    the halt procedure of each step file (`halt-<file>`: its --lock and --owner, handed to skf-run-lock.py release
    as skf-update-run-state.py halt does), and the health check's release."""
    guard = _slice(_read(INIT), "### 1b. Concurrency Guard", "### 2.")
    calls = {
        "acquire": _fence(guard, "uv run {runLockHelper} acquire"),
        "renew": _fence(_slice(_read(MERGE_WRITE), "**Renew the run lock**", "**Choose the version this update writes**"),
                        "uv run {runLockHelper} acquire"),
        "release": _fence(_slice(_read(HEALTH), "1. **Release the concurrency lock**", "1b. **"),
                          "uv run {runLockHelper} release"),
    }
    for path in STEP_FILES:
        lock = re.search(r"""\[(--lock "[^"]+" --owner '[^']+')\]""", _fence(_halt_procedure(path), HALT_CALL))
        assert lock, path.name
        calls[f"halt-{path.name}"] = "uv run {runLockHelper} release " + lock.group(1)
    return calls


def test_run_lock_replaces_the_pid_guard():
    """init takes the lock through skf-run-lock.py, merge renews it, every exit releases it by owner (#588, #1194).

    A PID written by one Bash call is dead by the next, so the old guard never saw a live run. A renewal that
    exits 0 has taken the lock again even when this run had lost it, so only `refreshed` true lets the run write.
    """
    for path, halts in ((INIT, True), (HEALTH, False)):
        frontmatter = _frontmatter(_read(path))
        assert yaml.safe_load(frontmatter)["runLockHelper"] == RUN_LOCK_PATH, path.name
        assert ("HALT if it is missing" in _comment_before(frontmatter, "runLockHelper")) is halts, path.name
    calls = _lock_calls()
    for name, call in calls.items():
        assert f'--lock "{LOCK_FILE}"' in call, name  # the full path, never a shell variable of an earlier call
    # the owner carries the run folder's id, so the next update can find what an interrupted run left
    assert "--owner 'update-skill:{skill_name}:{run_id}'" in calls["acquire"]
    for name in calls:
        if name != "acquire":
            assert "--owner '{lock_owner}'" in calls[name], name
    # the stale time is stated once, as the flag every acquire passes, never restated in the prose
    for name in ("acquire", "renew"):
        assert "--stale-after 60" in calls[name], name
    released = {name: " ".join(calls[name].replace("\\\n", " ").split())
                for name in calls if name == "release" or name.startswith("halt-")}
    assert len(released) == 1 + len(STEP_FILES) and len(set(released.values())) == 1, released
    for path in sorted(UPDATE.rglob("*.md")):
        assert not re.search(r"60[ -]minute", _read(path)), path.name
    guard = _slice(_read(INIT), "### 1b. Concurrency Guard", "### 2.")
    for token in ("**Skip this section entirely if `detect_only_mode` OR `dry_run_mode` is true.**",
                  "bind `{lock_owner}` ← `owner`", "`stale_replaced`", "`run-lock-replaced:",
                  "**Clean up an interrupted update.**", "`interrupted-run-cleaned: {stale_replaced.held_by}:",
                  "`interrupted-run-not-cleaned: {stale_replaced.held_by}:",
                  "or held by one still waiting at a gate, whose renewal will then halt",
                  "**3** (`acquired` false)", 'status: "halted-for-concurrent-run"', 'phase: "init:concurrency-guard"',
                  'reason: "another update in progress: {message}"', "This run took no lock, so it releases none",
                  'reason: "run-lock-failed: {that message}"', "**Release contract:**",
                  "so a run that halts does not block the next one", "the Stack Skill Guard",
                  "every later step's halts",
                  "`run-lock-not-released: " + LOCK_FILE + "`",
                  "A release deletes the lock only while `{lock_owner}` holds it",
                  "merge-write.md §6b renews the lock before the run writes the skill"):
        assert token in guard, token
    for gone in ("pid=", "self-heal", "never blocks the next one", "a held `flock`", "adds a run id"):
        assert gone not in guard, gone
    # init's own halts run §1b's release; only the later steps' halts rely on SKILL.md
    assert "as SKILL.md's Workflow Rules say" not in _read(INIT)
    lost = ('reason: "run-lock-lost: this run\'s lock lapsed while it waited; another update may have changed the '
            'skill since this run read it"')
    merge_renewal = _slice(_read(MERGE_WRITE), "**Renew the run lock**", "**Choose the version this update writes**")
    for token in ("- **Exit 0 with `refreshed` true:**", "- **Exit 0 with `refreshed` false, or exit 3:**",
                  "HALT with status `halted-for-concurrent-run` before this section writes anything",
                  'phase: "merge:run-lock"', lost, 'or on exit 3 `reason: "another update in progress: {message}"`',
                  "- **Any other exit, or no JSON:** HALT with status `blocked`", 'reason: "run-lock-failed:'):
        assert token in merge_renewal, token
    assert "- **Exit 0:**" not in merge_renewal and "- **Exit 3:**" not in merge_renewal
    for token in ("On exit 0 the lock was gone, or `stale_replaced` names another update's stale lock, and this "
                  "acquire took it again", "wrote nothing to the skill package",
                  "The halt's release (step 3 of the halt procedure) removes a lock this acquire took"):
        assert token in merge_renewal, token
    merge = _read(MERGE_WRITE)
    assert (merge.index("### 6b. Write Merged Files to Disk") < merge.index("**Renew the run lock**")
            < merge.index("**Choose the version this update writes**") < merge.index("stage-dir --target"))
    # #1194: nothing waits between merge-write.md §6b's renewal and write.md, so write.md and verify-publish.md
    # renew nothing
    write = _read(WRITE) + _read(VERIFY)
    for gone in ("**Renew the run lock", "{runLockHelper}", "runLockHelper", "{lock_recovery}", "write:run-lock"):
        assert gone not in write, gone
    assert write.index("### 2. Prepare the Write Inputs") < write.index(WRITE_TWO_LEAD) < write.index("### 3.")
    rule = _slice(_slice(_read(SKILL), "## Workflow Rules", "## Stages"),
                  "- Every HALT, ABORT or other exit before step 7", "\n")
    assert "releases the run lock" in rule and "A halt never falls through to step 6" in rule
    for path in STEP_FILES:
        procedure = _halt_procedure(path)
        assert "`run-lock-not-released`" in procedure, path.name
        # the helper's order: undo, then the tree, then the lock, then the line
        if path in ROLLBACK_STEPS:
            assert (procedure.index("first undoes what this run wrote")
                    < procedure.index("removes the private source tree")), path.name
    halt = _module(RUN_STATE, "skf_update_run_state_halt_order").halt
    source = inspect.getsource(halt)
    order = [source.index(mark) for mark in ("rollback(", "SOURCE_TREE_HELPER", "RUN_LOCK_HELPER")]
    assert order == sorted(order)
    assert "the Stack Skill Guard" in _slice(_read(INIT), "**Release contract:**", "### 2.")
    health = _read(HEALTH)
    step1 = _slice(health, "1. **Release the concurrency lock**", "1b. **")
    for token in ("- `released` true, or `reason` `absent`: continue.", "- `reason` `not-owner`:",
                  "- The helper is missing, or the command fails or prints no JSON:", "then continue."):
        assert token in step1, token
    assert "Release the lock before delegating" not in step1
    # no step keeps the lock in a shell process, and none deletes it without checking its owner
    for path in sorted(UPDATE.rglob("*.md")):
        rel = path.relative_to(REPO_ROOT).as_posix()
        text = _read(path)
        assert not re.search(r"(?<!\$)\$\$(?!\$)", text), (rel, "the shell's PID")
        for gone in ("kill -0", "HELD_PID", '"$LOCK"', "PID-file"):
            assert gone not in text, (rel, gone)
        for line in text.splitlines():
            assert not ("rm " in line and ".skf-update.lock" in line), (rel, line)
    props = json.loads(_read(SCHEMA))["properties"]["skf_update"]["properties"]
    status = props["status"]["description"]
    assert "write:run-lock" not in status
    for token in ("'init:concurrency-guard'", "(error.phase 'merge:run-lock'; error.reason 'run-lock-lost: ...'",
                  "never a PID",
                  "after verify-publish.md §6's provenance fixes and after verify-publish.md §7's skill-check edits "
                  "(all error.phase "
                  "'write:verify-manual-integrity')", "a failed write in write.md §2 to §5 (error.phase "
                  "'write:artifact-write')", "only after §6 and §7, the last checks that can halt"):
        assert token in status, token
    # #723: verify-publish.md \u00a78 halts the same way when another flip of the link holds the flip lock
    assert ("or when verify-publish.md \u00a78 finds another flip of the active link holding its lock for 5 s (error.phase "
            "'write:active-symlink', error.reason 'busy: ...'). error.reason names the run that holds a run lock, "
            "never a PID)") in status
    assert "PID-file" not in status and "minutes" not in status and "\u2014" not in status
    for token in ("run-lock-replaced", "run-lock-not-released"):
        assert token in props["warnings"]["description"], token


def _lock_main(lock_module, call: str, values: dict, capsys) -> tuple[int, dict]:
    code = lock_module.main(_argv(call, "runLockHelper", values))
    return code, json.loads(capsys.readouterr().out)


def test_the_documented_run_lock_calls_hold_across_runs(tmp_path, capsys):
    """Run the lock calls as the step files write them: a fresh lock halts a second update, a stale one is
    taken over, a renewal tells a run whether it still holds its lock, and a release never removes a lock
    another run took (#588)."""
    lock_module = _module(RUN_LOCK_HELPER, "skf_run_lock_prose")
    calls = _lock_calls()
    forge = tmp_path / "forge data"
    base = {"forge_data_folder": str(forge), "skill_name": "lib"}
    lock = forge / "lib" / ".skf-update.lock"
    stale_since = "2020-01-01T00:00:00Z"

    def age():
        """Date the lock back past its stale time, as a run left waiting at a gate for hours would."""
        record = json.loads(lock.read_bytes())
        record["acquired_at"] = stale_since
        lock.write_bytes((json.dumps(record) + "\n").encode("utf-8"))

    def acquire(run_id: str) -> tuple[dict, dict]:
        code, out = _lock_main(lock_module, calls["acquire"], {**base, "run_id": run_id}, capsys)
        assert code == 0 and out["acquired"] is True, out
        return out, {**base, "lock_owner": out["owner"]}

    a, run_a = acquire("a1B2c3D4")
    assert a["stale_replaced"] is None and a["stale_after_minutes"] == 60
    assert a["owner"] == "update-skill:lib:a1B2c3D4", a["owner"]  # the run folder's id, set at activation
    assert Path(a["lock"]).as_posix() == lock.as_posix()
    # a second update halts while the lock is fresh; the message names the file to delete when no update runs
    code, b = _lock_main(lock_module, calls["acquire"], {**base, "run_id": "e5F6g7H8"}, capsys)
    assert code == 3 and b["acquired"] is False and b["held_by"] == a["owner"]
    assert str(lock) in b["message"] and "stale" in b["message"]
    # the first renews before merge.md writes (`refreshed` true: still its lock), and releases at the end
    code, renewed = _lock_main(lock_module, calls["renew"], run_a, capsys)
    assert code == 0 and renewed["refreshed"] is True
    code, released = _lock_main(lock_module, calls["release"], run_a, capsys)
    assert code == 0 and released["released"] is True and not lock.exists()
    code, again = _lock_main(lock_module, calls["halt-write.md"], run_a, capsys)
    assert code == 0 and again["released"] is False and again["reason"] == "absent"

    # A waits at a gate past the stale time, B takes the lock over: A's renewal halts (exit 3), A's halt leaves
    # B's lock, and B's release removes it
    a, run_a = acquire("a2B2c3D4")
    age()
    b, run_b = acquire("b2B2c3D4")
    assert b["stale_replaced"] == {"held_by": a["owner"], "held_since": stale_since}
    code, renewed = _lock_main(lock_module, calls["renew"], run_a, capsys)
    assert code == 3 and renewed["held_by"] == b["owner"]
    code, left = _lock_main(lock_module, calls["halt-init.md"], run_a, capsys)
    assert code == 0 and (left["released"], left["reason"]) == (False, "not-owner") and lock.exists()
    code, released = _lock_main(lock_module, calls["release"], run_b, capsys)
    assert code == 0 and released["released"] is True and not lock.exists()
    # B finished and released while A still waited: A's renewal exits 0 but takes the lock anew (`refreshed`
    # false, nothing replaced), so A halts before it writes, and A's halt releases the lock that renewal took
    code, renewed = _lock_main(lock_module, calls["renew"], run_a, capsys)
    assert code == 0 and (renewed["acquired"], renewed["refreshed"], renewed["stale_replaced"]) == (True, False, None)
    code, released = _lock_main(lock_module, calls["halt-merge.md"], run_a, capsys)
    assert code == 0 and released["released"] is True and not lock.exists()

    # B's lock went stale too while B waited: A's renewal replaces it (`refreshed` false, `stale_replaced` names
    # B), A halts and releases, and B's own renewal then finds no lock and halts as well
    a, run_a = acquire("a3B2c3D4")
    age()
    b, run_b = acquire("b3B2c3D4")
    age()
    code, renewed = _lock_main(lock_module, calls["renew"], run_a, capsys)
    assert code == 0 and renewed["refreshed"] is False
    assert renewed["stale_replaced"] == {"held_by": b["owner"], "held_since": stale_since}
    code, released = _lock_main(lock_module, calls["halt-merge.md"], run_a, capsys)
    assert code == 0 and released["released"] is True
    code, renewed = _lock_main(lock_module, calls["renew"], run_b, capsys)
    assert code == 0 and (renewed["refreshed"], renewed["stale_replaced"]) == (False, None)
    code, released = _lock_main(lock_module, calls["halt-merge.md"], run_b, capsys)
    assert code == 0 and released["released"] is True and not lock.exists()

    # the PID and time lines an older SKF version wrote name no owner and go stale the same way
    lock.write_bytes(b"12345\n2020-01-01T00:00:00Z\n")
    code, c = _lock_main(lock_module, calls["acquire"], {**base, "run_id": "c4D5e6F7"}, capsys)
    assert code == 0 and c["stale_replaced"] == {"held_by": None, "held_since": stale_since}


# --------------------------------------------------------------------------
# Versions from skf-skill-inventory.py (#597)
# --------------------------------------------------------------------------


def test_a_code_skill_read_at_a_tag_takes_the_tags_version(tmp_path, capsys):
    """cocoindex v1.4.0 states no version in a file (a dynamic pyproject version, 999.0.0 in Cargo.toml and
    _version.py until a release rewrites them), so an update at `--target-ref v1.4.0` took the next patch, 1.0.1.
    §6c now takes the tag's name as the source's version when §6b read a tag, through the same version order call,
    which reads `v1.4.0` as 1.4.0 and refuses a name that is no version."""
    baseline = _read(LOAD_BASELINE)
    six_b = _slice(baseline, "### 6b. Prepare the Source Tree", "### 6c.")
    assert "`{target_ref}` ← `target_ref`, `{target_ref_kind}` ← `ref_kind`" in six_b
    six_c = _slice(baseline, "### 6c. Detect the Source Version", "### 7.")
    for token in ("the helper reads a release-time placeholder, such as `0.0.0` or the `999.0.0` a release workflow "
                  "replaces, as none",
                  "and §6b read a tag (`{source_tree_status}` is `ready` and `{target_ref_kind}` is `tag`), the "
                  "source's version is that tag's name, `{target_ref}`",
                  "the call below reads `v1.4.0` as 1.4.0, and exits 1 for a name that is no version, such as "
                  "`cocoindex-v1.4.0`",
                  "Otherwise compare the source's version, `{source_version}`, with the metadata.json `version`"):
        assert token in six_c, token
    # the tag rule comes after the version file read and before the comparison it feeds
    order = [six_c.index(t) for t in ("read the source's version from `{source_root}`", "§6b read a tag",
                                      "§6b read no tag", "Otherwise compare the source's version")]
    assert order == sorted(order)
    order_call = _fence(six_c, "uv run {skillInventoryHelper} version order")
    inventory = _module(INVENTORY_HELPER, "skf_skill_inventory_tag_version")

    def run(values: dict) -> tuple[int, dict]:
        code = inventory.main(_argv(order_call, "skillInventoryHelper", _recorded(tmp_path, values)))
        return code, json.loads(capsys.readouterr().out)

    code, out = run({"source_version": "v1.4.0", "version": "1.0.0"})
    assert code == 0 and (out["order"], out["a"]["normalized"]) == ("higher", "1.4.0")
    code, out = run({"source_version": "1.4.0", "version": "1.0.0"})
    assert code == 0 and (out["order"], out["a"]["normalized"]) == ("higher", "1.4.0")
    code, out = run({"source_version": "cocoindex-v1.4.0", "version": "1.0.0"})
    assert code == 1 and out["code"] == "NOT_A_VERSION"  # the Exit 1 bullet: the next patch, as before


def test_versions_come_from_the_inventory_helper(tmp_path, capsys):
    """init §6c orders the source's version against the skill's, merge §6b takes the next patch (#597)."""
    for path in (INIT, LOAD_BASELINE, MERGE_WRITE):
        assert yaml.safe_load(_frontmatter(_read(path)))["skillInventoryHelper"] == INVENTORY_PATH, path.name
    six_c = _slice(_read(LOAD_BASELINE), "### 6c. Detect the Source Version", "### 7.")
    order = _fence(six_c, "uv run {skillInventoryHelper} version order")
    for token in ("bind `{source_version_detected}` ← `a.normalized`", "When `major_minor` is `lower`",
                  "reads {a.normalized}, older than {version}", "Never compare the two by hand", "`NOT_A_VERSION`",
                  "When no version file gives one and §6b read no tag, leave `{source_version_detected}` unset"):
        assert token in six_c, token
    assert "strip build metadata as" not in six_c
    choose = _slice(_read(MERGE_WRITE), "**Choose the version this update writes**", "**Create the version folder**")
    next_patch = re.search(r"`(uv run \{skillInventoryHelper\} version next-patch [^`]*)`", choose)
    assert next_patch, "merge §6b runs no next-patch"
    for token in ("bind `{new_version}` ← `next_patch`", "Never increment it by hand",
                  "HALT with status `halted-for-write-failure` before writing anything",
                  '`phase: "merge:new-version-folder"`, `path: "{skill_package}/metadata.json"`'):
        assert token in choose, token
    assert "Version Sanitization" not in choose
    inventory = _module(INVENTORY_HELPER, "skf_skill_inventory_prose")

    def run(call: str, values: dict) -> tuple[int, dict]:
        code = inventory.main(_argv(call, "skillInventoryHelper", _recorded(tmp_path, values)))
        return code, json.loads(capsys.readouterr().out)

    code, out = run(order, {"source_version": "v1.10.0+build.7", "version": "1.9.0"})
    assert code == 0 and out["order"] == "higher" and out["a"]["normalized"] == "1.10.0"
    code, out = run(order, {"source_version": "1.2.0", "version": "1.2.1"})
    assert code == 0 and (out["order"], out["major_minor"]) == ("lower", "equal")  # no source-version-lower
    code, out = run(order, {"source_version": "1.9.4", "version": "2.0.1"})
    assert code == 0 and (out["order"], out["major_minor"]) == ("lower", "lower")
    code, out = run(order, {"source_version": "dynamic", "version": "1.0.0"})
    assert code == 1 and out["code"] == "NOT_A_VERSION"
    code, out = run(next_patch.group(1), {"version": "1.2.3"})
    assert code == 0 and out["next_patch"] == "1.2.4"
    code, out = run(next_patch.group(1), {"version": "1.2.3-rc.1"})
    assert code == 0 and out["next_patch"] == "1.2.3"


# --------------------------------------------------------------------------
# The verifier's definition-lines, fix and kind-at (#584, #549)
# --------------------------------------------------------------------------

API_PY = b"import os\n\n\n@decorate\ndef search(q):\n    return q\n"


def _gap_entry(name: str, category: str, change: str, *, severity: str = "High", match: dict | None = None,
               citation: dict | None = None, resolved: list | None = None, **extra) -> dict:
    """One change-manifest entry as skf-parse-gaps.py translate writes it."""
    entry = {"name": name, "gap_id": extra.pop("gap_id", f"GAP-{name}"), "category": category, "severity": severity}
    if citation:
        entry["source_citation"] = citation
    entry.update({"remediation_paths": list(resolved or []), "resolved_paths": list(resolved or []),
                  "rejected_paths": [], "change_category": change, "remediation": extra.pop("remediation", "Fix it."),
                  **extra, "map_match": match or {"status": "not-found", "entry": None, "candidates": []}})
    return entry


def _found(path: str, line: int, export_type: str = "function") -> dict:
    view = {"source_file": path, "source_line": line, "export_type": export_type}
    return {"status": "found", "entry": view, "candidates": [view]}


def _gap_calls() -> tuple[str, str]:
    """gap-spot-check.md §4's plan call and its record call, as documented."""
    four = _slice(_read(GAP_CHECK), "### 4. Spot-Check Each Gap's Export", "### 4a.")
    return (_fence(four, "uv run {buildChangeManifestHelper} gap-records --plan"),
            _fence(_slice(four, "2. **Write the gap-driven records**", "   - **`unresolved`:**"),
                   "uv run {buildChangeManifestHelper} gap-records"))


def _docstring(path: Path, start: str, end: str) -> str:
    """One section of a helper's docstring, its whitespace runs read as one space: where gap-driven.md points for
    a rule it states once (step 5b round 2: translate's entry fields, gap-records' routing and outcomes)."""
    text = " ".join(_module(path, f"skf_docstring_{path.stem.replace('-', '_')}").__doc__.split())
    return _slice(text, start, end)


def _gap_records_doc() -> str:
    return _docstring(BUILD_MANIFEST, "Gap records (update-skill gap-spot-check.md", "Exit codes:")


def _translate_doc() -> str:
    return _docstring(PARSE_GAPS, "Translate (update-skill gap-driven.md §1)", "Exit codes:")


def _run_gap_records(call: str, values: dict, capsys, keep: tuple = ()) -> tuple[int, dict]:
    """Run a documented gap-records call through the helper's main, with the `[--flag ...]` groups `keep` names."""
    manifest = _module(BUILD_MANIFEST, "skf_build_change_manifest_gap_records_prose")
    code = manifest.main(_argv_with(call, "buildChangeManifestHelper", values, keep))
    return code, json.loads(capsys.readouterr().out)


def test_spot_check_reads_definition_lines_from_the_verifier(tmp_path, capsys):
    """gap-spot-check.md §4's spot-checks run inside gap-records, with the definition-line rules verify-publish.md §6's verify
    applies (#584; step 5b gate run 2 determinism-4: no spot-check output is mapped to an outcome by hand)."""
    text = _read(GAP_CHECK)
    # the helper loads the verifier from its own folder: the stage file resolves no verifier of its own
    assert "verifyProvenanceCompletenessHelper" not in _frontmatter(text)
    assert "{verifyProvenanceCompletenessHelper}" not in text
    assert "verifyProvenanceCompletenessHelper" not in _frontmatter(_read(RE_EXTRACT))  # moved with §0 (#600)
    assert "Advisory" in _comment_before(_frontmatter(_read(VERIFY)), "verifyProvenanceCompletenessHelper")
    four = _slice(text, "### 4. Spot-Check Each Gap's Export", "### 4a.")
    assert "it runs each spot-check with the definition-line rules verify-publish.md §6's verifier applies" in four
    plan = _slice(four, "   - **`needs-judgment`:** each item is a spot-check", "\n")
    for token in ("the definition-line rules cover no language of", "`declaring_line`",
                  "the line that declares the export itself, never a decorator or comment above it"):
        assert token in plan, token
    assert ("`provenance: spot-checks not run: skf-verify-provenance-completeness.py is missing; ask the bmad skill "
            "to run bmad setup skf from the project root`"
            in _slice(four, "   - **`written`:** keep its `counts`", "\n"))
    # the plan prints the same warnings the record call prints again: they are added once (step 5b round 2)
    assert "Add none of its `warnings[]`: bullet 2's call prints them again." in _slice(four, "   - **`planned`:**", "\n")
    for gone in ("PEP 695", "**TS/JS:**", "**Python:**", "**Indentation:**", "read the whole source file",
                 "they cover Python and TS/JS", "a definition one line away", "re-extract:spot-check",
                 "Take the definition lines from its output", "Record verification outcome:",
                 'cat > "{run_dir}/reextract-records.json"'):
        assert gone not in text, gone
    # each outcome is the docstring's, stated once; the prose keeps what step 5 does with an unknown (step 5b round 2)
    assert "A record's `verification` is" not in four
    assert "is the one statement of that routing and of each record's `verification` outcome" in four
    outcome = _gap_records_doc()
    for token in ("`verified` (the line is a definition line", "`moved` (one definition line, not the recorded one: "
                  "new_location)", "`missing` (no such file)", "`unknown`, its unknown_reason `several-definitions` "
                  "(several definition lines, none the recorded one, or one the verifier marks `move_by_hand` beside "
                  "the import-list line it left out) or `no-definition` (none)",
                  "a check the verifier fails on (a file it cannot read, or any error) is unknown"):
        assert token in outcome, token
    assert "never call it gone" in four
    assert "found that line by the verifier's text rules" in _slice(_read(MERGE), "**Priority 5", "**Priority 6")
    # run the documented calls: verified, moved off a decorator, missing, a module, and a file no rule covers
    src = tmp_path / "src tree"
    (src / "pkg").mkdir(parents=True)
    (src / "pkg" / "api.py").write_bytes(API_PY)
    (src / "lib.rs").write_bytes(b"pub fn add() {}\n")
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    entries = [
        _gap_entry("search", "signature-mismatch", "MODIFIED_EXPORT", gap_id="GAP-001", match=_found("pkg/api.py", 5)),
        _gap_entry("search", "signature-mismatch", "MODIFIED_EXPORT", gap_id="GAP-002", match=_found("pkg/api.py", 4)),
        _gap_entry("gone", "signature-mismatch", "MODIFIED_EXPORT", gap_id="GAP-003", match=_found("pkg/gone.py", 5)),
        _gap_entry("pkg", "signature-mismatch", "MODIFIED_EXPORT", gap_id="GAP-004",
                   match=_found("pkg/api.py", 1, "module")),
        _gap_entry("add", "signature-mismatch", "MODIFIED_EXPORT", gap_id="GAP-005", match=_found("lib.rs", 1)),
    ]
    (run_dir / "change-manifest.json").write_bytes(json.dumps({"mode": "gap-driven", "entries": entries}).encode())
    provenance = tmp_path / "provenance-map.json"
    provenance.write_bytes(json.dumps({"entries": [
        {"export_name": "search", "source_file": "pkg/api.py", "source_line": 5, "extraction_method": "ast-grep"},
        {"export_name": "add", "source_file": "lib.rs", "source_line": 1, "extraction_method": "source-read"},
    ]}).encode("utf-8"))
    values = {"run_dir": str(run_dir), "provenance_map_path": str(provenance), "source_root": str(src),
              "workspace_drift_status": "ok"}
    plan, record = _gap_calls()
    code, out = _run_gap_records(plan, values, capsys, keep=("--source-root",))
    assert code == 0 and out["status"] == "needs-judgment", out
    assert out["needs_judgment"] == [{"gap_id": "GAP-005", "name": "add", "needs": ["declaring_line"],
                                      "file": "lib.rs", "line": 1}]
    (run_dir / "gap-judgments.json").write_bytes(json.dumps({"GAP-005": {"declaring_line": 1}}).encode("utf-8"))
    code, out = _run_gap_records(plan, values, capsys, keep=("--source-root", "--judgments"))
    assert code == 0 and out["status"] == "planned" and out["reextract"]["entries"] == [], out
    # each located export goes to §4a for its signature, at the line its check located (#804)
    assert out["reextract"]["files"] == ["pkg/api.py", "lib.rs"]
    assert [(s["gap_id"], s["file"], s["line"]) for s in out["reextract"]["signatures"]] == [
        ("GAP-001", "pkg/api.py", 5), ("GAP-002", "pkg/api.py", 5), ("GAP-004", "pkg/api.py", 1),
        ("GAP-005", "lib.rs", 1)]
    (run_dir / "remediation-records.json").write_bytes(json.dumps({"mode": "normal", "files": [
        {"file_path": path, "exports": []} for path in out["reextract"]["files"]]}).encode("utf-8"))
    code, out = _run_gap_records(record, values, capsys, keep=("--source-root", "--judgments", "--remediation-records"))
    assert code == 0 and out["status"] == "written", out
    records = json.loads((run_dir / "reextract-records.json").read_bytes())
    outcomes = [(r["verification"], r["new_location"]) for r in records["verification"]]
    assert outcomes == [("verified", None), ("moved", "pkg/api.py:5"), ("missing", None), ("verified", None),
                        ("verified", None)]
    assert out["counts"]["verified"] == 3 and out["counts"]["moved"] == 1 and out["counts"]["missing"] == 1
    # each entry is binned by its map entry's extraction_method; one the map lacks at that line is unlabeled
    assert records["confidence_breakdown"] == {"T1": 1, "T1-low": 1, "unlabeled": 3, "T2": 0}


def test_6_fixes_through_the_verifier_and_skips_the_set_diff_for_a_reference_app(tmp_path, capsys):
    """§6 writes verify's JSON beside the lock and hands it to fix; a reference app gets no orphans (#549, #584)."""
    six_a = _slice(_read(VERIFY), "### 6. Provenance Completeness", "### 7.")
    verify = _fence(six_a, "uv run {verifyProvenanceCompletenessHelper} verify")
    fix = _fence(six_a, "uv run {verifyProvenanceCompletenessHelper} fix")
    assert f'-o "{VERIFY_JSON}"' in verify and f'--verify "{VERIFY_JSON}"' in fix
    assert '--manual-inventory "{manual_inventory}"' in fix and "[--no-line-moves]" in fix
    for token in ("- `summary.set_diff`: `not-applicable` for a reference app (`scope_type: reference-app`",
                  "its `status` comes from `stale[]`, `citations[]` and `node_kinds[]` alone",
                  "note `set diff not applicable: reference app` in the Validation Summary, never as a WARN",
                  "- **`manual_verify.ok` is false** (a [MANUAL] block changed): HALT with status "
                  "`halted-for-manual-mismatch`",
                  '`phase: "write:verify-manual-integrity"`, `path: "{skill_package}/SKILL.md"`, `reason: "[MANUAL] '
                  'blocks changed after the provenance fixes: ..."`',
                  "Never apply them by hand", "each `left_as_warn[]` item stays for a person to decide",
                  "a finding `fix` left as `line-moves-skipped`"):
        assert token in six_a, token
    assert ("`fix` prints `applied[]` (each fix it made), `left_as_warn[]` (each finding it left for a person, with "
            "its `why`), `files_written[]` and `manual_verify`") in six_a
    for gone in ("plan every move before making any", "apply every planned citation move in one pass",
                 "Skip this step when", "moves no citation of a line another entry also records",
                 "writes each changed file through skf-atomic-write.py", "which only a gap-driven run reaches"):
        assert gone not in six_a, gone
    # with no verifier, §6 records a SKIP and a warning and goes on, comparing nothing by hand (#1191 leanness-9)
    assert "**Graceful degradation:**" not in six_a and "fall back to the manual set comparison" not in six_a
    skip = _slice(six_a, "**Verifier missing:**", "\n")
    for token in ("record `Provenance: SKIP (verifier missing; ask the bmad skill to run bmad setup skf from the "
                  "project root)` in the evidence report's Validation Summary",
                  "add `provenance: verifier missing; ask the bmad skill to run bmad setup skf from the project "
                  "root to check provenance completeness` to `warnings[]`, "
                  "recorded as **Warnings go to the run log** says, and go on to §7",
                  "Compare no set and check no line by hand"):
        assert token in skip, token
    comment = " ".join(line.lstrip("# ") for line in _comment_before(
        _frontmatter(_read(VERIFY)), "verifyProvenanceCompletenessHelper").splitlines())
    assert "SKIP (verifier missing; ask the bmad skill to run bmad setup skf from the project root)" in comment
    assert "by-hand set comparison" not in comment
    assert "- Provenance: {PASS/WARN/SKIP}" in _read(WRITE)
    assert "| Provenance | {PASS/WARN/SKIP} | {count} |" in _read(REPORT)

    verifier = _module(VERIFIER, "skf_verify_provenance_fix_prose")
    src = tmp_path / "src"
    (src / "pkg").mkdir(parents=True)
    (src / "pkg" / "api.py").write_bytes(API_PY)
    package = tmp_path / "skills" / "app" / "1.0.1" / "app"
    package.mkdir(parents=True)
    (package / "SKILL.md").write_bytes(
        b"---\nname: app\n---\n# app\n\nSearch is cached [AST:pkg/api.py:L4].\n\n"
        b"<!-- [MANUAL:notes] -->\nKeep [SRC:pkg/api.py:L4] as written.\n<!-- [/MANUAL:notes] -->\n")
    (package / "metadata.json").write_bytes(json.dumps(
        {"name": "app", "generated_by": "create-skill", "scope_type": "reference-app", "exports": []}).encode("utf-8"))
    forge = tmp_path / "forge"
    forge_version = forge / "app" / "1.0.1"
    forge_version.mkdir(parents=True)
    entry = {"export_name": "search", "export_type": "function", "source_file": "pkg/api.py", "source_line": 4,
             "confidence": "T1-low", "extraction_method": "source-read", "ast_node_type": None,
             "signature_source": "T1-low"}
    (forge_version / "provenance-map.json").write_bytes(json.dumps({"entries": [entry]}, indent=2).encode("utf-8"))
    inventory = forge / "app" / ".skf-update-manual-inventory.json"
    proc = subprocess.run([sys.executable, str(HASH_CONTENT), "manual-inventory", str(package / "SKILL.md")],
                          capture_output=True)
    assert proc.returncode == 0, proc.stderr
    inventory.write_bytes(proc.stdout)
    values = {"skill_package": str(package), "forge_version": str(forge_version), "source_root": str(src),
              "forge_data_folder": str(forge), "skill_name": "app", "manual_inventory": str(inventory)}

    assert verifier.main(_argv(verify, "verifyProvenanceCompletenessHelper", values)) == 1
    found = json.loads((forge / "app" / ".skf-update-verify.json").read_bytes())
    assert found["summary"]["set_diff"] == "not-applicable" and found["missing"] == found["orphaned"] == []
    assert [s["reason"] for s in found["stale"]] == ["line-not-definition"]
    assert [c["reason"] for c in found["citations"]] == ["prefix-mismatch"]
    code = verifier.main(_argv(fix, "verifyProvenanceCompletenessHelper", values))
    fixed = json.loads(capsys.readouterr().out)
    assert code == 1 and fixed["manual_verify"]["ok"] is True
    assert sorted(a["kind"] for a in fixed["applied"]) == ["citation-line", "citation-prefix", "source-line"]
    assert [(w["kind"], w["why"]) for w in fixed["left_as_warn"]] == [("citation-line", "inside-manual-block")]
    skill_md = (package / "SKILL.md").read_bytes()
    assert b"Search is cached [SRC:pkg/api.py:L5]." in skill_md
    assert b"Keep [SRC:pkg/api.py:L4] as written." in skill_md
    assert json.loads((forge_version / "provenance-map.json").read_bytes())["entries"][0]["source_line"] == 5
    assert verifier.main(_argv(verify, "verifyProvenanceCompletenessHelper", values)) == 0
    # the verify JSON beside the lock is one of SKF's own names: the forge folder stays SKF's
    proc = subprocess.run([sys.executable, str(INVENTORY_HELPER), str(tmp_path / "skills"), "--skill", "app",
                           "--forge-data-folder", str(forge)], capture_output=True, encoding="utf-8")
    group = json.loads(proc.stdout)["forge_groups"][0]
    assert (group["ownership"], group["foreign_entries"]) == ("skf", []), group


UNQUOTED_OK = {"{source_line}", "{dry-run|detect-only}"}  # a line number and a flag's choices, never a path


def _unquoted_placeholders(call: str, helper: str) -> list[str]:
    """The `{...}` values of a documented call outside quotes, less a line number. A tag, a version or a skill's
    name is in single quotes, where a shell reads none of it."""
    rest = re.sub(r"(?<=[= ])'[^']*'", "''", call.split("uv run {" + helper + "}", 1)[1])
    outside = rest.split('"')[::2]  # the text around each quoted argument
    return [p for part in outside for p in re.findall(r"\{[^{}]+\}", part) if p not in UNQUOTED_OK]


def test_documented_helper_calls_quote_every_path():
    """A project path with a space (common under Windows and macOS user folders) stays one argument in every
    helper call this change documents: each path it passes sits in double quotes. _argv fills the values after
    the split, so it cannot see an unquoted one."""
    assert _unquoted_placeholders('uv run {h} x --a {p}/b "{q}" --r=\'{s}\' \'{t}\' --line {source_line}', "h") == ["{p}"]
    calls = [(call, "runLockHelper") for call in _lock_calls().values()]
    six_c = _slice(_read(LOAD_BASELINE), "### 6c. Detect the Source Version", "### 7.")
    calls.append((_fence(six_c, "uv run {skillInventoryHelper} version order"), "skillInventoryHelper"))
    choose = _slice(_read(MERGE_WRITE), "**Choose the version this update writes**", "**Create the version folder**")
    next_patch = re.search(r"`(uv run \{skillInventoryHelper\} version next-patch [^`]*)`", choose)
    assert next_patch, "merge §6b runs no next-patch"
    calls.append((next_patch.group(1), "skillInventoryHelper"))
    verifier = "verifyProvenanceCompletenessHelper"
    calls += [(call, "buildChangeManifestHelper") for call in _gap_calls()]  # its spot-checks run in the helper
    six_a = _slice(_read(VERIFY), "### 6. Provenance Completeness", "### 7.")
    for sub in ("verify", "fix"):
        calls.append((_fence(six_a, "uv run {" + verifier + "} " + sub), verifier))
    # write §3b and §6 relabel through the verifier and run no kind-at of their own (#1191 determinism-5)
    assert not re.findall(r"`(uv run \{" + verifier + r"\} kind-at [^`]*)`",
                          _read(WRITE) + _read(WRITE_META) + _read(VERIFY))
    calls += [(call, verifier) for call in _relabel_calls()]
    calls += [(call, verifier) for call in _move_calls()]
    assert len(calls) == 24  # #1194 dropped write.md's renewal; #1196's five new stages each release in a halt
    for call, helper in calls:
        assert _unquoted_placeholders(call, helper) == [], call


def _relabel_calls() -> tuple[str, str]:
    """write §3b's relabel of the stats helper's label violations and §6 step 2's relabel of verify's node kinds."""
    two = _read(WRITE_META)
    six = _slice(_read(VERIFY), "### 6. Provenance Completeness", "### 7.")
    return (_fence(two, "uv run {verifyProvenanceCompletenessHelper} relabel"),
            _fence(six, "uv run {verifyProvenanceCompletenessHelper} relabel"))


def _move_calls() -> tuple[str, str]:
    """merge §6b's two citation moves: the staged package's (normal mode) and the in-place one (gap-driven)."""
    six_b = _slice(_read(MERGE_WRITE), "### 6b. Write Merged Files to Disk", "### 7.")
    staged = _slice(six_b, "4. **Write and verify the merged SKILL.md in the staged package**", "5. **Publish it.**")
    in_place = _slice(six_b, "**Write the merged files in place**", "**Do NOT write here:**")
    return (_fence(staged, "uv run {verifyProvenanceCompletenessHelper} fix"),
            _fence(in_place, "uv run {verifyProvenanceCompletenessHelper} fix"))


def test_node_kinds_are_looked_up_with_kind_at():
    """§6's node-kind fix and §3b's relabel run the verifier's `relabel`, with the patterns file as --recipes, which
    applies the Relabel Rule that file points to and looks a kind up with kind-at (#584, #1191 determinism-5)."""
    write = _read(VERIFY)
    frontmatter = yaml.safe_load(_frontmatter(write))
    # #1196: §3b's relabel moved to write-metadata.md, which declares the same patterns file
    assert yaml.safe_load(_frontmatter(_read(WRITE_META)))["extractionPatternsDataHelper"] == \
        yaml.safe_load(_frontmatter(write))["extractionPatternsDataHelper"]
    # one name for extraction-patterns.md in every stage file, as re-extract.md names it
    assert "extractionPatternsHelper" not in frontmatter and "{extractionPatterns}" not in write
    assert "{extractionPatterns}" not in _read(RE_EXTRACT)
    assert frontmatter["extractionPatternsDataHelper"] == _module_path("shared/references/extraction-patterns.md")
    two = _read(WRITE_META)
    six_a = _slice(write, "### 6. Provenance Completeness", "### 7.")
    violations, node_kinds = _relabel_calls()
    for call in (violations, node_kinds):
        for token in ('--provenance "{forge_version}/provenance-map.json"', '--recipes "{extractionPatternsData}"',
                      '[--records "{run_dir}/reextract-records.json"]', '[--source-root "{source_root}"] [--no-kind-at]'):
            assert token in call, token
    assert '--violations "{run_dir}/stats.json"' in violations
    assert f'--node-kinds "{VERIFY_JSON}"' in node_kinds
    assert "which runs the ast-grep recipes for its language" not in two
    kinds = _slice(six_a, "2. **Node kinds.**", "These fixes apply")
    for token in ("Never set a kind by hand", "never changes `extraction_method`",
                  "list each `left_as_warn[]` item as a WARN with its `why`",
                  "fix no node kind and list each one as a WARN"):
        assert token in kinds, token
    # the atomic write the by-hand node-kind fix made is the verifier's now: write.md binds no atomic helper
    assert "atomicWriteHelper" not in frontmatter and "{atomicWriteHelper}" not in write
    assert "run the recipes `{extraction" not in six_a
    # §3b states no copy of the general rule: it relabels by the rule's one home and keeps only update's own clauses
    relabel = _slice(two, "**Label violations.**", "\n")
    assert "relabel it by the `## Relabel Rule` section of `{extractionPatternsData}`" in relabel
    assert "## Relabel Rule" in _read(SRC / "bmod-skf" / "scripts" / "shared" / "references" / "extraction-patterns.md")
    for gone in ("kind-at --source-root", "so `direct-read` becomes `source-read`", "**Where the kind and the tool come from:**",
                 "T1 needs evidence that an ast-grep rule matched"):
        assert gone not in relabel, gone


def _relabel_values(tmp_path: Path) -> dict:
    """The values write §3b's and §6's relabel calls take, over a map of three entries the checks flag."""
    patterns = _in_checkout(yaml.safe_load(_frontmatter(_read(VERIFY)))["extractionPatternsDataHelper"])
    src = tmp_path / "src"
    (src / "pkg").mkdir(parents=True)
    (src / "pkg" / "api.py").write_bytes(API_PY)
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    forge = tmp_path / "forge"
    forge_version = forge / "app" / "1.0.1"
    forge_version.mkdir(parents=True)
    entries = [
        # read by eye, labelled T1: part 1 sets T1-low
        {"export_name": "search", "export_type": "function", "source_file": "pkg/api.py", "source_line": 5,
         "confidence": "T1", "extraction_method": "source-read", "ast_node_type": None, "signature_source": "T1-low"},
        # an ast-grep entry with no kind, whose record names its recipe: the recipe's kind, no kind-at
        {"export_name": "search", "export_type": "function", "source_file": "pkg/other.py", "source_line": 2,
         "confidence": "T1", "extraction_method": "ast-grep", "ast_node_type": None, "signature_source": "T1"},
        # an ast-grep entry with an invented kind and no record: kind-at at its line
        {"export_name": "search", "export_type": "function", "source_file": "pkg/api.py", "source_line": 5,
         "confidence": "T1", "extraction_method": "ast-grep", "ast_node_type": "function_def",
         "signature_source": "T1"},
    ]
    (forge_version / "provenance-map.json").write_bytes(json.dumps({"entries": entries}, indent=2).encode("utf-8"))
    (run_dir / "reextract-records.json").write_bytes(json.dumps({"mode": "normal", "files": [
        {"file_path": "pkg/other.py", "exports": [
            {"name": "search", "location": "pkg/other.py:2", "extraction_method": "ast-grep",
             "ast_recipe": "python-public-functions"}]}]}).encode("utf-8"))
    return {"forge_version": str(forge_version), "run_dir": str(run_dir), "source_root": str(src),
            "forge_data_folder": str(forge), "skill_name": "app",
            "extractionPatternsData": str(patterns)}


def test_the_documented_relabel_call_relabels_the_stats_violations(tmp_path, capsys):
    """write §3b's relabel call, as written, settles the stats helper's label violations and writes the map; under
    the drift override a kind it would read from the tree is left as `kind-at-skipped` (#1191 determinism-5)."""
    values = _relabel_values(tmp_path)
    forge_version, run_dir = Path(values["forge_version"]), Path(values["run_dir"])
    stats = _module(STATS_HELPER, "skf_render_metadata_stats_relabel_prose")
    prov = json.loads((forge_version / "provenance-map.json").read_bytes())
    (run_dir / "stats.json").write_bytes(json.dumps(
        {"coherence": {"ok": False, "violations": stats.check_label_agreement(prov)}}).encode("utf-8"))
    violations, _ = _relabel_calls()
    verifier = _module(VERIFIER, "skf_verify_provenance_relabel_prose")
    code = verifier.main(_argv_with(violations, "verifyProvenanceCompletenessHelper", values,
                                    keep=("--records", "--source-root")))
    out = json.loads((run_dir / "relabel.json").read_bytes())
    assert code == 0, out
    assert [(r["entry_index"], r["field"], r["from"], r["to"]) for r in out["relabeled"]] == [
        (0, "confidence", "T1", "T1-low"), (1, "ast_node_type", None, "function_definition")]
    entries = json.loads((forge_version / "provenance-map.json").read_bytes())["entries"]
    assert stats.check_label_agreement({"entries": entries}) == []
    assert out["files_written"] == [str(forge_version / "provenance-map.json")]
    # under the drift override: --no-kind-at, and an entry with no record keeps its violation as a WARN
    entries[1]["ast_node_type"] = None
    (run_dir / "reextract-records.json").write_bytes(b'{"mode": "normal", "files": []}')
    (forge_version / "provenance-map.json").write_bytes(json.dumps({"entries": entries}).encode("utf-8"))
    (run_dir / "stats.json").write_bytes(json.dumps(
        {"coherence": {"ok": False, "violations": stats.check_label_agreement({"entries": entries})}}).encode("utf-8"))
    code = verifier.main(_argv_with(violations, "verifyProvenanceCompletenessHelper", values,
                                    keep=("--records", "--source-root", "--no-kind-at")))
    out = json.loads((run_dir / "relabel.json").read_bytes())
    assert code == 1 and out["relabeled"] == []
    assert [(w["entry_index"], w["field"], w["why"]) for w in out["left_as_warn"]] == [
        (1, "ast_node_type", "kind-at-skipped")]


@pytest.mark.skipif(AST_GREP_PIN.binary() is None, reason=AST_GREP_PIN.skip_reason())
def test_the_documented_kind_at_call_runs(tmp_path, capsys):
    """§6 step 2's relabel call finds a recipe's kind at an entry's line with the probe-ordered patterns, through
    kind-at, when no record names the recipe (#584, #1191 determinism-5)."""
    values = _relabel_values(tmp_path)
    forge_version, run_dir = Path(values["forge_version"]), Path(values["run_dir"])
    verify = Path(values["forge_data_folder"]) / "app" / ".skf-update-verify.json"
    verify.write_bytes(json.dumps({"node_kinds": [
        {"entry_index": 2, "export_name": "search", "source_file": "pkg/api.py", "source_line": 5,
         "ast_node_type": "function_def", "language": "python", "reason": "invalid-kind"}]}).encode("utf-8"))
    _, node_kinds = _relabel_calls()
    verifier = _module(VERIFIER, "skf_verify_provenance_kind_at_prose")
    code = verifier.main(_argv_with(node_kinds, "verifyProvenanceCompletenessHelper", values,
                                    keep=("--source-root",)))
    out = json.loads((run_dir / "relabel-node-kinds.json").read_bytes())
    assert code == 0, out
    assert [(r["entry_index"], r["from"], r["to"]) for r in out["relabeled"]] == [
        (2, "function_def", "function_definition")]
    entry = json.loads((forge_version / "provenance-map.json").read_bytes())["entries"][2]
    assert (entry["ast_node_type"], entry["extraction_method"]) == ("function_definition", "ast-grep")


# --------------------------------------------------------------------------
# The drift override counts nothing at HEAD (W1 handoff), and the AST protocol
# --------------------------------------------------------------------------


def test_drift_override_keeps_the_recorded_counts_and_halts_on_a_rescope():
    """Under the override write §3b takes no public API count from HEAD, so a rescope, which needs one, halts (#557)."""
    two = _read(WRITE_META)
    counts = _slice(two, "  **Public API counts under the drift override**", "\n")
    for token in ("count nothing at `{source_root}`, which is HEAD, not the pinned commit",
                  "the values `{skill_package}/metadata.json` records in `stats`",
                  "once the queued `metadata_patches[]` above are applied"):
        assert token in counts, token
    # the drift gate's own text says no new, modified or rescoped export gets here; write states only its action
    assert "drift gate halted" not in counts and "A stack never reaches this step" not in two
    assert (two.index("  **Payload (passed as JSON on stdin):**")
            < two.index("  **Public API counts under the drift override**") < two.index("  **Shape:**"))
    # the gate's reasons live in the helper that applies them (#1195): a rescope needs a public API recount
    assert _module(BUILD_MANIFEST, "skf_build_change_manifest_rescope_reason").DRIFT_RESCOPE == \
        "a public API recount from the tree (rule R1)"
    assert 'a DELETED_EXPORT "a public API recount from the tree (rule R1)"' in _gap_records_doc()
    zero_a = _zero_a()
    assert "and on every rescope, whose stats recount would count the public API there" in zero_a
    # write §3b's counts paragraph above is the one statement of the kept counts: §3 no longer catalogues what the
    # override makes other stages do (#600 w3 leanness-3)
    assert "keeps the public API counts" not in zero_a and "no spot-check in §4 moves a line" not in zero_a
    deleted = _slice(_read(GAP_CHECK), "   - **`blocked`** (`rescope_without_amendment[]`)", "\n")
    assert "drift gate halted" not in deleted and "reaches this branch" not in deleted  # no unreachable route (#600)
    # the flag's handler, not the no-skill prompt, says what the override halts on (#1195)
    init = _slice(_read(INIT), "**If `--allow-workspace-drift` was provided:**", "\n")
    assert "Under it update-skill takes nothing from HEAD" in init
    assert "every new or modified export and every rescope among them" in init
    flags = _slice(_read(CONTRACT), "| **Flags** |", "\n")
    assert ("`--allow-workspace-drift` (gap-driven only: each gap that needs the pinned tree halts "
            "`halted-for-workspace-drift` before merge, gap-spot-check.md §3b)") in flags
    # the rescope's amendment is not in the brief before step 4 §6b writes it: the halt leaves the brief as it
    # was, and a re-run asks again (W2 handoff: rule R1's brief write is idempotent and deferred)
    gate = _drift_gate()
    assert "A rescope's amendment is not in the skill brief yet (rule R1): merge-write.md §6b writes it, so this halt " \
           "leaves the brief as it was" in gate
    message = _fence(gate, "Workspace drift blocks {N} gap(s)")
    for gone in ("Kept in skill-brief.yaml", "re-run adds them again", "scope.exclude {path}"):
        assert gone not in message and gone not in gate, gone
    r1 = _slice(_read(GAP), "- **R1: DELETED_EXPORT (rescope).**", "\n- **R2:")
    for token in ("give the manifest entry a `rescope` object", "This step writes neither to the brief: merge-write.md §6b "
                  "writes both", "skips an amendment or an exclude path the brief already holds",
                  "`proposed-amendment: excluded {path} (scope-expansion); not written:"):
        assert token in r1, token
    in_place = _slice(_read(MERGE_WRITE), "**Write the merged files in place**", "**Do NOT write here:**")
    assert ("It appends each `exclude` path `scope.exclude` does not list and each amendment whose path and "
            "category do not already have its action as their latest (`skipped_duplicates` counts the others), so "
            "a re-run never adds them twice") in in_place
    summary = yaml.safe_load(_read(REPO_ROOT / "changes" / "update-drift-override-halts.yaml"))["summary"]
    for token in ("no count of the public API", "and as a rescope (a gap that takes an export out of the skill's "
                  "scope) does", "the stats keep the public API counts `metadata.json` records",
                  "A rescope's scope amendment reaches the skill brief only when the repair writes, so the halt "
                  "leaves the brief as it was"):
        assert token in summary, token
    assert "(removals, provenance line fixes" not in summary and "already wrote to the skill brief" not in summary


EXTRACT_PUBLIC_API = SRC / "bmod-skf" / "scripts" / "skf-extract-public-api.py"
EXTRACT_PUBLIC_API_PATH = _module_path("skf-extract-public-api.py")


def test_forge_tier_follows_the_ast_extraction_protocol():
    """The #556 pre-release fix for the AST extraction protocol, update part, through the recipe runner (W2
    handoff): detect-changes Category B runs skf-extract-public-api.py --mode full once over the files to extract,
    re-extract reads its output and never runs it again, gap-spot-check.md §4a runs it over its own file set, and the
    workers read by eye only the forms the recipes leave out."""
    text = _read(RE_EXTRACT)
    # re-extract runs the runner nowhere now: §4a, its one run, moved to gap-driven.md with its helper path (#600)
    assert "extractPublicApiHelper" not in yaml.safe_load(_frontmatter(text))
    assert yaml.safe_load(_frontmatter(_read(GAP_CHECK)))["extractPublicApiHelper"] == EXTRACT_PUBLIC_API_PATH
    category_b = _slice(_read(DETECT), "**Category B: export-level changes.**", "**Category C")
    call = _fence(category_b, "uv run {extractPublicApiHelper} --mode full")
    for token in ('--source-root "{source_root}"', '--files-from "{run_dir}/extract-files.json"',
                  "[--language='{language}']", "[--scope-type='{scope_type}']", "--head-cap 0",
                  '-o "{run_dir}/extraction.json"'):
        assert token in call, token
    # Category A applied the scope: with --brief the runner would skip a tracked file the scope now leaves out
    assert "--brief" not in call and "It takes no `--brief`" in category_b
    for token in ("`--head-cap 0` keeps every match", "Step 3 reads this file and never runs the runner again",
                  "**Exit 1** (`incomplete`, its JSON written): run it once more",
                  "**Exit 3 (`no-ast-grep`), no JSON on another exit, the helper is missing, or Quick tier:**",
                  "Tell the user which files were read by eye"):
        assert token in category_b, token
    one_b = _slice(text, "### 1b. Determine Extraction Strategy by Tier", "### 2. Extract Changed Files")
    forge = _slice(one_b, "**Forge tier (AST structural extraction):**", "**Tier degradation handling")
    assert "uv run {extractPublicApiHelper}" not in forge and "never run it again here" in forge
    for token in ("§4's helper takes each file's exports from its `exports[]`",
                  "an export a file defines in a form Known Limitation #11 in `{extractionPatternsData}` lists",
                  "a file `file_issues[]` names", "`entry_point_diff.extraction_gaps[]`",
                  "Step 2 already read those of the modified and added files into `{run_dir}/export-details.json`"):
        assert token in forge, token
    # what the workers read holds at every tier, Quick included
    workers = _slice(one_b, "**What the workers read (every tier):**", "\n")
    assert ("its parameter types and return type only where neither the runner nor `{run_dir}/export-details.json` "
            "records them") in workers
    # the helper seeds the runner's fields: no worker copies a label (step 5b determinism-3)
    assert "copied, never inferred" not in text
    # the hand-run protocol and its cap dance are gone: the runner runs every recipe
    for gone in ("Run the **AST Extraction Protocol**", "run it again with a higher cap", "500", "metaVariables",
                 "range.start.line", "--json", "the decision tree based on the number of changed files"):
        assert gone not in forge, gone
    tool = _slice(one_b, "**Tool resolution:**", "\n")
    # a repair never loads re-extract.md, so its tool line names only step 2's run (#600 architecture-4)
    assert "`{extractPublicApiHelper}` `--mode full` (step 2), which runs every recipe" in tool
    assert "gap-driven" not in tool
    assert "`find_code` only as the fallback of Known Limitation #4" in tool
    assert "find_code_by_rule" not in tool
    two = _slice(text, "### 2. Extract Changed Files", "### 3. Deep Tier")
    assert 'cat > "{run_dir}/extract-files.json"' not in two  # step 2's helper wrote the list
    assert ("For each file `{run_dir}/extract-files.json` lists (step 2 wrote it: the MODIFIED and ADDED files and "
            "each MOVED file's new path)") in two
    worker = _slice(text, "launch a subprocess that:", "3. Reads at each export's line")
    assert "2. Takes this file's exports from step 2's `{run_dir}/extraction.json` and `export-details.json` (§1b)" \
        in worker
    zero_a = _slice(_read(GAP_CHECK), "### 4a. Targeted Re-Extraction Branch", "### 5.")
    own = _fence(zero_a, "uv run {extractPublicApiHelper} --mode full")
    for token in ('--files-from "{run_dir}/remediation-files.json"', "[--scope-type='{scope_type}']", "--head-cap 0"):
        assert token in own, token
    # a test report may name a file the brief's scope leaves out as an export's home
    assert "--brief" not in own and "It takes no `--brief`" in zero_a
    assert "On exit 1 (`incomplete`, its JSON written) run it once more" in zero_a
    init = _slice(_read(INIT), "**Check metadata.json exists:**", "### Stack Skill Guard")
    assert "`scope_type` and `language` (when present)" in init
    assert "Follow the AST Extraction Protocol in" not in zero_a
    # §4a states what is read by eye itself: re-extract.md §1b, which it used to point to, is not loaded (#600)
    assert "as §1b says" not in zero_a and "Known Limitation #11 in `{extractionPatternsData}`" in zero_a


RUNNER_EXIT_2 = ("an input error, such as a file list it cannot read, or a failure it did not foresee, named in one "
                 "stderr line with no JSON; `uv` failing to start it exits 2 too")


def test_a_runner_input_error_halts_category_b():
    """#694: the runner's exit 2 (an input error or a failure it did not foresee, one `error:` line on stderr and
    no JSON; uv's own failure exits 2 too) HALTs Category B with that line, before the fallback clause, since
    nothing is written to the skill yet; exit 3 (no ast-grep), no JSON on another exit, a missing helper and Quick
    tier keep the empty extraction and the by-eye read."""
    category_b = _slice(_read(DETECT), "**Category B: export-level changes.**", "**Category C")
    halt = _slice(category_b, "**Exit 2** (", "**Exit 3")
    for token in (RUNNER_EXIT_2,
                  'HALT with status `blocked` (halt procedure: `phase: "detect-changes:category-b"`, the stderr line '
                  "that holds `error:` as `reason`)",
                  "No by-eye read stands in for it: the skill is not written yet"):
        assert token in halt, token
    fallback = _slice(category_b, "**Exit 3 (`no-ast-grep`), no JSON on another exit", "\n")
    assert 'write `{"exports": []}` to `{run_dir}/extraction.json`' in fallback
    assert "step 2 reads every listed file by eye" in fallback
    assert category_b.index("**Exit 1** (`incomplete`, its JSON written)") < category_b.index("**Exit 2** (") \
        < category_b.index("**Exit 3")
    assert "Exit 2 or 3" not in category_b and "after a runner failure" not in category_b
    assert "(at Quick tier, or when the runner could not run or left the file unread)" in category_b


def test_a_runner_input_error_halts_the_targeted_re_extraction():
    """#694: §4a HALTs on the runner's exit 2 with its error line (`re-extract:records`, the phase of its other
    halt), before the by-eye read that stays for exit 3, no JSON on another exit, a missing helper and Quick tier."""
    item_3 = _slice(_read(GAP_CHECK), "3. **Extract:**", "### 5.")
    halt = _slice(item_3, "On exit 2 (", "On exit 3")
    for token in (RUNNER_EXIT_2,
                  'HALT with status `blocked` (halt procedure: `phase: "re-extract:records"`, the stderr line that '
                  "holds `error:` as `reason`)",
                  "no by-eye read stands in for it, since this step has written nothing to the skill"):
        assert token in halt, token
    assert ("On exit 3, no JSON on another exit, or the helper is missing, or at Quick tier, read the files by eye "
            "(by text pattern).") in item_3
    assert item_3.index("On exit 1 (`incomplete`, its JSON written) run it once more.") < item_3.index("On exit 2 (") \
        < item_3.index("On exit 3")
    assert "exit 2 or 3" not in item_3
    # the halt names a phase this step's other halt uses, and the step writes nothing it must undo
    assert item_3.count('phase: "re-extract:records"') == 2
    assert "This step writes nothing outside `{run_dir}`" in _halt_procedure(GAP)


def test_a_still_incomplete_run_is_read_by_eye_in_the_targeted_re_extraction():
    """#710: when §4a's second runner run is still `incomplete`, each file of the file set with no export in
    `exports[]` or listed in an `errors[]` item's `unread` is read by eye, as Category B reads such a file, and the
    user is told which; the exit 1 sentence stays whole and exit 2 still HALTs with no by-eye read."""
    item_3 = _slice(_read(GAP_CHECK), "3. **Extract:**", "### 5.")
    rerun = "On exit 1 (`incomplete`, its JSON written) run it once more."
    # both conditions bind to the file set: a barrel scan's time limit can list an entry file outside it
    rule = ("When it is still incomplete, read by eye each file of the file set that has no export in `exports[]` or "
            "that an `errors[]` item lists in `unread`, and tell the user which files were read by eye.")
    assert rule in item_3
    # the rule follows the rerun and comes before exit 2's halt, which keeps no by-eye read
    assert item_3.index(rerun) < item_3.index(rule) < item_3.index("On exit 2 (")
    assert "still incomplete" not in _slice(item_3, "On exit 2 (", "On exit 3")
    # the "only" list points back at the rule rather than naming one of its two conditions
    by_eye = _slice(item_3, "Read by eye only what the recipes leave out:", "Write each export read by eye")
    assert ("a name `entry_point_diff.extraction_gaps[]` lists and a file the rule above reads after a "
            "still-incomplete run." in by_eye)
    assert "left unread" not in by_eye
    # its exports reach the details file the records call takes, in Category B step 2's shape
    assert ("in the shape detect-changes.md §2.1 Category B step 2 gives them, to `{run_dir}/remediation-details.json`"
            in item_3)
    assert item_3.count('phase: "re-extract:records"') == 2 and "exit 2 or 3" not in item_3


def test_a_still_incomplete_run_is_read_by_eye_in_category_b():
    """#722: when Category B's second runner run is still `incomplete`, step 2 reads by eye each listed file with
    no export in `exports[]` or listed in an `errors[]` item's `unread` (a failed ast-grep call can keep only some
    of a file's exports), and tells the user which files were read by eye, as gap-spot-check.md §4a's rule does; exit 2
    still HALTs with no by-eye read."""
    category_b = _slice(_read(DETECT), "**Category B: export-level changes.**", "**Category C")
    exit_1 = _slice(category_b, "**Exit 1** (`incomplete`, its JSON written)", "**Exit 2** (")
    assert (": run it once more; when still incomplete, step 2 below reads by eye each listed file with no export in "
            "`exports[]` or that an `errors[]` item lists in `unread`, and tells the user which files were read by "
            "eye.") in exit_1
    assert "still incomplete" not in _slice(category_b, "**Exit 2** (", "**Exit 3")


def test_reextract_records_are_built_by_script(tmp_path, capsys):
    """Step 5b determinism-3: re-extract §4 runs `records`, which seeds every runner-owned field and merges the
    workers' patches; the workers return only what no tool records, and step 2's workers read params and return
    types only where the runner left them null."""
    text = _read(RE_EXTRACT)
    assert yaml.safe_load(_frontmatter(text))["buildChangeManifestHelper"] == _module_path("skf-build-change-manifest.py")
    four = _slice(text, "### 4. Compile Extraction Results", "### 5.")
    assert 'cat > "{run_dir}/reextract-records.json"' not in text and "Count from that file" not in four
    call = _fence(four, "uv run {buildChangeManifestHelper} records")
    for token in ('[--extraction "{run_dir}/extraction.json"]', '[--export-details "{run_dir}/export-details.json"]',
                  '--files-from "{run_dir}/extract-files.json"', '[--patches "{run_dir}/reextract-patches"]',
                  '-o "{run_dir}/reextract-records.json"'):
        assert token in call, token
    for token in ("prints `files_extracted`, `exports_extracted` and `confidence_breakdown` (T1, T1-low, T2): never "
                  "type a record or count one by hand", 'phase: "re-extract:records"'):
        assert token in four, token
    contract = _fence(_slice(text, "### 2. Extract Changed Files", "### 3."), '{"file_path": "...", "exports": [')
    patch = json.loads(re.sub(r'"<[^"]*>"', '"x"', contract).replace('"..."', '"x"'))
    assert set(patch["exports"][0]) == {"name", "signature", "members", "docstring", "params", "return_type"}
    assert "`{run_dir}/reextract-patches/`" in _slice(text, "### 3. Deep Tier", "### 4.")
    workers = _slice(_read(DETECT), "2. **What the recipes do not record.**", "\n")
    assert "For each function export the runner found whose `params` it left null (it could not read the signature)" \
        in workers
    # no text tells a step 3 worker to extract or label exports: step 2's files and the helper hold them
    one_b = _slice(text, "### 1b. Determine Extraction Strategy by Tier", "### 2. Extract Changed Files")
    quick = _slice(one_b, "**Quick tier (text pattern matching):**", "\n")
    assert "step 2 read every listed file by text pattern into `{run_dir}/export-details.json`" in quick
    assert "§4's helper seeds each record from it" in quick
    for gone in ("via regex patterns", "via text matching", "Label every export", "matches the file's text"):
        assert gone not in text, gone
    # a malformed worker patch gets one rewrite before the halt
    assert ("On exit 1 whose error names a patch file, rewrite that file once in the shape of §2's return contract "
            "and run `records` again. On a second exit 1, any other exit 1") in four
    # run the documented call: the runner's typed params, step 2's export read by eye, a worker's docstring
    run_dir = tmp_path / "run"
    (run_dir / "reextract-patches").mkdir(parents=True)
    (run_dir / "extraction.json").write_bytes(json.dumps({"exports": [
        {"export_name": "search", "source_file": "pkg/api.py", "source_line": 5, "signature": "def search(q: str):",
         "params": [{"name": "q", "type": "str", "default": None, "optional": False}], "return_type": None,
         "ast_recipe": "py-def", "ast_node_type": "function_definition", "export_type": "function",
         "language": "python", "confidence": "T1", "extraction_method": "ast-grep"}]}).encode("utf-8"))
    (run_dir / "export-details.json").write_bytes(json.dumps({"exports": [
        {"export_name": "search", "source_file": "pkg/api.py", "params": ["q: str"], "return_type": "list"},
        {"export_name": "LIMIT", "export_type": "constant", "source_file": "pkg/api.py", "source_line": 1,
         "params": None, "return_type": None, "confidence": "T1-low", "extraction_method": "source-read"}]}).encode())
    (run_dir / "extract-files.json").write_bytes(json.dumps(["pkg/api.py"]).encode("utf-8"))
    (run_dir / "reextract-patches" / "1.json").write_bytes(json.dumps(
        {"file_path": "pkg/api.py", "exports": [{"name": "search", "docstring": "Search."}]}).encode("utf-8"))
    manifest = _module(BUILD_MANIFEST, "skf_build_change_manifest_records_prose")
    assert manifest.main(_call_args(call, "buildChangeManifestHelper", {"run_dir": str(run_dir)})) == 0
    summary = json.loads(capsys.readouterr().out)
    assert (summary["files_extracted"], summary["exports_extracted"], summary["confidence_breakdown"]) == \
        (1, 2, {"T1": 1, "T1-low": 1, "T2": 0})
    [block] = json.loads((run_dir / "reextract-records.json").read_bytes())["files"]
    search = next(r for r in block["exports"] if r["name"] == "search")
    assert (search["params"], search["return_type"], search["docstring"], search["ast_recipe"]) == \
        (["q: str"], "list", "Search.", "py-def")


def test_gap_driven_reextracted_records_are_built_by_script(tmp_path, capsys):
    """gap-spot-check.md §4a builds its `files` records with `records`, as re-extract.md §4 does, so a repair writes a
    re-extracted function's params in the form create-skill writes them (step 5b re-check)."""
    text = _read(GAP_CHECK)
    assert yaml.safe_load(_frontmatter(text))["buildChangeManifestHelper"] == _module_path("skf-build-change-manifest.py")
    zero_a = _slice(text, "### 4a. Targeted Re-Extraction Branch", "### 5.")
    call = _fence(zero_a, "uv run {buildChangeManifestHelper} records")
    for token in ('[--extraction "{run_dir}/remediation-exports.json"]',
                  '[--export-details "{run_dir}/remediation-details.json"]',
                  '--files-from "{run_dir}/remediation-files.json"', '-o "{run_dir}/remediation-records.json"'):
        assert token in call, token
    assert "never type a record" in zero_a and 'phase: "re-extract:records"' in zero_a
    # §4 bullet 2's gap-records matches §4a's records by name and copies them; §4a ends at its own extraction
    # (step 5b round 2: no numbered step in §4a describes the helper's work)
    assert "4. **Match by name:**" not in zero_a and "6. **Success summary:**" not in zero_a
    four = _slice(text, "2. **Write the gap-driven records**", "Act on its `status`")
    assert ("in `files` each record of `{run_dir}/remediation-records.json` it matched by name, or by the public name "
            "the runner gives its local name in that file, to an entry §4a scanned for, within that entry's own "
            "`resolved_paths[]`, copied as `records` wrote it (one matched by that public name is copied under it, "
            "with its own name as `local`)") in four
    # the match by that public name is gap-records' (#807): `records` gives each record the public names it carries
    doc = _gap_records_doc()
    assert ("else the first whose `aliases` hold it (matched by name, or by the public name the runner gives its "
            "local name in that file, see \"Records\")") in doc
    assert "less its `public` mark (a normal update's) and its `aliases`" in doc
    assert "A record matched by an alias is copied with `name` the public name and `local` its own name." in doc
    # it reads the runner's entry-point diff: at Quick tier, or after a runner exit 3, a renamed re-export is unmatched
    for text_ in (doc, four):
        assert "Forge tier and above" in text_ and "exits 3" in text_
    assert "(nor one the runner re-exports under that name there)" in _slice(text, "   - **`unresolved`:**", "\n")
    assert "re-exports the declared `local` name" in _read(MERGE)
    # the hand-typed record shape and labels are gone from §4 and §4a, and the hand match with
    # them (step 5b gate run 2 determinism-4)
    for gone in ('"ast_recipe": "<id of the recipe that matched', "`provenance_citation: {file}:{start_line}` from the "
                 "AST result", "`ast_node_type` set to the `kind` the matching recipe declares", '"verification": [',
                 "Record the first hit as:", "Write the file set as a JSON array"):
        assert gone not in text, gone
    # run the documented records call, gap-records on its output, then step 5's apply on the record it copied
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    (run_dir / "remediation-files.json").write_bytes(json.dumps(["internal/impl.ts"]).encode("utf-8"))
    (run_dir / "remediation-exports.json").write_bytes(json.dumps({"exports": [
        {"export_name": "fetchAll", "source_file": "internal/impl.ts", "source_line": 4, "export_type": "function",
         "signature": "export function fetchAll(limit: number = 10, opts?: Options): Item[]",
         "params": [{"name": "limit", "type": "number", "default": "10", "optional": True},
                    {"name": "opts", "type": "Options", "default": None, "optional": True}],
         "return_type": "Item[]", "ast_recipe": "ts-function", "ast_node_type": "function_declaration",
         "language": "typescript", "confidence": "T1", "extraction_method": "ast-grep"}]}).encode("utf-8"))
    (run_dir / "remediation-details.json").write_bytes(json.dumps({"exports": [
        {"export_name": "LIMIT", "source_file": "internal/impl.ts", "source_line": 1, "export_type": "constant",
         "params": None, "return_type": None, "confidence": "T1-low", "extraction_method": "source-read"}]}).encode())
    manifest = _module(BUILD_MANIFEST, "skf_build_change_manifest_gap_records")
    assert manifest.main(_call_args(call, "buildChangeManifestHelper", {"run_dir": str(run_dir)})) == 0
    assert json.loads(capsys.readouterr().out)["confidence_breakdown"] == {"T1": 1, "T1-low": 1, "T2": 0}
    [block] = json.loads((run_dir / "remediation-records.json").read_bytes())["files"]
    record = next(r for r in block["exports"] if r["name"] == "fetchAll")
    assert record["location"] == "internal/impl.ts:4"
    (run_dir / "change-manifest.json").write_bytes(json.dumps({"mode": "gap-driven", "entries": [
        _gap_entry("fetchAll", "missing-export", "NEW_EXPORT", resolved=["internal/impl.ts"], gap_id="GAP-001")]})
        .encode("utf-8"))
    provenance = tmp_path / "provenance-map.json"
    provenance.write_bytes(b'{"entries": []}')
    (run_dir / "gap-judgments.json").write_bytes(json.dumps(
        {"GAP-001": {"reachability": "public", "docstring": "Fetch every item."}}).encode("utf-8"))
    values = {"run_dir": str(run_dir), "provenance_map_path": str(provenance), "source_root": str(tmp_path),
              "workspace_drift_status": "ok", "forge_tier": "Forge"}
    code, out = _run_gap_records(_gap_calls()[1], values, capsys,
                                 keep=("--source-root", "--judgments", "--remediation-records", "--evidence"))
    assert code == 0 and out["status"] == "written", out
    assert out["targeted_reextraction"] == {"resolved_count": 1, "files_scanned": 1, "signature_files_scanned": 0,
                                            "exports_matched": 1, "tier": "Forge"}
    records = json.loads((run_dir / "reextract-records.json").read_bytes())
    [copied] = records["files"]
    # the record as `records` wrote it, byte for byte, with the docstring read at its line added
    assert copied["exports"] == [{**record, "docstring": "Fetch every item."}]
    [verification] = records["verification"]
    assert (verification["verification"], verification["new_location"], verification["resolution_source"]) == \
        ("re-extracted", "internal/impl.ts:4", "remediation-paths")
    evidence = (run_dir / "evidence-records.jsonl").read_bytes().decode("utf-8").splitlines()
    assert [json.loads(line) for line in evidence] == [{"targeted_reextraction": out["targeted_reextraction"]}]
    new_map, summary = manifest.apply_update(
        update_type="gap-driven", provenance={"entries": []}, skill_name="lib", records=records,
        generation_date="2026-10-03T00:00:00Z", test_report_run_id="r1", confidence_tier="Forge",
        manual_sections_preserved=0)
    assert summary["status"] == "written", summary
    [entry] = new_map["entries"]
    assert (entry["params"], entry["return_type"], entry["source_line"]) == \
        (["limit: number = 10", "opts?: Options"], "Item[]", 4)
    assert (entry["confidence"], entry["extraction_method"], entry["ast_node_type"]) == \
        ("T1", "ast-grep", "function_declaration")


@pytest.mark.skipif(AST_GREP_PIN.binary() is None, reason=AST_GREP_PIN.skip_reason())
def test_a_located_export_takes_the_signature_the_runner_gives_at_its_line(tmp_path, capsys):
    """#804, #809: a signature-mismatch gap on an export the map holds, and a cited new export the map lacks, take
    their params and return type from the record §4a's runner gives at the line the spot-check located, never from
    the old entry or from merge's prose. Run gap-spot-check.md §4's plan, §4a's runner and `records` calls, §4's record
    call and step 5's apply on what they wrote."""
    text = _read(GAP_CHECK)
    assert "when `reextract.entries` or `reextract.signatures` is not empty, run §4a for them" in \
        _slice(text, "   - **`planned`:**", "\n")
    zero_a = _slice(text, "### 4a. Targeted Re-Extraction Branch", "### 5.")
    assert "Runs only for the entries §4 bullet 1's plan lists in `reextract.entries` and `reextract.signatures`" \
        in zero_a
    assert "The plan adds the `file` of each export `reextract.signatures` lists" in \
        _slice(zero_a, "2. **The file set**", "\n")
    merge = _read(MERGE)
    assert "**Gap-driven `MODIFIED_EXPORT`:** its fresh extraction is its record in `files`" in \
        _slice(merge, "**Priority 4", "**Priority 5")
    assert "Document it from its record in `files`" in _slice(merge, "**Priority 5", "**Priority 6")
    assert "Leave out each part a record gives, and leave out an export whose record gives all three" in \
        _from(merge, "### 6. Compile Merge Results")
    # #1372: a local `export { ... }` list item's record, taken at its declaration or at the list, reads no params or
    # return type
    assert ("A record of an item of a local `export { ... }` list (its verification record's `declaration_line` is "
            "set, whether §4 took it at the declaration or at the list) is the exception: the runner reads no "
            "`params` or `return_type` for it, so give each one that record holds as null, and `apply` takes it "
            "from merge") in _from(merge, "### 6. Compile Merge Results")
    src = tmp_path / "src tree"
    (src / "pkg").mkdir(parents=True)
    (src / "pkg" / "api.py").write_bytes(b"def search(query: str, limit: int = 10) -> list:\n    return []\n\n\n"
                                         b"def fetch(key: str) -> bytes:\n    return b''\n")
    old = {"export_name": "search", "export_type": "function", "source_library": "lib", "params": ["q"],
           "return_type": None, "source_file": "pkg/api.py", "source_line": 1, "confidence": "T1",
           "extraction_method": "ast-grep", "ast_node_type": "function_definition", "signature_source": "T1"}
    provenance = tmp_path / "provenance-map.json"
    provenance.write_bytes(json.dumps({"entries": [old]}).encode("utf-8"))
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    (run_dir / "change-manifest.json").write_bytes(json.dumps({"mode": "gap-driven", "entries": [
        _gap_entry("search", "signature-mismatch", "MODIFIED_EXPORT", gap_id="GAP-001", match=_found("pkg/api.py", 1)),
        _gap_entry("fetch", "missing-export", "NEW_EXPORT", gap_id="GAP-002", citation={"file": "pkg/api.py", "line": 5}),
    ]}).encode("utf-8"))
    values = {"run_dir": str(run_dir), "provenance_map_path": str(provenance), "source_root": str(src),
              "workspace_drift_status": "ok", "scope_type": "full-library"}
    plan, record = _gap_calls()
    code, out = _run_gap_records(plan, values, capsys, keep=("--source-root",))
    assert code == 0 and out["status"] == "planned" and out["reextract"]["entries"] == [], out
    assert out["reextract"]["signatures"] == [{"gap_id": "GAP-001", "name": "search", "file": "pkg/api.py", "line": 1},
                                              {"gap_id": "GAP-002", "name": "fetch", "file": "pkg/api.py", "line": 5}]
    assert json.loads((run_dir / "remediation-files.json").read_bytes()) == ["pkg/api.py"]
    # §4a: the runner over the plan's files, then `records` over its output
    runner = _fence(zero_a, "uv run {extractPublicApiHelper}")
    proc = subprocess.run([sys.executable, str(EXTRACT_PUBLIC_API),
                           *_argv_with(runner, "extractPublicApiHelper", values, keep=("--scope-type",))],
                          capture_output=True, encoding="utf-8")
    assert proc.returncode == 0, proc.stderr
    manifest = _module(BUILD_MANIFEST, "skf_build_change_manifest_signatures_prose")
    records_call = _fence(zero_a, "uv run {buildChangeManifestHelper} records")
    assert manifest.main(_argv_with(records_call, "buildChangeManifestHelper", values, keep=("--extraction",))) == 0
    capsys.readouterr()
    (run_dir / "gap-judgments.json").write_bytes(json.dumps({"GAP-002": {"reachability": "public"}}).encode("utf-8"))
    code, out = _run_gap_records(record, values, capsys,
                                 keep=("--source-root", "--judgments", "--remediation-records"))
    assert code == 0 and out["status"] == "written", out
    records = json.loads((run_dir / "reextract-records.json").read_bytes())
    signatures = [(r["export_name"], r["export_type"], r["params"], r["return_type"], r["extraction_method"])
                  for r in records["verification"]]
    assert signatures == [("search", "function", ["query: str", "limit: int = 10"], "list", "ast-grep"),
                          ("fetch", "function", ["key: str"], "bytes", "ast-grep")]
    assert sorted(r["name"] for r in records["files"][0]["exports"]) == ["fetch", "search"]
    # merge's prose for the cited export gives a part no record leaves null: the record wins
    new_map, summary = manifest.apply_update(
        update_type="gap-driven", provenance=json.loads(provenance.read_bytes()), skill_name="lib", records=records,
        merge_records={"exports": [{"export_name": "fetch", "export_type": "function", "params": ["k"],
                                    "return_type": "str"}]},
        generation_date="2026-11-03T00:00:00Z", test_report_run_id="r1", confidence_tier="Forge",
        manual_sections_preserved=0)
    assert summary["status"] == "written", summary
    search, fetch = new_map["entries"]
    assert (search["params"], search["return_type"], search["source_line"], search["signature_source"]) == \
        (["query: str", "limit: int = 10"], "list", 1, "T1")
    assert (fetch["params"], fetch["return_type"], fetch["source_line"]) == (["key: str"], "bytes", 5)
    assert (fetch["confidence"], fetch["extraction_method"], fetch["signature_source"]) == \
        ("T1-low", "source-read", "T1-low")
    stats = _module(STATS_HELPER, "skf_render_metadata_stats_signatures_prose")
    assert stats.check_label_agreement(new_map) == []


def _write_counts_call() -> str:
    """write.md §3b's recipe runner call, the inline one its payload bullet makes."""
    bullet = _slice(_read(WRITE_META), "  - `exports_public_api` and `exports_internal`", "\n")
    match = re.search(r"`(uv run \{extractPublicApiHelper\} [^`]*)`", bullet)
    assert match, "no runner call in write §3b's payload"
    return match.group(1)


def test_write_counts_the_public_api_with_the_runner():
    """Step 5b determinism-1: write §3b takes `exports_public_api` and `exports_internal` from one runner pass over the
    whole scope, as create-skill's compile.md §4 does, and counts by hand only where the runner gives no count."""
    text = _read(WRITE_META)
    front = yaml.safe_load(_frontmatter(text))
    assert front["extractPublicApiHelper"] == EXTRACT_PUBLIC_API_PATH
    assert front["entryPointsByHandData"] == "shared/references/entry-points-by-hand.md"
    # a bare shared/ path resolves from the module root (SKILL.md's module-level path exception)
    assert (SRC / "bmod-skf" / "scripts" / front["entryPointsByHandData"]).is_file()
    two = _read(WRITE_META)
    assert "Judgment payload" not in two and "count of exports from public entry points" not in two
    call = _write_counts_call()
    for token in ('--mode full --source-root "{source_root}"',
                  '[--brief "{forge_data_folder}/{skill_name}/skill-brief.yaml"]', "[--language='{language}']",
                  "[--scope-type='{scope_type}']", "--head-cap 0", '-o "{run_dir}/public-api.json"'):
        assert token in call, token
    assert "--files-from" not in call
    bullet = _slice(two, "  - `exports_public_api` and `exports_internal`", "\n")
    # v4.0.0 quality gate run 1 review: where the runner gives no count (Quick tier included) or misses the files no
    # recipe reads, the hand-count file's `--mode denominator` call counts the names, the runner's with them, and
    # its JSON's counts are passed: nothing is added to a count by hand
    for token in ("unless the drift override below applies",
                  "At Quick tier, count them by `{entryPointsByHandData}`, as create-skill does, and pass the `counts` "
                  "of `{run_dir}/denominator.json`. Otherwise, from `{project-root}`, run",
                  "once over the whole scope (no `--files-from`)",
                  "with the longest timeout your shell tool takes (a large tree takes minutes)",
                  "pass its `counts.exports_public_api` and `counts.exports_internal`",
                  "On exit 1 (`incomplete`) run it once more",
                  "When its `files_without_recipes` is not empty (in-scope files no recipe reads), count those files' "
                  "entry points' names by steps 2 to 4 of `{entryPointsByHandData}`, with `--extraction "
                  "\"{run_dir}/public-api.json\"`, as create-skill's extract.md §4b does, and pass the `counts` of "
                  "`{run_dir}/denominator.json` in place of the runner's: they hold its names.",
                  "on exit 2 or 3, no JSON, a missing helper, or `entry_points.status` `no-entry-point`, count them "
                  "by `{entryPointsByHandData}` and pass the `counts` of `{run_dir}/denominator.json`",
                  "A docs-only skill has no tree to count",
                  # #1250: the helper counts a docs-only skill's doc items, never the count metadata.json recorded
                  "leave both counts out of the payload and pass `--shape docs-only`"):
        assert token in bullet, token
    for gone in ("add their names to the two counts", "count the entry points by hand",
                 "pass the values metadata.json records, as the drift override does"):
        assert gone not in bullet, gone
    # the hand-count file binds update-skill's paths, and §3b halts where it cannot run
    by_hand = " ".join((SRC / "bmod-skf" / "scripts" / front["entryPointsByHandData"]).read_text(
        encoding="utf-8").split())
    assert ("update-skill's `{forge_data_folder}/{skill_name}/skill-brief.yaml` (leave `--brief` out when that file "
            "does not exist) and `{run_dir}/denominator.json`") in by_hand
    assert "update-skill's `{run_dir}/public-api.json`" in by_hand
    comment = " ".join(line.lstrip("# ") for line in _frontmatter(text).splitlines() if line.startswith("#")
                       and ("extractPublicApiHelper" in line or "entryPointsByHandData" in line))
    assert "If it is missing, the count halts." in comment and "counts by hand" not in comment
    # the Quick-tier branch leads: the runner never runs at Quick tier, as in create-skill
    assert bullet.index("At Quick tier") < bullet.index("uv run {extractPublicApiHelper}")
    # the drift override still counts nothing at HEAD
    assert "count nothing at `{source_root}`" in _slice(two, "  **Public API counts under the drift override**", "\n")


def test_a_runner_input_error_in_write_counts_by_hand_and_warns():
    """#694: on the runner's exit 2 write §3b keeps its hand count and adds `public-api-counted-by-hand: {line}`,
    the runner's `error:` line, to `warnings[]` through the run log (the line can hold quotes), shown to the user
    and listed where the envelope lists the warnings."""
    bullet = _slice(_read(WRITE_META),
                    "  - `exports_public_api` and `exports_internal`", "\n")
    hand = ("on exit 2 or 3, no JSON, a missing helper, or `entry_points.status` `no-entry-point`, count them by "
            "`{entryPointsByHandData}` and pass the `counts` of `{run_dir}/denominator.json`.")
    warn = ("On exit 2 (an input error, such as a skill brief it cannot read, or a failure it did not foresee), also "
            "add `public-api-counted-by-hand: {line}` to `warnings[]`, `{line}` being the stderr line that holds "
            "`error:`, recorded as **Warnings go to the run log** says, and show it to the user")
    assert hand in bullet and warn in bullet and bullet.index(hand) < bullet.index(warn)
    # v4.0.0 quality gate run 1 review: the hand-count call reads the same brief, so it runs once more with the
    # brief's scope as flags, and halts when it fails again: no count is made by hand
    halt = ("When a call of `{entryPointsByHandData}` fails as its step 4 says, HALT with status `blocked` (halt "
            "procedure: `phase: \"write:public-api\"`, its `error:` line, or the helper that is missing, as "
            "`reason`).")
    assert halt in bullet and bullet.index(warn) < bullet.index(halt)
    # the names were found without the runner; the counts are still the script's (the schema says so, which
    # report.md §5b points at since #1194)
    assert "**Warnings go to the run log.** Record each warning this step adds to `warnings[]`" in _read(WRITE)
    assert "every warning follows write.md's **Warnings go to the run log** rule" in _read(WRITE_META)
    warnings = json.loads(_read(SCHEMA))["properties"]["skf_update"]["properties"]["warnings"]["description"]
    assert "public-api-counted-by-hand: entries (write.md §3b" in warnings
    assert "so the public names were found without it" in warnings and "counts were made by hand" not in warnings


def test_the_runner_names_an_input_error_in_one_line(tmp_path):
    """#694: Category B's and §4a's documented calls on a file list the runner cannot read, and write §3b's on a
    brief that is not valid YAML (five lines from PyYAML before), exit 2 with one `error:` line on stderr and no
    JSON: the line the update's halts and warning quote."""
    src = tmp_path / "src tree"
    (src / "pkg").mkdir(parents=True)
    (src / "pkg" / "api.py").write_bytes(API_PY)
    forge = tmp_path / "forge"
    (forge / "lib").mkdir(parents=True)
    (forge / "lib" / "skill-brief.yaml").write_bytes(b"language: python\nscope: [\n")
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    values = {"source_root": str(src), "forge_data_folder": str(forge), "skill_name": "lib", "run_dir": str(run_dir),
              "scope_type": "full-library", "language": "python", "brief_path": str(forge / "lib" / "skill-brief.yaml")}
    calls = {
        "extraction.json": _fence(_slice(_read(DETECT), "**Category B: export-level changes.**", "**Category C"),
                                  "uv run {extractPublicApiHelper}"),
        "remediation-exports.json": _fence(_slice(_read(GAP_CHECK), "### 4a.", "### 5."),
                                           "uv run {extractPublicApiHelper}"),
        "public-api.json": _write_counts_call(),
    }
    expected = {"extraction.json": "cannot read file list", "remediation-exports.json": "cannot read file list",
                "public-api.json": "is not valid YAML"}
    for output, call in calls.items():
        proc = subprocess.run([sys.executable, str(EXTRACT_PUBLIC_API),
                               *_call_args(call, "extractPublicApiHelper", values)],
                              capture_output=True, encoding="utf-8")
        assert (proc.returncode, proc.stdout) == (2, ""), (output, proc.stderr)
        (line,) = proc.stderr.splitlines()
        assert line.startswith("error: ") and expected[output] in line, (output, line)
        assert not (run_dir / output).exists(), output


@pytest.mark.skipif(AST_GREP_PIN.binary() is None, reason=AST_GREP_PIN.skip_reason())
def test_write_counts_call_runs(tmp_path):
    """write §3b's documented runner call, run as written: whole-scope counts, the brief's exclude applied."""
    src = tmp_path / "src tree"
    (src / "pkg").mkdir(parents=True)
    (src / "pkg" / "__init__.py").write_bytes(b"from .api import search\n\n__all__ = ['search']\n")
    (src / "pkg" / "api.py").write_bytes(API_PY + b"\n\ndef helper():\n    return 1\n")
    (src / "pkg" / "hidden.py").write_bytes(b"def kept():\n    return 1\n")
    forge = tmp_path / "forge"
    (forge / "lib").mkdir(parents=True)
    (forge / "lib" / "skill-brief.yaml").write_bytes(yaml.safe_dump(
        {"language": "python", "scope": {"include": ["pkg/**"], "exclude": ["pkg/hidden.py"]}}).encode("utf-8"))
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    values = {"source_root": str(src), "forge_data_folder": str(forge), "skill_name": "lib", "run_dir": str(run_dir),
              "scope_type": "full-library", "language": "python"}
    proc = subprocess.run([sys.executable, str(EXTRACT_PUBLIC_API),
                           *_call_args(_write_counts_call(), "extractPublicApiHelper", values)],
                          capture_output=True, encoding="utf-8")
    assert proc.returncode == 0, proc.stderr
    counts = json.loads((run_dir / "public-api.json").read_text(encoding="utf-8"))["counts"]
    assert (counts["exports_public_api"], counts["exports_internal"]) == (1, 1)


@pytest.mark.skipif(AST_GREP_PIN.binary() is None, reason=AST_GREP_PIN.skip_reason())
def test_the_documented_runner_calls_run(tmp_path):
    """detect-changes Category B's runner call and gap-spot-check.md §4a's run as written (W2 handoff).

    Category B passes no `--brief`: a tracked file the brief's scope now excludes (rule R1's rescope) keeps its
    exports, which a run with it would drop and the diff would then read as deleted. Both pass it as
    `--default-brief`, which leaves out no file.
    """
    src = tmp_path / "src tree"
    (src / "pkg").mkdir(parents=True)
    (src / "pkg" / "api.py").write_bytes(API_PY)
    (src / "pkg" / "hidden.py").write_bytes(b"def kept():\n    return 1\n")
    (src / "internal").mkdir()
    (src / "internal" / "impl.py").write_bytes(b"def hidden_home():\n    return 1\n")
    forge = tmp_path / "forge"
    (forge / "lib").mkdir(parents=True)
    (forge / "lib" / "skill-brief.yaml").write_bytes(yaml.safe_dump(
        {"language": "python", "scope": {"include": ["pkg/**"], "exclude": ["pkg/hidden.py"]}}).encode("utf-8"))
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    (run_dir / "extract-files.json").write_bytes(json.dumps(["pkg/api.py", "pkg/hidden.py"]).encode("utf-8"))
    (run_dir / "remediation-files.json").write_bytes(json.dumps(["internal/impl.py"]).encode("utf-8"))
    values = {"source_root": str(src), "forge_data_folder": str(forge), "skill_name": "lib", "run_dir": str(run_dir),
              "scope_type": "full-library", "language": "python", "brief_path": str(forge / "lib" / "skill-brief.yaml")}
    calls = {
        "extraction.json": _fence(_slice(_read(DETECT), "**Category B: export-level changes.**", "**Category C"),
                                  "uv run {extractPublicApiHelper}"),
        "remediation-exports.json": _fence(_slice(_read(GAP_CHECK), "### 4a.", "### 5."),
                                           "uv run {extractPublicApiHelper}"),
    }
    expected = {
        # the line of the name, not of the decorator above it; the excluded file's export is kept
        "extraction.json": {("search", "pkg/api.py", 5), ("kept", "pkg/hidden.py", 1)},
        # out of the brief's scope, and still read: §4a passes no --brief
        "remediation-exports.json": {("hidden_home", "internal/impl.py", 1)},
    }
    for output, call in calls.items():
        args = _call_args(call, "extractPublicApiHelper", values)
        assert Path(args[args.index("--default-brief") + 1]) == forge / "lib" / "skill-brief.yaml", output
        proc = subprocess.run([sys.executable, str(EXTRACT_PUBLIC_API), *args], capture_output=True, encoding="utf-8")
        assert proc.returncode == 0, (output, proc.stderr)
        exports = json.loads((run_dir / output).read_text(encoding="utf-8"))["exports"]
        assert {(e["export_name"], e["source_file"], e["source_line"]) for e in exports} == expected[output]


# --------------------------------------------------------------------------
# Gap-driven spot-checks: the drift override and a cited new export
# --------------------------------------------------------------------------


def _zero_a() -> str:
    """gap-driven.md §3, the workspace drift guard (re-extract.md §0.a before the carve, #600)."""
    return _from(_read(GAP), "### 3. Verify the Workspace Holds the Pinned Commit")


def _write_3() -> str:
    return _slice(_read(WRITE), "### 3. Write Updated provenance-map.json", "### 3b.")


DRIFT_NOTE = "(drift override: HEAD {head_short_sha} is not pinned {pinned_short_sha}"


def test_drift_status_binding_and_warning():
    """gap-driven.md §3 binds the status and both short SHAs; only `overridden` changes later steps (#530)."""
    zero_a = _zero_a()
    assert "Bind `{workspace_drift_status}` ← `status`" in zero_a
    assert "`{head_short_sha}` ← `head_short_sha`" in zero_a
    assert "`{pinned_short_sha}` ← the first 7 characters of `metadata.source_commit`" in zero_a
    # the flag with HEAD at the pinned commit (`ok`) moves lines as usual
    assert ("`ok` (HEAD holds the pinned commit or, for a folder below its repository's top level, the folder's "
            "committed files are the pinned commit's; with or without the flag) and `skipped` change nothing") in zero_a
    overridden = _slice(zero_a, "- **`overridden`** (helper exit 0):", "\n")
    # the helper emits a full `pinned_commit`; the warning names the short SHAs §0.a binds
    assert "{pinned_commit}" not in overridden
    assert ("add `workspace_drift_overridden: HEAD {head_short_sha} is not pinned {pinned_short_sha}` "
            "to `warnings[]`") in overridden
    # one override text: the report's Mode row shows it
    assert "report.md §2's Mode row is where the report shows it" in overridden
    assert "Workspace drift accepted via" not in overridden
    assert ("Then load, read the full file and execute `{nextStepFile}`: gap-spot-check.md §3b's drift gate runs "
            "before any spot-check.") in overridden
    assert "\u2014" not in overridden
    # a helper that fails, prints no JSON or returns another status leaves the status unbound: halt
    other = _slice(zero_a, "- **Any other result**", "\n")
    for token in ("prints no JSON", "returns a status not listed above", "HALT with status `blocked`",
                  'phase: "re-extract:workspace-drift"', "drift-check-failed"):
        assert token in other, token


# #1196: the drift gate is gap-spot-check.md's §3b, so a repair that passes gap-driven.md §3 loads it first
DRIFT_GATE = "### 3b. Drift Gate (only when {workspace_drift_status} is overridden)"
GATE_REASONS = ["a public API recount from the tree (rule R1)", "a line from the tree (rule R3)",
                "a line and a signature from the tree", "a signature from the tree"]


def _drift_gate() -> str:
    return _slice(_read(GAP_CHECK), DRIFT_GATE, "\n### 4.")


def test_drift_gate_halts_before_merge_on_every_new_or_modified_export():
    """Under the override every new or modified export halts in gap-spot-check.md, before merge (#530, #557)."""
    text = _read(GAP_CHECK)
    gate = _drift_gate()
    for token in ("HALT with status `halted-for-workspace-drift` before merge runs",
                  "merge writes nothing and §4a never runs",
                  "A rescope's amendment is not in the skill brief yet (rule R1)",
                  'phase: "re-extract:workspace-drift"'):
        assert token in gate, token
    # severity and the map no longer decide whether an entry halts: the #551 conditions are gone
    for gone in ("an export the map holds needs no new line",
                 "a non-empty `remediation_paths[]` and a blocking severity",
                 "Gaps that need a line:", "{rule R3 | remediation paths | cited export not in the map}"):
        assert gone not in gate, gone
    # the helper that applies the gate holds which entries halt and why (#1195): every export-bearing entry but a
    # MOVED_EXPORT, whatever its severity, before any spot-check, so a gap §4a would halt with nothing to scan halts
    # here first (#558 item 4); the gate lists no reason by hand
    doc = _gap_records_doc()
    for token in ("1. Drift gate (--drift-status overridden): each export-bearing entry but a MOVED_EXPORT needs the "
                  "tree, with the first reason that fits", "and no spot-check runs."):
        assert token in doc, token
    assert re.findall(r"^- `([^`]+)`: ", gate, re.M) == []
    build = _module(BUILD_MANIFEST, "skf_build_change_manifest_gate_reasons")
    assert [build.DRIFT_RESCOPE, build.DRIFT_COMPLETENESS, build.DRIFT_NOT_IN_MAP, build.DRIFT_IN_MAP] == GATE_REASONS
    message = _fence(gate, "Workspace drift blocks {N} gap(s)")
    for token in ("Workspace drift blocks {N} gap(s) that need the pinned tree.",
                  "writes nothing read at HEAD: no provenance line, signature, parameter list,\n"
                  "return type or node kind.",
                  "Gaps that need the pinned tree:",
                  '({change_category}, {severity or "no severity"})',
                  "{" + " | ".join(GATE_REASONS) + "}",
                  "pinned (metadata.source_commit): {source_commit}",
                  "{if source_ref is set: pinned ref (metadata.source_ref): {source_ref}}",
                  "a) Check out the pinned commit: git -C \"{source_root}\" checkout '{source_commit}'",
                  "If git lacks it and the remote still has it, first run: git -C \"{source_root}\" fetch origin '{source_commit}'\n"
                  "     (git fetches only a full 40-digit commit id.)\n",
                  "Run a normal update (without --from-test-report)"):
        assert token in message, token
    headless = _slice(gate, "The halt procedure takes", "\n")
    assert '`reason: "drift-override: {N} gap(s) need the pinned tree: {name} ({reason}), ..."`' in headless
    # the gate runs before any spot-check; it says §4a never runs, which §4a, reached by no entry then, does not
    # repeat (#600 leanness-6); gap-records' plan checks it first (step 5b gate run 2 determinism-4)
    assert text.index(DRIFT_GATE) < text.index("1. **Spot-check and route.**") < text.index("### 4a.")
    assert ("Run §4 bullet 1 now: with `--drift-status overridden` its plan checks this gate before any spot-check, "
            "and lists in `drift_blocked[]`") in gate
    zero_a = _slice(text, "### 4a. Targeted Re-Extraction Branch", "### 5.")
    assert "Never under the drift override" not in zero_a and "drift override" not in zero_a
    # a cited new export whose spot-check pinned a line gets a `source-read` entry there: merge Priority 5 says so,
    # where it cites the line (#1195: gap-driven.md sets no `no_reextraction` flag that nothing reads)
    assert "the line write.md §3 records in its new `source-read` entry" in \
        _slice(_read(MERGE), "**Priority 5", "**Priority 6")
    zero_a = _zero_a()
    # what the override keeps out, by name: write §3b still counts the public surface at `{source_root}`
    assert ("so update-skill takes no provenance line, signature, parameter list, return type or node kind "
            "from it") in zero_a
    assert "takes nothing from it" not in zero_a
    assert "lines move and node kinds are looked up as usual" in zero_a
    # write.md §3b and §6 state that they look up no node kind under the override, so §3 does not (#600 w3 leanness-3)
    assert "look up no node kind" not in zero_a
    assert "run no recipe at `{source_root}`, so no `kind-at`" in _slice(_read(WRITE_META), "  **Label violations.**",
                                                                          "\n")
    kinds = _slice(_read(VERIFY), "2. **Node kinds.**", "These fixes apply")
    assert "and `--no-kind-at` when `{workspace_drift_status}` is `overridden` (gap-driven.md §3: the tree read is not " \
           "the recorded commit, so run no `kind-at`)" in kinds


def test_every_change_category_halts_or_passes_the_drift_gate(tmp_path, capsys):
    """Each category gap-driven.md §1 can emit is named once by the gate: as one that halts or one that passes (#557).
    gap-records' plan applies the gate with the reasons the prose lists (step 5b gate run 2 determinism-4)."""
    # the categories are translate's table and its rescope, which its docstring lists once (step 5b round 2)
    three = _slice(_zero(), "3. **Build the change manifest through `{parseGapsHelper}`**", "   - **`needs-judgment`**")
    assert 'each entry with the fields the "Translate" section of its docstring lists' in three
    assert "change_category the table's, or DELETED_EXPORT for a rescope" in _translate_doc()
    translate = _module(PARSE_GAPS, "skf_parse_gaps_categories_prose")
    categories = [*dict.fromkeys(translate.CHANGE_CATEGORIES.values()), "DELETED_EXPORT"]
    assert sorted(categories) == sorted(["NEW_EXPORT", "MODIFIED_EXPORT", "MOVED_EXPORT", "DELETED_EXPORT",
                                         "STRUCTURAL_FIX", "metadata update"])
    # run the plan under the override: every category that halts is listed with its reason, the others pass
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    rescope = {"amendment": {"path": "pkg/x.py", "action": "excluded"}, "exclude": "pkg/x.py"}
    entries = [
        _gap_entry("cut", "missing-export", "DELETED_EXPORT", gap_id="GAP-001", rescope=rescope),
        _gap_entry("doc", "provenance-completeness", "NEW_EXPORT", gap_id="GAP-002", provenance_completeness=True),
        _gap_entry("fresh", "missing-export", "NEW_EXPORT", gap_id="GAP-003", severity="Medium"),
        _gap_entry("search", "signature-mismatch", "MODIFIED_EXPORT", gap_id="GAP-004", match=_found("pkg/a.py", 5)),
        _gap_entry("moved", "provenance-line", "MOVED_EXPORT", gap_id="GAP-005", match=_found("pkg/a.py", 9)),
        _gap_entry(None, "structural", "STRUCTURAL_FIX", gap_id="GAP-006"),
        _gap_entry(None, "metadata", "metadata update", gap_id="GAP-007"),
    ]
    (run_dir / "change-manifest.json").write_bytes(json.dumps({"mode": "gap-driven", "entries": entries}).encode())
    provenance = tmp_path / "provenance-map.json"
    provenance.write_bytes(b'{"entries": []}')
    values = {"run_dir": str(run_dir), "provenance_map_path": str(provenance), "workspace_drift_status": "overridden"}
    code, out = _run_gap_records(_gap_calls()[0], values, capsys)
    assert code == 0 and out["status"] == "drift-blocked", out
    assert [(item["gap_id"], item["reason"]) for item in out["drift_blocked"]] == [
        ("GAP-001", GATE_REASONS[0]), ("GAP-002", GATE_REASONS[1]), ("GAP-003", GATE_REASONS[2]),
        ("GAP-004", GATE_REASONS[3])]
    assert not (run_dir / "remediation-files.json").exists()  # the gate stops the run before any spot-check


def test_merge_states_no_unreachable_override_route():
    """gap-driven.md's drift gate halts on every new, modified or rescoped export before merge (#557), so merge Priority 1, 4
    and 5 no longer narrate a route no entry takes (#600 leanness); Priority 2 keeps the rule that acts."""
    merge = _read(MERGE)
    for start, end in (("**Priority 1", "**Priority 2"), ("**Priority 4", "**Priority 5"), ("**Priority 5", "**Priority 6")):
        section = _slice(merge, start, end)
        assert "drift override" not in section and "reaches this priority" not in section, start
    two = _slice(merge, "**Priority 2", "**Priority 3")
    assert "A `MOVED_EXPORT` that recorded `unknown` (the drift override among the causes)" in two


def test_relabel_runs_no_recipe_under_the_override():
    """write §3b looks up no node kind at HEAD: the violation stays, with a WARN that names the drift (#557)."""
    two = _read(WRITE_META)
    relabel = _slice(two, "**Label violations.**", "\n")
    drift = _slice(relabel, "**Under the drift override**", "This relabel applies to every entry")
    for token in ("run no recipe at `{source_root}`, so no `kind-at`",
                  "Pass `--no-kind-at`: it leaves each violation that needs a kind from the tree in place "
                  "(`kind-at-skipped`)",
                  "list it as a WARN ending ` " + DRIFT_NOTE + ")`",
                  "a relabel that reads nothing from the tree still applies",
                  "With the status `ok` or `skipped`, run the lookup as the rule says"):
        assert token in drift, token
    # the gate follows the rule whose lookup it gates, and the re-run keeps the shape (#550)
    assert relabel.index("`## Relabel Rule`") < relabel.index("**Under the drift override**")
    after = _slice(two, "Pass `--records` when that file exists", "\n")
    assert "re-run the helper with the same payload, `--shape` and `-o` (and `--skill-md` for a reference app)" in after


def test_name_lookup_filters_by_the_citation_file(tmp_path):
    """Same-name entries: the citation's normalized file, then its line, pick one; none left is not found (#530).

    Step 5b determinism-4: skf-parse-gaps.py does the lookup (each manifest entry's `map_match`, which translate
    takes for a name the gap's title gives too); §4, its R5 rule and the drift gate read it, and no step reads the
    map by eye (step 5b gate run 2 determinism-3: no `match` call by hand either).
    """
    text = _read(GAP_CHECK)
    # an ambiguous lookup is unknown: gap-records routes it, and parse-gaps' docstring says why (step 5b round 2)
    assert re.search(r"ambiguous\s+unknown", _gap_records_doc())
    assert "several are `ambiguous` (a spot-check of the wrong one would move another export's line)" in \
        " ".join(_module(PARSE_GAPS, "skf_parse_gaps_ambiguous_prose").__doc__.split())
    for gone in ("take the entries whose `export_name` equals the name", "Look each export up in the provenance map",
                 "look exports up in the provenance map", "Look it up by its `source_citation`, not by name alone",
                 "normalized as write.md §6 normalizes a path", "uv run {parseGapsHelper} match",
                 "Read the entry's `map_match`"):
        assert gone not in text, gone
    assert "(each entry with its `map_match`), never from memory" in _slice(text, "### 4. Spot-Check", "1. **")
    # the drift gate's reasons read each entry's `map_match`, in the helper that applies the gate (#1195)
    doc = _gap_records_doc()
    assert ('one whose map_match is not-found with no candidate that has a source_file "a line and a signature from '
            'the tree"') in doc
    assert ('any other (a not-found with such a candidate, a citation of another file than the map\'s entries, among '
            'them) "a signature from the tree"') in doc
    assert "map_match the `match` lookup of `name` with the kept citation" in _translate_doc()
    # translate's lookup: the citation's file and line tell two same-name entries apart, a name the title gives
    # (answered `name`) is looked up too, and a citation inside the skill package keys nothing
    translate = _module(PARSE_GAPS, "skf_parse_gaps_lookup_prose")
    entries = [{"export_name": "parse", "source_file": "pkg/a.py", "source_line": 3, "export_type": "function"},
               {"export_name": "parse", "source_file": "pkg/b.py", "source_line": 7, "export_type": "function"}]
    gaps = [{"id": "GAP-001", "title": "parse", "severity": "High", "category": "signature-mismatch",
             "source_citation": {"file": ".\\pkg\\b.py", "line": 7}, "export": "parse", "remediation": "Fix."},
            {"id": "GAP-002", "title": "Split-body mismatch: parse", "severity": "High",
             "category": "split-body-mismatch", "source_citation": {"file": "references/api.md", "line": 4},
             "export": None, "remediation": "Fix."}]
    manifest, summary = translate.translate_gaps({"status": "ok", "gaps": gaps}, entries,
                                                 {"GAP-002": {"name": "parse"}}, today="2026-10-03")
    assert summary["status"] == "written", summary
    first, second = manifest["entries"]
    assert first["map_match"]["status"] == "found" and first["map_match"]["entry"]["source_file"] == "pkg/b.py"
    assert "source_citation" not in second and second["map_match"]["status"] == "ambiguous"


def test_spot_checks_move_and_pin_no_line_under_the_override(tmp_path, capsys):
    """A drifted HEAD moves no line and pins none, and each drift `unknown` says why (#530).

    Only a rule R5 `MOVED_EXPORT` reaches a spot-check under the override (the drift gate halts every new, modified
    or rescoped export), so the outcome paragraph states the rule once; apply names the drift in its WARN for a
    `verified` R5 line itself (#600 leanness-6). gap-records records it (step 5b gate run 2 determinism-4).
    """
    text = _read(GAP_CHECK)
    outcome = _gap_records_doc()
    assert "`moved` (one definition line, not the recorded one: new_location)" in outcome
    assert "under the override a `moved` becomes unknown with unknown_reason drift-override" in outcome
    assert "its pinned_definition_lines are the numbers of its remediation's \"definition line(s) (...)\"" in outcome
    assert "unknown_reason" not in text, "the R5 drift rule is stated once, in gap-records' docstring"
    assert "unknown_reason" not in _read(RE_EXTRACT)
    assert "a cited `NEW_EXPORT` it kept from being spot-checked" not in text  # the gate halts those now (#557)
    # the reachability gate reads barrels; the drift gate halts every new export first (#557), unnarrated (#600)
    gate = _slice(text, "     - **Public-reachability gate (`NEW_EXPORT` only):**", "\n")
    assert "**Under the drift override**" not in gate and "reaches this gate" not in gate
    assert "reachability: not-checked" not in text and "`not-checked`" not in _write_3()
    # the records reach step 6 through the run folder, before §5 sends the run on (#587, W3 handoff)
    three = _slice(text, "2. **Write the gap-driven records** to `{run_dir}/reextract-records.json`", "\n")
    assert "before §5 sends the run on" in three
    summary = _slice(text, '"**Gap-driven re-extraction.**', "\n")
    assert "or a line the drift override kept from being moved): {unknown_count}. Reclassified" in summary
    assert summary.endswith("Forwarded to merge without a spot-check (structural fixes, metadata updates): "
                            "{forwarded_count}.\"")
    qualifier = _slice(text, "When `{workspace_drift_status}` is `overridden`, add: \"Every check read HEAD", "\n")
    assert "no line was moved or pinned.\"" in qualifier and "reachability" not in qualifier
    assert text.index('"**Gap-driven re-extraction.**') < text.index(qualifier)
    assert "`provenance_map.exports`" not in text
    # rule R5 gives its routing only: the spot-check outcomes and the WARNs are stated where they act (#600)
    r5 = _slice(_read(GAP), "- **R5: MOVED_EXPORT", "\n")
    assert ("Route the entry to gap-spot-check.md §4's spot-check only, with no public-reachability gate and no "
            "gap-spot-check.md §4a.") in r5
    for gone in ("drift", "records `moved`", "write.md §3", "`provenance-unverified`"):
        assert gone not in r5, gone
    # merge moves citations only for a `moved` outcome
    priority2 = _slice(_read(MERGE), "**Priority 2", "**Priority 3")
    assert "move citations only for an export whose gap-spot-check.md §4 spot-check recorded `moved`" in priority2
    assert "`MOVED_EXPORT` that recorded `unknown` (the drift override among the causes), `verified` or `missing` moves none" in priority2
    # run the documented calls under the override: the R5 line that would move records `unknown`, no new location
    src = tmp_path / "src tree"
    (src / "pkg").mkdir(parents=True)
    (src / "pkg" / "api.py").write_bytes(API_PY)
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    remediation = ("Set the provenance `source_line` of `search` in `pkg/api.py` to its definition line (5) and move "
                   "its citations to that line.")
    (run_dir / "change-manifest.json").write_bytes(json.dumps({"mode": "gap-driven", "entries": [
        _gap_entry("search", "provenance-line", "MOVED_EXPORT", severity="Low", match=_found("pkg/api.py", 4),
                   citation={"file": "pkg/api.py", "line": 4}, remediation=remediation)]}).encode("utf-8"))
    provenance = tmp_path / "provenance-map.json"
    provenance.write_bytes(b'{"entries": []}')
    values = {"run_dir": str(run_dir), "provenance_map_path": str(provenance), "source_root": str(src)}
    for status, expected in (("ok", ("moved", "pkg/api.py:5", None)), ("overridden", ("unknown", None, "drift-override"))):
        code, out = _run_gap_records(_gap_calls()[1], {**values, "workspace_drift_status": status}, capsys,
                                     keep=("--source-root",))
        assert code == 0 and out["status"] == "written", out
        [record] = json.loads((run_dir / "reextract-records.json").read_bytes())["verification"]
        assert (record["verification"], record["new_location"], record["unknown_reason"]) == expected, status
        assert record["pinned_definition_lines"] == [5] and record["reachability"] is None


def _apply_call() -> str:
    return _fence(_write_3(), "uv run {buildChangeManifestHelper} apply")


def _argv_with(call: str, helper: str, values: dict, keep: tuple = ()) -> list[str]:
    """A documented call's arguments, cut at its first redirection, with only the `[--flag ...]` groups `keep`
    names, filled in; `{project-root}`, when the case gives none, is a folder that holds none of its files."""
    call = re.split(r"\s>\s", call.replace("\\\n", " "), maxsplit=1)[0]
    kept = re.sub(r"\[(--[^\]]*)\]", lambda m: m.group(1) if re.split("[ =]", m.group(1))[0] in keep else "", call)
    return _argv(kept, helper, {"project-root": "/a/project", **values})


def test_write_adds_the_cited_export_entry_and_names_the_drift(tmp_path, capsys):
    """write §3 hands the map to apply, which adds one entry per pinned cited export and names the drift in every WARN
    under the override (#530; W3 handoff: the map is written by script from the run's records, never by hand)."""
    three = _write_3()
    # what apply writes in each mode is its docstring's, never restated in §3 (step 5b leanness-1)
    for gone in ("What `apply` writes", "- **Gap-driven mode** (`no_reextraction` true", "**The update operation block**",
                 "**For each export in the updated skill (normal mode only):**"):
        assert gone not in three, gone
    assert "never by hand" in _slice(three, "### 3. Write Updated provenance-map.json", "```bash")
    call = _apply_call()
    for token in ('[--drift-head "{head_short_sha}"]',
                  '--reextract-records "{run_dir}/reextract-records.json"', '--merge-records "{run_dir}/merge-records.json"',
                  '--manual-sections-preserved "{manual_sections_preserved}"', '-o "{forge_version}/provenance-map.json"'):
        assert token in call, token
    assert "Pass `--drift-head` only when `{workspace_drift_status}` is `overridden`" in three
    six = _slice(three, "- **0:**", "\n")
    assert "Bind `{provenance_spot_check_warnings}` ← its `warnings`" in six
    # run the documented call: the pinned cited export gets its source-read entry, every WARN names the drift
    forge_version = tmp_path / "forge data" / "lib" / "1.0.0"
    forge_version.mkdir(parents=True)
    old = {"export_name": "search", "export_type": "function", "source_library": "lib", "source_file": "pkg/api.py",
           "source_line": 5, "confidence": "T1", "extraction_method": "ast-grep",
           "ast_node_type": "function_definition", "signature_source": "T1"}
    (forge_version / "provenance-map.json").write_bytes(json.dumps({"entries": [old]}).encode("utf-8"))
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    (run_dir / "reextract-records.json").write_bytes(json.dumps({"mode": "gap-driven", "verification": [
        {"export_name": "fresh", "gap_category": "NEW_EXPORT", "severity": "High", "verification": "verified",
         "in_map": False, "map_entry": None, "source_citation": {"file": "pkg/new.py", "line": 3},
         "reachability": "public"},
        {"export_name": "search", "gap_category": "MOVED_EXPORT", "severity": "Low", "verification": "unknown",
         "in_map": True, "map_entry": None, "unknown_reason": "drift-override", "pinned_definition_lines": [7]}],
        "files": []}).encode("utf-8"))
    (run_dir / "merge-records.json").write_bytes(json.dumps({"exports": [
        {"export_name": "fresh", "export_type": "function", "params": ["x"]}]}).encode("utf-8"))
    skill_package = tmp_path / "skills" / "lib" / "1.0.0" / "lib"
    skill_package.mkdir(parents=True)
    # the commit and the ref apply writes, and the short pinned commit of the drift note, come from metadata.json
    pinned = "abcdef0" + "1" * 33
    (skill_package / "metadata.json").write_bytes(json.dumps({"exports": ["search"], "source_commit": pinned,
                                                              "source_ref": "v1"}).encode("utf-8"))
    values = {"update_type": "gap-driven", "forge_version": str(forge_version), "run_dir": str(run_dir),
              "provenance_map_path": str(forge_version / "provenance-map.json"),
              "skill_name": "lib", "generation_date": "2026-10-01T10:00:00Z", "test_report_run_id": "r1",
              "forge_tier": "Forge", "manual_sections_preserved": "0", "head_short_sha": "1234567",
              "skill_package": str(skill_package)}
    argv = _argv_with(call, "buildChangeManifestHelper", values, keep=(
        "--provenance-map", "--reextract-records", "--merge-records", "--test-report-run-id", "--drift-head"))
    manifest = _module(BUILD_MANIFEST, "skf_build_change_manifest_apply_prose")
    assert manifest.main(argv) == 0
    summary = json.loads(capsys.readouterr().out)
    written = json.loads((forge_version / "provenance-map.json").read_bytes())
    fresh = next(e for e in written["entries"] if e["export_name"] == "fresh")
    assert (fresh["source_file"], fresh["source_line"], fresh["extraction_method"], fresh["params"]) == \
        ("pkg/new.py", 3, "source-read", ["x"])
    assert written["entries"][0] == old  # an unknown on a MOVED_EXPORT leaves its entry for a person
    note = DRIFT_NOTE.replace("{head_short_sha}", "1234567").replace("{pinned_short_sha}", "abcdef0")
    assert summary["warnings"] == [
        f"provenance: search: unknown {note}; no line taken from HEAD; definition lines per the test report: [7])"]
    assert (written["test_report_run_id"], written["source_commit"], written["source_ref"]) == ("r1", pinned, "v1")
    # the exports[] §3b's metadata call writes: the name apply mapped joins the ones metadata.json held
    assert json.loads((run_dir / "metadata-lists.json").read_bytes())["exports"] == ["search", "fresh"]


def test_write_apply_reads_the_map_init_bound(tmp_path):
    """#948: `apply` reads `{provenance_map_path}`, the map init.md §4 bound (the current version's, else the flat one
    an older skill keeps in `{forge_data_folder}/{skill_name}/`), and writes `{forge_version}/provenance-map.json`. It
    read `{forge_version}/provenance-map.json`, so a repair of a flat-forge skill, whose version folder holds no map,
    exited 1 and halted at `write:provenance-map`; in a new-version run it reads the bytes merge.md §6b step 6 copied."""
    call = _apply_call()
    assert '[--provenance-map "{provenance_map_path}"]' in call
    assert '--provenance-map "{forge_version}/provenance-map.json"' not in call
    assert '-o "{forge_version}/provenance-map.json"' in call
    lead = _slice(_write_3(), "### 3. Write Updated provenance-map.json", "```bash")
    for token in ("it reads `{provenance_map_path}`, the map the update started from",
                  "the same bytes `apply` reads",
                  "In a repair `{provenance_map_path}` is the only map there is"):
        assert token in lead, token
    assert ("**Bind `{provenance_map_path}`** ← the `paths.provenance_map.path` of init.md §1's `resolve` object: "
            "`{forge_version}/provenance-map.json`, else the flat `{forge_data_folder}/{skill_name}/provenance-map.json` "
            "an older skill keeps, else null") in _read(LOAD_BASELINE)
    # a gap-driven repair of a flat-forge skill: the map is flat, the version folder holds only the test report
    group = tmp_path / "forge data" / "lib"
    forge_version = group / "1.0.0"
    forge_version.mkdir(parents=True)
    (forge_version / "test-report-lib-r1.md").write_bytes(b"report\n")
    old = {"export_name": "search", "export_type": "function", "source_library": "lib", "source_file": "pkg/api.py",
           "source_line": 5, "confidence": "T1", "extraction_method": "ast-grep",
           "ast_node_type": "function_definition", "signature_source": "T1"}
    flat_map = group / "provenance-map.json"
    flat_map.write_bytes(json.dumps({"entries": [old]}).encode("utf-8"))
    flat_bytes = flat_map.read_bytes()
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    (run_dir / "reextract-records.json").write_bytes(json.dumps({"mode": "gap-driven", "verification": [
        {"export_name": "fresh", "gap_category": "NEW_EXPORT", "severity": "High", "verification": "verified",
         "in_map": False, "map_entry": None, "source_citation": {"file": "pkg/new.py", "line": 3},
         "reachability": "public"}], "files": []}).encode("utf-8"))
    (run_dir / "merge-records.json").write_bytes(json.dumps({"exports": [
        {"export_name": "fresh", "export_type": "function", "params": ["x"]}]}).encode("utf-8"))
    skill_package = tmp_path / "skills" / "lib" / "1.0.0" / "lib"
    skill_package.mkdir(parents=True)
    (skill_package / "metadata.json").write_bytes(json.dumps({"exports": ["search"]}).encode("utf-8"))
    values = {"update_type": "gap-driven", "forge_version": str(forge_version), "run_dir": str(run_dir),
              "provenance_map_path": str(flat_map), "skill_name": "lib", "generation_date": "2026-10-01T10:00:00Z",
              "test_report_run_id": "r1", "forge_tier": "Forge", "manual_sections_preserved": "0",
              "skill_package": str(skill_package)}
    argv = _argv_with(call, "buildChangeManifestHelper", values, keep=(
        "--provenance-map", "--reextract-records", "--merge-records", "--test-report-run-id"))
    code, out = _run_script(BUILD_MANIFEST, argv)
    assert code == 0 and out["status"] == "written", out
    written = json.loads((forge_version / "provenance-map.json").read_bytes())
    assert [e["export_name"] for e in written["entries"]] == ["search", "fresh"]
    assert written["entries"][0] == old
    assert flat_map.read_bytes() == flat_bytes, "the flat map changed"


def test_a_repair_creates_the_version_forge_folder_before_apply(tmp_path):
    """#959: a repair from a test report of a skill whose forge data is flat may find no `{forge_version}` folder:
    in-place `begin` creates none, and the test-report finder falls back to a flat report. `apply` writes `-o` only
    into a folder that exists, so it exited 1 with `[Errno 2]` and the run halted at `write:provenance-map`. In
    gap-driven mode §3 now first runs report.md §5b's `mkdir -p "{forge_version}"`, in a fence of its own, and halts
    with `halted-for-write-failure` when that fails, before `apply` runs. In a repair that bound the flat map it then
    copies the flat evidence report and extraction rules into the folder when each is missing there (merge.md §6b
    step 6's rule for a new version), so §4 appends to the full report and a later version keeps the rules."""
    three = _write_3()
    mkdir_fence = '```bash\nmkdir -p "{forge_version}"\n```'
    fences = re.findall(r"```bash\n(.*?)```", three, re.S)
    assert fences.count('mkdir -p "{forge_version}"\n') == 1, fences
    # the mkdir fence is §3's first and comes right before the apply fence, which holds the apply call alone
    assert three.index("```bash") == three.index(mkdir_fence)
    assert fences.index('mkdir -p "{forge_version}"\n') + 1 == \
        next(i for i, f in enumerate(fences) if f.startswith("uv run {buildChangeManifestHelper} apply"))
    assert "mkdir" not in _apply_call()
    # the shape it reuses: report.md §5b's line, there with a warning in place of a halt
    five_b = _slice(_read(REPORT), "### 5b. Result Contract", "### 6.")
    assert _fence(five_b, "mkdir -p").startswith('mkdir -p "{forge_version}" || ')
    lead = _slice(three, "### 3. Write Updated provenance-map.json", "```bash")
    for token in ("may find no forge folder for its version, and `apply` writes only into a folder that exists",
                  "In gap-driven mode, first create it, as report.md §5b does. From `{project-root}`, run:"):
        assert token in lead, token
    halt = _slice(three, mkdir_fence, "```bash")
    for token in ("On a non-zero exit, HALT with status `halted-for-write-failure` before `apply` runs",
                  "**The forge folder of this version of {skill_name} could not be created**",
                  'phase: "write:provenance-map"', 'path: "{forge_version}"',
                  'reason: "forge-folder-not-created: <its stderr>"',
                  "which `begin` found absent, and leaves the folder empty",
                  "Then, from `{project-root}`, run:"):
        assert token in halt, token
    # after the mkdir's halt and before apply, the flat evidence report and extraction rules are copied there
    copy = ("Then, in a repair whose `{provenance_map_path}` is the flat map, copy into `{forge_version}` each of "
            "`evidence-report.md` and `extraction-rules.yaml` from `{forge_data_folder}/{skill_name}/` when it is there "
            "and `{forge_version}` does not hold it yet.")
    assert halt.index('reason: "forge-folder-not-created') < halt.index(copy) < halt.index("Then, from `{project-root}`")
    for token in ("a file `{forge_version}` already holds is never overwritten",
                  "§4 appends this update to the evidence report there",
                  "When a copy fails, HALT with the same status and phase",
                  'reason: "forge-file-not-copied: <its error>"',
                  "this run writes or copies there, which `begin` found absent",
                  "empty but for a copied `extraction-rules.yaml`, a copy of the flat file and harmless"):
        assert token in halt, token
    # the wording merge.md §6b step 6 uses when it seeds a new version's forge folder
    step_6 = _slice(_read(MERGE_WRITE), "6. **Create the forge folder**", "7. **Rebind**")
    for token in ("Copy, never move: the", "the extraction rules record how the skill was extracted"):
        assert token in step_6 and token in halt, token

    # the documented apply, in a gap-driven repair: #948's layout
    call = _apply_call()
    old = {"export_name": "search", "export_type": "function", "source_library": "lib", "source_file": "pkg/api.py",
           "source_line": 5, "confidence": "T1", "extraction_method": "ast-grep",
           "ast_node_type": "function_definition", "signature_source": "T1"}

    def layout(name: str, versioned: bool) -> tuple[Path, Path, list[str]]:
        group = tmp_path / name / "forge data" / "lib"
        forge_version = group / "1.0.0"
        group.mkdir(parents=True)
        if versioned:
            forge_version.mkdir()
        # a versioned map and report, or flat ones, an older skill's, with no folder for its version
        home = forge_version if versioned else group
        the_map = home / "provenance-map.json"
        the_map.write_bytes(json.dumps({"entries": [old]}).encode("utf-8"))
        (home / "test-report-lib-r1.md").write_bytes(b"report\n")
        (home / "evidence-report.md").write_bytes(b"# Evidence Report: lib\n\n## Creation\n")
        (home / "extraction-rules.yaml").write_bytes(b"skill: lib\nlanguage: python\n")
        run_dir = tmp_path / name / "run"
        run_dir.mkdir()
        (run_dir / "reextract-records.json").write_bytes(json.dumps({"mode": "gap-driven", "verification": [
            {"export_name": "fresh", "gap_category": "NEW_EXPORT", "severity": "High", "verification": "verified",
             "in_map": False, "map_entry": None, "source_citation": {"file": "pkg/new.py", "line": 3},
             "reachability": "public"}], "files": []}).encode("utf-8"))
        (run_dir / "merge-records.json").write_bytes(json.dumps({"exports": [
            {"export_name": "fresh", "export_type": "function", "params": ["x"]}]}).encode("utf-8"))
        skill_package = tmp_path / name / "skills" / "lib" / "1.0.0" / "lib"
        skill_package.mkdir(parents=True)
        (skill_package / "metadata.json").write_bytes(json.dumps({"exports": ["search"]}).encode("utf-8"))
        values = {"update_type": "gap-driven", "forge_version": str(forge_version), "run_dir": str(run_dir),
                  "provenance_map_path": str(the_map), "skill_name": "lib", "generation_date": "2026-10-01T10:00:00Z",
                  "test_report_run_id": "r1", "forge_tier": "Forge", "manual_sections_preserved": "0",
                  "skill_package": str(skill_package)}
        return forge_version, the_map, _argv_with(call, "buildChangeManifestHelper", values, keep=(
            "--provenance-map", "--reextract-records", "--merge-records", "--test-report-run-id"))

    def mkdir_p(folder: Path) -> None:
        folder.mkdir(parents=True, exist_ok=True)  # what the fence's `mkdir -p` does

    copied = ("evidence-report.md", "extraction-rules.yaml")

    def copy_flat(forge_version: Path) -> None:
        # what the copy after the fence does: each flat file the folder does not hold yet, copied, never moved
        for name in copied:
            if (forge_version.parent / name).is_file() and not (forge_version / name).exists():
                shutil.copyfile(forge_version.parent / name, forge_version / name)

    def files(folder: Path) -> dict[str, bytes]:
        return {p.name: p.read_bytes() for p in folder.iterdir() if p.is_file()}

    def written(forge_version: Path) -> list[str]:
        doc = json.loads((forge_version / "provenance-map.json").read_bytes())
        assert doc["entries"][0] == old
        return [e["export_name"] for e in doc["entries"]]

    # before the fix: apply alone, with no version folder, writes nothing and exits 1
    forge_version, flat_map, argv = layout("premise", versioned=False)
    proc = subprocess.run([sys.executable, str(BUILD_MANIFEST), *argv], capture_output=True, encoding="utf-8")
    assert proc.returncode == 1 and "cannot write" in proc.stderr and "[Errno 2]" in proc.stderr, proc.stderr
    assert not forge_version.exists()
    # the flat forge: mkdir makes the folder, the copy brings the flat evidence report and extraction rules, and
    # apply exits 0 and writes the old and new entries there; every flat file, the map included, is as it was
    forge_version, flat_map, argv = layout("flat", versioned=False)
    flat = files(forge_version.parent)
    mkdir_p(forge_version)
    copy_flat(forge_version)
    code, out = _run_script(BUILD_MANIFEST, argv)
    assert code == 0 and out["status"] == "written", out
    assert written(forge_version) == ["search", "fresh"]
    assert sorted(os.listdir(forge_version)) == [*copied, "provenance-map.json"]
    for name in copied:
        assert (forge_version / name).read_bytes() == flat[name], name
    assert files(forge_version.parent) == flat, "a flat file changed"
    # a folder that already holds a versioned evidence report: the copy keeps it and brings only the extraction rules
    forge_version, flat_map, argv = layout("partial", versioned=False)
    flat = files(forge_version.parent)
    mkdir_p(forge_version)
    (forge_version / "evidence-report.md").write_bytes(b"# Evidence Report: lib 1.0.0\n")
    copy_flat(forge_version)
    assert (forge_version / "evidence-report.md").read_bytes() == b"# Evidence Report: lib 1.0.0\n"
    assert (forge_version / "extraction-rules.yaml").read_bytes() == flat["extraction-rules.yaml"]
    assert files(forge_version.parent) == flat, "a flat file changed"
    # the folder exists, with the version's map: mkdir changes nothing, and apply writes as before
    forge_version, the_map, argv = layout("versioned", versioned=True)
    before = {p.name: p.read_bytes() for p in forge_version.iterdir()}
    mkdir_p(forge_version)
    assert {p.name: p.read_bytes() for p in forge_version.iterdir()} == before
    code, out = _run_script(BUILD_MANIFEST, argv)
    assert code == 0 and out["status"] == "written", out
    assert written(forge_version) == ["search", "fresh"]


def test_new_entry_labels_pass_the_stats_helper():
    """The entry apply writes for a pinned cited export passes skf-render-metadata-stats.py's label check (#530),
    and carries the signature_source write §3 says §3b's stats helper bins (step 5b leanness-1)."""
    assert "Every entry `apply` writes carries `signature_source`, which §3b's stats helper bins" in \
        _slice(_write_3(), "`{update_type}` follows the run's mode", "\n")
    manifest = _module(BUILD_MANIFEST, "skf_build_change_manifest_labels_prose")
    doc, summary = manifest.apply_update(
        update_type="gap-driven", provenance={"entries": []}, skill_name="cognee",
        records={"mode": "gap-driven", "files": [], "verification": [
            {"export_name": "search", "gap_category": "NEW_EXPORT", "severity": "High", "verification": "verified",
             "in_map": False, "map_entry": None, "reachability": "public",
             "source_citation": {"file": "cognee/api/v1/search/search.py", "line": 27}}]},
        merge_records={"exports": [{"export_name": "search", "export_type": "function", "params": ["query: str"]}]},
        generation_date="2026-10-01T10:00:00Z", test_report_run_id="r1", confidence_tier="Forge",
        manual_sections_preserved=0)
    assert summary["status"] == "written"
    [entry] = doc["entries"]
    assert {key: entry[key] for key in ("confidence", "extraction_method", "ast_node_type", "signature_source")} == \
        {"confidence": "T1-low", "extraction_method": "source-read", "ast_node_type": None, "signature_source": "T1-low"}
    spec = importlib.util.spec_from_file_location("skf_render_metadata_stats_prose", STATS_HELPER)
    stats = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(stats)
    assert stats.check_label_agreement({"entries": [entry]}) == []


def test_report_shows_the_override_once():
    """The Mode row is the report's one override text; the schema names the warning and the spot-check WARNs (#530,
    #1194: report.md §5b points at the schema)."""
    report = _read(REPORT)
    two = _slice(report, "### 2. Present Change Summary", "### Changes Applied")
    row = _slice(two, "- `gap-driven.md §3` accepted a drifted workspace", "\n")
    assert "this row is where the report shows §3's override warning" in row
    assert ("(workspace drift accepted: spot-checks read HEAD {head_short_sha}, not pinned {pinned_short_sha}; "
            "no provenance line moved or pinned)") in row
    # a run that writes shows the other warnings of its run too, apply's among them, and this one not again
    assert ("{when `{run_dir}/warnings.jsonl` holds a line: **Warnings:** {each different one the report does not state "
            "above, once}}") in _slice(report, "this row is where the report shows §3's override warning", "### Confidence Tier")
    assert "each warning the run recorded (`{run_dir}/warnings.jsonl`, one per line)" in _slice(
        report, "### 1. Handle No-Change Shortcut", "### 1a.")
    assert "{provenance_spot_check_warnings}" not in report
    warnings = json.loads(_read(SCHEMA))["properties"]["skf_update"]["properties"]["warnings"]["description"]
    assert "workspace_drift_overridden" in warnings
    assert "spot-check entries left for a person to decide" in warnings and "left unchanged" not in warnings


def _doc_line(name: str, *needles: str) -> str:
    """The one line of docs/{name} that holds every needle."""
    lines = [line for line in _read(REPO_ROOT / "docs" / name).splitlines() if all(n in line for n in needles)]
    assert len(lines) == 1, (name, needles, len(lines))
    return lines[0]


def test_override_is_described_where_the_flag_is():
    """init.md, SKILL.md and the docs say the override moves or pins no line and halts on gaps that need one.

    init.md's flag handler and both docs pages also say it takes no signature, parameter list, return type or
    node kind from HEAD, so every new or modified export halts, whatever its severity, and the invocation contract
    gives the flag one clause (#557). The no-skill prompt lists no flag but `--from-test-report` and `--dry-run`, so
    the handler says it (#1195).
    """
    init = _slice(_read(INIT), "**If `--allow-workspace-drift` was provided:**", "\n")
    for token in ("update-skill takes nothing from HEAD", "halted-for-workspace-drift",
                  "every new or modified export and every rescope among them",
                  "step 5 does not re-pin `metadata.source_commit`"):
        assert token in init, token
    # gap-driven.md §3 holds what the override keeps out
    assert "so update-skill takes no provenance line, signature, parameter list, return type or node kind from it" \
        in _zero_a()
    flags = _slice(_read(CONTRACT), "| **Flags** |", "\n")
    assert ("each gap that needs the pinned tree halts `halted-for-workspace-drift` before merge, gap-spot-check.md §3b"
            in flags)
    # the docs say it in their own words; the #551 wording, under which only a gap that needed a line halted, is gone
    gap_driven = ("`--allow-workspace-drift`", "Update Skill with `--from-test-report`")
    verifying = _doc_line("verifying-a-skill.md", *gap_driven)
    workflows = _doc_line("workflows.md", *gap_driven)
    for doc in (verifying, workflows):
        for token in ("takes nothing from", "provenance line", "signature, parameter list, return type or node kind",
                      "new or changed export", "whatever its severity", "`halted-for-workspace-drift`",
                      "before it changes the skill"):
            assert token in doc, token
    assert "a gap that needs a line from the source" not in verifying
    assert "stops on a gap that needs one" not in workflows
    # the reports verifying-a-skill.md says still run hold only categories the drift gate lets through; removed
    # exports stay out, as the gate halts on a rescope once write.md §3b keeps the recorded public API counts
    doc = _gap_records_doc()
    passes = (_slice(doc, "Its STRUCTURAL_FIX and metadata update entries", "export-bearing.")
              + _slice(doc, "each export-bearing entry but a MOVED_EXPORT", " needs the tree"))
    still_runs = _slice(verifying, "A report whose gaps are only", " still runs")
    for category, words in (("MOVED_EXPORT", "provenance line fixes"), ("STRUCTURAL_FIX", "structural fixes"),
                            ("metadata update", "metadata patches")):
        assert category in passes and words in still_runs, category
    assert "removed exports" not in still_runs
    for text in (init, flags, verifying, workflows):
        assert "\u2014" not in text


def test_docs_say_a_rescope_halts_under_the_override():
    """Both docs pages say a rescope halts under the override, as gap-driven.md's drift gate does (#557).

    Its public API recount needs the pinned tree, the brief amendment is not written yet so the brief stays as it
    was, and a run
    that still goes ahead keeps the public API counts metadata.json records.
    """
    gate = _drift_gate()
    assert 'a DELETED_EXPORT "a public API recount from the tree (rule R1)"' in _gap_records_doc()
    assert "A rescope's amendment is not in the skill brief yet (rule R1): merge-write.md \u00a76b writes it, so this halt " \
           "leaves the brief as it was" in gate
    counts = _slice(_read(WRITE_META), "  **Public API counts under the drift override**", "\n")
    assert "the values `{skill_package}/metadata.json` records in `stats`" in counts
    gap_driven = ("`--allow-workspace-drift`", "Update Skill with `--from-test-report`")
    for name in ("verifying-a-skill.md", "workflows.md"):
        line = _doc_line(name, *gap_driven)
        rescope = _slice(line, "A rescope (", "a re-run asks again")
        for token in ("stops", "the same way", "public API", "needs the pinned tree", "amendment", "has not written",
                      "stays as it was"):
            assert token in rescope, (name, token)
        assert "the stats keep the public API counts `metadata.json` records" in line, name


# --------------------------------------------------------------------------
# Gap-driven routing: blocking gaps with no path, split-body findings
# --------------------------------------------------------------------------

BLOCKING_RULE = ("blocking unless it is `Medium`, `Low` or `Info`, compared case-insensitively, so a missing or "
                 "unrecognized one is blocking, like `Critical` and `High`")


def test_one_severity_rule_in_gap_driven_and_write(tmp_path, capsys):
    """A missing or unrecognized severity is blocking wherever a gap is routed by severity (#558 item 5): gap-driven.md
    states the rule once, where its routing runs, and gap-records applies it with apply's NON_BLOCKING."""
    text = _read(GAP_CHECK)
    two = _slice(text, "1. **Spot-check and route.**", "2. **Write the gap-driven records**")
    assert "A severity is " + BLOCKING_RULE in two
    assert "only a `Medium`, `Low` or `Info` gap may degrade to `unknown`" in two
    assert text.count(BLOCKING_RULE) == 1
    assert "`severity` is `Critical` or `High`" not in text  # the test a missing severity slipped through
    # §4a restates no routing: §4 bullet 1's plan lists its entries (#600 w3 leanness-5; step 5b round 2)
    header = _slice(text, "Runs only for the entries §4 bullet 1's plan lists", "\n")
    assert "lists in `reextract.entries`" in header
    for gone in (BLOCKING_RULE, "blocking severity", "`Medium`", "provenance-completeness"):
        assert gone not in header, gone
    # the prose around §4a states the same rule, an unrecognized severity included
    for gone in ("citation-less Critical/High", "the Critical/High HALT",
                 "Critical and High gaps, and gaps with no severity"):
        assert gone not in text, gone
    assert "for a gap with a blocking `severity` (§4 bullet 1) and no citation that pins a line" in header
    # SKILL.md's rule asks where each statement was read, not an AST match (#1195): a gap read by eye stands
    assert "It produces source provenance for a gap" in header and "AST" not in header
    # re-extract.md keeps no gap-driven exception in its Rules: a repair never loads it (#600 architecture-4)
    assert "**Exception (gap-driven mode):**" not in _read(RE_EXTRACT)
    template = " ".join(_fence(text, "Targeted re-extraction failed for {N} gap(s).").split())
    assert ("A blocking gap (any severity but Medium, Low or Info, a missing or unrecognized one included) must "
            "resolve to source provenance.") in template
    why = _slice(text, "**Why halt instead of degrading to `unknown`:**", "\n")
    assert "a null citation on a blocking gap lets the skill pass re-test" in why
    assert "Critical or High gap by definition" not in why
    refused = _slice(_write_3(), "- **3** (`status` `refused`):", "\n")
    assert "with a severity other than `Medium`, `Low` or `Info`, a missing one included" in refused
    # the helper applies the same rule, case-insensitively: each blocking gap with nothing to scan is unresolved,
    # and a Medium one degrades to `unknown`
    manifest = _module(BUILD_MANIFEST, "skf_build_change_manifest_severity")
    assert manifest.NON_BLOCKING == ("medium", "low", "info")
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    entries = [_gap_entry(f"e{i}", "signature-mismatch", "MODIFIED_EXPORT", severity=severity, gap_id=f"GAP-00{i}")
               for i, severity in enumerate(("high", None, "Unknown", "MEDIUM"), start=1)]
    (run_dir / "change-manifest.json").write_bytes(json.dumps({"mode": "gap-driven", "entries": entries}).encode())
    provenance = tmp_path / "provenance-map.json"
    provenance.write_bytes(b'{"entries": []}')
    values = {"run_dir": str(run_dir), "provenance_map_path": str(provenance), "workspace_drift_status": "ok"}
    code, out = _run_gap_records(_gap_calls()[1], values, capsys)
    assert code == 0 and out["status"] == "unresolved", out
    assert [item["gap_id"] for item in out["unresolved"]] == ["GAP-001", "GAP-002", "GAP-003"]
    assert {item["files_scanned"] for item in out["unresolved"]} == {0}


def test_a_blocking_entry_the_map_holds_stays_unchanged_with_what_to_fix():
    """#805: a blocking gap whose export the map holds is never re-extracted and never halts; when the rules cannot
    check its entry (`ambiguous`, `unknown`, `missing`), gap-driven.md, write.md and the docstring say it stays
    unchanged, and apply's warning names the cause and the one fix a re-run acts on, never a Remediation file."""
    text = _read(GAP_CHECK)
    two = _slice(text, "1. **Spot-check and route.**", "2. **Write the gap-driven records**")
    assert ("A blocking gap whose export the map does not hold must produce provenance read from the source or halt "
            "in this file before merge: for such an export, only a `Medium`, `Low` or `Info` gap may degrade to "
            "`unknown`.") in two
    held = _slice(two, "A `NEW_EXPORT` or `MODIFIED_EXPORT` whose export the map holds", "\n")
    for token in ("(its `map_match` is `found` or `ambiguous`, or `not-found` with a candidate that has a "
                  "`source_file`: the gap cites another file than the map's entries of its name) never goes to §4a's "
                  "targeted re-extraction "
                  "(`reextract.entries`), whatever its severity", "its entry stays unchanged",
                  "naming the cause of an `unknown`", "give the gap a `file:line` Source at the definition when that "
                  "file holds only one of them", "fix the entry by hand (set its `source_file` and `source_line` to "
                  "the line that defines it), since the re-run checks the same entry again"):
        assert token in held, token
    zero = _slice(_write_3(), "- **0:**", "\n")
    assert ("a `NEW_EXPORT` or `MODIFIED_EXPORT` the map holds whose spot-check ended `missing` or `unknown` keeps its "
            "entry unchanged") in zero
    assert "it also names the gap and the one fix a re-run acts on (gap-spot-check.md §4 bullet 1)" in zero
    for doc_text in (held, zero):
        assert "Remediation" not in doc_text  # a remediation path is never read for an export the map holds
    summary = _slice(text, '"**Gap-driven re-extraction.**', "\n")
    assert "Missing (entry left unchanged): {missing_count}." in summary and "several map entries of its name" in summary
    assert ("A `NEW_EXPORT` or `MODIFIED_EXPORT` the provenance map holds that ends `missing` or `unknown` keeps its "
            "entry unchanged") in _slice(text, "### 5. Display the Repair Summary", "This step asks")
    doc = _gap_records_doc()
    assert ("A NEW_EXPORT or MODIFIED_EXPORT the map holds entries of its name for (its map_match found or "
            "ambiguous, or not-found with a candidate that has a source_file) never goes to targeted re-extraction, "
            "whatever its severity") in doc
    assert "UNKNOWN_REASONS gives each its words" in doc
    apply_doc = _docstring(BUILD_MANIFEST, "Apply (update-skill write.md §3):", "Metadata (update-skill write.md")
    for token in ("names an unknown's unknown_reason and its words (UNKNOWN_REASONS)",
                  "the one fix a re-run acts on", "names the drift, after the outcome's cause"):
        assert token in apply_doc, token


def test_a_gap_citing_another_file_than_the_map_is_never_reextracted():
    """#824: a gap whose citation names another file than the map's entries of its name, and pins no line there, is
    `unknown` (`cited-elsewhere`) whatever its severity, never re-extracted; apply's warning gives the fix for each
    side, write.md points to it, and merge keeps the export's documented content."""
    text = _read(GAP_CHECK)
    held = _slice(text, "A `NEW_EXPORT` or `MODIFIED_EXPORT` whose export the map holds", "\n")
    for token in ("or the check at a citation of another file pins no line (`unknown`, `cited-elsewhere`: that file's "
                  "declaration may be another package's, so it is never re-extracted), its entry stays unchanged",
                  "For a `cited-elsewhere` gap, whatever its severity, the warning names the gap, the cited file and "
                  "its check's cause (such as `missing` or `no-definition`), and where the map holds the name",
                  "when the map is right, re-run Test Skill, since the test compared another file's declaration, and "
                  "if the gap comes back, exclude the cited file in the brief's scope when the skill does not cover "
                  "it (not when the cited file is gone); when an export moved, fix that map entry by hand, then "
                  "re-run update-skill.", "When its check read nothing at the cited file (no source tree, the "
                  "verifier missing, a failed check), the warning says instead to give update-skill the source tree, "
                  "ask the bmad skill to run `bmad setup skf` from the project root, or fix what the check failed "
                  "on, then re-run update-skill."):
        assert token in held, token
    assert "a citation of another file than the map's entries of its name, no single definition line" in \
        _slice(text, '"**Gap-driven re-extraction.**', "\n")
    assert "(`cited-elsewhere`) is never re-extracted," in \
        _slice(text, "### 5. Display the Repair Summary", "This step asks")
    zero = _slice(_write_3(), "- **0:**", "\n")
    assert "a failed or skipped check, a citation of another file than the map's entries of its name)" in zero
    assert ("A `cited-elsewhere` gap, whatever its severity, takes its own warning and fix in their place "
            "(gap-spot-check.md §4 bullet 1).") in zero
    r3 = _slice(_read(GAP), "- **R3: provenance-completeness.**", "\n")
    assert ("One exception: when the map holds the name at another file than the gap cites (`map_match` "
            "`not-found` with a candidate that has a `source_file`), its provenance is not absent, so "
            "gap-spot-check.md §4 records it `unknown` (`cited-elsewhere`) and never re-extracts it (gap-spot-check.md "
            "§4 bullet 1).") in r3
    merge = _read(MERGE)
    four = _slice(merge, "**Priority 4", "**Priority 5")
    assert ("- **Gap-driven `MODIFIED_EXPORT` recorded `unknown` or `missing`** (gap-spot-check.md §4 located no line for "
            "it, and step 5's `apply` warns with the cause, `cited-elsewhere` or `outside-scope` among them): keep its "
            "documented content as it stands. Never rewrite it from the gap's text") in four
    assert ("- **Gap-driven `NEW_EXPORT` recorded `unknown` with `cited-elsewhere` or `outside-scope`** "
            "(gap-spot-check.md "
            "§4: the provenance map already holds its name at another file than the gap cites, or the skill brief's "
            "scope leaves out the file the gap names): add nothing for it, and never document it from the gap's text") \
        in _slice(merge, "**Priority 5", "**Priority 6")
    doc = _gap_records_doc()
    assert ("When the map holds entries of its name (in_map, which a not-found has only for a citation of another "
            "file than theirs), one of them with a source_file, and no check pins a line (unknown or missing): "
            "unknown, unknown_reason cited-elsewhere, whatever its severity (a provenance_completeness one too), and "
            "never re-extracted") in doc
    assert "Candidates with no source_file (placeholders) do not count." in doc
    apply_doc = _docstring(BUILD_MANIFEST, "Apply (update-skill write.md §3):", "Metadata (update-skill write.md")
    assert "A cited-elsewhere one, whatever its severity, takes in their place a warning" in apply_doc
    assert _module(BUILD_MANIFEST, "skf_build_change_manifest_cited").UNKNOWN_REASONS["cited-elsewhere"] == \
        "the gap cites another file than the provenance map's entries of its name"


BRIEF_FLAG = '[--brief "{forge_data_folder}/{skill_name}/skill-brief.yaml"]'


def test_a_gap_outside_the_brief_scope_is_never_repaired_there(tmp_path, capsys):
    """#824: both gap-records calls in gap-spot-check.md §4 pass the skill brief, whose scope bounds the repair: a gap
    whose files the scope leaves out is `unknown` (`outside-scope`) whatever its severity, never checked, scanned or
    repaired there, with no halt; merge adds nothing for it and write.md names its warning."""
    plan, record = _gap_calls()
    for call in (plan, record):
        assert BRIEF_FLAG in call, call
    text = _read(GAP_CHECK)
    two = _slice(text, "1. **Spot-check and route.**", "2. **Write the gap-driven records**")
    assert ("`--brief` when `{forge_data_folder}/{skill_name}/skill-brief.yaml` exists (a skill built without a brief, "
            "such as a quick skill, has no scope to keep to, so nothing is left out)") in two
    scoped = _slice(two, "   With `--brief`, the brief's scope bounds the repair", "\n")
    for token in ("a cited file or a Remediation path the scope leaves out is never checked, scanned or repaired from",
                  "a gap the scope keeps from a repair ends `unknown`, whatever its severity, with no halt",
                  "`unknown`, `cited-elsewhere`, with `citation_check` `outside-scope`",
                  "either is `unknown`, `outside-scope`, its record's `outside_scope` listing the files left out",
                  "Step 5's `apply` adds no entry for an `outside-scope` gap, a placeholder included, and warns",
                  "when the skill covers that file, change the brief's scope so it takes it (its `scope.include` or "
                  "`scope.exclude`), then re-run update-skill; otherwise re-run Test Skill, since the test compared a "
                  "declaration the skill does not cover",
                  "When the gap cites a file the scope takes, the warning also names what its check there found",
                  "the warning gives no advice to exclude the cited file, since the scope already leaves it out, and "
                  "when the export moved there it says to change the brief's scope so it takes that file (its "
                  "`scope.include` or `scope.exclude`) and fix the map entry by hand",
                  "A file the scope takes is repaired from as before"):
        assert token in scoped, token
    assert "Pass `--brief` and `--extraction` as bullet 1 does" in \
        _slice(text, "2. **Write the gap-driven records**", "   - **`unresolved`:**")
    zero_a = _slice(text, "### 4a. Targeted Re-Extraction Branch", "### 5.")
    assert "as they are, less each one the brief's scope leaves out" in _slice(zero_a, "2. **The file set**", "\n")
    assert ("It takes no `--brief`: §4 bullet 1's plan already left out each file a gap cites or its Remediation "
            "names that the brief's scope leaves out.") in zero_a
    # nothing is read for a gap the scope keeps from a repair, so the drift gate passes it
    assert ("An entry the brief's scope keeps from a repair before anything is read for it (step 3 records it "
            "outside-scope, or cited-elsewhere with citation_check outside-scope, with no check run and nothing to "
            "scan) passes.") in _gap_records_doc()
    assert "a file the brief's scope leaves out, several map entries of its name" in \
        _slice(text, '"**Gap-driven re-extraction.**', "\n")
    assert ("One the brief's scope keeps from a repair (`outside-scope`, or `cited-elsewhere` with `citation_check` "
            "`outside-scope`) is never checked, scanned or repaired from a file the scope leaves out") in \
        _slice(text, "### 5. Display the Repair Summary", "This step asks")
    assert "The other: no file it cites or its Remediation names that the skill brief's scope leaves out is read" in \
        _slice(_read(GAP), "- **R3: provenance-completeness.**", "\n")
    merge = _read(MERGE)
    assert "`cited-elsewhere` or `outside-scope` among them" in _slice(merge, "**Priority 4", "**Priority 5")
    assert "but not one whose `unknown_reason` is `outside-scope`, for which `apply` adds no entry" in \
        _slice(merge, "In gap-driven mode, write what step 5's `apply` reads from merge", "```bash")
    zero = _slice(_write_3(), "- **0:**", "\n")
    assert ("An `outside-scope` gap (the skill brief's scope leaves out the file it names), whatever its severity, adds "
            "no entry, a placeholder included, and is never refused, with its own warning") in zero
    assert "`unknown` for any cause but `outside-scope`" in _slice(_write_3(), "- **3** (`status` `refused`):", "\n")
    doc = _gap_records_doc()
    for token in ("The brief's scope (--brief, the skill brief) bounds the repair (#824), by "
                  "skf-classify-changed-files.py's load_scope and Scope.takes",
                  "none of them is checked, scanned or repaired from",
                  "Without --brief (a skill with no brief) there is no scope test and nothing is left out",
                  "An entry with no match whose outside_scope is not empty is unknown, unknown_reason outside-scope"):
        assert token in doc, token
    apply_doc = _docstring(BUILD_MANIFEST, "Apply (update-skill write.md §3):", "Metadata (update-skill write.md")
    assert "unknown, outside-scope unchanged and no entry added, whatever its severity (never refused)" in apply_doc
    manifest = _module(BUILD_MANIFEST, "skf_build_change_manifest_outside_scope")
    assert manifest.UNKNOWN_REASONS["outside-scope"] == (
        "the brief's scope leaves out a file the gap cites or its Remediation names, so the export is not read there")
    # run both documented calls with the brief kept: a Critical gap the map lacks, whose only file is another
    # package's, is planned for no scan and written `unknown`, never `unresolved`
    src = tmp_path / "src tree"
    (src / "pkg").mkdir(parents=True)
    (src / "pkg" / "api.py").write_bytes(API_PY)
    (src / "vendor").mkdir()
    (src / "vendor" / "api.py").write_bytes(API_PY)
    forge = tmp_path / "forge data"
    (forge / "lib").mkdir(parents=True)
    (forge / "lib" / "skill-brief.yaml").write_bytes(b"name: lib\nscope:\n  include:\n    - pkg/**\n")
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    entries = [_gap_entry("search", "signature-mismatch", "MODIFIED_EXPORT", severity="Critical", gap_id="GAP-001",
                          citation={"file": "vendor/api.py", "line": 5}, resolved=["vendor/api.py"])]
    (run_dir / "change-manifest.json").write_bytes(json.dumps({"mode": "gap-driven", "entries": entries}).encode())
    provenance = tmp_path / "provenance-map.json"
    provenance.write_bytes(b'{"entries": []}')
    values = {"run_dir": str(run_dir), "provenance_map_path": str(provenance), "source_root": str(src),
              "workspace_drift_status": "ok", "forge_data_folder": str(forge), "skill_name": "lib"}
    code, out = _run_gap_records(plan, values, capsys, keep=("--source-root", "--brief"))
    assert code == 0 and out["status"] == "planned", out
    assert out["reextract"] == {"entries": [], "files": [], "signatures": []}
    assert json.loads((run_dir / "remediation-files.json").read_bytes()) == []
    code, out = _run_gap_records(record, values, capsys, keep=("--source-root", "--brief"))
    assert code == 0 and out["status"] == "written", out
    [result] = json.loads((run_dir / "reextract-records.json").read_bytes())["verification"]
    assert (result["verification"], result["unknown_reason"], result["outside_scope"]) == \
        ("unknown", "outside-scope", ["vendor/api.py"])
    # without the brief (a skill with none) the same gap is checked at its citation, as before
    code, out = _run_gap_records(plan, values, capsys, keep=("--source-root",))
    assert code == 0 and out["reextract"]["signatures"] == [
        {"gap_id": "GAP-001", "name": "search", "file": "vendor/api.py", "line": 5}], out


def test_blocking_gap_without_a_path_halts_in_gap_driven_before_merge(tmp_path, capsys):
    """No citation that pins a line and no path in the Remediation: gap-records lists it with files_scanned 0 (#558),
    and §4 bullet 2's `unresolved` handler halts with `halted-for-remediation-path` before merge."""
    text = _read(GAP_CHECK)
    zero_a = _slice(text, "### 4a. Targeted Re-Extraction Branch", "### 5.")
    assert "a run that routes none here skips it" in _slice(zero_a, "Runs only for the entries", "\n")
    # the routing and the match are gap-records', stated once in its docstring (step 5b round 2)
    doc = _gap_records_doc()
    for token in ("or with no citation: targeted re-extraction (§4a) for a provenance_completeness entry with a source "
                  "root, for a blocking one whatever its resolved_paths",
                  "each routed entry with resolved_paths takes the first export of its name in the blocks of those "
                  "files", "An entry with no match, or no path to scan, is unresolved"):
        assert token in doc, token
    # the halt is where the status that triggers it is read: §4 bullet 2's `unresolved` handler
    unresolved = _slice(text, "   - **`unresolved`:**", "   - **`needs-judgment`:** for each item")
    assert "or had no path to scan (`files_scanned: 0`)" in unresolved
    assert "A found export the public-reachability gate below finds internal is a resolution, not a failure." in \
        unresolved
    for gone in ("4. **Match by name:**", "5. **Track failures across all qualifying entries.**", "§4a item 5"):
        assert gone not in text, gone
    assert "`remediation_paths[]` is empty OR" not in text  # the empty-paths way into `unknown` is gone
    template = _fence(unresolved, "Targeted re-extraction failed for {N} gap(s).")
    for token in ('- {name} ({severity or "no severity"})', 'remediation_paths: {paths, or "none named"}',
                  'rejected_paths:    {each refused path (its reason), or "none"}',
                  "files_scanned:     {count}", "a) Add a `file:line` citation", "b) Edit the Remediation text",
                  "c) Downgrade the gap(s) to Medium/Low/Info"):
        assert token in template, token
    for token in ("HALT with status `halted-for-remediation-path`, under `--dry-run` too",
                  "Step 4 (merge) has not run; no partial writes", 'phase: "re-extract:targeted-reextraction"'):
        assert token in unresolved, token
    # run it: a citation that pins no line goes on to the routing as if it had none, so a blocking one with no
    # path is unresolved, while a citation that pins a line is verified and reaches §4a for its signature only
    src = tmp_path / "src tree"
    (src / "pkg").mkdir(parents=True)
    (src / "pkg" / "api.py").write_bytes(API_PY)
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    entries = [
        _gap_entry("search", "signature-mismatch", "MODIFIED_EXPORT", gap_id="GAP-001",
                   citation={"file": "pkg/api.py", "line": 5}),
        _gap_entry("absent", "signature-mismatch", "MODIFIED_EXPORT", gap_id="GAP-002",
                   citation={"file": "pkg/api.py", "line": 2}, remediation="Look `pkg/nowhere.py` up."),
    ]
    entries[1]["rejected_paths"] = [{"path": "pkg/nowhere.py", "reason": "not-found"}]
    entries[1]["resolved_paths"] = []
    (run_dir / "change-manifest.json").write_bytes(json.dumps({"mode": "gap-driven", "entries": entries}).encode())
    provenance = tmp_path / "provenance-map.json"
    provenance.write_bytes(b'{"entries": []}')
    values = {"run_dir": str(run_dir), "provenance_map_path": str(provenance), "source_root": str(src),
              "workspace_drift_status": "ok"}
    plan, record = _gap_calls()
    code, out = _run_gap_records(plan, values, capsys, keep=("--source-root",))
    assert code == 0 and [e["gap_id"] for e in out["reextract"]["entries"]] == ["GAP-002"], out
    assert out["reextract"]["files"] == ["pkg/api.py"]
    assert out["reextract"]["signatures"] == [{"gap_id": "GAP-001", "name": "search", "file": "pkg/api.py", "line": 5}]
    (run_dir / "remediation-records.json").write_bytes(json.dumps({"mode": "normal", "files": [
        {"file_path": "pkg/api.py", "exports": []}]}).encode("utf-8"))
    code, out = _run_gap_records(record, values, capsys, keep=("--source-root", "--remediation-records"))
    assert code == 0 and out["status"] == "unresolved", out
    assert out["unresolved"] == [{"gap_id": "GAP-002", "name": "absent", "severity": "High",
                                  "remediation_paths": [], "files_scanned": 0, "exports_found_in_scan": 0,
                                  "rejected_paths": [{"path": "pkg/nowhere.py", "reason": "not-found"}]}]
    assert not (run_dir / "reextract-records.json").exists()  # the halt comes before any record


def test_gap_driven_dry_run_stops_before_merge():
    """gap-spot-check.md §5 routes a --dry-run to the report, so a gap-driven --dry-run never loads merge (#558 item 6)."""
    text = _read(GAP_CHECK)
    five = _slice(text, "### 5. Display the Repair Summary and Route", "\n- **Otherwise**")
    for token in ("load `{reportFile}` (report.md, NOT `{nextStepFile}`)", "so a gap-driven `--dry-run` writes nothing",
                  "A halt in §3b or §4 (the drift gate, the targeted re-extraction) stops a `--dry-run`"):
        assert token in five, token
    assert yaml.safe_load(_frontmatter(text))["reportFile"] == "report.md"
    assert "Skip all remaining sections of step 3" not in text and "Skip sections 1" not in text
    six = _slice(_read(RE_EXTRACT), "### 6. Route to Next Step", "\n- **Otherwise**")
    assert "load `references/report.md` (NOT `{nextStepFile}`)" in six
    assert "Proceeding to merge" not in _slice(text, '"**Gap-driven re-extraction.**', "\n")  # §5's branch says it
    halt = "a gap-driven.md or gap-spot-check.md halt such as `halted-for-remediation-path` or `halted-for-workspace-drift` still stops it"
    assert halt in _slice(_read(CONTRACT), "| **Flags** |", "\n")


def test_write_keeps_a_documented_defensive_halt(tmp_path):
    """A blocking `unknown` that still reaches write §3 halts with a documented status and phase (#558).

    `halted-for-remediation-path` tells a pipeline nothing was written; this halt comes after merge rewrote
    SKILL.md in place, so it takes `blocked`, the schema's status for a halt with no code of its own. `apply`
    refuses it (exit 3) and writes nothing, and the halt's rollback restores what merge wrote (#587).
    """
    halt = _slice(_write_3(), "- **3** (`status` `refused`):", "\n")
    for token in ("HALT with status `blocked`", "write no `metadata.json`, `provenance-map.json` or other artifact",
                  '`phase: "write:provenance-map"`', '`path: "{forge_version}/provenance-map.json"`',
                  "blocking-gap-unresolved", "`apply` wrote nothing, and no null citation is written",
                  # merge Priority 5 and 8 may have edited reference files too
                  "The halt restored SKILL.md and references/ from the snapshot step 4 took"):
        assert token in halt, token
    assert "restore them from version control or a backup" not in _read(WRITE)
    forge_version = tmp_path / "forge"
    forge_version.mkdir()
    (forge_version / "provenance-map.json").write_bytes(b'{"entries": []}\n')
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    (run_dir / "reextract-records.json").write_bytes(json.dumps({"mode": "gap-driven", "verification": [
        {"export_name": "lost", "gap_category": "NEW_EXPORT", "severity": None, "verification": "unknown",
         "in_map": False, "map_entry": None}]}).encode("utf-8"))
    (tmp_path / "metadata.json").write_bytes(b'{"exports": []}\n')
    values = {"update_type": "gap-driven", "forge_version": str(forge_version), "run_dir": str(run_dir),
              "provenance_map_path": str(forge_version / "provenance-map.json"),
              "skill_name": "lib", "generation_date": "2026-10-01T10:00:00Z", "forge_tier": "Quick",
              "manual_sections_preserved": "0",
              "skill_package": str(tmp_path)}
    argv = _argv_with(_apply_call(), "buildChangeManifestHelper", values,
                      keep=("--provenance-map", "--reextract-records"))
    code, out = _run_script(BUILD_MANIFEST, argv)
    assert code == 3 and out == {"status": "refused", "blocking_unresolved": [{"export_name": "lost",
                                                                              "severity": None}]}
    assert (forge_version / "provenance-map.json").read_bytes() == b'{"entries": []}\n'
    assert not (run_dir / "metadata-lists.json").exists()
    status = json.loads(_read(SCHEMA))["properties"]["skf_update"]["properties"]["status"]["enum"]
    assert "blocked" in status and "halted-for-remediation-path" in status


def test_a_public_api_update_maps_and_documents_only_its_public_surface(tmp_path):
    """#685: detect-changes §1 binds the scope type, metadata.json's else the brief's, which Category B's runner
    records in extraction.json; re-extract §4's `records` marks each export by the runner's public surface, merge
    Priority 5 and write §3b's `exports[]` follow the mark, and write §3's documented `apply` adds no name off it."""
    detect = _read(DETECT)
    bind = _slice(detect, "**The scope type this run reads.**", "\n")
    for token in ("Bind `{scope_type}` ← the `scope_type` metadata.json records (init.md §2), else the `scope.type` "
                  "of `{brief_path}` when that file exists and names one",
                  "Category B's runner takes it as `--scope-type` and writes it to `{run_dir}/extraction.json` as "
                  "`scope.type`, where step 3's `records` and step 5's `apply` read it"):
        assert token in bind, token
    # bound once the brief is, before Category B runs the runner with it: reconcile-scope.md binds the brief before
    # step 2 starts, and §1 reads the copy it made (#1196)
    assert "**The brief this run reads.**" in _read(RECONCILE)
    assert detect.index("Bind `{brief_path}` ← `{run_dir}/skill-brief.yaml` when that copy exists") \
        < detect.index("**The scope type this run reads.**") < detect.index("**Category B: export-level changes.**")
    category_b = _slice(detect, "**Category B: export-level changes.**", "**Category C")
    assert "`--scope-type` when §1 bound `{scope_type}`" in category_b
    assert "`--scope-type` when metadata.json records them" not in category_b
    # Quick tier or a runner failure: the fallback file keeps the scope type, so apply can say the surface was not
    # applied
    assert "with `\"scope\": {\"type\": \"{scope_type}\"}` when §1 bound `{scope_type}`" in category_b
    four = _slice(_read(RE_EXTRACT), "### 4. Compile Extraction Results", "### 5.")
    for token in ("it marks each export `public: true` or `public: false` by the runner's public surface",
                  "prints `marked_not_public`, the count of `public: false`", "In degraded mode the mark is not used"):
        assert token in four, token
    # merge, exports[] and apply keep and re-add the same names, and only a normal-mode update uses the mark
    held = ("unless the provenance map holds the export (by name, or by module path, `ops.text.Splitter`, in one entry of its file, when "
            "nothing there but a Python function is named `text`; at its `old_path` for a MOVED file) or the old name it renames, or this update removes an entry of its name (a `DELETED_EXPORT`, a DELETED file's entry)")
    priority5 = _slice(_read(MERGE), "**Priority 5", "**Priority 6")
    for token in ("**A `public-api` skill's public surface (normal mode only):**",
                  "whose record in `{run_dir}/reextract-records.json` is marked `public: false`", held,
                  "A record with no `public` mark is documented as before",
                  "an export the map already holds keeps its content (Priority 4) whatever its mark",
                  "In gap-driven and degraded mode document every record whatever its mark"):
        assert token in priority5, token
    # write §3b's metadata call writes the exports[] apply lists, which follows the entries it changed (v4.0.0
    # quality gate run 1, skf-update-skill determinism-1)
    two = _read(WRITE_META)
    assert '--lists "{run_dir}/metadata-lists.json"' in two and "Set `exports`" not in two
    assert "In normal mode, add no name whose record" not in _read(WRITE)
    zero = _slice(_write_3(), "- **0:**", "\n")
    for token in ("`not_public` lists, `{name, file}`, each new export of a `public-api` skill it did not add",
                  "it adds every name, with one warning that says so"):
        assert token in zero, token
    # nothing reads a list of them from a file, so apply writes none (#1192 leanness-7)
    assert "not-public.json" not in _read(WRITE) and "--not-public-out" not in _apply_call()
    # the documented records and apply calls over a public-api run: an ADDED file with a public and an internal name
    run_dir = tmp_path / "run dir"
    run_dir.mkdir()
    added = "cognee/api/v1/cognify/cognify.py"
    runner = {"export_name": "cognify", "export_type": "function", "source_file": added, "source_line": 5,
              "params": [], "return_type": None, "language": "python", "ast_node_type": "function_definition",
              "ast_recipe": "python-public-functions", "confidence": "T1", "extraction_method": "ast-grep"}
    (run_dir / "extraction.json").write_bytes(json.dumps({
        "scope": {"type": "public-api"},
        "exports": [runner, {**runner, "export_name": "get_default_tasks", "source_line": 1}],
        "entry_points": {"status": "barrel", "by_language": {"python": "barrel"}},
        # the runner's record of `from .api.v1.cognify import cognify` (#703: the function its package binds)
        "entry_point_diff": {"public": [{"name": "cognify", "language": "python", "entry": "cognee/__init__.py",
                                         "via": "re-export", "local": None, "file": added, "line": 5}],
                             "internal": [], "extraction_gaps": [], "outside_scope": []}}).encode("utf-8"))
    (run_dir / "extract-files.json").write_bytes(json.dumps([added]).encode("utf-8"))
    (run_dir / "change-manifest.json").write_bytes(json.dumps({"total_export_changes": 0, "per_file": [
        {"file_path": added, "status": "ADDED", "exports_affected": []}]}).encode("utf-8"))
    records = _argv_with(_fence(four, "uv run {buildChangeManifestHelper} records"), "buildChangeManifestHelper",
                         {"run_dir": str(run_dir)}, keep=("--extraction",))
    code, out = _run_script(BUILD_MANIFEST, records)
    assert code == 0 and out["status"] == "written", out
    marks = {r["name"]: r["public"] for b in json.loads((run_dir / "reextract-records.json").read_bytes())["files"]
             for r in b["exports"]}
    assert marks == {"cognify": True, "get_default_tasks": False}
    forge_version = tmp_path / "forge" / "1.6.2"
    forge_version.mkdir(parents=True)
    (forge_version / "provenance-map.json").write_bytes(b'{"entries": []}\n')
    (tmp_path / "metadata.json").write_bytes(b'{"exports": []}\n')
    values = {"update_type": "incremental", "forge_version": str(forge_version), "run_dir": str(run_dir),
              "provenance_map_path": str(forge_version / "provenance-map.json"),
              "skill_name": "lib", "generation_date": "2026-10-01T10:00:00Z", "forge_tier": "Forge",
              "manual_sections_preserved": "0",
              "skill_package": str(tmp_path)}
    code, out = _run_script(BUILD_MANIFEST, _argv_with(_apply_call(), "buildChangeManifestHelper", values, keep=(
        "--provenance-map", "--manifest", "--extraction", "--reextract-records")))
    assert code == 0 and out["status"] == "written", out
    assert out["entries"]["added"] == ["cognify"]
    assert out["not_public"] == [{"name": "get_default_tasks", "file": added}] and len(out["warnings"]) == 1
    assert json.loads((run_dir / "metadata-lists.json").read_bytes())["exports"] == ["cognify"]
    assert not (run_dir / "not-public.json").exists()
    written = json.loads((forge_version / "provenance-map.json").read_bytes())
    assert [e["export_name"] for e in written["entries"]] == ["cognify"]


def test_write_writes_metadata_json_through_its_documented_calls(tmp_path, monkeypatch, capsys):
    """v4.0.0 quality gate run 1, skf-update-skill determinism-1: §3's apply lists exports[], scripts[] and assets[],
    §3b's stats call writes its -o file, and §3b's metadata call writes metadata.json from both, as documented: a kept
    script row stays as it was, a new script gets the purpose its file states, the stats a patch or a component
    library added stay, the bookkeeping keys go, and the stats helper's check finds the file coherent."""
    run_dir, forge_version, skill_package, src = (tmp_path / "run", tmp_path / "forge" / "1.1.0",
                                                  tmp_path / "skills" / "lib" / "1.1.0" / "lib", tmp_path / "src")
    for folder in (run_dir, forge_version, skill_package, src / "tools"):
        folder.mkdir(parents=True)
    (src / "tools" / "new.py").write_bytes(b"#!/usr/bin/env python3\n# Rebuild the search index.\n")
    entry = {"export_name": "search", "export_type": "function", "source_file": "pkg/api.py", "source_line": 5,
             "confidence": "T1", "extraction_method": "ast-grep", "ast_node_type": "function_definition",
             "signature_source": "T1"}
    script = {"file_name": "scripts/run.sh", "file_type": "script", "source_file": "tools/run.sh",
              "confidence": "T1-low", "extraction_method": "file-copy", "content_hash": "sha256:old"}
    (forge_version / "provenance-map.json").write_bytes(json.dumps({"entries": [entry], "file_entries": [script]})
                                                        .encode("utf-8"))
    kept_row = {"file": "scripts/run.sh", "purpose": "Run it, as the author put it", "source_file": "tools/run.sh",
                "confidence": "T1-low"}
    (skill_package / "metadata.json").write_bytes(json.dumps({
        "name": "lib", "version": "1.0.0", "description": "Lib 1.0.", "scope_type": "component-library",
        "source_commit": "aaa", "source_ref": "v1", "generation_date": "2026-01-01T00:00:00Z", "exports": ["search"],
        "scripts": [kept_row], "stats": {"exports_documented": 1, "effective_denominator": 1,
                                         "components_registered": 1, "notes": "patched"},
        "confidence_distribution": {"t1": 1, "t1_low": 0, "t2": 0, "t3": 0}, "last_update": "2026-01-01",
        "update_type": "incremental"}).encode("utf-8"))
    (run_dir / "change-manifest.json").write_bytes(b'{"total_export_changes": 0, "per_file": []}')
    (run_dir / "new-files.json").write_bytes(json.dumps({"new_files": [{"source_file": "tools/new.py",
                                                                         "kind": "script"}]}).encode("utf-8"))
    values = {"update_type": "incremental", "forge_version": str(forge_version), "run_dir": str(run_dir),
              "provenance_map_path": str(forge_version / "provenance-map.json"),
              "skill_name": "lib", "generation_date": "2026-10-01T10:00:00Z", "forge_tier": "Forge",
              "manual_sections_preserved": "0",
              "skill_package": str(skill_package), "source_root": str(src), "new_version": "1.1.0",
              "target_commit": "bbb", "record_commit": "bbb"}
    code, out = _run_script(BUILD_MANIFEST, _argv_with(_apply_call(), "buildChangeManifestHelper", values, keep=(
        "--provenance-map", "--manifest", "--new-files", "--source-root")))
    assert code == 0 and out["status"] == "written", out
    lists = json.loads((run_dir / "metadata-lists.json").read_bytes())
    new_row = {"file": "scripts/new.py", "purpose": "Rebuild the search index.", "source_file": "tools/new.py",
               "confidence": "T1-low"}
    assert lists == {"exports": ["search"], "scripts": [kept_row, new_row], "assets": []}
    two = _read(WRITE_META)
    library = _fence(two, STATS_LIBRARY)
    # the scripts / assets inventories come from the lists file apply wrote
    payload = re.search(r"echo '(.*)' \\", library).group(1).replace("{N}", "1").replace("{M}", "0")
    argv = [arg.replace("{forge_version}", str(forge_version)).replace("{run_dir}", str(run_dir))
            for arg in shlex.split(library.split("uv run {renderMetadataStatsHelper}", 1)[1])]
    stats = _module(STATS_HELPER, "skf_render_metadata_stats_metadata_call")
    monkeypatch.setattr(sys, "stdin", io.StringIO(payload))
    assert stats.main(argv) == 0, capsys.readouterr()
    meta_call = _fence(two, "uv run {buildChangeManifestHelper} metadata")
    # #1252: the merged SKILL.md, whose frontmatter description the update changed
    (skill_package / "SKILL.md").write_bytes(b"---\nname: lib\ndescription: Lib 1.1, merged.\n---\n\n# lib\n")
    # the installed SKF and step 2's runner output name the toolchain this run used (#801)
    (tmp_path / "_bmad" / "skf").mkdir(parents=True)
    (tmp_path / "_bmad" / "skf" / "package.json").write_bytes(b'{"version": "4.0.0"}')
    (run_dir / "extraction.json").write_bytes(b'{"ast_grep": {"path": "ast-grep", "version": "0.45.3"}, "exports": []}')
    values.update({"project-root": str(tmp_path), "qmd_version": "2.0.1"})
    code, out = _run_script(BUILD_MANIFEST, _argv_with(meta_call, "buildChangeManifestHelper", values,
                                                       keep=("--version", "--source-commit", "--extraction",
                                                             "--qmd-version")))
    tools = {"ast_grep": "0.45.3", "qmd": "2.0.1", "skf": "4.0.0"}
    assert code == 0 and out == {"status": "written", "metadata": (skill_package / "metadata.json").as_posix(),
                                 "version": "1.1.0", "exports": 1, "scripts": 2, "assets": 0, "tool_versions": tools,
                                 "dropped_stats": ["effective_denominator"],
                                 "warnings": ["metadata: stats.effective_denominator dropped: this run's stats helper "
                                              "did not write it",
                                              # create-skill writes no notes for a component library
                                              "metadata: stats.notes kept from an earlier run; check it still "
                                              "describes this run's counts"]}, out
    written = json.loads((skill_package / "metadata.json").read_bytes())
    assert (written["version"], written["generation_date"], written["source_commit"], written["source_ref"]) == \
        ("1.1.0", "2026-10-01T10:00:00Z", "bbb", "v1")
    # #1252: the description follows the merged SKILL.md, in the place metadata.json held it
    assert written["description"] == "Lib 1.1, merged." and list(written)[:3] == ["name", "version", "description"]
    assert written["scripts"] == [kept_row, new_row] and "last_update" not in written and "update_type" not in written
    assert written["tool_versions"] == tools
    assert written["stats"]["components_registered"] == 1 and written["stats"]["notes"] == "patched"
    assert written["stats"]["scripts_count"] == 2 and "effective_denominator" not in written["stats"]
    check = subprocess.run([sys.executable, str(STATS_HELPER), str(forge_version / "provenance-map.json"), "--check",
                            str(skill_package / "metadata.json")], capture_output=True, encoding="utf-8")
    assert json.loads(check.stdout)["coherence"] == {"ok": True, "violations": []}, check.stdout


def test_a_moved_export_across_files_names_its_old_file():
    """#686: the change manifest names the file a MOVED_EXPORT across files left, where `apply` finds its entry."""
    # the manifest's shape is the helper's docstring; detect-changes.md reprints no envelope (#1195)
    shape = _docstring(BUILD_MANIFEST, "Manifest (build's output):", "Gap records (update-skill")
    assert ("Each per_file item's exports_affected holds {name, change_type, old_line, new_line}, and old_file for an "
            "export that moved across files (a MOVED_EXPORT, or a MODIFIED_EXPORT or RENAMED_EXPORT that also changed)"
            ) in shape
    assert "The helper emits the unified manifest envelope" not in _read(DETECT)
    # merge's script moves a cross-file citation to the new file, never by hand (#1191 determinism-1)
    priority2 = _slice(_read(MERGE), "**Priority 2", "**Priority 3")
    for token in ("§6b moves each `MOVED_EXPORT`'s citations (in gap-driven mode, each record marked `moved`) by "
                  "script: never move a citation by hand",
                  "when the change manifest gives it an `old_file` (a move across files), to the file its `per_file` "
                  "item names, keeping its prefix",
                  "**A file that only moved** (a MOVED `per_file` item with `same_content`): the same script takes every "
                  "citation of its `old_path`, with a line or without one, to its `file_path`"):
        assert token in priority2, token
    assert "Update file:line citations in generated content" not in priority2


def test_split_body_findings_route_to_a_structural_fix(tmp_path, capsys):
    """A Source inside the skill package marks a split-body finding: STRUCTURAL_FIX, never MODIFIED_EXPORT (#547)."""
    zero = _zero()
    rows = [line for line in zero.splitlines() if line.startswith("| ")]
    split = next(i for i, row in enumerate(rows) if "Split-body inconsistency" in row)
    signature = next(i for i, row in enumerate(rows) if "`signature-mismatch`" in row)
    assert split < signature  # read top-down, the split-body row comes first
    assert rows[split].startswith("| `split-body-mismatch` | Split-body inconsistency:")
    # #841: two reference files are a pair too, so the row names no body side
    assert ("Split-body inconsistency: two files of the skill (the SKILL.md body or a `references/*.md` file) "
            "document one export differently, with a `Source:` inside the skill package") in rows[split]
    assert ("STRUCTURAL_FIX, see rule R2 (for an older report, this row takes precedence over the Signature mismatch "
            "row below)") in rows[split]
    assert "MODIFIED_EXPORT" not in rows[split]
    r2 = _slice(zero, "- **R2: STRUCTURAL_FIX.**", "\n- **R3")
    for token in ("a coherence finding from `skf-scan-skill-md-structure.py`",
                  "a split-body consistency finding (test-skill coverage-check §1b `cross_check_mismatches`): two "
                  "files of the skill (the SKILL.md body or a `references/*.md` file) document one export "
                  "differently.",
                  "Its `category` is `split-body-mismatch`; in a report older than the ledger, recognize it by its "
                  "`Source:`, which points inside the skill package",
                  "at the skill's own `SKILL.md` or at one of its `references/*.md` files",
                  "while its issue sets the SKILL.md body against a `references/*.md` file",
                  "Test for it before the High \"Signature mismatch\" row",
                  "a High signature gap whose `Source:` points into the source tree, or that has no `Source:`, "
                  "stays `MODIFIED_EXPORT`",
                  "routes to merge Priority 8",
                  "it never adds, modifies, or removes a provenance `entries[]` row",
                  # #779: the side the pinned source contradicts, kept for merge, the body only as the fallback
                  "its `Source:` names the side the pinned source contradicts (test-skill coverage-check §5b), "
                  "which bullet 3's helper keeps as the entry's `package_citation` when the ledger recorded its "
                  "category, and merge Priority 8 says which file it edits"):
        assert token in r2, token
    # the fallback chain lives in merge Priority 8 alone
    for gone in ("merge Priority 8 edits the `references/*.md` file to match the body.",
                 "the file the remediation names to change", "when neither names one"):
        assert gone not in r2, gone
    assert "\u2014" not in r2
    assert ("source_citation the gap's, left out when it is null or names a line inside the skill package: "
            "`SKILL.md` or a `.md` file under `references/`, written relative to the package, after "
            "`{skill_package}/`, or after the package folder of SKF's layout (`skills/{name}/{version}/{name}/` or "
            "`skills/{name}/`, after any leading folders)") in _translate_doc()
    assert ("package_citation a `split-body-mismatch` gap's in-package citation, {\"file\", \"line\"}, its file "
            "relative to the package (`{skill_package}/` dropped): the file merge Priority 8 edits. Left out for any "
            "other gap, and for one whose category is a judgment's answer: an older report's Source may name the "
            "body it kept") in _translate_doc()
    # a STRUCTURAL_FIX needs nothing from the tree: forwarded as is, and the drift gate lets it through
    written = _slice(_read(GAP_CHECK), "   - **`written`:** keep its `counts` for §5", "\n")
    assert "with no spot-check, no provenance lookup and no `entries[]` change" in written
    # run it: translate keeps the in-package citation as `package_citation` alone and routes the finding (#779),
    # and gap-records forwards it as it is
    translate = _module(PARSE_GAPS, "skf_parse_gaps_split_body_prose")
    gap = {"id": "GAP-001", "title": "Split-body mismatch: search", "severity": "High",
           "category": "split-body-mismatch", "source_citation": {"file": "{skill_package}/references/api.md",
                                                                   "line": 12},
           "export": "search", "remediation": "Edit references/api.md to match the body."}
    body = {"id": "GAP-002", "title": "Split-body mismatch: fetch", "severity": "High",
            "category": "split-body-mismatch", "source_citation": {"file": "SKILL.md", "line": 144},
            "export": "fetch", "remediation": "Edit SKILL.md line 144 to match references/api.md and the "
                                              "declaration at `src/fetch.ts:9`."}
    manifest, _ = translate.translate_gaps({"status": "ok", "gaps": [gap, body]}, [], {}, today="2026-10-03")
    entry, wrong_body = manifest["entries"]
    assert entry["change_category"] == "STRUCTURAL_FIX" and "source_citation" not in entry
    assert entry["package_citation"] == {"file": "references/api.md", "line": 12}
    assert wrong_body["change_category"] == "STRUCTURAL_FIX" and "source_citation" not in wrong_body
    assert wrong_body["package_citation"] == {"file": "SKILL.md", "line": 144}
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    (run_dir / "change-manifest.json").write_bytes(json.dumps(manifest).encode("utf-8"))
    provenance = tmp_path / "provenance-map.json"
    provenance.write_bytes(b'{"entries": []}')
    values = {"run_dir": str(run_dir), "provenance_map_path": str(provenance), "workspace_drift_status": "overridden"}
    code, out = _run_gap_records(_gap_calls()[1], values, capsys)
    assert code == 0 and out["status"] == "written", out
    assert out["forwarded"] == [{"gap_id": "GAP-001", "change_category": "STRUCTURAL_FIX"},
                                {"gap_id": "GAP-002", "change_category": "STRUCTURAL_FIX"}]
    assert json.loads((run_dir / "reextract-records.json").read_bytes())["verification"] == []


def test_merge_edits_the_file_a_split_body_finding_cites():
    """#778, #779: merge edits the file `package_citation` names, the side the pinned source contradicts, so a
    wrong body is repaired too; the body is the side kept only when nothing names a side (#547's rule before).
    #1027: a remediation that asks for citations adds them at the lines it names and changes no form."""
    priority8 = _slice(_read(MERGE), "**Priority 8:", "**Priority 8b")
    split = _slice(priority8, "- **A split-body consistency finding**", "\n")
    assert split.startswith("- **A split-body consistency finding** (rule R2: two files of the skill, the SKILL.md "
                            "body or a `references/*.md` file, document one export differently)")
    for token in ("edit the file the entry's `package_citation` names, the side the pinned source contradicts "
                  "(test-skill coverage-check §5b), so it documents the export as the other file does",
                  "Without a `package_citation`, edit the file the remediation names to change",
                  "when neither names one, edit the `references/*.md` file to match the SKILL.md body",
                  # #841: a pair of references no source settled edits the one test-skill cites, the path that sorts
                  # last, to match the other; several entries for one file and line are one edit
                  "of two `references/*.md` files no source settled, that is the one whose path sorts last, matched "
                  "to the other",
                  "or of two `references/*.md` files the one whose path sorts last to match the other",
                  "Several split-body entries that cite one file and line are one edit of it",
                  # only the contradicting parts, at each file's level of detail: the split stays a split
                  "Change only what the remediation names as contradicting (a parameter, a type, the return type), "
                  "taking it from the other file, and nothing more when it says both forms agree with the source",
                  # #1027: forms of two declarations of one name are both right; test-skill asks for each one's
                  # citation instead of a copy, so merge adds them where it says and overwrites neither form
                  "A remediation that asks for citations instead (each form documents a different declaration of the "
                  "name) names no form to take: add each citation it names at the line it names, in either file, with "
                  "the module or owner it names, and change no form.",
                  "Keep each file's level of detail: the body keeps its brief form",
                  "a `|` the change puts inside a table cell is escaped (`\\|`)",
                  "Read no source",
                  # a wrong body also gets a signature gap: Priority 4 rewrites it, so Priority 8 leaves it
                  "When the manifest also holds a `MODIFIED_EXPORT` for the same export, Priority 4's rewrite settles "
                  "the body: skip this edit of SKILL.md for that export"):
        assert token in split, token
    for gone in ("never change the body", "The body is authoritative", "whichever of the two files",
                 "Copy the other file's text"):
        assert gone not in split, gone
    assert "\u2014" not in split
    assert "Do **not** add, modify, or remove any provenance `entries[]` row" in priority8


def test_merge_moves_citations_by_script(tmp_path, capsys):
    """merge §6b's documented `fix --moves` calls move each moved export's citations once, in SKILL.md and every
    references/*.md, and never the map: the 6 to 7 / 7 to 8 chain lands each citation on its own export's line, and
    a repair moves only the records marked `moved` that the map holds (#1191 determinism-1)."""
    merge = _read(MERGE_WRITE)
    assert yaml.safe_load(_frontmatter(merge))["verifyProvenanceCompletenessHelper"] == VERIFIER_PATH
    assert "never move a citation by hand" in _comment_before(_frontmatter(merge), "verifyProvenanceCompletenessHelper")
    six_b = _slice(merge, "### 6b. Write Merged Files to Disk", "### 7.")
    staged_step = _slice(six_b, "4. **Write and verify the merged SKILL.md in the staged package**", "5. **Publish it.**")
    for token in ("When `counts.exports_moved` or `counts.files_moved` of `{run_dir}/change-manifest.json` is above 0",
                  "each citation of a file that only moved (its `per_file` item has `same_content`), with a line or "
                  "without one, takes the file's new path and keeps its line",
                  'record --run-dir "{run_dir}" --warnings-file "{run_dir}/citation-moves.json"',
                  "re-read each file in its `files_written[]` into context and continue",
                  'HALT with status `halted-for-write-failure` before the version is published (halt procedure: '
                  '`phase: "merge:move-citations"`, `path: "{version_staging}/{skill_name}"`'):
        assert token in staged_step, token
    assert staged_step.index("fix \\\n       --moves") < staged_step.index("manual-verify")
    in_place_step = _slice(six_b, "4. **Move the moved exports' citations**", "**Do NOT write here:**")
    for token in ("when `counts.moved` of `{run_dir}/gap-records.json` is above 0",
                  "every file of the package, since step 2 staged only the files the merge changed",
                  "On `manual_verify.ok` false: HALT with status `halted-for-manual-mismatch`",
                  "whose rollback restores the package and the brief from the snapshot"):
        assert token in in_place_step, token
    staged, in_place = _move_calls()
    assert '--provenance "{provenance_map_path}"' in staged and '--provenance "{provenance_map_path}"' in in_place
    assert '--manual-inventory "{manual_inventory}"' in in_place and "--manual-inventory" not in staged
    # an update gets the package as it was before merge, the version it updates; a repair, whose source is the same, none
    assert '--earlier-dir "{skill_package}"' in staged and "--earlier-dir" not in in_place
    assert "Run it once: after a stop, write the merged files again before you repeat it" in _read(MERGE_WRITE)

    verifier = _module(VERIFIER, "skf_verify_provenance_moves_prose")
    package = tmp_path / "skills" / "app" / "1.0.1.skf-tmp" / "app"
    (package / "references").mkdir(parents=True)
    (package / "SKILL.md").write_bytes(b"# app\n\n`LIMIT` [AST:src/config.py:L6] and `DEFAULT` [AST:src/config.py:L7].\n"
                                       b"`App.run` [SRC:src/app.py:L4], see [SRC:src/app.py].\n")
    (package / "references" / "api.md").write_bytes(b"- `DEFAULT` [SRC:src/config.py:L7-8]\n")
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    entries = [{"export_name": "LIMIT", "source_file": "src/config.py", "source_line": 6},
               {"export_name": "DEFAULT", "source_file": "src/config.py", "source_line": 7}]
    prov = tmp_path / "forge" / "app" / "1.0.0" / "provenance-map.json"
    prov.parent.mkdir(parents=True)
    prov.write_bytes(json.dumps({"entries": entries}).encode("utf-8"))
    (run_dir / "change-manifest.json").write_bytes(json.dumps({"counts": {"exports_moved": 2, "files_moved": 1}, "per_file": [
        {"file_path": "src/core/app.py", "status": "MOVED", "old_path": "src/app.py", "same_content": True,
         "exports_affected": []},
        {"file_path": "src/config.py", "status": "MODIFIED", "exports_affected": [
            {"name": "LIMIT", "change_type": "MOVED_EXPORT", "old_line": 6, "new_line": 7},
            {"name": "DEFAULT", "change_type": "MOVED_EXPORT", "old_line": 7, "new_line": 8}]}]}).encode("utf-8"))
    earlier = tmp_path / "skills" / "app" / "1.0.0" / "app"
    values = {"run_dir": str(run_dir), "provenance_map_path": str(prov),
              "version_staging": str(package.parent), "skill_name": "app", "skill_package": str(earlier)}
    assert verifier.main(_argv(staged, "verifyProvenanceCompletenessHelper", values)) == 0
    out = json.loads((run_dir / "citation-moves.json").read_bytes())
    assert out["warnings"] == [] and out["summary"]["citations_moved"] == 5
    assert (package / "SKILL.md").read_bytes() == (
        b"# app\n\n`LIMIT` [AST:src/config.py:L7] and `DEFAULT` [AST:src/config.py:L8].\n"
        b"`App.run` [SRC:src/core/app.py:L4], see [SRC:src/core/app.py].\n")
    assert (package / "references" / "api.md").read_bytes() == b"- `DEFAULT` [SRC:src/config.py:L8-9]\n"
    assert json.loads(prov.read_bytes()) == {"entries": entries}
    # DEFAULT changed and took the line of LIMIT, which moved: the line merge left as it was is LIMIT's
    earlier.mkdir(parents=True)
    (earlier / "SKILL.md").write_bytes(b"- `LIMIT` [AST:src/config.py:L6]\n- `DEFAULT` [AST:src/config.py:L7]\n")
    (package / "SKILL.md").write_bytes(b"- `LIMIT` [AST:src/config.py:L6]\n- `DEFAULT` anew [AST:src/config.py:L6]\n")
    (run_dir / "change-manifest.json").write_bytes(json.dumps({"counts": {"exports_moved": 1}, "per_file": [
        {"file_path": "src/config.py", "status": "MODIFIED", "exports_affected": [
            {"name": "LIMIT", "change_type": "MOVED_EXPORT", "old_line": 6, "new_line": 9},
            {"name": "DEFAULT", "change_type": "MODIFIED_EXPORT", "old_line": 7, "new_line": 6}]}]}).encode("utf-8"))
    assert verifier.main(_argv(staged, "verifyProvenanceCompletenessHelper", values)) == 1
    assert (package / "SKILL.md").read_bytes() == (
        b"- `LIMIT` [AST:src/config.py:L9]\n- `DEFAULT` anew [AST:src/config.py:L6]\n")
    # the repair: gap-records' output, the records marked `moved` that the map holds, checked against the inventory
    (package / "SKILL.md").write_bytes(b"# app\n\n[AST:src/config.py:L6] [AST:src/config.py:L7]\n")
    (run_dir / "reextract-records.json").write_bytes(json.dumps({"mode": "gap-driven", "files": [], "verification": [
        {"export_name": "LIMIT", "gap_category": "MOVED_EXPORT", "verification": "moved", "in_map": True,
         "provenance_citation": "src/config.py:6", "new_location": "src/config.py:9"},
        {"export_name": "DEFAULT", "gap_category": "MODIFIED_EXPORT", "verification": "verified", "in_map": True,
         "provenance_citation": "src/config.py:7", "new_location": None}]}).encode("utf-8"))
    proc = subprocess.run([sys.executable, str(HASH_CONTENT), "manual-inventory", str(package / "SKILL.md")],
                          capture_output=True)
    assert proc.returncode == 0, proc.stderr
    (run_dir / "manual-inventory.json").write_bytes(proc.stdout)
    values.update(skill_package=str(package), manual_inventory=str(run_dir / "manual-inventory.json"))
    assert verifier.main(_argv(in_place, "verifyProvenanceCompletenessHelper", values)) == 0
    out = json.loads((run_dir / "citation-moves.json").read_bytes())
    assert out["manual_verify"]["ok"] is True
    assert (package / "SKILL.md").read_bytes() == b"# app\n\n[AST:src/config.py:L9] [AST:src/config.py:L7]\n"


@pytest.mark.skipif(AST_GREP_PIN.binary() is None, reason=AST_GREP_PIN.skip_reason())
@pytest.mark.parametrize("snapshot", [False, True], ids=["as-the-step-calls-it", "with-the-snapshot-too"])
def test_a_repair_moves_no_citation_that_was_right(tmp_path, snapshot):
    """The map lacks `load` and holds `other` at its line 9, so Test Skill reports both, each with an ordinary gap. The
    row of `load` was right before the repair, so merge leaves it as it is, and it names `other` too: it stays, with a
    warning. Each script of the repair runs as its step calls it; only the gaps file and the merge are made by hand."""
    def run(script, *args, codes=(0, 1)):
        proc = subprocess.run([sys.executable, str(SRC / "bmod-skf" / "scripts" / script), *map(str, args)],
                              capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL)
        assert proc.returncode in codes, (script, args[0], proc.returncode, proc.stdout[-800:], proc.stderr[-800:])
        return json.loads(proc.stdout) if proc.stdout.strip() else None

    def write(path, text):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes((text if isinstance(text, str) else json.dumps(text)).encode("utf-8"))
        return path

    package, run_dir = tmp_path / "skills" / "lib" / "1.0.0" / "lib", tmp_path / "run"
    forge = tmp_path / "forge" / "lib" / "1.0.0"
    write(tmp_path / "src" / "io.py", '"""io"""\nimport os\n\n\nA = 1\nB = 2\n\n\ndef load(path: str) -> str:\n'
          "    return other(path)\n\n\ndef other(text: str) -> str:\n    return text\n")
    text = ("# lib\n\n- `load(path)` reads a file and pads it through `other`. [SRC:src/io.py:L9]\n"
            "- `other(text)` pads. [SRC:src/io.py:L9]\n")
    write(package / "SKILL.md", text)
    metadata = write(package / "metadata.json", {"name": "lib", "version": "1.0.0", "skill_type": "single",
                                                 "exports": ["load", "other"]})
    held = write(forge / "provenance-map.json", {
        "provenance_version": "2.0", "signature_format": 2, "skill_name": "lib", "skill_type": "single", "entries": [
            {"export_name": "other", "export_type": "function", "params": ["text: str"], "return_type": "str",
             "source_file": "src/io.py", "source_line": 9, "confidence": "T1-low", "extraction_method": "source-read",
             "ast_node_type": None}]})
    checked = ("--metadata", metadata, "--source-root", tmp_path, "--skill-dir", package)
    found = run(VERIFIER.name, "verify", *checked, "--provenance", held)
    assert found["missing"] == ["load"] and [(s["export_name"], s["definition_lines"]) for s in found["stale"]] == [
        ("other", [13])]

    def gap(number, category, severity, name):
        match = run(PARSE_GAPS.name, "match", "--provenance-map", held, "--name", name, "--citation", "src/io.py:9",
                    codes=(0, 1, 2))
        return {"id": f"GAP-00{number}", "title": name, "severity": severity, "category": category, "category_group": None,
                "source": "src/io.py:9", "source_citation": {"file": "src/io.py", "line": 9}, "export": name,
                "issue": name, "remediation": "Fix src/io.py", "remediation_paths": ["src/io.py"],
                "resolved_paths": ["src/io.py"], "rejected_paths": [], "map_match": match.get("map_match", match)}

    gaps = write(run_dir / "gaps.json", {
        "status": "ok", "read_from": "ledger", "report_path": None, "ledger_path": None, "source_root": str(tmp_path),
        "gap_count": 2, "counts": {}, "resolved_files": ["src/io.py"], "warnings": [],
        "gaps": [gap(1, "provenance-completeness", "High", "load"), gap(2, "provenance-line", "Low", "other")]})
    manifest = run_dir / "change-manifest.json"
    run(PARSE_GAPS.name, "translate", "--gaps", gaps, "--provenance-map", held, "-o", manifest, codes=(0, 1, 2))
    judged = write(run_dir / "judgments.json", {"GAP-001": {"reachability": "public", "docstring": None}})
    run(EXTRACT_PUBLIC_API.name, "--mode", "full", "--source-root", tmp_path, "--language=python", "--head-cap", "0",
        "-o", run_dir / "extraction.json")
    run(BUILD_MANIFEST.name, "records", "--extraction", run_dir / "extraction.json", "-o", run_dir / "read.json")
    records = run_dir / "reextract-records.json"
    run(BUILD_MANIFEST.name, "gap-records", "--manifest", manifest, "--provenance-map", held, "--source-root", tmp_path,
        "--drift-status", "ok", "--judgments", judged, "--remediation-records", run_dir / "read.json", "-o", records)
    assert [(r["export_name"], r["verification"], r["in_map"], r["provenance_citation"], r["new_location"])
            for r in json.loads(records.read_bytes())["verification"]] == [
        ("load", "verified", False, "src/io.py:9", None), ("other", "moved", True, "src/io.py:9", "src/io.py:13")]
    run(RUN_STATE.name, "begin", "--run-dir", run_dir, "--mode", "in-place", "--package", package, "--forge-version", forge)
    inventory = write(run_dir / "inventory.json", run(HASH_CONTENT.name, "manual-inventory", package / "SKILL.md"))

    call = _argv(_move_calls()[1], "verifyProvenanceCompletenessHelper", {
        "run_dir": str(run_dir), "provenance_map_path": str(held), "skill_package": str(package),
        "manual_inventory": str(inventory)})
    run(VERIFIER.name, *call, *(("--earlier-dir", run_dir / "snapshot" / "package") if snapshot else ()), codes=(1,))
    moved = json.loads((run_dir / "citation-moves.json").read_bytes())
    lines = (package / "SKILL.md").read_bytes().decode("utf-8").splitlines()
    assert lines[2] == text.splitlines()[2]
    assert "provenance: citation [SRC:src/io.py:L9] at SKILL.md:3 not moved (shared-line): load, other" in moved["warnings"]
    # with the snapshot the row of `other`, which names it alone, would move: the step gives none, so both wait for a look
    assert lines[3].endswith("[SRC:src/io.py:L13]" if snapshot else "[SRC:src/io.py:L9]")
    assert len(moved["warnings"]) == (1 if snapshot else 2)
    run(BUILD_MANIFEST.name, "apply", "--update-type", "gap-driven", "--provenance-map", held, "--reextract-records", records,
        "--skill-name", "lib", "--generation-date", "2027-01-02T00:00:00Z", "--confidence-tier", "Forge",
        "--manual-sections-preserved", "0", "--source-root", tmp_path, "--metadata-in", metadata, "--lists-out",
        run_dir / "lists.json", "-o", run_dir / "map.json")
    assert sorted((e["export_name"], e["source_line"]) for e in json.loads((run_dir / "map.json").read_bytes())["entries"]) == [
        ("load", 9), ("other", 13)]
    assert run(VERIFIER.name, "verify", *checked, "--provenance", run_dir / "map.json")["missing"] == []


def test_an_export_the_source_renamed_is_written_anew_under_its_new_name():
    """Priority 3 takes both names from the manifest's item, so the old one leaves the text; the content comes from the
    record, never from the old text, as a pair by signature may be two exports. Only an interactive run asks about a
    [MANUAL] block that names the old one: a headless run, which finished before merge knew the names, keeps and warns."""
    merge = _read(MERGE)
    three = _slice(merge, "**Priority 3", "**Priority 4")
    told, check, flag, module_path = [line for line in three.splitlines() if line.startswith("- ")]
    for token in ("**A `RENAMED_EXPORT` with a `rule`** is an export the source renamed, from `old_name` to `name`",
                  "Replace old identifier with new identifier in generated content, but only where the text means this "
                  "export: its own section and rows, and code or prose about the one from `old_file` (the item's file "
                  "when it has none)",
                  "Never replace it in a citation's path, inside a longer word, or in text about another entry the map "
                  "holds under `old_name`",
                  "In code a dotted `old_name` stands as its last part (`Box.open` in `box.open()`), so replace that "
                  "part alone, by the last part of `name`; with an `old_file`, correct the module an import names too",
                  "Write the export's own content as Priority 4 does, from its record under the new name, never from "
                  "the old text",
                  "merge-write.md §6b moves its other citations by script"):
        assert token in told, token
    assert check == ("- Check if [MANUAL] blocks reference old identifier name (a dotted one by its last part) and "
                     "mean this export, by the same bound")
    assert flag.startswith("- If referenced: flag as STALE_REFERENCE conflict. In `{headless_mode}` flag none: leave "
                           "the block as it is and add `manual-names-renamed-export: [MANUAL:{block}] names {old_name}, "
                           "which is now {name}` to `warnings[]`")
    assert module_path.startswith("- **A `RENAMED_EXPORT` with no `rule`**")
    five = _slice(merge, "**Priority 5", "**Priority 6")
    assert ("An export of an ADDED or MOVED file that a `RENAMED_EXPORT` names is no new one: Priority 3 wrote it"
            ) in five
    # a headless run raises no STALE_REFERENCE, so no text says that one stops it, and the schema lists the warning
    schema = json.loads((SRC / "bmod-skf/scripts/schemas/skf-update-result-envelope.v1.json").read_bytes())
    assert "manual-names-renamed-export: entries (merge.md §3 Priority 3: " in json.dumps(schema, ensure_ascii=False)
    for text in (merge.replace(three, ""), _read(REFS / "invocation-contract.md"), json.dumps(schema)):
        assert "STALE_REFERENCE" not in text


def test_an_export_named_with_its_module_path_is_renamed_not_deleted(tmp_path, capsys):
    """Category C pairs `ops.text.Splitter` with the `Splitter` its file exports, merge keeps the module path where
    it is right and renews only an export that changed, and §6b's documented call moves the citations, with
    `counts.exports_moved` and `counts.files_moved` at 0, and leaves a [MANUAL] block as it was."""
    category_c = _slice(_read(DETECT), "**Category C: rename detection.**", "**CCC check")
    for token in ("First, at every tier, an entry the map names with its module path (`ops.text.Splitter`) pairs with "
                  "the plain name its own file exports today",
                  "a pair's lines and `rule`, or `modified`, stay here"):
        assert token in category_c, token
    three = _slice(_read(MERGE), "**Priority 3", "**Priority 4")
    for token in ("- **A `RENAMED_EXPORT` with no `rule`** is an export the map named with its module path",
                  "Replace the old name only where generated content names the export by it",
                  "never in code or inside a longer path (`pkg.ops.text.Splitter`)",
                  "It raises no STALE_REFERENCE: a [MANUAL] block that names the old path is right, and stays as it is",
                  "With `modified: true` the export changed as well: process it as Priority 4 does, under its new name",
                  "merge-write.md §6b moves its citations by script"):
        assert token in three, token
    assert "is above 0, or the manifest holds a `RENAMED_EXPORT`, move the citations" in _read(MERGE_WRITE)

    verifier = _module(VERIFIER, "skf_verify_provenance_renamed_prose")
    package = tmp_path / "skills" / "app" / "1.0.1.skf-tmp" / "app"
    package.mkdir(parents=True)
    block = b"<!-- [MANUAL:mine] -->\n`ops.text.Splitter` [AST:pkg/ops/text.py:L10].\n<!-- [/MANUAL:mine] -->\n"
    (package / "SKILL.md").write_bytes(b"`Splitter` [AST:pkg/ops/text.py:L10], my words.\n\n" + block)
    before = subprocess.run([sys.executable, str(HASH_CONTENT), "manual-inventory", str(package / "SKILL.md")],
                            capture_output=True)
    assert before.returncode == 0, before.stderr
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    (run_dir / "manual-inventory.json").write_bytes(before.stdout)
    (run_dir / "change-manifest.json").write_bytes(json.dumps({
        "counts": {"exports_moved": 0, "files_moved": 0, "exports_renamed": 1}, "per_file": [
            {"file_path": "pkg/ops/text.py", "status": "MODIFIED", "exports_affected": [
                {"name": "Splitter", "old_name": "ops.text.Splitter", "change_type": "RENAMED_EXPORT", "old_line": 10,
                 "new_line": 12, "modified": False}]}]}).encode("utf-8"))
    prov = tmp_path / "provenance-map.json"
    prov.write_bytes(json.dumps({"entries": [{"export_name": "ops.text.Splitter", "source_file": "pkg/ops/text.py",
                                              "source_line": 10}]}).encode("utf-8"))
    staged, _in_place = _move_calls()
    values = {"run_dir": str(run_dir), "provenance_map_path": str(prov), "version_staging": str(package.parent),
              "skill_name": "app", "skill_package": str(tmp_path / "skills" / "app" / "1.0.0" / "app")}
    # exit 1 with JSON, which §6b goes on from: a person's citation is left to the person, with a warning
    assert verifier.main(_argv(staged, "verifyProvenanceCompletenessHelper", values)) == 1
    moves = json.loads((run_dir / "citation-moves.json").read_text(encoding="utf-8"))
    assert [item["why"] for item in moves["left_as_warn"]] == ["inside-manual-block"]
    assert (package / "SKILL.md").read_bytes() == b"`Splitter` [AST:pkg/ops/text.py:L12], my words.\n\n" + block
    after = subprocess.run([sys.executable, str(HASH_CONTENT), "manual-verify", str(package / "SKILL.md"), "--inventory",
                            str(run_dir / "manual-inventory.json")], capture_output=True)
    assert after.returncode == 0 and json.loads(after.stdout)["ok"] is True, after.stdout


def test_gap_driven_answers_reachability_from_one_runner_run():
    """gap-spot-check.md §4 runs the whole-scope runner once and hands it to both gap-records calls, whose diff answers
    the reachability gate; the gate asks only where the diff cannot decide, and walks no barrel; write §3b reuses
    the run unless a rescope amended its scope (#1191 determinism-6)."""
    text = _read(GAP_CHECK)
    four = _slice(text, "### 4. Spot-Check Each Gap's Export", "### 4a.")
    once = _slice(four, "**The public API, once.**", "1. **Spot-check and route.**")
    for token in ("At Forge tier and above, for a skill with a source tree (not docs-only), when "
                  "`{workspace_drift_status}` is not `overridden`",
                  "On exit 1 (`incomplete`) run it once more",
                  'pass `--extraction "{run_dir}/public-api.json"` to both `gap-records` calls below',
                  "After exit 2 or 3, no JSON or a missing helper, pass no `--extraction`"):
        assert token in once, token
    call = _fence(once, "uv run {extractPublicApiHelper} --mode full")
    write_two = _read(WRITE_META)
    write_call = re.search(r"`(uv run \{extractPublicApiHelper\} --mode full [^`]*)`", write_two).group(1)
    assert call.replace("\\\n", " ").split() == write_call.split()  # write §3b's call, as written
    for gap_call in _gap_calls():
        assert '[--extraction "{run_dir}/public-api.json"]' in gap_call
    gate = _slice(text, "     - **Public-reachability gate (`NEW_EXPORT` only):**", "\n")
    for token in ("that `--extraction` did not answer",
                  "the call asks only where that diff cannot decide: no `--extraction` (Quick tier, a runner exit 2 "
                  "or 3), an incomplete run or one with errors, an entry point item the runner could not trace "
                  "that hides which names a module passes on (`entry_points.unresolved`, a star or a module, not "
                  "one that names one name), a name it lists in `extraction_gaps`, or a file outside its "
                  "`files_in_scope_list` or in a language no recipe reads"):
        assert token in gate, token
    for gone in ("resolve the symbol's module path", "re-exported from the package entry-point barrel",
                 "every ancestor module on the path from that barrel is public"):
        assert gone not in gate, gone
    reuse = _slice(write_two, "In gap-driven mode, gap-spot-check.md §4 already ran it", "instead of running it again")
    for token in ("when it wrote `{run_dir}/public-api.json` with `status` `ok`",
                  "`counts.rescoped` of `{run_dir}/gap-records.json` is 0"):
        assert token in reuse, token


def test_merge_keeps_the_reference_files_in_step_with_the_body():
    """In a split-body skill an export's text also lives in references/*.md: Priorities 1 to 5 change it in every
    file that documents the export, Priority 1 deletes a reference file it leaves empty with its pointer, Priority 5
    corrects a statement that calls a new export not covered, a [MANUAL] block in a reference file stays as it is
    (nothing verifies one there yet), and both modes of §6b write each reference file the merge changed or added,
    whatever the priority, and delete each one it removed (#800)."""
    merge = _read(MERGE)
    goal = _slice(merge, "## STEP GOAL:", "## Rules")
    assert "Merge freshly extracted export data into the existing SKILL.md and its references/*.md" in goal
    three = _slice(merge, "### 3. Apply Merge by Priority Order", "**Priority 1")
    rule = _slice(three, "**A split-body skill**", "\n")
    for token in ("Priorities 1 to 5 apply their change to every file that documents the export, SKILL.md and each "
                  "`references/*.md` alike.",
                  "Priority 1 removes the export's content from each file, and deletes a reference file it leaves "
                  "documenting nothing and holding no `[MANUAL]` block, with SKILL.md's `> See` pointer to that file",
                  "merge-write.md §6b moves its citations (`[AST:]` and `[SRC:]` alike) in each by script (Priority "
                  "2), never by hand",
                  "Priority 3 renames it in each", "Priority 4 replaces its content in each",
                  "Priority 5 adds a new export where the skill documents that kind of export",
                  "corrects any statement, in SKILL.md or a `references/*.md` file, that calls the new export not "
                  "covered",
                  "[MANUAL] blocks are inventoried and verified in SKILL.md only: nothing re-checks one in a "
                  "`references/*.md` file yet, so the merge leaves such a block untouched",
                  "merge-write.md §6b writes each `references/*.md` file this changes or adds, and deletes each one "
                  "it removes."):
        assert token in rule, token
    six_b = _slice(_read(MERGE_WRITE), "### 6b. Write Merged Files to Disk", "### 7.")
    staged = _slice(six_b, "4. **Write and verify the merged SKILL.md in the staged package**", "\n")
    assert ("each `references/*.md` the merge changed or added, at any priority, into "
            "`{version_staging}/{skill_name}/references/`, and delete from there each one the merge removed") in staged
    in_place = _slice(six_b, "**Write the merged files in place**", "**Do NOT write here:**")
    for token in ("each `references/*.md` the merge changed or added, at any priority, to `{run_dir}/references/`",
                  "list each one it removed, one `references/<name>.md` path a line, in "
                  "`{run_dir}/references-removed.txt`",
                  "and each file in `{run_dir}/references/`, every `references/*.md` the merge changed or added at "
                  "any priority, into `{skill_package}/references/`, and delete from the package each path "
                  "`{run_dir}/references-removed.txt` lists"):
        assert token in in_place, token
    assert "(merge Priority 8)" not in merge


def test_the_result_line_names_the_references_the_run_wrote():
    """report §5b lists `references` in `files_written` when the run wrote, added or removed a references/*.md file
    (merge, verify-publish.md §6's provenance fixes, §7's body split), read from the files on disk and from this
    run's own evidence-report section, and the payload names exactly the schema's values (#799)."""
    five_b = _slice(_read(REPORT), "### 5b. Result Contract", "### 6.")
    payload = _heredoc(_fence(five_b, 'cat > "{run_dir}/result-context.json"'))
    names = re.search(r'"files_written": \[<each artifact write\.md wrote and verified: ([^>]*)>\]', payload).group(1)
    assert "references (when this run wrote, added or removed a references/*.md file, as the files on disk show)" in names
    enum = json.loads(_read(SCHEMA))["properties"]["skf_update"]["properties"]["files_written"]
    assert re.sub(r" \([^)]*\)", "", names).split(", ") == enum["items"]["enum"]
    for token in ("'references' stands for one or more references/*.md files of the skill package written, added or "
                  "removed", "verify-publish.md §6's provenance fixes", "verify-publish.md §7's body split"):
        assert token in enum["description"], token
    rule = _slice(five_b, "- `files_written[]`:", "\n")
    for token in ("`references` stands for every `references/*.md` file of the package this run wrote, added or "
                  "removed, one value however many",
                  "Read it from the files on disk, never from memory",
                  "a `references/` path in the `files_written[]` verify-publish.md §6's provenance `fix` printed",
                  "a file the `Body split` row lists in this run's `## Update Operation` section of "
                  "`{forge_version}/evidence-report.md`, the one write.md §4 appended, never an earlier update's",
                  "(`{skill_group}/{baseline_version}/{skill_name}/references/`) do not hold alike",
                  "a file in `{run_dir}/references/`, where merge-write.md §6b staged each one it wrote",
                  "a path `{run_dir}/references-removed.txt` lists",
                  # a repair's citation move writes in place, every file of the package (#1191 determinism-1)
                  "or a `references/` path in the `files_written[]` of `{run_dir}/citation-moves.json`, where "
                  "merge-write.md §6b moved citations in place"):
        assert token in rule, token


# --------------------------------------------------------------------------
# Write bookkeeping and reference-app stats
# --------------------------------------------------------------------------


def test_update_bookkeeping_has_one_home():
    """last_update and update_type live in one block at the top of provenance-map.json, one value per mode (#548)."""
    two = _slice(_read(WRITE), "### 2. Prepare the Write Inputs", "### 3.")
    assert "`generation_date` / `last_update` below" not in two
    assert "of the fields that mark an update" not in two
    generation = _slice(two, "- Bind `{generation_date}` ← the current UTC time", "\n")
    assert "§3's update operation block records `last_update` and `update_type` in provenance-map.json" in generation
    # a copy an older SKF version left in metadata.json goes, or it keeps an earlier update's date: the `metadata`
    # call removes it (v4.0.0 quality gate run 1, skf-update-skill determinism-1)
    assert "the `metadata` call removes either key an older SKF version left in metadata.json" in generation
    kept, _ = _module(BUILD_MANIFEST, "skf_build_change_manifest_bookkeeping_prose").update_metadata(
        {"last_update": "2026-01-01", "update_type": "incremental", "exports": []},
        {"exports": [], "scripts": [], "assets": []},
        {"stats": {"scripts_count": 0, "assets_count": 0}, "confidence_distribution": {}},
        version="1.0.1", generation_date="2026-10-01T10:00:00Z")
    assert "last_update" not in kept and "update_type" not in kept
    # the time to the second, read from the clock (#583): step 1 §4b never offers an applied report again, even on
    # the day of the test
    assert "read from the clock with `date -u +%Y-%m-%dT%H:%M:%SZ`, never typed" in generation
    # the block itself is apply's: its docstring and UPDATE_BLOCK_KEYS hold it, and §3 names it once, with the one
    # update_type per mode the report names (step 5b leanness-1)
    manifest = _module(BUILD_MANIFEST, "skf_build_change_manifest_block_prose")
    assert manifest.UPDATE_BLOCK_KEYS[:2] == ("last_update", "update_type")
    flags = _slice(_write_3(), "`{update_type}` follows the run's mode", "\n")
    assert "`apply` sets the map's update operation block" in flags
    values = dict(re.findall(r"`([a-z-]+)` for `([a-z-]+)`", flags))
    assert values == {"incremental": "normal", "gap-driven": "gap-driven", "full": "degraded"}
    assert sorted(values) == sorted(manifest.UPDATE_TYPES)
    modes = re.findall(r"`([a-z-]+)`", _slice(_read(REPORT), "**`{update_mode}`** is one of", "\n"))
    assert sorted(values.values()) == sorted(modes) == ["degraded", "gap-driven", "normal"]
    assert _read(WRITE).count("`incremental` for `normal`") == 1


def test_reference_app_stats_use_the_reference_app_shape():
    """write §3b passes the shape metadata.json records and the Pattern Surface row count, as compile.md §4 does.

    #550: without them the update counted citations as documented exports and dropped the pattern-surface count.
    """
    two = _read(WRITE_META)
    shape = _slice(two, "  **Shape:**", "\n")
    for token in ("read `scope_type` from `{skill_package}/metadata.json` before this section rewrites it",
                  "When it is `reference-app`, pass `--shape reference-app` and `--skill-md \"{skill_package}/SKILL.md\"`, "
                  "which counts `pattern_surfaces_documented`",
                  "pass no `--shape` (the helper's default, the library shape)",
                  # #1250: a docs-only skill's public API is its doc items, which the helper counts
                  "for a docs-only skill (`source_type: \"docs-only\"` in the brief or metadata.json, as step 3 §1 "
                  "checks), pass `--shape docs-only`"):
        assert token in shape, token
    # init.md's Stack Skill Guard is the one gate for stacks: write does not narrate a route no stack takes (#600)
    assert "Stack Skill Guard" not in shape
    assert ("No flag (`--detect-only`, `--dry-run`, `--from-test-report`, `--allow-workspace-drift`) bypasses this "
            "guard.") in _slice(_read(INIT), "### Stack Skill Guard", "### 3.")
    payload = _slice(two, "  - `pattern_surfaces_documented` (reference app only):", "\n")
    # the helper counts the rows; the payload holds no typed count (#1191 determinism-7)
    for token in ("none in the payload, and never typed",
                  "has the helper count the data rows of the merged SKILL.md's `## Pattern Surface` tables"):
        assert token in payload, token
    halt = _slice(two, "On its exit 2 (SKILL.md has no `Pattern Surface` heading", "\n")
    assert ('HALT with status `halted-for-write-failure` (halt procedure: `phase: "write:stats"`, '
            '`path: "{skill_package}/SKILL.md"`, its stderr as `reason`)') in halt
    stats = _slice(two, "- **Compute the `stats` block", "\n")
    assert "sets `exports_documented` = the entry count for the library shape" in stats
    assert "\u2014" not in stats
    compile_ = _read(SRC / "skf-create-skill" / "references" / "compile.md")
    assert "pass `--shape reference-app`" in compile_ and "`pattern_surfaces_documented`" in compile_
    shape_ = _slice(compile_, "- **Shape:**", "\n")
    assert '`--skill-md "<staging-skill-dir>/SKILL.md"` (the SKILL.md §2a wrote), with no ' \
           "`pattern_surfaces_documented` in the payload" in shape_
    assert "(the Pattern Surface row count) in the payload" not in shape_
    assert "pass `--shape docs-only` with neither count in the payload" in shape_


def _stats_main(block: str, forge_version: Path, monkeypatch, capsys) -> tuple[int, dict]:
    """Run one of write §3b's fenced helper calls, as written, through the helper's own main(). `{skill_package}`
    is `forge_version` too: a reference app's SKILL.md lies there."""
    payload = re.search(r"echo '(.*)' \\", block).group(1)
    for placeholder, value in (("{N}", "4"), ("{M}", "1")):
        payload = payload.replace(placeholder, value)
    (forge_version / "metadata-lists.json").write_bytes(b'{"exports": [], "scripts": [], "assets": []}')
    # split the template, then fill it in: POSIX shlex.split would drop the backslashes of a Windows path
    argv = [arg.replace("{forge_version}", str(forge_version)).replace("{run_dir}", str(forge_version))
            .replace("{skill_package}", str(forge_version))
            for arg in shlex.split(block.split("uv run {renderMetadataStatsHelper}", 1)[1])]
    spec = importlib.util.spec_from_file_location("skf_render_metadata_stats_calls", STATS_HELPER)
    stats = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(stats)
    monkeypatch.setattr(sys, "stdin", io.StringIO(payload))
    code = stats.main(argv)
    # it writes to the -o file the metadata call reads, nothing on stdout
    assert capsys.readouterr().out == ""
    return code, json.loads((forge_version / "stats.json").read_text(encoding="utf-8"))


def test_the_documented_stats_calls_run(tmp_path, monkeypatch, capsys):
    """Both write §3b calls run as written; the reference-app one keeps the pattern-surface count (#550)."""
    entries = [{"export_name": f"surface{i}", "source_file": "src/app.py", "source_line": i + 1,
                "confidence": "T1-low", "extraction_method": "source-read", "ast_node_type": None,
                "signature_source": "T1-low"} for i in range(3)]
    # a backslash, as in every Windows path, reaches the helper intact (a separator there, a name character here)
    forge_version = tmp_path / "Users\\runner"
    forge_version.mkdir(parents=True)
    (forge_version / "provenance-map.json").write_text(json.dumps({"entries": entries}), encoding="utf-8")
    # the reference app's SKILL.md: a header, a separator and two data rows under its Pattern Surface heading
    (forge_version / "SKILL.md").write_bytes(
        b"# app\n\n## Pattern Surface\n\n| Surface | File |\n|---|---|\n| search | src/app.py |\n| fetch | src/app.py |\n"
        b"\n## Other\n\n| a |\n|---|\n| b |\n")
    two = _read(WRITE_META)
    library = _fence(two, STATS_LIBRARY)
    app = _fence(two, "--shape reference-app --skill-md")
    assert library != app and "--shape" not in library and '--skill-md "{skill_package}/SKILL.md"' in app
    assert "pattern_surfaces_documented" not in app  # the helper counts it, never the payload (#1191)
    code, out = _stats_main(library, forge_version, monkeypatch, capsys)
    assert code == 0 and out["coherence"]["ok"] is True
    assert out["stats"]["exports_documented"] == 3 and "pattern_surfaces_documented" not in out["stats"]
    code, out = _stats_main(app, forge_version, monkeypatch, capsys)
    assert code == 0 and out["coherence"]["ok"] is True
    assert out["stats"]["exports_documented"] == out["stats"]["pattern_surfaces_documented"] == 2
    assert sum(out["confidence_distribution"].values()) == 3  # per citation, not per pattern surface
    assert "effective_denominator" not in out["stats"]
    # #1250: a docs-only skill's call gives no count; the helper counts each entry, one per doc item, as public API
    docs = _fence(two, "--shape docs-only -o")
    assert docs not in (library, app) and "exports_public_api" not in docs and "exports_internal" not in docs
    code, out = _stats_main(docs, forge_version, monkeypatch, capsys)
    assert code == 0 and out["coherence"]["ok"] is True
    assert (out["stats"]["exports_public_api"], out["stats"]["exports_internal"]) == (3, 0)
    assert out["stats"]["public_api_coverage"] == out["stats"]["total_coverage"] == 1.0


def test_write_passes_the_effective_denominator_create_skill_decides():
    """#741: write §3b passes `effective_denominator` from the run that gave its counts, so an update keeps the
    count Create Skill stored, following the source and the brief, and drops it where the decision fails.
    v4.0.0 quality gate run 1 (update-skill determinism-2): the bullet restated compile.md §4's conditions
    (#736's tier A sentence, #743's arm (b) excludes, #744's incomplete run, #745's names read by eye, the arms
    judged from the source); skf-extract-public-api.py now decides `store` with the count, for the runner and
    for names counted by hand, and test-skf-extract-public-api.py pins each fix."""
    two = _read(WRITE_META)
    bullet = _slice(two, "  - `effective_denominator`: the `counts.effective_denominator` of the JSON", "\n")
    # v4.0.0 quality gate run 1 review: the JSON whose counts the bullet above passed, the runner's or the hand-count
    # call's, never one of each
    for token in ("of the JSON whose two counts you passed above,",
                  "when its `counts.effective_denominator_decision.store` is true and the skill brief's "
                  "`scope.notes` documents the stratification",
                  "`skf-extract-public-api.py` decides `store` as it does for create-skill, so the count follows the "
                  "source and the brief this update read",
                  "Under the drift override, and for a docs-only skill, pass the value `stats.effective_denominator` "
                  "records once the queued `metadata_patches[]` are applied, when it records one",
                  "Otherwise leave it out, and `metadata.json` keeps no `stats.effective_denominator`: remove one an "
                  "earlier run recorded"):
        assert token in bullet, token
    # gone: the restated conditions, now the script's
    for gone in ("only when one of its `arms` is true", "Under arm (b)", "judge each arm from the source",
                 "Add to it, each name once", "When the runner is still `incomplete` after its second run",
                 "count it yourself", "A `tier_a_include` count, the runner's or yours", "compile.md"):
        assert gone not in bullet, gone
    # a payload bullet, after the two counts it is judged beside and before the inventories
    exports_at = two.index("  - `exports_public_api` and `exports_internal`, unless the drift override below applies")
    assert two.index("  **Payload (passed") < exports_at < two.index(bullet) < two.index(
        "  - the scripts and assets are not in the payload")
    assert "\u2014" not in bullet and "\u2013" not in bullet
    # the decision both stages read is the one compile.md §4 reads
    compile_ = _slice(_read(SRC / "skf-create-skill" / "references" / "compile.md"),
                      "### 4. Build metadata.json Content", "### 5.")
    assert "`counts.effective_denominator_decision.store` is true" in compile_


def test_the_documented_library_call_keeps_the_effective_denominator_it_is_passed(tmp_path, monkeypatch, capsys):
    """#741: the key the payload bullet adds reaches `stats` through write §3b's library call as written, and the
    reference-app call never emits it, so the bullet's count is what metadata.json stores."""
    entries = [{"export_name": f"name{i}", "source_file": "src/m.py", "source_line": i + 1, "confidence": "T1",
                "extraction_method": "ast-grep", "ast_node_type": "function_definition", "signature_source": "T1"}
               for i in range(3)]
    forge_version = tmp_path / "fv"
    forge_version.mkdir()
    (forge_version / "provenance-map.json").write_text(json.dumps({"entries": entries}), encoding="utf-8")
    (forge_version / "SKILL.md").write_bytes(b"## Pattern Surface\n\n| a |\n|---|\n| b |\n")
    two = _read(WRITE_META)
    library = _fence(two, STATS_LIBRARY)
    app = _fence(two, "--shape reference-app --skill-md")
    key = '"exports_internal": {M}'
    assert key in library and key in app
    code, out = _stats_main(library.replace(key, key + ', "effective_denominator": 7'), forge_version,
                            monkeypatch, capsys)
    assert code == 0 and out["stats"]["effective_denominator"] == 7
    code, out = _stats_main(library, forge_version, monkeypatch, capsys)
    assert code == 0 and "effective_denominator" not in out["stats"]  # left out: nothing to keep
    code, out = _stats_main(app.replace(key, key + ', "effective_denominator": 7'), forge_version,
                            monkeypatch, capsys)
    assert code == 0 and "effective_denominator" not in out["stats"]


# --------------------------------------------------------------------------
# Docs and knowledge
# --------------------------------------------------------------------------


def test_docs_and_knowledge():
    workflows = _slice(_read(REPO_ROOT / "docs" / "workflows.md"), "### Update Skill (US)", "**Agent:**")
    assert "Fetch the source at the skill's ref" in workflows and "--target-ref" in workflows
    verifying = _slice(_read(REPO_ROOT / "docs" / "verifying-a-skill.md"), "### Workflow-time enforcement", "---")
    halt = _slice(verifying, "- **Test Skill (`@Ferris TS`)**", "\n")
    assert "**Update Skill with `--from-test-report`**" in halt
    assert "Test Skill with `workspace-drift`, Update Skill with `halted-for-workspace-drift`" in halt
    assert "records that commit" in verifying
    trouble = _slice(_read(REPO_ROOT / "docs" / "troubleshooting.md"),
                     "### Update Skill stops with `blocked` before detecting changes", "\n### ")
    for token in ("init:source-tree", "ref-not-found", "--target-ref", "source-not-fetched",
                  "workspace-clone-not-updated"):
        assert token in trouble, token
    assert "git -C" not in trouble and "workspace" not in trouble.replace("workspace-", "")
    assert "--target-ref <tag>" in _read(REPO_ROOT / "docs" / "concepts.md")
    assert "update-skill runs it before it moves the clone" in _read(SRC / "bmod-skf" / "scripts" / "knowledge" / "ccc-bridge.md")
    example4 = _slice(_read(SRC / "bmod-skf" / "scripts" / "knowledge" / "provenance-tracking.md"),
                      "### Example 4: Provenance Preservation During Updates", "### File-Level Provenance")
    assert "Record the commit the update read" in example4
    assert ("`source_commit` names the commit the citations were read from. For a skill built from a local folder, an "
            "update that finds no change moves it to the folder's current commit when git shows that every file the map "
            "names is the same at both commits") in example4
    tier = _read(SRC / "bmod-skf" / "scripts" / "shared" / "references" / "tier-degradation-rules.md")
    assert "never from the workspace clone as it stands" in tier
    assert "`init:source-tree`" in _slice(tier, "- **update-skill:**", "\n")
    audit = _read(SRC / "skf-audit-skill" / "references" / "report.md")
    assert "`--target-ref {upstream_ref}`" in audit


def test_docs_name_the_headless_halt_the_deferred_files_and_the_write_step():
    """workflows.md's Update Skill section says what the invocation contract does (#594, #587, #599).

    A headless run with no skill halts at `init:skill-name`, a file outside the scope is left to a person, a run
    that finds no change still writes its result files, and write.md validates before the active link moves, so
    no Validate step sits between Merge and Write.
    """
    contract = _read(CONTRACT)
    inputs = _slice(contract, "| **Inputs** |", "\n")
    assert "`error.phase` `init:skill-name`" in inputs and "`input-missing`" in inputs
    assert "(headless: defers each candidate to a person)" in _slice(contract, "| **Gates** |", "\n")
    assert "(a run that found no change: the current one's)" in _slice(contract, "| **Outputs** |", "\n")
    assert "no-changes" in json.loads(_read(SCHEMA))["properties"]["skf_update"]["properties"]["status"]["enum"]
    assert not (REFS / "validate.md").exists()
    section = _slice(_read(REPO_ROOT / "docs" / "workflows.md"), "### Update Skill (US)", "**Agent:**")
    assert "→ Merge (preserve MANUAL) → Write and validate (records the commit it read) → Report" in section
    assert "→ Validate →" not in section
    headless = _slice(section, "**Headless:**", "\n")
    for token in ("`error.phase` `init:skill-name`", "starts `input-missing`", "`deferred-headless`",
                  "the next interactive run asks about it", "still writes its result files and runs `on_complete`",
                  "with the status `no-changes`"):
        assert token in headless, token


# --------------------------------------------------------------------------
# Gap reports through the shared helpers (#583, #546) and drift through
# scripts (#589)
# --------------------------------------------------------------------------

PARSE_GAPS = SRC / "bmod-skf" / "scripts" / "skf-parse-gaps.py"
FIND_TEST_REPORT = SRC / "bmod-skf" / "scripts" / "skf-find-test-report.py"
STRUCTURAL_DIFF = SRC / "bmod-skf" / "scripts" / "skf-structural-diff.py"
RESOLVER = SRC / "bmod-skf" / "scripts" / "skf-resolve-authoritative-files.py"
BUILD_MANIFEST = SRC / "bmod-skf" / "scripts" / "skf-build-change-manifest.py"
GAP_LEDGER = SRC / "skf-test-skill" / "scripts" / "gap-ledger.py"
RUN_ID = "20260930T101010Z-4242-ab12"


def _zero() -> str:
    """gap-driven.md §1, the gap translation (detect-changes.md §0 before the carve, #600)."""
    return _slice(_read(GAP), "### 1. Translate the Test Report's Gaps", "### 2.")


def _routing_table() -> dict[str, str]:
    """gap-driven.md §1's table: each ledger category slug -> the Change Category its row names."""
    routes = {}
    for row in _zero().splitlines():
        cells = [cell.strip() for cell in row.strip().strip("|").split("|")]
        if len(cells) != 3 or not cells[0].startswith("`") or cells[2] == "Change Category":
            continue
        change = re.match(r"(NEW_EXPORT|MODIFIED_EXPORT|MOVED_EXPORT|STRUCTURAL_FIX|metadata update)", cells[2])
        assert change, row
        for slug in re.findall(r"`([a-z][a-z0-9-]*)`", cells[0]):
            assert slug not in routes, slug
            routes[slug] = change.group(1)
    return routes


def _not_routed_section() -> str:
    """gap-driven.md §1's Not routed paragraph and the list of reasons under it."""
    return _slice(_zero(), "**Not routed:**", "**Translation rules")


def test_the_not_routed_list_gives_the_helpers_reasons():
    """Each slug the Not routed list names carries, word for word, the reason the helper warns with."""
    helper = _module(PARSE_GAPS, "skf_parse_gaps_reasons_prose")
    section = _not_routed_section()
    items = dict(re.findall(r"^- `([a-z][a-z0-9-]*)`(?: \([^\n]*?\))?: (.+)\.$", section, re.M))
    assert set(items) == set(helper.NOT_ROUTED_REASONS), set(items) ^ set(helper.NOT_ROUTED_REASONS)
    for slug, reason in items.items():
        assert reason == helper.NOT_ROUTED_REASONS[slug], slug
    for reason in (helper.NO_REPAIR, helper.NO_EXPORT, helper.NO_METHOD, helper.INCOMPLETE_DOCS):
        assert f'"{reason}"' in section, reason
    # a method's signature gap (#1088) names the category and the name shape the helper keys on
    assert ("a signature mismatch whose export is a method's form, `{owner}.{member}` (a dotted name no map "
            "entry has as its `export_name` or `reexported_as`)") in section
    # an older report's gap may be answered with a Not routed slug, which keeps that category's reason
    needs = _slice(_zero(), "     - `category` (a report older than the ledger):", "\n")
    assert "else the Not routed slug that names it" in needs and "so the gap takes that category's reason" in needs


def test_gap_routing_keys_on_the_ledger_category():
    """Every ledger category is routed by one row or listed as not routed, never both (#583)."""
    ledger = _module(GAP_LEDGER, "skf_gap_ledger_prose")
    routes = _routing_table()
    not_routed = set(re.findall(r"`([a-z][a-z0-9-]*)`", _not_routed_section()))
    assert set(routes) | not_routed == set(ledger.CATEGORIES), set(ledger.CATEGORIES) ^ (set(routes) | not_routed)
    assert not set(routes) & not_routed
    assert routes["missing-export"] == routes["missing-type"] == routes["provenance-completeness"] == "NEW_EXPORT"
    assert routes["signature-mismatch"] == routes["fabricated-signature"] == "MODIFIED_EXPORT"
    assert routes["split-body-mismatch"] == routes["broken-reference"] == "STRUCTURAL_FIX"
    assert routes["provenance-line"] == "MOVED_EXPORT" and routes["metadata"] == "metadata update"
    # #798, #803: a stale name has no source line to repair from, and the metadata call recounts what a
    # metadata-drift gap compares, so neither is routed
    assert {"stale-documentation", "metadata-drift"} <= not_routed
    assert "no provenance entry, no `exports[]` name and no documentation removed" in _not_routed_section()
    r4 = _slice(_zero(), "- **R4: metadata update.**", "\n")
    assert "never a count that call recounts or `exports[]`" in r4 and "reconcile a divergent" not in r4
    for name in (MERGE, WRITE):
        assert "reconcile a divergent" not in _read(name), name
    translate = _slice(_zero(), "2. **Translate each gap by its `category`**", "\n")
    assert "never by its severity: bullet 3's helper routes each one through the table below" in translate
    # the table the prose shows is the one the helper applies (step 5b gate run 2 determinism-3)
    assert _module(PARSE_GAPS, "skf_parse_gaps_table_prose").CHANGE_CATEGORIES == routes
    # the old severity column is gone: a Medium missing export no longer falls to `unknown` by its severity
    assert "| Gap Severity |" not in _zero() and "| Critical | Missing export documentation |" not in _zero()
    # §4 routes on the category alone: §1 chose it, for an older report too, by the answer translate asks for
    needs = _slice(_zero(), "     - `category` (a report older than the ledger):", "\n")
    assert "the slug of the row bullet 2 says the gap's title and issue describe" in needs
    # the route is stated where it acts, once: the helper's docstring, its route and its no-halt exception
    doc = _gap_records_doc()
    assert "and for a missing-export or missing-type one with resolved_paths" in doc
    assert "except a missing-export or missing-type one that is not blocking, which is unknown" in doc
    zero_a = _slice(_read(GAP_CHECK), "### 4a. Targeted Re-Extraction Branch", "### 5.")
    assert "missing export or type" not in zero_a
    # a gap no row routes is reported, headless included
    written = _slice(_zero(), "   - **`written`:** set `gap_count`", "\n")
    assert "`test-report: not routed: {id} ({category}): {reason}` for each gap not routed" in written
    assert "the `id`, `title`, `category` and `reason` of each gap the table does not route" in written
    summary = _slice(_read(REPORT), "### 2. Present Change Summary", "### 3.")
    assert "**Not repaired by this run:** each `{id}: {title} ({category}): {reason}`" in summary
    # a run that translated no gap reports there instead, each gap with its reason too
    no_change = _slice(_read(REPORT), "In gap-driven mode (gap-driven.md §1 translated none", "\n")
    assert "followed by each gap it did not route (`{id}: {title} ({category}): {reason}`" in no_change
    warnings = json.loads(_read(SCHEMA))["properties"]["skf_update"]["properties"]["warnings"]["description"]
    assert "test-report: not routed:" in warnings


def _ledger_record(severity, category, title, source, remediation, export=None) -> dict:
    record = {"severity": severity, "category": category, "title": title, "source": source,
              "remediation": remediation}
    if export:
        record["export"] = export
    return record


def test_a_hard_gate_blocked_report_is_read_through_its_ledger(tmp_path):
    """#546: a blocked run's Gap Report holds only its placeholder; parse-gaps reads the ledger beside it."""
    zero = _zero()
    assert yaml.safe_load(_frontmatter(_read(GAP)))["parseGapsHelper"] == _module_path("skf-parse-gaps.py")
    assert "parseGapsHelper" not in _frontmatter(_read(DETECT))  # moved with detect-changes §0 (#600)
    read = _slice(zero, "1. **Read the gaps through `{parseGapsHelper}`**", "2. **Translate each gap")
    for token in ("It reads the gap ledger test-skill wrote beside the report "
                  "(`test-findings-<the report's run id>.json`), "
                  "which holds every gap of a run test-skill's hard gate blocked (its `stepsCompleted` ends at "
                  "`hard-gate`)", "Never read gaps from the report by eye", "`test-report: <entry>`",
                  'phase: "detect-changes:parse-gaps"', "`LEDGER_INVALID`",
                  "`--provenance-map` (load-baseline.md §4 halts a repair that has none) gives each gap that names "
                  "an `export` its `map_match`"):
        assert token in read, token
    assert "--ext" not in read  # the helper takes the map's extensions itself, none collected by eye
    for gone in ("1. Read the **Gap Report** section", "Read the **Coverage Analysis** section",
                 "any substring matching a recognized source file extension"):
        assert gone not in _read(GAP), gone
    forge_version = tmp_path / "forge data" / "lib" / "1.0.0"
    forge_version.mkdir(parents=True)
    report = forge_version / f"test-report-lib-{RUN_ID}.md"
    report.write_bytes((
        "---\nworkflowType: 'test-skill'\nskillName: 'lib'\n"
        f"runId: '{RUN_ID}'\ntestResult: 'fail'\n"
        "stepsCompleted: ['step-01-init', 'step-03-coverage-check', 'step-04-coherence-check', 'hard-gate']\n"
        "---\n\n# Test Report: lib\n\n## Gap Report\n\n"
        "<!-- Populated by report §3-§4b (includes Discovery Quality subsection) -->\n").encode("utf-8"))
    records = [
        _ledger_record("Critical", "signature-mismatch", "search signature", "pkg/api.py:5",
                       "Update SKILL.md to match `pkg/api.py:5`.", "search"),
        _ledger_record("High", "broken-reference", "Link to a missing reference file", "SKILL.md:12",
                       "Create `references/api.md` or remove the link."),
        _ledger_record("Medium", "missing-export", "fresh undocumented", "pkg/__init__.py",
                       "Document `fresh` from `pkg/new.py`; see also ../outside/secret.py.", "fresh"),
    ]
    ledger = forge_version / f"test-findings-{RUN_ID}.json"
    proc = subprocess.run([sys.executable, str(GAP_LEDGER), "append", "--ledger", str(ledger), "--stage",
                           "coverage-check"], input=json.dumps(records), capture_output=True, encoding="utf-8")
    assert proc.returncode == 0, proc.stdout
    src = tmp_path / "src tree"
    (src / "pkg").mkdir(parents=True)
    (src / "pkg" / "api.py").write_bytes(API_PY)
    (src / "pkg" / "new.py").write_bytes(b"def fresh():\n    return 1\n")
    provenance = forge_version / "provenance-map.json"
    provenance.write_bytes(json.dumps({"entries": [{"export_name": "search", "source_file": "pkg/api.py"}]})
                           .encode("utf-8"))
    call = _fence(read, "uv run {parseGapsHelper} parse")
    argv = _call_args(call, "parseGapsHelper", {"test_report_path": str(report), "source_root": str(src),
                                                "provenance_map_path": str(provenance)})
    code, out = _run_script(PARSE_GAPS, argv)
    assert code == 0 and out["read_from"] == "ledger", out
    gaps = {gap["category"]: gap for gap in out["gaps"]}
    assert out["gap_count"] == 3 and set(gaps) == {"signature-mismatch", "broken-reference", "missing-export"}
    assert gaps["signature-mismatch"]["source_citation"] == {"file": "pkg/api.py", "line": 5}
    assert gaps["signature-mismatch"]["severity"] == "Critical" and gaps["broken-reference"]["severity"] == "High"
    missing = gaps["missing-export"]
    assert missing["export"] == "fresh" and missing["source_citation"] is None
    assert missing["resolved_paths"] == ["pkg/new.py"]
    assert {"path": "../outside/secret.py", "reason": "outside-root"} in missing["rejected_paths"]
    # each gap that names an export carries its map lookup (step 5b determinism-4)
    assert gaps["signature-mismatch"]["map_match"]["status"] == "found"
    assert missing["map_match"]["status"] == "not-found" and gaps["broken-reference"]["map_match"] is None
    routes = _routing_table()
    assert [routes[gap["category"]] for gap in out["gaps"]] == ["MODIFIED_EXPORT", "STRUCTURAL_FIX", "NEW_EXPORT"]
    three = _slice(zero, "3. **Build the change manifest through `{parseGapsHelper}`**", "   - **`needs-judgment`**")
    assert "never by hand" in three
    for gone in ('cat > "{run_dir}/change-manifest.json"', "**`name`**: the gap's `export`", "4. Set `gap_count`"):
        assert gone not in zero, gone
    # run the documented parse and translate calls through the gaps file: the manifest, no entry typed by hand
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    (run_dir / "gaps.json").write_bytes(json.dumps(out).encode("utf-8"))
    translate = _call_args(_fence(three, "uv run {parseGapsHelper} translate"), "parseGapsHelper",
                           {"run_dir": str(run_dir), "provenance_map_path": str(provenance)}, optional=False)
    code, summary = _run_script(PARSE_GAPS, translate)
    # the missing export's remediation is a person's text: rule R1 is asked, with the text to judge from
    assert code == 0 and summary["status"] == "needs-judgment", summary
    [item] = summary["needs_judgment"]
    assert (item["gap_id"], item["needs"], item["remediation"]) == \
        ("GAP-003", ["rescope"], "Document `fresh` from `pkg/new.py`; see also ../outside/secret.py.")
    (run_dir / "gap-judgments.json").write_bytes(json.dumps({"GAP-003": {"rescope": False}}).encode("utf-8"))
    translate = _argv_with(_fence(three, "uv run {parseGapsHelper} translate"), "parseGapsHelper",
                           {"run_dir": str(run_dir), "provenance_map_path": str(provenance)}, keep=("--judgments",))
    code, summary = _run_script(PARSE_GAPS, translate)
    assert code == 0 and summary["status"] == "written" and summary["gap_count"] == 3, summary
    manifest = json.loads((run_dir / "change-manifest.json").read_bytes())
    assert [(e["gap_id"], e["change_category"]) for e in manifest["entries"]] == [
        ("GAP-001", "MODIFIED_EXPORT"), ("GAP-002", "STRUCTURAL_FIX"), ("GAP-003", "NEW_EXPORT")]
    assert manifest["entries"][2]["resolved_paths"] == ["pkg/new.py"]


def test_zero_a_scans_the_resolved_paths_never_a_hand_expansion(tmp_path):
    """gap-spot-check.md §4a takes parse-gaps' resolved files; every root check is the helper's, a rule R3 gap's cited
    source file included (#583)."""
    zero_a = _slice(_read(GAP_CHECK), "### 4a. Targeted Re-Extraction Branch", "### 5.")
    files = _slice(zero_a, "2. **The file set**", "\n")
    for token in ("is `{run_dir}/remediation-files.json`, which §4 bullet 1's plan wrote: the `resolved_paths[]` of "
                  "every entry routed here, as they are",
                  "§1's `skf-parse-gaps.py` resolved them under `{source_root}`",
                  "never scan a refused path, and never expand or check a path by hand",
                  "`outside-root`", "`symlink-outside-root`", "`not-found`", "`no-match`"):
        assert token in files, token
    for gone in ("**Expand `remediation_paths[]`**", "using the provenance map's file patterns",
                 "Deduplicate the resolved file set", "no `..` part", "each file once"):
        assert gone not in zero_a, gone
    assert ("a `provenance-completeness` gap with no resolved path takes its resolved_paths from the root check of "
            "the source file it cites") in _translate_doc()
    assert "uv run {parseGapsHelper} paths" not in _read(GAP)  # translate runs that root check itself
    src = tmp_path / "src tree"
    (src / "pkg").mkdir(parents=True)
    (src / "pkg" / "api.py").write_bytes(API_PY)
    (tmp_path / "outside.py").write_bytes(b"def x():\n    pass\n")
    translate = _module(PARSE_GAPS, "skf_parse_gaps_r3_prose")
    for cited, answers, resolved, rejected in (
            ({"file": "pkg/api.py", "line": 5}, {}, ["pkg/api.py"], []),
            ({"file": "../outside.py", "line": 1}, {}, [], [{"path": "../outside.py", "reason": "outside-root"}]),
            (None, {"GAP-001": {"source_file": "pkg/api.py"}}, ["pkg/api.py"], [])):
        gap = {"id": "GAP-001", "title": "search documented", "severity": "Medium",
               "category": "provenance-completeness", "source_citation": cited, "export": "search",
               "remediation": "Add it to the provenance map.", "remediation_paths": [], "resolved_paths": [],
               "rejected_paths": []}
        manifest, summary = translate.translate_gaps({"status": "ok", "source_root": str(src), "gaps": [gap]}, [],
                                                     answers, today="2026-10-03")
        assert summary["status"] == "written", summary
        [entry] = manifest["entries"]
        assert (entry["resolved_paths"], entry["rejected_paths"]) == (resolved, rejected), entry
        assert entry["provenance_completeness"] is True
    # with no citation and no answer, translate asks for the file
    _, summary = translate.translate_gaps({"status": "ok", "source_root": str(src), "gaps": [{**gap, "source_citation":
                                                                                         None}]}, [], {})
    assert summary["needs_judgment"][0]["needs"] == ["source_file"]


def _report_fixture(folder: Path, run_id: str, result: str, test_date: str) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"test-report-lib-{run_id}.md"
    path.write_bytes((f"---\nrunId: '{run_id}'\ntestResult: '{result}'\nscore: '72'\ntestDate: '{test_date}'\n"
                      "---\n\n# Test Report: lib\n").encode("utf-8"))
    return path


def _gone_report_fixture(folder: Path) -> None:
    """A result file that names a report someone deleted: the helper finds it, from its summary only."""
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "skf-test-skill-result-latest.json").write_bytes(json.dumps({
        "runId": "20260930T101010Z-2-bbbb", "timestamp": "2026-09-30T10:10:10Z",
        "outputs": [{"type": "report", "path": "gone/test-report-lib-20260930T101010Z-2-bbbb.md"}],
        "summary": {"result": "FAIL", "score": 61}}).encode("utf-8"))


def test_the_test_report_is_found_by_the_shared_helper(tmp_path):
    """init §1 finds the report with skf-find-test-report.py, never by glob and sort (#583)."""
    init = _read(INIT)
    assert yaml.safe_load(_frontmatter(init))["findTestReportHelper"] == _module_path("skf-find-test-report.py")
    lookup = _slice(init, "**If `--from-test-report` was provided", "**If `--allow-workspace-drift` was provided:**")
    for gone in ("sort -r", "Glob `{forge_data_folder}", "Read the report path from `outputs[]`",
                 "picks the newest report by the run id"):
        assert gone not in lookup, gone
    for token in ("Never glob, sort or read a report's frontmatter by hand",
                  "**`status` is `found` and `report_exists` is true:** set `test_report_path` ← `path`, "
                  "`{test_report_run_id}` ← `run_id` and `update_mode: gap-driven`",
                  "with its `testResult`, `score` and `source`", "(`skipped[]`)",
                  "`found` with `report_exists` false, a result file naming a report that is gone",
                  "Pass `--version`: §1 always binds `{active_version}`."):
        assert token in lookup, token
    forge = tmp_path / "forge data"
    newest = _report_fixture(forge / "lib" / "1.0.0", "20260930T101010Z-2-bbbb", "fail", "2026-09-30T10:10:10Z")
    _report_fixture(forge / "lib" / "1.0.0", "20260901T080000Z-1-aaaa", "pass", "2026-09-01T08:00:00Z")
    values = {"forge_data_folder": str(forge), "skill_name": "lib", "active_version": "1.0.0"}
    call = _fence(lookup, "uv run {findTestReportHelper} find")
    code, out = _run_script(FIND_TEST_REPORT, _call_args(call, "findTestReportHelper", values))
    assert code == 0 and (out["status"], out["path"], out["testResult"]) == ("found", str(newest), "fail"), out
    assert out["report_exists"] is True and out["source"] == "versioned-glob"
    # a report a result file names but someone deleted: found, from its summary, and not a gap-driven input
    gone = tmp_path / "gone forge"
    _gone_report_fixture(gone / "lib" / "1.0.0")
    code, out = _run_script(FIND_TEST_REPORT, _call_args(call, "findTestReportHelper", {**values,
                                                                                         "forge_data_folder": str(gone)}))
    assert code == 0 and out["status"] == "found" and out["report_exists"] is False, out


def test_a_migrated_flat_skill_binds_the_version_folder():
    """#1121: step 4 runs `migrate`, then `resolve`, and binds the version the migration made, so the
    test-report lookup passes `--version` and finds the report the migration moved into the version folder."""
    init = _read(INIT)
    paths = _slice(init, "**Version-Aware Path Resolution:**", "\n5. `missing`")
    step4 = paths[paths.index("\n4. `flat-layout`:"):]
    migrate = ("`uv run {skillInventoryHelper} migrate \"{skills_output_folder}\" --skill '{skill-name}' "
               '--forge-data-folder "{forge_data_folder}"`')
    resolve = ("`uv run {skillInventoryHelper} resolve \"{skills_output_folder}\" --skill '{skill-name}' "
               '--forge-data-folder "{forge_data_folder}"`')
    bind = ("bind from its `resolve` object `{active_version}` ← `chosen_version` and `{skill_package}` ← "
            "`skill_package`, and every other binding below, anew: they now name the version folder")
    for token in (migrate, resolve, bind, 'phase: "init:migrate"', 'reason: "migrate: {its error}"'):
        assert token in step4, token
    assert step4.index(migrate) < step4.index(resolve) < step4.index(bind) < step4.index('phase: "init:migrate"')
    assert "migration rules" not in init and "auto-migrate" not in init
    bound = _slice(init, "**Bind** from the `resolve` object:", "\n")
    assert ("`{active_version}` and `{baseline_version}` ← `chosen_version`, `{skill_package}` and "
            "`{resolved_skill_package}` ← `skill_package`") in bound
    assert "has no version" not in bound and "\u2014" not in bound
    assert "init:migrate" in _halt_sites()[1]


REPORT_RUN = "20260930T101010Z-2-bbbb"


@pytest.mark.parametrize(("result", "generation_date", "applied", "unconsumed"), [
    ("fail", "2026-09-29T12:00:00Z", False, True),
    ("pass-with-drift", "2026-09-29T12:00:00Z", False, True),
    ("fail", "2026-10-02T00:00:00Z", False, False),  # the skill was regenerated or repaired after the test
    ("pass", "2026-09-29T12:00:00Z", False, False),
    ("fail", "", False, True),  # no generation_date: offered rather than hidden
    # a repair the same day: write.md stamps generation_date to the second, so the report it applied reads older
    ("fail", "2026-09-30T10:42:07Z", False, False),
    # the map's update block names the report the last gap-driven repair applied, whatever a date alone says
    ("fail", "2026-09-30", True, False),
    ("gone", "2026-09-29T12:00:00Z", False, False),  # a result file naming a deleted report: nothing to repair
], ids=["fail-newer", "drift-newer", "fail-older", "pass", "no-date", "repaired-same-day", "applied", "report-gone"])
def test_a_normal_run_offers_an_unconsumed_failing_report(tmp_path, result, generation_date, applied, unconsumed):
    """init §4b: a FAIL or PASS_WITH_DRIFT report newer than the skill, not yet applied, is offered (#583)."""
    init = _read(LOAD_BASELINE)
    four_b = _slice(init, "### 4b. Offer an Unconsumed Test Report", "### 5. Load [MANUAL] Section Inventory")
    # after §4 binds the provenance map the offer reads, before §6 skips the source tree in gap-driven mode
    assert init.index("### 4. Load Provenance Map") < init.index("### 4b.") < init.index("### 6. Resolve the Source")
    assert "### 2b." not in init
    call = _fence(four_b, "uv run {findTestReportHelper} find")
    assert "--newer-than='{generation_date}'" in call and '--provenance-map "{provenance_map_path}"' in call
    forge = tmp_path / "forge data"
    if result == "gone":
        _gone_report_fixture(forge / "lib" / "1.0.0")
    else:
        _report_fixture(forge / "lib" / "1.0.0", REPORT_RUN, result, "2026-09-30T10:10:10Z")
    provenance = tmp_path / "provenance-map.json"
    block = {"update_type": "gap-driven", "test_report_run_id": REPORT_RUN} if applied else {}
    provenance.write_bytes(json.dumps({"entries": [], **block}).encode("utf-8"))
    values = {"forge_data_folder": str(forge), "skill_name": "lib", "active_version": "1.0.0",
              "generation_date": generation_date, "provenance_map_path": str(provenance)}
    code, out = _run_script(FIND_TEST_REPORT, _call_args(call, "findTestReportHelper", values))
    assert code == 0 and out["status"] == "found", out
    # the rule §4b states, applied to the helper's output
    offered = (out["report_exists"] is True and out["testResult"] in ("fail", "pass-with-drift")
               and out["newer"] is not False and out["applied"] is not True)
    assert offered is unconsumed, out
    for token in ("**Run this section only when `--from-test-report` was not given and `degraded_mode` is false**",
                  "`report_exists` is true", "`testResult` is `fail` or `pass-with-drift`", "`newer` is not `false`",
                  "offers the report rather than hiding it", "`applied` is not `true`",
                  "[G] Repair the gaps it lists", "[S] Check the source for changes",
                  "Its default follows the verdict: [G] for a `fail` whose `cap_reason` is null; [S] for "
                  "`pass-with-drift`",
                  "so a repair would read that same tree and halt `halted-for-workspace-drift`",
                  "set `test_report_path` ← `{unconsumed_test_report}`, `{test_report_run_id}` ← `run_id` and "
                  "`update_mode: gap-driven`",
                  "add `unconsumed-test-report: {unconsumed_test_report}` to `warnings[]`",
                  "The warning is the notice, so the gate adds no `headless_decisions[]` entry"):
        assert token in four_b, token
    gates = _slice(_read(CONTRACT), "| **Gates** |", "\n")
    assert ("load-baseline.md §4b's [G]/[S] test-report offer, interactive only (headless warns "
            "`unconsumed-test-report`)") in gates


def test_the_no_change_report_points_at_the_unconsumed_report():
    """report §1 names --from-test-report, or for a drift pass a test against the pinned commit, instead of 'No
    action required' when a test report stands (#583)."""
    one = _slice(_read(REPORT), "### 1. Handle No-Change Shortcut", "### 1a.")
    pointer = _slice(one, "When `{unconsumed_test_report}` is bound", "\n\nIn gap-driven mode")
    for token in ("replace that recommendation by its `{unconsumed_test_result}`",
                  "- `fail`:", "`@Ferris US {skill_name} --from-test-report`", "has not been applied to this skill",
                  # test-skill's own advice for a drift pass: the repair would read the same drifted tree
                  "- `pass-with-drift`:", "Once the workspace holds the pinned commit, re-run test-skill without "
                  "`--allow-workspace-drift`"):
        assert token in pointer, token
    assert "In gap-driven mode (gap-driven.md §1 translated none of the report's gaps)" in one
    # the flag's cell stays the flag's: the offer is listed with the gates
    flags = _slice(_read(CONTRACT), "| **Flags** |", "\n")
    assert "`--from-test-report` (gap-driven mode; " in flags and "§2b" not in flags and "§4b" not in flags
    warnings = json.loads(_read(SCHEMA))["properties"]["skf_update"]["properties"]["warnings"]["description"]
    for token in ("unconsumed-test-report (load-baseline.md §4b", "test-report:", "no-baseline-time",
                  "moved-check-skipped", "moved-out-of-scope",
                  "unknown-language"):
        assert token in warnings, token


def test_a_capped_failing_report_is_not_sent_to_a_repair_first(tmp_path):
    """#1185's cap rule: no skill edit lifts a cap, so a FAIL a cap forced defaults to [S] in §4b, and the no-change,
    no-routed-gap and next-step texts say to restore the tooling the cap names before test-skill is run again."""
    init = _read(LOAD_BASELINE)
    four_b = _slice(init, "### 4b. Offer an Unconsumed Test Report", "### 5. Load [MANUAL] Section Inventory")
    cap = "tooling degraded (toolingStatus: frontmatter-validator-timeout): capped below threshold"
    forge = tmp_path / "forge data"
    report = _report_fixture(forge / "lib" / "1.0.0", REPORT_RUN, "fail", "2026-09-30T10:10:10Z")
    report.write_bytes(report.read_bytes() + (f"\n## Completeness Score\n\n### Result\n\n**Result:** **FAIL**\n"
                                               f"**Cap:** {cap}\n").encode("utf-8"))
    provenance = tmp_path / "provenance-map.json"
    provenance.write_bytes(b'{"entries": []}')
    values = {"forge_data_folder": str(forge), "skill_name": "lib", "active_version": "1.0.0",
              "generation_date": "2026-09-29T12:00:00Z", "provenance_map_path": str(provenance)}
    call = _fence(four_b, "uv run {findTestReportHelper} find")
    code, out = _run_script(FIND_TEST_REPORT, _call_args(call, "findTestReportHelper", values))
    assert code == 0 and out["testResult"] == "fail" and out["cap_reason"] == cap, out
    for token in ("`{test_report_cap}` ← `cap_reason` when it is not null",
                  "[S] too for a `fail` whose `cap_reason` is not null: a cap forced that FAIL, and no skill edit "
                  "lifts a cap",
                  "\"A cap forced this FAIL ({cap_reason}), and no repair lifts it: restore the tooling it names and "
                  "re-run test-skill.\""):
        assert token in four_b, token
    lookup = _slice(_read(INIT), "**If `--from-test-report` was provided", "**If `--allow-workspace-drift` was provided:**")
    assert "and `{test_report_cap}` ← `cap_reason` when it is not null" in lookup
    one = _slice(_read(REPORT), "### 1. Handle No-Change Shortcut", "### 1a.")
    for token in ("When `{test_report_cap}` is set (load-baseline.md §4b), say instead:",
                  "No skill edit lifts a cap, so restore the tooling it names and re-run test-skill; when that test "
                  "fails too, run `@Ferris US {skill_name} --from-test-report`",
                  "followed, when `{test_report_cap}` is set, by \"A cap also forced this report's FAIL"):
        assert token in one, token
    five = _slice(_read(REPORT), "### 5. Workflow Chaining Recommendations", "### 5b.")
    assert "When `{test_report_cap}` is set, add to either list:" in five


def test_category_b_diffs_through_the_structural_diff_helper(tmp_path, capsys):
    """Category B: the runner's exports plus what the workers read, diffed by skf-structural-diff.py, and mapped
    onto the manifest by skf-build-change-manifest.py, never by eye (#589)."""
    detect = _read(DETECT)
    frontmatter = yaml.safe_load(_frontmatter(detect))
    assert frontmatter["structuralDiffHelper"] == _module_path("skf-structural-diff.py")
    assert frontmatter["classifyChangedFilesHelper"] == _module_path("skf-classify-changed-files.py")
    assert frontmatter["extractPublicApiHelper"] == EXTRACT_PUBLIC_API_PATH
    assert "Run §2.1's categories in order, A, then B, then C" in _slice(detect, "## Rules", "## Steps")
    two_one = _slice(detect, "#### 2.1 Categories A, B and C, in Order", "**Category D")
    assert "Launch subprocesses in parallel" not in detect
    order = [two_one.index(mark) for mark in ("**Category A:", "**Category B:", "**Category C:")]
    assert order == sorted(order)
    category_b = _slice(two_one, "**Category B: export-level changes", "**Category C")
    for token in ("`export_name` and `source_file` as it wrote them", "`params` (each parameter as the source "
                  "writes it, `name: type`", "a name `entry_point_diff.extraction_gaps[]` lists",
                  "a form Known Limitation #11 in `{extractionPatternsData}` lists",
                  "`confidence: T1-low` and `extraction_method: source-read`",
                  "Write the union of their `exports` arrays to `{run_dir}/export-details.json`",
                  "which §3's helper maps onto Category B: never re-diff by eye"):
        assert token in category_b, token
    # the mapping table and the renamed keys are the helper's now, not the prompt's
    for gone in ("| `removed[]` | `deleted_exports` |", "copied from the runner's", "current-exports.json",
                 "modified and added lists, as one JSON array"):
        assert gone not in detect, gone
    assert "Exports in provenance but not in source → DELETED_EXPORT" not in detect
    call = _fence(category_b, "uv run {structuralDiffHelper}")
    for token in ('"{run_dir}/extraction.json"', '--current-extra "{run_dir}/export-details.json"',
                  '--files "{run_dir}/modified-files.json"', '-o "{run_dir}/category-b-diff.json"'):
        assert token in call, token
    forge_version = tmp_path / "forge"
    forge_version.mkdir()
    provenance = forge_version / "provenance-map.json"
    provenance.write_bytes(json.dumps({"entries": [
        {"export_name": "search", "export_type": "function", "source_file": "pkg/api.py", "source_line": 5,
         "params": ["q"], "return_type": None},
        {"export_name": "old_fn", "export_type": "function", "source_file": "pkg/api.py", "source_line": 10,
         "params": [], "return_type": None},
        {"export_name": "by_eye", "export_type": "function", "source_file": "pkg/api.py", "source_line": 20,
         "params": [], "return_type": None},
        {"export_name": "stable", "export_type": "function", "source_file": "pkg/util.py", "source_line": 1,
         "params": [], "return_type": None},
        {"export_name": "typed", "export_type": "function", "source_file": "pkg/api.py", "source_line": 30,
         "params": ["q: str", "limit: int = 10"], "return_type": "list"}]}).encode("utf-8"))
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    # the runner's records, as it writes them, and what the workers added: params, and an export read by eye;
    # `typed` has the params the runner parsed, which the diff reads in the map's typed form (step 5b
    # determinism-3), so an unchanged signature is no change
    (run_dir / "extraction.json").write_bytes(json.dumps({"exports": [
        {"export_name": "search", "export_type": "function", "source_file": "pkg/api.py", "source_line": 7,
         "confidence": "T1", "extraction_method": "ast-grep"},
        {"export_name": "helper", "export_type": "function", "source_file": "pkg/api.py", "source_line": 12,
         "confidence": "T1", "extraction_method": "ast-grep"},
        {"export_name": "typed", "export_type": "function", "source_file": "pkg/api.py", "source_line": 30,
         "language": "python", "params": [{"name": "q", "type": "str", "default": None, "optional": False},
                                          {"name": "limit", "type": "int", "default": "10", "optional": True}],
         "return_type": "list", "confidence": "T1", "extraction_method": "ast-grep"}]}).encode("utf-8"))
    (run_dir / "export-details.json").write_bytes(json.dumps({"exports": [
        {"export_name": "search", "source_file": "pkg/api.py", "params": ["q", "limit: int"], "return_type": None},
        {"export_name": "helper", "source_file": "pkg/api.py", "params": [], "return_type": None},
        {"export_name": "by_eye", "export_type": "function", "source_file": "pkg/api.py", "source_line": 20,
         "params": [], "return_type": None, "confidence": "T1-low",
         "extraction_method": "source-read"}]}).encode("utf-8"))
    (run_dir / "modified-files.json").write_bytes(json.dumps(["pkg/api.py"]).encode("utf-8"))
    diff_module = _module(STRUCTURAL_DIFF, "skf_structural_diff_prose")
    code = diff_module.main(_call_args(call, "structuralDiffHelper", {"provenance_map_path": str(provenance),
                                                                       "run_dir": str(run_dir)}))
    capsys.readouterr()
    assert code == 1  # differences found, and the diff written
    diff = json.loads((run_dir / "category-b-diff.json").read_text(encoding="utf-8"))
    assert [e["name"] for e in diff["removed"]] == ["old_fn"] and [e["name"] for e in diff["added"]] == ["helper"]
    assert sorted(c["field"] for c in diff["changed"] if c["name"] == "search") == ["line", "params"]
    assert all(c["name"] != "typed" for c in diff["changed"] + diff["signature_unverified"])
    assert diff["file_scope"]["baseline_left_out"] == 1  # `stable` is outside --files: unchanged, in no list
    # §3's helper maps the diff: search modified (its params), helper new, old_fn deleted, by_eye unchanged
    (run_dir / "category-a.json").write_bytes(json.dumps({"category_a": {
        "modified": ["pkg/api.py"], "added": [], "deleted": []}, "moved_files": []}).encode("utf-8"))
    (run_dir / "categories.json").write_bytes(json.dumps({"degraded_mode": False,
                                                          "update_mode": "normal"}).encode("utf-8"))
    (run_dir / "category-c.json").write_bytes(json.dumps({"category_c": {"renamed_files": [], "renamed_exports": []},
                                                          "evidence": {}, "unpaired": {}}).encode("utf-8"))
    (run_dir / "ccc-pairs.json").write_bytes(json.dumps({"renamed_files": []}).encode("utf-8"))
    (run_dir / "category-d-compare.json").write_bytes(json.dumps({"comparisons": []}).encode("utf-8"))
    (run_dir / "new-files.json").write_bytes(json.dumps({"new_files": []}).encode("utf-8"))
    build = _fence(_slice(detect, "### 3. Build Change Manifest", "### 4."), "uv run {buildChangeManifestHelper} build")
    manifest = _module(BUILD_MANIFEST, "skf_build_change_manifest_category_b")
    assert manifest.main(_call_args(build, "buildChangeManifestHelper", {"run_dir": str(run_dir),
                                                                         "provenance_map_path": str(provenance)})) == 0
    affected = json.loads(capsys.readouterr().out)["per_file"][0]["exports_affected"]
    assert sorted((e["name"], e["change_type"]) for e in affected) == [
        ("helper", "NEW_EXPORT"), ("old_fn", "DELETED_EXPORT"), ("search", "MODIFIED_EXPORT")]


def test_the_documented_resolver_call_classifies_the_mirror(tmp_path, capsys):
    """§1b runs skf-resolve-authoritative-files.py resolve --provenance-map, never a walk by eye (#589)."""
    detect = _read(RECONCILE)
    assert yaml.safe_load(_frontmatter(detect))["resolveAuthoritativeFilesHelper"] == \
        _module_path("skf-resolve-authoritative-files.py")
    one_b = _slice(detect, "### 1b. Discovered Authoritative Files Protocol", "### 1c.")
    call = _fence(one_b, "uv run {resolveAuthoritativeFilesHelper} resolve")
    assert '--provenance-map "{provenance_map_path}"' in call
    for token in ("**`already_tracked[]`:**", "**`already_in_scope[]`:**", "with no prompt, as create-skill §2b does",
                  "**`pre_decided[]` with `prior_action: \"promoted\"`:**", "**`unresolved[]`:**",
                  "`amend` skips a deferral the brief already holds", "as the helper reported them",
                  "Never walk, match or hash these files by hand"):
        assert token in one_b, token
    for gone in ("1. **Walk the source tree.**", "uv run {hashContentHelper} hash"):
        assert gone not in one_b, gone
    src = tmp_path / "src tree"
    (src / "docs").mkdir(parents=True)
    for name in ("AGENTS.md", "llms.txt", "CLAUDE.md"):
        (src / "docs" / name).write_bytes(b"# guide\n")
    forge = tmp_path / "forge"
    (forge / "lib").mkdir(parents=True)
    provenance = forge / "lib" / "provenance-map.json"
    provenance.write_bytes(json.dumps({"entries": [], "file_entries": [
        {"file_type": "doc", "source_file": "docs/AGENTS.md"}]}).encode("utf-8"))
    (forge / "lib" / "skill-brief.yaml").write_bytes(yaml.safe_dump({"scope": {
        "include": ["docs/*.txt"], "amendments": [
            {"action": "skipped", "path": "docs/CLAUDE.md", "reason": "headless: no user to prompt"}]}}).encode("utf-8"))
    resolver = _module(RESOLVER, "skf_resolve_authoritative_files_prose")
    code = resolver.main(_call_args(call, "resolveAuthoritativeFilesHelper", {
        "source_root": str(src), "brief_path": str(forge / "lib" / "skill-brief.yaml"),
        "provenance_map_path": str(provenance)}))
    out = json.loads(capsys.readouterr().out)
    assert code == 0
    assert [r["path"] for r in out["already_tracked"]] == ["docs/AGENTS.md"]
    assert [r["path"] for r in out["already_in_scope"]] == ["docs/llms.txt"]
    assert [(r["path"], r["prior_action"]) for r in out["unresolved"]] == [("docs/CLAUDE.md", "deferred-headless")]


def test_the_run_folder_carries_the_helper_files_and_step_7_removes_it(tmp_path, capsys):
    """The helpers pass JSON through one run folder; §2.2 and §3 read the helper files and the category JSON from it,
    with no echo and no list typed by hand."""
    detect = _read(DETECT)
    # SKILL.md On Activation creates it, before the first halt can fire (W1 and W3 handoffs): one place binds it
    activation = _slice(_read(SKILL), "3. **Resolve the shared helpers and create the run folder**",
                        "4. **Resolve workflow customization.**")
    assert ('mkdir -p "{project-root}/_bmad-output/.skf-run" && mktemp -d '
            '"{project-root}/_bmad-output/.skf-run/skf-update-skill-XXXXXXXX"') in _fence(activation, "mktemp -d")
    assert "Bind `{run_dir}` ← the path it prints and `{run_id}` ← its folder name less `skf-update-skill-`" \
        in activation
    assert '"phase": "on-activation:run-folder"' in _fence(activation, "emit-halt")
    for steps in (_slice(detect, "## Steps", "### 1. Scan Current Source State"),
                  _slice(_read(GAP), "## Steps", "### 1. Translate")):
        assert "mktemp" not in steps and "Unless `{run_dir}` is already bound" not in steps
    assert "which step 2 created" not in _read(HEALTH)
    health = _read(HEALTH)
    one_c = _slice(health, "1c. **Remove this update's run folder**", "\n")
    assert 'rm -rf "{run_dir}"' in one_c and "in every mode" in one_c
    marks = [health.index("1b. **Remove the private source tree**"), health.index("1c. **Remove this update's"),
             health.index("2. Load `{nextStepFile}`")]
    assert marks == sorted(marks)
    assert "_bmad-output/.skf-run/` that step 7 removes" in _slice(_read(CONTRACT), "| **Outputs** |", "\n")
    assert 'echo "{category JSON}"' not in detect
    write = _fence(detect, 'cat > "{run_dir}/categories.json"')
    # A, B and D stay in the helpers' files: build types Category D's rows itself (step 5b determinism-2)
    assert "category_a" not in write and "category_b" not in write and "category_d" not in write
    category_d = _slice(detect, "**Category D:", "**Write the category JSON**")
    assert "§3's `build` reads both files" in category_d and "sort no row by hand" in category_d
    for gone in ("Translate the helper's output into the change manifest", "selects the target array"):
        assert gone not in detect, gone
    ratio = _fence(_slice(detect, "#### 2.2", "### 3."), "uv run {buildChangeManifestHelper} deletion-ratio")
    build = _fence(_slice(detect, "### 3. Build Change Manifest", "### 4."), "uv run {buildChangeManifestHelper} build")
    for token in ('[--file-compare "{run_dir}/category-d-compare.json" --provenance-map "{provenance_map_path}"]',
                  '[--new-files "{run_dir}/new-files.json"]'):
        assert token in build, token
    three = _slice(detect, "### 3. Build Change Manifest", "### 4.")
    assert '"docs_modified": [...], "docs_deleted": [...]' in " ".join(
        _module(BUILD_MANIFEST, "skf_build_change_manifest_docs_lists").__doc__.split())
    assert "`category_d` in the category JSON" not in three
    forge = tmp_path / "forge"
    forge.mkdir()
    provenance = forge / "provenance-map.json"
    provenance.write_bytes(json.dumps({"entries": [{"export_name": "a", "source_file": "a.py"},
                                                   {"export_name": "b", "source_file": "b.py"}],
                                       "file_entries": [{"file_name": "docs/authoritative/AGENTS.md",
                                                         "file_type": "doc", "source_file": "AGENTS.md",
                                                         "content_hash": "sha256:old"}]}).encode("utf-8"))
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    (run_dir / "category-a.json").write_bytes(json.dumps({
        "status": "ok", "mode": "diff", "category_a": {"modified": ["a.py"], "added": ["c.py"], "deleted": ["b.py"]},
        "moved_files": []}).encode("utf-8"))
    (run_dir / "category-b-diff.json").write_bytes(json.dumps({
        "removed": [], "added": [], "moved": [], "signature_unverified": [],
        "changed": [{"name": "a", "field": "params", "baseline_value": [], "current_value": ["x"], "file": "a.py",
                     "line": 2}]}).encode("utf-8"))
    # Category C's rules paired nothing, the CCC check found b.py renamed to c.py: the helpers read both files,
    # and the category JSON holds neither
    (run_dir / "category-c.json").write_bytes(json.dumps({
        "category_c": {"renamed_files": [], "renamed_exports": []}, "evidence": {},
        "unpaired": {"deleted_files": ["b.py"], "added_files": ["c.py"]}}).encode("utf-8"))
    (run_dir / "ccc-pairs.json").write_bytes(json.dumps({
        "renamed_files": [{"old_path": "b.py", "new_path": "c.py"}]}).encode("utf-8"))
    (run_dir / "categories.json").write_bytes(json.dumps({
        "degraded_mode": False, "update_mode": "normal"}).encode("utf-8"))
    # Category D: the tracked document changed upstream, which no other category sees
    (run_dir / "category-d-compare.json").write_bytes(json.dumps({"comparisons": [
        {"source_file": "AGENTS.md", "classification": "MODIFIED_FILE", "stored_hash": "sha256:old",
         "current_hash": "sha256:new", "current_size_bytes": 9}]}).encode("utf-8"))
    (run_dir / "new-files.json").write_bytes(json.dumps({"new_files": [], "skipped_manual": [],
                                                         "already_tracked": []}).encode("utf-8"))
    manifest = _module(BUILD_MANIFEST, "skf_build_change_manifest_prose")
    values = {"provenance_map_path": str(provenance), "run_dir": str(run_dir)}
    assert manifest.main(_call_args(ratio, "buildChangeManifestHelper", values)) == 0
    ratio_out = json.loads(capsys.readouterr().out)
    assert ratio_out["deletion_ratio"] == 0.0 and ratio_out["renamed_or_moved_count"] == 1  # a rename, not a loss
    assert manifest.main(_call_args(build, "buildChangeManifestHelper", values)) == 0
    out = json.loads(capsys.readouterr().out)
    counts = out["counts"]
    assert (counts["files_deleted"], counts["files_added"], counts["files_moved"], counts["exports_modified"]) == \
        (0, 0, 1, 1)
    assert counts["docs_modified"] == 1 and out["category_d"]["docs_modified"] == ["AGENTS.md"]
    # the report names the document, from the manifest's category_d
    applied = _slice(_read(REPORT), "### Changes Applied", "### Export Changes")
    assert ("{when the change manifest's `category_d` lists a document: **Tracked documents changed upstream:** each "
            "`docs_modified` path (modified) and `docs_deleted` path (deleted)}") in applied


def test_the_new_helper_calls_quote_every_path():
    """Every path the new helper calls pass sits in double quotes, as the earlier calls' do."""
    detect, init, gap = _read(DETECT), _read(INIT), _read(GAP)
    calls = [
        (_fence(gap, "uv run {parseGapsHelper} parse"), "parseGapsHelper"),
        (_fence(gap, "uv run {parseGapsHelper} translate"), "parseGapsHelper"),
        (_fence(_read(RECONCILE), "uv run {resolveAuthoritativeFilesHelper} resolve"),
         "resolveAuthoritativeFilesHelper"),
        (_fence(detect, "uv run {classifyChangedFilesHelper} classify"), "classifyChangedFilesHelper"),
        (_fence(_slice(detect, "**Category B", "**Category C"), "uv run {extractPublicApiHelper}"),
         "extractPublicApiHelper"),
        (_fence(detect, "uv run {structuralDiffHelper}"), "structuralDiffHelper"),
        (_fence(detect, "uv run {buildChangeManifestHelper} deletion-ratio"), "buildChangeManifestHelper"),
        (_fence(detect, "uv run {buildChangeManifestHelper} build"), "buildChangeManifestHelper"),
        (_fence(detect, "uv run {buildChangeManifestHelper} baseline-gaps"), "buildChangeManifestHelper"),
        (_fence(_slice(init, "**If `--from-test-report` was provided", "### 1b."), "uv run {findTestReportHelper}"),
         "findTestReportHelper"),
        (_fence(_slice(_read(LOAD_BASELINE), "### 4b.", "### 5."), "uv run {findTestReportHelper}"),
         "findTestReportHelper"),
        (_fence(_slice(_read(GAP_CHECK), "### 4a.", "### 5."), "uv run {extractPublicApiHelper}"),
         "extractPublicApiHelper"),
        (_fence(detect, "uv run {hashContentHelper} compare"), "hashContentHelper"),
        # Category D's two piped calls, each on its own side of the pipe
        (_fence(detect, "uv run {detectScriptsAssetsHelper} detect").split("|")[0], "detectScriptsAssetsHelper"),
        (_fence(detect, "uv run {detectScriptsAssetsHelper} detect"), "newFileDiffHelper"),
    ]
    for call, helper in calls:
        assert _unquoted_placeholders(call, helper) == [], call


TRANSLATE_RECORD = ('uv run {emitEnvelopeHelper} record --run-dir "{run_dir}" '
                    '--warnings-file "{run_dir}/translate.json"')


def test_the_translate_warnings_are_recorded_in_one_call(tmp_path):
    """#825: gap-driven.md §1 saves translate's stdout and records every warning it lists (one per gap not
    routed) in one `record --warnings-file` call right after the run, where one call per warning ran a model
    through a call per gap and a repeated --warning kept only the last. A rescope re-run writes its own file and
    records it the same way, so a re-run that fails loses none of the first run's warnings."""
    three = _slice(_read(GAP), "3. **Build the change manifest through `{parseGapsHelper}`**", "### 2.")
    assert WARNING_RULE_LINE in _read(GAP_CHECK)
    fence = _fence(three, "uv run {parseGapsHelper} translate")
    assert fence.rstrip().endswith('> "{run_dir}/translate.json"'), fence
    assert "Its JSON goes to `{run_dir}/translate.json` (a rescope re-run's to its own file, below)" in three
    written = _slice(_zero(), "   - **`written`:** set `gap_count`", "\n")
    assert ("Record them right away, in one call in place of one call per warning, from `{project-root}`: `"
            + TRANSLATE_RECORD + "`") in written
    assert ("its output redirected to `{run_dir}/translate-rerun.json` in place of `translate.json`, taking that "
            "run's output in place of this one") in written
    assert ("record a `written` re-run's warnings the same way from `{run_dir}/translate-rerun.json` (the emitter "
            "drops a warning recorded twice)") in written
    assert "Once no run is pending" not in written
    # the run-log rule stays word for word: these calls are the one form of it that records several warnings
    assert WARNING_RULE_LINE in _read(GAP)
    # §4's records helper and write.md's apply save their JSON and record its warnings in one call each
    for text, start, saved in (
            (_read(GAP_CHECK), "2. **Write the gap-driven records**", "{run_dir}/gap-records.json"),
            (_read(WRITE), "### 3. Write Updated provenance-map.json", "{run_dir}/apply.json")):
        section = text[text.index(start):]
        call = _fence(section, "uv run {buildChangeManifestHelper}")
        assert call.rstrip().endswith(f'> "{saved}"'), call
        record = f'uv run {{emitEnvelopeHelper}} record --run-dir "{{run_dir}}" --warnings-file "{saved}"'
        assert f"recording them in one call, from `{{project-root}}`: `{record}`" in section, saved

    # run the documented calls: translate's stdout, saved as the shell saves it, then the one record call
    run_dir = tmp_path / "run dir"
    run_dir.mkdir()
    gaps = [{"id": f"GAP-00{i}", "title": title, "severity": "Info", "category": category, "source_citation": None,
             "export": None, "remediation": "r", "remediation_paths": [], "resolved_paths": [], "rejected_paths": []}
            for i, (title, category) in enumerate((("Barrel and documented counts differ", "multi-denominator"),
                                                   ('Prompt misrouted: "say $HOME"', "discovery")), 1)]
    (run_dir / "gaps.json").write_bytes(json.dumps({"status": "ok", "gaps": gaps, "warnings": [
        "GAP-009 has no readable severity"]}).encode("utf-8"))
    provenance = tmp_path / "provenance-map.json"
    provenance.write_bytes(b'{"entries": []}')
    values = {"run_dir": str(run_dir), "provenance_map_path": str(provenance)}
    proc = subprocess.run([sys.executable, str(PARSE_GAPS), *_call_args(fence, "parseGapsHelper", values,
                                                                       optional=False)],
                          capture_output=True, encoding="utf-8")
    assert proc.returncode == 0, proc.stderr
    (run_dir / "translate.json").write_bytes(proc.stdout.encode("utf-8"))
    summary = json.loads(proc.stdout)
    assert summary["status"] == "written" and len(summary["warnings"]) == 3, summary
    proc = subprocess.run([sys.executable, str(EMITTER), *_argv(TRANSLATE_RECORD, "emitEnvelopeHelper", values)],
                          capture_output=True, encoding="utf-8")
    assert proc.returncode == 0, proc.stderr
    sink = (run_dir / "warnings.jsonl").read_text(encoding="utf-8").splitlines()
    assert [json.loads(line) for line in sink] == summary["warnings"]
    assert [w.split(":")[1].strip() for w in summary["warnings"][1:]] == ["not routed", "not routed"]
    # a re-run's file repeats them: the halt line carries each once
    (run_dir / "translate-rerun.json").write_bytes((run_dir / "translate.json").read_bytes())
    rerun = TRANSLATE_RECORD.replace("translate.json", "translate-rerun.json")
    proc = subprocess.run([sys.executable, str(EMITTER), *_argv(rerun, "emitEnvelopeHelper", values)],
                          capture_output=True, encoding="utf-8")
    assert proc.returncode == 0, proc.stderr
    halt = {"phase": "detect-changes:parse-gaps", "reason": "r", "status": "blocked", "skill_name": "lib",
            "version": "1.0.0", "previous_version": "1.0.0", "update_mode": "gap-driven"}
    proc = subprocess.run([sys.executable, str(EMITTER), "emit-halt", "--workflow", "skf-update-skill", "--run-dir",
                           str(run_dir)], input=json.dumps(halt), capture_output=True, encoding="utf-8")
    assert proc.returncode == 0, proc.stderr
    line = proc.stdout.strip()
    assert json.loads(line[line.index("{"):])["skf_update"]["warnings"] == summary["warnings"]


NEW_FILE_DIFF = UPDATE / "scripts" / "skf-new-file-diff.py"
DETECT_SCRIPTS_ASSETS = SRC / "bmod-skf" / "scripts" / "skf-detect-scripts-assets.py"


def test_category_d_keeps_new_files_to_the_brief(tmp_path):
    """#683 and #684: Category D accepts a map with no file_entries, pipes the whole-source detector into
    skf-new-file-diff.py with the brief, which keeps only the paths its scope takes, skips the pipe with a
    warning when the skill has no brief, and halts when the pipe fails."""
    detect = _read(DETECT)
    frontmatter = _frontmatter(detect)
    assert "NEW_FILE set difference, kept to the\n# skill brief's scope" in frontmatter
    assert "as\n# create-skill's" not in _comment_before(frontmatter, "detectScriptsAssetsHelper")
    category_d = _slice(detect, "**Category D:", "**Write the category JSON**")
    assert "Pipe the same deterministic detector create-skill" not in category_d
    for token in ("A map with no `file_entries` field, or a null one", "tracks no file: the comparison lists no row",
                  "**When `{brief_path}` does not exist**",
                  "Add `new-files-not-checked: no skill brief, so no new script or asset was looked for` to "
                  "`warnings[]`, write no `{run_dir}/new-files.json`, and leave `--new-files` out of §3's `build` "
                  "and step 5's `apply`",
                  "Pass `--brief` as Category A does, `{brief_path}` as reconcile-scope.md §1c left it (in a "
                  "read-only run, its copy in `{run_dir}`)",
                  'phase: "detect-changes:category-d"', "`tracked_code[]`", "`out_of_scope[]`", "`intent_none[]`",
                  "A new file Category A lists too stays a new file",
                  "step 6's report counts each of the three lists from this file, where it shows Category D"):
        assert token in category_d, token
    applied = _slice(_read(REPORT), "### Changes Applied", "### Export Changes")
    assert ("{when step 2 wrote `{run_dir}/new-files.json`: **New scripts and assets:** {the length of its "
            "`new_files[]`} new; set aside:") in applied and "(counted from the lists, never from `stats`)" in applied
    after_pipe = _slice(category_d, "Pass `--brief` as Category A does", "\n")
    assert "On exit 2" in after_pipe and "no JSON, or a helper is missing: HALT with status `blocked`" in after_pipe
    pipe = _fence(category_d, "uv run {detectScriptsAssetsHelper} detect")
    assert '| uv run {newFileDiffHelper} "{provenance_map_path}" [--brief "{brief_path}"]' in pipe
    # the warning is listed where the envelope lists them, which report.md §5b points at (#1194)
    warnings = json.loads(_read(SCHEMA))["properties"]["skf_update"]["properties"]["warnings"]["description"]
    assert "new-files-not-checked" in warnings
    assert "`new-files.json` when step 2 wrote it" in _read(WRITE)
    # run the documented pipe on a 1.0.0-shaped map (no file_entries) and a scoped brief
    source = tmp_path / "src"
    for rel, text in {"pkg/__init__.py": "", "pkg/tools/__init__.py": "", "pkg/tools/t.py": "T = 1\n",
                      "pkg/scripts/run.sh": "#!/bin/bash\n", "scripts/dev.sh": "echo dev\n",
                      "examples/demo.json": "{}\n"}.items():
        (source / rel).parent.mkdir(parents=True, exist_ok=True)
        (source / rel).write_bytes(text.encode("utf-8"))
    provenance = tmp_path / "provenance-map.json"
    provenance.write_bytes(json.dumps({"entries": [{"export_name": "T", "source_file": "pkg/tools/t.py"}]}).encode())
    brief = tmp_path / "skill-brief.yaml"
    brief.write_bytes(b"name: demo\nlanguage: Python\nscope:\n  include:\n  - 'pkg/**'\n")
    values = {"source_root": str(source), "provenance_map_path": str(provenance), "brief_path": str(brief)}
    left, right = pipe.split("|", 1)
    found = subprocess.run([sys.executable, str(DETECT_SCRIPTS_ASSETS),
                            *_call_args(left, "detectScriptsAssetsHelper", values)],
                           capture_output=True, text=True, check=True)
    result = subprocess.run([sys.executable, str(NEW_FILE_DIFF), *_call_args(right, "newFileDiffHelper", values)],
                            input=found.stdout, capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stderr
    out = json.loads(result.stdout)
    assert out["new_files"] == [{"source_file": "pkg/scripts/run.sh", "kind": "script"}]
    assert out["out_of_scope"] == ["examples/demo.json", "scripts/dev.sh"]
    assert out["already_tracked"] == [] and out["tracked_code"] == []  # pkg/tools/t.py is a module, not detected


def test_category_b_reads_the_baseline_gaps(tmp_path, capsys):
    """#687: Category B step 1 lists, at every tier, the map entries the runner left out that their modified file
    still declares, through skf-build-change-manifest.py baseline-gaps (a verifier that cannot load halts), and
    step 2 reads them by eye with update-skill's fields, so step 3's diff reports no false DELETED_EXPORT."""
    detect = _read(DETECT)
    assert "Category B's `baseline-gaps`" in _comment_before(_frontmatter(detect), "buildChangeManifestHelper")
    category_b = _slice(detect, "**Category B: export-level changes.**", "**Category C")
    step_1 = _slice(category_b, "1. **The recipe runner.**", "2. **What the recipes do not record.**")
    for token in ("Then, at every tier (in degraded mode there is no map: skip it)",
                  "a dunder such as `__version__` or another Python or Rust underscore name",
                  "or a class member (`App.update`), and step 3's diff would read each as a deleted export",
                  "a member by its own class or one of the file it extends",
                  "or a member the file neither declares nor proves gone), which step 2 reads by eye, or that the file "
                  "may still have (`passed_on`: its line). A member in neither list is gone.",
                  "a `skf-verify-provenance-completeness.py` beside it that cannot be loaded",
                  'phase: "detect-changes:category-b"', "Never add a gap or drop one by eye",
                  '"unchecked": [{name, file, export_type}]', "which step 2 reads by eye"):
        assert token in step_1, token
    assert "Never pick these names by eye" not in step_1
    call = _fence(step_1, "uv run {buildChangeManifestHelper} baseline-gaps")
    for token in ('--provenance-map "{provenance_map_path}"', '--extraction "{run_dir}/extraction.json"',
                  '--files "{run_dir}/category-a.json"', '--source-root "{source_root}"',
                  '-o "{run_dir}/baseline-gaps.json"'):
        assert token in call, token
    workers = _slice(detect, "2. **What the recipes do not record.**", "\n")
    for token in ("a name `{run_dir}/baseline-gaps.json` lists in `gaps[]`, a form Known Limitation #11",
                  "Record a baseline gap at its `file` and `line` (`source_line`), with, as `export_type`, its "
                  "`export_type` while the declaration there still has that kind, else the kind it has now",
                  "`params` and `return_type` as the declaration writes them, null when it has none",
                  "leave out a member's receiver (`self`, `cls`, `this`) unless the entry's `params` in `{provenance_map_path}` hold it",
                  "A class member counts when its own class or one it extends declares it, here or in the file that "
                  "class is imported from (open it; start from the file the map cites for the class when this one does "
                  "not name it), never when only an unrelated class does: record it at the entry's own "
                  "recorded file, at the line that declares it or, when another file does, names its class, with the kind, "
                  "`params` and `return_type` of the member's own declaration, wherever it is: only `source_file` and "
                  "`source_line` stay with the entry",
                  "For each `unchecked[]` entry, read its file by eye and record it the same way, at the line that "
                  "declares it, only when the file still declares it; record one with `passed_on` at that `line` with "
                  "the entry's own `export_type`, `params` and `return_type`",
                  "Record each name and file once: when a file read by eye whole (at Quick tier, or when the runner "
                  "could not run or left the file unread) holds a name a gap or an `unchecked[]` entry lists, that "
                  "read's record stands and the gap adds none"):
        assert token in workers, token
    assert "a map entry `{run_dir}/baseline-gaps.json` lists" in _read(RE_EXTRACT)
    # run the documented call: __version__ is still declared, gone() is not
    source = tmp_path / "src"
    (source / "pkg").mkdir(parents=True)
    (source / "pkg" / "__init__.py").write_bytes(b"__version__ = '2'\n\n\ndef run():\n    pass\n")
    provenance = tmp_path / "provenance-map.json"
    provenance.write_bytes(json.dumps({"entries": [
        {"export_name": "__version__", "export_type": "variable", "source_file": "pkg/__init__.py", "source_line": 1},
        {"export_name": "run", "export_type": "function", "source_file": "pkg/__init__.py", "source_line": 4},
        {"export_name": "gone", "export_type": "function", "source_file": "pkg/__init__.py",
         "source_line": 9}]}).encode("utf-8"))
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    (run_dir / "extraction.json").write_bytes(json.dumps({"exports": [
        {"export_name": "run", "export_type": "function", "source_file": "pkg/__init__.py",
         "source_line": 4}]}).encode("utf-8"))
    (run_dir / "modified-files.json").write_bytes(json.dumps(["pkg/__init__.py"]).encode("utf-8"))
    (run_dir / "category-a.json").write_bytes(json.dumps(
        {"category_a": {"modified": ["pkg/__init__.py"], "added": [], "deleted": []}, "moved_files": []}).encode("utf-8"))
    manifest = _module(BUILD_MANIFEST, "skf_build_change_manifest_baseline_gaps")
    values = {"provenance_map_path": str(provenance), "run_dir": str(run_dir), "source_root": str(source)}
    assert manifest.main(_call_args(call, "buildChangeManifestHelper", values)) == 0
    assert json.loads(capsys.readouterr().out)["gaps"] == 1
    gaps = json.loads((run_dir / "baseline-gaps.json").read_text(encoding="utf-8"))
    assert gaps == {"gaps": [{"name": "__version__", "file": "pkg/__init__.py", "line": 1, "entry": None,
                              "export_type": "variable"}], "unchecked": []}
    # Quick tier: the runner wrote {"exports": []}, so the gaps list both names, and the file read by eye whole yields
    # them too; step 2's rule writes one record per name and file, the read's, and the diff reports only `gone`
    (run_dir / "extraction.json").write_bytes(b'{"exports": []}')
    assert manifest.main(_call_args(call, "buildChangeManifestHelper", values)) == 0
    capsys.readouterr()
    gaps = json.loads((run_dir / "baseline-gaps.json").read_text(encoding="utf-8"))["gaps"]
    assert [g["name"] for g in gaps] == ["__version__", "run"]
    read = [{"export_name": "__version__", "export_type": "variable", "source_file": "pkg/__init__.py",
             "source_line": 1, "params": None, "return_type": None, "confidence": "T1-low",
             "extraction_method": "source-read", "signature": "__version__ = '2'"},
            {"export_name": "run", "export_type": "function", "source_file": "pkg/__init__.py", "source_line": 4,
             "params": [], "return_type": None, "confidence": "T1-low", "extraction_method": "source-read",
             "signature": "def run():"}]
    from_gaps = [{"export_name": g["name"], "export_type": g["export_type"], "source_file": g["file"],
                  "source_line": g["line"], "params": None, "return_type": None, "confidence": "T1-low",
                  "extraction_method": "source-read"} for g in gaps]
    details: dict = {}
    for record in read + from_gaps:  # the read first: its record stands, and a gap of the same pair adds none
        details.setdefault((record["export_name"], record["source_file"]), record)
    written = {"exports": list(details.values())}
    (run_dir / "export-details.json").write_bytes(json.dumps(written).encode("utf-8"))
    pairs = [(e["export_name"], e["source_file"]) for e in written["exports"]]
    assert len(pairs) == len(set(pairs)) == 2 and written["exports"] == read
    diff_call = _fence(category_b, "uv run {structuralDiffHelper}")
    diff_module = _module(STRUCTURAL_DIFF, "skf_structural_diff_baseline_gaps")
    assert diff_module.main(_call_args(diff_call, "structuralDiffHelper", values)) == 1
    capsys.readouterr()
    diff = json.loads((run_dir / "category-b-diff.json").read_text(encoding="utf-8"))
    assert [r["name"] for r in diff["removed"]] == ["gone"] and diff["added"] == []


# --------------------------------------------------------------------------
# Run state: dry-run in every mode, the snapshot and rollback, the emitter at
# every halt, deferred headless skips, the skill-name input, the terminal
# sequence (#585, #587, #593, #594 update parts, and their handoffs)
# --------------------------------------------------------------------------

EMITTER = SRC / "bmod-skf" / "scripts" / "skf-emit-result-envelope.py"
RUN_STATE = SRC / "bmod-skf" / "scripts" / "skf-update-run-state.py"
DETECT_DOCS = SRC / "bmod-skf" / "scripts" / "skf-detect-docs.py"
CUSTOMIZE = UPDATE / "customize.toml"


def _cmd_args(call: str, helper: str, values: dict, keep: tuple = ()) -> list[str]:
    """A documented call's arguments, cut at its first redirection or heredoc, with the `[--flag ...]` groups
    `keep` names, filled in."""
    call = re.split(r"\s(?:<<|<|>)\s?", call.replace("\\\n", " "), maxsplit=1)[0]
    kept = re.sub(r"\[(--[^\]]*)\]", lambda m: m.group(1) if re.split("[ =]", m.group(1))[0] in keep else "", call)
    return _argv(kept, helper, values)


def _heredoc(call_block: str) -> str:
    """The body of the `<<'SKF_JSON'` heredoc in a fenced block, its indentation in a list item stripped."""
    match = re.search(r"<<'SKF_JSON'\n(.*?)\n[ \t]*SKF_JSON", call_block, re.S)
    assert match, "no SKF_JSON heredoc"
    return "\n".join(line.strip() for line in match.group(1).splitlines())


def _sample(template: str) -> dict:
    """A heredoc's JSON template with its `<...>` placeholders filled by sample values."""
    text = re.sub(r'"<[^>"]*>"', '"x"', template)
    text = re.sub(r"\[<[^>\]]*>\]", "[]", text)
    text = re.sub(r"<[^<>]*>", "1", text)
    for brace in re.findall(r'"\{[a-z_]+\}"', text):
        text = text.replace(brace, '"lib"')
    return json.loads(text)


def _emit(argv: list[str], payload: dict) -> tuple[int, str, str]:
    proc = subprocess.run([sys.executable, str(EMITTER), *argv], input=json.dumps(payload), capture_output=True,
                          encoding="utf-8")
    return proc.returncode, proc.stdout, proc.stderr


def test_every_route_out_of_step_3_honours_dry_run():
    """--dry-run writes nothing in any mode: gap-driven and docs-only leave step 3 through §6 too (#587)."""
    text = _read(RE_EXTRACT)
    assert "proceed directly to the merge step (section 5 or equivalent)" not in text
    docs_only = _slice(text, "### 1. Check for Docs-Only Mode", "### 1b.")
    for token in ("Re-fetch each URL in `changed_urls` of `{run_dir}/change-manifest.json`",
                  "`{run_dir}/reextract-records.json`", '{"mode": "docs-only", "changed_urls":',
                  "then go straight to §6 (Route to Next Step), whose `dry_run_mode` branch holds for a docs-only "
                  "skill too: a docs-only `--dry-run` never loads merge.md"):
        assert token in docs_only, token
    six = _slice(text, "### 6. Route to Next Step", "\n- **Otherwise**")
    assert "Every route out of this step comes here, the docs-only one (§1) included" in six
    # a gap-driven run leaves from gap-spot-check.md §5, whose dry-run branch loads the report (#600 architecture-4)
    assert "(report.md, NOT `{nextStepFile}`)" in _slice(_read(GAP_CHECK), "### 5.", "\n- **Otherwise**")
    # the read-only modes write no brief: the brief §1b and §1c amend is the run folder's copy, and rule R1 writes
    # nothing before step 4 (W1 handoff: read-only modes write the skill brief)
    detect = _read(DETECT)
    scope = _read(RECONCILE)
    brief = _slice(scope, "**The brief this run reads.**", "\n")
    for token in ("copy it to `{run_dir}/skill-brief.yaml` and bind `{brief_path}` to the copy",
                  "the brief itself stays as it was", "`proposed-amendment: {action} {path} ({category}); not written:"):
        assert token in brief, token
    # step 2 reads the copy reconcile-scope.md made (#1196)
    assert ("Bind `{brief_path}` ← `{run_dir}/skill-brief.yaml` when that copy exists (reconcile-scope.md makes it "
            "in a read-only run), else `{forge_data_folder}/{skill_name}/skill-brief.yaml`.") in detect
    for section in ("### 1b.", "### 1c."):
        body = _slice(scope, section, "**Record for evidence report:**")
        assert "{forge_data_folder}/{skill_name}/skill-brief.yaml" not in body, section
        assert "{brief_path}" in body, section
    # §1b's decision protocol, which §1c follows, writes every amendment to `{brief_path}` (#600 leanness-7)
    assert "Each decision goes to `{brief_path}` (the run folder's copy in a read-only mode) at once, in one call" in \
        _slice(scope, "### 1b.", "### 1c.")
    assert "`--brief \"{brief_path}\"`" in detect or '--brief "{brief_path}"' in detect
    for path in (REPORT,):
        for section in ("### 1a.", "### 1b."):
            assert "**Proposed skill brief amendments (not written):**" in _slice(_read(path), section, "→ Load"), section


def test_a_halt_after_the_first_gap_driven_write_restores_the_package(tmp_path):
    """merge §6b snapshots before its first in-place write; a later halt's rollback restores it; write §10's finish
    closes the window (#587: a gap-driven halt after merge restores the package from its snapshot)."""
    merge, write = _read(MERGE_WRITE), _read(VERIFY)
    # SKILL.md binds the helper at activation, and every step file names the same script for a binding a
    # compaction dropped (#1116), so every halt reaches it
    assert _skill_binding("runStateHelper") == _module_path("skf-update-run-state.py")
    for path in STEP_FILES:
        assert yaml.safe_load(_frontmatter(_read(path)))["runStateHelper"] == \
            _module_path("skf-update-run-state.py"), path.name
    record = _slice(merge, "**Record what this run writes**", "**Create the version folder**")
    begin = _fence(record, "--mode in-place")
    # every step file's halt runs the same call; its rollback undoes the repair
    filled = {"run_dir": "D", "source_tree": "T", "forge_data_folder": "F", "skill_name": "lib", "lock_owner": "o"}
    calls = {path.name: _cmd_args(_fence(_halt_procedure(path), HALT_CALL), "runStateHelper", filled,
                                  keep=("--tree", "--lock", "--emit")) for path in STEP_FILES}
    # init.md, gap-driven.md and gap-spot-check.md pass no --tree: a repair reads no private source tree
    # (load-baseline.md §6 skips §6b), and init.md halts before §6b binds one (#1196)
    untreed = [calls.pop(path.name) for path in NO_TREE_STEPS]
    assert len({tuple(call) for call in calls.values()}) == 1, calls
    for call in untreed:
        assert "--tree" not in call and call == [arg for arg in calls[LOAD_BASELINE.name] if arg not in ("--tree", "T")]
    rollback = _fence(_halt_procedure(WRITE), HALT_CALL)
    finish = re.search(r"`(uv run \{runStateHelper\} finish [^`]*)`", _slice(write, "### 10. Close the Rollback Window",
                                                                           "### 11.")).group(1)
    in_place = _slice(merge, "**Write the merged files in place**", "**Do NOT write here:**")
    assert in_place.index("rescopes' brief amendments") < in_place.index('manual-verify "{run_dir}/SKILL.md"') < \
        in_place.index("Copy `{run_dir}/SKILL.md` to `{skill_package}/SKILL.md`")
    assert merge.index("**Record what this run writes**") < merge.index("**Write the merged files in place**")
    package = tmp_path / "skills" / "lib" / "1.0.0" / "lib"
    forge = tmp_path / "forge data"
    forge_version = forge / "lib" / "1.0.0"
    for path, body in ((package / "SKILL.md", b"# lib\n\n<!-- [MANUAL:notes] -->\nmine\n<!-- [/MANUAL:notes] -->\n"),
                       (package / "metadata.json", b'{"name": "lib"}\n'), (package / "references" / "api.md", b"api\n"),
                       (forge_version / "provenance-map.json", b'{"entries": []}\n'),
                       (forge / "lib" / "skill-brief.yaml", b"scope:\n  exclude: []\n")):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body)
    run_dir = tmp_path / "run" / "skf-update-skill-a1B2c3D4"
    run_dir.mkdir(parents=True)
    before = {p: p.read_bytes() for p in (package / "SKILL.md", package / "references" / "api.md",
                                          forge_version / "provenance-map.json", forge / "lib" / "skill-brief.yaml")}
    values = {"run_dir": str(run_dir), "skill_package": str(package), "forge_version": str(forge_version),
              "forge_data_folder": str(forge), "skill_name": "lib"}
    state = _module(RUN_STATE, "skf_update_run_state_prose")
    assert state.main(_cmd_args(begin, "runStateHelper", values)) == 0
    # the repair writes the brief, SKILL.md, a reference, the map and a new evidence report, then a check halts
    (forge / "lib" / "skill-brief.yaml").write_bytes(b"scope:\n  exclude: [pkg/x.py]\n")
    (package / "SKILL.md").write_bytes(b"# lib\n\nrepaired, [MANUAL] lost\n")
    (package / "references" / "api.md").write_bytes(b"api fixed\n")
    (forge_version / "provenance-map.json").write_bytes(b'{"entries": [{"export_name": "x"}]}\n')
    (forge_version / "evidence-report.md").write_bytes(b"## Update Operation\n")
    assert state.main(_cmd_args(rollback, "runStateHelper", values)) == 0
    assert {p: p.read_bytes() for p in before} == before and not (forge_version / "evidence-report.md").exists()
    # a run that passed every check closes the window: a later rollback undoes nothing
    run2 = tmp_path / "run" / "skf-update-skill-e5F6g7H8"
    run2.mkdir()
    values2 = {**values, "run_dir": str(run2)}
    assert state.main(_cmd_args(begin, "runStateHelper", values2)) == 0
    (package / "SKILL.md").write_bytes(b"repaired and verified\n")
    assert state.main(_cmd_args(finish, "runStateHelper", values2)) == 0
    assert state.main(_cmd_args(rollback, "runStateHelper", values2)) == 0
    assert (package / "SKILL.md").read_bytes() == b"repaired and verified\n"
    assert not (run2 / "snapshot").exists()


def test_an_interrupted_update_is_cleaned_up_by_the_next_one(tmp_path, capsys):
    """init §1b takes over a stale lock and undoes what its run left, found by the run id in the lock's owner
    (#587: clean an interrupted run at init with the run-lock stale rule, not with a late version-exists halt)."""
    calls = _lock_calls()
    guard = _slice(_read(INIT), "### 1b. Concurrency Guard", "### 2.")
    cleanup = _fence(_slice(guard, "**Clean up an interrupted update.**", "**Release contract:**"),
                     "uv run {runStateHelper} rollback")
    # the helper finds the run folder from the owner: no run id parsed or path built by hand
    for token in ('--run-root "{project-root}/_bmad-output/.skf-run"', "--owner '{stale_replaced.held_by}'",
                  "--skill '{skill_name}'", "--remove-run-dir"):
        assert token in cleanup, token
    assert "<its run id>" not in cleanup
    record = _slice(_read(MERGE_WRITE), "**Record what this run writes**", "**Create the version folder**")
    begin = _fence(record, "--mode new-version")
    lock_module = _module(RUN_LOCK_HELPER, "skf_run_lock_interrupted")
    state = _module(RUN_STATE, "skf_update_run_state_interrupted")
    root = tmp_path / "project"
    forge, skills = root / "forge", root / "skills"
    (skills / "lib" / "1.0.0" / "lib").mkdir(parents=True)
    base = {"forge_data_folder": str(forge), "skill_name": "lib"}
    # run A took the lock, recorded its new version, created it, and died
    code, a = _lock_main(lock_module, calls["acquire"], {**base, "run_id": "a1B2c3D4"}, capsys)
    assert code == 0
    run_a = root / "_bmad-output" / ".skf-run" / "skf-update-skill-a1B2c3D4"
    run_a.mkdir(parents=True)
    values = {**base, "run_dir": str(run_a), "skill_group": str(skills / "lib"), "new_version": "1.0.1"}
    assert state.main(_cmd_args(begin, "runStateHelper", values)) == 0
    capsys.readouterr()
    (skills / "lib" / "1.0.1" / "lib").mkdir(parents=True)
    (forge / "lib" / "1.0.1").mkdir(parents=True)
    lock = forge / "lib" / ".skf-update.lock"
    held = json.loads(lock.read_bytes())
    lock.write_bytes((json.dumps({**held, "acquired_at": "2020-01-01T00:00:00Z"}) + "\n").encode("utf-8"))
    # run B replaces the stale lock, reads A's run id from its owner and undoes what A left
    code, b = _lock_main(lock_module, calls["acquire"], {**base, "run_id": "e5F6g7H8"}, capsys)
    assert code == 0 and b["stale_replaced"]["held_by"] == "update-skill:lib:a1B2c3D4"
    values = {"project-root": str(root), "stale_replaced.held_by": b["stale_replaced"]["held_by"],
              "skill_name": "lib"}
    assert state.main(_cmd_args(cleanup, "runStateHelper", values)) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["status"] == "rolled-back" and out["run_dir_removed"] is True
    assert not (skills / "lib" / "1.0.1").exists() and not (forge / "lib" / "1.0.1").exists()
    assert (skills / "lib" / "1.0.0" / "lib").is_dir() and not run_a.exists()
    # an owner of another skill, or an older SKF's owner with no run id, names no run folder: nothing changes
    for owner in ("update-skill:other:a1B2c3D4", "update-skill:lib"):
        assert state.main(_cmd_args(cleanup, "runStateHelper", {**values, "stale_replaced.held_by": owner})) == 0
        assert json.loads(capsys.readouterr().out)["status"] == "no-run-folder", owner


def _halt_sites() -> tuple[set, set]:
    """Every status and error.phase the update-skill step files name at a HALT."""
    statuses, phases = set(), set()
    for path in (SKILL, *STEP_FILES):
        text = _read(path)
        statuses |= set(re.findall(r'(?:halt procedure: |halt procedure takes |halt procedure with )`status: '
                                   r'"([a-z-]+)"`', text))
        statuses |= set(re.findall(r"HALT[^`\n]{0,40}with status `([a-z-]+)`", text))
        statuses |= set(re.findall(r'"status": "([a-z-]+)", "phase"', text))
        phases |= set(re.findall(r'phase: "([a-z-]+:[a-z-]+)"', text)) | set(re.findall(r'"phase": "([a-z-]+:[a-z-]+)"', text))
    return statuses, phases


def test_every_halt_line_validates_against_the_schema(tmp_path):
    """Each halt prints its line through the shared emitter, with the skf_update wrapper, and every status and
    phase a halt names validates (#593: about 17 halt sites, the concurrency halt included)."""
    statuses, phases = _halt_sites()
    enum = json.loads(_read(SCHEMA))["properties"]["skf_update"]["properties"]["status"]["enum"]
    assert statuses - {"success", "no-changes", "detect-only", "dry-run"} <= set(enum), statuses - set(enum)
    for expected in ("init:skill-name", "init:concurrency-guard", "init:stack-skill-guard", "init:validate-artifacts",
                     "init:forge-tier", "init:source-tree", "detect-changes:doc-hashes", "detect-changes:category-c",
                     "re-extract:workspace-drift", "re-extract:rescope", "merge:verify-manual-integrity",
                     "merge:snapshot", "merge:manual-plan", "write:provenance-map", "write:active-symlink",
                     "init:test-report"):
        assert expected in phases, expected
    assert len(phases) >= 17
    for path in (SKILL, *STEP_FILES):
        text = _read(path)
        for gone in ("emit the halt envelope per SKILL.md", "emit `SKF_UPDATE_RESULT_JSON` with", "top-level `status`"):
            assert gone not in text, (path.name, gone)
    run_dir = tmp_path / "skf-update-skill-a1B2c3D4"
    run_dir.mkdir()
    state = _module(RUN_STATE, "skf_update_run_state_halt_lines")
    for path in STEP_FILES:
        procedure = _halt_procedure(path)
        block = _fence(procedure, HALT_CALL)
        template = _sample(_heredoc(block))
        assert {"status", "phase", "path", "reason", "skill_name", "version", "previous_version",
                "update_mode"} <= set(template), path.name
        # the documented call, headless, prints the line through the shared emitter
        argv = _cmd_args(block, "runStateHelper", {"run_dir": str(run_dir)}, keep=("--emit",))
        # a stage split out of a step halts under that step's prefix (#1196)
        payload = {**template, "status": "blocked", "phase": f"{HALT_PHASE[path]}:x", "reason": "r", "path": "a/b",
                   "skill_name": "lib", "version": "1.0.0", "previous_version": "1.0.0", "update_mode": "normal"}
        proc = subprocess.run([sys.executable, str(RUN_STATE), *argv], input=json.dumps(payload),
                              capture_output=True, encoding="utf-8")
        assert proc.returncode == 0, (path.name, proc.stderr)
        summary, line = proc.stdout.splitlines()
        assert json.loads(summary)["emitted"] is True
        assert json.loads(line.split("SKF_UPDATE_RESULT_JSON: ", 1)[1])["skf_update"]["error"]["phase"] == \
            f"{HALT_PHASE[path]}:x"
        # every status and phase a halt of this step names validates, as the helper hands it to the emitter
        for phase in sorted(p for p in phases if p.startswith(HALT_PHASE[path] + ":")):
            payload = {**payload, "status": "halted-for-write-failure" if phase.startswith("merge:new") else "blocked",
                       "phase": phase}
            if path == WRITE:
                payload["files_written"] = []
            code, out, err = state.emit_halt(run_dir, payload, ["run-lock-not-released: a/b"])
            assert code == 0, (path.name, phase, err)
            line = json.loads(out.split("SKF_UPDATE_RESULT_JSON: ", 1)[1])
            assert line["skf_update"]["error"]["phase"] == phase and "status" not in line
            assert "run-lock-not-released: a/b" in line["skf_update"]["warnings"]
    # the first halt can fire before the run folder exists: SKILL.md's line has no --run-dir
    activation = _slice(_read(SKILL), "3. **Resolve the shared helpers and create the run folder**",
                        "4. **Resolve workflow")
    block = _fence(activation, "emit-halt")
    code, out, err = _emit(_cmd_args(block, "emitEnvelopeHelper", {}), json.loads(_heredoc(block).replace(
        "{project-root}", "/p").replace("<which helper is missing, or that stderr line>", "No space left on device")))
    assert code == 0 and json.loads(out.split(": ", 1)[1])["skf_update"]["status"] == "blocked", err


def test_headless_skips_are_deferred_for_a_person(tmp_path):
    """A headless run records an out-of-scope document or path as deferred-headless, one decision per path, and the
    next interactive run asks again (#593 item 4; W1 enhancement-1 extends it to §1c)."""
    detect = _read(RECONCILE)
    run_dir = tmp_path / "run"
    # §1b states the decision protocol once; §1c follows it with its own gate and fields (#600 leanness-7)
    one_b = _slice(detect, "### 1b.", "**Record for evidence report:**")
    headless = _slice(one_b, "**GATE [default: defer]**: in headless mode (`{headless_mode}` is true)", "\n5. ")
    assert 'action: "deferred-headless"' in headless and 'action: "skipped"' not in headless
    assert "never records a skip no person chose" in headless
    assert "`amend` skips a deferral the brief already holds" in headless
    assert "Steps 4 and 5 are the decision protocol for a scope candidate, which §1c follows too" in one_b
    one_c = _slice(detect, "### 1c.", "**Record for evidence report:**")
    c_headless = _slice(one_c, "4. **GATE [default: defer]**: in headless mode (`{headless_mode}` is true)", "\n5. ")
    for token in ("defer each candidate as §1b step 4 does", "the gate `detect-changes.scope-expansion`",
                  "must never silently expand scope"):
        assert token in c_headless, token
    assert "uv run {emitEnvelopeHelper} record" not in one_c and "[U] Update:** HALT" not in one_c
    differences = _slice(one_c, "5. **Apply decision** as §1b step 5 does", "6. **Summary:**")
    for token in ('`category: "scope-expansion"`', "`evidence: {evidence string}` in place of `heuristic`",
                  "adds no `promoted_docs_new[]` entry", 'halts with `phase: "detect-changes:scope-reconciliation"`'):
        assert token in differences, token
    block = _fence(headless, "uv run {emitEnvelopeHelper} record")
    decision = _sample(_heredoc(block))
    assert (decision["gate"], decision["default_action"], decision["taken_action"]) == (
        "detect-changes.promoted-doc-prompt", "S", "deferred-headless")
    argv = _cmd_args(block, "emitEnvelopeHelper", {"run_dir": str(run_dir)})
    for gate in ("detect-changes.promoted-doc-prompt", "detect-changes.scope-expansion"):
        for candidate in ("docs/AGENTS.md", "llms.txt"):
            code, _out, err = _emit(argv, {**decision, "gate": gate, "evidence": {"path": candidate}})
            assert code == 0, err
    lines = (run_dir / "headless-decisions.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 4  # one per path, never collapsed
    one_c = _slice(detect, "### 1c.", "This step auto-proceeds")
    assert "A `prior_action` of `deferred-headless` marks a path a headless run deferred" in one_c
    # the dispatch helper reads both the deferral and the legacy headless skip as unresolved
    forge = tmp_path / "forge"
    (forge / "lib" / "1.0.0").mkdir(parents=True)
    (forge / "lib" / "1.0.0" / "drift-report-1.md").write_bytes(
        b"---\nstepsCompleted: ['init', 'report']\n---\n"
        b"# Drift\n\n## Out-of-Scope Observations\n- `plugins/**` - 2 exports\n- `extras/**` - 1 export\n")
    brief = forge / "lib" / "skill-brief.yaml"
    brief.write_bytes(yaml.safe_dump({"scope": {"amendments": [
        {"action": "deferred-headless", "category": "scope-expansion", "path": "plugins/**"},
        {"action": "skipped", "category": "scope-expansion", "path": "extras/**",
         "reason": "headless: no user to prompt"}]}}).encode("utf-8"))
    call = _fence(_slice(detect, "### 1c.", "This step auto-proceeds"), "uv run {provenanceGapDispatchHelper} dispatch")
    code, out = _run_script(SRC / "bmod-skf" / "scripts" / "skf-provenance-gap-dispatch.py", _cmd_args(
        call, "provenanceGapDispatchHelper", {"skill_name": "lib", "baseline_version": "1.0.0",
                                              "forge_data_folder": str(forge), "brief_path": str(brief),
                                              "run_dir": str(run_dir)}))
    assert code == 0 and {(c["status"], c["prior_action"]) for c in out["classified"]} == {
        ("unresolved", "deferred-headless")}
    assert out["covered_amendments"] is None  # no include takes them: nothing to record


def test_scope_reconciliation_skips_a_skill_with_no_brief(tmp_path):
    """A skill built without a brief (a quick skill) skips §1c as it skips §1b's mirror: the dispatch helper exits 1
    on a missing brief, which §1c halts on only for a brief that exists but cannot be read (step 5b gate run 2
    architecture-1)."""
    detect = _read(RECONCILE)
    skips = {}
    for section, end in (("### 1b.", "### 1c."), ("### 1c.", "This step auto-proceeds")):
        skips[section] = _slice(_slice(detect, section, end), "**Skip this section entirely if:**", "**Procedure")
    for section, label in (("### 1b.", "Authoritative files mirror"), ("### 1c.", "Scope reconciliation")):
        assert ("`{brief_path}` does not exist (a skill built without a brief, such as a quick skill)"
                in skips[section]), section
        assert f'Display `"{label}: skipped (no skill brief)."`' in skips[section], section
    one_c = _slice(detect, "### 1c.", "This step auto-proceeds")
    halt = _slice(one_c, "   On exit 1 (", "\n")
    assert ("a forge folder it cannot read, a brief that exists but cannot be read, a helper beside it that cannot "
            "be loaded, or a `--covered-amendments` file it cannot write") in halt
    # the brief is the halt's path only when it is at fault, never for a helper that cannot be loaded
    assert '`path: "{brief_path}"` only when its stderr names the brief' in halt
    assert "If §1c was skipped entirely (a docs-only skill, no skill brief or no drift report): omit this line" \
        in one_c
    # the helper still refuses a missing brief, so the skip is what keeps a brief-less skill out of that halt
    forge = tmp_path / "forge"
    (forge / "lib").mkdir(parents=True)
    call = _fence(one_c, "uv run {provenanceGapDispatchHelper} dispatch")
    proc = subprocess.run([sys.executable, str(SRC / "bmod-skf" / "scripts" / "skf-provenance-gap-dispatch.py"),
                           *_cmd_args(call, "provenanceGapDispatchHelper", {
                               "skill_name": "lib", "baseline_version": "1.0.0", "forge_data_folder": str(forge),
                               "brief_path": str(forge / "lib" / "skill-brief.yaml"),
                               "run_dir": str(tmp_path / "run")})],
                          capture_output=True, encoding="utf-8")
    assert proc.returncode == 1 and "brief not found" in proc.stderr


def test_scope_reconciliation_reads_only_a_finished_drift_report():
    """Audit Skill's 74533c33 has the dispatch helper take the newest report whose `stepsCompleted` lists `report`;
    #1196 moved §1c to reconcile-scope.md, which states that rule in its step 1 and its `no-report` bullet."""
    one_c = _slice(_read(RECONCILE), "### 1c.", "This step auto-proceeds")
    assert ("(glob, timestamp-DESC sort, latest finished report wins: one whose frontmatter `stepsCompleted` lists "
            "`report`, so the partial report a halted or stopped audit leaves never hides the last finished one)"
            in one_c)
    assert ("- **`no-report`**: no finished drift report under `{forge_data_folder}/{skill_name}/{baseline_version}/` "
            "(a report a halted audit left counts as none).") in one_c
    assert "latest wins)" not in one_c


def test_a_headless_rescope_answer_is_recorded(tmp_path):
    """Rule R1's [D]/[R] gate records each `rescope` a headless run answers, under its own gate id that the
    emitter's schema check accepts, and the Gates row and the report's decision sources name it (step 5b gate
    run 3 architecture-1)."""
    r1 = _slice(_read(GAP), "- **R1: DELETED_EXPORT (rescope).**", "\n- **R2:")
    gate = _slice(r1, "**GATE [default: D]**", "A rescope is honest only if")
    assert "Headless, record one decision for each `rescope` you answer, from `{project-root}`:" in gate
    block = _fence(gate, "uv run {emitEnvelopeHelper} record")
    template = _heredoc(block)
    assert '"taken_action": "<D for false, R for true>"' in template
    decision = _sample(template)
    assert (decision["gate"], decision["default_action"]) == ("gap-driven.rescope", "D")
    assert decision["reason"].startswith("headless: ")
    assert set(decision["evidence"]) == {"gap_id", "export", "remediation"}
    run_dir = tmp_path / "run"
    argv = _cmd_args(block, "emitEnvelopeHelper", {"run_dir": str(run_dir)})
    assert argv[:3] == ["record", "--workflow", "skf-update-skill"]  # the emitter checks the decision's gate
    for taken in ("D", "R"):
        code, _out, err = _emit(argv, {**decision, "taken_action": taken})
        assert code == 0, err
    lines = (run_dir / "headless-decisions.jsonl").read_text(encoding="utf-8").splitlines()
    assert [(d["gate"], d["taken_action"]) for d in map(json.loads, lines)] == [
        ("gap-driven.rescope", "D"), ("gap-driven.rescope", "R")]  # one entry per answer
    code, _out, _err = _emit(argv, {**decision, "gate": "gap-driven.rule-r1"})
    assert code == 1  # a gate id the schema does not list is refused, so the enum and the fence move together
    taken = json.loads(_read(SCHEMA))["properties"]["skf_update"]["properties"]["headless_decisions"]["items"][
        "properties"]["taken_action"]["description"]
    assert "'R' at gap-driven.rescope when gap-driven.md's rule R1 rescopes the export" in taken
    gates = _slice(_read(CONTRACT), "| **Gates** |", "\n")
    assert ("| step 2g (gap-driven): gap-driven.md §1 rule R1's [D]/[R] for each gap whose remediation names "
            "removal (headless: [D], or [R] only when the export is internal or `#[doc(hidden)]`) |") in gates
    # #1194: report.md §5b names no gate: it points at the schema's gate enum, which lists gap-driven.rescope
    assert "with a `gate` from the schema's gate enum (`headless_decisions[].gate`" in _slice(
        _read(REPORT), "- `headless_decisions[]`:", "\n")


def test_a_headless_run_needs_the_skill_name(tmp_path):
    """The invocation's skill answers §1 in either mode; interactive runs pick from a list; headless halts
    input-missing (#594 update part)."""
    skill = _read(SKILL)
    assert "Bind `{requested_skill}` ← the skill name or folder path the invocation passes" in skill
    inputs = _slice(_read(CONTRACT), "| **Inputs** |", "\n")
    assert "a headless run halts `blocked` (`error.phase` `init:skill-name`, `error.reason` starting " \
           "`input-missing`)" in inputs
    one = _slice(_read(INIT), "### 1. Request Skill Path", "**Version-Aware Path Resolution:**")
    for token in ("When `{requested_skill}` is set (SKILL.md On Activation), it answers the question below in either "
                  "mode, and the prompt is not shown", 'run `uv run {skillInventoryHelper} "{skills_output_folder}"`',
                  "each `skills[]` entry whose `skf_skill` is true", "update-skill never guesses a skill",
                  '`phase: "init:skill-name"`', '`reason: "input-missing: a headless run needs the skill\'s name or '
                  'folder path as its argument"`'):
        assert token in one, token
    inventory = _module(INVENTORY_HELPER, "skf_skill_inventory_pick_list")
    skills = tmp_path / "skills folder"
    (skills / "lib" / "1.0.0" / "lib").mkdir(parents=True)
    (skills / "lib" / "1.0.0" / "lib" / "metadata.json").write_bytes(json.dumps(
        {"name": "lib", "version": "1.0.0", "generated_by": "create-skill"}).encode("utf-8"))
    (skills / "theirs").mkdir()
    (skills / "theirs" / "SKILL.md").write_bytes(b"# theirs\n")
    call = re.search(r"`(uv run \{skillInventoryHelper\} \"\{skills_output_folder\}\")`", one).group(1)
    proc = subprocess.run([sys.executable, str(INVENTORY_HELPER), *_cmd_args(call, "skillInventoryHelper", {
        "skills_output_folder": str(skills)})], capture_output=True, encoding="utf-8")
    listed = [s["name"] for s in json.loads(proc.stdout)["skills"] if s["skf_skill"]]
    assert listed == ["lib"]


def _emit_line(five_b: str) -> str:
    """The `emit` call of report.md §5b's fence, whose first line creates the version's forge folder (#907)."""
    fence = _fence(five_b, "uv run {emitEnvelopeHelper} emit --workflow skf-update-skill")
    [line] = [line for line in fence.splitlines() if line.startswith("uv run {emitEnvelopeHelper} emit ")]
    return line


def test_finished_runs_fire_on_complete_and_read_only_runs_do_not(tmp_path):
    """No-change and normal finishes write the result files and fire on_complete; detect-only and dry-run write none
    and fire nothing, and customize.toml says so (#585 update part; W1 determinism-2 and enhancement-4)."""
    hook = _read(CUSTOMIZE)
    for token in ("an update that wrote a version, or a run that found no", "It is not called for --detect-only or "
                  "--dry-run, which write no result", "nor when a run halts"):
        assert token in hook, token
    report = _read(REPORT)
    one = _slice(report, "### 1. Handle No-Change Shortcut", "### 1a.")
    assert 'with `status: "no-changes"` in the payload and `--result-dir "{forge_version}"`' in one
    assert "Then run `{onCompleteCommand}` as §5b says" in one
    for section, status in (("### 1a.", "detect-only"), ("### 1b.", "dry-run")):
        body = _slice(report, section, "→ Load")
        assert f'with `status: "{status}"` and no `--result-dir`' in body and "does not run `{onCompleteCommand}`" \
            in body, section
    five_b = _slice(report, "### 5b. Result Contract", "### 6.")
    for gone in ("Construct the envelope from in-context state", "update-skill-result-{YYYYMMDD-HHmmss}.json` (UTC "
                 "timestamp, resolution to seconds) and a copy"):
        assert gone not in five_b, gone
    emit = _emit_line(five_b)
    payload = _sample(_heredoc(_fence(five_b, 'cat > "{run_dir}/result-context.json"')))
    run_dir = tmp_path / "skf-update-skill-a1B2c3D4"
    run_dir.mkdir()
    forge_version = tmp_path / "forge" / "lib" / "1.0.1"
    forge_version.mkdir(parents=True)
    argv = _cmd_args(emit, "emitEnvelopeHelper", {"run_dir": str(run_dir), "forge_version": str(forge_version)})
    # #902: the Validation Summary's `Security: WARN` row, as §5b maps it, in the line and the contract's summary
    payload = {**payload, "version": "1.0.1", "previous_version": "1.0.0", "update_mode": "normal",
               "security_result": "warn", "files_written": ["SKILL.md", "metadata.json"]}
    payload["result_contract"]["summary"]["security_result"] = "warn"
    code, out, err = _emit(argv, payload)
    assert code == 0, err
    line = json.loads(out.split("SKF_UPDATE_RESULT_JSON: ", 1)[1])["skf_update"]
    assert line["status"] == "success" and line["error"] is None
    latest = json.loads((forge_version / "update-skill-result-latest.json").read_bytes())
    assert latest["summary"]["update_status"] == "success" and latest["run_id"] == "a1B2c3D4"
    assert line["security_result"] == latest["summary"]["security_result"] == "warn"
    assert '{onCompleteCommand} --result-path="{forge_version}/update-skill-result-latest.json"' in five_b
    assert "`--detect-only`, `--dry-run` and a halt never do (customize.toml says so)" in five_b
    # a hook failure is told to the user: the line and the result files are written before the hook runs, and
    # customize.toml no longer promises it in warnings[]
    assert "the line and the result files are written before the hook runs, so they cannot carry its failure" \
        in five_b
    assert "warnings[] but never fail" not in hook and "it does not reach the result" in hook


def test_the_hook_runs_only_when_this_run_wrote_the_latest_copy(tmp_path):
    """#891: the line has no result_path, so §5b reads its warnings[]: any result_file_write_failed entry means this
    run's update-skill-result-latest.json was not written (the emitter stops at the first write that fails), and the
    hook is skipped with a line that says so. An emit that fails twice leaves no result contract and runs no hook.
    With a folder where the copy goes, the documented emit exits 0 and the line names the failed copy."""
    report = _read(REPORT)
    five_b = _slice(report, "### 5b. Result Contract", "### 6.")
    for token in ("When the emitter exits non-zero and no retry applies, or fails again, or `{emitEnvelopeHelper}` "
                  "is missing, this run has no result contract: display its `message` (or that the emitter is "
                  "missing), bind no `{result_envelope_line}` when the run is interactive, when the emitter is "
                  "missing or when the failure line below fails too, and skip the hook as below.",
                  "`result_file_write_failed` (a result file the emitter could not write; the hook then does not run)",
                  "is non-empty, the emitter exited 0 and the line's `warnings[]` hold no entry that starts with "
                  "`result_file_write_failed` (the emitter wrote both result files), invoke it:",
                  "The line has no `result_path`: any `result_file_write_failed` entry means this run's "
                  "`update-skill-result-latest.json` was not written, since the emitter stops at the first write that "
                  "fails.",
                  "An interactive run reads the line for this check without displaying it.",
                  "When `{onCompleteCommand}` is non-empty but the hook does not run, skip it and say why:\n\n"
                  '- The run has no result contract (above): "on_complete skipped: no result contract was written '
                  '({the reason})".\n'
                  '- The line holds such an entry: "on_complete skipped: `update-skill-result-latest.json` was not '
                  'written."\n',
                  "The hook never gets a `-latest` copy this run failed to write."):
        assert token in five_b, token
    assert "invoke it after the emitter wrote both result files" not in five_b
    assert "an earlier run's `-latest` copy" not in five_b
    # the warnings[] field rule lists the entry the hook reads
    [rule] = [line for line in five_b.splitlines() if line.startswith("- `warnings[]`:")]
    assert "`result_file_write_failed`" in rule
    command = '{onCompleteCommand} --result-path="{forge_version}/update-skill-result-latest.json"'
    assert five_b.index("hold no entry that starts with") < five_b.index(command) < five_b.index("on_complete skipped")
    assert "nor when a run halts or did not write its -latest copy." in _read(CUSTOMIZE)
    emit = _emit_line(five_b)
    payload = _sample(_heredoc(_fence(five_b, 'cat > "{run_dir}/result-context.json"')))
    run_dir = tmp_path / "skf-update-skill-a1B2c3D4"
    run_dir.mkdir()
    forge_version = tmp_path / "forge" / "lib" / "1.0.1"
    (forge_version / "update-skill-result-latest.json").mkdir(parents=True)
    argv = _cmd_args(emit, "emitEnvelopeHelper", {"run_dir": str(run_dir), "forge_version": str(forge_version)})
    payload = {**payload, "version": "1.0.1", "previous_version": "1.0.0", "update_mode": "normal",
               "security_result": "pass", "files_written": ["SKILL.md", "metadata.json"]}
    payload["result_contract"]["summary"]["security_result"] = "pass"
    code, out, err = _emit(argv, payload)
    assert code == 0, err
    line = json.loads(out.split("SKF_UPDATE_RESULT_JSON: ", 1)[1])["skf_update"]
    assert line["status"] == "success" and "result_path" not in line and line["security_result"] == "pass"
    failed = [w for w in line["warnings"] if w.startswith("result_file_write_failed")]
    assert len(failed) == 1 and "update-skill-result-latest.json" in failed[0], line["warnings"]
    [per_run] = [p for p in forge_version.iterdir() if p.name != "update-skill-result-latest.json"]
    assert per_run.is_file() and (forge_version / "update-skill-result-latest.json").is_dir()


def test_the_result_line_carries_the_security_row(tmp_path):
    """#902: §5b reads `security_result` from the Validation Summary's Security row verify-publish.md §7 fills,
    maps it to the schema's values and stages it in the payload and its summary; §1, §1a and §1b run no scan, so
    their lines leave it out and still validate, and a value outside the three stops the emitter."""
    report = _read(REPORT)
    five_b = _slice(report, "### 5b. Result Contract", "### 6.")
    assert ("the Validation Summary §3 read for `validation_status` and for `security_result`, the first word of its "
            "`Security` row with `PASS` as `pass`, `WARN` as `warn` and `SKIP` as `skipped`, left out of the payload "
            "and its `summary` when that row is missing or starts with another word; §1, §1a and §1b run no scan and "
            "leave `security_result` out):") in five_b
    template = _heredoc(_fence(five_b, 'cat > "{run_dir}/result-context.json"'))
    assert '"update_mode": "{update_mode}", "security_result": "<pass, warn or skipped>", "files_written": [' in template
    assert '"validation_status": "<passed, warnings or failures>", "security_result": "<pass, warn or skipped>"}' \
        in template
    for section, end in (("### 1. Handle No-Change Shortcut", "### 1a."), ("### 1a.", "### 1b."), ("### 1b.", "### 2.")):
        assert "security_result" not in _slice(report, section, end), section
    # the row §5b reads, and its three words, which map onto the schema's three values
    summary = _slice(_read(WRITE), "### Validation Summary\n", "\n\n")
    assert "\n- Security: {PASS/WARN/SKIP}" in summary
    prop = json.loads(_read(SCHEMA))["properties"]["skf_update"]["properties"]["security_result"]
    assert prop["enum"] == ["pass", "warn", "skipped"]
    assert "PASS as 'pass', WARN as 'warn', SKIP as 'skipped'" in prop["description"]
    assert "Absent on 'no-changes', 'detect-only' and 'dry-run'" in prop["description"]
    emit = _emit_line(five_b)
    base = {**_sample(template), "version": "1.0.0", "previous_version": "1.0.0", "update_mode": "normal"}
    # §1's no-change finish: no scan ran, so neither the line nor the result file carries the field
    no_change = {key: value for key, value in base.items() if key != "security_result"}
    no_change.update(status="no-changes", files_written=[], result_contract={
        "skill": "skf-update-skill", "status": "no-changes", "outputs": [], "summary": {
            "update_status": "no-changes", "exports_affected": 0, "files_modified": 0, "validation_status": "not-run"}})
    for run, payload, expected in (("a1B2c3D4", no_change, 0), ("e5F6g7H8", {**base, "security_result": "SKIP"}, 1)):
        run_dir = tmp_path / f"skf-update-skill-{run}"
        run_dir.mkdir()
        forge_version = tmp_path / run / "1.0.0"
        forge_version.mkdir(parents=True)
        argv = _cmd_args(emit, "emitEnvelopeHelper", {"run_dir": str(run_dir), "forge_version": str(forge_version)})
        code, out, err = _emit(argv, payload)
        assert code == expected, err
        if expected == 0:
            line = json.loads(out.split("SKF_UPDATE_RESULT_JSON: ", 1)[1])["skf_update"]
            assert line["status"] == "no-changes" and "security_result" not in line
            latest = json.loads((forge_version / "update-skill-result-latest.json").read_bytes())
            assert "security_result" not in latest["summary"]
        else:
            assert "security_result" in err


def _hook_runs(code: int, line: dict) -> bool:
    """§5b's hook check: the emitter exited 0 and no warnings[] entry starts with result_file_write_failed."""
    return code == 0 and not any(w.startswith("result_file_write_failed") for w in line["warnings"])


def test_the_result_folder_is_created_before_the_emit(tmp_path):
    """#907: §1's no-change exit emits into `{forge_version}`, which a skill whose provenance map is still flat may
    lack, and into a missing folder the emitter writes no result file and raises no warning, so the hook got a -latest
    path that was not there. §5b's fence creates the folder first, as Verify Stack's does, and a folder that cannot
    be created records the warning that skips the hook."""
    report = _read(REPORT)
    five_b = _slice(report, "### 5b. Result Contract", "### 6.")
    lead = _slice(five_b, "Then, from `{project-root}`, create the version's forge folder", "\n")
    for token in ("and run the emitter with the run folder and that folder",
                  "The emitter writes result files only into a folder that exists, and §1's no-change exit may find "
                  "none when the skill's provenance map is still flat",
                  "a folder that cannot be created leaves a `result_file_write_failed` warning, so the hook does not "
                  "run:"):
        assert token in lead, token
    lines = _fence(five_b, "uv run {emitEnvelopeHelper} emit --workflow skf-update-skill").splitlines()
    assert len(lines) == 2 and lines[1] == _emit_line(five_b)
    mkdir, record = lines[0].split(" || ")
    assert mkdir == 'mkdir -p "{forge_version}"'
    assert record == ('uv run {emitEnvelopeHelper} record --run-dir "{run_dir}" --warning '
                      "'result_file_write_failed: cannot create the version forge folder'")
    # §1's no-change payload, through "as §5b does"
    one = _slice(report, "### 1. Handle No-Change Shortcut", "### 1a.")
    assert 'with `status: "no-changes"` in the payload and `--result-dir "{forge_version}"`' in one
    assert "write its result contract and fire the hook as §5b does" in one
    summary = json.loads(re.search(r"an empty `outputs` and `summary` `(\{[^`]+\})`", one).group(1))
    staged = _sample(_heredoc(_fence(five_b, 'cat > "{run_dir}/result-context.json"')))
    payload = {**staged, "status": "no-changes", "version": "1.0.0", "previous_version": "1.0.0",
               "update_mode": "normal", "files_written": [],
               "result_contract": {**staged["result_contract"], "outputs": [], "summary": summary}}
    payload.pop("security_result", None)  # §1 runs no scan, so its line leaves the field out (#902)
    warning = re.search(r"--warning '([^']+)'", record).group(1)

    def run(name: str, folder) -> tuple[Path, Path, tuple[int, str, str]]:
        run_dir = tmp_path / name / "skf-update-skill-a1B2c3D4"
        run_dir.mkdir(parents=True)
        forge_version = tmp_path / name / "forge" / "lib" / "1.0.0"
        folder(forge_version, run_dir)
        values = {"run_dir": str(run_dir), "forge_version": str(forge_version)}
        return forge_version, run_dir, _emit(_cmd_args(_emit_line(five_b), "emitEnvelopeHelper", values), payload)

    def line_of(out: str) -> dict:
        return json.loads(out.split("SKF_UPDATE_RESULT_JSON: ", 1)[1])["skf_update"]

    # before the fix: into a missing folder the emit exits 0, warns nothing and writes nothing, and the hook ran
    forge_version, _, (code, out, err) = run("absent", lambda forge, run_dir: None)
    assert code == 0, err
    assert line_of(out)["warnings"] == [] and not forge_version.exists()
    assert _hook_runs(code, line_of(out))

    # the folder is missing: mkdir makes it, the emit writes both result files, no warning, and the hook runs
    def created(forge, run_dir):
        forge.mkdir(parents=True, exist_ok=True)

    forge_version, _, (code, out, err) = run("created", created)
    assert code == 0, err
    line = line_of(out)
    assert line["status"] == "no-changes" and line["warnings"] == [] and _hook_runs(code, line)
    names = sorted(p.name for p in forge_version.iterdir())
    assert len(names) == 2 and names[1] == "update-skill-result-latest.json", names
    assert re.fullmatch(r"update-skill-result-\d{8}-\d{6}\.json", names[0]), names
    latest = json.loads((forge_version / "update-skill-result-latest.json").read_bytes())
    assert latest["summary"] == summary

    # the folder exists (merge.md §6b made it): mkdir -p changes nothing, and the emit writes as before
    def existing(forge, run_dir):
        forge.mkdir(parents=True)
        forge.mkdir(parents=True, exist_ok=True)

    forge_version, _, (code, out, err) = run("existing", existing)
    assert code == 0 and _hook_runs(code, line_of(out)), err
    assert (forge_version / "update-skill-result-latest.json").is_file()

    # a file where the folder goes: mkdir fails, the record call leaves one warning, nothing is written, no hook
    def blocked(forge, run_dir):
        forge.parent.mkdir(parents=True)
        forge.write_bytes(b"not a folder\n")
        with pytest.raises(OSError):
            forge.mkdir(parents=True, exist_ok=True)
        proc = subprocess.run([sys.executable, str(EMITTER), *_argv(record, "emitEnvelopeHelper", {
            "run_dir": str(run_dir)})], capture_output=True, encoding="utf-8")
        assert proc.returncode == 0, proc.stderr

    forge_version, _, (code, out, err) = run("blocked", blocked)
    assert code == 0, err
    line = line_of(out)
    assert [w for w in line["warnings"] if w.startswith("result_file_write_failed")] == [warning]
    assert warning == "result_file_write_failed: cannot create the version forge folder"
    assert forge_version.is_file() and sorted(p.name for p in forge_version.parent.iterdir()) == ["1.0.0"]
    assert not _hook_runs(code, line)


def test_a_headless_emit_that_fails_twice_prints_a_failure_line(tmp_path):
    """#908: an emit that fails for good used to bind no `{result_envelope_line}`, so a headless run ended with no
    SKF_UPDATE_RESULT_JSON line and no reason. A headless run whose emitter exists now prints a
    halted-for-write-failure line through emit-halt, with no --result-dir, binds it, skips the hook and goes on to
    §6, undoing nothing; an interactive run, a missing emitter or a failure line that fails too still bind none."""
    report = _read(REPORT)
    five_b = _slice(report, "### 5b. Result Contract", "### 6.")
    assert five_b.count("In `{headless_mode}`, ") == 1
    narrowed = ("bind no `{result_envelope_line}` when the run is interactive, when the emitter is missing or when "
                "the failure line below fails too, and skip the hook as below.")
    lead = ("A headless run whose emitter exists then prints a failure line in place of the result line, so a "
            "pipeline learns why the run has none.")
    assert five_b.index(narrowed) < five_b.index(lead) < five_b.index("- `status`:")
    paragraph = _slice(five_b, lead, "\n")
    for token in ("From `{project-root}`, run `emit-halt` with the values staged in `{run_dir}/result-context.json`",
                  "with no `--result-dir` (with one, `emit-halt` would overwrite `update-skill-result-latest.json`)"):
        assert token in paragraph, token
    halt = _fence(five_b, "uv run {emitEnvelopeHelper} emit-halt")
    assert halt.startswith('uv run {emitEnvelopeHelper} emit-halt --workflow skf-update-skill --run-dir "{run_dir}" '
                           "<<'SKF_JSON'\n")
    assert "--result-dir" not in halt and _unquoted_placeholders(halt, "emitEnvelopeHelper") == []
    after = _slice(five_b, "Leave `files_written` out when the emitter's message names it", "\n")
    for token in ("(the line then holds `[]`)", "as init.md's halt procedure does: escape `\"` and `\\`, and write "
                  "every path with `/`", "Bind `{result_envelope_line}` to the line it prints and do not display it "
                  "here: the shared health check displays it as the run's last line.",
                  "When it exits non-zero or prints no line, bind nothing.",
                  "skip the hook with the no-result-contract line below, then go on to §6.",
                  "The failure line undoes nothing: what this run wrote stays in place."):
        assert token in after, token
    # the hook's own skip lines, which the failure line reuses, are unchanged and come after the hook command
    assert "on_complete skipped" not in _slice(five_b, lead, "**Post-finalization hook.**")
    # the field rules name the failure line
    status_rule = _slice(five_b, "- `status`:", "\n")
    assert ('the failure line above prints `"halted-for-write-failure"` at `error.phase` `report:result-contract`'
            in status_rule)
    error_rule = _slice(five_b, "- `error`:", "\n")
    assert ('null on every exit this step prints except the failure line above, which carries '
            '`{phase: "report:result-contract", path, reason}`') in error_rule
    # the schema, the Headless row and the docs say so; the enum and the properties are unchanged
    status = json.loads(_read(SCHEMA))["properties"]["skf_update"]["properties"]["status"]
    assert ("and a verify-publish.md §8/§8a active-link failure, and a headless result contract report.md §5b could "
            "not write "
            "(error.phase 'report:result-contract', printed after the run's last write, so nothing is undone), "
            "concurrent-run when") in status["description"]
    assert status["enum"] == STATUS_ENUM
    sentence = ("A headless run whose emitter refused its result line for good ends on a `halted-for-write-failure` "
                "line instead, with `error.phase` `report:result-contract` and an `error.reason` that starts "
                "`result-contract-not-written`, and nothing it wrote is undone.")
    row = _slice(_read(CONTRACT), "| **Headless** |", "\n")
    assert sentence in row and "at step 6 or at a HALT" in row
    docs = _slice(_slice(_read(REPO_ROOT / "docs" / "workflows.md"), "### Update Skill (US)", "**Agent:**"),
                  "**Headless:**", "\n")
    assert sentence in docs

    run_dir = tmp_path / "skf-update-skill-a1B2c3D4"
    run_dir.mkdir()
    forge_version = tmp_path / "forge" / "lib" / "1.0.1"
    forge_version.mkdir(parents=True)
    values = {"run_dir": str(run_dir), "forge_version": str(forge_version)}
    staged = {**_sample(_heredoc(_fence(five_b, 'cat > "{run_dir}/result-context.json"'))), "version": "1.0.1",
              "previous_version": "1.0.0", "update_mode": "normal", "files_written": ["SKILL.md", "metadata.json"]}
    # the emit fails for good: exit 1, no line, no result file
    code, out, err = _emit(_cmd_args(_emit_line(five_b), "emitEnvelopeHelper", values), {**staged,
                                                                                         "status": "succeeded"})
    assert code == 1 and out == "", out
    message = json.loads(err)["message"]
    assert list(forge_version.iterdir()) == []
    template = _sample(_heredoc(halt))
    assert {"status", "phase", "path", "reason", "skill_name", "version", "previous_version", "update_mode",
            "files_written"} <= set(template)
    assert template["reason"].startswith("result-contract-not-written: ")

    def failure_line(payload: dict) -> tuple[int, str, str]:
        return _emit(_cmd_args(halt, "emitEnvelopeHelper", {"run_dir": str(run_dir)}), payload)

    # the documented fence, filled from the staged payload: a halted-for-write-failure line and no file
    payload = {**template, "path": forge_version.as_posix(), "reason": f"result-contract-not-written: {message}",
               "skill_name": staged["skill_name"], "version": staged["version"],
               "previous_version": staged["previous_version"], "update_mode": staged["update_mode"],
               "files_written": staged["files_written"]}
    code, out, err = failure_line(payload)
    assert code == 0, err
    assert out.startswith("SKF_UPDATE_RESULT_JSON: ") and out.count("\n") == 1
    line = json.loads(out.split("SKF_UPDATE_RESULT_JSON: ", 1)[1])["skf_update"]
    assert line["status"] == "halted-for-write-failure"
    assert line["error"]["phase"] == "report:result-contract"
    assert line["error"]["reason"].startswith("result-contract-not-written: ") and message in line["error"]["reason"]
    assert line["error"]["path"] == forge_version.as_posix()
    assert (line["version"], line["previous_version"], line["files_written"]) == ("1.0.1", "1.0.0",
                                                                                  ["SKILL.md", "metadata.json"])
    assert list(forge_version.iterdir()) == [] and "result_path" not in line
    # a message that names files_written: the key is left out, and the line holds []
    code, out, err = _emit(_cmd_args(_emit_line(five_b), "emitEnvelopeHelper", values), {**staged,
                                                                                         "files_written": ["bogus"]})
    assert code == 1 and out == ""
    message = json.loads(err)["message"]
    assert "files_written" in message
    code, out, err = failure_line({k: v for k, v in {**payload, "reason": f"result-contract-not-written: {message}"}
                                   .items() if k != "files_written"})
    assert code == 0, err
    assert json.loads(out.split("SKF_UPDATE_RESULT_JSON: ", 1)[1])["skf_update"]["files_written"] == []
    # a failure line that fails too prints nothing to bind
    code, out, err = failure_line({**payload, "files_written": ["bogus"]})
    assert code == 1 and out == ""
    assert list(forge_version.iterdir()) == []


def test_the_headless_result_line_is_the_runs_last_line():
    """Step 5b enhancement-1: report.md §5b binds the emitter's line to `{result_envelope_line}` rather than display
    it, so the shared health check shows it last (the final message `claude -p` prints); §1, §1a and §1b print
    their line as §5b says, the contract's Headless row says so, and the docs list Update Skill's line."""
    report = _read(REPORT)
    five_b = _slice(report, "### 5b. Result Contract", "### 6.")
    headless = _slice(five_b, "In `{headless_mode}`, ", "\n")
    assert headless.startswith("In `{headless_mode}`, bind `{result_envelope_line}` to that line and do not display "
                               "it here: the shared health check displays it verbatim as the run's last line.")
    assert "display that line verbatim" not in report
    for section, end in (("### 1. Handle No-Change Shortcut", "### 1a."), ("### 1a.", "### 1b."), ("### 1b.", "### 2.")):
        assert "print the line as §1a does" in _slice(report, section, end) or \
            "print the line as §5b says" in _slice(report, section, end), section
    assert "may bind `{result_envelope_line}`" in _read(SRC / "bmod-skf" / "scripts" / "shared" / "health-check.md")
    row = _slice(_read(CONTRACT), "| **Headless** |", "\n")
    assert ("It is the run's last line: the shared health check displays it after everything else; a HALT displays "
            "its line and stops.") in row
    workflows = _read(REPO_ROOT / "docs" / "workflows.md")
    final = _slice(workflows, "Setup is not the only workflow whose result line is the run's final message", "\n")
    assert "`SKF_UPDATE_RESULT_JSON`" in final and "Update Skill" in final


def test_a_read_only_run_that_finds_no_change_stays_read_only():
    """detect-changes §4 sends every run that finds no change to report §1, before §5's detect-only branch: a
    --detect-only or --dry-run run there writes no result file, takes no lock and never fires on_complete (#585)."""
    report = _read(REPORT)
    one = _slice(report, "### 1. Handle No-Change Shortcut", "### 1a.")
    finished = _slice(one, "**Result files, line and hook.**", "\n")
    assert finished.startswith("**Result files, line and hook.** A normal or gap-driven run that found no change")
    guard = _slice(one, "**A read-only run stays read-only here.**", "\n")
    for token in ("When `detect_only_mode` or `dry_run_mode` is true", "detect-changes.md §4",
                  "stage no `result_contract` and write no result file", 'with `status: "no-changes"` and no '
                  "`--result-dir`", "never run `{onCompleteCommand}`", "Those modes take no run lock"):
        assert token in guard, token
    assert one.index("**Result files, line and hook.**") < one.index("**A read-only run stays read-only here.**")
    four = _slice(_read(DETECT), "### 4. Check for No-Change Shortcut", "### 5.")
    assert "A read-only run takes this route too: report.md §1 keeps it read-only." in four
    # an interactive read-only run prints no line, so its report lists the warnings the run recorded
    for section, end in (("### 1. Handle No-Change Shortcut", "### 1a."), ("### 1a.", "### 1b."),
                         ("### 1b.", "### 2.")):
        assert "`{run_dir}/warnings.jsonl`" in _slice(report, section, end), section
    one_c = _slice(_read(HEALTH), "1c. **Remove this update's run folder**", "\n")
    assert "step 7 already printed them and wrote them into the result files" not in one_c
    assert "step 6 listed the warnings in a read-only run's report" not in one_c


def test_merge_reads_the_run_state_from_disk():
    """merge §3 reads the manifest and the records step 2 and step 3 wrote to the run folder, never from memory
    (#587: state held only in context). The documents step 2 §1b promoted reach the map through step 5's `apply`,
    which reads `{run_dir}/promoted-docs.json` itself, so merge reads no such file (#1195)."""
    three = _slice(_read(MERGE), "### 3. Apply Merge by Priority Order", "**Priority 1")
    for token in ("from disk, never from memory", "`{run_dir}/change-manifest.json`",
                  "`{run_dir}/reextract-records.json`"):
        assert token in three, token
    assert "promoted-docs.json" not in _read(MERGE)
    assert '[--promoted-docs "{run_dir}/promoted-docs.json"]' in _write_3()
    assert "in-context `promoted_docs_new[]`" not in _read(MERGE)


def test_a_docs_only_skill_compares_its_document_hashes(tmp_path):
    """detect-changes reads a docs-only skill's drift with audit's compare-hashes, and §4's no-change shortcut fires
    only when every hash matches (W1 architecture-5, re-anchored by W3)."""
    detect = _read(DETECT)
    assert yaml.safe_load(_frontmatter(detect))["compareDocHashesHelper"] == _module_path("skf-detect-docs.py")
    one = _slice(detect, "### 1. Scan Current Source State", "### 2.")
    for gone in ('{"degraded_mode": false, "update_mode": "normal"}` as `{run_dir}/categories.json`, so §4 reports no '
                 "change",):
        assert gone not in one
    call = _fence(one, "uv run {compareDocHashesHelper} compare-hashes")
    assert 'compare-hashes "{skill_package}/metadata.json" --fetch-null > "{run_dir}/doc-hashes.json"' in call
    # the helper writes the manifest from the comparison: no URL retyped into a heredoc
    assert 'cat > "{run_dir}/change-manifest.json"' not in one
    build = _fence(one, "uv run {buildChangeManifestHelper} build --doc-hashes")
    assert 'build --doc-hashes "{run_dir}/doc-hashes.json" > "{run_dir}/change-manifest.json"' in build
    assert "§4 then reports no change only when every document it compared matches" in one
    # #1196: the docs-only branch skips detect-changes.md's own §2 to §2.2; reconcile-scope.md skips §1b and §1c
    # itself, by its own skip lists, before step 2 starts
    assert "Then skip §2 to §2.2 and §3's build" in one and "§1b" not in one
    for section in ("### 1b.", "### 1c."):
        skips = _slice(_read(RECONCILE), section, "**Procedure")
        assert '- `metadata.json.source_type == "docs-only"`' in skips.split("**Skip this section entirely if:**")[1], \
            section
    package = tmp_path / "pkg"
    package.mkdir()
    (package / "metadata.json").write_bytes(json.dumps({"name": "docs", "source_type": "docs-only"}).encode("utf-8"))
    argv = _cmd_args(call, "compareDocHashesHelper", {"skill_package": str(package)})
    code, out = _run_script(DETECT_DOCS, argv)
    assert code == 0 and out["changed"] == [] and out["stats"]["total_tracked"] == 0
    # #1267: a run that compared no document HALTs `blocked` (detect-changes.md §1), so no warning stands in
    assert "`metadata.json records no doc_sources`" in one and "doc-drift-not-checked" not in one
    # one changed document: the manifest routes it to step 3, and write §3b records its new hash, so the next
    # comparison finds nothing changed and §4's no-change shortcut fires again
    doc = tmp_path / "guide.md"
    doc.write_bytes(b"v2\n")
    url = "file://" + doc.as_posix()
    (package / "metadata.json").write_bytes(json.dumps({"name": "docs", "source_type": "docs-only", "doc_sources": [
        {"url": url, "content_hash": "sha256:" + "0" * 64, "recorded_at": "2026-01-01T00:00:00+00:00"}]}).encode())
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    values = {"skill_package": str(package), "run_dir": str(run_dir)}
    proc = subprocess.run([sys.executable, str(DETECT_DOCS), *_cmd_args(call, "compareDocHashesHelper", values)],
                          capture_output=True, encoding="utf-8")
    (run_dir / "doc-hashes.json").write_text(proc.stdout, encoding="utf-8")
    code, built = _run_script(BUILD_MANIFEST, _cmd_args(build, "buildChangeManifestHelper", values))
    assert code == 0 and built["no_changes"] is False and built["changed_urls"] == [url]
    refresh = _fence(_from(_read(WRITE_META), "**A docs-only skill's document hashes.**"),
                     "uv run {compareDocHashesHelper} refresh-hashes")
    assert yaml.safe_load(_frontmatter(_read(WRITE_META)))["compareDocHashesHelper"] == \
        _module_path("skf-detect-docs.py")
    # re-extract §1's records cite a page the changed document now links to, which doc_sources does not track:
    # the refresh starts tracking it, so the next comparison reads it too (#1249)
    linked = tmp_path / "linked.md"
    linked.write_bytes(b"new page\n")
    new = "file://" + linked.as_posix()
    (run_dir / "reextract-records.json").write_bytes(json.dumps({"mode": "docs-only", "changed_urls": [url, new],
                                                                 "exports": []}).encode("utf-8"))
    code, refreshed = _run_script(DETECT_DOCS, _cmd_args(refresh, "compareDocHashesHelper", values))
    assert code == 0 and refreshed["refreshed"] == [url] and refreshed["added"] == [new]
    code, again = _run_script(DETECT_DOCS, _cmd_args(call, "compareDocHashesHelper", values))
    assert code == 0 and again["changed"] == [] and again["unchanged"] == [{"url": u} for u in sorted((url, new))]


def test_category_c_is_the_rename_rules_by_script(tmp_path):
    """Category C runs rename-candidates: the fixed rules by script, the CCC check the only judgment (W3
    determinism-3, part of #589)."""
    detect = _read(DETECT)
    rename = _slice(detect, "**Category C: rename detection.**", "**Category D")
    call = _fence(rename, "uv run {buildChangeManifestHelper} rename-candidates")
    assert "A worker pairs" not in rename and "returns ONLY" not in rename
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    (run_dir / "category-a.json").write_bytes(json.dumps({"category_a": {"modified": [], "added": ["pkg/new.py"],
                                                                         "deleted": ["pkg/old.py"]},
                                                          "moved_files": []}).encode("utf-8"))
    (run_dir / "extraction.json").write_bytes(json.dumps({"exports": [
        {"export_name": "f", "export_type": "function", "source_file": "pkg/new.py", "source_line": 1}]}).encode())
    (run_dir / "export-details.json").write_bytes(json.dumps({"exports": [
        {"export_name": "f", "source_file": "pkg/new.py", "params": ["x"], "return_type": None}]}).encode())
    provenance = tmp_path / "provenance-map.json"
    provenance.write_bytes(json.dumps({"entries": [{"export_name": "f", "export_type": "function",
                                                    "source_file": "pkg/old.py", "params": ["x"],
                                                    "return_type": None}]}).encode("utf-8"))
    argv = _cmd_args(call, "buildChangeManifestHelper", {
        "run_dir": str(run_dir), "provenance_map_path": str(provenance), "forge_tier": "Forge",
        "source_root": str(tmp_path)}, keep=("--extraction", "--export-details"))
    code, out = _run_script(BUILD_MANIFEST, argv)
    assert code == 0, out
    written = json.loads((run_dir / "category-c.json").read_bytes())
    assert written["category_c"]["renamed_files"] == [{"old_path": "pkg/old.py", "new_path": "pkg/new.py"}]
    categories = _slice(detect, "**Write the category JSON**", "```bash")
    # the helpers read category-c.json themselves: its pairs are never copied by hand (determinism-3)
    assert "copied from" not in categories and "take as `--category-c` and `--ccc-pairs`" in categories
    assert '"category_c"' not in _fence(detect, 'cat > "{run_dir}/categories.json"')
    assert "to `{run_dir}/ccc-pairs.json`" in _slice(rename, "**CCC check", "\n")


def test_manual_decisions_amend_the_inventory_before_the_staged_check(tmp_path):
    """merge §4 records each [R]emove and [E]dit in a plan, the hash helper amends the inventory, and every later
    check verifies what the user approved (W3 architecture-1 and enhancement-1, with the verifier's corrections)."""
    merge = _read(MERGE)
    assert "- Never delete or modify [MANUAL] section content without the user's section 4 [R]/[E] decision" in merge
    four = _slice(merge, "### 4. Check for Conflicts", "### 6. Compile Merge Results")
    for token in ('{"name": "<block>", "action": "remove"}', '"content_file": "manual-edit-<block>.md"',
                  "Never type a hash", "Rebind `{manual_inventory}` ← `{run_dir}/manual-inventory.json`",
                  "every mode, a clean merge included"):
        assert token in four, token
    # the rebind runs in a step both modes run, before merge-write.md §6b's staged checks (#1196: the stage after it)
    assert "Rebind `{manual_inventory}` ← `{run_dir}/manual-inventory.json`" in merge
    assert yaml.safe_load(_frontmatter(merge))["nextStepFile"] == MERGE_WRITE.name
    amend = _fence(four, "uv run {hashContentHelper} manual-inventory-amend")
    staged = _fence(_slice(_read(MERGE_WRITE), "**Write and verify the merged SKILL.md in the staged package**",
                           "5. **Publish"), "manual-verify")
    assert "a gap-driven" not in staged
    hashes = _module(HASH_CONTENT, "skf_hash_content_amend_prose")
    package = tmp_path / "pkg"
    package.mkdir()
    original = b"# lib\n\n## Notes\n\n<!-- [MANUAL:keep] -->\nA\n<!-- [/MANUAL:keep] -->\n" \
               b"<!-- [MANUAL:drop] -->\nB\n<!-- [/MANUAL:drop] -->\n<!-- [MANUAL:edit] -->\nC\n<!-- [/MANUAL:edit] -->\n"
    (package / "SKILL.md").write_bytes(original)
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    inventory = run_dir / "step1.json"
    inventory.write_bytes(json.dumps(hashes.manual_inventory(package / "SKILL.md")).encode("utf-8"))
    (run_dir / "manual-edit-edit.md").write_bytes(b"\nC, as approved\n")
    (run_dir / "manual-plan.json").write_bytes(json.dumps({"decisions": [
        {"name": "drop", "action": "remove"},
        {"name": "edit", "action": "edit", "content_file": "manual-edit-edit.md"}]}).encode("utf-8"))
    assert hashes.main(_cmd_args(amend, "hashContentHelper", {"manual_inventory": str(inventory),
                                                              "run_dir": str(run_dir)})) == 0
    staging = tmp_path / "1.0.1.skf-tmp"
    (staging / "lib").mkdir(parents=True)
    (staging / "lib" / "SKILL.md").write_bytes(
        b"# lib\n\n## Notes\n\n<!-- [MANUAL:keep] -->\nA\n<!-- [/MANUAL:keep] -->\n"
        b"<!-- [MANUAL:edit] -->\nC, as approved\n<!-- [/MANUAL:edit] -->\n")
    values = {"version_staging": str(staging), "skill_name": "lib",
              "manual_inventory": str(run_dir / "manual-inventory.json")}
    proc = subprocess.run([sys.executable, str(HASH_CONTENT), *_cmd_args(staged, "hashContentHelper", values)],
                          capture_output=True, encoding="utf-8")
    assert json.loads(proc.stdout)["ok"] is True
    # the step-1 inventory would have halted the approved merge
    proc = subprocess.run([sys.executable, str(HASH_CONTENT), *_cmd_args(staged, "hashContentHelper", {
        **values, "manual_inventory": str(inventory)})], capture_output=True, encoding="utf-8")
    assert json.loads(proc.stdout)["ok"] is False
    assert "amended" in _slice(_read(WRITE), "### 1. Verify SKILL.md Write", "```")
    # write §7 re-checks the blocks after skill-check's edits, against the same amended inventory
    recheck = _fence(_slice(_read(VERIFY), "**Re-check the [MANUAL] blocks**",
                            "**If `{run_dir}/skill-check.json` does not start with a JSON object**"), "manual-verify")
    assert '--inventory "{manual_inventory}"' in recheck


def test_the_run_state_calls_quote_every_path():
    """Every path the calls this change adds pass sits in quotes, as the earlier calls' do."""
    detect, merge, write, init, report = (_read(p) for p in (DETECT, MERGE_WRITE, WRITE_META, INIT, REPORT))
    calls = [
        (_fence(detect, "uv run {compareDocHashesHelper} compare-hashes"), "compareDocHashesHelper"),
        (_fence(detect, "uv run {buildChangeManifestHelper} rename-candidates"), "buildChangeManifestHelper"),
        (_fence(_read(RECONCILE), "uv run {provenanceGapDispatchHelper} dispatch"), "provenanceGapDispatchHelper"),
        (_apply_call(), "buildChangeManifestHelper"),
        (_fence(_read(MERGE), "uv run {hashContentHelper} manual-inventory-amend"), "hashContentHelper"),
        (_fence(merge, 'manual-verify "{version_staging}/{skill_name}/SKILL.md"'), "hashContentHelper"),
        (_fence(merge, 'manual-verify "{run_dir}/SKILL.md"'), "hashContentHelper"),
        (_fence(merge, "--mode in-place"), "runStateHelper"),
        (_fence(merge, "--mode new-version"), "runStateHelper"),
        (_fence(init, "uv run {runStateHelper} rollback"), "runStateHelper"),
        (_fence(detect, "uv run {buildChangeManifestHelper} build --doc-hashes"), "buildChangeManifestHelper"),
        (_fence(write, "uv run {compareDocHashesHelper} refresh-hashes"), "compareDocHashesHelper"),
        *[(line, "emitEnvelopeHelper") for line in _fence(report, "uv run {emitEnvelopeHelper} emit --workflow")
          .splitlines() if "uv run {emitEnvelopeHelper}" in line],
        (_fence(report, "uv run {emitEnvelopeHelper} emit-halt"), "emitEnvelopeHelper"),
        (re.search(r"`(uv run \{skillInventoryHelper\} version next-patch [^`]*)`", report).group(1),
         "skillInventoryHelper"),
    ]
    for path in STEP_FILES:
        calls.append((_fence(_halt_procedure(path), HALT_CALL).split("<<'SKF_JSON'")[0], "runStateHelper"))
    for call, helper in calls:
        body = call.split("SKF_JSON\n", 2)[-1] if "<<'SKF_JSON'" in call and "cat >" in call else call
        assert _unquoted_placeholders(body, helper) == [], call


# --------------------------------------------------------------------------
# The leaner stage chain: no validate stage, the contract lifted (#599, #600)
# --------------------------------------------------------------------------

STAGES = ("init.md", "detect-changes.md", "re-extract.md", "merge.md", "write.md", "report.md", "health-check.md")
# #1196: the stage split out of a step (1b, 2a, 4b, 5b) holds the rest of its sections, under the step's numbering
STEP_STAGES = {1: ("init.md", "load-baseline.md"), 2: ("reconcile-scope.md", "detect-changes.md"),
               3: ("re-extract.md",), 4: ("merge.md", "merge-write.md"), 5: ("write.md", "verify-publish.md"),
               6: ("report.md",), 7: ("health-check.md",)}


def _update_markdown() -> dict[str, str]:
    return {path.relative_to(UPDATE).as_posix(): _read(path) for path in sorted(UPDATE.rglob("*.md"))}


def test_the_stage_chain_has_no_validate_stage():
    """merge chains straight to write; every Stages row, step heading and nextStepFile agree (#599)."""
    assert not (REFS / "validate.md").exists()
    rows = re.findall(r"^\| (\d) \| ([^|]+) \| references/([\w-]+\.md) \| ([^|]+) \|$",
                      _slice(_read(SKILL), "## Stages", "## Invocation Contract"), re.M)
    assert [(int(n), f) for n, _, f, _ in rows] == list(enumerate(STAGES, 1))
    assert "Write" in rows[4][1] and "Report" in rows[5][1]
    # the frontmatter chain, with the stages split out of steps 1, 2, 4 and 5, is
    # test_the_split_stages_chain_in_the_stages_table_order's (#1196)
    for number, name in enumerate(STAGES, 1):
        assert re.search(rf"^# Step {number}: ", _read(REFS / name), re.M), name
    for rel, text in _update_markdown().items():
        for gone in ("validate.md", "step 05", "Step 05", "step 8", "Step 8", "steps 03-06", "merge+validate",
                     "merge/validate/write", "re-extract, merge, validate"):
            assert gone not in text, (rel, gone)


def test_skill_check_runs_in_write_once_and_again_after_a_split():
    """Two SKF Skill Check `check` calls per update, both in verify-publish.md §7: the guarded --fix run, followed by
    the [MANUAL] re-check (#599), and a read-only re-run after a body split for the score the split left (#797), in
    the body-split.md §7 loads (#1196). SKF Skill Check ships with SKF: no probe, no npx, the parity profile and the
    skill's folder name on every call."""
    calls = dict((rel, line) for rel, text in _update_markdown().items() for line in text.splitlines()
                 if "{skillCheckHelper} check " in line)
    assert sorted(calls) == ["references/body-split.md", "references/verify-publish.md"], calls
    assert calls["references/verify-publish.md"].startswith(
        '- Run `uv run {skillCheckHelper} check "{skill_package}" --fix --format json --profile parity '
        "--skill-dir-name '{skill_name}'`")
    assert calls["references/body-split.md"].startswith("  After a split (the helper's `sections_extracted` is not "
                                                        "empty")
    assert re.findall(r"`uv run \{skillCheckHelper\} check [^`]*`", calls["references/body-split.md"]) == [
        '`uv run {skillCheckHelper} check "{skill_package}" --format json --profile parity --skill-dir-name '
        "'{skill_name}' > \"{run_dir}/skill-check-after-split.json\" 2> \"{run_dir}/skill-check-after-split.stderr\"`"]
    # The re-run keeps its own file: §7's no-JSON branch reads `{run_dir}/skill-check.json` after the split, so only
    # the `--fix` call writes it, and a re-run that prints nothing never turns a validated run into `Diff: SKIP`.
    writers = sorted(rel for rel, text in _update_markdown().items() if '> "{run_dir}/skill-check.json"' in text)
    assert writers == ["references/verify-publish.md"], writers
    assert _read(VERIFY).count('> "{run_dir}/skill-check.json"') == 1
    for rel, text in _update_markdown().items():
        assert "npx skill-check" not in text and "--fix-description" not in text.replace(
            "since this call never passes `--fix-description`", ""), rel
        if "{skillCheckHelper}" in text:
            assert yaml.safe_load(_frontmatter(text))["skillCheckHelper"] == _module_path("skf-skill-check.py"), rel
    seven = _slice(_read(VERIFY), "### 7. Run Post-Write Validation", "### 8.")
    assert ("- If `body.max_lines` or `body.max_tokens` is reported, load, read the full file and follow "
            "`references/body-split.md`, **inside the §0 guard**.") in seven
    assert "SKF Skill Check runs once per update, here, against the written package, and once more after a body " \
           "split (below)" in seven
    assert ('`uv run {skillCheckHelper} check "{skill_package}" --fix --format json --profile parity '
            "--skill-dir-name '{skill_name}'` **inside the §0 guard**") in seven
    # the scan runs on its own, through skf-security-scan.py (#892)
    assert "it runs no security scan (**Security scan** below does)" in seven
    assert "a Python port of skill-check 1.2.0 that ships with SKF, so no probe comes first" in seven
    # the diff reads the port's JSON: onlyB is new in this version, onlyA fixed since the previous one
    assert ('run `uv run {skillCheckHelper} diff "{skill_group}/{baseline_version}/{skill_name}" "{skill_package}" '
            '--format json > "{run_dir}/skill-check-diff.json"` and record as informational, from its JSON, the '
            '`onlyB` diagnostics (new in this version) and the `onlyA` ones (fixed since the previous version), with '
            'their `counts`') in seven
    marks = [seven.index("**Description Guard Protocol:**"), seven.index("--fix --format json"),
             seven.index("**Re-check the [MANUAL] blocks**"),
             seven.index("**If `{run_dir}/skill-check.json` does not start with a JSON object**")]
    assert marks == sorted(marks)
    # every path §7 hands a tool is quoted, so a project path with a space reaches it whole
    for call in re.findall(r"uv run \{\w+\} [^`\n]*", seven):
        assert "{skill_package}" not in call.replace('"{skill_package}', ""), call
    # the structural check a failed SKF Skill Check leaves goes to the output validator, never by eye (determinism-10)
    unavailable = _slice(seven, "**If `{run_dir}/skill-check.json` does not start with a JSON object**", "\n")
    assert 'uv run {validateOutputHelper} "{skill_package}"' in unavailable
    # the row says what ran: PASS or WARN from the validator, SKIP only when it is missing
    for token in ("`Spec compliance: PASS (skf-validate-output.py)` when it reports no issue",
                  "`Spec compliance: WARN (skf-validate-output.py)` with each issue it reports otherwise",
                  "when the helper is missing, record `Spec compliance: SKIP (SKF Skill Check failed, no validator)`"):
        assert token in unavailable, token
    for stale in ("skill-check is available", "skill-check is unavailable", "skill-check unavailable", "-h`",
                  "qualityScore", "Wrote <path>", "--no-security-scan"):
        assert stale not in seven, stale
    assert yaml.safe_load(_frontmatter(_read(VERIFY)))["validateOutputHelper"] == _module_path("skf-validate-output.py")
    assert "structural checks from step 5 are sufficient" not in seven
    assert "Deferred from" not in _read(WRITE) + _read(VERIFY)


def test_write_rechecks_the_manual_blocks_after_skill_check():
    """§7's --fix and body split can edit SKILL.md after §1's gate, so §7 re-runs manual-verify and halts as §1 does,
    and never moves a section that holds a [MANUAL] block (BMad Builder re-check architecture-4)."""
    write = _read(VERIFY)
    seven = _slice(write, "### 7. Run Post-Write Validation", "### 8.")
    one = _slice(_read(WRITE), "### 1. Verify SKILL.md Write", "### 2.")
    recheck = _slice(seven, "**Re-check the [MANUAL] blocks**",
                     "**If `{run_dir}/skill-check.json` does not start with a JSON object**")
    assert _fence(recheck, "manual-verify").split() == _fence(one, "manual-verify").split()
    for token in ("HALT with status `halted-for-manual-mismatch`, as write.md §1 does",
                  '`phase: "write:verify-manual-integrity"`', '`path: "{skill_package}/SKILL.md"`',
                  "[MANUAL] blocks changed after SKF Skill Check"):
        assert token in recheck, token
    split = _read(BODY_SPLIT)
    assert "**Never move a section that holds a `[MANUAL]` block:**" in split
    assert "`--skip-manual` keeps the helper off every section a block reaches into" in split
    # no fallback moves every section any more: a missing splitter splits nothing
    assert "npx skill-check split-body" not in split and "fall back to" not in split
    rules = _slice(write, "## Rules", "## Steps")
    assert "§7's SKF Skill Check `check --fix` edits and body split, which moves no section that holds a `[MANUAL]` " \
           "block; §7 re-checks the [MANUAL] blocks after them" in rules
    # the rollback window closes after the last check that can halt, so a §7 halt still undoes a repair
    assert "uv run {runStateHelper} finish" not in _slice(write, "### 6. Provenance Completeness", "### 10.")
    assert "Until §10 closes the window" in _halt_procedure(VERIFY)
    assert "Until verify-publish.md §10 closes the window" in _halt_procedure(WRITE)
    assert "verify-publish.md §10 already dropped the snapshot" in _read(HEALTH)
    assert "Update-skill does not run the optional post-restore" not in write


SHARD_HELPER = SRC / "bmod-skf" / "scripts" / "skf-shard-body.py"


def _filler(lines: int, words: int) -> str:
    return "".join(" ".join(f"w{i}x{j}" for j in range(words)) + "\n" for i in range(lines))


def _run_split_call(call: str, package: Path, budget: str | None = None) -> dict:
    """The documented helper call, run against `package`, with `--budget` set to `budget` when given."""
    argv = _argv(call, "shardBodyHelper", {"skill_package": package.as_posix()})
    if budget is not None:
        argv[argv.index("--budget") + 1] = budget
    proc = subprocess.run([sys.executable, str(SHARD_HELPER), *argv], capture_output=True, encoding="utf-8")
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)


def test_write_splits_the_body_on_tokens_as_well_as_lines(tmp_path):
    """SKF Skill Check's body.max_tokens warning gets the selective split body.max_lines gets, with the shard helper's
    word budget (4,500, the headroom under 5,000 that 400 lines leave under 500) and its [MANUAL] guard; a body with
    no Tier 2 section left to move stops at a WARN rather than a trimmed Tier 1, a missing helper splits nothing,
    and a helper failure halts naming what it wrote (#797). The split is body-split.md's, which
    verify-publish.md §7 loads (#1196)."""
    assert yaml.safe_load(_frontmatter(_read(BODY_SPLIT)))["shardBodyHelper"] == _module_path("skf-shard-body.py")
    assert "shardBodyHelper" not in _frontmatter(_read(VERIFY))  # body-split.md resolves it, not its loader
    split = _read(BODY_SPLIT)
    call = re.search(r"`(uv run \{shardBodyHelper\} [^`]+)`", split).group(1)
    assert call == ('uv run {shardBodyHelper} "{skill_package}/SKILL.md" --budget 400 --word-budget 4500 '
                    "--skip-manual")
    for token in ("with `{shardBodyHelper}` (SKF's `skf-shard-body.py` helper under the module root), **inside the "
                  "verify-publish.md §0 guard**",
                  "with `--budget 500` in place of `--budget 400` when only `body.max_tokens` is reported",
                  "within that many lines and 4,500 words, the same headroom under SKF Skill Check's 5,000 that 400 "
                  "lines leave under its 500",
                  "No Tier 1 content is trimmed. Add each WARN",
                  "Add each WARN below to `warnings[]` as well.",
                  # a helper failure halts and names what it already wrote
                  "- **Exit 1 or 2, or no JSON:** HALT with status `blocked` (halt procedure: "
                  '`phase: "write:body-split"`, `path: "{skill_package}/SKILL.md"`, '
                  '`reason: "body split failed: {its stderr line}"`). On exit 2 that line ends '
                  "`already written: {each references/*.md file it wrote before the failure, or none}`: name each of "
                  "those files in the halt message.",
                  "- **`tier1_preserved` false (it then wrote nothing) or `xref_ok` false:** HALT with status "
                  "`blocked`",
                  # one WARN per budget the helper could not meet, and one per missing helper
                  "- **`under_budget` false:** record `Spec compliance: WARN (body.max_lines: no Tier 2 section "
                  "without a [MANUAL] block left to move)`.",
                  "- **`under_word_budget` false:** record `Spec compliance: WARN (body.max_tokens: no Tier 2 section "
                  "without a [MANUAL] block left to move)`.",
                  "- **`{shardBodyHelper}` is missing:** split nothing, and record `Spec compliance: WARN "
                  "(body.max_lines: skf-shard-body.py missing)` when `body.max_lines` is reported, or `Spec "
                  "compliance: WARN (body.max_tokens: skf-shard-body.py missing)` when only `body.max_tokens` is.",
                  # after a split: re-read, re-score, report
                  "re-read SKILL.md and each new `references/*.md` file into the in-context copy, as after `--fix`",
                  're-run `uv run {skillCheckHelper} check "{skill_package}" --format json --profile parity '
                  "--skill-dir-name '{skill_name}' > \"{run_dir}/skill-check-after-split.json\" 2> "
                  '"{run_dir}/skill-check-after-split.stderr"` and take the quality score and the remaining '
                  "`diagnostics[]` from it (keep the score verify-publish.md §7 read when the file holds no JSON "
                  "object)",
                  "list in the Validation Summary's `Body split` row each section moved and the `references/` file "
                  "it added"):
        assert token in split, token
    # SKF Skill Check has no split-body: no fallback, no never-after rule
    assert "split-body" not in split
    # every halt there validates: the phase is a blocked one the schema names
    status = json.loads(_read(SCHEMA))["properties"]["skf_update"]["properties"]["status"]["description"]
    assert "error.phase 'write:body-split'" in status
    # the guard covers the helper's split, and the [MANUAL] re-check runs after it
    seven = _slice(_read(VERIFY), "### 7. Run Post-Write Validation", "### 8.")
    guard = _slice(seven, "**Description Guard Protocol:**", "```")
    assert "the `skf-shard-body.py` body split" in guard
    assert "once `--fix` and any split have run" in seven
    write = _read(WRITE)
    summary = _slice(write, "### Validation Summary", "### Description Guard")
    assert "- Body split: {each section verify-publish.md §7 moved and the references/ file it added, or none}" in \
        summary
    assert "and `Body split` (`none` when no split ran)" in _slice(write, "**Validation Summary population:**", "\n")
    slot = _slice(_read(SRC / "bmod-skf" / "scripts" / "shared" / "references" / "skill-sections.md"), "**Description Guard slot:**",
                  "\n")
    assert "the `skf-shard-body.py` body split, which create-skill and update-skill both run) rewrote" in slot
    assert "`split-body`" not in slot
    # the documented call, run as a tokens-only warning runs it: about 280 lines and 6,000 words, whose largest
    # Tier 2 section holds a [MANUAL] block, so only the other one moves
    package = tmp_path / "skills" / "lib" / "1.0.1" / "lib"
    package.mkdir(parents=True)
    (package / "SKILL.md").write_text(
        "---\nname: lib\ndescription: A library.\n---\n\n## Overview\n" + _filler(20, 10)
        + "## Full API Reference\n" + _filler(100, 30)
        + "## Full Integration Notes\n<!-- [MANUAL:notes] -->\n" + _filler(150, 20) + "<!-- [/MANUAL:notes] -->\n",
        encoding="utf-8")
    out = _run_split_call(call, package, budget="500")
    assert out["body_words_before"] > 4500 >= out["body_words_after"] and out["body_lines_before"] < 500
    assert (out["budget"], out["word_budget"]) == (500, 4500)
    assert [s["heading"] for s in out["sections_extracted"]] == ["Full API Reference"]
    assert out["under_word_budget"] and out["under_budget"] and out["tier1_preserved"] and out["xref_ok"]
    assert (package / "references" / "full-api-reference.md").is_file()
    assert "<!-- [MANUAL:notes] -->" in (package / "SKILL.md").read_text(encoding="utf-8")
    # the call as written, for body.max_lines: about 560 lines of few words; the largest Tier 2 section moves
    lines_package = tmp_path / "skills" / "long" / "1.0.1" / "long"
    lines_package.mkdir(parents=True)
    (lines_package / "SKILL.md").write_text(
        "---\nname: long\ndescription: A library.\n---\n\n## Overview\n" + _filler(10, 5)
        + "## Full API Reference\n" + _filler(450, 2) + "## Full Type Definitions\n" + _filler(100, 2),
        encoding="utf-8")
    out = _run_split_call(call, lines_package)
    assert out["body_lines_before"] > 400 >= out["body_lines_after"] and out["body_words_before"] < 4500
    assert (out["budget"], out["word_budget"]) == (400, 4500)
    assert [s["heading"] for s in out["sections_extracted"]] == ["Full API Reference"]
    assert out["under_budget"] and out["under_word_budget"] and out["xref_ok"]


def test_write_makes_the_version_live_after_the_last_check():
    """§6 and §7 can halt, so §8 points the active link at the new version only after them, §9 moves the clone and
    §10 closes the rollback window: a [MANUAL] halt in §6 or §7 rolls back a version no reader sees yet, as §1's
    does (BMad Builder review: §7's halt ran after the flip and kept a live version with changed blocks)."""
    write = _read(VERIFY)
    titles = re.findall(r"^### (\d+[a-z]?)\. (.+)$", write, re.M)
    assert titles[1:] == [("6", "Provenance Completeness"), ("7", "Run Post-Write Validation"),
                          ("8", "Update the Active Symlink"), ("8a", "Verify the Active Symlink"),
                          ("9", "Move the Workspace Clone to the Recorded Commit"),
                          ("10", "Close the Rollback Window"), ("11", "Route to Next Step")]
    assert "`{manual_recovery}` depends on the mode:" in _slice(_read(WRITE), "### 1. Verify SKILL.md Write", "### 2.")
    for start, end in (("### 6. Provenance Completeness", "### 7."), ("### 7. Run Post-Write Validation", "### 8.")):
        section = _slice(write, start, end)
        assert ('{manual_recovery}", with `{manual_recovery}` as write.md §1 gives it: §8 has not pointed the `active` '
                "link at a new version yet, so this halt rolls back as write.md §1's does.") in section, start
        assert "kept it" not in section and "restore the listed blocks" not in section, start
    procedure = _halt_procedure(VERIFY)
    assert "Until §10 closes the window" in procedure
    assert "keeping a version the `active` link already names (§8, its `kept`)" in procedure
    assert ("keeping a version the `active` link already names (verify-publish.md §8, its `kept`)"
            in _halt_procedure(WRITE))
    eight = _slice(write, "### 8. Update the Active Symlink", "### 8a.")
    assert "now that §6 and §7 have checked the written package" in eight
    assert eight.count("Continue to §8a.") == 2
    # #723: the helper holds the flip lock and reports `busy` when another flip keeps it for the whole wait
    assert "`status` ∈ `{ok, flipped, mismatch, missing-target, busy}`" in eight
    assert ("- **`busy`** (exit 2): another flip of the link held its lock for the helper's whole wait, so the link "
            "is unchanged. HALT with status `halted-for-concurrent-run` and display `halt_message` verbatim.") in eight
    assert "For each exit-2 halt, the halt procedure takes `phase: \"write:active-symlink\"`" in eight
    # #732: the helper exits 1 with no JSON when it cannot run or cannot move the link
    assert ("- **Any other exit, or no JSON on stdout** (exit 1, or an exit 2 that prints no JSON: the helper could not "
            "run, could not move the link, or failed after moving it, and the last line it prints on stderr says why): "
            "HALT with status `halted-for-write-failure` and display that line, which is `exit <code>` when the helper "
            "prints nothing on stderr. The halt procedure takes `phase: \"write:active-symlink\"`, "
            "`path: \"{skill_group}/active\"`, `reason: \"<that line>\"`.") in eight
    rules = _slice(write, "## Rules", "## Steps")
    assert ("§8 points the `active` link at the new version only after §6 and §7, the last checks that can halt, so "
            "every halt before it rolls back a version no reader sees yet") in rules
    assert "\u2014" not in _slice(rules, "- HALT immediately on verification failure", "\n")
    # write.md's halts come before the flip too: its Rules name verify-publish.md's (#1196)
    assert ("verify-publish.md §8 points the `active` link at the new version only after verify-publish.md §6 and §7, "
            "the last checks that can halt, so every halt in this step rolls back a version no reader sees yet") in \
        _slice(_read(WRITE), "## Rules", "## Steps")
    # one finish, in §10, once the clone moved; nothing after it halts
    assert write.count("uv run {runStateHelper} finish") == 1
    assert write.index("### 9. ") < write.index("uv run {runStateHelper} finish") < write.index("### 11. ")
    assert "never halts" in _write_9() and "HALT" not in _slice(write, "### 10. ", "### 11.")
    # the schema tells a pipeline the same order
    status = json.loads(_read(SCHEMA))["properties"]["skf_update"]["properties"]["status"]["description"]
    assert "unless write.md §5b already made the new version the active one" not in status


def test_write_8a_halts_on_any_other_verify_exit():
    """§8a's `verify` exits 1 with nothing on stdout when a real folder has replaced `active` or the skill folder is
    gone since §8's flip, and §9 to §11 never halt: §8a continues on `ok` and halts on any other outcome as §8 does,
    at its own phase, so the run never closes its rollback window with `active` no longer a link (#742, deferred by
    PR #737)."""
    eight_a = _slice(_read(VERIFY), "### 8a. Verify the Active Symlink", "### 9.")
    assert "On `ok` (exit 0), continue to §9." in eight_a
    assert ("On any other exit, or no JSON on stdout (exit 1, or an exit 2 that prints no JSON: the helper could not "
            "run or could not read the link, as when a real folder has replaced `active` or the skill folder is gone "
            "since §8, and the last line it prints on stderr says why), HALT with status `halted-for-write-failure` "
            "and display that line, which is `exit <code>` when the helper prints nothing on stderr.") in eight_a
    assert ('The halt procedure takes `phase: "write:verify-active-symlink"`, `path: "{skill_group}/active"`, '
            '`reason: "<that line>"`.') in eight_a
    # the mismatch rule stands, and the new rule follows it
    mismatch = eight_a.index("On `mismatch` (exit 2), HALT with status `halted-for-write-failure`")
    assert mismatch < eight_a.index("On `ok` (exit 0)")
    assert '`reason: "mismatch: <halt_message>"`' in eight_a
    assert "\u2014" not in eight_a and "\u2013" not in eight_a


# gap-driven.md stands in for steps 2 and 3 in gap-driven mode and has no Stages row yet (#600)
BRANCH_STAGES = ("gap-driven.md", "gap-spot-check.md")
SPLIT_STAGES = tuple(name for names in STEP_STAGES.values() for name in names)
# A step or stage file named before §: "step 5 §8", "Step 3 §0.a", "write.md §6". Another skill's step
# ("create-skill step 6 §8") is skipped.
_CITE = re.compile(r"(?<![\w-])(?:[Ss]tep (\d)|(" + "|".join(re.escape(s) for s in SPLIT_STAGES + BRANCH_STAGES) +
                   r"))(?:'s)? §(\d+[a-z]?(?:\.\d+|\.[a-z])?)")


def _anchors(name: str) -> set[str]:
    """The section labels a stage file defines: its numbered headings and its bold `**0.a ...**` labels."""
    text = _read(REFS / name)
    return (set(re.findall(r"^#{3,4} (\d+[a-z]?(?:\.\d+)?)[. ]", text, re.M))
            | set(re.findall(r"^\*\*(\d+\.[a-z]) ", text, re.M)))


def test_every_cited_step_section_exists():
    """Every "step N §X" and "<stage>.md §X" an update-skill file cites names a section that stage defines under
    the Stages table's numbering, spelled one way: no "Step-06", "step 05" or "step-1" (BMad Builder review: a
    stale "Step-06 §3" sent the model to report.md for a write.md rule)."""
    anchors = {name: _anchors(name) for name in SPLIT_STAGES + BRANCH_STAGES}
    # a step's citation names a section of either of its files (#1196)
    steps = {str(n): set().union(*(anchors[name] for name in names)) for n, names in STEP_STAGES.items()}
    cited = 0
    for rel, text in _update_markdown().items():
        assert not re.search(r"[Ss]teps?[- ]0\d|[Ss]tep-\d", text), rel
        for match in _CITE.finditer(text):
            if re.search(r"[a-z]+-skill'?s? $", text[max(0, match.start() - 20):match.start()]):
                continue
            held = steps[match.group(1)] if match.group(1) else anchors[match.group(2)]
            assert match.group(3) in held, (rel, match.group(0))
            cited += 1
    assert cited > 100, cited
    # the unknown outcome names the provenance write it means
    assert ("write.md §3 (step 5) accepts null `source_file` / `source_line` only for an `unknown` `Medium`, `Low` or "
            "`Info` gap the map does not hold") in _read(GAP_CHECK)
    # the sections the carve renumbered: no stage file cites gap-driven mode's old homes (#600 architecture-4)
    for rel, text in _update_markdown().items():
        for gone in ("§0.a", "§0a", "step 3 §0", "step 2 §0", "detect-changes §0", "re-extract §0",
                     "re-extract.md §0", "detect-changes.md §0", "step 3 should have", "step 3's spot-check"):
            assert gone not in text.lower(), (rel, gone)

def test_the_report_reads_the_validation_write_recorded():
    """report §3 renders the Validation Summary write.md recorded: [MANUAL] integrity from §1, Provenance from §6,
    Spec compliance, Diff and Security from §7 (wave-1 re-check leanness-1)."""
    write = _read(WRITE)
    summary = _slice(write, "### Validation Summary", "### Description Guard")
    for row in ("Spec compliance:", "[MANUAL] integrity:", "Confidence tiers:", "Provenance:", "Diff:", "Security:"):
        assert row in summary, row
    population = _slice(write, "**Validation Summary population:**", "\n")
    for token in ("from §1's `manual-verify` verdict", "§6 fills `Provenance`",
                  "§7 fills `Spec compliance`, `Diff` and `Security`"):
        assert token in population, token
    three = _slice(_read(REPORT), "### 3. Present Validation Findings", "### 4.")
    for token in ("write.md §1's `manual-verify` verdict", "`Provenance` from verify-publish.md §6",
                  "`Spec compliance`, `Diff` and `Security` from verify-publish.md §7", "| Diff |", "| Security |"):
        assert token in three, token
    assert "step 05" not in three
    assert "the Validation Summary §3 read for `validation_status`" in _slice(_read(REPORT), "### 5b.", "### 6.")
    # the derived-artifact read-back is gone: one write-error halt beside the halt procedure, and the symlink
    # check (leanness-3)
    six = _slice(_read(VERIFY), "### 8a. Verify the Active Symlink", "### 9.")
    # §8 and §8a take the version from metadata.json: a gap-driven run keeps the one an older SKF recorded
    for verb in ("update", "verify"):
        assert '--version-of "{skill_package}/metadata.json"' in _fence(
            _read(VERIFY), f"uv run {{updateActiveSymlinkHelper}} {verb} "), verb
    assert "Read back the file" not in write + _read(VERIFY) and "| File | Status |" not in write + _read(VERIFY)
    errors = _slice(write, "The halt leaves `{run_dir}` in place.", "**Warnings go to the run log.**")
    assert "A `Write` or `Edit` call in §2 to §5 that errors" in errors and '`phase: "write:artifact-write"`' in errors
    assert _fence(six, "uv run {updateActiveSymlinkHelper} verify").split() == [
        "uv", "run", "{updateActiveSymlinkHelper}", "verify", "\\", "--skill-group", '"{skill_group}"', "\\",
        "--version-of", '"{skill_package}/metadata.json"']


QUICK_WRITE = SRC / "skf-quick-skill" / "references" / "write-and-validate.md"


def test_the_security_scan_reads_the_helpers_result():
    """#892: SKF Skill Check runs no security scan, so §7 runs skf-security-scan.py whether or not SKF Skill Check
    printed a result, recording the `Security` row from the helper's JSON: PASS, WARN or SKIP with its note, each
    finding an advisory warning. The checks are SKF's own and keyless."""
    seven = _slice(_read(VERIFY), "### 7. Run Post-Write Validation", "### 8.")
    run = _slice(seven, '- Run `uv run {skillCheckHelper} check "{skill_package}" --fix --format json --profile parity '
                 "--skill-dir-name '{skill_name}'` **inside the §0 guard**", "\n")
    # the call keeps its arguments, the capture in its own code span after it
    capture = '`> "{run_dir}/skill-check.json" 2> "{run_dir}/skill-check.stderr"; echo "skill-check exited $?"`'
    assert run.startswith('- Run `uv run {skillCheckHelper} check "{skill_package}" --fix --format json --profile '
                          "parity --skill-dir-name '{skill_name}'` **inside the §0 guard**, with its output captured "
                          f'apart ({capture} after it). ')
    assert ('When no "skill-check exited" line came back, the shell tool stopped the call before SKF Skill Check '
            "finished: still run the guard's `verify-restore` and the second `hash` call below before reading "
            "`{run_dir}/skill-check.json`.") in run
    # the scan: its own paragraph after the no-JSON case, so it runs either way
    scan = _slice(seven, "**Security scan**, whether or not SKF Skill Check printed a result: ", "\n")
    assert seven.index("**If `{run_dir}/skill-check.json` does not start with a JSON object**") < seven.index(scan)
    assert "{skillCheckHelper}" not in scan, "SKF Skill Check runs only in the calls the run-once test counts"
    assert ("use `{securityScanHelper}` (SKF's `skf-security-scan.py` helper under the module root) and, from "
            '`{project-root}`, run `uv run {securityScanHelper} run --package "{skill_package}"`') in scan
    assert ("It runs SKF's built-in security checks, which need no account or token, so every update scans the "
            "package") in scan
    for stale in ("Snyk", "SNYK", "token is set"):
        assert stale not in seven, stale
    quick = _read(QUICK_WRITE)
    reading = "rely on the JSON it prints, never on an exit code."
    assert reading in scan and reading in quick, "read as Quick Skill reads it"
    for row in ("`Security: PASS ({note})` for `pass`",
                "`Security: WARN ({note}: {each findings[] entry's text})` for `warn`, each finding an advisory "
                "warning",
                "`Security: SKIP ({note})` for `skipped`",
                "When `{securityScanHelper}` is missing, record `Security: SKIP (skf-security-scan.py "
                "missing)`"):
        assert row in scan, row
    # A failed SKF Skill Check never skips the scan.
    assert "Security: SKIP (skill-check unavailable)" not in seven
    # The row the Validation Summary takes: the first word the report maps, the note after it.
    assert ("`Diff`, and `Security` as the security scan rule above reads it (its first word `PASS`, `WARN` or `SKIP`, "
            "its note in parentheses after it)") in seven
    for stale in ("finding code", "mcp-scan", "(#892)", "security[]", "skill-check.stderr` and the exit code"):
        assert stale not in seven, stale
    assert "\u2014" not in run + scan and "\u2013" not in run + scan
    frontmatter = _frontmatter(_read(VERIFY))
    assert yaml.safe_load(frontmatter)["securityScanHelper"] == _module_path("skf-security-scan.py")
    assert "§7 runs it on" in _comment_before(frontmatter, "securityScanHelper")


def test_write_rereads_skill_md_when_fix_changed_it():
    """#901: §7 hashes SKILL.md before the guard's capture and again after its verify-restore, and syncs the
    in-context copy when the hashes differ or one is missing; the hashes, not the port's `fixes[]`, stay the record."""
    text = _read(VERIFY)
    assert "fixed[]" not in text
    assert yaml.safe_load(_frontmatter(text))["hashContentHelper"] == _module_path("skf-hash-content.py")
    assert "§7 also runs its `hash` subcommand" in _comment_before(_frontmatter(text), "hashContentHelper")
    seven = _slice(text, "### 7. Run Post-Write Validation", "### 8.")
    call = '`uv run {hashContentHelper} hash "{skill_package}/SKILL.md"`'
    assert seven.count(call) == 2
    before = _slice(seven, "- **Hash before --fix:**", "\n")
    run = _slice(seven, '- Run `uv run {skillCheckHelper} check "{skill_package}" --fix --format json --profile parity '
                 "--skill-dir-name '{skill_name}'`", "\n")
    sync = _slice(seven, "- **Context sync after --fix:**", "\n")
    assert seven.index(before) < seven.index(run) < seven.index(sync)
    assert f"before the §0 guard's `capture` for the `--fix` call below, run {call}" in before
    assert "keep the `content_hash` it prints" in before
    assert "and the remaining `diagnostics[]`, from `{run_dir}/skill-check.json`" in run
    for needle in (f"after that call's `verify-restore`, run {call} again",
                   "When the `content_hash` it prints differs from the one kept before the call, or either `hash` call "
                   "printed no `content_hash`, re-read SKILL.md into the in-context copy"):
        assert needle in sync, needle
    assert "{skillCheckHelper}" not in before + sync, "SKF Skill Check runs only in the calls the run-once test counts"


def test_write_guard_reads_the_snapshot_from_the_run_folder():
    """#951: §7's one guard block, which wraps --fix, the body split and split-body --write, stages the description
    snapshot in the run folder and reads it back with --captured-file, so no shell string carries the description;
    §0 says so, and its empty-snapshot re-run writes the in-context value to the same file, never with `echo`."""
    write = _read(VERIFY)
    assert "--captured-description" not in write
    seven = _slice(write, "### 7. Run Post-Write Validation", "### 8.")
    for line in ('uv run {descriptionGuardHelper} capture "{skill_package}/SKILL.md" > "{run_dir}/description-guard.json"\n',
                 'uv run {descriptionGuardHelper} verify-restore "{skill_package}/SKILL.md" \\\n'
                 '    --captured-file "{run_dir}/description-guard.json"\n'):
        assert seven.count(line) == 1, line
    zero = _slice(write, "### 0. Description Guard Protocol", "**Description Guard population**")
    outputs = _slice(zero, "**Guard outputs.**", "\n")
    assert "to `{run_dir}/description-guard.json`, and each `verify-restore` reads it there with `--captured-file`, " \
           "so the description never passes through a shell string" in outputs
    assert "Bind `{guarded_description}` ← that file's `description`." in outputs
    rule = _slice(zero, "**Empty-snapshot rule.**", "\n")
    for needle in ("refuses an empty or whitespace-only description in `{run_dir}/description-guard.json`, and a file "
                   "it cannot read (exit 1, file untouched)",
                   "to `{run_dir}/description-guard.json` with a file write, never `echo`",
                   "run the same `verify-restore` line again",
                   "`description_guard_refused: empty-capture`"):
        assert needle in rule, needle


def test_scope_reconciliation_asks_only_what_a_promotion_can_change():
    """storybook v11.0.6: all 452 of §1c's candidates were plain paths the brief's globs already decided, 302 taken by
    a scope.include glob and 150 left out by a scope.exclude glob, which wins over the include a promotion appends;
    and one `amend` call per decision took 10m44s. §1c honors both globs and writes every decision in one call."""
    one_c = _slice(_read(RECONCILE), "### 1c.", "This step auto-proceeds")
    for needle in ("a `scope.include` glob already takes the path and no `scope.exclude` glob does (`covered_by` names "
                   "that glob)",
                   "or a `scope.exclude` glob takes the path (`excluded_by` names that glob). An exclude wins over every "
                   "`scope.include` glob, the one [P] would append included, so a promotion could not bring such a path "
                   "in: only narrowing the exclude with skf-brief-skill can.",
                   "{E} left out by a scope.exclude glob.\"`",
                   "`{E}` `summary.excluded_count`",
                   "covered: C, excluded: E, covered_paths: [{path, glob}], excluded_paths: [{path, glob}], "
                   "decisions:",
                   # 1377 review: a covered file that did not change is extracted only through a promotion
                   '--covered-amendments "{run_dir}/covered-amendments.json"',
                   'uv run {writeSkillBriefHelper} amend --target "{brief_path}" < "{run_dir}/covered-amendments.json"',
                   "Write it in every mode, headless included: it adds no file to the scope, which already takes each.",
                   "and step 1 recorded its promotion.",
                   "§1c does not call `amend` once per decision, as §1b does.",
                   "Once every unresolved candidate is decided, headless deferrals included, write them all with one "
                   "`amend` call",
                   "Before a [U] halt, write the decisions made so far the same way, so the next run replays them",
                   "add one `brief-not-amended: {path}: {its stderr, or skf-write-skill-brief.py is missing}` warning "
                   "per path the call held"):
        assert needle in one_c, needle


def test_the_evidence_records_live_in_the_run_folder():
    """The scope and targeted re-extraction records write §4 renders sit in the run folder, not in context, so a
    compacted context still reports a decision the run made (Workflow Rules: the run log)."""
    sink = "`{run_dir}/evidence-records.jsonl`"
    detect = _read(DETECT)
    for path, key, section, end in ((RECONCILE, "authoritative_files_mirror", "### 1b.", "### 1c."),
                                    (RECONCILE, "scope_reconciliation_pre", "### 1c.", "This step auto-proceeds"),
                                    (DETECT, "scope_reconciliation_post", "#### 2.2", "### 3.")):
        body = _slice(_read(path), section, end)
        assert f"to {sink} as one JSON line keyed `{key}`" in body, key
    assert f"to {sink} the same way, and proceed to §3" in _slice(detect, "- **[C] Continue:**", "\n")
    appends = _slice(_read(GAP_CHECK), "With `--evidence` it appends", "Act on its `status`")
    assert f"to {sink} as one JSON line keyed `targeted_reextraction`" in appends
    assert "in workflow context" not in appends
    population = _slice(_read(WRITE), "**Scope and Targeted Re-Extraction population:**", "\n")
    assert f"read {sink}" in population and "`none` for a key no line holds" in population
    assert "kept for the evidence report" not in population
    # #1192 architecture-5: a repair's structural fixes, metadata patches, their outcomes and its reclassified
    # exports are records in the same file, never lines kept for an update report that had no slot for them
    merge = _read(MERGE)
    for key, start, end in (("structural_fix", "**Priority 8:", "**Priority 8b:"),
                            ("metadata_patch", "**Priority 8b:", "### 4. Check for Conflicts")):
        assert f"to {sink} as one JSON line keyed `{key}`" in _slice(merge, start, end), key
    assert "Record in the update report:" not in merge
    two = _slice(_read(WRITE), "### 2. Prepare the Write Inputs", "### 3.")
    assert f"to {sink} as one JSON line keyed `metadata_patch_outcome`" in two
    dropped = _read(WRITE_META)
    assert f"append one more `metadata_patch_outcome` line to {sink}, with `outcome` `dropped`" in dropped
    written = _slice(_read(GAP_CHECK), "   - **`written`:** keep its `counts` for §5", "\n")
    assert f"to {sink} as one JSON line keyed `reclassified`" in written
    assert "goes to merge as a `metadata update`" not in written and "nothing goes to merge for it" in written


REPAIR_RECORD_KEYS = {"structural_fix", "metadata_patch", "metadata_patch_outcome", "reclassified"}


def test_write_runs_in_its_numbered_order():
    """#1192 architecture-2 and leanness-7: §2 prepares what §3's `apply` and §3b's `metadata` call read, §3 runs
    `apply` once, and §3b computes the stats from, and relabels, the map `apply` wrote, so a model that follows the
    numbering runs `apply` once and §3b's relabels stand in the final map. The rescope bullet with no action, the
    version rule merge.md already states and the not-public.json nothing reads are gone."""
    write = _read(WRITE)
    titles = re.findall(r"^### (\d+[a-z]?)\. (.+)$", write, re.M)
    assert titles == [("1", "Verify SKILL.md Write"),
                      ("2", "Prepare the Write Inputs"), ("3", "Write Updated provenance-map.json"),
                      ("3b", "Write Updated metadata.json"), ("4", "Write Updated evidence-report.md"),
                      ("5", "Regenerate context-snippet.md")]
    # §0, which §7 runs, opens verify-publish.md (#1196)
    assert re.findall(r"^### (\d+[a-z]?)\. (.+)$", _read(VERIFY), re.M)[0] == ("0", "Description Guard Protocol")
    two = _slice(write, "### 2. Prepare the Write Inputs", "### 3.")
    three = _slice(write, "### 3. Write Updated provenance-map.json", "### 3b.")
    three_b = _read(WRITE_META)
    assert "run §3's `apply` first" not in write and "For gap-driven rescopes" not in write
    # one `apply`, in §3, before every call that reads the map or the lists it wrote
    apply_call = "uv run {buildChangeManifestHelper} apply"
    assert write.count(apply_call) == 1 and apply_call in three
    for call in ("| uv run {renderMetadataStatsHelper}", "uv run {verifyProvenanceCompletenessHelper} relabel",
                 "uv run {buildChangeManifestHelper} metadata", "uv run {compareDocHashesHelper} refresh-hashes"):
        assert call in three_b and call not in two and call not in three, call
    # §3b loads write-metadata.md, which holds those calls, after §3's `apply` (#1196)
    assert write.index(apply_call) < write.index("follow `references/write-metadata.md`")
    assert "**Invoke**: the helper reads the `entries[]` of the map write.md §3's `apply` wrote" in three_b
    # §2 binds every value §3 reads from it, so §3 never waits on a later section
    assert two.index(WRITE_TWO_LEAD) < two.index("- Bind `{generation_date}` ←") < two.index(
        "pass `--source-commit \"{record_commit}\"` to §3's `apply` and §3b's `metadata` call, and, when "
        "`{target_ref_override}` is set, `--source-ref='{target_ref}'` to both") < two.index(
        "With `{record_commit}` unset pass neither: `metadata` keeps both as metadata.json records them, and `apply` "
        "writes the same two to the map")
    assert "`{generation_date}` is the value §2 bound" in three
    assert "{map_source_commit}" not in write and "{map_source_ref}" not in write
    for flag in ("--generation-date='{generation_date}'", '[--source-commit "{record_commit}"]',
                 '[--source-ref=\'{target_ref}\']', '--metadata-in "{skill_package}/metadata.json"'):
        assert flag in _apply_call(), flag
    # the version is one line, which §8 and §8a still read as `{version}`
    version = [line for line in two.splitlines() if "`--version='{new_version}'`" in line]
    assert version == ["- `--version='{new_version}'` is the version merge-write.md §6b chose; never pick another. In "
                       'gap-driven mode leave it out: the `metadata` call then keeps the `version` metadata.json records. '
                       'From here on `{version}` is `{new_version}`.']
    assert "not-public.json" not in write and "--not-public-out" not in write
    # every other section names the part that moved by its new number; §2 keeps the lock renewal and the inputs
    for stale in ("§2's `metadata`", "§2's stats", "§2's `stats`", "§2 relabels", "§2 and §6 relabel", "§2's public",
                  "§2 halts", "§2 recorded", "§2 wrote", "§2 just wrote", "§2 records", "§2 bumped", "from §2 (",
                  "§2 adds each name", "`metadata.json` (§2)", "§2's carve-out"):
        assert stale not in write, stale
    for path, stale in ((MERGE, "write.md §2/§3"), (GAP, "write.md §2's"), (GAP, "write.md §2 must"),
                        (GAP, "write.md §2 passes"), (GAP, "write.md §2 reuses"), (GAP, "relabel write.md §2"),
                        (REPORT, "(write.md §2"), (REPORT, "from §2's relabels"), (RE_EXTRACT, "write.md §2"),
                        (SKILL, "§2's by-hand"), (SCHEMA, "(write.md §2:")):
        assert stale not in _read(path), (path.name, stale)
    trigger = _slice(_read(WRITE), "- **Version changed**", "\n")
    assert "§3b's `metadata` call wrote a version other than the one the run started from" in trigger


def test_the_run_context_lives_in_the_run_folder():
    """#1192 enhancement-2: init.md §8 writes the run's mode flags, lock owner, source-tree bindings and paths to
    `{run_dir}/run-context.json` before its gate, in every mode; gap-driven.md §3 and merge.md §6b write it again with
    what they bind; Priority 8b writes its patches to a file write.md §2 reads; and SKILL.md reads a binding the
    context lost back from the run context."""
    init = _read(LOAD_BASELINE)
    eight = init[init.index("### 8. Confirmation Gate"):]
    block = _fence(eight, "cat > \"{run_dir}/run-context.json\" <<'SKF_JSON'")
    assert block.splitlines()[0] == "cat > \"{run_dir}/run-context.json\" <<'SKF_JSON'"
    payload = block.splitlines()[1]
    bare = set(re.findall(r'(?<!")\{([a-z_]+)\}', payload))
    assert bare == {"headless_mode", "degraded_mode", "detect_only_mode", "dry_run_mode", "allow_workspace_drift",
                    "allow_degraded", "source_moved", "tree_timeout"}
    filled = re.sub(r"\{[a-z_]+\}", "null", re.sub(r'"\{[a-z_]+\}"', '"x"', payload))
    doc = json.loads(filled)
    assert list(doc) == [
        "skill_name", "baseline_version", "forge_tier", "update_mode", "headless_mode", "degraded_mode",
        "detect_only_mode", "dry_run_mode", "allow_workspace_drift", "allow_degraded", "test_report_path",
        "test_report_run_id", "test_report_cap", "only_gaps", "target_ref_override", "source_root_override", "lock_owner",
        "skill_package",
        "forge_version",
        "provenance_map_path", "manual_inventory", "source_root", "source_repo", "source_ref", "source_commit",
        "source_tree_status", "source_tree", "workspace_clone", "target_ref", "target_commit", "local_head_commit",
        "local_drift_status", "source_moved",
        "source_diff_status", "source_changed_files", "tree_timeout", "source_version_detected", "source_display",
        "source_commit_line"]
    # write.md §2 rebinds `{version}` to the new version, so a read-back would name the old one
    assert "version" not in doc
    assert "in every mode (`--detect-only` and `--dry-run` too)" in eight
    assert eight.index("cat > \"{run_dir}/run-context.json\"") < eight.index("Present \"**Select:**") \
        < eight.index("uv run {emitEnvelopeHelper} record --workflow skf-update-skill")
    # gap-driven.md §3 adds what it binds, the moment it binds it
    bind = _slice(_zero_a(), "Bind `{workspace_drift_status}` ← `status`", "\n")
    rewrite = bind[bind.index("`{pinned_short_sha}` ←"):]
    for token in ("`{run_dir}/run-context.json`", "`workspace_drift_status`", "`head_short_sha`",
                  "`pinned_short_sha`", "keeping every other key as the file holds it"):
        assert token in rewrite, token
    # merge.md §6b adds the new version and the paths it rebound, in every mode, once its writes are done
    six_b = _slice(_read(MERGE_WRITE), "### 6b. Write Merged Files to Disk", "### 7.")
    context = _slice(six_b, "**Rewrite the run context**", "\n")
    for token in ("in every mode", "`{run_dir}/run-context.json`", "`new_version`", "`skill_package`",
                  "`forge_version`", "`manual_inventory`", "keeping every other key as the file holds it"):
        assert token in context, token
    assert (six_b.index("7. **Rebind**") < six_b.index("4. **Move the moved exports' citations**")
            < six_b.index("**Rewrite the run context**") < six_b.index("**Do NOT write here:**"))
    # SKILL.md's rule reads it back
    rules = _slice(_read(SKILL), "## Workflow Rules", "## Stages")
    rule = "- **Run context.** A binding lost from context is read back from `{run_dir}/run-context.json`."
    assert rule in rules and rules.index("- **Run log.**") < rules.index(rule)
    # Priority 8b's patches are a file write.md §2 reads, never a list kept in context
    merge = _read(MERGE)
    assert "in workflow context as `metadata_patches[]`" not in merge
    p8b = _slice(merge, "**Priority 8b:", "### 4. Check for Conflicts")
    patches = _fence(p8b, "cat > \"{run_dir}/metadata-patches.json\" <<'SKF_JSON'").splitlines()[1]
    staged = json.loads(patches.replace("<its value as JSON>", "1"))
    assert list(staged) == ["metadata_patches"] and list(staged["metadata_patches"][0]) == ["gap_id", "summary", "set"]
    assert "write no `metadata-patches.json`" in p8b
    two = _slice(_read(WRITE), "### 2. Prepare the Write Inputs", "### 3.")
    assert "When merge Priority 8b wrote `{run_dir}/metadata-patches.json`" in two and "no file, no patch" in two


def test_every_repair_record_has_a_slot_in_both_reports():
    """#1192 architecture-5: every record merge.md appends to the evidence records, and the patch outcomes and
    reclassified exports beside them, has a row in write.md §4's Repairs Applied block and a slot in the update
    report's **Repairs applied:** line, so a repair's whole output reaches the user. Rows no line holds read `none`,
    and the update report adds no line when the repair recorded none."""
    merge = _read(MERGE)
    appended = set(re.findall(r"as one JSON line keyed `([a-z_]+)`", merge))
    keys = appended | {"metadata_patch_outcome", "reclassified"}
    assert appended and keys == REPAIR_RECORD_KEYS
    write = _read(WRITE)
    template = _slice(write, "### Scope and Targeted Re-Extraction\n", "### Description Guard\n")
    block = _slice(template, "### Repairs Applied\n", "### Validation Summary\n")
    rows = re.findall(r"^- [A-Z][a-z ]+: \{([a-z_]+), or none\}$", block, re.M)
    assert sorted(rows) == sorted(keys)
    population = _slice(write, "**Repairs Applied population:**", "\n")
    for key in keys:
        assert f"`{key}`" in population, key
    assert "`none` for a row no line holds (or when the file does not exist)" in population
    applied = _slice(_read(REPORT), "### Changes Applied", "### Export Changes")
    repairs = _slice(applied, "{when `{run_dir}/evidence-records.jsonl` holds a", "\n")
    for key in keys:
        assert f"`{key}`" in repairs, key
    assert "**Repairs applied:** each `structural_fix` as `{summary} at {file}:{line}`" in repairs
    assert repairs.endswith("}") and applied.index("**Not repaired by this run:**") < applied.index(repairs)
    # a promoted doc is already in step 2's authoritative_files_mirror record, which §4 renders (Priority 6, #1195)
    p6 = _slice(merge, "**Priority 6", "**Priority 8:")
    assert ("each document reconcile-scope.md §1b promoted, through its `authoritative_files_mirror` record" in p6
            and "No report entry." not in p6)
    # a structural fix is recorded where it lands; a POSITION conflict edits nothing, so it records nothing
    p8 = _slice(merge, "**Priority 8:", "**Priority 8b:")
    assert "`structural_fix: {gap_id, summary, file, line}`" in p8
    assert "An edit this priority skips for Priority 4's rewrite, or flags as a POSITION conflict, adds none." in p8
    # §2 leaves out a field the call writes and exports[]; the call keeps the field a patch set and names a stats
    # key it drops by its name under `stats`, the `<key>` §3b's dropped line reads
    two = _slice(write, "### 2. Prepare the Write Inputs", "### 3.")
    for token in ("Leave out a field §3b's `metadata` call writes", "and `exports[]`, which §3's `apply` builds",
                  "`outcome` `applied` with `why` null, or `left-out` with `why` the reason"):
        assert token in two, token
    manifest = _module(BUILD_MANIFEST, "skf_build_change_manifest_repairs_prose")
    patched = {"exports": [], "homepage": "https://example.org/lib",
               "stats": {"effective_denominator": 4, "effective_denominator_note": "four of six are public"}}
    kept, info = manifest.update_metadata(
        patched, {"exports": [], "scripts": [], "assets": []},
        {"stats": {"scripts_count": 0, "assets_count": 0}, "confidence_distribution": {}},
        version="1.0.1", generation_date="2026-10-01T10:00:00Z")
    assert kept["homepage"] == "https://example.org/lib"
    assert "effective_denominator_note" in info["dropped_stats"] and "effective_denominator_note" not in kept["stats"]
    # the helper names the reclassified export's new home, not the merge route it no longer takes
    assert "merge queues it as a metadata update" not in _read(BUILD_MANIFEST)
    assert "`reclassified` (gap-spot-check.md §4 records it for the evidence report;" in _read(BUILD_MANIFEST)


def test_the_invocation_contract_is_lifted_from_skill_md():
    """SKILL.md points at references/invocation-contract.md, which holds the six rows; the Gates row lists the
    gates the stages raise and the Stages table marks steps 2 and 4 Conditional (#600, architecture-5)."""
    skill = _read(SKILL)
    pointer = _slice(skill, "## Invocation Contract", "## On Activation")
    assert "`references/invocation-contract.md`" in pointer and "| **" not in pointer
    # cl100k_base reads about four characters a token in this prose: #1112's bare-path rule took SKILL.md to
    # 10,131 characters, which measured 2,467 cl100k tokens. SKF 13's config step, which reads the config through
    # the preflight, took it to 10,741 characters, which measured 2,641 cl100k tokens, so 10,750 keeps it under
    # 2,650 tokens.
    assert len(skill) < 10_750, len(skill)
    contract = _read(CONTRACT)
    rows = re.findall(r"^\| \*\*(\w+)\*\* \|", contract, re.M)
    assert rows == ["Inputs", "Flags", "Gates", "Outputs", "Concurrency", "Headless"]
    gates = _slice(contract, "| **Gates** |", "\n")
    for token in ("step 1b: load-baseline.md §4's degraded-rebuild gate [D]/[X]",
                  "Confirm Gate [C] (load-baseline.md §8)",
                  "step 2a, each only when triggered: reconcile-scope.md §1b's promote prompt and §1c's "
                  "scope-expansion prompt [P]/[S]/[U]",
                  "step 2, only when triggered: detect-changes.md §2.2's deletion-ratio gate [C]/[B]/[A]",
                  "step 4: merge.md §4's [K]/[R]/[E] for each [MANUAL] conflict (headless: [K] for a POSITION "
                  "conflict, recorded as `merge.manual-conflict`; an ORPHAN conflict halts "
                  "`halted-for-manual-mismatch` before anything is written); a clean or resolved merge goes straight "
                  "to write |"):
        assert token in gates, token
    assert "Confirm Gate [C] only after" not in gates  # #1194: merge.md §8 asks nothing
    assert "[C if clean merge" not in contract
    assert "at step 6 or at a HALT" in _slice(contract, "| **Headless** |", "\n")
    stages = _slice(skill, "## Stages", "## Invocation Contract")
    assert "| 2 | Detect Changes | references/detect-changes.md | Conditional" in stages
    assert "| 4 | Merge | references/merge.md | Conditional (§4 asks on a [MANUAL] conflict) |" in stages


def test_merge_routes_to_write_with_one_progress_line():
    """merge §7 shows one line, not a table report.md repeats; §8 routes to write (#599 leanness-9), asking nothing
    (#1194)."""
    merge = _read(MERGE_WRITE)
    seven = _slice(merge, "### 7. Report Progress", "### 8.")
    assert "| Metric | Count |" not in seven and "The report (step 6) shows the full counts" in seven
    assert merge.count("### 8. Route to Write") == 1
    eight = merge[merge.index("### 8. Route to Write"):]
    assert "go straight on, since §6b has written the merge" in eight and "Validation" not in eight
    assert "Edit/Write tools commit on call" not in merge
    for path, heading, end in ((DETECT, "### 5. Display Change Summary and Route", "This step auto-proceeds"),
                               (RE_EXTRACT, "### 5. Display Extraction Summary and Auto-Proceed", "### 6.")):
        section = _slice(_read(path), heading, end)
        assert "| Count |" not in section and "Display one line" in section, path.name
    # gap-driven.md §2 lists the gaps §1 did not route; detect-changes, which a repair never loads, keeps no copy
    assert "list each gap §1 did not route" in _slice(_read(GAP), "### 2.", "### 3.")
    assert "gap" not in _slice(_read(DETECT), "### 5. Display Change Summary and Route", "- **`detect_only_mode")
    assert "below the table" not in _read(DETECT)
    one_a = _slice(_read(REPORT), "### 1a. Handle Detect-Only Mode", "### 1b.")
    assert "§2's Changes Applied table" in one_a and "summary table from detect-changes.md" not in one_a
    assert "(routed here from detect-changes.md §5 or gap-driven.md §2)" in one_a


def test_persistent_facts_default_can_be_dropped():
    """customize.toml keeps the project-context.md default and says how to drop it; SKILL.md applies the `!`
    entry; the header names the override files from {project-root} (#596 update part)."""
    import tomllib

    toml_text = _read(UPDATE / "customize.toml")
    data = tomllib.loads(toml_text)["workflow"]
    assert data["persistent_facts"] == ["file:{project-root}/**/project-context.md"]
    assert "# Team overrides:     {project-root}/_bmad/custom/skf-update-skill.toml" in toml_text
    assert "# Personal overrides: {project-root}/_bmad/custom/skf-update-skill.user.toml" in toml_text
    assert '#   persistent_facts = ["!file:{project-root}/**/project-context.md"]' in toml_text
    assert "(uv probe, config load)" not in toml_text
    activation = _slice(_read(SKILL), "4. **Resolve workflow customization.**", "5. Load")
    assert ("(the bundled default loads every `project-context.md` under `{project-root}`, except in "
            "a folder its comment in `customize.toml` lists, such as `node_modules`, another git repository or "
            "`{project-root}/_bmad-output/.skf-run/`; if the resolver ran, `--facts` has applied each `!` entry, "
            "which drops each earlier entry it names, and expanded each glob") in activation


def test_activation_runs_the_resolver_through_uv_and_records_its_failure():
    """#595 option (a): the resolver runs under uv with --project-root, so a bare
    python3 older than 3.11 no longer drops the overrides silently; a failure
    prints one warning and lands in the run log, which step 3 created, through
    a file, since a resolver error can hold quotes. #603: headless_mode is read
    from the sidecar's preferences.yaml."""
    activation = _slice(_read(SKILL), "4. **Resolve workflow customization.**", "5. Load")
    assert ('uv run {resolveCustomizationHelper} --skill "{skill-root}" '
            '--project-root "{project-root}" --key workflow') in _fence(activation,
                                                                     "uv run {resolveCustomizationHelper}")
    assert "{project-root}/_bmad/scripts/resolve_customization.py" not in _read(SKILL)
    flow = " ".join(activation.split())
    for token in ("It merges the bundled `{skill-root}/customize.toml` with "
                  "`{project-root}/_bmad/custom/skf-update-skill.toml` (team overrides, committed) and `.user.toml` "
                  "(personal overrides, gitignored).",
                  "When it exits non-zero, prints no JSON or is missing, print one line, "
                  "`[activation/warn] customization_resolver_unavailable: <reason>` (`<reason>`: its first stderr "
                  "line, `SKF helper skf-resolve-customization.py not found` when the "
                  "script is missing, `no JSON` when it printed none).",
                  "If the resolver cannot run, read `{skill-root}/customize.toml` alone and use its bundled "
                  "defaults: the `{project-root}/_bmad/custom/` overrides do not apply to this run.",
                  "write `customization_resolver_unavailable: <reason>` to `{run_dir}/resolver-warning.txt` with a "
                  "file write", "never echo it or type it into an argument"):
        assert token in flow, token
    assert "`warnings[]`" not in activation, "the run log, never context, holds the warning"
    # #601: no bare `_bmad/` path is left for the path-standards scan to flag.
    assert re.search(r"(?<!\{project-root\}/)_bmad/", activation) is None
    record = re.search(r"run `(uv run \{emitEnvelopeHelper\} record [^`]+)`", flow).group(1)
    assert record == ('uv run {emitEnvelopeHelper} record --run-dir "{run_dir}" --warning '
                      '"$(cat "{run_dir}/resolver-warning.txt")"')
    two = _slice(_read(SKILL), "2. **Resolve `{headless_mode}`**", "3. **")
    assert "`headless_mode: true` in `{sidecar_path}/preferences.yaml`" in two


WARNING_RULE = "**Warnings go to the run log.**"
STAGE_RECORD = 'uv run {emitEnvelopeHelper} record --run-dir "{run_dir}" --warning "$(cat "{run_dir}/warning.txt")"'
WARNING_RULE_LINE = (WARNING_RULE + " Record each warning this step adds to `warnings[]` the moment it is raised: "
                     "write its text to `{run_dir}/warning.txt` with a file write (a warning can hold quotes, `$` or "
                     "backticks), then, from `{project-root}`, run `" + STAGE_RECORD + "`. The halt line and the "
                     "result line read warnings only from `{run_dir}/warnings.jsonl`.")
# A step raises a warning where it says to add one to `warnings[]`.
RAISES_WARNING = re.compile(r"\b[Aa]dd\b[^\n]*?to `warnings\[\]`")


# #1196: a sub-reference records its warnings by the rule of the stage that loads it
SUB_REFERENCES = {WRITE_META.name: WRITE.name, BODY_SPLIT.name: VERIFY.name}


def _stage_warning_rules() -> dict[str, str]:
    """The run-log rule each references/*.md file that raises a warning outside that rule states, by file name:
    its lines that carry the rule, less a list bullet, joined ('' when it states none). A sub-reference counts
    with the stage that loads it."""
    rules = {}
    for path in sorted(REFS.glob("*.md")):
        if path.name in SUB_REFERENCES:
            continue
        lines = _read(path).splitlines()
        if any(RAISES_WARNING.search(line) for line in lines if WARNING_RULE not in line):
            rules[path.name] = "\n".join(line.removeprefix("- ") for line in lines if WARNING_RULE in line)
    return rules


def test_every_stage_records_the_warnings_it_raises():
    """Step 5b gate run 4 architecture-1: a step that adds a warning to `warnings[]` records it in the run log as
    it raises it, as each gate records its decision, so the halt line and the result line, which read warnings
    only from `{run_dir}/warnings.jsonl`, carry it after a long run's context is compacted."""
    rules = _stage_warning_rules()
    assert set(rules) >= {"init.md", "load-baseline.md", "reconcile-scope.md", "detect-changes.md", "gap-driven.md",
                          "gap-spot-check.md", "re-extract.md", "merge.md", "merge-write.md", "write.md",
                          "verify-publish.md", "report.md"}
    for sub, loader in SUB_REFERENCES.items():
        assert RAISES_WARNING.search(_read(REFS / sub)), sub
        assert f"every warning follows {loader}'s **Warnings go to the run log** rule" in _read(REFS / sub), sub
        assert loader in rules, sub
    # each states the one rule once, word for word: a copy that drifts from the others fails here
    assert set(rules.values()) == {WARNING_RULE_LINE}, rules
    # after its halt procedure and before its first section; report.md, which has no halt procedure, as one of its
    # Rules
    for name in rules:
        text = _read(REFS / name)
        if name == REPORT.name:
            assert f"- {WARNING_RULE}" in _slice(text, "## Rules", "## Steps")
        else:
            steps = _slice(text, "## Steps", "\n### ")
            assert HALT_PROCEDURE in steps and steps.index(HALT_PROCEDURE) < steps.index(WARNING_RULE), name
    # merge.md raises one warning, §6b's `version-folder-skipped` (#1193), so it carries the rule too; no file
    # carries one it does not need
    assert "`version-folder-skipped: " in _slice(_read(MERGE_WRITE), "**Skip an emptied version folder.**", "\n")
    assert {path.name for path in REFS.glob("*.md") if WARNING_RULE in _read(path)} == set(rules)
    # SKILL.md's Run log rule leaves the call to the step that names it: its old inline form, `--warning "<text>"`,
    # breaks on the quotes, `$` and backticks a warning can hold
    run_log = _slice(_read(SKILL), "- **Run log.**", "\n")
    assert "with the `record` call that step names" in run_log
    assert "--warning" not in run_log and '--warning "<text>"' not in _read(SKILL)
    # verify-publish.md §6 records its own provenance WARNs; write.md §3 already recorded the spot-check warnings,
    # so §6 adds none again
    six = _slice(_read(VERIFY), "### 6.", "### 7.")
    assert "write.md §3 recorded `{provenance_spot_check_warnings}` already." in six
    assert "each entry of `{provenance_spot_check_warnings}`" not in six and "the envelope's `warnings[]`" not in six
    # report.md §5's workspace-clone note reads the run log, never an in-context list
    five = _slice(_read(REPORT), "### 5. Workflow Chaining Recommendations", "### 5b.")
    assert "When `{run_dir}/warnings.jsonl` holds a `workspace-clone-not-updated:` line, add:" in five
    assert "When `warnings[]` holds" not in _read(REPORT)


@pytest.mark.skipif(os.name == "nt" or shutil.which("bash") is None, reason="POSIX shell")
def test_the_recorded_resolver_warning_keeps_its_quotes(tmp_path):
    """The documented record calls, run by bash: On Activation's resolver reason and a stage's warning reach the
    run's warnings sink whole, quotes, `$` and backticks included."""
    flow = " ".join(_slice(_read(SKILL), "4. **Resolve workflow customization.**", "5. Load").split())
    record = re.search(r"run `(uv run \{emitEnvelopeHelper\} record [^`]+)`", flow).group(1)
    [rule] = set(_stage_warning_rules().values())
    stage = re.search(r"run `(uv run \{emitEnvelopeHelper\} record [^`]+)`", rule).group(1)
    run_dir = tmp_path / "skf-update-skill-abcd1234"
    run_dir.mkdir()

    def run(call: str) -> None:
        command = (call.replace("uv run {emitEnvelopeHelper}",
                                f"{shlex.quote(sys.executable)} {shlex.quote(EMITTER.as_posix())}")
                   .replace("{run_dir}", run_dir.as_posix()))
        done = subprocess.run(["bash", "-c", command], capture_output=True, timeout=30)
        assert done.returncode == 0, done.stderr

    reason = "exit 3: No module named 'tomllib' in \"$HOME\" `x`"
    (run_dir / "resolver-warning.txt").write_bytes(f"customization_resolver_unavailable: {reason}".encode("utf-8"))
    run(record)
    warning = "source-not-fetched: fatal: unable to access 'https://h/r.git/' as \"$USER\" `id` $(id)"
    (run_dir / "warning.txt").write_bytes(warning.encode("utf-8"))
    run(stage)
    sink = (run_dir / "warnings.jsonl").read_text(encoding="utf-8").splitlines()
    assert [json.loads(line) for line in sink] == [f"customization_resolver_unavailable: {reason}", warning]


def test_skill_md_routes_the_gap_driven_branch_and_names_its_files():
    """#600: gap-driven.md is a Stages row of its own, reached from init.md §8
    under gapDrivenStepFile in place of steps 2 and 3, and it chains to merge.md
    by its own nextStepFile. #601: the Conventions say how module-level and
    sibling-skill paths resolve, and name gap-driven.md's create-skill files."""
    skill = _read(SKILL)
    stages = _slice(skill, "## Stages", "## Invocation Contract")
    assert ("| 2g | Gap-Driven Repair (only when `update_mode` is gap-driven: with 3g, in place of steps 2a to 3) | "
            "references/gap-driven.md | Conditional (§1 rule R1 asks [D]/[R] when a gap's remediation names "
            "removal) |") in stages
    assert "| 3g | Gap Spot-Check | references/gap-spot-check.md | Yes |" in stages
    # Rule R1 prompts, so neither the row nor §5 claims the step never asks.
    gap = _read(GAP)
    assert '"[D] Document the export / [R] Rescope (remove from the public surface)"' in _slice(gap, "- **R1:", "\n")
    route = _slice(_read(GAP_CHECK), "### 5. Display the Repair Summary and Route", "- **`dry_run_mode")
    assert "This step asks nothing after gap-driven.md §1's rule R1 prompts." in route
    assert "no user choices" not in route
    # #1196: load-baseline.md, which holds §8, routes the repair; gap-driven.md hands it to gap-spot-check.md
    assert yaml.safe_load(_frontmatter(_read(LOAD_BASELINE)))["gapDrivenStepFile"] == "gap-driven.md"
    assert yaml.safe_load(_frontmatter(_read(GAP)))["nextStepFile"] == "gap-spot-check.md"
    assert yaml.safe_load(_frontmatter(_read(GAP_CHECK)))["nextStepFile"] == "merge.md"
    conventions = _slice(skill, "## Conventions", "## Role")
    assert ("chained by each file's frontmatter `nextStepFile` (load-baseline.md §8 loads `gap-driven.md` through "
            "`gapDrivenStepFile` instead when `update_mode` is `gap-driven`)") in conventions
    assert ("- **Module-level path exception:** bare paths beginning with `knowledge/` or `shared/` resolve from the "
            "SKF module root ({project-root}/_bmad/skf/scripts/), not the skill root") in conventions
    assert "in dev" not in conventions and "src/" not in conventions
    assert ("- **Other SKF skills:** no stage reads another skill's folder: files several skills read sit in "
            "`shared/references/`.") in conventions
    # the shared-rules bullet points at each stage's frontmatter, which names the shared files (#1195)
    coupling = _slice(skill, "- **Shared extraction rules:**", "\n")
    assert "each named in the stage's frontmatter or where the stage reads it" in coupling
    assert not re.search(r"[\w-]+\.md", coupling), coupling
    front = yaml.safe_load(_frontmatter(_read(GAP_CHECK)))
    for key in ("extractionPatternsData", "tierDegradationRulesData"):
        assert front[key].startswith("shared/references/"), key


def test_the_rule_files_hold_no_copy_of_merge():
    """No static rule file sits beside merge.md: merge-conflict-rules.md went since its rows only repeated
    merge.md's Rules and §4 (#600 architecture-8), and manual-section-rules.md went once merge.md §2 took its two
    marker rules merge.md did not state (#1195 architecture-8)."""
    for gone in ("merge-conflict-rules.md", "manual-section-rules.md"):
        assert not (REFS / gone).exists(), gone
    merge = _read(MERGE)
    for gone in ("mergeConflictRulesFile", "merge-conflict-rules", "manualSectionRulesFile", "manual-section-rules"):
        assert gone not in merge, gone
    assert "manualSectionRulesFile" not in _read(INIT) and "rules file" not in _read(SKILL)



# --------------------------------------------------------------------------
# #1193: init and scope resolve and record the run's inputs through helpers
# --------------------------------------------------------------------------

LOAD_PROVENANCE = SRC / "bmod-skf" / "scripts" / "skf-load-provenance.py"
WRITE_BRIEF = SRC / "bmod-skf" / "scripts" / "skf-write-skill-brief.py"
BUILD_MANIFEST = SRC / "bmod-skf" / "scripts" / "skf-build-change-manifest.py"


def _link_active(active_link: Path, version: str) -> None:
    """Create active->version, with test-skf-skill-inventory.py's junction fallback on Windows."""
    try:
        active_link.symlink_to(version)
        return
    except OSError as e:
        if os.name != "nt" or getattr(e, "winerror", None) not in (1314, 5):
            raise
        abs_target = (active_link.parent / version).resolve()
        result = subprocess.run(["cmd", "/c", "mklink", "/J", str(active_link), str(abs_target)],
                                capture_output=True, text=True, timeout=30)
        if result.returncode != 0:
            raise OSError(f"junction fallback failed: {result.stderr.strip() or result.stdout.strip()}") from e


def _version_resolution() -> str:
    return _slice(_read(INIT), "**Version-Aware Path Resolution:**", "**If `--from-test-report` was provided")


def test_init_resolves_the_version_with_the_inventory_helper(tmp_path):
    """determinism-4: §1 runs `resolve`, dispatches on its `reason` and binds every path from it, so an `active`
    link to an empty version folder no longer halts at "No SKILL.md found": the manifest's version, or with no
    manifest entry the newest version on disk, is updated."""
    init = _read(INIT)
    paths = _version_resolution()
    call = _fence(paths, "uv run {skillInventoryHelper} resolve")
    assert call.strip() == ("uv run {skillInventoryHelper} resolve \"{skills_output_folder}\" --skill '{skill_name}' "
                            '--forge-data-folder "{forge_data_folder}"')
    assert yaml.safe_load(_frontmatter(init))["skillInventoryHelper"] == _module_path("skf-skill-inventory.py")
    assert ".export-manifest.json" not in init and "Resolve the path to an absolute skill folder location" not in init
    items = re.findall(r"^(\d)\. (`[a-z-]+`(?:, `[a-z-]+`)*(?: or `[a-z-]+`)?|Any other result)", paths, re.M)
    assert items == [("1", "`manifest-and-link`, `manifest` or `link`"), ("2", "`manifest-lags-link`"),
                     ("3", "`newest-on-disk`"), ("4", "`flat-layout`"), ("5", "`missing`"),
                     ("6", "Any other result")]
    newest = _slice(paths, "\n3. `newest-on-disk`", "\n4. ")
    assert "show the helper's `detail` as an Info note and add `version-newest-on-disk: {detail}` to `warnings[]`" \
        in newest
    missing = _slice(paths, "\n5. `missing`", "\n6. ")
    for token in ("`SKILL_NOT_FOUND` or `DIR_NOT_FOUND`",
                  "HALT at once with §2's missing-SKILL.md payload and message",
                  '(halt procedure: `status: "blocked"`, `phase: "init:validate-artifacts"`, '
                  '`path: "{resolved_skill_package}/SKILL.md"`, `reason: "no SKILL.md in the skill package"`)',
                  "before the §1b lock"):
        assert token in missing, token
    other = _slice(paths, "\n6. Any other result", "\n\n")
    for token in ('phase: "init:resolve"', 'reason: "resolve-failed: {its error, or its first stderr line}"',
                  "take item 4's **Otherwise** branch",
                  "skf-skill-inventory.py is missing; ask the bmad skill to run `bmad setup skf` from the project "
                  "root"):
        assert token in other, token
    bound = _slice(paths, "**Bind** from the `resolve` object:", "\n")
    for token in ("`{active_version}` and `{baseline_version}` ← `chosen_version`",
                  "`{skill_package}` and `{resolved_skill_package}` ← `skill_package`",
                  "`{forge_version}` ← `forge_version`", "`skf-provenance-gap-dispatch.py`"):
        assert token in bound, token
    assert paths.index("\n6. Any other result") < paths.index("**Bind** from the `resolve` object:")
    # the documented call on a skill whose `active` link names an empty version folder
    skills, forge = tmp_path / "skills folder", tmp_path / "forge data"
    (skills / "lib" / "1.0.1" / "lib").mkdir(parents=True)
    (skills / "lib" / "1.0.1" / "lib" / "SKILL.md").write_bytes(b"---\nname: lib\n---\n")
    (skills / "lib" / "1.0.2").mkdir()
    _link_active(skills / "lib" / "active", "1.0.2")
    (forge / "lib" / "1.0.1").mkdir(parents=True)
    (forge / "lib" / "1.0.1" / "provenance-map.json").write_bytes(b'{"entries": []}')
    manifest = skills / ".export-manifest.json"
    manifest.write_bytes(json.dumps({"schema_version": "2", "exports": {"lib": {
        "active_version": "1.0.1", "versions": {"1.0.1": {"status": "active"}}}}}).encode("utf-8"))
    values = {"skills_output_folder": str(skills), "skill_name": "lib", "forge_data_folder": str(forge)}
    argv = _argv(call, "skillInventoryHelper", values)
    code, out = _run_script(INVENTORY_HELPER, argv)
    resolved = out["resolve"]
    assert (code, resolved["reason"], resolved["chosen_version"]) == (0, "manifest", "1.0.1"), out
    assert Path(resolved["skill_package"]) == skills / "lib" / "1.0.1" / "lib"
    assert Path(resolved["forge_version"]) == forge / "lib" / "1.0.1"
    assert Path(resolved["paths"]["provenance_map"]["path"]) == forge / "lib" / "1.0.1" / "provenance-map.json"
    # a skill never exported: the newest version on disk, with the detail the warning quotes
    manifest.write_bytes(json.dumps({"schema_version": "2", "exports": {}}).encode("utf-8"))
    code, out = _run_script(INVENTORY_HELPER, argv)
    resolved = out["resolve"]
    assert (code, resolved["reason"], resolved["chosen_version"]) == (0, "newest-on-disk", "1.0.1"), out
    assert "1.0.1 is the newest version folder" in resolved["detail"]
    # a manifest that lags the link: the link's version, whose package is on disk, with what the note quotes
    (skills / "lib" / "1.0.2" / "lib").mkdir()
    manifest.write_bytes(json.dumps({"schema_version": "2", "exports": {"lib": {
        "active_version": "1.0.1", "versions": {"1.0.1": {"status": "active"}}}}}).encode("utf-8"))
    code, out = _run_script(INVENTORY_HELPER, argv)
    resolved = out["resolve"]
    assert (code, resolved["reason"], resolved["chosen_version"]) == (0, "manifest-lags-link", "1.0.2"), out
    assert (resolved["active_version"], resolved["symlink_target"]) == ("1.0.1", "1.0.2")
    # nothing of the skill on disk: item 5's halt
    code, out = _run_script(INVENTORY_HELPER, _argv(call, "skillInventoryHelper", {**values, "skill_name": "gone"}))
    assert (code, out["code"]) == (1, "SKILL_NOT_FOUND"), out


def test_a_degraded_run_binds_its_mode():
    """architecture-3: both §4 branches that take [D] bind `update_mode: degraded`, and categories.json, the
    baseline's and the report's Mode rows and the result line carry the bound mode, never a literal `normal`."""
    init = _read(LOAD_BASELINE)
    four = _slice(init, "### 4. Load Provenance Map", "### 4b.")
    assert "- If D: set `degraded_mode = true` and `update_mode: degraded`, proceed with full extraction scope" in four
    allowed = four[four.index("**In `{headless_mode}` with `--allow-degraded`"):]
    assert "Set `degraded_mode = true` and `update_mode: degraded`, proceed with full extraction scope" in allowed
    assert ("`update_mode` is `normal` until the test-report lookup below or load-baseline.md §4b's [G] sets "
            "`gap-driven`, or load-baseline.md §4 sets `degraded`.") in _version_resolution()
    assert "| **Mode** | {update_mode} |" in _slice(init, "### 7. Present Baseline Summary", "### 8.")
    detect = _read(DETECT)
    block = _fence(detect, 'cat > "{run_dir}/categories.json"')
    assert '{"degraded_mode": <bool>, "update_mode": "{update_mode}"}' in block and '"normal"' not in block
    assert "`update_mode` (`normal` or `degraded`, as init.md and load-baseline.md §4 bound it)" in detect
    assert '"update_mode": "normal" | "gap-driven" | "degraded"' in _read(BUILD_MANIFEST)
    assert "| **Mode** | {update_mode}{mode_fallback_note} |" in _read(REPORT)
    assert "`full` for `degraded`" in _slice(_read(WRITE), "`{update_type}` follows the run's mode", "\n")


def test_the_baseline_counts_and_ages_the_map_with_the_helper(tmp_path):
    """determinism-4: §4 takes the map from §1's `resolve` and its export count and age from `normalize`, the age
    counted from the map's `last_update`, the last extraction."""
    from datetime import datetime, timedelta, timezone

    init = _read(LOAD_BASELINE)
    assert yaml.safe_load(_frontmatter(init))["loadProvenanceHelper"] == _module_path("skf-load-provenance.py")
    four = _slice(init, "### 4. Load Provenance Map", "### 4b.")
    call = _fence(four, "uv run {loadProvenanceHelper} normalize")
    for token in ("**Bind `{provenance_map_path}`** ← the `paths.provenance_map.path` of init.md §1's `resolve` object",
                  "Bind `{export_count}` ← `export_count`", "`{provenance_age_days}` ← `age_days`",
                  'phase: "init:load-provenance-map"', 'path: "{provenance_map_path}"',
                  'reason: "provenance-invalid: {its first stderr line}"', "bind both `unknown`",
                  "**If `{provenance_map_path}` is null:**"):
        assert token in four, token
    assert "fall back to" not in four and "missing at both paths" not in four
    seven = _slice(init, "### 7. Present Baseline Summary", "### 8.")
    assert "| **Provenance Age** | {provenance_age_days} days since last extraction |" in seven
    # the no-change report shows the same bound age, never one it works out again
    no_change = _slice(_read(REPORT), "### 1. Handle No-Change Shortcut", "### 1a.")
    assert "**Provenance age:** {provenance_age_days} days since last extraction" in no_change
    assert "{days}" not in no_change
    assert "In degraded mode, the Provenance Age and Exports rows read `no provenance map`." in seven
    now = datetime.now(timezone.utc)
    stamp = "%Y-%m-%dT%H:%M:%SZ"
    map_path = tmp_path / "forge data" / "provenance-map.json"
    map_path.parent.mkdir(parents=True)
    map_path.write_bytes(json.dumps({"generated_at": (now - timedelta(days=300)).strftime(stamp),
                                     "last_update": (now - timedelta(days=30, minutes=5)).strftime(stamp),
                                     "entries": [{"export_name": "a"}, {"export_name": "b"}]}).encode("utf-8"))
    argv = _argv(call, "loadProvenanceHelper", {"provenance_map_path": str(map_path)})
    code, out = _run_script(LOAD_PROVENANCE, argv)
    assert (code, out["export_count"], out["age_days"], out["age_source"]) == (0, 2, 30, "last_update"), out
    map_path.write_bytes(b"{not json")
    proc = subprocess.run([sys.executable, str(LOAD_PROVENANCE), *argv], capture_output=True, encoding="utf-8")
    assert proc.returncode == 1 and "malformed JSON" in proc.stderr


def test_a_moved_local_source_is_named_with_source_root(tmp_path):
    """enhancement-5: `--source-root` replaces a local skill's recorded folder in either mode, halts for a remote
    or docs-only skill and for a path that is no folder, warns, and step 5 records it in metadata.json, which the
    next run's §6 reads."""
    init = _read(INIT)
    handler = _slice(init, "**If `--source-root` was provided:**", "\n")
    assert "set `{source_root_override}` to its path, made absolute (a relative path is read from `{project-root}`)" \
        in handler
    assert init.index("**If `--target-ref` was provided:**") < init.index("**If `--source-root` was provided:**") \
        < init.index("**If `--detect-only` was provided:**")
    baseline = _read(LOAD_BASELINE)
    six = _slice(baseline, "### 6. Resolve the Source", "### 6b.")
    assert "`{source_root}` ← its `source_root`, the absolute path" in six
    for token in ("`{source_tree_reason}` = `source-root-needs-local-source`",
                  "\"`--source-root` applies only to a skill read from a local folder\"",
                  "first bind `{source_root}` ← `{source_root_override}`",
                  'phase: "init:resolve-source-path"', 'path: "{source_root_override}"',
                  'reason: "source-root-missing: --source-root {source_root_override} is not a folder"',
                  "Bind `{source_root}` to the path the user gives",
                  "When `{source_remote}` is false, bind `{source_root_override}` to it too",
                  "ask again until it names a folder", "re-run with --source-root <path>",
                  "Whenever `{source_root}` takes `{source_root_override}` and that folder is not the one the "
                  "`resolve` call above gave, add `source-root-overridden: {the source_root metadata.json records, "
                  "or none} -> {source_root_override}`"):
        assert token in six, token
    assert ('"target_ref_override": "{target_ref_override}", "source_root_override": "{source_root_override}"'
            in baseline)
    write = _read(WRITE)
    two = _slice(write, "- **Record the source commit**", "\n")
    assert "also pass `--source-root \"{source_root_override}\"`, gap-driven mode included" in two
    assert "and whenever `{source_root_override}` is set: the map's `source_repo` then follows" in write, "`apply`"
    call = _fence(_read(WRITE_META), "uv run {buildChangeManifestHelper} metadata")
    assert '[--source-root "{source_root_override}"]' in call
    for path in (CONTRACT, REPO_ROOT / "docs" / "workflows.md"):
        assert "`--source-root <path>`" in _read(path), path.name
    warnings = json.loads(_read(SCHEMA))["properties"]["skf_update"]["properties"]["warnings"]["description"]
    for name in ("source-root-overridden", "version-newest-on-disk", "brief-not-amended"):
        assert name in warnings, name
    # the documented metadata call records the folder the run read
    package, run_dir = tmp_path / "pkg", tmp_path / "run"
    package.mkdir()
    run_dir.mkdir()
    (package / "metadata.json").write_bytes(json.dumps({"name": "lib", "version": "1.0.0",
                                                        "source_root": "/gone/lib"}).encode("utf-8"))
    (run_dir / "metadata-lists.json").write_bytes(b'{"exports": [], "scripts": [], "assets": []}')
    (run_dir / "stats.json").write_bytes(json.dumps({"stats": {"scripts_count": 0, "assets_count": 0},
                                                     "confidence_distribution": {}}).encode("utf-8"))
    (package / "SKILL.md").write_bytes(b"---\nname: lib\ndescription: Lib.\n---\n")
    moved = (tmp_path / "moved source").as_posix()
    values = {"skill_package": str(package), "run_dir": str(run_dir), "new_version": "1.0.1",
              "generation_date": "2026-11-13T10:00:00Z", "project-root": str(tmp_path), "source_root_override": moved}
    code, out = _run_script(BUILD_MANIFEST, _argv_with(call, "buildChangeManifestHelper", values,
                                                       keep=("--source-root",)))
    assert code == 0, out
    assert json.loads((package / "metadata.json").read_bytes())["source_root"] == "moved source"


def test_scope_decisions_reach_the_brief_through_amend(tmp_path):
    """determinism-2: §1b, §1c and a repair's rescopes write the skill brief with `amend`, which keeps an empty
    include empty and records a decision once, never by hand."""
    detect, merge = _read(RECONCILE), _read(MERGE_WRITE)
    for text in (detect, merge):
        assert yaml.safe_load(_frontmatter(text))["writeSkillBriefHelper"] == _module_path("skf-write-skill-brief.py")
    one_b = _slice(detect, "### 1b.", "### 1c.")
    block = _fence(one_b, "uv run {writeSkillBriefHelper} amend")
    [call] = [line.strip() for line in block.splitlines() if "{writeSkillBriefHelper}" in line]
    assert call == "uv run {writeSkillBriefHelper} amend --target \"{brief_path}\" <<'SKF_BRIEF_DECISION'"
    for token in ("Pass `include` for [P] only", "only when that list is not empty",
                  "skips an amendment whose path and category already have that action as their latest",
                  "add `brief-not-amended: {path}: {its stderr, or skf-write-skill-brief.py is missing}` to "
                  "`warnings[]` and go on", "`amend` skips a deferral the brief already holds",
                  "write the decision with `include: [\"{path}\"]` and an amendment `action: \"promoted\"`",
                  "write the decision with no `include` and an amendment `action: \"skipped\"`"):
        assert token in one_b, token
    one_c = _slice(detect, "### 1c.", "**Record for evidence report:**")
    assert "[P] passes the path in `include` as the drift report gives it, wildcards kept" in one_c
    in_place = _slice(merge, "**Write the merged files in place**", "**Do NOT write here:**")
    rescope = _fence(in_place, "uv run {writeSkillBriefHelper} amend")
    for token in ('phase: "merge:brief-amend"', "its rollback restores the brief from the snapshot",
                  "HALT with status `halted-for-write-failure`"):
        assert token in in_place, token
    for gone in ("write the amended brief back to disk", "append `candidate.path` to `brief.scope.include`",
                 "appends the path to `scope.include`", "append its `scope.amendments[]` entry",
                 "add its path to `scope.exclude`", "write no second amendment"):
        assert gone not in detect and gone not in merge, gone
    # §1b's documented call: a promoted glob leaves an empty include empty and records the decision
    brief = tmp_path / "skill-brief.yaml"
    brief.write_bytes(b"name: lib\nscope:\n  type: full-library\n  include: []\n  exclude: []\n  notes: ''\n")
    payload = block.splitlines()[1].strip()
    for text, value in (("{path}", "docs/**/AGENTS.md"), ("promoted|skipped|deferred-headless", "promoted"),
                        ("{reason}", "r"), ("{basename}", "AGENTS.md"), ("{today ISO}", "2026-11-13")):
        payload = payload.replace(text, value)
    argv = _argv(call.split(" <<", 1)[0], "writeSkillBriefHelper", {"brief_path": str(brief)})
    proc = subprocess.run([sys.executable, str(WRITE_BRIEF), *argv], input=payload, capture_output=True,
                          encoding="utf-8")
    assert proc.returncode == 0, proc.stderr
    scope = yaml.safe_load(brief.read_text(encoding="utf-8"))["scope"]
    assert scope["include"] == [] and [a["action"] for a in scope["amendments"]] == ["promoted"]
    # merge's documented call, run twice as a re-run of the repair would: the second adds nothing
    [line] = [line.strip() for line in rescope.splitlines() if "{writeSkillBriefHelper}" in line]
    amendment = {"path": "src/internal.py", "action": "excluded", "category": "scope-expansion", "reason": "internal",
                 "date": "2026-11-13", "workflow": "skf-update-skill"}
    payload = rescope.splitlines()[1].strip().replace('"<each rescope\'s exclude>"', json.dumps("src/internal.py")) \
        .replace("<each rescope's amendment object>", json.dumps(amendment))
    argv = _argv(line.split(" <<", 1)[0], "writeSkillBriefHelper",
                 {"forge_data_folder": str(tmp_path), "skill_name": "lib"})
    (tmp_path / "lib").mkdir()
    (tmp_path / "lib" / "skill-brief.yaml").write_bytes(brief.read_bytes())
    outs = []
    for _ in range(2):
        proc = subprocess.run([sys.executable, str(WRITE_BRIEF), *argv], input=payload, capture_output=True,
                              encoding="utf-8")
        assert proc.returncode == 0, proc.stderr
        outs.append(json.loads(proc.stdout))
    assert [(o["excluded"], o["appended"], o["skipped_duplicates"]) for o in outs] == [
        (["src/internal.py"], 1, 0), ([], 0, 1)]
    scope = yaml.safe_load((tmp_path / "lib" / "skill-brief.yaml").read_text(encoding="utf-8"))["scope"]
    assert scope["exclude"] == ["src/internal.py"] and [a["action"] for a in scope["amendments"]] == [
        "promoted", "excluded"]


def test_source_root_is_refused_for_a_remote_skill_in_every_mode(tmp_path, monkeypatch):
    """review 1 (enhancement-5): §6 asks `classify` before any mode's branch, so `--source-root` halts for a skill
    whose `source_repo` is a remote repository in gap-driven mode too, which runs no §6b, and for a Quick-tier skill
    whose `open` reports `skipped`. A folder the user names for such a skill is read for the run only, never
    recorded, and the headless halt names `--source-root` only for a skill that takes it."""
    six = _slice(_read(LOAD_BASELINE), "### 6. Resolve the Source", "### 6b.")
    refusal = _slice(six, "**A remote skill takes no `--source-root`.**", "\n")
    call = re.search(r"`(uv run \{sourceTreeHelper\} classify [^`]*)`", refusal).group(1)
    assert call == ('uv run {sourceTreeHelper} classify --metadata "{skill_package}/metadata.json" '
                    '--source-root "{source_root}"')
    for token in ("When `{source_root_override}` is set", "It makes no network call and builds no tree",
                  "in every mode, gap-driven included", "`{source_tree_reason}` = `source-root-needs-local-source`",
                  "HALT the same way with `helper-failed`"):
        assert token in refusal, token
    assert six.index(refusal) < six.index("- **Docs-only skill**") < six.index("- **Gap-driven mode**") \
        < six.index("- **Every other mode**")
    assert "`ready` or `offline`" not in _slice(six, "- **Every other mode**", "\n")
    invalid = _slice(six, "**If the source path is invalid or missing:**", "Whenever `{source_root}` takes")
    for token in ("first run the `classify` call above when it has not run, halting `helper-failed` as above when "
                  "it fails (`remote` true does not halt here: no `--source-root` was passed)",
                  "bind `{source_remote}` ← its `remote`",
                  "When `{source_remote}` is false, bind `{source_root_override}` to it too",
                  "A remote skill reads it for this run only: `{source_root_override}` stays unset",
                  "For a remote skill (`{source_remote}` true), which takes no `--source-root`"):
        assert token in invalid, token
    assert "source-root-needs-local-source" in _slice(
        _read(REPO_ROOT / "docs" / "troubleshooting.md"), "### Update Skill stops with `blocked` before detecting",
        "\n### ")
    # the documented call: a Quick-tier skill (its root a URL), a remote skill whose root is a local folder, and a
    # skill built from a local folder; `classify` reads `remote` from `source_repo` and never the network
    monkeypatch.setenv("SKF_WORKSPACE", str(tmp_path / "ws"))
    local = tmp_path / "moved source"
    local.mkdir()
    url = "https://github.com/acme/lib"
    for repo, root, remote, skip in ((url, url, True, "not-workspace-clone"),
                                     (url, str(local), True, "not-workspace-clone"),
                                     (str(local), str(local), False, "not-remote")):
        (tmp_path / "metadata.json").write_text(json.dumps({"source_repo": repo}), encoding="utf-8")
        code, out = _run_script(HELPER, _argv(call, "sourceTreeHelper",
                                              {"skill_package": tmp_path.as_posix(), "source_root": root}))
        assert (code, out["remote"], out["skip_reason"]) == (0, remote, skip), out
    assert _subparser_flags("classify") == {"--source-repo", "--metadata", "--source-root"}
    assert not (tmp_path / "ws").exists()


def test_an_emptied_next_version_folder_is_skipped(tmp_path, capsys):
    """review 1 (determinism-4): init's `resolve` takes the manifest's 1.0.1 past an `active` link to an emptied
    1.0.2, whose next patch is that very folder, so `begin` would exit 3 and merge halt "already exists" after
    detection. merge §6b skips a version folder that holds no skill, with a warning, and a 1.0.2 that holds the
    package still takes the version-exists halt."""
    merge = _read(MERGE_WRITE)
    choose = _slice(merge, "**Choose the version this update writes**", "**Record what this run writes**")
    skip = _slice(choose, "**Skip an emptied version folder.**", "\n")
    for token in ("While `{skill_group}/{new_version}/` exists and holds no `{skill_name}/` folder",
                  "the test init.md §1's `resolve` applies to a version folder", "with the halt above",
                  "`version-folder-skipped: {skill_group}/{that version}/ holds no skill; this update writes "
                  "{new_version}`", "The folder skipped stays as it is",
                  "A version folder that holds the package, and a forge folder alone, still take the version-exists "
                  "halt below"):
        assert token in skip, token
    assert choose.index("- **Every other mode**") < choose.index(skip)
    assert "- **Gap-driven mode**" not in skip
    step = re.search(r"`(uv run \{skillInventoryHelper\} version next-patch '\{new_version\}')`", skip).group(1)
    for path in (REPO_ROOT / "docs" / "workflows.md", REPO_ROOT / "docs" / "troubleshooting.md"):
        assert "`version-folder-skipped`" in _read(path), path.name
    warnings = json.loads(_read(SCHEMA))["properties"]["skf_update"]["properties"]["warnings"]["description"]
    assert "version-folder-skipped" in warnings
    begin = _fence(_slice(merge, "**Record what this run writes**", "**Create the version folder**"),
                   "--mode new-version")
    inventory = _module(INVENTORY_HELPER, "skf_skill_inventory_emptied")
    state = _module(RUN_STATE, "skf_update_run_state_emptied")
    skills, forge = tmp_path / "skills", tmp_path / "forge"
    group = skills / "lib"
    (group / "1.0.1" / "lib").mkdir(parents=True)
    (group / "1.0.1" / "lib" / "SKILL.md").write_bytes(b"---\nname: lib\n---\n")
    (group / "1.0.2").mkdir()
    _link_active(group / "active", "1.0.2")
    (forge / "lib" / "1.0.1").mkdir(parents=True)
    (skills / ".export-manifest.json").write_bytes(json.dumps({"schema_version": "2", "exports": {"lib": {
        "active_version": "1.0.1", "versions": {"1.0.1": {"status": "active"}}}}}).encode("utf-8"))
    resolve = _fence(_version_resolution(), "uv run {skillInventoryHelper} resolve")
    code, out = _run_script(INVENTORY_HELPER, _argv(resolve, "skillInventoryHelper", {
        "skills_output_folder": str(skills), "skill_name": "lib", "forge_data_folder": str(forge)}))
    assert (code, out["resolve"]["reason"], out["resolve"]["chosen_version"]) == (0, "manifest", "1.0.1"), out

    def next_patch(version: str) -> str:
        assert inventory.main(_argv(step, "skillInventoryHelper", {"new_version": version})) == 0
        return json.loads(capsys.readouterr().out)["next_patch"]

    # merge's next patch of 1.0.1, then past each version folder that holds no `lib/`, as the skip says
    new_version, skipped = next_patch("1.0.1"), []
    while (group / new_version).exists() and not (group / new_version / "lib").is_dir():
        skipped.append(new_version)
        new_version = next_patch(new_version)
    assert (skipped, new_version) == (["1.0.2"], "1.0.3")
    values = {"forge_data_folder": str(forge), "skill_name": "lib", "skill_group": str(group)}
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    assert state.main(_cmd_args(begin, "runStateHelper", {**values, "run_dir": str(run_dir),
                                                          "new_version": new_version})) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "began"
    assert sorted(p.name for p in group.iterdir()) == ["1.0.1", "1.0.2", "active"]
    # a 1.0.2 that holds the package is a version, never skipped: `begin` exits 3, the version-exists halt
    (group / "1.0.2" / "lib").mkdir()
    other = tmp_path / "run 2"
    other.mkdir()
    assert state.main(_cmd_args(begin, "runStateHelper", {**values, "run_dir": str(other),
                                                          "new_version": "1.0.2"})) == 3
    assert json.loads(capsys.readouterr().out)["status"] == "exists"


def test_brief_decisions_escape_their_values_and_track_only_what_the_brief_recorded():
    """review 1 (determinism-2): each `amend` payload says how its values are written, as every other JSON payload
    of update-skill does; [P] tracks a document only when `amend` recorded the promotion, so a failed write is
    asked again; and a read-only run's `proposed-amendment:` warning follows what `amend` appended, never a
    duplicate it skipped."""
    detect, merge = _read(RECONCILE), _read(MERGE_WRITE)
    escaping = ("Write each payload value as a JSON string: escape `\"` and `\\`, write a line break or tab inside a "
                "value as `\\n` or `\\t`, and write every path with `/`.")
    one_b = _slice(detect, "### 1b.", "### 1c.")
    protocol = _slice(one_b, "`{path}` is `candidate.path`.", "\n")
    assert escaping in protocol
    in_place = _slice(merge, "**Write the merged files in place**", "**Do NOT write here:**")
    assert escaping in _slice(in_place, "SKF_BRIEF_DECISION\n   ```", "\n2. ")
    promote = _slice(one_b, "- **[P] Promote:**", "\n")
    assert "When that call exited 0 with JSON, append the candidate's" in promote
    assert "A promotion the brief could not record (its `brief-not-amended` warning) is not tracked either" in promote
    assert promote.index("When that call exited 0 with JSON") < promote.index("to `promoted_docs_new[]`")
    brief = _slice(detect, "**The brief this run reads.**", "\n")
    assert ("for each amendment `amend` appended (its `appended`), never for one it skipped as a duplicate "
            "(`skipped_duplicates`)") in brief
    assert "as you write it" not in brief


# --------------------------------------------------------------------------
# #1194: the gates halt, continue and ask where the run's state calls for it
# --------------------------------------------------------------------------


def test_a_headless_repair_with_no_test_report_halts(tmp_path):
    """enhancement-1: a headless `--from-test-report` run that finds no finished test report halts `blocked` at
    `init:test-report` before the §1b lock, so the forger's repair call never becomes a source update nobody asked
    for; an interactive run still warns and runs a normal update, and records the warning."""
    init = _read(INIT)
    otherwise = _slice(init, "- **Otherwise** (`not-found`;", "**If `--allow-workspace-drift` was provided:**")
    for token in ('`<cause>` is, for `not-found`, "no finished test report of {skill_name} {active_version}" (with '
                  '", {n} unfinished passed over" when `skipped[]` is not empty',
                  'for `found` with `report_exists` false, "the report a result file names, {path}, is gone"',
                  'with the helper missing, "skf-find-test-report.py is missing; ask the bmad skill to run '
                  '`bmad setup skf` from the project root"',
                  'else the command\'s first stderr line, or "no JSON"'):
        assert token in otherwise, token
    headless = _slice(otherwise, "  - **Headless** (`{headless_mode}` true):", "\n")
    for token in ('halt procedure: `status: "blocked"`, `phase: "init:test-report"`, '
                  '`path: "{forge_data_folder}/{skill_name}"`, `reason: "input-missing: --from-test-report found no '
                  'finished test report: <cause>"`, with `version` and `previous_version` `"unknown"`',
                  '"**No finished test report of {skill_name} to repair from:** <cause>. Run `@Ferris TS {skill_name}` '
                  'first, or re-run without `--from-test-report` to check the source for changes."',
                  "This runs before the §1b lock, so there is no lock to release."):
        assert token in headless, token
    assert "continue" not in headless and init.index(headless) < init.index("### 1b. Concurrency Guard")
    interactive = _slice(otherwise, "  - **Interactive:**", "\n")
    assert ("warn that no test report was found, with the cause, add `test-report-missing: <cause>` to `warnings[]`, "
            "and continue in normal source drift mode.") in interactive
    assert "§1 halts a headless run and warns an interactive one, which keeps normal mode." in " ".join(
        line.lstrip("# ") for line in _comment_before(_frontmatter(init), "findTestReportHelper").splitlines())
    assert "keeps `{target_ref_override}` (interactive only: a headless run halted above)" in _slice(
        init, "**If `--target-ref` was provided:**", "\n")
    # the helper's `not-found`, the first cause, on a skill with no test report
    call = _fence(_slice(init, "**If `--from-test-report` was provided", "**If `--allow-workspace-drift`"),
                  "uv run {findTestReportHelper} find")
    code, out = _run_script(FIND_TEST_REPORT, _call_args(call, "findTestReportHelper", {
        "forge_data_folder": str(tmp_path / "forge"), "skill_name": "lib", "active_version": "1.0.0"}))
    assert code == 0 and (out["status"], out["skipped"]) == ("not-found", []), out
    # the halt line, as init.md's halt procedure hands it to the emitter, carries the phase and the reason
    block = _fence(_halt_procedure(INIT), HALT_CALL)
    run_dir = tmp_path / "skf-update-skill-a1B2c3D4"
    run_dir.mkdir()
    reason = "input-missing: --from-test-report found no finished test report: no finished test report of lib 1.0.0"
    payload = {**_sample(_heredoc(block)), "status": "blocked", "phase": "init:test-report", "reason": reason,
               "path": "forge/lib", "skill_name": "lib", "version": "unknown", "previous_version": "unknown",
               "update_mode": "normal"}
    code, line, err = _module(RUN_STATE, "skf_update_run_state_test_report").emit_halt(run_dir, payload, [])
    assert code == 0, err
    update = json.loads(line.split("SKF_UPDATE_RESULT_JSON: ", 1)[1])["skf_update"]
    assert (update["status"], update["error"]["phase"], update["files_written"]) == ("blocked", "init:test-report", [])
    assert update["error"]["reason"].startswith("input-missing: ")
    # the contract, the schema, the report and the docs say the same
    flags = _slice(_read(CONTRACT), "| **Flags** |", "\n")
    assert ("`--from-test-report` (gap-driven mode; with no finished test report a headless run halts `blocked` at "
            "`init:test-report` and an interactive one warns `test-report-missing` and runs a normal update);") in flags
    props = json.loads(_read(SCHEMA))["properties"]["skf_update"]["properties"]
    assert ("a headless --from-test-report run that found no finished test report (error.phase 'init:test-report', "
            "error.reason starting 'input-missing')") in props["status"]["description"]
    assert "test-report-missing: entries (init.md §1)" in props["warnings"]["description"]
    fallback = _slice(_read(REPORT), "- `--from-test-report` was passed", "\n")
    assert "(an interactive run's fallback: a headless run halts `blocked` at `init:test-report` instead)" in fallback
    docs = _slice(_slice(_read(REPO_ROOT / "docs" / "workflows.md"), "### Update Skill (US)", "**Agent:**"),
                  "**Headless:**", "\n")
    assert ("It also needs a finished test report: without one a headless run stops `blocked` before it takes the run "
            "lock (`error.phase` `init:test-report`, with an `error.reason` that starts `input-missing`), so run Test "
            "Skill first or re-run without the flag, while an interactive run warns `test-report-missing` and checks "
            "the source for changes.") in docs


def test_a_merge_goes_straight_to_write(tmp_path):
    """enhancement-3: once merge.md §6b has written the merge, §8 asks nothing and records nothing, so a clean or
    resolved merge goes straight to write.md, which no longer renews the run lock; `merge.clean-merge-gate` is gone
    from the schema, the prose and the docs, and the emitter refuses it."""
    merge = _read(MERGE)
    eight = _from(_read(MERGE_WRITE), "### 8. Route to Write")
    assert eight.startswith('### 8. Route to Write\n\nDisplay "**Merge written: proceeding to write...**", then load, '
                            "read the full file, and execute {nextStepFile}: a clean merge and one whose conflicts "
                            "merge.md §4 resolved go straight on, since §6b has written the merge.\n"), eight
    assert yaml.safe_load(_frontmatter(_read(MERGE_WRITE)))["nextStepFile"] == WRITE.name
    for gone in ("[C]", "record", "GATE", "wait"):
        assert gone not in eight, gone
    assert "[C]" not in _slice(merge, "### 4. Check for Conflicts", "### 6. Compile Merge Results")
    assert ("A clean or resolved merge goes on to write" in _slice(merge, "## Rules", "## Steps")
            and "auto-proceed" not in _slice(merge, "## Rules", "## Steps"))
    assert "# §4's gate decisions and warnings go to the run log" in _frontmatter(merge)
    for root in (SRC, REPO_ROOT / "docs"):
        for path in sorted(root.rglob("*")):
            if path.is_file() and path.suffix in (".md", ".json", ".py", ".yaml", ".toml", ".js", ".csv"):
                assert "merge.clean-merge-gate" not in path.read_text(encoding="utf-8"), path
    write = _read(WRITE) + _read(VERIFY)
    for gone in ("**Renew the run lock", "{lock_recovery}", "{runLockHelper}", "runLockHelper"):
        assert gone not in write, gone
    for path in (WRITE, VERIFY):
        assert "runLockHelper" not in yaml.safe_load(_frontmatter(_read(path))), path.name
    assert _slice(write, "### 2. Prepare the Write Inputs", "\n- ").startswith(
        "### 2. Prepare the Write Inputs\n\n" + WRITE_TWO_LEAD)
    assert _slice(_read(SKILL), "## Stages", "## Invocation Contract").count(
        "| 4 | Merge | references/merge.md | Conditional (§4 asks on a [MANUAL] conflict) |") == 1
    assert "so merge-write.md §6b renews the lock before the run writes the skill" in _read(INIT)
    status = json.loads(_read(SCHEMA))["properties"]["skf_update"]["properties"]["status"]["description"]
    assert "at the renewal before merge-write.md §6b writes (error.phase 'merge:run-lock'; " in status
    lost = _slice(_read(REPO_ROOT / "docs" / "troubleshooting.md"), "**`run-lock-lost`:**", "\n")
    assert "write:run-lock" not in lost and "delete it first" not in lost
    # the emitter refuses the retired gate, so no step can record it again
    run_dir = tmp_path / "run"
    code, _out, err = _emit(["record", "--workflow", "skf-update-skill", "--run-dir", str(run_dir), "--decision"],
                            {"gate": "merge.clean-merge-gate", "default_action": "C", "taken_action": "C",
                             "reason": "headless: clean merge, no conflicts to resolve"})
    assert code == 1, err
    assert not (run_dir / "headless-decisions.jsonl").exists()


def test_a_headless_position_conflict_keeps_the_block(tmp_path):
    """enhancement-4: a headless run keeps each POSITION block (a `keep` row and one `merge.manual-conflict`
    decision per block), skips a Priority 8 edit that overlaps one with a warning, and halts only when an ORPHAN
    conflict remains (it raises no STALE_REFERENCE); the kept block, moved with its section, passes §6b's `manual-verify`."""
    merge = _read(MERGE)
    four = _slice(merge, "### 4. Check for Conflicts", "### 6. Compile Merge Results")
    assert "**GATE [default: K for POSITION, HALT otherwise]**: **if conflicts are detected, headless" in four
    halt = _slice(four, "- **Any ORPHAN conflict:**", "\n")
    for token in ("it requires human judgment, and nothing is written yet.",
                  'HALT with status `halted-for-manual-mismatch` (halt procedure: `phase: "merge:conflict-resolution"`',
                  "where `{N}` and the list count the ORPHAN conflicts alone",
                  "No `headless_decisions[]` entry is added."):
        assert token in halt, token
    keep = _slice(four, "- **Otherwise** (every conflict is POSITION):", "```bash")
    for token in ('keep each block as [K]eep below does, recording `{"name": "<block>", "action": "keep"}` in '
                  "`{run_dir}/manual-plan.json`", "merge-write.md §6b's `manual-verify` reports in `moved` without "
                  "failing",
                  # one row per name the inventory holds, which the amend below takes (it refuses any other plan)
                  "`{run_dir}/manual-plan.json` once per block name `{manual_inventory}` holds, and none for a block "
                  "in a `references/*.md` file, which the inventory does not hold",
                  "For a POSITION conflict Priority 8 flagged, make no edit and add `structural-fix-skipped: {gap_id}: "
                  "the edit at {file}:{line} overlaps the [MANUAL] block {block}, kept as it is` to `warnings[]`",
                  "Record one decision per block"):
        assert token in keep, token
    # the halt comes first, the keep only when every conflict is POSITION; Priority 8 still flags, never edits
    assert four.index(halt) < four.index(keep) < four.index("**If conflicts detected, interactive:**")
    assert "if the fix location overlaps a [MANUAL] block, flag as a POSITION conflict instead of editing" in merge
    assert "or flags as a POSITION conflict, adds none" in merge
    block = _fence(four, "uv run {emitEnvelopeHelper} record")
    decision = _sample(_heredoc(block))
    assert (decision["gate"], decision["default_action"], decision["taken_action"]) == ("merge.manual-conflict",
                                                                                       "K", "K")
    assert decision["reason"].startswith("headless: ") and set(decision["evidence"]) == {"block", "section"}
    run_dir = tmp_path / "skf-update-skill-a1B2c3D4"
    argv = _cmd_args(block, "emitEnvelopeHelper", {"run_dir": str(run_dir)})
    assert argv[:3] == ["record", "--workflow", "skf-update-skill"]  # the emitter checks the gate against the enum
    for name in ("tips", "notes"):
        code, _out, err = _emit(argv, {**decision, "evidence": {"block": name, "section": "Usage"}})
        assert code == 0, err
    # the decisions go out on the run's line, which the emitter checks against the schema
    five_b = _slice(_read(REPORT), "### 5b. Result Contract", "### 6.")
    forge_version = tmp_path / "forge" / "lib" / "1.0.1"
    forge_version.mkdir(parents=True)
    payload = {**_sample(_heredoc(_fence(five_b, 'cat > "{run_dir}/result-context.json"'))), "version": "1.0.1",
               "previous_version": "1.0.0", "update_mode": "normal", "security_result": "pass",
               "files_written": ["SKILL.md", "metadata.json"]}
    payload["result_contract"]["summary"]["security_result"] = "pass"
    code, out, err = _emit(_cmd_args(_emit_line(five_b), "emitEnvelopeHelper", {
        "run_dir": str(run_dir), "forge_version": str(forge_version)}), payload)
    assert code == 0, err
    line = json.loads(out.split("SKF_UPDATE_RESULT_JSON: ", 1)[1])["skf_update"]
    assert [(d["gate"], d["taken_action"], d["evidence"]["block"]) for d in line["headless_decisions"]] == [
        ("merge.manual-conflict", "K", "tips"), ("merge.manual-conflict", "K", "notes")]
    # a `keep` plan amends the inventory to the same blocks, and the block moved under a new heading passes
    hashes = _module(HASH_CONTENT, "skf_hash_content_position_keep")
    package = tmp_path / "pkg"
    package.mkdir()
    (package / "SKILL.md").write_bytes(b"# lib\n\n## Usage\n\nold(a)\n\n<!-- [MANUAL:tips] -->\nT\n"
                                       b"<!-- [/MANUAL:tips] -->\n")
    inventory = run_dir / "step1.json"
    inventory.write_bytes(json.dumps(hashes.manual_inventory(package / "SKILL.md")).encode("utf-8"))
    (run_dir / "manual-plan.json").write_bytes(json.dumps({"decisions": [{"name": "tips", "action": "keep"}]})
                                               .encode("utf-8"))
    amend = _fence(four, "uv run {hashContentHelper} manual-inventory-amend")
    assert hashes.main(_cmd_args(amend, "hashContentHelper", {"manual_inventory": str(inventory),
                                                              "run_dir": str(run_dir)})) == 0
    staging = tmp_path / "1.0.1.skf-tmp"
    (staging / "lib").mkdir(parents=True)
    (staging / "lib" / "SKILL.md").write_bytes(b"# lib\n\n## Usage\n\nnew(a, b)\n\n## Usage Notes\n\n"
                                               b"<!-- [MANUAL:tips] -->\nT\n<!-- [/MANUAL:tips] -->\n")
    staged = _fence(_slice(_read(MERGE_WRITE), "**Write and verify the merged SKILL.md in the staged package**",
                           "5. **Publish"), "manual-verify")
    proc = subprocess.run([sys.executable, str(HASH_CONTENT), *_cmd_args(staged, "hashContentHelper", {
        "version_staging": str(staging), "skill_name": "lib", "manual_inventory": str(run_dir / "manual-inventory.json")
    })], capture_output=True, encoding="utf-8")
    verdict = json.loads(proc.stdout)
    assert (verdict["ok"], verdict["moved"], verdict["modified"], verdict["missing"]) == (True, ["tips"], [], [])
    # a keep row for a block of a references/*.md file, or a second row for one name, would halt the run blocked
    for decisions in ([{"name": "tips", "action": "keep"}, {"name": "ref-notes", "action": "keep"}],
                      [{"name": "tips", "action": "keep"}, {"name": "tips", "action": "keep"}]):
        (run_dir / "manual-plan.json").write_bytes(json.dumps({"decisions": decisions}).encode("utf-8"))
        assert hashes.main(_cmd_args(amend, "hashContentHelper", {"manual_inventory": str(inventory),
                                                                  "run_dir": str(run_dir)})) == 1, decisions
    props = json.loads(_read(SCHEMA))["properties"]["skf_update"]["properties"]
    assert "structural-fix-skipped: entries (merge.md §4)" in props["warnings"]["description"]
    assert ("from a headless merge that meets an ORPHAN [MANUAL] conflict (error.phase "
            "'merge:conflict-resolution')") in props["status"]["description"]
    assert ("at merge.manual-conflict one per [MANUAL] block a headless merge kept (evidence.block and "
            "evidence.section)") in props["headless_decisions"]["description"]
    assert ("(headless: HALT, nothing written, on any ORPHAN conflict; otherwise keep each "
            "POSITION block)") in _slice(merge, "## Rules", "## Steps")
    # the user docs and the [MANUAL] knowledge file say the same, not that every conflict needs a person
    docs = (REPO_ROOT / "docs" / "workflows.md").read_text(encoding="utf-8")
    assert "merge conflicts in Update Skill always need human judgment" not in docs
    assert ("Update Skill stops for a person when its merge leaves a `[MANUAL]` block orphaned. A headless "
            "run keeps a block that new content only moved, and records that decision. It also keeps a block that names "
            "a renamed export, and warns that the block holds the old name.") in docs
    knowledge = _read(SRC / "bmod-skf" / "scripts" / "knowledge" / "manual-section-integrity.md")
    assert "HIGH conflicts always require user input" not in knowledge
    assert ("| HIGH | Regenerated content overlaps \\[MANUAL\\] position | Present both versions, user chooses; a "
            "headless Update Skill run keeps the block, which moves with its section |") in knowledge


def test_the_result_contract_points_at_the_schema():
    """leanness-8: report.md §5b names no gate and lists no warning: its two lines point at the schema's gate enum
    and warnings description and at the run log the emitter folds, and the schema names the five kinds the old §5b
    list missed, `provenance:` and the two kinds #1194 adds."""
    five_b = _slice(_read(REPORT), "### 5b. Result Contract", "### 6.")
    assert ("\n- `headless_decisions[]`: the gate decisions this run recorded in its decision log, which the emitter "
            "folds into the line, each `{gate, default_action, taken_action, reason, evidence?}` with a `gate` from "
            "the schema's gate enum (`headless_decisions[].gate` in the module root's "
            "`schemas/skf-update-result-envelope.v1.json`). Empty when no gate auto-resolved.\n"
            ) in five_b
    assert ("\n- `warnings[]`: every entry of `{run_dir}/warnings.jsonl`, which the emitter folds into the line; the "
            "schema's `warnings` description names each kind. One decides the hook below: `result_file_write_failed` "
            "(a result file the emitter could not write; the hook then does not run).\n") in five_b
    for gone in ("`source-tree:`", "merge.md §8", "`unconsumed-test-report`", "detect-changes.md §1b / §1c"):
        assert gone not in five_b, gone
    props = json.loads(_read(SCHEMA))["properties"]["skf_update"]["properties"]
    warnings = props["warnings"]["description"]
    for token in ("provenance: entries (merge-write.md §6b's citation moves, write.md §3 and verify-publish.md §6: "
                  "provenance findings and spot-check entries left for a person to decide)", "test-report-missing:",
                  "structural-fix-skipped:", "run-lock-replaced", "customization_resolver_unavailable",
                  "source-tree-not-removed", "run-lock-not-released", "rollback-incomplete"):
        assert token in warnings, token
    assert warnings.endswith("result_file_write_failed (a result file not written, or a version forge folder not "
                             "created), etc. Empty when none.")
    # each gate the enum lists is a label a stage file records, so the enum is the list §5b points at
    gates = props["headless_decisions"]["items"]["properties"]["gate"]["enum"]
    assert gates == GATE_ENUM
    for gate in gates:
        assert any(gate in _read(path) for path in STEP_FILES), gate
    assert "merge.clean-merge-gate" not in props["headless_decisions"]["description"]


# --------------------------------------------------------------------------
# #1195: the stage files and SKILL.md state the step at hand, not a helper's
# insides, another section or a later step
# --------------------------------------------------------------------------

# The texts #1195 cut to one clause: the Purpose lines of reconcile-scope.md §1b and §1c and detect-changes.md §2.2
# (each by the section's start and the marker after its Purpose) and gap-spot-check.md §4a's lead.
LEAN_PURPOSES = {
    ("### 1b.", "**Skip this section entirely if:**"):
        "**Purpose:** a project can add authoritative AI documentation files (`llms.txt`, `AGENTS.md`, `.cursorrules` "
        "and the like) after the skill was created; surface each with create-skill §2b's [P]/[S]/[U] prompt.",
    ("### 1c.", "**Skip this section entirely if:**"):
        "**Purpose:** catch new code globs outside the brief's `scope.include` after an upstream restructure "
        "(rebrand, package restructure, major-version rewrite).",
    ("#### 2.2", "**Trigger computation:**"):
        "**Purpose:** the safety net when no audit drift report named the restructure.",
}
FOUR_A_LEAD = ("Runs only for the entries §4 bullet 1's plan lists in `reextract.entries` and `reextract.signatures`; a "
               "run that routes none here skips it. It produces source provenance for a gap with a blocking `severity` "
               "(§4 bullet 1) and no citation that pins a line, so step 5 §3 never writes `source_file: null` for a "
               "blocking finding, and reads the signature SKILL.md and the provenance map take for an export a "
               "spot-check located, unless it is the form the gap rejects (the one its issue quotes as documented), where "
               "merge.md Priority 4 reads the declaration itself.\n")


def test_halt_procedures_leave_the_helper_its_work():
    """leanness-3: each halt procedure gives the `halt` call its flags and payload, then says in one clause what
    the helper does, so the model does none of it: no stage narrates the emitter's fields, the lock's owner check
    or the rollback's cases, which the helper's docstring states."""
    for path in STEP_FILES:
        procedure = _halt_procedure(path)
        assert "do none of it yourself" in procedure, path.name
        for gone in ("which adds the decisions recorded so far", "it never stops on a result",
                     "The emitter adds `files_written: []`", "(never one another run holds)",
                     "through the shared emitter", "from the snapshot"):
            assert gone not in procedure, (path.name, gone)
        # each warning the clause names is one the helper adds
        named = re.search(r"with a warning \(([^)]+)\)", procedure).group(1)
        for warning in re.findall(r"`([a-z-]+)`", named):
            assert f"`{warning}: " in _read(RUN_STATE), (path.name, warning)
        # what the step still does with the result stays: the escaping, the verbatim line and the one retry
        for kept in ("escape `\"` and `\\`", "Display the line it prints verbatim.",
                     "fix the payload once and run it again", "An interactive HALT displays its message and emits "
                     "nothing."):
            assert kept in procedure, (path.name, kept)
    # the stages that roll back tell the user what the rollback did, and write's payload reads the version it kept
    for path in ROLLBACK_STEPS:
        assert "name each path its `failed[]` lists for the user to restore or delete by hand" in \
            _halt_procedure(path), path.name
    assert "keeping a version the `active` link already names (§8, its `kept`)" in _halt_procedure(VERIFY)
    assert "the artifacts this step wrote when the helper kept a live version" in _halt_procedure(WRITE)
    # verify-publish.md is step 5b: a version it kept stands with write.md's artifacts too (#1196)
    assert "the artifacts write.md and this step wrote when the helper kept a live version" in _halt_procedure(VERIFY)
    # the helper's docstring holds what the stages no longer narrate
    doc = " ".join(_module(RUN_STATE, "skf_update_run_state_halt_doc").__doc__.split())
    for token in ("which never removes a lock another run holds", "with --run-dir when the folder still exists, so "
                  "the line carries the decisions and warnings the run recorded", "never stopping on a result"):
        assert token in doc, token


def test_call_sites_reprint_no_helper_output():
    """leanness-1 and -2: a call site keeps the command, its inputs and the dispatch on what it prints; the helper's
    own steps and its output's shape are its docstring's, and the drift gate's partition is gap-records' plan."""
    assert "What the helper does:" not in _read(INIT)
    assert "Dispatch on `{source_tree_status}`:" in _init_6b()
    assert "The helper takes the clone's" not in _write_9()
    detect = _read(DETECT)
    for path, start, end in ((RECONCILE, "### 1c.", "This step auto-proceeds"), (DETECT, "#### 2.2", "### 3."),
                             (DETECT, "### 3. Build Change Manifest", "### 4.")):
        section = _slice(_read(path), start, end)
        assert "```json" not in section and "envelope" not in section, start
    three = _slice(detect, "### 3. Build Change Manifest", "### 4.")
    assert three.rstrip().endswith("`{run_dir}/change-manifest.json` is the change manifest: step 3, step 6 and step "
                                   "5's `apply` read it there, so it survives a compacted context.")
    assert "If `skip_reason` is non-null OR `should_trigger` is false, skip the prompt and continue to §3." in \
        _slice(detect, "#### 2.2", "### 3.")
    # the question comes before the write, so it shows where files went that the brief's scope no longer reaches
    asked = _slice(detect, "**Major-version scope shift detected**", "[C] Continue")
    assert asked.index("Renamed/moved exports:") < asked.index("{§2.1's `moved-out-of-scope` warning, if any}")
    gap = _read(GAP_CHECK)
    assert "```json" not in gap and "The helper emits" not in gap
    assert "sentinels" not in _zero_a() and "auto-skips" not in _zero_a()
    gate = _drift_gate()
    assert _slice(gate, DRIFT_GATE, "\n\n") + "\n\n" + _slice(gate, "Run §4 bullet 1 now", "\n") == (
        DRIFT_GATE + "\n\nRun §4 bullet 1 now: with `--drift-status overridden` its plan checks this gate before any "
        "spot-check, and lists in `drift_blocked[]` each entry whose repair needs the tree, with its reason; never "
        "classify by hand.")
    assert re.findall(r"^- `([^`]+)`: ", gate, re.M) == []
    # the reasons the user still reads in the halt are the ones the helper writes
    build = _module(BUILD_MANIFEST, "skf_build_change_manifest_lean_gate")
    assert [build.DRIFT_RESCOPE, build.DRIFT_COMPLETENESS, build.DRIFT_NOT_IN_MAP, build.DRIFT_IN_MAP] == GATE_REASONS
    assert "{" + " | ".join(GATE_REASONS) + "}" in _fence(gate, "Workspace drift blocks {N} gap(s)")
    # leanness-6: no step sets a flag nothing reads
    for path in sorted(SRC.rglob("*")):
        if path.is_file() and path.suffix in (".md", ".py", ".yaml", ".json", ".toml", ".js"):
            assert "no_reextraction" not in path.read_text(encoding="utf-8"), path.relative_to(REPO_ROOT)
    assert _slice(gap, "2. **Write the gap-driven records**", "### 4a.").rstrip().endswith(
        "3. Go on to §5. §4a below runs only where bullet 1 calls it.")


def test_the_no_skill_prompt_asks_one_question():
    """leanness-10 and enhancement-6: with no skill named, an interactive update asks which skill, takes three
    answer forms and points to `--dry-run` and the invocation contract for the other flags; each flag passed on the
    invocation still has its handler, and the drift flag's handler says what the override halts on."""
    init = _read(INIT)
    one = _slice(init, "### 1. Request Skill Path", "### 1b. Concurrency Guard")
    prompt = _slice(one, '"**Which skill would you like to update?**', '**Skill:**')
    assert prompt.count("?") == 1
    assert set(FLAG_RE.findall(prompt)) == {"--from-test-report", "--dry-run"}
    assert len(re.findall(r"^- ", prompt, re.M)) == 3
    assert ("\nAdd `--dry-run` to preview what would change without writing anything; "
            "`references/invocation-contract.md` lists the other flags.\n") in prompt
    for gone in ("--allow-degraded", "headless mode only", "--allow-workspace-drift"):
        assert gone not in prompt, gone
    # the skills SKF generated are still listed, numbered, above the one question
    assert "Above the prompt, list, numbered, the `name` and `active_version` of each `skills[]` entry" in \
        _slice(one, "**No skill passed, interactive:**", "\n")
    # every flag the contract lists keeps its handler in §1 (`--headless` is SKILL.md's), which acts as before
    flags_row = _slice(_read(CONTRACT), "| **Flags** |", "\n")
    for flag in sorted(set(FLAG_RE.findall(flags_row)) - {"--headless"}):
        assert f"**If `{flag}` was provided" in one, flag
    for flag, action in (("--allow-degraded", "set `allow_degraded: true` in workflow context"),
                         ("--target-ref", "set `{target_ref_override}` to its value in workflow context"),
                         ("--source-root", "set `{source_root_override}` to its path, made absolute"),
                         ("--detect-only", "set `detect_only_mode: true` in workflow context"),
                         ("--dry-run", "set `dry_run_mode: true` in workflow context"),
                         ("--allow-workspace-drift", "set `allow_workspace_drift: true` in workflow context")):
        assert action in _slice(one, f"**If `{flag}` was provided", "\n"), flag
    drift = _slice(one, "**If `--allow-workspace-drift` was provided:**", "\n")
    assert drift.rstrip().endswith(
        "Under it update-skill takes nothing from HEAD, so gap-spot-check.md §3b halts `halted-for-workspace-drift` "
        "before merge on each gap that needs the pinned tree, every new or modified export and every rescope among "
        "them, and step 5 does not re-pin `metadata.source_commit`.")
    assert ("`--allow-workspace-drift` (gap-driven only: each gap that needs the pinned tree halts "
            "`halted-for-workspace-drift` before merge, gap-spot-check.md §3b)") in flags_row
    assert "update-skill takes nothing from HEAD" not in flags_row
    # the prompt sends an interactive user to the contract, so it says what each flag the prompt dropped does
    contract = _read(CONTRACT)
    assert "Interactive runs do not need this file" not in contract
    assert "an interactive run needs it only to look up a flag." in _slice(contract, "# Invocation Contract", "| Aspect")
    for flag, clause in (("`--target-ref <ref>`", " (normal mode, a skill forged from a remote repository: read a tag, "
                          "a branch, `HEAD` (the default branch) or a full 40-character commit instead of the recorded "
                          "`source_ref`, and record it as the new `source_ref` when the update writes);"),
                         ("`--allow-degraded`", " (headless only: take load-baseline.md §4's degraded rebuild when no "
                          "provenance map is found, instead of halting `blocked`);")):
        assert flag + clause in flags_row, flag


def test_merge_reads_no_rules_file_and_one_file_priority():
    """architecture-8 and leanness-4: merge.md §2 states the two [MANUAL] marker rules the rules file kept, so merge
    loads no second-hop file, and one Priority says what merge does for Category D: `apply` writes the rows,
    write.md §3 copies the files, and merge updates the Section 7b table."""
    assert not (REFS / "manual-section-rules.md").exists()
    merge = _read(MERGE)
    assert "manualSectionRulesFile" not in yaml.safe_load(_frontmatter(merge))
    assert "{manualSectionRulesFile}" not in merge and "### 1. Load Merge Rules" not in merge
    # §2 keeps its number, so no merge.md §N reference moves
    assert re.findall(r"^### (\d+[a-z]?)\. ", merge, re.M)[:2] == ["2", "3"]
    two = _slice(merge, "### 2. Extract [MANUAL] Blocks", "### 3.")
    assert ("- Map each block to its parent section heading: when the generated content around a block moves, the "
            "block moves with that section\n") in two
    assert two.rstrip().endswith("- A block nested inside another is an ERROR: flag it, since blocks never nest")
    assert "rules file" not in _slice(_read(SKILL), "## Conventions", "## Role")
    for path in sorted(UPDATE.rglob("*.md")):
        assert "Priority 7" not in _read(path) and "Priority 6/7" not in _read(path), path.name
    six = _slice(merge, "**Priority 6", "**Priority 8:")
    assert six.rstrip() == (
        "**Priority 6: Process script, asset and document changes (Category D of the change manifest):** step 5's "
        "`apply` writes every `file_entries[]` row, and write.md §3 copies or removes each script and asset file the "
        "change manifest's `category_d` lists, never a document. Merge updates SKILL.md's Section 7b manifest table "
        "for those `scripts_*` and `assets_*` paths, and never modifies a file in `scripts/[MANUAL]/` or "
        "`assets/[MANUAL]/` (user-authored). Changed documents are already recorded for the reports: report.md lists "
        "each `docs_modified` and `docs_deleted` path of `category_d`, and the evidence report names each document "
        "reconcile-scope.md §1b promoted, through its `authoritative_files_mirror` record.")
    # each fact Priority 6 points to holds where it points
    assert "each path the change manifest's `category_d` lists" in _write_3()
    assert "each `docs_modified` path (modified) and `docs_deleted` path (deleted)" in _read(REPORT)
    assert "(docs/authoritative/<path>, promoted-authoritative)" in " ".join(
        _module(BUILD_MANIFEST, "skf_build_change_manifest_doc_rows").__doc__.split())
    assert "authoritative_files_mirror" in _slice(_read(RECONCILE), "### 1b.", "### 1c.")
    assert "step 5's `apply` writes a new `file_entries[]` row for each. A promotion" in _read(RECONCILE)
    assert "through step 5's `apply`, never through code extraction" in _read(DETECT)
    assert "step 2's Category D and step 5's `apply` handle doc-type drift" in _read(RE_EXTRACT)
    # a re-promoted document's row comes from `apply` too, and no step 2 text says merge writes one
    assert ("with the helper's hash, size and line count so step 5's `apply` writes a new `file_entries[]` row."
            ) in _slice(_read(RECONCILE), "### 1b.", "### 1c.")
    assert "§4 merge writes" not in _read(DETECT)


def test_stage_text_states_the_step_at_hand():
    """leanness-5, -11 and -12, architecture-4 and -7: each passage says what its own step does, in the words a
    later step or the helper does not already hold, and SKILL.md's provenance rule is the one the stages keep."""
    init = _read(INIT)
    guard = _slice(init, "### 1b. Concurrency Guard", "### 2.")
    release = _slice(guard, "**Release contract:**", "\n")
    assert "**Release contract:**\n" not in guard and guard.rstrip().endswith(release.rstrip())
    for token in ("every exit after this section releases the lock, so a run that halts does not block the next one: "
                  "step 7, or the halt procedure of the step file it fires in",
                  "whose helper adds `run-lock-not-released: " + LOCK_FILE + "` to `warnings[]` when the release fails",
                  "merge-write.md §6b renews the lock before the run writes the skill",
                  "The private source tree load-baseline.md §6b prepares has its own contract: step 7 or the halt "
                  "procedure removes it."):
        assert token in release, token
    assert "**Detect skill type from metadata:**" not in init and "flag as single skill" not in init
    stack = _slice(init, "### Stack Skill Guard", "### 3.")
    assert "After loading metadata.json, check `skill_type` (absent means `single`):" in stack
    assert stack.rstrip().endswith(
        "No flag (`--detect-only`, `--dry-run`, `--from-test-report`, `--allow-workspace-drift`) bypasses this guard.")
    assert "single gate for stack skills" not in init
    # SKILL.md: the provenance rule the stages keep, the docs-only case, and the coupling as one clause
    skill = _read(SKILL)
    assert ("- Never hallucinate: every statement cites where it was read (an ast-grep match, a source line read by "
            "eye, or a docs URL), with that method's confidence label\n") in _slice(skill, "## Workflow Rules",
                                                                                 "## Stages")
    assert "each regenerated instruction cites code by file:line (a docs-only skill cites its documents' URLs)" in skill
    coupling = _slice(skill, "- **Shared extraction rules:**", "\n")
    assert coupling == ("- **Shared extraction rules:** stages load the extraction rules and templates create-skill "
                        "uses from `shared/references/`, each named in the stage's frontmatter or where the stage "
                        "reads it, so create and update extract alike.")
    for path in sorted(UPDATE.rglob("*.md")):
        assert "AST provenance" not in _read(path) and "AST-backed provenance" not in _read(path), path.name
    # reconcile-scope.md, detect-changes.md and gap-spot-check.md: one clause of purpose, no Note on another section
    detect = _read(RECONCILE)
    for (start, end), purpose in LEAN_PURPOSES.items():
        lead = _slice(_read(DETECT) if start == "#### 2.2" else detect, start, end)
        assert lead.split("\n", 2)[2].strip() == purpose, start
    assert "**Note:**" not in _slice(detect, "### 1c.", "This step auto-proceeds")
    gap = _read(GAP_CHECK)
    four_a = _slice(gap, "### 4a. Targeted Re-Extraction Branch", "**Procedure:**")
    assert four_a.split("\n", 2)[2].strip() == FOUR_A_LEAD.strip()
    for gone in ("**Do not execute this section sequentially.**", "**Used by:**", "**Purpose:**"):
        assert gone not in four_a, gone
    # health-check.md: its goal in one sentence, and no note on where the warnings went
    health = _read(HEALTH)
    assert _slice(health, "## STEP GOAL:", "## Steps").strip() == (
        "## STEP GOAL:\n\nRelease the concurrency lock and the private source tree, remove this update's run folder, "
        "then chain to the shared workflow self-improvement health check at `{nextStepFile}`, the last step of "
        "update-skill.")
    assert "It holds this run's state, its decision log and warnings, and the helper files" in \
        _slice(health, "1c. **Remove this update's run folder**", "\n")
    # verify-publish.md: §0 is the guard's one statement, §7's fence runs it; write.md §5 states the snippet fields
    # once
    write = _read(WRITE)
    seven = _slice(_read(VERIFY), "### 7. Run Post-Write Validation", "**Run SKF Skill Check:**")
    assert "# Phase" not in seven and "ad-hoc" not in seven
    assert "**Context Snippet population**" not in write
    # a clean run's three Description Guard fields name the `none` the template offers, `Original description
    # preserved` included, whose `{true/false}` placeholder has no empty value of its own
    assert ("When `Restored: false`, each of the other three fields is the `none` the `Triggering tool` and `Notes` "
            "placeholders offer, the clean-run expected state, except when") in _read(VERIFY)
    assert "keep the template's no-fire dash" not in write + _read(VERIFY)
    five = _from(write, "### 5. Regenerate context-snippet.md")
    assert ("`Regenerated: true` with each trigger that fired in `Triggers fired:` (`headline-exports`, `version`, "
            "`gotchas`, `anchors`), or `Regenerated: false` with `Triggers fired:` left at the template's empty mark (a "
            "run whose triggers did not fire, such as one that changed only internals), and always a one-sentence "
            "`Notes:` reason.\n") in five
    assert "(a gap-driven repair, or" not in five, "14.0.0 review: a gap-driven repair can fire two triggers"
    assert "field semantics" not in five and "otherwise skip: a skip is the correct outcome" not in five
    assert "Regenerate it only when at least one of these triggers fired.\n" in five
    assert "**If no trigger fired:** skip regeneration" in five


# --------------------------------------------------------------------------
# #1196: the largest stage files split under the reference token budget
# --------------------------------------------------------------------------

# A single-purpose reference's budget, as COVERAGE_CHAR_BUDGET in test-skf-test-skill-provenance-paths.py states it:
# about 9,000 tiktoken cl100k_base tokens, which this prose fills at about 4 characters a token.
STAGE_CHAR_BUDGET = 36_000
# The frontmatter chain the layout sets: a normal run, and a repair, which load-baseline.md §8 sends through
# gapDrivenStepFile.
CHAIN = ["init.md", "load-baseline.md", "reconcile-scope.md", "detect-changes.md", "re-extract.md", "merge.md",
         "merge-write.md", "write.md", "verify-publish.md", "report.md", "health-check.md"]
REPAIR_CHAIN = ["init.md", "load-baseline.md", "gap-driven.md", "gap-spot-check.md", *CHAIN[5:]]
STAGE_ROWS = [
    ("1", "Initialize", "init.md", "Yes"),
    ("1b", "Load the Baseline", "load-baseline.md", "No (confirm)"),
    ("2a", "Reconcile the Brief's Scope", "reconcile-scope.md", "Conditional (§1b and §1c ask when triggered)"),
    ("2", "Detect Changes", "detect-changes.md", "Conditional (§2.2 asks when triggered)"),
    ("2g", "Gap-Driven Repair (only when `update_mode` is gap-driven: with 3g, in place of steps 2a to 3)",
     "gap-driven.md", "Conditional (§1 rule R1 asks [D]/[R] when a gap's remediation names removal)"),
    ("3g", "Gap Spot-Check", "gap-spot-check.md", "Yes"),
    ("3", "Re-Extract", "re-extract.md", "Yes"),
    ("4", "Merge", "merge.md", "Conditional (§4 asks on a [MANUAL] conflict)"),
    ("4b", "Write the Merged Files", "merge-write.md", "Yes"),
    ("5", "Write", "write.md", "Yes"),
    ("5b", "Verify and Publish", "verify-publish.md", "Yes"),
    ("6", "Report", "report.md", "Yes"),
    ("7", "Workflow Health Check", "health-check.md", "Yes"),
]
NEW_TITLES = {"load-baseline.md": "Step 1b: Load the Baseline", "reconcile-scope.md": "Step 2a: Reconcile the Brief's Scope",
              "gap-spot-check.md": "Gap Spot-Check", "merge-write.md": "Step 4b: Write the Merged Files",
              "verify-publish.md": "Step 5b: Verify and Publish",
              "write-metadata.md": "Step 5 §3b: Write Updated metadata.json",
              "body-split.md": "Step 5b §7: Split an Oversized Body"}
# Each moved section heading, or the lead of a moved paragraph, by the file that holds it now.
MOVED = {
    "load-baseline.md": ["### 4. Load Provenance Map", "### 4b. Offer an Unconsumed Test Report",
                         "### 5. Load [MANUAL] Section Inventory", "### 6. Resolve the Source",
                         "### 6b. Prepare the Source Tree", "### 6c. Detect the Source Version",
                         "### 7. Present Baseline Summary", "### 8. Confirmation Gate"],
    "reconcile-scope.md": ["**The brief this run reads.**", "### 1b. Discovered Authoritative Files Protocol (Mirror)",
                           "### 1c. Major-Version Scope Reconciliation (Pre-Detection)"],
    "gap-spot-check.md": [DRIFT_GATE, "### 4. Spot-Check Each Gap's Export",
                          "### 4a. Targeted Re-Extraction Branch (Helper, Called from §4 Bullet 1)",
                          "### 5. Display the Repair Summary and Route"],
    "merge-write.md": ["### 6b. Write Merged Files to Disk", "### 7. Report Progress", "### 8. Route to Write"],
    "write-metadata.md": ["- **Compute the `stats` block and `confidence_distribution` deterministically**",
                          "**A docs-only skill's document hashes.**"],
    "verify-publish.md": ["### 0. Description Guard Protocol", "**Description Guard population**",
                          "### 6. Provenance Completeness", "### 7. Run Post-Write Validation",
                          "### 8. Update the Active Symlink", "### 8a. Verify the Active Symlink",
                          "### 9. Move the Workspace Clone to the Recorded Commit", "### 10. Close the Rollback Window",
                          "### 11. Route to Next Step"],
    "body-split.md": ["split the body selectively with `{shardBodyHelper}`",
                      "  After a split (the helper's `sections_extracted` is not empty"],
}
# The one sentence that loads each sub-reference, inside the section it belongs to.
SUB_LOADS = {"write-metadata.md": ("write.md", "### 3b. Write Updated metadata.json\n\nLoad, read the full file and "
                                   "follow `references/write-metadata.md`, then go on to §4.\n"),
             "body-split.md": ("verify-publish.md", "- If `body.max_lines` or `body.max_tokens` is reported, load, read "
                               "the full file and follow `references/body-split.md`, **inside the §0 guard**.\n")}
# The files the layout table names: the split stages and their sub-references.
TABLE_FILES = ("init.md", "load-baseline.md", "reconcile-scope.md", "detect-changes.md", "gap-driven.md",
               "gap-spot-check.md", "merge.md", "merge-write.md", "write.md", "write-metadata.md", "verify-publish.md",
               "body-split.md")


def test_every_update_skill_reference_is_under_the_token_budget():
    """#1196: a stage is loaded whole, so each references/*.md stays under a single-purpose reference's budget; at
    459c3c71 write.md was 79,964 characters, gap-driven.md 54,224, init.md 53,721, detect-changes.md 47,568 and
    merge.md 43,599."""
    sizes = {path.name: len(_read(path)) for path in sorted(REFS.glob("*.md"))}
    over = {name: size for name, size in sizes.items() if size >= STAGE_CHAR_BUDGET}
    assert not over, over
    assert set(TABLE_FILES) <= set(sizes), sorted(set(TABLE_FILES) - set(sizes))


def test_the_split_stages_chain_in_the_stages_table_order():
    """#1196: each split stage chains to the next by its frontmatter, a repair leaves load-baseline.md §8 through
    gapDrivenStepFile, the Stages table lists every stage in that order under its own title, and the Conventions
    name both sub-references, which chain to nothing."""
    def follow(repair: bool) -> list[str]:
        names = ["init.md"]
        while names[-1] != "health-check.md" and len(names) <= len(CHAIN):
            front = yaml.safe_load(_frontmatter(_read(REFS / names[-1])))
            names.append(front["gapDrivenStepFile" if repair and "gapDrivenStepFile" in front else "nextStepFile"])
        return names

    assert follow(False) == CHAIN
    assert follow(True) == REPAIR_CHAIN
    assert [path.name for path in sorted(REFS.glob("*.md"))
            if _read(path).startswith("---\n") and "gapDrivenStepFile" in _frontmatter(_read(path))] == \
        ["load-baseline.md"]
    for name in ("write-metadata.md", "body-split.md"):
        assert "nextStepFile" not in yaml.safe_load(_frontmatter(_read(REFS / name))), name
    rows = re.findall(r"^\| (\d[a-z]?) \| (.+?) \| references/([\w-]+\.md) \| ([^|]+) \|$",
                      _slice(_read(SKILL), "## Stages", "## Invocation Contract"), re.M)
    assert rows == STAGE_ROWS
    for name, title in NEW_TITLES.items():
        assert re.search(r"^# (.+)$", _read(REFS / name).split("\n---\n", 1)[1], re.M).group(1) == title, name
    conventions = _slice(_read(SKILL), "## Conventions", "## Role")
    for token in ("(load-baseline.md §8 loads `gap-driven.md` through `gapDrivenStepFile` instead when `update_mode` "
                  "is `gap-driven`)", "`write-metadata.md` (write.md §3b) and `body-split.md` (verify-publish.md §7)"):
        assert token in conventions, token


def test_each_moved_section_has_one_home_and_each_sub_reference_one_loader():
    """#1196: every section the split moved sits in its new file once and in no other file, so no stage keeps a
    stale copy; write.md §3b and verify-publish.md §7 each load their sub-reference in one sentence, the only
    place that loads it."""
    texts = {path.name: _read(path) for path in sorted(REFS.glob("*.md"))}
    for home, leads in MOVED.items():
        for lead in leads:
            where = {name: text.count(lead) for name, text in texts.items() if lead in text}
            assert where == {home: 1}, (lead, where)
    assert not any("**Drift gate (only when" in text for text in texts.values())
    for sub, (loader, sentence) in SUB_LOADS.items():
        assert texts[loader].count(sentence) == 1, sub
        named = {name for name, text in {**texts, "SKILL.md": _read(SKILL)}.items()
                 if f"references/{sub}" in text}
        assert named == {loader}, (sub, named)
        loads = {name for name, text in texts.items()
                 if re.search(rf"(?i)\bload\b[^.\n]{{0,60}}{re.escape(sub)}", text)}
        assert loads == {loader}, (sub, loads)
        # the sub-reference opens by naming the section that loads it, whose halt procedure and run-log rule it follows
        opening = re.search(r"^# [^\n]+\n\n([^\n]+)\n", _read(REFS / sub).split("\n---\n", 1)[1], re.M).group(1)
        for token in (f"{loader} §", f"runs {loader}'s **Halt procedure**", f"follows {loader}'s **Warnings go to"):
            assert token in opening, (sub, token)
    # a moved halt keeps its step's error.phase prefix, so a pipeline that branches on it sees no change
    for name, prefix in (("load-baseline.md", "init"), ("reconcile-scope.md", "detect-changes"),
                         ("gap-spot-check.md", "re-extract"), ("merge-write.md", "merge"),
                         ("verify-publish.md", "write"), ("write-metadata.md", "write"), ("body-split.md", "write")):
        assert set(re.findall(r'phase: "([a-z-]+):', texts[name])) == {prefix}, name
    # write.md §3b keeps its heading and number, and holds the one sentence alone
    assert _slice(texts["write.md"], "### 3b. Write Updated metadata.json", "### 4.") == SUB_LOADS["write-metadata.md"][1] + "\n"


def test_each_split_file_declares_the_helpers_its_body_names():
    """#1196: a split file's frontmatter declares exactly the helpers and data files its own body names, so a stage
    resolves what it runs from its own helper paths and declares none it no longer reads. A `<name>DataHelper` key
    binds `{<name>Data}`, which the body names (with or without the key itself)."""

    def binding(name: str) -> str:
        return name.removesuffix("Helper") if name.endswith("DataHelper") else name

    for name in TABLE_FILES:
        text = _read(REFS / name)
        front = yaml.safe_load(_frontmatter(text))
        body = text.split("\n---\n", 1)[1]
        named = {binding(found) for found in re.findall(r"\{(\w+(?:Helper|Data))\}", body)}
        assert not [key for key in front if key.endswith("ProbeOrder")], name
        declared = {binding(key) for key in front if key.endswith(("Helper", "Data"))}
        assert declared == named, (name, sorted(declared - named), sorted(named - declared))


SPLIT_SIBLINGS = {"init.md": ("load-baseline.md",), "load-baseline.md": ("init.md",),
                  "reconcile-scope.md": ("detect-changes.md",), "detect-changes.md": ("reconcile-scope.md",),
                  "gap-driven.md": ("gap-spot-check.md",), "gap-spot-check.md": ("gap-driven.md",),
                  "merge.md": ("merge-write.md",), "merge-write.md": ("merge.md",),
                  "write.md": ("verify-publish.md",), "verify-publish.md": ("write.md",),
                  "write-metadata.md": ("write.md", "verify-publish.md"),
                  "body-split.md": ("write.md", "verify-publish.md")}
# A citation that names its file or step: "load-baseline.md §4", "merge.md's §4", "step 4 §6b", "create-skill §2a".
_QUALIFIED = re.compile(r"(?:[\w-]+\.md(?:'s)?|[Ss]teps? \d+[a-z]?|[\w-]+-skill|coverage-check|create-skill) $")
# A section that goes on a list started by a citation of its own: "verify-publish.md §6 and §7".
_LISTED = re.compile(r"§\d+[a-z]?(?:\.\d+)?(?:'s)?(?:, and |, | and | or |/| / | to |–)$")


def _bare_sections(text: str) -> list[tuple[str, int]]:
    """Each section a bare `§X` or "section(s) N" names, with its offset: a citation with no file or step before it,
    and not on a list that one starts. A frontmatter comment's wrapped lines read as one."""
    text = text.replace("\n# ", " ")
    found = []
    for match in re.finditer(r"(?<![\w.])§(\d+[a-z]?(?:\.\d+)?)", text):
        start = match.start()
        while listed := _LISTED.search(text[max(0, start - 40):start]):
            start -= min(40, start) - listed.start()
        if not _QUALIFIED.search(text[max(0, start - 60):start]):
            found.append((match.group(1), match.start()))
    for match in re.finditer(r"(?<![\w.])[Ss]ections? (\d+[a-z]?)(?:(?:–| to | and )(\d+[a-z]?))?", text):
        if not _QUALIFIED.search(text[max(0, match.start() - 60):match.start()]):
            found += [(group, match.start()) for group in match.groups() if group]
    return found


def test_no_bare_citation_names_a_section_only_a_sibling_holds():
    """#1196: a section a file cites without its file's name is one it holds itself; a section that moved to the
    other file of its step (or, from a sub-reference, any section of the stages that load it) is cited with that
    file's name, so each citation still points where the section is."""
    sample = "see §6b and load-baseline.md §4 and §6; merge.md sections 3\u20134 and section 2"
    assert _bare_sections(sample) == [("6b", 4), ("2", sample.index("section 2"))]
    wrong = []
    for name, siblings in SPLIT_SIBLINGS.items():
        own = _anchors(name)
        other = set().union(*(_anchors(sibling) for sibling in siblings)) - own
        text = _read(REFS / name)
        for section, offset in _bare_sections(text):
            if section in other:
                wrong.append(f"{name}: §{section} at ...{text.replace(chr(10) + '# ', ' ')[max(0, offset - 60):offset + 10]}")
    assert not wrong, "\n".join(wrong)
