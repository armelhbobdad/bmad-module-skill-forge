#!/usr/bin/env python3
"""A stack skill is never sent to Update Skill, which refuses every stack.

Update Skill's Stack Skill Guard ends each run on a stack with `blocked` and
names Create Stack Skill. The scripts' own words are held by
tests/skf-forger/test_forge_status.py and test_pipeline_gate.py; this file
holds the texts an agent reads:
  - each step that names Update Skill as the next workflow for a skill that
    exists says what to run for a stack
  - Create Stack Skill takes the code those places print, `SS <name>`
  - its own flat-layout message names no US
"""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
SKILLS = REPO / "skills"


def _read(path: str) -> str:
    return (REPO / path).read_text(encoding="utf-8")


def test_update_skill_refuses_every_stack():
    """The rule all the others rest on: once Update Skill takes a stack, these texts can go."""
    text = _read("skills/skf-update-skill/references/init.md")
    guard = text.split("### Stack Skill Guard", 1)[1].split("\n### ", 1)[0]
    assert "blocked" in guard and "skf-create-stack-skill" in guard


TEST_SKILL = "Update Skill refuses every stack"


@pytest.mark.parametrize("path,tokens", [
    pytest.param("skills/skf-test-skill/references/report.md",
                 ("For a stack skill (`skill_type` is `stack` in its metadata.json)", TEST_SKILL,
                  "`@Ferris SS {skill_name}`, with `mode=compose` after it when the provenance map holds a "
                  "`constituents` list"), id="test-report"),
    pytest.param("skills/skf-test-skill/references/score.md",
                 ("**A stack skill** (`skill_type` is `stack` in its metadata.json)", TEST_SKILL,
                  "The `nextWorkflow` stays the one settle writes."), id="test-score"),
    pytest.param("skills/skf-test-skill/references/step-hard-gate.md",
                 ("show `@Ferris SS {skill_name}` as the recommended next step instead", TEST_SKILL,
                  "with `mode=compose` after it when the provenance map holds a `constituents` list"),
                 id="test-hard-gate"),
    pytest.param("skills/skf-test-skill/references/init.md",
                 ("(route to update-skill, or to create-stack-skill for a stack skill)",
                  "(update-skill, or create-stack-skill for a stack skill, runs"), id="test-frontmatter"),
    pytest.param("skills/skf-audit-skill/references/report.md",
                 ("**A stack skill** (the frontmatter's `is_stack_skill` is true). Update Skill refuses every stack",
                  "write `[SS] Create Stack Skill` there, without `--target-ref`",
                  "with `mode=compose` after it when `compose_mode_stack` is true"), id="audit-report"),
    pytest.param("skills/skf-analyze-source/references/step-auto-scope-coexistence.md",
                 ("US refuses a stack skill, which SS builds again",), id="analyze-merge"),
    pytest.param("skills/skf-analyze-source/references/recommend.md",
                 ("already-skilled \u2192 recommend update-skill, or create-stack-skill for a stack skill}",
                  "**Already-skilled (recommend update-skill, or create-stack-skill for a stack skill):**"),
                 id="analyze-recommend"),
    pytest.param("skills/skf-analyze-source/references/identify-units.md",
                 ("(recommend `update-skill` instead, or `create-stack-skill` for a stack skill)",
                  "run update-skill (create-stack-skill for a stack skill) if its source changed"), id="analyze-units"),
    pytest.param("skills/skf-analyze-source/references/init.md",
                 ("running update-skill (create-stack-skill for a stack skill) instead",), id="analyze-init"),
    pytest.param("skills/skf-analyze-source/references/unit-detection-heuristics.md",
                 ("(recommend update-skill instead, or create-stack-skill for a stack skill)",), id="analyze-rule"),
    pytest.param("skills/skf-analyze-source/references/discover-additional-source.md",
                 ("drop it (recommend update-skill, or create-stack-skill for a stack skill)",), id="analyze-added"),
    pytest.param("skills/skf-export-skill/references/load-skill.md",
                 ("or run update-skill (create-stack-skill for a stack skill) or create-skill to rebuild",),
                 id="export-halt"),
    pytest.param("skills/skf-export-skill/references/summary.md",
                 ("- **update-skill** (create-stack-skill for a stack skill): After refactoring",), id="export-next"),
    pytest.param("skills/skf-analyze-source/references/generate-briefs.md",
                 ("(create-stack-skill when it is a stack skill)",), id="analyze-briefs"),
    pytest.param("skills/skf-forger/references/pipeline-mode.md",
                 ("report a `message` that names `SS`: the skill is a stack, which Update Skill refuses",),
                 id="pipeline-mode"),
    pytest.param("skills/bmod-skf/scripts/knowledge/skill-lifecycle.md",
                 ("| User has a stack skill that may be outdated | AS, then SS with the stack's name when it found "
                  "drift |", "A stack skill has no US step, since Update Skill refuses every stack"), id="lifecycle"),
    pytest.param("skills/bmod-skf/scripts/shared/references/pipeline-contracts.md",
                 ("run `US` on the skill the target already has, or `SS` when it is a stack skill",), id="contracts"),
    pytest.param("docs/workflows.md",
                 ("To build a stack again, run `@Ferris SS <name>`, and add `mode=compose` for a stack that was "
                  "composed from other skills",
                  "then run `@Ferris US <name>` yourself (for a stack skill, `@Ferris SS <name>`)"), id="docs"),
    pytest.param("docs/verifying-a-skill.md",
                 ("or `@Ferris SS <name>` for a stack skill, which Update Skill does not take",), id="docs-gate"),
])
def test_each_text_that_names_update_skill_says_what_a_stack_takes(path, tokens):
    text = _read(path)
    for token in tokens:
        assert token in text, (path, token)


def test_the_rule_stands_before_the_branches_it_changes():
    """An agent reads the step from the top: the stack rule comes before the first branch that names update-skill."""
    report = _read("skills/skf-test-skill/references/report.md").split("**Recommended next step:**", 1)[1]
    assert report.index("For a stack skill") < report.index("{IF PASS:}")
    score = _read("skills/skf-test-skill/references/score.md")
    stack = score.index("**A stack skill**")
    assert "recommend" in score[stack:].lower() and score.index("### 5.") < stack < score.index("### 6.")
    audit = _read("skills/skf-audit-skill/references/report.md")
    assert audit.index("**A stack skill**") < audit.index("[US] Update Skill` with")


def test_create_stack_skill_takes_the_code_the_places_above_print():
    """`SS acme-stack` gives the name with no input name, and a Ferris bracket hands it on as `target`."""
    init = _read("skills/skf-create-stack-skill/references/init.md")
    assert ("A bare name that ends in `-stack`, given with no input name (`SS acme-web-stack`) or as the `target` a "
            "Ferris bracket hands on (`SS[acme-web-stack]`), is the `stack_name` input.") in init
    contract = _read("skills/skf-create-stack-skill/references/invocation-contract.md")
    assert "a bare name that ends in `-stack`, or such a name as a Ferris bracket's `target`, is this input" in contract
    path = SKILLS / "skf-forger" / "scripts" / "parse-pipeline.py"
    spec = importlib.util.spec_from_file_location("skf_parse_pipeline_for_stacks", path)
    parser = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(parser)
    [step] = parser.parse_pipeline("SS[acme-web-stack]")["plan"]
    assert (step["code"], step["target"]) == ("SS", "acme-web-stack")


@pytest.mark.parametrize("step", ["init.md", "generate-output.md"])
def test_create_stack_skills_own_layout_message_names_no_us(step):
    """US would move the flat stack to the versioned layout and then refuse it."""
    text = _read(f"skills/skf-create-stack-skill/references/{step}")
    assert "Run `@Ferris TS {stack_name}` (or AS or EX) once" in text
    assert not re.search(r"@Ferris US|\(or US", text)
