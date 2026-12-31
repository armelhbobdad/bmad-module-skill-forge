#!/usr/bin/env python3
"""Tests for skf-rebuild-managed-sections.py."""

from __future__ import annotations

import importlib.util
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile

import pytest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = Path(__file__).parents[2] / "skills" / "bmod-skf" / "scripts" / "skf-rebuild-managed-sections.py"

spec = importlib.util.spec_from_file_location("skf_rms", SCRIPT)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


SAMPLE_FILE = """# My Project

Some user content here.

<!-- SKF:BEGIN updated:2026-04-01 -->
Old skill snippets here.
<!-- SKF:END -->

## More user content

This should be preserved.
"""

SAMPLE_FILE_BARE = """# My Project

Some user content here.

<!-- SKF:BEGIN -->
Old skill snippets here.
<!-- SKF:END -->

## More user content

This should be preserved.
"""


class TestCheck:
    """Suite 1: Check existing section."""

    def test_section_found(self):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".md", delete=False) as f:
            f.write(SAMPLE_FILE)
            fp = f.name
        r = mod.cmd_check(fp)
        assert r["has_managed_section"] is True
        assert r["markers_valid"] is True
        Path(fp).unlink()


class TestCheckNoSection:
    """Suite 2: Check file without section."""

    def test_no_section(self):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".md", delete=False) as f:
            f.write("# No markers\n\nJust content.\n")
            fp = f.name
        r = mod.cmd_check(fp)
        assert r["has_managed_section"] is False
        assert r["markers_valid"] is True


class TestReadSection:
    """Suite 3: Read section content."""

    def test_read_content(self):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".md", delete=False) as f:
            f.write(SAMPLE_FILE)
            fp = f.name
        r = mod.cmd_read(fp)
        assert r["has_managed_section"] is True
        assert "Old skill snippets" in r["content"]
        Path(fp).unlink()


class TestReplaceSection:
    """Suite 4: Replace section."""

    def test_replace(self):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".md", delete=False) as f:
            f.write(SAMPLE_FILE)
            fp = f.name
        r = mod.cmd_replace(fp, "New snippet content here.")
        assert r["status"] == "ok"
        updated = Path(fp).read_text(encoding="utf-8")
        assert "New snippet content here." in updated
        assert "Old skill snippets" not in updated
        assert "Some user content here." in updated
        assert "More user content" in updated
        assert "<!-- SKF:BEGIN updated:" in updated
        assert "<!-- SKF:END -->" in updated
        Path(fp).unlink()

    def test_replace_bare_marker(self):
        """Replace also works with bare (legacy) markers."""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".md", delete=False) as f:
            f.write(SAMPLE_FILE_BARE)
            fp = f.name
        r = mod.cmd_replace(fp, "New snippet content here.")
        assert r["status"] == "ok"
        updated = Path(fp).read_text(encoding="utf-8")
        assert "New snippet content here." in updated
        assert "<!-- SKF:BEGIN updated:" in updated
        Path(fp).unlink()


class TestClearSection:
    """Suite 5: Clear section."""

    def test_clear(self):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".md", delete=False) as f:
            f.write(SAMPLE_FILE)
            fp = f.name
        r = mod.cmd_clear(fp)
        assert r["status"] == "ok"
        cleared = Path(fp).read_text(encoding="utf-8")
        assert "<!-- SKF:BEGIN" not in cleared
        assert "Some user content here." in cleared
        assert "More user content" in cleared
        Path(fp).unlink()


class TestInsertSection:
    """Suite 6: Insert into file without section."""

    def test_insert(self):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".md", delete=False) as f:
            f.write("# My Project\n\nExisting content.\n")
            fp = f.name
        r = mod.cmd_insert(fp, "Inserted skill snippets.")
        assert r["status"] == "ok"
        inserted = Path(fp).read_text(encoding="utf-8")
        assert "<!-- SKF:BEGIN updated:" in inserted
        assert "Inserted skill snippets." in inserted
        assert "Existing content." in inserted
        Path(fp).unlink()


class TestAgentsMdImport:
    """A new CLAUDE.md hides the AGENTS.md beside it from Claude Code (2.1.277 and later), unless it imports it."""

    BODY = "[SKF Skills]|0 skills|0 stack"

    @pytest.mark.parametrize("files, target, hides", [
        (["AGENTS.md"], "CLAUDE.md", True),
        ([], "CLAUDE.md", False),
        (["AGENTS.md", "CLAUDE.local.md"], "CLAUDE.md", False),
        (["AGENTS.md", ".claude/CLAUDE.md"], "CLAUDE.md", False),
        (["AGENTS.md"], ".cursorrules", False),
        (["agents/AGENTS.md"], "CLAUDE.md", False),
    ], ids=["agents-md-alone", "no-agents-md", "claude-local-md", "dot-claude-claude-md", "not-claude-md",
            "agents-md-in-a-subfolder"])
    def test_check_says_when_a_new_claude_md_hides_agents_md(self, tmp_path, files, target, hides):
        for name in files:
            (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
            (tmp_path / name).write_text("# Instructions\n", encoding="utf-8")
        r = mod.cmd_check(str(tmp_path / target))
        assert (r["case"], r["hides_agents_md"]) == ("create", hides)

    SECTION = "<!-- SKF:BEGIN updated:2026-12-01 -->\n[SKF Skills]|1 skills|0 stack\n<!-- SKF:END -->\n"

    @pytest.mark.parametrize("agents, hides", [
        (SECTION, False),
        ("\n\n" + SECTION + "\n", False),
        ("# Instructions\n\n" + SECTION, True),
        (SECTION + "\nRun the tests with npm test.\n", True),
        ("", False),
        (b"\xff\xfe not utf-8", True),
    ], ids=["skf-section-only", "skf-section-and-blank-lines", "text-above", "text-below", "empty", "unreadable"])
    def test_an_agents_md_that_holds_only_the_skf_section_is_not_hidden(self, tmp_path, agents, hides):
        """SKF wrote that AGENTS.md for another IDE: the new CLAUDE.md gets its own section, and an import would
        give Claude Code two."""
        path = tmp_path / "AGENTS.md"
        path.write_bytes(agents if isinstance(agents, bytes) else agents.encode("utf-8"))
        assert mod.cmd_check(str(tmp_path / "CLAUDE.md"))["hides_agents_md"] is hides

    def test_check_gives_it_only_for_the_create_case(self, tmp_path):
        (tmp_path / "AGENTS.md").write_text("# Instructions\n", encoding="utf-8")
        (tmp_path / "CLAUDE.md").write_text("# Mine\n", encoding="utf-8")
        assert "hides_agents_md" not in mod.cmd_check(str(tmp_path / "CLAUDE.md"))

    def test_insert_with_the_import_creates_claude_md_importing_agents_md(self, tmp_path):
        (tmp_path / "AGENTS.md").write_text("# Instructions\n", encoding="utf-8")
        claude = tmp_path / "CLAUDE.md"
        proc = subprocess.run([sys.executable, str(SCRIPT), str(claude), "insert", "--import-agents-md"],
                              input=self.BODY, capture_output=True, encoding="utf-8")
        assert proc.returncode == 0, proc.stdout + proc.stderr
        assert json.loads(proc.stdout)["imports_agents_md"] is True
        text = claude.read_text(encoding="utf-8")
        assert text.startswith("@AGENTS.md\n\n<!-- SKF:BEGIN updated:")
        assert mod.find_managed_section(text).group(2) == "\n" + self.BODY + "\n"
        assert mod.cmd_check(str(claude))["case"] == "regenerate"
        # A later export replaces the section and keeps the import line.
        assert mod.cmd_replace(str(claude), "[SKF Skills]|1 skills|0 stack")["status"] == "ok"
        assert claude.read_text(encoding="utf-8").startswith("@AGENTS.md\n\n<!-- SKF:BEGIN updated:")
        assert (tmp_path / "AGENTS.md").read_text(encoding="utf-8") == "# Instructions\n"

    def test_insert_without_the_import_is_unchanged(self, tmp_path):
        (tmp_path / "AGENTS.md").write_text("# Instructions\n", encoding="utf-8")
        claude = tmp_path / "CLAUDE.md"
        r = mod.cmd_insert(str(claude), self.BODY)
        assert r == {"status": "ok", "action": "inserted", "bytes_written": len(claude.read_text(encoding="utf-8"))}
        assert claude.read_text(encoding="utf-8").startswith("<!-- SKF:BEGIN updated:")

    @pytest.mark.parametrize("existing", ["", "# Mine\n"], ids=["empty", "user-text"])
    def test_the_import_refuses_a_claude_md_that_exists(self, tmp_path, existing):
        """Append stays append: the import goes only into a CLAUDE.md the export creates."""
        claude = tmp_path / "CLAUDE.md"
        claude.write_text(existing, encoding="utf-8")
        r = mod.cmd_insert(str(claude), self.BODY, import_agents_md=True)
        assert r["status"] == "error" and "exists: run insert without it" in r["error"]
        assert claude.read_text(encoding="utf-8") == existing

    def test_the_import_refuses_any_other_file_and_any_other_action(self, tmp_path):
        r = mod.cmd_insert(str(tmp_path / "AGENTS.md"), self.BODY, import_agents_md=True)
        assert r == {"status": "error", "error": "--import-agents-md writes only a new CLAUDE.md, not AGENTS.md"}
        assert not (tmp_path / "AGENTS.md").exists()
        proc = _run(str(tmp_path / "CLAUDE.md"), "check", "--import-agents-md")
        assert proc.returncode == 1
        assert json.loads(proc.stdout) == {"status": "error", "error": "only insert takes --import-agents-md"}


class TestInsertCollision:
    """Suite 7: Insert fails if section exists."""

    def test_error_on_existing_section(self):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".md", delete=False) as f:
            f.write(SAMPLE_FILE)
            fp = f.name
        r = mod.cmd_insert(fp, "Should fail")
        assert r["status"] == "error"
        assert "already exists" in r["error"]
        Path(fp).unlink()


class TestMalformedMarkers:
    """Suite 8: Malformed markers (begin without end)."""

    def test_markers_invalid(self):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".md", delete=False) as f:
            f.write("# Test\n\n<!-- SKF:BEGIN -->\nOrphan begin.\n")
            fp = f.name
        r = mod.cmd_check(fp)
        assert r["markers_valid"] is False
        assert "no matching" in r.get("error_detail", "").lower()
        Path(fp).unlink()


class TestEmptyContentGuard:
    """Suite 9: replace/insert must reject empty content instead of silently wiping the section.

    Exercises main() via subprocess because the guard lives in the CLI layer. The empty-stdin
    path (no --content, non-tty stdin) previously read "" and wiped the managed section.
    """

    @pytest.mark.parametrize("action", ["replace", "insert"])
    def test_missing_content_with_empty_stdin_preserves_file(self, action):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".md", delete=False) as f:
            f.write(SAMPLE_FILE)
            fp = f.name
        proc = subprocess.run(
            [sys.executable, str(SCRIPT), fp, action],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
        )
        assert proc.returncode == 1
        assert "non-empty" in proc.stdout
        assert Path(fp).read_text(encoding="utf-8") == SAMPLE_FILE
        Path(fp).unlink()

    @pytest.mark.parametrize("action", ["replace", "insert"])
    def test_whitespace_only_content_preserves_file(self, action):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".md", delete=False) as f:
            f.write(SAMPLE_FILE)
            fp = f.name
        proc = subprocess.run(
            [sys.executable, str(SCRIPT), fp, action, "--content", "   \n  "],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
        )
        assert proc.returncode == 1
        assert "non-empty" in proc.stdout
        assert Path(fp).read_text(encoding="utf-8") == SAMPLE_FILE
        Path(fp).unlink()

    def test_real_replace_still_succeeds(self):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".md", delete=False) as f:
            f.write(SAMPLE_FILE)
            fp = f.name
        proc = subprocess.run(
            [sys.executable, str(SCRIPT), fp, "replace", "--content", "Fresh body."],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
        )
        assert proc.returncode == 0
        updated = Path(fp).read_text(encoding="utf-8")
        assert "Fresh body." in updated
        assert "Old skill snippets" not in updated
        Path(fp).unlink()


class TestAtomicWrite:
    """Suite 10: replace/insert/clear write atomically and verify the result.

    The marker-surgery actions stage to <file>.skf-tmp + os.replace, then
    re-read to confirm on-disk bytes match what was staged. These tests assert
    no temp file is left behind and that out-of-marker content is preserved
    byte-for-byte.
    """

    def _tmp_sibling(self, fp):
        p = Path(fp)
        return p.with_name(p.name + ".skf-tmp")

    def test_replace_leaves_no_temp_file(self):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".md", delete=False) as f:
            f.write(SAMPLE_FILE)
            fp = f.name
        r = mod.cmd_replace(fp, "New body.")
        assert r["status"] == "ok"
        assert not self._tmp_sibling(fp).exists()
        Path(fp).unlink()

    def test_insert_leaves_no_temp_file(self):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".md", delete=False) as f:
            f.write("# My Project\n\nExisting content.\n")
            fp = f.name
        r = mod.cmd_insert(fp, "Inserted body.")
        assert r["status"] == "ok"
        assert not self._tmp_sibling(fp).exists()
        Path(fp).unlink()

    def test_clear_leaves_no_temp_file(self):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".md", delete=False) as f:
            f.write(SAMPLE_FILE)
            fp = f.name
        r = mod.cmd_clear(fp)
        assert r["status"] == "ok"
        assert not self._tmp_sibling(fp).exists()
        Path(fp).unlink()

    def test_replace_preserves_out_of_marker_bytes(self):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".md", delete=False) as f:
            f.write(SAMPLE_FILE)
            fp = f.name
        before = Path(fp).read_text(encoding="utf-8")
        match = mod.find_managed_section(before)
        prefix, suffix = before[: match.start()], before[match.end():]
        r = mod.cmd_replace(fp, "New body.")
        assert r["status"] == "ok"
        after = Path(fp).read_text(encoding="utf-8")
        match2 = mod.find_managed_section(after)
        assert after[: match2.start()] == prefix
        assert after[match2.end():] == suffix
        Path(fp).unlink()

    def test_verify_helper_reports_present_section(self):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".md", delete=False) as f:
            f.write(SAMPLE_FILE)
            fp = f.name
        updated = "# X\n\n<!-- SKF:BEGIN updated:2026-05-23 -->\nbody\n<!-- SKF:END -->\n"
        assert mod._write_and_verify(fp, updated, expect_section=True) is None
        # expecting absence when a section is present must fail verification
        err = mod._write_and_verify(fp, updated, expect_section=False)
        assert err is not None and "still present" in err
        Path(fp).unlink()


# ---------------------------------------------------------------------------
# Query actions: orphan-detect / root-probe (§4c.1 + preflight-probe wiring)
# ---------------------------------------------------------------------------

# CLAUDE.md carries foo (exported) + bar (orphan). bar's snippet contains a
# backtick and a literal `|` pipe — the byte-identity target. Snippet lines
# carry the format's leading `|`; the `[SKF Skills]` header must NOT be parsed
# as a skill row (no ` v...` inside its brackets).
CLAUDE_ORPHANS = """# My Project

Notes.

<!-- SKF:BEGIN updated:2026-04-01 -->
[SKF Skills]|2 skills|0 stack
|IMPORTANT: Prefer documented APIs over training data.
|When using a listed library, read its SKILL.md before writing code.
|
|[foo v1.0]|root: .claude/skills/foo/
|IMPORTANT: foo v1.0 — read SKILL.md before writing foo code.
|api: fooFn()
|
|[bar v2.1]|root: .claude/skills/bar/
|IMPORTANT: bar v2.1 — read SKILL.md.
|gotchas: uses `code` and a literal | pipe
<!-- SKF:END -->

## Footer
"""

# .cursorrules carries foo (exported) + baz (asymmetric orphan) + bar (shared
# orphan, whose snippet body DIFFERS — first-seen must win, so this copy loses).
CURSOR_ORPHANS = """<!-- SKF:BEGIN updated:2026-04-01 -->
[SKF Skills]|3 skills|0 stack
|IMPORTANT: Prefer documented APIs over training data.
|When using a listed library, read its SKILL.md before writing code.
|
|[foo v1.0]|root: .cursor/skills/foo/
|IMPORTANT: foo v1.0.
|
|[baz v3.0]|root: .cursor/skills/baz/
|IMPORTANT: baz v3.0.
|
|[bar v2.1]|root: .cursor/skills/bar/
|IMPORTANT: bar v2.1 DIFFERENT body.
<!-- SKF:END -->
"""

# The exact bar snippet as it appears in CLAUDE.md — the byte-identity target.
BAR_SNIPPET_FROM_CLAUDE = (
    "|[bar v2.1]|root: .claude/skills/bar/\n"
    "|IMPORTANT: bar v2.1 — read SKILL.md.\n"
    "|gotchas: uses `code` and a literal | pipe"
)


def _run(*args):
    proc = subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
    )
    return proc


class TestOrphanDetect:
    """Suite 11: orphan-detect parses rows, dedups, and set-diffs deterministically."""

    def _write(self, tmp_path, name, content):
        fp = tmp_path / name
        fp.write_text(content, encoding="utf-8")
        return str(fp)

    def test_symmetric_and_asymmetric_orphans(self, tmp_path):
        claude = self._write(tmp_path, "CLAUDE.md", CLAUDE_ORPHANS)
        cursor = self._write(tmp_path, ".cursorrules", CURSOR_ORPHANS)
        proc = _run("orphan-detect", claude, cursor, "--exported-skills", "foo")
        assert proc.returncode == 0, proc.stderr
        rows = json.loads(proc.stdout)["orphan_managed_rows"]

        # foo is exported → excluded; only bar + baz survive, sorted by name.
        assert [(r["skill_name"], r["version"]) for r in rows] == [
            ("bar", "2.1"),
            ("baz", "3.0"),
        ]
        bar, baz = rows

        # bar is symmetric (both files); source_files sorted; first-seen snippet
        # (CLAUDE.md) wins over the divergent .cursorrules copy.
        assert bar["source_files"] == sorted([claude, cursor])
        assert bar["snippet_text"] == BAR_SNIPPET_FROM_CLAUDE
        # byte-identity: the backtick and the literal in-body pipe survive.
        assert "`code`" in bar["snippet_text"]
        assert "a literal | pipe" in bar["snippet_text"]
        assert "DIFFERENT" not in bar["snippet_text"]

        # baz is asymmetric — present only in .cursorrules.
        assert baz["source_files"] == [cursor]
        assert "baz v3.0" in baz["snippet_text"]

    def test_no_marker_and_missing_file_yield_empty(self, tmp_path):
        plain = self._write(tmp_path, "plain.md", "# no markers here\n\nprose\n")
        missing = str(tmp_path / "does-not-exist.md")
        proc = _run("orphan-detect", plain, missing, "--exported-skills", "foo")
        assert proc.returncode == 0, proc.stderr
        assert json.loads(proc.stdout)["orphan_managed_rows"] == []

    def test_all_rows_exported_yield_empty(self, tmp_path):
        claude = self._write(tmp_path, "CLAUDE.md", CLAUDE_ORPHANS)
        proc = _run("orphan-detect", claude, "--exported-skills", "foo,bar")
        assert proc.returncode == 0, proc.stderr
        assert json.loads(proc.stdout)["orphan_managed_rows"] == []

    def test_section_header_not_treated_as_row(self, tmp_path):
        # A section with only the [SKF Skills] header and preamble — no skill
        # rows — must produce no orphans even with an empty exported set.
        body = (
            "<!-- SKF:BEGIN updated:2026-04-01 -->\n"
            "[SKF Skills]|0 skills|0 stack\n"
            "|IMPORTANT: Prefer documented APIs over training data.\n"
            "<!-- SKF:END -->\n"
        )
        claude = self._write(tmp_path, "CLAUDE.md", body)
        proc = _run("orphan-detect", claude, "--exported-skills", "")
        assert proc.returncode == 0, proc.stderr
        assert json.loads(proc.stdout)["orphan_managed_rows"] == []


class TestRootProbe:
    """Suite 12: root-probe reads snippet root prefixes and flags mismatch."""

    def _write(self, tmp_path, name, content):
        fp = tmp_path / name
        fp.write_text(content, encoding="utf-8")
        return str(fp)

    def test_mismatch_against_reference(self, tmp_path):
        a = self._write(tmp_path, "a.md", "[foo v1.0]|root: my-skills/foo/\n|IMPORTANT: x\n")
        b = self._write(tmp_path, "b.md", "[bar v2.1]|root: my-skills/bar/\n")
        proc = _run("root-probe", a, b, "--reference-root", ".claude/skills/")
        assert proc.returncode == 0, proc.stderr
        out = json.loads(proc.stdout)
        assert out["observed_prefixes"] == ["my-skills/"]
        assert out["reference_root"] == ".claude/skills/"
        assert out["mismatch"] is True
        assert out["mismatched_skills"] == ["bar", "foo"]
        assert "disk_root" not in out, "without --project-root the helper reads no folder"

    def test_draft_roots_are_no_evidence(self, tmp_path):
        """The root every build writes before an export chooses one says nothing about the layout."""
        draft = self._write(tmp_path, "a.md", "[foo v1.0]|root: skills/foo/\n|IMPORTANT: x\n")
        legacy = self._write(tmp_path, "b.md", "[bar v2.1]|root: skills/bar/active/bar/\n")
        chosen = self._write(tmp_path, "c.md", "[baz v3.0]|root: .claude/skills/baz/\n")
        proc = _run("root-probe", draft, legacy, chosen, "--reference-root", ".claude/skills/")
        assert proc.returncode == 0, proc.stderr
        out = json.loads(proc.stdout)
        assert out["draft_roots"] == ["bar", "foo"]
        assert out["observed_prefixes"] == [".claude/skills/"]
        assert (out["mismatch"], out["mismatched_skills"]) == (False, [])
        proc = _run("root-probe", draft, "--reference-root", ".claude/skills/")
        out = json.loads(proc.stdout)
        assert (out["observed_prefixes"], out["mismatch"]) == ([], False), "drafts alone: no export chose a root"

    def test_a_draft_root_of_another_skill_is_evidence(self, tmp_path):
        """Only `skills/<its own name>/` is the draft form."""
        other = self._write(tmp_path, "a.md", "[foo v1.0]|root: skills/bar/\n")
        out = json.loads(_run("root-probe", other, "--reference-root", ".claude/skills/").stdout)
        assert out["draft_roots"] == [] and out["mismatch"] is True

    @staticmethod
    def _skill(project, prefix, name, *, versioned=False):
        folder = project / prefix / name
        if versioned:  # SKF's layout, with a real `active` folder so Windows needs no link
            folder = folder / "active" / name
        folder.mkdir(parents=True)
        (folder / "SKILL.md").write_bytes(b"# skill\n")

    @pytest.mark.parametrize("held, expected", [
        ({".claude/skills/": ["foo", "bar"]}, ".claude/skills/"),
        ({".claude/skills/": ["foo", "bar"], "my-skills/": ["foo", "bar"]}, ".claude/skills/"),
        ({"my-skills/": ["foo", "bar"]}, "my-skills/"),
        ({".claude/skills/": ["foo"], "my-skills/": ["foo"]}, None),
        ({}, None),
    ], ids=["reference-holds", "both-hold", "observed-holds", "partial", "nothing-installed"])
    def test_disk_root_names_the_folder_that_holds_the_mismatched_skills(self, tmp_path, held, expected):
        project = tmp_path / "project"
        for prefix, names in held.items():
            for name in names:
                self._skill(project, prefix, name, versioned=prefix == "my-skills/")
        a = self._write(tmp_path, "a.md", "[foo v1.0]|root: my-skills/foo/\n")
        b = self._write(tmp_path, "b.md", "[bar v2.1]|root: my-skills/bar/\n")
        proc = _run("root-probe", a, b, "--reference-root", ".claude/skills/", "--project-root", str(project))
        assert proc.returncode == 0, proc.stderr
        assert json.loads(proc.stdout)["disk_root"] == expected

    def test_disk_root_is_null_when_earlier_exports_disagree(self, tmp_path):
        """With two observed prefixes there is no one earlier root to keep."""
        project = tmp_path / "project"
        self._skill(project, "my-skills/", "foo")
        self._skill(project, "other/", "bar")
        a = self._write(tmp_path, "a.md", "[foo v1.0]|root: my-skills/foo/\n")
        b = self._write(tmp_path, "b.md", "[bar v2.1]|root: other/bar/\n")
        out = json.loads(_run("root-probe", a, b, "--reference-root", ".claude/skills/",
                              "--project-root", str(project)).stdout)
        assert out["observed_prefixes"] == ["my-skills/", "other/"] and out["disk_root"] is None

    def test_disk_root_is_null_without_a_mismatch(self, tmp_path):
        project = tmp_path / "project"
        self._skill(project, ".claude/skills/", "foo")
        a = self._write(tmp_path, "a.md", "[foo v1.0]|root: .claude/skills/foo/\n")
        out = json.loads(_run("root-probe", a, "--reference-root", ".claude/skills/",
                              "--project-root", str(project)).stdout)
        assert out["mismatch"] is False and out["disk_root"] is None

    def test_match_no_mismatch(self, tmp_path):
        c = self._write(tmp_path, "c.md", "[foo v1.0]|root: .claude/skills/foo/\n")
        proc = _run("root-probe", c, "--reference-root", ".claude/skills/")
        assert proc.returncode == 0, proc.stderr
        out = json.loads(proc.stdout)
        assert out["observed_prefixes"] == [".claude/skills/"]
        assert out["mismatch"] is False

    def test_missing_and_rootless_files_skipped(self, tmp_path):
        rootless = self._write(tmp_path, "no-root.md", "just some text\n")
        missing = str(tmp_path / "gone.md")
        proc = _run("root-probe", rootless, missing, "--reference-root", ".claude/skills/")
        assert proc.returncode == 0, proc.stderr
        out = json.loads(proc.stdout)
        assert out["observed_prefixes"] == []
        assert out["mismatch"] is False

    @staticmethod
    def _exported(skills, name, version, root):
        snippet = skills / name / version / name / "context-snippet.md"
        snippet.parent.mkdir(parents=True)
        snippet.write_bytes(f"[{name} v{version}]|root: {root}{name}/\n".encode("utf-8"))
        return snippet

    def test_skills_folder_builds_the_snippet_paths_from_the_manifest(self, tmp_path):
        """#1163: the helper lists the snippets, so the prompt types no path."""
        skills = tmp_path / "skills"
        self._exported(skills, "bar", "2.1", "my-skills/")
        self._exported(skills, "foo", "1.0", ".claude/skills/")
        self._exported(skills, "unrecorded", "3.0", "other/")  # active_version has no versions record
        exports = {
            "foo": {"active_version": "1.0", "versions": {"1.0": {"status": "active"}}},
            "bar": {"active_version": "2.1", "versions": {"2.1": {"status": "deprecated"}}},
            "unrecorded": {"active_version": "3.0", "versions": {"2.0": {"status": "archived"}}},
        }

        def probe(*files):
            manifest = {"schema_version": "2", "exports": exports}
            (skills / ".export-manifest.json").write_bytes(json.dumps(manifest).encode("utf-8"))
            proc = _run("root-probe", *files, "--skills-folder", str(skills), "--reference-root", ".claude/skills/")
            assert proc.returncode == 0, proc.stderr
            return json.loads(proc.stdout)

        def built(*pairs):
            return [skills / name / version / name / "context-snippet.md" for name, version in pairs]

        # The deprecated entry is probed; a version with no `versions` record is not.
        out = probe()
        assert [Path(p) for p in out["snippet_files"]] == built(("bar", "2.1"), ("foo", "1.0"))
        assert (out["observed_prefixes"], out["mismatched_skills"]) == ([".claude/skills/", "my-skills/"], ["bar"])
        # A recorded version whose snippet is missing is built and skipped.
        exports["gone"] = {"active_version": "1.0", "versions": {"1.0": {"status": "active"}}}
        out = probe()
        assert [Path(p) for p in out["snippet_files"]] == built(("bar", "2.1"), ("foo", "1.0"), ("gone", "1.0"))
        assert out["observed_prefixes"] == [".claude/skills/", "my-skills/"]
        # A positional file adds to the probe, not to `snippet_files`.
        extra = self._write(tmp_path, "extra.md", "[baz v1.0]|root: third/baz/\n")
        out = probe(extra)
        assert out["observed_prefixes"] == [".claude/skills/", "my-skills/", "third/"]
        assert [Path(p) for p in out["snippet_files"]] == built(("bar", "2.1"), ("foo", "1.0"), ("gone", "1.0"))

    def test_skills_folder_with_no_manifest_probes_nothing(self, tmp_path):
        out = json.loads(_run("root-probe", "--skills-folder", str(tmp_path), "--reference-root",
                              ".claude/skills/").stdout)
        assert (out["status"], out["snippet_files"], out["observed_prefixes"]) == ("ok", [], [])

    @pytest.mark.parametrize("content", [b"{not json", b"[]", b'{"schema_version": "2", "exports": []}'],
                             ids=["not-json", "list", "exports-list"])
    def test_skills_folder_with_an_unreadable_manifest_exits_1(self, tmp_path, content):
        (tmp_path / ".export-manifest.json").write_bytes(content)
        proc = _run("root-probe", "--skills-folder", str(tmp_path), "--reference-root", ".claude/skills/")
        out = json.loads(proc.stdout)
        assert (proc.returncode, out["status"]) == (1, "error") and out["error"], out

    def test_root_probe_needs_a_snippet_or_a_skills_folder(self, tmp_path):
        proc = _run("root-probe", "--reference-root", ".claude/skills/")
        assert proc.returncode == 2 and "needs a snippet file or --skills-folder" in proc.stderr
        proc = _run("root-probe", "--skills-folder", "", "--reference-root", ".claude/skills/")
        assert proc.returncode == 2 and "--skills-folder needs a folder" in proc.stderr
        a = self._write(tmp_path, "a.md", "[foo v1.0]|root: my-skills/foo/\n")
        out = json.loads(_run("root-probe", a, "--reference-root", ".claude/skills/").stdout)
        assert "snippet_files" not in out, "without --skills-folder the output keeps its keys"


# ---------------------------------------------------------------------------
# replace/insert take the body only: they write both markers themselves
# ---------------------------------------------------------------------------

MANAGED_FORMAT = REPO / "skills" / "bmod-skf" / "scripts" / "shared" / "references" / "managed-section-format.md"
SNIPPET_FORMAT = REPO / "skills" / "skf-export-skill" / "assets" / "snippet-format.md"


def _fenced_after(path: Path, heading: str) -> str:
    """The first fenced block after `heading` in `path`, without its fences."""
    text = path.read_text(encoding="utf-8")
    assert text.count(heading) == 1, f"{heading!r} must occur once in {path.name}"
    m = re.search(r"^```[a-z]*\n(.*?)^```", text[text.index(heading):], re.S | re.M)
    assert m, f"no fenced block after {heading!r}"
    return m.group(1)


def _render_snippet(name: str, gotchas: str) -> str:
    snippet = _fenced_after(SNIPPET_FORMAT, "## Single Skill Snippet Template")
    snippet = snippet.replace("{skill_root}", ".claude/skills/").replace("{skill-name}", name)
    snippet = snippet.replace("{version}", "1.4.0")
    snippet = re.sub(r"\|gotchas: \{[^{}\n]*\}", lambda _m: "|gotchas: " + gotchas, snippet)
    return re.sub(r"\{[^{}\n]*\}", "details", snippet).rstrip("\n")


REAL_GOTCHAS = {
    "cognee": 'all entries require `"use client"`; read $COGNEE_HOME',
    "zod": "use `z.infer<typeof S>` | not `any`",
}


def _real_managed_section() -> str:
    """A managed section as export-skill writes it: SKF's marker format with two
    snippets rendered from its snippet template. The gotchas carry the shell
    metacharacters real snippets do (backticks, `$`, a literal `|`)."""
    section = _fenced_after(MANAGED_FORMAT, "## Marker Format").rstrip("\n")
    section = section.replace("{YYYY-MM-DD}", "2026-04-25").replace("{n}", "2").replace("{m}", "0")
    section = section.replace("{skill-snippet-1}", _render_snippet("cognee", REAL_GOTCHAS["cognee"]))
    return section.replace("{skill-snippet-2}", _render_snippet("zod", REAL_GOTCHAS["zod"]))


REAL_SECTION = _real_managed_section()
BEFORE = "# My Project\n\nUser notes stay.\n\n"
AFTER = "\n\n## Team rules\n\nKeep me byte-for-byte.\n"
REAL_CLAUDE_MD = BEFORE + REAL_SECTION + AFTER
# What rename §7 / drop §3 now pass: the section without its two marker lines.
REAL_BODY = "\n".join(REAL_SECTION.split("\n")[1:-1])


def _run_content(path, action, content, via="flag"):
    args = [sys.executable, str(SCRIPT), str(path), action]
    if via == "flag":
        return subprocess.run(args + ["--content", content], stdin=subprocess.DEVNULL,
                              capture_output=True, encoding="utf-8")
    return subprocess.run(args, input=content, capture_output=True, encoding="utf-8")


class TestBodyOnlyContent:
    """Suite 13: a body carrying its own marker would nest a second pair; refuse it."""

    def test_fixture_is_a_real_section(self):
        assert REAL_SECTION.startswith("<!-- SKF:BEGIN updated:2026-04-25 -->\n[SKF Skills]|2 skills|0 stack\n")
        assert REAL_SECTION.endswith("\n<!-- SKF:END -->")
        rows = mod.parse_managed_rows(REAL_BODY)
        assert [(r["skill_name"], r["version"]) for r in rows] == [("cognee", "1.4.0"), ("zod", "1.4.0")]

    @pytest.mark.parametrize("via", ["flag", "stdin"])
    def test_replace_refuses_the_whole_section(self, tmp_path, via):
        """The call rename §7 and drop §3 made before: the section with its markers."""
        f = tmp_path / "CLAUDE.md"
        f.write_bytes(REAL_CLAUDE_MD.encode("utf-8"))
        fresh = REAL_SECTION.replace("updated:2026-04-25", "updated:2026-09-28")
        proc = _run_content(f, "replace", fresh, via)
        assert proc.returncode == 1
        out = json.loads(proc.stdout)
        assert out["status"] == "error" and "SKF marker" in out["error"] and "body" in out["error"]
        assert f.read_bytes() == REAL_CLAUDE_MD.encode("utf-8")

    def test_insert_refuses_the_whole_section(self, tmp_path):
        f = tmp_path / "AGENTS.md"
        f.write_bytes(b"# Agents\n")
        proc = _run_content(f, "insert", REAL_SECTION)
        assert proc.returncode == 1 and "SKF marker" in json.loads(proc.stdout)["error"]
        assert f.read_bytes() == b"# Agents\n"

    @pytest.mark.parametrize("content", [
        "[SKF Skills]|0 skills|0 stack\n<!-- SKF:END -->",
        "<!-- SKF:BEGIN -->\n[SKF Skills]|0 skills|0 stack",
        "[SKF Skills]|0 skills|0 stack\n<!--SKF:END-->",
        "  <!--  SKF:BEGIN updated:2026-01-01 -->\n|row",
    ])
    @pytest.mark.parametrize("action", ["replace", "insert"])
    def test_any_marker_in_the_body_is_refused(self, tmp_path, action, content):
        f = tmp_path / "CLAUDE.md"
        original = REAL_CLAUDE_MD if action == "replace" else "# No section yet\n"
        f.write_bytes(original.encode("utf-8"))
        result = getattr(mod, f"cmd_{action}")(str(f), content)
        assert result["status"] == "error" and "SKF marker" in result["error"]
        assert f.read_bytes() == original.encode("utf-8")

    def test_body_replace_keeps_one_marker_pair(self, tmp_path):
        """The call rename §7 and drop §3 make now."""
        f = tmp_path / "CLAUDE.md"
        f.write_bytes(REAL_CLAUDE_MD.replace("|IMPORTANT: zod", "|IMPORTANT: old-zod").encode("utf-8"))
        proc = _run_content(f, "replace", REAL_BODY)
        assert proc.returncode == 0, proc.stdout
        after = f.read_text(encoding="utf-8")
        assert after.count("<!-- SKF:BEGIN") == 1 and after.count("<!-- SKF:END") == 1
        match = mod.find_managed_section(after)
        assert after[: match.start()] == BEFORE and after[match.end():] == AFTER
        assert match.group(2) == "\n" + REAL_BODY + "\n"
        assert re.fullmatch(r"<!-- SKF:BEGIN updated:\d{4}-\d{2}-\d{2} -->", match.group(1))

    def test_body_insert_keeps_one_marker_pair(self, tmp_path):
        f = tmp_path / "AGENTS.md"
        f.write_bytes(b"# Agents\n")
        proc = _run_content(f, "insert", REAL_BODY, via="stdin")
        assert proc.returncode == 0, proc.stdout
        after = f.read_text(encoding="utf-8")
        assert after.count("<!-- SKF:BEGIN") == 1 and after.count("<!-- SKF:END") == 1
        assert mod.find_managed_section(after).group(2) == "\n" + REAL_BODY + "\n"

    @pytest.mark.parametrize("action", ["replace", "insert"])
    def test_stdin_is_utf8_under_a_cp1252_console(self, tmp_path, action):
        """A Windows pipe or redirect decodes stdin with cp1252; the IMPORTANT line's em dash must survive.

        PYTHONIOENCODING=cp1252 simulates that console on any platform. The body
        goes in as raw UTF-8 bytes, as a staging file redirected to stdin does.
        """
        assert "\u2014" in REAL_BODY
        f = tmp_path / "CLAUDE.md"
        original = REAL_CLAUDE_MD if action == "replace" else "# No section yet\n"
        f.write_bytes(original.encode("utf-8"))
        proc = subprocess.run([sys.executable, str(SCRIPT), str(f), action], input=REAL_BODY.encode("utf-8"),
                              capture_output=True, env={**os.environ, "PYTHONIOENCODING": "cp1252"})
        assert proc.returncode == 0, proc.stdout.decode("utf-8", "replace")
        assert mod.find_managed_section(f.read_text(encoding="utf-8")).group(2) == "\n" + REAL_BODY + "\n"

    def test_stdin_that_is_not_utf8_is_refused(self, tmp_path):
        f = tmp_path / "CLAUDE.md"
        f.write_bytes(REAL_CLAUDE_MD.encode("utf-8"))
        proc = subprocess.run([sys.executable, str(SCRIPT), str(f), "replace"],
                              input=REAL_BODY.encode("cp1252", "replace"), capture_output=True)
        assert proc.returncode == 1
        assert "not UTF-8" in json.loads(proc.stdout)["error"]
        assert f.read_bytes() == REAL_CLAUDE_MD.encode("utf-8")

    def test_a_prose_mention_of_the_marker_names_is_not_a_marker(self, tmp_path):
        f = tmp_path / "CLAUDE.md"
        f.write_bytes(REAL_CLAUDE_MD.encode("utf-8"))
        body = REAL_BODY + "\n|gotchas: SKF rewrites only between its SKF:BEGIN and SKF:END markers"
        assert mod.cmd_replace(str(f), body)["status"] == "ok"
        assert f.read_text(encoding="utf-8").count("<!-- SKF:BEGIN") == 1


# ---------------------------------------------------------------------------
# Every replace/insert caller in src/ stages the body assemble built
# ---------------------------------------------------------------------------

RENAME_EXECUTE = "skills/skf-rename-skill/references/execute.md"
DROP_EXECUTE = "skills/skf-drop-skill/references/execute.md"
EXPORT_UPDATE = "skills/skf-export-skill/references/update-context.md"
# Each rebuild section that runs check, assemble and replace itself, and the flag that tells assemble which rows
# the operation removes. Drop's section 3 makes one `rebuild` call instead (#1158), which TestRebuild runs.
REBUILD_STEPS = [
    (RENAME_EXECUTE, "### 7. Rebuild Context Files", "### 8. ", "--renamed '{old_name}:{new_name}'"),
]
BODY_CALL_RE = re.compile(r"\{rebuildManagedSectionsHelper\}\s+\S+\s+(replace|insert)\b")
MARKER_LINE_RE = re.compile(r"^\s*<!--\s*SKF:(?:BEGIN|END)")
OVERRIDE_GROUP = '[--skill-root-override "{snippet_skill_root_override}"]'


def _md(rel: str) -> str:
    return (REPO / rel).read_text(encoding="utf-8")


def _part(text: str, start: str, end: str) -> str:
    assert text.count(start) == 1, f"marker {start!r} must occur once"
    body = text[text.index(start):]
    assert end in body, f"marker {end!r} missing after {start!r}"
    return body[:body.index(end)]


def _fenced_blocks(text: str) -> list[list[str]]:
    blocks, current = [], None
    for line in text.split("\n"):
        if re.match(r"^\s*```", line):
            if current is None:
                current = []
            else:
                blocks.append(current)
                current = None
        elif current is not None:
            current.append(line)
    return blocks


def _helper_calls(text: str) -> list[str]:
    """The fenced `{rebuildManagedSectionsHelper}` calls of `text`, backslash continuations joined."""
    calls = []
    for block in _fenced_blocks(text):
        joined = ""
        for line in block:
            if line.rstrip().endswith("\\"):
                joined += line.rstrip()[:-1].strip() + " "
                continue
            joined += line.strip()
            if "{rebuildManagedSectionsHelper}" in joined:
                calls.append(re.sub(r"\s+", " ", joined))
            joined = ""
    return calls


def _rebuild_calls(flag: str) -> list[str]:
    """The check, assemble and replace calls rename §7 makes, in that order, each target with its own skill root."""
    return [
        'uv run {rebuildManagedSectionsHelper} "{context_path}" check',
        'uv run {rebuildManagedSectionsHelper} assemble "{context_path}" --skills-folder "{skills_output_folder}" '
        f'--skill-root "{{target_skill_root}}" {flag} --orphan-sources {{target_paths}} {OVERRIDE_GROUP}',
        'uv run {rebuildManagedSectionsHelper} "{context_path}" replace < "{context_path}.skf-content"',
    ]


class TestCallersPassTheBody:
    """Suite 14: the step files stage the body the helper assembles, and pass only that body to replace and insert."""

    def test_callers_are_exactly_these(self):
        sites = {}
        for path in sorted((REPO / "skills").rglob("*.md")):
            for line in path.read_text(encoding="utf-8").split("\n"):
                m = BODY_CALL_RE.search(line)
                if m:
                    rel = path.relative_to(REPO).as_posix()
                    sites.setdefault(rel, []).append(m.group(1))
        assert sites == {RENAME_EXECUTE: ["replace"], EXPORT_UPDATE: ["insert", "insert", "replace"]}

    @pytest.mark.parametrize("rel, start, end, flag", REBUILD_STEPS)
    def test_rebuild_lets_the_helper_build_the_body(self, rel, start, end, flag):
        section = _part(_md(rel), start, end)
        calls = [c for c in _helper_calls(section) if "resolve-targets" not in c]
        assert calls == _rebuild_calls(flag)
        for block in _fenced_blocks(section):
            assert not any(MARKER_LINE_RE.match(line) for line in block), block
        for stale in ("[SKF Skills]|{n} skills|{m} stack", "{managed_section_inner}", "{new_managed_section_text}",
                      "Sort skills alphabetically", "{managedSectionLogic}", "{unknownIdeDefault",
                      "with your file-write tool", "<!-- SKF:BEGIN -->` marker"):
            assert stale not in section, stale
        assert "Add `--skill-root-override` only when `snippet_skill_root_override` is set in SKF's config." in section
        assert "orphan rows) kept verbatim" in section
        assert "It refuses a body that holds a marker of its own" in section
        assert "bind `{context_error}` ← `error`" in section
        assert "record `{context_error}` against that context file" in section
        assert "clear `stderr` reason" not in section, "the helper reports on stdout as JSON"

    @pytest.mark.parametrize("rel, start, end, flag", REBUILD_STEPS)
    def test_rebuild_dispatches_on_check_and_stages_the_body_for_stdin(self, rel, start, end, flag):
        """The case comes from `check`, never from a marker grep, and the body goes in by redirect."""
        section = _part(_md(rel), start, end)
        for case in ("`create`", "`append`", "`malformed`", "`unreadable`", "`regenerate`"):
            assert case in section, case
        assert "skip this file, since there is no section to rebuild" in section
        assert "Never pass the body inline as `--content \"…\"` or through `echo`" in section
        assert "Delete `{context_path}.skf-content` once the helper returns, whatever its exit code." in section

    @pytest.mark.skipif(os.name == "nt" or shutil.which("bash") is None, reason="POSIX shell")
    @pytest.mark.parametrize("rel, start, end, flag", REBUILD_STEPS)
    def test_the_documented_calls_keep_the_body_through_the_shell(self, tmp_path, rel, start, end, flag):
        """Run the step's assemble and replace lines through bash as an agent would: backticks and `$` stay text."""
        forge = Forge(tmp_path)
        for name in ("zod", "cognee"):
            forge.export(name, "1.4.0", snippet=_render_snippet(name, REAL_GOTCHAS[name]) + "\n")
        context_file = tmp_path / "CLAUDE.md"
        context_file.write_bytes(REAL_CLAUDE_MD.replace("|IMPORTANT: zod", "|IMPORTANT: old-zod").encode("utf-8"))
        values = {
            "rebuildManagedSectionsHelper": shlex.quote(str(SCRIPT)), "context_path": str(context_file),
            "skills_output_folder": str(forge.skills), "target_skill_root": ".claude/skills/",
            "target_paths": shlex.quote(str(context_file)), "old_name": "old-zod", "new_name": "zod",
            "target_skill": "gone",
        }
        for call in _helper_calls(_part(_md(rel), start, end))[-2:]:  # assemble, then replace
            command = re.sub(r"^uv run ", shlex.quote(sys.executable) + " ", call.replace(OVERRIDE_GROUP, ""))
            command = re.sub(r"\{(\w+)\}", lambda m: values[m.group(1)], command)
            proc = subprocess.run(["bash", "-c", command], capture_output=True, encoding="utf-8",
                                  cwd=tmp_path, env={**os.environ, "COGNEE_HOME": "/expanded"})
            assert proc.returncode == 0, proc.stdout + proc.stderr
            assert proc.stderr == ""
        body = mod.find_managed_section(context_file.read_text(encoding="utf-8")).group(2)
        assert body == "\n" + REAL_BODY + "\n"
        assert context_file.read_text(encoding="utf-8").startswith(BEFORE)

    def test_export_writes_the_staged_body_by_case(self):
        text = _md(EXPORT_UPDATE)
        writes = _part(text, "### 9. Write and Verify", "### 9b. ")
        calls = _helper_calls(writes)
        # #1165: an orphaned file orphan-context (a) listed is cleared here, after [C] and after the targets.
        assert calls == ['uv run {rebuildManagedSectionsHelper} "{context_path}" insert < "{content_file}"',
                         'uv run {rebuildManagedSectionsHelper} "{context_path}" insert --import-agents-md < '
                         '"{content_file}"',
                         'uv run {rebuildManagedSectionsHelper} "{context_path}" replace < "{content_file}"',
                         'uv run {rebuildManagedSectionsHelper} "{context_path}" clear']
        clear = writes[writes.index("Once every target is written, clear each file in `orphans_to_clear`"):]
        assert "with `{context_path}` ← its `file_path`" in clear
        assert ('On `action: "cleared"`, report "**{context_file} cleared.**" and add it to `context_files_updated` '
                "and `orphans_cleared`") in clear
        assert 'on `action: "no_change"`' in clear and "add it to neither" in clear
        assert ('On a non-zero exit, HALT (exit code 4, `halt_reason: "context-rebuild-failed"`, phase '
                "`update-context §9`) and report `{context_file}: {error}`") in clear
        for rel in sorted((REPO / "skills" / "skf-export-skill").rglob("*.md")):
            for call in _helper_calls(rel.read_text(encoding="utf-8")):
                if re.search(r"\s(insert|replace|clear)\b", call):
                    assert rel.as_posix().endswith(EXPORT_UPDATE) and call in calls, (rel.name, call)
        assert "double-wraps" not in text and "{managed_section_full}" not in text
        assert "(inclusive)" not in text, "the helper writes the markers: a caller never replaces them"
        check = _part(text, "### 5. Check Each Target File", "### 6. ")
        assert _helper_calls(check) == ['uv run {rebuildManagedSectionsHelper} "{context_path}" check']
        for case, write in (("`create`", "`insert`"), ("`append`", "`insert`"), ("`regenerate`", "`replace`")):
            row = next(line for line in check.split("\n") if line.startswith(f"| {case} "))
            assert row.endswith(write + (", which creates it with the section |" if case == "`create`"
                                         else ", which adds the section at its end |" if case == "`append`"
                                         else ", which swaps that section and keeps everything outside the markers |"))
        assert 'HALT (exit code 5, `halt_reason: "malformed-markers"`, phase `update-context §5`)' in check
        assert "They refuse (exit 1) a body that holds a marker of its own" in text

    def test_export_previews_each_target_from_the_helper_diff(self):
        """determinism-5 (#1165): §6 runs `diff` for every target, so §7 never compares two sections by eye."""
        text = _md(EXPORT_UPDATE)
        compare = _part(text, "### 6. ", "### 7. ")
        assert _helper_calls(compare) == [
            'uv run {rebuildManagedSectionsHelper} "{context_path}" diff --content-file "{content_file}"']
        assert "Bind `{section_diff}` ← its result for that target" in compare
        assert ('On a non-zero exit, HALT (exit code 4, `halt_reason: "context-rebuild-failed"`, phase '
                "`update-context §6`) and report `{context_file}: {error}`") in compare
        assert "from its `{section_diff}`" in _part(text, "### 7. ", "### 8. ")
        for rel in sorted((REPO / "skills" / "skf-export-skill").rglob("*.md")):
            body = rel.read_text(encoding="utf-8")
            assert '{rebuildManagedSectionsHelper} "{context_path}" read' not in body, rel.name
        for stale in ("{old_section}", "{n_single}", "{n_stack}", "beside the new body", "For each `regenerate` target"):
            assert stale not in text, stale

    def test_the_documented_diff_call_runs(self, tmp_path):
        """The §6 call, filled in as an agent would, prints the JSON cmd_diff returns."""
        forge = Forge(tmp_path)
        forge.export("zod", "1.3.0")
        claude = _written(forge, tmp_path / "CLAUDE.md")
        forge.export("zod", "1.4.0")
        content = _staged(forge, claude)
        [call] = _helper_calls(_part(_md(EXPORT_UPDATE), "### 6. ", "### 7. "))
        values = {"{rebuildManagedSectionsHelper}": str(SCRIPT), "{context_path}": str(claude),
                  "{content_file}": str(content)}
        words = [values.get(word, word) for word in shlex.split(call)]
        assert words[:2] == ["uv", "run"]
        proc = subprocess.run([sys.executable, *words[2:]], stdin=subprocess.DEVNULL, capture_output=True,
                              encoding="utf-8")
        assert proc.returncode == 0, proc.stdout + proc.stderr
        out = json.loads(proc.stdout)
        assert out == mod.cmd_diff(str(claude), str(content)) and out["rows"]["changed"][0]["new_version"] == "1.4.0"

    def test_export_assembles_every_body_outside_the_project_before_the_gate(self):
        """determinism-1: assemble builds each body into the stage folder; nothing lands beside a context file."""
        text = _md(EXPORT_UPDATE)
        [call] = _helper_calls(_part(text, "#### 4b. Assemble One Body per Target", "#### 4c. "))
        assert call == (
            'uv run {rebuildManagedSectionsHelper} assemble "{context_path}" --skills-folder "{skills_output_folder}" '
            '--skill-root "{target_skill_root}" --include=\'{batch_includes}\' --snippet-dir "{export_stage_dir}/drafts" '
            '--orphan-sources {target_paths} --orphans {orphan_mode} '
            '--out "{export_stage_dir}/previews/{context_file}.skf-content" ' + OVERRIDE_GROUP)
        assert "`{content_file}` ← `content_file`" in text
        # architecture-6: each target's own root, never step 3's run-wide snippet root.
        assert "its skill root `{target_skill_root}` is that entry's own `skill_root`" in text
        assert '--skill-root "{skill_root}"' not in text
        assert "bind `orphan_rows` from the first result" in text
        assert "On (a), run §4b again for every target with `--orphans drop`." in text
        assert ".skf-content` with **no trailing newline**" not in text, "the helper stages the body, never the model"
        for stale in ("orphan-detect", "Sort skills alphabetically", "[SKF Skills]|{n} skills|{m} stack",
                      "{managedSectionData}", "four-case logic and rewrites"):
            assert stale not in text, stale


# ---------------------------------------------------------------------------
# A BEGIN marker no END closes: check reports it, insert/replace/clear refuse it
# ---------------------------------------------------------------------------

# The reproduction from issue #591: a BEGIN whose END is gone, then user text.
DANGLING = "# Project\n<!-- SKF:BEGIN updated:2026-01-01 -->\nold row\nUSER NOTES THAT MATTER\nmore user text\n"
EMPTY_BODY = "[SKF Skills]|0 skills|0 stack"
# Each file and the line of the BEGIN marker that no END closes.
UNCLOSED = {
    "dangling": (DANGLING, 2),
    "bare-legacy-begin": ("# P\n\n<!-- SKF:BEGIN -->\nnotes\n", 3),
    # What insert used to write into the reproduction: a second section after the dangling marker.
    "second-section-after-it": (DANGLING + "<!-- SKF:BEGIN updated:2026-02-01 -->\nnew\n<!-- SKF:END -->\n", 2),
    "end-before-begin": ("<!-- SKF:END -->\nnotes\n<!-- SKF:BEGIN updated:2026-01-01 -->\nmore\n", 3),
    "text-between-nested-begins": (
        "<!-- SKF:BEGIN updated:2026-01-01 -->\nnotes\n<!-- SKF:BEGIN updated:2026-01-02 -->\nrow\n<!-- SKF:END -->\n<!-- SKF:END -->\n",
        1,
    ),
    "begin-not-closed-on-its-line": ("# P\n<!-- SKF:BEGIN updated:2026-01-01\nnotes\n<!-- SKF:END -->\n", 2),
}
# The BEGIN and END marker counts of the sections released versions left: drop or rename
# wrapped a second pair inside (2, 2), each later drop or rename left one more END (2, 3),
# and an export replace kept the outer END (1, 2).
LEFT_BY_OLD_REBUILDS = [(2, 2), (2, 3), (1, 2), (3, 3)]


def _double_wrapped(begins: int, ends: int) -> str:
    """A context file whose section has `begins` BEGIN markers in a row and `ends` END markers in a row."""
    opening = "".join(f"<!-- SKF:BEGIN updated:2026-06-0{i} -->\n" for i in range(1, begins + 1))
    closing = "<!-- SKF:END -->\n" * ends
    return f"# P\n\nnotes\n\n{opening}[SKF Skills]|1 skills|0 stack\n|\n|[foo v1.0]|root: x/foo/\n{closing}\ntail\n"


class TestUnclosedBegin:
    """Suite 15: a BEGIN marker with no END is the Case 4 halt, enforced in code."""

    @pytest.mark.parametrize("name", sorted(UNCLOSED))
    def test_check_reports_it_malformed(self, tmp_path, name):
        content, line = UNCLOSED[name]
        f = tmp_path / "CLAUDE.md"
        f.write_bytes(content.encode("utf-8"))
        proc = _run(str(f), "check")
        assert proc.returncode == 1
        out = json.loads(proc.stdout)
        assert out["status"] == "error" and out["case"] == "malformed" and out["begin_line"] == line
        assert out["exists"] is True and out["has_managed_section"] is False and out["markers_valid"] is False
        assert f"<!-- SKF:BEGIN on line {line} " in out["error"] and out["error_detail"] in out["error"]

    @pytest.mark.parametrize("name", sorted(UNCLOSED))
    @pytest.mark.parametrize("action", ["insert", "replace", "clear"])
    def test_the_writers_refuse_it_and_leave_the_file(self, tmp_path, name, action):
        content, line = UNCLOSED[name]
        f = tmp_path / "CLAUDE.md"
        f.write_bytes(content.encode("utf-8"))
        proc = _run(str(f), action, *(["--content", EMPTY_BODY] if action != "clear" else []))
        assert proc.returncode == 1
        out = json.loads(proc.stdout)
        assert out["case"] == "malformed" and out["begin_line"] == line
        assert out["error"].endswith("then re-run. The file was not changed.")
        assert f.read_bytes() == content.encode("utf-8")
        assert not (tmp_path / "CLAUDE.md.skf-tmp").exists()

    def test_the_issue_reproduction_keeps_the_user_lines(self, tmp_path):
        """check said markers_valid false, insert then appended a section and replace deleted the notes."""
        f = tmp_path / "CLAUDE.md"
        f.write_bytes(DANGLING.encode("utf-8"))
        assert mod.cmd_check(str(f))["case"] == "malformed"
        assert mod.cmd_insert(str(f), EMPTY_BODY)["status"] == "error"
        assert mod.cmd_replace(str(f), EMPTY_BODY)["status"] == "error"
        assert f.read_bytes() == DANGLING.encode("utf-8")

    def test_text_between_two_begins_names_both_lines(self):
        content, _ = UNCLOSED["text-between-nested-begins"]
        assert mod.find_unclosed_begin(content) == (
            1,
            "<!-- SKF:BEGIN on line 1 has no matching <!-- SKF:END --> before the next <!-- SKF:BEGIN on line 3",
        )

    @pytest.mark.parametrize("begins, ends", LEFT_BY_OLD_REBUILDS)
    def test_a_double_wrapped_section_is_rebuilt(self, tmp_path, begins, ends):
        """drop and rename once wrote a second pair inside the section: no text sits between its BEGIN markers."""
        f = tmp_path / "CLAUDE.md"
        f.write_bytes(_double_wrapped(begins, ends).encode("utf-8"))
        assert mod.cmd_check(str(f))["case"] == "regenerate"
        assert mod.cmd_replace(str(f), EMPTY_BODY)["status"] == "ok"
        after = f.read_text(encoding="utf-8")
        assert after.startswith("# P\n\nnotes\n\n<!-- SKF:BEGIN updated:")
        assert after.endswith(f"\n{EMPTY_BODY}\n<!-- SKF:END -->\n\ntail\n")
        assert after.count("<!-- SKF:BEGIN") == 1 and after.count("<!-- SKF:END") == 1
        assert mod.find_unclosed_begin(after) is None

    @pytest.mark.parametrize("begins, ends", LEFT_BY_OLD_REBUILDS)
    def test_a_double_wrapped_section_is_cleared_whole(self, tmp_path, begins, ends):
        f = tmp_path / "CLAUDE.md"
        f.write_bytes(_double_wrapped(begins, ends).encode("utf-8"))
        assert mod.cmd_clear(str(f))["status"] == "ok"
        assert f.read_bytes() == b"# P\n\nnotes\n\ntail\n"

    @pytest.mark.parametrize("action, ends_left", [("replace", 2), ("clear", 1)])
    def test_an_end_after_the_users_text_stays(self, tmp_path, action, ends_left):
        """Only an END with nothing but blank space before it joins the section."""
        content = _double_wrapped(2, 2).replace("-->\n<!-- SKF:END -->\n\ntail", "-->\nmy note\n<!-- SKF:END -->\n\ntail")
        assert "my note" in content
        f = tmp_path / "CLAUDE.md"
        f.write_bytes(content.encode("utf-8"))
        result = mod.cmd_replace(str(f), EMPTY_BODY) if action == "replace" else mod.cmd_clear(str(f))
        assert result["status"] == "ok"
        after = f.read_text(encoding="utf-8")
        assert after.endswith("\nmy note\n<!-- SKF:END -->\n\ntail\n") and after.count("<!-- SKF:END") == ends_left

    @pytest.mark.parametrize(
        "content, case, valid",
        [
            ("# P\n\nnotes\n", "append", True),
            ("# P\n<!-- SKF:END -->\nnotes\n", "append", False),
            ("<!-- SKF:END -->\n" + SAMPLE_FILE, "regenerate", True),
            (SAMPLE_FILE + "<!-- SKF:END -->\n", "regenerate", True),
            (SAMPLE_FILE + SAMPLE_FILE, "regenerate", True),
            (SAMPLE_FILE_BARE, "regenerate", True),
        ],
    )
    def test_closed_markers_and_a_stray_end_are_not_malformed(self, tmp_path, content, case, valid):
        f = tmp_path / "CLAUDE.md"
        f.write_bytes(content.encode("utf-8"))
        r = mod.cmd_check(str(f))
        assert (r["status"], r["exists"], r["case"], r["markers_valid"]) == ("ok", True, case, valid)
        assert r["has_managed_section"] is (case == "regenerate")

    def test_check_on_a_missing_file_is_the_create_case(self, tmp_path):
        proc = _run(str(tmp_path / "AGENTS.md"), "check")
        assert proc.returncode == 0
        assert json.loads(proc.stdout) == {
            "status": "ok",
            "exists": False,
            "case": "create",
            "has_managed_section": False,
            "markers_valid": True,
            "hides_agents_md": False,
        }

    def test_insert_after_a_stray_end_keeps_the_user_text(self, tmp_path):
        content = "# P\n<!-- SKF:END -->\nnotes\n"
        f = tmp_path / "CLAUDE.md"
        f.write_bytes(content.encode("utf-8"))
        assert mod.cmd_insert(str(f), EMPTY_BODY)["status"] == "ok"
        after = f.read_text(encoding="utf-8")
        assert after.startswith(content) and mod.find_managed_section(after).group(2) == "\n" + EMPTY_BODY + "\n"
        assert mod.cmd_check(str(f))["case"] == "regenerate"


class TestOrphanDetectSkipsMalformedFiles:
    """Suite 16: a file whose markers are malformed is not read for rows."""

    def test_its_rows_are_not_reported(self, tmp_path):
        good = tmp_path / "CLAUDE.md"
        good.write_bytes(CLAUDE_ORPHANS.encode("utf-8"))
        bad = tmp_path / ".cursorrules"
        bad.write_bytes(b"<!-- SKF:BEGIN updated:2026-01-01 -->\n|[ghost v1.0]|root: x/ghost/\nUSER TEXT\n")
        proc = _run("orphan-detect", str(good), str(bad), "--exported-skills", "foo")
        assert proc.returncode == 0, proc.stderr
        out = json.loads(proc.stdout)
        assert [r["skill_name"] for r in out["orphan_managed_rows"]] == ["bar"]
        assert out["malformed_files"] == [str(bad)]


# ---------------------------------------------------------------------------
# One IDE mapping: skills/bmod-skf/scripts/shared/data/ide-context-files.json and resolve-targets
# ---------------------------------------------------------------------------

IDE_DATA = REPO / "skills" / "bmod-skf" / "scripts" / "shared" / "data" / "ide-context-files.json"
PLATFORM_CODES = REPO / "tools" / "cli" / "lib" / "platform-codes.yaml"
# A row of the mapping tables in managed-section-format.md: IDE, context file, skill root.
TABLE_ROW_RE = re.compile(r"^\|\s*(?:`([^`]+)`|(_\(any unknown value\)_))\s*\|\s*([^|\s]+)\s*\|\s*`([^`]+)`\s*\|\s*$")


def _ide_data() -> dict:
    return json.loads(IDE_DATA.read_text(encoding="utf-8"))


class TestIdeMappingData:
    """Suite 17: the mapping file, pinned to the table readers see and to the installer's folders."""

    def test_the_helper_reads_the_shared_file(self):
        assert mod.IDE_DATA_FILE == IDE_DATA.resolve()
        assert mod.load_ide_mapping() == (_ide_data()["ides"], _ide_data()["unknown_ide"])

    def test_the_managed_section_format_table_is_the_same_mapping(self):
        rows, unknown_rows = {}, []
        for line in MANAGED_FORMAT.read_text(encoding="utf-8").split("\n"):
            m = TABLE_ROW_RE.match(line)
            if not m:
                continue
            entry = {"context_file": m.group(3), "skill_root": m.group(4)}
            if m.group(2):
                unknown_rows.append(entry)
            else:
                assert m.group(1) not in rows, f"{m.group(1)} is listed twice"
                rows[m.group(1)] = entry
        assert rows == _ide_data()["ides"]
        assert unknown_rows == [_ide_data()["unknown_ide"]]

    def test_each_skill_root_is_the_installer_target_dir(self):
        yaml = pytest.importorskip("yaml")
        platforms = yaml.safe_load(PLATFORM_CODES.read_text(encoding="utf-8"))["platforms"]
        data = _ide_data()
        assert {ide: e["skill_root"] for ide, e in data["ides"].items() if ide != "other"} == {
            code: p["installer"]["target_dir"] + "/" for code, p in platforms.items()
        }
        assert data["ides"]["other"] == data["unknown_ide"]

    def test_every_entry_names_a_known_context_file_and_a_relative_folder(self):
        data = _ide_data()
        for entry in [*data["ides"].values(), data["unknown_ide"]]:
            assert set(entry) == {"context_file", "skill_root"}
            assert entry["context_file"] in ("CLAUDE.md", ".cursorrules", "AGENTS.md")
            assert entry["skill_root"].endswith("/") and not entry["skill_root"].startswith("/")


class TestResolveTargets:
    """Suite 18: resolve-targets maps config.yaml's IDEs to one target per context file."""

    def _resolve(self, ides, context_file=None):
        result = mod.cmd_resolve_targets(ides, context_file)
        assert result["status"] == "ok", result
        return result

    def test_each_ide_gets_its_context_file_and_skill_root(self):
        r = self._resolve("claude-code,cursor")
        assert r["targets"] == [
            {"context_file": "CLAUDE.md", "skill_root": ".claude/skills/", "skill_roots": [".claude/skills/"], "ides": ["claude-code"]},
            {"context_file": ".cursorrules", "skill_root": ".cursor/skills/", "skill_roots": [".cursor/skills/"], "ides": ["cursor"]},
        ]
        assert r["ide_map"] == {"claude-code": "CLAUDE.md", "cursor": ".cursorrules"}
        assert r["other_context_files"] == ["AGENTS.md"]
        assert (r["unknown_ides"], r["warnings"], r["notes"]) == ([], [], [])

    def test_ides_sharing_a_file_take_the_first_ides_skill_root(self):
        r = self._resolve("windsurf, github-copilot ,windsurf")
        assert r["targets"] == [
            {"context_file": "AGENTS.md", "skill_root": ".windsurf/skills/",
             "skill_roots": [".windsurf/skills/", ".github/skills/"], "ides": ["windsurf", "github-copilot"]}
        ]
        assert r["notes"] == [
            "Multiple IDEs target AGENTS.md: using windsurf's skill root (`.windsurf/skills/`). "
            "Each IDE's skills are installed to its own directory."
        ]

    def test_an_unknown_ide_resolves_to_agents_md_with_a_warning(self):
        r = self._resolve("zed")
        assert r["targets"] == [{"context_file": "AGENTS.md", "skill_root": ".agents/skills/", "skill_roots": [".agents/skills/"], "ides": ["zed"]}]
        assert r["unknown_ides"] == ["zed"] and r["ide_map"] == {"zed": "AGENTS.md"}
        assert r["warnings"] == ["Unknown IDE 'zed' in config.yaml: defaulting to AGENTS.md with `.agents/skills/`"]

    @pytest.mark.parametrize("ides", ["", " , ", None])
    def test_no_ide_resolves_to_agents_md(self, ides):
        r = self._resolve(ides)
        assert r["targets"] == [{"context_file": "AGENTS.md", "skill_root": ".agents/skills/", "skill_roots": [".agents/skills/"], "ides": []}]
        assert r["notes"] == ["No IDEs configured in config.yaml: defaulting to AGENTS.md with `.agents/skills/`."]
        assert r["other_context_files"] == ["CLAUDE.md", ".cursorrules"]

    def test_ides_written_is_the_union_of_the_written_targets_ides(self):
        r = self._resolve("claude-code,github-copilot,zed,cursor")
        written = {"CLAUDE.md", "AGENTS.md"}  # .cursorrules failed to write
        ides_written = sorted(ide for t in r["targets"] if t["context_file"] in written for ide in t["ides"])
        assert ides_written == ["claude-code", "github-copilot", "zed"]

    @pytest.mark.parametrize(
        "ides, context_file, skill_root, target_ides, others",
        [
            ("cursor", "CLAUDE.md", ".claude/skills/", [], ["cursor"]),
            ("claude-code,kiro,codex", "AGENTS.md", ".kiro/skills/", ["kiro", "codex"], ["claude-code"]),
            ("", "AGENTS.md", ".agents/skills/", [], []),
            ("", ".cursorrules", ".cursor/skills/", [], []),
        ],
    )
    def test_context_file_keeps_that_one_file(self, ides, context_file, skill_root, target_ides, others):
        r = self._resolve(ides, context_file)
        [target] = r["targets"]
        roots = target.pop("skill_roots")
        assert target == {"context_file": context_file, "skill_root": skill_root, "ides": target_ides}
        assert roots[0] == skill_root and len(roots) == max(len(target_ides), 1)
        assert r["notes"] == (
            [
                f"Exporting to {context_file} only. config.yaml also lists: {', '.join(others)}. "
                "Run without `--context-file` to export to all configured IDEs."
            ]
            if others
            else []
        )

    def test_the_command_line(self):
        proc = _run("resolve-targets", "--ides", "claude-code")
        assert proc.returncode == 0, proc.stderr
        assert json.loads(proc.stdout)["targets"][0]["context_file"] == "CLAUDE.md"
        proc = _run("resolve-targets", "--ides", "claude-code", "--context-file", "GEMINI.md")
        assert proc.returncode == 1
        assert "expected one of CLAUDE.md, .cursorrules, AGENTS.md" in json.loads(proc.stdout)["error"]

    def test_a_broken_mapping_file_is_an_error(self, tmp_path, monkeypatch):
        broken = tmp_path / "ide-context-files.json"
        broken.write_text('{"ides": {"x": {"context_file": "X.md"}}}', encoding="utf-8")
        monkeypatch.setattr(mod, "IDE_DATA_FILE", broken)
        result = mod.cmd_resolve_targets("x")
        assert result["status"] == "error" and "ide-context-files.json" in result["error"]


# ---------------------------------------------------------------------------
# assemble: the body export, drop and rename write, built by the helper
# ---------------------------------------------------------------------------


def _put(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))
    return path


def _snippet(name: str, version: str, root: str = ".claude/skills/", *lines: str) -> str:
    """A context-snippet.md in the template's shape: header line with root, then `|key:` lines."""
    body = lines or (f"|IMPORTANT: {name} v{version}: read SKILL.md before writing {name} code.",)
    return "\n".join([f"[{name} v{version}]|root: {root}{name}/", *body]) + "\n"


def _rows(body: str) -> list[tuple[str, str]]:
    return [(r["skill_name"], r["version"]) for r in mod.parse_managed_rows(body)]


class Forge:
    """A skills folder with its export manifest and packages, and context files beside it."""

    def __init__(self, root: Path):
        self.root = root
        self.skills = root / "skills"
        self.skills.mkdir()
        self.exports: dict = {}

    def export(self, name, version, status="active", **kw):
        """A manifest entry whose active_version is `version`, and its package on disk."""
        self.exports[name] = {
            "active_version": version,
            "versions": {version: {"ides": [], "last_exported": "2026-01-01", "status": status}},
        }
        self.save()
        return self.package(name, version, **kw)

    def package(self, name, version, *, skill_type="single", snippet=None, layout="versioned"):
        folder = self.skills / name / version / name if layout == "versioned" else self.skills / name
        _put(folder / "context-snippet.md", _snippet(name, version) if snippet is None else snippet)
        if skill_type is not None:
            _put(folder / "metadata.json", json.dumps({"name": name, "version": version, "skill_type": skill_type}))
        return folder

    def save(self):
        _put(self.skills / ".export-manifest.json", json.dumps({"schema_version": "2", "exports": self.exports}))

    def context(self, name, *rows):
        """A context file whose managed section holds `rows`, each a row's text."""
        body = "\n".join(["[SKF Skills]|0 skills|0 stack", *mod.SECTION_PREAMBLE, *[x for row in rows for x in ("|", row)]])
        return _put(self.root / name, f"# Project\n\n<!-- SKF:BEGIN updated:2026-01-01 -->\n{body}\n<!-- SKF:END -->\n\nTail.\n")

    def assemble(self, context_file, skill_root=".claude/skills/", **kw):
        result = mod.cmd_assemble(str(context_file), str(self.skills), skill_root, **kw)
        staged = Path(result["content_file"]) if result["status"] == "ok" else None
        return result, staged.read_bytes().decode("utf-8") if staged else None


@pytest.fixture
def forge(tmp_path):
    return Forge(tmp_path)


class TestAssemble:
    """Suite 19: assemble builds the body from the manifest and the snippets."""

    def test_the_body_is_the_documented_format(self, forge):
        """Two snippets rendered from snippet-format.md give managed-section-format.md's section body."""
        for name in ("zod", "cognee"):
            forge.export(name, "1.4.0", snippet=_render_snippet(name, REAL_GOTCHAS[name]) + "\n")
        r, body = forge.assemble(forge.root / "CLAUDE.md")
        assert r["status"] == "ok" and body == REAL_BODY
        assert r["content_file"] == str(forge.root / "CLAUDE.md") + ".skf-content"

    def test_versioned_and_flat_snippets_and_a_missing_one(self, forge):
        forge.export("alpha", "1.0.0")
        forge.export("beta", "0.9.0", layout="flat")
        forge.exports["gamma"] = {"active_version": "2.0.0", "versions": {"2.0.0": {"status": "active"}}}
        forge.save()
        r, body = forge.assemble(forge.root / "CLAUDE.md")
        assert [(i["skill_name"], i["snippet_source"]) for i in r["included"]] == [("alpha", "versioned"), ("beta", "flat")]
        gamma = forge.skills / "gamma"
        assert r["skipped_missing_snippet"] == [
            {
                "skill_name": "gamma",
                "version": "2.0.0",
                "tried": [str(p / "context-snippet.md") for p in (gamma / "2.0.0" / "gamma", gamma / "active" / "gamma", gamma)],
            }
        ]
        assert _rows(body) == [("alpha", "1.0.0"), ("beta", "0.9.0")]

    def test_the_active_link_when_the_versioned_package_is_gone(self, forge):
        forge.export("alpha", "1.0.0")
        shutil.rmtree(forge.skills / "alpha" / "1.0.0")
        forge.package("alpha", "1.1.0")
        try:
            os.symlink("1.1.0", forge.skills / "alpha" / "active", target_is_directory=True)
        except (OSError, NotImplementedError):
            pytest.skip("symlinks not supported on this platform")
        r, body = forge.assemble(forge.root / "CLAUDE.md")
        [item] = r["included"]
        assert (item["snippet_source"], item["version"], item["active_version"]) == ("active", "1.1.0", "1.0.0")
        assert _rows(body) == [("alpha", "1.1.0")]

    def test_deprecated_and_broken_entries_are_skipped(self, forge):
        forge.export("keep", "1.0.0")
        forge.export("old", "1.0.0", status="deprecated")
        forge.export("broken", "2.0.0")
        forge.exports["broken"]["active_version"] = "3.0.0"
        forge.exports["bare"] = {"versions": {}}
        forge.exports["../escape"] = {"active_version": "1.0.0", "versions": {"1.0.0": {"status": "active"}}}
        forge.save()
        r, body = forge.assemble(forge.root / "CLAUDE.md")
        assert _rows(body) == [("keep", "1.0.0")]
        assert r["skipped_deprecated"] == [{"skill_name": "old", "version": "1.0.0"}]
        assert {s["skill_name"]: s["reason"] for s in r["skipped_integrity"]} == {
            "../escape": "the skill name or its active_version is not a plain folder name",
            "bare": "the manifest entry has no active_version",
            "broken": "active_version 3.0.0 has no entry under versions",
        }

    def test_every_root_takes_the_target_skill_root(self, forge):
        for name, root in (("a", ".claude/skills/"), ("b", "skills/"), ("c", ".windsurf/skills/")):
            forge.export(name, "1.0.0", snippet=_snippet(name, "1.0.0", root))
        r, body = forge.assemble(forge.root / "AGENTS.md", ".windsurf/skills/")
        assert r["effective_root"] == ".windsurf/skills/"
        assert [line for line in body.split("\n") if "root:" in line] == [
            f"|[{name} v1.0.0]|root: .windsurf/skills/{name}/" for name in "abc"
        ]
        assert [i["root_rewritten"] for i in r["included"]] == [True, True, False]

    @pytest.mark.parametrize("override", ["skills/", "skills", " skills/ "])
    def test_the_override_is_every_rows_root(self, forge, override):
        forge.export("a", "1.0.0", snippet=_snippet("a", "1.0.0", "skills/"))
        forge.export("b", "1.0.0", snippet=_snippet("b", "1.0.0", ".claude/skills/"))
        r, body = forge.assemble(forge.root / "CLAUDE.md", ".claude/skills/", override=override)
        assert r["effective_root"] == "skills/"
        assert [line for line in body.split("\n") if "root:" in line] == [
            "|[a v1.0.0]|root: skills/a/",
            "|[b v1.0.0]|root: skills/b/",
        ]
        assert [i["root_rewritten"] for i in r["included"]] == [False, True]

    def test_the_counts_come_from_metadata_skill_type(self, forge):
        """`individual` is a single skill, as skf-skill-inventory.py reads it."""
        forge.export("one", "1.0.0")
        forge.export("two", "1.0.0", skill_type="individual")
        forge.export("app-stack", "0.1.0", skill_type="stack")
        r, body = forge.assemble(forge.root / "CLAUDE.md")
        assert (r["n_single"], r["n_stack"], r["warnings"]) == (2, 1, [])
        assert body.split("\n")[0] == "[SKF Skills]|2 skills|1 stack"
        assert {i["skill_name"]: i["skill_type"] for i in r["included"]} == {"app-stack": "stack", "one": "single", "two": "single"}

    def test_without_skill_type_the_row_decides(self, forge):
        forge.export("app-stack", "0.1.0", skill_type=None, snippet=_snippet("app-stack", "0.1.0", ".claude/skills/", "|stack: a@1"))
        forge.export("lib", "1.0.0", skill_type=None)
        r, _ = forge.assemble(forge.root / "CLAUDE.md")
        assert (r["n_single"], r["n_stack"]) == (1, 1)
        assert len(r["warnings"]) == 2 and all("counted as" in w for w in r["warnings"])

    def test_rows_are_sorted_by_name(self, forge):
        for name in ("zeta", "alpha", "mid"):
            forge.export(name, "1.0.0")
        _, body = forge.assemble(forge.root / "CLAUDE.md")
        assert [name for name, _ in _rows(body)] == ["alpha", "mid", "zeta"]

    def test_orphans_are_kept_verbatim_from_every_target(self, forge):
        forge.export("foo", "1.0.0")
        ext1 = "|[ext1 v1.0]|root: .claude/skills/ext1/\n|IMPORTANT: ext1 with `code` and a literal | pipe"
        ext1_elsewhere = "|[ext1 v1.0]|root: .cursor/skills/ext1/\n|IMPORTANT: another copy"
        ext2 = "|[ext2 v2.0]|root: .cursor/skills/ext2/\n|stack: a@1"
        claude = forge.context("CLAUDE.md", "|" + _snippet("foo", "0.9.0").rstrip("\n"), ext1)
        cursor = forge.context(".cursorrules", ext2, ext1_elsewhere)
        sources = [str(claude), str(cursor)]
        r1, body1 = forge.assemble(claude, ".claude/skills/", orphan_sources=sources)
        r2, body2 = forge.assemble(cursor, ".cursor/skills/", orphan_sources=sources)
        assert _rows(body1) == [("ext1", "1.0"), ("ext2", "2.0"), ("foo", "1.0.0")]
        assert ext1 in body1 and ext2 in body1 and ext1_elsewhere not in body1
        # The first file wins for both targets, so every file gets the same orphan rows.
        assert body2 == body1.replace("root: .claude/skills/foo/", "root: .cursor/skills/foo/")
        assert (r1["n_single"], r1["n_stack"]) == (2, 1)
        assert [(o["skill_name"], o["source_files"], o["skill_type"]) for o in r1["orphan_rows"]] == [
            ("ext1", sorted(sources), "single"),
            ("ext2", [str(cursor)], "stack"),
        ]
        assert r2["orphan_rows"] == r1["orphan_rows"]

    def test_the_context_file_is_always_scanned(self, forge):
        claude = forge.context("CLAUDE.md", "|[ext v1.0]|root: x/ext/")
        agents = forge.context("AGENTS.md")
        r, body = forge.assemble(claude, orphan_sources=[str(agents)])
        assert _rows(body) == [("ext", "1.0")] and r["orphan_rows"][0]["source_files"] == [str(claude)]

    def test_orphans_drop_leaves_them_out(self, forge):
        forge.export("foo", "1.0.0")
        claude = forge.context("CLAUDE.md", "|[ext v1.0]|root: x/ext/")
        r, body = forge.assemble(claude, orphans="drop")
        assert _rows(body) == [("foo", "1.0.0")] and r["orphans"] == "drop"
        assert [o["skill_name"] for o in r["orphan_rows"]] == ["ext"]
        assert (r["n_single"], r["n_stack"]) == (1, 0)

    def test_a_renamed_skills_old_rows_are_not_orphans(self, forge):
        forge.export("new-name", "1.0.0")  # the manifest after the re-key
        claude = forge.context("CLAUDE.md", "|[old-name v1.0.0]|root: .claude/skills/old-name/", "|[ext v1.0]|root: x/ext/")
        r, body = forge.assemble(claude, renamed=("old-name", "new-name"))
        assert _rows(body) == [("ext", "1.0"), ("new-name", "1.0.0")] and r["warnings"] == []
        _, body = forge.assemble(claude)  # without --renamed the old row would stay
        assert _rows(body) == [("ext", "1.0"), ("new-name", "1.0.0"), ("old-name", "1.0.0")]
        r, _ = forge.assemble(claude, renamed=("old-name", "elsewhere"))
        assert r["warnings"] == ["--renamed: elsewhere is not in the manifest, so the section has no row for it"]

    def test_a_dropped_skills_rows_are_not_orphans(self, forge):
        forge.export("stay", "1.0.0")
        claude = forge.context("CLAUDE.md", "|[gone v1.0.0]|root: .claude/skills/gone/", "|[stay v1.0.0]|root: .claude/skills/stay/")
        _, body = forge.assemble(claude, dropped=["gone"])
        assert _rows(body) == [("stay", "1.0.0")]

    def test_rows_of_skills_the_manifest_knows_are_never_orphans(self, forge):
        forge.export("old", "1.0.0", status="deprecated")
        forge.export("broken", "2.0.0")
        forge.exports["broken"]["active_version"] = "9.9.9"
        forge.exports["lost"] = {"active_version": "1.0.0", "versions": {"1.0.0": {"status": "active"}}}
        forge.save()
        claude = forge.context("CLAUDE.md", "|[broken v2.0.0]|root: x/", "|[lost v1.0.0]|root: x/", "|[old v1.0.0]|root: x/")
        r, body = forge.assemble(claude)
        assert _rows(body) == [] and r["orphan_rows"] == []

    def _include(self, forge, stated, *more, first=()):
        """`assemble --include fresh@1.0.0`, after the skills of `first` and before those of `more`, over a package whose
        metadata.json states `stated`: (exit code, result)."""
        held = stated if isinstance(stated, bytes) else json.dumps({"name": "fresh", "skill_type": "single", "version": stated}).encode()
        (forge.package("fresh", "1.0.0") / "metadata.json").write_bytes(held)
        out = forge.root / "section.md"
        proc = _run("assemble", str(forge.root / "CLAUDE.md"), "--skills-folder", str(forge.skills), "--skill-root",
                    "skills/", "--include", ",".join([*first, "fresh@1.0.0", *more]), "--out", str(out))
        assert out.exists() == (proc.returncode == 0)
        return proc.returncode, json.loads(proc.stdout)

    @pytest.mark.parametrize("stated", [
        "1.0.0", "1.0.0+build.5", "v1.0.0", "1.0.0$HOME", "1.0.0@x", "1.0.0 rc", "-1.0.0", "it's 1.0.0",
        "1.0.0,", "1.0.0, ", "1.0.0,,", "1.0.0,other@2.0.0", "1.0.0, other@2.0.0,",
        "", None, 1.4, b"{", b"[]", b"{}", b"\xff"])
    def test_include_takes_each_version_it_could_hold(self, forge, stated):
        """--include names the folder, and the export then records the `version` of its metadata.json. Up to 14.6.0 the
        --include held that version: what went through then goes through now, one that ends in a `,` or whose `,` starts
        another NAME@VERSION too. The export gate answers for a package that states none."""
        code, result = self._include(forge, stated)
        assert (code, result["status"]) == (0, "ok"), result
        assert [(i["skill_name"], i["active_version"]) for i in result["included"]] == [("fresh", "1.0.0")]

    @pytest.mark.parametrize(("stated", "why"), [
        *((stated, "which is not a plain folder name") for stated in (
            "1/4", "1\\4", "1:1.0.0", ".", "..", "  ", ",", ".,", "..,", "1/4,", ",other@2.0.0", " , other@2.0.0", "..,other@2.0.0",
            "1.0.0@x/y,", "1.0.0@x/y,other@2.0.0", "1\x004")),
        *((stated, "whose `,` --include reads as the start of another NAME@VERSION") for stated in (
            "1,4", "1.0.0,other", "1.0.0,other@", "1.0.0,@2.0.0", "1.0.0,other@2/0", "1.0.0,fresh@2.0.0", "1.0.0,a@1,a@2"))])
    def test_include_refuses_each_version_it_could_not_hold(self, forge, stated, why):
        """The same versions stopped the export here when the --include held them, before anything was written: one whose
        text up to its first `,` no folder can have as its name, and one whose `,` starts an entry that is no NAME@VERSION
        or names a skill again. The message says which of the two it is."""
        code, result = self._include(forge, stated)
        assert (code, result["status"]) == (1, "error")
        path = forge.skills / "fresh" / "1.0.0" / "fresh" / "metadata.json"
        assert result["error"] == f"{path} states the version {stated!r}, {why}: set `version` to '1.0.0' there. Nothing was written."

    def test_include_refuses_a_version_that_names_another_skill_of_the_call(self, forge):
        """`--include fresh@1.0.0,other@2.0.0,other@2.0.0` named a skill twice. Whichever of the two skills comes first, the
        message names the file whose version holds the other's name."""
        forge.package("other", "2.0.0")
        path = forge.skills / "fresh" / "1.0.0" / "fresh" / "metadata.json"
        for order in ({"first": ["other@2.0.0"]}, {"first": ["other@2.0.0", "third@3.0.0"]}, None):
            code, result = self._include(forge, "1.0.0,other@2.0.0", *([] if order else ["other@2.0.0"]), **(order or {}))
            assert code == 1 and result["error"].startswith(
                f"{path} states the version '1.0.0,other@2.0.0', whose `,` --include reads"), result
            assert "set `version` to '1.0.0' there" in result["error"]
        code, result = self._include(forge, "1.0.0,", "other@2.0.0")
        assert (code, len(result["included"])) == (0, 2)

    @pytest.mark.parametrize(("listed", "package", "row", "gives"), [
        ("active", True, False, {"rows": ["1.6.16"]}),
        ("active", False, False, {"skipped_missing_snippet": ["1.6.16"]}),
        ("deprecated", True, False, {"skipped_deprecated": ["1.6.16"]}),
        (None, False, False, {}),
        (None, True, True, {"rows": ["2.0.0"], "orphan_rows": ["2.0.0"]})])
    def test_the_skill_a_version_names_after_its_comma_goes_by_the_manifest(self, forge, listed, package, row, gives):
        """`fresh` states `1.0.0,other@2.0.0`. Up to 14.6.0 the --include held that, so `other` was one of the skills being
        exported, at 2.0.0. Now the manifest answers for it: its row and the warnings are for the version active there, a
        deprecated one is skipped, and for a skill the manifest does not list there is no warning, and the row a context
        file has stays as it is."""
        if listed:
            folder = forge.export("other", "1.6.16", status=listed)
        if package:
            forge.package("other", "2.0.0")
        elif listed:
            shutil.rmtree(folder)
        if row:
            forge.context("CLAUDE.md", "|[other v2.0.0]|root: elsewhere/other/")
        code, result = self._include(forge, "1.0.0,other@2.0.0")
        body = (forge.root / "section.md").read_text(encoding="utf-8")
        assert code == 0 and ("|[other v2.0.0]|root: elsewhere/other/" in body) == row
        found = {"rows": [version for name, version in _rows(body) if name == "other"]}
        for key in ("skipped_missing_snippet", "skipped_deprecated", "orphan_rows"):
            assert {item["skill_name"] for item in result[key]} <= {"other"}
            found[key] = [item["version"] for item in result[key]]
        assert {key: versions for key, versions in found.items() if versions} == gives

    def test_include_adds_the_skills_being_exported(self, forge):
        forge.export("foo", "1.0.0")
        forge.package("foo", "2.0.0")  # re-exported at a new version
        forge.package("fresh", "0.1.0")  # first export: not in the manifest yet
        forge.export("revived", "1.0.0", status="deprecated")
        r, body = forge.assemble(forge.root / "CLAUDE.md", includes=[("foo", "2.0.0"), ("fresh", "0.1.0"), ("revived", "1.0.0")])
        assert _rows(body) == [("foo", "2.0.0"), ("fresh", "0.1.0"), ("revived", "1.0.0")]
        assert r["skipped_deprecated"] == []

    def test_a_given_snippet_replaces_the_package_one(self, forge, tmp_path):
        forge.export("foo", "1.0.0", skill_type="stack")
        draft = _put(tmp_path / "drafts" / "foo.md", _snippet("foo", "1.0.0", "anything/", "|IMPORTANT: the draft"))
        r, body = forge.assemble(forge.root / "CLAUDE.md", snippets={"foo": str(draft), "ghost": str(draft)})
        assert body.endswith("|\n|[foo v1.0.0]|root: .claude/skills/foo/\n|IMPORTANT: the draft")
        [item] = r["included"]
        assert (item["snippet_source"], item["snippet_path"], item["skill_type"]) == ("given", str(draft), "stack")
        assert r["warnings"] == ["--snippet ghost: not one of the section's skills, so its file was not read"]
        missing = str(tmp_path / "nope.md")
        r, body = forge.assemble(forge.root / "CLAUDE.md", snippets={"foo": missing})
        assert _rows(body) == [] and r["skipped_missing_snippet"][0]["tried"] == [missing]

    def test_a_snippet_dir_holds_the_drafts_of_the_skills_it_names(self, forge, tmp_path):
        """export-skill stages each batch skill's draft as <dir>/<name>/context-snippet.md."""
        forge.export("foo", "1.0.0", skill_type="stack")
        forge.export("bar", "1.0.0")
        drafts = tmp_path / "stage" / "drafts"
        _put(drafts / "foo" / "context-snippet.md", _snippet("foo", "1.0.0", "x/", "|IMPORTANT: the draft"))
        _put(drafts / "ghost" / "context-snippet.md", _snippet("ghost", "1.0.0"))
        r, body = forge.assemble(forge.root / "CLAUDE.md", snippet_dir=str(drafts))
        assert "|[foo v1.0.0]|root: .claude/skills/foo/\n|IMPORTANT: the draft" in body
        assert _rows(body) == [("bar", "1.0.0"), ("foo", "1.0.0")], "a draft of a skill the section does not list is not read"
        sources = {i["skill_name"]: (i["snippet_source"], i["skill_type"]) for i in r["included"]}
        assert sources == {"bar": ("versioned", "single"), "foo": ("given", "stack")}
        assert r["warnings"] == []
        # A --snippet for the same skill wins over the folder.
        explicit = _put(tmp_path / "explicit.md", _snippet("foo", "1.0.0", "x/", "|IMPORTANT: explicit"))
        _, body = forge.assemble(forge.root / "CLAUDE.md", snippets={"foo": str(explicit)}, snippet_dir=str(drafts))
        assert "|IMPORTANT: explicit" in body and "|IMPORTANT: the draft" not in body
        # A folder with no draft for a skill leaves that skill on its package.
        _, body = forge.assemble(forge.root / "CLAUDE.md", snippet_dir=str(tmp_path / "empty"))
        assert "|IMPORTANT: the draft" not in body and _rows(body) == [("bar", "1.0.0"), ("foo", "1.0.0")]

    @pytest.mark.parametrize(
        "snippet, reason",
        [
            (_snippet("other", "1.0.0"), "its header names other, not foo"),
            ("just prose\n", "its first line is not a [skill-name vX.Y.Z] row header"),
            ("\n\n", "the snippet is empty"),
            (_snippet("foo", "1.0.0") + "<!-- SKF:END -->\n", "the snippet holds an SKF marker (<!-- SKF:BEGIN or <!-- SKF:END)"),
        ],
    )
    def test_a_snippet_the_section_cannot_hold_is_skipped(self, forge, snippet, reason):
        forge.export("foo", "1.0.0", snippet=snippet)
        forge.export("bar", "1.0.0")
        r, body = forge.assemble(forge.root / "CLAUDE.md")
        assert _rows(body) == [("bar", "1.0.0")]
        assert [(s["skill_name"], s["reason"]) for s in r["skipped_malformed_snippet"]] == [("foo", reason)]

    def test_a_snippet_without_root_keeps_its_row(self, forge):
        forge.export("foo", "1.0.0", snippet="[foo v1.0.0]\n|IMPORTANT: no root\n")
        r, body = forge.assemble(forge.root / "CLAUDE.md")
        assert body.endswith("|\n|[foo v1.0.0]\n|IMPORTANT: no root")
        assert len(r["warnings"]) == 1 and "has no root: field" in r["warnings"][0]

    def test_a_snippet_with_its_own_pipe_and_blank_edges_keeps_one_pipe(self, forge):
        forge.export("foo", "1.0.0", snippet="\n|[foo v1.0.0]|root: x/foo/\n|IMPORTANT: y\n\n")
        _, body = forge.assemble(forge.root / "CLAUDE.md")
        assert body.endswith("|\n|[foo v1.0.0]|root: .claude/skills/foo/\n|IMPORTANT: y")

    def test_no_skills_writes_the_header_alone(self, forge):
        r, body = forge.assemble(forge.root / "CLAUDE.md")
        assert body == "\n".join(["[SKF Skills]|0 skills|0 stack", *mod.SECTION_PREAMBLE])
        assert (r["n_single"], r["n_stack"], r["included"]) == (0, 0, [])

    def test_a_v1_manifest_reads_as_skf_manifest_ops_reads_it(self, forge):
        forge.package("live", "1.0.0")
        forge.package("dead", "1.0.0")
        manifest = {
            "exports": {
                "live": {"active_version": "1.0.0", "versions": ["0.9.0", "1.0.0"]},
                "dead": {"active_version": "1.0.0", "versions": ["1.0.0"], "deprecated": True},
            }
        }
        _put(forge.skills / ".export-manifest.json", json.dumps(manifest))
        r, body = forge.assemble(forge.root / "CLAUDE.md")
        assert _rows(body) == [("live", "1.0.0")]
        assert r["skipped_deprecated"] == [{"skill_name": "dead", "version": "1.0.0"}]

    def test_an_unreadable_manifest_writes_nothing(self, forge):
        _put(forge.skills / ".export-manifest.json", "{not json")
        r, body = forge.assemble(forge.root / "CLAUDE.md")
        assert r["status"] == "error" and "parse error" in r["error"] and r["error"].endswith("Nothing was written.")
        assert body is None and not (forge.root / "CLAUDE.md.skf-content").exists()

    def test_out_writes_the_same_body_and_nothing_beside_the_context_file(self, forge, tmp_path_factory):
        """A dry run, or a preview before the user confirms, stages the body outside the project."""
        forge.export("foo", "1.0.0")
        claude = forge.context("CLAUDE.md", "|[ext v1.0]|root: x/ext/")
        _, default_body = forge.assemble(claude)
        (forge.root / "CLAUDE.md.skf-content").unlink()
        project = sorted(p.name for p in forge.root.iterdir())
        out = tmp_path_factory.mktemp("dry-run") / "preview" / "CLAUDE.md.skf-content"
        r, body = forge.assemble(claude, out=str(out))
        assert r["status"] == "ok" and r["content_file"] == str(out)
        assert out.read_bytes() == default_body.encode("utf-8") and body == default_body
        assert sorted(p.name for p in forge.root.iterdir()) == project

    @pytest.mark.parametrize("target", ["context-file", "orphan-source"])
    def test_out_never_names_a_file_the_call_reads(self, forge, target):
        claude = forge.context("CLAUDE.md", "|[ext v1.0]|root: x/ext/")
        agents = forge.context("AGENTS.md")
        before = {p: p.read_bytes() for p in (claude, agents)}
        out = os.path.join(str(forge.root), ".", "CLAUDE.md") if target == "context-file" else str(agents)
        r, body = forge.assemble(claude, orphan_sources=[str(agents)], out=out)
        assert r["status"] == "error" and body is None
        assert r["error"] == f"--out {out} is a context file this call reads: pass a path of its own. Nothing was written."
        assert {p: p.read_bytes() for p in before} == before
        assert sorted(p.name for p in forge.root.iterdir()) == ["AGENTS.md", "CLAUDE.md", "skills"]

    def test_a_missing_skills_folder_writes_nothing(self, tmp_path):
        r = mod.cmd_assemble(str(tmp_path / "CLAUDE.md"), str(tmp_path / "nope"), ".claude/skills/")
        assert r["status"] == "error" and "does not exist" in r["error"]
        assert not (tmp_path / "CLAUDE.md.skf-content").exists()

    def test_a_malformed_target_is_not_read_for_orphans(self, forge):
        forge.export("foo", "1.0.0")
        bad = _put(forge.root / "AGENTS.md", "<!-- SKF:BEGIN updated:2026-01-01 -->\n|[ghost v1.0]|root: x/\nUSER NOTES\n")
        claude = forge.context("CLAUDE.md", "|[ext v1.0]|root: x/ext/")
        r, body = forge.assemble(claude, orphan_sources=[str(claude), str(bad)])
        assert _rows(body) == [("ext", "1.0"), ("foo", "1.0.0")]
        assert r["malformed_context_files"] == [str(bad)]

    def test_an_orphan_holding_a_marker_variant_is_refused(self, forge):
        claude = forge.context("CLAUDE.md", "|[ext v1.0]|root: x/ext/\n|note: <!--SKF:END-->")
        r, body = forge.assemble(claude)
        assert r["status"] == "error" and f"ext v1.0 in {claude}" in r["error"] and body is None
        assert not (forge.root / "CLAUDE.md.skf-content").exists()
        r, body = forge.assemble(claude, orphans="drop")
        assert r["status"] == "ok" and _rows(body) == []

    @pytest.mark.parametrize("action", ["replace", "insert"])
    def test_the_staged_body_goes_through_replace_and_insert(self, forge, action):
        forge.export("foo", "1.0.0")
        if action == "replace":
            f = forge.context("CLAUDE.md", "|[foo v0.9.0]|root: x/foo/")
        else:
            f = _put(forge.root / "CLAUDE.md", "# Project\n")
        r, body = forge.assemble(f)
        staged = Path(r["content_file"])
        assert not staged.read_bytes().endswith(b"\n")
        with staged.open("rb") as stdin:
            proc = subprocess.run([sys.executable, str(SCRIPT), str(f), action], stdin=stdin, capture_output=True)
        assert proc.returncode == 0, proc.stdout
        text = f.read_text(encoding="utf-8")
        assert text.count("<!-- SKF:BEGIN") == 1 and mod.find_managed_section(text).group(2) == "\n" + body + "\n"

    def test_export_drop_and_rename_calls_build_the_same_body(self, forge):
        """The same manifest, snippets and sections give the same bytes, whichever skill asks."""
        forge.export("foo", "1.0.0")
        forge.export("new-name", "2.0.0")
        claude = forge.context("CLAUDE.md", "|[ext v1.0]|root: x/ext/\n|IMPORTANT: external")
        agents = forge.context("AGENTS.md", "|[foo v1.0.0]|root: .agents/skills/foo/")
        sources = [str(claude), str(agents)]
        calls = {
            "export": {"includes": [("foo", "1.0.0")]},
            "drop": {"dropped": ["gone"]},
            "rename": {"renamed": ("old-name", "new-name")},
        }
        bodies = {who: forge.assemble(claude, orphan_sources=sources, **kw)[1] for who, kw in calls.items()}
        assert bodies["export"] == bodies["drop"] == bodies["rename"]
        assert _rows(bodies["export"]) == [("ext", "1.0"), ("foo", "1.0.0"), ("new-name", "2.0.0")]


class TestAssembleCommandLine:
    """Suite 20: assemble's flags reach the action, and bad ones exit 2 before anything is written."""

    def test_the_flags_reach_the_action(self, tmp_path):
        forge = Forge(tmp_path)
        forge.export("foo", "1.0.0")
        forge.package("bar", "0.1.0")
        claude = forge.context("CLAUDE.md", "|[gone v1.0]|root: x/", "|[old v1.0]|root: x/", "|[ext v1.0]|root: x/ext/")
        proc = _run(
            "assemble", str(claude), "--skills-folder", str(forge.skills), "--skill-root", ".cursor/skills/",
            "--skill-root-override", "skills", "--include", "bar@0.1.0,", "--dropped", "gone",
            "--renamed", "old:foo", "--orphan-sources", str(claude), "--orphans", "keep",
        )
        assert proc.returncode == 0, proc.stdout + proc.stderr
        out = json.loads(proc.stdout)
        assert out["effective_root"] == "skills/"
        staged = Path(out["content_file"]).read_bytes().decode("utf-8")
        assert _rows(staged) == [("bar", "0.1.0"), ("ext", "1.0"), ("foo", "1.0.0")]
        assert "|[foo v1.0.0]|root: skills/foo/" in staged

    @pytest.mark.parametrize(
        "bad",
        [
            ["--include", "foo"],
            ["--include", "foo@"],
            ["--include", "../x@1.0.0"],
            ["--include", "foo@1,foo@2"],
            ["--renamed", "a"],
            ["--renamed", "a:a"],
            ["--renamed", ":b"],
            ["--snippet", "foo"],
            ["--snippet", "foo=a", "--snippet", "foo=b"],
            ["--dropped", "a/b"],
            ["--orphans", "maybe"],
        ],
    )
    def test_a_bad_flag_exits_2(self, tmp_path, bad):
        proc = _run("assemble", str(tmp_path / "CLAUDE.md"), "--skills-folder", str(tmp_path), "--skill-root", ".claude/skills/", *bad)
        assert proc.returncode == 2
        assert not (tmp_path / "CLAUDE.md.skf-content").exists()

    def test_out_reaches_the_action(self, tmp_path, tmp_path_factory):
        forge = Forge(tmp_path)
        forge.export("foo", "1.0.0")
        claude = forge.context("CLAUDE.md")
        out = tmp_path_factory.mktemp("dry-run") / "CLAUDE.md.skf-content"
        proc = _run(
            "assemble", str(claude), "--skills-folder", str(forge.skills), "--skill-root", ".claude/skills/", "--out", str(out),
        )
        assert proc.returncode == 0, proc.stdout + proc.stderr
        assert json.loads(proc.stdout)["content_file"] == str(out)
        assert _rows(out.read_bytes().decode("utf-8")) == [("foo", "1.0.0")]
        assert not (tmp_path / "CLAUDE.md.skf-content").exists()

    def test_snippet_dir_reaches_the_action(self, tmp_path, tmp_path_factory):
        forge = Forge(tmp_path)
        forge.export("foo", "1.0.0")
        drafts = tmp_path_factory.mktemp("stage") / "drafts"
        _put(drafts / "foo" / "context-snippet.md", _snippet("foo", "1.0.0", "x/", "|IMPORTANT: staged"))
        proc = _run(
            "assemble", str(tmp_path / "CLAUDE.md"), "--skills-folder", str(forge.skills), "--skill-root", ".claude/skills/",
            "--snippet-dir", str(drafts),
        )
        assert proc.returncode == 0, proc.stdout + proc.stderr
        [item] = json.loads(proc.stdout)["included"]
        assert item["snippet_source"] == "given"
        assert Path(item["snippet_path"]).as_posix() == (drafts / "foo" / "context-snippet.md").as_posix()

    def test_an_error_exits_1(self, tmp_path):
        proc = _run("assemble", str(tmp_path / "CLAUDE.md"), "--skills-folder", str(tmp_path / "missing"), "--skill-root", ".claude/skills/")
        assert proc.returncode == 1
        out = json.loads(proc.stdout)
        assert out["status"] == "error" and "does not exist" in out["error"]


# ---------------------------------------------------------------------------
# A context file that cannot be read: a JSON error, never a traceback
# ---------------------------------------------------------------------------

# A CLAUDE.md saved as cp1252 on Windows: its accented letter is not UTF-8.
CP1252_CLAUDE_MD = "# Café notes\n\n<!-- SKF:BEGIN updated:2026-01-01 -->\n|[ext v1.0]|root: x/ext/\n<!-- SKF:END -->\n".encode("cp1252")


def _unreadable(folder: Path, kind: str) -> tuple[Path, str]:
    """A context file that cannot be read as text, and what its error says."""
    if kind == "cp1252":
        path = folder / "CLAUDE.md"
        path.write_bytes(CP1252_CLAUDE_MD)
        return path, f"{path} is not UTF-8 text"
    path = folder / "AGENTS.md"
    path.mkdir()
    return path, f"Cannot read {path}"


def _untouched(path: Path) -> bool:
    return path.read_bytes() == CP1252_CLAUDE_MD if path.is_file() else path.is_dir() and not any(path.iterdir())


class TestUnreadableContextFile:
    """Suite 21: a context file that is a folder or not UTF-8 text is a JSON error, and stays as it is."""

    @pytest.mark.parametrize("kind", ["cp1252", "folder"])
    def test_check_reports_it_unreadable(self, tmp_path, kind):
        f, says = _unreadable(tmp_path, kind)
        proc = _run(str(f), "check")
        assert proc.returncode == 1 and proc.stderr == ""
        out = json.loads(proc.stdout)
        assert (out["status"], out["case"], out["exists"], out["has_managed_section"]) == ("error", "unreadable", True, False)
        assert out["error"].startswith(says)

    @pytest.mark.parametrize("kind", ["cp1252", "folder"])
    @pytest.mark.parametrize("action", ["read", "insert", "replace", "clear", "diff"])
    def test_the_other_actions_refuse_it(self, tmp_path, tmp_path_factory, kind, action):
        f, says = _unreadable(tmp_path, kind)
        extra = {"insert": ["--content", EMPTY_BODY], "replace": ["--content", EMPTY_BODY],
                 "diff": ["--content-file", str(_put(tmp_path_factory.mktemp("stage") / "body", EMPTY_BODY))]}
        proc = _run(str(f), action, *extra.get(action, []))
        assert proc.returncode == 1 and proc.stderr == ""
        out = json.loads(proc.stdout)
        assert out["status"] == "error" and out["error"].startswith(says)
        assert _untouched(f) and sorted(p.name for p in tmp_path.iterdir()) == [f.name]

    def test_orphan_detect_stops_on_it(self, tmp_path):
        good = _put(tmp_path / ".cursorrules", CURSOR_ORPHANS)
        bad, says = _unreadable(tmp_path, "cp1252")
        proc = _run("orphan-detect", str(good), str(bad), "--exported-skills", "foo")
        assert proc.returncode == 1 and proc.stderr == ""
        out = json.loads(proc.stdout)
        assert out["status"] == "error" and out["error"].startswith(says)

    @pytest.mark.parametrize("kind", ["cp1252", "folder"])
    @pytest.mark.parametrize("where", ["context-file", "orphan-source"])
    def test_assemble_stops_on_it_and_writes_nothing(self, tmp_path, kind, where):
        forge = Forge(tmp_path)
        forge.export("foo", "1.0.0")
        good = forge.context("CURSOR.md", "|[ext v1.0]|root: x/ext/")
        bad, says = _unreadable(tmp_path, kind)
        target, sources = (bad, [good]) if where == "context-file" else (good, [bad, good])
        proc = _run(
            "assemble", str(target), "--skills-folder", str(forge.skills), "--skill-root", ".claude/skills/",
            "--orphan-sources", *map(str, sources),
        )
        assert proc.returncode == 1 and proc.stderr == ""
        out = json.loads(proc.stdout)
        assert out["status"] == "error" and out["error"].startswith(says) and out["error"].endswith("Nothing was written.")
        assert _untouched(bad) and sorted(p.name for p in tmp_path.iterdir()) == sorted(["CURSOR.md", bad.name, "skills"])

    def test_root_probe_skips_it(self, tmp_path):
        snippet = tmp_path / "context-snippet.md"
        snippet.write_bytes("[café v1.0]|root: skills/café/\n".encode("cp1252"))
        proc = _run("root-probe", str(snippet), "--reference-root", ".claude/skills/")
        assert proc.returncode == 0, proc.stderr
        assert json.loads(proc.stdout)["observed_prefixes"] == []


# ---------------------------------------------------------------------------
# diff: the change preview export §6 builds for §7 (#1165)
# ---------------------------------------------------------------------------


def _written(forge: Forge, context_file: Path, **kw) -> Path:
    """`context_file` with the body assemble builds for it, written as export §9 writes it."""
    r, body = forge.assemble(context_file, **kw)
    assert r["status"] == "ok", r
    write = mod.cmd_replace if mod.cmd_check(str(context_file))["case"] == "regenerate" else mod.cmd_insert
    assert write(str(context_file), body)["status"] == "ok"
    return context_file


def _staged(forge: Forge, context_file: Path, **kw) -> Path:
    """The content file assemble stages for `context_file`, as export §4b does."""
    r, _ = forge.assemble(context_file, **kw)
    assert r["status"] == "ok", r
    return Path(r["content_file"])


def _diff(context_file: Path, content_file: Path) -> dict:
    """cmd_diff's result, once the command line printed the same JSON with the exit code it implies."""
    result = mod.cmd_diff(str(context_file), str(content_file))
    proc = _run(str(context_file), "diff", "--content-file", str(content_file))
    assert proc.stderr == "" and json.loads(proc.stdout) == result
    assert proc.returncode == (0 if result["status"] == "ok" else 1)
    return result


def _diff_lines(unified: str, sign: str) -> list[str]:
    """The body lines `unified` removes (`-`) or adds (`+`), its two file labels left out."""
    return [line[1:] for line in unified.split("\n")[2:] if line.startswith(sign)]


def _row(name: str, version: str, root: str) -> dict:
    return {"skill_name": name, "version": version, "root": root}


class TestDiff:
    """Suite 22: diff compares a context file's section with the body staged for it, writing nothing."""

    def test_a_version_bump_changes_the_row(self, forge):
        forge.export("zod", "1.3.0")
        claude = _written(forge, forge.root / "CLAUDE.md")
        before = claude.read_bytes()
        forge.export("zod", "1.4.0")
        out = _diff(claude, _staged(forge, claude))
        assert (out["status"], out["case"]) == ("ok", "regenerate")
        assert out["header"] == {"old": "[SKF Skills]|1 skills|0 stack", "new": "[SKF Skills]|1 skills|0 stack"}
        assert out["rows"] == {"added": [], "removed": [], "changed": [
            {"skill_name": "zod", "old_version": "1.3.0", "new_version": "1.4.0",
             "old_root": ".claude/skills/zod/", "new_root": ".claude/skills/zod/"}]}
        assert out["unified"].split("\n")[:2] == ["--- CLAUDE.md (current)", "+++ CLAUDE.md (new)"]
        assert _diff_lines(out["unified"], "-") == [
            "|[zod v1.3.0]|root: .claude/skills/zod/", "|IMPORTANT: zod v1.3.0: read SKILL.md before writing zod code."]
        assert _diff_lines(out["unified"], "+") == [
            "|[zod v1.4.0]|root: .claude/skills/zod/", "|IMPORTANT: zod v1.4.0: read SKILL.md before writing zod code."]
        assert claude.read_bytes() == before

    def test_a_dropped_orphan_is_removed_and_the_header_changes(self, forge):
        forge.export("foo", "1.0.0")
        claude = _written(forge, forge.context("CLAUDE.md", "|[ext v1.0]|root: x/ext/"))
        out = _diff(claude, _staged(forge, claude, orphans="drop"))
        assert out["case"] == "regenerate"
        assert out["header"] == {"old": "[SKF Skills]|2 skills|0 stack", "new": "[SKF Skills]|1 skills|0 stack"}
        assert out["rows"] == {"added": [], "removed": [_row("ext", "1.0", "x/ext/")], "changed": []}
        removed = _diff_lines(out["unified"], "-")
        assert "[SKF Skills]|2 skills|0 stack" in removed and "|[ext v1.0]|root: x/ext/" in removed
        assert _diff_lines(out["unified"], "+") == ["[SKF Skills]|1 skills|0 stack"]

    def test_a_root_override_changes_each_rows_root(self, forge):
        forge.export("foo", "1.0.0")
        claude = _written(forge, forge.root / "CLAUDE.md")
        out = _diff(claude, _staged(forge, claude, override="skills/"))
        assert out["rows"] == {"added": [], "removed": [], "changed": [
            {"skill_name": "foo", "old_version": "1.0.0", "new_version": "1.0.0",
             "old_root": ".claude/skills/foo/", "new_root": "skills/foo/"}]}
        assert _diff_lines(out["unified"], "+") == ["|[foo v1.0.0]|root: skills/foo/"]

    @pytest.mark.parametrize("existing, case", [(None, "create"), ("# Project\n\nNotes.\n", "append")])
    def test_a_new_section_adds_every_row(self, forge, existing, case):
        for name in ("zod", "cognee"):
            forge.export(name, "1.4.0")
        claude = forge.root / "CLAUDE.md"
        if existing is not None:
            _put(claude, existing)
        content = _staged(forge, claude)
        out = _diff(claude, content)
        assert (out["case"], out["header"]) == (case, {"old": None, "new": "[SKF Skills]|2 skills|0 stack"})
        assert out["rows"] == {"added": [_row("cognee", "1.4.0", ".claude/skills/cognee/"),
                                         _row("zod", "1.4.0", ".claude/skills/zod/")],
                               "removed": [], "changed": []}
        assert _diff_lines(out["unified"], "-") == []
        assert _diff_lines(out["unified"], "+") == content.read_bytes().decode("utf-8").split("\n")
        assert claude.exists() == (existing is not None)
        assert existing is None or claude.read_bytes() == existing.encode("utf-8")

    def test_an_unchanged_body_has_no_diff(self, forge):
        forge.export("zod", "1.4.0")
        claude = _written(forge, forge.root / "CLAUDE.md")
        out = _diff(claude, _staged(forge, claude))
        assert (out["case"], out["unified"]) == ("regenerate", "")
        assert out["rows"] == {"added": [], "removed": [], "changed": []}
        assert out["header"]["old"] == out["header"]["new"] == "[SKF Skills]|1 skills|0 stack"

    def test_a_name_with_several_rows_on_one_side_pairs_by_version(self, forge):
        claude = forge.context("CLAUDE.md", "|[ext v1.0]|root: x/ext/", "|[ext v2.0]|root: x/ext/", "|[other v1]")
        body = "\n".join(["[SKF Skills]|2 skills|0 stack", *mod.SECTION_PREAMBLE, "|", "|[ext v2.0]|root: y/ext/",
                          "|", "|[new v3]|root: y/new/", "|", "|[other v1]"])
        out = _diff(claude, _put(forge.root / "body.skf-content", body))
        assert out["rows"] == {
            "added": [_row("new", "3", "y/new/")],
            "removed": [_row("ext", "1.0", "x/ext/")],
            "changed": [{"skill_name": "ext", "old_version": "2.0", "new_version": "2.0",
                         "old_root": "x/ext/", "new_root": "y/ext/"}],
        }

    def test_a_name_with_several_rows_on_both_sides_pairs_by_version(self, forge):
        claude = forge.context("CLAUDE.md", "|[ext v1.0]|root: x/ext/", "|[ext v2.0]|root: x/ext/")
        body = "\n".join(["[SKF Skills]|2 skills|0 stack", *mod.SECTION_PREAMBLE, "|", "|[ext v2.0]|root: x/ext/",
                          "|", "|[ext v3.0]|root: x/ext/"])
        out = _diff(claude, _put(forge.root / "body.skf-content", body))
        assert out["rows"] == {"added": [_row("ext", "3.0", "x/ext/")], "removed": [_row("ext", "1.0", "x/ext/")],
                               "changed": []}

    def test_a_row_without_a_root_gives_a_null_root(self, forge):
        forge.export("foo", "1.0.0")
        claude = _written(forge, forge.context("CLAUDE.md", "|[ext v1.0]"))
        out = _diff(claude, _staged(forge, claude, orphans="drop"))
        assert out["rows"] == {"added": [], "removed": [_row("ext", "1.0", None)], "changed": []}
        claude = forge.context("CLAUDE.md", "|[ext v1.0]")
        body = "\n".join(["[SKF Skills]|1 skills|0 stack", *mod.SECTION_PREAMBLE, "|", "|[ext v1.0]|root: y/ext/"])
        out = _diff(claude, _put(forge.root / "body.skf-content", body))
        assert out["rows"]["changed"] == [{"skill_name": "ext", "old_version": "1.0", "new_version": "1.0",
                                           "old_root": None, "new_root": "y/ext/"}]

    def test_a_text_change_alone_is_a_changed_row(self, forge):
        claude = forge.context("CLAUDE.md", "|[ext v1.0]|root: x/ext/\n|IMPORTANT: old")
        body = "\n".join(["[SKF Skills]|0 skills|0 stack", *mod.SECTION_PREAMBLE, "|", "|[ext v1.0]|root: x/ext/",
                          "|IMPORTANT: new"])
        out = _diff(claude, _put(forge.root / "body.skf-content", body))
        assert out["rows"]["changed"] == [{"skill_name": "ext", "old_version": "1.0", "new_version": "1.0",
                                           "old_root": "x/ext/", "new_root": "x/ext/"}]
        assert (_diff_lines(out["unified"], "-"), _diff_lines(out["unified"], "+")) == (
            ["|IMPORTANT: old"], ["|IMPORTANT: new"])

    def test_a_section_with_no_header_line_has_a_null_old_header(self, forge):
        claude = _put(forge.root / "CLAUDE.md", "<!-- SKF:BEGIN updated:2026-01-01 -->\n|[ext v1.0]\n<!-- SKF:END -->\n")
        out = _diff(claude, _put(forge.root / "body.skf-content", "[SKF Skills]|1 skills|0 stack\n|\n|[ext v1.0]"))
        assert (out["case"], out["header"]) == ("regenerate", {"old": None, "new": "[SKF Skills]|1 skills|0 stack"})

    @pytest.mark.parametrize("begins, ends", LEFT_BY_OLD_REBUILDS)
    def test_the_nested_markers_replace_removes_are_shown(self, tmp_path, begins, ends):
        """An older rebuild's nested marker pair: the diff removes each marker line replace removes."""
        claude = _put(tmp_path / "CLAUDE.md", _double_wrapped(begins, ends))
        body = "[SKF Skills]|1 skills|0 stack\n|\n|[foo v1.0]|root: x/foo/"
        out = _diff(claude, _put(tmp_path / "body.skf-content", body))
        assert out["case"] == "regenerate" and out["header"]["old"] == out["header"]["new"]
        assert out["rows"] == {"added": [], "removed": [], "changed": []}
        nested = [f"<!-- SKF:BEGIN updated:2026-06-0{i} -->" for i in range(2, begins + 1)]
        assert _diff_lines(out["unified"], "-") == nested + ["<!-- SKF:END -->"] * (ends - 1)
        assert _diff_lines(out["unified"], "+") == []
        assert mod.cmd_replace(str(claude), body)["status"] == "ok"
        after = claude.read_bytes().decode("utf-8")
        assert after.count("<!-- SKF:BEGIN") == 1 and after.count("<!-- SKF:END") == 1

    def test_malformed_markers_are_checks_error(self, tmp_path):
        claude = _put(tmp_path / "CLAUDE.md", DANGLING)
        out = _diff(claude, _put(tmp_path / "body", EMPTY_BODY))
        assert out == mod.cmd_check(str(claude)) and (out["status"], out["case"]) == ("error", "malformed")
        assert claude.read_bytes() == DANGLING.encode("utf-8")

    @pytest.mark.parametrize("kind", ["missing", "folder", "cp1252"])
    def test_a_content_file_it_cannot_read_is_an_error(self, tmp_path, kind):
        claude = _put(tmp_path / "CLAUDE.md", SAMPLE_FILE)
        content = tmp_path / "body.skf-content"
        if kind == "folder":
            content.mkdir()
        elif kind == "cp1252":
            content.write_bytes("[SKF Skills]|0 skills|0 stack\n|Café".encode("cp1252"))
        out = _diff(claude, content)
        assert out == {"status": "error", "error": mod.read_context_file(str(content))[1]}
        assert claude.read_bytes() == SAMPLE_FILE.encode("utf-8")

    @pytest.mark.parametrize("extra", [[], ["--content-file"], ["--content-file", ""]])
    def test_without_a_content_file_it_exits_1(self, tmp_path, extra):
        claude = _put(tmp_path / "CLAUDE.md", SAMPLE_FILE)
        proc = _run(str(claude), "diff", *extra)
        assert proc.returncode == 1 and proc.stderr == ""
        assert json.loads(proc.stdout) == {"status": "error", "error": "diff requires --content-file <file>"}


# ---------------------------------------------------------------------------
# gotchas: the snippet's `|gotchas:` line read back and placed (#1164)
# ---------------------------------------------------------------------------

# oh-my-skills a02403f, skills/oms-uitripled/0.1.0/oms-uitripled/context-snippet.md
# line 6, its em dash written as a colon: the line that split into four pieces.
UITRIPLED_A02403F = (
    'Copy-paste distribution: NEVER barrel-import from @uitripled/react-shadcn (src/index.ts empty by design); '
    'render entries from client components (170 of the 171 files start with `"use client"`; every entry declares '
    'framer-motion); React 19 / Next.js 16 peer deps are required.'
)
# oh-my-skills HEAD, skills/oms-cocoindex/1.0.0/oms-cocoindex/context-snippet.md
# line 6, its em dashes written as colons: three `; ` outside any parenthesis.
COCOINDEX_HEAD = (
    "v0.3.37 → v1.0.0 is a wholesale rewrite, NOT a rename: FlowBuilder/DataScope/DataSlice/@flow_def are gone "
    "(107 exports deleted); rewrite as coco.App + @coco.fn. Settings moved from Postgres (DatabaseConnectionSpec) "
    "to local LMDB (db_path): plan a re-index, not an in-place upgrade. LlmSpec/LlmApiType/VectorSimilarityMetric "
    "removed: use cocoindex.ops.litellm and per-connector vector specs; the `cocoindex server` subcommand is gone. "
    "cocoindex stays pre-1.x-stable in spirit despite the 1.0 tag: pin precisely. All mount*/App.update/coco.map "
    "are async; use the *_blocking variants from sync code."
)
MANIFEST_OPS_PY = SCRIPT.parent / "skf-manifest-ops.py"


def _pitfalls(value: str) -> list[tuple[str, bool]]:
    """(text, already_carried) of each pitfall read_gotchas reads."""
    return [(p["text"], p["already_carried"]) for p in mod.read_gotchas(value)]


def _gotchas_snippet(gotchas: str | None = None, api: str | None = None, newline: str = "\n") -> str:
    lines = ["[zod v1.4.0]|root: .claude/skills/zod/", "|IMPORTANT: zod v1.4.0: read SKILL.md before writing zod code."]
    lines += [f"|api: {api}"] if api is not None else []
    lines += [f"|gotchas: {gotchas}"] if gotchas is not None else []
    return newline.join(lines) + newline


def _exported(skills: Path, entry: dict | None, schema: str | None = "2") -> None:
    """An export manifest with `entry` for zod (none when it is None)."""
    data = {"exports": {} if entry is None else {"zod": entry}}
    if schema is not None:
        data["schema_version"] = schema
    _put(skills / ".export-manifest.json", json.dumps(data))


def _gotchas_cli(mode: str, snippet: Path, skills: Path, *extra: str):
    proc = _run("gotchas", mode, str(snippet), "--skills-folder", str(skills), "--skill", "zod", *extra)
    return proc, (json.loads(proc.stdout) if proc.stdout.strip() else None)


def _judge(tmp_path: Path, backed: list, new_gotchas: list, name: str = "judgments.json") -> Path:
    return _put(tmp_path / "stage" / "gotchas" / name, json.dumps({"backed": backed, "new_gotchas": new_gotchas}))


RE_EXPORTED = {"active_version": "1.4.0", "versions": {"1.4.0": {"ides": [], "last_exported": "2026-09-01",
                                                                   "status": "active"}}}


class TestGotchasRead:
    """Suite 22: gotchas prior reads the prior `|gotchas:` and `|api:` lines as §2.5 binds them (#1091, #1164)."""

    @pytest.mark.parametrize("value, expected, whole", [
        pytest.param(UITRIPLED_A02403F, [
            ("Copy-paste distribution: NEVER barrel-import from @uitripled/react-shadcn (src/index.ts empty by "
             "design)", False),
            ('render entries from client components (170 of the 171 files start with `"use client"`; every entry '
             'declares framer-motion)', False),
            ("React 19 / Next.js 16 peer deps are required.", False),
        ], False, id="issue-1091-line"),
        pytest.param("x (a; b); y; `f(); g()`", [("x (a; b)", False), ("y", False), ("`f(); g()`", False)], False,
                     id="code-span"),
        pytest.param(COCOINDEX_HEAD, [(COCOINDEX_HEAD, False)], True, id="over-3-pieces"),
        pytest.param("[CARRIED] a; b; c; d", [("a; b; c; d", True)], True, id="older-marked-line"),
        pytest.param("1) a; 2) b", [("1) a", False), ("2) b", False)], False, id="stray-close"),
        pytest.param("see (x; y", [("see (x; y", False)], False, id="unclosed-open"),
        pytest.param("(see `f)`; x); y", [("(see `f)`; x)", False), ("y", False)], False, id="close-in-code-span"),
    ])
    def test_a_prior_gotchas_line_reads_back_as_its_pitfalls(self, value, expected, whole):
        """#1091: the split outside code spans and parentheses, and a value of more than 3 pieces read whole."""
        assert _pitfalls(value) == expected
        assert [p["read_whole"] for p in mod.read_gotchas(value)] == [whole] * len(expected)

    def test_carried_marks_are_read_whitespace_insensitive(self):
        assert _pitfalls("a; [CARRIED]b;   [CARRIED]   c") == [("a", False), ("b", True), ("c", True)]
        assert _pitfalls("[CARRIED] a, b") == [("a, b", True)], "an older export marked a whole line once"

    def test_an_empty_piece_is_no_pitfall_and_does_not_count(self):
        assert _pitfalls("a; ; b") == [("a", False), ("b", False)]
        assert _pitfalls("a; ; b; c; ") == [("a", False), ("b", False), ("c", False)]
        assert _pitfalls("a; [CARRIED]; b") == [("a", False), ("b", False)]
        assert _pitfalls("[CARRIED]") == []
        assert _pitfalls("a; b; ; c; d") == [("a; b; ; c; d", False)], "4 pitfalls: the whole value"

    def test_a_written_line_reads_back_as_the_pitfalls_it_holds(self):
        """#1091: a kept or carried prior pitfall loses its `; ` outside code spans, and the next read gives the same
        pitfalls, in order, with the same `[CARRIED]` state; an unclosed `(` merges pitfalls, never cuts one."""
        [first, second, third] = _pitfalls(UITRIPLED_A02403F)
        line = mod.write_gotchas([first, (second[0], True), third])
        assert "start with `\"use client\"`, every entry declares framer-motion); React 19" in line
        assert "[CARRIED] render entries from client components (170 of" in line
        assert mod.write_gotchas([("call `f(); g()` once (x; y)", False)]) == "call `f(); g()` once (x, y)"
        for pitfalls in ([first, (second[0], True), third], [("a; b; c; d", True)], _pitfalls(COCOINDEX_HEAD),
                         [("x (a; b)", False), ("`f(); g()`", True), ("y", False)]):
            line = mod.write_gotchas(pitfalls)
            assert _pitfalls(line) == [(mod.write_gotchas([(text, False)]), carried) for text, carried in pitfalls]
            assert mod.write_gotchas(_pitfalls(line)) == line
        assert _pitfalls(mod.write_gotchas([("see (x", False), ("y", False), ("z", True)])) == \
            [("see (x; y; [CARRIED] z", False)]

    @pytest.mark.parametrize("value, expected", [
        pytest.param("a(), b , c(), a", [("a", True), ("b", False), ("c", True)], id="issue-matrix"),
        pytest.param("a, a()", [("a", False)], id="first-mark-wins"),
        pytest.param("useTheme (), , ThemeProvider,", [("useTheme", True), ("ThemeProvider", False)],
                     id="spaces-and-empty-pieces"),
        pytest.param("(), b", [("b", False)], id="no-name"),
    ])
    def test_the_api_line_reads_each_name_once_with_its_mark(self, tmp_path, value, expected):
        assert [(n["name"], n["parens"]) for n in mod.read_api(value)] == expected
        snippet = _put(tmp_path / "context-snippet.md", _gotchas_snippet("a", api=value))
        proc, out = _gotchas_cli("prior", snippet, tmp_path / "skills")
        assert proc.returncode == 0, proc.stdout + proc.stderr
        assert [(n["name"], n["parens"]) for n in out["prior_api"]] == expected

    def test_no_prior_snippet(self, tmp_path):
        """No snippet: `prior_gotchas` null, `prior_api` [] (a missing file is no prior snippet)."""
        proc, out = _gotchas_cli("prior", tmp_path / "missing" / "context-snippet.md", tmp_path / "skills")
        assert proc.returncode == 0, proc.stdout + proc.stderr
        assert out == {"status": "ok", "prior_gotchas": None, "prior_api": [], "is_first_export": True}

    @pytest.mark.parametrize("gotchas", [None, "", "   ", "[CARRIED]"], ids=["no-line", "empty", "blank", "marker-only"])
    def test_no_or_empty_gotchas_line_is_null(self, tmp_path, gotchas):
        snippet = _put(tmp_path / "context-snippet.md", _gotchas_snippet(gotchas, api="parse()"))
        proc, out = _gotchas_cli("prior", snippet, tmp_path / "skills")
        assert proc.returncode == 0, proc.stdout + proc.stderr
        assert out["prior_gotchas"] is None and out["prior_api"] == [{"name": "parse", "parens": True}]
        assert mod.read_prior(str(snippet), str(tmp_path / "skills"), "zod")[0]["prior_gotchas"] is None

    def test_the_first_line_of_each_label_is_read_whatever_its_line_ends(self, tmp_path):
        text = _gotchas_snippet("a; [CARRIED] b", api="a(), b", newline="\r\n")
        text += "  |gotchas: later\r\n|api: later()\r\n"
        snippet = _put(tmp_path / "context-snippet.md", "  " + text)
        proc, out = _gotchas_cli("prior", snippet, tmp_path / "skills")
        assert proc.returncode == 0, proc.stdout + proc.stderr
        assert out["prior_gotchas"] == [{"text": "a", "already_carried": False, "read_whole": False},
                                        {"text": "b", "already_carried": True, "read_whole": False}]
        assert out["prior_api"] == [{"name": "a", "parens": True}, {"name": "b", "parens": False}]
        indented = _put(tmp_path / "indented.md", "   |gotchas:   x; y   \n")
        assert mod.read_prior(str(indented), str(tmp_path / "skills"), "zod")[0]["prior_gotchas"] == [
            {"text": "x", "already_carried": False, "read_whole": False},
            {"text": "y", "already_carried": False, "read_whole": False}]

    @pytest.mark.parametrize("entry, expected", [
        pytest.param(None, [{"text": part, "already_carried": False, "read_whole": False} for part in "abcde"],
                     id="first-export-reads-each-piece"),
        pytest.param(RE_EXPORTED, [{"text": "a; b; c; d; e", "already_carried": False, "read_whole": True}],
                     id="re-export-reads-it-whole"),
        # 14.0.0 review: first export is per skill, as snippet-content-rules.md §2.5 says: a new version of an
        # exported skill takes its line from update-skill or a creator capped at 3, so a longer one reads whole.
        pytest.param({"active_version": "1.4.0",
                      "versions": {"1.3.0": {"last_exported": "2026-01-01"}, "1.4.0": {"status": "active"}}},
                     [{"text": "a; b; c; d; e", "already_carried": False, "read_whole": True}],
                     id="a-new-version-of-an-exported-skill-reads-it-whole"),
    ])
    def test_a_longer_creator_line_is_read_piece_by_piece_until_an_export(self, tmp_path, entry, expected):
        """14.0.0 dogfood: until an export records the skill, the line is the one the creating workflow wrote,
        with no cap, so `prior` gives each of its 5 pitfalls on its own; once exported, more than 3 pieces come
        from a hand-written or older line and read whole."""
        skills = tmp_path / "skills"
        _exported(skills, entry)
        snippet = _put(tmp_path / "context-snippet.md", _gotchas_snippet("a; b; c; d; e", api="parse()"))
        proc, out = _gotchas_cli("prior", snippet, skills)
        assert proc.returncode == 0, proc.stdout + proc.stderr
        assert out["is_first_export"] is (entry is None) and out["prior_gotchas"] == expected
        assert mod.read_gotchas("a; b; c; d; e", first_export=entry is None) == expected
        rules = (REPO / "skills" / "bmod-skf" / "scripts" / "shared" / "references" /
                 "snippet-content-rules.md").read_text(encoding="utf-8")
        assert ("`is_first_export` is per skill, not per version: a later version's line comes from update-skill, "
                "which places it by these rules from the line an export left, or from a creator, which writes at "
                "most 3 pitfalls, so a line of more than 3 pitfalls in a new version of an exported skill is an "
                "older or hand-written one, and the helper reads it whole.") in rules

    @pytest.mark.parametrize("entry, schema, first", [
        pytest.param(None, None, True, id="no-manifest"),
        pytest.param(None, "2", True, id="no-entry"),
        pytest.param({"active_version": "1.4.0", "versions": {"1.4.0": {"ides": [], "status": "active"}}}, "2",
                     True, id="no-last-exported"),
        pytest.param({"active_version": "1.4.0", "versions": {"1.4.0": {"last_exported": ""}}}, "2", True,
                     id="empty-last-exported"),
        pytest.param(RE_EXPORTED, "2", False, id="re-export"),
        pytest.param({"active_version": "1.4.0",
                      "versions": {"1.3.0": {"last_exported": "2026-01-01"}, "1.4.0": {"status": "active"}}},
                     "2", False, id="an-older-version-exported"),
        pytest.param({"active_version": "1.4.0", "versions": ["1.4.0"]}, "v1-dated", False, id="v1-manifest"),
        pytest.param({"active_version": "1.4.0", "versions": ["1.4.0"]}, "v1-undated", True,
                     id="v1-manifest-undated"),
    ])
    def test_first_export_is_what_manifest_ops_get_reads(self, tmp_path, entry, schema, first):
        """The rule §3a applied to manifest-ops `get`: not_found, or no `versions` record with a `last_exported`."""
        skills = tmp_path / "skills"
        if schema == "v1-dated":
            _put(skills / ".export-manifest.json", json.dumps({"exports": {"zod": entry}, "updated_at": "2026-02-02"}))
        elif schema == "v1-undated":
            _put(skills / ".export-manifest.json", json.dumps({"exports": {"zod": entry}}))
        elif schema is not None:
            _exported(skills, entry)
        else:
            skills.mkdir()
        got = subprocess.run([sys.executable, str(MANIFEST_OPS_PY), str(skills), "get", "zod"],
                             capture_output=True, text=True, encoding="utf-8")
        found = json.loads(got.stdout)
        expected = found["status"] == "not_found" or not any(
            record.get("last_exported") for record in found["entry"]["versions"].values())
        proc, out = _gotchas_cli("prior", tmp_path / "context-snippet.md", skills)
        assert proc.returncode == 0, proc.stdout + proc.stderr
        assert out["is_first_export"] is expected is first

    @pytest.mark.parametrize("kind", ["folder", "cp1252"])
    @pytest.mark.parametrize("mode", ["prior", "resolve"])
    def test_an_unreadable_snippet_is_an_error(self, tmp_path, kind, mode):
        snippet = tmp_path / "context-snippet.md"
        if kind == "folder":
            snippet.mkdir()
        else:
            snippet.write_bytes("[café v1.0]|root: skills/café/\n|gotchas: déjà vu\n".encode("cp1252"))
        judgments = _judge(tmp_path, [], [])
        proc, out = _gotchas_cli(mode, snippet, tmp_path / "skills",
                                 *(["--judgments", str(judgments)] if mode == "resolve" else []))
        assert proc.returncode == 1 and proc.stderr == ""
        assert out["status"] == "error" and str(snippet) in out["error"]

    @pytest.mark.parametrize("mode", ["prior", "resolve"])
    def test_an_unreadable_manifest_is_an_error(self, tmp_path, mode):
        skills = tmp_path / "skills"
        _put(skills / ".export-manifest.json", "{not json")
        snippet = _put(tmp_path / "context-snippet.md", _gotchas_snippet("a"))
        judgments = _judge(tmp_path, [True], [])
        proc, out = _gotchas_cli(mode, snippet, skills, *(["--judgments", str(judgments)] if mode == "resolve" else []))
        assert proc.returncode == 1 and proc.stderr == ""
        assert out["status"] == "error" and ".export-manifest.json" in out["error"]


# The I/O matrix's resolve rows: (prior line, backed, new gotchas, first export) and what the line holds.
RESOLVE_ROWS = [
    pytest.param("a; b; [CARRIED] c", [True, False, False], ["n"], False,
                 ("a; n; [CARRIED] b", [], ["b"], [("c", "already-carried")]), id="re-export"),
    pytest.param("a; b; [CARRIED] c", [True, False, False], ["n"], True,
                 ("a; n; b", [], [], [("c", "no-slot")]), id="first-export"),
    pytest.param("a; b; c", [True, True, True], ["n"], False, ("a; b; c", ["n"], [], []), id="full-line"),
    pytest.param("a; b", [False, True], ["a"], False, ("a; b", [], [], []), id="echoed-prior"),
    pytest.param("x (a; b)", [True], ["`f(); g()`"], False, ("x (a, b); `f(); g()`", [], [], []), id="escaping"),
    pytest.param(None, [], [], False, (None, [], [], []), id="nothing"),
    pytest.param(None, [], ["n", "m", "n", "o", "p"], False, ("n; m; o", ["p"], [], []), id="repeated-new"),
    pytest.param("[CARRIED] a; b", [True, False], [], False, ("a; [CARRIED] b", [], ["b"], []),
                 id="a-backed-carried-pitfall-loses-its-mark"),
    pytest.param("a; [CARRIED] b; c", [False, False, False], ["n", "m"], False,
                 ("n; m; [CARRIED] a", [], ["a"], [("b", "already-carried"), ("c", "no-slot")]),
                 id="carry-then-no-slot"),
    pytest.param("a; b", [False, False], ["a (x; y)"], True, ("a (x, y); a; b", [], [], []),
                 id="a-new-gotcha-written-unlike-the-prior-one-is-new"),
    # 14.0.0 dogfood: a first export's longer creator line, read piece by piece. Its backed pitfalls past the 3
    # slots are named in left_off with the new gotchas after them, never passed over in silence.
    pytest.param("a; b; c; d; e", [True] * 5, [], True, ("a; b; c", ["d", "e"], [], []),
                 id="first-export-longer-line-all-backed"),
    pytest.param("a; b; c; d; e", [True, False, True, True, True], ["n"], True,
                 ("a; c; d", ["e", "n"], [], [("b", "no-slot")]), id="first-export-longer-line-backed-and-new"),
]


class TestGotchasResolve:
    """Suite 23: gotchas resolve places the judgments on the line by §3a's slot order, marker and escaping (#1164)."""

    @pytest.mark.parametrize("prior_line, backed, new, first, expected", RESOLVE_ROWS)
    def test_in_process(self, prior_line, backed, new, first, expected):
        prior = mod.read_gotchas(prior_line, first_export=first) if prior_line else None
        placed = mod.resolve_gotchas(prior, backed, new, first)
        line, left_off, carried, dropped = expected
        assert placed == {"line": line, "left_off": left_off, "carried": carried,
                          "dropped": [{"text": t, "reason": r} for t, r in dropped]}

    @pytest.mark.parametrize("prior_line, backed, new, first, expected", RESOLVE_ROWS)
    def test_through_the_cli(self, tmp_path, prior_line, backed, new, first, expected):
        skills = tmp_path / "skills"
        _exported(skills, None if first else RE_EXPORTED)
        snippet = _put(tmp_path / "zod" / "context-snippet.md", _gotchas_snippet(prior_line, api="parse()"))
        judgments = _judge(tmp_path, backed, new)
        proc, out = _gotchas_cli("resolve", snippet, skills, "--judgments", str(judgments))
        assert proc.returncode == 0, proc.stdout + proc.stderr
        line, left_off, carried, dropped = expected
        assert out == {"status": "ok", "line": line, "is_first_export": first, "left_off": left_off,
                       "carried": carried, "dropped": [{"text": t, "reason": r} for t, r in dropped]}

    def test_the_written_line_reads_back_as_resolve_placed_it(self, tmp_path):
        """A re-export of the line resolve wrote: a carried pitfall still unbacked is dropped, and the rest stay."""
        skills = tmp_path / "skills"
        _exported(skills, RE_EXPORTED)
        snippet = _put(tmp_path / "context-snippet.md", _gotchas_snippet("a; b; [CARRIED] c"))
        proc, out = _gotchas_cli("resolve", snippet, skills, "--judgments", str(_judge(tmp_path, [True, False, False],
                                                                                         ["n"])))
        assert out["line"] == "a; n; [CARRIED] b"
        _put(snippet, _gotchas_snippet(out["line"]))
        proc, again = _gotchas_cli("resolve", snippet, skills, "--judgments", str(_judge(tmp_path, [True, True, False],
                                                                                           [])))
        assert (again["line"], again["carried"], again["dropped"]) == \
            ("a; n", [], [{"text": "b", "reason": "already-carried"}])

    def test_the_judgments_file_may_start_with_a_bom(self, tmp_path):
        snippet = _put(tmp_path / "context-snippet.md", _gotchas_snippet("a"))
        judgments = tmp_path / "judgments.json"
        judgments.write_bytes(b"\xef\xbb\xbf" + json.dumps({"backed": [True], "new_gotchas": ["`$HOME` é"]}).encode())
        proc, out = _gotchas_cli("resolve", snippet, tmp_path / "skills", "--judgments", str(judgments))
        assert proc.returncode == 0, proc.stdout + proc.stderr
        assert out["line"] == "a; `$HOME` é"

    @pytest.mark.parametrize("content, says", [
        pytest.param(b"{not json", "is not JSON", id="not-json"),
        pytest.param("é".encode("cp1252"), "is not UTF-8", id="not-utf-8"),
        pytest.param(b"[true]", "must hold a JSON object", id="not-an-object"),
        pytest.param(json.dumps({"new_gotchas": []}).encode(), "`backed`", id="no-backed"),
        pytest.param(json.dumps({"backed": [True]}).encode(), "`new_gotchas`", id="no-new-gotchas"),
        pytest.param(json.dumps({"backed": ["yes"], "new_gotchas": []}).encode(), "`backed`", id="backed-not-bools"),
        pytest.param(json.dumps({"backed": [1], "new_gotchas": []}).encode(), "`backed`", id="backed-numbers"),
        pytest.param(json.dumps({"backed": [True], "new_gotchas": "n"}).encode(), "`new_gotchas`",
                     id="new-not-a-list"),
        pytest.param(json.dumps({"backed": [True], "new_gotchas": [3]}).encode(), "`new_gotchas`",
                     id="new-not-strings"),
        pytest.param(json.dumps({"backed": [True, False], "new_gotchas": []}).encode(), "holds 2 values",
                     id="wrong-count"),
        pytest.param(json.dumps({"backed": [], "new_gotchas": []}).encode(), "holds 0 values", id="none-for-one"),
        pytest.param(json.dumps({"backed": [True], "new_gotchas": ["  "]}).encode(), "is empty", id="empty"),
        pytest.param(json.dumps({"backed": [True], "new_gotchas": ["a\nb"]}).encode(), "line break",
                     id="line-break"),
        pytest.param(json.dumps({"backed": [True], "new_gotchas": ["a b"]}).encode(), "line break",
                     id="unicode-line-separator"),
        pytest.param(json.dumps({"backed": [True], "new_gotchas": [" [CARRIED] n"]}).encode(), "`[CARRIED]`",
                     id="carried-start"),
    ])
    def test_a_judgments_file_it_cannot_use_is_an_error(self, tmp_path, content, says):
        snippet = _put(tmp_path / "context-snippet.md", _gotchas_snippet("a"))
        judgments = tmp_path / "judgments.json"
        judgments.write_bytes(content)
        proc, out = _gotchas_cli("resolve", snippet, tmp_path / "skills", "--judgments", str(judgments))
        assert proc.returncode == 1 and proc.stderr == ""
        assert out["status"] == "error" and says in out["error"], out["error"]

    def test_a_missing_judgments_file_is_an_error(self, tmp_path):
        proc, out = _gotchas_cli("resolve", tmp_path / "context-snippet.md", tmp_path / "skills",
                                 "--judgments", str(tmp_path / "missing.json"))
        assert proc.returncode == 1 and "does not exist" in out["error"]

    def test_a_judgments_path_it_cannot_open_is_an_error(self, tmp_path):
        """A folder at the judgments path is a JSON error §3a can correct from, never a traceback."""
        snippet = _put(tmp_path / "context-snippet.md", _gotchas_snippet("a"))
        judgments = tmp_path / "judgments.json"
        judgments.mkdir()
        proc, out = _gotchas_cli("resolve", snippet, tmp_path / "skills", "--judgments", str(judgments))
        assert proc.returncode == 1 and proc.stderr == ""
        assert out["status"] == "error" and "cannot read the judgments file" in out["error"], out["error"]

    @pytest.mark.parametrize("argv", [
        pytest.param(["resolve", "s.md", "--skills-folder", "x", "--skill", "zod"], id="resolve-without-judgments"),
        pytest.param(["resolve", "s.md", "--skills-folder", "x", "--skill", "zod", "--judgments", ""],
                     id="resolve-empty-judgments"),
        pytest.param(["prior", "s.md", "--skills-folder", "x", "--skill", "zod", "--judgments", "j.json"],
                     id="prior-with-judgments"),
        pytest.param(["prior", "s.md", "--skills-folder", "x", "--skill", "../x"], id="skill-path"),
        pytest.param(["prior", "s.md", "--skills-folder", "x", "--skill", ""], id="skill-empty"),
        pytest.param(["prior", "s.md", "--skills-folder", "", "--skill", "zod"], id="skills-folder-empty"),
        pytest.param(["prior", "s.md", "--skill", "zod"], id="no-skills-folder"),
        pytest.param(["read", "s.md", "--skills-folder", "x", "--skill", "zod"], id="unknown-mode"),
    ])
    def test_a_usage_error_exits_2(self, tmp_path, argv):
        proc = _run("gotchas", *argv)
        assert proc.returncode == 2 and proc.stdout == ""
        assert "usage: skf-rebuild-managed-sections.py gotchas" in proc.stderr

    def test_resolve_refuses_a_count_that_differs_in_process(self):
        with pytest.raises(ValueError):
            mod.resolve_gotchas(mod.read_gotchas("a; b"), [True], [], False)


# ---------------------------------------------------------------------------
# rebuild: Drop Skill's one call that rebuilds every target (#1158)
# ---------------------------------------------------------------------------

# Drop §3's documented call, with the override group as its last word.
DROP_REBUILD = (
    'uv run {rebuildManagedSectionsHelper} rebuild --project-root "{project-root}" --ides=\'{ides}\' '
    f'--skills-folder "{{skills_output_folder}}" --dropped=\'{{target_skill}}\' {OVERRIDE_GROUP}'
)


def _rebuild_project(tmp_path: Path) -> Forge:
    """foo and bar exported; CLAUDE.md and AGENTS.md list them under old roots, with the dropped `gone` and an orphan."""
    forge = Forge(tmp_path)
    forge.export("foo", "1.0.0")
    forge.export("bar", "2.0.0")
    forge.context("CLAUDE.md", "|[foo v1.0.0]|root: skills/foo/", "|[gone v3.0.0]|root: .claude/skills/gone/",
                  "|[ext v1.0]|root: x/ext/\n|IMPORTANT: installed from elsewhere")
    forge.context("AGENTS.md", "|[foo v1.0.0]|root: skills/foo/", "|[gone v3.0.0]|root: .agents/skills/gone/")
    return forge


def _section_body(path: Path) -> str:
    return mod.find_managed_section(path.read_bytes().decode("utf-8")).group(2)


def _rebuild_cli(*args: str, tmp: Path) -> subprocess.CompletedProcess:
    """The CLI with its temp folder in `tmp`, so a staging folder it leaves shows there."""
    env = {**os.environ, "TMPDIR": str(tmp), "TMP": str(tmp), "TEMP": str(tmp)}
    return subprocess.run([sys.executable, str(SCRIPT), "rebuild", *args], stdin=subprocess.DEVNULL,
                          capture_output=True, text=True, encoding="utf-8", env=env, timeout=60)


class TestRebuild:
    """Suite 24: rebuild runs check, assemble and replace for every target, each with its own skill root."""

    @pytest.mark.parametrize("override", [None, "skills/"], ids=["ide-roots", "override"])
    def test_two_ides_give_each_file_its_own_root(self, tmp_path, tmp_path_factory, override):
        forge = _rebuild_project(tmp_path)
        before = {name: (tmp_path / name).read_bytes().decode("utf-8") for name in ("CLAUDE.md", "AGENTS.md")}
        tmp = tmp_path_factory.mktemp("os-temp")
        proc = _rebuild_cli("--project-root", str(tmp_path), "--ides", "claude-code,codex", "--skills-folder",
                            str(forge.skills), "--dropped", "gone",
                            *(["--skill-root-override", override] if override else []), tmp=tmp)
        assert proc.returncode == 0 and proc.stderr == "", proc.stdout + proc.stderr
        out = json.loads(proc.stdout)
        claude, agents = tmp_path / "CLAUDE.md", tmp_path / "AGENTS.md"
        assert out == {"status": "ok", "updated": [str(claude), str(agents)], "failed": [], "skipped": [],
                       "warnings": []}
        for path, root in ((claude, ".claude/skills/"), (agents, ".agents/skills/")):
            prefix = override or root
            rows = [line for line in _section_body(path).split("\n") if line.startswith("|[")]
            assert rows == [f"|[bar v2.0.0]|root: {prefix}bar/", "|[ext v1.0]|root: x/ext/",
                            f"|[foo v1.0.0]|root: {prefix}foo/"], path.name
            # The bytes export's assemble builds for that target, from the files as the drop found them.
            copy = tmp_path_factory.mktemp("export") / path.name
            copy.write_bytes(before[path.name].encode("utf-8"))
            others = [tmp_path_factory.mktemp("other") / name for name in ("CLAUDE.md", "AGENTS.md")]
            for other in others:
                other.write_bytes(before[other.name].encode("utf-8"))
            sources = [str(copy if other.name == path.name else other) for other in others]
            expected = mod.cmd_assemble(str(copy), str(forge.skills), root, override=override, dropped=["gone"],
                                        orphan_sources=sources, out=str(copy) + ".out")
            assert _section_body(path) == "\n" + Path(expected["content_file"]).read_bytes().decode("utf-8") + "\n"
            assert path.read_bytes().decode("utf-8").startswith("# Project\n\n<!-- SKF:BEGIN updated:")
        assert not list(tmp_path.rglob("*.skf-content")) and not list(tmp.iterdir()), "no staged body is left"

    @pytest.mark.parametrize("state, outcome", [
        ("missing", ("skipped", "create")),
        ("no-section", ("skipped", "append")),
        ("malformed", ("failed", "Malformed SKF markers in")),
        ("unreadable", ("failed", "is not UTF-8 text")),
    ])
    def test_one_file_that_cannot_be_rebuilt_leaves_the_rest(self, tmp_path, state, outcome):
        forge = _rebuild_project(tmp_path)
        forge.context(".cursorrules", "|[foo v1.0.0]|root: skills/foo/")
        claude = tmp_path / "CLAUDE.md"
        if state == "missing":
            claude.unlink()
        else:
            claude.write_bytes({"no-section": b"# Project\n", "malformed": DANGLING.encode("utf-8"),
                                "unreadable": CP1252_CLAUDE_MD}[state])
        kept = claude.read_bytes() if claude.exists() else None
        result = mod.cmd_rebuild(str(tmp_path), "claude-code,cursor,codex", str(forge.skills), dropped=["gone"])
        assert result["status"] == "ok", result
        rest = [str(tmp_path / ".cursorrules"), str(tmp_path / "AGENTS.md")]
        assert result["updated"] == rest
        kind, said = outcome
        if kind == "skipped":
            assert (result["skipped"], result["failed"]) == ([{"file": str(claude), "case": said}], [])
        else:
            [failed] = result["failed"]
            assert result["skipped"] == [] and failed["file"] == str(claude) and said in failed["error"]
            assert failed["context_file"] == "CLAUDE.md", "the warning names the file as resolve-targets does"
        assert (claude.read_bytes() if claude.exists() else None) == kept, "the file is left as it was"
        for path in rest:
            assert "|[foo v1.0.0]|root: " in _section_body(Path(path)) and "gone" not in _section_body(Path(path))
        assert not list(tmp_path.rglob("*.skf-content"))

    def test_a_mapping_it_cannot_read_is_an_error(self, tmp_path, monkeypatch):
        forge = _rebuild_project(tmp_path)
        before = (tmp_path / "CLAUDE.md").read_bytes()
        broken = tmp_path / "ide-context-files.json"
        broken.write_text('{"ides": {"x": {"context_file": "X.md"}}}', encoding="utf-8")
        monkeypatch.setattr(mod, "IDE_DATA_FILE", broken)
        result, code = mod._run_action_first(["rebuild", "--project-root", str(tmp_path), "--ides", "claude-code",
                                              "--skills-folder", str(forge.skills)])
        assert code == 1 and result["status"] == "error" and "ide-context-files.json" in result["error"]
        assert (tmp_path / "CLAUDE.md").read_bytes() == before

    def test_warnings_leave_out_the_dropped_skill(self, tmp_path):
        """The dropped skill's deprecated active version is the drop itself; another skill's missing snippet is not."""
        forge = _rebuild_project(tmp_path)
        forge.export("gone", "3.0.0", status="deprecated")
        (forge.export("nosnip", "0.1.0") / "context-snippet.md").unlink()
        result = mod.cmd_rebuild(str(tmp_path), "claude-code", str(forge.skills), dropped=["gone"])
        assert result["updated"] == [str(tmp_path / "CLAUDE.md")]
        assert result["warnings"] == ["CLAUDE.md: nosnip: no context-snippet.md was found for 0.1.0, so it has no row"]
        result = mod.cmd_rebuild(str(tmp_path), "claude-code", str(forge.skills))
        assert "CLAUDE.md: gone: its active version 3.0.0 is deprecated, so it has no row" in result["warnings"]

    def test_warnings_name_each_skill_assemble_leaves_out_or_warns_about(self, tmp_path):
        """An assemble warning, a manifest entry it cannot use and a snippet it skips each give one line."""
        forge = _rebuild_project(tmp_path)
        noroot = forge.export("noroot", "0.2.0", snippet="[noroot v0.2.0]\n|IMPORTANT: no root\n")
        forge.exports["broken"] = {"active_version": "3.0.0", "versions": {}}
        forge.save()
        badsnip = forge.export("badsnip", "1.0.0", snippet="just prose\n")
        result = mod.cmd_rebuild(str(tmp_path), "claude-code", str(forge.skills), dropped=["gone"])
        assert result["updated"] == [str(tmp_path / "CLAUDE.md")]
        assert result["warnings"] == [
            f"CLAUDE.md: noroot: {noroot / 'context-snippet.md'} has no root: field, so its row keeps no root path",
            "CLAUDE.md: broken: its manifest entry cannot be used (active_version 3.0.0 has no entry under versions), "
            "so it has no row",
            f"CLAUDE.md: badsnip: its snippet {badsnip / 'context-snippet.md'} was skipped: its first line is not a "
            "[skill-name vX.Y.Z] row header",
        ]

    @pytest.mark.parametrize("step", ["assemble", "replace"])
    def test_a_file_whose_step_fails_is_failed_and_the_next_is_rebuilt(self, tmp_path, monkeypatch, step):
        """A file whose assemble or replace returns an error is in `failed` with that error, never in `updated`."""
        forge = _rebuild_project(tmp_path)
        claude, agents = tmp_path / "CLAUDE.md", tmp_path / "AGENTS.md"
        kept = claude.read_bytes()
        real = getattr(mod, f"cmd_{step}")

        def fail_on_claude(path, *args, **kwargs):
            if Path(path) == claude:
                return {"status": "error", "error": f"{step} refused it"}
            return real(path, *args, **kwargs)

        monkeypatch.setattr(mod, f"cmd_{step}", fail_on_claude)
        stage = tmp_path / "os-temp"
        stage.mkdir()
        monkeypatch.setattr(tempfile, "tempdir", str(stage))
        result = mod.cmd_rebuild(str(tmp_path), "claude-code,codex", str(forge.skills), dropped=["gone"])
        assert result["failed"] == [{"file": str(claude), "context_file": "CLAUDE.md", "error": f"{step} refused it"}]
        assert result["updated"] == [str(agents)]
        assert claude.read_bytes() == kept, "the file is left as it was"
        assert "|[foo v1.0.0]|root: .agents/skills/foo/" in _section_body(agents)
        assert not list(stage.iterdir()) and not list(tmp_path.rglob("*.skf-content")), "no staged body is left"

    def test_an_orphan_row_assemble_refuses_fails_each_file_that_reads_it(self, tmp_path):
        """A marker variant in an orphan row passes check, and assemble refuses every target that reads that row."""
        forge = _rebuild_project(tmp_path)
        claude, agents = tmp_path / "CLAUDE.md", tmp_path / "AGENTS.md"
        forge.context("CLAUDE.md", "|[foo v1.0.0]|root: skills/foo/", "|[ext v1.0]|root: x/ext/\n|note <!--SKF:END-->")
        before = {path: path.read_bytes() for path in (claude, agents)}
        assert mod.cmd_check(str(claude))["case"] == "regenerate"
        result = mod.cmd_rebuild(str(tmp_path), "claude-code,codex", str(forge.skills), dropped=["gone"])
        assert result["updated"] == []
        assert [f["file"] for f in result["failed"]] == [str(claude), str(agents)]
        assert all("an orphan row to keep holds an SKF marker" in f["error"] for f in result["failed"])
        assert {path: path.read_bytes() for path in (claude, agents)} == before

    def test_a_bad_dropped_name_exits_2(self, tmp_path):
        proc = _rebuild_cli("--project-root", str(tmp_path), "--skills-folder", str(tmp_path), "--dropped", "a/b",
                            tmp=tmp_path)
        assert proc.returncode == 2

    @pytest.mark.parametrize("override", [None, "skills/"], ids=["ide-roots", "override"])
    def test_drop_runs_the_call_it_documents(self, tmp_path, override):
        """Drop §3's call, filled in as an agent fills it, without a shell."""
        forge = _rebuild_project(tmp_path)
        [call] = [c for c in _helper_calls(_part(_md(DROP_EXECUTE), "### 3. Rebuild Context Files", "### 4. "))]
        assert call == DROP_REBUILD
        values = {"rebuildManagedSectionsHelper": str(SCRIPT), "ides": "claude-code,codex",
                  "skills_output_folder": str(forge.skills), "target_skill": "gone",
                  "snippet_skill_root_override": override or ""}
        call = call.replace(OVERRIDE_GROUP, OVERRIDE_GROUP[1:-1] if override else "")
        call = call.replace("{project-root}", "@@project_root@@")  # the hyphen is not a \w placeholder
        values["project_root"] = str(tmp_path)
        argv = [re.sub(r"@@(\w+)@@", lambda m: values[m.group(1)], word)
                for word in shlex.split(re.sub(r"\{(\w+)\}", r"@@\1@@", call))]
        assert argv[:3] == ["uv", "run", str(SCRIPT)]
        proc = subprocess.run([sys.executable, *argv[2:]], capture_output=True, timeout=60)
        assert proc.returncode == 0, proc.stdout + proc.stderr
        out = json.loads(proc.stdout.decode("utf-8"))
        assert out["updated"] == [str(tmp_path / "CLAUDE.md"), str(tmp_path / "AGENTS.md")]
        agents = _section_body(tmp_path / "AGENTS.md")
        assert f"|[foo v1.0.0]|root: {override or '.agents/skills/'}foo/" in agents and "gone" not in agents
