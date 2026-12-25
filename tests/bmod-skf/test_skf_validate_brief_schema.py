#!/usr/bin/env python3
"""Tests for skf-validate-brief-schema.py.

Covers:
  - happy path: valid brief returns valid=true, errors=[], halt_reason=null
  - schema violations: missing required field, bad pattern, bad enum,
    bad type, empty string, empty array
  - conditional rules: docs-only requires doc_urls; docs-only with
    non-community source_authority emits warning
  - version non-empty rule (whitespace-only version)
  - load errors: missing file, malformed YAML, non-mapping YAML
  - CLI: path argument, stdin via `-`, --yaml inline
  - batch (#1127): a name another context or an existing skill has, a
    source_repo that is neither a folder nor a project path whose scan
    root exists, no language or forge tier check, usage errors, and an
    unexpanded glob
"""

from __future__ import annotations

import datetime
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).parents[2]
SCRIPT_PATH = REPO_ROOT / "skills" / "bmod-skf" / "scripts" / "skf-validate-brief-schema.py"

spec = importlib.util.spec_from_file_location("skf_validate_brief_schema", SCRIPT_PATH)
mod = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(mod)


# --------------------------------------------------------------------------
# Fixtures
# --------------------------------------------------------------------------


def _valid_brief() -> dict:
    """Minimal valid brief — every required schema field present."""
    return {
        "name": "my-skill",
        "version": "1.0.0",
        "source_repo": "https://github.com/foo/bar",
        "language": "python",
        "description": "Compiles things from sources.",
        "forge_tier": "Forge",
        "created": "2026-05-15",
        "created_by": "armel",
        "scope": {
            "type": "public-api",
            "include": ["src/**"],
            "exclude": ["**/test_*"],
            "notes": "",
        },
    }


# --------------------------------------------------------------------------
# validate_brief — happy path
# --------------------------------------------------------------------------


class TestHappyPath:
    def test_minimal_valid_brief(self) -> None:
        result = mod.validate_brief(_valid_brief())
        assert result["valid"] is True
        assert result["errors"] == []
        assert result["warnings"] == []

    def test_with_optional_fields(self) -> None:
        brief = _valid_brief()
        brief["target_version"] = "1.0.0"
        brief["scripts_intent"] = "detect"
        brief["assets_intent"] = "detect"
        result = mod.validate_brief(brief)
        assert result["valid"] is True


# --------------------------------------------------------------------------
# Schema violations
# --------------------------------------------------------------------------


class TestSchemaViolations:
    def test_missing_required_field_emits_friendly_error(self) -> None:
        brief = _valid_brief()
        del brief["language"]
        result = mod.validate_brief(brief)
        assert result["valid"] is False
        msgs = [e["message"] for e in result["errors"]]
        assert any("missing required field `language`" in m for m in msgs)

    def test_bad_name_pattern(self) -> None:
        brief = _valid_brief()
        brief["name"] = "Bad Skill Name"
        result = mod.validate_brief(brief)
        assert result["valid"] is False
        err = next(e for e in result["errors"] if e["field"] == "name")
        assert "does not match required pattern" in err["message"]
        assert "Bad Skill Name" in err["message"]

    def test_bad_forge_tier_enum(self) -> None:
        brief = _valid_brief()
        brief["forge_tier"] = "Bogus"
        result = mod.validate_brief(brief)
        err = next(e for e in result["errors"] if e["field"] == "forge_tier")
        assert "is not one of" in err["message"]
        assert "Quick" in err["message"]

    def test_bad_scope_type_enum(self) -> None:
        brief = _valid_brief()
        brief["scope"]["type"] = "made-up"
        result = mod.validate_brief(brief)
        assert any(
            e["field"] == "scope.type" and "is not one of" in e["message"]
            for e in result["errors"]
        )

    def test_wrong_field_type(self) -> None:
        brief = _valid_brief()
        brief["language"] = 42
        result = mod.validate_brief(brief)
        err = next(e for e in result["errors"] if e["field"] == "language")
        assert "expected `string`" in err["message"]

    def test_empty_string_min_length(self) -> None:
        brief = _valid_brief()
        brief["source_repo"] = ""
        result = mod.validate_brief(brief)
        assert any(
            e["field"] == "source_repo" and "must be non-empty" in e["message"]
            for e in result["errors"]
        )

    def test_bad_version_pattern(self) -> None:
        brief = _valid_brief()
        brief["version"] = "not-semver"
        result = mod.validate_brief(brief)
        assert any(e["field"] == "version" for e in result["errors"])


# --------------------------------------------------------------------------
# docs-only conditional rules
# --------------------------------------------------------------------------


class TestDocsOnlyRules:
    def test_docs_only_without_doc_urls_errors(self) -> None:
        brief = _valid_brief()
        brief["source_type"] = "docs-only"
        result = mod.validate_brief(brief)
        assert result["valid"] is False
        err = next(e for e in result["errors"] if e["field"] == "doc_urls")
        assert "at least one entry" in err["message"]

    def test_docs_only_empty_doc_urls_errors(self) -> None:
        brief = _valid_brief()
        brief["source_type"] = "docs-only"
        brief["doc_urls"] = []
        result = mod.validate_brief(brief)
        # schema's minItems catches empty array; our docs-only rule also fires.
        # Both errors are surfaced — that's fine, the user fixes one source.
        assert any(e["field"] == "doc_urls" for e in result["errors"])

    def test_docs_only_with_doc_urls_valid(self) -> None:
        brief = _valid_brief()
        brief["source_type"] = "docs-only"
        brief["doc_urls"] = [{"url": "https://example.com/docs"}]
        result = mod.validate_brief(brief)
        # docs-only conditional check passes; remaining schema rules satisfied
        assert result["valid"] is True

    def test_docs_only_non_community_authority_warns(self) -> None:
        brief = _valid_brief()
        brief["source_type"] = "docs-only"
        brief["doc_urls"] = [{"url": "https://example.com/docs"}]
        brief["source_authority"] = "official"
        result = mod.validate_brief(brief)
        assert result["valid"] is True  # warnings don't invalidate
        assert any(
            w["field"] == "source_authority"
            and "treated as `community`" in w["message"]
            for w in result["warnings"]
        )

    def test_non_docs_only_no_conditional_checks(self) -> None:
        # source_type=source (default) doesn't trigger docs-only rules
        brief = _valid_brief()
        brief["source_authority"] = "official"  # would warn under docs-only
        result = mod.validate_brief(brief)
        assert result["warnings"] == []


# --------------------------------------------------------------------------
# doc_urls per-entry `source` provenance (issue #432)
# --------------------------------------------------------------------------


class TestDocUrlsSource:
    def test_valid_source_value_passes(self) -> None:
        brief = _valid_brief()
        brief["doc_urls"] = [
            {"url": "https://doc.rust-lang.org/book/", "label": "Book",
             "source": "language-registry"},
            {"url": "https://docs.rs/x", "source": "readme-detection"},
        ]
        result = mod.validate_brief(brief)
        assert result["valid"] is True, result["errors"]

    def test_out_of_enum_source_value_rejected(self) -> None:
        brief = _valid_brief()
        brief["doc_urls"] = [
            {"url": "https://x.com", "source": "made-up-source"},
        ]
        result = mod.validate_brief(brief)
        assert result["valid"] is False
        assert any("source" in e["field"] for e in result["errors"])

    def test_doc_urls_without_source_still_valid(self) -> None:
        # `source` is optional — legacy briefs without it must still validate.
        brief = _valid_brief()
        brief["doc_urls"] = [{"url": "https://x.com", "label": "Home"}]
        result = mod.validate_brief(brief)
        assert result["valid"] is True, result["errors"]


# --------------------------------------------------------------------------
# Version non-empty rule
# --------------------------------------------------------------------------


class TestVersionNonEmpty:
    def test_whitespace_only_version_errors(self) -> None:
        brief = _valid_brief()
        # whitespace-only string slips past the schema's pattern regex —
        # well, actually the schema rejects it too via pattern, but we surface
        # an explicit friendly message
        brief["version"] = "   "
        result = mod.validate_brief(brief)
        # check our explicit rule fired (skill-friendly message)
        version_errs = [e for e in result["errors"] if e["field"] == "version"]
        # at least one should mention "required and must be non-empty"
        assert any("required and must be non-empty" in e["message"] for e in version_errs)


# --------------------------------------------------------------------------
# scope.include non-empty rule (docs-only excepted)
# --------------------------------------------------------------------------


class TestScopeIncludeNonEmpty:
    def test_full_library_empty_include_errors(self) -> None:
        # A non-docs-only brief with an empty include array must fail with a
        # scope.include error — the deterministic gate enforces the non-empty
        # constraint the schema cannot express.
        brief = _valid_brief()
        brief["scope"] = {
            "type": "full-library",
            "include": [],
            "exclude": [],
            "notes": "x",
        }
        result = mod.validate_brief(brief)
        assert result["valid"] is False
        assert any(e["field"] == "scope.include" for e in result["errors"])

    def test_full_library_with_include_valid(self) -> None:
        brief = _valid_brief()
        brief["scope"] = {
            "type": "full-library",
            "include": ["src/**/*.ts"],
            "exclude": [],
            "notes": "x",
        }
        result = mod.validate_brief(brief)
        assert result["valid"] is True, result["errors"]

    def test_docs_only_scope_type_empty_include_valid(self) -> None:
        # docs-only scope has no source globs to include — the empty include
        # array is honored (proves this is NOT a blanket minItems:1).
        brief = _valid_brief()
        brief["scope"] = {
            "type": "docs-only",
            "include": [],
            "exclude": [],
            "notes": "x",
        }
        result = mod.validate_brief(brief)
        assert result["valid"] is True, result["errors"]


# --------------------------------------------------------------------------
# load_brief_text
# --------------------------------------------------------------------------


class TestLoadBriefText:
    def test_valid_yaml(self) -> None:
        brief, err = mod.load_brief_text("name: foo\nversion: 1.0.0\n")
        assert err is None
        assert brief == {"name": "foo", "version": "1.0.0"}

    def test_malformed_yaml(self) -> None:
        brief, err = mod.load_brief_text("name: : :\n  bad indent")
        assert brief is None
        assert "not valid YAML" in err

    def test_empty_yaml(self) -> None:
        brief, err = mod.load_brief_text("")
        assert brief is None
        assert "empty" in err

    def test_non_mapping_yaml(self) -> None:
        brief, err = mod.load_brief_text("- just\n- a list\n")
        assert brief is None
        assert "must be a YAML mapping" in err


# --------------------------------------------------------------------------
# CLI integration
# --------------------------------------------------------------------------


def _run_cli(*args: str, stdin: str | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SCRIPT_PATH), *args],
        input=stdin,
        capture_output=True,
        text=True,
        check=False,
    )


def _valid_yaml_text() -> str:
    import yaml as _yaml

    return _yaml.safe_dump(_valid_brief(), sort_keys=False)


class TestCli:
    def test_valid_path_exits_0(self, tmp_path: Path) -> None:
        brief_path = tmp_path / "skill-brief.yaml"
        brief_path.write_text(_valid_yaml_text(), encoding="utf-8")
        result = _run_cli(str(brief_path))
        assert result.returncode == 0, result.stderr
        payload = json.loads(result.stdout)
        assert payload["valid"] is True
        assert payload["halt_reason"] is None
        assert payload["brief"]["name"] == "my-skill"

    def test_invalid_path_exits_1(self, tmp_path: Path) -> None:
        brief_path = tmp_path / "skill-brief.yaml"
        bad = _valid_brief()
        bad["name"] = "Bad Name"
        import yaml as _yaml

        brief_path.write_text(_yaml.safe_dump(bad), encoding="utf-8")
        result = _run_cli(str(brief_path))
        assert result.returncode == 1
        payload = json.loads(result.stdout)
        assert payload["valid"] is False
        assert payload["halt_reason"] == "brief-invalid"

    def test_missing_file_exits_1(self, tmp_path: Path) -> None:
        result = _run_cli(str(tmp_path / "nope.yaml"))
        assert result.returncode == 1
        payload = json.loads(result.stdout)
        assert payload["halt_reason"] == "brief-missing"
        assert "Run [BS] Brief Skill" in payload["errors"][0]["message"]

    def test_malformed_yaml_exits_1(self, tmp_path: Path) -> None:
        brief_path = tmp_path / "skill-brief.yaml"
        brief_path.write_text("name: : :\n  bad", encoding="utf-8")
        result = _run_cli(str(brief_path))
        assert result.returncode == 1
        payload = json.loads(result.stdout)
        assert payload["halt_reason"] == "brief-malformed"

    def test_stdin_dash(self) -> None:
        result = _run_cli("-", stdin=_valid_yaml_text())
        assert result.returncode == 0, result.stderr
        payload = json.loads(result.stdout)
        assert payload["valid"] is True

    def test_yaml_flag_inline(self) -> None:
        result = _run_cli("--yaml", _valid_yaml_text())
        assert result.returncode == 0, result.stderr
        payload = json.loads(result.stdout)
        assert payload["valid"] is True

    def test_no_args_exits_2(self) -> None:
        # argparse missing-required exits 2
        result = _run_cli()
        assert result.returncode == 2


# --------------------------------------------------------------------------
# Installed-layout regression — schema resolves as a sibling of the script
# --------------------------------------------------------------------------


class TestInstalledLayout:
    def test_installed_layout_resolves_sibling_schema(self, tmp_path: Path) -> None:
        # When the installer copies `skills/bmod-skf/scripts/shared` recursively, the script lands at
        # `_bmad/skf/scripts/` with `schemas/` as a sibling; there is no
        # `skills/bmod-skf/scripts/schemas/` four levels up. The schema must resolve
        # relative to the script's own directory so the CLI still exits 0.
        installed_scripts = tmp_path / "_bmad" / "skf" / "scripts"
        installed_scripts.mkdir(parents=True)
        installed_script = installed_scripts / SCRIPT_PATH.name
        installed_script.write_text(
            SCRIPT_PATH.read_text(encoding="utf-8"), encoding="utf-8"
        )
        shutil.copytree(SCRIPT_PATH.parent / "schemas", installed_scripts / "schemas")
        assert (installed_scripts / "schemas" / "skill-brief.v1.json").is_file()
        # The brief's YAML is read with the resolver's parse_brief_yaml, a sibling too.
        resolver = SCRIPT_PATH.parent / "skf-resolve-authoritative-files.py"
        shutil.copyfile(resolver, installed_scripts / resolver.name)

        brief_path = tmp_path / "skill-brief.yaml"
        brief_path.write_text(_valid_yaml_text(), encoding="utf-8")

        result = subprocess.run(
            [sys.executable, installed_script.as_posix(), brief_path.as_posix()],
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode == 0, result.stderr
        payload = json.loads(result.stdout)
        assert payload["valid"] is True
        assert payload["halt_reason"] is None


# --------------------------------------------------------------------------
# scope.rationale — optional authoring-time decision record
# --------------------------------------------------------------------------


def _rationale() -> dict:
    return {
        "recommended": "full-library",
        "chosen": "public-api",
        "accepted_recommendation": False,
        "heuristic": "narrow-public-api",
        "reason": "user overrode full-library->public-api: only documented API ships",
        "recorded": "2026-05-18",
    }


class TestScopeRationaleSchema:
    """skill-brief.v1.json: rationale is optional but fully constrained when present."""

    def test_legacy_brief_without_rationale_validates(self) -> None:
        brief = _valid_brief()
        assert "rationale" not in brief["scope"]
        result = mod.validate_brief(brief)
        assert result["valid"] is True
        assert result["errors"] == []

    def test_brief_with_rationale_validates(self) -> None:
        brief = _valid_brief()
        brief["scope"]["rationale"] = _rationale()
        result = mod.validate_brief(brief)
        assert result["valid"] is True, result["errors"]
        assert result["errors"] == []

    def test_rationale_missing_required_subkey_fails(self) -> None:
        brief = _valid_brief()
        r = _rationale()
        del r["reason"]
        brief["scope"]["rationale"] = r
        result = mod.validate_brief(brief)
        assert result["valid"] is False

    def test_rationale_bad_scope_type_enum_fails(self) -> None:
        brief = _valid_brief()
        r = _rationale()
        r["chosen"] = "made-up"
        brief["scope"]["rationale"] = r
        result = mod.validate_brief(brief)
        assert result["valid"] is False

    def test_rationale_rejects_additional_properties(self) -> None:
        brief = _valid_brief()
        r = _rationale()
        r["extra"] = "nope"
        brief["scope"]["rationale"] = r
        result = mod.validate_brief(brief)
        assert result["valid"] is False

    def test_rationale_recorded_must_be_iso_date(self) -> None:
        brief = _valid_brief()
        r = _rationale()
        r["recorded"] = "May 18 2026"
        brief["scope"]["rationale"] = r
        result = mod.validate_brief(brief)
        assert result["valid"] is False


# --------------------------------------------------------------------------
# target_version == version cross-field rule (issue #385)
# --------------------------------------------------------------------------


class TestTargetVersionMatchesVersion:
    def test_matching_target_version_passes(self) -> None:
        brief = _valid_brief()
        brief["version"] = "2.0.0"
        brief["target_version"] = "2.0.0"
        result = mod.validate_brief(brief)
        assert result["valid"] is True, result["errors"]

    def test_mismatched_target_version_fails(self) -> None:
        # Schema-valid in isolation (both match the semver pattern) but the
        # cross-field rule must reject the inconsistency at the validation gate
        # instead of deferring it to the writer's invariant.
        brief = _valid_brief()
        brief["version"] = "2.0.0"
        brief["target_version"] = "1.5.0"
        result = mod.validate_brief(brief)
        assert result["valid"] is False
        assert any(
            e["field"] == "target_version" and "must equal" in e["message"]
            for e in result["errors"]
        )

    def test_absent_target_version_no_check(self) -> None:
        brief = _valid_brief()
        assert "target_version" not in brief
        result = mod.validate_brief(brief)
        assert result["valid"] is True


class TestARefNoCommandCanHold:
    @pytest.mark.parametrize("field", ["target_ref", "source_ref"])
    @pytest.mark.parametrize("ref", ["v1.0.0'x", "v1$HOME", "v1`0", 'v1"0', "v1\\0", "v1\u20190"])
    def test_it_is_refused_and_named(self, field, ref) -> None:
        result = mod.validate_brief({**_valid_brief(), field: ref})
        [error] = [e for e in result["errors"] if "a shell acts on" in e["message"]]
        assert result["valid"] is False and error["field"] == field
        assert error["message"].startswith(f"Brief validation failed: `{field}` ")

    @pytest.mark.parametrize("ref", ["livekit/v0.7.42", "@scope/pkg@1.0.0", "release/1.x", "0" * 40, "v1.0.0+b_1", "v1;0"])
    def test_any_other_ref_passes(self, ref) -> None:
        result = mod.validate_brief({**_valid_brief(), "target_ref": ref})
        assert result["valid"] is True, result["errors"]

    @pytest.mark.parametrize("field", ["version", "target_version"])
    def test_the_schema_keeps_them_out_of_a_version(self, field) -> None:
        for value in ("1.0.0'x", "1.0.0$HOME", "1.0.0-`x"):
            assert mod.validate_brief({**_valid_brief(), field: value})["valid"] is False, value


# --------------------------------------------------------------------------
# Date-scalar guard (issue #385) — unquoted YAML dates must not crash
# --------------------------------------------------------------------------


class TestDateScalarGuard:
    def test_unquoted_date_object_yields_brief_invalid(self) -> None:
        # A YAML date object in `created` (what an unquoted `created: 2026-05-01`
        # parses to) must produce a graded brief-invalid with an actionable
        # message — not an opaque type error and not a crash.
        brief = _valid_brief()
        brief["created"] = datetime.date(2026, 5, 1)
        result = mod.validate_brief(brief)
        assert result["valid"] is False
        err = next(e for e in result["errors"] if e["field"] == "created")
        assert "YAML date" in err["message"]
        assert "Quote it" in err["message"]

    def test_cli_unquoted_date_returns_brief_invalid_not_crash(self, tmp_path: Path) -> None:
        # The regression: emitting the invalid-brief envelope used to crash with
        # `TypeError: Object of type date is not JSON serializable`. It must now
        # return a parseable brief-invalid JSON payload (exit 1), not a traceback.
        brief_path = tmp_path / "skill-brief.yaml"
        brief_path.write_text(
            "name: my-skill\n"
            "version: 1.0.0\n"
            "source_repo: https://github.com/foo/bar\n"
            "language: python\n"
            "description: Compiles things from sources.\n"
            "forge_tier: Forge\n"
            "created: 2026-05-15\n"  # UNQUOTED → parses as a YAML date object
            "created_by: armel\n"
            "scope:\n"
            "  type: public-api\n"
            "  include: ['src/**']\n"
            "  exclude: []\n"
            "  notes: ''\n",
            encoding="utf-8",
        )
        result = _run_cli(str(brief_path))
        assert result.returncode == 1
        assert "Traceback" not in result.stderr
        payload = json.loads(result.stdout)  # would raise if the process crashed
        assert payload["valid"] is False
        assert payload["halt_reason"] == "brief-invalid"
        assert any(e["field"] == "created" for e in payload["errors"])


class TestScopeTierAIncludeSchema:
    """skill-brief.v1.json: tier_a_include is optional but constrained when present.

    It is not merely a narrowing hint: with it, skf-test-skill's denominator
    deflation guard measures the stored count against the tier A set
    (`shared/references/source-access-protocol.md`). An empty or blank-item list would
    narrow nothing, so the schema refuses it rather than leaving the field
    unvalidated.
    """

    def test_legacy_brief_without_tier_a_include_validates(self) -> None:
        brief = _valid_brief()
        assert "tier_a_include" not in brief["scope"]
        result = mod.validate_brief(brief)
        assert result["valid"] is True
        assert result["errors"] == []

    def test_brief_with_tier_a_include_validates(self) -> None:
        brief = _valid_brief()
        brief["scope"]["tier_a_include"] = ["src/index.ts", "src/client.ts"]
        result = mod.validate_brief(brief)
        assert result["valid"] is True, result["errors"]
        assert result["errors"] == []

    def test_empty_tier_a_include_fails(self) -> None:
        brief = _valid_brief()
        brief["scope"]["tier_a_include"] = []
        result = mod.validate_brief(brief)
        assert result["valid"] is False
        assert any(e["field"].startswith("scope.tier_a_include") for e in result["errors"]), result["errors"]

    def test_blank_glob_fails(self) -> None:
        brief = _valid_brief()
        brief["scope"]["tier_a_include"] = ["src/index.ts", ""]
        result = mod.validate_brief(brief)
        assert result["valid"] is False
        assert any(e["field"].startswith("scope.tier_a_include") for e in result["errors"]), result["errors"]

    def test_non_string_glob_fails(self) -> None:
        brief = _valid_brief()
        brief["scope"]["tier_a_include"] = ["src/index.ts", 42]
        result = mod.validate_brief(brief)
        assert result["valid"] is False
        assert any(e["field"].startswith("scope.tier_a_include") for e in result["errors"]), result["errors"]

    def test_non_array_fails(self) -> None:
        brief = _valid_brief()
        brief["scope"]["tier_a_include"] = "src/index.ts"
        result = mod.validate_brief(brief)
        assert result["valid"] is False
        assert any(e["field"].startswith("scope.tier_a_include") for e in result["errors"]), result["errors"]


class TestComponentLibraryScopeSchema:
    """skill-brief.v1.json lists the component-library scope fields create-skill
    step 3d reads and writes back, and the amendments category it records
    them under (#605)."""

    SCHEMA = REPO_ROOT / "skills" / "bmod-skf" / "scripts" / "schemas" / "skill-brief.v1.json"
    PROSE_COPIES = (
        REPO_ROOT / "skills" / "bmod-skf" / "scripts" / "shared" / "references" / "skill-brief-schema.md",
        REPO_ROOT / "skills" / "skf-analyze-source" / "assets" / "skill-brief-schema.md",
    )

    @staticmethod
    def _component_brief() -> dict:
        brief = _valid_brief()
        brief["scope"]["type"] = "component-library"
        brief["scope"]["registry_path"] = "registry/index.ts"
        brief["scope"]["ui_variants"] = [{"name": "shadcnui", "package": "packages/ui"}, {"name": "baseui"}]
        brief["scope"]["demo_patterns"] = ["**/examples/**", "**/*.stories.*"]
        brief["scope"]["amendments"] = [
            {"path": "llms.txt", "action": "promoted", "heuristic": "llms.txt", "reason": "r",
             "date": "2026-09-30", "workflow": "skf-create-skill"},
            {"path": "src/new/**", "action": "promoted", "category": "scope-expansion", "reason": "r",
             "evidence": "e", "date": "2026-09-30", "workflow": "skf-update-skill"},
            {"path": "**/examples/**", "action": "demo-excluded", "category": "demo-and-registry", "reason": "r",
             "evidence": "4 files", "date": "2026-10-01", "workflow": "skf-create-skill"},
        ]
        return brief

    def test_the_fields_and_every_category_validate(self) -> None:
        result = mod.validate_brief(self._component_brief())
        assert result["valid"] is True, result["errors"]

    def test_the_schema_only_adds_properties(self) -> None:
        """Briefs that validated before keep validating: a variant without a
        name and a category the docs do not list are not rejected (the
        fragment is `added`, not `breaking`)."""
        brief = self._component_brief()
        brief["scope"]["ui_variants"] = [{"package": "packages/ui"}]
        brief["scope"]["amendments"][2]["category"] = "demo-registry"
        result = mod.validate_brief(brief)
        assert result["valid"] is True, result["errors"]

    def test_legacy_brief_without_the_fields_validates(self) -> None:
        assert mod.validate_brief(_valid_brief())["valid"] is True

    @pytest.mark.parametrize("field, value", [
        ("registry_path", ""),
        ("demo_patterns", "**/examples/**"),
        ("demo_patterns", [""]),
        ("ui_variants", ["shadcnui"]),
        ("ui_variants", [{"name": ""}]),
    ], ids=["empty-registry-path", "demo-not-a-list", "blank-demo-glob", "variant-not-an-object", "blank-variant"])
    def test_malformed_fields_fail(self, field: str, value: object) -> None:
        brief = self._component_brief()
        brief["scope"][field] = value
        result = mod.validate_brief(brief)
        assert result["valid"] is False
        assert any(e["field"].startswith(f"scope.{field}") for e in result["errors"]), result["errors"]

    @pytest.mark.parametrize("value, valid", [("export", True), ("command", True), ("pattern", False)])
    def test_the_coverage_surface_is_export_or_command(self, value: str, valid: bool) -> None:
        """N07: the surface skf-test-skill scores a CLI skill on, an added property."""
        brief = _valid_brief()
        brief["scope"]["coverage_surface"] = value
        result = mod.validate_brief(brief)
        assert result["valid"] is valid, result["errors"]
        if not valid:
            assert any(e["field"].startswith("scope.coverage_surface") for e in result["errors"]), result["errors"]

    def test_a_nested_missing_field_is_named_by_its_path(self) -> None:
        brief = self._component_brief()
        brief["scope"]["rationale"] = {"recommended": "component-library", "chosen": "component-library",
                                       "accepted_recommendation": True, "heuristic": "registry",
                                       "recorded": "2026-10-01"}
        [error] = mod.validate_brief(brief)["errors"]
        assert error["field"] == "scope.rationale.reason"
        assert "missing required field `scope.rationale.reason`" in error["message"]
        # A top-level field keeps its bare name.
        del brief["name"]
        assert any(e["field"] == "name" for e in mod.validate_brief(brief)["errors"])

    def test_a_category_must_be_a_string(self) -> None:
        brief = self._component_brief()
        brief["scope"]["amendments"][2]["category"] = ["demo-and-registry"]
        result = mod.validate_brief(brief)
        assert result["valid"] is False
        assert any(e["field"].startswith("scope.amendments") for e in result["errors"]), result["errors"]

    def test_the_categories_are_the_documented_ones(self) -> None:
        """The schema's description and brief-skill's table name the same three."""
        schema = json.loads(self.SCHEMA.read_text(encoding="utf-8"))
        category = schema["properties"]["scope"]["properties"]["amendments"]["items"]["properties"]["category"]
        assert "enum" not in category
        documented = ["auth-doc", "scope-expansion", "demo-and-registry"]
        assert all(name in category["description"] for name in documented)
        doc = self.PROSE_COPIES[0].read_text(encoding="utf-8")
        [row] = [line for line in doc.splitlines() if line.startswith("| `category` |")]
        assert re.findall(r"`([a-z-]+)`", row.split("One of:", 1)[1].split(".", 1)[0]) == documented

    def test_both_prose_copies_document_the_fields(self) -> None:
        """brief-skill's copy lists them as optional fields; analyze-source's, which keeps only what
        its stages read (#1127), names them in its Scope Object block."""
        brief_skill, analyze_source = self.PROSE_COPIES
        text = brief_skill.read_text(encoding="utf-8")
        for field in ("registry_path", "ui_variants", "demo_patterns"):
            assert f"| `scope.{field}` |" in text, (brief_skill, field)
        scope = analyze_source.read_text(encoding="utf-8").split("## Scope Object", 1)[1].split("### Scope Types", 1)[0]
        for field in ("registry_path", "ui_variants", "demo_patterns"):
            assert f"# {field}:" in scope, (analyze_source, field)


# --------------------------------------------------------------------------
# batch: one run's brief contexts checked together (#1127)
# --------------------------------------------------------------------------


def _context(name: object, source_repo: object, **extra: object) -> dict:
    """A flat brief context as Analyze Source's generate-briefs writes one."""
    context = {"name": name, "target_version": None, "target_ref": None, "detected_version": None,
               "source_type": "source", "source_repo": source_repo, "language": "python",
               "description": "Helpers. Use when testing.", "forge_tier": "Forge", "created": "2026-11-13",
               "created_by": "armel", "scope_type": "full-library", "scope_include": ["src/**"],
               "scope_exclude": [], "scope_notes": ""}
    context.update(extra)
    return {key: value for key, value in context.items() if value is not ...}


def _write_contexts(folder: Path, contexts: dict[str, object]) -> list[str]:
    folder.mkdir(parents=True, exist_ok=True)
    paths = []
    for file_name, context in contexts.items():
        path = folder / file_name
        path.write_bytes(json.dumps(context).encode("utf-8"))
        paths.append(str(path))
    return paths


def _batch(*args: str, env: dict | None = None) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(SCRIPT_PATH), "batch", *args], capture_output=True,
                          check=False, env=env, timeout=60)


def _verdict(proc: subprocess.CompletedProcess) -> dict:
    payload = json.loads(proc.stdout.decode("utf-8"))
    assert set(payload) == {"valid", "errors", "warnings"}, payload
    assert payload["warnings"] == []
    for error in payload["errors"]:
        assert set(error) == {"context", "name", "field", "message"}, error
        assert error["message"].startswith("Brief validation failed: "), error
    return payload


class TestBatch:
    """skf-validate-brief-schema.py batch: the checks generate-briefs section 3b runs across a run's
    brief contexts, in place of the model's name, source, language and forge tier checks."""

    def test_a_clean_batch_passes(self, tmp_path: Path) -> None:
        local = tmp_path / "mono"
        local.mkdir()
        root = tmp_path / "run" / "source-2"
        root.mkdir(parents=True)
        contexts = _write_contexts(tmp_path / "run", {
            "brief-auth.json": _context("auth", str(local)),
            "brief-core.json": _context("core", "https://github.com/acme/core"),
        })
        proc = _batch("--contexts", *contexts, "--existing-skills", "billing",
                      "--project-paths", str(local), "https://github.com/acme/core",
                      "--scan-roots", str(local), str(root))
        assert proc.returncode == 0, proc.stderr
        assert _verdict(proc) == {"valid": True, "errors": [], "warnings": []}

    def test_a_name_another_brief_has_fails_on_the_second(self, tmp_path: Path) -> None:
        first, second = _write_contexts(tmp_path, {
            "brief-auth.json": _context("auth", str(tmp_path)),
            "brief-login.json": _context("auth", str(tmp_path)),
        })
        proc = _batch("--contexts", first, second)
        assert proc.returncode == 1
        [error] = _verdict(proc)["errors"]
        assert (error["context"], error["name"], error["field"]) == (second, "auth", "name")
        assert f"`{first}`" in error["message"] and f"`{second}`" in error["message"]

    def test_a_name_an_existing_skill_has_fails(self, tmp_path: Path) -> None:
        [path] = _write_contexts(tmp_path, {"brief-auth.json": _context("auth", str(tmp_path))})
        proc = _batch("--contexts", path, "--existing-skills", "billing", "auth")
        assert proc.returncode == 1
        [error] = _verdict(proc)["errors"]
        assert (error["context"], error["name"], error["field"]) == (path, "auth", "name")
        assert "existing skill" in error["message"] and "update-skill" in error["message"]

    def test_each_source_that_is_gone_fails_once(self, tmp_path: Path) -> None:
        gone_root = tmp_path / "run" / "source-1"  # never made
        contexts = _write_contexts(tmp_path / "run", {
            "brief-a.json": _context("a", str(tmp_path / "no-such-folder")),
            "brief-b.json": _context("b", "https://github.com/acme/other"),
            "brief-c.json": _context("c", "https://github.com/acme/core"),
            "brief-d.json": _context("d", str(tmp_path)),
        })
        proc = _batch("--contexts", *contexts, "--project-paths", "https://github.com/acme/core",
                      "--scan-roots", str(gone_root))
        assert proc.returncode == 1
        errors = _verdict(proc)["errors"]
        assert [(e["name"], e["field"]) for e in errors] == [("a", "source_repo"), ("b", "source_repo"),
                                                              ("c", "source_repo")]
        assert "neither an existing folder nor a project path" in errors[0]["message"]
        assert "neither an existing folder nor a project path" in errors[1]["message"]
        assert f"`{gone_root}`" in errors[2]["message"]
        assert "Restore that folder, or make the scan root again" in errors[2]["message"]

    def test_a_home_relative_source_is_expanded(self, tmp_path: Path) -> None:
        (tmp_path / "home" / "code" / "mono").mkdir(parents=True)
        [path] = _write_contexts(tmp_path / "run", {"brief-a.json": _context("a", "~/code/mono")})
        env = {**os.environ, "HOME": str(tmp_path / "home"), "USERPROFILE": str(tmp_path / "home")}
        proc = _batch("--contexts", path, env=env)
        assert proc.returncode == 0, proc.stdout
        assert _verdict(proc)["valid"] is True

    def test_no_language_or_forge_tier_check(self, tmp_path: Path) -> None:
        """A language outside skf-detect-language.py's set, or a tier forge-tier.yaml does not hold
        (a tier_override), is no batch error: the schema accepts any non-empty language."""
        [path] = _write_contexts(tmp_path, {
            "brief-a.json": _context("a", str(tmp_path), language="zig", forge_tier="Deep")})
        proc = _batch("--contexts", path)
        assert proc.returncode == 0, proc.stdout
        assert _verdict(proc)["valid"] is True

    def test_a_value_that_is_absent_or_no_string_is_left_to_the_schema(self, tmp_path: Path) -> None:
        contexts = _write_contexts(tmp_path, {
            "brief-a.json": _context(..., ...),
            "brief-b.json": _context(["auth"], 42),
            "brief-c.json": _context("", ""),
            "brief-d.json": _context("", ""),
        })
        proc = _batch("--contexts", *contexts)
        assert proc.returncode == 0, proc.stdout
        assert _verdict(proc)["errors"] == []

    @pytest.mark.parametrize("case, named", [
        ("paths-without-roots", b"give one scan root per project path"),
        ("a-json-array", b"is not a JSON object"),
        ("not-json", b"is not JSON"),
        ("missing-file", b"cannot be read"),
    ])
    def test_a_usage_error_exits_2_with_nothing_on_stdout(self, tmp_path: Path, case: str, named: bytes) -> None:
        [path] = _write_contexts(tmp_path, {"brief-a.json": _context("a", str(tmp_path))})
        args = ["--contexts", path]
        if case == "paths-without-roots":
            args += ["--project-paths", str(tmp_path), "https://github.com/acme/core", "--scan-roots", str(tmp_path)]
        elif case == "a-json-array":
            Path(path).write_bytes(b'[{"name": "a"}]')
        elif case == "not-json":
            Path(path).write_bytes(b"name: a\n")
        else:
            args = ["--contexts", str(tmp_path / "brief-gone.json")]
        proc = _batch(*args)
        assert proc.returncode == 2
        assert proc.stdout == b""
        assert named in proc.stderr, proc.stderr

    def test_an_unexpanded_pattern_is_expanded_in_sorted_order(self, tmp_path: Path) -> None:
        """A shell that expands no glob passes `brief-*.json` as written: the script reads every match,
        sorted, so the later file in that order is the one a shared name is reported on."""
        _write_contexts(tmp_path, {
            "brief-zeta.json": _context("auth", str(tmp_path)),
            "brief-alpha.json": _context("auth", str(tmp_path)),
            "notes.json": _context("auth", str(tmp_path)),
        })
        proc = _batch("--contexts", str(tmp_path / "brief-*.json"))
        assert proc.returncode == 1
        [error] = _verdict(proc)["errors"]
        assert Path(error["context"]).name == "brief-zeta.json"
        assert "brief-alpha.json" in error["message"]
        none = _batch("--contexts", str(tmp_path / "brief-?.json"))
        assert none.returncode == 2 and none.stdout == b"" and b"matches no file" in none.stderr

    def test_only_the_file_name_of_an_unexpanded_pattern_is_a_pattern(self, tmp_path: Path) -> None:
        """A run folder under a project root named `proj[1]` is read as written, not as a character class."""
        folder = tmp_path / "proj[1]" / "run"
        _write_contexts(folder, {"brief-a.json": _context("a", str(tmp_path)),
                                 "brief-b.json": _context("b", str(tmp_path))})
        proc = _batch("--contexts", str(folder / "brief-*.json"))
        assert proc.returncode == 0, proc.stderr
        assert _verdict(proc)["valid"] is True

    def test_the_path_cli_help_names_the_batch(self) -> None:
        proc = _run_cli("--help")
        assert proc.returncode == 0
        assert "`batch --help` lists its options" in " ".join(proc.stdout.split())  # the help wraps

    def test_only_a_first_argument_batch_runs_the_batch(self, tmp_path: Path) -> None:
        """`batch` first runs the batch; the path CLI is unchanged: a brief file named batch, given as
        a path, and an inline YAML text `batch` go through the single-brief check as before."""
        [context] = _write_contexts(tmp_path / "run", {"brief-a.json": _context("a", str(tmp_path))})
        proc = _batch("--contexts", context)
        assert proc.returncode == 0, proc.stderr
        assert _verdict(proc)["valid"] is True
        brief = tmp_path / "batch"
        brief.write_text(_valid_yaml_text(), encoding="utf-8")
        proc = _run_cli(str(brief))
        assert proc.returncode == 0, proc.stderr
        assert json.loads(proc.stdout)["brief"]["name"] == "my-skill"
        inline = _run_cli("--yaml", "batch")
        assert inline.returncode == 1
        assert json.loads(inline.stdout)["halt_reason"] == "brief-malformed"
