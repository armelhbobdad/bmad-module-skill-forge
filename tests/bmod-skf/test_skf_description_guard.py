#!/usr/bin/env python3
"""Tests for skf-description-guard.py.

Covers:
  - capture: happy path, missing file, no frontmatter, missing description
  - classify_divergence: identical, whitespace-only, replaced, truncated, deleted
  - restore_description: inline/quoted/block-scalar shapes; key order preserved
  - empty/whitespace-only captured value is refused, never written (#474)
  - CLI integration via subprocess for capture and verify-restore
  - calling-step prose: both steps bind the helper from the module root and
    state the restore and empty-snapshot record rules themselves
  - verify-restore --captured-file: reads the snapshot from capture's saved
    output or a metadata.json, and refuses a file it cannot read, one with no
    string description, an empty description, or both snapshot flags at once
  - quick-skill step 5 (#609): `skill-check --fix` runs between capture and
    verify-restore, a `--fix` rewrite is restored to the approved description
    that metadata.json holds, and a missing helper skips `--fix`; the step
    stages the snapshot in its run folder and passes it by file, so its
    calls, run through bash, keep a description that holds quotes, backticks
    and `$`, and an empty capture falls back to metadata.json
  - quick-skill step 5 (#901): the `hash` lines that open and close the
    block tell a `--fix` rewrite from an untouched SKILL.md, a rewrite the
    guard restored and a reflow it leaves alone included
  - create-skill validate §2 and §4 and update-skill write §7 (#951): each
    guard call stages the snapshot in the run folder and reads it back with
    `--captured-file`, so a description holding a double quote, backticks,
    `$(...)` and `$HOME` round-trips byte for byte and runs nothing, and no
    step file passes a description through a shell string
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import shlex
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest
import yaml


def _parse_frontmatter(text: str) -> dict:
    """Extract the frontmatter mapping from a SKILL.md text blob."""
    assert text.startswith("---\n"), "expected leading frontmatter fence"
    rest = text[4:]
    close = rest.find("\n---\n")
    assert close != -1, "expected closing frontmatter fence"
    return yaml.safe_load(rest[:close])


REPO_ROOT = Path(__file__).parents[2]
SCRIPT_PATH = REPO_ROOT / "skills" / "bmod-skf" / "scripts" / "skf-description-guard.py"

spec = importlib.util.spec_from_file_location("skf_description_guard", SCRIPT_PATH)
mod = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(mod)


# --------------------------------------------------------------------------
# Fixtures
# --------------------------------------------------------------------------


SAMPLE_DESC = "Compiles a verified agent skill from a brief and source code."


def _write_skill(tmp_path: Path, description: str, *, shape: str = "inline") -> Path:
    """Write a SKILL.md with given description in one of three frontmatter shapes."""
    if shape == "inline":
        fm = f"""---
name: my-skill
description: {description}
---

# My Skill

Body content.
"""
    elif shape == "quoted":
        fm = f'''---
name: my-skill
description: "{description}"
---

# My Skill

Body content.
'''
    elif shape == "block":
        fm = f"""---
name: my-skill
description: |
  {description}
---

# My Skill

Body content.
"""
    else:
        raise ValueError(shape)
    path = tmp_path / "SKILL.md"
    path.write_text(fm, encoding="utf-8")
    return path


# --------------------------------------------------------------------------
# read_description / capture
# --------------------------------------------------------------------------


class TestReadDescription:
    def test_inline_description(self, tmp_path: Path) -> None:
        skill = _write_skill(tmp_path, SAMPLE_DESC, shape="inline")
        desc, hash_ = mod.read_description(skill)
        assert desc == SAMPLE_DESC
        assert hash_.startswith("sha256:")
        assert len(hash_) == len("sha256:") + 64

    def test_quoted_description(self, tmp_path: Path) -> None:
        skill = _write_skill(tmp_path, SAMPLE_DESC, shape="quoted")
        desc, _ = mod.read_description(skill)
        assert desc == SAMPLE_DESC

    def test_block_description(self, tmp_path: Path) -> None:
        skill = _write_skill(tmp_path, SAMPLE_DESC, shape="block")
        desc, _ = mod.read_description(skill)
        # block scalar preserves a trailing newline by default
        assert desc.strip() == SAMPLE_DESC

    def test_no_frontmatter_raises(self, tmp_path: Path) -> None:
        skill = tmp_path / "SKILL.md"
        skill.write_text("# My Skill\n\nNo frontmatter here.\n", encoding="utf-8")
        with pytest.raises(ValueError, match="no frontmatter"):
            mod.read_description(skill)

    def test_missing_description_raises(self, tmp_path: Path) -> None:
        skill = tmp_path / "SKILL.md"
        skill.write_text("---\nname: foo\n---\n\nBody\n", encoding="utf-8")
        with pytest.raises(ValueError, match="no `description`"):
            mod.read_description(skill)

    def test_malformed_yaml_raises(self, tmp_path: Path) -> None:
        skill = tmp_path / "SKILL.md"
        skill.write_text("---\nname: : :\n---\nBody\n", encoding="utf-8")
        with pytest.raises(ValueError, match="not valid YAML"):
            mod.read_description(skill)


# --------------------------------------------------------------------------
# classify_divergence
# --------------------------------------------------------------------------


class TestClassifyDivergence:
    def test_byte_identical(self) -> None:
        assert mod.classify_divergence("hello world", "hello world") == "none"

    def test_whitespace_only_trailing_newline(self) -> None:
        assert mod.classify_divergence("hello world", "hello world\n") == "whitespace-only"

    def test_whitespace_only_collapsed_runs(self) -> None:
        assert mod.classify_divergence("hello  world", "hello world") == "whitespace-only"

    def test_whitespace_only_trim(self) -> None:
        assert mod.classify_divergence("hello world", "  hello world  ") == "whitespace-only"

    def test_replaced(self) -> None:
        assert mod.classify_divergence("hello world", "goodbye world") == "replaced"

    def test_truncated(self) -> None:
        assert mod.classify_divergence("hello world today", "hello world") == "truncated"

    def test_truncated_single_word(self) -> None:
        assert mod.classify_divergence("hello world", "hello") == "truncated"

    def test_deleted(self) -> None:
        assert mod.classify_divergence("hello world", "") == "deleted"
        assert mod.classify_divergence("hello world", "   \t  ") == "deleted"

    def test_angle_bracket_reintroduction_is_replaced(self) -> None:
        # post-tool description re-introduces an angle-bracket token —
        # token-stream comparison sees a different word
        captured = "Use when running tests"
        current = "Use when running tests <component>"
        assert mod.classify_divergence(captured, current) == "replaced"

    def test_is_diverged_true_for_real_changes(self) -> None:
        assert mod.is_diverged("replaced") is True
        assert mod.is_diverged("truncated") is True
        assert mod.is_diverged("deleted") is True

    def test_is_diverged_false_for_non_changes(self) -> None:
        assert mod.is_diverged("none") is False
        assert mod.is_diverged("whitespace-only") is False


# --------------------------------------------------------------------------
# restore_description
# --------------------------------------------------------------------------


class TestRestoreDescription:
    def test_restore_inline_preserves_other_keys(self, tmp_path: Path) -> None:
        skill = tmp_path / "SKILL.md"
        skill.write_text(
            """---
name: my-skill
description: tool-rewritten short version
version: 1.2.3
---

# Body
""",
            encoding="utf-8",
        )
        mod.restore_description(skill, "the authoritative original description")
        text = skill.read_text(encoding="utf-8")
        fm = _parse_frontmatter(text)
        # frontmatter parses as valid YAML with all expected keys
        assert fm["name"] == "my-skill"
        assert fm["description"] == "the authoritative original description"
        assert fm["version"] == "1.2.3"
        # key order preserved (name → description → version)
        assert list(fm.keys()) == ["name", "description", "version"]
        # body untouched
        assert "# Body" in text

    def test_restore_quoted(self, tmp_path: Path) -> None:
        skill = _write_skill(tmp_path, "tool wrote this", shape="quoted")
        mod.restore_description(skill, "original")
        fm = _parse_frontmatter(skill.read_text(encoding="utf-8"))
        assert fm["description"] == "original"

    def test_restore_block_scalar_collapses_to_inline(self, tmp_path: Path) -> None:
        skill = _write_skill(tmp_path, "tool wrote this", shape="block")
        mod.restore_description(skill, "original")
        text = skill.read_text(encoding="utf-8")
        fm = _parse_frontmatter(text)
        assert fm["description"] == "original"
        # the prior block-scalar shape (`description: |` with continuation lines)
        # MUST NOT survive — its leftover continuation block was the original
        # failure mode this fix targets
        assert "description: |" not in text
        assert "description: >" not in text

    def test_restore_escapes_embedded_quotes(self, tmp_path: Path) -> None:
        skill = _write_skill(tmp_path, "x", shape="inline")
        mod.restore_description(skill, 'has "double" quotes and \\ backslash')
        fm = _parse_frontmatter(skill.read_text(encoding="utf-8"))
        # round-trip through YAML emit/parse preserves the value verbatim,
        # regardless of which quoting style safe_dump chose
        assert fm["description"] == 'has "double" quotes and \\ backslash'

    def test_restore_atomic_no_partial_file(self, tmp_path: Path) -> None:
        # after restore, no .skf-guard.tmp files remain in the directory
        skill = _write_skill(tmp_path, "tool wrote this", shape="inline")
        mod.restore_description(skill, "original")
        leftover = [p for p in tmp_path.iterdir() if ".skf-guard.tmp" in p.name]
        assert leftover == []

    def test_restore_roundtrip_via_read(self, tmp_path: Path) -> None:
        skill = _write_skill(tmp_path, "tool wrote this", shape="inline")
        mod.restore_description(skill, "the original")
        desc, _ = mod.read_description(skill)
        assert desc == "the original"

    def test_restore_block_scalar_with_keys_after(self, tmp_path: Path) -> None:
        """Regression: folded `>` description followed by sibling keys.

        The previous line-rewrite implementation could leave continuation
        lines on disk in certain layouts, producing invalid YAML where the
        new inline `description:` was followed by orphan indented text.
        With YAML round-trip, the output is always parseable.
        """
        skill = tmp_path / "SKILL.md"
        skill.write_text(
            """---
name: my-skill
description: >
  Tool-rewritten short
  version on multiple
  lines.
license: MIT
metadata:
  version: 1.2.3
---

# Body
""",
            encoding="utf-8",
        )
        mod.restore_description(skill, "the authoritative original")
        text = skill.read_text(encoding="utf-8")
        fm = _parse_frontmatter(text)
        assert fm["description"] == "the authoritative original"
        assert fm["name"] == "my-skill"
        assert fm["license"] == "MIT"
        assert fm["metadata"] == {"version": "1.2.3"}

    def test_restore_does_not_touch_nested_description_key(self, tmp_path: Path) -> None:
        """Regression: a `description:` inside a nested mapping must not
        be mistaken for the top-level field, and must be left untouched.
        """
        skill = tmp_path / "SKILL.md"
        skill.write_text(
            """---
metadata:
  description: nested — must not be touched
name: my-skill
description: top-level tool-rewritten
---

# Body
""",
            encoding="utf-8",
        )
        mod.restore_description(skill, "top-level original")
        fm = _parse_frontmatter(skill.read_text(encoding="utf-8"))
        assert fm["description"] == "top-level original"
        assert fm["metadata"]["description"] == "nested — must not be touched"

    def test_restore_when_only_nested_description_exists_raises(
        self, tmp_path: Path
    ) -> None:
        """Regression: if the top-level frontmatter has no `description`
        field (only a nested one), restore must fail loudly rather than
        silently rewriting the nested key.
        """
        skill = tmp_path / "SKILL.md"
        skill.write_text(
            """---
name: my-skill
related:
  description: nested only
---

# Body
""",
            encoding="utf-8",
        )
        with pytest.raises(ValueError, match="no `description`"):
            mod.restore_description(skill, "should not be written anywhere")

    @pytest.mark.parametrize("captured", ["", "   ", "\n\t "])
    def test_restore_refuses_empty_captured(self, tmp_path: Path, captured: str) -> None:
        """Regression (#474): no code path may write an empty description —
        library callers are refused at the same boundary as the CLI."""
        skill = _write_skill(tmp_path, SAMPLE_DESC, shape="inline")
        before = skill.read_bytes()
        with pytest.raises(ValueError, match="empty"):
            mod.restore_description(skill, captured)
        assert skill.read_bytes() == before
        leftover = [p for p in tmp_path.iterdir() if ".skf-guard.tmp" in p.name]
        assert leftover == []


# --------------------------------------------------------------------------
# CLI integration
# --------------------------------------------------------------------------


def _run_cli(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SCRIPT_PATH), *args],
        capture_output=True,
        text=True,
        check=False,
    )


class TestCli:
    def test_capture_emits_json(self, tmp_path: Path) -> None:
        skill = _write_skill(tmp_path, SAMPLE_DESC, shape="inline")
        result = _run_cli("capture", str(skill))
        assert result.returncode == 0, result.stderr
        payload = json.loads(result.stdout)
        assert payload["description"] == SAMPLE_DESC
        assert payload["schema_hash"].startswith("sha256:")

    def test_capture_missing_file_exits_1(self, tmp_path: Path) -> None:
        result = _run_cli("capture", str(tmp_path / "missing.md"))
        assert result.returncode == 1
        assert "file not found" in result.stderr

    def test_verify_restore_no_divergence(self, tmp_path: Path) -> None:
        skill = _write_skill(tmp_path, SAMPLE_DESC, shape="inline")
        result = _run_cli(
            "verify-restore", str(skill), "--captured-description", SAMPLE_DESC
        )
        assert result.returncode == 0, result.stderr
        payload = json.loads(result.stdout)
        assert payload["diverged"] is False
        assert payload["restored"] is False
        assert payload["diff_kind"] == "none"

    def test_verify_restore_whitespace_only_no_restore(self, tmp_path: Path) -> None:
        # disk has trailing whitespace, captured doesn't — token streams match
        skill = _write_skill(tmp_path, SAMPLE_DESC + "  ", shape="quoted")
        result = _run_cli(
            "verify-restore", str(skill), "--captured-description", SAMPLE_DESC
        )
        assert result.returncode == 0, result.stderr
        payload = json.loads(result.stdout)
        assert payload["diverged"] is False
        assert payload["diff_kind"] == "whitespace-only"

    def test_verify_restore_replaced_restores(self, tmp_path: Path) -> None:
        # disk has tool-rewritten short version; captured is the real one
        skill = _write_skill(tmp_path, "tool short version", shape="inline")
        result = _run_cli(
            "verify-restore", str(skill), "--captured-description", SAMPLE_DESC
        )
        assert result.returncode == 0, result.stderr
        payload = json.loads(result.stdout)
        assert payload["diverged"] is True
        assert payload["restored"] is True
        assert payload["diff_kind"] == "replaced"
        # file now has the captured description
        text = skill.read_text(encoding="utf-8")
        assert SAMPLE_DESC in text

    def test_verify_restore_truncated_restores(self, tmp_path: Path) -> None:
        # disk has a truncated version of the captured description
        skill = _write_skill(tmp_path, "Compiles a verified agent skill", shape="inline")
        result = _run_cli(
            "verify-restore", str(skill), "--captured-description", SAMPLE_DESC
        )
        assert result.returncode == 0, result.stderr
        payload = json.loads(result.stdout)
        assert payload["diff_kind"] == "truncated"
        assert payload["restored"] is True

    def test_verify_restore_missing_arg_exits_2(self, tmp_path: Path) -> None:
        # argparse missing-required-arg exits 2 by convention
        skill = _write_skill(tmp_path, SAMPLE_DESC, shape="inline")
        result = _run_cli("verify-restore", str(skill))
        assert result.returncode == 2
        assert "captured-description" in result.stderr

    @pytest.mark.parametrize("captured", ["", "   \t "])
    def test_verify_restore_empty_captured_exits_1_and_leaves_file(
        self, tmp_path: Path, captured: str
    ) -> None:
        """Regression (#474): `verify-restore --captured-description ""` used to
        report {"diverged": true, "restored": true, "diff_kind": "replaced"} and
        write `description: ''`, destroying the field the guard exists to protect.
        """
        skill = _write_skill(tmp_path, SAMPLE_DESC, shape="inline")
        before = skill.read_bytes()
        result = _run_cli(
            "verify-restore", str(skill), "--captured-description", captured
        )
        assert result.returncode == 1
        assert result.stdout == ""
        assert "empty or whitespace-only" in result.stderr
        assert skill.read_bytes() == before
        desc, _ = mod.read_description(skill)
        assert desc == SAMPLE_DESC

    def test_verify_restore_reads_the_snapshot_from_a_file(self, tmp_path: Path) -> None:
        """A capture saved to a file, or a metadata.json, hands the snapshot over with no shell quoting."""
        tricky = 'Builds "agents" with `$HOME` and it\'s fine.'
        for name, payload in (("guard.json", {"description": tricky, "schema_hash": "sha256:0"}),
                              ("metadata.json", {"name": "zod", "description": tricky, "version": "1.0.0"})):
            skill = _write_skill(tmp_path, "tool short version", shape="inline")
            snapshot = tmp_path / name
            snapshot.write_text(json.dumps(payload), encoding="utf-8")
            result = _run_cli("verify-restore", str(skill), "--captured-file", str(snapshot))
            assert result.returncode == 0, result.stderr
            assert json.loads(result.stdout)["restored"] is True, name
            assert mod.read_description(skill)[0] == tricky, name

    @pytest.mark.parametrize("content", [
        pytest.param(None, id="missing-file"),
        pytest.param("", id="empty-file"),
        pytest.param("not json", id="not-json"),
        pytest.param('["a list"]', id="not-an-object"),
        pytest.param('{"schema_hash": "sha256:0"}', id="no-description"),
        pytest.param('{"description": 7}', id="description-not-a-string"),
        pytest.param('{"description": "  "}', id="empty-description"),
    ])
    def test_verify_restore_refuses_an_unusable_snapshot_file(self, tmp_path: Path, content: str | None) -> None:
        skill = _write_skill(tmp_path, SAMPLE_DESC, shape="inline")
        before = skill.read_bytes()
        snapshot = tmp_path / "guard.json"
        if content is not None:
            snapshot.write_text(content, encoding="utf-8")
        result = _run_cli("verify-restore", str(skill), "--captured-file", str(snapshot))
        assert result.returncode == 1, result.stderr
        assert result.stdout == ""
        assert skill.read_bytes() == before

    def test_verify_restore_takes_one_snapshot_flag(self, tmp_path: Path) -> None:
        skill = _write_skill(tmp_path, SAMPLE_DESC, shape="inline")
        snapshot = tmp_path / "guard.json"
        snapshot.write_text(json.dumps({"description": SAMPLE_DESC}), encoding="utf-8")
        result = _run_cli("verify-restore", str(skill), "--captured-description", SAMPLE_DESC,
                          "--captured-file", str(snapshot))
        assert result.returncode == 2
        assert "not allowed with" in result.stderr

    def test_verify_restore_empty_captured_refused_before_file_checks(
        self, tmp_path: Path
    ) -> None:
        # the argument is validated before any file I/O, so the empty-capture
        # refusal is what a caller sees even when the path is wrong
        result = _run_cli(
            "verify-restore", str(tmp_path / "missing.md"), "--captured-description", ""
        )
        assert result.returncode == 1
        assert "empty or whitespace-only" in result.stderr


# --------------------------------------------------------------------------
# Calling-step prose: the protocol resolves in an installed project, and each
# step states the guard rules its evidence-report populator depends on
# --------------------------------------------------------------------------

PROTOCOL_MD = REPO_ROOT / "skills" / "bmod-skf" / "scripts" / "shared" / "references" / "description-guard-protocol.md"
# (step file, first heading after §0, evidence-report section, description kind)
# How §0 says `capture` stages the description in the run folder (#951), and which copy the
# empty-snapshot rule re-runs with: create-skill's step 7 promotes the staged file, so it
# keeps no in-context copy of SKILL.md, only of the description compile sanitized.
CAPTURE_PHRASES = {
    "create-skill": ("Each `capture` writes the description it reads from the staged `<staging-skill-dir>/SKILL.md`, "
                     "just before the tool that may rewrite it, to `{run_dir}/description-guard.json`, and each "
                     "`verify-restore` reads it there with `--captured-file`, so the description never passes "
                     "through a shell string. Bind `{guarded_description}` ← that file's `description`."),
    "update-skill": ("Each `capture`, run while the in-context SKILL.md copy matches the file on disk, writes the "
                     "description it reads from `{skill_package}/SKILL.md` to `{run_dir}/description-guard.json`, "
                     "and each `verify-restore` reads it there with `--captured-file`, so the description never "
                     "passes through a shell string. Bind `{guarded_description}` ← that file's `description`."),
}
SNAPSHOT_PHRASES = {
    "create-skill": ("If the description compile §2a sanitized is still in context (an in-context copy of the "
                     "description, not of the file), re-run `verify-restore` with that value:"),
    "update-skill": ("If the merged description is still in context (the in-context SKILL.md copy), "
                     "re-run `verify-restore` with that value:"),
}
# The re-run writes the in-context value to the same file, never through a shell string, and runs once.
SNAPSHOT_REWRITE = ("re-run `verify-restore` with that value: write `{\"description\": <that value as a JSON string>}` "
                    "to `{run_dir}/description-guard.json` with a file write, never `echo` (the value can hold "
                    "quotes, `$` or backticks), and run the same `verify-restore` line again, once.")

GUARD_STEPS = {
    "create-skill": (
        REPO_ROOT / "skills" / "skf-create-skill" / "references" / "validate.md",
        "### 1. SKF Skill Check",
        "§8",
        "compiled",
    ),
    "update-skill": (
        REPO_ROOT / "skills" / "skf-update-skill" / "references" / "verify-publish.md",
        "**Description Guard population**",
        "write.md §4",
        "merged",
    ),
}
# (start, end) of each step's Description Guard evidence-report populator
POPULATORS = {
    "create-skill": ("**Description Guard population:**", "### 9. Auto-Proceed"),
    "update-skill": ("**Description Guard population**", "### 6. Provenance Completeness"),
}

def _read(path: Path) -> str:
    assert path.is_file(), f"missing {path}"
    return path.read_text(encoding="utf-8")


def _slice(text: str, start: str, end: str) -> str:
    assert text.count(start) == 1, f"expected exactly one {start!r}"
    head = text.index(start)
    assert end in text[head:], f"expected {end!r} after {start!r}"
    body = text[head : text.index(end, head)]
    assert body.strip(), f"empty slice after {start!r}"
    return body


def _step_frontmatter(text: str) -> str:
    assert text.startswith("---\n"), "expected leading frontmatter fence"
    return text[4 : text.index("\n---\n", 4) + 1]


def _section0(path: Path, end: str) -> str:
    return _slice(_read(path), "### 0. Description Guard Protocol", end)


@pytest.mark.parametrize("step", sorted(GUARD_STEPS))
class TestGuardStepProse:
    def test_section0_loads_no_protocol_file(self, step: str) -> None:
        # §0 states every rule the step acts on and the helper runs the
        # phases, so neither the frontmatter nor §0 loads the prose protocol
        # (BMad Builder leanness-5, #600).
        path, end, _, _ = GUARD_STEPS[step]
        assert "descriptionGuardProtocol" not in _step_frontmatter(_read(path))
        section = _section0(path, end)
        assert "descriptionGuardProtocol" not in section
        assert "description-guard-protocol.md" not in section
        assert "any future tool invocation" not in section
        assert "The deterministic phases are executed via `{descriptionGuardHelper}`:" in section
        assert "HALT" not in section

    def test_section0_binds_the_helper_outputs(self, step: str) -> None:
        path, end, report, _ = GUARD_STEPS[step]
        section = _section0(path, end)
        for phrase in (
            CAPTURE_PHRASES[step],
            "Bind `{guard_restored}` ← `restored` and `{guard_diff_kind}` ← `diff_kind` "
            "from each `verify-restore`.",
            "When `{guard_restored}` is true, set the in-context `description` to "
            "`{guarded_description}`",
            "record `description_guard_restored: true` with the tool name and "
            "`description_guard_diff_kind: {guard_diff_kind}` in workflow context for the "
            f"evidence report ({report}).",
            "A later `verify-restore` that exits 0 with `{guard_restored}` false leaves "
            "those records in place.",
            "so the description never passes through a shell string",
        ):
            assert phrase in section, phrase
        assert "--captured-description" not in section
        # The per-call flag must not share a name with the record the
        # populator reads, or a later clean call would overwrite a restore.
        text = _read(path)
        assert "`{description_guard_restored}`" not in text
        assert "`{description_guard_diff_kind}`" not in text

    def test_section0_states_the_empty_snapshot_rule(self, step: str) -> None:
        path, end, report, _ = GUARD_STEPS[step]
        section = _section0(path, end)
        rule = _slice(section, "**Empty-snapshot rule.**", "\n")
        for phrase in (
            "`verify-restore` refuses an empty or whitespace-only description in "
            "`{run_dir}/description-guard.json`, and a file it cannot read (exit 1, file untouched).",
            "Never re-run it with the empty value",
            SNAPSHOT_PHRASES[step],
            SNAPSHOT_REWRITE,
            "Otherwise, or when that re-run exits 1 too, record `description_guard_restored: false` and "
            "`description_guard_refused: empty-capture` with the tool name",
            f"the evidence report ({report}) renders that as a fired guard, not as a clean run.",
        ):
            assert phrase in rule, phrase

    def test_populator_reads_the_section0_records(self, step: str) -> None:
        path, _, _, _ = GUARD_STEPS[step]
        text = _read(path)
        populator = _slice(text, *POPULATORS[step])
        assert "(§0's empty-snapshot rule" in populator
        assert "based on the recorded `description_guard_diff_kind`" in populator
        assert "the protocol's empty-snapshot rule" not in text
        assert "the §0 protocol's empty-snapshot rule" not in text


def test_protocol_commands_use_the_caller_resolved_helpers() -> None:
    text = _read(PROTOCOL_MD)
    assert "{project-root}/skills/" not in text
    assert "`skills/bmod-skf/scripts/skf-description-guard.py`" not in text
    guard = _slice(text, "## The Four-Phase Guard", "## Why Token-Stream Comparison")
    assert guard.count("uv run {descriptionGuardHelper} \\\n") == 2
    # #951: both examples stage the snapshot in the run folder, as every calling step does
    assert "uv run {descriptionGuardHelper} \\\n    capture \"<skill-md-path>\" > \"<run-folder>/description-guard.json\"\n" in guard
    assert ("uv run {descriptionGuardHelper} \\\n    verify-restore \"<skill-md-path>\" \\\n"
            "    --captured-file \"<run-folder>/description-guard.json\"\n") in guard
    fenced = "".join(block.split("```", 1)[0] for block in guard.split("```bash\n")[1:])
    assert "--captured-description" not in fenced and "{guarded_description}" not in fenced
    revalidate = _slice(text, "## Post-Restore Re-Validation (Optional)", "## Why This Protocol Is Centralized")
    assert 'uv run {frontmatterValidator} "<skill-md-path>"' in revalidate


def test_protocol_keeps_the_rules_the_steps_repeat() -> None:
    # Each calling step states the restore handling and the empty-snapshot
    # rule in its §0; the protocol must record the same keys and say so.
    text = _read(PROTOCOL_MD)
    verify = _slice(text, "### 3 + 4. Verify and Restore", "**Empty snapshot refusal.**")
    assert "Record `description_guard_restored: true` (with the tool name and the `diff_kind`)" in verify
    rule = _slice(text, "**Empty snapshot refusal.**", "## Why Token-Stream Comparison")
    assert "`description_guard_refused: empty-capture`" in rule
    assert "Never retry with the empty value" in rule
    # #951: the refusal names the run-folder file, and the re-run writes the value there, never via `echo`
    assert "the `description` in `<run-folder>/description-guard.json`, or an empty `--captured-description`" in rule
    assert "It does the same when it cannot read that file" in rule
    assert ("write it as `{\"description\": <that value as a JSON string>}` to the same file with a file write, "
            "never `echo`, and re-run `verify-restore` on it once.") in rule
    assert ("Otherwise, or when that re-run exits 1 too, record `description_guard_restored: false` and "
            "`description_guard_refused: empty-capture` (with the tool name)") in rule
    centralized = _slice(text, "## Why This Protocol Is Centralized", "## Calling Workflows")
    assert "also stated in the stage's §0" in centralized


def test_protocol_keeps_captured_description_only_as_the_no_file_alternative() -> None:
    """#951: `--captured-description` stays documented for a caller that holds no file and runs no shell,
    beside the warning that a shell string must never carry a description."""
    text = _read(PROTOCOL_MD)
    verify = _slice(text, "### 3 + 4. Verify and Restore", "The script:")
    assert "Every calling step passes the file, so the description never passes through a shell string." in verify
    (alternative,) = [line for line in verify.splitlines() if line.startswith("The alternative, ")]
    for phrase in ("The alternative, `--captured-description <value>`, is for a caller that holds no file and runs "
                   "the helper with an argument list, without a shell.",
                   "A shell string must never carry a description: inside double quotes the shell runs backticks "
                   "and `$(...)`, expands `$name`, and a `\"` ends the argument or drops out of it"):
        assert phrase in alternative, phrase
    capture = _slice(text, "### 1. Capture", "### 2. Execute")
    assert "never into a shell string" in capture
    assert "Stash the `description` value" not in capture

# --------------------------------------------------------------------------
# sanitize (create-skill step 6 §6)
# --------------------------------------------------------------------------


class TestSanitize:
    def test_substitution_matches_compile_2a(self) -> None:
        assert mod.sanitize_angle_brackets("Meta<typeof X> and <b>x</b>") == ("Meta{typeof X} and {b}x{/b}", 6)
        assert mod.sanitize_angle_brackets("clean") == ("clean", 0)

    def test_cli_rewrites_only_the_description(self, tmp_path: Path) -> None:
        skill = tmp_path / "SKILL.md"
        skill.write_bytes(
            b'---\nname: my-skill\ndescription: "Maps `Array<T>` for $HOME. Use when mapping."\nlicense: MIT\n'
            b"---\n\n# My Skill\n\nBody keeps <T> as is.\n"
        )
        result = _run_cli("sanitize", str(skill))
        assert result.returncode == 0, result.stderr
        payload = json.loads(result.stdout)
        assert payload == {"substitutions": 2, "sanitized": True,
                           "description": "Maps `Array{T}` for $HOME. Use when mapping."}
        raw = skill.read_bytes()
        assert b"\r\n" not in raw
        text = raw.decode("utf-8")
        fm = _parse_frontmatter(text)
        assert fm == {"name": "my-skill", "description": payload["description"], "license": "MIT"}
        assert text.endswith("# My Skill\n\nBody keeps <T> as is.\n")

    def test_cli_leaves_a_clean_file_untouched(self, tmp_path: Path) -> None:
        skill = _write_skill(tmp_path, SAMPLE_DESC, shape="quoted")
        before = skill.read_bytes()
        result = _run_cli("sanitize", str(skill))
        assert result.returncode == 0
        assert json.loads(result.stdout) == {"substitutions": 0, "sanitized": False, "description": SAMPLE_DESC}
        assert skill.read_bytes() == before

    def test_cli_missing_file_is_a_user_error(self, tmp_path: Path) -> None:
        result = _run_cli("sanitize", str(tmp_path / "SKILL.md"))
        assert result.returncode == 1 and result.stdout == ""

    def test_restore_writes_lf_line_endings(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """Text mode would write CRLF on Windows; the writer must pass newline=""."""
        seen = {}
        real_fdopen = mod.os.fdopen

        def fdopen(fd, *args, **kwargs):
            seen.update(kwargs)
            return real_fdopen(fd, *args, **kwargs)

        monkeypatch.setattr(mod.os, "fdopen", fdopen)
        skill = _write_skill(tmp_path, "old value", shape="inline")
        mod.restore_description(skill, "new value")
        assert seen.get("newline") == ""


# --------------------------------------------------------------------------
# create-skill compile §2a (#1145): the guard's sanitize swaps and counts the
# description's angle brackets, never the model
# --------------------------------------------------------------------------

CS_COMPILE = REPO_ROOT / "skills" / "skf-create-skill" / "references" / "compile.md"
CS_SANITIZE_CALL = 'uv run {descriptionGuardHelper} sanitize "<staging-skill-dir>/SKILL.md"'


def _compile_2a() -> str:
    return _slice(_read(CS_COMPILE), "### 2a. Description Sanitization Pass", "### 3.")


def test_compile_2a_runs_the_guard_sanitize() -> None:
    section = _compile_2a()
    [fence] = re.findall(r"```bash\n(.*?)```", section, re.DOTALL)
    assert fence.strip() == CS_SANITIZE_CALL
    assert section.index("Write SKILL.md to `<staging-skill-dir>/SKILL.md` with the assembled `description`") < (
        section.index(CS_SANITIZE_CALL))
    assert ("Bind `{sanitized_description}` ← `description` (the value now on disk) and "
            "`description_sanitizations` ← `substitutions`") in section
    frontmatter = yaml.safe_load(_step_frontmatter(_read(CS_COMPILE)))
    assert frontmatter["descriptionGuardHelper"] == GUARD_HELPER
    assert ("`{descriptionGuardHelper}` is SKF's `skf-description-guard.py` helper under the module root. If it is "
            "missing, **HARD HALT** (exit code 3, `helper-missing`, phase `compile`): \"Cannot sanitize the skill "
            "description: skf-description-guard.py is missing. Ask the bmad skill to run `bmad setup skf` from the "
            "project root, then re-run create-skill.\"") in section
    exit2 = _slice(section, "- **Exit 2** (the rewrite failed):", "\n")
    assert "**HARD HALT** (exit code 4, `write-failed`, phase `compile`)" in exit2
    assert 'with `"path"` the staged `SKILL.md`' in exit2
    exit1 = _slice(section, "- **Exit 1** (the frontmatter cannot be read):", "\n")
    assert "run the command once more; when it fails again, halt as for exit 2" in exit1
    assert 'with the message "Cannot read the frontmatter of the staged SKILL.md: {its `error:` line}.' in exit1
    # No count or swap is left to the model.
    for by_hand in ("sanitize the assembled `description` string by replacing",
                    "Record the count of substitutions in context", "in context, then write the result"):
        assert by_hand not in _read(CS_COMPILE), by_hand
    # #1147: the rule, its reason and its scope live once, in the Frontmatter rules of compile-assembly-rules.md
    assert "**Why unconditional?**" not in section and "**Scope:**" not in section
    assert "step 6 §6 checks the final description" in section
    rules = _read(REPO_ROOT / "skills" / "bmod-skf" / "scripts" / "shared" / "references" / "compile-assembly-rules.md")
    bullet = _slice(rules, "- **The `description` cannot contain angle brackets**", "\n- Only `name` and `description`")
    assert "The Claude platform does not accept a skill description that contains XML tags" in bullet
    assert ("The rule holds only for the `description`: the body, code examples and reference files keep their angle "
            "brackets") in bullet


def test_compile_2a_call_sanitizes_the_staged_description(tmp_path: Path) -> None:
    staged = tmp_path / "_bmad-output" / ".skf-stage" / "my-skill"
    staged.mkdir(parents=True)
    skill = staged / "SKILL.md"
    skill.write_bytes(b'---\nname: my-skill\ndescription: "Maps `Meta<typeof X>` values."\n---\n\n# Body <T>\n')
    [fence] = re.findall(r"```bash\n(.*?)```", _compile_2a(), re.DOTALL)
    argv = shlex.split(fence.strip().replace("uv run {descriptionGuardHelper} ", "", 1)
                       .replace("<staging-skill-dir>", staged.as_posix()))
    result = _run_cli(*argv)
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload == {"substitutions": 2, "sanitized": True, "description": "Maps `Meta{typeof X}` values."}
    assert _parse_frontmatter(skill.read_text(encoding="utf-8"))["description"] == payload["description"]
    assert skill.read_text(encoding="utf-8").endswith("# Body <T>\n")


# --------------------------------------------------------------------------
# Quick Skill (#609): step 5 §3 runs SKF Skill Check's `--fix` inside the guard
# --------------------------------------------------------------------------

QS_WRITE = REPO_ROOT / "skills" / "skf-quick-skill" / "references" / "write-and-validate.md"
QUICK_METADATA = REPO_ROOT / "skills" / "bmod-skf" / "scripts" / "skf-render-quick-metadata.py"
GUARD_HELPER = "{project-root}/_bmad/skf/scripts/skf-description-guard.py"
APPROVED = "Validates TypeScript schemas at runtime. Use when parsing untrusted input into typed values."
QS_BODY = "\n# zod\n\n## Key Exports\n\n- `object`: builds an object schema\n"


def _quick_package(tmp_path: Path) -> tuple[Path, dict]:
    """A package as quick-skill step 5 §2 writes it: metadata.json from the
    shared renderer, then SKILL.md with the approved description in the
    template's folded shape."""
    spec = importlib.util.spec_from_file_location("skf_render_quick_metadata_for_guard", QUICK_METADATA)
    quick = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(quick)
    metadata = quick.render_metadata(
        {"name": "zod", "version": "3.23.8", "language": "typescript",
         "source_repo": "https://github.com/colinhacks/zod", "description": APPROVED,
         "exports": [{"name": "object", "type": "function"}]},
        now_fn=lambda: "2026-09-30T00:00:00Z",
    )
    package = tmp_path / "zod" / "3.23.8" / "zod"
    package.mkdir(parents=True)
    (package / "metadata.json").write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
    (package / "SKILL.md").write_text(
        "---\nname: zod\ndescription: >\n"
        "  Validates TypeScript schemas at runtime.\n"
        "  Use when parsing untrusted input into typed values.\n"
        "---\n" + QS_BODY,
        encoding="utf-8",
    )
    return package, metadata


def _stage_capture(skill: Path, tmp_path: Path) -> Path:
    """Step 5 §3's capture, its stdout saved in the run folder as the step's redirect saves it."""
    captured = _run_cli("capture", str(skill))
    assert captured.returncode == 0, captured.stderr
    staged = tmp_path / "description-guard.json"
    staged.write_text(captured.stdout, encoding="utf-8")
    return staged


class TestQuickSkillGuard:
    """The capture, the tool's rewrite and the verify-restore of step 5 §3."""

    def test_a_fix_rewrite_is_restored_to_the_approved_description(self, tmp_path: Path) -> None:
        package, metadata = _quick_package(tmp_path)
        skill = package / "SKILL.md"
        staged = _stage_capture(skill, tmp_path)
        # A tool that rewrites the frontmatter, description included (SKF Skill Check never does: the safety net).
        skill.write_text("---\nname: zod\ndescription: Validates schemas for TypeScript.\n---\n" + QS_BODY,
                         encoding="utf-8")

        result = _run_cli("verify-restore", str(skill), "--captured-file", str(staged))
        assert result.returncode == 0, result.stderr
        payload = json.loads(result.stdout)
        assert payload["diverged"] is True and payload["restored"] is True
        assert payload["diff_kind"] == "replaced"
        assert payload["current_description"] == "Validates schemas for TypeScript."
        text = skill.read_text(encoding="utf-8")
        fm = _parse_frontmatter(text)
        assert fm["name"] == "zod"
        # SKILL.md holds the approved description again, as metadata.json does.
        assert fm["description"] == metadata["description"] == APPROVED
        assert text.endswith("\n---\n" + QS_BODY)
        assert json.loads((package / "metadata.json").read_text(encoding="utf-8")) == metadata

    def test_a_fix_that_only_reflows_the_description_is_left_alone(self, tmp_path: Path) -> None:
        package, metadata = _quick_package(tmp_path)
        skill = package / "SKILL.md"
        staged = _stage_capture(skill, tmp_path)
        guarded = json.loads(staged.read_text(encoding="utf-8"))["description"]
        assert guarded == APPROVED, "the folded block ends at the fence, so it carries no newline"
        # `--fix` turns the folded block into one line: same value, new layout.
        reflowed = f"---\nname: zod\ndescription: {APPROVED}\n---\n{QS_BODY}"
        skill.write_text(reflowed, encoding="utf-8")

        result = _run_cli("verify-restore", str(skill), "--captured-file", str(staged))
        assert result.returncode == 0, result.stderr
        payload = json.loads(result.stdout)
        assert (payload["diverged"], payload["restored"], payload["diff_kind"]) == (False, False, "none")
        assert skill.read_text(encoding="utf-8") == reflowed
        assert _parse_frontmatter(reflowed)["description"] == metadata["description"]


# A description as skill descriptions often are: double-quoted trigger phrases,
# a backticked name, a `$` and an apostrophe.
TRICKY = ('Builds agents. Use when the user says "build an agent", runs `bmad-agent-builder`, '
          "costs $HOME or asks for the builder's help.")
FIXED = "---\nname: zod\ndescription: Builds agents.\n---\n" + QS_BODY
GUARD_FILE = '"{run_dir}/description-guard.json"'
HASH_SCRIPT = REPO_ROOT / "skills" / "bmod-skf" / "scripts" / "skf-hash-content.py"
EMIT_SCRIPT = REPO_ROOT / "skills" / "bmod-skf" / "scripts" / "skf-emit-result-envelope.py"


def _qs_bash_block(needle: str) -> list[str]:
    """The lines of the one ```bash block of step 5 §3 that holds `needle`, `\\` continuations joined."""
    section = _slice(_read(QS_WRITE), "### 3. Validate SKILL.md via SKF Skill Check", "### 4. ")
    [block] = [b for b in re.findall(r"^```bash\n(.*?)^```$", section, flags=re.M | re.S) if needle in b]
    return block.replace("\\\n", " ").splitlines()


def _guard_calls() -> tuple[str, str]:
    """Step 5 §3's capture and verify-restore lines, as the step writes them."""
    lines = _qs_bash_block(" capture ")
    [capture] = [line for line in lines if " capture " in line]
    [verify] = [line for line in lines if " verify-restore " in line]
    return capture, verify


def _hash_calls() -> tuple[str, str]:
    """Step 5 §3's two `hash` lines, the first and the last of its block (#901)."""
    lines = _qs_bash_block(" capture ")
    hashes = [line for line in lines if " hash " in line]
    assert hashes == [lines[0], lines[-1]], "the two hash lines open and close the block"
    return hashes[0], hashes[1]


def _hash_of(run_dir: Path, name: str) -> str:
    return json.loads((run_dir / name).read_text(encoding="utf-8"))["content_hash"]


def _run_step_line(call: str, skill: Path, run_dir: Path, cwd: Path | None = None) -> subprocess.CompletedProcess:
    """Run one guard, hash or record line of a step through bash, its placeholders filled in as the
    model fills them: the raw path, so the line's own quotes must hold a space in it."""
    helper = f"{shlex.quote(sys.executable)} {shlex.quote(str(SCRIPT_PATH))}"
    hasher = f"{shlex.quote(sys.executable)} {shlex.quote(str(HASH_SCRIPT))}"
    emitter = f"{shlex.quote(sys.executable)} {shlex.quote(str(EMIT_SCRIPT))}"
    script = (call.replace("uv run {descriptionGuardHelper}", helper)
              .replace("uv run {hashContentHelper}", hasher)
              .replace("uv run {emitEnvelopeHelper}", emitter)
              .replace("{skill_package}", skill.parent.as_posix())
              .replace("<staging-skill-dir>", skill.parent.as_posix())
              .replace("{run_dir}", run_dir.as_posix()))
    return subprocess.run([shutil.which("bash") or "bash", "-c", script],
                          capture_output=True, text=True, check=False, cwd=cwd)


@pytest.mark.skipif(sys.platform == "win32" or shutil.which("bash") is None, reason="runs the call through bash")
class TestQuickSkillGuardCall:
    """The capture and verify-restore lines as step 5 §3 writes them, run through a shell."""

    def _package(self, tmp_path: Path, description: str = TRICKY) -> tuple[Path, Path]:
        # A project path with a space, as under C:\Users\Jane Doe on Windows.
        project = tmp_path / "Jane Doe"
        package, _ = _quick_package(project)
        skill = package / "SKILL.md"
        front = yaml.safe_dump({"name": "zod", "description": description}, sort_keys=False, width=10**9)
        skill.write_text(f"---\n{front}---\n{QS_BODY}", encoding="utf-8")
        run_dir = project / "run"
        run_dir.mkdir()
        return skill, run_dir

    def test_the_staged_snapshot_restores_quotes_backticks_and_dollars(self, tmp_path: Path) -> None:
        skill, run_dir = self._package(tmp_path)
        capture, verify = _guard_calls()
        assert capture.endswith(f"> {GUARD_FILE}") and verify.endswith(f"--captured-file {GUARD_FILE}")
        staged = _run_step_line(capture, skill, run_dir)
        assert staged.returncode == 0, staged.stderr
        assert json.loads((run_dir / "description-guard.json").read_text(encoding="utf-8"))["description"] == TRICKY
        skill.write_text(FIXED, encoding="utf-8")  # `skill-check --fix` rewrote it
        result = _run_step_line(verify, skill, run_dir)
        assert result.returncode == 0, result.stderr
        assert json.loads(result.stdout)["restored"] is True
        assert _parse_frontmatter(skill.read_text(encoding="utf-8"))["description"] == TRICKY

    def test_an_empty_capture_falls_back_to_metadata_json(self, tmp_path: Path) -> None:
        skill, run_dir = self._package(tmp_path, description="")
        capture, verify = _guard_calls()
        assert _run_step_line(capture, skill, run_dir).returncode == 0
        refused = _run_step_line(verify, skill, run_dir)
        assert refused.returncode == 1 and refused.stdout == ""
        assert "empty or whitespace-only" in refused.stderr
        # The step's re-run reads the description step 4 rendered into metadata.json.
        rerun = verify.replace(GUARD_FILE, '"{skill_package}/metadata.json"')
        result = _run_step_line(rerun, skill, run_dir)
        assert result.returncode == 0, result.stderr
        assert _parse_frontmatter(skill.read_text(encoding="utf-8"))["description"] == APPROVED

    @pytest.mark.skipif(hasattr(os, "geteuid") and os.geteuid() == 0, reason="root writes to a read-only folder")
    def test_a_failed_restore_exits_2_with_json(self, tmp_path: Path) -> None:
        skill, run_dir = self._package(tmp_path)
        capture, verify = _guard_calls()
        assert _run_step_line(capture, skill, run_dir).returncode == 0
        skill.write_text(FIXED, encoding="utf-8")
        skill.parent.chmod(0o555)  # the atomic write cannot create its temp file
        try:
            result = _run_step_line(verify, skill, run_dir)
        finally:
            skill.parent.chmod(0o755)
        assert result.returncode == 2
        payload = json.loads(result.stdout)
        assert payload["restored"] is False and payload["restore_error"]
        assert skill.read_text(encoding="utf-8") == FIXED

    # #901: the hash lines around the guard tell what `--fix` did.

    def _run_block(self, skill: Path, run_dir: Path, fix) -> tuple[dict, str, str]:
        """Step 5 §3's five lines in order, the SKF Skill Check call played by `fix`: the guard's
        verify-restore output and the two `content_hash` values the hash lines saved."""
        before, after = _hash_calls()
        capture, verify = _guard_calls()
        assert before.endswith('> "{run_dir}/skill-md-hash-before.json"')
        assert after == before.replace("skill-md-hash-before.json", "skill-md-hash-after.json")
        for call in (before, capture):
            ran = _run_step_line(call, skill, run_dir)
            assert ran.returncode == 0, ran.stderr
        fix(skill)
        restored = _run_step_line(verify, skill, run_dir)
        assert restored.returncode == 0, restored.stderr
        ran = _run_step_line(after, skill, run_dir)
        assert ran.returncode == 0, ran.stderr
        return (json.loads(restored.stdout), _hash_of(run_dir, "skill-md-hash-before.json"),
                _hash_of(run_dir, "skill-md-hash-after.json"))

    def test_the_hash_lines_catch_what_the_guard_leaves(self, tmp_path: Path) -> None:
        skill, run_dir = self._package(tmp_path)
        skill.write_text(skill.read_text(encoding="utf-8") + "\n\n\n", encoding="utf-8")  # three blank lines
        # `--fix` replaces the description and drops the trailing blank lines, as skill-check 1.2.0 does.
        rewritten = "---\nname: zod\ndescription: Use when building agents.\n---\n" + QS_BODY
        payload, before, after = self._run_block(skill, run_dir,
                                                 lambda path: path.write_text(rewritten, encoding="utf-8"))
        assert payload["restored"] is True and payload["diff_kind"] == "replaced"
        text = skill.read_text(encoding="utf-8")
        assert _parse_frontmatter(text)["description"] == TRICKY
        assert text.endswith(QS_BODY) and not text.endswith("\n\n"), "the guard restores only the description"
        assert before.startswith("sha256:") and after.startswith("sha256:") and before != after

    def test_an_untouched_file_hashes_the_same(self, tmp_path: Path) -> None:
        skill, run_dir = self._package(tmp_path)
        original = skill.read_text(encoding="utf-8")
        payload, before, after = self._run_block(skill, run_dir, lambda path: None)
        assert (payload["diverged"], payload["restored"]) == (False, False)
        assert skill.read_text(encoding="utf-8") == original
        assert before == after, "no rewrite note for a file nothing changed"

    def test_a_reflowed_description_still_changes_the_hash(self, tmp_path: Path) -> None:
        project = tmp_path / "Jane Doe"
        package, metadata = _quick_package(project)
        skill = package / "SKILL.md"
        run_dir = project / "run"
        run_dir.mkdir()
        reflowed = f"---\nname: zod\ndescription: {APPROVED}\n---\n{QS_BODY}"
        payload, before, after = self._run_block(skill, run_dir, lambda path: path.write_text(reflowed, encoding="utf-8"))
        # The guard leaves a reflow alone (same value), so only the hashes show that `--fix` rewrote the file.
        assert (payload["diverged"], payload["restored"], payload["diff_kind"]) == (False, False, "none")
        assert skill.read_text(encoding="utf-8") == reflowed
        assert _parse_frontmatter(reflowed)["description"] == metadata["description"]
        assert before != after


class TestQuickSkillGuardProse:
    def test_the_helper_resolves_from_the_module_root(self) -> None:
        fm = yaml.safe_load(_step_frontmatter(_read(QS_WRITE)))
        assert fm.get("descriptionGuardHelper") == GUARD_HELPER
        # one module-root path, and no checkout fallback anywhere
        assert "{project-root}/skills/bmod-skf/scripts/skf-description-guard.py" not in _read(QS_WRITE)
        assert "{project-root}/src/" not in _read(QS_WRITE)

    def test_fix_runs_between_capture_and_verify_restore(self) -> None:
        text = _read(QS_WRITE)
        section = _slice(text, "### 3. Validate SKILL.md via SKF Skill Check", "### 4. ")
        capture = section.index(
            'uv run {descriptionGuardHelper} capture "{skill_package}/SKILL.md" > "{run_dir}/description-guard.json"\n')
        fix = section.index('uv run {skillCheckHelper} check "{skill_package}" --fix --format json --profile parity '
                            "--skill-dir-name '{repo_name}' "
                            '> "{run_dir}/skill-check.json" 2> "{run_dir}/skill-check.stderr"; '
                            'echo "skill-check exited $?"\n')
        verify = section.index(
            'uv run {descriptionGuardHelper} verify-restore "{skill_package}/SKILL.md" '
            '--captured-file "{run_dir}/description-guard.json"\n'
        )
        assert capture < fix < verify
        assert text.count("--fix --format json") == 1, "one guarded call"
        assert text.count('uv run {skillCheckHelper} check "{skill_package}" --fix') == 1
        assert not [line for line in _fenced_lines(text) if "--fix-description" in line], "--fix never touches it"

    def test_the_snapshot_never_passes_through_a_shell_string(self) -> None:
        """W2 hand-off (determinism-5): the captured value is staged in the run folder and read by path."""
        text = _read(QS_WRITE)
        for stale in ("{guarded_description}", "--captured-description", "mangled call", "fix the quoting"):
            assert stale not in text, stale

    def test_the_restore_is_recorded_and_reported(self) -> None:
        text = _read(QS_WRITE)
        outputs = _slice(text, "**Guard outputs.**", "\n")
        for phrase in (
            "`capture` stages the approved description in `{run_dir}/description-guard.json` and "
            "`verify-restore` reads it there, so it never passes through a shell string",
            "`{guard_restored}` ← `restored` and `{guard_diff_kind}` ← `diff_kind` from `verify-restore`",
            'record the validation note "description restored after SKF Skill Check `--fix` ({guard_diff_kind})"',
            "`verify-restore` refuses an empty or whitespace-only captured description, and a file it cannot "
            "read (exit 1, SKILL.md untouched)",
            're-run it with `--captured-file "{skill_package}/metadata.json"`, whose `description` step 4 '
            "rendered, never with an empty value",
            "if that exits 1 too, record a high-severity issue",
            "When it exits 2 with JSON on stdout (the JSON carries `restore_error`), the restore could not be "
            "written, so record a high-severity issue",
        ):
            assert phrase in outputs, phrase
        report = _slice(text, "### 6. Report Validation Results", "### 7. ")
        assert "the §3 description-guard note when the guard restored the description" in report

    def test_a_missing_helper_skips_fix(self) -> None:
        rule = _slice(_read(QS_WRITE), "**If `{descriptionGuardHelper}` is missing**", "\n")
        assert "never run `--fix` unguarded" in rule
        assert ('Run `uv run {skillCheckHelper} check "{skill_package}" --format json --profile parity '
                "--skill-dir-name '{repo_name}'` instead") in rule
        assert "SKF Skill Check ran without `--fix`" in rule

    def test_the_protocol_lists_quick_skill_as_a_caller(self) -> None:
        text = _read(PROTOCOL_MD)
        calling = text[text.index("## Calling Workflows"):]
        assert ("- skills/skf-quick-skill/references/write-and-validate.md: wraps SKF Skill Check's `check --fix` "
                "in §3") in calling
        centralized = _slice(text, "## Why This Protocol Is Centralized", "## Calling Workflows")
        assert "quick-skill states them beside its one guarded call" in centralized
        # no calling stage loads the protocol any more (#600 leanness-5): §0 holds every rule it acts on
        assert "no stage loads this file at run time" in centralized
        assert "when this file cannot be loaded" not in centralized


# --------------------------------------------------------------------------
# rebuild: Quick Skill step 5 §3 writes a frontmatter that does not parse
# again from metadata.json before SKF Skill Check scores the skill
# --------------------------------------------------------------------------

SKILL_CHECK_SCRIPT = REPO_ROOT / "skills" / "bmod-skf" / "scripts" / "skf-skill-check.py"
QS_TEMPLATE = REPO_ROOT / "skills" / "skf-quick-skill" / "assets" / "skill-template.md"
# The body step 4 writes under the frontmatter, laid out as the template lays it out, with the `---` lines a
# body can hold: a thematic break, and a fenced front-matter example (skills for Markdown and YAML tools carry one).
QS_FULL_BODY = ("\n# zod\n\n## Overview\n- **Package:** zod\n- **Language:** TypeScript\n\n---\n\n## Description\n"
                "Validates TypeScript schemas at runtime.\n\n## Key Exports\n- `object`: builds an object schema\n\n"
                "## Usage Patterns\nCall `z.object` with a shape.\n\n```markdown\n---\ntitle: Hello\n---\n```\n")
# A description as the model words it, where a plain scalar ends at the second `: `.
COLON = "Validates TypeScript schemas: Use when parsing untrusted input into typed values."


def _folded(description: str) -> str:
    """A frontmatter as the template writes it: `name`, then `description` in a folded block."""
    return f"---\nname: zod\ndescription: >\n  {description}\n---\n"


# Each shape a model writes when it strays from the template, and the cause `rebuild` reports.
STRAYED = {
    "plain-colon": (f"---\nname: zod\ndescription: {COLON}\n---\n{QS_FULL_BODY}", "invalid-yaml"),
    "bom": ("﻿" + _folded(COLON) + QS_FULL_BODY, "bom"),
    # The body's first heading starts it, not its later `---` lines, which SKF Skill Check would close it at.
    "unclosed": (_folded(COLON)[: -len("---\n")] + QS_FULL_BODY, "unclosed"),
    "unclosed-after-a-comment": (f"---\n# written by the model\nname: zod\ndescription: {COLON}\n{QS_FULL_BODY}",
                                 "unclosed"),
    "closing-trailing-space": (f"---\nname: zod\ndescription: {COLON}\n--- \n{QS_FULL_BODY}", "closing"),
    "closing-four-dashes": (f"---\nname: zod\ndescription: {COLON}\n----\n{QS_FULL_BODY}", "closing"),
    "closing-dots": (f"---\nname: zod\ndescription: {COLON}\n...\n{QS_FULL_BODY}", "closing"),
    "opening-trailing-space": ("--- " + _folded(COLON)[len("---"):] + QS_FULL_BODY, "opening"),
    "opening-four-dashes": ("-" + _folded(COLON) + QS_FULL_BODY, "opening"),
    "opening-indented": (" " + _folded(COLON) + QS_FULL_BODY, "opening"),
    "blank-lines-first": ("\n \n" + _folded(COLON) + QS_FULL_BODY, "displaced"),
    "repeated-key": (f"---\nname: zod\nname: zod\ndescription: >\n  {COLON}\n---\n{QS_FULL_BODY}", "invalid-yaml"),
    # PyYAML builds no date 2026-13-45 and no float from `abc`: capture cannot read either (SKF Skill Check reads
    # the date as text).
    "impossible-date": (f"---\nname: zod\ndescription: >\n  {COLON}\ngenerated: 2026-13-45\n---\n{QS_FULL_BODY}",
                        "invalid-yaml"),
    "float-tag": (f"---\nname: zod\ndescription: !!float abc\n---\n{QS_FULL_BODY}", "invalid-yaml"),
    "missing": (QS_FULL_BODY.lstrip("\n"), "missing"),
    "not-a-mapping": (f"---\n\n---\n{QS_FULL_BODY}", "not-a-mapping"),
    # A `#` comment just above the closing line is YAML, never the body's first heading.
    "comment-above-the-closing-line": (f"---\nname: zod\ndescription: {COLON}\n# license: MIT\n---\n{QS_FULL_BODY}",
                                       "invalid-yaml"),
    "bare-hash-above-the-closing-line": (f"---\nname: zod\ndescription: {COLON}\n#\n---\n{QS_FULL_BODY}",
                                         "invalid-yaml"),
    "comment-and-list-above-the-closing-line": (
        f"---\nname: zod\ndescription: {COLON}\n# tools\n  - Read\n---\n{QS_FULL_BODY}", "invalid-yaml"),
    "comment-and-blank-line-above-the-closing-line": (
        f"---\nname: zod\ndescription: {COLON}\n# end\n\n---\n{QS_FULL_BODY}", "invalid-yaml"),
    "comment-only": (f"---\n# nothing\n---\n{QS_FULL_BODY}", "not-a-mapping"),
}
# Shapes where a line the rebuild would replace could be body text: it keeps the file as written, and why.
UNTOLD = {
    "intro-paragraph": (f"---\nname: zod\ndescription: {COLON}\n\nIntro the model wrote.\n{QS_FULL_BODY}",
                        "line 5 is neither YAML nor a Markdown heading, so it may be body text"),
    "fence-before-a-heading": (f"---\nname: zod\ndescription: {COLON}\n\n```markdown\n---\ntitle: Hello\n---\n"
                               f"```\n{QS_FULL_BODY}",
                               "line 5 is a code fence before any closing --- line, so it may be body text"),
    "key-after-a-blank-line": (f"---\nname: zod\ndescription: {COLON}\n\nNote: unofficial.\n\n---\n{QS_FULL_BODY}",
                               "line 5 follows a blank line, so it may start the body"),
    "comment-or-heading": (f"---\nname: zod\ndescription: {COLON}\n# zod\nNote: unofficial.\n{QS_FULL_BODY}",
                           "line 4 could be a YAML comment or Markdown body text"),
    # After a blank line, `# zod` then `---` could be a comment and the closing line, or a heading and a break.
    "comment-or-heading-above-a-dash-line": (f"---\nname: zod\ndescription: {COLON}\n\n# zod\n---\n{QS_FULL_BODY}",
                                             "line 5 could be a YAML comment or Markdown body text"),
    "a-list": (f"---\n- zod\n- {COLON}\n---\n{QS_FULL_BODY}",
               "line 2 is neither YAML nor a Markdown heading, so it may be body text"),
    "no-heading": (f"---\nname: zod\ndescription: {COLON}\n",
                   "no closing --- line or Markdown heading follows it to tell where the body starts"),
    "in-a-fence": ("```markdown\n" + _folded(COLON) + QS_FULL_BODY + "```\n",
                   "its opening --- line is line 2, below text that is not blank, so the rebuild cannot tell what to "
                   "keep"),
    "after-a-preamble": ("Here is the SKILL.md:\n\n" + _folded(COLON) + QS_FULL_BODY,
                         "its opening --- line is line 3, below text that is not blank"),
    "after-a-comment": ("<!-- generated by skf -->\n" + _folded(COLON) + QS_FULL_BODY,
                        "its opening --- line is line 2, below text that is not blank"),
}


def _strayed_package(tmp_path: Path, text: str, description: str = COLON) -> tuple[Path, dict]:
    """A quick skill package whose SKILL.md holds `text`, beside the metadata.json step 4 rendered."""
    package, _ = _quick_package(tmp_path)
    metadata = json.loads((package / "metadata.json").read_text(encoding="utf-8"))
    metadata["description"] = description
    (package / "metadata.json").write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
    (package / "SKILL.md").write_bytes(text.encode("utf-8"))
    return package / "SKILL.md", metadata


def _skill_check(package: Path) -> dict:
    """SKF Skill Check's score entry and diagnostic rule ids for a quick skill package, as step 5 §3 calls it."""
    ran = subprocess.run([sys.executable, str(SKILL_CHECK_SCRIPT), "check", str(package), "--format", "json",
                          "--profile", "parity", "--skill-dir-name", "zod"],
                         capture_output=True, text=True, encoding="utf-8", check=False)
    report = json.loads(ran.stdout)
    return {"score": report["scores"][0]["score"], "rules": sorted(d["ruleId"] for d in report["diagnostics"])}


class TestRebuild:
    @pytest.mark.parametrize("shape", sorted(STRAYED))
    def test_a_frontmatter_that_does_not_parse_is_written_again_field_for_field(self, tmp_path, shape) -> None:
        text, cause = STRAYED[shape]
        skill, metadata = _strayed_package(tmp_path, text)
        result = _run_cli("rebuild", str(skill), "--metadata", str(skill.parent / "metadata.json"))
        assert result.returncode == 0, result.stderr
        payload = json.loads(result.stdout)
        assert (payload["rebuilt"], payload["cause"]) == (True, cause)
        assert payload["note"].startswith("SKILL.md") and "\n" not in payload["note"]
        rebuilt = skill.read_bytes().decode("utf-8")
        # The body is kept as written, one blank line under the frontmatter, as a good run lays it out.
        assert rebuilt.endswith("\n---\n" + QS_FULL_BODY) and not rebuilt.startswith("﻿")
        # Field for field what a good run writes: the template's two keys, the values metadata.json holds.
        template = re.search(r"```markdown\n---\n(.*?)\n---\n", _read(QS_TEMPLATE), flags=re.S).group(1)
        keys = re.findall(r"^([a-z]+):", template, flags=re.M)
        good = _parse_frontmatter(_folded(metadata["description"]) + QS_FULL_BODY)
        assert list(_parse_frontmatter(rebuilt)) == keys == ["name", "description"]
        assert _parse_frontmatter(rebuilt) == good == {"name": "zod", "description": metadata["description"]}
        # The guard reads it now, and a second run finds nothing to rebuild.
        assert json.loads(_run_cli("capture", str(skill)).stdout)["description"] == metadata["description"]
        again = _run_cli("rebuild", str(skill), "--metadata", str(skill.parent / "metadata.json"))
        assert json.loads(again.stdout) == {"rebuilt": False, "cause": None, "note": None}
        assert skill.read_bytes().decode("utf-8") == rebuilt

    def test_skf_skill_check_scores_the_rebuilt_skill_as_a_good_run(self, tmp_path) -> None:
        """The 14.0.0 change this undoes: kept as written, the frontmatter scores 70 (`frontmatter.required`)."""
        good, _ = _strayed_package(tmp_path / "good", _folded(COLON) + QS_FULL_BODY)
        skill, _ = _strayed_package(tmp_path / "strayed", STRAYED["plain-colon"][0])
        assert _skill_check(skill.parent) == {"score": 70, "rules": ["frontmatter.required"]}
        assert _run_cli("rebuild", str(skill), "--metadata", str(skill.parent / "metadata.json")).returncode == 0
        assert _skill_check(skill.parent) == _skill_check(good.parent) == {"score": 100, "rules": []}

    @pytest.mark.parametrize("text", [
        _folded(APPROVED) + QS_BODY,
        f"---\nname: zod\ndescription: '{COLON}'\n---\n{QS_BODY}",
        "---\r\nname: zod\r\ndescription: x\r\n---\r\n" + QS_BODY,  # SKF Skill Check reads Windows line endings
    ], ids=["template", "quoted", "crlf"])
    def test_a_frontmatter_that_parses_is_left_alone_without_reading_metadata(self, tmp_path, text) -> None:
        skill = tmp_path / "SKILL.md"
        skill.write_bytes(text.encode("utf-8"))
        result = _run_cli("rebuild", str(skill), "--metadata", str(tmp_path / "missing.json"))
        assert result.returncode == 0, result.stderr
        assert json.loads(result.stdout) == {"rebuilt": False, "cause": None, "note": None}
        assert skill.read_bytes() == text.encode("utf-8")

    @pytest.mark.parametrize("metadata, reason", [
        (None, "cannot read"),
        ("{not json", "is not JSON"),
        ('["zod"]', "is not a JSON object"),
        ('{"name": "zod"}', "has no non-empty string `description`"),
        ('{"name": "zod", "description": "  "}', "has no non-empty string `description`"),
        ('{"name": 7, "description": "Validates."}', "has no non-empty string `name`"),
    ], ids=["missing", "not-json", "not-an-object", "no-description", "blank-description", "name-not-a-string"])
    def test_without_a_name_and_description_it_keeps_the_file_and_says_why(self, tmp_path, metadata, reason) -> None:
        text = STRAYED["plain-colon"][0]
        skill = tmp_path / "SKILL.md"
        skill.write_text(text, encoding="utf-8")
        source = tmp_path / "metadata.json"
        if metadata is not None:
            source.write_text(metadata, encoding="utf-8")
        result = _run_cli("rebuild", str(skill), "--metadata", str(source))
        assert result.returncode == 1 and result.stdout == ""
        assert result.stderr.startswith("error: SKILL.md's frontmatter is not valid YAML (")
        assert ", and it was not rebuilt: " in result.stderr and reason in result.stderr
        assert skill.read_text(encoding="utf-8") == text
        # Today's behaviour then holds: the guard cannot capture it.
        assert "not valid YAML" in _run_cli("capture", str(skill)).stderr

    @pytest.mark.parametrize("shape", sorted(UNTOLD))
    def test_a_line_that_could_be_body_text_keeps_the_file_as_written(self, tmp_path, shape) -> None:
        """The rebuild never drops a line of the body: when one it would replace could be body text, SKILL.md
        stays as 14.0.0 left it, and the error line says why."""
        text, reason = UNTOLD[shape]
        skill, _ = _strayed_package(tmp_path, text)
        result = _run_cli("rebuild", str(skill), "--metadata", str(skill.parent / "metadata.json"))
        assert result.returncode == 1 and result.stdout == ""
        assert result.stderr.startswith("error: SKILL.md") and result.stderr.count("\n") == 1
        assert ", and it was not rebuilt: " in result.stderr and reason in result.stderr
        if shape.startswith(("in-a-", "after-a-")):
            assert result.stderr.startswith("error: SKILL.md's frontmatter does not start on line 1, ")
        assert skill.read_bytes() == text.encode("utf-8")

    def test_crlf_line_endings_are_kept(self, tmp_path) -> None:
        """The rebuilt frontmatter uses the file's line ending, as SKF Skill Check's --fix does."""
        body = QS_FULL_BODY.replace("\n", "\r\n")
        skill, metadata = _strayed_package(tmp_path, f"---\r\nname: zod\r\ndescription: {COLON}\r\n---\r\n{body}")
        result = _run_cli("rebuild", str(skill), "--metadata", str(skill.parent / "metadata.json"))
        assert json.loads(result.stdout)["rebuilt"] is True
        assert skill.read_bytes().decode("utf-8") == f"---\r\nname: zod\r\ndescription: '{COLON}'\r\n---\r\n{body}"
        assert json.loads(_run_cli("capture", str(skill)).stdout)["description"] == metadata["description"]
        assert _skill_check(skill.parent) == {"score": 100, "rules": []}

    @pytest.mark.skipif(sys.platform == "win32", reason="POSIX permission bits")
    def test_the_file_keeps_its_permissions(self, tmp_path) -> None:
        skill, _ = _strayed_package(tmp_path, STRAYED["plain-colon"][0])
        skill.chmod(0o644)
        assert _run_cli("rebuild", str(skill), "--metadata", str(skill.parent / "metadata.json")).returncode == 0
        assert stat.S_IMODE(skill.stat().st_mode) == 0o644
        skill.chmod(0o640)
        mod.restore_description(skill, "Builds schemas. Use when parsing untrusted input into typed values.")
        assert stat.S_IMODE(skill.stat().st_mode) == 0o640

    @pytest.mark.parametrize("shape", ["impossible-date", "float-tag"])
    def test_a_value_pyyaml_cannot_build_is_an_error_line_not_a_traceback(self, tmp_path, shape) -> None:
        skill, _ = _strayed_package(tmp_path, STRAYED[shape][0])
        captured = _run_cli("capture", str(skill))
        assert captured.returncode == 1 and captured.stderr.startswith("error: frontmatter in ")
        assert "is not valid YAML: " in captured.stderr and "Traceback" not in captured.stderr

    def test_nesting_too_deep_to_read_is_rebuilt(self, tmp_path) -> None:
        text = f"---\nname: zod\ndescription: {COLON}\nextra: {'[' * 3000}{']' * 3000}\n---\n{QS_FULL_BODY}"
        skill, metadata = _strayed_package(tmp_path, text)
        captured = _run_cli("capture", str(skill))
        assert captured.returncode == 1 and "Traceback" not in captured.stderr
        result = _run_cli("rebuild", str(skill), "--metadata", str(skill.parent / "metadata.json"))
        assert result.returncode == 0, result.stderr
        assert json.loads(result.stdout)["cause"] == "invalid-yaml"
        assert json.loads(_run_cli("capture", str(skill)).stdout)["description"] == metadata["description"]

    @pytest.mark.skipif(sys.platform == "win32" or (hasattr(os, "geteuid") and os.geteuid() == 0),
                        reason="a read-only folder stops the atomic write only on POSIX, and not for root")
    def test_a_rebuild_it_cannot_write_exits_2_with_json(self, tmp_path) -> None:
        text = STRAYED["plain-colon"][0]
        skill, _ = _strayed_package(tmp_path, text)
        skill.parent.chmod(0o555)
        try:
            result = _run_cli("rebuild", str(skill), "--metadata", str(skill.parent / "metadata.json"))
        finally:
            skill.parent.chmod(0o755)
        assert result.returncode == 2
        payload = json.loads(result.stdout)
        assert (payload["rebuilt"], payload["cause"]) == (False, "invalid-yaml") and payload["rebuild_error"]
        assert skill.read_text(encoding="utf-8") == text

    def test_pyyaml_alone_decides_when_skf_skill_check_is_missing(self, monkeypatch) -> None:
        """A repeated key parses to PyYAML; only SKF Skill Check, which scores it 70, refuses it."""
        repeated = STRAYED["repeated-key"][0]
        assert mod.frontmatter_problem(repeated)[0] == "invalid-yaml"
        assert "to SKF Skill Check" in mod.frontmatter_problem(repeated)[1]
        monkeypatch.setattr(mod, "_SKILL_CHECK", [None])
        assert mod.frontmatter_problem(repeated) is None
        assert mod.frontmatter_problem(STRAYED["plain-colon"][0])[0] == "invalid-yaml"


@pytest.mark.skipif(sys.platform == "win32" or shutil.which("bash") is None, reason="runs the call through bash")
def test_quick_skill_rebuilds_and_records_it_as_step_5_writes_it(tmp_path: Path) -> None:
    """The step's rebuild line, then its warning, through bash with the project under a path that holds a
    space; the guard's capture then reads the description metadata.json holds."""
    skill, metadata = _strayed_package(tmp_path / "Jane Doe", STRAYED["plain-colon"][0])
    run_dir = tmp_path / "Jane Doe" / "run"
    run_dir.mkdir()
    [rebuild] = _qs_bash_block(" rebuild ")
    assert rebuild == ('uv run {descriptionGuardHelper} rebuild "{skill_package}/SKILL.md" '
                       '--metadata "{skill_package}/metadata.json" > "{run_dir}/frontmatter-rebuild.json"')
    ran = _run_step_line(rebuild, skill, run_dir)
    assert ran.returncode == 0, ran.stderr
    payload = json.loads((run_dir / "frontmatter-rebuild.json").read_text(encoding="utf-8"))
    assert payload["rebuilt"] is True
    section = _slice(_read(QS_WRITE), "### 3. Validate SKILL.md via SKF Skill Check", "### 4. ")
    m = re.search(r"Then write `(frontmatter-rebuilt: \{note\}[^`]*)` to `\{run_dir\}/frontmatter-warning\.txt` "
                  r"with a file write, never `echo`", " ".join(section.split()))
    assert m, section
    (run_dir / "frontmatter-warning.txt").write_text(m.group(1).replace("{note}", payload["note"]), encoding="utf-8")
    [record] = _qs_bash_block("frontmatter-warning.txt")
    assert _run_step_line(record, skill, run_dir).returncode == 0
    recorded = [json.loads(line) for line in (run_dir / "warnings.jsonl").read_text(encoding="utf-8").splitlines()]
    assert recorded == [f"frontmatter-rebuilt: {payload['note']}; Quick Skill wrote the frontmatter again from the "
                        "name and description in metadata.json"]
    capture, _ = _guard_calls()
    assert _run_step_line(capture, skill, run_dir).returncode == 0
    assert json.loads((run_dir / "description-guard.json").read_text(encoding="utf-8"))["description"] == (
        metadata["description"])


def test_quick_skill_rebuilds_before_the_guarded_block() -> None:
    """Before SKF Skill Check scores the skill, and before the first `hash`, so the rewrite note still tells
    only what `--fix` changed; §6 lists the rebuild note with the auto-fixed issues."""
    text = _read(QS_WRITE)
    section = _slice(text, "### 3. Validate SKILL.md via SKF Skill Check", "### 4. ")
    order = [section.index(needle) for needle in (
        "**Rebuild a frontmatter that does not parse.**", 'uv run {descriptionGuardHelper} rebuild "{skill_package}/SKILL.md"',
        'uv run {hashContentHelper} hash "{skill_package}/SKILL.md" > "{run_dir}/skill-md-hash-before.json"',
        "uv run {skillCheckHelper} check", "**Guard outputs.**")]
    assert order == sorted(order)
    flat = " ".join(section.split())
    for needle in ("Read `rebuilt` and `note` (or `rebuild_error`) from `{run_dir}/frontmatter-rebuild.json`.",
                   "It leaves a frontmatter that parses alone (`rebuilt` false).",
                   "or holds one that is not valid YAML, such as a plain `description:` line that holds a second "
                   "`: `, or one with no keys at all,",
                   "the two fields a quick skill's frontmatter holds, keeps the body",
                   "A line indented under the frontmatter's keys counts as part of the frontmatter, even after a "
                   "blank line. `rebuild` exits 1 when another line it would replace could be body text",
                   'Record the validation note "frontmatter rebuilt from metadata.json ({note})" too, which §6 lists '
                   "with the auto-fixed issues.",
                   'SKILL.md is then left as it was: record the validation note "frontmatter not rebuilt: {its `error:` '
                   'line}" and go on, and the guard below then records that it could not check the description.',
                   '(the JSON carries `rebuild_error`), the frontmatter could not be rebuilt or written: record the '
                   'validation note "frontmatter not rebuilt: {rebuild_error}" and go on.',
                   "**If `{descriptionGuardHelper}` is missing**, nothing rebuilds a frontmatter that does not parse"):
        assert needle in flat, needle
    report = _slice(text, "### 6. Report Validation Results", "### 7. ")
    assert "the §3 rebuild note when the frontmatter was rebuilt" in report
    assert "which count nothing: the rebuild notes, the rewrite note" in report
    protocol = _read(PROTOCOL_MD)
    assert "uv run {descriptionGuardHelper} \\\n    rebuild \"<skill-md-path>\" --metadata \"<metadata.json>\"\n" in protocol
    assert "and first rebuilds a frontmatter that does not parse from the package's `metadata.json`" in protocol


# --------------------------------------------------------------------------
# Create Skill §2 and §4, Update Skill §7 (#951): the snapshot goes by file
# --------------------------------------------------------------------------

US_WRITE = REPO_ROOT / "skills" / "skf-update-skill" / "references" / "verify-publish.md"
# (step file, section start, section end) of each guard block Create Skill and Update Skill run
GUARD_SITES = {
    "create-skill §2": (REPO_ROOT / "skills" / "skf-create-skill" / "references" / "validate.md",
                        "### 2. Validate & Auto-Fix", "### 3. "),
    "create-skill §4": (REPO_ROOT / "skills" / "skf-create-skill" / "references" / "validate.md",
                        "### 4. Split Oversized Body", "### 5. "),
    "update-skill §7": (US_WRITE, "### 7. Run Post-Write Validation", "### 8."),
}
# The probe of #951: a double quote, backticks and `$(...)` that would run, and a `$HOME` that would expand.
SHELL_TRICKY = 'Quotes "build it", runs `touch BT_RAN` and $(touch DS_RAN) for $HOME.'
SITE_BODY = "\n# zod\n\n## Quick Start\n\n- `object`: builds an object schema\n"
REWRITTEN = "---\nname: zod\ndescription: Builds schemas.\n---\n" + SITE_BODY
GUARD_CALL = "uv run {descriptionGuardHelper} "


def _fenced_lines(text: str) -> list[str]:
    """Every line of every fenced block in `text`, `\\` continuations joined and whitespace runs collapsed."""
    lines: list[str] = []
    for block in re.findall(r"^[ \t]*```[\w-]*\n(.*?)^[ \t]*```", text, flags=re.M | re.S):
        lines.extend(" ".join(line.split()) for line in block.replace("\\\n", " ").splitlines())
    return lines


def _site_guard_calls(site: str) -> tuple[str, str]:
    """The site's capture and verify-restore lines, as its fenced guard block writes them."""
    path, start, end = GUARD_SITES[site]
    lines = _fenced_lines(_slice(_read(path), start, end))
    [capture] = [line for line in lines if line.startswith(GUARD_CALL + "capture ")]
    [verify] = [line for line in lines if line.startswith(GUARD_CALL + "verify-restore ")]
    return capture, verify


def test_no_step_passes_a_description_through_a_shell_string() -> None:
    """#951: no step file hands verify-restore a description in a shell string; every fenced guard call stages
    the snapshot in the run folder and reads it back by path, as Quick Skill does."""
    captures, verifies = [], []
    for path in sorted((REPO_ROOT / "skills").glob("skf-*/**/*.md")):
        rel = path.relative_to(REPO_ROOT).as_posix()
        text = _read(path)
        assert "--captured-description" not in text, rel
        for line in _fenced_lines(text):
            if line.startswith(GUARD_CALL + "capture "):
                captures.append(rel)
                assert line.endswith('> "{run_dir}/description-guard.json"'), (rel, line)
            elif line.startswith(GUARD_CALL + "verify-restore "):
                verifies.append(rel)
                assert line.endswith('--captured-file "{run_dir}/description-guard.json"'), (rel, line)
    expected = ["skills/skf-create-skill/references/validate.md"] * 2 + [
        "skills/skf-quick-skill/references/write-and-validate.md", "skills/skf-update-skill/references/verify-publish.md"]
    assert captures == verifies == expected


@pytest.mark.skipif(sys.platform == "win32" or shutil.which("bash") is None, reason="runs the call through bash")
@pytest.mark.parametrize("site", sorted(GUARD_SITES))
class TestCreateUpdateGuardCall:
    """Each Create Skill and Update Skill guard block's capture and verify-restore lines, run through bash
    as the model fills them, with the run folder under a path that holds a space."""

    def _skill(self, tmp_path: Path, site: str, description: str = SHELL_TRICKY) -> tuple[Path, Path]:
        project = tmp_path / "Jane Doe"
        if site.startswith("create-skill"):
            # `<staging-skill-dir>` goes unquoted in Create Skill's lines, as its hash and shard lines do
            skill_dir = tmp_path / "staging" / "zod"
        else:
            skill_dir = project / "skills" / "zod" / "3.23.8" / "zod"
        skill_dir.mkdir(parents=True)
        run_dir = project / "_bmad-output" / ".skf-run" / "run"
        run_dir.mkdir(parents=True)
        skill = skill_dir / "SKILL.md"
        front = yaml.safe_dump({"name": "zod", "description": description}, sort_keys=False, width=10**9)
        skill.write_text(f"---\n{front}---\n{SITE_BODY}", encoding="utf-8")
        return skill, run_dir

    @staticmethod
    def _nothing_ran(tmp_path: Path) -> None:
        assert not list(tmp_path.rglob("BT_RAN")) and not list(tmp_path.rglob("DS_RAN")), "the description ran"

    def test_the_lines_stage_the_snapshot_in_the_run_folder(self, site: str) -> None:
        capture, verify = _site_guard_calls(site)
        assert capture.endswith(f"> {GUARD_FILE}"), capture
        assert verify.endswith(f"--captured-file {GUARD_FILE}"), verify
        assert "{guarded_description}" not in capture + verify

    def test_a_rewritten_description_is_restored_byte_for_byte(self, tmp_path: Path, site: str) -> None:
        skill, run_dir = self._skill(tmp_path, site)
        capture, verify = _site_guard_calls(site)
        staged = _run_step_line(capture, skill, run_dir, cwd=tmp_path)
        assert staged.returncode == 0, staged.stderr
        snapshot = json.loads((run_dir / "description-guard.json").read_text(encoding="utf-8"))
        assert snapshot["description"] == SHELL_TRICKY
        skill.write_text(REWRITTEN, encoding="utf-8")  # the tool rewrote the frontmatter
        result = _run_step_line(verify, skill, run_dir, cwd=tmp_path)
        assert result.returncode == 0, result.stderr
        payload = json.loads(result.stdout)
        assert (payload["restored"], payload["diff_kind"]) == (True, "replaced")
        text = skill.read_text(encoding="utf-8")
        assert _parse_frontmatter(text)["description"] == SHELL_TRICKY
        assert text.endswith("\n---\n" + SITE_BODY)
        self._nothing_ran(tmp_path)

    def test_an_untouched_description_is_left_alone(self, tmp_path: Path, site: str) -> None:
        skill, run_dir = self._skill(tmp_path, site)
        before = skill.read_bytes()
        capture, verify = _site_guard_calls(site)
        assert _run_step_line(capture, skill, run_dir, cwd=tmp_path).returncode == 0
        result = _run_step_line(verify, skill, run_dir, cwd=tmp_path)
        assert result.returncode == 0, result.stderr
        payload = json.loads(result.stdout)
        assert (payload["diverged"], payload["restored"], payload["diff_kind"]) == (False, False, "none")
        assert skill.read_bytes() == before
        self._nothing_ran(tmp_path)

    def test_an_empty_snapshot_is_refused_then_rerun_from_a_file_write(self, tmp_path: Path, site: str) -> None:
        skill, run_dir = self._skill(tmp_path, site, description="")
        capture, verify = _site_guard_calls(site)
        assert _run_step_line(capture, skill, run_dir, cwd=tmp_path).returncode == 0
        before = skill.read_bytes()
        refused = _run_step_line(verify, skill, run_dir, cwd=tmp_path)
        assert refused.returncode == 1 and refused.stdout == ""
        assert "empty or whitespace-only" in refused.stderr
        assert skill.read_bytes() == before
        # §0's re-run: the in-context description written to the same file, then the same line again
        (run_dir / "description-guard.json").write_text(json.dumps({"description": SHELL_TRICKY}), encoding="utf-8")
        result = _run_step_line(verify, skill, run_dir, cwd=tmp_path)
        assert result.returncode == 0, result.stderr
        assert json.loads(result.stdout)["restored"] is True
        assert _parse_frontmatter(skill.read_text(encoding="utf-8"))["description"] == SHELL_TRICKY
        self._nothing_ran(tmp_path)

    def test_an_unreadable_snapshot_is_refused(self, tmp_path: Path, site: str) -> None:
        skill, run_dir = self._skill(tmp_path, site)
        before = skill.read_bytes()
        _, verify = _site_guard_calls(site)
        (run_dir / "description-guard.json").write_text("not JSON\n", encoding="utf-8")
        refused = _run_step_line(verify, skill, run_dir, cwd=tmp_path)
        assert refused.returncode == 1 and refused.stdout == ""
        assert "is not JSON" in refused.stderr
        assert skill.read_bytes() == before


CS_VALIDATE = REPO_ROOT / "skills" / "skf-create-skill" / "references" / "validate.md"
CS_FIX_CALL = ('uv run {skillCheckHelper} check "<staging-skill-dir>" --fix --format json --profile parity '
               "--skill-dir-name '{skill-name}' > \"{run_dir}/skill-check.json\" 2> \"{run_dir}/skill-check.stderr\"")


def test_create_skill_runs_its_fix_call_inside_the_guard() -> None:
    """Create Skill's §2 holds its one `--fix` call inside the guard block, between the capture and the
    verify-restore, so a run read top to bottom hashes and captures SKILL.md before SKF Skill Check can rewrite it."""
    text = _read(CS_VALIDATE)
    assert text.count(CS_FIX_CALL) == 1, "the --fix call appears once in the file"
    two = _slice(text, "### 2. Validate & Auto-Fix", "### 3. ")
    hash_call = 'uv run {hashContentHelper} hash "<staging-skill-dir>/SKILL.md"'
    marks = [two.index(hash_call), two.index("uv run {descriptionGuardHelper} capture"), two.index(CS_FIX_CALL),
             two.index("uv run {descriptionGuardHelper} verify-restore"), two.rindex(hash_call)]
    assert marks == sorted(marks), "hash, capture, --fix, verify-restore, hash"
    assert f"# Phase 2: run SKF Skill Check\n{CS_FIX_CALL}\n" in two
    assert "see command block above" not in text
    # the call sits in the guard's own fenced block, the only bash block that names it
    blocks = [block for block in two.split("```bash\n")[1:] if CS_FIX_CALL in block.split("```", 1)[0]]
    assert len(blocks) == 1 and "uv run {descriptionGuardHelper} capture" in blocks[0].split("```", 1)[0]


def test_create_skill_section8_fills_the_auto_fixed_line() -> None:
    """compile renders the Auto-Fixed Issues line before §2 ran, so §8 names it among the lines it fills."""
    eight = _slice(_read(CS_VALIDATE), "### 8. Update Evidence Report", "### 9. ")
    opening = eight.split("\n\n", 2)[1]
    assert opening.startswith("Write the validation results into the staged")
    first = opening.split(": step 7 promotes", 1)[0]
    assert "in place of the `[PENDING: populated by step 6]` placeholders compile left" in first
    assert "and of the line under `## Auto-Fixed Issues`, which compile wrote before §2 ran" in first
