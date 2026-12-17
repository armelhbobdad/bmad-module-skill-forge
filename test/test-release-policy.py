#!/usr/bin/env python3
"""docs/_internal/STABILITY.md, Release Policy: the rule 14.x releases follow.

ROADMAP.md's release policy, written into the stability contract (ROADMAP
14.1, "Release policy and CI"). The section names what enforces each rule
today and what only review checks. These tests hold it to the code, so it
promises nothing the code does not keep.

Covers:
  - The section states the four rules, what enforces them and what only
    review checks; the status line and the amendment list name v14.1.0
  - ROADMAP.md, RELEASING.md and CONTRIBUTING.md link to it, and its
    earliest date for 15.0 is ROADMAP.md's
  - Each check it names runs where it says: changes:pr in the required
    em-dash job, then in release.yaml the guard on main before the gate
  - Run with node: the gate (tools/changes.js) refuses a 14.x minor or patch
    that carries a breaking fragment or a removed covered item, a 15.0.0
    with no breaking fragment, and a breaking fragment with no migration,
    and lets a 14.x minor carry a changed fragment, the gap the section
    leaves to review; the guard (tools/release-state.js) refuses a 14.x
    stable release once npm's latest is 15.0.0
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).parent.parent
STABILITY = REPO_ROOT / "docs" / "_internal" / "STABILITY.md"
RELEASING = REPO_ROOT / "docs" / "_internal" / "RELEASING.md"
ROADMAP = REPO_ROOT / "ROADMAP.md"
CONTRIBUTING = REPO_ROOT / "CONTRIBUTING.md"
PACKAGE = REPO_ROOT / "package.json"
QUALITY = REPO_ROOT / ".github" / "workflows" / "quality.yaml"
RELEASE = REPO_ROOT / ".github" / "workflows" / "release.yaml"

HEADING = "## Release Policy"
ANCHOR = "release-policy"
RULES = (
    "**14.x is additive.**",
    "**A change that would move a verdict ships opt-in.**",
    "**A bug fix may move a result**",
    "**One 15.0 collects the default changes.**",
)
EARLIEST_15 = "no sooner than about March 2027"

needs_node = pytest.mark.skipif(
    shutil.which("node") is None or not (REPO_ROOT / "node_modules" / "semver").is_dir(),
    reason="the gate and the guard run under node with the semver dependency (npm ci)",
)


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def section() -> str:
    """The Release Policy section of STABILITY.md, up to the next level-2 heading."""
    text = _read(STABILITY)
    start = text.index(f"\n{HEADING}\n")
    end = text.index("\n## ", start + 1)
    return text[start:end]


def paragraph(lead: str) -> str:
    """The paragraph of the section that opens with the bold `lead`."""
    match = re.search(rf"^\*\*{re.escape(lead)}\*\* .*$", section(), re.MULTILINE)
    assert match, f"no paragraph opens with **{lead}**"
    return match.group(0)


def steps(workflow: Path) -> list[dict]:
    """Every step of every job of a workflow, in file order."""
    data = yaml.safe_load(_read(workflow))
    return [step for job in data["jobs"].values() for step in job.get("steps", [])]


def test_the_section_states_the_four_rules():
    text = section()
    positions = [text.find(rule) for rule in RULES]
    assert all(position >= 0 for position in positions), [rule for rule, at in zip(RULES, positions) if at < 0]
    assert positions == sorted(positions), "the rules are in ROADMAP.md's order"
    opt_in = text[positions[1] : positions[2]]
    for way in ("behind a flag or a preference", "in shadow", "as advice"):
        assert way in opt_in
    assert "says so plainly" in text[positions[2] : positions[3]]
    fifteen = text[positions[3] :]
    assert "migration" in fifteen and "`breaking`" in fifteen


def test_the_section_says_what_enforces_it_and_what_only_review_checks():
    enforces = paragraph("What enforces it today.")
    for check in ("`npm run changes:pr`", "`npm run validate:changes`", "`node tools/changes.js gate`", "`node tools/release-state.js guard`"):
        assert check in enforces, check
    # The machine checks read the Workflow Contract Surfaces bucket alone, through tools/covered-surfaces.js.
    assert "[§ Workflow Contract Surfaces](#workflow-contract-surfaces)" in enforces
    assert "tools/covered-surfaces.js" in enforces and (REPO_ROOT / "tools" / "covered-surfaces.js").is_file()
    assert "removes a covered item" not in enforces and "removed covered item" not in enforces
    review = paragraph("What only review checks.")
    assert "not verdicts" in review
    # The covered surfaces no machine check reads: the helper CLI (pin included), skf:* scripts, migrate --json,
    # the installation layout and the [modules.skf] keys.
    for surface in ("`pin` included", "`pin --yes` included", "`npm run skf:*` script", "`migrate --json` status or key",
                    "installation layout", "`[modules.skf]` config key"):
        assert surface in review, surface
    # And the module record's items: the code, name and update_source, a removed member, the bmad minimum, the
    # migration files. The programmatic API is @internal, not a covered surface, so the list leaves it out.
    for surface in ("module code, record name or `update_source`", "member skill removed", "minimum `bmad` version",
                    "migration file renumbered or removed"):
        assert surface in review, surface
    assert "programmatic API" not in review
    # The gap the section must not hide: a changed default passes the gate in a 14.x minor.
    assert "a `changed` fragment needs only a minor bump" in review


def test_the_amendment_is_recorded():
    text = _read(STABILITY)
    assert "was last amended at v14.1.0." in text.split("\n\n", 2)[1]
    entries = [line for line in text.splitlines() if line.startswith("- **v14.1.0**:")]
    assert len(entries) == 1 and f"(#{ANCHOR})" in entries[0]


def test_roadmap_releasing_and_contributing_link_to_the_section():
    assert f"(docs/_internal/STABILITY.md#{ANCHOR})" in _read(ROADMAP)
    assert f"(STABILITY.md#{ANCHOR})" in _read(RELEASING)
    assert f"(docs/_internal/STABILITY.md#{ANCHOR})" in _read(CONTRIBUTING)
    # STABILITY.md ships in the npm package, ROADMAP.md does not: the link back is a URL.
    assert "/blob/main/ROADMAP.md#release-policy)" in section()
    assert "\n## Release policy\n" in _read(ROADMAP)


def test_the_earliest_15_date_is_the_roadmaps():
    assert EARLIEST_15 in section()
    assert EARLIEST_15 in _read(ROADMAP)


def test_each_named_check_runs_where_the_section_says():
    scripts = json.loads(_read(PACKAGE))["scripts"]
    assert "changes:pr" in scripts and "validate:changes" in scripts
    em_dash = yaml.safe_load(_read(QUALITY))["jobs"]["em-dash"]
    assert any(step.get("run") == "npm run changes:pr" for step in em_dash["steps"])
    runs = [step.get("run", "") for step in steps(RELEASE)]
    guard = next(index for index, run in enumerate(runs) if "node tools/release-state.js guard" in run)
    gate = next(index for index, run in enumerate(runs) if "node tools/changes.js gate" in run)
    assert guard < gate
    assert "refs/heads/main" in steps(RELEASE)[guard]["if"]


# One case per claim: the gate's refusals for a release from 14.0.2, or a fragment's errors.
GATE = r"""
const changes = require('./tools/changes.js');
const releaseState = require('./tools/release-state.js');
const cases = JSON.parse(require('node:fs').readFileSync(0, 'utf8'));
const out = {};
for (const [name, c] of Object.entries(cases)) {
  if (c.guard) {
    out[name] = releaseState.decideGuard(c.guard).refusal ? ['refused'] : [];
    continue;
  }
  const fragments = c.fragments.map(([file, text]) => changes.parseFragment(file, text));
  if (c.errorsOnly) {
    out[name] = fragments.flatMap((fragment) => fragment.errors);
    continue;
  }
  const surfaces = { hard: c.hard || [], additive: [], review: [] };
  out[name] = changes.evaluateGate({
    next: c.next, bump: c.bump, current: '14.0.2', baseTag: 'v14.0.2', fragments, surfaces,
  }).refusals;
}
process.stdout.write(JSON.stringify(out));
"""

BREAKING = "type: breaking\nscope: skf-test-skill\nsummary: |\n  `--old` is gone.\nmigration: |\n  Use `--new`.\n"
CHANGED = "type: changed\nscope: skf-test-skill\nsummary: |\n  The default is different.\n"
FIXED = "type: fixed\nscope: skf-test-skill\nsummary: |\n  A crash is gone.\n"
REMOVED = {
    "group": "hard",
    "kind": "flag",
    "change": "removed",
    "workflow": "skf-test-skill",
    "token": "--old",
    "text": "skf-test-skill: flag `--old` removed",
}


@pytest.fixture(scope="module")
def verdicts() -> dict:
    cases = {
        "minor-with-breaking": {"next": "14.1.0", "bump": "minor", "fragments": [["changes/a.yaml", BREAKING]]},
        # A `fixed` fragment needs only a patch, so the removed item alone has to raise the minimum to major.
        "patch-removing-an-item": {
            "next": "14.0.3",
            "bump": "patch",
            "fragments": [["changes/a.yaml", FIXED]],
            "hard": [REMOVED],
        },
        "major-without-breaking": {"next": "15.0.0", "bump": "major", "fragments": [["changes/a.yaml", CHANGED]]},
        "major-with-breaking": {"next": "15.0.0", "bump": "major", "fragments": [["changes/a.yaml", BREAKING]]},
        "minor-changing-a-default": {"next": "14.1.0", "bump": "minor", "fragments": [["changes/a.yaml", CHANGED]]},
        "breaking-without-migration": {
            "errorsOnly": True,
            "fragments": [["changes/a.yaml", BREAKING.split("migration:")[0]]],
        },
        "14x-after-15": {"guard": {"bump": "patch", "version": "14.0.3", "next": "14.0.4", "latest": "15.0.0"}},
        "15x-after-15": {"guard": {"bump": "patch", "version": "15.0.0", "next": "15.0.1", "latest": "15.0.0"}},
    }
    proc = subprocess.run(
        ["node", "-e", GATE],
        cwd=REPO_ROOT,
        input=json.dumps(cases),
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)


@needs_node
def test_no_14x_release_carries_a_breaking_change(verdicts):
    assert any("below the minimum major" in refusal for refusal in verdicts["minor-with-breaking"])
    removing = verdicts["patch-removing-an-item"]
    assert any("below the minimum major" in refusal and f"hard surface change: {REMOVED['text']}" in refusal
               for refusal in removing), removing
    assert not any("fixed fragment" in refusal for refusal in removing), removing
    assert any("no breaking fragment names `--old`" in refusal for refusal in removing), removing


@needs_node
def test_15_needs_a_breaking_fragment_with_a_migration(verdicts):
    assert any("no fragment has type: breaking" in refusal for refusal in verdicts["major-without-breaking"])
    assert verdicts["major-with-breaking"] == []
    assert any("needs a migration" in error for error in verdicts["breaking-without-migration"])


@needs_node
def test_a_changed_default_passes_the_gate_in_a_14x_minor(verdicts):
    # What the section leaves to review: the gate cannot tell a changed default from other output.
    assert verdicts["minor-changing-a-default"] == []


@needs_node
def test_no_14x_stable_release_after_15(verdicts):
    assert verdicts["14x-after-15"] == ["refused"]
    assert verdicts["15x-after-15"] == []
