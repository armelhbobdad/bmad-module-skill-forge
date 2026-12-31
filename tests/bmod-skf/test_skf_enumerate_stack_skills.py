#!/usr/bin/env python3
"""Tests for skf-enumerate-stack-skills.py.

Covers the exports resolution cascade documented in
`skills/skf-create-stack-skill/references/compose-extract.md` §1:

  1. metadata.json — exports[] populated, hash captured, confidence=T1
  2. references/   — heuristic `## API` / `## Exports` parse, hash=null, T2
  3. SKILL.md      — heuristic `## Exports` / `## API Surface` parse, T2
  4. None          — empty exports, T1-low, warning emitted

Plus:
  - Cycle detection on `composes: [...]` (direct + transitive)
  - Ownership: only packages whose metadata.json carries an SKF marker are
    enumerated; other skill folders and top-level links go to
    `not_skf_output`, and unreadable metadata counts as a warning
  - evidence_tier: the dominant confidence_distribution bin, ties to the
    weaker tier, beside the exports-source `confidence`
  - The metadata.json fields each entry carries (skill_type, language,
    confidence_tier on its skill_type's scale, exports_documented,
    metadata_schema_version, source_repo and source_root with basenames,
    metadata_name, version, and source_authority lower case or null)
  - --bundle-entries: the compose-mode bundle entry skeleton of each named
    skill, in the order given, confidence its evidence_tier, and the names
    no skill answers to
  - --expect-hashes: changed, missing and new skills against a recorded run
  - candidates: explicit, manifest and active-link candidates, the
    exclusion reasons, stale manifest keys and manifest parse errors
  - scope: the --pairs pairs split by the skills in scope, and the in-scope
    names that are no inventory skill, with the names given as --skills or
    read from a saved enumerate result with --inventory (one of the two)
  - terms: each skill's name and source basenames as aliases, deduped in
    inventory order, with generic repository and folder names and a URL's
    host left out and a `-cli` name's stem added, the skills --only names,
    written and printed, and the inputs that exit 1 writing nothing; with
    --skill-docs, more plain words left out and two spellings of a name
    that ends in one, and without it the same bytes as before
  - CLI subprocess invocation produces valid JSON
  - Empty skills root → empty inventory, exit 0
  - Bad skills root → exit 1
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).parents[2]
SCRIPT_PATH = REPO_ROOT / "skills" / "bmod-skf" / "scripts" / "skf-enumerate-stack-skills.py"

spec = importlib.util.spec_from_file_location("skf_enumerate_stack_skills", SCRIPT_PATH)
mod = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(mod)


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------


def _write(path: Path, content: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def _make_skill(
    root: Path,
    name: str,
    *,
    skill_md: str | None = "# placeholder\n",
    metadata: dict | None = None,
    references: dict[str, str] | None = None,
    marked: bool = True,
) -> Path:
    """Create a skill package under `root` with optional artifacts.

    `metadata` is dumped as metadata.json (None → no file); with `marked`
    (the default) it carries the SKF marker `generated_by: create-skill`, so
    the package counts as one SKF generated. `references` maps file name →
    markdown content (None → no dir).
    """
    skill_dir = root / name
    skill_dir.mkdir(parents=True, exist_ok=True)
    if skill_md is not None:
        (skill_dir / "SKILL.md").write_text(skill_md, encoding="utf-8")
    if metadata is not None and marked:
        metadata = {**metadata, "generated_by": metadata.get("generated_by", "create-skill")}
    if metadata is not None:
        (skill_dir / "metadata.json").write_text(
            json.dumps(metadata, indent=2), encoding="utf-8"
        )
    if references is not None:
        refs = skill_dir / "references"
        refs.mkdir(exist_ok=True)
        for fname, body in references.items():
            (refs / fname).write_text(body, encoding="utf-8")
    return skill_dir


def _make_nested_skill(
    root: Path,
    name: str,
    version: str,
    *,
    skill_md: str | None = "# placeholder\n",
    metadata: dict | None = None,
    references: dict[str, str] | None = None,
    active: bool = True,
    marked: bool = True,
) -> Path:
    """Create a version-nested skill package and return the inner package dir.

    Layout (knowledge/version-paths.md):
        {root}/{name}/{version}/{name}/SKILL.md
        {root}/{name}/active -> {version}      (when `active` is True)
    """
    pkg = _make_skill(
        root / name / version,
        name,
        skill_md=skill_md,
        metadata=metadata,
        references=references,
        marked=marked,
    )
    if active:
        import pytest

        link = root / name / "active"
        try:
            os.symlink(version, link, target_is_directory=True)
        except (OSError, NotImplementedError):
            pytest.skip("symlinks not supported on this platform")
    return pkg


def _expected_hash(content: bytes) -> str:
    return "sha256:" + hashlib.sha256(content).hexdigest()


def _symlink(target: Path, link: Path) -> None:
    """Create a directory link at `link`, skipping where links are unsupported."""
    import pytest

    link.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.symlink(target, link, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks not supported on this platform")


def _write_bytes(path: Path, content: bytes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return path


# --------------------------------------------------------------------------
# resolve_skill — metadata.json path
# --------------------------------------------------------------------------


class TestResolveFromMetadata:
    def test_metadata_with_exports_list_of_strings(self, tmp_path: Path) -> None:
        skill_dir = _make_skill(
            tmp_path,
            "skill-a",
            metadata={"name": "skill-a", "exports": ["fn_one", "Klass", "CONST"]},
        )
        meta_bytes = (skill_dir / "metadata.json").read_bytes()
        entry, composes, warnings = mod.resolve_skill(skill_dir, "skill-a")
        assert entry["exports"] == ["fn_one", "Klass", "CONST"]
        assert entry["exports_source"] == "metadata"
        assert entry["confidence"] == "T1"
        assert entry["metadata_hash"] == _expected_hash(meta_bytes)
        assert composes == []
        assert warnings == []

    def test_metadata_with_exports_list_of_dicts(self, tmp_path: Path) -> None:
        # render-quick-metadata.py emits {name, type, source_file} dicts —
        # the enumerator must accept that shape too.
        skill_dir = _make_skill(
            tmp_path,
            "skill-a",
            metadata={
                "name": "skill-a",
                "exports": [
                    {"name": "fn_one", "type": "def"},
                    {"name": "Klass", "type": "class"},
                ],
            },
        )
        entry, _, _ = mod.resolve_skill(skill_dir, "skill-a")
        assert entry["exports"] == ["fn_one", "Klass"]
        assert entry["exports_source"] == "metadata"

    def test_metadata_with_empty_exports(self, tmp_path: Path) -> None:
        # Empty exports[] is still authoritative — don't fall through.
        skill_dir = _make_skill(
            tmp_path,
            "skill-empty",
            metadata={"name": "skill-empty", "exports": []},
            references={"a.md": "## Exports\n- ghost\n"},
        )
        entry, _, _ = mod.resolve_skill(skill_dir, "skill-empty")
        assert entry["exports"] == []
        assert entry["exports_source"] == "metadata"
        assert entry["metadata_hash"] is not None

    def test_metadata_without_exports_field_falls_through(self, tmp_path: Path) -> None:
        # metadata.json exists, valid JSON, but no exports[] — fall to references.
        skill_dir = _make_skill(
            tmp_path,
            "skill-x",
            metadata={"name": "skill-x", "description": "no exports field"},
            references={"a.md": "## Exports\n- fallback_fn\n"},
        )
        entry, _, _ = mod.resolve_skill(skill_dir, "skill-x")
        assert entry["exports"] == ["fallback_fn"]
        assert entry["exports_source"] == "references"
        # Hash from metadata.json is preserved even though exports came
        # from references — callers may want it for provenance.
        assert entry["metadata_hash"] is not None

    def test_malformed_metadata_falls_through_with_warning(self, tmp_path: Path) -> None:
        skill_dir = _make_skill(
            tmp_path,
            "skill-bad",
            metadata=None,  # write a custom bad blob below
            references={"a.md": "## Exports\n- recovered\n"},
        )
        (skill_dir / "metadata.json").write_text("{not json", encoding="utf-8")
        entry, _, warnings = mod.resolve_skill(skill_dir, "skill-bad")
        assert entry["exports"] == ["recovered"]
        assert entry["exports_source"] == "references"
        # The hash is still recorded — malformed JSON is still hashable bytes.
        assert entry["metadata_hash"] is not None
        assert any("not valid JSON" in w for w in warnings)

    def test_metadata_with_composes_records_graph_input(self, tmp_path: Path) -> None:
        skill_dir = _make_skill(
            tmp_path,
            "skill-stack",
            metadata={
                "name": "skill-stack",
                "exports": ["combined"],
                "composes": ["skill-a", "skill-b"],
            },
        )
        _, composes, _ = mod.resolve_skill(skill_dir, "skill-stack")
        assert composes == ["skill-a", "skill-b"]


# --------------------------------------------------------------------------
# resolve_skill — references/ path
# --------------------------------------------------------------------------


class TestResolveFromReferences:
    def test_references_api_section(self, tmp_path: Path) -> None:
        skill_dir = _make_skill(
            tmp_path,
            "skill-r",
            metadata=None,
            references={
                "exports.md": (
                    "# Exports overview\n\n"
                    "Some intro prose.\n\n"
                    "## API\n\n"
                    "- compute_score\n"
                    "- `serialize`\n"
                    "- normalize_path\n\n"
                    "## Other section\n"
                    "- ignored_after_boundary\n"
                ),
            },
        )
        entry, _, _ = mod.resolve_skill(skill_dir, "skill-r")
        assert entry["exports"] == ["compute_score", "serialize", "normalize_path"]
        assert entry["exports_source"] == "references"
        assert entry["confidence"] == "T2"
        assert entry["metadata_hash"] is None

    def test_references_exports_section(self, tmp_path: Path) -> None:
        # `## Exports` heading should also match.
        skill_dir = _make_skill(
            tmp_path,
            "skill-r2",
            metadata=None,
            references={"api.md": "## Exports\n- foo\n- bar\n"},
        )
        entry, _, _ = mod.resolve_skill(skill_dir, "skill-r2")
        assert entry["exports"] == ["foo", "bar"]
        assert entry["exports_source"] == "references"

    def test_references_dedup_across_files(self, tmp_path: Path) -> None:
        skill_dir = _make_skill(
            tmp_path,
            "skill-r3",
            metadata=None,
            references={
                "a.md": "## API\n- shared_name\n- only_in_a\n",
                "b.md": "## Exports\n- shared_name\n- only_in_b\n",
            },
        )
        entry, _, _ = mod.resolve_skill(skill_dir, "skill-r3")
        # Files visited in sorted order (a then b); shared_name not duplicated.
        assert entry["exports"] == ["shared_name", "only_in_a", "only_in_b"]

    def test_references_dir_missing_falls_through(self, tmp_path: Path) -> None:
        # No metadata, no references/, but a SKILL.md with Exports section.
        skill_dir = _make_skill(
            tmp_path,
            "skill-s",
            skill_md="# header\n\n## Exports\n- from_prose\n",
            metadata=None,
            references=None,
        )
        entry, _, _ = mod.resolve_skill(skill_dir, "skill-s")
        assert entry["exports"] == ["from_prose"]
        assert entry["exports_source"] == "skill-md"


# --------------------------------------------------------------------------
# resolve_skill — SKILL.md path
# --------------------------------------------------------------------------


class TestResolveFromSkillMd:
    def test_skill_md_exports_section(self, tmp_path: Path) -> None:
        skill_dir = _make_skill(
            tmp_path,
            "skill-m",
            skill_md=(
                "# Skill M\n\n"
                "## Exports\n\n"
                "- handle_request\n"
                "- `cleanup`\n\n"
                "## Conventions\n"
                "- ignored\n"
            ),
            metadata=None,
        )
        entry, _, _ = mod.resolve_skill(skill_dir, "skill-m")
        assert entry["exports"] == ["handle_request", "cleanup"]
        assert entry["exports_source"] == "skill-md"
        assert entry["confidence"] == "T2"
        assert entry["metadata_hash"] is None

    def test_skill_md_api_surface_section(self, tmp_path: Path) -> None:
        skill_dir = _make_skill(
            tmp_path,
            "skill-m2",
            skill_md="# x\n\n## API Surface\n- surfaced_fn\n",
            metadata=None,
        )
        entry, _, _ = mod.resolve_skill(skill_dir, "skill-m2")
        assert entry["exports"] == ["surfaced_fn"]
        assert entry["exports_source"] == "skill-md"

    def test_skill_md_with_nothing_yields_unknown(self, tmp_path: Path) -> None:
        skill_dir = _make_skill(
            tmp_path,
            "skill-nothing",
            skill_md="# title only\n\nno exports here\n",
            metadata=None,
        )
        entry, _, warnings = mod.resolve_skill(skill_dir, "skill-nothing")
        assert entry["exports"] == []
        assert entry["exports_source"] == "unknown"
        assert entry["confidence"] == "T1-low"
        assert entry["metadata_hash"] is None
        assert any("no exports found" in w for w in warnings)


# --------------------------------------------------------------------------
# Section parsing edge cases
# --------------------------------------------------------------------------


class TestParseListSection:
    def test_heading_not_present(self) -> None:
        assert mod._parse_list_section("# header\n- a\n", ("## Exports",)) == []

    def test_only_first_matching_section_used_by_h2_boundary(self) -> None:
        # First `## Exports` matches; the second `##` heading ends the section,
        # so items after it are not collected by THAT section.
        content = (
            "## Exports\n"
            "- one\n"
            "## Other\n"
            "- not_an_export\n"
            "## Exports\n"
            "- two\n"
        )
        # Implementation takes the FIRST matching section only.
        assert mod._parse_list_section(content, ("## Exports",)) == ["one"]

    def test_bullet_variants(self) -> None:
        content = "## Exports\n- a\n* b\n+ c\n"
        assert mod._parse_list_section(content, ("## Exports",)) == ["a", "b", "c"]

    def test_non_list_lines_ignored(self) -> None:
        content = (
            "## Exports\n"
            "\n"
            "Some prose intro.\n"
            "\n"
            "- real_one\n"
            "  - nested_indented\n"
            "- real_two\n"
        )
        names = mod._parse_list_section(content, ("## Exports",))
        # Nested bullet still parses (starts with `-`); that's acceptable.
        assert "real_one" in names
        assert "real_two" in names
        assert "nested_indented" in names


# --------------------------------------------------------------------------
# Cycle detection
# --------------------------------------------------------------------------


class TestDetectCycles:
    def test_no_cycle_empty_graph(self) -> None:
        assert mod.detect_cycles({}) == []

    def test_no_cycle_linear(self) -> None:
        assert mod.detect_cycles({"a": ["b"], "b": ["c"], "c": []}) == []

    def test_direct_cycle(self) -> None:
        # a → b → a
        assert mod.detect_cycles({"a": ["b"], "b": ["a"]}) == ["a"]

    def test_self_cycle(self) -> None:
        assert mod.detect_cycles({"a": ["a"]}) == ["a"]

    def test_transitive_cycle(self) -> None:
        # a → b → c → a
        assert mod.detect_cycles({"a": ["b"], "b": ["c"], "c": ["a"]}) == ["a"]

    def test_external_reference_no_cycle(self) -> None:
        # composes targets that are not in graph (out-of-root) are ignored.
        assert mod.detect_cycles({"a": ["external", "b"], "b": []}) == []


# --------------------------------------------------------------------------
# enumerate_stack_skills — end-to-end
# --------------------------------------------------------------------------


class TestEnumerateStackSkills:
    def test_empty_skills_root(self, tmp_path: Path) -> None:
        result = mod.enumerate_stack_skills(tmp_path)
        assert result == {"skills": [], "cycles": [], "warnings": [], "not_skf_output": []}

    def test_single_skill_with_metadata(self, tmp_path: Path) -> None:
        _make_skill(
            tmp_path,
            "alpha",
            metadata={"name": "alpha", "exports": ["a", "b"]},
        )
        result = mod.enumerate_stack_skills(tmp_path)
        assert len(result["skills"]) == 1
        s = result["skills"][0]
        assert s["name"] == "alpha"
        assert s["path"] == "alpha"
        assert s["exports"] == ["a", "b"]
        assert s["exports_source"] == "metadata"
        assert s["confidence"] == "T1"
        assert s["metadata_hash"] is not None
        assert result["cycles"] == []
        assert result["warnings"] == []

    def test_cascade_mix(self, tmp_path: Path) -> None:
        _make_skill(
            tmp_path,
            "a-meta",
            metadata={"name": "a-meta", "exports": ["m1"]},
        )
        # Marked metadata without an `exports` key falls through the cascade.
        _make_skill(
            tmp_path,
            "b-refs",
            metadata={"name": "b-refs"},
            references={"x.md": "## API\n- r1\n- r2\n"},
        )
        _make_skill(
            tmp_path,
            "c-prose",
            skill_md="# c\n## API Surface\n- p1\n",
            metadata={"name": "c-prose"},
        )
        _make_skill(
            tmp_path,
            "d-none",
            skill_md="# d\n",
            metadata={"name": "d-none"},
        )
        # A module's own skill: no metadata.json, so not SKF output.
        _make_skill(
            tmp_path,
            "e-module",
            skill_md="# e\n## API Surface\n- m1\n",
            metadata=None,
        )
        result = mod.enumerate_stack_skills(tmp_path)
        by_name = {s["name"]: s for s in result["skills"]}
        assert by_name["a-meta"]["exports_source"] == "metadata"
        assert by_name["b-refs"]["exports_source"] == "references"
        assert by_name["c-prose"]["exports_source"] == "skill-md"
        assert by_name["d-none"]["exports_source"] == "unknown"
        assert by_name["d-none"]["confidence"] == "T1-low"
        assert any("d-none: no exports found" in w for w in result["warnings"])
        assert "e-module" not in by_name
        assert result["not_skf_output"] == ["e-module"]

    def test_cycle_in_composes(self, tmp_path: Path) -> None:
        _make_skill(
            tmp_path,
            "alpha",
            metadata={"name": "alpha", "exports": [], "composes": ["beta"]},
        )
        _make_skill(
            tmp_path,
            "beta",
            metadata={"name": "beta", "exports": [], "composes": ["alpha"]},
        )
        result = mod.enumerate_stack_skills(tmp_path)
        assert "alpha" in result["cycles"]
        assert any("composes cycle detected" in w for w in result["warnings"])

    def test_external_compose_target_no_cycle(self, tmp_path: Path) -> None:
        # alpha composes "not-in-root" → not a cycle, no warning.
        _make_skill(
            tmp_path,
            "alpha",
            metadata={
                "name": "alpha",
                "exports": ["x"],
                "composes": ["not-in-root"],
            },
        )
        result = mod.enumerate_stack_skills(tmp_path)
        assert result["cycles"] == []

    def test_hidden_dirs_ignored(self, tmp_path: Path) -> None:
        # Dotfiles/hidden dirs (`.git`, `.analysis`, etc.) must not appear.
        (tmp_path / ".git").mkdir()
        (tmp_path / ".git" / "SKILL.md").write_text("# hidden\n")
        _make_skill(
            tmp_path,
            "visible",
            metadata={"name": "visible", "exports": ["v"]},
        )
        result = mod.enumerate_stack_skills(tmp_path)
        names = [s["name"] for s in result["skills"]]
        assert names == ["visible"]

    def test_subdir_without_skill_md_silently_skipped(self, tmp_path: Path) -> None:
        # A subdir like `shared/` or `knowledge/` without SKILL.md is NOT a skill.
        (tmp_path / "knowledge").mkdir()
        (tmp_path / "knowledge" / "notes.md").write_text("# notes\n")
        _make_skill(
            tmp_path,
            "real-skill",
            metadata={"name": "real-skill", "exports": ["x"]},
        )
        result = mod.enumerate_stack_skills(tmp_path)
        assert [s["name"] for s in result["skills"]] == ["real-skill"]
        # No warning emitted for the non-skill subdir.
        assert all("knowledge" not in w for w in result["warnings"])

    def test_top_level_links_are_never_skf_output(self, tmp_path: Path) -> None:
        # SKF never links a skill folder: a live link to a marked skill is
        # listed as not SKF output, and a broken link holds nothing to list.
        root = tmp_path / "skills"
        _make_skill(root, "real", metadata={"name": "real", "exports": ["x"]})
        _make_skill(tmp_path / "elsewhere", "linked",
                    metadata={"name": "linked", "exports": ["y"]})
        _symlink(tmp_path / "elsewhere" / "linked", root / "linked")
        _symlink(tmp_path / "_does_not_exist", root / "broken-link")
        result = mod.enumerate_stack_skills(root)
        names = [s["name"] for s in result["skills"]]
        assert names == ["real"]
        assert result["not_skf_output"] == ["linked"]
        assert result["warnings"] == []

    def test_skills_emitted_in_sorted_order(self, tmp_path: Path) -> None:
        for n in ("zeta", "alpha", "mu"):
            _make_skill(
                tmp_path,
                n,
                metadata={"name": n, "exports": [n[0]]},
            )
        result = mod.enumerate_stack_skills(tmp_path)
        assert [s["name"] for s in result["skills"]] == ["alpha", "mu", "zeta"]

    def test_path_uses_forward_slash(self, tmp_path: Path) -> None:
        _make_skill(
            tmp_path,
            "p",
            metadata={"name": "p", "exports": []},
        )
        result = mod.enumerate_stack_skills(tmp_path)
        # `path` is relative to skills-root; for a single-level package
        # that's just the name. No backslashes regardless of platform.
        assert "\\" not in result["skills"][0]["path"]


# --------------------------------------------------------------------------
# Version-nested layout resolution
# --------------------------------------------------------------------------


class TestVersionSortKey:
    def test_numeric_ordering(self) -> None:
        assert mod._version_sort_key("1.10.0") > mod._version_sort_key("1.2.0")

    def test_major_dominates(self) -> None:
        assert mod._version_sort_key("2.0.0") > mod._version_sort_key("1.12.0")

    def test_release_ranks_above_prerelease(self) -> None:
        assert mod._version_sort_key("1.0.0") > mod._version_sort_key("1.0.0-rc1")

    def test_non_numeric_ranks_lowest(self) -> None:
        assert mod._version_sort_key("active") < mod._version_sort_key("0.0.1")


class TestVersionNestedLayout:
    """`{name}/{version}/{name}/SKILL.md` with an `active` symlink — the
    canonical layout from knowledge/version-paths.md that the flat-only walk
    used to skip entirely (empty inventory for every constituent)."""

    def test_active_symlink_resolves(self, tmp_path: Path) -> None:
        _make_nested_skill(
            tmp_path,
            "surreal",
            "3.0.5",
            metadata={"name": "surreal", "exports": ["query", "connect"]},
        )
        result = mod.enumerate_stack_skills(tmp_path)
        assert len(result["skills"]) == 1
        s = result["skills"][0]
        assert s["name"] == "surreal"
        assert s["path"] == "surreal/active/surreal"
        assert s["exports"] == ["query", "connect"]
        assert s["exports_source"] == "metadata"
        assert s["confidence"] == "T1"
        assert s["metadata_hash"] is not None
        assert result["warnings"] == []

    def test_highest_version_when_no_active(self, tmp_path: Path) -> None:
        _make_nested_skill(
            tmp_path, "lib", "1.2.0",
            metadata={"name": "lib", "exports": ["old"]}, active=False,
        )
        _make_nested_skill(
            tmp_path, "lib", "1.10.0",
            metadata={"name": "lib", "exports": ["new"]}, active=False,
        )
        result = mod.enumerate_stack_skills(tmp_path)
        assert len(result["skills"]) == 1
        s = result["skills"][0]
        assert s["exports"] == ["new"]
        assert s["path"] == "lib/1.10.0/lib"

    def test_prerelease_loses_to_release_fallback(self, tmp_path: Path) -> None:
        _make_nested_skill(
            tmp_path, "lib", "1.0.0-rc1",
            metadata={"name": "lib", "exports": ["pre"]}, active=False,
        )
        _make_nested_skill(
            tmp_path, "lib", "1.0.0",
            metadata={"name": "lib", "exports": ["rel"]}, active=False,
        )
        result = mod.enumerate_stack_skills(tmp_path)
        assert result["skills"][0]["exports"] == ["rel"]

    def test_active_symlink_wins_over_higher_version(self, tmp_path: Path) -> None:
        # The stable `active` pointer is authoritative even if a higher
        # version directory exists alongside it.
        _make_nested_skill(
            tmp_path, "lib", "1.0.0",
            metadata={"name": "lib", "exports": ["pinned"]}, active=True,
        )
        _make_nested_skill(
            tmp_path, "lib", "2.0.0",
            metadata={"name": "lib", "exports": ["newer"]}, active=False,
        )
        result = mod.enumerate_stack_skills(tmp_path)
        assert len(result["skills"]) == 1
        assert result["skills"][0]["exports"] == ["pinned"]
        assert result["skills"][0]["path"] == "lib/active/lib"

    def test_nested_composes_cycle_detected(self, tmp_path: Path) -> None:
        # Cycle detection keys on the top-level dir name, unaffected by nesting.
        _make_nested_skill(
            tmp_path, "alpha", "1.0.0",
            metadata={"name": "alpha", "exports": [], "composes": ["beta"]},
        )
        _make_nested_skill(
            tmp_path, "beta", "1.0.0",
            metadata={"name": "beta", "exports": [], "composes": ["alpha"]},
        )
        result = mod.enumerate_stack_skills(tmp_path)
        assert "alpha" in result["cycles"]
        assert any("composes cycle detected" in w for w in result["warnings"])

    def test_mixed_flat_and_nested(self, tmp_path: Path) -> None:
        _make_skill(
            tmp_path, "flatlib", metadata={"name": "flatlib", "exports": ["f"]},
        )
        _make_nested_skill(
            tmp_path, "nestlib", "0.1.0",
            metadata={"name": "nestlib", "exports": ["n"]},
        )
        result = mod.enumerate_stack_skills(tmp_path)
        by_name = {s["name"]: s for s in result["skills"]}
        assert by_name["flatlib"]["path"] == "flatlib"
        assert by_name["nestlib"]["path"] == "nestlib/active/nestlib"

    def test_version_dir_without_inner_skill_md_skipped(self, tmp_path: Path) -> None:
        # A version dir whose inner package lacks SKILL.md is not a package.
        inner = tmp_path / "broken" / "1.0.0" / "broken"
        inner.mkdir(parents=True)
        (inner / "metadata.json").write_text('{"name":"broken","exports":[]}')
        _make_skill(
            tmp_path, "real", metadata={"name": "real", "exports": ["x"]},
        )
        result = mod.enumerate_stack_skills(tmp_path)
        assert [s["name"] for s in result["skills"]] == ["real"]


# --------------------------------------------------------------------------
# CLI integration
# --------------------------------------------------------------------------


def _run_cli(*args: str, stdin: str | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SCRIPT_PATH), *args],
        capture_output=True,
        text=True,
        check=False,
        input=stdin,
    )


class TestCli:
    def test_enumerate_emits_valid_json(self, tmp_path: Path) -> None:
        _make_skill(
            tmp_path,
            "alpha",
            metadata={"name": "alpha", "exports": ["a", "b"]},
        )
        result = _run_cli("enumerate", str(tmp_path))
        assert result.returncode == 0, result.stderr
        payload = json.loads(result.stdout)
        assert "skills" in payload
        assert "cycles" in payload
        assert "warnings" in payload
        assert len(payload["skills"]) == 1
        assert payload["skills"][0]["name"] == "alpha"
        assert payload["skills"][0]["exports"] == ["a", "b"]
        assert payload["skills"][0]["confidence"] == "T1"

    def test_enumerate_empty_root_exits_0(self, tmp_path: Path) -> None:
        result = _run_cli("enumerate", str(tmp_path))
        assert result.returncode == 0
        payload = json.loads(result.stdout)
        assert payload == {"skills": [], "cycles": [], "warnings": [], "not_skf_output": []}

    def test_enumerate_bad_root_exits_1(self, tmp_path: Path) -> None:
        result = _run_cli("enumerate", str(tmp_path / "does-not-exist"))
        assert result.returncode == 1
        assert "skills root" in result.stderr

    def test_enumerate_missing_subcommand_exits_2(self) -> None:
        # argparse `required=True` on subparsers → returncode 2 on missing arg.
        result = _run_cli()
        assert result.returncode != 0

    def test_default_output_has_no_derived_keys(self, tmp_path: Path) -> None:
        # The additive flags must stay off by default: no --pairs/--reliability
        # means the top-level shape is exactly {skills, cycles, warnings,
        # not_skf_output}, the shape skf-create-stack-skill/compose-extract.md
        # documents.
        _make_skill(tmp_path, "alpha", metadata={"name": "alpha", "exports": ["a"]})
        result = _run_cli("enumerate", str(tmp_path))
        payload = json.loads(result.stdout)
        assert set(payload) == {"skills", "cycles", "warnings", "not_skf_output"}


# --------------------------------------------------------------------------
# --pairs — deterministic unique library pairs (refine-architecture §3)
# --------------------------------------------------------------------------


class TestComputePairs:
    def test_pure_fn_three_names_sorted(self) -> None:
        # Names supplied out of order → pairs come back in sorted-name order.
        skills = [{"name": "gamma"}, {"name": "alpha"}, {"name": "beta"}]
        assert mod.compute_pairs(skills) == [
            {"library_a": "alpha", "library_b": "beta"},
            {"library_a": "alpha", "library_b": "gamma"},
            {"library_a": "beta", "library_b": "gamma"},
        ]

    def test_pure_fn_single_name_empty(self) -> None:
        assert mod.compute_pairs([{"name": "solo"}]) == []

    def test_pure_fn_empty_inventory(self) -> None:
        assert mod.compute_pairs([]) == []

    def test_pure_fn_dedupes_repeated_name(self) -> None:
        # A pathological duplicate name must not yield a duplicate pair.
        skills = [{"name": "a"}, {"name": "a"}, {"name": "b"}]
        assert mod.compute_pairs(skills) == [{"library_a": "a", "library_b": "b"}]

    def test_pure_fn_count_is_n_choose_2(self) -> None:
        skills = [{"name": n} for n in ("e", "a", "d", "b", "c")]
        pairs = mod.compute_pairs(skills)
        n = 5
        assert len(pairs) == n * (n - 1) // 2 == 10

    def test_cli_pairs_three_skills_exact(self, tmp_path: Path) -> None:
        # Create in non-sorted order to prove ordering is independent of scan.
        for name in ("skill-c", "skill-a", "skill-b"):
            _make_skill(tmp_path, name, metadata={"name": name, "exports": ["x"]})
        result = _run_cli("enumerate", str(tmp_path), "--pairs")
        assert result.returncode == 0, result.stderr
        payload = json.loads(result.stdout)
        assert payload["pairs"] == [
            {"library_a": "skill-a", "library_b": "skill-b"},
            {"library_a": "skill-a", "library_b": "skill-c"},
            {"library_a": "skill-b", "library_b": "skill-c"},
        ]
        assert payload["pair_count"] == 3

    def test_cli_pairs_single_skill_empty(self, tmp_path: Path) -> None:
        _make_skill(tmp_path, "only", metadata={"name": "only", "exports": []})
        payload = json.loads(_run_cli("enumerate", str(tmp_path), "--pairs").stdout)
        assert payload["pairs"] == []
        assert payload["pair_count"] == 0

    def test_cli_pairs_count_matches_formula_n5(self, tmp_path: Path) -> None:
        for name in ("a", "b", "c", "d", "e"):
            _make_skill(tmp_path, name, metadata={"name": name, "exports": ["x"]})
        payload = json.loads(_run_cli("enumerate", str(tmp_path), "--pairs").stdout)
        n = 5
        assert payload["pair_count"] == n * (n - 1) // 2 == 10
        assert len(payload["pairs"]) == 10

    def test_cli_pairs_byte_identical_across_runs(self, tmp_path: Path) -> None:
        for name in ("zeta", "alpha", "mu", "beta"):
            _make_skill(tmp_path, name, metadata={"name": name, "exports": ["x"]})
        first = _run_cli("enumerate", str(tmp_path), "--pairs").stdout
        second = _run_cli("enumerate", str(tmp_path), "--pairs").stdout
        assert first == second
        # No duplicate pairs.
        pairs = json.loads(first)["pairs"]
        seen = {(p["library_a"], p["library_b"]) for p in pairs}
        assert len(seen) == len(pairs)


# --------------------------------------------------------------------------
# --reliability — inventory reliability verdict (verify-stack §2 guard)
# --------------------------------------------------------------------------


class TestComputeReliability:
    def test_all_clean_is_reliable(self) -> None:
        v = mod.compute_reliability(3, 0)
        assert v["inventory_reliable"] is True
        assert v["unreliable_ratio"] == 0.0
        assert v["skill_count"] == 3
        assert v["warning_count"] == 0

    def test_boundary_ratio_020_is_reliable(self) -> None:
        # 4 skills + 1 warning => 1/5 = 0.20 exactly. Gate is `<= 0.20`, so
        # the boundary is reliable (matches the prose `> 0.20` halt).
        v = mod.compute_reliability(4, 1)
        assert v["unreliable_ratio"] == 0.20
        assert v["inventory_reliable"] is True

    def test_just_over_boundary_is_unreliable(self) -> None:
        # 3 skills + 2 warnings => 2/5 = 0.40 > 0.20 => unreliable.
        v = mod.compute_reliability(3, 2)
        assert v["unreliable_ratio"] == 0.40
        assert v["inventory_reliable"] is False

    def test_empty_inventory_no_zero_division(self) -> None:
        v = mod.compute_reliability(0, 0)
        assert v["unreliable_ratio"] == 0.0
        assert v["inventory_reliable"] is True

    def test_boundary_flips_exactly_at_threshold(self) -> None:
        # Just below and just above the 0.20 boundary flip the boolean.
        # 1 warning / 5 total (0.20) reliable; 3 warnings / 12 total (0.25)
        # not; 2 warnings / 10 total (0.20) reliable.
        assert mod.compute_reliability(4, 1)["inventory_reliable"] is True
        assert mod.compute_reliability(8, 2)["inventory_reliable"] is True
        assert mod.compute_reliability(9, 3)["inventory_reliable"] is False

    def test_cli_reliability_keys_present(self, tmp_path: Path) -> None:
        _make_skill(tmp_path, "alpha", metadata={"name": "alpha", "exports": ["a"]})
        payload = json.loads(
            _run_cli("enumerate", str(tmp_path), "--reliability").stdout
        )
        assert payload["inventory_reliable"] is True
        assert payload["skill_count"] == 1
        assert payload["warning_count"] == 0
        assert payload["unreliable_ratio"] == 0.0

    def test_cli_reliability_counts_the_skills_that_are_not_stacks(self, tmp_path: Path) -> None:
        """Review of #1326: a stack skill is composed from other skills, so Verify Stack's two-skill minimum and
        skillsAnalyzed count analyzable_count, while skill_count, the failure budget's, still counts it."""
        _make_skill(tmp_path, "zod", metadata={"name": "zod", "skill_type": "single", "exports": ["z"]})
        _make_skill(tmp_path, "app-stack", metadata={
            "name": "app-stack", "skill_type": "stack", "generated_by": "create-stack-skill", "exports": ["s"]})
        _make_skill(tmp_path, "early", metadata={"name": "early", "exports": ["e"]})
        payload = json.loads(_run_cli("enumerate", str(tmp_path), "--reliability").stdout)
        assert payload["skill_count"] == 3 and payload["analyzable_count"] == 2
        no_flag = json.loads(_run_cli("enumerate", str(tmp_path)).stdout)
        assert "analyzable_count" not in no_flag

    def test_cli_reliability_unreliable_when_many_warnings(self, tmp_path: Path) -> None:
        # 1 skill with exports + 2 SKF skills that resolve to zero exports
        # emit "no exports found" warnings => 2 warnings / 5 total = 0.40 >
        # 0.20. A module's own skill beside them counts on neither side.
        _make_skill(tmp_path, "good", metadata={"name": "good", "exports": ["x"]})
        _make_skill(tmp_path, "bare1", skill_md="# bare1\n", metadata={"name": "bare1"})
        _make_skill(tmp_path, "bare2", skill_md="# bare2\n", metadata={"name": "bare2"})
        _make_skill(tmp_path, "module", skill_md="# module\n", metadata=None)
        payload = json.loads(
            _run_cli("enumerate", str(tmp_path), "--reliability").stdout
        )
        assert payload["skill_count"] == 3
        assert payload["warning_count"] == 2
        assert payload["inventory_reliable"] is False
        assert payload["not_skf_output"] == ["module"]


# --------------------------------------------------------------------------
# Ownership — a stack roster reads only the skills SKF generated
# --------------------------------------------------------------------------


class TestOwnership:
    """Only a package whose metadata.json carries an SKF marker is a skill.

    The marker functions are pinned copies of skf-skill-inventory.py's
    (test-skf-skill-inventory.py checks the copies and the parity)."""

    def test_module_skills_are_listed_not_counted(self, tmp_path: Path) -> None:
        # A module's own skills in a shared skills folder: SKILL.md only.
        for name in ("lib-a", "lib-b", "lib-c"):
            _make_nested_skill(tmp_path, name, "1.0.0",
                               metadata={"name": name, "exports": [name]})
        _make_skill(tmp_path, "skf-init-forge", skill_md="# setup\n")
        _make_skill(tmp_path, "skf-drop-skill", skill_md="# drop\n")
        result = _run_cli("enumerate", str(tmp_path), "--pairs", "--reliability")
        assert result.returncode == 0, result.stderr
        payload = json.loads(result.stdout)
        assert [s["name"] for s in payload["skills"]] == ["lib-a", "lib-b", "lib-c"]
        assert payload["not_skf_output"] == ["skf-drop-skill", "skf-init-forge"]
        assert payload["warnings"] == []
        assert payload["inventory_reliable"] is True
        assert (payload["skill_count"], payload["warning_count"]) == (3, 0)
        assert payload["pair_count"] == 3

    def test_unmarked_metadata_is_not_skf_output(self, tmp_path: Path) -> None:
        # A module skill an earlier SKF moved into the versioned layout, and a
        # flat skill whose metadata.json carries exports but no marker.
        _make_nested_skill(tmp_path, "vmod", "1.0.0", metadata=None)
        _make_skill(tmp_path, "metamod", metadata={"name": "metamod", "exports": ["q"]},
                    marked=False)
        result = mod.enumerate_stack_skills(tmp_path)
        assert result["skills"] == []
        assert result["not_skf_output"] == ["metamod", "vmod"]
        assert result["warnings"] == []

    def test_mixed_group_reads_the_marked_version(self, tmp_path: Path) -> None:
        # A module's root SKILL.md beside a marked version: read the version.
        _make_skill(tmp_path, "mix", skill_md="# module\n")
        _make_nested_skill(tmp_path, "mix", "2.0.0", metadata={"name": "mix", "exports": ["m"]})
        result = mod.enumerate_stack_skills(tmp_path)
        assert [(s["name"], s["path"]) for s in result["skills"]] == [("mix", "mix/active/mix")]
        assert result["skills"][0]["exports"] == ["m"]
        assert result["not_skf_output"] == []

    def test_unmarked_active_falls_back_to_the_highest_marked_version(self, tmp_path: Path) -> None:
        _make_nested_skill(tmp_path, "half", "1.0.0", metadata={"name": "half"}, marked=False)
        _make_nested_skill(tmp_path, "half", "0.9.0", metadata={"name": "half", "exports": ["h"]},
                           active=False)
        _make_nested_skill(tmp_path, "half", "0.5.0", metadata={"name": "half", "exports": ["old"]},
                           active=False)
        result = mod.enumerate_stack_skills(tmp_path)
        assert [s["path"] for s in result["skills"]] == ["half/0.9.0/half"]
        assert result["skills"][0]["exports"] == ["h"]
        assert result["warnings"] == []

    def test_active_outside_the_group_is_ignored(self, tmp_path: Path) -> None:
        # The folder outside shares its name with the marked version inside,
        # so only the check that `active` stays in the group keeps the
        # roster from reading the package behind the link.
        root = tmp_path / "skills"
        _make_nested_skill(root, "out", "1.0.0", metadata={"name": "out", "exports": ["o"]},
                           active=False)
        _make_skill(tmp_path / "elsewhere" / "1.0.0", "out",
                    metadata={"name": "out", "exports": ["foreign"]})
        _symlink(tmp_path / "elsewhere" / "1.0.0", root / "out" / "active")
        result = mod.enumerate_stack_skills(root)
        assert [s["path"] for s in result["skills"]] == ["out/1.0.0/out"]
        assert result["skills"][0]["exports"] == ["o"]

    def test_active_naming_a_staging_version_is_ignored(self, tmp_path: Path) -> None:
        _make_nested_skill(tmp_path, "st", "1.0.0", metadata={"name": "st", "exports": ["done"]},
                           active=False)
        _make_nested_skill(tmp_path, "st", "2.0.0.skf-tmp",
                           metadata={"name": "st", "exports": ["partial"]})
        result = mod.enumerate_stack_skills(tmp_path)
        assert [s["path"] for s in result["skills"]] == ["st/1.0.0/st"]
        assert result["skills"][0]["exports"] == ["done"]

    def test_real_active_folder_is_read(self, tmp_path: Path) -> None:
        # A real `active/` folder (no link support) holding a marked package.
        _make_skill(tmp_path / "ra" / "active", "ra", metadata={"name": "ra", "exports": ["a"]})
        result = mod.enumerate_stack_skills(tmp_path)
        assert [s["path"] for s in result["skills"]] == ["ra/active/ra"]
        assert result["not_skf_output"] == [] and result["warnings"] == []

    def test_linked_package_is_not_skf_output_whatever_its_metadata(self, tmp_path: Path) -> None:
        # SKF never links the package inside a version folder, so a corrupt
        # metadata.json behind such a link is not a warning: the folder is
        # listed as not SKF output, as the inventory lists it.
        root = tmp_path / "skills"
        ext = tmp_path / "ext"
        _write(ext / "lnk" / "SKILL.md", "# l\n")
        _write(ext / "lnk" / "metadata.json", '{"generated_by":"create-skill", broken')
        _symlink(ext / "lnk", root / "lnk" / "1.0.0" / "lnk")
        _write(ext / "act" / "SKILL.md", "# a\n")
        _write(ext / "act" / "metadata.json", "{broken")
        _symlink(ext / "act", root / "act" / "1.0.0" / "act")
        _symlink(Path("1.0.0"), root / "act" / "active")
        result = mod.enumerate_stack_skills(root)
        assert result["skills"] == []
        assert result["not_skf_output"] == ["act", "lnk"]
        assert result["warnings"] == []

    def test_linked_version_folder_is_passed_over_without_a_warning(self, tmp_path: Path) -> None:
        # SKF never links a version folder, so a corrupt metadata.json behind
        # one is never read: the marked real version beside it is read, and a
        # group holding only the linked version is not SKF output.
        root = tmp_path / "skills"
        ext = tmp_path / "ext"
        for group in ("lv", "only"):
            _write(ext / group / group / "SKILL.md", "# linked\n")
            _write(ext / group / group / "metadata.json", '{"generated_by":"create-skill", broken')
            _symlink(ext / group, root / group / "2.0.0")
        _make_nested_skill(root, "lv", "1.0.0", metadata={"name": "lv", "exports": ["lv"]},
                           active=False)
        result = mod.enumerate_stack_skills(root)
        assert [s["path"] for s in result["skills"]] == ["lv/1.0.0/lv"]
        assert result["not_skf_output"] == ["only"]
        assert result["warnings"] == []

    def test_marked_flat_root_yields_to_a_marked_version(self, tmp_path: Path) -> None:
        # Candidates: the version `active` names, then the versions from
        # highest to lowest, and only then a flat root.
        _make_skill(tmp_path, "fv", metadata={"name": "fv", "exports": ["flat"]})
        _make_nested_skill(tmp_path, "fv", "1.0.0", metadata={"name": "fv", "exports": ["ver"]},
                           active=False)
        result = mod.enumerate_stack_skills(tmp_path)
        assert [(s["path"], s["exports"]) for s in result["skills"]] == [("fv/1.0.0/fv", ["ver"])]

    def test_corrupt_metadata_is_one_counted_warning(self, tmp_path: Path) -> None:
        pkg = _make_nested_skill(tmp_path, "corrupt", "1.0.0", metadata=None)
        _write(pkg / "metadata.json", '{"generated_by":"create-skill", broken')
        result = mod.enumerate_stack_skills(tmp_path)
        assert result["skills"] == [] and result["not_skf_output"] == []
        assert len(result["warnings"]) == 1
        assert result["warnings"][0].startswith("corrupt: SKF cannot tell whether it generated")

    def test_bom_metadata_is_one_counted_warning(self, tmp_path: Path) -> None:
        pkg = _make_skill(tmp_path, "bom")
        marked = json.dumps({"generated_by": "create-skill", "exports": ["b"]}).encode("utf-8")
        _write_bytes(pkg / "metadata.json", b"\xef\xbb\xbf" + marked)
        result = mod.enumerate_stack_skills(tmp_path)
        assert result["skills"] == [] and result["not_skf_output"] == []
        assert len(result["warnings"]) == 1
        assert result["warnings"][0].startswith("bom: SKF cannot tell whether it generated")
        assert "bom/metadata.json" in result["warnings"][0]

    def test_non_object_metadata_is_one_counted_warning(self, tmp_path: Path) -> None:
        pkg = _make_nested_skill(tmp_path, "arr", "1.0.0", metadata=None)
        _write(pkg / "metadata.json", '["generated_by", "create-skill"]')
        result = mod.enumerate_stack_skills(tmp_path)
        assert result["skills"] == [] and result["not_skf_output"] == []
        assert result["warnings"] == [
            "arr: SKF cannot tell whether it generated this skill: "
            "arr/1.0.0/arr/metadata.json root is not an object"]

    def test_unreadable_active_version_warns_and_reads_the_older_one(self, tmp_path: Path) -> None:
        # 2.0.0 is both `active` and the highest version: it is named once.
        pkg = _make_nested_skill(tmp_path, "act", "2.0.0", metadata=None)
        _write(pkg / "metadata.json", "{bad")
        _make_nested_skill(tmp_path, "act", "1.0.0", metadata={"name": "act", "exports": ["a"]},
                           active=False)
        result = mod.enumerate_stack_skills(tmp_path)
        assert [s["path"] for s in result["skills"]] == ["act/1.0.0/act"]
        assert len(result["warnings"]) == 1
        warning = result["warnings"][0]
        assert warning.startswith("act: act/2.0.0/act/metadata.json is not valid JSON")
        assert warning.count("act/2.0.0/act/metadata.json") == 1
        assert "read the SKF package at act/1.0.0/act" in warning

    def test_too_deeply_nested_metadata_is_one_warning_not_a_crash(self, tmp_path: Path) -> None:
        _make_skill(tmp_path, "good", metadata={"name": "good", "exports": ["g"]})
        _write(tmp_path / "deep" / "SKILL.md", "# deep\n")
        _write(tmp_path / "deep" / "metadata.json", "[" * 200000)
        result = _run_cli("enumerate", str(tmp_path))
        assert result.returncode == 0, result.stderr
        payload = json.loads(result.stdout)
        assert [s["name"] for s in payload["skills"]] == ["good"]
        assert payload["not_skf_output"] == []
        assert len(payload["warnings"]) == 1
        assert payload["warnings"][0].startswith("deep: failed to resolve package dir")

    @pytest.mark.skipif(os.name == "nt" or (hasattr(os, "geteuid") and os.geteuid() == 0),
                        reason="needs POSIX permissions that deny this user")
    def test_link_to_an_unreadable_folder_is_skipped_not_a_crash(self, tmp_path: Path) -> None:
        root = tmp_path / "skills"
        _make_skill(root, "good", metadata={"name": "good", "exports": ["g"]})
        locked = tmp_path / "locked"
        _write(locked / "mod" / "SKILL.md", "# mod\n")
        _symlink(locked / "mod", root / "mod")
        locked.chmod(0)
        try:
            result = _run_cli("enumerate", str(root))
        finally:
            locked.chmod(0o755)
        assert result.returncode == 0, result.stderr
        payload = json.loads(result.stdout)
        assert [s["name"] for s in payload["skills"]] == ["good"]
        assert payload["not_skf_output"] == [] and payload["warnings"] == []

    @pytest.mark.skipif(os.name == "nt" or (hasattr(os, "geteuid") and os.geteuid() == 0),
                        reason="needs POSIX permissions that deny this user")
    @pytest.mark.parametrize("locked_rel, prefix", [
        ("zzz", None),
        ("2.0.0", "x: x/2.0.0 cannot be read ("),
        ("2.0.0/x", "x: x/2.0.0/x/metadata.json failed to read ("),
    ])
    def test_unreadable_folder_in_a_group_keeps_its_marked_version(
            self, tmp_path: Path, locked_rel: str, prefix: str | None) -> None:
        # One folder SKF cannot search never drops the marked version beside
        # it; when it sorts above that version it is named in one warning.
        _make_nested_skill(tmp_path, "x", "1.0.0", metadata={"name": "x", "exports": ["x"]},
                           active=False)
        _make_nested_skill(tmp_path, "y", "1.0.0", metadata={"name": "y", "exports": ["y"]},
                           active=False)
        (tmp_path / "x" / locked_rel.split("/")[0] / "x").mkdir(parents=True)
        locked = tmp_path / "x" / locked_rel
        locked.chmod(0)
        try:
            result = mod.enumerate_stack_skills(tmp_path)
        finally:
            locked.chmod(0o755)
        assert [(s["name"], s["path"]) for s in result["skills"]] == [
            ("x", "x/1.0.0/x"), ("y", "y/1.0.0/y")]
        assert result["not_skf_output"] == []
        if prefix is None:
            assert result["warnings"] == []
        else:
            assert len(result["warnings"]) == 1
            warning = result["warnings"][0]
            assert warning.startswith(prefix), warning
            assert warning.endswith("; read the SKF package at x/1.0.0/x instead")

    @pytest.mark.skipif(os.name == "nt" or (hasattr(os, "geteuid") and os.geteuid() == 0),
                        reason="needs POSIX permissions that deny this user")
    def test_group_that_cannot_be_listed_is_one_warning(self, tmp_path: Path) -> None:
        _make_nested_skill(tmp_path, "x", "1.0.0", metadata={"name": "x", "exports": ["x"]},
                           active=False)
        group = tmp_path / "x"
        group.chmod(0o311)  # searchable, not listable
        try:
            result = mod.enumerate_stack_skills(tmp_path)
        finally:
            group.chmod(0o755)
        assert result["skills"] == [] and result["not_skf_output"] == []
        assert len(result["warnings"]) == 1
        assert result["warnings"][0].startswith(
            "x: SKF cannot tell whether it generated this skill: x cannot be listed (")

    def test_marked_package_without_skill_md_warns(self, tmp_path: Path) -> None:
        _make_nested_skill(tmp_path, "nosk", "1.0.0", skill_md=None,
                           metadata={"name": "nosk", "exports": []})
        result = mod.enumerate_stack_skills(tmp_path)
        assert result["skills"] == [] and result["not_skf_output"] == []
        assert result["warnings"] == ["nosk: the SKF package at nosk/active/nosk has no SKILL.md"]

    def test_staging_and_batch_names_are_skipped(self, tmp_path: Path) -> None:
        _make_skill(tmp_path, "foo.skf-tmp", metadata={"name": "foo", "exports": ["f"]})
        _make_skill(tmp_path, "_batch", skill_md="# batch\n")
        _write(tmp_path / "_batch" / "quick-skill-batch-latest.json", "{}")
        _make_nested_skill(tmp_path, "stage", "1.0.0", metadata={"name": "stage", "exports": ["s"]},
                           active=False)
        _make_nested_skill(tmp_path, "stage", "2.0.0.skf-tmp",
                           metadata={"name": "stage", "exports": ["partial"]}, active=False)
        result = mod.enumerate_stack_skills(tmp_path)
        assert [(s["name"], s["path"]) for s in result["skills"]] == [("stage", "stage/1.0.0/stage")]
        assert result["not_skf_output"] == []
        assert result["warnings"] == []

    def test_package_must_be_named_after_its_folder(self, tmp_path: Path) -> None:
        _make_skill(tmp_path / "pack" / "1.0.0", "other",
                    metadata={"name": "other", "exports": ["x"]})
        result = mod.enumerate_stack_skills(tmp_path)
        assert result["skills"] == [] and result["not_skf_output"] == []
        assert result["warnings"] == []

    def test_enumerated_skills_always_have_a_metadata_hash(self, tmp_path: Path) -> None:
        _make_skill(tmp_path, "flat", metadata={"name": "flat", "exports": ["f"]})
        _make_nested_skill(tmp_path, "refs", "1.0.0", metadata={"name": "refs"},
                           references={"api.md": "## API\n- r\n"})
        _make_skill(tmp_path, "prose", skill_md="# p\n## Exports\n- p\n", metadata={"name": "prose"})
        _make_skill(tmp_path, "module", skill_md="# m\n## Exports\n- m\n")
        result = mod.enumerate_stack_skills(tmp_path)
        by_name = {s["name"]: s for s in result["skills"]}
        assert sorted(by_name) == ["flat", "prose", "refs"]
        assert [by_name[n]["exports_source"] for n in ("flat", "refs", "prose")] == [
            "metadata", "references", "skill-md"]
        for entry in result["skills"]:
            assert entry["metadata_hash"] and entry["metadata_hash"].startswith("sha256:"), entry


# --------------------------------------------------------------------------
# evidence_tier: the dominant bin of metadata.json confidence_distribution
# --------------------------------------------------------------------------


class TestDominantTier:
    @pytest.mark.parametrize("distribution, tier", [
        ({"t1": 5}, "T1"),
        ({"t1": 1, "t1_low": 4}, "T1-low"),
        ({"t1": 1, "t2": 4, "t3": 2}, "T2"),
        ({"t3": 7}, "T3"),
        ({"t1": 9, "t1_low": 2, "t2": 3, "t3": 1}, "T1"),
        ({"t1": 2.5, "t2": 2}, "T1"),
    ])
    def test_the_largest_bin_wins(self, distribution: dict, tier: str) -> None:
        assert mod.dominant_tier(distribution) == tier

    @pytest.mark.parametrize("distribution, tier", [
        ({"t1": 3, "t1_low": 3}, "T1-low"),
        ({"t1_low": 3, "t2": 3}, "T2"),
        ({"t2": 3, "t3": 3}, "T3"),
        ({"t1": 3, "t3": 3}, "T3"),
        ({"t1": 2, "t1_low": 2, "t2": 2, "t3": 2}, "T3"),
        ({"t1": 4, "t1_low": 4, "t2": 1}, "T1-low"),
    ])
    def test_a_tie_goes_to_the_weaker_tier(self, distribution: dict, tier: str) -> None:
        assert mod.dominant_tier(distribution) == tier

    @pytest.mark.parametrize("distribution", [
        None, {}, [], "T1", {"t1": 0, "t1_low": 0, "t2": 0, "t3": 0},
    ])
    def test_no_recorded_evidence_reads_t1_low(self, distribution) -> None:
        assert mod.dominant_tier(distribution) == "T1-low"

    @pytest.mark.parametrize("value", [
        True, "9", -9, None, [9], {"n": 9}, float("nan"), float("inf"),
    ])
    def test_a_bin_without_a_positive_number_does_not_count(self, value) -> None:
        assert mod.dominant_tier({"t1": value, "t3": 1}) == "T3"

    def test_only_the_canonical_bin_names_count(self) -> None:
        assert mod.dominant_tier({"T1": 9, "t1-low": 9, "t3": 1}) == "T3"


class TestEvidenceTier:
    def test_docs_only_skill_reads_t3_while_its_confidence_reads_t1(self, tmp_path: Path) -> None:
        # SKF's generators always write an exports array, so the exports
        # source of a docs-only skill is metadata (T1) while all of its
        # recorded evidence is T3.
        _make_skill(tmp_path, "docs", metadata={
            "name": "docs", "exports": [],
            "confidence_distribution": {"t1": 0, "t1_low": 0, "t2": 0, "t3": 12}})
        [entry] = mod.enumerate_stack_skills(tmp_path)["skills"]
        assert (entry["confidence"], entry["evidence_tier"]) == ("T1", "T3")

    def test_largest_bin_t1_low_is_not_read_as_t1(self, tmp_path: Path) -> None:
        _make_nested_skill(tmp_path, "src-read", "1.0.0", active=False, metadata={
            "name": "src-read", "exports": ["a", "b", "c"],
            "confidence_distribution": {"t1": 1, "t1_low": 2, "t2": 0, "t3": 0}})
        [entry] = mod.enumerate_stack_skills(tmp_path)["skills"]
        assert (entry["confidence"], entry["evidence_tier"]) == ("T1", "T1-low")

    def test_evidence_tier_does_not_follow_the_exports_source(self, tmp_path: Path) -> None:
        _make_skill(tmp_path, "refs", metadata={
            "name": "refs", "confidence_distribution": {"t1": 8, "t2": 1}},
            references={"api.md": "## API\n- r\n"})
        [entry] = mod.enumerate_stack_skills(tmp_path)["skills"]
        assert (entry["confidence"], entry["evidence_tier"]) == ("T2", "T1")

    def test_no_distribution_reads_t1_low(self, tmp_path: Path) -> None:
        _make_skill(tmp_path, "bare", metadata={"name": "bare", "exports": ["b"]})
        [entry] = mod.enumerate_stack_skills(tmp_path)["skills"]
        assert entry["evidence_tier"] == "T1-low"


# --------------------------------------------------------------------------
# metadata.json fields on each skills[] entry
# --------------------------------------------------------------------------


ENTRY_KEYS = [
    "name", "path", "exports", "exports_source", "confidence", "evidence_tier",
    "metadata_hash", "skill_type", "language", "confidence_tier", "exports_documented",
    "metadata_schema_version", "source_repo", "source_repo_basename", "source_root",
    "source_root_basename", "metadata_name", "version", "source_authority",
]

METADATA_FIELD_KEYS = ENTRY_KEYS[ENTRY_KEYS.index("skill_type"):]


class TestMetadataFields:
    def test_an_entry_carries_every_field(self, tmp_path: Path) -> None:
        _make_nested_skill(tmp_path, "cognee", "0.6.0", active=False, metadata={
            "name": "cognee", "version": "0.6.0", "skill_type": "single",
            "source_repo": "https://github.com/topoteretes/Cognee.git",
            "source_root": "/work/repos/github.com/topoteretes/cognee/",
            "confidence_tier": "Forge+", "spec_version": "1.3", "language": "python",
            "exports": ["add", "cognify", "search"],
            "confidence_distribution": {"t1": 3, "t1_low": 0, "t2": 0, "t3": 0},
            "stats": {"exports_documented": 3, "exports_total": 9}})
        [entry] = mod.enumerate_stack_skills(tmp_path)["skills"]
        assert list(entry) == ENTRY_KEYS
        assert {key: entry[key] for key in METADATA_FIELD_KEYS} == {
            "skill_type": "single",
            "language": "python",
            "confidence_tier": "Forge+",
            "exports_documented": 3,
            "metadata_schema_version": "1.3",
            "source_repo": "https://github.com/topoteretes/Cognee.git",
            "source_repo_basename": "cognee",
            "source_root": "/work/repos/github.com/topoteretes/cognee/",
            "source_root_basename": "cognee",
            "metadata_name": "cognee",
            "version": "0.6.0",
            "source_authority": None,
        }
        assert (entry["confidence"], entry["evidence_tier"]) == ("T1", "T1")

    def test_fields_are_null_when_metadata_lacks_them(self, tmp_path: Path) -> None:
        _make_skill(tmp_path, "bare", metadata={"name": "bare", "exports": ["b"]})
        [entry] = mod.enumerate_stack_skills(tmp_path)["skills"]
        assert list(entry) == ENTRY_KEYS
        assert entry["metadata_name"] == "bare"
        assert all(entry[key] is None for key in METADATA_FIELD_KEYS if key != "metadata_name"), entry

    def test_resolve_skill_without_metadata_has_every_field(self, tmp_path: Path) -> None:
        skill_dir = _make_skill(tmp_path, "nometa", skill_md="# n\n## Exports\n- n\n", metadata=None)
        entry, _, _ = mod.resolve_skill(skill_dir, "nometa")
        assert list(entry) == ENTRY_KEYS
        assert entry["evidence_tier"] == "T1-low"
        assert all(entry[key] is None for key in METADATA_FIELD_KEYS), entry

    def test_quick_skill_metadata(self, tmp_path: Path) -> None:
        # The shape skf-render-quick-metadata.py writes: an empty source_root.
        _make_skill(tmp_path, "quick", metadata={
            "name": "quick", "skill_type": "single", "generated_by": "quick-skill",
            "source_repo": "https://github.com/x/Quick", "source_root": "",
            "language": "typescript", "confidence_tier": "Quick", "spec_version": "1.3",
            "exports": ["q"], "confidence_distribution": {"t1": 0, "t1_low": 1, "t2": 0, "t3": 0},
            "stats": {"exports_documented": 1}})
        [entry] = mod.enumerate_stack_skills(tmp_path)["skills"]
        assert (entry["source_repo_basename"], entry["source_root"], entry["source_root_basename"]) == (
            "quick", None, None)
        assert (entry["confidence_tier"], entry["evidence_tier"]) == ("Quick", "T1-low")

    @pytest.mark.parametrize("skill_type, tier, expected", [
        ("single", "Forge+", "Forge+"),
        ("single", "T1", None),
        ("single", "forge", None),
        ("single", 3, None),
        ("individual", "Deep", "Deep"),
        (None, "Quick", "Quick"),
        (None, "T2", None),
        ("stack", "T1-low", "T1-low"),
        ("stack", "T3", "T3"),
        ("stack", "Deep", None),  # a stack written before its tier was a T-code
        ("pipeline", "Forge", "Forge"),
        ("pipeline", "T2", "T2"),
        (7, "Deep", "Deep"),  # a skill_type that is not a string counts as none
    ])
    def test_confidence_tier_follows_its_skill_type_scale(self, skill_type, tier, expected) -> None:
        metadata = {"confidence_tier": tier}
        if skill_type is not None:
            metadata["skill_type"] = skill_type
        fields = mod.metadata_fields(metadata)
        assert fields["confidence_tier"] == expected
        assert fields["skill_type"] == (skill_type if isinstance(skill_type, str) else None)

    @pytest.mark.parametrize("language, expected", [
        ("python", "python"),
        ("  TypeScript ", "TypeScript"),
        (["python", " rust ", "", 3], ["python", "rust"]),
        ([], None),
        ([""], None),
        ("", None),
        ("   ", None),
        (7, None),
        ({"primary": "go"}, None),
    ])
    def test_language(self, language, expected) -> None:
        assert mod.metadata_fields({"language": language})["language"] == expected

    @pytest.mark.parametrize("stats, expected", [
        ({"exports_documented": 12}, 12),
        ({"exports_documented": 0}, 0),
        ({"exports_documented": 12.0}, 12),
        ({"exports_documented": 12.5}, None),
        ({"exports_documented": -1}, None),
        ({"exports_documented": True}, None),
        ({"exports_documented": "12"}, None),
        ({}, None),
        ("12", None),
        (None, None),
    ])
    def test_exports_documented(self, stats, expected) -> None:
        assert mod.metadata_fields({"stats": stats})["exports_documented"] == expected

    @pytest.mark.parametrize("spec_version, expected", [
        ("1.3", "1.3"),
        (" 1.3 ", "1.3"),
        ("", None),
        (1.3, None),
    ])
    def test_metadata_schema_version_is_spec_version(self, spec_version, expected) -> None:
        assert mod.metadata_fields({"spec_version": spec_version})["metadata_schema_version"] == expected

    @pytest.mark.parametrize("source_repo, basename", [
        ("https://github.com/Org/Repo", "repo"),
        ("https://github.com/Org/Repo.git", "repo"),
        ("https://github.com/Org/Repo.GIT/", "repo"),
        ("github.com/foo/bar", "bar"),
        ("vercel/next.js", "next.js"),
        ("git@github.com:org/repo.git", "repo"),
        ("/work/src/My-Lib/", "my-lib"),
        ("C:\\work\\MyLib", "mylib"),
        (" https://github.com/org/spaced ", "spaced"),
        ("react", None),  # no separator: no URL, owner/repo pair or path
        ("https://github.com/org/.git", None),
        ("https://github.com/org/..", None),
        ("///", None),
        ("", None),
        ("   ", None),
        (42, None),
    ])
    def test_source_repo_basename(self, source_repo, basename) -> None:
        assert mod.metadata_fields({"source_repo": source_repo})["source_repo_basename"] == basename

    @pytest.mark.parametrize("source_root, basename", [
        ("packages/Core", "core"),
        ("packages/core/", "core"),
        ("src\\Win\\Pkg", "pkg"),
        ("/work/repos/Repo", "repo"),
        ("mylib", "mylib"),
        ("app.git", "app.git"),  # only source_repo drops .git
        ("/", None),
        ("", None),
    ])
    def test_source_root_basename(self, source_root, basename) -> None:
        assert mod.metadata_fields({"source_root": source_root})["source_root_basename"] == basename

    def test_name_version_and_authority_are_read_once(self) -> None:
        """#1154 determinism-4: step 2 never reopens metadata.json for these three."""
        fields = mod.metadata_fields({"name": "React", "version": " 18.2.0 ", "source_authority": "Official"})
        assert (fields["metadata_name"], fields["version"], fields["source_authority"]) == (
            "React", "18.2.0", "official")

    @pytest.mark.parametrize("authority, expected", [
        ("official", "official"),
        (" Community ", "community"),
        ("INTERNAL", "internal"),
        ("vendor", None),
        ("", None),
        (None, None),
        (1, None),
        (["official"], None),
    ])
    def test_source_authority(self, authority, expected) -> None:
        assert mod.metadata_fields({"source_authority": authority})["source_authority"] == expected

    @pytest.mark.parametrize("value, expected", [
        ("18.2.0", "18.2.0"),
        ("  ", None),
        (18, None),
        (None, None),
    ])
    def test_version_and_metadata_name(self, value, expected) -> None:
        fields = mod.metadata_fields({"name": value, "version": value})
        assert (fields["metadata_name"], fields["version"]) == (expected, expected)

    def test_source_fields_are_trimmed(self) -> None:
        fields = mod.metadata_fields({"source_repo": " https://github.com/a/b ", "source_root": " src/b "})
        assert (fields["source_repo"], fields["source_root"]) == (
            "https://github.com/a/b", (Path.cwd() / "src" / "b").as_posix())

    def test_the_project_root_as_the_source_gives_the_project_folder_s_name(self, tmp_path, monkeypatch) -> None:
        """A source at the project root is recorded as `.`; the alias is the one its absolute path gives."""
        project = tmp_path / "Cognee"
        project.mkdir()
        monkeypatch.chdir(project)
        fields = mod.metadata_fields({"source_root": "."})
        assert (Path(fields["source_root"]), fields["source_root_basename"]) == (project, "cognee")

    def test_a_stack_lists_its_languages(self, tmp_path: Path) -> None:
        _make_skill(tmp_path, "app-stack", metadata={
            "name": "app-stack", "skill_type": "stack", "generated_by": "create-stack-skill",
            "confidence_tier": "T1-low", "forge_tier": "Deep", "language": ["python", "typescript"],
            "exports": [], "confidence_distribution": {"t1": 1, "t1_low": 2, "t2": 0, "t3": 0},
            "stats": {"exports_documented": 14}})
        [entry] = mod.enumerate_stack_skills(tmp_path)["skills"]
        assert (entry["skill_type"], entry["confidence_tier"], entry["evidence_tier"]) == (
            "stack", "T1-low", "T1-low")
        assert entry["language"] == ["python", "typescript"]
        assert entry["exports_documented"] == 14
        assert entry["source_repo"] is None and entry["source_repo_basename"] is None


# --------------------------------------------------------------------------
# --bundle-entries: the compose-mode bundle entry skeletons (#1154)
# --------------------------------------------------------------------------


BUNDLE_ENTRY_KEYS = ["library", "skill_dir", "skill_package_path", "version", "source_authority", "exports",
                     "exports_source", "confidence"]


class TestBundleEntries:
    """create-stack-skill's step 4 writes each compose entry from these skeletons, copying no field by hand."""

    def _skills(self, root: Path) -> None:
        _make_nested_skill(root, "react", "18.2.0", metadata={
            "name": "React", "version": " 18.2.0 ", "source_authority": "Official", "skill_type": "single",
            "exports": ["render", "useState"],
            "confidence_distribution": {"t1": 1, "t1_low": 0, "t2": 0, "t3": 4}})
        _make_skill(root, "zod", metadata={"name": "zod", "version": "3.22.4", "source_authority": "vendor",
                                           "exports": ["parse"]})

    def test_each_name_found_gets_its_skeleton(self, tmp_path: Path) -> None:
        self._skills(tmp_path)
        result = _run_cli("enumerate", str(tmp_path), "--bundle-entries", "react,gone,react")
        assert result.returncode == 0, result.stderr
        payload = json.loads(result.stdout)
        [entry] = payload["bundle_entries"]
        assert list(entry) == BUNDLE_ENTRY_KEYS
        [react] = [skill for skill in payload["skills"] if skill["name"] == "react"]
        assert entry == {
            "library": "react", "skill_dir": "react",
            "skill_package_path": (tmp_path / react["path"]).as_posix(),
            "version": "18.2.0", "source_authority": "official",
            "exports": ["render", "useState"], "exports_source": "metadata",
            # The library's tier is the evidence tier, never the exports-source label.
            "confidence": "T3"}
        assert (react["confidence"], react["evidence_tier"]) == ("T1", "T3")
        assert entry["skill_package_path"].endswith("/react/active/react")
        assert payload["bundle_entries_missing"] == ["gone"]

    def test_the_skeletons_keep_the_order_given(self, tmp_path: Path) -> None:
        self._skills(tmp_path)
        payload = mod.compute_bundle_entries(mod.enumerate_stack_skills(tmp_path)["skills"], tmp_path,
                                             ["zod", "react", "vue", "angular"])
        assert [entry["library"] for entry in payload["bundle_entries"]] == ["zod", "react"]
        assert payload["bundle_entries_missing"] == ["vue", "angular"]
        zod = payload["bundle_entries"][0]
        assert (zod["skill_package_path"], zod["source_authority"], zod["confidence"]) == (
            (tmp_path / "zod").as_posix(), None, "T1-low")

    def test_names_are_trimmed_and_compared_exactly(self, tmp_path: Path) -> None:
        self._skills(tmp_path)
        result = _run_cli("enumerate", str(tmp_path), "--bundle-entries", " zod , ,React,zod ")
        assert result.returncode == 0, result.stderr
        payload = json.loads(result.stdout)
        assert [entry["library"] for entry in payload["bundle_entries"]] == ["zod"]
        assert payload["bundle_entries_missing"] == ["React"]

    @pytest.mark.parametrize("names", ["", " , ,"], ids=["empty", "only-commas"])
    def test_a_list_that_names_no_skill_exits_1(self, names, tmp_path: Path) -> None:
        self._skills(tmp_path)
        result = _run_cli("enumerate", str(tmp_path), "--bundle-entries", names)
        assert (result.returncode, result.stdout) == (1, "")
        assert "--bundle-entries names no skill" in result.stderr

    def test_without_the_flag_the_output_has_no_skeletons(self, tmp_path: Path) -> None:
        self._skills(tmp_path)
        payload = json.loads(_run_cli("enumerate", str(tmp_path)).stdout)
        assert "bundle_entries" not in payload and "bundle_entries_missing" not in payload


# --------------------------------------------------------------------------
# --expect-hashes: which skills changed against a recorded run
# --------------------------------------------------------------------------


class TestExpectHashes:
    def test_compare_hashes(self) -> None:
        skills = [{"name": "a", "metadata_hash": "h1"}, {"name": "b", "metadata_hash": "h2-new"},
                  {"name": "d", "metadata_hash": "h4"}]
        expected = {"c": "h3", "b": "h2", "a": "h1"}
        assert mod.compare_hashes(skills, expected) == {
            "changed_skills": ["b"], "missing_skills": ["c"], "new_skills": ["d"]}

    def test_a_null_recorded_hash_never_matches(self) -> None:
        skills = [{"name": "a", "metadata_hash": "sha256:1"}]
        assert mod.compare_hashes(skills, {"a": None})["changed_skills"] == ["a"]

    def test_hashes_compare_as_written(self) -> None:
        skills = [{"name": "a", "metadata_hash": "sha256:abc"}]
        assert mod.compare_hashes(skills, {"a": "abc"})["changed_skills"] == ["a"]

    def test_load_takes_an_enumerate_result(self) -> None:
        text = json.dumps({"skills": [{"name": "a", "metadata_hash": "h1", "exports": []},
                                      {"name": "b", "metadata_hash": "h2"}],
                           "cycles": [], "warnings": [], "not_skf_output": ["m"]})
        assert mod.load_expected_hashes(text) == {"a": "h1", "b": "h2"}

    def test_load_takes_a_name_to_hash_object(self) -> None:
        assert mod.load_expected_hashes('{"a": "h1", "skills": "h2", "c": null}') == {
            "a": "h1", "skills": "h2", "c": None}
        assert mod.load_expected_hashes("{}") == {}

    @pytest.mark.parametrize("text", [
        "[]",
        '"sha256:1"',
        '{"a": 1}',
        '{"a": {"metadata_hash": "h"}}',
        '{"skills": ["a"]}',
        '{"skills": [{"metadata_hash": "h"}]}',
        '{"skills": [{"name": "a", "metadata_hash": 5}]}',
        '{"skills": [{"name": "a", "metadata_hash": "h"}, {"name": "a", "metadata_hash": "h"}]}',
        "{not json",
    ])
    def test_load_refuses_any_other_shape(self, text: str) -> None:
        with pytest.raises(ValueError):
            mod.load_expected_hashes(text)

    def test_cli_names_the_skills_that_changed_since_the_recorded_run(self, tmp_path: Path) -> None:
        root = tmp_path / "skills"
        for name in ("keep", "edit", "gone"):
            _make_nested_skill(root, name, "1.0.0", metadata={"name": name, "exports": [name]},
                               active=False)
        first = _run_cli("enumerate", str(root))
        assert first.returncode == 0, first.stderr
        recorded = _write(tmp_path / "inventory.json", first.stdout)

        meta = root / "edit" / "1.0.0" / "edit" / "metadata.json"
        meta.write_text(json.dumps({**json.loads(meta.read_text()), "description": "edited"}))
        shutil.rmtree(root / "gone")
        _make_nested_skill(root, "added", "1.0.0", metadata={"name": "added", "exports": ["n"]},
                           active=False)

        result = _run_cli("enumerate", str(root), "--expect-hashes", str(recorded))
        assert result.returncode == 0, result.stderr
        payload = json.loads(result.stdout)
        assert (payload["changed_skills"], payload["missing_skills"], payload["new_skills"]) == (
            ["edit"], ["gone"], ["added"])
        assert [s["name"] for s in payload["skills"]] == ["added", "edit", "keep"]

    def test_cli_unchanged_run_reports_empty_lists(self, tmp_path: Path) -> None:
        for name in ("a", "b"):
            _make_skill(tmp_path / "skills", name, metadata={"name": name, "exports": [name]})
        recorded = _write(tmp_path / "inventory.json", _run_cli("enumerate", str(tmp_path / "skills")).stdout)
        payload = json.loads(
            _run_cli("enumerate", str(tmp_path / "skills"), "--expect-hashes", str(recorded)).stdout)
        assert (payload["changed_skills"], payload["missing_skills"], payload["new_skills"]) == ([], [], [])

    def test_cli_reads_a_name_to_hash_object_from_stdin(self, tmp_path: Path) -> None:
        _make_skill(tmp_path, "a", metadata={"name": "a", "exports": ["a"]})
        _make_skill(tmp_path, "b", metadata={"name": "b", "exports": ["b"]})
        [a, _b] = mod.enumerate_stack_skills(tmp_path)["skills"]
        stdin = json.dumps({"a": a["metadata_hash"], "b": "sha256:stale", "z": "sha256:gone"})
        result = _run_cli("enumerate", str(tmp_path), "--expect-hashes", "-", stdin=stdin)
        assert result.returncode == 0, result.stderr
        payload = json.loads(result.stdout)
        assert (payload["changed_skills"], payload["missing_skills"], payload["new_skills"]) == (
            ["b"], ["z"], [])

    def test_cli_combines_with_the_other_flags(self, tmp_path: Path) -> None:
        for name in ("a", "b"):
            _make_skill(tmp_path, name, metadata={"name": name, "exports": [name]})
        result = _run_cli("enumerate", str(tmp_path), "--pairs", "--reliability",
                          "--expect-hashes", "-", stdin="{}")
        payload = json.loads(result.stdout)
        assert payload["pair_count"] == 1 and payload["inventory_reliable"] is True
        assert payload["new_skills"] == ["a", "b"]

    @pytest.mark.parametrize("content", [None, "{not json", '["a"]', '{"a": 1}'])
    def test_cli_bad_expect_hashes_file_exits_1(self, tmp_path: Path, content: str | None) -> None:
        _make_skill(tmp_path / "skills", "a", metadata={"name": "a", "exports": ["a"]})
        recorded = tmp_path / "inventory.json"
        if content is not None:
            recorded.write_text(content, encoding="utf-8")
        result = _run_cli("enumerate", str(tmp_path / "skills"), "--expect-hashes", str(recorded))
        assert result.returncode == 1
        assert result.stderr.startswith("error: --expect-hashes "), result.stderr
        assert result.stdout == ""


# --------------------------------------------------------------------------
# candidates: pick the compose-mode candidates and gate them
# --------------------------------------------------------------------------


CANDIDATE_KEYS = {"candidate_source", "kept", "excluded", "stale_manifest_keys",
                  "manifest_parse_error", "cycles", "warnings", "not_skf_output"}


def _write_manifest(root: Path, content) -> None:
    """Write `.export-manifest.json`: a dict of exports, or raw text or bytes."""
    if isinstance(content, dict):
        content = json.dumps({"schema_version": "2", "exports": content})
    if isinstance(content, str):
        content = content.encode("utf-8")
    _write_bytes(root / ".export-manifest.json", content)


def _gate(result: dict) -> tuple[list[str], list[tuple[str, str]]]:
    """(kept names, [(skill_dir, reason)]) of a candidates result."""
    return ([e["name"] for e in result["kept"]],
            [(x["skill_dir"], x["reason"]) for x in result["excluded"]])


def _stack_folder(root: Path) -> None:
    """A skills folder holding each shape a candidate can take."""
    for name in ("alpha", "beta"):
        _make_nested_skill(root, name, "1.0.0", metadata={"name": name, "exports": [name]},
                           active=False)
    _make_nested_skill(root, "app-stack", "1.0.0", active=False, metadata={
        "name": "app-stack", "skill_type": "stack", "generated_by": "create-stack-skill",
        "exports": []})
    _make_skill(root, "module", skill_md="# module\n")  # a module's own skill
    pkg = _make_nested_skill(root, "corrupt", "1.0.0", metadata=None, active=False)
    _write(pkg / "metadata.json", '{"generated_by":"create-skill", broken')
    _write(root / "notes" / "README.md", "# notes\n")  # a folder that holds no skill


class TestCandidates:
    def test_manifest_keys_are_gated_against_the_roster(self, tmp_path: Path) -> None:
        _stack_folder(tmp_path)
        _write_manifest(tmp_path, {name: {} for name in (
            "alpha", "app-stack", "module", "corrupt", "notes", "gone")})
        result = mod.compute_candidates(tmp_path)
        assert set(result) == CANDIDATE_KEYS
        assert result["candidate_source"] == "manifest"
        assert result["manifest_parse_error"] is None
        assert _gate(result) == (["alpha"], [
            ("app-stack", "not-a-skill"), ("corrupt", "roster-warning"),
            ("module", "not-skf-output"), ("notes", "no-skf-package")])
        assert result["stale_manifest_keys"] == ["gone"]

    def test_each_exclusion_carries_its_log_line(self, tmp_path: Path) -> None:
        _stack_folder(tmp_path)
        result = mod.compute_candidates(
            tmp_path, ["app-stack", "corrupt", "module", "notes", "gone"])
        messages = {x["skill_dir"]: x["message"] for x in result["excluded"]}
        assert messages["app-stack"] == "app-stack: not a skill (skill_type stack), excluding"
        assert messages["module"] == "module: not SKF output, excluding"
        assert messages["notes"] == "notes: no SKF skill package, excluding"
        assert messages["gone"] == "gone: no such skill folder, excluding"
        assert messages["corrupt"].startswith(
            "corrupt: SKF cannot tell whether it generated this skill: "
            "corrupt/1.0.0/corrupt/metadata.json is not valid JSON")
        for excluded in result["excluded"]:
            assert excluded["message"].startswith(excluded["skill_dir"] + ": ")
            assert "\u2014" not in excluded["message"]

    def test_explicit_names_replace_the_manifest(self, tmp_path: Path) -> None:
        _stack_folder(tmp_path)
        _write_manifest(tmp_path, "{broken")
        result = mod.compute_candidates(tmp_path, ["beta", "gone", "module", "beta"])
        assert result["candidate_source"] == "explicit"
        assert result["manifest_parse_error"] is None  # the manifest is not read
        assert _gate(result) == (["beta"], [("gone", "no-such-folder"), ("module", "not-skf-output")])
        assert result["stale_manifest_keys"] == []

    def test_kept_entries_are_the_roster_entries(self, tmp_path: Path) -> None:
        _stack_folder(tmp_path)
        roster = mod.enumerate_stack_skills(tmp_path)
        result = mod.compute_candidates(tmp_path, ["beta", "alpha"])
        assert result["kept"] == [s for s in roster["skills"] if s["name"] in ("alpha", "beta")]
        assert [e["path"] for e in result["kept"]] == ["alpha/1.0.0/alpha", "beta/1.0.0/beta"]
        for key in ("cycles", "warnings", "not_skf_output"):
            assert result[key] == roster[key]

    def test_single_individual_and_untyped_skills_are_kept(self, tmp_path: Path) -> None:
        _make_skill(tmp_path, "one", metadata={"skill_type": "single", "exports": ["o"]})
        _make_skill(tmp_path, "old", metadata={"skill_type": "individual", "confidence_tier": "Forge",
                                               "exports": ["i"]})
        _make_skill(tmp_path, "quick", metadata={"generated_by": "quick-skill", "exports": ["q"]})
        _make_skill(tmp_path, "pipe", metadata={"skill_type": "pipeline", "exports": ["p"]})
        _make_skill(tmp_path, "stk", metadata={"skill_type": "stack", "exports": []})
        result = mod.compute_candidates(tmp_path, ["one", "old", "quick", "pipe", "stk"])
        assert _gate(result) == (["old", "one", "quick"], [
            ("pipe", "not-a-skill"), ("stk", "not-a-skill")])
        assert result["excluded"][0]["message"] == "pipe: not a skill (skill_type pipeline), excluding"

    def test_unreadable_manifest_falls_back_to_the_active_folders(self, tmp_path: Path) -> None:
        _make_skill(tmp_path / "ra" / "active", "ra", metadata={"name": "ra", "exports": ["r"]})
        _make_nested_skill(tmp_path, "alpha", "1.0.0", metadata={"name": "alpha", "exports": ["a"]},
                           active=False)  # no `active`: not a candidate
        _make_skill(tmp_path, "flat", metadata={"name": "flat", "exports": ["f"]})
        _write(tmp_path / "mod" / "active" / "mod" / "SKILL.md", "# a module skill\n")
        _write(tmp_path / "other" / "active" / "diff" / "SKILL.md", "# named elsewhere\n")
        _write(tmp_path / "noskill" / "active" / "x" / "README.md", "# no SKILL.md\n")
        _write(tmp_path / "dotted" / "active" / ".hidden" / "SKILL.md", "# dot name\n")
        for skipped in (".hidden", "_batch", "st.skf-tmp"):
            _write(tmp_path / skipped / "active" / "x" / "SKILL.md", "# skipped\n")
        _write_manifest(tmp_path, "{broken")
        result = mod.compute_candidates(tmp_path)
        assert result["candidate_source"] == "active-links"
        assert result["manifest_parse_error"].startswith(".export-manifest.json is not valid JSON (")
        assert _gate(result) == (["ra"], [("mod", "not-skf-output"), ("other", "no-skf-package")])
        assert result["kept"][0]["path"] == "ra/active/ra"

    def test_an_active_link_is_a_candidate(self, tmp_path: Path) -> None:
        _make_nested_skill(tmp_path, "linked", "2.0.0", metadata={"name": "linked", "exports": ["l"]})
        result = mod.compute_candidates(tmp_path)
        assert result["candidate_source"] == "active-links"
        assert _gate(result) == (["linked"], [])
        assert result["kept"][0]["path"] == "linked/active/linked"

    @pytest.mark.parametrize("manifest", [
        None,
        {},
        '{"schema_version": "2"}',
        '{"schema_version": "2", "exports": null}',
    ])
    def test_a_manifest_that_lists_nothing_falls_back_without_an_error(
            self, tmp_path: Path, manifest) -> None:
        _make_skill(tmp_path / "ra" / "active", "ra", metadata={"name": "ra", "exports": ["r"]})
        if manifest is not None:
            _write_manifest(tmp_path, manifest)
        result = mod.compute_candidates(tmp_path)
        assert (result["candidate_source"], result["manifest_parse_error"]) == ("active-links", None)
        assert _gate(result) == (["ra"], [])

    @pytest.mark.parametrize("manifest, error", [
        ("[]", ".export-manifest.json root is not an object"),
        ('{"exports": ["alpha"]}', ".export-manifest.json exports is not an object"),
        ("", ".export-manifest.json is not valid JSON ("),
        (b"\xff\xfe{}", ".export-manifest.json is not valid JSON ("),
        # An explicit id: pytest copies each test id into PYTEST_CURRENT_TEST,
        # and Windows refuses an environment variable over 32767 characters.
        pytest.param("[" * 200000, ".export-manifest.json is not valid JSON (", id="deeply-nested"),
    ])
    def test_a_manifest_of_another_shape_is_a_parse_error(self, tmp_path: Path, manifest, error) -> None:
        _make_skill(tmp_path / "ra" / "active", "ra", metadata={"name": "ra", "exports": ["r"]})
        _write_manifest(tmp_path, manifest)
        result = mod.compute_candidates(tmp_path)
        assert result["candidate_source"] == "active-links"
        assert result["manifest_parse_error"].startswith(error), result["manifest_parse_error"]
        assert _gate(result) == (["ra"], [])

    def test_a_manifest_folder_is_an_unreadable_manifest(self, tmp_path: Path) -> None:
        (tmp_path / ".export-manifest.json").mkdir()
        result = mod.compute_candidates(tmp_path)
        assert result["manifest_parse_error"].startswith(".export-manifest.json cannot be read (")

    def test_a_manifest_key_that_names_no_folder_is_stale(self, tmp_path: Path) -> None:
        root = tmp_path / "skills"
        _make_skill(root, "alpha", metadata={"name": "alpha", "exports": ["a"]})
        _write(root / "file.txt", "not a folder")
        _write(tmp_path / "escape" / "SKILL.md", "# outside the skills folder\n")
        _write_manifest(root, {name: {} for name in ("alpha", "../escape", "", "a/b", "file.txt", "gone")})
        result = mod.compute_candidates(root)
        assert _gate(result) == (["alpha"], [])
        assert result["stale_manifest_keys"] == ["", "../escape", "a/b", "file.txt", "gone"]

    def test_an_explicit_path_outside_the_skills_folder_is_excluded(
            self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        root = tmp_path / "skills"
        _make_skill(root, "alpha", metadata={"name": "alpha", "exports": ["a"]})
        _make_skill(tmp_path, "outside", metadata={"name": "outside", "exports": ["o"]})
        monkeypatch.chdir(root)
        result = mod.compute_candidates(root, ["../outside", "alpha/..", "..", "."])
        assert _gate(result) == ([], [
            (".", "no-such-folder"), ("..", "no-such-folder"),
            ("../outside", "outside-skills-root"), ("alpha/..", "outside-skills-root")])
        message = {x["skill_dir"]: x["message"] for x in result["excluded"]}["../outside"]
        assert message == "../outside: not inside the skills folder, excluding"

    def test_an_explicit_package_path_names_its_skill_folder(
            self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        root = tmp_path / "skills"
        alpha = _make_nested_skill(root, "alpha", "1.0.0", metadata={"name": "alpha", "exports": ["a"]})
        _make_nested_skill(root, "beta", "2.0.0", metadata={"name": "beta", "exports": ["b"]}, active=False)
        monkeypatch.chdir(tmp_path)
        entries = [str(alpha), "skills/alpha/active/alpha", "skills\\beta\\2.0.0\\beta", "alpha"]
        result = mod.compute_candidates(root, entries)
        assert _gate(result) == (["alpha", "beta"], [])
        assert [e["path"] for e in result["kept"]] == ["alpha/active/alpha", "beta/2.0.0/beta"]

    def test_cli_explicit_package_paths(self, tmp_path: Path) -> None:
        _stack_folder(tmp_path)
        paths = f"{(tmp_path / 'beta' / '1.0.0' / 'beta').as_posix()},{tmp_path.parent.as_posix()}/elsewhere/x"
        payload = json.loads(_run_cli("candidates", str(tmp_path), "--explicit", paths).stdout)
        assert _gate(payload) == (["beta"], [(f"{tmp_path.parent.as_posix()}/elsewhere/x", "outside-skills-root")])

    def test_candidates_sort_by_name_on_every_platform(self, tmp_path: Path) -> None:
        # A Path sorts without case on Windows; the gate orders names as
        # strings everywhere, so upper case comes first.
        for name in ("alpha", "Zed"):
            _write(tmp_path / name / "active" / name / "SKILL.md", "# a module skill\n")
        result = mod.compute_candidates(tmp_path)
        assert [x["skill_dir"] for x in result["excluded"]] == ["Zed", "alpha"]
        explicit = mod.compute_candidates(tmp_path, ["gamma", "Beta", "gamma"])
        assert [x["skill_dir"] for x in explicit["excluded"]] == ["Beta", "gamma"]

    def test_a_composes_cycle_is_not_an_exclusion(self, tmp_path: Path) -> None:
        _make_skill(tmp_path, "a", metadata={"name": "a", "exports": ["a"], "composes": ["b"]})
        _make_skill(tmp_path, "b", metadata={"name": "b", "exports": ["b"], "composes": ["a"]})
        result = mod.compute_candidates(tmp_path, ["a", "b"])
        assert _gate(result) == (["a", "b"], [])
        assert result["cycles"] == ["a"]

    def test_a_top_level_link_is_not_skf_output(self, tmp_path: Path) -> None:
        root = tmp_path / "skills"
        _make_skill(tmp_path / "elsewhere", "linked", metadata={"name": "linked", "exports": ["l"]})
        _symlink(tmp_path / "elsewhere" / "linked", root / "linked")
        result = mod.compute_candidates(root, ["linked"])
        assert _gate(result) == ([], [("linked", "not-skf-output")])

    @pytest.mark.skipif(os.name == "nt" or (hasattr(os, "geteuid") and os.geteuid() == 0),
                        reason="needs POSIX permissions that deny this user")
    def test_a_folder_skf_cannot_read_is_not_a_stale_key(self, tmp_path: Path) -> None:
        root = tmp_path / "skills"
        _make_skill(root, "alpha", metadata={"name": "alpha", "exports": ["a"]})
        locked = tmp_path / "locked"
        _write(locked / "hidden" / "SKILL.md", "# behind a folder SKF cannot search\n")
        _symlink(locked / "hidden", root / "hidden")
        _write_manifest(root, {"alpha": {}, "hidden": {}})
        locked.chmod(0)
        try:
            result = mod.compute_candidates(root)
        finally:
            locked.chmod(0o755)
        assert result["stale_manifest_keys"] == []
        assert _gate(result) == (["alpha"], [("hidden", "no-skf-package")])

    def test_cli_candidates(self, tmp_path: Path) -> None:
        _stack_folder(tmp_path)
        result = _run_cli("candidates", str(tmp_path), "--explicit", " beta , beta,alpha,,app-stack ")
        assert result.returncode == 0, result.stderr
        payload = json.loads(result.stdout)
        assert set(payload) == CANDIDATE_KEYS
        assert payload["candidate_source"] == "explicit"
        assert _gate(payload) == (["alpha", "beta"], [("app-stack", "not-a-skill")])

    def test_cli_candidates_reads_the_manifest(self, tmp_path: Path) -> None:
        _stack_folder(tmp_path)
        _write_manifest(tmp_path, {"beta": {}, "gone": {}})
        payload = json.loads(_run_cli("candidates", str(tmp_path)).stdout)
        assert payload["candidate_source"] == "manifest"
        assert _gate(payload) == (["beta"], [])
        assert payload["stale_manifest_keys"] == ["gone"]

    def test_cli_explicit_list_naming_no_skill_exits_1(self, tmp_path: Path) -> None:
        result = _run_cli("candidates", str(tmp_path), "--explicit", " , ")
        assert result.returncode == 1
        assert "--explicit names no skill" in result.stderr
        assert result.stdout == ""

    def test_cli_candidates_bad_root_exits_1(self, tmp_path: Path) -> None:
        result = _run_cli("candidates", str(tmp_path / "does-not-exist"))
        assert result.returncode == 1
        assert "skills root" in result.stderr

    def test_docstring_says_which_subcommand_reads_the_export_manifest(self) -> None:
        doc = mod.__doc__
        assert "The export manifest is never read." not in doc
        assert "`enumerate` never reads the export manifest" in doc
        assert "candidates <skills-root> [--explicit a,b]" in doc


# --------------------------------------------------------------------------
# scope: the pairs split by the skills in scope (refine-architecture §3)
# --------------------------------------------------------------------------


SCOPE_KEYS = {
    "in_scope", "out_of_scope", "unknown", "in_scope_pairs", "out_of_scope_pairs",
    "pair_count", "in_scope_pair_count", "out_of_scope_pair_count",
}


def _pair_set(pairs: list[dict]) -> set[tuple[str, str]]:
    return {(p["library_a"], p["library_b"]) for p in pairs}


class TestScope:
    def test_split_keeps_pairs_order_and_count(self) -> None:
        names = ["delta", "alpha", "gamma", "beta"]
        result = mod.compute_scope(names, ["gamma", "alpha", "beta"])
        assert set(result) == SCOPE_KEYS
        assert result["in_scope"] == ["alpha", "beta", "gamma"]
        assert result["out_of_scope"] == ["delta"]
        assert result["unknown"] == []
        assert result["in_scope_pairs"] == [
            {"library_a": "alpha", "library_b": "beta"},
            {"library_a": "alpha", "library_b": "gamma"},
            {"library_a": "beta", "library_b": "gamma"},
        ]
        assert result["out_of_scope_pairs"] == [
            {"library_a": "alpha", "library_b": "delta"},
            {"library_a": "beta", "library_b": "delta"},
            {"library_a": "delta", "library_b": "gamma"},
        ]
        counts = ("pair_count", "in_scope_pair_count", "out_of_scope_pair_count")
        assert [result[key] for key in counts] == [6, 3, 3]

    def test_halves_are_the_pairs_flag_output(self) -> None:
        # Every pair --pairs emits lands in exactly one half, in --pairs order.
        names = [f"skill-{n:02d}" for n in range(12)]
        in_scope = names[::3]
        result = mod.compute_scope(names, in_scope)
        pairs = mod.compute_pairs([{"name": n} for n in names])
        assert _pair_set(result["in_scope_pairs"]).isdisjoint(_pair_set(result["out_of_scope_pairs"]))
        assert sorted(result["in_scope_pairs"] + result["out_of_scope_pairs"], key=pairs.index) == pairs
        assert result["in_scope_pairs"] == [p for p in pairs if p in result["in_scope_pairs"]]
        k = len(in_scope)
        assert result["in_scope_pair_count"] == k * (k - 1) // 2
        assert result["pair_count"] == len(pairs) == 66

    def test_a_pair_with_one_skill_out_of_scope_is_out(self) -> None:
        result = mod.compute_scope(["a", "b"], ["a"])
        assert result["in_scope_pairs"] == []
        assert result["out_of_scope_pairs"] == [{"library_a": "a", "library_b": "b"}]

    def test_unknown_names_are_listed_once_in_order(self) -> None:
        result = mod.compute_scope(["react", "vite"], ["vite", "Reakt", "zod", "Reakt", "React"])
        assert result["unknown"] == ["Reakt", "zod", "React"]  # names compare exactly
        assert result["in_scope"] == ["vite"]
        assert result["in_scope_pairs"] == []

    def test_every_skill_in_scope(self) -> None:
        names = ["c", "a", "b"]
        result = mod.compute_scope(names, names)
        assert result["out_of_scope"] == [] and result["out_of_scope_pairs"] == []
        assert result["in_scope_pairs"] == mod.compute_pairs([{"name": n} for n in names])

    def test_no_skill_in_scope(self) -> None:
        result = mod.compute_scope(["a", "b", "c"], [])
        assert result["in_scope"] == [] and result["in_scope_pairs"] == []
        assert result["out_of_scope"] == ["a", "b", "c"]
        assert result["out_of_scope_pair_count"] == 3

    def test_cli_scope(self) -> None:
        result = _run_cli("scope", "--skills", " zod, react ,vite,", "--in-scope", "react, vite, reactt")
        assert result.returncode == 0, result.stderr
        payload = json.loads(result.stdout)
        assert set(payload) == SCOPE_KEYS
        assert payload["in_scope"] == ["react", "vite"]
        assert payload["unknown"] == ["reactt"]
        assert payload["in_scope_pairs"] == [{"library_a": "react", "library_b": "vite"}]
        assert payload["out_of_scope_pair_count"] == 2

    def test_cli_scope_matches_the_enumerate_pairs(self, tmp_path: Path) -> None:
        for name in ("vite", "react", "zod"):
            _make_skill(tmp_path, name, metadata={"name": name, "exports": ["x"]})
        inventory = json.loads(_run_cli("enumerate", str(tmp_path), "--pairs").stdout)
        names = ",".join(entry["name"] for entry in inventory["skills"])
        payload = json.loads(_run_cli("scope", "--skills", names, "--in-scope", "react,zod").stdout)
        assert payload["pair_count"] == inventory["pair_count"]
        # Each half lists its pairs in the order --pairs emitted them.
        for half in ("in_scope_pairs", "out_of_scope_pairs"):
            assert payload[half] == [p for p in inventory["pairs"] if p in payload[half]]
        assert payload["in_scope_pairs"] == [{"library_a": "react", "library_b": "zod"}]
        assert len(payload["out_of_scope_pairs"]) == inventory["pair_count"] - 1

    def test_cli_scope_empty_in_scope_is_allowed(self) -> None:
        payload = json.loads(_run_cli("scope", "--skills", "a,b", "--in-scope", "").stdout)
        assert payload["in_scope"] == [] and payload["out_of_scope_pair_count"] == 1

    def test_cli_scope_skills_naming_no_skill_exits_1(self) -> None:
        result = _run_cli("scope", "--skills", " , ", "--in-scope", "a")
        assert result.returncode == 1
        assert "--skills names no skill" in result.stderr
        assert result.stdout == ""

    @pytest.mark.parametrize(
        "argv", [["scope", "--skills", "a,b"], ["scope", "--in-scope", "a"]], ids=["no-in-scope", "no-skills"]
    )
    def test_cli_scope_needs_both_lists(self, argv: list[str]) -> None:
        with pytest.raises(SystemExit) as excinfo:
            mod._build_parser().parse_args(argv)
        assert excinfo.value.code == 2

    def test_docstring_lists_the_scope_subcommand(self) -> None:
        assert "scope --skills a,b,c --in-scope a,b" in mod.__doc__

    def test_docstring_lists_the_inventory_forms(self) -> None:
        assert "scope --inventory FILE --in-scope a,b" in mod.__doc__
        assert "terms [--skill-docs] --inventory FILE [--only a,b] -o FILE" in mod.__doc__


# --------------------------------------------------------------------------
# scope --inventory: the names read from a saved enumerate result (#1177)
# --------------------------------------------------------------------------


def _save_inventory(tmp_path: Path, skills: list, name: str = "skill-inventory.json") -> Path:
    path = tmp_path / name
    path.write_bytes(json.dumps({"skills": skills, "warnings": []}).encode("utf-8"))
    return path


class TestScopeInventory:
    def test_inventory_gives_the_same_split_as_skills(self, tmp_path: Path) -> None:
        names = ["zod", "react", "vite", "loro", "yjs"]
        inventory = _save_inventory(tmp_path, [{"name": n, "exports": []} for n in names])
        by_file = _run_cli("scope", "--inventory", str(inventory), "--in-scope", "react,vite")
        assert by_file.returncode == 0, by_file.stderr
        by_names = _run_cli("scope", "--skills", ",".join(names), "--in-scope", "react,vite")
        assert json.loads(by_file.stdout) == json.loads(by_names.stdout)
        payload = json.loads(by_file.stdout)
        n = len(names)
        assert payload["pair_count"] == n * (n - 1) // 2 == 10
        assert payload["in_scope_pairs"] == [{"library_a": "react", "library_b": "vite"}]

    def test_inventory_from_enumerate_reads_every_skill(self, tmp_path: Path) -> None:
        root = tmp_path / "skills"
        for name in ("vite", "react", "zod", "loro"):
            _make_skill(root, name, metadata={"name": name, "exports": ["x"]})
        enumerated = _run_cli("enumerate", str(root), "--pairs")
        inventory = tmp_path / "skill-inventory.json"
        inventory.write_bytes(enumerated.stdout.encode("utf-8"))
        payload = json.loads(_run_cli("scope", "--inventory", str(inventory), "--in-scope", "").stdout)
        assert payload["pair_count"] == json.loads(enumerated.stdout)["pair_count"] == 6
        assert payload["in_scope"] == [] and payload["out_of_scope"] == ["loro", "react", "vite", "zod"]

    def test_an_inventory_naming_no_skill_exits_1(self, tmp_path: Path) -> None:
        inventory = _save_inventory(tmp_path, [])
        result = _run_cli("scope", "--inventory", str(inventory), "--in-scope", "a")
        assert result.returncode == 1 and result.stdout == ""
        assert result.stderr.startswith("error: --inventory ") and "names no skill" in result.stderr
        assert str(inventory) in result.stderr

    def test_an_unreadable_inventory_exits_1_naming_it(self, tmp_path: Path) -> None:
        inventory = tmp_path / "skill-inventory.json"
        inventory.write_bytes(b"not json")
        result = _run_cli("scope", "--inventory", str(inventory), "--in-scope", "a")
        assert result.returncode == 1 and result.stdout == ""
        [line] = result.stderr.splitlines()
        assert line.startswith("error: --inventory ") and str(inventory) in line and "not JSON" in line

    @pytest.mark.parametrize(
        "argv",
        [["scope", "--skills", "a,b", "--inventory", "inv.json", "--in-scope", "a"], ["scope", "--in-scope", "a"]],
        ids=["both", "neither"],
    )
    def test_skills_and_inventory_are_exclusive_and_one_is_required(self, argv: list[str]) -> None:
        with pytest.raises(SystemExit) as excinfo:
            mod._build_parser().parse_args(argv)
        assert excinfo.value.code == 2
        result = _run_cli(*argv)
        assert result.returncode == 2 and result.stdout == ""


# --------------------------------------------------------------------------
# terms: each skill's name and aliases from a saved enumerate result (#1177)
# --------------------------------------------------------------------------


class TestTerms:
    def test_aliases_are_the_source_basenames_deduped_in_inventory_order(self) -> None:
        skills = [
            {"name": "zod", "source_repo_basename": None, "source_root_basename": None},
            {"name": "oms-cognee", "source_repo_basename": "Cognee", "source_root_basename": "cognee"},
            {"name": "react", "source_repo_basename": "REACT", "source_root_basename": "react-dom"},
            {"name": "loro", "source_repo_basename": "loro-crdt", "source_root_basename": "loro-wasm"},
        ]
        assert mod.compute_terms(skills) == [
            {"name": "zod", "aliases": []},
            {"name": "oms-cognee", "aliases": ["Cognee"]},
            {"name": "react", "aliases": ["react-dom"]},
            {"name": "loro", "aliases": ["loro-crdt", "loro-wasm"]},
        ]

    def test_a_generic_repository_or_folder_name_is_no_alias(self) -> None:
        """hc source-repo-basename-alias, F-20: `cli` from the repository cli/cli made gh-cli a co-mention of
        every "CLI", so a generic basename is left out, while a product name such as `cognee` stays."""
        skills = [
            {"name": "gh-cli", "source_repo": "https://github.com/cli/cli", "source_repo_basename": "cli",
             "source_root_basename": "cli"},
            {"name": "oms-cognee", "source_repo": "https://github.com/topoteretes/cognee",
             "source_repo_basename": "cognee", "source_root_basename": "cognee"},
            {"name": "acme-sdk", "source_repo_basename": "SDK", "source_root_basename": "packages"},
            {"name": "nx-core", "source_repo_basename": "nx", "source_root_basename": "core"},
        ]
        assert mod.compute_terms(skills) == [
            {"name": "gh-cli", "aliases": ["gh"]},
            {"name": "oms-cognee", "aliases": ["cognee"]},
            {"name": "acme-sdk", "aliases": []},
            {"name": "nx-core", "aliases": ["nx"]},
        ]
        for word in ("cli", "core", "lib", "sdk", "app", "docs", "server", "client", "src", "ai"):
            assert word in mod.GENERIC_ALIASES, word

    def test_a_skill_whose_name_is_generic_keeps_its_name(self) -> None:
        """The stop list holds back aliases only: a skill named `core` is still matched by its name."""
        assert mod.compute_terms([{"name": "core", "source_repo_basename": "core"}]) == [
            {"name": "core", "aliases": []}]

    @pytest.mark.parametrize("source_repo",
                             ["https://docs.tessl.io", "https://docs.tessl.io/", "HTTPS://Docs.Tessl.io",
                              "https://docs.tessl.io:8443/", "https://user:pw@docs.tessl.io:8443"])
    def test_the_host_of_a_url_with_no_path_is_no_alias(self, source_repo: str) -> None:
        """F-20: `docs.tessl.io` names a website, not the technology; the `-cli` stem gives `tessl`."""
        skills = [{"name": "tessl-cli", "source_repo": source_repo,
                   "source_repo_basename": mod.source_repo_basename(source_repo), "source_root_basename": None}]
        assert mod.compute_terms(skills) == [{"name": "tessl-cli", "aliases": ["tessl"]}]

    def test_a_dotted_repository_name_with_a_path_stays_an_alias(self) -> None:
        skills = [{"name": "nextjs", "source_repo": "https://github.com/vercel/next.js",
                   "source_repo_basename": "next.js", "source_root_basename": None}]
        assert mod.compute_terms(skills) == [{"name": "nextjs", "aliases": ["next.js"]}]

    def test_a_cli_skill_is_also_named_without_its_suffix(self) -> None:
        """F-20, S3-5: a document names the tool (`qmd`, `ast-grep`, `cocoindex-code`), not the skill."""
        skills = [
            {"name": "qmd-cli", "source_repo_basename": "qmd", "source_root_basename": "qmd"},
            {"name": "ast-grep-cli", "source_repo_basename": "ast-grep"},
            {"name": "cocoindex-code-cli", "source_repo_basename": "cocoindex-code"},
            {"name": "skillspector-cli", "source_repo_basename": "SkillSpector"},
            {"name": "acme-CLI"},
            {"name": "core-cli"},
            {"name": "-cli"},
            {"name": " -cli"},
            {"name": "\t-CLI"},
        ]
        assert mod.compute_terms(skills) == [
            {"name": "qmd-cli", "aliases": ["qmd"]},
            {"name": "ast-grep-cli", "aliases": ["ast-grep"]},
            {"name": "cocoindex-code-cli", "aliases": ["cocoindex-code"]},
            {"name": "skillspector-cli", "aliases": ["SkillSpector"]},
            {"name": "acme-CLI", "aliases": ["acme"]},
            {"name": "core-cli", "aliases": []},
            {"name": "-cli", "aliases": []},
            # Review round 3 of #1326: a blank stem is no alias; the comention helper refuses one.
            {"name": " -cli", "aliases": []},
            {"name": "\t-CLI", "aliases": []},
        ]

    STRIPE_TRIO = [
        {"name": "stripe", "source_repo": "https://github.com/stripe/stripe-node",
         "source_repo_basename": "stripe-node", "source_root_basename": None},
        {"name": "stripe-cli", "source_repo": "https://github.com/stripe/stripe-cli",
         "source_repo_basename": "stripe-cli", "source_root_basename": None},
        {"name": "express", "source_repo": "https://github.com/expressjs/express",
         "source_repo_basename": "express", "source_root_basename": None},
    ]

    def test_an_alias_that_is_another_skills_name_is_left_out(self) -> None:
        """Review of #1326: the `-cli` stem gave stripe-cli the alias `stripe`, the name of the stripe skill, so
        a document naming Stripe named stripe-cli too and paired it with whatever Stripe is paired with. Any
        alias equal to another skill's name is left out: a repository basename as much as a stem."""
        assert mod.compute_terms(self.STRIPE_TRIO) == [
            {"name": "stripe", "aliases": ["stripe-node"]},
            {"name": "stripe-cli", "aliases": []},
            {"name": "express", "aliases": []},
        ]
        skills = [{"name": "React", "source_repo_basename": "react"},
                  {"name": "react-dom", "source_repo_basename": "REACT", "source_root_basename": "react-dom"},
                  {"name": "vue-cli", "source_repo_basename": "vue-cli"}, {"name": "vue"}]
        assert mod.compute_terms(skills) == [
            {"name": "React", "aliases": []}, {"name": "react-dom", "aliases": []},
            {"name": "vue-cli", "aliases": []}, {"name": "vue", "aliases": []}]

    def test_only_still_reads_every_skills_name(self) -> None:
        """--only narrows the output, not the names that hold an alias back: a step that confirmed stripe-cli
        and express still must not match stripe-cli where the document means the stripe skill."""
        assert mod.compute_terms(self.STRIPE_TRIO, ["stripe-cli", "express"]) == [
            {"name": "stripe-cli", "aliases": []}, {"name": "express", "aliases": []}]

    def test_a_document_naming_the_other_skill_names_no_cli_skill(self, tmp_path: Path) -> None:
        """The review's case end to end: the terms file fed to skf-comention-pairs.py `mentions` leaves
        stripe-cli unmentioned and gives the one pair the sentence holds."""
        inventory = tmp_path / "inventory.json"
        inventory.write_text(json.dumps({"skills": self.STRIPE_TRIO}), encoding="utf-8")
        terms = tmp_path / "skill-terms.json"
        proc = subprocess.run([sys.executable, str(SCRIPT_PATH), "terms", "--inventory", str(inventory),
                               "-o", str(terms)], capture_output=True, text=True, check=False)
        assert proc.returncode == 0, proc.stderr
        doc = tmp_path / "architecture.md"
        doc.write_text("# Payments\n\nStripe processes card payments; the Express API forwards webhook events "
                       "to it.\n", encoding="utf-8")
        comention = SCRIPT_PATH.with_name("skf-comention-pairs.py")
        proc = subprocess.run([sys.executable, str(comention), "mentions", "--doc", str(doc), "--skills",
                               str(terms)], capture_output=True, text=True, check=False)
        assert proc.returncode == 0, proc.stderr
        out = json.loads(proc.stdout)
        assert out["mentioned"] == ["express", "stripe"] and out["unmentioned"] == ["stripe-cli"]
        assert [(c["a"], c["b"]) for c in out["candidates"]] == [("express", "stripe")]

    ANGULAR = [
        {"name": "angular-core", "source_repo": "https://github.com/angular/angular",
         "source_repo_basename": "angular", "source_root_basename": "core"},
        {"name": "angular-cli", "source_repo": "https://github.com/angular/angular-cli",
         "source_repo_basename": "angular-cli", "source_root_basename": None},
        {"name": "express", "source_repo": "https://github.com/expressjs/express",
         "source_repo_basename": "express", "source_root_basename": None},
    ]
    NEST = [
        {"name": "nestjs", "source_repo": "https://github.com/nestjs/nest",
         "source_repo_basename": "nest", "source_root_basename": "core"},
        {"name": "nest-cli", "source_repo": "https://github.com/nestjs/nest-cli",
         "source_repo_basename": "nest-cli", "source_root_basename": None},
        {"name": "prisma", "source_repo": "https://github.com/prisma/prisma",
         "source_repo_basename": "prisma", "source_root_basename": None},
    ]
    # The library skill holds the word only as its folder alias (packages/wrangler of cloudflare/workers-sdk).
    WRANGLER = [
        {"name": "workers-sdk", "source_repo": "https://github.com/cloudflare/workers-sdk",
         "source_repo_basename": "workers-sdk", "source_root_basename": "wrangler"},
        {"name": "wrangler-cli", "source_repo": "https://github.com/cloudflare/wrangler-cli",
         "source_repo_basename": "wrangler-cli", "source_root_basename": None},
        {"name": "hono", "source_repo": "https://github.com/honojs/hono",
         "source_repo_basename": "hono", "source_root_basename": None},
    ]

    def test_a_cli_stem_yields_to_another_skills_source_alias(self) -> None:
        """Review round 2 of #1326: a library skill named otherwise than its repository (angular-core from
        angular/angular, nestjs from nestjs/nest) holds the word as a source alias, and the `-cli` stem gave the
        CLI skill the same word. The stem yields, so the library skill keeps the word, as on main."""
        assert mod.compute_terms(self.ANGULAR) == [
            {"name": "angular-core", "aliases": ["angular"]}, {"name": "angular-cli", "aliases": []},
            {"name": "express", "aliases": []}]
        assert mod.compute_terms(self.NEST) == [
            {"name": "nestjs", "aliases": ["nest"]}, {"name": "nest-cli", "aliases": []},
            {"name": "prisma", "aliases": []}]
        # Review round 3: the folder alias counts as the repository one does.
        assert mod.compute_terms(self.WRANGLER) == [
            {"name": "workers-sdk", "aliases": ["wrangler"]}, {"name": "wrangler-cli", "aliases": []},
            {"name": "hono", "aliases": []}]
        # --only narrows the output, never the words the other skills hold.
        assert mod.compute_terms(self.ANGULAR, ["angular-cli"]) == [{"name": "angular-cli", "aliases": []}]
        assert mod.compute_terms(self.WRANGLER, ["wrangler-cli"]) == [{"name": "wrangler-cli", "aliases": []}]

    @pytest.mark.parametrize("fixture,doc,pair,cli", [
        ("ANGULAR", "Angular renders the dashboard and calls the Express API for each order.",
         ("angular-core", "express"), "angular-cli"),
        ("NEST", "Nest serves the REST API and reads orders through Prisma.", ("nestjs", "prisma"), "nest-cli"),
        ("WRANGLER", "Wrangler deploys the worker, which serves the Hono app.", ("hono", "workers-sdk"),
         "wrangler-cli"),
    ])
    def test_the_cli_skill_is_not_named_by_the_library_word(self, tmp_path: Path, fixture: str, doc: str,
                                                            pair: tuple, cli: str) -> None:
        """The reviewer's documents end to end: the terms file fed to `mentions` leaves the CLI skill
        unmentioned and gives the one pair the sentence holds, as main does."""
        inventory = tmp_path / "inventory.json"
        inventory.write_text(json.dumps({"skills": getattr(self, fixture)}), encoding="utf-8")
        terms = tmp_path / "skill-terms.json"
        proc = subprocess.run([sys.executable, str(SCRIPT_PATH), "terms", "--inventory", str(inventory),
                               "-o", str(terms)], capture_output=True, text=True, check=False)
        assert proc.returncode == 0, proc.stderr
        doc_file = tmp_path / "architecture.md"
        doc_file.write_text(f"# Architecture\n\n## Part\n\n{doc}\n", encoding="utf-8")
        comention = SCRIPT_PATH.with_name("skf-comention-pairs.py")
        proc = subprocess.run([sys.executable, str(comention), "mentions", "--doc", str(doc_file), "--skills",
                               str(terms)], capture_output=True, text=True, check=False)
        assert proc.returncode == 0, proc.stderr
        out = json.loads(proc.stdout)
        assert out["unmentioned"] == [cli] and sorted(out["mentioned"]) == sorted(pair)
        assert [(c["a"], c["b"]) for c in out["candidates"]] == [pair]

    def test_two_skills_of_one_repository_both_keep_its_name(self) -> None:
        """Only the stem yields: two skills built from one repository keep its basename, as on main, and
        `mentions` names both where a document writes it."""
        skills = [{"name": "react-dom", "source_repo_basename": "react"},
                  {"name": "react-native", "source_repo_basename": "react"}]
        assert mod.compute_terms(skills) == [{"name": "react-dom", "aliases": ["react"]},
                                             {"name": "react-native", "aliases": ["react"]}]

    @pytest.mark.parametrize("source_repo", ["https://[oops/bad-repo", "http://[::1/x/bad-repo"])
    def test_a_malformed_source_repo_url_keeps_its_basename(self, source_repo: str) -> None:
        """Review of #1326: urlsplit raises on an unclosed IPv6 bracket, which stopped `terms` with a traceback.
        Such a source_repo has no host to leave out, so its basename stays an alias, as before."""
        assert mod._is_url_host(source_repo, "bad-repo") is False
        skills = [{"name": "bad", "source_repo": source_repo,
                   "source_repo_basename": mod.source_repo_basename(source_repo), "source_root_basename": None}]
        assert mod.compute_terms(skills) == [{"name": "bad", "aliases": ["bad-repo"]}]

    def test_only_keeps_the_skills_named_in_inventory_order(self) -> None:
        skills = [{"name": "zod"}, {"name": "gh-cli", "source_repo_basename": "cli"}, {"name": "react"}]
        assert mod.compute_terms(skills, ["react", "gh-cli"]) == [
            {"name": "gh-cli", "aliases": ["gh"]}, {"name": "react", "aliases": []}]

    def test_a_repeated_name_keeps_its_first_entry_and_odd_aliases_are_skipped(self) -> None:
        skills = [
            {"name": "vite", "source_repo_basename": 7, "source_root_basename": "  "},
            {"name": "vite", "source_repo_basename": "vitejs"},
            {"name": "yjs"},
        ]
        assert mod.compute_terms(skills) == [{"name": "vite", "aliases": []}, {"name": "yjs", "aliases": []}]

    def test_no_skills_gives_an_empty_list(self) -> None:
        assert mod.compute_terms([]) == []

    def test_cli_writes_and_prints_the_terms_of_an_enumerate_result(self, tmp_path: Path) -> None:
        root = tmp_path / "skills"
        _make_skill(root, "oms-cognee", metadata={
            "name": "oms-cognee", "exports": ["add"], "source_repo": "https://github.com/topoteretes/cognee.git",
            "source_root": "cognee"})
        _make_skill(root, "react", metadata={"name": "react", "exports": ["useState"], "source_repo": "facebook/react"})
        _make_skill(root, "zod", metadata={"name": "zod", "exports": ["z"]})
        inventory = tmp_path / "skill-inventory.json"
        inventory.write_bytes(_run_cli("enumerate", str(root), "--reliability").stdout.encode("utf-8"))
        out = tmp_path / "skill-terms.json"
        result = _run_cli("terms", "--inventory", str(inventory), "-o", str(out))
        assert result.returncode == 0, result.stderr
        expected = [{"name": "oms-cognee", "aliases": ["cognee"]}, {"name": "react", "aliases": []},
                    {"name": "zod", "aliases": []}]
        assert json.loads(out.read_bytes().decode("utf-8")) == expected
        assert json.loads(result.stdout) == expected
        assert result.stderr == ""

    def test_cli_only_narrows_the_terms_to_the_skills_named(self, tmp_path: Path) -> None:
        inventory = _save_inventory(tmp_path, [
            {"name": "zod", "exports": []},
            {"name": "gh-cli", "exports": [], "source_repo": "https://github.com/cli/cli",
             "source_repo_basename": "cli", "source_root_basename": "cli"},
            {"name": "oms-cognee", "exports": [], "source_repo_basename": "cognee"}])
        out = tmp_path / "skill-terms.json"
        result = _run_cli("terms", "--inventory", str(inventory), "--only", " oms-cognee , gh-cli,,", "-o", str(out))
        assert result.returncode == 0, result.stderr
        expected = [{"name": "gh-cli", "aliases": ["gh"]}, {"name": "oms-cognee", "aliases": ["cognee"]}]
        assert json.loads(out.read_bytes().decode("utf-8")) == expected == json.loads(result.stdout)

    @pytest.mark.parametrize("only, needle", [(" , ", "--only names no skill"),
                                              ("zod,nope,gone,nope", "nope, gone")], ids=["empty", "unknown"])
    def test_cli_an_only_list_it_cannot_honor_exits_1_and_writes_nothing(
        self, tmp_path: Path, only: str, needle: str
    ) -> None:
        inventory = _save_inventory(tmp_path, [{"name": "zod", "exports": []}])
        out = tmp_path / "skill-terms.json"
        result = _run_cli("terms", "--inventory", str(inventory), "--only", only, "-o", str(out))
        assert result.returncode == 1 and result.stdout == ""
        [line] = result.stderr.splitlines()
        assert line.startswith("error: --only ") and needle in line, line
        assert not out.exists()

    def test_cli_an_empty_inventory_writes_an_empty_list(self, tmp_path: Path) -> None:
        inventory = _save_inventory(tmp_path, [])
        out = tmp_path / "skill-terms.json"
        result = _run_cli("terms", "--inventory", str(inventory), "-o", str(out))
        assert result.returncode == 0, result.stderr
        assert json.loads(out.read_bytes().decode("utf-8")) == [] and json.loads(result.stdout) == []

    @pytest.mark.parametrize(
        "content, needle",
        [
            (None, "skill-inventory.json"),
            (b"{not json", "not JSON"),
            (b"\xff\xfe{}", "not UTF-8"),
            (b"{}", "no `skills` list"),
            (b"[]", "no `skills` list"),
            (b'{"skills": {"name": "zod"}}', "no `skills` list"),
            (b'{"skills": [{"name": "zod"}, {"exports": []}]}', "skills[1] has no `name`"),
            (b'{"skills": [{"name": "  "}]}', "skills[0] has no `name`"),
            (b'{"skills": ["zod"]}', "skills[0] has no `name`"),
        ],
        ids=["missing", "not-json", "not-utf8", "empty-object", "array", "skills-not-a-list", "nameless",
             "blank-name", "string-entry"],
    )
    def test_cli_an_inventory_it_cannot_read_exits_1_and_writes_nothing(
        self, tmp_path: Path, content: bytes | None, needle: str
    ) -> None:
        inventory = tmp_path / "skill-inventory.json"
        if content is not None:
            inventory.write_bytes(content)
        out = tmp_path / "skill-terms.json"
        result = _run_cli("terms", "--inventory", str(inventory), "-o", str(out))
        assert result.returncode == 1 and result.stdout == ""
        [line] = result.stderr.splitlines()
        assert line.startswith("error: --inventory ") and str(inventory) in line and needle in line, line
        assert not out.exists()

    @pytest.mark.parametrize("target", ["missing-folder", "a-folder"])
    def test_cli_an_output_it_cannot_write_exits_1_and_writes_nothing(self, tmp_path: Path, target: str) -> None:
        inventory = _save_inventory(tmp_path, [{"name": "zod", "exports": []}])
        if target == "a-folder":
            out = tmp_path / "skill-terms.json"
            out.mkdir()
        else:
            out = tmp_path / "missing" / "skill-terms.json"
        before = sorted(p.name for p in tmp_path.iterdir())
        result = _run_cli("terms", "--inventory", str(inventory), "-o", str(out))
        assert result.returncode == 1 and result.stdout == ""
        [line] = result.stderr.splitlines()
        assert line.startswith("error: -o ") and str(out) in line, line
        assert sorted(p.name for p in tmp_path.iterdir()) == before, "no file and no temporary file is left"
        assert not out.is_file()

    # The words only --skill-docs holds back.
    SKILL_WORDS = ("ast-grep", "bytes", "components", "form", "http", "json", "primitives", "qmd", "query", "router",
                   "skills", "store", "table", "text", "tools", "ui")

    @pytest.mark.parametrize("word", SKILL_WORDS)
    def test_a_word_skills_write_plainly_is_an_alias_of_a_document_only(self, word: str) -> None:
        """A skill's docs write these words as plain words, so for them no such repository name stands for one
        skill. The terms a document is read with keep it, so no verdict of a step that reads one moves."""
        skills = [{"name": "acme", "source_repo_basename": word.upper(), "source_root_basename": word}]
        assert mod.compute_terms(skills) == [{"name": "acme", "aliases": [word.upper()]}]
        assert mod.compute_terms(skills, skill_docs=True) == [{"name": "acme", "aliases": []}]

    def test_the_skill_docs_list_adds_to_the_generic_one(self) -> None:
        assert mod.SKILL_DOC_WORDS - mod.GENERIC_ALIASES == set(self.SKILL_WORDS)
        assert mod.GENERIC_ALIASES < mod.SKILL_DOC_WORDS
        skills = [{"name": "nx-kit", "source_repo_basename": "nx", "source_root_basename": "core"}]
        assert mod.compute_terms(skills, skill_docs=True) == [{"name": "nx-kit", "aliases": ["nx"]}]

    def test_a_name_that_ends_in_such_a_word_is_found_in_full(self) -> None:
        """`query` is held back, so "TanStack Query" and "shadcn/ui" are found by the name written out."""
        skills = [
            {"name": "tanstack-query", "source_repo_basename": "query", "source_root_basename": "query"},
            {"name": "Shadcn-UI", "source_repo_basename": "ui"},
            {"name": "acme-data-table", "source_repo_basename": "acme"},
            {"name": "gh-cli", "source_repo_basename": "cli"},
            {"name": "ast-grep-mcp", "source_repo_basename": "ast-grep-mcp"},
            {"name": "query"},
            {"name": "-ui"},
            {"name": " -ui"},
        ]
        assert mod.compute_terms(skills, skill_docs=True) == [
            {"name": "tanstack-query", "aliases": ["tanstack query", "tanstack/query"]},
            {"name": "Shadcn-UI", "aliases": ["Shadcn UI", "Shadcn/UI"]},
            {"name": "acme-data-table", "aliases": ["acme", "acme data table", "acme-data/table"]},
            {"name": "gh-cli", "aliases": ["gh", "gh cli", "gh/cli"]},
            {"name": "ast-grep-mcp", "aliases": []},
            {"name": "query", "aliases": []},
            {"name": "-ui", "aliases": []},
            {"name": " -ui", "aliases": []},
        ]

    def test_the_two_spellings_follow_the_rules_of_an_alias(self) -> None:
        """Neither another skill's name nor an alias the skill already has is added a second time."""
        skills = [{"name": "acme-ui", "source_repo_basename": "Acme UI"}, {"name": "acme/ui"}]
        assert mod.compute_terms(skills, skill_docs=True) == [
            {"name": "acme-ui", "aliases": ["Acme UI"]}, {"name": "acme/ui", "aliases": []}]

    def test_a_skill_named_like_a_held_back_word_keeps_its_name(self) -> None:
        """The longer list holds back aliases only, as the shorter one does."""
        skills = [{"name": "query", "source_repo_basename": "query"}, {"name": "qmd", "source_repo_basename": "qmd"},
                  {"name": "tanstack-query", "source_repo_basename": "query"}]
        assert mod.compute_terms(skills, skill_docs=True) == [
            {"name": "query", "aliases": []}, {"name": "qmd", "aliases": []},
            {"name": "tanstack-query", "aliases": ["tanstack query", "tanstack/query"]}]

    def test_two_skills_of_one_repository_share_its_alias(self) -> None:
        skills = [{"name": "babel-core", "source_repo_basename": "babel", "source_root_basename": "babel-core"},
                  {"name": "babel-traverse", "source_repo_basename": "babel"}]
        shared = [{"name": "babel-core", "aliases": ["babel", "babel core", "babel/core"]},
                  {"name": "babel-traverse", "aliases": ["babel"]}]
        assert mod.compute_terms(skills, skill_docs=True) == shared
        assert mod.compute_terms(skills, ["babel-traverse"], skill_docs=True) == shared[1:]

    @pytest.mark.parametrize("skills, only, expected", [
        ([{"name": "tanstack-query", "source_repo_basename": "query", "source_root_basename": "query"},
          {"name": "shadcn-ui", "source_repo_basename": "ui"}, {"name": "zod"}], None,
         [("tanstack-query", ["query"]), ("shadcn-ui", ["ui"]), ("zod", [])]),
        ([{"name": "qmd-cli", "source_repo_basename": "qmd"}, {"name": "ast-grep-cli"},
          {"name": "gh-cli", "source_repo_basename": "cli"}], None,
         [("qmd-cli", ["qmd"]), ("ast-grep-cli", ["ast-grep"]), ("gh-cli", ["gh"])]),
        ([{"name": "json-tools", "source_repo_basename": "tools", "source_root_basename": "packages/json"},
          {"name": "json", "source_repo_basename": "json"}, {"name": "Text-UI", "source_repo_basename": "Text"}],
         "Text-UI,json-tools", [("json-tools", ["tools", "packages/json"]), ("Text-UI", ["Text"])]),
        ([], None, []),
    ], ids=["libraries", "cli-tools", "only", "empty"])
    def test_cli_without_skill_docs_writes_the_same_bytes_as_before(
        self, tmp_path: Path, skills: list, only: str | None, expected: list
    ) -> None:
        """The terms every step that reads a document takes: held to the byte, on more than one inventory."""
        inventory = _save_inventory(tmp_path, skills)
        out = tmp_path / "skill-terms.json"
        result = _run_cli("terms", "--inventory", str(inventory), "-o", str(out),
                          *(["--only", only] if only else []))
        assert (result.returncode, result.stderr) == (0, "")
        entries = []
        for name, aliases in expected:
            listed = "[\n" + ",\n".join(f'      "{alias}"' for alias in aliases) + "\n    ]" if aliases else "[]"
            entries.append(f'  {{\n    "name": "{name}",\n    "aliases": {listed}\n  }}')
        text = "[\n" + ",\n".join(entries) + "\n]\n" if entries else "[]\n"
        assert out.read_bytes() == text.encode("utf-8")
        assert result.stdout == text

    def test_cli_skill_docs_writes_and_prints_its_terms(self, tmp_path: Path) -> None:
        inventory = _save_inventory(tmp_path, [{"name": "shadcn-ui", "source_repo_basename": "ui"},
                                               {"name": "qmd-cli", "source_repo_basename": "qmd"}])
        out = tmp_path / "skill-terms.json"
        result = _run_cli("terms", "--skill-docs", "--inventory", str(inventory), "--only", "shadcn-ui", "-o", str(out))
        assert (result.returncode, result.stderr) == (0, "")
        expected = [{"name": "shadcn-ui", "aliases": ["shadcn ui", "shadcn/ui"]}]
        assert json.loads(out.read_bytes().decode("utf-8")) == expected == json.loads(result.stdout)

    def test_cli_needs_both_the_inventory_and_the_output(self) -> None:
        for argv in (["terms", "--inventory", "inv.json"], ["terms", "-o", "out.json"]):
            with pytest.raises(SystemExit) as excinfo:
                mod._build_parser().parse_args(argv)
            assert excinfo.value.code == 2
