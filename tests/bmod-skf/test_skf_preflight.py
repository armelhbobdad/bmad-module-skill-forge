#!/usr/bin/env python3
"""Tests for skf-preflight.py, and for the Ferris activation that runs it.

The script reads SKF's config only through BMAD v7's resolver, so each test
builds a v7 project (`_bmad/config.toml` and a copy of the resolver, from
test/fixtures/bmad-v7/). Ferris (skills/skf-forger/SKILL.md) runs the script,
so its prose contract is checked here too: the call it makes runs as
written, it reads only fields the script prints and binds each folder from
its resolved path, its halts name the `bmad setup skf` remedy the way the
script and skf-init-forge do, WS reads one forge-status.py call, its menu and the
lifecycle knowledge fragment show the pipeline aliases the parser expands
with their arguments, and the knowledge fragments count the workflows there
are.
"""

from __future__ import annotations

import ast
import contextlib
import importlib.util
import json
import os
import re
import shlex
import stat
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

REPO = Path(__file__).parents[2]
SCRIPT = REPO / "skills" / "bmod-skf" / "scripts" / "skf-preflight.py"

spec = importlib.util.spec_from_file_location("skf_preflight", SCRIPT)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
run_preflight = mod.run_preflight

_v7_spec = importlib.util.spec_from_file_location("v7_project", REPO / "test" / "fixtures" / "bmad-v7" / "v7_project.py")
v7 = importlib.util.module_from_spec(_v7_spec)
_v7_spec.loader.exec_module(v7)

CORE_KEYS = ("project_name", "output_folder")


@pytest.fixture(autouse=True)
def isolated_home(tmp_path_factory, monkeypatch):
    """BMAD's resolver also reads the skill records under HOME, and git reads HOME's config for user.name."""
    home = tmp_path_factory.mktemp("home")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.delenv("GIT_CONFIG_GLOBAL", raising=False)
    return home


def make_project(tmpdir, config=None, sidecar=True, preferences=None, forge_tier=None, **v7_options):
    """A v7 project: `config` holds [core] and [modules.skf] keys in one dict (v7.CORE and v7.SKF by default)."""
    import yaml

    root = Path(tmpdir)
    if config is None:
        core, skf = dict(v7.CORE), dict(v7.SKF)
    else:
        core = {key: value for key, value in config.items() if key in CORE_KEYS}
        skf = {key: value for key, value in config.items() if key not in CORE_KEYS}
    v7.make_v7_project(root, core=core, skf=skf, **v7_options)

    sidecar_dir = root / "_bmad" / "_memory" / "forger-sidecar"
    if sidecar:
        sidecar_dir.mkdir(parents=True, exist_ok=True)
    if sidecar and preferences is not None:
        with open(sidecar_dir / "preferences.yaml", "w", encoding="utf-8") as f:
            yaml.dump(preferences, f)
    if sidecar and forge_tier is not None:
        with open(sidecar_dir / "forge-tier.yaml", "w", encoding="utf-8") as f:
            yaml.dump(forge_tier, f)
    return root


def git_user(root, name):
    subprocess.run(["git", "init", "-q", str(root)], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(root), "config", "user.name", name], check=True, capture_output=True)


class TestPreflightHappyPath:
    """Suite 1: Happy path -- full config + sidecar."""

    def test_status_ok(self, tmp_path):
        root = make_project(
            tmp_path,
            preferences={"passive_context": True},
            forge_tier={"tier": "Forge+", "tier_detected_at": "2026-04-08"},
        )
        result = run_preflight(str(root))
        assert result["status"] == "ok"
        assert result["warnings"] == []

    def test_project_name_resolved(self, tmp_path):
        root = make_project(
            tmp_path,
            preferences={"passive_context": True},
            forge_tier={"tier": "Forge+", "tier_detected_at": "2026-04-08"},
        )
        result = run_preflight(str(root))
        assert result["config"]["project_name"] == "test-project"

    def test_author_name_comes_from_git(self, tmp_path):
        root = make_project(tmp_path)
        git_user(root, "TestUser")
        assert run_preflight(str(root))["config"]["author_name"] == "TestUser"

    def test_author_name_is_empty_when_git_has_none(self, tmp_path):
        root = make_project(tmp_path)
        config = run_preflight(str(root))["config"]
        assert config["author_name"] == ""
        for gone in ("user_name", "communication_language", "document_output_language", "config_path"):
            assert gone not in config, gone

    def test_health_check_and_ides_pass_through(self, tmp_path):
        root = make_project(tmp_path, config={**v7.CORE, **v7.SKF, "health_check_repo": "",
                                              "health_check_autosubmit": True, "ides": ["claude-code", "cursor"]})
        config = run_preflight(str(root))["config"]
        assert config["health_check_repo"] == ""
        assert config["health_check_autosubmit"] is True
        assert config["ides"] == ["claude-code", "cursor"]
        assert config["snippet_skill_root_override"] == ""

    @pytest.mark.parametrize("base, custom, user, reads", [
        (["claude-code"], ["cursor"], None, ["claude-code", "cursor"]),
        (["claude-code"], ["cursor"], ["codex"], ["claude-code", "cursor", "codex"]),
        (["claude-code"], None, ["cursor"], ["claude-code", "cursor"]),
        ("claude-code", ["cursor"], ["codex"], ["cursor", "codex"]),
        (["claude-code"], ["cursor"], "codex, windsurf", ["codex", "windsurf"]),
    ], ids=["team-over-base", "three-lists", "user-over-base", "list-over-the-seeded-string", "string-over-lists"])
    def test_an_ides_list_adds_to_the_lists_below_it(self, tmp_path, base, custom, user, reads):
        """BMAD's resolver appends a list to the list a lower config file sets, lowest first, and lets any other
        value replace it; the preflight reads the joined list (#1315)."""
        root = make_project(tmp_path, config={**v7.CORE, **v7.SKF, "ides": base})
        folder = root / "_bmad" / "custom"
        folder.mkdir(parents=True, exist_ok=True)
        for name, value in (("config.toml", custom), ("config.user.toml", user)):
            if value is not None:
                (folder / name).write_text(v7.toml_table("modules.skf", {"ides": value}), encoding="utf-8")
        assert run_preflight(str(root))["config"]["ides"] == reads

    @pytest.mark.parametrize("value, shown", [('["owner/repo"]', '["owner/repo"]'),
                                              ('{ owner = "o", repo = "r" }', '{"owner": "o", "repo": "r"}'),
                                              ("[]", "[]"), ("{}", "{}")],
                             ids=["array", "table", "empty-array", "empty-table"])
    def test_a_table_or_array_health_check_repo_is_its_json_text(self, tmp_path, value, shown):
        """Never "": the health check reads "" as off, so a repository written as a table or an array would turn
        the check off where it is invalid."""
        skf = {key: v for key, v in v7.SKF.items() if key != "health_check_repo"}
        raw = (v7.toml_table("core", v7.CORE) + "\n" + v7.toml_table("modules.skf", skf)
               + f"health_check_repo = {value}\n")
        root = make_project(tmp_path, raw_config=raw)
        assert run_preflight(str(root))["config"]["health_check_repo"] == shown
        assert mod.load_config(str(root))["config"]["health_check_repo"] == shown

    def test_tier_forge_plus(self, tmp_path):
        root = make_project(
            tmp_path,
            preferences={"passive_context": True},
            forge_tier={"tier": "Forge+", "tier_detected_at": "2026-04-08"},
        )
        result = run_preflight(str(root))
        assert result["derived"]["tier"] == "Forge+"

    def test_a_set_compact_greeting_is_ignored(self, tmp_path):
        """#1171: the preference is gone, so a value left in preferences.yaml
        changes nothing, no derived field carries it, and neither Ferris nor
        the docs name it: a returning user always gets the menu."""
        root = make_project(
            tmp_path,
            preferences={"compact_greeting": True},
            forge_tier={"tier": "Forge+", "tier_detected_at": "2026-04-08"},
        )
        result = run_preflight(str(root))
        assert result["status"] == "ok"
        assert result["derived"] == {"tier": "Forge+", "tier_source": "detected", "headless_mode": False,
                                     "offer_fresh_session": False, "is_first_run": False}
        for path in (FORGER_SKILL, SCRIPT, REPO / "skills" / "bmod-skf" / "scripts" / "forger" / "preferences.yaml",
                     REPO / "docs" / "agents.md", REPO / "docs" / "getting-started.md"):
            assert "compact_greeting" not in _read(path), path
        assert "Otherwise, present the menu." in _step("Greet, then dispatch or wait.")

    def test_not_first_run(self, tmp_path):
        root = make_project(
            tmp_path,
            preferences={"passive_context": True},
            forge_tier={"tier": "Forge+", "tier_detected_at": "2026-04-08"},
        )
        result = run_preflight(str(root))
        assert result["derived"]["is_first_run"] is False

    def test_tier_source_detected(self, tmp_path):
        root = make_project(
            tmp_path,
            preferences={"passive_context": True},
            forge_tier={"tier": "Forge+", "tier_detected_at": "2026-04-08"},
        )
        result = run_preflight(str(root))
        assert result["derived"]["tier_source"] == "detected"


class TestPreflightMissingConfig:
    """Suite 2: SKF not set up: CONFIG_MISSING, or CONFIG_LEGACY when SKF 12's config is the only one."""

    def test_hard_halt_on_an_empty_project(self, tmp_path):
        result = run_preflight(str(tmp_path))
        assert result["status"] == "hard-halt"
        assert result["code"] == "CONFIG_MISSING"

    @pytest.mark.parametrize("options", [
        {"resolver": False},
        {"config_toml": False},
        {"skf": None},
    ], ids=["no-resolver", "no-config-toml", "no-skf-table"])
    def test_each_missing_piece_is_config_missing(self, tmp_path, options):
        root = v7.make_v7_project(tmp_path, **options)
        result = run_preflight(str(root))
        assert (result["status"], result["code"]) == ("hard-halt", "CONFIG_MISSING")

    def test_a_table_with_only_the_record_defaults_is_not_set_up(self, tmp_path):
        """The resolver merges an installed record's defaults: without the two setup answers, SKF is not set up."""
        defaults = {key: v7.SKF[key] for key in ("sidecar_path", "health_check_repo")}
        root = v7.make_v7_project(tmp_path, skf=defaults)
        result = run_preflight(str(root))
        assert result["code"] == "CONFIG_MISSING"
        assert "only the defaults" in result["error"]

    def test_error_names_the_bmad_remedy(self, tmp_path):
        error = run_preflight(str(tmp_path))["error"]
        assert "SKF is not set up in this project" in error
        assert "bmad setup skf" in error
        for gone in ("npx bmad-module-skill-forge install", "npx bmad-method@6 install", "config.yaml"):
            assert gone not in error, gone

    @pytest.mark.parametrize("options", [
        {"resolver": False, "config_toml": False},
        {"skf": None},
    ], ids=["skf-12-only", "v7-without-skf"])
    def test_an_skf_12_config_alone_is_config_legacy(self, tmp_path, options):
        root = v7.make_v7_project(tmp_path, legacy=True, **options)
        result = run_preflight(str(root))
        assert (result["status"], result["code"]) == ("hard-halt", "CONFIG_LEGACY")
        assert "bmad setup skf, then bmad migrate skf" in result["error"]
        assert str(root.resolve() / "_bmad" / "skf" / "config.yaml") in result["error"]

    def test_the_skf_12_file_is_never_read(self, tmp_path):
        """Its values (user_name: Dev, skills_output_folder: skills) reach no field."""
        root = make_project(tmp_path, legacy=True)
        result = run_preflight(str(root))
        assert result["status"] == "ok"
        assert result["config"]["author_name"] == ""
        assert result["config"]["skills_output_folder"] == "{project-root}/skills"

    def test_skf_12_files_beside_the_new_config_warn(self, tmp_path):
        root = make_project(tmp_path, legacy=True)
        [warning] = run_preflight(str(root))["warnings"]
        assert "SKF 12 files remain in this project" in warning
        assert "bmad migrate skf" in warning


class TestPreflightMalformedConfig:
    """Suite 2b: a config.toml that is there but that BMAD's resolver cannot read."""

    def test_invalid_toml(self, tmp_path):
        root = make_project(tmp_path, raw_config="[core\nproject_name = 1\n")
        result = run_preflight(str(root))
        assert result["status"] == "hard-halt"
        assert result["code"] == "CONFIG_MALFORMED"
        assert "BMAD's config resolver failed" in result["error"]
        assert "\n" not in result["error"]

    def test_names_no_setup_remedy(self, tmp_path):
        """Setting SKF up again would not repair the file."""
        root = make_project(tmp_path, raw_config="[core\n")
        error = run_preflight(str(root))["error"]
        assert "bmad setup skf" not in error
        assert "Repair the BMAD config file it names" in error

    def test_folder_in_place_of_the_file(self, tmp_path):
        root = make_project(tmp_path, config_toml=False)
        (root / "_bmad" / "config.toml").mkdir()
        assert run_preflight(str(root))["code"] == "CONFIG_MALFORMED"

    def test_a_resolver_that_crashes(self, tmp_path):
        root = make_project(tmp_path)
        (root / "_bmad" / "scripts" / "resolve_config.py").write_text("raise SystemExit('boom')\n", encoding="utf-8")
        result = run_preflight(str(root))
        assert result["code"] == "CONFIG_MALFORMED"
        assert "boom" in result["error"]


class TestPreflightMissingSidecar:
    """Suite 3: Missing sidecar directory (without --allow-missing-sidecar)."""

    def test_hard_halt_on_missing_sidecar(self, tmp_path):
        root = make_project(tmp_path, sidecar=False)
        result = run_preflight(str(root))
        assert result["status"] == "hard-halt"

    def test_code_sidecar_missing(self, tmp_path):
        root = make_project(tmp_path, sidecar=False)
        result = run_preflight(str(root))
        assert result["code"] == "SIDECAR_MISSING"
        assert result["config"]["project_name"] == "test-project"


class TestPreflightFirstRun:
    """Suite 4: First run -- no forge-tier."""

    def test_status_ok(self, tmp_path):
        root = make_project(tmp_path)
        result = run_preflight(str(root))
        assert result["status"] == "ok"

    def test_is_first_run(self, tmp_path):
        root = make_project(tmp_path)
        result = run_preflight(str(root))
        assert result["derived"]["is_first_run"] is True

    def test_tier_none(self, tmp_path):
        root = make_project(tmp_path)
        result = run_preflight(str(root))
        assert result["derived"]["tier"] is None


class TestPreflightTierOverride:
    """Suite 5: Tier override."""

    def test_status_ok(self, tmp_path):
        root = make_project(
            tmp_path,
            preferences={"tier_override": "Deep"},
            forge_tier={"tier": "Quick"},
        )
        result = run_preflight(str(root))
        assert result["status"] == "ok"

    def test_tier_deep_override(self, tmp_path):
        root = make_project(
            tmp_path,
            preferences={"tier_override": "Deep"},
            forge_tier={"tier": "Quick"},
        )
        result = run_preflight(str(root))
        assert result["derived"]["tier"] == "Deep"

    def test_tier_source_override(self, tmp_path):
        root = make_project(
            tmp_path,
            preferences={"tier_override": "Deep"},
            forge_tier={"tier": "Quick"},
        )
        result = run_preflight(str(root))
        assert result["derived"]["tier_source"] == "override"

    def test_an_override_before_any_sf_run_is_a_tier(self, tmp_path):
        """SKF 12's installer seeded `tier: ~`, which a migrated sidecar keeps, and the workflows apply a valid
        `tier_override` over it, so Ferris's first-run gate reads `derived.tier`, not `is_first_run` (lane review
        finding 9)."""
        root = make_project(tmp_path, preferences={"tier_override": "Forge"}, forge_tier={"tier": None})
        derived = run_preflight(str(root))["derived"]
        assert (derived["tier"], derived["tier_source"], derived["is_first_run"]) == ("Forge", "override", True)


SETUP_ANSWERS = {key: v7.SKF[key] for key in ("skills_output_folder", "forge_data_folder")}


class TestPreflightLiteralSidecarPath:
    """Suite 6: Literal sidecar_path string."""

    def test_hard_halt_on_literal_sidecar_path(self, tmp_path):
        root = make_project(tmp_path, config={"project_name": "test", **SETUP_ANSWERS, "sidecar_path": "{sidecar_path}"})
        result = run_preflight(str(root))
        assert result["status"] == "hard-halt"

    def test_code_sidecar_undefined(self, tmp_path):
        root = make_project(tmp_path, config={"project_name": "test", **SETUP_ANSWERS, "sidecar_path": "{sidecar_path}"})
        result = run_preflight(str(root))
        assert result["code"] == "SIDECAR_UNDEFINED"
        assert "[modules.skf]" in result["error"]
        assert result["config"]["project_name"] == "test"

    def test_no_sidecar_path_at_all(self, tmp_path):
        root = make_project(tmp_path, config={"project_name": "test", **SETUP_ANSWERS})
        result = run_preflight(str(root))
        assert result["code"] == "SIDECAR_UNDEFINED"
        assert "sidecar_path is not defined in [modules.skf]" in result["error"]


class TestPreflightAllowMissingSidecar:
    """Suite 7: --allow-missing-sidecar reads a missing sidecar folder as empty defaults."""

    def test_status_ok(self, tmp_path):
        root = make_project(tmp_path, sidecar=False)
        result = run_preflight(str(root), allow_missing_sidecar=True)
        assert result["status"] == "ok"

    def test_empty_defaults(self, tmp_path):
        root = make_project(tmp_path, sidecar=False)
        result = run_preflight(str(root), allow_missing_sidecar=True)
        assert result["sidecar"] == {"missing": True, "preferences": {}, "forge_tier": {}}
        assert result["derived"] == {
            "tier": None,
            "tier_source": None,
            "headless_mode": False,
            "offer_fresh_session": False,
            "is_first_run": True,
        }

    def test_sidecar_path_resolved(self, tmp_path):
        root = make_project(tmp_path, sidecar=False)
        result = run_preflight(str(root), allow_missing_sidecar=True)
        expected = root.resolve() / "_bmad" / "_memory" / "forger-sidecar"
        assert result["config"]["sidecar_path_resolved"] == str(expected)

    def test_relative_sidecar_path_resolves_from_the_project_root(self, tmp_path):
        root = make_project(tmp_path, sidecar=False, config={**SETUP_ANSWERS, "sidecar_path": "_bmad/_memory/forger-sidecar"})
        result = run_preflight(str(root), allow_missing_sidecar=True)
        expected = root.resolve() / "_bmad" / "_memory" / "forger-sidecar"
        assert result["config"]["sidecar_path_resolved"] == str(expected)

    def test_existing_sidecar_is_read_as_usual(self, tmp_path):
        root = make_project(
            tmp_path,
            preferences={"headless_mode": True},
            forge_tier={"tier": "Forge"},
        )
        result = run_preflight(str(root), allow_missing_sidecar=True)
        assert result["sidecar"]["missing"] is False
        assert result["derived"]["tier"] == "Forge"
        assert result["derived"]["headless_mode"] is True

    def test_undefined_sidecar_path_still_halts(self, tmp_path):
        root = make_project(tmp_path, config={"project_name": "test", **SETUP_ANSWERS, "sidecar_path": "{sidecar_path}"})
        result = run_preflight(str(root), allow_missing_sidecar=True)
        assert result["code"] == "SIDECAR_UNDEFINED"

    def test_missing_config_still_halts(self, tmp_path):
        result = run_preflight(str(tmp_path), allow_missing_sidecar=True)
        assert result["code"] == "CONFIG_MISSING"


RETURNING_USER = {
    "preferences": {"passive_context": False, "headless_mode": True},
    "forge_tier": {"tier": "Forge"},
}


class TestPreflightProjectRootPlaceholder:
    """Suite 7b: folder values that start with {project-root} (#608), as `bmad setup skf` writes them."""

    @pytest.mark.parametrize("allow", [False, True])
    def test_sidecar_is_found_and_read(self, tmp_path, allow):
        root = make_project(tmp_path, **RETURNING_USER)
        result = run_preflight(str(root), allow_missing_sidecar=allow)
        assert result["status"] == "ok"
        assert result["sidecar"]["missing"] is False
        expected = root.resolve() / "_bmad" / "_memory" / "forger-sidecar"
        assert result["config"]["sidecar_path_resolved"] == str(expected)
        assert result["derived"] == {
            "tier": "Forge",
            "tier_source": "detected",
            "headless_mode": True,
            "offer_fresh_session": False,
            "is_first_run": False,
        }

    def test_folders_resolve_to_absolute_paths(self, tmp_path):
        root = make_project(tmp_path, **RETURNING_USER)
        config = run_preflight(str(root))["config"]
        base = root.resolve()
        assert config["output_folder_resolved"] == str(base / "_bmad-output")
        assert config["skills_output_folder_resolved"] == str(base / "skills")
        assert config["forge_data_folder_resolved"] == str(base / "forge-data")
        # The raw values stay as [modules.skf] holds them.
        assert config["skills_output_folder"] == "{project-root}/skills"

    def test_relative_values_resolve_the_same_way(self, tmp_path):
        root = make_project(tmp_path, config={
            "skills_output_folder": "skills",
            "forge_data_folder": "forge-data",
            "sidecar_path": "_bmad/_memory/forger-sidecar",
        })
        config = run_preflight(str(root))["config"]
        assert config["skills_output_folder_resolved"] == str(root.resolve() / "skills")
        assert config["forge_data_folder_resolved"] == str(root.resolve() / "forge-data")
        assert config["output_folder_resolved"] == ""

    def test_a_custom_override_wins(self, tmp_path):
        """`_bmad/custom/config.toml` is where a user sets a value by hand: the resolver merges it over setup's."""
        root = make_project(tmp_path)
        custom = root / "_bmad" / "custom"
        custom.mkdir(parents=True)
        (custom / "config.toml").write_text('[modules.skf]\nskills_output_folder = "{project-root}/my-skills"\n',
                                            encoding="utf-8")
        config = run_preflight(str(root))["config"]
        assert config["skills_output_folder_resolved"] == str(root.resolve() / "my-skills")

    @pytest.mark.parametrize(("value", "expected"), [
        ("{project-root}/skills", "skills"),
        ("{project-root}\\skills", "skills"),
        ("{project-root}//skills/", "skills"),
        ("./skills", "skills"),
        ("{project-root}", ""),
    ])
    def test_folder_value_forms(self, tmp_path, value, expected):
        root = tmp_path.resolve()
        assert mod.resolve_folder(value, root) == (str(root / expected), None)

    def test_absolute_and_empty_values(self, tmp_path):
        root = tmp_path.resolve()
        elsewhere = str(root / "elsewhere")
        assert mod.resolve_folder(elsewhere, root / "project") == (elsewhere, None)
        assert mod.resolve_folder("", root) == ("", None)
        assert mod.resolve_folder(None, root) == ("", None)

    @pytest.mark.parametrize(("value", "placeholder"), [
        ("{project-root}/{value}", "{value}"),
        ("{sidecar_path}", "{sidecar_path}"),
        ("{project-root}/_bmad/{value}", "{value}"),
        # With no separator after it, {project-root} is not the root.
        ("{project-root}_bmad/_memory/forger-sidecar", "{project-root}"),
    ])
    def test_unfilled_placeholder_halts_even_with_the_flag(self, tmp_path, value, placeholder):
        """Checked before the folder test, so the flag cannot turn it into a first run."""
        root = make_project(tmp_path, config={**SETUP_ANSWERS, "sidecar_path": value}, **RETURNING_USER)
        result = run_preflight(str(root), allow_missing_sidecar=True)
        assert result["status"] == "hard-halt"
        assert result["code"] == "SIDECAR_UNDEFINED"
        assert f"sidecar_path holds the placeholder {placeholder} in [modules.skf]" in result["error"]

    @pytest.mark.parametrize("value", ["{project-root}/{value}", "{sidecar_path}",
                                       "{project-root}_bmad/_memory/forger-sidecar"])
    def test_a_placeholder_names_only_the_remedies_that_change_it(self, tmp_path, value):
        """`bmad setup skf` keeps an existing value, so it is no remedy for the placeholder BMAD v6's installer
        left: the error names the custom config line, ready to paste, and Skill Forge's migration, which
        repairs it."""
        root = make_project(tmp_path, config={**SETUP_ANSWERS, "sidecar_path": value})
        error = run_preflight(str(root), allow_missing_sidecar=True)["error"]
        assert "ask the bmad skill to run bmad setup skf" not in error.lower()
        assert "in [modules.skf], which bmad setup skf keeps." in error
        assert ('Set sidecar_path = "{project-root}/_bmad/_memory/forger-sidecar" under [modules.skf] in '
                "_bmad/custom/config.toml, or run Skill Forge's migration "
                "(npx bmad-module-skill-forge@14 migrate --dry-run, then the same with --yes, from the project "
                "folder), and retry.") in error

    @pytest.mark.parametrize("config", [{"sidecar_path": ""}, {"sidecar_path": ["_bmad/_memory/forger-sidecar"]}, {}],
                             ids=["empty", "array", "absent"])
    def test_an_undefined_sidecar_path_names_the_remedies_of_a_placeholder(self, tmp_path, config):
        """`bmad setup skf` writes the default only for a key that is absent, and keeps an empty one, so the
        error never names it: it names the custom config line and the migration, which repair every case, as
        docs/troubleshooting.md does."""
        root = make_project(tmp_path, config={**SETUP_ANSWERS, **config})
        error = run_preflight(str(root), allow_missing_sidecar=True)["error"]
        assert error == ("Cannot initialize. sidecar_path is not defined in [modules.skf]. Set sidecar_path = "
                         '"{project-root}/_bmad/_memory/forger-sidecar" under [modules.skf] in '
                         "_bmad/custom/config.toml, or run Skill Forge's migration "
                         "(npx bmad-module-skill-forge@14 migrate --dry-run, then the same with --yes, from the "
                         "project folder), and retry. If _bmad/custom/config.user.toml sets sidecar_path, set it "
                         "there instead: that file overrides the others, and the migration does not write it.")
        assert "bmad setup skf" not in error
        assert mod.DEFAULT_SIDECAR_PATH == tomllib.loads(
            (REPO / "skills" / "bmod-skf" / "bmod.toml").read_text(encoding="utf-8"))["bmod"]["config_defaults"][
            "sidecar_path"]

    @pytest.mark.parametrize("value", ["{project-root}/{value}", ""], ids=["placeholder", "empty"])
    def test_following_the_undefined_advice_reads_the_sidecar(self, tmp_path, value):
        root = make_project(tmp_path, config={**SETUP_ANSWERS, "sidecar_path": value}, **RETURNING_USER)
        error = run_preflight(str(root), allow_missing_sidecar=True)["error"]
        line = re.search(r'Set (sidecar_path = "\S+?") under \[modules\.skf\] in _bmad/custom/config\.toml',
                         error).group(1)
        custom = root / "_bmad" / "custom"
        custom.mkdir(parents=True)
        (custom / "config.toml").write_text(f"[modules.skf]\n{line}\n", encoding="utf-8")
        result = run_preflight(str(root), allow_missing_sidecar=True)
        assert result["status"] == "ok"
        assert result["sidecar"]["missing"] is False
        assert result["derived"]["tier"] == "Forge"


class TestPreflightSidecarInUserLayer:
    """An unusable sidecar_path set in _bmad/custom/config.user.toml, the top layer: the line in
    _bmad/custom/config.toml and Skill Forge's migration both sit under it, so the error also says to set the line
    in that file when it sets sidecar_path (#1315). The script does not read the file to find out: override files
    are BMAD's resolver's to read (Toolsmith's custom-io rule). The helper CLI's migrate relays the same error as
    its config-error."""

    USER_REMEDY = ("If _bmad/custom/config.user.toml sets sidecar_path, set it there instead: that file overrides "
                   "the others, and the migration does not write it.")

    @staticmethod
    def user_layer(root, text):
        custom = root / "_bmad" / "custom"
        custom.mkdir(parents=True, exist_ok=True)
        (custom / "config.user.toml").write_text(text, encoding="utf-8")

    @pytest.mark.parametrize("text", [
        '[modules.skf]\nsidecar_path = ""\n',
        '[modules.skf]\nsidecar_path = "{project-root}/{value}"\n',
        'modules.skf.sidecar_path = ""\n',
    ], ids=["empty", "placeholder", "dotted"])
    def test_the_error_says_to_set_it_in_config_user_toml(self, tmp_path, text):
        root = make_project(tmp_path, **RETURNING_USER)
        self.user_layer(root, text)
        result = run_preflight(str(root), allow_missing_sidecar=True)
        assert result["code"] == "SIDECAR_UNDEFINED"
        assert result["error"].endswith(mod.SIDECAR_REMEDY)
        assert mod.SIDECAR_REMEDY.endswith(self.USER_REMEDY)

    def test_following_the_user_layer_advice_reads_the_sidecar(self, tmp_path):
        root = make_project(tmp_path, **RETURNING_USER)
        self.user_layer(root, '[modules.skf]\nsidecar_path = ""\n')
        error = run_preflight(str(root), allow_missing_sidecar=True)["error"]
        line = re.search(r'Set (sidecar_path = "\S+?") under \[modules\.skf\]', error).group(1)
        assert "If _bmad/custom/config.user.toml sets sidecar_path, set it there instead" in error
        self.user_layer(root, f"[modules.skf]\n{line}\n")
        assert run_preflight(str(root), allow_missing_sidecar=True)["status"] == "ok"

    def test_the_config_only_cli_prints_it(self, tmp_path):
        """The helper CLI's migrate runs --config-only and relays `error` as is."""
        root = make_project(tmp_path, **RETURNING_USER)
        self.user_layer(root, '[modules.skf]\nsidecar_path = ""\n')
        run = subprocess.run([sys.executable, str(SCRIPT), "--project-root", str(root), "--config-only"],
                             capture_output=True, text=True, encoding="utf-8")
        assert run.returncode == 1
        assert json.loads(run.stdout)["error"].endswith(self.USER_REMEDY)

    def test_the_script_names_no_override_file_to_read(self):
        """Toolsmith's custom-io rule, which CI's Toolsmith gate runs: no string literal without whitespace (a
        path, not a message) names _bmad/custom or a .user.toml file, so the script reads neither."""
        tree = ast.parse(SCRIPT.read_text(encoding="utf-8"))
        named = [node.value for node in ast.walk(tree)
                 if isinstance(node, ast.Constant) and isinstance(node.value, str)
                 and re.search(r"_bmad/custom|\.user\.toml", node.value)
                 and not any(char.isspace() for char in node.value)]
        assert named == []


class TestPreflightHeadlessMode:
    """Suite 8: derived.headless_mode mirrors preferences.yaml."""

    @pytest.mark.parametrize(("preferences", "expected"), [
        ({"headless_mode": True}, True),
        ({"headless_mode": False}, False),
        # Only a YAML boolean counts.
        ({"headless_mode": "true"}, False),
        ({"passive_context": True}, False),
    ])
    def test_headless_mode(self, tmp_path, preferences, expected):
        root = make_project(tmp_path, preferences=preferences, forge_tier={"tier": "Forge"})
        assert run_preflight(str(root))["derived"]["headless_mode"] is expected

    def test_false_without_a_preferences_file(self, tmp_path):
        root = make_project(tmp_path, forge_tier={"tier": "Forge"})
        result = run_preflight(str(root))
        assert result["sidecar"]["preferences"] == {}
        assert "preferences_error" not in result["sidecar"]
        assert result["derived"]["headless_mode"] is False


class TestPreflightOfferFreshSession:
    """Suite 8b: derived.offer_fresh_session, the opt-in to the forger's fresh-session question in a chain
    (14.x release policy: a question that can stop a chain ships opt-in), mirrors preferences.yaml."""

    @pytest.mark.parametrize(("preferences", "expected"), [
        ({"offer_fresh_session": True}, True),
        ({"offer_fresh_session": False}, False),
        # Only a YAML boolean counts, and the key alone turns it on: headless_mode does not.
        ({"offer_fresh_session": "true"}, False),
        ({"headless_mode": True}, False),
    ])
    def test_offer_fresh_session(self, tmp_path, preferences, expected):
        root = make_project(tmp_path, preferences=preferences, forge_tier={"tier": "Forge"})
        assert run_preflight(str(root))["derived"]["offer_fresh_session"] is expected

    def test_off_without_a_preferences_file_and_in_the_shipped_defaults(self, tmp_path):
        root = make_project(tmp_path, forge_tier={"tier": "Forge"})
        assert run_preflight(str(root))["derived"]["offer_fresh_session"] is False
        template = _read(REPO / "skills" / "bmod-skf" / "scripts" / "forger" / "preferences.yaml")
        assert re.search(r"^offer_fresh_session: false$", template, re.M)


class TestPreflightUnreadableSidecarFiles:
    """Suite 9: a sidecar file that does not load is reported, never a crash.
    A file that is not there yet is not an error."""

    def test_files_not_written_yet_read_as_empty(self, tmp_path):
        """The same shape as a missing folder under --allow-missing-sidecar,
        so an `*_error` field always means a file that is there but did not
        load."""
        root = make_project(tmp_path)
        result = run_preflight(str(root))
        assert result["status"] == "ok"
        assert result["sidecar"] == {"missing": False, "preferences": {}, "forge_tier": {}}
        assert result["derived"]["is_first_run"] is True

    def test_preferences_list(self, tmp_path):
        root = make_project(tmp_path, forge_tier={"tier": "Forge"})
        prefs = root / "_bmad" / "_memory" / "forger-sidecar" / "preferences.yaml"
        prefs.write_text("- headless_mode\n", encoding="utf-8")
        result = run_preflight(str(root))
        assert result["status"] == "ok"
        assert result["sidecar"]["preferences"] is None
        assert "Not a YAML mapping" in result["sidecar"]["preferences_error"]
        assert result["derived"]["headless_mode"] is False

    def test_forge_tier_scalar(self, tmp_path):
        root = make_project(tmp_path, preferences={})
        tier = root / "_bmad" / "_memory" / "forger-sidecar" / "forge-tier.yaml"
        tier.write_text("Forge\n", encoding="utf-8")
        result = run_preflight(str(root))
        assert result["status"] == "ok"
        assert "Not a YAML mapping" in result["sidecar"]["forge_tier_error"]
        assert result["derived"]["is_first_run"] is True


@contextlib.contextmanager
def cannot_search(folder):
    """Take every permission away from `folder`, then give them back."""
    mode = stat.S_IMODE(folder.stat().st_mode)
    folder.chmod(0)
    try:
        yield
    finally:
        folder.chmod(mode)


@pytest.mark.skipif(
    os.name == "nt" or (hasattr(os, "geteuid") and os.geteuid() == 0),
    reason="needs POSIX folder permissions that bind the user running the tests",
)
class TestPreflightFolderThatCannotBeSearched:
    """Suite 9b: a folder that cannot be searched is reported as JSON on every
    Python version. Path.exists() and Path.is_dir() raise for it on 3.12 and
    return False on 3.14."""

    def test_config_folder_is_malformed_not_missing(self, tmp_path):
        """The files are there, so setting SKF up again is the wrong remedy."""
        root = make_project(tmp_path)
        with cannot_search(root / "_bmad" / "scripts"):
            result = run_preflight(str(root))
        assert result["code"] == "CONFIG_MALFORMED"
        assert "Permission denied" in result["error"]
        assert "bmad setup skf" not in result["error"]

    @pytest.mark.parametrize("allow", [False, True])
    def test_sidecar_parent_reports_both_files(self, tmp_path, allow):
        """Not a missing folder, and not a first run the flag would hide."""
        root = make_project(tmp_path, **RETURNING_USER)
        with cannot_search(root / "_bmad" / "_memory"):
            result = run_preflight(str(root), allow_missing_sidecar=allow)
        assert result["status"] == "ok"
        assert result["sidecar"]["missing"] is False
        for key in ("preferences_error", "forge_tier_error"):
            assert result["sidecar"][key].startswith("Cannot read "), key
            assert "Permission denied" in result["sidecar"][key], key


def run_cli(*args):
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        capture_output=True, text=True, encoding="utf-8", timeout=60,
    )


class TestPreflightCli:
    """Suite 10: the command line."""

    def test_a_forge_tier_from_skf_1_with_unquoted_timestamps_prints_json(self, tmp_path):
        """#674: SKF 1.x wrote tier_detected_at and ccc_index.last_indexed
        unquoted, YAML reads them as datetimes, and the preflight crashed
        printing them, so setup and Ferris halted on a valid sidecar."""
        root = make_project(tmp_path)
        tier = root / "_bmad" / "_memory" / "forger-sidecar" / "forge-tier.yaml"
        tier.write_text(
            "tools:\n  ast_grep: true\ntier: Forge\n"
            "tier_detected_at: 2026-04-10T15:12:15Z\n"
            "ccc_index:\n  last_indexed: 2026-04-10\n  status: created\n",
            encoding="utf-8",
        )
        done = run_cli("--project-root", str(root))
        assert done.returncode == 0, done.stdout + done.stderr
        forge_tier = json.loads(done.stdout)["sidecar"]["forge_tier"]
        assert forge_tier["tier_detected_at"] == "2026-04-10T15:12:15+00:00"
        assert forge_tier["ccc_index"]["last_indexed"] == "2026-04-10"

    def test_a_value_json_cannot_print_still_fails(self):
        with pytest.raises(TypeError):
            mod._json_default(object())

    def test_allow_missing_sidecar_flag(self, tmp_path):
        root = make_project(tmp_path, sidecar=False)
        done = run_cli("--project-root", str(root), "--allow-missing-sidecar")
        assert done.returncode == 0, done.stdout + done.stderr
        assert json.loads(done.stdout)["sidecar"]["missing"] is True

    def test_missing_sidecar_halts_without_the_flag(self, tmp_path):
        root = make_project(tmp_path, sidecar=False)
        done = run_cli("--project-root", str(root))
        assert done.returncode == 1
        assert json.loads(done.stdout)["code"] == "SIDECAR_MISSING"

    def test_the_root_may_come_positionally_after_a_flag(self, tmp_path):
        root = make_project(tmp_path, sidecar=False)
        done = run_cli("--allow-missing-sidecar", str(root))
        assert done.returncode == 0, done.stdout + done.stderr
        assert json.loads(done.stdout)["status"] == "ok"

    @pytest.mark.parametrize("args", [
        [],
        ["--project-root", "a", "b"],
        ["--config-only", "--allow-missing-sidecar", "--project-root", "."],
        ["--config-only", "--helpers", ".", "--project-root", "."],
    ], ids=["no-root", "two-roots", "config-only-with-sidecar-flag", "config-only-with-helpers"])
    def test_usage_errors_exit_1_with_no_json(self, args):
        """A usage error keeps the script's documented exit code, 1, with the usage on stderr."""
        done = run_cli(*args)
        assert done.returncode == 1
        assert done.stdout == ""
        assert "usage:" in done.stderr

    def test_the_docstring_gives_the_usage_exit_code_the_parser_uses(self):
        """A caller that trusts the docstring reads a usage error's exit code right: 1, the hard halt's."""
        doc = " ".join(ast.get_docstring(ast.parse(SCRIPT.read_text(encoding="utf-8"))).split())
        assert "A usage error exits 1 too, with the usage on stderr and no JSON." in doc
        assert "Exit 2" not in doc and "exit 2" not in doc

    @pytest.mark.parametrize(("legacy", "code"), [(False, "CONFIG_MISSING"), (True, "CONFIG_LEGACY")])
    def test_both_halts_exit_1_with_their_json(self, tmp_path, legacy, code):
        root = v7.make_v7_project(tmp_path, resolver=False, config_toml=False, legacy=legacy)
        for extra in ([], ["--config-only"]):
            done = run_cli("--project-root", str(root), *extra)
            assert done.returncode == 1, extra
            result = json.loads(done.stdout)
            assert (result["status"], result["code"]) == ("hard-halt", code), extra


class TestPreflightConfigOnly:
    """Suite 11: --config-only, the call the workflows that read only the config make."""

    def test_prints_the_config_and_its_warnings_alone(self, tmp_path):
        root = make_project(tmp_path, sidecar=False, legacy=True)
        done = run_cli("--project-root", str(root), "--config-only")
        assert done.returncode == 0, done.stdout + done.stderr
        result = json.loads(done.stdout)
        assert set(result) == {"status", "config", "warnings"}
        assert result["status"] == "ok"
        assert result["config"]["forge_data_folder_resolved"] == str(root.resolve() / "forge-data")
        assert len(result["warnings"]) == 1

    def test_reads_no_sidecar(self, tmp_path):
        """A sidecar folder that is not there is no halt: the workflow reads its preferences itself, if at all."""
        root = make_project(tmp_path, sidecar=False)
        assert mod.load_config(str(root))["status"] == "ok"

    def test_still_checks_sidecar_path(self, tmp_path):
        root = make_project(tmp_path, config={**SETUP_ANSWERS, "sidecar_path": "{sidecar_path}"})
        done = run_cli("--project-root", str(root), "--config-only")
        assert done.returncode == 1
        assert json.loads(done.stdout)["code"] == "SIDECAR_UNDEFINED"

    def test_needs_no_pyyaml(self, tmp_path):
        """The resolver and the TOML it reads need only the standard library, so the config-only call runs on a
        bare interpreter (`-I -S`), where the full run reports the missing dependency instead of crashing."""
        root = make_project(tmp_path)
        bare = subprocess.run([sys.executable, "-I", "-S", str(SCRIPT), "--project-root", str(root), "--config-only"],
                              capture_output=True, text=True, encoding="utf-8", timeout=60)
        assert bare.returncode == 0, bare.stdout + bare.stderr
        assert json.loads(bare.stdout)["status"] == "ok"


# ---------------------------------------------------------------- --helpers (#1117)

INSTALLED = "{project-root}/_bmad/skf/scripts/"
RESOLVER = "skf-resolve-customization.py"


def helper(stem, name, prefix=INSTALLED):
    """A frontmatter `<stem>Helper` path for `name`, under the module root by default."""
    return f"{stem}Helper: '{prefix}{name}'\n"


def make_skill(root, stages):
    """A skill folder whose references/ holds each {relative path: frontmatter body}."""
    skill = Path(root) / "skill"
    for rel, frontmatter in stages.items():
        path = skill / "references" / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"---\n{frontmatter}---\n\n# {rel}\n", encoding="utf-8")
    return skill


def place(root, name, folder=("_bmad", "skf", "scripts")):
    """Put a stub helper under the installed module root, or under `folder`."""
    path = Path(root).joinpath(*folder, name)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("# stub\n", encoding="utf-8")


DETECT = helper("detectTools", "skf-detect-tools.py")


class TestPreflightHelpers:
    """Suite 11: --helpers resolves every `*Helper` of a skill's stages into one map."""

    def test_the_module_root_path_resolves(self, tmp_path):
        root = make_project(tmp_path)
        place(root, "skf-detect-tools.py")
        place(root, RESOLVER)
        result = run_preflight(str(root), helpers_root=make_skill(root, {"a.md": DETECT}))
        assert result["status"] == "ok", result
        assert result["helpers"] == {
            "detectTools": str(root.resolve() / "_bmad/skf/scripts/skf-detect-tools.py"),
            "resolveCustomization": str(root.resolve() / "_bmad/skf/scripts" / RESOLVER),
        }
        assert "helpers_missing" not in result

    def test_a_checkout_copy_is_no_fallback(self, tmp_path):
        """SKF 13 has one path per helper: the record's scripts/ in a checkout never stands in for the module root."""
        root = make_project(tmp_path)
        place(root, "skf-detect-tools.py", folder=("skills", "bmod-skf", "scripts"))
        place(root, RESOLVER)
        result = run_preflight(str(root), helpers_root=make_skill(root, {"a.md": DETECT}))
        assert result["code"] == "HELPERS_MISSING", result
        assert result["helpers"]["detectTools"] is None
        assert result["helpers_missing"] == ["skf-detect-tools.py"]

    def test_missing_helper_halts_naming_it_with_the_config_still_printed(self, tmp_path):
        root = make_project(tmp_path, preferences={"headless_mode": True})
        place(root, RESOLVER)
        skill = make_skill(root, {"a.md": DETECT, "b.md": helper("emitEnvelope", "skf-emit-result-envelope.py")})
        done = run_cli(str(root), "--helpers", str(skill))
        assert done.returncode == 1, done.stdout + done.stderr
        out = json.loads(done.stdout)
        assert out["status"] == "hard-halt" and out["code"] == "HELPERS_MISSING"
        assert out["helpers"]["detectTools"] is None and out["helpers"]["emitEnvelope"] is None
        assert out["helpers_missing"] == ["skf-detect-tools.py", "skf-emit-result-envelope.py"]
        assert out["error"] == ("Cannot initialize. SKF helpers not found: skf-detect-tools.py, "
                                "skf-emit-result-envelope.py. Ask the bmad skill to run bmad setup skf from the "
                                "project root, then retry.")
        assert out["config"]["project_name"] == "test-project"
        assert out["derived"]["headless_mode"] is True
        assert out["sidecar"]["missing"] is False

    def test_a_stem_two_stages_share_is_one_key(self, tmp_path):
        root = make_project(tmp_path)
        place(root, "skf-detect-tools.py")
        place(root, RESOLVER)
        skill = make_skill(root, {"a.md": DETECT, "nested/b.md": "nextStepFile: 'a.md'\n" + DETECT})
        result = run_preflight(str(root), helpers_root=skill)
        assert result["status"] == "ok", result
        assert sorted(result["helpers"]) == ["detectTools", "resolveCustomization"]

    def test_a_stem_only_a_nested_stage_declares_is_read(self, tmp_path):
        root = make_project(tmp_path)
        place(root, "skf-detect-tools.py")
        place(root, "skf-fetch-temporal.py")
        place(root, RESOLVER)
        skill = make_skill(root, {"a.md": DETECT, "sub/deeper/b.md": helper("fetchTemporal", "skf-fetch-temporal.py")})
        result = run_preflight(str(root), helpers_root=skill)
        assert result["status"] == "ok", result
        assert result["helpers"]["fetchTemporal"] == str(root.resolve() / "_bmad/skf/scripts/skf-fetch-temporal.py")

    def test_a_nested_stage_with_another_path_for_a_stem_is_malformed(self, tmp_path):
        root = make_project(tmp_path)
        place(root, "skf-detect-tools.py")
        place(root, RESOLVER)
        skill = make_skill(root, {"a.md": DETECT, "sub/b.md": helper("detectTools", "skf-detect-tools.py",
                                                                      "{project-root}/elsewhere/")})
        result = run_preflight(str(root), helpers_root=skill)
        assert result["code"] == "HELPERS_MALFORMED" and result["helpers"] is None, result
        assert str(skill / "references" / "sub" / "b.md") in result["error"]

    def test_one_stem_with_two_paths_is_malformed(self, tmp_path):
        root = make_project(tmp_path)
        place(root, "skf-detect-tools.py")
        place(root, RESOLVER)
        skill = make_skill(root, {"a.md": DETECT, "b.md": helper("detectTools", "skf-detect-tools.py",
                                                                  "{project-root}/elsewhere/")})
        done = run_cli(str(root), "--helpers", str(skill))
        assert done.returncode == 1
        out = json.loads(done.stdout)
        assert out["code"] == "HELPERS_MALFORMED" and out["helpers"] is None
        assert "detectToolsHelper differs between " in out["error"]
        assert str(skill / "references" / "a.md") in out["error"] and str(skill / "references" / "b.md") in out["error"]

    @pytest.mark.parametrize(("record", "tag"), [
        ('[bmod]\nname = "bmod-skf"\nversion = "13.0.0-rc.1"\n', "v13.0.0-rc.1"),
        ('[bmod]\nversion = "v13.1.0"\n', "v13.1.0"),
        # nothing but a version reaches the command the user runs
        ('[bmod]\nversion = "13.0.0\' --skill x; rm -rf ~"\n', "vX.Y.Z"),
        ('[bmod]\nversion = ""\n', "vX.Y.Z"),
        ('[bmod]\nversion = 13\n', "vX.Y.Z"),
        ("[bmod\n", "vX.Y.Z"),
        (None, "vX.Y.Z"),
    ])
    def test_a_malformed_skill_names_the_skills_cli_at_the_records_version(self, tmp_path, record, tag):
        """HELPERS_MALFORMED is about a step file of the skill, which the skills CLI installs and `bmad setup skf`
        does not: its remedy adds Skill Forge again at the version of the record beside the skill, then runs setup.
        HELPERS_MISSING keeps setup alone."""
        root = make_project(tmp_path)
        place(root, RESOLVER)
        skill = make_skill(root, {"a.md": "a: [\n"})
        if record is not None:
            (skill.parent / "bmod-skf").mkdir()
            (skill.parent / "bmod-skf" / "bmod.toml").write_text(record, encoding="utf-8")
        error = run_preflight(str(root), helpers_root=skill)["error"]
        command = f'npx skills@~1.13.1 add "armelhbobdad/bmad-module-skill-forge#{tag}" --skill "*"'
        assert f"Add Skill Forge again with the skills CLI at the installed version: {command}" in error
        assert ("X.Y.Z is the version under [bmod]" in error) is (tag == "vX.Y.Z")
        assert error.endswith(f"with -g for a global install ({mod.REVIEW}). Then ask the bmad skill to run bmad "
                              "setup skf from the project root, then retry.")
        assert "\n" not in error and "rm -rf" not in error
        assert mod.malformed_remedy(skill) in error and mod.HELPERS_REMEDY not in error
        place(root, "skf-detect-tools.py")
        missing = run_preflight(str(root), helpers_root=make_skill(tmp_path / "other", {"a.md": helper(
            "emitEnvelope", "skf-emit-result-envelope.py")}))
        assert missing["code"] == "HELPERS_MISSING" and missing["error"].endswith(mod.HELPERS_REMEDY)
        assert "npx skills" not in missing["error"]

    def test_a_stage_that_redeclares_the_built_in_differently_is_malformed(self, tmp_path):
        root = make_project(tmp_path)
        place(root, RESOLVER)
        skill = make_skill(root, {"a.md": helper("resolveCustomization", RESOLVER, "{project-root}/elsewhere/")})
        result = run_preflight(str(root), helpers_root=skill)
        assert result["code"] == "HELPERS_MALFORMED"
        assert "resolveCustomizationHelper differs between skf-preflight.py and " in result["error"]

    @pytest.mark.parametrize("stages", [
        None,
        {"a.md": "a: [\n"},
        {"a.md": "xHelper: 3\n"},
        {"a.md": "xHelper: ''\n"},
        {"a.md": "xHelper:\n  - 'x.py'\n"},
        {"a.md": "- xHelper\n"},
    ], ids=["skill-root-not-a-folder", "not-yaml", "a-number", "an-empty-string", "a-list", "not-a-mapping"])
    def test_bad_input_is_malformed(self, tmp_path, stages):
        root = make_project(tmp_path)
        place(root, RESOLVER)
        if stages is None:
            skill = root / "skill.md"
            skill.write_text("not a folder\n", encoding="utf-8")
        else:
            skill = make_skill(root, stages)
        done = run_cli(str(root), "--helpers", str(skill))
        assert done.returncode == 1, done.stdout
        out = json.loads(done.stdout)
        assert out["status"] == "hard-halt" and out["code"] == "HELPERS_MALFORMED"
        # the skill's own files: the skills CLI installs them, at the version its record names
        assert out["error"].startswith("Cannot initialize. ") and out["error"].endswith(
            ". Add Skill Forge again with the skills CLI at the installed version: npx skills@~1.13.1 add "
            '"armelhbobdad/bmad-module-skill-forge#vX.Y.Z" --skill "*" (X.Y.Z is the version under [bmod] in '
            "bmod-skf/bmod.toml in your skills folder), with -g for a global install (a person runs it and reads the "
            "security findings before answering, in their own terminal, not one a coding agent opened, where the skills "
            "CLI asks nothing, and an agent never runs it with a flag that skips them). Then ask the bmad skill to run "
            "bmad setup skf from the project root, then retry.")
        assert "\n" not in out["error"]
        assert str(skill if stages is None else skill / "references" / "a.md") in out["error"]
        assert out["config"]["project_name"] == "test-project"

    def test_the_config_halts_first_and_keeps_its_code(self, tmp_path):
        """SKF not set up and a missing helper: `bmad setup skf` is the remedy, with the map attached."""
        skill = make_skill(tmp_path, {"a.md": DETECT})
        done = run_cli(str(tmp_path), "--allow-missing-sidecar", "--helpers", str(skill))
        assert done.returncode == 1
        out = json.loads(done.stdout)
        assert out["code"] == "CONFIG_MISSING"
        assert "bmad setup skf" in out["error"]
        assert out["helpers"] == {"detectTools": None, "resolveCustomization": None}
        assert out["helpers_missing"] == ["skf-detect-tools.py", RESOLVER]

    def test_the_customization_resolver_is_always_resolved(self, tmp_path):
        root = make_project(tmp_path)
        skill = tmp_path / "bare-skill"
        skill.mkdir()
        result = run_preflight(str(root), helpers_root=skill)
        assert result["code"] == "HELPERS_MISSING"
        assert result["helpers"] == {"resolveCustomization": None}
        place(root, RESOLVER)
        result = run_preflight(str(root), helpers_root=skill)
        assert result["status"] == "ok"
        assert result["helpers"] == {
            "resolveCustomization": str(root.resolve() / "_bmad/skf/scripts" / RESOLVER)}

    def test_paths_resolve_from_the_project_root_or_the_skill_root(self, tmp_path):
        """A `{project-root}` path joins the project root, a relative one the skill root (a skill's own
        scripts/), and one with any other placeholder never matches."""
        root = make_project(tmp_path)
        place(root, RESOLVER)
        place(root, "relative.py", folder=("scripts",))
        (root / "{skill-root}").mkdir()
        (root / "{skill-root}" / "other.py").write_text("# stub\n", encoding="utf-8")
        skill = make_skill(root, {"a.md": "relativeHelper: 'scripts/relative.py'\n"
                                  "otherHelper: '{skill-root}/other.py'\n"})
        place(skill, "relative.py", folder=("scripts",))
        result = run_preflight(str(root), helpers_root=skill)
        assert result["helpers"]["relative"] == str(skill.resolve() / "scripts" / "relative.py")
        assert result["helpers"]["other"] is None
        assert result["helpers_missing"] == ["other.py"]

    def test_crlf_frontmatter_and_keys_that_are_not_helpers(self, tmp_path):
        root = make_project(tmp_path)
        place(root, "skf-detect-tools.py")
        place(root, RESOLVER)
        skill = tmp_path / "skill"
        (skill / "references").mkdir(parents=True)
        (skill / "references" / "a.md").write_bytes(
            ("---\r\nnextStepFile: 'b.md'\r\nHelper: 3\r\n# a comment\r\n" + DETECT.replace("\n", "\r\n")
             + "---\r\n\r\n# A\r\n").encode("utf-8"))
        (skill / "references" / "b.md").write_text("# No frontmatter\n\nxHelper: 3\n", encoding="utf-8")
        (skill / "references" / "c.md").write_text("---\n# comments only\n---\n", encoding="utf-8")
        (skill / "references" / "d.txt").write_text("---\nxHelper: 3\n---\n", encoding="utf-8")
        result = run_preflight(str(root), helpers_root=skill)
        assert result["status"] == "ok", result
        assert sorted(result["helpers"]) == ["detectTools", "resolveCustomization"]

    def test_the_keys_come_sorted(self, tmp_path):
        root = make_project(tmp_path)
        for name in ("skf-b.py", "skf-a.py", RESOLVER):
            place(root, name)
        skill = make_skill(root, {"a.md": helper("zed", "skf-b.py") + helper("alpha", "skf-a.py")})
        done = run_cli(str(root), "--helpers", str(skill))
        assert done.returncode == 0, done.stdout
        assert list(json.loads(done.stdout)["helpers"]) == ["alpha", "resolveCustomization", "zed"]

    def test_helpers_with_no_value_prints_the_usage(self, tmp_path):
        root = make_project(tmp_path)
        for args in (("--helpers",), ("--helpers", "--allow-missing-sidecar")):
            done = run_cli(str(root), *args)
            assert done.returncode == 1, args
            assert done.stdout == "", args
            assert "[--helpers <skill-root>]" in done.stderr, args

    def test_without_the_flag_the_output_is_unchanged(self, tmp_path):
        root = make_project(tmp_path, **RETURNING_USER)
        done = run_cli(str(root))
        assert done.returncode == 0
        out = json.loads(done.stdout)
        assert "helpers" not in out and "helpers_missing" not in out
        assert list(out) == ["status", "config", "sidecar", "derived", "warnings"]
        assert done.stdout == json.dumps(mod.load_config_and_sidecar(str(root)), indent=2) + "\n"
        assert run_preflight(str(root)) == mod.load_config_and_sidecar(str(root))


SKILL_ROOTS = sorted(p for p in (REPO / "skills").glob("skf-*") if (p / "references").is_dir())
SETUP_HELPERS = ["detectTools", "emitEnvelope", "forgeTierRw", "mergeCccExclusions", "qmdClassify",
                 "resolveCustomization", "seedSidecar"]
HELPER_KEY = re.compile(r"^([A-Za-z][A-Za-z0-9]*)Helper:", re.M)


def _real_helpers(tmp_path, skill):
    """The helpers map for `skill` in a project whose module root, `_bmad/skf/scripts`, links to this
    checkout's skills/bmod-skf/scripts, as `bmad setup skf` installs it."""
    module_root = tmp_path / "_bmad" / "skf" / "scripts"
    if not module_root.exists():
        module_root.parent.mkdir(parents=True)
        module_root.symlink_to(REPO / "skills" / "bmod-skf" / "scripts", target_is_directory=True)
    helpers, missing, err = mod.resolve_helpers(tmp_path, skill)
    assert (missing, err) == ([], None), (missing, err)
    return helpers


@pytest.mark.parametrize("skill", SKILL_ROOTS, ids=lambda p: p.name)
def test_every_shipped_skill_resolves_every_helper(tmp_path, skill):
    """Every stage frontmatter in skills/ parses, no stem has two paths, every stem a stage at any
    depth declares is in the map, and every helper ships."""
    helpers = _real_helpers(tmp_path, skill)
    declared = {"resolveCustomization"}
    for md in (skill / "references").rglob("*.md"):
        front = re.match(r"\A---\r?\n(.*?)^---", md.read_text(encoding="utf-8"), re.M | re.S)
        declared |= set(HELPER_KEY.findall(front.group(1))) if front else set()
    assert set(helpers) == declared
    for stem, path in helpers.items():
        assert path is not None, stem
        assert Path(path).is_file() and Path(path).is_absolute(), (stem, path)


def test_setup_and_quick_skill_resolve_the_helpers_their_stages_declare(tmp_path):
    assert sorted(_real_helpers(tmp_path, REPO / "skills" / "skf-init-forge")) == SETUP_HELPERS
    stems = set()
    for md in (REPO / "skills" / "skf-quick-skill" / "references").glob("*.md"):
        front = re.match(r"\A---\r?\n(.*?)^---", md.read_text(encoding="utf-8"), re.M | re.S)
        stems |= set(HELPER_KEY.findall(front.group(1))) if front else set()
    # No fixed count: a stage that gains a helper (#1120) needs no edit here.
    assert stems and "resolveCustomization" not in stems
    assert sorted(_real_helpers(tmp_path, REPO / "skills" / "skf-quick-skill")) == sorted(stems | {"resolveCustomization"})


# ---------------------------------------------------------------- Ferris runs this script

FORGER_SKILL = REPO / "skills" / "skf-forger" / "SKILL.md"
# Setup Forge lists each On Activation halt's path and reason in its halt contract (#1184).
SETUP_HALTS = REPO / "skills" / "skf-init-forge" / "references" / "halt-contract.md"
LIFECYCLE = REPO / "skills" / "bmod-skf" / "scripts" / "knowledge" / "skill-lifecycle.md"
INSTALLERS = ("npx bmad-module-skill-forge install", "npx bmad-method@6 install", "npx bmad-method install")
SETUP_REMEDY = "bmad setup skf"

pp_spec = importlib.util.spec_from_file_location(
    "parse_pipeline", REPO / "skills" / "skf-forger" / "scripts" / "parse-pipeline.py",
)
parse_pipeline = importlib.util.module_from_spec(pp_spec)
pp_spec.loader.exec_module(parse_pipeline)

STEP_RE = re.compile(r"^(\d+)\. \*\*(.+?)\*\*(.*?)(?=^\d+\. \*\*|\Z)", re.M | re.S)


def _read(path):
    return path.read_text(encoding="utf-8")


def _section(text, heading):
    m = re.search(rf"^{re.escape(heading)}\n(.*?)(?=^## |\Z)", text, re.M | re.S)
    assert m, f"section {heading!r} not found"
    return m.group(1)


def _activation():
    return _section(_read(FORGER_SKILL), "## On Activation")


def _steps():
    """(number, title, body) of each numbered On Activation step."""
    return STEP_RE.findall(_activation().split("**Dispatch**", 1)[0])


def _step(title):
    bodies = [body for _, t, body in _steps() if t == title]
    assert len(bodies) == 1, f"one step titled {title!r} expected, found {len(bodies)}"
    return bodies[0]


def _inline(code):
    """The Inline Actions entry for `code`, with its nested lines."""
    section = _section(_read(FORGER_SKILL), "## Inline Actions")
    entries = re.split(r"^(?=- \*\*)", section, flags=re.M)
    [entry] = [e for e in entries if e.startswith(f"- **{code}**")]
    return entry


def _call(text, placeholder):
    """The one `uv run` command in `text` that runs `placeholder`, split into
    words: an inline code span, or a line of fenced code."""
    spans = re.findall(r"`(uv run [^`\n]+)`", text)
    fenced = re.findall(r"^\s*(uv run [^`\n]+)$", text, re.M)
    calls = [call.strip() for call in spans + fenced if f'"{placeholder}"' in call]
    assert len(calls) == 1, calls
    return shlex.split(calls[0])


def _run_preflight_call(root):
    """Ferris's documented preflight call, run as written against `root`."""
    argv = _call(_step("Preflight."), "<preflight>")
    assert argv[:3] == ["uv", "run", "<preflight>"]
    values = {"<preflight>": str(SCRIPT), "{project-root}": str(root)}
    return subprocess.run(
        [sys.executable, *[values.get(a, a) for a in argv[2:]]],
        capture_output=True, text=True, encoding="utf-8", timeout=60,
    )


class TestForgerActivation:
    """Suite 11: Ferris's On Activation runs this script (#608)."""

    def test_order(self):
        """The guard runs before anything loads the config, the preflight and
        the customization resolver run in one message, and the resume offer
        is read before the greeting that carries it."""
        steps = _steps()
        expected = ["Helper check.", "Preflight.", "Resolve agent customization.", "Resolve `{headless_mode}`",
                    "Read the pipeline journal", "Greet, then dispatch or wait."]
        assert [t for _, t, _ in steps if t in expected] == expected
        assert [int(n) for n, _, _ in steps] == list(range(1, len(steps) + 1))

    def test_helper_check_runs_no_script_and_reads_no_config(self):
        """A project where SKF is not set up has no SKF scripts either, and only the preflight reads the config."""
        guard = _step("Helper check.")
        assert "config.yaml" not in guard and "HARD HALT" not in guard
        assert "uv run" not in guard
        assert "<preflight>" not in guard

    def test_one_probe_then_the_preflight_and_the_resolver_in_one_message(self):
        """#1171 architecture-4: step 1 checks both helpers, one path each, in
        one call, then steps 2 and 3 send their calls together, a preflight halt
        winning over the resolver's output and step 3's rules waiting for both."""
        intro = _activation().split("1. **Helper check.**", 1)[0]
        assert ("Steps 2 and 3 send their calls together, in one message; each other step waits for what an "
                "earlier one binds.") in intro
        guard = _step("Helper check.")
        assert "In one call that runs no script" in guard
        assert ("check which of these paths exist: the one `skf-preflight.py` path step 2 names and the one "
                "`skf-resolve-customization.py` path step 3 names.") in guard
        preflight = _step("Preflight.")
        assert preflight.lstrip().startswith("From step 1's check, bind `<preflight>`")
        assert ("Otherwise run it once, in the same message as step 3's resolver call; a halt this call returns "
                "wins over anything the resolver printed:") in preflight
        assert "It loads the config" not in preflight
        assert "It prints one JSON object:" in preflight
        resolver = _step("Resolve agent customization.")
        assert ("Bind `{resolveCustomizationHelper}` ← {project-root}/_bmad/skf/scripts/"
                "skf-resolve-customization.py, by step 1's check, and run this call in the same message as step 2's; "
                "the rules below apply once both calls return:") in resolver
        assert "the first that exists" not in resolver
        assert resolver.index("the rules below apply once both calls return") < resolver.index("```bash")
        assert "headless-gate-convention" not in _read(FORGER_SKILL)

    def test_preflight_names_the_one_module_root_script(self):
        """SKF 13 keeps no checkout fallback: the preflight is the script under
        the module root, and no development path stands behind it."""
        step = _step("Preflight.")
        assert ("bind `<preflight>` to {project-root}/_bmad/skf/scripts/skf-preflight.py, SKF's preflight helper "
                "under the module root.") in step
        assert "If it is missing, HARD HALT" in step
        for checkout in ("{project-root}/skills/", "{project-root}/src/", "first existing path"):
            assert checkout not in _activation(), checkout

    def test_call_continues_on_a_first_run_without_a_sidecar(self, tmp_path):
        done = _run_preflight_call(make_project(tmp_path, sidecar=False))
        assert done.returncode == 0, done.stdout + done.stderr
        result = json.loads(done.stdout)
        assert result["status"] == "ok"
        assert result["sidecar"]["missing"] is True
        assert result["derived"]["is_first_run"] is True

    def test_call_reads_a_bmad_v7_setup(self, tmp_path):
        """With the {project-root} values `bmad setup skf` writes, the folder
        Ferris binds to {sidecar_path} holds the pipeline result step 4 reads,
        and the returning user's preferences apply."""
        root = make_project(tmp_path, **RETURNING_USER)
        latest = root / "_bmad" / "_memory" / "forger-sidecar" / "pipeline-result-latest.json"
        latest.write_text(json.dumps({"summary": {"status": "failed"}}), encoding="utf-8")
        done = _run_preflight_call(root)
        assert done.returncode == 0, done.stdout + done.stderr
        result = json.loads(done.stdout)
        assert (Path(result["config"]["sidecar_path_resolved"]) / latest.name).is_file()
        assert result["derived"]["is_first_run"] is False
        assert result["derived"]["headless_mode"] is True

    def test_binds_each_folder_from_its_resolved_path(self):
        """A raw folder value may start with {project-root} or be relative."""
        step = _step("Preflight.")
        for key in ("output_folder", "skills_output_folder", "forge_data_folder", "sidecar_path"):
            assert f"`{{{key}}}` from `config.{key}_resolved`" in step, key

    def test_reads_only_fields_the_script_prints(self, tmp_path):
        """Every `config.*`, `sidecar.*` and `derived.*` field Ferris reads is one
        the script prints in some state Ferris meets."""
        printed = {"config": set(), "sidecar": set(), "derived": set()}
        states = [
            {"preferences": {"headless_mode": True}, "forge_tier": {"tier": "Forge"}},
            {},  # a sidecar folder with no files
            {"sidecar": False},
            {"preferences": ["headless_mode"], "forge_tier": "Forge"},  # files that do not load
        ]
        for i, state in enumerate(states):
            result = run_preflight(str(make_project(tmp_path / str(i), **state)), allow_missing_sidecar=True)
            for part, keys in printed.items():
                keys.update(result[part])
        read = re.findall(r"`(config|sidecar|derived)\.([a-z_]+)`", _read(FORGER_SKILL))
        assert len(read) >= 5
        assert sorted(f"{part}.{key}" for part, key in read if key not in printed[part]) == []

    def test_names_every_halt_its_call_can_return(self):
        codes = set(re.findall(r'(?:"code": |_halt\(\s*)"([A-Z_]+)"', _read(SCRIPT)))
        assert {"CONFIG_MISSING", "CONFIG_LEGACY", "CONFIG_MALFORMED", "SIDECAR_UNDEFINED"} <= codes
        # MISSING_DEPENDENCY carries no status (the no-JSON branch covers it),
        # --allow-missing-sidecar turns SIDECAR_MISSING into defaults, and
        # Ferris passes no --helpers, the only source of the HELPERS_ codes.
        reachable = codes - {"MISSING_DEPENDENCY", "SIDECAR_MISSING", "HELPERS_MISSING", "HELPERS_MALFORMED"}
        assert "--helpers" not in _step("Preflight.")
        named = set(re.findall(r"`([A-Z]+(?:_[A-Z]+)+)`", _step("Preflight.")))
        assert named == reachable

    @pytest.mark.parametrize("value", ["", "{project-root}/{value}"], ids=["empty", "placeholder"])
    def test_a_hard_halt_relays_the_remedy_its_error_names(self, tmp_path, value):
        """Not every halt names the bmad skill: SIDECAR_UNDEFINED names the custom config line and the migration,
        since `bmad setup skf` keeps the value. So Ferris halts with the error's own remedy and claims none."""
        root = make_project(tmp_path, config={**SETUP_ANSWERS, "sidecar_path": value})
        error = run_preflight(str(root), allow_missing_sidecar=True)["error"]
        assert "bmad skill" not in error and "_bmad/custom/config.toml" in error
        [line] = [line for line in _step("Preflight.").splitlines() if "`status` `hard-halt`" in line]
        assert line.endswith("HARD HALT with its `error` text, which names the remedy.")
        assert "bmad" not in line

    def test_headless_mode_comes_from_the_preflight(self):
        step = _step("Resolve `{headless_mode}`")
        assert "`derived.headless_mode` is true" in step
        assert "preferences sets" not in step

    def test_resume_offer_is_read_before_the_greeting(self):
        step = _step("Read the pipeline journal")
        assert 'uv run "{skill-root}/scripts/pipeline-journal.py" resume' in step
        assert '--result-dir "{sidecar_path}"' in step
        greeting = _step("Greet, then dispatch or wait.")
        assert "resume offer" in greeting
        assert "End the greeting at the menu" in greeting

    def test_setup_remedy_is_the_same_everywhere(self, tmp_path):
        """skf-init-forge cannot set SKF up, only `bmad setup skf` does, so every
        surface that meets a project where SKF is not set up names it, and
        none names an installer."""
        setup_reason = re.search(
            r"`on-activation:config-missing`[^\n]*?reason `([^`]+)`", _read(SETUP_HALTS),
        )
        assert setup_reason, "skf-init-forge config-missing halt not found"
        preflight = _step("Preflight.")
        surfaces = {
            "skf-preflight.py CONFIG_MISSING": run_preflight(str(tmp_path))["error"],
            "Ferris missing-script halt": preflight.split("If it is missing", 1)[1].split("Otherwise", 1)[0],
            "Ferris KI": _inline("KI"),
            "skf-init-forge config-missing reason": setup_reason.group(1),
        }
        assert [name for name, text in surfaces.items() if SETUP_REMEDY not in text] == []
        assert [(name, command) for name, text in surfaces.items() for command in INSTALLERS if command in text] == []
        assert [command for command in INSTALLERS if command in _read(FORGER_SKILL)] == []
        assert "to initialize your forge environment" not in _read(FORGER_SKILL)
        assert "suggest running SF" not in _read(FORGER_SKILL)


# What ships: the skills the skills CLI installs (the module root `bmad setup skf` installs among them), the npm
# helper CLI and its wrapper, and the docs. CHANGELOG.md and changes/ are records of the past, never shipped prose.
SHIPPED = ("skills", "tools/cli", "tools/skf-npx-wrapper.js", "docs", "README.md")
SHIPPED_SUFFIXES = {".md", ".mdx", ".py", ".js", ".cjs", ".mjs", ".json", ".yaml", ".yml", ".toml", ".csv", ".txt"}


def _shipped_files():
    for entry in SHIPPED:
        path = REPO / entry
        if path.is_file():
            yield path
        else:
            yield from (p for p in sorted(path.rglob("*")) if p.is_file() and p.suffix in SHIPPED_SUFFIXES
                        and "node_modules" not in p.parts)


def test_no_shipped_file_says_reinstall_skf():
    """SKF 12's remedy for a missing helper, "reinstall SKF" or "Install the SKF module" (the guard below covers
    "re-install", which the troubleshooting guide still quotes for 13.0's messages). In SKF 13 the helpers sit in the
    module root, _bmad/skf/scripts/, which `bmad setup skf` installs, so every helper-missing halt names that command
    instead (HELPERS_REMEDY and each step's own halt)."""
    hits = [f"{p.relative_to(REPO).as_posix()}:{n}" for p in _shipped_files()
            for n, line in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1)
            if re.search(r"(?i)\b(?:reinstall skf|install the skf module)\b", line)]
    assert hits == []
    assert mod.HELPERS_REMEDY == "Ask the bmad skill to run bmad setup skf from the project root, then retry."
    files = list(_shipped_files())
    assert REPO / "skills" / "bmod-skf" / "scripts" / "skf-preflight.py" in files
    assert REPO / "skills" / "skf-init-forge" / "references" / "report.md" in files


def test_no_skill_file_says_re_install():
    """SKF 12's remedy as most halts spelled it, "re-install SKF" (#1315 item 15). A helper or other file of the module
    root, _bmad/skf/scripts/, comes back with `bmad setup skf`; a skill's own file, or one a skill's script loads from
    bmod-skf/scripts/ in the skills folder, comes back with the skills CLI first. The setup report's line about tools
    no longer detected is the one "Re-install" left: it means the tools, not SKF."""
    tools = "Re-install to restore those capabilities."
    files = [p for p in _shipped_files() if p.is_relative_to(REPO / "skills")]
    hits = [f"{p.relative_to(REPO).as_posix()}:{n}" for p in files
            for n, line in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1)
            if re.search(r"(?i)\bre-install\b", line.replace(tools, ""))]
    assert hits == []
    assert REPO / "skills" / "bmod-skf" / "scripts" / "skf-build-change-manifest.py" in files


# The skill scripts that load a file from bmod-skf/scripts/ in the skills folder, which the skills CLI installs.
READD_SCRIPTS = ("skf-campaign/scripts/campaign-render-kickoff.py", "skf-drop-skill/scripts/drop-roster.py",
                 "skf-test-skill/scripts/combine-external-scores.py", "skf-update-skill/scripts/skf-new-file-diff.py")


@pytest.mark.parametrize("script", READD_SCRIPTS, ids=[Path(s).stem for s in READD_SCRIPTS])
@pytest.mark.parametrize(("record", "tag"), [
    ('[bmod]\nname = "bmod-skf"\nversion = "13.1.0"\n', "v13.1.0"),
    ('[bmod]\nversion = "v13.1.0"\n', "v13.1.0"),
    ('[bmod]\nversion = "13.0.0\' --skill x; rm -rf ~"\n', "vX.Y.Z"),
    ('[bmod]\nversion = 13\n', "vX.Y.Z"),
    ("[bmod\n", "vX.Y.Z"),
    (None, "vX.Y.Z"),
], ids=["version", "v-prefix", "not-a-version", "not-a-string", "unreadable", "no-record"])
def test_a_skill_scripts_remedy_names_the_records_version(tmp_path, script, record, tag):
    """#1315 item 15: a skill script that cannot load a file from bmod-skf/scripts/ in the skills folder names the
    skills CLI at the [bmod] version of the record bmod-skf/bmod.toml there, as malformed_remedy does, or says where
    to read it. Nothing but a version reaches the command, and the line holds no backtick, so a step that quotes it
    in a double-quoted shell argument runs nothing, and no `<` or `>`, which would redirect once the quoted source
    ends that argument's quotes."""
    copy = tmp_path / script
    copy.parent.mkdir(parents=True)
    copy.write_bytes((REPO / "skills" / script).read_bytes())
    if record is not None:
        (tmp_path / "bmod-skf").mkdir()
        (tmp_path / "bmod-skf" / "bmod.toml").write_text(record, encoding="utf-8")
    spec = importlib.util.spec_from_file_location(f"readd_{copy.stem.replace('-', '_')}", copy)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    remedy = module.readd_remedy()
    command = f'npx skills@~1.13.1 add "armelhbobdad/bmad-module-skill-forge#{tag}" --skill "*"'
    assert remedy.startswith("add Skill Forge again with the skills CLI at the installed version "
                             f"({command}, -g for a global install; {mod.REVIEW}"), remedy
    where = "; X.Y.Z is the version under [bmod] in bmod-skf/bmod.toml in your skills folder)"
    assert (where in remedy) is (tag == "vX.Y.Z"), remedy
    assert remedy.endswith("), then ask the bmad skill to run bmad setup skf from the project root"), remedy
    assert "rm -rf" not in remedy and not set("\n`<>") & set(remedy), remedy


def test_the_scripts_that_name_the_skills_cli_command_say_the_same():
    """Five scripts each carry the command and its caution, since the file one of them cannot load may be the one that
    would hold a shared copy: the same skills CLI version, source and words in each, and the version the docs pin."""
    names = ("SKILLS_CLI", "SKF_SKILLS_SOURCE", "REVIEW")
    held = {}
    for script in ("bmod-skf/scripts/skf-preflight.py", *READD_SCRIPTS):
        tree = ast.parse(_read(REPO / "skills" / script))
        held[script] = {node.targets[0].id: ast.literal_eval(node.value) for node in tree.body
                        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)
                        and node.targets[0].id in names}
    first = held["bmod-skf/scripts/skf-preflight.py"]
    assert set(first) == set(names)
    assert {script: values for script, values in held.items() if values != first} == {}
    assert f'{first["SKILLS_CLI"]} add "{first["SKF_SKILLS_SOURCE"]}#v' in _read(REPO / "README.md")
    # The skills CLI's own ways past its review never reach a user or an agent through these messages.
    assert [flag for flag in ("--bypass-audit", "--yes", " -y") if flag in first["REVIEW"]] == []


def test_every_skills_cli_remedy_says_where_its_version_is():
    """#1315 item 15: a step file's remedy that adds Skill Forge again at `#v<version>` says where `<version>` is
    read, as the skill scripts' remedy does when it cannot read the record, and who runs the command, in the same
    words."""
    where = ("; a person runs it and reads the security findings before answering, in their own terminal, not one a "
             "coding agent opened, where the skills CLI asks nothing, and an agent never runs it with a flag that skips them; "
             "`<version>` is the `version` under `[bmod]` in `bmod-skf/bmod.toml` in your skills folder)")
    files = [p for p in _shipped_files() if p.is_relative_to(REPO / "skills") and p.suffix == ".md"]
    remedies = [(f"{p.relative_to(REPO).as_posix()}:{n}", line)
                for p in files for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1)
                if '#v<version>" --skill' in line]
    assert len(remedies) >= 6, remedies
    assert [at for at, line in remedies if line.count('#v<version>" --skill') != line.count(where)] == []


def test_every_text_that_sends_a_person_to_their_terminal_says_which_one():
    """The skills CLI asks nothing in a terminal a coding agent opened, so "their own terminal" is not enough: each
    script's, step file's and migration's text says so, as Getting Started does. Each names the skills CLI there, so
    the clause is not read as said of the person's own terminal, and has the person read the findings before that."""
    said = re.compile(r"read(?:s|ing) the security findings before (?:they answer|answering), in their own terminal, "
                      r"not one a coding agent opened, where the skills CLI asks nothing\b")
    told = {p.relative_to(REPO).as_posix(): (len(re.findall(r"own\s+terminal", text)),
                                             len(said.findall(re.sub(r'"\n\s*"', "", text))))
            for p in _shipped_files() if p.is_relative_to(REPO / "skills")
            and (text := p.read_text(encoding="utf-8", errors="replace"))}
    told = {name: counts for name, counts in told.items() if counts[0]}
    assert {"bmod-skf/migration-1.toml", "bmod-skf/scripts/skf-preflight.py", "skf-audit-skill/SKILL.md", *READD_SCRIPTS} <= {
        name.removeprefix("skills/") for name in told}
    assert {name: counts for name, counts in told.items() if counts[0] != counts[1]} == {}


class TestForgerMenu:
    """Suite 12: Ferris's menu, WS and modes (#608)."""

    def test_capabilities_name_every_pipeline_alias(self):
        capabilities = _section(_read(FORGER_SKILL), "## Capabilities")
        for alias in parse_pipeline.ALIASES:
            assert re.search(rf"`{re.escape(alias)}( <[^>`]+>)*`", capabilities), alias
        assert "`QS[cocoindex] TS EX`" in capabilities

    def test_every_menu_display_shows_the_pipelines_and_the_fresh_context_line(self):
        """The greeting presents "the menu", which this rule defines, so a
        returning user sees the aliases too."""
        capabilities = _section(_read(FORGER_SKILL), "## Capabilities")
        assert ("Every display of this menu shows the table, then the **Pipelines** paragraph, then the line "
                '"Run each workflow in a fresh context window for best results."') in capabilities
        pipelines = next(p for p in capabilities.split("\n\n") if p.startswith("**Pipelines.**"))
        assert "below" not in pipelines  # users see this paragraph: no pointer into this file
        greeting = _step("Greet, then dispatch or wait.")
        assert "capabilities table" not in greeting
        assert greeting.count("present the menu") == 2

    def test_first_run_offers_forge_auto_after_sf_and_before_qs(self):
        greeting = _step("Greet, then dispatch or wait.")
        first_run = greeting.split("On a first run", 1)[1].split("Otherwise", 1)[0]
        paths = ["**SF**", "**forge-auto `<repo-or-doc-url>`**", "**QS**", "**BS**", "**KI**"]
        positions = [first_run.find(p) for p in paths]
        assert -1 not in positions, dict(zip(paths, positions))
        assert positions == sorted(positions)

    def test_first_run_qs_says_what_it_enables(self):
        """#1171 agent-cohesion-5: principle 1 keeps its name and says where a
        citation is line-level, so the QS highlight no longer calls its skill
        an uncited draft."""
        principle = next(line for line in _section(_read(FORGER_SKILL), "## Identity & Principles").splitlines()
                         if line.startswith("- Zero hallucination tolerance"))
        assert principle == ("- Zero hallucination tolerance: every claim traces to the source, with a line-level "
                             "citation wherever the forge parses it and a T1-low label where it only reads it")
        greeting = _step("Greet, then dispatch or wait.")
        assert ("**QS** (fastest trial: a skill from a GitHub URL or package name in under a minute, its public API "
                "read from the source)") in greeting
        assert "uncited" not in _read(FORGER_SKILL)

    def test_second_workflow_offers_a_fresh_session_or_a_pipeline(self):
        """#1171: the fresh session is the remedy, its command carrying the
        rest of the chain, each option says what it trades, and the advice
        comes once per session."""
        dispatch = _activation().split("**Dispatch**", 1)[1]
        single = next(line for line in dispatch.splitlines() if line.startswith("- **Any other single code**"))
        for token in ("When another workflow already ran in this session and `{headless_mode}` is false, first say "
                      "in one line that context left over from that workflow can degrade this pick.",
                      "Then recommend the command to paste into a fresh session, carrying the rest of the chain from "
                      "this pick on (for example `@Ferris TS[cocoindex] EX`): it starts from a clean context, where "
                      "one workflow pasted alone (`@Ferris TS cocoindex`) keeps its own questions and a chain takes "
                      "its workflows' default answers.",
                      "When the rest of the chain holds more than this pick (CA, RS and DS always run alone), the "
                      "other option is the rest of the chain run now as a pipeline (for example `TS[cocoindex] EX`), "
                      "which keeps this session's context and takes the default answers.",
                      "Invoke the skill in place, with its own questions, only when the user asks for that.",
                      "Give this advice once per session: every later single code runs in place without it."):
            assert token in single, token
        assert "two documented options" not in single
        # The standing reminder every menu display ends on stays word for word.
        assert ('then the line "Run each workflow in a fresh context window for best results."'
                in _section(_read(FORGER_SKILL), "## Capabilities"))

    def test_a_described_goal_gets_one_recommendation(self):
        """#1171 agent-cohesion-6: a goal, not a code, gets one code, alias or
        chain from the lifecycle fragment's Workflow Selection table, and a
        headless start that describes one halts naming it."""
        dispatch = _activation().split("**Dispatch**", 1)[1]
        assert dispatch.startswith(": when the user responds with a code, number, command or described goal, "
                                   "or the invocation carries one (step 6):")
        bullets = [line for line in dispatch.splitlines() if line.startswith("- **")]
        goal = next(line for line in bullets if line.startswith("- **A described goal**"))
        assert bullets.index(goal) == bullets.index(next(b for b in bullets
                                                         if b.startswith("- **Any other single code**"))) - 1
        for token in ("not a code, number, alias, chain or a request that names one workflow plainly",
                      "load `knowledge/skill-lifecycle.md` and answer in one line with the one code, alias or chain "
                      "its Workflow Selection table (Example 1) recommends for that goal, written as a pick Dispatch "
                      "runs, with a `<...>` placeholder for each input it needs (the table's `AN → CS (batch)` reads "
                      "`AN[<project-path>] CS`), then wait for the pick",
                      "With no forge tier yet (`derived.tier` null), a recommendation that holds AN, BS, CS, SS, TS, "
                      "US or AS (every alias does) puts SF ahead of it as step 6 writes a first-run pick",
                      "When the invocation carries `--headless` or `-H`, run nothing and HARD HALT: \"**No workflow "
                      "named.** A headless start runs the code, alias or chain it names. For that goal, start me with "
                      "`<recommendation>`.\""):
            assert token in goal, token
        assert "{headless_mode}" not in goal  # a start headless only by preference waits at the menu
        assert "### Example 1: Workflow Selection Decision" in _read(LIFECYCLE)
        picks = _step("Greet, then dispatch or wait.").split("When the invocation carries a pick", 1)[1]
        picks = picks.split("greet in one line", 1)[0]
        assert "a goal it describes, such as `I want skills for my whole monorepo`, which goes to Dispatch's " \
               "described-goal bullet" in picks

    def test_a_request_to_run_the_health_check_runs_it(self):
        """#226 quality gate round 1, architecture-4 and enhancement-2: the docs' recovery request, `@Ferris please run
        the workflow health check for this session`, loads the shared health check. A Dispatch bullet, never a menu
        code, a capability row or an inline action: the health check has no command code and no menu entry."""
        dispatch = _activation().split("**Dispatch**", 1)[1]
        bullets = [line for line in dispatch.splitlines() if line.startswith("- **")]
        (health,) = [line for line in bullets if line.startswith("- **A request to run the workflow health check**")]
        # After KI/WS and ahead of the described goal, which would answer it with a menu code.
        ki_ws = next(line for line in bullets if line.startswith("- **`KI` or `WS`**"))
        goal = next(line for line in bullets if line.startswith("- **A described goal**"))
        # A request to check upstream stands beside it, for the same reason (test-skf-upstream-lines.py).
        upstream = next(line for line in bullets if line.startswith("- **A request to check upstream**"))
        assert bullets.index(ki_ws) + 1 == bullets.index(health) == bullets.index(upstream) - 1
        assert bullets.index(upstream) == bullets.index(goal) - 1
        assert "`please run the workflow health check for this session`" in health
        assert ("→ load `shared/health-check.md`, read it fully, then execute it for the workflow this session last "
                "ran, as if that workflow had reached its natural end.") in health
        # A fresh session has no run to review: a clean run of nothing would say all was well.
        assert "When no workflow ran in this session, say so in one line and load nothing." in health
        # An invocation that carries the request is no described goal: step 6 sends it to this bullet.
        picks = _step("Greet, then dispatch or wait.").split("When the invocation carries a pick", 1)[1]
        picks = picks.split("greet in one line", 1)[0]
        assert ("a request to run the workflow health check, which goes to Dispatch's health-check bullet, a request "
                "to check upstream, such as `has any library moved on?`, which goes to Dispatch's upstream bullet, a "
                "goal it describes") in picks
        assert picks.index("Dispatch's health-check bullet") < picks.index("Dispatch's described-goal bullet")
        # The path resolves from the SKF module root, as Conventions says, and the docs promise this route.
        assert (REPO / "skills" / "bmod-skf" / "scripts" / "shared" / "health-check.md").is_file()
        text = _read(FORGER_SKILL)
        assert "health-check" not in _section(text, "## Capabilities")
        assert "health check" not in _section(text, "## Inline Actions").lower()
        docs = _read(REPO / "docs" / "workflows.md")
        assert "@Ferris please run the workflow health check for this session" in docs
        assert "Ferris will load `shared/health-check.md`" in docs

    def test_ki_offers_to_explain_a_fragment(self):
        """#1171 enhancement-9: KI ends with an offer, and a named fragment is
        explained with the codes whose workflows use it, from the Knowledge
        Map."""
        ki = _inline("KI")
        assert ki.count("\n") == 1  # still one line
        display = ki.index("Load and display {project-root}/_bmad/skf/scripts/knowledge/skf-knowledge-index.csv, ")
        offer = ki.index("then offer in one line to explain any fragment by name")
        assert display < offer < ki.index("If the CSV is missing")
        assert ("When the user names one, load its `fragment_file` (a `knowledge/` path, resolved as **Conventions** "
                "say), explain it briefly and name the menu codes whose workflows put it to work, as the Key "
                "Workflows column of the Knowledge Map in `knowledge/overview.md` lists them.") in ki
        assert "| Key Workflows " in _read(REPO / "skills" / "bmod-skf" / "scripts" / "knowledge" / "overview.md")

    def test_no_prose_that_no_step_acts_on(self):
        """#1171 leanness-2, leanness-3 and architecture-6."""
        text = _read(FORGER_SKILL)
        critical = _section(text, "## Critical Actions")
        assert [line for line in critical.splitlines() if line.startswith("- ")][0].endswith(
            "to its own run folder under `{project-root}/_bmad-output/.skf-run/`.")
        assert len([line for line in critical.splitlines() if line.startswith("- ")]) == 2
        for gone in ("skf-knowledge-index.csv` to select", "reading from knowledge/ and workflow files elsewhere",
                     "`references/` holds the pipeline run procedure", "these rows carry no registered skill",
                     "It loads the config, resolves its folders", "for gate-type resolution"):
            assert gone not in text, gone
        assert ("e.g. `shared/references/pipeline-contracts.md` and `knowledge/skill-lifecycle.md`."
                in _section(text, "## Conventions"))

    def test_ws_reads_one_status_call(self):
        """#608 determinism-5: forge-status.py joins the briefs, the inventory,
        the test verdicts, the export manifest and the stopped chain's offer
        (test-skf-forge-status.py runs the call as written), so WS globs and
        reads none of them itself."""
        ws = _inline("WS")
        # The second call prints the saved upstream lines, which the status call does not read
        # (test-skf-upstream-lines.py runs it as written).
        call, upstream = re.findall(r"`(uv run [^`]+)`", ws)
        assert call.startswith('uv run "{skill-root}/scripts/forge-status.py" ')
        assert upstream == 'uv run "{driftSentinelHelper}" line --project-root "{project-root}"'
        # The script finds the inventory under the project root: WS resolves no path itself.
        assert '--project-root "{project-root}"' in call
        assert "<inventory>" not in ws and "skf-skill-inventory.py" not in ws
        for source in ("the briefs", "the skills SKF generated", "their test verdicts", "the export manifest",
                       "a stopped pipeline's offer"):
            assert source in ws, source
        assert "skill-brief.yaml" not in ws and "skf-test-skill-result-latest.json" not in ws

    def test_ws_reads_the_tier_and_the_pending_chain_again(self):
        """SF or a stopped pipeline in the same session changes both after
        activation, and WS is an inline action the second-workflow warning
        does not cover."""
        ws = _inline("WS")
        assert "Read every source again each time WS runs" in ws
        assert "`derived.tier` and `derived.tier_source` from the On Activation step 2 preflight call, run again" in ws
        assert "a stopped pipeline's offer (the On Activation step 5 call)" in ws
        assert "resume offer from On Activation" not in ws

    def test_modes_match_the_agents_doc(self):
        """docs/agents.md maps Management to RS, DS and Campaign, and Delivery to EX."""
        identity = next(line for line in _read(FORGER_SKILL).splitlines() if "five modes" in line)
        management = re.search(r"Management \(([^)]*)\)", identity).group(1)
        assert "rename" in management and "drop" in management and "campaigns" in management, identity
        roles = {"skf-export-skill": "Delivery", "skf-rename-skill": "Management",
                 "skf-drop-skill": "Management", "skf-campaign": "Management"}
        for skill, mode in roles.items():
            role = _section(_read(REPO / "skills" / skill / "SKILL.md"), "## Role")
            assert f"{mode} mode" in role, skill


class TestLifecycleFragment:
    """Suite 13: the knowledge fragment skf-knowledge-index.csv lists for
    pipeline invocation syntax and aliases (#608)."""

    def test_lists_the_live_aliases_and_campaign(self):
        text = _read(LIFECYCLE)
        assert "onboard" not in text  # removed: the forger halts on it
        invocation = _section(text, "## Pipeline Invocation")
        for alias in parse_pipeline.ALIASES:
            assert re.search(rf"^{re.escape(alias)}\s", invocation, re.M), alias
        assert "`CA` (campaign) is not an alias" in invocation

    def test_states_no_threshold_of_its_own(self):
        invocation = _section(_read(LIFECYCLE), "## Pipeline Invocation")
        assert not re.search(r"score\s*[<>]", invocation)
        assert "`shared/references/pipeline-contracts.md` holds each alias's expansion and every threshold" in invocation
        assert "Test Skill's `skf-test-skill/references/init.md` §1b the test threshold each pipeline uses" in invocation
        assert ("A circuit breaker halts the pipeline on the gate a workflow's result fails: TS on any verdict but "
                "PASS, VS on zero coverage.") in invocation
        assert "falls below its quality threshold" not in invocation

    def test_shows_each_alias_with_its_arguments(self):
        """The alias lines take the arguments the parser binds, as the Pipelines paragraph shows them."""
        invocation = _section(_read(LIFECYCLE), "## Pipeline Invocation")
        pipelines = next(p for p in _read(FORGER_SKILL).split("\n\n") if p.startswith("**Pipelines.**"))
        for alias in parse_pipeline.ALIASES:
            [form] = re.findall(rf"`({re.escape(alias)}(?: <[^>`]+>)*)`", pipelines)
            assert re.search(rf"^{re.escape(form)}\s+#", invocation, re.M), form
        chain = ("A chain of codes whose first workflow lacks its input, such as `QS TS EX`, asks for that input "
                 "before any workflow runs (`SF` and `SS` need none), and a headless one halts there instead.")
        assert chain in invocation
        # The codes no bracket completes, as parse-pipeline.py's first_input reports them.
        for token in ("only as `forge <repo-url-or-path> <skill-name>`", "`RS` and `DS` need more than one bracket",
                      "a headless chain led by `CS` leaves the brief to create-skill"):
            assert token in invocation, token
        assert parse_pipeline.FORGE_FORM == "forge <repo-url-or-path> <skill-name>"
        assert set(parse_pipeline.ON_THEIR_OWN) == {"RS", "DS"}

    def test_counts_and_places_every_workflow(self):
        """Every workflow on Ferris's menu sits in one lifecycle phase, and the
        fragment's count matches the workflow folders."""
        workflows = _menu_workflows()
        text = _read(LIFECYCLE)
        assert f"The {len(workflows)} SKF workflows" in text
        assert f"all {len(workflows)} workflow SKILL.md files" in text
        table = [line.split("|") for line in _section(text, "## Pipeline Phases").splitlines()
                 if line.startswith("| ")]
        placed = re.findall(r"\b[A-Z]{2}\b", " ".join(cells[2] for cells in table[1:]))
        assert sorted(placed) == workflows


def _menu_workflows():
    """The codes of the workflows on Ferris's menu, as many as the workflow
    folders (Ferris is not one)."""
    menu = _section(_read(FORGER_SKILL), "## Capabilities")
    rows = re.findall(r"^\| \d+ \| ([A-Z]{2}) \| .*? \| (\S+) \|$", menu, re.M)
    workflows = sorted(code for code, skill in rows if skill.startswith("skf-"))
    folders = [d for d in (REPO / "skills").glob("skf-*") if d.is_dir() and d.name != "skf-forger"]
    assert len(workflows) == len(folders)
    return workflows


class TestKnowledgeOverview:
    """Suite 14: the knowledge overview counts the workflows as the lifecycle
    fragment does."""

    def test_counts_every_workflow(self):
        count = len(_menu_workflows())
        text = _read(REPO / "skills" / "bmod-skf" / "scripts" / "knowledge" / "overview.md")
        assert f"The SKF module has {count} workflows" in text
        row = next(line for line in text.splitlines() if line.startswith("| [skill-lifecycle.md]"))
        assert re.search(rf"\| All {count} +\|$", row), row
