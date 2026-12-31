#!/usr/bin/env python3
"""Tests for skf-validate-frontmatter.py.

Aligned with agentskills.io canonical validation rules from
agentskills/agentskills/skills-ref/src/skills_ref/validator.py.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location(
    "skf_fm",
    Path(__file__).parents[2] / "skills" / "bmod-skf" / "scripts" / "skf-validate-frontmatter.py",
)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
validate_frontmatter = mod.validate_frontmatter
parse_frontmatter = mod.parse_frontmatter


VALID_SKILL_MD = """\
---
name: my-skill
description: A valid skill description.
---

# My Skill
"""

VALID_WITH_OPTIONAL = """\
---
name: my-skill
description: A valid skill.
license: MIT
compatibility: '>=1.0'
allowed-tools: tool-a, tool-b
---

# My Skill
"""

VALID_WITH_METADATA = """\
---
name: my-skill
description: A valid skill.
metadata:
  category: utilities
  author: test
---

# My Skill
"""


class TestValidFrontmatter:
    def test_pass_status(self):
        r = validate_frontmatter(VALID_SKILL_MD, "my-skill")
        assert r["status"] == "pass"

    def test_zero_issues(self):
        r = validate_frontmatter(VALID_SKILL_MD, "my-skill")
        assert r["summary"]["total"] == 0

    def test_frontmatter_parsed(self):
        r = validate_frontmatter(VALID_SKILL_MD, "my-skill")
        assert r["frontmatter"]["name"] == "my-skill"
        assert r["frontmatter"]["description"] == "A valid skill description."

    def test_optional_fields_pass(self):
        r = validate_frontmatter(VALID_WITH_OPTIONAL, "my-skill")
        assert r["status"] == "pass"

    def test_nested_metadata_parsed(self):
        r = validate_frontmatter(VALID_WITH_METADATA, "my-skill")
        assert r["status"] == "pass"
        assert r["frontmatter"]["metadata"] == {"category": "utilities", "author": "test"}


class TestYamlParsing:
    def test_multi_line_description(self):
        content = "---\nname: my-skill\ndescription: >\n  A long description\n  that spans lines.\n---\n"
        r = validate_frontmatter(content, "my-skill")
        assert r["status"] == "pass"
        assert "long description" in r["frontmatter"]["description"]

    def test_invalid_yaml(self):
        content = "---\nname: [invalid\n---\n"
        r = validate_frontmatter(content, "my-skill")
        assert r["status"] == "fail"
        assert any("Invalid YAML" in i["message"] for i in r["issues"])

    def test_non_mapping_frontmatter(self):
        content = "---\n- item1\n- item2\n---\n"
        r = validate_frontmatter(content, "my-skill")
        assert r["status"] == "fail"
        assert any("mapping" in i["message"] for i in r["issues"])

    def test_empty_frontmatter_block(self):
        content = "---\n---\n# Content\n"
        r = validate_frontmatter(content, "my-skill")
        assert r["status"] == "fail"
        assert any(i["field"] == "name" for i in r["issues"])


class TestMissingDelimiters:
    def test_no_opening_delimiter(self):
        r = validate_frontmatter("name: foo\n---\n", "foo")
        assert r["status"] == "fail"
        assert r["frontmatter"] is None

    def test_no_closing_delimiter(self):
        r = validate_frontmatter("---\nname: foo\n", "foo")
        assert r["status"] == "fail"
        assert any("closing" in i["message"] for i in r["issues"])


class TestNameValidation:
    def test_missing_name(self):
        content = "---\ndescription: hello\n---\n"
        r = validate_frontmatter(content, "my-skill")
        assert r["status"] == "fail"
        assert any(i["field"] == "name" for i in r["issues"])

    def test_uppercase_name(self):
        content = "---\nname: MySkill\ndescription: hello\n---\n"
        r = validate_frontmatter(content, "MySkill")
        assert r["status"] == "fail"
        assert any("lowercase" in i["message"] for i in r["issues"])

    def test_name_too_long(self):
        long_name = "a" * 65
        content = f"---\nname: {long_name}\ndescription: hello\n---\n"
        r = validate_frontmatter(content, long_name)
        assert r["status"] == "fail"
        assert any("exceeds" in i["message"] for i in r["issues"])

    def test_name_with_underscore(self):
        content = "---\nname: my_skill\ndescription: hello\n---\n"
        r = validate_frontmatter(content, "my_skill")
        assert r["status"] == "fail"
        assert any("invalid characters" in i["message"] for i in r["issues"])

    def test_name_starting_with_hyphen(self):
        content = "---\nname: -bad\ndescription: hello\n---\n"
        r = validate_frontmatter(content, "-bad")
        assert r["status"] == "fail"
        assert any("start or end with a hyphen" in i["message"] for i in r["issues"])

    def test_name_ending_with_hyphen(self):
        content = "---\nname: bad-\ndescription: hello\n---\n"
        r = validate_frontmatter(content, "bad-")
        assert r["status"] == "fail"
        assert any("start or end with a hyphen" in i["message"] for i in r["issues"])

    def test_consecutive_hyphens(self):
        content = "---\nname: my--skill\ndescription: hello\n---\n"
        r = validate_frontmatter(content, "my--skill")
        assert r["status"] == "fail"
        assert any("consecutive hyphens" in i["message"] for i in r["issues"])

    def test_name_directory_mismatch(self):
        r = validate_frontmatter(VALID_SKILL_MD, "different-name")
        assert r["status"] == "fail"
        assert any("does not match" in i["message"] for i in r["issues"])

    def test_name_directory_match_skipped_when_none(self):
        r = validate_frontmatter(VALID_SKILL_MD, None)
        assert r["status"] == "pass"

    def test_single_char_name(self):
        content = "---\nname: a\ndescription: hello\n---\n"
        r = validate_frontmatter(content, "a")
        assert r["status"] == "pass"

    def test_ascii_hyphenated_name(self):
        content = "---\nname: mon-outil\ndescription: hello\n---\n"
        r = validate_frontmatter(content, "mon-outil")
        assert r["status"] == "pass"

    def test_unicode_letter_name(self):
        """Unicode alphanumerics are accepted per canonical spec (isalnum())."""
        content = "---\nname: café-tool\ndescription: hello\n---\n"
        r = validate_frontmatter(content, "café-tool")
        # café contains lowercase Unicode letters — isalnum() returns True
        # but the canonical spec requires lowercase, and café is already lowercase
        assert r["status"] == "pass"

    def test_name_is_yaml_integer(self):
        """YAML parses bare `42` as int, not string — must fail."""
        content = "---\nname: 42\ndescription: hello\n---\n"
        r = validate_frontmatter(content, "42")
        assert r["status"] == "fail"
        assert any(i["field"] == "name" for i in r["issues"])


class TestDescriptionValidation:
    def test_missing_description(self):
        content = "---\nname: my-skill\n---\n"
        r = validate_frontmatter(content, "my-skill")
        assert r["status"] == "fail"
        assert any(i["field"] == "description" for i in r["issues"])

    def test_description_too_long(self):
        long_desc = "a" * 1025
        content = f"---\nname: my-skill\ndescription: {long_desc}\n---\n"
        r = validate_frontmatter(content, "my-skill")
        assert r["status"] == "warn"
        assert any("exceeds" in i["message"] for i in r["issues"])

    def test_description_is_yaml_integer(self):
        """YAML parses bare `42` as int, not string — must fail."""
        content = "---\nname: my-skill\ndescription: 42\n---\n"
        r = validate_frontmatter(content, "my-skill")
        assert r["status"] == "fail"
        assert any(i["field"] == "description" for i in r["issues"])


class TestCompatibilityValidation:
    def test_valid_compatibility(self):
        r = validate_frontmatter(VALID_WITH_OPTIONAL, "my-skill")
        assert r["status"] == "pass"

    def test_compatibility_too_long(self):
        long_compat = "a" * 501
        content = f"---\nname: my-skill\ndescription: hello\ncompatibility: {long_compat}\n---\n"
        r = validate_frontmatter(content, "my-skill")
        assert r["status"] == "warn"
        assert any("compatibility" in i["field"] for i in r["issues"])


class TestUnknownFields:
    def test_unknown_field_low_severity(self):
        content = "---\nname: my-skill\ndescription: hello\nauthor: someone\n---\n"
        r = validate_frontmatter(content, "my-skill")
        assert r["status"] == "warn"
        assert any(i["field"] == "author" and i["severity"] == "low" for i in r["issues"])

    def test_multiple_unknown_fields(self):
        content = "---\nname: my-skill\ndescription: hello\nauthor: someone\nversion: '1.0'\n---\n"
        r = validate_frontmatter(content, "my-skill")
        unknown = [i for i in r["issues"] if i["severity"] == "low"]
        assert len(unknown) == 2


class TestSummary:
    def test_severity_counts(self):
        content = "---\nname: INVALID\ndescription: hello\nauthor: extra\n---\n"
        r = validate_frontmatter(content, "INVALID")
        assert r["summary"]["high"] >= 1
        assert r["summary"]["low"] >= 1
        assert r["summary"]["total"] == r["summary"]["high"] + r["summary"]["medium"] + r["summary"]["low"]


class TestEdgeCases:
    def test_empty_content(self):
        r = validate_frontmatter("", "my-skill")
        assert r["status"] == "fail"

    def test_max_length_name(self):
        name = "a" * 64
        content = f"---\nname: {name}\ndescription: hello\n---\n"
        r = validate_frontmatter(content, name)
        assert r["status"] == "pass"

    def test_max_length_description(self):
        desc = "a" * 1024
        content = f"---\nname: my-skill\ndescription: {desc}\n---\n"
        r = validate_frontmatter(content, "my-skill")
        assert r["status"] == "pass"


def _skill_md_with_body(n_body_lines: int) -> str:
    """Build a valid SKILL.md whose body is exactly `n_body_lines` lines."""
    body = "\n".join(["x"] * n_body_lines) + "\n"
    return f"---\nname: my-skill\ndescription: hello\n---\n{body}"


class TestBodyLineCount:
    def test_body_lines_present_in_output(self):
        """body_lines is an additive output field (backward-compatible)."""
        r = validate_frontmatter(VALID_SKILL_MD, "my-skill")
        assert "body_lines" in r
        assert isinstance(r["body_lines"], int)

    def test_body_lines_exact_count(self):
        r = validate_frontmatter(_skill_md_with_body(5), "my-skill")
        assert r["body_lines"] == 5

    def test_body_lines_none_without_closing_delimiter(self):
        r = validate_frontmatter("---\nname: foo\n", "foo")
        assert r["body_lines"] is None

    def test_body_lines_none_without_opening_delimiter(self):
        r = validate_frontmatter("name: foo\n---\nbody\n", "foo")
        assert r["body_lines"] is None

    def test_body_lines_handles_crlf(self):
        content = "---\r\nname: my-skill\r\ndescription: hello\r\n---\r\nx\r\ny\r\n"
        r = validate_frontmatter(content, "my-skill")
        assert r["body_lines"] == 2


class TestBodyMaxLinesGate:
    def test_no_check_when_flag_unset(self):
        """Opt-in: an oversized body is ignored when max_body_lines is None,
        so the other validator consumers are unaffected."""
        r = validate_frontmatter(_skill_md_with_body(600), "my-skill")
        assert r["status"] == "pass"
        assert not any(i["field"] == "body" for i in r["issues"])

    def test_exceeds_max_emits_high_body_issue(self):
        r = validate_frontmatter(_skill_md_with_body(501), "my-skill", max_body_lines=500)
        assert r["status"] == "fail"
        body_issues = [i for i in r["issues"] if i["field"] == "body"]
        assert len(body_issues) == 1
        assert body_issues[0]["severity"] == "high"
        assert "exceeds max 500" in body_issues[0]["message"]

    def test_at_limit_passes(self):
        """Strict `>`: a body exactly at the limit does not trip the gate."""
        r = validate_frontmatter(_skill_md_with_body(500), "my-skill", max_body_lines=500)
        assert r["status"] == "pass"
        assert not any(i["field"] == "body" for i in r["issues"])

    def test_under_limit_passes(self):
        r = validate_frontmatter(_skill_md_with_body(10), "my-skill", max_body_lines=500)
        assert r["status"] == "pass"
        assert not any(i["field"] == "body" for i in r["issues"])

    def test_undefined_body_does_not_trip_gate(self):
        """No closing delimiter → body_lines None → no body issue (the
        missing-delimiter error is reported by frontmatter parsing instead)."""
        r = validate_frontmatter("---\nname: foo\n", "foo", max_body_lines=500)
        assert not any(i["field"] == "body" for i in r["issues"])


def _skill_md_with_dense_body(n_chars: int) -> str:
    """Build a valid SKILL.md whose body is short in lines but dense in chars."""
    body = "x" * n_chars + "\n"
    return f"---\nname: my-skill\ndescription: hello\n---\n{body}"


class TestBodyTokenEstimate:
    def test_body_tokens_present_in_output(self):
        """body_tokens is an additive output field (backward-compatible)."""
        r = validate_frontmatter(VALID_SKILL_MD, "my-skill")
        assert "body_tokens" in r
        assert isinstance(r["body_tokens"], int)

    def test_body_tokens_calculation(self):
        """Token estimate = ceil(char_count / 4)."""
        content = _skill_md_with_dense_body(100)
        r = validate_frontmatter(content, "my-skill")
        assert r["body_tokens"] == 25  # ceil(100/4) — 100 x-chars

    def test_body_tokens_none_without_closing_delimiter(self):
        r = validate_frontmatter("---\nname: foo\n", "foo")
        assert r["body_tokens"] is None

    def test_body_tokens_none_without_opening_delimiter(self):
        r = validate_frontmatter("name: foo\n---\nbody\n", "foo")
        assert r["body_tokens"] is None


class TestBodyMaxTokensGate:
    def test_no_check_when_flag_unset(self):
        """Opt-in: an over-token body is ignored when max_body_tokens is None."""
        r = validate_frontmatter(_skill_md_with_dense_body(25000), "my-skill")
        assert r["status"] == "pass"
        assert not any(i["field"] == "body" for i in r["issues"])

    def test_exceeds_max_emits_advisory_body_issue(self):
        # skill-check treats body.max_tokens as a non-blocking warning, so an
        # over-token body is advisory (low / status warn), not a hard fail.
        content = _skill_md_with_dense_body(20100)  # ceil(20101/4) = 5026 > 5000
        r = validate_frontmatter(content, "my-skill", max_body_tokens=5000)
        assert r["status"] == "warn"
        body_issues = [i for i in r["issues"] if i["field"] == "body"]
        assert len(body_issues) == 1
        assert body_issues[0]["severity"] == "low"
        assert "token estimate" in body_issues[0]["message"]
        assert "exceeds max 5000" in body_issues[0]["message"]

    def test_at_limit_passes(self):
        """Strict `>`: a body exactly at the limit does not trip the gate."""
        content = _skill_md_with_dense_body(19999)  # ceil(20000/4) = 5000 == 5000
        r = validate_frontmatter(content, "my-skill", max_body_tokens=5000)
        assert not any(i["field"] == "body" for i in r["issues"])

    def test_under_limit_passes(self):
        content = _skill_md_with_dense_body(100)  # 26 tokens
        r = validate_frontmatter(content, "my-skill", max_body_tokens=5000)
        assert r["status"] == "pass"
        assert not any(i["field"] == "body" for i in r["issues"])

    def test_undefined_body_does_not_trip_token_gate(self):
        """No closing delimiter → body_tokens None → no body issue."""
        r = validate_frontmatter("---\nname: foo\n", "foo", max_body_tokens=5000)
        assert not any(i["field"] == "body" for i in r["issues"])

    def test_dense_body_under_line_limit_but_over_token_limit(self):
        """The exact scenario from fp-b842e0e: under 500 lines but over 5000 tokens."""
        lines = ["x" * 120] * 200
        body = "\n".join(lines) + "\n"
        content = f"---\nname: my-skill\ndescription: hello\n---\n{body}"
        r = validate_frontmatter(content, "my-skill", max_body_lines=500, max_body_tokens=5000)
        assert r["body_lines"] == 200  # under 500 line limit
        assert r["body_tokens"] > 5000  # over token limit
        body_issues = [i for i in r["issues"] if i["field"] == "body"]
        assert len(body_issues) == 1  # only token issue fires, not line
        assert "token estimate" in body_issues[0]["message"]
        # over-token is advisory (skill-check warns, does not reject)
        assert body_issues[0]["severity"] == "low"
        assert r["status"] == "warn"


# ---------------------------------------------------------------------------
# --forbid-angle-brackets (create-skill step 6 §6)
# ---------------------------------------------------------------------------

ANGLE_SKILL_MD = """\
---
name: my-skill
description: Maps <b>Array<T></b> values. Use when mapping arrays.
---

# My Skill
"""


class TestForbidAngleBrackets:
    def test_off_by_default(self):
        """Other callers (quick-skill, test-skill init) keep today's verdict."""
        r = validate_frontmatter(ANGLE_SKILL_MD, "my-skill")
        assert r["status"] == "pass" and r["description_angle_brackets"] is None

    def test_flag_counts_and_rejects(self):
        r = validate_frontmatter(ANGLE_SKILL_MD, "my-skill", forbid_angle_brackets=True)
        assert r["status"] == "fail" and r["description_angle_brackets"] == 6
        high = [i for i in r["issues"] if i["severity"] == "high"]
        assert len(high) == 1 and high[0]["field"] == "description"
        assert high[0]["message"].startswith("description contains 6 angle bracket(s)")

    def test_curly_placeholders_pass(self):
        sanitized = ANGLE_SKILL_MD.replace("<", "{").replace(">", "}")
        r = validate_frontmatter(sanitized, "my-skill", forbid_angle_brackets=True)
        assert r["status"] == "pass" and r["description_angle_brackets"] == 0

    def test_folded_scalar_is_counted(self):
        text = "---\nname: my-skill\ndescription: >\n  Maps <b>bold</b>\n  values. Use when mapping.\n---\n"
        assert validate_frontmatter(text, "my-skill", forbid_angle_brackets=True)["description_angle_brackets"] == 4

    def test_greater_than_counts(self):
        """Stricter than XML-tag detection, like compile §2a's substitution."""
        text = "---\nname: my-skill\ndescription: Keeps x > 0. Use when checking.\n---\n"
        assert validate_frontmatter(text, "my-skill", forbid_angle_brackets=True)["description_angle_brackets"] == 1

    def test_missing_description_is_null(self):
        text = "---\nname: my-skill\n---\n"
        r = validate_frontmatter(text, "my-skill", forbid_angle_brackets=True)
        assert r["description_angle_brackets"] is None
        assert [i["message"] for i in r["issues"] if i["field"] == "description"] == [
            "description field missing or empty"]

    def test_cli_flag(self, tmp_path):
        import json
        import subprocess
        import sys
        skill = tmp_path / "my-skill"
        skill.mkdir()
        (skill / "SKILL.md").write_bytes(ANGLE_SKILL_MD.encode("utf-8"))
        script = Path(__file__).parents[2] / "skills" / "bmod-skf" / "scripts" / "skf-validate-frontmatter.py"
        plain = subprocess.run([sys.executable, str(script), str(skill / "SKILL.md")],
                               capture_output=True, text=True, encoding="utf-8")
        flagged = subprocess.run([sys.executable, str(script), str(skill / "SKILL.md"), "--forbid-angle-brackets"],
                                 capture_output=True, text=True, encoding="utf-8")
        assert plain.returncode == 0 and json.loads(plain.stdout)["description_angle_brackets"] is None
        assert flagged.returncode == 1 and json.loads(flagged.stdout)["description_angle_brackets"] == 6


class TestCheckName:
    """--check-name: one name against the name rule, before any SKILL.md exists."""

    SCRIPT = Path(__file__).parents[2] / "skills" / "bmod-skf" / "scripts" / "skf-validate-frontmatter.py"

    def _run(self, *args):
        import subprocess
        import sys
        return subprocess.run([sys.executable, str(self.SCRIPT), *args],
                              capture_output=True, text=True, encoding="utf-8")

    @pytest.mark.parametrize(("name", "message"), [
        ("a" * 59 + "-stack", "name exceeds 64 chars (65 chars)"),
        ("acme--web-stack", "name cannot contain consecutive hyphens"),
        ("Acme-stack", "must be lowercase"),
        ("-acme-stack", "name cannot start or end with a hyphen"),
        ("acme_web-stack", "contains invalid characters"),
        ("", "name field missing or empty"),
    ])
    def test_a_name_the_rule_refuses_fails(self, name, message):
        result = mod.check_name(name)
        assert result["status"] == "fail" and result["name"] == name
        assert any(message in issue["message"] for issue in result["issues"]), result["issues"]
        assert all(issue["field"] == "name" for issue in result["issues"])

    def test_a_skill_name_passes(self):
        assert mod.check_name("a" * 58 + "-stack") == {
            "status": "pass", "name": "a" * 58 + "-stack", "issues": [],
            "summary": {"total": 0, "high": 0, "medium": 0, "low": 0}}

    def test_cli_exit_codes(self):
        import json
        good, bad = self._run("--check-name", "acme-web-stack"), self._run("--check-name", "acme--web-stack")
        assert good.returncode == 0 and json.loads(good.stdout)["status"] == "pass"
        assert bad.returncode == 1 and json.loads(bad.stdout)["summary"]["high"] == 1

    def test_cli_takes_a_name_or_a_skill_md(self, tmp_path):
        both = self._run(str(tmp_path / "SKILL.md"), "--check-name", "x")
        assert both.returncode == 2 and "--check-name takes no SKILL.md path" in both.stderr
        neither = self._run()
        assert neither.returncode == 2 and "SKILL.md path is required" in neither.stderr


class TestDefaultStackName:
    """--default-stack-name: the name of a project's stack when the user gives none."""

    @pytest.mark.parametrize("project", [
        "acme-web", "a", "7", "x" * 58, "acme-stack", "true", "caf\u00e9", "\u043f\u0440\u043e\u0435\u043a\u0442", "stra\u00dfe",
    ])
    def test_a_name_the_check_takes_stays_byte_for_byte(self, project):
        assert mod.check_name(f"{project}-stack")["status"] == "pass"
        assert mod.check_default_stack_name(project) == {
            **mod.check_name(f"{project}-stack"), "changed": False, "earlier_stack": None}

    @pytest.mark.parametrize(("project", "name"), [
        ("my_app", "my-app-stack"), ("MyApp", "myapp-stack"), ("My App", "my-app-stack"), ("acme.web", "acme-web-stack"),
        ("acme--web", "acme-web-stack"), ("-acme-", "acme-stack"), ("Acme-Stack", "acme-stack-stack"),
        ("Acme: Web", "acme-web-stack"), ("@acme/web", "acme-web-stack"), ("Caf\u00e9", "caf-stack"),
        (" acme", "acme-stack"), ("acme ", "acme-stack"), ("\u00a0acme", "acme-stack"),
        ("x" * 59, "x" * 58 + "-stack"), ("a" * 57 + "_b", "a" * 57 + "-stack"), ("a" * 70 + "_b", "a" * 58 + "-stack"),
    ])
    def test_any_other_name_becomes_a_skill_name(self, project, name):
        assert mod.check_default_stack_name(project) == {**mod.check_name(name), "changed": True, "earlier_stack": None}
        # The check step 7 makes of the staged SKILL.md, the folder's name included.
        skill_md = f"---\nname: {name}\ndescription: The stack of a project.\n---\n\n# Stack\n"
        assert validate_frontmatter(skill_md, skill_dir_name=name)["issues"] == []

    def test_it_is_the_rule_every_derived_skill_name_follows(self):
        inventory = mod._inventory()
        for project in ("My_App.v2", "Acme  Web!", "web.git"):
            assert mod.default_stack_name(project) == inventory.derive_name(f"/work/{project}") + "-stack"

    @pytest.mark.parametrize("project", ["", "___", "!!!", "\u041f\u0440\u043e\u0435\u043a\u0442", " "])
    def test_a_project_name_with_nothing_for_a_skill_name_fails(self, project):
        result = mod.check_default_stack_name(project)
        assert (result["status"], result["name"], result["changed"]) == ("fail", "", True)

    def _stack(self, skills, name, version="1.0.0", **fields):
        import json
        package = skills / name / version / name if version else skills / name
        package.mkdir(parents=True)
        (package / "SKILL.md").write_text(f"---\nname: {name}\ndescription: A stack.\n---\n", encoding="utf-8")
        metadata = {"name": name, "version": "1.0.0", "generated_by": "create-stack-skill", "skill_type": "stack", **fields}
        (package / "metadata.json").write_text(json.dumps(metadata), encoding="utf-8")
        if version:
            self._link(skills / name / "active", version)

    @staticmethod
    def _link(link, target):
        import os
        import subprocess
        try:
            link.symlink_to(target, target_is_directory=True)
        except OSError as error:
            if os.name != "nt" or getattr(error, "winerror", None) not in (1314, 5):
                raise
            subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str((link.parent / target).resolve())], check=True,
                           capture_output=True, timeout=30)

    @pytest.mark.parametrize(("project", "version", "fields", "earlier"), [
        ("my_app", "1.0.0", {}, "my_app-stack"),
        ("my_app", None, {}, "my_app-stack"),
        ("\u041f\u0440\u043e\u0435\u043a\u0442", "1.0.0", {}, "\u041f\u0440\u043e\u0435\u043a\u0442-stack"),
        ("my_app", "1.0.0", {"generated_by": "another-tool"}, None),
        ("my_app", "1.0.0", {"skill_type": "single"}, None),
        ("acme-web", "1.0.0", {}, None),
    ], ids=["versioned", "flat", "no-new-name", "not-skf", "no-stack", "name-unchanged"])
    def test_a_stack_under_the_unchanged_name_is_named(self, tmp_path, project, version, fields, earlier):
        self._stack(tmp_path, f"{project}-stack", version, **fields)
        before = sorted(p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*"))
        assert mod.check_default_stack_name(project, str(tmp_path))["earlier_stack"] == earlier
        assert mod.check_default_stack_name(project)["earlier_stack"] is None
        assert mod.check_default_stack_name("Another App", str(tmp_path))["earlier_stack"] is None
        assert sorted(p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*")) == before

    def test_an_earlier_stack_is_named_beside_the_new_one_too(self, tmp_path):
        self._stack(tmp_path, "my_app-stack")
        self._stack(tmp_path, "my-app-stack")
        assert mod.check_default_stack_name("my_app", str(tmp_path))["earlier_stack"] == "my_app-stack"

    @staticmethod
    def _unlink(link):
        try:
            link.unlink()
        except OSError:
            link.rmdir()  # a Windows junction

    @pytest.mark.parametrize("left", [None, "1.0.0"], ids=["no-link", "text-file"])
    def test_an_earlier_stack_with_no_usable_active_link_is_named(self, tmp_path, left):
        # A failed link only warned, and a Git checkout without symbolic links leaves a text file in its place.
        self._stack(tmp_path, "my_app-stack")
        active = tmp_path / "my_app-stack" / "active"
        self._unlink(active)
        if left:
            active.write_text(left, encoding="utf-8")
        assert mod.check_default_stack_name("my_app", str(tmp_path))["earlier_stack"] == "my_app-stack"

    def test_a_stack_whose_version_has_no_metadata_is_not_named(self, tmp_path):
        self._stack(tmp_path, "my_app-stack")
        (tmp_path / "my_app-stack" / "2.0.0" / "my_app-stack").mkdir(parents=True)
        active = tmp_path / "my_app-stack" / "active"
        self._unlink(active)
        self._link(active, "2.0.0")
        assert mod._inventory().scan_inventory(str(tmp_path))["skills"][0]["skf_skill"] is True
        assert mod.check_default_stack_name("my_app", str(tmp_path))["earlier_stack"] is None

    @pytest.mark.parametrize("locked", ["earlier-stack", "another-link", "skills-folder"])
    def test_a_folder_that_cannot_be_read_costs_no_name(self, tmp_path, locked):
        import os
        skills, other = tmp_path / "skills", tmp_path / "other" / "tool"
        self._stack(skills, "my_app-stack")
        other.mkdir(parents=True)
        if locked == "another-link":
            self._link(skills / "tool", str(other))
        folder = {"earlier-stack": skills / "my_app-stack", "another-link": other.parent, "skills-folder": skills}[locked]
        folder.chmod(0)
        try:
            if os.access(folder, os.R_OK):
                pytest.skip("this user reads every folder")
            result = mod.check_default_stack_name("my_app", str(skills))
            earlier = result.pop("earlier_stack")
            assert result == {**mod.check_name("my-app-stack"), "changed": True}
            # From Python 3.14 on, pathlib passes over the locked link and the older stack is found.
            assert earlier is None or (locked, earlier) == ("another-link", "my_app-stack")
        finally:
            folder.chmod(0o755)

    def test_an_error_in_the_lookup_costs_no_name(self, tmp_path, monkeypatch):
        def refused(*_):
            raise PermissionError(13, "Permission denied")

        monkeypatch.setattr(mod, "earlier_stack", refused)
        assert mod.check_default_stack_name("my_app", str(tmp_path)) == {
            **mod.check_name("my-app-stack"), "changed": True, "earlier_stack": None}

    def test_one_folder_under_both_names_is_no_earlier_stack(self, tmp_path):
        # macOS and Windows ignore case, so the new name finds the old folder: to remove the "old" stack would remove
        # the new one. Elsewhere a link stands in for that.
        self._stack(tmp_path, "MyApp-stack")
        if not (tmp_path / "myapp-stack").exists():
            self._link(tmp_path / "myapp-stack", "MyApp-stack")
        assert mod.check_default_stack_name("MyApp", str(tmp_path))["earlier_stack"] is None

    def test_a_name_that_stays_needs_no_other_script(self, tmp_path, monkeypatch):
        monkeypatch.setattr(mod, "INVENTORY_HELPER", tmp_path / "missing.py")
        self._stack(tmp_path, "acme-web-stack")
        with pytest.raises(FileNotFoundError):
            mod.check_default_stack_name("my_app", str(tmp_path))
        # No older stack is looked for either, which would load that script and swallow its absence.
        monkeypatch.setattr(mod, "earlier_stack", lambda *_: pytest.fail("looked for an older stack"))
        assert mod.check_default_stack_name("acme-web", str(tmp_path))["name"] == "acme-web-stack"

    def test_a_missing_skills_folder_holds_no_earlier_stack(self, tmp_path):
        result = mod.check_default_stack_name("my_app", str(tmp_path / "skills"))
        assert (result["name"], result["earlier_stack"]) == ("my-app-stack", None)

    def test_cli(self, tmp_path):
        import json
        run = TestCheckName()._run
        self._stack(tmp_path, "my_app-stack")
        good = run("--default-stack-name=my_app", "--skills-folder", str(tmp_path))
        assert good.returncode == 0 and json.loads(good.stdout) == {
            **mod.check_name("my-app-stack"), "changed": True, "earlier_stack": "my_app-stack"}
        none = run("--default-stack-name=!!!")
        assert none.returncode == 1 and json.loads(none.stdout)["name"] == ""
        for argv in (("--default-stack-name=x", "--check-name", "x"), ("SKILL.md", "--default-stack-name=x"),
                     ("--check-name", "x", "--skills-folder", str(tmp_path))):
            wrong = run(*argv)
            assert wrong.returncode == 2 and "--default-stack-name" in wrong.stderr, argv


RARE_SEPARATORS = [  # what str.splitlines() also ends a line at, and no editor does
    "\x0b", "\x0c", "\x1c", "\x1d", "\x1e", "\x85", "\u2028", "\u2029"]


@pytest.mark.parametrize("sep", RARE_SEPARATORS, ids=ascii)
def test_a_rare_separator_ends_no_body_or_frontmatter_line(sep):
    assert mod.body_line_count(f"---\nname: a\n---\nx{sep}y\nz\n") == 2
    text = f"---\nname: a\ndescription: x{sep}---\n---\nbody text\n"
    assert mod.body_line_count(text) == 1
    assert mod.body_token_estimate(text) == mod.body_token_estimate(text.replace(sep, " "))
