#!/usr/bin/env python3
"""Tests for skf-render-quick-metadata.py.

render_metadata() is pure, so most tests call it directly and assert on
the returned envelope; a frozen `now_fn` injects a deterministic
timestamp. The file mode (--input, --extraction, --skf-root, --output)
runs through main() over files in a temporary folder, a description with
an apostrophe included (#592: the staged file replaces a single-quoted
echo that broke on one).
"""

from __future__ import annotations

import importlib.util
import io
import json
import os
import string
import sys
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location(
    "skf_render_quick_metadata",
    Path(__file__).parents[2] / "skills" / "bmod-skf" / "scripts" / "skf-render-quick-metadata.py",
)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

_hc_spec = importlib.util.spec_from_file_location(
    "skf_health_check_seen_for_parity",
    Path(__file__).parents[2] / "skills" / "bmod-skf" / "scripts" / "skf-health-check-seen.py",
)
health_check = importlib.util.module_from_spec(_hc_spec)
_hc_spec.loader.exec_module(health_check)


def _skf_record(skills: Path, version: str | None = None, text: str | None = None) -> None:
    """SKF's record, bmod-skf/bmod.toml, in the skills folder `skills`, as the skills CLI installs it."""
    record = skills / "bmod-skf" / "bmod.toml"
    record.parent.mkdir(parents=True, exist_ok=True)
    record.write_text(text if text is not None else f'[bmod]\nname = "bmod-skf"\nversion = "{version}"\n',
                      encoding="utf-8")


def _install(project: Path, version_file: str | None = "12.0.1") -> Path:
    """An install's module folder, <project>/_bmad/skf, with the module root `bmad setup skf` writes and, unless
    None, SKF 12's VERSION file a project that has not run the migration still holds."""
    skf_root = project / "_bmad" / "skf"
    (skf_root / "scripts").mkdir(parents=True)
    if version_file is not None:
        (skf_root / "VERSION").write_text(version_file + "\n", encoding="utf-8")
    return skf_root


FROZEN_TS = "2026-05-01T12:00:00Z"


def _payload(**overrides) -> dict:
    """Minimal valid payload; tests override one field at a time."""
    base = {
        "name": "foo",
        "version": "1.2.3",
        "description": "a python lib",
        "language": "python",
        "source_repo": "https://github.com/x/foo",
        "exports": [{"name": "fn", "type": "def"}, {"name": "Cls", "type": "class"}],
        "dependencies": ["requests"],
        "language_hint": None,
        "scope_hint": None,
        "skf_version": "1.2.0",
    }
    base.update(overrides)
    return base


# --------------------------------------------------------------------------
# Constants — must always be literal regardless of input
# --------------------------------------------------------------------------


class TestConstants:
    def test_top_level_constants(self):
        m = mod.render_metadata(_payload(), now_fn=lambda: FROZEN_TS)
        assert m["skill_type"] == "single"
        assert m["spec_version"] == "1.3"
        assert m["source_authority"] == "community"
        assert m["confidence_tier"] == "Quick"
        assert m["generated_by"] == "quick-skill"

    def test_tool_versions_ast_grep_qmd_null(self):
        m = mod.render_metadata(_payload(), now_fn=lambda: FROZEN_TS)
        assert m["tool_versions"]["ast_grep"] is None
        assert m["tool_versions"]["qmd"] is None

    def test_zero_buckets_in_confidence_distribution(self):
        m = mod.render_metadata(_payload(), now_fn=lambda: FROZEN_TS)
        cd = m["confidence_distribution"]
        assert cd["t1"] == 0
        assert cd["t2"] == 0
        assert cd["t3"] == 0

    def test_zero_and_unit_stats(self):
        m = mod.render_metadata(_payload(), now_fn=lambda: FROZEN_TS)
        s = m["stats"]
        assert s["exports_internal"] == 0
        assert s["scripts_count"] == 0
        assert s["assets_count"] == 0
        assert s["public_api_coverage"] == 1.0
        assert s["total_coverage"] == 1.0


# --------------------------------------------------------------------------
# Input-derived
# --------------------------------------------------------------------------


class TestInputDerived:
    def test_echoes_basic_fields(self):
        m = mod.render_metadata(_payload(), now_fn=lambda: FROZEN_TS)
        assert m["name"] == "foo"
        assert m["version"] == "1.2.3"
        assert m["description"] == "a python lib"
        assert m["language"] == "python"
        assert m["source_repo"] == "https://github.com/x/foo"

    def test_skf_version_passes_through(self):
        m = mod.render_metadata(_payload(skf_version="2.0.0-rc.1"), now_fn=lambda: FROZEN_TS)
        assert m["tool_versions"]["skf"] == "2.0.0-rc.1"

    def test_source_package_defaults_to_name(self):
        m = mod.render_metadata(_payload(), now_fn=lambda: FROZEN_TS)
        assert m["source_package"] == "foo"

    def test_source_package_explicit_wins(self):
        m = mod.render_metadata(_payload(source_package="@scope/foo"), now_fn=lambda: FROZEN_TS)
        assert m["source_package"] == "@scope/foo"

    def test_optional_strings_default_to_empty(self):
        m = mod.render_metadata(_payload(), now_fn=lambda: FROZEN_TS)
        assert m["source_root"] == ""
        assert m["source_commit"] == ""
        assert m["compatibility"] == ""

    def test_provenance_hints_echoed_when_provided(self):
        m = mod.render_metadata(
            _payload(language_hint="python", scope_hint="src/foo"),
            now_fn=lambda: FROZEN_TS,
        )
        assert m["provenance"]["language_hint"] == "python"
        assert m["provenance"]["scope_hint"] == "src/foo"

    def test_dependencies_echoed_as_list(self):
        m = mod.render_metadata(_payload(dependencies=["a", "b", "c"]), now_fn=lambda: FROZEN_TS)
        assert m["dependencies"] == ["a", "b", "c"]


# --------------------------------------------------------------------------
# Computed (export-count-driven, timestamp)
# --------------------------------------------------------------------------


class TestComputed:
    def test_timestamp_uses_injected_now(self):
        m = mod.render_metadata(_payload(), now_fn=lambda: FROZEN_TS)
        assert m["generation_date"] == FROZEN_TS

    def test_default_timestamp_format(self):
        # Without an injected now_fn, the real one runs — assert it matches the
        # documented "YYYY-MM-DDTHH:MM:SSZ" shape (don't pin the exact value).
        m = mod.render_metadata(_payload())
        ts = m["generation_date"]
        assert len(ts) == 20
        assert ts.endswith("Z")
        assert ts[4] == "-" and ts[7] == "-" and ts[10] == "T" and ts[13] == ":" and ts[16] == ":"

    def test_t1_low_equals_export_count(self):
        m = mod.render_metadata(_payload(), now_fn=lambda: FROZEN_TS)
        assert m["confidence_distribution"]["t1_low"] == 2

    def test_stats_count_fields_equal_export_count(self):
        m = mod.render_metadata(_payload(), now_fn=lambda: FROZEN_TS)
        s = m["stats"]
        assert s["exports_documented"] == 2
        assert s["exports_public_api"] == 2
        assert s["exports_total"] == 2

    def test_zero_exports_envelope(self):
        m = mod.render_metadata(_payload(exports=[]), now_fn=lambda: FROZEN_TS)
        assert m["exports"] == []
        assert m["confidence_distribution"]["t1_low"] == 0
        s = m["stats"]
        assert s["exports_documented"] == 0
        assert s["exports_public_api"] == 0
        assert s["exports_total"] == 0


# --------------------------------------------------------------------------
# Export normalisation
# --------------------------------------------------------------------------


class TestExportNormalisation:
    def test_accepts_list_of_strings(self):
        m = mod.render_metadata(_payload(exports=["a", "b", "c"]), now_fn=lambda: FROZEN_TS)
        assert m["exports"] == ["a", "b", "c"]

    def test_accepts_list_of_dicts(self):
        m = mod.render_metadata(
            _payload(exports=[{"name": "fn", "type": "def"}, {"name": "Cls", "type": "class"}]),
            now_fn=lambda: FROZEN_TS,
        )
        assert m["exports"] == ["fn", "Cls"]

    def test_dedupes_repeated_names(self):
        m = mod.render_metadata(
            _payload(exports=[{"name": "fn"}, "fn", {"name": "Cls"}]),
            now_fn=lambda: FROZEN_TS,
        )
        assert m["exports"] == ["fn", "Cls"]
        assert m["confidence_distribution"]["t1_low"] == 2

    def test_skips_invalid_items(self):
        m = mod.render_metadata(
            _payload(exports=[None, 42, {"type": "def"}, {"name": "ok"}, ""]),
            now_fn=lambda: FROZEN_TS,
        )
        assert m["exports"] == ["ok"]


# --------------------------------------------------------------------------
# Validation
# --------------------------------------------------------------------------


class TestRequiredFields:
    def test_missing_name_returns_error(self):
        result = mod.render_metadata(
            {"language": "python", "source_repo": "https://github.com/x/y"},
            now_fn=lambda: FROZEN_TS,
        )
        assert "_error" in result
        assert "name" in result["_error"]

    def test_missing_language_returns_error(self):
        result = mod.render_metadata(
            {"name": "foo", "source_repo": "https://github.com/x/y"},
            now_fn=lambda: FROZEN_TS,
        )
        assert "_error" in result
        assert "language" in result["_error"]

    def test_missing_source_repo_returns_error(self):
        result = mod.render_metadata(
            {"name": "foo", "language": "python"}, now_fn=lambda: FROZEN_TS
        )
        assert "_error" in result
        assert "source_repo" in result["_error"]

    def test_empty_string_treated_as_missing(self):
        result = mod.render_metadata(
            {"name": "", "language": "python", "source_repo": "https://github.com/x/y"},
            now_fn=lambda: FROZEN_TS,
        )
        assert "_error" in result


# --------------------------------------------------------------------------
# Defaults
# --------------------------------------------------------------------------


class TestDefaults:
    def test_version_defaults_to_1_0_0(self):
        p = _payload()
        del p["version"]
        m = mod.render_metadata(p, now_fn=lambda: FROZEN_TS)
        assert m["version"] == "1.0.0"

    def test_skf_version_defaults_to_unknown(self):
        p = _payload()
        del p["skf_version"]
        m = mod.render_metadata(p, now_fn=lambda: FROZEN_TS)
        assert m["tool_versions"]["skf"] == "unknown"

    def test_dependencies_default_to_empty_list(self):
        p = _payload()
        del p["dependencies"]
        m = mod.render_metadata(p, now_fn=lambda: FROZEN_TS)
        assert m["dependencies"] == []

    def test_provenance_hints_default_to_null(self):
        p = _payload()
        del p["language_hint"]
        del p["scope_hint"]
        m = mod.render_metadata(p, now_fn=lambda: FROZEN_TS)
        assert m["provenance"]["language_hint"] is None
        assert m["provenance"]["scope_hint"] is None


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------


class TestCli:
    def test_stdin_round_trip(self, monkeypatch, capsys):
        payload = _payload()
        monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(payload)))
        rc = mod.main([])
        assert rc == 0
        out = capsys.readouterr().out
        envelope = json.loads(out)
        assert envelope["name"] == "foo"
        assert envelope["confidence_tier"] == "Quick"

    def test_empty_stdin_returns_2(self, monkeypatch):
        monkeypatch.setattr(sys, "stdin", io.StringIO(""))
        rc = mod.main([])
        assert rc == 2

    def test_invalid_json_returns_2(self, monkeypatch):
        monkeypatch.setattr(sys, "stdin", io.StringIO("{not json"))
        rc = mod.main([])
        assert rc == 2

    def test_array_root_returns_2(self, monkeypatch):
        monkeypatch.setattr(sys, "stdin", io.StringIO("[1,2,3]"))
        rc = mod.main([])
        assert rc == 2

    def test_missing_required_field_returns_1(self, monkeypatch):
        # Missing source_repo
        payload = {"name": "foo", "language": "python"}
        monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(payload)))
        rc = mod.main([])
        assert rc == 1


# --------------------------------------------------------------------------
# File mode: the staged fields, the extraction files and the SKF version
# --------------------------------------------------------------------------


EXTRACT = {"language": "python", "package_name": "foo-pkg", "version": "2.0.0", "description": "From the manifest.",
           "exports": [{"name": "fn", "type": "def", "source_file": "foo/__init__.py"},
                       {"name": "Cls", "type": "class", "source_file": "foo/__init__.py"}],
           "dependencies": ["requests", "pydantic"], "modules": [], "extra": {}, "warnings": []}
STAGED = {"name": "foo", "description": "Lodash's \"utilities\" for `$HOME`", "version": None,
          "language": "python", "source_repo": "https://github.com/x/foo", "source_root": "", "source_commit": "",
          "source_package": "", "compatibility": "", "language_hint": None, "scope_hint": "src/",
          "exports": None}


def _write(path: Path, value) -> str:
    path.write_text(json.dumps(value), encoding="utf-8")
    return str(path)


def _render_files(tmp_path, staged=STAGED, extractions=(EXTRACT,), skf_root=None, flags=()):
    args = ["--input", _write(tmp_path / "metadata-input.json", staged),
            "--output", str(tmp_path / "metadata.json"), *flags]
    for i, extraction in enumerate(extractions):
        args += ["--extraction", _write(tmp_path / f"extract-{i}.json", extraction)]
    if skf_root is not None:
        args += ["--skf-root", str(skf_root)]
    return mod.main(args)


class TestFileMode:
    def test_the_description_reaches_metadata_as_staged(self, tmp_path, capsys):
        assert _render_files(tmp_path) == 0
        written = json.loads((tmp_path / "metadata.json").read_text(encoding="utf-8"))
        assert written["description"] == "Lodash's \"utilities\" for `$HOME`"
        assert json.loads(capsys.readouterr().out) == written

    def test_exports_dependencies_and_version_come_from_the_extraction(self, tmp_path, capsys):
        assert _render_files(tmp_path) == 0
        m = json.loads((tmp_path / "metadata.json").read_text(encoding="utf-8"))
        assert m["exports"] == ["fn", "Cls"] and m["stats"]["exports_documented"] == 2
        assert m["dependencies"] == ["requests", "pydantic"]
        assert (m["version"], m["source_package"]) == ("2.0.0", "foo-pkg")
        assert m["provenance"] == {"language_hint": None, "scope_hint": "src/"}

    @pytest.mark.parametrize("version", [
        "1.0.0$(id)", "1.0.0`id`", "${revision}", "1.0-${build}", "1.0.0;id", "1.0'0", '1.0"0', "1.0 beta", "1.0\n2",
        "1.0.*", "1.0?", "1.[0]", "1.0.0~beta", "../../x", "a/b", "a\\b", "..", "-rf", "@VERSION@", "{{version}}"])
    def test_a_manifest_version_that_is_no_word_is_not_taken(self, tmp_path, capsys, version):
        """The version names the folder the steps type into their commands, and a manifest is the repository's
        text: such a version is read as absent, so the next module's stands, else 1.0.0."""
        for flags in ([], ["--keep-version-prefix"]):
            assert _render_files(tmp_path, extractions=({**EXTRACT, "version": version},), flags=flags) == 0
            assert json.loads((tmp_path / "metadata.json").read_text(encoding="utf-8"))["version"] == "1.0.0"
        module = {"package_name": "foo-core", "version": "9.9.9"}
        assert _render_files(tmp_path, extractions=({**EXTRACT, "version": version}, module)) == 0
        assert json.loads((tmp_path / "metadata.json").read_text(encoding="utf-8"))["version"] == "9.9.9"

    @pytest.mark.parametrize("version", ["2.0.0-rc.1+build.5", "1!2.0.post1", "1.0-SNAPSHOT", "dev", "0", " 3.1 "])
    def test_any_other_manifest_version_is_kept(self, tmp_path, capsys, version):
        assert _render_files(tmp_path, extractions=({**EXTRACT, "version": version},)) == 0
        written = json.loads((tmp_path / "metadata.json").read_text(encoding="utf-8"))
        assert written["version"] == version.strip()

    def test_a_manifest_version_holds_no_other_character(self, tmp_path, capsys):
        """Every character a version can start with, and hold: the steps type it unquoted, so no glob, `~` or other
        character a shell reads in a word is one, and neither is a letter outside ASCII."""
        letters = set(string.ascii_letters + string.digits)
        tried = [*map(chr, range(0x180)), "\u0660", "\u2019", "\u2028", "\uff11"]
        for shape, allowed in (("1{}0", letters | set("._+!-")), ("{}1.0", letters)):
            kept = set()
            for char in tried:
                if shape.startswith("{}") and char.isspace():
                    continue  # whitespace around a version is trimmed
                version = shape.format(char)
                assert _render_files(tmp_path, extractions=({**EXTRACT, "version": version},),
                                     flags=["--keep-version-prefix"]) == 0
                written = json.loads((tmp_path / "metadata.json").read_text(encoding="utf-8"))["version"]
                assert written in (version, "1.0.0"), version
                if written == version:
                    kept.add(char)
            assert kept == allowed, shape

    def test_only_the_version_is_held_to_one_word(self, tmp_path, capsys):
        given = {**EXTRACT, "package_name": "@acme/lib", "description": "Two words, `$HOME`"}
        staged = {**STAGED, "description": None}
        assert _render_files(tmp_path, staged=staged, extractions=(given,)) == 0
        m = json.loads((tmp_path / "metadata.json").read_text(encoding="utf-8"))
        assert (m["source_package"], m["description"]) == ("@acme/lib", "Two words, `$HOME`")

    def test_modules_aggregate_in_order_each_name_once(self, tmp_path, capsys):
        child = {"package_name": "foo-core", "version": "9.9.9", "exports": [{"name": "Core"}, {"name": "fn"}],
                 "dependencies": ["requests", "attrs"]}
        assert _render_files(tmp_path, extractions=(EXTRACT, child)) == 0
        m = json.loads((tmp_path / "metadata.json").read_text(encoding="utf-8"))
        assert m["exports"] == ["fn", "Cls", "Core"]
        assert m["dependencies"] == ["requests", "pydantic", "attrs"]
        assert m["version"] == "2.0.0", "the parent manifest's version"

    def test_an_export_two_modules_list_counts_once(self, tmp_path, capsys):
        """#1174: Quick Skill reports the count metadata.json holds, so a name two modules
        export is one export in every count the renderer writes."""
        module = {"package_name": "foo-core", "exports": [{"name": "Cls", "type": "class"}, {"name": "Core"}]}
        assert _render_files(tmp_path, extractions=(EXTRACT, module)) == 0
        m = json.loads((tmp_path / "metadata.json").read_text(encoding="utf-8"))
        assert m["exports"] == ["fn", "Cls", "Core"]
        counts = (m["stats"]["exports_documented"], m["stats"]["exports_public_api"], m["stats"]["exports_total"],
                  m["confidence_distribution"]["t1_low"])
        assert counts == (3, 3, 3, 3)

    def test_the_staged_fields_win(self, tmp_path, capsys):
        staged = {**STAGED, "version": "0.5.0", "exports": ["only", "these"], "source_package": "@x/foo"}
        assert _render_files(tmp_path, staged=staged) == 0
        m = json.loads((tmp_path / "metadata.json").read_text(encoding="utf-8"))
        assert (m["version"], m["exports"], m["source_package"]) == ("0.5.0", ["only", "these"], "@x/foo")

    def test_no_extraction_falls_back_to_the_defaults(self, tmp_path, capsys):
        assert _render_files(tmp_path, staged={**STAGED, "description": ""}, extractions=()) == 0
        m = json.loads((tmp_path / "metadata.json").read_text(encoding="utf-8"))
        assert (m["version"], m["exports"], m["source_package"], m["description"]) == ("1.0.0", [], "foo", "")

    def test_a_skills_module_extraction_renders_like_a_library(self, tmp_path, capsys):
        module = {"package_name": "demo", "exports": [
            {"name": "alpha", "type": "skill", "brief_description": "Builds.", "source_file": "skills/alpha/SKILL.md"},
            {"name": "BA", "type": "menu-code", "brief_description": "x", "source_file": "skills/module-help.csv"}]}
        assert _render_files(tmp_path, staged={**STAGED, "language": "markdown"}, extractions=(module,)) == 0
        m = json.loads((tmp_path / "metadata.json").read_text(encoding="utf-8"))
        assert m["exports"] == ["alpha", "BA"] and m["confidence_distribution"]["t1_low"] == 2


class TestSkfVersion:
    def test_package_json_first(self, tmp_path):
        (tmp_path / "package.json").write_text('{"version": "3.0.0"}', encoding="utf-8")
        (tmp_path / "VERSION").write_text("2.9.0\n", encoding="utf-8")
        assert mod.probe_skf_version(tmp_path) == "3.0.0"

    def test_then_the_version_file(self, tmp_path):
        (tmp_path / "VERSION").write_text("3.0.0-rc.2\n", encoding="utf-8")
        assert mod.probe_skf_version(tmp_path) == "3.0.0-rc.2"

    def test_else_unknown(self, tmp_path):
        assert mod.probe_skf_version(tmp_path / "missing") == "unknown"
        assert mod.probe_skf_version(None) == "unknown"

    def test_an_install_reads_the_record_in_the_projects_skills_folder_first(self, tmp_path):
        """SKF 13 writes its version only in the record the skills CLI installs: a skills-CLI install has no
        package.json or VERSION of SKF 13's in _bmad/skf/, and SKF 12's VERSION there is not the SKF that runs."""
        skf_root = _install(tmp_path / "project")
        _skf_record(tmp_path / "project" / ".claude" / "skills", "13.0.0-rc.1")
        assert mod.probe_skf_version(skf_root, home=tmp_path / "home") == "13.0.0-rc.1"
        assert mod.probe_skf_version(str(skf_root), home=tmp_path / "home") == "13.0.0-rc.1"

    def test_a_global_install_reads_the_home_folders_record(self, tmp_path):
        """`npx skills add -g` puts the record in the home folder's agent skills folder."""
        skf_root = _install(tmp_path / "project", version_file=None)
        _skf_record(tmp_path / "home" / ".agents" / "skills", "13.0.1")
        assert mod.probe_skf_version(skf_root, home=tmp_path / "home") == "13.0.1"

    def test_the_projects_record_before_the_home_folders(self, tmp_path):
        skf_root = _install(tmp_path / "project")
        _skf_record(tmp_path / "home" / ".agents" / "skills", "13.0.1")
        _skf_record(tmp_path / "project" / ".cursor" / "skills", "13.0.0")
        assert mod.probe_skf_version(skf_root, home=tmp_path / "home") == "13.0.0"

    def test_the_home_folder_defaults_to_the_users(self, tmp_path, monkeypatch):
        home = tmp_path / "home"
        _skf_record(home / ".claude" / "skills", "13.2.0")
        monkeypatch.setenv("HOME", str(home))
        monkeypatch.setenv("USERPROFILE", str(home))
        assert mod.probe_skf_version(_install(tmp_path / "project", version_file=None)) == "13.2.0"

    @pytest.mark.parametrize("text", [
        "[bmod\nversion = 1\n",                       # not TOML
        'version = "13.0.0"\n',                        # no [bmod]
        'bmod = "13.0.0"\n',                           # [bmod] not a table
        '[bmod]\nname = "bmod-skf"\n',                # no version
        '[bmod]\nversion = ""\n',
        '[bmod]\nversion = 13\n',
        '[bmod]\nversion = "unknown"\n',              # the sentinel the probe returns
    ])
    def test_a_record_with_no_usable_version_falls_through(self, tmp_path, text):
        skf_root = _install(tmp_path / "project")
        _skf_record(tmp_path / "project" / ".claude" / "skills", text=text)
        assert mod.probe_skf_version(skf_root, home=tmp_path / "home") == "12.0.1"
        _skf_record(tmp_path / "project" / ".cursor" / "skills", "13.0.0")
        assert mod.probe_skf_version(skf_root, home=tmp_path / "home") == "13.0.0"

    def test_with_no_record_an_install_reads_its_version_file(self, tmp_path):
        assert mod.probe_skf_version(_install(tmp_path / "project"), home=tmp_path / "home") == "12.0.1"
        assert mod.probe_skf_version(_install(tmp_path / "bare", None), home=tmp_path / "home") == "unknown"

    @pytest.mark.parametrize("parts", [("skf",), ("_bmad", "other"), ("bmad", "skf")])
    def test_only_an_installs_module_folder_reads_records(self, tmp_path, parts):
        """A record beside any other folder is not this install's: package.json and VERSION decide there."""
        root = tmp_path.joinpath(*parts)
        root.mkdir(parents=True)
        (root / "VERSION").write_text("3.0.0\n", encoding="utf-8")
        for base in (tmp_path, root.parent, tmp_path / "home"):
            _skf_record(base / ".claude" / "skills", "13.0.0")
        assert mod.record_version(root, home=tmp_path / "home") is None
        assert mod.probe_skf_version(root, home=tmp_path / "home") == "3.0.0"

    @pytest.mark.parametrize("layout", ["project", "home", "both", "none", "broken-first", "home-is-project",
                                        "sorted"])
    def test_the_same_record_as_the_health_check(self, tmp_path, layout):
        """skf-health-check-seen.py's record_version, from the module root, finds the record the probe finds
        from the module folder above it: issues and metadata.json name the same SKF version."""
        project, home = tmp_path / "project", tmp_path / "home"
        skf_root = _install(project)
        if layout in ("project", "both"):
            _skf_record(project / ".claude" / "skills", "13.0.0")
        if layout in ("home", "both"):
            _skf_record(home / ".agents" / "skills", "13.0.1")
        if layout == "broken-first":
            _skf_record(project / ".agents" / "skills", text="[bmod\n")
            _skf_record(project / ".claude" / "skills", "13.0.2")
        if layout == "home-is-project":
            home = project
            _skf_record(project / ".claude" / "skills", "13.0.3")
        if layout == "sorted":
            _skf_record(project / ".windsurf" / "skills", "13.0.5")
            _skf_record(project / ".agents" / "skills", "13.0.4")
        ours = mod.record_version(skf_root, home=home)
        assert ours == health_check.record_version(skf_root / "scripts", home=home)
        assert ours == {"project": "13.0.0", "home": "13.0.1", "both": "13.0.0", "none": None,
                        "broken-first": "13.0.2", "home-is-project": "13.0.3", "sorted": "13.0.4"}[layout]

    @pytest.mark.skipif(os.name == "nt" or not hasattr(os, "geteuid") or os.geteuid() == 0,
                        reason="POSIX permissions; root reads anything")
    def test_a_skills_folder_it_cannot_read_holds_no_record(self, tmp_path):
        skf_root = _install(tmp_path / "project")
        locked = tmp_path / "project" / ".agents"
        _skf_record(locked / "skills", "99.0.0")
        _skf_record(tmp_path / "project" / ".claude" / "skills", "13.0.0")
        locked.chmod(0)
        try:
            assert mod.probe_skf_version(skf_root, home=tmp_path / "home") == "13.0.0"
            assert health_check.record_version(skf_root / "scripts", home=tmp_path / "home") == "13.0.0"
        finally:
            locked.chmod(0o755)

    def test_the_render_carries_the_record_of_a_skills_cli_install(self, tmp_path):
        skf_root = _install(tmp_path / "project")
        _skf_record(tmp_path / "project" / ".claude" / "skills", "13.0.0-rc.1")
        assert _render_files(tmp_path, skf_root=skf_root) == 0
        written = json.loads((tmp_path / "metadata.json").read_text(encoding="utf-8"))
        assert written["tool_versions"]["skf"] == "13.0.0-rc.1"

    def test_the_render_carries_it(self, tmp_path, capsys):
        root = tmp_path / "skf"
        root.mkdir()
        (root / "VERSION").write_text("3.0.0\n", encoding="utf-8")
        assert _render_files(tmp_path, skf_root=root) == 0
        assert json.loads((tmp_path / "metadata.json").read_text(encoding="utf-8"))["tool_versions"]["skf"] == "3.0.0"


class TestFileModeErrors:
    def test_an_unreadable_input_returns_2(self, tmp_path, capsys):
        assert mod.main(["--input", str(tmp_path / "missing.json")]) == 2
        assert "cannot read --input" in capsys.readouterr().err

    def test_a_bad_extraction_returns_2(self, tmp_path, capsys):
        (tmp_path / "bad.json").write_text("[1]", encoding="utf-8")
        assert mod.main(["--input", _write(tmp_path / "in.json", STAGED), "--extraction", str(tmp_path / "bad.json")]) == 2
        assert "must hold a JSON object" in capsys.readouterr().err

    def test_a_missing_required_field_returns_1(self, tmp_path, capsys):
        assert mod.main(["--input", _write(tmp_path / "in.json", {**STAGED, "source_repo": ""})]) == 1


# --------------------------------------------------------------------------
# A tag pin: dequal@v2.0.3 names version 2.0.3
# --------------------------------------------------------------------------

_REPO = Path(__file__).parents[2]
_vo_spec = importlib.util.spec_from_file_location(
    "skf_validate_output_for_tag_pin", _REPO / "skills" / "bmod-skf" / "scripts" / "skf-validate-output.py",
)
validate_output = importlib.util.module_from_spec(_vo_spec)
_vo_spec.loader.exec_module(validate_output)


def _snippet_header(skill_name: str, version: str) -> str:
    """The first two lines of Quick Skill's context-snippet.md format, filled as compile.md §4 fills them."""
    template = (_REPO / "skills" / "skf-quick-skill" / "assets" / "skill-template.md").read_text(encoding="utf-8")
    lines = [line for line in template.splitlines() if line.startswith(("[{skill_name} v{version}]", "|IMPORTANT:"))]
    assert len(lines) == 2, lines
    return "\n".join(line.replace("{skill_name}", skill_name).replace("{version}", version) for line in lines)


class TestTagPin:
    """A campaign Tier B pins a repository that tags with v as `<url>@v2.0.3`, and Quick Skill stages that version:
    metadata.json, the version folder and the snippet header name 2.0.3, and source_commit keeps the tag."""

    @pytest.mark.parametrize("given, expected", [
        ("v2.0.3", "2.0.3"),
        ("V1.0", "1.0"),
        ("v1.2.3-rc.1", "1.2.3-rc.1"),
        ("2.0.3", "2.0.3"),
        ("vnext", "vnext"),
        ("vv2.0.3", "vv2.0.3"),
    ])
    def test_one_leading_v_before_a_digit_is_dropped(self, given, expected):
        assert mod.render_metadata(_payload(version=given), now_fn=lambda: FROZEN_TS)["version"] == expected

    def test_source_commit_keeps_the_tag(self):
        m = mod.render_metadata(_payload(version="v2.0.3", source_commit="v2.0.3"), now_fn=lambda: FROZEN_TS)
        assert (m["version"], m["source_commit"]) == ("2.0.3", "v2.0.3")

    def test_a_manifest_version_written_as_a_tag_loses_its_v(self, tmp_path, capsys):
        assert _render_files(tmp_path, extractions=({**EXTRACT, "version": "v0.4.0"},)) == 0
        assert json.loads((tmp_path / "metadata.json").read_text(encoding="utf-8"))["version"] == "0.4.0"

    def test_the_snippet_header_has_no_doubled_v(self, tmp_path, capsys):
        staged = {**STAGED, "name": "dequal", "version": "v2.0.3", "source_commit": "v2.0.3"}
        assert _render_files(tmp_path, staged=staged) == 0
        version = json.loads((tmp_path / "metadata.json").read_text(encoding="utf-8"))["version"]
        package = tmp_path / "skills" / "dequal" / version / "dequal"
        package.mkdir(parents=True)
        (package / "metadata.json").write_text((tmp_path / "metadata.json").read_text(encoding="utf-8"),
                                               encoding="utf-8")
        draft = tmp_path / "draft"
        draft.mkdir()
        snippet = _snippet_header("dequal", version) + "\n|api: dequal()\n"
        (draft / "context-snippet.md").write_text(snippet, encoding="utf-8")

        result = validate_output.check_snippet_draft(draft, package)
        assert package.parent.name == "2.0.3"
        assert snippet.startswith("[dequal v2.0.3]|root: skills/dequal/")
        assert "vv" not in snippet
        assert result["version"] == "2.0.3"
        assert [i for i in result["issues"] if i["field"] == "header"] == [], result["issues"]
        assert "vv" not in json.dumps(result["issues"])

    # #1341 round 1: when the plain-version folder holds another workflow's build, Quick Skill's step 5 renders the
    # tag pin again with its v, so the skill is written to v2.0.3 as before SKF 14.0, not over that build.
    @pytest.mark.parametrize("given", ["v2.0.3", "V1.0", "2.0.3", "vnext"])
    def test_keep_version_prefix_keeps_the_version_as_written(self, given):
        m = mod.render_metadata(_payload(version=given), now_fn=lambda: FROZEN_TS, keep_version_prefix=True)
        assert m["version"] == given

    def test_keep_version_prefix_still_defaults_to_1_0_0(self):
        m = mod.render_metadata(_payload(version=None), now_fn=lambda: FROZEN_TS, keep_version_prefix=True)
        assert m["version"] == "1.0.0"

    def test_keep_version_prefix_on_the_command_line(self, tmp_path, capsys):
        staged = {**STAGED, "name": "dequal", "version": "v2.0.3", "source_commit": "v2.0.3"}
        rendered = tmp_path / "metadata.json"
        assert _render_files(tmp_path, staged=staged) == 0
        plain = json.loads(rendered.read_text(encoding="utf-8"))
        assert _render_files(tmp_path, staged=staged, flags=["--keep-version-prefix"]) == 0
        kept = json.loads(rendered.read_text(encoding="utf-8"))
        assert (plain["version"], kept["version"]) == ("2.0.3", "v2.0.3")
        assert plain["source_commit"] == kept["source_commit"] == "v2.0.3"
        # Only the version differs: the rest of the file is rendered as before.
        for m in (plain, kept):
            m.pop("version")
            m.pop("generation_date")
        assert plain == kept
