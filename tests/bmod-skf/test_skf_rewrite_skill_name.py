#!/usr/bin/env python3
"""Tests for skf-rewrite-skill-name.py.

The context-snippet transform must leave nothing skf-verify-no-trace.py
counts as a leftover (rename §5 rolls back on any) in a snippet that follows
SKF's templates, and must change nothing but the places those templates write
the name. So its tests render every snippet template SKF writes from src/,
also with names that are words of the template itself, and run the rewrite
against the verifier's own token rule, whose copy here is pinned by ast
parity. The JSON kinds' --moved-folder paths are tested on the fields real
SKF skills carry, and never touch a value that names the upstream source or a
file in it. A skill named after its library, rendered from create-skill's and
Quick Skill's own writers, renames clean: its source facts stay as they are
and the verifier skips them. The batch mode rename §2 calls moves each
version's package and rewrites its files in one call, and the commit-gate
tests run through it.
"""

from __future__ import annotations

import ast
import importlib.util
import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path
from typing import NamedTuple

import pytest

REPO = Path(__file__).resolve().parents[2]
SRC = REPO / "skills"
SCRIPT = SRC / "bmod-skf" / "scripts" / "skf-rewrite-skill-name.py"
VERIFY_SCRIPT = SRC / "bmod-skf" / "scripts" / "skf-verify-no-trace.py"

spec = importlib.util.spec_from_file_location("skf_rewrite_skill_name", SCRIPT)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

_vspec = importlib.util.spec_from_file_location("skf_verify_no_trace_for_rewrite", VERIFY_SCRIPT)
verify_mod = importlib.util.module_from_spec(_vspec)
_vspec.loader.exec_module(verify_mod)


def run_cli(*args):
    """Invoke the script as a subprocess; return (returncode, parsed_stdout_or_None, stderr)."""
    proc = subprocess.run(
        [sys.executable, str(SCRIPT), *[str(a) for a in args]],
        capture_output=True,
        text=True,
    )
    parsed = None
    if proc.stdout.strip():
        try:
            parsed = json.loads(proc.stdout)
        except json.JSONDecodeError:
            parsed = None
    return proc.returncode, parsed, proc.stderr


OLD = "rename"
NEW = "rename-skill"


# --- Frontmatter transform ----------------------------------------------------


class TestFrontmatter:
    def test_replaces_name_in_frontmatter_only(self):
        content = (
            "---\n"
            "name: rename\n"
            "description: A skill about the rename operation\n"
            "---\n"
            "# rename\n"
            "This body legitimately mentions rename and renamed things.\n"
        )
        new, old, matched = mod.rewrite_frontmatter_name(content, NEW)
        assert matched is True
        assert old == "rename"
        assert "name: rename-skill\n" in new
        # Body mentions preserved verbatim (not substituted).
        assert "This body legitimately mentions rename and renamed things." in new
        # description field untouched even though it contains "rename".
        assert "description: A skill about the rename operation" in new

    def test_substring_key_not_matched(self):
        # `renamed:` and a nested `  name:` must not be mistaken for the top-level name.
        content = (
            "---\n"
            "name: rename\n"
            "metadata:\n"
            "  name: nested-should-not-change\n"
            "renamed: 2020\n"
            "---\n"
            "body\n"
        )
        new, old, matched = mod.rewrite_frontmatter_name(content, NEW)
        assert old == "rename"
        assert "name: rename-skill\n" in new
        assert "  name: nested-should-not-change" in new
        assert "renamed: 2020" in new

    def test_preserves_quotes(self):
        content = "---\nname: 'rename'\ndescription: x\n---\nbody\n"
        new, old, matched = mod.rewrite_frontmatter_name(content, NEW)
        assert old == "rename"
        assert "name: 'rename-skill'\n" in new

    def test_missing_name_field(self):
        content = "---\ndescription: x\n---\nbody\n"
        new, old, matched = mod.rewrite_frontmatter_name(content, NEW)
        assert matched is False
        assert new == content

    def test_no_frontmatter_raises(self):
        with pytest.raises(ValueError):
            mod.rewrite_frontmatter_name("# just a body\n", NEW)

    def test_no_closing_delimiter_raises(self):
        with pytest.raises(ValueError):
            mod.rewrite_frontmatter_name("---\nname: rename\nno closing\n", NEW)


# --- JSON transforms ----------------------------------------------------------


class TestJsonField:
    def test_metadata_name_roundtrip_preserves_key_order(self):
        content = json.dumps(
            {"name": "rename", "version": "1.0.0", "language": "python"}, indent=2
        )
        new, old, matched = mod.rewrite_json_field(content, "name", NEW)
        assert old == "rename"
        assert matched is True
        data = json.loads(new)
        assert data["name"] == NEW
        assert list(data.keys()) == ["name", "version", "language"]
        assert new.endswith("\n")

    def test_provenance_skill_name(self):
        content = json.dumps({"skill_name": "rename", "entries": []}, indent=2)
        new, old, matched = mod.rewrite_json_field(content, "skill_name", NEW)
        assert old == "rename"
        assert json.loads(new)["skill_name"] == NEW

    def test_absent_field_is_set(self):
        content = json.dumps({"version": "1.0.0"}, indent=2)
        new, old, matched = mod.rewrite_json_field(content, "name", NEW)
        assert matched is False
        assert old is None
        assert json.loads(new)["name"] == NEW

    def test_invalid_json_raises(self):
        with pytest.raises(ValueError):
            mod.rewrite_json_field("{not valid", "name", NEW)


# --- Context-snippet transform ------------------------------------------------


class TestContextSnippet:
    def test_header_and_ide_root(self):
        content = "[rename v1.2.0]|root: .windsurf/skills/rename/\n|IMPORTANT: read me\n"
        new, details = mod.rewrite_context_snippet(content, OLD, NEW)
        assert details["header_rewritten"] is True
        assert "[rename-skill v1.2.0]" in new
        assert "root: .windsurf/skills/rename-skill/" in new
        assert details["roots"] == [
            {"old": ".windsurf/skills/rename/", "new": ".windsurf/skills/rename-skill/"}
        ]

    def test_draft_skills_prefix(self):
        content = "[rename v0.1.0]|root: skills/rename/\n"
        new, details = mod.rewrite_context_snippet(content, OLD, NEW)
        assert "root: skills/rename-skill/" in new

    def test_legacy_nested_form_flattens(self):
        content = "[rename v0.1.0]|root: skills/rename/active/rename/\n"
        new, details = mod.rewrite_context_snippet(content, OLD, NEW)
        assert "root: skills/rename-skill/" in new
        assert "active" not in new

    def test_prefix_containing_old_name_preserved(self):
        # A prefix segment that merely contains the old name must survive.
        content = "[rename v1.0.0]|root: .claude/rename-tools/rename/\n"
        new, details = mod.rewrite_context_snippet(content, OLD, NEW)
        assert "root: .claude/rename-tools/rename-skill/" in new

    def test_header_substring_not_matched(self):
        # old_name is a substring of the actual header name -> no change.
        content = "[renamer v1.0.0]|root: .claude/skills/renamer/\n"
        new, details = mod.rewrite_context_snippet(content, OLD, NEW)
        assert new == content
        assert details["header_rewritten"] is False
        assert details["roots"] == []


# --- CLI: atomic write + exit codes -------------------------------------------


class TestCli:
    def test_frontmatter_writes_atomically(self, tmp_path):
        f = tmp_path / "SKILL.md"
        f.write_text("---\nname: rename\ndescription: x\n---\n# rename\nrename body\n")
        rc, out, err = run_cli(f, "--kind", "skill-frontmatter", "--old-name", OLD, "--new-name", NEW)
        assert rc == 0, err
        assert out["changed"] is True
        assert out["wrote"] == str(f)
        text = f.read_text()
        assert "name: rename-skill\n" in text
        assert "rename body" in text  # body preserved

    def test_metadata_cli(self, tmp_path):
        f = tmp_path / "metadata.json"
        f.write_text(json.dumps({"name": "rename", "version": "1.0.0"}, indent=2) + "\n")
        rc, out, err = run_cli(f, "--kind", "metadata-json", "--old-name", OLD, "--new-name", NEW)
        assert rc == 0, err
        assert json.loads(f.read_text())["name"] == NEW

    def test_no_change_no_write(self, tmp_path):
        f = tmp_path / "metadata.json"
        f.write_text(json.dumps({"name": NEW}, indent=2) + "\n")
        rc, out, err = run_cli(f, "--kind", "metadata-json", "--old-name", OLD, "--new-name", NEW)
        assert rc == 0, err
        assert out["changed"] is False
        assert out["wrote"] is None

    def test_dry_run_does_not_write(self, tmp_path):
        f = tmp_path / "SKILL.md"
        original = "---\nname: rename\ndescription: x\n---\nbody\n"
        f.write_text(original)
        rc, out, err = run_cli(
            f, "--kind", "skill-frontmatter", "--old-name", OLD, "--new-name", NEW, "--dry-run"
        )
        assert rc == 0, err
        assert out["dry_run"] is True
        assert "name: rename-skill" in out["new_content"]
        assert f.read_text() == original  # unchanged on disk

    def test_invalid_new_name_exit_1(self, tmp_path):
        f = tmp_path / "metadata.json"
        f.write_text(json.dumps({"name": "rename"}) + "\n")
        rc, out, err = run_cli(f, "--kind", "metadata-json", "--old-name", OLD, "--new-name", "Bad Name")
        assert rc == 1

    def test_missing_target_exit_1(self, tmp_path):
        rc, out, err = run_cli(
            tmp_path / "nope.json", "--kind", "metadata-json", "--old-name", OLD, "--new-name", NEW
        )
        assert rc == 1

    def test_malformed_skill_md_exit_2(self, tmp_path):
        f = tmp_path / "SKILL.md"
        f.write_text("# no frontmatter here\n")
        rc, out, err = run_cli(f, "--kind", "skill-frontmatter", "--old-name", OLD, "--new-name", NEW)
        assert rc == 2

    def test_invalid_json_exit_2(self, tmp_path):
        f = tmp_path / "metadata.json"
        f.write_text("{not valid json")
        rc, out, err = run_cli(f, "--kind", "metadata-json", "--old-name", OLD, "--new-name", NEW)
        assert rc == 2


# --- The snippet transform and the §5 verifier share one token rule ------------


def _top_level_node(path: Path, name: str) -> str:
    """ast.dump of the top-level def named `name` (comments ignored)."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return ast.dump(node)
        if isinstance(node, ast.Assign) and any(
                isinstance(t, ast.Name) and t.id == name for t in node.targets):
            return ast.dump(node)
    raise AssertionError(f"{name} not found at the top level of {path.name}")


class TestNameTokenParity:
    """The rewriter's copy of the verifier's name-token rule stays identical."""

    def test_copy_is_identical(self):
        assert _top_level_node(SCRIPT, "_name_token_re") == _top_level_node(VERIFY_SCRIPT, "_name_token_re"), (
            "_name_token_re differs between skf-rewrite-skill-name.py and skf-verify-no-trace.py; "
            "keep the copies identical")

    @pytest.mark.parametrize("path", [SCRIPT, VERIFY_SCRIPT], ids=lambda p: p.name)
    def test_copies_carry_keep_identical_notes(self, path):
        text = path.read_text(encoding="utf-8")
        assert "Keep identical to _name_token_re in" in text
        assert "tests/bmod-skf/test_skf_rewrite_skill_name.py pins the copies" in text

    def test_the_source_fact_keys_are_the_verifiers(self):
        """The paths transform leaves exactly the values the verifier skips, plus the files in the source."""
        assert _top_level_node(SCRIPT, "SOURCE_FACT_KEYS") == _top_level_node(VERIFY_SCRIPT, "SOURCE_FACT_KEYS"), (
            "SOURCE_FACT_KEYS differs between skf-rewrite-skill-name.py and skf-verify-no-trace.py; "
            "keep the copies identical")
        for path in (SCRIPT, VERIFY_SCRIPT):
            text = path.read_text(encoding="utf-8")
            assert "Keep identical to SOURCE_FACT_KEYS in" in text
            assert "tests/bmod-skf/test_skf_rewrite_skill_name.py pins the copies" in text
        assert mod.UPSTREAM_KEYS == frozenset(UPSTREAM_KEYS)
        assert mod.UPSTREAM_KEYS - verify_mod.SOURCE_FACT_KEYS == {"source_file", "co_import_files"}

    @pytest.mark.parametrize("fn_name", ["rewrite_context_snippet", "_moved_path_re"])
    def test_transforms_match_with_the_copy(self, fn_name):
        """No parallel regex: the snippet and path transforms find the name with _name_token_re."""
        tree = ast.parse(SCRIPT.read_text(encoding="utf-8"))
        fn = next(n for n in tree.body
                  if isinstance(n, ast.FunctionDef) and n.name == fn_name)
        called = {c.func.id for c in ast.walk(fn)
                  if isinstance(c, ast.Call) and isinstance(c.func, ast.Name)}
        assert "_name_token_re" in called


# --- Every snippet template SKF writes, rendered --------------------------------

# A template's first line: `[{name-placeholder}[-suffix] v{version...}]|root: ...`.
TEMPLATE_HEADER_RE = re.compile(r"^\[(?P<name>\{[^{}\s]+\}[a-z0-9-]*) v\{[^\]]*\}\]\|root: ")
FENCE_LINE_RE = re.compile(r"^\s*(`{3,}|~{3,})")
# Where SKF's snippet templates live today; a new template must be added here
# (and so to the rename checks below) on purpose.
TEMPLATE_SITES = {
    "skills/bmod-skf/scripts/shared/references/skill-sections.md": 1,
    "skills/skf-create-skill/references/assembly-component-library.md": 1,
    "skills/skf-quick-skill/assets/skill-template.md": 1,
    "skills/skf-export-skill/assets/snippet-format.md": 2,
    "skills/skf-create-stack-skill/assets/stack-skill-template.md": 1,
}


class Template(NamedTuple):
    rel: str
    line: int
    name_expr: str  # `{skill-name}` or `{stack_name}`
    text: str


def _snippet_templates() -> list[Template]:
    """Every snippet template in a fenced block of a src/**/*.md file.

    A template runs from its header line to the first blank or fence line.
    """
    found = []
    for path in sorted(SRC.rglob("*.md")):
        rel = path.relative_to(REPO).as_posix()
        lines = path.read_text(encoding="utf-8").split("\n")
        fence = None
        for i, line in enumerate(lines):
            m = FENCE_LINE_RE.match(line)
            if m:
                marker = m.group(1)
                if fence is None:
                    fence = marker
                elif marker[0] == fence[0] and len(marker) >= len(fence) and not line.strip()[len(marker):]:
                    fence = None
                continue
            if fence is None:
                continue
            header = TEMPLATE_HEADER_RE.match(line.strip())
            if not header:
                continue
            indent = len(line) - len(line.lstrip())
            body = []
            for nxt in lines[i:]:
                if not nxt.strip() or FENCE_LINE_RE.match(nxt):
                    break
                body.append(nxt[indent:])
            found.append(Template(rel, i + 1, header.group("name"), "\n".join(body) + "\n"))
    return found


SNIPPET_TEMPLATES = _snippet_templates()


def _render(template: Template, name: str) -> str:
    """The snippet SKF writes from `template` for a skill called `name`."""
    m = re.fullmatch(r"(\{[^{}]+\})([a-z0-9-]*)", template.name_expr)
    placeholder, suffix = m.group(1), m.group(2)
    assert name.endswith(suffix), (name, suffix)
    out = template.text.replace(placeholder, name[: len(name) - len(suffix)])
    out = re.sub(r"\{version[^{}]*\}", "1.4.0", out)
    out = out.replace("{skill_root}", ".claude/skills/")
    return re.sub(r"\{[^{}\n]*\}", "details", out)


def _is_stack(template: Template) -> bool:
    """A stack template: the name it renders always ends in `-stack`."""
    return template.name_expr.endswith("-stack") or template.name_expr == "{stack_name}"


def _name_pairs(template: Template):
    """(old, new) pairs: a name inside the new one, and the new one inside the old."""
    if _is_stack(template):
        return [("acme-stack", "acme-web-stack"), ("web-acme-stack", "acme-stack")]
    return [(OLD, NEW), ("oms-cognee", "cognee")]


def _template_id(template: Template) -> str:
    return f"{template.rel}:{template.line}"


class TestSnippetTemplates:
    def test_template_sites_are_exactly_these(self):
        counts: dict[str, int] = {}
        for t in SNIPPET_TEMPLATES:
            counts[t.rel] = counts.get(t.rel, 0) + 1
        assert counts == TEMPLATE_SITES

    @pytest.mark.parametrize("pair", [0, 1])
    @pytest.mark.parametrize("template", SNIPPET_TEMPLATES, ids=_template_id)
    def test_rewrite_equals_the_template_rendered_with_the_new_name(self, template, pair):
        old, new = _name_pairs(template)[pair]
        before = _render(template, old)
        token = verify_mod._name_token_re(old)
        important = [line for line in before.split("\n") if line.startswith("|IMPORTANT:")]
        assert len(important) == 1 and token.search(important[0]), "the template names the skill on its IMPORTANT line"
        rewritten, details = mod.rewrite_context_snippet(before, old, new)
        assert rewritten == _render(template, new)
        assert not token.search(rewritten), "rename §5 would flag what is left"
        assert details["header_rewritten"] is True
        assert details["mentions"] == len(token.findall(before)) - 1  # every mention but the root's

    @pytest.mark.parametrize("template", SNIPPET_TEMPLATES, ids=_template_id)
    def test_rename_of_a_template_skill_passes_the_commit_gate(self, tmp_path, template):
        """Rename §3 then §5 on a skill whose snippet follows the template: verify exits 0."""
        old, new = _name_pairs(template)[0]
        code, verdict = _rename_and_verify(tmp_path, old, new, _render(template, old))
        assert code == 0 and verdict["clean"] is True, verdict["hard_matches"]

    # A stack's name ends in -stack, which no template word does, so the stack
    # templates have no such name.
    @pytest.mark.parametrize(
        "template", [t for t in SNIPPET_TEMPLATES if t.name_expr.endswith("}") and not _is_stack(t)],
        ids=_template_id)
    def test_a_name_that_is_a_word_of_the_template_changes_only_the_name(self, template):
        """A skill called `api`, `root`, `data`, `md` ...: the template's own words stay.

        The rewrite still equals the template rendered with the new name, so a field
        label (`|api:`, `root:`) or a fixed word ("training data", "SKILL.md") is never
        renamed; §5 then finds the old name in that word and rolls the rename back.
        """
        words = sorted(set(re.findall(r"(?<![a-z0-9-])[a-z][a-z0-9-]*(?![a-z0-9-])", _render(template, "x-y")))
                       - {"x-y"})
        assert {"root", "read", "code", "data", "md"} <= set(words), words
        wrong = []
        for old in words:
            new = old + "-kit"
            rewritten, _ = mod.rewrite_context_snippet(_render(template, old), old, new)
            if rewritten != _render(template, new):
                wrong.append(old)
            assert verify_mod._name_token_re(old).search(rewritten), f"{old}: §5 would let this commit"
        assert not wrong, f"the rewrite changed the template's own words for: {wrong}"

    def test_a_skill_called_like_a_field_label_rolls_back(self, tmp_path):
        """`api` renamed: the snippet keeps its `|api:` label and §5 stops the rename on it."""
        template = next(t for t in SNIPPET_TEMPLATES if t.rel.endswith("shared/references/skill-sections.md"))
        code, verdict = _rename_and_verify(tmp_path, "api", "api-client", _render(template, "api"))
        assert code == 1 and verdict["clean"] is False
        assert [(m["region"], m["text"]) for m in verdict["hard_matches"]] == [
            ("context-snippet", "|api: details")]


def _write_version(skill_group: Path, forge_group: Path, old, snippet, metadata=None, provenance=None,
                   skill_md=None):
    """Version 1.4.0 of a skill named `old`: its package in `skill_group`, its provenance map in `forge_group`."""
    package = skill_group / "1.4.0" / old
    package.mkdir(parents=True)
    (forge_group / "1.4.0").mkdir(parents=True)
    files = {
        package / "SKILL.md": skill_md or f"---\nname: {old}\ndescription: Use when x.\n---\n# {old}\n",
        package / "metadata.json": json.dumps(metadata or {"name": old, "version": "1.4.0"}, indent=2) + "\n",
        package / "context-snippet.md": snippet,
        forge_group / "1.4.0" / "provenance-map.json": (
            json.dumps(provenance or {"skill_name": old, "entries": []}, indent=2) + "\n"),
    }
    for path, text in files.items():
        path.write_bytes(text.encode("utf-8"))


def _rename_and_verify(tmp_path, old, new, snippet, metadata=None, provenance=None, moved_folders=None):
    """Rename §2's batch call on one version as §1 leaves it, then the §5 verifier: (exit code, verdict).

    `moved_folders` defaults to what §2 passes when the forge folder moves: the
    skills folder and the forge folder.
    """
    skills, forge = tmp_path / "skills", tmp_path / "forge-data"
    skill_group, forge_group = skills / new, forge / new
    _write_version(skill_group, forge_group, old, snippet, metadata, provenance)
    if moved_folders is None:
        moved_folders = [str(skills), str(forge)]
    extra = [arg for folder in moved_folders for arg in ("--moved-folder", folder)]
    proc = subprocess.run(
        [sys.executable, str(SCRIPT), "--skill-group", str(skill_group), "--versions", "1.4.0",
         "--old-name", old, "--new-name", new, "--forge-group", str(forge_group), *extra],
        capture_output=True, encoding="utf-8")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert json.loads(proc.stdout)["renamed_versions"] == ["1.4.0"]
    proc = subprocess.run(
        [sys.executable, str(VERIFY_SCRIPT), str(skill_group), "--forge-group", str(forge_group),
         "--old-name", old, "--new-name", new, "--versions", "1.4.0"],
        capture_output=True, encoding="utf-8")
    return proc.returncode, json.loads(proc.stdout)


# The snippet of a real SKF skill (oh-my-skills' oms-uitripled 0.1.0), the one
# whose rename rolled back at §5 in the live run. Its IMPORTANT line names the
# library ("uitripled") where the template names the skill; that mention is not
# the old name as a token and stays.
LIVE_SNIPPET = (
    "[oms-uitripled v0.1.0]|root: skills/oms-uitripled/\n"
    "|IMPORTANT: oms-uitripled v0.1.0 — read SKILL.md before writing uitripled code. Do NOT rely on training data.\n"
    "|quick-start:SKILL.md#quick-start\n"
    "|api: ThemeProvider, useTheme, UILibraryProvider, useUILibrary, cn(), sanitizeSlug(), generateUniqueSlug(), "
    "GAP_VALUES, generateGridCode(), mergeComponentImports(), add()\n"
    "|gotchas: Copy-paste distribution — NEVER barrel-import from @uitripled/react-shadcn (src/index.ts empty by "
    "design); all 171 entries require `\"use client\"` because every one depends on framer-motion.\n"
)


class TestSnippetMentions:
    def test_live_run_snippet(self):
        new, details = mod.rewrite_context_snippet(LIVE_SNIPPET, "oms-uitripled", "uitripled-kit")
        expected = LIVE_SNIPPET.replace(
            "[oms-uitripled v0.1.0]|root: skills/oms-uitripled/", "[uitripled-kit v0.1.0]|root: skills/uitripled-kit/"
        ).replace("|IMPORTANT: oms-uitripled v0.1.0", "|IMPORTANT: uitripled-kit v0.1.0")
        assert new == expected
        assert details["mentions"] == 2
        assert not verify_mod._name_token_re("oms-uitripled").search(new)

    def test_root_prefix_is_never_rewritten(self):
        """A prefix that is the old name stays: only the trailing segment is the skill's."""
        content = (
            "[skills v1.0.0]|root: .claude/skills/skills/\n"
            "|IMPORTANT: skills v1.0.0 — read SKILL.md before writing skills code.\n"
        )
        new, details = mod.rewrite_context_snippet(content, "skills", "skill-pack")
        assert new == (
            "[skill-pack v1.0.0]|root: .claude/skills/skill-pack/\n"
            "|IMPORTANT: skill-pack v1.0.0 — read SKILL.md before writing skill-pack code.\n"
        )
        assert details["mentions"] == 3
        assert details["roots"] == [{"old": ".claude/skills/skills/", "new": ".claude/skills/skill-pack/"}]

    def test_longer_names_that_contain_the_old_name_stay(self):
        content = "[rename v1.0.0]|root: skills/rename/\n|IMPORTANT: rename v1.0.0 — see renamer and rename-skill.\n"
        new, _ = mod.rewrite_context_snippet(content, OLD, NEW)
        assert new.endswith("|IMPORTANT: rename-skill v1.0.0 — see renamer and rename-skill.\n")

    def test_cli_reports_the_mentions(self, tmp_path):
        f = tmp_path / "context-snippet.md"
        f.write_bytes(_render(SNIPPET_TEMPLATES[0], OLD).encode("utf-8"))
        proc = subprocess.run(
            [sys.executable, str(SCRIPT), str(f), "--kind", "context-snippet", "--old-name", OLD, "--new-name", NEW],
            capture_output=True, encoding="utf-8")
        assert proc.returncode == 0, proc.stderr
        out = json.loads(proc.stdout)
        assert out["mentions_rewritten"] == 3  # the header and the IMPORTANT line's two
        assert out["header_rewritten"] is True and out["matched"] is True and out["changed"] is True

    def test_a_mention_alone_counts_as_matched(self, tmp_path):
        f = tmp_path / "context-snippet.md"
        f.write_bytes("[rename-skill v1.0.0]|root: skills/rename-skill/\n|IMPORTANT: rename v1.0.0\n".encode("utf-8"))
        proc = subprocess.run(
            [sys.executable, str(SCRIPT), str(f), "--kind", "context-snippet", "--old-name", OLD, "--new-name", NEW],
            capture_output=True, encoding="utf-8")
        out = json.loads(proc.stdout)
        assert out["matched"] is True and out["header_rewritten"] is False and out["mentions_rewritten"] == 1
        assert f.read_text(encoding="utf-8").endswith("|IMPORTANT: rename-skill v1.0.0\n")

    def test_a_mention_outside_the_template_slots_stays_and_rolls_back(self, tmp_path):
        """A later line that names the skill is the library's content: §5 stops the rename on it."""
        template = next(t for t in SNIPPET_TEMPLATES if t.rel.endswith("skf-export-skill/assets/snippet-format.md"))
        gotchas = "|gotchas: oms-cognee.add() needs await"
        snippet = _render(template, "oms-cognee").replace("|gotchas: details", gotchas)
        assert snippet.count(gotchas) == 1
        new, details = mod.rewrite_context_snippet(snippet, "oms-cognee", "cognee")
        assert new == _render(template, "cognee").replace("|gotchas: details", gotchas)
        assert details["mentions"] == 3  # the header and the IMPORTANT line's two
        code, verdict = _rename_and_verify(tmp_path, "oms-cognee", "cognee", snippet)
        assert code == 1 and [(m["region"], m["text"]) for m in verdict["hard_matches"]] == [
            ("context-snippet", gotchas)]


# --- --moved-folder: paths into the folders the rename moves ---------------------

# The fields real SKF skills carry, from update-skill runs (oh-my-skills:
# update_operations[].test_report in oms-uitripled, which stopped the live
# rename at §5; last_update.test_report in oms-cognee;
# update_metadata.test_report_path in oms-storybook-react-vite). Each is a path
# into the forge folder that §3 moves and §8 deletes, and §5 flags each one.
LEGACY_PROVENANCE = {
    "provenance_version": "2.0",
    "skill_name": "oms-uitripled",
    "source_repo": "https://github.com/moumen-soliman/uitripled",
    "update_operations": [{
        "trigger": "test-report (gap-driven)",
        "test_report": "forge-data/oms-uitripled/0.1.0/test-report-oms-uitripled.md",
        "files_changed": 2,
    }],
    "last_update": {"trigger": "from-test-report",
                    "test_report": "forge-data/oms-uitripled/0.1.0/test-report-oms-uitripled.md"},
    "update_metadata": {
        "test_report_path": "forge-data/oms-uitripled/0.1.0/test-report-oms-uitripled.md",
        "notes": "Second gap-driven pass — see forge-data/oms-uitripled/0.1.0 for the report.",
    },
    "entries": [{"export_name": "ThemeProvider", "source_library": "@uitripled/react-shadcn",
                 "source_file": "packages/components/react-shadcn/src/components/theme-provider.tsx"}],
}


# The values the paths transform never changes: the verifier's source facts,
# and the files in the source. A copy of the helper's UPSTREAM_KEYS, pinned in
# TestNameTokenParity.
UPSTREAM_KEYS = ("source_repo", "source_root", "source_commit", "source_ref", "source_package", "source_library",
                 "source_file", "co_import_files")


class TestMovedPaths:
    OLD, NEW = "oms-uitripled", "uitripled-kit"

    FOLDERS = ("/home/me/proj/forge-data", "/home/me/proj/skills", "C:\\proj\\forge-data")

    def _rewrite(self, value, folders=FOLDERS, old=None, new=None):
        text = json.dumps({"v": value}, indent=2) + "\n"
        out, paths = mod.rewrite_moved_paths(text, old or self.OLD, new or self.NEW, list(folders))
        return json.loads(out)["v"], paths

    def test_legacy_test_report_fields(self):
        text = json.dumps(LEGACY_PROVENANCE, indent=2) + "\n"
        out, paths = mod.rewrite_moved_paths(text, self.OLD, self.NEW, ["forge-data", "skills"])
        data = json.loads(out)
        report = "forge-data/uitripled-kit/0.1.0/test-report-oms-uitripled.md"
        assert data["update_operations"][0]["test_report"] == report
        assert data["last_update"]["test_report"] == report
        assert data["update_metadata"]["test_report_path"] == report
        assert data["update_metadata"]["notes"] == "Second gap-driven pass — see forge-data/uitripled-kit/0.1.0 for the report."
        expected = json.loads(json.dumps(LEGACY_PROVENANCE))
        for place in (expected["update_operations"][0], expected["last_update"]):
            place["test_report"] = report
        expected["update_metadata"]["test_report_path"] = report
        expected["update_metadata"]["notes"] = data["update_metadata"]["notes"]
        assert data == expected and list(data) == list(LEGACY_PROVENANCE)  # nothing else, key order kept
        assert len(paths) == 4

    @pytest.mark.parametrize("value, expected", [
        ("skills/oms-uitripled/0.1.0/oms-uitripled/SKILL.md", "skills/uitripled-kit/0.1.0/uitripled-kit/SKILL.md"),
        ("skills/oms-uitripled/active/oms-uitripled/", "skills/uitripled-kit/active/uitripled-kit/"),
        ("skills/oms-uitripled/0.1.0/references/api.md", "skills/uitripled-kit/0.1.0/references/api.md"),
        ("skills/oms-uitripled/0.1.0/oms-uitripled.md", "skills/uitripled-kit/0.1.0/oms-uitripled.md"),
        ("/home/me/proj/forge-data/oms-uitripled/0.1.0/x.md", "/home/me/proj/forge-data/uitripled-kit/0.1.0/x.md"),
        ("C:\\proj\\forge-data\\oms-uitripled\\0.1.0\\x.md", "C:\\proj\\forge-data\\uitripled-kit\\0.1.0\\x.md"),
        ("forge-data/oms-uitripled", "forge-data/uitripled-kit"),
        ("./forge-data/oms-uitripled/0.1.0/x.md", "./forge-data/uitripled-kit/0.1.0/x.md"),
        ("see forge-data/oms-uitripled/0.1.0 for the report", "see forge-data/uitripled-kit/0.1.0 for the report"),
    ])
    def test_paths_into_a_moved_folder(self, value, expected):
        assert self._rewrite(value)[0] == expected

    @pytest.mark.parametrize("value, expected", [
        ("_bmad-output/skills/oms-uitripled/0.1.0/oms-uitripled/SKILL.md",
         "_bmad-output/skills/uitripled-kit/0.1.0/uitripled-kit/SKILL.md"),
        ("skills/oms-uitripled/0.1.0/SKILL.md", "skills/uitripled-kit/0.1.0/SKILL.md"),
        ("/home/me/proj/_bmad-output/skills/oms-uitripled/", "/home/me/proj/_bmad-output/skills/uitripled-kit/"),
        ("/home/me/other/skills/oms-uitripled/", "/home/me/other/skills/oms-uitripled/"),
    ])
    def test_a_nested_folder_matches_as_its_last_components_or_in_full(self, value, expected):
        assert self._rewrite(value, folders=("/home/me/proj/_bmad-output/skills",))[0] == expected

    @pytest.mark.parametrize("value", [
        "https://github.com/acme/oms-uitripled",  # not under a moved folder
        "my-forge-data/oms-uitripled/0.1.0/x.md",  # another folder
        "forge-data/oms-uitripled-v2/0.1.0/x.md",  # a longer name
        "forge-data/oms-uitripled.bak/x.md",  # not the folder's own segment
        "test-report oms-uitripled 79.68% FAIL",  # prose, not a path
        "forge-data/other/oms-uitripled/x.md",  # the name deeper than the skill folder
        "https://github.com/skills/oms-uitripled",  # a repository of an org called like the folder
        "https://github.com/acme/skills/oms-uitripled/blob/main/README.md",  # a URL through such a folder
        "/home/me/.skf/workspace/repos/github.com/skills/oms-uitripled",  # a clone under such an org
        "/elsewhere/forge-data/oms-uitripled/x.md",  # an absolute path into another forge folder
        "D:\\other\\forge-data\\oms-uitripled\\x.md",  # the same on Windows
        "docs/authoritative/skills/oms-uitripled/llms.txt",  # a promoted doc's namespaced source path
        "vendor/skills/oms-uitripled/x.py",  # the folder's name further in
    ])
    def test_everything_else_stays(self, value):
        assert self._rewrite(value) == (value, [])

    @pytest.mark.parametrize("nested", [False, True], ids=["top-level", "nested"])
    @pytest.mark.parametrize("key", UPSTREAM_KEYS)
    def test_the_upstream_values_stay(self, key, nested):
        """A value naming the source or a file in it is the source's layout, even as a path into a moved folder."""
        value = "skills/oms-uitripled/scripts/fill.py"
        if key == "co_import_files":
            value = [{"file": value, "line": 3}]
        doc = {"integrations": [{"libraries": ["a"], key: value}]} if nested else {key: value}
        text = json.dumps(doc, indent=2) + "\n"
        assert mod.rewrite_moved_paths(text, self.OLD, self.NEW, self.FOLDERS) == (text, [])
        # The same path under another key is a path into the moved folder.
        other = text.replace(f'"{key}"', '"test_report"')
        assert mod.rewrite_moved_paths(other, self.OLD, self.NEW, self.FOLDERS)[1] != []

    def test_keys_stay(self):
        text = json.dumps({"forge-data/oms-uitripled/x": 1}, indent=2) + "\n"
        assert mod.rewrite_moved_paths(text, self.OLD, self.NEW, ["forge-data"]) == (text, [])

    def test_cli_takes_the_folders_as_paths(self, tmp_path):
        f = tmp_path / "provenance-map.json"
        f.write_bytes((json.dumps(LEGACY_PROVENANCE, indent=2) + "\n").encode("utf-8"))
        rc, out, err = run_cli(f, "--kind", "provenance-json", "--old-name", self.OLD, "--new-name", self.NEW,
                               "--moved-folder", str(tmp_path / "skills") + os.sep,
                               "--moved-folder", str(tmp_path / "forge-data"))
        assert rc == 0, err
        assert out["matched"] is True and len(out["paths_rewritten"]) == 4
        assert out["paths_rewritten"][0] == {
            "old": "forge-data/oms-uitripled/0.1.0/test-report-oms-uitripled.md",
            "new": "forge-data/uitripled-kit/0.1.0/test-report-oms-uitripled.md"}
        data = json.loads(f.read_text(encoding="utf-8"))
        assert data["skill_name"] == self.NEW and not verify_mod._name_token_re(self.OLD).search(json.dumps(data))

    def test_cli_without_folders_changes_no_path(self, tmp_path):
        f = tmp_path / "provenance-map.json"
        f.write_bytes((json.dumps(LEGACY_PROVENANCE, indent=2) + "\n").encode("utf-8"))
        rc, out, err = run_cli(f, "--kind", "provenance-json", "--old-name", self.OLD, "--new-name", self.NEW)
        assert rc == 0, err
        assert out["paths_rewritten"] == []
        assert json.loads(f.read_text(encoding="utf-8"))["last_update"] == LEGACY_PROVENANCE["last_update"]

    @pytest.mark.parametrize("kind", ["skill-frontmatter", "context-snippet"])
    def test_cli_refuses_folders_for_the_text_kinds(self, tmp_path, kind):
        f = tmp_path / "file.md"
        f.write_bytes(b"---\nname: oms-uitripled\n---\n")
        rc, out, err = run_cli(f, "--kind", kind, "--old-name", self.OLD, "--new-name", self.NEW,
                               "--moved-folder", str(tmp_path))
        assert rc == 1 and "--moved-folder" in err
        assert f.read_bytes() == b"---\nname: oms-uitripled\n---\n"

    def test_rename_of_a_skill_with_legacy_fields_passes_the_commit_gate(self, tmp_path):
        """The live run's oms-uitripled: its snippet and its recorded test report path."""
        metadata = {"name": self.OLD, "version": "1.4.0",
                    "last_test_report": "forge-data/oms-uitripled/1.4.0/test-report-oms-uitripled.md"}
        code, verdict = _rename_and_verify(tmp_path, self.OLD, self.NEW, LIVE_SNIPPET, metadata, LEGACY_PROVENANCE)
        assert code == 0 and verdict["clean"] is True, verdict["hard_matches"]

    def test_a_forge_folder_left_in_place_keeps_its_paths(self, tmp_path):
        """Without the forge folder among the moved ones, §5 still reports the paths into it."""
        code, verdict = _rename_and_verify(tmp_path, self.OLD, self.NEW, LIVE_SNIPPET, None, LEGACY_PROVENANCE,
                                           moved_folders=[str(tmp_path / "skills")])
        assert code == 1
        assert {m["region"] for m in verdict["hard_matches"]} == {"provenance-json"}


# --- A skill SKF's own writers made, named after its library ----------------------

CREATE_SECTIONS = "skills/bmod-skf/scripts/shared/references/skill-sections.md"
DOC_SOURCES_STEP = REPO / "skills" / "skf-create-skill" / "references" / "step-doc-sources.md"
QUICK_METADATA = SRC / "bmod-skf" / "scripts" / "skf-render-quick-metadata.py"

_dspec = importlib.util.spec_from_file_location("skf_detect_docs_for_rewrite",
                                                SRC / "bmod-skf" / "scripts" / "skf-detect-docs.py")
detect_docs = importlib.util.module_from_spec(_dspec)
_dspec.loader.exec_module(detect_docs)


def _template_json(rel: str, heading: str):
    """The ```json template under `heading` in a src file, its `//` comment lines dropped."""
    text = (REPO / rel).read_text(encoding="utf-8")
    assert text.count(heading) == 1, heading
    block = re.search(r"^```json\n(.*?)^```", text[text.index(heading):], re.S | re.M).group(1)
    return json.loads("\n".join(line for line in block.split("\n") if not line.strip().startswith("//")))


def _template_optional(rel: str, heading: str, key: str):
    """The value of an optional `// "key": ...` line of the ```json template under `heading`."""
    text = (REPO / rel).read_text(encoding="utf-8")
    block = re.search(r"^```json\n(.*?)^```", text[text.index(heading):], re.S | re.M).group(1)
    lines = [line.strip() for line in block.split("\n") if line.strip().startswith(f'// "{key}":')]
    assert len(lines) == 1, key
    return json.loads("{" + lines[0][len("//"):].rstrip(",") + "}")[key]


def _fill(node):
    """Every `{placeholder}` of a template becomes `details`, nested ones included."""
    if isinstance(node, dict):
        return {key: _fill(value) for key, value in node.items()}
    if isinstance(node, list):
        return [_fill(value) for value in node]
    if isinstance(node, str):
        while (filled := re.sub(r"\{[^{}]*\}", "details", node)) != node:
            node = filled
    return node


def _create_skill_json(name: str, repo: str = "acme/lib"):
    """metadata.json and provenance-map.json as create-skill's templates write them for single skill `name`.

    The source is the GitHub repository `repo` (the live run's was acme/lib),
    cloned where SKF keeps its workspace. Each provenance entry's
    source_library takes the template's own default, the skill name; a single
    skill omits integrations and constituents; doc_sources holds the README
    entry step-doc-sources §3's record-sources call adds for every repository.
    """
    sections = (REPO / CREATE_SECTIONS).read_text(encoding="utf-8")
    assert '"source_library": "{library-name (defaults to skill name for single skills)}"' in sections
    doc_step = DOC_SOURCES_STEP.read_text(encoding="utf-8")
    assert "uv run {detectDocsHelper} record-sources" in doc_step and '--source-repo=\'{source_repo}\'' in doc_step
    source = {"source_repo": f"https://github.com/{repo}",
              "source_commit": "2b5553f32895739befe549da1ceb6dee4fa1cd0b", "source_ref": "v1.0.0"}
    metadata = _fill(_template_json(CREATE_SECTIONS, "## metadata.json Structure"))
    metadata.update(name=name, source_root=f"/home/me/.skf/workspace/repos/github.com/{repo}", **source)
    readme = _fill(_template_optional(CREATE_SECTIONS, "## metadata.json Structure", "doc_sources")[0])
    # The URL record-sources adds from a tree whose README is README.md, as this checkout's is.
    readme.update(url=detect_docs.readme_url(source["source_repo"], source["source_ref"], str(REPO)),
                  detected_via=detect_docs.README_ALWAYS_DETECTED_VIA)
    assert readme["url"] == f"https://raw.githubusercontent.com/{repo}/{source['source_ref']}/README.md"
    metadata["doc_sources"] = [readme]
    provenance = _fill(_template_json(CREATE_SECTIONS, "## provenance-map.json Structure"))
    del provenance["integrations"], provenance["constituents"]
    provenance.update(skill_name=name, **source)
    for entry in provenance["entries"]:
        entry["source_library"] = name
    return metadata, provenance


def _snippet(rel_suffix: str, name: str) -> str:
    return _render(next(t for t in SNIPPET_TEMPLATES if t.rel.endswith(rel_suffix)), name)


class TestSkillNamedAfterItsLibrary:
    """Rename §3 then §5 on what SKF's writers produce for a skill that shares its library's name."""

    OLD, NEW = "acme-lib", "acme-str"  # the live run's create-skill skill

    def _after(self, tmp_path, new=None):
        """The renamed metadata.json and provenance-map.json."""
        new = new or self.NEW
        return (json.loads((tmp_path / "skills" / new / "1.4.0" / new / "metadata.json").read_text(encoding="utf-8")),
                json.loads((tmp_path / "forge-data" / new / "1.4.0" / "provenance-map.json").read_text(encoding="utf-8")))

    def test_a_create_skill_skill_renames_clean(self, tmp_path):
        metadata, provenance = _create_skill_json(self.OLD)
        snippet = _snippet("shared/references/skill-sections.md", self.OLD)
        code, verdict = _rename_and_verify(tmp_path, self.OLD, self.NEW, snippet, metadata, provenance)
        assert code == 0 and verdict["clean"] is True, verdict["hard_matches"]
        assert [w["text"] for w in verdict["body_warnings"]] == [f"# {self.OLD}"]
        meta_after, after = self._after(tmp_path)
        assert after["skill_name"] == self.NEW
        # The rename leaves the library's name as it is.
        assert [e["source_library"] for e in after["entries"]] == [self.OLD] * len(provenance["entries"])
        assert after == {**provenance, "skill_name": self.NEW}
        assert meta_after == {**metadata, "name": self.NEW}

    def test_a_create_skill_skill_named_like_its_repository_stops_on_the_readme_url(self, tmp_path):
        """Pinned as it is: the README URL create-skill records is a value the check does not skip.

        source_repo and source_root name the repository too and are skipped;
        the doc_sources URL is not a source-fact key, so the rename rolls back
        on it, with every file as it was.
        """
        metadata, provenance = _create_skill_json(self.OLD, repo=f"acme/{self.OLD}")
        snippet = _snippet("shared/references/skill-sections.md", self.OLD)
        code, verdict = _rename_and_verify(tmp_path, self.OLD, self.NEW, snippet, metadata, provenance)
        assert code == 1
        assert [(m["region"], m["text"]) for m in verdict["hard_matches"]] == [
            ("metadata-json", f'"url": "https://raw.githubusercontent.com/acme/{self.OLD}/v1.0.0/README.md",')]

    def test_source_values_that_hold_a_moved_folder_path_stay(self, tmp_path):
        """A repository of an org called `skills`: §3 changes none of its values, and §5 reports the README URL.

        The source facts are skipped by §5, so only the URL, which also stays
        as it was, stops the rename.
        """
        metadata, provenance = _create_skill_json(self.OLD, repo=f"skills/{self.OLD}")
        metadata["source_ref"] = provenance["source_ref"] = f"skills/{self.OLD}/v1.0.0"
        snippet = _snippet("shared/references/skill-sections.md", self.OLD)
        code, verdict = _rename_and_verify(tmp_path, self.OLD, self.NEW, snippet, metadata, provenance)
        meta_after, after = self._after(tmp_path)
        assert meta_after == {**metadata, "name": self.NEW}
        assert after == {**provenance, "skill_name": self.NEW}
        assert code == 1
        assert [(m["region"], m["text"]) for m in verdict["hard_matches"]] == [
            ("metadata-json", f'"url": "https://raw.githubusercontent.com/skills/{self.OLD}/v1.0.0/README.md",')]

    def test_a_source_file_under_a_folder_called_like_the_skills_folder_stays_and_rolls_back(self, tmp_path):
        """A skill collection keeps its packages under skills/<name>/: those paths are the source's, not SKF's."""
        old, new = "pdf", "pdf-forms"
        metadata, provenance = _create_skill_json(old, repo="acme/agent-skills")
        script = _fill(_template_optional(CREATE_SECTIONS, "## metadata.json Structure", "scripts")[0])
        script.update(file="scripts/fill.py", source_file=f"skills/{old}/scripts/fill.py")
        metadata["scripts"] = [script]
        provenance["file_entries"][0].update(file_name="scripts/fill.py", source_file=f"skills/{old}/scripts/fill.py")
        snippet = _snippet("shared/references/skill-sections.md", old)
        code, verdict = _rename_and_verify(tmp_path, old, new, snippet, metadata, provenance)
        meta_after, after = self._after(tmp_path, new)
        assert meta_after == {**metadata, "name": new}
        assert after == {**provenance, "skill_name": new}
        assert code == 1
        assert [(m["region"], m["text"]) for m in verdict["hard_matches"]] == [
            ("metadata-json", f'"source_file": "skills/{old}/scripts/fill.py",'),
            ("provenance-json", f'"source_file": "skills/{old}/scripts/fill.py",')]

    @pytest.mark.parametrize("where", ["metadata-description", "provenance-source-file"])
    def test_a_value_outside_the_source_facts_still_rolls_back(self, tmp_path, where):
        metadata, provenance = _create_skill_json(self.OLD)
        if where == "metadata-description":
            metadata["description"] = f"Text utilities from the {self.OLD} package."
            expected = ("metadata-json", f'"description": "Text utilities from the {self.OLD} package.",')
        else:
            provenance["entries"][0]["source_file"] = f"src/{self.OLD}/core.py"
            expected = ("provenance-json", f'"source_file": "src/{self.OLD}/core.py",')
        snippet = _snippet("shared/references/skill-sections.md", self.OLD)
        code, verdict = _rename_and_verify(tmp_path, self.OLD, self.NEW, snippet, metadata, provenance)
        assert code == 1
        assert [(m["region"], m["text"]) for m in verdict["hard_matches"]] == [expected]

    def test_a_quick_skill_named_after_its_repository_renames_clean(self, tmp_path):
        """Quick Skill's renderer defaults source_package to the skill name; the repository shares it."""
        spec = importlib.util.spec_from_file_location("skf_render_quick_metadata_for_rename", QUICK_METADATA)
        quick = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(quick)
        metadata = quick.render_metadata(
            {"name": "zod", "language": "typescript", "source_repo": "https://github.com/colinhacks/zod",
             "source_root": "/home/me/.skf/workspace/colinhacks/zod", "source_commit": "4b7b5c1d",
             "description": "TypeScript-first schema validation. Use when validating input.", "exports": ["object"]},
            now_fn=lambda: "2026-09-28T00:00:00Z")
        assert metadata["source_package"] == "zod"
        snippet = _snippet("skf-quick-skill/assets/skill-template.md", "zod")
        code, verdict = _rename_and_verify(tmp_path, "zod", "zod-kit", snippet, metadata)
        assert code == 0 and verdict["clean"] is True, verdict["hard_matches"]


# --- The step prose says what the transform rewrites -----------------------------

RENAME_EXECUTE = REPO / "skills" / "skf-rename-skill" / "references" / "execute.md"
RENAME_SELECT = REPO / "skills" / "skf-rename-skill" / "references" / "select.md"
VERSION_PATHS = REPO / "skills" / "bmod-skf" / "scripts" / "knowledge" / "version-paths.md"


def _between(text: str, start: str, end: str) -> str:
    assert text.count(start) == 1, f"marker {start!r} must occur once"
    body = text[text.index(start):]
    assert end in body, f"marker {end!r} missing after {start!r}"
    return body[:body.index(end)]


SECTION_2 = "### 2. Rename the Packages and Rewrite the Name"


class TestRenameProse:
    def test_the_snippet_rewrites_the_template_slots_only(self):
        section2 = _between(RENAME_EXECUTE.read_text(encoding="utf-8"), SECTION_2, "### 3. ")
        snippet = _between(section2, "- **context-snippet.md**", "- **provenance-map.json**")
        assert "the name where SKF's snippet template writes it" in snippet
        assert "the header, the `|IMPORTANT:` line and each `root:` path" in snippet
        assert "Nothing else in the snippet changes" in snippet
        assert "§5 reports it and the rename rolls back rather than commit a changed snippet" in snippet
        assert "and any other mention" not in snippet
        # The slot rules and the root-prefix parsing are the helper's docstring, not the step's.
        for internal in ("keeps the prefix verbatim", "_IMPORTANT_SLOT", "flattening the legacy"):
            assert internal not in snippet, internal

    def test_the_json_files_follow_the_moved_folders(self):
        section2 = _between(RENAME_EXECUTE.read_text(encoding="utf-8"), SECTION_2, "### 3. ")
        assert '[--forge-group "{new_forge_group}" --moved-folder "{forge_data_folder}"]' in section2
        assert "Pass the bracketed group only when `{forge_move}` or `{same_folder}` is true" in section2
        assert "A forge folder left in place keeps its name, so paths into it stay as they are." in section2
        metadata = _between(section2, "- **metadata.json**", "- **context-snippet.md**")
        assert "the paths into the moved folders point at `{new_name}`" in metadata
        assert "the values that name the upstream source stay" in metadata
        # The path-prefix rules and the source keys are the helper's docstring, not the step's.
        assert not re.findall(r"`(source_[a-z_]+|co_import_files)`", section2)
        assert "A path counts only where it begins" not in section2
        provenance = _between(section2, "- **provenance-map.json**", "It prints its result as JSON")
        assert "`skill_name`, and the paths into the moved folders, as in metadata.json" in provenance

    def test_plan_and_knowledge_name_what_is_rewritten(self):
        select = RENAME_SELECT.read_text(encoding="utf-8")
        assert "context-snippet.md (the name in its header, its IMPORTANT line and its root paths)" in select
        assert "metadata.json (`name` field, and paths into the moved folders)" in select
        assert "provenance-map.json (`skill_name` field and paths into the moved folders, under {old_forge_group})" in select
        assert "(every mention of the name, root paths included)" not in select
        rename = _between(VERSION_PATHS.read_text(encoding="utf-8"), "### Rename (RS - Rename Skill)", "### Drop")
        assert "The name where the snippet template writes it in `context-snippet.md`: display header, first word " \
               "and `writing {name} code` on the `|IMPORTANT:` line, and root paths" in rename
        assert "`metadata.json` `name` field, and any path value into a moved folder" in rename
        assert "`provenance-map.json` `skill_name` field, and any path value into a moved folder" in rename
        assert "Every mention of the name" not in rename

    def test_docs_name_verify_failed(self):
        workflows = (REPO / "docs" / "workflows.md").read_text(encoding="utf-8")
        rs = next(line for line in workflows.split("\n") if line.startswith("- **`/skf-rename-skill` (RS)**"))
        assert "`3` resolution-failure (`manifest-corrupt`, `nothing-to-rename`)" in rs
        # #1181: the check runs before the copy too, a dry run included, so not every stop is a rollback.
        assert "`verify-failed` when the old name would stay in the renamed files, found before anything is " \
               "copied, a `--dry-run` included, or after the copy, which then rolls the rename back" in rs
        rename = _between(workflows, "### Rename Skill (RS)", "### Drop Skill (DS)")
        assert "A rename's dry run also runs the check for leftovers of the old name, so it stops with " \
               "`verify-failed` (exit `5`)" in rename
        # The RS and DS sections each carry the dry-run line that names both workflows: the copies stay equal.
        previews = [line for line in workflows.split("\n") if line.startswith("**Preview first:**")]
        assert len(previews) == 2 and previews[0] == previews[1]
        knowledge = _between(VERSION_PATHS.read_text(encoding="utf-8"), "### Rename (RS - Rename Skill)", "### Drop")
        assert "Before anything is copied, rename runs the same check on what its rewrite would make of the " \
               "old skill's files, a `--dry-run` included, and stops with nothing changed on a match." in knowledge
        assert "the no-trace check then stops the rename" in knowledge
        trouble = _between((REPO / "docs" / "troubleshooting.md").read_text(encoding="utf-8"),
                           "### Rename Skill stops with `verify-failed`", "\n### ")
        for phrase in ("(exit `5`)", "the skill keeps its old name and every file as it was",
                       "such as a test report path an update run recorded",
                       "**The skill is named after its library or repository**",
                       "(`api`, `root`, `data`), the skill cannot be renamed",
                       # #1181: the check runs before the copy too, so a dry run reports it.
                       "(`error.phase` is `select:predict-verify`), so `--dry-run` reports it too",
                       "again before it deletes anything (`execute:verify`)",
                       "at `select:predict-verify` the old skill's file, the one to edit"):
            assert phrase in trouble, phrase

    def test_every_description_of_section_5_names_the_verifiers_source_facts(self):
        """Step §5, the knowledge file and troubleshooting list exactly the keys the helper skips."""
        keys = set(verify_mod.SOURCE_FACT_KEYS)
        # Step §5 binds the verifier's verdict and leaves its scan rules to the helper's docstring.
        section5 = _between(RENAME_EXECUTE.read_text(encoding="utf-8"), "### 5. Verify", "### 6. ")
        assert "A value that names the upstream source never counts, since §2 leaves it unchanged" in section5
        assert not re.findall(r"`(source_[a-z_]+)`", section5), "the key list is the verifier's"
        rename = _between(VERSION_PATHS.read_text(encoding="utf-8"), "### Rename (RS - Rename Skill)", "### Drop")
        assert "In the two JSON files it skips the values of the keys that name the upstream source" in rename
        trouble = _between((REPO / "docs" / "troubleshooting.md").read_text(encoding="utf-8"),
                           "### Rename Skill stops with `verify-failed`", "\n### ")
        assert "In the two JSON files it skips the values of `source_repo`" in trouble
        for phrase in ("and a value that rename does not skip names the library or the repository: the `description`",
                       "an export that has the library's name, the path of a file in the source",
                       "for a skill named like its repository, the README URL create-skill records in `metadata.json` "
                       "`doc_sources`",
                       "The source values above and the paths of files in the source stay as they are"):
            assert phrase in trouble, phrase
        for name, text in (("version-paths.md", rename), ("troubleshooting.md", trouble)):
            assert set(re.findall(r"`(source_[a-z_]+)`", text)) == keys, name


# --- Batch mode: rename §2's one call ------------------------------------------------


def _package(group: Path, version: str, name: str, snippet_name: str | None = None) -> Path:
    """A version's package as §1's copy leaves it, its files naming `name`."""
    package = group / version / name
    package.mkdir(parents=True)
    (package / "SKILL.md").write_bytes(f"---\nname: {name}\ndescription: x\n---\n# {name}\n".encode("utf-8"))
    (package / "metadata.json").write_bytes((json.dumps({"name": name, "version": version}, indent=2) + "\n")
                                            .encode("utf-8"))
    if snippet_name is not None:
        (package / "context-snippet.md").write_bytes(
            f"[{snippet_name} v{version}]|root: skills/{snippet_name}/\n".encode("utf-8"))
    return package


def _provenance(group: Path, version: str, name: str) -> Path:
    path = group / version / "provenance-map.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes((json.dumps({"skill_name": name, "entries": []}, indent=2) + "\n").encode("utf-8"))
    return path


class TestBatch:
    def test_moves_each_package_and_rewrites_its_files(self, tmp_path):
        group, forge = tmp_path / "skills" / NEW, tmp_path / "forge" / NEW
        _package(group, "1.0.0", OLD, snippet_name=OLD)
        _package(group, "0.9.0", OLD)  # no context-snippet.md
        (group / "0.5.0").mkdir()  # a version folder an interrupted run left without a package
        for version in ("1.0.0", "0.9.0", "0.5.0"):
            _provenance(forge, version, OLD)
        result_to = tmp_path / "run" / "rename-rewrite.json"
        result_to.parent.mkdir()
        rc, out, err = run_cli("--skill-group", group, "--versions", "1.0.0,0.9.0,0.5.0", "--old-name", OLD,
                               "--new-name", NEW, "--forge-group", forge, "--result-to", result_to)
        assert rc == 0, err
        assert out["status"] == "ok" and out["error"] is None
        assert out["renamed_versions"] == ["1.0.0", "0.9.0"]
        assert not (group / "1.0.0" / OLD).exists() and (group / "1.0.0" / NEW / "SKILL.md").is_file()
        assert out["counts"] == {"skill-frontmatter": 2, "metadata-json": 2, "context-snippet": 1,
                                 "provenance-json": 3}, "every version's provenance map, package or not"
        kinds = [(f["kind"], Path(f["path"]).relative_to(tmp_path).as_posix()) for f in out["files_rewritten"]]
        assert kinds[:4] == [("skill-frontmatter", f"skills/{NEW}/1.0.0/{NEW}/SKILL.md"),
                             ("metadata-json", f"skills/{NEW}/1.0.0/{NEW}/metadata.json"),
                             ("context-snippet", f"skills/{NEW}/1.0.0/{NEW}/context-snippet.md"),
                             ("provenance-json", f"forge/{NEW}/1.0.0/provenance-map.json")]
        assert out["package_warnings"] == [f"0.5.0: no {OLD}/ package in {group / '0.5.0'}; skipped"]
        assert [Path(m).relative_to(tmp_path).as_posix() for m in out["missing_files"]] == [
            f"skills/{NEW}/0.9.0/{NEW}/context-snippet.md"]
        assert "name: rename-skill\n" in (group / "0.9.0" / NEW / "SKILL.md").read_text(encoding="utf-8")
        assert json.loads((forge / "0.5.0" / "provenance-map.json").read_text(encoding="utf-8"))["skill_name"] == NEW
        assert json.loads(result_to.read_text(encoding="utf-8")) == out, "the run folder keeps the same record"
        assert b"\r\n" not in result_to.read_bytes()

    def test_without_the_forge_group_no_provenance_map_changes(self, tmp_path):
        group, forge = tmp_path / "skills" / NEW, tmp_path / "forge" / OLD
        _package(group, "1.0.0", OLD, snippet_name=OLD)
        provenance = _provenance(forge, "1.0.0", OLD)
        rc, out, err = run_cli("--skill-group", group, "--versions", "1.0.0", "--old-name", OLD, "--new-name", NEW)
        assert rc == 0, err
        assert out["forge_group"] is None and out["counts"]["provenance-json"] == 0
        assert json.loads(provenance.read_text(encoding="utf-8"))["skill_name"] == OLD

    def test_the_moved_folders_reach_the_json_kinds_only(self, tmp_path):
        skills = tmp_path / "skills"
        group = skills / NEW
        package = _package(group, "1.0.0", OLD, snippet_name=OLD)
        report = f"{skills.as_posix()}/{OLD}/1.0.0/test-report.md"
        (package / "metadata.json").write_bytes(json.dumps({"name": OLD, "last_test_report": report}).encode("utf-8"))
        rc, out, err = run_cli("--skill-group", group, "--versions", "1.0.0", "--old-name", OLD, "--new-name", NEW,
                               "--moved-folder", skills)
        assert rc == 0, err
        meta = json.loads((group / "1.0.0" / NEW / "metadata.json").read_text(encoding="utf-8"))
        assert meta["last_test_report"] == f"{skills.as_posix()}/{NEW}/1.0.0/test-report.md"

    def test_a_package_already_at_the_new_name_stops_the_batch(self, tmp_path):
        group = tmp_path / "skills" / NEW
        _package(group, "1.0.0", OLD)
        _package(group, "1.0.0", NEW)
        rc, out, err = run_cli("--skill-group", group, "--versions", "1.0.0", "--old-name", OLD, "--new-name", NEW)
        assert rc == 2 and out["status"] == "error"
        assert out["error"]["stage"] == "inner-rename"
        assert Path(out["error"]["path"]) == group / "1.0.0" / NEW
        assert (group / "1.0.0" / OLD).is_dir(), "nothing moved"

    def test_a_file_that_does_not_parse_stops_the_batch(self, tmp_path):
        group = tmp_path / "skills" / NEW
        package = _package(group, "1.0.0", OLD)
        (package / "metadata.json").write_bytes(b"{not json")
        result_to = tmp_path / "rename-rewrite.json"
        rc, out, err = run_cli("--skill-group", group, "--versions", "1.0.0", "--old-name", OLD, "--new-name", NEW,
                               "--result-to", result_to)
        assert rc == 2 and out["status"] == "error"
        assert (out["error"]["stage"], Path(out["error"]["path"])) == ("rewrite", group / "1.0.0" / NEW / "metadata.json")
        assert "metadata-json transform failed" in out["error"]["message"]
        assert out["renamed_versions"] == ["1.0.0"] and out["counts"]["skill-frontmatter"] == 1
        assert json.loads(result_to.read_text(encoding="utf-8"))["status"] == "error"

    def test_a_result_file_that_cannot_be_written_fails_the_batch(self, tmp_path):
        """The report reads the record back, so a rename whose record is lost rolls back before it commits."""
        group = tmp_path / "skills" / NEW
        _package(group, "1.0.0", OLD)
        blocker = tmp_path / "blocker"
        blocker.write_bytes(b"a file, not a folder")
        rc, out, err = run_cli("--skill-group", group, "--versions", "1.0.0", "--old-name", OLD, "--new-name", NEW,
                               "--result-to", blocker / "rename-rewrite.json")
        assert rc == 2 and out["status"] == "error", err
        assert (out["error"]["stage"], Path(out["error"]["path"])) == ("record", blocker / "rename-rewrite.json")
        assert out["error"]["message"].startswith("cannot write it: ")
        assert out["renamed_versions"] == ["1.0.0"], "what the batch did stays in the result the caller rolls back"
        assert "result_to_error" not in out

    @pytest.mark.parametrize("args, message", [
        (["--versions", "1.0.0"], "--versions needs --skill-group"),
        (["--forge-group", "f", "--result-to", "r"], "--forge-group, --result-to need --skill-group"),
        (["--skill-group", "{group}"], "--skill-group needs --versions"),
        (["--skill-group", "{group}", "--versions", "1.0.0", "--versions-file", "x"], "--skill-group needs --versions"),
        (["--skill-group", "{group}", "--versions-file", "{group}/none.json"], "holds no affected_versions"),
        (["--skill-group", "{group}", "--versions", "1.0.0", "--kind", "metadata-json"], "takes no target, --kind"),
        (["--skill-group", "{group}", "--versions", "../x"], "--versions must name version folders"),
        (["--skill-group", "{group}", "--versions", "1.0.0", "--old-name", "../x"],
         "--old-name must be one folder name"),
        (["--skill-group", "{missing}", "--versions", "1.0.0"], "skill group not found"),
        ([], "pass a target file and --kind, or --skill-group"),
    ], ids=["versions-alone", "batch-flags-alone", "no-versions", "both-versions", "no-versions-file", "kind-in-batch",
            "path-version", "path-old-name", "missing-group", "nothing"])
    def test_usage_errors_exit_1(self, tmp_path, args, message):
        group = tmp_path / "group"
        group.mkdir()
        args = [a.format(group=group, missing=tmp_path / "missing") for a in args]
        rc, out, err = run_cli("--old-name", OLD, "--new-name", NEW, *args)
        assert rc == 1 and message in json.loads(err)["message"], err


def _section_2_call() -> str:
    """The one `{rewriteSkillNameHelper}` call of rename §2, its continuation lines joined."""
    section2 = _between(RENAME_EXECUTE.read_text(encoding="utf-8"), SECTION_2, "### 3. ")
    block = section2.split("```bash\n", 1)[1].split("\n```", 1)[0]
    call = re.sub(r"\s*\\\n\s*", " ", block).strip()
    assert call.startswith("uv run {rewriteSkillNameHelper} "), call
    return call


@pytest.mark.parametrize("forge_move", [True, False], ids=["forge-moves", "forge-stays"])
def test_rename_section_2_runs_the_batch_it_documents(tmp_path, forge_move):
    """The documented call, filled in as an agent fills it, renames a skill that then passes the commit gate."""
    call = _section_2_call()
    group_text = '[--forge-group "{new_forge_group}" --moved-folder "{forge_data_folder}"]'
    assert group_text in call
    call = call.replace(group_text, group_text[1:-1] if forge_move else "")
    skills, forge, run_dir = tmp_path / "skills", tmp_path / "forge-data", tmp_path / "run"
    run_dir.mkdir()
    group, forge_group = skills / NEW, forge / (NEW if forge_move else OLD)
    _package(group, "1.0.0", OLD, snippet_name=OLD)
    _provenance(forge_group, "1.0.0", OLD)
    values = {"rewriteSkillNameHelper": str(SCRIPT), "new_skill_group": str(group), "new_forge_group": str(forge_group),
              "old_name": OLD, "new_name": NEW,
              "skills_output_folder": str(skills), "forge_data_folder": str(forge), "run_dir": str(run_dir)}
    (run_dir / "affected-versions.json").write_text(  # what step 1 §7's `affected-versions` call printed
        json.dumps({"status": "ok", "skill": OLD, "affected_versions": ["1.0.0"], "count": 1}), encoding="utf-8")
    words = shlex.split(re.sub(r"\{([^{}]+)\}", lambda m: "@@" + str(list(values).index(m.group(1))) + "@@", call))
    argv = [re.sub(r"@@(\d+)@@", lambda m: values[list(values)[int(m.group(1))]], w) for w in words]
    # #1119: the call saves its stderr where the halt that quotes it reads it.
    assert argv[-2:] == ["2>", f"{run_dir}/call.err"], argv
    argv = argv[:-2]
    assert argv[:3] == ["uv", "run", str(SCRIPT)]
    assert mod._build_parser().parse_args(argv[3:]).skill_group == group
    proc = subprocess.run([sys.executable, *argv[2:]], capture_output=True, encoding="utf-8")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    out = json.loads(proc.stdout)
    assert json.loads((run_dir / "rename-rewrite.json").read_text(encoding="utf-8")) == out
    assert out["counts"]["provenance-json"] == (1 if forge_move else 0)
    # §5 always names the new forge folder; one left in place is not there, so the verifier skips it.
    verify = [sys.executable, str(VERIFY_SCRIPT), str(group), "--forge-group", str(forge / NEW),
              "--old-name", OLD, "--new-name", NEW, "--versions-file", str(run_dir / "rename-rewrite.json")]
    proc = subprocess.run(verify, capture_output=True, encoding="utf-8")
    assert proc.returncode == 0 and json.loads(proc.stdout)["clean"] is True, proc.stdout


# --- Predict mode: rename select §7b, before anything is copied ---------------------


def _predict(root: Path, old, new, snippet, metadata=None, provenance=None, skill_md=None, forge=True,
             script=SCRIPT, extra=()):
    """§7b's prediction on version 1.4.0 of `old` as SKF left it: (exit code, result, the files before it ran)."""
    skills, forge_data = root / "skills", root / "forge-data"
    _write_version(skills / old, forge_data / old, old, snippet, metadata, provenance, skill_md)
    before = _files(root)
    args = ["--predict", "--skill-group", skills / old, "--versions", "1.4.0", "--old-name", old, "--new-name", new,
            "--moved-folder", skills, *extra]
    if forge:
        args += ["--forge-group", forge_data / old, "--moved-folder", forge_data]
    proc = subprocess.run([sys.executable, str(script), *[str(a) for a in args]], capture_output=True,
                          encoding="utf-8")
    try:
        out = json.loads(proc.stdout)
    except json.JSONDecodeError:
        out = None
    return proc.returncode, out, before


def _files(root: Path) -> dict:
    return {p.relative_to(root).as_posix(): p.read_bytes() if p.is_file() else None for p in sorted(root.rglob("*"))}


def _found(matches) -> list:
    return [(m["region"], m["line"], m["text"]) for m in matches]


def _named_after_its_library():
    """(old, new, snippet, metadata, provenance) of each TestSkillNamedAfterItsLibrary case."""
    old, new = TestSkillNamedAfterItsLibrary.OLD, TestSkillNamedAfterItsLibrary.NEW
    create = "shared/references/skill-sections.md"
    cases = {"create-skill": (old, new, _snippet(create, old), *_create_skill_json(old))}
    cases["named-like-its-repository"] = (old, new, _snippet(create, old),
                                          *_create_skill_json(old, repo=f"acme/{old}"))
    metadata, provenance = _create_skill_json(old, repo=f"skills/{old}")
    metadata["source_ref"] = provenance["source_ref"] = f"skills/{old}/v1.0.0"
    cases["source-values-hold-a-moved-path"] = (old, new, _snippet(create, old), metadata, provenance)
    metadata, provenance = _create_skill_json("pdf", repo="acme/agent-skills")
    script = _fill(_template_optional(CREATE_SECTIONS, "## metadata.json Structure", "scripts")[0])
    script.update(file="scripts/fill.py", source_file="skills/pdf/scripts/fill.py")
    metadata["scripts"] = [script]
    provenance["file_entries"][0].update(file_name="scripts/fill.py", source_file="skills/pdf/scripts/fill.py")
    cases["source-file-under-a-skills-folder"] = ("pdf", "pdf-forms", _snippet(create, "pdf"), metadata, provenance)
    metadata, provenance = _create_skill_json(old)
    metadata["description"] = f"Text utilities from the {old} package."
    cases["metadata-description"] = (old, new, _snippet(create, old), metadata, provenance)
    metadata, provenance = _create_skill_json(old)
    provenance["entries"][0]["source_file"] = f"src/{old}/core.py"
    cases["provenance-source-file"] = (old, new, _snippet(create, old), metadata, provenance)
    spec = importlib.util.spec_from_file_location("skf_render_quick_metadata_for_predict", QUICK_METADATA)
    quick = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(quick)
    metadata = quick.render_metadata(
        {"name": "zod", "language": "typescript", "source_repo": "https://github.com/colinhacks/zod",
         "source_root": "/home/me/.skf/workspace/colinhacks/zod", "source_commit": "4b7b5c1d",
         "description": "TypeScript-first schema validation. Use when validating input.", "exports": ["object"]},
        now_fn=lambda: "2026-09-28T00:00:00Z")
    cases["quick-skill"] = ("zod", "zod-kit", _snippet("skf-quick-skill/assets/skill-template.md", "zod"), metadata,
                            None)
    template = next(t for t in SNIPPET_TEMPLATES if t.rel.endswith("skf-export-skill/assets/snippet-format.md"))
    gotchas = _render(template, "oms-cognee").replace("|gotchas: details", "|gotchas: oms-cognee.add() needs await")
    cases["snippet-mention-outside-the-slots"] = ("oms-cognee", "cognee", gotchas, None, None)
    return cases


PARITY_CASES = _named_after_its_library()


class TestPredict:
    """§7b runs the batch's rewrite on the old folder in memory and scans it with §5's own scan_content."""

    OLD, NEW = TestSkillNamedAfterItsLibrary.OLD, TestSkillNamedAfterItsLibrary.NEW

    @pytest.mark.parametrize("case", sorted(PARITY_CASES))
    def test_it_finds_what_section_5_finds_after_the_batch(self, tmp_path, case):
        old, new, snippet, metadata, provenance = PARITY_CASES[case]
        code, verdict = _rename_and_verify(tmp_path / "rename", old, new, snippet, metadata, provenance)
        rc, out, _ = _predict(tmp_path / "predict", old, new, snippet, metadata, provenance)
        assert rc == 0 and out["status"] == "ok", out
        assert out["clean"] is verdict["clean"] is (code == 0)
        assert _found(out["hard_matches"]) == _found(verdict["hard_matches"])
        assert _found(out["body_warnings"]) == _found(verdict["body_warnings"])
        # Each match names the old skill's file, the one to edit.
        old_root = (tmp_path / "predict").as_posix()
        for match in out["hard_matches"] + out["body_warnings"]:
            path = Path(match["file"]).as_posix()
            assert path.startswith(old_root) and f"/{new}/" not in path, path
        assert (case in ("create-skill", "quick-skill")) is out["clean"]

    @pytest.mark.parametrize("where", ["metadata-json", "skill-frontmatter"])
    def test_a_description_that_names_the_library_predicts_a_hard_match_on_the_old_file(self, tmp_path, where):
        old, new = self.OLD, self.NEW
        snippet = _snippet("shared/references/skill-sections.md", old)
        metadata, provenance = _create_skill_json(old)
        skill_md = None
        if where == "metadata-json":
            metadata["description"] = f"Text utilities from the {old} package."
            file, text = "metadata.json", f'"description": "Text utilities from the {old} package.",'
        else:
            skill_md = f"---\nname: {old}\ndescription: Use when working with {old}.\n---\n# {old}\n"
            file, text = "SKILL.md", f"description: Use when working with {old}."
        rc, out, before = _predict(tmp_path, old, new, snippet, metadata, provenance, skill_md)
        assert (rc, out["status"], out["clean"], out["error"]) == (0, "ok", False, None)
        [match] = out["hard_matches"]
        assert Path(match["file"]) == tmp_path / "skills" / old / "1.4.0" / old / file
        assert (match["version"], match["region"], match["text"]) == ("1.4.0", where, text)
        assert _files(tmp_path) == before, "nothing written"

    def test_the_line_is_the_one_section_5_names_in_the_rewritten_file(self, tmp_path):
        """A one-line metadata.json is re-emitted indented: the match is on the line §5 would report."""
        old, new = self.OLD, self.NEW
        package = tmp_path / "skills" / old / "1.4.0" / old
        package.mkdir(parents=True)
        (package / "metadata.json").write_bytes(
            json.dumps({"name": old, "description": f"From {old}."}).encode("utf-8"))
        rc, out = run_cli("--predict", "--skill-group", tmp_path / "skills" / old, "--versions", "1.4.0",
                          "--old-name", old, "--new-name", new)[:2]
        assert rc == 0 and _found(out["hard_matches"]) == [("metadata-json", 3, f'"description": "From {old}."')]
        assert (package / "metadata.json").read_bytes().count(b"\n") == 0, "the file itself stays one line"

    def test_the_text_is_the_rewritten_line_with_its_escapes(self, tmp_path):
        """select.md §7b says a non-ASCII letter shows as a `\\u` escape: the rewrite writes JSON that way."""
        old, new = self.OLD, self.NEW
        package = tmp_path / "skills" / old / "1.4.0" / old
        package.mkdir(parents=True)
        (package / "metadata.json").write_bytes(
            json.dumps({"name": old, "description": f"Café {old}."}, ensure_ascii=False, indent=2).encode("utf-8"))
        rc, out = run_cli("--predict", "--skill-group", tmp_path / "skills" / old, "--versions", "1.4.0",
                          "--old-name", old, "--new-name", new)[:2]
        assert rc == 0 and _found(out["hard_matches"]) == [("metadata-json", 3, f'"description": "Caf\\u00e9 {old}."')]

    def test_it_writes_and_moves_nothing(self, tmp_path):
        old, new = self.OLD, self.NEW
        metadata, provenance = _create_skill_json(old)
        metadata["update_source"] = f"forge-data/{old}/1.4.0/test-report-{old}.md"
        rc, out, before = _predict(tmp_path, old, new, _snippet("shared/references/skill-sections.md", old),
                                   metadata, provenance)
        assert rc == 0 and out["renamed_versions"] == ["1.4.0"]
        assert _files(tmp_path) == before
        assert not (tmp_path / "skills" / old / "1.4.0" / new).exists()
        assert not list(tmp_path.rglob("*.skf-tmp"))

    @pytest.mark.parametrize("forge", [True, False], ids=["forge-moves", "forge-stays"])
    def test_the_provenance_map_is_read_only_when_the_forge_folder_moves(self, tmp_path, forge):
        old, new = self.OLD, self.NEW
        rc, out, _ = _predict(tmp_path, old, new, f"[{old} v1.4.0]|root: skills/{old}/\n", forge=forge,
                              provenance={"skill_name": old, "entries": [{"note": f"made by {old}"}]})
        assert rc == 0 and out["forge_group"] == (str(tmp_path / "forge-data" / old) if forge else None)
        provenance = [m for m in out["hard_matches"] if m["region"] == "provenance-json"]
        assert _found(provenance) == ([("provenance-json", 5, f'"note": "made by {old}"')] if forge else [])

    def test_a_version_without_a_package_is_named_and_its_files_missing(self, tmp_path):
        old, new = self.OLD, self.NEW
        (tmp_path / "skills" / old / "1.3.0").mkdir(parents=True)
        (tmp_path / "skills" / old / "1.4.0" / old).mkdir(parents=True)
        rc, out = run_cli("--predict", "--skill-group", tmp_path / "skills" / old, "--versions", "1.4.0,1.3.0",
                          "--old-name", old, "--new-name", new)[:2]
        assert rc == 0 and out["status"] == "ok" and out["clean"] is True
        assert out["renamed_versions"] == ["1.4.0"]
        assert out["package_warnings"] == [f"1.3.0: no {old}/ package in {tmp_path / 'skills' / old / '1.3.0'}; "
                                           "skipped"]
        assert [Path(m).name for m in out["missing_files"]] == ["SKILL.md", "metadata.json", "context-snippet.md"]

    @pytest.mark.parametrize("same_folder", [False, True], ids=["forge-moves", "same-folder"])
    def test_a_version_without_a_package_is_left_out_as_section_5_leaves_it_out(self, tmp_path, same_folder):
        """§5 checks only the versions whose package moved: the provenance map of a version without a package,
        which names the old name in a note, stops neither the rename nor the prediction."""
        old, new = self.OLD, self.NEW
        note = json.dumps({"skill_name": old, "entries": [{"note": f"made by {old}"}]}, indent=2) + "\n"

        def lay_out(root: Path, name: str) -> list:
            skills = root / "skills"
            forge = skills if same_folder else root / "forge-data"
            package = skills / name / "1.4.0" / old
            package.mkdir(parents=True)
            (package / "SKILL.md").write_bytes(f"---\nname: {old}\ndescription: Use when x.\n---\n".encode("utf-8"))
            (package / "metadata.json").write_bytes((json.dumps({"name": old}, indent=2) + "\n").encode("utf-8"))
            (forge / name / "1.3.0").mkdir(parents=True)
            (forge / name / "1.3.0" / "provenance-map.json").write_bytes(note.encode("utf-8"))
            return ["--skill-group", skills / name, "--versions", "1.4.0,1.3.0", "--old-name", old,
                    "--new-name", new, "--moved-folder", skills, "--forge-group", forge / name, "--moved-folder", forge]

        rc, out = run_cli("--predict", *lay_out(tmp_path / "predict", old))[:2]
        args = lay_out(tmp_path / "rename", new)
        rc_batch, batch = run_cli(*args)[:2]
        assert rc == rc_batch == 0 and out["renamed_versions"] == batch["renamed_versions"] == ["1.4.0"], out
        proc = subprocess.run(
            [sys.executable, str(VERIFY_SCRIPT), str(args[1]), "--forge-group", str(args[-3]), "--old-name", old,
             "--new-name", new, "--versions", ",".join(batch["renamed_versions"])],
            capture_output=True, encoding="utf-8")
        verdict = json.loads(proc.stdout)
        assert verdict["clean"] is out["clean"] is True, (verdict, out)
        assert _found(out["hard_matches"]) == _found(verdict["hard_matches"]) == []

    def test_a_path_into_a_moved_folder_is_rewritten_before_the_scan(self, tmp_path):
        """A recorded path into skills/<old>/ or forge-data/<old>/ names the new folder once the batch ran, so
        neither §5 nor the prediction counts it."""
        old, new = self.OLD, self.NEW
        snippet = _snippet("shared/references/skill-sections.md", old)
        metadata, provenance = _create_skill_json(old)
        metadata["update_source"] = f"forge-data/{old}/1.4.0/test-report-{old}.md"
        metadata["skill_path"] = f"skills/{old}/1.4.0/{old}/SKILL.md"
        provenance["test_report"] = f"forge-data/{old}/1.4.0/test-report-{old}.md"
        code, verdict = _rename_and_verify(tmp_path / "rename", old, new, snippet, metadata, provenance)
        rc, out, _ = _predict(tmp_path / "predict", old, new, snippet, metadata, provenance)
        assert (code, verdict["clean"]) == (0, True), verdict
        assert (rc, out["status"], out["clean"], out["hard_matches"]) == (0, "ok", True, []), out

    def test_a_file_it_cannot_read_stops_it(self, tmp_path, monkeypatch):
        old, new = self.OLD, self.NEW
        package = tmp_path / "skills" / old / "1.4.0" / old
        package.mkdir(parents=True)
        (package / "metadata.json").write_bytes(b"{}\n")

        def unreadable(path, *args):
            raise PermissionError(13, "Permission denied", str(path))

        monkeypatch.setattr(mod, "process", unreadable)
        out = mod.run_predict(tmp_path / "skills" / old, ["1.4.0"], old, new)
        assert (out["status"], out["clean"], out["error"]["stage"]) == ("error", False, "rewrite")
        assert Path(out["error"]["path"]) == package / "metadata.json"
        assert out["error"]["message"].startswith("cannot read it: ")

    def test_a_package_already_at_the_new_name_stops_it(self, tmp_path):
        old, new = self.OLD, self.NEW
        (tmp_path / "skills" / old / "1.4.0" / new).mkdir(parents=True)
        rc, out, before = _predict(tmp_path, old, new, "x\n")
        assert (rc, out["status"], out["clean"], out["error"]["stage"]) == (2, "error", False, "inner-rename")
        assert Path(out["error"]["path"]) == tmp_path / "skills" / old / "1.4.0" / new
        assert _files(tmp_path) == before

    @pytest.mark.parametrize("bad", ["metadata.json", "SKILL.md"])
    def test_a_file_it_cannot_rewrite_stops_it(self, tmp_path, bad):
        old, new = self.OLD, self.NEW
        package = tmp_path / "skills" / old / "1.4.0" / old
        content = b"{not json" if bad == "metadata.json" else b"# no frontmatter\n"
        package.mkdir(parents=True)
        (package / bad).write_bytes(content)
        rc, out = run_cli("--predict", "--skill-group", tmp_path / "skills" / old, "--versions", "1.4.0",
                          "--old-name", old, "--new-name", new)[:2]
        assert (rc, out["status"], out["error"]["stage"]) == (2, "error", "rewrite")
        assert Path(out["error"]["path"]) == package / bad and "transform failed" in out["error"]["message"]
        assert (package / bad).read_bytes() == content

    @pytest.mark.parametrize("verifier", [None, "def verify():\n    pass\n"], ids=["missing", "no-scan-content"])
    def test_a_verifier_it_cannot_load_stops_it(self, tmp_path, verifier):
        """An installed skf-verify-no-trace.py that is missing, or older than scan_content."""
        scripts = tmp_path / "scripts"
        scripts.mkdir()
        script = scripts / SCRIPT.name
        script.write_bytes(SCRIPT.read_bytes())
        if verifier is not None:
            (scripts / VERIFY_SCRIPT.name).write_bytes(verifier.encode("utf-8"))
        rc, out, before = _predict(tmp_path / "project", self.OLD, self.NEW, "x\n", script=script)
        assert (rc, out["status"], out["error"]["stage"]) == (2, "error", "predict")
        assert Path(out["error"]["path"]) == scripts / VERIFY_SCRIPT.name
        assert out["error"]["message"].endswith("ask the bmad skill to run bmad setup skf from the project root")
        assert out["renamed_versions"] == [] and _files(tmp_path / "project") == before

    @pytest.mark.parametrize("args, message", [
        (["--predict", "--versions", "1.4.0"], "--versions, --predict need --skill-group"),
        (["--predict"], "--predict needs --skill-group"),
        (["--predict", "--skill-group", "{group}", "--versions", "1.4.0", "--result-to", "{group}/r.json"],
         "--predict writes nothing: it takes no --result-to"),
        (["--predict", "--skill-group", "{group}", "--versions", "1.4.0", "--kind", "metadata-json"],
         "--skill-group takes no target, --kind or --dry-run"),
        (["--predict", "--skill-group", "{group}", "--versions", "1.4.0", "--dry-run"],
         "--skill-group takes no target, --kind or --dry-run"),
        (["{group}/metadata.json", "--predict", "--skill-group", "{group}", "--versions", "1.4.0"],
         "--skill-group takes no target, --kind or --dry-run"),
        (["--predict", "--skill-group", "{group}"], "--skill-group needs --versions"),
    ], ids=["versions-without-group", "no-group", "result-to", "kind", "dry-run", "target", "no-versions"])
    def test_usage_errors_exit_1(self, tmp_path, args, message):
        group = tmp_path / "group"
        group.mkdir()
        rc, out, err = run_cli("--old-name", OLD, "--new-name", NEW, *[a.format(group=group) for a in args])
        assert rc == 1 and out is None and message in json.loads(err)["message"], err
        assert not (tmp_path / "group" / "r.json").exists()


@pytest.mark.parametrize("text, message", [('{"affected_versions": "1.0.0"}', "holds no list of versions"),
                                           ('{"affected_versions": ["../x"]}', "must name version folders"),
                                           ('{"affected_versions": [1]}', "must name version folders"),
                                           ("[]", "holds no affected_versions"), ("{", "holds no affected_versions")])
def test_a_versions_file_that_names_no_folders_moves_nothing(tmp_path, text, message):
    group = tmp_path / NEW
    _package(group, "1.0.0", OLD, snippet_name=OLD)
    path = tmp_path / "affected-versions.json"
    path.write_text(text, encoding="utf-8")
    before = _files(tmp_path)
    rc, out, err = run_cli("--skill-group", group, "--versions-file", path, "--old-name", OLD, "--new-name", NEW)
    assert rc == 1 and message in str(out) + str(err), (out, err)
    assert _files(tmp_path) == before


def test_a_version_folder_with_any_name_is_renamed_from_the_file(tmp_path):
    """An earlier release named the folder as the source did: the file names it, and no command does."""
    group, odd = tmp_path / NEW, "1.0;x's"
    _package(group, odd, OLD, snippet_name=OLD)
    path = tmp_path / "affected-versions.json"
    path.write_text(json.dumps({"status": "ok", "affected_versions": [odd]}), encoding="utf-8")
    record = tmp_path / "rename-rewrite.json"
    rc, out, err = run_cli("--skill-group", group, "--versions-file", path, "--old-name", OLD, "--new-name", NEW,
                           "--result-to", record)
    assert rc == 0, (out, err)
    assert (group / odd / NEW / "metadata.json").is_file() and not (group / odd / OLD).exists()
    done = subprocess.run([sys.executable, str(VERIFY_SCRIPT), str(group), "--forge-group", str(tmp_path / "none"),
                           "--old-name", OLD, "--new-name", NEW, "--versions-file", str(record)], capture_output=True,
                          encoding="utf-8")
    assert done.returncode == 0 and json.loads(done.stdout)["clean"] is True, done.stdout + done.stderr
