#!/usr/bin/env python3
"""Tests for skf-health-check-seen.py: the shared health check's fingerprints
and seen-issue cache (#1122).

src/shared/health-check.md used to have the model hash both fingerprints
through a sha1sum, shasum or python chain, read $HOME/.skf/health-check-seen.json,
map a bounded `gh issue view` through five branches and two legacy demotions,
and merge its record back by hand. The helper owns all of that now, so these
tests pin its behaviour instead of the prose:

- fingerprint: the golden hashes, and the rules that exit 2. The workflow
  and step file in one form whatever the install (a helper copied under a
  fake _bmad/skf/ tree prints what the src/ one prints), the 15 workflows
  the helper names, the slug of every heading of every step file, and the
  section and defect key it derives from a --stdin heading and name. With a
  short_description, the title, the regression title and the body header
  it prints, and the description's rules (UltraCode Goal's, #226). The
  health check's own stage, whose step file is shared/health-check.md for
  both files of the step.
- lookup: every branch, the legacy demotions, a cache that is not usable,
  the regression's opening line, --repo, with the gh call replaced in the
  loaded module (no test runs the gh a developer has installed), and end to
  end against a fake gh first on PATH (POSIX only: the fake is a script).
- record: the merge, the never-downgraded resolved record and the
  --regression call that replaces one, a resolved record recorded with the
  helper, a corrupt cache set aside, the lock, the failure paths, the
  Windows rename retry, and eight parallel writers.
- version: each install layout, and no version without blocking.
- queue: the draft copied unchanged under a free name, the header and title
  it checks, and the quoted commands it prints, which file an issue whose
  body holds no frontmatter and whose title the dedup Action reads.
- the relays that hold an instruction of their own (Update Skill's, Quick
  Skill's and Verify Stack's), derived from the relay files, are step files
  of their workflow; a bare relay is still refused (#226, quality gate
  round 1).
- settings: health_check_repo and health_check_autosubmit under
  [modules.skf], read through skf-preflight.py and BMAD's resolver, each
  typed value a state, with no YAML library.
- check-draft: a draft that names the project's or the home folder is
  refused, naming each line, before anything is posted. On Windows, the
  same answer on every Python, with the folder as Git Bash writes it
  (/d/work/proj) and as Windows does (D:\\work\\proj). In quoted output
  too: JSON's escapes, letters written as codes, colour codes.

No test reads or writes the real $HOME/.skf: every call names its cache, or
runs with HOME pointed at a temporary folder.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
import shlex
import subprocess
import sys
import time
import tomllib
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SRC = REPO / "skills"
HELPER = REPO / "skills" / "bmod-skf" / "scripts" / "skf-health-check-seen.py"
RUN_LOCK = REPO / "skills" / "bmod-skf" / "scripts" / "skf-run-lock.py"
QUICK_METADATA = REPO / "skills" / "bmod-skf" / "scripts" / "skf-render-quick-metadata.py"
SHARED_HEALTH_CHECK = REPO / "skills" / "bmod-skf" / "scripts" / "shared" / "health-check.md"
# What the step loads only for a finding: it holds every helper call but `settings`.
SHARED_FINDINGS = SHARED_HEALTH_CHECK.with_name("health-check-findings.md")
HEALTH_CHECK_REPO = "armelhbobdad/bmad-module-skill-forge"

# The worked example of the fingerprint prose test: two different defects in the only section of one step file.
SAMPLE = {"severity": "gap", "workflow": "skf-test-skill",
          "step_file": "src/skf-test-skill/references/inventory-contract.md",
          "section": "documented-inventory-contract"}
FP_A, FP_B, LEGACY = "fp-a54e7a6", "fp-ed2bb67", "fp-eb2d6f2"
# What --stdin gives for the sample: the step file's only heading, and the names of the two defects.
HEADING = "# Documented Inventory Contract"
NAMES = {FP_A: "const holding function", FP_B: "shared text"}
OTHER_FP = "fp-1234567"
URL = "https://github.com/armelhbobdad/bmad-module-skill-forge/issues/1"
DAY = "2026-11-12"
# JSON nested past the parser's depth: json.loads raises RecursionError, not ValueError.
DEEP = b"[" * 200_000

_MODULE = None


def _mod():
    """Load the helper lazily, so a missing helper fails each test, not collection."""
    global _MODULE
    if _MODULE is None:
        assert HELPER.is_file(), f"missing helper: {HELPER}"
        spec = importlib.util.spec_from_file_location("skf_health_check_seen", HELPER)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _MODULE = module
    return _MODULE


def _cli(*args: str, env: dict | None = None, timeout: float = 60, stdin: bytes | None = None,
         helper: Path = HELPER) -> tuple[int, str, str]:
    proc = subprocess.run([sys.executable, str(helper), *args], capture_output=True, env=env, timeout=timeout,
                          input=stdin if stdin is not None else b"")
    return proc.returncode, proc.stdout.decode("utf-8"), proc.stderr.decode("utf-8")


def _fingerprint_args(**over: str) -> list[str]:
    values = {**SAMPLE, "defect_key": "const-holding-function", **over}
    return ["fingerprint", "--severity", values["severity"], "--workflow", values["workflow"],
            "--step-file", values["step_file"], "--section", values["section"], "--defect-key", values["defect_key"]]


def _stdin_args(step_file: str = SAMPLE["step_file"], workflow: str = SAMPLE["workflow"],
                severity: str = SAMPLE["severity"]) -> list[str]:
    return ["fingerprint", "--severity", severity, "--workflow", workflow, "--step-file", step_file, "--stdin"]


def _names(heading: str = HEADING, name: str = NAMES[FP_A], **extra) -> bytes:
    return json.dumps({"section_heading": heading, "defect_name": name, **extra}).encode("utf-8")


def _sample_out(fp: str, key: str) -> dict:
    """What fingerprint prints for the sample with that key."""
    keyed = f"gap|skf-test-skill|{SAMPLE['step_file']}|{SAMPLE['section']}|{key}"
    return {"fp": fp, "legacy_fp": LEGACY, "tuple": keyed, "step_file": SAMPLE["step_file"],
            "section_slug": SAMPLE["section"], "defect_key": key}


def _found(verdict: str, record, matched_on: str | None, opening: str | None = None) -> dict:
    return {"verdict": verdict, "record": record, "matched_on": matched_on, "opening_line": opening}


UNSEEN = _found("unseen", None, None)


def _write_cache(path: Path, data) -> Path:
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return path


def _live(action: str = "created", url: str | None = URL) -> dict:
    record = {"action": action, "date": "2026-10-01"}
    if url is not None:
        record["issue_url"] = url
    return record


@pytest.fixture
def no_gh(monkeypatch):
    """gh_issue_state replaced by a recorder that fails the test when called."""
    calls = []

    def fake(issue_url, timeout=None):
        calls.append(issue_url)
        raise AssertionError(f"gh must not run here, got {issue_url!r}")

    monkeypatch.setattr(_mod(), "gh_issue_state", fake)
    return calls


@pytest.fixture
def gh_answer(monkeypatch):
    """gh_issue_state replaced by one that answers with the value set on it, recording each URL."""
    state = {"answer": None, "calls": []}

    def fake(issue_url, timeout=None):
        state["calls"].append(issue_url)
        return state["answer"]

    monkeypatch.setattr(_mod(), "gh_issue_state", fake)
    return state


# --------------------------------------------------------------------------
# fingerprint
# --------------------------------------------------------------------------


class TestFingerprint:
    def test_the_golden_fingerprints(self):
        """The prose test's worked example: the key keeps two defects of one section apart."""
        a = _mod().fingerprint(key="const-holding-function", **SAMPLE)
        b = _mod().fingerprint(key="shared-text", **SAMPLE)
        assert a == _sample_out(FP_A, "const-holding-function")
        assert b == _sample_out(FP_B, "shared-text")

    def test_the_hash_is_sha1_over_the_joined_fields(self):
        """Cross-checked with hashlib on the setup test's key, so the field order and the separator show here. Setup
        Forge, renamed skf-init-forge in SKF 13, hashes under its old name, so its findings keep their fingerprints."""
        key = "bug|skf-setup|src/skf-setup/references/report.md|emit-headless-json-envelope|result-envelope"
        out = _mod().fingerprint("bug", "skf-init-forge", "references/report.md", "emit-headless-json-envelope",
                                 "result-envelope")
        assert out["fp"] == "fp-" + hashlib.sha1(key.encode("utf-8")).hexdigest()[:7]
        legacy = key.rsplit("|", 1)[0]
        assert out["legacy_fp"] == "fp-" + hashlib.sha1(legacy.encode("utf-8")).hexdigest()[:7]
        assert out["tuple"] == key

    def test_the_cli_prints_the_fingerprints_and_the_fields_they_hash(self):
        code, out, err = _cli(*_fingerprint_args(defect_key="shared-text"))
        assert code == 0, err
        assert json.loads(out) == _sample_out(FP_B, "shared-text")
        assert err == ""

    @pytest.mark.parametrize("over, rule", [
        ({"severity": "nit"}, "--severity"),
        ({"defect_key": "one-two-three-four-five"}, "--defect-key"),
        ({"defect_key": "Shared-Text"}, "--defect-key"),
        ({"section": "Missing Path"}, "--section"),
        ({"section": "missing--path"}, "--section"),
        ({"workflow": "skf|test-skill"}, "--workflow"),
        ({"workflow": ""}, "--workflow"),
        ({"step_file": "references/a.md\nb"}, "--step-file"),
        ({"step_file": "references/a.md|b"}, "--step-file"),
        ({"step_file": ""}, "--step-file"),
        # `$` alone matches before a final newline: each rule is a fullmatch.
        ({"section": "documented-inventory-contract\n"}, "--section"),
        ({"defect_key": "shared-text\n"}, "--defect-key"),
    ])
    def test_a_value_that_breaks_its_rule_exits_2(self, over, rule):
        code, out, err = _cli(*_fingerprint_args(**over))
        assert code == 2
        assert out == ""
        error = json.loads(err)
        assert error["status"] == "error" and rule in error["message"]

    def test_a_four_word_key_is_allowed(self):
        code, out, err = _cli(*_fingerprint_args(defect_key="very-long-helper-name"))
        assert code == 0, err
        assert json.loads(out)["legacy_fp"] == LEGACY


# --------------------------------------------------------------------------
# fingerprint: one form whatever the install, and the heading and name it derives
# --------------------------------------------------------------------------

# The slugs a step file gives two headings, by file: a heading of either names one of them, so a defect there may
# share a section fingerprint with one in the other section. The two files that had some (extraction-patterns.md and
# tier-rules.md) now sit in shared/references/, which holds no step file: every step file's slugs name one section each.
KNOWN_DUPLICATE_SLUGS: dict[str, set[str]] = {}


def _chaining_workflows() -> list[str]:
    """The skf-* folders whose references/health-check.md loads the shared health check."""
    return sorted(path.parent.parent.name for path in SRC.glob("skf-*/references/health-check.md")
                  if "shared/health-check.md" in path.read_text(encoding="utf-8"))


class TestFixedForm:
    @pytest.mark.parametrize("step_file", [
        "inventory-contract.md",
        "references/inventory-contract.md",
        "src/skf-test-skill/references/inventory-contract.md",
        "_bmad/skf/skf-test-skill/references/inventory-contract.md",
        "/home/someone/project/_bmad/skf/skf-test-skill/references/inventory-contract.md",
        "C:\\work\\project\\_bmad\\skf\\skf-test-skill\\references\\inventory-contract.md",
    ])
    def test_every_form_of_the_step_file_gives_one_fingerprint(self, step_file):
        """A checkout, a CLI install and a plugin name the step file differently: one fingerprint for all."""
        for flags, stdin in ((_fingerprint_args(step_file=step_file), None), (_stdin_args(step_file), _names())):
            code, out, err = _cli(*flags, stdin=stdin)
            assert code == 0, err
            assert json.loads(out) == _sample_out(FP_A, "const-holding-function")

    def test_workflows_are_the_folders_that_end_in_the_health_check(self):
        assert sorted(_mod().WORKFLOWS) == _chaining_workflows()
        assert len(_mod().WORKFLOWS) == 15 and "skf-forger" not in _mod().WORKFLOWS

    @pytest.mark.parametrize("workflow", ["create-skill", "skf-forger", "skf-nope", "Test Skill", "SKF-TEST-SKILL"])
    def test_a_workflow_that_is_not_one_of_the_15_exits_2_naming_them(self, workflow):
        code, out, err = _cli(*_fingerprint_args(workflow=workflow))
        assert code == 2 and out == ""
        message = json.loads(err)["message"]
        assert "--workflow" in message
        assert all(name in message for name in _mod().WORKFLOWS)

    @pytest.mark.parametrize("step_file", [
        "nope.md",
        "references/",
        "..",
        "health-check.md",  # the relay: it only loads the shared health check
        "src/skf-test-skill/references/health-check.md",
        "src/skf-create-skill/references/inventory-contract.md",  # the name exists here, the path is another skill's
        "_bmad/skf/skf-forger/references/inventory-contract.md",
        "src/skf-test-skill/SKILL.md",
        # Letter case counts on every OS: a file system that ignores it would otherwise hash another name.
        "Inventory-Contract.md",
        "src/skf-test-skill/references/INVENTORY-CONTRACT.MD",
        "Health-Check.md",
        "HEALTH-CHECK.MD",
    ])
    def test_a_step_file_that_is_not_the_workflows_exits_2(self, step_file):
        for flags, stdin in ((_fingerprint_args(step_file=step_file), None), (_stdin_args(step_file), _names())):
            code, out, err = _cli(*flags, stdin=stdin)
            assert code == 2 and out == ""
            assert "--step-file" in json.loads(err)["message"]

    @pytest.mark.parametrize("step_file", [
        "/home/skf-user/skf-work/_bmad/skf/skf-test-skill/references/inventory-contract.md",
        # Only the folder that holds references/ names the step file's skill: one further up is the user's.
        "/home/u/skf-init-forge/proj/_bmad/skf/skf-test-skill/references/inventory-contract.md",
        "/home/u/skf-create-skill/src/skf-test-skill/references/inventory-contract.md",
    ])
    def test_a_folder_above_the_skill_does_not_matter(self, step_file):
        code, out, err = _cli(*_stdin_args(step_file), stdin=_names())
        assert code == 0, err
        assert json.loads(out)["fp"] == FP_A

    @pytest.mark.parametrize("relay", ["health-check.md", "Health-Check.md", "HEALTH-CHECK.MD"])
    def test_the_relay_is_refused_in_any_letter_case(self, relay):
        code, _, err = _cli(*_stdin_args(relay), stdin=_names())
        assert code == 2 and "relay" in json.loads(err)["message"]

    def test_a_step_file_of_another_workflow_is_that_workflows(self):
        """A step file under Create Skill's references/ is Create Skill's whichever workflow was running: the workflow
        is the one whose references/ holds it, so the finding gets one fingerprint."""
        step_file = "_bmad/skf/skf-create-skill/references/extract.md"
        names = _names("### 1. Load Extraction Patterns", "extraction patterns")
        code, out, err = _cli(*_stdin_args(step_file, workflow="skf-update-skill"), stdin=names)
        assert code == 2 and out == ""
        message = json.loads(err)["message"]
        assert ("is in skf-create-skill/references/, so --workflow is skf-create-skill: the workflow whose references/ "
                "folder holds the step file") in message
        assert " or " not in message.split(": ", 1)[1], "one fix, not two"
        code, out, err = _cli(*_stdin_args(step_file, workflow="skf-create-skill"), stdin=names)
        assert code == 0, err
        assert json.loads(out)["step_file"] == "src/skf-create-skill/references/extract.md"

    @pytest.mark.parametrize("agent", [".agents", ".claude"])
    def test_a_copy_under_an_installed_tree_prints_what_the_checkout_prints(self, tmp_path, agent):
        """The helper finds the step files from its own place: an install's module root, _bmad/skf/scripts/, reads
        them in the agent skills folders of the project that holds _bmad/, never through {project-root}."""
        project = tmp_path / "project"
        (project / "_bmad" / "skf" / "scripts").mkdir(parents=True)
        copied = project / "_bmad" / "skf" / "scripts" / HELPER.name
        copied.write_bytes(HELPER.read_bytes())
        references = project / agent / "skills" / "skf-test-skill" / "references"
        references.mkdir(parents=True)
        (references / "inventory-contract.md").write_bytes(
            (SRC / "skf-test-skill" / "references" / "inventory-contract.md").read_bytes())
        env = _home_isolated(tmp_path)  # a global SKF install on this machine is not searched
        for step_file in ("inventory-contract.md", f"{agent}/skills/skf-test-skill/references/inventory-contract.md"):
            installed = _cli(*_stdin_args(step_file), stdin=_names(), helper=copied, env=env)
            checkout = _cli(*_stdin_args(step_file), stdin=_names(), env=env)
            assert installed[0] == checkout[0] == 0, installed[2] + checkout[2]
            assert json.loads(installed[1]) == json.loads(checkout[1]) == _sample_out(FP_A, "const-holding-function")
        # Another step file is not in that tree, though the checkout has it.
        code, _, err = _cli(*_stdin_args("report.md"), stdin=_names(), helper=copied, env=env)
        assert code == 2 and "--step-file" in json.loads(err)["message"]

    @staticmethod
    def _member(skills: Path, *, record: bool, step_file: bool = True) -> None:
        """Test Skill's member folder in a skills folder: an SKF 13 one holds bmod.toml, a copy SKF 12 left holds
        none. Without step_file its references/ holds another file only."""
        references = skills / "skf-test-skill" / "references"
        references.mkdir(parents=True)
        if record:
            (references.parent / "bmod.toml").write_text('[skill]\nbmod = "bmod-skf"\n', encoding="utf-8")
        name = "inventory-contract.md" if step_file else "an-skf-12-step.md"
        (references / name).write_bytes((SRC / "skf-test-skill" / "references" / "inventory-contract.md").read_bytes())

    @staticmethod
    def _installed_helper(project: Path) -> Path:
        (project / "_bmad" / "skf" / "scripts").mkdir(parents=True)
        copied = project / "_bmad" / "skf" / "scripts" / HELPER.name
        copied.write_bytes(HELPER.read_bytes())
        return copied

    def test_a_global_install_reads_the_member_skills_under_the_home_folder(self, tmp_path):
        """`npx skills add -g` puts the member skills under the home folder and `bmad setup skf` the module root in
        the project: the step file is found there, so the finding gets its fingerprint."""
        copied = self._installed_helper(tmp_path / "project")
        env = _home_isolated(tmp_path)
        self._member(tmp_path / "home" / ".claude" / "skills", record=True)
        code, out, err = _cli(*_stdin_args("inventory-contract.md"), stdin=_names(), helper=copied, env=env)
        assert code == 0, err
        assert json.loads(out) == _sample_out(FP_A, "const-holding-function")

    @pytest.mark.parametrize("skf_13_in", ["project", "home"])
    def test_an_skf_13_member_comes_before_a_copy_skf_12_left(self, tmp_path, skf_13_in):
        """Before `bmad migrate skf`, a project's skills folder can still hold SKF 12's copy of a workflow, which
        holds no bmod.toml: the SKF 13 member skill, in the project or under the home folder, is the one read, though
        the copy's folder (.agents/) sorts first."""
        project = tmp_path / "project"
        copied = self._installed_helper(project)
        env = _home_isolated(tmp_path)
        self._member(project / ".agents" / "skills", record=False, step_file=False)
        self._member((project if skf_13_in == "project" else tmp_path / "home") / ".claude" / "skills", record=True)
        code, out, err = _cli(*_stdin_args("inventory-contract.md"), stdin=_names(), helper=copied, env=env)
        assert code == 0, err
        assert json.loads(out)["fp"] == FP_A

    def test_the_projects_member_skills_come_before_the_home_folders(self, tmp_path):
        project = tmp_path / "project"
        copied = self._installed_helper(project)
        env = _home_isolated(tmp_path)
        self._member(project / ".claude" / "skills", record=True, step_file=False)
        self._member(tmp_path / "home" / ".agents" / "skills", record=True)
        code, _, err = _cli(*_stdin_args("inventory-contract.md"), stdin=_names(), helper=copied, env=env)
        assert code == 2 and "is no file of skf-test-skill/references/" in json.loads(err)["message"]

    @pytest.mark.skipif(os.name == "nt" or (hasattr(os, "geteuid") and os.geteuid() == 0),
                        reason="a folder's mode bits deny nothing on Windows or to root")
    def test_a_folder_the_search_cannot_read_holds_nothing(self, tmp_path):
        """A dot folder of the home folder that cannot be read (is_dir raises PermissionError through Python 3.13) is
        passed over, never a crash, and the project's member skills are still read."""
        project = tmp_path / "project"
        here = self._installed_helper(project).parent
        self._member(project / ".claude" / "skills", record=False)
        locked = tmp_path / "home" / ".locked"
        (locked / "skills").mkdir(parents=True)
        locked.chmod(0)
        try:
            assert _mod().workflow_references("skf-test-skill", here, tmp_path / "home") == (
                project / ".claude" / "skills" / "skf-test-skill" / "references")
        finally:
            locked.chmod(0o755)

    def test_the_record_in_an_agent_skills_folder_reads_the_skills_beside_it(self, tmp_path):
        """A record whose scripts/ run from an agent's skills folder finds the member skills beside it, before any
        other agent's copy."""
        skills = tmp_path / "project" / ".claude" / "skills"
        (skills / "bmod-skf" / "scripts").mkdir(parents=True)
        copied = skills / "bmod-skf" / "scripts" / HELPER.name
        copied.write_bytes(HELPER.read_bytes())
        (skills / "skf-test-skill" / "references").mkdir(parents=True)
        (skills / "skf-test-skill" / "references" / "report.md").write_text("# Report\n\n## Beside\n",
                                                                            encoding="utf-8")
        code, out, err = _cli(*_stdin_args("report.md", severity="bug"), helper=copied, stdin=_names("## Beside", "x"))
        assert code == 0, err
        assert json.loads(out)["step_file"] == "src/skf-test-skill/references/report.md"

    @pytest.mark.parametrize("fp, name", sorted(NAMES.items()))
    @pytest.mark.parametrize("heading", [HEADING, "Documented Inventory Contract",
                                         "  #   Documented Inventory Contract  ", "# Documented Inventory Contract #"])
    def test_stdin_gives_the_pinned_fingerprints(self, fp, name, heading):
        code, out, err = _cli(*_stdin_args(), stdin=_names(heading, name))
        assert code == 0, err
        assert json.loads(out) == _sample_out(fp, NAMES[fp].replace(" ", "-"))

    def test_the_spec_example_heading_and_name(self, tmp_path):
        """A numbered heading loses its numbering and a script's path, extension and line go."""
        module = tmp_path / "skills"
        (module / "bmod-skf" / "scripts").mkdir(parents=True)
        copied = module / "bmod-skf" / "scripts" / HELPER.name
        copied.write_bytes(HELPER.read_bytes())
        (module / "skf-test-skill" / "references").mkdir(parents=True)
        (module / "skf-test-skill" / "references" / "report.md").write_text(
            "# Report\n\n### 5a. Live-Submit Path: X\n", encoding="utf-8")
        code, out, err = _cli(*_stdin_args("report.md", severity="bug"), helper=copied,
                              stdin=_names("### 5a. Live-Submit Path: X", "scripts/gate_eval.py:42"))
        assert code == 0, err
        payload = json.loads(out)
        assert (payload["section_slug"], payload["defect_key"]) == ("live-submit-path-x", "gate-eval")
        keyed = "bug|skf-test-skill|src/skf-test-skill/references/report.md|live-submit-path-x|gate-eval"
        assert payload["tuple"] == keyed
        assert payload["fp"] == "fp-" + hashlib.sha1(keyed.encode("utf-8")).hexdigest()[:7]

    @pytest.mark.parametrize("heading", ["documented inventory contract", "DOCUMENTED INVENTORY CONTRACT",
                                         "## Documented-Inventory Contract!", "documented-inventory-contract",
                                         "1. Documented Inventory Contract"])
    def test_a_heading_in_another_case_or_punctuation_names_the_same_section(self, heading):
        """Copied in another form, the heading still gives its section's slug, so the step need not fall back on the
        coarser heading that encloses it."""
        code, out, err = _cli(*_stdin_args(), stdin=_names(heading))
        assert code == 0, err
        assert json.loads(out) == _sample_out(FP_A, "const-holding-function")

    @pytest.mark.parametrize("heading", ["# !!", "###", "-- --"])
    def test_a_heading_that_yields_no_slug_exits_2(self, heading):
        code, out, err = _cli(*_stdin_args(), stdin=_names(heading))
        assert code == 2 and out == ""
        assert "yields no slug" in json.loads(err)["message"]

    @pytest.mark.parametrize("heading", ["Documented Inventory", "## Elsewhere",
                                         "Live-Submit Path: Compute Fingerprint and Dedup"])
    def test_a_heading_that_is_not_the_step_files_own_exits_2(self, heading):
        code, out, err = _cli(*_stdin_args(), stdin=_names(heading))
        assert code == 2 and out == ""
        message = json.loads(err)["message"]
        assert "section_heading" in message and SAMPLE["step_file"] in message

    def test_a_heading_line_in_fenced_code_or_frontmatter_is_no_heading(self, tmp_path):
        step = tmp_path / "step.md"
        step.write_text("---\n# front: matter\n---\n# Step 5\n\n```markdown\n# Deferred Work\n```\n\n~~~~\n"
                        "## In tildes\n~~~~\n## Route on the verdict ##\n", encoding="utf-8")
        assert _mod()._stage_headings(step) == ["Step 5", "Route on the verdict"]

    @pytest.mark.parametrize("heading, slug", [
        ("### 5a. Live-Submit Path: Compute Fingerprint and Dedup", "live-submit-path-compute-fingerprint-and-dedup"),
        ("### 5a-ii. If no matching open issue exists", "if-no-matching-open-issue-exists"),
        ("### 4-headless. Unattended routing (no human at the gate)", "unattended-routing-no-human-at-the-gate"),
        ("## 0.5. Enabled gate", "enabled-gate"),
        ("# Step 4: Forge Status Report", "step-4-forge-status-report"),
        ("## Step 2.5 is not numbering", "step-2-5-is-not-numbering"),
        ("## 3.5 GHz is not numbering", "3-5-ghz-is-not-numbering"),
        ("## Closing hashes ##", "closing-hashes"),
        ("# `{emitEnvelopeHelper}` and `--flag`", "emitenvelopehelper-and-flag"),
        # An accented letter gives its base letter, and NFKD (not NFD) turns a superscript or a ligature into its
        # plain characters.
        ("Résumé du run", "resume-du-run"),
        ("## 2. État Ünïcode", "etat-unicode"),
        ("Phase ² ﬁnal", "phase-2-final"),
        # A letter NFKD cannot split stays, so it is one of the other characters.
        ("Straße", "stra-e"),
        # Folded before the numbering is read: a full-width `１.` is the numbering `1.`.
        ("１. Run the gate", "run-the-gate"),
    ])
    def test_the_slug_rule(self, heading, slug):
        assert _mod().section_slug(heading) == slug

    @pytest.mark.parametrize("name, key", [
        ("floor_check", "floor-check"),
        ("--orphan-action", "orphan-action"),
        ("composeStories", "compose-stories"),
        ("const holding function", "const-holding-function"),
        ("_declared_names", "declared-names"),
        ("cognee.agents.get", "cognee-agents-get"),
        ("a_very_long_helper_name", "very-long-helper-name"),
        ("reader's own code", "readers-own-code"),
        ("readers own code", "readers-own-code"),
        # A script by its file name: the path, the extension and a line suffix go.
        ("gate_eval.py", "gate-eval"),
        ("scripts/gate_eval.py:42", "gate-eval"),
        ("src\\shared\\scripts\\skf-health-check-seen.py:42-50", "skf-health-check-seen"),
        ("validate-inventory.py", "validate-inventory"),
        # A name copied from Markdown or a log: its backticks or quotes, and a `:line:column` suffix, go too.
        ("`gate_eval.py`", "gate-eval"),
        ("'gate_eval.py'", "gate-eval"),
        ('"scripts/gate_eval.py:42"', "gate-eval"),
        ("gate_eval.py:42:7", "gate-eval"),
        ("`scripts/gate_eval.py:42:7`", "gate-eval"),
        ("`floor_check`", "floor-check"),
        # A wrapper that closes before the location, and wrappers and whitespace in layers.
        ("`gate_eval.py`:42", "gate-eval"),
        ('"scripts/gate_eval.py":42:7', "gate-eval"),
        ("` 'gate_eval.py' `", "gate-eval"),
        ("**`gate_eval.py`**", "gate-eval"),
        # Curly quotes, brackets, emphasis and the punctuation of a sentence: each edge character trails some name.
        ("“gate_eval.py”", "gate-eval"),
        ("‘gate_eval.py’", "gate-eval"),
        ("(gate_eval.py)", "gate-eval"),
        ("[gate_eval.py]", "gate-eval"),
        ("{gate_eval.py}", "gate-eval"),
        ("<gate_eval.py>", "gate-eval"),
        ("*gate_eval.py*", "gate-eval"),
        ("gate_eval.py.", "gate-eval"),
        ("gate_eval.py,", "gate-eval"),
        ("gate_eval.py;", "gate-eval"),
        ("gate_eval.py?!", "gate-eval"),
        ("composeStories()", "compose-stories"),
        # An opening bracket or quote is an edge at the end of a name too.
        ("gate_eval.py ([{<‘“", "gate-eval"),
        # A compiler's or an editor's location, and a GitHub anchor.
        ("gate_eval.py:42:7:", "gate-eval"),
        ("gate_eval.py:42:7-12", "gate-eval"),
        ("gate_eval.py:42-", "gate-eval"),
        ("gate_eval.py:", "gate-eval"),
        ("gate_eval.py#L42", "gate-eval"),
        ("gate_eval.py#L42-L50", "gate-eval"),
        ("gate_eval.py#L42-50", "gate-eval"),
        ("gate_eval.py#L42C7", "gate-eval"),
        ("gate_eval.py#L42-L50C3", "gate-eval"),
        ("gate_eval.py#L42C7-L50C3", "gate-eval"),
        ("gate.md?plain=1#L42", "gate"),
        # The longest anchors: a search that started any later would miss their `?plain=1`.
        ("gate.md?plain=1#L42-L50", "gate"),
        ("gate.md?plain=1#L42C7-L50C3", "gate"),
        # A location inside a wrapper, then more: the location and the edges go until the name stops changing.
        ("`gate_eval.py:42`:", "gate-eval"),
        ("(gate_eval.py:42):", "gate-eval"),
        ("gate_eval.py:1:2:3:4", "gate-eval"),
        # Up to two more numbers follow the first, and only a `:` starts a location: a fourth joined by `-` makes none.
        ("gate_eval.py:42-50-60", "gate-eval"),
        ("gate_eval.py:42-50-60-70", "py42-50-60-70"),
        # An accented letter gives its base letter, and NFKD (not NFD) a ligature its plain letters.
        ("ÉtatMachine", "etat-machine"),
        # A kept accent mark would block the case split: the mark must go.
        ("caféMachine", "cafe-machine"),
        ("Ünïcode", "unicode"),
        ("ﬁleLoader", "file-loader"),
        # A letter NFKD cannot split stays, and is dropped as any character that is not an ASCII letter or digit.
        ("Øresund", "resund"),
        ("Straße", "strae"),
        # Only a lower-case letter followed by an upper-case one splits, so an acronym stays one word, and a letter
        # and a digit stay together.
        ("getHTTPResponse", "get-httpresponse"),
        ("HTTP2Client", "http2client"),
    ])
    def test_a_name_gives_its_defect_key(self, name, key):
        assert _mod().defect_key(name) == key
        code, out, err = _cli(*_stdin_args(), stdin=_names(name=name))
        assert code == 0, err
        assert json.loads(out)["defect_key"] == key

    # A name in an alphabet other than the Latin one folds to no ASCII letter, so it yields no word.
    @pytest.mark.parametrize("name", ["--__", "...", "'", "scripts/", "x/:42", "`", '""', "` `", "**", "(“”)",
                                      "#L42", ":42:7", "Проверка"])
    def test_a_name_that_yields_no_word_exits_2(self, name):
        code, out, err = _cli(*_stdin_args(), stdin=_names(name=name))
        assert code == 2 and out == ""
        assert "defect_name" in json.loads(err)["message"]

    def test_the_longest_location_holds_the_most_non_digits_the_search_reads(self):
        """The location search starts no further back than _NAME_LOCATION_NON_DIGITS characters that are not digits,
        so no location may hold more: the longest form holds exactly that many."""
        longest = "?plain=1#L42C7-L50C3"
        assert _mod()._NAME_LOCATION_RE.fullmatch(longest)
        assert sum(ch not in "0123456789" for ch in longest) == _mod()._NAME_LOCATION_NON_DIGITS

    @pytest.mark.parametrize("named", [
        lambda n: ("x" + ":1" * (n // 2), "x"),  # one location after another, each dropped in its own round
        lambda n: ("x" + ":1`" * (n // 3 + 1), "x"),  # a location, then an edge, then a location, and so on
        lambda n: ("x" + ":`" * (n // 2), "x"),
        lambda n: ("x" + (":" + "1" * 19) * (n // 20), "x"),  # long numbers, each searched again by the rounds after it
        lambda n: ("x:" + "1" * n + "y", "x" + "1" * n + "y"),  # no location, however long its number
        lambda n: ("a" + " " * n + "b", "a-b"),  # a run of edges that does not end the name
        lambda n: ("(" * (n // 2) + "x" + ")" * (n // 2), "x"),
    ], ids=["locations", "locations-and-edges", "lone-colons-and-edges", "long-numbers", "long-number", "spaces",
            "brackets"])
    def test_a_long_name_gives_its_key_in_linear_time(self, cpu_growth, named):
        """A 100,000-character name: a search for each location from the start, or a backtracking edge pattern,
        would take minutes. The growth is measured on shorter names, so either one fails here within seconds."""
        assert cpu_growth(_mod().defect_key, named(1_000)[0], named(8_000)[0]) < 24
        name, key = named(100_000)
        assert len(name) >= 100_000
        assert _mod().defect_key(name) == key

    @pytest.mark.parametrize("raw", [b"", b"not json", b"[1]", b'{"section": "x", "defect_name": "y"}',
                                     b'{"section_heading": "x", "defect_name": "y", "short_description": 1}',
                                     b'{"section_heading": 1, "defect_name": "x"}',
                                     b'{"section_heading": " ", "defect_name": "x"}', b"\xff\xfe"],
                             ids=["empty", "junk", "list", "unknown-key", "description", "not-a-string", "blank",
                                  "not-utf8"])
    def test_stdin_that_is_not_the_names_object_exits_2(self, raw):
        code, out, err = _cli(*_stdin_args(), stdin=raw)
        assert code == 2 and out == ""
        assert "--stdin" in json.loads(err)["message"]

    @pytest.mark.parametrize("names, flags", [
        ({"section_heading": HEADING, "defect_name": "x"}, ["--section", SAMPLE["section"]]),
        ({"section_heading": HEADING, "defect_name": "x"}, ["--defect-key", "x"]),
        ({"section_heading": HEADING}, []),
        ({"defect_name": "x"}, []),
        ({}, []),
    ], ids=["section-twice", "key-twice", "no-key", "no-section", "neither"])
    def test_each_pair_takes_exactly_one_form(self, names, flags):
        code, out, err = _cli(*_stdin_args(), *flags, stdin=json.dumps(names).encode("utf-8"))
        assert code == 2 and out == ""
        message = json.loads(err)["message"]
        assert "--section" in message or "--defect-key" in message

    def test_the_heading_and_the_name_go_with_their_flag(self):
        """--stdin may carry one of the pair while the other is a flag."""
        code, out, err = _cli(*_stdin_args(), "--defect-key", "shared-text",
                              stdin=json.dumps({"section_heading": HEADING}).encode("utf-8"))
        assert code == 0, err
        assert json.loads(out) == _sample_out(FP_B, "shared-text")

    def test_without_stdin_both_flags_are_required(self):
        args = _fingerprint_args()
        for drop in ("--section", "--defect-key"):
            i = args.index(drop)
            code, out, err = _cli(*args[:i], *args[i + 2:])
            assert code == 2 and out == ""
            assert drop in json.loads(err)["message"]

    def test_a_non_ascii_heading_is_read_as_utf8(self, tmp_path):
        module = tmp_path / "skills"
        (module / "bmod-skf" / "scripts").mkdir(parents=True)
        copied = module / "bmod-skf" / "scripts" / HELPER.name
        copied.write_bytes(HELPER.read_bytes())
        (module / "skf-init-forge" / "references").mkdir(parents=True)
        (module / "skf-init-forge" / "references" / "report.md").write_text("# Café \u2192 Résumé\n", encoding="utf-8")
        env = {**os.environ, "PYTHONIOENCODING": "ascii", "LC_ALL": "C"}
        code, out, err = _cli(*_stdin_args("report.md", workflow="skf-init-forge"), helper=copied, env=env,
                              stdin=_names("Café \u2192 Résumé"))
        assert code == 0, err
        assert json.loads(out)["section_slug"] == "cafe-resume"


@pytest.mark.parametrize("step_file", sorted(SRC.glob("skf-*/references/*.md")),
                         ids=lambda path: path.relative_to(SRC).as_posix())
def test_every_heading_of_every_step_file_gives_a_slug(step_file):
    """A heading always names its section, and two sections of one file never share a slug but in the files named."""
    headings = _mod()._stage_headings(step_file)
    assert headings, "no heading at all"
    slugs = [_mod().section_slug(heading) for heading in headings]
    assert all(slugs), [heading for heading, slug in zip(headings, slugs) if not slug]
    shared = {slug for slug in slugs if slugs.count(slug) > 1}
    assert shared == KNOWN_DUPLICATE_SLUGS.get(step_file.relative_to(SRC).as_posix(), set())


# --------------------------------------------------------------------------
# lookup: the branches, with the gh call replaced
# --------------------------------------------------------------------------


class TestLookupBranches:
    @pytest.mark.parametrize("content", [None, b"", b"   \n", b"[]", b"{bad", b'"text"',
                                         b"\xff\xfe{}", '{"fp-a54e7a6": {"action": "created\xff"}}'.encode("latin-1"),
                                         pytest.param(DEEP, id="nested-past-the-parsers-depth")])
    def test_no_usable_cache_is_unseen(self, tmp_path, no_gh, content):
        cache = tmp_path / "seen.json"
        if content is not None:
            cache.write_bytes(content)
        assert _mod().lookup(FP_A, LEGACY, cache) == UNSEEN
        assert no_gh == []

    def test_a_folder_in_place_of_the_cache_is_an_empty_cache(self, tmp_path, no_gh):
        cache = tmp_path / "seen.json"
        cache.mkdir()
        assert _mod().lookup(FP_A, LEGACY, cache)["verdict"] == "unseen"

    def test_neither_key_present_is_unseen(self, tmp_path, no_gh):
        cache = _write_cache(tmp_path / "seen.json", {OTHER_FP: _live()})
        assert _mod().lookup(FP_A, LEGACY, cache) == UNSEEN

    def test_a_resolved_record_is_a_regression_without_gh(self, tmp_path, no_gh):
        record = {"action": "resolved", "issue_url": URL, "date": "2026-10-02"}
        cache = _write_cache(tmp_path / "seen.json", {FP_A: record})
        assert _mod().lookup(FP_A, LEGACY, cache) == _found("regression", record, "fp",
                                                             f"Regression of {URL} (resolved 2026-10-02).")

    @pytest.mark.parametrize("action", ["created", "reacted", "commented"])
    @pytest.mark.parametrize("answer, verdict, how", [
        ({"state": "CLOSED", "stateReason": "COMPLETED"}, "regression", "closed as completed"),
        ({"state": "MERGED", "stateReason": ""}, "regression", "merged"),
        ({"state": "MERGED"}, "regression", "merged"),
        ({"state": "OPEN", "stateReason": ""}, "handled", None),
        ({"state": "OPEN", "stateReason": "REOPENED"}, "handled", None),
        ({"state": "CLOSED", "stateReason": "NOT_PLANNED"}, "handled", None),
        ({"state": "CLOSED", "stateReason": "DUPLICATE"}, "handled", None),
        ({"state": "CLOSED", "stateReason": None}, "handled", None),
        (None, "handled", None),  # any failure: no gh, the time limit, a non-zero exit, junk
    ])
    def test_a_live_record_asks_the_issue(self, tmp_path, gh_answer, action, answer, verdict, how):
        record = _live(action)
        cache = _write_cache(tmp_path / "seen.json", {FP_A: record})
        gh_answer["answer"] = answer
        # The record dates the report, not the fix: the line says so.
        opening = how and f"Regression of {URL}, {how} since its report on 2026-10-01."
        assert _mod().lookup(FP_A, LEGACY, cache) == _found(verdict, record, "fp", opening)
        assert gh_answer["calls"] == [URL]

    @pytest.mark.parametrize("url", ["", None])
    @pytest.mark.parametrize("action", ["created", "reacted", "commented"])
    def test_a_live_record_without_a_url_is_handled_without_gh(self, tmp_path, no_gh, action, url):
        record = _live(action, url)
        cache = _write_cache(tmp_path / "seen.json", {FP_A: record})
        assert _mod().lookup(FP_A, LEGACY, cache) == _found("handled", record, "fp")

    @pytest.mark.parametrize("url", ["--web", "http://github.com/o/r/issues/1", "https://github.com/o/r/issues/1 --web",
                                     "  ", 12])
    def test_a_url_gh_may_not_take_counts_as_a_failure(self, tmp_path, no_gh, url):
        """A value starting with `-` would reach gh as a flag."""
        cache = _write_cache(tmp_path / "seen.json", {FP_A: _live("created", url)})
        assert _mod().lookup(FP_A, LEGACY, cache)["verdict"] == "handled"

    @pytest.mark.parametrize("record", [{"issue_url": URL, "date": DAY}, {"action": "queued", "issue_url": URL},
                                        {"action": "Created", "issue_url": URL}, None, "created", ["created"], 7])
    def test_an_odd_record_is_unrecognized(self, tmp_path, no_gh, record):
        cache = _write_cache(tmp_path / "seen.json", {FP_A: record})
        assert _mod().lookup(FP_A, LEGACY, cache) == _found("unrecognized", record, "fp")

    @pytest.mark.parametrize("answer", [{"state": "OPEN"}, None])
    def test_a_legacy_record_that_would_suppress_is_unseen(self, tmp_path, gh_answer, answer):
        record = _live("reacted")
        cache = _write_cache(tmp_path / "seen.json", {LEGACY: record})
        gh_answer["answer"] = answer
        assert _mod().lookup(FP_A, LEGACY, cache) == _found("unseen", record, "legacy_fp")

    def test_a_legacy_record_without_a_url_is_unseen(self, tmp_path, no_gh):
        record = _live("created", "")
        cache = _write_cache(tmp_path / "seen.json", {LEGACY: record})
        assert _mod().lookup(FP_A, LEGACY, cache)["verdict"] == "unseen"

    def test_a_legacy_resolved_record_is_a_possible_regression(self, tmp_path, no_gh):
        record = {"action": "resolved", "issue_url": URL, "date": "2026-10-02"}
        cache = _write_cache(tmp_path / "seen.json", {LEGACY: record})
        assert _mod().lookup(FP_A, LEGACY, cache) == _found(
            "possible-regression", record, "legacy_fp",
            f"Possibly a regression of {URL} (resolved 2026-10-02): that report's fingerprint has no defect key, so "
            "it may be another defect in this section.")

    def test_a_legacy_record_whose_issue_was_completed_is_a_possible_regression(self, tmp_path, gh_answer):
        cache = _write_cache(tmp_path / "seen.json", {LEGACY: _live("commented")})
        gh_answer["answer"] = {"state": "CLOSED", "stateReason": "COMPLETED"}
        found = _mod().lookup(FP_A, LEGACY, cache)
        assert found["verdict"] == "possible-regression"
        assert found["opening_line"] == (f"Possibly a regression of {URL}, closed as completed since its report on "
                                         "2026-10-01: that report's fingerprint has no defect key, so it may be "
                                         "another defect in this section.")

    def test_a_legacy_odd_record_stays_unrecognized(self, tmp_path, no_gh):
        cache = _write_cache(tmp_path / "seen.json", {LEGACY: {"action": "queued"}})
        assert _mod().lookup(FP_A, LEGACY, cache) == _found("unrecognized", {"action": "queued"}, "legacy_fp")

    def test_the_fp_record_wins_over_the_legacy_one(self, tmp_path, gh_answer):
        fp_record = _live("created")
        legacy = {"action": "resolved", "issue_url": "https://github.com/o/r/issues/2", "date": "2026-10-02"}
        cache = _write_cache(tmp_path / "seen.json", {LEGACY: legacy, FP_A: fp_record})
        gh_answer["answer"] = {"state": "OPEN"}
        assert _mod().lookup(FP_A, LEGACY, cache) == _found("handled", fp_record, "fp")
        assert gh_answer["calls"] == [URL]

    def test_an_fp_key_holding_null_is_a_record(self, tmp_path, no_gh):
        """The key is present, so the legacy record is never consulted."""
        cache = _write_cache(tmp_path / "seen.json", {FP_A: None, LEGACY: {"action": "resolved"}})
        assert _mod().lookup(FP_A, LEGACY, cache) == _found("unrecognized", None, "fp")

    @pytest.mark.parametrize("flag, value", [("--fp", "fp-A54E7A6"), ("--fp", "a54e7a6"), ("--legacy-fp", "fp-eb2d6f"),
                                             ("--legacy-fp", "fp-eb2d6f2x"), ("--fp", FP_A + "\n"),
                                             ("--legacy-fp", LEGACY + "\n")])
    def test_a_bad_fingerprint_exits_2(self, tmp_path, flag, value):
        args = {"--fp": FP_A, "--legacy-fp": LEGACY, flag: value}
        code, out, err = _cli("lookup", "--fp", args["--fp"], "--legacy-fp", args["--legacy-fp"],
                              "--cache", str(tmp_path / "seen.json"))
        assert code == 2 and out == ""
        assert flag in json.loads(err)["message"]


# --------------------------------------------------------------------------
# lookup: the opening line and --repo
# --------------------------------------------------------------------------

# bmad-module-ultracode-goal's opening_line text, which both health checks share: pinned here as that repository
# pins it.
LOCAL_REGRESSION = "Regression of a previously resolved local finding (resolved 2026-07-19)."
LOCAL_POSSIBLE = "Possibly a regression of a previously resolved local finding in this section (resolved 2026-07-19)."
OWN_URL = f"https://github.com/{HEALTH_CHECK_REPO}/issues/7"
OTHER_URL = "https://github.com/other/repo/issues/3"


class TestOpeningLine:
    @pytest.mark.parametrize("under, url, line", [
        (FP_A, URL, f"Regression of {URL} (resolved 2026-07-19)."),
        (FP_A, "", LOCAL_REGRESSION),
        (LEGACY, URL, f"Possibly a regression of {URL} (resolved 2026-07-19): that report's fingerprint has no "
                      "defect key, so it may be another defect in this section."),
        (LEGACY, "", LOCAL_POSSIBLE),
    ], ids=["fp-url", "fp-local", "legacy-url", "legacy-local"])
    def test_a_resolved_record_gives_one_of_the_four_lines(self, tmp_path, no_gh, under, url, line):
        cache = _write_cache(tmp_path / "seen.json", {under: {"action": "resolved", "issue_url": url,
                                                              "date": "2026-07-19"}})
        found = _mod().lookup(FP_A, LEGACY, cache)
        assert found["verdict"] == ("regression" if under == FP_A else "possible-regression")
        assert found["opening_line"] == line

    @pytest.mark.parametrize("record", [
        {"action": "resolved", "date": "2026-07-19"},
        {"action": "resolved", "issue_url": "http://example.invalid/1", "date": "2026-07-19"},
        {"action": "resolved", "issue_url": "https://x/1\n## Fingerprint", "date": "2026-07-19"},
        {"action": "resolved", "issue_url": 7, "date": "2026-07-19"},
    ], ids=["no-url", "not-https", "whitespace", "not-a-string"])
    def test_a_url_a_body_should_not_carry_reads_as_a_local_finding(self, tmp_path, no_gh, record):
        """The line goes into a public issue body verbatim, so only a plain https:// URL is written into it."""
        cache = _write_cache(tmp_path / "seen.json", {FP_A: record})
        assert _mod().lookup(FP_A, LEGACY, cache)["opening_line"] == LOCAL_REGRESSION

    @pytest.mark.parametrize("day", [None, "", "yesterday", "2026-07-19\n## Severity", 20260719])
    def test_a_date_that_is_not_yyyy_mm_dd_is_unrecorded(self, tmp_path, no_gh, day):
        record = {"action": "resolved", "issue_url": ""}
        if day is not None:
            record["date"] = day
        cache = _write_cache(tmp_path / "seen.json", {FP_A: record})
        assert _mod().lookup(FP_A, LEGACY, cache)["opening_line"] == (
            "Regression of a previously resolved local finding (resolved on an unrecorded date).")

    @pytest.mark.parametrize("data", [{}, {FP_A: _live("created", "")}, {FP_A: {"action": "queued"}},
                                      {LEGACY: _live("created", "")}],
                             ids=["unseen", "handled", "unrecognized", "legacy-unseen"])
    def test_every_other_verdict_has_no_line(self, tmp_path, no_gh, data):
        assert _mod().lookup(FP_A, LEGACY, _write_cache(tmp_path / "seen.json", data))["opening_line"] is None


class TestRepo:
    """The cache serves every project on the machine, and a project may file to another repository."""

    @pytest.mark.parametrize("under", [FP_A, LEGACY])
    @pytest.mark.parametrize("record", [_live("created", OTHER_URL), _live("commented", OTHER_URL),
                                        {"action": "resolved", "issue_url": OTHER_URL, "date": "2026-07-19"}],
                             ids=["created", "commented", "resolved"])
    def test_a_record_of_another_repositorys_issue_counts_as_none(self, tmp_path, no_gh, under, record):
        """Neither suppressed by another tracker's record nor linked to its issue, and gh is never asked about it."""
        cache = _write_cache(tmp_path / "seen.json", {under: record})
        assert _mod().lookup(FP_A, LEGACY, cache, HEALTH_CHECK_REPO) == UNSEEN
        assert no_gh == []

    @pytest.mark.parametrize("repo", [HEALTH_CHECK_REPO, HEALTH_CHECK_REPO.upper()], ids=["same-case", "other-case"])
    @pytest.mark.parametrize("answer, verdict", [({"state": "OPEN"}, "handled"),
                                                 ({"state": "CLOSED", "stateReason": "COMPLETED"}, "regression")])
    def test_a_record_of_the_repositorys_own_issue_decides_as_before(self, tmp_path, gh_answer, repo, answer,
                                                                    verdict):
        cache = _write_cache(tmp_path / "seen.json", {FP_A: _live("created", OWN_URL)})
        gh_answer["answer"] = answer
        assert _mod().lookup(FP_A, LEGACY, cache, repo)["verdict"] == verdict
        assert gh_answer["calls"] == [OWN_URL]

    @pytest.mark.parametrize("record, verdict", [
        (_live("created", ""), "handled"), (_live("reacted", None), "handled"),
        ({"action": "resolved", "issue_url": "", "date": "2026-07-19"}, "regression"),
        ({"action": "queued", "issue_url": ""}, "unrecognized"), ("created", "unrecognized"),
    ], ids=["created-empty-url", "reacted-no-url", "resolved-empty-url", "old-queued", "not-an-object"])
    def test_a_record_that_names_no_repository_decides_as_without_repo(self, tmp_path, no_gh, record, verdict):
        cache = _write_cache(tmp_path / "seen.json", {FP_A: record})
        assert _mod().lookup(FP_A, LEGACY, cache, HEALTH_CHECK_REPO) == _mod().lookup(FP_A, LEGACY, cache)
        assert _mod().lookup(FP_A, LEGACY, cache, HEALTH_CHECK_REPO)["verdict"] == verdict

    def test_without_repo_another_repositorys_record_still_decides(self, tmp_path, gh_answer):
        cache = _write_cache(tmp_path / "seen.json", {FP_A: _live("created", OTHER_URL)})
        gh_answer["answer"] = {"state": "OPEN"}
        assert _mod().lookup(FP_A, LEGACY, cache)["verdict"] == "handled"

    def test_another_repositorys_record_under_fp_leaves_the_legacy_one_to_decide(self, tmp_path, no_gh):
        own = {"action": "resolved", "issue_url": OWN_URL, "date": "2026-07-19"}
        cache = _write_cache(tmp_path / "seen.json", {FP_A: _live("created", OTHER_URL), LEGACY: own})
        found = _mod().lookup(FP_A, LEGACY, cache, HEALTH_CHECK_REPO)
        assert (found["verdict"], found["record"], found["matched_on"]) == ("possible-regression", own, "legacy_fp")

    @pytest.mark.parametrize("repo, url, counts", [
        ("me/repo", "https://github.com/me/repo-two/issues/1", False),
        ("me/repo", "https://github.com/me/repo/pull/4", True),
        ("me/repo", "http://github.com/me/repo/issues/1", False),
        ("me/repo", "https://github.com/me/repo", False),
        ("ghe.example.com/team/repo", "https://ghe.example.com/team/repo/issues/1", True),
        ("ghe.example.com/team/repo", "https://github.com/team/repo/issues/1", False),
        # The host gh files on, the one its issue URLs carry: `--repo` reads a *.github.com, *.github.localhost or
        # api.TENANT.ghe.com host as github.com, github.localhost or TENANT.ghe.com (#1237), and drops one leading
        # lower-case `www.`, keeping an upper-case one, lower-cased (#1242).
        ("GitHub.com/O/R", "https://github.com/o/r/issues/1", True),
        ("API.GitHub.com/o/r", "https://github.com/o/r/issues/1", True),
        ("api.octo.ghe.com/team/repo", "https://octo.ghe.com/team/repo/issues/1", True),
        ("API.GitHub.localhost/team/repo", "https://github.localhost/team/repo/issues/1", True),
        ("www.github.com/o/r", "https://github.com/o/r/issues/1", True),
        ("www.ghe.example.com/o/r", "https://ghe.example.com/o/r/issues/1", True),
        ("www.ghe.example.com/o/r", "https://www.ghe.example.com/o/r/issues/1", False),
        ("www.WWW.ghe.example.com/o/r", "https://www.ghe.example.com/o/r/issues/1", True),
        ("www.www.ghe.example.com/o/r", "https://www.ghe.example.com/o/r/issues/1", True),
        ("www.www.ghe.example.com/o/r", "https://ghe.example.com/o/r/issues/1", False),
        ("WWW.ghe.example.com/o/r", "https://www.ghe.example.com/o/r/issues/1", True),
        ("WWW.ghe.example.com/o/r", "https://ghe.example.com/o/r/issues/1", False),
        ("www.API.Octo.ghe.com/o/r", "https://octo.ghe.com/o/r/issues/1", True),
        ("www./o/r", "https://github.com/o/r/issues/1", True),
    ], ids=["longer-name", "pull-request", "http", "repository-page", "host-form", "host-form-on-github",
            "github-com-named", "api-github-com", "ghe-com-api-host", "github-localhost",
            "www-github-com", "www-trimmed", "www-trimmed-not-kept", "www-trimmed-once", "www-www-trimmed-once",
            "www-www-not-trimmed-twice", "upper-case-www-kept", "upper-case-www-not-trimmed",
            "www-then-ghe-com-api-host", "www-alone-names-no-host"])
    def test_a_record_counts_only_under_the_repositorys_own_url(self, tmp_path, no_gh, repo, url, counts):
        cache = _write_cache(tmp_path / "seen.json", {FP_A: {"action": "resolved", "issue_url": url,
                                                             "date": "2026-07-19"}})
        assert _mod().lookup(FP_A, LEGACY, cache, repo)["verdict"] == ("regression" if counts else "unseen")

    @pytest.mark.parametrize("repo", ["", "o", "o/r/x/y", "o/r x", "-o/r", "https://github.com/o/r", "o/r\n"])
    def test_a_repo_that_is_not_owner_slash_repo_exits_2(self, tmp_path, repo):
        code, out, err = _cli("lookup", "--fp", FP_A, "--legacy-fp", LEGACY, "--cache", str(tmp_path / "c.json"),
                              f"--repo={repo}")
        assert code == 2 and out == ""
        assert "--repo" in json.loads(err)["message"]

    def test_the_cli_takes_repo(self, tmp_path, fake_gh):
        cache = _write_cache(tmp_path / "seen.json", {FP_A: _live("created", OTHER_URL)})
        code, out, err = _cli("lookup", "--fp", FP_A, "--legacy-fp", LEGACY, "--cache", str(cache),
                              "--repo", HEALTH_CHECK_REPO)
        assert code == 0, err
        assert json.loads(out) == UNSEEN
        assert _logged(fake_gh) == []

    def test_the_cli_counts_a_record_under_the_host_a_www_value_files_on(self, tmp_path, fake_gh, monkeypatch):
        """`gh issue create --repo www.ghe.example.com/o/r` files on ghe.example.com and records that host's URL
        (#1242): the step's lookup must count that record as the repository's and ask gh about it."""
        filed = "https://ghe.example.com/o/r/issues/5"
        cache = _write_cache(tmp_path / "seen.json", {FP_A: _live("created", filed)})
        monkeypatch.setenv("FAKE_GH_MODE", json.dumps({"state": "CLOSED", "stateReason": "COMPLETED"}))
        code, out, err = _cli("lookup", "--fp", FP_A, "--legacy-fp", LEGACY, "--cache", str(cache),
                              "--repo", "www.ghe.example.com/o/r")
        assert code == 0, err
        assert json.loads(out)["verdict"] == "regression"
        assert _logged(fake_gh) == [["issue", "view", filed, "--json", "state,stateReason"]]


# --------------------------------------------------------------------------
# lookup end to end: the real gh call against a fake gh first on PATH
# --------------------------------------------------------------------------

FAKE_GH = """#!{python}
import json, os, sys, time
with open(os.environ["FAKE_GH_LOG"], "a", encoding="utf-8") as log:
    log.write(json.dumps(sys.argv[1:]) + "\\n")
mode = os.environ.get("FAKE_GH_MODE", "")
if mode == "hang":
    time.sleep(30)
    sys.exit(0)
if mode == "fail":
    print("GraphQL: Could not resolve to an issue or pull request", file=sys.stderr)
    sys.exit(1)
if mode == "junk":
    print("not json")
    sys.exit(0)
print(mode)
"""


@pytest.fixture
def fake_gh(tmp_path, monkeypatch):
    if os.name == "nt":
        pytest.skip("the fake gh is a POSIX script")
    folder = tmp_path / "bin"
    folder.mkdir()
    script = folder / "gh"
    script.write_bytes(FAKE_GH.format(python=sys.executable).encode("utf-8"))
    script.chmod(0o755)
    log = tmp_path / "gh.log"
    monkeypatch.setenv("PATH", f"{folder}{os.pathsep}{os.environ.get('PATH', '')}")
    monkeypatch.setenv("FAKE_GH_LOG", str(log))
    monkeypatch.setenv("FAKE_GH_MODE", "")
    return log


def _logged(log: Path) -> list:
    if not log.exists():
        return []
    return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]


def _must_not_run(argv, timeout):
    """A replacement for skf-source-tree.py's _run that fails the test when anything is started."""
    raise AssertionError(f"nothing may be started here, got {argv!r}")


class TestGhEndToEnd:
    def test_the_call_gh_gets(self, fake_gh, monkeypatch):
        monkeypatch.setenv("FAKE_GH_MODE", json.dumps({"state": "CLOSED", "stateReason": "COMPLETED"}))
        assert _mod().gh_issue_state(URL) == {"state": "CLOSED", "stateReason": "COMPLETED"}
        assert _logged(fake_gh) == [["issue", "view", URL, "--json", "state,stateReason"]]

    @pytest.mark.parametrize("mode", ["fail", "junk", "[]", '{"stateReason": "COMPLETED"}'])
    def test_a_failed_answer_is_none(self, fake_gh, monkeypatch, mode):
        monkeypatch.setenv("FAKE_GH_MODE", mode)
        assert _mod().gh_issue_state(URL) is None

    def test_a_hanging_gh_is_stopped_at_the_limit(self, fake_gh, monkeypatch):
        monkeypatch.setenv("FAKE_GH_MODE", "hang")
        start = time.monotonic()
        assert _mod().gh_issue_state(URL, 1.0) is None
        assert time.monotonic() - start < 20

    def test_the_limit_is_ten_seconds(self):
        assert _mod().GH_TIMEOUT_SEC == 10.0

    def test_lookup_hands_gh_the_ten_second_limit(self, tmp_path, fake_gh, monkeypatch, limit_from):
        """The limit lookup passes reaches skf-source-tree.py's _run, which stops a hanging gh there. The wrapper runs
        the real _run with a cap of 1 second from gh's own log line on, so the test does not wait the 10."""
        limit_from(fake_gh)
        monkeypatch.setenv("FAKE_GH_MODE", "hang")
        tree = _mod()._load(_mod().SOURCE_TREE_HELPER)
        real_run = tree._run
        limits = []

        def capped(argv, timeout):
            limits.append(timeout)
            return real_run(argv, 1.0)

        monkeypatch.setattr(tree, "_run", capped)
        cache = _write_cache(tmp_path / "seen.json", {FP_A: _live("created")})
        start = time.monotonic()
        assert _mod().lookup(FP_A, LEGACY, cache) == _found("handled", _live("created"), "fp")
        assert time.monotonic() - start < 20
        assert limits == [10.0]
        assert len(_logged(fake_gh)) == 1

    def test_no_gh_is_none(self, monkeypatch):
        tree = _mod()._load(_mod().SOURCE_TREE_HELPER)
        monkeypatch.setattr(tree, "_resolve_outside_cwd", lambda _name: None)
        monkeypatch.setattr(tree, "_run", _must_not_run)
        assert _mod().gh_issue_state(URL) is None

    def test_a_gh_planted_in_the_current_folder_is_not_run(self, monkeypatch):
        """shutil.which on Windows searches the current folder ahead of PATH: a gh.CMD that the repository a
        workflow runs in plants there reads as no gh, and nothing is started."""
        tree = _mod()._load(_mod().SOURCE_TREE_HELPER)
        monkeypatch.setattr(tree.shutil, "which", lambda _name, *_a, **_k: os.path.join(os.getcwd(), "gh.CMD"))
        monkeypatch.setattr(tree, "_run", _must_not_run)
        assert _mod().gh_issue_state(URL) is None

    @pytest.mark.parametrize("mode, verdict, how", [
        (json.dumps({"state": "CLOSED", "stateReason": "COMPLETED"}), "regression", "closed as completed"),
        (json.dumps({"state": "MERGED", "stateReason": ""}), "regression", "merged"),
        (json.dumps({"state": "OPEN", "stateReason": ""}), "handled", None),
        (json.dumps({"state": "CLOSED", "stateReason": "NOT_PLANNED"}), "handled", None),
        ("fail", "handled", None),
        ("junk", "handled", None),
    ])
    def test_the_cli_lookup(self, tmp_path, fake_gh, monkeypatch, mode, verdict, how):
        monkeypatch.setenv("FAKE_GH_MODE", mode)
        cache = _write_cache(tmp_path / "seen.json", {FP_A: _live("created")})
        code, out, err = _cli("lookup", "--fp", FP_A, "--legacy-fp", LEGACY, "--cache", str(cache))
        assert code == 0, err
        opening = how and f"Regression of {URL}, {how} since its report on 2026-10-01."
        assert json.loads(out) == _found(verdict, _live("created"), "fp", opening)
        assert len(_logged(fake_gh)) == 1

    def test_the_cli_runs_no_gh_without_a_live_record(self, tmp_path, fake_gh):
        cache = _write_cache(tmp_path / "seen.json", {FP_A: {"action": "resolved"}, FP_B: _live("created", "")})
        for fp, verdict in ((FP_A, "regression"), (FP_B, "handled"), (OTHER_FP, "unseen")):
            code, out, err = _cli("lookup", "--fp", fp, "--legacy-fp", LEGACY, "--cache", str(cache))
            assert code == 0, err
            assert json.loads(out)["verdict"] == verdict
        assert _logged(fake_gh) == []


# --------------------------------------------------------------------------
# record
# --------------------------------------------------------------------------


def _record(cache: Path, *extra: str, fp: str = FP_A, action: str = "created", url: str = URL,
            day: str = DAY) -> tuple[int, str, str]:
    return _cli("record", "--fp", fp, "--action", action, "--issue-url", url, "--date", day, "--cache", str(cache),
                *extra)


class TestRecord:
    def test_a_first_record_creates_the_folder_and_the_file(self, tmp_path):
        cache = tmp_path / "home" / ".skf" / "health-check-seen.json"
        code, out, err = _record(cache)
        assert code == 0, err
        new = {"issue_url": URL, "action": "created", "date": DAY}
        assert json.loads(out) == {"written": True, "fp": FP_A, "record": new, "set_aside": None}
        assert json.loads(cache.read_text(encoding="utf-8")) == {FP_A: new}
        assert sorted(p.name for p in cache.parent.iterdir()) == ["health-check-seen.json"]

    def test_the_merge_sets_one_key_and_keeps_the_rest(self, tmp_path):
        others = {
            LEGACY: {"action": "created", "issue_url": "https://github.com/o/r/issues/9", "date": "2026-01-01"},
            OTHER_FP: {"action": "resolved", "issue_url": "", "date": "2026-02-02", "note": "kept"},
            "not-a-fingerprint": [1, 2, 3],
            FP_A: {"action": "created", "issue_url": "https://github.com/o/r/issues/3", "date": "2026-03-03"},
        }
        cache = _write_cache(tmp_path / "seen.json", others)
        code, out, err = _record(cache, action="reacted")
        assert code == 0, err
        after = json.loads(cache.read_text(encoding="utf-8"))
        assert after[FP_A] == {"issue_url": URL, "action": "reacted", "date": DAY}
        assert {k: v for k, v in after.items() if k != FP_A} == {k: v for k, v in others.items() if k != FP_A}
        assert list(after) == list(others), "the keys keep their order"
        assert sorted(p.name for p in tmp_path.iterdir()) == ["seen.json"], "no temp, lock or guard file is left"

    def test_record_never_writes_a_legacy_key(self, tmp_path):
        legacy = {"action": "resolved", "issue_url": URL, "date": "2026-01-01"}
        cache = _write_cache(tmp_path / "seen.json", {LEGACY: legacy})
        code, _, err = _record(cache)
        assert code == 0, err
        assert json.loads(cache.read_text(encoding="utf-8"))[LEGACY] == legacy

    @pytest.mark.parametrize("action, extra", [("reacted", ()), ("commented", ()), ("created", ())])
    def test_a_resolved_record_is_never_downgraded(self, tmp_path, action, extra):
        resolved = {"action": "resolved", "issue_url": URL, "date": "2026-10-02"}
        cache = _write_cache(tmp_path / "seen.json", {FP_A: resolved, OTHER_FP: _live()})
        before = cache.read_bytes()
        code, out, err = _record(cache, *extra, action=action, url="https://github.com/o/r/issues/5")
        assert code == 0, err
        assert json.loads(out) == {"written": False, "fp": FP_A, "record": resolved, "set_aside": None}
        assert cache.read_bytes() == before

    def test_the_regression_issue_replaces_a_resolved_record(self, tmp_path):
        resolved = {"action": "resolved", "issue_url": URL, "date": "2026-10-02"}
        cache = _write_cache(tmp_path / "seen.json", {FP_A: resolved, OTHER_FP: _live()})
        new_url = "https://github.com/o/r/issues/5"
        code, out, err = _record(cache, "--regression", url=new_url)
        assert code == 0, err
        new = {"issue_url": new_url, "action": "created", "date": DAY}
        assert json.loads(out) == {"written": True, "fp": FP_A, "record": new, "set_aside": None}
        assert json.loads(cache.read_text(encoding="utf-8")) == {FP_A: new, OTHER_FP: _live()}

    def test_regression_on_a_record_that_is_not_resolved_writes_as_usual(self, tmp_path):
        cache = _write_cache(tmp_path / "seen.json", {FP_A: _live("created")})
        code, out, err = _record(cache, "--regression")
        assert code == 0, err
        assert json.loads(out)["written"] is True

    @pytest.mark.parametrize("content", [b"{bad", b"[]", b'"text"', b"\xff\xfe{}",
                                         pytest.param(DEEP, id="nested-past-the-parsers-depth")])
    def test_a_corrupt_cache_is_set_aside(self, tmp_path, content):
        cache = tmp_path / "seen.json"
        cache.write_bytes(content)
        code, out, err = _record(cache)
        assert code == 0, err
        result = json.loads(out)
        aside = Path(result["set_aside"])
        assert aside.parent == tmp_path and aside.name.startswith("seen.json.corrupt-")
        assert len(aside.name) == len("seen.json.corrupt-20261112T101500Z")
        assert aside.read_bytes() == content
        assert json.loads(cache.read_text(encoding="utf-8")) == {FP_A: {"issue_url": URL, "action": "created",
                                                                       "date": DAY}}
        assert sorted(p.name for p in tmp_path.iterdir()) == sorted(["seen.json", aside.name])

    def test_a_second_set_aside_never_overwrites_the_first(self, tmp_path):
        cache = tmp_path / "seen.json"
        first = _mod()._set_aside(_bytes(cache, b"{one"))
        second = _mod()._set_aside(_bytes(cache, b"{two"))
        assert first != second
        assert first.read_bytes() == b"{one" and second.read_bytes() == b"{two"

    @pytest.mark.parametrize("content", [b"", b"  \n"])
    def test_an_empty_cache_is_not_set_aside(self, tmp_path, content):
        cache = tmp_path / "seen.json"
        cache.write_bytes(content)
        code, out, err = _record(cache)
        assert code == 0, err
        assert json.loads(out)["set_aside"] is None
        assert sorted(p.name for p in tmp_path.iterdir()) == ["seen.json"]

    def test_a_bom_cache_is_read(self, tmp_path):
        cache = tmp_path / "seen.json"
        cache.write_bytes(b"\xef\xbb\xbf" + json.dumps({OTHER_FP: _live()}).encode("utf-8"))
        code, out, err = _record(cache)
        assert code == 0, err
        assert json.loads(out)["set_aside"] is None
        assert set(json.loads(cache.read_text(encoding="utf-8"))) == {OTHER_FP, FP_A}

    @pytest.mark.parametrize("over, rule", [
        ({"fp": "fp-12345"}, "--fp"),
        ({"fp": FP_A + "\n"}, "--fp"),
        ({"url": "http://github.com/o/r/issues/1"}, "--issue-url"),
        ({"url": "--web"}, "--issue-url"),
        ({"url": "https://github.com/o/r/issues/1 x"}, "--issue-url"),
        ({"day": "2026-02-30"}, "--date"),
        ({"day": "20261112"}, "--date"),
        ({"day": "12/11/2026"}, "--date"),
        ({"day": DAY + "\n"}, "--date"),
        ({"action": "queued"}, "--action"),
        ({"action": "upvoted"}, "--action"),
        ({"action": "created", "url": ""}, "--issue-url"),
        ({"action": "resolved", "url": "http://github.com/o/r/pull/2"}, "--issue-url"),
        ({"action": "resolved", "url": "--web"}, "--issue-url"),
        ({"action": "resolved", "url": " "}, "--issue-url"),
        ({"action": "resolved", "day": "2026-13-01"}, "--date"),
    ])
    def test_a_value_that_breaks_its_rule_exits_2(self, tmp_path, over, rule):
        cache = tmp_path / "seen.json"
        code, out, err = _record(cache, **over)
        assert code == 2 and out == ""
        assert rule in json.loads(err)["message"]
        assert not cache.exists()

    @pytest.mark.parametrize("url", ["", "https://github.com/o/r/pull/2"])
    def test_resolved_takes_an_empty_or_https_url(self, tmp_path, url):
        cache = tmp_path / "seen.json"
        code, out, err = _record(cache, action="resolved", url=url)
        assert code == 0, err
        new = {"issue_url": url, "action": "resolved", "date": DAY}
        assert json.loads(out) == {"written": True, "fp": FP_A, "record": new, "set_aside": None}
        assert json.loads(cache.read_text(encoding="utf-8")) == {FP_A: new}

    @pytest.mark.parametrize("before", [_live("created"), _live("reacted", ""), {"action": "queued"}, "odd",
                                        {"action": "resolved", "issue_url": URL, "date": "2026-10-02"}],
                             ids=["created", "reacted-no-url", "queued", "not-an-object", "resolved"])
    def test_a_resolved_record_replaces_any_record(self, tmp_path, before):
        """The fix, recorded with the helper instead of a hand edit: a resolved record is never a downgrade."""
        cache = _write_cache(tmp_path / "seen.json", {FP_A: before, OTHER_FP: _live()})
        fix = "https://github.com/o/r/pull/9"
        code, out, err = _record(cache, action="resolved", url=fix)
        assert code == 0, err
        new = {"issue_url": fix, "action": "resolved", "date": DAY}
        assert json.loads(out) == {"written": True, "fp": FP_A, "record": new, "set_aside": None}
        assert json.loads(cache.read_text(encoding="utf-8")) == {FP_A: new, OTHER_FP: _live()}

    def test_a_resolved_record_carries_nothing_over(self, tmp_path):
        cache = _write_cache(tmp_path / "seen.json", {FP_A: {**_live("created"), "defect_slug": "old"}})
        code, _, err = _record(cache, action="resolved", url="")
        assert code == 0, err
        assert json.loads(cache.read_text(encoding="utf-8"))[FP_A] == {"issue_url": "", "action": "resolved",
                                                                       "date": DAY}

    @pytest.mark.parametrize("action", ["reacted", "commented"])
    def test_a_reaction_on_the_recurrence_replaces_a_resolved_record(self, tmp_path, action):
        """After a regression verdict, [R] or [C] on an open issue that reports the defect: that issue tracks the
        recurrence now, so later sessions skip the finding instead of asking about the same issue again."""
        resolved = {"action": "resolved", "issue_url": URL, "date": "2026-10-02"}
        cache = _write_cache(tmp_path / "seen.json", {FP_A: resolved, OTHER_FP: _live()})
        open_issue = "https://github.com/o/r/issues/6"
        code, out, err = _record(cache, "--regression", action=action, url=open_issue)
        assert code == 0, err
        new = {"issue_url": open_issue, "action": action, "date": DAY}
        assert json.loads(out) == {"written": True, "fp": FP_A, "record": new, "set_aside": None}
        assert json.loads(cache.read_text(encoding="utf-8")) == {FP_A: new, OTHER_FP: _live()}

    def test_a_cache_that_cannot_be_read_exits_1(self, tmp_path):
        cache = tmp_path / "seen.json"
        cache.mkdir()
        code, out, err = _record(cache)
        assert code == 1 and out == ""
        assert json.loads(err)["status"] == "error"
        assert sorted(p.name for p in tmp_path.iterdir()) == ["seen.json"], "no lock, guard or temp file is left"

    def test_a_corrupt_cache_that_cannot_be_set_aside_is_kept(self, tmp_path, monkeypatch, capsys):
        """Writing over it would lose the records a user can still repair, so nothing is written."""
        cache = _bytes(tmp_path / "seen.json", b"{bad")
        real_replace = os.replace

        def replace(src, dst):
            if ".corrupt-" in Path(dst).name:
                raise PermissionError(13, "Access is denied", str(dst))
            return real_replace(src, dst)

        monkeypatch.setattr(_mod(), "_IS_WINDOWS", False)
        monkeypatch.setattr(_mod().os, "replace", replace)
        code = _mod().main(["record", "--fp", FP_A, "--action", "created", "--issue-url", URL, "--date", DAY,
                            "--cache", str(cache)])
        captured = capsys.readouterr()
        assert code == 1 and captured.out == ""
        assert "cannot set aside" in json.loads(captured.err)["message"]
        assert cache.read_bytes() == b"{bad"
        assert sorted(p.name for p in tmp_path.iterdir()) == ["seen.json"], "no .corrupt-*, lock or temp file"

    def test_a_failed_write_leaves_no_lock_and_no_temp_file(self, tmp_path, monkeypatch, capsys):
        cache = _write_cache(tmp_path / "seen.json", {OTHER_FP: _live()})
        before = cache.read_bytes()
        real_replace = os.replace

        def replace(src, dst):
            if Path(dst) == cache:
                raise PermissionError(13, "Access is denied", str(dst))
            return real_replace(src, dst)

        monkeypatch.setattr(_mod(), "_IS_WINDOWS", False)
        monkeypatch.setattr(_mod().os, "replace", replace)
        code = _mod().main(["record", "--fp", FP_A, "--action", "created", "--issue-url", URL, "--date", DAY,
                            "--cache", str(cache)])
        captured = capsys.readouterr()
        assert code == 1 and captured.out == ""
        assert json.loads(captured.err)["message"].startswith(f"cannot write {cache}")
        assert cache.read_bytes() == before
        assert sorted(p.name for p in tmp_path.iterdir()) == ["seen.json"]

    def test_an_empty_lock_file_is_taken_at_once(self, tmp_path, monkeypatch, capsys):
        """skf-run-lock.py never writes an empty lock and nothing else writes this one, so an empty lock holds
        no call: record passes empty_is_stale=True and replaces it without waiting for it to go stale (here
        with no wait at all)."""
        cache = _write_cache(tmp_path / "seen.json", {OTHER_FP: _live()})
        (tmp_path / "seen.json.lock").write_bytes(b"")
        monkeypatch.setattr(_mod(), "LOCK_WAIT_SEC", 0.0)
        code = _mod().main(["record", "--fp", FP_A, "--action", "created", "--issue-url", URL, "--date", DAY,
                            "--cache", str(cache)])
        captured = capsys.readouterr()
        assert code == 0, captured.err
        assert json.loads(captured.out)["written"] is True
        assert sorted(p.name for p in tmp_path.iterdir()) == ["seen.json"]

    def test_a_lock_another_run_holds_exits_1(self, tmp_path, monkeypatch, capsys):
        cache = _write_cache(tmp_path / "seen.json", {OTHER_FP: _live()})
        before = cache.read_bytes()
        run_lock = _mod()._load(RUN_LOCK)
        holder = "health-check-seen:record:20261112T101500Z-0badc0de"
        assert run_lock.acquire(tmp_path / "seen.json.lock", holder, 3600)["acquired"] is True
        monkeypatch.setattr(_mod(), "LOCK_WAIT_SEC", 0.3)
        code = _mod().main(["record", "--fp", FP_A, "--action", "created", "--issue-url", URL, "--date", DAY,
                            "--cache", str(cache)])
        captured = capsys.readouterr()
        assert code == 1 and captured.out == ""
        assert holder in json.loads(captured.err)["message"]
        assert cache.read_bytes() == before
        assert run_lock.release(tmp_path / "seen.json.lock", holder)["released"] is True

    def test_a_stale_lock_left_by_a_killed_call_is_replaced(self, tmp_path, monkeypatch, capsys):
        """A record call killed while it held the lock leaves it behind. Once it is older than LOCK_STALE_SEC,
        the next record replaces it at once, with no wait, and leaves no lock; a longer stale window would
        wait, then exit 1."""
        cache = _write_cache(tmp_path / "seen.json", {OTHER_FP: _live()})
        run_lock = _mod()._load(RUN_LOCK)
        killed = "health-check-seen:record:20261112T101500Z-0badc0de"
        killed_at = datetime.now(timezone.utc) - timedelta(seconds=60)
        assert run_lock.acquire(tmp_path / "seen.json.lock", killed, 15, now=killed_at)["acquired"] is True
        monkeypatch.setattr(_mod(), "LOCK_WAIT_SEC", 0.3)
        code = _mod().main(["record", "--fp", FP_A, "--action", "created", "--issue-url", URL, "--date", DAY,
                            "--cache", str(cache)])
        captured = capsys.readouterr()
        assert code == 0, captured.err
        assert json.loads(captured.out)["written"] is True
        assert set(json.loads(cache.read_text(encoding="utf-8"))) == {OTHER_FP, FP_A}
        assert sorted(p.name for p in tmp_path.iterdir()) == ["seen.json"]

    def test_the_lock_is_the_registry_lock_shape(self):
        """Held for one read-merge-write: stale after 15 seconds, waited on for up to 10."""
        assert (_mod().LOCK_STALE_SEC, _mod().LOCK_WAIT_SEC) == (15.0, 10.0)

    def test_the_default_cache_is_in_home(self, tmp_path):
        home = tmp_path / "home"
        home.mkdir()
        env = {**os.environ, "HOME": str(home), "USERPROFILE": str(home)}
        code, out, err = _cli("record", "--fp", FP_A, "--action", "created", "--issue-url", URL, "--date", DAY,
                              env=env)
        assert code == 0, err
        cache = home / ".skf" / "health-check-seen.json"
        assert json.loads(cache.read_text(encoding="utf-8"))[FP_A]["issue_url"] == URL
        code, out, err = _cli("lookup", "--fp", FP_B, "--legacy-fp", LEGACY, env=env)
        assert code == 0, err
        assert json.loads(out)["verdict"] == "unseen"

    def test_a_record_reads_back_through_lookup(self, tmp_path, no_gh):
        cache = tmp_path / "seen.json"
        _mod().record(FP_A, "created", URL, DAY, False, cache)
        _mod().record(FP_B, "created", "https://github.com/o/r/issues/2", DAY, False, cache)
        _mod().record(FP_A, "resolved", URL, "2026-11-14", False, cache)  # the fix, as CONTRIBUTING.md records it
        found = _mod().lookup(FP_A, LEGACY, cache, HEALTH_CHECK_REPO)
        assert found == _found("regression", {"issue_url": URL, "action": "resolved", "date": "2026-11-14"}, "fp",
                               f"Regression of {URL} (resolved 2026-11-14).")


class TestAtomicWriteWindowsRename:
    """Windows refuses os.replace over the cache while another process has it open (a lookup reading it, a
    scanner); _atomic_write retries a PermissionError there, and only there, before it fails. Ported from
    test-skf-forge-tier-rw.py's class of the same name."""

    @staticmethod
    def _refuse(times: int | None, calls: list, only: Path | None = None):
        """os.replace refused `times` times (None: always), for `only` when it is given."""
        real_replace = os.replace

        def replace(src, dst):
            if only is not None and Path(dst) != only:
                return real_replace(src, dst)  # the lock's own rename
            calls.append(dst)
            if times is None or len(calls) <= times:
                raise PermissionError(13, "Access is denied", str(dst))
            return real_replace(src, dst)

        return replace

    def test_a_rename_refused_for_a_moment_is_retried(self, tmp_path, monkeypatch):
        target = _bytes(tmp_path / "seen.json", b"{}\n")
        calls: list = []
        monkeypatch.setattr(_mod(), "_IS_WINDOWS", True)
        monkeypatch.setattr(_mod().os, "replace", self._refuse(2, calls))
        _mod()._atomic_write(target, '{"new": true}\n')
        assert len(calls) == 3
        assert target.read_bytes() == b'{"new": true}\n'
        assert sorted(p.name for p in tmp_path.iterdir()) == ["seen.json"]

    def test_a_rename_refused_past_the_wait_fails_and_keeps_the_file(self, tmp_path, monkeypatch, stepped_clock):
        target = _bytes(tmp_path / "seen.json", b"{}\n")
        calls: list = []
        now = stepped_clock(_mod())
        monkeypatch.setattr(_mod(), "_IS_WINDOWS", True)
        monkeypatch.setattr(_mod().os, "replace", self._refuse(None, calls))
        with pytest.raises(PermissionError):
            _mod()._atomic_write(target, '{"new": true}\n')
        assert len(calls) > 1 and _mod()._REPLACE_WAIT_SECONDS <= now[0] < _mod()._REPLACE_WAIT_SECONDS + 1
        assert target.read_bytes() == b"{}\n"
        assert sorted(p.name for p in tmp_path.iterdir()) == ["seen.json"]

    def test_off_windows_a_refused_rename_fails_at_once(self, tmp_path, monkeypatch):
        calls: list = []
        monkeypatch.setattr(_mod(), "_IS_WINDOWS", False)
        monkeypatch.setattr(_mod().os, "replace", self._refuse(None, calls))
        with pytest.raises(PermissionError):
            _mod()._atomic_write(tmp_path / "seen.json", '{"new": true}\n')
        assert len(calls) == 1
        assert list(tmp_path.iterdir()) == []

    def test_only_a_refused_rename_is_retried(self, tmp_path, monkeypatch):
        calls: list = []

        def missing(src, dst):
            calls.append(dst)
            raise FileNotFoundError(2, "No such file or directory", str(src))

        monkeypatch.setattr(_mod(), "_IS_WINDOWS", True)
        monkeypatch.setattr(_mod().os, "replace", missing)
        with pytest.raises(FileNotFoundError):
            _mod()._atomic_write(tmp_path / "seen.json", '{"new": true}\n')
        assert len(calls) == 1

    def test_record_retries_a_refused_rename_on_windows(self, tmp_path, monkeypatch, capsys):
        cache = _write_cache(tmp_path / "seen.json", {OTHER_FP: _live()})
        calls: list = []
        monkeypatch.setattr(_mod(), "_IS_WINDOWS", True)
        monkeypatch.setattr(_mod().os, "replace", self._refuse(2, calls, only=cache))
        code = _mod().main(["record", "--fp", FP_A, "--action", "created", "--issue-url", URL, "--date", DAY,
                            "--cache", str(cache)])
        captured = capsys.readouterr()
        assert code == 0, captured.err
        assert len(calls) == 3
        assert set(json.loads(cache.read_text(encoding="utf-8"))) == {OTHER_FP, FP_A}
        assert sorted(p.name for p in tmp_path.iterdir()) == ["seen.json"]

    def test_record_refused_past_the_wait_exits_1_and_keeps_the_cache(self, tmp_path, monkeypatch, capsys):
        cache = _write_cache(tmp_path / "seen.json", {OTHER_FP: _live()})
        before = cache.read_bytes()
        calls: list = []
        monkeypatch.setattr(_mod(), "_IS_WINDOWS", True)
        monkeypatch.setattr(_mod(), "_REPLACE_WAIT_SECONDS", 0.05)
        monkeypatch.setattr(_mod().os, "replace", self._refuse(None, calls, only=cache))
        code = _mod().main(["record", "--fp", FP_A, "--action", "created", "--issue-url", URL, "--date", DAY,
                            "--cache", str(cache)])
        captured = capsys.readouterr()
        assert code == 1 and captured.out == "" and len(calls) > 1
        assert json.loads(captured.err)["message"].startswith(f"cannot write {cache}")
        assert cache.read_bytes() == before
        assert sorted(p.name for p in tmp_path.iterdir()) == ["seen.json"], "no lock, guard or temp file is left"

    def test_the_wait_stays_well_under_the_lock_stale_window(self):
        assert _mod()._REPLACE_WAIT_SECONDS <= _mod().LOCK_STALE_SEC / 2


def _bytes(path: Path, content: bytes) -> Path:
    path.write_bytes(content)
    return path


# Runs the helper once a start file exists, so the calls reach the lock together.
RUNNER = (
    "import os, runpy, sys, time\n"
    "go, script = sys.argv[1], sys.argv[2]\n"
    "while not os.path.exists(go):\n"
    "    time.sleep(0.002)\n"
    "sys.argv = sys.argv[2:]\n"
    "runpy.run_path(script, run_name='__main__')\n"
)


def test_parallel_records_lose_none(tmp_path):
    """Without the lock, calls that read the same file overwrite each other's record."""
    cache = _write_cache(tmp_path / "seen.json", {OTHER_FP: _live()})
    go = tmp_path / "go"
    fps = [f"fp-{i:07x}" for i in range(8)]
    procs = [subprocess.Popen([sys.executable, "-c", RUNNER, str(go), str(HELPER), "record", "--fp", fp,
                               "--action", "created", "--issue-url", f"{URL}{i}", "--date", DAY,
                               "--cache", str(cache)],
                              stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
             for i, fp in enumerate(fps)]
    time.sleep(0.8)
    go.write_bytes(b"")
    for proc in procs:
        out, err = proc.communicate(timeout=120)
        assert proc.returncode == 0, err
        assert json.loads(out)["written"] is True
    data = json.loads(cache.read_text(encoding="utf-8"))
    assert sorted(data) == sorted([OTHER_FP, *fps])
    assert sorted(p.name for p in tmp_path.iterdir()) == ["go", "seen.json"]


# --------------------------------------------------------------------------
# The step's own calls, filled in and run
# --------------------------------------------------------------------------


def _step_calls(subcommand: str) -> list[str]:
    """The fenced `uv run {seenCacheHelper} <subcommand> ...` lines of the shared health check's two files, the
    helper quoted or not."""
    prefixes = [f"uv run {helper} {subcommand}" for helper in ("{seenCacheHelper}", '"{seenCacheHelper}"')]
    return [line for path in (SHARED_HEALTH_CHECK, SHARED_FINDINGS)
            for line in path.read_text(encoding="utf-8").splitlines()
            if any(line == prefix or line.startswith(prefix + " ") for prefix in prefixes)]


def _run_step_call(line: str, values: dict, env: dict, files: dict | None = None) -> dict:
    """Run one of the step's calls with its placeholders filled, through this checkout's helper. A `< file`
    redirect feeds the file `files` holds under that name to the helper's stdin."""
    for placeholder, value in {"{seenCacheHelper}": "HELPER", **values}.items():
        line = line.replace(placeholder, value)
    assert "{" not in line, line
    words = shlex.split(line)
    assert words[:3] == ["uv", "run", "HELPER"], words
    stdin = None
    if "<" in words:
        i = words.index("<")
        assert len(words) == i + 2, words
        stdin = (files or {})[words[i + 1]]
        words = words[:i]
    code, out, err = _cli(*words[3:], env=env, stdin=stdin)
    assert code == 0, err
    return json.loads(out)


# What the step's fingerprint call names its names file with: §3 writes it there with the Write tool.
NAMES_FILE = {"{localFallbackFolder}": "/q", "{timestamp}": "20261115-101500", "{i}": "1"}


def test_a_worked_example_through_the_steps_command():
    """Two different defects in inventory-contract.md's only section shared one fingerprint before the key; the
    step's call keeps them apart and gives hashlib's 7 hex characters, with the key and without it, from the heading
    and the names written to the names file, whatever form the step file is given in."""
    (line,) = _step_calls("fingerprint")
    joined = "gap|skf-test-skill|src/skf-test-skill/references/inventory-contract.md|documented-inventory-contract"

    def sha7(text: str) -> str:
        return hashlib.sha1(text.encode("utf-8")).hexdigest()[:7]

    names_file = "/q/bodies/names-20261115-101500-1.json"
    for step_file in ("inventory-contract.md", "_bmad/skf/skf-test-skill/references/inventory-contract.md"):
        base = {"{severity}": "gap", "{workflow}": "skf-test-skill", "{step_file}": step_file, **NAMES_FILE}
        for fp, name in NAMES.items():
            key = name.replace(" ", "-")
            out = _run_step_call(line, base, dict(os.environ), {names_file: _names(HEADING, name)})
            assert out == _sample_out(fp, key)
            assert (out["fp"], out["legacy_fp"]) == (f"fp-{sha7(f'{joined}|{key}')}", f"fp-{sha7(joined)}")


def test_the_steps_lookup_and_record_calls_share_the_default_cache(tmp_path):
    """The step passes no --cache: its calls meet in $HOME/.skf/health-check-seen.json. A fix recorded there with
    the helper makes the next sighting a regression, whose new issue the step's --regression call records."""
    home = tmp_path / "home"
    home.mkdir()
    env = {**os.environ, "HOME": str(home), "USERPROFILE": str(home)}
    cache = home / ".skf" / "health-check-seen.json"
    ids = {"{fp}": FP_A, "{legacy_fp}": LEGACY, "{today}": DAY, "{healthCheckRepo}": HEALTH_CHECK_REPO}
    # §5b's one call, for a new issue and after [R] or [C]; after a regression verdict it ends with --regression.
    (call,) = _step_calls("record")
    assert "end that call with ` --regression`" in SHARED_FINDINGS.read_text(encoding="utf-8")
    regression = f"{call} --regression"
    action = "{created|reacted|commented}"

    def mark_resolved():  # CONTRIBUTING.md's call once the defect is fixed
        code, out, err = _cli("record", "--fp", FP_A, "--action", "resolved", "--issue-url", "", "--date", DAY,
                              env=env)
        assert code == 0 and json.loads(out)["written"] is True, err

    first = _run_step_call(call, {**ids, action: "created", "{issue_url}": URL}, env)
    assert first["written"] is True and cache.is_file()
    mark_resolved()
    (lookup_call,) = _step_calls("lookup")
    found = _run_step_call(lookup_call, ids, env)
    assert (found["verdict"], found["opening_line"]) == ("regression", LOCAL_REGRESSION.replace("2026-07-19", DAY))
    # The plain call leaves the fix alone; the regression call records the recurrence's issue.
    new_url = "https://github.com/o/r/issues/77"
    new_issue = {**ids, action: "created", "{issue_url}": new_url}
    assert _run_step_call(call, new_issue, env)["written"] is False
    assert _run_step_call(regression, new_issue, env)["record"] == {
        "issue_url": new_url, "action": "created", "date": DAY}
    # A record of an issue on another repository than the health check's is no record for the step's lookup.
    assert _run_step_call(lookup_call, ids, env) == UNSEEN
    # The same after [R] or [C] on an open issue that reports the recurrence.
    mark_resolved()
    open_issue = {**ids, action: "commented", "{issue_url}": "https://github.com/o/r/issues/78"}
    assert _run_step_call(call, open_issue, env)["written"] is False
    assert _run_step_call(regression, open_issue, env)["record"] == {
        "issue_url": "https://github.com/o/r/issues/78", "action": "commented", "date": DAY}
    out = _run_step_call(call, {**ids, "{fp}": FP_B, action: "reacted", "{issue_url}": URL}, env)
    assert out["record"]["action"] == "reacted"
    assert set(json.loads(cache.read_text(encoding="utf-8"))) == {FP_A, FP_B}


def _checkout_record_version() -> str:
    """The version the release stamps into this checkout's record, skills/bmod-skf/bmod.toml."""
    return tomllib.loads((SRC / "bmod-skf" / "bmod.toml").read_text(encoding="utf-8"))["bmod"]["version"]


def test_the_steps_version_call_prints_this_checkouts_version():
    (line,) = _step_calls("version")
    assert _run_step_call(line, {}, dict(os.environ)) == {"version": _checkout_record_version(),
                                                          "source": "bmod-skf/bmod.toml"}


# --------------------------------------------------------------------------
# version: each layout the helper can sit in
# --------------------------------------------------------------------------


def _install(root: Path, module: str, quick_metadata: bytes | None = None) -> Path:
    """The helper and its version sibling copied to <root>/<module>/scripts/, the module root, where <module> is
    _bmad/skf (an install) or skills/bmod-skf (a checkout or a plugin); the copy's path."""
    scripts = root / module / "scripts"
    scripts.mkdir(parents=True)
    (scripts / HELPER.name).write_bytes(HELPER.read_bytes())
    if quick_metadata is not False:
        (scripts / QUICK_METADATA.name).write_bytes(quick_metadata or QUICK_METADATA.read_bytes())
    return scripts / HELPER.name


def _version(helper: Path, tmp_path: Path) -> dict:
    """What `version` prints for the helper copy, with HOME at tmp_path/home: a global SKF install on this machine is
    not read."""
    code, out, err = _cli("version", helper=helper, env=_home_isolated(tmp_path))
    assert code == 0 and err == "", err
    return json.loads(out)


def _skf_record(skills: Path, version="13.0.0", text: str | None = None) -> None:
    """SKF 13's record, bmod-skf/bmod.toml, in a skills folder, with that [bmod] version (or that text)."""
    (skills / "bmod-skf").mkdir(parents=True, exist_ok=True)
    if text is None:
        text = f'# Everything true of the whole skf module.\n\n[bmod]\ncode = "skf"\nversion = {json.dumps(version)}\n'
    (skills / "bmod-skf" / "bmod.toml").write_text(text, encoding="utf-8")


def _package(folder: Path, name: str = "bmad-module-skill-forge", version: str = "9.8.7") -> None:
    (folder / "package.json").write_text(json.dumps({"name": name, "version": version}), encoding="utf-8")


def _marketplace(folder: Path, name: str = "bmad-module-skill-forge", version="9.8.6") -> None:
    (folder / ".claude-plugin").mkdir(parents=True, exist_ok=True)
    (folder / ".claude-plugin" / "marketplace.json").write_text(
        json.dumps({"name": name, "plugins": [{"name": "skf", "version": version}]}), encoding="utf-8")


RECORD_SOURCE = "bmod-skf/bmod.toml"


class TestVersion:
    @pytest.mark.parametrize("agent", [".claude", ".agents"])
    def test_an_install_reads_the_record_in_the_projects_skills_folder(self, tmp_path, agent):
        """`bmad setup skf` installs the module root, _bmad/skf/scripts/, and writes no VERSION: the version is the
        record's, which the skills CLI put in the project's skills folder. SKF 12's VERSION, which a project keeps
        until `bmad migrate skf`, does not answer."""
        helper = _install(tmp_path / "project", "_bmad/skf")
        (tmp_path / "project" / "_bmad" / "skf" / "VERSION").write_text("12.0.1", encoding="utf-8")
        _skf_record(tmp_path / "project" / agent / "skills", "13.0.0")
        # A project's own package.json, under another name, gives no version.
        _package(tmp_path / "project", name="my-app", version="0.1.0")
        assert _version(helper, tmp_path) == {"version": "13.0.0", "source": RECORD_SOURCE}

    def test_a_global_install_reads_the_record_under_the_home_folder(self, tmp_path):
        helper = _install(tmp_path / "project", "_bmad/skf")
        (tmp_path / "project" / "_bmad" / "skf" / "VERSION").write_text("12.0.1", encoding="utf-8")
        _skf_record(tmp_path / "home" / ".claude" / "skills", "13.1.0")
        assert _version(helper, tmp_path) == {"version": "13.1.0", "source": RECORD_SOURCE}

    def test_the_projects_record_comes_before_the_home_folders(self, tmp_path):
        helper = _install(tmp_path / "project", "_bmad/skf")
        _skf_record(tmp_path / "project" / ".claude" / "skills", "13.0.0")
        _skf_record(tmp_path / "home" / ".agents" / "skills", "13.1.0")
        assert _version(helper, tmp_path) == {"version": "13.0.0", "source": RECORD_SOURCE}

    @pytest.mark.parametrize("text", ["[bmod\n", '[bmod]\ncode = "skf"\n', '[bmod]\nversion = ""\n',
                                      '[bmod]\nversion = "unknown"\n', "[bmod]\nversion = 13\n",
                                      'bmod = "13.0.0"\n'],
                             ids=["malformed", "no-version", "empty", "sentinel", "not-a-string", "not-a-table"])
    def test_a_record_that_gives_no_version_falls_through(self, tmp_path, text):
        helper = _install(tmp_path / "project", "_bmad/skf")
        _skf_record(tmp_path / "project" / ".agents" / "skills", text=text)
        _skf_record(tmp_path / "home" / ".claude" / "skills", "13.1.0")
        assert _version(helper, tmp_path) == {"version": "13.1.0", "source": RECORD_SOURCE}

    def test_an_install_with_no_record_reads_the_version_file(self, tmp_path):
        helper = _install(tmp_path / "project", "_bmad/skf")
        (tmp_path / "project" / "_bmad" / "skf" / "VERSION").write_text("11.0.0", encoding="utf-8")
        _package(tmp_path / "project", name="my-app", version="0.1.0")
        assert _version(helper, tmp_path) == {"version": "11.0.0", "source": "VERSION"}

    def test_a_checkout_or_a_plugin_reads_its_own_record_first(self, tmp_path):
        """A checkout's or a plugin's module root sits in the record, so its bmod.toml is read, before VERSION and
        package.json, and no other skills folder is."""
        helper = _install(tmp_path / "plugin", "skills/bmod-skf")
        _skf_record(tmp_path / "plugin" / "skills", "9.9.9")
        (tmp_path / "plugin" / "skills" / "bmod-skf" / "VERSION").write_text("1.2.3\n", encoding="utf-8")
        _package(tmp_path / "plugin")
        _skf_record(tmp_path / "home" / ".claude" / "skills", "13.1.0")
        assert _version(helper, tmp_path) == {"version": "9.9.9", "source": RECORD_SOURCE}

    def test_a_checkout_or_a_plugin_reads_its_package_json(self, tmp_path):
        helper = _install(tmp_path / "plugin", "skills/bmod-skf")
        _package(tmp_path / "plugin")
        _marketplace(tmp_path / "plugin")
        assert _version(helper, tmp_path) == {"version": "9.8.7", "source": "package.json"}

    def test_the_version_file_is_read_directly(self, tmp_path):
        """probe_skf_version reads a package.json beside VERSION first: the VERSION rung reads the file itself."""
        helper = _install(tmp_path / "project", "_bmad/skf")
        (tmp_path / "project" / "_bmad" / "skf" / "VERSION").write_text("2.0.0\nnot this line\n", encoding="utf-8")
        _package(tmp_path / "project" / "_bmad" / "skf", version="7.7.7")
        assert _version(helper, tmp_path) == {"version": "2.0.0", "source": "VERSION"}

    def test_the_version_file_comes_first(self, tmp_path):
        helper = _install(tmp_path / "plugin", "skills/bmod-skf")
        (tmp_path / "plugin" / "skills" / "bmod-skf" / "VERSION").write_text("1.2.3\n", encoding="utf-8")
        _package(tmp_path / "plugin")
        assert _version(helper, tmp_path) == {"version": "1.2.3", "source": "VERSION"}

    @pytest.mark.parametrize("package", ["another-name", "broken", "no-version", None])
    def test_the_marketplace_follows_a_package_json_that_gives_none(self, tmp_path, package):
        helper = _install(tmp_path / "plugin", "skills/bmod-skf")
        if package == "broken":
            (tmp_path / "plugin" / "package.json").write_text("{not json", encoding="utf-8")
        elif package == "no-version":
            (tmp_path / "plugin" / "package.json").write_text('{"name": "bmad-module-skill-forge"}', encoding="utf-8")
        elif package:
            _package(tmp_path / "plugin", name=package)
        _marketplace(tmp_path / "plugin")
        assert _version(helper, tmp_path) == {"version": "9.8.6", "source": ".claude-plugin/marketplace.json"}

    @pytest.mark.parametrize("layout", ["nothing", "unknown-version-file", "empty-version-file", "other-marketplace",
                                        "marketplace-without-version", "broken-marketplace"])
    def test_nothing_found_is_null_and_na(self, tmp_path, layout):
        helper = _install(tmp_path / "plugin", "skills/bmod-skf")
        if layout == "unknown-version-file":  # probe_skf_version's own sentinel
            (tmp_path / "plugin" / "skills" / "bmod-skf" / "VERSION").write_text("unknown\n", encoding="utf-8")
        elif layout == "empty-version-file":
            (tmp_path / "plugin" / "skills" / "bmod-skf" / "VERSION").write_text("\n", encoding="utf-8")
        elif layout == "other-marketplace":
            _marketplace(tmp_path / "plugin", name="another-marketplace")
        elif layout == "marketplace-without-version":
            _marketplace(tmp_path / "plugin", version="")
        elif layout == "broken-marketplace":
            (tmp_path / "plugin" / ".claude-plugin").mkdir()
            (tmp_path / "plugin" / ".claude-plugin" / "marketplace.json").write_text("[", encoding="utf-8")
        assert _version(helper, tmp_path) == {"version": None, "source": "N/A"}

    @pytest.mark.parametrize("sibling", [b"raise SystemExit(3)\n", b"def probe_skf_version(\n", b"x = 1\n", None],
                             ids=["exits", "syntax-error", "no-probe", "missing"])
    def test_a_broken_sibling_gives_no_version_and_never_blocks(self, tmp_path, sibling):
        helper = _install(tmp_path / "project", "_bmad/skf", quick_metadata=sibling if sibling else False)
        (tmp_path / "project" / "_bmad" / "skf" / "VERSION").write_text("11.0.0", encoding="utf-8")
        assert _version(helper, tmp_path) == {"version": None, "source": "N/A"}
        # The record needs no sibling.
        _skf_record(tmp_path / "project" / ".claude" / "skills", "13.0.0")
        assert _version(helper, tmp_path) == {"version": "13.0.0", "source": RECORD_SOURCE}

    def test_a_probe_that_raises_gives_no_version(self, tmp_path):
        helper = _install(tmp_path / "plugin", "skills/bmod-skf",
                          quick_metadata=b"def probe_skf_version(root):\n    raise RuntimeError(root)\n")
        _package(tmp_path / "plugin")
        _marketplace(tmp_path / "plugin")
        assert _version(helper, tmp_path) == {"version": None, "source": "N/A"}

    def test_this_checkout(self):
        assert _mod().skf_version() == {"version": _checkout_record_version(), "source": RECORD_SOURCE}


# --------------------------------------------------------------------------
# fingerprint: the title, the regression title and the body header (UltraCode Goal's #226)
# --------------------------------------------------------------------------

DESCRIPTION = "inventory-contract names no rule for a const holding a function"
DEDUP_WORKFLOW = REPO / ".github" / "workflows" / "health-check-dedup.yaml"
TITLE_PREFIX = f"[health-check][gap][{FP_A}] skf-test-skill: "
SAMPLE_HEADER = ("## Workflow\n`skf-test-skill`\n\n"
                 f"## Step File\n`{SAMPLE['step_file']}`\n\n"
                 f"## Section\n`{SAMPLE['section']}`\n\n"
                 "## Severity\n`gap`\n\n"
                 f"## Fingerprint\n`{FP_A}`\n\n"
                 f"Section fingerprint: `{LEGACY}`\n\n"
                 "## Defect Key\n`const-holding-function`\n")


def _titled(description: str = DESCRIPTION, env: dict | None = None) -> tuple[int, str, str]:
    return _cli(*_stdin_args(), stdin=_names(short_description=description), env=env)


def _action_title_re() -> re.Pattern:
    """The dedup Action's title regex, as a Python pattern (the JS literal uses only syntax both share)."""
    yaml = pytest.importorskip("yaml")
    script = yaml.safe_load(DEDUP_WORKFLOW.read_text(encoding="utf-8"))["jobs"]["dedup"]["steps"][0]["with"]["script"]
    match = re.search(r"const title = /(.+)/i\.exec", script)
    assert match, "the Action reads the title with a case-blind regex literal"
    return re.compile(match.group(1), re.IGNORECASE)


class TestTitle:
    def test_a_description_gives_the_title_the_regression_title_and_the_body_header(self):
        code, out, err = _titled()
        assert code == 0, err
        assert json.loads(out) == {**_sample_out(FP_A, "const-holding-function"),
                                   "title": TITLE_PREFIX + DESCRIPTION,
                                   "regression_title": TITLE_PREFIX + "REGRESSION: " + DESCRIPTION,
                                   "body_header": SAMPLE_HEADER}

    def test_without_a_description_there_is_no_title(self):
        """Old calls and the flags print what they printed: only a description gives a title to print."""
        for flags, stdin in ((_stdin_args(), _names()), (_fingerprint_args(), None)):
            code, out, err = _cli(*flags, stdin=stdin)
            assert code == 0, err
            assert not {"title", "regression_title", "body_header"} & set(json.loads(out))

    def test_both_titles_match_the_dedup_actions_regex(self):
        out = json.loads(_titled()[1])
        for title in (out["title"], out["regression_title"]):
            match = _action_title_re().match(title)
            assert match and match.groups() == ("gap", FP_A), title
        # The regression marker comes before the description, never after it.
        assert out["regression_title"].endswith(DESCRIPTION) and "REGRESSION" not in out["title"]

    def test_surrounding_whitespace_is_dropped(self):
        out = json.loads(_titled(f"  {DESCRIPTION}  ")[1])
        assert out["title"] == TITLE_PREFIX + DESCRIPTION

    @pytest.mark.parametrize("description", ["the `x` rule", "costs $5", 'the "x" rule', "a\\b", "wow!",
                                             "a\tb", "a\nb", "a\u2028b", "a\x00b", "a\rb"],
                             ids=["backtick", "dollar", "double-quote", "backslash", "bang", "tab", "newline",
                                  "line-separator", "nul", "carriage-return"])
    def test_a_description_the_command_line_cannot_carry_exits_2(self, description):
        code, out, err = _titled(description)
        assert code == 2 and out == ""
        assert "short_description" in json.loads(err)["message"]

    def test_an_apostrophe_is_allowed(self):
        """Inside double quotes a single quote is plain text, and the queue's commands quote it for the shell."""
        code, out, err = _titled("the reader's own code rule")
        assert code == 0, err

    def test_the_regression_title_may_be_256_characters_and_no_more(self):
        room = 256 - len(TITLE_PREFIX + "REGRESSION: ")
        code, out, err = _titled("x" * room)
        assert code == 0, err
        assert len(json.loads(out)["regression_title"]) == 256
        code, out, err = _titled("x" * (room + 1))
        assert code == 2 and out == ""
        message = json.loads(err)["message"]
        assert "short_description" in message and "256" in message and "shorten it by 1" in message

    def test_a_non_ascii_description_is_printed_as_itself_whatever_the_locale(self):
        env = {**os.environ, "PYTHONIOENCODING": "ascii", "LC_ALL": "C"}
        code, out, err = _titled("café résumé rule", env=env)
        assert code == 0, err
        assert "café résumé rule" in out and "\\u00e9" not in out
        assert json.loads(out)["title"] == TITLE_PREFIX + "café résumé rule"


# --------------------------------------------------------------------------
# fingerprint: the health check's own stage
# --------------------------------------------------------------------------

OWN_HEADING = "# Health Check: Workflow Self-Improvement"


def _own_args(step_file: str = "shared/health-check.md", severity: str = "bug") -> list[str]:
    return _stdin_args(step_file, workflow="health-check", severity=severity)


class TestOwnStage:
    @pytest.mark.parametrize("step_file", ["shared/health-check.md", "health-check.md", "src/shared/health-check.md",
                                           "_bmad/skf/scripts/shared/health-check.md",
                                           "C:\\work\\_bmad\\skf\\shared\\health-check.md",
                                           "shared/health-check-findings.md", "health-check-findings.md"])
    def test_the_shared_health_check_is_its_step_file(self, step_file):
        code, out, err = _cli(*_own_args(step_file), stdin=_names(OWN_HEADING, "queue hint", short_description="x"))
        assert code == 0, err
        payload = json.loads(out)
        keyed = "bug|health-check|src/shared/health-check.md|health-check-workflow-self-improvement|queue-hint"
        assert payload["tuple"] == keyed and payload["step_file"] == "src/shared/health-check.md"
        assert payload["fp"] == "fp-" + hashlib.sha1(keyed.encode("utf-8")).hexdigest()[:7]
        assert payload["title"] == f"[health-check][bug][{payload['fp']}] health-check: x"
        assert payload["body_header"].startswith("## Workflow\n`health-check`\n\n## Step File\n"
                                                 "`src/shared/health-check.md`\n\n")
        assert _action_title_re().match(payload["title"]).groups() == ("bug", payload["fp"])

    def test_its_headings_are_the_shared_health_checks(self):
        """Both files': a section the split moved keeps the fingerprint it had in the one file."""
        first, second = (_mod()._stage_headings(path) for path in (SHARED_HEALTH_CHECK, SHARED_FINDINGS))
        assert OWN_HEADING.lstrip("# ") in first
        # The two headings both files open with are the one file's of 14.1, so a defect that §3 puts under "the file's
        # H1" keeps its fingerprint in either. No other section shares a slug.
        assert second[:2] == ["Health Check: Workflow Self-Improvement", "MANDATORY SEQUENCE"]
        assert [heading for heading in second if heading in first] == second[:2]
        shared = first + second[2:]
        slugs = [_mod().section_slug(heading) for heading in shared]
        assert all(slugs) and len(slugs) == len(set(slugs)) == 16, "two sections of the step share a slug"
        for heading in shared:
            code, _, err = _cli(*_own_args(), stdin=_names(heading, "queue hint"))
            assert code == 0, (heading, err)
        code, out, err = _cli(*_own_args(), stdin=_names(HEADING, "queue hint"))
        assert code == 2 and out == "" and "section_heading" in json.loads(err)["message"]

    @pytest.mark.parametrize("step_file", ["shared/health-check.md", "shared/health-check-findings.md"])
    @pytest.mark.parametrize("heading,slug", [
        ("### 0. Announce Arrival", "announce-arrival"),
        ("### 5c. Local-Queue Path (Every Finding That Stays Local)", "local-queue-path-every-finding-that-stays-local"),
    ], ids=["kept", "moved"])
    def test_a_section_hashes_alike_whichever_file_is_named(self, step_file, heading, slug):
        """The fingerprint 14.1 gave it, so a finding already queued or recorded is found again."""
        code, out, err = _cli(*_own_args(step_file), stdin=_names(heading, "queue hint"))
        assert code == 0, err
        keyed = f"bug|health-check|src/shared/health-check.md|{slug}|queue-hint"
        assert json.loads(out)["tuple"] == keyed
        assert json.loads(out)["fp"] == "fp-" + hashlib.sha1(keyed.encode("utf-8")).hexdigest()[:7]

    def test_an_install_without_the_second_file_names_it(self, tmp_path, monkeypatch):
        shared = tmp_path / "shared"
        shared.mkdir()
        (shared / "health-check.md").write_bytes(SHARED_HEALTH_CHECK.read_bytes())
        monkeypatch.setattr(_mod(), "OWN_STEP_PATHS", tuple(shared / name for name in _mod().OWN_FILES))
        with pytest.raises(_mod().UsageError, match=r"shared/health-check-findings\.md is not in this helper's folder"):
            _mod().step_file_path("health-check", "shared/health-check.md")

    @pytest.mark.parametrize("step_file", ["src/skf-test-skill/references/health-check.md", "Health-Check.md",
                                           "inventory-contract.md", "other/health-check.md",
                                           "shared/references/health-check.md"])
    def test_any_other_step_file_exits_2(self, step_file):
        code, out, err = _cli(*_own_args(step_file), stdin=_names(OWN_HEADING, "queue hint"))
        assert code == 2 and out == ""
        message = json.loads(err)["message"]
        assert "--step-file" in message and "shared/health-check.md" in message

    def test_a_workflows_relay_names_the_own_stage(self):
        code, _, err = _cli(*_stdin_args("shared/health-check.md"), stdin=_names())
        assert code == 2
        message = json.loads(err)["message"]
        assert "relay" in message and "--workflow health-check" in message

    def test_the_own_stage_is_not_one_of_the_15_workflows(self):
        assert "health-check" not in _mod().WORKFLOWS and len(_mod().WORKFLOWS) == 15
        code, _, err = _cli(*_fingerprint_args(workflow="health-check"))
        assert code == 2 and "--step-file" in json.loads(err)["message"]


# --------------------------------------------------------------------------
# queue
# --------------------------------------------------------------------------

STAMP = "20261115-101500"


def _draft(folder: Path, header: str = SAMPLE_HEADER, rest: str = "\n## Finding\nOne sentence.\n",
           name: str = f"{FP_A}-{STAMP}.md", raw: bytes | None = None) -> Path:
    path = folder / "bodies" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw if raw is not None else (header + rest).encode("utf-8"))
    return path


def _queue(queue_dir: Path, body: Path, title: str = TITLE_PREFIX + DESCRIPTION,
           repo: str = HEALTH_CHECK_REPO) -> tuple[int, str, str]:
    return _cli("queue", "--queue-dir", str(queue_dir), "--body-file", str(body), "--title", title, "--repo", repo)


def _commands(path: str, title: str = TITLE_PREFIX + DESCRIPTION, repo: str = HEALTH_CHECK_REPO) -> list[str]:
    q = shlex.quote
    return [f"gh label create --repo {repo} {FP_A} --color ededed --description 'Health-check fingerprint dedup key'",
            f"gh issue create --repo {repo} --title {q(title)} "
            f"--label health-check,workflow-improvement,gap,{FP_A} --body-file {q(path)}",
            f"gh issue create --repo {repo} --title {q(title)} --body-file {q(path)}"]


class TestQueue:
    def test_the_draft_is_copied_unchanged_under_its_workflows_name(self, tmp_path):
        body = _draft(tmp_path)
        queue_dir = tmp_path / "improvement-queue"
        code, out, err = _queue(queue_dir, body)
        assert code == 0 and err == "", err
        payload = json.loads(out)
        written = Path(payload["path"])
        assert written.parent == queue_dir and written.is_absolute()
        assert re.fullmatch(r"hc-skf-test-skill-\d{8}-\d{6}\.md", written.name), written.name
        assert written.read_bytes() == body.read_bytes()
        assert written.read_text(encoding="utf-8").startswith("## Workflow\n"), "no frontmatter"
        assert payload["commands"] == _commands(str(written))
        assert body.is_file(), "the draft stays in bodies/"

    def test_a_taken_name_gets_the_next_number_and_nothing_is_overwritten(self, tmp_path, monkeypatch):
        monkeypatch.setattr(_mod(), "_queue_stamp", lambda: STAMP)
        # two findings of one workflow, queued in the same second
        drafts = [(_draft(tmp_path), TITLE_PREFIX + DESCRIPTION),
                  (_draft(tmp_path, header=SAMPLE_HEADER.replace(FP_A, FP_B), name=f"{FP_B}-{STAMP}.md"),
                   TITLE_PREFIX.replace(FP_A, FP_B) + DESCRIPTION)]
        queue_dir = tmp_path / "q"
        queue_dir.mkdir()
        taken = queue_dir / f"hc-skf-test-skill-{STAMP}.md"
        taken.write_text("an earlier finding\n", encoding="utf-8")
        paths = [_mod().queue(queue_dir, body, title, HEALTH_CHECK_REPO)["path"] for body, title in drafts]
        assert [Path(path).name for path in paths] == [f"hc-skf-test-skill-{STAMP}-2.md",
                                                       f"hc-skf-test-skill-{STAMP}-3.md"]
        assert taken.read_text(encoding="utf-8") == "an earlier finding\n"

    def test_a_finding_already_queued_keeps_one_file_with_its_newest_draft(self, tmp_path):
        """The dogfood run's 77 queued findings were 62 defects: a fingerprint already queued adds no file, and its
        file takes the newer draft."""
        queue_dir = tmp_path / "q"
        code, out, err = _queue(queue_dir, _draft(tmp_path))
        assert code == 0, err
        first = json.loads(out)
        assert first["already_queued"] is False
        # the same defect found again by a later run, its draft worded otherwise below the header
        again = _draft(tmp_path, rest="\n## Finding\nThe same defect, seen again.\n", name=f"{FP_A}-later.md")
        code, out, err = _queue(queue_dir, again)
        assert code == 0, err
        second = json.loads(out)
        assert second == {"path": first["path"], "commands": first["commands"], "already_queued": True}
        assert [entry.name for entry in queue_dir.iterdir()] == [Path(first["path"]).name]
        assert Path(first["path"]).read_bytes() == again.read_bytes()
        # another fingerprint is queued
        other = _draft(tmp_path, header=SAMPLE_HEADER.replace(FP_A, FP_B), name=f"{FP_B}-{STAMP}.md")
        code, out, err = _queue(queue_dir, other, title=TITLE_PREFIX.replace(FP_A, FP_B) + DESCRIPTION)
        assert code == 0, err
        assert json.loads(out)["already_queued"] is False and len(list(queue_dir.iterdir())) == 2

    def test_a_regression_queued_over_its_first_sighting_lists_its_section_with_its_title(self, tmp_path):
        """A later SKF version finds the defect fixed then back: the queued file and the printed commands agree."""
        queue_dir = tmp_path / "q"
        first_body = _draft(tmp_path, rest="\n## Finding\nOne sentence.\n\n## Environment\n| SKF | 14.0.1 |\n")
        code, out, err = _queue(queue_dir, first_body)
        assert code == 0, err
        first = json.loads(out)
        rest = (f"\n## Regression\nRegression of {URL} (resolved {DAY}).\n\n## Finding\nOne sentence.\n\n"
                "## Environment\n| SKF | 14.1.0 |\n")
        regression = _draft(tmp_path, rest=rest, name=f"{FP_A}-regression.md")
        title = TITLE_PREFIX + "REGRESSION: " + DESCRIPTION
        code, out, err = _queue(queue_dir, regression, title=title)
        assert code == 0, err
        payload = json.loads(out)
        assert payload["already_queued"] is True and payload["path"] == first["path"]
        assert [entry.name for entry in queue_dir.iterdir()] == [Path(payload["path"]).name]
        queued = Path(payload["path"]).read_text(encoding="utf-8")
        assert f"Regression of {URL}" in queued and "| SKF | 14.1.0 |" in queued and "14.0.1" not in queued
        create = shlex.split(payload["commands"][1])
        assert create[create.index("--title") + 1] == title
        assert create[create.index("--body-file") + 1] == payload["path"]

    def test_a_queued_file_that_cannot_be_rewritten_keeps_its_earlier_draft_and_exits_1(self, tmp_path, monkeypatch,
                                                                                         capsys):
        queue_dir = tmp_path / "q"
        code, out, err = _queue(queue_dir, _draft(tmp_path))
        assert code == 0, err
        queued = Path(json.loads(out)["path"])
        before = queued.read_bytes()
        again = _draft(tmp_path, rest="\n## Finding\nSeen again.\n", name=f"{FP_A}-later.md")

        def failing_replace(src, dst):
            raise OSError(28, "No space left on device")

        monkeypatch.setattr(_mod(), "_replace", failing_replace)
        code = _mod().main(["queue", "--queue-dir", str(queue_dir), "--body-file", str(again), "--title",
                            TITLE_PREFIX + DESCRIPTION, "--repo", HEALTH_CHECK_REPO])
        monkeypatch.undo()
        assert code == 1
        captured = capsys.readouterr()
        assert captured.out == "" and "earlier draft" in json.loads(captured.err)["message"]
        assert queued.read_bytes() == before
        assert [entry.name for entry in queue_dir.iterdir()] == [queued.name], "no temp file is left"

    def test_only_a_queue_file_that_opens_with_the_fingerprint_matches(self, tmp_path):
        queue_dir = tmp_path / "q"
        queue_dir.mkdir()
        # a file that only mentions the fingerprint, a section fingerprint equal to it, a draft that is no queue file
        (queue_dir / "hc-skf-test-skill-mention.md").write_text(f"Duplicate of `{FP_A}`.\n", encoding="utf-8")
        (queue_dir / "hc-skf-test-skill-section.md").write_text(
            SAMPLE_HEADER.replace(f"`{FP_A}`", f"`{FP_B}`").replace(f"`{LEGACY}`", f"`{FP_A}`"), encoding="utf-8")
        (queue_dir / "bodies").mkdir()
        (queue_dir / "bodies" / f"{FP_A}-{STAMP}.md").write_text(SAMPLE_HEADER, encoding="utf-8")
        (queue_dir / "hc-skf-test-skill-folder.md").mkdir()
        code, out, err = _queue(queue_dir, _draft(tmp_path))
        assert code == 0, err
        payload = json.loads(out)
        assert payload["already_queued"] is False
        assert re.fullmatch(r"hc-skf-test-skill-\d{8}-\d{6}\.md", Path(payload["path"]).name)

    def test_the_commands_quote_every_argument_and_put_the_repo_first(self, tmp_path):
        title = TITLE_PREFIX + "the reader's own code rule"
        body = _draft(tmp_path / "a folder with spaces")
        code, out, err = _queue(tmp_path / "queue dir", body, title=title, repo="ghe.example.com/o/r")
        assert code == 0, err
        payload = json.loads(out)
        label, create, bare = (shlex.split(command) for command in payload["commands"])
        assert label == ["gh", "label", "create", "--repo", "ghe.example.com/o/r", FP_A, "--color", "ededed",
                         "--description", "Health-check fingerprint dedup key"]
        assert create == ["gh", "issue", "create", "--repo", "ghe.example.com/o/r", "--title", title, "--label",
                          f"health-check,workflow-improvement,gap,{FP_A}", "--body-file", payload["path"]]
        assert bare == ["gh", "issue", "create", "--repo", "ghe.example.com/o/r", "--title", title, "--body-file",
                        payload["path"]]
        assert " " in payload["path"]

    def test_the_printed_commands_file_a_body_with_no_frontmatter_and_a_title_the_action_reads(self, tmp_path,
                                                                                                 fake_gh):
        body = _draft(tmp_path)
        code, out, err = _queue(tmp_path / "q", body)
        assert code == 0, err
        payload = json.loads(out)
        for command in payload["commands"]:
            done = subprocess.run(["/bin/sh", "-c", command], capture_output=True, timeout=60)
            assert done.returncode == 0, done.stderr
        label, create, bare = _logged(fake_gh)
        assert label[:4] == ["label", "create", "--repo", HEALTH_CHECK_REPO]
        for argv in (create, bare):
            sent = Path(argv[argv.index("--body-file") + 1]).read_text(encoding="utf-8")
            assert not sent.startswith("---") and sent.startswith("## Workflow\n")
            title = argv[argv.index("--title") + 1]
            assert _action_title_re().match(title).groups() == ("gap", FP_A)

    @pytest.mark.parametrize("raw", [
        b"",
        b"## Finding\nno header\n",
        ("---\ntype: workflow-health-finding\nfingerprint: " + FP_A + "\n---\n" + SAMPLE_HEADER).encode("utf-8"),
        SAMPLE_HEADER.replace(f"`{FP_A}`", "`N/A`").encode("utf-8"),
        SAMPLE_HEADER.replace(f"Section fingerprint: `{LEGACY}`", "Section fingerprint: `N/A`").encode("utf-8"),
        SAMPLE_HEADER.replace("`skf-test-skill`", "`skf-init-forge`").encode("utf-8"),
        SAMPLE_HEADER.replace("`skf-test-skill`", "`test-skill`").encode("utf-8"),
        SAMPLE_HEADER.replace(SAMPLE["step_file"], "src/skf-test-skill/references/health-check.md")
        .encode("utf-8"),
        SAMPLE_HEADER.replace("`skf-test-skill`", "`health-check`").encode("utf-8"),
        SAMPLE_HEADER.replace("`gap`", "`nit`").encode("utf-8"),
        (f"Regression of {URL} (resolved {DAY}).\n\n" + SAMPLE_HEADER).encode("utf-8"),
    ], ids=["empty", "no-header", "frontmatter", "na-fingerprint", "na-section", "other-workflows-step",
            "display-name", "relay", "own-stage-with-a-workflow-step", "severity", "opening-line"])
    def test_a_draft_with_no_header_exits_2_and_writes_nothing(self, tmp_path, raw):
        body = _draft(tmp_path, raw=raw)
        queue_dir = tmp_path / "q"
        code, out, err = _queue(queue_dir, body)
        assert code == 2 and out == ""
        assert "--body-file" in json.loads(err)["message"]
        assert not queue_dir.exists()

    @pytest.mark.parametrize("title", [
        f"[health-check][gap][{FP_B}] skf-test-skill: {DESCRIPTION}",
        f"[health-check][bug][{FP_A}] skf-test-skill: {DESCRIPTION}",
        f"[health-check][gap][{FP_A}] skf-init-forge: {DESCRIPTION}",
        f"[health-check][gap][{FP_A}] skf-test-skill:",
        TITLE_PREFIX + "   ",
        f"{DESCRIPTION} {TITLE_PREFIX}",
        "[title]",
    ], ids=["other-fp", "other-severity", "other-workflow", "no-description", "blank-description", "no-prefix",
            "placeholder"])
    def test_a_title_that_is_not_the_drafts_exits_2(self, tmp_path, title):
        code, out, err = _queue(tmp_path / "q", _draft(tmp_path), title=title)
        assert code == 2 and out == ""
        assert "--title" in json.loads(err)["message"] and "not this draft's" in json.loads(err)["message"]
        assert not (tmp_path / "q").exists()

    @pytest.mark.parametrize("title", [TITLE_PREFIX + "costs $5", TITLE_PREFIX + "a`b", TITLE_PREFIX + "a\tb",
                                       TITLE_PREFIX + "x" * (257 - len(TITLE_PREFIX))],
                             ids=["dollar", "backtick", "tab", "too-long"])
    def test_a_title_the_command_line_cannot_carry_exits_2(self, tmp_path, title):
        code, out, err = _queue(tmp_path / "q", _draft(tmp_path), title=title)
        assert code == 2 and out == "" and "--title" in json.loads(err)["message"]
        assert not (tmp_path / "q").exists()

    @pytest.mark.parametrize("repo", ["", "bmad-module-skill-forge", "https://github.com/o/r", "o/r/x/y", "-o/r"])
    def test_a_repo_that_is_not_one_exits_2(self, tmp_path, repo):
        code, out, err = _queue(tmp_path / "q", _draft(tmp_path), repo=repo)
        assert code == 2 and out == "" and "--repo" in json.loads(err)["message"]

    def test_a_draft_that_cannot_be_read_exits_1(self, tmp_path):
        code, out, err = _queue(tmp_path / "q", tmp_path / "bodies" / "missing.md")
        assert code == 1 and out == "" and "--body-file" in json.loads(err)["message"]
        assert not (tmp_path / "q").exists()

    def test_a_queue_folder_that_cannot_be_made_exits_1(self, tmp_path):
        blocker = tmp_path / "q"
        blocker.write_text("a file, not a folder\n", encoding="utf-8")
        code, out, err = _queue(blocker, _draft(tmp_path))
        assert code == 1 and out == ""
        assert blocker.read_text(encoding="utf-8") == "a file, not a folder\n"

    def test_a_write_that_fails_halfway_leaves_no_queue_file(self, tmp_path, monkeypatch, capsys):
        """The first write lands half the draft, the second fails: exit 1, and the half-written file is removed."""
        body = _draft(tmp_path)
        queue_dir = tmp_path / "q"
        real_write = os.write
        calls = []

        def failing_write(fd, data):
            if fd <= 2:  # stdout and stderr stay as they are
                return real_write(fd, data)
            calls.append(fd)
            if len(calls) == 1:
                return real_write(fd, bytes(data[: len(data) // 2]))
            raise OSError(28, "No space left on device")

        monkeypatch.setattr(_mod().os, "write", failing_write)
        code = _mod().main(["queue", "--queue-dir", str(queue_dir), "--body-file", str(body), "--title",
                            TITLE_PREFIX + DESCRIPTION, "--repo", HEALTH_CHECK_REPO])
        monkeypatch.undo()
        assert code == 1 and len(calls) == 2
        captured = capsys.readouterr()
        assert captured.out == "" and "No space left on device" in json.loads(captured.err)["message"]
        assert list(queue_dir.glob("hc-*")) == []

    @pytest.mark.parametrize("crlf, bom", [(True, False), (False, True), (True, True)])
    def test_a_crlf_or_bom_draft_is_read_and_copied_unchanged(self, tmp_path, crlf, bom):
        text = SAMPLE_HEADER + "\n## Finding\nOne sentence.\n"
        raw = (b"\xef\xbb\xbf" if bom else b"") + (text.replace("\n", "\r\n") if crlf else text).encode("utf-8")
        code, out, err = _queue(tmp_path / "q", _draft(tmp_path, raw=raw))
        assert code == 0, err
        assert Path(json.loads(out)["path"]).read_bytes() == raw

    def test_a_regression_section_after_the_header_keeps_the_draft_queueable(self, tmp_path):
        """§5a adds `## Regression` above `## Finding`, below the header, and the regression title goes with it."""
        rest = f"\n## Regression\nRegression of {URL} (resolved {DAY}).\n\n## Finding\nOne sentence.\n"
        title = TITLE_PREFIX + "REGRESSION: " + DESCRIPTION
        code, out, err = _queue(tmp_path / "q", _draft(tmp_path, rest=rest), title=title)
        assert code == 0, err
        create = shlex.split(json.loads(out)["commands"][1])
        assert create[create.index("--title") + 1] == title
        assert _action_title_re().match(title).groups() == ("gap", FP_A)

    def test_the_own_stage_queues_under_its_name(self, tmp_path):
        code, out, err = _cli(*_own_args(), stdin=_names(OWN_HEADING, "queue hint", short_description="x"))
        assert code == 0, err
        fp = json.loads(out)
        body = _draft(tmp_path, header=fp["body_header"], name=f"{fp['fp']}-{STAMP}.md")
        code, out, err = _queue(tmp_path / "q", body, title=fp["title"])
        assert code == 0, err
        assert re.fullmatch(r"hc-health-check-\d{8}-\d{6}\.md", Path(json.loads(out)["path"]).name)

    def test_a_setup_forge_draft_queues_under_its_new_name(self, tmp_path):
        """skf-init-forge's step file is written src/skf-setup/..., the name its fingerprint hashes: its draft queues."""
        code, out, err = _cli(*_stdin_args("report.md", workflow="skf-init-forge"),
                              stdin=_names("## Rules", "report rules", short_description="x"))
        assert code == 0, err
        fp = json.loads(out)
        assert fp["body_header"].startswith("## Workflow\n`skf-init-forge`\n\n## Step File\n"
                                            "`src/skf-setup/references/report.md`\n")
        body = _draft(tmp_path, header=fp["body_header"], name=f"{fp['fp']}-{STAMP}.md")
        code, out, err = _queue(tmp_path / "q", body, title=fp["title"])
        assert code == 0, err
        assert re.fullmatch(r"hc-skf-init-forge-\d{8}-\d{6}\.md", Path(json.loads(out)["path"]).name)
        # A step file under the new name is no draft of this workflow: fingerprint never writes one.
        other = _draft(tmp_path / "other", header=fp["body_header"].replace("src/skf-setup/", "src/skf-init-forge/"),
                       name=f"{fp['fp']}-{STAMP}.md")
        code, _, err = _queue(tmp_path / "q2", other, title=fp["title"])
        assert code == 2, err

    def test_the_steps_queue_call_copies_the_draft_its_fingerprint_call_headed(self, tmp_path):
        """§3's call prints the title and the header, §3 writes the draft, and §5c's call queues it."""
        (fingerprint_line,) = _step_calls("fingerprint")
        (queue_line,) = _step_calls("queue")
        folder = str(tmp_path / "forge-data" / "improvement-queue")
        names_file = f"{folder}/bodies/names-{STAMP}-1.json"
        values = {"{severity}": "gap", "{workflow}": "skf-test-skill", "{step_file}": "inventory-contract.md",
                  "{localFallbackFolder}": folder, "{timestamp}": STAMP, "{i}": "1"}
        printed = _run_step_call(fingerprint_line, values, dict(os.environ),
                                 {names_file: _names(short_description=DESCRIPTION)})
        assert printed["body_header"] == SAMPLE_HEADER
        draft = Path(folder) / "bodies" / f"{printed['fp']}-{STAMP}.md"
        draft.parent.mkdir(parents=True)
        draft.write_text(printed["body_header"] + "\n## Finding\nOne sentence.\n", encoding="utf-8")
        queued = _run_step_call(queue_line, {**values, "{draft_path}": str(draft), "{title}": printed["title"],
                                             "{healthCheckRepo}": HEALTH_CHECK_REPO}, dict(os.environ))
        assert Path(queued["path"]).parent == Path(folder)
        assert Path(queued["path"]).read_bytes() == draft.read_bytes()
        assert queued["commands"] == _commands(queued["path"])


# --------------------------------------------------------------------------
# the relays that hold an instruction of their own (#226 quality gate, round 1, architecture-2)
# --------------------------------------------------------------------------

# An instruction a relay holds besides its one load: a numbered step, or a condition that has the agent act.
_RELAY_STEP_RE = re.compile(r"^\d+[a-z]?\. ", re.MULTILINE)
_RELAY_ACTION_RE = re.compile(r"\b(?:When|If)\b[^.]*?, (?:print|log|run|tell|display|write|remove|release|say)\b")
LOAD = "Load `{nextStepFile}`, read it fully, then execute it"


def _relay_instructions(path: Path) -> bool:
    """Whether a relay holds an instruction besides the load: what is left once the frontmatter, comments, headings
    and the load sentence are gone, read for a numbered step or a conditional action."""
    body = path.read_text(encoding="utf-8").split("\n---\n", 1)[1]
    body = re.sub(r"<!--.*?-->", "", body, flags=re.DOTALL)
    body = "\n".join(line for line in body.splitlines() if not line.lstrip().startswith("#"))
    body = body.replace(LOAD, "")
    return bool(_RELAY_STEP_RE.search(body) or _RELAY_ACTION_RE.search(body))


def _relays() -> dict[str, Path]:
    return {path.parent.parent.name: path for path in sorted(SRC.glob("skf-*/references/health-check.md"))}


class TestRelays:
    def test_the_relays_with_instructions_are_the_ones_the_relay_files_hold(self):
        """The helper's literal list is derived here from the relay files, so a relay that gains or loses an
        instruction of its own fails this test until the list follows it."""
        derived = sorted(name for name, path in _relays().items() if _relay_instructions(path))
        assert derived == sorted(_mod().RELAYS_WITH_INSTRUCTIONS)
        assert derived == ["skf-quick-skill", "skf-update-skill", "skf-verify-stack"]
        assert len(_relays()) == 15

    def test_the_derivation_tells_an_instruction_from_a_description(self):
        bare = "In a headless run report.md bound `{result_envelope_line}`. Do nothing else here."
        assert not _RELAY_ACTION_RE.search(bare) and not _RELAY_STEP_RE.search(bare)
        assert _RELAY_ACTION_RE.search("When `{headless_mode}` is true, print this step's `done` event.")
        assert _RELAY_ACTION_RE.search("If `{nextStepFile}` cannot be loaded (a partial install, or a removed "
                                       "file), log exactly the path.")
        assert _RELAY_STEP_RE.search("1b. **Remove the private source tree**")

    @pytest.mark.parametrize("workflow, heading", [
        ("skf-update-skill", "## Steps"),
        ("skf-update-skill", "# Step 7: Workflow Health Check"),
        ("skf-quick-skill", "# Step 7: Workflow Health Check"),
        ("skf-verify-stack", "# Step 7: Workflow Health Check"),
    ])
    def test_a_relay_with_instructions_is_a_step_file_of_its_workflow(self, workflow, heading):
        for step_file in ("health-check.md", f"src/{workflow}/references/health-check.md",
                          f"_bmad/skf/{workflow}/references/health-check.md"):
            code, out, err = _cli(*_stdin_args(step_file, workflow=workflow),
                                  stdin=_names(heading, "run folder", short_description="x"))
            assert code == 0, err
            payload = json.loads(out)
            assert payload["step_file"] == f"src/{workflow}/references/health-check.md"
            assert payload["body_header"].startswith(f"## Workflow\n`{workflow}`\n\n## Step File\n"
                                                     f"`src/{workflow}/references/health-check.md`\n")

    @pytest.mark.parametrize("workflow", ["skf-test-skill", "skf-init-forge"])
    def test_another_workflows_relay_names_that_workflow_first(self, workflow):
        """The owner check runs before the relay rule, so the retry takes the right --workflow."""
        code, out, err = _cli(*_stdin_args("src/skf-update-skill/references/health-check.md", workflow=workflow),
                              stdin=_names("## Steps", "run folder"))
        assert code == 2 and out == ""
        message = json.loads(err)["message"]
        assert "so --workflow is skf-update-skill" in message and "relay" not in message

    def test_its_headings_are_checked_against_that_relay(self):
        code, out, err = _cli(*_stdin_args("health-check.md", workflow="skf-update-skill"),
                              stdin=_names("## Rules", "run folder"))
        assert code == 2 and out == "" and "section_heading" in json.loads(err)["message"]

    @pytest.mark.parametrize("relay", ["Health-Check.md", "HEALTH-CHECK.MD"])
    def test_a_relay_with_instructions_keeps_its_letter_case(self, relay):
        code, _, err = _cli(*_stdin_args(relay, workflow="skf-update-skill"), stdin=_names("## Steps", "x"))
        assert code == 2 and "--step-file" in json.loads(err)["message"]

    @pytest.mark.parametrize("workflow", sorted(set(_chaining_workflows()) - {"skf-quick-skill", "skf-update-skill",
                                                                              "skf-verify-stack"}))
    def test_a_bare_relay_is_still_refused(self, workflow):
        code, out, err = _cli(*_stdin_args("health-check.md", workflow=workflow),
                              stdin=_names("# Step 7: Workflow Health Check", "x"))
        assert code == 2 and out == ""
        message = json.loads(err)["message"]
        assert "relay" in message and "--workflow health-check" in message

    def test_a_draft_from_a_relay_with_instructions_queues(self, tmp_path):
        code, out, err = _cli(*_stdin_args("health-check.md", workflow="skf-update-skill"),
                              stdin=_names("## Steps", "run folder", short_description=DESCRIPTION))
        assert code == 0, err
        fp = json.loads(out)
        body = _draft(tmp_path, header=fp["body_header"], name=f"{fp['fp']}-{STAMP}.md")
        code, out, err = _queue(tmp_path / "q", body, title=fp["title"])
        assert code == 0, err
        assert re.fullmatch(r"hc-skf-update-skill-\d{8}-\d{6}\.md", Path(json.loads(out)["path"]).name)


# --------------------------------------------------------------------------
# settings (#226 quality gate, round 1, determinism-1)
# --------------------------------------------------------------------------


_V7_SPEC = importlib.util.spec_from_file_location("v7_project", REPO / "test" / "fixtures" / "bmad-v7" / "v7_project.py")
v7 = importlib.util.module_from_spec(_V7_SPEC)
_V7_SPEC.loader.exec_module(v7)
# [modules.skf] as `bmad setup skf` writes it, less the two health-check keys, which each test sets itself.
SKF_WITHOUT_HEALTH = {key: value for key, value in v7.SKF.items() if not key.startswith("health_check_")}


def _home_isolated(tmp_path: Path) -> dict:
    """An environment whose HOME holds no skill records, so BMAD's resolver merges no installed defaults."""
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    return {**os.environ, "HOME": str(home), "USERPROFILE": str(home)}


def _project_with(tmp_path: Path, **health) -> Path:
    """A v7 project whose [modules.skf] holds the setup answers and these health-check keys."""
    return v7.make_v7_project(tmp_path / "project", skf={**SKF_WITHOUT_HEALTH, **health})


def _settings(tmp_path: Path, project: Path) -> dict:
    code, out, err = _cli("settings", "--project-root", str(project), env=_home_isolated(tmp_path))
    assert code == 0 and err == "", err
    return json.loads(out)


def _from(repo, autosubmit=False) -> dict:
    return _mod().settings_from(repo, autosubmit)


DEFAULT = {"repo_state": "default", "repo": HEALTH_CHECK_REPO, "host": "github.com", "owner_repo": HEALTH_CHECK_REPO,
           "host_flag": "", "is_default": True, "autosubmit": False}
OFF = {"repo_state": "off", "repo": None, "host": None, "owner_repo": None, "host_flag": None, "is_default": False,
       "autosubmit": False}


def _set(repo: str, host: str = "github.com", owner_repo: str | None = None, *, is_default: bool = False,
         autosubmit: bool = False) -> dict:
    """What settings prints for a repository set by hand: its host is github.com unless it names one, and only a
    value that names one gets a --hostname flag (#1237), one with a HOST part the `www.` trim does not leave empty
    (`www./o/r` names none, #1242)."""
    head = repo.split("/", 1)[0] if repo.count("/") == 2 else ""
    return {"repo_state": "set", "repo": repo, "host": host, "owner_repo": owner_repo or repo,
            "host_flag": f"--hostname {host}" if head.removeprefix("www.") else "", "is_default": is_default,
            "autosubmit": autosubmit}


def _invalid(repo: str | None) -> dict:
    return {"repo_state": "invalid", "repo": repo, "host": None, "owner_repo": None, "host_flag": None,
            "is_default": False, "autosubmit": False}


class TestSettings:
    """settings reads health_check_repo and health_check_autosubmit under [modules.skf] through skf-preflight.py,
    which reads BMAD v7's config through its resolver: TOML gives each value its type, so settings_from decides
    on the typed value alone."""

    @pytest.mark.parametrize("repo", ["owner/repo", "me/fork", "Owner/my.repo_x"])
    def test_a_repository_is_set(self, repo):
        assert _from(repo) == _set(repo)

    @pytest.mark.parametrize("value, host, owner_repo", [
        ("ghe.example.com/my-org/my.repo_x", "ghe.example.com", "my-org/my.repo_x"),
        ("GHE.Example.com/Acme/Skills", "ghe.example.com", "Acme/Skills"),
        ("github.com/acme/skills", "github.com", "acme/skills"),
        ("WWW.GitHub.com/acme/skills", "github.com", "acme/skills"),
        ("api.octo.ghe.com/acme/skills", "octo.ghe.com", "acme/skills"),
        # gh drops one leading lower-case `www.` from a --repo host before it lower-cases it (gh 2.104.0, #1242).
        ("www.ghe.example.com/o/r", "ghe.example.com", "o/r"),
        ("www.WWW.ghe.example.com/o/r", "www.ghe.example.com", "o/r"),
        ("www.www.ghe.example.com/o/r", "www.ghe.example.com", "o/r"),
        ("WWW.ghe.example.com/o/r", "www.ghe.example.com", "o/r"),
        ("www.API.Octo.ghe.com/o/r", "octo.ghe.com", "o/r"),
    ], ids=["host", "host-letter-case", "github-com-named", "github-com-subdomain", "ghe-com-api-host",
            "www-trimmed", "www-trimmed-once", "www-www-trimmed-once", "upper-case-www-kept",
            "www-then-ghe-com-api-host"])
    def test_a_repository_that_names_a_host_prints_it_apart_from_owner_repo(self, value, host, owner_repo):
        """#1237: `gh api` takes no --repo, so the step passes it --hostname {host} and repos/{owner_repo}/..., and
        links the issue form at https://{host}/{owner_repo}/: neither is the value pasted after github.com."""
        out = _from(value)
        assert out == _set(value, host, owner_repo)
        # The issue prefix the lookup compares recorded URLs with is the same split.
        assert _mod()._issue_prefix(out["repo"]).lower() == f"https://{host}/{owner_repo}/".lower()

    def test_an_empty_string_turns_the_check_off(self):
        assert _from("") == OFF
        assert _from("", True) == {**OFF, "autosubmit": True}

    def test_no_key_is_the_default(self):
        assert _from(None) == DEFAULT

    @pytest.mark.parametrize("repo", [
        "https://github.com/o/r", "o/r; rm -rf ~", "~", "|", "[owner/repo]", "{a: b}", "owner/", '"owner/repo',
        "'owner/repo' trailing", "&a owner/repo", "{health_check_repo}", " owner/repo",
    ], ids=["url", "shell", "tilde", "pipe", "brackets", "braces", "owner-only", "unclosed-quote",
            "after-the-quote", "anchor", "unresolved", "leading-space"])
    def test_a_string_that_is_no_repository_is_invalid(self, repo):
        # No host and no OWNER/REPO either: the step links no issue form and runs no gh call for it (#1237).
        assert _from(repo) == _invalid(repo)

    @pytest.mark.parametrize("value, shown", [(["owner/repo"], '["owner/repo"]'), ({"a": "b"}, '{"a": "b"}'),
                                              (1, "1"), (True, "true")],
                             ids=["list", "table", "integer", "boolean"])
    def test_a_value_that_is_no_string_is_invalid_and_shown_as_json(self, value, shown):
        assert _from(value) == _invalid(shown)

    @pytest.mark.parametrize("value", [HEALTH_CHECK_REPO, HEALTH_CHECK_REPO.upper(),
                                       f"github.com/{HEALTH_CHECK_REPO}", f"GitHub.com/{HEALTH_CHECK_REPO.upper()}",
                                       f"www.GitHub.com/{HEALTH_CHECK_REPO.upper()}", f"www./{HEALTH_CHECK_REPO}"])
    def test_the_default_set_by_hand_is_the_default_in_any_letter_case(self, value):
        out = _from(value)
        assert out["repo_state"] == "set" and out["is_default"] is True

    @pytest.mark.parametrize("value, flag", [("owner/repo", ""), (HEALTH_CHECK_REPO, ""),
                                             ("github.com/owner/repo", "--hostname github.com"),
                                             ("WWW.GitHub.com/owner/repo", "--hostname github.com"),
                                             ("GHE.example.com/acme/skills", "--hostname ghe.example.com"),
                                             ("www.ghe.example.com/o/r", "--hostname ghe.example.com"),
                                             ("www.WWW.ghe.example.com/o/r", "--hostname www.ghe.example.com"),
                                             ("www.www.ghe.example.com/o/r", "--hostname www.ghe.example.com"),
                                             ("WWW.ghe.example.com/o/r", "--hostname www.ghe.example.com"),
                                             ("www.API.Octo.ghe.com/o/r", "--hostname octo.ghe.com"),
                                             ("www./o/r", "")],
                             ids=["owner-repo", "default", "github-com-named", "github-com-subdomain", "host",
                                  "www-trimmed", "www-trimmed-once", "www-www-trimmed-once", "upper-case-www-kept",
                                  "www-then-ghe-com-api-host", "www-alone-names-no-host"])
    def test_only_a_value_that_names_a_host_gets_a_hostname_flag(self, value, flag):
        """`gh auth status` and `gh api` take no --repo. A --hostname on them for an OWNER/REPO value would pin
        github.com while every --repo call follows gh's default host (GH_HOST, or the one host gh is logged in to),
        splitting one run across two hosts (#1237 review): only a named host is passed."""
        assert _from(value)["host_flag"] == flag

    def test_the_defaults_owner_repo_on_another_host_is_no_default(self):
        """Its issues are not public on github.com, so the gate does not call them public issues (#1237)."""
        out = _from(f"ghe.example.com/{HEALTH_CHECK_REPO}")
        assert out == _set(f"ghe.example.com/{HEALTH_CHECK_REPO}", "ghe.example.com", HEALTH_CHECK_REPO)

    def test_a_host_the_www_trim_leaves_empty_names_none(self):
        """gh reads `www./o/r` as o/r on its default host, so neither `host` nor `--hostname` names a host gh never
        reaches (#1242): a `--hostname www.` would fail every check of the gh login."""
        assert _from("www./o/r") == {
            "repo_state": "set", "repo": "www./o/r", "host": "github.com", "owner_repo": "o/r", "host_flag": "",
            "is_default": False, "autosubmit": False}

    @pytest.mark.parametrize("repo, split", [
        ("owner/repo", ("github.com", "owner/repo")),
        ("Owner/Repo", ("github.com", "Owner/Repo")),
        ("ghe.example.com/acme/skills", ("ghe.example.com", "acme/skills")),
        ("GHE.Example.COM/Acme/Skills", ("ghe.example.com", "Acme/Skills")),
        ("github.com/acme/skills", ("github.com", "acme/skills")),
        ("octo.ghe.com/acme/my.repo_x", ("octo.ghe.com", "acme/my.repo_x")),
        ("www.github.com/acme/skills", ("github.com", "acme/skills")),
        ("API.GitHub.com/acme/skills", ("github.com", "acme/skills")),
        ("api.octo.ghe.com/acme/skills", ("octo.ghe.com", "acme/skills")),
        ("ghe.com/acme/skills", ("ghe.com", "acme/skills")),
        ("API.GitHub.localhost/acme/skills", ("github.localhost", "acme/skills")),
        # One leading lower-case `www.` goes, then the host is lower-cased (#1242): a loop that dropped every `www.`
        # would give ghe.example.com for the second and third, and an upper-case `WWW.` is kept.
        ("www.ghe.example.com/o/r", ("ghe.example.com", "o/r")),
        ("www.WWW.ghe.example.com/o/r", ("www.ghe.example.com", "o/r")),
        ("www.www.ghe.example.com/o/r", ("www.ghe.example.com", "o/r")),
        ("WWW.ghe.example.com/o/r", ("www.ghe.example.com", "o/r")),
        ("Www.GHE.example.com/o/r", ("www.ghe.example.com", "o/r")),
        ("www.API.Octo.ghe.com/o/r", ("octo.ghe.com", "o/r")),
        ("www./o/r", ("github.com", "o/r")),
    ], ids=["owner-repo", "owner-repo-case-kept", "host", "host-lower-cased", "github-com-named", "ghe-com-tenant",
            "www-github-com", "api-github-com", "ghe-com-api-host", "ghe-com-bare", "github-localhost",
            "www-trimmed", "www-trimmed-once", "www-www-trimmed-once", "upper-case-www-kept",
            "mixed-case-www-kept", "www-then-ghe-com-api-host", "www-alone-names-no-host"])
    def test_split_repo_gives_the_host_gh_files_on_and_the_owner_repo(self, repo, split):
        """The one split `settings` prints and the lookup's issue prefix compares with (#1237). The host is the one gh
        files on: `--repo` normalises a *.github.com or *.ghe.com host and drops a leading `www.`, `--hostname` does
        not, so the helper does."""
        module = _mod()
        assert module.REPO_RE.fullmatch(repo)
        assert module.split_repo(repo) == split
        assert module._issue_prefix(repo) == f"https://{split[0]}/{split[1]}/"

    @pytest.mark.parametrize("value, on", [(True, True), (False, False), ("true", False), ("True", False),
                                           (1, False), (None, False), ("", False)],
                             ids=["true", "false", "string-true", "string-True", "one", "absent", "empty"])
    def test_autosubmit_is_on_only_for_the_boolean_true(self, value, on):
        out = _from(None, value)
        assert out["autosubmit"] is on
        assert out["repo_state"] == "default"

    def test_an_unreadable_config_makes_the_repository_invalid(self):
        assert _mod().settings_from("owner/repo", False, readable=False) == _invalid(None)

    # ---- the command line, through preflight and BMAD's resolver

    def test_setup_s_defaults_read_as_the_default_repository_set(self, tmp_path):
        """`bmad setup skf` writes the record's health_check_repo default into [modules.skf]."""
        project = v7.make_v7_project(tmp_path / "project")
        assert _settings(tmp_path, project) == _set(HEALTH_CHECK_REPO, is_default=True)

    def test_a_table_without_the_keys_is_the_default(self, tmp_path):
        assert _settings(tmp_path, _project_with(tmp_path)) == DEFAULT

    def test_an_empty_string_in_the_config_turns_the_check_off(self, tmp_path):
        assert _settings(tmp_path, _project_with(tmp_path, health_check_repo="")) == OFF

    def test_a_repository_and_autosubmit_set_in_the_config(self, tmp_path):
        project = _project_with(tmp_path, health_check_repo="me/fork", health_check_autosubmit=True)
        assert _settings(tmp_path, project) == _set("me/fork", autosubmit=True)

    def test_the_string_true_in_the_config_is_off(self, tmp_path):
        project = _project_with(tmp_path, health_check_repo="me/fork", health_check_autosubmit="true")
        assert _settings(tmp_path, project)["autosubmit"] is False

    def test_a_custom_override_turns_the_check_off(self, tmp_path):
        """A user turns the check off in `_bmad/custom/config.toml`, which the resolver merges over setup's values."""
        project = v7.make_v7_project(tmp_path / "project")
        custom = project / "_bmad" / "custom"
        custom.mkdir(parents=True)
        (custom / "config.toml").write_text('[modules.skf]\nhealth_check_repo = ""\n', encoding="utf-8")
        assert _settings(tmp_path, project) == OFF

    @pytest.mark.parametrize("options", [{"resolver": False, "config_toml": False},
                                         {"resolver": False, "config_toml": False, "legacy": True},
                                         {"skf": None}],
                             ids=["not-set-up", "skf-12-only", "no-skf-table"])
    def test_a_project_where_skf_is_not_set_up_is_the_default(self, tmp_path, options):
        """No SKF 13 config sets either key, and SKF 12's config.yaml is never read."""
        project = v7.make_v7_project(tmp_path / "project", **options)
        if options.get("legacy"):
            (project / "_bmad" / "skf" / "config.yaml").write_text("health_check_repo: ''\n", encoding="utf-8")
        assert _settings(tmp_path, project) == DEFAULT

    @pytest.mark.parametrize("value, shown", [('["me/fork"]', '["me/fork"]'),
                                              ('{ owner = "me", repo = "fork" }', '{"owner": "me", "repo": "fork"}'),
                                              ("[]", "[]"), ("{}", "{}")],
                             ids=["array", "table", "empty-array", "empty-table"])
    def test_a_table_or_array_in_the_config_is_invalid_not_off(self, tmp_path, value, shown):
        """Preflight writes a health_check_repo that is no scalar as its JSON text: the check is not turned off
        by a repository written in the wrong form, the step reports it as invalid."""
        raw = (v7.toml_table("core", v7.CORE) + "\n" + v7.toml_table("modules.skf", SKF_WITHOUT_HEALTH)
               + f"health_check_repo = {value}\n")
        project = v7.make_v7_project(tmp_path / "project", raw_config=raw)
        assert _settings(tmp_path, project) == _invalid(shown)

    def test_a_config_the_resolver_cannot_read_makes_the_repository_invalid(self, tmp_path):
        project = v7.make_v7_project(tmp_path / "project", raw_config="[core\n")
        assert _settings(tmp_path, project) == _invalid(None)

    def test_settings_reads_no_yaml_library_and_runs_no_gh(self, tmp_path, no_gh, monkeypatch):
        monkeypatch.setenv("HOME", str(tmp_path / "home"))
        assert _mod().settings(_project_with(tmp_path, health_check_repo="me/fork"))["repo_state"] == "set"
        assert no_gh == []
        assert "import yaml" not in HELPER.read_text(encoding="utf-8")

    def test_the_steps_settings_call_reads_the_projects_config(self, tmp_path):
        (line,) = _step_calls("settings")
        project = _project_with(tmp_path, health_check_repo="me/fork", health_check_autosubmit=True)
        out = _run_step_call(line, {"{project-root}": str(project)}, _home_isolated(tmp_path))
        assert out == _set("me/fork", autosubmit=True)


# --------------------------------------------------------------------------
# check-draft (#226 quality gate, round 1, enhancement-1)
# --------------------------------------------------------------------------


# The project folder the drafts name. Absolute on every platform and Python: since Python 3.13
# os.path.isabs on Windows no longer counts a path with a root and no drive (/work/project) as absolute, and
# check-draft refuses a --project-dir that is not, so on Windows the folder has a drive.
ROOT = "C:/" if os.name == "nt" else "/"
PROJECT = ROOT + "work/project"


def _home_env(home: Path) -> dict:
    return {**os.environ, "HOME": str(home), "USERPROFILE": str(home)}


def _check(draft: Path, project: str, home: Path) -> tuple[int, str, str]:
    return _cli("check-draft", "--body-file", str(draft), "--project-dir", project, env=_home_env(home))


def _windows_realpath(links: dict[str, str]):
    """ntpath.realpath on a Windows whose current drive is D: and whose only links are these."""
    import ntpath

    def realpath(path, **_):
        path = str(path)
        if not ntpath.splitdrive(path)[0] and path[:1] in ("/", "\\"):
            path = "D:" + path
        path = ntpath.normpath(path)
        for link, target in links.items():
            if path.lower() == link.lower() or path.lower().startswith(link.lower() + "\\"):
                return target + path[len(link):]
        return path
    return realpath


def _nested(text: str, times: int) -> str:
    """text as a JSON string, quoted as one again: times in all."""
    for _ in range(times):
        text = json.dumps(text)
    return text


# A folder as the output a draft quotes may write it: each turns a path into the text of a line.
QUOTED = {
    "json": lambda path: json.dumps({"path": f"{path}/x.md"}),
    "upper-case-hex": lambda path: re.sub(r"(?<=\\u)[0-9a-f]{4}", lambda code: code[0].upper(), json.dumps(path)),
    "json-in-json": lambda path: _nested(path, 2),
    "json-four-deep": lambda path: _nested(path, 4),
    "upper-case-letters-in-json": lambda path: json.dumps(path.upper()),
    "decomposed": lambda path: unicodedata.normalize("NFD", path),
    "decomposed-in-json": lambda path: json.dumps(unicodedata.normalize("NFD", path)),
    "composed": lambda path: unicodedata.normalize("NFC", path),
    "where-a-console-cannot-show-a-letter": lambda path: path.encode("ascii", "backslashreplace").decode("ascii"),
    "where-a-console-cannot-show-a-letter-in-json": lambda path: json.dumps(
        path.encode("ascii", "backslashreplace").decode("ascii")),
    "python-bytes": lambda path: ascii(path.encode("utf-8")),
    "after-a-line-break": lambda path: json.dumps(f"failed\n{path}/x.py"),
    "after-a-tab": lambda path: json.dumps(f"failed\t{path}/x.py"),
    "after-a-line-break-code": lambda path: json.dumps(f"failed\n{path}").replace("\\n", "\\u000a", 1),
    "after-a-line-break-in-nested-json": lambda path: _nested(f"failed\r\n{path}", 2),
    "after-a-line-break-written-by-hand": lambda path: f"failed\\n{path}",
    "escaped-slashes": lambda path: json.dumps(path).replace("/", "\\/"),
    "escaped-slashes-four-deep": lambda path: _nested(json.dumps(path).replace("/", "\\/"), 3),
    "colour": lambda path: f"failed \x1b[31m{path}/x.py\x1b[0m",
    "colour-in-json": lambda path: json.dumps(f"failed \x1b[1;31m{path}\x1b[0m"),
    "colour-in-nested-json": lambda path: _nested(f"failed \x1b[31m{path}", 2),
    "colour-as-python-writes-it": lambda path: f"failed \\x1b[31m{path}",
    "colour-without-its-escape": lambda path: f"failed [31m{path}[0m",
    "colour-right-after-a-word": lambda path: f"failed\x1b[31m{path}",
    "colour-inside-the-path": lambda path: f"{path[:-2]}\x1b[01;31m\x1b[K{path[-2:]}\x1b[m\x1b[K",
    "colour-inside-the-path-in-json": lambda path: json.dumps(f"{path[:-2]}\x1b[1m{path[-2:]}\x1b[0m"),
    "colour-inside-the-path-without-its-escape": lambda path: f"{path[:-2]}[01;31m[K{path[-2:]}[m[K",
    "a-terminals-full-reset": lambda path: f"failed\x1b[m\x1b(B{path}",
    "a-terminals-cursor": lambda path: f"\x1b[?25h{path}",
}

# One Windows folder in its two forms.
WINDOWS_ACCENTS = {"drive": "D:\\new\\\u00e9t\u00e9\\ren\u00e9", "git-bash": "/d/new/\u00e9t\u00e9/ren\u00e9"}


class TestCheckDraft:
    @pytest.fixture
    def home(self, tmp_path):
        home = tmp_path / "home" / "someone"
        home.mkdir(parents=True)
        return home

    def test_a_clean_draft_passes(self, tmp_path, home):
        body = _draft(tmp_path, rest="\n## Evidence\n- `src/skf-test-skill/references/report.md:12`: \"x\"\n")
        code, out, err = _check(body, PROJECT, home)
        assert code == 0 and err == "", err
        assert json.loads(out) == {"clean": True}

    def test_each_line_that_names_a_users_folder_is_named(self, tmp_path, home):
        rest = ("\n## Evidence\n"
                f"- `{PROJECT}/_bmad/skf/skf-test-skill/references/report.md:12`: \"x\"\n"
                f"- `{home}/notes.md`\n"
                "- `src/skf-test-skill/references/report.md:3`\n")
        body = _draft(tmp_path, rest=rest)
        header_lines = SAMPLE_HEADER.count("\n")
        code, out, err = _check(body, PROJECT, home)
        assert code == 2 and out == ""
        message = json.loads(err)["message"]
        assert "--body-file" in message
        assert f"line {header_lines + 3} holds the project's folder, {PROJECT}" in message
        assert f"line {header_lines + 4} holds the home folder, {home}" in message
        assert f"line {header_lines + 5}" not in message

    def test_a_project_inside_the_home_folder_is_named_as_the_project(self, tmp_path, home):
        project = home / "proj"
        body = _draft(tmp_path, rest=f"\n- `{project}/src/app.py`\n")
        code, _, err = _check(body, str(project), home)
        assert code == 2 and f"holds the project's folder, {project}" in json.loads(err)["message"]

    @pytest.mark.parametrize("text", [PROJECT + "2/x.md", PROJECT + "s", ROOT + "srv/work/project/x",
                                      "https://example.com/work/project/x", PROJECT + ".bak"],
                             ids=["longer-name", "plural", "inside-another-path", "url", "suffix"])
    def test_a_longer_name_or_another_path_is_no_match(self, tmp_path, home, text):
        code, out, err = _check(_draft(tmp_path, rest=f"\n- `{text}`\n"), PROJECT, home)
        assert code == 0, err

    @pytest.mark.parametrize("text", [ROOT + "WORK/Project/x.md", ROOT.replace("/", "\\") + "work\\project\\x.md",
                                      f"({PROJECT})", f"path: {PROJECT}/", f'"{PROJECT}"'],
                             ids=["letter-case", "backslashes", "parentheses", "trailing-slash", "quoted"])
    def test_any_form_of_the_folder_matches(self, tmp_path, home, text):
        code, _, err = _check(_draft(tmp_path, rest=f"\n{text}\n"), PROJECT, home)
        assert code == 2 and "the project's folder" in json.loads(err)["message"]

    def test_a_windows_project_folder_matches_in_either_separator(self, tmp_path, home):
        module = _mod()
        for folder in ("C:\\Users\\someone\\proj", "C:\\Users\\someone\\proj\\"):
            pattern = module._folder_re(folder)
            for text in ("C:\\Users\\someone\\proj\\x.md", "c:/users/someone/proj/x.md",
                         "file:///C:/Users/someone/proj/x.md"):
                assert pattern.search(text), (folder, text)
            assert not pattern.search("C:\\Users\\someone\\project\\x.md")

    def test_a_project_folder_given_with_a_trailing_separator_still_matches(self, tmp_path, home):
        code, _, err = _check(_draft(tmp_path, rest=f"\n- `{PROJECT}/x.md`\n"), PROJECT + "/", home)
        assert code == 2 and "the project's folder" in json.loads(err)["message"]

    @pytest.mark.parametrize("text", ["file:///" + PROJECT.lstrip("/") + "/x.md", f"compiled in {PROJECT}.",
                                      f"see {PROJECT}. Then"], ids=["file-url", "sentence-end", "mid-sentence"])
    def test_a_file_url_or_a_sentence_end_still_names_the_folder(self, tmp_path, home, text):
        code, _, err = _check(_draft(tmp_path, rest=f"\n{text}\n"), PROJECT, home)
        assert code == 2 and "the project's folder" in json.loads(err)["message"]

    @pytest.mark.parametrize("text", ["~/proj/x.md", "$HOME/proj/x.md", "${HOME}/proj/x.md",
                                      "%USERPROFILE%\\proj\\x.md"],
                             ids=["tilde", "home-variable", "braced-home-variable", "userprofile"])
    def test_a_project_below_home_written_through_home_is_named(self, tmp_path, home, text):
        code, _, err = _check(_draft(tmp_path, rest=f"\n- `{text}`\n"), str(home / "proj"), home)
        assert code == 2 and "the project's folder" in json.loads(err)["message"]

    @pytest.mark.parametrize("text", ["~/notes.md", "$HOME/notes.md", "${HOME}/notes.md", "%USERPROFILE%\\notes.md",
                                      "in $HOME."], ids=["tilde", "home-variable", "braced", "userprofile", "alone"])
    def test_the_home_folder_written_through_a_variable_is_named(self, tmp_path, home, text):
        code, _, err = _check(_draft(tmp_path, rest=f"\n{text}\n"), PROJECT, home)
        assert code == 2 and "the home folder" in json.loads(err)["message"]

    @pytest.mark.parametrize("text", ["`$HOME/.skf/health-check-seen.json`", "`~/.skf/health-check-seen.json`",
                                      "a YAML null (`~`)", "~user/x", "$HOMEDIR/x"],
                             ids=["seen-cache", "seen-cache-tilde", "yaml-null", "another-users-home", "longer-name"])
    def test_skfs_own_home_folder_and_other_tildes_name_nobody(self, tmp_path, home, text):
        code, out, err = _check(_draft(tmp_path, rest=f"\n{text}\n"), PROJECT, home)
        assert code == 0, err

    def test_the_project_folders_realpath_is_named_too(self, tmp_path, home):
        real = tmp_path / "real" / "project"
        real.mkdir(parents=True)
        link = tmp_path / "linked"
        try:
            link.symlink_to(real.parent, target_is_directory=True)
        except (OSError, NotImplementedError):
            pytest.skip("this file system makes no symlink")
        code, _, err = _check(_draft(tmp_path, rest=f"\n- `{real}/x.md`\n"), str(link / "project"), home)
        assert code == 2 and "the project's folder" in json.loads(err)["message"]

    def test_the_title_is_checked_too(self, tmp_path, home):
        body = _draft(tmp_path)
        title = TITLE_PREFIX + f"the rule misreads {PROJECT}/notes"
        code, out, err = _cli("check-draft", "--body-file", str(body), "--title", title, "--project-dir",
                              PROJECT, env=_home_env(home))
        assert code == 2 and out == ""
        assert f"the title holds the project's folder, {PROJECT}" in json.loads(err)["message"]
        code, out, err = _cli("check-draft", "--body-file", str(body), "--title", TITLE_PREFIX + DESCRIPTION,
                              "--project-dir", PROJECT, env=_home_env(home))
        assert code == 0 and json.loads(out) == {"clean": True}, err

    @pytest.mark.parametrize("folder", ["/", "C:\\", "C:", "//"], ids=["root", "drive", "bare-drive", "slashes"])
    def test_a_root_folder_names_nobody(self, folder):
        assert _mod()._folder_re(folder) is None

    def test_a_home_one_level_down_is_still_checked(self):
        """A container's home is often /root."""
        pattern = _mod()._folder_re("/root")
        assert pattern.search("- `/root/project/x.md`") and not pattern.search("- `/rootfs/x.md`")

    def test_a_root_home_folder_is_skipped(self, tmp_path):
        body = _draft(tmp_path, rest="\n- `/usr/lib/x`\n")
        code, out, err = _cli("check-draft", "--body-file", str(body), "--project-dir", PROJECT,
                              env={**os.environ, "HOME": "/", "USERPROFILE": "/"})
        assert code == 0, err

    def test_a_relative_project_folder_exits_2(self, tmp_path, home):
        code, out, err = _check(_draft(tmp_path), "project", home)
        assert code == 2 and out == "" and "--project-dir" in json.loads(err)["message"]

    @pytest.mark.parametrize("text", ["~/.skf/foo2/x.md", "$HOME/.skf/foo-old", "${HOME}/.skf/foo.bak",
                                      "%USERPROFILE%\\.skf\\foo2"])
    def test_a_folder_written_through_home_ends_at_a_whole_name(self, tmp_path, home, text):
        """Seen below ~/.skf alone: any other path through ~ names the home folder."""
        project = str(home / ".skf" / "foo")
        code, _, err = _check(_draft(tmp_path, rest=f"\n- `{text}`\n"), project, home)
        assert code == 0, err
        named = re.sub(r"foo(2|-old|\.bak)", "foo", text)
        code, _, err = _check(_draft(tmp_path, rest=f"\n- `{named}`\n"), project, home)
        assert code == 2 and "the project's folder" in json.loads(err)["message"]

    # ------------------------------------------------ a folder in quoted output

    @pytest.fixture
    def posix(self, monkeypatch):
        """The helper as it runs on Linux and macOS, with the home folder /home/someone."""
        import posixpath
        module = _mod()
        monkeypatch.setattr(module, "_IS_WINDOWS", False)
        monkeypatch.setattr(module.os.path, "isabs", posixpath.isabs)
        monkeypatch.setattr(module.os.path, "realpath", lambda path, **_: posixpath.normpath(str(path)))
        monkeypatch.setattr(module.Path, "home", staticmethod(lambda: "/home/someone"))
        return module

    @pytest.mark.parametrize("quoted", QUOTED.values(), ids=QUOTED)
    @pytest.mark.parametrize("project", ["/work/project", "/srv/ren\u00e9/\u00e9t\u00e9 \U0001f642",
                                         "/srv/rene\u0301/e\u0301te\u0301", "/srv/\uac01/proj", "/srv/it's/\"mine\""],
                             ids=["ascii", "accents-and-emoji", "given-decomposed", "hangul", "quotes"])
    def test_a_folder_in_quoted_output_is_found(self, tmp_path, posix, project, quoted):
        """Most of SKF's helpers print JSON with each letter beyond ASCII as \\uXXXX, a quoted error message holds its
        line breaks as \\n, and copied terminal output holds colour codes."""
        with pytest.raises(posix.UsageError, match="line .* holds the project's folder"):
            posix.check_draft(_draft(tmp_path, rest=f"\n- {quoted(project)}\n"), project)
        with pytest.raises(posix.UsageError, match="the title holds the project's folder"):
            posix.check_draft(_draft(tmp_path), project, quoted(project))

    @pytest.mark.parametrize("which", ["project", "home"])
    def test_a_helpers_own_error_is_refused_in_a_draft(self, tmp_path, home, which):
        """End to end: the error a helper prints for a folder with an accent, quoted in a draft."""
        folder = tmp_path / "ren\u00e9" / "work"
        _, _, printed = _check(folder / "missing.md", PROJECT, home)
        assert "ren\\u00e9" in printed and "ren\u00e9" not in printed
        body = _draft(tmp_path, rest=f"\n{printed}")
        assert _check(body, PROJECT, home)[0] == 0
        code, _, err = _check(body, str(folder), home) if which == "project" else _check(body, PROJECT, folder)
        label = "the project's folder" if which == "project" else "the home folder"
        assert code == 2 and f"holds {label}" in json.loads(err)["message"]

    @pytest.mark.parametrize("text", ["/srv/ren\\xe9/x", "'/srv/ren\\xE9'", "/srv/ren\\u00e9/x",
                                      "'it\\'s\\b/srv/ren\\xe9'", "x\\f/srv/ren\u00e9", "\\r/srv/ren\u00e9"],
                             ids=["python-code", "python-string", "some-letters", "quote", "form-feed", "return"])
    def test_a_folder_with_single_codes_is_found(self, tmp_path, posix, text):
        """A code for one letter only, and the escapes Python writes."""
        with pytest.raises(posix.UsageError, match="holds the project's folder"):
            posix.check_draft(_draft(tmp_path, rest=f"\n- {text}\n"), "/srv/ren\u00e9")

    @pytest.mark.parametrize("code", ["\\U0001f642", "\\U0001F642", "\\ud83d\\ude42", "\\uD83D\\uDE42", "\\xf0\\x9f\\x99\\x82"])
    def test_an_emoji_is_found_as_each_of_its_codes(self, tmp_path, posix, code):
        with pytest.raises(posix.UsageError, match="holds the project's folder"):
            posix.check_draft(_draft(tmp_path, rest=f"\n- /srv/{code}/x\n"), "/srv/\U0001f642")

    @pytest.mark.parametrize("text", [json.dumps("/srv/ren\u00e92/x"), json.dumps("/srv/ren\u00e8/x"), "/srv/rene/x",
                                      json.dumps("/mnt/srv/ren\u00e9/x"), "\\/mnt\\/srv\\/ren\\u00e9", "failed\\nren\\u00e9",
                                      json.dumps("$HOME/.skf/health-check-seen.json"), "\\ud83d /srv", "[31m/srv[0m"],
                             ids=["longer-name", "another-letter", "no-accent", "inside-another-path", "escaped-slashes",
                                  "a-name-alone", "seen-cache", "half-a-pair", "above"])
    def test_another_folder_in_quoted_output_is_no_match(self, tmp_path, posix, text):
        assert posix.check_draft(_draft(tmp_path, rest=f"\n- {text}\n"), "/srv/ren\u00e9") == {"clean": True}

    @pytest.mark.parametrize("home, text", [
        ("/home/john_doe", "/home/john\\_doe/x.md"), ("/home/john_doe", "see /home/john\\_doe."),
        ("/home/john-doe", "/home/john\\-doe"), ("/home/john.doe", "/home/john\\.doe/x"),
        ("/home/_john_", "/home/\\_john\\_/x"), ("/home/john_doe", "\\home\\john\\_doe\\x"),
        ("/home/John Doe", "/home/John\\ Doe/x"), ("/home/J (Doe)", "/home/J\\ \\(Doe\\)/x"),
        ("/home/it's", "/home/it\\'s/x"), ("/home/a+b", "/home/a\\+b/x"), ("/home/a@b,c&d", "/home/a\\@b\\,c\\&d"), ("/home/john_doe", json.dumps("/home/john\\_doe/x")),
        ("/home/john_doe", _nested("/home/john\\_doe/x", 2)), ("/home/ren\u00e9_d", json.dumps("/home/ren\u00e9\\_d")),
        ("/home/john_doe", "\\/home\\/john\\_doe"), ("/home/my_name", "file:///home/my\\_name/a%20b"),
        ("/home/a b_c", "file:///home/a%20b\\_c/x"), ("/home/john_doe", "\\~/x.md"), ("/home/john_doe", "\\$HOME/x.md")],
        ids=["markdown", "sentence-end", "hyphen", "period", "both-ends", "windows-separators", "shell-blank",
             "shell-brackets", "shell-quote", "plus", "other-signs", "json", "json-in-json", "json-accent", "escaped-slashes", "address",
             "address-with-codes", "tilde", "variable"])
    def test_a_folder_with_a_backslash_before_a_sign_is_found(self, tmp_path, posix, monkeypatch, home, text):
        """Markdown writes john\\_doe for john_doe, and a shell John\\ Doe."""
        monkeypatch.setattr(posix.Path, "home", staticmethod(lambda: home))
        with pytest.raises(posix.UsageError, match="line .* holds the home folder"):
            posix.check_draft(_draft(tmp_path, rest=f"\n- {text}\n"), "/work/project")
        with pytest.raises(posix.UsageError, match="the title holds the home folder"):
            posix.check_draft(_draft(tmp_path), "/work/project", text)

    @pytest.mark.parametrize("text", ["/home/john\\_does/x", "/home/john\\_doe\\_2", "/home/john\\_doe.bak", "/srv/home/john\\_doe",
                                      "john\\_doe", "/home/john\\doe/x", "/home/john\\/_doe", "\\$HOME/.skf/x", "\\~/.skf/x",
                                      "a YAML null (\\~)", "https://example.com/home/john\\_doe"])
    def test_another_folder_with_a_backslash_before_a_sign_is_no_match(self, tmp_path, posix, monkeypatch, text):
        monkeypatch.setattr(posix.Path, "home", staticmethod(lambda: "/home/john_doe"))
        assert posix.check_draft(_draft(tmp_path, rest=f"\n- {text}\n"), "/work/project") == {"clean": True}

    @pytest.mark.parametrize("project, text", [
        ("/srv/my work/proj", "file:///srv/my%20work/proj/x.md"), ("/srv/ren\u00e9", "file:///srv/ren%C3%A9/x.md"),
        ("/srv/my work/proj", "vscode://file/srv/my%20work/proj/x.md:3"), ("/srv/proj", "vscode://file/srv/proj"),
        ("/srv/proj", "\\\\wsl.localhost\\Debian\\srv\\proj\\x.md"), ("/srv/proj", "//wsl$/Ubuntu-24.04/srv/proj"),
        ("/srv/proj", json.dumps("\\\\wsl$\\Debian\\srv\\proj")), ("/srv/proj", "file://wsl.localhost/Debian/srv/proj/x.md"),
        ("/mnt/d/work/proj", "D:\\work\\proj\\x.md"), ("/cygdrive/d/work/proj", "d:/work/proj"),
        ("/mnt/d/work/proj", "file:///D%3A/work/proj"),
        ("/srv/my work/proj", '{"uri": "file:\\/\\/\\/srv\\/my%20work\\/proj"}'),
        ("/srv/my work/proj", "file:///srv/my%20\x1b[1mwork/proj"),
        ("/srv/my work", '{"page":"https://example.com/a","file":"file:///srv/my%20work/x.md"}'),
        ("/srv/my work", "[page](https://example.com/a),[file](file:///srv/my%20work/x.md)"),
        ("/srv/my work", '{"page":"https://example.com/a","at":"/srv/my%20work/x.md"}'),
        ("/srv/proj", "https://example.com/open?url=vscode%3A%2F%2Ffile%2Fsrv%2Fproj"),
        ("/srv/proj", "http://localhost:3000/open?file=%2Fsrv%2Fproj%2Fx.md"),
        ("/srv/proj", "https://example.com/a#%2Fsrv%2Fproj"),
        ("/srv/my work", "[![badge](https://example.com/b.svg)](/srv/my%20work/x.md)"),
        ("/srv/my work", "[docs](https://example.com/docs)[notes](/srv/my%20work/x.md)"),
        ("/srv/my work", '{"msg": "see https://example.com/docs\\n/srv/my%20work/x.md"}'),
        ("/srv/my work", "https://example.com/a,/srv/my%20work/x.md"),
        ("/srv/my work", "https://example.com/a;/srv/my%20work/x.md"),
        ("/srv/my work", "{'page':'https://example.com/a','at':'/srv/my%20work/x.md'}"),
        ("/srv/my work", "|https://example.com/a|/srv/my%20work/x.md|"),
        ("/srv/my work", "`https://example.com/a`:`/srv/my%20work/x.md`"),
        ("/srv/my work", "<https://example.com/a>(/srv/my%20work/x.md)"),
        ("/srv/my work", "https://example.com/a</srv/my%20work/x.md>"),
        ("/srv/my work", "https://example.com/a,file:///srv/my%20work/x.md")],
        ids=["blank", "accent", "editor", "editor-plain", "share", "share-old-name", "share-json", "share-address",
             "mounted-by-drive", "cygwin-by-drive", "mounted-address", "escaped-json", "colour-code", "page-before-in-json",
             "page-right-before", "plain-folder-after-a-page", "link-in-a-query", "folder-in-a-query",
             "folder-in-a-fragment", "badge", "two-links", "written-line-break", "comma", "semicolon", "python-dict",
             "table-row", "two-code-spans", "angle-brackets", "target-in-angle-brackets", "next-address"])
    def test_a_folder_in_an_address_or_as_windows_reaches_it_is_found(self, tmp_path, posix, project, text):
        with pytest.raises(posix.UsageError, match="holds the project's folder"):
            posix.check_draft(_draft(tmp_path, rest=f"\n- {text}\n"), project)

    @pytest.mark.parametrize("project, text", [
        ("/srv/my work", "file:///srv/my%20workshop/x.md"), ("/srv/proj", "https://example.com/srv/proj"),
        ("/srv/proj", "vscode://file/data/srv/proj"), ("/srv/proj", "\\\\server\\share\\srv\\proj"),
        ("/srv/proj", "\\\\wsl$\\Debian\\home\\srv\\proj"), ("/mnt/d/work/proj", "E:\\work\\proj"),
        ("/mnt/d", "D:\\other"), ("/mnt/data/proj", "D:\\proj"), ("/srv/proj", "100% of srv, 50%20"),
        ("/app", "https://example.com/blob/main/%5Bslug%5D/app/page.tsx"), ("/srv/proj", "<http://example.com/a%20/srv/proj>"),
        ("/app", '{"page": "HTTPS:\\/\\/example.com\\/%5Bslug%5D\\/app\\/x"}'),
        ("/app", "https://web.example.com/2026/https://example.com/%28group%29/app/x"), ("/srv/proj", "profile/srv/proj"),
        ("/app", "https://example.com/w:/%5Bslug%5D/app/x"), ("/srv/my work", "/srv/my+work/a%20b"), ("/x/mnt/d/work", "D:\\work"),
        ("/app", "https://example.com/(group),a;b/%5Bslug%5D/app/x"), ("/app", "[page](https://example.com/%5Bslug%5D/app/x)")],
        ids=["longer-name", "web-page", "inside-another-path", "another-share", "deeper-in-the-share", "another-drive",
             "a-whole-drive", "no-drive", "percent", "page-with-codes", "page-with-a-coded-blank", "page-in-json",
             "page-in-a-page", "name-that-ends-in-file", "page-with-a-colon", "plus", "mounted-deeper",
             "page-with-marks", "page-in-a-link"])
    def test_another_folder_in_an_address_is_no_match(self, tmp_path, posix, project, text):
        assert posix.check_draft(_draft(tmp_path, rest=f"\n- {text}\n"), project) == {"clean": True}

    @pytest.mark.parametrize("project, text", [("/work/cafe", "/work/cafe\u0301/x"), ("/work/[1m", "/work/[1m/x"),
                                               ("/work/a\\nb", "/work/a\\nb/x"), ("/work/\u212b", "/work/\u212b/x"),
                                               ("/work/cafe\u0301", "/work/cafe\u0301\u0323/x")],
                             ids=["mark-after-the-name", "colour-code", "line-break", "two-ways-to-one-letter",
                                  "second-mark-after-the-name"])
    def test_a_line_is_also_read_as_it_is_written(self, tmp_path, posix, project, text):
        """What the check found before it undid any escape, it still finds."""
        with pytest.raises(posix.UsageError, match="holds the project's folder"):
            posix.check_draft(_draft(tmp_path, rest=f"\n- {text}\n"), project)

    @pytest.mark.parametrize("form", ["NFC", "NFD"])
    def test_a_project_and_a_home_in_two_forms_of_one_name_meet(self, posix, form):
        """macOS may hand over one path in one piece and the other as letters and marks."""
        home, project = "/home/ren\u00e9", "/home/ren\u00e9/.skf/\u00e9t\u00e9"
        other = "NFD" if form == "NFC" else "NFC"
        pattern = posix._folder_re(unicodedata.normalize(form, project), home=unicodedata.normalize(other, home))
        assert any(map(pattern.search, posix._readings("`~/.skf/e\u0301t\\u00e9/x`")))

    @pytest.mark.parametrize("piece", ["\\", "\\u", "\\u00e9", "\\\\u00e9", "\x1b", "\x1b[", "\x1b[1", "[1;", "\\x1b[31m",
                                       "/srv/\\u00e9t", "a\u0301\u0316", "\\/srv", "\\_", "\\\\ "], ids=ascii)
    def test_a_long_line_of_escapes_is_read_in_linear_time(self, cpu_growth, posix, piece):
        pattern = posix._folder_re("/srv/\u00e9t\u00e9", home="/home/someone")

        def found(line):
            return [bool(pattern.search(reading)) for reading in posix._readings(line)]

        assert cpu_growth(found, piece * (1_000 // len(piece)), piece * (8_000 // len(piece))) < 24
        assert not any(found(piece * (50_000 // len(piece))))

    # ------------------------------------------------ Windows, run on any system

    @pytest.fixture(params=["3.11 and 3.12", "3.13 and later"])
    def windows(self, request, monkeypatch, home):
        """The helper as each Python runs it on Windows: 3.11 and 3.12 take a path with a root and no drive as
        absolute, 3.13 and later do not. realpath reads such a path on the current drive, D:, and follows one link,
        D:/ln to D:/real."""
        with_drive = re.compile(r"[A-Za-z]:[\\/]|[\\/]{2}").match
        rooted = re.compile(r"(?:[A-Za-z]:)?[\\/]").match
        isabs = rooted if request.param.startswith("3.11") else with_drive
        module = _mod()
        monkeypatch.setattr(module, "_IS_WINDOWS", True)
        monkeypatch.setattr(module.os.path, "isabs", lambda path: bool(isabs(str(path))))
        monkeypatch.setattr(module.os.path, "realpath", _windows_realpath({"D:\\ln": "D:\\real"}))
        monkeypatch.setattr(module.Path, "home", staticmethod(lambda: "C:\\Users\\someone"))
        return module

    def test_ntpath_tells_the_two_pythons_apart(self):
        """What the fixture stands for, on the Python this runs on."""
        import ntpath
        assert ntpath.isabs("/d/work/proj") is (sys.version_info < (3, 13))
        assert ntpath.isabs("D:/work/proj") and ntpath.isabs("\\\\server\\share\\proj")

    @pytest.mark.parametrize("project", ["/d/work/proj", "/D/work/proj/", "D:\\work\\proj", "D:/work/proj"])
    @pytest.mark.parametrize("text", ["D:\\work\\proj\\x.md", "D:/work/proj/x.md", "d:/Work/proj", "/d/work/proj/x.md",
                                      "file:///D:/work/proj/x.md", "\\d\\work\\proj\\x.md",
                                      "D:\\d\\work\\proj\\x.md", "D:/d/work/proj",
                                      '{"path": "D:\\\\work\\\\proj\\\\x.md"}', "\\\\d\\\\work\\\\proj", "D:\\work/proj",
                                      "D:/work\\proj", "D://work//proj", "D:///work///proj",
                                      "D:\\\\\\\\work\\\\\\\\proj"])
    def test_a_windows_project_is_found_in_every_form(self, tmp_path, windows, project, text):
        """Git Bash hands over /d/work/proj for D:\\work\\proj, and prints it so in the output a draft may quote. SKF's
        other helpers take that path as it is, so Python prints it as \\d\\work\\proj or, resolved, D:\\d\\work\\proj;
        their JSON doubles each backslash."""
        body = _draft(tmp_path, rest=f"\n- `{text}`\n")
        with pytest.raises(windows.UsageError, match="holds the project's folder"):
            windows.check_draft(body, project)

    @pytest.mark.parametrize("project", ["/d/work/proj", "D:\\work\\proj"])
    @pytest.mark.parametrize("text", ["/mnt/d/work/proj/x.md", "/cygdrive/D/work/proj", "\\mnt\\d\\work\\proj",
                                      "file:///D%3A/work/proj/x.md", "file:///d%3a/work/proj", "vscode://file/D:/work/proj/x.md:3",
                                      "vscode://file/d%3A/work/proj", "file:///mnt/d/work/proj"])
    def test_a_windows_project_is_found_where_wsl_or_an_address_names_it(self, tmp_path, windows, project, text):
        with pytest.raises(windows.UsageError, match="holds the project's folder"):
            windows.check_draft(_draft(tmp_path, rest=f"\n- `{text}`\n"), project)

    @pytest.mark.parametrize("text", ["/mnt/e/work/proj", "/media/d/work/proj", "/mnt/d/work/project", "/srv/mnt/d/work/proj",
                                      "/mnt/d/work", "file:///E%3A/work/proj", "/mntd/work/proj",
                                      "https://example.com/%5Bslug%5D/d/work/proj",
                                      '{"page": "https:\\/\\/example.com\\/%5Bslug%5D\\/d\\/work\\/proj"}'])
    def test_another_mounted_folder_is_no_match(self, tmp_path, windows, text):
        assert windows.check_draft(_draft(tmp_path, rest=f"\n- `{text}`\n"), "/d/work/proj") == {"clean": True}

    def test_a_windows_home_is_found_where_wsl_mounts_it(self, tmp_path, windows):
        with pytest.raises(windows.UsageError, match="holds the home folder"):
            windows.check_draft(_draft(tmp_path, rest="\n- `/mnt/c/Users/someone/notes.md`\n"), "/d/work/proj")

    @pytest.mark.parametrize("escape", "bfnrt")
    def test_a_windows_folder_after_a_written_break_is_found_with_its_own_backslashes(self, tmp_path, windows, escape):
        """Written by hand, not by JSON: the path's \\n and \\t are no escapes, the one before it is."""
        with pytest.raises(windows.UsageError, match="holds the project's folder"):
            windows.check_draft(_draft(tmp_path, rest=f"\n- failed\\{escape}D:\\new\\temp\\x.md\n"), "D:\\new\\temp")

    @pytest.mark.parametrize("quoted", [json.dumps, lambda path: f"failed\x1b[31m{path}\x1b[0m"], ids=["json", "colour"])
    def test_a_windows_folder_named_like_a_code_is_found(self, tmp_path, windows, quoted):
        """D:\\xad holds a code of Python's, and is a folder: undoing it would lose the path."""
        project = "D:\\xad\\\u00e9t\u00e9"
        with pytest.raises(windows.UsageError, match="holds the project's folder"):
            windows.check_draft(_draft(tmp_path, rest=f"\n- {quoted(project)}\n"), project)

    @pytest.mark.parametrize("project", ["/d/ln/proj", "D:\\ln\\proj"])
    @pytest.mark.parametrize("text", ["D:\\real\\proj\\x.md", "/d/real/proj", "D:\\ln\\proj", "/d/ln/proj"])
    def test_a_windows_project_behind_a_link_is_found_by_both_its_names(self, tmp_path, windows, project, text):
        with pytest.raises(windows.UsageError, match="holds the project's folder"):
            windows.check_draft(_draft(tmp_path, rest=f"\n- `{text}`\n"), project)

    def test_a_git_bash_project_is_found_where_python_resolves_it_unconverted(self, tmp_path, windows, monkeypatch):
        """A folder D:\\d may exist, and be a link: a helper that resolved /d/work/proj itself prints that target."""
        monkeypatch.setattr(windows.os.path, "realpath", _windows_realpath({"D:\\d": "E:\\disk"}))
        with pytest.raises(windows.UsageError, match="holds the project's folder"):
            windows.check_draft(_draft(tmp_path, rest="\n- `E:\\disk\\work\\proj\\x.md`\n"), "/d/work/proj")

    @pytest.mark.parametrize("text", ["/c/Users/someone/notes.md", "C:\\Users\\someone\\notes.md", "~/notes.md",
                                      "\\c\\Users\\someone\\notes.md", "C:\\\\Users\\\\someone\\\\notes.md"])
    def test_a_windows_home_is_found_in_every_form(self, tmp_path, windows, text):
        body = _draft(tmp_path, rest=f"\n- `{text}`\n")
        with pytest.raises(windows.UsageError, match="holds the home folder"):
            windows.check_draft(body, "/d/work/proj")

    @pytest.mark.parametrize("home, text", [
        ("C:\\Users\\john_doe", "C:\\Users\\john\\_doe\\x.md"), ("C:\\Users\\john_doe", "c:/users/John\\_Doe/x.md"),
        ("C:\\Users\\john_doe", "C:\\\\Users\\\\john\\_doe"), ("C:\\Users\\john_doe", "/c/Users/john\\_doe"),
        ("C:\\Users\\_john", "C:\\Users\\_john\\x"), ("C:\\Users\\_john", "C:\\\\Users\\\\\\_john"),
        ("C:\\Users\\John Doe", "/c/Users/John\\ Doe/x"), ("C:\\Users\\John Doe", "C:\\Users\\John\\ Doe"),
        ("C:\\Users\\_ren\u00e9", "C:\\Users\\_ren\\xe9\\x"), ("\\\\srv\\john_doe", "\\\\srv\\john\\_doe\\x")],
        ids=["backslashes", "slashes-another-case", "doubled", "git-bash", "a-separator-before-a-sign", "all-escaped",
             "shell-blank", "blank-with-backslashes", "a-separator-before-a-sign-and-a-code",
             "share"])
    def test_a_windows_home_with_a_backslash_before_a_sign_is_found(self, tmp_path, windows, monkeypatch, home, text):
        monkeypatch.setattr(windows.Path, "home", staticmethod(lambda: home))
        with pytest.raises(windows.UsageError, match="holds the home folder"):
            windows.check_draft(_draft(tmp_path, rest=f"\n- {text}\n"), "/d/work/proj")

    @pytest.mark.parametrize("quoted", QUOTED.values(), ids=QUOTED)
    @pytest.mark.parametrize("project", WINDOWS_ACCENTS.values(), ids=WINDOWS_ACCENTS)
    @pytest.mark.parametrize("written", WINDOWS_ACCENTS.values(), ids=[f"as-{form}" for form in WINDOWS_ACCENTS])
    def test_a_windows_folder_in_quoted_output_is_found(self, tmp_path, windows, project, written, quoted):
        """A separator and a letter's code both start with a backslash, and \\new with a line break's escape."""
        with pytest.raises(windows.UsageError, match="holds the project's folder"):
            windows.check_draft(_draft(tmp_path, rest=f"\n- {quoted(written)}\n"), project)

    @pytest.mark.parametrize("text", ["~/code/proj/x.md", "%USERPROFILE%\\code\\proj", "$HOME\\\\code\\\\proj",
                                      "\\c\\Users\\someone\\code\\proj\\x.md"])
    @pytest.mark.parametrize("project", ["/c/Users/someone/code/proj", "C:\\Users\\someone\\code\\proj"])
    def test_a_windows_project_below_home_is_found_through_home(self, tmp_path, windows, text, project):
        with pytest.raises(windows.UsageError, match="holds the project's folder"):
            windows.check_draft(_draft(tmp_path, rest=f"\n- `{text}`\n"), project)

    @pytest.mark.parametrize("text", ["/d/work/project/x.md", "D:/work/proj2", "/e/work/proj", "E:\\work\\proj",
                                      "https://example.com/d/work/proj", "/d/work", "\\d\\work\\proj2",
                                      "D:\\\\work\\\\proj-old", "D:\\d\\work", "src/d/work/proj", "D:/workproj", "/d/workproj"])
    def test_another_windows_folder_is_no_match(self, tmp_path, windows, text):
        assert windows.check_draft(_draft(tmp_path, rest=f"\n- `{text}`\n"), "/d/work/proj") == {"clean": True}

    @pytest.mark.parametrize("project", ["/work/proj", "\\work\\proj", "/tmp/proj", "D:work", "proj"])
    def test_a_windows_project_with_no_drive_is_refused_on_every_python(self, tmp_path, windows, project):
        """Git Bash mounts /tmp on a folder elsewhere, so the path does not tell which folder a draft may name: the
        draft stays unchecked and is queued, never posted, as Python 3.13 and later already had it."""
        with pytest.raises(windows.UsageError, match="--project-dir must be the project's absolute path, with its drive"):
            windows.check_draft(_draft(tmp_path), project)

    def test_a_windows_share_or_a_drives_root_is_taken(self, tmp_path, windows):
        """A share starts with two separators, so /server/share/proj is another folder. A drive's root names nothing,
        but /d is also a folder's name to Python, and Python 3.11 refused it."""
        share = "\\\\server\\share\\proj"
        for text in ("//server/share/proj/x.md", share, json.dumps(share)):
            with pytest.raises(windows.UsageError, match="holds the project's folder"):
                windows.check_draft(_draft(tmp_path, rest=f"\n- `{text}`\n"), share)
        other = _draft(tmp_path, rest="\n- `/server/share/proj/x.md`\n")
        assert windows.check_draft(other, share) == {"clean": True}
        for root in ("/d", "/d/", "D:\\"):
            assert windows.check_draft(_draft(tmp_path), root) == {"clean": True}
        named = _draft(tmp_path, rest="\n- `/d/x.md`\n")
        assert windows.check_draft(named, "D:\\") == {"clean": True}
        for text in ("/d/x.md", "\\d\\x.md", "\\\\d\\\\x.md", "D:\\d\\x.md"):
            with pytest.raises(windows.UsageError, match="holds the project's folder"):
                windows.check_draft(_draft(tmp_path, rest=f"\n- `{text}`\n"), "/d")

    @pytest.mark.skipif(os.name == "nt", reason="on Windows /d/work/proj is a folder of drive D")
    def test_a_posix_folder_of_one_letter_is_no_drive(self, tmp_path, home):
        for text, code in (("/d/work/proj/x.md", 2), ("D:/work/proj/x.md", 0)):
            assert _check(_draft(tmp_path, rest=f"\n- `{text}`\n"), "/d/work/proj", home)[0] == code, text

    @pytest.mark.parametrize("text", ["/work//proj", "//work/proj", "/work\\proj", "\\\\work\\\\proj"])
    def test_doubled_or_mixed_separators_match_on_windows_alone(self, monkeypatch, text):
        monkeypatch.setattr(_mod(), "_IS_WINDOWS", False)
        assert not _mod()._folder_re("/work/proj").search(text)
        assert all(_mod()._folder_re("/work/proj").search(form) for form in ("/work/proj/x", "\\work\\proj"))

    def test_a_long_run_of_separators_is_read_in_one_pass(self, monkeypatch):
        monkeypatch.setattr(_mod(), "_IS_WINDOWS", True)
        pattern = _mod()._folder_re("/d/work/proj", "\\\\server\\share")
        start = time.monotonic()
        assert not pattern.search("/" * 200_000 + " D:" + "\\" * 200_000)
        assert time.monotonic() - start < 5

    def test_a_folder_given_with_mixed_separators_still_matches_as_given(self):
        pattern = _mod()._folder_re("C:\\work/proj")
        assert all(pattern.search(text) for text in ("C:\\work/proj/x", "C:/work/proj/x", "C:\\work\\proj\\x"))

    def test_a_draft_that_cannot_be_read_exits_1(self, tmp_path, home):
        code, out, err = _check(tmp_path / "bodies" / "missing.md", PROJECT, home)
        assert code == 1 and out == "" and "--body-file" in json.loads(err)["message"]

    def test_the_steps_call_checks_the_draft_it_wrote(self, tmp_path, home):
        (line,) = _step_calls("check-draft")
        project = tmp_path / "project"
        draft = _draft(tmp_path, rest=f"\n- `{project}/_bmad/skf/skf-test-skill/references/report.md:1`\n")
        words = shlex.split(line.replace("{seenCacheHelper}", "HELPER").replace("{draft_path}", str(draft))
                            .replace("{project-root}", str(project)).replace("{title}", TITLE_PREFIX + DESCRIPTION))
        assert words[:3] == ["uv", "run", "HELPER"]
        code, _, err = _cli(*words[3:], env=_home_env(home))
        assert code == 2 and "the project's folder" in json.loads(err)["message"]
        draft.write_text(SAMPLE_HEADER + "\n- `src/skf-test-skill/references/report.md:1`\n", encoding="utf-8")
        code, out, err = _cli(*words[3:], env=_home_env(home))
        assert code == 0 and json.loads(out) == {"clean": True}, err


# --------------------------------------------------------------------------
# The helper's shape
# --------------------------------------------------------------------------


def test_the_helper_is_a_stdlib_script_with_a_parser():
    text = HELPER.read_text(encoding="utf-8")
    assert text.startswith("# /// script\n# requires-python = \">=3.11\"\n# dependencies = []\n# ///\n")
    parser = _mod()._build_parser()
    for argv in (_fingerprint_args(), _stdin_args(), ["lookup", "--fp", FP_A, "--legacy-fp", LEGACY],
                 ["lookup", "--fp", FP_A, "--legacy-fp", LEGACY, "--repo", HEALTH_CHECK_REPO],
                 ["record", "--fp", FP_A, "--action", "created", "--issue-url", URL, "--date", DAY, "--regression"],
                 ["record", "--fp", FP_A, "--action", "resolved", "--issue-url", "", "--date", DAY], ["version"],
                 ["queue", "--queue-dir", "q", "--body-file", "b.md", "--title", "t", "--repo", HEALTH_CHECK_REPO],
                 ["settings", "--project-root", "/work/project"],
                 ["check-draft", "--body-file", "b.md", "--project-dir", "/work/project"],
                 ["check-draft", "--body-file", "b.md", "--title", "t", "--project-dir", "/work/project"]):
        parser.parse_args(argv)


def test_the_helper_finds_files_from_its_own_place_never_the_project():
    """{project-root} is the user's project: the module root is the helper's own folder, the shared health check is
    in its shared/ folder and the workflows sit beside the record. Only `settings --project-root` names the project,
    to read its config through preflight."""
    text = HELPER.read_text(encoding="utf-8")
    assert "OWN_STEP_PATHS = tuple(HERE / OWN_FOLDER / name for name in OWN_FILES)" in text
    assert 'beside = here.parent.parent / workflow / "references"' in text
    body = text.split('"""', 2)[2]
    assert "{project-root}" not in body
    assert [line.strip() for line in body.splitlines() if "project-root" in line] == [
        'p_settings.add_argument("--project-root", required=True, dest="project_root",']
    assert "getcwd" not in text and "Path.cwd" not in text


def test_fingerprint_record_and_queue_run_no_gh(tmp_path, no_gh, monkeypatch):
    _mod().fingerprint(key="shared-text", **SAMPLE)
    _mod().record(FP_A, "created", URL, DAY, False, tmp_path / "seen.json")
    tree = _mod()._load(_mod().SOURCE_TREE_HELPER)
    monkeypatch.setattr(tree, "_run", _must_not_run)
    _mod().queue(tmp_path / "q", _draft(tmp_path), TITLE_PREFIX + DESCRIPTION, HEALTH_CHECK_REPO)
    assert no_gh == []
