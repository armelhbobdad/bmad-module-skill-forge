#!/usr/bin/env python3
"""Tests for campaign-validate-pins.py.

Validates the campaign pin validation wrapper that reads state + brief
YAML files and delegates per-skill validation to the shared
skf-validate-pins.py module.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import io
from unittest.mock import patch

import pytest
import yaml

SCRIPT_PATH = (
    Path(__file__).parents[2]
    / "skills"
    / "skf-campaign"
    / "scripts"
    / "campaign-validate-pins.py"
)

spec = importlib.util.spec_from_file_location("campaign_validate_pins", SCRIPT_PATH)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


# --------------------------------------------------------------------------
# Fixtures
# --------------------------------------------------------------------------

def _make_state(skills):
    return {
        "campaign": {
            "name": "test-campaign",
            "started_at": "2026-01-01T00:00:00+00:00",
            "last_updated": "2026-01-01T00:00:00+00:00",
            "current_stage": 1,
            "quality_gate": {
                "hard": "zero-critical-high",
                "soft_target": 90,
                "soft_fallback": 80,
            },
            "health_findings_queue": "local",
        },
        "skills": skills,
        "dependency_graph": {
            "execution_order": [],
            "circular_deps_detected": False,
        },
    }


def _make_brief(targets):
    return {
        "campaign_name": "test-campaign",
        "created_at": "2026-01-01T00:00:00+00:00",
        "targets": targets,
        "quality_gate": {
            "hard": "zero-critical-high",
            "soft_target": 90,
            "soft_fallback": 80,
        },
        "health_findings_queue": "local",
        "notes": "",
    }


def _make_skill(name, pin=None, tier="A"):
    return {
        "name": name,
        "status": "pending",
        "depends_on": [],
        "tier": tier,
        "pin": pin,
        "brief_path": None,
        "skill_path": None,
        "quality_score": None,
        "workarounds_applied": [],
        "started_at": None,
        "completed_at": None,
        "commit_sha": None,
    }


def _make_target(name, repo_url, pin=None, tier="A"):
    return {
        "name": name,
        "repo_url": repo_url,
        "tier": tier,
        "pin": pin,
        "depends_on": [],
    }


def _write_yaml(path: Path, data):
    with open(path, "w", encoding="utf-8") as f:
        yaml.dump(data, f, default_flow_style=False)


# --------------------------------------------------------------------------
# Test: all skills with valid tags
# --------------------------------------------------------------------------

class TestAllValid:
    def test_all_valid_exit_0(self, tmp_path):
        state = _make_state([
            _make_skill("skill-a", pin="v1.0.0"),
            _make_skill("skill-b", pin="v2.0.0"),
        ])
        brief = _make_brief([
            _make_target("skill-a", "https://github.com/org/skill-a"),
            _make_target("skill-b", "https://github.com/org/skill-b"),
        ])
        state_file = tmp_path / "state.yaml"
        brief_file = tmp_path / "brief.yaml"
        _write_yaml(state_file, state)
        _write_yaml(brief_file, brief)

        def mock_validate(repo_url, pin=None, **kwargs):
            return {
                "status": "valid",
                "pin": pin,
                "resolved_ref": pin,
                "ref_type": "tag",
                "version": pin.lstrip("v") if pin else None,
                "suggestions": [],
            }

        captured = io.StringIO()
        with patch.object(mod, "_load_validate_pin", return_value=mock_validate):
            with patch("sys.stdout", captured):
                exit_code = mod.run(str(state_file), str(brief_file))

        assert exit_code == 0
        output = json.loads(captured.getvalue())
        assert output["all_valid"] is True
        assert output["invalid_count"] == 0
        assert len(output["results"]) == 2


# --------------------------------------------------------------------------
# Test: one skill with invalid pin
# --------------------------------------------------------------------------

class TestOneInvalid:
    def test_invalid_exit_1(self, tmp_path):
        state = _make_state([
            _make_skill("skill-a", pin="v99.0.0"),
        ])
        brief = _make_brief([
            _make_target("skill-a", "https://github.com/org/skill-a"),
        ])
        state_file = tmp_path / "state.yaml"
        brief_file = tmp_path / "brief.yaml"
        _write_yaml(state_file, state)
        _write_yaml(brief_file, brief)

        def mock_validate(repo_url, pin=None, **kwargs):
            return {
                "status": "invalid",
                "pin": pin,
                "resolved_ref": None,
                "ref_type": None,
                "version": None,
                "suggestions": ["v2.0.0", "v1.0.0"],
            }

        captured = io.StringIO()
        with patch.object(mod, "_load_validate_pin", return_value=mock_validate):
            with patch("sys.stdout", captured):
                exit_code = mod.run(str(state_file), str(brief_file))

        assert exit_code == 1
        output = json.loads(captured.getvalue())
        assert output["all_valid"] is False
        assert output["invalid_count"] == 1
        assert output["results"][0]["suggestions"] == ["v2.0.0", "v1.0.0"]


# --------------------------------------------------------------------------
# Test: skill with null pin → resolved
# --------------------------------------------------------------------------

class TestNullPinResolved:
    def test_resolved_exit_0(self, tmp_path):
        state = _make_state([
            _make_skill("skill-a", pin=None),
        ])
        brief = _make_brief([
            _make_target("skill-a", "https://github.com/org/skill-a"),
        ])
        state_file = tmp_path / "state.yaml"
        brief_file = tmp_path / "brief.yaml"
        _write_yaml(state_file, state)
        _write_yaml(brief_file, brief)

        def mock_validate(repo_url, pin=None, **kwargs):
            return {
                "status": "resolved",
                "pin": None,
                "resolved_ref": "v3.1.0",
                "ref_type": "tag",
                "version": "3.1.0",
                "suggestions": [],
            }

        captured = io.StringIO()
        with patch.object(mod, "_load_validate_pin", return_value=mock_validate):
            with patch("sys.stdout", captured):
                exit_code = mod.run(str(state_file), str(brief_file))

        assert exit_code == 0
        output = json.loads(captured.getvalue())
        assert output["results"][0]["status"] == "resolved"
        assert output["results"][0]["resolved_ref"] == "v3.1.0"
        assert output["resolved_count"] == 1


# --------------------------------------------------------------------------
# Test: mixed valid + invalid + null
# --------------------------------------------------------------------------

class TestMixed:
    def test_mixed_exit_1(self, tmp_path):
        state = _make_state([
            _make_skill("valid-skill", pin="v1.0.0"),
            _make_skill("invalid-skill", pin="v99.0.0"),
            _make_skill("null-skill", pin=None),
        ])
        brief = _make_brief([
            _make_target("valid-skill", "https://github.com/org/valid"),
            _make_target("invalid-skill", "https://github.com/org/invalid"),
            _make_target("null-skill", "https://github.com/org/null-skill"),
        ])
        state_file = tmp_path / "state.yaml"
        brief_file = tmp_path / "brief.yaml"
        _write_yaml(state_file, state)
        _write_yaml(brief_file, brief)

        responses = {
            "https://github.com/org/valid": {
                "status": "valid", "pin": "v1.0.0", "resolved_ref": "v1.0.0",
                "ref_type": "tag", "version": "1.0.0", "suggestions": [],
            },
            "https://github.com/org/invalid": {
                "status": "invalid", "pin": "v99.0.0", "resolved_ref": None,
                "ref_type": None, "version": None, "suggestions": ["v2.0.0"],
            },
            "https://github.com/org/null-skill": {
                "status": "resolved", "pin": None, "resolved_ref": "v3.0.0",
                "ref_type": "tag", "version": "3.0.0", "suggestions": [],
            },
        }

        def mock_validate(repo_url, pin=None, **kwargs):
            return responses[repo_url]

        captured = io.StringIO()
        with patch.object(mod, "_load_validate_pin", return_value=mock_validate):
            with patch("sys.stdout", captured):
                exit_code = mod.run(str(state_file), str(brief_file))

        assert exit_code == 1
        output = json.loads(captured.getvalue())
        assert output["all_valid"] is False
        assert output["invalid_count"] == 1
        assert output["resolved_count"] == 1
        assert len(output["results"]) == 3


# --------------------------------------------------------------------------
# Test: missing state file → exit 2
# --------------------------------------------------------------------------

class TestMissingState:
    def test_missing_state_exit_2(self, tmp_path):
        brief = _make_brief([])
        brief_file = tmp_path / "brief.yaml"
        _write_yaml(brief_file, brief)

        captured_err = io.StringIO()
        captured_out = io.StringIO()
        with patch("sys.stderr", captured_err), patch("sys.stdout", captured_out):
            exit_code = mod.run(str(tmp_path / "nonexistent.yaml"), str(brief_file))

        assert exit_code == 2
        err_output = json.loads(captured_err.getvalue())
        assert err_output["code"] == "STATE_NOT_FOUND"


# --------------------------------------------------------------------------
# Test: missing brief file → exit 2
# --------------------------------------------------------------------------

class TestMissingBrief:
    def test_missing_brief_exit_2(self, tmp_path):
        state = _make_state([])
        state_file = tmp_path / "state.yaml"
        _write_yaml(state_file, state)

        captured_err = io.StringIO()
        captured_out = io.StringIO()
        with patch("sys.stderr", captured_err), patch("sys.stdout", captured_out):
            exit_code = mod.run(str(state_file), str(tmp_path / "nonexistent.yaml"))

        assert exit_code == 2
        err_output = json.loads(captured_err.getvalue())
        assert err_output["code"] == "BRIEF_NOT_FOUND"


# --------------------------------------------------------------------------
# Test: skill not found in brief → exit 2
# --------------------------------------------------------------------------

class TestSkillNotInBrief:
    def test_skill_not_in_brief_exit_2(self, tmp_path):
        state = _make_state([
            _make_skill("orphan-skill", pin="v1.0.0"),
        ])
        brief = _make_brief([
            _make_target("other-skill", "https://github.com/org/other"),
        ])
        state_file = tmp_path / "state.yaml"
        brief_file = tmp_path / "brief.yaml"
        _write_yaml(state_file, state)
        _write_yaml(brief_file, brief)

        def mock_validate(repo_url, pin=None, **kwargs):
            return {
                "status": "valid", "pin": pin, "resolved_ref": pin,
                "ref_type": "tag", "version": "1.0.0", "suggestions": [],
            }

        captured_err = io.StringIO()
        captured_out = io.StringIO()
        with patch.object(mod, "_load_validate_pin", return_value=mock_validate):
            with patch("sys.stderr", captured_err), patch("sys.stdout", captured_out):
                exit_code = mod.run(str(state_file), str(brief_file))

        assert exit_code == 2
        err_output = json.loads(captured_err.getvalue())
        assert err_output["code"] == "SKILL_NOT_IN_BRIEF"


# --------------------------------------------------------------------------
# Test: a brief target with no name or no repo_url -> exit 2, INVALID_BRIEF
# --------------------------------------------------------------------------

class TestMalformedBrief:
    @pytest.mark.parametrize(
        ("targets", "error"),
        [
            ([{"repo_url": "https://github.com/org/a"}], "Brief target 1 has no name"),
            ([{"name": "a"}], "Brief target 1 (a) has no repo_url"),
            ([{"name": "a", "repo_url": "  "}], "Brief target 1 (a) has no repo_url"),
            ([{"name": "a", "repo_url": "https://github.com/org/a"}, {}],
             "Brief target 2 has no name and no repo_url"),
            (["a"], "Brief target 1 is not a mapping"),
        ],
        ids=["no-name", "no-repo-url", "blank-repo-url", "second-target-empty", "not-a-mapping"],
    )
    def test_target_without_name_or_repo_url_exit_2(self, tmp_path, targets, error):
        state_file = tmp_path / "state.yaml"
        brief_file = tmp_path / "brief.yaml"
        _write_yaml(state_file, _make_state([_make_skill("a", pin="v1.0.0")]))
        _write_yaml(brief_file, _make_brief(targets))

        captured_err = io.StringIO()
        with patch("sys.stderr", captured_err), patch("sys.stdout", io.StringIO()):
            exit_code = mod.run(str(state_file), str(brief_file))

        assert exit_code == 2
        err_output = json.loads(captured_err.getvalue())
        assert err_output == {"error": error, "code": "INVALID_BRIEF"}

    def test_brief_that_is_no_mapping_exit_2(self, tmp_path):
        state_file = tmp_path / "state.yaml"
        brief_file = tmp_path / "brief.yaml"
        _write_yaml(state_file, _make_state([]))
        brief_file.write_bytes(b"- just a list\n")

        captured_err = io.StringIO()
        with patch("sys.stderr", captured_err), patch("sys.stdout", io.StringIO()):
            exit_code = mod.run(str(state_file), str(brief_file))

        assert exit_code == 2
        assert json.loads(captured_err.getvalue())["code"] == "INVALID_BRIEF"


# --------------------------------------------------------------------------
# Test: the version of a release tag named after the repository
# --------------------------------------------------------------------------

class TestTagNamedAfterTheRepository:
    """Round 1 K3 of #1346: validate_pin reads a version from `X.Y.Z` and `vX.Y.Z` tags only, so an empty Tier A
    pin whose latest release is a changesets or crate tag stayed empty and the skill was built from the default
    branch. The wrapper reads the version after the repository's name when match_tag finds that same tag for it;
    `V2.0.3`, a scoped package's tag and a tag named after another package name none."""

    LATEST = {
        "ai": ("https://github.com/vercel/ai", "ai@4.0.0", "4.0.0"),
        "crate": ("https://github.com/acme/crate", "crate-v0.5.1", "0.5.1"),
        "nested": ("https://github.com/acme/nested", "nested/v1.2.0", "1.2.0"),
        "mitt": ("https://github.com/developit/mitt", "mitt@3.0.1", "3.0.1"),
        "dequal": ("https://github.com/lukeed/dequal", "v2.0.3", "2.0.3"),
        "upper": ("https://github.com/acme/upper", "V2.0.3", None),
        "react": ("https://github.com/acme/react", "@ai-sdk/react@1.0.0", None),
        "other": ("https://github.com/acme/other", "lib@1.0.0", None),
        "beta": ("https://github.com/acme/beta", "beta@next", None),
    }

    @staticmethod
    def _results(tmp_path, targets, tags):
        """Each skill's (resolved_ref, version) from a pin stage whose empty pins resolve to `targets` (skill name to
        its repository's URL and latest release tag), with `tags` (URL to the repository's tag list) for list_tags."""
        state_file, brief_file = tmp_path / "state.yaml", tmp_path / "brief.yaml"
        _write_yaml(state_file, _make_state([_make_skill(name) for name in targets]))
        _write_yaml(brief_file, _make_brief([_make_target(name, url) for name, (url, _) in targets.items()]))
        pins = mod._load_pins_module()
        pins.list_tags = lambda owner, repo, repo_url: list(tags[repo_url])
        latest = dict(targets.values())

        def mock_validate(repo_url, pin=None, **kwargs):  # what validate_pin returns for an empty pin
            tag = latest[repo_url]
            return {"status": "resolved", "pin": None, "resolved_ref": tag, "ref_type": "tag",
                    "version": pins.extract_version(tag), "suggestions": []}

        captured = io.StringIO()
        with patch.object(mod, "_load_pins_module", return_value=pins), \
                patch.object(mod, "_load_validate_pin", return_value=mock_validate), patch("sys.stdout", captured):
            assert mod.run(str(state_file), str(brief_file)) == 0
        return {r["name"]: (r["resolved_ref"], r["version"]) for r in json.loads(captured.getvalue())["results"]}

    def test_the_version_after_the_repository_name_is_read(self, tmp_path):
        targets = {name: (url, tag) for name, (url, tag, _) in self.LATEST.items()}
        results = self._results(tmp_path, targets, {url: [tag] for url, tag in targets.values()})
        assert results == {name: (tag, version) for name, (_, tag, version) in self.LATEST.items()}

    # A changesets or crate repository's latest release, read for a skill named after the repository or not.
    TAGS = {
        "https://github.com/vercel/ai": ["ai@4.0.0", "@ai-sdk/react@1.0.0", "ai@3.9.0"],
        "https://github.com/acme/core": ["core@2.0.0", "core-react@1.3.0"],
        "https://github.com/acme/my_lib": ["my_lib@1.0.0"],
        "https://github.com/acme/rcrate": ["rcrate-v0.5.1"],
        "https://github.com/acme/both": ["both@4.0.0", "v4.0.0"],
    }
    SKILLS = {
        "ai": ("https://github.com/vercel/ai", "ai@4.0.0", "4.0.0"),
        "vercel-ai": ("https://github.com/vercel/ai", "ai@4.0.0", None),
        "core-react": ("https://github.com/acme/core", "core@2.0.0", None),
        "my-lib": ("https://github.com/acme/my_lib", "my_lib@1.0.0", None),
        "rcrate": ("https://github.com/acme/rcrate", "rcrate-v0.5.1", "0.5.1"),
        "rcrate-x": ("https://github.com/acme/rcrate", "rcrate-v0.5.1", None),
        "both": ("https://github.com/acme/both", "both@4.0.0", None),
    }

    def test_the_version_leads_create_skill_to_the_same_tag(self, tmp_path):
        """R1-REG-1 of #1346 round 1: Create Skill resolves the pin with skf-source-tree.py's match_tags and
        `--name {brief.name}`, the campaign skill's name, which can differ from the repository's. `vercel-ai`
        (vercel/ai, `ai@4.0.0`) read 4.0.0, which Brief Skill and Provenance resolved to `ai@4.0.0`, while Create
        Skill found no tag for it and built the default branch labelled 4.0.0. A version is read only when it leads
        both resolvers back to the tag; otherwise the pin stays empty and apply-pins lists it in `unversioned`.

        R1-REG-2: with `both@4.0.0` the latest release and `v4.0.0` also tagged, 4.0.0 led back to `v4.0.0`, so a
        second pin stage moved resolved_ref from `both@4.0.0` to `v4.0.0`. The check reads the whole tag list, so
        the pin stays empty on both passes."""
        targets = {name: (url, tag) for name, (url, tag, _) in self.SKILLS.items()}
        results = self._results(tmp_path, targets, self.TAGS)
        assert results == {name: (tag, version) for name, (_, tag, version) in self.SKILLS.items()}
        pins, tree = mod._load_pins_module(), mod._load_source_tree_module()
        for name, (url, tag, version) in self.SKILLS.items():
            if version is not None:
                owner, repo = url.split("/")[-2:]
                assert pins.match_tag(version, self.TAGS[url], owner, repo) == tag
                assert tree.match_tags(self.TAGS[url], version, name=name) == [tag]

    def test_a_tag_with_no_full_version_names_none(self):
        pins, tree = mod._load_pins_module(), mod._load_source_tree_module()
        pins.list_tags = lambda owner, repo, repo_url: ["ai@4.0.0", "ai@4.0"]
        assert mod._tag_version(pins, tree, "https://github.com/vercel/ai", "ai@4.0.0", "ai") == "4.0.0"
        assert mod._tag_version(pins, tree, "https://github.com/vercel/ai", "ai@4.0", "ai") is None
        assert mod._tag_version(pins, tree, "not a url", "ai@4.0.0", "ai") is None
