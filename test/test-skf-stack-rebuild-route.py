#!/usr/bin/env python3
"""A stack skill is never sent to Update Skill, which refuses every stack.

Update Skill's Stack Skill Guard ends each run on a stack with `blocked` and
names Create Stack Skill. The scripts' own words are held by
tests/skf-forger/test_forge_status.py and test_pipeline_gate.py; this file
holds the texts an agent reads:
  - each step that names Update Skill as the next workflow for a skill that
    exists says what to run for a stack
  - Create Stack Skill takes the code those places print, `SS <name>`, and
    the texts say which inputs it does not read from the published stack
  - its own flat-layout message names no US
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
SKILLS = REPO / "skills"


def _read(path: str) -> str:
    return (REPO / path).read_text(encoding="utf-8")


def _link_active(link: Path, version: str) -> None:
    """active -> version, with the Windows junction fallback test-skf-skill-inventory.py uses."""
    try:
        link.symlink_to(version, target_is_directory=True)
    except OSError as e:
        if os.name != "nt" or getattr(e, "winerror", None) not in (1314, 5):
            raise
        subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str((link.parent / version).resolve())], check=True,
                       capture_output=True, timeout=30)


def _parser():
    path = SKILLS / "skf-forger" / "scripts" / "parse-pipeline.py"
    spec = importlib.util.spec_from_file_location("skf_parse_pipeline_for_stacks", path)
    parser = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(parser)
    return parser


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
                  "`constituents` list", "a gap that a new build does not close needs a person",
                  "the run does not read the `project_path`, `skills` or `architecture_doc_path` the stack was built with from the "
                  "published stack, so the user passes them again; for a composed stack, the skills are the "
                  "`skill_name` values in `constituents`."), id="test-report"),
    pytest.param("skills/skf-test-skill/references/score.md",
                 ("**A stack skill** (`skill_type` is `stack` in its metadata.json)", TEST_SKILL,
                  "recommend create-stack-skill, which builds the stack again",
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
                  "with `mode=compose` after it when `compose_mode_stack` is true",
                  "it does not apply the Priority Actions one by one",
                  "the run does not read the `project_path`, `skills` or `architecture_doc_path` the stack was built with from the "
                  "published stack, so the user passes them again; for a composed stack, the skills are the "
                  "`skill_name` values in the provenance map's `constituents`",
                  "Under **New public API outside the scope**, write \"Create Stack Skill picks its scope anew when it "
                  "builds the stack again.\" in place of the sentence there: a stack has no brief, so name neither "
                  "`skf-brief-skill` nor update-skill."), id="audit-report"),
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
                 ("report a `message` that names `SS`. `next` is null, too, when the step to come is a US for a stack "
                  "skill, which Update Skill refuses: the journal halted that step before it ran, so start no Update "
                  "Skill and go to step 5, whose `user_action` names the `SS` to run.",
                  "When `next` is null, the chain stopped again before a US for a stack skill, as in step d: go to step 5.",
                  "An `error` of `not-built-again` means that the stack has no new build since the chain stopped: the "
                  "journal keeps its offer, so say its `message` in the HALT below."),
                 id="pipeline-mode"),
    pytest.param("skills/bmod-skf/scripts/knowledge/skill-lifecycle.md",
                 ("| User has a stack skill that may be outdated | AS, then SS with the stack's name (and "
                  "`mode=compose` for a composed stack) when it found drift |",
                  "A stack skill has no US step, since Update Skill refuses every stack: after an AS that found "
                  "drift, run **SS** with the stack's name (and `mode=compose` for a composed stack, and the "
                  "inputs the stack was built with), then TS \u2192 EX. A chain takes no `mode`, so SS runs on its own: a "
                  "chain that would go on to US stops before it and asks for that run, and a resume goes on at TS "
                  "once SS has run."), id="lifecycle"),
    pytest.param("skills/bmod-skf/scripts/shared/references/pipeline-contracts.md",
                 ("run `US` on the skill the target already has, or `SS` when it is a stack skill",), id="contracts"),
    pytest.param("docs/workflows.md",
                 ("To build a stack again, run `@Ferris SS <name>`, and add `mode=compose` for a stack that was "
                  "composed from other skills, since a project with dependency manifests otherwise gets a code-mode "
                  "stack. Pass the `project_path`, `skills` and `architecture_doc_path` the stack was built with "
                  "again: the run does not read them from the published stack. For a composed stack, the skills are "
                  "listed under `constituents` in its `provenance-map.json`, in the stack's version folder under "
                  "`forge-data/`.",
                  "A chain that names the stack in SS's bracket takes neither `mode` nor these inputs, so run SS on its "
                  "own, then `TS[<name>] EX`.",
                  "a name that ends in `-stack` typed alone, as in `@Ferris SS acme-web-stack`, is this input; so is, "
                  "typed alone, the name of a stack SKF made that lacks the ending, and only then is nothing appended)",
                  "fail routes to Update Skill (Create Stack Skill for a stack) with a gap report",
                  "then run `@Ferris US <name>` yourself (for a stack skill, `@Ferris SS <name>`, with "
                  "`mode=compose` for a composed one)",
                  "so for a stack `maintain` stops before US, whatever drift AS found, and asks you to run SS.",
                  "Where a stack skill would get US, which refuses it, the offer asks you to run `@Ferris SS <name>` first, as "
                  "[Reruns](#stack-skill-ss) says. Once you have, take the offer, with `--headless` too, and the "
                  "pipeline goes on at TS; it refuses until the stack's `metadata.json` has a later `generation_date`, or "
                  "another one in a file written since the pipeline stopped. To go on without building it again, run "
                  "`@Ferris TS[<name>] EX`.",
                  "`create-stack-skill` in its place for a stack skill"), id="docs"),
    pytest.param("skills/skf-forger/SKILL.md",
                 ("For a recommended `SS <name>`, say in one line that the user must pass the inputs the stack was built "
                  "with (its project path, skills and architecture document) again, since the run does not read them from "
                  "the published stack.",),
                 id="workflow-status"),
    pytest.param("docs/verifying-a-skill.md",
                 ("or `@Ferris SS <name>` for a stack skill, which Update Skill does not take (with `mode=compose` "
                  "for a stack composed from other skills)",
                  "Recommend update-skill (create-stack-skill for a stack)"), id="docs-gate"),
    pytest.param("skills/skf-rename-skill/references/select.md",
                 ("run `@Ferris TS {old_name}` (or AS or EX) once to move it into that layout",), id="rename-flat"),
])
def test_each_text_that_names_update_skill_says_what_a_stack_takes(path, tokens):
    text = _read(path)
    for token in tokens:
        assert token in text, (path, token)


def test_an_audit_with_no_map_names_the_workflow_that_writes_one():
    """Create Skill writes the map of a skill and Create Stack Skill that of a stack, which the audit cannot tell yet."""
    said = next(line for line in _read("skills/skf-audit-skill/references/init.md").splitlines()
                if line.startswith("**If `{provenanceMap}` is null**"))
    assert ("`[CS] Create Skill`, or for a stack skill `[SS] Create Stack Skill`, with the inputs it was built with."
            ) in said


def test_the_rule_stands_before_the_branches_it_changes():
    """An agent reads the step from the top: the stack rule comes before the first branch that names update-skill."""
    report = _read("skills/skf-test-skill/references/report.md").split("**Recommended next step:**", 1)[1]
    assert report.index("For a stack skill") < report.index("{IF PASS:}")
    score = _read("skills/skf-test-skill/references/score.md")
    stack = score.index("**A stack skill**")
    assert "recommend" in score[stack:].lower() and score.index("### 5.") < stack < score.index("### 6.")
    hard = _read("skills/skf-test-skill/references/step-hard-gate.md")
    assert (hard.index("**Recommended next step:** `@Ferris US") < hard.index("For a stack skill")
            < hard.index("Then load and execute `{blockedStepFile}`"))
    audit = _read("skills/skf-audit-skill/references/report.md")
    assert audit.index("**A stack skill**") < audit.index("**New public API outside the scope.** update-skill's")
    assert audit.index("**A stack skill**") < audit.index("[US] Update Skill` with")


def test_create_stack_skill_takes_the_code_the_places_above_print():
    """`SS acme-stack` gives the name with no input name, and a Ferris bracket hands it on as `target`."""
    init = _read("skills/skf-create-stack-skill/references/init.md")
    assert ("A bare name that ends in `-stack`, given with no input name (`SS acme-web-stack`) or as the `target` a "
            "Ferris bracket hands on (`SS[acme-web-stack]`), is the `stack_name` input; a folder of that name is not "
            "read (`project_path` scans one).") in init
    contract = _read("skills/skf-create-stack-skill/references/invocation-contract.md")
    assert "a bare name that ends in `-stack`, or such a name as a Ferris bracket's `target`, is this input" in contract
    [step] = _parser().parse_pipeline("SS[acme-web-stack]")["plan"]
    assert (step["code"], step["target"]) == ("SS", "acme-web-stack")


def test_the_name_of_a_stack_without_the_ending_is_taken_as_it_stands(tmp_path):
    """Rename Skill can leave such a name, and WS prints it. The step reads two values, and the helper's own answer
    holds them, in both layouts; a stack SKF did not make, and a skill of another type, do not pass."""
    init = _read("skills/skf-create-stack-skill/references/init.md")
    rule = ("A bare name without that ending, given in either way, is `{stack_name}` as it stands, with no `-stack` "
            "appended, when a stack skill SKF made has it (Rename Skill can leave one): `uv run "
            "{skillInventoryHelper} \"{skills_output_folder}\" --skill '{the name}'` (the helper Ownership, phase 1 below "
            "names) lists it under `skills` with `skf_skill` true, and the `metadata.json` in its `active_path` has "
            "`skill_type` `\"stack\"`. Any other bare name that the run does not take for `skills` or "
            "`project_path` (`SS hono` can name a library, `SS apps/web` a folder), such as one the helper fails on or does "
            "not list, does not name the stack: once the **Default name** call below has bound `{stack_name}`, say in one "
            "line \"SKF could not confirm `{the name}` as a stack it made, so this run uses the stack "
            "name `{stack_name}`.\" and append `{step: \"step-01\", severity: \"warn\", code: \"stack-name-not-used\", "
            "message: <that line>}` to `workflow_warnings[]`. When the input or a bare name gave the bound name, check "
            "it with the name rule step 7's pre-commit check applies to the stack's folder.")
    assert init.index("**Warnings.** Each `workflow_warnings[]` entry") < init.index(rule)
    assert rule in init and "with `-stack` appended when it does not already end in it" in init
    assert ("and one without that ending that names a stack skill SKF made is that stack's name as it stands; any other that "
            "the run does not take for `skills` or `project_path` does not name the stack, and the run warns which stack name it takes.") in _read(
        "skills/skf-create-stack-skill/references/invocation-contract.md")

    made = {"generated_by": "create-stack-skill", "skill_type": "stack"}
    packages = {"acme-web": ("1.0.0", made), "flat-web": (None, made), "foreign": ("1.0.0", {"skill_type": "stack"}),
                "single": ("1.0.0", {**made, "skill_type": "single"})}
    for name, (version, fields) in packages.items():
        package = tmp_path / name / version / name if version else tmp_path / name
        package.mkdir(parents=True)
        metadata = {"name": name, "version": "1.0.0", **fields}
        (package / "metadata.json").write_text(json.dumps(metadata), encoding="utf-8")
        (package / "SKILL.md").write_text(f"---\nname: {name}\n---\n# {name}\n", encoding="utf-8")
        if version:
            _link_active(tmp_path / name / "active", version)
    helper = SKILLS / "bmod-skf" / "scripts" / "skf-skill-inventory.py"

    def taken(name: str) -> bool:
        out = json.loads(subprocess.run([sys.executable, str(helper), str(tmp_path), "--skill", name],
                                        capture_output=True, encoding="utf-8").stdout)
        entry = next((s for s in out.get("skills", []) if s["name"] == name), {})
        if entry.get("skf_skill") is not True:
            return False
        metadata = json.loads(Path(entry["active_path"], "metadata.json").read_text(encoding="utf-8"))
        return metadata.get("skill_type") == "stack"

    assert {name: taken(name) for name in (*packages, "missing")} == {
        "acme-web": True, "flat-web": True, "single": False, "foreign": False, "missing": False}


def test_a_chain_takes_a_stacks_name_and_no_mode():
    """What the lifecycle guide and the docs say of `mode=compose`."""
    parser = _parser()
    assert parser.parse_pipeline("SS[acme-web] TS EX")["valid"] is True
    for text in ("SS[acme-web] mode=compose TS EX", "SS[acme-web mode=compose] TS EX"):
        assert parser.parse_pipeline(text)["valid"] is False


def test_the_release_note_says_when_the_offer_names_update_skill():
    """Read while it is there: a fragment is refused an edit once it is released."""
    fragment = REPO / "changes" / "pipeline-stack-route.yaml"
    for sentence in (
            "and after a failed test or a drift stop of a stack, the offer the pipeline leaves, and so `WS`, still names "
            "`US <name>`. Drop that offer and run `SS <name>` on its own, then `TS[<name>] EX`.",
            "For any skill still in the flat layout, not only a stack, Rename Skill's message now names Test Skill, Audit "
            "Skill and Export Skill as the ways to move it, and Update Skill no longer.") if fragment.exists() else ():
        assert sentence in fragment.read_text(encoding="utf-8"), sentence
    unused = REPO / "changes" / "stack-name-not-used.yaml"
    assert not unused.exists() or (
        "When the name does not end in `-stack`, is not the name of a stack SKF made and is not taken for `skills` or "
        "`project_path`, the run takes the default stack name, says so and records the warning `stack-name-not-used`."
    ) in unused.read_text(encoding="utf-8")


def test_a_resumed_draft_keeps_the_warnings_on_the_name():
    """[Y] deletes the run folder that holds it."""
    resume = next(line for line in _read("skills/skf-create-stack-skill/references/init.md").splitlines()
                  if line.startswith("- **[Y]:** delete this run's new folder"))
    assert "(it holds at most the resolver warning, `stack-name-not-used` and `earlier-stack-name`)" in resume
    assert "When this run appended `stack-name-not-used` or `earlier-stack-name`, record that entry in that folder too" in resume
    assert resume.index("bind `{run_dir}` to the found folder") < resume.index("When this run appended")


@pytest.mark.parametrize("step", ["init.md", "generate-output.md"])
def test_create_stack_skills_own_layout_message_names_no_us(step):
    """US would move the flat stack to the versioned layout and then refuse it."""
    text = _read(f"skills/skf-create-stack-skill/references/{step}")
    assert "Run `@Ferris TS {stack_name}` (or AS or EX) once" in text
    assert not re.search(r"@Ferris US|\(or US", text)
